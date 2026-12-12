"""Regression coverage for the user-reported Windows package issues."""
from pathlib import Path
import unittest

from tools.package_op4_current_windows import VERSION_PATTERN

ROOT = Path(__file__).resolve().parents[1]


class UserReportedFixesTests(unittest.TestCase):
    def test_impulse_penguin_is_conditionally_multiplayer_only(self):
        prepare = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        self.assertIn('if (g_pGameRules->IsMultiplayer())\\n', prepare)
        self.assertIn('GiveNamedItem("weapon_penguin");', prepare)
        self.assertIn("must give the penguin only in multiplayer", prepare)

    def test_pipewrench_timing_matches_op4_updated(self):
        source = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CPipewrench.cpp").read_text()
        self.assertEqual(source.count("GetNextAttackDelay(0.75)"), 2)
        self.assertEqual(source.count("GetNextAttackDelay(0.5)"), 2)
        self.assertEqual(source.count("GetNextAttackDelay(1.0)"), 4)
        self.assertEqual(source.count("m_flNextPrimaryAttack = m_flNextSecondaryAttack = GetNextAttackDelay"), 1)
        self.assertIn("switch (((m_iSwing++) % 2) + 1)", source)
        self.assertNotIn("swingIndex", source)
        self.assertNotIn("GetNextAttackDelay(0.35)", source)
        retry = source.split("void CPipewrench::SwingAgain()", 1)[1].split(
            "bool CPipewrench::Swing(", 1)[0]
        self.assertIn("Swing(false);", retry)
        hit = source.split("// A delayed retry (bFirst == false)", 1)[1].split(
            "m_flTimeWeaponIdle = UTIL_WeaponTimeBase() + 1.0;", 1)[0]
        self.assertIn("if (bFirst)", hit)
        guarded = hit.split("if (bFirst)", 1)[1].split("}", 1)[0]
        self.assertEqual(guarded.count("GetNextAttackDelay(0.5)"), 2)
        self.assertEqual(hit.count("GetNextAttackDelay(0.5)"), 2)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("op4-pipewrench-remove-non-native-idle-delay", generator)
        self.assertIn("op4-pipewrench-retry-keeps-first-swing-cooldown", generator)
        self.assertNotIn("pipewrench-shorter-miss-delay", generator)
        self.assertNotIn("pipewrench-shorter-hit-delay", generator)
        prepare = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        self.assertIn("differs from OP4 Updated timing", prepare)

    def test_shock_rifle_empty_ammo_path_preserves_op4_updated_behavior(self):
        source = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CShockRifle.cpp").read_text()

        def method_body(signature, next_signature):
            body = source.split(signature, 1)[1].split(next_signature, 1)[0]
            return body

        attack = method_body("void CShockRifle::PrimaryAttack()", "void CShockRifle::SecondaryAttack()")
        dry_fire = attack.split("\tReload();", 1)[1].split("\tm_pPlayer->m_iWeaponVolume", 1)[0]
        self.assertIn("if (m_pPlayer->m_rgAmmo[m_iPrimaryAmmoType] <= 0)", dry_fire)
        self.assertIn("return;", dry_fire)
        self.assertNotIn("PLAYBACK_EVENT", dry_fire)
        self.assertNotIn("GetNextAttackDelay", dry_fire)
        self.assertIn("--m_pPlayer->m_rgAmmo[m_iPrimaryAmmoType];", attack)
        self.assertIn("m_flRechargeTime = gpGlobals->time + 1.0;", attack)

        recharge = method_body("void CShockRifle::RechargeAmmo(bool bLoud)", "void CShockRifle::GetWeaponData")
        self.assertIn("m_flRechargeTime <= gpGlobals->time", recharge)
        self.assertNotIn("m_flRechargeTime < gpGlobals->time", recharge)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("op4-shock-rifle-recharge-on-deadline", generator)
        self.assertIn('recharge_on_deadline = "m_flRechargeTime <= gpGlobals->time"', generator)
        self.assertIn("m_flRechargeTime += 0.25;", recharge)
        self.assertIn("m_flRechargeTime += 0.5;", recharge)
        self.assertIn("EMIT_SOUND(m_pPlayer->edict(), CHAN_WEAPON, \"weapons/shock_recharge.wav\"", recharge)
        self.assertIn("data.m_fAimedDamage = m_flRechargeTime;", source)
        self.assertIn("data.m_fReloadTime = m_flSoundDelay;", source)
        self.assertIn("m_flRechargeTime = data.m_fAimedDamage;", source)
        self.assertIn("m_flSoundDelay = data.m_fReloadTime;", source)

        current_package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        prediction_package = (ROOT / "tools/package_op4_weapon_prediction.py").read_text()
        self.assertIn("Shock Rifle keeps OP4 Updated's native empty-ammo and recharge behavior", current_package)
        self.assertIn("OP4 Updated's native Shock Rifle empty-ammo/recharge behavior", prediction_package)
        for generator in (current_package, prediction_package):
            self.assertIn("shock_rifle_native_empty_ammo_behavior_preserved", generator)
            self.assertIn("shock_rifle_reported_glitch_verified_fixed", generator)
            self.assertIn("not runtime-confirmed fixed", generator)

    def test_server_browser_cleanup_runs_outside_dll_detach(self):
        source = (ROOT / "bhl-op4/src/game/client/engine_patches_windows.cpp").read_text()
        self.assertIn("StopServerBrowserThreads();", source)
        self.assertIn("TerminateThread(hThread, 0);", source)
        shutdown = source.split("void CEnginePatchesWindows::PlatformPatchesShutdown()", 1)[1].split("void CEnginePatchesWindows::PlatformLatePatching()", 1)[0]
        dllmain = source[source.rfind("\nBOOL WINAPI DllMain("):]
        self.assertIn("StopServerBrowserThreads();", shutdown)
        self.assertNotIn("StopServerBrowserThreads", dllmain)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("safe-serverbrowser-detach", generator)

    def test_multiplayer_disconnect_cleanup_is_null_and_bounds_safe(self):
        source = (ROOT / "bhl-op4/src/game/server/client.cpp").read_text()
        block = source.split("void ClientDisconnect(edict_t *pEntity)", 1)[1].split(
            "// Checks player model", 1)[0]
        self.assertIn("if (pl)", block)
        self.assertIn("if (clientIndex >= 0 && clientIndex < MAX_PLAYERS)", block)
        self.assertNotIn("pl->entindex() - 1][0]", block)

    def test_crash_report_and_dialog_use_lambda_fix_branding(self):
        source = (ROOT / "bhl-op4/src/game/client/engine_patches_windows.cpp").read_text()
        self.assertIn('fprintf(file, "Lambda-fix Crash Log\\n");', source)
        self.assertIn('buf, "Lambda-fix Crash Handler",', source)
        self.assertNotIn('fprintf(file, "BugfixedHL Crash Log\\n");', source)
        self.assertIn("InterlockedCompareExchange(&m_bHandlingCrash, 1, 0)", source)
        self.assertIn("wine_get_version", source)
        self.assertIn("Stack walking skipped under Wine", source)
        self.assertIn("crash-handler-reentrancy-guard", (ROOT / "merge/bhl_base.py").read_text())
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("lambda-fix-crash-report-branding", generator)
        self.assertIn("lambda-fix-crash-dialog-branding", generator)

    def test_main_hud_default_is_green(self):
        source = (ROOT / "bhl-op4/src/game/client/hud.cpp").read_text()
        self.assertIn('ConVar hud_color("hud_color", "0 255 0"', source)

    def test_about_identifies_lambda_fix_and_links_project_and_issues(self):
        urls = (ROOT / "bhl-op4/src/common/bhl_urls.h").read_text()
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        code = (ROOT / "bhl-op4/src/game/client/gameui/options/options_about.cpp").read_text()
        english = (ROOT / "bhl-op4/gamedir/ui/resource/language/bugfixedhl_english.utf8.txt").read_text()
        self.assertIn('https://github.com/Abdo-X684/Lambda-fix"', urls)
        self.assertIn('https://github.com/Abdo-X684/Lambda-fix/issues', urls)
        self.assertIn('BHL_AdvOptions_About_Homepage', resource)
        self.assertIn('BHL_AdvOptions_About_Issues', resource)
        self.assertNotIn('BHL_AUTHOR_URL', code)
        self.assertIn('m_pMadeByLabel = new vgui2::Label', code)
        self.assertIn('"BHL_AdvOptions_About_BHL"', english)
        self.assertIn('"BHL_AdvOptions_About_BHL"\t\t\t"Lambda-fix"', english)
        self.assertIn('"BHL_AdvOptions_About_MadeBy"', english)
        self.assertIn('"BHL_AdvOptions_About_Homepage"\t"GitHub"', english)
        self.assertIn('"BHL_AdvOptions_About_Issues"\t"Report issues"', english)
        self.assertIn('LF_VERSION "0.5.0-beta"', (ROOT / "bhl-op4/src/common/appversion.h.in").read_text())
        self.assertIn('displayVersion.replace(betaTag, 5, " (beta)")', code)
        self.assertIn('ConvertANSIToUnicode(displayVersion.c_str()', code)
        self.assertNotIn('GetTag(buf', code)
        self.assertNotIn('GetBranch(buf', code)

    def test_about_page_contains_only_requested_items_in_order(self):
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        overlay = (ROOT / "merge/overrides/advanced-options/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        expected = ["BHLLabel", "VerTextLabel", "VerLabel", "GitHubLink", "IssuesLink", "MadeByLabel", "OSSCredits"]
        positions = [resource.index(f'"{name}"') for name in expected]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(resource, overlay)
        made_by = resource.split('"MadeByLabel"', 1)[1].split('}', 1)[0]
        self.assertIn('"ControlName" "Label"', made_by)
        self.assertNotIn('"URLText"', made_by)
        for obsolete in ("MadeByLink", "LatestVerTextLabel", "LatestVerLabel", "UpdateLable", "CheckUpdatesButton", "AghlLink", "AutoCheck"):
            self.assertNotIn(f'"{obsolete}"', resource)

    def test_wrench_and_shock_rifle_follow_upstream_attack_paths(self):
        wrench = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CPipewrench.cpp").read_text()
        self.assertEqual(wrench.count("GetNextAttackDelay(0.75)"), 2)
        self.assertEqual(wrench.count("GetNextAttackDelay(0.5)"), 2)
        self.assertIn("switch (((m_iSwing++) % 2) + 1)", wrench)
        self.assertNotIn("swingIndex", wrench)
        self.assertNotIn("data.iuser4 = m_iSwing", wrench)
        self.assertNotIn("data.m_fAimedDamage = m_flBigSwingStart", wrench)
        shock = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CShockRifle.cpp").read_text()
        self.assertIn("m_pPlayer->m_rgAmmo[m_iPrimaryAmmoType] = 0;\n\n\t\treturn;", shock)
        self.assertIn("if (m_pPlayer->m_rgAmmo[m_iPrimaryAmmoType] <= 0)\n\t{\n\t\treturn;", shock)
        self.assertIn("void CShockRifle::GetWeaponData(weapon_data_t& data)", shock)
        self.assertIn("data.m_fAimedDamage = m_flRechargeTime;", shock)
        self.assertIn("data.m_fReloadTime = m_flSoundDelay;", shock)
        self.assertIn("m_flRechargeTime = data.m_fAimedDamage;", shock)
        self.assertIn("m_flSoundDelay = data.m_fReloadTime;", shock)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        for removed_rule in ("op4-pipewrench-sync-swing-sequence", "op4-shock-rifle-underwater-cooldown", "op4-shock-rifle-empty-cooldown"):
            self.assertNotIn(removed_rule, generator)
        self.assertIn("op4-shock-rifle-prediction-state", generator)

    def test_ctf_spawn_puts_unassigned_players_in_team_selection(self):
        source = (ROOT / "bhl-op4/src/game/server/player.cpp").read_text()
        spawn = source.split("void CBasePlayer::Spawn(void)", 1)[1].split(
            "void CBasePlayer ::Precache(void)", 1)[0]
        self.assertIn("if (!g_pGameRules->IsCTF())", spawn)
        self.assertIn("else if (m_iTeamNum == CTFTeam::None)", spawn)
        self.assertIn("m_iCurrentMenu = MENU_TEAM;", spawn)
        self.assertIn("m_iNewTeamNum = CTFTeam::None;", spawn)
        self.assertIn("m_afPhysicsFlags |= PFLAG_OBSERVER;", spawn)
        self.assertIn("Player_Menu();", spawn)
        self.assertIn("op4-ctf-player-spawn-team-selection", (ROOT / "merge/bhl_base.py").read_text())

    def test_ctf_players_cannot_pick_up_a_second_flag(self):
        source = (ROOT / "bhl-op4/src/game/server/op4/dlls/ctf/CTFGoalFlag.cpp").read_text()
        touch = source.split("void CTFGoalFlag::goal_item_touch", 1)[1]
        guard = touch.split("if (m_iGoalState == 1)", 1)[0]
        self.assertIn("pPlayer->m_pFlag", guard)
        self.assertIn("CTFItem::BlackMesaFlag | CTFItem::OpposingForceFlag", guard)
        self.assertLess(guard.index("pPlayer->m_pFlag"), guard.index("GiveFlagToPlayer(pPlayer)"))
        self.assertIn("op4-ctf-player-cannot-carry-both-flags", (ROOT / "merge/bhl_base.py").read_text())

    def test_ctf_motd_acceptance_requests_the_server_team_menu(self):
        client = (ROOT / "bhl-op4/src/game/client/vgui/client_motd.cpp").read_text()
        okay = client.split('if (!Q_stricmp(command, "okay"))', 1)[1].split(
            "BaseClass::OnCommand(command);", 1)[0]
        self.assertIn('ShowPanel(false);', okay)
        self.assertIn('gEngfuncs.pfnServerCmd("endmotd");', okay)
        self.assertLess(okay.index('ShowPanel(false);'), okay.index('endmotd'))

        server = (ROOT / "bhl-op4/src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp").read_text()
        end_motd = server.split('else if (0 == strcmp("endmotd", pcmd))', 1)[1].split(
            'else if (0 == strcmp("jointeam", pcmd))', 1)[0]
        self.assertIn('pPlayer->m_iCurrentMenu = MENU_TEAM;', end_motd)
        self.assertIn('pPlayer->Player_Menu();', end_motd)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("apply_ctf_motd_acknowledgement(out, prov)", generator)
        self.assertIn("op4-ctf-motd-acknowledgement", generator)

    def test_ctf_team_menu_auto_assign_uses_jointeam_five(self):
        source = (ROOT / "bhl-op4/src/game/server/op4/op4_ctf_player.cpp").read_text()
        self.assertIn("else if (inp == 3 || inp == 5)", source)
        team_input = source.split("bool CBasePlayer::Menu_Team_Input", 1)[1].split(
            "bool CBasePlayer::Menu_Char_Input", 1)[0]
        self.assertNotIn("Menu_Char_Input(7);", team_input)
        self.assertIn("ResetMenu();", team_input)
        generator = (ROOT / "merge/op4_fixups.py").read_text()
        self.assertIn("inp == 3 || inp == 5", generator)
        self.assertNotIn("classic class-selection menu is not implemented", generator)

    def test_ctf_class_selection_uses_op4_character_lists_and_selectchar(self):
        menu = (ROOT / "bhl-op4/src/game/client/vgui/class_menu.cpp").read_text()
        self.assertIn('"#BHL_CTF_Character_Barney"', menu)
        self.assertIn('"#BHL_CTF_Character_SquadLeader"', menu)
        self.assertIn('gEngfuncs.pfnServerCmd(command)', menu)
        self.assertIn('"selectchar %d"', menu)
        self.assertIn('gEngfuncs.pfnServerCmd("cancelmenu")', menu)
        self.assertIn('SelectCharacter(code - vgui2::KEY_0)', menu)
        viewport = (ROOT / "bhl-op4/src/game/client/vgui/client_viewport.cpp").read_text()
        self.assertIn('m_pClassMenu->Activate(m_iMenuTeam)', viewport)
        self.assertIn('MsgFunc_SetMenuTeam>("SetMenuTeam")', (ROOT / "bhl-op4/src/game/client/hud.cpp").read_text())
        server = (ROOT / "bhl-op4/src/game/server/op4/op4_ctf_player.cpp").read_text()
        class_menu = server.split("else if (m_iCurrentMenu == MENU_CLASS)", 1)[1].split("void CBasePlayer::ResetMenu", 1)[0]
        self.assertIn("gmsgSetMenuTeam", class_menu)
        self.assertIn("gmsgVGUIMenu", class_menu)
        ctf_commands = (ROOT / "bhl-op4/src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp").read_text()
        char_command = ctf_commands.split('else if (0 == strcmp("selectchar", pcmd))', 1)[1].split("return false;", 1)[0]
        self.assertIn("Menu_Char_Input(atoi(CMD_ARGV(1)))", char_command)
        self.assertIn('"ctf_barney"', ctf_commands)
        self.assertIn('"beret"', ctf_commands)
        self.assertIn('vgui/class_menu.cpp', (ROOT / "bhl-op4/src/game/client/CMakeLists.txt").read_text())
        self.assertIn('vgui/class_menu.cpp', (ROOT / "merge/overrides/advanced-options/src/game/client/CMakeLists.txt").read_text())

    def test_multiplayer_match_timer_waits_for_authoritative_sync(self):
        timer = (ROOT / "bhl-op4/src/game/client/hud/timer.cpp").read_text()
        time_left = timer.split("case 1: // time left", 1)[1].split("case 2:", 1)[0]
        self.assertIn("gEngfuncs.GetMaxClients() <= 1 || m_flSynced", time_left)
        self.assertNotIn("m_bDelayTimeleftReading", time_left)
        self.assertIn("m_pCvarHudTimerSync->value == 0", time_left)
        remote_sync = timer.split("void CHudTimer::SyncTimerRemote", 1)[1]
        rules_ready = remote_sync.split("// Parse rules", 1)[0]
        self.assertNotIn("m_flSynced = true;", rules_ready)
        timeleft_reading = remote_sync.split('"mp_timeleft"', 1)[1].split("// Get AG version", 1)[0]
        self.assertIn("m_flSynced = true;", timeleft_reading)
        self.assertIn("mp_timeleft", timer)
        self.assertIn("if (bDisconnected)", timer)
        disconnect_reset = timer.split("if (m_bWasMultiplayer && !bMultiplayer)", 1)[1].split("if (bMultiplayer != m_bWasMultiplayer)", 1)[0]
        for stale_state in ("m_flSynced = false;", "m_flEndTime = 0;", "m_flEffectiveTime = 0;", "m_szNextmap[0] = 0;"):
            self.assertIn(stale_state, disconnect_reset)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("op4-multiplayer-timer-sync", generator)
        self.assertIn("op4-multiplayer-timer-sync.patch", generator)
        self.assertIn("m_bWasMultiplayer && !bMultiplayer", generator)
        client_frame = (ROOT / "bhl-op4/src/game/client/cdll_int.cpp").read_text()
        mode_reset = client_frame.split("else if (hadActiveLevel)", 1)[1].split("CEnginePatches::Get().RunFrame();", 1)[0]
        for command in ("maxplayers 1", "deathmatch 0", "coop 0", "pausable 1"):
            self.assertIn(command, mode_reset)
        self.assertIn("hl-reset-local-mode-after-disconnect", generator)

    def test_ctf_uses_native_timer_and_short_settings_aliases(self):
        hud = (ROOT / "bhl-op4/src/game/client/hud/ag/ag_ctf.cpp").read_text()
        self.assertNotIn('"CTF time %d:%02d"', hud)
        native_hud = (ROOT / "bhl-op4/src/game/client/op4/hud_flagicons.cpp").read_text()
        self.assertIn('"#CTFTimeRemain"', native_hud)
        self.assertNotIn('CTF time %d:%02d', (ROOT / "merge/patches/bhl-op4-map-entities.patch").read_text())
        settings = (ROOT / "bhl-op4/src/game/client/settings_backup.cpp").read_text()
        self.assertIn('pfnAddCommand("lf_save_settings", Cmd_SaveSettings)', settings)
        self.assertIn('pfnAddCommand("lf_load_settings", Cmd_LoadSettings)', settings)
        self.assertIn('pfnAddCommand("save_lambda_settings", Cmd_SaveSettings)', settings)
        overlay = (ROOT / "merge/overrides/settings-backup/src/game/client/settings_backup.cpp").read_text()
        self.assertIn('pfnAddCommand("lf_save_settings", Cmd_SaveSettings)', overlay)

    def test_pipewrench_animation_uses_native_op4_swing_counter(self):
        source = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CPipewrench.cpp").read_text()
        self.assertIn("switch (((m_iSwing++) % 2) + 1)", source)
        self.assertNotIn("swingIndex", source)
        events = (ROOT / "bhl-op4/src/game/client/op4/op4_weapon_events.cpp").read_text()
        self.assertEqual(events.count("switch (g_iClub % 3)"), 2)
        self.assertNotIn("args->iparam1 % 3", events)
        generator = (ROOT / "merge/op4_weapon_events.py").read_text()
        self.assertNotIn("predicted index in iparam1", generator)

    def test_new_game_disconnect_resets_multiplayer_session_and_run_timer(self):
        engine_patch = (ROOT / "tools/patch_goldsrc_gameui.py").read_text()
        self.assertIn('engine->pfnClientCmd("disconnect\\\\n");', engine_patch)
        client = (ROOT / "bhl-op4/src/game/server/client.cpp").read_text()
        disconnect = client.split("void ClientDisconnect(edict_t *pEntity)", 1)[1].split("// Checks player model", 1)[0]
        for reset in ("g_runTimerSeconds = 0.0;", "g_runTimerRunning = false;", "g_runTimerStarted = false;", "g_runTimerLastMap[0] = 0;"):
            self.assertIn(reset, disconnect)
        timer = (ROOT / "bhl-op4/src/game/client/hud/timer.cpp").read_text()
        self.assertIn("const bool bDisconnected = !levelName || !levelName[0];", timer)
        self.assertIn("if (m_bWasMultiplayer && !bMultiplayer)", timer)
        self.assertIn("m_flEndTime = 0;", timer)
        self.assertIn("op4-run-timer-clear-on-disconnect", (ROOT / "merge/bhl_base.py").read_text())

    def test_about_includes_project_version_and_plain_author_name(self):
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        code = (ROOT / "bhl-op4/src/game/client/gameui/options/options_about.cpp").read_text()
        self.assertIn('"labelText" "#BHL_AdvOptions_About_MadeBy"', resource)
        self.assertIn('"labelText" "#BHL_AdvOptions_About_Homepage"', resource)
        self.assertIn('"labelText" "#BHL_AdvOptions_About_Issues"', resource)
        self.assertNotIn('BHL_AUTHOR_URL', code)
        self.assertIn('m_pMadeByLabel = new vgui2::Label', code)
        self.assertIn('BHL_ISSUES_URL', code)
        self.assertIn('LF_VERSION "0.5.0-beta"', (ROOT / "bhl-op4/src/common/appversion.h.in").read_text())
        overlay = (ROOT / "merge/overrides/advanced-options/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        self.assertEqual(resource, overlay)
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn('DEFAULT_VERSION = "0.5.0-beta"', package)
        cmake = (ROOT / "bhl-op4/CMakeLists.txt").read_text()
        self.assertIn('BHL_REPO_VERSION_MINOR 5', cmake)
        self.assertIn('BHL_REPO_VERSION_PATCH 0', cmake)
        workflow = (ROOT / ".github/workflows/windows-msvc.yml").read_text()
        self.assertIn('--version "$env:PACKAGE_VERSION"', workflow)
        self.assertIn('--version "$PACKAGE_VERSION"', workflow)
        self.assertIn('name: lambda-fix-windows-${{ inputs.package_version }}', workflow)
        self.assertIn('Publish Windows package as a GitHub prerelease', workflow)

    def test_windows_package_accepts_t2_prerelease_version(self):
        self.assertIsNotNone(VERSION_PATTERN.fullmatch("0.5.0-beta-t2"))
        self.assertIsNotNone(VERSION_PATTERN.fullmatch("0.5.0-beta-rc2"))
        self.assertIsNone(VERSION_PATTERN.fullmatch("0.5.0-beta-t"))

    def test_about_version_tracks_configured_release_not_archived_builds(self):
        checker = (ROOT / "tools/check_about_version.py").read_text()
        self.assertIn('package_script = ROOT / "tools/package_op4_current_windows.py"', checker)
        self.assertIn('DEFAULT_VERSION = "0.5.0-beta"', (ROOT / "tools/package_op4_current_windows.py").read_text())
        self.assertIn('LF_VERSION "0.5.0-beta"', (ROOT / "bhl-op4/src/common/appversion.h.in").read_text())

    def test_advanced_options_keeps_its_multiplayer_page(self):
        dialog = (ROOT / "bhl-op4/src/game/client/gameui/options/adv_options_dialog.cpp").read_text()
        self.assertIn("options_multiplayer_root.h", dialog)
        self.assertIn("CMultiplayerSubOptionsRoot", dialog)
        self.assertIn("#BHL_AdvOptions_Multiplayer", dialog)
        nested = (ROOT / "bhl-op4/src/game/client/gameui/options/options_multiplayer_root.cpp").read_text()
        for page in ("CChatSubOptions", "CScoreboardSubOptions", "CModelSubOptions", "CMoreSubOptions"):
            self.assertIn(f"new {page}", nested)

    def test_windows_package_does_not_fake_opposing_force_identity(self):
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertNotIn('render_addon_liblist', package)
        self.assertIn('files.pop("gearbox_addon/liblist.gam", None)', package)
        self.assertNotIn('game "Opposing Force"', package)
        self.assertNotIn('mpfilter "map:_monsters"', package)
        self.assertIn('"liblist_gam_included": False', package)
        self.assertIn('package must not include a synthetic liblist.gam', package)
        self.assertIn('map:_monsters` entry remains unresolved', package)
        self.assertIn('"AboutSubOptions.res", "MoreSubOptions.res"', package)
        self.assertIn('bugfixedhl_english.utf8.txt', package)
        self.assertIn('bugfixedhl_russian.utf8.txt', package)

    def test_more_options_sound_row_is_packaged_from_current_layout(self):
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/MoreSubOptions.res").read_text()
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn('"fieldName" "KillSnd"', resource)
        self.assertIn('"fieldName" "KillSndLabel"', resource)
        self.assertIn('resource_root / "options" / name', package)
        self.assertIn('"MoreSubOptions.res"', package)


if __name__ == "__main__":
    unittest.main()
