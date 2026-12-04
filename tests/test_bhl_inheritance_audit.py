import unittest
from merge.bhl_base import fix_keyvalue_returns
from tools.audit_bhl_inheritance import inventory, category

class BhlInheritanceAuditTests(unittest.TestCase):
    def test_inventory_includes_player_and_hud(self):
        data = inventory()
        rows = {r['path']: r for r in data['files']}
        self.assertEqual(len(rows), data['total_bhl_origin'])
        for path in ('src/game/server/player.cpp', 'src/game/client/hud/health.cpp'):
            self.assertIn(path, rows)
            self.assertEqual(rows[path]['action'], 'bhl+op4-merge')
        self.assertEqual(category('src/pm_shared/pm_shared.cpp'), 'movement')

    def test_keyvalue_success_marks_handled_and_false_does_not(self):
        src = '''void Thing::KeyValue(KeyValueData* pkvd) {
 if (one) return true;
 if (two) { return false; }
 return BaseClass::KeyValue(pkvd);
}
bool Other() { return true; }
'''
        result, count = fix_keyvalue_returns(src)
        self.assertEqual(count, 2)
        self.assertIn('if (one) { pkvd->fHandled = TRUE; return; }', result)
        self.assertIn('if (two) { return; }', result)
        self.assertIn('return BaseClass::KeyValue(pkvd);', result)
        self.assertIn('bool Other() { return true; }', result)

    def test_actual_rope_and_ctf_keys_propagate_handled(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game/server/op4/dlls'
        for path in ('rope/CRope.cpp', 'rope/CElectrifiedWire.cpp', 'ctf/CHUDIconTrigger.cpp'):
            self.assertIn('pkvd->fHandled = TRUE; return;', (root / path).read_text())
