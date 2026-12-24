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
    def test_move_and_release_sequences(self):
        compiler = shutil.which('g++')
        if not compiler:
            self.skipTest('g++ missing')
        source = (SERVER / 'func_break.cpp').read_text()
        start = source.index('void CPushable ::Move(')
        end = source.index('\n#if 0', start)
        body = source[start:end]
        player = (SERVER / 'player.cpp').read_text()
        start = player.index('\tif (m_bPushBoostArmed)')
        end = player.index('\n\tg_pGameRules->PlayerThink(this);', start)
        release = player[start:end]
        cpp = r'''
#include <cmath>
#include <cassert>
struct Vector { float x, y, z; Vector(float a=0,float b=0,float c=0):x(a),y(b),z(c){} float Length() const { return std::sqrt(x*x+y*y+z*z); } float& operator[](int i) {return (&x)[i];} const float& operator[](int i) const {return (&x)[i];} Vector operator-(const Vector& b) const {return Vector(x-b.x,y-b.y,z-b.z);} };
Vector g_vecZero;
struct entvars_t { int flags=0, button=0, waterlevel=0, deadflag=0; entvars_t *groundentity=nullptr; Vector velocity, origin, absmin, absmax; };
#define FL_ONGROUND 1
#define IN_USE 2
#define IN_FORWARD 4
#define DEAD_NO 0
#define FL_KILLME 8
#define PLAYER_SEARCH_RADIUS 64.0f
#define FBitSet(a,b) ((a)&(b))
#define VARS(x) (x)
#define ENT(x) (x)
#define CHAN_WEAPON 0
#define ATTN_NORM 0
#define EMIT_SOUND(...) ((void)0)
#define STOP_SOUND(...) ((void)0)
#define RANDOM_LONG(a,b) (0)
struct Globals { float time=0; } globals;
Globals *gpGlobals=&globals;
struct CBaseEntity { entvars_t *pev; virtual bool IsPlayer(){return false;} };
struct Handle { CBaseEntity *ptr=nullptr; operator bool() const {return ptr != nullptr;} template<class T> T* Entity() {return static_cast<T*>(ptr);} Handle& operator=(CBaseEntity* p) {ptr=p; return *this;} };
struct CBasePlayer : CBaseEntity { Handle m_hPushBoostSource; Vector m_vecPushBoost; int m_bObjectBoostEnabled=1, m_bPushBoostArmed=0, m_afButtonReleased=0; bool IsPlayer() override {return true;} void release(); };
struct CPushable : CBaseEntity { float m_soundTime=0, maxSpeed=400; int m_lastSound=0; const char *m_soundNames[3]={}; float MaxSpeed(){return maxSpeed;} void Move(CBaseEntity*, int); };
''' + body + '\nvoid CBasePlayer::release() {\n' + release + r'''
}
int main() {
 entvars_t boxVars, playerVars; CPushable box; CBasePlayer p; box.pev=&boxVars; p.pev=&playerVars;
 playerVars.flags=FL_ONGROUND; playerVars.button=IN_USE; playerVars.velocity=Vector(120,0,7);
 box.Move(&p,0); box.Move(&p,0); assert(p.m_bPushBoostArmed && p.m_vecPushBoost.x==240); assert(playerVars.velocity.x==120 && playerVars.velocity.z==7);
 box.Move(&p,1); assert(boxVars.velocity.x==240); // no double Touch when use held
 p.release(); assert(p.m_bPushBoostArmed); // state must survive all held frames
 playerVars.button=0; p.m_afButtonReleased=IN_USE; p.release(); assert(playerVars.velocity.x==240 && playerVars.velocity.z==7 && !p.m_bPushBoostArmed);
 playerVars.velocity.x=55; p.release(); assert(playerVars.velocity.x==55); // one shot
 playerVars.button=IN_FORWARD; boxVars.velocity=Vector(); playerVars.velocity.x=500; box.Move(&p,1); assert(boxVars.velocity.x==400 && playerVars.velocity.x==400);
 boxVars.velocity=Vector(); playerVars.flags=0; playerVars.button=IN_USE; box.Move(&p,0); assert(boxVars.velocity.x==0 && !p.m_bPushBoostArmed);
 playerVars.flags=FL_ONGROUND; box.Move(&p,0); assert(p.m_bPushBoostArmed);
 boxVars.absmin=Vector(100,100,0); boxVars.absmax=Vector(120,120,20);
 p.release(); assert(!p.m_bPushBoostArmed); playerVars.button=0; p.m_afButtonReleased=IN_USE; p.release(); assert(playerVars.velocity.x==400); // stale boost cannot launch
 boxVars.absmin=Vector(); boxVars.absmax=Vector(); playerVars.button=IN_USE;
 box.Move(&p,0); assert(p.m_bPushBoostArmed); playerVars.deadflag=1; p.m_afButtonReleased=IN_USE; playerVars.button=0; p.release(); assert(!p.m_bPushBoostArmed && playerVars.velocity.x==400);
 playerVars.deadflag=0; playerVars.button=IN_USE; boxVars.velocity=Vector(); p.m_bObjectBoostEnabled=1; box.Move(&p,0); assert(p.m_bPushBoostArmed);
 p.m_bObjectBoostEnabled=0; playerVars.velocity.x=17; playerVars.button=0; p.m_afButtonReleased=IN_USE; p.release(); assert(!p.m_bPushBoostArmed && playerVars.velocity.x==17);
 playerVars.button=IN_USE; boxVars.velocity=Vector(); box.Move(&p,0); assert(!p.m_bPushBoostArmed);
}
'''
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / 'probe.cpp'; binary = Path(d) / 'probe'
            src.write_text(cpp)
            result = subprocess.run([compiler, '-std=c++17', str(src), '-o', str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_boost_save_and_generator_wiring(self):
        header = (SERVER / 'player.h').read_text()
        player = (SERVER / 'player.cpp').read_text()
        self.assertIn('BOOL m_bPushBoostArmed;', header)  # FIELD_BOOLEAN writes an int in BHL
        self.assertIn('DEFINE_FIELD(CBasePlayer, m_bPushBoostArmed, FIELD_BOOLEAN)', player)
        self.assertIn('DEFINE_FIELD(CBasePlayer, m_vecPushBoost, FIELD_VECTOR)', player)
        self.assertIn('DEFINE_FIELD(CBasePlayer, m_bObjectBoostEnabled, FIELD_BOOLEAN)', player)
        self.assertIn('BOOL m_bObjectBoostEnabled = TRUE;', header)
        self.assertIn('cl_object_boost', player)
        client = (ROOT / 'bhl-op4/src/game/client/hud.cpp').read_text()
        general = (ROOT / 'bhl-op4/src/game/client/gameui/options/options_general.cpp').read_text()
        self.assertIn('FCVAR_USERINFO', client[client.index('ConVar cl_object_boost'):client.index('ConVar cl_object_boost') + 250])
        self.assertIn('m_pObjectBoost->ApplyChanges()', general)
        self.assertIn('m_pObjectBoost->ResetData()', general)
        self.assertIn('op4-object-boost.patch', (ROOT / 'merge/bhl_base.py').read_text())

if __name__ == '__main__':
    unittest.main()
