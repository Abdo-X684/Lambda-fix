#ifndef CGENERALSUBOPTIONS_H
#define CGENERALSUBOPTIONS_H
#include <vgui_controls/PropertyPage.h>

namespace vgui2
{
class ComboBox;
class Label;
class Slider;
}

class CCvarTextEntry;
class CCvarColor;
class CCvarCheckButton;
class CCVarComboBox;

class CGeneralSubOptions : public vgui2::PropertyPage
{
	DECLARE_CLASS_SIMPLE(CGeneralSubOptions, vgui2::PropertyPage);

public:
	CGeneralSubOptions(vgui2::Panel *parent);

	virtual void PerformLayout();
	virtual void OnResetData();
	virtual void OnApplyChanges();

private:
	vgui2::Label *m_pFovLabel = nullptr;
	vgui2::Slider *m_pFovSlider = nullptr;
	CCvarTextEntry *m_pFovValue = nullptr;
	int m_iAutoFovShown = 0;

	int m_InputMethodItems[3];
	vgui2::ComboBox *m_pInputMethodBox = nullptr;
	vgui2::Label *m_pRawInputLabel = nullptr;

	CCvarCheckButton *m_pAutoJump = nullptr;
	CCvarCheckButton *m_pNightVisionOverlay = nullptr;
	CCvarCheckButton *m_pObjectBoost = nullptr;
	CCvarCheckButton *m_pShowMapTriggers = nullptr;
	vgui2::Label *m_pBhopCapLabel = nullptr;
	CCVarComboBox *m_pBhopCapBox = nullptr;

	MESSAGE_FUNC_PARAMS(OnSliderMoved, "SliderMoved", kv);
	MESSAGE_FUNC_PARAMS(OnCvarTextChanged, "CvarTextChanged", kv);

	const wchar_t *GetItemText(const char *token, bool isRecommended);
};

#endif
