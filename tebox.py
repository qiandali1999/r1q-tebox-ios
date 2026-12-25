#!/usr/bin/env python3
"""Expose one iDroid guest to the desktop client on the management Mac."""
import asyncio
import os
import signal
import socket
import subprocess
import sys

from viewer import pump


def drop_privileges():
    os.setgroups([])
    os.setgid(65534)
    os.setuid(65534)


def isolate_sdk():
    os.chroot("client")
    os.chdir("/")
    drop_privileges()


async def relay(reader, writer):
    upstream = None
    tasks = []
    try:
        if writer.get_extra_info("peername")[0] != allowed_mac:
            return
        port = writer.get_extra_info("sockname")[1]
        # Management traffic goes through the local iOS adapter. It dispatches
        # list/events to SDK 19, newer device controls to SDK 27.
        upstream_port = {18089: 18090, 30001: 18091}.get(port, port)
        server, upstream = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", upstream_port), 4
        )
        tasks = [asyncio.create_task(pump(reader, upstream)),
                 asyncio.create_task(pump(server, writer))]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        if port in (18089, 30001) and tasks[0] in done and not tasks[1].done():
            upstream.write_eof()
            await asyncio.wait_for(tasks[1], timeout=180)
    except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        writer.close()
        if upstream:
            upstream.close()


async def forward_controls(local, guest):
    loop = asyncio.get_running_loop()
    peer = None

    async def replies():
        while True:
            try:
                data = await loop.sock_recv(guest, 65535)
            except ConnectionRefusedError:
                continue
            if peer:
                await loop.sock_sendto(local, data, peer)

    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(replies())
        while True:
            data, source = await loop.sock_recvfrom(local, 65535)
            if source[0] == allowed_mac:
                peer = source
                try:
                    await loop.sock_sendall(guest, data)
                except ConnectionRefusedError:
                    continue


async def serve(listeners, sdk, local, guest):
    loop = asyncio.get_running_loop()
    stopped = asyncio.Event()
    loop.add_signal_handler(signal.SIGTERM, stopped.set)
    servers = [await asyncio.start_server(relay, sock=sock) for sock in listeners]
    controls = asyncio.create_task(forward_controls(local, guest))
    try:
        while sdk.poll() is None and not stopped.is_set():
            if controls.done():
                controls.result()
            try:
                await asyncio.wait_for(stopped.wait(), 2)
            except TimeoutError:
                continue
    finally:
        controls.cancel()
        await asyncio.gather(controls, return_exceptions=True)
        for server in servers:
            server.close()


if __name__ == "__main__":
    _, pid, address, allowed_mac = sys.argv
    # The sockets stay on the host. Outbound connections use the guest namespace.
    listeners = [socket.create_server((address, port)) for port in (18089, 9901, 9904)]
    if os.path.isfile("client-upload.enabled"):
        try:
            listeners.append(socket.create_server((address, 30001)))
        except OSError as exc:
            print(f"Client upload unavailable on 30001: {exc}", file=sys.stderr)
    local = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    local.bind((address, 9905))
    local.setblocking(False)
    with open(f"/proc/{int(pid)}/ns/net", "rb") as namespace:
        os.setns(namespace.fileno(), os.CLONE_NEWNET)
    guest = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    guest.connect(("127.0.0.1", 9905))
    guest.setblocking(False)
    with subprocess.Popen(["/tobox_player"], preexec_fn=isolate_sdk, env={"PATH": "/"}) as sdk:
        try:
            os.chdir("/")
            drop_privileges()
            asyncio.run(serve(listeners, sdk, local, guest))
        finally:
            sdk.terminate()
            try:
                sdk.wait(timeout=4)
            except subprocess.TimeoutExpired:
                sdk.kill()
