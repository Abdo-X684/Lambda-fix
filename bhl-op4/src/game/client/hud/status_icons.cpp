/***
*
*	Copyright (c) 1996-2002, Valve LLC. All rights reserved.
*	
*	This product contains software technology licensed from Id 
*	Software, Inc. ("Id Technology").  Id Technology (c) 1996 Id Software, Inc. 
*	All Rights Reserved.
*
*   Use, distribution, and modification of this source code and/or resulting
*   object code is restricted to non-commercial enhancements to products from
*   Valve LLC.  All other use, distribution, or modification is prohibited
*   without written permission from Valve LLC.
*
****/
//
// status_icons.cpp
//
#include <string.h>
#include <stdio.h>

#include "hud.h"
#include "cl_util.h"
#include "const.h"
#include "entity_state.h"
#include "cl_entity.h"
#include "parsemsg.h"
#include "event_api.h"
#include "status_icons.h"

DEFINE_HUD_ELEM(CHudStatusIcons);

void CHudStatusIcons::Init(void)
{
	BaseHudClass::Init();

	HookMessage<&CHudStatusIcons::MsgFunc_StatusIcon>("StatusIcon");
	HookMessage<&CHudStatusIcons::MsgFunc_CustomIcon>("CustomIcon");

	Reset();
}

void CHudStatusIcons::VidInit(void)
{
}

void CHudStatusIcons::Reset(void)
{
	memset(m_IconList, 0, sizeof m_IconList);
	memset(m_CustomList, 0, sizeof m_CustomList);
	m_iFlags &= ~HUD_ACTIVE;
}

// Draw status icons along the left-hand side of the screen
void CHudStatusIcons::Draw(float flTime)
{
	if (gEngfuncs.IsSpectateOnly())
		return;
	// find starting position to draw from, along right-hand side of screen
	int x = 5;
	int y = ScreenHeight / 2;

	// loop through icon list, and draw any valid icons drawing up from the middle of screen
	for (int i = 0; i < MAX_ICONSPRITES; i++)
	{
		if (m_IconList[i].spr)
		{
			y -= (m_IconList[i].rc.bottom - m_IconList[i].rc.top) + 5;

			SPR_Set(m_IconList[i].spr, m_IconList[i].r, m_IconList[i].g, m_IconList[i].b);
			SPR_DrawAdditive(0, x, y, &m_IconList[i].rc);
		}
	}

	y = ScreenHeight / 2;
	for (int i = 0; i < MAX_CUSTOMSPRITES; ++i)
	{
		if (i == MAX_CUSTOMSPRITES / 2) y = ScreenHeight / 2;
		const auto &icon = m_CustomList[i];
		if (!icon.spr) continue;
		const int xPos = i < MAX_CUSTOMSPRITES / 2 ? 100 : ScreenWidth - 100;
		SPR_Set(icon.spr, icon.r, icon.g, icon.b);
		SPR_DrawAdditive(0, xPos, y, &icon.rc);
		y += icon.rc.bottom - icon.rc.top + 5;
	}
}

// Message handler for StatusIcon message
// accepts five values:
//		byte   : TRUE = ENABLE icon, FALSE = DISABLE icon
//		string : the sprite name to display
//		byte   : red
//		byte   : green
//		byte   : blue
int CHudStatusIcons::MsgFunc_StatusIcon(const char *pszName, int iSize, void *pbuf)
{
	BEGIN_READ(pbuf, iSize);

	int ShouldEnable = READ_BYTE();
	char *pszIconName = READ_STRING();
	if (ShouldEnable)
	{
		int r = READ_BYTE();
		int g = READ_BYTE();
		int b = READ_BYTE();
		EnableIcon(pszIconName, r, g, b);
		m_iFlags |= HUD_ACTIVE;
	}
	else
	{
		DisableIcon(pszIconName);
	}

	return 1;
}

// OP4 ctf_hudicon message: state, slot, then sprite/color/rectangle when active.
int CHudStatusIcons::MsgFunc_CustomIcon(const char *pszName, int iSize, void *pbuf)
{
	BEGIN_READ(pbuf, iSize);
	const bool active = READ_BYTE() != 0;
	const int index = READ_BYTE();
	if (!active)
	{
		if (index >= 0 && index < MAX_CUSTOMSPRITES)
			memset(&m_CustomList[index], 0, sizeof m_CustomList[index]);
		return 1;
	}
	const char *name = READ_STRING();
	const int r = READ_BYTE(), g = READ_BYTE(), b = READ_BYTE();
	wrect_t rect;
	rect.left = READ_BYTE(); rect.top = READ_BYTE();
	rect.right = READ_BYTE(); rect.bottom = READ_BYTE();
	if (index < 0 || index >= MAX_CUSTOMSPRITES) return 1;
	char path[256];
	if (snprintf(path, sizeof path, "sprites/%s.spr", name) >= (int)sizeof path) return 1;
	auto &icon = m_CustomList[index];
	icon.spr = SPR_Load(path);
	icon.rc = rect;
	icon.r = r; icon.g = g; icon.b = b;
	V_strcpy_safe(icon.szSpriteName, name);
	m_iFlags |= HUD_ACTIVE;
	return 1;
}

// add the icon to the icon list, and set it's drawing color
void CHudStatusIcons::EnableIcon(char *pszIconName, unsigned char red, unsigned char green, unsigned char blue)
{
	int i;
	// check to see if the sprite is in the current list
	for (i = 0; i < MAX_ICONSPRITES; i++)
	{
		if (!_stricmp(m_IconList[i].szSpriteName, pszIconName))
			break;
	}

	if (i == MAX_ICONSPRITES)
	{
		// icon not in list, so find an empty slot to add to
		for (i = 0; i < MAX_ICONSPRITES; i++)
		{
			if (!m_IconList[i].spr)
				break;
		}
	}

	// if we've run out of space in the list, overwrite the first icon
	if (i == MAX_ICONSPRITES)
	{
		i = 0;
	}

	// Load the sprite and add it to the list
	// the sprite must be listed in hud.txt
	int spr_index = gHUD.GetSpriteIndex(pszIconName);
	m_IconList[i].spr = gHUD.GetSprite(spr_index);
	m_IconList[i].rc = gHUD.GetSpriteRect(spr_index);
	m_IconList[i].r = red;
	m_IconList[i].g = green;
	m_IconList[i].b = blue;
	V_strcpy_safe(m_IconList[i].szSpriteName, pszIconName);

	// Hack: Play Timer sound when a grenade icon is played (in 0.8 seconds)
	if (strstr(m_IconList[i].szSpriteName, "grenade"))
	{
		cl_entity_t *pthisplayer = gEngfuncs.GetLocalPlayer();
		gEngfuncs.pEventAPI->EV_PlaySound(pthisplayer->index, pthisplayer->origin, CHAN_STATIC, "weapons/timer.wav", 1.0, ATTN_NORM, 0, PITCH_NORM);
	}
}

void CHudStatusIcons::DisableIcon(char *pszIconName)
{
	// find the sprite is in the current list
	for (int i = 0; i < MAX_ICONSPRITES; i++)
	{
		if (!_stricmp(m_IconList[i].szSpriteName, pszIconName))
		{
			// clear the item from the list
			memset(&m_IconList[i], 0, sizeof(icon_sprite_t));
			return;
		}
	}
}
