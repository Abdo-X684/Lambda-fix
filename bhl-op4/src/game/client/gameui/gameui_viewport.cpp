#include <IBaseUI.h>
#include <IEngineVGui.h>
#include <tier2/tier2.h>
#include <cstring>
#include <KeyValues.h>
#include <vgui/ISurface.h>
#include <tier2/tier2.h>
#include "hud.h"
#include "cl_util.h"
#include "client_vgui.h"
#include "gameui_viewport.h"
#include "gameui_test_panel.h"
#include "options/adv_options_dialog.h"
#include "options/color_picker.h"
#include "options/cvar_color.h"

CON_COMMAND(gameui_cl_open_test_panel, "Opens a test panel for client GameUI")
{
	CGameUIViewport::Get()->OpenTestPanel();
}

static bool IsPanelVisibleByName(vgui2::VPANEL panel, const char *name)
{
	if (!panel || !g_pVGuiPanel->IsVisible(panel))
		return false;
	const char *panelName = g_pVGuiPanel->GetName(panel);
	if (panelName && !std::strcmp(panelName, name))
		return true;
	const int count = g_pVGuiPanel->GetChildCount(panel);
	for (int i = 0; i < count; i++)
	{
		if (IsPanelVisibleByName(g_pVGuiPanel->GetChild(panel, i), name))
			return true;
	}
	return false;
}

bool IsMainMenuVisible()
{
	vgui2::VPANEL gameUIRoot = g_pEngineVGui->GetPanel(PANEL_GAMEUIDLL);
	return gameUIRoot && IsPanelVisibleByName(gameUIRoot, "BasePanel")
		&& !IsPanelVisibleByName(gameUIRoot, "LoadingDialog");
}

CGameUIViewport::CGameUIViewport()
    : BaseClass(nullptr, "ClientGameUIViewport")
{
	Assert(!m_sInstance);
	m_sInstance = this;

	SetParent(g_pEngineVGui->GetPanel(PANEL_GAMEUIDLL));
	SetScheme(vgui2::scheme()->LoadSchemeFromFile(VGUI2_ROOT_DIR "resource/ClientSourceScheme.res", "ClientSourceScheme"));
	SetProportional(false);
	// This is a full-screen transparent overlay above the game scene. If its
	// panel background paints with ControlBG, the entire main menu becomes a
	// flat olive-green field and hides the actual background.
	SetPaintBackgroundEnabled(false);
	SetPaintBorderEnabled(false);
	SetKeyBoardInputEnabled(false);
	SetMouseInputEnabled(false);
	SetSize(0, 0);
	UpdateViewportBounds();
	m_iNextOptionsPreloadFrame = gHUD.GetFrameCount() + 2;
	m_flStartupBlackUntilTime = gEngfuncs.GetAbsoluteTime() + 1.0;
}

CGameUIViewport::~CGameUIViewport()
{
	Assert(m_sInstance);
	m_sInstance = nullptr;
}

void CGameUIViewport::PreventEscapeToShow(bool state)
{
	if (state)
	{
		m_bPreventEscape = true;
		m_iDelayedPreventEscapeFrame = 0;
	}
	else
	{
		// PreventEscapeToShow(false) may be called the same frame that ESC was pressed
		// and CGameUIViewport::OnThink won't hide GameUI
		// So the change is delayed by one frame
		m_bPreventEscape = false;
		m_iDelayedPreventEscapeFrame = gHUD.GetFrameCount();
	}
}

void CGameUIViewport::OpenTestPanel()
{
	GetDialog(m_hTestPanel)->Activate();
}

CAdvOptionsDialog *CGameUIViewport::GetOptionsDialog()
{
	return GetDialog(m_hOptionsDialog);
}

void CGameUIViewport::UpdateViewportBounds()
{
	int wide = 0;
	int tall = 0;
	vgui2::surface()->GetScreenSize(wide, tall);
	int x = 0;
	int y = 0;
	GetPos(x, y);
	if (wide > 0 && tall > 0 && (GetWide() != wide || GetTall() != tall || x != 0 || y != 0))
		SetBounds(0, 0, wide, tall);
}

void CGameUIViewport::OpenColorPicker(CCvarColor *colorControl, const char *title, int rawColor)
{
	// The GameUI viewport starts life at 0x0 until the engine finishes setting
	// up its panel hierarchy. Size it to the actual screen before adding the
	// popup, otherwise VGUI clips children such as the color picker.
	UpdateViewportBounds();
	CAdvOptionsDialog *optionsDialog = m_hOptionsDialog.Get();
	if (!colorControl || !optionsDialog || !optionsDialog->IsVisible())
		return;

	if (!m_hColorPicker.Get())
	{
		m_hColorPicker = new CColorPicker(this, "SharedColorPicker", title ? title : "");
		m_hColorPicker->AddActionSignalTarget(this);
	}

	m_hActiveColorControl = colorControl;
	m_hColorPicker->SetTitle(title ? title : "", true);
	Color color;
	color.SetRawColor(rawColor);
	m_hColorPicker->SetInitialColor(color);
	m_hColorPicker->Activate();
}

bool CGameUIViewport::GetActiveColorPickerColor(CCvarColor *colorControl, Color &color)
{
	CColorPicker *picker = m_hColorPicker.Get();
	if (!colorControl || !picker || !picker->IsVisible() || m_hActiveColorControl.Get() != colorControl)
		return false;

	color = picker->GetSelectedColor();
	return true;
}

void CGameUIViewport::HideColorPicker()
{
	if (m_hColorPicker.Get())
		m_hColorPicker->SetVisible(false);

	m_hActiveColorControl = nullptr;
}

void CGameUIViewport::OnColorPicked(KeyValues *kv)
{
	CCvarColor *colorControl = m_hActiveColorControl.Get();
	m_hActiveColorControl = nullptr;

	if (kv && colorControl)
		colorControl->SetPickedColor(kv->GetInt("color"));
}


void CGameUIViewport::Paint()
{
	// Keep the screen black only until the main menu panel is visible (one second max)
	// so the startup background rectangle never shows.
	if (gEngfuncs.GetAbsoluteTime() < m_flStartupBlackUntilTime && !IsMainMenuVisible())
	{
		int wide = 0;
		int tall = 0;
		vgui2::surface()->GetScreenSize(wide, tall);
		vgui2::surface()->DrawSetColor(0, 0, 0, 255);
		vgui2::surface()->DrawFilledRect(0, 0, wide, tall);
		return;
	}
	BaseClass::Paint();
}

void CGameUIViewport::OnThink()
{
	UpdateViewportBounds();
	BaseClass::OnThink();

	const int frame = gHUD.GetFrameCount();
	CAdvOptionsDialog *optionsDialog = m_hOptionsDialog.Get();
	const bool optionsDialogVisible = optionsDialog && optionsDialog->IsVisible();
	if (!optionsDialogVisible && m_hColorPicker.Get() && m_hColorPicker->IsVisible())
		HideColorPicker();

	// Warm hidden pages during the initial client frames, spacing constructors out.
	// Pause the warm-up if the user opens the dialog so it cannot compete with input.
	if (!m_bOptionsPreloadComplete && !optionsDialogVisible && frame >= m_iNextOptionsPreloadFrame)
	{
		if (GetOptionsDialog()->PreloadNextPage())
			m_iNextOptionsPreloadFrame = frame + 4;
		else
			m_bOptionsPreloadComplete = true;
	}

	if (m_bPreventEscape || m_iDelayedPreventEscapeFrame == frame)
	{
		const char *levelName = gEngfuncs.pfnGetLevelName();
		if (levelName && levelName[0])
		{
			g_pBaseUI->HideGameUI();

			// Hiding GameUI doesn't update the mouse cursor
			g_pVGuiSurface->CalculateMouseVisible();
		}
		else
		{
			// Disconnected from the server while prevent escape is enabled
			// Disable it
			m_bPreventEscape = false;
			m_iDelayedPreventEscapeFrame = 0;
		}
	}
}
