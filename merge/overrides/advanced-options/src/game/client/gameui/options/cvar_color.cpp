#include <KeyValues.h>
#include <vgui/ILocalize.h>
#include <vgui_controls/Button.h>
#include "cvar_color.h"
#include "hud.h"
#include "cl_util.h"
#include "gameui/gameui_viewport.h"

CCvarColor::CCvarColor(vgui2::Panel *parent, const char *panelName, const char *cvarName, const char *cvarTitle)
    : vgui2::EditablePanel(parent, panelName),
      m_pszColorTitle(cvarTitle)
{
	SetSize(128, 24);
	m_pPreview = new vgui2::Panel(this, "ColorPreview");
	m_pBtn = new vgui2::Button(this, "PickColorBtn", "#BHL_PickColor", this, "pickcolor");

	if (cvarName)
	{
		m_pCvar = gEngfuncs.pfnGetCvarPointer(cvarName);
		if (!m_pCvar)
		{
			Msg("%s [CCvarColor]: cvar '%s' not found.\n", panelName, cvarName);
		}
		ResetData();
	}
}

void CCvarColor::ApplySchemeSettings(vgui2::IScheme *pScheme)
{
	BaseClass::ApplySchemeSettings(pScheme);
	int constexpr TALL = 24;
	SetSize(128, TALL);
	m_pPreview->SetBounds(0, 0, 48, TALL);
	m_pPreview->SetPaintBackgroundEnabled(true);
	m_pPreview->SetBgColor(m_NewColor);
	m_pPreview->SetBorder(pScheme->GetBorder("DepressedBorder"));
	// The parent is only 128px wide. Set the button's size as well as its
	// position; the VGUI default button width otherwise overflows and is
	// clipped by the parent, truncating the visible color control.
	m_pBtn->SetBounds(52, 0, GetWide() - 52, TALL);
}

void CCvarColor::OnThink()
{
	BaseClass::OnThink();

	if (!m_pPreview)
		return;

	Color preview = m_NewColor;
	if (CGameUIViewport *viewport = CGameUIViewport::Get())
	{
		Color liveColor;
		if (viewport->GetActiveColorPickerColor(this, liveColor))
			preview = liveColor;
	}
	m_pPreview->SetBgColor(preview);
}

void CCvarColor::OnCommand(const char *pCmd)
{
	if (!strcmp(pCmd, "pickcolor"))
	{
		if (CGameUIViewport *viewport = CGameUIViewport::Get())
			viewport->OpenColorPicker(this, m_pszColorTitle, m_NewColor.GetRawColor());
	}
}

void CCvarColor::ResetData()
{
	if (m_pCvar)
	{
		Color rgba;
		if (ParseColor(m_pCvar->string, rgba))
		{
			SetInitialColor(rgba);
		}
	}
}

void CCvarColor::ApplyChanges()
{
	if (m_pCvar)
	{
		char buf[128];
		snprintf(buf, sizeof(buf), "%s \"%d %d %d\"", m_pCvar->name, m_NewColor.r(), m_NewColor.g(), m_NewColor.b());
		gEngfuncs.pfnClientCmd(buf);
		SetInitialColor(m_NewColor);
	}
}

void CCvarColor::SetInitialColor(Color c)
{
	m_NewColor = c;
	m_pPreview->SetBgColor(m_NewColor);
}

void CCvarColor::SetPickedColor(int rawColor)
{
	m_NewColor.SetRawColor(rawColor);
	m_pPreview->SetBgColor(m_NewColor);

	KeyValues *kv = new KeyValues("ColorPicked");
	kv->SetPtr("panel", this);
	kv->SetInt("color", rawColor);
	PostActionSignal(kv);
}

Color CCvarColor::GetSelectedColor()
{
	return m_NewColor;
}
