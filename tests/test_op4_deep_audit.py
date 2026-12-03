"""Regression checks for static audit boundaries and known differences."""
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import audit_op4_deep

class OP4DeepAuditTest(unittest.TestCase):
    def test_macro_expansion_and_comments(self):
        text = '''REGISTER_SKILL_CVARS(gonome_health);
        CVAR_REGISTER(&sk_otis_health1);
        // REGISTER_SKILL_CVARS(not_real);
        /* CVAR_REGISTER(&sk_fake1); */'''
        self.assertEqual(audit_op4_deep.registrations(text), {
            'sk_gonome_health1', 'sk_gonome_health2', 'sk_gonome_health3', 'sk_otis_health1'})

    def test_pinned_reference_findings(self):
        if not audit_op4_deep.REFERENCE.is_dir():
            self.skipTest('pinned OP4 source not fetched')
        data = audit_op4_deep.run()
        self.assertEqual(data['health_skill_files_compared'], 40)
        self.assertEqual(data['health_skill_files_missing'], [])
        self.assertEqual(data['health_skill_assignment_differences'], [])
        self.assertEqual(data['reference_weapon_and_ammo_links_missing_from_cmake_sources'], [])
        self.assertEqual(data['reference_skill_registrations_missing_in_merged'], [])
        self.assertEqual(data['skill_mapping_differences'], [])
        self.assertEqual(data['manual_findings'], [])
