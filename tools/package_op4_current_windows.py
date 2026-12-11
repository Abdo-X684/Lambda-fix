#!/usr/bin/env python3
"""Assemble the versioned Windows RC from matching MSVC DLL evidence.

The ``gearbox_addon`` directory is an extra content folder alongside retail
``gearbox`` and intentionally ships no ``liblist.gam``. Launch with
``-game gearbox`` after enabling custom addon content in the video options.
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
DEFAULT_VERSION = "0.1.9-beta-rc3"
DEFAULT_EVIDENCE = ROOT / "build-evidence/op4-weapon-prediction"
DEFAULT_OUTPUT = ROOT / "build-evidence/bhl-windows-mod/v0.1.9-beta-rc3/lambda-fix-windows-0.1.9-beta-rc3.zip"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


def build(evidence_dir: Path, output: Path, version: str) -> Path:
    if not re.fullmatch(r"0\.\d+\.\d+-(?:alpha|beta)-rc\d+", version):
        raise ValueError(f"expected a 0.x alpha/beta release candidate version: {version}")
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
    server = (evidence_dir / "hl.dll").read_bytes()
    check_dll(client, "client.dll")
    check_dll(server, "hl.dll")
    for key, data in (("client", client), ("server", server)):
        item = evidence.get(key, {})
        if sha(data) != item.get("sha256") or len(data) != item.get("bytes"):
            raise ValueError(f"{key} DLL does not match the recorded build evidence")

    with zipfile.ZipFile(BASE) as source:
        if source.testzip() is not None:
            raise ValueError("base archive has a CRC error")
        names = source.namelist()
        if len(names) != len(set(names)):
            raise ValueError("base archive has duplicate entries")
        files = {name: source.read(name) for name in names if name != "MANIFEST.json"}

    files["gearbox_addon/dlls/opfor.dll"] = server
    files["gearbox_addon/cl_dlls/client.dll"] = client
    del files['gearbox_addon/liblist.gam']
    if any(name.lower().endswith("liblist.gam") for name in files):
        raise ValueError("the content-only addon package must not include liblist.gam")

    resource_root = ROOT / "bhl-op4/gamedir/ui/resource"
    for name in ("AboutSubOptions.res", "MoreSubOptions.res", "HudSubOptionsColors.res",
                 "HudSubOptions.res", "GeneralSubOptions.res"):
        files[f"gearbox_addon/ui/resource/options/{name}"] = (
            resource_root / "options" / name).read_bytes()
    files["gearbox_addon/ui/resource/language/bugfixedhl_english.utf8.txt"] = (
        resource_root / "language/bugfixedhl_english.utf8.txt").read_bytes()

    from tools.package_release import licenses_text
    files["docs/LICENSES.md"] = licenses_text('windows').encode("utf-8")
    license_path = ROOT / "licenses/BXT-MIT.txt"
    if license_path.is_file():
        files["docs/licenses/BXT-MIT.txt"] = license_path.read_bytes()

    readme = f"""# Lambda-fix {version} — Windows release candidate

This experimental Windows package was built from source commit `{commit}` by [GitHub Actions run {run}](https://github.com/Abdo-X684/Lambda-fix/actions/runs/{run}). The Win32 client and merged Opposing Force game server were built together with MSVC.

The package contains the seven requested maintenance fixes. Compilation and source checks are **not** an in-game test; weapon timing, server startup, and multiplayer compatibility still need runtime confirmation. Back up an existing `gearbox_addon` folder and saves before installing.

Requires legitimate Half-Life and Opposing Force installations. Retail maps, models, sounds, music, and other game assets are not included. See `INSTALL.md`, `docs/RUNTIME_TESTS.md`, `docs/SOURCE_CODE.md`, and `docs/LICENSES.md`.
"""
    install = """# Windows installation

This is an addon content package. It deliberately contains **no `liblist.gam`**, so the retail Opposing Force game configuration remains authoritative.

1. Install Half-Life and Opposing Force, then back up or remove any older `gearbox_addon` folder.
2. Extract the archive into the Half-Life directory so `gearbox_addon/`, `gearbox/`, and `valve/` are siblings. Do not replace the retail `gearbox/` folder.
3. Start Opposing Force, enable **Allow custom addon content** in Video options, then quit.
4. Launch with `hl.exe -game gearbox -console`.

The engine loads `gearbox_addon` as extra content while running the retail `gearbox` game. To revert, remove `gearbox_addon` and disable the custom-addon option.
"""
    files["README.md"] = readme.encode()
    files["INSTALL.md"] = install.encode()
    files["docs/README.md"] = readme.encode()
    files["docs/INSTALL.md"] = install.encode()
    files["docs/RUNTIME_TESTS.md"] = b"""# Runtime test status

This release candidate has not been tested inside GoldSrc/Opposing Force. The reported issues (including Pipewrench responsiveness, creating a second server, and native-server compatibility) remain unverified in-game. Build, source, and archive checks do not establish runtime correctness.
"""
    files["docs/SOURCE_CODE.md"] = f"""# Source and build evidence

- Source commit: `{commit}`
- Windows Actions run: https://github.com/Abdo-X684/Lambda-fix/actions/runs/{run}
- Client SHA-256: `{sha(client)}`
- Server SHA-256 (packaged as `opfor.dll`): `{sha(server)}`

The source and build scripts are available in the linked repository commit. No GitHub Release is created by this workflow.
""".encode()
    files["docs/RELEASE_NOTES.md"] = f"""# {version}

- Restrict the `impulse 101` penguin grant to multiplayer.
- Preserve the original OP4 Updated Pipewrench hit/miss and heavy-swing timings.
- Remove unsafe ServerBrowser thread termination from DLL detach.
- Set the main HUD color default to green.
- Identify Lambda-fix and link its project and issues in About.
- Exclude `liblist.gam` from the addon content package.
- Correct the More Options sound-control layout.
- Source commit `{commit}`; Actions run {run}. In-game testing remains pending.
""".encode()

    manifest = {
        "kind": "goldsrc-windows-mod-release-candidate",
        "version": version,
        "platform": "Windows Win32 / PE32 i386",
        "mod_directory": "gearbox_addon",
        "game_directory": "gearbox",
        "install_model": "bugfixedhl-content-folder",
        "liblist_gam_included": False,
        "source_commit": commit,
        "windows_workflow_run": run,
        "in_game_tested": False,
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
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise ValueError("new package failed ZIP integrity check")
        if any(name.lower().endswith("liblist.gam") for name in archive.namelist()):
            raise ValueError("new package unexpectedly contains liblist.gam")
    output.with_suffix(output.suffix + ".sha256").write_text(
        f"{sha(output.read_bytes())}  {output.name}\n", encoding="ascii")
    print(f"{output} {sha(output.read_bytes())} ({len(files)} files)")
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--version", default=DEFAULT_VERSION)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    evidence = args.evidence if args.evidence.is_absolute() else ROOT / args.evidence
    output = args.output if args.output.is_absolute() else ROOT / args.output
    build(evidence, output, args.version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
