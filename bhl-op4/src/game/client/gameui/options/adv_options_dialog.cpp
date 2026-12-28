#include <IEngineVGui.h>
#include <vgui_controls/PropertySheet.h>
#include "adv_options_dialog.h"
#include "settings_backup.h"
#include "bhlcfg.h"
#include "client_vgui.h"
#include "gameui/gameui_viewport.h"
#include "IBaseUI.h"
#include "hud.h"
#include "cl_util.h"

#include "options_hud_root.h"
#include "options_multiplayer_root.h"
#include "options_crosshair.h"
#include "options_timer.h"
#include "options_general.h"
#include "options_about.h"

namespace
{
enum class EAdvOptionsPage
{
	General,
	HUD,
	Crosshair,
	Timer,
	Multiplayer,
	About,
};

class CDeferredAdvOptionsPage : public vgui2::PropertyPage
{
public:
	DECLARE_CLASS_SIMPLE(CDeferredAdvOptionsPage, vgui2::PropertyPage);

	CDeferredAdvOptionsPage(vgui2::Panel *parent, vgui2::Panel *applySignalTarget, const char *panelName, EAdvOptionsPage page)
	    : BaseClass(parent, panelName),
	      m_Page(page),
	      m_pApplySignalTarget(applySignalTarget)
	{
		SetSize(100, 100);
	}

	bool EnsureLoaded()
	{
		if (m_pContent)
			return false;

		switch (m_Page)
		{
		case EAdvOptionsPage::General:
			m_pContent = new CGeneralSubOptions(this);
			break;
		case EAdvOptionsPage::HUD:
			m_pContent = new CHudSubOptionsRoot(this);
			break;
		case EAdvOptionsPage::Crosshair:
			m_pContent = new CCrosshairSubOptions(this);
			break;
		case EAdvOptionsPage::Timer:
			m_pContent = new CTimerSubOptions(this);
			break;
		case EAdvOptionsPage::Multiplayer:
			m_pContent = new CMultiplayerSubOptionsRoot(this);
			break;
		case EAdvOptionsPage::About:
			m_pContent = new CAboutSubOptions(this);
			break;
		}

		m_pContent->SetVisible(true);
		PerformLayout();
		if (m_bNeedsReset)
		{
			ResetContent();
			m_bNeedsReset = false;
		}

		// Watch all controls created by this deferred page so Apply is enabled
		// only after the user changes an option.
		AddApplySignalTargets(m_pContent, m_pApplySignalTarget);
		return true;
	}

	void PerformLayout() override
	{
		BaseClass::PerformLayout();
		if (m_pContent)
			m_pContent->SetBounds(0, 0, GetWide(), GetTall());
	}

	void OnThink() override
	{
		BaseClass::OnThink();
		if (IsVisible())
			EnsureLoaded();
	}

private:
	void AddApplySignalTargets(vgui2::Panel *panel, vgui2::Panel *signalTarget)
	{
		if (!panel)
			return;

		panel->AddActionSignalTarget(signalTarget);
		for (int i = 0; i < panel->GetChildCount(); ++i)
			AddApplySignalTargets(panel->GetChild(i), signalTarget);
	}

	void ResetContent()
	{
		if (!m_pContent)
			return;

		switch (m_Page)
		{
		case EAdvOptionsPage::General:
			static_cast<CGeneralSubOptions *>(m_pContent)->OnResetData();
			break;
		case EAdvOptionsPage::HUD:
			static_cast<CHudSubOptionsRoot *>(m_pContent)->ResetAllData();
			break;
		case EAdvOptionsPage::Crosshair:
			static_cast<CCrosshairSubOptions *>(m_pContent)->OnResetData();
			break;
		case EAdvOptionsPage::Timer:
			static_cast<CTimerSubOptions *>(m_pContent)->OnResetData();
			break;
		case EAdvOptionsPage::Multiplayer:
			static_cast<CMultiplayerSubOptionsRoot *>(m_pContent)->ResetAllData();
			break;
		case EAdvOptionsPage::About:
			break;
		}
	}

	void ApplyContentChanges()
	{
		if (!m_pContent)
			return;

		switch (m_Page)
		{
		case EAdvOptionsPage::General:
			static_cast<CGeneralSubOptions *>(m_pContent)->OnApplyChanges();
			break;
		case EAdvOptionsPage::HUD:
			static_cast<CHudSubOptionsRoot *>(m_pContent)->ApplyChanges();
			break;
		case EAdvOptionsPage::Crosshair:
			static_cast<CCrosshairSubOptions *>(m_pContent)->OnApplyChanges();
			break;
		case EAdvOptionsPage::Timer:
			static_cast<CTimerSubOptions *>(m_pContent)->OnApplyChanges();
			break;
		case EAdvOptionsPage::Multiplayer:
			static_cast<CMultiplayerSubOptionsRoot *>(m_pContent)->ApplyChanges();
			break;
		case EAdvOptionsPage::About:
			break;
		}
	}

	void OnResetData() override
	{
		m_bNeedsReset = true;
		if (m_pContent)
		{
			ResetContent();
			m_bNeedsReset = false;
		}
	}

	void OnApplyChanges() override
	{
		ApplyContentChanges();
	}

	EAdvOptionsPage m_Page;
	vgui2::Panel *m_pApplySignalTarget;
	vgui2::Panel *m_pContent = nullptr;
	bool m_bNeedsReset = false;
};
} // namespace

CON_COMMAND(gameui_cl_open_adv_options, "Opens Advanced Options dialog")
{
	// Since this command is called from game menu using "engine gameui_cl_open_adv_options"
	// GameUI will hide itself and show the game.
	// We need to show it again and after that activate CAdvOptionsDialog
	// Otherwise it may be hidden by the dev console
	gHUD.CallOnNextFrame([]() {
		CGameUIViewport::Get()->GetOptionsDialog()->Activate();
	});
	g_pBaseUI->ActivateGameUI();
}

CAdvOptionsDialog::CAdvOptionsDialog(vgui2::Panel *pParent)
    : BaseClass(pParent, "AdvOptionsDialog")
{
	SetBounds(0, 0, 512, 406);
	SetSizeable(false);
	SetVisible(false);

	m_pDeferredPages[0] = new CDeferredAdvOptionsPage(this, this, "GeneralSubOptions", EAdvOptionsPage::General);
	m_pDeferredPages[1] = new CDeferredAdvOptionsPage(this, this, "HudSubOptionsRoot", EAdvOptionsPage::HUD);
	m_pDeferredPages[2] = new CDeferredAdvOptionsPage(this, this, "CrosshairSubOptions", EAdvOptionsPage::Crosshair);
	m_pDeferredPages[3] = new CDeferredAdvOptionsPage(this, this, "TimerSubOptions", EAdvOptionsPage::Timer);
	m_pDeferredPages[4] = new CDeferredAdvOptionsPage(this, this, "MultiplayerSubOptionsRoot", EAdvOptionsPage::Multiplayer);
	m_pDeferredPages[5] = new CDeferredAdvOptionsPage(this, this, "AboutSubOptions", EAdvOptionsPage::About);
	AddPage(m_pDeferredPages[0], "#BHL_AdvOptions_General");
	AddPage(m_pDeferredPages[1], "#BHL_AdvOptions_HUD");
	AddPage(m_pDeferredPages[2], "#BHL_AdvOptions_Cross");
	AddPage(m_pDeferredPages[3], "#BHL_Timer_Title");
	AddPage(m_pDeferredPages[4], "#BHL_AdvOptions_Multiplayer");
	AddPage(m_pDeferredPages[5], "#BHL_AdvOptions_About");

	SetTitle("#BHL_AdvOptions", true);
	SetApplyButtonVisible(true);
	EnableApplyButton(false);
	GetPropertySheet()->SetTabWidth(78);
	MoveToCenterOfScreen();
}

bool CAdvOptionsDialog::PreloadNextPage()
{
	while (m_iNextPageToPreload < 6)
	{
		auto *page = static_cast<CDeferredAdvOptionsPage *>(m_pDeferredPages[m_iNextPageToPreload++]);
		if (page->EnsureLoaded())
			return true;
	}

	return false;
}

void CAdvOptionsDialog::Activate()
{
	if (CGameUIViewport *viewport = CGameUIViewport::Get())
		viewport->HideColorPicker();

	bool resetData = false;
	if (!IsVisible())
	{
		resetData = true;
		GetPropertySheet()->ResetAllData();
	}

	BaseClass::Activate();

	if (auto *page = dynamic_cast<CDeferredAdvOptionsPage *>(GetPropertySheet()->GetActivePage()))
		page->EnsureLoaded();

	if (resetData)
		EnableApplyButton(false);
}

void CAdvOptionsDialog::MarkApplyButtonDirty()
{
	EnableApplyButton(true);
}

void CAdvOptionsDialog::OnTextChanged(KeyValues *)
{
	MarkApplyButtonDirty();
}

void CAdvOptionsDialog::OnCvarTextChanged(KeyValues *)
{
	MarkApplyButtonDirty();
}

void CAdvOptionsDialog::OnCheckButtonChecked(KeyValues *)
{
	MarkApplyButtonDirty();
}

void CAdvOptionsDialog::OnSliderMoved(KeyValues *)
{
	MarkApplyButtonDirty();
}

void CAdvOptionsDialog::OnColorPicked(KeyValues *)
{
	MarkApplyButtonDirty();
}

void CAdvOptionsDialog::OnItemSelected(KeyValues *)
{
	MarkApplyButtonDirty();
}

void CAdvOptionsDialog::OnMenuItemSelected(KeyValues *)
{
	MarkApplyButtonDirty();
}

void CAdvOptionsDialog::OnCommand(const char *command)
{
	// Opening the shared picker is not a committed option change.
	if (!stricmp(command, "pickcolor"))
		return;

	const bool apply = !stricmp(command, "Apply");
	const bool accepted = !stricmp(command, "OK");
	const bool reset = !stricmp(command, "Reset");

	if (apply)
	{
		BaseClass::OnCommand("Apply");
		// Page controls submit cvar commands through the engine command buffer.
		// Save on the following frame so the backup and config reflect the committed cvars.
		gHUD.CallOnNextFrame([]() { SaveAdvancedSettings(); bhlcfg::Save(); });
		EnableApplyButton(false);
		return;
	}

	if (CGameUIViewport *viewport = CGameUIViewport::Get())
		viewport->HideColorPicker();

	BaseClass::OnCommand(command);
	if (reset)
		EnableApplyButton(false);
	// OK applies the property pages too; persist the same way as Apply.
	if (accepted)
		gHUD.CallOnNextFrame([]() { SaveAdvancedSettings(); bhlcfg::Save(); });
}
