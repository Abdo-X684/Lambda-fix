from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game/client'

class SuitWarningColorTests(unittest.TestCase):
    def test_damage_icons_are_green_and_pulse(self):
        src = (ROOT / 'hud/health.cpp').read_text()
        body = src.split('void CHudHealth::DrawDamage(float flTime)', 1)[1].split('void CHudHealth::UpdateTiles', 1)[0]
        self.assertIn('UnpackRGB(r, g, b, RGB_GREENISH)', body)
        self.assertNotIn('UnpackRGB(r, g, b, RGB_YELLOWISH)', body)
        self.assertIn('ScaleColors(r, g, b, a)', body)
        self.assertIn('sin(flTime * 2)', body)
        self.assertIn('#define RGB_GREENISH  0x0000A000', (ROOT / 'hud.h').read_text())

    def test_damage_direction_color_is_unchanged(self):
        src = (ROOT / 'hud/health.cpp').read_text()
        pain = src.split('void CHudHealth::GetPainColor', 1)[1].split('void CHudHealth::Draw(', 1)[0]
        self.assertIn('RGB_YELLOWISH', pain)
        self.assertIn('r = 250;', pain)
