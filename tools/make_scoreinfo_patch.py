#!/usr/bin/env python3
"""Build merge/patches/op4-scoreinfo-size.patch from the current merged tree.

The merged server registers the ScoreInfo user message with the Half-Life
layout (9 bytes: byte index, short frags, short deaths, short class, short
team index). Several Opposing Force derived code paths still wrote the
5-byte OP4 layout, so the engine reported
"User Msg 'ScoreInfo': 5 bytes written, expected 9" and the client read the
class and team fields from beyond the message.

This script regenerates the patch that pads those writers with the same two
fields the main CBasePlayer::SendScoreInfo() writes, so every ScoreInfo
message on the wire has the registered size.
"""
from __future__ import annotations

import difflib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TREE = ROOT / "bhl-op4"
OUT = ROOT / "merge/patches/op4-scoreinfo-size.patch"

# file -> list of (old, new) replacements
EDITS: dict[str, list[tuple[str, str]]] = {
    "src/game/server/op4/dlls/coopplay_gamerules.cpp": [(
        """\t\tg_engfuncs.pfnWriteShort(killerPlayer->pev->frags);
\t\tg_engfuncs.pfnWriteShort(killerPlayer->m_iDeaths);
\t\tg_engfuncs.pfnMessageEnd();
""",
        """\t\tg_engfuncs.pfnWriteShort(killerPlayer->pev->frags);
\t\tg_engfuncs.pfnWriteShort(killerPlayer->m_iDeaths);
\t\tg_engfuncs.pfnWriteShort(0); // TFC player class
\t\tg_engfuncs.pfnWriteShort(g_pGameRules->GetTeamIndex(killerPlayer->m_szTeamName) + 1); // team index
\t\tg_engfuncs.pfnMessageEnd();
""",
    )],
    "src/game/server/op4/dlls/ctf/ctfplay_gamerules.cpp": [
        (
            """\t\tg_engfuncs.pfnMessageBegin(MSG_ONE, gmsgHealth, nullptr, pPlayer->edict());
\t\tg_engfuncs.pfnWriteShort(pPlayer->m_iClientHealth);
\t\tg_engfuncs.pfnMessageEnd();
""",
            """\t\tg_engfuncs.pfnMessageBegin(MSG_ONE, gmsgHealth, nullptr, pPlayer->edict());
\t\tg_engfuncs.pfnWriteByte(pPlayer->m_iClientHealth);
\t\tg_engfuncs.pfnMessageEnd();
""",
        ),
        (
            """\t\tg_engfuncs.pfnWriteByte(v5);
\t\tg_engfuncs.pfnWriteShort((int)pPlayer->pev->frags);
\t\tg_engfuncs.pfnWriteShort(pPlayer->m_iDeaths);
\t\tg_engfuncs.pfnMessageEnd();
""",
            """\t\tg_engfuncs.pfnWriteByte(v5);
\t\tg_engfuncs.pfnWriteShort((int)pPlayer->pev->frags);
\t\tg_engfuncs.pfnWriteShort(pPlayer->m_iDeaths);
\t\tg_engfuncs.pfnWriteShort(0); // TFC player class
\t\tg_engfuncs.pfnWriteShort(g_pGameRules->GetTeamIndex(pPlayer->m_szTeamName) + 1); // team index
\t\tg_engfuncs.pfnMessageEnd();
""",
        ),
        (
            """\t\tg_engfuncs.pfnWriteByte(pPlayer->entindex());
\t\tg_engfuncs.pfnWriteShort((int)pPlayer->pev->frags);
\t\tg_engfuncs.pfnWriteShort(pPlayer->m_iDeaths);
\t\tg_engfuncs.pfnMessageEnd();
""",
            """\t\tg_engfuncs.pfnWriteByte(pPlayer->entindex());
\t\tg_engfuncs.pfnWriteShort((int)pPlayer->pev->frags);
\t\tg_engfuncs.pfnWriteShort(pPlayer->m_iDeaths);
\t\tg_engfuncs.pfnWriteShort(0); // TFC player class
\t\tg_engfuncs.pfnWriteShort(g_pGameRules->GetTeamIndex(pPlayer->m_szTeamName) + 1); // team index
\t\tg_engfuncs.pfnMessageEnd();
""",
        ),
    ],
    "src/game/server/op4/dlls/ctf/CTFGoalFlag.cpp": [
        # Two capture sites are indented one level deeper than the others.
        (
            """\t\t\t\tg_engfuncs.pfnWriteByte(pPlayer->entindex());
\t\t\t\tg_engfuncs.pfnWriteShort(pPlayer->pev->frags);
\t\t\t\tg_engfuncs.pfnWriteShort(pPlayer->m_iDeaths);
\t\t\t\tg_engfuncs.pfnMessageEnd();
""",
            """\t\t\t\tg_engfuncs.pfnWriteByte(pPlayer->entindex());
\t\t\t\tg_engfuncs.pfnWriteShort(pPlayer->pev->frags);
\t\t\t\tg_engfuncs.pfnWriteShort(pPlayer->m_iDeaths);
\t\t\t\tg_engfuncs.pfnWriteShort(0); // TFC player class
\t\t\t\tg_engfuncs.pfnWriteShort(g_pGameRules->GetTeamIndex(pPlayer->m_szTeamName) + 1); // team index
\t\t\t\tg_engfuncs.pfnMessageEnd();
""",
        ),
        (
            """\tg_engfuncs.pfnWriteByte(pPlayer->entindex());
\tg_engfuncs.pfnWriteShort(pPlayer->pev->frags);
\tg_engfuncs.pfnWriteShort(pPlayer->m_iDeaths);
\tg_engfuncs.pfnMessageEnd();
""",
            """\tg_engfuncs.pfnWriteByte(pPlayer->entindex());
\tg_engfuncs.pfnWriteShort(pPlayer->pev->frags);
\tg_engfuncs.pfnWriteShort(pPlayer->m_iDeaths);
\tg_engfuncs.pfnWriteShort(0); // TFC player class
\tg_engfuncs.pfnWriteShort(g_pGameRules->GetTeamIndex(pPlayer->m_szTeamName) + 1); // team index
\tg_engfuncs.pfnMessageEnd();
""",
        ),
    ],
    "src/game/server/triggers.cpp": [(
        """\t\t\tg_engfuncs.pfnWriteShort(pOtherPlayer->pev->frags);
\t\t\tg_engfuncs.pfnWriteShort(pOtherPlayer->m_iDeaths);
\t\t\tg_engfuncs.pfnMessageEnd();
""",
        """\t\t\tg_engfuncs.pfnWriteShort(pOtherPlayer->pev->frags);
\t\t\tg_engfuncs.pfnWriteShort(pOtherPlayer->m_iDeaths);
\t\t\tg_engfuncs.pfnWriteShort(0); // TFC player class
\t\t\tg_engfuncs.pfnWriteShort(g_pGameRules->GetTeamIndex(pOtherPlayer->m_szTeamName) + 1); // team index
\t\t\tg_engfuncs.pfnMessageEnd();
""",
    )],
}


def blob(data: bytes) -> str:
    return subprocess.run(["git", "hash-object", "--stdin"], input=data,
                          capture_output=True, check=True).stdout.decode().strip()


def main() -> int:
    chunks: list[str] = []
    for rel, edits in EDITS.items():
        path = TREE / rel
        current = path.read_text()
        # Reconstruct the pristine text by undoing the edits that are already
        # applied, so the generator can run against a patched or an unpatched
        # tree and always produce the same patch.
        old = current
        for before, after in reversed(edits):
            if before not in old and after in old:
                old = old.replace(after, before)
        new = old
        for before, after in edits:
            if before not in new:
                raise SystemExit(f"pattern not found in {rel}:\n{before}")
            new = new.replace(before, after)
        if new == old:
            raise SystemExit(f"no change produced for {rel}")
        diff = difflib.unified_diff(
            old.splitlines(keepends=True), new.splitlines(keepends=True),
            fromfile=f"a/{rel}", tofile=f"b/{rel}", n=3)
        body = "".join(diff)
        chunks.append(
            f"diff --git a/{rel} b/{rel}\n"
            f"index {blob(old.encode())[:7]}..{blob(new.encode())[:7]} 100644\n"
            f"{body}")
    OUT.write_text("".join(chunks))
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
