#!/usr/bin/python3
"""Weekly root-only LXC discard on the current Proxmox node."""
import json
import socket
import subprocess
import sys


def run(args):
    return subprocess.run(args, check=True, text=True, capture_output=True, timeout=30).stdout


def main():
    node = socket.gethostname().split('.')[0]
    if node not in {'pc6', 'pc7', 'pc8', 'pc9'}:
        raise RuntimeError('Node outside authorized scope')
    guests = json.loads(run(['pvesh', 'get', f'/nodes/{node}/lxc', '--output-format', 'json']))
    failed = []
    for guest in sorted(guests, key=lambda g: int(g['vmid'])):
        vmid = int(guest['vmid'])
        if vmid in {200, 203}:
            print(f'SKIP CT{vmid}: Emby excluded', flush=True)
            continue
        if guest.get('status') != 'running':
            print(f'SKIP CT{vmid}: not running', flush=True)
            continue
        config = json.loads(run(['pvesh', 'get', f'/nodes/{node}/lxc/{vmid}/config', '--output-format', 'json']))
        if config.get('lock'):
            print(f'SKIP CT{vmid}: locked ({config["lock"]})', flush=True)
            continue
        root = config.get('rootfs', '').split(',')[0]
        if root.split(':')[0] not in {'local', 'local-lvm'}:
            print(f'SKIP CT{vmid}: root not on local/local-lvm', flush=True)
            continue
        print(f'TRIM CT{vmid}: {root}', flush=True)
        try:
            subprocess.run(['pct', 'fstrim', str(vmid), '--ignore-mountpoints', '1'], check=True, timeout=300)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            failed.append(vmid)
            print(f'FAILED CT{vmid}: {error}', file=sys.stderr, flush=True)
    print(f'Completed {node}; failed={failed}', flush=True)
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
