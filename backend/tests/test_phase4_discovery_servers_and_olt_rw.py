"""Phase 4 Tests: SNMP Classifier, Server/Storage Adapter, OLT Guarded RW & Fleet Summary APIs."""

from unittest.mock import patch

from app import db
from app.models_network import (
    DeviceInterfaceState,
    DeviceWriteAuditLog,
    NetworkDevice,
    OLTCredential,
)
from app.modules.auto_discovery.device_identifier import MONITORING_CATEGORY_MAP, classify_device
from app.modules.auto_discovery.vendor_detector import detect_vendor
from app.monitoring.v2.classifier import classify_snmp_identity
from app.monitoring.v2.snmp_client import SNMPClient
from app.monitoring.v2.vendors import ServerStorageAdapter, get_vendor_adapter
from app.monitoring.v2.vendors.switch import SwitchAdapter


def _make_dev(name: str, ip: str, dtype: str, dcat: str, vendor: str, rw: bool = False):
    dev = NetworkDevice(
        name=name,
        ip_address=ip,
        device_type=dtype,
        device_category=dcat,
        vendor=vendor,
        model="Phase4Model",
        snmp_version="v2c",
        snmp_community="public",
        snmp_port=161,
        write_privilege_enabled=rw,
        is_deleted=False,
    )
    db.session.add(dev)
    db.session.commit()
    db.session.add(OLTCredential(olt_id=dev.id, community="public", rw_community="private"))
    db.session.commit()
    return dev


def test_classifier_and_discovery_pen_fallback():
    """Verify multi-vendor SNMP classification, MIB PEN fallback, and Power/UPS discovery."""
    fg = classify_snmp_identity("1.3.6.1.4.1.12356.101.1.2000", "FortiGate-200F")
    assert fg["category"] == "firewall"
    assert fg["vendor"].lower() == "fortinet"
    assert fg["target_portal"] == "/portals/network/firewalls.html"

    ups = classify_snmp_identity("1.3.6.1.4.1.318.1.3.27", "APC Smart-UPS 3000 RM")
    assert ups["category"] == "power"
    assert ups["target_portal"] == "/portals/network/power-ups.html"

    mt_ccr = classify_snmp_identity("1.3.6.1.4.1.14988.1", "RouterOS CCR2116-12G-4S+")
    assert mt_ccr["category"] == "router"
    assert mt_ccr["device_type"] == "mikrotik_ccr"

    # VendorDetector fallback to SQLite 516-PEN catalog for less common PEN (e.g. Allied Telesis PEN 207)
    vd = detect_vendor(sys_object_id="1.3.6.1.4.1.207.1.14.122", sys_descr="AT-x510-28GTX")
    assert vd["vendor"] != "Unknown"
    assert vd["confidence"] >= 0.6

    # DeviceIdentifier recognizes Power/UPS and maps category cleanly
    di = classify_device({"vendor": "APC", "plugin": None, "evidence": []}, sys_descr="APC Smart-UPS 3000")
    assert di["device_type"] == "Power/UPS"
    assert MONITORING_CATEGORY_MAP[di["device_type"]] == "power"


def test_server_storage_adapter_and_routing(app):
    """Verify ServerStorageAdapter HOST-RESOURCES, UCD-SNMP & Synology NAS telemetry."""
    with app.app_context():
        srv = _make_dev("nas-synology-01", "10.90.0.10", "nas", "server", "Synology")
        assert isinstance(get_vendor_adapter(srv), ServerStorageAdapter)
        ad = ServerStorageAdapter(srv)

        def _get(ip, comm, oid, **kwargs):
            vals = {
                "1.3.6.1.2.1.25.1.6.0": "184",
                "1.3.6.1.4.1.2021.4.5.0": "16777216",
                "1.3.6.1.4.1.2021.4.6.0": "4194304",
            }
            return (oid in vals, oid, vals.get(oid), 2.0)

        def _walk(ip, comm, base_oid, **kwargs):
            m = {
                "1.3.6.1.2.1.25.3.3.1.2": [("1.3.6.1.2.1.25.3.3.1.2.1", "22"), ("1.3.6.1.2.1.25.3.3.1.2.2", "38")],
                "1.3.6.1.4.1.2021.10.1.3": [("1.3.6.1.4.1.2021.10.1.3.1", "0.42"), ("1.3.6.1.4.1.2021.10.1.3.2", "0.39")],
                "1.3.6.1.2.1.25.2.3.1.3": [("1.3.6.1.2.1.25.2.3.1.3.1", "/volume1")],
                "1.3.6.1.2.1.25.2.3.1.4": [("1.3.6.1.2.1.25.2.3.1.4.1", "4096")],
                "1.3.6.1.2.1.25.2.3.1.5": [("1.3.6.1.2.1.25.2.3.1.5.1", "268435456")],
                "1.3.6.1.2.1.25.2.3.1.6": [("1.3.6.1.2.1.25.2.3.1.6.1", "134217728")],
                "1.3.6.1.4.1.6574.2.1.1.3": [("1.3.6.1.4.1.6574.2.1.1.3.0", "ST8000VN004")],
                "1.3.6.1.4.1.6574.2.1.1.5": [("1.3.6.1.4.1.6574.2.1.1.5.0", "1")],
                "1.3.6.1.4.1.6574.2.1.1.6": [("1.3.6.1.4.1.6574.2.1.1.6.0", "35")],
                "1.3.6.1.4.1.6574.3.1.1.2": [("1.3.6.1.4.1.6574.3.1.1.2.0", "Volume 1 (SHR)")],
                "1.3.6.1.4.1.6574.3.1.1.3": [("1.3.6.1.4.1.6574.3.1.1.3.0", "1")],
            }
            return m.get(base_oid, [])

        with patch.object(ad, "is_snmp_responsive", return_value=True), \
             patch.object(ad.snmp, "get", side_effect=_get), \
             patch.object(ad.snmp, "walk", side_effect=_walk), \
             patch.object(SwitchAdapter, "get_health", return_value={"cpu_usage": None, "memory_usage": None}), \
             patch.object(SwitchAdapter, "get_diagnostics", return_value={"system": {}, "health": {}, "interfaces": []}):
            h = ad.get_health()
            assert h["cpu_usage"] == 30.0
            assert h["memory_usage"] == 75.0
            assert h["temperature"] == 35.0
            diag = ad.get_diagnostics()
            cs = diag["compute_storage"]
            assert cs["processes"] == 184
            assert cs["volumes"][0]["used_pct"] == 50.0
            assert cs["disks"][0]["status"] == "normal"
            assert cs["raid_arrays"][0]["status"] == "normal"


def test_subnet_scan_auto_classifies_vendor_and_category():
    """Verify SNMPClient.scan_subnet uses probe_and_classify_host instead of static vendor guesses."""
    with patch.object(SNMPClient, "test_full_connectivity", return_value={"is_online": True, "icmp_online": True, "snmp_online": True, "latency_ms": 4.2, "status": "ONLINE"}), \
         patch("app.monitoring.v2.classifier.probe_and_classify_host", return_value={"vendor": "Juniper", "category": "router", "device_type": "router", "target_portal": "/portals/network/routers.html", "sys_name": "core-mx204"}):
        found = SNMPClient.scan_subnet("192.0.2.0/30", community="public")
        assert len(found) == 2
        assert found[0]["suggested_vendor"] == "Juniper"
        assert found[0]["suggested_category"] == "router"
        assert found[0]["sys_name"] == "core-mx204"


def test_phase4_server_olt_rw_classifier_and_fleet_apis(client, admin_headers, app):
    """Verify Phase 4 /servers poll/diagnostics, /olts guarded RW, /discovery/classify, and /fleet/summary."""
    with app.app_context():
        srv = _make_dev("linux-noc-01", "10.91.0.1", "server", "server", "Linux", rw=True)
        olt = _make_dev("gpon-olt-01", "10.91.0.2", "olt", "olt", "SyROtech", rw=False)
        _make_dev("rtr-edge-01", "10.91.0.3", "router", "router", "Cisco", rw=True)
        srv_id, olt_id = srv.id, olt.id
        db.session.add(DeviceInterfaceState(device_id=olt_id, if_index=10, name="gpon-olt_0/1", admin_status="up", oper_status="up"))
        db.session.commit()

    # 1. Server poll & diagnostics
    with patch.object(ServerStorageAdapter, "get_system_info", return_value={"vendor": "Linux", "uptime_seconds": 9999}), \
         patch.object(ServerStorageAdapter, "get_health", return_value={"cpu_usage": 18.0, "memory_usage": 42.0}), \
         patch.object(ServerStorageAdapter, "get_interfaces", return_value=[{"if_index": 2, "name": "eth0", "admin_status": "up", "oper_status": "up", "speed_mbps": 10000}]):
        assert client.post(f"/api/network/servers/{srv_id}/poll", headers=admin_headers).status_code == 200

    with patch.object(ServerStorageAdapter, "get_diagnostics", return_value={"compute_storage": {"processes": 120}, "interfaces": []}):
        d_resp = client.get(f"/api/network/servers/{srv_id}/diagnostics", headers=admin_headers)
        assert d_resp.status_code == 200
        assert d_resp.get_json()["diagnostics"]["compute_storage"]["processes"] == 120

    # 2. OLT Guarded RW ops (blocked -> enable -> sysName SET + PON admin SET)
    blk = client.post(f"/api/network/olts/{olt_id}/rw/system-identity", json={"field": "sysName", "value": "OLT-HQ-01"}, headers=admin_headers)
    assert blk.status_code == 403

    with app.app_context():
        o = db.session.get(NetworkDevice, olt_id)
        o.write_privilege_enabled = True
        db.session.commit()

    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", side_effect=[(True, "", "gpon-olt-01", 2.0), (True, "", "OLT-HQ-01", 2.0)]), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set", return_value=(True, {"1.3.6.1.2.1.1.5.0": "OLT-HQ-01"}, "")):
        id_resp = client.post(
            f"/api/network/olts/{olt_id}/rw/system-identity",
            json={"field": "sysName", "value": "OLT-HQ-01"},
            headers=admin_headers,
        )
        assert id_resp.status_code == 200
        assert id_resp.get_json()["verified_value"] == "OLT-HQ-01"

    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", side_effect=[(True, "", "1", 2.0), (True, "", "2", 2.0)]), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set", return_value=(True, {"1.3.6.1.2.1.2.2.1.7.10": 2}, "")):
        pon_resp = client.post(
            f"/api/network/olts/{olt_id}/pon/10/admin",
            json={"admin_status": "down"},
            headers=admin_headers,
        )
        assert pon_resp.status_code == 200

    with app.app_context():
        o = db.session.get(NetworkDevice, olt_id)
        assert o.name == "OLT-HQ-01"
        pon_row = DeviceInterfaceState.query.filter_by(device_id=olt_id, if_index=10).first()
        assert pon_row.admin_status == "down"
        assert DeviceWriteAuditLog.query.filter_by(device_id=olt_id).count() == 3

    # 3. Classifier & Fleet Summary APIs
    cls_resp = client.post(
        "/api/network/discovery/classify",
        json={"sys_object_id": "1.3.6.1.4.1.25461.2.3.1", "sys_descr": "Palo Alto PA-3220 PAN-OS"},
        headers=admin_headers,
    )
    assert cls_resp.status_code == 200
    assert cls_resp.get_json()["category"] == "firewall"

    fleet_resp = client.get("/api/network/fleet/summary", headers=admin_headers)
    assert fleet_resp.status_code == 200
    f_data = fleet_resp.get_json()
    assert f_data["total_devices"] >= 3
    by_cat = {c["category"]: c for c in f_data["categories"]}
    assert by_cat["server"]["total"] >= 1
    assert by_cat["olt"]["total"] >= 1
    assert by_cat["router"]["total"] >= 1
