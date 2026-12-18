#include <algorithm>
#include <cmath>
#include <vgui/IImage.h>
#include <vgui/ISurface.h>
#include "sel_circle_panel.h"
#include "../color_picker.h"
#include "hud.h"
#include "client_vgui.h"

namespace colorpicker
{

//----------------------------------------------------------
// colorpicker::CSelCircleImage
//----------------------------------------------------------
class CSelCircleImage : public vgui2::IImage
{
public:
	CSelCircleImage()
	{
		m_wide = CIRCLE_SIZE;
		m_tall = CIRCLE_SIZE;
		m_Color = Color(255, 0, 0, 255);

	}

	// Call to Paint the image
	// Image will draw within the current panel context at the specified position
	virtual void Paint()
	{
		int posX = m_nX + m_offX;
		int posY = m_nY + m_offY;

		// Draw the selector directly instead of depending on optional circle_bg/
		// circle_fg image files, which are absent from some addon installations.
		// Contrasting rings stay visible over both bright and dark picker colors.
		auto drawRing = [](int centerX, int centerY, int radius, Color color) {
			constexpr int SEGMENTS = 32;
			constexpr float TWO_PI = 6.2831853071795864769f;
			auto *surface = vgui2::surface();
			surface->DrawSetColor(color);
			for (int i = 0; i < SEGMENTS; ++i)
			{
				const float a0 = (TWO_PI * i) / SEGMENTS;
				const float a1 = (TWO_PI * (i + 1)) / SEGMENTS;
				const int x0 = centerX + static_cast<int>(std::lround(std::cos(a0) * radius));
				const int y0 = centerY + static_cast<int>(std::lround(std::sin(a0) * radius));
				const int x1 = centerX + static_cast<int>(std::lround(std::cos(a1) * radius));
				const int y1 = centerY + static_cast<int>(std::lround(std::sin(a1) * radius));
				surface->DrawLine(x0, y0, x1, y1);
			}
		};

		const int centerX = posX + m_wide / 2;
		const int centerY = posY + m_tall / 2;
		drawRing(centerX, centerY, std::max(2, m_wide / 2 - 1), Color(0, 0, 0, 255));
		drawRing(centerX, centerY, std::max(1, m_wide / 2 - 3), Color(255, 255, 255, 255));
		vgui2::surface()->DrawSetColor(m_Color);
		vgui2::surface()->DrawFilledRect(centerX - 1, centerY - 1, centerX + 2, centerY + 2);
	}

	// Set the position of the image
	virtual void SetPos(int x, int y)
	{
		m_nX = x;
		m_nY = y;
	}

	virtual void SetOffset(int x, int y)
	{
		m_offX = x;
		m_offY = y;
	}

	// Gets the size of the content
	virtual void GetContentSize(int &wide, int &tall)
	{
		wide = m_wide;
		tall = m_tall;
	}

	// Get the size the image will actually draw in (usually defaults to the content size)
	virtual void GetSize(int &wide, int &tall)
	{
		GetContentSize(wide, tall);
	}

	// Sets the size of the image
	virtual void SetSize(int wide, int tall)
	{
		m_wide = wide;
		m_tall = tall;
	}

	// Set the draw color
	virtual void SetColor(Color col)
	{
		m_Color = col;
	}

	virtual int GetWide()
	{
		return m_wide;
	}

	virtual int GetTall()
	{
		return m_tall;
	}

protected:
	Color m_Color;
	int m_nX = 0, m_nY = 0;
	int m_wide = 0, m_tall = 0;
	int m_offX = 0, m_offY = 0;

};

}

//----------------------------------------------------------
// colorpicker::CSelCirclePanel
//----------------------------------------------------------
colorpicker::CSelCirclePanel::CSelCirclePanel(vgui2::Panel *pParent, const char *panelName)
    : vgui2::ImagePanel(pParent, panelName)
{
	m_pImage = new CSelCircleImage();
	SetImage(m_pImage);
}

colorpicker::CSelCirclePanel::~CSelCirclePanel()
{
	SetImage(static_cast<vgui2::IImage *>(nullptr));
	delete m_pImage;
	m_pImage = nullptr;
}

void colorpicker::CSelCirclePanel::ApplySchemeSettings(vgui2::IScheme *pScheme)
{
	BaseClass::ApplySchemeSettings(pScheme);
	SetSize(CIRCLE_SIZE, CIRCLE_SIZE);
}
