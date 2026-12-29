"""Static checks for single-player trigger visualization; no renderer exercised."""
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4'

class ShowTriggersTest(unittest.TestCase):
    def test_map_based_client_visualization_and_ui(self):
        client = (ROOT / 'src/game/client/hud.cpp').read_text()
        renderer = (ROOT / 'src/game/client/hud/map_triggers.cpp').read_text()
        tri = (ROOT / 'src/game/client/tri.cpp').read_text()
        general = (ROOT / 'src/game/client/gameui/options/options_general.cpp').read_text()
        resource = (ROOT / 'gamedir/ui/resource/options/GeneralSubOptions.res').read_text()
        cmake = (ROOT / 'src/game/client/CMakeLists.txt').read_text()
        self.assertIn('cl_show_triggers", "0", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO', client)
        self.assertIn('hud/map_triggers.cpp', cmake)
        self.assertIn('hud/map_triggers.h', tri)
        self.assertIn('HUD_DrawMapTriggers();', tri)
        self.assertIn('world = gEngfuncs.hudGetModelByIndex(1)', renderer)
        self.assertIn('world->entities', renderer)
        self.assertIn('world->submodels', renderer)
        self.assertIn('world->surfaces', renderer)
        self.assertIn('tri->SpriteTexture(white, 0)', renderer)
        self.assertIn('tri->RenderMode(kRenderTransAdd)', renderer)
        self.assertIn('tri->CullFace(TRI_NONE)', renderer)
        self.assertIn('tri->Begin(TRI_POLYGON)', renderer)
        self.assertIn('tri->Vertex3f(poly->verts[vertex][0] + trigger.origin[0]', renderer)
        self.assertIn('key == "origin"', renderer)
        self.assertIn('tri->RenderMode(kRenderNormal)', renderer)
        self.assertIn('gEngfuncs.GetMaxClients() != 1', renderer)
        self.assertIn('ShowMapTriggers", "#BHL_AdvOptions_General_ShowMapTriggers", "cl_show_triggers"', general)
        self.assertIn('"fieldName" "ShowMapTriggers"', resource)
        self.assertIn('"#BHL_AdvOptions_General_ShowMapTriggers"', resource)
        for lang in ('english', 'russian'):
            text = (ROOT.parent / 'merge/overrides/op4-ctf-menus/gamedir/ui/resource/language' / f'lambda-fix_{lang}.utf8.txt').read_text(encoding='utf-8')
            self.assertIn('BHL_AdvOptions_General_ShowMapTriggers', text)
        self.assertIn('"Show map triggers"', (ROOT.parent / 'merge/overrides/op4-ctf-menus/gamedir/ui/resource/language/lambda-fix_english.utf8.txt').read_text(encoding='utf-8'))
        self.assertIn('ShowMapTriggers', (ROOT.parent / 'merge/bhl_base.py').read_text(encoding='utf-8'))
        backup = (ROOT / 'src/game/client/settings_backup.cpp').read_text()
        self.assertIn('"cl_show_triggers",', backup)

    def test_colors_and_map_parsing(self):
        renderer = (ROOT / 'src/game/client/hud/map_triggers.cpp').read_text()
        for trigger in ('trigger_changelevel', 'trigger_hurt', 'trigger_multiple', 'trigger_once', 'trigger_push', 'trigger_teleport', 'trigger_transition', 'func_ladder'):
            self.assertIn(trigger, renderer)
        for color in ('102.0f', '178.0f', '255.0f', '79.0f', '10.0f', '147.0f', '49.0f', '203.0f', '103.0f', '212.0f'):
            self.assertIn(color, renderer)
        self.assertIn('trigger_', renderer)
        self.assertIn('std::strtol(model.c_str() + 1', renderer)
        self.assertIn('sinf(8.0f * time) * 0.05f', renderer)

    def test_server_has_no_trigger_snapshot_patch(self):
        server = (ROOT / 'src/game/server/client.cpp').read_text()
        prepare = (ROOT.parent / 'tools/prepare_op4_msvc_server.py').read_text()
        patch = (ROOT.parent / 'merge/patches/op4-show-triggers.patch').read_text()
        self.assertNotIn('cl_show_triggers', server)
        self.assertNotIn('showTrigger', server)
        self.assertNotIn('cl_show_triggers', prepare)
        self.assertNotIn('showTrigger', prepare)
        self.assertNotIn('src/game/server/client.cpp', patch)
