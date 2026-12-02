"""Structural regression checks; these are not a GoldSrc runtime test."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4'

class RunTimerTests(unittest.TestCase):
    def test_server_protocol_and_controls(self):
        server = (ROOT / 'src/game/server/client.cpp').read_text()
        player = (ROOT / 'src/game/server/player.cpp').read_text()
        client = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        self.assertIn('REG_USER_MSG("RunTimer", 5)', player)
        self.assertIn('WRITE_LONG(milliseconds)', server)
        self.assertIn('WRITE_BYTE(g_runTimerRunning ? 1 : 0)', server)
        self.assertIn('iSize != 5', client)
        for cmd in ('start', 'stop', 'reset'):
            self.assertIn('lf_run_' + cmd, server)
            self.assertIn('CON_COMMAND(lf_timer_' + cmd, client)
        self.assertIn('g_runTimerSeconds += gpGlobals->frametime', server)
        self.assertIn('!gpGlobals->deathmatch', server)
        self.assertIn('"of0a0"', server)

    def test_ending_display_and_menu(self):
        boss = (ROOT / 'src/game/server/op4/dlls/geneworm.cpp').read_text()
        client = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        menu = (ROOT / 'gamedir/ui/resource/options/HudSubOptions.res').read_text()
        self.assertIn('RunTimer_Stop();', boss[boss.index('void COFGeneWorm::DyingThink()'):])
        self.assertIn('%03d', client)
        self.assertIn('hud_run_timer', client)
        self.assertIn('RunTimerCheckbox', menu)
