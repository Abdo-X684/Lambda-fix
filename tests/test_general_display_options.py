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
        self.assertIn('FCVAR_BHL_ARCHIVE | FCVAR_USERINFO', hud[hud.index('ConVar cl_bhopcap'):hud.index('ConVar cl_bhopcap') + 160])

    def test_bhopcap_option_in_general_controls_client_and_singleplayer(self):
        repo = ROOT.parent
        general = (ROOT / 'src/game/client/gameui/options/options_general.cpp').read_text()
        header = (ROOT / 'src/game/client/gameui/options/options_general.h').read_text()
        res = (ROOT / 'gamedir/ui/resource/options/GeneralSubOptions.res').read_text()
        self.assertIn('new CCVarComboBox(this, "BhopCapBox", "cl_bhopcap")', general)
        self.assertIn('AddItem("#BHL_AdvOptions_General_BhopCapAuto", "2")', general)
        self.assertIn('AddItem("#BHL_AdvOptions_General_BhopCapOn", "1")', general)
        self.assertIn('AddItem("#BHL_AdvOptions_General_BhopCapOff", "0")', general)
        self.assertIn('m_pBhopCapBox->ResetData();', general)
        self.assertIn('m_pBhopCapBox->ApplyChanges();', general)
        self.assertIn('CCVarComboBox *m_pBhopCapBox', header)
        self.assertIn('"fieldName"\t\t"BhopCapBox"', res)
        self.assertIn('"ControlName"\t\t"CCVarComboBox"', res)
        self.assertIn('"ypos"\t\t"240"', res)
        auto_jump = res[res.index('"fieldName"\t\t"AutoJump"'):]
        auto_jump = auto_jump[:auto_jump.index('}')]
        self.assertIn('"ypos"\t\t"144"', auto_jump)

        backup = (ROOT / 'src/game/client/settings_backup.cpp').read_text()
        self.assertIn('"cl_bhopcap",', backup)
        fallback = (ROOT / 'src/game/client/client_vgui.cpp').read_text()
        self.assertIn('{"BHL_AdvOptions_General_BhopCap", L"Bhop cap"}', fallback)
        english = (ROOT / 'gamedir/ui/resource/language/lambda-fix_english.utf8.txt').read_text()
        russian = (ROOT / 'gamedir/ui/resource/language/lambda-fix_russian.utf8.txt').read_text()
        for token in ('BhopCap', 'BhopCapAuto', 'BhopCapOn', 'BhopCapOff'):
            self.assertIn('BHL_AdvOptions_General_' + token, english)
            self.assertIn('BHL_AdvOptions_General_' + token, russian)

        pm_shared = (ROOT / 'src/pm_shared/pm_shared.cpp').read_text()
        state = pm_shared[pm_shared.index('void PM_SetBHopCapState'):]
        state = state[:state.index('void PM_ResetBHopDetection')]
        self.assertIn('if (state == EBHopCap::Enabled)', state)
        self.assertIn('s_bBHopCap = true;', state)
        self.assertIn('else if (state == EBHopCap::Disabled)', state)
        self.assertIn('s_bBHopCap = false;', state)
        self.assertIn('PM_Info_ValueForKey(pmove->physinfo, "bj")', pm_shared)
        self.assertIn('s_bBHopCap = atoi(bhop) == 0;', pm_shared)

        prepare = (repo / 'tools/prepare_op4_msvc_server.py').read_text()
        self.assertIn('void CBasePlayer::SetBhopCapFromUserinfo', prepare)
        self.assertIn('pfnInfoKeyValue(infobuffer, \\"cl_bhopcap\\")', prepare)
        self.assertNotIn('g_pGameRules->IsMultiplayer()', prepare)
        self.assertIn('pfnSetPhysicsKeyValue(edict(), \\"bj\\"', prepare)

    def test_bhopcap_server_mirrors_singleplayer_preference(self):
        import tempfile
        import subprocess
        repo = ROOT.parent
        with tempfile.TemporaryDirectory(dir=repo) as tmp:
            out = repo / Path(tmp).name / 'op4'
            result = subprocess.run(
                ['python3', 'tools/prepare_op4_msvc_server.py', '--out', str(out)],
                cwd=repo, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            player = (out / 'dlls/player.cpp').read_text()
            self.assertIn('void CBasePlayer::SetBhopCapFromUserinfo(char* infobuffer)', player)
            self.assertIn('pfnInfoKeyValue(infobuffer, "cl_bhopcap")', player)
            self.assertIn('if (mode == 0)', player)
            self.assertIn('allowBunnyHopping = true;', player)
            self.assertIn('else if (mode == 1)', player)
            self.assertIn('allowBunnyHopping = false;', player)
            start = player.index('void CBasePlayer::SetBhopCapFromUserinfo(')
            end = player.index('void CBasePlayer::', start + 10)
            self.assertNotIn('g_pGameRules->IsMultiplayer()', player[start:end])
            self.assertGreaterEqual(player.count('SetBhopCapFromUserinfo(g_engfuncs.pfnGetInfoKeyBuffer(edict()));'), 2)
            client = (out / 'dlls/client.cpp').read_text()
            self.assertIn('player->SetBhopCapFromUserinfo(infobuffer);', client)
