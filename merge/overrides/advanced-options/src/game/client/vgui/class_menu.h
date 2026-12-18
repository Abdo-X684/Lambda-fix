#ifndef VGUI_CLASS_MENU_H
#define VGUI_CLASS_MENU_H

#include <vgui_controls/Frame.h>
#include "IViewportPanel.h"

namespace vgui2
{
class Button;
class Panel;
}

class CTGAImage;

class CClassMenu : public vgui2::Frame, public IViewportPanel
{
public:
	DECLARE_CLASS_SIMPLE(CClassMenu, Frame);

	CClassMenu();
	~CClassMenu() override;

	void Activate(int teamNumber);
	void OnCommand(const char *command) override;
	void OnKeyCodeTyped(vgui2::KeyCode code) override;

	const char *GetName() override;
	void Reset() override;
	void ShowPanel(bool state) override;
	vgui2::VPANEL GetVPanel() override;
	bool IsVisible() override;
	void SetParent(vgui2::VPANEL parent) override;

private:
	void SelectCharacter(int character);
	vgui2::Button *m_pCharacterButtons[7]{};
	vgui2::Panel *m_pPortraitPanels[7]{};
	CTGAImage *m_pPortraits[2][7]{};
	vgui2::Button *m_pCancelButton = nullptr;
	int m_iTeamNumber = 0;
};

#endif
