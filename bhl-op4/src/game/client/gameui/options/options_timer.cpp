#include <cmath>
#include <cstring>
#include <vgui/ISurface.h>
#include <vgui_controls/Button.h>
#include <vgui_controls/Label.h>
#include <vgui_controls/Panel.h>
#include "client_vgui.h"
#include "cl_util.h"
#include "cvar_check_button.h"
#include "cvar_color.h"
#include "gameui/gameui_viewport.h"
#include "hud.h"
#include "hud_renderer.h"
#include "options_timer.h"

namespace
{
const char kPreviewTimerText[] = "6:18.742";

int GetPreviewTargetRes()
{
	const int userScale = static_cast<int>(std::lround(gEngfuncs.pfnGetCvarFloat("hud_scale")));
	if (userScale >= 1 && userScale <= 4)
	{
		static const int resByScale[] = { 0, 320, 640, 1280, 2560 };
		return resByScale[userScale];
	}

	SCREENINFO screenInfo = {};
	screenInfo.iSize = sizeof(screenInfo);
	if (GetScreenInfo(&screenInfo) && screenInfo.iHeight > 0)
	{
		if (screenInfo.iHeight >= 1920)
			return 2560;
		if (screenInfo.iHeight >= 960)
			return 1280;
		if (screenInfo.iHeight >= 480)
			return 640;
		return 320;
	}

	return 640;
}
} // namespace

class CTimerPreviewPanel : public vgui2::Panel
{
public:
	using BaseClass = vgui2::Panel;

	CTimerPreviewPanel(vgui2::Panel *parent, const char *panelName)
	    : BaseClass(parent, panelName)
	{
		SetPaintBackgroundEnabled(true);
	}

	void SetTimerColor(Color color)
	{
		if (m_Color.r() == color.r() && m_Color.g() == color.g() && m_Color.b() == color.b())
			return;

		m_Color = color;
		Repaint();
	}

	void PaintBackground() override
	{
		BaseClass::PaintBackground();

		if (!CHudRenderer::Get().IsAvailable() || !EnsureDigitsLoaded())
			return;

		const wrect_t &digitRect = m_rcDigits[0];
		const float spriteWide = static_cast<float>(digitRect.right - digitRect.left);
		const float spriteTall = static_cast<float>(digitRect.bottom - digitRect.top);
		if (spriteWide <= 0.0f || spriteTall <= 0.0f)
			return;

		const int panelWide = GetWide();
		const int panelTall = GetTall();
		if (panelWide <= 0 || panelTall <= 0)
			return;

		const int charCount = static_cast<int>(strlen(kPreviewTimerText));
		const float paddingX = 12.0f;
		const float paddingY = 10.0f;
		float scale = 1.0f;
		const float nativeWide = spriteWide * charCount;
		const float maxWide = panelWide - paddingX * 2.0f;
		const float maxTall = panelTall - paddingY * 2.0f;
		if (nativeWide > maxWide)
			scale = maxWide / nativeWide;
		if (spriteTall * scale > maxTall)
			scale = maxTall / spriteTall;
		if (scale <= 0.0f)
			return;

		const float drawDigitWide = spriteWide * scale;
		const float drawDigitTall = spriteTall * scale;
		const float startX = (static_cast<float>(panelWide) - nativeWide * scale) * 0.5f;
		const float startY = (static_cast<float>(panelTall) - drawDigitTall) * 0.5f;

		// Same dot placement as the in-game HUD timer, scaled with the digits.
		const float baseDotSize = (ScreenWidth > 0 && ScreenWidth < 640) ? 3.0f : 6.0f;
		const float dotSize = baseDotSize * scale;
		const float dotOffsetX = ((spriteWide - 6.0f) * 0.5f + 1.0f) * scale;
		const float dotTopOffset = 2.0f * scale;
		const float dotBottomOffset = (spriteTall - 5.0f) * scale;

		vgui2::surface()->DrawSetColor(Color(m_Color.r(), m_Color.g(), m_Color.b(), 255));
		float x = startX;
		for (int i = 0; i < charCount; ++i, x += drawDigitWide)
		{
			const char c = kPreviewTimerText[i];
			if (c != '.' && c != ':')
				continue;

			const int dotX = static_cast<int>(std::lround(x + dotOffsetX));
			const int dotSizeInt = (dotSize >= 1.0f) ? static_cast<int>(std::lround(dotSize)) : 1;
			const int topY = static_cast<int>(std::lround(startY + dotTopOffset));
			const int bottomY = static_cast<int>(std::lround(startY + dotBottomOffset));
			if (c == ':')
				vgui2::surface()->DrawFilledRect(dotX, topY, dotX + dotSizeInt, topY + dotSizeInt);
			const int bottomDotY = bottomY - ((c == ':') ? static_cast<int>(std::lround(2.0f * scale)) : 0);
			vgui2::surface()->DrawFilledRect(dotX, bottomDotY, dotX + dotSizeInt, bottomDotY + dotSizeInt);
		}

		const int r = m_Color.r();
		const int g = m_Color.g();
		const int b = m_Color.b();
		int absX = 0;
		int absY = 0;
		for (vgui2::Panel *panel = this; panel; panel = panel->GetParent())
		{
			int panelX, panelY, panelWide, panelTall;
			panel->GetBounds(panelX, panelY, panelWide, panelTall);
			absX += panelX;
			absY += panelY;
		}
		x = startX;
		for (int i = 0; i < charCount; ++i, x += drawDigitWide)
		{
			const char c = kPreviewTimerText[i];
			if (c < '0' || c > '9')
				continue;

			const int digit = c - '0';
			CHudRenderer::SpriteSet(m_hDigits[digit], r, g, b);
			// TriAPI draws in engine screen coordinates while surface() draws in
			// panel-local coordinates, so move the digits to this panel's place.
			CHudRenderer::SpriteDrawAdditiveScaled(0, static_cast<float>(absX) + x,
			    static_cast<float>(absY) + startY, drawDigitWide, drawDigitTall, &m_rcDigits[digit]);
		}
	}

private:
	bool EnsureDigitsLoaded()
	{
		const int targetRes = GetPreviewTargetRes();
		if (m_bDigitsLoaded)
		{
			bool stillValid = (m_iLoadedRes == targetRes);
			if (stillValid && m_bDigitsFromHud)
			{
				stillValid = (gHUD.m_iRes > 0 && gHUD.m_HUD_number_0 >= 0);
				for (int digit = 0; stillValid && digit < 10; ++digit)
				{
					const int sprite = gHUD.m_HUD_number_0 + digit;
					const wrect_t &rect = gHUD.GetSpriteRect(sprite);
					stillValid = gHUD.GetSprite(sprite) == m_hDigits[digit] &&
					    rect.left == m_rcDigits[digit].left && rect.right == m_rcDigits[digit].right &&
					    rect.top == m_rcDigits[digit].top && rect.bottom == m_rcDigits[digit].bottom;
				}
			}
			else if (stillValid && !m_bDigitsFromHud &&
			    gHUD.m_iRes > 0 && gHUD.m_HUD_number_0 >= 0)
			{
				stillValid = false;
			}
			if (stillValid)
				return true;

			m_bDigitsLoaded = false;
			memset(m_hDigits, 0, sizeof(m_hDigits));
			memset(m_rcDigits, 0, sizeof(m_rcDigits));
		}

		if (gHUD.m_iRes > 0 && gHUD.m_HUD_number_0 >= 0)
		{
			bool ok = true;
			for (int digit = 0; digit < 10; ++digit)
			{
				m_hDigits[digit] = gHUD.GetSprite(gHUD.m_HUD_number_0 + digit);
				m_rcDigits[digit] = gHUD.GetSpriteRect(gHUD.m_HUD_number_0 + digit);
				if (!m_hDigits[digit])
					ok = false;
			}
			if (ok)
			{
				m_bDigitsLoaded = true;
				m_iLoadedRes = targetRes;
				m_bDigitsFromHud = true;
				return true;
			}
		}

		int spriteCount = 0;
		client_sprite_t *spriteList = SPR_GetList("sprites/hud.txt", &spriteCount);
		if (!spriteList || spriteCount <= 0)
			return false;

		int candidates[8] = {};
		int candidateCount = 0;
		auto addCandidate = [&](int res)
		{
			if (res <= 0)
				return;
			for (int i = 0; i < candidateCount; ++i)
			{
				if (candidates[i] == res)
					return;
			}
			if (candidateCount < static_cast<int>(sizeof(candidates) / sizeof(candidates[0])))
				candidates[candidateCount++] = res;
		};

		addCandidate(GetPreviewTargetRes());
		addCandidate(640);
		for (int i = 0; i < spriteCount; ++i)
		{
			if (!stricmp(spriteList[i].szName, "number_0"))
				addCandidate(spriteList[i].iRes);
		}

		for (int ci = 0; ci < candidateCount; ++ci)
		{
			const int res = candidates[ci];
			bool ok = true;
			for (int digit = 0; digit < 10; ++digit)
			{
				char name[32];
				snprintf(name, sizeof(name), "number_%d", digit);

				const client_sprite_t *entry = nullptr;
				for (int i = 0; i < spriteCount; ++i)
				{
					if (spriteList[i].iRes == res && !stricmp(spriteList[i].szName, name))
					{
						entry = &spriteList[i];
						break;
					}
				}

				if (!entry || !entry->szSprite[0])
				{
					ok = false;
					break;
				}

				char path[256];
				snprintf(path, sizeof(path), "sprites/%s.spr", entry->szSprite);
				m_hDigits[digit] = SPR_Load(path);
				m_rcDigits[digit] = entry->rc;
				if (!m_hDigits[digit])
				{
					ok = false;
					break;
				}
			}

			if (ok)
			{
				m_bDigitsLoaded = true;
				m_iLoadedRes = targetRes;
				m_bDigitsFromHud = false;
				return true;
			}
		}

		memset(m_hDigits, 0, sizeof(m_hDigits));
		memset(m_rcDigits, 0, sizeof(m_rcDigits));
		return false;
	}

	HSPRITE m_hDigits[10] = {};
	wrect_t m_rcDigits[10] = {};
	bool m_bDigitsLoaded = false;
	bool m_bDigitsFromHud = false;
	int m_iLoadedRes = 0;
	Color m_Color = Color(255, 160, 0, 255);
};

CTimerSubOptions::CTimerSubOptions(vgui2::Panel *parent)
    : BaseClass(parent, "TimerSubOptions")
{
	SetSize(100, 100); // Silence "parent not sized yet" warning

	m_pOptionsPanel = new vgui2::Panel(this, "OptionsPanel");
	m_pOptionsPanel->SetBounds(18, 18, 246, 270);
	m_pOptionsPanel->SetPaintBackgroundEnabled(true);

	m_pPreviewPanel = new CTimerPreviewPanel(this, "PreviewPanel");
	m_pPreviewPanel->SetBounds(282, 18, 204, 120);

	new vgui2::Label(this, "OptionsHeading", "#BHL_Timer_Title");
	new vgui2::Label(this, "AutoStartHeading", "#BHL_Timer_AutoStartHeading");
	new vgui2::Label(this, "BehaviorHeading", "#BHL_Timer_BehaviorHeading");
	new vgui2::Label(this, "HintLabel", "#BHL_Timer_Hint");

	m_pShowTimer = new CCvarCheckButton(this, "ShowTimer", "#BHL_Timer_ShowTimer", "hud_run_timer");
	m_pStartCampaign = new CCvarCheckButton(this, "StartCampaign", "#BHL_Timer_StartCampaign", "cl_run_start_campaign");
	m_pStartOf1a1 = new CCvarCheckButton(this, "StartOf1a1", "#BHL_Timer_StartOf1a1", "cl_run_start_of1a1");
	m_pStopGeneWorm = new CCvarCheckButton(this, "StopGeneWorm", "#BHL_Timer_StopGeneWorm", "cl_run_stop_geneworm");
	m_pColorCvar = new CCvarColor(this, "ColorCvar", "hud_run_timer_color", "#BHL_Timer_ColorTitle");
	m_pResetButton = new vgui2::Button(this, "ResetTimer", "#BHL_Timer_Reset", this, "resettimer");
	m_pStartButton = new vgui2::Button(this, "StartTimer", "#BHL_Timer_Start", this, "starttimer");
	m_pStopButton = new vgui2::Button(this, "StopTimer", "#BHL_Timer_Stop", this, "stoptimer");

	LoadControlSettings(VGUI2_ROOT_DIR "resource/options/TimerSubOptions.res");
	UpdatePreviewColor();
}

void CTimerSubOptions::ApplySchemeSettings(vgui2::IScheme *pScheme)
{
	BaseClass::ApplySchemeSettings(pScheme);

	const Color optionsBg = pScheme->GetColor("ControlBG", Color(76, 88, 68, 255));
	const Color previewBg = pScheme->GetColor("WindowBG", Color(62, 70, 55, 255));
	m_pOptionsPanel->SetBgColor(optionsBg);
	m_pOptionsPanel->SetBorder(pScheme->GetBorder("DepressedBorder"));
	m_pPreviewPanel->SetBgColor(previewBg);
	m_pPreviewPanel->SetBorder(pScheme->GetBorder("DepressedBorder"));
	UpdatePreviewColor();
}

void CTimerSubOptions::OnThink()
{
	BaseClass::OnThink();
	UpdatePreviewColor();
}

void CTimerSubOptions::OnResetData()
{
	m_pShowTimer->ResetData();
	m_pStartCampaign->ResetData();
	m_pStartOf1a1->ResetData();
	m_pStopGeneWorm->ResetData();
	m_pColorCvar->ResetData();
	UpdatePreviewColor();
}

void CTimerSubOptions::OnApplyChanges()
{
	m_pShowTimer->ApplyChanges();
	m_pStartCampaign->ApplyChanges();
	m_pStartOf1a1->ApplyChanges();
	m_pStopGeneWorm->ApplyChanges();
	m_pColorCvar->ApplyChanges();
	UpdatePreviewColor();
}

void CTimerSubOptions::OnCommand(const char *command)
{
	if (!stricmp(command, "resettimer"))
	{
		gEngfuncs.pfnClientCmd("lf_timer_reset");
		return;
	}
	if (!stricmp(command, "starttimer"))
	{
		gEngfuncs.pfnClientCmd("lf_timer_start");
		return;
	}
	if (!stricmp(command, "stoptimer"))
	{
		gEngfuncs.pfnClientCmd("lf_timer_stop");
		return;
	}

	BaseClass::OnCommand(command);
}

void CTimerSubOptions::UpdatePreviewColor()
{
	if (!m_pPreviewPanel || !m_pColorCvar)
		return;

	Color color = m_pColorCvar->GetSelectedColor();
	if (CGameUIViewport *viewport = CGameUIViewport::Get())
	{
		Color liveColor;
		if (viewport->GetActiveColorPickerColor(m_pColorCvar, liveColor))
			color = liveColor;
	}
	m_pPreviewPanel->SetTimerColor(Color(color.r(), color.g(), color.b(), 255));
}
