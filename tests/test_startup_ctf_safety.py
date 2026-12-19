from pathlib import Path
import json
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "bhl-op4/src/game/server"


def function(source, start, end):
    return source.split(start, 1)[1].split(end, 1)[0]


class StartupAndCTFSafetyTests(unittest.TestCase):
    def test_world_rebinds_singleton_and_guards_startup_allocations(self):
        world = (SERVER / "world.cpp").read_text()
        spawn = function(world, "void CWorld ::Spawn(void)", "void CWorld ::Precache")
        self.assertLess(spawn.index("World = this;"), spawn.index("Precache();"))

        precache = function(world, "void CWorld ::Precache(void)", "void CWorld ::KeyValue")
        self.assertLess(precache.index("g_pGameRules = InstallGameRules(this);"),
                        precache.index("if (!g_pGameRules)"))
        self.assertLess(precache.index("if (!g_pGameRules)"), precache.index("W_Precache();"))
        self.assertLess(precache.index("if (!pSoundEnt)"), precache.index("pSoundEnt->Spawn();"))
        self.assertIn("aborting world precache", precache)

        player = (SERVER / "player.cpp").read_text()
        player_spawn = function(player, "void CBasePlayer::Spawn(void)", "void CBasePlayer ::Precache(void)")
        self.assertLess(player_spawn.index("if (!g_pGameRules)"),
                        player_spawn.index("g_pGameRules->IsCTF()"))

    def test_map_supplied_ctf_icon_names_are_bounded(self):
        detect = (SERVER / "op4/dlls/ctf/CTFDetect.cpp").read_text()
        self.assertIn("UTIL_strncpy(g_szScoreIconNameBM, pkvd->szValue, 40);", detect)
        self.assertIn("UTIL_strncpy(g_szScoreIconNameOF, pkvd->szValue, 40);", detect)
        self.assertNotIn("strcpy(g_szScoreIconName", detect)

    def test_returning_a_ctf_flag_validates_and_clears_owner(self):
        flag = (SERVER / "op4/dlls/ctf/CTFGoalFlag.cpp").read_text()
        body = function(flag, "void CTFGoalFlag::ReturnFlag()", "void CTFGoalFlag::FlagCarryThink()")
        self.assertIn("pev->owner && !FNullEnt(pev->owner)", body)
        self.assertIn("owner && owner->IsPlayer()", body)
        self.assertIn("pev->owner = nullptr;", body)
        self.assertLess(body.index("pev->owner = nullptr;"), body.index("SetThink(&CTFGoalFlag::ReturnFlagThink)"))

    def test_async_server_callbacks_validate_inputs_and_client_indices(self):
        server = (SERVER / "CBugfixedServer.cpp").read_text()
        self.assertIn("static bool IsValidClientIndex(int index)", server)
        self.assertIn("index <= MAX_PLAYERS && index <= gpGlobals->maxClients", server)
        self.assertIn("if (!pEnt || !cvarName || !value || !gpGlobals)", server)
        self.assertIn("g_pGameRules && g_pGameRules->IsMultiplayer()", server)
        self.assertIn("if (!pEntity || !gpGlobals)", server)

        client = (SERVER / "client.cpp").read_text()
        callback = function(client, "void CvarValue2(", "\n}")
        self.assertIn("if (!pEnt || !cvarName || !value)", callback)

    def test_crash_reports_use_a_user_writable_temp_location(self):
        source = (ROOT / "bhl-op4/src/game/client/engine_patches_windows.cpp").read_text()
        self.assertIn("GetTempPathA((DWORD)sizeof(tempPath), tempPath)", source)
        self.assertIn('"%sLambda-fix-%s"', source)
        self.assertIn('"crash-%Y-%m-%d-%H-%M-%S"', source)  # fallback if temp path is unavailable

    def test_generator_preserves_startup_and_ctf_safety_edits(self):
        generator = (ROOT / "merge/bhl_base.py").read_text()
        for rule in (
            "world-singleton-rebound-on-spawn",
            "world-rules-install-failure-guard",
            "world-sound-entity-checked-before-spawn",
            "player-spawn-requires-installed-rules",
            "ctf-score-icon-name-bounds-bm",
            "ctf-score-icon-name-bounds-of",
            "ctf-return-flag-owner-lifecycle-guard",
            "serverapi-client-index-bounds",
        ):
            with self.subTest(rule=rule):
                self.assertIn(rule, generator)

        provenance = json.loads((ROOT / "bhl-op4/PROVENANCE.json").read_text())["files"]
        for rel, rule in (
            ("src/game/server/world.cpp", "world-singleton-rebound-on-spawn"),
            ("src/game/server/op4/dlls/ctf/CTFDetect.cpp", "ctf-score-icon-name-bounds-bm"),
            ("src/game/server/op4/dlls/ctf/CTFGoalFlag.cpp", "ctf-return-flag-owner-lifecycle-guard"),
            ("src/game/server/CBugfixedServer.cpp", "serverapi-client-index-bounds"),
        ):
            entries = provenance[rel].get("merge_rules", [])
            self.assertTrue(any(
                entry == rule or (isinstance(entry, dict) and entry.get("rule") == rule)
                for entry in entries
            ), rel)


if __name__ == "__main__":
    unittest.main()
