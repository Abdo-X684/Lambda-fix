#!/usr/bin/env python3
"""Copy and identify the matching MSVC Win32 DLLs for a Windows package."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
from pathlib import Path


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_pe32_dll(path: Path) -> None:
    data = path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise SystemExit(f"{path}: missing DOS/PE header")
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_offset + 24 > len(data) or data[pe_offset:pe_offset + 4] != b"PE\0\0":
        raise SystemExit(f"{path}: invalid PE signature")
    machine, _, _, _, _, _, characteristics = struct.unpack_from(
        "<HHIIIHH", data, pe_offset + 4)
    if machine != 0x14C or not (characteristics & 0x2000):
        raise SystemExit(f"{path}: expected an i386 PE32 DLL")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--client", type=Path, required=True)
    ap.add_argument("--server", type=Path, required=True,
                    help="BHL server build output (retained for build diagnostics)")
    ap.add_argument("--opfor-server", type=Path, required=True,
                    help="full Opposing Force server DLL built from the pinned OP4 SDK")
    ap.add_argument("--run", required=True)
    ap.add_argument("--source-commit", required=True,
                    help="source commit for the current OP4 server build")
    ap.add_argument("--client-run")
    ap.add_argument("--client-source-commit")
    ap.add_argument("--server-run")
    ap.add_argument("--server-source-commit")
    ap.add_argument("--opfor-run")
    ap.add_argument("--opfor-source-commit")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if not args.run.isdigit() or len(args.source_commit) != 40:
        raise SystemExit("expected numeric Actions run ID and full 40-character source SHA")
    provenance = {
        "client": (args.client_run or args.run,
                   args.client_source_commit or args.source_commit),
        "server": (args.server_run or args.run,
                   args.server_source_commit or args.source_commit),
        "opfor_server": (args.opfor_run or args.run,
                          args.opfor_source_commit or args.source_commit),
    }
    for name, (run_id, commit) in provenance.items():
        if not run_id.isdigit() or len(commit) != 40:
            raise SystemExit(f"{name}: expected numeric Actions run ID and full source SHA")
    for src in (args.client, args.server, args.opfor_server):
        if not src.is_file():
            raise SystemExit(f"missing build output: {src}")
        verify_pe32_dll(src)
    args.out.mkdir(parents=True, exist_ok=True)
    client = args.out / "client.dll"
    server = args.out / "hl.dll"
    opfor_server = args.out / "opfor.dll"
    shutil.copyfile(args.client, client)
    shutil.copyfile(args.server, server)
    shutil.copyfile(args.opfor_server, opfor_server)
    manifest = {
        "architecture": "PE32 i386 MSVC",
        "build_run": args.run,
        "source_commit": args.source_commit,
        "runtime_tested": False,
        "client": {
            "bytes": client.stat().st_size,
            "sha256": sha(client),
            "build_run": provenance["client"][0],
            "source_commit": provenance["client"][1],
        },
        "server": {
            "bytes": server.stat().st_size,
            "sha256": sha(server),
            "build_run": provenance["server"][0],
            "source_commit": provenance["server"][1],
        },
        "opfor_server": {
            "bytes": opfor_server.stat().st_size,
            "sha256": sha(opfor_server),
            "build_run": provenance["opfor_server"][0],
            "source_commit": provenance["opfor_server"][1],
            "source": "pinned halflife-op4-updated SDK with Lambda-fix integration",
            "package_destination": "gearbox_addon/dlls/opfor.dll",
            "object_boost_integrated": True,
        },
        "note": "The addon server is the full OP4 server DLL; hl.dll is retained as separate BHL build evidence. Per-DLL source commits and workflow runs are recorded separately. Build/PE checks are not an in-game test.",
    }
    (args.out / "WINDOWS_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
