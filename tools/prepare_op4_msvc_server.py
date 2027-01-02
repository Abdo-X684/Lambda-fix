#!/usr/bin/env python3
"""Prepare a full Opposing-Force server source tree for an MSVC/Win32 build.

The package needs OP4's *real* server DLL, not BugfixedHL's Half-Life server
with a handful of OP4 weapons. This script starts from the pinned clean
``halflife-op4-updated`` SDK and adds the BHL server cvars and speedrun hooks.
It preserves the upstream OP4 Updated ``impulse 101`` implementation verbatim:
no Penguin grant and no extra ammunition overrides.

It does not build the DLL: CI does that with MSVC. ``--check`` prepares the
tree in a temporary directory and verifies every patch without MSVC.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPSTREAM = ROOT / ".cache/upstreams/op4"
INTEGRATION = ROOT / "integration/op4_server"
SPEEDRUN = ROOT / "src/speedrun"


def replace_exact(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one match, found {count}")
    return text.replace(old, new, 1)


ROPE_PRE_THINK_BLOCK = (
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


ROPE_POST_THINK_PIN = (
    "\tif ((m_afPhysicsFlags & PFLAG_ONROPE) != 0 && m_pRope)\n"
    "\t{\n"
    "\t\t// PM_Move runs between PreThink and PostThink. Keep the authoritative\n"
    "\t\t// rope position so movement cannot pull the player off the rope.\n"
    "\t\tpev->velocity = g_vecZero;\n"
    "\t\tpev->origin = m_pRope->GetAttachedObjectsPosition();\n"
    "\t}\n\n"
)

def prepare(out: Path) -> None:
    if not UPSTREAM.is_dir():
        raise SystemExit("clean OP4 SDK missing (run: make fetch)")
    if not INTEGRATION.is_dir():
        raise SystemExit("integration/op4_server/ missing")
    if out.exists():
        shutil.rmtree(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(UPSTREAM, out, ignore=shutil.ignore_patterns(".git"))

    # Prevent startup null dereferences in the actual OP4 DLL shipped by the
    # Windows package (the BHL server tree is built separately and does not
    # provide these guards to gearbox_addon/dlls/opfor.dll).
    world = out / "dlls/world.cpp"
    text = world.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        '\tg_pGameRules = InstallGameRules(this);\n',
        '\tg_pGameRules = InstallGameRules(this);\n'
        '\tif (!g_pGameRules)\n'
        '\t{\n'
        '\t\tALERT(at_error, "Could not install game rules; aborting world precache\\n");\n'
        '\t\treturn;\n'
        '\t}\n'
        '\t// The shipped OP4 DLL is built from this upstream tree, not the BHL\n'
        '\t// world.cpp. Apply the shared rules-based pause policy before the first frame.\n'
        '\tg_pGameRules->EnforcePausePolicy();\n',
        "dlls/world.cpp game-rules startup guard and pause policy")
    text = replace_exact(
        text,
        '\tPrecache();\n\tCItemCTF::m_pLastSpawn = nullptr;\n\n'
        '\tif (g_pGameRules->IsCTF())',
        '\tPrecache();\n'
        '\tif (!g_pGameRules)\n'
        '\t{\n'
        '\t\tALERT(at_error, "World spawn aborted: game rules are unavailable\\n");\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tCItemCTF::m_pLastSpawn = nullptr;\n\n'
        '\tif (g_pGameRules->IsCTF())',
        "dlls/world.cpp post-precache game-rules guard")
    text = replace_exact(
        text,
        '\tpSoundEnt = GetClassPtr((CSoundEnt*)NULL);\n'
        '\tpSoundEnt->Spawn();\n\n'
        '\tif (!pSoundEnt)\n\t{\n'
        '\t\tALERT(at_console, "**COULD NOT CREATE SOUNDENT**\\n");\n'
        '\t}\n',
        '\tpSoundEnt = GetClassPtr((CSoundEnt*)NULL);\n'
        '\tif (!pSoundEnt)\n'
        '\t{\n'
        '\t\tALERT(at_error, "Could not create sound entity; aborting world precache\\n");\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tpSoundEnt->Spawn();\n',
        "dlls/world.cpp sound-entity guard")
    text = replace_exact(
        text,
        '\tCVAR_SET_STRING("sv_gravity", "800"); // 67ft/sec\n'
        '\tCVAR_SET_STRING("sv_stepsize", "18");\n',
        '\tCVAR_SET_STRING("sv_gravity", "800"); // 67ft/sec\n'
        '\tCVAR_SET_STRING("sv_stepsize", "18");\n'
        '\t// Single-player must not keep the sv_maxspeed of a server joined\n'
        '\t// earlier; restore the default OP4 walk speed on every map.\n'
        '\tif (gpGlobals->deathmatch == 0 && gpGlobals->coop == 0 && gpGlobals->maxClients <= 1)\n'
        '\t{\n'
        '\t\tCVAR_SET_STRING("sv_maxspeed", "320");\n'
        '\t}\n',
        "dlls/world.cpp single-player maxspeed reset")
    world.write_text(text, encoding="utf-8")

    # Share pause classification/enforcement across the actual OP4 server rules.
    # These helpers are deliberately non-virtual and add no instance state.
    rules_header = out / "dlls/gamerules.h"
    header_text = rules_header.read_text(encoding="utf-8")
    header_text, count = re.subn(
        r"(^\s*virtual void Think\(\) = 0;[^\n]*\n)",
        r"\1\tbool ShouldAllowPause();\n\tvoid EnforcePausePolicy();\n",
        header_text,
        count=1,
        flags=re.MULTILINE)
    if count != 1:
        raise SystemExit("gamerules.h: expected one CGameRules::Think declaration")
    rules_header.write_text(header_text, encoding="utf-8")

    gamerules = out / "dlls/gamerules.cpp"
    rules_text = gamerules.read_text(encoding="utf-8")
    install_anchor = "CGameRules* InstallGameRules(CBaseEntity* pWorld)\n{"
    helpers = (
        "bool CGameRules::ShouldAllowPause()\n{\n"
        "\treturn !IsMultiplayer();\n"
        "}\n\n"
        "void CGameRules::EnforcePausePolicy()\n{\n"
        "\tconst float shouldBePausable = ShouldAllowPause() ? 1.0f : 0.0f;\n"
        "\tconst cvar_t* pausable = CVAR_GET_POINTER(\"pausable\");\n"
        "\tif (!pausable || pausable->value != shouldBePausable)\n"
        "\t{\n"
        "\t\tCVAR_SET_FLOAT(\"pausable\", shouldBePausable);\n"
        "\t}\n"
        "}\n\n")
    rules_text = replace_exact(
        rules_text,
        install_anchor,
        helpers + install_anchor,
        "gamerules.cpp shared pause-policy helpers")
    gamerules.write_text(rules_text, encoding="utf-8")

    # The upstream rules classes each implement Think independently (some do
    # not call their base Think), so enforce once at entry in every mode.
    for rel, signature in (
        ("dlls/singleplay_gamerules.cpp", "void CHalfLifeRules::Think()"),
        ("dlls/multiplay_gamerules.cpp", "void CHalfLifeMultiplay::Think()"),
        ("dlls/teamplay_gamerules.cpp", "void CHalfLifeTeamplay::Think()"),
        ("dlls/coopplay_gamerules.cpp", "void CHalfLifeCoopplay::Think()"),
        ("dlls/ctf/ctfplay_gamerules.cpp", "void CHalfLifeCTFplay::Think()"),
    ):
        source = out / rel
        # Preserve the upstream file's original newlines (CRLF on Windows
        # checkouts). Path.write_text() would rewrite every line ending and make
        # the exact OP4 Updated comparison fail on the Windows runner only.
        source_text = source.read_bytes().decode("utf-8")
        pattern = rf"({re.escape(signature)}\s*\{{\s*\n)"
        source_text, count = re.subn(pattern, r"\1\tEnforcePausePolicy();\n", source_text, count=1)
        if count != 1:
            raise SystemExit(f"{rel}: could not patch {signature}")
        source.write_bytes(source_text.encode("utf-8"))

    player = out / "dlls/player.cpp"
    text = player.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        'void CBasePlayer::Spawn()\n{\n\tm_flStartCharge = gpGlobals->time;',
        'void CBasePlayer::Spawn()\n{\n'
        '\tif (!g_pGameRules)\n'
        '\t{\n'
        '\t\tALERT(at_error, "Player spawn skipped: game rules are unavailable\\n");\n'
        '\t\tpev->solid = SOLID_NOT;\n'
        '\t\tpev->movetype = MOVETYPE_NONE;\n'
        '\t\tpev->takedamage = DAMAGE_NO;\n'
        '\t\treturn;\n'
        '\t}\n\n'
        '\tm_flStartCharge = gpGlobals->time;',
        "dlls/player.cpp game-rules spawn guard")
    text = replace_exact(
        text,
        '\t\tm_iHideHUD &= ~(HIDEHUD_HEALTH | HIDEHUD_WEAPONS);\n'
        '\t\tm_afPhysicsFlags &= PFLAG_OBSERVER;\n',
        '\t\tm_iHideHUD &= ~(HIDEHUD_HEALTH | HIDEHUD_WEAPONS);\n'
        '\t\tm_afPhysicsFlags &= ~PFLAG_OBSERVER;\n',
        "dlls/player.cpp clear observer physics state after CTF character selection")
    # Rope controls: W climbs up, S climbs down, A/D swing, Space jumps off,
    # Use releases. The old OP4 code required looking up or down past 45 degrees
    # before W/S did anything, which made the lower rope impossible to descend.
    rope_start = text.find("\t//We're on a rope. - Solokiller\n")
    rope_end = text.find("\n\t// Train speed control\n", rope_start)
    if rope_start < 0 or rope_end < 0:
        raise SystemExit("dlls/player.cpp: rope PreThink block markers not found")
    text = text[:rope_start] + ROPE_PRE_THINK_BLOCK + text[rope_end:]
    # PreThink pins the rope position, but PM_Move runs afterwards. Pin again in
    # PostThink so the origin sent to the client is exactly the rope position.
    text = replace_exact(
        text,
        "void CBasePlayer::PostThink()\n{\n",
        "void CBasePlayer::PostThink()\n{\n" + ROPE_POST_THINK_PIN,
        "dlls/player.cpp rope position pin in PostThink")
    player.write_text(text, encoding="utf-8")

    # BHL server systems + speedrun core.
    for name in ("bhl_server.cpp", "bhl_server.h", "bhl_systems.h",
                 "sr_server.cpp", "sr_server.h"):
        shutil.copy2(INTEGRATION / name, out / "dlls" / name)
    for name in ("sr_core.cpp", "sr_core.h", "sr_route_data.h"):
        shutil.copy2(SPEEDRUN / name, out / "game_shared" / name)

    # Register BHL/speedrun systems only after OP4 has finished spawning and
    # activating every map entity. CWorld::Spawn runs much earlier, while the
    # world is still in its Precache lifecycle and user messages are not linked.
    world = out / "dlls/world.cpp"
    text = world.read_text(encoding="utf-8")
    if '#include "bhl_systems.h"' in text or '#include "sr_server.h"' in text:
        raise SystemExit("dlls/world.cpp unexpectedly contains early server hooks")
    if "SR_Server_OnMapSpawn" in text or "BHL_Server_Init" in text:
        raise SystemExit("dlls/world.cpp must not run integrations during CWorld::Spawn")

    client = out / "dlls/client.cpp"
    text = client.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        '#include "extdll.h"\n#include "util.h"',
        '#include "extdll.h"\n#include "bhl_systems.h"\n'
        '#include "sr_server.h"\n#include "util.h"',
        "dlls/client.cpp includes")
    text = replace_exact(
        text,
        "\tpPlayer->Spawn();\n\n\t// Reset interpolation during first frame",
        "\tpPlayer->Spawn();\n\tSR_Server_OnClientPutInServer(pEntity);\n\n"
        "\t// Reset interpolation during first frame",
        "dlls/client.cpp player hook")
    text = replace_exact(
        text,
        "\t// Link user messages here to make sure first client can get them...\n"
        "\tLinkUserMessages();\n}",
        "\t// Link user messages here to make sure first client can get them...\n"
        "\tLinkUserMessages();\n\n"
        "\t// Engine/API-dependent integration is safe after map activation and\n"
        "\t// user-message registration, unlike the earlier CWorld::Spawn hook.\n"
        "\tBHL_Server_Init();\n"
        "\tSR_Server_OnMapSpawn(STRING(gpGlobals->mapname));\n}",
        "dlls/client.cpp post-activation server hook")
    client.write_text(text, encoding="utf-8")

    messages = out / "dlls/UserMessages.cpp"
    text = messages.read_text(encoding="utf-8")
    needle = '\tgmsgShowGameTitle = REG_USER_MSG("GameTitle", 1);\n'
    text = replace_exact(
        text, needle,
        needle + '\textern int gmsgSRSplit;\n'
        '\tgmsgSRSplit = REG_USER_MSG("SRSplit", -1);\n'
        '\textern int gmsgRunTimer;\n'
        '\tgmsgRunTimer = REG_USER_MSG("RunTimer", 5);\n'
        '\textern int gmsgShowTriggers;\n'
        '\tgmsgShowTriggers = REG_USER_MSG("ShowTrigger", -1);\n'
        '\textern int gmsgTimer;\n'
        '\tgmsgTimer = REG_USER_MSG("Timer", 8);\n'
        '\textern int gmsgRopeState;\n'
        '\tgmsgRopeState = REG_USER_MSG("RopeState", 1);\n',
        "dlls/UserMessages.cpp SRSplit, RunTimer, ShowTrigger, Timer and RopeState")
    messages.write_text(text, encoding="utf-8")

    # Single-player campaign run timer hooks in the actual OP4 server tree.
    client_src = out / "dlls/client.cpp"
    text = client_src.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        "void ClientDisconnect(edict_t* pEntity)\n{\n",
        "void ClientDisconnect(edict_t* pEntity)\n{\n"
        "\tSR_Server_OnClientDisconnect(pEntity);\n",
        "dlls/client.cpp run timer disconnect reset")
    text = replace_exact(
        text,
        "void ClientCommand(edict_t* pEntity)\n{\n"
        "\tconst char* pcmd = CMD_ARGV(0);\n",
        "void ClientCommand(edict_t* pEntity)\n{\n"
        "\tconst char* pcmd = CMD_ARGV(0);\n"
        "\tif (SR_Server_RunTimer_ClientCommand(pEntity, pcmd))\n"
        "\t\treturn;\n",
        "dlls/client.cpp run timer commands")
    text = replace_exact(
        text,
        "void StartFrame()\n{\n",
        "void StartFrame()\n{\n"
        "\tSR_Server_MatchTimer_StartFrame();\n"
        "\tSR_Server_RunTimer_StartFrame();\n"
        "\tSR_Server_RopeState_StartFrame();\n"
        "\tSR_Server_Triggers_StartFrame();\n",
        "dlls/client.cpp match timer, run timer, rope state and trigger frame update")
    include_needle = '#include "bhl_systems.h"\n#include "sr_server.h"\n'
    if include_needle not in text:
        text = replace_exact(
            text,
            '#include "UserMessages.h"\n',
            '#include "UserMessages.h"\n#include "sr_server.h"\n',
            "dlls/client.cpp sr_server include")
    text = replace_exact(
        text,
        "\tauto player = GetClassPtr((CBasePlayer*)&pEntity->v);\n",
        "\tauto player = GetClassPtr((CBasePlayer*)&pEntity->v);\n"
        "\tplayer->SetObjectBoostFromUserinfo(infobuffer);\n"
        "\tplayer->SetBhopCapFromUserinfo(infobuffer);\n",
        "dlls/client.cpp user preference userinfo sync")
    text = replace_exact(
        text,
        "\t\t\t\t\t\tgun->GetWeaponData(*item);\n",
        "\t\t\t\t\t\tgun->GetWeaponData(*item);\n"
        "\t\t\t\t\t\titem->fuser4 = gun->GetPredictedRechargeTime();\n",
        "dlls/client.cpp shock recharge prediction sync")
    client_src.write_text(text, encoding="utf-8")

    weapons_header = out / "dlls/weapons.h"
    text = weapons_header.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        "\tvirtual void SetWeaponData(const weapon_data_t& data) {}\n",
        "\tvirtual void SetWeaponData(const weapon_data_t& data) {}\n"
        "\tvirtual float GetPredictedRechargeTime() const { return 0.0f; }\n"
        "\tvirtual void SetPredictedRechargeTime(float flTime) {}\n",
        "dlls/weapons.h shock recharge base virtuals")
    weapons_header.write_text(text, encoding="utf-8")

    shock_header = out / "dlls/weapons/CShockRifle.h"
    text = shock_header.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        "\tbool GetItemInfo(ItemInfo* p) override;\n",
        "\tbool GetItemInfo(ItemInfo* p) override;\n\n"
        "\tfloat GetPredictedRechargeTime() const override { return m_flRechargeTime; }\n"
        "\tvoid SetPredictedRechargeTime(float flTime) override { m_flRechargeTime = flTime; }\n",
        "dlls/weapons/CShockRifle.h shock recharge accessors")
    shock_header.write_text(text, encoding="utf-8")

    # The client no longer predicts CShockRifle shots (its recharge deadline is
    # server-authoritative). The server must therefore always send the fire
    # event to the shooting player; FEV_NOTHOST hid the real shot's animation
    # and sound whenever client prediction was out of sync at zero ammo.
    shock_source = out / "dlls/weapons/CShockRifle.cpp"
    text = shock_source.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        "\tint flags;\n\n"
        "#if defined(CLIENT_WEAPONS)\n"
        "\tflags = UTIL_DefaultPlaybackFlags();\n"
        "#else\n"
        "\tflags = 0;\n"
        "#endif\n\n"
        "\tPLAYBACK_EVENT(flags, m_pPlayer->edict(), m_usShockRifle);\n",
        "\t// Shock Rifle firing is not predicted on the client in this build (its\n"
        "\t// recharge deadline is server-authoritative), so always send the fire\n"
        "\t// event to the shooting player. FEV_NOTHOST hid the real shot's\n"
        "\t// animation and sound when prediction was out of sync at zero ammo.\n"
        "\tPLAYBACK_EVENT(0, m_pPlayer->edict(), m_usShockRifle);\n",
        "dlls/weapons/CShockRifle.cpp authoritative fire event")
    shock_source.write_text(text, encoding="utf-8")

    # LF-OBJECT-BOOST-TOGGLE: mirror the client's Advanced Options preference
    # into the player's physics info string ("ob") so both movement code and
    # func_pushable can switch behavior per player at runtime.
    player_header = out / "dlls/player.h"
    text = player_header.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        "\tvoid SetPrefsFromUserinfo(char* infobuffer);\n",
        "\tvoid SetPrefsFromUserinfo(char* infobuffer);\n"
        "\tvoid SetObjectBoostFromUserinfo(char* infobuffer);\n"
        "\tvoid SetBhopCapFromUserinfo(char* infobuffer);\n",
        "dlls/player.h user preference declarations")
    player_header.write_text(text, encoding="utf-8")

    player = out / "dlls/player.cpp"
    text = player.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        "void CBasePlayer::SetPrefsFromUserinfo(char* infobuffer)\n{\n",
        "void CBasePlayer::SetObjectBoostFromUserinfo(char* infobuffer)\n{\n"
        "\tconst char* value = infobuffer ? g_engfuncs.pfnInfoKeyValue(infobuffer, \"cl_object_boost\") : NULL;\n"
        "\tconst bool enabled = value == NULL || *value == '\\0' || atoi(value) != 0;\n"
        "\tg_engfuncs.pfnSetPhysicsKeyValue(edict(), \"ob\", enabled ? \"1\" : \"0\");\n"
        "}\n\n"
        "void CBasePlayer::SetPrefsFromUserinfo(char* infobuffer)\n{\n",
        "dlls/player.cpp Object Boost physics key setter")
    text = replace_exact(
        text,
        "void CBasePlayer::SetPrefsFromUserinfo(char* infobuffer)\n{\n",
        "void CBasePlayer::SetBhopCapFromUserinfo(char* infobuffer)\n{\n"
        "\tconst char* value = infobuffer ? g_engfuncs.pfnInfoKeyValue(infobuffer, \"cl_bhopcap\") : NULL;\n"
        "\tconst int mode = (value && *value) ? atoi(value) : 2;\n"
        "\tbool allowBunnyHopping;\n"
        "\tif (mode == 0)\n"
        "\t\tallowBunnyHopping = true;\n"
        "\telse if (mode == 1)\n"
        "\t\tallowBunnyHopping = false;\n"
        "\telse\n"
        "\t\tallowBunnyHopping = sv_allowbunnyhopping.value != 0;\n"
        "\tg_engfuncs.pfnSetPhysicsKeyValue(edict(), \"bj\", UTIL_dtos1(allowBunnyHopping ? 1 : 0));\n"
        "}\n\n"
        "void CBasePlayer::SetPrefsFromUserinfo(char* infobuffer)\n{\n",
        "dlls/player.cpp Bhop cap preference setter")
    text = replace_exact(
        text,
        "\tg_engfuncs.pfnSetPhysicsKeyValue(edict(), \"jpj\", \"0\");\n",
        "\tg_engfuncs.pfnSetPhysicsKeyValue(edict(), \"jpj\", \"0\");\n"
        "\tSetObjectBoostFromUserinfo(g_engfuncs.pfnGetInfoKeyBuffer(edict()));\n"
        "\tSetBhopCapFromUserinfo(g_engfuncs.pfnGetInfoKeyBuffer(edict()));\n",
        "dlls/player.cpp user preferences on spawn")
    text = replace_exact(
        text,
        "void CBasePlayer::PreThink()\n{\n",
        "void CBasePlayer::PreThink()\n{\n"
        "\tSetObjectBoostFromUserinfo(g_engfuncs.pfnGetInfoKeyBuffer(edict()));\n"
        "\tSetBhopCapFromUserinfo(g_engfuncs.pfnGetInfoKeyBuffer(edict()));\n",
        "dlls/player.cpp user preferences refresh")
    player.write_text(text, encoding="utf-8")

    geneworm = out / "dlls/geneworm.cpp"
    text = geneworm.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        "void COFGeneWorm::DyingThink()\n{\n",
        "extern void SR_Server_RunTimer_StopOnGeneWorm();\n\n"
        "void COFGeneWorm::DyingThink()\n{\n"
        "\tif (FStrEq(STRING(gpGlobals->mapname), \"of6a5\"))\n"
        "\t\tSR_Server_RunTimer_StopOnGeneWorm();\n",
        "dlls/geneworm.cpp run timer stop")
    geneworm.write_text(text, encoding="utf-8")

    # LF-OBJECT-BOOST-TOGGLE: the client preference is mirrored into physics
    # info key "ob". Missing key (other servers) keeps the legacy path.
    pm_shared = out / "pm_shared/pm_shared.cpp"
    text = pm_shared.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        "playermove_t* pmove = NULL;\n",
        "playermove_t* pmove = NULL;\n\n"
        "// LF-OBJECT-BOOST-TOGGLE: 1/empty = legacy GoldSrc, 0 = 25th Anniversary.\n"
        "static bool PM_ObjectBoostEnabled()\n"
        "{\n"
        "\tif (!pmove || !pmove->PM_Info_ValueForKey)\n"
        "\t\treturn true;\n"
        "\tconst char* value = pmove->PM_Info_ValueForKey(pmove->physinfo, \"ob\");\n"
        "\treturn value == NULL || *value == '\\0' || atoi(value) != 0;\n"
        "}\n",
        "pm_shared.cpp Object Boost physics key helper")
    text = replace_exact(
        text,
        "\t// Slow down, I'm pulling it! (a box maybe) but only when I'm standing on ground\n"
        "\t//\n"
        "\t// JoshA: Moved this to CheckParamters rather than working on the velocity,\n"
        "\t// as otherwise it affects every integration step incorrectly.\n"
        "\tif ((pmove->onground != -1) && (pmove->cmd.buttons & IN_USE))\n"
        "\t{\n"
        "\t\tpmove->maxspeed *= 1.0f / 3.0f;\n"
        "\t}\n"
        "\n",
        "\t// LF-OBJECT-BOOST-TOGGLE: 25th Anniversary slowdown when the client\n"
        "\t// disabled Object Boost. The legacy method scales velocity below.\n"
        "\tif (!PM_ObjectBoostEnabled() && (pmove->onground != -1) && (pmove->cmd.buttons & IN_USE))\n"
        "\t{\n"
        "\t\tpmove->maxspeed *= 1.0f / 3.0f;\n"
        "\t}\n"
        "\n",
        "pm_shared.cpp 25th Anniversary use slowdown")
    text = replace_exact(
        text,
        "\t// Handle movement\n"
        "\tswitch (pmove->movetype)\n",
        "\t// LF-OBJECT-BOOST-TOGGLE: legacy GoldSrc +USE slowdown. Scaling velocity\n"
        "\t// by 0.3 while holding use is required for classic Object Boost.\n"
        "\tif (PM_ObjectBoostEnabled() && (pmove->onground != -1) && (pmove->cmd.buttons & IN_USE))\n"
        "\t{\n"
        "\t\tVectorScale(pmove->velocity, 0.3, pmove->velocity);\n"
        "\t}\n"
        "\n"
        "\t// Handle movement\n"
        "\tswitch (pmove->movetype)\n",
        "pm_shared.cpp legacy use slowdown")
    pm_shared.write_text(text, encoding="utf-8")

    # `gearbox_addon` is the required mod directory, but the upstream check
    # used prefix matching and therefore misclassified it as the stock
    # `gearbox` game. Compare complete directory names so gearbox_addon is
    # accepted while the retail Valve game directories remain rejected.
    filesystem_utils = out / "game_shared/filesystem_utils.cpp"
    text = filesystem_utils.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        'if (strnicmp(modDirectoryName.c_str(), prefix, strlen(prefix)) == 0)',
        'if (modDirectoryName.length() == strlen(prefix) && '\
        'strnicmp(modDirectoryName.c_str(), prefix, strlen(prefix)) == 0)',
        "filesystem_utils.cpp exact game-directory match")
    text = replace_exact(
        text,
        '\tconst std::string& modDirectoryName = FileSystem_GetModDirectoryName();\n',
        '\tconst std::string& modDirectoryName = FileSystem_GetModDirectoryName();\n'
        '\t// Opposing Force is the supported Valve game directory for this DLL.\n'
        '\t// Do not reject the retail gearbox game when running as gearbox_addon.\n'
        '\tif (modDirectoryName.length() == strlen("gearbox") && '\
        'strnicmp(modDirectoryName.c_str(), "gearbox", strlen("gearbox")) == 0)\n'
        '\t\treturn false;\n',
        "filesystem_utils.cpp allow intended Opposing Force directory")
    filesystem_utils.write_text(text, encoding="utf-8")

    # LF-LEGACY-PUSHABLE: restore the legacy Half-Life func_pushable logic in
    # the tree that actually builds the shipped opfor.dll. The pinned OP4
    # Updated code uses HL25 pushable behavior, which removes Object Boost.
    sys.path.insert(0, str(ROOT / "tools"))
    from patch_op4_pushable import patch_text as pushable_patch_text
    from patch_op4_pushable import verify_text as pushable_verify_text

    func_break = out / "dlls/func_break.cpp"
    fb_text = func_break.read_text(encoding="utf-8")
    if "LF-LEGACY-PUSHABLE" not in fb_text:
        fb_text, fb_errors = pushable_patch_text(fb_text)
        if fb_errors:
            raise SystemExit("func_break.cpp legacy pushable patch: " + "; ".join(fb_errors))
        func_break.write_text(fb_text, encoding="utf-8")

    # Retail Opposing Force saves FIELD_BOOLEAN as 4 bytes and stores entvars
    # controller/blending as FIELD_INTEGER. OP4 Updated writes 1-byte booleans
    # and 2-byte blending, so vanilla opfor.dll misreads Lambda-fix saves.
    # Write the retail widths while still reading both old and new saves.
    util_path = out / "dlls/util.cpp"
    util_text = util_path.read_text(encoding="utf-8")
    util_text = replace_exact(
        util_text,
        "\tbyte boolArray[MAX_ENTITYARRAY];\n",
        "\tint boolArray[MAX_ENTITYARRAY];\n",
        "util.cpp FIELD_BOOLEAN save buffer width")
    util_text = replace_exact(
        util_text,
        "\t\t\tWriteData(pTest->fieldName, pTest->fieldSize, (char*)boolArray);\n",
        "\t\t\tWriteData(pTest->fieldName, pTest->fieldSize * sizeof(int), (char*)boolArray);\n",
        "util.cpp write FIELD_BOOLEAN as retail 4-byte int")
    util_text = replace_exact(
        util_text,
        "\t\t\t\t\t\tconst bool value = *((byte*)pInputData) != 0;\n",
        "\t\t\t\t\t\tconst bool value = (size >= static_cast<int>(sizeof(int)))\n"
        "\t\t\t\t\t\t\t? (*((int*)pInputData) != 0) : (*((byte*)pInputData) != 0);\n",
        "util.cpp read retail and old FIELD_BOOLEAN widths")
    util_text = replace_exact(
        util_text,
        "\t\tDEFINE_ENTITY_ARRAY(controller, FIELD_CHARACTER, NUM_ENT_CONTROLLERS),\n"
        "\t\tDEFINE_ENTITY_ARRAY(blending, FIELD_CHARACTER, NUM_ENT_BLENDERS),\n",
        "\t\tDEFINE_ENTITY_FIELD(controller, FIELD_INTEGER),\n"
        "\t\tDEFINE_ENTITY_FIELD(blending, FIELD_INTEGER),\n",
        "util.cpp retail entvars controller/blending width")
    util_path.write_text(util_text, encoding="utf-8")

    project = out / "projects/vs2019/hldll.vcxproj"
    text = project.read_text(encoding="utf-8")
    if text.count("<PlatformToolset>v142</PlatformToolset>") != 2:
        raise SystemExit("hldll.vcxproj: expected two v142 toolset entries")
    text = text.replace("<PlatformToolset>v142</PlatformToolset>",
                        "<PlatformToolset>v143</PlatformToolset>")
    if text.count("<TargetName>hl</TargetName>") != 2:
        raise SystemExit("hldll.vcxproj: expected two hl target names")
    text = text.replace("<TargetName>hl</TargetName>",
                        "<TargetName>opfor</TargetName>")
    needle = '    <ClCompile Include="..\\..\\common\\mathlib.cpp" />'
    extra = ('    <ClCompile Include="..\\..\\dlls\\bhl_server.cpp" />\n'
             '    <ClCompile Include="..\\..\\dlls\\sr_server.cpp" />\n'
             '    <ClCompile Include="..\\..\\game_shared\\sr_core.cpp" />\n')
    text = replace_exact(text, needle, extra + needle,
                         "hldll.vcxproj source list")
    # The upstream post-build event copies into a hardcoded Steam folder.
    text, n = re.subn(
        r"(?s)<Command>cmd /c .*?</Command>",
        "<Command>echo Built opfor.dll</Command>", text)
    if n != 2:
        raise SystemExit(f"hldll.vcxproj: expected two post-build blocks, found {n}")
    project.write_text(text, encoding="utf-8")


def verify(tree: Path) -> list[str]:
    errors: list[str] = []

    def chk(ok: bool, msg: str) -> None:
        if not ok:
            errors.append(msg)

    for name in ("bhl_server.cpp", "bhl_server.h", "bhl_systems.h",
                 "sr_server.cpp", "sr_server.h"):
        chk((tree / "dlls" / name).is_file(), f"missing dlls/{name}")
    for name in ("sr_core.cpp", "sr_core.h", "sr_route_data.h"):
        chk((tree / "game_shared" / name).is_file(),
            f"missing game_shared/{name}")

    world = (tree / "dlls/world.cpp").read_text(encoding="utf-8")
    chk("BHL_Server_Init" not in world and "SR_Server_OnMapSpawn" not in world,
        "world.cpp must not invoke integration hooks during early CWorld::Spawn")
    chk('Could not install game rules; aborting world precache' in world
        and 'if (!g_pGameRules)' in world,
        "world.cpp must stop safely if InstallGameRules fails")
    chk('g_pGameRules->EnforcePausePolicy();' in world
        and 'isMultiplayerServer' not in world,
        "world.cpp must apply centralized rules-based pause policy before the first frame")
    rules_header = (tree / "dlls/gamerules.h").read_text(encoding="utf-8")
    rules_impl = (tree / "dlls/gamerules.cpp").read_text(encoding="utf-8")
    chk('bool ShouldAllowPause();' in rules_header
        and 'void EnforcePausePolicy();' in rules_header
        and 'virtual bool ShouldAllowPause' not in rules_header
        and 'virtual void EnforcePausePolicy' not in rules_header,
        "gamerules.h must expose pause helpers without adding virtual methods")
    chk('return !IsMultiplayer();' in rules_impl
        and 'CVAR_GET_POINTER("pausable")' in rules_impl
        and 'CVAR_SET_FLOAT("pausable", shouldBePausable);' in rules_impl,
        "gamerules.cpp must classify pause from game rules and use the cvar API")
    for rel, signature in (
        ("singleplay_gamerules.cpp", "void CHalfLifeRules::Think()"),
        ("multiplay_gamerules.cpp", "void CHalfLifeMultiplay::Think()"),
        ("teamplay_gamerules.cpp", "void CHalfLifeTeamplay::Think()"),
        ("coopplay_gamerules.cpp", "void CHalfLifeCoopplay::Think()"),
        ("ctf/ctfplay_gamerules.cpp", "void CHalfLifeCTFplay::Think()"),
    ):
        rules_source = (tree / "dlls" / rel).read_text(encoding="utf-8")
        think_start = rules_source.find(signature)
        enforce_at = rules_source.find("EnforcePausePolicy();", think_start)
        next_function = rules_source.find("\n}", think_start)
        chk(think_start >= 0 and enforce_at > think_start
            and next_function > enforce_at,
            f"{rel} must enforce pause policy in its own Think path")

    # Multiplayer rules and CTF entities come from OP4 Updated. The only
    # difference allowed in them is the ESC pause policy line added above.
    pause_patched = {
        "dlls/multiplay_gamerules.cpp": "void CHalfLifeMultiplay::Think()",
        "dlls/teamplay_gamerules.cpp": "void CHalfLifeTeamplay::Think()",
        "dlls/coopplay_gamerules.cpp": "void CHalfLifeCoopplay::Think()",
        "dlls/ctf/ctfplay_gamerules.cpp": "void CHalfLifeCTFplay::Think()",
    }
    multiplayer_files = (
        "dlls/multiplay_gamerules.cpp",
        "dlls/teamplay_gamerules.cpp", "dlls/teamplay_gamerules.h",
        "dlls/coopplay_gamerules.cpp", "dlls/coopplay_gamerules.h",
    )
    ctf_files = sorted(p.relative_to(UPSTREAM) for p in (UPSTREAM / "dlls/ctf").glob("*"))
    chk(bool(ctf_files), "OP4 Updated CTF source files not found")
    for rel in list(multiplayer_files) + [p.as_posix() for p in ctf_files]:
        upstream_bytes = (UPSTREAM / rel).read_bytes()
        tree_bytes = (tree / rel).read_bytes()
        if rel in pause_patched:
            upstream_text = upstream_bytes.decode("utf-8")
            signature = pause_patched[rel]
            pattern = rf"({re.escape(signature)}\s*\{{\s*\n)"
            expected, count = re.subn(
                pattern, r"\1\tEnforcePausePolicy();\n", upstream_text, count=1)
            chk(count == 1 and tree_bytes == expected.encode("utf-8"),
                f"{rel} must match OP4 Updated exactly except the ESC pause policy line")
        else:
            chk(tree_bytes == upstream_bytes,
                f"{rel} must match OP4 Updated exactly")
    chk('World spawn aborted: game rules are unavailable' in world,
        "world.cpp must not dereference missing rules after Precache")
    chk(world.find('if (!pSoundEnt)') < world.find('pSoundEnt->Spawn();'),
        "world.cpp must validate the sound entity before Spawn")
    chk('Could not create sound entity; aborting world precache' in world,
        "world.cpp missing sound-entity startup failure diagnostic")
    chk('CVAR_SET_STRING("sv_maxspeed", "320");' in world
        and 'gpGlobals->maxClients <= 1' in world,
        "world.cpp must restore single-player sv_maxspeed after joining a server")
    player = (tree / "dlls/player.cpp").read_text(encoding="utf-8")
    spawn_start = player.find("void CBasePlayer::Spawn()")
    spawn_rules = player.find("if (!g_pGameRules)", spawn_start)
    first_rules_use = player.find("g_pGameRules->", spawn_start)
    chk(spawn_start >= 0 and spawn_rules >= 0 and spawn_rules < first_rules_use,
        "player.cpp must guard game rules before the player spawn path")
    chk('Player spawn skipped: game rules are unavailable' in player,
        "player.cpp missing game-rules startup diagnostic")
    chk('m_bAwaitingWelcomeAck' not in player,
        "player.cpp must not contain the custom multiplayer welcome gate")
    chk('m_afPhysicsFlags &= ~PFLAG_OBSERVER;' in player
        and 'm_afPhysicsFlags &= PFLAG_OBSERVER;' not in player,
        "player.cpp must clear, not retain, the observer physics flag after character selection")
    player_header = (tree / "dlls/player.h").read_text(encoding="utf-8")
    chk('m_bAwaitingWelcomeAck' not in player_header,
        "player.h must not contain the custom multiplayer welcome state")
    client = (tree / "dlls/client.cpp").read_text(encoding="utf-8")
    activate_start = client.find("void ServerActivate(")
    activate_end = client.find("void PlayerPreThink(", activate_start)
    activate = client[activate_start:activate_end] if activate_start >= 0 and activate_end > activate_start else ""
    chk("LinkUserMessages();" in activate,
        "ServerActivate missing OP4 LinkUserMessages")
    chk(activate.find("LinkUserMessages();") < activate.find("BHL_Server_Init();")
        < activate.find("SR_Server_OnMapSpawn(STRING(gpGlobals->mapname));"),
        "BHL/speedrun server hooks must run after user-message linking")
    client_put_start = client.find("void ClientPutInServer(")
    client_put_end = client.find('#include "voice_gamemgr.h"', client_put_start)
    client_put = client[client_put_start:client_put_end] if client_put_start >= 0 and client_put_end > client_put_start else ""
    chk('m_bAwaitingWelcomeAck' not in client,
        "client.cpp must not contain the custom multiplayer welcome gate")
    chk(client_put.find("pPlayer->Spawn();")
        < client_put.find("SR_Server_OnClientPutInServer(pEntity);"),
        "client must call the speedrun hook after the first player spawn")
    messages = (tree / "dlls/UserMessages.cpp").read_text(encoding="utf-8")
    chk('REG_USER_MSG("SRSplit", -1)' in messages,
        "UserMessages.cpp missing SRSplit")
    chk('REG_USER_MSG("RunTimer", 5)' in messages,
        "UserMessages.cpp missing RunTimer")
    chk('REG_USER_MSG("ShowTrigger", -1)' in messages,
        "UserMessages.cpp missing ShowTrigger")
    chk('REG_USER_MSG("Timer", 8)' in messages,
        "UserMessages.cpp missing Timer")
    chk('REG_USER_MSG("RopeState", 1)' in messages,
        "UserMessages.cpp missing RopeState")
    chk("SR_Server_MatchTimer_StartFrame();" in client,
        "client.cpp missing multiplayer match timer frame hook")
    chk("SR_Server_RunTimer_StartFrame();" in client
        and "SR_Server_RunTimer_ClientCommand(pEntity, pcmd)" in client
        and "SR_Server_OnClientDisconnect(pEntity);" in client,
        "client.cpp missing single-player run timer hooks")
    chk("SR_Server_Triggers_StartFrame();" in client,
        "client.cpp missing trigger state frame hook")
    chk("SR_Server_RopeState_StartFrame();" in client,
        "client.cpp missing rope state frame hook")
    chk("item->fuser4 = gun->GetPredictedRechargeTime();" in client,
        "client.cpp missing shock rifle recharge prediction sync")
    weapons_header = (tree / "dlls/weapons.h").read_text(encoding="utf-8")
    chk("virtual float GetPredictedRechargeTime() const" in weapons_header
        and "virtual void SetPredictedRechargeTime(float flTime)" in weapons_header,
        "weapons.h missing shock rifle recharge prediction virtuals")
    shock_header = (tree / "dlls/weapons/CShockRifle.h").read_text(encoding="utf-8")
    chk("GetPredictedRechargeTime() const override { return m_flRechargeTime; }" in shock_header
        and "SetPredictedRechargeTime(float flTime) override" in shock_header,
        "CShockRifle.h missing shock rifle recharge accessors")
    shock_source = (tree / "dlls/weapons/CShockRifle.cpp").read_text(encoding="utf-8")
    chk("PLAYBACK_EVENT(0, m_pPlayer->edict(), m_usShockRifle);" in shock_source
        and "PLAYBACK_EVENT(flags, m_pPlayer->edict(), m_usShockRifle);" not in shock_source,
        "CShockRifle.cpp must always send the shock fire event to the shooter")
    geneworm = (tree / "dlls/geneworm.cpp").read_text(encoding="utf-8")
    chk('SR_Server_RunTimer_StopOnGeneWorm();' in geneworm,
        "geneworm.cpp must honor the run timer stop option on the Gene Worm death")
    pm_shared = (tree / "pm_shared/pm_shared.cpp").read_text(encoding="utf-8")
    chk('PM_Info_ValueForKey(pmove->physinfo, "ob")' in pm_shared
        and "PM_ObjectBoostEnabled()" in pm_shared
        and "VectorScale(pmove->velocity, 0.3, pmove->velocity);" in pm_shared
        and "pmove->maxspeed *= 1.0f / 3.0f;" in pm_shared,
        "pm_shared.cpp must switch between legacy and 25th Anniversary +USE slowdown from physics key ob")
    chk("SetObjectBoostFromUserinfo(infobuffer);" in client
        and 'pfnSetPhysicsKeyValue(edict(), "ob"' in player
        and 'pfnInfoKeyValue(infobuffer, "cl_object_boost")' in player,
        "player server must mirror cl_object_boost into physics key ob")
    chk("SetBhopCapFromUserinfo(infobuffer);" in client
        and 'pfnSetPhysicsKeyValue(edict(), "bj"' in player
        and 'pfnInfoKeyValue(infobuffer, "cl_bhopcap")' in player,
        "player server must mirror cl_bhopcap into physics key bj")
    sr_server = (tree / "dlls/sr_server.cpp").read_text(encoding="utf-8")
    chk("WRITE_LONG(milliseconds)" in sr_server
        and "WRITE_BYTE(g_runTimerRunning ? 1 : 0)" in sr_server
        and "g_runTimerSeconds += gpGlobals->frametime" in sr_server,
        "sr_server.cpp missing single-player RunTimer broadcast")
    split_guard = "if (g_Timer.SplitAt(map) < 0 || g_Timer.Splits().empty())"
    chk(split_guard in sr_server and "if (split.map != map)" in sr_server,
        "sr_server.cpp must reject failed splits before reading the previous split")
    player = (tree / "dlls/player.cpp").read_text(encoding="utf-8")
    upstream_player = (UPSTREAM / "dlls/player.cpp").read_text(encoding="utf-8")

    def impulse_101_block(source: str) -> str:
        cheat_start = source.find("void CBasePlayer::CheatImpulseCommands")
        impulse_start = source.find("case 101:", cheat_start)
        impulse_end = source.find("case 102:", impulse_start)
        return source[impulse_start:impulse_end] if cheat_start >= 0 and impulse_start > cheat_start and impulse_end > impulse_start else ""

    impulse_body = impulse_101_block(player)
    chk(bool(impulse_body) and impulse_body == impulse_101_block(upstream_player),
        "player.cpp must preserve pinned OP4 Updated impulse 101 verbatim")
    chk('GiveNamedItem("weapon_penguin")' not in impulse_body,
        "OP4 Updated impulse 101 must not grant the Penguin")
    for item in ("ammo_556", "ammo_762", "ammo_spore"):
        chk(f'GiveNamedItem("{item}")' not in impulse_body,
            f"OP4 Updated impulse 101 must not add ammo override {item}")
    pipewrench = (tree / "dlls/weapons/CPipewrench.cpp").read_text(encoding="utf-8")
    expected_pipewrench_timings = {
        "GetNextAttackDelay(0.75)": 2,  # regular misses
        "GetNextAttackDelay(0.5)": 2,   # regular hits
        "GetNextAttackDelay(1.0)": 4,   # heavy miss/hit cooldowns
        "m_flBigSwingStart + 1)": 1,    # OP4 heavy charge
    }
    for value, count in expected_pipewrench_timings.items():
        chk(pipewrench.count(value) == count,
            f"CPipewrench.cpp differs from OP4 Updated timing for {value}")
    for value in ("GetNextAttackDelay(0.50)", "GetNextAttackDelay(0.35)",
                  "m_flBigSwingStart + 0.75)"):
        chk(value not in pipewrench,
            f"CPipewrench.cpp has non-OP4 custom timing {value}")
    filesystem_utils = (tree / "game_shared/filesystem_utils.cpp").read_text(
        encoding="utf-8")
    chk('modDirectoryName.length() == strlen(prefix) && strnicmp(' in filesystem_utils,
        "filesystem_utils.cpp must match complete mod directory names")
    gearbox_exception = filesystem_utils.find('strnicmp(modDirectoryName.c_str(), "gearbox", strlen("gearbox")) == 0')
    prefix_loop = filesystem_utils.find('for (const auto prefix : ValveGameDirectoryPrefixes)')
    chk(gearbox_exception >= 0 and gearbox_exception < prefix_loop
        and 'return false;' in filesystem_utils[gearbox_exception:prefix_loop],
        "filesystem_utils.cpp must allow gearbox as the intended Opposing Force game directory")

    # LF-LEGACY-PUSHABLE: the shipped opfor.dll must contain the legacy
    # func_pushable/object-boost behavior, not HL25 frametime scaling or the
    # custom Lambda-fix release-boost state machine.
    func_break = (tree / "dlls/func_break.cpp").read_text(encoding="utf-8")
    sys.path.insert(0, str(ROOT / "tools"))
    from patch_op4_pushable import verify_text as pushable_verify_text
    for err in pushable_verify_text(func_break):
        chk(False, f"func_break.cpp legacy pushable: {err}")

    player_tree = (tree / "dlls/player.cpp").read_text(encoding="utf-8")
    chk("m_bPushBoostArmed" not in player_tree and "m_vecPushBoost" not in player_tree,
        "player.cpp must not contain the custom Lambda-fix Object Boost code")
    held_rope_jump = "if ((pev->" + "button & IN_JUMP) != 0)\n\t\t{\n\t\t\t//We've jumped off the rope"
    chk("if ((m_afButtonPressed & IN_JUMP) != 0)\n\t\t{\n\t\t\t//We've jumped off the rope" in player_tree
        and held_rope_jump not in player_tree,
        "player.cpp must keep the original edge-triggered rope jump release")
    chk("if ((pev->button & (IN_FORWARD | IN_BACK)) != 0)\n" in player_tree
        and "m_pRope->MoveUp(flDelta);" in player_tree
        and "m_pRope->MoveDown(flDelta)" in player_tree
        and "else if ((m_afButtonPressed & IN_USE) != 0)" in player_tree
        and "gpGlobals->v_forward.z < 0.0" not in player_tree,
        "player.cpp rope controls must use W/S directly and Use to release")
    post_think_at = player_tree.find("void CBasePlayer::PostThink()")
    post_pin_at = player_tree.find(ROPE_POST_THINK_PIN, post_think_at)
    chk(post_think_at >= 0 and post_pin_at > post_think_at,
        "player.cpp must pin the rope position in PostThink after PM_Move")
    util_tree = (tree / "dlls/util.cpp").read_text(encoding="utf-8")
    chk("int boolArray[MAX_ENTITYARRAY];" in util_tree
        and "WriteData(pTest->fieldName, pTest->fieldSize * sizeof(int), (char*)boolArray);" in util_tree
        and "size >= static_cast<int>(sizeof(int))" in util_tree,
        "util.cpp must write retail 4-byte FIELD_BOOLEAN and read both widths")
    chk("DEFINE_ENTITY_FIELD(controller, FIELD_INTEGER)," in util_tree
        and "DEFINE_ENTITY_FIELD(blending, FIELD_INTEGER)," in util_tree
        and "DEFINE_ENTITY_ARRAY(controller, FIELD_CHARACTER" not in util_tree,
        "util.cpp entvars controller/blending must match retail save layout")
    project = (tree / "projects/vs2019/hldll.vcxproj").read_text(
        encoding="utf-8")
    chk("v143" in project and "v142" not in project,
        "hldll.vcxproj toolset not switched to VS2022")
    chk(project.count("<TargetName>opfor</TargetName>") == 2,
        "hldll.vcxproj output is not opfor.dll")
    for src in ("bhl_server.cpp", "sr_server.cpp", "sr_core.cpp"):
        chk(src in project, f"hldll.vcxproj missing {src}")
    chk("cmd /c" not in project, "hldll.vcxproj still has Steam post-build copy")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "build/op4-msvc")
    ap.add_argument("--check", action="store_true",
                    help="prepare in a temporary tree and verify all patches")
    args = ap.parse_args()
    if args.check:
        with tempfile.TemporaryDirectory(prefix="op4-msvc-") as td:
            tree = Path(td) / "tree"
            prepare(tree)
            errors = verify(tree)
        if errors:
            for e in errors:
                print("FAIL:", e, file=sys.stderr)
            return 1
        print("== OP4 MSVC SERVER SOURCE OK ==")
        return 0
    out = args.out if args.out.is_absolute() else ROOT / args.out
    prepare(out)
    errors = verify(out)
    if errors:
        for e in errors:
            print("FAIL:", e, file=sys.stderr)
        return 1
    print(f"prepared {out.relative_to(ROOT)}")
    print("== OP4 MSVC SERVER SOURCE OK ==")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
