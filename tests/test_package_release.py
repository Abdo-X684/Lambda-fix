import unittest

from tools.package_release import (
    SOURCE_COMMIT,
    install_text,
    licenses_text,
    readme,
    source_code_text,
    setup_music_script,
)


class ReleasePackageTextTests(unittest.TestCase):
    def test_windows_readme_and_install_are_windows_only(self):
        text = readme("windows") + install_text("windows")
        for expected in (
            "cl_dlls/client.dll", "dlls/opfor.dll", "hl.exe -game gearbox_addon",
            "setup_op4_media.bat", "gearbox/", "gearbox_addon/", "not tested inside",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertNotIn("cl_dlls/client.so", text)
        self.assertNotIn("dlls/hl.so", text)
        self.assertNotIn("Extract the `lambda-fix/`", text)
        self.assertIn("ZIP contents into your Half-Life installation", text)
        self.assertNotIn("gearbox_addon/media/", text)

    def test_linux_readme_and_install_are_linux_only(self):
        text = readme("linux") + install_text("linux")
        for expected in (
            "cl_dlls/client.so", "dlls/hl.so", "hl_linux -game gearbox_addon",
            "libSDL2-2.0.so.0", "gearbox/", "gearbox_addon/", "not tested inside",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertNotIn("cl_dlls/client.dll", text)
        self.assertNotIn("dlls/opfor.dll", text)
        self.assertNotIn("setup_op4_media.bat", text)
        self.assertNotIn("Extract `lambda-fix/`", text)
        self.assertIn("ZIP contents into your Half-Life installation", text)
        self.assertIn("from `gearbox/media/` to `gearbox_addon/media/`", text)

    def test_each_package_has_its_own_license_notice(self):
        for platform in ("windows", "linux"):
            with self.subTest(platform=platform):
                text = licenses_text(platform)
                self.assertIn(f"{platform.title()} archive only", text)
                for expected in ("GPL-3.0", "Half-Life 1 SDK license", "Source 1 SDK",
                                 "non-commercial", "not included", "corresponding source"):
                    self.assertIn(expected.lower(), text.lower())

    def test_windows_music_helper_targets_sibling_game_folders(self):
        script = setup_music_script()
        self.assertIn('set "MODDIR=%HLROOT%\\gearbox_addon"', script)
        self.assertIn('%HLROOT%\\gearbox\\media', script)
        self.assertIn('-game gearbox_addon', script)
        self.assertNotIn('set "MODDIR=%~dp0"', script)

    def test_source_offer_is_pinned_to_binary_source_commit(self):
        self.assertIn(SOURCE_COMMIT, source_code_text())
        self.assertIn("https://github.com/Abdo-X684/Lambda-fix/tree/", source_code_text())


if __name__ == "__main__":
    unittest.main()
