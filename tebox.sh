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

remove_rule() {
    if iptables -t nat -C PREROUTING "${rule[@]}" 2>/dev/null; then
        iptables -t nat -D PREROUTING "${rule[@]}"
    fi
}

stop_processes() {
    if running; then
        kill "$pid"
        for attempt in {1..50}; do
            if ! running; then break; fi
            sleep 0.1
        done
        if running; then return 1; fi
    fi
    rm -f tebox.pid
    docker exec r1q-ios sh -c '
        if [ -s /tmp/r1q-bridge.pid ]; then
            pid=$(cat /tmp/r1q-bridge.pid)
            if [ "$(readlink /proc/$pid/exe)" = /tmp/r1q-bridge ]; then
                kill "$pid"
            fi
            rm -f /tmp/r1q-bridge.pid
        fi' 2>/dev/null || true
}

stop_client() {
    if [ -f .network-active ]; then
        set_rule .network-active
    else
        set_rule network.conf
    fi
    remove_rule
    rm -f .network-active
    stop_processes
}

case "${1:-status}" in
    start)
        guest=$(docker inspect -f '{{.State.Pid}}' r1q-ios)
        [ "$guest" -gt 0 ]
        [ -x client/tobox_player ]
        [ -x bridge/r1q-bridge ] || { echo "Missing bridge/r1q-bridge" >&2; exit 1; }
        set_rule network.conf
        if [ -f .network-active ]; then
            expected="$host $mac"
            set_rule .network-active
            if [ "$host $mac" != "$expected" ]; then
                remove_rule
                set_rule network.conf
            fi
        fi
        printf 'BOX_IP=%s\nCLIENT_IP=%s\n' "$host" "$mac" >.network-active
        trap stop_client ERR
        # Keep reconnecting clients away from the stock SDK during a restart.
        if ! iptables -t nat -C PREROUTING "${rule[@]}" 2>/dev/null; then
            iptables -t nat -I PREROUTING 1 "${rule[@]}"
        fi
        stop_processes
        docker cp bridge/r1q-bridge r1q-ios:/tmp/r1q-bridge.new
        docker exec r1q-ios mv -f /tmp/r1q-bridge.new /tmp/r1q-bridge
        docker exec -d r1q-ios sh -c '
            echo $$ >/tmp/r1q-bridge.pid
            exec /tmp/r1q-bridge >/tmp/r1q-bridge.log 2>&1'
        nohup python3 -B tebox.py "$guest" "$host" "$mac" </dev/null >tebox.log 2>&1 &
        echo "$!" >tebox.pid
        for attempt in {1..30}; do
            if nsenter -t "$guest" -n curl -fs --max-time 1 127.0.0.1:18090/health >/dev/null; then break; fi
            sleep 0.2
        done
        running
        nsenter -t "$guest" -n curl -fsS --max-time 2 127.0.0.1:18090/health
        if [ -f client-upload.enabled ]; then
            nsenter -t "$guest" -n curl -sS --max-time 2 -o /dev/null 127.0.0.1:18091/
        fi
        ;;
    stop) stop_client ;;
    status)
        set_rule .network-active
        running
        iptables -t nat -C PREROUTING "${rule[@]}"
        guest=$(docker inspect -f '{{.State.Pid}}' r1q-ios)
        nsenter -t "$guest" -n curl -fsS --max-time 5 127.0.0.1:18090/android
        ;;
    *) exit 2 ;;
esac
