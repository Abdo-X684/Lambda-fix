#!/usr/bin/env python3
"""Compare skill health assignments and skill cvar mappings against cached OP4 Updated.

Static source comparison only: does not establish runtime values, entity spawn paths,
map overrides, damage, or behavioral equivalence.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / '.cache/upstreams/op4/dlls'
MERGED = ROOT / 'bhl-op4/src/game/server'
ASSIGN = re.compile(r'(?:pev->health|pev->max_health)\s*=\s*([^;]+)')
SKILL = re.compile(r'gSkillData\.(\w+)\s*=\s*GetSkillCvar\("([^"]+)"\)')

def run():
    if not REF.is_dir():
        raise FileNotFoundError('Fetch pinned OP4 upstream first: python3 -m merge.cli fetch')
    ref = dict(SKILL.findall((REF / 'gamerules.cpp').read_text()))
    actual = dict(SKILL.findall((MERGED / 'gamerules.cpp').read_text()))
    mismatches = [(k, v, actual.get(k)) for k, v in ref.items() if actual.get(k) != v]
    reviewed = []
    missing = []
    differences = []
    for p in sorted(REF.glob('*.cpp')):
        source = sorted({x.strip() for x in ASSIGN.findall(p.read_text(errors='replace')) if 'gSkillData' in x})
        if not source:
            continue
        q = MERGED / p.name
        if not q.exists():
            q = MERGED / 'op4/dlls' / p.name
        if not q.exists():
            missing.append(p.name)
            continue
        target = sorted({x.strip() for x in ASSIGN.findall(q.read_text(errors='replace')) if 'gSkillData' in x})
        reviewed.append(p.name)
        if source != target:
            differences.append((p.name, source, target))
    return ref, mismatches, reviewed, missing, differences

if __name__ == '__main__':
    ref, mismatches, reviewed, missing, differences = run()
    print('Skill mappings:', len(ref), 'mismatches:', mismatches)
    print('Files with skill health assignments:', len(reviewed), 'missing:', missing, 'differences:', differences)
    print('Static audit only; runtime skill configs, map overrides and combat not checked.')
