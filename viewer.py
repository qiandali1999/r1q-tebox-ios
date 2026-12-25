#!/usr/bin/env python3
import asyncio
import os
import sys
import ipaddress

port = 19902

async def pump(source, dest):
    while data := await source.read(65536):
        dest.write(data)
        await dest.drain()

async def handle(reader, writer):
    upstream = None
    tasks = []
    try:
        if writer.get_extra_info("peername")[0] != client:
            return
        head = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), timeout=6)
        lines = head.decode('latin1').split('\r\n')
        method, path, _ = lines[0].split()
        headers = {k.lower(): v.strip() for k,v in
                   (line.split(':',1) for line in lines[1:] if ':' in line)}
        host = f'{address}:{port}'
        if method != 'GET' or path not in ('/', '/ws') or headers.get('host') != host:
            writer.write(b'HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
            await writer.drain()
            return
        if path == '/ws' and headers.get('origin') != 'http://' + host:
            return
        server, upstream = await asyncio.wait_for(asyncio.open_connection(target,9902),timeout=5)
        upstream.write(head)
        await upstream.drain()
        tasks = [asyncio.create_task(pump(reader,upstream)),
                 asyncio.create_task(pump(server,writer))]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except (OSError,ValueError,asyncio.IncompleteReadError,asyncio.LimitOverrunError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        writer.close()
        if upstream:
            upstream.close()

async def main():
    server = await asyncio.start_server(handle,address,port)
    async with server:
        await server.serve_forever()

if __name__ == '__main__':
    target, address, client = (str(ipaddress.IPv4Address(value)) for value in sys.argv[1:])
    if not ipaddress.ip_address(target).is_private:
        raise ValueError(target)
    os.chdir('/')
    os.setgroups([])
    os.setgid(65534)
    os.setuid(65534)
    asyncio.run(main())
