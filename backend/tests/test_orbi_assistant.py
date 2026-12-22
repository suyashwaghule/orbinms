"""Tests for Orbi predefined assistant NLU, diagnostics, tenant isolation, and routes."""

from datetime import datetime, timedelta
from unittest.mock import patch
import bcrypt

from app import db
from app.models import User
from app.models_network import (
    DeviceInterfaceState,
    DeviceMetricHistory,
    DeviceWriteAuditLog,
    IPAllocation,
    IPPool,
    LeasedLine,
    NetworkDevice,
    OLTAlarm,
    OLTOnu,
    OLTPonPort,
    ONUDowntimeLog,
    ONUOpticalMetric,
    OrbiInteractionLog,
    SyntheticProbe,
)
from app.modules.auto_discovery.models import DiscoveryJob, DiscoveredDevice
from app.modules.orbi_assistant.analytics import compute_optical_drift_slope, compute_series_stats
from app.modules.orbi_assistant.intent_engine import parse_query
from app.modules.orbi_assistant.llm_router import sanitize_for_external_llm


def test_parse_query_extracts_entities_and_intents():
    q1 = parse_query("Why is ONU HWTC1234ABCD dropping Rx power -29 dBm in last 48h?")
    assert "HWTC1234ABCD" in q1["entities"]["onu_serials"]
    assert q1["entities"]["window_hours"] == 48
    assert q1["intent"] in ("root_cause", "optical_diag")

    q2 = parse_query("Lookup OID 1.3.6.1.2.1.1.5")
    assert q2["intent"] == "mib_lookup"
    assert q2["entities"]["oids"] == ["1.3.6.1.2.1.1.5"]

    q3 = parse_query("How do I configure SNMP on Huawei MA5800 OLT?")
    assert q3["intent"] == "setup_guide"
    assert q3["entities"]["vendor"] == "huawei"
    assert q3["entities"]["category"] == "olt"


def test_orbi_routes_require_auth_and_validate_empty(client, admin_headers):
    unauth = client.post("/api/network/orbi/ask", json={"message": "hello"})
    assert unauth.status_code == 401

    empty = client.post("/api/network/orbi/ask", headers=admin_headers, json={"message": "   "})
    assert empty.status_code == 400


def test_orbi_live_device_optical_rca_setup_and_mib(app, client, admin_headers):
    with app.app_context():
        olt = NetworkDevice(
            name="OLT-CORE-01",
            vendor="SyROtech",
            ip_address="10.10.20.1",
            device_type="olt",
            device_category="olt",
            status="DEGRADED",
            cpu_usage=82.5,
            memory_usage=64.0,
            temperature=58.0,
            last_response_time_ms=14.2,
            total_pon_ports=8,
            total_onus=12,
            online_onus=9,
            los_onus=3,
        )
        db.session.add(olt)
        db.session.flush()

        pon = OLTPonPort(olt_id=olt.id, slot_id=0, port_id=1, name="GPON 0/1/1")
        db.session.add(pon)
        db.session.flush()

        for idx in range(1, 4):
            onu = OLTOnu(
                olt_id=olt.id,
                pon_port_id=pon.id,
                onu_index=idx,
                serial_number=f"SYRO0000000{idx}",
                status="LOS",
                offline_reason="LOS",
                rx_power_dbm=-29.4,
                tx_power_dbm=2.1,
                bias_current=48.5,
            )
            db.session.add(onu)
            db.session.flush()
            db.session.add(
                ONUOpticalMetric(
                    onu_id=onu.id,
                    olt_id=olt.id,
                    rx_power_dbm=-26.0,
                    tx_power_dbm=2.1,
                    created_at=datetime.utcnow(),
                )
            )
            db.session.add(
                ONUOpticalMetric(
                    onu_id=onu.id,
                    olt_id=olt.id,
                    rx_power_dbm=-29.4,
                    tx_power_dbm=2.1,
                    created_at=datetime.utcnow(),
                )
            )

        db.session.add(
            DeviceInterfaceState(
                device_id=olt.id,
                if_index=1,
                name="uplink-10G",
                oper_status="up",
                in_errors=18,
                in_discards=4,
            )
        )
        db.session.add(
            OLTAlarm(
                olt_id=olt.id,
                alarm_type="PON_LOS_BURST",
                severity="critical",
                source="GPON 0/1/1",
                message="Multiple ONUs lost optical signal",
                is_resolved=False,
            )
        )
        db.session.add(
            IPPool(
                name="Customer-CGNAT",
                cidr="100.64.0.0/22",
                total_ips=1024,
                used_ips=900,
            )
        )
        db.session.commit()
        olt_id = olt.id

    # 1. Context summary for OLT page
    ctx_resp = client.post(
        "/api/network/orbi/context-summary",
        headers=admin_headers,
        json={"context": {"page": "olt-details", "olt_id": olt_id}},
    )
    assert ctx_resp.status_code == 200
    ctx_data = ctx_resp.get_json()
    assert ctx_data["success"] is True
    assert ctx_data["state"] == "warning"
    assert "OLT-CORE-01" in ctx_data["banner"]

    # 2. Device health check
    health_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Check health of OLT-CORE-01", "context": {"page": "olt-details"}},
    )
    assert health_resp.status_code == 200
    h_data = health_resp.get_json()
    assert h_data["intent"] == "device_health"
    assert "82.5%" in h_data["reply"]
    assert "uplink-10G" in h_data["reply"]

    # 3. Root cause analysis on ONU with 3 peer ONUs down on same PON
    rca_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Why is SYRO00000001 offline?"},
    )
    assert rca_resp.status_code == 200
    r_data = rca_resp.get_json()
    assert r_data["intent"] == "root_cause"
    assert "3 ONUs on the same PON port" in r_data["reply"]

    # 4. Optical diagnostics
    opt_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Diagnose optical signal for SYRO00000001"},
    )
    assert opt_resp.status_code == 200
    o_data = opt_resp.get_json()
    assert o_data["intent"] == "optical_diag"
    assert "-29.4 dBm" in o_data["reply"]

    # 5. Setup guide CLI generation
    setup_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "How do I configure Huawei OLT?"},
    )
    assert setup_resp.status_code == 200
    s_data = setup_resp.get_json()
    assert s_data["intent"] == "setup_guide"
    assert any(c.get("type") == "cli" for c in s_data["cards"])

    # 6. MIB lookup
    mib_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "What is OID 1.3.6.1.2.1.1.5?"},
    )
    assert mib_resp.status_code == 200
    m_data = mib_resp.get_json()
    assert m_data["intent"] == "mib_lookup"
    assert "sysName" in m_data["reply"]

    # 7. IPAM summary
    ipam_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show IPAM pool usage"},
    )
    assert ipam_resp.status_code == 200
    i_data = ipam_resp.get_json()
    assert i_data["intent"] == "ipam_services"
    assert "Customer-CGNAT" in i_data["reply"]
    assert "88%" in i_data["reply"]


def test_orbi_enforces_tenant_isolation(app, client):
    with app.app_context():
        user_a = User(
            name="Tenant A User",
            email="tenanta_orbi@example.com",
            password_hash=bcrypt.hashpw(b"SecretPass123!", bcrypt.gensalt()).decode("utf-8"),
            role="operator",
            tenant_id="tenant-a",
            is_active=True,
        )
        db.session.add(user_a)

        dev_b = NetworkDevice(
            name="SECRET-TENANT-B-OLT",
            vendor="ZTE",
            ip_address="10.99.99.10",
            device_type="olt",
            device_category="olt",
            tenant_id="tenant-b",
            status="OFFLINE",
        )
        db.session.add(dev_b)
        db.session.commit()
        dev_b_id = dev_b.id

    login_resp = client.post(
        "/api/auth/login",
        json={"email": "tenanta_orbi@example.com", "password": "SecretPass123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.get_json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/network/orbi/ask",
        headers=headers,
        json={"message": "Check health of SECRET-TENANT-B-OLT", "context": {"olt_id": dev_b_id}},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert "resolved_device" not in data
    assert "SECRET-TENANT-B-OLT" not in data["reply"]


def test_phase2_rolling_baselines_and_optical_drift_slope(app, client, admin_headers):
    stats = compute_series_stats([20.0, 21.0, 19.5, 22.0, 20.5, 21.5, 20.0], current=92.0)
    assert stats["is_anomaly"] is True
    assert stats["direction"] == "high"
    assert stats["z_score"] > 5.0

    with app.app_context():
        sw = NetworkDevice(
            name="SW-DIST-02",
            vendor="Cisco",
            ip_address="10.20.30.2",
            device_type="switch",
            device_category="switch",
            status="ONLINE",
            cpu_usage=91.0,
            memory_usage=45.0,
            last_response_time_ms=8.0,
        )
        db.session.add(sw)
        db.session.flush()

        now = datetime.utcnow()
        for idx, val in enumerate([22.0, 23.0, 21.5, 24.0, 22.5, 21.0, 23.5, 22.0]):
            db.session.add(
                DeviceMetricHistory(
                    device_id=sw.id,
                    metric_type="cpu",
                    value=val,
                    created_at=now - timedelta(hours=idx + 1),
                )
            )

        olt = NetworkDevice(
            name="OLT-DRIFT-01",
            vendor="SyROtech",
            ip_address="10.20.30.10",
            device_type="olt",
            device_category="olt",
            status="ONLINE",
        )
        db.session.add(olt)
        db.session.flush()

        onu = OLTOnu(
            olt_id=olt.id,
            onu_index=1,
            serial_number="HWTC99887766",
            status="ONLINE",
            rx_power_dbm=-23.0,
            tx_power_dbm=2.0,
        )
        db.session.add(onu)
        db.session.flush()

        # Simulate -0.5 dB/day gradual optical drift over 4 days (-21.0 -> -23.0 dBm)
        for day_offset, rx_val in [(4, -21.0), (3, -21.5), (2, -22.0), (1, -22.5), (0, -23.0)]:
            db.session.add(
                ONUOpticalMetric(
                    onu_id=onu.id,
                    olt_id=olt.id,
                    rx_power_dbm=rx_val,
                    created_at=now - timedelta(days=day_offset),
                )
            )
        db.session.commit()

        drift = compute_optical_drift_slope(onu, days=7)
        assert drift["trend_class"] == "GRADUAL_DRIFT"
        assert drift["slope_db_per_day"] == -0.5
        assert drift["projected_days_to_critical"] == 10.0

    # Verify 7d baseline anomaly surfaces in device_health API
    h_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Check health of SW-DIST-02"},
    )
    assert h_resp.status_code == 200
    h_data = h_resp.get_json()
    assert "sigma" in h_data["reply"]
    assert any("Statistical" in (c.get("title") or "") for c in h_data["cards"])

    # Verify optical drift slope surfaces in optical_diag API
    o_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Diagnose optical signal for HWTC99887766"},
    )
    assert o_resp.status_code == 200
    o_data = o_resp.get_json()
    assert "-0.5 dB/day" in o_data["reply"]
    assert "10.0d" in o_data["reply"]


def test_phase2_stateful_troubleshooting_playbooks_api(app, client, admin_headers):
    with app.app_context():
        rtr = NetworkDevice(
            name="RTR-EDGE-09",
            vendor="MikroTik",
            ip_address="10.88.0.9",
            device_type="router",
            device_category="router",
            status="SNMP_UNAVAILABLE",
        )
        db.session.add(rtr)
        db.session.commit()
        rtr_id = rtr.id

    ctx = {"page": "routers", "device_id": rtr_id}

    # Step 1: start SNMP unreachable wizard
    s1 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Troubleshoot SNMP unreachable", "context": ctx},
    ).get_json()
    assert s1["intent"] == "playbook"
    assert s1["playbook_state"]["playbook_id"] == "snmp_unreachable"
    assert s1["playbook_state"]["step"] == "ping_check"

    # Step 2: Ping works, SNMP fails
    s2 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Ping works, SNMP fails", "context": ctx, "session_state": s1["playbook_state"]},
    ).get_json()
    assert s2["playbook_state"]["step"] == "cred_check"

    # Step 3: Credentials match
    s3 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Credentials match, still failing", "context": ctx, "session_state": s2["playbook_state"]},
    ).get_json()
    assert s3["playbook_state"]["step"] == "acl_check"
    assert any(c.get("type") == "cli" for c in s3["cards"])

    # Step 4: Timeout -> final ACL steps card and playbook closes
    s4 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Timeout (No Response)", "context": ctx, "session_state": s3["playbook_state"]},
    ).get_json()
    assert s4["playbook_state"] is None
    assert any(c.get("type") == "steps" for c in s4["cards"])

    # Exit command exits any active playbook cleanly
    p1 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Run PON LOS triage", "context": ctx},
    ).get_json()
    assert p1["playbook_state"]["playbook_id"] == "pon_mass_los"

    p_exit = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Exit playbook", "context": ctx, "session_state": p1["playbook_state"]},
    ).get_json()
    assert p_exit["playbook_state"] is None
    assert "Exited troubleshooting playbook" in p_exit["reply"]


def test_phase3_ipam_overlap_duplicate_and_free_ip_advisor(app, client, admin_headers):
    with app.app_context():
        p1 = IPPool(name="POP-LAN-A", cidr="10.50.0.0/24", gateway="10.50.0.1", total_ips=254, used_ips=220)
        p2 = IPPool(name="POP-LAN-OVERLAP", cidr="10.50.0.128/25", gateway="10.50.0.129", total_ips=126, used_ips=10)
        db.session.add_all([p1, p2])
        db.session.flush()

        db.session.add_all([
            IPAllocation(pool_id=p1.id, ip_address="10.50.0.2", status="active"),
            IPAllocation(pool_id=p1.id, ip_address="10.50.0.10", status="active"),
            IPAllocation(pool_id=p1.id, ip_address="10.50.0.10", status="active"),
        ])
        db.session.commit()

    resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Audit IPAM pools and suggest free IPs", "context": {"page": "ip-management"}},
    ).get_json()
    assert resp["intent"] == "ipam_services"
    assert resp["state"] == "critical"
    assert "overlapping CIDR" in resp["reply"]
    assert "duplicate active IP" in resp["reply"]
    assert "10.50.0.3" in resp["reply"]

    ctx_resp = client.post(
        "/api/network/orbi/context-summary",
        headers=admin_headers,
        json={"context": {"page": "ip-management"}},
    ).get_json()
    assert ctx_resp["state"] == "critical"


def test_phase3_auto_discovery_and_services_advisors(app, client, admin_headers):
    with app.app_context():
        job = DiscoveryJob(
            name="Core Scan",
            targets_json='["10.60.0.0/24"]',
            status="COMPLETED",
            total_ips=254,
            active_hosts=10,
            snmp_responsive=7,
        )
        db.session.add(job)
        db.session.flush()

        db.session.add(
            DiscoveredDevice(
                last_job_id=job.id,
                ip_address="10.60.0.44",
                hostname="missed-sw-44",
                snmp_status="AUTH_FAILED",
                availability="ONLINE",
                import_status="NEW",
            )
        )
        db.session.add(
            LeasedLine(
                name="MPLS-HQ-1",
                circuit_id="LL-1001",
                provider="Tata",
                customer_name="Acme Corp",
                endpoint_a="POP-1",
                endpoint_b="HQ",
                ip_address="198.51.100.2",
                status="OFFLINE",
            )
        )
        db.session.add(
            SyntheticProbe(
                name="Portal TLS Check",
                probe_type="tls",
                target="https://orbi.example.com",
                last_status="WARNING",
                tls_days_remaining=4,
                tls_warn_days=14,
            )
        )
        db.session.commit()

    disc_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Why did discovery miss my device?", "context": {"page": "auto-discovery"}},
    ).get_json()
    assert disc_resp["intent"] == "discovery_diag"
    assert disc_resp["state"] == "warning"
    assert "failed SNMP probing" in disc_resp["reply"]

    svc_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Check synthetic probes and leased lines", "context": {"page": "services"}},
    ).get_json()
    assert svc_resp["intent"] == "ipam_services"
    assert svc_resp["state"] == "critical"
    assert "MPLS-HQ-1" in svc_resp["reply"]
    assert "Portal TLS Check" in svc_resp["reply"]

    ctx_svc = client.post(
        "/api/network/orbi/context-summary",
        headers=admin_headers,
        json={"context": {"page": "services"}},
    ).get_json()
    assert ctx_svc["state"] == "critical"


def test_phase4_guarded_actions_confirmation_rbac_and_audit(app, client, admin_headers):
    with app.app_context():
        ro_user = User(
            name="Read Only Viewer",
            email="viewer_orbi@example.com",
            password_hash=bcrypt.hashpw(b"ReadOnly123!", bcrypt.gensalt()).decode("utf-8"),
            role="viewer",
            permissions=["network:read"],
            is_active=True,
        )
        db.session.add(ro_user)

        olt = NetworkDevice(
            name="OLT-GUARDED-01",
            vendor="SyROtech",
            ip_address="10.77.0.1",
            device_type="olt",
            device_category="olt",
            status="ONLINE",
            write_privilege_enabled=False,
        )
        db.session.add(olt)
        db.session.flush()

        onu = OLTOnu(
            olt_id=olt.id,
            onu_index=1,
            serial_number="SYRO11223344",
            status="ONLINE",
        )
        db.session.add(onu)
        db.session.commit()
        olt_id = olt.id
        onu_id = onu.id

    viewer_token = client.post(
        "/api/auth/login",
        json={"email": "viewer_orbi@example.com", "password": "ReadOnly123!"},
    ).get_json()["access_token"]
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}

    # 1. Must reject unconfirmed execution
    unconf = client.post(
        "/api/network/orbi/actions/execute",
        headers=admin_headers,
        json={"action_id": "test_connectivity", "device_id": olt_id, "confirmed": False},
    )
    assert unconf.status_code == 400

    # 2. Read-only user can run test_connectivity, but blocked on config_backup & onu_reboot
    with patch(
        "app.modules.orbi_assistant.actions.SNMPClient.test_full_connectivity",
        return_value={"icmp_alive": True, "snmp_online": True, "icmp_latency_ms": 4.2, "snmp_latency_ms": 9.5, "summary_status": "ONLINE"},
    ):
        ok_probe = client.post(
            "/api/network/orbi/actions/execute",
            headers=viewer_headers,
            json={"action_id": "test_connectivity", "device_id": olt_id, "confirmed": True},
        )
        assert ok_probe.status_code == 200
        assert ok_probe.get_json()["state"] == "healthy"

    blocked_bak = client.post(
        "/api/network/orbi/actions/execute",
        headers=viewer_headers,
        json={"action_id": "config_backup", "device_id": olt_id, "confirmed": True},
    )
    assert blocked_bak.status_code == 403

    # 3. Admin blocked when write_privilege_enabled=False, and blocked attempt is audited
    blocked_reboot = client.post(
        "/api/network/orbi/actions/execute",
        headers=admin_headers,
        json={"action_id": "onu_reboot", "device_id": olt_id, "onu_id": onu_id, "confirmed": True},
    )
    assert blocked_reboot.status_code == 403

    with app.app_context():
        blocked_log = DeviceWriteAuditLog.query.filter_by(device_id=olt_id, operation="orbi_onu_reboot", status="blocked").first()
        assert blocked_log is not None

        # Enable guarded write privilege and test success audit
        olt_row = db.session.get(NetworkDevice, olt_id)
        olt_row.write_privilege_enabled = True
        db.session.commit()

    with patch(
        "app.monitoring.v2.vendors.SyrotechAdapter.reboot_onu",
        return_value={"success": True, "message": "Reboot sent to SYRO11223344"},
    ):
        ok_reboot = client.post(
            "/api/network/orbi/actions/execute",
            headers=admin_headers,
            json={"action_id": "onu_reboot", "device_id": olt_id, "onu_id": onu_id, "confirmed": True},
        )
        assert ok_reboot.status_code == 200
        assert "Reboot sent" in ok_reboot.get_json()["reply"]

    with patch(
        "app.modules.orbi_assistant.actions.ConfigBackupManager.capture_and_store",
        return_value={"success": True, "snapshot_id": 77},
    ):
        ok_bak = client.post(
            "/api/network/orbi/actions/execute",
            headers=admin_headers,
            json={"action_id": "config_backup", "device_id": olt_id, "confirmed": True},
        )
        assert ok_bak.status_code == 200

    with app.app_context():
        assert DeviceWriteAuditLog.query.filter_by(device_id=olt_id, operation="orbi_onu_reboot", status="success").count() == 1
        assert DeviceWriteAuditLog.query.filter_by(device_id=olt_id, operation="orbi_config_backup", status="success").count() == 1


def test_phase4_interaction_logging_and_feedback_stats(app, client, admin_headers):
    r1 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show fleet overview", "context": {"page": "dashboard"}},
    ).get_json()
    iid1 = r1["interaction_id"]
    assert isinstance(iid1, int)

    r2 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "What is OID 1.3.6.1.2.1.1.5?", "context": {"page": "olt-details"}},
    ).get_json()
    iid2 = r2["interaction_id"]

    fb1 = client.post(
        "/api/network/orbi/feedback",
        headers=admin_headers,
        json={"interaction_id": iid1, "feedback": "helpful"},
    )
    assert fb1.status_code == 200
    assert fb1.get_json()["item"]["resolved_by_orbi"] is True

    fb2 = client.post(
        "/api/network/orbi/feedback",
        headers=admin_headers,
        json={"interaction_id": iid2, "feedback": "not_helpful", "actual_root_cause": "Wanted interface OID"},
    )
    assert fb2.status_code == 200
    assert fb2.get_json()["item"]["actual_root_cause"] == "Wanted interface OID"

    stats = client.get("/api/network/orbi/feedback/stats", headers=admin_headers).get_json()
    assert stats["total_interactions"] == 2
    assert stats["helpful_count"] == 1
    assert stats["not_helpful_count"] == 1
    assert stats["helpfulness_pct"] == 50.0

    with app.app_context():
        assert OrbiInteractionLog.query.count() == 2


def test_phase5_ml_isolation_forest_and_onu_failure_risk(app, client, admin_headers):
    with app.app_context():
        olt = NetworkDevice(
            name="OLT-ML-01",
            vendor="SyROtech",
            ip_address="10.44.0.1",
            device_type="olt",
            device_category="olt",
            status="ONLINE",
            cpu_usage=95.0,
            memory_usage=88.0,
            temperature=74.0,
            last_response_time_ms=85.0,
        )
        db.session.add(olt)
        db.session.flush()

        now = datetime.utcnow()
        # 14 normal telemetry samples vs current high-stress spike -> IsolationForest anomaly
        for idx in range(14):
            ts = now - timedelta(hours=idx + 1)
            for mtype, val in [("cpu", 18.0 + (idx % 3)), ("memory", 35.0 + (idx % 2)), ("temperature", 42.0), ("latency", 6.0)]:
                db.session.add(DeviceMetricHistory(device_id=olt.id, metric_type=mtype, value=val, created_at=ts))

        # Seed 12 ONUs (mix of healthy and failing) so LogisticRegression & risk scoring run
        for i in range(1, 13):
            bad = i <= 4
            onu = OLTOnu(
                olt_id=olt.id,
                onu_index=i,
                serial_number=f"ZTEG000000{i:02d}",
                status="LOS" if bad else "ONLINE",
                rx_power_dbm=-28.5 if bad else -18.5,
                bias_current=52.0 if bad else 14.0,
                temperature=68.0 if bad else 41.0,
            )
            db.session.add(onu)
            db.session.flush()
            if bad:
                for d in range(2):
                    db.session.add(
                        ONUDowntimeLog(
                            onu_id=onu.id,
                            olt_id=olt.id,
                            serial_number=onu.serial_number,
                            started_at=now - timedelta(days=d + 1),
                            cause="LOS",
                            status="resolved",
                        )
                    )
        db.session.commit()

    # Retrain via admin endpoint
    retrain = client.post("/api/network/orbi/ml/retrain", headers=admin_headers)
    assert retrain.status_code == 200
    summary = retrain.get_json()["summary"]
    assert summary["devices_scanned"] == 1
    assert summary["anomalous_devices_count"] == 1
    assert summary["onus_scanned"] == 12
    assert summary["high_risk_onus_count"] >= 4
    assert summary["onu_logreg_trained"] is True

    # Verify ML card & narrative appear in device_health
    h_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Check health of OLT-ML-01"},
    ).get_json()
    assert "ML" in h_resp["reply"]
    assert h_resp["ai_provider"] == "deterministic"

    # Verify ML Failure Risk appears in optical_diag
    o_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Diagnose optical signal for ZTEG00000001"},
    ).get_json()
    assert "ML failure risk" in o_resp["reply"]


def test_phase5_llm_router_sanitization_config_and_fallback(app, client, admin_headers):
    clean = sanitize_for_external_llm("snmp-server community super_secret ro Bearer abc.def.ghi password=topsecret")
    assert "super_secret" not in clean
    assert "abc.def.ghi" not in clean
    assert "topsecret" not in clean

    # Invalid mode rejected
    bad_cfg = client.put(
        "/api/network/orbi/ai-config",
        headers=admin_headers,
        json={"mode": "invalid_provider"},
    )
    assert bad_cfg.status_code == 400

    # Save encrypted openai_compatible config; GET masks API key
    put_cfg = client.put(
        "/api/network/orbi/ai-config",
        headers=admin_headers,
        json={
            "mode": "openai_compatible",
            "endpoint": "http://127.0.0.1:11434/v1/chat/completions",
            "model": "qwen2.5:3b",
            "api_key": "sk-test-12345",
        },
    )
    assert put_cfg.status_code == 200
    cfg_json = put_cfg.get_json()
    assert cfg_json["mode"] == "openai_compatible"
    assert cfg_json["has_api_key"] is True
    assert "api_key" not in cfg_json

    get_cfg = client.get("/api/network/orbi/ai-config", headers=admin_headers).get_json()
    assert get_cfg["has_api_key"] is True
    assert "api_key" not in get_cfg

    tools_resp = client.get("/api/network/orbi/ai-tools", headers=admin_headers).get_json()
    assert len(tools_resp["tools"]) >= 5

    # Mocked LLM synthesis works
    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "Synthesized Orbi answer: fleet is healthy."}}]}

    with patch("app.modules.orbi_assistant.llm_router.requests.post", return_value=_FakeResp()):
        llm_ok = client.post(
            "/api/network/orbi/ask",
            headers=admin_headers,
            json={"message": "Show fleet overview"},
        ).get_json()
        assert llm_ok["ai_provider"] == "openai_compatible"
        assert "Synthesized Orbi answer" in llm_ok["reply"]

    # If LLM endpoint fails/offline, seamlessly falls back to deterministic reply
    with patch("app.modules.orbi_assistant.llm_router.requests.post", side_effect=RuntimeError("offline")):
        llm_fb = client.post(
            "/api/network/orbi/ask",
            headers=admin_headers,
            json={"message": "Show fleet overview"},
        ).get_json()
        assert llm_fb["ai_provider"] == "deterministic_fallback"
        assert llm_fb["success"] is True


def test_keyword_mib_search_and_nullable_fields(app, client, admin_headers):
    # Ensure keyword MIB search unwraps mib_catalog.search_oids dict cleanly without 500
    for query in ("Search optical rx OIDs", "search ifAdminStatus mib"):
        resp = client.post(
            "/api/network/orbi/ask",
            headers=admin_headers,
            json={"message": query, "context": {"page": "olt-details"}},
        )
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["success"] is True
        assert body["intent"] == "mib_lookup"

    # Vendor name "SyROtech" must not be misclassified as an ONU serial in setup queries
    setup_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "How do I add a SyROtech / Huawei OLT?", "context": {"page": "olt-details"}},
    )
    assert setup_resp.status_code == 200
    assert setup_resp.get_json()["intent"] == "setup_guide"


def test_orbi_mobile_contract_and_legacy_aliases(app, client, admin_headers):
    # Canonical mobile payload: message + client=mobile + context.screen
    r1 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={
            "message": "Show fleet overview",
            "client": "mobile",
            "context": {"screen": "orbi_assistant"},
        },
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["success"] is True
    assert d1["client"] == "mobile"
    assert d1["interaction_id"] is not None

    # Legacy alias: question
    r2 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"question": "Show fleet overview"},
    )
    assert r2.status_code == 200
    assert r2.get_json()["success"] is True

    # Legacy alias: query
    r3 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"query": "Show fleet overview"},
    )
    assert r3.status_code == 200
    assert r3.get_json()["success"] is True

    # Canonical feedback payload
    fb1 = client.post(
        "/api/network/orbi/feedback",
        headers=admin_headers,
        json={"interaction_id": d1["interaction_id"], "feedback": "helpful"},
    )
    assert fb1.status_code == 200
    assert fb1.get_json()["item"]["feedback"] == "helpful"

    # Legacy mobile boolean feedback payload
    fb2 = client.post(
        "/api/network/orbi/feedback",
        headers=admin_headers,
        json={"interaction_id": r2.get_json()["interaction_id"], "helpful": False},
    )
    assert fb2.status_code == 200
    assert fb2.get_json()["item"]["feedback"] == "not_helpful"

    # Legacy numeric rating feedback payload
    fb3 = client.post(
        "/api/network/orbi/feedback",
        headers=admin_headers,
        json={"interaction_id": r3.get_json()["interaction_id"], "rating": 1},
    )
    assert fb3.status_code == 200
    assert fb3.get_json()["item"]["feedback"] == "helpful"

    # GET context-summary accepts screen param
    cs = client.get(
        "/api/network/orbi/context-summary?screen=olt-details&client=mobile",
        headers=admin_headers,
    )
    assert cs.status_code == 200
    assert cs.get_json()["success"] is True


def test_phase1_time_parser_minute_and_clock_ranges():
    from app.modules.orbi_assistant.time_parser import parse_time_window, serialize_time_window

    fixed_now = datetime(2026, 12, 22, 10, 0, 0)  # 15:30 IST

    tw_rel = parse_time_window("Show CPU in the last 15 minutes", tz_name="Asia/Kolkata", now_utc=fixed_now)
    assert tw_rel["is_explicit"] is True
    assert tw_rel["window_minutes"] == 15
    assert tw_rel["granularity"] == "minute"

    tw_rng = parse_time_window("What happened between 14:10 and 14:40?", tz_name="Asia/Kolkata", now_utc=fixed_now)
    assert tw_rng["is_explicit"] is True
    assert 30 <= tw_rng["window_minutes"] <= 31
    assert tw_rng["start_utc"].hour == 8 and tw_rng["start_utc"].minute == 40  # 14:10 IST -> 08:40 UTC

    tw_at = parse_time_window("Who flapped at 14:22?", tz_name="Asia/Kolkata", now_utc=fixed_now)
    assert tw_at["is_explicit"] is True
    assert tw_at["window_minutes"] == 20  # +-10m around 14:22

    # Session window reuse on follow-up
    sess = {"last_time_window": serialize_time_window(tw_rng)}
    tw_reuse = parse_time_window("Any traps in that same window?", tz_name="Asia/Kolkata", session_state=sess, now_utc=fixed_now)
    assert tw_reuse["reused_from_session"] is True
    assert tw_reuse["start_utc"] == tw_rng["start_utc"]


def test_phase1_minute_timeline_pagination_and_followup_memory(app, client, admin_headers):
    from app.models_network import OLTEvent, SNMPTrapEvent, SyslogMessage

    now_u = datetime.utcnow()
    with app.app_context():
        dev = NetworkDevice(
            name="OLT-TIMELINE-1",
            vendor="Huawei",
            ip_address="10.20.30.40",
            device_type="olt",
            device_category="olt",
            status="ONLINE",
            cpu_usage=35.0,
            last_polled_at=now_u - timedelta(seconds=20),
            last_ping_poll=now_u - timedelta(seconds=10),
        )
        db.session.add(dev)
        db.session.flush()

        # Seed 25 events to verify mobile 20-row cap + "Show next 20" continuation
        for i in range(25):
            ts = now_u - timedelta(minutes=i)
            db.session.add(
                OLTEvent(
                    olt_id=dev.id,
                    event_type="status_change",
                    severity="warning",
                    description=f"Synthetic minute event #{i}",
                    created_at=ts,
                )
            )
            db.session.add(
                DeviceMetricHistory(
                    device_id=dev.id,
                    metric_type="cpu",
                    value=30.0 + (i % 10),
                    created_at=ts,
                )
            )
        db.session.add(
            SNMPTrapEvent(
                device_id=dev.id,
                source_ip="10.20.30.40",
                trap_oid="1.3.6.1.6.3.1.1.5.3",
                trap_name="linkDown",
                severity="warning",
                summary="Community public leaked check community=mysecret",
                received_at=now_u - timedelta(minutes=3),
            )
        )
        db.session.add(
            SyslogMessage(
                device_id=dev.id,
                source_ip="10.20.30.40",
                severity=4,
                severity_label="warning",
                app_name="gpon",
                message="Password=supersecret on port 1/1",
                received_at=now_u - timedelta(minutes=2),
            )
        )
        db.session.commit()

    # Turn 1: resolve device
    t1 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Check health of OLT-TIMELINE-1", "client": "mobile"},
    )
    assert t1.status_code == 200
    d1 = t1.get_json()
    assert d1["resolved_device"]["name"] == "OLT-TIMELINE-1"
    assert "freshness" in d1
    sess = d1["session_state"]

    # Turn 2: follow-up using session_state (no device name repeated!)
    t2 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={
            "message": "Show its timeline for the last 45 minutes",
            "client": "mobile",
            "session_state": sess,
        },
    )
    assert t2.status_code == 200
    d2 = t2.get_json()
    assert d2["intent"] == "timeline"
    assert d2["data_scope"] == "on_demand_detail"
    assert d2["pagination"]["limit"] == 20
    assert d2["pagination"]["total"] >= 27
    assert d2["pagination"]["has_more"] is True
    # Secrets redacted from trap/syslog timeline items
    tl_text = str(d2["cards"])
    assert "mysecret" not in tl_text
    assert "supersecret" not in tl_text

    # Turn 3: pagination continuation "Show next 20"
    t3 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={
            "message": "Show next 20",
            "client": "mobile",
            "session_state": d2["session_state"],
        },
    )
    assert t3.status_code == 200
    d3 = t3.get_json()
    assert d3["intent"] == "timeline"
    assert d3["pagination"]["offset"] == 20
    assert d3["pagination"]["has_more"] is False

    # Turn 4: minute-by-minute telemetry table in same window
    t4 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={
            "message": "Show minute-by-minute CPU in that same window",
            "client": "mobile",
            "session_state": d2["session_state"],
        },
    )
    assert t4.status_code == 200
    d4 = t4.get_json()
    assert any(c.get("type") == "table" for c in d4["cards"])

    # Verify interaction log persisted new Phase 1 columns
    with app.app_context():
        row = db.session.get(OrbiInteractionLog, d2["interaction_id"])
        assert row is not None
        assert row.client == "mobile"
        assert row.data_scope == "on_demand_detail"
        assert row.analyzer_used == "minute_timeline"
        assert row.latency_ms is not None and row.latency_ms >= 0.0


def test_phase1_retention_pruner_covers_metrics_traps_and_syslog(app):
    from app.models_network import InterfaceMetricHistory, SNMPTrapEvent, SyslogMessage
    from app.monitoring.v2.retention import RetentionPruner

    now_u = datetime.utcnow()
    with app.app_context():
        dev = NetworkDevice(
            name="RET-TEST-DEV",
            vendor="Generic",
            ip_address="10.88.88.1",
            device_type="switch",
            status="ONLINE",
        )
        db.session.add(dev)
        db.session.flush()

        # Old (should be pruned) vs recent (should remain)
        db.session.add(DeviceMetricHistory(device_id=dev.id, metric_type="cpu", value=50.0, created_at=now_u - timedelta(days=35)))
        db.session.add(DeviceMetricHistory(device_id=dev.id, metric_type="cpu", value=51.0, created_at=now_u - timedelta(days=5)))
        db.session.add(InterfaceMetricHistory(device_id=dev.id, if_index=1, rx_rate_mbps=10.0, created_at=now_u - timedelta(days=35)))
        db.session.add(InterfaceMetricHistory(device_id=dev.id, if_index=1, rx_rate_mbps=12.0, created_at=now_u - timedelta(days=5)))
        db.session.add(SNMPTrapEvent(device_id=dev.id, source_ip="10.88.88.1", trap_oid="1.3.6.1.6.3.1.1.5.3", received_at=now_u - timedelta(days=35)))
        db.session.add(SNMPTrapEvent(device_id=dev.id, source_ip="10.88.88.1", trap_oid="1.3.6.1.6.3.1.1.5.3", received_at=now_u - timedelta(days=5)))
        db.session.add(SyslogMessage(device_id=dev.id, source_ip="10.88.88.1", message="old log", received_at=now_u - timedelta(days=18)))
        db.session.add(SyslogMessage(device_id=dev.id, source_ip="10.88.88.1", message="fresh log", received_at=now_u - timedelta(days=3)))
        db.session.commit()

    stats = RetentionPruner().prune(app)
    assert stats["device_metric_history"] >= 1
    assert stats["interface_metric_history"] >= 1
    assert stats["snmp_trap_events"] >= 1
    assert stats["syslog_messages"] >= 1

    with app.app_context():
        assert DeviceMetricHistory.query.count() == 1
        assert InterfaceMetricHistory.query.count() == 1
        assert SNMPTrapEvent.query.count() == 1
        assert SyslogMessage.query.count() == 1


def test_phase2_full_59_model_analyzers_and_mobile_on_demand_gating(app, client, admin_headers):
    from app.models import MobilePushToken, NotificationLog, NotificationRule
    from app.models_network import (
        ApiKey,
        DeviceConfigSnapshot,
        FiberJunction,
        FiberRoute,
        IPSubPool,
        MaintenanceWindow,
        NetworkIncident,
        OLTInterface,
        OLTPonMacEntry,
        PollerNode,
        SNMPTrapEvent,
        SyslogMessage,
        TopologyLink,
        WebhookIntegration,
    )
    from app.modules.auto_discovery.models import DiscoveredDevice, DiscoveryHistory, DiscoveryNeighbor

    now_u = datetime.utcnow()
    with app.app_context():
        olt = NetworkDevice(
            name="OLT-P2-MAIN",
            vendor="SyROtech",
            ip_address="10.50.0.1",
            device_type="olt",
            device_category="olt",
            status="ONLINE",
            cpu_usage=22.0,
        )
        db.session.add(olt)
        db.session.flush()

        # 24 learned MAC entries for mobile 20-row cap test
        for i in range(24):
            db.session.add(
                OLTPonMacEntry(
                    olt_id=olt.id,
                    pon_id=1,
                    onu_index=i + 1,
                    vlan_id=100,
                    mac_address=f"AA:BB:CC:00:00:{i:02X}",
                    status="ACTIVE",
                    last_seen_at=now_u,
                )
            )

        db.session.add(
            OLTInterface(
                olt_id=olt.id,
                if_index=10,
                name="10GE 0/0/1",
                oper_status="up",
                rx_errors=12,
                tx_errors=3,
                rx_discards=2,
            )
        )

        # Two config snapshots with secrets that MUST be redacted
        db.session.add(
            DeviceConfigSnapshot(
                device_id=olt.id,
                vendor="SyROtech",
                config_text="hostname OLT-P2-MAIN\nsnmp-server community oldsecret ro\n",
                sha256_hash="11111111aaaa",
                line_count=2,
                has_changes=False,
                created_at=now_u - timedelta(hours=2),
            )
        )
        db.session.add(
            DeviceConfigSnapshot(
                device_id=olt.id,
                vendor="SyROtech",
                config_text="hostname OLT-P2-MAIN\nsnmp-server community newsecret ro\nvlan 200\n",
                sha256_hash="22222222bbbb",
                line_count=3,
                has_changes=True,
                created_at=now_u - timedelta(minutes=10),
            )
        )

        db.session.add(
            SNMPTrapEvent(
                device_id=olt.id,
                source_ip="10.50.0.1",
                trap_oid="1.3.6.1.6.3.1.1.5.3",
                trap_name="linkDown",
                severity="warning",
                summary="port down",
                received_at=now_u - timedelta(minutes=5),
            )
        )
        db.session.add(
            SyslogMessage(
                device_id=olt.id,
                source_ip="10.50.0.1",
                severity_label="warning",
                app_name="olt",
                message="rx marginal",
                received_at=now_u - timedelta(minutes=4),
            )
        )

        j1 = FiberJunction(
            junction_code="JC-P2-1",
            name="Splitter-North",
            junction_type="SPLITTER_1_16",
            latitude=19.07,
            longitude=72.87,
            status="DAMAGED",
        )
        db.session.add(j1)
        db.session.flush()
        db.session.add(
            FiberRoute(
                route_code="FR-P2-1",
                name="Core-North-Feeder",
                start_device_id=olt.id,
                end_junction_id=j1.id,
                cable_type="24F",
                total_length_meters=1250.0,
                status="CUT",
            )
        )
        db.session.add(
            TopologyLink(
                source_device_id=olt.id,
                source_port="10GE 0/0/1",
                target_sysname="SW-CORE-1",
                target_port="Xe0/1",
                protocol="LLDP",
            )
        )

        pool = IPPool(name="Pool-P2", cidr="10.60.0.0/24", total_ips=254, used_ips=20)
        db.session.add(pool)
        db.session.flush()
        db.session.add(
            IPSubPool(pool_id=pool.id, name="Mgmt-VLAN10", cidr="10.60.0.0/28", purpose="Management", vlan_id=10, total_ips=14, used_ips=5)
        )

        ddev = DiscoveredDevice(ip_address="10.50.0.99", hostname="SW-DISC-1", vendor="Cisco")
        db.session.add(ddev)
        db.session.flush()
        db.session.add(
            DiscoveryNeighbor(
                discovered_device_id=ddev.id,
                protocol="LLDP",
                local_interface="Gi0/1",
                remote_device_id_str="OLT-P2-MAIN",
                remote_port_id="10GE 0/0/1",
            )
        )
        db.session.add(
            DiscoveryHistory(event_type="SCAN_DONE", summary="Completed subnet sweep", actor="system")
        )

        db.session.add(
            NotificationRule(event_key="OLT_DOWN_P2", event_name="OLT Down P2", category="NETWORK", dispatch_mode="AUTOMATED")
        )
        db.session.add(
            NotificationLog(
                channel="EMAIL",
                dispatch_type="AUTOMATED",
                recipient="noc@example.com",
                event_key="OLT_DOWN_P2",
                reference_id=str(olt.id),
                message_body="OLT-P2-MAIN unreachable",
                status="FAILED",
                error_details="SMTP timeout",
                created_at=now_u - timedelta(minutes=15),
            )
        )
        db.session.add(
            PollerNode(node_id="poller-p2-1", hostname="vps-1", status="ONLINE", last_heartbeat=now_u)
        )
        db.session.add(
            WebhookIntegration(
                name="Jira-P2",
                connector_type="jira",
                target_url="https://jira.example.com/hook",
                secret_token="top_secret_webhook_token",
                is_active=True,
            )
        )
        db.session.add(
            ApiKey(name="OSS-Key", key_prefix="orb_p2_", key_hash="hash_never_leak_999", is_active=True, revoked=False)
        )
        db.session.add(
            DeviceWriteAuditLog(
                device_id=olt.id,
                device_name=olt.name,
                device_ip=olt.ip_address,
                user_name="AdminOp",
                transport="snmp_set",
                operation="onu_reboot",
                status="success",
                created_at=now_u - timedelta(minutes=10),
            )
        )
        db.session.add(
            MaintenanceWindow(
                device_id=olt.id,
                title="Night Fiber Splice",
                reason="Planned splice",
                start_time=now_u - timedelta(minutes=30),
                end_time=now_u + timedelta(minutes=30),
                is_active=True,
            )
        )
        db.session.add(
            NetworkIncident(
                incident_number="INC-P2-001",
                title="North Feeder Cut",
                severity="critical",
                device_name=olt.name,
                status="active",
                started_at=now_u - timedelta(minutes=20),
                affected_count=16,
            )
        )
        db.session.commit()

    # 1. Default mobile summary MUST NOT dump MAC table or config diff unasked
    sum_resp = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Check health of OLT-P2-MAIN", "client": "mobile"},
    ).get_json()
    assert sum_resp["data_scope"] == "summary"
    assert not any(c.get("type") == "table" for c in sum_resp["cards"])
    assert "newsecret" not in str(sum_resp)

    # 2. Explicit mobile on-demand MAC table returns 20 rows + Show next 20
    mac_r1 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show learned MAC table for OLT-P2-MAIN", "client": "mobile"},
    ).get_json()
    assert mac_r1["intent"] == "mac_lookup"
    assert mac_r1["data_scope"] == "on_demand_detail"
    assert mac_r1["pagination"]["limit"] == 20
    assert mac_r1["pagination"]["total"] == 24
    assert mac_r1["pagination"]["has_more"] is True

    mac_r2 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show next 20", "client": "mobile", "session_state": mac_r1["session_state"]},
    ).get_json()
    assert mac_r2["intent"] == "mac_lookup"
    assert mac_r2["pagination"]["offset"] == 20
    assert mac_r2["pagination"]["has_more"] is False

    # 3. Interface details (includes OLTInterface)
    if_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show interfaces with errors on OLT-P2-MAIN", "client": "mobile"},
    ).get_json()
    assert if_r["intent"] == "interface_detail"
    assert "10GE 0/0/1" in str(if_r["cards"])

    # 4. Config diff MUST redact secrets
    cfg_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show config diff for OLT-P2-MAIN", "client": "mobile"},
    ).get_json()
    assert cfg_r["intent"] == "config_diff"
    assert "newsecret" not in str(cfg_r)
    assert "oldsecret" not in str(cfg_r)
    assert "[REDACTED]" in str(cfg_r["cards"])

    # 5. Traps & Syslog
    ts_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show traps and syslog for OLT-P2-MAIN in last 30 minutes", "client": "mobile"},
    ).get_json()
    assert ts_r["intent"] == "traps_syslog"
    assert "linkDown" in str(ts_r["cards"])

    # 6. Fiber routes, junctions & topology
    fb_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show fiber route and topology for OLT-P2-MAIN", "client": "mobile"},
    ).get_json()
    assert fb_r["intent"] == "fiber_topology"
    assert "Core-North-Feeder" in str(fb_r["cards"])

    # 7. Discovery neighbors
    dn_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show LLDP neighbors", "client": "mobile"},
    ).get_json()
    assert dn_r["intent"] == "discovery_deep"
    assert "OLT-P2-MAIN" in str(dn_r["cards"])

    # 8. IPAM sub-pools
    sp_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show IP sub-pools", "client": "mobile"},
    ).get_json()
    assert sp_r["intent"] == "ipam_subpools"
    assert "Mgmt-VLAN10" in str(sp_r["cards"])

    # 9. Notification delivery proof
    nd_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Why didn't I get an alert delivery for OLT-P2-MAIN?", "client": "mobile"},
    ).get_json()
    assert nd_r["intent"] == "notification_delivery"
    assert "FAILED" in str(nd_r["cards"])

    # 10. Poller & platform health (MUST NOT leak webhook token or API key hash)
    pp_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show poller and platform status", "client": "mobile"},
    ).get_json()
    assert pp_r["intent"] == "poller_platform"
    assert "top_secret_webhook_token" not in str(pp_r)
    assert "hash_never_leak_999" not in str(pp_r)

    # 11. Audit logs
    al_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Who rebooted or changed OLT-P2-MAIN audit log?", "client": "mobile"},
    ).get_json()
    assert al_r["intent"] == "audit_logs"
    assert "onu_reboot" in str(al_r["cards"])

    # 12. Incidents & Maintenance
    im_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Show active incidents and maintenance windows for OLT-P2-MAIN", "client": "mobile"},
    ).get_json()
    assert im_r["intent"] == "incidents_maintenance"
    assert "Night Fiber Splice" in str(im_r["cards"])
    assert "INC-P2-001" in str(im_r["cards"])


def test_phase3_kb_calculators_playbooks_compare_and_reports(app, client, admin_headers):
    from app.models_network import OLTDowntimeLog

    with app.app_context():
        a = NetworkDevice(
            name="OLT-CMP-A",
            vendor="Huawei",
            ip_address="10.70.0.1",
            device_type="olt",
            device_category="olt",
            status="ONLINE",
            cpu_usage=25.0,
            memory_usage=40.0,
            last_response_time_ms=8.5,
            online_onus=50,
            los_onus=0,
        )
        b = NetworkDevice(
            name="OLT-CMP-B",
            vendor="SyROtech",
            ip_address="10.70.0.2",
            device_type="olt",
            device_category="olt",
            status="DEGRADED",
            cpu_usage=78.0,
            memory_usage=65.0,
            last_response_time_ms=22.1,
            online_onus=40,
            los_onus=4,
        )
        db.session.add_all([a, b])
        db.session.flush()
        db.session.add(
            OLTDowntimeLog(
                olt_id=b.id,
                status="resolved",
                failure_code="SNMP_FAIL",
                cause="Uplink flap",
                duration_seconds=300,
                started_at=datetime.utcnow() - timedelta(hours=1),
            )
        )
        db.session.commit()

    # 1. Offline FTS5 Knowledge Base + field-tech plain-English mode
    kb_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Explain simply LOS vs Dying Gasp", "client": "mobile"},
    ).get_json()
    assert kb_r["intent"] == "knowledge_qa"
    assert kb_r["audience"] == "field_tech"
    assert "Dying Gasp" in kb_r["reply"]
    assert len(kb_r["cards"]) >= 1

    # 2. Optical Link Budget Calculator
    opt_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Optical budget +4 dBm 1:32 5km 4 connectors 4 splices"},
    ).get_json()
    assert opt_r["intent"] == "calc_optical"
    assert "-17.35 dBm" in opt_r["reply"] or "expected ONU Rx" in opt_r["reply"]

    # 3. CIDR Subnet Calculator
    cidr_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "subnet 10.10.20.0/26"},
    ).get_json()
    assert cidr_r["intent"] == "calc_cidr"
    assert "62 usable host" in cidr_r["reply"]

    # 4. SLA Budget Calculator
    sla_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "sla 99.9%"},
    ).get_json()
    assert sla_r["intent"] == "calc_sla"
    assert "43.2 min/month" in sla_r["reply"]

    # 5. Shift Handover Briefing
    sh_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Give me shift handover briefing"},
    ).get_json()
    assert sh_r["intent"] == "shift_handover"
    assert "Shift Handover Briefing" in sh_r["reply"]

    # 6. Incident Report Draft
    ir_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Draft incident report for OLT-CMP-B"},
    ).get_json()
    assert ir_r["intent"] == "incident_report"
    assert "Uplink flap" in str(ir_r["cards"])

    # 7. Compare Mode (Device vs Device)
    cmp_r = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Compare OLT-CMP-A vs OLT-CMP-B"},
    ).get_json()
    assert cmp_r["intent"] == "compare"
    assert any(c.get("type") == "table" for c in cmp_r["cards"])
    assert "78.0%" in str(cmp_r["cards"])

    # 8. New Extended Playbooks (mac_flap_loop & poller_stale_data)
    pb1 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Start mac flap wizard for OLT-CMP-B"},
    ).get_json()
    assert pb1["intent"] == "playbook"
    assert pb1["playbook_state"]["playbook_id"] == "mac_flap_loop"

    pb2 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "CPU & broadcast spiking", "session_state": pb1["session_state"]},
    ).get_json()
    assert pb2["playbook_state"] is None
    assert "storm-control" in pb2["reply"].lower()

    pb3 = client.post(
        "/api/network/orbi/ask",
        headers=admin_headers,
        json={"message": "Start poller wizard"},
    ).get_json()
    assert pb3["playbook_state"]["playbook_id"] == "poller_stale_data"

