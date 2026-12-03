#!/usr/bin/env python3
"""Static OP4 Updated health/weapon audit; no runtime or retail data required.

Requires pinned OP4 cache. Emits findings, not a claim of in-game equivalence.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
import audit_op4_health

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / '.cache/upstreams/op4/dlls'
SERVER = ROOT / 'bhl-op4/src/game/server'
CLIENT = ROOT / 'bhl-op4/src/game/client'

def uncomment(text):
    return re.sub(r'/\*.*?\*/|//[^\n]*', '', text, flags=re.S)

def registrations(text):
    text = uncomment(text)
    result = set(re.findall(r'CVAR_REGISTER\s*\(\s*&\s*(sk_\w+)\s*\)', text))
    for name in re.findall(r'(?m)^\s*REGISTER_SKILL_CVARS\(\s*(\w+)\s*\)', text):
        result.update(f'sk_{name}{level}' for level in range(1, 4))
    return result

def compiled_weapon_links():
    # Inspect only CMake-listed server .cpp files, avoiding reference and unused code.
    cmake = (SERVER / 'CMakeLists.txt').read_text()
    files = re.findall(r'(?m)^\s*([\w./-]+\.cpp)\s*$', cmake)
    result = set()
    for name in files:
        p = SERVER / name
        if p.is_file():
            result.update(re.findall(r'LINK_ENTITY_TO_CLASS\s*\(\s*((?:weapon|ammo)_\w+)\s*,', uncomment(p.read_text(errors='replace'))))
    return result

def reference_weapon_links():
    found = set()
    for p in REFERENCE.rglob('*.cpp'):
        found.update(re.findall(r'LINK_ENTITY_TO_CLASS\s*\(\s*((?:weapon|ammo)_\w+)\s*,', uncomment(p.read_text(errors='replace'))))
    return found

def manual_findings():
    findings = []
    aflock = (SERVER / 'aflock.cpp').read_text()
    if 'pev->takedamage = DAMAGE_YES;\n\tpev->health = 10;' not in aflock:
        findings.append('Flyer health/damage differs from OP4 Updated')
    props = (SERVER / 'islave.cpp').read_text()
    for name in ('monster_houndeye_dead', 'monster_alien_slave_dead', 'monster_skeleton_dead'):
        if f'LINK_ENTITY_TO_CLASS({name},' not in props:
            findings.append(f'Missing dead prop: {name}')
    rpg = (SERVER / 'rpg.cpp').read_text()
    if 'p->iFlags = ITEM_FLAG_NOAUTOSWITCHTO;' in rpg:
        findings.append('RPG prevents auto-switch unlike OP4 Updated')
    return findings

def run():
    ref, mappings, health, missing, diffs = audit_op4_health.run()
    ref_regs = registrations((REFERENCE / 'game.cpp').read_text())
    merged_regs = registrations((SERVER / 'game.cpp').read_text())
    # Other compatibility registration units can also declare regular CVAR_REGISTER calls.
    for p in (SERVER / 'op4').glob('*.cpp'):
        merged_regs |= registrations(p.read_text(errors='replace'))
    ref_weapons = reference_weapon_links()
    merged_weapons = compiled_weapon_links()
    return {
        'scope': 'Static comparison against pinned OP4 Updated, not original retail or runtime',
        'health_skill_files_compared': len(health), 'health_skill_files_missing': missing,
        'health_skill_assignment_differences': diffs,
        'skill_mapping_total': len(ref), 'skill_mapping_differences': mappings,
        'skill_registrations_in_reference_including_macro_expansion': len(ref_regs),
        'reference_skill_registrations_missing_in_merged': sorted(ref_regs - merged_regs),
        'reference_weapon_and_ammo_links_seen': len(ref_weapons),
        'reference_weapon_and_ammo_links_missing_from_cmake_sources': sorted(ref_weapons - merged_weapons),
        'manual_findings': manual_findings(),
    }

if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False, indent=2))
