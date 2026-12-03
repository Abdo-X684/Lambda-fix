"""Static checks for single-player trigger visualization; no renderer exercised."""
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4'

class ShowTriggersTest(unittest.TestCase):
    def test_single_player_opt_in_and_ui(self):
        client = (ROOT / 'src/game/client/hud.cpp').read_text()
        server = (ROOT / 'src/game/server/client.cpp').read_text()
        general = (ROOT / 'src/game/client/gameui/options/options_general.cpp').read_text()
        resource = (ROOT / 'gamedir/ui/resource/options/GeneralSubOptions.res').read_text()
        self.assertIn('cl_show_triggers", "0", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO', client)
        self.assertIn('gpGlobals->maxClients == 1 && !gpGlobals->deathmatch', server)
        self.assertIn('STRING(ent->v.model)[0] == \'*\'', server)
        self.assertIn('"cl_show_triggers"', server)
        self.assertNotIn('cl_show_triggers', general)
        self.assertNotIn('ShowTriggers', resource)

    def test_visualization_changes_snapshot_not_server_entity(self):
        src = (ROOT / 'src/game/server/client.cpp').read_text()
        section = src[src.index('int AddToFullPack('):src.index('// defaults for clientinfo messages')]
        self.assertIn('state->effects &= ~EF_NODRAW;', section)
        self.assertIn('state->rendermode = kRenderTransColor;', section)
        self.assertNotIn('ent->v.effects &=', section)
        self.assertNotIn('ent->v.rendermode =', section)
        self.assertNotIn('ent->v.solid =', section)
        for trigger in ('trigger_changelevel', 'trigger_hurt', 'trigger_multiple', 'trigger_once', 'trigger_push', 'trigger_teleport', 'trigger_transition', 'func_ladder'):
            self.assertIn(trigger, section)
