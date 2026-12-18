#!/usr/bin/env python3
"""Assemble a versioned, explicitly untested Windows OP4 build package.

The fixed, checksummed RC1 archive supplies existing UI/resources and licenses;
client and merged BHL+OP4 server DLLs are replaced by a matching Windows
Actions build. The output is a release-candidate package, not a claim of an
in-game verified fix.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_DEFAULT = ROOT / "downloads/v0.1.8-beta-rc1/lambda-fix-windows-0.1.8-beta-rc1.zip"
BASE_SHA256 = "c280fcd79118066233fdcfd159755c318354dcec0f886d9c0e391fcc23214479"
VERSION_DEFAULT = "0.1.9-beta-rc2"
EVIDENCE_DEFAULT = ROOT / "build-evidence/op4-weapon-prediction"
OUTPUT_DEFAULT = ROOT / "build-evidence/bhl-windows-mod/v0.1.9-beta-rc2/lambda-fix-windows-0.1.9-beta-rc2.zip"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_pe32_dll(data: bytes, label: str) -> None:
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError(f"{label}: missing DOS header")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if pe + 24 > len(data) or data[pe:pe + 4] != b"PE\0\0":
        raise ValueError(f"{label}: invalid PE signature")
    machine, _, _, _, _, _, characteristics = struct.unpack_from("<HHIIIHH", data, pe + 4)
    if machine != 0x14C or not (characteristics & 0x2000):
        raise ValueError(f"{label}: expected an i386 PE32 DLL")


def build(base: Path, evidence_dir: Path, output: Path, version: str) -> Path:
    if not re.fullmatch(r"0\.\d+\.\d+-(?:alpha|beta)(?:-rc\d+)?", version):
        raise ValueError(f"not a prerelease version in the project's 0.x scheme: {version}")
    base_bytes = base.read_bytes()
    if sha(base_bytes) != BASE_SHA256:
        raise ValueError("base archive checksum differs from the reviewed RC1 archive")

    evidence_path = evidence_dir / "WINDOWS_MANIFEST.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    build_run = str(evidence.get("build_run", ""))
    source_commit = str(evidence.get("source_commit", ""))
    if not build_run.isdigit() or not re.fullmatch(r"[0-9a-f]{40}", source_commit):
        raise ValueError("build evidence must name a numeric run ID and full source commit")
    if evidence.get("architecture") != "PE32 i386 MSVC":
        raise ValueError("build evidence is not for an MSVC Win32 build")
    server_path, client_path = evidence_dir / "hl.dll", evidence_dir / "client.dll"
    server, client = server_path.read_bytes(), client_path.read_bytes()
    verify_pe32_dll(server, "hl.dll")
    verify_pe32_dll(client, "client.dll")
    if sha(server) != evidence["server"]["sha256"] or len(server) != evidence["server"]["bytes"]:
        raise ValueError("server DLL does not match its build evidence")
    if sha(client) != evidence["client"]["sha256"] or len(client) != evidence["client"]["bytes"]:
        raise ValueError("client DLL does not match its build evidence")

    with zipfile.ZipFile(base) as archive:
        if archive.testzip() is not None:
            raise ValueError("base ZIP has a CRC error")
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("base ZIP has duplicate entries")
        files = {name: archive.read(name) for name in names if name != "MANIFEST.json"}
    files["gearbox_addon/dlls/opfor.dll"] = server
    files["gearbox_addon/cl_dlls/client.dll"] = client

    for name in ("HudSubOptionsColors.res", "HudSubOptions.res", "GeneralSubOptions.res"):
        files[f"gearbox_addon/ui/resource/options/{name}"] = (
            ROOT / "bhl-op4/gamedir/ui/resource/options" / name).read_bytes()
    liblist_path = "gearbox_addon/liblist.gam"
    liblist = files[liblist_path].decode("utf-8")
    if 'gamedll "dlls\\opfor.dll"' not in liblist or 'fallback_dir "gearbox"' not in liblist:
        raise ValueError("base package has an unexpected game DLL or fallback directory")
    liblist, count = re.subn(r'version "[^"]+"', f'version "{version}"', liblist)
    if count != 1:
        raise ValueError(f"expected one liblist version field, found {count}")
    files[liblist_path] = liblist.encode("utf-8")

    files["docs/README.md"] = f"""# Lambda-fix {version} — Windows release candidate

This is an experimental Windows package built from source `{source_commit}` by [GitHub Actions run {build_run}](https://github.com/Abdo-X684/Lambda-fix/actions/runs/{build_run}). The Win32 client and merged BHL+OP4 game server were built together with MSVC. The server DLL is installed as `gearbox_addon/dlls/opfor.dll` for Opposing Force.

The build includes OP4 weapon-prediction state synchronization. The Shock Rifle retains OP4 Updated's discharge, dry-fire, and recharge timing, with only a narrow held-empty attack gate that resumes immediately on ammo return. The source/build checks do **not** prove that this resolves the reported in-game weapon glitch: this package has **not** been tested in GoldSrc/Opposing Force. Keep it experimental and back up any existing `gearbox_addon` directory and saves.

Requires a legitimate Half-Life and Opposing Force installation. No retail maps, models, sounds, music, or other game assets are included. See `INSTALL.md`, `RUNTIME_TESTS.md`, `SOURCE_CODE.md`, and `LICENSES.md`.
""".encode("utf-8")
    files["docs/INSTALL.md"] = b"""# Windows installation

1. Install Half-Life and Opposing Force first. Back up or rename any existing `gearbox_addon` folder.
2. Extract this archive into the Half-Life directory, so `gearbox_addon`, `gearbox`, and `valve` are sibling folders. Do not replace the retail `gearbox` folder.
3. Launch with `hl.exe -game gearbox_addon -console`.
4. To revert, remove `gearbox_addon` and restore your backup.

This is an experimental Windows release candidate and has not been tested in game.
"""
    # Match the older Windows packages: users see README.md and INSTALL.md
    # beside the gearbox_addon folder as soon as they open/extract the ZIP.
    files["README.md"] = files["docs/README.md"]
    files["INSTALL.md"] = files["docs/INSTALL.md"]
    files["docs/RUNTIME_TESTS.md"] = b"""# Runtime test status

Not tested inside GoldSrc/Opposing Force. The user-reported weapon glitch, campaign play, save/load, stability, and gameplay behavior remain unverified. Compilation, PE checks, ZIP integrity, and source-level tests are not runtime tests. Back up saves and existing installations.
"""
    files["docs/SOURCE_CODE.md"] = f"""# Source and build evidence

- Source commit: `{source_commit}`
- Windows Actions run: https://github.com/Abdo-X684/Lambda-fix/actions/runs/{build_run}
- Client SHA-256: `{sha(client)}`
- Merged server SHA-256 (packaged as `opfor.dll`): `{sha(server)}`

The source tree and exact pinned upstream revisions are available in the linked repository commit. The build was checked as PE32/i386; it was not run inside the game.
""".encode("utf-8")
    files["docs/RELEASE_NOTES.md"] = f"""# {version}

- Rebuilt the Windows client and merged BHL+OP4 server together from `{source_commit}` (Actions run {build_run}).
- Carries OP4 weapon-prediction state synchronization.
- Preserves OP4 Updated Shock Rifle discharge, dry-fire, and recharge timing; adds only a held-empty attack gate that resumes immediately on ammo return. The animation report is not runtime-confirmed fixed.
- Status: release candidate; in-game result not tested and not claimed fixed.
""".encode("utf-8")
    audit = ROOT / "docs/OP4_WEAPONS_HEALTH_AUDIT_AR.md"
    if audit.is_file():
        files["docs/OP4_WEAPONS_HEALTH_AUDIT_AR.md"] = audit.read_bytes()

    manifest = {
        "kind": "goldsrc-windows-mod-release-candidate",
        "version": version,
        "platform": "Windows Win32 / PE32 i386",
        "mod_directory": "gearbox_addon",
        "source_commit": source_commit,
        "windows_workflow_run": build_run,
        "in_game_tested": False,
        "reported_weapon_glitch_verified_fixed": False,
        "shock_rifle_native_empty_ammo_behavior_preserved": True,
        "shock_rifle_reported_glitch_verified_fixed": False,
        "retail_game_assets_included": False,
        "build_evidence": {
            "client": {"bytes": len(client), "sha256": sha(client)},
            "server_as_opfor_dll": {"bytes": len(server), "sha256": sha(server)},
        },
        "files": {name: {"bytes": len(data), "sha256": sha(data)}
                  for name, data in sorted(files.items())},
    }
    files["MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise ValueError("new package failed ZIP integrity check")
        if any(name.lower().endswith((".bsp", ".wad")) for name in archive.namelist()):
            raise ValueError("package must not contain retail maps or WAD assets")
    digest = sha(output.read_bytes())
    output.with_suffix(output.suffix + ".sha256").write_text(
        f"{digest}  {output.name}\n", encoding="ascii")
    notes = output.parent / "BUILD_NOTES.txt"
    notes.write_text(
        f"Lambda-fix {version} Windows release candidate\n"
        f"Source commit: {source_commit}\nWindows Actions run: {build_run}\n"
        f"Client SHA-256: {sha(client)}\nServer SHA-256: {sha(server)}\n"
        f"Package SHA-256: {digest}\n"
        "PE32/i386 and package integrity checked. NOT tested in game; weapon fix not runtime-confirmed.\n",
        encoding="utf-8")
    print(f"{output} ({output.stat().st_size} bytes, {len(files)} files)")
    print(f"sha256={digest}; version={version}; runtime-tested=false")
    return output


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", type=Path, default=BASE_DEFAULT)
    ap.add_argument("--evidence", type=Path, default=EVIDENCE_DEFAULT)
    ap.add_argument("--output", type=Path, default=OUTPUT_DEFAULT)
    ap.add_argument("--version", default=VERSION_DEFAULT)
    args = ap.parse_args()
    build(args.base, args.evidence, args.output, args.version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
