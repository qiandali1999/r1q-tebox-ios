#!/usr/bin/env python3
"""Apply the R1Q V3 scheduling profile inside the iDroid container."""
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
    deadline = time.monotonic() + 1200
    while time.monotonic() < deadline:
        if READY.exists():
            found, changed = tune()
            if found == set(FOREGROUND):
                print("Applied R1Q scheduling profile, updated threads:", changed, flush=True)
                break
        time.sleep(5)
    else:
        raise SystemExit("Timed out waiting for the iOS desktop")

    # SpringBoard, widgets and the encoder create more workers after login.
    for delay in (30, 90, 120):
        time.sleep(delay)
        if not READY.exists():
            break
        _, changed = tune()
        print("Follow-up scheduling pass, updated threads:", changed, flush=True)
