from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game'

def read(path): return (ROOT / path).read_text()

class CTFMissingPathTests(unittest.TestCase):
    def test_score_attribution_and_late_join(self):
        rules = read('server/op4/dlls/ctf/ctfplay_gamerules.cpp')
        killed = rules.split('void CHalfLifeCTFplay::PlayerKilled', 1)[1].split('const char* CHalfLifeCTFplay::GetTeamID', 1)[0]
        self.assertIn('v5->m_iCTFScore += 2;', killed)
        defended = killed.split('pPlayer->m_iTeamNum == v5->m_iTeamNum && pVictim->m_iTeamNum != v5->m_iTeamNum && pPlayer->m_nLastShotBy', 1)[1]
        self.assertIn('++v5->m_iCTFScore;', defended)
        self.assertIn('pfnWriteByte(v5->entindex())', defended)
        init = rules.split('void CHalfLifeCTFplay::InitHUD', 1)[1].split('void CHalfLifeCTFplay::', 1)[0]
        self.assertIn('MESSAGE_BEGIN(MSG_ONE, gmsgCTFScore', init)
        self.assertIn('other->m_iCTFScore > 255', init)
        flag = read('server/op4/dlls/ctf/CTFGoalFlag.cpp')
        self.assertEqual(flag.count('++returnPlayer->m_iCTFScore;'), 2)
        self.assertIn('returnPlayer->m_iTeamNum != pPlayer->m_iTeamNum', flag)
        self.assertIn('EHANDLE m_hReturnPlayer;', read('server/op4/dlls/ctf/CTFGoalFlag.h'))
        damage = read('server/player.cpp').split('FPlayerCanTakeDamage(this, pAttacker)', 1)[1]
        self.assertIn('attacker->m_iTeamNum != m_iTeamNum', damage.split('m_nLastShotBy =', 1)[0])
        client = read('client/hud/ag/ag_ctf.cpp').split('int AgHudCTF::MsgFunc_CTFScore', 1)[1].split('int AgHudCTF::MsgFunc_PlayerIcon', 1)[0]
        self.assertIn('GetPlayerInfo(playerIndex)->SetCTFScore(score)', client)

    def test_remaining_ctf_score_wire_paths(self):
        ball = read('server/op4/dlls/weapons/CDisplacerBall.cpp')
        self.assertIn('pPlayer->m_iCTFScore > 255', ball)
        triggers = read('server/triggers.cpp')
        self.assertIn('pOtherPlayer->m_iCTFScore > 255', triggers)
        self.assertIn('pfnWriteShort(pOtherPlayer->pev->frags)', triggers)

    def test_grapple_effect_and_legacy_marker_guard(self):
        grapple = read('server/op4/dlls/weapons/CGrapple.cpp').split('void CGrapple::UpdateEffect()', 1)[1].split('void CGrapple::DestroyEffect()', 1)[0]
        self.assertIn('else if (!m_pBeam)', grapple)
        self.assertIn('CreateBeam();', grapple)
        restore = read('server/util.cpp').split('int CRestore::ReadFields(', 1)[1]
        self.assertLess(restore.index('m_pdata->bufferSize - 2 * (int)sizeof(short)'), restore.index('i = ReadShort();'))

    def test_custom_icon_protocol_and_reset(self):
        client = read('client/hud/status_icons.cpp')
        header = read('client/hud/status_icons.h')
        self.assertIn('HookMessage<&CHudStatusIcons::MsgFunc_CustomIcon>("CustomIcon")', client)
        self.assertIn('MAX_CUSTOMSPRITES = 6', header)
        self.assertIn('memset(m_CustomList, 0, sizeof m_CustomList)', client)
        msg = client.split('int CHudStatusIcons::MsgFunc_CustomIcon(', 1)[1].split('// add the icon', 1)[0]
        expected = ['READ_BYTE()', 'READ_BYTE()', 'READ_STRING()', 'READ_BYTE()', 'READ_BYTE()', 'READ_BYTE()', 'READ_BYTE()', 'READ_BYTE()', 'READ_BYTE()', 'READ_BYTE()']
        import re
        self.assertEqual(re.findall(r'READ_(?:BYTE|STRING)\(\)', msg), expected)
        self.assertIn('index < 0 || index >= MAX_CUSTOMSPRITES', msg)
        self.assertIn('SPR_Load(path)', msg)
        self.assertIn('SPR_DrawAdditive(0, xPos, y, &icon.rc)', client)

    def test_custom_hud_refresh_and_slot_guard(self):
        player = read('server/player.cpp')
        self.assertIn('RefreshCustomHUD(this)', player)
        self.assertIn('m_iClientItems = ~m_iItems;', player)
        trigger = read('server/op4/dlls/ctf/CHUDIconTrigger.cpp')
        self.assertIn('entity->m_nCustomIndex < 0 || entity->m_nCustomIndex >= 6', trigger)
        self.assertIn('1u << entity->m_nCustomIndex', trigger)
        self.assertIn('pActivator && pActivator->IsPlayer()', trigger)

    def test_ctf_charges_are_scoped_and_stop_sounds(self):
        ctf = read('server/op4/dlls/ctf/ctfplay_gamerules.cpp')
        body = ctf.split('void CHalfLifeCTFplay::PlayerThink', 1)[1].split('BOOL CHalfLifeCTFplay::ClientCommand', 1)[0]
        for fragment in ('pPlayer->IsAlive()', 'CTFItem::PortableHEV', 'CTFItem::Regeneration',
                         'pPlayer->pev->armorvalue < 150', 'pPlayer->pev->health < 150',
                         'pPlayer->pev->armorvalue > 100', 'pPlayer->pev->health > 100',
                         'pPlayer->m_flNextHEVCharge = gpGlobals->time + 0.5',
                         'pPlayer->m_flNextHealthCharge = gpGlobals->time + 0.5',
                         'STOP_SOUND(pPlayer->edict(), CHAN_STATIC, "ctf/pow_armor_charge.wav")',
                         'STOP_SOUND(pPlayer->edict(), CHAN_STATIC, "ctf/pow_health_charge.wav")'):
            self.assertIn(fragment, body)
        self.assertIn('CHalfLifeMultiplay::PlayerThink(pPlayer)', body)

    def test_backpack_regenerates_active_weapon_ammo(self):
        ctf = read('server/op4/dlls/ctf/ctfplay_gamerules.cpp')
        body = ctf.split('void CHalfLifeCTFplay::PlayerThink', 1)[1].split('BOOL CHalfLifeCTFplay::ClientCommand', 1)[0]
        for fragment in ('CTFItem::Backpack', 'pPlayer->IsAlive()', 'pPlayer->m_pActiveItem',
                         'pPlayer->m_flNextAmmoCharge = gpGlobals->time + 0.75',
                         'case WEAPON_GLOCK: case WEAPON_MP5:', 'case WEAPON_GAUSS: case WEAPON_EGON:',
                         'case WEAPON_HANDGRENADE:', '->IncrementAmmo(pPlayer)',
                         '"ARgrenades", M203_GRENADE_MAX_CARRY',
                         'pPlayer->m_flNextBackpackGrenade = gpGlobals->time + 10',
                         'tr.flFraction < 1.0 && tr.pHit', 'if (!pOther || !pOther->IsPlayer())'):
            self.assertIn(fragment, body)

    def test_initial_player_icon_protocol_matches_updates(self):
        import re
        ctf = read('server/op4/dlls/ctf/ctfplay_gamerules.cpp')
        body = ctf.split('void InitItemsForPlayer(CBasePlayer* pPlayer)', 1)[1].split('CHalfLifeCTFplay::CHalfLifeCTFplay()', 1)[0]
        self.assertEqual(re.findall(r'WRITE_BYTE\(([^;]+)\);', body),
                         ['pOther->entindex()', '1', 'isFlag ? 1 : 0', 'bit'])
        self.assertIn('CTFItem::BlackMesaFlag', body)
        self.assertIn('CTFItem::Regeneration', body)
        self.assertIn('pOther->m_iItems & bit', body)

    def test_ctf_team_indices_and_disconnect_log_are_bounded(self):
        ctf = read('server/op4/dlls/ctf/ctfplay_gamerules.cpp')
        team_name = ctf.split('const char* GetTeamName(', 1)[1].split('CTFTeam GetWinningTeam()', 1)[0]
        self.assertIn('!pEntityInstance || !pEntityInstance->IsPlayer()', team_name)
        self.assertIn('index >= 0 && index < MaxTeams', team_name)
        disconnect = ctf.split('void CHalfLifeCTFplay::ClientDisconnected', 1)[1].split('void CHalfLifeCTFplay::PlayerSpawn', 1)[0]
        self.assertLess(disconnect.index('disconnectedTeam = GetTeamName'), disconnect.index('v2->m_iTeamNum = CTFTeam::None'))
        self.assertIn('disconnectedTeam);', disconnect)
        self.assertIn('pfnRandomLong(0, static_cast<int>(team_chars.size() / 2) - 1)', ctf)
        self.assertIn('iTeamNum >= 0 && iTeamNum < MaxTeams && iCharNum >= 0', ctf)

    def test_custom_icon_save_and_inherited_keys(self):
        trigger = read('server/op4/dlls/ctf/CHUDIconTrigger.cpp')
        header = read('server/op4/dlls/ctf/CHUDIconTrigger.h')
        for field, kind in [('m_flNextActiveTime', 'FIELD_TIME'), ('m_nCustomIndex', 'FIELD_INTEGER'),
                            ('m_iszCustomName', 'FIELD_STRING'), ('m_fIsActive', 'FIELD_CHARACTER'),
                            ('m_nLeft', 'FIELD_INTEGER'), ('m_nTop', 'FIELD_INTEGER'),
                            ('m_nWidth', 'FIELD_INTEGER'), ('m_nHeight', 'FIELD_INTEGER')]:
            self.assertIn(f'DEFINE_FIELD(CHUDIconTrigger, {field}, {kind})', trigger)
        self.assertIn('IMPLEMENT_SAVERESTORE(CHUDIconTrigger, CBaseToggle)', trigger)
        self.assertIn('int Restore(CRestore& restore) override;', header)
        body = trigger.split('void CHUDIconTrigger::KeyValue', 1)[1].split('void CHUDIconTrigger::UpdateUser', 1)[0]
        self.assertIn('CBaseToggle::KeyValue(pkvd);', body)
        player = read('server/player.cpp')
        self.assertNotIn('if (g_pGameRules->IsMultiplayer())\n\t\t\tRefreshCustomHUD(this);', player)
        self.assertIn('\n\t\tRefreshCustomHUD(this);', player)

    def test_status_icons_have_op4_capacity(self):
        header = read('client/hud/status_icons.h')
        self.assertIn('MAX_ICONSPRITES = 5', header)
        player = read('server/player.cpp')
        body = player.split('struct CTFHudItem', 1)[1].split('for (const auto &item : items)', 1)[0]
        for name in ('item_ctfljump', 'item_ctfphev', 'item_ctfbpack', 'item_ctfaccel', 'item_ctfregen'):
            self.assertIn(name, body)

    def test_player_icon_protocol_reaches_bhl_scoreboard(self):
        import re
        ctf = read('client/hud/ag/ag_ctf.cpp')
        self.assertIn('HookMessage<&AgHudCTF::MsgFunc_PlayerIcon>("PlayerIcon")', ctf)
        body = ctf.split('int AgHudCTF::MsgFunc_PlayerIcon(', 1)[1].split('unsigned int AgHudCTF::GetPlayerItems', 1)[0]
        self.assertEqual(re.findall(r'READ_BYTE\(\)', body), ['READ_BYTE()'] * 4)
        for token in ('iSize < 4', 'player < 1 || player > MAX_PLAYERS',
                      'slot != 0 && slot != 1', 'slot == 1 ? flags : CTFItem::ItemsMask',
                      'm_PlayerItems[player] |= item & allowed', 'm_PlayerItems[player] &= ~(item & allowed)'):
            self.assertIn(token, body)
        score = read('client/vgui/score_panel.cpp')
        self.assertIn('AgHudCTF::Get()->GetPlayerItems(client)', score)
        for label in ('[BM flag]', '[OF flag]', '[LJ]', '[HEV]', '[Pack]', '[Speed]', '[Regen]'):
            self.assertIn(label, score)
        self.assertIn('ClearPlayerItems(m_iIndex)', read('client/player_info.cpp'))
