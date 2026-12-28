"""Exercise the real CPushable::Move body with a tiny engine mock.

This is not a GoldSrc physics or scheduling test.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'bhl-op4/src/game/server'

class ObjectBoostTests(unittest.TestCase):
    def test_bhl_pushable_toggles_between_legacy_and_anniversary(self):
        compiler = shutil.which('g++')
        if not compiler:
            self.skipTest('g++ missing')
        source = (SERVER / 'func_break.cpp').read_text()
        start = source.index('void CPushable ::Move(')
        end = source.index('\n#if 0', start)
        body = source[start:end]
        cpp = r"""
#include <cmath>
#include <cstdlib>
#include <cassert>
struct Vector {
    float x, y, z;
    Vector(float a=0, float b=0, float c=0): x(a), y(b), z(c) {}
    float& operator[](int i) { return (&x)[i]; }
    const float& operator[](int i) const { return (&x)[i]; }
};
struct entvars_t { int flags=0, button=0, waterlevel=0; entvars_t *groundentity=nullptr; Vector velocity; };
#define FL_ONGROUND 1
#define IN_USE 4
#define IN_FORWARD 8
#define FBitSet(a,b) ((a)&(b))
#define VARS(x) (x)
#define ENT(x) (x)
#define CHAN_WEAPON 0
#define ATTN_NORM 0
#define EMIT_SOUND(...) ((void)0)
#define STOP_SOUND(...) ((void)0)
#define RANDOM_LONG(a,b) (0)
struct cvar_t { float value; };
cvar_t sv_pushable_fixed_tick_fudge = {15.0f};
struct Globals { float time=0, frametime=1.0f/60.0f; } globals;
Globals *gpGlobals = &globals;
struct CBaseEntity { entvars_t *pev=nullptr; virtual bool IsPlayer() { return false; } };
struct CBasePlayer : CBaseEntity { int m_bObjectBoostEnabled=1; bool IsPlayer() override { return true; } };
struct CPushable : CBaseEntity {
    float m_soundTime=0, maxSpeed=400; int m_lastSound=0;
    const char* m_soundNames[3]={"","",""};
    float MaxSpeed() { return maxSpeed; }
    void Move(CBaseEntity*, int);
};
""" + body + r"""
int main() {
    entvars_t boxVars, playerVars; CPushable box; CBasePlayer p;
    box.pev=&boxVars; p.pev=&playerVars;
    playerVars.flags=FL_ONGROUND; playerVars.button=IN_USE;
    gpGlobals->frametime=0.05f;

    // Enabled: legacy GoldSrc per-call accumulation, uncapped pull, and copy back.
    p.m_bObjectBoostEnabled=1;
    playerVars.velocity=Vector(100,0,0); boxVars.velocity=Vector(0,0,0);
    box.Move(&p, 0);
    assert(boxVars.velocity.x == 100); assert(playerVars.velocity.x == 100);
    boxVars.velocity=Vector(1000,0,0); playerVars.velocity=Vector(100,0,0);
    box.Move(&p, 0);
    assert(boxVars.velocity.x == 1100);

    // Disabled: 25th Anniversary frametime scaling, speed cap, no pull copy.
    p.m_bObjectBoostEnabled=0; gpGlobals->frametime=0.1f;
    playerVars.velocity=Vector(100,0,0); boxVars.velocity=Vector(0,0,0);
    box.Move(&p, 0);
    assert(std::fabs(boxVars.velocity.x - 150.0f) < 0.01f);
    assert(playerVars.velocity.x == 100);
    boxVars.velocity=Vector(1000,0,0); playerVars.velocity=Vector(100,0,0);
    box.Move(&p, 0);
    assert(boxVars.velocity.x == 400);

    // Disabled: holding use blocks Touch push. Enabled: legacy allows it.
    boxVars.velocity=Vector(0,0,0); playerVars.velocity=Vector(100,0,0);
    box.Move(&p, 1);
    assert(boxVars.velocity.x == 0);
    p.m_bObjectBoostEnabled=1;
    box.Move(&p, 1);
    assert(boxVars.velocity.x == 100);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / 'probe.cpp'; binary = Path(d) / 'probe'
            src.write_text(cpp)
            result = subprocess.run([compiler, '-std=c++17', str(src), '-o', str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_bhl_server_object_boost_preference_and_generator_wiring(self):
        header = (SERVER / 'player.h').read_text()
        player = (SERVER / 'player.cpp').read_text()
        func_break = (SERVER / 'func_break.cpp').read_text()
        self.assertIn('BOOL m_bObjectBoostEnabled = TRUE;', header)
        self.assertNotIn('m_bPushBoostArmed', header + player + func_break)
        self.assertNotIn('m_vecPushBoost', header + player + func_break)
        self.assertNotIn('m_hPushBoostSource', header + player + func_break)
        self.assertIn('DEFINE_FIELD(CBasePlayer, m_bObjectBoostEnabled, FIELD_BOOLEAN)', player)
        self.assertIn('cl_object_boost', player)
        self.assertIn('pfnSetPhysicsKeyValue(edict(), "ob", m_bObjectBoostEnabled ? "1" : "0")', player)
        self.assertIn('const bool objectBoost = !player || player->m_bObjectBoostEnabled;', func_break)
        self.assertIn('Legacy GoldSrc: add momentum on every call', func_break)
        self.assertIn('Pinned OP4 Updated / 25th Anniversary behavior.', func_break)
        client = (ROOT / 'bhl-op4/src/game/client/hud.cpp').read_text()
        general = (ROOT / 'bhl-op4/src/game/client/gameui/options/options_general.cpp').read_text()
        self.assertIn('FCVAR_USERINFO', client[client.index('ConVar cl_object_boost'):client.index('ConVar cl_object_boost') + 250])
        self.assertIn('m_pObjectBoost->ApplyChanges()', general)
        self.assertIn('m_pObjectBoost->ResetData()', general)
        self.assertIn('op4-object-boost.patch', (ROOT / 'merge/bhl_base.py').read_text())

    def test_op4_prepared_pushable_toggles_between_legacy_and_anniversary(self):
        """Compile the prepared CPushable code and check both runtime modes."""
        compiler = shutil.which('g++')
        if not compiler:
            self.skipTest('g++ missing')
        upstream = ROOT / '.cache/upstreams/op4/dlls/func_break.cpp'
        if not upstream.is_file():
            self.skipTest('pinned OP4 SDK not present (run: make fetch)')
        import sys
        sys.path.insert(0, str(ROOT / 'tools'))
        from patch_op4_pushable import patch_text
        patched, errors = patch_text(upstream.read_text())
        self.assertEqual(errors, [])
        start = patched.index('static bool CPushable_ObjectBoostEnabled')
        end = patched.index('\n#if 0\nvoid CPushable::StopSound()', start)
        body = patched[start:end]
        cpp = r"""
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <cassert>
struct Vector {
    float x, y, z;
    Vector(float a=0, float b=0, float c=0): x(a), y(b), z(c) {}
    float& operator[](int i) { return (&x)[i]; }
    const float& operator[](int i) const { return (&x)[i]; }
    bool operator!=(const Vector& o) const { return x!=o.x || y!=o.y || z!=o.z; }
};
Vector g_vecZero;
struct edict_t { int dummy; };
struct entvars_t { int flags=0, button=0, waterlevel=0, spawnflags=0; entvars_t *groundentity=nullptr; Vector velocity; };
#define FL_ONGROUND 1
#define FL_CLIENT 2
#define IN_USE 4
#define IN_FORWARD 8
#define SF_PUSH_BREAKABLE 16
#define FBitSet(a,b) ((a)&(b))
#define VARS(x) (x)
#define ENT(x) ((edict_t*)(x))
typedef int USE_TYPE;
#define CHAN_WEAPON 0
#define ATTN_NORM 0
#define EMIT_SOUND(...) ((void)0)
#define STOP_SOUND(...) ((void)0)
#define RANDOM_LONG(a,b) (0)
const char* g_obValue = "1";
struct EngineFuncs { const char* (*pfnGetPhysicsKeyValue)(const edict_t*, const char*); } g_engfuncs;
static const char* GetPhysicsKeyValue(const edict_t*, const char*) { return g_obValue; }
struct cvar_t { float value; };
cvar_t sv_pushable_fixed_tick_fudge = {15.0f};
struct Globals { float time=0, frametime=1.0f/60.0f; } globals;
Globals *gpGlobals = &globals;
static bool FClassnameIs(entvars_t*, const char*) { return false; }
struct CBaseEntity { entvars_t *pev=nullptr; virtual bool IsPlayer() { return false; } };
struct CBreakable : CBaseEntity { void Use(CBaseEntity*, CBaseEntity*, USE_TYPE, float) {} };
struct CPushable : CBreakable {
    float m_soundTime=0, maxSpeed=400; int m_lastSound=0;
    const char* m_soundNames[3]={"","",""};
    float MaxSpeed() { return maxSpeed; }
    void Use(CBaseEntity*, CBaseEntity*, USE_TYPE, float);
    void Touch(CBaseEntity*);
    void Move(CBaseEntity*, bool);
};
struct Player : CBaseEntity { bool IsPlayer() override { return true; } };
""" + body + r"""
int main() {
    g_engfuncs.pfnGetPhysicsKeyValue = GetPhysicsKeyValue;
    entvars_t boxVars, playerVars; CPushable box; Player p;
    box.pev=&boxVars; p.pev=&playerVars;
    playerVars.flags=FL_ONGROUND|FL_CLIENT; playerVars.button=IN_USE;
    gpGlobals->frametime=0.05f;

    // Enabled: legacy GoldSrc per-call accumulation, uncapped pull, and copy back.
    g_obValue="1";
    playerVars.velocity=Vector(100,0,0); boxVars.velocity=Vector(0,0,0);
    box.Move(&p, false);
    assert(boxVars.velocity.x == 100); assert(playerVars.velocity.x == 100);
    boxVars.velocity=Vector(1000,0,0); playerVars.velocity=Vector(100,0,0);
    box.Move(&p, false);
    assert(boxVars.velocity.x == 1100);

    // Disabled: 25th Anniversary frametime scaling, speed cap, no pull copy.
    g_obValue="0"; gpGlobals->frametime=0.1f;
    playerVars.velocity=Vector(100,0,0); boxVars.velocity=Vector(0,0,0);
    box.Move(&p, false);
    assert(std::fabs(boxVars.velocity.x - 150.0f) < 0.01f);
    assert(playerVars.velocity.x == 100);
    boxVars.velocity=Vector(1000,0,0); playerVars.velocity=Vector(100,0,0);
    box.Move(&p, false);
    assert(boxVars.velocity.x == 400);

    // Disabled: holding use blocks Touch push. Enabled: legacy allows it.
    boxVars.velocity=Vector(0,0,0); playerVars.velocity=Vector(100,0,0);
    box.Move(&p, true);
    assert(boxVars.velocity.x == 0);
    g_obValue="1";
    box.Move(&p, true);
    assert(boxVars.velocity.x == 100);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / 'probe.cpp'; binary = Path(d) / 'probe'
            src.write_text(cpp)
            result = subprocess.run([compiler, '-std=c++17', str(src), '-o', str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_object_boost_toggle_reaches_opfor_server_and_client_prediction(self):
        prepare = (ROOT / 'tools/prepare_op4_msvc_server.py').read_text()
        self.assertIn('player->SetObjectBoostFromUserinfo(infobuffer);', prepare)
        self.assertIn('SetObjectBoostFromUserinfo(g_engfuncs.pfnGetInfoKeyBuffer(edict()));', prepare)
        self.assertIn('void CBasePlayer::SetObjectBoostFromUserinfo(char* infobuffer)', prepare)
        self.assertIn('pfnSetPhysicsKeyValue(edict(), "ob"', prepare)
        self.assertIn('PM_Info_ValueForKey(pmove->physinfo, "ob")', prepare)
        self.assertIn('!PM_ObjectBoostEnabled()', prepare)
        self.assertIn('PM_ObjectBoostEnabled() &&', prepare)
        client_pm = (ROOT / 'bhl-op4/src/pm_shared/pm_shared.cpp').read_text()
        self.assertIn('PM_Info_ValueForKey(pmove->physinfo, "ob")', client_pm)
        self.assertIn('EUseSlowDownType::Old : EUseSlowDownType::New', client_pm)
        pushable = (ROOT / 'tools/patch_op4_pushable.py').read_text()
        self.assertIn('pfnGetPhysicsKeyValue(ENT(pevToucher), "ob")', pushable)
        self.assertIn('25th Anniversary', pushable)
        general = (ROOT / 'bhl-op4/src/game/client/gameui/options/options_general.cpp').read_text()
        self.assertIn('m_pObjectBoost = new CCvarCheckButton(this, "ObjectBoost", "#BHL_AdvOptions_General_ObjectBoost", "cl_object_boost");', general)

if __name__ == '__main__':
    unittest.main()
