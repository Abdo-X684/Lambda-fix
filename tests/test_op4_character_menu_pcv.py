"""Source checks for OP4 CTF character-menu and PCV state wiring."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1] / "bhl-op4/src/game"


class Op4CharacterMenuAndPcvTests(unittest.TestCase):
    def test_class_menu_protocol_has_registered_team_transition(self):
        client = (ROOT / "client/hud.cpp").read_text()
        viewport = (ROOT / "client/vgui/client_viewport.cpp").read_text()
        server = (ROOT / "server/op4/op4_ctf_player.cpp").read_text()
        self.assertIn('HookViewportMessage<&CClientViewport::MsgFunc_SetMenuTeam>("SetMenuTeam")', client)
        self.assertIn('gmsgSetMenuTeam = g_engfuncs.pfnRegUserMsg("SetMenuTeam", 1)',
                      (ROOT / "server/op4/op4_link_fixups.cpp").read_text())
        self.assertIn("m_pClassMenu->Activate(m_iMenuTeam);", viewport)
        class_transition = server.split("else if (m_iCurrentMenu == MENU_CLASS)", 1)[1].split(
            "void CBasePlayer::ResetMenu", 1)[0]
        self.assertLess(class_transition.index("gmsgSetMenuTeam"), class_transition.index("gmsgVGUIMenu"))

    def test_class_menu_avoids_the_viewports_10x10_startup_placeholder(self):
        menu = (ROOT / "client/vgui/class_menu.cpp").read_text()
        activate = menu.split("void CClassMenu::Activate(int teamNumber)", 1)[1].split(
            "bool CClassMenu::SlotInput", 1)[0]
        self.assertIn("int wide = ScreenWidth;", activate)
        self.assertIn("int tall = ScreenHeight;", activate)
        self.assertIn("parentWide > 10 && parentTall > 10", activate)
        self.assertIn("SetSize(wide, tall);", activate)

    def test_client_options_match_server_character_order_and_random_slot(self):
        menu = (ROOT / "client/vgui/class_menu.cpp").read_text()
        server = (ROOT / "server/op4/dlls/ctf/ctfplay_gamerules.cpp").read_text()
        menu_names = re.search(r"CHARACTER_LABELS\[2\]\[CharacterCount\] = \{(.*?)\n\};", menu, re.S)
        self.assertIsNotNone(menu_names)
        self.assertEqual(menu_names.group(1).count('"BHL_CTF_Character_'), 14)
        start = server.index("static const std::array<const char*, MaxTeamCharacters> team_chars =")
        end = server.index("\n};", start)
        characters = server[start:end]
        self.assertEqual(len(re.findall(r'"[^"]+"', characters)), 12)  # six models per team; slot 7 randomizes these
        self.assertIn("if (inp == 7)", (ROOT / "server/op4/op4_ctf_player.cpp").read_text())
        self.assertIn("RANDOM_LONG(0, 5)", (ROOT / "server/op4/op4_ctf_player.cpp").read_text())
        self.assertIn('V_snprintf(command, sizeof(command), "selectchar %d", character)', menu)

    def test_op4_pcv_uses_unsigned_weapon_31_bit_consistently(self):
        player_header = (ROOT / "server/player.h").read_text()
        weapon_header = (ROOT / "server/weapons.h").read_text()
        ctf_spawn = (ROOT / "server/op4/dlls/ctf/ctfplay_gamerules.cpp").read_text()
        pickup = (ROOT / "server/op4/dlls/ctf/CItemPortableHEVCTF.cpp").read_text()

        # PCV is the OP4 suit bit (31), represented in the authoritative
        # 64-bit player weapon mask. The 32-bit pev->weapons value is only
        # a synchronized engine mirror; do not use signed 1 << 31.
        self.assertIn("#define WEAPON_SUIT 31", weapon_header)
        self.assertIn("unsigned long long m_WeaponBits", player_header)
        self.assertIn("HasWeaponBit(WEAPON_SUIT)", player_header)
        self.assertIn("SetWeaponBit(WEAPON_SUIT)", player_header)
        self.assertIn("pPlayer->SetHasSuit(true)", ctf_spawn)
        self.assertIn("pPlayer->HasSuit()", pickup)

        singleplayer = (ROOT / "server/singleplay_gamerules.cpp").read_text()
        self.assertIn("void CHalfLifeRules ::PlayerSpawn(CBasePlayer *pPlayer)", singleplayer)
        self.assertIn("pPlayer->SetHasSuit(true);", singleplayer)
        self.assertNotIn('GiveNamedItem("item_suit")', singleplayer)

        items = (ROOT / "server/items.cpp").read_text()
        self.assertIn("LINK_ENTITY_TO_CLASS(item_vest, CItemSuit)", items)
        self.assertIn("LINK_ENTITY_TO_CLASS(item_suit, CItemSuit)", items)
        self.assertIn("pPlayer->SetHasSuit(true);", items)
        self.assertIn("pPlayer->HasSuit()", items)
        self.assertIn("PortableHEV = 1 << 3", (ROOT / "server/op4/dlls/ctf/CTFDefs.h").read_text())
        self.assertNotIn("CTFItem::PortableHEV", player_header)

        for path in (ROOT / "server").rglob("*"):
            if not path.is_file() or "reference" in path.parts:
                continue
            source = path.read_text(errors="ignore")
            self.assertNotRegex(source, r"1\\s*<<\\s*\\(?WEAPON_SUIT")
        for path in (ROOT / "client").rglob("*"):
            if not path.is_file():
                continue
            source = path.read_text(errors="ignore")
            self.assertNotRegex(source, r"1\\s*<<\\s*\\(?WEAPON_SUIT")


    def test_character_selection_uses_pending_or_authoritative_current_team(self):
        server = (ROOT / "server/op4/op4_ctf_player.cpp").read_text()
        body = server.split("bool CBasePlayer::Menu_Char_Input(int inp)", 1)[1].split(
            "\n}\n", 1)[0]
        self.assertIn("pendingTeam", body)
        self.assertIn("currentTeam", body)
        self.assertIn("selectedTeam", body)
        self.assertIn("pendingTeam <= static_cast<int>(CTFTeam::OpposingForce)", body)
        self.assertIn("selectedTeam - 1", body)
        self.assertNotIn("if (m_iNewTeamNum == CTFTeam::None)", body)

    def test_character_selection_recovers_observer_and_forces_hud_refresh(self):
        server = (ROOT / "server/op4/op4_ctf_player.cpp").read_text()
        body = server.split("bool CBasePlayer::Menu_Char_Input(int inp)", 1)[1].split(
            "\n}\n", 1)[0]
        for fragment in (
            "pev->iuser1",
            "m_afPhysicsFlags & PFLAG_OBSERVER",
            "pev->flags & FL_SPECTATOR",
            "m_iHideHUD &= ~(HIDEHUD_HEALTH | HIDEHUD_WEAPONS)",
            "m_afPhysicsFlags &= ~PFLAG_OBSERVER",
            "pev->flags &= ~FL_SPECTATOR",
            "ForceClientDllUpdate();",
        ):
            self.assertIn(fragment, body)
        self.assertIn("const bool wasSpectating", body)

    def test_class_menu_does_not_gate_opening_on_stale_local_team(self):
        menu = (ROOT / "client/vgui/class_menu.cpp").read_text()
        activate = menu.split("void CClassMenu::Activate(int teamNumber)", 1)[1].split(
            "bool CClassMenu::SlotInput", 1)[0]
        select = menu.split("void CClassMenu::SelectCharacter(int character)", 1)[1].split(
            "const char *CClassMenu::GetName", 1)[0]
        self.assertIn("hasAuthoritativeTeam", activate)
        self.assertNotIn('pfnServerCmd("cancelmenu")', activate)
        self.assertIn("ShowPanel(true);", activate)
        self.assertIn("if (character < 1 || character > CharacterCount)", select)
        self.assertNotIn("m_iTeamNumber < 1", select)


    def test_character_menu_fixes_are_kept_by_the_tree_generator(self):
        fixups = (ROOT.parents[2] / "merge/op4_fixups.py").read_text()
        override = (ROOT.parents[2] / "merge/overrides/advanced-options/src/game/client/vgui/class_menu.cpp").read_text()
        generator = (ROOT.parents[2] / "merge/bhl_base.py").read_text()
        self.assertIn("const int selectedTeam", fixups)
        self.assertIn("ForceClientDllUpdate();", fixups)
        self.assertIn("hasAuthoritativeTeam", override)
        self.assertIn("parentWide > 10 && parentTall > 10", override)
        self.assertIn("op4-ctf-character-team-fallback-hud-recovery", generator)
        self.assertIn("op4-ctf-class-menu-independent-of-local-team-cache", generator)


if __name__ == "__main__":
    unittest.main()
