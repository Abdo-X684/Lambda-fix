#pragma once

// Draw trigger_* and func_ladder brushes from the current map's entity lump.
void HUD_DrawMapTriggers();

// Receive live trigger presence and active/inactive state from the server so
// the drawing matches BXT's server-edict behavior.
int HUD_MsgFunc_ShowTriggers(const char *pszName, int iSize, void *pbuf);
