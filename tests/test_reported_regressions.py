"""Regression guards; static checks do not replace GoldSrc testing."""
from pathlib import Path
import re
import unittest
ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'bhl-op4/src/game/server'
HUD = ROOT / 'bhl-op4/src/game/client/hud'

class ReportedRegressionsTests(unittest.TestCase):
    def test_op4_skill_fields_are_populated_and_cvars_registered(self):
        skill = (SERVER / 'skill.h').read_text().split('/* OP4-MERGE: OP4 skilldata_t')[1].split('};')[0]
        fields = re.findall(r'float\s+(\w+);', skill)
        rules = (SERVER / 'gamerules.cpp').read_text()
        assignments = dict(re.findall(r'gSkillData\.(\w+)\s*=\s*GetSkillCvar\("([\w]+)"\)', rules))
        game = (SERVER / 'game.cpp').read_text()
        self.assertEqual(len(fields), 62)
        for field in fields:
            with self.subTest(field=field):
                self.assertIn(field, assignments)
                for level in '123':
                    name = assignments[field] + level
                    self.assertRegex(game, rf'cvar_t\s+{name}\s*=')
                    self.assertIn(f'CVAR_REGISTER(&{name})', game)
        self.assertIn('"sk_gonome_dmg_one_bite2", "14"', game)
        self.assertIn('"sk_pitdrone_dmg_bite2",', game)

    def test_speed_color_is_registered_and_used(self):
        speed = (HUD / 'speedometer.cpp').read_text()
        self.assertIn('ConVar hud_speedometer_color("hud_speedometer_color", "255 160 0"', speed)
        self.assertIn('ParseColor(hud_speedometer_color.GetString()', speed)
        self.assertIn('hud_speedometer_color', (ROOT / 'bhl-op4/src/game/client/gameui/options/options_hud_colors.cpp').read_text())

    def test_op4_night_vision_sprite_is_guarded(self):
        flash = (HUD / 'flashlight.cpp').read_text()
        player = (SERVER / 'player.cpp').read_text()
        self.assertIn('sprites/of_nv_b.spr', flash)
        self.assertIn('frames > 0 && width > 0 && height > 0', flash)
        start = player.index('BOOL CBasePlayer ::FlashlightIsOn')
        end = player.index('ForceClientDllUpdate', start)
        self.assertIn('EF_BRIGHTLIGHT', player[start:end])
        self.assertNotIn('EF_DIMLIGHT', player[start:end])
        self.assertIn('SOUND_FLASHLIGHT_OFF "items/flashlight2.wav"', (SERVER / 'player.h').read_text())
