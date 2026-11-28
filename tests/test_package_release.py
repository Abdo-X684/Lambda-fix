import unittest

from tools.package_release import SOURCE_COMMIT, licenses_text, readme, source_code_text


class ReleasePackageTextTests(unittest.TestCase):
    def test_readme_covers_both_platforms_and_is_honest_about_runtime(self):
        text = readme()
        for expected in (
            "cl_dlls/client.dll", "cl_dlls/client.so", "dlls/opfor.dll",
            "dlls/hl.so", "not tested inside", "libSDL2-2.0.so.0",
            "sv_cheats", "gearbox_addon/",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertNotIn("`gearbox/`", text)

    def test_license_summary_discloses_all_relevant_restrictions(self):
        text = licenses_text()
        for expected in (
            "GPL-3.0", "Half-Life 1 SDK license", "Source 1 SDK",
            "non-commercial", "not included", "corresponding source",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected.lower(), text.lower())

    def test_source_offer_is_pinned_to_binary_source_commit(self):
        self.assertIn(SOURCE_COMMIT, source_code_text())
        self.assertIn("https://github.com/Abdo-X684/Lambda-fix/tree/", source_code_text())


if __name__ == "__main__":
    unittest.main()
