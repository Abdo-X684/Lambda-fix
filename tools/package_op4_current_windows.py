#!/usr/bin/env python3
"""Package matching MSVC client/server with current UI resources, without retail assets."""
import argparse, hashlib, json, zipfile
from pathlib import Path
R=Path(__file__).resolve().parents[1]
B=R/'downloads/v0.1.8-beta-rc1/lambda-fix-windows-0.1.8-beta-rc1.zip'
parser = argparse.ArgumentParser()
parser.add_argument('--evidence', default='build-evidence/op4-weapon-prediction')
parser.add_argument('--output', default='dist/lambda-fix-windows-op4-current.zip')
args = parser.parse_args()
E=R/args.evidence
O=R/args.output
def sha(b): return hashlib.sha256(b).hexdigest()
e=json.loads((E/'WINDOWS_MANIFEST.json').read_text())
assert len(e['source_commit']) == 40 and e['build_run'].isdigit()
assert sha(B.read_bytes())=='c280fcd79118066233fdcfd159755c318354dcec0f886d9c0e391fcc23214479'
server=(E/'hl.dll').read_bytes(); client=(E/'client.dll').read_bytes()
assert sha(server)==e['sha256'] and sha(client)==e['client']['sha256']
with zipfile.ZipFile(B) as z:
 assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))
 files={n:z.read(n) for n in z.namelist() if n!='MANIFEST.json'}
files['gearbox_addon/dlls/opfor.dll']=server
files['gearbox_addon/cl_dlls/client.dll']=client
# Identify the mod as plain Opposing Force so stock clients match it in the
# server browser and in the Steam master server listing.
liblist = files['gearbox_addon/liblist.gam'].decode('utf-8')
assert 'game "Opposing Force"' not in liblist
liblist = liblist.replace('game "BugfixedHL + Opposing Force"', 'game "Opposing Force"')
assert 'gamedll "dlls\\opfor.dll"' in liblist and 'fallback_dir "gearbox"' in liblist
files['gearbox_addon/liblist.gam'] = liblist.encode('utf-8')
for name in ('HudSubOptionsColors.res','HudSubOptions.res','GeneralSubOptions.res','MoreSubOptions.res'):
 files['gearbox_addon/ui/resource/options/'+name]=(R/'bhl-op4/gamedir/ui/resource/options'/name).read_bytes()
for name in ('OP4_RUN_TIMER_AR.md','OP4_SHOW_TRIGGERS_AR.md','OP4_WEAPONS_HEALTH_AUDIT_AR.md','OP4_GAME_IDENTITY_AR.md'):
 files['docs/'+name]=(R/'docs'/name).read_bytes()
files['docs/README.md']=('''# Lambda-fix experimental Windows build

Requires a legitimate Half-Life and Opposing Force installation. This is an experimental build, not tested in game. It includes the current timer, display settings, trigger visualization, OP4 audit fixes and weapon prediction changes. No retail maps or other retail game assets are included. Back up saves and any existing gearbox_addon folder. See INSTALL.md and the Arabic feature documents for details.

The mod now identifies itself as plain "Opposing Force" in liblist.gam and the server reports the same description, so stock Opposing Force clients no longer see a different game. See OP4_GAME_IDENTITY_AR.md for what this does and does not prove.

Source: https://github.com/Abdo-X684/Lambda-fix/tree/'''+e['source_commit']+'\nBuild: https://github.com/Abdo-X684/Lambda-fix/actions/runs/'+e['build_run']+'\n').encode()
files['docs/INSTALL.md']=b'''# Windows installation

Install Half-Life and Opposing Force first. Back up any existing gearbox_addon folder. Extract into the Half-Life directory so gearbox_addon, gearbox, and valve are siblings. Launch hl.exe -game gearbox_addon -console. Original gearbox assets are used as fallback and are not included. To revert, remove gearbox_addon and restore your backup.

Overwrite the old gearbox_addon folder (or at least its liblist.gam) so the mod announces itself as "Opposing Force" instead of the previous custom name.
'''
files['docs/RUNTIME_TESTS.md']=b'# Runtime testing\n\nThis specific build has not been tested in game. Compilation and static checks do not establish campaign, save/load, or gameplay correctness.\n'
files['docs/SOURCE_CODE.md']=('Source: https://github.com/Abdo-X684/Lambda-fix/tree/'+e['source_commit']+'\nBuild: https://github.com/Abdo-X684/Lambda-fix/actions/runs/'+e['build_run']+'\n').encode()
files['docs/SOURCE_AUDIT.md']=b'See OP4_WEAPONS_HEALTH_AUDIT_AR.md for static audit findings and limitations.\n'
manifest={'kind':'goldsrc-windows-mod-experimental','source_commit':e['source_commit'],'windows_workflow_run':e['build_run'],'in_game_tested':False,'retail_game_assets_included':False,'files':{n:{'bytes':len(b),'sha256':sha(b)} for n,b in sorted(files.items())}}
files['MANIFEST.json']=(json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode()
O.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(O,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
 for name,data in sorted(files.items()):
  zi=zipfile.ZipInfo(name,(2026,1,1,0,0,0));zi.compress_type=zipfile.ZIP_DEFLATED;zi.external_attr=0o644<<16;z.writestr(zi,data)
with zipfile.ZipFile(O) as z: assert z.testzip() is None and not any(n.lower().endswith('.bsp') for n in z.namelist())
O.with_suffix('.zip.sha256').write_text(f'{sha(O.read_bytes())}  {O.name}\n')
print(O,sha(O.read_bytes()),len(files),'files')
