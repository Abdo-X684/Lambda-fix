"""BunnymodXT is a behavioral reference only; no BXT code may be vendored.

Two behaviors in this project intentionally reproduce BXT's published
defaults:

* the trigger-visibility colour table (the same RGB values and the same
  120/50 alpha pair), and
* the run-timer HUD anchor (left edge, halfway down the screen), plus the
  same stop event (the Gene Worm ``DyingThink``).

That is a behavioral match, not a code copy. BXT is MIT licensed, so the
license notice travels with the package and the attribution is recorded in
the license documents. These tests make sure no BXT code sneaks into the
merged tree or into a shipped archive.
"""
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MERGED = REPO / "bhl-op4/src"
PACKAGE = REPO / "dist/lambda-fix-windows-op4-current.zip"

# Identifiers that only exist in BXT's own implementation.
BXT_ONLY_IDENTIFIERS = (
    "bxt_hud_timer",
    "bxt_hud_timer_anchor",
    "bxt_show_triggers",
    "bxt_show_triggers_legacy",
    "kRenderFxTrigger",
    "EF_RENDERFX_TRIGGER",
    "BunnyModXT",
    "Molodetskikh",
    "CustomHud::",
    "DoAutoStopTasks",
)


class BxtAttributionTests(unittest.TestCase):
    def test_no_bxt_code_in_the_merged_tree(self):
        offenders = []
        for path in sorted(MERGED.rglob("*")):
            if not path.is_file() or path.suffix not in (".cpp", ".h", ".c", ".hpp"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for identifier in BXT_ONLY_IDENTIFIERS:
                if identifier in text:
                    offenders.append(f"{path}: {identifier}")
        self.assertEqual([], offenders)

    def test_bxt_is_not_a_build_input(self):
        upstreams = (REPO / "upstreams.json").read_text(encoding="utf-8")
        self.assertNotIn("bxt", upstreams.lower())
        self.assertNotIn("BunnyModXT", upstreams)

    def test_license_documents_record_the_attribution(self):
        root_licenses = (REPO / "LICENSES.md").read_text(encoding="utf-8")
        self.assertIn("BunnymodXT", root_licenses)
        self.assertIn("MIT", root_licenses)
        self.assertIn("No BXT source code or binary is included", root_licenses)

        from tools.package_release import licenses_text

        for platform in ("windows", "linux"):
            with self.subTest(platform=platform):
                text = licenses_text(platform)
                self.assertIn("BunnymodXT", text)
                self.assertIn("MIT", text)
                self.assertIn("No BXT source code or binary is included", text)

    def test_bxt_mit_notice_is_shipped(self):
        notice = REPO / "licenses" / "BXT-MIT.txt"
        self.assertTrue(notice.is_file())
        text = notice.read_text(encoding="utf-8")
        self.assertIn("The MIT License (MIT)", text)
        self.assertIn("Ivan Molodetskikh", text)
        self.assertIn("Chong Jiang Wei", text)

    def test_every_packaging_path_ships_the_notice(self):
        release = (REPO / "tools/package_release.py").read_text(encoding="utf-8")
        self.assertIn('"BXT-MIT.txt"', release)
        current = (REPO / "tools/package_op4_current_windows.py").read_text(encoding="utf-8")
        self.assertIn("BXT-MIT.txt", current)
        self.assertIn("licenses_text('windows')", current)

    def test_shipped_package_carries_the_notice_and_no_bxt_code(self):
        if not PACKAGE.is_file():
            self.skipTest("current Windows package not built")
        with zipfile.ZipFile(PACKAGE) as archive:
            names = archive.namelist()
            self.assertIn("docs/licenses/BXT-MIT.txt", names)
            licenses = archive.read("docs/LICENSES.md").decode("utf-8")
            self.assertIn("BunnymodXT", licenses)
            self.assertIn("No BXT source code or binary is included", licenses)
            for name in names:
                self.assertNotIn("bxt", name.lower().replace("bxt-mit", ""))
            for name in names:
                if not name.endswith((".cpp", ".h", ".c")):
                    continue
                text = archive.read(name).decode("utf-8", errors="ignore")
                for identifier in BXT_ONLY_IDENTIFIERS:
                    self.assertNotIn(identifier, text, f"{name} contains {identifier}")


if __name__ == "__main__":
    unittest.main()
