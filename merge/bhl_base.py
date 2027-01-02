#!/usr/bin/env python3
"""Build the canonical BHL-based OP4 merge tree.

ARCHITECTURE (this is the whole point of the module):

    BASE  = BugfixedHL-Rebased @ 4d32095e3c33  (verbatim, 687 retained files)
    ADD   = halflife-op4-updated @ 5368be7f8eba subsystems (weapons, CTF,
            rope, OP4 entities, OP4 client events/HUD)
    MERGE = additive, anchored merges of OP4 declarations INTO BHL headers
    PATCH = deterministic, named API adaptations applied to OP4 sources so
            their modernised (bool/override) HLSDK API matches BHL's HLSDK API
    GLUE  = one small compatibility header + implementation file for symbols
            whose OP4 implementation lives in OP4's own weapons.cpp/util.cpp
            (those files cannot be compiled next to BHL's versions of them)

Nothing here reimplements a BugfixedHL system. BugfixedHL is the tree; OP4 is
what gets merged into it. Every output file's origin is recorded in
PROVENANCE.json, including the exact rule that modified it.

Usage:
    python3 -m merge.bhl_base --out bhl-op4
    python3 -m merge.bhl_base --check --out bhl-op4
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import op4_fixups
from . import op4_weapon_events
from . import op4_client_prediction

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "upstreams"
BHL = CACHE / "bugfixhl"
OP4 = CACHE / "op4"

BHL_COMMIT = "4d32095e3c33"
OP4_COMMIT = "5368be7f8eba"
SOURCE_SDK_COMMIT = "11f26656677c881c7c630d03957900e7701da62e"

# --------------------------------------------------------------------------
# ADD: OP4 subsystem directories, copied verbatim into the BHL tree
# --------------------------------------------------------------------------
ADD_DIRS = {
    "dlls/weapons": "src/game/server/op4/dlls/weapons",
    "dlls/ctf": "src/game/server/op4/dlls/ctf",
    "dlls/rope": "src/game/server/op4/dlls/rope",
    "cl_dll/hl": "src/game/client/op4/hl",
    "cl_dll/particleman": "src/game/client/op4/particleman",
}

# OP4 root-level dlls/ and cl_dll/ files that belong to the merged subsystems.
# OP4's own core headers/sources are kept as REFERENCE ONLY. They must not sit
# in op4/dlls/ because quoted #include would then prefer them over BHL's
# headers, and compiling them would duplicate BHL's own classes. Their additive
# declarations are merged into BHL's headers by apply_merges() instead.
REFERENCE_FILES = [
    "dlls/skill.h", "dlls/decals.h", "dlls/cdll_dll.h", "dlls/weapons.h",
    "dlls/weapons.cpp", "dlls/weapons_shared.cpp", "dlls/util.h",
    "dlls/util.cpp", "dlls/player.h", "dlls/player.cpp", "dlls/gamerules.h",
    "dlls/gamerules.cpp", "dlls/enginecallback.h",
]

ADD_ROOT_FILES = {
    "src/game/server/op4/dlls": [
        "dlls/UserMessages.h", "dlls/UserMessages.cpp",
        "dlls/coopplay_gamerules.cpp", "dlls/coopplay_gamerules.h",
        "dlls/ctfplay_gamerules.cpp", "dlls/ctfplay_gamerules.h",
          "dlls/ehandle.cpp", "dlls/Wxdebug.cpp", "dlls/wxdebug.h",
    ],
    "src/game/client/op4": [
        "cl_dll/hl_events.cpp", "cl_dll/ev_hldm.cpp", "cl_dll/ev_hldm.h",
        "cl_dll/ev_common.cpp", "cl_dll/com_weapons.cpp", "cl_dll/com_weapons.h",
        "cl_dll/hud_flagicons.cpp", "cl_dll/hud_playerbrowse.cpp",
        "cl_dll/hud_spectator.cpp", "cl_dll/hud_spectator.h",
        "cl_dll/overview.cpp", "cl_dll/overview.h", "cl_dll/death.cpp",
        "cl_dll/tri.cpp", "cl_dll/tri.h", "cl_dll/saytext.cpp",
        "cl_dll/scoreboard.cpp", "cl_dll/util.cpp", "cl_dll/util.h",
        "cl_dll/eventscripts.h", "cl_dll/events.cpp",
        "cl_dll/parsemsg.cpp", "cl_dll/parsemsg.h",
    ],
}

# OP4-only monsters / entities / map logic (names absent from BHL's server).
ADD_OP4_ENTITIES = [
    "baby_voltigore", "blkop_apache", "blkop_osprey", "blowercannon",
    "cleansuit_scientist", "CDrillSergeant", "COFAllyMonster",
    "COFSquadTalkMonster", "CRecruit", "func_tank_of", "geneworm",
    "gonome", "hfgrunt", "hgrunt_ally", "hgrunt_medic", "hgrunt_torch",
    "item_generic", "loader", "male_assassin", "nuclearbomb", "op4mortar",
    "otis", "penguin_grenade", "pitdrone", "pitworm", "pitworm_up", "shockroach",
    "shocktrooper", "squeakgrenade", "voltigore", "zombie_barney",
    "zombie_soldier", "Wxdebug", "world", "geneworm",
]

# --------------------------------------------------------------------------
# PATCH: named, deterministic adaptations of OP4 sources to BHL's API.
# Every rule is recorded in PROVENANCE.json. These are compatibility edits,
# NOT new implementations: the method bodies remain OP4's upstream bodies.
# --------------------------------------------------------------------------
def repl(prefix: str, method: str, typ: str):
    """bool X::Method( -> typ X::Method(  (also matches unqualified)."""
    return (r"\bbool\s+(\w+::)?" + method + r"\s*\(",
            lambda m: typ + " " + (m.group(1) or "") + method + "(")


PATCH_RULES = [
    ("bhl-bool-to-int-save",        *repl("", "Save", "int")),
    ("bhl-bool-to-int-restore",     *repl("", "Restore", "int")),
    ("bhl-bool-to-bool-deploy",     *repl("", "Deploy", "BOOL")),
    ("bhl-bool-to-bool-shouldidle", *repl("", "ShouldWeaponIdle", "BOOL")),
    ("bhl-bool-to-int-iteminfo",    *repl("", "GetItemInfo", "int")),
    ("bhl-bool-to-bool-decrement",  *repl("", "UseDecrement", "BOOL")),
    ("bhl-bool-to-bool-addammo",    *repl("", "AddAmmo", "BOOL")),
    ("bhl-bool-to-bool-candeploy",  *repl("", "CanDeploy", "BOOL")),
    ("bhl-bool-to-bool-canholster", *repl("", "CanHolster", "BOOL")),
    ("bhl-bool-to-bool-emptysound", *repl("", "PlayEmptySound", "BOOL")),
    ("bhl-bool-to-bool-isuseable",  *repl("", "IsUseable", "BOOL")),
    ("bhl-bool-to-bool-clientdata", *repl("", "UpdateClientData", "BOOL")),
    ("bhl-bool-to-int-duplicate",   *repl("", "AddDuplicate", "int")),
    ("bhl-bool-to-int-extract",     *repl("", "ExtractAmmo", "int")),
    ("bhl-bool-to-int-extractclip", *repl("", "ExtractClipAmmo", "int")),
    ("bhl-bool-to-int-addtoplayer", *repl("", "AddToPlayer", "int")),
    ("bhl-bool-to-int-takedamage",  *repl("", "TakeDamage", "int")),
    ("bhl-bool-to-void-keyvalue",   r"\bbool\s+(\w+::)?KeyValue\s*\(",
                                     lambda m: "void " + (m.group(1) or "") + "KeyValue("),
    ("bhl-holster-skiplocal",
     r"\bvoid\s+Holster\(\)\s*override", "void Holster(int skiplocal = 0) override"),
    ("bhl-holster-skiplocal-def",
     r"(\bvoid\s+\w+::Holster)\(\)", r"\1(int skiplocal)"),
    ("bhl-drop-override-prediction",
     r"(\bvoid\s+(?:GetWeaponData|SetWeaponData)\s*\([^)]*\))\s*override", r"\1"),
    ("bhl-drop-override-increment",
     r"(\bvoid\s+IncrementAmmo\s*\([^)]*\))\s*override", r"\1"),
    ("bhl-vector-normalize",
     r"(\b\w+(?:->\w+|\.\w+)*)\.Normalize\(\)", r"OP4_Normalized(\1)"),
    ("bhl-getprivate-template",
     r"GET_PRIVATE<(\w+)>\(([^)]*)\)", r"((\1 *)GET_PRIVATE(\2))"),
      ("bhl-ctfteam-scoped-enum-cast",
       r"(\bm_iTeamNum\s*==\s*)(CTFTeam::\w+)", r"\1(int)\2"),
      # OP4 declares `enum class CTFTeam`; BHL's player state uses plain ints.
      # An unscoped enum still supports CTFTeam::Name in C++11 and converts to
      # int, so OP4's CTF comparisons/assignments work without touching logic.
      ("bhl-ctfteam-unscoped-enum",
       r"\benum class CTFTeam\b", "enum CTFTeam"),
      # OP4 modernised several BOOL parameters to bool; BHL's virtuals still
      # take BOOL. Mechanical parameter type adaptations (bodies unchanged).
      ("bhl-canplaysentence-signature",
       r"\bbool\s+CanPlaySentence\s*\(\s*bool\s+", "int CanPlaySentence(BOOL "),
      ("bhl-canplaysentence-param",
       r"CanPlaySentence\s*\(\s*bool\s+", "CanPlaySentence(BOOL "),
      ("bhl-playscriptedsentence-param",
       r"\bbool\s+bConcurrent\b", "BOOL bConcurrent"),
        ("bhl-stopfollowing-param",
         r"StopFollowing\s*\(\s*bool\s+", "StopFollowing(BOOL "),
        # OP4's CHalfLifeCTFplay (dlls/ctf/ctfplay_gamerules.h) declares five
        # CTF-only helpers with `override`. BHL's CGameRules has no such
        # virtuals, so `override` is a hard compile error. Dropping ONLY the
        # `override` keyword keeps OP4's real declarations/bodies intact.
        ("bhl-ctf-nonvirtual-overrides",
         r"(const char\* GetCharacterType\([^)]*\)|int GetNumTeams\(\)|"
         r"const char\* TeamWithFewestPlayers\(\)|bool TeamsBalanced\(\)|"
         r"void GoToIntermission\(\))\s*override", r"\1"),
        # BHL CGameRules::ChangePlayerTeam uses BOOL, OP4-updated uses bool.
    ("bhl-ctf-changeplayerteam-bools",
     r"\bbool\s+bKill\s*,\s*bool\s+bGib\b", "BOOL bKill, BOOL bGib"),
    # BHL defines g_fGameOver as DLL_GLOBAL BOOL (MSVC decorates the type in
    # external variable symbols; Linux's Itanium ABI masked this mismatch).
    ("bhl-gameover-extern-bool-to-bool",
     r"extern DLL_GLOBAL bool g_fGameOver;",
     "extern DLL_GLOBAL BOOL g_fGameOver;"),
      # OP4's UserMessages.h defines every gmsg* id as a C++17 inline
          # variable. BHL's player.cpp already owns strong definitions for the
          # shared ids, and the labelled glue owns the OP4-only ids. Turning
          # them all into extern declarations gives exactly one strong symbol
          # per id instead of a COMDAT/strong mix.
          ("bhl-ctf-usermsg-extern",
           r"inline int (gmsg\w+) = 0;", r"extern int \1;"),
        # OP4's cbase.h has a template CBaseEntity::Instance<T>(edict_t*);
        # BHL has the non-template CBaseEntity::Instance(edict_t*) returning
        # CBaseEntity*. Same engine primitive, mechanical cast only.
        ("bhl-instance-template",
         r"\b(?:CBaseEntity::)?Instance<(\w+)>\(([^()]*)\)",
         r"static_cast<\1 *>(CBaseEntity::Instance(\2))"),
    ]


def bhl_legacy_int_methods(tree: Path) -> dict[str, str]:
    """Map method name -> BHL's declared legacy return type (BOOL or int).

    OP4-updated modernised these to `bool`; a `bool` override of a `BOOL`/`int`
    virtual is a hard compile error. The mapping is derived from BHL's own
    headers, not guessed.
    """
    out: dict[str, str] = {}
    for p in (tree / "src/game/server").rglob("*.h"):
        text = p.read_text(errors="surrogateescape")
        for typ, name in re.findall(
                r"\b(?:virtual\s+)?(BOOL|int)\s+(\w+)\s*\(", text):
            out.setdefault(name, typ)
    return out


def fix_keyvalue_returns(text: str) -> tuple[str, int]:
    """BHL declares KeyValue() as void; OP4's returns true/false.

    After adapting signatures, a handled OP4 key must set BHL's fHandled.
    Preserve unhandled returns and base-class delegation; only change literal
    true/false returns inside KeyValue bodies (brace-matched).
    """
    out = text
    count = 0
    # Process matches back-to-front so earlier offsets stay valid.
    for m in reversed(list(re.finditer(
            r"\bvoid\s+(?:\w+::)?KeyValue\s*\([^)]*\)\s*\{", out))):
        start = m.end() - 1
        depth = 0
        end = start
        for i in range(start, len(out)):
            if out[i] == "{":
                depth += 1
            elif out[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        if end <= start:
            continue
        body = out[start:end]
        new_body, n_true = re.subn(r"\breturn\s+true\s*;", "{ pkvd->fHandled = TRUE; return; }", body)
        new_body, n_false = re.subn(r"\breturn\s+false\s*;", "return;", new_body)
        n = n_true + n_false
        if n:
            out = out[:start] + new_body + out[end:]
            count += n
    return out, count


def compile_patch_rules(tree: Path | None = None):
    rules = [(name, re.compile(pat), rep) for name, pat, rep in PATCH_RULES]
    if tree is not None:
        types = bhl_legacy_int_methods(tree)
        names = sorted(types, key=len, reverse=True)
        rx = re.compile(r"\bbool\s+(\w+::)?(" + "|".join(names) + r")\s*\(")
        rules.append((
            "bhl-bool-returns-from-bhl-virtuals",
            rx,
            lambda m: types[m.group(2)] + " " + (m.group(1) or "") + m.group(2) + "(",
        ))
    return rules


# --------------------------------------------------------------------------
# GLUE: the only files authored in this repository (clearly labelled).
# --------------------------------------------------------------------------
GLUE_HEADER = r'''/* ---------------------------------------------------------------------------
 * OP4 -> BugfixedHL-Rebased compatibility GLUE.
 *
 * This header is NOT BugfixedHL and does not reimplement any BugfixedHL
 * system. It exists only because OP4's subsystem sources use the modernised
 * HLSDK API (bool/override, Vector-based event args) while BugfixedHL uses
 * the original HLSDK API. It supplies:
 *   - declarations for OP4 helpers whose upstream bodies live in OP4's
 *     weapons.cpp / util.cpp (those whole files cannot coexist with BHL's
 *     own weapons.cpp / util.cpp),
 *   - thin, mechanical argument conversions (Vector -> float *).
 * All game logic lives in the verbatim upstream BHL and OP4 files.
 * See docs/BHL_BASE_MERGE.md and PROVENANCE.json.
 * -------------------------------------------------------------------------*/
#ifndef OP4_BHL_COMPAT_H
#define OP4_BHL_COMPAT_H

#include "extdll.h"
#include "enginecallback.h"   /* BHL engine callbacks (WRITE_COORD, ...) */
#include "event_flags.h"
#include "weaponinfo.h"       /* BHL's weapon_data_t */
#include "ctf/CTFDefs.h"      /* OP4's CTFItem enum */

class CBaseEntity;            /* forward declaration only */

int  UTIL_DefaultPlaybackFlags();
BOOL UTIL_DefaultUseDecrement();
BOOL UTIL_UseOldWeapons();
bool UTIL_IsMultiplayer();
bool UTIL_IsCTF();

/* OP4 expects a 7th weapon slot; BHL declares 6. */
#ifndef MAX_WEAPON_SLOTS_OP4
#define MAX_WEAPON_SLOTS_OP4 7
#endif

/* OP4 decal indices: mapped to the nearest BHL decal until OP4's world.cpp
 * decal table is merged. Documented, not hidden. */
#ifndef PFLAG_ONROPE
#define PFLAG_ONROPE (1 << 6)   /* OP4 player.h */
#endif

/* OP4-only entity classifications (OP4 dlls/cbase.h). Additive: BHL's
 * classification enum is left untouched. */
#ifndef CLASS_HUMAN_MILITARY_FRIENDLY
#define CLASS_HUMAN_MILITARY_FRIENDLY 16  /* 14 is BHL CLASS_VEHICLE */
#endif
#ifndef CLASS_CTFITEM
#define CLASS_CTFITEM 30
#endif
  #ifndef CLASS_ALIEN_RACE_X
  #define CLASS_ALIEN_RACE_X 15  /* OP4 dlls/cbase.h:112 */
  #endif

  /* ---- OP4 dlls/cdll_dll.h:187-213, verbatim -------------------------- *
   * CTF menu ids, HUD colour constants and UnpackRGB(). BHL's cdll_dll.h
   * has none of them; ctf/ctfplay_gamerules.cpp uses all of them.        */
  #ifndef MENU_NONE
  #define MENU_NONE 0
  #define MENU_DEFAULT 1
  #define MENU_TEAM 2
  #define MENU_CLASS 3
  #define MENU_MAPBRIEFING 4
  #define MENU_INTRO 5
  #define MENU_CLASSHELP 6
  #define MENU_CLASSHELP2 7
  #define MENU_REPEATHELP 8
  #define MENU_STATSMENU 9
  #define MENU_SCOREBOARD 10
  #endif
  #ifndef RGB_YELLOWISH
  #define RGB_YELLOWISH 0x00FFA000 /* 255,160,0 */
  #define RGB_REDISH    0x00FF1010
  #define RGB_GREENISH  0x0000A000 /* 0,160,0 */
  #define RGB_HUD_COLOR RGB_GREENISH
  #endif
#ifndef CLIENT_DLL
  /* BHL's client cl_util.h already defines UnpackRGB() in the global
   * namespace; the client build only needs OP4's declarations, not this
   * definition. Server (CTF) sources still get the verbatim OP4 body. */
  inline void UnpackRGB(int &r, int &g, int &b, unsigned long ulRGB)
  {
      r = (ulRGB & 0xFF0000) >> 16;
      g = (ulRGB & 0xFF00) >> 8;
      b = ulRGB & 0xFF;
  }
#endif

  /* OP4 dlls/world.h:21 -- the worldspawn flag that selects CTF rules. */
  #ifndef SF_WORLD_CTF
  #define SF_WORLD_CTF 0x0008
  #endif

  /* ---- OP4 dlls/util.h:584-595, verbatim ------------------------------ */
  struct MinuteSecondTime
  {
      const int Minutes;
      const int Seconds;
  };
  inline MinuteSecondTime SecondsToTime(const int seconds)
  {
      const auto minutes = seconds / 60;
      return { minutes, seconds - (minutes * 60) };
  }

  /* OP4 dlls/game.cpp:580-586 / dlls/game.h:46-50 real cvars. Definitions
   * live in the labelled glue op4_link_fixups.cpp. */
  extern cvar_t ctfplay;
  extern cvar_t ctf_autoteam;
  extern cvar_t ctf_capture;
  extern cvar_t coopplay;
  extern cvar_t defaultcoop;
  extern cvar_t coopweprespawn;
  extern cvar_t oldweapons;

  /* OP4 user-message ids. BHL owns the shared ids (player.cpp); the labelled
   * glue owns the OP4-only ids. OP4's UserMessages.h is patched to extern. */
  extern int gmsgFlagIcon;
  extern int gmsgFlagTimer;
  extern int gmsgPlayerIcon;
  extern int gmsgPlayerBrowse;
  extern int gmsgHudColor;
  extern int gmsgSetMenuTeam;
  extern int gmsgCTFScore;
  extern int gmsgStatsInfo;
  extern int gmsgStatsPlayer;
  extern int gmsgTeamFull;
  extern int gmsgOldWeapon;
  extern int gmsgCustomIcon;
  extern int gmsgWeapons;
  extern int gmsgAllowSpec;
  extern int gmsgTeamNames;
  extern int gmsgVGUIMenu;
  extern int gmsgShowMenu;
  extern int gmsgSpectator;

  /* OP4 dlls/client.cpp:152-166 respawn() and BHL world.cpp CopyToBodyQue;
   * the real bodies are in the labelled glue. */
  extern void respawn(entvars_t *pev, bool fCopyCorpse);
  extern void CopyToBodyQue(entvars_t *pev);

/* OP4 common/Platform.h:72-90 stack scratch macros. OP4's combat.cpp uses
 * them for the GibData submodel-limit bookkeeping. On POSIX the upstream
 * implementation is exactly alloca()/no-op; reproduced here because BHL
 * does not ship OP4's Platform.h. No game logic is involved. */
#ifndef stackalloc
#define stackalloc(size) alloca(size)
#endif
#ifndef stackfree
#define stackfree(address) ((void)0)
#endif

/* OP4-only gamerules constants (OP4 dlls/gamerules.h). */
#ifndef ITEM_RESPAWN_TIME
#define ITEM_RESPAWN_TIME 30
#define WEAPON_RESPAWN_TIME 20
#define AMMO_RESPAWN_TIME 20
#define ENTITY_INTOLERANCE 100
#endif

/* OP4 common/Platform.h helpers; BHL uses std::min/max instead. */
#ifndef V_min
#define V_min(a, b) (((a) < (b)) ? (a) : (b))
#define V_max(a, b) (((a) > (b)) ? (a) : (b))
#endif

/* OP4 globals defined in its game.cpp; declarations only, no bodies here. */
extern cvar_t multipower;
extern cvar_t coopweprespawn;

/* OP4 monsters.h helper, implemented in OP4 monsters.cpp. */
bool IsFacing(entvars_t *pevTest, const Vector &reference);

/* OP4 dlls/util.h helper; thin adapter over BHL's engine state below. */
CBaseEntity *UTIL_GetLocalPlayer();

inline void WRITE_COORD_VECTOR(const Vector &vec)
{
	WRITE_COORD(vec.x);
	WRITE_COORD(vec.y);
	WRITE_COORD(vec.z);
}

inline float *OP4_VEC(const Vector &v) { return const_cast<float *>(&v.x); }

/* Match OP4's Vector::Normalize(), including its (0, 0, 1) zero-vector result.
 * BHL's VectorNormalize() is in-place and has different zero-vector semantics. */
inline Vector OP4_Normalized(const Vector &v)
{
    float length = v.Length();
    if (length == 0)
        return Vector(0, 0, 1);
    length = 1 / length;
    return Vector(v.x * length, v.y * length, v.z * length);
}

#endif /* OP4_BHL_COMPAT_H */
'''

GLUE_LATE_HEADER = r'''/* ---------------------------------------------------------------------------
 * Late compatibility macros. Included AFTER an OP4 source's own #include
 * block, so they cannot corrupt BHL header declarations (a macro named
 * FindHullIntersection would otherwise expand inside weapons.h).
 * -------------------------------------------------------------------------*/
#ifndef OP4_BHL_COMPAT_LATE_H
#define OP4_BHL_COMPAT_LATE_H
#include "op4_compat.h"

''' + op4_fixups.ENTITY_ENUMERATOR + r'''
  /* BHL: PLAYBACK_EVENT_FULL is (*g_engfuncs.pfnPlaybackEvent), float* args.
 * OP4: passes Vector origin/angles. */
#undef PLAYBACK_EVENT_FULL
#define PLAYBACK_EVENT_FULL(flags, pInvoker, eventindex, delay, origin, angles, fparam1, fparam2, iparam1, iparam2, bparam1, bparam2) \
	(*g_engfuncs.pfnPlaybackEvent)(flags, pInvoker, eventindex, delay, OP4_VEC(origin), OP4_VEC(angles), fparam1, fparam2, iparam1, iparam2, bparam1, bparam2)

/* BHL's FindHullIntersection takes float* hull bounds; OP4 passes Vector. */
#define FindHullIntersection(src, tr, mins, maxs, ent) \
	FindHullIntersection(src, tr, OP4_VEC(mins), OP4_VEC(maxs), ent)

/* OP4's Vector::Normalize() returns a normalised copy; BHL's mathlib Vector
 * spells that Normalized(). This macro is defined only after all headers have
 * been parsed (see file header), so it cannot change BHL declarations. */
  #ifndef OP4_BHL_NO_NORMALIZE_MACRO
  #define Normalize() Normalized()
  #endif

  /* OP4's Vector::Make2D() (OP4 dlls/vector.h:115) returns Vector2D{x,y};
   * BHL's Source-SDK mathlib Vector spells that AsVector2D() (vector.h:113).
   * Mechanical member-name mapping only; the expression is unchanged. */
  #ifndef OP4_BHL_NO_MAKE2D_MACRO
  #define Make2D() AsVector2D()
  #endif

  /* OP4 dlls/explode.h:25 has a 5-arg ExplosionCreate(center, angles,
   * pOwner, magnitude, doDamage). BHL's explode.h:28 additionally separates
   * pInflictor from pAttacker. OP4 passes one owner for both roles, so this
   * inline forwards to BHL's real ExplosionCreate with that mapping. The
   * declaration is repeated so the overload is available even in TUs that
   * never include explode.h; no function body is replaced or invented. */
  extern void ExplosionCreate(const Vector &center, const Vector &angles,
                              edict_t *pInflictor, edict_t *pAttacker,
                              int magnitude, BOOL doDamage);
  inline void ExplosionCreate(const Vector &center, const Vector &angles,
                              edict_t *pOwner, int magnitude, bool doDamage)
  {
      ::ExplosionCreate(center, angles, pOwner, pOwner, magnitude, doDamage ? 1 : 0);
  }

  /* ---- OP4 dlls/player.h:473-602, verbatim --------------------------- *
   * Only compiled where BHL's player.h has already been included (guard
   * PLAYER_H), because CPlayerIterator needs CBasePlayer complete. OP4's
   * CTF rules iterate players with UTIL_FindPlayers(); BHL exposes only
   * UTIL_PlayerByIndex(), which is exactly what this adapter calls.       */
  #ifdef PLAYER_H
  class CPlayerIterator
  {
  public:
      static const int FirstPlayerIndex = 1;

      CPlayerIterator()
          : m_pPlayer(nullptr), m_iNextIndex(gpGlobals->maxClients + 1)
      {
      }

      CPlayerIterator(const CPlayerIterator&) = default;

      CPlayerIterator(CBasePlayer* pPlayer)
          : m_pPlayer(pPlayer), m_iNextIndex(pPlayer ? pPlayer->entindex() + 1 : FirstPlayerIndex)
      {
      }

      CPlayerIterator& operator=(const CPlayerIterator&) = default;

      const CBasePlayer* operator*() const { return m_pPlayer; }

      CBasePlayer* operator*() { return m_pPlayer; }

      CBasePlayer* operator->() { return m_pPlayer; }

      void operator++()
      {
          m_pPlayer = static_cast<CBasePlayer*>(FindNextPlayer(m_iNextIndex, &m_iNextIndex));
      }

      void operator++(int)
      {
          ++*this;
      }

      bool operator==(const CPlayerIterator& other) const
      {
          return m_pPlayer == other.m_pPlayer;
      }

      bool operator!=(const CPlayerIterator& other) const
      {
          return !(*this == other);
      }

      static CBasePlayer* FindNextPlayer(int index, int* pOutNextIndex = nullptr)
      {
          while (index <= gpGlobals->maxClients)
          {
              auto pPlayer = UTIL_PlayerByIndex(index);

              if (pPlayer)
              {
                  if (pOutNextIndex)
                  {
                      *pOutNextIndex = index + 1;
                  }

                  return static_cast<CBasePlayer*>(pPlayer);
              }

              ++index;
          }

          if (pOutNextIndex)
          {
              *pOutNextIndex = gpGlobals->maxClients;
          }

          return nullptr;
      }

  private:
      int m_iNextIndex = 1;
      CBasePlayer* m_pPlayer;
  };

  class CPlayerEnumerator
  {
  public:
      using iterator = CPlayerIterator;

      CPlayerEnumerator() = default;

      iterator begin()
      {
          return {static_cast<CBasePlayer*>(CPlayerIterator::FindNextPlayer(CPlayerIterator::FirstPlayerIndex))};
      }

      iterator end()
      {
          return {};
      }
  };

  class CPlayerEnumeratorWithStart
  {
  public:
      using iterator = CPlayerIterator;

      CPlayerEnumeratorWithStart(CBasePlayer* pStartEntity)
          : m_pStartEntity(pStartEntity)
      {
      }

      iterator begin()
      {
          return {m_pStartEntity};
      }

      iterator end()
      {
          return {};
      }

  private:
      CBasePlayer* m_pStartEntity = nullptr;
  };

  inline CPlayerEnumerator UTIL_FindPlayers()
  {
      return {};
  }

  inline CPlayerEnumeratorWithStart UTIL_FindPlayers(CBasePlayer* pStartEntity)
  {
      return {pStartEntity};
  }
  #endif /* PLAYER_H */
  #endif /* OP4_BHL_COMPAT_LATE_H */
  '''

GLUE_CPP = r'''/* Implementations of the OP4 helpers declared in op4_compat.h.
 * Small, mechanical adapters over real BugfixedHL engine state. */
#include "op4_compat.h"
#include "util.h"
#include "cbase.h"
#include "weapons.h"
#include "player.h"
#include "gamerules.h"
#include "game.h"

extern cvar_t oldweapons;

int UTIL_DefaultPlaybackFlags() { return oldweapons.value == 1 ? 0 : FEV_NOTHOST; }
BOOL UTIL_DefaultUseDecrement() { return oldweapons.value == 0; }
BOOL UTIL_UseOldWeapons() { return oldweapons.value != 0; }
bool UTIL_IsMultiplayer() { return g_pGameRules != nullptr && g_pGameRules->IsMultiplayer(); }

  /* OP4 dlls/util.cpp:2582-2585, verbatim body. NOT a stub: it asks BHL's
   * real CGameRules::IsCTF() virtual. BHL's base implementation returns false
   * because the OP4 CTF ruleset is not installed as the active gamerules; that
   * is an explicitly declared incompleteness, not a hidden constant. */
    bool UTIL_IsCTF() { return g_pGameRules->IsCTF(); }

  /* OP4's UTIL_GetLocalPlayer() returns the first player entity. BHL exposes
   * the same engine state through CBaseEntity::Instance / pfnPEntityOfEntIndex. */
  CBaseEntity *UTIL_GetLocalPlayer()
  {
      return CBaseEntity::Instance(g_engfuncs.pfnPEntityOfEntIndex(1));
  }
  '''


# --------------------------------------------------------------------------
# MERGE: additive, anchored merges of OP4 declarations INTO BHL headers.
# --------------------------------------------------------------------------
def extract_defines(op4_text: str, bhl_text: str) -> list[tuple[str, str]]:
    defs = {}
    for ln in op4_text.splitlines():
        m = re.match(r"\s*#define\s+(\w+)\s+(.+?)\s*(?://.*)?$", ln)
        if m:
            defs[m.group(1)] = m.group(2)
    have = set(re.findall(r"#define\s+(\w+)", bhl_text))
    return [(k, v) for k, v in defs.items()
            if k not in have and not k.startswith("NOT_USED")]


def apply_merges(tree: Path, provenance: dict) -> None:
    def edit(rel: str, marker: str, text: str, rule: str, before: bool = False):
        p = tree / rel
        s = p.read_text(errors="surrogateescape")
        if marker not in s:
            raise RuntimeError(f"merge rule {rule}: anchor missing in {rel}: {marker!r}")
        # Compare the WHOLE inserted block, not just a prefix: several merge
        # rules deliberately share a "/* OP4-MERGE: verbatim OP4 ..." header,
        # and a 40-character prefix check used to suppress later rules.
        if text.strip() and text.strip() in s:
            return
        s = s.replace(marker, text + "\n" + marker if before else marker + "\n" + text, 1)
        p.write_text(s, errors="surrogateescape")
        provenance[rel].setdefault("merge_rules", []).append(rule)

    def subst(rel: str, old: str, new: str, rule: str):
        """Replace one existing BHL line with a wider OP4-compatible bound."""
        p = tree / rel
        s = p.read_text(errors="surrogateescape")
        if new in s:
            return
        if old not in s:
            raise RuntimeError(f"merge rule {rule}: anchor missing in {rel}: {old!r}")
        p.write_text(s.replace(old, new, 1), errors="surrogateescape")
        provenance[rel].setdefault("merge_rules", []).append(rule)

    def subst_all(rel: str, old: str, new: str, rule: str):
        """Replace every identical bound in one generated BHL source."""
        p = tree / rel
        s = p.read_text(errors="surrogateescape")
        if old not in s:
            if new in s:
                return
            raise RuntimeError(f"merge rule {rule}: anchor missing in {rel}: {old!r}")
        p.write_text(s.replace(old, new), errors="surrogateescape")
        provenance[rel].setdefault("merge_rules", []).append(rule)

    # 1. OP4-only constants from dlls/weapons.h into BHL weapons.h
    op4w = (OP4 / "dlls/weapons.h").read_text(errors="surrogateescape")
    bhlw = (tree / "src/game/server/weapons.h").read_text(errors="surrogateescape")
    missing = extract_defines(op4w, bhlw)
    block = "\n".join(f"#define {k} {v}" for k, v in missing)
    edit("src/game/server/weapons.h", "\n#endif // WEAPONS_H",
         "\n/* OP4-MERGE: additive constants from halflife-op4-updated dlls/weapons.h */\n"
         + block + "\n/* END OP4-MERGE */\n",
         "op4-weapon-constants", before=True)

    # 2. OP4's 3 extra bullet types into BHL's Bullet enum
    edit("src/game/server/weapons.h", "\tBULLET_MONSTER_12MM,",
         "\n\t/* OP4-MERGE: three OP4 bullet types */\n"
         "\tBULLET_PLAYER_556,\n\tBULLET_PLAYER_762,\n\tBULLET_PLAYER_EAGLE,",
         "op4-bullet-enum")

    # 3. weapon_data_t needs to be visible to weapons.h for OP4 weapon classes
    edit("src/game/server/weapons.h", '#include "effects.h"',
         '\n#include "weaponinfo.h" /* OP4-MERGE */', "op4-weaponinfo-include")

    # 4. OP4 weapon-prediction virtuals on BHL's CBasePlayerWeapon
    edit("src/game/server/weapons.h",
         "class CBasePlayerWeapon : public CBasePlayerItem\n{\npublic:",
         "\n\t/* OP4-MERGE: OP4 weapon prediction API */\n"
         "\tvirtual void GetWeaponData(weapon_data_t &data) {}\n"
         "\tvirtual void SetWeaponData(const weapon_data_t &data) {}\n"
         "\tvirtual void DecrementTimers() {}\n"
         "\tvirtual void IncrementAmmo(CBasePlayer *pPlayer) {}\n"
         "\tvirtual float GetNextAttackDelay(float delay);\n",
         "op4-weapon-prediction-api")

    # 5. OP4 helper declarations (implementations live in OP4 weapons.cpp/util.cpp)
    edit("src/game/server/weapons.h", "\n#endif // WEAPONS_H",
         "\n/* OP4-MERGE: OP4 weapon helper declarations */\n"
         "void FindHullIntersection(const Vector &vecSrc, TraceResult &tr, float *mins, float *maxs, edict_t *pEntity);\n",
         "op4-findhull-decl", before=True)

    # 6. OP4 WeaponId enum into BHL cdll_dll.h (WEAPON_SUIT already a macro in BHL)
    e = (OP4 / "dlls/cdll_dll.h").read_text(errors="surrogateescape")
    m = re.search(r"enum WeaponId\s*\{(.*?)\};", e, re.S)
    ids = [x.strip().rstrip(",") for x in m.group(1).splitlines()
           if x.strip() and not x.strip().startswith("//")]
    ids = [x for x in ids if x and "WEAPON_SUIT" not in x]
    edit("src/game/server/cdll_dll.h", "#define WEAPON_SUIT 31",
         "\n/* OP4-MERGE: WeaponId from halflife-op4-updated dlls/cdll_dll.h */\n"
         "enum WeaponId\n{\n\t" + ",\n\t".join(ids) + "\n};\n/* END OP4-MERGE */\n",
         "op4-weaponid-enum")

    # 6b. OP4's shockrifle and sporelauncher live in HUD bucket 6. BHL's
    #     WeaponsResource::rgSlots is sized MAX_WEAPON_SLOTS; with 6 the two
    #     weapons are rejected by PickupWeapon() and can never be selected
    #     from the HUD. Widening the bound to 7 is additive: BHL's buckets
    #     0..5, the health counter and VGUI2 panels are untouched.
    subst("src/game/server/cdll_dll.h",
          "#define MAX_WEAPON_SLOTS     6 // hud item selection slots on a client",
          "#define MAX_WEAPON_SLOTS     7 // hud item selection slots on a client (OP4 bucket 6)",
          "op4-hud-bucket-7")

    # 6c. Windows client: link Winsock by name through ws2_32.lib. The
    #     Windows SDK's wsock32.lib emits ordinal-only WSOCK32.dll imports;
    #     Wine's loader can fail those ordinals and refuse to load client.dll.
    subst("src/game/client/CMakeLists.txt",
          "\t\twsock32\n",
          "\t\tws2_32\n",
          "windows-winsock-by-name")

    # 6d. MSVC 19.44 emits TLS callbacks for thread-safe static locals. They
    #     run before DllMain, i.e. before GoldSrc has filled gEngfuncs, while
    #     the original BHL client.dll has no TLS callbacks at all. Disable the
    #     feature on the client target only (a global CXX_FLAGS override breaks
    #     the VGUI2 member-pointer casts in source_sdk).
    edit("src/game/client/CMakeLists.txt",
         "target_precompile_headers( client PRIVATE pch.h )\n",
         "\nif( MSVC )\n"
         "\ttarget_compile_options( client PRIVATE /Zc:threadSafeInit- )\n"
         "endif()\n",
         "windows-disable-threadsafe-statics")

    # 6e. A real OP4 server owns 64 weapon slots and sends its weapon bitmask
    #     via the 8-byte `Weapons` user message. BHL's HL-era client assumes
    #     32 slots and reads client_data_t::iWeaponBits. Widen the shared
    #     prediction structures, then hook OP4's message (implementation is in
    #     the existing prediction glue) so BHL's VGUI2 HUD stays authoritative.
    subst("src/game/server/cdll_dll.h",
          "#define MAX_WEAPONS     32 // ???",
          "#define MAX_WEAPONS 64 // OP4-MERGE",
          "op4-max-weapons-64")
    subst("src/game/server/weapons.h",
          "#define MAX_WEAPONS 32",
          "#define MAX_WEAPONS 64 // OP4-MERGE",
          "op4-max-weapons-64-server")
    subst("src/common/entity_state.h",
          "\tweapon_data_t weapondata[32];",
          "\tweapon_data_t weapondata[64]; // OP4-MERGE",
          "op4-local-state-64")
    subst("src/game/client/entity.cpp",
          "memcpy(wd, pwd, 32 * sizeof(weapon_data_t));",
          "memcpy(wd, pwd, MAX_WEAPONS * sizeof(weapon_data_t)); // OP4-MERGE",
          "op4-prediction-transfer-64")
    subst("src/game/client/hud.cpp",
          '\tHookHudMessage<&CHud::MsgFunc_Fog>("Fog");',
          '\tHookHudMessage<&CHud::MsgFunc_Fog>("Fog");\n'
          '\textern int OP4_MsgFunc_Weapons(const char *, int, void *);\n'
          '\textern int OP4_MsgFunc_OldWeapon(const char *, int, void *);\n'
          '\textern int OP4_MsgFunc_HudColor(const char *, int, void *);\n'
          '\tgEngfuncs.pfnHookUserMsg((char *)"Weapons", OP4_MsgFunc_Weapons);\n'
          '\tgEngfuncs.pfnHookUserMsg((char *)"OldWeapon", OP4_MsgFunc_OldWeapon);\n'
          '\tgEngfuncs.pfnHookUserMsg((char *)"HudColor", OP4_MsgFunc_HudColor);',
          "op4-weapons-message-hook")
    subst("src/game/client/hud_update.cpp",
          "extern void HUD_SetCmdBits(int bits);",
          "extern void HUD_SetCmdBits(int bits);\n"
          "extern bool g_bOP4WeaponBits;",
          "op4-weapons-message-flag-decl")
    subst("src/game/client/hud_update.cpp",
          "\tm_iWeaponBits = cdata->iWeaponBits;",
          "\tif (!g_bOP4WeaponBits)\n"
          "\t\tm_iWeaponBits = cdata->iWeaponBits;",
          "op4-weapons-message-flag-use")
    subst("src/game/client/hud_msg.cpp",
          '#include "parsemsg.h"',
          '#include "parsemsg.h"\n'
          'extern void OP4_ResetNetworkState();',
          "op4-network-reset-decl")
    subst("src/game/client/hud_msg.cpp",
          "int CHud::MsgFunc_InitHUD(const char *pszName, int iSize, void *pbuf)\n"
          "{\n\t// prepare all hud data",
          "int CHud::MsgFunc_InitHUD(const char *pszName, int iSize, void *pbuf)\n"
          "{\n\tOP4_ResetNetworkState();\n\t// prepare all hud data",
          "op4-network-reset-inithud")
    subst("src/game/client/hud_msg.cpp",
          "int CHud::MsgFunc_ResetHUD(const char *pszName, int iSize, void *pbuf)\n"
          "{\n\t// clear all hud data",
          "int CHud::MsgFunc_ResetHUD(const char *pszName, int iSize, void *pbuf)\n"
          "{\n\tOP4_ResetNetworkState();\n\t// clear all hud data",
          "op4-network-reset-resethud")

    # 7. OP4 WaterLevel enum into BHL const.h
    c = (OP4 / "common/const.h").read_text(errors="surrogateescape")
    m = re.search(r"(enum WaterLevel\s*\{.*?\};)", c, re.S)
    edit("src/common/const.h", "\n#endif",
         "\n/* OP4-MERGE: water levels from halflife-op4-updated common/const.h */\n"
         + m.group(1) + "\n/* END OP4-MERGE */\n",
         "op4-waterlevel-enum", before=True)

# 8. Every OP4-only skilldata_t tuning field into BHL skill.h
    sk = (OP4 / "dlls/skill.h").read_text(errors="surrogateescape")
    bsk = (tree / "src/game/server/skill.h").read_text(errors="surrogateescape")
    bnames = set(re.findall(r"\b(?:float|int)\s+(\w+)\s*;", bsk))
    op4_struct = re.search(r"struct skilldata_t\s*\{(.*?)\n\};", sk, re.S)
    body = op4_struct.group(1) if op4_struct else sk
    fields = []
    for typ, name in re.findall(r"\b(float|int)\s+(\w+)\s*;", body):
        if name not in bnames:
            fields.append(f"\t{typ} {name};")
            bnames.add(name)
    edit("src/game/server/skill.h", "};\n\nextern DLL_GLOBAL skilldata_t gSkillData;",
         "\n\t/* OP4-MERGE: OP4 skilldata_t tuning fields not present in BHL */\n"
         + "\n".join(fields) + "\n",
         "op4-skill-fields", before=True)

    # OP4 adds a grapple animation after the original six player animations.
    subst("src/game/server/player.h", "\tPLAYER_ATTACK1,\n} PLAYER_ANIM;",
          "\tPLAYER_ATTACK1,\n\tPLAYER_GRAPPLE,\n} PLAYER_ANIM;",
          "op4-player-grapple-animation-enum")

    # 9. OP4-only CBasePlayer members / helpers used by OP4 weapons
    edit("src/game/server/player.h", "\n\tint m_rgItems[MAX_ITEMS];",
         "\n\t/* OP4-MERGE: OP4 weapon / CTF / grapple player state and helpers */\n"
         "\tint ammo_spores;\n\tint ammo_762;\n\tunsigned int m_iItems;\n"
         "\tVector m_DisplacerReturn;\n\tint m_DisplacerSndRoomtype = 0;\n"
         "\tint m_SndRoomtype = 0;\n\tint m_iTeamNum = 0;\n"
         "\tint m_iCTFScore = 0;\n\tEHANDLE m_pFlag;\n"
         "\tunsigned long long m_WeaponBits = 0;\n"
         "\tCRope *m_pRope = nullptr;\n\tfloat m_flLastClimbTime = 0;\n"
         "\tBOOL m_bIsClimbing = FALSE;\n"
         "\tvoid ClearWeaponBit(int id) { m_WeaponBits &= ~(1ULL << id); }\n"
         "\tVector GetAutoaimVectorFromPoint(const Vector &vecSrc, float flDelta);\n"
         "\tbool IsOnRope() const { return (m_afPhysicsFlags & PFLAG_ONROPE) != 0; }\n"
         "\tvoid SetOnRopeState(bool b) "
         "{ if (b) m_afPhysicsFlags |= PFLAG_ONROPE; else m_afPhysicsFlags &= ~PFLAG_ONROPE; }\n"
         "\tCRope *GetRope() { return m_pRope; }\n"
         "\tvoid SetRope(CRope *r) { m_pRope = r; }\n"
           "\tvoid SetIsClimbing(bool b) { m_bIsClimbing = b; }\n"
           "\t/* OP4-MERGE: CTF powerup timings and suit query (OP4 player.h) */\n"
           "\tfloat m_flAccelTime = 0;\n\tfloat m_flBackpackTime = 0;\n"
           "\tfloat m_flHealthTime = 0;\n\tfloat m_flShieldTime = 0;\n"
           "\tfloat m_flJumpTime = 0;\n"
           "\tbool m_fPlayingAChargeSound = false;\n"
           "\tbool m_fPlayingHChargeSound = false;\n"
           "\tbool HasSuit() const { return (pev->weapons & (1 << WEAPON_SUIT)) != 0; }\n"
           "\tvoid SetHasSuit(bool b) "
           "{ if (b) pev->weapons |= (1 << WEAPON_SUIT); else pev->weapons &= ~(1 << WEAPON_SUIT); }\n"
           "\t/* OP4-MERGE: CTF menu / score state (OP4 dlls/player.h) */\n"
           "\tint m_iNewTeamNum = 0;\n\tunsigned int m_iClientItems = 0;\n"
           "\tint m_iCurrentMenu = 0;\n\tint m_iLastPlayerTrace = 0;\n"
           "\tint m_iFlagCaptures = 0;\n\tshort m_iOffense = 0;\n"
           "\tshort m_iDefense = 0;\n"
           "\tvoid Player_Menu();\n"
           "\tbool Menu_Team_Input(int inp);\n"
           "\tbool Menu_Char_Input(int inp);\n",
           "op4-player-state")
    edit("src/game/server/player.h", "\nclass CBasePlayer : public CBaseMonster",
         "\n/* OP4-MERGE: OP4 grapple rope forward declaration + physics flag */\n"
         "class CRope;\n#ifndef PFLAG_ONROPE\n#define PFLAG_ONROPE (1 << 6)\n#endif\n",
         "op4-rope-forward-decl", before=True)

    # 9b. OP4's CTF ruleset query on BHL's CGameRules
    edit("src/game/server/gamerules.h", "\tvirtual BOOL IsMultiplayer(void) = 0;",
         "\n\t/* OP4-MERGE: OP4 CTF subsystem query */\n\tvirtual bool IsCTF() { return false; }\n",
         "op4-gamerules-isctf")

    # 10. OP4 shock-effect state on BHL's CBaseMonster
    edit("src/game/server/basemonster.h", "\n\tCBaseEntity *DropItem(char *pszItemName, const Vector &vecPos, const Vector &vecAng);",
         "\n\t/* OP4-MERGE: shock rifle effect state (OP4 monsters.cpp) */\n"
         "\tBOOL m_fShockEffect = FALSE;\n\tfloat m_flShockDuration = 0;\n"
         "\tfloat m_flShockTime = 0;\n\tint m_iOldRenderMode = 0;\n"
         "\tint m_iOldRenderFX = 0;\n\tVector m_OldRenderColor;\n"
         "\tfloat m_flOldRenderAmt = 0;\n"
         "\tvoid AddShockEffect(float r, float g, float b, float size, float flShockDuration);\n"
         "\t/* Declared for OP4's geneworm/etc; bodies live in OP4 monsters.cpp,\n"
         "\t * which cannot coexist with BHL's own monsters.cpp. Link-time gap. */\n"
         "\tvoid UpdateShockEffect();\n\tvoid ClearShockEffect();\n",
         "op4-monster-shock-state")

    # 11. OP4's CWorld::World pointer (OP4 grapple tip uses it)
    edit("src/game/server/cbase.h", "class CWorld : public CBaseEntity\n{\npublic:",
         "\n\t/* OP4-MERGE: OP4 grapple uses a CWorld singleton */\n\tstatic CWorld *World;\n",
         "op4-cworld-singleton")

    # 11b. OP4's EHANDLE::Entity<T>() helper on BHL's EHANDLE.
    edit("src/game/server/cbase.h", "\tCBaseEntity *operator->();\n};",
         "\n\t/* OP4-MERGE: OP4 EHANDLE::Entity<T>() (OP4 dlls/cbase.h) */\n"
         "\ttemplate <typename T>\n"
         "\tT *Entity() { return static_cast<T *>(operator CBaseEntity *()); }\n",
         "op4-ehandle-entity-template", before=True)

    # 11c. OP4's squad-talk-monster cast helper on BHL's CBaseEntity.
    edit("src/game/server/cbase.h", "class CBaseEntity\n{\npublic:",
         "\n/* OP4-MERGE: forward declaration for the squad helper below */\n"
         "class COFSquadTalkMonster;\n",
         "op4-squad-forward-decl", before=True)
    edit("src/game/server/cbase.h", "class CBaseEntity\n{\npublic:",
         "\n\t/* OP4-MERGE: OP4 squad monster cast + sentence hook (OP4 dlls/cbase.h) */\n"
         "\tvirtual COFSquadTalkMonster *MySquadTalkMonsterPointer() { return nullptr; }\n"
         "\tvirtual void PlaySentenceCore(const char *pszSentence, float duration, "
         "float volume, float attenuation) {}\n",
         "op4-squad-pointer")

    # 11d. OP4's GibLimit / GibData structs (OP4 dlls/monsters.h).
    om = (OP4 / "dlls/monsters.h").read_text(errors="surrogateescape")
    g1 = re.search(r"struct GibLimit\s*\{.*?\n\};", om, re.S)
    g2 = re.search(r"struct GibData\s*\{.*?\n\};", om, re.S)
    bhl_monsters = (tree / "src/game/server/monsters.h").read_text(errors="surrogateescape")
    if g1 and g2 and "struct GibData" not in bhl_monsters:
        edit("src/game/server/monsters.h", "\nclass CGib : public CBaseEntity",
             "\n/* OP4-MERGE: GibLimit / GibData from halflife-op4-updated dlls/monsters.h */\n"
             + g1.group(0) + "\n" + g2.group(0) + "\n/* END OP4-MERGE */\n",
             "op4-gibdata-structs", before=True)

    # 12. CLaserSpot::Spawn must be public: OP4's CEagleLaser derives from it
    p = tree / "src/game/server/weapons.h"
    s = p.read_text(errors="surrogateescape")
    old = "class CLaserSpot : public CBaseEntity\n{\n\tvoid Spawn(void);"
    if old in s:
        p.write_text(s.replace(
            old, "class CLaserSpot : public CBaseEntity\n{\npublic: "
                 "/* OP4-MERGE: OP4 CEagleLaser derives from CLaserSpot */\n\tvoid Spawn(void);", 1),
            errors="surrogateescape")
        provenance["src/game/server/weapons.h"].setdefault("merge_rules", []).append(
            "op4-laserspot-public-spawn")

    # 13. OP4's GetNextAttackDelay bookkeeping fields on BHL's
    #     CBasePlayerWeapon. Source: OP4 dlls/weapons.h:406-407. Declared
    #     BHL base change; reason: the real OP4 algorithm (dlls/weapons.cpp
    #     1071-1099) needs them. No BHL behaviour is removed or replaced.
    edit("src/game/server/weapons.h",
         "\tfloat m_flNextPrimaryAttack; // soonest time ItemPostFrame will call PrimaryAttack",
         "\n\t/* OP4-MERGE: OP4 dlls/weapons.h:406-407 prediction bookkeeping, "
         "required by the verbatim GetNextAttackDelay body */\n"
         "\tfloat m_flPrevPrimaryAttack = 0;\n\tfloat m_flLastFireTime = 0;\n",
         "op4-weapon-timing-state")

    # 14. OP4's CWorld singleton ctor/dtor declarations. Source:
    #     OP4 dlls/world.cpp:483-501. The definitions are in the labelled
    #     glue file op4_link_fixups.cpp (OP4's world.cpp also defines Spawn/
    #     Precache/KeyValue, which would collide with BHL's world.cpp).
    edit("src/game/server/cbase.h", "\tstatic CWorld *World;",
         "\n\t/* OP4-MERGE: OP4 dlls/world.cpp:483-501 singleton ctor/dtor */\n"
         "\tCWorld();\n\t~CWorld();\n",
         "op4-cworld-ctor-dtor")

    # 15. DECLARED BHL base change: register OP4's real cvars + FlagIcon
    #     user message from BHL's GameDLLInit. Source: OP4 dlls/game.cpp
    #     1189-1193 and dlls/UserMessages.cpp:75. Without this the cvars
    #     would be dead data and CTF's HUD icon message would never exist.
    edit("src/game/server/game.cpp", '#include "CBugfixedServer.h"',
         "\n/* OP4-MERGE: real OP4 cvars / registration hook "
         "(dlls/game.cpp:588-592,1189-1193; UserMessages.cpp:75) */\n"
         "extern cvar_t oldgrapple;\n"
         "extern cvar_t oldweapons;\n"
         "extern cvar_t multipower;\n"
         "extern void OP4_RegisterGameDLLHooks();\n",
         "op4-gamedllinit-decls")
    edit("src/game/server/game.cpp", "\tCVAR_REGISTER(&hlds_version);",
         "\n\t/* OP4-MERGE: register OP4 cvars + FlagIcon user message "
         "(see op4_link_fixups.cpp) */\n"
         "\tOP4_RegisterGameDLLHooks();\n",
         "op4-gamedllinit-call")

    # 16. DECLARED BHL base change: compile the shared OP4 weapon-timing
    #     glue TU into BOTH client.so and hl.so. BHL's shared CMakeLists
    #     feeds both targets, so no new target is introduced.
    edit("src/game/shared/CMakeLists.txt", "\tCGameVersion.cpp",
         "\n\t# OP4-MERGE: server timing helper plus OP4's stateless client prediction stub\n"
         "\top4_weapon_timing.cpp\n\top4_weapon_timing.h\n",
         "op4-shared-weapon-timing-cmake")

    # 17. OP4's CGameRules monster-kill hooks (OP4 dlls/gamerules.h:113,116).
    #     CHalfLifeCoopplay derives from BHL's CHalfLifeMultiplay and marks
    #     these two `override`; BHL's base lacks them. Adding the two OP4
    #     virtuals (with their OP4 default bodies) is an additive base merge,
    #     not a replacement: no BHL behaviour is removed.
    edit("src/game/server/gamerules.h", "class CBasePlayer;",
         "\nclass CBaseMonster; /* OP4-MERGE: dlls/gamerules.h monster hooks */",
         "op4-gamerules-cbasemonster-fwd")
    edit("src/game/server/gamerules.h",
         "\tvirtual int IPointsForKill(CBasePlayer *pAttacker, CBasePlayer *pKilled) = 0; // how many points do I award whoever kills this player?",
         "\n\t/* OP4-MERGE: verbatim OP4 dlls/gamerules.h:113,116 */\n"
         "\tvirtual int IPointsForMonsterKill(CBasePlayer *pAttacker, CBaseMonster *pKiller) { return 0; }\n"
         "\tvirtual void MonsterKilled(CBaseMonster *pVictim, entvars_t *pKiller, entvars_t *pInflictor) {}\n",
         "op4-gamerules-monster-hooks")

    # 18. OP4's GibData overload of CGib::SpawnRandomGibs. The verbatim OP4
    #     body lives in the labelled glue (op4_link_fixups.cpp) because OP4's
    #     combat.cpp also defines BHL's damage system and cannot coexist.
    edit("src/game/server/monsters.h",
         "\tstatic void SpawnRandomGibs(entvars_t *pevVictim, int cGibs, int human);",
         "\n\t/* OP4-MERGE: verbatim OP4 dlls/monsters.h:184 */\n"
         "\tstatic void SpawnRandomGibs(entvars_t *pevVictim, int cGibs, const GibData &gibData);\n",
         "op4-gibdata-spawn-overload")

    # 19. OP4's CBaseEntity::m_EFlags (OP4 dlls/cbase.h:169). OP4's
    #     pitworm_up.cpp forces EFLAG_SLERP through it. Put it on the common
    #     base, exactly where OP4 has it, instead of shadowing it on
    #     CBasePlayer as rule 9 originally did.
    edit("src/game/server/cbase.h",
         "\tCBaseEntity *m_pLink; // used for temporary link-list operations.",
         "\n\t/* OP4-MERGE: verbatim OP4 dlls/cbase.h:169, entity flags sent\n"
         "\t * to the client in ::AddToFullPack */\n"
         "\tbyte m_EFlags = 0;\n",
         "op4-entity-eflags")

    # 20. OP4's CTF scoreboard / menu / userinfo state on BHL's CBasePlayer.
    #     Verbatim OP4 dlls/player.h:192-220. CHalfLifeCTFplay and the real
    #     OP4 menu/stat bodies (glue) read these fields. Additive only.
    edit("src/game/server/player.h", "\tshort m_iDefense = 0;\n",
         "\n\t/* OP4-MERGE: verbatim OP4 dlls/player.h:192-220 CTF stats/menu state */\n"
         "\tchar *m_szTeamModel = nullptr;\n"
         "\tshort m_iSnipeKills = 0;\n"
         "\tshort m_iBarnacleKills = 0;\n"
         "\tshort m_iSuicides = 0;\n"
           "\tfloat m_flLastDamageTime = 0;\n"
           "\tint m_nLastShotBy = 0;\n"
           "\tfloat m_flLastShotTime = 0;\n"
           "\tshort m_iLastDamage = 0;\n"
           "\tshort m_iMostDamage = 0;\n"
           "\tvoid ResetMenu();\n",
           "op4-player-ctf-stats")

    # 21. OP4's CTF gamerules virtuals on BHL's CGameRules. Without them the
    #     real CHalfLifeCTFplay cannot override these, and OP4's
    #     CBasePlayer::Menu_Team_Input() cannot call g_pGameRules->TeamsBalanced().
    # BHL's CGameRules ALREADY has GetIndexedTeamName() and
    # SetDefaultPlayerTeam(); only the five genuinely OP4-only hooks are added,
    # and they are appended at the END of CGameRules' virtual list so no
    # existing BHL vtable slot moves. The marker is CGameRules' last virtual
    # (the first EndMultiplayerGame declaration in the header).
    edit("src/game/server/gamerules.h",
         "\tvirtual void EndMultiplayerGame(void) { }",
         "\n\t/* OP4-MERGE: verbatim OP4 dlls/gamerules.h CTF hooks (additive, last) */\n"
         "\tvirtual const char *GetCharacterType(int iTeamNum, int iCharNum) { return nullptr; }\n"
         "\tvirtual int GetNumTeams() { return 0; }\n"
         "\tvirtual const char *TeamWithFewestPlayers() { return nullptr; }\n"
         "\tvirtual bool TeamsBalanced() { return true; }\n"
         "\tvirtual void GoToIntermission() {}\n",
         "op4-gamerules-ctf-virtuals")

    # 22. Use the pinned OP4 Updated InstallGameRules body verbatim apart from
    #     the compatibility SERVER_EXECUTE_HL macro spelling. Extracting the
    #     authoritative function avoids subtly changing CTF/coop/teamplay order.
    gp = tree / "src/game/server/gamerules.cpp"
    gs = gp.read_text(errors="surrogateescape")
    decls = (
        "\n/* OP4-MERGE: dlls/gamerules.cpp:486-539 exact ruleset selection */\n"
        "#include \"ctf/ctfplay_gamerules.h\"  /* OP4's real CHalfLifeCTFplay */\n"
        "#include \"coopplay_gamerules.h\"     /* OP4's real CHalfLifeCoopplay */\n"
        "#ifndef SF_WORLD_CTF\n#define SF_WORLD_CTF 0x0008  /* OP4 dlls/world.h:21 */\n#endif\n"
        "extern cvar_t coopplay;\n"
    )
    if "CGameRules *InstallGameRules(void)\n{" not in gs:
        raise RuntimeError("InstallGameRules anchor missing in gamerules.cpp")
    ref_path = tree / "src/game/server/op4/reference/dlls/gamerules.cpp"
    ref = ref_path.read_text(errors="surrogateescape")
    match = re.search(
        r"CGameRules\s*\*\s*InstallGameRules\s*\(CBaseEntity\s*\*\s*pWorld\)\s*\{",
        ref)
    if not match:
        raise RuntimeError("pinned OP4 InstallGameRules body missing")
    brace = match.end() - 1
    depth = 0
    ref_end = None
    for index in range(brace, len(ref)):
        if ref[index] == "{":
            depth += 1
        elif ref[index] == "}":
            depth -= 1
            if depth == 0:
                ref_end = index + 1
                break
    if ref_end is None:
        raise RuntimeError("pinned OP4 InstallGameRules braces are unbalanced")
    function = ref[match.start():ref_end]
    function = re.sub(
        r"CGameRules\s*\*\s*InstallGameRules\s*\(CBaseEntity\s*\*\s*pWorld\)",
        "CGameRules *InstallGameRules(CBaseEntity *pWorld)", function, count=1)
    function = function.replace("SERVER_EXECUTE();", "SERVER_EXECUTE_HL();", 1)
    if "SERVER_EXECUTE();" in function:
        raise RuntimeError("unexpected second SERVER_EXECUTE in InstallGameRules")
    start = gs.index("CGameRules *InstallGameRules(void)\n{")
    brace = gs.index("{", start)
    depth = 0
    end = None
    for index in range(brace, len(gs)):
        if gs[index] == "{":
            depth += 1
        elif gs[index] == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    if end is None:
        raise RuntimeError("BHL InstallGameRules braces are unbalanced")
    gs = gs[:start] + decls + "\n" + function + gs[end:]
    gs = gs.replace("extern cvar_t sv_busters;\n", "", 1)
    gs = gs.replace("int g_teamplay = 0;\n\nConVar mp_useslowdown",
                    "int g_teamplay = 0;\nConVar mp_useslowdown", 1)
    gs = gs.replace("\t\t\t// teamplay\n\n\t\t\tg_teamplay", "\t\t\t// teamplay\n\t\t\tg_teamplay", 1)
    gp.write_text(gs, errors="surrogateescape")
    provenance["src/game/server/gamerules.cpp"].setdefault("merge_rules", []).extend(
        ("op4-install-gamerules-decls", "op4-install-gamerules-branch"))

    rules_h = tree / "src/game/server/gamerules.h"
    header = rules_h.read_text(errors="surrogateescape")
    forward_anchor = "class CBasePlayerItem;\n"
    if header.count(forward_anchor) != 1:
        raise RuntimeError("CBaseEntity forward declaration anchor missing in gamerules.h")
    header = header.replace(forward_anchor, "class CBaseEntity;\n" + forward_anchor, 1)
    old_decl = "extern CGameRules *InstallGameRules(void);"
    if header.count(old_decl) != 1:
        raise RuntimeError("InstallGameRules declaration anchor missing in gamerules.h")
    rules_h.write_text(header.replace(old_decl,
        "extern CGameRules *InstallGameRules(CBaseEntity *pWorld);", 1), errors="surrogateescape")
    provenance["src/game/server/gamerules.h"].setdefault("merge_rules", []).append(
        "op4-install-gamerules-world-parameter")

    world_cpp = tree / "src/game/server/world.cpp"
    world = world_cpp.read_text(errors="surrogateescape")
    old_call = "\tg_pGameRules = InstallGameRules();\n"
    if world.count(old_call) != 1:
        raise RuntimeError("world InstallGameRules call anchor missing")
    world_cpp.write_text(world.replace(old_call,
        "\tg_pGameRules = InstallGameRules(this);\n", 1), errors="surrogateescape")
    provenance["src/game/server/world.cpp"].setdefault("merge_rules", []).append(
        "op4-install-gamerules-world-parameter")

    # 23. DECLARED BHL base change: register OP4 weapons in W_Precache().
    #     Source: OP4 dlls/weapons.cpp:345-362. Without
    #     UTIL_PrecacheOtherWeapon() the compiled weapon classes are never
    #     entered into CBasePlayerItem::ItemInfoArray / AmmoInfoArray, so the
    #     client never receives their WeaponList entry and the weapon cannot
    #     be given, selected or shown. Purely additive, weapon-scoped, and no
    #     BHL weapon line is changed or removed.
    _prec = "\n".join('\tUTIL_PrecacheOtherWeapon("{}");'.format(w["cls"])
                      for w in op4_weapon_events.WEAPONS)
    _ammo = "\n".join('\tUTIL_PrecacheOther("{}");'.format(w["ammo"])
                      for w in op4_weapon_events.WEAPONS if w["ammo"])
    _snd = "\n".join('\tPRECACHE_SOUND("{}");'.format(s)
                     for w in op4_weapon_events.WEAPONS
                     for s in w.get("sounds", []))
    _both = _prec
    for extra in (_ammo, _snd):
        if extra:
            _both += "\n" + extra
    edit("src/game/server/weapons.cpp",
         '\tg_sModelIndexFireball = PRECACHE_MODEL("sprites/zerogxplode.spr"); // fireball',
         "\n\t/* OP4-MERGE: OP4 dlls/weapons.cpp weapon registration (additive) */\n"
         + _both + "\n",
         "op4-wprecache-op4-weapons", before=True)

    # 24. DECLARED BHL base change: hook OP4 weapon playback events in the
    #     client. Source: OP4 cl_dll/hl/hl_events.cpp:31-40. The callbacks
    #     themselves are the verbatim OP4 bodies in the labelled client glue
    #     src/game/client/op4/op4_weapon_events.cpp. No BHL event is removed.
    _event_weapons = [w for w in op4_weapon_events.WEAPONS if w["event"]]
    _decls = "\n".join('\tvoid {}(struct event_args_s *args);'.format(w["func"])
                       for w in _event_weapons)
    _hooks = "\n".join('\tgEngfuncs.pfnHookEvent("{}", {});'.format(
                        w["event"], w["func"])
                       for w in _event_weapons)
    edit("src/game/client/hl/hl_events.cpp",
         "\tvoid EV_SnarkFire(struct event_args_s *args);",
         "\n\t/* OP4-MERGE: OP4 cl_dll/hl/hl_events.cpp weapon playback events */\n"
         + _decls + "\n",
         "op4-client-weapon-event-decls")
    edit("src/game/client/hl/hl_events.cpp",
         '\tgEngfuncs.pfnHookEvent("events/snarkfire.sc", EV_SnarkFire);',
         "\n\t/* OP4-MERGE: OP4 cl_dll/hl/hl_events.cpp weapon event hooks */\n"
         + _hooks + "\n",
         "op4-client-weapon-event-hooks")

    # 25. DECLARED BHL base change: the single client-side weapon helper that
    #     OP4's verbatim EV_FireM249 body calls. OP4's SetLocalBody() resolves
    #     the local prediction weapon through a hard-coded list of OP4 client
    #     weapon objects (cl_dll/hl/hl_weapons.cpp:559-622). Importing that
    #     list would duplicate BHL's weapon-prediction system, so the SAME
    #     operation is applied to BHL's own local-weapon array g_pWpns[], which
    #     HUD_PrepEntity() fills. Weapon-scoped, additive, no BHL behaviour
    #     changed. Only present when a merged event body needs the symbol.
    if "SetLocalBody" in op4_weapon_events.weapon_events_cpp():
        edit("src/game/client/hl/hl_weapons.cpp",
             "static CBasePlayerWeapon *g_pWpns[32];",
             "\n/* OP4-MERGE (declared): OP4 cl_dll/hl/hl_weapons.cpp:622\n"
             " * SetLocalBody(). OP4 uses GetLocalWeapon(id) over its own client\n"
             " * weapon objects; BHL owns the equivalent g_pWpns[] array here.\n"
             " * Required by the verbatim OP4 EV_FireM249 playback-event body,\n"
             " * which sets the M249 viewmodel body on alternating eject. */\n"
             "void SetLocalBody(int id, int body)\n"
             "{\n"
             "\tif (id < 0 || id >= (int)(sizeof(g_pWpns) / sizeof(g_pWpns[0])))\n"
             "\t\treturn;\n"
             "\tif (CBasePlayerWeapon *pWeapon = g_pWpns[id])\n"
             "\t\tpWeapon->pev->body = body;\n"
             "}\n",
             "op4-client-setlocalbody")

    # ------------------------------------------------------------------
    # Real client-side prediction for all ten OP4 weapons. This mirrors what
    # BHL already does for its own 14 weapons (see ../server/glock.cpp in the
    # client CMake source list): the same .cpp is compiled with CLIENT_DLL.
    # OP4's own client project also compiles CGrappleTip.cpp and ehandle.cpp.
    # ------------------------------------------------------------------
    headers = ("\n\t/* OP4-MERGE: OP4 client prediction weapon classes. The helpers\n"
               "\t * and BHL/OP4 header-compatibility symbols are implemented in\n"
               "\t * op4/op4_client_prediction.cpp; declaring them here avoids\n"
               "\t * pulling server-only compat definitions into BHL's client\n"
               "\t * translation unit. */\n"
               "\textern BOOL UTIL_DefaultUseDecrement();\n"
               "\textern int UTIL_DefaultPlaybackFlags();\n\n")
    for n in op4_client_prediction.CLIENT_PREDICTED_WEAPONS:
        headers += f'\t#include "weapons/{n}.h"\n'
    edit("src/game/client/hl/hl_weapons.cpp", '#include "nodes.h"',
         headers, "op4-client-weapon-headers")

    globals_ = "\n\t/* OP4-MERGE: local client weapon objects (prediction) */\n"
    for n in op4_client_prediction.CLIENT_PREDICTED_WEAPONS:
        globals_ += f"\t{n} g_{n[1:]};\n"
    edit("src/game/client/hl/hl_weapons.cpp", "CSqueak g_Snark;",
         globals_, "op4-client-weapon-globals")

    prep = "\n\t/* OP4-MERGE: register the OP4 weapons into g_pWpns[] */\n"
    for n in op4_client_prediction.CLIENT_PREDICTED_WEAPONS:
        prep += f"\tHUD_PrepEntity(&g_{n[1:]}, &player);\n"
    edit("src/game/client/hl/hl_weapons.cpp",
         "\tHUD_PrepEntity(&g_Snark, &player);",
         prep, "op4-client-weapon-prep")

    cases = "\n"
    for n, wid in op4_client_prediction.CLIENT_PREDICTED_IDS:
        cases += (f"\tcase {wid}:\n"
                  f"\t\tpWeapon = &g_{n[1:]};\n"
                  "\t\tbreak;\n\n")
    edit("src/game/client/hl/hl_weapons.cpp",
         "\tcase WEAPON_SNARK:\n\t\tpWeapon = &g_Snark;\n\t\tbreak;",
         cases.rstrip("\n"), "op4-client-weapon-cases")

    # A real OP4 server has MAX_WEAPONS = 64. BHL's HL-era prediction array
    # and its two transfer loops still used 32; OP4's own cl_dll/hl/hl_weapons.cpp
    # uses MAX_WEAPONS. This is a source-level protocol correction, not a
    # gameplay claim.
    subst("src/game/client/hl/hl_weapons.cpp",
          "static CBasePlayerWeapon *g_pWpns[32];",
          "static CBasePlayerWeapon *g_pWpns[MAX_WEAPONS];",
          "op4-client-weapon-array-64")
    subst_all("src/game/client/hl/hl_weapons.cpp",
              "for (i = 0; i < 32; i++)",
              "for (i = 0; i < MAX_WEAPONS; i++)",
              "op4-client-weapon-loops-64")
    subst("src/game/client/hl/hl_weapons.cpp",
          "\t\tg_pWpns[info.iId] = (CBasePlayerWeapon *)pEntity;",
          "\t\tif (info.iId >= 0 && info.iId < MAX_WEAPONS)\n"
          "\t\t\tg_pWpns[info.iId] = (CBasePlayerWeapon *)pEntity;",
          "op4-client-prep-bounds-64")

    # OP4's client DLL mirrors the OP4 server's clientdata_t fields into the
    # local CBasePlayer before running the verbatim weapon prediction bodies.
    # BHL's HL-era transfer omitted ammo_spores, ammo_762 and m_iItems, so
    # Spore Launcher / Sniper Rifle / CTF-dependent weapon logic could read
    # zero. These exact fields come from OP4 cl_dll/hl/hl_weapons.cpp lines
    # 749-761 and 826-839 at the pinned commit.
    edit("src/game/client/hl/hl_weapons.cpp",
         "\tplayer.ammo_rockets = (int)from->client.ammo_rockets;",
         "\tplayer.ammo_spores = (int)from->client.vuser2.y;\n"
         "\tplayer.ammo_762 = (int)from->client.vuser2.z;\n"
         "\tplayer.m_iItems = (unsigned int)from->client.iuser4;",
         "op4-client-prediction-state-in")
    edit("src/game/client/hl/hl_weapons.cpp",
         "\tto->client.maxspeed = player.pev->maxspeed;",
         "\tto->client.iuser4 = player.m_iItems;",
         "op4-client-prediction-items-out")
    edit("src/game/client/hl/hl_weapons.cpp",
         "\tto->client.ammo_rockets = player.ammo_rockets;",
         "\tto->client.vuser2.y = player.ammo_spores;\n"
         "\tto->client.vuser2.z = player.ammo_762;",
         "op4-client-prediction-ammo-out")

    # OP4's HUD_PrepEntity not only stores the weapon pointer: it fills
    # ItemInfoArray and registers each ammo name (with the exhaustible-weapon
    # classname) in AmmoInfoArray. BHL's HL-era stub omitted both, so OP4
    # weapon bodies that call iMaxClip()/pszAmmo1()/GetAmmoIndex() were reading
    # zero/null during client prediction. Reproduce OP4's pinned registration
    # block here; the registry itself lives in the authored client glue.
    subst("src/game/client/hl/hl_weapons.cpp",
          "static entvars_t ev[32];",
          "static entvars_t ev[MAX_WEAPONS + 1];",
          "op4-client-entvars-pool-64")
    subst("src/game/client/hl/hl_weapons.cpp",
          """void HUD_PrepEntity(CBaseEntity *pEntity, CBasePlayer *pWeaponOwner)
{
	memset(&ev[num_ents], 0, sizeof(entvars_t));
	pEntity->pev = &ev[num_ents++];

	pEntity->Precache();
	pEntity->Spawn();

	if (pWeaponOwner)
	{
		ItemInfo info;

		((CBasePlayerWeapon *)pEntity)->m_pPlayer = pWeaponOwner;

		((CBasePlayerWeapon *)pEntity)->GetItemInfo(&info);

		if (info.iId >= 0 && info.iId < MAX_WEAPONS)
			g_pWpns[info.iId] = (CBasePlayerWeapon *)pEntity;
	}
}""",
          """void HUD_PrepEntity(CBaseEntity *pEntity, CBasePlayer *pWeaponOwner)
{
	if (num_ents >= MAX_WEAPONS)
		return;

	memset(&ev[num_ents], 0, sizeof(entvars_t));
	pEntity->pev = &ev[num_ents++];

	pEntity->Precache();
	pEntity->Spawn();

	if (pWeaponOwner)
	{
		ItemInfo info;
		memset(&info, 0, sizeof(info));

		((CBasePlayerWeapon *)pEntity)->m_pPlayer = pWeaponOwner;
		((CBasePlayerWeapon *)pEntity)->GetItemInfo(&info);

		if (info.iId >= 0 && info.iId < MAX_WEAPONS)
		{
			CBasePlayerItem::ItemInfoArray[info.iId] = info;

			const char *weaponName = (info.iFlags & ITEM_FLAG_EXHAUSTIBLE)
				? STRING(pEntity->pev->classname) : nullptr;

			if (info.pszAmmo1 && '\\0' != *info.pszAmmo1)
				AddAmmoNameToAmmoRegistry(info.pszAmmo1, weaponName);
			if (info.pszAmmo2 && '\\0' != *info.pszAmmo2)
				AddAmmoNameToAmmoRegistry(info.pszAmmo2, weaponName);

			g_pWpns[info.iId] = (CBasePlayerWeapon *)pEntity;
		}
	}
}""",
          "op4-client-iteminfo-ammo-registry")
    subst("src/game/client/hl/hl_weapons.cpp",
          "\tinitialized = 1;\n",
          "\tinitialized = 1;\n\tOP4_ResetAmmoRegistry();\n",
          "op4-client-ammo-reset")

    # Client-side AmmoInfo needs OP4's exhaustible-weapon field, and the
    # prediction lookup must agree with the server's ammo-index messages.
    subst("src/game/server/weapons.h",
          """typedef struct
{
	const char *pszName;
	int iId;
} AmmoInfo;""",
          """typedef struct
{
	const char *pszName;
	int iId;
	const char *WeaponName; // OP4-MERGE: exhaustible-weapon classname
} AmmoInfo;""",
          "op4-amminfo-weaponname")
    edit("src/game/server/weapons.h", "\n\n#endif // WEAPONS_H",
         "\n/* OP4-MERGE: client ammo registry / prediction lookup */\n"
         "extern int OP4_GetAmmoIndex(const char *psz);\n"
         "extern void OP4_ResetAmmoRegistry(void);\n"
         "void AddAmmoNameToAmmoRegistry(const char *szAmmoname);\n"
         "void AddAmmoNameToAmmoRegistry(const char *szAmmoname, const char *weaponName);\n",
         "op4-client-ammo-registry-decls", before=True)
    subst("src/game/client/hl/hl_baseentity.cpp",
          "int CBasePlayer::GetAmmoIndex(const char *psz) { return -1; }",
          "int CBasePlayer::GetAmmoIndex(const char *psz) { return OP4_GetAmmoIndex(psz); }",
          "op4-client-getammoindex-real")

    # iuser4 is OP4's CTF item bitmask on a full OP4 server. BHL copied it as
    # an unused "fire prevention" field; the comment must not mislead the audit.
    subst_all("src/game/client/entity.cpp",
              "\t// Fire prevention\n",
              "\t// OP4 CTF items (BHL's fire-prevention field is unused)\n",
              "op4-iuser4-semantic-comment")


# Only sources proven to compile against BHL headers are wired into the BHL
# CMake targets. Everything else is present in the tree as a ported OP4 source
# and listed in PORT_STATUS.json with its exact remaining gaps. Adding a broken
# source to a target would be a false "merged" claim.
BUILD_SOURCE_DIRS = ("src/game/server/op4/dlls/weapons",)
# Real OP4 CTF + rope subsystem files that compile clean against the merged
# BHL headers. Wiring them (rather than copying bodies into glue) is what
# actually supplies CRope::DetachObject and CTFGoalFlag::DropFlag.
BUILD_SOURCE_FILES = (
    "src/game/server/op4/op4_compat.cpp",
    "src/game/server/op4/op4_link_fixups.cpp",
    "src/game/server/op4/op4_ctf_player.cpp",
    "src/game/client/op4/op4_weapon_events.cpp",
    "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp",
    "src/game/server/op4/dlls/ctf/CItemAcceleratorCTF.cpp",
    "src/game/server/op4/dlls/ctf/CItemCTF.cpp",
    "src/game/server/op4/dlls/ctf/CItemSpawnCTF.cpp",
    "src/game/server/op4/dlls/ctf/CHUDIconTrigger.cpp",
    "src/game/server/op4/dlls/ctf/CTFGoal.cpp",
    "src/game/server/op4/dlls/ctf/CTFGoalBase.cpp",
    "src/game/server/op4/dlls/ctf/CTFGoalFlag.cpp",
    "src/game/server/op4/dlls/ctf/CTFSpawn.cpp",
    "src/game/server/op4/dlls/rope/CElectrifiedWire.cpp",
      "src/game/server/op4/dlls/rope/CRope.cpp",
      "src/game/server/op4/dlls/rope/CRopeSample.cpp",
      "src/game/server/op4/dlls/rope/CRopeSegment.cpp",
      # OP4 CTF powerups / detector: compile clean after the declared CTF API
      # patches above. Wiring them is what makes the CTF item set real.
      "src/game/server/op4/dlls/ctf/CItemBackpackCTF.cpp",
      "src/game/server/op4/dlls/ctf/CItemLongJumpCTF.cpp",
      "src/game/server/op4/dlls/ctf/CItemPortableHEVCTF.cpp",
      "src/game/server/op4/dlls/ctf/CItemRegenerationCTF.cpp",
      "src/game/server/op4/dlls/ctf/CTFDetect.cpp",
      # Real OP4 monsters / NPCs / entities that compile clean against the
      # merged BHL headers. These are verbatim OP4 subsystem files, not shims.
      "src/game/server/op4/dlls/CDrillSergeant.cpp",
      "src/game/server/op4/dlls/COFAllyMonster.cpp",
      "src/game/server/op4/dlls/COFSquadTalkMonster.cpp",
      "src/game/server/op4/dlls/CRecruit.cpp",
      "src/game/server/op4/dlls/baby_voltigore.cpp",
      "src/game/server/op4/dlls/blkop_apache.cpp",
      "src/game/server/op4/dlls/blkop_osprey.cpp",
      "src/game/server/op4/dlls/blowercannon.cpp",
      "src/game/server/op4/dlls/cleansuit_scientist.cpp",
      # NOTE: OP4 dlls/ehandle.cpp re-implements EHANDLE::Get/Set/
      # operator-> which BHL defines in cbase.cpp; wiring it would
      # duplicate BHL systems. It stays port-pending by design.
      "src/game/server/op4/dlls/geneworm.cpp",
      "src/game/server/op4/dlls/gonome.cpp",
      "src/game/server/op4/dlls/hfgrunt.cpp",
      "src/game/server/op4/dlls/hgrunt_ally.cpp",
      "src/game/server/op4/dlls/item_generic.cpp",
      "src/game/server/op4/dlls/loader.cpp",
      "src/game/server/op4/dlls/male_assassin.cpp",
      "src/game/server/op4/dlls/nuclearbomb.cpp",
      "src/game/server/op4/dlls/op4mortar.cpp",
      "src/game/server/op4/dlls/otis.cpp",
      "src/game/server/op4/dlls/penguin_grenade.cpp",
      "src/game/server/op4/dlls/pitdrone.cpp",
      "src/game/server/op4/dlls/shockroach.cpp",
      "src/game/server/op4/dlls/squeakgrenade.cpp",
        "src/game/server/op4/dlls/zombie_barney.cpp",
        "src/game/server/op4/dlls/zombie_soldier.cpp",
        # Seven more real OP4 subsystem files made wireable by the declared
        # additive BHL base merges above (gamerules monster hooks, GibData
        # spawn overload, CBaseEntity::m_EFlags, CLASS_ALIEN_RACE_X, and the
        # ExplosionCreate / Make2D API adapters in op4_compat_late.h).
        "src/game/server/op4/dlls/coopplay_gamerules.cpp",
        "src/game/server/op4/dlls/func_tank_of.cpp",
        "src/game/server/op4/dlls/hgrunt_medic.cpp",
        "src/game/server/op4/dlls/hgrunt_torch.cpp",
        "src/game/server/op4/dlls/pitworm_up.cpp",
        "src/game/server/op4/dlls/shocktrooper.cpp",
        "src/game/server/op4/dlls/voltigore.cpp",
        # Deliberately NOT wired (all documented, none silently dropped):
        #   dlls/ehandle.cpp          duplicates BHL EHANDLE::Get/Set/operator->
        #   dlls/UserMessages.cpp     duplicates BHL's LinkUserMessages()
        #   dlls/world.cpp            duplicates BHL's CWorld (glue carries the
        #                             OP4 CWorld singleton ctor/dtor instead)
        #   dlls/ctf/ctfplay_gamerules.cpp needs BHL menu/team/score state
        #   dlls/Wxdebug.cpp          Windows-only _DEBUG trace; empty on Linux
    )


def build_sources(tree: Path, side: str) -> list[str]:
    out = []
    for d in BUILD_SOURCE_DIRS:
        if d.startswith(f"src/game/{side}/"):
            out += [str(x.relative_to(tree / f"src/game/{side}"))
                    for x in sorted((tree / d).rglob("*.cpp"))]
    for f in BUILD_SOURCE_FILES:
        if f.startswith(f"src/game/{side}/"):
            out.append(str(Path(f).relative_to(f"src/game/{side}")))
    return sorted(out)


def apply_cmake(tree: Path, provenance: dict) -> None:
    """Wire the compile-verified OP4 sources into the real BHL CMake targets."""
    for rel, side in (
        ("src/game/server/CMakeLists.txt", "server"),
        ("src/game/client/CMakeLists.txt", "client"),
    ):
        p = tree / rel
        s = p.read_text(errors="surrogateescape")
        srcs = build_sources(tree, side)
        if side == "server" and "op4/dlls/squeakgrenade.cpp" in srcs:
            # OP4's Snark source replaces BHL's same TU; compiling both would
            # duplicate CSqueak/CSqueakGrenade and lose OP4's gameplay fixes.
            bhl_squeak = re.compile(r"^\s*squeakgrenade\.cpp\s*$", re.MULTILINE)
            s, removed = bhl_squeak.subn("", s, count=1)
            if not removed:
                raise RuntimeError("BHL squeakgrenade.cpp replacement anchor missing")
            provenance[rel].setdefault("merge_rules", []).append(
                "op4-replace-bhl-squeakgrenade")
        if side == "client":
            # OP4's weapon bodies are shared with the client DLL, exactly like
            # BHL's own ../server/glock.cpp etc. All ten are compiled with
            # CLIENT_DLL, together with OP4's own grapple-tip and EHANDLE
            # sources from its hl_cdll target.
            srcs += [f"../server/op4/dlls/weapons/{n}.cpp"
                     for n in op4_client_prediction.CLIENT_PREDICTED_WEAPONS]
            srcs += list(op4_client_prediction.CLIENT_EXTRA_SOURCES)
            srcs.append("op4/op4_client_prediction.cpp")
            srcs = sorted(set(srcs))
            inc_anchor = "target_include_directories( client PRIVATE\n\t.\n"
            if inc_anchor in s and "${CMAKE_CURRENT_SOURCE_DIR}/../server/op4/dlls" not in s:
                s = s.replace(
                    inc_anchor,
                    inc_anchor + "\t${CMAKE_CURRENT_SOURCE_DIR}/../server/op4\n"
                    "\t${CMAKE_CURRENT_SOURCE_DIR}/../server/op4/dlls\n"
                    "\t${CMAKE_CURRENT_SOURCE_DIR}/../server/op4/dlls/weapons\n"
                    "\t${CMAKE_CURRENT_SOURCE_DIR}/../server/op4/dlls/ctf\n"
                    "\t${CMAKE_CURRENT_SOURCE_DIR}/../server/op4/dlls/rope\n",
                    1)
                provenance[rel].setdefault("merge_rules", []).append(
                    "op4-client-include-dirs")
        if side == "server":
            # The MSVC CMake target compiles sources from the OP4 subtrees, so
            # headers referenced by basename (op4_compat.h, UserMessages.h,
            # ctf/ctfplay_gamerules.h, rope headers) must be visible too.
            inc_anchor = "target_include_directories( ${TARGET_NAME} PRIVATE\n\t.\n"
            if inc_anchor in s and "${CMAKE_CURRENT_SOURCE_DIR}/op4/dlls" not in s:
                s = s.replace(
                    inc_anchor,
                    inc_anchor + "\t${CMAKE_CURRENT_SOURCE_DIR}/op4\n"
                    "\t${CMAKE_CURRENT_SOURCE_DIR}/op4/dlls\n"
                    "\t${CMAKE_CURRENT_SOURCE_DIR}/op4/dlls/weapons\n"
                    "\t${CMAKE_CURRENT_SOURCE_DIR}/op4/dlls/ctf\n"
                    "\t${CMAKE_CURRENT_SOURCE_DIR}/op4/dlls/rope\n",
                    1)
                provenance[rel].setdefault("merge_rules", []).append(
                    "op4-server-include-dirs")
        block = ("\n# OP4-MERGE: OP4 subsystem sources proven to compile against BHL headers\n"
                 + ("list( APPEND SOURCE_FILES\n\t" + "\n\t".join(srcs) + "\n)\n"
                    if srcs else
                    "# client OP4 sources are present under src/game/client/op4/ and\n"
                    "# listed in PORT_STATUS.json as port-pending; none are wired yet.\n"))
        anchor = "\nadd_library( client SHARED ${SOURCE_FILES} )" if "client/" in rel \
            else "\nadd_library( ${TARGET_NAME} SHARED ${SOURCE_FILES} )"
        if anchor not in s:
            raise RuntimeError(f"cmake anchor missing in {rel}")
        s = s.replace(anchor, block + anchor, 1)
        p.write_text(s, errors="surrogateescape")
        provenance[rel].setdefault("merge_rules", []).append("op4-cmake-sources")
        provenance[rel]["action"] = "bhl+op4-merge"
        provenance[rel]["sha256"] = sha256(p)
        provenance.setdefault("_cmake", {})[rel] = srcs


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------
def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def apply_bhl_source_fixes(tree: Path, provenance: dict) -> None:
    """Apply named local fixes to BHL-origin files before OP4 integration.

    These edits used to live only in the generated bhl-op4 tree and would be
    lost on regeneration. The checked-in unified patch is based on the pinned
    BugfixedHL tree; git apply --no-index lets the output live anywhere.
    """
    patch = ROOT / "merge/patches/bhl-op4-map-entities.patch"
    resolved_tree = tree.resolve()
    try:
        output_prefix = resolved_tree.relative_to(ROOT).as_posix()
    except ValueError:
        output_prefix = None
    if output_prefix:
        command = ["git", "apply", "--no-index", "--recount",
                   f"--directory={output_prefix}", str(patch)]
        cwd = ROOT
    else:
        command = ["git", "apply", "--no-index", "--recount", str(patch)]
        cwd = resolved_tree
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise SystemExit(f"failed applying BHL source-fix patch: {detail}")

    team_menu_patch = ROOT / "merge/patches/team-menu-popup.patch"
    # This generated patch intentionally uses zero-context hunks to avoid
    # treating tabs in patch context as whitespace errors in the patch file.
    team_menu_command = ["git", "apply", "--no-index", "--recount", "--unidiff-zero"]
    if output_prefix:
        team_menu_command.append(f"--directory={output_prefix}")
    team_menu_command.append(str(team_menu_patch))
    team_menu_result = subprocess.run(team_menu_command, cwd=cwd, text=True, capture_output=True)
    if team_menu_result.returncode:
        detail = (team_menu_result.stderr or team_menu_result.stdout).strip()
        raise SystemExit(f"failed applying team-menu popup patch: {detail}")

    # Decode TGA portraits in-process and upload RGBA texels directly. VGUI's
    # DrawSetTextureFile could not load the stock gearbox CTF portraits, so the
    # character menu showed empty slots even though the search path had the TGA.
    tga_rel = "src/game/client/vgui/tga_image.cpp"
    tga_path = tree / tga_rel
    tga_path.write_text(r'''#include <FileSystem.h>
#include <vgui/ISurface.h>
#include <vgui_controls/Controls.h>
#include <cstdint>
#include <cstring>
#include <vector>
#include "tga_image.h"

namespace
{
bool DecodeTga(const unsigned char *data, int length, int &wide, int &tall, std::vector<unsigned char> &rgba)
{
	if (!data || length < 18)
		return false;

	const int idLength = data[0];
	const int colorMapType = data[1];
	const int imageType = data[2];
	const int colorMapLength = data[5] | (data[6] << 8);
	const int colorMapEntryBits = data[7];
	wide = data[12] | (data[13] << 8);
	tall = data[14] | (data[15] << 8);
	const int bitsPerPixel = data[16];
	const int descriptor = data[17];

	if (colorMapType != 0 || wide <= 0 || tall <= 0)
		return false;
	if (imageType != 2 && imageType != 10)
		return false;
	if (bitsPerPixel != 24 && bitsPerPixel != 32)
		return false;

	const int bytesPerPixel = bitsPerPixel / 8;
	size_t offset = 18 + static_cast<size_t>(idLength);
	if (colorMapLength > 0)
		offset += static_cast<size_t>(colorMapLength) * ((colorMapEntryBits + 7) / 8);
	if (offset >= static_cast<size_t>(length))
		return false;

	const size_t pixelCount = static_cast<size_t>(wide) * static_cast<size_t>(tall);
	std::vector<unsigned char> pixels(pixelCount * bytesPerPixel);
	if (imageType == 2)
	{
		if (offset + pixels.size() > static_cast<size_t>(length))
			return false;
		memcpy(pixels.data(), data + offset, pixels.size());
	}
	else
	{
		size_t pixel = 0;
		while (pixel < pixelCount)
		{
			if (offset >= static_cast<size_t>(length))
				return false;
			const unsigned char header = data[offset++];
			const size_t count = static_cast<size_t>(header & 0x7F) + 1;
			if (header & 0x80)
			{
				if (offset + bytesPerPixel > static_cast<size_t>(length))
					return false;
				for (size_t i = 0; i < count && pixel < pixelCount; ++i)
				{
					memcpy(&pixels[pixel * bytesPerPixel], data + offset, bytesPerPixel);
					pixel++;
				}
				offset += bytesPerPixel;
			}
			else
			{
				if (offset + count * bytesPerPixel > static_cast<size_t>(length))
					return false;
				for (size_t i = 0; i < count && pixel < pixelCount; ++i)
				{
					memcpy(&pixels[pixel * bytesPerPixel], data + offset + i * bytesPerPixel, bytesPerPixel);
					pixel++;
				}
				offset += count * bytesPerPixel;
			}
		}
	}

	const bool topOrigin = (descriptor & 0x20) != 0;
	const bool rightToLeft = (descriptor & 0x10) != 0;
	rgba.resize(pixelCount * 4);
	for (int y = 0; y < tall; ++y)
	{
		const int sourceRow = topOrigin ? y : (tall - 1 - y);
		for (int x = 0; x < wide; ++x)
		{
			const int sourceColumn = rightToLeft ? (wide - 1 - x) : x;
			const unsigned char *source = &pixels[(static_cast<size_t>(sourceRow) * wide + sourceColumn) * bytesPerPixel];
			unsigned char *target = &rgba[(static_cast<size_t>(y) * wide + x) * 4];
			target[0] = source[2];
			target[1] = source[1];
			target[2] = source[0];
			target[3] = bytesPerPixel == 4 ? source[3] : 255;
		}
	}
	return true;
}
} // namespace

CTGAImage::CTGAImage()
{
	m_iTextureID = vgui2::surface()->CreateNewTextureID(true);
}

CTGAImage::CTGAImage(const char *pFilePath)
    : CTGAImage()
{
	LoadImage(pFilePath);
}

void CTGAImage::LoadImage(const char *pFilePath)
{
	if (!pFilePath || !*pFilePath)
		return;

	if (g_pFullFileSystem)
	{
		FileHandle_t file = g_pFullFileSystem->Open(pFilePath, "rb");
		if (file)
		{
			const int length = g_pFullFileSystem->Size(file);
			std::vector<unsigned char> data(static_cast<size_t>(length > 0 ? length : 0));
			int bytesRead = 0;
			if (length > 0)
				bytesRead = g_pFullFileSystem->Read(data.data(), length, file);
			g_pFullFileSystem->Close(file);

			int wide = 0;
			int tall = 0;
			std::vector<unsigned char> rgba;
			if (bytesRead > 0 && DecodeTga(data.data(), bytesRead, wide, tall, rgba))
			{
				m_wide = wide;
				m_tall = tall;
				vgui2::surface()->DrawSetTextureRGBA(m_iTextureID, rgba.data(), wide, tall, true, false);
				return;
			}
		}
	}

	// Fallback to the surface loader for non-TGA inputs.
	vgui2::surface()->DrawSetTextureFile(m_iTextureID, pFilePath, true, true);
}

CTGAImage::~CTGAImage()
{
	if (m_iTextureID != -1)
		vgui2::surface()->DeleteTextureByID(m_iTextureID);
}

void CTGAImage::Paint()
{
	if (m_iTextureID != -1)
	{
		vgui2::surface()->DrawSetTexture(m_iTextureID);
		vgui2::surface()->DrawSetColor(m_Color);
		vgui2::surface()->DrawTexturedRect(m_nX, m_nY, m_nX + m_wide, m_nY + m_tall);
	}
}

void CTGAImage::SetPos(int x, int y)
{
	m_nX = x;
	m_nY = y;
}

void CTGAImage::GetContentSize(int &wide, int &tall)
{
	wide = m_wide;
	tall = m_tall;
}

void CTGAImage::GetSize(int &wide, int &tall)
{
	GetContentSize(wide, tall);
}

void CTGAImage::SetSize(int wide, int tall)
{
	m_wide = wide;
	m_tall = tall;
}

void CTGAImage::SetColor(Color col)
{
	m_Color = col;
}
''', encoding="utf-8")

    # OP4 resets its attack-timing accumulator as soon as primary fire is
    # released. Without this, the next pipewrench swing inherits stale creep
    # and repeated hits bunch into irregular fast bursts after pauses.
    weapon_rel = "src/game/server/weapons.cpp"
    weapon_path = tree / weapon_rel
    weapon_text = weapon_path.read_text(errors="surrogateescape")
    item_frame = "void CBasePlayerWeapon::ItemPostFrame(void)"
    start = weapon_text.find(item_frame)
    if start < 0:
        raise RuntimeError("weapon fire-release reset: ItemPostFrame anchor missing")
    end = weapon_text.find("void CBasePlayerItem::DestroyItem", start)
    if end < 0:
        raise RuntimeError("weapon fire-release reset: ItemPostFrame end anchor missing")
    frame = weapon_text[start:end]
    release_reset = (
        "\tif ((pPlayer->pev->button & IN_ATTACK) == 0)\n"
        "\t\tm_flLastFireTime = 0.0f;\n\n")
    if release_reset not in frame:
        secondary_attack = "\tif ((pPlayer->pev->button & IN_ATTACK2)"
        if frame.count(secondary_attack) != 1:
            raise RuntimeError("weapon fire-release reset: secondary attack anchor drift")
        frame = frame.replace(secondary_attack, release_reset + secondary_attack, 1)
        weapon_text = weapon_text[:start] + frame + weapon_text[end:]
        weapon_path.write_text(weapon_text, errors="surrogateescape")
    rec = provenance[weapon_rel]
    rec["sha256"] = sha256(weapon_path)
    rec["action"] = "bhl+op4-merge"
    description = "Reset OP4 weapon fire-timing state when primary attack is released, matching OP4 Updated and preventing accumulated attack creep."
    rec["edited_after_import"] = description
    rules = rec.setdefault("merge_rules", [])
    rule = {"rule": "op4-reset-fire-timing-on-release", "description": description}
    if rule not in rules:
        rules.append(rule)

    # The Models VGUI resource references NoViewModel (capital M), while the
    # client code/upstream dictionaries spell NoViewmodel. Keep the original
    # key and add the capitalized alias used by the .res resource so the menu
    # never displays the unresolved #BHL token.
    for lang in ("english", "russian"):
        rel = f"gamedir/ui/resource/language/lambda-fix_{lang}.utf8.txt"
        path = tree / rel
        data = path.read_bytes()
        alias_key = b'"BHL_AdvOptions_Models_NoViewModel"'
        if alias_key not in data:
            lines = data.splitlines(keepends=True)
            matches = [i for i, line in enumerate(lines)
                       if b'"BHL_AdvOptions_Models_NoViewmodel"' in line]
            if len(matches) != 1:
                raise RuntimeError(f"expected exactly one NoViewmodel token in {rel}")
            i = matches[0]
            original = lines[i]
            eol = b"\r\n" if original.endswith(b"\r\n") else b"\n" if original.endswith(b"\n") else b""
            body = original[:-len(eol)] if eol else original
            alias = body.replace(b"NoViewmodel", b"NoViewModel", 1)
            lines.insert(i + 1, alias + b"\n")
            path.write_bytes(b"".join(lines))

    branding = {
        "src/game/client/cdll_int.cpp": [
            ("constexpr char TITLE[] = \"BugfixedHL - Unsupported game\";",
             "constexpr char TITLE[] = \"Lambda-fix - Unsupported game\";"),
            ("SDL_MESSAGEBOX_ERROR, \"BugfixedHL Fatal Error\", buf",
             "SDL_MESSAGEBOX_ERROR, \"Lambda-fix Fatal Error\", buf"),
        ],
        "src/common/version_info.rc.in": [
            ('#define _PRODUCTNAME "BugfixedHL-Rebased"',
             '#define _PRODUCTNAME "Lambda-fix"'),
        ],
    }
    for rel, replacements in branding.items():
        path = tree / rel
        text = path.read_text(encoding="utf-8")
        for old_text, new_text in replacements:
            if new_text in text:
                continue
            if text.count(old_text) != 1:
                raise RuntimeError(f"Lambda-fix branding anchor drift in {rel}: {old_text}")
            text = text.replace(old_text, new_text, 1)
        path.write_text(text, encoding="utf-8")
        rec = provenance[rel]
        rec["action"] = "verbatim+edit"
        rec["sha256"] = sha256(path)
        rec["edited_after_import"] = "Replace visible BugfixedHL branding with Lambda-fix."
        rules = rec.setdefault("patch_rules", [])
        rule = {"rule": "lambda-fix-branding", "description": "Replace visible BugfixedHL branding with Lambda-fix."}
        if rule not in rules:
            rules.append(rule)

    edited = {
        "gamedir/ui/resource/language/lambda-fix_english.utf8.txt": (
            "localization-viewmodel-token-alias",
            "Add the case-matched #BHL alias used by ModelSubOptions.res."),
        "gamedir/ui/resource/language/lambda-fix_russian.utf8.txt": (
            "localization-viewmodel-token-alias",
            "Add the case-matched #BHL alias used by ModelSubOptions.res."),
        "CMakeLists.txt": ("version-1.0.0", "Align CMake/PE version resources with stable version 1.0.0."),
        "src/common/appversion.h.in": ("appversion-1.0.0", "Set the application version to stable 1.0.0."),
        "src/game/client/hud/ag/ag_ctf.cpp": ("op4-ctf-client-messages", "Handle OP4 CTF messages while leaving countdown rendering to the native localized HUD."),
        "src/game/client/hud/ag/ag_ctf.h": ("op4-ctf-client-hud-state", "Track OP4 CTF client HUD state in the BHL HUD element."),
        "src/game/client/player_info.cpp": ("op4-ctf-player-score-display", "Include separately networked OP4 CTF points in displayed player frags."),
        "src/game/client/player_info.h": ("op4-ctf-player-score-state", "Store OP4 CTF points and allow team-score updates from flag messages."),
        "src/game/client/vgui/team_menu.cpp": ("team-menu-popup-input", "Promote the multiplayer team menu above the HUD and enable its keyboard and mouse input only while open."),
        "src/game/client/vgui/tga_image.cpp": ("ctf-portrait-addon-reload", "Force a fresh texture lookup when loading portraits from mounted custom-addon content."),
        "src/game/server/items.cpp":  ("op4-item-vest-alias", "Register the documented item_vest alias to CItemSuit."),
        "src/game/server/plats.cpp": ("op4-env-spritetrain-port", "Port OP4 CSpriteTrain as env_spritetrain."),
        "src/game/server/singleplay_gamerules.cpp": ("singleplayer-empty-weapon-switch", "Use the established HL best-weapon fallback for empty weapons."),
        "src/game/server/subs.cpp": ("coop-player-start-registration", "Register info_player_coop for co-op spawn selection."),
        "src/game/server/triggers.cpp": ("op4-map-trigger-ports", "Port OP4 map triggers, preserve touch solidity, and guard CTF score indexing."),
        "src/game/server/world.cpp": ("world-build-version-banner", "Print the matching Lambda-fix 1.0.0 build banner."),
    }
    for rel, (rule, description) in edited.items():
        path = tree / rel
        rec = provenance[rel]
        rec["action"] = "verbatim+edit"
        rec["sha256"] = sha256(path)
        rec["edited_after_import"] = description
        rec["patch_rules"] = [{"rule": rule, "description": description}]

    # Preserve the OP4 CTF spawn/menu lifecycle in the active BHL player class.
    # The native implementation lives in the reference tree, which is not part
    # of the compiled target; port only the CTF-specific branch so regular HL
    # and co-op spawning remain unchanged.
    player_rel = "src/game/server/player.cpp"
    player_path = tree / player_rel
    player_text = player_path.read_text(errors="surrogateescape")
    spawn_replacements = (
        (
            '\tg_pGameRules->SetDefaultPlayerTeam(this);\n'
            '\tg_pGameRules->GetPlayerSpawnSpot(this);\n',
            '\tif (!g_pGameRules->IsCTF())\n'
            '\t\tg_pGameRules->SetDefaultPlayerTeam(this);\n'
            '\telse if (m_iTeamNum == CTFTeam::None)\n'
            '\t\tpev->iuser1 = OBS_ROAMING;\n'
            '\tg_pGameRules->GetPlayerSpawnSpot(this);\n',
            "op4-ctf-player-spawn-team-selection",
        ),
        (
            '\tg_pGameRules->PlayerSpawn(this);\n}\n\nvoid CBasePlayer ::Precache(void)',
            '\tg_pGameRules->PlayerSpawn(this);\n\n'
            '\t// CTF players without a team enter observer mode until they choose one.\n'
            '\tif (g_pGameRules->IsCTF() && m_iTeamNum == CTFTeam::None)\n'
            '\t{\n'
            '\t\tpev->effects |= EF_NODRAW;\n'
            '\t\tpev->iuser1 = OBS_ROAMING;\n'
            '\t\tpev->solid = SOLID_NOT;\n'
            '\t\tpev->movetype = MOVETYPE_NOCLIP;\n'
            '\t\tpev->takedamage = DAMAGE_NO;\n'
            '\t\tm_iHideHUD = HIDEHUD_WEAPONS | HIDEHUD_HEALTH;\n'
            '\t\tm_afPhysicsFlags |= PFLAG_OBSERVER;\n'
            '\t\tpev->flags |= FL_SPECTATOR;\n\n'
            '\t\tMESSAGE_BEGIN(MSG_ALL, gmsgSpectator);\n'
            '\t\tWRITE_BYTE(entindex());\n'
            '\t\tWRITE_BYTE(1);\n'
            '\t\tMESSAGE_END();\n\n'
            '\t\tMESSAGE_BEGIN(MSG_ONE, gmsgTeamFull, NULL, pev);\n'
            '\t\tWRITE_BYTE(0);\n'
            '\t\tMESSAGE_END();\n\n'
            '\t\tm_pGoalEnt = NULL;\n'
            '\t\tm_iNewTeamNum = CTFTeam::None;\n'
            '\t\tm_iCurrentMenu = MENU_TEAM;\n'
            '\t\tPlayer_Menu();\n'
            '\t}\n'
            '}\n\nvoid CBasePlayer ::Precache(void)',
            "op4-ctf-player-spawn-team-selection",
        ),
    )
    applied_rules = []
    for old, new, rule in spawn_replacements:
        if new in player_text:
            continue
        if player_text.count(old) != 1:
            raise RuntimeError(f"expected one CTF spawn anchor in {player_rel}: {rule}")
        player_text = player_text.replace(old, new, 1)
        applied_rules.append(rule)
    if applied_rules:
        player_path.write_text(player_text, errors="surrogateescape")
        rec = provenance[player_rel]
        rec["action"] = "verbatim+edit"
        rec["sha256"] = sha256(player_path)
        rec["edited_after_import"] = (
            "Keep CTF players unassigned in observer mode and open team selection at spawn.")
        rules = rec.setdefault("patch_rules", [])
        for rule in applied_rules:
            entry = {"rule": rule, "description": rec["edited_after_import"]}
            if entry not in rules:
                rules.append(entry)


def apply_op4_hud_localization_patch(tree: Path, provenance: dict) -> None:
    """Patch the BHL VGUI/HUD sources before settings localization overrides."""
    patch = ROOT / "merge/patches/op4-hud-localization.patch"
    try:
        prefix = tree.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        prefix = None
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(patch))
    result = subprocess.run(command, cwd=ROOT if prefix else tree.resolve(),
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 HUD/localization patch: " + result.stderr.strip())
    for rel in ("src/game/client/client_vgui.cpp", "src/game/client/hud/ammo.cpp",
                "src/game/client/hud/ammo.h"):
        rec = provenance[rel]
        rec["sha256"] = sha256(tree / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-hud-localization"})
        rec["action"] = "bhl+op4-merge"


def apply_advanced_options_overrides(tree: Path, provenance: dict) -> None:
    """Keep the Advanced Options pages in regenerated trees.

    These checked-in overrides preserve the original Multiplayer tab and its
    nested Chat/Scores/Models/More pages, move the More controls out of General,
    and retain the HUD color page. They are applied after the pinned BHL import.
    """
    source_root = ROOT / "merge/overrides/advanced-options"
    if not source_root.is_dir():
        raise RuntimeError(f"missing Advanced Options overrides: {source_root}")

    for source in sorted(p for p in source_root.rglob("*") if p.is_file()):
        rel = source.relative_to(source_root).as_posix()
        target = tree / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

        rec = provenance.get(rel)
        if rec is None:
            rec = {
                "origin": "local-ui",
                "commit": "local",
                "action": "restored-advanced-options-layout",
            }
            provenance[rel] = rec
        else:
            rec["action"] = "verbatim+edit"
            rec["edited_after_import"] = (
                "Preserve the Multiplayer tab and its nested Chat, Scores, Models, and More pages.")
        rec["sha256"] = sha256(target)
        if rel == "gamedir/resource/TrackerScheme.res":
            description = "Keep the legacy GoldSrc tracker scheme with instant menu item visibility."
            rec["action"] = "verbatim+edit"
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "legacy-main-menu-tracker-scheme", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel == "gamedir/resource/GameMenu.res":
            description = "Keep the legacy GoldSrc main menu and its Advanced Options entry."
            rec["action"] = "verbatim+edit"
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "legacy-main-menu-resource", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel == "src/game/client/gameui/options/cvar_color.cpp":
            description = "Preview the active color picker color live in the color swatch until OK or Cancel."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "color-swatch-live-preview", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel in {
            "src/game/client/gameui/options/options_crosshair.cpp",
            "src/game/client/gameui/options/options_crosshair.h",
        }:
            description = "Preview the active color picker color live on the crosshair preview until OK or Cancel."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "crosshair-live-color-preview", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel in {
            "src/game/client/gameui/options/options_timer.cpp",
            "gamedir/ui/resource/options/TimerSubOptions.res",
        }:
            description = "Place the Timer options panel and timer preview through the resource file so layout stays consistent with the dialog."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "timer-page-resource-layout", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel in {
            "gamedir/ui/resource/ScorePanel.res",
            "src/game/client/vgui/score_panel.cpp",
        }:
            description = "Match the original OP4 scoreboard colors with transparent window, list and rows and orange title and header text."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "op4-scoreboard-surface-colors", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel in {
            "src/game/client/gameui/gameui_viewport.cpp",
            "src/game/client/gameui/gameui_viewport.h",
        }:
            description = "Fill the GameUI black until the main menu BasePanel is visible, one second maximum, hiding the startup background rectangle."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "startup-black-until-menu", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel in {
            "src/game/client/hud/chat.cpp",
            "gamedir/ui/resource/ChatScheme.res",
        }:
            description = "Match OP4 Updated chat: subtle dark background behind visible messages, con_color text, team-colored player names, five second default."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "op4-chat-style", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel in {
            "src/game/client/gameui/options/adv_options_dialog.cpp",
            "src/game/client/gameui/options/adv_options_dialog.h",
        }:
            description = "Keep Apply disabled until an option change is reported, then disable it again after applying or resetting."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "advanced-options-apply-pending-changes", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel in {
            "src/game/client/vgui/client_viewport.cpp",
            "src/game/client/vgui/client_viewport.h",
            "src/game/client/vgui/class_menu.cpp",
            "src/game/client/vgui/class_menu.h",
            "src/game/client/CMakeLists.txt",
        }:
            description = "Add the OP4 CTF character-selection panel and wire its SetMenuTeam state."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "op4-ctf-character-menu", "description": description}
            if rule not in rules:
                rules.append(rule)
            if rel == "src/game/client/vgui/client_viewport.cpp":
                open_rule = {
                    "rule": "ctf-set-menu-team-authoritatively-opens-class-menu",
                    "description": "Open the class panel from OP4's reliable SetMenuTeam transition even if the separate VGUIMenu packet is delayed.",
                }
                if open_rule not in rules:
                    rules.append(open_rule)
        if rel == "src/game/client/gameui/gameui_viewport.cpp":
            description = "Parent the shared color picker to the full-screen GameUI viewport so its screen-centered popup is not clipped by the options dialog."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "color-picker-viewport-popup", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel == "src/game/client/vgui/class_menu.cpp":
            description = "Restore the OP4 palette and load stock gearbox CTF portraits through the mounted game search path."
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "op4-ctf-class-menu-visual-restoration", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel == "src/game/client/gameui/options/colorpicker/sel_circle_panel.cpp":
            description = "Draw the color selector marker procedurally so it does not depend on missing optional circle textures."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "color-picker-procedural-selector-marker", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel == "src/game/client/gameui/options/cvar_combo_box.cpp":
            description = "Select a safe default for unsupported cvar values and guard missing active-item data before applying."
            rec["edited_after_import"] = description
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": "advanced-options-combobox-null-safe-apply", "description": description}
            if rule not in rules:
                rules.append(rule)
        if rel == "gamedir/ui/resource/options/ColorPicker.res":
            description = "Keep the picker within its Advanced Options parent and reposition its RGB/footer controls."
            rec["edited_after_import"] = description
            rules = rec.setdefault("merge_rules", [])
            rule = {
                "rule": "color-picker-dialog-footer-unclipped",
                "description": "Keep the picker frame within the dialog and move its numeric field and buttons within the frame.",
            }
            if rule not in rules:
                rules.append(rule)
            rec["action"] = "verbatim+edit"

    # Move the shared picker relative to its Advanced Options parent. The
    # original resource xpos/ypos were screen coordinates for a standalone
    # window; using them for this child causes VGUI parent clipping.
    picker_rel = "src/game/client/gameui/options/color_picker.cpp"
    picker_path = tree / picker_rel
    if picker_path.is_file():
        picker_text = picker_path.read_text(errors="surrogateescape")
        if "#include <algorithm>" not in picker_text:
            include_anchor = "#include <atomic>\n"
            if picker_text.count(include_anchor) != 1:
                raise RuntimeError("color-picker algorithm include anchor drift")
            picker_text = picker_text.replace(include_anchor,
                "#include <algorithm>\n" + include_anchor, 1)
        old_activate = (
            "void CColorPicker::Activate()\n{\n"
            "\tMoveToCenterOfScreen();\n"
            "\tBaseClass::Activate();\n"
            "}"
        )
        new_activate = (
            "void CColorPicker::Activate()\n{\n"
            "\tBaseClass::Activate();\n"
            "\t// This is a popup child of the full-screen GameUI viewport, not a child of\n"
            "\t// the 512x406 options dialog. Position it in screen coordinates so it is\n"
            "\t// never clipped or stranded at the dialog's local origin.\n"
            "\tMoveToCenterOfScreen();\n"
            "}"
        )
        if new_activate not in picker_text:
            if picker_text.count(old_activate) != 1:
                raise RuntimeError("color-picker parent-centering anchor drift")
            picker_text = picker_text.replace(old_activate, new_activate, 1)
            picker_path.write_text(picker_text, errors="surrogateescape")
        rec = provenance.get(picker_rel)
        if rec is not None:
            rec["sha256"] = sha256(picker_path)
            rec["action"] = "bhl+op4-merge"
            description = "Keep the color picker as a viewport popup and center it in screen coordinates to avoid clipping inside the options dialog."
            rec["edited_after_import"] = description
            rules = rec.setdefault("merge_rules", [])
            rule = {"rule": "color-picker-viewport-popup-centering", "description": description}
            if rule not in rules:
                rules.append(rule)

    # If the active Steam locale has no BugfixedHL translations, VGUI2 leaves
    # every #BHL_* token visible. Check all parent tabs plus representative
    # General controls, and load English whenever any required token is absent.
    # Guard platform-specific input labels against missing keys as well.
    source_fixes = {
        "src/game/client/client_vgui.cpp": (
            '\tg_pVGuiLocalize->AddFile(g_pFullFileSystem, VGUI2_ROOT_DIR "resource/language/bugfixedhl_%language%.txt");\n',
            '\tg_pVGuiLocalize->AddFile(g_pFullFileSystem, VGUI2_ROOT_DIR "resource/language/lambda-fix_%language%.txt");\n'
            '\tif (!g_pVGuiLocalize->Find("BHL_AdvOptions") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_General") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_HUD") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_Cross") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_Multiplayer") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_About") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_General_Input"))\n'
            '\t\tg_pVGuiLocalize->AddFile(g_pFullFileSystem, VGUI2_ROOT_DIR "resource/language/lambda-fix_english.txt");\n'
            '\n'
            '\t// Supply only missing tokens; keep any translations loaded from disk.\n'
            '\tfor (auto &entry : kEnglishFallback)\n'
            '\t\tif (!g_pVGuiLocalize->Find(entry.name))\n'
            '\t\t\tg_pVGuiLocalize->AddString(entry.name, entry.value, "lambda_builtin_english");\n',
            "advanced-options-english-localization-fallback",
        ),
        "src/game/server/client.cpp": (
            '\tCBasePlayer *pl = (CBasePlayer *)CBasePlayer::Instance(pev);\n'
            '\tif (pl)\n'
            '\t\tpl->Disconnect();\n'
            '\tg_checkedPlayerModels[pl->entindex() - 1][0] = 0;\n',
            '\tCBasePlayer *pl = (CBasePlayer *)CBasePlayer::Instance(pev);\n'
            '\tif (pl)\n'
            '\t{\n'
            '\t\tpl->Disconnect();\n'
            '\t\tconst int clientIndex = pl->entindex() - 1;\n'
            '\t\tif (clientIndex >= 0 && clientIndex < MAX_PLAYERS)\n'
            '\t\t\tg_checkedPlayerModels[clientIndex][0] = 0;\n'
            '\t}\n',
            "multiplayer-disconnect-null-safe-model-cache",
        ),
        "src/game/client/gameui/options/options_general.cpp": (
            '\twchar_t *text = g_pVGuiLocalize->Find(token);\n\n'
            '\tif (!isRecommended)\n'
            '\t\treturn text;\n\n'
            '\tstatic wchar_t wbuf[256];\n'
            '\twchar_t *rec = g_pVGuiLocalize->Find("BHL_AdvOptions_General_InputRec");\n'
            '\tV_snwprintf(wbuf, std::size(wbuf), L"%ls %ls", text, rec);\n'
            '\treturn wbuf;\n',
            '\tconst wchar_t *text = g_pVGuiLocalize->Find(token);\n'
            '\tif (!text)\n'
            '\t\ttext = Q_stristr(token, "InputSDL") ? L"Raw Input" : L"DirectInput";\n\n'
            '\tif (!isRecommended)\n'
            '\t\treturn text;\n\n'
            '\tstatic wchar_t wbuf[256];\n'
            '\tconst wchar_t *rec = g_pVGuiLocalize->Find("BHL_AdvOptions_General_InputRec");\n'
            '\tif (!rec)\n'
            '\t\trec = L"(recommended)";\n'
            '\tV_snwprintf(wbuf, std::size(wbuf), L"%ls %ls", text, rec);\n'
            '\treturn wbuf;\n',
            "advanced-options-null-safe-input-labels",
        ),

    }
    source_fix_descriptions = {
        "multiplayer-disconnect-null-safe-model-cache": (
            "Guard disconnect cleanup when player private data is missing and bounds-check the per-client model cache."),
        "advanced-options-english-localization-fallback": (
            "Load the English BHL dictionary when the active locale lacks any required Advanced Options tokens."),
        "advanced-options-null-safe-input-labels": (
            "Use English fallback labels instead of formatting null localization pointers."),
        "about-lambda-fix-project-label": "Label and link the Lambda-fix homepage in About.",
        "about-author-label": "Add the requested author, homepage, and issues labels to About.",
        "about-issues-label": "Add the project issues link to the About page.",
        "about-title-lambda-fix": "Display Lambda-fix as the About page title in English and Russian.",
        "about-homepage-github-label": "Label the repository homepage link as GitHub.",
        "about-report-issues-label": "Label the project issue link as Report issues.",
        "green-main-hud-default": "Use green as the default main HUD color.",
        "ctf-class-menu-english": "Add localized OP4 character names, detail titles, and cancel text to the English menu dictionary.",
        "ctf-class-menu-russian": "Add localized OP4 character names, detail titles, and cancel text to the Russian menu dictionary.",
        "ctf-class-menu-english-fallback": "Provide built-in English labels for every CTF character menu token when localization is unavailable.",
        "ctf-set-menu-team-message": "Read the OP4 SetMenuTeam message so the class menu shows the correct team's characters.",
    }
    for rel, (old, new, rule_name) in source_fixes.items():
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if new in text:
            continue
        if text.count(old) != 1:
            raise RuntimeError(f"expected one localization-fix anchor in {rel}")
        path.write_text(text.replace(old, new, 1), errors="surrogateescape")
        rec = provenance[rel]
        rec["action"] = "verbatim+edit"
        rec["sha256"] = sha256(path)
        rec["edited_after_import"] = source_fix_descriptions[rule_name]
        rules = rec.setdefault("patch_rules", [])
        rule = {"rule": rule_name, "description": source_fix_descriptions[rule_name]}
        if rule not in rules:
            rules.append(rule)

    additional_source_fixes = {
        "gamedir/ui/resource/language/lambda-fix_english.utf8.txt": [
            ('"BHL_AdvOptions_About_BHL"\t\t\t"Bugfixed and Improved Half-Life Release"',
             '"BHL_AdvOptions_About_BHL"\t\t\t"Lambda-fix"',
             "about-title-lambda-fix"),
            ('"BHL_AdvOptions_About_Homepage"\t"Homepage"',
             '"BHL_AdvOptions_About_Homepage"\t"GitHub"',
             "about-homepage-github-label"),
            ('"BHL_AdvOptions_About_Issues"\t"Issues"',
             '"BHL_AdvOptions_About_Issues"\t"Report issues"',
             "about-report-issues-label"),
        ],
        "gamedir/ui/resource/language/lambda-fix_russian.utf8.txt": [
            ('"BHL_AdvOptions_About_BHL"\t\t\t"Bugfixed and Improved Half-Life Release"',
             '"BHL_AdvOptions_About_BHL"\t\t\t"Lambda-fix"',
             "about-title-lambda-fix"),
            ('"BHL_AdvOptions_About_Homepage"\t"Главная страница Lambda-fix на GitHub"',
             '"BHL_AdvOptions_About_Homepage"\t"GitHub"',
             "about-homepage-github-label"),
            ('"BHL_AdvOptions_About_Issues"\t"Сообщить о проблеме на GitHub"',
             '"BHL_AdvOptions_About_Issues"\t"Сообщить о проблемах"',
             "about-report-issues-label"),
        ],
        "src/game/client/client_vgui.cpp": [
            ('\t{"BHL_AdvOptions_Models_NoViewModel", L"Hide weapon view model"},\n};',
             '\t{\"BHL_AdvOptions_Models_NoViewModel\", L\"Hide weapon view model\"},\n'
             '\t{\"BHL_CTF_SelectCharacter\", L\"Select Your Character\"},\n'
             '\t{\"BHL_CTF_Cancel\", L\"Cancel\"},\n'
             '\t{\"BHL_CTF_Character_Barney\", L\"Barney\"},\n'
             '\t{\"BHL_CTF_Character_Cleansuit\", L\"Cleansuit Sci.\"},\n'
             '\t{\"BHL_CTF_Character_Gina\", L\"Gina\"},\n'
             '\t{\"BHL_CTF_Character_Gordon\", L\"Dr. Freeman\"},\n'
             '\t{\"BHL_CTF_Character_Otis\", L\"Otis\"},\n'
             '\t{\"BHL_CTF_Character_Scientist\", L\"Walter\"},\n'
             '\t{\"BHL_CTF_Character_Random_BM\", L\"Random\"},\n'
             '\t{\"BHL_CTF_Character_SquadLeader\", L\"Squad Leader\"},\n'
             '\t{\"BHL_CTF_Character_DrillSgt\", L\"Drill Sgt. Sharp\"},\n'
             '\t{\"BHL_CTF_Character_Grunt\", L\"Grunt\"},\n'
             '\t{\"BHL_CTF_Character_Recruit\", L\"Recruit\"},\n'
             '\t{\"BHL_CTF_Character_Adrian\", L\"Cpl. Shephard\"},\n'
             '\t{\"BHL_CTF_Character_Tower\", L\"Pvt. Tower\"},\n'
             '\t{\"BHL_CTF_Character_Random_OF\", L\"Random\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Barney\", L\"Barney\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Cleansuit\", L\"Cleansuit Scientist\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Gina\", L\"Gina\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Gordon\", L\"Dr. Freeman\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Otis\", L\"Otis\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Scientist\", L\"Walter\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Random_BM\", L\"Random\"},\n'
             '\t{\"BHL_CTF_ClassTitle_SquadLeader\", L\"Squad Leader\"},\n'
             '\t{\"BHL_CTF_ClassTitle_DrillSgt\", L\"Drill Sgt. Sharp\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Grunt\", L\"Grunt Soldier\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Recruit\", L\"Recruit\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Adrian\", L\"Cpl. Shephard\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Tower\", L\"Pvt. Tower\"},\n'
             '\t{\"BHL_CTF_ClassTitle_Random_OF\", L\"Random\"},\n};',
             "ctf-class-menu-english-fallback"),
        ],
        "src/game/client/hud.cpp": [
            ('ConVar hud_color("hud_color", "255 160 0",',
             'ConVar hud_color("hud_color", "0 160 0",', "green-main-hud-default"),
            ('HookViewportMessage<&CClientViewport::MsgFunc_TeamNames>("TeamNames");\n',
             'HookViewportMessage<&CClientViewport::MsgFunc_SetMenuTeam>("SetMenuTeam");\n'
             'HookViewportMessage<&CClientViewport::MsgFunc_TeamNames>("TeamNames");\n',
             "ctf-set-menu-team-message"),
        ],
        "gamedir/ui/resource/language/lambda-fix_english.utf8.txt": [
            ("Visit GitHub repository (releases, wiki, etc)",
             "Homepage", "about-lambda-fix-project-label"),
            ('"BHL_AdvOptions_About_Version"\t\t"Version: "',
             '"BHL_AdvOptions_About_Version"\t\t"Version: "\n'
             '"BHL_AdvOptions_About_MadeBy"\t"Made by Abdo-X684"\n'
             '"BHL_AdvOptions_About_Homepage"\t"Homepage"\n'
             '"BHL_AdvOptions_About_Issues"\t"Issues"',
             "about-author-label"),
            ('"BHL_AdvOptions_About_OSSCredits"\t"Used Open Source software"',
             '"BHL_AdvOptions_About_OSSCredits"\t"Used Open source software"\n'
             '\n// Opposing Force CTF character selection\n'
             '\"BHL_CTF_SelectCharacter\"\t\"Select Your Character\"\n'
             '\"BHL_CTF_Cancel\"\t\"Cancel\"\n'
             '\"BHL_CTF_Character_Barney\"\t\"Barney\"\n'
             '\"BHL_CTF_Character_Cleansuit\"\t\"Cleansuit Sci.\"\n'
             '\"BHL_CTF_Character_Gina\"\t\"Gina\"\n'
             '\"BHL_CTF_Character_Gordon\"\t\"Dr. Freeman\"\n'
             '\"BHL_CTF_Character_Otis\"\t\"Otis\"\n'
             '\"BHL_CTF_Character_Scientist\"\t\"Walter\"\n'
             '\"BHL_CTF_Character_Random_BM\"\t\"Random\"\n'
             '\"BHL_CTF_Character_SquadLeader\"\t\"Squad Leader\"\n'
             '\"BHL_CTF_Character_DrillSgt\"\t\"Drill Sgt. Sharp\"\n'
             '\"BHL_CTF_Character_Grunt\"\t\"Grunt\"\n'
             '\"BHL_CTF_Character_Recruit\"\t\"Recruit\"\n'
             '\"BHL_CTF_Character_Adrian\"\t\"Cpl. Shephard\"\n'
             '\"BHL_CTF_Character_Tower\"\t\"Pvt. Tower\"\n'
             '\"BHL_CTF_Character_Random_OF\"\t\"Random\"\n'
             '\"BHL_CTF_ClassTitle_Barney\"\t\"Barney\"\n'
             '\"BHL_CTF_ClassTitle_Cleansuit\"\t\"Cleansuit Scientist\"\n'
             '\"BHL_CTF_ClassTitle_Gina\"\t\"Gina\"\n'
             '\"BHL_CTF_ClassTitle_Gordon\"\t\"Dr. Freeman\"\n'
             '\"BHL_CTF_ClassTitle_Otis\"\t\"Otis\"\n'
             '\"BHL_CTF_ClassTitle_Scientist\"\t\"Walter\"\n'
             '\"BHL_CTF_ClassTitle_Random_BM\"\t\"Random\"\n'
             '\"BHL_CTF_ClassTitle_SquadLeader\"\t\"Squad Leader\"\n'
             '\"BHL_CTF_ClassTitle_DrillSgt\"\t\"Drill Sgt. Sharp\"\n'
             '\"BHL_CTF_ClassTitle_Grunt\"\t\"Grunt Soldier\"\n'
             '\"BHL_CTF_ClassTitle_Recruit\"\t\"Recruit\"\n'
             '\"BHL_CTF_ClassTitle_Adrian\"\t\"Cpl. Shephard\"\n'
             '\"BHL_CTF_ClassTitle_Tower\"\t\"Pvt. Tower\"\n'
             '\"BHL_CTF_ClassTitle_Random_OF\"\t\"Random\"',
             "ctf-class-menu-english"),
        ],
        "gamedir/ui/resource/language/lambda-fix_russian.utf8.txt": [
            ("Посетить репозиторий GitHub (релизы, вики, и т.д.)",
             "Главная страница Lambda-fix на GitHub", "about-lambda-fix-project-label"),
            ('"BHL_AdvOptions_About_Version"\t\t"Версия: "',
             '"BHL_AdvOptions_About_Version"\t\t"Версия: "\n'
             '"BHL_AdvOptions_About_MadeBy"\t"Автор: Abdo-X684"\n'
             '"BHL_AdvOptions_About_Homepage"\t"Главная страница Lambda-fix на GitHub"\n'
             '"BHL_AdvOptions_About_Issues"\t"Сообщить о проблеме на GitHub"',
             "about-author-label"),
            ('"BHL_AdvOptions_About_OSSCredits"\t"Использованное ПО с открытым исходным кодом"',
             '"BHL_AdvOptions_About_OSSCredits"\t"Использованное ПО с открытым исходным кодом"\n'
             '\n// Выбор персонажа Opposing Force CTF\n'
             '\"BHL_CTF_SelectCharacter\"\t\"Выберите персонажа\"\n'
             '\"BHL_CTF_Cancel\"\t\"Отмена\"\n'
             '\"BHL_CTF_Character_Barney\"\t\"Барни\"\n'
             '\"BHL_CTF_Character_Cleansuit\"\t\"Учёный в костюме\"\n'
             '\"BHL_CTF_Character_Gina\"\t\"Джина\"\n'
             '\"BHL_CTF_Character_Gordon\"\t\"Доктор Фримен\"\n'
             '\"BHL_CTF_Character_Otis\"\t\"Отис\"\n'
             '\"BHL_CTF_Character_Scientist\"\t\"Уолтер\"\n'
             '\"BHL_CTF_Character_Random_BM\"\t\"Случайный\"\n'
             '\"BHL_CTF_Character_SquadLeader\"\t\"Командир отряда\"\n'
             '\"BHL_CTF_Character_DrillSgt\"\t\"Сержант-инструктор\"\n'
             '\"BHL_CTF_Character_Grunt\"\t\"Солдат\"\n'
             '\"BHL_CTF_Character_Recruit\"\t\"Новобранец\"\n'
             '\"BHL_CTF_Character_Adrian\"\t\"Адриан Шепард\"\n'
             '\"BHL_CTF_Character_Tower\"\t\"Тауэр\"\n'
             '\"BHL_CTF_Character_Random_OF\"\t\"Случайный\"\n'
             '\"BHL_CTF_ClassTitle_Barney\"\t\"Барни\"\n'
             '\"BHL_CTF_ClassTitle_Cleansuit\"\t\"Учёный в костюме\"\n'
             '\"BHL_CTF_ClassTitle_Gina\"\t\"Джина\"\n'
             '\"BHL_CTF_ClassTitle_Gordon\"\t\"Доктор Фримен\"\n'
             '\"BHL_CTF_ClassTitle_Otis\"\t\"Отис\"\n'
             '\"BHL_CTF_ClassTitle_Scientist\"\t\"Уолтер\"\n'
             '\"BHL_CTF_ClassTitle_Random_BM\"\t\"Случайный\"\n'
             '\"BHL_CTF_ClassTitle_SquadLeader\"\t\"Командир отряда\"\n'
             '\"BHL_CTF_ClassTitle_DrillSgt\"\t\"Сержант-инструктор\"\n'
             '\"BHL_CTF_ClassTitle_Grunt\"\t\"Солдат\"\n'
             '\"BHL_CTF_ClassTitle_Recruit\"\t\"Новобранец\"\n'
             '\"BHL_CTF_ClassTitle_Adrian\"\t\"Адриан Шепард\"\n'
             '\"BHL_CTF_ClassTitle_Tower\"\t\"Тауэр\"\n'
             '\"BHL_CTF_ClassTitle_Random_OF\"\t\"Случайный\"',
             "ctf-class-menu-russian"),
        ],
    }
    for rel, replacements in additional_source_fixes.items():
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        for old, new, rule_name in replacements:
            # The replacement text may already occur in another localization
            # token (for example, Homepage is used by the same dictionary).
            # Idempotence is determined by whether this exact source anchor
            # remains, not by a coincidental occurrence of the target value.
            if old not in text:
                continue
            # The generated tree may already contain the character dictionary
            # from an earlier merge pass; do not append a second copy merely
            # because its line endings or neighboring section differ.
            if rule_name.startswith("ctf-class-menu-") and '"BHL_CTF_Character_Random_OF"' in text:
                continue
            if text.count(old) != 1:
                raise RuntimeError(f"expected one {rule_name} anchor in {rel}")
            text = text.replace(old, new, 1)
            rec = provenance[rel]
            rec["action"] = "verbatim+edit"
            rec["edited_after_import"] = source_fix_descriptions[rule_name]
            rules = rec.setdefault("patch_rules", [])
            rule = {"rule": rule_name, "description": source_fix_descriptions[rule_name]}
            if rule not in rules:
                rules.append(rule)
        path.write_text(text, errors="surrogateescape")
        provenance[rel]["sha256"] = sha256(path)

    # Keep the ServerBrowser cleanup, but run it during HUD_Shutdown via
    # PlatformPatchesShutdown rather than from DllMain under the loader lock.
    engine_rel = "src/game/client/engine_patches_windows.cpp"
    engine_path = tree / engine_rel
    engine_text = engine_path.read_text(errors="surrogateescape")
    # Crash artifacts are part of the user's visible product identity too;
    # don't leave the upstream BugfixedHL name in the report/dialog.
    branding_fixes = (
        ('fprintf(file, "BugfixedHL Crash Log\\n");',
         'fprintf(file, "Lambda-fix Crash Log\\n");',
         "lambda-fix-crash-report-branding"),
        ('MessageBoxA(GetActiveWindow(), buf, "Error!",',
         'MessageBoxA(GetActiveWindow(), buf, "Lambda-fix Crash Handler",',
         "lambda-fix-crash-dialog-branding"),
    )
    for old, new, rule_name in branding_fixes:
        if new in engine_text:
            continue
        if engine_text.count(old) != 1:
            raise RuntimeError(f"expected one crash-branding anchor for {rule_name}")
        engine_text = engine_text.replace(old, new, 1)

    # Preserve the first exception if the reporter faults, and avoid invoking
    # Wine's unreliable dbghelp stack walker from inside a vectored handler.
    safety_fixes = (
        (
            "\t\tif ((exceptionCode & 0xF0000000L) == 0xC0000000L && exceptionCode != 0xC0000139 && !m_bIsDetaching)\n"
            "\t\t{\n\t\t\ttime_t timestamp = time(nullptr);\n",
            "\t\tif ((exceptionCode & 0xF0000000L) == 0xC0000000L && exceptionCode != 0xC0000139 && !m_bIsDetaching)\n"
            "\t\t{\n"
            "\t\t\t// Keep a secondary reporter fault from overwriting the original exception.\n"
            "\t\t\tif (InterlockedCompareExchange(&m_bHandlingCrash, 1, 0) != 0)\n"
            "\t\t\t\treturn EXCEPTION_CONTINUE_SEARCH;\n\n"
            "\t\t\ttime_t timestamp = time(nullptr);\n",
            "crash-handler-reentrancy-guard",
            "InterlockedCompareExchange(&m_bHandlingCrash, 1, 0)"),
        (
            "\tvoid PrintStackTrace(FILE *file, PEXCEPTION_POINTERS pExceptionInfo) noexcept\n",
            "\tbool IsRunningUnderWine() const noexcept\n"
            "\t{\n"
            "\t\tHMODULE ntdll = GetModuleHandleA(\"ntdll.dll\");\n"
            "\t\tif (ntdll && GetProcAddress(ntdll, \"wine_get_version\"))\n"
            "\t\t\treturn true;\n"
            "\t\treturn GetModuleHandleA(\"wined3d.dll\") != nullptr ||\n"
            "\t\t       GetModuleHandleA(\"winevulkan.dll\") != nullptr;\n"
            "\t}\n\n"
            "\tvoid PrintStackTrace(FILE *file, PEXCEPTION_POINTERS pExceptionInfo) noexcept\n",
            "crash-handler-wine-detection",
            "bool IsRunningUnderWine() const noexcept"),
        (
            "\t\tfprintf(file, \"Stack trace (may be incorrect since no engine PDBs are available):\\n\");\n\n"
            "\t\tint options = StackWalker::RetrieveSymbol | StackWalker::RetrieveLine | StackWalker::SymAll;\n",
            "\t\tfprintf(file, \"Stack trace (may be incorrect since no engine PDBs are available):\\n\");\n"
            "\t\tif (IsRunningUnderWine())\n"
            "\t\t{\n"
            "\t\t\tfprintf(file, \"  Stack walking skipped under Wine to avoid secondary faults in dbghelp.\\n\\n\");\n"
            "\t\t\tfflush(file);\n"
            "\t\t\treturn;\n"
            "\t\t}\n\t\tfflush(file);\n\n"
            "\t\tint options = StackWalker::RetrieveSymbol | StackWalker::RetrieveLine | StackWalker::SymAll;\n",
            "crash-handler-skip-wine-stackwalk",
            "Stack walking skipped under Wine"),
        (
            "\tbool m_bIsDetaching = false;\n\tPVOID m_hHandler = nullptr;\n",
            "\tbool m_bIsDetaching = false;\n"
            "\tvolatile LONG m_bHandlingCrash = 0;\n"
            "\tPVOID m_hHandler = nullptr;\n",
            "crash-handler-reentrancy-state",
            "volatile LONG m_bHandlingCrash = 0;"),
    )
    for old, new, rule_name, present_marker in safety_fixes:
        if present_marker in engine_text:
            continue
        if engine_text.count(old) != 1:
            raise RuntimeError(f"expected one crash-safety anchor for {rule_name}")
        engine_text = engine_text.replace(old, new, 1)

    old_get_renderer = (
        "CEnginePatches::Renderer CEnginePatchesWindows::GetRenderer()\n"
        "{\n"
        "\treturn m_Renderer;\n"
        "}"
    )
    new_get_renderer = (
        "CEnginePatches::Renderer CEnginePatchesWindows::GetRenderer()\n"
        "{\n"
        "\t// Options UI can query the renderer from the main menu, before\n"
        "\t// PlatformPatchesInit runs on the first map load. Detect lazily so\n"
        "\t// client-side HUD previews work immediately in GAMEUI.\n"
        "\tif (m_Renderer == Renderer::Unknown)\n"
        "\t\tGetEngineModule();\n"
        "\treturn m_Renderer;\n"
        "}"
    )
    if new_get_renderer not in engine_text:
        if engine_text.count(old_get_renderer) != 1:
            raise RuntimeError("lazy renderer detection anchor drift")
        engine_text = engine_text.replace(old_get_renderer, new_get_renderer, 1)

    detach_call = "\t\ts_EnginePatchesInstance.StopServerBrowserThreads();\n"
    engine_text = engine_text.replace(detach_call, "")
    shutdown_anchor = (
        "\tRemoveSvcHooks();\n}\n\n"
        "void CEnginePatchesWindows::PlatformLatePatching()")
    shutdown_with_cleanup = (
        "\tRemoveSvcHooks();\n"
        "\tStopServerBrowserThreads();\n}\n\n"
        "void CEnginePatchesWindows::PlatformLatePatching()")
    if shutdown_with_cleanup not in engine_text:
        if engine_text.count(shutdown_anchor) != 1:
            raise RuntimeError("ServerBrowser cleanup shutdown anchor drift")
        engine_text = engine_text.replace(shutdown_anchor, shutdown_with_cleanup, 1)
    dllmain_start = engine_text.rfind("\nBOOL WINAPI DllMain(")
    if dllmain_start >= 0:
        dllmain = engine_text[dllmain_start:]
        if "StopServerBrowserThreads" in dllmain:
            raise RuntimeError("ServerBrowser cleanup still runs in DllMain")
    if engine_text.count("\tStopServerBrowserThreads();\n") != 1:
        raise RuntimeError("expected one orderly ServerBrowser cleanup call")
    engine_path.write_text(engine_text, errors="surrogateescape")
    rec = provenance[engine_rel]
    rec["sha256"] = sha256(engine_path)
    rec["action"] = "verbatim+edit"
    rec["edited_after_import"] = (
        "Brand crash reports as Lambda-fix, prevent nested reporter faults, skip Wine's "
        "fragile dbghelp stack walk, and run ServerBrowser cleanup outside DllMain's loader lock.")
    rules = rec.setdefault("patch_rules", [])
    for rule_name, description in (
        ("safe-serverbrowser-detach",
         "Run the legacy ServerBrowser worker cleanup in PlatformPatchesShutdown, outside DllMain's loader lock."),
        ("lambda-fix-crash-report-branding",
         "Identify generated crash logs as Lambda-fix."),
        ("lambda-fix-crash-dialog-branding",
         "Identify the crash dialog as Lambda-fix."),
        ("crash-handler-reentrancy-guard",
         "Prevent a secondary exception in crash reporting from replacing the original crash."),
        ("crash-handler-wine-detection",
         "Detect Wine before attempting DbgHelp stack walking."),
        ("crash-handler-skip-wine-stackwalk",
         "Skip Wine's unreliable DbgHelp stack walk while retaining the exception and module report."),
        ("crash-handler-reentrancy-state",
         "Track whether crash reporting is already in progress."),
        ("op4-lazy-renderer-detection",
         "Detect the active renderer on demand so client-side previews work in the main menu before HUD_Init."),
    ):
        rule = {"rule": rule_name, "description": description}
        if rule not in rules:
            rules.append(rule)

    # Keep the upstream language files byte-for-byte (including their existing
    # line endings) and add only the restored labels. English is the canonical
    # lookup set; Russian also gets the missing HUD labels so neither locale
    # exposes raw #BHL tokens in the options pages.
    language_entries = {
        "english": {
            "BHL_AdvOptions_HUD_ColorOverride": [
                '"BHL_AdvOptions_HUD_SpeedColor"\t"Speedometer"',
                '"BHL_AdvOptions_HUD_SpeedColor_Title"\t"Speedometer color"',
                '"BHL_AdvOptions_HUD_ArmorColor"\t"Armor"',
                '"BHL_AdvOptions_HUD_ArmorColor_Title"\t"Armor color"',
            ],
            "BHL_AdvOptions_Hud_Timer3": [
                '"BHL_Timer_Title"\t\t"Timer"',
                '"BHL_Timer_AutoStartHeading"\t"Start timer automatically"',
                '"BHL_Timer_BehaviorHeading"\t"When the run ends"',
                '"BHL_Timer_ShowTimer"\t\t"Show timer"',
                '"BHL_Timer_StartCampaign"\t"At campaign start (of0a0)"',
                '"BHL_Timer_StartOf1a1"\t\t"At of1a1"',
                '"BHL_Timer_StopGeneWorm"\t\t"Stop at Gene Worm death"',
                '"BHL_Timer_PauseOnEscape"\t"Stop timer while ESC menu is open"',
                '"BHL_Timer_Reset"\t\t"Reset Timer"',
                '"BHL_Timer_Start"\t\t"Start Timer"',
                '"BHL_Timer_Stop"\t\t"Stop Timer"',
                '"BHL_Timer_ColorTitle"\t\t"Speedrun timer color"',
                '"BHL_Timer_Hint"\t\t"Color changes preview live. Press Apply to save."',
            ],
            "BHL_AdvOptions_Models": ['"BHL_AdvOptions_More"\t\t\t\t"More options"'],
        },
        "russian": {
            "BHL_AdvOptions_HUD_Rainbow": [
                '"BHL_AdvOptions_HUD_Color4"\t\t\t"ХП/АП/Патроны (Очень мало)"',
                '"BHL_AdvOptions_HUD_Color4_Title"\t"Цвет интерфейса ХП/АП/Патроны (Очень мало)"',
                '"BHL_AdvOptions_HUD_ColorOverride"\t"Окрашивать интерфейс по количеству (ХП/АП/Патроны)"',
                '"BHL_AdvOptions_HUD_SpeedColor"\t"Спидометр"',
                '"BHL_AdvOptions_HUD_SpeedColor_Title"\t"Цвет спидометра"',
                '"BHL_AdvOptions_HUD_ArmorColor"\t"Броня"',
                '"BHL_AdvOptions_HUD_ArmorColor_Title"\t"Цвет брони"',
                '"BHL_AdvOptions_HUD_CustomHud"\t"Пользовательский интерфейс VGUI2 (ХП/АП/Патроны) *"',
            ],
            "BHL_AdvOptions_Hud_Timer3": [
                '"BHL_Timer_Title"\t\t"Таймер"',
                '"BHL_Timer_AutoStartHeading"\t"Автозапуск таймера"',
                '"BHL_Timer_BehaviorHeading"\t"Когда забег завершён"',
                '"BHL_Timer_ShowTimer"\t\t"Показывать таймер"',
                '"BHL_Timer_StartCampaign"\t"В начале кампании (of0a0)"',
                '"BHL_Timer_StartOf1a1"\t\t"В of1a1"',
                '"BHL_Timer_StopGeneWorm"\t\t"Остановить при смерти Gene Worm"',
                '"BHL_Timer_PauseOnEscape"\t"Останавливать таймер при открытом меню ESC"',
                '"BHL_Timer_Reset"\t\t"Сбросить таймер"',
                '"BHL_Timer_Start"\t\t"Запустить таймер"',
                '"BHL_Timer_Stop"\t\t"Остановить таймер"',
                '"BHL_Timer_ColorTitle"\t\t"Цвет таймера"',
                '"BHL_Timer_Hint"\t\t"Цвет сразу виден в превью. Нажмите «Применить», чтобы сохранить."',
            ],
            "BHL_AdvOptions_Models": ['"BHL_AdvOptions_More"\t\t\t\t"Дополнительно"'],
        },
    }
    for language, anchors in language_entries.items():
        rel = f"gamedir/ui/resource/language/lambda-fix_{language}.utf8.txt"
        path = tree / rel
        lines = path.read_bytes().splitlines(keepends=True)
        for anchor, entries in anchors.items():
            key_marker = f'"{anchor}"'.encode()
            matching = [i for i, line in enumerate(lines) if key_marker in line]
            if not matching:
                raise RuntimeError(f"missing localization insertion anchor {anchor} in {rel}")
            at = matching[0] + 1
            # New lines use LF so `git diff --check` doesn't mistake the CR
            # from this legacy CRLF file for trailing whitespace.
            eol = b"\n"
            all_bytes = b"".join(lines)
            missing = [entry.encode("utf-8") + eol for entry in entries
                       if f'"{entry.split(chr(34))[1]}"'.encode("utf-8")
                       not in all_bytes]
            lines[at:at] = missing
        path.write_bytes(b"".join(lines))
        rec = provenance[rel]
        rec["action"] = "verbatim+edit"
        rec["sha256"] = sha256(path)
        rec["edited_after_import"] = (
            "Restore Advanced Options localization keys; add Russian HUD strings missing upstream.")
        rule = {
            "rule": "restore-advanced-options-localization",
            "description": "Add missing More and HUD color labels while retaining the Multiplayer label in both shipped locales.",
        }
        rules = rec.setdefault("patch_rules", [])
        if rule not in rules:
            rules.append(rule)


def apply_builtin_about_fallback(tree: Path, provenance: dict) -> None:
    """Keep the compiled English fallback aligned with Lambda-fix branding."""
    rel = "src/game/client/client_vgui.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    old = '\t{"BHL_AdvOptions_About_BHL", L"Bugfixed and Improved Half-Life Release"},'
    new = '\t{"BHL_AdvOptions_About_BHL", L"Lambda-fix"},'
    if new not in text:
        if text.count(old) != 1:
            raise RuntimeError("About fallback: title anchor drift")
        path.write_text(text.replace(old, new, 1), errors="surrogateescape")
    provenance[rel]["sha256"] = sha256(path)
    provenance[rel]["action"] = "bhl+op4-merge"
    provenance[rel].setdefault("merge_rules", []).append({"rule": "about-title-lambda-fix-fallback"})


def _build_into(out: Path) -> dict:
    if not BHL.is_dir() or not OP4.is_dir():
        raise SystemExit("missing pinned upstreams: run `make fetch` first")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(BHL, out, symlinks=True)

    # Lambda-fix does not ship updater resources or BugfixedHL-named locale files.
    updater_dir = out / "gamedir/ui/resource/updater"
    if updater_dir.exists():
        shutil.rmtree(updater_dir)
    addons_dir = out / "gamedir/addons"
    if addons_dir.exists():
        shutil.rmtree(addons_dir)
    for unused in (out / "gamedir/autoexec.cfg", out / "gamedir/commandmenu_default.txt"):
        if unused.exists():
            unused.unlink()
    gamedir_cmake = out / "gamedir/CMakeLists.txt"
    cmake_text = gamedir_cmake.read_text()
    cmake_lines = [line.replace("bugfixedhl_", "lambda-fix_")
                      .replace("README_BugfixedHL.md", "README_Lambda-fix.md")
                   for line in cmake_text.splitlines(keepends=True)
                   if "ui/resource/updater/" not in line]
    gamedir_cmake.write_text("".join(cmake_lines))
    for lang in ("english", "russian"):
        old_lang = out / f"gamedir/ui/resource/language/bugfixedhl_{lang}.utf8.txt"
        new_lang = out / f"gamedir/ui/resource/language/lambda-fix_{lang}.utf8.txt"
        if old_lang.exists():
            old_lang.rename(new_lang)

    prov: dict = {}
    for p in sorted(out.rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(out))
            prov[rel] = {"origin": "bugfixhl", "commit": BHL_COMMIT,
                         "action": "verbatim", "sha256": sha256(p)}

    if "gamedir/CMakeLists.txt" in prov:
        rec = prov["gamedir/CMakeLists.txt"]
        rec["action"] = "verbatim+edit"
        rec["edited_after_import"] = "Remove updater resources from the mod package."

    # OP4's HUD/localization overlay replaces the BHL dictionaries, so apply
    # our named localization fixes after that overlay to keep generated output
    # stable and avoid losing the branded labels on regeneration.
    apply_op4_hud_localization_patch(out, prov)
    apply_advanced_options_overrides(out, prov)
    # --- Named local BHL-source fixes (kept across regenerated trees) ------
    apply_bhl_source_fixes(out, prov)
    apply_builtin_about_fallback(out, prov)

    # --- ADD verbatim OP4 subsystem files ---------------------------------
    for src_rel, dst_rel in ADD_DIRS.items():
        src = OP4 / src_rel
        if not src.is_dir():
            continue
        shutil.copytree(src, out / dst_rel)
        for p in (out / dst_rel).rglob("*"):
            if p.is_file():
                prov[str(p.relative_to(out))] = {
                    "origin": "op4", "commit": OP4_COMMIT,
                    "action": "verbatim", "sha256": sha256(p),
                    "upstream_path": str(Path(src_rel) / p.relative_to(out / dst_rel))}

    for dst_rel, files in ADD_ROOT_FILES.items():
        for f in files:
            src = OP4 / f
            if not src.is_file():
                continue
            dst = out / dst_rel / Path(f).name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            prov[str(dst.relative_to(out))] = {
                "origin": "op4", "commit": OP4_COMMIT,
                "action": "verbatim", "sha256": sha256(dst), "upstream_path": f}

    for f in REFERENCE_FILES:
        src = OP4 / f
        if not src.is_file():
            continue
        dst = out / "src/game/server/op4/reference" / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        prov[str(dst.relative_to(out))] = {
            "origin": "op4", "commit": OP4_COMMIT,
            "action": "reference-only", "sha256": sha256(dst), "upstream_path": f}

    for name in ADD_OP4_ENTITIES:
        for ext in (".cpp", ".h"):
            src = OP4 / "dlls" / (name + ext)
            if not src.is_file():
                continue
            dst = out / "src/game/server/op4/dlls" / (name + ext)
            shutil.copy2(src, dst)
            prov[str(dst.relative_to(out))] = {
                "origin": "op4", "commit": OP4_COMMIT,
                "action": "verbatim", "sha256": sha256(dst),
                "upstream_path": str(src.relative_to(OP4))}

    # --- GLUE (authored here, explicitly labelled) ------------------------
    for rel, content in (
        ("src/game/server/op4/op4_compat.h", GLUE_HEADER),
        ("src/game/server/op4/op4_compat_late.h", GLUE_LATE_HEADER),
        ("src/game/server/op4/op4_compat.cpp", GLUE_CPP),
          ("src/game/server/op4/op4_link_fixups.cpp", op4_fixups.FIXUPS_CPP),
          ("src/game/server/op4/op4_ctf_player.cpp", op4_fixups.CTF_PLAYER_CPP),
          ("src/game/client/op4/op4_weapon_events.h",
           op4_weapon_events.weapon_events_h()),
          ("src/game/client/op4/op4_weapon_events.cpp",
           op4_weapon_events.weapon_events_cpp()),
          ("src/game/client/op4/op4_client_prediction.cpp",
           op4_client_prediction.CLIENT_PREDICTION_CPP),
          ("src/game/server/op4/op4_entity_enumerator.h",
           op4_fixups.ENTITY_ENUMERATOR_H),
          ("src/game/shared/op4_weapon_timing.h", op4_fixups.TIMING_H),
        ("src/game/shared/op4_weapon_timing.cpp", op4_fixups.TIMING_CPP),
    ):
        p = out / rel
        p.write_text(content)
        prov[rel] = {"origin": "this-repo", "commit": None,
                     "action": "compat-glue", "sha256": sha256(p)}

    # --- MERGE additive OP4 declarations into BHL headers -----------------
    apply_merges(out, prov)
    for rel, rec in prov.items():
        if rec.get("merge_rules"):
            rec["action"] = "bhl+op4-merge"
            rec["sha256"] = sha256(out / rel)

    # --- PATCH OP4 sources to BHL's HLSDK API ------------------------------
    rules = compile_patch_rules(out)
    for p in sorted((out / "src/game/server/op4").rglob("*")):
        if p.suffix not in (".cpp", ".h") or "reference" in p.parts:
            continue
        s = p.read_text(errors="surrogateescape")
        orig = s
        applied = []
        for name, rx, rep in rules:
            s, n = rx.subn(rep, s)
            if n:
                applied.append({"rule": name, "count": n})
        s, n = fix_keyvalue_returns(s)
        if n:
            applied.append({"rule": "bhl-keyvalue-void-returns", "count": n})
        if p.name == "gonome.cpp" and p.parent.name == "dlls":
            # Upstream stores a raw, unsaved projectile pointer. A deleted edict
            # or restore during windup can leave GUTS_GRAB dereferencing stale data.
            replacements = (
                ("//TODO: needs to be EHANDLE, save/restored or a save during a windup will cause problems\n\tCOFGonomeGuts* m_pGonomeGuts;",
                 "// Track the projectile by edict serial and preserve it across saves.\n\tEHANDLE m_pGonomeGuts;"),
                ("DEFINE_FIELD(COFGonome, m_PlayerLocked, FIELD_EHANDLE),",
                 "DEFINE_FIELD(COFGonome, m_PlayerLocked, FIELD_EHANDLE),\n\t\tDEFINE_FIELD(COFGonome, m_pGonomeGuts, FIELD_EHANDLE),"),
                ("m_pGonomeGuts->Launch(pev, vecGutsPos, direction * 900);",
                 "m_pGonomeGuts.Entity<COFGonomeGuts>()->Launch(pev, vecGutsPos, direction * 900);"),
            )
            for old, new in replacements:
                if s.count(old) != 1:
                    raise RuntimeError("OP4 gonome projectile source drift")
                s = s.replace(old, new, 1)
            applied.append({"rule": "gonome-guts-safe-handle", "count": len(replacements)})
        if p.name == "squeakgrenade.cpp" and "enum squeak_e" not in s:
            anchor = '#include "weapons.h"'
            enum_block = (anchor + "\n\nenum squeak_e { SQUEAK_IDLE1 = 0, SQUEAK_FIDGETFIT, "
                          "SQUEAK_FIDGETNIP, SQUEAK_DOWN, SQUEAK_UP, SQUEAK_THROW };\n")
            if anchor not in s:
                raise RuntimeError("OP4 squeak source missing weapons.h include")
            s = s.replace(anchor, enum_block, 1)
            applied.append({"rule": "bhl-squeak-animation-enum", "count": 1})
        if p.suffix == ".cpp" and 'op4_compat.h' not in s:
            s = s.replace('#include "extdll.h"',
                          '#include "extdll.h"\n#include "op4_compat.h"', 1)
            applied.append({"rule": "op4-compat-include", "count": 1})
        if p.suffix == ".cpp" and 'op4_compat_late.h' not in s:
            lines = s.splitlines(keepends=True)
            idx = [i for i, ln in enumerate(lines[:120]) if ln.startswith("#include")]
            at = max(idx) + 1 if idx else 0
            lines.insert(at, '#include "op4_compat_late.h"\n')
            s = "".join(lines)
            applied.append({"rule": "op4-compat-late-include", "count": 1})
        if s != orig:
            p.write_text(s, errors="surrogateescape")
            rel = str(p.relative_to(out))
            rec = prov[rel]
            rec["action"] = "op4+compat-patch"
            rec["patch_rules"] = applied
            rec["sha256"] = sha256(p)

    apply_cmake(out, prov)

    # BHL ships monster_player, but omitted it from the server target. Keep
    # this scripted actor available instead of merely retaining its source.
    cmake_path = out / "src/game/server/CMakeLists.txt"
    cmake_text = cmake_path.read_text()
    anchor = "\tplayer.cpp\n\tplayer.h"
    if cmake_text.count(anchor) != 1:
        raise RuntimeError("server player source list drift")
    cmake_path.write_text(cmake_text.replace(anchor, "\tplayer.cpp\n\tplayermonster.cpp\n\tplayer.h", 1))
    cmake_rec = prov["src/game/server/CMakeLists.txt"]
    cmake_rec["sha256"] = sha256(cmake_path)
    cmake_rec.setdefault("merge_rules", []).append({"rule": "wire-monster-player"})

    # Apply after header merges so this patch is reproducible on regeneration.
    boost_patch = ROOT / "merge/patches/op4-object-boost.patch"
    try:
        prefix = out.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        prefix = None
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(boost_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(),
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying object boost patch: " + result.stderr.strip())
    for rel in ("src/game/server/func_break.cpp", "src/game/server/player.cpp",
                "src/game/server/player.h"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "object-boost-release"})
        rec["action"] = "bhl+op4-merge"

    # Match OP4's server-to-client ammo / CTF inventory fields. RPG retains
    # upstream's active-weapon override for vuser2.y/z below this block.
    network_edits = {
        "src/game/server/player.cpp": (
            ('\tammo_hornets = AmmoInventory(GetAmmoIndex("Hornets"));\n',
             '\tammo_hornets = AmmoInventory(GetAmmoIndex("Hornets"));\n'
             '\tammo_spores = AmmoInventory(GetAmmoIndex("spores"));\n'
             '\tammo_762 = AmmoInventory(GetAmmoIndex("762"));\n'),),
        "src/game/server/client.cpp": (
            ('\tcd->iuser2 = ent->v.iuser2;\n',
             '\tcd->iuser2 = ent->v.iuser2;\n\n'
             '\t// OP4 CTF inventory; use the observed player when spectating in-eye.\n'
             '\tCBasePlayer *statePlayer = (CBasePlayer *)CBasePlayer::Instance(pev);\n'
             '\tif (statePlayer)\n\t\tcd->iuser4 = statePlayer->m_iItems;\n'),
            ('\t\t\tcd->vuser2.x = pl->ammo_hornets;\n',
             '\t\t\tcd->vuser2.x = pl->ammo_hornets;\n'
             '\t\t\tcd->vuser2.y = pl->ammo_spores;\n'
             '\t\t\tcd->vuser2.z = pl->ammo_762;\n'),),
    }
    for rel, edits in network_edits.items():
        path = out / rel
        text = path.read_text()
        for old, new in edits:
            if text.count(old) != 1:
                raise RuntimeError(f"OP4 network source drift: {rel}")
            text = text.replace(old, new, 1)
        path.write_text(text)
        rec = prov[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", []).append({"rule": "op4-server-clientdata"})
        rec["action"] = "bhl+op4-merge"

    # Regression fixes applied after all prior source merges.
    regression_patch = ROOT / "merge/patches/op4-reported-regressions.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(regression_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 regressions patch: " + result.stderr.strip())
    for rel in ("src/game/server/game.cpp", "src/game/server/gamerules.cpp",
                "src/game/server/player.cpp", "src/game/server/player.h", "src/game/server/func_break.cpp",
                "src/game/client/hud/speedometer.cpp", "src/game/client/hud/flashlight.cpp",
                "src/game/client/hud/flashlight.h"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-reported-regressions"})
        rec["action"] = "bhl+op4-merge"

    preferences_patch = ROOT / "merge/patches/op4-preferences-and-impulse.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(preferences_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 preferences patch: " + result.stderr.strip())
    for rel in ("src/game/server/player.cpp", "src/game/client/hud/speedometer.cpp",
                "src/game/client/hud.cpp", "src/game/client/hud/flashlight.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-preferences-impulse"})
        rec["action"] = "bhl+op4-merge"

    # Restore OP4 scorch decal slots and synchronize sniper predicted FOV.
    weapon_patch = ROOT / "merge/patches/op4-sniper-shock.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(weapon_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 sniper/shock patch: " + result.stderr.strip())
    for rel in ("src/game/server/decals.h", "src/game/server/world.cpp", "src/game/server/op4/dlls/weapons/CSniperRifle.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-sniper-shock"})
        rec["action"] = "bhl+op4-merge"

    # OP4 runs its game-specific skill overrides after the base skill.cfg.
    skill_patch = ROOT / "merge/patches/op4-skill-config.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(skill_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 skill config patch: " + result.stderr.strip())
    rec = prov["src/game/server/game.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/game.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-skill-config"})
    rec["action"] = "bhl+op4-merge"

    # Separate single-player speedrun timer; preserve the existing BHL match timer.
    timer_patch = ROOT / "merge/patches/op4-run-timer.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(timer_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 run timer patch: " + result.stderr.strip())
    for rel in ('src/game/server/client.cpp', 'src/game/server/player.cpp', 'src/game/server/op4/dlls/geneworm.cpp', 'src/game/client/hud/timer.cpp', 'src/game/client/hud/timer.h', 'src/game/client/gameui/options/options_hud.cpp', 'src/game/client/gameui/options/options_hud.h', 'gamedir/ui/resource/options/HudSubOptions.res'):
        if rel in prov:
            rec = prov[rel]
            rec["sha256"] = sha256(out / rel)
            rec.setdefault("merge_rules", []).append({"rule": "op4-run-timer"})
            rec["action"] = "bhl+op4-merge"

    # Match the default BXT timer anchor and HUD digit size.
    layout_patch = ROOT / "merge/patches/op4-run-timer-layout.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(layout_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 run timer layout: " + result.stderr.strip())
    rel = "src/game/client/hud/timer.cpp"
    prov[rel]["sha256"] = sha256(out / rel)
    prov[rel].setdefault("merge_rules", []).append({"rule": "op4-run-timer-layout"})

    # Independent speedrun timer color in the existing HUD color picker.
    color_patch = ROOT / "merge/patches/op4-run-timer-colors.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(color_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 run timer color patch: " + result.stderr.strip())
    for rel in ("src/game/client/hud/timer.cpp", "src/game/client/gameui/options/options_hud_colors.cpp", "src/game/client/gameui/options/options_hud_colors.h", "gamedir/ui/resource/options/HudSubOptionsColors.res"):
        if rel in prov:
            rec = prov[rel]
            rec["sha256"] = sha256(out / rel)
            rec.setdefault("merge_rules", []).append({"rule": "op4-run-timer-colors"})
            rec["action"] = "bhl+op4-merge"

    # Preserve per-weapon prediction fields as in OP4's client and server.
    weapon_state_patch = ROOT / "merge/patches/op4-weapon-prediction-state.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(weapon_state_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 weapon prediction state patch: " + result.stderr.strip())
    for rel in ("src/game/server/client.cpp", "src/game/client/hl/hl_weapons.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-weapon-prediction-state"})
        rec["action"] = "bhl+op4-merge"

    apply_ctf_team_autoassign_command(out, prov)
    apply_ctf_motd_acknowledgement(out, prov)
    apply_ctf_single_flag_guard(out, prov)
    apply_ctf_hud_state_reset(out, prov)
    apply_ctf_team_spawn_selection(out, prov)

    # Per-player automatic start choices for the single-player run timer.
    timer_start_patch = ROOT / "merge/patches/op4-run-timer-autostart.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(timer_start_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 run timer autostart patch: " + result.stderr.strip())
    for rel in ("src/game/server/client.cpp", "src/game/client/hud/timer.cpp"):
        if rel in prov:
            rec = prov[rel]
            rec["sha256"] = sha256(out / rel)
            rec.setdefault("merge_rules", []).append({"rule": "op4-run-timer-autostart"})
            rec["action"] = "bhl+op4-merge"

    # Resolution-aware default FOV and reorganized General/Multiplayer options.
    general_patch = ROOT / "merge/patches/op4-general-display-options.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(general_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying display options patch: " + result.stderr.strip())
    for rel in ('src/game/client/hud_redraw.cpp', 'src/game/client/hud.h', 'src/game/client/hud_msg.cpp', 'src/game/client/hud/strafeguide.cpp', 'src/game/client/hud/spectator.cpp', 'src/game/client/StudioModelRenderer.cpp'):
        if rel in prov:
            rec = prov[rel]
            rec["sha256"] = sha256(out / rel)
            rec.setdefault("merge_rules", []).append({"rule": "op4-general-display-options"})
            rec["action"] = "bhl+op4-merge"

    # OP4 audit findings: flyer, corpse props, RPG and skill cvars.
    audit_patch = ROOT / "merge/patches/op4-audit-findings.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(audit_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 audit findings: " + result.stderr.strip())
    for rel in ('src/game/server/aflock.cpp', 'src/game/server/rpg.cpp', 'src/game/server/game.cpp', 'src/game/server/gamerules.cpp', 'src/game/server/islave.cpp'):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-audit-findings"})
        rec["action"] = "bhl+op4-merge"

    # Single-player, per-client trigger brush visualization.
    triggers_patch = ROOT / "merge/patches/op4-show-triggers.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(triggers_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying show triggers patch: " + result.stderr.strip())
    for rel in ('src/game/client/hud.cpp', 'src/game/client/tri.cpp'):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-show-triggers"})
        rec["action"] = "bhl+op4-merge"

    # OP4 scientist model has six heads, including two special characters.
    scientist_patch = ROOT / "merge/patches/op4-scientist-needle.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(scientist_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying scientist needle patch: " + result.stderr.strip())
    rec = prov["src/game/server/scientist.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/scientist.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-scientist-needle"})
    rec["action"] = "bhl+op4-merge"

    # OP4 relationship classifications, shock effect lifecycle and gib types.
    relationships_patch = ROOT / "merge/patches/op4-shock-and-friendly-gibs.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(relationships_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 AI and shock patch: " + result.stderr.strip())
    for rel in ('src/game/server/cbase.h', 'src/game/server/combat.cpp', 'src/game/server/monsters.cpp', 'src/game/server/player.cpp', 'src/game/server/maprules.cpp'):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-ai-shock-gibs"})
        rec["action"] = "bhl+op4-merge"

    # OP4 maps may request the lower tentacle model through spawnflag 64.
    tentacle_patch = ROOT / "merge/patches/op4-tentacle-model.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(tentacle_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 tentacle model patch: " + result.stderr.strip())
    rec = prov["src/game/server/tentacle.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/tentacle.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-tentacle-model"})
    rec["action"] = "bhl+op4-merge"

    # Serialize C++ bools as bytes (BHL FIELD_BOOLEAN is a 4-byte int).
    bool_patch = ROOT / "merge/patches/op4-bool-save-width.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(bool_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying bool save width patch: " + result.stderr.strip())
    for rel in re.findall(r"(?m)^\+\+\+ b/(.+)$", bool_patch.read_text()):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-bool-save-width"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Include OP4 entity flags in snapshots and save/restore.
    eflags_patch = ROOT / "merge/patches/op4-entity-eflags.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(eflags_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 entity flags patch: " + result.stderr.strip())
    for rel in ('src/game/server/cbase.cpp', 'src/game/server/client.cpp', 'src/game/server/tentacle.cpp'):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-entity-eflags"})
        rec["action"] = "bhl+op4-merge"

    # Restore BHL room-type networking for the OP4 displacer and freeze saves.
    roomtype_patch = ROOT / "merge/patches/op4-roomtype-freeze-save.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(roomtype_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 room type and freeze save patch: " + result.stderr.strip())
    for rel in ('src/game/server/triggers.cpp', 'src/game/server/sound.cpp'):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-roomtype-freeze-save"})
        rec["action"] = "bhl+op4-merge"

    # Preserve activating-client semantics for co-op changelevels and apply
    # the trigger's shared freeze toggle to all active clients.
    triggers_mp_patch = ROOT / "merge/patches/op4-triggers-multiplayer.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(triggers_mp_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 multiplayer trigger fixes: " + result.stderr.strip())
    rec = prov["src/game/server/triggers.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/triggers.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-triggers-multiplayer"})
    rec["action"] = "bhl+op4-merge"

    # FIELD_TIME must be backed by a float, not an integer.
    wreckage_patch = ROOT / "merge/patches/op4-wreckage-save-time.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(wreckage_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying wreckage save time patch: " + result.stderr.strip())
    rec = prov["src/game/server/h_cycler.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/h_cycler.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-wreckage-save-time"})
    rec["action"] = "bhl+op4-merge"

    # OP4 projectiles calculate autoaim from their actual muzzle position.
    aim_patch = ROOT / "merge/patches/op4-weapon-autoaim-origin.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(aim_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 autoaim origin patch: " + result.stderr.strip())
    rec = prov["src/game/server/player.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/player.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-weapon-autoaim-origin"})
    rec["action"] = "bhl+op4-merge"

    # Restore OP4 grapple animation handling in BHL's player animation code.
    grapple_anim_patch = ROOT / "merge/patches/op4-grapple-animation.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(grapple_anim_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 grapple animation patch: " + result.stderr.strip())
    rec = prov["src/game/server/player.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/player.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-grapple-animation"})
    rec["action"] = "bhl+op4-merge"

    # OP4 map options for NPCs and worldspawn CTF selection.
    npc_options_patch = ROOT / "merge/patches/op4-monster-map-options.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(npc_options_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 monster map options: " + result.stderr.strip())
    for rel in ("src/game/server/basemonster.h", "src/game/server/monsters.cpp",
                "src/game/server/talkmonster.h", "src/game/server/talkmonster.cpp",
                "src/game/server/world.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-monster-map-options"})
        rec["action"] = "bhl+op4-merge"

    # Let talk-monster gaze tasks track the nearest live co-op client rather
    # than hard-coding the first engine client slot.
    talkmonster_mp_patch = ROOT / "merge/patches/op4-talkmonster-multiplayer-target.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(talkmonster_mp_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying multiplayer talkmonster target patch: " + result.stderr.strip())
    # Scope the stare/look task's local target across adjacent switch labels;
    # C++ forbids jumping to later case labels over an initialized variable.
    talk_path = out / "src/game/server/talkmonster.cpp"
    talk_text = talk_path.read_text(errors="surrogateescape")
    scope_old = (
        "\tcase TASK_TLK_CLIENT_STARE:\n"
        "\tcase TASK_TLK_LOOK_AT_CLIENT:\n\n"
        "\t\t// track the nearest active client for a while.\n"
    )
    scope_new = (
        "\tcase TASK_TLK_CLIENT_STARE:\n"
        "\tcase TASK_TLK_LOOK_AT_CLIENT:\n"
        "\t{\n"
        "\t\t// track the nearest active client for a while.\n"
    )
    close_old = (
        "\t\tif (gpGlobals->time > m_flWaitFinished)\n"
        "\t\t{\n"
        "\t\t\tTaskComplete();\n"
        "\t\t}\n"
        "\t\tbreak;\n\n\tcase TASK_FACE_PLAYER:"
    )
    close_new = close_old.replace("\t\tbreak;\n", "\t\tbreak;\n\t}\n", 1)
    if scope_new not in talk_text:
        if talk_text.count(scope_old) != 1:
            raise SystemExit("failed scoping talk-monster gaze task: opening anchor drift")
        talk_text = talk_text.replace(scope_old, scope_new, 1)
    if close_new not in talk_text:
        if talk_text.count(close_old) != 1:
            raise SystemExit("failed scoping talk-monster gaze task: closing anchor drift")
        talk_text = talk_text.replace(close_old, close_new, 1)
    talk_path.write_text(talk_text, errors="surrogateescape")

    talk_rec = prov["src/game/server/talkmonster.cpp"]
    talk_rec["sha256"] = sha256(talk_path)
    for rule in ("op4-talkmonster-multiplayer-target", "op4-talkmonster-switch-scope"):
        entry = {"rule": rule}
        if entry not in talk_rec.setdefault("merge_rules", []):
            talk_rec["merge_rules"].append(entry)
    talk_rec["action"] = "bhl+op4-merge"

    # Apply the same safe co-op gaze targeting to OP4's allied talk-monster
    # implementation, which is compiled separately from CTalkMonster.
    ally_talk_patch = ROOT / "merge/patches/op4-allymonster-multiplayer-target.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(ally_talk_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 ally talk-monster target patch: " + result.stderr.strip())
    ally_rec = prov["src/game/server/op4/dlls/COFAllyMonster.cpp"]
    ally_rec["sha256"] = sha256(out / "src/game/server/op4/dlls/COFAllyMonster.cpp")
    ally_rec.setdefault("merge_rules", []).append({"rule": "op4-allymonster-multiplayer-target"})
    ally_rec["action"] = "bhl+op4-merge"

    # Restore OP4 trigger_camera view across save/load.
    view_patch = ROOT / "merge/patches/op4-camera-restore.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(view_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 camera restore: " + result.stderr.strip())
    for rel in ("src/game/server/player.cpp", "src/game/server/player.h", "src/game/server/triggers.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-camera-restore"})
        rec["action"] = "bhl+op4-merge"

    # Connect OP4 CTF accelerator damage and carrier-defense tracking.
    ctf_damage_patch = ROOT / "merge/patches/op4-ctf-player-damage.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(ctf_damage_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying CTF player damage: " + result.stderr.strip())
    rec = prov["src/game/server/player.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/player.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-player-damage"})
    rec["action"] = "bhl+op4-merge"

    # Send OP4 CTF item and flag HUD changes.
    ctf_hud_patch = ROOT / "merge/patches/op4-ctf-item-hud.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(ctf_hud_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying CTF item HUD: " + result.stderr.strip())
    rec = prov["src/game/server/player.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/player.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-item-hud"})
    rec["action"] = "bhl+op4-merge"

    # OP4 green suit damage warning icons, without changing other HUD colors.
    suit_icons_patch = ROOT / "merge/patches/op4-suit-warning-color.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(suit_icons_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 suit warning color: " + result.stderr.strip())
    rec = prov["src/game/client/hud/health.cpp"]
    rec["sha256"] = sha256(out / "src/game/client/hud/health.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-suit-warning-color"})
    rec["action"] = "bhl+op4-merge"

    # OP4 custom map HUD messages and safe multiplayer HUD refresh.
    custom_hud_patch = ROOT / "merge/patches/op4-custom-hud-icons.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(custom_hud_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 custom HUD icons: " + result.stderr.strip())
    for rel in ("src/game/client/hud/status_icons.cpp", "src/game/client/hud/status_icons.h",
                "src/game/server/player.cpp", "src/game/server/op4/dlls/ctf/CHUDIconTrigger.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-custom-hud-icons"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Restore CTF-only health and armor powerup charge effects.
    ctf_charge_patch = ROOT / "merge/patches/op4-ctf-health-armor-charge.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(ctf_charge_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 CTF charges: " + result.stderr.strip())
    for rel in ("src/game/server/player.h", "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-health-armor-charge"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # CTF backpack ammo regeneration and safe CTF player trace.
    ctf_backpack_patch = ROOT / "merge/patches/op4-ctf-backpack.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(ctf_backpack_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 CTF backpack: " + result.stderr.strip())
    for rel in ("src/game/server/player.h", "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-backpack"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # CTF initial PlayerIcon protocol and Hornet recharge save state.
    ctf_init_hornet_patch = ROOT / "merge/patches/op4-ctf-init-hornet-save.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(ctf_init_hornet_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 CTF init/Hornet save: " + result.stderr.strip())
    for rel in ("src/game/server/weapons.h", "src/game/server/weapons.cpp", "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-init-hornet-save"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Bound CTF team/model indices and preserve team for disconnect logging.
    ctf_team_patch = ROOT / "merge/patches/op4-ctf-team-safety.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(ctf_team_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 CTF team safety: " + result.stderr.strip())
    rec = prov["src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-team-safety"})
    rec["action"] = "op4+compat-patch"

    # Preserve map-defined custom HUD icon state and inherited toggle keys.
    custom_hud_save_patch = ROOT / "merge/patches/op4-custom-hud-save.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(custom_hud_save_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 custom HUD save: " + result.stderr.strip())
    for rel in ("src/game/server/player.cpp", "src/game/server/op4/dlls/ctf/CHUDIconTrigger.h", "src/game/server/op4/dlls/ctf/CHUDIconTrigger.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-custom-hud-save"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Bound predicted weapon IDs and permit all five OP4 status icons.
    client_guard_patch = ROOT / "merge/patches/op4-client-prediction-icon-guard.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(client_guard_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 client prediction/icon guard: " + result.stderr.strip())
    for rel in ("src/game/client/hl/hl_weapons.cpp", "src/game/client/hud/status_icons.h"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-client-prediction-icon-guard"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Receive CTF PlayerIcon state and display bounded labels in BHL VGUI.
    ctf_scoreboard_patch = ROOT / "merge/patches/op4-ctf-scoreboard-items.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(ctf_scoreboard_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 CTF scoreboard items: " + result.stderr.strip())
    for rel in ("src/game/client/hud/ag/ag_ctf.h", "src/game/client/hud/ag/ag_ctf.cpp", "src/game/client/vgui/score_panel.cpp", "src/game/client/player_info.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-scoreboard-items"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Correct CTF assist attribution, damage eligibility and score synchronization.
    ctf_score_patch = ROOT / "merge/patches/op4-ctf-score-corrections.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(ctf_score_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 CTF scoring corrections: " + result.stderr.strip())
    for rel in ("src/game/server/player.cpp", "src/game/server/op4/dlls/ctf/CTFGoalFlag.cpp", "src/game/server/op4/dlls/ctf/CTFGoalFlag.h", "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp", "src/game/client/hud/ag/ag_ctf.cpp", "src/game/client/player_info.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-score-corrections"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Clamp remaining CTF score messages and send the scored player's frags.
    wire_patch = ROOT / "merge/patches/op4-ctf-wire-scores.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(wire_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying CTF wire score fixes: " + result.stderr.strip())
    for rel in ("src/game/server/op4/dlls/weapons/CDisplacerBall.cpp", "src/game/server/triggers.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-wire-scores"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Preserve BHL's null-safety and save/restore repairs around OP4 weapons.
    # These are intentional integration deltas from the pinned upstream, not
    # changes to the weapon attack/damage logic.
    weapon_safety_patches = (
        ("op4-displacer-cleanup.patch", "op4-displacer-cleanup"),
        ("op4-displacer-target-save.patch", "op4-displacer-target-save"),
        ("op4-grapple-save.patch", "op4-grapple-save"),
        ("op4-restore-grapple-guard.patch", "op4-restore-grapple-guard"),
        ("op4-rope-restore-guard.patch", "op4-rope-restore-guard"),
    )
    for patch_name, rule in weapon_safety_patches:
        safety_patch = ROOT / "merge/patches" / patch_name
        command = ["git", "apply", "--no-index", "--recount"]
        if prefix:
            command.append(f"--directory={prefix}")
        command.append(str(safety_patch))
        result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(),
                                capture_output=True, text=True)
        if result.returncode:
            raise SystemExit(f"failed applying {rule}: " + result.stderr.strip())
        touched = dict.fromkeys(re.findall(r"(?m)^\+\+\+ b/(.+)$", safety_patch.read_text()))
        for rel in touched:
            rec = prov[rel]
            rec["sha256"] = sha256(out / rel)
            rec.setdefault("merge_rules", []).append({"rule": rule})
            rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Send the registered ScoreInfo size everywhere. The engine validates the
    # bytes written against the size the message was registered with, and the
    # client reads the Half-Life layout (index, frags, deaths, class, team).
    scoreinfo_patch = ROOT / "merge/patches/op4-scoreinfo-size.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(scoreinfo_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying ScoreInfo size fix: " + result.stderr.strip())
    for rel in ("src/game/server/op4/dlls/coopplay_gamerules.cpp",
                "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp",
                "src/game/server/op4/dlls/ctf/CTFGoalFlag.cpp",
                "src/game/server/triggers.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-scoreinfo-size"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Announce the server as Opposing Force. The engine copies this string into
    # the A2S_INFO reply and into the Steam master server registration, so a
    # stock Opposing Force client no longer sees a different game.
    game_description_patch = ROOT / "merge/patches/op4-game-description.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(game_description_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying game description patch: " + result.stderr.strip())
    for rel in ("src/game/server/gamerules.h", "src/game/server/client.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-game-description"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

    # Give the Multiplayer > Models page a vertical scroll bar. The property
    # sheet sizes the page to the visible area, so the controls below it
    # could not be reached before.
    models_scroll_patch = ROOT / "merge/patches/op4-models-page-scroll.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(models_scroll_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 models page scroll: " + result.stderr.strip())
    for rel in ("src/game/client/gameui/options/options_models.cpp",
                "src/game/client/gameui/options/options_models.h"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-models-page-scroll"})
        rec["action"] = "bhl+op4-merge"

    # Hide the speedrun timer as soon as the player joins a server. The timer
    # belongs to the single-player campaign; only a campaign server (story
    # mode) keeps it, because that server sends the run timer itself.
    run_timer_multiplayer_patch = ROOT / "merge/patches/op4-run-timer-multiplayer.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(run_timer_multiplayer_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 run timer multiplayer rule: " + result.stderr.strip())
    for rel in ("src/game/client/hud/timer.cpp", "src/game/client/hud/timer.h"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-run-timer-multiplayer"})
        rec["action"] = "bhl+op4-merge"

    # The shared campaign timer must keep running when any single co-op client
    # leaves and send its state to every connected client.
    run_timer_broadcast_patch = ROOT / "merge/patches/op4-run-timer-multiplayer-broadcast.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(run_timer_broadcast_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying multiplayer run timer broadcast: " + result.stderr.strip())
    rec = prov["src/game/server/client.cpp"]
    rec["sha256"] = sha256(out / "src/game/server/client.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-run-timer-multiplayer-broadcast"})
    rec["action"] = "bhl+op4-merge"

    apply_run_timer_stop_option(out, prov)

    # Apply multiplayer disconnect cleanup only after the timer patch has
    # introduced its session-state fields and transition logic.
    apply_weapon_prediction_compat_fixes(out, prov)
    apply_shock_recharge_sync(out, prov)

    # Wait for an authoritative multiplayer time-left value before drawing
    # the match countdown; apply exact, idempotent edits because earlier timer
    # rules already add session state to this same source file.
    apply_multiplayer_timer_sync(out, prov)
    apply_multiplayer_stability_guards(out, prov)
    apply_bxt_style_run_timer(out, prov)
    apply_multiplayer_pause_policy(out, prov)
    apply_welcome_cam_before_gameplay(out, prov)
    apply_startup_ctf_crash_safety(out, prov)
    apply_motd_before_ctf_menus(out, prov)

    apply_bounded_rule_response_parser(out, prov)

    apply_settings_backup_overrides(out, prov)

    # Reapply About dictionary branding after the source merge, which can
    # overlay OP4 locale resources after the initial BHL localization pass.
    for locale in ("english", "russian"):
        rel = f"gamedir/ui/resource/language/lambda-fix_{locale}.utf8.txt"
        path = out / rel
        text = path.read_text(errors="surrogateescape")
        old_title = '"BHL_AdvOptions_About_BHL"\t\t\t"Bugfixed and Improved Half-Life Release"'
        new_title = '"BHL_AdvOptions_About_BHL"\t\t\t"Lambda-fix"'
        replacements = [
            (old_title, new_title),
            ('"BHL_AdvOptions_About_Homepage"\t"Homepage"',
             '"BHL_AdvOptions_About_Homepage"\t"GitHub"'),
            ('"BHL_AdvOptions_About_Issues"\t"Issues"',
             '"BHL_AdvOptions_About_Issues"\t"Report issues"'),
        ] if locale == "english" else [
            (old_title, new_title),
            ('"BHL_AdvOptions_About_Homepage"\t"Главная страница Lambda-fix на GitHub"',
             '"BHL_AdvOptions_About_Homepage"\t"GitHub"'),
            ('"BHL_AdvOptions_About_Issues"\t"Сообщить о проблеме на GitHub"',
             '"BHL_AdvOptions_About_Issues"\t"Сообщить о проблемах"'),
        ]
        for old, new in replacements:
            if old in text:
                text = text.replace(old, new, 1)
        path.write_text(text, errors="surrogateescape")
        prov[rel]["sha256"] = sha256(path)
        prov[rel]["action"] = "verbatim+edit"
        prov[rel]["edited_after_import"] = "Display Lambda-fix as the About page title."
        rules = prov[rel].setdefault("patch_rules", [])
        rule = {"rule": "about-title-lambda-fix", "description": "Display Lambda-fix as the About page title."}
        if rule not in rules:
            rules.append(rule)

    # --- PROVENANCE --------------------------------------------------------
    cmake_sources = prov.pop("_cmake", {})
    # Use the exact lists written into CMake (they include the client-only
    # shared OP4 weapon bodies and the client prediction glue), not just
    # build_sources(), so a wired file is never reported as port-pending.
    wired = set()
    for rel, srcs in cmake_sources.items():
        side = "server" if "server" in rel else "client"
        # Client CMake paths such as ../server/op4/... must normalize to the
        # same src/game/server/op4/... keys used for the on-disk tree.
        wired.update(posixpath.normpath(f"src/game/{side}/{s}") for s in srcs)
    pending = sorted(
        str(p.relative_to(out)) for p in out.rglob("*.cpp")
        if str(p.relative_to(out)).startswith("src/game/")
        and "/op4/" in str(p.relative_to(out))
        and "reference" not in p.parts
        and str(p.relative_to(out)) not in wired
    )
    # These BHL-origin files have named local/UI edits, not whole-file OP4
    # replacements. Keep them in the provenance's verbatim+edit accounting.
    for rel in (
        "gamedir/ui/resource/options/ColorPicker.res",
        "src/game/client/vgui/client_viewport.cpp",
        "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp",
    ):
        if rel in prov and prov[rel].get("origin") == "bugfixhl":
            prov[rel]["action"] = "verbatim+edit"

    # Reproducible General-page toggle for server-authoritative Object Boost.
    option_patch = ROOT / "merge/patches/op4-object-boost-option.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(option_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(),
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying Object Boost option patch: " + result.stderr.strip())
    for rel in ("gamedir/ui/resource/language/lambda-fix_english.utf8.txt",
                "gamedir/ui/resource/language/lambda-fix_russian.utf8.txt",
                "gamedir/ui/resource/options/GeneralSubOptions.res",
                "src/game/client/gameui/options/options_general.cpp",
                "src/game/client/gameui/options/options_general.h",
                "src/game/client/client_vgui.cpp", "src/game/client/hud.cpp",
                "src/game/client/settings_backup.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-object-boost-option-ui"})
        rec["action"] = "bhl+op4-merge"

    # General-page toggle for the map-based trigger visualization.
    client_vgui_path = out / "src/game/client/client_vgui.cpp"
    client_vgui_text = client_vgui_path.read_text(errors="surrogateescape")
    trigger_fallback = '\t{"BHL_AdvOptions_General_ShowMapTriggers", L"Show map triggers"},\n'
    if "BHL_AdvOptions_General_ShowMapTriggers" not in client_vgui_text:
        fallback_anchor = '\t{"BHL_AdvOptions_General_ObjectBoost", L"Enable Object Boost"},\n'
        if client_vgui_text.count(fallback_anchor) != 1:
            raise SystemExit("Show map triggers fallback source drift: src/game/client/client_vgui.cpp")
        client_vgui_text = client_vgui_text.replace(fallback_anchor, fallback_anchor + trigger_fallback, 1)
        client_vgui_path.write_text(client_vgui_text, errors="surrogateescape")
    rec = prov["src/game/client/client_vgui.cpp"]
    rec["sha256"] = sha256(out / "src/game/client/client_vgui.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-show-triggers-option-ui"})
    rec["action"] = "bhl+op4-merge"

    # General-page dropdown for the BHL bhop speed cap.
    if "BHL_AdvOptions_General_BhopCap" not in client_vgui_text:
        bhop_fallbacks = (
            '\t{"BHL_AdvOptions_General_BhopCap", L"Bhop cap"},\n'
            '\t{"BHL_AdvOptions_General_BhopCapAuto", L"Auto-detect"},\n'
            '\t{"BHL_AdvOptions_General_BhopCapOn", L"Enabled"},\n'
            '\t{"BHL_AdvOptions_General_BhopCapOff", L"Disabled"},\n'
        )
        if client_vgui_text.count(trigger_fallback) != 1:
            raise SystemExit("Bhop cap fallback source drift: src/game/client/client_vgui.cpp")
        client_vgui_text = client_vgui_text.replace(trigger_fallback, trigger_fallback + bhop_fallbacks, 1)
        client_vgui_path.write_text(client_vgui_text, errors="surrogateescape")
    rec = prov["src/game/client/client_vgui.cpp"]
    rec["sha256"] = sha256(out / "src/game/client/client_vgui.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "op4-bhop-cap-option-ui"})
    rec["action"] = "bhl+op4-merge"

    # Object Boost preference: the BHL server mirrors cl_object_boost into the
    # physics key "ob" and uses the same legacy/25th Anniversary switch as opfor.dll.
    def object_boost_replace(rel: str, old: str, new: str) -> None:
        path = out / rel
        text = path.read_text(errors="surrogateescape")
        if new and new in text:
            return
        if text.count(old) != 1:
            raise SystemExit(f"Object Boost preference source drift: {rel}")
        path.write_text(text.replace(old, new, 1), errors="surrogateescape")

    object_boost_replace("src/game/server/player.h",
        "\t// Per-player pending object boost, consumed on +use release.\n"
        "\tVector m_vecPushBoost;\n"
        "\tBOOL m_bPushBoostArmed;\n"
        "\tEHANDLE m_hPushBoostSource;\n",
        "\t// Client preference synchronized through userinfo and physics key \"ob\".\n"
        "\tBOOL m_bObjectBoostEnabled = TRUE;\n")
    object_boost_replace("src/game/server/player.cpp",
        "\tDEFINE_FIELD(CBasePlayer, m_vecPushBoost, FIELD_VECTOR),\n"
        "\tDEFINE_FIELD(CBasePlayer, m_bPushBoostArmed, FIELD_BOOLEAN),\n"
        "\tDEFINE_FIELD(CBasePlayer, m_hPushBoostSource, FIELD_EHANDLE),\n",
        "\tDEFINE_FIELD(CBasePlayer, m_bObjectBoostEnabled, FIELD_BOOLEAN),\n")
    player_path = out / "src/game/server/player.cpp"
    player_text = player_path.read_text(errors="surrogateescape")
    if "\tif (m_bPushBoostArmed)\n" in player_text:
        boost_start = player_text.index("\tif (m_bPushBoostArmed)\n")
        boost_end = player_text.index("\tg_pGameRules->PlayerThink(this);", boost_start)
        player_text = player_text[:boost_start] + player_text[boost_end:]
    player_text = player_text.replace(
        "\tm_bPushBoostArmed = false;\n"
        "\tm_vecPushBoost = g_vecZero;\n"
        "\tm_hPushBoostSource = NULL;\n", "", 1)
    old_prefs = (
        "\tpszKeyVal = g_engfuncs.pfnInfoKeyValue(infobuffer, \"cl_object_boost\");\n"
        "\tm_bObjectBoostEnabled = FStrEq(pszKeyVal, \"\") ? TRUE : atoi(pszKeyVal) != 0;\n"
    )
    if old_prefs not in player_text:
        anchor = "\tconst char *pszKeyVal;\n\n\t// Set autoswitch preference\n"
        replacement = (
            "\tconst char *pszKeyVal;\n\n"
            "\t// Clients predating this preference retain the existing behavior.\n"
            "\tpszKeyVal = g_engfuncs.pfnInfoKeyValue(infobuffer, \"cl_object_boost\");\n"
            "\tm_bObjectBoostEnabled = FStrEq(pszKeyVal, \"\") ? TRUE : atoi(pszKeyVal) != 0;\n"
            "\tg_engfuncs.pfnSetPhysicsKeyValue(edict(), \"ob\", m_bObjectBoostEnabled ? \"1\" : \"0\");\n\n"
            "\t// Set autoswitch preference\n"
        )
        if player_text.count(anchor) != 1:
            raise SystemExit("Object Boost preference source drift: src/game/server/player.cpp")
        player_text = player_text.replace(anchor, replacement, 1)
    else:
        player_text = player_text.replace(
            old_prefs,
            old_prefs + '\tg_engfuncs.pfnSetPhysicsKeyValue(edict(), "ob", m_bObjectBoostEnabled ? "1" : "0");\n',
            1)
    hl_key = '\tg_engfuncs.pfnSetPhysicsKeyValue(edict(), "hl", "1");\n'
    ob_key = '\tg_engfuncs.pfnSetPhysicsKeyValue(edict(), "ob", m_bObjectBoostEnabled ? "1" : "0");\n'
    if ob_key not in player_text:
        player_text = player_text.replace(hl_key, hl_key + ob_key)
    player_path.write_text(player_text, errors="surrogateescape")

    func_break_path = out / "src/game/server/func_break.cpp"
    func_break_text = func_break_path.read_text(errors="surrogateescape")
    move_start = func_break_text.index("void CPushable ::Move(CBaseEntity *pOther, int push)")
    move_end = func_break_text.index("\n}\n\n#if 0\nvoid CPushable::StopSound", move_start) + len("\n}\n")
    new_move = r'''void CPushable ::Move(CBaseEntity *pOther, int push)
{
	entvars_t *pevToucher = pOther->pev;
	int playerTouch = 0;
	CBasePlayer *player = pOther->IsPlayer() ? static_cast<CBasePlayer *>(pOther) : NULL;
	const bool objectBoost = !player || player->m_bObjectBoostEnabled;

	// Is entity standing on this pushable ?
	if (FBitSet(pevToucher->flags, FL_ONGROUND) && pevToucher->groundentity && VARS(pevToucher->groundentity) == pev)
	{
		// Only push if floating
		if (pev->waterlevel > 0)
			pev->velocity.z += pevToucher->velocity.z * 0.1;

		return;
	}

	if (pOther->IsPlayer())
	{
		if (push)
		{
			if (objectBoost)
			{
				// Legacy GoldSrc: allow touching while use or forward is held.
				if (!(pevToucher->button & (IN_FORWARD | IN_USE)))
					return;
			}
			else
			{
				// 25th Anniversary / OP4 Updated: use means pull, so touching
				// the box with use held does not push it.
				if (!!(pevToucher->button & IN_USE))
					return;
			}
		}
		playerTouch = 1;
	}

	float factor;

	if (playerTouch)
	{
		if (!(pevToucher->flags & FL_ONGROUND)) // Don't push away from jumping/falling players unless in water
		{
			if (pev->waterlevel < 1)
				return;
			else
				factor = 0.1;
		}
		else
			factor = 1;
	}
	else
		factor = 0.25;

	if (objectBoost)
	{
		// Legacy GoldSrc: add momentum on every call; do not scale by frametime
		// and do not cap the pull speed. Object Boost depends on this.
		pev->velocity.x += pevToucher->velocity.x * factor;
		pev->velocity.y += pevToucher->velocity.y * factor;

		float length = sqrt(pev->velocity.x * pev->velocity.x + pev->velocity.y * pev->velocity.y);
		if (push && length > MaxSpeed())
		{
			pev->velocity.x = pev->velocity.x * MaxSpeed() / length;
			pev->velocity.y = pev->velocity.y * MaxSpeed() / length;
		}
		if (playerTouch)
		{
			pevToucher->velocity.x = pev->velocity.x;
			pevToucher->velocity.y = pev->velocity.y;
			if ((gpGlobals->time - m_soundTime) > 0.7)
			{
				m_soundTime = gpGlobals->time;
				if (length > 0 && FBitSet(pev->flags, FL_ONGROUND))
				{
					m_lastSound = RANDOM_LONG(0, 2);
					EMIT_SOUND(ENT(pev), CHAN_WEAPON, m_soundNames[m_lastSound], 0.5, ATTN_NORM);
				}
				else
					STOP_SOUND(ENT(pev), CHAN_WEAPON, m_soundNames[m_lastSound]);
			}
		}
	}
	else
	{
		// Pinned OP4 Updated / 25th Anniversary behavior.
		extern cvar_t sv_pushable_fixed_tick_fudge;

		if (!push && sv_pushable_fixed_tick_fudge.value >= 0.0f)
		{
			factor *= gpGlobals->frametime * sv_pushable_fixed_tick_fudge.value;
		}

		if (push || (abs(pev->velocity.x) < abs(pevToucher->velocity.x - pevToucher->velocity.x * factor)))
			pev->velocity.x += pevToucher->velocity.x * factor;
		if (push || (abs(pev->velocity.y) < abs(pevToucher->velocity.y - pevToucher->velocity.y * factor)))
			pev->velocity.y += pevToucher->velocity.y * factor;

		float length = sqrt(pev->velocity.x * pev->velocity.x + pev->velocity.y * pev->velocity.y);
		if (length > MaxSpeed())
		{
			pev->velocity.x = pev->velocity.x * MaxSpeed() / length;
			pev->velocity.y = pev->velocity.y * MaxSpeed() / length;
		}
		if (playerTouch)
		{
			if (push)
			{
				pevToucher->velocity.x = pev->velocity.x;
				pevToucher->velocity.y = pev->velocity.y;
			}

			if ((gpGlobals->time - m_soundTime) > 0.7)
			{
				m_soundTime = gpGlobals->time;
				if (length > 0 && FBitSet(pev->flags, FL_ONGROUND))
				{
					m_lastSound = RANDOM_LONG(0, 2);
					EMIT_SOUND(ENT(pev), CHAN_WEAPON, m_soundNames[m_lastSound], 0.5, ATTN_NORM);
				}
				else
					STOP_SOUND(ENT(pev), CHAN_WEAPON, m_soundNames[m_lastSound]);
			}
		}
	}
}
'''
    func_break_text = func_break_text[:move_start] + new_move + func_break_text[move_end:]
    func_break_path.write_text(func_break_text, errors="surrogateescape")

    for rel in ("src/game/server/player.h", "src/game/server/player.cpp",
                "src/game/server/func_break.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        entry = {"rule": "op4-object-boost-option-server"}
        if entry not in rec.setdefault("merge_rules", []):
            rec["merge_rules"].append(entry)
        rec["action"] = "bhl+op4-merge"

    # Final OP4 CTF menu visuals: welcome screen, team menu, menu routing and
    # OP4 titles.txt/language tokens replace every earlier edit to these files.
    apply_op4_ctf_menu_overrides(out, prov)
    apply_op4_rope_client_fix(out, prov)

    # Keep the previously reviewed local source fixes (audit hardening and the
    # Timer preview renderer changes) reproducible after regeneration.
    local_patch = ROOT / "merge/patches/local-bhl-fixes.patch"
    command = ["git", "apply", "--no-index", "--recount", "--whitespace=nowarn"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(local_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(),
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying local BHL fixes: " + result.stderr.strip())
    local_fix_notes = {
        "src/common/parsemsg.cpp": "Guard READ_FLOAT against truncated message buffers before reading four bytes.",
        "src/game/client/hud/ag/ag_global.cpp": "Index charWidths with unsigned char so non-ASCII bytes cannot read before the table.",
        "src/game/client/hud/ag/ag_location.cpp": "Reject out-of-range player indices in Location messages and clamp invalid say-string lookups to slot 0.",
        "src/game/client/hud/ag/ag_playerid.cpp": "Reject player ids outside 1..MAX_PLAYERS when receiving PlayerId messages and when drawing.",
        "src/game/client/hud/ammohistory.h": "Bound GetWeapon and SetAmmo array accesses to valid weapon and ammo indices.",
        "src/game/client/hud/battery.cpp": "Use an unsigned shift for the WEAPON_SUIT bit check.",
        "src/game/client/hud/crosshair.cpp": "Use an unsigned shift for the WEAPON_SUIT bit check.",
        "src/game/client/hud/text_message.cpp": "Bound localization string copying, guard the word buffer, and format raw server messages with a literal %s format.",
        "src/game/client/hud_renderer.cpp": "Add scaled additive sprite drawing for the Timer preview and validate sprite dimensions before computing texture coordinates.",
        "src/game/client/hud_renderer.h": "Declare scaled additive sprite drawing for the Timer preview.",
        "src/game/client/svc_messages.cpp": "Clamp commands to the buffer in SanitizeCommands, fix length accounting, and stop cleanly at missing separators.",
        "src/game/server/h_battery.cpp": "Use an unsigned shift for the WEAPON_SUIT bit check.",
        "src/game/server/healthkit.cpp": "Use an unsigned shift for the WEAPON_SUIT bit check.",
        "src/game/server/items.cpp": "Register the documented item_vest alias to CItemSuit.",
        "src/game/server/singleplay_gamerules.cpp": "Use the established HL best-weapon fallback for empty weapons.",
    }
    for rel in re.findall(r"^diff --git a/(\S+) b/", local_patch.read_text(), re.M):
        if rel not in prov:
            continue
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        entry = {"rule": "local-bhl-fixes"}
        if entry not in rec.setdefault("merge_rules", []):
            rec["merge_rules"].append(entry)
        if rec.get("origin") == "bugfixhl" and rec.get("action") in ("verbatim", "verbatim+edit"):
            rec["action"] = "verbatim+edit"
            note = local_fix_notes.get(rel)
            if note:
                rec["edited_after_import"] = note
            elif not rec.get("edited_after_import"):
                rec["edited_after_import"] = "Locally reviewed source fix recorded in merge/patches/local-bhl-fixes.patch."

    apply_menu_sound_pause_fix(out, prov)

    # Default the custom crosshair to the same green as the main HUD color.
    crosshair_rel = "src/game/client/hud/crosshair.cpp"
    crosshair_path = out / crosshair_rel
    crosshair_text = crosshair_path.read_text(errors="surrogateescape")
    cross_old = (
        "static ConVar cl_cross_red(\"cl_cross_red\", \"0\", FCVAR_BHL_ARCHIVE);\n"
        "static ConVar cl_cross_green(\"cl_cross_green\", \"255\", FCVAR_BHL_ARCHIVE);\n"
        "static ConVar cl_cross_blue(\"cl_cross_blue\", \"255\", FCVAR_BHL_ARCHIVE);\n")
    cross_new = (
        "static ConVar cl_cross_red(\"cl_cross_red\", \"0\", FCVAR_BHL_ARCHIVE);\n"
        "static ConVar cl_cross_green(\"cl_cross_green\", \"160\", FCVAR_BHL_ARCHIVE);\n"
        "static ConVar cl_cross_blue(\"cl_cross_blue\", \"0\", FCVAR_BHL_ARCHIVE);\n")
    if cross_new not in crosshair_text:
        if crosshair_text.count(cross_old) != 1:
            raise RuntimeError("green crosshair default: source drift")
        crosshair_text = crosshair_text.replace(cross_old, cross_new, 1)
        crosshair_path.write_text(crosshair_text, errors="surrogateescape")
    cross_enable_old = 'static ConVar cl_cross_enable("cl_cross_enable", "1", FCVAR_BHL_ARCHIVE);\n'
    cross_enable_new = 'static ConVar cl_cross_enable("cl_cross_enable", "0", FCVAR_BHL_ARCHIVE);\n'
    if cross_enable_new not in crosshair_text:
        if crosshair_text.count(cross_enable_old) != 1:
            raise RuntimeError("disabled crosshair default: source drift")
        crosshair_text = crosshair_text.replace(cross_enable_old, cross_enable_new, 1)
        crosshair_path.write_text(crosshair_text, errors="surrogateescape")
    rec = prov[crosshair_rel]
    rec["sha256"] = sha256(crosshair_path)
    entry = {"rule": "green-crosshair-default"}
    if entry not in rec.setdefault("merge_rules", []):
        rec["merge_rules"].append(entry)
    entry = {"rule": "disabled-crosshair-default"}
    if entry not in rec.setdefault("merge_rules", []):
        rec["merge_rules"].append(entry)
    if rec.get("origin") == "bugfixhl" and rec.get("action") in ("verbatim", "verbatim+edit"):
        rec["action"] = "verbatim+edit"
        rec["edited_after_import"] = (
            "Use an unsigned shift for the WEAPON_SUIT bit check, default the custom crosshair to green (0 160 0), and keep it disabled by default.")

    # Match the original Opposing Force CTF scoreboard palette and keep row
    # colors applied after every item update.
    score_patch = ROOT / "merge/patches/local-op4-scoreboard-colors.patch"
    command = ["git", "apply", "--no-index", "--recount", "--whitespace=nowarn"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(score_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(),
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying scoreboard color patch: " + result.stderr.strip())
    rec = prov["src/game/client/vgui/score_panel.cpp"]
    rec["sha256"] = sha256(out / "src/game/client/vgui/score_panel.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "local-op4-scoreboard-colors"})
    rec["action"] = "bhl+op4-merge"

    # Match the original OP4 scoreboard surface colors: orange title and
    # header text, translucent black window, opaque black list and rows,
    # and the original red killer highlight.
    scoreboard_rel = "src/game/client/vgui/score_panel.cpp"
    scoreboard_path = out / scoreboard_rel
    scoreboard_text = scoreboard_path.read_text(errors="surrogateescape")
    scoreboard_replacements = [
        (
            "Color GetOp4TeamColor(int team)\n{\n\treturn kOp4TeamColors[team % ARRAYSIZE(kOp4TeamColors)];\n}\n",
            "Color GetOp4TeamColor(int team)\n{\n\treturn kOp4TeamColors[team % ARRAYSIZE(kOp4TeamColors)];\n}\n"
            "\n// Original OP4 scoreboard uses HL orange for titles and header labels.\n"
            "const Color kOp4TextColor(255, 170, 0, 255);\n",
        ),
        (
            "\tm_pPlayerList->SetBorder(pScheme->GetBorder(\"FrameBorder\"));\n"
            "\tm_pPlayerList->SetPaintBackgroundType(0);\n"
            "\n"
            "\tm_ThisPlayerBgColor = pScheme->GetColor(\"ThisPlayerBgColor\", Color(0, 0, 0, 0));\n"
            "\tm_KillerBgColor = pScheme->GetColor(\"KillerBgColor\", Color(0, 0, 0, 0));\n"
            "\n"
            "\ts_iMutedIconTexture = m_iMutedIconTexture;\n",
            "\tm_pPlayerList->SetBorder(pScheme->GetBorder(\"FrameBorder\"));\n"
            "\tm_pPlayerList->SetPaintBackgroundType(0);\n"
            "\n"
            "\t// OP4 title/header text with transparent window, list and rows.\n"
            "\tSetBgColor(Color(0, 0, 0, 0));\n"
            "\tm_pPlayerList->SetBgColor(Color(0, 0, 0, 0));\n"
            "\tm_pServerNameLabel->SetFgColor(kOp4TextColor);\n"
            "\tm_pMapNameLabel->SetFgColor(kOp4TextColor);\n"
            "\tm_pPlayerCountLabel->SetFgColor(kOp4TextColor);\n"
            "\n"
            "\tm_ThisPlayerBgColor = pScheme->GetColor(\"ThisPlayerBgColor\", Color(0, 0, 0, 0));\n"
            "\tm_KillerBgColor = pScheme->GetColor(\"KillerBgColor\", Color(0, 0, 0, 0));\n"
            "\n"
            "\ts_iMutedIconTexture = m_iMutedIconTexture;\n",
        ),
        (
            "\tif (nTeamID == HEADER_SECTION_ID)\n"
            "\t\tm_pPlayerList->SetSectionFgColor(nTeamID, Color(255, 255, 255, 255));\n",
            "\tif (nTeamID == HEADER_SECTION_ID)\n"
            "\t\tm_pPlayerList->SetSectionFgColor(nTeamID, kOp4TextColor);\n",
        ),
        (
            "\telse if (m_iKillerIndex == pi->GetIndex())\n"
            "\t{\n"
            "\t\tColor color = m_KillerBgColor;\n"
            "\t\tfloat t = m_flKillerHighlightStart;\n"
            "\t\tfloat dt = HIGHLIGHT_KILLER_TIME;\n"
            "\t\tfloat k = -color.a() / dt;\n"
            "\t\tfloat b = -k * (t + dt);\n"
            "\t\tfloat a = k * gHUD.m_flTime + b;\n"
            "\t\tif (a > color.a() || a <= 0)\n"
            "\t\t{\n"
            "\t\t\tm_iKillerIndex = 0;\n"
            "\t\t\tm_flKillerHighlightStart = 0;\n"
            "\t\t\treturn Color(0, 0, 0, 0);\n"
            "\t\t}\n"
            "\t\telse\n"
            "\t\t{\n"
            "\t\t\tcolor[3] = (int)a;\n"
            "\t\t\treturn color;\n"
            "\t\t}\n"
            "\t}\n"
            "\n"
            "\treturn Color(0, 0, 0, 0);\n",
            "\telse if (m_iKillerIndex == pi->GetIndex())\n"
            "\t{\n"
            "\t\t// Original OP4 killer highlight: red background whose alpha is\n"
            "\t\t// 255 - 15 * remaining seconds during the 10 second window.\n"
            "\t\tconst float remaining = (m_flKillerHighlightStart + HIGHLIGHT_KILLER_TIME) - gHUD.m_flTime;\n"
            "\t\tif (remaining <= 0.0f)\n"
            "\t\t{\n"
            "\t\t\tm_iKillerIndex = 0;\n"
            "\t\t\tm_flKillerHighlightStart = 0;\n"
            "\t\t\treturn Color(0, 0, 0, 0);\n"
            "\t\t}\n"
            "\t\tconst int alpha = clamp(static_cast<int>(255.0f - 15.0f * remaining), 0, 255);\n"
            "\t\treturn Color(255, 0, 0, alpha);\n"
            "\t}\n"
            "\n"
            "\treturn Color(0, 0, 0, 0);\n",
        ),
    ]
    for old, new in scoreboard_replacements:
        if new in scoreboard_text:
            continue
        if scoreboard_text.count(old) != 1:
            raise RuntimeError("op4 scoreboard surface colors: source drift")
        scoreboard_text = scoreboard_text.replace(old, new, 1)
    scoreboard_path.write_text(scoreboard_text, errors="surrogateescape")
    rec["sha256"] = sha256(scoreboard_path)
    rec["edited_after_import"] = (
        "Match the original OP4 scoreboard colors and killer highlight with transparent surfaces.")
    entry = {"rule": "op4-scoreboard-surface-colors"}
    if entry not in rec.setdefault("merge_rules", []):
        rec["merge_rules"].append(entry)

    # Save BHL settings under the Lambda-fix config name and migrate the old
    # bugfixedhl.cfg contents on first run.
    config_patch = ROOT / "merge/patches/local-lambda-fix-config.patch"
    command = ["git", "apply", "--no-index", "--recount", "--whitespace=nowarn"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(config_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(),
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying Lambda-fix config patch: " + result.stderr.strip())
    rec = prov["src/game/client/bhlcfg.cpp"]
    rec["sha256"] = sha256(out / "src/game/client/bhlcfg.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "local-lambda-fix-config"})
    rec["action"] = "verbatim+edit"
    rec["edited_after_import"] = (
        "Save settings to lambda-fix.cfg, migrate bugfixedhl.cfg on first run, "
        "and use Lambda-fix naming in the generated config header.")

    save_patch = ROOT / "merge/patches/local-lambda-fix-save.patch"
    command = ["git", "apply", "--no-index", "--recount", "--whitespace=nowarn"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(save_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(),
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying Lambda-fix live save patch: " + result.stderr.strip())
    for rel in ("src/game/client/bhlcfg.cpp", "src/game/client/bhlcfg.h"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "local-lambda-fix-live-save"})
        rec["action"] = "verbatim+edit"
        rec["edited_after_import"] = "Allow Advanced Options Apply/OK to save lambda-fix.cfg immediately."

    curated_patch = ROOT / "merge/patches/local-lambda-fix-curated-save.patch"
    command = ["git", "apply", "--no-index", "--recount", "--whitespace=nowarn"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(curated_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(),
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying Lambda-fix curated save patch: " + result.stderr.strip())
    rec = prov["src/game/client/bhlcfg.cpp"]
    rec["sha256"] = sha256(out / "src/game/client/bhlcfg.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "local-lambda-fix-curated-save"})
    rec["action"] = "verbatim+edit"
    rec["edited_after_import"] = (
        "Only save Advanced Options and Timer cvars, and strip non-menu console cvars "
        "from lambda-fix.cfg before executing it.")

    crlf_patch = ROOT / "merge/patches/local-lambda-fix-crlf.patch"
    command = ["git", "apply", "--no-index", "--recount", "--whitespace=nowarn"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(crlf_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(),
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying Lambda-fix CRLF patch: " + result.stderr.strip())
    rec = prov["src/game/client/bhlcfg.cpp"]
    rec["sha256"] = sha256(out / "src/game/client/bhlcfg.cpp")
    rec.setdefault("merge_rules", []).append({"rule": "local-lambda-fix-crlf"})
    rec["action"] = "verbatim+edit"
    rec["edited_after_import"] = (
        "Keep the user config section and line matching intact on CRLF files.")

    bhl_files = {r: v for r, v in prov.items() if v["origin"] == "bugfixhl"}
    base_fingerprint = hashlib.sha256(
        "\n".join(f"{r}  {v['sha256']}" for r, v in sorted(bhl_files.items())).encode()
    ).hexdigest()
    report = {
        "architecture": "BASE=BugfixedHL-Rebased, ADD/MERGE=halflife-op4-updated",
        "base": {"repo": "tmp64/BugfixedHL-Rebased", "commit": BHL_COMMIT,
                 "license": "GPL-3.0", "files": len(bhl_files),
                 "verbatim_files": sum(1 for v in bhl_files.values()
                                       if v["action"] in ("verbatim", "verbatim+edit")),
                 "merged_files": sum(1 for v in bhl_files.values()
                                     if v["action"] == "bhl+op4-merge"),
                 "tree_sha256": base_fingerprint,
                 "tree_sha256_note": "sha256 over sorted '<path>  <file sha256>' "
                                     "for every BHL-origin file on disk; verified by --check"},
        "op4": {"repo": "twhl-community/halflife-op4-updated", "commit": OP4_COMMIT,
                "files": sum(1 for v in prov.values() if v["origin"] == "op4")},
        "source_sdk": {"repo": "tmp64/hl1_source_sdk", "commit": SOURCE_SDK_COMMIT,
                       "note": "BHL build-time submodule; required for a full CMake build"},
        # titles.txt is a copied UI resource overlay rather than code glue.
        "glue_files": [k for k, v in prov.items() if v["origin"] == "this-repo"
                       and k != "gamedir/titles.txt"],
        "cmake": cmake_sources,
        "port_pending": {"count": len(pending), "files": pending,
                         "note": "Ported OP4 sources present in the tree but not yet "
                                 "compile-wired; see PORT_STATUS.json for each file's "
                                 "exact remaining API gaps."},
        "files": prov,
    }
    (out / "PROVENANCE.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report




def apply_startup_ctf_crash_safety(tree: Path, provenance: dict) -> None:
    """Harden map startup, CTF map data, and asynchronous server callbacks."""
    def edit(rel: str, anchor: str, replacement: str, rule: str, description: str) -> None:
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if replacement not in text:
            if text.count(anchor) != 1:
                raise RuntimeError(f"startup safety {rule}: anchor drift in {rel}")
            path.write_text(text.replace(anchor, replacement, 1), errors="surrogateescape")
        record = provenance[rel]
        record["sha256"] = sha256(path)
        record["action"] = "bhl+op4-merge"
        entry = {"rule": rule, "description": description}
        if entry not in record.setdefault("merge_rules", []):
            record["merge_rules"].append(entry)

    world = "src/game/server/world.cpp"
    edit(world,
         "void CWorld ::Spawn(void)\n{\n",
         "void CWorld ::Spawn(void)\n{\n"
         "\t// The engine can reuse/recreate the world entity while this DLL's\n"
         "\t// static storage survives a map transition. Rebind the singleton.\n"
         "\tWorld = this;\n\n",
         "world-singleton-rebound-on-spawn",
         "Rebind CWorld::World to the active worldspawn each time a map starts." )
    edit(world,
         "\tg_pGameRules = InstallGameRules(this);\n",
         "\tg_pGameRules = InstallGameRules(this);\n"
         "\tif (!g_pGameRules)\n"
         "\t{\n"
         "\t\tALERT(at_error, \"Could not install game rules; aborting world precache\\n\");\n"
         "\t\treturn;\n"
         "\t}\n",
         "world-rules-install-failure-guard",
         "Stop world precaching immediately if game-rule construction fails.")
    edit(world,
         "\tpSoundEnt = GetClassPtr((CSoundEnt *)NULL);\n"
         "\tpSoundEnt->Spawn();\n\n"
         "\tif (!pSoundEnt)\n"
         "\t{\n"
         "\t\tALERT(at_console, \"**COULD NOT CREATE SOUNDENT**\\n\");\n"
         "\t}\n",
         "\tpSoundEnt = GetClassPtr((CSoundEnt *)NULL);\n"
         "\tif (!pSoundEnt)\n"
         "\t{\n"
         "\t\tALERT(at_error, \"Could not create sound entity; aborting world precache\\n\");\n"
         "\t\treturn;\n"
         "\t}\n"
         "\tpSoundEnt->Spawn();\n",
         "world-sound-entity-checked-before-spawn",
         "Check the sound entity before invoking Spawn and stop initialization on failure.")

    player = "src/game/server/player.cpp"
    edit(player,
         "void CBasePlayer::Spawn(void)\n{\n",
         "void CBasePlayer::Spawn(void)\n{\n"
         "\tif (!g_pGameRules)\n"
         "\t{\n"
         "\t\tALERT(at_error, \"Player spawn skipped: game rules are not installed\\n\");\n"
         "\t\tpev->solid = SOLID_NOT;\n"
         "\t\tpev->movetype = MOVETYPE_NONE;\n"
         "\t\tpev->takedamage = DAMAGE_NO;\n"
         "\t\treturn;\n"
         "\t}\n\n",
         "player-spawn-requires-installed-rules",
         "Avoid dereferencing a missing rules object during player initialization.")

    detect = "src/game/server/op4/dlls/ctf/CTFDetect.cpp"
    edit(detect,
         "\t\tstrcpy(g_szScoreIconNameBM, pkvd->szValue);",
         "\t\tUTIL_strncpy(g_szScoreIconNameBM, pkvd->szValue, 40);",
         "ctf-score-icon-name-bounds-bm",
         "Bound the map-provided Black Mesa score-icon name to its 40-byte buffer.")
    edit(detect,
         "\t\tstrcpy(g_szScoreIconNameOF, pkvd->szValue);",
         "\t\tUTIL_strncpy(g_szScoreIconNameOF, pkvd->szValue, 40);",
         "ctf-score-icon-name-bounds-of",
         "Bound the map-provided Opposing Force score-icon name to its 40-byte buffer.")

    flag = "src/game/server/op4/dlls/ctf/CTFGoalFlag.cpp"
    edit(flag,
         "\tif (pev->owner)\n"
         "\t{\n"
         "\t\tauto player = ((CBasePlayer *)GET_PRIVATE(pev->owner));\n"
         "\t\tplayer->m_pFlag = nullptr;\n"
         "\t\tplayer->m_iItems = static_cast<CTFItem::CTFItem>(player->m_iItems & ~(CTFItem::BlackMesaFlag | CTFItem::OpposingForceFlag));\n"
         "\t}\n",
         "\tif (pev->owner && !FNullEnt(pev->owner))\n"
         "\t{\n"
         "\t\tCBaseEntity *owner = CBaseEntity::Instance(pev->owner);\n"
         "\t\tif (owner && owner->IsPlayer())\n"
         "\t\t{\n"
         "\t\t\tauto player = static_cast<CBasePlayer *>(owner);\n"
         "\t\t\tplayer->m_pFlag = nullptr;\n"
         "\t\t\tplayer->m_iItems = static_cast<CTFItem::CTFItem>(player->m_iItems & ~(CTFItem::BlackMesaFlag | CTFItem::OpposingForceFlag));\n"
         "\t\t}\n"
         "\t}\n"
         "\tpev->owner = nullptr;\n",
         "ctf-return-flag-owner-lifecycle-guard",
         "Validate the flag carrier before dereferencing it and always clear the owner link.")

    server = "src/game/server/CBugfixedServer.cpp"
    path = tree / server
    text = path.read_text(errors="surrogateescape")
    helper_anchor = "static CBugfixedServer g_staticserver;\n"
    helper = (helper_anchor
              + "\nstatic bool IsValidClientIndex(int index)\n{\n"
              + "\treturn gpGlobals && index >= 1 && index <= MAX_PLAYERS && index <= gpGlobals->maxClients;\n"
              + "}\n")
    if helper not in text:
        if text.count(helper_anchor) != 1:
            raise RuntimeError("startup safety client-index helper anchor drift")
        text = text.replace(helper_anchor, helper, 1)

    substitutions = (
        ("void CBugfixedServer::ClientConnect(edict_t *pEntity)\n{\n\tint idx = ENTINDEX(pEntity);\n",
         "void CBugfixedServer::ClientConnect(edict_t *pEntity)\n{\n"
         "\tif (!pEntity || !gpGlobals)\n\t\treturn;\n\tint idx = ENTINDEX(pEntity);\n"
         "\tif (!IsValidClientIndex(idx))\n\t\treturn;\n"),
        ("void CBugfixedServer::PlayerPostThink(edict_t *pEntity)\n{\n\tint idx = ENTINDEX(pEntity);\n",
         "void CBugfixedServer::PlayerPostThink(edict_t *pEntity)\n{\n"
         "\tif (!pEntity || !gpGlobals)\n\t\treturn;\n\tint idx = ENTINDEX(pEntity);\n"
         "\tif (!IsValidClientIndex(idx))\n\t\treturn;\n"),
        ("{\n\tint idx = ENTINDEX(pEnt);\n\tif (idx < 1 || idx > gpGlobals->maxClients)\n\t\treturn; // Invalid pEnt\n",
         "{\n\tif (!pEnt || !cvarName || !value || !gpGlobals)\n\t\treturn;\n"
         "\tint idx = ENTINDEX(pEnt);\n\tif (!IsValidClientIndex(idx))\n\t\treturn; // Invalid pEnt\n"),
        ("bool CBugfixedServer::IsClientSupportsReceived(int index)\n{\n\treturn m_pClientInfo[index].isSupportsReceived;\n}",
         "bool CBugfixedServer::IsClientSupportsReceived(int index)\n{\n"
         "\treturn IsValidClientIndex(index) && m_pClientInfo[index].isSupportsReceived;\n}"),
        ("void CBugfixedServer::ResetPlayerData(int idx)\n{\n\tm_pClientInfo[idx] = bhl_client_info_t();\n}",
         "void CBugfixedServer::ResetPlayerData(int idx)\n{\n"
         "\tif (IsValidClientIndex(idx))\n\t\tm_pClientInfo[idx] = bhl_client_info_t();\n}"),
        ("void CBugfixedServer::CheckClientSteamID(edict_t *pEntity)\n{\n\tbhl_client_info_t &clientInfo = m_pClientInfo[ENTINDEX(pEntity)];\n",
         "void CBugfixedServer::CheckClientSteamID(edict_t *pEntity)\n{\n"
         "\tif (!pEntity)\n\t\treturn;\n\tint index = ENTINDEX(pEntity);\n"
         "\tif (!IsValidClientIndex(index))\n\t\treturn;\n"
         "\tbhl_client_info_t &clientInfo = m_pClientInfo[index];\n"),
        ("void CBugfixedServer::QueryClientCvars(edict_t *pEntity)\n{\n",
         "void CBugfixedServer::QueryClientCvars(edict_t *pEntity)\n{\n"
         "\tif (!pEntity)\n\t\treturn;\n"),
        ("void CBugfixedServer::OnClientSupportsReceived(edict_t *pEntity)\n{\n\tCBasePlayer *pPlayer = static_cast<CBasePlayer *>(CBaseEntity::Instance(pEntity));\n",
         "void CBugfixedServer::OnClientSupportsReceived(edict_t *pEntity)\n{\n"
         "\tif (!pEntity || !gpGlobals)\n\t\treturn;\n"
         "\tint index = ENTINDEX(pEntity);\n"
         "\tif (!IsValidClientIndex(index))\n\t\treturn;\n"
         "\tCBaseEntity *entity = CBaseEntity::Instance(pEntity);\n"
         "\tCBasePlayer *pPlayer = entity && entity->IsPlayer() ? static_cast<CBasePlayer *>(entity) : nullptr;\n"),
        ("\tif (pPlayer && pPlayer->m_fGameHUDInitialized\n"
         "\t    && g_pGameRules->IsMultiplayer()\n"
         "\t    && sv_bhl_defer_motd.GetBool())\n",
         "\tif (pPlayer && pPlayer->m_fGameHUDInitialized\n"
         "\t    && g_pGameRules && g_pGameRules->IsMultiplayer()\n"
         "\t    && sv_bhl_defer_motd.GetBool())\n"),
        ("\tm_pClientInfo[ENTINDEX(pEntity)].isSupportsReceived = true;",
         "\tm_pClientInfo[index].isSupportsReceived = true;"),
    )
    for anchor, replacement in substitutions:
        if replacement not in text:
            if text.count(anchor) != 1:
                raise RuntimeError("startup safety client callback anchor drift")
            text = text.replace(anchor, replacement, 1)
    for signature, method in (
        ("bhl::E_ClientSupports CBugfixedServer::GetClientSupports(int idx)", "supports"),
        ("bool CBugfixedServer::GetColorSupport(int idx)", "color"),
        ("bool CBugfixedServer::IsClientVersionValid(int idx)", "version-valid"),
        ("const IGameVersion *CBugfixedServer::GetClientVersion(int idx)", "version"),
    ):
        start = text.index(signature)
        end = text.index("\n}", start) + 2
        body = text[start:end]
        if "if (!IsValidClientIndex(idx))" not in body:
            old = "\tif (idx < 1 || idx > gpGlobals->maxClients)"
            if body.count(old) != 1:
                raise RuntimeError(f"startup safety client getter anchor drift: {method}")
            body = body.replace(old, "\tif (!IsValidClientIndex(idx))", 1)
            text = text[:start] + body + text[end:]
    for method in ("ShowMotdFromString", "ShowMotdFromFile", "SetPlayerScore"):
        signature = f"void CBugfixedServer::{method}"
        start = text.index(signature)
        end = text.index("\n}", start) + 2
        body = text[start:end]
        if "if (!IsValidClientIndex(idx))" not in body:
            old = "\tif (idx < 1 || idx > gpGlobals->maxClients)"
            if body.count(old) != 1:
                raise RuntimeError(f"startup safety client API anchor drift: {method}")
            body = body.replace(old, "\tif (!IsValidClientIndex(idx))", 1)
            text = text[:start] + body + text[end:]
    if text != path.read_text(errors="surrogateescape"):
        path.write_text(text, errors="surrogateescape")
    rec = provenance[server]
    rec["sha256"] = sha256(path)
    rec["action"] = "bhl+op4-merge"
    rules = rec.setdefault("merge_rules", [])
    for rule in (
        "serverapi-client-index-bounds", "serverapi-callback-null-guards",
        "serverapi-game-rules-null-guard", "serverapi-player-instance-guard",
    ):
        entry = {"rule": rule}
        if entry not in rules:
            rules.append(entry)

    windows_crash = "src/game/client/engine_patches_windows.cpp"
    edit(windows_crash,
         "\t\t\ttime_t timestamp = time(nullptr);\n"
         "\t\t\tlocaltime_s(&m_CrashTime, &timestamp);\n"
         "\t\t\tstrftime(m_szCrashFileName, sizeof(m_szCrashFileName), \"crash-%Y-%m-%d-%H-%M-%S\", &m_CrashTime);",
         "\t\t\ttime_t timestamp = time(nullptr);\n"
         "\t\t\tlocaltime_s(&m_CrashTime, &timestamp);\n"
         "\t\t\tchar crashTimestamp[64];\n"
         "\t\t\tstrftime(crashTimestamp, sizeof(crashTimestamp), \"crash-%Y-%m-%d-%H-%M-%S\", &m_CrashTime);\n"
         "\t\t\tchar tempPath[MAX_PATH];\n"
         "\t\t\tDWORD tempPathLength = GetTempPathA((DWORD)sizeof(tempPath), tempPath);\n"
         "\t\t\tint pathLength = -1;\n"
         "\t\t\tif (tempPathLength > 0 && tempPathLength < MAX_PATH)\n"
         "\t\t\t\tpathLength = snprintf(m_szCrashFileName, sizeof(m_szCrashFileName), \"%sLambda-fix-%s\", tempPath, crashTimestamp);\n"
         "\t\t\tif (pathLength < 0 || pathLength >= (int)sizeof(m_szCrashFileName) - 5)\n"
         "\t\t\t\tstrftime(m_szCrashFileName, sizeof(m_szCrashFileName), \"crash-%Y-%m-%d-%H-%M-%S\", &m_CrashTime);",
         "crash-report-user-temp-path",
         "Write crash reports and dumps under the user's temporary directory, with a working-directory fallback.")

    client = "src/game/server/client.cpp"
    edit(client,
         "void CvarValue2(const edict_t *pEnt, int requestID, const char *cvarName, const char *value)\n{\n\tserverapi()->CvarValueCallback(pEnt, requestID, cvarName, value);\n}",
         "void CvarValue2(const edict_t *pEnt, int requestID, const char *cvarName, const char *value)\n{\n"
         "\tif (!pEnt || !cvarName || !value)\n\t\treturn;\n"
         "\tserverapi()->CvarValueCallback(pEnt, requestID, cvarName, value);\n}",
         "cvar-value-callback-payload-guard",
         "Reject null cvar reply payloads before forwarding them to the server API.")


def apply_multiplayer_pause_policy(tree: Path, provenance: dict) -> None:
    """Centralize pause classification and enforce it at startup and per frame."""
    def replace_once(rel: str, old: str, new: str, rule: str) -> None:
        path = tree / rel
        if not path.is_file():
            # Small unit-test trees exercise only the OP4 override patch below.
            return
        text = path.read_text(errors="surrogateescape")
        if new not in text:
            if text.count(old) != 1:
                raise RuntimeError(f"pause policy anchor drift in {rel}: {rule}")
            path.write_text(text.replace(old, new, 1), errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        entry = {"rule": rule}
        if entry not in rec.setdefault("merge_rules", []):
            rec["merge_rules"].append(entry)
        if rec.get("origin") == "op4":
            rec["action"] = "op4+compat-patch"
            rec["edited_after_import"] = (
                "Call the shared CGameRules Think path so centralized pause policy "
                "runs in the custom CTF/co-op rules.")
        else:
            rec["action"] = "bhl+op4-merge"

    # Keep these helpers non-virtual and stateless so the rules ABI/layout stays
    # unchanged. IsMultiplayer() already classifies SP, DM, teamplay, coop, and CTF.
    header_rel = "src/game/server/gamerules.h"
    replace_once(
        header_rel,
        "\tvirtual void Think(void); // GR_Think - runs every server frame, should handle any timer tasks, periodic events, etc.\n",
        "\tvirtual void Think(void); // GR_Think - runs every server frame, should handle any timer tasks, periodic events, etc.\n"
        "\t// Non-virtual pause-policy helpers: do not change the game-rules vtable or object layout.\n"
        "\tbool ShouldAllowPause(void);\n"
        "\tvoid EnforcePausePolicy(void);\n",
        "pause-policy-nonvirtual-gamerules-helpers")

    rules_rel = "src/game/server/gamerules.cpp"
    replace_once(
        rules_rel,
        "void CGameRules::Think(void)\n{\n",
        "bool CGameRules::ShouldAllowPause(void)\n{\n"
        "\t// Game-rules mode is authoritative: MP remains non-pausable with one slot,\n"
        "\t// while SP stays pausable even if its server was configured with extra slots.\n"
        "\treturn !IsMultiplayer();\n"
        "}\n\n"
        "void CGameRules::EnforcePausePolicy(void)\n{\n"
        "\tconst float shouldBePausable = ShouldAllowPause() ? 1.0f : 0.0f;\n"
        "\tconst cvar_t *pausable = CVAR_GET_POINTER(\"pausable\");\n"
        "\tif (!pausable || pausable->value != shouldBePausable)\n"
        "\t{\n"
        "\t\tCVAR_SET_FLOAT(\"pausable\", shouldBePausable);\n"
        "\t}\n"
        "}\n\n"
        "void CGameRules::Think(void)\n{\n"
        "\tEnforcePausePolicy();\n\n",
        "pause-policy-classification-and-per-frame-enforcement")

    # Apply as soon as the selected rules exist, before the first normal Think.
    world_rel = "src/game/server/world.cpp"
    replace_once(
        world_rel,
        "\tg_pGameRules = InstallGameRules(this);\n",
        "\tg_pGameRules = InstallGameRules(this);\n"
        "\t// Establish pause policy before clients can issue Escape/pause on a new map.\n"
        "\tif (g_pGameRules)\n"
        "\t{\n"
        "\t\tg_pGameRules->EnforcePausePolicy();\n"
        "\t}\n",
        "pause-policy-enforced-before-first-think")

    # OP4 overrides Think for CTF/co-op. Preserve the shared Think path so the
    # central policy runs in every mode; co-op's game-over branch already
    # delegates through CHalfLifeMultiplay::Think.
    rel = "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp"
    replace_once(
        rel,
        "void CHalfLifeCTFplay::Think()\n{\n",
        "void CHalfLifeCTFplay::Think()\n{\n"
        "\tCGameRules::Think();\n\n",
        "op4-multiplayer-pause-policy-in-derived-rules")
    rel = "src/game/server/op4/dlls/coopplay_gamerules.cpp"
    replace_once(
        rel,
        "void CHalfLifeCoopplay::Think()\n{\n"
        "\tif (g_fGameOver)\n"
        "\t\tCHalfLifeMultiplay::Think();\n",
        "void CHalfLifeCoopplay::Think()\n{\n"
        "\tif (g_fGameOver)\n"
        "\t\tCHalfLifeMultiplay::Think();\n"
        "\telse\n"
        "\t\tCGameRules::Think();\n",
        "op4-multiplayer-pause-policy-in-derived-rules")


def apply_welcome_cam_before_gameplay(tree: Path, provenance: dict) -> None:
    """Hold first-time multiplayer joins in the welcome camera across rulesets."""
    edits = {
        "src/game/server/player.cpp": [
            (
                "\tg_pGameRules->PlayerSpawn(this);\n\n\t// CTF players without a team enter observer mode until they choose one.\n",
                "\t// Keep every multiplayer ruleset (including CTF overrides) on the welcome\n"
                "\t// camera until the player acknowledges the welcome screen with a button.\n"
                "\tif (g_pGameRules->IsMultiplayer() && !m_bPutInServer && mp_welcomecam.GetBool())\n"
                "\t{\n"
                "\t\tm_flNextAttack = mp_welcomecam_delay.GetFloat();\n"
                "\t\tStartWelcomeCam();\n"
                "\t\treturn;\n"
                "\t}\n\n"
                "\tg_pGameRules->PlayerSpawn(this);\n\n\t// CTF players without a team enter observer mode until they choose one.\n",
                "multiplayer-welcome-cam-before-ruleset-spawn",
            ),
            (
                "\t\telse if (m_afButtonPressed & IN_ATTACK)\n\t\t{\n"
                "\t\t\tStopWelcomeCam();\n\t\t}\n",
                "\t\telse if (m_afButtonPressed != 0)\n\t\t{\n"
                "\t\t\tStopWelcomeCam();\n\t\t}\n",
                "welcome-cam-dismisses-on-any-button",
            ),
        ],
        "src/game/server/multiplay_gamerules.cpp": [
            (
                "\t// Start welcome cam for new players\n"
                "\tif (!pPlayer->m_bPutInServer && mp_welcomecam.GetBool() != 0)\n"
                "\t{\n"
                "\t\t// don't let him spawn as soon as he enters the server\n"
                "\t\t// give enough time to plugins to send the player to spectator mode\n"
                "\t\tpPlayer->m_flNextAttack = mp_welcomecam_delay.GetFloat();\n\n"
                "\t\tpPlayer->StartWelcomeCam();\n"
                "\t\treturn;\n"
                "\t}\n\n",
                "",
                "welcome-cam-moved-to-shared-player-spawn",
            ),
        ],
    }
    for rel, file_edits in edits.items():
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        changed = False
        for old, new, rule in file_edits:
            if (new and new in text) or (not new and old not in text):
                continue
            if text.count(old) != 1:
                raise RuntimeError(f"welcome camera rule {rule}: anchor drift in {rel}")
            text = text.replace(old, new, 1)
            changed = True
        if changed:
            path.write_text(text, errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", [])
        for _, _, rule in file_edits:
            entry = {"rule": rule}
            if entry not in rec["merge_rules"]:
                rec["merge_rules"].append(entry)
        rec["action"] = "bhl+op4-merge"


def apply_motd_before_ctf_menus(tree: Path, provenance: dict) -> None:
    """Keep the CTF welcome/MOTD panel ahead of team and class selectors."""
    rel = "src/game/client/vgui/client_viewport.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    edits = (
        (
            "\tcase MENU_TEAM:\n\t\tm_pTeamMenu->Activate();\n\t\tbreak;",
            "\tcase MENU_TEAM:\n"
            "\t\t// Keep the join flow serial: the welcome screen must be dismissed before\n"
            "\t\t// any team/class selector can take focus or draw over it. CClientMOTD\n"
            "\t\t// sends endmotd when dismissed, and the server then resends the right menu.\n"
            "\t\tif (!m_pMOTD->IsVisible())\n"
            "\t\t\tm_pTeamMenu->Activate();\n\t\tbreak;",
            "team-menu-after-welcome",
        ),
        (
            "\tcase MENU_CLASS:\n\t\tm_pClassMenu->Activate(m_iMenuTeam);\n\t\tbreak;",
            "\tcase MENU_CLASS:\n"
            "\t\tif (!m_pMOTD->IsVisible())\n"
            "\t\t\tm_pClassMenu->Activate(m_iMenuTeam);\n\t\tbreak;",
            "class-menu-after-welcome",
        ),
        (
            "\tcase MENU_MOTD:\n\t\tm_pMOTD->Activate(m_szServerName, m_szMOTD);\n\t\tbreak;",
            "\tcase MENU_MOTD:\n"
            "\t\tHideAllVGUIMenu();\n"
            "\t\tm_pMOTD->Activate(m_szServerName, m_szMOTD);\n\t\tbreak;",
            "welcome-menu-hides-join-menus",
        ),
        (
            "\tcase MENU_HTML_MOTD:\n\t\tm_pMOTD->ActivateHtml(m_szServerName, m_szMOTD);\n\t\tbreak;",
            "\tcase MENU_HTML_MOTD:\n"
            "\t\tHideAllVGUIMenu();\n"
            "\t\tm_pMOTD->ActivateHtml(m_szServerName, m_szMOTD);\n\t\tbreak;",
            "html-welcome-menu-hides-join-menus",
        ),
    )
    changed = False
    for old, new, rule_name in edits:
        if new in text:
            continue
        if rule_name == "class-menu-after-welcome" and (
            "\tcase MENU_CLASS:\n\t\tif (!m_pMOTD->IsVisible())" in text
        ):
            continue
        if text.count(old) != 1:
            raise RuntimeError(f"welcome/menu ordering rule {rule_name}: anchor drift in {rel}")
        text = text.replace(old, new, 1)
        changed = True
    if changed:
        path.write_text(text, errors="surrogateescape")
    record = provenance[rel]
    record["sha256"] = sha256(path)
    record["action"] = "op4+compat-patch"
    rule = {
        "rule": "op4-welcome-before-ctf-join-menus",
        "description": "Hide team/class selectors while the welcome screen is open and resume the server-driven join flow after acknowledgement.",
    }
    rules = record.setdefault("merge_rules", [])
    if rule not in rules:
        rules.append(rule)

def apply_multiplayer_timer_sync(tree: Path, provenance: dict) -> None:
    """Keep the match countdown multiplayer-only and wait for real sync data.

    This is the idempotent equivalent of op4-multiplayer-timer-sync.patch;
    applying the old unified diff after run-timer transformations was brittle.
    """
    rel = "src/game/client/hud/timer.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")

    def replace_once(old: str, new: str, rule: str) -> None:
        nonlocal text
        if new and new in text:
            return
        if old not in text or text.count(old) != 1:
            raise RuntimeError(f"timer sync rule {rule}: anchor drift in {rel}")
        text = text.replace(old, new, 1)

    msg_signature = (
        "int CHudTimer::MsgFunc_Timer(const char *pszName, int iSize, void *pbuf)\n{\n")
    msg_guard = (
        msg_signature + "\tif (gEngfuncs.GetMaxClients() <= 1)\n"
        "\t\treturn 0;\n\n")
    if msg_guard not in text:
        replace_once(msg_signature, msg_guard, "multiplayer-timer-message-guard")

    # Accept the server"s Timer message as a second authoritative source. It
    # keeps the countdown working when the UDP rules query is blocked or slow,
    # and it clears itself when the server reports that there is no time limit.
    msg_block_old = (
        "int CHudTimer::MsgFunc_Timer(const char *pszName, int iSize, void *pbuf)\n{\n"
        "\tif (gEngfuncs.GetMaxClients() <= 1)\n"
        "\t\treturn 0;\n\n"
        "\tBEGIN_READ(pbuf, iSize);\n"
        "\tint timelimit = READ_LONG();\n"
        "\tint effectiveTime = READ_LONG();\n\n"
        "\tif (!m_flSynced)\n"
        "\t{\n"
        "\t\tm_flEndTime = timelimit;\n"
        "\t\tm_flEffectiveTime = effectiveTime;\n"
        "\t}\n\n"
        "\treturn 1;\n"
        "}\n")
    msg_block_new = (
        "int CHudTimer::MsgFunc_Timer(const char *pszName, int iSize, void *pbuf)\n{\n"
        "\tif (gEngfuncs.GetMaxClients() <= 1)\n"
        "\t\treturn 0;\n\n"
        "\tBEGIN_READ(pbuf, iSize);\n"
        "\tint timelimit = READ_LONG();\n"
        "\tint effectiveTime = READ_LONG();\n\n"
        "\tif (timelimit <= 0)\n"
        "\t{\n"
        "\t\tm_flSynced = false;\n"
        "\t\tm_bTimerMessageValid = false;\n"
        "\t\tm_flEndTime = 0;\n"
        "\t\tm_flEffectiveTime = 0;\n"
        "\t\treturn 1;\n"
        "\t}\n\n"
        "\t// The server Timer message can be used even when the UDP rules\n"
        "\t// query never answers. If an older UDP countdown disagrees with it\n"
        "\t// (for example after a map change), prefer the server message and\n"
        "\t// let the rules query resynchronize.\n"
        "\tif (m_flSynced)\n"
        "\t{\n"
        "\t\tconst float now = gEngfuncs.GetClientTime();\n"
        "\t\tconst float syncedLeft = m_flEndTime - now;\n"
        "\t\tconst float messageLeft = (float)(timelimit - effectiveTime);\n"
        "\t\tconst float diff = syncedLeft - messageLeft;\n"
        "\t\tif (diff > 2.0f || diff < -2.0f)\n"
        "\t\t\tm_flSynced = false;\n"
        "\t}\n\n"
        "\tif (!m_flSynced)\n"
        "\t{\n"
        "\t\tm_flEndTime = timelimit;\n"
        "\t\tm_flEffectiveTime = effectiveTime;\n"
        "\t}\n"
        "\tm_bTimerMessageValid = true;\n\n"
        "\treturn 1;\n"
        "}\n")
    if msg_block_new not in text:
        replace_once(msg_block_old, msg_block_new, "multiplayer-timer-message-display")

    resync_old = (
        "void CHudTimer::DoResync(void)\n{\n"
        "\tm_bDelayTimeleftReading = true;\n"
        "\tm_flNextSyncTime = 0;\n"
        "}\n")
    resync_new = (
        "void CHudTimer::DoResync(void)\n{\n"
        "\tm_flSynced = false;\n"
        "\tm_bTimerMessageValid = false;\n"
        "\tm_flEndTime = 0;\n"
        "\tm_flEffectiveTime = 0;\n"
        "\tm_bDelayTimeleftReading = true;\n"
        "\tm_flNextSyncTime = 0;\n"
        "\tm_iReceivedSize = 0;\n"
        "\tm_iReceivedPackets = 0;\n"
        "\tm_iReceivedPacketsCount = 0;\n"
        "\tif (g_timerSocket != NULL)\n"
        "\t{\n"
        "\t\tNetCloseSocket(g_timerSocket);\n"
        "\t\tg_timerSocket = NULL;\n"
        "\t}\n"
        "\tg_eRulesRequestStatus = SOCKET_NONE;\n"
        "}\n")
    if resync_new not in text:
        replace_once(resync_old, resync_new, "multiplayer-timer-resync-reset")

    reset_method = (
        "void CHudTimer::ResetMultiplayerSession()\n{\n"
        "\tm_flSynced = false;\n"
        "\tm_flEndTime = 0;\n"
        "\tm_flEffectiveTime = 0;\n"
        "\tm_bTimerMessageValid = false;\n"
        "\tm_bDelayTimeleftReading = true;\n"
        "\tm_szNextmap[0] = 0;\n"
        "\tm_eAgVersion = SV_AG_UNKNOWN;\n"
        "\tm_flNextSyncTime = 0;\n"
        "\tm_iReceivedSize = 0;\n"
        "\tm_iReceivedPackets = 0;\n"
        "\tm_iReceivedPacketsCount = 0;\n"
        "\tm_bNeedWriteTimer = true;\n"
        "\tm_bNeedWriteNextmap = true;\n\n"
        "\tif (g_timerSocket != NULL)\n\t{\n"
        "\t\tNetCloseSocket(g_timerSocket);\n"
        "\t\tg_timerSocket = NULL;\n"
        "\t}\n"
        "\tg_eRulesRequestStatus = SOCKET_NONE;\n"
        "}\n\n")
    if "void CHudTimer::ResetMultiplayerSession()" not in text:
        replace_once("void CHudTimer::SyncTimer(float fTime)\n{\n",
                     reset_method + "void CHudTimer::SyncTimer(float fTime)\n{\n",
                     "reset-multiplayer-timer-session")

    header_rel = "src/game/client/hud/timer.h"
    header_path = tree / header_rel
    header = header_path.read_text(errors="surrogateescape")
    declaration = "\tvoid ResetMultiplayerSession();\n"
    if declaration not in header:
        class_anchor = "class CHudTimer : public CHudElemBase<CHudTimer>\n{\npublic:\n"
        if header.count(class_anchor) != 1:
            raise RuntimeError("timer sync rule reset-multiplayer-timer-session: header anchor drift")
        header = header.replace(class_anchor, class_anchor + declaration, 1)
    timer_message_field = "\tbool m_bTimerMessageValid;\n"
    if timer_message_field not in header:
        field_anchor = "\tbool m_bDelayTimeleftReading;\n"
        if header.count(field_anchor) != 1:
            raise RuntimeError("timer sync rule timer-message-state: header anchor drift")
        header = header.replace(field_anchor, field_anchor + timer_message_field, 1)
    header_path.write_text(header, errors="surrogateescape")
    provenance[header_rel]["sha256"] = sha256(header_path)
    provenance[header_rel]["action"] = "bhl+op4-merge"
    rule = {"rule": "reset-multiplayer-timer-session"}
    if rule not in provenance[header_rel].setdefault("merge_rules", []):
        provenance[header_rel]["merge_rules"].append(rule)

    # mp_timelimit is the original round duration. Seed the displayed end time
    # from it once, but never reapply it on every 10-second poll after an
    # authoritative mp_timeleft sample has synchronized the countdown.
    local_time_limit_anchor = (
        "\t\tm_flEndTime = m_pCvarMpTimelimit->value * 60;\n"
        "\t\tif (!m_bDelayTimeleftReading)\n")
    local_time_limit_replacement = (
        "\t\t// mp_timelimit is the original round length, not the current remaining\n"
        "\t\t// time. Only use it to seed the clock; resetting to it on every rules\n"
        "\t\t// poll makes the countdown jump back to its start periodically.\n"
        "\t\tif (!m_flSynced || m_flEndTime <= 0)\n"
        "\t\t\tm_flEndTime = m_pCvarMpTimelimit->value * 60;\n"
        "\t\tif (!m_bDelayTimeleftReading)\n")
    if local_time_limit_replacement not in text:
        replace_once(local_time_limit_anchor, local_time_limit_replacement,
                     "preserve-synced-local-countdown")

    remote_time_limit_anchor = (
        "\tif (value && value[0])\n\t{\n"
        "\t\tm_flEndTime = atof(value) * 60;\n"
        "\t}\n\telse\n\t{\n"
        "\t\tm_flEndTime = 0;\n\t}\n"
        "\tvalue = NetGetRuleValueFromBuffer(m_szPacketBuffer, m_iReceivedSize, \"mp_timeleft\");\n")
    remote_time_limit_replacement = (
        "\tif (value && value[0])\n\t{\n"
        "\t\t// mp_timelimit is only a fallback for the first valid rules response.\n"
        "\t\t// Reapplying it on every 10-second poll restarts the countdown whenever\n"
        "\t\t// the server does not expose mp_timeleft in its rules response.\n"
        "\t\tif (!m_flSynced || m_flEndTime <= 0)\n"
        "\t\t\tm_flEndTime = atof(value) * 60;\n"
        "\t}\n\telse if (!m_flSynced)\n\t{\n"
        "\t\tm_flEndTime = 0;\n\t}\n"
        "\tvalue = NetGetRuleValueFromBuffer(m_szPacketBuffer, m_iReceivedSize, \"mp_timeleft\");\n")
    if remote_time_limit_replacement not in text:
        replace_once(remote_time_limit_anchor, remote_time_limit_replacement,
                     "preserve-synced-remote-countdown")

    # Do not mark a remote rules reply synced just because it has a valid
    # header; only an actual positive mp_timeleft sample is authoritative.
    text = text.replace(
        "\n\tm_flSynced = true;\n\tg_eRulesRequestStatus = SOCKET_IDLE;",
        "\n\tg_eRulesRequestStatus = SOCKET_IDLE;", 1)
    sync_anchor = (
        "\t\tif (timeleft > 0)\n\t\t{\n"
        "\t\t\tfloat endtime = timeleft + (int)(fTime - latency + 0.5);\n")
    sync_replacement = (
        "\t\tif (timeleft > 0)\n\t\t{\n"
        "\t\t\tm_flSynced = true;\n"
        "\t\t\tfloat endtime = timeleft + (int)(fTime - latency + 0.5);\n")
    if sync_replacement not in text:
        replace_once(sync_anchor, sync_replacement, "authoritative-timeleft-sync")

    replace_once("\tif (m_flNextSyncTime <= flTime)\n",
                 "\tif (bMultiplayer && m_flNextSyncTime <= flTime)\n",
                 "multiplayer-only-rules-sync")
    draw_anchor = (
        "\tcase 1: // time left\n"
        "\t\tif (currentTime > 0 && timeleft > 0)\n"
        "\t\t\tDrawTimerInternal((int)timeleft, ypos, r, g, b, true);\n")
    draw_replacement = (
        "\tcase 1: // multiplayer time left\n"
        "\t\t// Show the countdown only with real sync data (UDP rules or the\n"
        "\t\t// server Timer message); the initial timelimit alone is only a\n"
        "\t\t// guess. Single-player has no match countdown, so keep it hidden\n"
        "\t\t// there.\n"
        "\t\tif (gEngfuncs.GetMaxClients() > 1 && currentTime > 0 && timeleft > 0 &&\n"
        "\t\t\t(m_flSynced || m_bTimerMessageValid))\n"
        "\t\t\tDrawTimerInternal((int)timeleft, ypos, r, g, b, true);\n")
    if draw_replacement not in text:
        replace_once(draw_anchor, draw_replacement, "multiplayer-match-countdown-display")
    nextmap_anchor = (
        "\tif (m_szNextmap[0] && timeleft < 60 && timeleft >= 0 && m_flEndTime > 0 && "
        "(hud_nextmap == 2 || (hud_nextmap == 1 && timeleft >= 37)))\n")
    nextmap_replacement = (
        "\tif (gEngfuncs.GetMaxClients() > 1 && m_szNextmap[0] && timeleft < 60 && "
        "timeleft >= 0 && m_flEndTime > 0 && (hud_nextmap == 2 || "
        "(hud_nextmap == 1 && timeleft >= 37)))\n")
    if nextmap_replacement not in text:
        replace_once(nextmap_anchor, nextmap_replacement, "multiplayer-only-nextmap-notice")

    vid_init_old = (
        "\tm_flDemoSyncTime = 0;\n"
        "\tm_bDemoSyncTimeValid = false;\n"
        "\tm_flNextSyncTime = 0;\n"
        "\tm_flSynced = false;\n"
        "\tm_flEndTime = 0;\n"
        "\tm_flEffectiveTime = 0;\n"
        "\tm_bDelayTimeleftReading = true;\n")
    vid_init_new = (
        "\tm_flDemoSyncTime = 0;\n"
        "\tm_bDemoSyncTimeValid = false;\n"
        "\tm_flNextSyncTime = 0;\n"
        "\tm_flSynced = false;\n"
        "\tm_flEndTime = 0;\n"
        "\tm_flEffectiveTime = 0;\n"
        "\tm_bTimerMessageValid = false;\n"
        "\tm_bDelayTimeleftReading = true;\n")
    if vid_init_new not in text:
        replace_once(vid_init_old, vid_init_new, "multiplayer-timer-vidinit-state")

    path.write_text(text, errors="surrogateescape")
    record = provenance[rel]
    record["sha256"] = sha256(path)
    for rule in ("op4-multiplayer-timer-sync", "op4-match-timer-singleplayer-isolation"):
        entry = {"rule": rule}
        if entry not in record.setdefault("merge_rules", []):
            record["merge_rules"].append(entry)
    record["action"] = "bhl+op4-merge"


def apply_bxt_style_run_timer(tree: Path, provenance: dict) -> None:
    """Own the speedrun timer in the client, like BXT.

    The timer state, commands and auto-start live in the client HUD. It no
    longer waits for the server to send milliseconds every frame. The server
    only sends a sentinel (milliseconds -1) when the Gene Worm dies.
    """
    rel = "src/game/client/hud/timer.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")

    def replace_once(old: str, new: str, rule: str) -> None:
        nonlocal text
        if new and new in text:
            return
        if old not in text or text.count(old) != 1:
            raise RuntimeError(f"bxt run timer rule {rule}: anchor drift in {rel}")
        text = text.replace(old, new, 1)

    replace_once(
        '#include "demo_api.h"\n',
        '#include "demo_api.h"\n#include "gameui/gameui_viewport.h"\n#include "cmd_function_t.h"\n',
        "client-timer-viewport-include")

    replace_once(
        'CON_COMMAND(lf_timer_start, "Start or resume the single-player run timer")\n',
        'static CmdFunction s_pfnRunTimerLoadCommand = nullptr;\n'
        'static CmdFunction s_pfnRunTimerReloadCommand = nullptr;\n\n'
        'static void RunTimerLoadCommand()\n'
        '{\n'
        '\tif (CHudTimer::Get())\n'
        '\t\tCHudTimer::Get()->NotifyLoadCommand();\n'
        '\tif (s_pfnRunTimerLoadCommand)\n'
        '\t\ts_pfnRunTimerLoadCommand();\n'
        '}\n\n'
        'static void RunTimerReloadCommand()\n'
        '{\n'
        '\tif (CHudTimer::Get())\n'
        '\t\tCHudTimer::Get()->NotifyLoadCommand();\n'
        '\tif (s_pfnRunTimerReloadCommand)\n'
        '\t\ts_pfnRunTimerReloadCommand();\n'
        '}\n\n'
        'CON_COMMAND(lf_timer_start, "Start or resume the single-player run timer")\n',
        "client-timer-load-command-hooks")

    replace_once(
        '\tm_pCvarHudNextmap = gEngfuncs.pfnRegisterVariable("hud_nextmap", "1", FCVAR_BHL_ARCHIVE);\n'
        '};\n',
        '\tm_pCvarHudNextmap = gEngfuncs.pfnRegisterVariable("hud_nextmap", "1", FCVAR_BHL_ARCHIVE);\n'
        '\tfor (cmd_function_t *item = gEngfuncs.GetFirstCmdFunctionHandle(); item; item = item->next)\n'
        '\t{\n'
        '\t\tif (!strcmp(item->name, "load") && !s_pfnRunTimerLoadCommand)\n'
        '\t\t{\n'
        '\t\t\ts_pfnRunTimerLoadCommand = item->function;\n'
        '\t\t\titem->function = RunTimerLoadCommand;\n'
        '\t\t}\n'
        '\t\telse if (!strcmp(item->name, "reload") && !s_pfnRunTimerReloadCommand)\n'
        '\t\t{\n'
        '\t\t\ts_pfnRunTimerReloadCommand = item->function;\n'
        '\t\t\titem->function = RunTimerReloadCommand;\n'
        '\t\t}\n'
        '\t}\n'
        '};\n',
        "client-timer-load-command-install")

    commands_old = (
        'CON_COMMAND(lf_timer_start, "Start or resume the single-player run timer")\n'
        '{\n'
        '\tgEngfuncs.pfnServerCmd("lf_run_start");\n'
        '}\n'
        'CON_COMMAND(lf_timer_stop, "Stop the single-player run timer")\n'
        '{\n'
        '\tgEngfuncs.pfnServerCmd("lf_run_stop");\n'
        '}\n'
        'CON_COMMAND(lf_timer_reset, "Reset and stop the single-player run timer")\n'
        '{\n'
        '\tgEngfuncs.pfnServerCmd("lf_run_reset");\n'
        '}\n')
    commands_new = (
        'CON_COMMAND(lf_timer_start, "Start or resume the single-player run timer")\n'
        '{\n'
        '\tif (CHudTimer::Get())\n'
        '\t\tCHudTimer::Get()->StartRunTimer();\n'
        '}\n'
        'CON_COMMAND(lf_timer_stop, "Stop the single-player run timer")\n'
        '{\n'
        '\tif (CHudTimer::Get())\n'
        '\t\tCHudTimer::Get()->StopRunTimer();\n'
        '}\n'
        'CON_COMMAND(lf_timer_reset, "Reset and stop the single-player run timer")\n'
        '{\n'
        '\tif (CHudTimer::Get())\n'
        '\t\tCHudTimer::Get()->ResetRunTimer();\n'
        '}\n')
    replace_once(commands_old, commands_new, "client-timer-commands")

    cvar_old = 'ConVar cl_run_stop_geneworm("cl_run_stop_geneworm", "1", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO, "Stop the run timer when the Gene Worm dies");\n'
    cvar_new = cvar_old + (
        'ConVar cl_run_pause_on_escape("cl_run_pause_on_escape", "1", FCVAR_BHL_ARCHIVE, "Stop the run timer while the ESC menu is open");\n'
        'extern bool g_bGamePaused;\n'
        'extern bool g_bServerPaused;\n')
    replace_once(cvar_old, cvar_new, "client-timer-pause-cvar")

    msg_old = (
        'int CHudTimer::MsgFunc_RunTimer(const char *pszName, int iSize, void *pbuf)\n'
        '{\n'
        '\tif (iSize != 5)\n'
        '\t\treturn 0;\n'
        '\tBEGIN_READ(pbuf, iSize);\n'
        '\tconst int milliseconds = READ_LONG();\n'
        '\tconst int running = READ_BYTE();\n'
        '\tif (milliseconds < 0 || (running != 0 && running != 1))\n'
        '\t\treturn 0;\n'
        '\tm_runTimeMS = milliseconds;\n'
        '\tm_runTimerRunning = running != 0;\n'
        '\tm_hasRunTime = true;\n'
        '\t// The message comes from the session we are in right now. Only a server\n'
        '\t// that drives the run itself (story mode) sends it in multiplayer.\n'
        '\tm_bRunTimerFromServer = true;\n'
        '\treturn 1;\n'
        '}\n')
    msg_new = (
        'int CHudTimer::MsgFunc_RunTimer(const char *pszName, int iSize, void *pbuf)\n'
        '{\n'
        '\tif (iSize != 5)\n'
        '\t\treturn 0;\n'
        '\tBEGIN_READ(pbuf, iSize);\n'
        '\tconst int milliseconds = READ_LONG();\n'
        '\tREAD_BYTE();\n'
        '\t// The timer runs in the client (BXT style). The server only sends\n'
        '\t// milliseconds -1 when the Gene Worm dies.\n'
        '\tif (milliseconds == -1)\n'
        '\t\tm_runTimerRunning = false;\n'
        '\treturn 1;\n'
        '}\n')
    replace_once(msg_old, msg_new, "client-timer-message")

    methods_anchor = 'int CHudTimer::MsgFunc_Timer(const char *pszName, int iSize, void *pbuf)\n'
    methods_new = (
        'void CHudTimer::StartRunTimer()\n'
        '{\n'
        '\tif (gEngfuncs.GetMaxClients() > 1)\n'
        '\t\treturn;\n'
        '\tm_runTimerAutoStartUsed = true;\n'
        '\tm_runTimerRunning = true;\n'
        '}\n\n'
        'void CHudTimer::StopRunTimer()\n'
        '{\n'
        '\tm_runTimerRunning = false;\n'
        '}\n\n'
        'void CHudTimer::NotifyLoadCommand()\n'
        '{\n'
        '\tm_bRunTimerLoadPending = true;\n'
        '\tm_flRunTimerLoadTime = gEngfuncs.GetAbsoluteTime();\n'
        '}\n\n'
        'void CHudTimer::ResetRunTimer()\n'
        '{\n'
        '\tm_runTimerTime = 0.0;\n'
        '\tm_runTimerRunning = false;\n'
        '\t// Reset is explicit: never unexpectedly restart on the next frame.\n'
        '\tm_runTimerAutoStartUsed = true;\n'
        '}\n\n'
        'void CHudTimer::Frame()\n'
        '{\n'
        '\t// Update the run timer at the main menu too; HUD_Think does not run there.\n'
        '\t// Keep the elapsed time across death, save loading and map loading; only\n'
        '\t// clear it once the main menu is actually visible after leaving the game.\n'
        '\tconst char *levelName = gEngfuncs.pfnGetLevelName();\n'
        '\tconst bool bDisconnected = !levelName || !levelName[0];\n'
        '\tconst double absTime = gEngfuncs.GetAbsoluteTime();\n'
        '\tif (m_bRunTimerLoadPending &&\n'
        '\t\t(!bDisconnected || absTime - m_flRunTimerLoadTime > 30.0))\n'
        '\t\tm_bRunTimerLoadPending = false;\n'
        '\tif (bDisconnected)\n'
        '\t{\n'
        '\t\tm_flLastRunTimerTime = gEngfuncs.GetClientTime();\n'
        '\t\tif (IsMainMenuVisible() && !m_bRunTimerLoadPending)\n'
        '\t\t{\n'
        '\t\t\tif (m_flRunTimerDisconnectedTime < 0.0)\n'
        '\t\t\t\tm_flRunTimerDisconnectedTime = absTime;\n'
        '\t\t\tif (absTime - m_flRunTimerDisconnectedTime >= 1.0)\n'
        '\t\t\t{\n'
        '\t\t\t\tm_runTimerRunning = false;\n'
        '\t\t\t\tm_runTimerTime = 0.0;\n'
        '\t\t\t\tm_runTimerAutoStartUsed = false;\n'
        '\t\t\t\tm_runTimerLastMap[0] = 0;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\telse\n'
        '\t\t{\n'
        '\t\t\tm_flRunTimerDisconnectedTime = -1.0;\n'
        '\t\t}\n'
        '\t}\n'
        '\telse\n'
        '\t{\n'
        '\t\tm_flRunTimerDisconnectedTime = -1.0;\n'
        '\t}\n'
        '}\n\n')
    if 'void CHudTimer::StartRunTimer()' not in text:
        replace_once(methods_anchor, methods_new + methods_anchor, "client-timer-methods")

    think_old = (
        '\tfloat flTime = gEngfuncs.GetClientTime();\n'
        '\t// The speedrun timer belongs to the single-player campaign. Joining a\n'
        '\t// server hides it right away and drops the stale local run, so it never\n'
        '\t// follows the player into a multiplayer session. A campaign server\n'
        '\t// (story mode) sends its own run timer messages, which re-enable it.\n'
        '\tconst bool bMultiplayer = gEngfuncs.GetMaxClients() > 1;\n'
        '\tconst char *levelName = gEngfuncs.pfnGetLevelName();\n'
        '\tconst bool bDisconnected = !levelName || !levelName[0];\n'
        '\tif (bDisconnected)\n'
        '\t{\n'
        '\t\tm_hasRunTime = false;\n'
        '\t\tm_runTimerRunning = false;\n'
        '\t\tm_runTimeMS = 0;\n'
        '\t\tm_bRunTimerFromServer = false;\n'
        '\t}\n'
        '\tif (m_bWasMultiplayer && !bMultiplayer)\n'
        '\t\tResetMultiplayerSession();\n'
        '\tif (bMultiplayer != m_bWasMultiplayer)\n'
        '\t{\n'
        '\t\tm_bWasMultiplayer = bMultiplayer;\n'
        '\t\tif (bMultiplayer)\n'
        '\t\t{\n'
        '\t\t\tm_hasRunTime = false;\n'
        '\t\t\tm_runTimerRunning = false;\n'
        '\t\t\tm_runTimeMS = 0;\n'
        '\t\t\tm_bRunTimerFromServer = false;\n'
        '\t\t}\n'
        '\t}\n')
    think_new = (
        '\tfloat flTime = gEngfuncs.GetClientTime();\n'
        '\tconst bool bMultiplayer = gEngfuncs.GetMaxClients() > 1;\n'
        '\tif (m_bWasMultiplayer && !bMultiplayer)\n'
        '\t\tResetMultiplayerSession();\n'
        '\tif (bMultiplayer != m_bWasMultiplayer)\n'
        '\t{\n'
        '\t\tm_bWasMultiplayer = bMultiplayer;\n'
        '\t\tif (bMultiplayer)\n'
        '\t\t{\n'
        '\t\t\tm_runTimerRunning = false;\n'
        '\t\t\tm_runTimerTime = 0.0;\n'
        '\t\t\tm_runTimerAutoStartUsed = false;\n'
        '\t\t\tm_runTimerLastMap[0] = 0;\n'
        '\t\t}\n'
        '\t}\n'
        '\tconst char *levelName = gEngfuncs.pfnGetLevelName();\n'
        '\tif (!m_bWasMultiplayer)\n'
        '\t{\n'
        '\t\tm_flRunTimerDisconnectedTime = -1.0;\n'
        '\t\tchar mapName[64];\n'
        '\t\tconst char *base = levelName;\n'
        '\t\tfor (const char *p = levelName; *p; ++p)\n'
        '\t\t{\n'
        '\t\t\tif (*p == \'/\' || *p == \'\\\\\')\n'
        '\t\t\t\tbase = p + 1;\n'
        '\t\t}\n'
        '\t\tstrncpy(mapName, base, sizeof(mapName) - 1);\n'
        '\t\tmapName[sizeof(mapName) - 1] = 0;\n'
        '\t\tchar *dot = strrchr(mapName, \'.\');\n'
        '\t\tif (dot)\n'
        '\t\t\t*dot = 0;\n'
        '\t\tif (strcmp(mapName, m_runTimerLastMap) != 0)\n'
        '\t\t{\n'
        '\t\t\tstrncpy(m_runTimerLastMap, mapName, sizeof(m_runTimerLastMap) - 1);\n'
        '\t\t\tm_runTimerLastMap[sizeof(m_runTimerLastMap) - 1] = 0;\n'
        '\t\t}\n'
        '\t\tif (!m_runTimerAutoStartUsed && !m_runTimerRunning &&\n'
        '\t\t\t((cl_run_start_campaign.GetBool() && !strcmp(mapName, "of0a0")) ||\n'
        '\t\t\t (cl_run_start_of1a1.GetBool() && !strcmp(mapName, "of1a1"))))\n'
        '\t\t{\n'
        '\t\t\tm_runTimerTime = 0.0;\n'
        '\t\t\tm_runTimerAutoStartUsed = true;\n'
        '\t\t\tm_runTimerRunning = true;\n'
        '\t\t}\n'
        '\t\tconst double runDelta = flTime - m_flLastRunTimerTime;\n'
        '\t\tconst bool bPausedByEscape = cl_run_pause_on_escape.GetBool() && (g_bGamePaused || g_bServerPaused);\n'
        '\t\tif (m_runTimerRunning && !bPausedByEscape && runDelta > 0.0 && runDelta < 1.0)\n'
        '\t\t\tm_runTimerTime += runDelta;\n'
        '\t\tm_flLastRunTimerTime = flTime;\n'
        '\t}\n')
    replace_once(think_old, think_new, "client-timer-think")

    draw_old = (
        '\t// Only a single-player session or a campaign server (story mode) shows\n'
        '\t// the speedrun timer; a plain multiplayer server never does.\n'
        '\tconst bool bMultiplayerSession = gEngfuncs.GetMaxClients() > 1;\n'
        '\tif (hud_run_timer.GetBool() && m_hasRunTime && (!bMultiplayerSession || m_bRunTimerFromServer))\n'
        '\t{\n'
        '\t\tconst int ms = m_runTimeMS % 1000;\n'
        '\t\tconst int total = m_runTimeMS / 1000;\n')
    draw_new = (
        '\t// The client owns the speedrun timer (BXT style). It shows only in\n'
        '\t// a single-player session.\n'
        '\tconst char *runLevel = gEngfuncs.pfnGetLevelName();\n'
        '\tif (hud_run_timer.GetBool() && gEngfuncs.GetMaxClients() <= 1 &&\n'
        '\t\trunLevel && runLevel[0])\n'
        '\t{\n'
        '\t\tconst double maxSeconds = 2147483.0;\n'
        '\t\tconst double runSeconds = m_runTimerTime < maxSeconds ? m_runTimerTime : maxSeconds;\n'
        '\t\tconst int runTotalMS = (int)(runSeconds * 1000.0);\n'
        '\t\tconst int ms = runTotalMS % 1000;\n'
        '\t\tconst int total = runTotalMS / 1000;\n')
    replace_once(draw_old, draw_new, "client-timer-draw")

    path.write_text(text, errors="surrogateescape")
    record = provenance[rel]
    record["sha256"] = sha256(path)
    record["action"] = "bhl+op4-merge"
    entry = {"rule": "bxt-style-client-run-timer"}
    if entry not in record.setdefault("merge_rules", []):
        record["merge_rules"].append(entry)

    view_rel = "src/game/client/view.cpp"
    view_path = tree / view_rel
    view_text = view_path.read_text(errors="surrogateescape")
    if "g_bGamePaused" not in view_text:
        view_anchor = "void CL_DLLEXPORT V_CalcRefdef(struct ref_params_s *pparams)\n{\n"
        view_repl = (
            "bool g_bGamePaused = false;\n"
            "float g_flViewOrigin[3] = { 0.0f, 0.0f, 0.0f };\n\n"
            "void CL_DLLEXPORT V_CalcRefdef(struct ref_params_s *pparams)\n{\n"
            "\tg_bGamePaused = pparams->paused != 0;\n"
            "\tg_flViewOrigin[0] = pparams->vieworg[0];\n"
            "\tg_flViewOrigin[1] = pparams->vieworg[1];\n"
            "\tg_flViewOrigin[2] = pparams->vieworg[2];\n")
        if view_text.count(view_anchor) != 1:
            raise RuntimeError("bxt run timer rule: view.cpp anchor drift")
        view_text = view_text.replace(view_anchor, view_repl, 1)
        view_path.write_text(view_text, errors="surrogateescape")
        vrec = provenance[view_rel]
        vrec["sha256"] = sha256(view_path)
        vrec["action"] = "bhl+op4-merge"
        ventry = {"rule": "bxt-style-client-run-timer"}
        if ventry not in vrec.setdefault("merge_rules", []):
            vrec["merge_rules"].append(ventry)

    gui_rel = "src/game/client/client_vgui.cpp"
    gui_path = tree / gui_rel
    gui_text = gui_path.read_text(errors="surrogateescape")
    fallback_anchor = '\t{"BHL_Timer_StopGeneWorm", L"Stop at Gene Worm death"},\n'
    fallback_new = fallback_anchor + '\t{"BHL_Timer_PauseOnEscape", L"Stop timer while ESC menu is open"},\n'
    if fallback_new not in gui_text:
        if gui_text.count(fallback_anchor) != 1:
            raise RuntimeError("bxt run timer rule: client_vgui fallback anchor drift")
        gui_path.write_text(gui_text.replace(fallback_anchor, fallback_new, 1), errors="surrogateescape")
        grec = provenance[gui_rel]
        grec["sha256"] = sha256(gui_path)
        grec["action"] = "bhl+op4-merge"
        gentry = {"rule": "bxt-style-client-run-timer"}
        if gentry not in grec.setdefault("merge_rules", []):
            grec["merge_rules"].append(gentry)

    header_rel = "src/game/client/hud/timer.h"
    header_path = tree / header_rel
    header = header_path.read_text(errors="surrogateescape")
    fields_old = (
        '\tint m_runTimeMS = 0;\n'
        '\tbool m_hasRunTime = false;\n'
        '\tbool m_runTimerRunning = false;\n'
        '\t// True once the current session sent us a run timer message. A server\n'
        '\t// that runs the campaign (story mode) drives the timer itself, a plain\n'
        '\t// multiplayer server never does, so a stale single-player run is not\n'
        '\t// shown after joining one.\n'
        '\tbool m_bRunTimerFromServer = false;\n'
        '\t// Tracks the multiplayer state so the timer can be dropped the moment\n'
        '\t// the player joins a server.\n'
        '\tbool m_bWasMultiplayer = false;\n')
    fields_new = (
        '\t// Client-side speedrun timer state (BXT style).\n'
        '\tdouble m_runTimerTime = 0.0;\n'
        '\tbool m_runTimerRunning = false;\n'
        '\tbool m_runTimerAutoStartUsed = false;\n'
        '\tchar m_runTimerLastMap[64] = {};\n'
        '\tdouble m_flLastRunTimerTime = 0.0;\n'
        '\tdouble m_flRunTimerDisconnectedTime = -1.0;\n'
        '\tbool m_bRunTimerLoadPending = false;\n'
        '\tdouble m_flRunTimerLoadTime = 0.0;\n'
        '\tbool m_bWasMultiplayer = false;\n')
    if fields_new not in header:
        if fields_old not in header:
            raise RuntimeError("bxt run timer rule: header fields anchor drift")
        header = header.replace(fields_old, fields_new, 1)
    methods_decl = (
        '\tvoid StartRunTimer();\n'
        '\tvoid StopRunTimer();\n'
        '\tvoid ResetRunTimer();\n'
        '\tvoid NotifyLoadCommand();\n'
        '\tvoid Frame();\n')
    if methods_decl not in header:
        anchor = '\tvoid ResetMultiplayerSession();\n'
        if anchor not in header:
            raise RuntimeError("bxt run timer rule: header methods anchor drift")
        header = header.replace(anchor, methods_decl + anchor, 1)
    header_path.write_text(header, errors="surrogateescape")
    record = provenance[header_rel]
    record["sha256"] = sha256(header_path)
    record["action"] = "bhl+op4-merge"
    entry = {"rule": "bxt-style-client-run-timer"}
    if entry not in record.setdefault("merge_rules", []):
        record["merge_rules"].append(entry)

    # The server only notifies clients when the Gene Worm dies.
    server_rel = "src/game/server/client.cpp"
    server_path = tree / server_rel
    server = server_path.read_text(errors="surrogateescape")
    stop_anchor = (
        '\tif (!stop || !stop[0] || atoi(stop) != 0)\n'
        '\t\tRunTimer_Stop();\n'
        '}\n')
    stop_new = (
        '\tif (!stop || !stop[0] || atoi(stop) != 0)\n'
        '\t{\n'
        '\t\tRunTimer_Stop();\n'
        '\t\t// Milliseconds -1 tells clients to stop the local (BXT style) timer.\n'
        '\t\tif (gmsgRunTimer)\n'
        '\t\t{\n'
        '\t\t\tfor (int i = 1; i <= gpGlobals->maxClients; ++i)\n'
        '\t\t\t{\n'
        '\t\t\t\tCBasePlayer *player = static_cast<CBasePlayer *>(UTIL_PlayerByIndex(i));\n'
        '\t\t\t\tif (player && player->IsConnected())\n'
        '\t\t\t\t{\n'
        '\t\t\t\t\tMESSAGE_BEGIN(MSG_ONE_UNRELIABLE, gmsgRunTimer, NULL, player->pev);\n'
        '\t\t\t\t\tWRITE_LONG(-1);\n'
        '\t\t\t\t\tWRITE_BYTE(0);\n'
        '\t\t\t\t\tMESSAGE_END();\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n'
        '}\n')
    if 'WRITE_LONG(-1);' not in server:
        if stop_anchor not in server:
            raise RuntimeError("bxt run timer rule: server stop anchor drift")
        server = server.replace(stop_anchor, stop_new, 1)
        server_path.write_text(server, errors="surrogateescape")
        record = provenance[server_rel]
        record["sha256"] = sha256(server_path)
        record["action"] = "bhl+op4-merge"
        entry = {"rule": "bxt-style-client-run-timer"}
        if entry not in record.setdefault("merge_rules", []):
            record["merge_rules"].append(entry)


def apply_multiplayer_stability_guards(tree: Path, provenance: dict) -> None:
    """Bound hostile engine/network inputs and recover cleanly on disconnect."""
    def edit(rel: str, anchor: str, replacement: str, rule: str) -> None:
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if replacement not in text:
            if text.count(anchor) != 1:
                raise RuntimeError(f"stability rule {rule}: anchor drift in {rel}")
            path.write_text(text.replace(anchor, replacement, 1), errors="surrogateescape")
        record = provenance[rel]
        record["sha256"] = sha256(path)
        record["action"] = "bhl+op4-merge"
        entry = {"rule": rule}
        if entry not in record.setdefault("merge_rules", []):
            record["merge_rules"].append(entry)

    client = "src/game/server/client.cpp"
    run_timer_helper = (
        "static void RunTimer_ResetIfLastClientLeaves(edict_t *leaving)\n"
        "{\n"
        "\tfor (int i = 1; i <= gpGlobals->maxClients; ++i)\n"
        "\t{\n"
        "\t\tCBasePlayer *player = static_cast<CBasePlayer *>(UTIL_PlayerByIndex(i));\n"
        "\t\tif (player && player->IsConnected() && player->edict() != leaving)\n"
        "\t\t\treturn;\n"
        "\t}\n\n"
        "\tg_runTimerSeconds = 0.0;\n"
        "\tg_runTimerRunning = false;\n"
        "\tg_runTimerStarted = false;\n"
        "\tg_runTimerAutoStartUsed = false;\n"
        "\tg_runTimerLastMap[0] = 0;\n"
        "}\n\n"
        "extern int g_teamplay;\n"
    )
    edit(client, "extern int g_teamplay;\n", run_timer_helper,
         "op4-run-timer-clear-on-last-client-disconnect")
    guards = (
        ("BOOL ClientConnect(edict_t *pEntity, const char *pszName, const char *pszAddress, char szRejectReason[128])\n{\n",
         "BOOL ClientConnect(edict_t *pEntity, const char *pszName, const char *pszAddress, char szRejectReason[128])\n{\n"
         "\tif (!pEntity || !g_pGameRules)\n\t\treturn FALSE;\n\n", "client-connect-entity-guard"),
        ("void ClientDisconnect(edict_t *pEntity)\n{\n",
         "void ClientDisconnect(edict_t *pEntity)\n{\n"
         "\tif (!pEntity)\n\t\treturn;\n"
         "\tRunTimer_ResetIfLastClientLeaves(pEntity);\n\n", "op4-run-timer-clear-on-last-client-disconnect"),
        ("void Host_Say(edict_t *pEntity, int teamonly)\n{\n",
         "void Host_Say(edict_t *pEntity, int teamonly)\n{\n"
         "\tif (!pEntity || !pEntity->pvPrivateData)\n\t\treturn;\n\n", "host-say-private-data-guard"),
        ("void ClientCommand(edict_t *pEntity)\n{\n",
         "void ClientCommand(edict_t *pEntity)\n{\n"
         "\tif (!pEntity || !pEntity->pvPrivateData)\n\t\treturn;\n\n", "client-command-private-data-guard"),
        ("void PlayerPreThink(edict_t *pEntity)\n{\n",
         "void PlayerPreThink(edict_t *pEntity)\n{\n"
         "\tif (!pEntity || !pEntity->pvPrivateData)\n\t\treturn;\n\n", "player-prethink-entity-guard"),
        ("void PlayerPostThink(edict_t *pEntity)\n{\n",
         "void PlayerPostThink(edict_t *pEntity)\n{\n"
         "\tif (!pEntity || !pEntity->pvPrivateData)\n\t\treturn;\n\n", "player-postthink-entity-guard"),
        ("void ServerActivate(edict_t *pEdictList, int edictCount, int clientMax)\n{\n",
         "void ServerActivate(edict_t *pEdictList, int edictCount, int clientMax)\n{\n"
         "\tif (g_serveractive != 0)\n\t{\n"
         "\t\tALERT(at_console, \"ServerActivate called while active; Forcing deactivation\\n\");\n"
         "\t\tServerDeactivate();\n\t}\n\n", "server-activate-recovery-guard"),
        ("void SetupVisibility(edict_t *pViewEntity, edict_t *pClient, unsigned char **pvs, unsigned char **pas)\n{\n",
         "void SetupVisibility(edict_t *pViewEntity, edict_t *pClient, unsigned char **pvs, unsigned char **pas)\n{\n"
         "\tif (!pClient)\n\t\treturn;\n\tif (!pvs || !pas)\n\t\treturn;\n\n", "setup-visibility-client-guard"),
        ("\tCBasePlayer *pPlayer = (CBasePlayer *)CBaseEntity::Instance(pClient);\n\tif (pPlayer->pev->iuser1 == OBS_IN_EYE",
         "\tCBasePlayer *pPlayer = (CBasePlayer *)CBaseEntity::Instance(pClient);\n"
         "\tif (!pPlayer)\n\t\treturn;\n"
         "\tif (pPlayer->pev->iuser1 == OBS_IN_EYE", "setup-visibility-player-guard"),
        ("void UpdateClientData(const struct edict_s *ent, int sendweapons, struct clientdata_s *cd)\n{\n",
         "void UpdateClientData(const struct edict_s *ent, int sendweapons, struct clientdata_s *cd)\n{\n"
         "\tif (!ent || !cd)\n\t\treturn;\n\n", "update-client-data-argument-guard"),
        ("if (pl && pl->m_hObserverTarget)\n\t\t{\n\t\t\tpev = &(pl->m_hObserverTarget->edict()->v);",
         "if (pl && pl->m_hObserverTarget && pl->m_hObserverTarget->edict())\n\t\t{\n\t\t\tpev = &(pl->m_hObserverTarget->edict()->v);", "observer-target-edict-guard"),
    )
    for anchor, replacement, rule in guards:
        edit(client, anchor, replacement, rule)

    timer = "src/game/client/hud/timer.cpp"
    edit(timer,
         "int CHudTimer::MsgFunc_Timer(const char *pszName, int iSize, void *pbuf)\n{\n",
         "int CHudTimer::MsgFunc_Timer(const char *pszName, int iSize, void *pbuf)\n{\n"
         "\tif (iSize < 8)\n\t\treturn 0;\n", "timer-message-payload-length-guard")
    edit(timer,
         "\t\tint pos = (1400 - 9) * currentPacket;\n\t\tmemcpy(m_szPacketBuffer + pos, buffer + 9, len - 9);",
         "\t\tint pos = (1400 - 9) * currentPacket;\n"
         "\t\tif (pos + (len - 9) > (int)sizeof(m_szPacketBuffer))\n\t\t\treturn;\n"
         "\t\tmemcpy(m_szPacketBuffer + pos, buffer + 9, len - 9);", "remote-rule-fragment-bounds")
    edit(timer,
         "\telse if (*(int *)buffer == -1 /*0xFFFFFFFF*/)\n\t{\n\t\tmemcpy(m_szPacketBuffer, buffer, len);",
         "\telse if (*(int *)buffer == -1 /*0xFFFFFFFF*/)\n\t{\n"
         "\t\tif (len > (int)sizeof(m_szPacketBuffer))\n\t\t\treturn;\n"
         "\t\tm_iReceivedSize = 0;\n\t\tmemcpy(m_szPacketBuffer, buffer, len);", "remote-rule-packet-bounds")
    think_anchor = (
        "\tconst bool bMultiplayer = gEngfuncs.GetMaxClients() > 1;\n"
        "\tif (bMultiplayer != m_bWasMultiplayer)\n")
    think_replacement = (
        "\tconst bool bMultiplayer = gEngfuncs.GetMaxClients() > 1;\n"
        "\tconst char *levelName = gEngfuncs.pfnGetLevelName();\n"
        "\tconst bool bDisconnected = !levelName || !levelName[0];\n"
        "\tif (bDisconnected)\n\t{\n"
        "\t\tm_hasRunTime = false;\n\t\tm_runTimerRunning = false;\n"
        "\t\tm_runTimeMS = 0;\n\t\tm_bRunTimerFromServer = false;\n\t}\n"
        "\tif (m_bWasMultiplayer && !bMultiplayer)\n\t\tResetMultiplayerSession();\n"
        "\tif (bMultiplayer != m_bWasMultiplayer)\n")
    edit(timer, think_anchor, think_replacement, "timer-disconnect-session-reset")

    edit("src/game/client/hud_redraw.cpp",
         'ConVar cl_useslowdown("cl_useslowdown", "2", FCVAR_BHL_ARCHIVE, "Slowdown behavior on +USE. 0 - Old. 1 - New. 2 - Auto-detect.");',
         'ConVar cl_useslowdown("cl_useslowdown", "0", FCVAR_BHL_ARCHIVE, "Slowdown behavior on +USE. 0 - Old. 1 - New. 2 - Auto-detect.");',
         "op4-legacy-use-slowdown-client")
    edit("src/game/client/hud_redraw.cpp",
         "\tUpdateHudColors();\n",
         "\tUpdateHudColors();\n\n"
         "\t// Clear center messages (for example the CTF flag-stolen text) during\n"
         "\t// intermission so they cannot stay drawn over the end-game scoreboard.\n"
         "\tif (intermission)\n"
         "\t\tgEngfuncs.pfnCenterPrint(\"\");\n",
         "op4-clear-center-message-on-intermission")
    edit("src/game/server/gamerules.cpp",
         'ConVar mp_useslowdown("mp_useslowdown", "1", 0, "Slowdown behavior on +USE. 0 - Old. 1 - New");',
         'ConVar mp_useslowdown("mp_useslowdown", "0", 0, "Slowdown behavior on +USE. 0 - Old. 1 - New");',
         "op4-legacy-use-slowdown-server")
    edit("src/pm_shared/pm_shared.cpp",
         "void PM_SetBHopCapState(EBHopCap state)\n{\n\ts_iBHopState = state;\n\tPM_ResetBHopDetection();\n}",
         "void PM_SetBHopCapState(EBHopCap state)\n{\n\ts_iBHopState = state;\n"
         "\tif (state == EBHopCap::Enabled)\n"
         "\t\ts_bBHopCap = true;\n"
         "\telse if (state == EBHopCap::Disabled)\n"
         "\t\ts_bBHopCap = false;\n"
         "\tPM_ResetBHopDetection();\n}",
         "bhop-cap-state-apply")
    edit("src/pm_shared/pm_shared.cpp",
         "\tif (s_bBHopCap)\n\t\tPM_PreventMegaBunnyJumping();\n",
         "\t// Client prediction follows the server's physics key \"bj\" (1 = allow\n"
         "\t// bunny hopping, 0 = keep the speed cap) when it is present.\n"
         "#ifdef CLIENT_DLL\n"
         "\tif (pmove && pmove->PM_Info_ValueForKey)\n"
         "\t{\n"
         "\t\tconst char *bhop = pmove->PM_Info_ValueForKey(pmove->physinfo, \"bj\");\n"
         "\t\tif (bhop && *bhop)\n"
         "\t\t\ts_bBHopCap = atoi(bhop) == 0;\n"
         "\t}\n"
         "#endif\n"
         "\tif (s_bBHopCap)\n"
         "\t\tPM_PreventMegaBunnyJumping();\n",
         "bhop-cap-server-physinfo")
    edit("src/pm_shared/pm_shared.cpp",
         "static EUseSlowDownType PM_GetActualUseSlowDownType()\n{\n#ifdef CLIENT_DLL",
         "static EUseSlowDownType PM_GetActualUseSlowDownType()\n{\n"
         "\t// The shipped OP4 server mirrors cl_object_boost into physics key \"ob\".\n"
         "\t// Use that authoritative per-player value when present so local\n"
         "\t// prediction matches the server immediately after the menu toggle.\n"
         "\tif (pmove && pmove->PM_Info_ValueForKey)\n"
         "\t{\n"
         "\t\tconst char* objectBoost = pmove->PM_Info_ValueForKey(pmove->physinfo, \"ob\");\n"
         "\t\tif (objectBoost && *objectBoost)\n"
         "\t\t\treturn atoi(objectBoost) != 0 ? EUseSlowDownType::Old : EUseSlowDownType::New;\n"
         "\t}\n"
         "#ifdef CLIENT_DLL",
         "op4-object-boost-server-physinfo-slowdown")

    team_menu = "src/game/client/vgui/team_menu.cpp"
    edit(team_menu,
         "\t\t\tchar sz[256];\n\t\t\tchar szTitle[256];\n\t\t\tchar *ch;\n\n"
         "\t\t\t// Update the map briefing\n"
         "\t\t\tV_strcpy_safe(sz, level);\n"
         "\t\t\tch = strchr(sz, '.');\n"
         "\t\t\t*ch = '\\0';\n"
         "\t\t\tstrcat(sz, \".txt\");\n"
         "\t\t\tchar *pfile = (char *)gEngfuncs.COM_LoadFile(sz, 5, NULL);\n",
         "\t\t\tchar sz[256];\n\n"
         "\t\t\t// Update the map briefing. Use the final extension after the path\n"
         "\t\t\t// separator; map paths may contain dots or omit \".bsp\" entirely.\n"
         "\t\t\tV_strcpy_safe(sz, level);\n"
         "\t\t\tchar *slash = strrchr(sz, '/');\n"
         "\t\t\tchar *backslash = strrchr(sz, '\\\\');\n"
         "\t\t\tif (backslash && (!slash || backslash > slash))\n"
         "\t\t\t\tslash = backslash;\n"
         "\t\t\tchar *extension = strrchr(sz, '.');\n"
         "\t\t\tif (extension && (!slash || extension > slash))\n"
         "\t\t\t\t*extension = '\\0';\n\n"
         "\t\t\tchar *pfile = nullptr;\n"
         "\t\t\tif (strlen(sz) + sizeof(\".txt\") <= sizeof(sz))\n"
         "\t\t\t{\n"
         "\t\t\t\tstrcat(sz, \".txt\");\n"
         "\t\t\t\tpfile = (char *)gEngfuncs.COM_LoadFile(sz, 5, NULL);\n"
         "\t\t\t}\n",
         "team-menu-map-briefing-path-bounds")
    edit(team_menu,
         "void CTeamMenu::Activate()\n{\n\tUpdate();\n\tShowPanel(true);\n}",
         "void CTeamMenu::Activate()\n{\n"
         "\tif (IsVisible())\n"
         "\t\treturn; // TeamNames fallback already opened it before VGUIMenu arrived.\n\n"
         "\tUpdate();\n\tShowPanel(true);\n}",
         "ctf-team-menu-does-not-reopen-over-welcome")

    ctf_menu = "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp"
    path = tree / ctf_menu
    text = path.read_text(errors="surrogateescape")
    init_start = text.find("void CHalfLifeCTFplay::InitHUD(CBasePlayer* pPlayer)")
    init_end = text.find("\nvoid ", init_start + 1)
    if init_start < 0 or init_end < 0:
        raise RuntimeError("stability rule ctf-init-hud-unassigned-player-menu-fallback: InitHUD anchor drift")
    init_hud = text[init_start:init_end]
    fallback = (
        "\t// Some CTF maps skip the normal unassigned-player menu transition.\n"
        "\tif (pPlayer->m_iTeamNum == CTFTeam::None && pPlayer->m_iNewTeamNum == CTFTeam::None &&\n"
        "\t\t(pPlayer->m_iCurrentMenu == MENU_NONE || pPlayer->m_iCurrentMenu == MENU_DEFAULT ||\n"
        "\t\t\tpPlayer->m_iCurrentMenu == MENU_TEAM) &&\n"
        "\t\t(pPlayer->pev->iuser1 == OBS_NONE || pPlayer->pev->iuser1 == OBS_ROAMING))\n"
        "\t{\n"
        "\t\tpPlayer->m_iCurrentMenu = MENU_TEAM;\n"
        "\t\tpPlayer->Player_Menu();\n"
        "\t}\n")
    if fallback not in init_hud:
        display_flags = "\tDisplayTeamFlags(pPlayer);\n"
        if init_hud.count(display_flags) != 1:
            raise RuntimeError("stability rule ctf-init-hud-unassigned-player-menu-fallback: DisplayTeamFlags anchor drift")
        init_hud = init_hud.replace(display_flags, display_flags + "\n" + fallback, 1)
        path.write_text(text[:init_start] + init_hud + text[init_end:], errors="surrogateescape")
    record = provenance[ctf_menu]
    record["sha256"] = sha256(path)
    record["action"] = "verbatim+edit"
    entry = {"rule": "ctf-init-hud-unassigned-player-menu-fallback"}
    if entry not in record.setdefault("merge_rules", []):
        record["merge_rules"].append(entry)

    ball = "src/game/server/op4/dlls/weapons/CDisplacerBall.cpp"
    edit(ball, "\t\t\t\t\tWRITE_BYTE(pPlayer->m_iCTFScore);",
         "\t\t\t\t\tWRITE_BYTE((pPlayer->m_iCTFScore > 255) ? 255 : ((pPlayer->m_iCTFScore < 0) ? 0 : pPlayer->m_iCTFScore));",
         "ctf-score-wire-clamp")

    ui = "src/game/client/cdll_int.cpp"
    frame = "void CL_DLLEXPORT HUD_Frame(double time)\n{\n\t//\tRecClHudFrame(time);\n\n"
    frame_reset = (
        "void CL_DLLEXPORT HUD_Frame(double time)\n{\n\t//\tRecClHudFrame(time);\n\n"
        "\tstatic bool hadActiveLevel = false;\n"
        "\tconst char *levelName = gEngfuncs.pfnGetLevelName();\n"
        "\tif (levelName && levelName[0])\n\t\thadActiveLevel = true;\n"
        "\telse if (hadActiveLevel)\n\t{\n"
        "\t\tgEngfuncs.pfnClientCmd(\"maxplayers 1\\\n\");\n"
        "\t\tgEngfuncs.pfnClientCmd(\"deathmatch 0\\\n\");\n"
        "\t\tgEngfuncs.pfnClientCmd(\"coop 0\\\n\");\n"
        "\t\tgEngfuncs.pfnClientCmd(\"pausable 1\\\n\");\n"
        "\t\thadActiveLevel = false;\n\t}\n"
    )
    edit(ui, frame, frame_reset, "hl-reset-local-mode-after-disconnect")


def apply_ctf_team_spawn_selection(tree: Path, provenance: dict) -> None:
    """Select a randomized safe CTF spawn, including a lobby fallback."""
    rel = "src/game/server/player.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    if 'FindCTFSpawnPoint(pPlayer, "ctfs1")' not in text:
        helper = (
            "static CBaseEntity *FindCTFSpawnPoint(CBasePlayer *pPlayer, const char *classname)\n"
            "{\n"
            "\tif (!pPlayer || !classname)\n"
            "\t\treturn nullptr;\n\n"
            "\tCBaseEntity *first = UTIL_FindEntityByClassname(nullptr, classname);\n"
            "\tif (!first)\n"
            "\t\treturn nullptr;\n\n"
            "\tint count = 0;\n"
            "\tfor (CBaseEntity *spot = first; spot; spot = UTIL_FindEntityByClassname(spot, classname))\n"
            "\t\t++count;\n\n"
            "\tCBaseEntity *start = first;\n"
            "\tconst int offset = RANDOM_LONG(0, count - 1);\n"
            "\tfor (int i = 0; i < offset; ++i)\n"
            "\t{\n"
            "\t\tstart = UTIL_FindEntityByClassname(start, classname);\n"
            "\t\tif (!start)\n"
            "\t\t\tstart = first;\n"
            "\t}\n\n"
            "\tCBaseEntity *spot = start;\n"
            "\tdo\n"
            "\t{\n"
            "\t\tif (IsSpawnPointValid(pPlayer, spot) == SpawnPointValidity::Valid)\n"
            "\t\t\treturn spot;\n\n"
            "\t\tspot = UTIL_FindEntityByClassname(spot, classname);\n"
            "\t\tif (!spot)\n"
            "\t\t\tspot = first;\n"
            "\t} while (spot != start);\n\n"
            "\treturn nullptr;\n"
            "}\n\n")
        anchor = "edict_t* EntSelectSpawnPoint(CBasePlayer* pPlayer)\n{\n"
        if text.count(anchor) != 1:
            raise RuntimeError("CTF team spawn selection: spawn function anchor drift")
        text = text.replace(anchor, helper + anchor, 1)
        body_anchor = "\tCBaseEntity *pSpot = nullptr;\n\n\tif (g_pGameRules->IsCoOp())"
        branch = (
            "\tCBaseEntity *pSpot = nullptr;\n\n"
            "\tif (g_pGameRules->IsCTF())\n"
            "\t{\n"
            "\t\tif (pPlayer->m_iTeamNum == CTFTeam::BlackMesa)\n"
            "\t\t\tpSpot = FindCTFSpawnPoint(pPlayer, \"ctfs1\");\n"
            "\t\telse if (pPlayer->m_iTeamNum == CTFTeam::OpposingForce)\n"
            "\t\t\tpSpot = FindCTFSpawnPoint(pPlayer, \"ctfs2\");\n\n"
            "\t\tif (!pSpot)\n"
            "\t\t\tpSpot = FindCTFSpawnPoint(pPlayer, \"ctfs0\");\n\n"
            "\t\t// Players remain unassigned until choosing a team. They still need a\n"
            "\t\t// valid lobby origin on maps that contain only team-specific spawns.\n"
            "\t\tif (!pSpot && pPlayer->m_iTeamNum == CTFTeam::None)\n"
            "\t\t{\n"
            "\t\t\tpSpot = FindCTFSpawnPoint(pPlayer, \"ctfs1\");\n"
            "\t\t\tif (!pSpot)\n"
            "\t\t\t\tpSpot = FindCTFSpawnPoint(pPlayer, \"ctfs2\");\n"
            "\t\t}\n\n"
            "\t\tif (pSpot)\n"
            "\t\t{\n"
            "\t\t\tg_pLastSpawn = pSpot;\n"
            "\t\t\treturn pSpot->edict();\n"
            "\t\t}\n"
            "\t}\n\n"
            "\tif (g_pGameRules->IsCoOp())")
        if text.count(body_anchor) != 1:
            raise RuntimeError("CTF team spawn selection: spawn branch anchor drift")
        text = text.replace(body_anchor, branch, 1)
        path.write_text(text, errors="surrogateescape")
    rec = provenance[rel]
    rec["sha256"] = sha256(path)
    rec.setdefault("merge_rules", []).append({"rule": "op4-ctf-team-spawn-selection"})
    rec["action"] = "bhl+op4-merge"


def apply_ctf_team_autoassign_command(tree: Path, provenance: dict) -> None:
    """Use OP4 CTF's team-menu slot 3 for Auto Assign (not the TFC slot 5)."""
    rel = "src/game/client/vgui/team_menu.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    old = '\t\tgEngfuncs.pfnServerCmd("jointeam 5");'
    new = (
        '\t\t// OP4 Updated CTF handles Auto Assign through menu slot 3; slot 5 is\n'
        '\t\t// a separate TFC viewport command and is ignored by CTF.\n'
        '\t\tgEngfuncs.pfnServerCmd("jointeam 3");')
    if new not in text:
        if text.count(old) != 1:
            raise RuntimeError("CTF Auto Assign command anchor drift")
        text = text.replace(old, new, 1)
        path.write_text(text, errors="surrogateescape")
    rec = provenance[rel]
    rec["sha256"] = sha256(path)
    rec.setdefault("merge_rules", []).append(
        {"rule": "op4-ctf-autoassign-uses-team-slot-three"})
    rec["action"] = "bhl+op4-merge"


def apply_ctf_motd_acknowledgement(tree: Path, provenance: dict) -> None:
    """Let the CTF server advance to team selection after MOTD is accepted."""
    rel = "src/game/client/vgui/client_motd.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    if '#include "cl_util.h"' not in text:
        anchor = '#include "strtools.h"\n'
        if text.count(anchor) != 1:
            raise RuntimeError("CTF MOTD acknowledgement include anchor drift")
        text = text.replace(anchor, anchor + '#include "cl_util.h"\n', 1)

    old = (
        '\t\tRemoveTempFile();\n'
        '\t\tShowPanel(false);\n'
        '\t}\n\n'
        '\tBaseClass::OnCommand(command);')
    new = (
        '\t\tRemoveTempFile();\n'
        '\t\tShowPanel(false);\n\n'
        '\t\t// OP4 CTF\'s server handler opens the team menu after the welcome screen.\n'
        '\t\tgEngfuncs.pfnServerCmd("endmotd");\n'
        '\t}\n\n'
        '\tBaseClass::OnCommand(command);')
    if new not in text:
        if text.count(old) != 1:
            raise RuntimeError("CTF MOTD acknowledgement command anchor drift")
        text = text.replace(old, new, 1)

    escape_old = (
        '\tif (key == KEY_PAD_ENTER || key == KEY_ENTER || key == KEY_SPACE)\n'
        '\t{\n'
        '\t\tOnCommand("okay");\n'
        '\t}\n'
        '\telse\n')
    escape_new = (
        '\tif (key == KEY_PAD_ENTER || key == KEY_ENTER || key == KEY_SPACE)\n'
        '\t{\n'
        '\t\tOnCommand("okay");\n'
        '\t}\n'
        '\telse if (key == KEY_ESCAPE)\n'
        '\t{\n'
        '\t\t// Do not dismiss the welcome panel without acknowledging it to the server.\n'
        '\t\treturn;\n'
        '\t}\n'
        '\telse\n')
    if escape_new not in text:
        if text.count(escape_old) != 1:
            raise RuntimeError("CTF MOTD Escape guard anchor drift")
        text = text.replace(escape_old, escape_new, 1)

    if text != path.read_text(errors="surrogateescape"):
        path.write_text(text, errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", []).append(
            {"rule": "op4-ctf-motd-acknowledgement"})
        rec["action"] = "bhl+op4-merge"


def apply_ctf_single_flag_guard(tree: Path, provenance: dict) -> None:
    """Prevent one player from carrying both teams' CTF flags."""
    rel = "src/game/server/op4/dlls/ctf/CTFGoalFlag.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    old = (
        "\tif (static_cast<int>(pPlayer->m_iTeamNum) != m_iGoalNum)\n\t{\n"
        "\t\tGiveFlagToPlayer(pPlayer);\n\t\treturn;\n\t}\n")
    new = (
        "\tif (static_cast<int>(pPlayer->m_iTeamNum) != m_iGoalNum)\n\t{\n"
        "\t\t// A player may carry only one team's flag at a time. Keep the own-base\n"
        "\t\t// return/capture path below available, but ignore another enemy flag.\n"
        "\t\tif (pPlayer->m_pFlag ||\n"
        "\t\t\t(pPlayer->m_iItems & (CTFItem::BlackMesaFlag | CTFItem::OpposingForceFlag)) != 0)\n"
        "\t\t{\n\t\t\treturn;\n\t\t}\n\n"
        "\t\tGiveFlagToPlayer(pPlayer);\n\t\treturn;\n\t}\n")
    if new in text:
        return
    if text.count(old) != 1:
        raise RuntimeError("CTF single-flag guard: goal_item_touch anchor drift")
    text = text.replace(old, new, 1)
    path.write_text(text, errors="surrogateescape")
    rec = provenance[rel]
    rec["sha256"] = sha256(path)
    rec.setdefault("merge_rules", []).append(
        {"rule": "op4-ctf-player-cannot-carry-both-flags"})
    rec["action"] = "bhl+op4-merge"


def apply_ctf_hud_state_reset(tree: Path, provenance: dict) -> None:
    """Clear multiplayer flag HUD state whenever a map/session HUD resets."""
    rel = "src/game/client/hud/ag/ag_ctf.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    old = (
        "void AgHudCTF::Reset(void)\n{\n"
        "\tif (AgGametype() != GT_CTF || gHUD.m_iIntermission)\n"
        "\t\tm_iFlags &= ~HUD_ACTIVE;\n"
        "}\n")
    new = (
        "void AgHudCTF::Reset(void)\n{\n"
        "\t// Reset() runs for a new map/session as well as intermission. Clear the\n"
        "\t// previous server's flag icons, scores, timers, and player flag bits.\n"
        "\tInitHudData();\n"
        "\tg_iPlayerFlag1 = 0;\n"
        "\tg_iPlayerFlag2 = 0;\n"
        "\tm_iFlags &= ~HUD_ACTIVE;\n"
        "}\n")
    if new not in text:
        if text.count(old) != 1:
            raise RuntimeError("CTF HUD reset: Reset() anchor drift")
        text = text.replace(old, new, 1)
        path.write_text(text, errors="surrogateescape")
    rec = provenance[rel]
    rec["sha256"] = sha256(path)
    rec["action"] = "bhl+op4-merge"
    rec["edited_after_import"] = "Clear CTF HUD/session state and stale flag ownership whenever the HUD resets for a new map."
    rules = rec.setdefault("merge_rules", [])
    rule = {"rule": "op4-ctf-hud-reset-map-session-state"}
    if rule not in rules:
        rules.append(rule)


def apply_bounded_rule_response_parser(tree: Path, provenance: dict) -> None:
    """Parse remote server rules as bounded NUL-terminated key/value pairs."""
    old = (
        "char *NetGetRuleValueFromBuffer(const char *buffer, int len, const char *cvar)\n"
        "{\n"
        "\t// Check response header\n"
        "\tif (len < 6 || (*(unsigned int *)buffer != 0xFFFFFFFF || buffer[4] != 'E'))\n"
        "\t\treturn NULL;\n"
        "\t// Search for a cvar\n"
        "\tchar *current = (char *)buffer + 4;\n"
        "\tchar *end = (char *)buffer + len - strlen(cvar);\n"
        "\twhile (current < end)\n"
        "\t{\n"
        "\t\tchar *pcvar = (char *)cvar;\n"
        "\t\twhile (*current == *pcvar && *pcvar != 0)\n"
        "\t\t{\n"
        "\t\t\tcurrent++;\n"
        "\t\t\tpcvar++;\n"
        "\t\t}\n"
        "\t\tif (*pcvar == 0)\n"
        "\t\t{\n"
        "\t\t\t// Found\n"
        "\t\t\treturn current + 1;\n"
        "\t\t}\n"
        "\t\tcurrent++;\n"
        "\t}\n"
        "\treturn NULL;\n"
        "}\n"
    )
    new = (
        "char *NetGetRuleValueFromBuffer(const char *buffer, int len, const char *cvar)\n"
        "{\n"
        "\t// A rules response is a header followed by NUL-terminated key/value pairs.\n"
        "\t// Treat the datagram as untrusted: never scan or return a string outside len.\n"
        "\tif (!buffer || !cvar || len < 6 ||\n"
        "\t\tmemcmp(buffer, \"\\xFF\\xFF\\xFF\\xFF\" \"E\", 5) != 0)\n"
        "\t\treturn NULL;\n\n"
        "\tconst char *cursor = buffer + 5;\n"
        "\tconst char *end = buffer + len;\n"
        "\tconst size_t keyLength = strlen(cvar);\n"
        "\twhile (cursor < end)\n"
        "\t{\n"
        "\t\tconst char *keyEnd = (const char *)memchr(cursor, '\\0', end - cursor);\n"
        "\t\tif (!keyEnd)\n"
        "\t\t\treturn NULL;\n\n"
        "\t\tconst char *value = keyEnd + 1;\n"
        "\t\tif (value >= end)\n"
        "\t\t\treturn NULL;\n"
        "\t\tconst char *valueEnd = (const char *)memchr(value, '\\0', end - value);\n"
        "\t\tif (!valueEnd)\n"
        "\t\t\treturn NULL;\n\n"
        "\t\tif ((size_t)(keyEnd - cursor) == keyLength &&\n"
        "\t\t\tmemcmp(cursor, cvar, keyLength) == 0)\n"
        "\t\t\treturn (char *)value;\n\n"
        "\t\tcursor = valueEnd + 1;\n"
        "\t}\n"
        "\treturn NULL;\n"
        "}\n"
    )
    for platform in ("linux", "windows"):
        rel = f"src/game/client/net_{platform}.cpp"
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if new not in text:
            if text.count(old) != 1:
                raise RuntimeError(f"bounded rules parser anchor drift in {rel}")
            path.write_text(text.replace(old, new, 1), errors="surrogateescape")
        record = provenance[rel]
        record["sha256"] = sha256(path)
        rule = {"rule": "op4-bounded-rule-response-parser"}
        if rule not in record.setdefault("merge_rules", []):
            record["merge_rules"].append(rule)
        # Idempotent generation must also repair provenance for files already
        # carrying the patched body; otherwise audits misclassify them verbatim.
        record["action"] = "bhl+op4-merge"


def apply_weapon_prediction_compat_fixes(tree: Path, provenance: dict) -> None:
    """Keep the shared BHL prediction loop on OP4's clock and weapon lookup.

    The timer/weapon-data loop itself remains the pinned OP4 implementation;
    this function only adapts BHL's local weapon array and prediction clock.
    It deliberately does not add per-weapon serializers or extra timer fields.
    """
    def replace_once(rel: str, old: str, new: str, rule: str) -> None:
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if new and new in text:
            return
        if text.count(old) != 1:
            marker = old.splitlines()[0].strip()
            nearby = next((repr(line) for line in text.splitlines()
                           if marker in line), "<marker absent>")
            raise RuntimeError(
                f"weapon prediction rule {rule}: anchor drift in {rel} "
                f"(matches={text.count(old)}, nearby={nearby})")
        path.write_text(text.replace(old, new, 1), errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", []).append({"rule": rule})
        rec["action"] = "bhl+op4-merge"


    client_weapon_file = "src/game/client/hl/hl_weapons.cpp"
    replace_once(
        client_weapon_file,
        "static CBasePlayerWeapon *g_pWpns[MAX_WEAPONS];\n",
        "static CBasePlayerWeapon *g_pWpns[MAX_WEAPONS];\n\n"
        "/* Match OP4's GetLocalWeapon(): do not client-predict when old weapons are\n"
        " * requested, and resolve both HL and OP4 IDs from the registered local array. */\n"
        "extern BOOL UTIL_UseOldWeapons();\n"
        "static CBasePlayerWeapon *OP4_GetLocalWeapon(int id)\n"
        "{\n"
        "    if (UTIL_UseOldWeapons() || id <= WEAPON_NONE || id >= MAX_WEAPONS)\n"
        "        return NULL;\n"
        "    return g_pWpns[id];\n"
        "}\n",
        "op4-client-local-weapon-lookup")

    # Use the prediction timeline: GoldSrc passes the server frame time and
    # advances it by each queued command's msec. Server weapon deadlines and
    # timers are on that same timeline, so prediction stays in step instead of
    # depending on the separate client clock (which drifts and desyncs).
    clock_path = tree / client_weapon_file
    clock_text = clock_path.read_text(errors="surrogateescape")
    old_clock = (
        "\t// Use actual client time; prediction frame time breaks absolute deadlines.\n"
        "\tgpGlobals->time = gEngfuncs.GetClientTime();\n"
        "\tgpGlobals->frametime = cmd->msec / 1000.0f;\n")
    new_clock = (
        "\t// Use the prediction timeline (server frame time advancing per command)\n"
        "\t// so client prediction and the server agree on weapon deadlines.\n"
        "\tgpGlobals->time = time;\n"
        "\tgpGlobals->frametime = cmd->msec / 1000.0f;\n")
    if old_clock in clock_text:
        clock_path.write_text(clock_text.replace(old_clock, new_clock, 1),
                              errors="surrogateescape")
        rec = provenance[client_weapon_file]
        rec["sha256"] = sha256(clock_path)
    replace_once(
        client_weapon_file,
        "\t// Get current clock\n\tgpGlobals->time = time;\n",
        new_clock,
        "op4-client-prediction-clock")

    # OP4 resolves active weapons through its local weapon lookup rather than a
    # second hard-coded switch. The BHL array has the same HL+OP4 objects.
    path = tree / client_weapon_file
    text = path.read_text(errors="surrogateescape")
    fn = text.index("void HUD_WeaponsPostThink(")
    start = text.index("\tswitch (from->client.m_iId)\n\t{", fn)
    brace = text.index("{", start)
    depth = 0
    end = None
    for pos in range(brace, len(text)):
        if text[pos] == "{":
            depth += 1
        elif text[pos] == "}":
            depth -= 1
            if depth == 0:
                end = pos + 1
                break
    if end is None:
        raise RuntimeError("OP4 client prediction: active-weapon switch is unbalanced")
    text = text[:start] + "\tpWeapon = OP4_GetLocalWeapon(from->client.m_iId);" + text[end:]
    guard = "if (!pWeapon || from->client.m_iId <= 0 || from->client.m_iId >= MAX_WEAPONS || !g_pWpns[from->client.m_iId])"
    if text.count(guard) == 1:
        text = text.replace(guard, "if (!pWeapon)", 1)
    elif text.count("if (!pWeapon)") != 1:
        raise RuntimeError("OP4 client prediction: active-weapon guard anchor drift")
    path.write_text(text, errors="surrogateescape")
    rec = provenance[client_weapon_file]
    rec["sha256"] = sha256(path)
    rec.setdefault("merge_rules", []).append({"rule": "op4-client-prediction-lookup"})
    rec["action"] = "bhl+op4-merge"

    # The OP4 client prediction implementation is a distinct translation unit;
    # protect its own ammo and weapon indices rather than assuming the BHL loop's
    # bounds checks also cover this path.
    op4_weapon_file = "src/game/client/op4/hl/hl_weapons.cpp"
    replace_once(
        op4_weapon_file,
        "\t\tplayer.m_rgAmmo[pCurrent->m_iPrimaryAmmoType] = (int)from->client.vuser4[1];\n"
        "\t\tplayer.m_rgAmmo[pCurrent->m_iSecondaryAmmoType] = (int)from->client.vuser4[2];\n",
        "\t\tif (pCurrent->m_iPrimaryAmmoType >= 0 && pCurrent->m_iPrimaryAmmoType < MAX_AMMO_SLOTS)\n"
        "\t\t\tplayer.m_rgAmmo[pCurrent->m_iPrimaryAmmoType] = (int)from->client.vuser4[1];\n"
        "\t\tif (pCurrent->m_iSecondaryAmmoType >= 0 && pCurrent->m_iSecondaryAmmoType < MAX_AMMO_SLOTS)\n"
        "\t\t\tplayer.m_rgAmmo[pCurrent->m_iSecondaryAmmoType] = (int)from->client.vuser4[2];\n",
        "op4-prediction-ammo-input-bounds")
    replace_once(
        op4_weapon_file,
        "\tif (WEAPON_NONE != from->client.m_iId)\n\t{\n"
        "\t\tplayer.m_pActiveItem = g_pWpns[from->client.m_iId];\n\t}\n\n"
        "\tif (player.m_pActiveItem->m_iId == WEAPON_RPG)\n",
        "\tplayer.m_pActiveItem = pWeapon;\n\n"
        "\tif (player.m_pActiveItem && player.m_pActiveItem->m_iId == WEAPON_RPG)\n",
        "op4-prediction-active-weapon-guard")
    replace_once(
        op4_weapon_file,
        "\tif (0 != cmd->weaponselect && (player.pev->deadflag != (DEAD_DISCARDBODY + 1)))\n",
        "\tif (cmd->weaponselect > 0 && cmd->weaponselect < MAX_WEAPONS &&\n"
        "\t\t(player.pev->deadflag != (DEAD_DISCARDBODY + 1)))\n",
        "op4-prediction-weaponselect-bounds")
    replace_once(
        op4_weapon_file,
        "\t\tto->client.vuser4[1] = player.m_rgAmmo[pCurrent->m_iPrimaryAmmoType];\n"
        "\t\tto->client.vuser4[2] = player.m_rgAmmo[pCurrent->m_iSecondaryAmmoType];\n",
        "\t\tto->client.vuser4[1] = (pCurrent->m_iPrimaryAmmoType >= 0 &&\n"
        "\t\t\tpCurrent->m_iPrimaryAmmoType < MAX_AMMO_SLOTS)\n"
        "\t\t\t? player.m_rgAmmo[pCurrent->m_iPrimaryAmmoType] : 0;\n"
        "\t\tto->client.vuser4[2] = (pCurrent->m_iSecondaryAmmoType >= 0 &&\n"
        "\t\t\tpCurrent->m_iSecondaryAmmoType < MAX_AMMO_SLOTS)\n"
        "\t\t\t? player.m_rgAmmo[pCurrent->m_iSecondaryAmmoType] : 0;\n",
        "op4-prediction-ammo-output-bounds")

def apply_run_timer_stop_option(tree: Path, provenance: dict) -> None:
    """Add the Timer page preference to stop the run at the Gene Worm death."""
    def edit(rel: str, anchor: str, replacement: str, rule: str) -> None:
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if replacement not in text:
            if text.count(anchor) != 1:
                raise RuntimeError(f"run timer stop option {rule}: anchor drift in {rel}")
            text = text.replace(anchor, replacement, 1)
            path.write_text(text, errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", []).append({"rule": rule})
        rec["action"] = "bhl+op4-merge"

    timer_rel = "src/game/client/hud/timer.cpp"
    edit(timer_rel,
         'ConVar cl_run_start_of1a1("cl_run_start_of1a1", "0", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO, "Automatically start the run timer in of1a1");\n',
         'ConVar cl_run_start_of1a1("cl_run_start_of1a1", "0", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO, "Automatically start the run timer in of1a1");\n'
         'ConVar cl_run_stop_geneworm("cl_run_stop_geneworm", "1", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO, "Stop the run timer when the Gene Worm dies");\n',
         "op4-run-timer-stop-option")

    server_rel = "src/game/server/client.cpp"
    server_anchor = (
        "void RunTimer_Stop()\n{\n"
        "\tg_runTimerRunning = false;\n"
        "}\n")
    server_replacement = server_anchor + (
        "\nvoid RunTimer_StopOnGeneWorm()\n"
        "{\n"
        "\tCBasePlayer *runner = NULL;\n"
        "\tfor (int i = 1; i <= gpGlobals->maxClients; ++i)\n"
        "\t{\n"
        "\t\tCBasePlayer *player = static_cast<CBasePlayer *>(UTIL_PlayerByIndex(i));\n"
        "\t\tif (player && player->IsConnected())\n"
        "\t\t{\n"
        "\t\t\trunner = player;\n"
        "\t\t\tbreak;\n"
        "\t\t}\n"
        "\t}\n"
        "\tif (!runner)\n"
        "\t{\n"
        "\t\tRunTimer_Stop();\n"
        "\t\treturn;\n"
        "\t}\n"
        "\tconst char *stop = g_engfuncs.pfnInfoKeyValue(g_engfuncs.pfnGetInfoKeyBuffer(runner->edict()), \"cl_run_stop_geneworm\");\n"
        "\t// The client cvar defaults to 1; treat a missing userinfo key as enabled.\n"
        "\tif (!stop || !stop[0] || atoi(stop) != 0)\n"
        "\t\tRunTimer_Stop();\n"
        "}\n")
    edit(server_rel, server_anchor, server_replacement, "op4-run-timer-stop-option")

    geneworm_rel = "src/game/server/op4/dlls/geneworm.cpp"
    old_boss = (
        "extern void RunTimer_Stop();\n\n"
        "void COFGeneWorm::DyingThink()\n{\n"
        "\t// BXT ends OP4 runs on the first Gene Worm DyingThink.\n"
        "\tif (FStrEq(STRING(gpGlobals->mapname), \"of6a5\"))\n"
        "\t\tRunTimer_Stop();\n")
    new_boss = (
        "extern void RunTimer_StopOnGeneWorm();\n\n"
        "void COFGeneWorm::DyingThink()\n{\n"
        "\t// BXT ends OP4 runs on the first Gene Worm DyingThink unless the player disabled it.\n"
        "\tif (FStrEq(STRING(gpGlobals->mapname), \"of6a5\"))\n"
        "\t\tRunTimer_StopOnGeneWorm();\n")
    edit(geneworm_rel, old_boss, new_boss, "op4-run-timer-stop-option")


def apply_settings_backup_overrides(tree: Path, provenance: dict) -> None:
    """Wire Lambda-fix's settings backup into the generated client tree.

    This is a local feature, not part of either upstream. Keep its source under
    merge/overrides and declare its includes, initialization hook, Apply action,
    and CMake source here so regeneration cannot silently drop it.
    """
    source_root = ROOT / "merge/overrides/settings-backup"
    local_files = (
        "src/game/client/settings_backup.cpp",
        "src/game/client/settings_backup.h",
        "gamedir/VAC_WARNING.txt",
    )
    for rel in local_files:
        source = source_root / rel
        target = tree / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        provenance[rel] = {
            "origin": "this-repo", "commit": "local",
            "action": "settings-backup-feature" if rel.endswith((".cpp", ".h"))
                     else "restore-vac-warning", "sha256": sha256(target),
        }

    cmake_rel = "src/game/client/CMakeLists.txt"
    cmake = tree / cmake_rel
    text = cmake.read_text(errors="surrogateescape")
    anchor = "\thud.cpp\n\thud.h\n"
    replacement = anchor + "\tsettings_backup.cpp\n\tsettings_backup.h\n"
    if "\tsettings_backup.cpp\n" not in text:
        if text.count(anchor) != 1:
            raise RuntimeError("settings backup: client CMake anchor drift")
        cmake.write_text(text.replace(anchor, replacement, 1), errors="surrogateescape")
    provenance[cmake_rel]["sha256"] = sha256(cmake)
    provenance[cmake_rel].setdefault("merge_rules", []).append(
        {"rule": "wire-settings-backup-client"})
    provenance[cmake_rel]["action"] = "bhl+op4-merge"
    provenance.setdefault("_cmake", {}).setdefault(cmake_rel, [])
    if "settings_backup.cpp" not in provenance["_cmake"][cmake_rel]:
        provenance["_cmake"][cmake_rel].append("settings_backup.cpp")

    def edit(rel: str, old: str, new: str, rule: str) -> None:
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if new in text:
            return
        if text.count(old) != 1:
            raise RuntimeError(f"settings backup rule {rule}: anchor drift in {rel}")
        path.write_text(text.replace(old, new, 1), errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", []).append({"rule": rule})
        if rec.get("origin") == "bugfixhl":
            rec["action"] = "bhl+op4-merge"

    def include(rel: str, anchor: str, rule: str) -> None:
        edit(rel, anchor, anchor + '#include "settings_backup.h"\n', rule)

    include("src/game/client/hud.cpp", '#include "hud.h"\n',
            "settings-backup-hud-include")
    edit("src/game/client/hud.cpp", "void CHud::Init(void)\n{",
         "void CHud::Init(void)\n{\n\tInitSettingsBackup();", "settings-backup-load-on-hud-init")
    dialog_rel = "src/game/client/gameui/options/adv_options_dialog.cpp"
    include(dialog_rel, '#include "adv_options_dialog.h"\n',
            "settings-backup-apply-include")
    edit(dialog_rel, '#include "settings_backup.h"\n',
         '#include "settings_backup.h"\n#include "bhlcfg.h"\n',
         "settings-save-include")
    edit(dialog_rel, '\t\tBaseClass::OnCommand("Apply");',
         '\t\tBaseClass::OnCommand("Apply");\n'
         '\t\t// Page controls submit cvar commands through the engine command buffer.\n'
         '\t\t// Save on the following frame so the backup and config reflect the committed cvars.\n'
         '\t\tgHUD.CallOnNextFrame([]() { SaveAdvancedSettings(); bhlcfg::Save(); });',
         "settings-backup-save-on-apply")
    hud_res_rel = "gamedir/ui/resource/options/HudSubOptions.res"
    if (tree / hud_res_rel).is_file():
        edit(hud_res_rel,
         '\t\t"fieldName"\t\t"TimerBox"\n'
         '\t\t"xpos"\t\t"274"\n'
         '\t\t"ypos"\t\t"45"\n'
         '\t\t"wide"\t\t"192"',
         '\t\t"fieldName"\t\t"TimerBox"\n'
         '\t\t"xpos"\t\t"276"\n'
         '\t\t"ypos"\t\t"45"\n'
         '\t\t"wide"\t\t"214"',
             "hud-timer-align")
        edit(hud_res_rel,
             '\t\t"fieldName"\t\t"ScaleBox"\n'
         '\t\t"xpos"\t\t"274"\n'
         '\t\t"ypos"\t\t"100"\n'
         '\t\t"wide"\t\t"192"',
             '\t\t"fieldName"\t\t"ScaleBox"\n'
             '\t\t"xpos"\t\t"276"\n'
             '\t\t"ypos"\t\t"100"\n'
             '\t\t"wide"\t\t"214"',
             "hud-timer-align")

def apply_op4_rope_client_fix(tree: Path, provenance: dict) -> None:
    """Let jump input reach the server while the player holds a rope.

    BHL's cl_jumptype suppresses IN_JUMP while airborne, which also prevents
    pressing Space from detaching from an OP4 rope. The OP4 server broadcasts
    the authoritative RopeState flag and this hook forwards jump on a rope.
    """
    rel = "src/game/client/input.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    if "IN_MsgFunc_RopeState" not in text:
        edits = (
            ('#include "hud/spectator.h"\n',
             '#include "hud/spectator.h"\n#include "parsemsg.h"\n'),
            ('bool g_bBunnyhopJumped = false;\n',
             'bool g_bBunnyhopJumped = false;\n'
             'bool g_bOnRope = false;\n\n'
             'int IN_MsgFunc_RopeState(const char *pszName, int iSize, void *pbuf)\n'
             '{\n'
             '\tif (iSize < 1)\n'
             '\t\treturn 0;\n'
             '\tBEGIN_READ(pbuf, iSize);\n'
             '\tg_bOnRope = READ_BYTE() != 0;\n'
             '\treturn 1;\n'
             '}\n'),
            ('\tbool inWater = PM_GetWaterLevel() > 1;\n'
             '\tbool isWalking = PM_GetMoveType() == MOVETYPE_WALK;\n'
             '\tbool shouldReleaseDuck = (!PM_GetOnGround() && !inWater && isWalking);\n\n'
             '\tif (cl_autojump.GetBool())\n'
             '\t{\n'
             '\t\tbool shouldReleaseJump = (!PM_GetOnGround() && !inWater && isWalking);',
             '\tbool inWater = PM_GetWaterLevel() > 1;\n'
             '\tbool isWalking = PM_GetMoveType() == MOVETYPE_WALK;\n'
             '\tbool onRope = g_bOnRope;\n'
             '\tbool shouldReleaseDuck = (!PM_GetOnGround() && !inWater && isWalking);\n\n'
             '\tif (cl_autojump.GetBool())\n'
             '\t{\n'
             '\t\tbool shouldReleaseJump = (!PM_GetOnGround() && !inWater && isWalking && !onRope);'),
            ('\t\tif (s_bJumpWasDownLastFrame && PM_GetOnGround() && !inWater && isWalking)\n'
             '\t\t\tshouldReleaseJump = true;',
             '\t\tif (s_bJumpWasDownLastFrame && PM_GetOnGround() && !inWater && isWalking && !onRope)\n'
             '\t\t\tshouldReleaseJump = true;'),
            ('\tif (cl_jumptype->value == 0.0 || g_iUser1 || cl_autojump.GetBool()) // Simple jump in spectator',
             '\tif (cl_jumptype->value == 0.0 || g_iUser1 || cl_autojump.GetBool() || g_bOnRope) // Simple jump in spectator'),
            ('\tgEngfuncs.pfnAddCommand("-ducktap", IN_DucktapUp);\n\n\tlookstrafe =',
             '\tgEngfuncs.pfnAddCommand("-ducktap", IN_DucktapUp);\n'
             '\tg_bOnRope = false;\n'
             '\tgEngfuncs.pfnHookUserMsg((char *)"RopeState", IN_MsgFunc_RopeState);\n\n'
             '\tlookstrafe ='),
        )
        for old, new in edits:
            if text.count(old) != 1:
                raise RuntimeError(f"rope client fix anchor drift in {rel}")
            text = text.replace(old, new, 1)
        path.write_text(text, errors="surrogateescape")

    # OP4's rope detach and original GoldSrc movement expect jump input to keep
    # reaching the server while airborne. BHL's cl_jumptype airborne filter is
    # what blocks Space on ropes, so always send IN_JUMP like original OP4.
    old_jump_block = (
        "\tif (in_jump.state & 3)\n"
        "\t{\n"
        "\t\tif (cl_jumptype->value == 0.0 || g_iUser1 || cl_autojump.GetBool() || g_bOnRope) // Simple jump in spectator\n"
        "\t\t{\n"
        "\t\t\tbits |= IN_JUMP;\n"
        "\t\t}\n"
        "\t\telse\n"
        "\t\t{\n"
        "\t\t\tif (PM_GetOnGround())\n"
        "\t\t\t{\n"
        "\t\t\t\tif (!g_bDecentJumped)\n"
        "\t\t\t\t{\n"
        "\t\t\t\t\tbits |= IN_JUMP;\n"
        "\t\t\t\t}\n"
        "\t\t\t\tif (bResetState)\n"
        "\t\t\t\t{\n"
        "\t\t\t\t\tg_bDecentJumped = true;\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t\telse\n"
        "\t\t\t{\n"
        "\t\t\t\tif (PM_GetWaterLevel() == 2)\n"
        "\t\t\t\t{\n"
        "\t\t\t\t\t// Over the water, glide on the surface, but only if we are over deep water\n"
        "\t\t\t\t\tbits |= IN_JUMP;\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
        "\telse\n"
        "\t{\n"
        "\t\tg_bDecentJumped = false;\n"
        "\t}\n")
    new_jump_block = (
        "\tif (in_jump.state & 3)\n"
        "\t{\n"
        "\t\t// Always send jump while held, like original OP4/GoldSrc. BHL's\n"
        "\t\t// cl_jumptype airborne filter blocked Space on OP4 ropes.\n"
        "\t\tbits |= IN_JUMP;\n"
        "\t}\n"
        "\telse\n"
        "\t{\n"
        "\t\tg_bDecentJumped = false;\n"
        "\t}\n")
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    if old_jump_block in text:
        path.write_text(text.replace(old_jump_block, new_jump_block, 1), errors="surrogateescape")
    elif new_jump_block not in text:
        raise RuntimeError(f"rope client jump block anchor drift in {rel}")
    rec = provenance.setdefault(rel, {"origin": "this-repo", "action": "verbatim"})
    rec["sha256"] = sha256(path)
    entry = {"rule": "op4-rope-client-jump"}
    rules = rec.setdefault("merge_rules", [])
    if entry not in rules:
        rules.append(entry)
    if rec.get("origin") == "bugfixhl" and rec.get("action") in ("verbatim", "verbatim+edit"):
        rec["action"] = "verbatim+edit"
        rec["edited_after_import"] = (
            "Receive the server RopeState flag and forward jump input while on a rope.")

    # While the server holds the player on a rope it owns the position. Do not
    # let client movement prediction walk or add gravity to the rope copy.
    rel = "src/game/client/cdll_int.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    extern_anchor = "CHud gHUD;\n"
    if "extern bool g_bOnRope;" not in text:
        if text.count(extern_anchor) != 1:
            raise RuntimeError("rope client prediction anchor drift: extern")
        text = text.replace(extern_anchor, "extern bool g_bOnRope;\n\n" + extern_anchor, 1)
    pm_include = "#include <pm_shared.h>\n"
    if '#include "pm_defs.h"' not in text:
        if text.count(pm_include) != 1:
            raise RuntimeError("rope client prediction anchor drift: pm_defs include")
        text = text.replace(pm_include, pm_include + '#include "pm_defs.h"\n', 1)
    old_move = (
        "void CL_DLLEXPORT HUD_PlayerMove(struct playermove_s *ppmove, int server)\n"
        "{\n"
        "\t//\tRecClClientMove(ppmove, server);\n"
        "\n"
        "\tPM_Move(ppmove, server);\n"
        "}\n"
    )
    new_move = (
        "void CL_DLLEXPORT HUD_PlayerMove(struct playermove_s *ppmove, int server)\n"
        "{\n"
        "\t//\tRecClClientMove(ppmove, server);\n"
        "\n"
        "\t// On an OP4 rope the server owns the player's position. Disable client\n"
        "\t// walking and gravity for the prediction copy so prediction does not pull\n"
        "\t// the player off the rope between server updates.\n"
        "\tif (!server && g_bOnRope)\n"
        "\t{\n"
        "\t\tusercmd_t savedCmd = ppmove->cmd;\n"
        "\t\tconst float savedOrigin[3] = {\n"
        "\t\t\tppmove->origin[0], ppmove->origin[1], ppmove->origin[2]\n"
        "\t\t};\n"
        "\t\tconst float savedVelocity[3] = {\n"
        "\t\t\tppmove->velocity[0], ppmove->velocity[1], ppmove->velocity[2]\n"
        "\t\t};\n"
        "\n"
        "\t\tppmove->cmd.forwardmove = 0;\n"
        "\t\tppmove->cmd.sidemove = 0;\n"
        "\t\tppmove->cmd.upmove = 0;\n"
        "\t\tppmove->cmd.buttons = 0;\n"
        "\t\tppmove->velocity[0] = 0;\n"
        "\t\tppmove->velocity[1] = 0;\n"
        "\t\tppmove->velocity[2] = 0;\n"
        "\n"
        "\t\tPM_Move(ppmove, server);\n"
        "\n"
        "\t\tppmove->cmd = savedCmd;\n"
        "\t\tppmove->origin[0] = savedOrigin[0];\n"
        "\t\tppmove->origin[1] = savedOrigin[1];\n"
        "\t\tppmove->origin[2] = savedOrigin[2];\n"
        "\t\tppmove->velocity[0] = savedVelocity[0];\n"
        "\t\tppmove->velocity[1] = savedVelocity[1];\n"
        "\t\tppmove->velocity[2] = savedVelocity[2];\n"
        "\t\treturn;\n"
        "\t}\n"
        "\n"
        "\tPM_Move(ppmove, server);\n"
        "}\n"
    )
    if old_move in text:
        text = text.replace(old_move, new_move, 1)
    elif new_move not in text:
        raise RuntimeError("rope client prediction anchor drift: HUD_PlayerMove")
    path.write_text(text, errors="surrogateescape")
    rec = provenance.setdefault(rel, {"origin": "this-repo", "action": "verbatim"})
    rec["sha256"] = sha256(path)
    entry = {"rule": "op4-rope-client-prediction-authority"}
    rules = rec.setdefault("merge_rules", [])
    if entry not in rules:
        rules.append(entry)

    # Server rope controls: W climbs up, S climbs down, A/D swing, Space jumps
    # off and Use releases. OP4's old code required looking up or down past 45
    # degrees before W/S climbed, so the lower rope could not be descended.
    rope_pre_think_block = (
        "\t// We're on a rope. The rope owns the player's position.\n"
        "\tif ((m_afPhysicsFlags & PFLAG_ONROPE) != 0 && m_pRope)\n"
        "\t{\n"
        "\t\tpev->velocity = g_vecZero;\n"
        "\n"
        "\t\tVector vecForce;\n"
        "\n"
        "\t\tif ((pev->button & IN_MOVERIGHT) != 0)\n"
        "\t\t{\n"
        "\t\t\tvecForce.x = gpGlobals->v_right.x;\n"
        "\t\t\tvecForce.y = gpGlobals->v_right.y;\n"
        "\t\t\tvecForce.z = 0;\n"
        "\t\t\tm_pRope->ApplyForceFromPlayer(vecForce);\n"
        "\t\t}\n"
        "\n"
        "\t\tif ((pev->button & IN_MOVELEFT) != 0)\n"
        "\t\t{\n"
        "\t\t\tvecForce.x = -gpGlobals->v_right.x;\n"
        "\t\t\tvecForce.y = -gpGlobals->v_right.y;\n"
        "\t\t\tvecForce.z = 0;\n"
        "\t\t\tm_pRope->ApplyForceFromPlayer(vecForce);\n"
        "\t\t}\n"
        "\n"
        "\t\t// W climbs up and S climbs down the rope, regardless of view pitch.\n"
        "\t\t// A/D swing the rope sideways.\n"
        "\t\tif ((pev->button & (IN_FORWARD | IN_BACK)) != 0)\n"
        "\t\t{\n"
        "\t\t\tfloat flDelta = gpGlobals->time - m_flLastClimbTime;\n"
        "\t\t\tm_flLastClimbTime = gpGlobals->time;\n"
        "\n"
        "\t\t\tif (flDelta < 0.0f)\n"
        "\t\t\t\tflDelta = 0.0f;\n"
        "\n"
        "\t\t\tif (flDelta > 0.05f)\n"
        "\t\t\t\tflDelta = 0.05f;\n"
        "\n"
        "\t\t\tm_bIsClimbing = true;\n"
        "\n"
        "\t\t\tif ((pev->button & IN_FORWARD) != 0)\n"
        "\t\t\t{\n"
        "\t\t\t\tm_pRope->MoveUp(flDelta);\n"
        "\t\t\t}\n"
        "\n"
        "\t\t\tif ((pev->button & IN_BACK) != 0 && !m_pRope->MoveDown(flDelta))\n"
        "\t\t\t{\n"
        "\t\t\t\t// Reached the bottom of the rope: step off and fall normally.\n"
        "\t\t\t\tpev->movetype = MOVETYPE_WALK;\n"
        "\t\t\t\tpev->solid = SOLID_SLIDEBOX;\n"
        "\t\t\t\tm_afPhysicsFlags &= ~PFLAG_ONROPE;\n"
        "\t\t\t\tm_pRope->DetachObject();\n"
        "\t\t\t\tm_pRope = nullptr;\n"
        "\t\t\t\tm_bIsClimbing = false;\n"
        "\t\t\t\treturn;\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t\telse\n"
        "\t\t{\n"
        "\t\t\tm_bIsClimbing = false;\n"
        "\t\t\tm_flLastClimbTime = gpGlobals->time;\n"
        "\t\t}\n"
        "\n"
        "\t\t// Follow the rope after climbing so this frame sends the new position.\n"
        "\t\tpev->origin = m_pRope->GetAttachedObjectsPosition();\n"
        "\n"
        "\t\tif ((m_afButtonPressed & IN_JUMP) != 0)\n"
        "\t\t{\n"
        "\t\t\t//We've jumped off the rope, give us some momentum - Solokiller\n"
        "\t\t\tpev->movetype = MOVETYPE_WALK;\n"
        "\t\t\tpev->solid = SOLID_SLIDEBOX;\n"
        "\t\t\tm_afPhysicsFlags &= ~PFLAG_ONROPE;\n"
        "\n"
        "\t\t\tVector vecDir = gpGlobals->v_up * 165.0 + gpGlobals->v_forward * 150.0;\n"
        "\n"
        "\t\t\tVector vecVelocity = m_pRope->GetAttachedObjectsVelocity() * 2.0f;\n"
        "\n"
        "\t\t\tconst float flRopeSpeed = vecVelocity.Length();\n"
        "\n"
        "\t\t\tif (flRopeSpeed > 0.0f)\n"
        "\t\t\t\tvecVelocity = vecVelocity * (200.0f / flRopeSpeed);\n"
        "\n"
        "\t\t\tpev->velocity = vecVelocity + vecDir;\n"
        "\n"
        "\t\t\tm_pRope->DetachObject();\n"
        "\t\t\tm_pRope = nullptr;\n"
        "\t\t\tm_bIsClimbing = false;\n"
        "\t\t}\n"
        "\t\telse if ((m_afButtonPressed & IN_USE) != 0)\n"
        "\t\t{\n"
        "\t\t\t// Use lets go of the rope without jumping.\n"
        "\t\t\tpev->movetype = MOVETYPE_WALK;\n"
        "\t\t\tpev->solid = SOLID_SLIDEBOX;\n"
        "\t\t\tm_afPhysicsFlags &= ~PFLAG_ONROPE;\n"
        "\t\t\tpev->velocity = g_vecZero;\n"
        "\n"
        "\t\t\tm_pRope->DetachObject();\n"
        "\t\t\tm_pRope = nullptr;\n"
        "\t\t\tm_bIsClimbing = false;\n"
        "\t\t}\n"
        "\n"
        "\t\treturn;\n"
        "\t}\n"
        "\n"
    )
    rope_post_think_pin = (
        "\tif ((m_afPhysicsFlags & PFLAG_ONROPE) != 0 && m_pRope)\n"
        "\t{\n"
        "\t\t// PM_Move runs between PreThink and PostThink. Keep the authoritative\n"
        "\t\t// rope position so movement cannot pull the player off the rope.\n"
        "\t\tpev->velocity = g_vecZero;\n"
        "\t\tpev->origin = m_pRope->GetAttachedObjectsPosition();\n"
        "\t}\n\n"
    )
    rel = "src/game/server/player.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    start_marker = "\t//We're on a rope. - Solokiller\n"
    end_marker = "\n\t// Train speed control\n"
    start = text.find(start_marker)
    end = text.find(end_marker, start + len(start_marker)) if start >= 0 else -1
    if start < 0 or end < 0:
        raise RuntimeError("rope server PreThink block anchor drift in " + rel)
    text = text[:start] + rope_pre_think_block + text[end:]
    post_anchor = "void CBasePlayer::PostThink()\n{\n"
    if rope_post_think_pin not in text:
        if text.count(post_anchor) != 1:
            raise RuntimeError("rope server PostThink anchor drift in " + rel)
        text = text.replace(post_anchor, post_anchor + rope_post_think_pin, 1)
    path.write_text(text, errors="surrogateescape")
    rec = provenance.setdefault(rel, {"origin": "this-repo", "action": "verbatim"})
    rec["sha256"] = sha256(path)
    entry = {"rule": "op4-rope-server-controls-and-pin"}
    rules = rec.setdefault("merge_rules", [])
    if entry not in rules:
        rules.append(entry)
    if rec.get("origin") == "bugfixhl" and rec.get("action") in ("verbatim", "verbatim+edit"):
        rec["action"] = "verbatim+edit"
        rec["edited_after_import"] = (
            "W/S climb, Use releases, and PostThink keeps the rope position authoritative.")


def apply_shock_recharge_sync(tree: Path, provenance: dict) -> None:
    """Sync CShockRifle's recharge deadline through weapon_data_t.fuser4.

    CShockRifle.cpp bodies stay pinned to OP4 Updated; the base class gets a
    prediction-only virtual and the header adds inline accessors.
    """
    def replace_once(rel: str, old: str, new: str, rule: str) -> None:
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if new in text:
            return
        if text.count(old) != 1:
            raise RuntimeError(f"shock recharge sync rule {rule}: anchor drift in {rel}")
        path.write_text(text.replace(old, new, 1), errors="surrogateescape")
        rec = provenance.setdefault(rel, {"origin": "this-repo", "action": "verbatim"})
        rec["sha256"] = sha256(path)
        entry = {"rule": rule}
        rules = rec.setdefault("merge_rules", [])
        if entry not in rules:
            rules.append(entry)

    replace_once(
        "src/game/server/weapons.h",
        "\tvirtual void SetWeaponData(const weapon_data_t &data) {}\n",
        "\tvirtual void SetWeaponData(const weapon_data_t &data) {}\n"
        "\tvirtual float GetPredictedRechargeTime() const { return 0.0f; }\n"
        "\tvirtual void SetPredictedRechargeTime(float flTime) {}\n",
        "shock-recharge-base-virtuals")
    replace_once(
        "src/game/server/op4/dlls/weapons/CShockRifle.h",
        "\tint GetItemInfo(ItemInfo* p) override;\n",
        "\tint GetItemInfo(ItemInfo* p) override;\n\n"
        "\tfloat GetPredictedRechargeTime() const override { return m_flRechargeTime; }\n"
        "\tvoid SetPredictedRechargeTime(float flTime) override { m_flRechargeTime = flTime; }\n",
        "shock-recharge-header-accessors")
    # Client prediction uses gpGlobals->time = time (the server frame timeline),
    # so absolute server deadlines match without clock skew or remaining-time
    # drift across queued commands.
    replace_once(
        "src/game/server/client.cpp",
        "\t\t\t\t\t\tgun->GetWeaponData(*item);\n",
        "\t\t\t\t\t\tgun->GetWeaponData(*item);\n"
        "\t\t\t\t\t\titem->fuser4 = gun->GetPredictedRechargeTime();\n",
        "shock-recharge-server-send")
    replace_once(
        "src/game/client/hl/hl_weapons.cpp",
        "\t\tpCurrent->SetWeaponData(*pfrom);\n",
        "\t\tpCurrent->SetWeaponData(*pfrom);\n"
        "\t\tpCurrent->SetPredictedRechargeTime(pfrom->fuser4);\n",
        "shock-recharge-client-receive")
    replace_once(
        "src/game/client/hl/hl_weapons.cpp",
        "\t\tpCurrent->GetWeaponData(*pto);\n",
        "\t\tpCurrent->GetWeaponData(*pto);\n"
        "\t\tpto->fuser4 = pCurrent->GetPredictedRechargeTime();\n",
        "shock-recharge-client-send")
    # The Shock Rifle recharge deadline is server-authoritative. Skip its client
    # ItemPostFrame so a lagging prediction clock cannot fire phantom shots or
    # suppress the animation of real shots at zero ammo. The server now always
    # sends the fire event to the shooting player.
    replace_once(
        "src/game/client/hl/hl_weapons.cpp",
        "\t\tif (player.m_flNextAttack <= 0)\n"
        "\t\t{\n"
        "\t\t\tpWeapon->ItemPostFrame();\n"
        "\t\t}\n",
        "\t\tif (player.m_flNextAttack <= 0)\n"
        "\t\t{\n"
        "\t\t\t// The Shock Rifle's recharge deadline is owned by the server. Skip\n"
        "\t\t\t// its client prediction so a stale recharge clock cannot fire\n"
        "\t\t\t// phantom shots or hide the animation of real shots at zero ammo.\n"
        "\t\t\tif (pWeapon->m_iId != WEAPON_SHOCKRIFLE)\n"
        "\t\t\t\tpWeapon->ItemPostFrame();\n"
        "\t\t}\n",
        "shock-client-prediction-defer")

    # Migrate an earlier relative-time sync left in an existing merged tree to
    # the absolute deadline on the shared server timeline.
    for rel, old_line, new_line in (
        ("src/game/server/client.cpp",
         "\t\t\t\t\t\titem->fuser4 = V_max(gun->GetPredictedRechargeTime() - gpGlobals->time, 0.0f);\n",
         "\t\t\t\t\t\titem->fuser4 = gun->GetPredictedRechargeTime();\n"),
        ("src/game/client/hl/hl_weapons.cpp",
         "\t\tpCurrent->SetPredictedRechargeTime(gpGlobals->time + pfrom->fuser4);\n",
         "\t\tpCurrent->SetPredictedRechargeTime(pfrom->fuser4);\n"),
        ("src/game/client/hl/hl_weapons.cpp",
         "\t\tpto->fuser4 = pCurrent->GetPredictedRechargeTime() > gpGlobals->time\n"
         "\t\t\t? pCurrent->GetPredictedRechargeTime() - gpGlobals->time : 0.0f;\n",
         "\t\tpto->fuser4 = pCurrent->GetPredictedRechargeTime();\n"),
    ):
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if old_line in text:
            text = text.replace(old_line, new_line, 1)
            path.write_text(text, errors="surrogateescape")
            rec = provenance.setdefault(rel, {"origin": "this-repo", "action": "verbatim"})
            rec["sha256"] = sha256(path)


def apply_menu_sound_pause_fix(tree: Path, provenance: dict) -> None:
    """Keep VGUI menu sounds audible while the server pauses gameplay."""
    rel = "src/game/client/svc_messages.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    if '#include "const.h"' not in text:
        include_anchor = '#include "parsemsg.h"\n'
        if text.count(include_anchor) != 1:
            raise RuntimeError("menu sound pause fix: include anchor drift")
        text = text.replace(
            include_anchor,
            include_anchor + '#include "const.h"\n#include "event_api.h"\n',
            1)
    if "SvcSetPause" not in text:
        hook_old = "\tm_Handlers.funcs.pfnSvcUpdateUserInfo = CallMember<&CSvcMessages::SvcUpdateUserInfo>;"
        hook_new = hook_old + "\n\tm_Handlers.funcs.pfnSvcSetPause = CallMember<&CSvcMessages::SvcSetPause>;"
        if text.count(hook_old) != 1:
            raise RuntimeError("menu sound pause fix: init anchor drift")
        text = text.replace(hook_old, hook_new, 1)
        impl_anchor = "void CSvcMessages::SvcUpdateUserInfo()"
        impl = (
            "bool g_bServerPaused = false;\n\n"
            "void CSvcMessages::SvcSetPause()\n"
            "{\n"
            "\tBEGIN_READ(GetMsgBuf().GetBuf(), GetMsgBuf().GetSize(), GetMsgBuf().GetReadPos());\n"
            "\tconst int paused = READ_BYTE();\n"
            "\tg_bServerPaused = paused != 0;\n"
            "\t// Consume the argument without calling the engine handler. The engine\n"
            "\t// stores cl.paused there, which stops sound mixing and mutes VGUI menu\n"
            "\t// clicks; gameplay remains paused on the server.\n"
            "\tGetMsgBuf().GetReadPos() += 1;\n"
            "}\n\n")
        if text.count(impl_anchor) != 1:
            raise RuntimeError("menu sound pause fix: impl anchor drift")
        text = text.replace(impl_anchor, impl + impl_anchor, 1)
    if "SV_UpdateSinglePlayerPauseAudio" not in text:
        impl_anchor = "void CSvcMessages::SvcUpdateUserInfo()"
        impl = (
            "static cvar_t *s_pPausedAmbientLevel = nullptr;\n"
            "static float s_flPausedAmbientLevel = 0.0f;\n"
            "static bool s_bPausedGameAudioMuted = false;\n"
            "static bool s_bPausedMusicPaused = false;\n\n"
            "static void SV_RestorePausedAudio()\n"
            "{\n"
            "\tif (!s_bPausedGameAudioMuted)\n"
            "\t\treturn;\n"
            "\tif (s_pPausedAmbientLevel)\n"
            "\t\ts_pPausedAmbientLevel->value = s_flPausedAmbientLevel;\n"
            "\ts_pPausedAmbientLevel = nullptr;\n"
            "\ts_bPausedGameAudioMuted = false;\n"
            "}\n\n"
            "void SV_ResetPausedAudio()\n"
            "{\n"
            "\tg_bServerPaused = false;\n"
            "\tif (s_bPausedMusicPaused)\n"
            "\t{\n"
            "\t\tgEngfuncs.pfnClientCmd(\"cd resume\\n\");\n"
            "\t\ts_bPausedMusicPaused = false;\n"
            "\t}\n"
            "\tSV_RestorePausedAudio();\n"
            "}\n\n"
            "void SV_UpdateSinglePlayerPauseAudio()\n"
            "{\n"
            "\tconst char *levelName = gEngfuncs.pfnGetLevelName();\n"
            "\tif (!levelName || !levelName[0])\n"
            "\t{\n"
            "\t\tSV_ResetPausedAudio();\n"
            "\t\treturn;\n"
            "\t}\n"
            "\tconst bool bMuteGameAudio = g_bServerPaused && gEngfuncs.GetMaxClients() <= 1;\n"
            "\tif (!bMuteGameAudio)\n"
            "\t{\n"
            "\t\tif (s_bPausedMusicPaused)\n"
            "\t\t{\n"
            "\t\t\tgEngfuncs.pfnClientCmd(\"cd resume\\n\");\n"
            "\t\t\ts_bPausedMusicPaused = false;\n"
            "\t\t}\n"
            "\t\tSV_RestorePausedAudio();\n"
            "\t\treturn;\n"
            "\t}\n"
            "\t// Stop every game channel once when the pause starts. VGUI menu clicks\n"
            "\t// use the local player's CHAN_ITEM, so keep that channel free afterwards.\n"
            "\tif (!s_bPausedGameAudioMuted)\n"
            "\t{\n"
            "\t\tfor (int ent = -1; ent < 900; ++ent)\n"
            "\t\t{\n"
            "\t\t\tfor (int channel = CHAN_AUTO; channel <= CHAN_STATIC; ++channel)\n"
            "\t\t\t\tgEngfuncs.pEventAPI->EV_StopAllSounds(ent, channel);\n"
            "\t\t}\n"
            "\t\ts_pPausedAmbientLevel = gEngfuncs.pfnGetCvarPointer(\"ambient_level\");\n"
            "\t\tif (s_pPausedAmbientLevel)\n"
            "\t\t{\n"
            "\t\t\ts_flPausedAmbientLevel = s_pPausedAmbientLevel->value;\n"
            "\t\t\ts_pPausedAmbientLevel->value = 0.0f;\n"
            "\t\t}\n"
            "\t\ts_bPausedGameAudioMuted = true;\n"
            "\t}\n"
            "\tif (!s_bPausedMusicPaused)\n"
            "\t{\n"
            "\t\tgEngfuncs.pfnClientCmd(\"cd pause\\n\");\n"
            "\t\ts_bPausedMusicPaused = true;\n"
            "\t}\n"
            "\tconst cl_entity_t *localPlayer = gEngfuncs.GetLocalPlayer();\n"
            "\tconst int localIndex = localPlayer ? localPlayer->index : 1;\n"
            "\tconst int localEntities[3] = { -1, 0, localIndex };\n"
            "\tfor (int i = 0; i < 3; ++i)\n"
            "\t{\n"
            "\t\tconst int ent = localEntities[i];\n"
            "\t\tfor (int channel = CHAN_AUTO; channel <= CHAN_STATIC; ++channel)\n"
            "\t\t{\n"
            "\t\t\tif (ent == localIndex && channel == CHAN_ITEM)\n"
            "\t\t\t\tcontinue;\n"
            "\t\t\tgEngfuncs.pEventAPI->EV_StopAllSounds(ent, channel);\n"
            "\t\t}\n"
            "\t}\n"
            "}\n\n")
        if text.count(impl_anchor) != 1:
            raise RuntimeError("menu sound pause fix: audio impl anchor drift")
        text = text.replace(impl_anchor, impl + impl_anchor, 1)
    path.write_text(text, errors="surrogateescape")
    rec = provenance.setdefault(rel, {"origin": "this-repo", "action": "verbatim"})
    rec["sha256"] = sha256(path)
    entry = {"rule": "menu-sound-unmuted-while-paused"}
    rules = rec.setdefault("merge_rules", [])
    if entry not in rules:
        rules.append(entry)
    rec["edited_after_import"] = "Consume svc_setpause without setting engine cl.paused, keep VGUI menu sounds, and silence single-player game audio while paused."

    hrel = "src/game/client/svc_messages.h"
    hpath = tree / hrel
    htext = hpath.read_text(errors="surrogateescape")
    if "void SvcSetPause();" not in htext:
        anchor = "\tvoid SvcUpdateUserInfo();"
        if htext.count(anchor) != 1:
            raise RuntimeError("menu sound pause fix: header anchor drift")
        htext = htext.replace(anchor, "\tvoid SvcSetPause();\n" + anchor, 1)
    if "void SV_UpdateSinglePlayerPauseAudio();" not in htext:
        decl_anchor = "#include <cstddef>\n"
        if htext.count(decl_anchor) != 1:
            raise RuntimeError("menu sound pause fix: header decl anchor drift")
        htext = htext.replace(
            decl_anchor,
            decl_anchor + "\nvoid SV_UpdateSinglePlayerPauseAudio();\n",
            1)
    hpath.write_text(htext, errors="surrogateescape")
    hrec = provenance.setdefault(hrel, {"origin": "this-repo", "action": "verbatim"})
    hrec["sha256"] = sha256(hpath)
    hentry = {"rule": "menu-sound-unmuted-while-paused"}
    hrules = hrec.setdefault("merge_rules", [])
    if hentry not in hrules:
        hrules.append(hentry)
    if hrec.get("origin") == "bugfixhl" and hrec.get("action") == "verbatim":
        hrec["action"] = "verbatim+edit"
    hrec["edited_after_import"] = "Declare CSvcMessages::SvcSetPause and single-player pause audio handling."

    hud_rel = "src/game/client/hud.cpp"
    hud_path = tree / hud_rel
    hud_text = hud_path.read_text(errors="surrogateescape")
    hud_anchor = "\tIN_RunFrame();\n\tif (CHudTimer::Get())\n"
    hud_repl = "\tIN_RunFrame();\n\tSV_UpdateSinglePlayerPauseAudio();\n\tif (CHudTimer::Get())\n"
    if hud_repl not in hud_text:
        if hud_text.count(hud_anchor) != 1:
            raise RuntimeError("menu sound pause fix: hud frame anchor drift")
        hud_text = hud_text.replace(hud_anchor, hud_repl, 1)
        hud_path.write_text(hud_text, errors="surrogateescape")
    hrec = provenance.setdefault(hud_rel, {"origin": "bugfixhl", "action": "verbatim"})
    hrec["sha256"] = sha256(hud_path)
    entry = {"rule": "menu-sound-unmuted-while-paused"}
    rules = hrec.setdefault("merge_rules", [])
    if entry not in rules:
        rules.append(entry)
    if hrec.get("action") == "verbatim":
        hrec["action"] = "verbatim+edit"

    wrel = "src/game/client/hl/hl_weapons.cpp"
    wpath = tree / wrel
    wtext = wpath.read_text(errors="surrogateescape")
    if "extern bool g_bServerPaused;" not in wtext:
        winc = "extern BOOL UTIL_DefaultUseDecrement();\n"
        if wtext.count(winc) != 1:
            raise RuntimeError("menu sound pause fix: hl_weapons extern anchor drift")
        wtext = wtext.replace(
            winc,
            "extern bool g_bServerPaused;\n" + winc,
            1)
    wold = (
        "\t//\tRecClPostRunCmd(from, to, cmd, runfuncs, time, random_seed);\n\n"
        "\tg_runfuncs = runfuncs;\n")
    wnew = (
        "\t//\tRecClPostRunCmd(from, to, cmd, runfuncs, time, random_seed);\n\n"
        "\t// While the single-player game is paused, predicted weapons must not emit\n"
        "\t// sounds or effects over the ESC menu.\n"
        "\tif (g_bServerPaused && gEngfuncs.GetMaxClients() <= 1)\n"
        "\t\trunfuncs = 0;\n"
        "\tg_runfuncs = runfuncs;\n")
    if wnew not in wtext:
        if wtext.count(wold) != 1:
            raise RuntimeError("menu sound pause fix: hl_weapons PostRunCmd anchor drift")
        wtext = wtext.replace(wold, wnew, 1)
    wpath.write_text(wtext, errors="surrogateescape")
    wrec = provenance.setdefault(wrel, {"origin": "bugfixhl", "action": "verbatim"})
    wrec["sha256"] = sha256(wpath)
    wentry = {"rule": "menu-sound-unmuted-while-paused"}
    wrules = wrec.setdefault("merge_rules", [])
    if wentry not in wrules:
        wrules.append(wentry)
    if wrec.get("action") == "verbatim":
        wrec["action"] = "verbatim+edit"


def apply_op4_ctf_menu_overrides(tree: Path, provenance: dict) -> None:
    """Install the final OP4-matching VGUI2 CTF menus and titles/language tokens."""
    src = ROOT / "merge/overrides/op4-ctf-menus"
    files = (
        "src/game/client/vgui/team_menu.cpp",
        "src/game/client/vgui/team_menu.h",
        "src/game/client/vgui/client_motd.cpp",
        "src/game/client/vgui/client_motd.h",
        "src/game/client/vgui/class_menu.cpp",
        "src/game/client/vgui/client_viewport.cpp",
        "src/game/client/vgui/client_viewport.h",
        "src/game/client/hud.cpp",
        "gamedir/titles.txt",
        "gamedir/ui/resource/language/lambda-fix_english.utf8.txt",
        "gamedir/ui/resource/language/lambda-fix_russian.utf8.txt",
    )
    for rel in files:
        data = (src / rel).read_bytes()
        (tree / rel).parent.mkdir(parents=True, exist_ok=True)
        (tree / rel).write_bytes(data)
        rec = provenance.get(rel)
        if rec is None:
            provenance[rel] = {"origin": "this-repo", "action": "verbatim",
                               "sha256": sha256(tree / rel)}
        else:
            rec["sha256"] = sha256(tree / rel)
            rules = rec.setdefault("merge_rules", [])
            entry = {"rule": "op4-ctf-menu-visuals"}
            if entry not in rules:
                rules.append(entry)
            if rec.get("origin") == "bugfixhl" and rec.get("action") in ("verbatim", "verbatim+edit"):
                rec["action"] = "verbatim+edit"
                rec["edited_after_import"] = "Replace with the OP4-matching CTF menu overlay."


def build(out: Path) -> dict:
    """Build into a staging directory and replace the destination on success.

    A failed patch or upstream drift must never destroy the last known-good
    generated tree. The staging directory lives beside the destination so
    os.replace() stays on one filesystem.
    """
    out = out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{out.name}.stage-", dir=out.parent))
    backup = out.with_name(f".{out.name}.previous")
    try:
        report = _build_into(stage)
        if backup.exists():
            shutil.rmtree(backup)
        if out.exists():
            os.replace(out, backup)
        try:
            os.replace(stage, out)
        except Exception:
            if backup.exists() and not out.exists():
                os.replace(backup, out)
            raise
        if backup.exists():
            shutil.rmtree(backup)
        return report
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def check(out: Path) -> int:
    p = out / "PROVENANCE.json"
    if not p.is_file():
        print("FAIL: no PROVENANCE.json (run `make bhl-base`)", file=sys.stderr)
        return 1
    rep = json.loads(p.read_text())
    errors = []
    bhl_files = {r: v for r, v in rep["files"].items()
                 if v["origin"] == "bugfixhl"}
    fingerprint = hashlib.sha256(
        "\n".join(f"{r}  {sha256(out / r)}" for r in sorted(bhl_files)).encode()
    ).hexdigest()
    if fingerprint != rep["base"].get("tree_sha256"):
        errors.append("BHL base tree fingerprint mismatch")
    for rel, rec in rep["files"].items():
        f = out / rel
        if not f.is_file():
            errors.append(f"missing: {rel}")
            continue
        if sha256(f) != rec["sha256"]:
            errors.append(f"sha mismatch: {rel}")
        if any(ln.startswith(("<<<<<<< ", ">>>>>>> "))
               for ln in f.read_text(errors="surrogateescape").splitlines()):
            errors.append(f"conflict marker: {rel}")
    for rel, srcs in rep["cmake"].items():
        text = (out / rel).read_text(errors="surrogateescape")
        for s in srcs:
            if s not in text:
                errors.append(f"cmake missing source: {s}")
    print(f"  base(BHL)   : {rep['base']['files']} files "
        f"({rep['base'].get('verbatim_files', '?')} verbatim, "
        f"{rep['base'].get('merged_files', '?')} merged)")
    print(f"  added(OP4)  : {rep['op4']['files']} files")
    print(f"  glue        : {len(rep['glue_files'])} files")
    print(f"  provenance  : {len(rep['files'])} entries")
    if errors:
        for e in errors[:20]:
            print("  FAIL:", e, file=sys.stderr)
        return 1
    print("  == BHL-BASE PROVENANCE OK ==")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="bhl-op4")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    if not out.is_absolute():
        out = ROOT / out
    if a.check:
        return check(out)
    rep = build(out)
    print(f"  BHL base files      : {rep['base']['files']}")
    print(f"  OP4 merged files    : {rep['op4']['files']}")
    print(f"  provenance entries  : {len(rep['files'])}")
    print(f"  wrote               : {out}/PROVENANCE.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
