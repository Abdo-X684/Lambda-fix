"""Source-level checks for the OP4 per-weapon prediction bridge."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game'
REPO_ROOT = Path(__file__).resolve().parents[1]

class WeaponPredictionStateTests(unittest.TestCase):
    def test_client_prediction_loop_uses_op4_clock_and_weapon_lookup(self):
        source = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        start = source.index('void HUD_WeaponsPostThink(')
        end = source.index('void CL_DLLEXPORT HUD_PostRunCmd', start)
        loop = source[start:end]

        self.assertIn('gpGlobals->time = gEngfuncs.GetClientTime();', loop)
        self.assertIn('gpGlobals->frametime = cmd->msec / 1000.0f;', loop)
        self.assertIn('pWeapon = OP4_GetLocalWeapon(from->client.m_iId);', loop)
        self.assertNotIn('switch (from->client.m_iId)', loop)
        self.assertIn('extern BOOL UTIL_UseOldWeapons();', source)
        lookup = source[source.index('static CBasePlayerWeapon *OP4_GetLocalWeapon'):]
        self.assertIn('if (UTIL_UseOldWeapons() || id <= WEAPON_NONE || id >= MAX_WEAPONS)', lookup)
        self.assertIn('return g_pWpns[id];', lookup)
        generator = (REPO_ROOT / 'merge/bhl_base.py').read_text()
        self.assertIn('op4-client-prediction-clock', generator)
        self.assertIn('op4-client-prediction-lookup', generator)

    def test_client_attack_delay_matches_op4_stateless_prediction(self):
        timing = (ROOT / 'shared/op4_weapon_timing.cpp').read_text()
        client_cmake = (ROOT / 'client/CMakeLists.txt').read_text()
        server = (ROOT / 'server/client.cpp').read_text()
        client = (ROOT / 'client/hl/hl_weapons.cpp').read_text()

        self.assertRegex(timing, r'#ifdef CLIENT_DLL\s+return delay;\s+#else')
        self.assertIn('OP4_ComputeNextAttackDelay(', timing)
        self.assertIn('CLIENT_DLL', client_cmake)
        # These creep-correction fields are local-only; neither crosses the
        # weapon_data_t prediction snapshot, so the client must use OP4's stub.
        for payload in (server, client):
            self.assertNotIn('m_flPrevPrimaryAttack', payload)
            self.assertNotIn('m_flLastFireTime', payload)

    def test_reference_serialization_hooks_follow_common_fields(self):
        server = (ROOT / 'server/client.cpp').read_text()
        client = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        self.assertLess(server.index('item->iuser3 = gun->m_fireState;'), server.index('gun->GetWeaponData(*item);'))
        self.assertLess(client.index('pCurrent->m_fireState = pfrom->iuser3;'), client.index('pCurrent->SetWeaponData(*pfrom);'))
        self.assertLess(client.index('pto->iuser3 = pCurrent->m_fireState;'), client.index('pCurrent->GetWeaponData(*pto);'))

    def test_shock_rifle_prediction_serializers_are_declared(self):
        header = (ROOT / 'server/op4/dlls/weapons/CShockRifle.h').read_text()
        self.assertIn('void GetWeaponData(weapon_data_t& data);', header)
        self.assertIn('void SetWeaponData(const weapon_data_t& data);', header)

    def test_op4_weapons_serialize_their_distinct_states(self):
        folder = ROOT / 'server/op4/dlls/weapons'
        for filename, state in [('CPipewrench.cpp', 'm_iSwingMode'), ('CSporeLauncher.cpp', 'm_ReloadState'), ('CM249.cpp', 'pev->body'), ('CEagle.cpp', 'm_bLaserActive')]:
            source = (folder / filename).read_text()
            for method in ('GetWeaponData', 'SetWeaponData'):
                body = source[source.index('::' + method):]
                self.assertIn(state, body[:450], filename + ' ' + method)

    def test_client_weapon_prediction_transfers_pump_and_reload_timers(self):
        server = (ROOT / 'server/client.cpp').read_text()
        client = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        spore = (ROOT / 'server/op4/dlls/weapons/CSporeLauncher.cpp').read_text()

        self.assertIn('item->m_flPumpTime = max(gun->m_flPumpTime, -0.001f);', server)
        self.assertIn('pCurrent->m_flPumpTime = pfrom->m_flPumpTime;', client)
        self.assertIn('pto->m_flPumpTime = pCurrent->m_flPumpTime;', client)
        # PumpTime is compared with gpGlobals->time on the server, so it is an
        # absolute deadline, not one of the countdown fields decayed per cmd.
        shotgun = (ROOT / 'server/shotgun.cpp').read_text()
        self.assertIn('m_flPumpTime = gpGlobals->time + 0.95;', shotgun)
        self.assertIn('m_flPumpTime < gpGlobals->time', shotgun)
        import re
        client_without_comments = re.sub(r'/\*.*?\*/|//[^\n]*', '', client, flags=re.S)
        self.assertNotIn('m_flPumpTime -=', client_without_comments)
        self.assertIn('data.m_flNextReload = m_flNextReload;', spore)
        self.assertIn('m_flNextReload = data.m_flNextReload;', spore)
        self.assertLess(client.index('pCurrent->GetWeaponData(*pto);'),
                        client.index('pto->m_flNextReload -= cmd->msec / 1000.0;'))

    def test_stateful_op4_weapons_serialize_prediction_specific_state(self):
        folder = ROOT / 'server/op4/dlls/weapons'
        required = {
            'CDisplacer.cpp': ('m_Mode', 'm_flStartTime', 'm_iImplodeCounter'),
            'CEagle.cpp': ('m_bLaserActive', 'm_bSpotVisible'),
            'CGrapple.cpp': ('m_FireState', 'm_bGrappling', 'm_bMissed', 'm_bMomentaryStuck'),
            'CKnife.cpp': ('m_iSwing',),
            'CM249.cpp': ('m_bAlternatingEject', 'm_bReloading', 'm_flReloadStart'),
            'CPenguin.cpp': ('m_fJustThrown',),
            'CSniperRifle.cpp': ('m_bReloading', 'm_flReloadStart'),
            'CSporeLauncher.cpp': ('m_ReloadState', 'm_flNextReload'),
        }
        for filename, fields in required.items():
            source = (folder / filename).read_text()
            self.assertIn('::GetWeaponData(', source, filename)
            self.assertIn('::SetWeaponData(', source, filename)
            get_body = source[source.index('::GetWeaponData('):source.index('::SetWeaponData(')]
            set_body = source[source.index('::SetWeaponData('):]
            for field in fields:
                with self.subTest(weapon=filename, field=field):
                    self.assertIn(field, get_body)
                    self.assertIn(field, set_body)

    def test_wrench_uses_op4_updated_attack_timing_and_native_sequence(self):
        wrench = (ROOT / 'server/op4/dlls/weapons/CPipewrench.cpp').read_text()
        self.assertEqual(wrench.count('GetNextAttackDelay(0.75)'), 2)  # regular miss
        self.assertEqual(wrench.count('GetNextAttackDelay(0.5)'), 2)   # regular hit
        self.assertEqual(wrench.count('GetNextAttackDelay(1.0)'), 4)  # heavy cooldown
        self.assertEqual(wrench.count('m_flNextPrimaryAttack = m_flNextSecondaryAttack = GetNextAttackDelay'), 1)
        self.assertNotIn('swingIndex', wrench)
        self.assertIn('switch (((m_iSwing++) % 2) + 1)', wrench)
        self.assertIn('m_iSwingMode = data.m_fInSpecialReload;', wrench)
        self.assertNotIn('data.iuser4 = m_iSwing;', wrench)
        self.assertNotIn('data.m_fAimedDamage = m_flBigSwingStart;', wrench)

    def test_stateful_op4_weapon_spawn_resets_prediction_fields(self):
        expected = {
            'CDisplacer': ('m_Mode = DisplacerMode::STARTED', 'm_flStartTime = 0',
                           'm_flSoundDelay = 0', 'm_iImplodeCounter = 0', 'm_iSoundState = 0'),
            'CEagle': ('m_bLaserActive = false', 'm_pLaser = nullptr'),
            'CGrapple': ('m_pTip = nullptr', 'm_pBeam = nullptr',
                         'm_FireState = FireState::OFF', 'm_bMissed = false',
                         'm_bMomentaryStuck = false'),
            'CKnife': ('m_iSwing = 0',),
            'CM249': ('m_bAlternatingEject = false', 'm_bReloading = false',
                      'm_flReloadStart = 0'),
            'CPenguin': ('m_fJustThrown = false',),
            'CSniperRifle': ('m_bReloading = false', 'm_flReloadStart = 0'),
            'CSporeLauncher': ('m_ReloadState = ReloadState::NOT_RELOADING',
                               'm_flNextReload = 0'),
        }
        folder = ROOT / 'server/op4/dlls/weapons'
        for weapon, fields in expected.items():
            source = (folder / f'{weapon}.cpp').read_text()
            start = source.index(f'void {weapon}::Spawn()')
            brace = source.index('{', start)
            depth = 0
            end = None
            for pos in range(brace, len(source)):
                if source[pos] == '{':
                    depth += 1
                elif source[pos] == '}':
                    depth -= 1
                    if depth == 0:
                        end = pos + 1
                        break
            self.assertIsNotNone(end, f'{weapon}::Spawn is unbalanced')
            spawn = source[start:end]
            for field in fields:
                with self.subTest(weapon=weapon, field=field):
                    self.assertIn(field, spawn)

    def test_stateful_op4_weapon_spawn_resets_prediction_fields(self):
        expected = {
            'CDisplacer': ('m_Mode = DisplacerMode::STARTED', 'm_flStartTime = 0',
                           'm_flSoundDelay = 0', 'm_iImplodeCounter = 0', 'm_iSoundState = 0'),
            'CEagle': ('m_bLaserActive = false', 'm_pLaser = nullptr'),
            'CGrapple': ('m_pTip = nullptr', 'm_pBeam = nullptr',
                         'm_FireState = FireState::OFF', 'm_bMissed = false',
                         'm_bMomentaryStuck = false'),
            'CKnife': ('m_iSwing = 0',),
            'CM249': ('m_bAlternatingEject = false', 'm_bReloading = false',
                      'm_flReloadStart = 0'),
            'CPenguin': ('m_fJustThrown = false',),
            'CPipewrench': ('m_iSwingMode = SWING_NONE', 'm_iSwing = 0',
                            'm_flBigSwingStart = 0'),
            'CShockRifle': ('m_flRechargeTime = 0', 'm_flSoundDelay = 0'),
            'CSniperRifle': ('m_bReloading = false', 'm_flReloadStart = 0'),
            'CSporeLauncher': ('m_ReloadState = ReloadState::NOT_RELOADING',
                               'm_flNextReload = 0'),
        }
        folder = ROOT / 'server/op4/dlls/weapons'
        for weapon, fields in expected.items():
            source = (folder / f'{weapon}.cpp').read_text()
            start = source.index(f'void {weapon}::Spawn()')
            brace = source.index('{', start)
            depth = 0
            end = None
            for pos in range(brace, len(source)):
                if source[pos] == '{':
                    depth += 1
                elif source[pos] == '}':
                    depth -= 1
                    if depth == 0:
                        end = pos + 1
                        break
            self.assertIsNotNone(end, f'{weapon}::Spawn is unbalanced')
            spawn = source[start:end]
            for field in fields:
                with self.subTest(weapon=weapon, field=field):
                    self.assertIn(field, spawn)

    def test_prediction_weapon_indices_are_bounded(self):
        client = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        helper = client[client.index('static CBasePlayerWeapon *OP4_GetLocalWeapon'):]
        self.assertIn('id <= WEAPON_NONE || id >= MAX_WEAPONS', helper)
        self.assertIn('return g_pWpns[id];', helper)
        loop = client[client.index('void HUD_WeaponsPostThink('):]
        self.assertIn('pWeapon = OP4_GetLocalWeapon(from->client.m_iId);', loop)
        self.assertIn('if (!pWeapon)', loop)
        self.assertIn('cmd->weaponselect > 0 && cmd->weaponselect < MAX_WEAPONS', client)
        self.assertLess(client.index('cmd->weaponselect < MAX_WEAPONS'), client.index('from->weapondata[cmd->weaponselect]'))
