"""Source checks for OP4's 64-bit weapon ownership and multiplayer HUD sync."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / "bhl-op4/src/game"
REPO = Path(__file__).resolve().parents[1]


class Op4WeaponBitsHudTests(unittest.TestCase):
    def test_player_uses_a_saved_64_bit_weapon_mask(self):
        header = (ROOT / "server/player.h").read_text()
        source = (ROOT / "server/player.cpp").read_text()
        self.assertIn("unsigned long long m_WeaponBits", header)
        self.assertIn("unsigned long long m_ClientWeaponBits", header)
        self.assertIn("void SetWeaponBit(int id)", header)
        self.assertIn("void ClearWeaponBit(int id)", header)
        self.assertIn("bool HasSuit() const { return HasWeaponBit(WEAPON_SUIT); }", header)
        self.assertIn("DEFINE_FIELD(CBasePlayer, m_WeaponBits, FIELD_INT64)", source)
        self.assertIn("m_WeaponBits = 0ULL;", source)
        self.assertIn("SyncWeaponBits();", source)

    def test_server_sends_both_mask_halves_and_resends_after_hud_reset(self):
        source = (ROOT / "server/player.cpp").read_text()
        self.assertIn("extern int gmsgWeapons;", source)
        self.assertIn("if (gmsgWeapons > 0 && m_WeaponBits != m_ClientWeaponBits)", source)
        self.assertIn("m_WeaponBits >> 32", source)
        self.assertIn("WRITE_LONG(lowerBits);", source)
        self.assertIn("WRITE_LONG(upperBits);", source)
        self.assertIn("m_ClientWeaponBits = ~m_WeaponBits;", source)
        messages = (ROOT / "server/op4/dlls/UserMessages.cpp").read_text()
        self.assertIn('gmsgWeapons = REG_USER_MSG("Weapons", 8);', messages)
        client = (ROOT / "client/op4/op4_client_prediction.cpp").read_text()
        self.assertIn("int OP4_MsgFunc_Weapons", client)
        self.assertIn("gHUD.m_iWeaponBits = lowerBits;", client)
        self.assertIn("g_bOP4WeaponBits = true;", client)

    def test_weapon_and_pcv_changes_use_the_authoritative_mask(self):
        weapons = (ROOT / "server/weapons.cpp").read_text()
        player = (ROOT / "server/player.cpp").read_text()
        items = (ROOT / "server/items.cpp").read_text()
        multiplayer = (ROOT / "server/multiplay_gamerules.cpp").read_text()
        ctf = (ROOT / "server/op4/dlls/ctf/ctfplay_gamerules.cpp").read_text()
        self.assertIn("pPlayer->SetWeaponBit(m_iId);", weapons)
        self.assertIn("ClearWeaponBit(pItem->m_iId);", player)
        self.assertIn("pPlayer->SetHasSuit(true);", items)
        self.assertIn("pPlayer->HasSuit()", items)
        self.assertIn("pPlayer->SetHasSuit(true);", multiplayer)
        self.assertIn("pPlayer->SetHasSuit(true);", ctf)
        self.assertNotRegex(weapons, r"pev->weapons\s*[|&]=\s*\(?1\s*<<")
        self.assertNotRegex(items, r"pev->weapons\s*[|&]=\s*\(?1\s*<<")
        self.assertNotRegex(player, r"pev->weapons\s*[|&]=\s*\(?1\s*<<")

    def test_generated_server_fix_is_preserved_by_the_tree_generator(self):
        generator = (REPO / "merge/bhl_base.py").read_text()
        self.assertIn("def apply_op4_weapon_bits_state", generator)
        self.assertIn("op4-player-send-weapon-mask", generator)
        self.assertIn("apply_op4_weapon_bits_state(out, prov)", generator)


if __name__ == "__main__":
    unittest.main()
