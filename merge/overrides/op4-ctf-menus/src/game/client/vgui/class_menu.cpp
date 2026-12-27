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
constexpr int InfoBorder = 1;
const Color Op4Gold(255, 170, 0, 255);
const Color Op4ButtonBorder(178, 119, 0, 255);
// OP4's Primary Button Text scheme uses BgColorArmed "255 170 0 67".
const Color Op4ButtonFill(255, 170, 0, 67);
const Color Op4Green(0, 112, 0, 255);

// OP4's sCTFClassSelection names are also the basenames of its class-art TGAs
// and classes/short_<name>.txt briefing files. The shipped files are lowercase.
constexpr const char *CHARACTER_ASSETS[2][CharacterCount] = {
	{"Barney", "Cleansuit", "Gina", "Gordon", "Otis", "Scientist", "Civ_Random"},
	{"SquadLeader", "DrillSgt", "Grunt", "Recruit", "Adrian", "Tower", "Op4_Random"},
};

constexpr const char *CHARACTER_FILE_NAMES[2][CharacterCount] = {
	{"barney", "cleansuit", "gina", "gordon", "otis", "scientist", "civ_random"},
	{"squadleader", "drillsgt", "grunt", "recruit", "adrian", "tower", "op4_random"},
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

constexpr const wchar_t *CHARACTER_FALLBACK_LABELS[2][CharacterCount] = {
	{L"Barney", L"Cleansuit Sci.", L"Gina", L"Dr. Freeman", L"Otis", L"Walter", L"Random"},
	{L"Squad Leader", L"Drill Sgt. Sharp", L"Grunt", L"Recruit", L"Cpl. Shephard", L"Pvt. Tower", L"Random"},
};

constexpr const wchar_t *CHARACTER_FALLBACK_TITLES[2][CharacterCount] = {
	{L"Barney", L"Cleansuit Scientist", L"Gina", L"Dr. Freeman", L"Otis", L"Walter", L"Random"},
	{L"Squad Leader", L"Drill Sgt. Sharp", L"Grunt Soldier", L"Recruit", L"Cpl. Shephard", L"Pvt. Tower", L"Random"},
};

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

	void SetPortraitY(int y)
	{
		m_iPortraitY = y;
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

		// OP4 draws the portrait at its native 128x256 size, centered in the
		// 150-pixel column and offset by half of the class-name text height.
		m_pImage->SetPos((GetWide() - m_iSourceWide) / 2, m_iPortraitY);
		m_pImage->SetSize(m_iSourceWide, m_iSourceTall);
		m_pImage->SetColor(Color(255, 255, 255, 255));
		m_pImage->Paint();
	}

private:
	CTGAImage *m_pImage = nullptr;
	int m_iSourceWide = 0;
	int m_iSourceTall = 0;
	int m_iPortraitY = 0;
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
		// Drawing is handled by CClassMenu to match OP4's CommandButton.
		SetPaintBackgroundEnabled(false);
		SetPaintBorderEnabled(false);
		SetButtonBorderEnabled(false);
	}

	void OnCursorEntered() override
	{
		BaseClass::OnCursorEntered();
		if (m_pOwner)
			m_pOwner->PreviewCharacter(m_iCharacter);
	}

	void OnCursorExited() override
	{
		// OP4 keeps the previewed character armed when the cursor leaves.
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
		SetPaintBackgroundEnabled(false);
		SetPaintBorderEnabled(false);
		SetButtonBorderEnabled(false);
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

	const wchar_t *titleText = FindLocalized("BHL_CTF_SelectCharacter");
	if (!titleText)
		titleText = L"Select Your Character";
	m_pTitleLabel = new vgui2::Label(this, "ClassMenuTitle", titleText);
	m_pTitleLabel->SetFgColor(Op4Gold);
	m_pTitleLabel->SetPaintBackgroundEnabled(false);
	m_pTitleLabel->SetContentAlignment(vgui2::Label::a_northwest);

	for (int i = 0; i < CharacterCount; ++i)
	{
		char name[32];
		char command[32];
		V_snprintf(name, sizeof(name), "CharacterButton_%d", i + 1);
		V_snprintf(command, sizeof(command), "SelectCharacter%d", i + 1);
		m_pCharacterButtons[i] = new CClassMenuButton(this, i, this, name, this, command);
	}

	m_pCancelButton = new CClassMenuCancelButton(this, this, "CancelButton", this, "Cancel");
	const wchar_t *cancelText = FindLocalized("BHL_CTF_Cancel");
	if (!cancelText)
		cancelText = L"Cancel";
	wchar_t cancelLabel[64];
	V_snwprintf(cancelLabel, 64, L"     %ls", cancelText);
	m_pCancelButton->SetText(cancelLabel);
	m_pCancelButton->SetDefaultColor(Op4Gold, Color(0, 0, 0, 0));
	m_pCancelButton->SetArmedColor(Color(255, 255, 255, 255), Color(0, 0, 0, 0));
	m_pCancelButton->SetDepressedColor(Color(255, 255, 255, 255), Color(0, 0, 0, 0));
	m_pCancelButton->SetContentAlignment(vgui2::Label::a_west);
	m_pCancelButton->SetTextInset(0, 0);

	m_pPreviewImagePanel = new CPortraitPanel(this, "CharacterPreviewImage");
	m_pCharacterTitle = new vgui2::Label(this, "CharacterPreviewTitle", "");
	m_pCharacterTitle->SetFgColor(Op4Gold);
	m_pCharacterTitle->SetPaintBackgroundEnabled(false);
	m_pCharacterTitle->SetContentAlignment(vgui2::Label::a_northwest);

	m_pDescription = new vgui2::RichText(this, "CharacterDescription");
	m_pDescription->SetPaintBackgroundEnabled(false);
	m_pDescription->SetPaintBorderEnabled(false);
	m_pDescription->SetVerticalScrollbar(true);
	m_pDescription->SetUnusedScrollbarInvisible(true);
	m_pDescription->SetMouseInputEnabled(true);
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

	// Use the dedicated CTF menu fonts from ClientScheme.res, which mirror
	// OP4's Title Font, button text and Briefing Text sizes. Fall back to the
	// guaranteed base font if a theme removes one of them.
	const vgui2::HFont fallbackFont = scheme->GetFont("Default");
	auto resolveFont = [scheme, fallbackFont](const char *name) {
		const vgui2::HFont font = scheme->GetFont(name);
		return font ? font : fallbackFont;
	};
	const vgui2::HFont titleFont = resolveFont("CTFMenuTitle");
	const vgui2::HFont buttonFont = resolveFont("CTFMenuButton");
	const vgui2::HFont briefingFont = resolveFont("CTFMenuBriefing");
	if (m_pTitleLabel)
		m_pTitleLabel->SetFont(titleFont);
	for (int i = 0; i < CharacterCount; ++i)
	{
		if (m_pCharacterButtons[i])
			m_pCharacterButtons[i]->SetFont(buttonFont);
	}
	if (m_pCancelButton)
		m_pCancelButton->SetFont(buttonFont);
	if (m_pCharacterTitle)
		m_pCharacterTitle->SetFont(titleFont);
	if (m_pDescription)
		m_pDescription->SetFont(briefingFont);
}

CClassMenu::~CClassMenu()
{
	if (m_pPreviewImagePanel)
		static_cast<CPortraitPanel *>(m_pPreviewImagePanel)->SetPortrait(nullptr, 0, 0);
	delete m_pPreviewImage;
}

void CClassMenu::Activate(int teamNumber)
{
	if (teamNumber < 1 || teamNumber > 2)
	{
		// Never cancel the selection when a stale or missing SetMenuTeam value
		// reaches us; wait for the authoritative menu message instead.
		ShowPanel(false);
		return;
	}

	m_iTeamNumber = teamNumber;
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

	UpdateCharacterLabels();
	PreviewCharacter(0);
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
			name = CHARACTER_FALLBACK_LABELS[teamIndex][i];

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
		title = CHARACTER_FALLBACK_TITLES[teamIndex][character];
	m_pCharacterTitle->SetText(title);

	delete m_pPreviewImage;
	m_pPreviewImage = nullptr;

	int imageWide = 0;
	int imageTall = 0;
	if (ScreenWidth >= 640)
	{
		char imagePath[3][256];
		V_snprintf(imagePath[0], sizeof(imagePath[0]), "gfx/vgui/640_%s.tga",
		           CHARACTER_FILE_NAMES[teamIndex][character]);
		V_snprintf(imagePath[1], sizeof(imagePath[1]), "gearbox/gfx/vgui/640_%s.tga",
		           CHARACTER_FILE_NAMES[teamIndex][character]);
		V_snprintf(imagePath[2], sizeof(imagePath[2]), "gearbox_addon/gfx/vgui/640_%s.tga",
		           CHARACTER_FILE_NAMES[teamIndex][character]);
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
			        CHARACTER_FILE_NAMES[teamIndex][character]);
	}
	static_cast<CPortraitPanel *>(m_pPreviewImagePanel)->SetPortrait(m_pPreviewImage, imageWide, imageTall);

	char descriptionPath[3][256];
	V_snprintf(descriptionPath[0], sizeof(descriptionPath[0]), "classes/short_%s.txt",
	           CHARACTER_FILE_NAMES[teamIndex][character]);
	V_snprintf(descriptionPath[1], sizeof(descriptionPath[1]), "gearbox/classes/short_%s.txt",
	           CHARACTER_FILE_NAMES[teamIndex][character]);
	V_snprintf(descriptionPath[2], sizeof(descriptionPath[2]), "gearbox_addon/classes/short_%s.txt",
	           CHARACTER_FILE_NAMES[teamIndex][character]);
	char *description = nullptr;
	for (const char *candidate : descriptionPath)
	{
		description = reinterpret_cast<char *>(gEngfuncs.COM_LoadFile(candidate, 5, nullptr));
		if (description)
			break;
	}
	const wchar_t *fallback = L"Class Description not available.";
	wchar_t wideDescription[4096];
	if (description && g_pVGuiLocalize)
	{
		g_pVGuiLocalize->ConvertANSIToUnicode(description, wideDescription, sizeof(wideDescription));
		// OP4's briefing files use CRLF; collapse line endings so RichText does
		// not render each line as two breaks.
		wchar_t *read = wideDescription;
		wchar_t *write = wideDescription;
		while (*read)
		{
			if (*read == L'\r')
			{
				*write++ = L'\n';
				++read;
				if (*read == L'\n')
					++read;
			}
			else
			{
				*write++ = *read++;
			}
		}
		*write = 0;
	}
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
	const int contentX = infoX + InfoBorder;
	const int contentY = infoY + InfoBorder;
	const int contentWide = infoWide - InfoBorder * 2;
	const int contentTall = infoTall - InfoBorder * 2;
	const bool showPortrait = ScreenWidth >= 640;
	m_pPreviewImagePanel->SetVisible(showPortrait);
	m_pPreviewImagePanel->SetBounds(contentX, contentY,
	                                ScaleX(showPortrait ? 150 : 8, wide), contentTall);
	const int textX = showPortrait ? ScaleX(150, wide) : ScaleX(8, wide);
	m_pCharacterTitle->SetBounds(contentX + textX, contentY + ScaleY(8, tall),
	                             contentWide - textX - ScaleX(5, wide), ScaleY(36, tall));
	m_pDescription->SetBounds(contentX + textX, contentY + ScaleY(80, tall),
	                          contentWide - textX - ScaleX(5, wide), contentTall - ScaleY(80, tall));

	int titleWide = 0;
	int titleTall = 0;
	m_pCharacterTitle->GetContentSize(titleWide, titleTall);
	static_cast<CPortraitPanel *>(m_pPreviewImagePanel)->SetPortraitY(titleTall / 2);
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
	// OP4's CMenuPanel uses alpha 100 in VGUI1's inverted alpha scale,
	// which is Color(0, 0, 0, 155) in VGUI2's normal alpha scale.
	surface->DrawSetColor(Color(0, 0, 0, 155));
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
	if (character < 1 || character > CharacterCount || m_iTeamNumber < 1 || m_iTeamNumber > 2)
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
	if (BaseClass::IsVisible() == state)
	{
		SetKeyBoardInputEnabled(state);
		SetMouseInputEnabled(state);
		return;
	}

	if (state)
	{
		// MakePopup() reparents the panel and hides it by default. It must be
		// called before SetVisible(true), otherwise the character menu becomes
		// an invisible popup and the player stays stuck before spawning.
		MakePopup();
		SetKeyBoardInputEnabled(true);
		SetMouseInputEnabled(true);
		SetVisible(true);
		RequestFocus();
	}
	else
	{
		SetVisible(false);
		SetKeyBoardInputEnabled(false);
		SetMouseInputEnabled(false);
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
