"""Source regression checks; full entity behavior still needs in-game testing."""
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game/server'

class AuditFixTests(unittest.TestCase):
    def test_flyer_and_rpg_reference_settings(self):
        flyer = (ROOT / 'aflock.cpp').read_text()
        self.assertIn('pev->takedamage = DAMAGE_YES;\n\tpev->health = 10;\n\tm_bloodColor = BLOOD_COLOR_GREEN;', flyer)
        rpg = (ROOT / 'rpg.cpp').read_text()
        self.assertIn('p->iFlags = 0; // OP4 Updated permits normal auto-switch behavior.', rpg)

    def test_skill_registration_and_hornet_default(self):
        game = (ROOT / 'game.cpp').read_text()
        for name in ('plr_hornet_dmg', 'massassin_pellets', 'medic_ally_pellets', 'torch_ally_pellets'):
            for i in (1, 2, 3):
                var = f'sk_{name}{i}'
                default = '7' if name == 'plr_hornet_dmg' else '0'
                self.assertIn(f'cvar_t {var} = {{ "{var}", "{default}" }};', game)
                self.assertIn(f'CVAR_REGISTER(&{var});', game)
        rules = (ROOT / 'gamerules.cpp').read_text()
        self.assertIn('gSkillData.plrDmgHornet = GetSkillCvar("sk_plr_hornet_dmg")', rules)

    def test_props_have_correct_models_poses_and_safe_indices(self):
        source = (ROOT / 'islave.cpp').read_text()
        for name, model in [('monster_alien_slave_dead', 'models/islave.mdl'), ('monster_houndeye_dead', 'models/houndeye_dead.mdl'), ('monster_skeleton_dead', 'models/skeleton.mdl')]:
            self.assertIn('LINK_ENTITY_TO_CLASS(' + name + ',', source)
            self.assertIn(model, source)
        for pose in ('dead_on_stomach', 'dead', 's_onback', 's_sitting', 'dead_against_wall', 'dead_stomach'):
            self.assertIn('"' + pose + '"', source)
        self.assertIn('m_iPose >= 0 && m_iPose < count ? m_iPose : 0', source)
        self.assertIn('pev->health = 8;', source)
