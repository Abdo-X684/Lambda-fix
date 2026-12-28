#include <FileSystem.h>
#include <vgui/ISurface.h>
#include <vgui_controls/Controls.h>
#include <cstdint>
#include <cstring>
#include <vector>
#include "tga_image.h"

namespace
{
bool DecodeTga(const unsigned char *data, int length, int &wide, int &tall, std::vector<unsigned char> &rgba)
{
	if (!data || length < 18)
		return false;

	const int idLength = data[0];
	const int colorMapType = data[1];
	const int imageType = data[2];
	const int colorMapLength = data[5] | (data[6] << 8);
	const int colorMapEntryBits = data[7];
	wide = data[12] | (data[13] << 8);
	tall = data[14] | (data[15] << 8);
	const int bitsPerPixel = data[16];
	const int descriptor = data[17];

	if (colorMapType != 0 || wide <= 0 || tall <= 0)
		return false;
	if (imageType != 2 && imageType != 10)
		return false;
	if (bitsPerPixel != 24 && bitsPerPixel != 32)
		return false;

	const int bytesPerPixel = bitsPerPixel / 8;
	size_t offset = 18 + static_cast<size_t>(idLength);
	if (colorMapLength > 0)
		offset += static_cast<size_t>(colorMapLength) * ((colorMapEntryBits + 7) / 8);
	if (offset >= static_cast<size_t>(length))
		return false;

	const size_t pixelCount = static_cast<size_t>(wide) * static_cast<size_t>(tall);
	std::vector<unsigned char> pixels(pixelCount * bytesPerPixel);
	if (imageType == 2)
	{
		if (offset + pixels.size() > static_cast<size_t>(length))
			return false;
		memcpy(pixels.data(), data + offset, pixels.size());
	}
	else
	{
		size_t pixel = 0;
		while (pixel < pixelCount)
		{
			if (offset >= static_cast<size_t>(length))
				return false;
			const unsigned char header = data[offset++];
			const size_t count = static_cast<size_t>(header & 0x7F) + 1;
			if (header & 0x80)
			{
				if (offset + bytesPerPixel > static_cast<size_t>(length))
					return false;
				for (size_t i = 0; i < count && pixel < pixelCount; ++i)
				{
					memcpy(&pixels[pixel * bytesPerPixel], data + offset, bytesPerPixel);
					pixel++;
				}
				offset += bytesPerPixel;
			}
			else
			{
				if (offset + count * bytesPerPixel > static_cast<size_t>(length))
					return false;
				for (size_t i = 0; i < count && pixel < pixelCount; ++i)
				{
					memcpy(&pixels[pixel * bytesPerPixel], data + offset + i * bytesPerPixel, bytesPerPixel);
					pixel++;
				}
				offset += count * bytesPerPixel;
			}
		}
	}

	const bool topOrigin = (descriptor & 0x20) != 0;
	const bool rightToLeft = (descriptor & 0x10) != 0;
	rgba.resize(pixelCount * 4);
	for (int y = 0; y < tall; ++y)
	{
		const int sourceRow = topOrigin ? y : (tall - 1 - y);
		for (int x = 0; x < wide; ++x)
		{
			const int sourceColumn = rightToLeft ? (wide - 1 - x) : x;
			const unsigned char *source = &pixels[(static_cast<size_t>(sourceRow) * wide + sourceColumn) * bytesPerPixel];
			unsigned char *target = &rgba[(static_cast<size_t>(y) * wide + x) * 4];
			target[0] = source[2];
			target[1] = source[1];
			target[2] = source[0];
			target[3] = bytesPerPixel == 4 ? source[3] : 255;
		}
	}
	return true;
}
} // namespace

CTGAImage::CTGAImage()
{
	m_iTextureID = vgui2::surface()->CreateNewTextureID(true);
}

CTGAImage::CTGAImage(const char *pFilePath)
    : CTGAImage()
{
	LoadImage(pFilePath);
}

void CTGAImage::LoadImage(const char *pFilePath)
{
	if (!pFilePath || !*pFilePath)
		return;

	if (g_pFullFileSystem)
	{
		FileHandle_t file = g_pFullFileSystem->Open(pFilePath, "rb");
		if (file)
		{
			const int length = g_pFullFileSystem->Size(file);
			std::vector<unsigned char> data(static_cast<size_t>(length > 0 ? length : 0));
			int bytesRead = 0;
			if (length > 0)
				bytesRead = g_pFullFileSystem->Read(data.data(), length, file);
			g_pFullFileSystem->Close(file);

			int wide = 0;
			int tall = 0;
			std::vector<unsigned char> rgba;
			if (bytesRead > 0 && DecodeTga(data.data(), bytesRead, wide, tall, rgba))
			{
				m_wide = wide;
				m_tall = tall;
				vgui2::surface()->DrawSetTextureRGBA(m_iTextureID, rgba.data(), wide, tall, true, false);
				return;
			}
		}
	}

	// Fallback to the surface loader for non-TGA inputs.
	vgui2::surface()->DrawSetTextureFile(m_iTextureID, pFilePath, true, true);
}

CTGAImage::~CTGAImage()
{
	if (m_iTextureID != -1)
		vgui2::surface()->DeleteTextureByID(m_iTextureID);
}

void CTGAImage::Paint()
{
	if (m_iTextureID != -1)
	{
		vgui2::surface()->DrawSetTexture(m_iTextureID);
		vgui2::surface()->DrawSetColor(m_Color);
		vgui2::surface()->DrawTexturedRect(m_nX, m_nY, m_nX + m_wide, m_nY + m_tall);
	}
}

void CTGAImage::SetPos(int x, int y)
{
	m_nX = x;
	m_nY = y;
}

void CTGAImage::GetContentSize(int &wide, int &tall)
{
	wide = m_wide;
	tall = m_tall;
}

void CTGAImage::GetSize(int &wide, int &tall)
{
	GetContentSize(wide, tall);
}

void CTGAImage::SetSize(int wide, int tall)
{
	m_wide = wide;
	m_tall = tall;
}

void CTGAImage::SetColor(Color col)
{
	m_Color = col;
}
