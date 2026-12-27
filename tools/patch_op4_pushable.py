#!/usr/bin/env python3
"""Restore legacy Half-Life func_pushable behavior in the OP4 server tree.

The pinned ``halflife-op4-updated`` tree carries the HL25/Anniversary
func_pushable logic, which scales the pull impulse by ``frametime`` and caps
the box speed while pulling.  That removes the legacy Object Boost used in
Half-Life speedruns.

The legacy code from ValveSoftware/halflife branch ``steam_legacy``
(``dlls/func_break.cpp``) instead adds player velocity to the box on every
call, without a frametime or pull-speed cap, and assigns the box velocity back
to the player.  This patch restores that logic in the prepared OP4 server
source that produces ``opfor.dll``.

Usage:
    python tools/patch_op4_pushable.py --tree build/op4-msvc
    python tools/patch_op4_pushable.py --check
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPSTREAM = ROOT / ".cache/upstreams/op4/dlls/func_break.cpp"

MARKER = "LF-LEGACY-PUSHABLE"
START_MARKER = "// Pull the func_pushable"
END_MARKER = "#if 0\nvoid CPushable::StopSound()"

LEGACY_PUSHABLE = r'''// Pull the func_pushable
// LF-LEGACY-PUSHABLE: restored from ValveSoftware/halflife steam_legacy
// dlls/func_break.cpp. Do not frametime-scale or cap pulls; Object Boost
// depends on the original per-frame velocity accumulation.
void CPushable::Use(CBaseEntity* pActivator, CBaseEntity* pCaller, USE_TYPE useType, float value)
{
	if (!pActivator || !pActivator->IsPlayer())
	{
		if ((pev->spawnflags & SF_PUSH_BREAKABLE) != 0)
			this->CBreakable::Use(pActivator, pCaller, useType, value);
		return;
	}

	if (pActivator->pev->velocity != g_vecZero)
		Move(pActivator, false);
}


void CPushable::Touch(CBaseEntity* pOther)
{
	if (FClassnameIs(pOther->pev, "worldspawn"))
		return;

	Move(pOther, true);
}


void CPushable::Move(CBaseEntity* pOther, bool push)
{
	entvars_t* pevToucher = pOther->pev;
	bool playerTouch = false;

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
		if (push && !(pevToucher->button & (IN_FORWARD | IN_USE))) // Don't push unless the player is pushing forward and NOT use (pull)
			return;
		playerTouch = true;
	}

	float factor;

	if (playerTouch)
	{
		if ((pevToucher->flags & FL_ONGROUND) == 0) // Don't push away from jumping/falling players unless in water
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

	pev->velocity.x += pevToucher->velocity.x * factor;
	pev->velocity.y += pevToucher->velocity.y * factor;

	float length = sqrt(pev->velocity.x * pev->velocity.x + pev->velocity.y * pev->velocity.y);
	if (push && (length > MaxSpeed()))
	{
		pev->velocity.x = (pev->velocity.x * MaxSpeed() / length);
		pev->velocity.y = (pev->velocity.y * MaxSpeed() / length);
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

'''


def patch_text(text: str) -> tuple[str, list[str]]:
    errors: list[str] = []
    if MARKER in text:
        return text, errors

    begin = text.find(START_MARKER)
    end = text.find(END_MARKER)
    if begin < 0:
        errors.append("func_pushable block start not found")
    elif end < 0:
        errors.append("func_pushable block end not found")
    elif end <= begin:
        errors.append("func_pushable block markers are out of order")
    else:
        text = text[:begin] + LEGACY_PUSHABLE + text[end:]
    return text, errors


def verify_text(text: str) -> list[str]:
    errors: list[str] = []
    if MARKER not in text:
        errors.append("legacy pushable marker missing")

    required = (
        ("pev->velocity.x += pevToucher->velocity.x * factor;",
         "legacy per-call x accumulation"),
        ("pev->velocity.y += pevToucher->velocity.y * factor;",
         "legacy per-call y accumulation"),
        ("if (push && (length > MaxSpeed()))",
         "legacy pull speed uncapped"),
        ("pevToucher->velocity.x = pev->velocity.x;",
         "legacy player velocity copy"),
        ("if (push && !(pevToucher->button & (IN_FORWARD | IN_USE)))",
         "legacy touch push condition"),
    )
    for needle, label in required:
        if needle not in text:
            errors.append(f"missing {label}")

    for forbidden, label in (
        ("sv_pushable_fixed_tick_fudge", "HL25 frametime fudge"),
        ("factor *= gpGlobals->frametime", "frametime-scaled pull"),
        ("m_bPushBoostArmed", "custom Lambda-fix release boost"),
        ("m_vecPushBoost", "custom Lambda-fix stored boost"),
        ("void CPushable::PushThink()", "self-driven push think"),
    ):
        if forbidden in text:
            errors.append(f"still contains {label}")

    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", type=Path,
                    help="prepared OP4 server tree (contains dlls/func_break.cpp)")
    ap.add_argument("--check", action="store_true",
                    help="patch the pinned upstream copy in memory and verify")
    args = ap.parse_args()

    if args.check:
        if not UPSTREAM.is_file():
            raise SystemExit(f"missing {UPSTREAM} (run: make fetch)")
        text = UPSTREAM.read_text(encoding="utf-8")
        patched, errors = patch_text(text)
        if errors:
            print("patch failed:", *errors, sep="\n  ")
            return 1
        errors = verify_text(patched)
        if errors:
            print("verify failed:", *errors, sep="\n  ")
            return 1
        print("legacy func_pushable patch OK (dry run against the pinned upstream)")
        return 0

    if not args.tree:
        raise SystemExit("pass --tree <dir> or --check")

    target = args.tree / "dlls/func_break.cpp"
    if not target.is_file():
        raise SystemExit(f"missing {target} (run: python tools/prepare_op4_msvc_server.py)")

    text = target.read_text(encoding="utf-8")
    if MARKER in text:
        print(f"{target} already patched")
        return 0

    patched, errors = patch_text(text)
    if errors:
        print("patch failed:", *errors, sep="\n  ")
        return 1
    errors = verify_text(patched)
    if errors:
        print("verify failed:", *errors, sep="\n  ")
        return 1

    target.write_text(patched, encoding="utf-8")
    print(f"patched {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
