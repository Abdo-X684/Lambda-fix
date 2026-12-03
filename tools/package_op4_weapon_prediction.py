#!/usr/bin/env python3
"""Assemble an explicitly untested Windows mod ZIP from the matching MSVC build.

The pre-existing RC archive supplies the existing resources/licenses only; both
DLLs come from the same verified unified build. This is not a release builder.
"""
from __future__ import annotations
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'downloads/v0.1.8-beta-rc1/lambda-fix-windows-0.1.8-beta-rc1.zip'
BUILD = ROOT / 'build-evidence/op4-weapon-prediction'
OUT = ROOT / 'dist/lambda-fix-windows-op4-weapon-prediction.zip'
BASE_SHA = 'c280fcd79118066233fdcfd159755c318354dcec0f886d9c0e391fcc23214479'


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build() -> None:
    if sha(BASE.read_bytes()) != BASE_SHA:
        raise ValueError('base archive changed; inspect it before repackaging')
    evidence = json.loads((BUILD / 'WINDOWS_MANIFEST.json').read_text())
    server, client = (BUILD / 'hl.dll').read_bytes(), (BUILD / 'client.dll').read_bytes()
    if sha(server) != evidence['sha256'] or sha(client) != evidence['client']['sha256']:
        raise ValueError('MSVC build binaries do not match recorded evidence')
    if evidence['source_commit'] != 'd50056e63430eeb5dc7558244492c88cc330dfa9':
        raise ValueError('unexpected source build')
    with zipfile.ZipFile(BASE) as base:
        if base.testzip() is not None or len(set(base.namelist())) != len(base.namelist()):
            raise ValueError('base zip has invalid or duplicate entries')
        files = {n: base.read(n) for n in base.namelist() if n != 'MANIFEST.json'}
    files['gearbox_addon/dlls/opfor.dll'] = server
    files['gearbox_addon/cl_dlls/client.dll'] = client
    files['gearbox_addon/ui/resource/options/HudSubOptionsColors.res'] = (ROOT / 'bhl-op4/gamedir/ui/resource/options/HudSubOptionsColors.res').read_bytes()
    files['gearbox_addon/ui/resource/options/HudSubOptions.res'] = (ROOT / 'bhl-op4/gamedir/ui/resource/options/HudSubOptions.res').read_bytes()
    files['gearbox_addon/ui/resource/options/GeneralSubOptions.res'] = (ROOT / 'bhl-op4/gamedir/ui/resource/options/GeneralSubOptions.res').read_bytes()
    liblist = files['gearbox_addon/liblist.gam'].decode('utf-8')
    if 'gamedll "dlls\\opfor.dll"' not in liblist or 'fallback_dir "gearbox"' not in liblist:
        raise ValueError('unexpected mod configuration')
    liblist = liblist.replace('version "0.1.8-beta-rc1"', 'version "0.1.8-op4-weapon-prediction"')
    files['gearbox_addon/liblist.gam'] = liblist.encode()
    files['docs/README.md'] = b'''# Lambda-fix: experimental unified Windows build

This package is experimental and has NOT been tested in GoldSrc or Opposing Force. It is not a stable release. The client and merged BHL/OP4 server were built together with MSVC Win32 from source commit d50056e63430eeb5dc7558244492c88cc330dfa9 (GitHub Actions run BUILD_RUN_PLACEHOLDER). The existing five-section interface resources are retained.

This build restores OP4 per-weapon prediction state synchronization for the wrench, Eagle, M249 and Spore Launcher. This has not been tested in game; the cause of unusual wrench behavior is not yet confirmed. It also adds an experimental single-player OP4 speedrun timer with HUD digits at the default BXT-style position, an Advanced HUD visibility checkbox, and an independent color picker in HUD Colors. The layout and menu have not been tested in game. Use lf_timer_start, lf_timer_stop and lf_timer_reset; hud_run_timer 0/1 controls visibility. It attempts to auto-start on of0a0 and stop at the Gene Worm death sequence; frame timing is an approximation and is not identical to BXT. See OP4_RUN_TIMER_AR.md for limitations. This build restores execution of skillopfor.cfg after skill.cfg, as in OP4. The guard encounter in of1a1 and skill configuration loading have not been tested in-game. It experimentally reconciles sniper zoom with server SetFOV while cl_lw prediction is enabled. The earlier sniper and shock changes were reported working by a tester; they have not been tested in-game by the developer. It also adds an embedded English fallback for missing localization tokens and displays all seven OP4 weapon buckets. It also includes OP4 green HUD defaults, the OP4 impulse 101 loadout, and a General settings toggle for the night-vision overlay. It restores OP4 skill values and cancels a stored object boost when the object moves out of range. Actual boost behavior, monster damage, night vision, game stability and campaign coverage have NOT been verified in game or against all retail maps.

Requires Half-Life with a legitimate Opposing Force installation. No retail maps, models, sounds, music or game binaries are included. The mod uses the installed gearbox directory as fallback. See INSTALL.md, RUNTIME_TESTS.md and LICENSES.md.
'''
    files['docs/INSTALL.md'] = b'''# Windows installation

1. Install Half-Life and Opposing Force first. Back up or rename any existing gearbox_addon folder before testing.
2. Extract the archive into the Half-Life folder, so gearbox_addon, gearbox and valve are sibling folders. Do not replace the original gearbox folder.
3. Launch with: hl.exe -game gearbox_addon -console
4. Optional: run tools/setup_op4_media.bat to copy music from your own installation.

This is a Windows-only experimental build. It has not been tested in game. To revert, remove gearbox_addon and restore your backup.
'''
    files['docs/RUNTIME_TESTS.md'] = b'''# Runtime test status

Not tested inside GoldSrc. Launch, interface, object boost, Gonome, save/load, weapons, every campaign map and monster remain unverified in-game. ZIP integrity, executable architecture, selected exports and source-level tests are not gameplay tests. Keep saves and existing installations backed up.
'''
    files['docs/SOURCE_CODE.md'] = b'''# Corresponding source code

Client and server source commit: d50056e63430eeb5dc7558244492c88cc330dfa9
https://github.com/Abdo-X684/Lambda-fix/tree/d50056e63430eeb5dc7558244492c88cc330dfa9
Build: https://github.com/Abdo-X684/Lambda-fix/actions/runs/BUILD_RUN_PLACEHOLDER

Sources are in bhl-op4/, merge/ and tools/; upstream pins are in upstreams.json. See LICENSES.md for licensing and redistribution terms.
'''
    files['docs/SOURCE_AUDIT.md'] = b'''# Build and audit limitations

The server is based on the BHL tree with OP4 code and compatibility changes; it is not the original Gearbox binary. Selected OP4 entity exports, including Gonome, Pit Drone and Gene Worm, were checked in the Windows binary. This does not show that all entities or maps work in game. The OP4 retail BSPs were unavailable, so campaign-wide map coverage remains unverified. See the project engineering reference for detailed source and test status.
'''
    files['docs/OP4_WEAPONS_HEALTH_AUDIT_AR.md'] = (ROOT / 'docs/OP4_WEAPONS_HEALTH_AUDIT_AR.md').read_bytes()
    files['docs/OP4_RUN_TIMER_AR.md'] = (ROOT / 'docs/OP4_RUN_TIMER_AR.md').read_bytes()
    files['docs/README.md'] = files['docs/README.md'].replace(b'BUILD_RUN_PLACEHOLDER', evidence['build_run'].encode())
    files['docs/SOURCE_CODE.md'] = files['docs/SOURCE_CODE.md'].replace(b'BUILD_RUN_PLACEHOLDER', evidence['build_run'].encode())
    manifest = {'kind': 'goldsrc-windows-mod-experimental', 'version': '0.1.8-op4-weapon-prediction',
                'platform': 'windows', 'mod_directory': 'gearbox_addon', 'asset_fallback_directory': 'gearbox',
                'source_commit': evidence['source_commit'], 'windows_workflow_run': evidence['build_run'],
                'in_game_tested': False, 'retail_game_assets_included': False,
                'files': {n: {'bytes': len(b), 'sha256': sha(b)} for n, b in sorted(files.items())}}
    files['MANIFEST.json'] = (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in sorted(files.items()):
            zi = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)
    OUT.with_suffix(OUT.suffix + '.sha256').write_text(f'{sha(OUT.read_bytes())}  {OUT.name}\n')
    print(OUT, sha(OUT.read_bytes()), len(files), 'files')


if __name__ == '__main__':
    build()
