#include <tier0/dbg.h>
#include <tier1/interface.h>
#include <tier1/tier1.h>
#include <tier2/tier2.h>
#include <IEngineVGui.h>
#include <FileSystem.h>
#include <KeyValues.h>
#include <vgui/IPanel.h>
#include <vgui/ILocalize.h>
#include <vgui_controls/Controls.h>
#include <convar.h>
#include "console.h"
#include "client_vgui.h"
#include "vgui/client_viewport.h"
#include "gameui/gameui_viewport.h"


namespace {
struct EnglishFallback { const char *name; wchar_t value[1024]; };
static EnglishFallback kEnglishFallback[] = {
	{"BHL_TeamMenu_Title", L"Select Your Team"},
	{"BHL_TeamMenu_Auto_Assign", L"  5   Auto Assign"},
	{"BHL_TeamMenu_Spectate", L"  6   Spectate"},
	{"BHL_TeamMenu_Cancel", L"  7   Cancel"},
	{"BHL_TeamMenu_NoMapInfo", L"Map Description is not available."},
	{"BHL_Scores_Map", L"Map: "},
	{"BHL_Scores_ColSteamID", L"SteamID"},
	{"BHL_Scores_ColEff", L"Eff"},
	{"BHL_Scores_ColPing", L"Ping"},
	{"BHL_Scores_ColPingLoss", L"Ping/Loss"},
	{"BHL_Scores_PlayerSpec", L"(spectator)"},
	{"BHL_Scores_MenuMute", L"Mute"},
	{"BHL_Scores_MenuUnmute", L"Unmute"},
	{"BHL_Scores_MenuSteamProfile", L"Open Steam profile"},
	{"BHL_Scores_MenuSteamURL", L"Copy profile URL"},
	{"BHL_Scores_MenuCopyName", L"Copy nickname"},
	{"BHL_Scores_MenuCopyNameRaw", L"Copy raw nickname"},
	{"BHL_Scores_MenuCopySteamID", L"Copy SteamID"},
	{"BHL_Scores_MenuCopySteamID64", L"Copy SteamID64"},
	{"BHL_Update_Notif_Title", L"Update notification"},
	{"BHL_Update_Notif_Text", L"A new update has been released."},
	{"BHL_Update_Notif_OldVer", L"Your version: "},
	{"BHL_Update_Notif_NewVer", L"Latest version: "},
	{"BHL_Update_Notif_AutoCheck", L"Automatically check for updates"},
	{"BHL_Update_Notif_Install", L"Install the update"},
	{"BHL_Update_ErrorTitle", L"Update failed"},
	{"BHL_Update_DLTitle", L"Downloading the update"},
	{"BHL_Update_ExtractionTitle", L"Extracting the update"},
	{"BHL_Update_HashingTitle", L"Validating files"},
	{"BHL_Update_InstallingTitle", L"Installing the update"},
	{"BHL_Update_UserCancel", L"Installation was aborted."},
	{"BHL_Update_MetadataNotFound", L"Your Lambda-fix installation is corrupted.\n\nFailed to locate metadata file.\n\nYou have to manually update the mod."},
	{"BHL_Update_InvalidModDir", L"Your Lambda-fix installation is corrupted.\n\nMod directory in which BHL is installed doesn't match with the one loaded by the engine.\n\nCheck the console for details."},
	{"BHL_Update_InternalError", L"An internal error has occured.\n\nCheck the console for details."},
	{"BHL_Update_MetadataCorrupted", L"Your Lambda-fix installation is corrupted.\n\nYou have to manually update the mod."},
	{"BHL_Update_TempDirFailed", L"Failed to create temporary directory."},
	{"BHL_Update_NoAsset", L"Failed to find a compatible asset on GitHub.\n\nPlease, contact the maintainers."},
	{"BHL_Update_DLWriteOpenFailed", L"Failed to open temporary download file for writing.\n\nCheck the console for details."},
	{"BHL_Update_DLFailed", L"Failed to download the update.\n\n%s1"},
	{"BHL_Update_ZipOpenFailed", L"Failed to open the downloaded ZIP archive.\n\n%s1"},
	{"BHL_Update_ZipExtractFailed", L"Failed to extract the downloaded ZIP archive.\n\n%s1"},
	{"BHL_Update_NewMetaCorrupted", L"Failed to parse metadata of downloaded update.\n\nPlease, try again later.\nIf the error persists, contact the project maintainers."},
	{"BHL_Update_HashFailed", L"Failed to validate files.\n\n%s1"},
	{"BHL_Update_HashMismatch", L"Failed to validate file integrity in the downloaded update.\n\n%s1\n\nPlease, try again later.\nIf the error persists, contact the project maintainers."},
	{"BHL_Update_FileConflict", L"File conflict"},
	{"BHL_Update_FileConflict_Text", L"A game file was manually modified. Would you like to replace it?\nAll changes would be lost."},
	{"BHL_Update_FileConflictCancel", L"No files were updated yet, you are safe to cancel."},
	{"BHL_Update_Replace", L"Replace"},
	{"BHL_Update_ReplaceAll", L"Replace All"},
	{"BHL_Update_Keep", L"Keep"},
	{"BHL_Update_KeepAll", L"Keep All"},
	{"BHL_Update_InternalError2", L"An internal error has occured while installing updated files.\n\nThe game may be left in an inconsistent state, Lambda-fix may require manual reinstallation.\nCheck the console for details."},
	{"BHL_Update_UpdaterDisabled", L"This version of Lambda-fix requires manual installation."},
	{"BHL_PickColor", L"Pick"},
	{"BHL_GameMenu_AdvOptions", L"Advanced options"},
	{"BHL_AdvOptions", L"Advanced options"},
	{"BHL_ChangeLog_Title", L"Changelog"},
	{"BHL_AdvOptions_HUD", L"HUD"},
	{"BHL_AdvOptions_HUD_Opacity", L"Opacity"},
	{"BHL_AdvOptions_HUD_Color", L"Main color"},
	{"BHL_AdvOptions_HUD_Color_Title", L"HUD Color"},
	{"BHL_AdvOptions_HUD_Color1", L"HP/AP/Ammo (High)"},
	{"BHL_AdvOptions_HUD_Color1_Title", L"HUD HP/AP/Ammo (High) color"},
	{"BHL_AdvOptions_HUD_Color2", L"HP/AP/Ammo (Medium)"},
	{"BHL_AdvOptions_HUD_Color2_Title", L"HUD HP/AP/Ammo (Medium) color"},
	{"BHL_AdvOptions_HUD_Color3", L"HP/AP/Ammo (Low)"},
	{"BHL_AdvOptions_HUD_Color3_Title", L"HUD HP/AP/Ammo (Low) color"},
	{"BHL_AdvOptions_HUD_Color4", L"HP/AP/Ammo (Very low)"},
	{"BHL_AdvOptions_HUD_Color4_Title", L"HUD HP/AP/Ammo (Very low) color"},
	{"BHL_AdvOptions_HUD_ColorOverride", L"Color HUD numbers by amount (HP/AP/Ammo)"},
	{"BHL_AdvOptions_HUD_SpeedColor", L"Speedometer"},
	{"BHL_AdvOptions_HUD_SpeedColor_Title", L"Speedometer color"},
	{"BHL_AdvOptions_HUD_ArmorColor", L"Armor"},
	{"BHL_AdvOptions_HUD_ArmorColor_Title", L"Armor color"},
	{"BHL_AdvOptions_HUD_Render", L"Enhanced sprite rendering *"},
	{"BHL_AdvOptions_HUD_Dim", L"Dim HUD when inactive"},
	{"BHL_AdvOptions_HUD_MenuFKeys", L"Use F1-F10 in HUD menus"},
	{"BHL_AdvOptions_HUD_WeapSprite", L"Display weapon sprite"},
	{"BHL_AdvOptions_HUD_CenterId", L"Center player name hint"},
	{"BHL_AdvOptions_HUD_Rainbow", L"Enable Rainbow HUD™"},
	{"BHL_AdvOptions_HUD_Speed", L"Show speedometer"},
	{"BHL_AdvOptions_HUD_SpeedCross", L"Speedometer under crosshair"},
	{"BHL_AdvOptions_HUD_JumpSpeed", L"Show last jump speed"},
	{"BHL_AdvOptions_HUD_JumpSpeedCross", L"Jump speed under crosshair"},
	{"BHL_AdvOptions_HUD_Deathnotice", L"VGUI2 Deathnotice *"},
	{"BHL_AdvOptions_HUD_CustomHud", L"VGUI2 Custom HUD (HP/AP/Ammo) *"},
	{"BHL_AdvOptions_HUD_RenderMsg", L"* Requires hardware rendering mode"},
	{"BHL_AdvOptions_Hud_Timer", L"Show timer at the top of the screen"},
	{"BHL_AdvOptions_Hud_Timer0", L"Never"},
	{"BHL_AdvOptions_Hud_Timer1", L"Time Left"},
	{"BHL_AdvOptions_Hud_Timer2", L"Time Passed"},
	{"BHL_AdvOptions_Hud_Timer3", L"Local time"},
	{"BHL_Timer_Title", L"Timer"},
	{"BHL_Timer_AutoStartHeading", L"Start timer automatically"},
	{"BHL_Timer_BehaviorHeading", L"When the run ends"},
	{"BHL_Timer_ShowTimer", L"Show timer"},
	{"BHL_Timer_StartCampaign", L"At campaign start (of0a0)"},
	{"BHL_Timer_StartOf1a1", L"At of1a1"},
	{"BHL_Timer_StopGeneWorm", L"Stop at Gene Worm death"},
	{"BHL_Timer_PauseOnEscape", L"Stop timer while ESC menu is open"},
	{"BHL_Timer_Reset", L"Reset Timer"},
	{"BHL_Timer_Start", L"Start Timer"},
	{"BHL_Timer_Stop", L"Stop Timer"},
	{"BHL_Timer_ColorTitle", L"Speedrun timer color"},
	{"BHL_Timer_Hint", L"Color changes preview live. Press Apply to save."},
	{"BHL_AdvOptions_Hud_Scale", L"HUD Scale (req. restart)"},
	{"BHL_AdvOptions_Hud_ScaleAuto", L"Auto"},
	{"BHL_AdvOptions_Chat", L"Chat"},
	{"BHL_AdvOptions_Chat_ChatStyle", L"Chat style"},
	{"BHL_AdvOptions_Chat_ChatStyle1", L"VGUI2"},
	{"BHL_AdvOptions_Chat_ChatStyle2", L"Old (bottom)"},
	{"BHL_AdvOptions_Chat_ChatStyle3", L"Old (top)"},
	{"BHL_AdvOptions_Chat_V2Label", L"VGUI2 chat options"},
	{"BHL_AdvOptions_Chat_Time", L"New messages will disappear after N seconds"},
	{"BHL_AdvOptions_Chat_Mute", L"Mute all comms"},
	{"BHL_AdvOptions_Chat_MuteLabel", L"Muted players in the scoreboard will be muted in the chat"},
	{"BHL_AdvOptions_Chat_Sound", L"Chat sound"},
	{"BHL_AdvOptions_Chat_SoundLabel", L"Play a sound on new chat message"},
	{"BHL_AdvOptions_Chat_Display", L"Enable chat"},
	{"BHL_AdvOptions_Chat_Displaylabel", L"Display new messages on the screen"},
	{"BHL_AdvOptions_Cross", L"Crosshair"},
	{"BHL_AdvOptions_Cross_Enable", L"Enable customizeble crosshair"},
	{"BHL_AdvOptions_Cross_Color", L"Color"},
	{"BHL_AdvOptions_Cross_Color_Title", L"Crosshair Color"},
	{"BHL_AdvOptions_Cross_Gap", L"Gap"},
	{"BHL_AdvOptions_Cross_Size", L"Size"},
	{"BHL_AdvOptions_Cross_Thickness", L"Thickness"},
	{"BHL_AdvOptions_Cross_OutThickness", L"Outline thickness"},
	{"BHL_AdvOptions_Cross_Dot", L"Show dot in the middle"},
	{"BHL_AdvOptions_Cross_T", L"Remove top line (look like letter T)"},
	{"BHL_AdvOptions_Scores", L"Scoreboard"},
	{"BHL_AdvOptions_Scores_ShowAvatars", L"Show avatars"},
	{"BHL_AdvOptions_Scores_ShowSteamId", L"Show SteamID"},
	{"BHL_AdvOptions_Scores_ShowLoss", L"Show packet loss"},
	{"BHL_AdvOptions_Scores_ShowEff", L"Show efficiency"},
	{"BHL_AdvOptions_Scores_EffType", L"Efficiency type:"},
	{"BHL_AdvOptions_Scores_EffType0", L"K/D -- K / D"},
	{"BHL_AdvOptions_Scores_EffType1", L"K/L -- K / (D + 1)"},
	{"BHL_AdvOptions_Scores_EffType2", L"RCD/NGHL -- K / (K + D)"},
	{"BHL_AdvOptions_Scores_Mouse", L"Context menu mouse button:"},
	{"BHL_AdvOptions_Scores_Mouse0", L"None"},
	{"BHL_AdvOptions_Scores_Mouse1", L"Left mouse button"},
	{"BHL_AdvOptions_Scores_Mouse2", L"Right mouse button"},
	{"BHL_AdvOptions_Scores_Size", L"Scoreboard size:"},
	{"BHL_AdvOptions_Scores_Size0", L"Automatic"},
	{"BHL_AdvOptions_Scores_Size1", L"Always large"},
	{"BHL_AdvOptions_Scores_Size2", L"Always compact"},
	{"BHL_AdvOptions_Scores_ShowInHud", L"Show a mini-scoreboard in HUD\nMaximum number of rows:"},
	{"BHL_AdvOptions_General", L"General"},
	{"BHL_AdvOptions_General_FOV", L"Field of View"},
	{"BHL_AdvOptions_General_InputWin", L"Windows Cursor"},
	{"BHL_AdvOptions_General_InputDX", L"DirectInput"},
	{"BHL_AdvOptions_General_InputSDL", L"Raw Input"},
	{"BHL_AdvOptions_General_InputRec", L"(recommended)"},
	{"BHL_AdvOptions_General_Input", L"Mouse input method"},
	{"BHL_AdvOptions_General_KillSnd", L"Kill Sound"},
	{"BHL_AdvOptions_General_KillSnd2", L"Play a sound when you get a kill"},
	{"BHL_AdvOptions_General_HTML", L"Allow HTML MOTD"},
	{"BHL_AdvOptions_General_HTML2", L"Enable HTML in Message Of The Day dialog"},
	{"BHL_AdvOptions_General_AutoJump", L"Auto-jump"},
	{"BHL_AdvOptions_General_AutoJump2", L"Enable auto jumping when spacebar is held"},
	{"BHL_AdvOptions_General_ObjectBoost", L"Enable Object Boost"},
	{"BHL_AdvOptions_General_ShowMapTriggers", L"Show map triggers"},
	{"BHL_AdvOptions_General_BhopCap", L"Bhop cap"},
	{"BHL_AdvOptions_General_BhopCapAuto", L"Auto-detect"},
	{"BHL_AdvOptions_General_BhopCapOn", L"Enabled"},
	{"BHL_AdvOptions_General_BhopCapOff", L"Disabled"},
	{"BHL_AdvOptions_General_LogChat", L"Log player chat"},
	{"BHL_AdvOptions_General_LogChat2", L"Write player chat messages to the log"},
	{"BHL_AdvOptions_General_LogOther", L"Log other chat"},
	{"BHL_AdvOptions_General_LogOther2", L"Write non-player chat messages to the log"},
	{"BHL_AdvOptions_General_AutoDemo", L"Record Demos"},
	{"BHL_AdvOptions_General_AutoDemo2", L"Demos are recorded at the start of a game"},
	{"BHL_AdvOptions_General_KeepFor", L"Keep saved demos for"},
	{"BHL_AdvOptions_General_Days", L"days"},
	{"BHL_AdvOptions_About", L"About"},
	{"BHL_AdvOptions_Multiplayer", L"Multiplayer"},
	{"BHL_AdvOptions_About_BHL", L"Lambda-fix"},
	{"BHL_AdvOptions_About_MadeBy", L"Made by Abdo-X684"},
	{"BHL_AdvOptions_About_Homepage", L"Homepage"},
	{"BHL_AdvOptions_About_Issues", L"Issues"},
	{"BHL_AdvOptions_About_Version", L"Version: "},
	{"BHL_AdvOptions_About_NewVersion", L"Latest version: "},
	{"BHL_AdvOptions_About_NoUpdater", L"N/A (updater not enabled)"},
	{"BHL_AdvOptions_About_Unknown", L"N/A"},
	{"BHL_AdvOptions_About_NewUpdate", L"An update is available."},
	{"BHL_AdvOptions_About_NewUpdate2", L"Go to GitHub to download the update."},
	{"BHL_AdvOptions_About_Check", L"Check for updates"},
	{"BHL_AdvOptions_About_Changelog", L"Show changelog"},
	{"BHL_AdvOptions_About_AutoCheck", L"Automatically check for updates"},
	{"BHL_AdvOptions_About_GitHub", L"Visit the Lambda-fix project on GitHub"},
	{"BHL_AdvOptions_About_AGHL", L"Visit AGHL.ru discussion forum"},
	{"BHL_AdvOptions_About_OSSCredits", L"Used Open source software"},
	{"BHL_AdvOptions_Models", L"Models"},
	{"BHL_AdvOptions_More", L"More options"},
	{"BHL_AdvOptions_Models_EnemyModels", L"Allowed enemy models:"},
	{"BHL_AdvOptions_Models_ModelName", L"Model"},
	{"BHL_AdvOptions_Models_Add", L"+"},
	{"BHL_AdvOptions_Models_Remove", L"Remove"},
	{"BHL_AdvOptions_Models_RemoveAll", L"Remove All"},
	{"BHL_AdvOptions_Models_TeamModel", L"Replaced teammate model:"},
	{"BHL_AdvOptions_Models_EnemyColors", L"Replaced enemy colors (e.g. \"90 30\"):"},
	{"BHL_AdvOptions_Models_TeamColors", L"Replaced teammate colors (e.g. \"90 30\"):"},
	{"BHL_AdvOptions_Models_HideCorpses", L"Hide corpses"},
	{"BHL_AdvOptions_Models_LeftHand", L"Left-handed weapons"},
	{"BHL_AdvOptions_Models_AngledBob", L"Angle weapon when moving"},
	{"BHL_AdvOptions_Models_NoShells", L"Disable weapon shells"},
	{"BHL_AdvOptions_Models_NoViewmodel", L"Hide weapon view model"},
	{"BHL_AdvOptions_Models_NoViewModel", L"Hide weapon view model"},
	{"BHL_CTF_SelectCharacter", L"Select Your Character"},
	{"BHL_CTF_Cancel", L"Cancel"},
	{"BHL_CTF_Character_Barney", L"Barney"},
	{"BHL_CTF_Character_Cleansuit", L"Cleansuit Sci."},
	{"BHL_CTF_Character_Gina", L"Gina"},
	{"BHL_CTF_Character_Gordon", L"Dr. Freeman"},
	{"BHL_CTF_Character_Otis", L"Otis"},
	{"BHL_CTF_Character_Scientist", L"Walter"},
	{"BHL_CTF_Character_Random_BM", L"Random"},
	{"BHL_CTF_Character_SquadLeader", L"Squad Leader"},
	{"BHL_CTF_Character_DrillSgt", L"Drill Sgt. Sharp"},
	{"BHL_CTF_Character_Grunt", L"Grunt"},
	{"BHL_CTF_Character_Recruit", L"Recruit"},
	{"BHL_CTF_Character_Adrian", L"Cpl. Shephard"},
	{"BHL_CTF_Character_Tower", L"Pvt. Tower"},
	{"BHL_CTF_Character_Random_OF", L"Random"},
	{"BHL_CTF_ClassTitle_Barney", L"Barney"},
	{"BHL_CTF_ClassTitle_Cleansuit", L"Cleansuit Scientist"},
	{"BHL_CTF_ClassTitle_Gina", L"Gina"},
	{"BHL_CTF_ClassTitle_Gordon", L"Dr. Freeman"},
	{"BHL_CTF_ClassTitle_Otis", L"Otis"},
	{"BHL_CTF_ClassTitle_Scientist", L"Walter"},
	{"BHL_CTF_ClassTitle_Random_BM", L"Random"},
	{"BHL_CTF_ClassTitle_SquadLeader", L"Squad Leader"},
	{"BHL_CTF_ClassTitle_DrillSgt", L"Drill Sgt. Sharp"},
	{"BHL_CTF_ClassTitle_Grunt", L"Grunt Soldier"},
	{"BHL_CTF_ClassTitle_Recruit", L"Recruit"},
	{"BHL_CTF_ClassTitle_Adrian", L"Cpl. Shephard"},
	{"BHL_CTF_ClassTitle_Tower", L"Pvt. Tower"},
	{"BHL_CTF_ClassTitle_Random_OF", L"Random"},
};
}

EXPOSE_SINGLE_INTERFACE(CClientVGUI, IClientVGUI, ICLIENTVGUI_NAME);

namespace vgui2
{

HScheme VGui_GetDefaultScheme()
{
	return 0;
}

}

void CClientVGUI::Initialize(CreateInterfaceFn *pFactories, int iNumFactories)
{
	ConnectTier1Libraries(pFactories, iNumFactories);
	ConnectTier2Libraries(pFactories, iNumFactories);

	if (!vgui2::VGui_InitInterfacesList("CLIENT", pFactories, iNumFactories))
	{
		Error("Failed to intialize VGUI2\n");
		Assert(false);
	}

	// Override proportional scale
	// The Anniverssary Update changed the base resolution from 640x480 to 1280x720.
	// This causes all old UI to be down-scaled.
	vgui2::VGui_SetProportionalBaseCallback(&GetProportionalBase);

	// Add language files
	g_pVGuiLocalize->AddFile(g_pFullFileSystem, VGUI2_ROOT_DIR "resource/language/lambda-fix_%language%.txt");
	if (!g_pVGuiLocalize->Find("BHL_AdvOptions") ||
		!g_pVGuiLocalize->Find("BHL_AdvOptions_General") ||
		!g_pVGuiLocalize->Find("BHL_AdvOptions_HUD") ||
		!g_pVGuiLocalize->Find("BHL_AdvOptions_Cross") ||
		!g_pVGuiLocalize->Find("BHL_AdvOptions_Multiplayer") ||
		!g_pVGuiLocalize->Find("BHL_AdvOptions_About") ||
		!g_pVGuiLocalize->Find("BHL_AdvOptions_General_Input"))
		g_pVGuiLocalize->AddFile(g_pFullFileSystem, VGUI2_ROOT_DIR "resource/language/lambda-fix_english.txt");

	// Supply only missing tokens; keep any translations loaded from disk.
	for (auto &entry : kEnglishFallback)
		if (!g_pVGuiLocalize->Find(entry.name))
			g_pVGuiLocalize->AddString(entry.name, entry.value, "lambda_builtin_english");

	new CClientViewport();
	new CGameUIViewport();
}

void CClientVGUI::Start()
{
	g_pViewport->Start();
}

void CClientVGUI::SetParent(vgui2::VPANEL parent)
{
}

int CClientVGUI::UseVGUI1()
{
	return false;
}

void CClientVGUI::HideScoreBoard()
{
	g_pViewport->HideScoreBoard();
}

void CClientVGUI::HideAllVGUIMenu()
{
	g_pViewport->HideAllVGUIMenu();
}

void CClientVGUI::ActivateClientUI()
{
	g_pViewport->ActivateClientUI();
}

void CClientVGUI::HideClientUI()
{
	g_pViewport->HideClientUI();
}

void CClientVGUI::Shutdown()
{
	// Warning! Only called for CS & CZ
	// Do not use!
}

void CClientVGUI::GetProportionalBase(int &wide, int &tall)
{
	// Pre-HL25 values
	wide = 640;
	tall = 480;
}

static void DumpPanel(vgui2::VPANEL panel, int offset, bool bParentVisible, bool bDumpAll)
{
	constexpr int INDENT_WIDTH = 4;
	char indent[256];

	memset(indent, ' ', sizeof(indent));
	if (offset * INDENT_WIDTH >= sizeof(indent))
		offset = (sizeof(indent) - 1) / INDENT_WIDTH;
	indent[offset * INDENT_WIDTH] = '\0';

	int wide, tall, x, y;
	g_pVGuiPanel->GetSize(panel, wide, tall);
	g_pVGuiPanel->GetPos(panel, x, y);

	bool bIsVisible = g_pVGuiPanel->IsVisible(panel) && bParentVisible;
	Color color = console::GetColor();
	const char *visibleStr = "";
	if (bParentVisible)
	{
		if (bIsVisible)
		{
			color = ConColor::Green;
			visibleStr = " [Vis]";
		}
		else
		{
			color = ConColor::Red;
		}
	}

	char flags[32];
	snprintf(flags, sizeof(flags), "%s%s%s",
	    g_pVGuiPanel->IsKeyBoardInputEnabled(panel) ? "K" : "",
	    g_pVGuiPanel->IsMouseInputEnabled(panel) ? "M" : "",
	    g_pVGuiPanel->IsPopup(panel) ? "P" : "");

	const char *name = g_pVGuiPanel->GetName(panel);
	if (!name)
		name = "< null name >";
	else if (!name[0])
		name = "< no name >";

	ConPrintf(color, "%s%s [%s %d x %d] @ (%d; %d) [%s]%s\n", indent,
	    name,
	    g_pVGuiPanel->GetClassName(panel),
	    wide, tall, x, y, flags, visibleStr);

	if (bIsVisible || bDumpAll)
	{
		int count = g_pVGuiPanel->GetChildCount(panel);
		for (int i = 0; i < count; i++)
		{
			DumpPanel(g_pVGuiPanel->GetChild(panel, i), offset + 1, bIsVisible, bDumpAll);
		}
	}
}

CON_COMMAND(vgui_dumptree, "Dumps VGUI2 panel tree for debugging.")
{
	ConPrintf("Usage:\n");
	ConPrintf("    vgui_dumptree - show list of visible panels\n");
	ConPrintf("    vgui_dumptree all - show list of all panels\n");
	ConPrintf("Color coding:\n");
	ConPrintf("    Green - visible\n");
	ConPrintf("    Red - hidden\n");
	ConPrintf("\n");

	bool bDumpAll = ConCommand::ArgC() > 1 && !strcmp(ConCommand::ArgV(1), "all");
	DumpPanel(g_pEngineVGui->GetPanel(PANEL_ROOT), 0, true, bDumpAll);
}
