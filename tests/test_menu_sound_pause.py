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

    def test_timer_still_pauses_for_escape_without_engine_cl_paused(self):
        timer = (ROOT / "src/game/client/hud/timer.cpp").read_text()
        self.assertIn("extern bool g_bServerPaused;", timer)
        self.assertIn(
            "cl_run_pause_on_escape.GetBool() && (g_bGamePaused || g_bServerPaused)",
            timer)


if __name__ == "__main__":
    unittest.main()
