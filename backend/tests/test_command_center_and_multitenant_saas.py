"""End-to-end tests for strict multi-tenant SaaS isolation, Orbi Command Center privacy, activation codes, subscriptions, and auto-walk capture."""

from unittest.mock import patch

from app import db
from app.models import IspTenant, User, UserActivationCode
from app.models_network import NetworkDevice, OltSnmpWalkSubmission


def _login(client, email: str, password: str):
    return client.post('/api/auth/login', json={'email': email, 'password': password})


def _auth_header(token: str):
    return {'Authorization': f'Bearer {token}'}


def test_command_center_privacy_activation_isolation_and_autowalk(app, client):
    # 1. Super Admin logs in and is redirected to Orbi Command Center
    sa_login = _login(client, 'superadmin@orbinms.com', 'superadmin123')
    assert sa_login.status_code == 200
    sa_data = sa_login.get_json()
    assert sa_data['user']['role'] == 'super_admin'
    assert sa_data['redirectUrl'] == '/portals/command-center/index.html'
    sa_hdrs = _auth_header(sa_data['access_token'])

    # 2. Strict Privacy Guard: Super Admin CANNOT access company operational routes
    for path in (
        '/api/network/olts',
        '/api/network/switches',
        '/api/network/servers',
        '/api/network/onus',
        '/api/auto-discovery/devices',
        '/api/admin/users',
    ):
        resp = client.get(path, headers=sa_hdrs)
        assert resp.status_code == 403, f"Expected 403 for super_admin on {path}, got {resp.status_code}"

    # 3. Super Admin creates two ISP companies (Company Alpha & Company Beta)
    c1 = client.post('/api/command-center/companies', json={
        'company_name': 'Alpha Fiber Ltd',
        'tenant_id': 'isp_alpha',
        'contact_email': 'noc@alpha.com',
        'plan': 'growth',
        'status': 'active',
        'max_olts': 1,
        'max_users': 5,
    }, headers=sa_hdrs)
    assert c1.status_code == 201

    c2 = client.post('/api/command-center/companies', json={
        'company_name': 'Beta Broadband Inc',
        'tenant_id': 'isp_beta',
        'contact_email': 'noc@beta.com',
        'plan': 'starter',
        'status': 'active',
        'max_olts': 5,
        'max_users': 5,
    }, headers=sa_hdrs)
    assert c2.status_code == 201

    # 4. Super Admin registers Alpha & Beta users and gets one-time activation codes
    u1_resp = client.post('/api/command-center/users', json={
        'name': 'Alice Alpha',
        'email': 'alice@alpha.com',
        'tenant_id': 'isp_alpha',
        'role': 'admin',
    }, headers=sa_hdrs)
    assert u1_resp.status_code == 201
    alice_code = u1_resp.get_json()['activation_code']
    assert alice_code.startswith('ORBI-')

    u2_resp = client.post('/api/command-center/users', json={
        'name': 'Bob Beta',
        'email': 'bob@beta.com',
        'tenant_id': 'isp_beta',
        'role': 'admin',
    }, headers=sa_hdrs)
    assert u2_resp.status_code == 201
    bob_code = u2_resp.get_json()['activation_code']

    # Unactivated user cannot log in directly before redeeming code
    pending_login = _login(client, 'alice@alpha.com', 'anything123')
    assert pending_login.status_code == 403
    assert pending_login.get_json().get('needs_activation') is True

    # 5. First-time activation: bad code rejected, valid code sets password & returns JWT
    bad_act = client.post('/api/auth/activate-account', json={
        'email': 'alice@alpha.com',
        'activation_code': 'ORBI-0000-0000',
        'password': 'AlphaStrongPassword1',
    })
    assert bad_act.status_code == 400

    ok_act = client.post('/api/auth/activate-account', json={
        'email': 'alice@alpha.com',
        'activation_code': alice_code,
        'password': 'AlphaStrongPassword1',
    })
    assert ok_act.status_code == 200
    alice_data = ok_act.get_json()
    assert alice_data['user']['tenant_id'] == 'isp_alpha'
    assert alice_data['redirectUrl'].startswith('/portals/network/')
    alice_hdrs = _auth_header(alice_data['access_token'])

    # Activation code cannot be reused a second time
    reuse_act = client.post('/api/auth/activate-account', json={
        'email': 'alice@alpha.com',
        'activation_code': alice_code,
        'password': 'AnotherPassword123',
    })
    assert reuse_act.status_code == 409

    # Activated user can sign in with newly set password
    alice_relogin = _login(client, 'alice@alpha.com', 'AlphaStrongPassword1')
    assert alice_relogin.status_code == 200

    # Company users are blocked from Orbi Command Center APIs
    assert client.get('/api/command-center/overview', headers=alice_hdrs).status_code == 403
    assert client.get('/api/command-center/companies', headers=alice_hdrs).status_code == 403
    assert client.get('/api/command-center/snmp-walks', headers=alice_hdrs).status_code == 403

    # Activate Bob Beta as well
    bob_act = client.post('/api/auth/activate-account', json={
        'email': 'bob@beta.com',
        'activation_code': bob_code,
        'password': 'BetaStrongPassword1',
    })
    assert bob_act.status_code == 200
    bob_hdrs = _auth_header(bob_act.get_json()['access_token'])

    # 6. Company Alpha registers an OLT (reachable -> auto-captures SNMP walk once to Command Center)
    mock_conn = {'summary_status': 'ONLINE', 'snmp_online': True, 'icmp_latency_ms': 2.1, 'snmp_latency_ms': 4.5}
    mock_walk = [
        ('1.3.6.1.2.1.1.1.0', 'V1600G0'),
        ('1.3.6.1.2.1.1.2.0', '1.3.6.1.4.1.37950.1.1.5.10.14.1'),
        ('1.3.6.1.4.1.37950.1.1.5.10.1.1.1.1.2.1', 'GE1'),
        ('1.3.6.1.4.1.37950.1.1.5.10.12.3.0', '18'),
    ]
    with patch('app.routes.network.SNMPClient.test_full_connectivity', return_value=mock_conn), \
         patch('app.routes.network.Collector.discover_device', return_value=True), \
         patch('app.routes.network_domains.mib_ops.SNMPClient.walk', return_value=mock_walk):
        olt_a = client.post('/api/network/olts', json={
            'name': 'Alpha-OLT-Core',
            'ip_address': '10.11.1.10',
            'vendor': 'SyROtech',
            'model': 'SY-GPON-4OLT',
            'snmp_community': 'alpha_secret_ro',
            'tenant_id': 'isp_beta',  # attempted cross-tenant spoof must be ignored!
        }, headers=alice_hdrs)
    assert olt_a.status_code == 201
    olt_a_json = olt_a.get_json()
    assert olt_a_json['tenant_id'] == 'isp_alpha'
    olt_a_id = olt_a_json['id']

    # Quota check: Company Alpha has max_olts=1, so second OLT must return 409
    olt_a2 = client.post('/api/network/olts', json={
        'name': 'Alpha-OLT-2',
        'ip_address': '10.11.1.11',
        'vendor': 'Dasan',
    }, headers=alice_hdrs)
    assert olt_a2.status_code == 409

    # Company Beta registers Beta OLT & Beta Switch
    with patch('app.routes.network.SNMPClient.test_full_connectivity', return_value={'summary_status': 'OFFLINE', 'snmp_online': False}):
        olt_b = client.post('/api/network/olts', json={
            'name': 'Beta-OLT-Edge',
            'ip_address': '10.22.1.10',
            'vendor': 'Huawei',
        }, headers=bob_hdrs)
    assert olt_b.status_code == 201
    olt_b_id = olt_b.get_json()['id']

    sw_a = client.post('/api/network/switches', json={
        'name': 'Alpha-SW-1',
        'ip_address': '10.11.2.10',
        'vendor': 'Cisco',
        'status': 'ONLINE',
    }, headers=alice_hdrs)
    sw_b = client.post('/api/network/switches', json={
        'name': 'Beta-SW-1',
        'ip_address': '10.22.2.10',
        'vendor': 'MikroTik',
        'status': 'ONLINE',
    }, headers=bob_hdrs)
    assert sw_a.status_code == 201 and sw_b.status_code == 201

    # 7. Strict Company A vs Company B isolation across OLTs, Switches, and Admin Users
    alpha_olts = client.get('/api/network/olts', headers=alice_hdrs).get_json()
    alpha_olt_list = alpha_olts if isinstance(alpha_olts, list) else alpha_olts.get('items', alpha_olts.get('olts', []))
    assert [d['id'] for d in alpha_olt_list] == [olt_a_id]

    beta_olts = client.get('/api/network/olts', headers=bob_hdrs).get_json()
    beta_olt_list = beta_olts if isinstance(beta_olts, list) else beta_olts.get('items', beta_olts.get('olts', []))
    assert [d['id'] for d in beta_olt_list] == [olt_b_id]

    assert client.get(f'/api/network/olts/{olt_b_id}', headers=alice_hdrs).status_code == 403
    assert client.get(f'/api/network/olts/{olt_a_id}', headers=bob_hdrs).status_code == 403

    alpha_switches = client.get('/api/network/switches', headers=alice_hdrs).get_json()
    sw_list_a = alpha_switches if isinstance(alpha_switches, list) else alpha_switches.get('switches', [])
    assert [s['name'] for s in sw_list_a] == ['Alpha-SW-1']

    alpha_users = client.get('/api/admin/users', headers=alice_hdrs).get_json()
    assert isinstance(alpha_users, list)
    assert [u['email'] for u in alpha_users] == ['alice@alpha.com']

    # 8. Super Admin sees Auto-Captured Walk in Orbi Command Center & aggregate counts ONLY
    ov = client.get('/api/command-center/overview', headers=sa_hdrs).get_json()
    assert ov['privacy_mode'] == 'strict_aggregate_only'
    assert ov['kpis']['total_companies'] >= 2
    assert ov['kpis']['total_walks_received'] == 1
    by_tid = {c['tenant_id']: c for c in ov['companies']}
    assert by_tid['isp_alpha']['olt_count'] == 1
    assert by_tid['isp_alpha']['walk_count'] == 1
    assert by_tid['isp_beta']['olt_count'] == 1

    walks_res = client.get('/api/command-center/snmp-walks', headers=sa_hdrs).get_json()
    assert walks_res['total'] == 1
    walk_item = walks_res['items'][0]
    assert walk_item['company_name'] == 'Alpha Fiber Ltd'
    assert walk_item['walk_source'] == 'auto_registration'

    dl_resp = client.get(f"/api/command-center/snmp-walks/{walk_item['id']}/download", headers=sa_hdrs)
    assert dl_resp.status_code == 200
    body_txt = dl_resp.data.decode('utf-8')
    assert '.1.3.6.1.4.1.37950.1.1.5.10.12.3.0 = 18' in body_txt
    assert 'alpha_secret_ro' not in body_txt

    # 9. Suspending Company Alpha immediately blocks Alice's token & login; reactivating restores access
    susp = client.post('/api/command-center/companies/isp_alpha/subscription', json={'action': 'suspend'}, headers=sa_hdrs)
    assert susp.status_code == 200
    assert client.get('/api/network/olts', headers=alice_hdrs).status_code in (401, 403)
    assert _login(client, 'alice@alpha.com', 'AlphaStrongPassword1').status_code == 403

    react = client.post('/api/command-center/companies/isp_alpha/subscription', json={'action': 'activate'}, headers=sa_hdrs)
    assert react.status_code == 200
    assert _login(client, 'alice@alpha.com', 'AlphaStrongPassword1').status_code == 200


def test_command_center_atomic_onboarding_and_crud_lifecycle(app, client):
    sa_login = _login(client, 'superadmin@orbinms.com', 'superadmin123')
    assert sa_login.status_code == 200
    sa_hdrs = _auth_header(sa_login.get_json()['access_token'])

    # Seed existing company + user so duplicate email failure can be simulated
    assert client.post('/api/command-center/companies', json={
        'company_name': 'Joitex Fiber',
        'tenant_id': 'joitex',
        'plan': 'growth',
        'status': 'active',
    }, headers=sa_hdrs).status_code == 201
    assert client.post('/api/command-center/users', json={
        'name': 'Existing Admin',
        'email': 'taken@example.com',
        'tenant_id': 'joitex',
        'role': 'admin',
    }, headers=sa_hdrs).status_code == 201

    # 1. Atomic /onboard fails cleanly on duplicate email and leaves NO orphan tenant
    bad_onboard = client.post('/api/command-center/onboard', json={
        'company_name': 'Avenger Network',
        'tenant_id': 'avenger_network',
        'plan': 'starter',
        'status': 'active',
        'user_name': 'suyash',
        'user_email': 'taken@example.com',
        'role': 'admin',
    }, headers=sa_hdrs)
    assert bad_onboard.status_code == 409
    with app.app_context():
        assert IspTenant.query.filter_by(tenant_id='avenger_network').first() is None

    # 2. Fixing only email and resubmitting /onboard with same tenant_id succeeds atomically
    ok_onboard = client.post('/api/command-center/onboard', json={
        'company_name': 'Avenger Network',
        'tenant_id': 'avenger_network',
        'plan': 'starter',
        'status': 'active',
        'user_name': 'suyash',
        'user_email': 'suyash05@example.com',
        'role': 'admin',
    }, headers=sa_hdrs)
    assert ok_onboard.status_code == 201
    ob_data = ok_onboard.get_json()
    assert ob_data['company']['tenant_id'] == 'avenger_network'
    assert ob_data['activation_code'].startswith('ORBI-')
    uid = ob_data['user']['id']

    # 3. Edit user & delete user frees email cleanly for re-use
    upd_u = client.put(f'/api/command-center/users/{uid}', json={
        'name': 'Suyash Updated',
        'tenant_id': 'joitex',
        'role': 'network',
        'is_active': False,
    }, headers=sa_hdrs)
    assert upd_u.status_code == 200
    assert upd_u.get_json()['user']['tenant_id'] == 'joitex'
    assert upd_u.get_json()['user']['is_active'] is False

    del_u = client.delete(f'/api/command-center/users/{uid}', headers=sa_hdrs)
    assert del_u.status_code == 200

    # 4. Delete company and verify tenant_id + freed email can be cleanly onboarded again
    del_co = client.delete('/api/command-center/companies/avenger_network', headers=sa_hdrs)
    assert del_co.status_code == 200

    re_onboard = client.post('/api/command-center/onboard', json={
        'company_name': 'Avenger Network Reborn',
        'tenant_id': 'avenger_network',
        'plan': 'growth',
        'status': 'active',
        'user_name': 'Suyash Reborn',
        'user_email': 'suyash05@example.com',
        'role': 'admin',
    }, headers=sa_hdrs)
    assert re_onboard.status_code == 201
    assert re_onboard.get_json()['company']['company_name'] == 'Avenger Network Reborn'

