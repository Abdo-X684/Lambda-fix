#!/usr/bin/env python3
"""Package matching MSVC client/server with current UI resources, without retail assets.

Install model (BugfixedHL style, no liblist.gam):

The package ships a ``gearbox_addon`` folder next to the retail ``gearbox``
folder. The engine treats ``<gamedir>_addon`` as an extra content folder when
"Allow custom addon content" is enabled, exactly like BugfixedHL's
``valve_addon``, so the game itself keeps running from the retail ``gearbox``
directory: the game name, the game directory reported to the server browser,
and the Steam app id all stay the retail Opposing Force ones.

Because the folder is only a content folder, it must not contain a
``liblist.gam``: a liblist there would either be ignored or, worse, declare a
second game directory.
"""
import argparse, hashlib, json, sys, zipfile
from pathlib import Path
R=Path(__file__).resolve().parents[1]
if str(R) not in sys.path:
    sys.path.insert(0, str(R))
from tools.package_release import licenses_text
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
# BugfixedHL model: no liblist.gam in the content folder. The retail
# gearbox/liblist.gam stays authoritative, so the game keeps the retail
# identity ("Opposing Force", gamedir "gearbox", Steam app id 50).
assert 'gearbox_addon/liblist.gam' in files
del files['gearbox_addon/liblist.gam']
for name in ('HudSubOptionsColors.res','HudSubOptions.res','GeneralSubOptions.res','MoreSubOptions.res'):
 files['gearbox_addon/ui/resource/options/'+name]=(R/'bhl-op4/gamedir/ui/resource/options'/name).read_bytes()
for name in ('OP4_RUN_TIMER_AR.md','OP4_SHOW_TRIGGERS_AR.md','OP4_WEAPONS_HEALTH_AUDIT_AR.md','OP4_GAME_IDENTITY_AR.md','OP4_USER_MESSAGE_SIZES_AR.md'):
 files['docs/'+name]=(R/'docs'/name).read_bytes()
# The license notice is regenerated here so the shipped copy always matches
# tools/package_release.py:licenses_text(), including the BXT attribution.
files['docs/LICENSES.md']=licenses_text('windows').encode('utf-8')
files['docs/licenses/BXT-MIT.txt']=(R/'licenses'/'BXT-MIT.txt').read_bytes()
files['docs/README.md']=('''# Lambda-fix experimental Windows build

Requires a legitimate Half-Life and Opposing Force installation. This is an experimental build, not tested in game. It includes the current timer, display settings, trigger visualization, OP4 audit fixes and weapon prediction changes. No retail maps or other retail game assets are included. Back up saves and any existing gearbox_addon folder. See INSTALL.md and the Arabic feature documents for details.

This build installs like BugfixedHL: the content lives in a `gearbox_addon` folder next to the retail `gearbox` folder, no `liblist.gam` is shipped, and the game is launched with `-game gearbox`. The server therefore reports the retail Opposing Force identity instead of a separate mod name. See OP4_GAME_IDENTITY_AR.md for the details and for what this does and does not prove.

Source: https://github.com/Abdo-X684/Lambda-fix/tree/'''+e['source_commit']+'\nBuild: https://github.com/Abdo-X684/Lambda-fix/actions/runs/'+e['build_run']+'\n').encode()
files['docs/INSTALL.md']='''# Windows installation

This build uses the BugfixedHL install model and ships **no `liblist.gam`**.

1. Install Half-Life and Opposing Force first.
2. Delete any previous `gearbox_addon` folder: it still contains the old `liblist.gam` and the old custom game name.
3. Extract the archive into the Half-Life directory so `gearbox_addon/`, `gearbox/` and `valve/` are siblings. Nothing inside `gearbox/` or `valve/` is modified and no retail file is overwritten.
4. Start the game once and enable **"Allow custom addon content"** in the video options menu, then quit. The engine then adds `gearbox_addon` as an extra content folder, exactly like BugfixedHL's `valve_addon`.
5. Launch `hl.exe -game gearbox -console`.

The game directory is now the retail `gearbox`, so the game name, the game directory reported to the server browser, and the Steam app id are the retail Opposing Force ones. Without step 4 the game still runs, but it loads the retail Opposing Force DLLs instead of this build.

To revert, delete `gearbox_addon` (and turn the video option off if you like).
'''.encode()
files['docs/RUNTIME_TESTS.md']=b'# Runtime testing\n\nThis specific build has not been tested in game. Compilation and static checks do not establish campaign, save/load, or gameplay correctness.\n'
files['docs/SOURCE_CODE.md']=('Source: https://github.com/Abdo-X684/Lambda-fix/tree/'+e['source_commit']+'\nBuild: https://github.com/Abdo-X684/Lambda-fix/actions/runs/'+e['build_run']+'\n').encode()
files['docs/SOURCE_AUDIT.md']=b'See OP4_WEAPONS_HEALTH_AUDIT_AR.md for static audit findings and limitations.\n'
manifest={'kind':'goldsrc-windows-mod-experimental','source_commit':e['source_commit'],'windows_workflow_run':e['build_run'],'in_game_tested':False,'retail_game_assets_included':False,'install_model':'bugfixhl-content-folder','game_directory':'gearbox','content_folder':'gearbox_addon','liblist_gam_included':False,'files':{n:{'bytes':len(b),'sha256':sha(b)} for n,b in sorted(files.items())}}
files['MANIFEST.json']=(json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode()
O.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(O,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
 for name,data in sorted(files.items()):
  zi=zipfile.ZipInfo(name,(2026,1,1,0,0,0));zi.compress_type=zipfile.ZIP_DEFLATED;zi.external_attr=0o644<<16;z.writestr(zi,data)
with zipfile.ZipFile(O) as z:
 assert z.testzip() is None and not any(n.lower().endswith('.bsp') for n in z.namelist())
 assert not any(n.lower().endswith('liblist.gam') for n in z.namelist())
O.with_suffix('.zip.sha256').write_text(f'{sha(O.read_bytes())}  {O.name}\n')
print(O,sha(O.read_bytes()),len(files),'files')
