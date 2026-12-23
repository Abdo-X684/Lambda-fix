from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MultiplayerStabilityReviewTests(unittest.TestCase):
    def test_server_client_callbacks_validate_engine_entities_before_dereference(self):
        source = (ROOT / "bhl-op4/src/game/server/client.cpp").read_text()
        cases = {
            "ClientConnect": "if (!pEntity || !g_pGameRules)",
            "ClientDisconnect": "if (!pEntity)",
            "Host_Say": "if (!pEntity || !pEntity->pvPrivateData)",
            "ClientCommand": "if (!pEntity || !pEntity->pvPrivateData)",
            "PlayerPreThink": "if (!pEntity || !pEntity->pvPrivateData)",
            "PlayerPostThink": "if (!pEntity || !pEntity->pvPrivateData)",
            "SetupVisibility": "if (!pClient)",
            "UpdateClientData": "if (!ent || !cd)",
        }
        for function, guard in cases.items():
            with self.subTest(function=function):
                body = source.split(f"{function}(", 1)[1]
                opening = body.index("{")
                self.assertIn(guard, body[opening:opening + 180])
        setup = source.split("void SetupVisibility(", 1)[1].split("void", 1)[0]
        self.assertIn("if (!pPlayer)", setup)
        update = source.split("void UpdateClientData(", 1)[1]
        self.assertIn("pl->m_hObserverTarget->edict()", update)

    def test_multiplayer_timer_messages_validate_payload_length(self):
        timer = (ROOT / "bhl-op4/src/game/client/hud/timer.cpp").read_text()
        run_timer = timer.split("int CHudTimer::MsgFunc_RunTimer(", 1)[1].split(
            "int CHudTimer::MsgFunc_Timer(", 1)[0]
        match_timer = timer.split("int CHudTimer::MsgFunc_Timer(", 1)[1].split(
            "void CHudTimer::DoResync(", 1)[0]
        self.assertIn("if (iSize != 5)", run_timer)
        self.assertIn("if (iSize < 8)", match_timer)
        self.assertIn("READ_LONG()", match_timer)

    def test_remote_rule_packet_reassembly_is_bounded(self):
        timer = (ROOT / "bhl-op4/src/game/client/hud/timer.cpp").read_text()
        body = timer.split("void CHudTimer::SyncTimerRemote(", 1)[1].split(
            "void CHudTimer::Think(", 1)[0]
        self.assertIn("pos + (len - 9) > (int)sizeof(m_szPacketBuffer)", body)
        self.assertIn("len > (int)sizeof(m_szPacketBuffer)", body)
        self.assertLess(body.index("pos + (len - 9) >"), body.index("memcpy(m_szPacketBuffer + pos"))
        self.assertLess(body.index("len > (int)sizeof(m_szPacketBuffer)"),
                        body.index("memcpy(m_szPacketBuffer, buffer, len)"))

    def test_rule_response_parser_is_bounded_and_matches_on_both_platforms(self):
        implementations = []
        for platform in ("linux", "windows"):
            source = (ROOT / f"bhl-op4/src/game/client/net_{platform}.cpp").read_text()
            body = source.split("char *NetGetRuleValueFromBuffer(", 1)[1].split("\n}", 1)[0]
            self.assertIn("!buffer || !cvar || len < 6", body)
            self.assertIn("memchr(cursor, '\\0', end - cursor)", body)
            self.assertIn("memchr(value, '\\0', end - value)", body)
            self.assertIn("memcmp(cursor, cvar, keyLength) == 0", body)
            self.assertNotIn("(char *)buffer + len - strlen(cvar)", body)
            implementations.append(body)
        self.assertEqual(implementations[0], implementations[1])
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn('"op4-bounded-rule-response-parser"', generator)
        self.assertIn("apply_bounded_rule_response_parser(out, prov)", generator)

    def test_ctf_team_menu_selection_and_spawn_recovery_paths_are_connected(self):
        team_ui = (ROOT / "bhl-op4/src/game/client/vgui/team_menu.cpp").read_text()
        team_server = (ROOT / "bhl-op4/src/game/server/op4/op4_ctf_player.cpp").read_text()
        player = (ROOT / "bhl-op4/src/game/server/player.cpp").read_text()
        self.assertIn('pfnServerCmd("jointeam 3")', team_ui)
        team_input = team_server.split("bool CBasePlayer::Menu_Team_Input(", 1)[1].split(
            "bool CBasePlayer::Menu_Char_Input(", 1)[0]
        self.assertIn("inp == 3 || inp == 5", team_input)
        self.assertIn("static CBaseEntity *FindCTFSpawnPoint", player)
        helper = player.split("static CBaseEntity *FindCTFSpawnPoint", 1)[1].split(
            "edict_t* EntSelectSpawnPoint(", 1)[0]
        self.assertIn("RANDOM_LONG(0, count - 1)", helper)
        self.assertIn("if (!pPlayer || !classname)", helper)
        spawn = player.split("edict_t* EntSelectSpawnPoint(", 1)[1].split("void CBasePlayer::Spawn(", 1)[0]
        self.assertIn('"ctfs1"', spawn)
        self.assertIn('"ctfs2"', spawn)
        self.assertIn('"ctfs0"', spawn)
        self.assertIn("pPlayer->m_iTeamNum == CTFTeam::None", spawn)
        char_input = team_server.split("bool CBasePlayer::Menu_Char_Input(", 1)[1]
        for state in ("pev->effects &= ~EF_NODRAW", "pev->flags &= ~FL_SPECTATOR",
                      "m_afPhysicsFlags &= ~PFLAG_OBSERVER;",
                      "pev->solid = SOLID_SLIDEBOX", "pev->movetype = MOVETYPE_WALK"):
            self.assertIn(state, char_input)
        self.assertNotIn("m_afPhysicsFlags &= PFLAG_OBSERVER;", char_input)
        fixups = (ROOT / "merge/op4_fixups.py").read_text()
        generated_char_input = fixups.split("bool CBasePlayer::Menu_Char_Input", 1)[1]
        self.assertIn("m_afPhysicsFlags &= ~PFLAG_OBSERVER;", generated_char_input)
        self.assertNotIn("m_afPhysicsFlags &= PFLAG_OBSERVER;", generated_char_input)

    def test_ctf_set_menu_team_forces_class_panel_to_open(self):
        for path in (
            ROOT / "bhl-op4/src/game/client/vgui/client_viewport.cpp",
            ROOT / "merge/overrides/advanced-options/src/game/client/vgui/client_viewport.cpp",
        ):
            source = path.read_text()
            handler = source.split("void CClientViewport::MsgFunc_SetMenuTeam", 1)[1].split(
                "void CClientViewport::MsgFunc_TeamNames", 1)[0]
            self.assertIn("m_pMOTD->ShowPanel(false)", handler)
            self.assertIn("m_pTeamMenu->ShowPanel(false)", handler)
            self.assertIn("m_pClassMenu->Activate(m_iMenuTeam)", handler)
            self.assertNotIn("ShowVGUIMenu(MENU_CLASS)", handler)

    def test_talkmonster_attention_tracks_nearest_live_client_not_slot_one(self):
        source = (ROOT / "bhl-op4/src/game/server/talkmonster.cpp").read_text()
        helper = source.split("static CBaseEntity *FindNearestTalkClient", 1)[1].split(
            "TYPEDESCRIPTION CTalkMonster::m_SaveData", 1)[0]
        self.assertIn("i <= gpGlobals->maxClients", helper)
        self.assertIn("UTIL_PlayerByIndex(i)", helper)
        self.assertIn("!player->IsAlive() || (player->pev->flags & FL_SPECTATOR)", helper)
        self.assertIn("Length2D()", helper)
        self.assertEqual(source.count("FindNearestTalkClient(pev->origin)"), 3)
        run_task = source.split("void CTalkMonster ::RunTask(", 1)[1]
        self.assertIn("case TASK_TLK_CLIENT_STARE:\n\tcase TASK_TLK_LOOK_AT_CLIENT:\n\t{", run_task)
        self.assertIn("\t\tbreak;\n\t}\n\n\tcase TASK_FACE_PLAYER:", run_task)
        self.assertNotIn("pfnPEntityOfEntIndex(1)", source)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn('"op4-talkmonster-multiplayer-target"', generator)
        self.assertIn('"op4-talkmonster-switch-scope"', generator)

    def test_op4_ally_talk_monsters_use_safe_multiplayer_targets(self):
        source = (ROOT / "bhl-op4/src/game/server/op4/dlls/COFAllyMonster.cpp").read_text()
        helper = source.split("static CBaseEntity *FindNearestAllyTalkClient", 1)[1].split(
            "TYPEDESCRIPTION COFAllyMonster::m_SaveData", 1)[0]
        self.assertIn("i <= gpGlobals->maxClients", helper)
        self.assertIn("UTIL_PlayerByIndex(i)", helper)
        self.assertIn("!player->IsAlive() || (player->pev->flags & FL_SPECTATOR)", helper)
        self.assertEqual(source.count("FindNearestAllyTalkClient(pev->origin)"), 3)
        self.assertIn("if (!pPlayer)", source.split("void COFAllyMonster::RunTask(", 1)[1].split(
            "void COFAllyMonster::", 1)[0])
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn('"op4-allymonster-multiplayer-target"', generator)

    def test_coop_triggers_use_activator_and_shared_player_freeze(self):
        source = (ROOT / "bhl-op4/src/game/server/triggers.cpp").read_text()
        changelevel = source.split("void CChangeLevel ::ChangeLevelNow(", 1)[1].split(
            "void CChangeLevel ::TouchChangeLevel", 1)[0]
        self.assertIn("pActivator && pActivator->IsPlayer()", changelevel)
        self.assertIn("? pActivator", changelevel)
        self.assertIn(": UTIL_PlayerByIndex(1)", changelevel)
        self.assertIn("if (!pPlayer || !InTransitionVolume", changelevel)
        freeze = source.split("void CTriggerPlayerFreeze::Use(", 1)[1].split(
            "class CTriggerKillNoGib", 1)[0]
        self.assertIn("for (int i = 1; i <= gpGlobals->maxClients; ++i)", freeze)
        self.assertIn("UTIL_PlayerByIndex(i)", freeze)
        self.assertIn("pPlayer->EnableControl(m_bUnFrozen)", freeze)
        self.assertIn('"op4-triggers-multiplayer"', (ROOT / "merge/bhl_base.py").read_text())

    def test_campaign_timer_broadcasts_and_disconnect_reset_is_last_client_only(self):
        client = (ROOT / "bhl-op4/src/game/server/client.cpp").read_text()
        start_frame = client.split("void StartFrame(void)", 1)[1].split(
            "if (g_pGameRules)", 1)[0]
        self.assertIn("RunTimer_Send(recipient)", start_frame)
        self.assertNotIn("RunTimer_Send(runner)", start_frame)
        self.assertIn("UTIL_PlayerByIndex(i)", start_frame)
        disconnect = client.split("void ClientDisconnect(edict_t *pEntity)", 1)[1].split(
            "// Checks player model", 1)[0]
        self.assertIn("RunTimer_ResetIfLastClientLeaves(pEntity);", disconnect)
        helper = client.split("static void RunTimer_ResetIfLastClientLeaves", 1)[1].split(
            "extern int g_teamplay", 1)[0]
        self.assertLess(helper.index("player->edict() != leaving"), helper.index("g_runTimerSeconds = 0.0;"))
        self.assertIn("g_runTimerAutoStartUsed = false;", helper)
        self.assertIn('"op4-run-timer-multiplayer-broadcast"', (ROOT / "merge/bhl_base.py").read_text())

    def test_server_recovery_guards_are_present(self):
        source = (ROOT / "bhl-op4/src/game/server/client.cpp").read_text()
        activate = source.split("void ServerActivate(", 1)[1].split("void PlayerPreThink(", 1)[0]
        self.assertIn("g_serveractive != 0", activate)
        self.assertIn("Forcing deactivation", activate)


if __name__ == "__main__":
    unittest.main()
