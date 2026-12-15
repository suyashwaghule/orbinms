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
    assert len(bdata['recent_alerts']) == 1
    assert bdata['recent_alerts'][0]['olt_name'] == 'OLT-TENANT-A'

    # Bounded pagination cap <= 50
    devs = client.get('/api/mobile/devices?per_page=500', headers=admin_headers)
    assert devs.status_code == 200
    assert devs.get_json()['pagination']['per_page'] == 50
    assert len(devs.get_json()['devices']) == 2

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
