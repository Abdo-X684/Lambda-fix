#include <algorithm>
#include <cmath>
#include <cstring>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <map>
#include <string>
#include <utility>
#include <vector>
#include <FileSystem.h>
#include <vgui/ISurface.h>
#include <vgui_controls/Button.h>
#include <vgui_controls/Label.h>
#include <vgui_controls/Panel.h>
#include "client_vgui.h"
#include "cl_util.h"
#include "cvar_check_button.h"
#include "cvar_color.h"
#include "gameui/gameui_viewport.h"
#include "hud.h"
#include "hud_renderer.h"
#include "options_timer.h"

namespace
{
const char kPreviewTimerText[] = "6:18.742";

int GetPreviewTargetRes()
{
	const int userScale = static_cast<int>(std::lround(gEngfuncs.pfnGetCvarFloat("hud_scale")));
	if (userScale >= 1 && userScale <= 4)
	{
		static const int resByScale[] = { 0, 320, 640, 1280, 2560 };
		return resByScale[userScale];
	}

	SCREENINFO screenInfo = {};
	screenInfo.iSize = sizeof(screenInfo);
	if (GetScreenInfo(&screenInfo) && screenInfo.iHeight > 0)
	{
		if (screenInfo.iHeight >= 1920)
			return 2560;
		if (screenInfo.iHeight >= 960)
			return 1280;
		if (screenInfo.iHeight >= 480)
			return 640;
		return 320;
	}

	return 640;
}
} // namespace

namespace
{
struct SpriteSheet
{
	int width = 0;
	int height = 0;
	int texFormat = 0;
	bool ok = false;
	std::vector<unsigned char> pixels;
	std::vector<unsigned char> palette;
};

int ReadSpriteInt(const std::vector<unsigned char> &data, size_t offset)
{
	if (offset + 4 > data.size())
		return 0;
	return static_cast<int>(static_cast<std::uint32_t>(data[offset]) |
	    (static_cast<std::uint32_t>(data[offset + 1]) << 8) |
	    (static_cast<std::uint32_t>(data[offset + 2]) << 16) |
	    (static_cast<std::uint32_t>(data[offset + 3]) << 24));
}

unsigned int ReadSpriteShort(const std::vector<unsigned char> &data, size_t offset)
{
	if (offset + 2 > data.size())
		return 0;
	return static_cast<unsigned int>(data[offset]) | (static_cast<unsigned int>(data[offset + 1]) << 8);
}

bool ReadGameFile(const char *path, std::vector<unsigned char> &data)
{
	if (!g_pFullFileSystem || !path || !*path)
		return false;

	FileHandle_t file = g_pFullFileSystem->Open(path, "rb");
	if (!file)
		return false;

	const int length = g_pFullFileSystem->Size(file);
	if (length <= 0 || length > 32 * 1024 * 1024)
	{
		g_pFullFileSystem->Close(file);
		return false;
	}

	data.resize(static_cast<size_t>(length));
	const int bytesRead = g_pFullFileSystem->Read(data.data(), length, file);
	g_pFullFileSystem->Close(file);
	if (bytesRead <= 0)
	{
		data.clear();
		return false;
	}
	data.resize(static_cast<size_t>(bytesRead));
	return true;
}

bool DecodeSpriteSheet(const char *path, SpriteSheet &sheet)
{
	std::vector<unsigned char> data;
	if (!ReadGameFile(path, data) || data.size() < 42)
		return false;
	if (data[0] != 'I' || data[1] != 'D' || data[2] != 'S' || data[3] != 'P')
		return false;
	if (ReadSpriteInt(data, 4) != 2)
		return false;

	const int texFormat = ReadSpriteInt(data, 12);
	const int numFrames = ReadSpriteInt(data, 28);
	const unsigned int palSize = ReadSpriteShort(data, 40);
	if (numFrames <= 0 || palSize == 0)
		return false;

	const size_t palOffset = 42;
	const size_t palBytes = static_cast<size_t>(palSize) * 3;
	if (palOffset + palBytes > data.size())
		return false;

	size_t frameOffset = palOffset + palBytes;
	const int frameType = ReadSpriteInt(data, frameOffset);
	frameOffset += 4;
	if (frameType == 1)
	{
		const int groupFrames = ReadSpriteInt(data, frameOffset);
		if (groupFrames <= 0)
			return false;
		frameOffset += 4 + static_cast<size_t>(groupFrames) * 4;
	}
	else if (frameType != 0)
	{
		return false;
	}

	if (frameOffset + 16 > data.size())
		return false;
	const int frameWide = ReadSpriteInt(data, frameOffset + 8);
	const int frameTall = ReadSpriteInt(data, frameOffset + 12);
	frameOffset += 16;
	if (frameWide <= 0 || frameTall <= 0)
		return false;
	const size_t pixelCount = static_cast<size_t>(frameWide) * static_cast<size_t>(frameTall);
	if (pixelCount > data.size() - frameOffset)
		return false;

	sheet.width = frameWide;
	sheet.height = frameTall;
	sheet.texFormat = texFormat;
	sheet.pixels.assign(data.begin() + frameOffset, data.begin() + frameOffset + pixelCount);
	sheet.palette.assign(data.begin() + palOffset, data.begin() + palOffset + palBytes);
	sheet.ok = true;
	return true;
}

unsigned char SpritePixelAlpha(const SpriteSheet &sheet, unsigned char index)
{
	// SPR_INDEXALPHA stores the opacity in the palette index (0 = clear).
	if (sheet.texFormat == 2)
		return index;
	// SPR_ALPHTEST / normal sprites use index 255 as the transparent color.
	if (index == 255)
		return 0;

	const size_t palIndex = static_cast<size_t>(index) * 3;
	if (palIndex + 2 < sheet.palette.size())
	{
		const unsigned char r = sheet.palette[palIndex];
		const unsigned char g = sheet.palette[palIndex + 1];
		const unsigned char b = sheet.palette[palIndex + 2];
		return (std::max)(r, (std::max)(g, b));
	}
	return 255;
}
} // namespace

class CTimerPreviewPanel : public vgui2::Panel
{
public:
	using BaseClass = vgui2::Panel;

	CTimerPreviewPanel(vgui2::Panel *parent, const char *panelName)
	    : BaseClass(parent, panelName)
	{
		SetPaintBackgroundEnabled(true);
		for (int &texture : m_iDigitTextures)
			texture = vgui2::surface()->CreateNewTextureID(true);
	}

	~CTimerPreviewPanel() override
	{
		if (!vgui2::surface())
			return;
		for (int texture : m_iDigitTextures)
		{
			if (texture != -1)
				vgui2::surface()->DeleteTextureByID(texture);
		}
	}

	void SetTimerColor(Color color)
	{
		if (m_Color.r() == color.r() && m_Color.g() == color.g() && m_Color.b() == color.b())
			return;

		m_Color = color;
		Repaint();
	}

	void PaintBackground() override
	{
		BaseClass::PaintBackground();

		if (!EnsureDigitsLoaded())
			return;

		const wrect_t &cellRect = m_rcDigits[0];
		const float cellWide = static_cast<float>(cellRect.right - cellRect.left);
		const float cellTall = static_cast<float>(cellRect.bottom - cellRect.top);
		if (cellWide <= 0.0f || cellTall <= 0.0f)
			return;

		const int panelWide = GetWide();
		const int panelTall = GetTall();
		if (panelWide <= 0 || panelTall <= 0)
			return;

		const int charCount = static_cast<int>(strlen(kPreviewTimerText));
		const float paddingX = 12.0f;
		const float paddingY = 10.0f;
		float scale = 1.0f;
		const float nativeWide = cellWide * charCount;
		const float maxWide = panelWide - paddingX * 2.0f;
		const float maxTall = panelTall - paddingY * 2.0f;
		if (nativeWide > maxWide)
			scale = maxWide / nativeWide;
		if (cellTall * scale > maxTall)
			scale = maxTall / cellTall;
		if (scale <= 0.0f)
			return;

		const float drawCellWide = cellWide * scale;
		const float startX = (static_cast<float>(panelWide) - nativeWide * scale) * 0.5f;
		const float startY = (static_cast<float>(panelTall) - cellTall * scale) * 0.5f;

		// Same dot placement as the in-game HUD timer, scaled with the digits.
		const float baseDotSize = (ScreenWidth > 0 && ScreenWidth < 640) ? 3.0f : 6.0f;
		const float dotSize = baseDotSize * scale;
		const float dotOffsetX = ((cellWide - 6.0f) * 0.5f + 1.0f) * scale;
		const float dotTopOffset = 2.0f * scale;
		const float dotBottomOffset = (cellTall - 5.0f) * scale;

		vgui2::surface()->DrawSetColor(Color(m_Color.r(), m_Color.g(), m_Color.b(), 255));
		float x = startX;
		for (int i = 0; i < charCount; ++i, x += drawCellWide)
		{
			const char c = kPreviewTimerText[i];
			if (c != '.' && c != ':')
				continue;

			const int dotX = static_cast<int>(std::lround(x + dotOffsetX));
			const int dotSizeInt = (dotSize >= 1.0f) ? static_cast<int>(std::lround(dotSize)) : 1;
			const int topY = static_cast<int>(std::lround(startY + dotTopOffset));
			const int bottomY = static_cast<int>(std::lround(startY + dotBottomOffset));
			if (c == ':')
				vgui2::surface()->DrawFilledRect(dotX, topY, dotX + dotSizeInt, topY + dotSizeInt);
			const int bottomDotY = bottomY - ((c == ':') ? static_cast<int>(std::lround(2.0f * scale)) : 0);
			vgui2::surface()->DrawFilledRect(dotX, bottomDotY, dotX + dotSizeInt, bottomDotY + dotSizeInt);
		}

		vgui2::surface()->DrawSetColor(Color(m_Color.r(), m_Color.g(), m_Color.b(), 255));
		x = startX;
		for (int i = 0; i < charCount; ++i, x += drawCellWide)
		{
			const char c = kPreviewTimerText[i];
			if (c < '0' || c > '9')
				continue;

			const int digit = c - '0';
			const int digitWide = m_rcDigits[digit].right - m_rcDigits[digit].left;
			const int digitTall = m_rcDigits[digit].bottom - m_rcDigits[digit].top;
			const int left = static_cast<int>(std::lround(x));
			int right = static_cast<int>(std::lround(x + static_cast<float>(digitWide) * scale));
			int bottom = static_cast<int>(std::lround(startY + static_cast<float>(digitTall) * scale));
			const int top = static_cast<int>(std::lround(startY));
			if (right <= left)
				right = left + 1;
			if (bottom <= top)
				bottom = top + 1;
			vgui2::surface()->DrawSetTexture(m_iDigitTextures[digit]);
			vgui2::surface()->DrawTexturedRect(left, top, right, bottom);
		}
	}

private:
	bool EnsureDigitsLoaded()
	{
		const int targetRes = GetPreviewTargetRes();
		if (m_bDigitsLoaded && m_iLoadedRes == targetRes)
			return true;

		int spriteCount = 0;
		client_sprite_t *spriteList = SPR_GetList("sprites/hud.txt", &spriteCount);
		if (!spriteList || spriteCount <= 0)
		{
			std::free(spriteList);
			return false;
		}

		int candidates[8] = {};
		int candidateCount = 0;
		auto addCandidate = [&](int res)
		{
			if (res <= 0)
				return;
			for (int i = 0; i < candidateCount; ++i)
			{
				if (candidates[i] == res)
					return;
			}
			if (candidateCount < static_cast<int>(sizeof(candidates) / sizeof(candidates[0])))
				candidates[candidateCount++] = res;
		};

		addCandidate(targetRes);
		addCandidate(640);
		for (int i = 0; i < spriteCount; ++i)
		{
			if (!stricmp(spriteList[i].szName, "number_0"))
				addCandidate(spriteList[i].iRes);
		}

		client_sprite_t selected[10] = {};
		bool found = false;
		for (int ci = 0; ci < candidateCount && !found; ++ci)
		{
			const int res = candidates[ci];
			bool ok = true;
			for (int digit = 0; digit < 10; ++digit)
			{
				char name[32];
				snprintf(name, sizeof(name), "number_%d", digit);

				const client_sprite_t *entry = nullptr;
				for (int i = 0; i < spriteCount; ++i)
				{
					if (spriteList[i].iRes == res && !stricmp(spriteList[i].szName, name))
					{
						entry = &spriteList[i];
						break;
					}
				}

				if (!entry || !entry->szSprite[0])
				{
					ok = false;
					break;
				}
				selected[digit] = *entry;
			}
			if (ok)
				found = true;
		}
		std::free(spriteList);
		if (!found)
			return false;

		std::map<std::string, SpriteSheet> sheets;
		bool ok = true;
		for (int digit = 0; digit < 10 && ok; ++digit)
		{
			const client_sprite_t &entry = selected[digit];
			const wrect_t &rc = entry.rc;
			const int wide = rc.right - rc.left;
			const int tall = rc.bottom - rc.top;
			if (wide <= 0 || tall <= 0)
			{
				ok = false;
				break;
			}

			char path[256];
			snprintf(path, sizeof(path), "sprites/%s.spr", entry.szSprite);
			auto sheetIt = sheets.find(path);
			if (sheetIt == sheets.end())
			{
				SpriteSheet sheet;
				if (!DecodeSpriteSheet(path, sheet))
				{
					ok = false;
					break;
				}
				sheetIt = sheets.emplace(path, std::move(sheet)).first;
			}
			const SpriteSheet &sheet = sheetIt->second;
			if (rc.left < 0 || rc.top < 0 || rc.right > sheet.width || rc.bottom > sheet.height)
			{
				ok = false;
				break;
			}

			std::vector<unsigned char> rgba(static_cast<size_t>(wide) * static_cast<size_t>(tall) * 4);
			for (int y = 0; y < tall; ++y)
			{
				for (int x = 0; x < wide; ++x)
				{
					const unsigned char index = sheet.pixels[static_cast<size_t>(rc.top + y) * sheet.width + static_cast<size_t>(rc.left + x)];
					const unsigned char alpha = SpritePixelAlpha(sheet, index);
					unsigned char *out = &rgba[(static_cast<size_t>(y) * wide + x) * 4];
					out[0] = 255;
					out[1] = 255;
					out[2] = 255;
					out[3] = alpha;
				}
			}
			vgui2::surface()->DrawSetTextureRGBA(m_iDigitTextures[digit], rgba.data(), wide, tall, true, true);
			m_rcDigits[digit] = rc;
		}

		if (!ok)
		{
			memset(m_rcDigits, 0, sizeof(m_rcDigits));
			return false;
		}

		m_bDigitsLoaded = true;
		m_iLoadedRes = targetRes;
		return true;
	}

	int m_iDigitTextures[10] = { -1, -1, -1, -1, -1, -1, -1, -1, -1, -1 };
	wrect_t m_rcDigits[10] = {};
	bool m_bDigitsLoaded = false;
	int m_iLoadedRes = 0;
	Color m_Color = Color(255, 160, 0, 255);
};

CTimerSubOptions::CTimerSubOptions(vgui2::Panel *parent)
    : BaseClass(parent, "TimerSubOptions")
{
	SetSize(100, 100); // Silence "parent not sized yet" warning

	m_pOptionsPanel = new vgui2::Panel(this, "OptionsPanel");
	m_pOptionsPanel->SetBounds(18, 18, 246, 270);
	m_pOptionsPanel->SetPaintBackgroundEnabled(true);

	m_pPreviewPanel = new CTimerPreviewPanel(this, "PreviewPanel");
	m_pPreviewPanel->SetBounds(282, 18, 204, 120);

	new vgui2::Label(this, "OptionsHeading", "#BHL_Timer_Title");
	new vgui2::Label(this, "AutoStartHeading", "#BHL_Timer_AutoStartHeading");
	new vgui2::Label(this, "BehaviorHeading", "#BHL_Timer_BehaviorHeading");
	new vgui2::Label(this, "HintLabel", "#BHL_Timer_Hint");

	m_pShowTimer = new CCvarCheckButton(this, "ShowTimer", "#BHL_Timer_ShowTimer", "hud_run_timer");
	m_pStartCampaign = new CCvarCheckButton(this, "StartCampaign", "#BHL_Timer_StartCampaign", "cl_run_start_campaign");
	m_pStartOf1a1 = new CCvarCheckButton(this, "StartOf1a1", "#BHL_Timer_StartOf1a1", "cl_run_start_of1a1");
	m_pStopGeneWorm = new CCvarCheckButton(this, "StopGeneWorm", "#BHL_Timer_StopGeneWorm", "cl_run_stop_geneworm");
	m_pPauseOnEscape = new CCvarCheckButton(this, "PauseOnEscape", "#BHL_Timer_PauseOnEscape", "cl_run_pause_on_escape");
	m_pColorCvar = new CCvarColor(this, "ColorCvar", "hud_run_timer_color", "#BHL_Timer_ColorTitle");
	m_pResetButton = new vgui2::Button(this, "ResetTimer", "#BHL_Timer_Reset", this, "resettimer");
	m_pStartButton = new vgui2::Button(this, "StartTimer", "#BHL_Timer_Start", this, "starttimer");
	m_pStopButton = new vgui2::Button(this, "StopTimer", "#BHL_Timer_Stop", this, "stoptimer");

	LoadControlSettings(VGUI2_ROOT_DIR "resource/options/TimerSubOptions.res");
	UpdatePreviewColor();
}

void CTimerSubOptions::ApplySchemeSettings(vgui2::IScheme *pScheme)
{
	BaseClass::ApplySchemeSettings(pScheme);

	const Color optionsBg = pScheme->GetColor("ControlBG", Color(76, 88, 68, 255));
	const Color previewBg = pScheme->GetColor("WindowBG", Color(62, 70, 55, 255));
	m_pOptionsPanel->SetBgColor(optionsBg);
	m_pOptionsPanel->SetBorder(pScheme->GetBorder("DepressedBorder"));
	m_pPreviewPanel->SetBgColor(previewBg);
	m_pPreviewPanel->SetBorder(pScheme->GetBorder("DepressedBorder"));
	UpdatePreviewColor();
}

void CTimerSubOptions::OnThink()
{
	BaseClass::OnThink();
	UpdatePreviewColor();
}

void CTimerSubOptions::OnResetData()
{
	m_pShowTimer->ResetData();
	m_pStartCampaign->ResetData();
	m_pStartOf1a1->ResetData();
	m_pStopGeneWorm->ResetData();
	m_pPauseOnEscape->ResetData();
	m_pColorCvar->ResetData();
	UpdatePreviewColor();
}

void CTimerSubOptions::OnApplyChanges()
{
	m_pShowTimer->ApplyChanges();
	m_pStartCampaign->ApplyChanges();
	m_pStartOf1a1->ApplyChanges();
	m_pStopGeneWorm->ApplyChanges();
	m_pPauseOnEscape->ApplyChanges();
	m_pColorCvar->ApplyChanges();
	UpdatePreviewColor();
}

void CTimerSubOptions::OnCommand(const char *command)
{
	if (!stricmp(command, "resettimer"))
	{
		gEngfuncs.pfnClientCmd("lf_timer_reset");
		return;
	}
	if (!stricmp(command, "starttimer"))
	{
		gEngfuncs.pfnClientCmd("lf_timer_start");
		return;
	}
	if (!stricmp(command, "stoptimer"))
	{
		gEngfuncs.pfnClientCmd("lf_timer_stop");
		return;
	}

	BaseClass::OnCommand(command);
}

void CTimerSubOptions::UpdatePreviewColor()
{
	if (!m_pPreviewPanel || !m_pColorCvar)
		return;

	Color color = m_pColorCvar->GetSelectedColor();
	if (CGameUIViewport *viewport = CGameUIViewport::Get())
	{
		Color liveColor;
		if (viewport->GetActiveColorPickerColor(m_pColorCvar, liveColor))
			color = liveColor;
	}
	m_pPreviewPanel->SetTimerColor(Color(color.r(), color.g(), color.b(), 255));
}
