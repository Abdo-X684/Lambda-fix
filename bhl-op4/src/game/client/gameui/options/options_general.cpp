#include <vgui_controls/Label.h>
#include <vgui_controls/Slider.h>
#include <vgui_controls/ComboBox.h>
#include <KeyValues.h>
#include "client_vgui.h"
#include "client_steam_context.h"
#include "cvar_text_entry.h"
#include "cvar_check_button.h"
#include "cvar_combo_box.h"
#include "options_general.h"
#include "hud.h"
#include "cl_util.h"
#include "engine_patches.h"
#include "sdl_rt.h"

extern ConVar m_input;

CGeneralSubOptions::CGeneralSubOptions(vgui2::Panel *parent)
    : BaseClass(parent, "GeneralSubOptions")
{
	SetSize(100, 100); // Silence "parent not sized yet" warning

	m_pFovLabel = new vgui2::Label(this, "FovLabel", "#BHL_AdvOptions_General_FOV");
	m_pFovValue = new CCvarTextEntry(this, "FovValue", "default_fov", CCvarTextEntry::CvarType::Float);
	m_pFovSlider = new vgui2::Slider(this, "FovSlider");
	m_pFovSlider->SetRange(90, 150);
	m_iAutoFovShown = default_fov.GetInt() <= 0 ? GetEffectiveDefaultFov() : 0;
	if (m_iAutoFovShown)
		m_pFovValue->SetValue((float)m_iAutoFovShown);
	m_pFovSlider->SetValue(m_pFovValue->GetFloat());
	m_pFovSlider->AddActionSignalTarget(this);

	m_pRawInputLabel = new vgui2::Label(this, "RawInputLabel", "#BHL_AdvOptions_General_Input");
	m_pInputMethodBox = new vgui2::ComboBox(this, "InputMethodBox", 3, false);
	m_InputMethodItems[0] = m_pInputMethodBox->AddItem("#BHL_AdvOptions_General_InputWin", new KeyValues("Item", "value", 0));
	m_InputMethodItems[1] = m_pInputMethodBox->AddItem(GetItemText("BHL_AdvOptions_General_InputDX", IsWindows()), new KeyValues("Item", "value", 1));
	m_InputMethodItems[2] = m_pInputMethodBox->AddItem(GetItemText("BHL_AdvOptions_General_InputSDL", !IsWindows()), new KeyValues("Item", "value", 2));


	m_pAutoJump = new CCvarCheckButton(this, "AutoJump", "#BHL_AdvOptions_General_AutoJump", "cl_autojump");

	m_pNightVisionOverlay = new CCvarCheckButton(this, "NightVisionOverlay", "night vision green overlay", "cl_op4_nightvision_overlay");
	m_pObjectBoost = new CCvarCheckButton(this, "ObjectBoost", "#BHL_AdvOptions_General_ObjectBoost", "cl_object_boost");
	m_pShowMapTriggers = new CCvarCheckButton(this, "ShowMapTriggers", "#BHL_AdvOptions_General_ShowMapTriggers", "cl_show_triggers");

	m_pBhopCapLabel = new vgui2::Label(this, "BhopCapLabel", "#BHL_AdvOptions_General_BhopCap");
	m_pBhopCapBox = new CCVarComboBox(this, "BhopCapBox", "cl_bhopcap");
	m_pBhopCapBox->AddItem("#BHL_AdvOptions_General_BhopCapAuto", "2");
	m_pBhopCapBox->AddItem("#BHL_AdvOptions_General_BhopCapOn", "1");
	m_pBhopCapBox->AddItem("#BHL_AdvOptions_General_BhopCapOff", "0");

	LoadControlSettings(VGUI2_ROOT_DIR "resource/options/GeneralSubOptions.res");

	// Disable unsupported input methods
	m_pInputMethodBox->SetItemEnabled(m_InputMethodItems[0], IsWindows()); // WindowsCursor
	m_pInputMethodBox->SetItemEnabled(m_InputMethodItems[1], IsWindows()); // DirectInput
	m_pInputMethodBox->SetItemEnabled(m_InputMethodItems[2], GetSDL()->IsGood()); // RawInput
}

void CGeneralSubOptions::PerformLayout()
{
	BaseClass::PerformLayout();
}

void CGeneralSubOptions::OnResetData()
{
	m_pFovValue->ResetData();
	m_iAutoFovShown = default_fov.GetInt() <= 0 ? GetEffectiveDefaultFov() : 0;
	if (m_iAutoFovShown)
		m_pFovValue->SetValue((float)m_iAutoFovShown);
	m_pFovSlider->SetValue(m_pFovValue->GetFloat(), false);
	m_pInputMethodBox->ActivateItem(m_InputMethodItems[clamp(m_input.GetInt(), 0, 2)]);

	m_pAutoJump->ResetData();
	m_pNightVisionOverlay->ResetData();
	m_pObjectBoost->ResetData();
	m_pShowMapTriggers->ResetData();
	m_pBhopCapBox->ResetData();
}

void CGeneralSubOptions::OnApplyChanges()
{
	// Do not replace automatic mode just by opening and applying the page.
	if (!m_iAutoFovShown || m_pFovValue->GetFloat() != m_iAutoFovShown)
		m_pFovValue->ApplyChanges();

	m_pAutoJump->ApplyChanges();
	m_pNightVisionOverlay->ApplyChanges();
	m_pObjectBoost->ApplyChanges();
	m_pShowMapTriggers->ApplyChanges();
	m_pBhopCapBox->ApplyChanges();

	for (int i = 0; i <= 2; i++)
	{
		if (m_pInputMethodBox->GetActiveItem() == m_InputMethodItems[i])
		{
			m_input.SetValue(i);
			break;
		}
	}
}

void CGeneralSubOptions::OnSliderMoved(KeyValues *kv)
{
	void *pPanel = kv->GetPtr("panel");
	if (pPanel == m_pFovSlider)
	{
		float val = kv->GetFloat("position");
		m_pFovValue->SetValue(val);
	}
}

void CGeneralSubOptions::OnCvarTextChanged(KeyValues *kv)
{
	void *pPanel = kv->GetPtr("panel");
	if (pPanel == m_pFovValue)
	{
		float val = kv->GetFloat("value");
		m_pFovSlider->SetValue(val, false);
	}
}

const wchar_t *CGeneralSubOptions::GetItemText(const char *token, bool isRecommended)
{
	const wchar_t *text = g_pVGuiLocalize->Find(token);
	if (!text)
		text = Q_stristr(token, "InputSDL") ? L"Raw Input" : L"DirectInput";

	if (!isRecommended)
		return text;

	static wchar_t wbuf[256];
	const wchar_t *rec = g_pVGuiLocalize->Find("BHL_AdvOptions_General_InputRec");
	if (!rec)
		rec = L"(recommended)";
	V_snwprintf(wbuf, std::size(wbuf), L"%ls %ls", text, rec);
	return wbuf;
}
