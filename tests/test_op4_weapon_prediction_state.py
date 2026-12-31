"""Source-level checks for the OP4 per-weapon prediction bridge."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'bhl-op4/src/game'
REPO_ROOT = Path(__file__).resolve().parents[1]

class WeaponPredictionStateTests(unittest.TestCase):
    def test_client_prediction_loop_uses_op4_absolute_clock_and_weapon_lookup(self):
        source = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        start = source.index('void HUD_WeaponsPostThink(')
        end = source.index('void CL_DLLEXPORT HUD_PostRunCmd', start)
        loop = source[start:end]

        self.assertIn('gpGlobals->time = gEngfuncs.GetClientTime();', loop)
        self.assertNotIn('gpGlobals->time = time;', loop)
        self.assertIn('gpGlobals->frametime = cmd->msec / 1000.0f;', loop)
        reference = (ROOT / 'client/op4/hl/hl_weapons.cpp').read_text()
        self.assertIn('gpGlobals->time = gEngfuncs.GetClientTime(); //time;', reference)
        self.assertIn('pWeapon = OP4_GetLocalWeapon(from->client.m_iId);', loop)
        self.assertNotIn('switch (from->client.m_iId)', loop)
        self.assertIn('extern BOOL UTIL_UseOldWeapons();', source)
        lookup = source[source.index('static CBasePlayerWeapon *OP4_GetLocalWeapon'):]
        self.assertIn('if (UTIL_UseOldWeapons() || id <= WEAPON_NONE || id >= MAX_WEAPONS)', lookup)
        self.assertIn('return g_pWpns[id];', lookup)
        generator = (REPO_ROOT / 'merge/bhl_base.py').read_text()
        self.assertIn('op4-client-prediction-clock', generator)
        self.assertIn('op4-client-prediction-lookup', generator)

    def test_prediction_clientdata_ammo_keeps_native_op4_loop_semantics(self):
        source = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        start = source.index('void HUD_WeaponsPostThink(')
        end = source.index('void CL_DLLEXPORT HUD_PostRunCmd', start)
        loop = source[start:end]
        self.assertNotIn('if (pCurrent == pWeapon)', loop)
        self.assertNotIn('if (pCurrent == player.m_pActiveItem)', loop)
        self.assertIn('pCurrent->SetWeaponData(*pfrom);', loop)
        self.assertIn('pCurrent->GetWeaponData(*pto);', loop)
        self.assertIn('player.m_rgAmmo[pCurrent->m_iPrimaryAmmoType] =', loop)
        self.assertIn('to->client.vuser4[1] =', loop)
        generator = (REPO_ROOT / 'merge/bhl_base.py').read_text()
        self.assertNotIn('op4-client-prediction-active-ammo-in', generator)
        self.assertNotIn('op4-client-prediction-active-ammo-out', generator)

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

    def test_shock_rifle_recharge_deadline_is_synced_without_rewriting_methods(self):
        header = (ROOT / 'server/op4/dlls/weapons/CShockRifle.h').read_text()
        weapons = (ROOT / 'server/weapons.h').read_text()
        server = (ROOT / 'server/client.cpp').read_text()
        client = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        prepare = (REPO_ROOT / 'tools/prepare_op4_msvc_server.py').read_text()
        self.assertIn('GetPredictedRechargeTime() const override { return m_flRechargeTime; }', header)
        self.assertIn('SetPredictedRechargeTime(float flTime) override', header)
        self.assertIn('virtual float GetPredictedRechargeTime() const', weapons)
        self.assertIn('virtual void SetPredictedRechargeTime(float flTime)', weapons)
        self.assertIn('item->fuser4 = gun->GetPredictedRechargeTime();', server)
        self.assertIn('pCurrent->SetPredictedRechargeTime(pfrom->fuser4);', client)
        self.assertIn('pto->fuser4 = pCurrent->GetPredictedRechargeTime();', client)
        self.assertNotIn('GetPredictedRechargeTime() - gpGlobals->time', server)
        self.assertNotIn('gpGlobals->time + pfrom->fuser4', client)
        self.assertLess(client.index('pCurrent->SetWeaponData(*pfrom);'),
                        client.index('pCurrent->SetPredictedRechargeTime(pfrom->fuser4);'))
        self.assertLess(client.index('pCurrent->GetWeaponData(*pto);'),
                        client.index('pto->fuser4 = pCurrent->GetPredictedRechargeTime();'))
        delta = (REPO_ROOT / 'data/delta.lst').read_text()
        weapon_delta = delta.split('weapon_data_t none', 1)[1].split('event_t none', 1)[0]
        self.assertIn('DEFINE_DELTA( fuser4, DT_SIGNED | DT_FLOAT, 22, 1000.0 )', weapon_delta)
        package = (REPO_ROOT / 'tools/package_op4_current_windows.py').read_text()
        self.assertIn('files["gearbox_addon/delta.lst"] = (ROOT / "data/delta.lst").read_bytes()', package)
        self.assertIn('dlls/client.cpp shock recharge prediction sync', prepare)
        self.assertIn('item->fuser4 = gun->GetPredictedRechargeTime();', prepare)
        self.assertIn('dlls/weapons/CShockRifle.h shock recharge accessors', prepare)
        self.assertIn('client.cpp missing shock rifle recharge prediction sync', prepare)

    def test_shock_rifle_keeps_pinned_op4_prediction_state(self):
        header = (ROOT / 'server/op4/dlls/weapons/CShockRifle.h').read_text()
        source = (ROOT / 'server/op4/dlls/weapons/CShockRifle.cpp').read_text()
        self.assertNotIn('void GetWeaponData(weapon_data_t& data);', header)
        self.assertNotIn('void SetWeaponData(const weapon_data_t& data);', header)
        self.assertNotIn('CShockRifle::GetWeaponData(', source)
        self.assertNotIn('CShockRifle::SetWeaponData(', source)
        self.assertNotIn('fuser4', source)
        self.assertNotIn('m_flRechargeTime = 0;', source)
        self.assertNotIn('m_flSoundDelay = 0;', source.split('void CShockRifle::Spawn()', 1)[1].split(
            'void CShockRifle::AttachToPlayer', 1)[0])

    def test_shock_rifle_item_post_frame_matches_native_sequence(self):
        source = (ROOT / 'server/op4/dlls/weapons/CShockRifle.cpp').read_text()
        post_frame = source.split('void CShockRifle::ItemPostFrame()', 1)[1].split(
            'void CShockRifle::RechargeAmmo', 1)[0]
        self.assertNotIn('bHoldingFire', post_frame)
        self.assertEqual(post_frame.count('BaseClass::ItemPostFrame();'), 1)
        self.assertEqual(post_frame.count('Reload();'), 1)
        self.assertLess(post_frame.index('BaseClass::ItemPostFrame();'), post_frame.index('Reload();'))

    def test_eagle_laser_code_is_not_rewritten_for_local_prediction(self):
        generator = (REPO_ROOT / 'merge/bhl_base.py').read_text()
        self.assertNotIn('op4-eagle-predicted-laser-toggle', generator)
        # The complete CEagle method body is guarded against the pinned source
        # in test_op4_weapons.test_all_weapon_method_bodies_match_pinned_op4.

    def test_op4_weapons_serialize_their_distinct_states(self):
        folder = ROOT / 'server/op4/dlls/weapons'
        for filename, state in [('CPipewrench.cpp', 'm_iSwingMode'), ('CSporeLauncher.cpp', 'm_ReloadState'), ('CM249.cpp', 'pev->body'), ('CEagle.cpp', 'm_bLaserActive')]:
            source = (folder / filename).read_text()
            for method in ('GetWeaponData', 'SetWeaponData'):
                body = source[source.index('::' + method):]
                self.assertIn(state, body[:450], filename + ' ' + method)

    def test_client_prediction_does_not_add_pump_or_spore_reload_payloads(self):
        client = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        reference = (ROOT / 'client/op4/hl/hl_weapons.cpp').read_text()
        server = (ROOT / 'server/client.cpp').read_text()
        spore = (ROOT / 'server/op4/dlls/weapons/CSporeLauncher.cpp').read_text()

        self.assertIn('//\t\tpto->m_flPumpTime', reference)
        self.assertIn('//\t\tpto->m_flPumpTime', client)
        self.assertNotIn('pCurrent->m_flPumpTime = pfrom->m_flPumpTime;', client)
        self.assertNotIn('pto->m_flPumpTime = pCurrent->m_flPumpTime;', client)
        self.assertNotIn('item->m_flPumpTime = max(gun->m_flPumpTime', server)
        self.assertNotIn('data.m_flNextReload = m_flNextReload;', spore)
        self.assertNotIn('m_flNextReload = data.m_flNextReload;', spore)
        self.assertIn('pCurrent->GetWeaponData(*pto);', client)
        self.assertIn('pCurrent->SetWeaponData(*pfrom);', client)

    def test_weapon_data_overrides_are_limited_to_pinned_source(self):
        folder = ROOT / 'server/op4/dlls/weapons'
        fixture = json.loads(
            (REPO_ROOT / 'tests/fixtures/op4_weapon_method_bodies.json').read_text())
        for filename, method_hashes in fixture['methods_sha256'].items():
            if filename not in {
                'CDisplacer.cpp', 'CEagle.cpp', 'CGrapple.cpp', 'CKnife.cpp',
                'CM249.cpp', 'CPenguin.cpp', 'CPipewrench.cpp', 'CShockRifle.cpp',
                'CSniperRifle.cpp', 'CSporeLauncher.cpp',
            }:
                continue
            source = (folder / filename).read_text()
            for method in ('GetWeaponData', 'SetWeaponData'):
                expected = any(name.endswith('::' + method) for name in method_hashes)
                self.assertEqual(('::' + method + '(') in source, expected,
                                 f'{filename}::{method} diverges from pinned method set')

    def test_wrench_uses_op4_updated_attack_timing_and_native_sequence(self):
        wrench = (ROOT / 'server/op4/dlls/weapons/CPipewrench.cpp').read_text()
        self.assertEqual(wrench.count('GetNextAttackDelay(0.75)'), 2)  # regular miss
        self.assertEqual(wrench.count('GetNextAttackDelay(0.5)'), 2)   # regular hit
        self.assertEqual(wrench.count('GetNextAttackDelay(1.0)'), 4)  # heavy cooldown
        self.assertEqual(wrench.count('m_flNextPrimaryAttack = m_flNextSecondaryAttack = GetNextAttackDelay'), 1)
        self.assertEqual(wrench.count('PLAYBACK_EVENT_FULL(UTIL_DefaultPlaybackFlags(), m_pPlayer->edict(), m_usPipewrench'), 2)
        client_prediction = (ROOT / 'client/hl/hl_weapons.cpp').read_text()
        self.assertIn('if (player.m_flNextAttack <= 0)', client_prediction)
        self.assertNotIn('pWeapon->m_iId != WEAPON_PIPEWRENCH', client_prediction)
        self.assertNotIn('from->client.m_iId != WEAPON_PIPEWRENCH', client_prediction)
        secondary = wrench[wrench.index('void CPipewrench::SecondaryAttack()'):wrench.index('void CPipewrench::Smack()')]
        self.assertIn('m_flTimeWeaponIdle = UTIL_WeaponTimeBase() + 0.2;', secondary)
        self.assertNotIn('swingIndex', wrench)
        self.assertIn('switch (((m_iSwing++) % 2) + 1)', wrench)
        self.assertIn('m_iSwingMode = data.m_fInSpecialReload;', wrench)
        self.assertNotIn('data.iuser4 = m_iSwing;', wrench)
        self.assertNotIn('data.m_fAimedDamage = m_flBigSwingStart;', wrench)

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
