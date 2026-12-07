#ifndef OPTIONS_MODELS_H
#define OPTIONS_MODELS_H
#include <vector>
#include <vgui_controls/PropertyPage.h>

namespace vgui2
{
class Button;
class ListPanel;
class Panel;
class ScrollBar;
class TextEntry;
}

class CCvarCheckButton;
class CCvarTextEntry;

class CModelSubOptions : public vgui2::PropertyPage
{
public:
	DECLARE_CLASS_SIMPLE(CModelSubOptions, vgui2::PropertyPage);

	CModelSubOptions(vgui2::Panel *parent);

	void OnCommand(const char *cmd) override;
	void OnResetData() override;
	void OnApplyChanges() override;

	// Layout overrides
	virtual void PerformLayout() override;
	virtual void OnMouseWheeled(int delta) override;

	// Sent by the vertical scroll bar when the player moves its slider.
	MESSAGE_FUNC_INT(OnScrollSliderMoved, "ScrollBarSliderMoved", position);

private:
	vgui2::ListPanel *m_pEnemyModels = nullptr;
	vgui2::Button *m_pAddEnemyModel = nullptr;
	vgui2::Button *m_pRemoveEnemyModel = nullptr;
	vgui2::Button *m_pRemoveAllEnemyModels = nullptr;
	vgui2::TextEntry *m_pNewEnemyModelName = nullptr;

	CCvarTextEntry *m_pTeamModel = nullptr;
	CCvarTextEntry *m_pEnemyColors = nullptr;
	CCvarTextEntry *m_pTeamColors = nullptr;
	CCvarCheckButton *m_pHideCorpses = nullptr;
	CCvarCheckButton *m_pLeftHand = nullptr;
	CCvarCheckButton *m_pAngledBob = nullptr;
	CCvarCheckButton *m_pNoShells = nullptr;
	CCvarCheckButton *m_pNoViewModel = nullptr;

	int m_iNewItemIdx = 0;

	// The property sheet gives the page a fixed height, so the lower
	// controls can end up outside the visible area. Every control of the
	// page is remembered here so the whole block can be moved up when the
	// player scrolls with the side scroll bar or the mouse wheel.
	// CRITICAL: m_iOriginalX/m_iOriginalY are recorded ONCE in SetupScroll()
	// and never updated. This prevents cumulative drift across repeated
	// PerformLayout() calls.
	struct SScrollableControl
	{
		vgui2::Panel *m_pPanel = nullptr;
		int m_iOriginalX = 0;
		int m_iOriginalY = 0;
	};

	std::vector<SScrollableControl> m_ScrollableControls;
	vgui2::ScrollBar *m_pScrollBar = nullptr;
	int m_iContentHeight = 0;
	int m_iScrollOffset = 0;
	int m_iMaxScroll = 0;
	bool m_bScrollSetupDone = false;

	void SetupScroll();
	void UpdateScrollRange();
	void SetScrollOffset(int offset);
	void ApplyScrollOffset();

	void ParseEnemyModels();
	void ApplyEnemyModels();
};

#endif
