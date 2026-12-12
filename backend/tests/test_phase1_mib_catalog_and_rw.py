"""Phase 1 Tests: Fast MIB/OID Catalog, Enterprise Trap Decoding, SNMPv3 SET, RW Credentials & Audit."""

from unittest.mock import MagicMock, patch

from pysnmp.hlapi.asyncio import Integer32, IpAddress, OctetString, Unsigned32

from app import db
from app.models_network import DeviceWriteAuditLog, NetworkDevice, OLTCredential, SNMPTrapEvent
from app.monitoring.v2.mib_catalog import MibCatalogService, mib_catalog
from app.monitoring.v2.snmp_client import SNMPClient, SNMPv3Config
from app.monitoring.v2.trap_receiver import SNMPTrapReceiver


def test_mib_catalog_lookup_enterprise_and_validation():
    """Verify SQLite MIB catalog lookup, instance suffix stripping, PEN resolution, and RW validation."""
    if not mib_catalog.is_available():
        return

    res = mib_catalog.lookup_oid("1.3.6.1.2.1.2.2.1.10.5")
    assert res is not None
    assert res["oid"] == "1.3.6.1.2.1.2.2.1.10"
    assert res["instance_suffix"] == "5"
    assert res["symbol"] == "ifInOctets"
    assert res["writable"] is False

    ent = mib_catalog.resolve_enterprise("1.3.6.1.4.1.2011.2.133")
    assert ent is not None
    assert ent["pen"] == 2011
    assert ent["vendor"] == "huawei"

    trap = mib_catalog.lookup_trap("1.3.6.1.4.1.14988.1.1.9.0.2")
    assert trap is not None
    assert trap["symbol"] == "mtxrTemperatureException"
    assert trap["vendor"] == "mikrotik"

    allowed_ro, meta_ro, reason_ro = mib_catalog.validate_write_target("1.3.6.1.2.1.1.3.0", 10)
    assert allowed_ro is False
    assert "not writable" in reason_ro
    assert meta_ro["access"] == "read-only"

    allowed_rw, meta_rw, _ = mib_catalog.validate_write_target("1.3.6.1.2.1.1.5.0", "core-sw-01")
    assert allowed_rw is True
    assert meta_rw["writable"] is True


def test_snmp_client_coerce_and_v3_set():
    """Verify ASN.1 coercion and SNMPv2c / SNMPv3 SET execution paths."""
    assert isinstance(SNMPClient.coerce_write_value("up", "TruthValue"), Integer32)
    assert int(SNMPClient.coerce_write_value("up", "TruthValue")) == 1
    assert isinstance(SNMPClient.coerce_write_value("10.0.0.1", "IpAddress"), IpAddress)
    assert isinstance(SNMPClient.coerce_write_value(42, "Unsigned32"), Unsigned32)
    assert isinstance(SNMPClient.coerce_write_value("core-rtr", "DisplayString"), OctetString)

    client = SNMPClient(default_community="private")

    async def _fake_v3_set(engine, user_data, target, ctx, *varbinds):
        return (None, None, 0, [("1.3.6.1.2.1.1.5.0", OctetString("CORE-RTR-01"))])

    with patch("app.monitoring.v2.snmp_client.setCmd", side_effect=_fake_v3_set) as mock_set_cmd:
        v3 = SNMPv3Config(username="rwuser", auth_key="authpass123", priv_key="privpass123")
        ok, res, err = client.set(
            "10.0.0.10",
            varbinds=("1.3.6.1.2.1.1.5.0", "CORE-RTR-01"),
            v3_config=v3,
            value_type="DisplayString",
        )
        assert ok is True
        assert err == ""
        assert res["1.3.6.1.2.1.1.5.0"] == "CORE-RTR-01"
        assert mock_set_cmd.called


def test_trap_receiver_decodes_enterprise_trap_via_catalog(app):
    """Verify SNMPTrapReceiver resolves enterprise traps & varbinds using mib_catalog."""
    with app.app_context():
        dev = NetworkDevice(name="Cisco Core", ip_address="10.20.30.40", device_type="switch", vendor="Cisco")
        db.session.add(dev)
        db.session.commit()

        rec = SNMPTrapReceiver()
        rec._app = app

        mock_engine = MagicMock()
        mock_engine.observer.getExecutionContext.return_value = {
            "transportAddress": ("10.20.30.40", 51620),
            "securityName": "public",
        }
        # Cisco cpmCPURisingThreshold trap OID: 1.3.6.1.4.1.9.9.109.2.0.1
        var_binds = [
            ("1.3.6.1.2.1.1.3.0", "12345"),
            ("1.3.6.1.6.3.1.1.4.1.0", "1.3.6.1.4.1.9.9.109.2.0.1"),
            ("1.3.6.1.4.1.9.9.109.1.1.1.1.5.1", "92"),
        ]
        rec._on_trap_callback(mock_engine, None, None, None, var_binds, None)

        ev = SNMPTrapEvent.query.filter_by(source_ip="10.20.30.40").first()
        assert ev is not None
        assert ev.device_id == dev.id
        if mib_catalog.is_available():
            assert "cpmCPURisingThreshold" in ev.trap_name


def test_mib_catalog_api_and_guarded_rw_flow(app, client, admin_headers):
    """Verify MIB APIs, RW credential configuration, dry-run, guardrails, SET execution, and audit logs."""
    with app.app_context():
        dev = NetworkDevice(
            name="Core-SW-01",
            ip_address="10.50.0.10",
            device_type="switch",
            vendor="Cisco",
            snmp_community="ro_comm",
            write_privilege_enabled=False,
        )
        db.session.add(dev)
        db.session.flush()
        db.session.add(OLTCredential(olt_id=dev.id, snmp_version="v2c", community="ro_comm"))
        db.session.commit()
        dev_id = dev.id

    # 1. MIB catalog APIs
    sum_resp = client.get("/api/network/mibs/summary", headers=admin_headers)
    assert sum_resp.status_code == 200
    assert sum_resp.get_json()["success"] is True

    ven_resp = client.get("/api/network/mibs/vendors?search=cisco", headers=admin_headers)
    assert ven_resp.status_code == 200
    assert any(v["vendor"] == "cisco" for v in ven_resp.get_json()["items"])

    # 2. Blocked write when write_privilege_enabled is False
    blocked_resp = client.post(
        f"/api/network/devices/{dev_id}/snmp-write",
        headers=admin_headers,
        json={"oid": "1.3.6.1.2.1.1.5.0", "value": "NEW-NAME"},
    )
    assert blocked_resp.status_code == 403

    # 3. Enable RW privilege + encrypted RW community + device_category
    cred_resp = client.put(
        f"/api/network/devices/{dev_id}/rw-credentials",
        headers=admin_headers,
        json={
            "device_category": "switch",
            "write_privilege_enabled": True,
            "snmp_rw_community": "rw_secret_comm",
        },
    )
    assert cred_resp.status_code == 200
    cred_data = cred_resp.get_json()
    assert cred_data["device_category"] == "switch"
    assert cred_data["write_privilege_enabled"] is True
    assert cred_data["has_rw_community"] is True

    # Verify stored encrypted & excluded from standard to_dict()
    with app.app_context():
        refreshed = db.session.get(NetworkDevice, dev_id)
        assert refreshed.snmp_rw_community == "rw_secret_comm"
        assert "snmp_rw_community" not in refreshed.to_dict(include_sensitive=False)

    # 4. Read-only OID rejection
    if mib_catalog.is_available():
        ro_reject = client.post(
            f"/api/network/devices/{dev_id}/snmp-write",
            headers=admin_headers,
            json={"oid": "1.3.6.1.2.1.1.3.0", "value": 999},
        )
        assert ro_reject.status_code == 400

    # 5. Live read, dry-run, and guarded SNMP SET execution with mocked SNMPClient
    state = {"1.3.6.1.2.1.1.5.0": "OLD-SW-01"}

    def _fake_get_single(self, ip_address, community=None, oid='', port=161, **kwargs):
        c_oid = str(oid).lstrip('.')
        if c_oid in state:
            return True, c_oid, state[c_oid], 2.0
        return False, c_oid, None, 0.0

    def _fake_get_multiple(self, ip_address, community=None, oids=None, port=161, **kwargs):
        return {o: state.get(o) for o in (oids or []) if o in state}

    def _fake_set(self, ip_address, community=None, varbinds=None, port=161, **kwargs):
        assert community == "rw_secret_comm"
        oid_s, val = varbinds
        state[oid_s] = val
        return True, {oid_s: val}, ""

    with (
        patch.object(SNMPClient, "get_single", _fake_get_single),
        patch.object(SNMPClient, "get_multiple", _fake_get_multiple),
        patch.object(SNMPClient, "set", _fake_set),
    ):
        read_resp = client.post(
            f"/api/network/devices/{dev_id}/snmp-read",
            headers=admin_headers,
            json={"mode": "get", "oid": "1.3.6.1.2.1.1.5.0"},
        )
        assert read_resp.status_code == 200
        assert read_resp.get_json()["results"][0]["value"] == "OLD-SW-01"

        dry_resp = client.post(
            f"/api/network/devices/{dev_id}/snmp-write",
            headers=admin_headers,
            json={"oid": "1.3.6.1.2.1.1.5.0", "value": "CORE-SW-NEW", "dry_run": True},
        )
        assert dry_resp.status_code == 200
        dry_json = dry_resp.get_json()
        assert dry_json["dry_run"] is True
        assert dry_json["old_value"] == "OLD-SW-01"
        assert state["1.3.6.1.2.1.1.5.0"] == "OLD-SW-01"

        set_resp = client.post(
            f"/api/network/devices/{dev_id}/snmp-write",
            headers=admin_headers,
            json={"oid": "1.3.6.1.2.1.1.5.0", "value": "CORE-SW-NEW", "dry_run": False},
        )
        assert set_resp.status_code == 200
        set_json = set_resp.get_json()
        assert set_json["old_value"] == "OLD-SW-01"
        assert set_json["verified_value"] == "CORE-SW-NEW"
        assert state["1.3.6.1.2.1.1.5.0"] == "CORE-SW-NEW"

    # 6. Verify immutable audit trail
    audit_resp = client.get(f"/api/network/write-audit-logs?device_id={dev_id}", headers=admin_headers)
    assert audit_resp.status_code == 200
    items = audit_resp.get_json()["items"]
    statuses = [a["status"] for a in items]
    assert "blocked" in statuses
    assert "dry_run" in statuses
    assert "success" in statuses
