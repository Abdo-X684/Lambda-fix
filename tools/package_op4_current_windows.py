#!/usr/bin/env python3
"""Assemble the versioned Windows beta from matching MSVC DLL evidence.

The ``gearbox_addon`` directory is an addon overlay alongside retail ``gearbox``.
No synthetic ``liblist.gam`` is shipped: the source of the ``map:_monsters``
entry has not been identified, and the target GameUI's ``mpfilter`` behavior
has not been verified. Launch with ``-game gearbox`` after enabling custom
addon content in the video options.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
BASE = ROOT / "downloads/v0.1.8-beta-rc1/lambda-fix-windows-0.1.8-beta-rc1.zip"
BASE_SHA256 = "c280fcd79118066233fdcfd159755c318354dcec0f886d9c0e391fcc23214479"
DEFAULT_VERSION = "1.0.0"
DEFAULT_EVIDENCE = ROOT / "build-evidence/op4-weapon-prediction"
DEFAULT_OUTPUT = ROOT / "build-evidence/bhl-windows-mod/1.0.0/lambda-fix-windows-1.0.0.zip"
VERSION_PATTERN = re.compile(r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()



def legacy_localization_bytes(utf8_path: Path) -> bytes:
    """Build the UTF-16LE localization file loaded by VGUI2's AddFile call."""
    text = utf8_path.read_text(encoding="utf-8")
    return b"\xff\xfe" + b"".join(
        line.encode("utf-16-le") for line in text.splitlines(keepends=True))



def check_dll(data: bytes, label: str) -> None:
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError(f"{label}: missing DOS header")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if pe + 24 > len(data) or data[pe:pe + 4] != b"PE\0\0":
        raise ValueError(f"{label}: invalid PE signature")
    machine, = struct.unpack_from("<H", data, pe + 4)
    characteristics, = struct.unpack_from("<H", data, pe + 22)
    if machine != 0x14C or not (characteristics & 0x2000):
        raise ValueError(f"{label}: expected an i386 PE32 DLL")


def build(evidence_dir: Path, output: Path, version: str,
          omit_opfor_server: bool = False) -> Path:
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError(f"expected a SemVer version such as 1.0.0 or 1.0.0-beta.1: {version}")
    if sha(BASE.read_bytes()) != BASE_SHA256:
        raise ValueError("base archive checksum differs from the reviewed RC1 archive")

    evidence = json.loads((evidence_dir / "WINDOWS_MANIFEST.json").read_text(encoding="utf-8"))
    run = str(evidence.get("build_run", ""))
    commit = str(evidence.get("source_commit", ""))
    if not run.isdigit() or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("build evidence must include a numeric Actions run and full source commit")
    if evidence.get("architecture") != "PE32 i386 MSVC":
        raise ValueError("build evidence is not for a Win32 MSVC build")
    client = (evidence_dir / "client.dll").read_bytes()
    bhl_server = (evidence_dir / "hl.dll").read_bytes()
    opfor_server = (evidence_dir / "opfor.dll").read_bytes()
    check_dll(client, "client.dll")
    check_dll(bhl_server, "hl.dll")
    check_dll(opfor_server, "opfor.dll")
    for key, data in (("client", client), ("server", bhl_server),
                      ("opfor_server", opfor_server)):
        item = evidence.get(key, {})
        if sha(data) != item.get("sha256") or len(data) != item.get("bytes"):
            raise ValueError(f"{key} DLL does not match the recorded build evidence")
    component_builds = {}
    for key in ("client", "server", "opfor_server"):
        item = evidence.get(key, {})
        component_run = str(item.get("build_run", run))
        component_commit = str(item.get("source_commit", commit))
        if not component_run.isdigit() or not re.fullmatch(r"[0-9a-f]{40}", component_commit):
            raise ValueError(f"{key} evidence must identify its own Actions run and source commit")
        component_builds[key] = {"build_run": component_run, "source_commit": component_commit}
    opfor_evidence = evidence.get("opfor_server", {})
    if (opfor_evidence.get("source") !=
            "pinned halflife-op4-updated SDK with Lambda-fix integration"
            or opfor_evidence.get("package_destination") !=
            "gearbox_addon/dlls/opfor.dll"
            or opfor_evidence.get("object_boost_integrated") is not True):
        raise ValueError("OP4 server evidence does not confirm the Object Boost server patch")
    if opfor_server == bhl_server:
        raise ValueError("refusing to package the generic BHL hl.dll as opfor.dll")

    with zipfile.ZipFile(BASE) as source:
        if source.testzip() is not None:
            raise ValueError("base archive has a CRC error")
        names = source.namelist()
        if len(names) != len(set(names)):
            raise ValueError("base archive has duplicate entries")
        files = {name: source.read(name) for name in names if name != "MANIFEST.json"}

    # The legacy base ZIP contains an old synthetic liblist.gam. Remove that
    # inherited file; this package must not fabricate Opposing Force identity
    # or claim an unverified GameUI map filter.
    files.pop("gearbox_addon/liblist.gam", None)
    # The old base ZIP carried project-created CTF images. The current client
    # loads stock Opposing Force portraits from gearbox/gfx/vgui instead.
    for name in list(files):
        if name.startswith("gearbox_addon/ui/gfx/ctf/"):
            del files[name]
    # Remove inherited updater resources and BugfixedHL-named localization files.
    for name in list(files):
        if name.startswith("gearbox_addon/ui/resource/updater/"):
            del files[name]
        elif name.startswith("gearbox_addon/ui/resource/language/bugfixedhl_"):
            del files[name]
        elif name.startswith("gearbox_addon/addons/"):
            del files[name]
        elif name in ("gearbox_addon/op4weapons.cfg", "gearbox_addon/cfg/op4weapons.cfg"):
            del files[name]
        elif name in ("gearbox_addon/autoexec.cfg", "gearbox_addon/commandmenu_default.txt"):
            del files[name]
    if omit_opfor_server:
        # Diagnostic bundle: let GoldSrc fall back to the installed gearbox
        # server DLL, isolating the addon client from our custom opfor.dll.
        files.pop("gearbox_addon/dlls/opfor.dll", None)
    else:
        files["gearbox_addon/dlls/opfor.dll"] = opfor_server
    files["gearbox_addon/cl_dlls/client.dll"] = client
    liblists = [name for name in files if name.lower().endswith("liblist.gam")]
    if liblists:
        raise ValueError(f"the addon package must not synthesize or replace liblist.gam: {liblists}")

    resource_root = ROOT / "bhl-op4/gamedir/ui/resource"
    # Override the stale team-menu layout inherited from the RC1 base archive.
    tracker_scheme = ROOT / "bhl-op4/gamedir/resource/TrackerScheme.res"
    if tracker_scheme.is_file():
        files["gearbox_addon/resource/TrackerScheme.res"] = tracker_scheme.read_bytes()
    game_menu = ROOT / "bhl-op4/gamedir/resource/GameMenu.res"
    if game_menu.is_file():
        files["gearbox_addon/resource/GameMenu.res"] = game_menu.read_bytes()
    files["gearbox_addon/ui/resource/TeamMenu.res"] = (resource_root / "TeamMenu.res").read_bytes()
    # The engine reads titles.txt for chat/centerprint tokens such as the OP4
    # CTF team names (CTFTeam_BM / CTFTeam_OF); the base archive lacks it.
    files["gearbox_addon/titles.txt"] = (ROOT / "bhl-op4/gamedir/titles.txt").read_bytes()
    # Ship the merged network delta so weapon_data_t.fuser4 reaches the client
    # for Shock Rifle recharge prediction sync.
    files["gearbox_addon/delta.lst"] = (ROOT / "data/delta.lst").read_bytes()
    # Ship the BHL CTF flag/score sprites; the old base archive lacks them.
    for sprite in ("ag_ctf.spr", "ag_ctf_score.spr"):
        sprite_path = ROOT / "bhl-op4/gamedir/sprites" / sprite
        if sprite_path.is_file():
            files[f"gearbox_addon/sprites/{sprite}"] = sprite_path.read_bytes()
    # Ship the current layouts for every Advanced Options page. The base ZIP
    # may contain stale controls/coordinates, including ColorPicker.res, which
    # can make current client code appear clipped or partly unresponsive.
    option_resources = resource_root / "options"
    for resource in sorted(option_resources.glob("*.res")):
        files[f"gearbox_addon/ui/resource/options/{resource.name}"] = resource.read_bytes()
    for language_file in ("lambda-fix_english.utf8.txt", "lambda-fix_russian.utf8.txt"):
        language_path = resource_root / "language" / language_file
        files[f"gearbox_addon/ui/resource/language/{language_file}"] = language_path.read_bytes()
        # The client calls AddFile() with the legacy .txt path. The base archive
        # has stale tokens there, so override it with a UTF-16LE form of the
        # current UTF-8 dictionary as well.
        legacy_file = language_file.replace(".utf8.txt", ".txt")
        files[f"gearbox_addon/ui/resource/language/{legacy_file}"] = legacy_localization_bytes(language_path)

    from tools.package_release import licenses_text
    files["docs/LICENSES.md"] = licenses_text('windows').encode("utf-8")
    license_path = ROOT / "licenses/BXT-MIT.txt"
    if license_path.is_file():
        files["docs/licenses/BXT-MIT.txt"] = license_path.read_bytes()

    client_build = component_builds["client"]
    bhl_server_build = component_builds["server"]
    opfor_build = component_builds["opfor_server"]

    package_role = (
        "This diagnostic package intentionally omits `gearbox_addon/dlls/opfor.dll`; "
        "GoldSrc should fall back to the installed `gearbox/dlls/opfor.dll`. It is "
        "for isolating client-side crashes, not a complete server release."
        if omit_opfor_server else
        "The Win32 client and merged Opposing Force game server are both included."
    )
    install_caution = (
        "This diagnostic replaces the `gearbox_addon` overlay only; it does not modify retail game files or save directories."
        if omit_opfor_server else
        "Back up an existing `gearbox_addon` folder and saves before installing."
    )
    readme = f"""# Lambda-fix {version} — Windows beta

This package was assembled by [GitHub Actions run {run}](https://github.com/Abdo-X684/Lambda-fix/actions/runs/{run}). The OP4 server `opfor.dll` was built from commit `{opfor_build['source_commit']}` in run {opfor_build['build_run']}; the client `client.dll` was built from commit `{client_build['source_commit']}` in run {client_build['build_run']}. `hl.dll` is separate BHL server build evidence (commit `{bhl_server_build['source_commit']}`, run {bhl_server_build['build_run']}). {package_role}

The packaged OP4 server follows the client Advanced Options 'Enable Object Boost' checkbox. Enabled uses the restored legacy Half-Life `func_pushable` and +use slowdown behavior. Disabled matches the 25th Anniversary (OP4 Updated / HL25) behavior. The server mirrors `cl_object_boost` into the player physics info string so both the server and client prediction switch together. This build and source validation are not an in-game runtime test.

The Pipewrench and Shock Rifle attack methods follow the pinned OP4 Updated behavior, apart from BHL interface compatibility signatures. The Shock Rifle recharge deadline is synchronized to client prediction through `weapon_data_t.fuser4`; its attack methods are unchanged. The CTF class menu loads stock Opposing Force portraits from `gearbox/gfx/vgui` using resolution-specific `320_` or `640_` TGA files; no game artwork is bundled. This source-level property is not proof that the portraits display in-game. The reported `map:_monsters` entry remains unresolved; this package does not include a synthetic `liblist.gam` or claim that the map filter works. Compilation and source checks are **not** an in-game test; weapon timing, portrait display, server startup, and multiplayer compatibility still need runtime confirmation. {install_caution}

Requires legitimate Half-Life and Opposing Force installations. Retail maps, models, sounds, music, and other game assets are not included. See `INSTALL.md`, `docs/RUNTIME_TESTS.md`, `docs/SOURCE_CODE.md`, and `docs/LICENSES.md`.
"""
    install = ("""# Windows diagnostic installation

This diagnostic archive omits `gearbox_addon/dlls/opfor.dll`; it relies on the retail `gearbox/dlls/opfor.dll`. It keeps the custom client DLL. Do not overwrite the retail `gearbox/` directory.

1. Install Half-Life and Opposing Force.
2. Remove the previous `gearbox_addon` folder, then extract this archive into the Half-Life directory. The archive supplies a fresh `gearbox_addon/` overlay.
3. Start Opposing Force, enable **Allow custom addon content** in Video options, then quit.
4. Launch with `hl.exe -game gearbox -console`.

This is a diagnostic test, not a complete release. If the crash remains, the custom OP4 server DLL was not the sole cause; if it stops, that DLL is implicated but runtime behavior still needs further testing.
""" if omit_opfor_server else """# Windows installation

No `liblist.gam` is included or changed by this package. The reported `map:_monsters` entry remains unresolved; identifying its source and confirming the target GameUI's behavior is still required.

1. Install Half-Life and Opposing Force, then back up or remove any older `gearbox_addon` folder.
2. Extract the archive into the Half-Life directory so `gearbox_addon/`, `gearbox/`, and `valve/` are siblings. Do not replace the retail `gearbox/` folder.
3. Start Opposing Force, enable **Allow custom addon content** in Video options, then quit.
4. Launch with `hl.exe -game gearbox -console`.

The engine loads `gearbox_addon` as extra content while running the retail `gearbox` game. To revert, remove `gearbox_addon` and disable the custom-addon option.
""")
    files["README.md"] = readme.encode()
    files["INSTALL.md"] = install.encode()
    files["docs/README.md"] = readme.encode()
    files["docs/INSTALL.md"] = install.encode()
    files["docs/RUNTIME_TESTS.md"] = b"""# Runtime test status

This beta has not been tested inside GoldSrc/Opposing Force. Pipewrench and Shock Rifle attack methods match pinned OP4 Updated behavior apart from BHL interface compatibility; no per-weapon prediction or recharge override is applied. The class menu requests the stock, resolution-specific portraits from `gearbox/gfx/vgui`, but that lookup has not been confirmed in-game. None of these source-level properties establishes that the reported issues are fixed in-game. Pipewrench behavior, Shock Rifle timing/animations, multiplayer portrait display, second-server startup, and native-server compatibility still require runtime testing. Build, source, and archive checks do not establish runtime correctness.
"""
    files["docs/SOURCE_CODE.md"] = f"""# Source and build evidence

- Package/server source commit: `{commit}`
- Package/server Actions run: https://github.com/Abdo-X684/Lambda-fix/actions/runs/{run}
- Client source commit: `{client_build['source_commit']}` (run {client_build['build_run']})
- BHL `hl.dll` source commit: `{bhl_server_build['source_commit']}` (run {bhl_server_build['build_run']})
- OP4 `opfor.dll` source commit: `{opfor_build['source_commit']}` (run {opfor_build['build_run']})
- Client SHA-256: `{sha(client)}`
- Full Opposing Force server SHA-256 (build evidence): `{sha(opfor_server)}`
- Object Boost toggle in `opfor.dll`: enabled = legacy GoldSrc, disabled = 25th Anniversary (verified by the prepared-source check)
- Addon server bundled: `{not omit_opfor_server}`

The source and build scripts are available in the linked repository commits. No GitHub Release is created by this workflow.
""".encode()
    files["docs/RELEASE_NOTES.md"] = f"""# {version}

- Preserve the pinned OP4 Updated `impulse 101` behavior verbatim: no Penguin grant or extra-ammo overrides.
- Preserve the pinned OP4 Updated Pipewrench attack methods and event callback, aside from BHL API compatibility signatures.
- Preserve the pinned OP4 Updated Shock Rifle attack, underwater discharge, empty-ammo, and recharge behavior without per-weapon overrides.
- Remove unsafe ServerBrowser thread termination from DLL detach.
- Set the main HUD color default to green.
- Identify Lambda-fix and link its project and issues in About.
- Do not ship a synthetic `liblist.gam`; the source of `map:_monsters` and the target GameUI filter behavior remain unverified.
- Correct the More Options sound-control layout.
- Recover CTF team/character menu display from the authoritative CTF protocol messages if the generic VGUI menu event is missed during client startup.
- Keep Advanced Options Apply disabled until an option change is reported, then disable it again after applying/resetting; display the color picker as a centered viewport popup.
- Ship current resource layouts for every Advanced Options page and draw the color-picker selector without optional marker textures.
- Make the Advanced Options Object Boost checkbox control `opfor.dll`: enabled restores legacy Half-Life `func_pushable` and +use slowdown; disabled uses the 25th Anniversary/OP4 Updated behavior.
- Source commit `{commit}`; Actions run {run}. In-game testing remains pending.
""".encode()

    manifest = {
        "kind": "goldsrc-windows-mod-beta",
        "version": version,
        "platform": "Windows Win32 / PE32 i386",
        "mod_directory": "gearbox_addon",
        "game_directory": "gearbox",
        "install_model": "gearbox-addon",
        "liblist_gam_included": False,
        "map_monsters_filter_verified": False,
        "source_commit": commit,
        "windows_workflow_run": run,
        "in_game_tested": False,
        "client_only_diagnostic": omit_opfor_server,
        "addon_opfor_server_included": not omit_opfor_server,
        "shock_rifle_native_empty_ammo_behavior_preserved": True,
        "shock_rifle_reported_glitch_verified_fixed": False,
        "retail_game_assets_included": False,
        "build_evidence": {
            "client": {"bytes": len(client), "sha256": sha(client), **client_build},
            "full_opfor_server": {
                "bytes": len(opfor_server), "sha256": sha(opfor_server),
                **opfor_build, "object_boost_integrated": True,
            },
            "bhl_hl_server_separate": {
                "bytes": len(bhl_server), "sha256": sha(bhl_server),
                **bhl_server_build,
            },
        },
        "files": {name: {"bytes": len(data), "sha256": sha(data)}
                  for name, data in sorted(files.items())},
    }
    files["MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise ValueError("new package failed ZIP integrity check")
        archive_names = set(archive.namelist())
        archive_liblists = [name for name in archive_names
                            if name.lower().endswith("liblist.gam")]
        if archive_liblists:
            raise ValueError(f"package must not include a synthetic liblist.gam: {archive_liblists}")
        if any(name.startswith("gearbox_addon/ui/resource/updater/") or
               "/ui/resource/language/bugfixedhl_" in name for name in archive_names):
            raise ValueError("package still includes updater or BugfixedHL-named locale files")
        if any(name.startswith("gearbox_addon/addons/") or
               name in ("gearbox_addon/op4weapons.cfg", "gearbox_addon/cfg/op4weapons.cfg",
                        "gearbox_addon/autoexec.cfg", "gearbox_addon/commandmenu_default.txt")
               for name in archive_names):
            raise ValueError("package still includes addons, op4weapons.cfg, autoexec.cfg or commandmenu_default.txt")
        has_addon_opfor = "gearbox_addon/dlls/opfor.dll" in archive_names
        if has_addon_opfor == omit_opfor_server:
            raise ValueError("package OP4 server presence does not match diagnostic mode")
    output.with_suffix(output.suffix + ".sha256").write_text(
        f"{sha(output.read_bytes())}  {output.name}\n", encoding="ascii")
    print(f"{output} {sha(output.read_bytes())} ({len(files)} files)")
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--version", default=DEFAULT_VERSION)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--omit-opfor-server", action="store_true",
                        help="diagnostic package: use the installed gearbox server DLL")
    args = parser.parse_args()
    evidence = args.evidence if args.evidence.is_absolute() else ROOT / args.evidence
    output = args.output if args.output.is_absolute() else ROOT / args.output
    build(evidence, output, args.version, omit_opfor_server=args.omit_opfor_server)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
