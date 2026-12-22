from pathlib import Path
import tempfile
import unittest

from tools.build_op4_bhl import patch_game_directory_identity

ROOT = Path(__file__).resolve().parents[1]


class OP4ClientGameDirectoryTests(unittest.TestCase):
    def test_client_accepts_gearbox_and_gearbox_addon_but_keeps_valve_guard(self):
        upstream = ROOT / ".cache/upstreams/op4/game_shared/filesystem_utils.cpp"
        self.assertTrue(upstream.is_file(), "run `python -m merge.cli fetch` first")
        with tempfile.TemporaryDirectory() as td:
            tree = Path(td)
            target = tree / "game_shared/filesystem_utils.cpp"
            target.parent.mkdir(parents=True)
            target.write_bytes(upstream.read_bytes())

            patch_game_directory_identity(tree, [])
            source = target.read_text(encoding="utf-8")

        self.assertIn('modDirectoryName.length() == strlen("gearbox")', source)
        self.assertIn('modDirectoryName.length() == strlen(prefix)', source)
        self.assertNotIn(
            'if (strnicmp(modDirectoryName.c_str(), prefix, strlen(prefix)) == 0)',
            source,
        )
        self.assertIn('return false;\n\n\tfor (const auto prefix : ValveGameDirectoryPrefixes)', source)


if __name__ == "__main__":
    unittest.main()
