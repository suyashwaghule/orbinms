"""Phase 2 tests: Maintenance windows, RCA parent-child suppression, escalation, Paramiko config diff, UDP SNMP traps, UDP Syslog, TSDB rollups, and Prometheus /metrics."""

import asyncio
import io
import socket
import time
from datetime import datetime, timedelta
from unittest.mock import patch


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_maintenance_window_suppresses_alarms(app, client, admin_headers):
    from app import db
    from app.models_network import NetworkDevice, OLTAlarm
    from app.monitoring.v2.collector import Collector
    from app.monitoring.v2.state_engine import StateEngine

    with app.app_context():
        olt = NetworkDevice(name="Maint-OLT", ip_address="192.0.2.50", device_type="olt", status="ONLINE")
        db.session.add(olt)
        db.session.commit()
        olt_id = olt.id

    now = datetime.utcnow()
    win_resp = client.post(
        "/api/network/maintenance-windows",
        headers=admin_headers,
        json={
            "device_id": olt_id,
            "title": "Fiber Splice Window",
            "reason": "Scheduled splice cutover",
            "start_time": (now - timedelta(minutes=10)).isoformat(),
            "end_time": (now + timedelta(minutes=30)).isoformat(),
        },
    )
    assert win_resp.status_code == 201, win_resp.get_json()
    win_id = win_resp.get_json()["window"]["id"]

    with app.app_context():
        assert Collector.is_in_maintenance_window(olt_id) is True
        dev = db.session.get(NetworkDevice, olt_id)
        for _ in range(3):
            status, _ = StateEngine.evaluate_olt_state(dev, {"icmp_online": False, "snmp_online": False})
        assert status == "MAINTENANCE"
        # Attempting to raise alarm during active maintenance window is suppressed
        suppressed = StateEngine.raise_alarm(olt_id, "OLT_OFFLINE", "critical", "System", "Down during maintenance")
        assert suppressed is None
        assert OLTAlarm.query.filter_by(olt_id=olt_id).count() == 0

    del_resp = client.delete(f"/api/network/maintenance-windows/{win_id}", headers=admin_headers)
    assert del_resp.status_code == 200
    with app.app_context():
        assert Collector.is_in_maintenance_window(olt_id) is False


def test_parent_child_rca_suppression_and_escalation(app, client, admin_headers):
    from app import db
    from app.models_network import NetworkDevice, OLTAlarm
    from app.monitoring.v2.state_engine import StateEngine

    with app.app_context():
        core = NetworkDevice(name="Core-CCR", ip_address="192.0.2.60", device_type="mikrotik_ccr", status="OFFLINE")
        child = NetworkDevice(name="Downstream-OLT", ip_address="192.0.2.61", device_type="olt", status="ONLINE")
        db.session.add_all([core, child])
        db.session.commit()
        core_id, child_id = core.id, child.id

    assign_resp = client.put(
        f"/api/network/devices/{child_id}/parent",
        headers=admin_headers,
        json={"parent_device_id": core_id},
    )
    assert assign_resp.status_code == 200

    # Cyclic parent assignment must be rejected
    cycle_resp = client.put(
        f"/api/network/devices/{core_id}/parent",
        headers=admin_headers,
        json={"parent_device_id": child_id},
    )
    assert cycle_resp.status_code == 400

    with app.app_context():
        with patch.object(StateEngine, "_dispatch_notification_async") as mock_dispatch:
            alarm1 = StateEngine.raise_alarm(child_id, "OLT_OFFLINE", "critical", "System", "Child unreachable")
            alarm2 = StateEngine.raise_alarm(child_id, "OLT_OFFLINE", "critical", "System", "Child unreachable again")
            assert alarm1 is not None
            assert alarm1.id == alarm2.id
            assert alarm2.count == 2
            assert alarm2.is_suppressed is True
            assert alarm2.suppressed_by_device_id == core_id
            # Downstream notification suppressed because upstream core router is OFFLINE
            mock_dispatch.assert_not_called()

        # Verify multi-tier escalation on non-suppressed unacknowledged alarm
        standalone_alarm = OLTAlarm(
            olt_id=core_id,
            alarm_type="CORE_OFFLINE",
            severity="critical",
            source="System",
            message="Core router down",
            fingerprint="core-offline-fp",
            is_acknowledged=False,
            is_resolved=False,
            is_suppressed=False,
            escalation_level=0,
            created_at=datetime.utcnow() - timedelta(minutes=65),
        )
        db.session.add(standalone_alarm)
        db.session.commit()

        with patch.object(StateEngine, "_dispatch_notification_async") as mock_esc_dispatch:
            esc_count = StateEngine.check_alarm_escalations()
            assert esc_count >= 1
            mock_esc_dispatch.assert_called()
            refreshed = db.session.get(OLTAlarm, standalone_alarm.id)
            assert refreshed.is_escalated is True
            assert refreshed.escalation_level == 2


def test_paramiko_ssh_config_backup_and_diff_api(app, client, admin_headers):
    from app import db
    from app.models_network import NetworkDevice
    from app.monitoring.v2.config_backup import ConfigBackupManager

    with app.app_context():
        dev = NetworkDevice(
            name="Core-SW-SSH",
            ip_address="192.0.2.70",
            vendor="MikroTik",
            device_type="switch",
            ssh_username="noc",
            ssh_password="secret",
            ssh_port=22,
        )
        db.session.add(dev)
        db.session.commit()
        dev_id = dev.id

    outputs = [
        "/interface ethernet set ether1 name=uplink\n",
        "/interface ethernet set ether1 name=uplink\n/ip address add address=10.10.0.1/24 interface=uplink\n",
        "/interface ethernet set ether1 name=uplink\n/ip address add address=10.10.0.1/24 interface=uplink\n",
    ]

    class _FakeSSH:
        def __init__(self):
            self.idx = 0

        def set_missing_host_key_policy(self, policy):
            pass

        def connect(self, **kwargs):
            pass

        def exec_command(self, cmd, timeout=15):
            txt = outputs.pop(0)
            return None, io.BytesIO(txt.encode("utf-8")), io.BytesIO(b"")

        def close(self):
            pass

    with patch("app.monitoring.v2.config_backup.paramiko.SSHClient", side_effect=lambda: _FakeSSH()):
        r1 = client.post(f"/api/network/devices/{dev_id}/config-backup", headers=admin_headers, json={})
        assert r1.status_code == 201, r1.get_json()
        s1_id = r1.get_json()["snapshot"]["id"]

        r2 = client.post(f"/api/network/devices/{dev_id}/config-backup", headers=admin_headers, json={})
        assert r2.status_code == 201
        d2 = r2.get_json()
        assert d2["has_changes"] is True
        assert "+/ip address add address=10.10.0.1/24" in d2["snapshot"]["diff_from_prev"]
        s2_id = d2["snapshot"]["id"]

        r3 = client.post(f"/api/network/devices/{dev_id}/config-backup", headers=admin_headers, json={})
        assert r3.status_code == 201
        assert r3.get_json()["has_changes"] is False

    list_r = client.get(f"/api/network/devices/{dev_id}/config-snapshots", headers=admin_headers)
    assert list_r.status_code == 200
    assert len(list_r.get_json()["snapshots"]) == 3

    diff_r = client.get(f"/api/network/devices/{dev_id}/config-diff?from_id={s1_id}&to_id={s2_id}", headers=admin_headers)
    assert diff_r.status_code == 200
    assert diff_r.get_json()["has_changes"] is True
    assert "+/ip address add" in diff_r.get_json()["diff"]


def test_real_udp_snmp_trap_receiver_and_syslog_collector(app, client, admin_headers):
    from pysnmp.hlapi.asyncio import (
        SnmpEngine, CommunityData, UdpTransportTarget, ContextData,
        NotificationType, ObjectIdentity, sendNotification
    )
    from app import db
    from app.models_network import NetworkDevice
    from app.monitoring.v2.trap_receiver import snmp_trap_receiver
    from app.monitoring.v2.syslog_collector import syslog_collector

    with app.app_context():
        dev = NetworkDevice(name="Loopback-Router", ip_address="127.0.0.1", device_type="switch", status="ONLINE")
        db.session.add(dev)
        db.session.commit()

    trap_port = _free_udp_port()
    syslog_port = _free_udp_port()
    assert snmp_trap_receiver.start(app, port=trap_port, bind_host="127.0.0.1", communities=["public"]) is True
    assert syslog_collector.start(app, port=syslog_port, bind_host="127.0.0.1") is True
    try:
        # 1. Send genuine UDP SNMPv2c linkDown trap packet
        async def _send_trap():
            eng = SnmpEngine()
            err_ind, _, _, _ = await sendNotification(
                eng,
                CommunityData("public", mpModel=1),
                UdpTransportTarget(("127.0.0.1", trap_port)),
                ContextData(),
                "trap",
                NotificationType(ObjectIdentity("1.3.6.1.6.3.1.1.5.3")),
            )
            eng.closeDispatcher()
            assert not err_ind

        asyncio.run(_send_trap())

        # 2. Send RFC 3164 and RFC 5424 UDP Syslog datagrams
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(b"<131>Dec  7 14:45:00 loopback-sw bgpd[412]: BGP peer 10.0.0.2 down", ("127.0.0.1", syslog_port))
            s.sendto(b"<165>1 2026-12-07T09:15:00Z router-01 ospfd - - - Adjacency restored", ("127.0.0.1", syslog_port))

        # Wait briefly for daemon threads to flush DB commits
        for _ in range(30):
            if snmp_trap_receiver.get_status()["packets_received"] >= 1 and syslog_collector.get_status()["messages_received"] >= 2:
                break
            time.sleep(0.1)

        trap_stat = client.get("/api/network/traps/status", headers=admin_headers)
        assert trap_stat.status_code == 200
        assert trap_stat.get_json()["is_running"] is True
        assert trap_stat.get_json()["packets_received"] >= 1

        traps_recent = client.get("/api/network/traps/recent", headers=admin_headers)
        assert traps_recent.status_code == 200
        tlist = traps_recent.get_json()
        assert any(t["trap_name"] == "linkDown" for t in tlist)

        sys_stat = client.get("/api/network/syslog/status", headers=admin_headers)
        assert sys_stat.status_code == 200
        assert sys_stat.get_json()["is_running"] is True
        assert sys_stat.get_json()["messages_received"] >= 2

        sys_recent = client.get("/api/network/syslog/recent?search=BGP", headers=admin_headers)
        assert sys_recent.status_code == 200
        msgs = sys_recent.get_json()["messages"]
        assert len(msgs) >= 1
        assert msgs[0]["app_name"] == "bgpd"
        assert msgs[0]["severity_label"] == "err"
    finally:
        snmp_trap_receiver.stop()
        syslog_collector.stop()


def test_tsdb_rollup_api_and_prometheus_metrics(app, client, admin_headers):
    from app import db
    from app.models_network import NetworkDevice, DeviceMetricHistory

    with app.app_context():
        dev = NetworkDevice(name="TSDB-Device", ip_address="192.0.2.80", device_type="olt", status="ONLINE")
        db.session.add(dev)
        db.session.flush()
        now = datetime.utcnow()
        for idx, val in enumerate((15.0, 25.0, 35.0)):
            db.session.add(
                DeviceMetricHistory(
                    device_id=dev.id,
                    metric_type="cpu",
                    value=val,
                    created_at=now - timedelta(minutes=1, seconds=idx * 10),
                )
            )
        db.session.commit()
        dev_id = dev.id

    rollup_resp = client.get(
        f"/api/network/devices/{dev_id}/metrics/rollup?metric_type=cpu&bucket_minutes=5&hours=24",
        headers=admin_headers,
    )
    assert rollup_resp.status_code == 200
    rdata = rollup_resp.get_json()
    assert rdata["success"] is True
    assert len(rdata["series"]) >= 1
    assert rdata["series"][0]["min"] <= rdata["series"][0]["avg"] <= rdata["series"][0]["max"]

    prom_resp = client.get("/metrics")
    assert prom_resp.status_code == 200
    prom_text = prom_resp.data.decode("utf-8")
    assert "orbinms_devices_total" in prom_text
    assert "orbinms_active_alarms_total" in prom_text
    assert "orbinms_snmp_traps_stored_total" in prom_text
    assert "orbinms_syslog_messages_stored_total" in prom_text
