"""Phase 2 Tests: Switch VLAN/PoE/RW Extensions & Multi-Vendor Router Adapter + APIs."""

from unittest.mock import patch

from app import db
from app.models_network import (
    DeviceInterfaceState,
    DeviceMetricHistory,
    DeviceWriteAuditLog,
    NetworkDevice,
    OLTCredential,
)
from app.monitoring.v2.vendors import MikroTikRouterOSAdapter, get_vendor_adapter
from app.monitoring.v2.vendors.router import RouterAdapter
from app.monitoring.v2.vendors.switch import SwitchAdapter


def _make_device(
    name: str,
    ip: str,
    device_type: str,
    device_category: str,
    vendor: str = "Cisco",
    rw_enabled: bool = False,
    rw_comm: str = "private",
):
    dev = NetworkDevice(
        name=name,
        ip_address=ip,
        device_type=device_type,
        device_category=device_category,
        vendor=vendor,
        model="TestModel",
        role="core",
        snmp_version="v2c",
        snmp_community="public",
        snmp_port=161,
        write_privilege_enabled=rw_enabled,
        is_deleted=False,
    )
    db.session.add(dev)
    db.session.commit()
    if rw_comm:
        cred = OLTCredential(olt_id=dev.id)
        cred.rw_community = rw_comm
        db.session.add(cred)
        db.session.commit()
    return dev


def test_vendor_adapter_routing_phase2(app):
    """Ensure Phase 2 category/type routing dispatches to SwitchAdapter, RouterAdapter, or MikroTikRouterOSAdapter."""
    with app.app_context():
        cisco_rtr = _make_device("rtr-cisco", "10.20.0.1", "router", "router", "Cisco")
        juniper_rtr = _make_device("rtr-juniper", "10.20.0.2", "core_router", "router", "Juniper")
        huawei_bras = _make_device("bras-huawei", "10.20.0.3", "bras", "router", "Huawei")
        mt_ccr = _make_device("ccr-mt", "10.20.0.4", "mikrotik_ccr", "router", "MikroTik")
        arista_sw = _make_device("sw-arista", "10.20.0.5", "arista_eos", "switch", "Arista")

        assert isinstance(get_vendor_adapter(cisco_rtr), RouterAdapter)
        assert isinstance(get_vendor_adapter(juniper_rtr), RouterAdapter)
        assert isinstance(get_vendor_adapter(huawei_bras), RouterAdapter)
        assert isinstance(get_vendor_adapter(mt_ccr), MikroTikRouterOSAdapter)
        assert isinstance(get_vendor_adapter(arista_sw), SwitchAdapter)
        assert not isinstance(get_vendor_adapter(arista_sw), RouterAdapter)


def test_switch_adapter_vlans_poe_and_rw_methods(app):
    """Verify SwitchAdapter VLANs (Q-BRIDGE + VTP fallback), PoE budget, and RW SNMP SET helpers."""
    with app.app_context():
        sw = _make_device("sw-acc-01", "10.30.0.1", "switch", "switch", "Cisco", rw_enabled=True)
        adapter = SwitchAdapter(sw)

        def _fake_walk_qbridge(ip, comm, base_oid, **kwargs):
            if base_oid == "1.3.6.1.2.1.17.7.1.4.3.1.1":
                return [
                    ("1.3.6.1.2.1.17.7.1.4.3.1.1.10", "MGMT"),
                    ("1.3.6.1.2.1.17.7.1.4.3.1.1.200", "CORP_USERS"),
                ]
            return []

        with patch.object(adapter, "is_snmp_responsive", return_value=True), \
             patch.object(adapter.snmp, "walk", side_effect=_fake_walk_qbridge):
            vlans = adapter.get_vlans()
            assert len(vlans) == 2
            assert vlans[0] == {"vlan_id": 10, "name": "MGMT", "source": "Q-BRIDGE-MIB"}
            assert vlans[1]["vlan_id"] == 200

        def _fake_walk_vtp(ip, comm, base_oid, **kwargs):
            if base_oid == "1.3.6.1.4.1.9.9.46.1.3.1.1.4":
                return [("1.3.6.1.4.1.9.9.46.1.3.1.1.4.1.50", "VOICE")]
            return []

        with patch.object(adapter, "is_snmp_responsive", return_value=True), \
             patch.object(adapter.snmp, "walk", side_effect=_fake_walk_vtp):
            vtp_vlans = adapter.get_vlans()
            assert vtp_vlans == [{"vlan_id": 50, "name": "VOICE", "source": "CISCO-VTP-MIB"}]

        def _fake_walk_poe(ip, comm, base_oid, **kwargs):
            mapping = {
                "1.3.6.1.2.1.105.1.1.1.3": [("1.3.6.1.2.1.105.1.1.1.3.1.1", "1"), ("1.3.6.1.2.1.105.1.1.1.3.1.2", "2")],
                "1.3.6.1.2.1.105.1.1.1.6": [("1.3.6.1.2.1.105.1.1.1.6.1.1", "3"), ("1.3.6.1.2.1.105.1.1.1.6.1.2", "1")],
                "1.3.6.1.2.1.105.1.3.1.1.2": [("1.3.6.1.2.1.105.1.3.1.1.2.1", "370")],
                "1.3.6.1.2.1.105.1.3.1.1.4": [("1.3.6.1.2.1.105.1.3.1.1.4.1", "45")],
            }
            return mapping.get(base_oid, [])

        with patch.object(adapter, "is_snmp_responsive", return_value=True), \
             patch.object(adapter.snmp, "walk", side_effect=_fake_walk_poe):
            poe = adapter.get_poe_ports()
            assert poe["summary"]["total_watts"] == 370
            assert poe["summary"]["consumed_watts"] == 45
            assert poe["summary"]["delivering_ports"] == 1
            assert poe["ports"][0] == {"port_key": "1.1", "admin_enabled": True, "detection_status": "deliveringPower"}
            assert poe["ports"][1]["detection_status"] == "disabled"

        with patch.object(adapter.snmp, "set", return_value=(True, {"1.3.6.1.2.1.2.2.1.7.5": 2}, "")) as mock_set:
            ok, _, _ = adapter.set_interface_admin(5, "down", rw_community="private")
            assert ok is True
            assert mock_set.call_args.kwargs["varbinds"] == ("1.3.6.1.2.1.2.2.1.7.5", 2)
            assert mock_set.call_args.kwargs["value_type"] == "INTEGER"

        with patch.object(adapter.snmp, "set", return_value=(True, {}, "")) as mock_set:
            adapter.set_interface_alias(5, "AP-Floor2", rw_community="private")
            assert mock_set.call_args.kwargs["varbinds"] == ("1.3.6.1.2.1.31.1.1.1.18.5", "AP-Floor2")
            assert mock_set.call_args.kwargs["value_type"] == "DisplayString"

        with patch.object(adapter.snmp, "set", return_value=(True, {}, "")) as mock_set:
            adapter.set_poe_port_admin("1.1", False, rw_community="private")
            assert mock_set.call_args.kwargs["varbinds"] == ("1.3.6.1.2.1.105.1.1.1.3.1.1", 2)
            assert mock_set.call_args.kwargs["value_type"] == "TruthValue"


def test_router_adapter_bgp_ospf_vrrp_and_diagnostics(app):
    """Verify RouterAdapter BGP4-MIB, OSPF-MIB, VRRP-MIB & MikroTik health enrichment."""
    with app.app_context():
        rtr = _make_device("core-mx-01", "10.40.0.1", "router", "router", "Juniper")
        adapter = RouterAdapter(rtr)

        def _fake_walk(ip, comm, base_oid, **kwargs):
            table = {
                "1.3.6.1.2.1.15.3.1.2": [("1.3.6.1.2.1.15.3.1.2.198.51.100.2", "6")],
                "1.3.6.1.2.1.15.3.1.7": [("1.3.6.1.2.1.15.3.1.7.198.51.100.2", "198.51.100.2")],
                "1.3.6.1.2.1.15.3.1.9": [("1.3.6.1.2.1.15.3.1.9.198.51.100.2", "64512")],
                "1.3.6.1.2.1.15.3.1.10": [("1.3.6.1.2.1.15.3.1.10.198.51.100.2", "420")],
                "1.3.6.1.2.1.15.3.1.11": [("1.3.6.1.2.1.15.3.1.11.198.51.100.2", "110")],
                "1.3.6.1.2.1.15.3.1.16": [("1.3.6.1.2.1.15.3.1.16.198.51.100.2", "86400")],
                "1.3.6.1.2.1.14.10.1.1": [("1.3.6.1.2.1.14.10.1.1.10.0.0.2.0", "10.0.0.2")],
                "1.3.6.1.2.1.14.10.1.3": [("1.3.6.1.2.1.14.10.1.3.10.0.0.2.0", "2.2.2.2")],
                "1.3.6.1.2.1.14.10.1.6": [("1.3.6.1.2.1.14.10.1.6.10.0.0.2.0", "8")],
                "1.3.6.1.2.1.68.1.3.1.3": [("1.3.6.1.2.1.68.1.3.1.3.3.10", "3")],
                "1.3.6.1.2.1.68.1.3.1.5": [("1.3.6.1.2.1.68.1.3.1.5.3.10", "120")],
                "1.3.6.1.2.1.68.1.3.1.7": [("1.3.6.1.2.1.68.1.3.1.7.3.10", "10.0.0.1")],
            }
            return table.get(base_oid, [])

        with patch.object(adapter, "is_snmp_responsive", return_value=True), \
             patch.object(adapter.snmp, "walk", side_effect=_fake_walk), \
             patch.object(SwitchAdapter, "get_diagnostics", return_value={"system": {}, "health": {}, "interfaces": []}):
            diag = adapter.get_diagnostics()
            assert diag["routing_summary"]["bgp_total"] == 1
            assert diag["routing_summary"]["bgp_established"] == 1
            assert diag["bgp_peers"][0]["remote_as"] == 64512
            assert diag["bgp_peers"][0]["state"] == "established"
            assert diag["routing_summary"]["ospf_full"] == 1
            assert diag["ospf_neighbors"][0]["router_id"] == "2.2.2.2"
            assert diag["vrrp_groups"][0]["vrid"] == 10
            assert diag["vrrp_groups"][0]["state"] == "master"


def test_switch_rw_and_vlan_poe_apis(client, admin_headers, app):
    """Verify Switch VLAN/PoE GET and guarded RW admin/alias/PoE API endpoints."""
    with app.app_context():
        sw = _make_device("sw-core-01", "10.50.0.10", "switch", "switch", "Cisco", rw_enabled=False)
        sw_id = sw.id
        db.session.add(DeviceInterfaceState(device_id=sw_id, if_index=7, name="Gi1/0/7", admin_status="up", oper_status="up"))
        db.session.commit()

    # 1. Blocked when write_privilege_enabled=False
    resp_blk = client.post(f"/api/network/switches/{sw_id}/ports/7/admin", json={"admin_status": "down"}, headers=admin_headers)
    assert resp_blk.status_code == 403
    assert "Write privilege" in resp_blk.get_json()["error"]

    # Enable RW privilege
    with app.app_context():
        row = db.session.get(NetworkDevice, sw_id)
        row.write_privilege_enabled = True
        db.session.commit()

    # 2. Dry-run succeeds without invoking SNMP SET
    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", return_value=(True, "", "1", 4.0)), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set") as mock_set:
        resp_dry = client.post(
            f"/api/network/switches/{sw_id}/ports/7/admin",
            json={"admin_status": "down", "dry_run": True},
            headers=admin_headers,
        )
        assert resp_dry.status_code == 200
        assert resp_dry.get_json()["dry_run"] is True
        mock_set.assert_not_called()

    # 3. Live admin down SET updates DeviceInterfaceState + creates DeviceWriteAuditLog
    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", side_effect=[(True, "", "1", 3.0), (True, "", "2", 3.0)]), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set", return_value=(True, {"1.3.6.1.2.1.2.2.1.7.7": 2}, "")):
        resp_live = client.post(
            f"/api/network/switches/{sw_id}/ports/7/admin",
            json={"admin_status": "down"},
            headers=admin_headers,
        )
        assert resp_live.status_code == 200
        body = resp_live.get_json()
        assert body["verified_value"] == "2"

    # 4. Alias + PoE toggle + VLAN/PoE GETs
    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", side_effect=[(True, "", "Old", 2.0), (True, "", "Uplink-Rtr", 2.0)]), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set", return_value=(True, {"1.3.6.1.2.1.31.1.1.1.18.7": "Uplink-Rtr"}, "")):
        resp_alias = client.post(
            f"/api/network/switches/{sw_id}/ports/7/alias",
            json={"alias": "Uplink-Rtr"},
            headers=admin_headers,
        )
        assert resp_alias.status_code == 200

    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", side_effect=[(True, "", "1", 2.0), (True, "", "2", 2.0)]), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set", return_value=(True, {"1.3.6.1.2.1.105.1.1.1.3.1.7": 2}, "")):
        resp_poe_rw = client.post(
            f"/api/network/switches/{sw_id}/poe/1.7/admin",
            json={"enabled": False},
            headers=admin_headers,
        )
        assert resp_poe_rw.status_code == 200

    with patch.object(SwitchAdapter, "get_vlans", return_value=[{"vlan_id": 10, "name": "MGMT", "source": "Q-BRIDGE-MIB"}]), \
         patch.object(SwitchAdapter, "get_poe_ports", return_value={"summary": {"total_watts": 370, "consumed_watts": 12, "delivering_ports": 1}, "ports": []}):
        assert client.get(f"/api/network/switches/{sw_id}/vlans", headers=admin_headers).get_json()["total"] == 1
        assert client.get(f"/api/network/switches/{sw_id}/poe", headers=admin_headers).get_json()["summary"]["total_watts"] == 370

    with app.app_context():
        ifc = DeviceInterfaceState.query.filter_by(device_id=sw_id, if_index=7).first()
        assert ifc.admin_status == "down"
        assert ifc.oper_status == "down"
        assert ifc.alias == "Uplink-Rtr"
        logs = DeviceWriteAuditLog.query.filter_by(device_id=sw_id).all()
        assert [l.status for l in logs].count("success") == 3
        assert [l.status for l in logs].count("blocked") == 1
        assert [l.status for l in logs].count("dry_run") == 1


def test_router_crud_poll_diagnostics_and_rw_apis(client, admin_headers, app):
    """Verify Router CRUD, filter, ping, live poll, diagnostics, RW ops, and delete APIs."""
    create_resp = client.post(
        "/api/network/routers",
        json={
            "name": "core-iosxe-01",
            "ip_address": "10.60.0.1",
            "vendor": "Cisco",
            "model": "ASR1002-X",
            "role": "core",
            "os_platform": "IOS-XE",
            "snmp_community": "public",
            "snmp_rw_community": "secret_rw",
            "write_privilege_enabled": True,
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201
    router_data = create_resp.get_json()
    rid = router_data["id"]
    assert router_data["device_category"] == "router"
    assert router_data["has_rw_community"] is True
    assert router_data["write_privilege_enabled"] is True

    # List with vendor filter
    list_resp = client.get("/api/network/routers?vendor=Cisco", headers=admin_headers)
    assert list_resp.status_code == 200
    assert any(r["id"] == rid for r in list_resp.get_json())

    # Ping + Ping-All
    with patch("app.routes.network_domains.category_devices.SNMPClient.test_full_connectivity", return_value={"icmp_online": True, "snmp_online": True, "icmp_latency_ms": 11.4, "is_online": True}), \
         patch("app.routes.network_domains.category_devices.SNMPClient.ping", return_value=(True, 11.4, "")):
        p1 = client.post(f"/api/network/routers/{rid}/ping", headers=admin_headers)
        assert p1.status_code == 200
        assert p1.get_json()["device"]["status"] == "ONLINE"
        pall = client.post("/api/network/routers/ping-all", headers=admin_headers)
        assert pall.status_code == 200
        assert pall.get_json()["online"] >= 1

    # Poll persists DeviceInterfaceState & DeviceMetricHistory
    mock_ifaces = [
        {
            "if_index": 1,
            "name": "TenGigabitEthernet0/0/0",
            "alias": "ISP-Primary",
            "admin_status": "up",
            "oper_status": "up",
            "speed_mbps": 10000,
            "in_octets": 500000,
            "out_octets": 900000,
            "in_errors": 0,
            "out_errors": 0,
            "rx_power": -2.4,
            "tx_power": -1.8,
        }
    ]
    with patch.object(RouterAdapter, "get_system_info", return_value={"vendor": "Cisco", "model": "ASR1002-X", "uptime_seconds": 12345}), \
         patch.object(RouterAdapter, "get_health", return_value={"cpu_usage": 24.5, "memory_usage": 48.0, "temperature": 41.0}), \
         patch.object(RouterAdapter, "get_interfaces", return_value=mock_ifaces):
        poll_resp = client.post(f"/api/network/routers/{rid}/poll", headers=admin_headers)
        assert poll_resp.status_code == 200
        assert poll_resp.get_json()["interfaces_count"] == 1

    with app.app_context():
        assert DeviceInterfaceState.query.filter_by(device_id=rid, if_index=1).first() is not None
        metric_rows = DeviceMetricHistory.query.filter_by(device_id=rid).all()
        assert {m.metric_type for m in metric_rows} == {"cpu", "memory", "temperature", "latency"}

    # Diagnostics
    with patch.object(RouterAdapter, "get_diagnostics", return_value={"bgp_peers": [], "ospf_neighbors": [], "vrrp_groups": [], "routing_summary": {"bgp_total": 0}}):
        diag_resp = client.get(f"/api/network/routers/{rid}/diagnostics", headers=admin_headers)
        assert diag_resp.status_code == 200
        assert diag_resp.get_json()["router_id"] == rid

    # Router RW Admin & Alias
    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", side_effect=[(True, "", "1", 2.0), (True, "", "2", 2.0)]), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set", return_value=(True, {"1.3.6.1.2.1.2.2.1.7.1": 2}, "")):
        r_adm = client.post(f"/api/network/routers/{rid}/interfaces/1/admin", json={"admin_status": "down"}, headers=admin_headers)
        assert r_adm.status_code == 200

    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", side_effect=[(True, "", "ISP-Primary", 2.0), (True, "", "Transit-BGP", 2.0)]), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set", return_value=(True, {"1.3.6.1.2.1.31.1.1.1.18.1": "Transit-BGP"}, "")):
        r_als = client.post(f"/api/network/routers/{rid}/interfaces/1/alias", json={"alias": "Transit-BGP"}, headers=admin_headers)
        assert r_als.status_code == 200

    # Update & Soft-Delete
    upd = client.put(f"/api/network/routers/{rid}", json={"site": "DC-MUM-01"}, headers=admin_headers)
    assert upd.status_code == 200
    assert upd.get_json()["site"] == "DC-MUM-01"

    del_resp = client.delete(f"/api/network/routers/{rid}", headers=admin_headers)
    assert del_resp.status_code == 200
    assert del_resp.get_json()["success"] is True
