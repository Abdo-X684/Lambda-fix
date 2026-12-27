#include <FileSystem.h>
#include <vgui/ILocalize.h>
#include <vgui/IScheme.h>
#include <vgui/ISurface.h>
#include <vgui_controls/Button.h>
#include <vgui_controls/HTML.h>
#include <vgui_controls/Label.h>
#include <vgui_controls/RichText.h>
#include <vgui_controls/Panel.h>
#include <keydefs.h>
#include "strtools.h"
#include "cl_util.h"

#include "IGameUIFuncs.h"
#include "client_vgui.h"
#include "client_steam_context.h"

#include "client_motd.h"

using namespace vgui2;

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

// OP4's CommandButton prepends five spaces to buttons without a bound key.
class CMotdOkButton : public vgui2::Button
{
	DECLARE_CLASS_SIMPLE(CMotdOkButton, vgui2::Button);

public:
	CMotdOkButton(CClientMOTD *owner, vgui2::Panel *parent, const char *name)
	    : BaseClass(parent, name, "", owner, "okay")
	    , m_pOwner(owner)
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
			m_pOwner->Repaint();
	}

	void OnCursorExited() override
	{
		BaseClass::OnCursorExited();
		if (m_pOwner)
			m_pOwner->Repaint();
	}

private:
	CClientMOTD *m_pOwner;
};
}

class CClientMOTDHTML : public vgui2::HTML
{
public:
	using vgui2::HTML::HTML;
};

CClientMOTD::CClientMOTD()
    : BaseClass(nullptr, VIEWPORT_PANEL_MOTD)
    , m_bFileWritten(false)
    , m_iScoreBoardKey(0)
{
	//Sanity check.
	Assert(std::size(m_szTempFileName) > strlen("motd_temp.html"));
	V_strcpy_safe(m_szTempFileName, "motd_temp.html");

	SetScheme("ClientScheme");
	SetProportional(false);
	SetPaintBackgroundEnabled(true);
	SetPaintBorderEnabled(false);
	SetBgColor(Color(0, 0, 0, 0));
	SetKeyBoardInputEnabled(true);
	SetMouseInputEnabled(true);

	// OP4's welcome window: a bordered box at (112,80) in 640x480 space
	// with the server name as its title and an Ok button at the bottom.
	m_pTitleLabel = new vgui2::Label(this, "MOTDTitle", "");
	m_pTitleLabel->SetFgColor(Op4Gold);
	m_pTitleLabel->SetPaintBackgroundEnabled(false);
	m_pTitleLabel->SetContentAlignment(vgui2::Label::a_west);

	m_pMessage = new vgui2::RichText(this, "TextMessage");
	m_pMessage->SetPaintBackgroundEnabled(false);
	m_pMessage->SetPaintBorderEnabled(false);
	m_pMessage->SetVerticalScrollbar(true);
	m_pMessage->SetUnusedScrollbarInvisible(true);
	m_pMessage->SetMouseInputEnabled(true);
	m_pMessage->SetFgColor(Op4Gold);

	if (SteamAPI_IsAvailable())
	{
		m_pMessageHtml = new CClientMOTDHTML(this, "Message");
		m_pMessageHtml->SetVisible(false);
	}

	m_pOkButton = new CMotdOkButton(this, this, "ok");
	const wchar_t *okText = FindLocalized("CTFMenu_OK");
	if (!okText)
		okText = L"Ok";
	wchar_t okLabel[64];
	V_snwprintf(okLabel, 64, L"     %ls", okText);
	m_pOkButton->SetText(okLabel);

	if (vgui2::scheme())
	{
		vgui2::IScheme *scheme = vgui2::scheme()->GetIScheme(GetScheme());
		if (scheme)
			ApplySchemeSettings(scheme);
	}

	SetVisible(false);
}

CClientMOTD::~CClientMOTD()
{
	RemoveTempFile();
}

void CClientMOTD::ApplySchemeSettings(vgui2::IScheme *scheme)
{
	BaseClass::ApplySchemeSettings(scheme);
	if (!scheme)
		return;

	const vgui2::HFont fallbackFont = scheme->GetFont("Default");
	auto resolveFont = [scheme, fallbackFont](const char *name) {
		const vgui2::HFont font = scheme->GetFont(name);
		return font ? font : fallbackFont;
	};
	if (m_pTitleLabel)
		m_pTitleLabel->SetFont(resolveFont("CTFMenuTitle"));
	if (m_pMessage)
		m_pMessage->SetFont(resolveFont("CTFMenuBriefing"));
	if (m_pOkButton)
		m_pOkButton->SetFont(resolveFont("CTFMenuButton"));
}

void CClientMOTD::SetLabelText(const char *textEntryName, const wchar_t *text)
{
	vgui2::Panel *pChild = FindChildByName(textEntryName);

	if (pChild)
	{
		auto pLabel = dynamic_cast<vgui2::Label *>(pChild);

		if (pLabel)
			pLabel->SetText(text);
	}
}

bool CClientMOTD::IsURL(const char *str)
{
	//TODO: https support
	return strncmp(str, "http://", 7) == 0;
}

void CClientMOTD::PerformLayout()
{
	BaseClass::PerformLayout();

	int wide = 0;
	int tall = 0;
	GetSize(wide, tall);
	if (wide <= 0 || tall <= 0)
		return;

	const int windowX = ScaleX(112, wide);
	const int windowY = ScaleY(80, tall);
	const int windowWide = ScaleX(424, wide);
	const int windowTall = ScaleY(312, tall);

	m_pTitleLabel->SetBounds(windowX + ScaleX(16, wide), windowY + ScaleY(16, tall),
	                         windowWide - ScaleX(32, wide), ScaleY(34, tall));

	// OP4 reserves 48px above the text plus two 30px button rows below it.
	const int pad = ScaleX(16, wide);
	const int textX = windowX + pad;
	const int textY = windowY + ScaleY(48, tall);
	const int textWide = windowWide - pad * 2;
	const int textTall = windowTall - ScaleY(48 + 30 * 2, tall);
	m_pMessage->SetBounds(textX, textY, textWide, textTall);
	if (m_pMessageHtml)
		m_pMessageHtml->SetBounds(textX, textY, textWide, textTall);

	const int buttonWide = ScaleX(160, wide);
	const int buttonTall = ScaleY(30, tall);
	m_pOkButton->SetBounds(windowX + pad,
	                       windowY + windowTall - ScaleY(16, tall) - buttonTall,
	                       buttonWide, buttonTall);
}

void CClientMOTD::PaintBackground()
{
	BaseClass::PaintBackground();

	int wide = 0;
	int tall = 0;
	GetSize(wide, tall);
	if (wide <= 0 || tall <= 0)
		return;

	auto surface = vgui2::surface();
	// Full-screen shade while the player has not joined a team yet, matching
	// OP4's inverted VGUI1 alpha 100 used by CMenuPanel.
	surface->DrawSetColor(Color(0, 0, 0, 155));
	surface->DrawFilledRect(0, 0, wide, tall);

	const int windowX = ScaleX(112, wide);
	const int windowY = ScaleY(80, tall);
	const int windowWide = ScaleX(424, wide);
	const int windowTall = ScaleY(312, tall);
	surface->DrawSetColor(Op4Green);
	surface->DrawOutlinedRect(windowX, windowY, windowX + windowWide, windowY + windowTall);

	if (m_pOkButton)
	{
		int bx = 0, by = 0, bw = 0, bh = 0;
		m_pOkButton->GetBounds(bx, by, bw, bh);
		if (m_pOkButton->IsArmed())
		{
			surface->DrawSetColor(Op4ButtonFill);
			surface->DrawFilledRect(bx, by, bx + bw, by + bh);
		}
		surface->DrawSetColor(Op4ButtonBorder);
		surface->DrawOutlinedRect(bx, by, bx + bw, by + bh);
	}
}

void CClientMOTD::OnKeyCodeTyped(vgui2::KeyCode key)
{
	if (key == KEY_PAD_ENTER || key == KEY_ENTER || key == KEY_SPACE)
	{
		OnCommand("okay");
	}
	else if (key == KEY_ESCAPE)
	{
		// Do not dismiss the welcome panel without acknowledging it to the server.
		return;
	}
	else
	{
		if (m_iScoreBoardKey != KEY_NONE && m_iScoreBoardKey == key)
		{
			//TODO
			//if( !gViewPort->IsScoreBoardVisible() )
			{
				//g_pViewport->ShowBackGround( false );
				//g_pViewport->ShowScoreBoard();
				//SetVisible( false );
			}
		}
		else
		{
			BaseClass::OnKeyCodeTyped(key);
		}
	}
}

void CClientMOTD::OnCommand(const char *command)
{
	if (!Q_stricmp(command, "okay"))
	{
		RemoveTempFile();
		ShowPanel(false);

		// OP4 CTF's server handler opens the team menu after the welcome screen.
		gEngfuncs.pfnServerCmd("endmotd");
		return;
	}

	BaseClass::OnCommand(command);
}

void CClientMOTD::Activate(const char *title, const char *msg)
{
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

	m_pMessage->SetVisible(true);

	if (m_pMessageHtml)
		m_pMessageHtml->SetVisible(false);

	if (title && title[0])
	{
		wchar_t wtitle[256];
		g_pVGuiLocalize->ConvertANSIToUnicode(title, wtitle, sizeof(wtitle));
		m_pTitleLabel->SetText(wtitle);
	}
	else
		m_pTitleLabel->SetText("Half-Life");

	// Replace CRLF with LF and convert to wide string
	static char buf[8192];
	static wchar_t wbuf[4096];
	V_StrSubst(msg ? msg : "", "\r\n", "\n", buf, sizeof(buf));
	Q_UTF8ToWString(buf, wbuf, sizeof(wbuf), STRINGCONVERT_REPLACE);
	m_pMessage->SetText(wbuf);

	SetKeyBoardInputEnabled(true);
	SetMouseInputEnabled(true);
	InvalidateLayout(true, false);
	ShowPanel(true);
}

void CClientMOTD::ActivateHtml(const char *title, const char *msg)
{
	AssertMsg(m_pMessageHtml, "CClientMOTD::ActivateHtml on unsupported client");
	if (!m_pMessageHtml)
		return;

	char localURL[MAX_HTML_FILENAME_LENGTH + 7];

	m_pMessage->SetVisible(false);
	m_pMessageHtml->SetVisible(true);

	if (title && title[0])
	{
		wchar_t wtitle[256];
		g_pVGuiLocalize->ConvertANSIToUnicode(title, wtitle, sizeof(wtitle));
		m_pTitleLabel->SetText(wtitle);
	}
	else
		m_pTitleLabel->SetText("Half-Life");

	const char *pszURL = msg;

	if (!IsURL(msg))
	{
		pszURL = nullptr;

		RemoveTempFile();

		if (!strstr(msg, "img src=\"view-source:") && !strstr(msg, "<style>;@/*"))
		{
			FileHandle_t hFile = g_pFullFileSystem->Open(m_szTempFileName, "w+", "GAMECONFIG");

			if (hFile != FILESYSTEM_INVALID_HANDLE)
			{
				g_pFullFileSystem->Write(msg, strlen(msg), hFile);
				g_pFullFileSystem->Close(hFile);

				V_strcpy_safe(localURL, "file:///");

				const size_t uiURLLength = strlen(localURL);
				g_pFullFileSystem->GetLocalPath(m_szTempFileName, localURL + uiURLLength, sizeof(localURL) - uiURLLength);

				pszURL = localURL;
			}
		}
	}

	if (pszURL)
		m_pMessageHtml->OpenURL(pszURL, nullptr);

	if (m_iScoreBoardKey == KEY_NONE)
		m_iScoreBoardKey = g_pGameUIFuncs->GetVGUI2KeyCodeForBind("showscores");

	SetKeyBoardInputEnabled(true);
	SetMouseInputEnabled(true);
	InvalidateLayout(true, false);
	ShowPanel(true);
}

void CClientMOTD::Reset()
{
	if (m_pMessageHtml)
		m_pMessageHtml->OpenURL("", nullptr);
	m_pMessage->SetText("");
	m_pTitleLabel->SetText("");

	RemoveTempFile();

	ShowPanel(false);
}

void CClientMOTD::ShowPanel(bool state)
{
	if (BaseClass::IsVisible() == state)
		return;

	if (state)
	{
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

void CClientMOTD::RemoveTempFile()
{
	if (g_pFullFileSystem->FileExists(m_szTempFileName))
	{
		g_pFullFileSystem->RemoveFile(m_szTempFileName, "GAMECONFIG");
	}
}
