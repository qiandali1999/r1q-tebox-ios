"""Compare the newly unpacked system with the original cache, excluding 26 apps."""
from collections import Counter
import json
import os
from pathlib import Path
import plistlib
import stat


def attributes(path):
    return {key: os.getxattr(path, key, follow_symlinks=False)
            for key in os.listxattr(path, follow_symlinks=False)}


def compare(source, copy, removed, counts):
    before, after = source.lstat(), copy.lstat()
    fields = ("st_mode", "st_uid", "st_gid", "st_mtime_ns")
    if any(getattr(before, key) != getattr(after, key) for key in fields):
        raise ValueError(f"Metadata changed: {source}")
    attrs = attributes(source)
    if attrs != attributes(copy):
        raise ValueError(f"Extended attributes changed: {source}")
    counts["attributes"] += len(attrs)
    if stat.S_ISDIR(before.st_mode):
        counts["directories"] += 1
        expected = {path.name for path in source.iterdir() if path not in removed}
        if expected != set(os.listdir(copy)):
            raise ValueError(f"Directory contents changed: {source}")
        for name in sorted(expected):
            compare(source / name, copy / name, removed, counts)
    elif stat.S_ISLNK(before.st_mode):
        if os.readlink(source) != os.readlink(copy):
            raise ValueError(f"Link target changed: {source}")
        counts["links"] += 1
    elif stat.S_ISREG(before.st_mode):
        if before.st_size != after.st_size or before.st_nlink != after.st_nlink:
            raise ValueError(f"Size or link count changed: {source}")
        with source.open("rb") as original, copy.open("rb") as output:
            while chunk := original.read(1024**2):
                if output.read(len(chunk)) != chunk:
                    raise ValueError(f"Data changed: {source}")
        counts["files"] += 1
        counts["bytes"] += before.st_size
        if counts["files"] % 50000 == 0:
            print(counts)
    else:
        raise ValueError(f"Unexpected node: {source}")


if __name__ == "__main__":
    root = Path("cache/root")
    names = Path("slim/apps.txt").read_text().splitlines()
    apps = [root / "Applications" / (name + ".app") for name in names]
    ids = [plistlib.loads((app / "Info.plist").read_bytes())["CFBundleIdentifier"] for app in apps]
    if len(set(ids)) != 26 or len(apps) != 26:
        raise ValueError("Unexpected app list")
    counts = Counter()
    compare(root, Path("slim-build/root"), set(apps), counts)
    print("Verified", counts)
    report = {"removed": ids, "kept": counts}
    Path("slim-build/verified.json").write_text(json.dumps(report, indent=2))
