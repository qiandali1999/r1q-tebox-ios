"""Switch base, cache and instance together, retaining the previous set."""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

from package import digest

WORK = Path("/mmc/tebox/r1q-ios")
BUILD = Path("slim-build")
SNAPSHOTS = Path("snapshots")
ORIGINAL = "e1f911898f69c49c7f85c76871a0c11edf87b744c05e101d708833eeb631a9e3"
PARTS = ("base", "cache", "instance")


def run(*args):
    subprocess.run(args, check=True)


def copy(source, target):
    run("cp", "-a", "--sparse=always", source, target)


def clean_icons(upper, removed):
    def clean(items):
        result = []
        for item in items:
            if isinstance(item, str) and item in removed:
                continue
            if isinstance(item, dict):
                if item.get("containerBundleIdentifier") in removed:
                    continue
                if item.get("listType") == "folder":
                    pages(item)
                    if not item["iconLists"]:
                        continue
            result.append(item)
        return result

    def pages(group):
        rows = [clean(row) for row in group["iconLists"]]
        if "listUniqueIdentifiers" in group:
            ids = group["listUniqueIdentifiers"]
            group["listUniqueIdentifiers"] = [key for key, row in zip(ids, rows, strict=True) if row]
        group["iconLists"] = [row for row in rows if row]

    icon = upper / "private/var/mobile/Library/SpringBoard/IconState.plist"
    if icon.is_symlink():
        raise ValueError("Unexpected icon state link")
    if icon.exists():
        content = icon.read_bytes()
        state = plistlib.loads(content)
        for key in ("today", "buttonBar"):
            if key in state:
                state[key] = clean(state[key])
        pages(state)
        fmt = plistlib.FMT_BINARY if content.startswith(b"bplist") else plistlib.FMT_XML
        icon.write_bytes(plistlib.dumps(state, fmt=fmt, sort_keys=False))
    for pattern in ("private/var/mobile/Containers/Data/InternalDaemon/*/Library/Caches/*com.apple.LaunchServices-*.csstore",
                    "private/preboot/DiagnosticsSupport/SystemDataOnly-com.apple.LaunchServices-*.csstore"):
        for path in upper.glob(pattern):
            if not path.is_symlink() and b"FaceTime.app" in path.read_bytes():
                path.unlink()
    (upper / "private/var/idroid/home-ready").unlink(missing_ok=True)


def stage_slim():
    if Path("base/.source-sha256").read_text().strip() != ORIGINAL:
        raise ValueError("Start from the original 24B156 image")
    hashes = json.loads((BUILD / "hashes.json").read_text())
    for name, path in {"system.img": BUILD / "system.img", "zip": BUILD / "ios-slim.zip",
                       "vendor.img": Path("base/vendor.img"), "initramfs.img": Path("base/initramfs.img")}.items():
        if digest(path) != hashes[name]:
            raise ValueError(f"Checksum mismatch: {path}")
    removed = json.loads((BUILD / "verified.json").read_text())["removed"]
    if len(set(removed)) != 26:
        raise ValueError("Expected 26 removed applications")
    stage = Path(tempfile.mkdtemp(dir=BUILD, prefix="next-"))
    base = stage / "base"
    base.mkdir()
    for name in ("vendor.img", "initramfs.img"):
        copy(Path("base") / name, base / name)
    os.link(BUILD / "system.img", base / "system.img")
    (base / ".source-sha256").write_text(hashes["zip"] + "\n")
    copy(BUILD / "hashes.json", base / ".local-build.json")
    copy(BUILD / "verified.json", base / ".slim.json")
    cache = stage / "cache"
    cache.mkdir()
    for name in ("disks", ".extract.lock", ".idroid-extracted"):
        copy(Path("cache") / name, cache / name)
    copy(BUILD / "root", cache / "root")
    return stage, set(removed)


def validate(folder):
    for path in ("base/system.img", "base/initramfs.img", "base/vendor.img",
                 "base/.source-sha256", "cache/root/Applications/Preferences.app/Info.plist",
                 "cache/.idroid-extracted", "instance/disks/disk0s1"):
        if not (folder / path).is_file():
            raise ValueError(f"Incomplete installation: {folder / path}")
    if not (folder / "instance/upper").is_dir():
        raise ValueError(f"Missing upper directory in {folder}")


def activate(snapshot):
    validate(Path("."))
    SNAPSHOTS.mkdir(mode=0o700, exist_ok=True)
    if snapshot:
        stage = SNAPSHOTS / snapshot
        if stage.resolve().parent != SNAPSHOTS.resolve() or stage.is_symlink():
            raise ValueError("Pass the snapshot directory name only")
        validate(stage)
    else:
        stage, removed = stage_slim()
    saved = SNAPSHOTS / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    saved.mkdir(mode=0o700)
    moves = []
    print("Saving current installation to", saved, flush=True)
    run("./ios.sh", "stop")
    try:
        if subprocess.check_output(["docker", "inspect", "-f", "{{.State.Running}}", "r1q-ios"]).strip() != b"false":
            raise RuntimeError("Container still running")
        if not snapshot:
            copy("instance", stage / "instance")
            clean_icons(stage / "instance/upper", removed)
            validate(stage)
        for name in PARTS:
            for src, dst in ((Path(name), saved / name), (stage / name, Path(name))):
                src.rename(dst)
                moves.append((src, dst))
        os.sync()
        run("./ios.sh", "start")
    except BaseException:
        if len(moves) == 6:
            run("./ios.sh", "stop")
        for src, dst in reversed(moves):
            dst.rename(src)
        run("./ios.sh", "start")
        raise
    if snapshot:
        if not any(stage.iterdir()):
            stage.rmdir()
    print("Started. Check ./ios.sh status after the desktop loads.")


if __name__ == "__main__":
    if sys.argv[1:] == ["apply"]:
        snapshot = None
    elif len(sys.argv) == 3 and sys.argv[1] == "restore":
        snapshot = sys.argv[2]
    else:
        sys.exit("Usage: python3 slim/switch.py apply | restore SNAPSHOT_NAME")
    os.chdir(WORK)
    with open(".deploy.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        activate(snapshot)
