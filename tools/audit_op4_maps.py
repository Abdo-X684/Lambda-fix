#!/usr/bin/env python3
"""Compare GoldSrc BSP entity classnames against exports of a built game DLL.

This is a static inventory, not a gameplay test. Dynamic entity creation,
external map resources, engine-specific entities and campaign completeness
must be investigated separately. No retail files are redistributed.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

TOKEN = re.compile(r'\s*(?:(//[^\n]*(?:\n|$))|([{}])|"((?:\\.|[^"\\])*)")', re.DOTALL)


def entities(path: Path) -> Counter:
    data = path.read_bytes()
    if len(data) < 124:
        raise ValueError(f'{path}: truncated BSP header')
    version, offset, length = struct.unpack_from('<iii', data)
    if version != 30 or offset < 124 or length <= 0 or offset + length > len(data):
        raise ValueError(f'{path}: invalid GoldSrc BSP v30 entity lump')
    text = data[offset:offset + length].rstrip(b'\0').decode('latin-1')
    tokens = []
    pos = 0
    while pos < len(text):
        if text[pos:].strip() == '':
            break
        match = TOKEN.match(text, pos)
        if not match:
            raise ValueError(f'{path}: invalid entity syntax at byte {pos}')
        pos = match.end()
        if match.group(1) is None:
            tokens.append((match.group(2) or 'string', match.group(3)))
    result = Counter()
    i = 0
    while i < len(tokens):
        if tokens[i][0] != '{':
            raise ValueError(f'{path}: expected entity opening brace')
        i += 1
        classname = None
        while i < len(tokens) and tokens[i][0] != '}':
            if i + 1 >= len(tokens) or tokens[i][0] != 'string' or tokens[i+1][0] != 'string':
                raise ValueError(f'{path}: malformed entity key/value')
            if tokens[i][1] == 'classname':
                classname = tokens[i+1][1]
            i += 2
        if i >= len(tokens) or not classname:
            raise ValueError(f'{path}: unclosed entity or missing classname')
        result[classname] += 1
        i += 1
    return result


def exports(binary: Path) -> set[str]:
    # objdump reports PE named exports; nm reports ELF dynamic symbols.
    if binary.read_bytes()[:2] == b'MZ':
        output = subprocess.run(['objdump', '-p', str(binary)], check=True, capture_output=True, text=True).stdout
        marker = '[Ordinal/Name Pointer] Table'
        if marker not in output:
            raise ValueError('PE export table missing')
        lines = output.split(marker, 1)[1].splitlines()
        names = set()
        for line in lines:
            # GNU objdump versions differ in whether they insert blank lines
            # within this table. Ignore those separators rather than treating
            # the first one as the end of the export-name list.
            if not line.strip():
                continue
            m = re.match(r'\s*\[\s*\d+\]\s+(\S+)\s*$', line)
            if m:
                names.add(m.group(1))
            elif names:
                break
    else:
        output = subprocess.run(['nm', '-D', '--defined-only', str(binary)], check=True, capture_output=True, text=True).stdout
        names = {line.split()[-1].split('@', 1)[0] for line in output.splitlines() if len(line.split()) >= 3}
    if not names:
        raise ValueError('no named exports found; wrong binary or export parser')
    return names


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--server', type=Path, required=True)
    p.add_argument('--campaign', action='store_true', help='require every campaign map from data/op4_route.json')
    p.add_argument('maps', type=Path, nargs='+', help='BSP files or directories containing BSPs')
    args = p.parse_args()
    paths = sorted({f for x in args.maps for f in (x.glob('*.bsp') if x.is_dir() else [x])})
    if not paths:
        p.error('no BSP files found')
    try:
        names = exports(args.server)
        maps = {}
        for path in paths:
            counts = entities(path)
            maps[str(path)] = {'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                               'entities': dict(sorted(counts.items())),
                               'missing_exports': sorted(set(counts) - names)}
        missing_campaign = []
        if args.campaign:
            route = json.loads((Path(__file__).resolve().parent.parent / 'data/op4_route.json').read_text())
            expected = {name.lower() for chapter in route['chapters'] for name in chapter['maps']}
            available = {path.stem.lower() for path in paths}
            missing_campaign = sorted(expected - available)
        print(json.dumps({'server': str(args.server), 'server_sha256': hashlib.sha256(args.server.read_bytes()).hexdigest(),
                          'maps': maps, 'missing_campaign_maps': missing_campaign if args.campaign else None,
                          'note': 'Static exported names only; not proof of working behavior or complete campaign.'}, indent=2))
        return 1 if missing_campaign or any(x['missing_exports'] for x in maps.values()) else 0
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        print(f'audit failed: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
