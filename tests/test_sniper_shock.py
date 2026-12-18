"""Static tests for OP4 sniper zoom and shock impact decal compatibility."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game'

class WeaponRegressionTest(unittest.TestCase):
    def test_sniper_zoom_keeps_native_player_fov_path(self):
        code = (ROOT / 'server/op4/dlls/weapons/CSniperRifle.cpp').read_text()
        secondary = code.split('void CSniperRifle::SecondaryAttack()', 1)[1].split(
            'void CSniperRifle::Reload()', 1)[0]
        toggle = code.split('void CSniperRifle::ToggleZoom()', 1)[1].split('\n}', 1)[0]
        self.assertIn('ToggleZoom();', secondary)
        self.assertIn('const int fov = m_pPlayer->m_iFOV == 0 ? 18 : 0;', toggle)
        self.assertIn('m_pPlayer->m_iFOV = fov;', toggle)
        self.assertIn('m_pPlayer->pev->fov = fov;', toggle)
        self.assertIn('m_pPlayer->m_iClientFOV = -1;', toggle)

    def test_sniper_zoom_fov_is_not_overwritten_by_prediction(self):
        code = (ROOT / 'server/op4/dlls/weapons/CSniperRifle.cpp').read_text()
        toggle = code.split('void CSniperRifle::ToggleZoom()', 1)[1].split('class CSniperRifleAmmo', 1)[0]
        prediction = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        self.assertIn('m_pPlayer->pev->fov = fov;', toggle)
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

    def test_sniper_has_no_local_server_fov_reconciliation_override(self):
        msg = (ROOT / 'client/hud_msg.cpp').read_text()
        post = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        generator = (ROOT.parent.parent.parent / 'merge/bhl_base.py').read_text()
        self.assertNotIn('g_iServerWeaponFOV', msg)
        self.assertNotIn('g_iServerWeaponFOV', post)
        self.assertNotIn('op4-sniper-server-fov', generator)
        self.assertIn('to->client.fov = player.pev->fov;', post)
