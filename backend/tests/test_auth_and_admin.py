"""Authentication, RBAC, and Admin API tests for standalone OrbiNMS."""


def test_login_redirects_directly_to_network_dashboard(client):
    resp = client.post('/api/auth/login', json={
        'email': 'admin@joitex.com',
        'password': 'admin123',
    })
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['success'] is True
    assert data['access_token']
    assert data['redirectUrl'] == '/portals/network/dashboard.html'
    assert data['user']['portals'] == ['network']


def test_login_invalid_credentials_returns_401(client):
    resp = client.post('/api/auth/login', json={
        'email': 'admin@joitex.com',
        'password': 'wrong-password',
    })
    assert resp.status_code == 401
    assert resp.get_json()['success'] is False


def test_protected_route_requires_jwt(client):
    resp = client.get('/api/network/noc/summary')
    assert resp.status_code == 401


def test_admin_endpoints_and_removed_legacy_routes(client, admin_headers):
    for endpoint in (
        '/api/admin/roles',
        '/api/admin/users',
        '/api/admin/settings',
        '/api/admin/audit-logs',
        '/api/admin/database/backups',
    ):
        r = client.get(endpoint, headers=admin_headers)
        assert r.status_code == 200, f"{endpoint} failed with {r.status_code}"

    # Removed legacy routes should return 404
    for removed in ('/api/sales/customers', '/api/admin/plans', '/api/admin/vault/stats'):
        r = client.get(removed, headers=admin_headers)
        assert r.status_code == 404, f"{removed} unexpectedly returned {r.status_code}"


def test_rbac_readonly_operator_cannot_create_olt(client, admin_headers):
    create_resp = client.post('/api/admin/users', headers=admin_headers, json={
        'name': 'NOC Viewer',
        'email': 'viewer@orbinms.local',
        'password': 'ViewerPassword123!',
        'role': 'NOC Operator',
        'permissions': ['network:dashboard:read', 'network:read'],
        'portals': ['network'],
    })
    assert create_resp.status_code in (200, 201), create_resp.get_json()

    login_resp = client.post('/api/auth/login', json={
        'email': 'viewer@orbinms.local',
        'password': 'ViewerPassword123!',
    })
    assert login_resp.status_code == 200
    viewer_headers = {'Authorization': f"Bearer {login_resp.get_json()['access_token']}"}

    assert client.get('/api/network/noc/summary', headers=viewer_headers).status_code == 200
    write_resp = client.post('/api/network/olts', headers=viewer_headers, json={
        'name': 'Unauthorized OLT',
        'ip_address': '192.0.2.10',
    })
    assert write_resp.status_code == 403


def test_seed_preserves_changed_admin_password(app, client, admin_headers):
    from app.models import User
    from app.seed import seed_database

    with app.app_context():
        admin_user = User.query.filter_by(email='admin@joitex.com').first()
        assert admin_user is not None
        reset_resp = client.post(
            f'/api/admin/users/{admin_user.id}/reset-password',
            headers=admin_headers,
            json={'password': 'CustomStrongPassword!99'}
        )
        assert reset_resp.status_code == 200

        # Re-running seed_database() on restart must NOT overwrite custom password
        seed_database()

    old_login = client.post('/api/auth/login', json={
        'email': 'admin@joitex.com',
        'password': 'admin123',
    })
    assert old_login.status_code == 401

    new_login = client.post('/api/auth/login', json={
        'email': 'admin@joitex.com',
        'password': 'CustomStrongPassword!99',
    })
    assert new_login.status_code == 200


def test_totp_2fa_enforced_when_enabled(client, admin_headers):
    import pyotp

    setup_resp = client.post('/api/auth/2fa/setup', headers=admin_headers)
    assert setup_resp.status_code == 200
    secret = setup_resp.get_json()['totp_secret']
    assert 'OrbiNMS' in setup_resp.get_json()['qr_uri']

    code = pyotp.TOTP(secret).now()
    verify_resp = client.post('/api/auth/2fa/verify', headers=admin_headers, json={'code': code})
    assert verify_resp.status_code == 200

    # Password-only login must now fail with requires_totp=True
    missing_totp = client.post('/api/auth/login', json={
        'email': 'admin@joitex.com',
        'password': 'admin123',
    })
    assert missing_totp.status_code == 403
    assert missing_totp.get_json()['requires_totp'] is True

    wrong_totp = client.post('/api/auth/login', json={
        'email': 'admin@joitex.com',
        'password': 'admin123',
        'totp_code': '000000',
    })
    assert wrong_totp.status_code == 401

    valid_totp = client.post('/api/auth/login', json={
        'email': 'admin@joitex.com',
        'password': 'admin123',
        'totp_code': pyotp.TOTP(secret).now(),
    })
    assert valid_totp.status_code == 200


def test_healthz_and_honest_stub_endpoints(client, admin_headers):
    health = client.get('/api/healthz')
    assert health.status_code == 200
    hdata = health.get_json()
    assert hdata['status'] == 'ok'
    assert hdata['database'] == 'connected'

    traps_status = client.get('/api/network/traps/status', headers=admin_headers)
    assert traps_status.status_code == 200
    tdata = traps_status.get_json()
    assert tdata['is_running'] is False
    assert tdata['implemented'] is True

    traps_sim = client.post('/api/network/traps/simulate', headers=admin_headers, json={})
    assert traps_sim.status_code == 503
    assert traps_sim.get_json()['implemented'] is True

    from app.services_radius import RADIUSProvisioningService
    rad_res = RADIUSProvisioningService.provision_subscriber('sub01', 'pass123', 'Plan100M', 100, 100)
    assert rad_res['success'] is False
    assert rad_res['implemented'] is True
    assert rad_res['status'] == 'NOT_CONFIGURED'


def test_settings_portal_page_served(client):
    resp = client.get('/portals/network/settings.html')
    assert resp.status_code == 200
    assert b'Settings &amp; Ops' in resp.data
    assert b'Telegram &amp; WhatsApp' in resp.data
    assert b'Thresholds &amp; Maintenance' in resp.data
    assert b'SSO Integration' in resp.data
    assert b'Module Colours' in resp.data
    assert b'Alert Rules &amp; Logs' in resp.data
    assert b'Vendors &amp; ZTP' in resp.data
    assert b'Mobile App' in resp.data


def test_unified_settings_alerting_thresholds_sso_colors(app, client, admin_headers):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading
    from app.monitoring.v2.state_engine import StateEngine

    # 1. Persist Thresholds & verify StateEngine runtime lookup
    thr_resp = client.put(
        '/api/admin/settings',
        headers=admin_headers,
        json={
            'category': 'thresholds',
            'settings': {
                'cpuHighPct': 91,
                'memoryHighPct': 88,
                'tempHighC': 70,
                'rxPowerLowDbm': -26.5,
                'rxPowerCriticalDbm': -29.5,
                'confirmOfflinePolls': 4,
                'notifyWhenAlarmClears': True,
            },
        },
    )
    assert thr_resp.status_code == 200, thr_resp.get_json()
    StateEngine._cached_thresholds = None
    with app.app_context():
        rt = StateEngine.get_runtime_thresholds()
        assert rt['cpuHighPct'] == 91
        assert rt['confirmOfflinePolls'] == 4
        assert rt['notifyWhenAlarmClears'] is True

    # 2. Persist Alerting routing & Module Colours
    alt_resp = client.put(
        '/api/admin/settings',
        headers=admin_headers,
        json={
            'category': 'alerting',
            'settings': {
                'telegramEnabled': False,
                'routing': {'critical_faults': {'send': True, 'chat_id': '-10099', 'repeat_value': 15, 'repeat_unit': 'minutes'}},
            },
        },
    )
    assert alt_resp.status_code == 200
    col_resp = client.put(
        '/api/admin/settings',
        headers=admin_headers,
        json={'category': 'module_colors', 'settings': {'primary': '#0f172a', 'olt': '#2563eb'}},
    )
    assert col_resp.status_code == 200

    # Alert test when unconfigured returns structured 400
    at = client.post('/api/admin/settings/alerting/test', headers=admin_headers, json={'group': 'critical_faults'})
    assert at.status_code == 400
    assert at.get_json()['configured'] is False

    # 3. SSO API test against real loopback HTTP server + Log read/clear
    class _SsoHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get('Content-Length') or 0)
            if length > 0:
                self.rfile.read(length)
            body = b'{"success": true, "user": {"email": "op@orbinms.local"}}'
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    srv = HTTPServer(('127.0.0.1', 0), _SsoHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        sso_save = client.put(
            '/api/admin/settings',
            headers=admin_headers,
            json={
                'category': 'sso',
                'settings': {'enabled': True, 'ssoApiUrl': f'http://127.0.0.1:{port}/validate', 'requestMethod': 'POST_JSON'},
            },
        )
        assert sso_save.status_code == 200

        sso_test = client.post('/api/admin/settings/sso/test', headers=admin_headers, json={'token': 'sample-tok'})
        assert sso_test.status_code == 200, sso_test.get_json()
        assert sso_test.get_json()['outcome'] == 'OK'

        logs = client.get('/api/admin/settings/sso/logs', headers=admin_headers)
        assert logs.status_code == 200
        assert len(logs.get_json()['logs']) >= 1

        clr = client.delete('/api/admin/settings/sso/logs', headers=admin_headers)
        assert clr.status_code == 200
        assert len(client.get('/api/admin/settings/sso/logs', headers=admin_headers).get_json()['logs']) == 0
    finally:
        srv.shutdown()
        srv.server_close()


def test_mobile_cors_samesite_lax_bearer_refresh_and_rate_limit_key(app, client, admin_headers):
    """Verify Capacitor/mobile CORS origins, SameSite=Lax cookies, Bearer /refresh rotation, and user/ProxyFix rate-limit keying."""
    from app import _rate_limit_key

    # 1. Login issues SameSite=Lax cookies and JSON refresh_token usable via Bearer header
    login_resp = client.post('/api/auth/login', json={'email': 'admin@joitex.com', 'password': 'admin123'})
    assert login_resp.status_code == 200
    login_json = login_resp.get_json()
    assert login_json['access_token']
    assert login_json['refresh_token']
    cookies = '; '.join(login_resp.headers.getlist('Set-Cookie'))
    assert 'SameSite=Lax' in cookies

    ref_resp = client.post(
        '/api/auth/refresh',
        headers={'Authorization': f"Bearer {login_json['refresh_token']}"},
    )
    assert ref_resp.status_code == 200
    ref_json = ref_resp.get_json()
    assert ref_json['access_token']
    assert ref_json['refresh_token']

    # 2. Mobile Capacitor & production origins allowed via CORS (even if config overrides web origin only)
    for origin in ('https://localhost', 'capacitor://localhost', 'https://orbi.shyamsundarwaghule.online'):
        cors_resp = client.get('/api/healthz', headers={'Origin': origin})
        assert cors_resp.status_code == 200
        assert cors_resp.headers.get('Access-Control-Allow-Origin') == origin

    from app import create_app
    restricted_app = create_app({'TESTING': True, 'ALLOWED_ORIGINS': ['https://orbi.shyamsundarwaghule.online']})
    restricted_client = restricted_app.test_client()
    for mob_origin in ('https://localhost', 'capacitor://localhost'):
        preflight = restricted_client.options(
            '/api/auth/login',
            headers={
                'Origin': mob_origin,
                'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'content-type,authorization',
            },
        )
        assert preflight.status_code in (200, 204)
        assert preflight.headers.get('Access-Control-Allow-Origin') == mob_origin

    # 3. Rate limit key isolates authenticated JWT users behind CGNAT and ProxyFix wraps WSGI app
    from werkzeug.middleware.proxy_fix import ProxyFix
    assert isinstance(app.wsgi_app, ProxyFix)
    with app.test_request_context('/api/network/noc/summary', headers=admin_headers):
        assert _rate_limit_key().startswith('user:')

    with app.test_request_context('/api/auth/login', environ_base={'REMOTE_ADDR': '203.0.113.45'}):
        assert _rate_limit_key() == '203.0.113.45'


