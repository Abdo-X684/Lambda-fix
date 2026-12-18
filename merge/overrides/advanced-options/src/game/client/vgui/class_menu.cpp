#include <vgui_controls/Button.h>
#include <vgui_controls/Panel.h>
#include <keydefs.h>
#include "class_menu.h"
#include "client_vgui.h"
#include "client_viewport.h"
#include "cl_util.h"
#include "vgui/tga_image.h"

namespace
{
class CPortraitPanel : public vgui2::Panel
{
	DECLARE_CLASS_SIMPLE(CPortraitPanel, vgui2::Panel);

public:
	CPortraitPanel(vgui2::Panel *parent, const char *name)
	    : BaseClass(parent, name)
	{
		SetPaintBackgroundEnabled(true);
		SetPaintBorderEnabled(false);
		SetBgColor(Color(0, 0, 0, 0));
		SetMouseInputEnabled(false);
	}

	void SetPortrait(CTGAImage *image)
	{
		m_pImage = image;
		Repaint();
	}

protected:
	void PaintBackground() override
	{
		BaseClass::PaintBackground();
		if (!m_pImage)
			return;

		// Draw through the same TGA IImage path used by the working HUD icons;
		// this avoids ImagePanel's separate scaling/texture path for portraits.
		m_pImage->SetPos(0, 0);
		m_pImage->SetSize(GetWide(), GetTall());
		m_pImage->SetColor(Color(255, 255, 255, 255));
		m_pImage->Paint();
	}

private:
	CTGAImage *m_pImage = nullptr;
};

constexpr const char *CHARACTER_PORTRAITS[2][7] = {
	{
		VGUI2_ROOT_DIR "gfx/ctf/bm_barney.tga",
		VGUI2_ROOT_DIR "gfx/ctf/bm_cleansuit.tga",
		VGUI2_ROOT_DIR "gfx/ctf/bm_gina.tga",
		VGUI2_ROOT_DIR "gfx/ctf/bm_gordon.tga",
		VGUI2_ROOT_DIR "gfx/ctf/bm_otis.tga",
		VGUI2_ROOT_DIR "gfx/ctf/bm_scientist.tga",
		VGUI2_ROOT_DIR "gfx/ctf/bm_random.tga",
	},
	{
		VGUI2_ROOT_DIR "gfx/ctf/of_squadleader.tga",
		VGUI2_ROOT_DIR "gfx/ctf/of_drillsgt.tga",
		VGUI2_ROOT_DIR "gfx/ctf/of_grunt.tga",
		VGUI2_ROOT_DIR "gfx/ctf/of_recruit.tga",
		VGUI2_ROOT_DIR "gfx/ctf/of_adrian.tga",
		VGUI2_ROOT_DIR "gfx/ctf/of_tower.tga",
		VGUI2_ROOT_DIR "gfx/ctf/of_random.tga",
	},
};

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
	SetSize(430, 370);
	SetPaintBackgroundEnabled(true);
	SetBgColor(Color(0, 0, 0, 220));
	SetKeyBoardInputEnabled(true);

	for (int i = 0; i < 7; ++i)
	{
		char name[32];
		char command[32];
		snprintf(name, sizeof(name), "CharacterButton_%d", i + 1);
		snprintf(command, sizeof(command), "SelectCharacter%d", i + 1);
		const int rowY = 34 + i * 40;
		m_pPortraitPanels[i] = new CPortraitPanel(this, "CharacterPortrait");
		m_pPortraitPanels[i]->SetBounds(20, rowY, 42, 42);
		m_pCharacterButtons[i] = new vgui2::Button(this, name, "", this, command);
		m_pCharacterButtons[i]->SetPos(70, rowY + 2);
		m_pCharacterButtons[i]->SetSize(338, 38);
		m_pCharacterButtons[i]->SetDefaultColor(Color(143, 143, 54, 255), Color(0, 0, 0, 0));
		m_pCharacterButtons[i]->SetArmedColor(Color(194, 202, 54, 255), Color(143, 143, 54, 125));
		m_pCharacterButtons[i]->SetDepressedColor(Color(194, 202, 54, 255), Color(143, 143, 54, 180));

	}

	m_pCancelButton = new vgui2::Button(this, "CancelButton", "#BHL_TeamMenu_Cancel", this, "Cancel");
	m_pCancelButton->SetPos(20, 324);
	m_pCancelButton->SetSize(388, 30);
	m_pCancelButton->SetDefaultColor(Color(143, 143, 54, 255), Color(0, 0, 0, 0));
	m_pCancelButton->SetArmedColor(Color(194, 202, 54, 255), Color(143, 143, 54, 125));
	m_pCancelButton->SetDepressedColor(Color(194, 202, 54, 255), Color(143, 143, 54, 180));
	SetVisible(false);
}

CClassMenu::~CClassMenu()
{
	for (vgui2::Panel *panel : m_pPortraitPanels)
		if (panel)
			static_cast<CPortraitPanel *>(panel)->SetPortrait(nullptr);
	for (auto &team : m_pPortraits)
		for (CTGAImage *image : team)
			delete image;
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
	const int teamIndex = teamNumber - 1;
	for (int i = 0; i < 7; ++i)
	{
		m_pCharacterButtons[i]->SetText(CHARACTER_LABELS[teamIndex][i]);
		static_cast<CPortraitPanel *>(m_pPortraitPanels[i])->SetPortrait(nullptr);
		delete m_pPortraits[teamIndex][i];
		m_pPortraits[teamIndex][i] = nullptr;
	}

	MoveToCenterOfScreen();
	ShowPanel(true);
	MakePopup();

	// Load portraits only once the CTF popup is active. The addon search paths
	// may not be mounted when the viewport constructs its panels at startup.
	for (int i = 0; i < 7; ++i)
	{
		m_pPortraits[teamIndex][i] = new CTGAImage(CHARACTER_PORTRAITS[teamIndex][i]);
		m_pPortraits[teamIndex][i]->SetSize(42, 42);
		m_pPortraits[teamIndex][i]->SetColor(Color(255, 255, 255, 255));
		static_cast<CPortraitPanel *>(m_pPortraitPanels[i])->SetPortrait(m_pPortraits[teamIndex][i]);
	}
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
