#!/usr/bin/env python3
"""Text-only inventory of OP4 entity links and shared-file asset/save differences.

Requires the pinned OP4 cache. This is not a compiler, map, or runtime audit:
conditional compilation, aliases, inherited fields and other translation units
may make apparent differences benign. No original game assets are needed.
"""
from pathlib import Path
import json, re
ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / '.cache/upstreams/op4/dlls'
SERVER = ROOT / 'bhl-op4/src/game/server'

def clean(s): return re.sub(r'/\*.*?\*/|//[^\n]*', '', s, flags=re.S)
def read(p): return p.read_text(errors='replace')
def links(s): return set(re.findall(r'LINK_ENTITY_TO_CLASS\s*\(\s*(\w+)', clean(s)))
def fields(s): return set(re.findall(r'DEFINE_(?:FIELD|ARRAY)\s*\(\s*(\w+)\s*,\s*(\w+)', clean(s)))
def models(s): return set(re.findall(r'"(models/[^"\s]+\.mdl)"', clean(s), re.I))
def run():
    if not REF.is_dir(): raise SystemExit('Fetch pinned upstreams first: python3 -m merge.cli fetch')
    sources = re.findall(r'(?m)^\s*([\w./-]+\.cpp)\s*$', read(SERVER / 'CMakeLists.txt'))
    compiled = [SERVER / n for n in sources if (SERVER / n).is_file()]
    ref_links = set().union(*(links(read(p)) for p in REF.rglob('*.cpp')))
    merged_links = set().union(*(links(read(p)) for p in compiled))
    asset_differences, field_differences = {}, {}
    for ref in sorted(REF.glob('*.cpp')):
        merged = SERVER / ref.name
        if not merged.is_file(): continue
        r, m = read(ref), read(merged)
        assets = sorted(models(r) - models(m))
        missing_fields = sorted('/'.join(v) for v in fields(r) - fields(m))
        if assets: asset_differences[ref.name] = assets
        if missing_fields: field_differences[ref.name] = missing_fields
    return {'reference_link_count': len(ref_links), 'merged_link_count': len(merged_links),
            'reference_links_not_found_in_compiled_source_text': sorted(ref_links - merged_links),
            'shared_file_reference_model_literals_not_in_same_file': asset_differences,
            'shared_file_reference_save_fields_not_in_same_file': field_differences,
            'limitations': 'Text scan; may include inactive code and misses inheritance, other source files and runtime behavior.'}
if __name__ == '__main__': print(json.dumps(run(), indent=2))
