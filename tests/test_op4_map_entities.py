from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "bhl-op4/src/game/server"


class Op4MapEntityCoverageTests(unittest.TestCase):
    """Source-level registration guards; these do not prove in-game behavior."""

    def test_restored_op4_entities_are_registered(self):
        expected = {
            "env_spritetrain": "plats.cpp",
            "trigger_playerfreeze": "triggers.cpp",
            "trigger_kill_nogib": "triggers.cpp",
            "trigger_geneworm_hit": "triggers.cpp",
            "trigger_ctfgeneric": "triggers.cpp",
            "info_player_coop": "subs.cpp",
            "item_vest": "items.cpp",
        }
        for classname, filename in expected.items():
            with self.subTest(classname=classname):
                text = (SERVER / filename).read_text()
                self.assertRegex(
                    text,
                    rf"LINK_ENTITY_TO_CLASS\(\s*{re.escape(classname)}\s*,",
                )

    def test_no_gib_trigger_keeps_touch_solid(self):
        text = (SERVER / "triggers.cpp").read_text()
        start = text.index("void CTriggerKillNoGib::Spawn")
        end = text.index("void CTriggerKillNoGib::KillTouch", start)
        spawn = text[start:end]
        self.assertIn("InitTrigger();", spawn)
        self.assertIn("SetTouch(&CTriggerKillNoGib::KillTouch);", spawn)
        self.assertNotIn("pev->solid = SOLID_NOT", spawn)

    def test_ctf_generic_none_team_never_indexes_before_array(self):
        text = (SERVER / "triggers.cpp").read_text()
        start = text.index("if (0 != team_score)", text.index("void CTriggerCTFGeneric::Touch"))
        end = text.index("m_flTriggerDelayTime =", start)
        score_logic = text[start:end]
        self.assertIn("team_no == CTFTeam::None", score_logic)
        self.assertIn("teamscores[0] += team_score", score_logic)
        self.assertIn("teamscores[1] += team_score", score_logic)
        self.assertIn("team_no == CTFTeam::OpposingForce", score_logic)

    def test_coop_spawn_selection_has_registered_class(self):
        subs = (SERVER / "subs.cpp").read_text()
        player = (SERVER / "player.cpp").read_text()
        self.assertIn("LINK_ENTITY_TO_CLASS(info_player_coop, CPointEntity);", subs)
        self.assertIn('"info_player_coop"', player)

    def test_generator_applies_the_named_source_patch(self):
        builder = (ROOT / "merge/bhl_base.py").read_text()
        patch = (ROOT / "merge/patches/bhl-op4-map-entities.patch").read_text()
        self.assertIn("apply_bhl_source_fixes(out, prov)", builder)
        self.assertIn("bhl-op4-map-entities.patch", builder)
        for classname in (
            "trigger_playerfreeze", "trigger_geneworm_hit",
            "trigger_ctfgeneric", "env_spritetrain", "info_player_coop",
            "item_vest",
        ):
            with self.subTest(classname=classname):
                self.assertIn(classname, patch)

    def test_msvc_gameover_extern_matches_bhl_global_type(self):
        for source in (
            SERVER / "op4/dlls/coopplay_gamerules.cpp",
            SERVER / "op4/dlls/ctf/ctfplay_gamerules.cpp",
        ):
            with self.subTest(source=source.name):
                text = source.read_text()
                self.assertIn("extern DLL_GLOBAL BOOL g_fGameOver;", text)
                self.assertNotIn("extern DLL_GLOBAL bool g_fGameOver;", text)

    def test_scripted_player_monster_is_built(self):
        cmake = (SERVER / "CMakeLists.txt").read_text()
        monster = (SERVER / "playermonster.cpp").read_text()
        self.assertIn("playermonster.cpp", cmake)
        self.assertIn("LINK_ENTITY_TO_CLASS(monster_player, CPlayerMonster)", monster)

    def test_server_cmake_exposes_op4_compatibility_headers(self):
        cmake = (ROOT / "bhl-op4/src/game/server/CMakeLists.txt").read_text()
        for include_dir in (
            "op4", "op4/dlls", "op4/dlls/weapons",
            "op4/dlls/ctf", "op4/dlls/rope",
        ):
            with self.subTest(include_dir=include_dir):
                self.assertIn(f"${{CMAKE_CURRENT_SOURCE_DIR}}/{include_dir}", cmake)

    def test_op4_ctf_user_messages_have_bhl_handlers(self):
        ctf = (ROOT / "bhl-op4/src/game/client/hud/ag/ag_ctf.cpp").read_text()
        header = (ROOT / "bhl-op4/src/game/client/hud/ag/ag_ctf.h").read_text()
        for message in ("FlagIcon", "FlagTimer", "PlyrBrowse", "CTFScore"):
            with self.subTest(message=message):
                self.assertIn(f'HookMessage<&AgHudCTF::MsgFunc_{message}>("{message}")', ctf)
                self.assertIn(f"MsgFunc_{message}", header)
        self.assertIn('HookMessage<&AgHudCTF::MsgFunc_PlyrBrowse>("PlayerBrowse")', ctf)
        self.assertIn("status == 255 ? Off : status", ctf)
        self.assertIn("SetScoreOverride(flag.score, 0)", ctf)
        self.assertIn("SetCTFScore(score)", ctf)


if __name__ == "__main__":
    unittest.main()
