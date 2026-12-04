"""Source-level checks for the OP4 per-weapon prediction bridge."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game'

class WeaponPredictionStateTests(unittest.TestCase):
    def test_reference_serialization_hooks_follow_common_fields(self):
        server = (ROOT / 'server/client.cpp').read_text()
        client = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        self.assertLess(server.index('item->iuser3 = gun->m_fireState;'), server.index('gun->GetWeaponData(*item);'))
        self.assertLess(client.index('pCurrent->m_fireState = pfrom->iuser3;'), client.index('pCurrent->SetWeaponData(*pfrom);'))
        self.assertLess(client.index('pto->iuser3 = pCurrent->m_fireState;'), client.index('pCurrent->GetWeaponData(*pto);'))

    def test_op4_weapons_serialize_their_distinct_states(self):
        folder = ROOT / 'server/op4/dlls/weapons'
        for filename, state in [('CPipewrench.cpp', 'm_iSwingMode'), ('CSporeLauncher.cpp', 'm_ReloadState'), ('CM249.cpp', 'pev->body'), ('CEagle.cpp', 'm_bLaserActive')]:
            source = (folder / filename).read_text()
            for method in ('GetWeaponData', 'SetWeaponData'):
                body = source[source.index('::' + method):]
                self.assertIn(state, body[:450], filename + ' ' + method)

    def test_wrench_retains_op4_attack_timing_and_damage(self):
        wrench = (ROOT / 'server/op4/dlls/weapons/CPipewrench.cpp').read_text()
        self.assertIn('GetNextAttackDelay(0.75)', wrench)
        self.assertIn('GetNextAttackDelay(0.5)', wrench)
        self.assertIn('gSkillData.plrDmgPipewrench / 2', wrench)
        self.assertIn('m_iSwingMode = data.m_fInSpecialReload;', wrench)

    def test_prediction_weapon_indices_are_bounded(self):
        client = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        guard = 'from->client.m_iId <= 0 || from->client.m_iId >= MAX_WEAPONS || !g_pWpns[from->client.m_iId]'
        self.assertIn(guard, client)
        self.assertLess(client.index(guard), client.index('player.m_pActiveItem = g_pWpns[from->client.m_iId];'))
        self.assertIn('cmd->weaponselect > 0 && cmd->weaponselect < MAX_WEAPONS', client)
        self.assertLess(client.index('cmd->weaponselect < MAX_WEAPONS'), client.index('from->weapondata[cmd->weaponselect]'))
