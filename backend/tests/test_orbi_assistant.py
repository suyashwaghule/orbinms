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

