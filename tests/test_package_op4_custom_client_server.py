import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from tools.package_op4_custom_client_server import build

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "build-evidence/bhl-windows-mod/lambda-fix-op4-custom-client-server.zip"
CLIENT = ROOT / "build-evidence/op4-bhl-windows/client.dll"
PROVENANCE = ROOT / "build-evidence/op4-bhl-windows/OP4_BHL_PROVENANCE.json"


class CustomClientServerPackageTests(unittest.TestCase):
    def test_repackage_inserts_fresh_client_and_regenerates_manifest_and_checksum(self):
        client = CLIENT.read_bytes()
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "bundle.zip"
            build(TEMPLATE, CLIENT, PROVENANCE, output, "123456", "a" * 40,
                  "https://github.com/Abdo-X684/Lambda-fix/actions/runs/123456")

            with zipfile.ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                manifest = json.loads(archive.read("MANIFEST.json"))
                self.assertEqual(archive.read("gearbox_addon/cl_dlls/client.dll"), client)
                self.assertNotIn("gearbox_addon/liblist.gam", archive.namelist())
                for name, digest in manifest["files"].items():
                    self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
                info = json.loads(archive.read("docs/BUILD_INFO.json"))
                client_info = info["contents"]["gearbox_addon/cl_dlls/client.dll"]
                self.assertEqual(client_info["workflow_run"], "123456")
                self.assertEqual(client_info["source_commit"], "a" * 40)
            expected_zip_hash = hashlib.sha256(output.read_bytes()).hexdigest()
            sidecar = output.with_suffix(output.suffix + ".sha256").read_text()
            self.assertIn(expected_zip_hash, sidecar)


if __name__ == "__main__":
    unittest.main()
