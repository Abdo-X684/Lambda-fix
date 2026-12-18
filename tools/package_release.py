#!/usr/bin/env python3
"""Build separate Windows and Linux Lambda-fix release candidate archives."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.9-beta-rc1"
SOURCE_COMMIT = "ecc3c3894d2330c0ae9cd3ecab45390389a029b4"
WINDOWS_RUN = "47579308553"  # BHL VGUI2 client DLL with crash handler improvements
OPFOR_SOURCE_COMMIT = "b244da8957e72acb8c428c2dfd59884af87e9ee0"
OPFOR_RUN = "46846864120"  # Full OP4 SDK server with addon-directory check fix
WINDOWS_OPFOR = ROOT / "build-evidence/bhl-windows/opfor.dll"


def read_upstream_license(name: str) -> bytes:
    path = ROOT / ".cache/upstreams" / name / "LICENSE"
    if not path.is_file():
        raise FileNotFoundError(f"missing {path}; run `make fetch` first")
    return path.read_bytes()


def readme(platform: str) -> str:
    if platform == "windows":
        binaries = "| Windows Win32 | `cl_dlls/client.dll` | `dlls/opfor.dll` | MSVC Release build; PE32/i386 |"
        install = """## Install on Windows

This package uses the BugfixedHL install model: `gearbox_addon/` is a **content folder** next to the retail `gearbox/` folder, and no `liblist.gam` is shipped.

1. Delete any previous `gearbox_addon/` folder, then extract the ZIP contents into your Half-Life installation so `gearbox_addon/` sits beside `valve/` and the original `gearbox/`. The `docs/` and optional `tools/` folders stay outside the content folder. No retail file is overwritten.
2. Start the game once and enable **"Allow custom addon content"** in the video options menu, then quit. The engine then adds `gearbox_addon/` as an extra content folder, exactly like BugfixedHL's `valve_addon/`.
3. If you want the Opposing Force soundtrack, run `tools/setup_op4_media.bat`. It copies media from your own `gearbox/media/`; no music is included.
4. Start the Windows game with `hl.exe -game gearbox -console`.

Because the game directory stays the retail `gearbox/`, the game name, the game directory shown in the server browser, and the Steam app id are the retail Opposing Force ones.

This archive contains only Windows DLLs. It does not include Linux `.so` files.
"""
        requirements = "Windows GoldSrc / Half-Life with a legitimate Opposing Force installation."
        platform_notes = (
            f"The BHL VGUI2 client was built with MSVC in [workflow run {WINDOWS_RUN}](https://github.com/Abdo-X684/Lambda-fix/actions/runs/{WINDOWS_RUN}); "
            f"the full patched OP4 server `opfor.dll` came from [workflow run {OPFOR_RUN}](https://github.com/Abdo-X684/Lambda-fix/actions/runs/{OPFOR_RUN}).")
        music_note = "From the Half-Life root, the Windows-only `tools/setup_op4_media.bat` helper can copy music from your own `gearbox/media/`."
    elif platform == "linux":
        binaries = "| Linux i386 | `cl_dlls/client.so` | `dlls/hl.so` | Zig cross-build; ELF32/i386 |"
        install = """## Install on Linux

This package uses the BugfixedHL install model: `gearbox_addon/` is a **content folder** next to the retail `gearbox/` folder, and no `liblist.gam` is shipped.

1. Delete any previous `gearbox_addon/` folder, then extract the ZIP contents into your Half-Life installation so `gearbox_addon/` sits beside `valve/` and the original `gearbox/`. The `docs/` folder stays outside the content folder. No retail file is overwritten.
2. Ensure the game's 32-bit runtime is installed, including `libSDL2-2.0.so.0`.
3. Enable **"Allow custom addon content"** in the video options menu, then start the game with `hl_linux -game gearbox -console`.
4. To use the original Opposing Force soundtrack, manually copy your own MP3 files from `gearbox/media/` into `gearbox_addon/media/`.

Because the game directory stays the retail `gearbox/`, the game name, the game directory shown in the server browser, and the Steam app id are the retail Opposing Force ones.

This archive contains only Linux `.so` files. It does not include Windows DLLs.
"""
        requirements = "A 32-bit i386 GoldSrc runtime and the 32-bit `libSDL2-2.0.so.0` library, plus a legitimate Opposing Force installation."
        platform_notes = "Linux client maximum GLIBC requirement is 2.17; the server maximum is 2.16."
        music_note = "No Windows media helper is included; Linux users can copy their own MP3s manually as described above."
    else:
        raise ValueError(f"unknown platform: {platform}")

    return f"""# `gearbox_addon/` — Lambda-fix {VERSION} ({platform.title()})

A standalone Half-Life mod using the Opposing Force campaign and your own legally installed `gearbox/` assets. This archive is **only for {platform.title()}**.

> **Release status:** release candidate; built and statically checked, but **not tested inside GoldSrc/Opposing Force**. It is not claimed to be runtime-verified or stable. See `RUNTIME_TESTS.md`.

## Requirements

{requirements}

{install}

## Binaries in this archive

| Platform | Client | Server | Build verification |
|---|---|---|---|
{binaries}

This package ships no `liblist.gam`: `gearbox_addon/` is a content folder, and the retail `gearbox/liblist.gam` keeps selecting the server DLL for {platform.title()}. `../MANIFEST.json` lists each packaged file's size and SHA-256. Both binaries were built from source commit `{SOURCE_COMMIT[:7]}`. {platform_notes}

## Contents, omissions, and licensing

All license notices, complete license texts, source audit, runtime checklist, README, and installation instructions are kept under `docs/`, outside the clean in-game `gearbox_addon/` folder. Review `docs/LICENSES.md` before redistribution. Valve SDK-derived material is subject to its included license terms, including free/non-commercial distribution restrictions; this is not legal advice.

No Half-Life/Opposing Force retail assets, maps, models, sounds, music, `vgui.so`, or other commercial game files are included. Adrenaline Gamer CTF sprites are also omitted because their redistribution license is unconfirmed. Supply game assets from your own legitimate installation. {music_note}

The included `autoexec.cfg` keeps `sv_cheats` off by default. The optional `cfg/op4weapons.cfg` is not executed automatically.
"""


def install_text(platform: str) -> str:
    if platform == "windows":
        return """# Windows installation

This package uses the BugfixedHL install model and ships **no `liblist.gam`**.

1. Delete any previous `gearbox_addon` folder: it still contains the old `liblist.gam` and the old custom game name.
2. Extract the ZIP contents into the Half-Life folder so `gearbox_addon/` (the content folder), `valve/`, and the original `gearbox/` are siblings. `docs/` and `tools/` stay outside the content folder. No retail file is overwritten.
3. Start the game once and enable **"Allow custom addon content"** in the video options menu, then quit. The engine then adds `gearbox_addon` as an extra content folder, exactly like BugfixedHL's `valve_addon`.
4. Optionally run `tools/setup_op4_media.bat` to copy music from your own `gearbox/media/` into the content folder.
5. Launch `hl.exe -game gearbox -console`.

The game directory is the retail `gearbox`, so the game name, the game directory reported to the server browser, and the Steam app id stay the retail Opposing Force ones. Without step 3 the game still runs, but it loads the retail Opposing Force DLLs instead of this build.

Use only the Windows ZIP. It includes `client.dll` and `opfor.dll`, not Linux binaries. Read `LICENSES.md` before redistribution. In-game behavior has not been tested.
"""
    return """# Linux installation

This package uses the BugfixedHL install model and ships **no `liblist.gam`**.

1. Delete any previous `gearbox_addon` folder: it still contains the old `liblist.gam` and the old custom game name.
2. Extract the ZIP contents into the Half-Life folder so `gearbox_addon/` (the content folder), `valve/`, and the original `gearbox/` are siblings. `docs/` stays outside the content folder. No retail file is overwritten.
3. Ensure the 32-bit i386 runtime and `libSDL2-2.0.so.0` are available.
4. Enable **"Allow custom addon content"** in the video options menu, then launch `hl_linux -game gearbox -console`.
5. Optionally copy your own soundtrack files from `gearbox/media/` to `gearbox_addon/media/`.

The game directory is the retail `gearbox`, so the game name, the game directory reported to the server browser, and the Steam app id stay the retail Opposing Force ones. Without step 4 the game still runs, but it loads the retail Opposing Force libraries instead of this build.

Use only the Linux ZIP. It includes `client.so` and `hl.so`, not Windows binaries. Read `LICENSES.md` before redistribution. In-game behavior has not been tested.
"""


def licenses_text(platform: str) -> str:
    return f"""# {platform.title()} package — licenses and attribution

This notice applies to the **{platform.title()} archive only**. Components retain their own licenses; this summary does not relicense them. The complete license texts relevant to this build are in `licenses/`. This is informational, not legal advice.

| Component | Terms | What is included |
|---|---|---|
| Repository-authored code | MIT; see `LICENSE` | MIT applies only to original project code. |
| BugfixedHL-derived client/server code | GPL-3.0; full text: `licenses/GPL-3.0.txt` | Preserve notices and provide corresponding source as required; source commit is in `SOURCE_CODE.md`. |
| Valve Half-Life / Opposing Force SDK-derived code and `delta.lst` | Half-Life 1 SDK license; full text: `licenses/Half-Life-1-SDK-LICENSE.txt` | Follow all conditions, including free/non-commercial distribution restrictions. |
| Source SDK/VGUI-derived code | Source 1 SDK license; full text: `licenses/Source-1-SDK-LICENSE.txt` | Applies to the VGUI2 client components used by this build. |
| TWHL OP4 source contributions | Upstream notices and the included Half-Life 1 SDK license | See the pinned upstream revision in `SOURCE_CODE.md`. |
| Adrenaline Gamer CTF sprites | Redistribution license not confirmed | `ag_ctf.spr` and `ag_ctf_score.spr` are **not included**. |
| Half-Life / Opposing Force game assets | Valve/Gearbox rights and game terms | Retail maps, models, sounds, music, DLLs, and `vgui.so` are not included. |
| BunnymodXT (BXT) behavioral reference | MIT — Copyright (c) 2014-2020 Ivan Molodetskikh, Copyright (c) 2015-2018 Chong Jiang Wei | **No BXT source code or binary is included.** Two behaviors intentionally match its documented defaults: the trigger-visibility colour table and the run-timer HUD anchor. |

## Redistribution

- Do not sell or commercially redistribute Valve SDK-derived material unless you have the necessary permission from Valve; follow the complete included SDK license texts.
- Preserve GPL-3.0 notices and provide corresponding source as required. `SOURCE_CODE.md` identifies the exact public source commit.
- Do not imply that the MIT license relicenses upstream Valve, Gearbox, TWHL, or BugfixedHL code.
- Do not add CTF sprites unless redistribution rights are established, or add retail game assets/binaries.
"""


def source_code_text() -> str:
    url = f"https://github.com/Abdo-X684/Lambda-fix/tree/{SOURCE_COMMIT}"
    return f"""# Corresponding source code

The BHL VGUI2 client (and the Linux server) uses the immutable project source commit `{SOURCE_COMMIT}`:

{url}

The Windows full OP4 server `opfor.dll` is a separate MSVC build from source commit `{OPFOR_SOURCE_COMMIT}` ([workflow run {OPFOR_RUN}](https://github.com/Abdo-X684/Lambda-fix/actions/runs/{OPFOR_RUN})). The build integrates the pinned upstreams listed in `upstreams.json`; the resulting source is in `bhl-op4/`, with deterministic merge rules in `merge/` and build scripts in `tools/`. To reproduce the merged tree, install Python 3, CMake, and the required build toolchains, then run:

```sh
make fetch
python3 -m merge.bhl_base --check --out bhl-op4
```

Linux build instructions are in `docs/BHL_BASE_BUILD.md`. Windows build instructions are defined by `.github/workflows/windows-msvc.yml` and the successful Windows build is GitHub Actions run {WINDOWS_RUN}. This archive contains platform binaries; corresponding source is not duplicated inside it.
"""


def runtime_tests_text(platform: str) -> str:
    launch = "`hl.exe -game gearbox -console`" if platform == "windows" else "`hl_linux -game gearbox -console`"
    return f"""# {platform.title()} runtime test status

**Not tested inside GoldSrc/Opposing Force.** Static format and package-integrity checks are not gameplay tests.

| Check | Status |
|---|---|
| DLL format, architecture, and package manifest | Verified statically; see `../MANIFEST.json` |
| Launch with {launch} | Not tested in-game |
| Menus, campaign maps, save/load, and level transitions | Not tested in-game |
| HUD, weapons, CTF behavior, and music | Not tested in-game |

Do not treat this release candidate as stable or runtime-verified. Report any real-game results separately with the game build and logs.
"""


def setup_music_script() -> str:
    return r"""@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Opposing Force music setup for gearbox

REM Run after extracting this package into the Half-Life installation folder.
for %%I in ("%~dp0..") do set "HLROOT=%%~fI"
set "MODDIR=%HLROOT%\gearbox_addon"
set "DEST=%MODDIR%\media"
if not exist "%MODDIR%\dlls" (
  echo ERROR: gearbox_addon was not found beside the tools folder.
  exit /b 1
)
if not exist "%DEST%" mkdir "%DEST%"
set "COUNT=0"
for %%S in ("%HLROOT%\gearbox\media" "%HLROOT%\gearbox_downloads\media" "%HLROOT%\gearbox_hd\media") do (
  if exist "%%~S\*.mp3" (
    echo Copying original OP4 MP3 files from %%~S ...
    for %%F in ("%%~S\*.mp3") do (
      if not exist "%DEST%\%%~nxF" copy /Y "%%~F" "%DEST%\%%~nxF" >nul
      set /A COUNT+=1
    )
  )
)
if "!COUNT!"=="0" (
  echo ERROR: no original Opposing Force MP3 files found under gearbox/media.
  echo No music was downloaded or fabricated.
  exit /b 1
)
echo Done. Original OP4 music is in gearbox_addon\media.
echo Launch with: hl.exe -game gearbox -console
exit /b 0
"""


def validate_windows_opfor(windows_server: Path, mod_dir: Path) -> None:
    """Reject the generic BHL hl.dll masquerading as the full OP4 server."""
    packaged_opfor = mod_dir / "dlls/opfor.dll"
    if not packaged_opfor.is_file():
        raise FileNotFoundError(f"full OP4 server missing from mod build: {packaged_opfor}")
    if hashlib.sha256(windows_server.read_bytes()).digest() != hashlib.sha256(packaged_opfor.read_bytes()).digest():
        raise ValueError(
            "Windows package server does not match the patched OP4 opfor.dll "
            f"in {packaged_opfor}; refusing to rename a generic hl.dll as opfor.dll")


def _archive(platform: str, out_dir: Path, mod_dir: Path,
             windows_client: Path, windows_server: Path,
             linux_client: Path, linux_server: Path) -> tuple[Path, dict]:
    inputs = (mod_dir, windows_client, windows_server, linux_client, linux_server)
    for path in inputs:
        if not path.exists():
            raise FileNotFoundError(f"release input missing: {path}")
    if not mod_dir.is_dir():
        raise FileNotFoundError(f"mod resource directory is not a directory: {mod_dir}")
    if platform == "windows":
        validate_windows_opfor(windows_server, mod_dir)

    stage = out_dir / f"lambda-fix-{platform}-{VERSION}"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    mod_stage = stage / "gearbox_addon"
    mod_stage.mkdir()
    docs_stage = stage / "docs"
    docs_stage.mkdir()
    binary_sources = {
        "cl_dlls/client.dll": windows_client,
        "dlls/opfor.dll": windows_server,
        "cl_dlls/client.so": linux_client,
        "dlls/hl.so": linux_server,
    }
    selected = {name: source for name, source in binary_sources.items()
                if name.endswith(".dll") == (platform == "windows")}
    skip = set(binary_sources) | {
        "MOD_MANIFEST.json", "INSTALL.md", "setup_op4_media.bat",
        "SOURCE_AUDIT.md", "RUNTIME_TESTS.md",
        "sprites/ag_ctf.spr", "sprites/ag_ctf_score.spr",
        # The content folder is not a game directory, so it ships no liblist.gam.
        "liblist.gam",
    }

    for src in mod_dir.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(mod_dir).as_posix()
        if rel in skip:
            continue
        dest = mod_stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    for rel, source in selected.items():
        dest = mod_stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)

    if platform == "windows":
        tools_stage = stage / "tools"
        tools_stage.mkdir()
        helper = tools_stage / "setup_op4_media.bat"
        helper.write_bytes(setup_music_script().replace("\n", "\r\n").encode("ascii"))

    if platform == "windows":
        liblist = ('gamedll "dlls\\opfor.dll"\n'
                   'fallback_dir "gearbox"\n')
    else:
        liblist = ('gamedll_linux "dlls/hl.so"\n'
                   'fallback_dir "gearbox"\n')
    # BugfixedHL install model: gearbox_addon is a content folder next to the
    # retail gearbox folder, not a game directory, so it ships no liblist.gam.
    # The retail gearbox/liblist.gam stays authoritative and the game keeps
    # the retail identity (name, gamedir, Steam app id).
    assert not (mod_stage / "liblist.gam").exists()
    (mod_stage / "autoexec.cfg").write_text(
        "// Lambda-fix defaults. Cheats remain disabled unless explicitly enabled.\n"
        "sv_cheats 0\nsv_oldweapons 0\n"
        'echo "Lambda-fix loaded; cheats are off by default"\n', encoding="utf-8")

    (docs_stage / "README.md").write_text(readme(platform), encoding="utf-8")
    (docs_stage / "INSTALL.md").write_text(install_text(platform), encoding="utf-8")
    (docs_stage / "LICENSES.md").write_text(licenses_text(platform), encoding="utf-8")
    (docs_stage / "SOURCE_CODE.md").write_text(source_code_text(), encoding="utf-8")
    (docs_stage / "RUNTIME_TESTS.md").write_text(runtime_tests_text(platform), encoding="utf-8")
    shutil.copy2(ROOT / "LICENSE", docs_stage / "LICENSE")
    lic_dir = docs_stage / "licenses"
    lic_dir.mkdir(exist_ok=True)
    (lic_dir / "GPL-3.0.txt").write_bytes(read_upstream_license("bugfixhl"))
    (lic_dir / "Half-Life-1-SDK-LICENSE.txt").write_bytes(read_upstream_license("op4"))
    (lic_dir / "Source-1-SDK-LICENSE.txt").write_bytes(read_upstream_license("hl1_source_sdk"))
    # BunnymodXT is not a build input and no BXT code is shipped, but two
    # behaviors reproduce its documented defaults, so its MIT notice travels
    # with the package.
    shutil.copy2(ROOT / "licenses" / "BXT-MIT.txt", lic_dir / "BXT-MIT.txt")

    source_audit = mod_dir / "SOURCE_AUDIT.md"
    if source_audit.is_file():
        text = source_audit.read_text(encoding="utf-8")
        text = text.replace("lambda-fix", "gearbox_addon")
        text = text.replace("setup_op4_media.bat", "tools/setup_op4_media.bat")
        text = text.replace("tools/packaging/tools/setup_op4_media.bat", "tools/setup_op4_media.bat")
        text = text.replace(
            "Later, the music worked and was the OP4 soundtrack.",
            "A historical maintainer report said later music played the OP4 soundtrack; this was not verified in this package.")
        text = text.replace(
            "* In-game result: **works on my machine (OP4 music plays); not run in this environment**.",
            "* In-game result: **not tested in this environment; the older maintainer report is unverified here**.")
        text = text.replace(
            "* `SOURCE_AUDIT.md`, `RUNTIME_TESTS.md`, and `INSTALL.md` are included in the ZIP. `tools/setup_op4_media.bat` is a Windows helper in `tools/packaging/` and is **not** in the Linux ZIP, so the Linux package has no `media/` folder.",
            "* Audit, runtime, and install documents are in `docs/`, outside the game directory. The optional Windows-only music helper is `tools/setup_op4_media.bat`; it is not present in the Linux ZIP.")
        text = text.replace(
            "The only third-party sprites are `sprites/ag_*.spr` (Adrenaline Gamer, license unconfirmed).",
            "The Adrenaline Gamer sprites `sprites/ag_ctf.spr` and `sprites/ag_ctf_score.spr` are omitted because their redistribution license is unconfirmed.")
        (docs_stage / "SOURCE_AUDIT.md").write_text(text, encoding="utf-8")

    files = {}
    for path in sorted(stage.rglob("*")):
        if path.is_file() and path.name != "MANIFEST.json":
            data = path.read_bytes()
            files[path.relative_to(stage).as_posix()] = {
                "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if platform == "windows":
        platform_info = {"architecture": "Win32 / PE32 i386", "client": "gearbox_addon/cl_dlls/client.dll", "server": "gearbox_addon/dlls/opfor.dll"}
    else:
        platform_info = {"architecture": "ELF32 i386", "client": "gearbox_addon/cl_dlls/client.so", "server": "gearbox_addon/dlls/hl.so",
                         "glibc_max_client": "2.17", "glibc_max_server": "2.16",
                         "runtime_dependency": "libSDL2-2.0.so.0"}
    manifest = {
        "kind": f"goldsrc-{platform}-mod-release-candidate",
        "version": VERSION,
        "platform": platform,
        "mod_directory": "gearbox_addon",
        "asset_fallback_directory": "gearbox",
        "source_commit": SOURCE_COMMIT,
        "windows_workflow_run": WINDOWS_RUN,
        "windows_opfor_source_commit": OPFOR_SOURCE_COMMIT,
        "windows_opfor_workflow_run": OPFOR_RUN,
        "platform_info": platform_info,
        "in_game_tested": False,
        "redistributable_game_assets_included": False,
        "unconfirmed_ag_ctf_sprites_included": False,
        "files": files,
    }
    (stage / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    archive = out_dir / f"lambda-fix-{platform}-{VERSION}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(stage.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(stage).as_posix()
            info = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if path.suffix.lower() in {".dll", ".so", ".bat"} else 0o644) << 16
            zf.writestr(info, path.read_bytes())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (out_dir / f"{archive.name}.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    report = out_dir / f"{archive.stem}.RELEASE.md"
    report.write_text(
        f"# Lambda-fix {VERSION} — {platform.title()} release candidate\n\n"
        f"Archive: `{archive.name}`\n\nSHA-256: `{digest}`\n\n"
        f"Platform: {platform_info['architecture']}\n\n"
        "Package files and hashes are recorded in the archive's `MANIFEST.json`. "
        "Package integrity and binary format were statically checked. GoldSrc/Opposing Force runtime was not tested.\n",
        encoding="utf-8")
    return archive, manifest

def build(out_dir: Path, mod_dir: Path, windows_client: Path,
          windows_server: Path, linux_client: Path, linux_server: Path) -> dict[str, tuple[Path, dict]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    return {
        platform: _archive(platform, out_dir, mod_dir, windows_client,
                           windows_server, linux_client, linux_server)
        for platform in ("windows", "linux")
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    ap.add_argument("--mod-dir", type=Path, default=ROOT / "build-evidence/bhl-base/mod")
    ap.add_argument("--windows-client", type=Path, default=ROOT / "build-evidence/bhl-windows/client.dll")
    ap.add_argument("--windows-server", type=Path, default=WINDOWS_OPFOR)
    ap.add_argument("--linux-client", type=Path, default=ROOT / "dist/final-linux-build/client.so")
    ap.add_argument("--linux-server", type=Path, default=ROOT / "dist/final-linux-build/hl.so")
    args = ap.parse_args()
    artifacts = build(args.out, args.mod_dir, args.windows_client, args.windows_server,
                      args.linux_client, args.linux_server)
    for platform, (archive, manifest) in artifacts.items():
        print(f"{platform}: {archive} ({archive.stat().st_size} bytes)")
        print(f"  sha256={hashlib.sha256(archive.read_bytes()).hexdigest()}")
        print(f"  files={len(manifest['files'])}; runtime-tested=false")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
