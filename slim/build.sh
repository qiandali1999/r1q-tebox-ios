#!/bin/bash
set -euo pipefail
cd /mmc/tebox/r1q-ios
umask 022
[[ $EUID == 0 ]]
test "$(cat base/.source-sha256)" = e1f911898f69c49c7f85c76871a0c11edf87b744c05e101d708833eeb631a9e3
test -f cache/.idroid-extracted
tar --version | grep -q 'GNU tar'
command -v pigz >/dev/null
cp --version | grep -q 'GNU coreutils'
python3 - <<'PY'
import shutil
if shutil.disk_usage('.').free < 60 * 1024**3:
    raise SystemExit("Keep at least 60 GiB free for the build and more for instance data.")
PY
exclude=()
while read -r name; do
    [[ "$name" =~ ^[A-Za-z]+$ ]]
    test -f "cache/root/Applications/$name.app/Info.plist"
    exclude+=("--exclude=./Applications/$name.app")
done <slim/apps.txt
test "${#exclude[@]}" -eq 26
mkdir slim-build
mkdir slim-build/root
echo "Packing system.img"
tar --format=pax --pax-option=delete=atime,delete=ctime --xattrs --xattrs-include='*' \
    --numeric-owner "${exclude[@]}" -C cache/root -cf - . |
    pigz -n -1 -p 6 >slim-build/system.img.part
mv slim-build/system.img.part slim-build/system.img
echo "Checking the extracted tree"
pigz -dc slim-build/system.img |
    tar --extract --xattrs --xattrs-include='*' --numeric-owner --same-permissions \
        --directory=slim-build/root -f -
python3 -u slim/verify.py
python3 -u slim/package.py
