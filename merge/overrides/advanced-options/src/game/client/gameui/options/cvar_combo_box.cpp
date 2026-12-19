#include <cstdlib>
#include <tier1/KeyValues.h>
#include "gameui/options/cvar_combo_box.h"
#include "hud.h"

CCVarComboBox::CCVarComboBox(vgui2::Panel *parent, const char *panelName, const char *cvarName)
    : BaseClass(parent, panelName, 0, false)
{
	m_pCvar = gEngfuncs.pfnGetCvarPointer(cvarName);
	if (!m_pCvar)
	{
		Msg("%s [CCVarComboBox]: cvar '%s' not found.\n", panelName, cvarName);
	}
}

int CCVarComboBox::AddItem(const char *itemText, const char *cvarValue)
{
	int id = BaseClass::AddItem(itemText, new KeyValues("Item", "value", cvarValue));
	SetNumberOfEditLines(GetMenu()->GetItemCount());
	return id;
}

void CCVarComboBox::ResetData()
{
	if (!m_pCvar)
		return;

	// Keep the control deterministic if a config contains an unsupported value.
	// The first item is each option's safe/default choice (e.g. HUD scale Auto).
	vgui2::Menu *pMenu = GetMenu();
	const int itemCount = pMenu->GetItemCount();
	if (itemCount <= 0)
		return;

	int selectedItem = 0;
	const int currentValue = std::atoi(m_pCvar->string);
	for (int i = 0; i < itemCount; i++)
	{
		KeyValues *pUserData = pMenu->GetItemUserData(i);
		if (pUserData && std::atoi(pUserData->GetString("value", "")) == currentValue)
		{
			selectedItem = i;
			break;
		}
	}
	ActivateItem(selectedItem);
}

void CCVarComboBox::ApplyChanges()
{
	if (!m_pCvar)
		return;

	KeyValues *pUserData = GetActiveItemUserData();
	if (!pUserData)
		return;

	const char *value = pUserData->GetString("value");
	if (!value || !value[0])
		return;

	char cmd[256];
	snprintf(cmd, sizeof(cmd), "%s \"%s\"", m_pCvar->name, value);
	gEngfuncs.pfnClientCmd(cmd);
}
