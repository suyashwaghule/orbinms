"""Tests for Guided Device Setup Wizard backend: smart preflight probe, reusable credential profiles, and unified creation."""

from unittest.mock import patch

from app import db
from app.models import IspTenant
from app.models_network import NetworkDevice, OLTCredential, OltSnmpWalkSubmission
from app.modules.auto_discovery.models import DiscoveryCredential


def _sa_headers(client):
    r = client.post('/api/auth/login', json={'email': 'superadmin@orbinms.com', 'password': 'superadmin123'})
    assert r.status_code == 200
    return {'Authorization': f"Bearer {r.get_json()['access_token']}"}


def _create_and_activate_company_admin(client, sa_hdrs, tenant_id, company_name, email, max_olts=5):
    c_resp = client.post('/api/command-center/companies', json={
        'company_name': company_name,
        'tenant_id': tenant_id,
        'plan': 'growth',
        'status': 'active',
        'max_olts': max_olts,
        'max_users': 10,
    }, headers=sa_hdrs)
    assert c_resp.status_code == 201

    u_resp = client.post('/api/command-center/users', json={
        'name': company_name + ' Admin',
        'email': email,
        'tenant_id': tenant_id,
        'role': 'admin',
    }, headers=sa_hdrs)
    assert u_resp.status_code == 201
    code = u_resp.get_json()['activation_code']

    act_resp = client.post('/api/auth/activate-account', json={
        'email': email,
        'activation_code': code,
        'password': 'StrongPassword123',
    })
    assert act_resp.status_code == 200
    return {'Authorization': f"Bearer {act_resp.get_json()['access_token']}"}


def test_credential_profiles_tenant_isolation_and_secret_redaction(app, client):
    sa_hdrs = _sa_headers(client)
    alpha_hdrs = _create_and_activate_company_admin(client, sa_hdrs, 'isp_one', 'ISP One', 'ops@ispone.com')
    beta_hdrs = _create_and_activate_company_admin(client, sa_hdrs, 'isp_two', 'ISP Two', 'ops@isptwo.com')

    # Company One saves a reusable SNMPv2c RO + RW + SSH profile
    create_resp = client.post('/api/network/credential-profiles', json={
        'name': 'ISP-One Standard OLT Profile',
        'snmp_version': 'v2c',
        'snmp_port': 161,
        'snmp_community': 'alpha_ro_secret_99',
        'snmp_rw_community': 'alpha_rw_secret_99',
        'ssh_port': 2222,
        'ssh_username': 'netops',
        'ssh_password': 'alpha_ssh_secret_99',
        'default_monitoring_mode': 'snmp_cli',
    }, headers=alpha_hdrs)
    assert create_resp.status_code == 201
    prof = create_resp.get_json()['profile']
    assert prof['name'] == 'ISP-One Standard OLT Profile'
    assert prof['has_community'] is True
    assert prof['has_rw_community'] is True
    assert prof['has_ssh_password'] is True
    assert prof['ssh_port'] == 2222
    # Secrets MUST NEVER appear in JSON response
    raw_txt = create_resp.data.decode('utf-8')
    assert 'alpha_ro_secret_99' not in raw_txt
    assert 'alpha_rw_secret_99' not in raw_txt
    assert 'alpha_ssh_secret_99' not in raw_txt

    # Company One sees it; Company Two cannot see or delete it
    list_one = client.get('/api/network/credential-profiles', headers=alpha_hdrs).get_json()['profiles']
    assert [p['id'] for p in list_one] == [prof['id']]

    list_two = client.get('/api/network/credential-profiles', headers=beta_hdrs).get_json()['profiles']
    assert list_two == []

    del_cross = client.delete(f"/api/network/credential-profiles/{prof['id']}", headers=beta_hdrs)
    assert del_cross.status_code == 403

    # Super Admin is blocked from reading or creating credential profiles
    assert client.get('/api/network/credential-profiles', headers=sa_hdrs).status_code == 403


def test_preflight_probe_diagnoses_and_mismatch_detection(app, client, admin_headers):
    # 1. Ping OK but SNMP Timeout -> clear ACL/community remediation steps
    with patch('app.routes.network_domains.guided_setup.SNMPClient.ping', return_value=(True, 4.2)), \
         patch('app.routes.network_domains.guided_setup.probe_and_classify_host', return_value={'snmp_reachable': False}):
        r1 = client.post('/api/network/preflight-probe', json={
            'ip_address': '10.60.1.10',
            'monitoring_mode': 'snmp_ro',
            'snmp_version': 'v2c',
            'snmp_community': 'wrong_comm',
        }, headers=admin_headers)
    assert r1.status_code == 200
    j1 = r1.get_json()
    assert j1['icmp_online'] is True
    assert j1['snmp_online'] is False
    assert j1['diagnosis']['code'] == 'SNMP_TIMEOUT_OR_ACL'
    assert j1['diagnosis']['severity'] == 'error'
    assert len(j1['diagnosis']['steps']) >= 2

    # 2. Ping blocked by firewall, SNMP succeeds as V-SOL V1600G0 while user picked Huawei -> mismatch detected + ICMP_BLOCKED_SNMP_OK
    detected_payload = {
        'snmp_reachable': True,
        'vendor': 'V-SOL',
        'category': 'olt',
        'device_type': 'olt',
        'sys_name': 'POP-NORTH-OLT1',
        'sys_descr': 'V1600G0 GPON OLT V2.2.3R',
        'sys_object_id': '1.3.6.1.4.1.37950.1.1.5.10.14.1',
        'confidence': 0.9,
    }
    with patch('app.routes.network_domains.guided_setup.SNMPClient.ping', return_value=(False, None)), \
         patch('app.routes.network_domains.guided_setup.probe_and_classify_host', return_value=detected_payload), \
         patch('app.routes.network_domains.guided_setup.SNMPClient.get_single', return_value=(True, '1.3.6.1.2.1.1.5.0', 'POP-NORTH-OLT1', None)):
        r2 = client.post('/api/network/preflight-probe', json={
            'ip_address': '10.60.1.11',
            'monitoring_mode': 'snmp_rw',
            'snmp_version': 'v2c',
            'snmp_community': 'space',
            'snmp_rw_community': 'space_rw',
            'selected_vendor': 'Huawei',
        }, headers=admin_headers)
    assert r2.status_code == 200
    j2 = r2.get_json()
    assert j2['snmp_online'] is True
    assert j2['rw_ok'] is True
    assert j2['detected']['device_type'] == 'gpon_olt'
    assert j2['support_status']['support_tier'] == 'verified'
    assert j2['diagnosis']['code'] == 'ICMP_BLOCKED_SNMP_OK'
    assert j2['auto_detected_mismatch']['detected_vendor'] == 'V-SOL'

    # 3. ICMP-only mode -> skips SNMP cleanly and succeeds
    with patch('app.routes.network_domains.guided_setup.SNMPClient.ping', return_value=(True, 1.8)):
        r3 = client.post('/api/network/preflight-probe', json={
            'ip_address': '10.60.1.12',
            'monitoring_mode': 'icmp_only',
        }, headers=admin_headers)
    assert r3.status_code == 200
    assert r3.get_json()['diagnosis']['code'] == 'READY_ICMP_ONLY'


def test_unified_guided_device_creation_with_profile_and_autowalk(app, client):
    sa_hdrs = _sa_headers(client)
    alpha_hdrs = _create_and_activate_company_admin(client, sa_hdrs, 'isp_wiz', 'Wizard ISP', 'admin@wizisp.com')

    # Step A: Create Firewall + save inline credentials as reusable vault profile
    with patch('app.routes.network_domains.guided_setup.SNMPClient.test_full_connectivity', return_value={'summary_status': 'ONLINE', 'snmp_online': True, 'icmp_latency_ms': 3.0}):
        fw_resp = client.post('/api/network/guided-devices', json={
            'name': 'Edge-FortiGate',
            'ip_address': '10.70.1.1',
            'device_type': 'firewall',
            'vendor': 'Fortinet',
            'monitoring_mode': 'snmp_cli',
            'snmp_version': 'v2c',
            'snmp_community': 'wiz_ro',
            'snmp_rw_community': 'wiz_rw',
            'ssh_port': 2222,
            'ssh_username': 'fgadmin',
            'ssh_password': 'fgpassword',
            'save_as_profile': True,
            'profile_name': 'Wizard ISP Master Vault',
        }, headers=alpha_hdrs)
    assert fw_resp.status_code == 201
    fw_data = fw_resp.get_json()
    assert fw_data['portal_url'] == '/portals/network/firewalls.html'
    assert fw_data['saved_profile']['name'] == 'Wizard ISP Master Vault'
    prof_id = fw_data['saved_profile']['id']

    # Step B: Reuse saved credential_profile_id to onboard a GPON OLT (triggers auto-walk capture)
    mock_walk = [
        ('1.3.6.1.2.1.1.1.0', 'V1600G0'),
        ('1.3.6.1.2.1.1.2.0', '1.3.6.1.4.1.37950.1.1.5.10.14.1'),
        ('1.3.6.1.4.1.37950.1.1.5.10.12.3.0', '22'),
    ]
    with patch('app.routes.network_domains.guided_setup.SNMPClient.test_full_connectivity', return_value={'summary_status': 'ONLINE', 'snmp_online': True, 'icmp_latency_ms': 5.0}), \
         patch('app.routes.network_domains.guided_setup.Collector.discover_device', return_value=True), \
         patch('app.routes.network_domains.mib_ops.SNMPClient.walk', return_value=mock_walk):
        olt_resp = client.post('/api/network/guided-devices', json={
            'name': 'Wiz-V1600G0-OLT',
            'ip_address': '10.70.1.10',
            'device_type': 'gpon_olt',
            'vendor': 'V-SOL',
            'monitoring_mode': 'snmp_rw',
            'credential_profile_id': prof_id,
        }, headers=alpha_hdrs)
    assert olt_resp.status_code == 201
    olt_data = olt_resp.get_json()
    assert olt_data['portal_url'] == '/portals/network/olt-details.html'
    assert olt_data['support_status']['support_tier'] == 'verified'
    olt_id = olt_data['device']['id']

    with app.app_context():
        dev = db.session.get(NetworkDevice, olt_id)
        assert dev.tenant_id == 'isp_wiz'
        assert dev.write_privilege_enabled is True
        cred = OLTCredential.query.filter_by(olt_id=olt_id).first()
        assert cred.community == 'wiz_ro'
        assert cred.rw_community == 'wiz_rw'
        sub = OltSnmpWalkSubmission.query.filter_by(olt_id=olt_id, is_deleted=False).first()
        assert sub is not None
        assert sub.walk_source == 'auto_registration'
        assert 'wiz_ro' not in sub.walk_payload
        assert 'wiz_rw' not in sub.walk_payload
