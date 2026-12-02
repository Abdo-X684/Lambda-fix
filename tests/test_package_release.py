import re
import unittest
from pathlib import Path

from tools.package_release import (
    OPFOR_RUN,
    OPFOR_SOURCE_COMMIT,
    SOURCE_COMMIT,
    WINDOWS_OPFOR,
    install_text,
    validate_windows_opfor,
    licenses_text,
    readme,
    setup_music_script,
    source_code_text,
)

ROOT = Path(__file__).resolve().parents[1]


class ReleasePackageTextTests(unittest.TestCase):
    def test_windows_readme_and_install_are_windows_only(self):
        text = readme("windows") + install_text("windows")
        for expected in (
            "cl_dlls/client.dll", "dlls/opfor.dll", "hl.exe -game gearbox_addon",
            "tools/setup_op4_media.bat", "gearbox_addon/", "gearbox/",
            "not tested inside", "ZIP contents into your Half-Life installation",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertNotIn("cl_dlls/client.so", text)
        self.assertNotIn("dlls/hl.so", text)
        self.assertNotIn("lambda-fix/", text)
        self.assertIn("gearbox/media/", text)

    def test_linux_readme_and_install_are_linux_only(self):
        text = readme("linux") + install_text("linux")
        for expected in (
            "cl_dlls/client.so", "dlls/hl.so", "hl_linux -game gearbox_addon",
            "libSDL2-2.0.so.0", "gearbox_addon/", "gearbox/",
            "not tested inside", "ZIP contents into your Half-Life installation",
            "from `gearbox/media/` to `gearbox_addon/media/`",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertNotIn("cl_dlls/client.dll", text)
        self.assertNotIn("dlls/opfor.dll", text)
        self.assertNotIn("setup_op4_media.bat", text)
        self.assertNotIn("lambda-fix/", text)

    def test_each_package_has_its_own_license_notice(self):
        for platform in ("windows", "linux"):
            with self.subTest(platform=platform):
                text = licenses_text(platform)
                self.assertIn(f"{platform.title()} archive only", text)
                for expected in ("GPL-3.0", "Half-Life 1 SDK license", "Source 1 SDK",
                                 "non-commercial", "not included", "corresponding source"):
                    self.assertIn(expected.lower(), text.lower())

    def test_windows_music_helper_targets_the_mod_and_separate_assets(self):
        script = setup_music_script()
        self.assertIn(r'set "MODDIR=%HLROOT%\gearbox_addon"', script)
        self.assertIn(r'%HLROOT%\gearbox\media', script)
        self.assertIn("-game gearbox_addon", script)
        self.assertNotIn(r'set "MODDIR=%~dp0"', script)

    def test_english_translation_covers_every_bhl_resource_token(self):
        mod = ROOT / "build-evidence/bhl-base/mod"
        references = set()
        for path in mod.rglob("*.res"):
            references.update(re.findall(
                r"#(BHL_[A-Za-z0-9_]+)", path.read_text(encoding="utf-8", errors="ignore")))
        lang = (mod / "ui/resource/language/bugfixedhl_english.txt").read_bytes()
        text = lang.decode("utf-16" if lang.startswith(b"\xff\xfe") else "utf-8-sig")
        translations = set(re.findall(r'"(BHL_[A-Za-z0-9_]+)"\s*"', text))
        self.assertFalse(references - translations, sorted(references - translations))
        self.assertIn("BHL_AdvOptions_Models_NoViewModel", translations)

    def test_source_offer_is_pinned_to_binary_source_commits(self):
        text = source_code_text()
        self.assertIn(SOURCE_COMMIT, text)
        self.assertIn(OPFOR_SOURCE_COMMIT, text)
        self.assertIn(OPFOR_RUN, text)
        self.assertIn("https://github.com/Abdo-X684/Lambda-fix/tree/", text)

    def test_windows_package_requires_the_real_patched_opfor_binary(self):
        mod = ROOT / "build-evidence/bhl-base/mod"
        validate_windows_opfor(WINDOWS_OPFOR, mod)
        with self.assertRaisesRegex(ValueError, "generic hl.dll"):
            validate_windows_opfor(ROOT / "build-evidence/bhl-windows/hl.dll", mod)


if __name__ == "__main__":
    unittest.main()
