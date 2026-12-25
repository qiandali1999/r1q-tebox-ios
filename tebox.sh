#!/bin/bash
set -eu
cd /mmc/tebox/r1q-ios
source ./network.sh

# Keep the original NAT rule removable even when network.conf has changed.
set_rule() {
    load_network "$1"
    rule=(-s "$mac" -d "$host" -p tcp --dport 8088 -m comment --comment r1q-ios-client -j REDIRECT --to-ports 18089)
}

running() {
    [ -s tebox.pid ] || return 1
    read -r pid <tebox.pid
    [[ "$pid" =~ ^[0-9]+$ ]] && grep -aq 'tebox.py' "/proc/$pid/cmdline" 2>/dev/null
}

stop_client() {
    if [ -f .network-active ]; then
        set_rule .network-active
    else
        set_rule network.conf
    fi
    if iptables -t nat -C PREROUTING "${rule[@]}" 2>/dev/null; then
        iptables -t nat -D PREROUTING "${rule[@]}"
    fi
    if running; then
        kill "$pid"
        for attempt in {1..50}; do
            if ! running; then break; fi
            sleep 0.1
        done
        if running; then return 1; fi
    fi
    rm -f tebox.pid .network-active
}

case "${1:-status}" in
    start)
        guest=$(docker inspect -f '{{.State.Pid}}' r1q-ios)
        [ "$guest" -gt 0 ]
        [ -x client/tobox_player ]
        stop_client
        set_rule network.conf
        printf 'BOX_IP=%s\nCLIENT_IP=%s\n' "$host" "$mac" >.network-active
        trap stop_client ERR
        nohup python3 -B tebox.py "$guest" "$host" "$mac" </dev/null >tebox.log 2>&1 &
        echo "$!" >tebox.pid
        for attempt in {1..30}; do
            if nsenter -t "$guest" -n curl -fs --max-time 1 127.0.0.1:18089/health >/dev/null; then break; fi
            sleep 0.2
        done
        running
        nsenter -t "$guest" -n curl -fsS --max-time 2 127.0.0.1:18089/health
        iptables -t nat -I PREROUTING 1 "${rule[@]}"
        ;;
    stop) stop_client ;;
    status)
        set_rule .network-active
        running
        iptables -t nat -C PREROUTING "${rule[@]}"
        guest=$(docker inspect -f '{{.State.Pid}}' r1q-ios)
        nsenter -t "$guest" -n curl -fsS --max-time 5 127.0.0.1:18089/android
        ;;
    *) exit 2 ;;
esac
