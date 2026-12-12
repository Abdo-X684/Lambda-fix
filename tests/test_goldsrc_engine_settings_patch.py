import unittest
from pathlib import Path

from tools.patch_goldsrc_gameui import patch_taskbar_text, patch_text

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/goldsrc-engine/GameUI/OptionsDialog.cpp"
TASKBAR_FIXTURE = ROOT / "tests/fixtures/goldsrc-engine/GameUI/Taskbar.cpp"


class GoldSrcEngineSettingsPatchTests(unittest.TestCase):
    def test_game_menu_routes_settings_and_advanced_options_separately(self):
        menu = (ROOT / "bhl-op4/gamedir/resource/GameMenu.res").read_text()
        self.assertIn('"label" "#GameUI_GameMenu_Options"\n\t\t"command" "OpenOptionsDialog"', menu)
        self.assertIn('"label" "#BHL_GameMenu_AdvOptions"\n\t\t"command" "engine gameui_cl_open_adv_options"', menu)

        viewport = (ROOT / "bhl-op4/src/game/client/gameui/gameui_viewport.cpp").read_text()
        dialog = (ROOT / "bhl-op4/src/game/client/gameui/options/adv_options_dialog.cpp").read_text()
        self.assertIn("CAdvOptionsDialog *CGameUIViewport::GetOptionsDialog()", viewport)
        self.assertIn('BaseClass(pParent, "AdvOptionsDialog")', dialog)

    def test_opening_new_game_disconnects_so_escape_cannot_resume_server(self):
        source = TASKBAR_FIXTURE.read_text()
        patched = patch_taskbar_text(source)
        self.assertIn('engine->pfnClientCmd("disconnect\\n");', patched)
        self.assertLess(patched.index('engine->pfnClientCmd("disconnect\\n");'), patched.index("m_hNewGameDialog->Activate();"))
        self.assertEqual(patch_taskbar_text(patched), patched)

    def test_removes_only_the_regular_multiplayer_settings_tab(self):
        source = FIXTURE.read_text()
        patched = patch_text(source)
        self.assertNotIn('#include "OptionsSubMultiplayer.h"', patched)
        self.assertIn('#include "MultiplayerAdvancedDialog.h"', patched)
        self.assertNotIn('AddPage( new COptionsSubMultiplayer', patched)
        self.assertNotIn('"#GameUI_Multiplayer"', patched)
        self.assertIn('AddPage( new COptionsSubKeyboard', patched)
        self.assertIn('AddPage( new COptionsSubAdvanced', patched)
        # Keep the separate Multiplayer Advanced page behavior intact.
        self.assertIn('new CMultiplayerAdvancedPage', patched)


if __name__ == "__main__":
    unittest.main()
