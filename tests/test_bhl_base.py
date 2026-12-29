"""Tests for the canonical BHL-based OP4 merge tree (bhl-op4/)."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from merge.bhl_base import (
    apply_advanced_options_overrides,
    apply_multiplayer_pause_policy,
    apply_settings_backup_overrides,
)

ROOT = Path(__file__).resolve().parent.parent
TREE = ROOT / "bhl-op4"
PROV = TREE / "PROVENANCE.json"
STATUS = TREE / "PORT_STATUS.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class BhlBaseTreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not PROV.is_file():
            raise unittest.SkipTest("bhl-op4/ tree not generated (run: make bhl-base)")
        cls.prov = json.loads(PROV.read_text())
        cls.status = json.loads(STATUS.read_text()) if STATUS.is_file() else {}

    def require_compile_status(self):
        if self.status.get("status") != "compiled":
            self.skipTest(
                "PORT_STATUS.json has no current compile report; "
                "run tools/verify_bhl_base.py --compile")

    def test_01_architecture_is_bhl_first(self):
        self.assertEqual(
            self.prov["architecture"],
            "BASE=BugfixedHL-Rebased, ADD/MERGE=halflife-op4-updated")
        self.assertEqual(self.prov["base"]["repo"], "tmp64/BugfixedHL-Rebased")
        self.assertEqual(self.prov["base"]["license"], "GPL-3.0")
        self.assertEqual(self.prov["op4"]["repo"],
                         "twhl-community/halflife-op4-updated")
        self.assertGreaterEqual(self.prov["base"]["files"], 687)
        self.assertGreater(self.prov["op4"]["files"], 100)
        self.assertEqual(len(self.prov["glue_files"]), 14)
        self.assertIn("src/game/client/op4/op4_client_prediction.cpp",
                      self.prov["glue_files"])

    def test_settings_backup_is_generated_wired_and_covers_all_options(self):
        client = TREE / "src/game/client"
        settings_cpp = client / "settings_backup.cpp"
        settings_h = client / "settings_backup.h"
        self.assertTrue(settings_cpp.is_file())
        self.assertTrue(settings_h.is_file())
        self.assertEqual(self.prov["files"]["src/game/client/settings_backup.cpp"]["origin"],
                         "this-repo")
        self.assertIn("settings_backup.cpp", (client / "CMakeLists.txt").read_text())
        self.assertIn('#include "settings_backup.h"', (client / "hud.cpp").read_text())
        self.assertIn("InitSettingsBackup();", (client / "hud.cpp").read_text())
        dialog = (client / "gameui/options/adv_options_dialog.cpp").read_text()
        self.assertIn('BaseClass::OnCommand("Apply");\n'
                      '\t\t// Page controls submit cvar commands through the engine command buffer.\n'
                      '\t\t// Save on the following frame so the backup and config reflect the committed cvars.\n'
                      '\t\tgHUD.CallOnNextFrame([]() { SaveAdvancedSettings(); bhlcfg::Save(); });', dialog)
        self.assertNotIn("SaveAdvancedSettings();", (client / "cdll_int.cpp").read_text())
        for page in (client / "gameui/options").glob("options_*.cpp"):
            self.assertNotIn("SaveAdvancedSettings();", page.read_text(), page.name)
        backup = (client / "settings_backup.cpp").read_text()
        self.assertIn('pfnRegisterVariable("lambda_debug", "0", 0)', backup)
        self.assertIn("if (IsSettingsDebugEnabled())", backup)

        saved = set(re.findall(
            r'^\s*"([A-Za-z_][A-Za-z0-9_]*)",\s*$', settings_cpp.read_text(), re.M))
        option_cvars = set()
        for page in (client / "gameui/options").glob("options_*.cpp"):
            source = page.read_text()
            for match in re.finditer(
                    r'new CCvar(?:CheckButton|TextEntry|Color)\s*\((.*?)\);',
                    source, re.S):
                strings = re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"', match.group(1))
                if len(strings) >= 2 and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', strings[-1]):
                    option_cvars.add(strings[-1])
        self.assertTrue(option_cvars)
        self.assertEqual(option_cvars - saved, set(),
                         "settings backup misses options cvars")
        for name in ("m_input", "hud_timer", "hud_scale", "cl_cross_red",
                     "cl_cross_green", "cl_cross_blue", "hud_scoreboard_efftype",
                     "hud_scoreboard_mousebtn", "hud_scoreboard_size",
                     "cl_forceenemymodels"):
            self.assertIn(name, saved)
        self.assertIn("IsSavedAdvancedSetting", (client / "settings_backup.h").read_text())
        self.assertIn("IsSavedAdvancedSetting(i->name)", (client / "bhlcfg.cpp").read_text())
        self.assertIn("SanitizeConfig();", (client / "bhlcfg.cpp").read_text())
        cfg = (client / "bhlcfg.cpp").read_text()
        self.assertNotIn("i->flags & FCVAR_BHL_ARCHIVE", cfg)
        self.assertTrue((TREE / "gamedir/VAC_WARNING.txt").is_file())

    def test_settings_backup_override_wires_a_fresh_tree(self):
        with tempfile.TemporaryDirectory(prefix="settings-backup-override-") as td:
            tree = Path(td)
            client = tree / "src/game/client"
            options = client / "gameui/options"
            options.mkdir(parents=True)
            (client / "CMakeLists.txt").write_text("\thud.cpp\n\thud.h\n")
            (client / "hud.cpp").write_text(
                '#include "hud.h"\nvoid CHud::Init(void)\n{\n}\n')
            (client / "cdll_int.cpp").write_text(
                '#include "hud.h"\nvoid CL_DLLEXPORT HUD_Shutdown(void)\n{\n}\n')
            dialog = client / "gameui/options/adv_options_dialog.cpp"
            dialog.write_text(
                '#include "adv_options_dialog.h"\n'
                'void CAdvOptionsDialog::OnCommand(const char *command)\n'
                '{\n\tif (!stricmp(command, "Apply"))\n\t{\n'
                '\t\tBaseClass::OnCommand("Apply");\n\t}\n}\n')
            provenance = {
                "src/game/client/CMakeLists.txt": {"origin": "bugfixhl", "merge_rules": []},
                "src/game/client/hud.cpp": {"origin": "bugfixhl", "merge_rules": []},
                "src/game/client/cdll_int.cpp": {"origin": "bugfixhl", "merge_rules": []},
                "src/game/client/gameui/options/adv_options_dialog.cpp": {
                    "origin": "bugfixhl", "merge_rules": []},
            }


            apply_settings_backup_overrides(tree, provenance)

            self.assertIn("settings_backup.cpp", (client / "CMakeLists.txt").read_text())
            self.assertIn("InitSettingsBackup();", (client / "hud.cpp").read_text())
            self.assertNotIn("SaveAdvancedSettings();", (client / "cdll_int.cpp").read_text())
            dialog_text = dialog.read_text()
            self.assertIn('BaseClass::OnCommand("Apply");\n'
                          '\t\t// Page controls submit cvar commands through the engine command buffer.\n'
                          '\t\t// Save on the following frame so the backup and config reflect the committed cvars.\n'
                          '\t\tgHUD.CallOnNextFrame([]() { SaveAdvancedSettings(); bhlcfg::Save(); });', dialog_text)
            self.assertTrue((client / "settings_backup.cpp").is_file())
            self.assertTrue((tree / "gamedir/VAC_WARNING.txt").is_file())

    def test_multiplayer_pause_policy_reaches_custom_ctf_and_coop_thinks(self):
        with tempfile.TemporaryDirectory(prefix="pause-policy-override-") as td:
            tree = Path(td)
            ctf_rel = "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp"
            coop_rel = "src/game/server/op4/dlls/coopplay_gamerules.cpp"
            for rel, text in (
                (ctf_rel, "void CHalfLifeCTFplay::Think()\n{\n\tif (m_fRefreshScores)\n"),
                (coop_rel, "void CHalfLifeCoopplay::Think()\n{\n\tif (g_fGameOver)\n\t\tCHalfLifeMultiplay::Think();\n}"),
            ):
                path = tree / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            provenance = {
                ctf_rel: {"origin": "op4", "merge_rules": []},
                coop_rel: {"origin": "op4", "merge_rules": []},
            }

            apply_multiplayer_pause_policy(tree, provenance)
            apply_multiplayer_pause_policy(tree, provenance)

            ctf = (tree / ctf_rel).read_text()
            coop = (tree / coop_rel).read_text()
            self.assertEqual(ctf.count("CGameRules::Think();"), 1)
            self.assertIn("else\n\t\tCGameRules::Think();", coop)
            for rel in (ctf_rel, coop_rel):
                self.assertTrue(any(
                    item.get("rule") == "op4-multiplayer-pause-policy-in-derived-rules"
                    for item in provenance[rel]["merge_rules"]))

    def test_advanced_options_override_restores_hierarchy_in_generated_tree(self):
        with tempfile.TemporaryDirectory(prefix="adv-options-override-") as td:
            tree = Path(td)
            provenance = {}
            for language in ("english", "russian"):
                rel = f"gamedir/ui/resource/language/lambda-fix_{language}.utf8.txt"
                target = tree / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((TREE / rel).read_bytes())
                provenance[rel] = {"origin": "bugfixhl", "action": "verbatim"}
            for rel in (
                "src/game/client/client_vgui.cpp",
                "src/game/client/engine_patches_windows.cpp",
                "src/game/server/client.cpp",
                "src/game/client/gameui/options/options_general.cpp",
                "src/game/client/hud.cpp",
            ):
                target = tree / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((TREE / rel).read_bytes())
                provenance[rel] = {"origin": "bugfixhl", "action": "verbatim"}
            picker_rel = "src/game/client/gameui/options/color_picker.cpp"
            picker_path = tree / picker_rel
            picker_path.parent.mkdir(parents=True, exist_ok=True)
            picker_path.write_text(
                "#include <atomic>\n"
                "void CColorPicker::Activate()\n{\n"
                "\tMoveToCenterOfScreen();\n"
                "\tBaseClass::Activate();\n"
                "}\n")
            provenance[picker_rel] = {"origin": "bugfixhl", "action": "verbatim"}
            apply_advanced_options_overrides(tree, provenance)

            combo_rel = "src/game/client/gameui/options/cvar_combo_box.cpp"
            combo = (tree / combo_rel).read_text()
            self.assertIn("if (!pUserData)", combo)
            self.assertIn("ActivateItem(selectedItem);", combo)
            self.assertTrue(any(
                rule.get("rule") == "advanced-options-combobox-null-safe-apply"
                for rule in provenance[combo_rel]["patch_rules"]))

            dialog_rel = "src/game/client/gameui/options/adv_options_dialog.cpp"
            dialog = (tree / dialog_rel).read_text()
            self.assertIn("EnableApplyButton(false);", dialog)
            self.assertIn("AddApplySignalTargets(m_pContent, m_pApplySignalTarget);", dialog)
            self.assertTrue(any(
                rule.get("rule") == "advanced-options-apply-pending-changes"
                for rule in provenance[dialog_rel]["patch_rules"]))

            picker = picker_path.read_text()
            self.assertIn("MoveToCenterOfScreen();", picker)
            self.assertIn("full-screen GameUI viewport", picker)
            self.assertTrue(any(
                rule.get("rule") == "color-picker-viewport-popup-centering"
                for rule in provenance[picker_rel]["merge_rules"]))

            vgui = (tree / "src/game/client/client_vgui.cpp").read_text()
            for token in (
                "BHL_AdvOptions", "BHL_AdvOptions_General", "BHL_AdvOptions_HUD",
                "BHL_AdvOptions_Cross", "BHL_AdvOptions_Multiplayer", "BHL_AdvOptions_About",
                "BHL_AdvOptions_General_Input",
            ):
                self.assertIn(f'Find("{token}")', vgui)
            self.assertIn('g_pVGuiLocalize->AddFile(g_pFullFileSystem, VGUI2_ROOT_DIR "resource/language/lambda-fix_english.txt");', vgui)
            self.assertNotIn('DevMsg("Failed to load Advanced Options localization fallback', vgui)
            general = (tree / "src/game/client/gameui/options/options_general.cpp").read_text()
            self.assertIn('text = Q_stristr(token, "InputSDL") ? L"Raw Input" : L"DirectInput";', general)
            self.assertIn('rec = L"(recommended)";', general)

            dialog = (tree / "src/game/client/gameui/options/adv_options_dialog.cpp").read_text()
            page_kinds = ("General", "HUD", "Crosshair", "Timer", "Multiplayer", "About")
            dialog_constructor = dialog.split("CAdvOptionsDialog::CAdvOptionsDialog", 1)[1].split(
                "void CAdvOptionsDialog::Activate", 1)[0]
            parent_order = [dialog_constructor.index(f"EAdvOptionsPage::{page}")
                            for page in page_kinds]
            self.assertEqual(parent_order, sorted(parent_order))
            self.assertEqual(dialog_constructor.count("new CDeferredAdvOptionsPage("), 6)
            self.assertEqual(dialog_constructor.count("AddPage(m_pDeferredPages["), 6)
            self.assertIn('"#BHL_AdvOptions_Multiplayer"', dialog)
            self.assertIn('AddPage(m_pDeferredPages[3], "#BHL_Timer_Title");', dialog)
            self.assertIn("SetTabWidth(78)", dialog)

            multiplayer = (tree / "src/game/client/gameui/options/options_multiplayer_root.cpp").read_text()
            child_order = [
                multiplayer.index(f"new {class_name}")
                for class_name in (
                    "CChatSubOptions", "CScoreboardSubOptions",
                    "CModelSubOptions", "CMoreSubOptions")
            ]
            self.assertEqual(child_order, sorted(child_order))
            self.assertIn("MoreSubOptions.res",
                          (tree / "src/game/client/gameui/options/options_more.cpp").read_text())
            self.assertIn("MOTD", (tree / "gamedir/ui/resource/options/MoreSubOptions.res").read_text())
            cmake = (tree / "src/game/client/CMakeLists.txt").read_text()
            for source in ("options_multiplayer_root.cpp", "options_more.cpp"):
                self.assertIn(f"gameui/options/{source}", cmake)
            self.assertEqual(
                provenance["src/game/client/gameui/options/options_more.cpp"]["origin"],
                "local-ui")

    def test_02_every_provenance_entry_matches_disk(self):
        bad = []
        for rel, rec in self.prov["files"].items():
            f = TREE / rel
            if not f.is_file():
                bad.append(f"missing {rel}")
            elif sha256(f) != rec["sha256"]:
                bad.append(f"sha {rel}")
        self.assertEqual(bad, [], "provenance mismatch: " + ", ".join(bad[:5]))

    def test_03_no_conflict_markers_in_tree(self):
        bad = []
        for p in TREE.rglob("*"):
            if not p.is_file() or p.suffix not in (".cpp", ".h", ".txt", ".cmake", ".json"):
                continue
            try:
                t = p.read_text(errors="surrogateescape")
            except OSError:
                continue
            # Real conflict markers start a line; upstream BHL legitimately
            # contains ">>>>>>>>" banner strings in update_installer.cpp.
            if any(line.startswith(("<<<<<<< ", ">>>>>>> "))
                   for line in t.splitlines()):
                bad.append(str(p.relative_to(TREE)))
        self.assertEqual(bad, [])

    def test_04_driver_check_passes(self):
        r = subprocess.run(
            [sys.executable, "-m", "merge.bhl_base", "--check", "--out", "bhl-op4"],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("BHL-BASE PROVENANCE OK", r.stdout)

    def test_05_every_cmake_wired_source_compiled_clean(self):
        self.require_compile_status()
        errors = []
        for rel, srcs in self.prov["cmake"].items():
            side = "server" if "server" in rel else "client"
            cmake_text = (TREE / rel).read_text()
            for s in srcs:
                if s not in cmake_text:
                    errors.append(f"not in CMake: {s}")
                key = posixpath.normpath(f"src/game/{side}/{s}")
                rec = self.status["files"].get(key)
                if not rec or not rec["ok"]:
                    errors.append(f"did not compile: {key}")
        self.assertEqual(errors, [])

    def test_06_all_op4_weapons_compile_into_elf32_objects(self):
        self.require_compile_status()
        weapons = [k for k in self.status["files"]
                   if k.startswith("src/game/server/op4/dlls/weapons/")]
        self.assertEqual(len(weapons), 15)
        failed = [k for k in weapons if not self.status["files"][k]["ok"]]
        self.assertEqual(failed, [])
        self.assertIn("x86-linux-gnu", self.status["target"])

    def test_07_verbatim_bhl_files_still_match_pinned_upstream(self):
        upstream = ROOT / ".cache/upstreams/bugfixhl"
        if not upstream.is_dir():
            self.skipTest("pinned BHL cache not present (run: make fetch)")
        verbatim = [(rel, rec) for rel, rec in self.prov["files"].items()
                    if rec["action"] in ("verbatim", "verbatim+edit")
                    and rec["origin"] == "bugfixhl"]
        self.assertEqual(len(verbatim), self.prov["base"]["verbatim_files"])
        self.assertGreaterEqual(len(verbatim), 598)  # Most BHL files remain byte-for-byte upstream
        bad = []
        for rel, rec in verbatim:
            src = upstream / rel
            if rec["action"] == "verbatim+edit":
                # Intentional, recorded edits: must differ from upstream and say why.
                self.assertTrue(rec.get("edited_after_import"), rel)
                continue
            if not src.is_file() or sha256(src) != rec["sha256"]:
                bad.append(rel)
        self.assertEqual(bad, [], "BHL base files altered: " + ", ".join(bad[:5]))

    def test_08_merged_headers_carry_both_bhl_and_op4(self):
        checks = {
            "src/game/server/weapons.h": ("BULLET_PLAYER_EAGLE", "OP4-MERGE", "class CBasePlayerWeapon"),
            "src/game/server/cdll_dll.h": ("WEAPON_DISPLACER", "WEAPON_SUIT"),
            "src/common/const.h": ("WATERLEVEL_HEAD", "OP4-MERGE"),
            "src/game/server/skill.h": ("plrDmgSpore", "skilldata_t"),
            "src/game/server/player.h": ("ammo_762", "class CBasePlayer"),
            "src/game/server/gamerules.h": ("IsCTF", "class CGameRules"),
        }
        for rel, markers in checks.items():
            text = (TREE / rel).read_text()
            for marker in markers:
                self.assertIn(marker, text, f"{rel} missing {marker}")

    def test_09_glue_is_explicitly_labelled(self):
        h = (TREE / "src/game/server/op4/op4_compat.h").read_text()
        self.assertIn("NOT BugfixedHL", h)
        self.assertIn("does not reimplement", h)
        for rel in self.prov["glue_files"]:
            self.assertEqual(self.prov["files"][rel]["origin"], "this-repo")

    def test_11_base_tree_fingerprint_matches_disk(self):
        bhl_files = {r: v for r, v in self.prov["files"].items()
                     if v["origin"] == "bugfixhl"}
        digest = hashlib.sha256(
            "\n".join(f"{r}  {sha256(TREE / r)}" for r in sorted(bhl_files)).encode()
        ).hexdigest()
        self.assertEqual(digest, self.prov["base"]["tree_sha256"])
        # Every BHL file is either byte-identical or has a NAMED merge rule.
        # The exact split grows as weapon-scoped merges are added.
        self.assertEqual(self.prov["base"]["verbatim_files"]
                         + self.prov["base"]["merged_files"], 687)
        self.assertGreaterEqual(self.prov["base"]["merged_files"], 16)
        self.assertEqual(len(bhl_files), 687)

    def test_12_verbatim_bhl_server_sources_compile(self):
        self.require_compile_status()
        bb = self.status["bhl_base"]
        self.assertGreaterEqual(bb["total"], 106)
        self.assertGreaterEqual(bb["clean"], 100)
        for rel in bb["files"]:
            rec = self.prov["files"][rel]
            self.assertEqual(rec["origin"], "bugfixhl", rel)
            # PORT_STATUS is historical; newly merged files no longer have
            # the same content as when this isolated translation was recorded.
            if rec["action"] == "bhl+op4-merge":
                self.assertTrue(rec.get("merge_rules"), rel)
                continue
            # A named, recorded edit is allowed (see edited_after_import).
            self.assertIn(rec["action"], ("verbatim", "verbatim+edit"), rel)
            if rec["action"] == "verbatim+edit":
                self.assertTrue(rec.get("edited_after_import"), rel)

    def test_13_op4_server_network_compat(self):
        checks = {
            "src/game/server/cdll_dll.h": ("MAX_WEAPONS 64", "MAX_WEAPON_SLOTS     7"),
            "src/game/server/weapons.h": ("MAX_WEAPONS 64",),
            "src/game/server/client.cpp": ("cd->iuser4 = statePlayer->m_iItems;", "cd->vuser2.y = pl->ammo_spores;", "cd->vuser2.z = pl->ammo_762;"),
            "src/game/server/player.cpp": ('ammo_spores = AmmoInventory(GetAmmoIndex("spores"));', 'ammo_762 = AmmoInventory(GetAmmoIndex("762"));'),
            "src/common/entity_state.h": ("weapondata[64]",),
            "src/game/client/entity.cpp": ("MAX_WEAPONS * sizeof(weapon_data_t)",),
            "src/game/client/hud.cpp": ('pfnHookUserMsg((char *)"Weapons"',),
            "src/game/client/hud_update.cpp": ("g_bOP4WeaponBits",),
            "src/game/client/op4/op4_client_prediction.cpp":
                ("OP4_MsgFunc_Weapons", "g_bOP4WeaponBits"),
        }
        for rel, markers in checks.items():
            text = (TREE / rel).read_text()
            for marker in markers:
                self.assertIn(marker, text, f"{rel} missing {marker}")

    def test_14_op4_client_prediction_registry(self):
        checks = {
            "src/game/client/hl/hl_weapons.cpp": (
                "CBasePlayerItem::ItemInfoArray[info.iId] = info;",
                "AddAmmoNameToAmmoRegistry(info.pszAmmo1, weaponName);",
                "player.ammo_spores = (int)from->client.vuser2.y;",
                "player.ammo_762 = (int)from->client.vuser2.z;",
                "player.m_iItems = (unsigned int)from->client.iuser4;",
                "g_pWpns[MAX_WEAPONS]", "for (i = 0; i < MAX_WEAPONS; i++)",
                "OP4_ResetAmmoRegistry();"),
            "src/game/client/op4/op4_client_prediction.cpp": (
                "CBasePlayerItem::AmmoInfoArray[MAX_AMMO_SLOTS]",
                "OP4_GetAmmoIndex", "OP4_ResetAmmoRegistry",
                "OP4_MsgFunc_OldWeapon", "OP4_MsgFunc_HudColor"),
            "src/game/client/hl/hl_baseentity.cpp": ("OP4_GetAmmoIndex",),
            "src/game/server/weapons.h": ("WeaponName; // OP4-MERGE",),
            "src/game/client/hud.cpp": (
                '"Weapons", OP4_MsgFunc_Weapons',
                '"OldWeapon", OP4_MsgFunc_OldWeapon',
                '"HudColor", OP4_MsgFunc_HudColor'),
            "src/game/client/hud_msg.cpp": ("OP4_ResetNetworkState();",),
            "src/game/client/entity.cpp": ("OP4 CTF items",),
        }
        for rel, markers in checks.items():
            text = (TREE / rel).read_text()
            for marker in markers:
                self.assertIn(marker, text, f"{rel} missing {marker}")

    def test_16_modified_bhl_client_sources_compile(self):
        self.require_compile_status()
        client = self.status.get("client_bhl", {})
        self.assertEqual(client.get("total"), 2)
        self.assertEqual(client.get("clean"), 2)
        self.assertTrue(client["files"]["src/game/client/hud/ag/ag_ctf.cpp"]["ok"])
        self.assertTrue(client["files"]["src/game/client/player_info.cpp"]["ok"])

    def test_15_merged_delta_and_audit_assets(self):
        delta = (ROOT / "data/delta.lst").read_text()
        for marker in ("DEFINE_DELTA( iuser4, DT_INTEGER, 8, 1.0 )",
                       "DEFINE_DELTA( m_iId, DT_INTEGER, 6, 1.0 )",
                       "DEFINE_DELTA( health, DT_SIGNED | DT_FLOAT, 11, 1.0 )",
                       "DEFINE_DELTA( eflags, DT_INTEGER, 2, 1.0 )"):
            self.assertIn(marker, delta)
        setup = (ROOT / "tools/packaging/setup_op4_media.bat").read_text()
        self.assertIn("gearbox\\media", setup)
        self.assertNotIn("valve\\media", setup.lower())

    def test_10_port_pending_matches_documented_count(self):
        wired = set()
        for rel, srcs in self.prov["cmake"].items():
            side = "server" if "server" in rel else "client"
            wired.update(posixpath.normpath(f"src/game/{side}/{s}")
                         for s in srcs)
        pending = sorted(
            str(p.relative_to(TREE)) for p in TREE.rglob("*.cpp")
            if "/op4/" in str(p.relative_to(TREE))
            and "reference" not in p.parts
            and str(p.relative_to(TREE)) not in wired)
        self.assertEqual(len(pending), self.prov["port_pending"]["count"])
        self.assertEqual(pending, self.prov["port_pending"]["files"])


if __name__ == "__main__":
    unittest.main()
