#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

#include "hud.h"
#include "cl_util.h"
#include "com_model.h"
#include "triangleapi.h"
#include "hud/map_triggers.h"

extern ConVar cl_show_triggers;

namespace
{
struct MapTrigger
{
	std::string classname;
	int submodel;
	float origin[3];
};

std::vector<MapTrigger> g_MapTriggers;
std::string g_LoadedMap;
const model_t *g_LoadedWorld = NULL;
const char *g_LoadedEntities = NULL;
HSPRITE g_WhiteSprite = 0;
bool g_TriedWhiteSprite = false;

const size_t MAX_ENTITY_LUMP = 16 * 1024 * 1024;
const float PI_F = 3.14159265358979323846f;

bool IsSpace(char c)
{
	return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}

bool NextToken(const char *&cursor, const char *end, std::string &token)
{
	token.clear();

	for (;;)
	{
		while (cursor < end && IsSpace(*cursor))
			++cursor;

		if (cursor + 1 < end && cursor[0] == '/' && cursor[1] == '/')
		{
			while (cursor < end && *cursor != '\n')
				++cursor;
			continue;
		}

		break;
	}

	if (cursor >= end)
		return false;

	if (*cursor == '{' || *cursor == '}')
	{
		token.push_back(*cursor++);
		return true;
	}

	if (*cursor == '"')
	{
		++cursor;
		while (cursor < end && *cursor != '"')
		{
			if (*cursor == '\\' && cursor + 1 < end)
			{
				++cursor;
				token.push_back(*cursor++);
			}
			else
			{
				token.push_back(*cursor++);
			}
		}
		if (cursor < end && *cursor == '"')
			++cursor;
		return true;
	}

	const char *start = cursor;
	while (cursor < end && !IsSpace(*cursor) && *cursor != '{' && *cursor != '}' && *cursor != '"')
		++cursor;

	if (cursor == start)
	{
		++cursor;
		return false;
	}

	token.assign(start, cursor);
	return true;
}

bool IsTriggerClass(const std::string &classname)
{
	return classname.compare(0, 8, "trigger_") == 0 || classname.compare(0, 11, "func_ladder") == 0;
}

void AddTrigger(const std::string &classname, const std::string &model, const float origin[3], int numSubmodels, std::vector<MapTrigger> &out)
{
	if (!IsTriggerClass(classname))
		return;

	if (model.size() < 2 || model[0] != '*')
		return;

	char *end = NULL;
	long index = std::strtol(model.c_str() + 1, &end, 10);
	if (end == model.c_str() + 1 || end == NULL || *end != '\0')
		return;

	if (index <= 0 || index >= numSubmodels)
		return;

	MapTrigger trigger;
	trigger.classname = classname;
	trigger.submodel = static_cast<int>(index);
	trigger.origin[0] = origin[0];
	trigger.origin[1] = origin[1];
	trigger.origin[2] = origin[2];
	out.push_back(trigger);
}

void ParseMapTriggers(const char *entities, const char *end, int numSubmodels, std::vector<MapTrigger> &out)
{
	const char *cursor = entities;
	std::string token, key, value, classname, model;
	float origin[3] = { 0.0f, 0.0f, 0.0f };
	bool inEntity = false;

	while (NextToken(cursor, end, token))
	{
		if (token == "{")
		{
			inEntity = true;
			classname.clear();
			model.clear();
			origin[0] = origin[1] = origin[2] = 0.0f;
			continue;
		}

		if (token == "}")
		{
			if (inEntity)
				AddTrigger(classname, model, origin, numSubmodels, out);
			inEntity = false;
			continue;
		}

		if (!inEntity)
			continue;

		key = token;
		if (!NextToken(cursor, end, value))
			break;

		if (key == "classname")
			classname = value;
		else if (key == "model")
			model = value;
		else if (key == "origin")
		{
			float x = 0.0f, y = 0.0f, z = 0.0f;
			if (std::sscanf(value.c_str(), "%f %f %f", &x, &y, &z) == 3)
			{
				origin[0] = x;
				origin[1] = y;
				origin[2] = z;
			}
		}
	}
}

void RefreshMapTriggers(const char *levelName, model_t *world)
{
	if (g_LoadedWorld == world && g_LoadedMap == levelName && g_LoadedEntities == world->entities)
		return;

	g_MapTriggers.clear();
	g_LoadedMap = levelName;
	g_LoadedWorld = world;
	g_LoadedEntities = world->entities;

	if (!world->entities || !world->submodels || world->numsubmodels <= 0 || !world->surfaces || world->numsurfaces <= 0)
		return;

	const char *entities = world->entities;
	size_t length = 0;
	while (length < MAX_ENTITY_LUMP && entities[length] != '\0')
		++length;

	ParseMapTriggers(entities, entities + length, world->numsubmodels, g_MapTriggers);
}

void GetTriggerColor(const std::string &classname, float &r, float &g, float &b)
{
	r = g = b = 255.0f;

	if (classname.compare(0, 11, "func_ladder") == 0)
	{
		r = 102.0f;
		g = 178.0f;
		b = 255.0f;
		return;
	}

	if (classname == "trigger_changelevel")
	{
		r = 79.0f;
		g = 255.0f;
		b = 10.0f;
	}
	else if (classname == "trigger_hurt")
	{
		r = 255.0f;
		g = 0.0f;
		b = 0.0f;
	}
	else if (classname == "trigger_multiple")
	{
		r = 0.0f;
		g = 0.0f;
		b = 255.0f;
	}
	else if (classname == "trigger_once")
	{
		r = 0.0f;
		g = 255.0f;
		b = 255.0f;
	}
	else if (classname == "trigger_push")
	{
		r = 255.0f;
		g = 255.0f;
		b = 0.0f;
	}
	else if (classname == "trigger_teleport")
	{
		r = 81.0f;
		g = 147.0f;
		b = 49.0f;
	}
	else if (classname == "trigger_transition")
	{
		r = 203.0f;
		g = 103.0f;
		b = 212.0f;
	}
}

float GetPulsatingAlpha(float baseAlpha, float time)
{
	float alpha = sinf(8.0f * time) * 0.05f + baseAlpha;
	if (alpha < 0.0f)
		alpha = 0.0f;
	if (alpha > 1.0f)
		alpha = 1.0f;
	return alpha;
}
} // namespace

void HUD_DrawMapTriggers()
{
	if (!cl_show_triggers.GetBool())
		return;

	// Trigger visualization remains a single-player debug aid, matching the
	// previous snapshot implementation.
	if (gEngfuncs.GetMaxClients() != 1)
		return;

	const char *levelName = gEngfuncs.pfnGetLevelName();
	if (!levelName || !*levelName)
		return;

	model_t *world = gEngfuncs.hudGetModelByIndex(1);
	if (!world)
		return;

	RefreshMapTriggers(levelName, world);
	if (g_MapTriggers.empty())
		return;

	if (g_WhiteSprite == 0 && !g_TriedWhiteSprite)
	{
		g_TriedWhiteSprite = true;
		g_WhiteSprite = gEngfuncs.pfnSPR_Load("sprites/white.spr");
	}
	if (g_WhiteSprite == 0)
		return;

	const model_t *white = gEngfuncs.GetSpritePointer(g_WhiteSprite);
	if (!white)
		return;

	triangleapi_t *tri = gEngfuncs.pTriAPI;
	if (!tri)
		return;

	if (!tri->SpriteTexture(white, 0))
		return;

	tri->RenderMode(kRenderTransAdd);
	tri->CullFace(TRI_NONE);

	const float currentTime = gEngfuncs.GetClientTime();

	for (size_t triggerIndex = 0; triggerIndex < g_MapTriggers.size(); ++triggerIndex)
	{
		const MapTrigger &trigger = g_MapTriggers[triggerIndex];
		const dmodel_t &submodel = world->submodels[trigger.submodel];

		if (submodel.firstface < 0 || submodel.numfaces <= 0)
			continue;
		if (submodel.firstface > world->numsurfaces - submodel.numfaces)
			continue;

		float r = 1.0f, g = 1.0f, b = 1.0f;
		GetTriggerColor(trigger.classname, r, g, b);
		r /= 255.0f;
		g /= 255.0f;
		b /= 255.0f;

		// Additive alpha used by BXT for active triggers.
		float baseAlpha = 50.0f / 255.0f;

		for (int surfaceIndex = 0; surfaceIndex < submodel.numfaces; ++surfaceIndex)
		{
			const msurface_t &surface = world->surfaces[submodel.firstface + surfaceIndex];
			glpoly_t *poly = surface.polys;
			if (!poly || poly->numverts <= 0)
				continue;

			const float offset = surfaceIndex * PI_F / 7.0f;
			const float alpha = GetPulsatingAlpha(baseAlpha, currentTime + offset);

			tri->Color4f(r, g, b, alpha);
			tri->Begin(TRI_POLYGON);
			for (int vertex = 0; vertex < poly->numverts; ++vertex)
				tri->Vertex3f(poly->verts[vertex][0] + trigger.origin[0], poly->verts[vertex][1] + trigger.origin[1], poly->verts[vertex][2] + trigger.origin[2]);
			tri->End();
		}
	}

	tri->RenderMode(kRenderNormal);
}
