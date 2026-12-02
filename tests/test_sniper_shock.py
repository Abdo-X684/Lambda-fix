"""Static tests for OP4 sniper zoom and shock impact decal compatibility."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game'

class WeaponRegressionTest(unittest.TestCase):
    def test_sniper_zoom_updates_predicted_and_server_fov(self):
        code = (ROOT / 'server/op4/dlls/weapons/CSniperRifle.cpp').read_text()
        self.assertIn('m_pPlayer->pev->fov = m_pPlayer->m_iFOV = (m_pPlayer->pev->fov == 0) ? 18 : 0;', code)
        self.assertEqual(code.count('if (m_pPlayer->pev->fov != 0)'), 2)
        prediction = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        self.assertIn('player.pev->fov = from->client.fov;', prediction)
        self.assertIn('to->client.fov = player.pev->fov;', prediction)

    def test_shock_scorch_variations_are_not_blood(self):
        header = (ROOT / 'server/decals.h').read_text()
        enum = header[header.index('enum decal_e'):header.index('typedef struct')]
        names = re.findall(r'\bDECAL_[A-Z0-9_]+\b', enum)
        world = (ROOT / 'server/world.cpp').read_text()
        table = world[world.index('DLL_DECALLIST gDecals[]'):world.index('BODY QUE')]
        decals = re.findall(r'\{\s*"(\{[^\"]+)"\s*,\s*0\s*\}', table)
        self.assertEqual(len(names), len(decals))
        i = names.index('DECAL_OFSCORCH1')
        self.assertEqual(names[i:i+3], ['DECAL_OFSCORCH1', 'DECAL_OFSCORCH2', 'DECAL_OFSCORCH3'])
        self.assertEqual(decals[i:i+3], ['{ofscorch1', '{ofscorch2', '{ofscorch3'])
        self.assertNotIn('#define DECAL_OFSCORCH1', (ROOT / 'server/op4/op4_compat.h').read_text())
        self.assertIn('DECAL_OFSCORCH1 + RANDOM_LONG(0, 2)', (ROOT / 'server/op4/dlls/weapons/CShockBeam.cpp').read_text())

    def test_sniper_reconciles_server_fov_when_prediction_enabled(self):
        msg = (ROOT / 'client/hud_msg.cpp').read_text()
        post = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        self.assertLess(msg.index('g_iServerWeaponFOV = newfov;'), msg.index('if (cl_lw && cl_lw->value)', msg.index('int CHud::MsgFunc_SetFOV')))
        self.assertIn('to->client.m_iId == WEAPON_SNIPERRIFLE', post)
        self.assertIn('to->client.fov = g_iServerWeaponFOV;', post)
        self.assertIn('g_iServerWeaponFOV = -1;', msg)
