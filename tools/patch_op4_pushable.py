#!/usr/bin/env python3
"""Make func_pushable switch between legacy and 25th Anniversary Object Boost.

The pinned ``halflife-op4-updated`` tree carries the HL25/Anniversary
func_pushable logic, which scales the pull impulse by ``frametime`` and caps
the box speed while pulling. The legacy code from ValveSoftware/halflife
branch ``steam_legacy`` (``dlls/func_break.cpp``) adds player velocity to the
box on every call, without a frametime or pull-speed cap, and assigns the box
velocity back to the player.

The prepared OP4 server mirrors the client preference ``cl_object_boost`` into
physics key ``ob``. This patch keeps both implementations in func_break.cpp
and chooses one at runtime for each player, so the BHL Advanced Options toggle
switches the shipped opfor.dll between the two behaviors.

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
// LF-LEGACY-PUSHABLE / LF-OBJECT-BOOST-TOGGLE: runtime-switchable 25th Anniversary and legacy
// GoldSrc behavior. The client's "Enable Object Boost" option is mirrored by
// the server into physics info key "ob": 1 selects legacy GoldSrc, 0 selects
// the pinned OP4 Updated (25th Anniversary) behavior.
static bool CPushable_ObjectBoostEnabled(entvars_t* pevToucher)
{
	if (!pevToucher || !(pevToucher->flags & FL_CLIENT))
		return true;

	const char* value = g_engfuncs.pfnGetPhysicsKeyValue(ENT(pevToucher), "ob");
	return value == NULL || *value == '\0' || atoi(value) != 0;
}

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
	const bool objectBoost = CPushable_ObjectBoostEnabled(pevToucher);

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
				if (!(pevToucher->button & (IN_FORWARD | IN_USE))) // Don't push unless the player is pushing forward and NOT use (pull)
					return;
			}
			else
			{
				// 25th Anniversary / OP4 Updated: use means pull, so touching
				// the box with use held does not push it.
				if (!!(pevToucher->button & IN_USE)) // Don't push unless the player is not useing (pull)
					return;
			}
		}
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

	if (objectBoost)
	{
		// Legacy GoldSrc: add momentum on every call; do not scale by frametime
		// and do not cap the pull speed. Object Boost depends on this.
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
	else
	{
		// Pinned OP4 Updated / 25th Anniversary behavior.
		// This used to be added every 'frame', but to be consistent at high fps,
		// now act as if it's added at a constant rate with a fudge factor.
		extern cvar_t sv_pushable_fixed_tick_fudge;

		if (!push && sv_pushable_fixed_tick_fudge.value >= 0.0f)
		{
			factor *= gpGlobals->frametime * sv_pushable_fixed_tick_fudge.value;
		}

		// JoshA: Always apply this if pushing, or if under the player's velocity.
		if (push || (abs(pev->velocity.x) < abs(pevToucher->velocity.x - pevToucher->velocity.x * factor)))
			pev->velocity.x += pevToucher->velocity.x * factor;
		if (push || (abs(pev->velocity.y) < abs(pevToucher->velocity.y - pevToucher->velocity.y * factor)))
			pev->velocity.y += pevToucher->velocity.y * factor;

		float length = sqrt(pev->velocity.x * pev->velocity.x + pev->velocity.y * pev->velocity.y);
		if (length > MaxSpeed())
		{
			pev->velocity.x = (pev->velocity.x * MaxSpeed() / length);
			pev->velocity.y = (pev->velocity.y * MaxSpeed() / length);
		}
		if (playerTouch)
		{
			// JoshA: Match the player to our pushable's velocity.
			// Previously this always happened, but it should only
			// happen if the player is pushing (or rather, being pushed.)
			// This either stops the player in their tracks or nudges them along.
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
        ("pfnGetPhysicsKeyValue(ENT(pevToucher), \"ob\")",
         "per-player Object Boost physics key"),
        ("if (!(pevToucher->button & (IN_FORWARD | IN_USE)))",
         "legacy touch push condition"),
        ("pev->velocity.x += pevToucher->velocity.x * factor;",
         "legacy per-call x accumulation"),
        ("pev->velocity.y += pevToucher->velocity.y * factor;",
         "legacy per-call y accumulation"),
        ("if (push && (length > MaxSpeed()))",
         "legacy pull speed uncapped"),
        ("pevToucher->velocity.x = pev->velocity.x;",
         "legacy player velocity copy"),
        ("if (!!(pevToucher->button & IN_USE))",
         "25th Anniversary touch push condition"),
        ("factor *= gpGlobals->frametime * sv_pushable_fixed_tick_fudge.value;",
         "25th Anniversary frametime-scaled pull"),
        ("if (push || (abs(pev->velocity.x) < abs(pevToucher->velocity.x - pevToucher->velocity.x * factor)))",
         "25th Anniversary pull accumulation"),
        ("if (length > MaxSpeed())",
         "25th Anniversary speed cap"),
    )
    for needle, label in required:
        if needle not in text:
            errors.append(f"missing {label}")

    for forbidden, label in (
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
