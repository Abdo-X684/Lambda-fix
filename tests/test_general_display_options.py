"""Structural checks, not an engine or visual test."""
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4'

class GeneralDisplayOptionsTest(unittest.TestCase):
    def test_automatic_default_and_existing_user_values(self):
        redraw = (ROOT / 'src/game/client/hud_redraw.cpp').read_text()
        self.assertIn('default_fov("default_fov", "0"', redraw)
        self.assertIn('if (configured > 0)\n\t\treturn configured;', redraw)
        self.assertIn('static int automaticFov = 0;', redraw)
        self.assertIn('if (!automaticFov && ScreenWidth > 0 && ScreenHeight > 0)', redraw)
        self.assertIn('ScreenWidth * 2 >= ScreenHeight * 3 ? 104 : 90', redraw)
        self.assertIn('return automaticFov ? automaticFov : 90;', redraw)
        for file in ('src/game/client/hud_msg.cpp', 'src/game/client/hud/strafeguide.cpp', 'src/game/client/hud/spectator.cpp', 'src/game/client/StudioModelRenderer.cpp'):
            self.assertIn('GetEffectiveDefaultFov()', (ROOT / file).read_text())
        general = (ROOT / 'src/game/client/gameui/options/options_general.cpp').read_text()
        self.assertIn('if (!m_iAutoFovShown || m_pFovValue->GetFloat() != m_iAutoFovShown)', general)

    def test_kill_sound_is_in_multiplayer_more(self):
        general = (ROOT / 'src/game/client/gameui/options/options_general.cpp').read_text()
        more = (ROOT / 'src/game/client/gameui/options/options_more.cpp').read_text()
        general_res = (ROOT / 'gamedir/ui/resource/options/GeneralSubOptions.res').read_text()
        more_res = (ROOT / 'gamedir/ui/resource/options/MoreSubOptions.res').read_text()
        self.assertNotIn('m_pKillSnd', general)
        self.assertNotIn('"KillSnd"', general_res)
        self.assertIn('"cl_killsound"', more)
        self.assertIn('m_pKillSnd->ResetData()', more)
        self.assertIn('m_pKillSnd->ApplyChanges()', more)
        self.assertIn('"KillSnd"', more_res)
        self.assertIn('"night vision green overlay"', general_res)
        self.assertNotIn('"OP4 night vision green overlay"', general_res)

    def test_bhopcap_default_is_auto_and_archived(self):
        hud = (ROOT / 'src/game/client/hud.cpp').read_text()
        self.assertIn('cl_bhopcap("cl_bhopcap", "2", FCVAR_BHL_ARCHIVE', hud)
