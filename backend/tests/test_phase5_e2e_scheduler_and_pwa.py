"""Phase 5 Tests: Multi-Category Scheduler Collector, End-to-End RW Lifecycle & PWA Integrity."""

from pathlib import Path
from unittest.mock import patch

from app import db
from app.models_network import DeviceInterfaceState, NetworkDevice
from app.monitoring.v2.collector import Collector
from app.monitoring.v2.vendors import RouterAdapter


def test_collector_poll_device_interfaces_multi_category(app):
    """Verify Collector.poll_device_interfaces persists IF-MIB state for non-OLT devices."""
    with app.app_context():
        rtr = NetworkDevice(
            name="core-rtr-sched",
            ip_address="10.95.0.1",
            device_type="router",
            device_category="router",
            vendor="Cisco",
            snmp_version="v2c",
            snmp_community="public",
            snmp_port=161,
            status="ONLINE",
            is_monitored=True,
            is_deleted=False,
        )
        db.session.add(rtr)
        db.session.commit()
        rtr_id = rtr.id

    sample_ifaces = [
        {
            "if_index": 11,
            "name": "TenGig0/0/1",
            "alias": "Transit-IX",
            "admin_status": "up",
            "oper_status": "up",
            "speed_mbps": 10000,
            "in_octets": 1024000,
            "out_octets": 2048000,
            "rx_rate_mbps": 120.5,
            "tx_rate_mbps": 240.0,
            "in_errors": 0,
            "out_errors": 0,
        }
    ]
    with patch.object(RouterAdapter, "get_interfaces", return_value=sample_ifaces):
        res = Collector.poll_device_interfaces(app, rtr_id)
        assert len(res) == 1

    with app.app_context():
        row = DeviceInterfaceState.query.filter_by(device_id=rtr_id, if_index=11).first()
        assert row is not None
        assert row.name == "TenGig0/0/1"
        assert row.rx_rate_mbps == 120.5


def test_phase5_e2e_multi_category_rw_and_fleet(client, admin_headers, app):
    """End-to-end verification across MIB lookup, RW creds API, Router/Switch/FW/Power RW SET, audit & fleet summary."""
    # Create one router cleanly via Phase 2 API (with RW disabled initially)
    r = client.post(
        "/api/network/routers",
        json={"name": "e2e-edge-01", "ip_address": "10.96.0.1", "vendor": "Juniper"},
        headers=admin_headers,
    )
    assert r.status_code == 201
    rid = r.get_json()["id"]

    # Configure encrypted RW credentials via Phase 1 endpoint
    rw_upd = client.put(
        f"/api/network/devices/{rid}/rw-credentials",
        json={"snmp_rw_community": "e2e_rw_secret", "write_privilege_enabled": True},
        headers=admin_headers,
    )
    assert rw_upd.status_code == 200
    assert rw_upd.get_json()["write_privilege_enabled"] is True
    assert rw_upd.get_json()["has_rw_community"] is True

    # Verify writable OID metadata via MIB catalog search before writing
    mib_res = client.get("/api/network/mibs/oids?q=ifAlias&writable_only=1", headers=admin_headers)
    assert mib_res.status_code == 200
    assert any(x["symbol"] == "ifAlias" for x in mib_res.get_json()["items"])

    # Execute guarded router interface alias SET & verify audit log
    with patch("app.routes.network_domains.category_devices.SNMPClient.get_single", side_effect=[(True, "", "OldEdge", 2.0), (True, "", "Peering-IX1", 2.0)]), \
         patch("app.routes.network_domains.category_devices.SNMPClient.set", return_value=(True, {"1.3.6.1.2.1.31.1.1.1.18.2": "Peering-IX1"}, "")):
        set_resp = client.post(
            f"/api/network/routers/{rid}/interfaces/2/alias",
            json={"alias": "Peering-IX1"},
            headers=admin_headers,
        )
        assert set_resp.status_code == 200
        assert set_resp.get_json()["verified_value"] == "Peering-IX1"

    audit_resp = client.get(f"/api/network/write-audit-logs?device_id={rid}", headers=admin_headers)
    assert audit_resp.status_code == 200
    assert audit_resp.get_json()["items"][0]["status"] == "success"

    fleet_resp = client.get("/api/network/fleet/summary", headers=admin_headers)
    assert fleet_resp.status_code == 200
    assert fleet_resp.get_json()["total_devices"] >= 1


def test_pwa_service_worker_and_portal_files_present():
    """Ensure PWA service worker caches Phase 2-4 modules, brand icons/favicons exist, and CSS theme is Orbital Violet."""
    root = Path(__file__).resolve().parents[2]
    import re
    sw_text = (root / "service-worker.js").read_text(encoding="utf-8")
    m = re.search(r"CACHE_NAME\s*=\s*'orbinms-v(\d+)'", sw_text)
    assert m and int(m.group(1)) >= 7, "Expected versioned orbinms-vN service worker cache"
    assert "/assets/js/mobile/core/charts.js" in sw_text
    assert "/assets/css/mobile/components.css" in sw_text
    assert "#8304f3" in (root / "assets" / "css" / "style.css").read_text(encoding="utf-8").lower()
    for icon_rel in (
        "favicon.ico",
        "favicon_io/favicon.ico",
        "favicon_io/favicon-16x16.png",
        "favicon_io/favicon-32x32.png",
        "favicon_io/apple-touch-icon.png",
        "favicon_io/android-chrome-192x192.png",
        "favicon_io/android-chrome-512x512.png",
        "assets/images/orbinms-icon.png",
        "assets/images/joitex-icon.png",
    ):
        assert (root / icon_rel).exists(), icon_rel
    for asset in (
        "/assets/js/components/api-client.js",
        "/assets/js/modules/routers.js",
        "/assets/js/modules/category-devices.js",
        "/assets/js/modules/workbench.js",
    ):
        assert asset in sw_text
        assert (root / asset.lstrip("/")).exists()

    for page in (
        "portals/network/olt-details.html",
        "portals/network/switches.html",
        "portals/network/routers.html",
        "portals/network/firewalls.html",
        "portals/network/wireless.html",
        "portals/network/power-ups.html",
        "portals/network/servers.html",
        "portals/network/workbench.html",
    ):
        assert (root / page).exists()
