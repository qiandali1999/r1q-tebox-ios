#!/usr/bin/env python3
"""Apply the R1Q V3 scheduling profile inside the iDroid container."""
import fcntl
import os
import time
from pathlib import Path

FOREGROUND = {"SpringBoard": -5, "backboardd": -5, "idroid-tebox-br": -3}
BACKGROUND = {"chronod", "photoanalysisd", "promotedcontent", "duetexpertd"}
READY = Path("/firmware/root/private/var/idroid/home-ready")


def tune():
    found = set()
    changed = 0
    for entry in Path("/proc").glob("[0-9]*/comm"):
        try:
            name = entry.read_text().strip()
            if name in FOREGROUND:
                found.add(name)
                cores, priority = {4, 5, 6, 7}, FOREGROUND[name]
            elif "Widget" in name or name in BACKGROUND:
                cores, priority = {0, 1, 2, 3}, 8
            else:
                continue
            for task in (entry.parent / "task").iterdir():
                tid = int(task.name)
                try:
                    if os.sched_getscheduler(tid) != os.SCHED_OTHER:
                        continue
                    if os.getpriority(os.PRIO_PROCESS, tid) != 0:
                        continue
                    os.sched_setaffinity(tid, cores)
                    os.setpriority(os.PRIO_PROCESS, tid, priority)
                    changed += 1
                except ProcessLookupError:
                    continue
        except (FileNotFoundError, ProcessLookupError):
            continue
    return found, changed


if __name__ == "__main__":
    if not set(range(8)).issubset(os.sched_getaffinity(0)):
        raise SystemExit("Expected R1Q CPU cores 0-7")
    # A client power cycle replaces the guest, while its Docker container stays up.
    with open("/tmp/r1q-performance.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(0)
        generation = None
        while True:
            try:
                marker = READY.stat()
            except FileNotFoundError:
                generation = None
                time.sleep(5)
                continue
            current = (marker.st_ino, marker.st_mtime_ns)
            if current != generation:
                generation = current
                started = time.monotonic()
                passes = iter((30, 120, 240))
                due = 0
            elapsed = time.monotonic() - started
            if due is not None and elapsed >= due:
                found, changed = tune()
                if found == set(FOREGROUND):
                    print("Applied R1Q scheduling profile, updated threads:", changed, flush=True)
                    due = next(passes, None)
                elif elapsed > 1200:
                    print("Incomplete desktop, retrying in 60 seconds", flush=True)
                    due = elapsed + 60
            time.sleep(5)
