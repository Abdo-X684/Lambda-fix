/***
*
*	Copyright (c) 2012, AGHL.RU. All rights reserved.
*
****/
//
// CHudTimer.cpp
//
// implementation of CHudTimer class
//

#include <time.h>

#include "timer.h"
#include "hud.h"
#include "cl_util.h"
#include "parsemsg.h"
#include "net_api.h"
#include "net.h"
#include "demo.h"
#include "demo_api.h"
#include "gameui/gameui_viewport.h"
#include "cmd_function_t.h"

#define NET_API gEngfuncs.pNetAPI

#define TIMER_Y             0.04
#define TIMER_Y_NEXT_OFFSET 0.04
#define TIMER_RED_R         255
#define TIMER_RED_G         16
#define TIMER_RED_B         16
#define CUSTOM_TIMER_R      0
#define CUSTOM_TIMER_G      160
#define CUSTOM_TIMER_B      0

ConVar hud_run_timer_color("hud_run_timer_color", "255 160 0", FCVAR_BHL_ARCHIVE, "Speedrun timer color");
ConVar hud_run_timer("hud_run_timer", "0", FCVAR_BHL_ARCHIVE, "Show the OP4 speedrun timer");
ConVar cl_run_start_campaign("cl_run_start_campaign", "1", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO, "Automatically start the run timer in of0a0");
ConVar cl_run_start_of1a1("cl_run_start_of1a1", "0", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO, "Automatically start the run timer in of1a1");
ConVar cl_run_stop_geneworm("cl_run_stop_geneworm", "1", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO, "Stop the run timer when the Gene Worm dies");
ConVar cl_run_pause_on_escape("cl_run_pause_on_escape", "1", FCVAR_BHL_ARCHIVE, "Stop the run timer while the ESC menu is open");
extern bool g_bGamePaused;
extern bool g_bServerPaused;

static CmdFunction s_pfnRunTimerLoadCommand = nullptr;
static CmdFunction s_pfnRunTimerReloadCommand = nullptr;

static void RunTimerLoadCommand()
{
	if (CHudTimer::Get())
		CHudTimer::Get()->NotifyLoadCommand();
	if (s_pfnRunTimerLoadCommand)
		s_pfnRunTimerLoadCommand();
}

static void RunTimerReloadCommand()
{
	if (CHudTimer::Get())
		CHudTimer::Get()->NotifyLoadCommand();
	if (s_pfnRunTimerReloadCommand)
		s_pfnRunTimerReloadCommand();
}

CON_COMMAND(lf_timer_start, "Start or resume the single-player run timer")
{
	if (CHudTimer::Get())
		CHudTimer::Get()->StartRunTimer();
}
CON_COMMAND(lf_timer_stop, "Stop the single-player run timer")
{
	if (CHudTimer::Get())
		CHudTimer::Get()->StopRunTimer();
}
CON_COMMAND(lf_timer_reset, "Reset and stop the single-player run timer")
{
	if (CHudTimer::Get())
		CHudTimer::Get()->ResetRunTimer();
}

CON_COMMAND(customtimer, "Sets a timer to count down from N secs to zero")
{
	CHudTimer::Get()->CustomTimerCommand();
}

enum RulesRequestStatus
{
	SOCKET_NONE = 0,
	SOCKET_IDLE = 1,
	SOCKET_AWAITING_CODE = 2,
	SOCKET_AWAITING_ANSWER = 3,
};
RulesRequestStatus g_eRulesRequestStatus = SOCKET_NONE;
NetSocket g_timerSocket = 0; // We will declare socket here to not include winsocks in hud.h

DEFINE_HUD_ELEM(CHudTimer);

void CHudTimer::Init()
{
	BaseHudClass::Init();

	HookMessage<&CHudTimer::MsgFunc_Timer>("Timer");
	HookMessage<&CHudTimer::MsgFunc_RunTimer>("RunTimer");

	m_iFlags |= HUD_ACTIVE;

	m_pCvarHudTimer = gEngfuncs.pfnRegisterVariable("hud_timer", "1", FCVAR_BHL_ARCHIVE);
	m_pCvarHudTimerSync = gEngfuncs.pfnRegisterVariable("hud_timer_sync", "1", FCVAR_BHL_ARCHIVE);
	m_pCvarHudNextmap = gEngfuncs.pfnRegisterVariable("hud_nextmap", "1", FCVAR_BHL_ARCHIVE);
	for (cmd_function_t *item = gEngfuncs.GetFirstCmdFunctionHandle(); item; item = item->next)
	{
		if (!strcmp(item->name, "load") && !s_pfnRunTimerLoadCommand)
		{
			s_pfnRunTimerLoadCommand = item->function;
			item->function = RunTimerLoadCommand;
		}
		else if (!strcmp(item->name, "reload") && !s_pfnRunTimerReloadCommand)
		{
			s_pfnRunTimerReloadCommand = item->function;
			item->function = RunTimerReloadCommand;
		}
	}
};

void CHudTimer::VidInit()
{
	m_pCvarMpTimelimit = gEngfuncs.pfnGetCvarPointer("mp_timelimit");
	m_pCvarMpTimeleft = gEngfuncs.pfnGetCvarPointer("mp_timeleft");
	m_pCvarSvAgVersion = gEngfuncs.pfnGetCvarPointer("sv_ag_version");
	m_pCvarAmxNextmap = gEngfuncs.pfnGetCvarPointer("amx_nextmap");

	m_flDemoSyncTime = 0;
	m_bDemoSyncTimeValid = false;
	m_flNextSyncTime = 0;
	m_flSynced = false;
	m_flEndTime = 0;
	m_flEffectiveTime = 0;
	m_bTimerMessageValid = false;
	m_bDelayTimeleftReading = true;
	memset(m_flCustomTimerStart, 0, sizeof(m_flCustomTimerStart));
	memset(m_flCustomTimerEnd, 0, sizeof(m_flCustomTimerEnd));
	memset(m_bCustomTimerNeedSound, 0, sizeof(m_bCustomTimerNeedSound));
	m_eAgVersion = SV_AG_UNKNOWN;

	m_bNeedWriteTimer = true;
	m_bNeedWriteCustomTimer = true;
	m_bNeedWriteNextmap = true;

	m_iReceivedSize = 0;
	if (g_timerSocket != NULL)
	{
		NetCloseSocket(g_timerSocket);
		g_timerSocket = NULL;
		g_eRulesRequestStatus = SOCKET_NONE;
	}
};

int CHudTimer::MsgFunc_RunTimer(const char *pszName, int iSize, void *pbuf)
{
	if (iSize != 5)
		return 0;
	BEGIN_READ(pbuf, iSize);
	const int milliseconds = READ_LONG();
	READ_BYTE();
	// The timer runs in the client (BXT style). The server only sends
	// milliseconds -1 when the Gene Worm dies.
	if (milliseconds == -1)
		m_runTimerRunning = false;
	return 1;
}

void CHudTimer::StartRunTimer()
{
	if (gEngfuncs.GetMaxClients() > 1)
		return;
	m_runTimerAutoStartUsed = true;
	m_runTimerRunning = true;
}

void CHudTimer::StopRunTimer()
{
	m_runTimerRunning = false;
}

void CHudTimer::NotifyLoadCommand()
{
	m_bRunTimerLoadPending = true;
	m_flRunTimerLoadTime = gEngfuncs.GetAbsoluteTime();
}

void CHudTimer::ResetRunTimer()
{
	m_runTimerTime = 0.0;
	m_runTimerRunning = false;
	// Reset is explicit: never unexpectedly restart on the next frame.
	m_runTimerAutoStartUsed = true;
}

void CHudTimer::Frame()
{
	// Update the run timer at the main menu too; HUD_Think does not run there.
	// Keep the elapsed time across death, save loading and map loading; only
	// clear it once the main menu is actually visible after leaving the game.
	const char *levelName = gEngfuncs.pfnGetLevelName();
	const bool bDisconnected = !levelName || !levelName[0];
	const double absTime = gEngfuncs.GetAbsoluteTime();
	if (m_bRunTimerLoadPending &&
		(!bDisconnected || absTime - m_flRunTimerLoadTime > 30.0))
		m_bRunTimerLoadPending = false;
	if (bDisconnected)
	{
		m_flLastRunTimerTime = gEngfuncs.GetClientTime();
		if (IsMainMenuVisible() && !m_bRunTimerLoadPending)
		{
			if (m_flRunTimerDisconnectedTime < 0.0)
				m_flRunTimerDisconnectedTime = absTime;
			if (absTime - m_flRunTimerDisconnectedTime >= 1.0)
			{
				m_runTimerRunning = false;
				m_runTimerTime = 0.0;
				m_runTimerAutoStartUsed = false;
				m_runTimerLastMap[0] = 0;
			}
		}
		else
		{
			m_flRunTimerDisconnectedTime = -1.0;
		}
	}
	else
	{
		m_flRunTimerDisconnectedTime = -1.0;
	}
}

int CHudTimer::MsgFunc_Timer(const char *pszName, int iSize, void *pbuf)
{
	if (iSize < 8)
		return 0;
	if (gEngfuncs.GetMaxClients() <= 1)
		return 0;

	BEGIN_READ(pbuf, iSize);
	int timelimit = READ_LONG();
	int effectiveTime = READ_LONG();

	if (timelimit <= 0)
	{
		m_flSynced = false;
		m_bTimerMessageValid = false;
		m_flEndTime = 0;
		m_flEffectiveTime = 0;
		return 1;
	}

	// The server Timer message can be used even when the UDP rules
	// query never answers. If an older UDP countdown disagrees with it
	// (for example after a map change), prefer the server message and
	// let the rules query resynchronize.
	if (m_flSynced)
	{
		const float now = gEngfuncs.GetClientTime();
		const float syncedLeft = m_flEndTime - now;
		const float messageLeft = (float)(timelimit - effectiveTime);
		const float diff = syncedLeft - messageLeft;
		if (diff > 2.0f || diff < -2.0f)
			m_flSynced = false;
	}

	if (!m_flSynced)
	{
		m_flEndTime = timelimit;
		m_flEffectiveTime = effectiveTime;
	}
	m_bTimerMessageValid = true;

	return 1;
}

void CHudTimer::DoResync(void)
{
	m_flSynced = false;
	m_bTimerMessageValid = false;
	m_flEndTime = 0;
	m_flEffectiveTime = 0;
	m_bDelayTimeleftReading = true;
	m_flNextSyncTime = 0;
	m_iReceivedSize = 0;
	m_iReceivedPackets = 0;
	m_iReceivedPacketsCount = 0;
	if (g_timerSocket != NULL)
	{
		NetCloseSocket(g_timerSocket);
		g_timerSocket = NULL;
	}
	g_eRulesRequestStatus = SOCKET_NONE;
}

void CHudTimer::ResetMultiplayerSession()
{
	m_flSynced = false;
	m_flEndTime = 0;
	m_flEffectiveTime = 0;
	m_bTimerMessageValid = false;
	m_bDelayTimeleftReading = true;
	m_szNextmap[0] = 0;
	m_eAgVersion = SV_AG_UNKNOWN;
	m_flNextSyncTime = 0;
	m_iReceivedSize = 0;
	m_iReceivedPackets = 0;
	m_iReceivedPacketsCount = 0;
	m_bNeedWriteTimer = true;
	m_bNeedWriteNextmap = true;

	if (g_timerSocket != NULL)
	{
		NetCloseSocket(g_timerSocket);
		g_timerSocket = NULL;
	}
	g_eRulesRequestStatus = SOCKET_NONE;
}

void CHudTimer::SyncTimer(float fTime)
{
	if (gEngfuncs.pDemoAPI->IsPlayingback())
		return;

	if ((int)m_pCvarHudTimerSync->value == 0)
	{
		m_flSynced = false;
		return;
	}

	// Make sure networking system has started.
	NET_API->InitNetworking();
	// Get net status
	net_status_t status;
	NET_API->Status(&status);
	if (status.connected)
	{
		if (status.remote_address.type == NA_IP)
		{
			SyncTimerRemote(*(unsigned int *)status.remote_address.ip, status.remote_address.port, fTime, status.latency);
			if (g_eRulesRequestStatus == SOCKET_AWAITING_CODE || g_eRulesRequestStatus == SOCKET_AWAITING_ANSWER)
				return;
		}
		else if (status.remote_address.type == NA_LOOPBACK)
		{
			SyncTimerLocal(fTime);
			m_flNextSyncTime = fTime + 5;
		}
		else
		{
			m_flNextSyncTime = fTime + 1;
		}

		if (m_bDelayTimeleftReading)
		{
			m_bDelayTimeleftReading = false;
			// We are not synced via timeleft because it has a delay when server set it after mp_timelimit changed
			// So do an update soon
			m_flNextSyncTime = fTime + 1.5;
		}
	}
	else
	{
		// Close socket if we are not connected anymore
		if (g_timerSocket != NULL)
		{
			NetCloseSocket(g_timerSocket);
			g_timerSocket = NULL;
			g_eRulesRequestStatus = SOCKET_NONE;
		}

		m_flNextSyncTime = fTime + 1;
	}
};

void CHudTimer::SyncTimerLocal(float fTime)
{
	float prevEndtime = m_flEndTime;
	int prevAgVersion = m_eAgVersion;

	// Get timer settings directly from cvars
	if (m_pCvarMpTimelimit && m_pCvarMpTimeleft)
	{
		// mp_timelimit is the original round length, not the current remaining
		// time. Only use it to seed the clock; resetting to it on every rules
		// poll makes the countdown jump back to its start periodically.
		if (!m_flSynced || m_flEndTime <= 0)
			m_flEndTime = m_pCvarMpTimelimit->value * 60;
		if (!m_bDelayTimeleftReading)
		{
			float timeleft = m_pCvarMpTimeleft->value;
			if (timeleft > 0)
			{
				float endtime = timeleft + fTime;
				if (fabs(m_flEndTime - endtime) > 1.5)
					m_flEndTime = endtime;

				m_flSynced = true;
			}
		}
		if (m_flEndTime != prevEndtime)
			m_bNeedWriteTimer = true;
	}

	// Get AG version
	if (m_eAgVersion == SV_AG_UNKNOWN)
	{
		if (m_pCvarSvAgVersion && m_pCvarSvAgVersion->string[0])
		{
			if (!strcmp(m_pCvarSvAgVersion->string, "6.6") || !strcmp(m_pCvarSvAgVersion->string, "6.3"))
			{
				m_eAgVersion = SV_AG_FULL;
			}
			else // We will assume its miniAG server, which will be true in almost all cases
			{
				m_eAgVersion = SV_AG_MINI;
			}
		}
		else
		{
			m_eAgVersion = SV_AG_NONE;
		}

		if (m_eAgVersion != prevAgVersion)
			m_bNeedWriteTimer = true;
	}

	// Get nextmap
	if (m_pCvarAmxNextmap && m_pCvarAmxNextmap->string[0])
	{
		if (strcmp(m_szNextmap, m_pCvarAmxNextmap->string))
		{
			m_bNeedWriteNextmap = true;
			strncpy(m_szNextmap, m_pCvarAmxNextmap->string, sizeof(m_szNextmap) - 1);
			m_szNextmap[sizeof(m_szNextmap) - 1] = 0;
		}
	}
}

void CHudTimer::SyncTimerRemote(unsigned int ip, unsigned short port, float fTime, double latency)
{
	float prevEndtime = m_flEndTime;
	int prevAgVersion = m_eAgVersion;
	char buffer[2048];
	int len = 0;

	// Check for query timeout and just do a resend
	if (fTime - m_flNextSyncTime > 3 && (g_eRulesRequestStatus == SOCKET_AWAITING_CODE || g_eRulesRequestStatus == SOCKET_AWAITING_ANSWER))
		g_eRulesRequestStatus = SOCKET_IDLE;

	// Retrieve settings from the server
	switch (g_eRulesRequestStatus)
	{
	case SOCKET_NONE:
	case SOCKET_IDLE:
		m_iResponceID = 0;
		m_iReceivedSize = 0;
		m_iReceivedPackets = 0;
		m_iReceivedPacketsCount = 0;
		NetClearSocket(g_timerSocket);
		NetSendUdp(ip, port, "\xFF\xFF\xFF\xFFV\xFF\xFF\xFF\xFF", 9, &g_timerSocket);
		g_eRulesRequestStatus = SOCKET_AWAITING_CODE;
		m_flNextSyncTime = fTime; // set time for timeout checking
		return;
	case SOCKET_AWAITING_CODE:
		len = NetReceiveUdp(ip, port, buffer, sizeof(buffer), g_timerSocket);
		if (len < 5)
			return;
		if (*(int *)buffer == -1 /*0xFFFFFFFF*/ && buffer[4] == 'A' && len == 9)
		{
			// Answer is challenge response, send request again with the code
			buffer[4] = 'V';
			NetSendUdp(ip, port, buffer, 9, &g_timerSocket);
			g_eRulesRequestStatus = SOCKET_AWAITING_ANSWER;
			m_flNextSyncTime = fTime; // set time for timeout checking
			return;
		}
		// Answer should be rules response
		g_eRulesRequestStatus = SOCKET_AWAITING_ANSWER;
		break;
	case SOCKET_AWAITING_ANSWER:
		len = NetReceiveUdp(ip, port, buffer, sizeof(buffer), g_timerSocket);
		if (len < 5)
			return;
		break;
	}

	// Check for split packet
	if (*(int *)buffer == -2 /*0xFEFFFFFF*/)
	{
		if (len < 9)
			return;
		int currentPacket = *((unsigned char *)buffer + 8) >> 4;
		int totalPackets = *((unsigned char *)buffer + 8) & 0x0F;
		if (currentPacket >= totalPackets)
			return; // broken split packet
		if (m_iReceivedPackets == 0)
			m_iResponceID = *(int *)(buffer + 4);
		else if (*(int *)(buffer + 4) != m_iResponceID)
			return; // packet is from different responce
		if (m_iReceivedPackets & (1 << currentPacket))
			return; // already has this packet
		if (currentPacket < totalPackets - 1 && len != 1400)
			return; // strange split packet
		// Copy into merge buffer
		int pos = (1400 - 9) * currentPacket;
		if (pos + (len - 9) > (int)sizeof(m_szPacketBuffer))
			return;
		memcpy(m_szPacketBuffer + pos, buffer + 9, len - 9);
		m_iReceivedSize += len - 9;
		m_iReceivedPackets |= (1 << currentPacket);
		m_iReceivedPacketsCount++;
		// Check for completion
		if (m_iReceivedPacketsCount < totalPackets)
			return;
	}
	else if (*(int *)buffer == -1 /*0xFFFFFFFF*/)
	{
		if (len > (int)sizeof(m_szPacketBuffer))
			return;
		m_iReceivedSize = 0;
		memcpy(m_szPacketBuffer, buffer, len);
		m_iReceivedSize += len;
	}
	else
	{
		return;
	}

	// Check that this is actually rules responce
	if (*(int *)m_szPacketBuffer != -1 /*0xFFFFFFFF*/ || m_szPacketBuffer[4] != 'E')
	{
		return;
	}

	g_eRulesRequestStatus = SOCKET_IDLE;
	m_flNextSyncTime = fTime + 10; // Don't sync offten, we get update notifications via svc_print

	// Parse rules
	// Get map end time
	char *value = NetGetRuleValueFromBuffer(m_szPacketBuffer, m_iReceivedSize, "mp_timelimit");
	if (value && value[0])
	{
		// mp_timelimit is only a fallback for the first valid rules response.
		// Reapplying it on every 10-second poll restarts the countdown whenever
		// the server does not expose mp_timeleft in its rules response.
		if (!m_flSynced || m_flEndTime <= 0)
			m_flEndTime = atof(value) * 60;
	}
	else if (!m_flSynced)
	{
		m_flEndTime = 0;
	}
	value = NetGetRuleValueFromBuffer(m_szPacketBuffer, m_iReceivedSize, "mp_timeleft");
	if (value && value[0] && !gHUD.m_iIntermission && !m_bDelayTimeleftReading)
	{
		float timeleft = atof(value);
		if (timeleft > 0)
		{
			m_flSynced = true;
			float endtime = timeleft + (int)(fTime - latency + 0.5);
			if (fabs(m_flEndTime - endtime) > 1.5)
				m_flEndTime = endtime;
		}
	}
	if (m_flEndTime != prevEndtime)
		m_bNeedWriteTimer = true;

	// Get AG version
	if (m_eAgVersion == SV_AG_UNKNOWN)
	{
		value = NetGetRuleValueFromBuffer(m_szPacketBuffer, m_iReceivedSize, "sv_ag_version");
		if (value && value[0])
		{
			if (!strcmp(value, "6.6") || !strcmp(value, "6.3"))
			{
				m_eAgVersion = SV_AG_FULL;
			}
			else // We will assume its miniAG server, which will be true in almost all cases
			{
				m_eAgVersion = SV_AG_MINI;
			}
		}
		else
		{
			m_eAgVersion = SV_AG_NONE;
		}

		if (m_eAgVersion != prevAgVersion)
			m_bNeedWriteTimer = true;
	}

	// Get nextmap
	value = NetGetRuleValueFromBuffer(m_szPacketBuffer, m_iReceivedSize, "amx_nextmap");
	if (value && value[0])
	{
		if (strcmp(m_szNextmap, value))
		{
			m_bNeedWriteNextmap = true;
			strncpy(m_szNextmap, value, sizeof(m_szNextmap) - 1);
			m_szNextmap[sizeof(m_szNextmap) - 1] = 0;
		}
	}
}

void CHudTimer::Think(void)
{
	float flTime = gEngfuncs.GetClientTime();
	const bool bMultiplayer = gEngfuncs.GetMaxClients() > 1;
	if (m_bWasMultiplayer && !bMultiplayer)
		ResetMultiplayerSession();
	if (bMultiplayer != m_bWasMultiplayer)
	{
		m_bWasMultiplayer = bMultiplayer;
		if (bMultiplayer)
		{
			m_runTimerRunning = false;
			m_runTimerTime = 0.0;
			m_runTimerAutoStartUsed = false;
			m_runTimerLastMap[0] = 0;
		}
	}
	const char *levelName = gEngfuncs.pfnGetLevelName();
	if (!m_bWasMultiplayer)
	{
		m_flRunTimerDisconnectedTime = -1.0;
		char mapName[64];
		const char *base = levelName;
		for (const char *p = levelName; *p; ++p)
		{
			if (*p == '/' || *p == '\\')
				base = p + 1;
		}
		strncpy(mapName, base, sizeof(mapName) - 1);
		mapName[sizeof(mapName) - 1] = 0;
		char *dot = strrchr(mapName, '.');
		if (dot)
			*dot = 0;
		if (strcmp(mapName, m_runTimerLastMap) != 0)
		{
			strncpy(m_runTimerLastMap, mapName, sizeof(m_runTimerLastMap) - 1);
			m_runTimerLastMap[sizeof(m_runTimerLastMap) - 1] = 0;
		}
		if (!m_runTimerAutoStartUsed && !m_runTimerRunning &&
			((cl_run_start_campaign.GetBool() && !strcmp(mapName, "of0a0")) ||
			 (cl_run_start_of1a1.GetBool() && !strcmp(mapName, "of1a1"))))
		{
			m_runTimerTime = 0.0;
			m_runTimerAutoStartUsed = true;
			m_runTimerRunning = true;
		}
		const double runDelta = flTime - m_flLastRunTimerTime;
		const bool bPausedByEscape = cl_run_pause_on_escape.GetBool() && (g_bGamePaused || g_bServerPaused);
		if (m_runTimerRunning && !bPausedByEscape && runDelta > 0.0 && runDelta < 1.0)
			m_runTimerTime += runDelta;
		m_flLastRunTimerTime = flTime;
	}
	// Check for time reset (can it happen?)
	if (m_flNextSyncTime - flTime > 60)
		m_flNextSyncTime = flTime;
	// Do sync. We do it always, so message hud can hide miniAG timer, and timer could work just as it is enabled
	if (bMultiplayer && m_flNextSyncTime <= flTime)
		SyncTimer(flTime);

	// If we are recording write changes to the demo
	if (gEngfuncs.pDemoAPI->IsRecording())
	{
		int i = 0;
		unsigned char buffer[100];
		// Current game time
		if ((int)m_flDemoSyncTime != (int)flTime)
		{
			i = 0;
			*(float *)&buffer[i] = flTime;
			i += sizeof(float);
			Demo_WriteBuffer(TYPE_TIME, i, buffer);
			m_flDemoSyncTime = flTime;
		}
		// End time and AG version
		if (m_bNeedWriteTimer)
		{
			i = 0;
			*(float *)&buffer[i] = m_flEndTime;
			i += sizeof(float);
			*(int *)&buffer[i] = m_eAgVersion;
			i += sizeof(int);
			Demo_WriteBuffer(TYPE_TIMER, i, buffer);
			m_bNeedWriteTimer = false;
		}
		if (m_bNeedWriteCustomTimer)
		{
			i = 0;
			*(int *)&buffer[i] = MAX_CUSTOM_TIMERS;
			i += sizeof(int);
			for (int number = 0; number < MAX_CUSTOM_TIMERS; number++)
			{
				*(float *)&buffer[i] = m_flCustomTimerStart[number];
				i += sizeof(float);
				*(float *)&buffer[i] = m_flCustomTimerEnd[number];
				i += sizeof(float);
				*(bool *)&buffer[i] = m_bCustomTimerNeedSound[number];
				i += sizeof(bool);
			}
			Demo_WriteBuffer(TYPE_CUSTOM_TIMER, i, buffer);
			m_bNeedWriteCustomTimer = false;
		}
		if (m_bNeedWriteNextmap)
		{
			Demo_WriteBuffer(TYPE_NEXTMAP, sizeof(m_szNextmap) - 1, (unsigned char *)m_szNextmap);
			m_bNeedWriteNextmap = false;
		}
	}
}

void CHudTimer::ReadDemoTimerBuffer(int type, const unsigned char *buffer)
{
	int i = 0, count = 0;
	float time = 0;
	switch (type)
	{
	case TYPE_TIME:
		// HACK for a first update, GetClientTime returns "random" value, so we use some magic number
		time = !m_bDemoSyncTimeValid ? 2 : gEngfuncs.GetClientTime();
		m_flDemoSyncTime = *(float *)&buffer[i] - time;
		i += sizeof(float);
		m_bDemoSyncTimeValid = true;
		break;
	case TYPE_TIMER:
		m_flEndTime = *(float *)&buffer[i];
		i += sizeof(float);
		m_eAgVersion = *(int *)&buffer[i];
		i += sizeof(int);
		break;
	case TYPE_CUSTOM_TIMER:
		count = *(int *)&buffer[i];
		i += sizeof(int);
		if (count > MAX_CUSTOM_TIMERS)
			count = MAX_CUSTOM_TIMERS;
		for (int number = 0; number < count; number++)
		{
			m_flCustomTimerStart[number] = *(float *)&buffer[i];
			i += sizeof(float);
			m_flCustomTimerEnd[number] = *(float *)&buffer[i];
			i += sizeof(float);
			m_bCustomTimerNeedSound[number] = *(bool *)&buffer[i];
			i += sizeof(bool);
		}
		break;
	case TYPE_NEXTMAP:
		strncpy(m_szNextmap, (char *)buffer, sizeof(m_szNextmap) - 1);
		m_szNextmap[sizeof(m_szNextmap) - 1] = 0;
		break;
	}
}

void CHudTimer::CustomTimerCommand(void)
{
	if (gEngfuncs.pDemoAPI->IsPlayingback())
		return;

	if (gEngfuncs.Cmd_Argc() <= 1)
	{
		gEngfuncs.Con_Printf("usage:  customtimer <interval in seconds> [timer number 1|2]\n");
		return;
	}

	// Get interval value
	int interval;
	char *intervalString = gEngfuncs.Cmd_Argv(1);
	if (!intervalString || !intervalString[0])
		return;
	interval = atoi(intervalString);
	if (interval < 0)
		return;
	if (interval > 86400)
		interval = 86400;

	// Get timer number
	int number = 0;
	char *numberString = gEngfuncs.Cmd_Argv(2);
	if (numberString && numberString[0])
	{
		number = atoi(numberString) - 1;
		if (number < 0 || number >= MAX_CUSTOM_TIMERS)
			return;
	}

	// Set custom timer
	m_flCustomTimerStart[number] = gEngfuncs.GetClientTime();
	m_flCustomTimerEnd[number] = gEngfuncs.GetClientTime() + interval;
	m_bCustomTimerNeedSound[number] = true;

	m_bNeedWriteCustomTimer = true;
}

int CHudTimer::GetAgVersion()
{
	return m_eAgVersion;
}

float CHudTimer::GetHudNextmap()
{
	return m_pCvarHudNextmap->value;
}

const char *CHudTimer::GetNextmap()
{
	return m_szNextmap;
}

void CHudTimer::SetNextmap(const char *nextmap)
{
	strncpy(m_szNextmap, nextmap, ARRAYSIZE(m_szNextmap) - 1);
	m_szNextmap[ARRAYSIZE(m_szNextmap) - 1] = 0;
}

void CHudTimer::Draw(float fTime)
{
	char text[128];

	if (gHUD.m_iHideHUDDisplay & HIDEHUD_ALL)
		return;

	// The client owns the speedrun timer (BXT style). It shows only in
	// a single-player session.
	const char *runLevel = gEngfuncs.pfnGetLevelName();
	if (hud_run_timer.GetBool() && gEngfuncs.GetMaxClients() <= 1 &&
		runLevel && runLevel[0])
	{
		const double maxSeconds = 2147483.0;
		const double runSeconds = m_runTimerTime < maxSeconds ? m_runTimerTime : maxSeconds;
		const int runTotalMS = (int)(runSeconds * 1000.0);
		const int ms = runTotalMS % 1000;
		const int total = runTotalMS / 1000;
		const int seconds = total % 60;
		const int minutes = (total / 60) % 60;
		const int hours = total / 3600;
		if (hours)
			snprintf(text, sizeof(text), "%d:%02d:%02d.%03d", hours, minutes, seconds, ms);
		else if (minutes)
			snprintf(text, sizeof(text), "%d:%02d.%03d", minutes, seconds, ms);
		else
			snprintf(text, sizeof(text), "%d.%03d", seconds, ms);
		Color runColor;
		if (!ParseColor(hud_run_timer_color.GetString(), runColor))
			runColor = Color(255, 160, 0, 255);
		// Match BXT's default anchor (left edge, halfway down the screen)
		// and its HUD-number sprite dimensions, rather than the small text font.
		const int firstDigit = gHUD.m_HUD_number_0;
		const wrect_t &digitRect = gHUD.GetSpriteRect(firstDigit);
		const int digitWidth = digitRect.right - digitRect.left;
		const int digitHeight = digitRect.bottom - digitRect.top;
		int x = 0;
		const int y = ScreenHeight / 2;
		const int dotSize = ScreenWidth < 640 ? 3 : 6;
		for (const char *c = text; *c; ++c, x += digitWidth)
		{
			if (*c >= '0' && *c <= '9')
			{
				const int sprite = firstDigit + (*c - '0');
				SPR_Set(gHUD.GetSprite(sprite), runColor.r(), runColor.g(), runColor.b());
				SPR_DrawAdditive(0, x, y, &gHUD.GetSpriteRect(sprite));
			}
			else if (*c == '.' || *c == ':')
			{
				const int dotX = x + (digitWidth - 6) / 2 + 1;
				const int bottom = y + digitHeight - 5;
				if (*c == ':')
					gEngfuncs.pfnFillRGBA(dotX, y + 2, dotSize, dotSize, runColor.r(), runColor.g(), runColor.b(), 255);
				gEngfuncs.pfnFillRGBA(dotX, bottom - (*c == ':' ? 2 : 0), dotSize, dotSize, runColor.r(), runColor.g(), runColor.b(), 255);
			}
		}
	}

	// We will take time from demo stream if playingback
	float currentTime;
	if (gEngfuncs.pDemoAPI->IsPlayingback())
	{
		if (m_bDemoSyncTimeValid)
			currentTime = m_flDemoSyncTime + fTime;
		else
			currentTime = 0;
	}
	else
	{
		currentTime = fTime;
	}

	// Get the paint color
	int r, g, b;
	float a = 255 * gHUD.GetHudTransparency();
	gHUD.GetHudColor(HudPart::Common, 0, r, g, b);
	ScaleColors(r, g, b, a);

	// Draw timer
	float timeleft = m_flSynced ? (int)(m_flEndTime - currentTime) + 1 : (int)(m_flEndTime - m_flEffectiveTime);
	int hud_timer = (int)m_pCvarHudTimer->value;
	int ypos = ScreenHeight * TIMER_Y;
	switch (hud_timer)
	{
	case 1: // multiplayer time left
		// Show the countdown only with real sync data (UDP rules or the
		// server Timer message); the initial timelimit alone is only a
		// guess. Single-player has no match countdown, so keep it hidden
		// there.
		if (gEngfuncs.GetMaxClients() > 1 && currentTime > 0 && timeleft > 0 &&
			(m_flSynced || m_bTimerMessageValid))
			DrawTimerInternal((int)timeleft, ypos, r, g, b, true);
		break;
	case 2: // time passed
		if (currentTime > 0)
			DrawTimerInternal((int)currentTime, ypos, r, g, b, false);
		break;
	case 3: // local PC time
		time_t rawtime;
		struct tm *timeinfo;
		time(&rawtime);
		timeinfo = localtime(&rawtime);
		sprintf(text, "Clock %d:%02d:%02d", (int)timeinfo->tm_hour, (int)timeinfo->tm_min, (int)timeinfo->tm_sec);
		// Output to screen
		int width = TextMessageDrawString(ScreenWidth + 1, ypos, text, 0, 0, 0);
		TextMessageDrawString((ScreenWidth - width) / 2, ypos, text, r, g, b);
		break;
	}

	// Draw next map
	int hud_nextmap = (int)m_pCvarHudNextmap->value;
	if (gEngfuncs.GetMaxClients() > 1 && m_szNextmap[0] && timeleft < 60 && timeleft >= 0 && m_flEndTime > 0 && (hud_nextmap == 2 || (hud_nextmap == 1 && timeleft >= 37)))
	{
		snprintf(text, sizeof(text), "Nextmap is %s", m_szNextmap);
		ypos = ScreenHeight * (TIMER_Y + TIMER_Y_NEXT_OFFSET);
		int width = TextMessageDrawString(ScreenWidth + 1, ypos, text, 0, 0, 0);
		float a = (timeleft >= 40 || hud_nextmap > 1 ? 255.0 : 255.0 / 3 * ((m_flEndTime - currentTime) + 1 - 37)) * gHUD.GetHudTransparency();
		gHUD.GetHudColor(HudPart::Common, 0, r, g, b);
		ScaleColors(r, g, b, a);
		TextMessageDrawString((ScreenWidth - width) / 2, ypos, text, r, g, b);
	}

	// Draw custom timers
	for (int i = 0; i < MAX_CUSTOM_TIMERS; i++)
	{
		if (m_flCustomTimerStart[i] - currentTime > 0.5 || currentTime == 0)
		{
			// Time resets on changelevel or in playback
			m_flCustomTimerStart[i] = 0;
			m_flCustomTimerEnd[i] = 0;
			m_bCustomTimerNeedSound[i] = false;
		}
		else if (m_flCustomTimerEnd[i] > currentTime)
		{
			timeleft = (int)(m_flCustomTimerEnd[i] - currentTime) + 1;
			sprintf(text, "Timer %d", (int)timeleft);
			// Output to screen
			ypos = ScreenHeight * (TIMER_Y + TIMER_Y_NEXT_OFFSET * (i + 2));
			int width = TextMessageDrawString(ScreenWidth + 1, ypos, text, 0, 0, 0);
			float a = 255 * gHUD.GetHudTransparency();
			r = CUSTOM_TIMER_R, g = CUSTOM_TIMER_G, b = CUSTOM_TIMER_B;
			ScaleColors(r, g, b, a);
			TextMessageDrawString((ScreenWidth - width) / 2, ypos, text, r, g, b);
		}
		else if (m_bCustomTimerNeedSound[i])
		{
			if (currentTime - m_flCustomTimerEnd[i] < 1.5)
				PlaySound("fvox/bell.wav", 1);
			m_flCustomTimerStart[i] = 0;
			m_flCustomTimerEnd[i] = 0;
			m_bCustomTimerNeedSound[i] = false;
		}
	}
}

void CHudTimer::DrawTimerInternal(int time, float ypos, int r, int g, int b, bool redOnLow)
{
	div_t q;
	char text[64];

	// Calculate time parts and format into a text
	if (time >= 86400)
	{
		q = div(time, 86400);
		int d = q.quot;
		q = div(q.rem, 3600);
		int h = q.quot;
		q = div(q.rem, 60);
		int m = q.quot;
		int s = q.rem;
		sprintf(text, "%dd %dh %02dm %02ds", d, h, m, s);
	}
	else if (time >= 3600)
	{
		q = div(time, 3600);
		int h = q.quot;
		q = div(q.rem, 60);
		int m = q.quot;
		int s = q.rem;
		sprintf(text, "%dh %02dm %02ds", h, m, s);
	}
	else if (time >= 60)
	{
		q = div(time, 60);
		int m = q.quot;
		int s = q.rem;
		sprintf(text, "%d:%02d", m, s);
	}
	else
	{
		sprintf(text, "%d", (int)time);
		if (redOnLow)
		{
			float a = 255 * gHUD.GetHudTransparency();
			r = TIMER_RED_R, g = TIMER_RED_G, b = TIMER_RED_B;
			ScaleColors(r, g, b, a);
		}
	}

	// Output to screen
	int width = TextMessageDrawString(ScreenWidth + 1, ypos, text, 0, 0, 0);
	TextMessageDrawString((ScreenWidth - width) / 2, ypos, text, r, g, b);
}
