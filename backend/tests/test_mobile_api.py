"""Priority 2 mobile readiness tests: bootstrap, bounded lists, FCM push registration & dispatch."""

import json
from unittest.mock import patch, MagicMock
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from app import db
from app.models import MobilePushToken, SystemSetting, User
from app.models_network import NetworkDevice, OLTAlarm


def _dummy_service_account_json():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode('utf-8')
    return json.dumps({
        'type': 'service_account',
        'project_id': 'orbinms-test-fcm',
        'client_email': 'fcm-sender@orbinms-test-fcm.iam.gserviceaccount.com',
        'private_key': pem,
        'token_uri': 'https://oauth2.googleapis.com/token',
    })


def test_mobile_bootstrap_bounded_lists_and_tenant_scope(app, client, admin_headers):
    from flask_jwt_extended import create_access_token
    import bcrypt

    with app.app_context():
        d_a = NetworkDevice(
            name='OLT-TENANT-A',
            ip_address='10.60.1.1',
            device_type='olt',
            device_category='olt',
            vendor='Huawei',
            status='ONLINE',
            tenant_id='tenant-a',
            site='Pune',
        )
        d_b = NetworkDevice(
            name='RTR-TENANT-B',
            ip_address='10.60.2.1',
            device_type='router',
            device_category='router',
            vendor='MikroTik',
            status='OFFLINE',
            tenant_id='tenant-b',
            site='Mumbai',
        )
        db.session.add_all([d_a, d_b])
        db.session.flush()

        al_a = OLTAlarm(
            olt_id=d_a.id,
            alarm_type='ONU_LOS',
            severity='critical',
            source='GPON 0/1/1',
            message='Optical fiber cut in Sector A',
        )
        al_b = OLTAlarm(
            olt_id=d_b.id,
            alarm_type='OLT_OFFLINE',
            severity='critical',
            source='ICMP',
            message='Tenant B router unreachable',
        )
        db.session.add_all([al_a, al_b])

        pw_hash = bcrypt.hashpw(b'Secret123!', bcrypt.gensalt()).decode('utf-8')
        u_a = User(
            email='op-tenant-a@orbinms.local',
            name='Tenant A Operator',
            password_hash=pw_hash,
            role='network',
            tenant_id='tenant-a',
            is_active=True,
        )
        u_a.permissions = ['network:read']
        db.session.add(u_a)
        db.session.commit()
        tok_a = create_access_token(identity=str(u_a.id), additional_claims={'role': u_a.role})

    headers_a = {'Authorization': f'Bearer {tok_a}'}
    boot = client.get('/api/mobile/bootstrap', headers=headers_a)
    assert boot.status_code == 200
    bdata = boot.get_json()
    assert bdata['app_gate']['api_version'] == '1.0'
    assert bdata['fleet']['total_devices'] == 1
    assert bdata['fleet']['online_devices'] == 1
    assert bdata['fleet']['critical_alerts'] == 1
    assert 'warning_alerts' in bdata['fleet']
    assert 'attention_devices' in bdata
    assert 'synced_at' in bdata
    assert len(bdata['recent_alerts']) == 1
    assert bdata['recent_alerts'][0]['olt_name'] == 'OLT-TENANT-A'

    # Bounded pagination cap <= 50 + facets & filters
    devs = client.get('/api/mobile/devices?per_page=500', headers=admin_headers)
    assert devs.status_code == 200
    djson = devs.get_json()
    assert djson['pagination']['per_page'] == 50
    assert len(djson['devices']) == 2
    assert 'Huawei' in djson['facets']['vendors']
    assert 'Pune' in djson['facets']['sites']

    devs_filt = client.get('/api/mobile/devices?vendor=mikrotik&sort=name', headers=admin_headers)
    assert devs_filt.status_code == 200
    assert len(devs_filt.get_json()['devices']) == 1
    assert devs_filt.get_json()['devices'][0]['name'] == 'RTR-TENANT-B'

    alerts = client.get('/api/mobile/alerts?severity=critical', headers=headers_a)
    assert alerts.status_code == 200
    assert alerts.get_json()['pagination']['total'] == 1
    assert alerts.get_json()['alerts'][0]['olt_name'] == 'OLT-TENANT-A'


def test_mobile_push_token_lifecycle_and_fcm_dispatch(app, client, admin_headers):
    from app.services_notification import dispatch_mobile_push

    raw_tok = 'fcm-android-sample-token-1234567890abcdef'
    reg = client.post(
        '/api/mobile/push/register',
        headers=admin_headers,
        json={
            'device_token': raw_tok,
            'platform': 'android',
            'device_name': 'Pixel 8 Field NOC',
            'app_version': '1.0.0',
            'min_severity': 'WARNING',
        },
    )
    assert reg.status_code == 200
    rdata = reg.get_json()
    assert rdata['device']['platform'] == 'android'
    assert rdata['device']['token_preview'].endswith('90abcdef')
    assert raw_tok not in json.dumps(rdata)

    # Unconfigured push test returns honest 400
    unconf = client.post('/api/mobile/push/test', headers=admin_headers, json={})
    assert unconf.status_code == 400
    assert unconf.get_json()['configured'] is False

    # Configure mock FCM service account and dispatch HTTP v1 push
    sa_json = _dummy_service_account_json()
    with app.app_context():
        db.session.add(SystemSetting(key='fcm_service_account_json', value=sa_json))
        db.session.commit()

        mock_oauth_resp = MagicMock(status_code=200)
        mock_oauth_resp.json.return_value = {'access_token': 'goog-oauth-tok', 'expires_in': 3600}
        mock_oauth_resp.raise_for_status.return_value = None

        mock_fcm_resp = MagicMock(status_code=200, content=b'{"name":"projects/orbinms-test-fcm/messages/101"}')
        mock_fcm_resp.json.return_value = {'name': 'projects/orbinms-test-fcm/messages/101'}

        with patch('app.services_notification.requests.post', side_effect=[mock_oauth_resp, mock_fcm_resp]) as mpost:
            res = dispatch_mobile_push(
                title='PON 0/1/1 Mass LOS',
                body='12 ONUs went offline on OLT Core',
                severity='CRITICAL',
                data={'event_key': 'PON_MASS_LOS', 'target_page': 'olt-details.html'},
            )
            assert res['configured'] is True
            assert res['sent'] == 1
            assert res['failed'] == 0
            assert mpost.call_count == 2

        # 410 UNREGISTERED response auto-deactivates stale device token
        mock_dead_resp = MagicMock(status_code=410, text='UNREGISTERED')
        with patch('app.services_notification.requests.post', return_value=mock_dead_resp):
            res_dead = dispatch_mobile_push(title='Ping Lost', body='Core unreachable', severity='CRITICAL')
            assert res_dead['failed'] == 1
            row = MobilePushToken.query.filter_by(device_token=raw_tok).first()
            assert row.is_active is False

    # Re-register and cleanly unregister on logout
    client.post('/api/mobile/push/register', headers=admin_headers, json={'device_token': raw_tok, 'platform': 'android'})
    lst = client.get('/api/mobile/push/devices', headers=admin_headers)
    assert lst.status_code == 200
    assert len(lst.get_json()['devices']) == 1

    unreg = client.post('/api/mobile/push/unregister', headers=admin_headers, json={'device_token': raw_tok})
    assert unreg.status_code == 200 and unreg.get_json()['deactivated'] is True


def test_mobile_qr_pairing_persistent_session_and_logout(app, client, admin_headers):
    # 1. Admin generates pairing QR + one-time activation code from web app
    create = client.post('/api/mobile/pairing/create', headers=admin_headers)
    assert create.status_code == 201
    cdata = create.get_json()
    assert cdata['code'].startswith('ORBI-')
    assert '<svg' in (cdata.get('qr_svg') or '')
    assert '<svg' in (cdata.get('download_qr_svg') or '')
    assert (cdata.get('qr_payload') or '').startswith('orbinms://pair?server=')
    pairing_id = cdata['pairing_id']
    pair_code = cdata['code']

    # Status starts as pending
    st_pending = client.get(f'/api/mobile/pairing/status/{pairing_id}', headers=admin_headers)
    assert st_pending.status_code == 200
    assert st_pending.get_json()['status'] == 'pending'

    # Invalid code rejected
    bad = client.post('/api/mobile/pairing/exchange', json={'code': 'ORBI-ZZZZ-9999'})
    assert bad.status_code == 401

    # 2. Mobile app exchanges one-time code for never-expiring persistent device refresh token
    ex = client.post('/api/mobile/pairing/exchange', json={
        'code': pair_code,
        'platform': 'android',
        'device_name': 'Field Pixel 8',
        'device_model': 'Pixel 8',
        'app_version': '1.0.0',
    })
    assert ex.status_code == 200
    edata = ex.get_json()
    assert edata['access_token']
    assert edata['device_refresh_token'].startswith('orbi_md_')
    dev_tok = edata['device_refresh_token']
    dev_id = edata['device']['id']

    # Code cannot be reused
    reused = client.post('/api/mobile/pairing/exchange', json={'code': pair_code})
    assert reused.status_code == 401

    # Status now reports paired
    st_paired = client.get(f'/api/mobile/pairing/status/{pairing_id}', headers=admin_headers)
    assert st_paired.status_code == 200
    assert st_paired.get_json()['status'] == 'paired'
    assert st_paired.get_json()['device']['device_name'] == 'Field Pixel 8'

    # 3. Persistent refresh mints fresh JWT repeatedly until logout/revoke
    ref = client.post('/api/mobile/auth/refresh', json={'device_refresh_token': dev_tok})
    assert ref.status_code == 200
    fresh_jwt = ref.get_json()['access_token']
    assert fresh_jwt

    boot = client.get('/api/mobile/bootstrap', headers={'Authorization': f'Bearer {fresh_jwt}'})
    assert boot.status_code == 200

    # Paired device appears in web list
    plist = client.get('/api/mobile/devices/paired', headers=admin_headers)
    assert plist.status_code == 200
    assert any(d['id'] == dev_id and d['is_active'] for d in plist.get_json()['devices'])

    # 4. Explicit mobile logout revokes persistent device token
    lo = client.post('/api/mobile/auth/logout', json={'device_refresh_token': dev_tok})
    assert lo.status_code == 200

    ref_after = client.post('/api/mobile/auth/refresh', json={'device_refresh_token': dev_tok})
    assert ref_after.status_code == 401
    assert ref_after.get_json()['reauth_required'] is True


def test_mobile_web_revoke_forces_reauth_and_app_info(app, client, admin_headers):
    # Admin configures APK download URL
    upd = client.post('/api/mobile/app-info', headers=admin_headers, json={
        'download_url': 'https://orbi.shyamsundarwaghule.online/downloads/orbinms-latest.apk',
        'recommended_version': '1.2.0',
    })
    assert upd.status_code == 200
    assert upd.get_json()['recommended_version'] == '1.2.0'
    assert 'orbinms-latest.apk' in upd.get_json()['download_url']

    # Pair device and revoke from web portal
    c = client.post('/api/mobile/pairing/create', headers=admin_headers).get_json()
    ex = client.post('/api/mobile/pairing/exchange', json={'code': c['code'], 'device_name': 'Tech Phone'}).get_json()
    dev_id = ex['device']['id']
    dev_tok = ex['device_refresh_token']

    rev = client.post(f'/api/mobile/devices/paired/{dev_id}/revoke', headers=admin_headers)
    assert rev.status_code == 200
    assert rev.get_json()['device']['is_active'] is False

    ref = client.post('/api/mobile/auth/refresh', json={'device_refresh_token': dev_tok})
    assert ref.status_code == 401
    assert ref.get_json()['reauth_required'] is True


def test_mobile_alert_ack(app, client, admin_headers):
    with app.app_context():
        dev = NetworkDevice(name='OLT-ACK-TEST', ip_address='10.61.1.1', device_type='olt', status='ONLINE')
        db.session.add(dev)
        db.session.flush()
        al = OLTAlarm(olt_id=dev.id, alarm_type='ONU_LOS', severity='critical', source='PON1', message='Fiber down')
        db.session.add(al)
        db.session.commit()
        alarm_id = al.id

    ack = client.post(f'/api/mobile/alerts/{alarm_id}/ack', headers=admin_headers)
    assert ack.status_code == 200
    assert ack.get_json()['is_acknowledged'] is True


def test_mobile_compact_detail_olt_overview_and_search(app, client, admin_headers):
    from app.models_network import OLTOnu, OLTPonPort

    with app.app_context():
        olt = NetworkDevice(
            name='SYRO-OLT-MOBILE',
            ip_address='10.70.1.1',
            device_type='gpon',
            device_category='olt',
            vendor='Syrotech',
            status='ONLINE',
            total_onus=1,
            online_onus=1,
        )
        db.session.add(olt)
        db.session.flush()
        pon = OLTPonPort(olt_id=olt.id, slot_id=0, port_id=1, name='GPON 1', oper_status='UP', registered_onus=1, online_onus=1)
        db.session.add(pon)
        db.session.flush()
        onu = OLTOnu(olt_id=olt.id, pon_port_id=pon.id, onu_index=1, serial_number='SYRO1234ABCD', customer_name='Alice Fiber', status='ONLINE', rx_power_dbm=-19.5)
        db.session.add(onu)
        db.session.commit()
        olt_id = olt.id

    detail = client.get(f'/api/mobile/devices/{olt_id}', headers=admin_headers)
    assert detail.status_code == 200
    assert detail.get_json()['device']['name'] == 'SYRO-OLT-MOBILE'

    ov = client.get(f'/api/mobile/olts/{olt_id}/overview', headers=admin_headers)
    assert ov.status_code == 200
    assert len(ov.get_json()['pons']) == 1

    srch = client.get('/api/mobile/search?q=SYRO1234', headers=admin_headers)
    assert srch.status_code == 200
    assert len(srch.get_json()['onus']) == 1


def test_mobile_home_analytics_and_onu_summary(app, client, admin_headers):
    from app.models_network import OLTOnu, OLTPonPort

    with app.app_context():
        olt = NetworkDevice(
            name='OLT-ANALYTICS-1',
            ip_address='10.71.1.1',
            device_type='gpon',
            device_category='olt',
            vendor='Huawei',
            status='ONLINE',
            total_onus=3,
            online_onus=3,
        )
        db.session.add(olt)
        db.session.flush()
        pon = OLTPonPort(olt_id=olt.id, slot_id=0, port_id=1, name='GPON 0/1/1', oper_status='UP', registered_onus=3, online_onus=3)
        db.session.add(pon)
        db.session.flush()
        o1 = OLTOnu(olt_id=olt.id, pon_port_id=pon.id, onu_index=1, serial_number='HWTC0001OPT', customer_name='Opt Customer', status='ONLINE', rx_power_dbm=-19.0)
        o2 = OLTOnu(olt_id=olt.id, pon_port_id=pon.id, onu_index=2, serial_number='HWTC0002MRG', customer_name='Marg Customer', status='ONLINE', rx_power_dbm=-25.5)
        o3 = OLTOnu(olt_id=olt.id, pon_port_id=pon.id, onu_index=3, serial_number='HWTC0003CRT', customer_name='Crit Customer', status='ONLINE', rx_power_dbm=-28.8)
        db.session.add_all([o1, o2, o3])
        al = OLTAlarm(olt_id=olt.id, alarm_type='HIGH_LOSS', severity='warning', source='GPON 0/1/1', message='Optical drift')
        db.session.add(al)
        db.session.commit()
        onu_id = o3.id

    ha = client.get('/api/mobile/analytics/home', headers=admin_headers)
    assert ha.status_code == 200
    hdata = ha.get_json()
    assert len(hdata['alert_spikes_24h']['labels']) == 24
    assert len(hdata['alert_spikes_24h']['counts']) == 24
    assert hdata['alert_spikes_24h']['total'] >= 1
    assert hdata['optical_fleet']['optimal'] == 1
    assert hdata['optical_fleet']['marginal'] == 1
    assert hdata['optical_fleet']['critical'] == 1

    osumm = client.get(f'/api/mobile/onus/{onu_id}/summary', headers=admin_headers)
    assert osumm.status_code == 200
    odata = osumm.get_json()['onu']
    assert odata['serial_number'] == 'HWTC0003CRT'
    assert odata['rx_power_dbm'] == -28.8
    assert odata['olt_name'] == 'OLT-ANALYTICS-1'
    assert odata['parent_olt_name'] == 'OLT-ANALYTICS-1'
    assert odata['pon_avg_rx_dbm'] is not None
    assert odata['delta_vs_pon_db'] is not None
    assert osumm.get_json()['rx_thresholds']['crit_low'] == -27.0


def test_mobile_phase2_grouped_alerts_bulk_ack_push_prefs_and_optical_summary(app, client, admin_headers):
    from app.models_network import OLTOnu, OLTPonPort
    from app.services_notification import _is_in_quiet_hours

    with app.app_context():
        olt = NetworkDevice(
            name='OLT-P2-1',
            ip_address='10.72.1.1',
            device_type='gpon',
            device_category='olt',
            vendor='Syrotech',
            status='ONLINE',
            total_onus=4,
            online_onus=4,
        )
        db.session.add(olt)
        db.session.flush()
        pon = OLTPonPort(olt_id=olt.id, slot_id=0, port_id=4, name='GPON 0/4', oper_status='UP', registered_onus=4, online_onus=4)
        db.session.add(pon)
        db.session.flush()
        db.session.add_all([
            OLTOnu(olt_id=olt.id, pon_port_id=pon.id, onu_index=1, serial_number='SYROP2001OPT', status='ONLINE', rx_power_dbm=-19.0),
            OLTOnu(olt_id=olt.id, pon_port_id=pon.id, onu_index=2, serial_number='SYROP2002MRG', status='ONLINE', rx_power_dbm=-25.2),
            OLTOnu(olt_id=olt.id, pon_port_id=pon.id, onu_index=3, serial_number='SYROP2003CRT', status='ONLINE', rx_power_dbm=-28.5),
            OLTOnu(olt_id=olt.id, pon_port_id=pon.id, onu_index=4, serial_number='SYROP2004NDM', status='ONLINE', rx_power_dbm=None),
        ])
        a1 = OLTAlarm(olt_id=olt.id, alarm_type='ONU_LOS', severity='critical', source='PON 0/4 ONU 1', message='LOS 1')
        a2 = OLTAlarm(olt_id=olt.id, alarm_type='ONU_LOS', severity='critical', source='PON 0/4 ONU 2', message='LOS 2')
        a3 = OLTAlarm(olt_id=olt.id, alarm_type='ONU_LOS', severity='critical', source='PON 0/4 ONU 3', message='LOS 3')
        a4 = OLTAlarm(olt_id=olt.id, alarm_type='OPTICAL_DRIFT', severity='warning', source='PON 0/4', message='Drift')
        db.session.add_all([a1, a2, a3, a4])
        db.session.commit()
        olt_id = olt.id
        ids = [a1.id, a2.id, a3.id]

    # 1. Server-side optical summary on OLT overview
    ov = client.get(f'/api/mobile/olts/{olt_id}/overview', headers=admin_headers)
    assert ov.status_code == 200
    os_data = ov.get_json()['optical_summary']
    assert os_data == {'optimal': 1, 'marginal': 1, 'critical': 1, 'noddm': 1, 'total': 4}

    # 2. Exact severity-split 24h buckets on analytics/home
    ha = client.get('/api/mobile/analytics/home', headers=admin_headers)
    assert ha.status_code == 200
    sp = ha.get_json()['alert_spikes_24h']
    assert len(sp['critical']) == 24
    assert len(sp['warning']) == 24
    assert len(sp['info']) == 24
    assert sum(sp['critical']) >= 3
    assert sum(sp['warning']) >= 1

    # 3. Exact server-side summary on paginated /alerts (independent of per_page=1!)
    al = client.get('/api/mobile/alerts?page=1&per_page=1', headers=admin_headers)
    assert al.status_code == 200
    al_json = al.get_json()
    assert len(al_json['alerts']) == 1
    assert al_json['summary']['critical'] >= 3
    assert al_json['summary']['warning'] >= 1
    assert al_json['summary']['unacked'] >= 4

    # 4. Mass LOS grouping collapses 3 ONU LOS alarms into 1 parent incident
    grp = client.get('/api/mobile/alerts/grouped', headers=admin_headers)
    assert grp.status_code == 200
    groups = grp.get_json()['groups']
    los_grp = next((g for g in groups if g['olt_id'] == olt_id and g['alarm_type'] == 'ONU_LOS'), None)
    assert los_grp is not None
    assert los_grp['count'] == 3
    assert los_grp['is_mass_outage'] is True

    # 5. Bulk ack with partial invalid id reporting
    bk = client.post('/api/mobile/alerts/bulk-ack', json={'alarm_ids': ids + [999999, 'bad']}, headers=admin_headers)
    assert bk.status_code == 200
    bk_json = bk.get_json()
    assert bk_json['acked_count'] == 3
    assert set(bk_json['acked_ids']) == set(ids)
    assert len(bk_json['failed']) == 2

    # 6. Push register & preferences persist quiet hours over Bearer JWT
    tok = 'fcm_phase2_token_1234567890abcdef'
    reg = client.post('/api/mobile/push/register', json={
        'device_token': tok,
        'platform': 'android',
        'min_severity': 'WARNING',
        'quiet_hours_enabled': True,
        'quiet_hours_start': '22:00',
        'quiet_hours_end': '07:00',
    }, headers=admin_headers)
    assert reg.status_code == 200
    dev_json = reg.get_json()['device']
    assert dev_json['quiet_hours_enabled'] is True
    assert dev_json['quiet_hours_start'] == '22:00'
    assert dev_json['quiet_hours_end'] == '07:00'

    pref = client.patch('/api/mobile/push/preferences', json={
        'min_severity': 'CRITICAL',
        'quiet_hours_enabled': False,
    }, headers=admin_headers)
    assert pref.status_code == 200
    assert pref.get_json()['updated_count'] >= 1
    assert pref.get_json()['preferences']['min_severity'] == 'CRITICAL'

    # Validate overnight quiet-hours math (IST = UTC + 5:30)
    class _StubTok:
        quiet_hours_enabled = True
        quiet_hours_start = '22:00'
        quiet_hours_end = '07:00'
    from datetime import datetime as _dt
    assert _is_in_quiet_hours(_StubTok(), _dt(2026, 12, 20, 18, 0)) is True   # 23:30 IST
    assert _is_in_quiet_hours(_StubTok(), _dt(2026, 12, 20, 6, 0)) is False   # 11:30 IST

    # Bad HH:MM rejected cleanly
    bad_pref = client.put('/api/mobile/push/preferences', json={
        'quiet_hours_enabled': True,
        'quiet_hours_start': '25:99',
        'quiet_hours_end': '07:00',
    }, headers=admin_headers)
    assert bad_pref.status_code == 400
