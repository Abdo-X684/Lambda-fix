"""Static regression coverage; in-engine VGUI/sprite behavior still needs testing."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4'

class HudLocalizationTest(unittest.TestCase):
    def test_all_english_tokens_have_builtin_fallback(self):
        source = (ROOT / 'gamedir/ui/resource/language/bugfixedhl_english.utf8.txt').read_text()
        tokens = set(re.findall(r'^\s*"(BHL_[^"]+)"\s+"', source, re.M))
        client = (ROOT / 'src/game/client/client_vgui.cpp').read_text()
        fallback = set(re.findall(r'\{"(BHL_[^"]+)", L"', client))
        # Built-in fallbacks may include UI-only labels not present in the
        # dictionary currently shipped for this branch.
        self.assertLessEqual(tokens, fallback)
        self.assertIn('if (!g_pVGuiLocalize->Find(entry.name))', client)
        self.assertIn('g_pVGuiLocalize->AddString(entry.name, entry.value', client)
        self.assertLess(client.index('bugfixedhl_%language%.txt'), client.index('for (auto &entry : kEnglishFallback)'))

    def test_seven_slots_are_drawn_and_independently_resolved(self):
        ammo = (ROOT / 'src/game/client/hud/ammo.cpp').read_text()
        header = (ROOT / 'src/game/server/cdll_dll.h').read_text()
        self.assertRegex(header, r'#define MAX_WEAPON_SLOTS\s+7\b')
        self.assertIn('m_iMaxSlot = MAX_WEAPON_SLOTS - 1', ammo)
        self.assertIn('gHUD.GetSpriteIndex(bucketName)', ammo)
        self.assertIn('if (bucketSprite >= 0)', ammo)
        self.assertIn('HookCommand<&CHudAmmo::UserCmd_Slot7>("slot7")', ammo)
