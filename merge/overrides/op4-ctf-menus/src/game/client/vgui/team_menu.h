#ifndef VGUI_TEAM_MENU_H
#define VGUI_TEAM_MENU_H

#include <vgui_controls/Panel.h>
#include "IViewportPanel.h"

#define MAX_TEAMS_IN_MENU 4

namespace vgui2
{
class Button;
class IScheme;
class Label;
class RichText;
}

class CTeamMenu : public vgui2::Panel, public IViewportPanel
{
public:
	DECLARE_CLASS_SIMPLE(CTeamMenu, Panel);

	CTeamMenu();
	virtual ~CTeamMenu();

	void OnCommand(const char *pCommand) override;
	void OnKeyCodeTyped(vgui2::KeyCode code) override;
	void OnThink() override;
	void PaintBackground() override;
	void PerformLayout() override;
	void ApplySchemeSettings(vgui2::IScheme *scheme) override;

	void Update();
	void Activate();
	bool SlotInput(int iSlot);
	void ShowTeamFull(bool show);
	void PreviewButton(int slot);

	//IViewportPanel overrides
	const char *GetName() override;
	void Reset() override;
	void ShowPanel(bool state) override;
	vgui2::VPANEL GetVPanel() override;
	bool IsVisible() override;
	void SetParent(vgui2::VPANEL parent) override;

private:
	vgui2::Button *m_pTeamButtons[MAX_TEAMS_IN_MENU + 1] = {};
	vgui2::Button *m_pAutoAssignButton = nullptr;
	vgui2::Button *m_pSpectateButton = nullptr;
	vgui2::Button *m_pCancelButton = nullptr;
	vgui2::Label *m_pTitleLabel = nullptr;
	vgui2::Label *m_pMapTitle = nullptr;
	vgui2::RichText *m_pBriefingText = nullptr;
	vgui2::RichText *m_pTeamFullText = nullptr;
	bool m_bUpdatedMapName = false;
	int m_iArmedSlot = 1;
	float m_flTeamFullReset = 0.0f;
};

#endif
