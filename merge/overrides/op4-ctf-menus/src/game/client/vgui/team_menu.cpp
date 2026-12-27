#include <vgui/ILocalize.h>
#include <vgui/IScheme.h>
#include <vgui/ISurface.h>
#include <vgui_controls/Button.h>
#include <vgui_controls/Label.h>
#include <vgui_controls/RichText.h>
#include <keydefs.h>
#include <tier1/strtools.h>

#include "client_vgui.h"
#include "client_viewport.h"
#include "team_menu.h"
#include "viewport_panel_names.h"
#include "hud.h"
#include "cl_util.h"

namespace
{
constexpr int ReferenceWidth = 640;
constexpr int ReferenceHeight = 480;
const Color Op4Gold(255, 170, 0, 255);
const Color Op4ButtonBorder(178, 119, 0, 255);
const Color Op4ButtonFill(255, 170, 0, 67);
const Color Op4Green(0, 112, 0, 255);

int ScaleX(int value, int wide)
{
	return value * wide / ReferenceWidth;
}

int ScaleY(int value, int tall)
{
	return value * tall / ReferenceHeight;
}

const wchar_t *FindLocalized(const char *token)
{
	return g_pVGuiLocalize ? g_pVGuiLocalize->Find(token) : nullptr;
}

void GetTeamDisplayName(int team, wchar_t *out, size_t outSize)
{
	out[0] = 0;
	const char *display = nullptr;
	if (g_pViewport && team >= 1 && team <= g_pViewport->GetNumberOfTeams())
	{
		CTeamInfo *info = GetTeamInfo(team);
		if (info)
			display = info->GetDisplayName();
	}

	if (!display || !display[0])
	{
		// Fall through to the built-in OP4 names below.
	}
	else if (display[0] == '#')
	{
		const wchar_t *localized = FindLocalized(display + 1);
		if (localized)
		{
			V_wcsncpy(out, localized, outSize * sizeof(wchar_t));
			return;
		}
	}
	else
	{
		if (g_pVGuiLocalize)
		{
			g_pVGuiLocalize->ConvertANSIToUnicode(display, out, outSize * sizeof(wchar_t));
			return;
		}
	}

	const wchar_t *fallback = team == 1 ? L"Black Mesa" : L"Opposing Force";
	V_wcsncpy(out, fallback, outSize * sizeof(wchar_t));
}

// OP4's CommandButton draws the bound key as "  <key>  <text>" and prepends
// five spaces when the button has no bound key.
class CTeamMenuButton : public vgui2::Button
{
	DECLARE_CLASS_SIMPLE(CTeamMenuButton, vgui2::Button);

public:
	CTeamMenuButton(CTeamMenu *owner, int slot, vgui2::Panel *parent,
	                const char *name, vgui2::Panel *actionTarget, const char *command)
	    : BaseClass(parent, name, "", actionTarget, command)
	    , m_pOwner(owner)
	    , m_iSlot(slot)
	{
		SetDefaultColor(Op4Gold, Color(0, 0, 0, 0));
		SetArmedColor(Color(255, 255, 255, 255), Color(0, 0, 0, 0));
		SetDepressedColor(Color(255, 255, 255, 255), Color(0, 0, 0, 0));
		SetContentAlignment(vgui2::Label::a_west);
		SetTextInset(0, 0);
		SetPaintBackgroundEnabled(false);
		SetPaintBorderEnabled(false);
		SetButtonBorderEnabled(false);
	}

	void OnCursorEntered() override
	{
		BaseClass::OnCursorEntered();
		if (m_pOwner)
			m_pOwner->PreviewButton(m_iSlot);
	}

	void OnCursorExited() override
	{
		BaseClass::OnCursorExited();
		if (m_pOwner)
			m_pOwner->Repaint();
	}

private:
	CTeamMenu *m_pOwner;
	int m_iSlot;
};
}

CTeamMenu::CTeamMenu()
    : BaseClass(nullptr, "CTFTeamMenu")
{
	SetScheme("ClientScheme");
	SetProportional(false);
	SetPaintBackgroundEnabled(true);
	SetPaintBorderEnabled(false);
	SetBgColor(Color(0, 0, 0, 0));
	SetKeyBoardInputEnabled(true);
	SetMouseInputEnabled(true);

	const wchar_t *title = FindLocalized("CTFTitle_SelectYourTeam");
	if (!title)
		title = L"Select Your Side";
	m_pTitleLabel = new vgui2::Label(this, "TeamMenuTitle", title);
	m_pTitleLabel->SetFgColor(Op4Gold);
	m_pTitleLabel->SetPaintBackgroundEnabled(false);
	m_pTitleLabel->SetContentAlignment(vgui2::Label::a_west);

	for (int i = 1; i <= MAX_TEAMS_IN_MENU; i++)
	{
		char name[32];
		V_snprintf(name, sizeof(name), "TeamButton_%d", i);
		m_pTeamButtons[i] = new CTeamMenuButton(this, i, this, name, this, name);
	}

	m_pAutoAssignButton = new CTeamMenuButton(this, 3, this, "AutoAssignButton", this, "AutoAssign");
	m_pSpectateButton = new CTeamMenuButton(this, 4, this, "SpectateButton", this, "Spectate");
	m_pCancelButton = new CTeamMenuButton(this, -1, this, "CancelButton", this, "Close");

	const wchar_t *autoAssign = FindLocalized("CTFTeam_AutoAssign");
	if (!autoAssign)
		autoAssign = L"Auto Assign";
	const wchar_t *spectate = FindLocalized("CTFMenu_Spectate");
	if (!spectate)
		spectate = L"Spectator";
	const wchar_t *cancel = FindLocalized("CTFMenu_Cancel");
	if (!cancel)
		cancel = L"Cancel";
	wchar_t label[128];
	V_snwprintf(label, 128, L"  3  %ls", autoAssign);
	m_pAutoAssignButton->SetText(label);
	V_snwprintf(label, 128, L"  4  %ls", spectate);
	m_pSpectateButton->SetText(label);
	V_snwprintf(label, 128, L"     %ls", cancel);
	m_pCancelButton->SetText(label);

	m_pMapTitle = new vgui2::Label(this, "MapTitle", "");
	m_pMapTitle->SetFgColor(Op4Gold);
	m_pMapTitle->SetPaintBackgroundEnabled(false);
	m_pMapTitle->SetContentAlignment(vgui2::Label::a_west);

	m_pBriefingText = new vgui2::RichText(this, "BriefingText");
	m_pBriefingText->SetPaintBackgroundEnabled(false);
	m_pBriefingText->SetPaintBorderEnabled(false);
	m_pBriefingText->SetVerticalScrollbar(true);
	m_pBriefingText->SetUnusedScrollbarInvisible(true);
	m_pBriefingText->SetMouseInputEnabled(true);
	m_pBriefingText->SetFgColor(Op4Gold);
	m_pBriefingText->SetText(L"Map Description not available.");

	m_pTeamFullText = new vgui2::RichText(this, "TeamFullText");
	m_pTeamFullText->SetPaintBackgroundEnabled(false);
	m_pTeamFullText->SetPaintBorderEnabled(false);
	m_pTeamFullText->SetVerticalScrollbar(false);
	m_pTeamFullText->SetMouseInputEnabled(false);
	m_pTeamFullText->SetFgColor(Op4Gold);
	m_pTeamFullText->SetText(L"Team balancing enabled.  Selected team is full.");
	m_pTeamFullText->SetVisible(false);

	if (vgui2::scheme())
	{
		vgui2::IScheme *scheme = vgui2::scheme()->GetIScheme(GetScheme());
		if (scheme)
			ApplySchemeSettings(scheme);
	}

	SetVisible(false);
}

CTeamMenu::~CTeamMenu()
{
}

void CTeamMenu::ApplySchemeSettings(vgui2::IScheme *scheme)
{
	BaseClass::ApplySchemeSettings(scheme);
	if (!scheme)
		return;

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
	if (m_pMapTitle)
		m_pMapTitle->SetFont(titleFont);
	for (int i = 1; i <= MAX_TEAMS_IN_MENU; ++i)
	{
		if (m_pTeamButtons[i])
			m_pTeamButtons[i]->SetFont(buttonFont);
	}
	if (m_pAutoAssignButton)
		m_pAutoAssignButton->SetFont(buttonFont);
	if (m_pSpectateButton)
		m_pSpectateButton->SetFont(buttonFont);
	if (m_pCancelButton)
		m_pCancelButton->SetFont(buttonFont);
	if (m_pBriefingText)
		m_pBriefingText->SetFont(briefingFont);
	if (m_pTeamFullText)
		m_pTeamFullText->SetFont(briefingFont);
}

void CTeamMenu::PreviewButton(int slot)
{
	if (slot >= 1 && slot <= 4)
	{
		m_iArmedSlot = slot;
		for (int i = 1; i <= MAX_TEAMS_IN_MENU; ++i)
		{
			if (m_pTeamButtons[i])
				m_pTeamButtons[i]->SetArmed(i == slot && m_pTeamButtons[i]->IsVisible());
		}
		if (m_pAutoAssignButton)
			m_pAutoAssignButton->SetArmed(slot == 3);
		if (m_pSpectateButton)
			m_pSpectateButton->SetArmed(slot == 4);
		if (m_pCancelButton)
			m_pCancelButton->SetArmed(false);
	}
	else if (m_pAutoAssignButton)
	{
		if (m_pAutoAssignButton)
			m_pAutoAssignButton->SetArmed(false);
		if (m_pSpectateButton)
			m_pSpectateButton->SetArmed(false);
		for (int i = 1; i <= 2; ++i)
		{
			if (m_pTeamButtons[i])
				m_pTeamButtons[i]->SetArmed(m_iArmedSlot == i && m_pTeamButtons[i]->IsVisible());
		}
	}
	Repaint();
}

void CTeamMenu::OnCommand(const char *pCommand)
{
	if (!V_stricmp(pCommand, "AutoAssign"))
	{
		// OP4 Updated CTF handles Auto Assign through menu slot 3.
		if (g_pViewport)
			g_pViewport->SetPendingTeam(0);
		gEngfuncs.pfnServerCmd("jointeam 3");
		ShowPanel(false);
	}
	else if (!V_stricmp(pCommand, "Spectate"))
	{
		if (g_pViewport)
			g_pViewport->SetPendingTeam(0);
		gEngfuncs.pfnServerCmd("spectate");
		ShowPanel(false);
	}
	else if (!V_stricmp(pCommand, "Close"))
	{
		gEngfuncs.pfnServerCmd("cancelmenu");
		ShowPanel(false);
	}
	else if (!V_strnicmp(pCommand, "TeamButton_", 11))
	{
		char c = pCommand[11];
		if (c >= '1' && c <= '2')
		{
			const int team = c - '0';
			if (g_pViewport)
				g_pViewport->SetPendingTeam(team);
			char str[] = "jointeam #";
			str[9] = c;
			gEngfuncs.pfnServerCmd(str);
			ShowPanel(false);
		}
	}
}

bool CTeamMenu::SlotInput(int iSlot)
{
	if (!IsVisible())
		return false;

	if (iSlot == 3)
	{
		if (m_pAutoAssignButton && m_pAutoAssignButton->IsVisible())
		{
			m_pAutoAssignButton->FireActionSignal();
			return true;
		}
		return false;
	}
	if (iSlot == 4)
	{
		if (m_pSpectateButton && m_pSpectateButton->IsVisible())
		{
			m_pSpectateButton->FireActionSignal();
			return true;
		}
		return false;
	}
	if (iSlot >= 1 && iSlot <= 2 && m_pTeamButtons[iSlot] && m_pTeamButtons[iSlot]->IsVisible())
	{
		m_pTeamButtons[iSlot]->FireActionSignal();
		return true;
	}
	return false;
}

void CTeamMenu::OnKeyCodeTyped(vgui2::KeyCode code)
{
	if (code >= vgui2::KEY_1 && code <= vgui2::KEY_4)
	{
		SlotInput(code - vgui2::KEY_0);
		return;
	}
	if (code == vgui2::KEY_ESCAPE)
	{
		if (m_pCancelButton && m_pCancelButton->IsVisible())
		{
			OnCommand("Close");
			return;
		}
	}
	BaseClass::OnKeyCodeTyped(code);
}

void CTeamMenu::Update()
{
	if (!g_pViewport)
		return;

	const int numberOfTeams = g_pViewport->GetNumberOfTeams();
	for (int i = 1; i <= MAX_TEAMS_IN_MENU; i++)
	{
		if (i <= 2 && i <= numberOfTeams)
		{
			wchar_t teamName[128];
			GetTeamDisplayName(i, teamName, sizeof(teamName) / sizeof(teamName[0]));
			wchar_t label[160];
			V_snwprintf(label, 160, L"  %d  %ls", i, teamName);
			m_pTeamButtons[i]->SetText(label);
			m_pTeamButtons[i]->SetVisible(true);
		}
		else
		{
			// Hide the button (may be visible from previous maps)
			m_pTeamButtons[i]->SetVisible(false);
		}
	}

	if (m_iArmedSlot == 0 && numberOfTeams > 0)
		m_iArmedSlot = 1;
	PreviewButton(m_iArmedSlot <= 4 ? m_iArmedSlot : 1);

	// If the player is already in a team, make the cancel button visible.
	bool inTeam = false;
	if (g_iTeamNumber)
		inTeam = true;
	const int menuTeam = g_pViewport->GetMenuTeam();
	if (menuTeam >= 1 && menuTeam <= 2)
		inTeam = true;
	m_pCancelButton->SetVisible(inTeam);

	// Set the Map Title
	if (!m_bUpdatedMapName)
	{
		const char *level = gEngfuncs.pfnGetLevelName();
		if (level && level[0])
		{
			char sz[256];
			char szTitle[256];

			V_strcpy_safe(sz, level);
			char *slash = strrchr(sz, '/');
			char *backslash = strrchr(sz, '\\');
			if (backslash && (!slash || backslash > slash))
				slash = backslash;
			V_strcpy_safe(szTitle, slash ? slash + 1 : sz);
			char *titleExtension = strrchr(szTitle, '.');
			if (titleExtension)
				*titleExtension = '\0';

			if (g_pVGuiLocalize)
			{
				wchar_t wtitle[256];
				g_pVGuiLocalize->ConvertANSIToUnicode(szTitle, wtitle, sizeof(wtitle));
				m_pMapTitle->SetText(wtitle);
			}
			else
			{
				m_pMapTitle->SetText(szTitle);
			}

			// Update the map briefing. Use the final extension after the path
			// separator; map paths may contain dots or omit ".bsp" entirely.
			V_strcpy_safe(sz, level);
			char *extension = strrchr(sz, '.');
			if (extension && !slash)
				*extension = '\0';
			else if (extension && slash && extension > slash)
				*extension = '\0';
			else
				extension = nullptr;
			char *pfile = nullptr;
			if (strlen(sz) + sizeof(".txt") <= sizeof(sz))
			{
				strcat(sz, ".txt");
				pfile = (char *)gEngfuncs.COM_LoadFile(sz, 5, NULL);
			}
			if (pfile)
			{
				static char buf[4096];
				static wchar_t wbuf[4096];

				// Replace \r\n with \n
				V_StrSubst(pfile, "\r\n", "\n", buf, sizeof(buf));

				// Convert to Unicode to fix 1024 char limit
				g_pVGuiLocalize->ConvertANSIToUnicode(buf, wbuf, sizeof(wbuf));

				m_pBriefingText->SetText(wbuf);
				gEngfuncs.COM_FreeFile(pfile);
			}
			else
			{
				m_pBriefingText->SetText(L"Map Description not available.");
			}

			m_bUpdatedMapName = true;
		}
	}
}

void CTeamMenu::Activate()
{
	if (IsVisible())
		return; // TeamNames fallback already opened it before VGUIMenu arrived.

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

	Update();
	InvalidateLayout(true, true);
	ShowPanel(true);
}

void CTeamMenu::ShowTeamFull(bool show)
{
	if (!m_pTeamFullText)
		return;
	m_pTeamFullText->SetVisible(show);
	m_flTeamFullReset = show ? (gHUD.m_flTime + 2.0f) : 0.0f;
}

void CTeamMenu::OnThink()
{
	BaseClass::OnThink();
	if (m_flTeamFullReset != 0.0f && m_flTeamFullReset <= gHUD.m_flTime)
	{
		m_pTeamFullText->SetVisible(false);
		m_flTeamFullReset = 0.0f;
	}
}

void CTeamMenu::PerformLayout()
{
	BaseClass::PerformLayout();

	int wide = 0;
	int tall = 0;
	GetSize(wide, tall);
	if (wide <= 0 || tall <= 0)
		return;

	m_pTitleLabel->SetBounds(ScaleX(40, wide), ScaleY(32, tall), ScaleX(420, wide), ScaleY(34, tall));

	const int buttonX = ScaleX(40, wide);
	const int buttonWide = ScaleX(124, wide);
	const int buttonTall = ScaleY(24, tall);
	const int buttonGap = ScaleY(8, tall);
	int y = ScaleY(80, tall);
	for (int i = 1; i <= MAX_TEAMS_IN_MENU; i++)
	{
		if (i <= 2)
		{
			m_pTeamButtons[i]->SetBounds(buttonX, y, buttonWide, buttonTall);
			if (m_pTeamButtons[i]->IsVisible())
				y += buttonTall + buttonGap;
		}
	}
	m_pAutoAssignButton->SetBounds(buttonX, y, buttonWide, buttonTall);
	y += buttonTall + buttonGap;
	m_pSpectateButton->SetBounds(buttonX, y, buttonWide, buttonTall);
	if (m_pSpectateButton->IsVisible())
		y += buttonTall + buttonGap;
	m_pCancelButton->SetBounds(buttonX, y, buttonWide, buttonTall);

	const int infoX = ScaleX(176, wide);
	const int infoY = ScaleY(80, tall);
	const int infoWide = ScaleX(424, wide);
	const int infoTall = ScaleY(312, tall);
	m_pMapTitle->SetBounds(infoX + ScaleX(16, wide), infoY + ScaleY(16, tall),
	                       infoWide - ScaleX(32, wide), ScaleY(34, tall));
	m_pBriefingText->SetBounds(infoX + ScaleX(16, wide), infoY + ScaleY(48, tall),
	                           infoWide - ScaleX(32, wide), ScaleY(178, tall));
	if (m_pTeamFullText)
	{
		m_pTeamFullText->SetBounds(ScaleX(215, wide), ScaleY(42, tall),
		                           ScaleX(408, wide), ScaleY(178, tall));
	}
}

void CTeamMenu::PaintBackground()
{
	BaseClass::PaintBackground();
	int wide = 0;
	int tall = 0;
	GetSize(wide, tall);
	if (wide <= 0 || tall <= 0)
		return;

	auto surface = vgui2::surface();
	// Full-screen shade matching OP4's CMenuPanel inverted alpha 100.
	surface->DrawSetColor(Color(0, 0, 0, 155));
	surface->DrawFilledRect(0, 0, wide, tall);

	const int buttonX = ScaleX(40, wide);
	const int buttonWide = ScaleX(124, wide);
	const int buttonTall = ScaleY(24, tall);
	const int buttonGap = ScaleY(8, tall);
	auto drawButton = [&](vgui2::Button *button, int slot) {
		if (!button || !button->IsVisible())
			return;
		int bx = 0, by = 0, bw = 0, bh = 0;
		button->GetBounds(bx, by, bw, bh);
		if (button->IsArmed())
		{
			surface->DrawSetColor(Op4ButtonFill);
			surface->DrawFilledRect(bx, by, bx + bw, by + bh);
		}
		surface->DrawSetColor(Op4ButtonBorder);
		surface->DrawOutlinedRect(bx, by, bx + bw, by + bh);
	};
	int y = ScaleY(80, tall);
	for (int i = 1; i <= 2; i++)
	{
		if (m_pTeamButtons[i] && m_pTeamButtons[i]->IsVisible())
		{
			drawButton(m_pTeamButtons[i], i);
			y += buttonTall + buttonGap;
		}
	}
	drawButton(m_pAutoAssignButton, 3);
	y += buttonTall + buttonGap;
	if (m_pSpectateButton && m_pSpectateButton->IsVisible())
	{
		drawButton(m_pSpectateButton, 4);
		y += buttonTall + buttonGap;
	}
	if (m_pCancelButton && m_pCancelButton->IsVisible())
		drawButton(m_pCancelButton, -1);

	const int infoX = ScaleX(176, wide);
	const int infoY = ScaleY(80, tall);
	const int infoWide = ScaleX(424, wide);
	const int infoTall = ScaleY(312, tall);
	surface->DrawSetColor(Op4Green);
	surface->DrawOutlinedRect(infoX, infoY, infoX + infoWide, infoY + infoTall);
}

const char *CTeamMenu::GetName()
{
	return VIEWPORT_PANEL_TEAM_MENU;
}

void CTeamMenu::Reset()
{
	m_bUpdatedMapName = false;
	m_iArmedSlot = 1;
	m_flTeamFullReset = 0.0f;
	if (m_pTeamFullText)
		m_pTeamFullText->SetVisible(false);
}

void CTeamMenu::ShowPanel(bool state)
{
	if (BaseClass::IsVisible() == state)
		return;

	if (state)
	{
		// Promote to a popup when opened so it sits above the HUD and gets input.
		MakePopup();
		SetKeyBoardInputEnabled(true);
		SetMouseInputEnabled(true);
		SetVisible(true);
		RequestFocus();
	}
	else
	{
		SetVisible(false);
		SetMouseInputEnabled(false);
		SetKeyBoardInputEnabled(false);
	}
}

vgui2::VPANEL CTeamMenu::GetVPanel()
{
	return BaseClass::GetVPanel();
}

bool CTeamMenu::IsVisible()
{
	return BaseClass::IsVisible();
}

void CTeamMenu::SetParent(vgui2::VPANEL parent)
{
	BaseClass::SetParent(parent);
}
