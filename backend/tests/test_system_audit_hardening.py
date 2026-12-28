"""Regression tests for system design audit hardening: perimeter, crypto, multi-tenancy, IDOR, IPC/healthz."""

import hashlib
import os
from datetime import datetime, timedelta
from unittest.mock import patch

from cryptography.fernet import Fernet

from app import db
from app.crypto_utils import decrypt_credential, encrypt_credential, reset_fernet_instance
from app.models import IspTenant, PasswordResetToken, User
from app.models_network import FiberRoute, IPPool, LeasedLine, NetworkDevice, OLTAlarm, OLTOnu, PollerNode
from app.routes.auth_utils import is_global_tenant_user


def _login(client, email: str, password: str):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _hdrs(token: str):
    return {"Authorization": f"Bearer {token}"}


def test_perimeter_blocks_repo_and_backend_files(client):
    for sensitive in (
        "/backend/.env",
        "/backend/networkeye.db",
        "/backend/app/config.py",
        "/.git/config",
        "/v1600g0_full_walk.txt",
        "/swos-rb260-1.17.lzb",
    ):
        resp = client.get(sensitive)
        assert resp.status_code == 404, f"Sensitive path {sensitive} returned {resp.status_code}"

    assert client.get("/manifest.json").status_code == 200
    assert client.get("/service-worker.js").status_code == 200


def test_query_string_jwt_rejected_and_persistent_password_reset(app, client, admin_headers):
    # Use a fresh client without login cookies so only ?token=... query string is tested
    token = admin_headers["Authorization"].split(" ", 1)[1]
    fresh_client = app.test_client()
    qs_resp = fresh_client.get(f"/api/network/noc/summary?token={token}")
    assert qs_resp.status_code == 401

    # Persistent password reset token stored in DB, single-use
    fp = client.post("/api/auth/forgot-password", json={"email": "admin@joitex.com"})
    assert fp.status_code == 200
    with app.app_context():
        user = User.query.filter_by(email="admin@joitex.com").first()
        row = PasswordResetToken.query.filter_by(user_id=user.id).first()
        assert row is not None
        assert row.used_at is None
        raw_tok = "audit-reset-token-123"
        row.token_hash = hashlib.sha256(raw_tok.encode("utf-8")).hexdigest()
        db.session.commit()

    rp = client.post("/api/auth/reset-password", json={"reset_token": "audit-reset-token-123", "new_password": "NewStrongPassword!1"})
    assert rp.status_code == 200
    replay = client.post("/api/auth/reset-password", json={"reset_token": "audit-reset-token-123", "new_password": "AnotherPassword!2"})
    assert replay.status_code == 400


def test_crypto_key_rotation_and_invalid_token_fail_safe(monkeypatch):
    # Encrypt under legacy SECRET_KEY derivation
    monkeypatch.delenv("CREDENTIAL_ENCRYPTION_KEY", raising=False)
    reset_fernet_instance()
    legacy_ct = encrypt_credential("my_snmp_secret")
    assert legacy_ct.startswith("gAAAAA")

    # Rotate to an independent CREDENTIAL_ENCRYPTION_KEY: MultiFernet decrypts legacy & encrypts new
    new_key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", new_key)
    reset_fernet_instance()
    assert decrypt_credential(legacy_ct) == "my_snmp_secret"
    new_ct = encrypt_credential("new_ssh_pass")
    assert decrypt_credential(new_ct) == "new_ssh_pass"

    # Unrelated invalid Fernet ciphertext must return '' rather than leaking raw ciphertext
    other_ct = Fernet(Fernet.generate_key()).encrypt(b"secret").decode("ascii")
    assert decrypt_credential(other_ct) == ""
    reset_fernet_instance()


def test_tenant_isolation_overlapping_ips_idor_and_admin_boundaries(app, client):
    with app.app_context():
        db.session.add_all([
            IspTenant(tenant_id="isp_a", company_name="ISP A", status="active", max_olts=10, max_users=10),
            IspTenant(tenant_id="isp_b", company_name="ISP B", status="active", max_olts=10, max_users=10),
        ])
        import bcrypt
        pw = bcrypt.hashpw(b"Pass12345!", bcrypt.gensalt()).decode("utf-8")
        u_a = User(name="Admin A", email="a@ispa.local", password_hash=pw, role="admin", tenant_id="isp_a", portals=["network"])
        u_b = User(name="Admin B", email="b@ispb.local", password_hash=pw, role="admin", tenant_id="isp_b", portals=["network"])
        u_plain = User(name="Viewer", email="viewer@plain.local", password_hash=pw, role="viewer", portals=["network"])
        db.session.add_all([u_a, u_b, u_plain])
        db.session.commit()
        assert is_global_tenant_user(u_plain) is False

    hdr_a = _hdrs(_login(client, "a@ispa.local", "Pass12345!").get_json()["access_token"])
    hdr_b = _hdrs(_login(client, "b@ispb.local", "Pass12345!").get_json()["access_token"])

    # Tenant admin cannot register super_admin or spoof another tenant_id
    esc = client.post("/api/auth/register", headers=hdr_a, json={
        "name": "Evil", "email": "evil@x.local", "password": "Password123!", "role": "super_admin",
    })
    assert esc.status_code == 403
    spoof = client.post("/api/auth/register", headers=hdr_a, json={
        "name": "Cross", "email": "cross@x.local", "password": "Password123!", "role": "network", "tenant_id": "isp_b",
    })
    assert spoof.status_code == 403

    # Tenant admin blocked from global platform settings, role writes, full DB backups, and global purge (except read-only thresholds)
    assert client.get("/api/admin/settings", headers=hdr_a).status_code == 403
    assert client.get("/api/admin/settings?category=thresholds", headers=hdr_a).status_code == 200
    assert client.put("/api/admin/settings", headers=hdr_a, json={"category": "general", "settings": {}}).status_code == 403
    assert client.get("/api/admin/database/backups", headers=hdr_a).status_code == 403
    assert client.post("/api/network/purge-mock-data", headers=hdr_a).status_code == 403

    # Overlapping RFC1918 IP across two tenants succeeds cleanly
    with patch("app.routes.network.SNMPClient.test_full_connectivity", return_value={"summary_status": "OFFLINE", "snmp_online": False}):
        olt_a = client.post("/api/network/olts", headers=hdr_a, json={"name": "OLT-A", "ip_address": "192.168.50.10", "vendor": "SyROtech"})
        olt_b = client.post("/api/network/olts", headers=hdr_b, json={"name": "OLT-B", "ip_address": "192.168.50.10", "vendor": "SyROtech"})
    assert olt_a.status_code == 201, olt_a.get_json()
    assert olt_b.status_code == 201, olt_b.get_json()
    olt_a_id = olt_a.get_json()["id"]
    olt_b_id = olt_b.get_json()["id"]

    # Create tenant-specific LeasedLine, IPPool, FiberRoute, ONU, Alarm
    ll_b = client.post("/api/network/leased-lines", headers=hdr_b, json={"name": "B-Line", "circuit_id": "CID-B-1", "ip_address": "10.20.0.1"})
    assert ll_b.status_code == 201
    ll_b_id = ll_b.get_json()["item"]["id"]

    pool_b = client.post("/api/network/ipam/pools", headers=hdr_b, json={"name": "B-Pool", "cidr": "10.200.0.0/24"})
    assert pool_b.status_code == 201
    pool_b_id = pool_b.get_json()["id"]

    route_b = client.post("/api/network/gis/fiber-routes", headers=hdr_b, json={"name": "B-Trunk", "path_coordinates": [[18.5, 73.7], [18.6, 73.8]]})
    assert route_b.status_code == 201
    route_b_id = route_b.get_json()["route"]["id"]

    with app.app_context():
        db.session.add(OLTOnu(olt_id=olt_b_id, onu_index=1, serial_number="BETA00001", status="ONLINE", rx_power_dbm=-18.0))
        db.session.add(OLTAlarm(olt_id=olt_b_id, alarm_type="TEST_ALARM", severity="critical", message="B alarm", is_resolved=False))
        db.session.commit()

    # Cross-tenant IDOR checks must all return 403
    assert client.get(f"/api/network/olts/{olt_b_id}/pon-performance-history", headers=hdr_a).status_code == 403
    assert client.get(f"/api/network/leased-lines/{ll_b_id}", headers=hdr_a).status_code == 403
    assert client.get(f"/api/network/ipam/pools/{pool_b_id}", headers=hdr_a).status_code == 403
    assert client.get(f"/api/network/gis/fiber-routes/{route_b_id}", headers=hdr_a).status_code == 403
    assert client.get(f"/api/network/devices/{olt_b_id}/metrics/rollup", headers=hdr_a).status_code == 403

    # NOC & GIS summaries must exclude Tenant B counts from Tenant A
    noc_a = client.get("/api/network/noc/summary", headers=hdr_a).get_json()
    assert noc_a["total_olts"] == 1
    assert noc_a["total_leased_lines"] == 0
    assert noc_a["total_onus"] == 0
    assert noc_a["active_alarms"] == 0
    assert noc_a["total_ips"] == 0

    gis_a = client.get("/api/network/gis/summary", headers=hdr_a).get_json()["summary"]
    assert gis_a["total_routes"] == 0

    # Soft delete frees active endpoint IP for re-creation within same tenant
    del_a = client.delete(f"/api/network/olts/{olt_a_id}", headers=hdr_a)
    assert del_a.status_code == 200
    with patch("app.routes.network.SNMPClient.test_full_connectivity", return_value={"summary_status": "OFFLINE", "snmp_online": False}):
        re_add = client.post("/api/network/olts", headers=hdr_a, json={"name": "OLT-A-Readded", "ip_address": "192.168.50.10", "vendor": "SyROtech"})
    assert re_add.status_code == 201


def test_healthz_external_poller_heartbeat_and_metrics_auth(app, client, monkeypatch):
    with app.app_context():
        db.session.add(PollerNode(
            node_id="external-monitor-01",
            hostname="orbi-prod",
            workers=8,
            lock_backend="redis",
            status="ONLINE",
            last_heartbeat=datetime.utcnow(),
        ))
        db.session.commit()

    hz = client.get("/api/healthz")
    assert hz.status_code == 200
    hjson = hz.get_json()
    assert hjson["monitoring"]["service_status"] == "RUNNING"
    assert hjson["monitoring"]["poller_node_id"] == "external-monitor-01"

    # Non-loopback client without token/admin JWT is rejected on /metrics
    monkeypatch.setenv("METRICS_TOKEN", "prom-secret-tok")
    ext_denied = client.get("/metrics", environ_base={"REMOTE_ADDR": "203.0.113.10"})
    assert ext_denied.status_code == 401
    ext_allowed = client.get("/metrics", environ_base={"REMOTE_ADDR": "203.0.113.10"}, headers={"X-Metrics-Token": "prom-secret-tok"})
    assert ext_allowed.status_code == 200
