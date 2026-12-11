"""Regression coverage for the user-reported Windows package issues."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class UserReportedFixesTests(unittest.TestCase):
    def test_impulse_penguin_is_conditionally_multiplayer_only(self):
        prepare = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        self.assertIn('if (g_pGameRules->IsMultiplayer())\\n', prepare)
        self.assertIn('GiveNamedItem("weapon_penguin");', prepare)
        self.assertIn("must give the penguin only in multiplayer", prepare)

    def test_pipewrench_timing_matches_op4_updated(self):
        source = (ROOT / "bhl-op4/src/game/server/op4/dlls/weapons/CPipewrench.cpp").read_text()
        self.assertEqual(source.count("GetNextAttackDelay(0.75)"), 2)
        self.assertEqual(source.count("GetNextAttackDelay(0.5)"), 2)
        self.assertEqual(source.count("GetNextAttackDelay(1.0)"), 4)
        self.assertEqual(source.count("m_flBigSwingStart + 1)"), 1)
        self.assertNotIn("GetNextAttackDelay(0.35)", source)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertNotIn("pipewrench-shorter-miss-delay", generator)
        self.assertNotIn("pipewrench-shorter-hit-delay", generator)
        prepare = (ROOT / "tools/prepare_op4_msvc_server.py").read_text()
        self.assertIn("differs from OP4 Updated timing", prepare)

    def test_server_browser_cleanup_runs_outside_dll_detach(self):
        source = (ROOT / "bhl-op4/src/game/client/engine_patches_windows.cpp").read_text()
        self.assertIn("StopServerBrowserThreads();", source)
        self.assertIn("TerminateThread(hThread, 0);", source)
        shutdown = source.split("void CEnginePatchesWindows::PlatformPatchesShutdown()", 1)[1].split("void CEnginePatchesWindows::PlatformLatePatching()", 1)[0]
        dllmain = source[source.rfind("\nBOOL WINAPI DllMain("):]
        self.assertIn("StopServerBrowserThreads();", shutdown)
        self.assertNotIn("StopServerBrowserThreads", dllmain)
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("safe-serverbrowser-detach", generator)

    def test_crash_report_and_dialog_use_lambda_fix_branding(self):
        source = (ROOT / "bhl-op4/src/game/client/engine_patches_windows.cpp").read_text()
        self.assertIn('fprintf(file, "Lambda-fix Crash Log\\n");', source)
        self.assertIn('buf, "Lambda-fix Crash Handler",', source)
        self.assertNotIn('fprintf(file, "BugfixedHL Crash Log\\n");', source)
        self.assertIn("InterlockedCompareExchange(&m_bHandlingCrash, 1, 0)", source)
        self.assertIn("wine_get_version", source)
        self.assertIn("Stack walking skipped under Wine", source)
        self.assertIn("crash-handler-reentrancy-guard", (ROOT / "merge/bhl_base.py").read_text())
        generator = (ROOT / "merge/bhl_base.py").read_text()
        self.assertIn("lambda-fix-crash-report-branding", generator)
        self.assertIn("lambda-fix-crash-dialog-branding", generator)

    def test_main_hud_default_is_green(self):
        source = (ROOT / "bhl-op4/src/game/client/hud.cpp").read_text()
        self.assertIn('ConVar hud_color("hud_color", "0 255 0"', source)

    def test_about_identifies_lambda_fix_and_links_project_and_issues(self):
        urls = (ROOT / "bhl-op4/src/common/bhl_urls.h").read_text()
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/AboutSubOptions.res").read_text()
        code = (ROOT / "bhl-op4/src/game/client/gameui/options/options_about.cpp").read_text()
        self.assertIn('https://github.com/Abdo-X684/Lambda-fix"', urls)
        self.assertIn('https://github.com/Abdo-X684/Lambda-fix/issues', resource)
        self.assertIn('Report a problem on GitHub', code)
        self.assertIn('Lambda-fix - Opposing Force', (ROOT / "bhl-op4/gamedir/ui/resource/language/bugfixedhl_english.utf8.txt").read_text())
        self.assertIn('LF_VERSION "0.1.9-beta-rc3"', (ROOT / "bhl-op4/src/common/appversion.h.in").read_text())

    def test_content_package_excludes_liblist_and_includes_current_ui(self):
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn("if str(ROOT) not in sys.path:", package)
        self.assertIn("del files['gearbox_addon/liblist.gam']", package)
        self.assertIn('any(name.lower().endswith("liblist.gam")', package)
        self.assertIn('"AboutSubOptions.res", "MoreSubOptions.res"', package)
        self.assertIn('bugfixedhl_english.utf8.txt', package)

    def test_more_options_sound_row_is_packaged_from_current_layout(self):
        resource = (ROOT / "bhl-op4/gamedir/ui/resource/options/MoreSubOptions.res").read_text()
        package = (ROOT / "tools/package_op4_current_windows.py").read_text()
        self.assertIn('"fieldName" "KillSnd"', resource)
        self.assertIn('"fieldName" "KillSndLabel"', resource)
        self.assertIn('resource_root / "options" / name', package)
        self.assertIn('"MoreSubOptions.res"', package)


if __name__ == "__main__":
    unittest.main()
