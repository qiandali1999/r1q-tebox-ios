"""Restore a completed TeBox client backup while the container is stopped."""
import fcntl
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

WORK = Path("/mmc/tebox/r1q-ios")
PARTS = ("idroid-instance.json", "location.conf", "upper", "disks", "work")


def require_stopped():
    status = subprocess.check_output(
        ["docker", "inspect", "-f", "{{.State.Status}}", "r1q-ios"], text=True
    ).strip()
    if status != "exited":
        sys.exit("先执行 ./ios.sh stop，再恢复数据")


def restore(work, backup_id):
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9]+", backup_id):
        sys.exit("请输入备份目录名")
    instance = work / "instance"
    source = instance / "client-backups" / backup_id
    if source.resolve() != source or (source / ".complete").read_text() != "r1q-ios":
        sys.exit("备份目录无效或不完整")
    digest = (source / ".source-sha256").read_text().strip()
    if not digest or digest != (work / "base/.source-sha256").read_text().strip():
        sys.exit("请使用备份时的基础镜像")
    if json.loads((source / "idroid-instance.json").read_text()).get("id") != "r1q-ios":
        sys.exit("实例标识不匹配")
    stage = Path(tempfile.mkdtemp(prefix=".restore-", dir=instance))
    try:
        for name in PARTS:
            original = source / name
            if original.is_symlink():
                sys.exit("备份顶层目录不能为链接")
            if original.exists() and name != "work":
                subprocess.run(["cp", "-a", "--preserve=xattr", "--sparse=always",
                                original, stage / name], check=True)
        require_stopped()
        previous = Path(tempfile.mkdtemp(prefix="before-restore-", dir=instance))
        moved = []
        try:
            for name in PARTS:
                current = instance / name
                if current.exists() or current.is_symlink():
                    current.rename(previous / name)
                    moved.append((previous / name, current))
                if (stage / name).exists():
                    (stage / name).rename(current)
                    moved.append((current, stage / name))
        except BaseException:
            for src, dest in reversed(moved):
                src.rename(dest)
            raise
        print("恢复完成，原数据保留在", previous)
    finally:
        shutil.rmtree(stage)


if __name__ == "__main__":
    if len(sys.argv) != 2 or Path.cwd() != WORK:
        sys.exit("在 /mmc/tebox/r1q-ios 执行 python3 restore_client.py 备份目录名")
    with (WORK / ".deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require_stopped()
        restore(WORK, sys.argv[1])
