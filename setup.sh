#!/bin/bash
set -euo pipefail
cd /mmc/tebox/r1q-ios
source ./network.sh
load_network network.conf
[[ $EUID == 0 ]] || { echo "Run on R1Q as root" >&2; exit 1; }
for tool in docker python3 nsenter iptables curl sha256sum; do
    command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
python3 - "$host" <<'PY'
import os
import socket
import sys

if sys.version_info < (3, 12) or not hasattr(os, 'setns'):
    sys.exit("Python 3.12+ with os.setns required")
if not set(range(8)).issubset(os.sched_getaffinity(0)):
    sys.exit("CPU 0-7 required for this profile")
with socket.socket() as probe:
    probe.bind((sys.argv[1], 0))
PY
for device in /dev/mali0 /dev/dri/card0 /dev/dri/renderD128 /dev/dri/renderD129 /dev/dma_heap/system; do
    [[ -c "$device" ]] || { echo "Missing device $device" >&2; exit 1; }
done
docker info >/dev/null
docker image inspect "$(cat runtime.txt)" >/dev/null
sdk=/home/user/tobox_player/tobox_player
echo "fbb4d2c111fdd631fbfa7b41f06ebcc422d28f1ae6dfdea1e3ea482287334b4f  $sdk" | sha256sum -c -
echo '3501ba550f3e6f1fda8d2a703f3820259bf433c900b085844ac625fb1e3f7aa6  gpu/g610.so' | sha256sum -c -
test -s client/manifest/config/config.yaml
if [[ ! -x bridge/r1q-bridge ]]; then
    echo "Build the linux/arm64 bridge or extract the release package first." >&2
    exit 1
fi
mkdir -p client/tmp
chmod 755 client client/manifest client/manifest/config
chmod 644 client/manifest/config/config.yaml
chmod 700 client/tmp
chown 65534:65534 client/tmp
cp "$sdk" client/tobox_player.part
chmod 755 client/tobox_player.part
mv client/tobox_player.part client/tobox_player
echo "SDK ready. R1Q $host, client $mac"
