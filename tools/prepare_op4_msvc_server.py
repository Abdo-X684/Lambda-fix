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
        source_text = source.read_text(encoding="utf-8")
        pattern = rf"({re.escape(signature)}\s*\{{\s*\n)"
        source_text, count = re.subn(pattern, r"\1\tEnforcePausePolicy();\n", source_text, count=1)
        if count != 1:
            raise SystemExit(f"{rel}: could not patch {signature}")
        source.write_text(source_text, encoding="utf-8")

    # Keep the OP4 server DLL's pause policy consistent with the BHL server:
    # GoldSrc does not automatically distinguish a listen-server multiplayer
    # game from a pausable single-player session.
    player_header = out / "dlls/player.h"
    header_text = player_header.read_text(encoding="utf-8")
    header_text = replace_exact(
        header_text,
        '\tint m_iCurrentMenu;\n',
        '\tint m_iCurrentMenu;\n'
        '\tbool m_bAwaitingWelcomeAck = false; // Hold new MP players until MOTD acceptance.\n',
        "dlls/player.h welcome acknowledgement state")
    player_header.write_text(header_text, encoding="utf-8")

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
        '\tm_flNextChatTime = gpGlobals->time;\n\n\tg_pGameRules->PlayerSpawn(this);\n',
        '\tm_flNextChatTime = gpGlobals->time;\n\n'
        '\tif (m_bAwaitingWelcomeAck)\n'
        '\t{\n'
        '\t\t// Keep the player non-interactive until the client explicitly\n'
        '\t\t// accepts the MOTD and sends endmotd.\n'
        '\t\t// Hold the entity out of live play without changing the player\'s\n'
        '\t\t// observer/spectator state; a later Spawn must work in every MP mode.\n'
        '\t\tpev->effects |= EF_NODRAW;\n'
        '\t\tpev->solid = SOLID_NOT;\n'
        '\t\tpev->movetype = MOVETYPE_NOCLIP;\n'
        '\t\tpev->takedamage = DAMAGE_NO;\n'
        '\t\tm_iHideHUD = HIDEHUD_WEAPONS | HIDEHUD_HEALTH;\n'
        '\t\treturn;\n'
        '\t}\n\n'
        '\tg_pGameRules->PlayerSpawn(this);\n',
        "dlls/player.cpp wait for welcome acknowledgement")
    text = replace_exact(
        text,
        '\t\tm_iHideHUD &= ~(HIDEHUD_HEALTH | HIDEHUD_WEAPONS);\n'
        '\t\tm_afPhysicsFlags &= PFLAG_OBSERVER;\n',
        '\t\tm_iHideHUD &= ~(HIDEHUD_HEALTH | HIDEHUD_WEAPONS);\n'
        '\t\tm_afPhysicsFlags &= ~PFLAG_OBSERVER;\n',
        "dlls/player.cpp clear observer physics state after CTF character selection")
    player.write_text(text, encoding="utf-8")

    multiplay = out / "dlls/multiplay_gamerules.cpp"
    text = multiplay.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        '#include "gamerules.h"\n',
        '#include "gamerules.h"\n#include "pm_shared.h"\n',
        "multiplay_gamerules.cpp observer mode constants")
    text = replace_exact(
        text,
        'bool CHalfLifeMultiplay::ClientCommand(CBasePlayer* pPlayer, const char* pcmd)\n{\n',
        'bool CHalfLifeMultiplay::ClientCommand(CBasePlayer* pPlayer, const char* pcmd)\n{\n'
        '\tif (FStrEq(pcmd, "endmotd"))\n'
        '\t{\n'
        '\t\tif (pPlayer->m_bAwaitingWelcomeAck)\n'
        '\t\t{\n'
        '\t\t\tpPlayer->m_bAwaitingWelcomeAck = false;\n'
        '\t\t\tpPlayer->pev->iuser1 = OBS_NONE; // Clear stale observer mode before spawning.\n'
        '\t\t\tpPlayer->Spawn();\n'
        '\t\t}\n'
        '\t\treturn true;\n'
        '\t}\n\n',
        "multiplay_gamerules.cpp MOTD acknowledgement")
    text = replace_exact(
        text,
        '\t}\n\n\tFREE_FILE(aFileList);\n}',
        '\t}\n\n'
        '\t// A missing or empty MOTD still needs a final acknowledgement packet;\n'
        '\t// otherwise players gated in the lobby can never spawn.\n'
        '\tif (char_count == 0)\n'
        '\t{\n'
        '\t\tMESSAGE_BEGIN(MSG_ONE, gmsgMOTD, NULL, client);\n'
        '\t\tWRITE_BYTE(1);\n'
        '\t\tWRITE_STRING("");\n'
        '\t\tMESSAGE_END();\n'
        '\t}\n\n'
        '\tFREE_FILE(aFileList);\n}',
        "multiplay_gamerules.cpp empty MOTD completion")
    multiplay.write_text(text, encoding="utf-8")

    coop = out / "dlls/coopplay_gamerules.cpp"
    text = coop.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        '#include "gamerules.h"\n',
        '#include "gamerules.h"\n#include "pm_shared.h"\n',
        "coopplay_gamerules.cpp observer mode constants")
    text = replace_exact(
        text,
        'bool CHalfLifeCoopplay::ClientCommand(CBasePlayer* pPlayer, const char* pcmd)\n{\n',
        'bool CHalfLifeCoopplay::ClientCommand(CBasePlayer* pPlayer, const char* pcmd)\n{\n'
        '\tif (FStrEq(pcmd, "endmotd"))\n'
        '\t{\n'
        '\t\tif (pPlayer->m_bAwaitingWelcomeAck)\n'
        '\t\t{\n'
        '\t\t\tpPlayer->m_bAwaitingWelcomeAck = false;\n'
        '\t\t\tpPlayer->pev->iuser1 = OBS_NONE; // Clear stale observer mode before spawning.\n'
        '\t\t\tpPlayer->Spawn();\n'
        '\t\t}\n'
        '\t\treturn true;\n'
        '\t}\n\n',
        "coopplay_gamerules.cpp MOTD acknowledgement")
    coop.write_text(text, encoding="utf-8")

    ctf = out / "dlls/ctf/ctfplay_gamerules.cpp"
    text = ctf.read_text(encoding="utf-8")
    text = replace_exact(
        text,
        '\telse if (0 == strcmp("endmotd", pcmd))\n'
        '\t{\n'
        '\t\tpPlayer->m_iCurrentMenu = MENU_TEAM;\n',
        '\telse if (0 == strcmp("endmotd", pcmd))\n'
        '\t{\n'
        '\t\tif (pPlayer->m_bAwaitingWelcomeAck)\n'
        '\t\t{\n'
        '\t\t\tpPlayer->m_bAwaitingWelcomeAck = false;\n'
        '\t\t\tpPlayer->pev->iuser1 = OBS_NONE; // Clear stale observer mode before spawning.\n'
        '\t\t\tpPlayer->Spawn();\n'
        '\t\t}\n'
        '\t\tpPlayer->m_iCurrentMenu = MENU_TEAM;\n',
        "ctfplay_gamerules.cpp MOTD acknowledgement")
    ctf.write_text(text, encoding="utf-8")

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
        "\tpPlayer->m_bAwaitingWelcomeAck = g_pGameRules && g_pGameRules->IsMultiplayer() && "
        "(pev->flags & (FL_FAKECLIENT | FL_PROXY)) == 0;\n"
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
        '\tgmsgSRSplit = REG_USER_MSG("SRSplit", -1);\n',
        "dlls/UserMessages.cpp SRSplit")
    messages.write_text(text, encoding="utf-8")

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

    # LF-PUSHABLE: HL25 broke func_pushable; repair it in the tree that actually
    # builds the shipped opfor.dll (not in bhl-op4, which the package does not use).
    sys.path.insert(0, str(ROOT / "tools"))
    from patch_op4_pushable import patch_text as pushable_patch_text
    from patch_op4_pushable import verify_text as pushable_verify_text

    func_break = out / "dlls/func_break.cpp"
    fb_text = func_break.read_text(encoding="utf-8")
    if "LF-PUSHABLE" not in fb_text:
        fb_text, fb_errors = pushable_patch_text(fb_text)
        if fb_errors:
            raise SystemExit("func_break.cpp pushable patch: " + "; ".join(fb_errors))
        func_break.write_text(fb_text, encoding="utf-8")

    # Install Object Boost in the actual OP4 server tree that emits opfor.dll.
    from patch_op4_object_boost import patch_tree as patch_object_boost_tree
    patch_object_boost_tree(out)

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
    chk('World spawn aborted: game rules are unavailable' in world,
        "world.cpp must not dereference missing rules after Precache")
    chk(world.find('if (!pSoundEnt)') < world.find('pSoundEnt->Spawn();'),
        "world.cpp must validate the sound entity before Spawn")
    chk('Could not create sound entity; aborting world precache' in world,
        "world.cpp missing sound-entity startup failure diagnostic")
    player = (tree / "dlls/player.cpp").read_text(encoding="utf-8")
    spawn_start = player.find("void CBasePlayer::Spawn()")
    spawn_rules = player.find("if (!g_pGameRules)", spawn_start)
    first_rules_use = player.find("g_pGameRules->", spawn_start)
    chk(spawn_start >= 0 and spawn_rules >= 0 and spawn_rules < first_rules_use,
        "player.cpp must guard game rules before the player spawn path")
    chk('Player spawn skipped: game rules are unavailable' in player,
        "player.cpp missing game-rules startup diagnostic")
    chk('if (m_bAwaitingWelcomeAck)' in player
        and 'accepts the MOTD and sends endmotd' in player,
        "player.cpp must hold multiplayer players out of live play until MOTD acceptance")
    gate_start = player.find('if (m_bAwaitingWelcomeAck)')
    gate_end = player.find('g_pGameRules->PlayerSpawn(this);', gate_start)
    welcome_gate = player[gate_start:gate_end] if gate_start >= 0 and gate_end > gate_start else ""
    chk(bool(welcome_gate) and 'EF_NODRAW' in welcome_gate
        and 'SOLID_NOT' in welcome_gate and 'DAMAGE_NO' in welcome_gate
        and 'PFLAG_OBSERVER' not in welcome_gate
        and 'FL_SPECTATOR' not in welcome_gate
        and 'OBS_ROAMING' not in welcome_gate,
        "welcome gate must hide/non-solid the player without leaving multiplayer respawn in observer mode")
    chk('m_afPhysicsFlags &= ~PFLAG_OBSERVER;' in player
        and 'm_afPhysicsFlags &= PFLAG_OBSERVER;' not in player,
        "player.cpp must clear, not retain, the observer physics flag after character selection")
    player_header = (tree / "dlls/player.h").read_text(encoding="utf-8")
    chk('m_bAwaitingWelcomeAck = false' in player_header,
        "player.h missing the multiplayer welcome acknowledgement state")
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
    chk(client_put.find("m_bAwaitingWelcomeAck = g_pGameRules") < client_put.find("pPlayer->Spawn();")
        < client_put.find("SR_Server_OnClientPutInServer(pEntity);"),
        "client must set the welcome gate before the first player spawn")
    multiplay = (tree / "dlls/multiplay_gamerules.cpp").read_text(encoding="utf-8")
    coop = (tree / "dlls/coopplay_gamerules.cpp").read_text(encoding="utf-8")
    ctf = (tree / "dlls/ctf/ctfplay_gamerules.cpp").read_text(encoding="utf-8")
    for rules_file, mode in ((multiplay, "multiplay"), (coop, "coop"), (ctf, "ctf")):
        chk('#include "pm_shared.h"' in rules_file,
            f"{mode} game rules must include observer mode constants")
        chk('"endmotd"' in rules_file and 'm_bAwaitingWelcomeAck = false' in rules_file
            and 'pPlayer->Spawn();' in rules_file,
            f"{mode} game rules must release the welcome gate on endmotd")
        ack_start = rules_file.find('endmotd')
        observer_clear = rules_file.find('pPlayer->pev->iuser1 = OBS_NONE;', ack_start)
        post_ack_spawn = rules_file.find('pPlayer->Spawn();', ack_start)
        chk(ack_start >= 0 and observer_clear > ack_start
            and post_ack_spawn > observer_clear,
            f"{mode} game rules must clear stale observer mode before the post-MOTD spawn")
    chk('if (char_count == 0)' in multiplay and 'WRITE_STRING("")' in multiplay,
        "multiplay rules must send an empty completion MOTD when no text file exists")
    messages = (tree / "dlls/UserMessages.cpp").read_text(encoding="utf-8")
    chk('REG_USER_MSG("SRSplit", -1)' in messages,
        "UserMessages.cpp missing SRSplit")
    sr_server = (tree / "dlls/sr_server.cpp").read_text(encoding="utf-8")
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

    # LF-PUSHABLE: the shipped opfor.dll must contain the framerate-independent
    # push/pull code, not the frametime-scaled impulse that HL25 broke.
    func_break = (tree / "dlls/func_break.cpp").read_text(encoding="utf-8")
    sys.path.insert(0, str(ROOT / "tools"))
    from patch_op4_pushable import verify_text as pushable_verify_text
    for err in pushable_verify_text(func_break):
        chk(False, f"func_break.cpp pushable: {err}")
    from patch_op4_object_boost import verify_tree as object_boost_verify_tree
    for err in object_boost_verify_tree(tree):
        chk(False, f"Object Boost: {err}")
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
