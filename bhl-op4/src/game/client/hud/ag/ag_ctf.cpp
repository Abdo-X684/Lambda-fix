// Martin Webrant (BulliT)

#include "hud.h"
#include "cl_util.h"
#include "parsemsg.h"
#include "ag_ctf.h"
#include "ag_global.h"
#include "vgui/client_viewport.h"
#include "ctf/CTFDefs.h"
#include <algorithm>
#include <cstdio>
#include <cstring>

int g_iPlayerFlag1 = 0;
int g_iPlayerFlag2 = 0;

static char *s_szSounds[] = {
	"ctf/youhaveflag.wav",
	"ctf/teamhaveflag.wav",
	"ctf/enemyhaveflag.wav",
	"ctf/blueflagreturned.wav",
	"ctf/redflagreturned.wav",
	"ctf/bluescores.wav",
	"ctf/redscores.wav",
	"ctf/blueflagstolen.wav",
	"ctf/redflagstolen.wav",
	// Not used but can be good to have...
	"ctf/blueleads",
	"ctf/redleads",
	"ctf/teamstied",
	"ctf/suddendeath",
	"ctf/stolen",
	"ctf/capture"
};

DEFINE_HUD_ELEM(AgHudCTF);

void AgHudCTF::Init()
{
	HookMessage<&AgHudCTF::MsgFunc_CTF>("CTF");
	HookMessage<&AgHudCTF::MsgFunc_CTFSound>("CTFSound");
	HookMessage<&AgHudCTF::MsgFunc_CTFFlag>("CTFFlag");
	HookMessage<&AgHudCTF::MsgFunc_FlagIcon>("FlagIcon");
	HookMessage<&AgHudCTF::MsgFunc_FlagTimer>("FlagTimer");
	HookMessage<&AgHudCTF::MsgFunc_PlyrBrowse>("PlayerBrowse");
	HookMessage<&AgHudCTF::MsgFunc_PlyrBrowse>("PlyrBrowse"); // legacy OP4 name
	HookMessage<&AgHudCTF::MsgFunc_CTFScore>("CTFScore");
	HookMessage<&AgHudCTF::MsgFunc_PlayerIcon>("PlayerIcon");

	m_iFlags = 0;
	m_iFlagStatus1 = Off;
	m_iFlagStatus2 = Off;
	InitHudData();

	g_iPlayerFlag1 = 0;
	g_iPlayerFlag2 = 0;

	m_pCvarClCtfVolume = gEngfuncs.pfnRegisterVariable("cl_ctf_volume", "1", FCVAR_BHL_ARCHIVE);
}

void AgHudCTF::VidInit()
{
	int iSprite;

	iSprite = gHUD.GetSpriteIndex("icon_ctf_home");
	m_IconFlagStatus[Home].spr = gHUD.GetSprite(iSprite);
	m_IconFlagStatus[Home].rc = gHUD.GetSpriteRect(iSprite);

	iSprite = gHUD.GetSpriteIndex("icon_ctf_stolen");
	m_IconFlagStatus[Stolen].spr = gHUD.GetSprite(iSprite);
	m_IconFlagStatus[Stolen].rc = gHUD.GetSpriteRect(iSprite);

	iSprite = gHUD.GetSpriteIndex("icon_ctf_lost");
	m_IconFlagStatus[Lost].spr = gHUD.GetSprite(iSprite);
	m_IconFlagStatus[Lost].rc = gHUD.GetSpriteRect(iSprite);

	iSprite = gHUD.GetSpriteIndex("icon_ctf_carry");
	m_IconFlagStatus[Carry].spr = gHUD.GetSprite(iSprite);
	m_IconFlagStatus[Carry].rc = gHUD.GetSpriteRect(iSprite);

	m_iFlagStatus1 = 0;
	m_iFlagStatus2 = 0;

	g_iPlayerFlag1 = 0;
	g_iPlayerFlag2 = 0;
}

void AgHudCTF::InitHudData()
{
	for (int player = 1; player <= MAX_PLAYERS; ++player)
	{
		GetPlayerInfo(player)->SetCTFScore(0);
		ClearPlayerItems(player);
	}

	for (auto& flag : m_ServerFlags)
		flag = server_flag_icon_t{};

	m_bTimerActive = false;
	m_bTimerReset = false;
	m_flTimerStart = 0;
	m_iTimerSeconds = 0;
	m_szPlayerBrowse[0] = '\0';
	m_bBrowseFriendly = false;
	m_iBrowseTeam = 0;
	m_iBrowseHealth = 0;
	m_iBrowseArmor = 0;
	m_iBrowseItems = 0;
	m_flBrowseFade = 0;
	m_iFlagStatus1 = Off;
	m_iFlagStatus2 = Off;
}

void AgHudCTF::Reset(void)
{
	if (AgGametype() != GT_CTF || gHUD.m_iIntermission)
		m_iFlags &= ~HUD_ACTIVE;
}

void AgHudCTF::Draw(float fTime)
{
	if (gHUD.m_iIntermission)
	{
		m_iFlags &= ~HUD_ACTIVE;
		return;
	}

	bool hasContent = false;
	const int statuses[] = {m_iFlagStatus1, m_iFlagStatus2};
	for (int i = 0; i < 2; ++i)
	{
		const int status = statuses[i];
		if (status < Home || status > Carry || !m_IconFlagStatus[status].spr)
			continue;

		Color teamColor = g_pViewport->GetTeamColor(i + 1);
		const int y = ScreenHeight / 2 + (i == 0 ? -24 : 0);
		SPR_Set(m_IconFlagStatus[status].spr, teamColor[0], teamColor[1], teamColor[2]);
		SPR_DrawAdditive(0, 30, y, &m_IconFlagStatus[status].rc);
		hasContent = true;
	}

	int flagY = ScreenHeight - 64;
	for (int i = 0; i < 2; ++i)
	{
		const auto& flag = m_ServerFlags[i];
		if (!flag.active || !flag.spr)
			continue;

		const int height = flag.rc.bottom - flag.rc.top;
		flagY -= height + 5;
		SPR_Set(flag.spr, flag.r, flag.g, flag.b);
		SPR_DrawAdditive(0, 5, flagY, &flag.rc);
		gHUD.DrawHudNumber(flag.rc.right - flag.rc.left + 10, flagY + height / 2 - 5,
			DHN_DRAWZERO | DHN_2DIGITS, flag.score, flag.r, flag.g, flag.b);
		hasContent = true;
	}

	if (m_bTimerActive)
	{
		if (m_bTimerReset)
		{
			m_flTimerStart = gHUD.m_flTime;
			m_bTimerReset = false;
		}
		const int secondsLeft = std::max(0, m_iTimerSeconds - static_cast<int>(gHUD.m_flTime - m_flTimerStart));
		char timerText[48];
		std::snprintf(timerText, sizeof(timerText), "CTF time %d:%02d", secondsLeft / 60, secondsLeft % 60);
		gHUD.DrawHudString(5, ScreenHeight - 60, 220, timerText, 255, 160, 0);
		hasContent = true;
	}

	if (m_szPlayerBrowse[0] && m_flBrowseFade > 0)
	{
		int r = m_bBrowseFriendly ? 255 : 255;
		int g = m_bBrowseFriendly ? 190 : 96;
		int b = m_bBrowseFriendly ? 64 : 96;
		const int alpha = static_cast<int>(255.0f * std::min(1.0f, m_flBrowseFade));
		ScaleColors(r, g, b, alpha);
		gHUD.DrawHudString(ScreenWidth / 2 - 100, static_cast<int>(ScreenHeight * 0.75),
			ScreenWidth - 5, m_szPlayerBrowse, r, g, b);
		m_flBrowseFade -= static_cast<float>(gHUD.m_flTimeDelta);
		if (m_flBrowseFade <= 0)
			m_szPlayerBrowse[0] = '\0';
		hasContent = true;
	}

	if (!hasContent)
		m_iFlags &= ~HUD_ACTIVE;
}

int AgHudCTF::MsgFunc_CTF(const char *pszName, int iSize, void *pbuf)
{
	BEGIN_READ(pbuf, iSize);
	auto readStatus = []() {
		const int status = READ_BYTE();
		return status == 255 ? Off : status;
	};
	m_iFlagStatus1 = readStatus();
	m_iFlagStatus2 = readStatus();

	if ((m_iFlagStatus1 >= Home && m_iFlagStatus1 <= Carry)
		|| (m_iFlagStatus2 >= Home && m_iFlagStatus2 <= Carry))
		m_iFlags |= HUD_ACTIVE;

	return 1;
}

int AgHudCTF::MsgFunc_CTFSound(const char *pszName, int iSize, void *pbuf)
{
	BEGIN_READ(pbuf, iSize);

	int iSound = READ_BYTE();
	if (iSound >= 0 && iSound < sizeof(s_szSounds) / sizeof(s_szSounds[0]))
		gEngfuncs.pfnPlaySoundByName(s_szSounds[iSound], m_pCvarClCtfVolume->value);

	return 1;
}

int AgHudCTF::MsgFunc_CTFFlag(const char *pszName, int iSize, void *pbuf)
{
	BEGIN_READ(pbuf, iSize);

	g_iPlayerFlag1 = READ_BYTE();
	g_iPlayerFlag2 = READ_BYTE();

	return 1;
}

int AgHudCTF::MsgFunc_FlagIcon(const char *pszName, int iSize, void *pbuf)
{
	BEGIN_READ(pbuf, iSize);
	const bool active = READ_BYTE() != 0;
	const char *spriteName = READ_STRING();
	const int teamIndex = READ_BYTE();
	if (teamIndex < 0 || teamIndex >= 2)
		return 1;

	auto &flag = m_ServerFlags[teamIndex];
	flag.active = active;
	if (!active)
	{
		flag.spr = 0;
		return 1;
	}

	const int spriteIndex = gHUD.GetSpriteIndex(spriteName);
	flag.spr = spriteIndex >= 0 ? gHUD.GetSprite(spriteIndex) : 0;
	flag.rc = spriteIndex >= 0 ? gHUD.GetSpriteRect(spriteIndex) : wrect_t{};
	flag.r = READ_BYTE();
	flag.g = READ_BYTE();
	flag.b = READ_BYTE();
	flag.score = READ_BYTE();
	GetTeamInfo(teamIndex + 1)->SetScoreOverride(flag.score, 0);
	m_iFlags |= HUD_ACTIVE;
	return 1;
}

int AgHudCTF::MsgFunc_FlagTimer(const char *pszName, int iSize, void *pbuf)
{
	BEGIN_READ(pbuf, iSize);
	m_bTimerActive = READ_BYTE() != 0;
	if (m_bTimerActive)
	{
		m_iTimerSeconds = iSize >= 3 ? READ_SHORT() : 0;
		m_bTimerReset = true;
		m_iFlags |= HUD_ACTIVE;
	}
	else
	{
		m_bTimerReset = false;
	}
	return 1;
}

int AgHudCTF::MsgFunc_PlyrBrowse(const char *pszName, int iSize, void *pbuf)
{
	BEGIN_READ(pbuf, iSize);
	m_bBrowseFriendly = READ_BYTE() != 0;
	m_iBrowseTeam = READ_BYTE();
	const char *playerName = READ_STRING();
	if (!playerName || !playerName[0])
	{
		m_szPlayerBrowse[0] = '\0';
		m_flBrowseFade = 0;
		return 1;
	}

	m_iBrowseItems = static_cast<unsigned int>(READ_BYTE());
	m_iBrowseHealth = READ_BYTE();
	m_iBrowseArmor = READ_BYTE();
	char powerups[64] = "";
	auto appendPowerup = [&powerups](const char *label) {
		const size_t used = std::strlen(powerups);
		if (used < sizeof(powerups) - 1)
			std::snprintf(powerups + used, sizeof(powerups) - used, "%s%s", used ? " " : " | ", label);
	};
	if (m_iBrowseItems & CTFItem::LongJump) appendPowerup("LJ");
	if (m_iBrowseItems & CTFItem::PortableHEV) appendPowerup("HEV");
	if (m_iBrowseItems & CTFItem::Backpack) appendPowerup("Pack");
	if (m_iBrowseItems & CTFItem::Acceleration) appendPowerup("Speed");
	if (m_iBrowseItems & CTFItem::Regeneration) appendPowerup("Regen");
	std::snprintf(m_szPlayerBrowse, sizeof(m_szPlayerBrowse), "%s: %.64s  HP %d  AP %d%s",
		m_bBrowseFriendly ? "Friendly" : "Enemy", playerName,
		m_iBrowseHealth, m_iBrowseArmor, powerups);
	m_flBrowseFade = 2.0f;
	m_iFlags |= HUD_ACTIVE;
	return 1;
}

int AgHudCTF::MsgFunc_CTFScore(const char *pszName, int iSize, void *pbuf)
{
	if (iSize < 2)
		return 1;
	BEGIN_READ(pbuf, iSize);
	const int playerIndex = READ_BYTE();
	const int score = READ_BYTE();
	if (playerIndex >= 1 && playerIndex <= MAX_PLAYERS)
	{
		// The score can arrive before the engine marks this slot connected.
		GetPlayerInfo(playerIndex)->SetCTFScore(score);
	}
	return 1;
}

// PlayerIcon protocol: player index, active state, slot (flag or powerup), item bit.
int AgHudCTF::MsgFunc_PlayerIcon(const char *pszName, int iSize, void *pbuf)
{
	if (iSize < 4)
		return 1;
	BEGIN_READ(pbuf, iSize);
	const int player = READ_BYTE();
	const bool active = READ_BYTE() != 0;
	const int slot = READ_BYTE();
	const unsigned int item = static_cast<unsigned int>(READ_BYTE());
	if (player < 1 || player > MAX_PLAYERS || (slot != 0 && slot != 1))
		return 1;
	const unsigned int flags = CTFItem::BlackMesaFlag | CTFItem::OpposingForceFlag;
	const unsigned int allowed = slot == 1 ? flags : CTFItem::ItemsMask;
	if (!item)
		m_PlayerItems[player] &= ~allowed;
	else if (active)
		m_PlayerItems[player] |= item & allowed;
	else
		m_PlayerItems[player] &= ~(item & allowed);
	return 1;
}

unsigned int AgHudCTF::GetPlayerItems(int player) const
{
	return player >= 1 && player <= MAX_PLAYERS ? m_PlayerItems[player] : 0;
}

void AgHudCTF::ClearPlayerItems(int player)
{
	if (player >= 1 && player <= MAX_PLAYERS)
		m_PlayerItems[player] = 0;
}
