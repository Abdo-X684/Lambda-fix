"""OP4 weapon integration tests (weapon scope ONLY).

TEST KIND: **build / link / source-level verification, NOT an in-game test.**
This module never claims a weapon works inside Half-Life. It proves that each
merged OP4 weapon is:

  * registered by the server's W_Precache() (ItemInfoArray / WeaponList),
  * hooked by the client's Game_HookEvents() to its playback-event script,
  * backed by verbatim pinned OP4 event bodies, including the native
    Pipewrench sound path,
  * present as a real, non-empty ELF32 symbol in client.so / hl.so,
  * covered by a declared, named BHL merge rule,
  * linked with zero unresolved own-build symbols.

In-game firing/reload/animation/sound proof requires the GoldSrc engine and
legal OP4 assets, which this sandbox does not have. That is recorded in
build-evidence/bhl-base/RUNTIME_ENVIRONMENT.md and is NOT claimed here.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from merge import op4_weapon_events as wev

ROOT = Path(__file__).resolve().parent.parent
TREE = ROOT / "bhl-op4"
EVIDENCE = ROOT / "build-evidence" / "bhl-base"
CLIENT = EVIDENCE / "client.so"
SERVER = EVIDENCE / "hl.so"
PROV = TREE / "PROVENANCE.json"

TEST_KIND = "build+link+source (NOT in-game)"


def _brace_block(text: str, start: int) -> str:
    brace = text.index("{", start)
    depth = 0
    for i in range(brace, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    raise RuntimeError("unbalanced braces")


def _weapon_function_bodies(text: str) -> dict[str, str]:
    """Extract out-of-line weapon method bodies for source-to-source auditing."""
    signature = re.compile(
        r"(?m)^\s*(?:(?:virtual|inline|static|constexpr)\s+)*"
        r"(?:[\w:<>*&~]+\s+)+((?:\w+::)+~?\w+)\s*"
        r"\([^;{}]*\)\s*(?:const\s*)?(?:override\s*)?\{")
    bodies = {}
    for match in signature.finditer(text):
        name = match.group(1)
        body_start = text.index("{", match.start())
        body = _brace_block(text, body_start)
        bodies[name] = re.sub(r"\s+", "", body)
    return bodies


def _normalize_weapon_compat_body(filename: str, name: str, body: str) -> str:
    """Undo only known BHL API spelling adaptations before parity comparison."""
    replacements = {
        ("CDisplacer.cpp", "CDisplacer::AltFireThink"): {
            "((CBaseEntity*)GET_PRIVATE(EntSelectSpawnPoint(m_pPlayer)))":
                "GET_PRIVATE<CBaseEntity>(EntSelectSpawnPoint(m_pPlayer))",
        },
        ("CDisplacerBall.cpp", "CDisplacerBall::BallTouch"): {
            "(int)CTFTeam::BlackMesa": "CTFTeam::BlackMesa",
            "(int)CTFTeam::OpposingForce": "CTFTeam::OpposingForce",
        },
        ("CGrapple.cpp", "CGrapple::PrimaryAttack"): {
            "OP4_Normalized(pTarget->pev->velocity)": "pTarget->pev->velocity.Normalize()",
            "OP4_Normalized(m_pPlayer->pev->velocity)": "m_pPlayer->pev->velocity.Normalize()",
            "((CBaseEntity*)GET_PRIVATE(tr.pHit))": "GET_PRIVATE<CBaseEntity>(tr.pHit)",
        },
        ("CGrappleTip.cpp", "CGrappleTip::FlyThink"): {
            "OP4_Normalized(pev->velocity)": "pev->velocity.Normalize()",
        },
        ("CShockBeam.cpp", "CShockBeam::BallTouch"): {
            "OP4_Normalized(pev->velocity)": "pev->velocity.Normalize()",
        },
        ("CSpore.cpp", "CSpore::IgniteThink"): {
            "OP4_Normalized(pev->velocity)": "pev->velocity.Normalize()",
        },
        ("CSpore.cpp", "CSpore::FlyThink"): {
            "OP4_Normalized(pev->velocity)": "pev->velocity.Normalize()",
        },
    }.get((filename, name), {})
    for current, reference in replacements.items():
        if current not in body:
            raise AssertionError(f"expected compatibility adaptation missing: {filename}:{name}: {current}")
        body = body.replace(current, reference)
    return body


class Op4WeaponIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for p in (CLIENT, SERVER, PROV,
                  TREE / "src/game/server/weapons.cpp",
                  TREE / "src/game/client/hl/hl_events.cpp",
                  TREE / "src/game/client/op4/op4_weapon_events.cpp"):
            if not p.is_file():
                raise unittest.SkipTest(f"missing {p}")
        cls.prov = json.loads(PROV.read_text())
        cls.weapons_cpp = (TREE / "src/game/server/weapons.cpp").read_text()
        cls.hl_events = (TREE / "src/game/client/hl/hl_events.cpp").read_text()
        cls.ev_cpp = (TREE / "src/game/client/op4/op4_weapon_events.cpp").read_text()
        cls.ev_h = (TREE / "src/game/client/op4/op4_weapon_events.h").read_text()
        upstream_ev = wev.OP4 / "cl_dll" / "ev_hldm.cpp"
        cls.upstream_ev = upstream_ev.read_text() if upstream_ev.is_file() else None
        cls.bodies_sha = json.loads(
            (ROOT / "tests/fixtures/op4_weapon_events.json").read_text())["bodies"]
        cls.client_def = subprocess.run(
            ["nm", "--defined-only", str(CLIENT)], capture_output=True,
            text=True, check=True).stdout
        cls.server_def = subprocess.run(
            ["nm", "--defined-only", str(SERVER)], capture_output=True,
            text=True, check=True).stdout
        cls.manifest = json.loads((EVIDENCE / "MANIFEST.json").read_text())

    def test_all_weapon_method_bodies_match_pinned_op4(self):
        """Audit every extracted method body; only explicit API adapters may differ."""
        merged = TREE / "src/game/server/op4/dlls/weapons"
        golden = json.loads(
            (ROOT / "tests/fixtures/op4_weapon_method_bodies.json").read_text())
        self.assertEqual(golden["upstream"],
                         "twhl-community/halflife-op4-updated@5368be7f8eba14b05236c7c52ad5f6b11fd95e55")
        merged_files = {p.name for p in merged.iterdir() if p.is_file()}
        self.assertEqual(merged_files, set(golden["files"]))
        self.assertEqual(len(merged_files), 30)  # 15 .cpp/.h pairs

        body_count = 0
        body_differences = []
        safety_methods = golden.get("bhl_safety_methods_sha256", {})
        for filename, expected_methods in golden["methods_sha256"].items():
            merged_bodies = _weapon_function_bodies((merged / filename).read_text())
            pinned_safety = safety_methods.get(filename, {})
            self.assertEqual(set(expected_methods) | set(pinned_safety), set(merged_bodies), filename)
            body_count += len(expected_methods)
            for name, actual in merged_bodies.items():
                actual_hash = hashlib.sha256(actual.encode()).hexdigest()
                if name in pinned_safety:
                    # These are deliberately documented BHL safety/save-load
                    # adaptations, pinned independently rather than normalized
                    # away as if they were verbatim upstream.
                    self.assertEqual(actual_hash, pinned_safety[name],
                                     f"BHL safety adaptation drift: {filename}:{name}")
                    if name in expected_methods and actual_hash != expected_methods[name]:
                        body_differences.append((filename, name))
                    continue

                expected_hash = expected_methods[name]
                if actual_hash != expected_hash:
                    body_differences.append((filename, name))
                normalized = _normalize_weapon_compat_body(filename, name, actual)
                self.assertEqual(
                    hashlib.sha256(normalized.encode()).hexdigest(),
                    expected_hash,
                    f"unapproved method-body difference: {filename}:{name}")

        self.assertEqual(body_count, golden["method_count"])
        self.assertEqual(body_count, 169)
        self.assertEqual(body_differences, [
            ("CDisplacer.cpp", "CDisplacer::AltFireThink"),
            ("CDisplacerBall.cpp", "CDisplacerBall::BallTouch"),
            ("CDisplacerBall.cpp", "CDisplacerBall::KillThink"),
            ("CDisplacerBall.cpp", "CDisplacerBall::ArmBeam"),
            ("CGrapple.cpp", "CGrapple::PrimaryAttack"),
            ("CGrapple.cpp", "CGrapple::CreateEffect"),
            ("CGrapple.cpp", "CGrapple::UpdateEffect"),
            ("CGrappleTip.cpp", "CGrappleTip::FlyThink"),
            ("CShockBeam.cpp", "CShockBeam::BallTouch"),
            # Keep server player FOV and predicted pev->fov synchronized.
            ("CSniperRifle.cpp", "CSniperRifle::ToggleZoom"),
            ("CSpore.cpp", "CSpore::IgniteThink"),
            ("CSpore.cpp", "CSpore::FlyThink"),
        ])

        compat = (TREE / "src/game/server/op4/op4_compat.h").read_text()
        normalize = compat.split("inline Vector OP4_Normalized(", 1)[1].split("\n}", 1)[0]
        self.assertIn("if (length == 0)", normalize)
        self.assertIn("return Vector(0, 0, 1);", normalize)
        self.assertIn("length = 1 / length;", normalize)

    def test_01_server_registers_each_weapon(self):
        """W_Precache must precache every merged OP4 weapon (else no WeaponList)."""
        for w in wev.WEAPONS:
            with self.subTest(weapon=w["cls"]):
                needle = f'UTIL_PrecacheOtherWeapon("{w["cls"]}");'
                self.assertIn(needle, self.weapons_cpp,
                              f"{w['cls']} is compiled but NOT registered")
                if w["ammo"]:
                    self.assertIn(f'UTIL_PrecacheOther("{w["ammo"]}");',
                                  self.weapons_cpp)
                for snd in w.get("sounds", []):
                    self.assertIn(f'PRECACHE_SOUND("{snd}");', self.weapons_cpp,
                                  f"{w['cls']}: missing weapon sound precache")
        # No BHL weapon registration was removed.
        for bhl_w in ("weapon_crowbar", "weapon_9mmhandgun", "weapon_9mmAR",
                      "weapon_357", "weapon_gauss", "weapon_rpg",
                      "weapon_crossbow", "weapon_egon", "weapon_hornetgun"):
            with self.subTest(bhl_weapon=bhl_w):
                self.assertIn(f'UTIL_PrecacheOtherWeapon("{bhl_w}");',
                              self.weapons_cpp)

    def test_02_client_hooks_each_weapon_event(self):
        """Game_HookEvents must route each OP4 .sc script to its callback."""
        hooked = [w for w in wev.WEAPONS if w["event"]]
        self.assertGreater(len(hooked), 0)
        for w in hooked:
            with self.subTest(weapon=w["cls"]):
                self.assertIn(f'void {w["func"]}(struct event_args_s *args);',
                              self.hl_events, "missing extern \"C\" declaration")
                self.assertIn(
                    f'gEngfuncs.pfnHookEvent("{w["event"]}", {w["func"]});',
                    self.hl_events, "event script is never hooked")
        # No BHL event hook was removed.
        for bhl_ev in ("events/glock1.sc", "events/mp5.sc",
                       "events/gauss.sc", "events/snarkfire.sc",
                       "events/vehicle.sc"):
            with self.subTest(bhl_event=bhl_ev):
                self.assertIn(bhl_ev, self.hl_events)

    def test_03_event_bodies_match_pinned_op4_verbatim(self):
        """Callbacks are copied byte-for-byte at the function-body level from pinned OP4."""
        for w in wev.WEAPONS:
            if not w["func"]:
                continue
            with self.subTest(weapon=w["cls"]):
                # The shipped glue is compared by sha256 to a pinned or
                # explicitly adapted golden body, so CI can verify it without
                # .cache/.
                m = re.search(r"^void " + re.escape(w["func"]) +
                              r"\(.*?\)\s*\{", self.ev_cpp, re.M | re.S)
                self.assertIsNotNone(m, "shipped event body missing")
                shipped = _brace_block(self.ev_cpp, m.start()).strip()
                self.assertGreater(len(shipped), 400,
                                   "body suspiciously short (possible stub)")
                self.assertEqual(
                    hashlib.sha256(shipped.encode()).hexdigest(),
                    self.bodies_sha[w["func"]],
                    "shipped body differs from its pinned/adapted golden body")
                # Compare every callback, including Pipewrench, directly with
                # the pinned OP4 Updated body when the checkout is available.
                if self.upstream_ev is not None:
                    um = re.search(r"^void " + re.escape(w["func"]) +
                                   r"\(.*?\)\s*\{", self.upstream_ev,
                                   re.M | re.S)
                    self.assertIsNotNone(um, "upstream body missing")
                    expected_body = _brace_block(self.upstream_ev, um.start()).strip()
                    self.assertEqual(shipped, expected_body,
                                     "shipped body differs from pinned OP4 Updated")
        for w in wev.WEAPONS:
            for en in w["enums"]:
                with self.subTest(enum=en):
                    self.assertTrue(
                        f"enum {en}" in self.ev_h
                        or f"enum class {en}" in self.ev_h,
                        f"missing verbatim enum {en}")
            for decl in w.get("defines", []):
                with self.subTest(define=decl):
                    self.assertIn(decl, self.ev_h)
        for name in wev.BULLET_TYPES:
            with self.subTest(bullet=name):
                self.assertIn(name, self.ev_h)

    def test_04_merges_are_declared_by_name(self):
        files = self.prov["files"]
        expected = {
            "src/game/server/weapons.cpp": ("op4-wprecache-op4-weapons",),
            "src/game/client/hl/hl_events.cpp": (
                "op4-client-weapon-event-decls",
                "op4-client-weapon-event-hooks"),
        }
        for rel, rules in expected.items():
            with self.subTest(file=rel):
                rec = files[rel]
                self.assertEqual(rec["origin"], "bugfixhl")
                self.assertEqual(rec["action"], "bhl+op4-merge")
                got = {r if isinstance(r, str) else r["rule"]
                       for r in rec.get("merge_rules", [])}
                for rule in rules:
                    self.assertIn(rule, got)
        glued = set(self.prov["glue_files"])
        for rel in ("src/game/client/op4/op4_weapon_events.h",
                    "src/game/client/op4/op4_weapon_events.cpp"):
            self.assertIn(rel, glued)
            self.assertEqual(files[rel]["origin"], "this-repo")
        wired = set(self.prov["cmake"]["src/game/client/CMakeLists.txt"])
        self.assertIn("op4/op4_weapon_events.cpp", wired)

    def test_05_elf32_symbols_are_real_and_non_empty(self):
        """client.so owns the event callback; hl.so owns the weapon class."""
        for w in wev.WEAPONS:
            if not w["func"]:
                continue
            with self.subTest(weapon=w["cls"]):
                self.assertIn(f" T {w['func']}\n", self.client_def,
                              f"{w['func']} not defined in client.so")
        for w in wev.WEAPONS:
            cname = w["cxx_class"]
            demangled = subprocess.run(
                ["c++filt"], input=self.server_def, capture_output=True,
                text=True, check=True).stdout
            self.assertIn(f"{cname}::Spawn()", demangled,
                          f"{cname}::Spawn missing from hl.so")
        if shutil.which("objdump"):
            for w in wev.WEAPONS:
                if not w["func"]:
                    continue
                out = subprocess.run(
                    ["objdump", "-d", f"--disassemble={w['func']}", str(CLIENT)],
                    capture_output=True, text=True, check=True).stdout
                insns = [ln for ln in out.splitlines()
                         if "\t" in ln and ln.split("\t")[0].strip().endswith(":")]
                self.assertGreater(len(insns), 8,
                                   f"{w['func']} is an empty stub")

    def test_06_link_has_no_own_build_gaps(self):
        lib = self.manifest.get("libraries", self.manifest)
        for name in ("client.so", "hl.so"):
            with self.subTest(lib=name):
                self.assertTrue(lib[name]["elf32"])
                self.assertEqual(lib[name]["unresolved_own_build_symbols"], [])

    def test_08_generator_import_does_not_need_the_upstream_cache(self):
        """Regression: CI checks out a clean clone without .cache/upstreams."""
        import importlib
        saved = wev.OP4
        try:
            wev.OP4 = ROOT / "tests/fixtures/__no_such_upstream__"
            importlib.reload(wev)  # must not raise FileNotFoundError
            self.assertTrue(callable(wev.weapon_events))
            self.assertEqual(len(wev.WEAPONS), 10)
        finally:
            wev.OP4 = saved
            importlib.reload(wev)

    def test_07_this_is_not_an_in_game_test(self):
        """Guard against accidentally claiming runtime proof."""
        env = json.loads((EVIDENCE / "RUNTIME_ENVIRONMENT.json").read_text())
        self.assertIn(env.get("verdict"), ("NOT EXECUTABLE", "not executable"),
                      "runtime environment changed; re-evaluate in-game evidence")
        self.assertEqual(TEST_KIND, "build+link+source (NOT in-game)")


if __name__ == "__main__":
    unittest.main()
