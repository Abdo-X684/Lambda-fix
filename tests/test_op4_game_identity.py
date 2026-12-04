from pathlib import Path
import unittest

REPO = Path(__file__).resolve().parents[1]
SERVER = REPO / 'bhl-op4/src/game/server'


def read(path):
    return Path(path).read_text()


class GameIdentityTests(unittest.TestCase):
    """The mod must present itself as plain Opposing Force.

    The engine copies the server DLL description into the A2S_INFO reply and
    into the Steam master server registration, and it takes the client side
    game name from the "game" key of liblist.gam. A custom name therefore
    hides the server from stock Opposing Force clients.
    """

    def test_server_announces_opposing_force(self):
        rules = read(SERVER / 'gamerules.h')
        self.assertIn(
            'virtual const char *GetGameDescription(void) { return "Opposing Force"; }',
            rules)
        self.assertNotIn(
            'GetGameDescription(void) { return "Half-Life"; }', rules)
        client = read(SERVER / 'client.cpp')
        self.assertIn('return "Opposing Force";', client)

    def test_gearbox_reference_uses_the_same_name(self):
        reference = read(SERVER / 'op4/reference/dlls/gamerules.h')
        self.assertIn(
            'virtual const char* GetGameDescription() { return "Opposing Force"; }',
            reference)

    def test_patch_is_wired_into_the_generator(self):
        patch = REPO / 'merge/patches/op4-game-description.patch'
        self.assertTrue(patch.is_file())
        generator = read(REPO / 'merge/bhl_base.py')
        self.assertIn('merge/patches/op4-game-description.patch', generator)

    def test_liblist_uses_the_retail_game_name(self):
        for rel in ('tools/package_release.py', 'tools/create_playable_mod.py'):
            text = read(REPO / rel)
            self.assertIn('game "Opposing Force"', text)
            self.assertNotIn('BugfixedHL + Opposing Force', text)
        pack = read(REPO / 'tools/package_op4_current_windows.py')
        self.assertIn('game "Opposing Force"', pack)
        self.assertIn('BugfixedHL + Opposing Force', pack)


if __name__ == '__main__':
    unittest.main()
