import hashlib
import json
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import package_op4_current_windows as package


class DiagnosticPackageTests(unittest.TestCase):
    @staticmethod
    def _dll(marker: bytes) -> bytes:
        data = bytearray(128)
        data[:2] = b"MZ"
        struct.pack_into("<I", data, 0x3C, 64)
        data[64:68] = b"PE\0\0"
        struct.pack_into("<H", data, 68, 0x14C)
        struct.pack_into("<H", data, 64 + 22, 0x2000)
        data[96:96 + len(marker)] = marker
        return bytes(data)

    def _make_evidence(self, root: Path):
        evidence_dir = root / "evidence"
        evidence_dir.mkdir()
        dlls = {
            "client": self._dll(b"client"),
            "server": self._dll(b"bhl-server"),
            "opfor_server": self._dll(b"op4-server"),
        }
        for name, data in dlls.items():
            filename = {"client": "client.dll", "server": "hl.dll",
                        "opfor_server": "opfor.dll"}[name]
            (evidence_dir / filename).write_bytes(data)
        manifest = {
            "architecture": "PE32 i386 MSVC",
            "build_run": "123456",
            "source_commit": "a" * 40,
            "client": {"bytes": len(dlls["client"]),
                       "sha256": hashlib.sha256(dlls["client"]).hexdigest()},
            "server": {"bytes": len(dlls["server"]),
                       "sha256": hashlib.sha256(dlls["server"]).hexdigest()},
            "opfor_server": {
                "bytes": len(dlls["opfor_server"]),
                "sha256": hashlib.sha256(dlls["opfor_server"]).hexdigest(),
                "source": "pinned halflife-op4-updated SDK with Lambda-fix integration",
                "package_destination": "gearbox/dlls/opfor.dll",
            },
        }
        (evidence_dir / "WINDOWS_MANIFEST.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        return evidence_dir

    def _make_base(self, root: Path) -> Path:
        base = root / "base.zip"
        with zipfile.ZipFile(base, "w") as archive:
            archive.writestr("gearbox_addon/dlls/opfor.dll", b"old addon opfor")
            archive.writestr("gearbox_addon/cl_dlls/client.dll", b"old addon client")
            archive.writestr("gearbox/dlls/opfor.dll", b"old active opfor")
            archive.writestr("gearbox/cl_dlls/client.dll", b"old active client")
            archive.writestr("gearbox_addon/liblist.gam", b"stale")
        return base

    def _build(self, omit_server: bool):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            evidence = self._make_evidence(root)
            base = self._make_base(root)
            output = root / "package.zip"
            with patch.object(package, "BASE", base), patch.object(
                    package, "BASE_SHA256", hashlib.sha256(base.read_bytes()).hexdigest()):
                package.build(evidence, output, "1.0.1-test.1",
                              omit_opfor_server=omit_server)
            with zipfile.ZipFile(output) as archive:
                return {name: archive.read(name) for name in archive.namelist()}

    def test_diagnostic_package_omits_only_custom_server_and_identifies_mode(self):
        files = self._build(omit_server=True)
        self.assertNotIn("gearbox/dlls/opfor.dll", files)
        self.assertIn("gearbox/cl_dlls/client.dll", files)
        self.assertNotIn("gearbox_addon/dlls/opfor.dll", files)
        self.assertNotIn("gearbox_addon/cl_dlls/client.dll", files)
        self.assertNotIn("gearbox_addon/liblist.gam", files)
        manifest = json.loads(files["MANIFEST.json"])
        self.assertTrue(manifest["client_only_diagnostic"])
        self.assertFalse(manifest["active_opfor_server_included"])
        self.assertIn(b"leaves `gearbox/dlls/opfor.dll` untouched", files["INSTALL.md"])

    def test_default_package_keeps_custom_server(self):
        files = self._build(omit_server=False)
        self.assertEqual(files["gearbox/dlls/opfor.dll"], self._dll(b"op4-server"))
        self.assertEqual(files["gearbox/cl_dlls/client.dll"], self._dll(b"client"))
        self.assertNotIn("gearbox_addon/dlls/opfor.dll", files)
        self.assertNotIn("gearbox_addon/cl_dlls/client.dll", files)
        manifest = json.loads(files["MANIFEST.json"])
        self.assertFalse(manifest["client_only_diagnostic"])
        self.assertTrue(manifest["active_opfor_server_included"])
        self.assertEqual(manifest["active_opfor_server_dll_path"], "gearbox/dlls/opfor.dll")


if __name__ == "__main__":
    unittest.main()
