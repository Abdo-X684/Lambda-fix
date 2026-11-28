#!/usr/bin/env python3
"""Assemble the cross-platform Lambda-fix release candidate.

Inputs are the tracked full-mod resource staging tree, the verified Windows
DLLs, and the Linux build outputs; the output is one mod-folder ZIP with both
platforms, a manifest, README, and bundled license texts. Commercial game
assets and binaries are never copied.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.8-beta-rc1"
SOURCE_COMMIT = "34cdf0d380defe5ced70b24e4bc4baca576d15df"
WINDOWS_RUN = "46184738314"


def read_upstream_license(name: str) -> bytes:
    path = ROOT / ".cache/upstreams" / name / "LICENSE"
    if not path.is_file():
        raise FileNotFoundError(f"missing {path}; run `make fetch` first")
    return path.read_bytes()


def readme() -> str:
    return f"""# Lambda-fix {VERSION}

A combined Windows and Linux release candidate for a standalone Half-Life mod
that runs the Opposing Force campaign using your own legally installed
`gearbox_addon/` assets. This archive does **not** include Half-Life/Opposing Force
maps, models, sounds, music, `vgui.so`, or other retail game assets. The in-game
About page reports `0.1.8-beta`; `rc1` identifies this package build.

> **Release status:** built and statically verified, but **not tested inside
> GoldSrc/Opposing Force**. This is a release candidate, not a claim of a
> runtime-verified stable release. Read `RUNTIME_TESTS.md` before testing.

## Install

1. Extract the `lambda-fix/` directory beside `valve/` and `gearbox_addon/` in the
   Half-Life installation. Do not extract over either game folder.
2. Windows: run `setup_op4_media.bat` if you want the original OP4 soundtrack
   copied from your own `gearbox_addon/media/`; then launch
   `hl.exe -game lambda-fix -console`.
3. Linux: launch `hl_linux -game lambda-fix -console`. The 32-bit client needs
   `libSDL2-2.0.so.0` available to the game's runtime, and the system must
   support 32-bit i386 game libraries. If desired, copy your own OP4 MP3 files
   from `gearbox_addon/media/` into `lambda-fix/media/` manually.
4. `liblist.gam` selects `opfor.dll` on Windows and `hl.so` on Linux. GoldSrc
   selects `client.dll` or `client.so` for the platform. Do not rename them.

The included `autoexec.cfg` keeps `sv_cheats` **off** by default. The optional
`cfg/op4weapons.cfg` is a cheat utility and must be invoked deliberately from
the console; it is not run automatically.

## Platform binaries

| Platform | Client | Server | Build verification |
|---|---|---|---|
| Windows Win32 | `cl_dlls/client.dll` | `dlls/opfor.dll` | MSVC Release build and PE32 loader check passed; GitHub Actions run {WINDOWS_RUN} |
| Linux i386 | `cl_dlls/client.so` | `dlls/hl.so` | Zig cross-build; ELF32/i386 and own-symbol audits passed |

Both platforms were built from source commit `{SOURCE_COMMIT[:7]}`. The archive's
`MANIFEST.json` records per-file sizes and SHA-256 digests. `SOURCE_AUDIT.md`
records provenance and scope; `RUNTIME_TESTS.md` lists checks still requiring
a real game installation.

## Known omissions and limitations

- No game assets are redistributed. The game reads campaign content from the
  user's `gearbox_addon/` installation.
- The Adrenaline Gamer CTF sprites `ag_ctf.spr` and `ag_ctf_score.spr` are
  deliberately omitted because their redistribution license is unconfirmed.
  CTF icon art may therefore be absent unless the user has a separately
  authorized copy.
- Neither package has been launched in-game. Menu startup, campaign maps,
  CTF/HUD behavior, music, and weapon gameplay still require runtime testing.
- Linux `client.so` depends on the 32-bit SDL2 runtime; Windows DLLs were built
  with the static x86 runtime. Both platform sets coexist in the archive under
  distinct extensions; GoldSrc selects the matching pair for the current OS.

## Source and licensing

The corresponding source tree and build instructions are available at the
public repository commit below. `SOURCE_CODE.md` gives the exact URL and
reproduction commands. Read `LICENSES.md` and the complete license texts under
`licenses/` before redistributing or modifying this package. Valve SDK-derived
material is restricted to the terms in its license (including non-commercial
redistribution); BugfixedHL-derived code is GPL-3.0. The root `LICENSE` applies
only to code authored for this repository.
"""


def licenses_text() -> str:
    return f"""# Licenses and attribution for this package

This package combines code with different licenses. No single license applies
to every file. This summary is informational, not legal advice; the included
upstream license texts govern their respective components.

| Component | Terms | Package notes |
|---|---|---|
| Repository-authored code | MIT; see `LICENSE` | MIT applies only to original project code, not upstream code. |
| BugfixedHL-derived client/server code | GPL-3.0; full text: `licenses/GPL-3.0.txt` | The corresponding merged source is available at the exact commit in `SOURCE_CODE.md`. |
| Valve Half-Life / Opposing Force SDK-derived code and `delta.lst` | Half-Life 1 SDK license; full text: `licenses/Half-Life-1-SDK-LICENSE.txt` | The license permits distribution only under its stated conditions, including free/non-commercial distribution. |
| Source SDK/VGUI-derived code | Source 1 SDK license; full text: `licenses/Source-1-SDK-LICENSE.txt` | Used by the VGUI2 client build. |
| TWHL OP4 source contributions | Upstream notices and the included Half-Life 1 SDK license | See the pinned upstream revision in `SOURCE_CODE.md`. |
| Adrenaline Gamer CTF sprites | License not confirmed | `sprites/ag_ctf.spr` and `sprites/ag_ctf_score.spr` are intentionally **not included**. Obtain authorized copies separately if needed. |
| Half-Life / Opposing Force game assets | Valve/Gearbox rights and game terms | Maps, models, sounds, music, retail DLLs, and `vgui.so` are not included. Supply them from a legitimate installation. |

## Redistribution requirements

- Do not sell or commercially redistribute Valve SDK-derived material unless
you have the necessary permission from Valve. Follow the complete included
Half-Life 1 and Source 1 SDK license texts.
- Preserve GPL-3.0 notices and provide corresponding source as required. The
  source commit URL is given in `SOURCE_CODE.md`; this public repository is the
  matching source offer for the binaries in this package.
- Do not imply that the MIT license relicenses BHL, Valve, Gearbox, TWHL, or
  third-party material.
- Do not add the CTF sprites unless redistribution rights are established.
- Do not add Valve/Gearbox retail assets or binaries.
"""


def source_code_text() -> str:
    url = f"https://github.com/Abdo-X684/Lambda-fix/tree/{SOURCE_COMMIT}"
    return f"""# Corresponding source code

The exact project source used for this release candidate is publicly available
at the immutable Git commit:

{url}

The build integrates the pinned upstreams listed in `upstreams.json`; the
resulting source is in `bhl-op4/`, with deterministic merge rules in `merge/`
and build scripts in `tools/`. To reproduce the merged tree, install Python 3,
CMake and the required build toolchains, then run:

```sh
make fetch
python3 -m merge.bhl_base --check --out bhl-op4
```

Linux build instructions are in `docs/BHL_BASE_BUILD.md` in the repository.
The Windows build is defined by `.github/workflows/windows-msvc.yml` and was
run as GitHub Actions workflow {WINDOWS_RUN}. This archive is a binary package;
source is not duplicated inside it. Use the public source commit above for the
corresponding source and license notices.
"""


def build(out_dir: Path, mod_dir: Path, windows_client: Path,
          windows_server: Path, linux_client: Path, linux_server: Path) -> tuple[Path, dict]:
    for path in (mod_dir, windows_client, windows_server, linux_client, linux_server):
        if not path.exists():
            raise FileNotFoundError(f"release input missing: {path}")
    if not mod_dir.is_dir():
        raise FileNotFoundError(f"mod resource directory is not a directory: {mod_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    stage = out_dir / f"lambda-fix-{VERSION}"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    # The tracked full-mod staging tree supplies UI/resources and non-binary
    # files. Always replace all four library paths with outputs from the builds
    # named on the command line; never reuse an old packaged binary.
    binary_paths = {
        "cl_dlls/client.dll", "cl_dlls/client.so",
        "dlls/opfor.dll", "dlls/hl.so", "MOD_MANIFEST.json",
    }
    for src in mod_dir.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(mod_dir)
        if rel.as_posix() in binary_paths:
            continue
        if rel.as_posix() in {"sprites/ag_ctf.spr", "sprites/ag_ctf_score.spr"}:
            continue
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)

    platform_binaries = (
        ("cl_dlls/client.dll", windows_client),
        ("dlls/opfor.dll", windows_server),
        ("cl_dlls/client.so", linux_client),
        ("dlls/hl.so", linux_server),
    )
    for rel, source in platform_binaries:
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)

    # Use the user's requested asset-folder name consistently in the package.
    setup_music = stage / "setup_op4_media.bat"
    if setup_music.is_file():
        raw = setup_music.read_bytes()
        raw = raw.replace(b"\\gearbox\\", b"\\gearbox_addon\\")
        raw = re.sub(rb"\bgearbox\b", b"gearbox_addon", raw)
        setup_music.write_bytes(raw)
    for doc_name in ("SOURCE_AUDIT.md", "RUNTIME_TESTS.md"):
        doc = stage / doc_name
        if doc.is_file():
            text = doc.read_text(encoding="utf-8")
            doc.write_text(re.sub(r"\bgearbox\b", "gearbox_addon", text), encoding="utf-8")

    # One liblist selects the matching server for each supported platform.
    (stage / "liblist.gam").write_text(
        'game "BugfixedHL + Opposing Force"\n'
        'type "singleplayer_only"\n'
        'startmap "of0a0"\n'
        'trainmap "ofboot0"\n'
        'cldll "1"\n'
        'secure "0"\n'
        'svonly "0"\n'
        'version "0.1.8-beta-rc1"\n'
        'gamedll "dlls\\opfor.dll"\n'
        'gamedll_linux "dlls/hl.so"\n'
        'fallback_dir "gearbox_addon"\n', encoding="utf-8")
    (stage / "autoexec.cfg").write_text(
        "// Lambda-fix defaults. Cheats remain disabled unless explicitly enabled.\n"
        "sv_cheats 0\n"
        "sv_oldweapons 0\n"
        'echo "Lambda-fix loaded; cheats are off by default"\n', encoding="utf-8")
    (stage / "README.md").write_text(readme(), encoding="utf-8")
    (stage / "INSTALL.md").write_text(
        "# Installation\n\nSee `README.md` for the Windows/Linux install steps, requirements, "
        "license notes, and known runtime-test limitations.\n", encoding="utf-8")
    (stage / "LICENSES.md").write_text(licenses_text(), encoding="utf-8")
    (stage / "SOURCE_CODE.md").write_text(source_code_text(), encoding="utf-8")
    shutil.copy2(ROOT / "LICENSE", stage / "LICENSE")
    lic_dir = stage / "licenses"
    lic_dir.mkdir(exist_ok=True)
    (lic_dir / "GPL-3.0.txt").write_bytes(read_upstream_license("bugfixhl"))
    (lic_dir / "Half-Life-1-SDK-LICENSE.txt").write_bytes(read_upstream_license("op4"))
    (lic_dir / "Source-1-SDK-LICENSE.txt").write_bytes(read_upstream_license("hl1_source_sdk"))

    # Keep the source audit useful, but do not imply the unresolved sprites ship.
    audit = stage / "SOURCE_AUDIT.md"
    if audit.is_file():
        text = audit.read_text(encoding="utf-8")
        text = text.replace(
            "The only third-party sprites are `sprites/ag_*.spr` (Adrenaline Gamer, license unconfirmed).",
            "The Adrenaline Gamer sprites `sprites/ag_ctf.spr` and `sprites/ag_ctf_score.spr` are omitted from this archive because their redistribution license is unconfirmed.")
        audit.write_text(text, encoding="utf-8")

    # Replace the per-platform manifest with a combined, checksummed manifest.
    files = {}
    for p in sorted(stage.rglob("*")):
        if p.is_file() and p.name != "MANIFEST.json":
            data = p.read_bytes()
            files[p.relative_to(stage).as_posix()] = {
                "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    manifest = {
        "kind": "goldsrc-cross-platform-mod-candidate",
        "version": VERSION,
        "source_commit": SOURCE_COMMIT,
        "windows_workflow_run": WINDOWS_RUN,
        "platforms": {
            "windows": {"architecture": "Win32 / PE32 i386", "client": "cl_dlls/client.dll", "server": "dlls/opfor.dll"},
            "linux": {"architecture": "ELF32 i386", "client": "cl_dlls/client.so", "server": "dlls/hl.so", "glibc_max_client": "2.17", "glibc_max_server": "2.16", "runtime_dependency": "libSDL2-2.0.so.0"},
        },
        "in_game_tested": False,
        "redistributable_game_assets_included": False,
        "unconfirmed_ag_ctf_sprites_included": False,
        "files": files,
    }
    (stage / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    archive = out_dir / f"lambda-fix-{VERSION}-windows-linux.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in sorted(stage.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(stage).as_posix()
            info = zipfile.ZipInfo(f"lambda-fix/{rel}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if p.suffix.lower() in {".dll", ".so", ".bat"} else 0o644) << 16
            zf.writestr(info, p.read_bytes())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (out_dir / f"{archive.name}.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    return archive, manifest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    ap.add_argument("--mod-dir", type=Path, default=ROOT / "build-evidence/bhl-base/mod")
    ap.add_argument("--windows-client", type=Path,
                    default=ROOT / "build-evidence/bhl-windows/client.dll")
    ap.add_argument("--windows-server", type=Path,
                    default=ROOT / "build-evidence/bhl-windows/hl.dll")
    ap.add_argument("--linux-client", type=Path,
                    default=ROOT / "dist/final-linux-build/client.so")
    ap.add_argument("--linux-server", type=Path,
                    default=ROOT / "dist/final-linux-build/hl.so")
    args = ap.parse_args()
    archive, manifest = build(args.out, args.mod_dir, args.windows_client,
                              args.windows_server, args.linux_client, args.linux_server)
    print(f"wrote {archive} ({archive.stat().st_size} bytes)")
    print(f"sha256={hashlib.sha256(archive.read_bytes()).hexdigest()}")
    print(f"payload files={len(manifest['files'])}; platforms=Windows+Linux; runtime-tested=false")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
