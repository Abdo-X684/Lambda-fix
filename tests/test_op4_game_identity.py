from pathlib import Path
import unittest

REPO = Path(__file__).resolve().parents[1]
SERVER = REPO / 'bhl-op4/src/game/server'


def read(path):
    return Path(path).read_text()


class GameIdentityTests(unittest.TestCase):
    """The mod must present itself as plain Opposing Force.

    Two independent strings decide what other players see:

    * the game directory, which the engine reports as ``gamedir`` in the
      A2S_INFO reply and uses for the Steam app id, and
    * ``GetGameDescription()``, which the engine copies into the same reply
      and into the Steam master server registration.

    The retail Opposing Force install is the ``gearbox`` game directory, so
    the content lives in ``gearbox_addon`` (the BugfixedHL ``valve_addon``
    model) and no ``liblist.gam`` is shipped at all.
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

    def test_current_addon_does_not_fabricate_a_liblist(self):
        current = read(REPO / 'tools/package_op4_current_windows.py')
        self.assertNotIn('mpfilter "map:_monsters"', current)
        self.assertNotIn('render_addon_liblist', current)
        self.assertIn('files.pop("gearbox_addon/liblist.gam", None)', current)
        self.assertIn('"liblist_gam_included": False', current)
        self.assertIn('package must not include a synthetic liblist.gam', current)
        self.assertIn('map:_monsters` entry remains unresolved', current)
        release = read(REPO / 'tools/package_release.py')
        self.assertIn('assert not (mod_stage / "liblist.gam").exists()', release)

    def test_install_instructions_use_the_retail_game_directory(self):
        current = read(REPO / 'tools/package_op4_current_windows.py')
        self.assertIn('hl.exe -game gearbox -console', current)
        self.assertIn('Allow custom addon content', current)
        release = read(REPO / 'tools/package_release.py')
        self.assertIn('hl.exe -game gearbox -console', release)
        self.assertIn('hl_linux -game gearbox -console', release)
        self.assertIn('Allow custom addon content', release)


if __name__ == '__main__':
    unittest.main()
