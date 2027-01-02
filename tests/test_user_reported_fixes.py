"""Regression coverage for the user-reported Windows package issues."""
from pathlib import Path
import hashlib
import tempfile
import json
import re
import unittest

from merge.bhl_base import apply_welcome_cam_before_gameplay
from tools.package_op4_current_windows import VERSION_PATTERN, legacy_localization_bytes

ROOT = Path(__file__).resolve().parents[1]


class UserReportedFixesTests(unittest.TestCase):
    def test_multiplayer_team_menu_is_a_frontmost_interactive_popup(self):
        menu = (ROOT / "bhl-op4/src/game/client/vgui/team_menu.cpp").read_text()
        show = menu.split("void CTeamMenu::ShowPanel(bool state)", 1)[1].split(
            "vgui2::VPANEL CTeamMenu::GetVPanel()", 1)[0]
        self.assertIn("MakePopup();", show)
        self.assertIn("SetKeyBoardInputEnabled(true);", show)
        self.assertIn("SetMouseInputEnabled(true);", show)
        self.assertIn("SetKeyBoardInputEnabled(false);", show)
        self.assertIn("SetMouseInputEnabled(false);", show)
        viewport = (ROOT / "bhl-op4/src/game/client/vgui/client_viewport.cpp").read_text()
        self.assertIn("case MENU_TEAM:", viewport)
        self.assertIn("m_pTeamMenu->Activate();", viewport)
        self.assertIn("case MENU_CLASS:", viewport)
        self.assertIn("m_pClassMenu->Activate(m_iMenuTeam);", viewport)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn('merge/patches/team-menu-popup.patch', generator)
        self.assertIn('"team-menu-popup-input"', generator)

    def test_windows_package_overrides_stale_team_menu_layout(self):
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn('files["gearbox_addon/ui/resource/TeamMenu.res"]', package)
        self.assertIn('(resource_root / "TeamMenu.res").read_bytes()', package)

    def test_windows_impulse_101_preserves_pinned_op4_updated_behavior(self):
        prepare = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        self.assertIn("impulse_body == impulse_101_block(upstream_player)", prepare)
        self.assertIn("must preserve pinned OP4 Updated impulse 101 verbatim", prepare)
        upstream = (ROOT / ".cache/upstreams/op4/dlls/player.cpp").read_text()
        cheat = upstream.split("void CBasePlayer::CheatImpulseCommands", 1)[1]
        impulse = cheat.split("case 101:", 1)[1].split("case 102:", 1)[0]
        for weapon in (
            "weapon_eagle", "weapon_sporelauncher", "weapon_shockrifle",
            "weapon_knife", "weapon_m249", "weapon_pipewrench",
            "weapon_grapple", "weapon_sniperrifle", "weapon_displacer",
        ):
            with self.subTest(weapon=weapon):
                self.assertIn(f'GiveNamedItem("{weapon}")', impulse)
        self.assertNotIn('GiveNamedItem("weapon_penguin")', impulse)
        for ammo in ("ammo_556", "ammo_762", "ammo_spore"):
            with self.subTest(ammo=ammo):
                self.assertNotIn(f'GiveNamedItem("{ammo}")', impulse)

    def test_weapon_attack_paths_match_pinned_op4_updated(self):
        expected = json.loads((ROOT / "tests/fixtures/op4_weapon_attack_methods.json").read_text())

        def body(source, method):
            match = re.search(r"^[^\n]*::" + re.escape(method) + r"\([^\n]*\)\s*\{", source, re.M)
            self.assertIsNotNone(match, f"missing {method}")
            start = source.index("{", match.start())
            depth = 0
            for index in range(start, len(source)):
                if source[index] == "{":
                    depth += 1
                elif source[index] == "}":
                    depth -= 1
                    if depth == 0:
                        return source[start:index + 1].strip()
            self.fail(f"unbalanced function body: {method}")

        local_fix_methods = {}
        for filename, methods in expected["functions"].items():
            source = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons" / filename).read_text()
            for method, digest in methods.items():
                if method in local_fix_methods.get(filename, set()):
                    continue  # these bodies have explicit regression checks below
                with self.subTest(file=filename, method=method):
                    actual = hashlib.sha256(body(source, method).encode()).hexdigest()
                    self.assertEqual(actual, digest, "weapon method diverged from pinned OP4 Updated")

    def test_pipewrench_and_shock_rifle_follow_pinned_attack_paths(self):
        client = (ROOT / "bhl-op4/src/game/client/hl/hl_weapons.cpp").read_text()
        frame = client.split("// Don't go firing anything if we have died or are spectating", 1)[1].split(
            "// Assume that we are not going to switch weapons", 1)[0]
        self.assertIn("if (player.m_flNextAttack <= 0)", frame)
        self.assertIn("pWeapon->ItemPostFrame();", frame)
        self.assertNotIn("pWeapon->m_iId != WEAPON_PIPEWRENCH", frame)
        self.assertIn("if (pWeapon->m_iId != WEAPON_SHOCKRIFLE)", frame)
        prepare = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        self.assertIn("dlls/weapons/CShockRifle.cpp authoritative fire event", prepare)
        self.assertIn("PLAYBACK_EVENT(0, m_pPlayer->edict(), m_usShockRifle);", prepare)
        self.assertIn("shock-client-prediction-defer", (ROOT / "merge/bhl_base.py").read_text())

        wrench = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CPipewrench.cpp").read_text()
        self.assertEqual(wrench.count("PLAYBACK_EVENT_FULL(UTIL_DefaultPlaybackFlags(), m_pPlayer->edict(), m_usPipewrench,"), 2)
        self.assertIn('EMIT_SOUND_DYN(edict(), CHAN_WEAPON, "weapons/pwrench_big_miss.wav"', wrench)
        event = (ROOT / "bhl-op4/src/game/client/op4/op4_weapon_events.cpp").read_text()
        pipe_event = event.split("void EV_Pipewrench(", 1)[1].split("/* ===== OP4 cl_dll/ev_hldm.cpp : EV_FireM249", 1)[0]
        self.assertIn('"weapons/pwrench_big_miss.wav"', pipe_event)
        self.assertLess(pipe_event.index("if (!EV_IsLocal(idx))"), pipe_event.index("EV_PlaySound(idx, origin, CHAN_WEAPON"))

        shock = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CShockRifle.cpp").read_text()
        item_frame = shock.split("void CShockRifle::ItemPostFrame()", 1)[1].split("void CShockRifle::RechargeAmmo", 1)[0]
        self.assertIn("BaseClass::ItemPostFrame();", item_frame)
        self.assertIn("Reload();", item_frame)
        self.assertNotIn("bHoldingFire", item_frame)
        self.assertNotIn("flAttackDelay", shock)
        self.assertNotIn("CShockRifle::GetWeaponData(", shock)
        self.assertNotIn("CShockRifle::SetWeaponData(", shock)

    def test_pipewrench_event_keeps_native_owner_sound_path(self):
        events = (ROOT / "bhl-op4/src/game/client/op4/op4_weapon_events.cpp").read_text()
        upstream_hashes = json.loads((ROOT / "tests/fixtures/op4_weapon_events.json").read_text())["bodies"]
        match = re.search(r"^void EV_Pipewrench\(.*?\)\s*\{", events, re.M | re.S)
        self.assertIsNotNone(match)
        start = events.index("{", match.start())
        depth = 0
        for index in range(start, len(events)):
            if events[index] == "{":
                depth += 1
            elif events[index] == "}":
                depth -= 1
                if depth == 0:
                    body = events[match.start():index + 1].strip()
                    break
        self.assertEqual(hashlib.sha256(body.encode()).hexdigest(), upstream_hashes["EV_Pipewrench"])
        self.assertIn("weapons/pwrench_big_miss.wav", body)
        self.assertLess(body.index("if (!EV_IsLocal(idx))"), body.index("EV_PlaySound(idx, origin, CHAN_WEAPON"))
        self.assertIn('fidelity = "verbatim"', (ROOT / "merge/op4_weapon_events.py").read_text())

    def test_op4_fire_cadence_resets_timing_after_primary_release(self):
        source = (ROOT / "bhl-op4/src/game/server/weapons.cpp").read_text()
        item_frame = source.split("void CBasePlayerWeapon::ItemPostFrame(void)", 1)[1].split(
            "void CBasePlayerItem::DestroyItem", 1)[0]
        reset = (
            "if ((pPlayer->pev->button & IN_ATTACK) == 0)\n"
            "\t\tm_flLastFireTime = 0.0f;")
        self.assertIn(reset, item_frame)

        upstream = (ROOT / "bhl-op4/src/game/server/op4/reference/dlls/weapons_shared.cpp").read_text()
        upstream_frame = upstream.split("void CBasePlayerWeapon::ItemPostFrame()", 1)[1]
        self.assertIn("m_flLastFireTime = 0.0f;", upstream_frame)
        self.assertIn("op4-reset-fire-timing-on-release", (ROOT / "merge/bhl_base.py").read_text())

    def test_shock_rifle_water_discharge_retains_op4_updated_attack_path(self):
        source = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CShockRifle.cpp").read_text()
        primary = source.split("void CShockRifle::PrimaryAttack()", 1)[1].split(
            "void CShockRifle::SecondaryAttack()", 1)[0]
        underwater = primary.split("if (m_pPlayer->pev->waterlevel == WATERLEVEL_HEAD)", 1)[1].split(
            "\n\t}\n\n\tReload();", 1)[0]
        self.assertIn("m_pPlayer->m_rgAmmo[m_iPrimaryAmmoType] = 0;", underwater)
        self.assertIn("return;", underwater)
        self.assertNotIn("m_flRechargeTime =", underwater)
        self.assertNotIn("m_flNextPrimaryAttack =", underwater)
        self.assertNotIn("m_flNextSecondaryAttack =", underwater)
        self.assertNotIn("flAttackDelay", primary)
        self.assertNotIn("m_pPlayer->m_rgAmmo[m_iPrimaryAmmoType] <= 0", primary.split(
            "if (m_pPlayer->pev->waterlevel", 1)[0])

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
        self.assertIn('ConVar hud_color("hud_color", "0 160 0"', source)

    def test_removed_armor_custom_option(self):
        for rel in (
            "bhl-op4/src/game/client/gameui/options/options_hud_colors.cpp",
            "bhl-op4/src/game/client/gameui/options/options_hud_colors.h",
            "bhl-op4/gamedir/ui/resource/options/HudSubOptionsColors.res",
            "bhl-op4/src/game/client/client_vgui.cpp",
            "bhl-op4/src/game/client/settings_backup.cpp",
            "bhl-op4/gamedir/ui/resource/language/lambda-fix_english.utf8.txt",
            "bhl-op4/gamedir/ui/resource/language/lambda-fix_russian.utf8.txt",
            "merge/bhl_base.py",
        ):
            text = (ROOT / rel).read_text()
            self.assertNotIn("ArmorCustom", text, rel)
            self.assertNotIn("hud_armor_custom", text, rel)
            self.assertNotIn("Use one color for armor", text, rel)

    def test_about_identifies_lambda_fix_and_links_project_and_issues(self):
        urls = (ROOT / "bhl-op4/src/common/bhl_urls.h").read_text()
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        code = (ROOT / "bhl-op4/src/game/client/gameui/options/options_about.cpp").read_text()
        english = (ROOT / "bhl-op4/gamedir/ui/resource/language/lambda-fix_english.utf8.txt").read_text()
        self.assertIn('https://github.com/Abdo-X684/Lambda-fix"', urls)
        self.assertIn('https://github.com/Abdo-X684/Lambda-fix/issues', urls)
        self.assertIn('BHL_AdvOptions_About_Homepage', resource)
        self.assertIn('BHL_AdvOptions_About_Issues', resource)
        self.assertNotIn('BHL_AUTHOR_URL', code)
        self.assertIn('m_pMadeByLabel = new vgui2::Label', code)
        self.assertIn('"BHL_AdvOptions_About_BHL"', english)
        self.assertIn('"BHL_AdvOptions_About_BHL"\t\t\t"Lambda-fix"', english)
        packaged_legacy = legacy_localization_bytes(
            ROOT / "bhl-op4/gamedir/ui/resource/language/lambda-fix_english.utf8.txt"
        ).decode("utf-16")
        self.assertIn('"BHL_AdvOptions_About_BHL"\t\t\t"Lambda-fix"', packaged_legacy)
        self.assertNotIn("Bugfixed and Improved Half-Life Release", packaged_legacy)
        self.assertIn('"BHL_AdvOptions_About_MadeBy"', english)
        self.assertIn('"BHL_AdvOptions_About_Homepage"\t"GitHub"', english)
        self.assertIn('"BHL_AdvOptions_About_Issues"\t"Report issues"', english)
        self.assertIn('LF_VERSION "1.0.0"', (ROOT / "bhl-op4/src/common/appversion.h.in").read_text())
        self.assertIn('displayVersion.replace(betaTag, 5, " (beta)")', code)
        self.assertIn('ConvertANSIToUnicode(displayVersion.c_str()', code)
        self.assertNotIn('GetTag(buf', code)
        self.assertNotIn('GetBranch(buf', code)

    def test_about_page_contains_only_requested_items_in_order(self):
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        overlay = (ROOT / "merge/overrides/advanced-options/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        expected = ["BHLLabel", "VerLabel", "GitHubLink", "IssuesLink", "MadeByLabel", "OSSCredits"]
        positions = [resource.index(f'"{name}"') for name in expected]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(resource, overlay)
        made_by = resource.split('"MadeByLabel"', 1)[1].split('}', 1)[0]
        self.assertIn('"ControlName" "Label"', made_by)
        self.assertNotIn('"URLText"', made_by)
        for obsolete in ("MadeByLink", "LatestVerTextLabel", "LatestVerLabel", "UpdateLable", "CheckUpdatesButton", "AghlLink", "AutoCheck"):
            self.assertNotIn(f'"{obsolete}"', resource)

    def test_about_page_has_no_logo_and_puts_version_in_the_bottom_corner(self):
        source = (ROOT / "bhl-op4/src/game/client/gameui/options/options_about.cpp").read_text()
        overlay = (ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/options_about.cpp").read_text()
        self.assertEqual(source, overlay)
        self.assertNotIn("lambda_fix_logo", source)
        self.assertIn("m_pVerLabel->SetBounds(GetWide() - 138, GetTall() - 36, 122, 20)", source)
        for y in (68, 102, 148, 184):
            self.assertIn(f", {y}, 472,", source)
        self.assertLess(source.index("m_pGitHubLink->SetBounds(16, 68"),
                        source.index("m_pIssuesLink->SetBounds(16, 102"))
        self.assertLess(source.index("m_pIssuesLink->SetBounds(16, 102"),
                        source.index("m_pMadeByLabel->SetBounds(16, 148"))
        self.assertIn('m_pBHLLabel = new vgui2::Label(this, "BHLLabel", "#BHL_AdvOptions_About_BHL")', source)
        self.assertNotIn("VerTextLabel", source)
        self.assertFalse((ROOT / "bhl-op4/gamedir/ui/gfx/lambda_fix_logo.tga").exists())
        header = (ROOT / "bhl-op4/src/game/client/gameui/options/options_about.h").read_text()
        header_overlay = (ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/options_about.h").read_text()
        self.assertEqual(header, header_overlay)

    def test_wrench_and_shock_rifle_keep_pinned_op4_paths(self):
        wrench = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CPipewrench.cpp").read_text()
        self.assertEqual(wrench.count("PLAYBACK_EVENT_FULL(UTIL_DefaultPlaybackFlags(), m_pPlayer->edict(), m_usPipewrench,"), 2)
        self.assertIn('EMIT_SOUND_DYN(edict(), CHAN_WEAPON, "weapons/pwrench_big_miss.wav"', wrench)
        swing = wrench.split("int CPipewrench::Swing(", 1)[1].split("void CPipewrench::BigSwing()", 1)[0]
        self.assertIn("if (bFirst)", swing)
        self.assertNotIn("A delayed retry", swing)
        client = (ROOT / "bhl-op4/src/game/client/hl/hl_weapons.cpp").read_text()
        self.assertIn("if (player.m_flNextAttack <= 0)", client)
        self.assertNotIn("pWeapon->m_iId != WEAPON_PIPEWRENCH", client)

        shock = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CShockRifle.cpp").read_text()
        item_frame = shock.split("void CShockRifle::ItemPostFrame()", 1)[1].split("void CShockRifle::RechargeAmmo", 1)[0]
        self.assertEqual(item_frame.count("BaseClass::ItemPostFrame();"), 1)
        self.assertEqual(item_frame.count("Reload();"), 1)
        self.assertNotIn("bHoldingFire", item_frame)
        self.assertNotIn("CShockRifle::GetWeaponData(", shock)
        self.assertNotIn("CShockRifle::SetWeaponData(", shock)
        self.assertNotIn("fuser4", shock)
        self.assertNotIn("flAttackDelay", shock)

    def test_shock_rifle_uses_generic_op4_animation_reconciliation(self):
        client = (ROOT / "bhl-op4/src/game/client/hl/hl_weapons.cpp").read_text()
        correction = client.split("// Make sure that weapon animation matches", 1)[1].split(
            "for (i = 0; i < MAX_WEAPONS; i++)", 1)[0]
        self.assertIn("if (g_runfuncs && (HUD_GetWeaponAnim() != to->client.weaponanim))", correction)
        self.assertNotIn("WEAPON_PIPEWRENCH", correction)
        self.assertNotIn("WEAPON_SHOCKRIFLE", correction)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertNotIn("op4-shock-rifle-event-animation-sync", generator)

    def test_escape_pause_is_disabled_in_multiplayer_but_kept_in_singleplayer(self):
        header = (ROOT / "bhl-op4/src/game/server/gamerules.h").read_text()
        self.assertIn("bool ShouldAllowPause(void);", header)
        self.assertIn("void EnforcePausePolicy(void);", header)
        self.assertNotIn("virtual bool ShouldAllowPause", header)
        self.assertNotIn("virtual void EnforcePausePolicy", header)

        source = (ROOT / "bhl-op4/src/game/server/gamerules.cpp").read_text()
        policy = source.split("bool CGameRules::ShouldAllowPause(void)", 1)[1].split(
            "void CGameRules::Think(void)", 1)[0]
        self.assertIn("return !IsMultiplayer();", policy)
        self.assertIn('CVAR_GET_POINTER("pausable")', policy)
        self.assertIn('CVAR_SET_FLOAT("pausable", shouldBePausable);', policy)
        think = source.split("void CGameRules::Think(void)", 1)[1].split(
            "BOOL CGameRules::CanHaveAmmo", 1)[0]
        self.assertIn("EnforcePausePolicy();", think)
        self.assertNotIn("maxClients", policy + think)

        multiplayer = (ROOT / "bhl-op4/src/game/server/multiplay_gamerules.cpp").read_text()
        multiplayer_think = multiplayer.split("void CHalfLifeMultiplay ::Think(void)", 1)[1].split(
            "void CHalfLifeMultiplay ::RefreshSkillData", 1)[0]
        self.assertIn("CGameRules::Think();", multiplayer_think)
        world = (ROOT / "bhl-op4/src/game/server/world.cpp").read_text()
        install = world.split("g_pGameRules = InstallGameRules(this);", 1)[1].split(
            "//!!!UNDONE", 1)[0]
        self.assertIn("g_pGameRules->EnforcePausePolicy();", install)
        self.assertNotIn("maxClients", install)

        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("pause-policy-nonvirtual-gamerules-helpers", generator)
        self.assertIn("return !IsMultiplayer();", generator)
        self.assertIn("CVAR_GET_POINTER", generator)
        self.assertIn("pausable", generator)
        self.assertIn("pause-policy-enforced-before-first-think", generator)
        ctf = (ROOT / "bhl-op4/src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp").read_text()
        ctf_think = ctf.split("void CHalfLifeCTFplay::Think()", 1)[1].split(
            "BOOL CHalfLifeCTFplay::ClientConnected", 1)[0]
        self.assertIn("CGameRules::Think();", ctf_think)
        coop = (ROOT / "bhl-op4/src/game/server/op4/dlls/coopplay_gamerules.cpp").read_text()
        coop_think = coop.split("void CHalfLifeCoopplay::Think()", 1)[1].split(
            "int CHalfLifeCoopplay::WeaponShouldRespawn", 1)[0]
        self.assertIn("else", coop_think)
        self.assertIn("CGameRules::Think();", coop_think)

    def test_full_op4_windows_server_uses_unmodified_op4_multiplayer(self):
        prepare = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        self.assertIn("ShouldAllowPause();", prepare)
        self.assertIn("EnforcePausePolicy();", prepare)
        self.assertIn('return !IsMultiplayer();', prepare)
        self.assertIn('CVAR_GET_POINTER(\"pausable\")', prepare)
        self.assertNotIn('gpGlobals->maxClients > 1', prepare)
        self.assertNotIn("m_bAwaitingWelcomeAck = g_pGameRules", prepare)
        self.assertNotIn("multiplay_gamerules.cpp MOTD acknowledgement", prepare)
        self.assertNotIn("coopplay_gamerules.cpp MOTD acknowledgement", prepare)
        self.assertNotIn("ctfplay_gamerules.cpp MOTD acknowledgement", prepare)
        self.assertNotIn("if (char_count == 0)", prepare)
        self.assertIn('m_afPhysicsFlags &= ~PFLAG_OBSERVER;', prepare)
        self.assertIn('clear observer physics state after CTF character selection', prepare)
        self.assertIn('must match OP4 Updated exactly', prepare)
        for mode in ("CHalfLifeRules", "CHalfLifeMultiplay", "CHalfLifeTeamplay",
                     "CHalfLifeCoopplay", "CHalfLifeCTFplay"):
            self.assertIn(f"void {mode}::Think()", prepare)
        self.assertIn("except the ESC pause policy line", prepare)
        motd = (ROOT / "bhl-op4/src/game/client/vgui/client_motd.cpp").read_text()
        keys = motd.split("void CClientMOTD::OnKeyCodeTyped", 1)[1].split(
            "void CClientMOTD::OnCommand", 1)[0]
        self.assertIn("key == KEY_ESCAPE", keys)
        self.assertIn("return;", keys.split("key == KEY_ESCAPE", 1)[1].split("else", 1)[0])

    def test_multiplayer_welcome_camera_precedes_spawn_and_dismisses_on_any_button(self):
        player = (ROOT / "bhl-op4/src/game/server/player.cpp").read_text()
        spawn = player.split("void CBasePlayer::Spawn(void)", 1)[1].split(
            "void CBasePlayer ::Precache(void)", 1)[0]
        welcome = spawn.split("// Keep every multiplayer ruleset", 1)[1].split(
            "// CTF players without a team enter observer mode", 1)[0]
        self.assertIn("g_pGameRules->IsMultiplayer()", welcome)
        self.assertIn("!m_bPutInServer", welcome)
        self.assertIn("mp_welcomecam.GetBool()", welcome)
        self.assertIn("m_flNextAttack = mp_welcomecam_delay.GetFloat();", welcome)
        self.assertIn("StartWelcomeCam();", welcome)
        self.assertIn("return;", welcome)
        self.assertLess(spawn.index("StartWelcomeCam();"), spawn.index("g_pGameRules->PlayerSpawn(this);"))

        buttons = player.split("// Welcome cam buttons handling", 1)[1].split(
            "if (pev->deadflag >= DEAD_DYING)", 1)[0]
        self.assertIn("else if (m_afButtonPressed != 0)", buttons)
        self.assertIn("StopWelcomeCam();", buttons)
        self.assertNotIn("m_afButtonPressed & IN_ATTACK", buttons)

        # CTF has its own PlayerSpawn override, so the common CBasePlayer path
        # must gate first spawn before dispatching to any ruleset.
        ctf = (ROOT / "bhl-op4/src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp").read_text()
        ctf_spawn = ctf.split("void CHalfLifeCTFplay::PlayerSpawn", 1)[1].split(
            "void CHalfLifeCTFplay::PlayerThink", 1)[0]
        self.assertNotIn("StartWelcomeCam", ctf_spawn)
        self.assertIn("multiplayer-welcome-cam-before-ruleset-spawn", (ROOT / "merge/bhl_base.py").read_text())
        self.assertIn("welcome-cam-dismisses-on-any-button", (ROOT / "merge/bhl_base.py").read_text())

    def test_welcome_cam_merge_rule_recreates_the_fix_idempotently(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            server = Path(temp_dir) / "src/game/server"
            server.mkdir(parents=True)
            player_path = server / "player.cpp"
            multiplayer_path = server / "multiplay_gamerules.cpp"
            expected_player = (ROOT / "bhl-op4/src/game/server/player.cpp").read_text()
            expected_multiplayer = (ROOT / "bhl-op4/src/game/server/multiplay_gamerules.cpp").read_text()

            old_player = expected_player.replace(
                "\t\telse if (m_afButtonPressed != 0)",
                "\t\telse if (m_afButtonPressed & IN_ATTACK)",
                1,
            )
            start = old_player.index("\t// Keep every multiplayer ruleset")
            end = old_player.index("\tg_pGameRules->PlayerSpawn(this);", start)
            old_player = old_player[:start] + old_player[end:]
            player_path.write_text(old_player)

            welcome_rule = (
                "\t// Start welcome cam for new players\n"
                "\tif (!pPlayer->m_bPutInServer && mp_welcomecam.GetBool() != 0)\n"
                "\t{\n"
                "\t\t// don't let him spawn as soon as he enters the server\n"
                "\t\t// give enough time for plugins to send the player to spectator mode\n"
                "\t\tpPlayer->m_flNextAttack = mp_welcomecam_delay.GetFloat();\n\n"
                "\t\tpPlayer->StartWelcomeCam();\n"
                "\t\treturn;\n"
                "\t}\n\n"
            )
            old_multiplayer = expected_multiplayer.replace(
                "\tCBaseEntity* pWeaponEntity = NULL;\n\n",
                "\tCBaseEntity* pWeaponEntity = NULL;\n\n" + welcome_rule,
                1,
            )
            multiplayer_path.write_text(old_multiplayer)
            provenance = {
                "src/game/server/player.cpp": {"merge_rules": []},
                "src/game/server/multiplay_gamerules.cpp": {"merge_rules": []},
            }

            apply_welcome_cam_before_gameplay(Path(temp_dir), provenance)
            self.assertEqual(player_path.read_text(), expected_player)
            self.assertEqual(multiplayer_path.read_text(), expected_multiplayer)
            first_pass = (player_path.read_text(), multiplayer_path.read_text())
            apply_welcome_cam_before_gameplay(Path(temp_dir), provenance)
            self.assertEqual((player_path.read_text(), multiplayer_path.read_text()), first_pass)
            self.assertEqual(len(provenance["src/game/server/player.cpp"]["merge_rules"]), 2)
            self.assertEqual(len(provenance["src/game/server/multiplay_gamerules.cpp"]["merge_rules"]), 1)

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

    def test_ctf_team_menu_auto_assign_uses_op4_slot_three(self):
        menu = (ROOT / "bhl-op4/src/game/client/vgui/team_menu.cpp").read_text()
        auto_assign = menu.split('if (!V_stricmp(pCommand, "AutoAssign"))', 1)[1].split(
            'else if (!V_stricmp(pCommand, "Spectate"))', 1)[0]
        self.assertIn('gEngfuncs.pfnServerCmd("jointeam 3")', auto_assign)
        self.assertNotIn('jointeam 5', auto_assign)
        upstream = (ROOT / ".cache/upstreams/op4/dlls/player.cpp").read_text()
        team_input = upstream.split("bool CBasePlayer::Menu_Team_Input", 1)[1].split(
            "bool CBasePlayer::Menu_Char_Input", 1)[0]
        self.assertIn("else if (inp == 3)", team_input)
        generated = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("op4-ctf-autoassign-uses-team-slot-three", generated)
        self.assertNotIn("classic class-selection menu is not implemented", generated)

    def test_ctf_class_selection_uses_op4_character_lists_and_selectchar(self):
        menu = (ROOT / "bhl-op4/src/game/client/vgui/class_menu.cpp").read_text()
        self.assertIn('"BHL_CTF_Character_Barney"', menu)
        self.assertIn('"BHL_CTF_Character_SquadLeader"', menu)
        self.assertIn('gEngfuncs.pfnServerCmd(command)', menu)
        self.assertIn('"selectchar %d"', menu)
        self.assertIn('gEngfuncs.pfnServerCmd("cancelmenu")', menu)
        self.assertIn('SelectCharacter(code - vgui2::KEY_0)', menu)
        self.assertIn('SelectCharacter(slot + 1)', menu)
        self.assertIn('RequestFocus();', menu)
        self.assertIn('m_pClassMenu->SlotInput(iSlot)', (ROOT / "bhl-op4/src/game/client/vgui/client_viewport.cpp").read_text())
        self.assertIn("PreviewCharacter(m_iCharacter)", menu)
        self.assertIn('"BHL_CTF_ClassTitle_Barney"', menu)
        self.assertIn('"BHL_CTF_ClassTitle_SquadLeader"', menu)
        viewport = (ROOT / "bhl-op4/src/game/client/vgui/client_viewport.cpp").read_text()
        self.assertIn('m_pClassMenu->Activate(m_iMenuTeam)', viewport)
        set_team = viewport.split("void CClientViewport::MsgFunc_SetMenuTeam", 1)[1].split(
            "void CClientViewport::MsgFunc_TeamNames", 1)[0]
        self.assertIn("m_pMOTD->ShowPanel(false)", set_team)
        self.assertIn("m_pTeamMenu->ShowPanel(false)", set_team)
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

    def test_ctf_menus_make_popup_before_show_and_class_menu_opens(self):
        for rel in (
            "bhl-op4/src/game/client/vgui/class_menu.cpp",
            "bhl-op4/src/game/client/vgui/team_menu.cpp",
            "bhl-op4/src/game/client/vgui/client_motd.cpp",
        ):
            source = (ROOT / rel).read_text()
            popup = source.find("MakePopup();")
            show = source.find("SetVisible(true);", popup)
            self.assertNotEqual(popup, -1, rel)
            self.assertNotEqual(show, -1, rel)
            self.assertLess(popup, show, rel)
        menu = (ROOT / "bhl-op4/src/game/client/vgui/class_menu.cpp").read_text()
        show_panel = menu.split("void CClassMenu::ShowPanel(bool state)", 1)[1].split(
            "vgui2::VPANEL CClassMenu::GetVPanel()", 1)[0]
        self.assertIn("MakePopup();", show_panel)
        self.assertIn("SetVisible(true);", show_panel)
        self.assertLess(show_panel.index("MakePopup();"), show_panel.index("SetVisible(true);"))
        self.assertIn("SetKeyBoardInputEnabled(true);", show_panel)
        self.assertIn("SetMouseInputEnabled(true);", show_panel)
        self.assertIn("RequestFocus();", show_panel)

    def test_ctf_class_menu_restores_original_colors_and_loads_portraits(self):
        menu_path = ROOT / "bhl-op4/src/game/client/vgui/class_menu.cpp"
        menu = menu_path.read_text()
        override = (ROOT / "merge/overrides/advanced-options/src/game/client/vgui/class_menu.cpp").read_text()
        self.assertEqual(menu, override)
        self.assertIn("const Color Op4Gold(255, 170, 0, 255);", menu)
        self.assertIn("const Color Op4Green(0, 112, 0, 255);", menu)
        self.assertIn('ScaleX(40, wide)', menu)
        self.assertIn('ScaleX(124, wide)', menu)
        self.assertIn('contentWide - textX - ScaleX(5, wide)', menu)
        self.assertIn("SetDefaultColor(Op4Gold", menu)
        self.assertIn("SetArmedColor(Color(255, 255, 255, 255)", menu)
        self.assertIn("SetDepressedColor(Color(255, 255, 255, 255)", menu)
        self.assertIn("SetColor(Color(255, 255, 255, 255))", menu)
        stock_names = (
            "Barney", "Cleansuit", "Gina", "Gordon", "Otis", "Scientist", "Civ_Random",
            "SquadLeader", "DrillSgt", "Grunt", "Recruit", "Adrian", "Tower", "Op4_Random",
        )
        for name in stock_names:
            self.assertIn(f'"{name}"', menu)
        self.assertIn('"gfx/vgui/640_%s.tga"', menu)
        self.assertIn('"gearbox/gfx/vgui/640_%s.tga"', menu)
        self.assertIn('"gearbox_addon/gfx/vgui/640_%s.tga"', menu)
        self.assertIn("if (ScreenWidth >= 640)", menu)
        self.assertIn("LoadCharacterDetails(character);", menu)
        self.assertIn("ReadTgaDimensions(candidate, imageWide, imageTall)", menu)
        self.assertIn("new CTGAImage(candidate)", menu)
        self.assertIn("SetPortrait(m_pPreviewImage, imageWide, imageTall)", menu)
        self.assertIn('"classes/short_%s.txt"', menu)
        self.assertIn("void OnCursorEntered() override", menu)
        self.assertIn("m_pOwner->PreviewCharacter(m_iCharacter)", menu)
        self.assertIn("class CClassMenuCancelButton", menu)
        self.assertIn("m_pOwner->Repaint();", menu)
        self.assertIn('GetFont("Default")', menu)
        self.assertIn("Class Description not available.", menu)
        self.assertIn("const Color Op4ButtonFill(255, 170, 0, 67);", menu)
        self.assertIn('"barney", "cleansuit", "gina", "gordon", "otis", "scientist", "civ_random"', menu)
        self.assertIn('"squadleader", "drillsgt", "grunt", "recruit", "adrian", "tower", "op4_random"', menu)
        self.assertIn('L"Drill Sgt. Sharp", L"Grunt", L"Recruit", L"Cpl. Shephard", L"Pvt. Tower"', menu)
        self.assertIn("*read == L'\\r'", menu)
        self.assertIn("Color(0, 0, 0, 155)", menu)
        scheme = (ROOT / "bhl-op4/gamedir/ui/resource/ClientScheme.res").read_text()
        self.assertNotIn("Hemi Head", scheme)
        self.assertIn('"CTFMenuTitle"', scheme)
        self.assertIn('"name" "Arial" "tall" "23"', scheme)
        self.assertIn('"CTFMenuBriefing"', scheme)
        self.assertIn('"name" "Arial" "tall" "14"', scheme)

    def test_ctf_welcome_precedes_team_and_character_menus(self):
        viewport = (ROOT / "bhl-op4/src/game/client/vgui/client_viewport.cpp").read_text()
        motd_case = viewport.split("case MENU_MOTD:", 1)[1].split("case MENU_HTML_MOTD:", 1)[0]
        html_case = viewport.split("case MENU_HTML_MOTD:", 1)[1].split("case MENU_CLASSHELP:", 1)[0]
        team_case = viewport.split("case MENU_TEAM:", 1)[1].split("case MENU_CLASS:", 1)[0]
        class_case = viewport.split("case MENU_CLASS:", 1)[1].split("case MENU_MOTD:", 1)[0]
        self.assertIn("HideAllVGUIMenu();", motd_case)
        self.assertIn("HideAllVGUIMenu();", html_case)
        self.assertIn("if (!m_pMOTD->IsVisible())", team_case)
        self.assertIn("if (!m_pMOTD->IsVisible())", class_case)
        motd = (ROOT / "bhl-op4/src/game/client/vgui/client_motd.cpp").read_text()
        self.assertIn('gEngfuncs.pfnServerCmd("endmotd")', motd)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("apply_motd_before_ctf_menus(out, prov)", generator)
        self.assertIn("op4-welcome-before-ctf-join-menus", generator)

    def test_multiplayer_match_timer_waits_for_authoritative_sync(self):
        timer = (ROOT / "bhl-op4/src/game/client/hud/timer.cpp").read_text()
        time_left = timer.split("case 1: // multiplayer time left", 1)[1].split("case 2:", 1)[0]
        self.assertIn("gEngfuncs.GetMaxClients() > 1 && currentTime > 0", time_left)
        self.assertNotIn("gEngfuncs.GetMaxClients() <= 1", time_left)
        self.assertNotIn("m_bDelayTimeleftReading", time_left)
        self.assertIn("m_flSynced || m_bTimerMessageValid", time_left)
        self.assertNotIn("pMpTimelimit", time_left)
        self.assertIn("case 1: // multiplayer time left", timer)
        next_map = timer.split("// Draw next map", 1)[1].split("// Draw custom timers", 1)[0]
        self.assertIn("gEngfuncs.GetMaxClients() > 1", next_map)
        remote_sync = timer.split("void CHudTimer::SyncTimerRemote", 1)[1]
        rules_ready = remote_sync.split("// Parse rules", 1)[0]
        self.assertNotIn("m_flSynced = true;", rules_ready)
        timeleft_reading = remote_sync.split('"mp_timeleft"', 1)[1].split("// Get AG version", 1)[0]
        self.assertIn("m_flSynced = true;", timeleft_reading)
        local_sync = timer.split("void CHudTimer::SyncTimerLocal", 1)[1].split(
            "void CHudTimer::SyncTimerRemote", 1)[0]
        self.assertIn("if (!m_flSynced || m_flEndTime <= 0)", local_sync)
        remote_rules = remote_sync.split('"mp_timeleft"', 1)[0]
        self.assertIn("if (!m_flSynced || m_flEndTime <= 0)", remote_rules)
        self.assertIn("else if (!m_flSynced)", remote_rules)
        self.assertIn("mp_timeleft", timer)
        self.assertIn("if (bDisconnected)", timer)
        disconnect_reset = timer.split("if (m_bWasMultiplayer && !bMultiplayer)", 1)[1].split("if (bMultiplayer != m_bWasMultiplayer)", 1)[0]
        self.assertIn("ResetMultiplayerSession();", disconnect_reset)
        reset = timer.split("void CHudTimer::ResetMultiplayerSession()", 1)[1].split("void CHudTimer::SyncTimer(", 1)[0]
        for stale_state in ("m_flSynced = false;", "m_flEndTime = 0;", "m_flEffectiveTime = 0;", "m_szNextmap[0] = 0;", "m_eAgVersion = SV_AG_UNKNOWN;"):
            self.assertIn(stale_state, reset)
        self.assertIn("NetCloseSocket(g_timerSocket);", reset)
        self.assertIn("if (bMultiplayer && m_flNextSyncTime <= flTime)", timer)
        timer_message = timer.split("int CHudTimer::MsgFunc_Timer", 1)[1].split("int CHudTimer::", 1)[0]
        self.assertIn("gEngfuncs.GetMaxClients() <= 1", timer_message)
        self.assertIn("m_bTimerMessageValid = true;", timer_message)
        self.assertIn("if (timelimit <= 0)", timer_message)
        self.assertIn("m_bTimerMessageValid = false;", timer_message)
        resync = timer.split("void CHudTimer::DoResync(void)", 1)[1].split(
            "void CHudTimer::ResetMultiplayerSession()", 1)[0]
        for cleared in ("m_flSynced = false;", "m_bTimerMessageValid = false;",
                        "m_flEndTime = 0;", "m_flEffectiveTime = 0;",
                        "NetCloseSocket(g_timerSocket);"):
            self.assertIn(cleared, resync)
        self.assertIn("m_bTimerMessageValid = false;", reset)
        self.assertIn("m_bTimerMessageValid = false;", timer.split("void CHudTimer::VidInit", 1)[1].split("void CHudTimer::Think", 1)[0])
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("op4-multiplayer-timer-sync", generator)
        self.assertIn("op4-multiplayer-timer-sync.patch", generator)
        self.assertIn("m_bWasMultiplayer && !bMultiplayer", generator)
        integration_server = (ROOT / "integration/op4_server/sr_server.cpp").read_text()
        integration_header = (ROOT / "integration/op4_server/sr_server.h").read_text()
        prepare = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        for text in ("gmsgTimer", "SR_Server_MatchTimer_StartFrame",
                     "WRITE_LONG(timelimit)", "WRITE_LONG(effectiveTime)",
                     "remaining = limit - gpGlobals->time"):
            self.assertIn(text, integration_server)
        self.assertIn("SR_Server_MatchTimer_StartFrame();", integration_header)
        self.assertIn("SR_Server_MatchTimer_StartFrame();", prepare)
        self.assertIn('REG_USER_MSG("Timer", 8)', prepare)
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
        self.assertIn("RunTimer_ResetIfLastClientLeaves(pEntity);", disconnect)
        reset_helper = client.split("static void RunTimer_ResetIfLastClientLeaves", 1)[1].split("extern int g_teamplay", 1)[0]
        self.assertLess(reset_helper.index("player->edict() != leaving"), reset_helper.index("g_runTimerSeconds = 0.0;"))
        for reset in ("g_runTimerSeconds = 0.0;", "g_runTimerRunning = false;", "g_runTimerStarted = false;", "g_runTimerAutoStartUsed = false;", "g_runTimerLastMap[0] = 0;"):
            self.assertIn(reset, reset_helper)
        timer = (ROOT / "bhl-op4/src/game/client/hud/timer.cpp").read_text()
        self.assertIn("const bool bDisconnected = !levelName || !levelName[0];", timer)
        self.assertIn("if (m_bWasMultiplayer && !bMultiplayer)", timer)
        self.assertIn("m_flEndTime = 0;", timer)
        self.assertIn("op4-run-timer-clear-on-last-client-disconnect", (ROOT / "merge/bhl_base.py").read_text())

    def test_about_includes_project_version_and_plain_author_name(self):
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        code = (ROOT / "bhl-op4/src/game/client/gameui/options/options_about.cpp").read_text()
        self.assertIn('"labelText" "#BHL_AdvOptions_About_MadeBy"', resource)
        self.assertIn('"labelText" "#BHL_AdvOptions_About_Homepage"', resource)
        self.assertIn('"labelText" "#BHL_AdvOptions_About_Issues"', resource)
        self.assertNotIn('BHL_AUTHOR_URL', code)
        self.assertIn('m_pMadeByLabel = new vgui2::Label', code)
        self.assertIn('BHL_ISSUES_URL', code)
        self.assertIn('LF_VERSION "1.0.0"', (ROOT / "bhl-op4/src/common/appversion.h.in").read_text())
        overlay = (ROOT / "merge/overrides/advanced-options/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        self.assertEqual(resource, overlay)
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn('DEFAULT_VERSION = "1.0.0"', package)
        cmake = (ROOT / "bhl-op4/CMakeLists.txt").read_text()
        self.assertIn('BHL_REPO_VERSION_MINOR 0', cmake)
        self.assertIn('BHL_REPO_VERSION_PATCH 0', cmake)
        workflow = (ROOT / ".github/workflows/windows-msvc.yml").read_text()
        self.assertIn('--version "$env:PACKAGE_VERSION"', workflow)
        self.assertIn('--version "$PACKAGE_VERSION"', workflow)
        self.assertIn('name: lambda-fix-windows-${{ inputs.package_version }}', workflow)
        self.assertIn('Publish Windows package as a GitHub prerelease', workflow)

    def test_windows_package_accepts_semver_release_and_prerelease_versions(self):
        self.assertIsNotNone(VERSION_PATTERN.fullmatch("1.0.0"))
        self.assertIsNotNone(VERSION_PATTERN.fullmatch("1.0.0-beta.1"))
        self.assertIsNotNone(VERSION_PATTERN.fullmatch("1.0.0-rc.1"))
        self.assertIsNotNone(VERSION_PATTERN.fullmatch("0.5.0-beta-t2"))
        self.assertIsNone(VERSION_PATTERN.fullmatch("1.0"))

    def test_about_version_tracks_configured_release_not_archived_builds(self):
        checker = (ROOT / "tools/check_about_version.py").read_text()
        self.assertIn('package_script = ROOT / "tools/package_op4_current_windows.py"', checker)
        self.assertIn('DEFAULT_VERSION = "1.0.0"', (ROOT / "tools/package_op4_current_windows.py").read_text())
        self.assertIn('LF_VERSION "1.0.0"', (ROOT / "bhl-op4/src/common/appversion.h.in").read_text())

    def test_advanced_options_dialog_is_reused_after_close(self):
        dialog_path = ROOT / "bhl-op4/src/game/client/gameui/options/adv_options_dialog.cpp"
        overlay_path = ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/adv_options_dialog.cpp"
        dialog = dialog_path.read_text()
        self.assertEqual(dialog, overlay_path.read_text())
        self.assertIn("SetVisible(false);", dialog)
        header = ROOT / "bhl-op4/src/game/client/gameui/options/adv_options_dialog.h"
        header_overlay = ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/adv_options_dialog.h"
        self.assertEqual(header.read_text(), header_overlay.read_text())
        self.assertNotIn("SetDeleteSelfOnClose(true)", dialog)
        activate = dialog.split("void CAdvOptionsDialog::Activate()", 1)[1].split(
            "void CAdvOptionsDialog::OnCommand", 1)[0]
        self.assertIn("if (!IsVisible())", activate)
        self.assertIn("GetPropertySheet()->ResetAllData();", activate)
        self.assertIn("BaseClass::Activate();", activate)
        self.assertIn("GetPropertySheet()->GetActivePage()", activate)
        self.assertIn("page->EnsureLoaded();", activate)

    def test_advanced_options_apply_requires_pending_option_changes(self):
        dialog_path = ROOT / "bhl-op4/src/game/client/gameui/options/adv_options_dialog.cpp"
        overlay_path = ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/adv_options_dialog.cpp"
        dialog = dialog_path.read_text()
        self.assertEqual(dialog, overlay_path.read_text())
        header = (ROOT / "bhl-op4/src/game/client/gameui/options/adv_options_dialog.h").read_text()
        header_overlay = (ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/adv_options_dialog.h").read_text()
        self.assertEqual(header, header_overlay)

        constructor = dialog.split("CAdvOptionsDialog::CAdvOptionsDialog", 1)[1].split(
            "bool CAdvOptionsDialog::PreloadNextPage", 1)[0]
        self.assertIn("EnableApplyButton(false);", constructor)
        self.assertIn("AddApplySignalTargets(m_pContent, m_pApplySignalTarget);", dialog)
        self.assertIn("panel->AddActionSignalTarget(signalTarget);", dialog)

        activate = dialog.split("void CAdvOptionsDialog::Activate()", 1)[1].split(
            "void CAdvOptionsDialog::MarkApplyButtonDirty()", 1)[0]
        self.assertIn("if (!IsVisible())", activate)
        self.assertIn("GetPropertySheet()->ResetAllData();", activate)
        self.assertIn("EnableApplyButton(false);", activate)

        for handler in ("OnTextChanged", "OnCvarTextChanged", "OnCheckButtonChecked",
                        "OnSliderMoved", "OnColorPicked", "OnItemSelected",
                        "OnMenuItemSelected"):
            self.assertIn(f"void CAdvOptionsDialog::{handler}(KeyValues *)", dialog)
            self.assertIn(f'MESSAGE_FUNC_PARAMS({handler},', header)

        commands = dialog.split("void CAdvOptionsDialog::OnCommand", 1)[1]
        self.assertIn('if (!stricmp(command, "pickcolor"))', commands)
        apply_command = commands.split('if (apply)', 1)[1].split("return;", 1)[0]
        self.assertIn('BaseClass::OnCommand("Apply");', apply_command)
        self.assertIn("EnableApplyButton(false);", apply_command)
        self.assertIn("if (reset)", commands)

    def test_advanced_options_creates_page_content_only_when_selected(self):
        dialog_path = ROOT / "bhl-op4/src/game/client/gameui/options/adv_options_dialog.cpp"
        overlay_path = ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/adv_options_dialog.cpp"
        dialog = dialog_path.read_text()
        self.assertEqual(dialog, overlay_path.read_text())
        self.assertEqual(dialog.count("new CDeferredAdvOptionsPage("), 6)
        self.assertEqual(dialog.count("AddPage(m_pDeferredPages["), 6)
        lazy_page = dialog.split("class CDeferredAdvOptionsPage", 1)[1].split(
            "CON_COMMAND(gameui_cl_open_adv_options", 1)[0]
        self.assertIn("if (m_pContent)", lazy_page)
        self.assertIn("new CGeneralSubOptions(this)", lazy_page)
        self.assertIn("new CHudSubOptionsRoot(this)", lazy_page)
        self.assertIn("new CMultiplayerSubOptionsRoot(this)", lazy_page)
        self.assertIn("if (IsVisible())", lazy_page)
        self.assertIn("EnsureLoaded();", lazy_page)
        self.assertIn("void ResetContent()", lazy_page)
        self.assertIn("void ApplyContentChanges()", lazy_page)
        self.assertIn("static_cast<CHudSubOptionsRoot *>(m_pContent)->ResetAllData();", lazy_page)
        self.assertIn("static_cast<CMultiplayerSubOptionsRoot *>(m_pContent)->ApplyChanges();", lazy_page)
        warm = dialog.split("bool CAdvOptionsDialog::PreloadNextPage()", 1)[1].split(
            "void CAdvOptionsDialog::Activate()", 1)[0]
        self.assertIn("page->EnsureLoaded()", warm)
        self.assertIn("return true;", warm)
        viewport = (ROOT / "bhl-op4/src/game/client/gameui/gameui_viewport.cpp").read_text()
        viewport_overlay = (ROOT / "merge/overrides/advanced-options/src/game/client/gameui/gameui_viewport.cpp").read_text()
        self.assertEqual(viewport, viewport_overlay)
        self.assertIn("gHUD.GetFrameCount() + 2", viewport)
        self.assertIn("frame >= m_iNextOptionsPreloadFrame", viewport)
        self.assertIn("!optionsDialogVisible", viewport)
        self.assertIn("m_iNextOptionsPreloadFrame = frame + 4;", viewport)

    def test_fullscreen_gameui_viewport_is_transparent_over_game_background(self):
        viewport_path = ROOT / "bhl-op4/src/game/client/gameui/gameui_viewport.cpp"
        viewport = viewport_path.read_text()
        overlay = (ROOT / "merge/overrides/advanced-options/src/game/client/gameui/gameui_viewport.cpp").read_text()
        self.assertEqual(viewport, overlay)
        constructor = viewport.split("CGameUIViewport::CGameUIViewport()", 1)[1].split(
            "CGameUIViewport::~CGameUIViewport()", 1)[0]
        self.assertIn("SetPaintBackgroundEnabled(false);", constructor)
        self.assertIn("SetPaintBorderEnabled(false);", constructor)

    def test_advanced_cvar_combo_handles_invalid_values_and_missing_selection(self):
        source = (ROOT / "bhl-op4/src/game/client/gameui/options/cvar_combo_box.cpp").read_text()
        override = (ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/cvar_combo_box.cpp").read_text()
        self.assertEqual(source, override)
        reset = source.split("void CCVarComboBox::ResetData()", 1)[1].split(
            "void CCVarComboBox::ApplyChanges()", 1)[0]
        self.assertIn("if (!m_pCvar)", reset)
        self.assertIn("if (itemCount <= 0)", reset)
        self.assertIn("int selectedItem = 0;", reset)
        self.assertIn("ActivateItem(selectedItem);", reset)
        self.assertIn("std::atoi(pUserData->GetString(\"value\", \"\")) == currentValue", reset)
        apply = source.split("void CCVarComboBox::ApplyChanges()", 1)[1]
        self.assertIn("if (!m_pCvar)", apply)
        self.assertIn("KeyValues *pUserData = GetActiveItemUserData();", apply)
        self.assertIn("if (!pUserData)", apply)
        self.assertIn('pUserData->GetString("value")', apply)
        self.assertIn("if (!value || !value[0])", apply)
        self.assertIn("gEngfuncs.Cvar_Set(m_pCvar->name, value);", apply)
        self.assertNotIn("pfnClientCmd(cmd)", apply)
        self.assertIn('advanced-options-combobox-null-safe-apply',
                      (ROOT / "merge/bhl_base.py").read_text())

    def test_color_button_is_bounded_inside_its_preview_control(self):
        source = (ROOT / "bhl-op4/src/game/client/gameui/options/cvar_color.cpp").read_text()
        overlay = (ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/cvar_color.cpp").read_text()
        self.assertEqual(source, overlay)
        apply_scheme = source.split("void CCvarColor::ApplySchemeSettings", 1)[1].split(
            "void CCvarColor::OnCommand", 1)[0]
        self.assertIn("SetSize(128, TALL);", apply_scheme)
        self.assertIn("m_pBtn->SetBounds(52, 0, GetWide() - 52, TALL);", apply_scheme)
        self.assertNotIn("m_pBtn->SetPos(52, 0);", apply_scheme)

    def test_color_picker_has_room_for_all_controls_and_bottom_actions(self):
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/ColorPicker.res").read_text()
        overlay = (ROOT / "merge/overrides/advanced-options/gamedir/ui/resource/options/ColorPicker.res").read_text()
        self.assertEqual(resource, overlay)
        self.assertIn('"tall"\t\t"320"', resource)
        root = resource.split('"ColorPicker"', 1)[1].split("}", 1)[0]
        self.assertIn('"xpos"\t\t"0"', root)
        self.assertIn('"ypos"\t\t"0"', root)
        self.assertNotIn('"xpos"\t\t"283"', root)
        rgb = resource.split('"RgbText"', 1)[1].split("}", 1)[0]
        self.assertIn('"fieldName"\t\t"RgbText"', rgb)
        self.assertIn('"ypos"\t\t"246"', resource)
        for action in ("OkBtn", "CancelBtn"):
            section = resource.split(f'"{action}"', 1)[1].split("}", 1)[0]
            self.assertIn('"ypos"\t\t"280"', section)

    def test_color_picker_is_one_lazy_shared_window(self):
        source_path = ROOT / "bhl-op4/src/game/client/gameui/options/cvar_color.cpp"
        overlay_path = ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/cvar_color.cpp"
        source = source_path.read_text()
        self.assertEqual(source, overlay_path.read_text())
        constructor = source.split("CCvarColor::CCvarColor(", 1)[1].split(
            "void CCvarColor::ApplySchemeSettings", 1)[0]
        self.assertNotIn("new CColorPicker", constructor)
        command = source.split("void CCvarColor::OnCommand", 1)[1].split(
            "void CCvarColor::ResetData", 1)[0]
        self.assertIn("OpenColorPicker(this, m_pszColorTitle, m_NewColor.GetRawColor())", command)
        viewport_path = ROOT / "bhl-op4/src/game/client/gameui/gameui_viewport.cpp"
        viewport_overlay = ROOT / "merge/overrides/advanced-options/src/game/client/gameui/gameui_viewport.cpp"
        viewport = viewport_path.read_text()
        self.assertEqual(viewport, viewport_overlay.read_text())
        self.assertIn("if (!m_hColorPicker.Get())", viewport)
        self.assertIn('new CColorPicker(this, "SharedColorPicker", title ? title : "")', viewport)
        self.assertIn("!optionsDialog->IsVisible()", viewport)
        self.assertIn("colorControl->SetPickedColor", viewport)
        self.assertIn("if (!optionsDialogVisible && m_hColorPicker.Get()", viewport)
        viewport_header = (ROOT / "bhl-op4/src/game/client/gameui/gameui_viewport.h").read_text()
        self.assertIn("vgui2::DHANDLE<CColorPicker> m_hColorPicker", viewport_header)
        self.assertIn("vgui2::DHANDLE<CCvarColor> m_hActiveColorControl", viewport_header)

    def test_color_picker_is_a_screen_centered_viewport_popup(self):
        source = (ROOT / "bhl-op4/src/game/client/gameui/options/color_picker.cpp").read_text()
        activate = source.split("void CColorPicker::Activate()", 1)[1].split(
            "void CColorPicker::OnCommand", 1)[0]
        self.assertIn("MoveToCenterOfScreen();", activate)
        self.assertNotIn("parent->GetSize", activate)
        viewport = (ROOT / "bhl-op4/src/game/client/gameui/gameui_viewport.cpp").read_text()
        self.assertIn('new CColorPicker(this, "SharedColorPicker"', viewport)
        self.assertIn("void CGameUIViewport::UpdateViewportBounds()", viewport)
        self.assertIn("SetBounds(0, 0, wide, tall);", viewport)
        self.assertIn("UpdateViewportBounds();", viewport)
        self.assertNotIn('new CColorPicker(optionsDialog,', viewport)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("color-picker-viewport-popup-centering", generator)
        self.assertIn("full-screen GameUI viewport", generator)

    def test_color_picker_enforces_full_frame_and_child_bounds(self):
        source_path = ROOT / "bhl-op4/src/game/client/gameui/options/color_picker.cpp"
        overlay_path = ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/color_picker.cpp"
        source = source_path.read_text()
        self.assertEqual(source, overlay_path.read_text())
        layout = source.split("LoadControlSettings(VGUI2_ROOT_DIR \"resource/options/ColorPicker.res\");", 1)[1].split(
            "InvalidateLayout();", 1)[0]
        self.assertIn("SetBounds(0, 0, 480, 320);", layout)
        for bounds in (
            "m_pPickerPanel->SetBounds(148, 28, 320, 180);",
            "m_pBarPanel->SetBounds(148, 208, 320, 20);",
            "m_pPreviewPanel->SetBounds(20, 38, 118, 160);",
            "m_pRgbTextPanel->SetBounds(20, 246, 118, 24);",
            "m_pOkButton->SetBounds(306, 280, 72, 24);",
            "m_pCancelButton->SetBounds(386, 280, 72, 24);",
        ):
            with self.subTest(bounds=bounds):
                self.assertIn(bounds, layout)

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
        self.assertIn('opfor_server = (evidence_dir / "opfor.dll")', package)
        self.assertIn('files["gearbox_addon/dlls/opfor.dll"] = opfor_server', package)
        self.assertIn('refusing to package the generic BHL hl.dll as opfor.dll', package)
        self.assertIn('--opfor-server', (ROOT / "tools/record_msvc_package_evidence.py").read_text())
        self.assertIn('map:_monsters` entry remains unresolved', package)
        self.assertIn('option_resources.glob("*.res")', package)
        self.assertIn('lambda-fix_english.utf8.txt', package)
        self.assertIn('lambda-fix_russian.utf8.txt', package)
        self.assertIn('legacy_file = language_file.replace(".utf8.txt", ".txt")', package)
        self.assertIn('legacy_localization_bytes(language_path)', package)

    def test_ctf_hud_reset_clears_old_session_flag_state(self):
        source = (ROOT / "bhl-op4/src/game/client/hud/ag/ag_ctf.cpp").read_text()
        reset = source.split("void AgHudCTF::Reset(void)", 1)[1].split(
            "void AgHudCTF::Draw", 1)[0]
        self.assertIn("InitHudData();", reset)
        self.assertIn("g_iPlayerFlag1 = 0;", reset)
        self.assertIn("g_iPlayerFlag2 = 0;", reset)
        self.assertIn("m_iFlags &= ~HUD_ACTIVE;", reset)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("op4-ctf-hud-reset-map-session-state", generator)

    def test_ctf_team_spawns_are_randomized_and_support_unassigned_lobby_players(self):
        source = (ROOT / "bhl-op4/src/game/server/player.cpp").read_text()
        selector = source.split("edict_t* EntSelectSpawnPoint(CBasePlayer* pPlayer)", 1)[1]
        helper = source.split("static CBaseEntity *FindCTFSpawnPoint", 1)[1].split(
            "edict_t* EntSelectSpawnPoint(", 1)[0]
        self.assertIn('FindCTFSpawnPoint(pPlayer, "ctfs1")', selector)
        self.assertIn('FindCTFSpawnPoint(pPlayer, "ctfs2")', selector)
        self.assertIn('FindCTFSpawnPoint(pPlayer, "ctfs0")', selector)
        self.assertIn("pPlayer->m_iTeamNum == CTFTeam::None", selector)
        self.assertIn("RANDOM_LONG(0, count - 1)", helper)
        self.assertIn("IsSpawnPointValid(pPlayer, spot) == SpawnPointValidity::Valid", helper)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("op4-ctf-team-spawn-selection", generator)
        self.assertIn("const int offset = RANDOM_LONG(0, count - 1)", generator)

    def test_ctf_character_menu_loads_stock_gearbox_portraits(self):
        menu = (ROOT / "bhl-op4/src/game/client/vgui/class_menu.cpp").read_text()
        header = (ROOT / "bhl-op4/src/game/client/vgui/class_menu.h").read_text()
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        generator = (ROOT / "merge/bhl_base.py").read_text()
        portraits = (
            "Barney", "Cleansuit", "Gina", "Gordon", "Otis", "Scientist", "Civ_Random",
            "SquadLeader", "DrillSgt", "Grunt", "Recruit", "Adrian", "Tower", "Op4_Random",
        )
        for name in portraits:
            self.assertIn(f'"{name}"', menu)
        self.assertIn('"gfx/vgui/640_%s.tga"', menu)
        self.assertIn('"gearbox/gfx/vgui/640_%s.tga"', menu)
        self.assertIn("if (ScreenWidth >= 640)", menu)
        self.assertIn("for (const char *candidate : imagePath)", menu)
        self.assertIn("new CTGAImage(candidate)", menu)
        self.assertIn("SetPortrait(m_pPreviewImage, imageWide, imageTall)", menu)
        self.assertIn("class CPortraitPanel : public vgui2::Panel", menu)
        self.assertIn("m_pImage->Paint();", menu)
        self.assertNotIn("#include <vgui_controls/ImagePanel.h>", menu)
        self.assertNotIn("m_pPortraitPanels[i]->SetImage", menu)
        self.assertIn("delete m_pPreviewImage;", menu)
        self.assertIn("CTGAImage *m_pPreviewImage", header)
        image = (ROOT / "bhl-op4/src/game/client/vgui/tga_image.cpp").read_text()
        self.assertIn("CreateNewTextureID(true)", image)
        self.assertIn("DrawSetTextureFile(m_iTextureID, pFilePath, true, true)", image)
        self.assertIn('if name.startswith("gearbox_addon/ui/gfx/ctf/")', package)
        self.assertNotIn('files[f"gearbox_addon/ui/gfx/ctf/{portrait.name}"]', package)
        self.assertNotIn("apply_ctf_character_portraits", generator)

    def test_about_builtin_fallback_uses_lambda_fix_branding(self):
        fallback = (ROOT / "bhl-op4/src/game/client/client_vgui.cpp").read_text()
        self.assertIn('{"BHL_AdvOptions_About_BHL", L"Lambda-fix"}', fallback)

    def test_more_options_sound_row_is_packaged_from_current_layout(self):
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/MoreSubOptions.res").read_text()
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn('"fieldName" "KillSnd"', resource)
        self.assertIn('"fieldName" "KillSndLabel"', resource)
        self.assertIn('option_resources.glob("*.res")', package)
        self.assertIn('resource.name', package)

    def test_ctf_menu_opens_from_authoritative_team_protocol_messages(self):
        viewport = (ROOT / "bhl-op4/src/game/client/vgui/client_viewport.cpp").read_text()
        self.assertIn('strcmp(teamName, "#CTFTeam_BM")', viewport)
        self.assertIn('strcmp(teamName, "#CTFTeam_OF")', viewport)
        self.assertIn('ShowVGUIMenu(MENU_TEAM);', viewport)
        self.assertIn('m_pClassMenu->Activate(m_iMenuTeam);', viewport)
        self.assertIn('!m_pTeamMenu->IsVisible()', viewport)
        self.assertIn('if (m_iMenuTeam >= 1 && m_iMenuTeam <= 2 && m_pClassMenu)', viewport)
        overlay = (ROOT / "merge/overrides/advanced-options/src/game/client/vgui/client_viewport.cpp").read_text()
        self.assertEqual(viewport, overlay)

    def test_advanced_apply_is_reenabled_by_changes_and_persists_after_ok_or_apply(self):
        dialog_path = ROOT / "bhl-op4/src/game/client/gameui/options/adv_options_dialog.cpp"
        dialog = dialog_path.read_text()
        dirty_handler = dialog.split("void CAdvOptionsDialog::MarkApplyButtonDirty()", 1)[1].split(
            "void CAdvOptionsDialog::OnTextChanged", 1)[0]
        self.assertIn("EnableApplyButton(true);", dirty_handler)
        commands = dialog.split("void CAdvOptionsDialog::OnCommand", 1)[1]
        self.assertIn('!stricmp(command, "Apply")', commands)
        self.assertIn('!stricmp(command, "OK")', commands)
        self.assertGreaterEqual(commands.count("gHUD.CallOnNextFrame"), 2)
        self.assertIn("SaveAdvancedSettings();", commands)
        self.assertIn("bhlcfg::Save();", commands)
        self.assertIn("EnableApplyButton(false);", commands)
        overlay = (ROOT / "merge/overrides/advanced-options/src/game/client/gameui/options/adv_options_dialog.cpp").read_text()
        self.assertEqual(dialog, overlay)

    def test_color_picker_selector_does_not_depend_on_optional_tga_assets(self):
        marker = (ROOT / "bhl-op4/src/game/client/gameui/options/colorpicker/sel_circle_panel.cpp").read_text()
        self.assertIn("surface->DrawLine", marker)
        self.assertIn("Contrasting rings stay visible", marker)
        self.assertNotIn('DrawSetTextureFile(m_sBgTexture', marker)
        self.assertNotIn('DrawSetTextureFile(m_sFgTexture', marker)

    def test_windows_package_overrides_every_current_advanced_options_layout(self):
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        for name in ("ColorPicker.res", "ChatSubOptions.res", "ScoreboardSubOptions.res",
                     "ModelSubOptions.res", "CrosshairSubOptions.res"):
            self.assertTrue((ROOT / "bhl-op4/gamedir/ui/resource/options" / name).is_file())
        self.assertIn('option_resources.glob("*.res")', package)

    def test_team_menu_briefing_path_handles_dots_and_bounds(self):
        menu = (ROOT / "bhl-op4/src/game/client/vgui/team_menu.cpp").read_text()
        update = menu.split("// Set the Map Title", 1)[1].split("void CTeamMenu::Activate()", 1)[0]
        self.assertIn("strrchr(sz, '/')", update)
        self.assertIn("strrchr(sz, '\\\\')", update)
        self.assertIn("extension > slash", update)
        self.assertNotIn("ch = strchr(sz, '.')", update)
        self.assertIn('strlen(sz) + sizeof(".txt") <= sizeof(sz)', update)
        self.assertIn("team-menu-map-briefing-path-bounds", (ROOT / "merge/bhl_base.py").read_text())

    def test_op4_prediction_guards_ammo_and_weapon_indices(self):
        source = (ROOT / "bhl-op4/src/game/client/op4/hl/hl_weapons.cpp").read_text()
        self.assertIn("m_iPrimaryAmmoType < MAX_AMMO_SLOTS", source)
        self.assertIn("m_iSecondaryAmmoType < MAX_AMMO_SLOTS", source)
        self.assertIn("player.m_pActiveItem = pWeapon;", source)
        self.assertIn("if (player.m_pActiveItem && player.m_pActiveItem->m_iId == WEAPON_RPG)", source)
        self.assertIn("cmd->weaponselect < MAX_WEAPONS", source)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        for rule in ("op4-prediction-ammo-input-bounds", "op4-prediction-active-weapon-guard",
                     "op4-prediction-weaponselect-bounds", "op4-prediction-ammo-output-bounds"):
            self.assertIn(rule, generator)

    def test_ctf_init_hud_opens_team_selection_for_unassigned_players(self):
        source = (ROOT / "bhl-op4/src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp").read_text()
        init_hud = source.split("void CHalfLifeCTFplay::InitHUD", 1)[1].split(
            "\nvoid CHalfLifeCTFplay::", 1)[0]
        self.assertIn("m_iTeamNum == CTFTeam::None", init_hud)
        self.assertIn("m_iCurrentMenu = MENU_TEAM;", init_hud)
        self.assertIn("pPlayer->Player_Menu();", init_hud)
        self.assertIn("ctf-init-hud-unassigned-player-menu-fallback", (ROOT / "merge/bhl_base.py").read_text())

    def test_windows_msvc_workflow_builds_and_packages_the_full_op4_server(self):
        workflow = (ROOT / ".github/workflows/windows-msvc.yml").read_text()
        self.assertIn("tools/prepare_op4_msvc_server.py --out build/op4-msvc", workflow)
        self.assertIn("/t:hldll /p:Configuration=Release /p:Platform=Win32", workflow)
        self.assertIn("build-msvc/full-op4-server/opfor.dll", workflow)
        self.assertIn("--opfor-server build-msvc/full-op4-server/opfor.dll", workflow)

    def test_full_op4_server_workflow_tracks_the_dispatched_branch(self):
        workflow = (ROOT / ".github/workflows/windows-op4-server.yml").read_text()
        self.assertIn("ref: ${{ github.ref }}", workflow)
        self.assertIn("$branch = $env:GITHUB_REF_NAME", workflow)
        self.assertNotIn("arena/4b36a45d-lambda-fix", workflow)

    def test_publication_workflows_do_not_pin_the_retired_branch(self):
        workflow_paths = (
            ".github/workflows/abi-compare.yml",
            ".github/workflows/release-msvc.yml",
            ".github/workflows/release.yml",
            ".github/workflows/windows-op4-bhl-client.yml",
            ".github/workflows/windows-op4-minimal-server.yml",
            ".github/workflows/wine-dummy-load.yml",
            ".github/workflows/wine-load-diagnose.yml",
        )
        for relative_path in workflow_paths:
            with self.subTest(workflow=relative_path):
                workflow = (ROOT / relative_path).read_text()
                self.assertNotIn("arena/4b36a45d-lambda-fix", workflow)
                self.assertIn("ref: ${{ github.ref }}", workflow)

    def test_windows_msvc_workflow_restores_an_incremental_build_cache(self):
        workflow = (ROOT / ".github/workflows/windows-msvc.yml").read_text()
        self.assertIn("actions/cache@v4", workflow)
        self.assertIn("path: build-msvc", workflow)
        self.assertIn("msvc-win32-release-", workflow)
        manifest = json.loads((ROOT / "bhl-op4/vcpkg.json").read_text())
        self.assertFalse(any(dep == "sdl2" or (isinstance(dep, dict) and dep.get("name") == "sdl2")
                             for dep in manifest["dependencies"]))
        self.assertIn("vcpkg-sdl2-x86", workflow)
        self.assertIn("--x-install-root=$env:RUNNER_TEMP/vcpkg-sdl2-x86", workflow)
        self.assertIn("$_.TrimEnd()", workflow)
        self.assertIn('build-evidence/bhl-base/mod/dlls/opfor.dll', workflow)

    def test_class_portraits_decode_tga_and_upload_rgba(self):
        source = (ROOT / "bhl-op4/src/game/client/vgui/tga_image.cpp").read_text()
        self.assertIn("DecodeTga", source)
        self.assertIn("DrawSetTextureRGBA", source)
        self.assertIn("#include <cstring>", source)
        for method in ("CTGAImage::Paint", "CTGAImage::SetPos", "CTGAImage::GetContentSize",
                       "CTGAImage::GetSize", "CTGAImage::SetSize", "CTGAImage::SetColor"):
            self.assertIn(method, source)
        self.assertIn("DrawTexturedRect(m_nX, m_nY, m_nX + m_wide, m_nY + m_tall);", source)
        self.assertEqual(source.count("{"), source.count("}"))

    def test_scoreboard_uses_original_op4_team_palette_every_update(self):
        source = (ROOT / "bhl-op4/src/game/client/vgui/score_panel.cpp").read_text()
        self.assertIn("kOp4TeamColors", source)
        self.assertIn("Color(255, 160, 0, 255)", source)
        self.assertIn("Color(0, 160, 0, 255)", source)
        self.assertGreaterEqual(source.count("SetItemFgColor"), 1)
        # Set after ModifyItem so row updates do not drop the color.
        after_modify = source.split("ModifyItem(pd.nItemID", 1)[1]
        self.assertIn("SetItemFgColor(pd.nItemID", after_modify)
        self.assertIn("local-op4-scoreboard-colors", (ROOT / "merge/bhl_base.py").read_text())

    def test_scoreboard_and_chat_match_op4_surface_colors(self):
        source = (ROOT / "bhl-op4/src/game/client/vgui/score_panel.cpp").read_text()
        self.assertIn("kOp4TextColor(255, 170, 0, 255)", source)
        self.assertIn("SetBgColor(Color(0, 0, 0, 0));", source)
        self.assertIn("m_pPlayerList->SetBgColor(Color(0, 0, 0, 0));", source)
        self.assertIn("m_pServerNameLabel->SetFgColor(kOp4TextColor);", source)
        self.assertIn("SetSectionFgColor(nTeamID, kOp4TextColor);", source)
        self.assertIn("return Color(0, 0, 0, 0);", source)
        self.assertIn("255.0f - 15.0f * remaining", source)
        self.assertIn("op4-scoreboard-surface-colors", (ROOT / "merge/bhl_base.py").read_text())
        panel_res = (ROOT / "bhl-op4/gamedir/ui/resource/ScorePanel.res").read_text()
        self.assertNotIn('"bgcolor_override" "0 0 0 255"', panel_res)
        self.assertEqual(panel_res.count('"bgcolor_override" "0 0 0 0"'), 2)
        self.assertEqual(
            panel_res,
            (ROOT / "merge/overrides/advanced-options/gamedir/ui/resource/ScorePanel.res").read_text(),
        )
        chat = (ROOT / "bhl-op4/src/game/client/hud/chat.cpp").read_text()
        self.assertIn('pfnGetCvarPointer("con_color")', chat)
        self.assertIn('"hud_saytext_time", "5"', chat)
        self.assertIn("Color(153, 204, 255, 255)", chat)
        self.assertIn("Color(255, 64, 64, 255)", chat)
        self.assertIn("Color(255, 178, 0, 255)", chat)
        self.assertIn("Color(153, 255, 153, 255)", chat)
        self.assertIn("Color(204, 204, 204, 255)", chat)
        self.assertNotIn('SetBgColor(Color(cColor.r(), cColor.g(), cColor.b(), CHAT_HISTORY_ALPHA));', chat)
        self.assertIn("g_flLastChatMessageTime", chat)
        self.assertIn("GetChatHistory()->SetBgColor(Color(0, 0, 0, bgAlpha));", chat)
        self.assertIn("if (IsMouseInputEnabled() && bgAlpha < CHAT_HISTORY_ALPHA)", chat)
        self.assertEqual(
            chat,
            (ROOT / "merge/overrides/advanced-options/src/game/client/hud/chat.cpp").read_text(),
        )
        scheme = (ROOT / "bhl-op4/gamedir/ui/resource/ChatScheme.res").read_text()
        self.assertIn('"ChatTextColor"\t\t"255 180 30 255"', scheme)
        self.assertIn('"ChatBgColor"\t\t"0 0 0 64"', scheme)
        self.assertEqual(
            scheme,
            (ROOT / "merge/overrides/advanced-options/gamedir/ui/resource/ChatScheme.res").read_text(),
        )

    def test_main_menu_tracker_scheme_and_game_menu_use_legacy_format(self):
        scheme = (ROOT / "merge/overrides/advanced-options/gamedir/resource/TrackerScheme.res").read_text()
        self.assertIn('"MenuItemVisibilityRate"\t"0.001"', scheme)
        self.assertIn('"GameMenuInset"\t\t\t"32"', scheme)
        self.assertNotIn('"ProportionalBaseWidth"', scheme)
        self.assertNotIn('"ProportionalBaseHeight"', scheme)
        packaged = (ROOT / "bhl-op4/gamedir/resource/TrackerScheme.res").read_text()
        self.assertEqual(scheme, packaged)
        menu = (ROOT / "merge/overrides/advanced-options/gamedir/resource/GameMenu.res").read_text()
        self.assertNotIn('#GameUI_MainMenu_Hint_Configuration', menu)
        self.assertNotIn('"label" "#GameUI_GameMenu_NewGame"\n\t\t"command" "OpenNewGameDialog"\n\t\t"notmulti" "1"\n\t\t"notsingle"', menu)
        self.assertIn('"16"\n\t{\n\t\t"label" "#BHL_GameMenu_AdvOptions"\n\t\t"command" "engine gameui_cl_open_adv_options"', menu)
        self.assertEqual(menu, (ROOT / "bhl-op4/gamedir/resource/GameMenu.res").read_text())
        base = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("legacy-main-menu-tracker-scheme", base)
        self.assertIn("legacy-main-menu-resource", base)
        self.assertNotIn("hl25-main-menu-tracker-scheme", base)
        self.assertNotIn("hl25-main-menu-resource", base)
        packaging = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn("gearbox_addon/resource/TrackerScheme.res", packaging)
        self.assertIn("gearbox_addon/resource/GameMenu.res", packaging)

    def test_singleplayer_sv_maxspeed_resets_after_server_join(self):
        prepare = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        self.assertIn('CVAR_SET_STRING("sv_maxspeed", "320");', prepare)
        self.assertIn('gpGlobals->deathmatch == 0 && gpGlobals->coop == 0 && gpGlobals->maxClients <= 1', prepare)

    def test_rollangle_default_is_zero(self):
        source = (ROOT / "bhl-op4/src/game/client/view.cpp").read_text()
        self.assertIn('ConVar cl_rollangle("cl_rollangle", "0"', source)

    def test_op4_server_writes_retail_compatible_save_field_widths(self):
        script = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        self.assertIn("WriteData(pTest->fieldName, pTest->fieldSize * sizeof(int), (char*)boolArray);", script)
        self.assertIn("size >= static_cast<int>(sizeof(int))", script)
        self.assertIn("DEFINE_ENTITY_FIELD(controller, FIELD_INTEGER)", script)
        self.assertIn("DEFINE_ENTITY_FIELD(blending, FIELD_INTEGER)", script)

    def test_lambda_fix_uses_its_own_config_file_and_migrates_old_one(self):
        cfg = (ROOT / "bhl-op4/src/game/client/bhlcfg.cpp").read_text()
        self.assertIn('#define BHL_CONFIG_NAME       "lambda-fix.cfg"', cfg)
        self.assertIn('#define BHL_LEGACY_CONFIG_NAME "bugfixedhl.cfg"', cfg)
        self.assertIn("MigrateLegacyConfig();", cfg)
        self.assertIn('"// Lambda-fix v"', cfg)
        self.assertIn("Lambda-fix clients", cfg)
        self.assertNotIn('"// BugfixedHL v"', cfg)
        self.assertNotIn("BugfixedHL clients", cfg)

    def test_lambda_fix_removes_updater_and_bugfixedhl_locale_names(self):
        lang = ROOT / "bhl-op4/gamedir/ui/resource/language"
        self.assertTrue((lang / "lambda-fix_english.utf8.txt").is_file())
        self.assertTrue((lang / "lambda-fix_russian.utf8.txt").is_file())
        self.assertFalse((lang / "bugfixedhl_english.utf8.txt").exists())
        self.assertFalse((lang / "bugfixedhl_russian.utf8.txt").exists())
        self.assertFalse((ROOT / "bhl-op4/gamedir/ui/resource/updater").exists())
        cmake = (ROOT / "bhl-op4/gamedir/CMakeLists.txt").read_text()
        self.assertNotIn("ui/resource/updater/", cmake)
        self.assertNotIn("bugfixedhl_", cmake)
        for rel in ("bhl-op4/gamedir/ui/resource/language/lambda-fix_english.utf8.txt",
                    "bhl-op4/gamedir/ui/resource/language/lambda-fix_russian.utf8.txt"):
            self.assertNotIn("BugfixedHL", (ROOT / rel).read_text())
        vgui = (ROOT / "bhl-op4/src/game/client/client_vgui.cpp").read_text()
        self.assertIn("resource/language/lambda-fix_%language%.txt", vgui)
        self.assertIn("resource/language/lambda-fix_english.txt", vgui)
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn('name.startswith("gearbox_addon/ui/resource/updater/")', package)
        self.assertIn('name.startswith("gearbox_addon/ui/resource/language/bugfixedhl_")', package)
        self.assertIn('name.startswith("gearbox_addon/addons/")', package)
        self.assertIn('gearbox_addon/op4weapons.cfg', package)
        self.assertIn('gearbox_addon/autoexec.cfg', package)
        self.assertIn('gearbox_addon/commandmenu_default.txt', package)
        self.assertFalse((ROOT / "bhl-op4/gamedir/addons").exists())
        self.assertFalse((ROOT / "bhl-op4/gamedir/commandmenu_default.txt").exists())
        self.assertTrue((ROOT / "bhl-op4/gamedir/titles.txt").is_file())
        self.assertTrue((ROOT / "bhl-op4/gamedir/delta.lst").is_file())

    def test_lambda_fix_branding_replaces_visible_bugfixedhl_names(self):
        for rel, forbidden in (
            ("bhl-op4/src/game/client/cdll_int.cpp", ("BugfixedHL - Unsupported game", "BugfixedHL Fatal Error")),
            ("bhl-op4/src/game/client/hud.cpp", ("BugfixedHL version", "BugfixedHL-Rebased", "BugfixedHL Error")),
            ("bhl-op4/src/common/version_info.rc.in", ("_PRODUCTNAME \"BugfixedHL-Rebased\"",)),
            ("bhl-op4/gamedir/CMakeLists.txt", ("README_BugfixedHL.md",)),
        ):
            text = (ROOT / rel).read_text()
            for item in forbidden:
                self.assertNotIn(item, text, f"{rel}: {item}")
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn('for sprite in ("ag_ctf.spr", "ag_ctf_score.spr"):', package)
        self.assertIn('gearbox_addon/sprites/{sprite}', package)


if __name__ == "__main__":
    unittest.main()
