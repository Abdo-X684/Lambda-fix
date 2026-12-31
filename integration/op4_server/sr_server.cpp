// BugfixedHL x Opposing Force - Speedrun Merge Kit
// Integration glue only: compiled inside the merged OP4 server DLL.
//
// The timer never reads the renderer clock: sr::SystemClock is monotonic.
// Every level change is a split and is broadcast to clients via SRSplit, so
// the HUD shows server time rather than a client-side guess.
//
// v0.1.1: register the sr_* cvars on the server as well (an unregistered cvar
// reads back as 0, which used to suppress every split broadcast and every
// console announce), print a loud load banner and add `sr_status` so it is
// trivial to confirm that THIS hl.so is loaded.
#include "extdll.h"
#include "util.h"
#include "cbase.h"
#include "gamerules.h"
#include "player.h"

#include "sr_core.h"
#include "sr_server.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>

#define SR_KIT_VERSION "0.1.1"

int gmsgSRSplit = 0;
int gmsgRunTimer = 0;
int gmsgShowTriggers = 0;
int gmsgTimer = 0;
int gmsgRopeState = 0;

// GoldSrc compiles with -fno-exceptions; keep the guard on the host and make
// it a no-op branch inside the engine.
#if defined(__cpp_exceptions) || defined(__EXCEPTIONS) || defined(_CPPUNWIND)
#define SR_TRY try
#define SR_CATCH_ALL catch (const std::exception&)
#else
#define SR_TRY if (true)
#define SR_CATCH_ALL if (false)
#endif

namespace {
sr::SystemClock g_Clock;
sr::RunTimer g_Timer(g_Clock);
char g_LastMap[64] = {};
bool g_Valid = true;
bool g_CommandsRegistered = false;
bool g_Announced = false;

// Single-player campaign run timer state. This is session-local and is not
// stored in save data, matching BXT's session timer behavior.
double g_runTimerSeconds = 0.0;
bool g_runTimerRunning = false;
bool g_runTimerStarted = false;
bool g_runTimerAutoStartUsed = false;
char g_runTimerLastMap[64] = {};

// OP4's CBasePlayer has no BHL-style IsConnected flag. Track connected
// client slots from the server lifecycle hooks so stale edicts are ignored.
constexpr int kRunTimerPlayerSlots = 33;
bool g_runTimerConnected[kRunTimerPlayerSlots] = {};

bool RunTimer_IsConnectedSlot(int index, const CBaseEntity* player) {
    return index >= 1 && index < kRunTimerPlayerSlots &&
           g_runTimerConnected[index] && player && player->pev;
}

void RunTimer_Send(edict_t* pPlayer) {
    if (!pPlayer || gmsgRunTimer == 0) {
        return;
    }
    // The protocol can represent runs of up to approximately 24 days.
    const double maxSeconds = 2147483.0;
    const int milliseconds = static_cast<int>(
        (g_runTimerSeconds < maxSeconds ? g_runTimerSeconds : maxSeconds) * 1000.0);
    MESSAGE_BEGIN(MSG_ONE_UNRELIABLE, gmsgRunTimer, NULL, pPlayer);
    WRITE_LONG(milliseconds);
    WRITE_BYTE(g_runTimerRunning ? 1 : 0);
    MESSAGE_END();
}

void RunTimer_SendStop() {
    if (gmsgRunTimer == 0) {
        return;
    }
    // Milliseconds -1 tells clients to stop their local (BXT style) timer.
    for (int i = 1; i <= gpGlobals->maxClients; ++i) {
        CBaseEntity* recipient = UTIL_PlayerByIndex(i);
        if (RunTimer_IsConnectedSlot(i, recipient)) {
            MESSAGE_BEGIN(MSG_ONE_UNRELIABLE, gmsgRunTimer, NULL, recipient->edict());
            WRITE_LONG(-1);
            WRITE_BYTE(0);
            MESSAGE_END();
        }
    }
}

void RunTimer_ResetIfLastClientLeaves(edict_t* leaving) {
    for (int i = 1; i <= gpGlobals->maxClients; ++i) {
        CBaseEntity* player = UTIL_PlayerByIndex(i);
        if (RunTimer_IsConnectedSlot(i, player) && player->edict() != leaving) {
            return;
        }
    }
    g_runTimerSeconds = 0.0;
    g_runTimerRunning = false;
    g_runTimerStarted = false;
    g_runTimerAutoStartUsed = false;
    g_runTimerLastMap[0] = 0;
}

// Registered with CVAR_REGISTER below; without this, CVAR_GET_FLOAT() on an
// unknown cvar returns 0 even when speedrun.cfg set it to 1.
cvar_t sr_cv_net_splits = {"sr_net_splits", "1", FCVAR_SERVER};
cvar_t sr_cv_splits_announce = {"sr_splits_announce", "1", FCVAR_SERVER};
cvar_t sr_cv_practice_mode = {"sr_practice_mode", "0", FCVAR_SERVER};
cvar_t sr_cv_version = {"sr_version", SR_KIT_VERSION, FCVAR_SERVER};

float SrCvar(const char* name, float fallback) {
    const float value = CVAR_GET_FLOAT(name);
    // An unregistered cvar is indistinguishable from "set to 0", so fall back
    // to the built-in default when the engine knows nothing about it.
    return value == 0.0f ? fallback : value;
}

bool CheatsEnabled() {
    return CVAR_GET_FLOAT("sv_cheats") != 0.0f;
}

int ClampToLong(sr::Ms value) {
    if (value > 2147483647LL) return 2147483647;
    if (value < -2147483648LL) return -2147483648;
    return static_cast<int>(value);
}

void BroadcastSplit(const char* map, const sr::Split& split) {
    if (gmsgSRSplit == 0 || SrCvar("sr_net_splits", 1.0f) == 0.0f) {
        return;
    }
    MESSAGE_BEGIN(MSG_ALL, gmsgSRSplit);
    WRITE_LONG(ClampToLong(split.at));
    WRITE_LONG(ClampToLong(split.delta));
    WRITE_BYTE(split.has_pb ? 1 : 0);
    WRITE_STRING(map);
    MESSAGE_END();
}

void SplitNow(const char* map) {
    if (!map || !map[0] || !sr::Route::IsKnownMap(map)) {
        return;
    }
    if (!g_Timer.IsRunning()) {
        return;
    }
    SR_TRY {
        // The engine build disables C++ exceptions, so RunTimer reports invalid
        // state/order by returning -1 instead of throwing. Never assume a split
        // was appended: back() on an empty vector is undefined behavior and a
        // failed route transition must not rebroadcast a stale split.
        if (g_Timer.SplitAt(map) < 0 || g_Timer.Splits().empty()) {
            return;
        }
        const sr::Split& split = g_Timer.Splits().back();
        if (split.map != map) {
            return;
        }
        if (SrCvar("sr_splits_announce", 1.0f) != 0.0f) {
            ALERT(at_console, "[BHLxOP4] split %s: %s (%c%s vs PB)\n", map,
                  sr::FormatTime(split.at).c_str(), split.delta < 0 ? '-' : '+',
                  sr::FormatTime(split.delta < 0 ? -split.delta : split.delta).c_str());
        }
        BroadcastSplit(map, split);
    } SR_CATCH_ALL {
        // Skipping backwards in the route (practice) must not crash a run.
    }
}

void Command_Split() { SplitNow(g_LastMap); }

void Command_Reset() {
    SR_Server_Reset();
    g_Timer.Start();
    ALERT(at_console, "[BHLxOP4] run reset\n");
}

void Command_Practice() {
    const float current = SrCvar("sr_practice_mode", 0.0f);
    CVAR_SET_FLOAT("sr_practice_mode", current != 0.0f ? 0.0f : 1.0f);
    ALERT(at_console, "[BHLxOP4] practice mode %s\n",
          current != 0.0f ? "off" : "on (PB writes disabled)");
}

void Command_Status() {
    ALERT(at_console, "\n[BHLxOP4] ============================================\n");
    ALERT(at_console, "[BHLxOP4]  BugfixedHL x OP4 Speedrun v" SR_KIT_VERSION "\n");
    ALERT(at_console, "[BHLxOP4]  hl.so LOADED - merge is active\n");
    ALERT(at_console, "[BHLxOP4]  map=%s  timer=%s  run=%s  elapsed=%s\n",
          g_LastMap[0] ? g_LastMap : "(none)",
          g_Timer.IsRunning() ? "running" : "stopped",
          SR_Server_RunIsValid() ? "valid" : "invalid",
          sr::FormatTime(g_Timer.ElapsedMs()).c_str());
    ALERT(at_console, "[BHLxOP4]  sv_cheats=%s  sr_net_splits=%.0f  sr_practice_mode=%.0f\n",
          CheatsEnabled() ? "ON (invalid)" : "0",
          CVAR_GET_FLOAT("sr_net_splits"), CVAR_GET_FLOAT("sr_practice_mode"));
    ALERT(at_console, "[BHLxOP4]  route: 39 maps / 13 chapter splits\n");
    ALERT(at_console, "[BHLxOP4]  commands: sr_split sr_reset sr_practice_toggle sr_status\n");
    ALERT(at_console, "[BHLxOP4] ============================================\n\n");
}

void RegisterCommands() {
    if (g_CommandsRegistered) {
        return;
    }
    CVAR_REGISTER(&sr_cv_net_splits);
    CVAR_REGISTER(&sr_cv_splits_announce);
    CVAR_REGISTER(&sr_cv_practice_mode);
    CVAR_REGISTER(&sr_cv_version);
    g_engfuncs.pfnAddServerCommand("sr_split", Command_Split);
    g_engfuncs.pfnAddServerCommand("sr_reset", Command_Reset);
    g_engfuncs.pfnAddServerCommand("sr_practice_toggle", Command_Practice);
    g_engfuncs.pfnAddServerCommand("sr_status", Command_Status);
    g_CommandsRegistered = true;
}
}  // namespace

void SR_Server_OnMapSpawn(const char* map) {
    RegisterCommands();
    // Fallback for builds where UserMessages.cpp was not patched.
    if (gmsgSRSplit == 0) {
        gmsgSRSplit = REG_USER_MSG("SRSplit", -1);
    }
    if (!g_Announced) {
        ALERT(at_console, "\n[BHLxOP4] ============================================\n");
        ALERT(at_console, "[BHLxOP4]  BugfixedHL x OP4 Speedrun v" SR_KIT_VERSION "\n");
        ALERT(at_console, "[BHLxOP4]  server DLL LOADED - type sr_status in console\n");
        ALERT(at_console, "[BHLxOP4] ============================================\n\n");
        g_Announced = true;
    }
    if (!map || !map[0]) {
        return;
    }
    if (CheatsEnabled()) {
        g_Valid = false;
        ALERT(at_console, "[BHLxOP4] sv_cheats is on - this run is INVALID\n");
    }
    if (!g_Timer.IsRunning() && !g_Timer.IsFinished()) {
        g_Timer.Start();
    }
    if (std::strcmp(g_LastMap, map) == 0) {
        return;  // save/load reload of the same map: no duplicate split
    }
    std::snprintf(g_LastMap, sizeof(g_LastMap), "%s", map);
    SplitNow(map);
}

void SR_Server_OnClientPutInServer(edict_t* pEntity) {
    if (pEntity) {
        const int index = ENTINDEX(pEntity);
        if (index >= 1 && index < kRunTimerPlayerSlots) {
            g_runTimerConnected[index] = true;
        }
    }
    if (CheatsEnabled()) {
        g_Valid = false;
    }
    ALERT(at_console, "[BHLxOP4] timer ready - sv_cheats=%s, run %s\n",
          CheatsEnabled() ? "ON (invalid)" : "0",
          SR_Server_RunIsValid() ? "valid" : "invalid");
}

void SR_Server_Split() { SplitNow(g_LastMap); }

void SR_Server_Reset() {
    g_Timer.Reset();
    g_LastMap[0] = '\0';
    g_Valid = !CheatsEnabled();
}

bool SR_Server_RunIsValid() {
    return g_Valid && !CheatsEnabled() &&
           CVAR_GET_FLOAT("sr_practice_mode") == 0.0f;
}


void SR_Server_RopeState_StartFrame() {
    // Tell every client whether it is holding a rope. The client normally
    // suppresses jump while airborne (cl_jumptype), which also suppresses the
    // jump input the OP4 rope needs to release. Sending the authoritative
    // rope flag lets the client keep sending jump on a rope.
    if (!g_pGameRules || g_fGameOver) {
        return;
    }
    if (gmsgRopeState == 0) {
        gmsgRopeState = REG_USER_MSG("RopeState", 1);
    }
    if (gmsgRopeState == 0) {
        return;
    }
    for (int i = 1; i <= gpGlobals->maxClients; ++i) {
        CBaseEntity* recipient = UTIL_PlayerByIndex(i);
        if (!RunTimer_IsConnectedSlot(i, recipient)) {
            continue;
        }
        CBasePlayer* player = static_cast<CBasePlayer*>(recipient);
        MESSAGE_BEGIN(MSG_ONE_UNRELIABLE, gmsgRopeState, NULL, recipient->edict());
        WRITE_BYTE(player->IsOnRope() ? 1 : 0);
        MESSAGE_END();
    }
}

void SR_Server_Triggers_StartFrame() {
    // Single-player trigger visualization: send the live trigger list so the
    // client draws active/inactive states and removes triggered-once volumes
    // like BXT's server-edict rendering.
    if (gpGlobals->deathmatch || !g_pGameRules || g_fGameOver ||
        gpGlobals->maxClients != 1) {
        return;
    }
    if (gmsgShowTriggers == 0) {
        gmsgShowTriggers = REG_USER_MSG("ShowTriggers", -1);
    }
    if (gmsgShowTriggers == 0) {
        return;
    }
    static double lastSend = -1.0;
    static char lastMap[64] = {};
    const char* mapName = gpGlobals->mapname ? STRING(gpGlobals->mapname) : "";
    if (std::strcmp(mapName, lastMap) != 0) {
        std::snprintf(lastMap, sizeof(lastMap), "%s", mapName);
        lastSend = -1.0;
    }
    if (lastSend >= 0.0 && gpGlobals->time >= lastSend &&
        gpGlobals->time - lastSend < 0.2) {
        return;
    }
    lastSend = gpGlobals->time;

    edict_t* recipient = NULL;
    for (int i = 1; i <= gpGlobals->maxClients; ++i) {
        CBaseEntity* player = UTIL_PlayerByIndex(i);
        if (RunTimer_IsConnectedSlot(i, player)) {
            recipient = player->edict();
            break;
        }
    }
    if (!recipient) {
        return;
    }

    const int maxTriggers = 1000;
    int count = 0;
    for (int e = 1; e < gpGlobals->maxEntities; ++e) {
        edict_t* ent = g_engfuncs.pfnPEntityOfEntIndex(e);
        if (!ent || ent->free || !ent->v.classname || !ent->v.model) {
            continue;
        }
        const char* classname = STRING(ent->v.classname);
        const bool isTrigger = std::strncmp(classname, "trigger_", 8) == 0;
        const bool isLadder = std::strncmp(classname, "func_ladder", 11) == 0;
        if (!isTrigger && !isLadder) {
            continue;
        }
        const char* model = STRING(ent->v.model);
        if (!model || model[0] != '*' || model[1] == '\0') {
            continue;
        }
        const int submodel = atoi(model + 1);
        if (submodel <= 0) {
            continue;
        }
        ++count;
    }
    if (count > maxTriggers) {
        count = maxTriggers;
    }

    MESSAGE_BEGIN(MSG_ONE_UNRELIABLE, gmsgShowTriggers, NULL, recipient);
    WRITE_SHORT(count);
    int written = 0;
    for (int e = 1; e < gpGlobals->maxEntities && written < count; ++e) {
        edict_t* ent = g_engfuncs.pfnPEntityOfEntIndex(e);
        if (!ent || ent->free || !ent->v.classname || !ent->v.model) {
            continue;
        }
        const char* classname = STRING(ent->v.classname);
        const bool isTrigger = std::strncmp(classname, "trigger_", 8) == 0;
        const bool isLadder = std::strncmp(classname, "func_ladder", 11) == 0;
        if (!isTrigger && !isLadder) {
            continue;
        }
        const char* model = STRING(ent->v.model);
        if (!model || model[0] != '*' || model[1] == '\0') {
            continue;
        }
        const int submodel = atoi(model + 1);
        if (submodel <= 0) {
            continue;
        }
        const bool active = ent->v.solid != SOLID_NOT ||
                            std::strcmp(classname, "trigger_transition") == 0;
        WRITE_SHORT(submodel);
        WRITE_BYTE(active ? 1 : 0);
        ++written;
    }
    MESSAGE_END();
}

void SR_Server_MatchTimer_StartFrame() {
    // Multiplayer match countdown fallback: clients normally query the
    // server rules over UDP for mp_timeleft, which can be blocked or slow.
    // Sending the same timer as a reliable game message keeps the HUD
    // countdown alive on this server and lets it clear itself when there is
    // no time limit.
    if (gpGlobals->maxClients <= 1 && !gpGlobals->deathmatch) {
        return;
    }
    if (gmsgTimer == 0) {
        gmsgTimer = REG_USER_MSG("Timer", 8);
    }
    if (gmsgTimer == 0) {
        return;
    }
    static double lastSend = -1.0;
    static char lastMap[64] = {};
    const char* mapName = gpGlobals->mapname ? STRING(gpGlobals->mapname) : "";
    if (std::strcmp(mapName, lastMap) != 0) {
        std::snprintf(lastMap, sizeof(lastMap), "%s", mapName);
        lastSend = -1.0;
    }
    if (lastSend >= 0.0 && gpGlobals->time >= lastSend &&
        gpGlobals->time - lastSend < 0.25) {
        return;
    }
    lastSend = gpGlobals->time;

    const int effectiveTime = static_cast<int>(gpGlobals->time);
    const float limit = CVAR_GET_FLOAT("mp_timelimit") * 60.0f;
    float remaining = CVAR_GET_FLOAT("mp_timeleft");
    if (remaining <= 0.0f && limit > 0.0f) {
        remaining = limit - gpGlobals->time;
    }
    int timelimit = 0;
    if (remaining > 0.0f) {
        // The client displays floor(timelimit - effectiveTime); round the
        // remaining time up so the last second does not disappear early.
        timelimit = effectiveTime + static_cast<int>(remaining + 0.999f);
    }

    for (int i = 1; i <= gpGlobals->maxClients; ++i) {
        CBaseEntity* recipient = UTIL_PlayerByIndex(i);
        if (!RunTimer_IsConnectedSlot(i, recipient)) {
            continue;
        }
        MESSAGE_BEGIN(MSG_ONE_UNRELIABLE, gmsgTimer, NULL, recipient->edict());
        WRITE_LONG(timelimit);
        WRITE_LONG(effectiveTime);
        MESSAGE_END();
    }
}

void SR_Server_RunTimer_StartFrame() {
    if (gpGlobals->deathmatch || !g_pGameRules || g_fGameOver) {
        return;
    }
    if (gmsgRunTimer == 0) {
        gmsgRunTimer = REG_USER_MSG("RunTimer", 5);
    }
	const char* mapName = STRING(gpGlobals->mapname);
	if (mapName && !FStrEq(mapName, g_runTimerLastMap)) {
		// Entering the campaign start from another map is a new run.
		if (FStrEq(mapName, "of0a0") && g_runTimerLastMap[0]) {
			g_runTimerSeconds = 0.0;
			g_runTimerRunning = g_runTimerStarted = g_runTimerAutoStartUsed = false;
		}
		std::snprintf(g_runTimerLastMap, sizeof(g_runTimerLastMap), "%s", mapName);
	}
	CBaseEntity* runner = NULL;
	for (int i = 1; i <= gpGlobals->maxClients; ++i) {
		CBaseEntity* candidate = UTIL_PlayerByIndex(i);
		if (RunTimer_IsConnectedSlot(i, candidate)) {
			runner = candidate;
			break;
		}
	}
	if (!runner) {
		return;
	}
	// Use the first connected player's archived choices for this shared
	// campaign timer; its state is broadcast to every connected client.
	char* info = g_engfuncs.pfnGetInfoKeyBuffer(runner->edict());
	const char* campaign = g_engfuncs.pfnInfoKeyValue(info, "cl_run_start_campaign");
	// The client cvar defaults to 1; treat a missing userinfo key as enabled.
	const bool startCampaign = !campaign || !campaign[0] || atoi(campaign) != 0;
	const char* of1a1 = g_engfuncs.pfnInfoKeyValue(info, "cl_run_start_of1a1");
	const bool startOf1a1 = of1a1 && atoi(of1a1) != 0;
	if (!g_runTimerAutoStartUsed && !g_runTimerStarted &&
		((startCampaign && FStrEq(mapName, "of0a0")) ||
		 (startOf1a1 && FStrEq(mapName, "of1a1")))) {
		g_runTimerSeconds = 0.0;
		g_runTimerAutoStartUsed = g_runTimerStarted = g_runTimerRunning = true;
	}
	if (g_runTimerRunning && gpGlobals->frametime > 0.0f) {
		g_runTimerSeconds += gpGlobals->frametime;
	}
	for (int i = 1; i <= gpGlobals->maxClients; ++i) {
		CBaseEntity* recipient = UTIL_PlayerByIndex(i);
		if (RunTimer_IsConnectedSlot(i, recipient)) {
			RunTimer_Send(recipient->edict());
		}
	}
}

bool SR_Server_RunTimer_ClientCommand(edict_t* pEntity, const char* pcmd) {
	if (!pEntity || !pcmd || gpGlobals->deathmatch || ENTINDEX(pEntity) != 1) {
		return false;
	}
	if (FStrEq(pcmd, "lf_run_start")) {
		g_runTimerStarted = g_runTimerAutoStartUsed = g_runTimerRunning = true;
		RunTimer_Send(pEntity);
		return true;
	}
	if (FStrEq(pcmd, "lf_run_stop")) {
		SR_Server_RunTimer_Stop();
		RunTimer_Send(pEntity);
		return true;
	}
	if (FStrEq(pcmd, "lf_run_reset")) {
		g_runTimerSeconds = 0.0;
		g_runTimerRunning = false;
		g_runTimerStarted = false;
		// Reset is explicit: never unexpectedly restart on the next frame.
		g_runTimerAutoStartUsed = true;
		RunTimer_Send(pEntity);
		return true;
	}
	return false;
}

void SR_Server_RunTimer_Stop() {
	g_runTimerRunning = false;
}

void SR_Server_RunTimer_StopOnGeneWorm() {
	CBaseEntity* runner = NULL;
	for (int i = 1; i <= gpGlobals->maxClients; ++i) {
		CBaseEntity* candidate = UTIL_PlayerByIndex(i);
		if (RunTimer_IsConnectedSlot(i, candidate)) {
			runner = candidate;
			break;
		}
	}
	if (!runner) {
		SR_Server_RunTimer_Stop();
		return;
	}
	char* info = g_engfuncs.pfnGetInfoKeyBuffer(runner->edict());
	const char* stop = g_engfuncs.pfnInfoKeyValue(info, "cl_run_stop_geneworm");
	// The client cvar defaults to 1; treat a missing userinfo key as enabled.
	if (!stop || !stop[0] || atoi(stop) != 0) {
		SR_Server_RunTimer_Stop();
		RunTimer_SendStop();
	}
}

void SR_Server_OnClientDisconnect(edict_t* pEntity) {
	if (!pEntity) {
		return;
	}
	const int index = ENTINDEX(pEntity);
	if (index >= 1 && index < kRunTimerPlayerSlots) {
		g_runTimerConnected[index] = false;
	}
	RunTimer_ResetIfLastClientLeaves(pEntity);
}
