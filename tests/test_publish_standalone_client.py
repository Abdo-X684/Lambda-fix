import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tools.publish_standalone_client import publish

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "build-evidence/bhl-windows/client.dll"


class PublishStandaloneClientTests(unittest.TestCase):
    def test_publishes_only_the_validated_full_package_client_and_identity(self):
        source = CLIENT.read_bytes()
        with tempfile.TemporaryDirectory() as td:
            dll, info_path = publish(
                CLIENT, Path(td), "123456", "a" * 40,
                "https://github.com/example/repo/actions/runs/123456",
            )
            info = json.loads(info_path.read_text(encoding="utf-8"))
            self.assertEqual(dll.read_bytes(), source)
            self.assertEqual(info["artifact"], "standalone-client-only")
            self.assertFalse(info["server_included"])
            self.assertEqual(info["client"]["bytes"], len(source))
            self.assertEqual(info["client"]["sha256"], hashlib.sha256(source).hexdigest())
            self.assertEqual(info["client"]["workflow_run"], "123456")

    def test_rejects_invalid_binary(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "bad.dll"
            source.write_bytes(b"not a DLL")
            with self.assertRaises(ValueError):
                publish(source, Path(td) / "out", "123456", "a" * 40, "https://example.test/run")


if __name__ == "__main__":
    unittest.main()
