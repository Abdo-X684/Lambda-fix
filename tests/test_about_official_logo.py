"""Regression checks for the logo-free About layout and version footer."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AboutLayoutTests(unittest.TestCase):
    def test_about_page_uses_text_branding_without_a_logo_texture(self):
        source = (ROOT / "bhl-op4/src/game/client/gameui/options/options_about.cpp").read_text()
        overlay = (ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/options_about.cpp").read_text()
        self.assertEqual(source, overlay)
        self.assertIn('new vgui2::Label(this, "BHLLabel", "#BHL_AdvOptions_About_BHL")', source)
        self.assertIn("SetFgColor(Color(0, 160, 0, 255))", source)
        self.assertNotIn("lambda_fix_logo", source)
        self.assertNotIn("DrawSetTextureFile", source)
        self.assertNotIn("glyph[]", source)
        self.assertNotIn("CAboutDividerPanel", source)
        self.assertNotIn("AboutDividerPanel", source)
        self.assertNotIn("Color(67, 81, 88, 255)", source)
        header = (ROOT / "bhl-op4/src/game/client/gameui/options/options_about.h").read_text()
        self.assertNotIn("DividerPanel", header)

    def test_version_is_a_small_bottom_right_footer_and_assets_regenerate(self):
        for rel in (
            "bhl-op4/gamedir/ui/resource/options/AboutSubOptions.res",
            "merge/overrides/advanced-options/gamedir/ui/resource/options/AboutSubOptions.res",
        ):
            resource = (ROOT / rel).read_text()
            self.assertIn('"fieldName" "VerLabel"', resource)
            version = resource.split('"VerLabel"', 1)[1].split('}', 1)[0]
            self.assertIn('"xpos" "366"', version)
            self.assertIn('"ypos" "278"', version)
            self.assertIn('"textAlignment" "east"', version)
            self.assertNotIn('"VerTextLabel"', resource)
            homepage = resource.split('"GitHubLink"', 1)[1].split('}', 1)[0]
            issues = resource.split('"IssuesLink"', 1)[1].split('}', 1)[0]
            author = resource.split('"MadeByLabel"', 1)[1].split('}', 1)[0]
            credits = resource.split('"OSSCredits"', 1)[1].split('}', 1)[0]
            self.assertIn('"ypos" "68"', homepage)
            self.assertIn('"ypos" "102"', issues)
            self.assertIn('"ypos" "148"', author)
            self.assertIn('"ypos" "184"', credits)
            for section in (homepage, issues, author, credits):
                self.assertIn('"xpos" "16"', section)
        self.assertFalse((ROOT / "bhl-op4/gamedir/ui/gfx/lambda_fix_logo.tga").exists())
        self.assertFalse((ROOT / "merge/overrides/advanced-options/gamedir/ui/gfx/lambda_fix_logo.tga").exists())
        self.assertEqual(
            (ROOT / "bhl-op4/gamedir/ui/resource/options/AboutSubOptions.res").read_text(),
            (ROOT / "merge/overrides/advanced-options/gamedir/ui/resource/options/AboutSubOptions.res").read_text(),
        )


if __name__ == "__main__":
    unittest.main()
