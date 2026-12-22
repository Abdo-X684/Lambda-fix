#!/usr/bin/env python3
"""Refresh the unreleased OP4 client/server bundle with a freshly built client.

The committed bundle is the template for non-binary assets. GitHub Actions
replaces its client.dll with the DLL built in that run, records matching build
provenance, regenerates MANIFEST.json, and writes a SHA-256 sidecar.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEMPLATE = ROOT / "build-evidence/bhl-windows-mod/lambda-fix-op4-custom-client-server.zip"
DEFAULT_CLIENT = ROOT / "build-evidence/op4-bhl-windows/client.dll"
DEFAULT_PROVENANCE = ROOT / "build-evidence/op4-bhl-windows/OP4_BHL_PROVENANCE.json"
DEFAULT_OUTPUT = DEFAULT_TEMPLATE
CLIENT_PATH = "gearbox_addon/cl_dlls/client.dll"
SERVER_PATH = "gearbox_addon/dlls/opfor.dll"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build(template: Path, client_path: Path, provenance_path: Path, output: Path,
          run_id: str, source_commit: str, workflow_url: str) -> Path:
    client = client_path.read_bytes()
    provenance = provenance_path.read_bytes()
    if len(client) < 2 or client[:2] != b"MZ":
        raise ValueError("client.dll is not a Windows PE image")
    try:
        provenance_obj = json.loads(provenance)
    except json.JSONDecodeError as exc:
        raise ValueError("client build provenance is not valid JSON") from exc
    if provenance_obj.get("kind") != "op4-base-with-bhl-systems":
        raise ValueError("unexpected OP4 client provenance")
    if not run_id.isdigit() or len(source_commit) != 40:
        raise ValueError("run id and full source commit are required")

    with zipfile.ZipFile(template, "r") as src:
        bad = src.testzip()
        if bad is not None:
            raise ValueError(f"template archive CRC error: {bad}")
        if "MANIFEST.json" not in src.namelist():
            raise ValueError("template is missing MANIFEST.json")
        files = {name: src.read(name) for name in src.namelist() if name != "MANIFEST.json"}
        old_manifest = json.loads(src.read("MANIFEST.json"))

    if CLIENT_PATH not in files or SERVER_PATH not in files:
        raise ValueError("template must contain both custom client and OP4 server DLLs")
    if any(name.lower().endswith("liblist.gam") for name in files):
        raise ValueError("template must not contain a synthetic liblist.gam")
    files[CLIENT_PATH] = client
    files["docs/OP4_BHL_PROVENANCE.json"] = provenance

    build_info = json.loads(files["docs/BUILD_INFO.json"])
    client_info = build_info["contents"][CLIENT_PATH]
    client_info.update({
        "bytes": len(client),
        "sha256": sha(client),
        "source_commit": source_commit,
        "workflow_run": run_id,
        "workflow_url": workflow_url,
    })
    files["docs/BUILD_INFO.json"] = (json.dumps(build_info, ensure_ascii=False, indent=2) + "\n").encode()

    notes = files["docs/RELEASE_NOTES.md"].decode("utf-8")
    fix_line = "- Client DLL and provenance refreshed by GitHub Actions for this package build."
    notes = "\n".join(line for line in notes.splitlines() if not line.startswith("- Client DLL and provenance refreshed by GitHub Actions"))
    notes = notes.rstrip() + "\n" + fix_line + "\n"
    files["docs/RELEASE_NOTES.md"] = notes.encode("utf-8")

    manifest = old_manifest
    manifest["contents"][CLIENT_PATH].update({
        "bytes": len(client),
        "sha256": sha(client),
        "source_commit": source_commit,
        "workflow_run": run_id,
        "workflow_url": workflow_url,
    })
    manifest["files"] = {name: sha(data) for name, data in sorted(files.items())}

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as dst:
        for name, data in sorted(files.items()):
            dst.writestr(name, data)
        dst.writestr("MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    with zipfile.ZipFile(output, "r") as check:
        if check.testzip() is not None:
            raise ValueError("generated package failed CRC validation")
        check_manifest = json.loads(check.read("MANIFEST.json"))
        for name, digest in check_manifest["files"].items():
            if sha(check.read(name)) != digest:
                raise ValueError(f"generated package manifest mismatch: {name}")
        if sha(check.read(CLIENT_PATH)) != sha(client):
            raise ValueError("generated package does not contain this run's client.dll")

    digest = sha(output.read_bytes())
    output.with_suffix(output.suffix + ".sha256").write_text(
        f"{digest}  {output.name}\n", encoding="ascii")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    parser.add_argument("--client", type=Path, default=DEFAULT_CLIENT)
    parser.add_argument("--provenance", type=Path, default=DEFAULT_PROVENANCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--workflow-url", default="")
    args = parser.parse_args()
    url = args.workflow_url or f"https://github.com/{'Abdo-X684/Lambda-fix'}/actions/runs/{args.run_id}"
    output = build(args.template, args.client, args.provenance, args.output,
                   args.run_id, args.source_commit, url)
    print(f"wrote {output} ({output.stat().st_size} bytes)")
    print(f"sha256 {sha(output.read_bytes())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
