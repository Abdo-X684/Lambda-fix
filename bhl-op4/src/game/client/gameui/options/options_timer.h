#ifndef CTIMERSUBOPTIONS_H
#define CTIMERSUBOPTIONS_H
#include <vgui_controls/PropertyPage.h>

namespace vgui2
{
class Button;
class Label;
class Panel;
}

class CCvarCheckButton;
class CCvarColor;
class CTimerPreviewPanel;

class CTimerSubOptions : public vgui2::PropertyPage
{
	DECLARE_CLASS_SIMPLE(CTimerSubOptions, vgui2::PropertyPage);

public:
	CTimerSubOptions(vgui2::Panel *parent);
	virtual void ApplySchemeSettings(vgui2::IScheme *pScheme);
	virtual void OnThink();
	virtual void OnResetData();
	virtual void OnApplyChanges();
	virtual void OnCommand(const char *command);

private:
	void UpdatePreviewColor();

	vgui2::Panel *m_pOptionsPanel = nullptr;
	CTimerPreviewPanel *m_pPreviewPanel = nullptr;
	CCvarCheckButton *m_pShowTimer = nullptr;
	CCvarCheckButton *m_pStartCampaign = nullptr;
	CCvarCheckButton *m_pStartOf1a1 = nullptr;
	CCvarCheckButton *m_pStopGeneWorm = nullptr;
	CCvarCheckButton *m_pPauseOnEscape = nullptr;
	CCvarColor *m_pColorCvar = nullptr;
	vgui2::Button *m_pResetButton = nullptr;
	vgui2::Button *m_pStartButton = nullptr;
	vgui2::Button *m_pStopButton = nullptr;
};

#endif
