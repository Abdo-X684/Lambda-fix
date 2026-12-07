#include <algorithm>
#include <string>
#include <vector>
#include <vgui_controls/Button.h>
#include <vgui_controls/ListPanel.h>
#include <vgui_controls/Panel.h>
#include <vgui_controls/ScrollBar.h>
#include <vgui_controls/TextEntry.h>
#include <KeyValues.h>
#include "client_vgui.h"
#include "cvar_check_button.h"
#include "cvar_text_entry.h"
#include "options_models.h"
#include "hud.h"
#include "cl_util.h"

extern ConVar cl_forceenemymodels;

namespace
{
// Width of the vertical scroll bar, matching the "ScrollBar.Wide" scheme value.
constexpr int SCROLL_BAR_WIDE = 17;
// Distance one mouse wheel notch moves the page.
constexpr int SCROLL_WHEEL_STEP = 30;
// Space kept below the lowest control so it does not touch the page border.
constexpr int SCROLL_BOTTOM_MARGIN = 8;
}

CModelSubOptions::CModelSubOptions(vgui2::Panel *parent)
    : BaseClass(parent, "CModelSubOptions")
{
	SetSize(100, 100); // Silence "parent not sized yet" warning

	m_pEnemyModels = new vgui2::ListPanel(this, "EnemyModels");
	m_pEnemyModels->AddColumnHeader(0, "ModelName", "#BHL_AdvOptions_Models_ModelName", 1024, 0, 1024, vgui2::ListPanel::COLUMN_RESIZEWITHWINDOW);
	m_pEnemyModels->SetColumnSortable(0, false);
	m_pEnemyModels->SetIgnoreDoubleClick(true);

	m_pAddEnemyModel = new vgui2::Button(this, "AddEnemyModel", "#BHL_AdvOptions_Models_Add", this, "AddEnemyModel");
	m_pRemoveEnemyModel = new vgui2::Button(this, "RemoveEnemyModel", "#BHL_AdvOptions_Models_Remove", this, "RemoveEnemyModel");
	m_pRemoveAllEnemyModels = new vgui2::Button(this, "RemoveAllEnemyModels", "#BHL_AdvOptions_Models_RemoveAll", this, "RemoveAllEnemyModels");
	m_pNewEnemyModelName = new vgui2::TextEntry(this, "NewEnemyModelName");

	m_pTeamModel = new CCvarTextEntry(this, "TeamModel", "cl_forceteammatesmodels");
	m_pEnemyColors = new CCvarTextEntry(this, "EnemyColors", "cl_forceenemycolors");
	m_pTeamColors = new CCvarTextEntry(this, "TeamColors", "cl_forceteammatescolors");
	m_pHideCorpses = new CCvarCheckButton(this, "HideCorpses", "#BHL_AdvOptions_Models_HideCorpses", "cl_hidecorpses");
	m_pLeftHand = new CCvarCheckButton(this, "LeftHand", "#BHL_AdvOptions_Models_LeftHand", "cl_righthand");
	m_pAngledBob = new CCvarCheckButton(this, "AngledBob", "#BHL_AdvOptions_Models_AngledBob", "cl_bob_angled");
	m_pNoShells = new CCvarCheckButton(this, "NoShells", "#BHL_AdvOptions_Models_NoShells", "cl_noshells");
	m_pNoViewModel = new CCvarCheckButton(this, "NoViewModel", "#BHL_AdvOptions_Models_NoViewmodel", "r_drawviewmodel", true);

	LoadControlSettings(VGUI2_ROOT_DIR "resource/options/ModelSubOptions.res");

	// SetupScroll() is deferred to the first PerformLayout() so that
	// LoadControlSettings() has already applied the real coordinates.
	m_bScrollSetupDone = false;
}

void CModelSubOptions::SetupScroll()
{
	// The property sheet gives the page a fixed height, so the controls near
	// the bottom of the page can end up outside the visible area. Remember
	// every control of the page so the whole block can be moved up when the
	// player scrolls.
	// CRITICAL: Record original positions ONCE. These must never be updated.
	const int childCount = GetChildCount();
	for (int i = 0; i < childCount; i++)
	{
		vgui2::Panel *child = GetChild(i);
		if (!child)
			continue;

		// The build mode editor is parked outside the page and is not part
		// of the visible block.
		if (!Q_stricmp(child->GetName(), "BuildModeDialog"))
			continue;

		SScrollableControl control;
		control.m_pPanel = child;
		int wide = 0;
		int tall = 0;
		child->GetBounds(control.m_iOriginalX, control.m_iOriginalY, wide, tall);
		m_ScrollableControls.push_back(control);

		m_iContentHeight = std::max(m_iContentHeight, control.m_iOriginalY + tall);
	}
	m_iContentHeight += SCROLL_BOTTOM_MARGIN;

	// The scroll bar itself is not part of the scrollable block.
	m_pScrollBar = new vgui2::ScrollBar(this, "ModelsScrollBar", true);
	m_pScrollBar->AddActionSignalTarget(this);
	m_pScrollBar->SetButtonPressedScrollValue(SCROLL_WHEEL_STEP);

	UpdateScrollRange();
}

void CModelSubOptions::PerformLayout()
{
	BaseClass::PerformLayout();

	// Defer SetupScroll() to the first PerformLayout() so that
	// LoadControlSettings() has applied the real coordinates.
	if (!m_bScrollSetupDone)
	{
		SetupScroll();
		m_bScrollSetupDone = true;
	}

	if (m_pScrollBar)
	{
		m_pScrollBar->SetBounds(GetWide() - SCROLL_BAR_WIDE - 4, 0, SCROLL_BAR_WIDE, GetTall());
	}

	UpdateScrollRange();
	ApplyScrollOffset();
}

void CModelSubOptions::UpdateScrollRange()
{
	if (!m_pScrollBar)
		return;

	const int visibleHeight = GetTall();
	m_iMaxScroll = m_iContentHeight > visibleHeight ? m_iContentHeight - visibleHeight : 0;

	// Hide the scroll bar when all content fits within the page.
	m_pScrollBar->SetVisible(m_iMaxScroll > 0);

	// The scroll bar value is the number of pixels the content is moved up.
	// The range window keeps the value inside [0, content - visible].
	m_pScrollBar->SetRangeWindow(visibleHeight);
	m_pScrollBar->SetRange(0, m_iContentHeight);

	if (m_iScrollOffset > m_iMaxScroll)
		m_iScrollOffset = m_iMaxScroll;
	m_pScrollBar->SetValue(m_iScrollOffset);
}

void CModelSubOptions::OnScrollSliderMoved(int position)
{
	SetScrollOffset(position);
}

void CModelSubOptions::OnMouseWheeled(int delta)
{
	if (m_iMaxScroll <= 0)
		return;

	// A positive delta scrolls up, like in the enemy model list.
	SetScrollOffset(m_iScrollOffset - delta * SCROLL_WHEEL_STEP);
}

void CModelSubOptions::SetScrollOffset(int offset)
{
	if (offset < 0)
		offset = 0;
	if (offset > m_iMaxScroll)
		offset = m_iMaxScroll;

	if (offset == m_iScrollOffset)
		return;

	m_iScrollOffset = offset;
	ApplyScrollOffset();
}

void CModelSubOptions::ApplyScrollOffset()
{
	// Always use the ORIGINAL positions saved in SetupScroll().
	// This is the key invariant that prevents cumulative drift: even if
	// PerformLayout() runs many times, the reference positions never change.
	for (const SScrollableControl &control : m_ScrollableControls)
	{
		if (control.m_pPanel)
			control.m_pPanel->SetPos(control.m_iOriginalX, control.m_iOriginalY - m_iScrollOffset);
	}
}

void CModelSubOptions::OnCommand(const char *cmd)
{
	if (!Q_stricmp(cmd, "AddEnemyModel"))
	{
		std::vector<wchar_t> buf(m_pNewEnemyModelName->GetTextLength() + 1);
		m_pNewEnemyModelName->GetText(buf.data(), buf.size() * sizeof(wchar_t));
		Q_StripPrecedingAndTrailingWhitespaceW(buf.data());
		int len = Q_wcslen(buf.data());

		if (len != 0)
		{
			KeyValuesAD kv((std::string("Item") + std::to_string(m_iNewItemIdx)).c_str());
			kv->SetWString("ModelName", buf.data());
			m_pEnemyModels->AddItem(kv, 0, false, false);
			m_pNewEnemyModelName->SetText(L"");
			m_iNewItemIdx++;
		}
	}
	else if (!Q_stricmp(cmd, "RemoveEnemyModel"))
	{
		int numSelected = m_pEnemyModels->GetSelectedItemsCount();

		if (numSelected != 0)
		{
			std::vector<int> itemsToRemove(numSelected);

			for (int i = 0; i < numSelected; i++)
			{
				itemsToRemove[i] = m_pEnemyModels->GetSelectedItem(i);
			}

			m_pEnemyModels->ClearSelectedItems();

			for (int i = 0; i < numSelected; i++)
			{
				m_pEnemyModels->RemoveItem(itemsToRemove[i]);
			}
		}
	}
	else if (!Q_stricmp(cmd, "RemoveAllEnemyModels"))
	{
		m_pEnemyModels->RemoveAll();
	}
	else
	{
		BaseClass::OnCommand(cmd);
	}
}

void CModelSubOptions::OnResetData()
{
	ParseEnemyModels();
	m_pTeamModel->ResetData();
	m_pEnemyColors->ResetData();
	m_pTeamColors->ResetData();
	m_pHideCorpses->ResetData();
	m_pLeftHand->ResetData();
	m_pAngledBob->ResetData();
	m_pNoShells->ResetData();
	m_pNoViewModel->ResetData();
}

void CModelSubOptions::OnApplyChanges()
{
	ApplyEnemyModels();
	m_pTeamModel->ApplyChanges();
	m_pEnemyColors->ApplyChanges();
	m_pTeamColors->ApplyChanges();
	m_pHideCorpses->ApplyChanges();
	m_pLeftHand->ApplyChanges();
	m_pAngledBob->ApplyChanges();
	m_pNoShells->ApplyChanges();
	m_pNoViewModel->ApplyChanges();
}

void CModelSubOptions::ParseEnemyModels()
{
	m_pEnemyModels->RemoveAll();

	char buffer[MAX_TEAM_NAME];
	char *buffer_end = buffer + sizeof(buffer) - 1;

	const char *src = cl_forceenemymodels.GetString();
	char *dst = buffer;
	int itemIdx = 0;
	while (*src != 0)
	{
		while (*src != ';' && *src != 0)
		{
			if (dst < buffer_end)
			{
				*dst = *src;
				dst++;
			}
			src++;
		}
		*dst = 0;
		dst = buffer;
		if (*src == ';')
			src++;
		if (buffer[0] == 0)
			continue;

		// Add the model to the list
		KeyValuesAD kv((std::string("Item") + std::to_string(itemIdx)).c_str());
		kv->SetString("ModelName", buffer);
		m_pEnemyModels->AddItem(kv, 0, false, false);
		itemIdx++;
	}
}

void CModelSubOptions::ApplyEnemyModels()
{
	std::string value;
	int items = m_pEnemyModels->GetItemCount();

	for (int i = 0; i < items; i++)
	{
		int item = m_pEnemyModels->GetItemIDFromRow(i);
		KeyValues *kv = m_pEnemyModels->GetItem(item);
		value.append(kv->GetString("ModelName"));
		value.push_back(';');
	}

	// Erase last semicolon
	if (!value.empty())
		value.erase(value.size() - 1);

	cl_forceenemymodels.SetValue(value.c_str());
}
