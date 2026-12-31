"""Structural regression checks; these are not a GoldSrc runtime test."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4'

class RunTimerTests(unittest.TestCase):
    def test_server_protocol_and_controls(self):
        server = (ROOT / 'src/game/server/client.cpp').read_text()
        player = (ROOT / 'src/game/server/player.cpp').read_text()
        client = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        self.assertIn('REG_USER_MSG("RunTimer", 5)', player)
        self.assertIn('WRITE_LONG(milliseconds)', server)
        self.assertIn('WRITE_BYTE(g_runTimerRunning ? 1 : 0)', server)
        self.assertIn('iSize != 5', client)
        for cmd in ('start', 'stop', 'reset'):
            self.assertIn('lf_run_' + cmd, server)
            self.assertIn('CON_COMMAND(lf_timer_' + cmd, client)
        self.assertIn('g_runTimerSeconds += gpGlobals->frametime', server)
        self.assertIn('!gpGlobals->deathmatch', server)
        self.assertIn('"of0a0"', server)

    def test_ending_display_and_menu(self):
        boss = (ROOT / 'src/game/server/op4/dlls/geneworm.cpp').read_text()
        client = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        menu = (ROOT / 'gamedir/ui/resource/options/HudSubOptions.res').read_text()
        self.assertIn('RunTimer_StopOnGeneWorm();', boss[boss.index('void COFGeneWorm::DyingThink()'):])
        self.assertIn('cl_run_stop_geneworm("cl_run_stop_geneworm", "1", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO', client)
        self.assertIn('%03d', client)
        self.assertIn('hud_run_timer', client)
        self.assertNotIn('RunTimerCheckbox', menu)
        self.assertNotIn('Speedrun timer', menu)

    def test_layout_uses_hud_digits_and_bxt_default_anchor(self):
        client = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        self.assertIn('const int y = ScreenHeight / 2;', client)
        self.assertIn('const int firstDigit = gHUD.m_HUD_number_0;', client)
        self.assertIn('SPR_DrawAdditive(0, x, y, &gHUD.GetSpriteRect(sprite))', client)
        self.assertNotIn('DrawHudString(12, 12', client)

    def test_independent_color_and_checkbox_wiring(self):
        timer = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        hud = (ROOT / 'src/game/client/gameui/options/options_hud.cpp').read_text()
        colors = (ROOT / 'src/game/client/gameui/options/options_hud_colors.cpp').read_text()
        colors_res = (ROOT / 'gamedir/ui/resource/options/HudSubOptionsColors.res').read_text()
        self.assertIn('hud_run_timer_color("hud_run_timer_color", "255 160 0"', timer)
        self.assertIn('ParseColor(hud_run_timer_color.GetString(), runColor)', timer)
        self.assertNotIn('ParseColor(hud_speedometer_color.GetString(), runColor)', timer)
        self.assertNotIn('"RunTimerCheckbox"', hud)
        self.assertNotIn('m_pRunTimer', hud)
        self.assertNotIn('"RunTimerColorValue"', colors)
        self.assertNotIn('m_pRunTimerColorValue', colors)
        self.assertNotIn('"RunTimerColorValue"', colors_res)

    def test_general_autostart_options_and_precedence(self):
        timer = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        server = (ROOT / 'src/game/server/client.cpp').read_text()
        general = (ROOT / 'src/game/client/gameui/options/options_general.cpp').read_text()
        res = (ROOT / 'gamedir/ui/resource/options/GeneralSubOptions.res').read_text()
        for name, default, control, member in (
            ('cl_run_start_campaign', '1', 'RunStartCampaign', 'm_pRunStartCampaign'),
            ('cl_run_start_of1a1', '0', 'RunStartOf1a1', 'm_pRunStartOf1a1'),
        ):
            self.assertIn('"%s", "%s", FCVAR_BHL_ARCHIVE | FCVAR_USERINFO' % (name, default), timer)
            self.assertIn('pfnInfoKeyValue(info, "%s")' % name, server)
            self.assertNotIn('"%s"' % control, res)
            self.assertNotIn('"%s"' % control, general)
            self.assertNotIn('"%s"' % name, general)
            self.assertNotIn(member, general)
        self.assertIn('!campaign || !campaign[0] || atoi(campaign) != 0', server)
        self.assertIn('startCampaign && FStrEq(mapName, "of0a0")', server)
        self.assertIn('startOf1a1 && FStrEq(mapName, "of1a1")', server)
        self.assertIn('!g_runTimerAutoStartUsed && !g_runTimerStarted', server)
        self.assertIn('g_runTimerAutoStartUsed = true;', server)  # manual reset inhibits autostart

    def test_dedicated_timer_page_beside_crosshair_with_live_preview(self):
        overlay = ROOT.parent / 'merge/overrides/advanced-options'
        dialog = (ROOT / 'src/game/client/gameui/options/adv_options_dialog.cpp').read_text()
        self.assertEqual(dialog, (overlay / 'src/game/client/gameui/options/adv_options_dialog.cpp').read_text())
        self.assertIn('options_timer.h', dialog)
        self.assertIn('new CTimerSubOptions(this)', dialog)
        self.assertIn('AddPage(m_pDeferredPages[2], "#BHL_AdvOptions_Cross");', dialog)
        self.assertIn('AddPage(m_pDeferredPages[3], "#BHL_Timer_Title");', dialog)
        self.assertLess(dialog.index('AddPage(m_pDeferredPages[3], "#BHL_Timer_Title");'),
                        dialog.index('AddPage(m_pDeferredPages[4], "#BHL_AdvOptions_Multiplayer");'))
        for rel in ('src/game/client/gameui/options/options_timer.cpp',
                    'src/game/client/gameui/options/options_timer.h',
                    'src/game/client/gameui/options/color_picker.h',
                    'src/game/client/gameui/gameui_viewport.cpp',
                    'src/game/client/gameui/gameui_viewport.h',
                    'gamedir/ui/resource/options/TimerSubOptions.res'):
            self.assertEqual((ROOT / rel).read_bytes(), (overlay / rel).read_bytes(), rel)
        timer_res = (ROOT / 'gamedir/ui/resource/options/TimerSubOptions.res').read_text()
        self.assertNotIn('PreviewValue', timer_res)
        self.assertNotIn('HudNumbers', timer_res)
        self.assertNotIn('PreviewLabel', timer_res)
        self.assertNotIn('"fieldName"\t\t"ColorLabel"', timer_res)
        self.assertNotIn('TimerColorLabel', timer_res)
        self.assertIn('"fieldName"\t\t"ColorCvar"\n\t\t"xpos"\t\t"282"\n\t\t"ypos"\t\t"148"', timer_res)
        self.assertIn('"fieldName"\t\t"OptionsPanel"\n\t\t"xpos"\t\t"18"\n\t\t"ypos"\t\t"18"\n'
                      '\t\t"wide"\t\t"246"\n\t\t"tall"\t\t"210"', timer_res)
        self.assertIn('"fieldName"\t\t"PreviewPanel"\n\t\t"xpos"\t\t"282"\n\t\t"ypos"\t\t"18"\n'
                      '\t\t"wide"\t\t"204"\n\t\t"tall"\t\t"120"', timer_res)
        page = (ROOT / 'src/game/client/gameui/options/options_timer.cpp').read_text()
        self.assertNotIn('"PreviewLabel"', page)
        self.assertNotIn('"ColorLabel"', page)
        self.assertNotIn('"TimerColorLabel"', page)
        self.assertNotIn('m_pPreviewPanel->SetBounds(', page)
        self.assertNotIn('m_pOptionsPanel->SetBounds(', page)
        self.assertIn('"fieldName"\t\t"HintLabel"\n\t\t"xpos"\t\t"282"\n\t\t"ypos"\t\t"184"\n\t\t"wide"\t\t"204"', timer_res)
        for control in ('ShowTimer', 'StartCampaign', 'StartOf1a1', 'StopGeneWorm',
                        'ColorCvar', 'ResetTimer', 'StartTimer', 'StopTimer'):
            self.assertIn('"%s"' % control, page)
        self.assertIn('gEngfuncs.pfnClientCmd("lf_timer_reset")', page)
        self.assertIn('gEngfuncs.pfnClientCmd("lf_timer_start")', page)
        self.assertIn('gEngfuncs.pfnClientCmd("lf_timer_stop")', page)
        for name, xpos, command, label in (('ResetTimer', '18', 'resettimer', 'BHL_Timer_Reset'),
                                           ('StartTimer', '188', 'starttimer', 'BHL_Timer_Start'),
                                           ('StopTimer', '358', 'stoptimer', 'BHL_Timer_Stop')):
            self.assertIn('"fieldName"\t\t"%s"\n\t\t"xpos"\t\t"%s"\n\t\t"ypos"\t\t"252"\n'
                          '\t\t"wide"\t\t"128"\n\t\t"tall"\t\t"24"' % (name, xpos), timer_res)
            self.assertIn('"labelText"\t\t"#%s"\n\t\t"textAlignment"\t\t"center"\n'
                          '\t\t"textinsetx"\t\t"6"\n\t\t"Command"\t\t"%s"' % (label, command), timer_res)
        self.assertIn('const char kPreviewTimerText[] = "6:18.742";', page)
        self.assertNotIn('9:19:01:91', page)
        self.assertNotIn('1:23.456', page)
        self.assertIn('class CTimerPreviewPanel : public vgui2::Panel', page)
        self.assertIn('SPR_GetList("sprites/hud.txt", &spriteCount)', page)
        self.assertNotIn('free(spriteList)', page)
        self.assertIn('DecodeSpriteSheet(path, sheet)', page)
        self.assertIn('vgui2::surface()->DrawSetTextureRGBA(m_iDigitTextures[digit]', page)
        self.assertIn('vgui2::surface()->DrawSetTexture(m_iDigitTextures[digit]);', page)
        self.assertIn('vgui2::surface()->DrawTexturedRect(left, top, right, bottom);', page)
        self.assertNotIn('CHudRenderer::SpriteDrawAdditiveScaled', page)
        self.assertNotIn('absX', page)
        self.assertIn('vgui2::surface()->DrawFilledRect', page)
        self.assertIn('m_pPreviewPanel->SetTimerColor', page)
        renderer = (ROOT / 'src/game/client/hud_renderer.cpp').read_text()
        renderer_h = (ROOT / 'src/game/client/hud_renderer.h').read_text()
        self.assertIn('SpriteDrawAdditiveScaled', renderer_h)
        self.assertIn('void CHudRenderer::SpriteDrawAdditiveScaled', renderer)
        self.assertIn('GetActiveColorPickerColor(m_pColorCvar, liveColor)', page)
        self.assertIn('UpdatePreviewColor();', page.split('void CTimerSubOptions::OnThink()', 1)[1])
        viewport = (ROOT / 'src/game/client/gameui/gameui_viewport.cpp').read_text()
        self.assertIn('bool CGameUIViewport::GetActiveColorPickerColor', viewport)
        picker = (ROOT / 'src/game/client/gameui/options/color_picker.h').read_text()
        self.assertIn('Color GetSelectedColor() const', picker)
        cmake = (ROOT / 'src/game/client/CMakeLists.txt').read_text()
        self.assertIn('gameui/options/options_timer.cpp', cmake)
        backup = (ROOT / 'src/game/client/settings_backup.cpp').read_text()
        self.assertIn('"cl_run_stop_geneworm"', backup)
        self.assertIn('bhlcfg::Save();', dialog)
        self.assertIn('#include "bhlcfg.h"', dialog)
        self.assertIn('void Save();', (ROOT / 'src/game/client/bhlcfg.h').read_text())
        self.assertIn('void bhlcfg::Save()', (ROOT / 'src/game/client/bhlcfg.cpp').read_text())
        hud_res = (ROOT / 'gamedir/ui/resource/options/HudSubOptions.res').read_text()
        self.assertIn('"fieldName"\t\t"TimerBox"\n\t\t"xpos"\t\t"276"\n\t\t"ypos"\t\t"45"\n\t\t"wide"\t\t"214"', hud_res)
        self.assertIn('"fieldName"\t\t"ScaleBox"\n\t\t"xpos"\t\t"276"\n\t\t"ypos"\t\t"100"\n\t\t"wide"\t\t"214"', hud_res)

    def test_singleplayer_time_left_is_hidden(self):
        timer = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        time_left = timer.split('case 1: // multiplayer time left', 1)[1].split('case 2:', 1)[0]
        self.assertIn('gEngfuncs.GetMaxClients() > 1', time_left)
        self.assertNotIn('pMpTimelimit', time_left)
        self.assertNotIn('remaining', time_left)

    def test_timer_page_polish_and_color_chain(self):
        page = (ROOT / 'src/game/client/gameui/options/options_timer.cpp').read_text()
        res = (ROOT / 'gamedir/ui/resource/options/TimerSubOptions.res').read_text()
        timer = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        dialog = (ROOT / 'src/game/client/gameui/options/adv_options_dialog.cpp').read_text()
        picker_control = (ROOT / 'src/game/client/gameui/options/cvar_color.cpp').read_text()
        viewport = (ROOT / 'src/game/client/gameui/gameui_viewport.cpp').read_text()
        english = (ROOT / 'gamedir/ui/resource/language/lambda-fix_english.utf8.txt').read_text()
        russian = (ROOT / 'gamedir/ui/resource/language/lambda-fix_russian.utf8.txt').read_text()
        fallback = (ROOT / 'src/game/client/client_vgui.cpp').read_text()

        # Both runtime fallbacks match BXT's default yellow.
        self.assertIn('runColor = Color(255, 160, 0, 255);', timer)
        self.assertIn('Color m_Color = Color(255, 160, 0, 255);', page)

        # Preview digits load from hud.txt and sprite files without SPR_Init,
        # so the preview works before New Game; refresh when target resolution changes.
        self.assertIn('const int targetRes = GetPreviewTargetRes();', page)
        self.assertNotIn('free(spriteList)', page)
        self.assertIn('CreateNewTextureID(true)', page)
        self.assertIn('DrawSetTextureRGBA(m_iDigitTextures[digit]', page)
        self.assertIn('m_iLoadedRes = targetRes;', page)
        self.assertNotIn('gHUD.m_iRes', page)
        self.assertNotIn('m_bDigitsFromHud', page)

        # Every visible Timer page string uses a localization token present in both locales.
        tokens = (
            'BHL_Timer_Title', 'BHL_Timer_AutoStartHeading', 'BHL_Timer_BehaviorHeading',
            'BHL_Timer_ShowTimer', 'BHL_Timer_StartCampaign', 'BHL_Timer_StartOf1a1',
            'BHL_Timer_StopGeneWorm', 'BHL_Timer_Reset', 'BHL_Timer_Start', 'BHL_Timer_Stop',
            'BHL_Timer_ColorTitle', 'BHL_Timer_Hint',
        )
        for token in tokens:
            self.assertIn('#' + token, page + res + dialog)
            for locale in (english, russian):
                matching = [line for line in locale.splitlines() if line.startswith('"%s"' % token)]
                self.assertTrue(matching, token)
                self.assertTrue(matching[0].rstrip().endswith('"'), matching[0])
            self.assertIn(token, fallback)

        # Picker -> live preview -> Apply -> cvar -> in-game HUD color.
        self.assertIn('colorControl->SetPickedColor(kv->GetInt("color"));', viewport)
        self.assertIn('bool CGameUIViewport::GetActiveColorPickerColor', viewport)
        self.assertIn('m_NewColor.SetRawColor(rawColor);', picker_control)
        self.assertIn('snprintf(buf, sizeof(buf), "%s \\"%d %d %d\\"", m_pCvar->name, m_NewColor.r(), m_NewColor.g(), m_NewColor.b());', picker_control)
        self.assertIn('viewport->GetActiveColorPickerColor(m_pColorCvar, liveColor)', page)
        self.assertIn('m_pPreviewPanel->SetTimerColor(Color(color.r(), color.g(), color.b(), 255));', page)
        self.assertIn('m_Color = color;\n\t\tRepaint();', page)
        self.assertIn('m_pColorCvar->ApplyChanges();\n\tUpdatePreviewColor();', page)
        self.assertIn('ParseColor(hud_run_timer_color.GetString(), runColor)', timer)
        self.assertIn('SPR_Set(gHUD.GetSprite(sprite), runColor.r(), runColor.g(), runColor.b());', timer)

        # HUD color swatches and the crosshair preview also follow the live picker.
        self.assertIn('void CCvarColor::OnThink()', picker_control)
        self.assertIn('viewport->GetActiveColorPickerColor(this, liveColor)', picker_control)
        self.assertIn('m_pPreview->SetBgColor(preview);', picker_control)
        crosshair = (ROOT / 'src/game/client/gameui/options/options_crosshair.cpp').read_text()
        crosshair_h = (ROOT / 'src/game/client/gameui/options/options_crosshair.h').read_text()
        self.assertIn('virtual void OnThink();', crosshair_h)
        self.assertIn('void CCrosshairSubOptions::OnThink()', crosshair)
        self.assertIn('viewport->GetActiveColorPickerColor(m_pColorCvar, liveColor)', crosshair)
        self.assertIn('m_pPreviewImage->m_Settings.color = Color(color.r(), color.g(), color.b(), 255);', crosshair)
        overlay_options = ROOT.parent / 'merge/overrides/advanced-options/src/game/client/gameui/options'
        self.assertEqual(crosshair, (overlay_options / 'options_crosshair.cpp').read_text())
        self.assertEqual(crosshair_h, (overlay_options / 'options_crosshair.h').read_text())
        self.assertEqual(picker_control, (overlay_options / 'cvar_color.cpp').read_text())

    def test_opfor_server_builds_and_broadcasts_single_player_run_timer(self):
        prepare = (ROOT.parent / 'tools/prepare_op4_msvc_server.py').read_text()
        sr_server = (ROOT.parent / 'integration/op4_server/sr_server.cpp').read_text()
        sr_header = (ROOT.parent / 'integration/op4_server/sr_server.h').read_text()
        self.assertIn('REG_USER_MSG("RunTimer", 5)', prepare)
        self.assertIn('SR_Server_RunTimer_StartFrame();', prepare)
        self.assertIn('SR_Server_RunTimer_ClientCommand(pEntity, pcmd)', prepare)
        self.assertIn('SR_Server_OnClientDisconnect(pEntity);', prepare)
        self.assertIn('SR_Server_OnClientPutInServer(pEntity);', prepare)
        self.assertIn('SR_Server_RunTimer_StopOnGeneWorm();', prepare)
        self.assertIn('pfnInfoKeyValue(info, "cl_run_stop_geneworm")', sr_server)
        self.assertIn('g_runTimerSeconds += gpGlobals->frametime', sr_server)
        self.assertIn('WRITE_LONG(milliseconds)', sr_server)
        self.assertIn('WRITE_BYTE(g_runTimerRunning ? 1 : 0)', sr_server)
        self.assertIn('RunTimer_IsConnectedSlot(i, candidate)', sr_server)
        self.assertIn('RunTimer_IsConnectedSlot(i, recipient)', sr_server)
        self.assertIn('g_runTimerConnected[index] = true;', sr_server)
        self.assertIn('g_runTimerConnected[index] = false;', sr_server)
        self.assertNotIn('runner && runner->pev', sr_server)
        self.assertNotIn('recipient && recipient->pev', sr_server)
        self.assertIn('!campaign || !campaign[0] || atoi(campaign) != 0', sr_server)
        self.assertIn('FStrEq(mapName, "of0a0")', sr_server)
        self.assertIn('FStrEq(mapName, "of1a1")', sr_server)
        self.assertIn('"lf_run_start"', sr_server)
        self.assertIn('"lf_run_stop"', sr_server)
        self.assertIn('"lf_run_reset"', sr_server)
        for name in ('SR_Server_RunTimer_StartFrame', 'SR_Server_RunTimer_ClientCommand',
                     'SR_Server_RunTimer_Stop', 'SR_Server_RunTimer_StopOnGeneWorm',
                     'SR_Server_OnClientDisconnect'):
            self.assertIn(name, sr_header)

    def test_pause_timer_while_escape_menu_is_open_option(self):
        timer = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        view = (ROOT / 'src/game/client/view.cpp').read_text()
        page = (ROOT / 'src/game/client/gameui/options/options_timer.cpp').read_text()
        res = (ROOT / 'gamedir/ui/resource/options/TimerSubOptions.res').read_text()
        backup = (ROOT / 'src/game/client/settings_backup.cpp').read_text()
        fallback = (ROOT / 'src/game/client/client_vgui.cpp').read_text()
        english = (ROOT / 'gamedir/ui/resource/language/lambda-fix_english.utf8.txt').read_text()
        russian = (ROOT / 'gamedir/ui/resource/language/lambda-fix_russian.utf8.txt').read_text()
        self.assertIn('cl_run_pause_on_escape("cl_run_pause_on_escape", "1", FCVAR_BHL_ARCHIVE', timer)
        self.assertIn('extern bool g_bGamePaused;', timer)
        self.assertIn('cl_run_pause_on_escape.GetBool() && (g_bGamePaused || g_bServerPaused)', timer)
        self.assertIn('m_runTimerRunning && !bPausedByEscape', timer)
        self.assertIn('bool g_bGamePaused = false;', view)
        self.assertIn('g_bGamePaused = pparams->paused != 0;', view)
        # The ESC option was removed from the Timer page; the default
        # pause-on-ESC behavior stays active through the cvar.
        self.assertNotIn('PauseOnEscape', page)
        self.assertNotIn('PauseOnEscape', res)
        self.assertIn('"fieldName"\t\t"OptionsPanel"\n\t\t"xpos"\t\t"18"\n\t\t"ypos"\t\t"18"\n\t\t"wide"\t\t"246"\n\t\t"tall"\t\t"210"', res)
        self.assertIn('"fieldName"\t\t"StopGeneWorm"', res)
        self.assertIn('"cl_run_pause_on_escape"', backup)
        self.assertIn('BHL_Timer_PauseOnEscape', fallback)
        for locale in (english, russian):
            self.assertIn('"BHL_Timer_PauseOnEscape"', locale)

    def test_run_timer_resets_on_disconnect_and_keeps_across_loading(self):
        timer = (ROOT / 'src/game/client/hud/timer.cpp').read_text()
        header = (ROOT / 'src/game/client/hud/timer.h').read_text()
        hud = (ROOT / 'src/game/client/hud.cpp').read_text()
        self.assertIn('void Frame();', header)
        self.assertIn('CHudTimer::Get()->Frame();', hud)
        frame = timer.split('void CHudTimer::Frame()', 1)[1].split(
            'int CHudTimer::MsgFunc_Timer', 1)[0]
        self.assertIn('m_flRunTimerDisconnectedTime >= 1.0', frame)
        self.assertIn('IsMainMenuVisible() && !m_bRunTimerLoadPending', frame)
        self.assertIn('m_flLastRunTimerTime = gEngfuncs.GetClientTime();', frame)
        self.assertIn('void NotifyLoadCommand();', header)
        self.assertIn('bool m_bRunTimerLoadPending = false;', header)
        self.assertIn('double m_flRunTimerLoadTime = 0.0;', header)
        self.assertIn('RunTimerLoadCommand', timer)
        self.assertIn('RunTimerReloadCommand', timer)
        self.assertIn('s_pfnRunTimerLoadCommand = item->function;', timer)
        self.assertIn('s_pfnRunTimerReloadCommand = item->function;', timer)
        self.assertIn('void CHudTimer::NotifyLoadCommand()', timer)
        for reset in ('m_runTimerRunning = false;', 'm_runTimerTime = 0.0;',
                      'm_runTimerAutoStartUsed = false;', 'm_runTimerLastMap[0] = 0;'):
            self.assertIn(reset, frame)
        self.assertIn('m_flRunTimerDisconnectedTime = -1.0;', frame)
        think = timer.split('void CHudTimer::Think(void)', 1)[1]
        self.assertIn('m_flRunTimerDisconnectedTime = -1.0;', think)
        self.assertIn('m_bRunTimerLoadPending', frame)
        self.assertNotIn('if (!strcmp(mapName, "of0a0") && m_runTimerLastMap[0])', think)
        self.assertIn('double m_flRunTimerDisconnectedTime = -1.0;', header)
        viewport = (ROOT / 'src/game/client/gameui/gameui_viewport.cpp').read_text()
        viewport_h = (ROOT / 'src/game/client/gameui/gameui_viewport.h').read_text()
        self.assertIn('bool IsMainMenuVisible();', viewport_h)
        self.assertIn('bool IsMainMenuVisible()', viewport)
        self.assertIn('!IsPanelVisibleByName(gameUIRoot, "LoadingDialog")', viewport)

    def test_legacy_use_slowdown_is_enabled_for_object_boost(self):
        client = (ROOT / 'src/game/client/hud_redraw.cpp').read_text()
        server = (ROOT / 'src/game/server/gamerules.cpp').read_text()
        prepare = (ROOT.parent / 'tools/prepare_op4_msvc_server.py').read_text()
        self.assertIn('ConVar cl_useslowdown("cl_useslowdown", "0"', client)
        self.assertIn('ConVar mp_useslowdown("mp_useslowdown", "0"', server)
        self.assertIn('VectorScale(pmove->velocity, 0.3, pmove->velocity);', prepare)
        self.assertIn('pmove->maxspeed *= 1.0f / 3.0f;', prepare)  # exact-removal anchor
