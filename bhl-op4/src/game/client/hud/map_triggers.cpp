#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

#include "hud.h"
#include "cl_util.h"
#include "com_model.h"
#include "triangleapi.h"
#include "parsemsg.h"
#include "opengl.h"
#include "hud/map_triggers.h"

extern ConVar cl_show_triggers;
extern float g_flViewOrigin[3];

namespace
{
struct MapTrigger
{
	std::string classname;
	int submodel;
	float origin[3];
	float angles[3];
};

struct ServerTriggerState
{
	int submodel;
	bool active;
};

std::vector<MapTrigger> g_MapTriggers;
std::vector<ServerTriggerState> g_ServerTriggerStates;
bool g_HasServerTriggerStates = false;
std::string g_LoadedMap;
const model_t *g_LoadedWorld = NULL;
const char *g_LoadedEntities = NULL;
HSPRITE g_WhiteSprite = 0;
bool g_TriedWhiteSprite = false;

const size_t MAX_ENTITY_LUMP = 16 * 1024 * 1024;
const float PI_F = 3.14159265358979323846f;

// Match R_RotateForEntity in the engine: roll around X, then pitch around Y,
// then yaw around Z (angles are pitch, yaw, roll in the entity lump).
void RotatePoint(const float angles[3], const float in[3], float out[3])
{
	const float pitch = angles[0] * (PI_F / 180.0f);
	const float yaw = angles[1] * (PI_F / 180.0f);
	const float roll = angles[2] * (PI_F / 180.0f);
	const float cx = cosf(roll);
	const float sx = sinf(roll);
	const float cy = cosf(pitch);
	const float sy = sinf(pitch);
	const float cz = cosf(yaw);
	const float sz = sinf(yaw);

	const float x1 = in[0];
	const float y1 = in[1] * cx - in[2] * sx;
	const float z1 = in[1] * sx + in[2] * cx;
	const float x2 = x1 * cy + z1 * sy;
	const float y2 = y1;
	const float z2 = -x1 * sy + z1 * cy;
	out[0] = x2 * cz - y2 * sz;
	out[1] = x2 * sz + y2 * cz;
	out[2] = z2;
}

void TransformTriggerPoint(const MapTrigger &trigger, const float local[3], float out[3])
{
	RotatePoint(trigger.angles, local, out);
	out[0] += trigger.origin[0];
	out[1] += trigger.origin[1];
	out[2] += trigger.origin[2];
}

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

	if (*cursor == '\"')
	{
		++cursor;
		while (cursor < end && *cursor != '\"')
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
		if (cursor < end && *cursor == '\"')
			++cursor;
		return true;
	}

	const char *start = cursor;
	while (cursor < end && !IsSpace(*cursor) && *cursor != '{' && *cursor != '}' && *cursor != '\"')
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

void AddTrigger(const std::string &classname, const std::string &model, const float origin[3], const float angles[3], int numSubmodels, std::vector<MapTrigger> &out)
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
	trigger.angles[0] = angles[0];
	trigger.angles[1] = angles[1];
	trigger.angles[2] = angles[2];
	out.push_back(trigger);
}

void ParseMapTriggers(const char *entities, const char *end, int numSubmodels, std::vector<MapTrigger> &out)
{
	const char *cursor = entities;
	std::string token, key, value, classname, model;
	float origin[3] = { 0.0f, 0.0f, 0.0f };
	float angles[3] = { 0.0f, 0.0f, 0.0f };
	bool inEntity = false;

	while (NextToken(cursor, end, token))
	{
		if (token == "{")
		{
			inEntity = true;
			classname.clear();
			model.clear();
			origin[0] = origin[1] = origin[2] = 0.0f;
			angles[0] = angles[1] = angles[2] = 0.0f;
			continue;
		}

		if (token == "}")
		{
			if (inEntity)
				AddTrigger(classname, model, origin, angles, numSubmodels, out);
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
		else if (key == "angles")
		{
			float x = 0.0f, y = 0.0f, z = 0.0f;
			if (std::sscanf(value.c_str(), "%f %f %f", &x, &y, &z) == 3)
			{
				angles[0] = x;
				angles[1] = y;
				angles[2] = z;
			}
		}
	}
}

void RefreshMapTriggers(const char *levelName, model_t *world)
{
	if (g_LoadedWorld == world && g_LoadedMap == levelName && g_LoadedEntities == world->entities)
		return;

	g_MapTriggers.clear();
	g_ServerTriggerStates.clear();
	g_HasServerTriggerStates = false;
	g_LoadedMap = levelName;
	g_LoadedWorld = world;
	g_LoadedEntities = world->entities;

	// The engine clears sprite cache data on map reload (for example after
	// dying and loading a save), so reload our sprite on the next draw.
	g_WhiteSprite = 0;
	g_TriedWhiteSprite = false;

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

bool FindServerTriggerState(int submodel, bool &active)
{
	for (size_t i = 0; i < g_ServerTriggerStates.size(); ++i)
	{
		if (g_ServerTriggerStates[i].submodel == submodel)
		{
			active = g_ServerTriggerStates[i].active;
			return true;
		}
	}
	return false;
}
} // namespace

int HUD_MsgFunc_ShowTriggers(const char *pszName, int iSize, void *pbuf)
{
	if (iSize < 2)
		return 0;

	BEGIN_READ(pbuf, iSize);
	const int count = READ_SHORT();
	if (count < 0 || 2 + count * 3 > iSize)
		return 0;

	std::vector<ServerTriggerState> next;
	next.reserve(static_cast<size_t>(count));
	for (int i = 0; i < count; ++i)
	{
		const int submodel = READ_SHORT();
		const int active = READ_BYTE();
		if (submodel < 0 || (active != 0 && active != 1))
			return 0;

		ServerTriggerState state;
		state.submodel = submodel;
		state.active = active != 0;
		next.push_back(state);
	}

	g_ServerTriggerStates.swap(next);
	g_HasServerTriggerStates = true;
	return 1;
}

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

	triangleapi_t *tri = gEngfuncs.pTriAPI;
	if (!tri)
		return;

	// On OpenGL we can mirror BXT exactly: draw untextured polygons with
	// vertex colors. The triangle API texture path stays as a fallback for
	// renderers without client OpenGL access, but then we must always set a
	// texture coordinate instead of relying on whatever coordinate the last
	// engine polygon left behind.
	const bool useOpenGL = CClientOpenGL::Get().IsAvailable();
	if (!useOpenGL)
	{
		if (g_WhiteSprite == 0 && !g_TriedWhiteSprite)
		{
			g_TriedWhiteSprite = true;
			g_WhiteSprite = gEngfuncs.pfnSPR_Load("sprites/white.spr");
		}
		if (g_WhiteSprite == 0)
			return;

		const model_t *white = gEngfuncs.GetSpritePointer(g_WhiteSprite);
		if (!white || !white->cache.data)
		{
			g_WhiteSprite = gEngfuncs.pfnSPR_Load("sprites/white.spr");
			white = g_WhiteSprite != 0 ? gEngfuncs.GetSpritePointer(g_WhiteSprite) : NULL;
			if (!white || !white->cache.data)
				return;
		}

		if (!tri->SpriteTexture(white, 0))
			return;
	}

	tri->RenderMode(kRenderTransAdd);
	tri->CullFace(TRI_NONE);

	// Coplanar trigger and visible-ladder brush faces z-fight because our CPU
	// transform and the engine's modelview transform round depths differently.
	// Use the same polygon offset the engine uses for decals; a small vertex
	// push remains for renderers without OpenGL access or with gl_ztrick_old.
	bool usePolygonOffset = false;
	if (useOpenGL)
	{
		const cvar_t *ztrick = gEngfuncs.pfnGetCvarPointer("gl_ztrick_old");
		if (!ztrick || ztrick->value == 0.0f)
		{
			float units = 4.0f;
			const cvar_t *polyoffset = gEngfuncs.pfnGetCvarPointer("gl_polyoffset");
			if (polyoffset && polyoffset->value > 0.0f)
				units = polyoffset->value;
			glEnable(GL_POLYGON_OFFSET_FILL);
			glPolygonOffset(-1.0f, -units);
			usePolygonOffset = true;
		}
		glDisable(GL_TEXTURE_2D);
	}

	const float currentTime = gEngfuncs.GetClientTime();

	for (size_t triggerIndex = 0; triggerIndex < g_MapTriggers.size(); ++triggerIndex)
	{
		const MapTrigger &trigger = g_MapTriggers[triggerIndex];

		bool active = true;
		if (g_HasServerTriggerStates)
		{
			if (!FindServerTriggerState(trigger.submodel, active))
				continue; // removed by the server (for example a fired trigger_once)
		}
		if (trigger.classname == "trigger_transition")
			active = true;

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

		// Match BXT alpha: 50 additive for active triggers, 20 for inactive.
		const float baseAlpha = active ? (50.0f / 255.0f) : (20.0f / 255.0f);

		for (int surfaceIndex = 0; surfaceIndex < submodel.numfaces; ++surfaceIndex)
		{
			const msurface_t &surface = world->surfaces[submodel.firstface + surfaceIndex];
			glpoly_t *poly = surface.polys;
			if (!poly || poly->numverts <= 0)
				continue;

			float alpha = baseAlpha;
			if (active)
			{
				const float offset = surfaceIndex * PI_F / 7.0f;
				alpha = GetPulsatingAlpha(baseAlpha, currentTime + offset);
			}

			float offsetX = 0.0f, offsetY = 0.0f, offsetZ = 0.0f;
			if (!usePolygonOffset && surface.plane)
			{
				const float localNormal[3] = { surface.plane->normal[0], surface.plane->normal[1], surface.plane->normal[2] };
				float normal[3];
				RotatePoint(trigger.angles, localNormal, normal);
				const float firstLocal[3] = { poly->verts[0][0], poly->verts[0][1], poly->verts[0][2] };
				float firstWorld[3];
				TransformTriggerPoint(trigger, firstLocal, firstWorld);
				const float dx = g_flViewOrigin[0] - firstWorld[0];
				const float dy = g_flViewOrigin[1] - firstWorld[1];
				const float dz = g_flViewOrigin[2] - firstWorld[2];
				if (normal[0] * dx + normal[1] * dy + normal[2] * dz < 0.0f)
				{
					normal[0] = -normal[0];
					normal[1] = -normal[1];
					normal[2] = -normal[2];
				}
				const float push = 0.5f;
				offsetX = normal[0] * push;
				offsetY = normal[1] * push;
				offsetZ = normal[2] * push;
			}

			// Match BXT: one additive pass, no reversed winding pass.
			tri->Color4f(r, g, b, alpha);
			tri->Begin(TRI_POLYGON);
			if (!useOpenGL)
				tri->TexCoord2f(0.5f, 0.5f);
			for (int vertex = 0; vertex < poly->numverts; ++vertex)
			{
				const float local[3] = { poly->verts[vertex][0], poly->verts[vertex][1], poly->verts[vertex][2] };
				float transformed[3];
				TransformTriggerPoint(trigger, local, transformed);
				const float vx = transformed[0] + offsetX;
				const float vy = transformed[1] + offsetY;
				const float vz = transformed[2] + offsetZ;
				tri->Vertex3f(vx, vy, vz);
			}
			tri->End();
		}
	}

	if (usePolygonOffset)
		glDisable(GL_POLYGON_OFFSET_FILL);
	if (useOpenGL)
		glEnable(GL_TEXTURE_2D);
	tri->RenderMode(kRenderNormal);
}
