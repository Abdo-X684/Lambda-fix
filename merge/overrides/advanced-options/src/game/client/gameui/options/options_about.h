#ifndef CABOUTSUBOPTIONS_H
#define CABOUTSUBOPTIONS_H
#include <vgui_controls/PropertyPage.h>
#include "CGameVersion.h"

namespace vgui2
{
class Label;
class URLLabel;
}

class COptionsURLButton;
class CAboutDividerPanel;

class CAboutSubOptions : public vgui2::PropertyPage
{
	DECLARE_CLASS_SIMPLE(CAboutSubOptions, vgui2::PropertyPage);

public:
	CAboutSubOptions(vgui2::Panel *parent);
	~CAboutSubOptions();
	void PerformLayout() override;

private:
	CAboutDividerPanel *m_pDividerPanel = nullptr;
	vgui2::Label *m_pBHLLabel = nullptr;
	vgui2::Label *m_pVerLabel = nullptr;
	vgui2::Label *m_pMadeByLabel = nullptr;
	vgui2::URLLabel *m_pGitHubLink = nullptr;
	vgui2::URLLabel *m_pIssuesLink = nullptr;
	COptionsURLButton *m_pOSSCredits = nullptr;
	CGameVersion m_GameVer;

	void UpdateVersionLabel();
};

#endif
