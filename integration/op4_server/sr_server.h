// BugfixedHL x Opposing Force - Speedrun Merge Kit
// Server-authoritative RTA run timer for the merged OP4 server DLL.
#pragma once

#include "extdll.h"
#include "sr_core.h"

// Registered in dlls/UserMessages.cpp by the merge (see plan.json).
extern int gmsgSRSplit;

void SR_Server_OnMapSpawn(const char* map);
void SR_Server_OnClientPutInServer(edict_t* pEntity);
void SR_Server_Split();
void SR_Server_Reset();
bool SR_Server_RunIsValid();

// Multiplayer match countdown fallback (Timer user message).
void SR_Server_MatchTimer_StartFrame();

// Single-player campaign run timer (BXT-style HUD timer).
void SR_Server_RunTimer_StartFrame();
void SR_Server_Triggers_StartFrame();
void SR_Server_RopeState_StartFrame();
bool SR_Server_RunTimer_ClientCommand(edict_t* pEntity, const char* pcmd);
void SR_Server_RunTimer_Stop();
void SR_Server_RunTimer_StopOnGeneWorm();
void SR_Server_OnClientDisconnect(edict_t* pEntity);
