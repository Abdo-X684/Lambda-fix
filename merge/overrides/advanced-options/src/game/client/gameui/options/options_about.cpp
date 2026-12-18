#include <string>
#include <vector>
#include <FileSystem.h>
#include <tier1/strtools.h>
#include <vgui/ILocalize.h>
#include <vgui/ISurface.h>
#include <vgui_controls/Label.h>
#include <vgui_controls/Panel.h>
#include <vgui_controls/URLLabel.h>
#include <vgui_controls/Frame.h>
#include <vgui_controls/RichText.h>
#include <appversion.h>
#include <bhl_urls.h>
#include "client_vgui.h"
#include "options_about.h"

// A low-key separator keeps the version footer visually distinct without a logo.
class CAboutDividerPanel : public vgui2::Panel
{
public:
	DECLARE_CLASS_SIMPLE(CAboutDividerPanel, vgui2::Panel);

	CAboutDividerPanel(vgui2::Panel *parent, const char *name)
	    : BaseClass(parent, name)
	{
		SetPaintBackgroundEnabled(false);
		SetMouseInputEnabled(false);
		SetKeyBoardInputEnabled(false);
	}

	void Paint() override
	{
		vgui2::surface()->DrawSetColor(Color(67, 81, 88, 255));
		vgui2::surface()->DrawFilledRect(0, 0, GetWide(), GetTall());
	}
};

class COptionsOSSCreditsDialog : public vgui2::Frame
{
public:
	DECLARE_CLASS_SIMPLE(COptionsOSSCreditsDialog, vgui2::Frame);

	COptionsOSSCreditsDialog(vgui2::Panel *pParent, const char *name)
	    : BaseClass(pParent, name)
	{
		SetTitle("#BHL_AdvOptions_About_OSSCredits", true);
		SetSize(640, 480);
		m_pText = new vgui2::RichText(this, "Text");

		FileHandle_t fh = g_pFullFileSystem->Open(VGUI2_ROOT_DIR "resource/open_source_software.txt", "r");
		if (fh == FILESYSTEM_INVALID_HANDLE)
		{
			Error("Failed to open open_source_software.txt");
			m_pText->SetText("Failed to open open_source_software.txt");
			return;
		}

		int size = g_pFullFileSystem->Size(fh);
		std::vector<char> buf(size + 1);
		size = g_pFullFileSystem->Read(buf.data(), size, fh);
		g_pFullFileSystem->Close(fh);
		buf[size] = '\0';

		std::vector<wchar_t> wbuf(size + 1);
		Q_UTF8ToWString(buf.data(), wbuf.data(), wbuf.size() * sizeof(wchar_t));
		m_pText->SetText(wbuf.data());
	}

	void PerformLayout() override
	{
		BaseClass::PerformLayout();

		int x, y, wide, tall;
		GetClientArea(x, y, wide, tall);
		m_pText->SetBounds(x, y, wide, tall);
	}

private:
	vgui2::RichText *m_pText = nullptr;
};

class COptionsURLButton : public vgui2::URLLabel
{
public:
	DECLARE_CLASS_SIMPLE(COptionsURLButton, vgui2::URLLabel);

	COptionsURLButton(vgui2::Panel *pParent, const char *name, const char *text)
	    : BaseClass(pParent, name, text, "")
	{
	}

	void OnMousePressed(vgui2::MouseCode code) override
	{
		if (code == vgui2::MOUSE_LEFT)
		{
			if (!m_pDialog)
				m_pDialog = new COptionsOSSCreditsDialog(this, "OSSCreditsDialog");

			m_pDialog->MoveToCenterOfScreen();
			m_pDialog->Activate();
		}
	}

private:
	COptionsOSSCreditsDialog *m_pDialog = nullptr;
};

CAboutSubOptions::CAboutSubOptions(vgui2::Panel *parent)
    : BaseClass(parent, "AboutSubOptions")
{
	SetSize(100, 100); // Silence "parent not sized yet" warning

	m_pDividerPanel = new CAboutDividerPanel(this, "AboutDividerPanel");
	m_pBHLLabel = new vgui2::Label(this, "BHLLabel", "#BHL_AdvOptions_About_BHL");
	m_pVerLabel = new vgui2::Label(this, "VerLabel", "?");
	m_pMadeByLabel = new vgui2::Label(this, "MadeByLabel", "#BHL_AdvOptions_About_MadeBy");
	m_pGitHubLink = new vgui2::URLLabel(this, "GitHubLink", "#BHL_AdvOptions_About_Homepage", BHL_GITHUB_URL);
	m_pIssuesLink = new vgui2::URLLabel(this, "IssuesLink", "#BHL_AdvOptions_About_Issues", BHL_ISSUES_URL);
	m_pOSSCredits = new COptionsURLButton(this, "OSSCredits", "#BHL_AdvOptions_About_OSSCredits");

	m_GameVer = CGameVersion(APP_VERSION);
	LoadControlSettings(VGUI2_ROOT_DIR "resource/options/AboutSubOptions.res");
}

CAboutSubOptions::~CAboutSubOptions() = default;

void CAboutSubOptions::PerformLayout()
{
	BaseClass::PerformLayout();

	m_pBHLLabel->SetBounds(16, 14, 472, 32);
	m_pGitHubLink->SetBounds(16, 68, 472, 26);
	m_pIssuesLink->SetBounds(16, 102, 472, 26);
	m_pMadeByLabel->SetBounds(16, 148, 472, 26);
	m_pOSSCredits->SetBounds(16, 184, 472, 30);
	m_pDividerPanel->SetBounds(16, 248, 472, 1);
	m_pVerLabel->SetBounds(GetWide() - 138, GetTall() - 36, 122, 20);
	m_pBHLLabel->SetFgColor(Color(0, 160, 0, 255));
	m_pVerLabel->SetFgColor(Color(165, 174, 178, 255));

	UpdateVersionLabel();
}

void CAboutSubOptions::UpdateVersionLabel()
{
	wchar_t wbuf[128];
	// APP_VERSION is the release string used by the package itself. Do not
	// rebuild it from CGameVersion: that appends source/branch metadata and
	// previously produced duplicate prerelease suffixes ("beta-beta").
	std::string displayVersion = APP_VERSION;
	const auto betaTag = displayVersion.find("-beta");
	if (betaTag != std::string::npos)
		displayVersion.replace(betaTag, 5, " (beta)");

	g_pVGuiLocalize->ConvertANSIToUnicode(displayVersion.c_str(), wbuf, sizeof(wbuf));
	m_pVerLabel->SetText(wbuf);
}
