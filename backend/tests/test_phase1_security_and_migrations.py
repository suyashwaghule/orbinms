"""Phase 1 tests: JWT CSRF protection, OpenAPI 3.0 docs, and Alembic migrations."""

import os
import re
import tempfile


def _extract_cookie_from_headers(headers, cookie_name):
    for h in headers.getlist("Set-Cookie"):
        m = re.match(rf"{re.escape(cookie_name)}=([^;]+)", h)
        if m:
            return m.group(1)
    return None


def test_jwt_cookie_csrf_protection_enforced_on_mutations(client):
    """Cookie-authenticated mutating API calls must require X-CSRF-TOKEN when JWT_COOKIE_CSRF_PROTECT=True."""
    login_resp = client.post("/api/auth/login", json={
        "email": "admin@joitex.com",
        "password": "admin123",
    })
    assert login_resp.status_code == 200
    csrf_token = _extract_cookie_from_headers(login_resp.headers, "csrf_access_token")
    assert csrf_token, "Expected csrf_access_token cookie to be issued on login"

    # FlaskClient sends cookies automatically; omit Authorization header to exercise cookie auth
    no_csrf = client.post("/api/admin/roles", json={
        "name": "CSRF Blocked Role",
        "description": "Should be rejected without CSRF header",
        "permissions": ["network:read"],
    })
    assert no_csrf.status_code == 401

    with_csrf = client.post(
        "/api/admin/roles",
        headers={"X-CSRF-TOKEN": csrf_token},
        json={
            "name": "CSRF Allowed Role",
            "description": "Accepted with matching double-submit CSRF header",
            "permissions": ["network:read"],
        },
    )
    assert with_csrf.status_code == 201
    assert with_csrf.get_json()["name"] == "CSRF Allowed Role"


def test_openapi_spec_and_offline_apidocs(client):
    """OpenAPI 3.0.3 spec and offline Swagger UI must be served without external CDNs."""
    spec_resp = client.get("/api/openapi.json")
    assert spec_resp.status_code == 200
    spec = spec_resp.get_json()
    assert spec["openapi"] == "3.0.3"
    assert "/api/healthz" in spec["paths"]
    assert "/api/auth/login" in spec["paths"]
    assert "/api/network/noc/summary" in spec["paths"]
    assert "/api/mobile/bootstrap" in spec["paths"]
    assert "/api/mobile/push/register" in spec["paths"]
    assert "BearerAuth" in spec["components"]["securitySchemes"]
    assert "CookieAuth" in spec["components"]["securitySchemes"]

    ui_resp = client.get("/apidocs")
    assert ui_resp.status_code == 200
    body = ui_resp.data.decode("utf-8")
    assert "/assets/vendor/swagger-ui/swagger-ui.css" in body
    assert "/assets/vendor/swagger-ui/swagger-ui-bundle.js" in body
    assert "cdn.jsdelivr.net" not in body
    assert "unpkg.com" not in body


def test_alembic_migrations_build_clean_database():
    """Verify Alembic migrations create the full schema cleanly on a fresh database."""
    from flask_migrate import upgrade as alembic_upgrade
    from sqlalchemy import create_engine, inspect
    from app import create_app

    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    if os.path.exists(db_path):
        os.remove(db_path)

    mig_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "migrations"))
    uri = "sqlite:///" + db_path.replace("\\", "/")

    prev_mig = os.environ.get("AUTO_RUN_MIGRATIONS")
    prev_seed = os.environ.get("ORBINMS_SKIP_SEED_ON_BOOT")
    prev_workers = os.environ.get("DISABLE_BACKGROUND_WORKERS")
    os.environ["AUTO_RUN_MIGRATIONS"] = "false"
    os.environ["ORBINMS_SKIP_SEED_ON_BOOT"] = "1"
    os.environ["DISABLE_BACKGROUND_WORKERS"] = "true"
    try:
        from app import db
        test_app = create_app({"SQLALCHEMY_DATABASE_URI": uri, "TESTING": False})
        with test_app.app_context():
            alembic_upgrade(directory=mig_dir)
            engine = create_engine(uri)
            try:
                tables = set(inspect(engine).get_table_names())
            finally:
                engine.dispose()
            db.session.remove()
            db.engine.dispose()
        assert "alembic_version" in tables
        assert "tenant_id" in {c["name"] for c in inspect(create_engine(uri)).get_columns("network_devices")}
        for expected in (
            "user", "roles", "network_devices", "olt_onus", "olt_pon_ports",
            "ip_pools", "leased_lines", "maintenance_windows", "device_config_snapshots",
            "snmp_trap_events", "syslog_messages",
            "poller_nodes", "poller_device_leases", "api_keys", "webhook_integrations",
            "synthetic_probes", "topology_links", "tenant_branding",
            "orbi_interaction_logs", "mobile_push_tokens",
        ):
            assert expected in tables, f"Missing expected table {expected} from Alembic migration"
    finally:
        for k, prev in (
            ("AUTO_RUN_MIGRATIONS", prev_mig),
            ("ORBINMS_SKIP_SEED_ON_BOOT", prev_seed),
            ("DISABLE_BACKGROUND_WORKERS", prev_workers),
        ):
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        if os.path.exists(db_path):
            try:
                os.remove(db_path)
            except OSError:
                pass


def test_agentic_discovery_routes_and_gzip_compression(client):
    """Serve valid robots.txt, llms.txt, /.well-known/ard.json, 404 for unknown metadata files, and gzip HTML."""
    import gzip as _gzip

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert robots.mimetype == "text/plain"
    robots_body = robots.data.decode("utf-8")
    assert "User-agent: *" in robots_body
    assert "Disallow: /api/" in robots_body

    llms = client.get("/llms.txt")
    assert llms.status_code == 200
    assert llms.mimetype == "text/markdown"
    llms_body = llms.data.decode("utf-8")
    assert llms_body.startswith("# OrbiNMS")
    assert "](/api/openapi.json)" in llms_body

    ard = client.get("/.well-known/ard.json")
    assert ard.status_code == 200
    ard_json = ard.get_json()
    assert ard_json["specVersion"] == "1.0"
    assert isinstance(ard_json.get("entries"), list) and len(ard_json["entries"]) >= 2
    for entry in ard_json["entries"]:
        assert entry["identifier"].startswith("urn:air:")
        assert entry["displayName"]
        assert entry["type"]
        assert entry["url"]

    missing = client.get("/.well-known/nonexistent.json")
    assert missing.status_code == 404

    dash = client.get("/portals/network/dashboard.html", headers={"Accept-Encoding": "gzip"})
    assert dash.status_code == 200
    assert dash.headers.get("Content-Encoding") == "gzip"
    html = _gzip.decompress(dash.data).decode("utf-8")
    assert '<meta name="description"' in html
    assert "orbinms-icon-64.png" in html
    assert "NA - Account Menu" in html
