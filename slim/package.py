"""Create a ZIP64 archive and verify every member against its input."""
import hashlib
import json
from pathlib import Path
import zipfile


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


if __name__ == "__main__":
    work = Path("slim-build")
    if not (work / "verified.json").is_file():
        raise SystemExit("Run slim/verify.py first")
    images = {"initramfs.img": Path("base/initramfs.img"),
              "system.img": work / "system.img",
              "vendor.img": Path("base/vendor.img")}
    archive = work / "ios-slim.zip"
    partial = archive.with_suffix(".part")
    if archive.exists():
        raise FileExistsError(archive)
    with zipfile.ZipFile(partial, "x", compression=zipfile.ZIP_STORED) as bundle:
        for name, path in images.items():
            bundle.write(path, name)
    hashes = {}
    with zipfile.ZipFile(partial) as bundle:
        if bundle.namelist() != list(images):
            raise ValueError("Unexpected ZIP contents")
        for name, path in images.items():
            hashes[name] = digest(path)
            with bundle.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != hashes[name]:
                    raise ValueError(f"Archive checksum mismatch: {name}")
    partial.rename(archive)
    hashes["zip"] = digest(archive)
    print(json.dumps(hashes, indent=2))
    (work / "hashes.json").write_text(json.dumps(hashes, indent=2))
