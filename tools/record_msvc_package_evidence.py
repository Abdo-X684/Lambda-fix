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
    ap.add_argument("--server", type=Path, required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--source-commit", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if not args.run.isdigit() or len(args.source_commit) != 40:
        raise SystemExit("expected numeric Actions run ID and full 40-character source SHA")
    for src in (args.client, args.server):
        if not src.is_file():
            raise SystemExit(f"missing build output: {src}")
        verify_pe32_dll(src)
    args.out.mkdir(parents=True, exist_ok=True)
    client = args.out / "client.dll"
    server = args.out / "hl.dll"
    shutil.copyfile(args.client, client)
    shutil.copyfile(args.server, server)
    manifest = {
        "architecture": "PE32 i386 MSVC",
        "build_run": args.run,
        "source_commit": args.source_commit,
        "runtime_tested": False,
        "client": {"bytes": client.stat().st_size, "sha256": sha(client)},
        "server": {"bytes": server.stat().st_size, "sha256": sha(server)},
        "note": "Both DLLs were built together from the same BHL+OP4 source tree. Build/PE checks are not an in-game test.",
    }
    (args.out / "WINDOWS_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
