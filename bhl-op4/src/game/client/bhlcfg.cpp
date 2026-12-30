#include <exception>
#include <cstdio>
#include <string>
#include <vector>
#include <fstream>
#include <sstream>

#include <appversion.h>
#include "bhlcfg.h"
#include "hud.h"
#include "cl_util.h"
#include "settings_backup.h"

#define BHL_CONFIG_NAME       "lambda-fix.cfg"
#define BHL_LEGACY_CONFIG_NAME "bugfixedhl.cfg"
#define BHL_CONFIG_USER_BEGIN "// [USER CONFIG BEGIN - DO NOT EDIT THIS LINE]"

namespace bhlcfg
{
static void SaveConfig(const char *cfgname);
static void MigrateLegacyConfig();
static void SanitizeConfig();
}

void bhlcfg::Init()
{
	MigrateLegacyConfig();
	SanitizeConfig();
	gEngfuncs.pfnClientCmd("exec " BHL_CONFIG_NAME);
}

void bhlcfg::MigrateLegacyConfig()
{
	char legacyPath[256];
	char configPath[256];
	snprintf(legacyPath, sizeof(legacyPath), "%s/%s", gEngfuncs.pfnGetGameDirectory(), BHL_LEGACY_CONFIG_NAME);
	snprintf(configPath, sizeof(configPath), "%s/%s", gEngfuncs.pfnGetGameDirectory(), BHL_CONFIG_NAME);

	std::ifstream existing(configPath, std::ios::binary);
	if (existing.good())
		return;

	std::ifstream legacy(legacyPath, std::ios::binary);
	if (!legacy.good())
		return;

	std::ofstream migrated(configPath, std::ios::binary);
	if (!migrated.good())
		return;

	migrated << legacy.rdbuf();
}

void bhlcfg::SanitizeConfig()
{
	char filename[256];
	snprintf(filename, sizeof(filename), "%s/%s", gEngfuncs.pfnGetGameDirectory(), BHL_CONFIG_NAME);

	std::ifstream input(filename, std::ios::binary);
	if (!input.good())
		return;

	std::vector<std::string> keptLines;
	std::string userCfg;
	bool inUserSection = false;
	std::string line;
	bool firstLine = true;
	while (std::getline(input, line))
	{
		if (!line.empty() && line.back() == '\r')
			line.pop_back();
		if (firstLine)
		{
			firstLine = false;
			if (line.size() >= 3 && (unsigned char)line[0] == 0xEF &&
				(unsigned char)line[1] == 0xBB && (unsigned char)line[2] == 0xBF)
				line.erase(0, 3);
		}
		if (inUserSection)
		{
			userCfg += line + "\n";
			continue;
		}
		if (line == BHL_CONFIG_USER_BEGIN)
		{
			inUserSection = true;
			continue;
		}
		size_t first = line.find_first_not_of(" \t");
		if (first == std::string::npos || line[first] == '/' || line[first] == '#')
			continue;
		char name[128] = {};
		if (sscanf(line.c_str() + first, "%127s", name) == 1 && IsSavedAdvancedSetting(name))
			keptLines.push_back(line);
	}
	input.close();

	std::ofstream output(filename, std::ios::binary | std::ios::trunc);
	if (!output.good())
		return;

	output << "// Lambda-fix v" << APP_VERSION << " config file\n";
	output << "// The first part is generated automatically.\n";
	output << "// The second part can be modified manually.\n";
	output << "// Look for a huge block of comments below.\n\n";
	for (const std::string &kept : keptLines)
		output << kept << "\n";
	output << "\n\n";
	output << "// You can add your own commands below.\n";
	output << "// It works just like userconfig.cfg, but will only be executed on Lambda-fix clients.\n";
	output << "// It is recomended to add your custom commands to a separate\n";
	output << "// config file and execute it here like this:\n";
	output << "//     exec myconfigname.cfg\n";
	output << "// That way you won't lose your config if this file was damaged\n";
	output << "// and subsequently overwritten.\n";
	output << "// DO NOT TOUCH line just next to this one.\n";
	output << BHL_CONFIG_USER_BEGIN << "\n";
	output << userCfg;
}

void bhlcfg::Shutdown()
{
	try
	{
		SaveConfig(BHL_CONFIG_NAME);
	}
	catch (const std::exception &)
	{
		// Ignore. Nothing we can do at this point.
	}
}

void bhlcfg::Save()
{
	try
	{
		SaveConfig(BHL_CONFIG_NAME);
	}
	catch (const std::exception &)
	{
		// Ignore. The settings backup still keeps the change for the next run.
	}
}

void bhlcfg::SaveConfig(const char *cfgname)
{
	char filename[256];
	snprintf(filename, sizeof(filename), "%s/%s", gEngfuncs.pfnGetGameDirectory(), cfgname);

	std::fstream file;

	// Read user config
	file.open(filename, std::fstream::in);
	std::string userCfg;

	if (!file.fail()) // Open may fail if file doesn't exist
	{
		std::string line;
		bool isBeginFound = false;
		while (std::getline(file, line))
		{
			if (!line.empty() && line.back() == '\r')
				line.pop_back();
			if (isBeginFound)
			{
				userCfg += line + "\n";
			}
			else
			{
				if (line == BHL_CONFIG_USER_BEGIN)
					isBeginFound = true;
			}
		}
	}

	file.close();
	file.clear();

	// Save new config
	file.open(filename, std::fstream::out);
	if (file.fail())
	{
		std::stringstream s;
		s << "failed to save config file " << filename << ". errno = " << errno << " [" << strerror(errno) << "]";
		throw std::runtime_error(s.str());
	}

	// Header
	file << "// Lambda-fix v" << APP_VERSION << " config file\n";
	file << "// The first part is generated automatically.\n";
	file << "// The second part can be modified manually.\n";
	file << "// Look for a huge block of comments below.\n";
	file << "\n";

	// Cvars
	for (cvar_t *i = gEngfuncs.GetFirstCvarPtr(); i; i = i->next)
	{
		if (IsSavedAdvancedSetting(i->name))
		{
			file << i->name << " \"" << i->string << "\"\n";
		}
	}

	// User commands
	file << "\n\n";
	file << "// You can add your own commands below.\n";
	file << "// It works just like userconfig.cfg, but will only be executed on Lambda-fix clients.\n";
	file << "// It is recomended to add your custom commands to a separate\n";
	file << "// config file and execute it here like this:\n";
	file << "//     exec myconfigname.cfg\n";
	file << "// That way you won't lose your config if this file was damaged\n";
	file << "// and subsequently overwritten.\n";
	file << "// DO NOT TOUCH line just next to this one.\n";
	file << BHL_CONFIG_USER_BEGIN << "\n";
	file << userCfg;
}
