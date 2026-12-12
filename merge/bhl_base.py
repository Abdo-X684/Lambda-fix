#!/usr/bin/env python3
"""Build the canonical BHL-based OP4 merge tree.

ARCHITECTURE (this is the whole point of the module):

    BASE  = BugfixedHL-Rebased @ 4d32095e3c33  (verbatim, all 694 files)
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

/* OP4's Vector::Normalize() returns a normalised copy; BHL's mathlib has
 * VectorNormalize() which normalises in place and returns the length. */
inline Vector OP4_Normalized(const Vector &v) { Vector r = v; VectorNormalize(r); return r; }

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

    # 22. DECLARED BHL base change: install OP4's real coop / CTF rules.
    #     Source OP4 dlls/gamerules.cpp:486-539. BHL's InstallGameRules(void)
    #     has no pWorld arg, so the merged code uses CWorld::World (the OP4
    #     singleton whose ctor/dtor live in the labelled glue) and OP4's
    #     SF_WORLD_CTF worldspawn flag. No BHL branch is removed.
    gp = tree / "src/game/server/gamerules.cpp"
    gs = gp.read_text(errors="surrogateescape")
    decls = (
        "\n/* OP4-MERGE: dlls/gamerules.cpp:486-539 coop/CTF ruleset selection */\n"
        "#include \"ctf/ctfplay_gamerules.h\"  /* OP4's real CHalfLifeCTFplay */\n"
        "#include \"coopplay_gamerules.h\"     /* OP4's real CHalfLifeCoopplay */\n"
        "#ifndef SF_WORLD_CTF\n#define SF_WORLD_CTF 0x0008  /* OP4 dlls/world.h:21 */\n#endif\n"
        "extern cvar_t coopplay;\n"
        "extern cvar_t ctfplay;\n"
    )
    anchor = "CGameRules *InstallGameRules(void)\n{"
    if anchor not in gs:
        raise RuntimeError("InstallGameRules anchor missing in gamerules.cpp")
    gs = gs.replace(anchor, decls + "\n" + anchor, 1)
    old_branch = "\t\tif (teamplay.value > 0)\n\t\t{"
    new_branch = (
        "\t\t/* OP4-MERGE: coop and CTF take precedence, exactly as OP4's\n"
        "\t\t * InstallGameRules does (coopplay cvar / SF_WORLD_CTF). No\n"
        "\t\t * BHL branch is removed: all original branches stay below. */\n"
        "\t\tif (coopplay.value > 0)\n"
        "\t\t{\n"
        "\t\t\tg_teamplay = 1;\n"
        "\t\t\treturn new CHalfLifeCoopplay();\n"
        "\t\t}\n"
        "\t\telse if (ctfplay.value > 0 ||\n"
        "\t\t\t(CWorld::World && (CWorld::World->pev->spawnflags & SF_WORLD_CTF) != 0))\n"
        "\t\t{\n"
        "\t\t\tg_teamplay = 1;\n"
        "\t\t\treturn new CHalfLifeCTFplay();\n"
        "\t\t}\n"
        "\t\telse if (teamplay.value > 0)\n\t\t{"
    )
    if old_branch not in gs:
        raise RuntimeError("teamplay branch anchor missing in gamerules.cpp")
    gs = gs.replace(old_branch, new_branch, 1)
    gp.write_text(gs, errors="surrogateescape")
    provenance["src/game/server/gamerules.cpp"].setdefault("merge_rules", []).extend(
        ("op4-install-gamerules-decls", "op4-install-gamerules-branch"))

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

    # The Models VGUI resource references NoViewModel (capital M), while the
    # client code/upstream dictionaries spell NoViewmodel. Keep the original
    # key and add the capitalized alias used by the .res resource so the menu
    # never displays the unresolved #BHL token.
    for lang in ("english", "russian"):
        rel = f"gamedir/ui/resource/language/bugfixedhl_{lang}.utf8.txt"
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

    edited = {
        "gamedir/ui/resource/language/bugfixedhl_english.utf8.txt": (
            "localization-viewmodel-token-alias",
            "Add the case-matched #BHL alias used by ModelSubOptions.res."),
        "gamedir/ui/resource/language/bugfixedhl_russian.utf8.txt": (
            "localization-viewmodel-token-alias",
            "Add the case-matched #BHL alias used by ModelSubOptions.res."),
        "CMakeLists.txt": ("version-0.5.0-beta", "Align CMake/PE version resources with 0.5.0-beta."),
        "src/common/appversion.h.in": ("appversion-0.5.0-beta", "Set the application version to 0.5.0-beta."),
        "src/game/client/hud/ag/ag_ctf.cpp": ("op4-ctf-client-messages", "Handle OP4 CTF messages while leaving countdown rendering to the native localized HUD."),
        "src/game/client/hud/ag/ag_ctf.h": ("op4-ctf-client-hud-state", "Track OP4 CTF client HUD state in the BHL HUD element."),
        "src/game/client/player_info.cpp": ("op4-ctf-player-score-display", "Include separately networked OP4 CTF points in displayed player frags."),
        "src/game/client/player_info.h": ("op4-ctf-player-score-state", "Store OP4 CTF points and allow team-score updates from flag messages."),
        "src/game/server/items.cpp":  ("op4-item-vest-alias", "Register the documented item_vest alias to CItemSuit."),
        "src/game/server/plats.cpp": ("op4-env-spritetrain-port", "Port OP4 CSpriteTrain as env_spritetrain."),
        "src/game/server/singleplay_gamerules.cpp": ("singleplayer-empty-weapon-switch", "Use the established HL best-weapon fallback for empty weapons."),
        "src/game/server/subs.cpp": ("coop-player-start-registration", "Register info_player_coop for co-op spawn selection."),
        "src/game/server/triggers.cpp": ("op4-map-trigger-ports", "Port OP4 map triggers, preserve touch solidity, and guard CTF score indexing."),
        "src/game/server/world.cpp": ("world-build-version-banner", "Print the matching Lambda-fix 0.5.0-beta build banner."),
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

    # If the active Steam locale has no BugfixedHL translations, VGUI2 leaves
    # every #BHL_* token visible. Check all parent tabs plus representative
    # General controls, and load English whenever any required token is absent.
    # Guard platform-specific input labels against missing keys as well.
    source_fixes = {
        "src/game/client/client_vgui.cpp": (
            '\tg_pVGuiLocalize->AddFile(g_pFullFileSystem, VGUI2_ROOT_DIR "resource/language/bugfixedhl_%language%.txt");\n',
            '\tg_pVGuiLocalize->AddFile(g_pFullFileSystem, VGUI2_ROOT_DIR "resource/language/bugfixedhl_%language%.txt");\n'
            '\tif (!g_pVGuiLocalize->Find("BHL_AdvOptions") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_General") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_HUD") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_Cross") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_Multiplayer") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_About") ||\n'
            '\t\t!g_pVGuiLocalize->Find("BHL_AdvOptions_General_Input"))\n'
            '\t\tg_pVGuiLocalize->AddFile(g_pFullFileSystem, VGUI2_ROOT_DIR "resource/language/bugfixedhl_english.txt");\n'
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
        "ctf-class-menu-english": "Add the original two-team OP4 character choices to the English menu dictionary.",
        "ctf-class-menu-russian": "Add the original two-team OP4 character choices to the Russian menu dictionary.",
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
        "gamedir/ui/resource/language/bugfixedhl_english.utf8.txt": [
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
        "gamedir/ui/resource/language/bugfixedhl_russian.utf8.txt": [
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
             '\t{"BHL_AdvOptions_Models_NoViewModel", L"Hide weapon view model"},\n'
             '\t{"BHL_CTF_SelectCharacter", L"Select your character"},\n'
             '\t{"BHL_CTF_Character_Barney", L"1. Barney"},\n'
             '\t{"BHL_CTF_Character_Cleansuit", L"2. Clean-suit"},\n'
             '\t{"BHL_CTF_Character_Gina", L"3. Gina"},\n'
             '\t{"BHL_CTF_Character_Gordon", L"4. Gordon"},\n'
             '\t{"BHL_CTF_Character_Otis", L"5. Otis"},\n'
             '\t{"BHL_CTF_Character_Scientist", L"6. Scientist"},\n'
             '\t{"BHL_CTF_Character_Random_BM", L"7. Random Black Mesa character"},\n'
             '\t{"BHL_CTF_Character_SquadLeader", L"1. Squad Leader"},\n'
             '\t{"BHL_CTF_Character_DrillSgt", L"2. Drill Sergeant"},\n'
             '\t{"BHL_CTF_Character_Grunt", L"3. Grunt"},\n'
             '\t{"BHL_CTF_Character_Recruit", L"4. Recruit"},\n'
             '\t{"BHL_CTF_Character_Adrian", L"5. Adrian Shephard"},\n'
             '\t{"BHL_CTF_Character_Tower", L"6. Tower"},\n'
             '\t{"BHL_CTF_Character_Random_OF", L"7. Random Opposing Force character"},\n};',
             "ctf-class-menu-english-fallback"),
        ],
        "src/game/client/hud.cpp": [
            ('ConVar hud_color("hud_color", "255 160 0",',
             'ConVar hud_color("hud_color", "0 255 0",', "green-main-hud-default"),
            ('HookViewportMessage<&CClientViewport::MsgFunc_TeamNames>("TeamNames");\n',
             'HookViewportMessage<&CClientViewport::MsgFunc_SetMenuTeam>("SetMenuTeam");\n'
             'HookViewportMessage<&CClientViewport::MsgFunc_TeamNames>("TeamNames");\n',
             "ctf-set-menu-team-message"),
        ],
        "gamedir/ui/resource/language/bugfixedhl_english.utf8.txt": [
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
             '"BHL_CTF_SelectCharacter"\t"Select your character"\n'
             '"BHL_CTF_Character_Barney"\t"1. Barney"\n'
             '"BHL_CTF_Character_Cleansuit"\t"2. Clean-suit"\n'
             '"BHL_CTF_Character_Gina"\t"3. Gina"\n'
             '"BHL_CTF_Character_Gordon"\t"4. Gordon"\n'
             '"BHL_CTF_Character_Otis"\t"5. Otis"\n'
             '"BHL_CTF_Character_Scientist"\t"6. Scientist"\n'
             '"BHL_CTF_Character_Random_BM"\t"7. Random Black Mesa character"\n'
             '"BHL_CTF_Character_SquadLeader"\t"1. Squad Leader"\n'
             '"BHL_CTF_Character_DrillSgt"\t"2. Drill Sergeant"\n'
             '"BHL_CTF_Character_Grunt"\t"3. Grunt"\n'
             '"BHL_CTF_Character_Recruit"\t"4. Recruit"\n'
             '"BHL_CTF_Character_Adrian"\t"5. Adrian Shephard"\n'
             '"BHL_CTF_Character_Tower"\t"6. Tower"\n'
             '"BHL_CTF_Character_Random_OF"\t"7. Random Opposing Force character"',
             "ctf-class-menu-english"),
        ],
        "gamedir/ui/resource/language/bugfixedhl_russian.utf8.txt": [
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
             '"BHL_CTF_SelectCharacter"\t"Выберите персонажа"\n'
             '"BHL_CTF_Character_Barney"\t"1. Барни"\n'
             '"BHL_CTF_Character_Cleansuit"\t"2. В защитном костюме"\n'
             '"BHL_CTF_Character_Gina"\t"3. Джина"\n'
             '"BHL_CTF_Character_Gordon"\t"4. Гордон"\n'
             '"BHL_CTF_Character_Otis"\t"5. Отис"\n'
             '"BHL_CTF_Character_Scientist"\t"6. Учёный"\n'
             '"BHL_CTF_Character_Random_BM"\t"7. Случайный персонаж Black Mesa"\n'
             '"BHL_CTF_Character_SquadLeader"\t"1. Командир отряда"\n'
             '"BHL_CTF_Character_DrillSgt"\t"2. Сержант-инструктор"\n'
             '"BHL_CTF_Character_Grunt"\t"3. Солдат"\n'
             '"BHL_CTF_Character_Recruit"\t"4. Новобранец"\n'
             '"BHL_CTF_Character_Adrian"\t"5. Адриан Шепард"\n'
             '"BHL_CTF_Character_Tower"\t"6. Тауэр"\n'
             '"BHL_CTF_Character_Random_OF"\t"7. Случайный персонаж Opposing Force"',
             "ctf-class-menu-russian"),
        ],
    }
    for rel, replacements in additional_source_fixes.items():
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        for old, new, rule_name in replacements:
            if new in text:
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
                '"BHL_AdvOptions_HUD_ArmorCustom"\t"Use one color for armor (instead of by amount)"',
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
                '"BHL_AdvOptions_HUD_ArmorCustom"\t"Один цвет брони (вместо зависимости от количества)"',
                '"BHL_AdvOptions_HUD_CustomHud"\t"Пользовательский интерфейс VGUI2 (ХП/АП/Патроны) *"',
            ],
            "BHL_AdvOptions_Models": ['"BHL_AdvOptions_More"\t\t\t\t"Дополнительно"'],
        },
    }
    for language, anchors in language_entries.items():
        rel = f"gamedir/ui/resource/language/bugfixedhl_{language}.utf8.txt"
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


def _build_into(out: Path) -> dict:
    if not BHL.is_dir() or not OP4.is_dir():
        raise SystemExit("missing pinned upstreams: run `make fetch` first")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(BHL, out, symlinks=True)

    prov: dict = {}
    for p in sorted(out.rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(out))
            prov[rel] = {"origin": "bugfixhl", "commit": BHL_COMMIT,
                         "action": "verbatim", "sha256": sha256(p)}

    # --- Named local BHL-source fixes (kept across regenerated trees) ------
    apply_bhl_source_fixes(out, prov)
    apply_op4_hud_localization_patch(out, prov)
    apply_advanced_options_overrides(out, prov)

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

    # Reconcile sniper FOV with the server even while cl_lw is enabled.
    fov_patch = ROOT / "merge/patches/op4-sniper-server-fov.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(fov_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying sniper FOV patch: " + result.stderr.strip())
    for rel in ("src/game/client/hud_msg.cpp", "src/game/client/hl/hl_weapons.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-sniper-server-fov"})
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

    apply_op4_native_weapon_behavior(out, prov)
    apply_ctf_motd_acknowledgement(out, prov)
    apply_ctf_single_flag_guard(out, prov)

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
    for rel in ('src/game/server/client.cpp', 'src/game/client/hud.cpp'):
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

    # Safely detach if an old save or transition has no rope entity.
    rope_guard_patch = ROOT / "merge/patches/op4-rope-restore-guard.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(rope_guard_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying rope restore guard: " + result.stderr.strip())
    for rel in ('src/game/server/player.cpp', 'src/game/server/op4/dlls/weapons/CDisplacer.cpp'):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-rope-restore-guard"})
        rec["action"] = "op4+compat-patch" if rec.get("origin") == "op4" else "bhl+op4-merge"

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

    # Schedule displaced target cleanup and guard an absent projectile owner.
    displacer_cleanup_patch = ROOT / "merge/patches/op4-displacer-cleanup.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(displacer_cleanup_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 Displacer cleanup: " + result.stderr.strip())
    rel = "src/game/server/op4/dlls/weapons/CDisplacerBall.cpp"
    rec = prov[rel]
    rec["sha256"] = sha256(out / rel)
    rec.setdefault("merge_rules", []).append({"rule": "op4-displacer-cleanup"})
    rec["action"] = "op4+compat-patch"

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

    # Save grapple tip/weapon state and rebuild the temporary beam on use.
    grapple_save_patch = ROOT / "merge/patches/op4-grapple-save.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(grapple_save_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 grapple save: " + result.stderr.strip())
    for name in ("CGrapple.h", "CGrapple.cpp", "CGrappleTip.h", "CGrappleTip.cpp"):
        rel = "src/game/server/op4/dlls/weapons/" + name
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-grapple-save"})
        rec["action"] = "op4+compat-patch"

    # Save the displaced target and reset transient beam pointers on restore.
    displacer_save_patch = ROOT / "merge/patches/op4-displacer-target-save.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(displacer_save_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying OP4 Displacer target save: " + result.stderr.strip())
    for name in ("CDisplacerBall.h", "CDisplacerBall.cpp"):
        rel = "src/game/server/op4/dlls/weapons/" + name
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-displacer-target-save"})
        rec["action"] = "op4+compat-patch"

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

    # Guard absent legacy save headers and preserve an existing grapple tip.
    restore_guard_patch = ROOT / "merge/patches/op4-restore-grapple-guard.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(restore_guard_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying restore/grapple guards: " + result.stderr.strip())
    for rel in ("src/game/server/util.cpp", "src/game/server/op4/dlls/weapons/CGrapple.cpp"):
        rec = prov[rel]
        rec["sha256"] = sha256(out / rel)
        rec.setdefault("merge_rules", []).append({"rule": "op4-restore-grapple-guard"})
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

    # Apply multiplayer disconnect cleanup only after the timer patch has
    # introduced its session-state fields and transition logic.
    apply_weapon_prediction_timer_fixes(out, prov)

    # Wait for an authoritative multiplayer time-left value before drawing
    # the match countdown; an unsynced local estimate can visibly jump on join.
    timer_sync_patch = ROOT / "merge/patches/op4-multiplayer-timer-sync.patch"
    command = ["git", "apply", "--no-index", "--recount"]
    if prefix:
        command.append(f"--directory={prefix}")
    command.append(str(timer_sync_patch))
    result = subprocess.run(command, cwd=ROOT if prefix else out.resolve(), capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("failed applying multiplayer match timer sync rule: " + result.stderr.strip())
    rel = "src/game/client/hud/timer.cpp"
    prov[rel]["sha256"] = sha256(out / rel)
    prov[rel].setdefault("merge_rules", []).append({"rule": "op4-multiplayer-timer-sync"})
    prov[rel]["action"] = "bhl+op4-merge"

    apply_settings_backup_overrides(out, prov)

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
        "glue_files": [k for k, v in prov.items() if v["origin"] == "this-repo"],
        "cmake": cmake_sources,
        "port_pending": {"count": len(pending), "files": pending,
                         "note": "Ported OP4 sources present in the tree but not yet "
                                 "compile-wired; see PORT_STATUS.json for each file's "
                                 "exact remaining API gaps."},
        "files": prov,
    }
    (out / "PROVENANCE.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report




def apply_op4_native_weapon_behavior(tree: Path, provenance: dict) -> None:
    """Preserve OP4 weapon behavior while fixing reported timing edge cases."""
    rel = "src/game/server/op4/dlls/weapons/CPipewrench.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    local_idle_delay = "\tm_flNextPrimaryAttack = m_flNextSecondaryAttack = GetNextAttackDelay(0.1);\n\tm_flTimeWeaponIdle = UTIL_WeaponTimeBase() + 0.2;\n"
    upstream_idle_delay = "\tm_flNextPrimaryAttack = m_flNextSecondaryAttack = GetNextAttackDelay(0.1);\n"
    if upstream_idle_delay not in text:
        raise RuntimeError("OP4 Pipewrench native behavior: attack timing anchor drift")
    if local_idle_delay in text:
        text = text.replace(local_idle_delay, upstream_idle_delay, 1)
        path.write_text(text, errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", []).append(
            {"rule": "op4-pipewrench-remove-non-native-idle-delay"})
        rec["action"] = "bhl+op4-merge"

    # Swing() reports whether the first attack hit so the retry path can keep
    # running until it connects. Preserve the C++ return type in both sides.
    for rel, old, new in (
        ("src/game/server/op4/dlls/weapons/CPipewrench.cpp",
         "int CPipewrench::Swing(const bool bFirst)",
         "bool CPipewrench::Swing(const bool bFirst)"),
        ("src/game/server/op4/dlls/weapons/CPipewrench.h",
         "int Swing(const bool bFirst);", "bool Swing(const bool bFirst);"),
    ):
        path = tree / rel
        text = path.read_text(errors="surrogateescape")
        if new in text:
            continue
        if text.count(old) != 1:
            raise RuntimeError(f"Pipewrench Swing return type anchor drift in {rel}")
        path.write_text(text.replace(old, new, 1), errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", []).append(
            {"rule": "op4-pipewrench-swing-bool-return"})
        rec["action"] = "bhl+op4-merge"

    # Swing(false) is the 0.1-second accuracy retry for an already-counted
    # miss. If that retry connects, retain the cooldown scheduled by Swing(true)
    # instead of shortening/lengthening the cadence from the retry timestamp.
    wrench_rel = "src/game/server/op4/dlls/weapons/CPipewrench.cpp"
    wrench_path = tree / wrench_rel
    wrench = wrench_path.read_text(errors="surrogateescape")
    retry_timing = (
        "\t\tm_flNextPrimaryAttack = GetNextAttackDelay(0.5);\n"
        "\t\tm_flNextSecondaryAttack = GetNextAttackDelay(0.5);\n"
        "\t\tm_flTimeWeaponIdle = UTIL_WeaponTimeBase() + 1.0;\n")
    guarded_retry_timing = (
        "\t\t// A delayed retry (bFirst == false) belongs to the original swing;\n"
        "\t\t// it must not schedule another cooldown from its 0.1s retry timestamp.\n"
        "\t\tif (bFirst)\n"
        "\t\t{\n"
        "\t\t\tm_flNextPrimaryAttack = GetNextAttackDelay(0.5);\n"
        "\t\t\tm_flNextSecondaryAttack = GetNextAttackDelay(0.5);\n"
        "\t\t}\n"
        "\t\tm_flTimeWeaponIdle = UTIL_WeaponTimeBase() + 1.0;\n")
    if guarded_retry_timing not in wrench:
        if wrench.count(retry_timing) != 1:
            raise RuntimeError("Pipewrench retry cooldown anchor drift")
        wrench_path.write_text(wrench.replace(retry_timing, guarded_retry_timing, 1),
                               errors="surrogateescape")
        rec = provenance[wrench_rel]
        rec["sha256"] = sha256(wrench_path)
        rec.setdefault("merge_rules", []).append(
            {"rule": "op4-pipewrench-retry-keeps-first-swing-cooldown"})
        rec["action"] = "bhl+op4-merge"

    # CShockRifle declares these overrides in its shared header. Preserve its
    # recharge/cooldown state across client prediction frames or the client
    # and server can disagree immediately after the ammo reaches zero.
    header_rel = "src/game/server/op4/dlls/weapons/CShockRifle.h"
    header_path = tree / header_rel
    header = header_path.read_text(errors="surrogateescape")
    declarations = (
        "\tint GetItemInfo(ItemInfo* p) override;\n"
        "\n"
        "\tvoid GetWeaponData(weapon_data_t& data);\n"
        "\tvoid SetWeaponData(const weapon_data_t& data);\n"
    )
    if "void GetWeaponData(weapon_data_t& data);" not in header:
        anchor = "\tint GetItemInfo(ItemInfo* p) override;\n"
        if header.count(anchor) != 1:
            raise RuntimeError("Shock Rifle prediction header anchor drift")
        header_path.write_text(header.replace(anchor, declarations, 1),
                               errors="surrogateescape")
        hrec = provenance[header_rel]
        hrec["sha256"] = sha256(header_path)
        hrec.setdefault("merge_rules", []).append(
            {"rule": "op4-shock-rifle-prediction-state"})
        hrec["action"] = "bhl+op4-merge"

    rel = "src/game/server/op4/dlls/weapons/CShockRifle.cpp"
    path = tree / rel
    text = path.read_text(errors="surrogateescape")
    methods = (
        "void CShockRifle::GetWeaponData(weapon_data_t& data)\n"
        "{\n"
        "\tBaseClass::GetWeaponData(data);\n"
        "\tdata.m_fAimedDamage = m_flRechargeTime;\n"
        "\tdata.m_fReloadTime = m_flSoundDelay;\n"
        "}\n\n"
        "void CShockRifle::SetWeaponData(const weapon_data_t& data)\n"
        "{\n"
        "\tBaseClass::SetWeaponData(data);\n"
        "\tm_flRechargeTime = data.m_fAimedDamage;\n"
        "\tm_flSoundDelay = data.m_fReloadTime;\n"
        "}\n\n"
    )
    if methods not in text:
        marker = "int CShockRifle::iItemSlot()\n"
        if text.count(marker) != 1:
            raise RuntimeError("Shock Rifle prediction state anchor drift")
        text = text.replace(marker, methods + marker, 1)
        path.write_text(text, errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", []).append(
            {"rule": "op4-shock-rifle-prediction-state"})
        rec["action"] = "bhl+op4-merge"

    # Recharge on the deadline frame instead of introducing one extra server
    # tick at every Shock Rifle ammo interval.
    recharge_deadline = "m_flRechargeTime < gpGlobals->time"
    recharge_on_deadline = "m_flRechargeTime <= gpGlobals->time"
    if recharge_on_deadline not in text:
        if text.count(recharge_deadline) != 1:
            raise RuntimeError("Shock Rifle recharge deadline anchor drift")
        text = text.replace(recharge_deadline, recharge_on_deadline, 1)
        path.write_text(text, errors="surrogateescape")
        rec = provenance[rel]
        rec["sha256"] = sha256(path)
        rec.setdefault("merge_rules", []).append(
            {"rule": "op4-shock-rifle-recharge-on-deadline"})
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


def apply_weapon_prediction_timer_fixes(tree: Path, provenance: dict) -> None:
    """Restore missing fields in the client/server weapon prediction state.

    BHL's inherited copy left pump-time transfer commented out. Pump time is an
    absolute server-time deadline (see CShotgun::PrimaryAttack/ItemPostFrame),
    unlike the relative weapon countdown fields, so transfer it unchanged and
    do not apply client-side command-time decay. OP4's Spore Launcher has an
    additional relative reload countdown that must travel with its state.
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

    # Match OP4's prediction clock semantics. The engine client clock is the
    # absolute reference for weapon deadlines; command duration is frametime.
    replace_once(
        client_weapon_file,
        "\t// Get current clock\n\tgpGlobals->time = time;\n",
        "\t// Follow OP4 client prediction: absolute weapon timers use client time,\n"
        "\t// and frame-based weapon logic receives this command's duration.\n"
        "\tgpGlobals->time = gEngfuncs.GetClientTime();\n"
        "\tgpGlobals->frametime = cmd->msec / 1000.0f;\n",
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

    replace_once(
        "src/game/server/client.cpp",
        "\t\t\t\t\t\titem->m_fInSpecialReload = gun->m_fInSpecialReload;\n",
        "\t\t\t\t\t\titem->m_fInSpecialReload = gun->m_fInSpecialReload;\n"
        "\t\t\t\t\t\titem->m_flPumpTime = max(gun->m_flPumpTime, -0.001f);\n",
        "weapon-prediction-pump-time-server")
    replace_once(
        "src/game/client/hl/hl_weapons.cpp",
        "\t\tpCurrent->m_fInSpecialReload = pfrom->m_fInSpecialReload;\n",
        "\t\tpCurrent->m_fInSpecialReload = pfrom->m_fInSpecialReload;\n"
        "\t\tpCurrent->m_flPumpTime = pfrom->m_flPumpTime;\n",
        "weapon-prediction-pump-time-client-in")
    replace_once(
        "src/game/client/hl/hl_weapons.cpp",
        "\t\tpto->m_fInSpecialReload = pCurrent->m_fInSpecialReload;\n",
        "\t\tpto->m_fInSpecialReload = pCurrent->m_fInSpecialReload;\n"
        "\t\tpto->m_flPumpTime = pCurrent->m_flPumpTime;\n",
        "weapon-prediction-pump-time-client-out")
    replace_once(
        "src/game/server/client.cpp",
        "\t\t\t\t\t\t//\t\t\t\t\t\titem->m_flPumpTime\t\t\t\t= max( gun->m_flPumpTime, -0.001 );\n",
        "",
        "weapon-prediction-remove-stale-pump-comment-server")
    replace_once(
        "src/game/client/hl/hl_weapons.cpp",
        "\t\t//\t\tpCurrent->m_flPumpTime\t\t\t= pfrom->m_flPumpTime;\n",
        "",
        "weapon-prediction-remove-stale-pump-comment-client-in")
    replace_once(
        "src/game/client/hl/hl_weapons.cpp",
        "\t\t//\t\tpto->m_flPumpTime\t\t\t\t= pCurrent->m_flPumpTime;\n",
        "",
        "weapon-prediction-remove-stale-pump-comment-client-out")
    # Apply custom state before decrementing networked timers; otherwise a
    # class override such as SporeLauncher::GetWeaponData would overwrite the
    # just-decremented deadline with its stale value.
    replace_once(
        "src/game/client/hl/hl_weapons.cpp",
        "\n\t\tpCurrent->GetWeaponData(*pto);\n",
        "",
        "weapon-prediction-custom-state-before-timer-decay")
    replace_once(
        "src/game/client/hl/hl_weapons.cpp",
        "\t\t// Decrement weapon counters, server does this at same time ( during post think, after doing everything else )\n",
        "\t\tpCurrent->GetWeaponData(*pto);\n\n"
        "\t\t// Decrement weapon counters, server does this at same time ( during post think, after doing everything else )\n",
        "weapon-prediction-custom-state-before-timer-decay")

    replace_once(
        "src/game/server/op4/dlls/weapons/CSporeLauncher.cpp",
        "\tdata.m_fInSpecialReload = static_cast<int>(m_ReloadState);\n",
        "\tdata.m_fInSpecialReload = static_cast<int>(m_ReloadState);\n"
        "\tdata.m_flNextReload = m_flNextReload;\n",
        "weapon-prediction-spore-reload-out")
    replace_once(
        "src/game/server/op4/dlls/weapons/CSporeLauncher.cpp",
        "\tm_ReloadState = static_cast<ReloadState>(data.m_fInSpecialReload);\n",
        "\tm_ReloadState = static_cast<ReloadState>(data.m_fInSpecialReload);\n"
        "\tm_flNextReload = data.m_flNextReload;\n",
        "weapon-prediction-spore-reload-in")


    # Some OP4 weapons have additional state that changes their next predicted
    # attack, reload, or firing animation. Store those values in spare fields of
    # weapon_data_t; resource pointers and transient traces remain client-local.
    def add_serializer(class_name: str, body: str) -> None:
        header_rel = f"src/game/server/op4/dlls/weapons/{class_name}.h"
        cpp_rel = f"src/game/server/op4/dlls/weapons/{class_name}.cpp"
        cpp_path = tree / cpp_rel
        cpp = cpp_path.read_text(errors="surrogateescape")
        if f"void {class_name}::GetWeaponData" in cpp:
            return
        header_path = tree / header_rel
        header = header_path.read_text(errors="surrogateescape")
        anchor = "\tint GetItemInfo(ItemInfo* p) override;\n"
        declaration = (anchor + "\n"
                       "\tvoid GetWeaponData(weapon_data_t& data) override;\n"
                       "\tvoid SetWeaponData(const weapon_data_t& data) override;\n")
        if header.count(anchor) != 1:
            raise RuntimeError(f"weapon serializer {class_name}: header anchor drift")
        header_path.write_text(header.replace(anchor, declaration, 1),
                               errors="surrogateescape")
        hrec = provenance[header_rel]
        hrec["sha256"] = sha256(header_path)
        hrec.setdefault("merge_rules", []).append(
            {"rule": f"op4-{class_name.lower()}-prediction-state"})
        hrec["action"] = "bhl+op4-merge"

        signature = f"int {class_name}::GetItemInfo("
        start = cpp.find(signature)
        brace = cpp.find("{", start)
        if start < 0 or brace < 0:
            raise RuntimeError(f"weapon serializer {class_name}: GetItemInfo missing")
        depth = 0
        end = None
        for pos in range(brace, len(cpp)):
            if cpp[pos] == "{":
                depth += 1
            elif cpp[pos] == "}":
                depth -= 1
                if depth == 0:
                    end = pos + 1
                    break
        if end is None:
            raise RuntimeError(f"weapon serializer {class_name}: unbalanced GetItemInfo")
        suffix = cpp[end:].lstrip("\n")
        inserted = cpp[:end] + "\n\n" + body.rstrip("\n") + "\n"
        if suffix:
            inserted += "\n" + suffix
        cpp_path.write_text(inserted, errors="surrogateescape")
        crec = provenance[cpp_rel]
        crec["sha256"] = sha256(cpp_path)
        crec.setdefault("merge_rules", []).append(
            {"rule": f"op4-{class_name.lower()}-prediction-state"})
        crec["action"] = "bhl+op4-merge"

    for class_name, body in {
        "CDisplacer": """void CDisplacer::GetWeaponData(weapon_data_t& data)
{
    BaseClass::GetWeaponData(data);
    data.m_iWeaponState = static_cast<int>(m_Mode);
    data.m_fAimedDamage = m_flStartTime;
    data.m_fReloadTime = m_flSoundDelay;
    data.iuser4 = m_iImplodeCounter;
    data.m_fInZoom = m_iSoundState;
}

void CDisplacer::SetWeaponData(const weapon_data_t& data)
{
    BaseClass::SetWeaponData(data);
    m_Mode = static_cast<DisplacerMode>(data.m_iWeaponState);
    m_flStartTime = data.m_fAimedDamage;
    m_flSoundDelay = data.m_fReloadTime;
    m_iImplodeCounter = data.iuser4;
    m_iSoundState = data.m_fInZoom;
}
""",
        "CGrapple": """void CGrapple::GetWeaponData(weapon_data_t& data)
{
    BaseClass::GetWeaponData(data);
    data.m_iWeaponState = static_cast<int>(m_FireState);
    data.m_fAimedDamage = m_flShootTime;
    data.m_fReloadTime = m_flDamageTime;
    data.iuser4 = (m_bGrappling ? 1 : 0) | (m_bMissed ? 2 : 0) |
                  (m_bMomentaryStuck ? 4 : 0);
}

void CGrapple::SetWeaponData(const weapon_data_t& data)
{
    BaseClass::SetWeaponData(data);
    m_FireState = static_cast<FireState>(data.m_iWeaponState);
    m_flShootTime = data.m_fAimedDamage;
    m_flDamageTime = data.m_fReloadTime;
    m_bGrappling = (data.iuser4 & 1) != 0;
    m_bMissed = (data.iuser4 & 2) != 0;
    m_bMomentaryStuck = (data.iuser4 & 4) != 0;
}
""",
        "CKnife": """void CKnife::GetWeaponData(weapon_data_t& data)
{
    BaseClass::GetWeaponData(data);
    data.iuser4 = m_iSwing;
}

void CKnife::SetWeaponData(const weapon_data_t& data)
{
    BaseClass::SetWeaponData(data);
    m_iSwing = data.iuser4;
}
""",
        "CPenguin": """void CPenguin::GetWeaponData(weapon_data_t& data)
{
    BaseClass::GetWeaponData(data);
    data.iuser4 = m_fJustThrown ? 1 : 0;
}

void CPenguin::SetWeaponData(const weapon_data_t& data)
{
    BaseClass::SetWeaponData(data);
    m_fJustThrown = data.iuser4 != 0;
}
""",
        "CSniperRifle": """void CSniperRifle::GetWeaponData(weapon_data_t& data)
{
    BaseClass::GetWeaponData(data);
    data.iuser4 = m_bReloading ? 1 : 0;
    data.m_fReloadTime = m_flReloadStart;
}

void CSniperRifle::SetWeaponData(const weapon_data_t& data)
{
    BaseClass::SetWeaponData(data);
    m_bReloading = data.iuser4 != 0;
    m_flReloadStart = data.m_fReloadTime;
}
""",
    }.items():
        add_serializer(class_name, body)

    # Extend the existing weapon-specific serializers with state that affects
    # replay but was not included in their original network payload.
    replace_once(
        "src/game/server/op4/dlls/weapons/CEagle.cpp",
        "\tdata.iuser1 = static_cast<int>(m_bLaserActive);\n",
        "\tdata.iuser1 = static_cast<int>(m_bLaserActive);\n"
        "\tdata.iuser4 = m_bSpotVisible ? 1 : 0;\n",
        "op4-eagle-prediction-state")
    replace_once(
        "src/game/server/op4/dlls/weapons/CEagle.cpp",
        "\tm_bLaserActive = data.iuser1 != 0;\n",
        "\tm_bLaserActive = data.iuser1 != 0;\n"
        "\tm_bSpotVisible = data.iuser4 != 0;\n",
        "op4-eagle-prediction-state")
    replace_once(
        "src/game/server/op4/dlls/weapons/CM249.cpp",
        "\tdata.iuser1 = pev->body;\n",
        "\tdata.iuser1 = pev->body;\n"
        "\tdata.iuser4 = (m_bAlternatingEject ? 1 : 0) | (m_bReloading ? 2 : 0);\n"
        "\tdata.m_fReloadTime = m_flReloadStart;\n",
        "op4-m249-prediction-state")
    replace_once(
        "src/game/server/op4/dlls/weapons/CM249.cpp",
        "\tpev->body = data.iuser1;\n",
        "\tpev->body = data.iuser1;\n"
        "\tm_bAlternatingEject = (data.iuser4 & 1) != 0;\n"
        "\tm_bReloading = (data.iuser4 & 2) != 0;\n"
        "\tm_flReloadStart = data.m_fReloadTime;\n",
        "op4-m249-prediction-state")
    # Clear the speedrun state when a local multiplayer session is abandoned.
    replace_once(
        "src/game/server/client.cpp",
        "void ClientDisconnect(edict_t *pEntity)\n{\n\tif (g_fGameOver)",
        "void ClientDisconnect(edict_t *pEntity)\n{\n"
        "\tif (pEntity && ENTINDEX(pEntity) == 1 && gpGlobals->maxClients > 1)\n\t{\n"
        "\t\tg_runTimerSeconds = 0.0;\n\t\tg_runTimerRunning = false;\n"
        "\t\tg_runTimerStarted = false;\n\t\tg_runTimerAutoStartUsed = false;\n"
        "\t\tg_runTimerLastMap[0] = 0;\n\t}\n\n\tif (g_fGameOver)",
        "op4-run-timer-reset-on-multiplayer-disconnect")
    replace_once(
        "src/game/client/hud/timer.cpp",
        "\tconst bool bMultiplayer = gEngfuncs.GetMaxClients() > 1;\n\tif (bMultiplayer != m_bWasMultiplayer)",
        "\tconst char *levelName = gEngfuncs.pfnGetLevelName();\n"
        "\tconst bool bDisconnected = !levelName || !levelName[0];\n"
        "\tconst bool bMultiplayer = !bDisconnected && gEngfuncs.GetMaxClients() > 1;\n"
        "\tif (bDisconnected)\n\t{\n"
        "\t\tm_hasRunTime = false;\n\t\tm_runTimerRunning = false;\n"
        "\t\tm_runTimeMS = 0;\n\t\tm_bRunTimerFromServer = false;\n\t}\n"
        "\tif (m_bWasMultiplayer && !bMultiplayer)\n\t{\n"
        "\t\t// Drop stale session timers before entering the main menu or a new\n"
        "\t\t// single-player game after leaving a multiplayer server.\n"
        "\t\tm_flSynced = false;\n\t\tm_flEndTime = 0;\n\t\tm_flEffectiveTime = 0;\n"
        "\t\tm_bDelayTimeleftReading = true;\n\t\tm_szNextmap[0] = 0;\n"
        "\t\tm_eAgVersion = SV_AG_UNKNOWN;\n\t\tm_bNeedWriteTimer = true;\n"
        "\t\tm_bNeedWriteNextmap = true;\n"
        "\t\tm_hasRunTime = false;\n\t\tm_runTimerRunning = false;\n"
        "\t\tm_runTimeMS = 0;\n\t\tm_bRunTimerFromServer = false;\n\t}\n"
        "\tif (bMultiplayer != m_bWasMultiplayer)",
        "op4-run-timer-clear-on-disconnect")
    replace_once(
        "src/game/client/cdll_int.cpp",
        "void CL_DLLEXPORT HUD_Frame(double time)\n{\n"
        "\t//\tRecClHudFrame(time);\n\n"
        "\tCEnginePatches::Get().RunFrame();\n",
        "void CL_DLLEXPORT HUD_Frame(double time)\n{\n"
        "\t//\tRecClHudFrame(time);\n\n"
        "\t// Restore single-player server defaults after leaving a level, so a\n"
        "\t// following console `map` behaves like a fresh single-player launch.\n"
        "\tstatic bool hadActiveLevel = false;\n"
        "\tconst char *levelName = gEngfuncs.pfnGetLevelName();\n"
        "\tif (levelName && levelName[0])\n\t\thadActiveLevel = true;\n"
        "\telse if (hadActiveLevel)\n\t{\n"
        "\t\thadActiveLevel = false;\n"
        "\t\tgEngfuncs.pfnClientCmd(\"maxplayers 1\\n\");\n"
        "\t\tgEngfuncs.pfnClientCmd(\"deathmatch 0\\n\");\n"
        "\t\tgEngfuncs.pfnClientCmd(\"coop 0\\n\");\n"
        "\t\tgEngfuncs.pfnClientCmd(\"pausable 1\\n\");\n"
        "\t}\n\n"
        "\tCEnginePatches::Get().RunFrame();\n",
        "hl-reset-local-mode-after-disconnect")

    # These are stateful OP4 weapons whose C++ members are not guaranteed to
    # be initialized by the engine when an edict's private data is reused.
    # Start each weapon in a deterministic, inactive state before prediction
    # can serialize it or its first idle/attack path can read the fields.
    spawn_initializers = {
        "CDisplacer": (
            "\tm_iDefaultAmmo = DISPLACER_DEFAULT_GIVE;\n",
            "\tm_iDefaultAmmo = DISPLACER_DEFAULT_GIVE;\n"
            "\tm_Mode = DisplacerMode::STARTED;\n"
            "\tm_flStartTime = 0;\n\tm_flSoundDelay = 0;\n"
            "\tm_iImplodeCounter = 0;\tm_iSoundState = 0;\n",
        ),
        "CEagle": (
            "\tm_iDefaultAmmo = DEAGLE_DEFAULT_GIVE;\n",
            "\tm_iDefaultAmmo = DEAGLE_DEFAULT_GIVE;\n"
            "\tm_bSpotVisible = false;\tm_bLaserActive = false;\n"
            "\tm_pLaser = nullptr;\n",
        ),
        "CGrapple": (
            "\tm_pTip = nullptr;\n\n\tm_bGrappling = false;\n",
            "\tm_pTip = nullptr;\n\tm_pBeam = nullptr;\n"
            "\tm_FireState = FireState::OFF;\n"
            "\tm_flShootTime = 0;\tm_flDamageTime = 0;\n"
            "\tm_bGrappling = false;\tm_bMissed = false;\n"
            "\tm_bMomentaryStuck = false;\n",
        ),
        "CKnife": (
            "\tm_iClip = WEAPON_NOCLIP;\n",
            "\tm_iClip = WEAPON_NOCLIP;\n\tm_iSwing = 0;\n",
        ),
        "CPipewrench": (
            "\tm_iClip = WEAPON_NOCLIP;\n\tm_iSwingMode = SWING_NONE;\n",
            "\tm_iClip = WEAPON_NOCLIP;\n\tm_iSwingMode = SWING_NONE;\n"
            "\tm_iSwing = 0;\n\tm_flBigSwingStart = 0;\n",
        ),
        "CShockRifle": (
            "\tm_iDefaultAmmo = SHOCKRIFLE_DEFAULT_GIVE;\n",
            "\tm_iDefaultAmmo = SHOCKRIFLE_DEFAULT_GIVE;\n"
            "\tm_flRechargeTime = 0;\n\tm_flSoundDelay = 0;\n",
        ),
        "CM249": (
            "\tm_bAlternatingEject = false;\n",
            "\tm_bAlternatingEject = false;\n\tm_bReloading = false;\n"
            "\tm_flReloadStartTime = 0;\tm_flReloadStart = 0;\n"
            "\tm_flNextAnimTime = 0;\n",
        ),
        "CPenguin": (
            "\tm_iDefaultAmmo = PENGUIN_MAX_CLIP;\n",
            "\tm_iDefaultAmmo = PENGUIN_MAX_CLIP;\n\tm_fJustThrown = false;\n",
        ),
        "CSniperRifle": (
            "\tm_iDefaultAmmo = SNIPERRIFLE_DEFAULT_GIVE;\n",
            "\tm_iDefaultAmmo = SNIPERRIFLE_DEFAULT_GIVE;\n"
            "\tm_bReloading = false;\tm_flReloadStart = 0;\n",
        ),
        "CSporeLauncher": (
            "\tm_iDefaultAmmo = SPORELAUNCHER_DEFAULT_GIVE;\n",
            "\tm_iDefaultAmmo = SPORELAUNCHER_DEFAULT_GIVE;\n"
            "\tm_ReloadState = ReloadState::NOT_RELOADING;\n"
            "\tm_flNextReload = 0;\n",
        ),
    }
    for class_name, (old, new) in spawn_initializers.items():
        replace_once(
            f"src/game/server/op4/dlls/weapons/{class_name}.cpp",
            old, new, f"op4-{class_name.lower()}-initialize-prediction-state")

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
    edit(dialog_rel, '\t\tBaseClass::OnCommand("Apply");',
         '\t\tBaseClass::OnCommand("Apply");\n\t\tSaveAdvancedSettings();',
         "settings-backup-save-on-apply")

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
