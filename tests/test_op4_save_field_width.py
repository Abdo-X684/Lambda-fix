import sys
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import audit_save_bool_fields

class SaveFieldWidthTest(unittest.TestCase):
    def test_no_detectable_bool_saved_as_four_byte_boolean(self):
        self.assertEqual(audit_save_bool_fields.find(), [])

    def test_scanner_detects_direct_and_nested_bool_but_not_int(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'CMakeLists.txt').write_text('    example.cpp\n')
            (root/'example.cpp').write_text(
                'struct Data { bool inner; };\n'
                'class Test { bool flag; int number; Data data; };\n'
                'DEFINE_FIELD(Test, flag, FIELD_BOOLEAN)\n'
                'DEFINE_FIELD(Test, number, FIELD_BOOLEAN)\n'
                'DEFINE_FIELD(Test, data.inner, FIELD_BOOLEAN)\n')
            with patch.object(audit_save_bool_fields, 'SERVER', root):
                self.assertEqual(set(audit_save_bool_fields.find()), {
                    ('example.cpp', 'Test', 'flag'),
                    ('example.cpp', 'Test', 'data.inner'),
                })

    def test_converted_fields_and_int_booleans_remain_distinct(self):
        s = ROOT / 'bhl-op4/src/game/server'
        cases = [('op4/dlls/geneworm.cpp', 'COFGeneWorm', 'm_fRightEyeHit'),
                 ('op4/dlls/rope/CRope.cpp', 'CRope', 'm_bObjectAttached'),
                 ('op4/dlls/rope/CRopeSample.cpp', 'CRopeSample', 'm_Data.mApplyExternalForce'),
                 ('op4/dlls/weapons/CEagle.cpp', 'CEagle', 'm_bLaserActive'),
                 ('plats.cpp', 'CSpriteTrain', 'm_waiting')]
        for file, cls, field in cases:
            self.assertIn(f'DEFINE_FIELD({cls}, {field}, FIELD_CHARACTER)', (s/file).read_text())
        self.assertIn('DEFINE_FIELD(CFuncTrain, m_activated, FIELD_BOOLEAN)', (s/'plats.cpp').read_text())
        self.assertIn('BOOL m_bIsClimbing = FALSE;', (s/'player.h').read_text())
        self.assertIn('DEFINE_FIELD(CBasePlayer, m_bIsClimbing, FIELD_BOOLEAN)', (s/'player.cpp').read_text())

    def test_wreckage_time_has_float_storage(self):
        s = (ROOT/'bhl-op4/src/game/server/h_cycler.cpp').read_text()
        self.assertIn('float m_flStartTime;', s)
        self.assertIn('DEFINE_FIELD(CWreckage, m_flStartTime, FIELD_TIME)', s)

    def test_freeze_state_and_displacer_roomtype(self):
        s = ROOT / 'bhl-op4/src/game/server'
        triggers = (s/'triggers.cpp').read_text()
        self.assertIn('DEFINE_FIELD(CTriggerPlayerFreeze, m_bUnFrozen, FIELD_CHARACTER)', triggers)
        self.assertIn('MESSAGE_BEGIN(MSG_ONE, SVC_ROOMTYPE, NULL, pPlayer->edict());', triggers)
        self.assertIn('pPlayer->m_pentSndLast = NULL;', triggers)
        self.assertIn('pPlayer->m_SndRoomtype = static_cast<int>(m_flRoomtype);', (s/'sound.cpp').read_text())

    def test_base_entity_flags_are_saved_and_transmitted(self):
        s = ROOT / 'bhl-op4/src/game/server'
        self.assertIn('DEFINE_FIELD(CBaseEntity, m_EFlags, FIELD_CHARACTER)', (s/'cbase.cpp').read_text())
        self.assertIn('state->eflags |= pEntity->m_EFlags;', (s/'client.cpp').read_text())
        self.assertIn('m_EFlags |= EFLAG_SLERP;', (s/'tentacle.cpp').read_text())

if __name__ == '__main__': unittest.main()
