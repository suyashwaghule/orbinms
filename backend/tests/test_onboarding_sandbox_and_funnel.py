"""Tests for Phase 1 onboarding checklist, Phase 9 practice sandbox lab safety, and Phase 10 anonymized funnel analytics."""

from unittest.mock import patch

from app import db
from app.models_network import NetworkDevice, OLTOnu, OLTPonPort


def _sa_headers(client):
    r = client.post('/api/auth/login', json={'email': 'superadmin@orbinms.com', 'password': 'superadmin123'})
    assert r.status_code == 200
    return {'Authorization': f"Bearer {r.get_json()['access_token']}"}


def _make_isp_admin(client, sa_hdrs, tid, name, email):
    assert client.post('/api/command-center/companies', json={
        'company_name': name,
        'tenant_id': tid,
        'plan': 'starter',
        'status': 'active',
        'max_olts': 5,
        'max_users': 5,
    }, headers=sa_hdrs).status_code == 201
    u = client.post('/api/command-center/users', json={
        'name': name + ' Ops',
        'email': email,
        'tenant_id': tid,
        'role': 'admin',
    }, headers=sa_hdrs)
    assert u.status_code == 201
    act = client.post('/api/auth/activate-account', json={
        'email': email,
        'activation_code': u.get_json()['activation_code'],
        'password': 'StrongPassword123',
    })
    assert act.status_code == 200
    return {'Authorization': f"Bearer {act.get_json()['access_token']}"}


def test_onboarding_checklist_practice_sandbox_and_funnel_analytics(app, client):
    sa_hdrs = _sa_headers(client)
    isp_hdrs = _make_isp_admin(client, sa_hdrs, 'isp_lab', 'Lab Fiber', 'ops@labfiber.com')

    # 1. Fresh tenant onboarding checklist starts at 0/4
    s0 = client.get('/api/network/onboarding-status', headers=isp_hdrs)
    assert s0.status_code == 200
    j0 = s0.get_json()
    assert j0['completed_count'] == 0
    assert j0['total_steps'] == 4
    assert j0['has_sandbox'] is False

    # 2. Launch Practice Sandbox Lab -> creates simulated OLT + PONs + ONUs + CCR safely
    sb_create = client.post('/api/network/sandbox-lab', headers=isp_hdrs)
    assert sb_create.status_code == 201
    sb_data = sb_create.get_json()
    devs = sb_data['devices']
    assert len(devs) == 2
    olt_dev = next(d for d in devs if d['device_category'] == 'olt')
    assert olt_dev['is_sandbox'] is True

    with app.app_context():
        assert OLTPonPort.query.filter_by(olt_id=olt_dev['id']).count() == 4
        assert OLTOnu.query.filter_by(olt_id=olt_dev['id']).count() == 6

    # Live SNMP SET without dry_run is strictly blocked on Practice Sandbox devices, while dry_run=true works!
    live_blk = client.post(
        f"/api/network/devices/{olt_dev['id']}/snmp-write",
        json={'oid': '1.3.6.1.2.1.1.5.0', 'value': 'TestRename', 'dry_run': False, 'force_override': True},
        headers=isp_hdrs,
    )
    assert live_blk.status_code == 403

    with patch('app.routes.network_domains.mib_ops.SNMPClient.get_single', return_value=(True, '1.3.6.1.2.1.1.5.0', 'Sandbox-V1600G0-OLT', None)):
        dry_ok = client.post(
            f"/api/network/devices/{olt_dev['id']}/snmp-write",
            json={'oid': '1.3.6.1.2.1.1.5.0', 'value': 'PracticeName', 'dry_run': True, 'force_override': True},
            headers=isp_hdrs,
        )
    assert dry_ok.status_code == 200
    assert dry_ok.get_json()['dry_run'] is True

    # Onboarding status now reflects sandbox verification
    s1 = client.get('/api/network/onboarding-status', headers=isp_hdrs).get_json()
    assert s1['has_sandbox'] is True
    assert s1['completed_count'] >= 1

    # 3. Record preflight failure, tour completion, and docs helpfulness votes -> visible anonymized in Command Center
    with patch('app.routes.network_domains.guided_setup.SNMPClient.ping', return_value=(True, 2.5)), \
         patch('app.routes.network_domains.guided_setup.probe_and_classify_host', return_value={'snmp_reachable': False}):
        assert client.post('/api/network/preflight-probe', json={
            'ip_address': '10.90.1.5',
            'monitoring_mode': 'snmp_ro',
            'selected_vendor': 'Dasan',
            'selected_device_type': 'gpon_olt',
        }, headers=isp_hdrs).status_code == 200

    assert client.post('/api/network/onboarding-telemetry', json={
        'event_type': 'tour_completed',
        'step_name': 'spotlight_60s',
    }, headers=isp_hdrs).status_code == 201

    assert client.post('/api/docs/feedback', json={'slug': 'getting-started', 'helpful': True}).status_code == 201
    assert client.post('/api/docs/feedback', json={'slug': 'getting-started', 'helpful': True}).status_code == 201
    assert client.post('/api/docs/feedback', json={'slug': 'getting-started', 'helpful': False}).status_code == 201

    fa = client.get('/api/command-center/friction-analytics', headers=sa_hdrs)
    assert fa.status_code == 200
    fa_json = fa.get_json()
    assert fa_json['privacy_mode'] == 'strict_anonymized_aggregate'
    assert fa_json['summary']['sandbox_launches'] >= 1
    assert fa_json['summary']['tour_completions'] >= 1
    assert fa_json['summary']['preflight_error_count'] >= 1
    assert any(r['vendor'] == 'Dasan' and r['diagnosis_code'] == 'SNMP_TIMEOUT_OR_ACL' for r in fa_json['top_vendor_friction'])
    gs_vote = next(d for d in fa_json['docs_helpfulness'] if d['slug'] == 'getting-started')
    assert gs_vote['helpful_yes'] == 2
    assert gs_vote['helpful_no'] == 1
    assert gs_vote['helpful_pct'] == 67

    # 4. Exit Practice Sandbox removes only sandbox devices cleanly
    sb_del = client.delete('/api/network/sandbox-lab', headers=isp_hdrs)
    assert sb_del.status_code == 200
    assert sb_del.get_json()['removed_count'] == 2
    assert client.get('/api/network/onboarding-status', headers=isp_hdrs).get_json()['has_sandbox'] is False
