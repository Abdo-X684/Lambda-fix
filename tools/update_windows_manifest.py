#!/usr/bin/env python3
"""Refresh Windows build evidence after an MSVC DLL build.

Called from the Windows workflow after it has copied the fresh DLLs into
``build-evidence/bhl-windows/``. It updates the manifest hashes and the
checked-in source-hash list, so the published commit is self-consistent and
``tools/weapon_inventory.py --check`` does not need a local follow-up commit.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys_path = ROOT / "tools"
import sys  # noqa: E402
sys.path.insert(0, str(sys_path))
from refresh_source_hashes import refresh  # noqa: E402

EVIDENCE = ROOT / "build-evidence/bhl-windows"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_head() -> str:
    import subprocess
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return ""
    return out.stdout.strip()


def main() -> int:
    refresh(EVIDENCE / "SOURCES.sha256")
    manifest_path = EVIDENCE / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text())
    for name in ("client.dll", "hl.dll", "opfor.dll"):
        p = EVIDENCE / name
        if not p.is_file():
            raise SystemExit(f"missing rebuilt {p}")
        if name == "opfor.dll":
            manifest["libraries"][name] = {
                "bytes": p.stat().st_size,
                "is_windows_dll": True,
                "path": "build-evidence/bhl-windows/opfor.dll",
                "pe32_i386": True,
                "sha256": sha256(p),
                "source": "pinned halflife-op4-updated SDK with Lambda-fix integration",
            }
        else:
            manifest["libraries"][name]["bytes"] = p.stat().st_size
            manifest["libraries"][name]["sha256"] = sha256(p)
    manifest["workflow_run"] = os.environ.get("GITHUB_RUN_ID", "workflow_dispatch")
    manifest["note"] = (
        "The client.dll and hl.dll are built from the BHL-based bhl-op4 tree with "
        "Visual Studio 2022 MSVC / Win32; opfor.dll is built separately from the "
        "pinned full OP4 SDK with Lambda-fix server integration. The target-only "
        "/Zc:threadSafeInit- rule removes "
        "pre-DllMain TLS callbacks; no post-hoc binary zeroing is needed. The BHL client "
        "reads OP4's 64-bit Weapons user message and transfers 64 weapon prediction slots. "
        "All ten OP4 weapons remain wired for client prediction. NOT tested in-game here.")
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"updated {manifest_path.relative_to(ROOT)} and SOURCES.sha256")

    # The packaging scripts read WINDOWS_MANIFEST.json to bind a package to one
    # exact build. Keep it in step with the binaries that were just published.
    windows_manifest_path = EVIDENCE / "WINDOWS_MANIFEST.json"
    windows_manifest = json.loads(windows_manifest_path.read_text())
    run_id = os.environ.get("GITHUB_RUN_ID", "workflow_dispatch")
    source_commit = os.environ.get("GITHUB_SHA") or _git_head()
    server = EVIDENCE / "hl.dll"
    client = EVIDENCE / "client.dll"
    windows_manifest["build_run"] = run_id
    windows_manifest["source_commit"] = source_commit
    windows_manifest["sha256"] = sha256(server)
    windows_manifest["bytes"] = server.stat().st_size
    windows_manifest["client"]["sha256"] = sha256(client)
    windows_manifest["client"]["bytes"] = client.stat().st_size
    windows_manifest["runtime_tested"] = False
    windows_manifest_path.write_text(
        json.dumps(windows_manifest, indent=2, sort_keys=True) + "\n")
    print(f"updated {windows_manifest_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
