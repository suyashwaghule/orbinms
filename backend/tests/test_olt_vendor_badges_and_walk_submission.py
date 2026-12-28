"""Tests for 14-vendor OLT catalog, Verified/Beta badges, and one-time per-OLT SNMP walk submissions."""

from unittest.mock import patch

from app import db
from app.models_network import NetworkDevice, OLTCredential, OltSnmpWalkSubmission
from app.modules.auto_discovery.vendor_detector import detect_vendor
from app.monitoring.v2.vendors import get_device_support_status, list_vendor_profiles


def test_14_olt_vendor_profiles_and_support_badges():
    """Verify 14 OLT profiles with Verified/Beta badges and accurate device support status."""
    profiles = list_vendor_profiles()
    olt_profiles = [p for p in profiles if p["family"] == "olt"]
    assert len(olt_profiles) == 14

    by_key = {p["key"]: p for p in olt_profiles}
    assert by_key["syrotech"]["support_tier"] == "verified"
    assert by_key["vsol"]["support_tier"] == "verified"

    for beta_key in (
        "huawei", "zte", "bdcom", "cdata", "dasan", "fiberhome",
        "nokia", "calix", "zhone", "raisecom", "ubiquiti", "zyxel",
    ):
        assert by_key[beta_key]["support_tier"] == "beta"
        assert by_key[beta_key]["support_label"] == "Beta"

    assert get_device_support_status(vendor="SyROtech", device_type="gpon_olt")["support_tier"] == "verified"
    assert get_device_support_status(vendor="V-SOL", device_type="gpon_olt")["support_tier"] == "verified"
    assert get_device_support_status(vendor="Dasan", device_type="gpon_olt")["support_tier"] == "beta"
    assert get_device_support_status(vendor="UnknownOLT", device_type="gpon_olt")["support_tier"] == "beta"
    assert get_device_support_status(vendor="Cisco", device_type="switch")["support_tier"] == "verified"

    # Auto-discovery recognizes newly added OLT vendors
    assert detect_vendor("1.3.6.1.4.1.6296.1", "Dasan V5824G")["vendor"] == "Dasan"
    assert detect_vendor("1.3.6.1.4.1.3320.1", "BDCOM GP3600-08")["vendor"] == "BDCOM"
    assert detect_vendor("1.3.6.1.4.1.6321.1", "Calix E7-2")["vendor"] == "Calix"


def test_one_time_snmp_walk_submission_upload_and_live(app, client, admin_headers):
    """Verify each OLT can submit SNMP walk data strictly once (upload & live) with secret redaction."""
    with app.app_context():
        dasan_olt = NetworkDevice(
            name="Dasan-OLT-01",
            ip_address="10.80.1.10",
            device_type="gpon_olt",
            device_category="olt",
            vendor="Dasan",
            model="V5824G",
            snmp_community="secret_ro_comm",
        )
        huawei_olt = NetworkDevice(
            name="Huawei-OLT-02",
            ip_address="10.80.1.11",
            device_type="gpon_olt",
            device_category="olt",
            vendor="Huawei",
            model="MA5800-X7",
            snmp_community="hw_ro_secret",
        )
        db.session.add_all([dasan_olt, huawei_olt])
        db.session.flush()
        db.session.add(OLTCredential(olt_id=dasan_olt.id, snmp_version="v2c", community="secret_ro_comm"))
        db.session.add(OLTCredential(olt_id=huawei_olt.id, snmp_version="v2c", community="hw_ro_secret"))
        db.session.commit()
        dasan_id = dasan_olt.id
        huawei_id = huawei_olt.id

    # Vendor profiles API includes support_tier badges
    prof_resp = client.get("/api/network/vendors/profiles", headers=admin_headers)
    assert prof_resp.status_code == 200
    assert len([p for p in prof_resp.get_json()["profiles"] if p["family"] == "olt"]) == 14

    # Initial status: not yet submitted
    st0 = client.get(f"/api/network/olts/{dasan_id}/snmp-walk-submission", headers=admin_headers)
    assert st0.status_code == 200
    assert st0.get_json()["already_submitted"] is False

    # 1. Upload mode on Dasan OLT (first time succeeds + redacts community secret)
    walk_text = "\n".join([
        '.1.3.6.1.2.1.1.1.0 = STRING: "Dasan V5824G NOS"',
        '.1.3.6.1.2.1.1.2.0 = OID: .1.3.6.1.4.1.6296.1.3.1',
        '.1.3.6.1.4.1.6296.101.23.3.1.1.4.1.1 = STRING: "DSNW12345678"',
        '.1.3.6.1.4.1.6296.101.1.1.1.1.0 = STRING: "community=secret_ro_comm"',
    ])
    up_resp = client.post(
        f"/api/network/olts/{dasan_id}/snmp-walk-submit",
        headers=admin_headers,
        json={"mode": "upload", "isp_name": "MetroNet ISP", "walk_text": walk_text},
    )
    assert up_resp.status_code == 201
    up_data = up_resp.get_json()
    assert up_data["success"] is True
    assert up_data["already_submitted"] is True
    assert up_data["submission"]["oid_count"] == 4
    assert up_data["submission"]["enterprise_oid"] == "1.3.6.1.4.1.6296"
    assert up_data["submission"]["isp_name"] == "MetroNet ISP"

    # 2. Second submission on SAME OLT MUST be blocked with 409 Conflict
    dup_resp = client.post(
        f"/api/network/olts/{dasan_id}/snmp-walk-submit",
        headers=admin_headers,
        json={"mode": "upload", "walk_text": '.1.3.6.1.2.1.1.1.0 = STRING: "Retry"'},
    )
    assert dup_resp.status_code == 409
    assert dup_resp.get_json()["already_submitted"] is True

    # 3. Download verifies community secret was redacted and walk_submitted is True on /olts
    dl_resp = client.get(f"/api/network/olts/{dasan_id}/snmp-walk-submission?download=1", headers=admin_headers)
    assert dl_resp.status_code == 200
    body = dl_resp.data.decode("utf-8")
    assert "secret_ro_comm" not in body
    assert "***REDACTED***" in body

    olts_resp = client.get("/api/network/olts", headers=admin_headers)
    assert olts_resp.status_code == 200
    by_id = {o["id"]: o for o in olts_resp.get_json()["items"]}
    assert by_id[dasan_id]["support_tier"] == "beta"
    assert by_id[dasan_id]["walk_submitted"] is True
    assert by_id[huawei_id]["walk_submitted"] is False

    # 4. Live mode on Huawei OLT (mocked SNMPClient.walk) + one-time enforcement
    def _fake_walk(self, ip, community=None, base_oid="1.3.6.1.2.1.1", **_kw):
        if base_oid == "1.3.6.1.2.1.1":
            return [
                ("1.3.6.1.2.1.1.1.0", "Huawei SmartAX MA5800-X7"),
                ("1.3.6.1.2.1.1.2.0", "1.3.6.1.4.1.2011.2.133.1"),
            ]
        return [
            ("1.3.6.1.4.1.2011.6.128.1.1.2.43.1.3.1.1", "HWTC99887766"),
        ]

    with patch("app.routes.network_domains.mib_ops.SNMPClient.walk", _fake_walk):
        live_resp = client.post(
            f"/api/network/olts/{huawei_id}/snmp-walk-submit",
            headers=admin_headers,
            json={"mode": "live", "isp_name": "FiberCity"},
        )
        assert live_resp.status_code == 201
        assert live_resp.get_json()["submission"]["oid_count"] == 3
        assert live_resp.get_json()["submission"]["enterprise_oid"] == "1.3.6.1.4.1.2011"

    # Second live attempt on Huawei OLT also returns 409 Conflict
    dup_live = client.post(
        f"/api/network/olts/{huawei_id}/snmp-walk-submit",
        headers=admin_headers,
        json={"mode": "live"},
    )
    assert dup_live.status_code == 409

    # 5. Listing endpoint returns both submissions & download endpoint works
    list_resp = client.get("/api/network/snmp-walk-submissions", headers=admin_headers)
    assert list_resp.status_code == 200
    items = list_resp.get_json()["items"]
    assert len(items) == 2
    sub_dl = client.get(f"/api/network/snmp-walk-submissions/{items[0]['id']}/download", headers=admin_headers)
    assert sub_dl.status_code == 200

    # 6. Deleting OLT preserves submitted walk with olt_id=None
    del_resp = client.delete(f"/api/network/olts/{dasan_id}", headers=admin_headers)
    assert del_resp.status_code == 200
    with app.app_context():
        preserved = OltSnmpWalkSubmission.query.filter_by(vendor="Dasan").first()
        assert preserved is not None
        assert preserved.olt_id is None


def test_unknown_vendor_oid_fallback_and_unlimited_bulk_walk_gz_storage(app, client, admin_headers):
    """Verify unknown vendors walk 1.3.6.1.4.1, bulk_walk removes 5k/10k/50k caps, and walks store as .txt.gz."""
    from app.routes.network_domains.mib_ops import _infer_olt_enterprise_oid, _execute_live_walk_to_submission
    from app.utils.walk_storage import GZ_MARKER_PREFIX, resolve_walk_gz_path

    with app.app_context():
        unknown_olt = NetworkDevice(
            name="OptiLink-NewOLT",
            ip_address="10.88.1.50",
            device_type="gpon_olt",
            device_category="olt",
            vendor="OptiLink",
            model="OP-G16",
            snmp_community="opti_secret_ro",
        )
        known_olt = NetworkDevice(
            name="Huawei-Known-OLT",
            ip_address="10.88.1.51",
            device_type="gpon_olt",
            device_category="olt",
            vendor="Huawei",
            model="MA5800",
            snmp_community="hw_ro",
        )
        db.session.add_all([unknown_olt, known_olt])
        db.session.commit()

        # Unknown vendor without sysObjectID MUST NOT default to syrotech (3902)
        assert _infer_olt_enterprise_oid(unknown_olt) == "1.3.6.1.4.1"
        # Known vendor without live sysObjectID still resolves its catalog PEN
        assert _infer_olt_enterprise_oid(known_olt) == "1.3.6.1.4.1.2011"
        # Live sysObjectID overrides vendor fallback
        assert _infer_olt_enterprise_oid(unknown_olt, sys_object_id="1.3.6.1.4.1.99999.1.2") == "1.3.6.1.4.1.99999"

        unknown_id = unknown_olt.id
        known_id = known_olt.id

    # Simulate a 55,000-line enterprise walk via GETBULK (exceeds old 5k, 10k, and 50k limits)
    seen_calls = []

    def _fake_bulk_walk(self, ip, community=None, base_oid="1.3.6.1.2.1.1", max_rows=None, **_kw):
        seen_calls.append((base_oid, max_rows))
        if base_oid == "1.3.6.1.2.1.1":
            return [("1.3.6.1.2.1.1.1.0", "OptiLink OP-G16 GPON")]
        return [
            (f"1.3.6.1.4.1.99999.1.1.{i}", f"val_{i}")
            for i in range(1, 55001)
        ]

    with patch("app.routes.network_domains.mib_ops.SNMPClient.bulk_walk", _fake_bulk_walk):
        resp = client.post(
            f"/api/network/olts/{unknown_id}/snmp-walk-submit",
            headers=admin_headers,
            json={"mode": "live", "isp_name": "OptiISP"},
        )

    assert resp.status_code == 201
    data = resp.get_json()
    assert data["submission"]["oid_count"] == 55001
    assert data["submission"]["enterprise_oid"] == "1.3.6.1.4.1.99999"
    # Verify enterprise walk was invoked with max_rows=None (unlimited) on 1.3.6.1.4.1
    assert ("1.3.6.1.4.1", None) in seen_calls

    with app.app_context():
        sub = OltSnmpWalkSubmission.query.filter_by(olt_id=unknown_id).first()
        assert sub is not None
        assert sub.walk_payload.startswith(GZ_MARKER_PREFIX)
        gz_path = resolve_walk_gz_path(sub.walk_payload)
        assert gz_path is not None
        lines, truncated = sub.iter_preview_lines(limit=200)
        assert len(lines) == 200
        assert truncated is True

    # Download streams full uncompressed 55,001 lines cleanly
    dl_resp = client.get(f"/api/network/olts/{unknown_id}/snmp-walk-submission?download=1", headers=admin_headers)
    assert dl_resp.status_code == 200
    downloaded_lines = dl_resp.data.decode("utf-8").splitlines()
    assert len(downloaded_lines) == 55001
    assert downloaded_lines[-1] == ".1.3.6.1.4.1.99999.1.1.55000 = val_55000"

    # Verify background worker path completes a capturing placeholder to submitted
    with app.app_context():
        bg_sub = OltSnmpWalkSubmission(
            olt_id=known_id,
            olt_name="Huawei-Known-OLT",
            vendor="Huawei",
            enterprise_oid="1.3.6.1.4.1.2011",
            oid_count=0,
            walk_source="live_olt",
            walk_payload="",
            walk_sha256="pending",
            status="capturing",
        )
        db.session.add(bg_sub)
        db.session.commit()
        bg_sub_id = bg_sub.id

    with patch("app.routes.network_domains.mib_ops.SNMPClient.bulk_walk", _fake_bulk_walk):
        _execute_live_walk_to_submission(app, bg_sub_id, known_id)

    with app.app_context():
        refreshed = db.session.get(OltSnmpWalkSubmission, bg_sub_id)
        assert refreshed is not None
        assert refreshed.status == "submitted"
        assert refreshed.oid_count == 55001
        assert refreshed.walk_payload.startswith(GZ_MARKER_PREFIX)
