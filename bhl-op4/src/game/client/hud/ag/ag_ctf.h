// Martin Webrant (BulliT)

#ifndef HUD_AG_CTF_H
#define HUD_AG_CTF_H
#include "hud/base.h"

class AgHudCTF : public CHudElemBase<AgHudCTF>
{
public:
	AgHudCTF()
	    : m_iFlagStatus1(0)
	    , m_iFlagStatus2(0)
	    , m_pCvarClCtfVolume(NULL)
	{
	}

	void Init() override;
	void VidInit() override;
	void Draw(float flTime) override;
	void Reset() override;
	void InitHudData() override;

	int MsgFunc_CTF(const char *pszName, int iSize, void *pbuf);
	int MsgFunc_CTFSound(const char *pszName, int iSize, void *pbuf);
	int MsgFunc_CTFFlag(const char *pszName, int iSize, void *pbuf);
	int MsgFunc_FlagIcon(const char *pszName, int iSize, void *pbuf);
	int MsgFunc_FlagTimer(const char *pszName, int iSize, void *pbuf);
	int MsgFunc_PlyrBrowse(const char *pszName, int iSize, void *pbuf);
	int MsgFunc_CTFScore(const char *pszName, int iSize, void *pbuf);
	int MsgFunc_PlayerIcon(const char *pszName, int iSize, void *pbuf);
	unsigned int GetPlayerItems(int player) const;
	void ClearPlayerItems(int player);

private:
	enum enumFlagStatus
	{
		Off = -1,
		Home = 0,
		Stolen = 1,
		Lost = 2,
		Carry = 3
	};

	typedef struct
	{
		HSPRITE spr;
		wrect_t rc;
	} icon_flagstatus_t;

	icon_flagstatus_t m_IconFlagStatus[4];
	struct server_flag_icon_t
	{
		HSPRITE spr = 0;
		wrect_t rc{};
		int r = 255;
		int g = 255;
		int b = 255;
		int score = 0;
		bool active = false;
	} m_ServerFlags[2];
	unsigned int m_PlayerItems[MAX_PLAYERS + 1]{};
	int m_iFlagStatus1;
	int m_iFlagStatus2;
	bool m_bTimerActive = false;
	bool m_bTimerReset = false;
	float m_flTimerStart = 0;
	int m_iTimerSeconds = 0;
	char m_szPlayerBrowse[192]{};
	bool m_bBrowseFriendly = false;
	int m_iBrowseTeam = 0;
	int m_iBrowseHealth = 0;
	int m_iBrowseArmor = 0;
	unsigned int m_iBrowseItems = 0;
	float m_flBrowseFade = 0;

	cvar_t *m_pCvarClCtfVolume;
};

extern int g_iPlayerFlag1;
extern int g_iPlayerFlag2;

#endif
