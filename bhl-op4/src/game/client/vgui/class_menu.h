#ifndef VGUI_CLASS_MENU_H
#define VGUI_CLASS_MENU_H

#include <vgui_controls/Panel.h>
#include "IViewportPanel.h"

namespace vgui2
{
class Button;
class Label;
class Panel;
class RichText;
class IScheme;
}

class CTGAImage;

class CClassMenu : public vgui2::Panel, public IViewportPanel
{
public:
	DECLARE_CLASS_SIMPLE(CClassMenu, Panel);

	CClassMenu();
	~CClassMenu() override;

	void Activate(int teamNumber);
	bool SlotInput(int slot);
	void OnCommand(const char *command) override;
	void OnKeyCodeTyped(vgui2::KeyCode code) override;
	void ApplySchemeSettings(vgui2::IScheme *scheme) override;
	void PerformLayout() override;
	void PaintBackground() override;

	// Called by class buttons when the mouse or keyboard changes the highlight.
	void PreviewCharacter(int character);

	const char *GetName() override;
	void Reset() override;
	void ShowPanel(bool state) override;
	vgui2::VPANEL GetVPanel() override;
	bool IsVisible() override;
	void SetParent(vgui2::VPANEL parent) override;

private:
	void SelectCharacter(int character);
	void UpdateCharacterLabels();
	void LoadCharacterDetails(int character);

	vgui2::Button *m_pCharacterButtons[7]{};
	vgui2::Panel *m_pPreviewImagePanel = nullptr;
	vgui2::Label *m_pTitleLabel = nullptr;
	vgui2::Label *m_pCharacterTitle = nullptr;
	vgui2::RichText *m_pDescription = nullptr;
	CTGAImage *m_pPreviewImage = nullptr;
	vgui2::Button *m_pCancelButton = nullptr;
	int m_iTeamNumber = 0;
	int m_iPreviewCharacter = 0;
};

#endif
