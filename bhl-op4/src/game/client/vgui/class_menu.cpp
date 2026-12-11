#include <vgui_controls/Button.h>
#include <keydefs.h>
#include <cstdio>
#include <cstdlib>
#include "class_menu.h"
#include "client_vgui.h"
#include "client_viewport.h"
#include "cl_util.h"

namespace
{
constexpr const char *CHARACTER_LABELS[2][7] = {
	{
		"#BHL_CTF_Character_Barney",
		"#BHL_CTF_Character_Cleansuit",
		"#BHL_CTF_Character_Gina",
		"#BHL_CTF_Character_Gordon",
		"#BHL_CTF_Character_Otis",
		"#BHL_CTF_Character_Scientist",
		"#BHL_CTF_Character_Random_BM",
	},
	{
		"#BHL_CTF_Character_SquadLeader",
		"#BHL_CTF_Character_DrillSgt",
		"#BHL_CTF_Character_Grunt",
		"#BHL_CTF_Character_Recruit",
		"#BHL_CTF_Character_Adrian",
		"#BHL_CTF_Character_Tower",
		"#BHL_CTF_Character_Random_OF",
	},
};
}

CClassMenu::CClassMenu()
	: BaseClass(nullptr, "CTFClassMenu")
{
	SetTitle("#BHL_CTF_SelectCharacter", true);
	SetMoveable(false);
	SetSizeable(false);
	SetCloseButtonVisible(false);
	SetProportional(true);
	SetSize(380, 350);
	SetKeyBoardInputEnabled(true);

	for (int i = 0; i < 7; ++i)
	{
		char name[32];
		char command[32];
		snprintf(name, sizeof(name), "CharacterButton_%d", i + 1);
		snprintf(command, sizeof(command), "SelectCharacter%d", i + 1);
		m_pCharacterButtons[i] = new vgui2::Button(this, name, "", this, command);
		m_pCharacterButtons[i]->SetPos(20, 34 + i * 36);
		m_pCharacterButtons[i]->SetSize(340, 30);
	}

	m_pCancelButton = new vgui2::Button(this, "CancelButton", "#BHL_TeamMenu_Cancel", this, "Cancel");
	m_pCancelButton->SetPos(20, 292);
	m_pCancelButton->SetSize(340, 30);
	SetVisible(false);
}

void CClassMenu::Activate(int teamNumber)
{
	if (teamNumber < 1 || teamNumber > 2)
	{
		gEngfuncs.pfnServerCmd("cancelmenu");
		ShowPanel(false);
		return;
	}

	m_iTeamNumber = teamNumber;
	for (int i = 0; i < 7; ++i)
		m_pCharacterButtons[i]->SetText(CHARACTER_LABELS[teamNumber - 1][i]);

	MoveToCenterOfScreen();
	ShowPanel(true);
	MakePopup();
}

void CClassMenu::OnCommand(const char *command)
{
	if (!V_stricmp(command, "Cancel"))
	{
		gEngfuncs.pfnServerCmd("cancelmenu");
		ShowPanel(false);
		return;
	}

	if (!V_strnicmp(command, "SelectCharacter", 15))
	{
		SelectCharacter(atoi(command + 15));
		return;
	}

	BaseClass::OnCommand(command);
}

void CClassMenu::OnKeyCodeTyped(vgui2::KeyCode code)
{
	if (code >= vgui2::KEY_1 && code <= vgui2::KEY_7)
	{
		SelectCharacter(code - vgui2::KEY_0);
		return;
	}

	if (code == vgui2::KEY_ESCAPE)
	{
		OnCommand("Cancel");
		return;
	}

	BaseClass::OnKeyCodeTyped(code);
}

void CClassMenu::SelectCharacter(int character)
{
	if (character < 1 || character > 7 || m_iTeamNumber < 1 || m_iTeamNumber > 2)
		return;

	char command[32];
	snprintf(command, sizeof(command), "selectchar %d", character);
	gEngfuncs.pfnServerCmd(command);
	ShowPanel(false);
}

const char *CClassMenu::GetName()
{
	return "CTFClassMenu";
}

void CClassMenu::Reset()
{
	m_iTeamNumber = 0;
	ShowPanel(false);
}

void CClassMenu::ShowPanel(bool state)
{
	SetVisible(state);
}

vgui2::VPANEL CClassMenu::GetVPanel()
{
	return BaseClass::GetVPanel();
}

bool CClassMenu::IsVisible()
{
	return BaseClass::IsVisible();
}

void CClassMenu::SetParent(vgui2::VPANEL parent)
{
	BaseClass::SetParent(parent);
}
