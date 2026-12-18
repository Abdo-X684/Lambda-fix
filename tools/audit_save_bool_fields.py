#!/usr/bin/env python3
"""Find definite class-local C++ bool members saved as 4-byte FIELD_BOOLEAN.

This conservative source scan is not a C++ parser: it misses inherited fields,
macros, deeply nested fields and declarations in complex syntax. False positives remain possible.
BHL's serializer writes FIELD_BOOLEAN as sizeof(int), FIELD_CHARACTER as one byte.
"""
import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'bhl-op4/src/game/server'

def strip(text):
    return re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"', ' ', text, flags=re.S)

def bool_members():
    found = set()
    members = []
    for path in SERVER.rglob('*'):
        if not path.is_file() or path.suffix not in ('.h', '.cpp') or 'reference' in path.parts:
            continue
        text = strip(path.read_text(errors='replace'))
        for match in re.finditer(r'\b(?:class|struct)\s+(\w+)\s*(?:final\s*)?(?:\s*:\s*[^;{]+)?\s*\{', text):
            i, depth = match.end(), 1
            end = i
            while end < len(text) and depth:
                depth += (text[end] == '{') - (text[end] == '}')
                end += 1
            body = text[i:end-1]
            for field in re.findall(r'\bbool\s+(\w+)\s*(?:=[^;]*)?;', body):
                found.add((match.group(1), field))
            for typ, field in re.findall(r'\b([A-Za-z_]\w*)\s+(\w+)\s*;', body):
                members.append((match.group(1), field, typ))
    # Resolve one level of struct members, e.g. CRopeSample::m_Data.flag.
    direct = set(found)
    for owner, member, typ in members:
        for cls, field in direct:
            if cls == typ:
                found.add((owner, member + '.' + field))
    return found

def find():
    defs = bool_members()
    paths = re.findall(r'(?m)^\s*([\w./-]+\.cpp)\s*$', (SERVER / 'CMakeLists.txt').read_text())
    results = []
    for path in (SERVER / name for name in paths):
        if not path.is_file(): continue
        for cls, field in re.findall(r'DEFINE_FIELD\s*\(\s*(\w+)\s*,\s*([\w.]+)\s*,\s*FIELD_BOOLEAN\s*\)', strip(path.read_text(errors='replace'))):
            if (cls, field) in defs:
                results.append((str(path.relative_to(SERVER)), cls, field))
    return results

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    results = find()
    for result in results: print(': '.join(result))
    print(f'{len(results)} potential one-byte bool/4-byte save mismatches')
    if args.check and results: raise SystemExit(1)
