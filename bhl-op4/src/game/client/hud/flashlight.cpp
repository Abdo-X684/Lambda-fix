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
// flashlight.cpp
//
// implementation of CHudFlashlight class
//

#include <string.h>
#include <stdio.h>

#include "hud.h"
#include "cl_util.h"
#include "parsemsg.h"
#include "flashlight.h"

#define BAT_NAME "sprites/%d_Flashlight.spr"

ConVar cl_op4_nightvision_overlay("cl_op4_nightvision_overlay", "1", FCVAR_BHL_ARCHIVE, "Show the OP4 night vision green overlay");

DEFINE_HUD_ELEM(CHudFlashlight);

void CHudFlashlight::Init(void)
{
	BaseHudClass::Init();

	m_fFade = 0;
	m_fOn = 0;

	HookMessage<&CHudFlashlight::MsgFunc_Flashlight>("Flashlight");
	HookMessage<&CHudFlashlight::MsgFunc_FlashBat>("FlashBat");

	m_iFlags |= HUD_ACTIVE;
};

void CHudFlashlight::Reset(void)
{
	m_fFade = 0;
	m_fOn = 0;
	m_iBat = 100;
	m_flBat = 1.0;
}

void CHudFlashlight::VidInit(void)
{
	int HUD_flash_empty = gHUD.GetSpriteIndex("flash_empty");
	int HUD_flash_full = gHUD.GetSpriteIndex("flash_full");
	int HUD_flash_beam = gHUD.GetSpriteIndex("flash_beam");

	m_hSprite1 = gHUD.GetSprite(HUD_flash_empty);
	m_hSprite2 = gHUD.GetSprite(HUD_flash_full);
	m_hBeam = gHUD.GetSprite(HUD_flash_beam);
	m_hNightVision = SPR_Load("sprites/of_nv_b.spr");
	m_rc1 = gHUD.GetSpriteRect(HUD_flash_empty);
	m_rc2 = gHUD.GetSpriteRect(HUD_flash_full);
	m_rcBeam = gHUD.GetSpriteRect(HUD_flash_beam);
	m_iWidth = m_rc2.right - m_rc2.left;
};

int CHudFlashlight::MsgFunc_FlashBat(const char *pszName, int iSize, void *pbuf)
{

	BEGIN_READ(pbuf, iSize);
	int x = READ_BYTE();
	m_iBat = x;
	m_flBat = ((float)x) / 100.0;

	return 1;
}

int CHudFlashlight::MsgFunc_Flashlight(const char *pszName, int iSize, void *pbuf)
{
	BEGIN_READ(pbuf, iSize);
	m_fOn = READ_BYTE();
	int x = READ_BYTE();
	m_iBat = x;
	m_flBat = ((float)x) / 100.0;

	return 1;
}

void CHudFlashlight::Draw(float flTime)
{
	if (gHUD.m_iHideHUDDisplay & (HIDEHUD_FLASHLIGHT | HIDEHUD_ALL))
		return;

	int r, g, b, x, y;
	float a;
	wrect_t rc;

	if (!(gHUD.m_iWeaponBits & (1u << (WEAPON_SUIT))))
		return;

	if (m_fOn)
		a = 225;
	else
		a = MIN_ALPHA;
	a *= gHUD.GetHudTransparency();

	if (m_flBat < 0.20)
		UnpackRGB(r, g, b, RGB_REDISH);
	else
		gHUD.GetHudColor(HudPart::Common, 0, r, g, b);

	ScaleColors(r, g, b, a);

	y = (m_rc1.bottom - m_rc2.top) / 2;
	x = ScreenWidth - m_iWidth - m_iWidth / 2;

	// Draw the flashlight casing
	SPR_Set(m_hSprite1, r, g, b);
	SPR_DrawAdditive(0, x, y, &m_rc1);

	if (m_fOn)
	{ // draw the flashlight beam
		x = ScreenWidth - m_iWidth / 2;

		SPR_Set(m_hBeam, r, g, b);
		SPR_DrawAdditive(0, x, y, &m_rcBeam);

		// Opposing Force night-vision overlay; sprite comes from gearbox.
		// Guard missing or malformed sprites before querying/modulo/tiling.
		if (cl_op4_nightvision_overlay.GetBool() && m_hNightVision)
		{
			const int frames = gEngfuncs.pfnSPR_Frames(m_hNightVision);
			const int width = gEngfuncs.pfnSPR_Width(m_hNightVision, 0);
			const int height = gEngfuncs.pfnSPR_Height(m_hNightVision, 0);
			if (frames > 0 && width > 0 && height > 0)
			{
				const int frame = gEngfuncs.pfnRandomLong(0, frames - 1);
				SPR_Set(m_hNightVision, 0, 170, 0);
				for (int sx = 0; sx < ScreenWidth; sx += width)
					for (int sy = 0; sy < ScreenHeight; sy += height)
					{
						wrect_t tile = {0, 0, 0, 0};
						tile.right = (sx + width > ScreenWidth) ? ScreenWidth - sx : width;
						tile.bottom = (sy + height > ScreenHeight) ? ScreenHeight - sy : height;
						SPR_DrawAdditive(frame, sx, sy, &tile);
					}
			}
		}

	}

	// draw the flashlight energy level
	x = ScreenWidth - m_iWidth - m_iWidth / 2;
	int iOffset = m_iWidth * (1.0 - m_flBat);
	if (iOffset < m_iWidth)
	{
		rc = m_rc2;
		rc.left += iOffset;

		SPR_Set(m_hSprite2, r, g, b);
		SPR_DrawAdditive(0, x + iOffset, y, &rc);
	}
}
