"""Phase 3 Tests: Multi-Vendor Firewalls, Wireless/PtP, and Power/UPS/PDU Adapters & APIs."""

from unittest.mock import patch

from app import db
from app.models_network import (
    DeviceInterfaceState,
    DeviceMetricHistory,
    DeviceWriteAuditLog,
    NetworkDevice,
    OLTCredential,
)
from app.monitoring.v2.vendors import (
    FirewallAdapter,
    PowerUpsAdapter,
    WirelessAdapter,
    get_vendor_adapter,
)
from app.monitoring.v2.vendors.switch import SwitchAdapter


def _make_dev(name: str, ip: str, dtype: str, dcat: str, vendor: str, rw: bool = False):
    dev = NetworkDevice(
        name=name,
        ip_address=ip,
        device_type=dtype,
        device_category=dcat,
        vendor=vendor,
        model="Model-X",
        snmp_version="v2c",
        snmp_community="public",
        snmp_port=161,
        write_privilege_enabled=rw,
        is_deleted=False,
    )
    db.session.add(dev)
    db.session.commit()
    cred = OLTCredential(olt_id=dev.id, community="public", rw_community="private")
    db.session.add(cred)
    db.session.commit()
    return dev


def test_phase3_vendor_adapter_routing(app):
    """Verify get_vendor_adapter routes firewall, wireless, and power categories cleanly."""
    with app.app_context():
        fw = _make_dev("fw-edge-01", "10.70.0.1", "firewall", "firewall", "Fortinet")
        ap = _make_dev("ap-tower-01", "10.70.0.2", "ap", "wireless", "Ubiquiti")
        ups = _make_dev("ups-rack-01", "10.70.0.3", "ups", "power", "APC")

        assert isinstance(get_vendor_adapter(fw), FirewallAdapter)
        assert isinstance(get_vendor_adapter(ap), WirelessAdapter)
        assert isinstance(get_vendor_adapter(ups), PowerUpsAdapter)


def test_firewall_adapter_multi_vendor_telemetry(app):
    """Verify FirewallAdapter across Fortinet, Palo Alto, and Check Point OIDs."""
    with app.app_context():
        fw_fg = _make_dev("fg-200f", "10.71.0.1", "firewall", "firewall", "Fortinet")
        ad_fg = FirewallAdapter(fw_fg)

        def _fg_get(ip, comm, oid, **kwargs):
            vals = {
                "1.3.6.1.4.1.12356.101.4.1.8.0": "14250",
                "1.3.6.1.4.1.12356.101.13.1.1.0": "3",
                "1.3.6.1.4.1.12356.101.4.1.3.0": "28.0",
                "1.3.6.1.4.1.12356.101.4.1.4.0": "54.0",
            }
            if oid in vals:
                return (True, oid, vals[oid], 2.0)
            return (False, oid, None, None)

        def _fg_walk(ip, comm, base_oid, **kwargs):
            if base_oid == "1.3.6.1.4.1.12356.101.12.2.2.1.3":
                return [("1.3.6.1.4.1.12356.101.12.2.2.1.3.1", "HQ-to-AWS")]
            if base_oid == "1.3.6.1.4.1.12356.101.12.2.2.1.20":
                return [("1.3.6.1.4.1.12356.101.12.2.2.1.20.1", "2")]
            return []

        with patch.object(ad_fg, "is_snmp_responsive", return_value=True), \
             patch.object(ad_fg.snmp, "get", side_effect=_fg_get), \
             patch.object(ad_fg.snmp, "walk", side_effect=_fg_walk), \
             patch.object(SwitchAdapter, "get_health", return_value={"cpu_usage": None, "memory_usage": None}), \
             patch.object(SwitchAdapter, "get_diagnostics", return_value={"system": {}, "health": {}, "interfaces": []}):
            health = ad_fg.get_health()
            assert health["cpu_usage"] == 28.0
            assert health["memory_usage"] == 54.0
            diag = ad_fg.get_diagnostics()
            assert diag["security"]["vendor_family"] == "fortinet"
            assert diag["security"]["active_sessions"] == 14250
            assert diag["security"]["ha_mode"] == "active-passive"
            assert diag["security"]["vpn_tunnels_up"] == 1

        # Palo Alto check
        fw_pa = _make_dev("pa-3220", "10.71.0.2", "ngfw", "firewall", "Palo Alto")
        ad_pa = FirewallAdapter(fw_pa)

        def _pa_get(ip, comm, oid, **kwargs):
            vals = {
                "1.3.6.1.4.1.25461.2.1.2.3.3.0": "9800",
                "1.3.6.1.4.1.25461.2.1.2.3.1.0": "12",
                "1.3.6.1.4.1.25461.2.1.2.1.11.0": "active",
                "1.3.6.1.4.1.25461.2.1.2.1.1.0": "11.0.2",
            }
            return (oid in vals, oid, vals.get(oid), 2.0)

        with patch.object(ad_pa, "is_snmp_responsive", return_value=True), \
             patch.object(ad_pa.snmp, "get", side_effect=_pa_get), \
             patch.object(ad_pa.snmp, "walk", return_value=[]):
            sec = ad_pa.get_security_telemetry()
            assert sec["vendor_family"] == "paloalto"
            assert sec["active_sessions"] == 9800
            assert sec["session_utilization_pct"] == 12.0
            assert sec["ha_mode"] == "active"


def test_wireless_adapter_mikrotik_and_ubiquiti(app):
    """Verify WirelessAdapter RF/SSID/client decoding for MikroTik & Ubiquiti AirMAX."""
    with app.app_context():
        mt_ap = _make_dev("mt-sector-01", "10.72.0.1", "wireless", "wireless", "MikroTik")
        ad_mt = WirelessAdapter(mt_ap)

        def _mt_walk(ip, comm, base_oid, **kwargs):
            m = {
                "1.3.6.1.4.1.14988.1.1.1.1.1.5": [("1.3.6.1.4.1.14988.1.1.1.1.1.5.1", "WISP-North-5G")],
                "1.3.6.1.4.1.14988.1.1.1.1.1.7": [("1.3.6.1.4.1.14988.1.1.1.1.1.7.1", "5745")],
                "1.3.6.1.4.1.14988.1.1.1.1.1.2": [("1.3.6.1.4.1.14988.1.1.1.1.1.2.1", "300000000")],
                "1.3.6.1.4.1.14988.1.1.1.1.1.3": [("1.3.6.1.4.1.14988.1.1.1.1.1.3.1", "260000000")],
                "1.3.6.1.4.1.14988.1.1.1.1.1.4": [("1.3.6.1.4.1.14988.1.1.1.1.1.4.1", "-58")],
                "1.3.6.1.4.1.14988.1.1.1.1.1.8": [("1.3.6.1.4.1.14988.1.1.1.1.1.8.1", "5GHz-ac")],
                "1.3.6.1.4.1.14988.1.1.1.2.1.3": [("1.3.6.1.4.1.14988.1.1.1.2.1.3.1", "-60"), ("1.3.6.1.4.1.14988.1.1.1.2.1.3.2", "-63")],
            }
            return m.get(base_oid, [])

        with patch.object(ad_mt, "is_snmp_responsive", return_value=True), \
             patch.object(ad_mt.snmp, "walk", side_effect=_mt_walk):
            radios = ad_mt.get_radios()
            assert len(radios) == 1
            assert radios[0]["ssid"] == "WISP-North-5G"
            assert radios[0]["clients"] == 2
            assert radios[0]["signal_dbm"] == -58
            summary = ad_mt.get_wireless_summary(radios)
            assert summary["total_clients"] == 2
            assert summary["avg_signal_dbm"] == -58.0

        ub_ptp = _make_dev("ub-ptp-01", "10.72.0.2", "ptp", "wireless", "Ubiquiti")
        ad_ub = WirelessAdapter(ub_ptp)

        def _ub_walk(ip, comm, base_oid, **kwargs):
            m = {
                "1.3.6.1.4.1.41112.1.4.5.1.2": [("1.3.6.1.4.1.41112.1.4.5.1.2.1", "Backhaul-A")],
                "1.3.6.1.4.1.41112.1.4.5.1.5": [("1.3.6.1.4.1.41112.1.4.5.1.5.1", "-52")],
                "1.3.6.1.4.1.41112.1.4.5.1.8": [("1.3.6.1.4.1.41112.1.4.5.1.8.1", "-94")],
                "1.3.6.1.4.1.41112.1.4.5.1.7": [("1.3.6.1.4.1.41112.1.4.5.1.7.1", "99")],
                "1.3.6.1.4.1.41112.1.4.5.1.15": [("1.3.6.1.4.1.41112.1.4.5.1.15.1", "1")],
            }
            return m.get(base_oid, [])

        with patch.object(ad_ub, "is_snmp_responsive", return_value=True), \
             patch.object(ad_ub.snmp, "walk", side_effect=_ub_walk):
            ub_r = ad_ub.get_radios()
            assert ub_r[0]["source"] == "UBNT-AirMAX-MIB"
            assert ub_r[0]["ccq_pct"] == 99


def test_power_ups_adapter_rfc1628_and_apc_pdu(app):
    """Verify PowerUpsAdapter parses UPS-MIB scalars and APC PowerNet-MIB switched outlets."""
    with app.app_context():
        ups = _make_dev("apc-ups-01", "10.73.0.1", "ups", "power", "APC")
        ad_ups = PowerUpsAdapter(ups)

        def _ups_get(ip, comm, oid, **kwargs):
            vals = {
                "1.3.6.1.2.1.33.1.2.1.0": "2",
                "1.3.6.1.2.1.33.1.2.3.0": "42",
                "1.3.6.1.2.1.33.1.2.4.0": "100",
                "1.3.6.1.2.1.33.1.2.7.0": "29",
                "1.3.6.1.2.1.33.1.4.1.0": "3",
            }
            return (oid in vals, oid, vals.get(oid), 2.0)

        def _ups_walk(ip, comm, base_oid, **kwargs):
            m = {
                "1.3.6.1.2.1.33.1.3.3.1.3": [("1.3.6.1.2.1.33.1.3.3.1.3.1", "231")],
                "1.3.6.1.2.1.33.1.3.3.1.2": [("1.3.6.1.2.1.33.1.3.3.1.2.1", "500")],
                "1.3.6.1.2.1.33.1.4.4.1.5": [("1.3.6.1.2.1.33.1.4.4.1.5.1", "37")],
                "1.3.6.1.4.1.318.1.1.4.4.2.1.3": [("1.3.6.1.4.1.318.1.1.4.4.2.1.3.1", "1"), ("1.3.6.1.4.1.318.1.1.4.4.2.1.3.2", "2")],
                "1.3.6.1.4.1.318.1.1.4.5.2.1.3": [("1.3.6.1.4.1.318.1.1.4.5.2.1.3.1", "Core-OLT-PSU-A"), ("1.3.6.1.4.1.318.1.1.4.5.2.1.3.2", "FanTray")],
            }
            return m.get(base_oid, [])

        with patch.object(ad_ups, "is_snmp_responsive", return_value=True), \
             patch.object(ad_ups.snmp, "get", side_effect=_ups_get), \
             patch.object(ad_ups.snmp, "walk", side_effect=_ups_walk):
            pwr = ad_ups.get_power_telemetry()
            assert pwr["battery_status"] == "batteryNormal"
            assert pwr["battery_charge_pct"] == 100.0
            assert pwr["input_voltage_v"] == 231.0
            assert pwr["input_freq_hz"] == 50.0
            assert pwr["output_source"] == "normal"
            assert pwr["output_load_pct"] == 37.0

            outlets = ad_ups.get_pdu_outlets()
            assert len(outlets) == 2
            assert outlets[0]["name"] == "Core-OLT-PSU-A"
            assert outlets[0]["state"] == "on"
            assert outlets[1]["state"] == "off"


def test_phase3_category_apis_and_pdu_outlet_rw(client, admin_headers, app):
    """Verify CRUD, Poll, Diagnostics & Guarded RW APIs across firewalls, wireless, and power-ups."""
    # 1. Firewall & Wireless CRUD + Poll + Diagnostics
    fw_resp = client.post(
        "/api/network/firewalls",
        json={"name": "fg-dc1", "ip_address": "10.80.0.1", "vendor": "Fortinet", "write_privilege_enabled": True, "snmp_rw_community": "rw_sec"},
        headers=admin_headers,
    )
    assert fw_resp.status_code == 201
    fw_id = fw_resp.get_json()["id"]
    assert fw_resp.get_json()["device_category"] == "firewall"

    wl_resp = client.post(
        "/api/network/wireless",
        json={"name": "ap-roof-1", "ip_address": "10.80.0.2", "vendor": "Ubiquiti"},
        headers=admin_headers,
    )
    assert wl_resp.status_code == 201
    wl_id = wl_resp.get_json()["id"]
    assert wl_resp.get_json()["device_category"] == "wireless"

    with patch.object(FirewallAdapter, "get_system_info", return_value={"vendor": "Fortinet", "uptime_seconds": 500}), \
         patch.object(FirewallAdapter, "get_health", return_value={"cpu_usage": 19.0, "memory_usage": 44.0}), \
         patch.object(FirewallAdapter, "get_interfaces", return_value=[{"if_index": 3, "name": "wan1", "admin_status": "up", "oper_status": "up", "speed_mbps": 1000}]):
        poll_fw = client.post(f"/api/network/firewalls/{fw_id}/poll", headers=admin_headers)
        assert poll_fw.status_code == 200
        assert poll_fw.get_json()["interfaces_count"] == 1

    with patch.object(WirelessAdapter, "get_diagnostics", return_value={"radios": [{"ssid": "CorpWiFi", "clients": 14}], "wireless_summary": {"total_clients": 14}}):
        wl_diag = client.get(f"/api/network/wireless/{wl_id}/diagnostics", headers=admin_headers)
        assert wl_diag.status_code == 200
        assert wl_diag.get_json()["diagnostics"]["wireless_summary"]["total_clients"] == 14

    # 2. Power/UPS CRUD + Outlet Guarded RW
    pwr_resp = client.post(
        "/api/network/power-ups",
        json={"name": "pdu-rack-a1", "ip_address": "10.80.0.3", "vendor": "APC", "snmp_rw_community": "rw_pwr", "write_privilege_enabled": False},
        headers=admin_headers,
    )
    assert pwr_resp.status_code == 201
    pwr_id = pwr_resp.get_json()["id"]

    # Blocked when write_privilege_enabled=False
    blk = client.post(f"/api/network/power-ups/{pwr_id}/outlets/1/control", json={"action": "reboot"}, headers=admin_headers)
    assert blk.status_code == 403

    # Enable write_privilege_enabled + test invalid OID protection + dry-run + live RW SET
    assert client.put(f"/api/network/power-ups/{pwr_id}", json={"write_privilege_enabled": True}, headers=admin_headers).status_code == 200

    bad_oid = client.post(
        f"/api/network/power-ups/{pwr_id}/outlets/1/control",
        json={"action": "off", "control_oid": "1.3.6.1.2.1.1.5.0"},
        headers=admin_headers,
    )
    assert bad_oid.status_code == 400

    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", return_value=(True, "", "1", 2.0)), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set") as mock_set:
        dry = client.post(f"/api/network/power-ups/{pwr_id}/outlets/1/control", json={"action": "reboot", "dry_run": True}, headers=admin_headers)
        assert dry.status_code == 200
        assert dry.get_json()["dry_run"] is True
        mock_set.assert_not_called()

    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", side_effect=[(True, "", "1", 2.0), (True, "", "3", 2.0)]), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set", return_value=(True, {"1.3.6.1.4.1.318.1.1.4.4.2.1.3.1": 3}, "")):
        live = client.post(f"/api/network/power-ups/{pwr_id}/outlets/1/control", json={"action": "reboot"}, headers=admin_headers)
        assert live.status_code == 200
        assert live.get_json()["verified_value"] == "3"

    with app.app_context():
        assert DeviceInterfaceState.query.filter_by(device_id=fw_id, if_index=3).first() is not None
        assert DeviceMetricHistory.query.filter_by(device_id=fw_id).count() >= 2
        logs = DeviceWriteAuditLog.query.filter_by(device_id=pwr_id).all()
        assert {l.status for l in logs} == {"blocked", "dry_run", "success"}
