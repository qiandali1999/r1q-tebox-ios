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
        header = b""
        if port == 18089:
            header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 6)
            lines = header.split(b"\r\n")
            method, url, _ = lines[0].split()
            path = url.partition(b"?")[0]
            allowed = {b"/info", b"/health", b"/android", b"/ws/events",
                       b"/android/r1q-ios/screenshot"}
            if method != b"GET" or path not in allowed:
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
                return
            header = b"GET " + url + b" HTTP/1.1\r\nHost: localhost\r\n"
            if path == b"/ws/events":
                keys = [line for line in lines if line.lower().startswith(b"sec-websocket-key:")]
                if len(keys) != 1:
                    return
                header += b"Connection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\n"
                header += keys[0] + b"\r\n\r\n"
            else:
                header += b"Connection: close\r\n\r\n"
        server, upstream = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 4)
        if header:
            upstream.write(header)
            await upstream.drain()
            if path == b"/ws/events":
                response = await asyncio.wait_for(server.readuntil(b"\r\n\r\n"), 6)
                if not response.startswith(b"HTTP/1.1 101 "):
                    return
                writer.write(response)
                await writer.drain()
            else:
                await pump(server, writer)
                return
        tasks = [asyncio.create_task(pump(reader, upstream)),
                 asyncio.create_task(pump(server, writer))]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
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
