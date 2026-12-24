#!/usr/bin/env python3
"""Integrate the per-player Object Boost option into the OP4 server tree.

This patch is applied to the same prepared OP4 source tree that produces the
shipping opfor.dll. The boost samples use elapsed server time (not the number
of callbacks), and source handles are kept per player.
"""
from __future__ import annotations

from pathlib import Path


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"Object Boost patch {label}: expected one anchor, found {count}")
    return text.replace(old, new, 1)


def patch_tree(tree: Path) -> None:
    player_h = tree / "dlls/player.h"
    player_cpp = tree / "dlls/player.cpp"
    client_cpp = tree / "dlls/client.cpp"
    func_break = tree / "dlls/func_break.cpp"

    header = player_h.read_text(encoding="utf-8")
    header = replace_once(
        header,
        "\tint m_afButtonReleased;\n\n",
        "\tint m_afButtonReleased;\n\n"
        "\t// Per-client Object Boost preference and pending launch state.\n"
        "\tbool m_bObjectBoostEnabled = true;\n"
        "\tVector m_vecPushBoost;\n"
        "\tbool m_bPushBoostArmed = false;\n"
        "\tEHANDLE m_hPushBoostSource;\n"
        "\tfloat m_flPushBoostLastSampleTime = 0.0f;\n\n",
        "player.h per-client boost fields")
    header = replace_once(
        header,
        "\tvoid SetPrefsFromUserinfo(char* infobuffer);\n",
        "\tvoid SetPrefsFromUserinfo(char* infobuffer);\n"
        "\tvoid SetObjectBoostFromUserinfo(char* infobuffer);\n",
        "player.h userinfo setter")
    player_h.write_text(header, encoding="utf-8")

    source = player_cpp.read_text(encoding="utf-8")
    source = replace_once(
        source,
        "\t\tDEFINE_FIELD(CBasePlayer, m_afButtonReleased, FIELD_INTEGER),\n",
        "\t\tDEFINE_FIELD(CBasePlayer, m_afButtonReleased, FIELD_INTEGER),\n"
        "\t\tDEFINE_FIELD(CBasePlayer, m_bObjectBoostEnabled, FIELD_BOOLEAN),\n"
        "\t\tDEFINE_FIELD(CBasePlayer, m_vecPushBoost, FIELD_VECTOR),\n"
        "\t\tDEFINE_FIELD(CBasePlayer, m_bPushBoostArmed, FIELD_BOOLEAN),\n"
        "\t\tDEFINE_FIELD(CBasePlayer, m_hPushBoostSource, FIELD_EHANDLE),\n"
        "\t\tDEFINE_FIELD(CBasePlayer, m_flPushBoostLastSampleTime, FIELD_TIME),\n",
        "player.cpp savedata")
    prethink_marker = "\tm_afButtonReleased = buttonsChanged & (~pev->button);"
    if source.count(prethink_marker) != 1:
        raise SystemExit("Object Boost patch player.cpp PreThink marker: expected one match")
    prethink_end = source.find("\n", source.find(prethink_marker))
    prethink_logic = (
        "\n\t// Consume or cancel a pending boost on release, death, disable, or when\n"
        "\t// the source pushable has moved out of the normal use radius.\n"
        "\tif (m_bPushBoostArmed)\n"
        "\t{\n"
        "\t\tCBaseEntity* source = m_hPushBoostSource;\n"
        "\t\tbool inRange = m_bObjectBoostEnabled && source && !(source->pev->flags & FL_KILLME);\n"
        "\t\tif (inRange)\n"
        "\t\t{\n"
        "\t\t\tVector nearest = pev->origin;\n"
        "\t\t\tfor (int axis = 0; axis < 3; ++axis)\n"
        "\t\t\t{\n"
        "\t\t\t\tif (nearest[axis] < source->pev->absmin[axis]) nearest[axis] = source->pev->absmin[axis];\n"
        "\t\t\t\tif (nearest[axis] > source->pev->absmax[axis]) nearest[axis] = source->pev->absmax[axis];\n"
        "\t\t\t}\n"
        "\t\t\tinRange = (nearest - pev->origin).Length() <= PLAYER_SEARCH_RADIUS;\n"
        "\t\t}\n"
        "\t\tif (!inRange || !(pev->button & IN_USE) || pev->deadflag != DEAD_NO)\n"
        "\t\t{\n"
        "\t\t\tif (inRange && (m_afButtonReleased & IN_USE) && pev->deadflag == DEAD_NO)\n"
        "\t\t\t{\n"
        "\t\t\t\tpev->velocity.x = m_vecPushBoost.x;\n"
        "\t\t\t\tpev->velocity.y = m_vecPushBoost.y;\n"
        "\t\t\t}\n"
        "\t\t\tm_bPushBoostArmed = false;\n"
        "\t\t\tm_vecPushBoost = g_vecZero;\n"
        "\t\t\tm_hPushBoostSource = NULL;\n"
        "\t\t\tm_flPushBoostLastSampleTime = 0.0f;\n"
        "\t\t}\n"
        "\t}\n"
    )
    source = source[:prethink_end + 1] + prethink_logic + source[prethink_end + 1:]
    source = replace_once(
        source,
        "void CBasePlayer::Spawn()\n{\n",
        "void CBasePlayer::Spawn()\n{\n"
        "\tm_bPushBoostArmed = false;\n"
        "\tm_vecPushBoost = g_vecZero;\n"
        "\tm_hPushBoostSource = NULL;\n"
        "\tm_flPushBoostLastSampleTime = 0.0f;\n",
        "player.cpp spawn cleanup")
    source = replace_once(
        source,
        "void CBasePlayer::SetPrefsFromUserinfo(char* infobuffer)\n{\n",
        "void CBasePlayer::SetObjectBoostFromUserinfo(char* infobuffer)\n{\n"
        '\tconst char* value = g_engfuncs.pfnInfoKeyValue(infobuffer, "cl_object_boost");\n'
        "\tm_bObjectBoostEnabled = (value == nullptr || *value == '\\0') ? true : atoi(value) != 0;\n"
        "\tif (!m_bObjectBoostEnabled)\n"
        "\t{\n"
        "\t\tm_bPushBoostArmed = false;\n"
        "\t\tm_vecPushBoost = g_vecZero;\n"
        "\t\tm_hPushBoostSource = NULL;\n"
        "\t\tm_flPushBoostLastSampleTime = 0.0f;\n"
        "\t}\n"
        "}\n\n"
        "void CBasePlayer::SetPrefsFromUserinfo(char* infobuffer)\n{\n",
        "player.cpp preference implementation")
    player_cpp.write_text(source, encoding="utf-8")

    client = client_cpp.read_text(encoding="utf-8")
    client = replace_once(
        client,
        "\tpPlayer = GetClassPtr((CBasePlayer*)pev);\n"
        "\tpPlayer->SetCustomDecalFrames(-1); // Assume none;\n",
        "\tpPlayer = GetClassPtr((CBasePlayer*)pev);\n"
        "\tpPlayer->SetObjectBoostFromUserinfo(g_engfuncs.pfnGetInfoKeyBuffer(pEntity));\n"
        "\tpPlayer->SetCustomDecalFrames(-1); // Assume none;\n",
        "client.cpp initial userinfo")
    client = replace_once(
        client,
        "\tauto player = GetClassPtr((CBasePlayer*)&pEntity->v);\n",
        "\tauto player = GetClassPtr((CBasePlayer*)&pEntity->v);\n"
        "\tplayer->SetObjectBoostFromUserinfo(infobuffer);\n",
        "client.cpp changed userinfo")
    client_cpp.write_text(client, encoding="utf-8")

    breaker = func_break.read_text(encoding="utf-8")
    breaker = replace_once(
        breaker,
        '#include "explode.h"\n',
        '#include "explode.h"\n#include "player.h"\n',
        "func_break.cpp player type include")
    sample = (
        "\t// Accumulate pull momentum using elapsed server time, not callback count.\n"
        "\t// This keeps the launch comparable across different server tick rates.\n"
        "\tif (playerTouch && !push && (pevToucher->button & IN_USE))\n"
        "\t{\n"
        "\t\tCBasePlayer* player = static_cast<CBasePlayer*>(pOther);\n"
        "\t\tif (player->m_bObjectBoostEnabled)\n"
        "\t\t{\n"
        "\t\t\tCBaseEntity* previousSource = player->m_hPushBoostSource;\n"
        "\t\t\tif (!player->m_bPushBoostArmed || previousSource != this)\n"
        "\t\t\t{\n"
        "\t\t\t\tplayer->m_vecPushBoost = Vector(pev->velocity.x, pev->velocity.y, 0.0f);\n"
        "\t\t\t\tplayer->m_bPushBoostArmed = true;\n"
        "\t\t\t\tplayer->m_hPushBoostSource = this;\n"
        "\t\t\t\tplayer->m_flPushBoostLastSampleTime = gpGlobals->time;\n"
        "\t\t\t}\n"
        "\t\t\tfloat elapsed = gpGlobals->time - player->m_flPushBoostLastSampleTime;\n"
        "\t\t\tif (elapsed < 0.0f) elapsed = 0.0f;\n"
        "\t\t\tif (elapsed > 0.1f) elapsed = 0.1f; // Ignore long server stalls.\n"
        "\t\t\tplayer->m_flPushBoostLastSampleTime = gpGlobals->time;\n"
        "\t\t\tconst float gain = factor * elapsed * 15.0f; // Pinned OP4 fudge default.\n"
        "\t\t\tplayer->m_vecPushBoost.x += pevToucher->velocity.x * gain;\n"
        "\t\t\tplayer->m_vecPushBoost.y += pevToucher->velocity.y * gain;\n"
        "\t\t\tconst float maxLaunchSpeed = MaxSpeed() * 4.0f;\n"
        "\t\t\tconst float launchSpeed = sqrt(player->m_vecPushBoost.x * player->m_vecPushBoost.x + player->m_vecPushBoost.y * player->m_vecPushBoost.y);\n"
        "\t\t\tif (launchSpeed > maxLaunchSpeed && launchSpeed > 0.0f)\n"
        "\t\t\t{\n"
        "\t\t\t\tplayer->m_vecPushBoost.x *= maxLaunchSpeed / launchSpeed;\n"
        "\t\t\t\tplayer->m_vecPushBoost.y *= maxLaunchSpeed / launchSpeed;\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n\n"
    )
    breaker = replace_once(
        breaker,
        "\tfloat flSpeed = sqrt(pevToucher->velocity.x * pevToucher->velocity.x + pevToucher->velocity.y * pevToucher->velocity.y) * factor;\n",
        sample + "\tfloat flSpeed = sqrt(pevToucher->velocity.x * pevToucher->velocity.x + pevToucher->velocity.y * pevToucher->velocity.y) * factor;\n",
        "func_break.cpp time-based per-player accumulation")
    func_break.write_text(breaker, encoding="utf-8")


def verify_tree(tree: Path) -> list[str]:
    errors: list[str] = []
    header = (tree / "dlls/player.h").read_text(encoding="utf-8")
    player = (tree / "dlls/player.cpp").read_text(encoding="utf-8")
    client = (tree / "dlls/client.cpp").read_text(encoding="utf-8")
    func_break = (tree / "dlls/func_break.cpp").read_text(encoding="utf-8")
    checks = (
        ("bool m_bObjectBoostEnabled = true;" in header, "default-on per-client option"),
        ("EHANDLE m_hPushBoostSource;" in header, "safe per-player source handle"),
        ("FIELD_EHANDLE" in player and "FIELD_TIME" in player, "saved source/sample state"),
        ("SetObjectBoostFromUserinfo" in client, "userinfo sync on connect and change"),
        ("if (!m_bObjectBoostEnabled)" in player, "disable clears pending boost"),
        ("m_afButtonReleased & IN_USE" in player, "release-only launch"),
        ("source->pev->absmax" in player and "source->pev->absmin" in player, "source bounds validation"),
        ("previousSource != this" in func_break, "switching objects resets accumulated state"),
        ("factor * elapsed * 15.0f" in func_break, "elapsed-time accumulation"),
        ("if (elapsed > 0.1f) elapsed = 0.1f" in func_break, "lag-step bound"),
        ("MaxSpeed() * 4.0f" in func_break and "maxLaunchSpeed / launchSpeed" in func_break, "bounded launch speed"),
    )
    errors.extend(label for ok, label in checks if not ok)
    return errors
