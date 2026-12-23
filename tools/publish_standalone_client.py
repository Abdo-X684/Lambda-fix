#!/usr/bin/env python3
"""Publish a single freshly built full-package client.dll with provenance."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
from pathlib import Path


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_pe32_dll(data: bytes) -> None:
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError("client.dll is missing a DOS/PE header")
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_offset + 24 > len(data) or data[pe_offset:pe_offset + 4] != b"PE\0\0":
        raise ValueError("client.dll has an invalid PE signature")
    machine, = struct.unpack_from("<H", data, pe_offset + 4)
    characteristics, = struct.unpack_from("<H", data, pe_offset + 22)
    if machine != 0x14C or not (characteristics & 0x2000):
        raise ValueError("expected a Win32/i386 PE DLL")


def publish(client_path: Path, output_dir: Path, run_id: str, source_commit: str,
            workflow_url: str) -> tuple[Path, Path]:
    if not run_id.isdigit() or len(source_commit) != 40:
        raise ValueError("provide a numeric Actions run ID and full source commit")
    data = client_path.read_bytes()
    validate_pe32_dll(data)
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / "client.dll"
    shutil.copyfile(client_path, destination)
    metadata = {
        "artifact": "standalone-client-only",
        "client": {
            "path": "client.dll",
            "architecture": "Win32 PE32/i386 MSVC",
            "bytes": len(data),
            "sha256": sha(data),
            "source_commit": source_commit,
            "workflow_run": run_id,
            "workflow_url": workflow_url,
        },
        "server_included": False,
        "runtime_tested": False,
    }
    info_path = output_dir / "BUILD_INFO.json"
    info_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return destination, info_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--workflow-url", required=True)
    args = parser.parse_args()
    client, info = publish(args.client, args.out, args.run_id,
                           args.source_commit, args.workflow_url)
    print(f"published {client} ({client.stat().st_size} bytes)")
    print(f"sha256 {sha(client.read_bytes())}")
    print(f"metadata {info}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
