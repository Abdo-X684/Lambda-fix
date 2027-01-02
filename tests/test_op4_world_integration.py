from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'bhl-op4/src/game/server'

def text(name): return (SERVER / name).read_text()
def function(source, start, end): return source.split(start, 1)[1].split(end, 1)[0]

class WorldIntegrationTests(unittest.TestCase):
    def test_op4_monster_map_options_and_save(self):
        monsters, talk = text('monsters.cpp'), text('talkmonster.cpp')
        self.assertIn('bool m_DisallowItemDropping = false;', text('basemonster.h'))
        self.assertIn('DEFINE_FIELD(CBaseMonster, m_DisallowItemDropping, FIELD_CHARACTER)', monsters)
        self.assertIn('m_DisallowItemDropping = atoi(pkvd->szValue) == 0;', monsters)
        drop = function(monsters, 'CBaseEntity *CBaseMonster ::DropItem', '//=========================================================')
        self.assertLess(drop.index('if (m_DisallowItemDropping)'), drop.index('CBaseEntity::Create'))
        self.assertIn('bool m_fStartSuspicious = false;', text('talkmonster.h'))
        self.assertIn('DEFINE_FIELD(CTalkMonster, m_fStartSuspicious, FIELD_CHARACTER)', talk)
        self.assertIn('m_fStartSuspicious = atoi(pkvd->szValue) != 0;', talk)
        self.assertIn('m_fStartSuspicious && !HasMemory(bits_MEMORY_PROVOKED)', talk)
        self.assertIn('Remember(bits_MEMORY_PROVOKED);', talk)

    def test_ctf_worldspawn_key_reaches_rules_selector(self):
        world = function(text('world.cpp'), 'void CWorld ::KeyValue', '\n}')
        self.assertIn('FStrEq(pkvd->szKeyName, "defaultctf")', world)
        self.assertIn('pev->spawnflags |= SF_WORLD_CTF;', world)
        self.assertIn('pkvd->fHandled = TRUE;', world.split('"defaultctf"', 1)[1])
        self.assertIn('pWorld->pev->spawnflags & SF_WORLD_CTF', text('gamerules.cpp'))
        self.assertIn('g_pGameRules = InstallGameRules(this);', text('world.cpp'))

    def test_ruleset_priority_matches_op4_updated_multiplayer(self):
        rules = text('gamerules.cpp')
        header = text('gamerules.h')
        selector = function(rules, 'CGameRules *InstallGameRules(CBaseEntity *pWorld)', '\n}')
        markers = (
            'if (0 == gpGlobals->deathmatch)',
            'if (coopplay.value > 0)',
            'if ((pWorld->pev->spawnflags & SF_WORLD_CTF) != 0)',
            'if (teamplay.value > 0)',
            'if ((int)gpGlobals->deathmatch == 1)',
        )
        positions = [selector.index(marker) for marker in markers]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn('ctfplay.value', selector)
        self.assertNotIn('sv_busters', selector)
        self.assertIn('extern CGameRules *InstallGameRules(CBaseEntity *pWorld);', header)
        upstream = text('op4/reference/dlls/gamerules.cpp')
        upstream_selector = function(
            upstream, 'CGameRules* InstallGameRules(CBaseEntity* pWorld)', '\n}')
        normalize = lambda source: re.sub(r'\s+', '', source).replace('SERVER_EXECUTE_HL()', 'SERVER_EXECUTE()')
        self.assertEqual(normalize(selector), normalize(upstream_selector))

    def test_camera_view_is_restored_after_load(self):
        player = text('player.cpp')
        self.assertIn('DEFINE_FIELD(CBasePlayer, m_hViewEntity, FIELD_EHANDLE)', player)
        restore = function(player, 'int CBasePlayer::Restore(CRestore &restore)', 'void CBasePlayer::SelectNextItem')
        self.assertIn('m_bResetViewEntity = true;', restore)
        pre = function(player, 'void CBasePlayer::PreThink(void)', 'void CBasePlayer::Jump(')
        self.assertIn('if (m_bResetViewEntity)', pre)
        self.assertIn('SET_VIEW(edict(), viewEntity->edict());', pre)
        camera = function(text('triggers.cpp'), 'void CTriggerCamera::Use(', 'void CTriggerCamera::Move(')
        self.assertIn('->m_hViewEntity = this;', camera)
        self.assertIn('player->m_hViewEntity = NULL;', camera)
        self.assertIn('player->m_bResetViewEntity = false;', camera)

    def test_ctf_accelerator_and_carrier_damage_tracking(self):
        damage = function(text('player.cpp'), 'int CBasePlayer ::TakeDamage(', 'void CBasePlayer ::')
        self.assertIn('g_pGameRules->IsCTF() && pAttacker && pAttacker->IsPlayer()', damage)
        self.assertIn('attacker->m_iItems & CTFItem::Acceleration', damage)
        self.assertIn('flDamage *= 1.6f;', damage)
        self.assertIn('m_nLastShotBy = attacker->entindex();', damage)
        self.assertIn('m_flLastShotTime = gpGlobals->time;', damage)

    def test_ctf_item_hud_sends_state_and_reference_colours(self):
        player = text('player.cpp')
        self.assertIn('g_pGameRules->IsCTF() && gmsgPlayerIcon && gmsgStatusIcon', player)
        for icon in ('item_ctfljump', 'item_ctfphev', 'item_ctfbpack', 'item_ctfaccel', 'item_ctfregen'):
            self.assertIn('"' + icon + '"', player)
        self.assertIn('{CTFItem::PortableHEV, "item_ctfphev", 128, 160, 255}', player)
        self.assertIn('m_iItems ^ m_iClientItems', player)
        self.assertIn('MESSAGE_BEGIN(MSG_ONE, gmsgStatusIcon, NULL, pev)', player)
        self.assertIn('MESSAGE_BEGIN(MSG_ALL, gmsgPlayerIcon)', player)
        self.assertIn('WRITE_BYTE(active ? 1 : 0)', player)

    def test_class_ids_and_bounded_reference_matrix(self):
        h = text('cbase.h')
        self.assertRegex(h, r'#define CLASS_VEHICLE\s+14\b')
        self.assertRegex(h, r'#define CLASS_ALIEN_RACE_X\s+15\b')
        self.assertRegex(h, r'#define CLASS_HUMAN_MILITARY_FRIENDLY\s+16\b')
        s = function(text('monsters.cpp'), 'int CBaseMonster::IRelationship', '// FindCover')
        rows = re.findall(r'/\*[^*]+\*/\s*\{\s*((?:R_\w+\s*,?\s*)+)\}', s)
        self.assertEqual(len(rows), 16)
        matrix = [re.findall(r'R_\w+', row) for row in rows]
        self.assertTrue(all(len(row) == 16 for row in matrix))
        self.assertEqual(matrix[14][2], 'R_AL')  # ally towards player
        self.assertEqual(matrix[15][2], 'R_HT')  # Race X towards player
        self.assertEqual(matrix[4][14], 'R_HT')  # hostile soldiers towards allies
        self.assertIn('selfClass >= 16 || targetClass < 0 || targetClass >= 16', s)
        self.assertIn('targetClass == CLASS_VEHICLE) return R_NO', s)
        self.assertIn('targetClass == CLASS_HUMAN_MILITARY_FRIENDLY) targetClass = 14', s)

    def test_rope_loop_and_save_fields(self):
        h, s = text('player.h'), text('player.cpp')
        self.assertIn('CRope *m_pRope = nullptr;', h)
        self.assertIn('BOOL m_bIsClimbing = FALSE;', h)
        for field, kind in [('m_pRope','FIELD_CLASSPTR'), ('m_flLastClimbTime','FIELD_TIME'),
                            ('m_bIsClimbing','FIELD_BOOLEAN'), ('m_DisplacerReturn','FIELD_POSITION_VECTOR')]:
            self.assertIn(f'DEFINE_FIELD(CBasePlayer, {field}, {kind})', s)
        pre = function(s, 'void CBasePlayer::PreThink(void)', 'void CBasePlayer::Jump(')
        for required in ('m_pRope->GetAttachedObjectsPosition()', 'm_pRope->MoveUp(flDelta)',
                         'm_pRope->MoveDown(flDelta)', 'm_pRope->DetachObject()', 'm_afButtonPressed & IN_JUMP',
                         '(pev->button & (IN_FORWARD | IN_BACK))', 'm_afButtonPressed & IN_USE'):
            self.assertIn(required, pre)
        self.assertNotIn('gpGlobals->v_forward.z < 0.0', pre)
        post = function(s, 'void CBasePlayer::PostThink()', 'void CBasePlayer::Spawn(void)')
        self.assertIn('pev->origin = m_pRope->GetAttachedObjectsPosition();', post)
        prepare = (ROOT / 'tools/prepare_op4_msvc_server.py').read_text()
        self.assertNotIn('dlls/player.cpp rope jump release', prepare)
        self.assertNotIn('if ((pev->button & IN_JUMP) != 0)', prepare)
        self.assertIn('if ((m_afButtonPressed & IN_JUMP) != 0)', prepare)
        self.assertIn('dlls/player.cpp rope position pin in PostThink', prepare)
        self.assertIn('rope PreThink block markers not found', prepare)
        self.assertIn('Use lets go of the rope without jumping.', prepare)
        self.assertIn('pTrain && pTrain->Classify() == CLASS_VEHICLE', pre)

    def test_rope_jump_state_reaches_the_client(self):
        repo = ROOT
        server = (repo / 'integration/op4_server/sr_server.cpp').read_text()
        header = (repo / 'integration/op4_server/sr_server.h').read_text()
        prepare = (repo / 'tools/prepare_op4_msvc_server.py').read_text()
        client = (repo / 'bhl-op4/src/game/client/input.cpp').read_text()
        hud = (repo / 'merge/overrides/op4-ctf-menus/src/game/client/hud.cpp').read_text()
        self.assertIn('void SR_Server_RopeState_StartFrame();', header)
        self.assertIn('player->IsOnRope() ? 1 : 0', server)
        self.assertIn('REG_USER_MSG("RopeState", 1)', prepare)
        self.assertIn('SR_Server_RopeState_StartFrame();', prepare)
        self.assertIn('IN_MsgFunc_RopeState', client)
        self.assertIn('BEGIN_READ(pbuf, iSize);', client)
        self.assertIn('g_bOnRope = READ_BYTE() != 0;', client)
        self.assertIn('// Always send jump while held, like original OP4/GoldSrc. BHL\'s', client)
        self.assertIn('// cl_jumptype airborne filter blocked Space on OP4 ropes.', client)
        self.assertNotIn('g_bRopeJumpSuppressed', client)
        self.assertIn('isWalking && !onRope', client)
        self.assertIn('pfnHookUserMsg((char *)"RopeState", IN_MsgFunc_RopeState);', client)
        self.assertIn('pfnHookUserMsg((char *)"RopeState", IN_MsgFunc_RopeState);', hud)
        cdll = (repo / 'bhl-op4/src/game/client/cdll_int.cpp').read_text()
        self.assertIn('extern bool g_bOnRope;', cdll)
        self.assertIn('if (!server && g_bOnRope)', cdll)
        self.assertIn('ppmove->cmd.buttons = 0;', cdll)

    def test_rope_missing_entity_is_handled(self):
        pre = function(text('player.cpp'), 'void CBasePlayer::PreThink(void)', 'void CBasePlayer::Jump(')
        self.assertIn('(m_afPhysicsFlags & PFLAG_ONROPE) && !m_pRope', pre)
        self.assertIn('m_afPhysicsFlags &= ~PFLAG_ONROPE;', pre)
        displacer = text('op4/dlls/weapons/CDisplacer.cpp')
        self.assertIn('if (m_pPlayer->GetRope())\n\t\t\tm_pPlayer->GetRope()->DetachObject();', displacer)

    def test_autoaim_uses_supplied_projectile_origin(self):
        self.assertIn('Vector GetAutoaimVectorFromPoint(const Vector &vecSrc, float flDelta);', text('player.h'))
        s = function(text('player.cpp'), 'Vector CBasePlayer ::GetAutoaimVector(float flDelta)', 'Vector CBasePlayer ::AutoaimDeflection')
        self.assertIn('return GetAutoaimVectorFromPoint(GetGunPosition(), flDelta);', s)
        self.assertIn('Vector vecSrc = source;', s)
        self.assertIn('AutoaimDeflection(vecSrc, flDist, flDelta)', s)

    def test_grapple_animation_is_defined_and_handled(self):
        header = text('player.h')
        self.assertIn('PLAYER_ATTACK1,\n\tPLAYER_GRAPPLE,', header)
        anim = function(text('player.cpp'), 'void CBasePlayer::SetAnimation(PLAYER_ANIM playerAnim)', 'void CBasePlayer::TabulateAmmo')
        self.assertIn('case PLAYER_GRAPPLE:', anim)
        self.assertIn('m_IdealActivity = speed == 0 ? ACT_HOVER : ACT_SWIM;', anim)

    def test_shock_lifecycle_and_gibs(self):
        self.assertIn('RunAI();\n\n\tUpdateShockEffect();', text('monsters.cpp'))
        self.assertIn('UpdateShockEffect();', function(text('player.cpp'), 'void CBasePlayer::PreThink(void)', 'void CBasePlayer::Jump('))
        combat = text('combat.cpp')
        self.assertIn('CLASS_HUMAN_MILITARY_FRIENDLY)', combat)
        self.assertIn('CLASS_ALIEN_RACE_X)', combat)
        self.assertIn('Remember(bits_MEMORY_KILLED);\n\tClearShockEffect();', combat)

    def test_equipment_and_shock_state_save(self):
        rules = text('maprules.cpp')
        self.assertIn('DEFINE_ARRAY(CGamePlayerEquip, m_weaponNames, FIELD_STRING, MAX_EQUIP)', rules)
        self.assertIn('DEFINE_ARRAY(CGamePlayerEquip, m_weaponCount, FIELD_INTEGER, MAX_EQUIP)', rules)
        monsters = text('monsters.cpp')
        self.assertIn('DEFINE_FIELD(CBaseMonster, m_fShockEffect, FIELD_BOOLEAN)', monsters)
        self.assertIn('DEFINE_FIELD(CBaseMonster, m_flShockTime, FIELD_TIME)', monsters)
        self.assertIn('DEFINE_FIELD(CBaseMonster, m_OldRenderColor, FIELD_VECTOR)', monsters)

    def test_dead_hev_uses_op4_model_and_bounded_pose(self):
        s = function(text('player.cpp'), 'void CDeadHEV ::Spawn(void)', 'class CStripWeapons')
        self.assertIn('PRECACHE_MODEL("models/deadhaz.mdl")', s)
        self.assertIn('SET_MODEL(ENT(pev), "models/deadhaz.mdl")', s)
        self.assertIn('m_iPose < 0 || m_iPose >= ARRAYSIZE(m_szPoses)', s)

    def test_op4_lower_tentacle_model(self):
        s = text('tentacle.cpp')
        self.assertIn('#define SF_TENTACLE_USE_LOWER_MODEL (1 << 6)', s)
        self.assertIn('PRECACHE_MODEL("models/tentacle3.mdl")', s)
        self.assertIn('? "models/tentacle3.mdl" : "models/tentacle2.mdl"', s)

    def test_hornet_recharge_time_is_saved(self):
        header, source = text('weapons.h'), text('weapons.cpp')
        hgun = header.split('class CHgun : public CBasePlayerWeapon', 1)[1].split('class ', 1)[0]
        self.assertIn('static TYPEDESCRIPTION m_SaveData[];', hgun)
        self.assertIn('DEFINE_FIELD(CHgun, m_flRechargeTime, FIELD_TIME)', source)
        self.assertIn('IMPLEMENT_SAVERESTORE(CHgun, CBasePlayerWeapon)', source)
        self.assertIn('m_flRechargeTime < gpGlobals->time', text('hornetgun.cpp'))

    def test_displacer_schedules_target_cleanup_and_checks_owner(self):
        s = text('op4/dlls/weapons/CDisplacerBall.cpp')
        body = function(s, 'void CDisplacerBall::KillThink()', 'void CDisplacerBall::InitBeams()')
        self.assertIn('pTarget->SetThink(&CBaseEntity::SUB_Remove);', body)
        self.assertIn('pTarget->pev->nextthink = gpGlobals->time + 0.1;', body)
        self.assertLess(body.index('pTarget->SetThink'), body.index('pTarget->pev->nextthink'))
        self.assertIn('if (pOwner && pOwner->IsPlayer())', s)

    def test_grapple_tip_and_transient_effect_save_paths(self):
        weapon = text('op4/dlls/weapons/CGrapple.cpp')
        tip = text('op4/dlls/weapons/CGrappleTip.cpp')
        for field, kind in [('m_pTip', 'FIELD_CLASSPTR'), ('m_flDamageTime', 'FIELD_TIME'),
                            ('m_bGrappling', 'FIELD_CHARACTER'), ('m_bMissed', 'FIELD_CHARACTER'),
                            ('m_bMomentaryStuck', 'FIELD_CHARACTER')]:
            self.assertIn(f'DEFINE_FIELD(CGrapple, {field}, {kind})', weapon)
        for field, kind in [('m_GrappleType', 'FIELD_INTEGER'), ('m_bIsStuck', 'FIELD_CHARACTER'),
                            ('m_bMissed', 'FIELD_CHARACTER'), ('m_hGrappleTarget', 'FIELD_EHANDLE'),
                            ('m_vecOriginOffset', 'FIELD_VECTOR')]:
            self.assertIn(f'DEFINE_FIELD(CGrappleTip, {field}, {kind})', tip)
        self.assertIn('if (m_pTip && !m_pBeam)', weapon)
        self.assertIn('if (!m_pTip && m_FireState != FireState::OFF && m_flShootTime == 0)', weapon)
        self.assertIn('restore.ReadFields("CGrappleTip", this, m_SaveData', tip)

    def test_displacer_saves_target_and_recreates_temporary_beams(self):
        s = text('op4/dlls/weapons/CDisplacerBall.cpp')
        self.assertIn('DEFINE_FIELD(CDisplacerBall, m_hDisplacedTarget, FIELD_EHANDLE)', s)
        self.assertIn('memset(m_pBeam, 0, sizeof(m_pBeam));', s)
        self.assertIn('m_pBeam[m_uiBeams]->pev->spawnflags |= SF_BEAM_TEMPORARY;', s)
        self.assertIn('restore.ReadFields("CDisplacerBall", this, m_SaveData', s)

if __name__ == '__main__': unittest.main()
