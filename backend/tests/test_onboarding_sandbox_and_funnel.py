"""Tests for onboarding checklist and anonymized funnel/docs analytics."""

from unittest.mock import patch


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


def test_onboarding_checklist_and_funnel_analytics(app, client):
    sa_hdrs = _sa_headers(client)
    isp_hdrs = _make_isp_admin(client, sa_hdrs, 'isp_lab', 'Lab Fiber', 'ops@labfiber.com')

    # 1. Fresh tenant onboarding checklist starts at 0/4 with zero sandbox fields
    s0 = client.get('/api/network/onboarding-status', headers=isp_hdrs)
    assert s0.status_code == 200
    j0 = s0.get_json()
    assert j0['completed_count'] == 0
    assert j0['total_steps'] == 4
    assert 'has_sandbox' not in j0

    # 2. Sandbox-lab routes are removed
    assert client.post('/api/network/sandbox-lab', headers=isp_hdrs).status_code in (404, 405)
    assert client.delete('/api/network/sandbox-lab', headers=isp_hdrs).status_code in (404, 405)

    # 3. Record preflight failure, docs open, and docs helpfulness votes -> visible anonymized in Command Center
    with patch('app.routes.network_domains.guided_setup.SNMPClient.ping', return_value=(True, 2.5)), \
         patch('app.routes.network_domains.guided_setup.probe_and_classify_host', return_value={'snmp_reachable': False}):
        assert client.post('/api/network/preflight-probe', json={
            'ip_address': '10.90.1.5',
            'monitoring_mode': 'snmp_ro',
            'selected_vendor': 'Dasan',
            'selected_device_type': 'gpon_olt',
        }, headers=isp_hdrs).status_code == 200

    assert client.post('/api/network/onboarding-telemetry', json={
        'event_type': 'docs_opened',
        'doc_slug': 'getting-started',
    }, headers=isp_hdrs).status_code == 201

    assert client.post('/api/network/onboarding-telemetry', json={
        'event_type': 'tour_completed',
    }, headers=isp_hdrs).status_code == 400

    assert client.post('/api/docs/feedback', json={'slug': 'getting-started', 'helpful': True}).status_code == 201
    assert client.post('/api/docs/feedback', json={'slug': 'getting-started', 'helpful': True}).status_code == 201
    assert client.post('/api/docs/feedback', json={'slug': 'getting-started', 'helpful': False}).status_code == 201

    fa = client.get('/api/command-center/friction-analytics', headers=sa_hdrs)
    assert fa.status_code == 200
    fa_json = fa.get_json()
    assert fa_json['privacy_mode'] == 'strict_anonymized_aggregate'
    assert 'sandbox_launches' not in fa_json['summary']
    assert 'tour_completions' not in fa_json['summary']
    assert fa_json['summary']['preflight_error_count'] >= 1
    assert any(r['vendor'] == 'Dasan' and r['diagnosis_code'] == 'SNMP_TIMEOUT_OR_ACL' for r in fa_json['top_vendor_friction'])
    gs_vote = next(d for d in fa_json['docs_helpfulness'] if d['slug'] == 'getting-started')
    assert gs_vote['helpful_yes'] == 2
    assert gs_vote['helpful_no'] == 1
    assert gs_vote['helpful_pct'] == 67
