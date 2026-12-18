"""Check OP4 skill config loading without assuming retail files are available."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game/server'

class OP4SkillConfigTest(unittest.TestCase):
    def test_base_config_precedes_opfor_override_and_skill_refresh(self):
        game = (ROOT / 'game.cpp').read_text()
        base = game.index('SERVER_COMMAND("exec skill.cfg\\n");')
        op4 = game.index('SERVER_COMMAND("exec skillopfor.cfg\\n");')
        self.assertLess(base, op4)
        install = (ROOT / 'gamerules.cpp').read_text()
        install = install[install.index('CGameRules *InstallGameRules(CBaseEntity *pWorld)'):]
        self.assertLess(install.index('SERVER_EXECUTE_HL();'), install.index('return new CHalfLifeRules;'))
        self.assertIn('RefreshSkillData();', (ROOT / 'singleplay_gamerules.cpp').read_text())

    def test_zombie_and_guard_skills_used(self):
        self.assertIn('gSkillData.otisHealth', (ROOT / 'op4/dlls/otis.cpp').read_text())
        self.assertIn('gSkillData.barneyHealth', (ROOT / 'barney.cpp').read_text())
        zombie = (ROOT / 'op4/dlls/zombie_barney.cpp').read_text()
        for field in ('zombieBarneyHealth', 'zombieBarneyDmgOneSlash', 'zombieBarneyDmgBothSlash'):
            self.assertIn('gSkillData.' + field, zombie)
