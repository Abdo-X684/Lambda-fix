#include <FileSystem.h>
#include <vgui/ILocalize.h>
#include <vgui/IScheme.h>
#include <vgui/ISurface.h>
#include <vgui_controls/Button.h>
#include <vgui_controls/Label.h>
#include <vgui_controls/RichText.h>
#include <vgui_controls/Panel.h>
#include <keydefs.h>
#include <tier1/strtools.h>

#include "class_menu.h"
#include "client_vgui.h"
#include "client_viewport.h"
#include "cl_util.h"
#include "vgui/tga_image.h"

namespace
{
constexpr int CharacterCount = 7;
constexpr int ReferenceWidth = 640;
constexpr int ReferenceHeight = 480;
const Color Op4Gold(255, 170, 0, 255);
const Color Op4ButtonBorder(178, 119, 0, 255);
const Color Op4ButtonFill(160, 104, 15, 165);
const Color Op4Green(0, 112, 0, 255);

// OP4's sCTFClassSelection names are also the basenames of its class-art TGAs
// and classes/short_<name>.txt briefing files.
constexpr const char *CHARACTER_ASSETS[2][CharacterCount] = {
	{"Barney", "Cleansuit", "Gina", "Gordon", "Otis", "Scientist", "Civ_Random"},
	{"SquadLeader", "DrillSgt", "Grunt", "Recruit", "Adrian", "Tower", "Op4_Random"},
};

constexpr const char *CHARACTER_LABELS[2][CharacterCount] = {
	{
		"BHL_CTF_Character_Barney",
		"BHL_CTF_Character_Cleansuit",
		"BHL_CTF_Character_Gina",
		"BHL_CTF_Character_Gordon",
		"BHL_CTF_Character_Otis",
		"BHL_CTF_Character_Scientist",
		"BHL_CTF_Character_Random_BM",
	},
	{
		"BHL_CTF_Character_SquadLeader",
		"BHL_CTF_Character_DrillSgt",
		"BHL_CTF_Character_Grunt",
		"BHL_CTF_Character_Recruit",
		"BHL_CTF_Character_Adrian",
		"BHL_CTF_Character_Tower",
		"BHL_CTF_Character_Random_OF",
	},
};

constexpr const char *CHARACTER_TITLES[2][CharacterCount] = {
	{
		"BHL_CTF_ClassTitle_Barney",
		"BHL_CTF_ClassTitle_Cleansuit",
		"BHL_CTF_ClassTitle_Gina",
		"BHL_CTF_ClassTitle_Gordon",
		"BHL_CTF_ClassTitle_Otis",
		"BHL_CTF_ClassTitle_Scientist",
		"BHL_CTF_ClassTitle_Random_BM",
	},
	{
		"BHL_CTF_ClassTitle_SquadLeader",
		"BHL_CTF_ClassTitle_DrillSgt",
		"BHL_CTF_ClassTitle_Grunt",
		"BHL_CTF_ClassTitle_Recruit",
		"BHL_CTF_ClassTitle_Adrian",
		"BHL_CTF_ClassTitle_Tower",
		"BHL_CTF_ClassTitle_Random_OF",
	},
};

constexpr const wchar_t *CHARACTER_FALLBACK_NAMES[2][CharacterCount] = {
	{L"Barney", L"Cleansuit Sci.", L"Gina", L"Dr. Freeman", L"Otis", L"Walter", L"Random"},
	{L"Squad Leader", L"Drill Sergeant", L"Grunt", L"Recruit", L"Adrian Shephard", L"Tower", L"Random"},
};

constexpr const wchar_t *RANDOM_CHARACTER_DESCRIPTION =
	L"Randomly pick a player character model from the available choices.";

int ScaleX(int value, int wide)
{
	return value * wide / ReferenceWidth;
}

int ScaleY(int value, int tall)
{
	return value * tall / ReferenceHeight;
}

bool ReadTgaDimensions(const char *path, int &wide, int &tall)
{
	if (!g_pFullFileSystem || !g_pFullFileSystem->FileExists(path))
		return false;

	FileHandle_t file = g_pFullFileSystem->Open(path, "rb");
	if (!file)
		return false;

	unsigned char header[18]{};
	const int bytesRead = g_pFullFileSystem->Read(header, sizeof(header), file);
	g_pFullFileSystem->Close(file);
	if (bytesRead < static_cast<int>(sizeof(header)))
		return false;

	wide = header[12] | (header[13] << 8);
	tall = header[14] | (header[15] << 8);
	return wide > 0 && tall > 0;
}

const wchar_t *FindLocalized(const char *token)
{
	return g_pVGuiLocalize ? g_pVGuiLocalize->Find(token) : nullptr;
}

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

	void SetPortrait(CTGAImage *image, int sourceWide, int sourceTall)
	{
		m_pImage = image;
		m_iSourceWide = sourceWide;
		m_iSourceTall = sourceTall;
		Repaint();
	}

protected:
	void PaintBackground() override
	{
		BaseClass::PaintBackground();
		if (!m_pImage)
			return;

		if (m_iSourceWide <= 0 || m_iSourceTall <= 0)
			return;

		const float scaleX = static_cast<float>(GetWide()) / ScaleX(150, 640);
		const float scaleY = static_cast<float>(GetTall()) / ScaleY(312, 480);
		const int imageWide = static_cast<int>(m_iSourceWide * scaleX);
		const int imageTall = static_cast<int>(m_iSourceTall * scaleY);

		// OP4 kept portrait art at its native proportions and centered it in a
		// 150-pixel column instead of stretching it to fill the detail window.
		m_pImage->SetPos((GetWide() - imageWide) / 2, ScaleY(10, 480));
		m_pImage->SetSize(imageWide, imageTall);
		m_pImage->SetColor(Color(255, 255, 255, 255));
		m_pImage->Paint();
	}

private:
	CTGAImage *m_pImage = nullptr;
	int m_iSourceWide = 0;
	int m_iSourceTall = 0;
};

class CClassMenuButton : public vgui2::Button
{
	DECLARE_CLASS_SIMPLE(CClassMenuButton, vgui2::Button);

public:
	CClassMenuButton(CClassMenu *owner, int character, vgui2::Panel *parent,
	                 const char *name, vgui2::Panel *actionTarget, const char *command)
	    : BaseClass(parent, name, "", actionTarget, command)
	    , m_pOwner(owner)
	    , m_iCharacter(character)
	{
		SetDefaultColor(Op4Gold, Color(0, 0, 0, 0));
		SetArmedColor(Color(255, 255, 255, 255), Color(0, 0, 0, 0));
		SetDepressedColor(Color(255, 255, 255, 255), Color(0, 0, 0, 0));
		SetContentAlignment(vgui2::Label::a_west);
		SetTextInset(0, 0);
	}

	void OnCursorEntered() override
	{
		BaseClass::OnCursorEntered();
		if (m_pOwner)
			m_pOwner->PreviewCharacter(m_iCharacter);
	}

private:
	CClassMenu *m_pOwner;
	int m_iCharacter;
};

class CClassMenuCancelButton : public vgui2::Button
{
	DECLARE_CLASS_SIMPLE(CClassMenuCancelButton, vgui2::Button);

public:
	CClassMenuCancelButton(CClassMenu *owner, vgui2::Panel *parent, const char *name,
	                       vgui2::Panel *actionTarget, const char *command)
	    : BaseClass(parent, name, "", actionTarget, command)
	    , m_pOwner(owner)
	{
	}

	void OnCursorEntered() override
	{
		BaseClass::OnCursorEntered();
		if (m_pOwner)
			m_pOwner->Repaint();
	}

	void OnCursorExited() override
	{
		BaseClass::OnCursorExited();
		if (m_pOwner)
			m_pOwner->Repaint();
	}

private:
	CClassMenu *m_pOwner;
};
}

CClassMenu::CClassMenu()
    : BaseClass(nullptr, "CTFClassMenu")
{
	SetScheme("ClientScheme");
	SetProportional(false);
	SetPaintBackgroundEnabled(true);
	SetPaintBorderEnabled(false);
	SetBgColor(Color(0, 0, 0, 0));
	SetKeyBoardInputEnabled(true);
	SetMouseInputEnabled(true);

	m_pTitleLabel = new vgui2::Label(this, "ClassMenuTitle", "#BHL_CTF_SelectCharacter");
	m_pTitleLabel->SetFgColor(Op4Gold);
	m_pTitleLabel->SetPaintBackgroundEnabled(false);

	for (int i = 0; i < CharacterCount; ++i)
	{
		char name[32];
		char command[32];
		V_snprintf(name, sizeof(name), "CharacterButton_%d", i + 1);
		V_snprintf(command, sizeof(command), "SelectCharacter%d", i + 1);
		m_pCharacterButtons[i] = new CClassMenuButton(this, i, this, name, this, command);
	}

	m_pCancelButton = new CClassMenuCancelButton(this, this, "CancelButton", this, "Cancel");
	m_pCancelButton->SetText("#BHL_CTF_Cancel");
	m_pCancelButton->SetDefaultColor(Op4Gold, Color(0, 0, 0, 0));
	m_pCancelButton->SetArmedColor(Color(255, 255, 255, 255), Color(0, 0, 0, 0));
	m_pCancelButton->SetDepressedColor(Color(255, 255, 255, 255), Color(0, 0, 0, 0));
	m_pCancelButton->SetContentAlignment(vgui2::Label::a_west);
	m_pCancelButton->SetTextInset(ScaleX(20, 640), 0);

	m_pPreviewImagePanel = new CPortraitPanel(this, "CharacterPreviewImage");
	m_pCharacterTitle = new vgui2::Label(this, "CharacterPreviewTitle", "");
	m_pCharacterTitle->SetFgColor(Op4Gold);
	m_pCharacterTitle->SetPaintBackgroundEnabled(false);

	m_pDescription = new vgui2::RichText(this, "CharacterDescription");
	m_pDescription->SetPaintBackgroundEnabled(false);
	m_pDescription->SetPaintBorderEnabled(false);
	m_pDescription->SetVerticalScrollbar(false);
	m_pDescription->SetUnusedScrollbarInvisible(true);
	m_pDescription->SetMouseInputEnabled(false);
	m_pDescription->SetFgColor(Op4Gold);

	if (vgui2::scheme())
	{
		vgui2::IScheme *scheme = vgui2::scheme()->GetIScheme(GetScheme());
		if (scheme)
			ApplySchemeSettings(scheme);
	}

	SetVisible(false);
}

void CClassMenu::ApplySchemeSettings(vgui2::IScheme *scheme)
{
	BaseClass::ApplySchemeSettings(scheme);
	if (!scheme)
		return;

	// Use the guaranteed base scheme font rather than optional themed aliases.
	// The old OP4 aliases can fail to resolve on some installed font sets; VGUI
	// then keeps an invalid HFont and silently paints every label as blank.
	const vgui2::HFont readableFont = scheme->GetFont("Default");
	if (m_pTitleLabel)
		m_pTitleLabel->SetFont(readableFont);
	for (int i = 0; i < CharacterCount; ++i)
	{
		if (m_pCharacterButtons[i])
			m_pCharacterButtons[i]->SetFont(readableFont);
	}
	if (m_pCancelButton)
		m_pCancelButton->SetFont(readableFont);
	if (m_pCharacterTitle)
		m_pCharacterTitle->SetFont(readableFont);
	if (m_pDescription)
		m_pDescription->SetFont(readableFont);
}

CClassMenu::~CClassMenu()
{
	if (m_pPreviewImagePanel)
		static_cast<CPortraitPanel *>(m_pPreviewImagePanel)->SetPortrait(nullptr, 0, 0);
	delete m_pPreviewImage;
}

void CClassMenu::Activate(int teamNumber)
{
	// VGUIMenu can arrive before SetMenuTeam during HUD startup. Do not reject
	// the panel because the local team cache is still unset; the reliable
	// SetMenuTeam message will refresh the team-specific labels when it arrives.
	const bool hasAuthoritativeTeam = teamNumber >= 1 && teamNumber <= 2;
	m_iTeamNumber = hasAuthoritativeTeam ? teamNumber : 0;

	if (hasAuthoritativeTeam)
	{
		UpdateCharacterLabels();
		PreviewCharacter(0);
	}
	else
	{
		// Never display labels or artwork left over from a previous team.
		m_iPreviewCharacter = 0;
		for (int i = 0; i < CharacterCount; ++i)
		{
			m_pCharacterButtons[i]->SetText(L"");
			m_pCharacterButtons[i]->SetArmed(false);
		}
		m_pCharacterTitle->SetText(L"");
		delete m_pPreviewImage;
		m_pPreviewImage = nullptr;
		if (m_pPreviewImagePanel)
			static_cast<CPortraitPanel *>(m_pPreviewImagePanel)->SetPortrait(nullptr, 0, 0);
	}

	// The viewport starts at a 10x10 sentinel size and expands on its first
	// think. A join response can arrive before then; don't mistake that
	// placeholder for the real screen or the class menu becomes effectively
	// invisible at 10x10. Prefer the sized parent, with engine screen metrics
	// as the startup fallback.
	int wide = ScreenWidth;
	int tall = ScreenHeight;
	if (GetParent())
	{
		int parentWide = 0;
		int parentTall = 0;
		GetParent()->GetSize(parentWide, parentTall);
		if (parentWide > 10 && parentTall > 10)
		{
			wide = parentWide;
			tall = parentTall;
		}
	}
	if (wide > 0 && tall > 0)
	{
		SetPos(0, 0);
		SetSize(wide, tall);
	}

	InvalidateLayout(true, true);
	ShowPanel(true);
}

bool CClassMenu::SlotInput(int slot)
{
	// The HUD uses zero-based slot indices: slot1 is 0 through slot0 is 9.
	if (!IsVisible() || slot < 0 || slot >= CharacterCount)
		return false;

	SelectCharacter(slot + 1);
	return true;
}

void CClassMenu::UpdateCharacterLabels()
{
	if (m_iTeamNumber < 1 || m_iTeamNumber > 2)
		return;

	const int teamIndex = m_iTeamNumber - 1;
	for (int i = 0; i < CharacterCount; ++i)
	{
		const wchar_t *name = FindLocalized(CHARACTER_LABELS[teamIndex][i]);
		if (!name)
			name = CHARACTER_FALLBACK_NAMES[teamIndex][i];

		wchar_t label[128];
		V_snwprintf(label, 128, L"  %d  %ls", i + 1, name);
		m_pCharacterButtons[i]->SetText(label);
	}
}

void CClassMenu::PreviewCharacter(int character)
{
	if (m_iTeamNumber < 1 || m_iTeamNumber > 2 || character < 0 || character >= CharacterCount)
		return;

	m_iPreviewCharacter = character;
	for (int i = 0; i < CharacterCount; ++i)
		m_pCharacterButtons[i]->SetArmed(i == character);
	LoadCharacterDetails(character);
	Repaint();
}

void CClassMenu::LoadCharacterDetails(int character)
{
	const int teamIndex = m_iTeamNumber - 1;
	const wchar_t *title = FindLocalized(CHARACTER_TITLES[teamIndex][character]);
	if (!title)
		title = CHARACTER_FALLBACK_NAMES[teamIndex][character];
	m_pCharacterTitle->SetText(title);

	delete m_pPreviewImage;
	m_pPreviewImage = nullptr;

	int imageWide = 0;
	int imageTall = 0;
	if (ScreenWidth >= 640)
	{
		char imagePath[3][256];
		V_snprintf(imagePath[0], sizeof(imagePath[0]), "gfx/vgui/640_%s.tga",
		           CHARACTER_ASSETS[teamIndex][character]);
		V_snprintf(imagePath[1], sizeof(imagePath[1]), "gearbox/gfx/vgui/640_%s.tga",
		           CHARACTER_ASSETS[teamIndex][character]);
		V_snprintf(imagePath[2], sizeof(imagePath[2]), "gearbox_addon/gfx/vgui/640_%s.tga",
		           CHARACTER_ASSETS[teamIndex][character]);
		bool loadedImage = false;
		for (const char *candidate : imagePath)
		{
			if (ReadTgaDimensions(candidate, imageWide, imageTall))
			{
				m_pPreviewImage = new CTGAImage(candidate);
				loadedImage = true;
				break;
			}
		}
		if (!loadedImage)
			Warning("OP4 CTF class artwork is missing or invalid in mounted game search paths for %s\n",
			        CHARACTER_ASSETS[teamIndex][character]);
	}
	static_cast<CPortraitPanel *>(m_pPreviewImagePanel)->SetPortrait(m_pPreviewImage, imageWide, imageTall);

	char descriptionPath[3][256];
	V_snprintf(descriptionPath[0], sizeof(descriptionPath[0]), "classes/short_%s.txt",
	           CHARACTER_ASSETS[teamIndex][character]);
	V_snprintf(descriptionPath[1], sizeof(descriptionPath[1]), "gearbox/classes/short_%s.txt",
	           CHARACTER_ASSETS[teamIndex][character]);
	V_snprintf(descriptionPath[2], sizeof(descriptionPath[2]), "gearbox_addon/classes/short_%s.txt",
	           CHARACTER_ASSETS[teamIndex][character]);
	char *description = nullptr;
	for (const char *candidate : descriptionPath)
	{
		description = reinterpret_cast<char *>(gEngfuncs.COM_LoadFile(candidate, 5, nullptr));
		if (description)
			break;
	}
	const wchar_t *fallback = character == 6 ? RANDOM_CHARACTER_DESCRIPTION : L"Select a character to view its description.";
	wchar_t wideDescription[4096];
	if (description && g_pVGuiLocalize)
		g_pVGuiLocalize->ConvertANSIToUnicode(description, wideDescription, sizeof(wideDescription));
	else
		V_wcsncpy(wideDescription, fallback, sizeof(wideDescription));
	m_pDescription->SetText(wideDescription);
	if (description)
		gEngfuncs.COM_FreeFile(description);
}

void CClassMenu::PerformLayout()
{
	BaseClass::PerformLayout();

	int wide = 0;
	int tall = 0;
	GetSize(wide, tall);
	if (wide <= 0 || tall <= 0)
		return;

	m_pTitleLabel->SetBounds(ScaleX(40, wide), ScaleY(32, tall), ScaleX(420, wide), ScaleY(34, tall));

	const int buttonX = ScaleX(40, wide);
	const int firstButtonY = ScaleY(80, tall);
	const int buttonWide = ScaleX(124, wide);
	const int buttonTall = ScaleY(24, tall);
	const int buttonGap = ScaleY(8, tall);
	for (int i = 0; i < CharacterCount; ++i)
		m_pCharacterButtons[i]->SetBounds(buttonX, firstButtonY + i * (buttonTall + buttonGap), buttonWide, buttonTall);

	m_pCancelButton->SetBounds(buttonX, firstButtonY + CharacterCount * (buttonTall + buttonGap), buttonWide, buttonTall);

	const int infoX = ScaleX(176, wide);
	const int infoY = ScaleY(80, tall);
	const int infoWide = ScaleX(424, wide);
	const int infoTall = ScaleY(312, tall);
	const bool showPortrait = ScreenWidth >= 640;
	m_pPreviewImagePanel->SetVisible(showPortrait);
	m_pPreviewImagePanel->SetBounds(infoX, infoY, ScaleX(showPortrait ? 150 : 8, wide), infoTall);
	const int textX = showPortrait ? ScaleX(150, wide) : ScaleX(8, wide);
	m_pCharacterTitle->SetBounds(infoX + textX, infoY + ScaleY(8, tall),
	                             infoWide - textX - ScaleX(5, wide), ScaleY(36, tall));
	m_pDescription->SetBounds(infoX + textX, infoY + ScaleY(80, tall),
	                          infoWide - textX - ScaleX(5, wide), infoTall - ScaleY(80, tall));
}

void CClassMenu::PaintBackground()
{
	BaseClass::PaintBackground();
	int wide = 0;
	int tall = 0;
	GetSize(wide, tall);
	if (wide <= 0 || tall <= 0)
		return;

	auto surface = vgui2::surface();
	surface->DrawSetColor(Color(0, 0, 0, 100));
	surface->DrawFilledRect(0, 0, wide, tall);

	const int buttonX = ScaleX(40, wide);
	const int firstButtonY = ScaleY(80, tall);
	const int buttonWide = ScaleX(124, wide);
	const int buttonTall = ScaleY(24, tall);
	const int buttonGap = ScaleY(8, tall);
	for (int i = 0; i < CharacterCount; ++i)
	{
		const int y = firstButtonY + i * (buttonTall + buttonGap);
		if (i == m_iPreviewCharacter)
		{
			surface->DrawSetColor(Op4ButtonFill);
			surface->DrawFilledRect(buttonX, y, buttonX + buttonWide, y + buttonTall);
		}
		surface->DrawSetColor(Op4ButtonBorder);
		surface->DrawOutlinedRect(buttonX, y, buttonX + buttonWide, y + buttonTall);
	}

	const int cancelY = firstButtonY + CharacterCount * (buttonTall + buttonGap);
	if (m_pCancelButton->IsArmed())
	{
		surface->DrawSetColor(Op4ButtonFill);
		surface->DrawFilledRect(buttonX, cancelY, buttonX + buttonWide, cancelY + buttonTall);
	}
	surface->DrawSetColor(Op4ButtonBorder);
	surface->DrawOutlinedRect(buttonX, cancelY, buttonX + buttonWide, cancelY + buttonTall);

	const int infoX = ScaleX(176, wide);
	const int infoY = ScaleY(80, tall);
	const int infoWide = ScaleX(424, wide);
	const int infoTall = ScaleY(312, tall);
	surface->DrawSetColor(Op4Green);
	surface->DrawOutlinedRect(infoX, infoY, infoX + infoWide, infoY + infoTall);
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

	if (code == vgui2::KEY_UP || code == vgui2::KEY_DOWN)
	{
		const int step = code == vgui2::KEY_UP ? -1 : 1;
		PreviewCharacter((m_iPreviewCharacter + step + CharacterCount) % CharacterCount);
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
	// The server resolves the pending/current team. The local team cache may
	// still be unset if MENU_CLASS beat SetMenuTeam during startup.
	if (character < 1 || character > CharacterCount)
		return;

	char command[32];
	V_snprintf(command, sizeof(command), "selectchar %d", character);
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
	m_iPreviewCharacter = 0;
	ShowPanel(false);
}

void CClassMenu::ShowPanel(bool state)
{
	SetVisible(state);
	SetKeyBoardInputEnabled(state);
	SetMouseInputEnabled(state);
	if (state)
	{
		MakePopup();
		RequestFocus();
	}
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
