"""Tests for Option A navigation summary API (/api/network/nav-summary)."""

from app import db
from app.models_network import LeasedLine, NetworkDevice, OLTAlarm
from app.modules.auto_discovery.models import DiscoveredDevice


def test_nav_summary_counts_and_buckets(app, client, admin_headers):
    with app.app_context():
        olt = NetworkDevice(
            name="Nav Test OLT",
            ip_address="10.99.1.1",
            device_type="gpon_olt",
            device_category="olt",
            status="OFFLINE",
            is_deleted=False,
        )
        sw = NetworkDevice(
            name="Nav Test Switch",
            ip_address="10.99.1.2",
            device_type="switch",
            device_category="switch",
            status="ONLINE",
            is_deleted=False,
        )
        ccr = NetworkDevice(
            name="Nav Test CCR",
            ip_address="10.99.1.3",
            device_type="mikrotik_ccr",
            device_category="router",
            status="OFFLINE",
            is_deleted=False,
        )
        svc = NetworkDevice(
            name="Nav Test DNS",
            ip_address="1.1.1.1",
            device_type="service",
            status="OFFLINE",
            is_deleted=False,
        )
        db.session.add_all([olt, sw, ccr, svc])
        db.session.flush()

        db.session.add(
            OLTAlarm(
                olt_id=olt.id,
                alarm_type="OLT_OFFLINE",
                severity="critical",
                source="System",
                message="OLT unreachable",
                is_resolved=False,
                is_acknowledged=False,
            )
        )
        db.session.add(
            OLTAlarm(
                olt_id=olt.id,
                alarm_type="HIGH_CPU",
                severity="warning",
                source="System",
                message="High CPU",
                is_resolved=False,
                is_acknowledged=True,
            )
        )
        db.session.add(
            LeasedLine(
                name="Nav Test LL",
                circuit_id="LL-NAV-001",
                customer_name="Acme",
                endpoint_a="POP-A",
                endpoint_b="HQ-B",
                ip_address="10.99.2.1",
                status="OFFLINE",
                is_deleted=False,
            )
        )
        db.session.add(
            DiscoveredDevice(
                ip_address="10.99.3.10",
                import_status="NEW",
                ignored=False,
                is_deleted=False,
            )
        )
        db.session.add(
            DiscoveredDevice(
                ip_address="10.99.3.11",
                import_status="IMPORTED",
                ignored=False,
                is_deleted=False,
            )
        )
        db.session.commit()

    resp = client.get("/api/network/nav-summary", headers=admin_headers)
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["success"] is True
    assert data["alerts"]["active"] >= 2
    assert data["alerts"]["critical"] >= 1
    assert data["alerts"]["warning"] >= 1
    assert data["alerts"]["unacked"] >= 1
    assert data["offline_by_page"]["olt-details.html"] >= 1
    assert data["offline_by_page"]["mikrotik-ccr.html"] >= 1
    assert data["offline_by_page"]["leased-lines.html"] >= 1
    assert data["offline_by_page"]["services.html"] >= 1
    assert data["total_by_page"]["switches.html"] >= 1
    assert data["discovery"]["pending"] >= 1
    assert data["discovery"]["total"] >= 2
    assert "monitor" in data and "status" in data["monitor"]
