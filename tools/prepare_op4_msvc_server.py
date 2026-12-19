#!/usr/bin/env python3
"""Prepare a full Opposing-Force server source tree for an MSVC/Win32 build.

The package needs OP4's *real* server DLL, not BugfixedHL's Half-Life server
with a handful of OP4 weapons. This script starts from the pinned clean
``halflife-op4-updated`` SDK, adds the BHL server cvars and speedrun hooks, and
extends ``impulse 101`` with the OP4 weapon/ammo set; the penguin remains
multiplayer-only and is never granted in single-player.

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
        '\t}\n',
        "dlls/world.cpp game-rules startup guard")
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
        '\tgmsgSRSplit = REG_USER_MSG("SRSplit", -1);\n',
        "dlls/UserMessages.cpp SRSplit")
    messages.write_text(text, encoding="utf-8")

    player = out / "dlls/player.cpp"
    text = player.read_text(encoding="utf-8")
    old = ('\t\tGiveNamedItem("weapon_displacer");\n'
           '\t\t//TODO: not given\n'
           '\t\t//GiveNamedItem( "ammo_762" );\n')
    new = ('\t\tGiveNamedItem("weapon_displacer");\n'
           '\t\tif (g_pGameRules->IsMultiplayer())\n'
           '\t\t\tGiveNamedItem("weapon_penguin");\n'
           '\t\tGiveNamedItem("ammo_556");\n'
           '\t\tGiveNamedItem("ammo_762");\n'
           '\t\tGiveNamedItem("ammo_spore");\n'
           '\t\tGiveNamedItem("ammo_357");\n')
    text = replace_exact(text, old, new, "dlls/player.cpp impulse 101")
    player.write_text(text, encoding="utf-8")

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
    chk(client_put.find("pPlayer->Spawn();") < client_put.find("SR_Server_OnClientPutInServer(pEntity);"),
        "client hook must run only after the player entity has spawned")
    messages = (tree / "dlls/UserMessages.cpp").read_text(encoding="utf-8")
    chk('REG_USER_MSG("SRSplit", -1)' in messages,
        "UserMessages.cpp missing SRSplit")
    sr_server = (tree / "dlls/sr_server.cpp").read_text(encoding="utf-8")
    split_guard = "if (g_Timer.SplitAt(map) < 0 || g_Timer.Splits().empty())"
    chk(split_guard in sr_server and "if (split.map != map)" in sr_server,
        "sr_server.cpp must reject failed splits before reading the previous split")
    player = (tree / "dlls/player.cpp").read_text(encoding="utf-8")
    chk('if (g_pGameRules->IsMultiplayer())\n\t\t\tGiveNamedItem("weapon_penguin");' in player,
        "player.cpp impulse 101 must give the penguin only in multiplayer")
    chk(player.count('GiveNamedItem("weapon_penguin");') == 1,
        "player.cpp must have exactly one conditional penguin grant")
    for item in ("ammo_556", "ammo_762", "ammo_spore"):
        chk(f'GiveNamedItem("{item}");' in player,
            f"player.cpp impulse 101 missing {item}")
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
