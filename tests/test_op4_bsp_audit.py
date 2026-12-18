import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from tools.audit_op4_maps import entities, exports

ROOT = Path(__file__).resolve().parents[1]

class BspAuditTests(unittest.TestCase):
    def test_inventory_and_duplicate_counts(self):
        lump = b'{\n"classname" "worldspawn"\n}\n// comment\n{"classname" "monster_gonome"}{"classname" "monster_gonome"}\x00'
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'test.bsp'
            p.write_bytes(struct.pack('<iii', 30, 124, len(lump)) + b'\0' * 112 + lump)
            self.assertEqual(entities(p), {'worldspawn': 1, 'monster_gonome': 2})
            p.write_bytes(struct.pack('<iii', 30, 124, len(lump)+100) + b'\0' * 112 + lump)
            with self.assertRaises(ValueError):
                entities(p)

    def test_pe_export_parser_skips_blank_table_separators(self):
        with tempfile.TemporaryDirectory() as d:
            binary = Path(d) / 'server.dll'
            binary.write_bytes(b'MZ')
            output = '''[Ordinal/Name Pointer] Table
    [   1] exported_entity

    [   2] another_export

The Function Table (interpreted .pdata section contents)
'''
            with patch('tools.audit_op4_maps.subprocess.run', return_value=SimpleNamespace(stdout=output)):
                self.assertEqual(exports(binary), {'exported_entity', 'another_export'})

    def test_gonome_projectile_is_saved_as_handle(self):
        text = (ROOT / 'bhl-op4/src/game/server/op4/dlls/gonome.cpp').read_text()
        self.assertIn('EHANDLE m_pGonomeGuts;', text)
        self.assertIn('DEFINE_FIELD(COFGonome, m_pGonomeGuts, FIELD_EHANDLE)', text)
        self.assertIn('m_pGonomeGuts.Entity<COFGonomeGuts>()->Launch', text)
        self.assertIn('gonome-guts-safe-handle', (ROOT / 'merge/bhl_base.py').read_text())
