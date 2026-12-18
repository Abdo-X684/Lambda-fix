#ifndef CADVOPTIONSDIALOG_H
#define CADVOPTIONSDIALOG_H

#include <vgui/VGUI2.h>
#include <vgui_controls/PropertyDialog.h>

class CAdvOptionsDialog : public vgui2::PropertyDialog
{
public:
	DECLARE_CLASS_SIMPLE(CAdvOptionsDialog, vgui2::PropertyDialog);

	CAdvOptionsDialog(vgui2::Panel *pParent);

	bool PreloadNextPage();
	void Activate();
	void MarkApplyButtonDirty();
	virtual void OnCommand(const char *command);

private:
	MESSAGE_FUNC_PARAMS(OnTextChanged, "TextChanged", kv);
	MESSAGE_FUNC_PARAMS(OnCvarTextChanged, "CvarTextChanged", kv);
	MESSAGE_FUNC_PARAMS(OnCheckButtonChecked, "CheckButtonChecked", kv);
	MESSAGE_FUNC_PARAMS(OnSliderMoved, "SliderMoved", kv);
	MESSAGE_FUNC_PARAMS(OnColorPicked, "ColorPicked", kv);
	MESSAGE_FUNC_PARAMS(OnItemSelected, "ItemSelected", kv);
	MESSAGE_FUNC_PARAMS(OnMenuItemSelected, "MenuItemSelected", kv);

	vgui2::Panel *m_pDeferredPages[5] = {};
	int m_iNextPageToPreload = 0;
};

#endif
