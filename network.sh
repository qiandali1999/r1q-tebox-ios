#!/bin/bash
# Read only the two IPv4 settings. Never execute values from the configuration.
load_network() {
    local file="$1" pair
    pair=$(python3 - "$file" <<'PY'
from ipaddress import IPv4Address
from pathlib import Path
import sys

file = Path(sys.argv[1])
if not file.is_file():
    sys.exit(f"Missing {file}. Copy network.conf.example to network.conf first.")
values = {}
for raw in file.read_text().splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    key, _, value = line.partition("=")
    if key not in {"BOX_IP", "CLIENT_IP"} or key in values:
        sys.exit(f"Unknown or repeated key: {key}")
    ip = IPv4Address(value.strip())
    if ip.is_unspecified or ip.is_multicast or ip.is_loopback or ip.is_reserved:
        sys.exit(f"Invalid unicast address: {ip}")
    values[key] = ip
if len(set(values.values())) != 2:
    sys.exit("Provide different BOX_IP and CLIENT_IP addresses.")
print(values["BOX_IP"], values["CLIENT_IP"])
PY
    ) || return 1
    read -r host mac <<<"$pair"
}
