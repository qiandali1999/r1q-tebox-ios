#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import zipfile

work = Path('/mmc/tebox/r1q-ios')
archive = Path('ios.zip')
image_hashes = {
    'e1f911898f69c49c7f85c76871a0c11edf87b744c05e101d708833eeb631a9e3',
    '03db9ce6a3201c65cba8b40030abea7088abf416b2a37860077ed779a8e37d19',
}
required = {'vendor.img', 'system.img', 'initramfs.img'}

def verify_zip():
    checksum = hashlib.sha256()
    with archive.open('rb') as src:
        for chunk in iter(lambda: src.read(4 * 1024**2), b''):
            checksum.update(chunk)
    digest = checksum.hexdigest()
    if digest not in image_hashes:
        raise ValueError('iOS zip digest mismatch')
    return digest

def unpack():
    target = Path('base')
    tmp = Path('base-unpacking')
    if target.exists():
        installed = (target / '.source-sha256').read_text().strip()
        check_base()
        if archive.is_file() and verify_zip() != installed:
            raise ValueError('installed image differs from ios.zip')
        return
    image_hash = verify_zip()
    with zipfile.ZipFile(archive) as bundle:
        if len(bundle.infolist()) != 3 or set(bundle.namelist()) != required:
            raise ValueError('unexpected zip members')
        if json.loads(bundle.read('vendor.img')).get('runtime') != 'idroid':
            raise ValueError('unexpected runtime')
        if shutil.disk_usage('.').free < 60 * 1024**3:
            raise OSError('insufficient disk space')
        tmp.mkdir(exist_ok=True)
        for name in sorted(required):
            print(time.strftime('%T'), 'unpack', name, flush=True)
            with bundle.open(name) as source, (tmp / name).open('wb') as out:
                shutil.copyfileobj(source, out, length=4*1024**2)
                out.flush()
                os.fsync(out.fileno())
    (tmp / '.source-sha256').write_text(image_hash + '\n')
    tmp.rename(target)
    print(time.strftime('%T'), 'base ready', flush=True)

def check_base():
    root = Path('base')
    digest = (root / '.source-sha256').read_text().strip()
    if digest not in image_hashes:
        report = json.loads((root / '.local-build.json').read_text())
        if digest != report['zip'] or not (root / '.slim.json').is_file():
            raise ValueError('Unknown local build')
        for name in required:
            with (root / name).open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != report[name]:
                    raise ValueError(f'Local image checksum mismatch: {name}')
    if not all((root / name).is_file() for name in required):
        raise ValueError('Incomplete base directory')
    if json.loads((root / 'vendor.img').read_bytes()).get('runtime') != 'idroid':
        raise ValueError('Unexpected runtime')


if __name__ == '__main__':
    os.chdir(work)
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='Check the prepared image without unpacking')
    args = parser.parse_args()
    if not args.check:
        unpack()
    check_base()
