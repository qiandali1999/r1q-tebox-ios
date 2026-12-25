#!/bin/bash
set -eu
cd /mmc/tebox/r1q-ios
work=$PWD
source ./network.sh
image=$(cat runtime.txt)
name=r1q-ios
start_display() {
    nohup docker exec -i "$name" python3 - <performance.py >performance.log 2>&1 &
    start_viewer
    ./tebox.sh start
}

start_viewer() {
    stop_viewer
    local ip
    ip=$(docker inspect "$name" --format '{{.NetworkSettings.Networks.bridge.IPAddress}}')
    nohup python3 viewer.py "$ip" "$host" "$mac" </dev/null >viewer.log 2>&1 &
    local pid=$!
    echo "$pid" >viewer.pid
    sleep 1
    if ! kill -0 "$pid" 2>/dev/null; then
        cat viewer.log >&2
        exit 1
    fi
}

stop_viewer() {
    if [ -f viewer.pid ]; then
        local pid
        read -r pid <viewer.pid
        if [[ "$pid" =~ ^[0-9]+$ ]] && [ -f "/proc/$pid/cmdline" ] && grep -aq 'viewer.py' "/proc/$pid/cmdline"; then
            kill "$pid" || true
        fi
        rm -f viewer.pid
    fi
}

case "${1:-status}" in
  start)
    load_network network.conf
    test -x client/tobox_player
    test -x bridge/r1q-bridge
    if docker container inspect "$name" >/dev/null 2>&1; then
      [ "$(docker inspect -f '{{index .Config.Labels "r1q.workspace"}}' "$name")" = "$work" ]
      if [ "$(docker inspect -f '{{.State.Running}}' "$name")" != true ]; then
        python3 prepare.py --check
        rm -f instance/upper/private/var/idroid/home-ready
        docker start "$name"
      fi
      start_display
      exit
    fi
    python3 prepare.py --check
    echo '3501ba550f3e6f1fda8d2a703f3820259bf433c900b085844ac625fb1e3f7aa6  gpu/g610.so' | sha256sum -c -
    mkdir -p cache instance
    rm -f instance/upper/private/var/idroid/home-ready
    docker run -d --pull never --name "$name" --label "r1q.workspace=$work" \
      --network bridge -p 127.0.0.1:18088:8088/tcp \
      -p 127.0.0.1:19901:9901/tcp -p 127.0.0.1:19905:9905/tcp \
      --cpus 8 --memory 12g --memory-swap 16g --shm-size 2g --ulimit nice=40:40 \
      --security-opt no-new-privileges --cap-add SYS_ADMIN --cap-add SYS_NICE \
      --device /dev/mali0 --device /dev/dri/card0 --device /dev/dri/renderD128 \
      --device /dev/dri/renderD129 --device /dev/dma_heap/system \
      -v "$work/base:/base:ro" -v "$work/cache:/base-cache" -v "$work/instance:/data" \
      -v "$work/gpu/g610.so:/opt/cixgpu-pro/lib/aarch64-linux-gnu/libmali.so.0.54.1:ro" \
      -e TEBOX_RUNTIME=idroid -e TEBOX_AUTOSTART="$name" \
      -e TEBOX_GRPC_ADDR=127.0.0.1:50051 -e TEBOX_CONTROL_ADDR=0.0.0.0:9905 \
      -e SMP=4 -e MEM=8192 -e USERDATA_MB=16384 -e TMPDIR=/tmp \
      -e IDROID_NO_HW_DECODER=1 -e IDROID_REFRESH_HZ=30 \
      --log-opt max-size=8m --log-opt max-file=3 \
      --entrypoint /bin/bash "$image" -c '
        cd /opt/tobox
        ./tobox_player >/tmp/sdk.log 2>&1 &
        exec /usr/local/bin/entrypoint-bundle.sh'
    start_display
    ;;
  stop)
    [ "$(docker inspect -f '{{index .Config.Labels "r1q.workspace"}}' "$name")" = "$work" ]
    ./tebox.sh stop
    stop_viewer
    docker stop -t 45 "$name"
    ;;
  status)
    docker inspect --format '{{.State.Status}} {{.State.StartedAt}}' "$name"
    curl -fsS --max-time 5 http://127.0.0.1:18088/info
    echo
    echo "sys.boot_completed"
    docker exec "$name" /opt/idroid/bin/adb shell getprop sys.boot_completed
    curl -sS --max-time 8 -o /dev/null -w 'Preview HTTP %{http_code} %{content_type}\n' "http://127.0.0.1:18088/android/$name/screenshot?width=320"
    echo "TeBox"
    ./tebox.sh status
    load_network network.conf
    echo
    if [ -s viewer.pid ]; then
        read -r pid <viewer.pid
        if [[ "$pid" =~ ^[0-9]+$ ]] && grep -aq 'viewer.py' "/proc/$pid/cmdline"; then
            echo "Viewer http://$host:19902/"
        fi
    fi
    ;;
  *)
    echo "usage: $0 start|stop|status" >&2
    exit 2
    ;;
esac
