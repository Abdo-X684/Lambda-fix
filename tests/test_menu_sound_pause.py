import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1] / "bhl-op4"


class MenuSoundPauseTest(unittest.TestCase):
    def test_setpause_is_observed_without_muting_engine_audio(self):
        source = (ROOT / "src/game/client/svc_messages.cpp").read_text()
        header = (ROOT / "src/game/client/svc_messages.h").read_text()
        self.assertIn("m_Handlers.funcs.pfnSvcSetPause = CallMember<&CSvcMessages::SvcSetPause>;", source)
        self.assertIn("void SvcSetPause();", header)
        body = source.split("void CSvcMessages::SvcSetPause()", 1)[1].split(
            "void CSvcMessages::SvcUpdateUserInfo()", 1)[0]
        self.assertIn("const int paused = READ_BYTE();", body)
        self.assertIn("g_bServerPaused = paused != 0;", body)
        self.assertIn("GetMsgBuf().GetReadPos() += 1;", body)
        self.assertNotIn("GetEngineSvcHandlers().pfnSvcSetPause", body)

    def test_single_player_paused_audio_is_silenced_but_menu_item_channel_stays(self):
        source = (ROOT / "src/game/client/svc_messages.cpp").read_text()
        header = (ROOT / "src/game/client/svc_messages.h").read_text()
        hud = (ROOT / "src/game/client/hud.cpp").read_text()
        self.assertIn("void SV_UpdateSinglePlayerPauseAudio();", header)
        self.assertIn("SV_UpdateSinglePlayerPauseAudio();", hud)
        body = source.split("void SV_UpdateSinglePlayerPauseAudio()", 1)[1]
        self.assertIn("g_bServerPaused && gEngfuncs.GetMaxClients() <= 1", body)
        self.assertIn("EV_StopAllSounds(ent, channel);", body)
        self.assertIn("channel == CHAN_ITEM", body)
        self.assertIn('pfnGetCvarPointer("ambient_level")', body)
        self.assertIn("s_pPausedAmbientLevel->value = s_flPausedAmbientLevel;", source)
        self.assertIn("SV_ResetPausedAudio();", body)
        self.assertIn('pfnClientCmd("cd pause\\n")', body)
        self.assertIn('pfnClientCmd("cd resume\\n")', body)
        self.assertIn("s_bPausedMusicPaused", source)

    def test_single_player_pause_disables_predicted_weapon_sounds(self):
        weapons = (ROOT / "src/game/client/hl/hl_weapons.cpp").read_text()
        self.assertIn("extern bool g_bServerPaused;", weapons)
        post = weapons.split("void CL_DLLEXPORT HUD_PostRunCmd", 1)[1]
        self.assertIn("if (g_bServerPaused && gEngfuncs.GetMaxClients() <= 1)", post)
        self.assertIn("runfuncs = 0;", post)
        self.assertIn("g_runfuncs = runfuncs;", post)

    def test_timer_still_pauses_for_escape_without_engine_cl_paused(self):
        timer = (ROOT / "src/game/client/hud/timer.cpp").read_text()
        self.assertIn("extern bool g_bServerPaused;", timer)
        self.assertIn(
            "cl_run_pause_on_escape.GetBool() && (g_bGamePaused || g_bServerPaused)",
            timer)


if __name__ == "__main__":
    unittest.main()
