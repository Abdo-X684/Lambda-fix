#!/usr/bin/env python3
"""Inventory BHL-origin files using provenance; candidate OP4 names are hints only.

No behavioral equivalence, preprocessor activation, ABI, or runtime is inferred.
"""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import json

ROOT = Path(__file__).resolve().parents[1]
TREE = ROOT / 'bhl-op4'
REFERENCE = ROOT / '.cache/upstreams/op4'


def category(path):
    if path.startswith('src/game/server/'): return 'server'
    if path.startswith('src/game/client/'): return 'client'
    if '/pm_shared/' in path: return 'movement'
    if path.startswith('src/game/shared/'): return 'shared'
    if path.startswith('gamedir/'): return 'game_data_ui'
    return 'other'


def reference_candidates(path):
    name = Path(path).name
    cat = category(path)
    folder = {'server': 'dlls', 'client': 'cl_dll', 'movement': 'pm_shared'}.get(cat)
    if not folder or not REFERENCE.is_dir(): return []
    # Only exact filenames, not proof that different implementations correspond.
    return [str(p.relative_to(REFERENCE)) for p in sorted((REFERENCE / folder).glob(name)) if p.is_file()]


def inventory():
    prov = json.loads((TREE / 'PROVENANCE.json').read_text())
    rows = []
    for path, rec in sorted(prov['files'].items()):
        if rec.get('origin') != 'bugfixhl': continue
        rows.append({'path': path, 'category': category(path), 'action': rec.get('action'),
                     'op4_same_name_candidates': reference_candidates(path),
                     'merge_rules': rec.get('merge_rules', [])})
    groups = defaultdict(Counter)
    for row in rows: groups[row['category']][row['action']] += 1
    return {'scope': 'BHL-origin provenance entries only, including headers and non-code files',
            'reference_cache_present': REFERENCE.is_dir(),
            'total_bhl_origin': len(rows),
            'counts_by_category_and_action': {k: dict(sorted(v.items())) for k,v in sorted(groups.items())},
            'with_same_name_op4_candidate': sum(bool(r['op4_same_name_candidates']) for r in rows),
            'limitations': 'Provenance is file-level, not proof of every inherited behavior. Exact names can be false matches; no inference of compilation, runtime, completeness, or equivalence.',
            'files': rows}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--summary', action='store_true', help='omit per-file inventory')
    args = parser.parse_args()
    result = inventory()
    if args.summary: del result['files']
    print(json.dumps(result, ensure_ascii=False, indent=2))
