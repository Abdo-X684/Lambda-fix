"""Regression checks for OP4 preferences and the impulse loadout."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4'

class PreferencesTest(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text()

    def test_armor_color_is_used_by_both_hud_paths(self):
        hud = self.read('src/game/client/hud.cpp')
        self.assertIn('hud_armor_color("hud_armor_color", "0 160 0"', hud)
        self.assertIn('ParseColor(hud_armor_color.GetString(), armorColor)', hud)
        self.assertIn('gHUD.GetHudColor(HudPart::Armor', self.read('src/game/client/hud/battery.cpp'))
        self.assertIn('gHUD.GetHudColor(HudPart::Armor', self.read('src/game/client/vgui/hud_battery.cpp'))

    def test_overlay_option_only_controls_overlay(self):
        f = self.read('src/game/client/hud/flashlight.cpp')
        self.assertIn('cl_op4_nightvision_overlay.GetBool() && m_hNightVision', f)
        opts = self.read('src/game/client/gameui/options/options_general.cpp')
        for s in ('m_pNightVisionOverlay->ResetData()', 'm_pNightVisionOverlay->ApplyChanges()', 'cl_op4_nightvision_overlay'):
            self.assertIn(s, opts)
        self.assertIn('"NightVisionOverlay"', self.read('gamedir/ui/resource/options/GeneralSubOptions.res'))

    def test_crosshair_default_color_is_green(self):
        cross = self.read('src/game/client/hud/crosshair.cpp')
        self.assertIn('cl_cross_red("cl_cross_red", "0"', cross)
        self.assertIn('cl_cross_green("cl_cross_green", "160"', cross)
        self.assertIn('cl_cross_blue("cl_cross_blue", "0"', cross)
        self.assertIn('cl_cross_enable("cl_cross_enable", "0"', cross)

    def test_speedrun_timer_is_disabled_by_default(self):
        timer = self.read('src/game/client/hud/timer.cpp')
        self.assertIn('hud_run_timer("hud_run_timer", "0"', timer)

    def test_autojump_has_no_side_explanation(self):
        for base in (ROOT.parent / 'merge/overrides/advanced-options', ROOT):
            res = (base / 'gamedir/ui/resource/options/GeneralSubOptions.res').read_text()
            cpp = (base / 'src/game/client/gameui/options/options_general.cpp').read_text()
            header = (base / 'src/game/client/gameui/options/options_general.h').read_text()
            self.assertIn('"fieldName"\t\t"AutoJump"', res)
            self.assertNotIn('AutoJumpLabel', res)
            self.assertNotIn('AutoJump2', res)
            self.assertNotIn('m_pAutoJumpLabel', cpp)
            self.assertNotIn('AutoJumpLabel', cpp)
            self.assertNotIn('m_pAutoJumpLabel', header)

    def test_impulse_has_op4_weapons(self):
        text = self.read('src/game/server/player.cpp')
        text = text[text.index('case 101:', text.index('CheatImpulseCommands')):]
        text = text[:text.index('break;')]
        items = re.findall(r'GiveNamedItem\("([^\"]+)"\)', text)
        self.assertEqual(items[-9:], ['weapon_eagle', 'weapon_sporelauncher', 'weapon_shockrifle', 'weapon_knife', 'weapon_m249', 'weapon_pipewrench', 'weapon_grapple', 'weapon_sniperrifle', 'weapon_displacer'])
