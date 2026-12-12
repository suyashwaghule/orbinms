"""Tests for OLT/PON & ONU Telemetry Graphs: SyROtech SNMP parsing, storage deltas, retention, and API endpoints."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

from app import db
from app.models_network import (
    NetworkDevice,
    OLTOnu,
    OLTPonPerfMetric,
    OLTPonPort,
    ONUOpticalMetric,
    ONUTrafficMetric,
)
from app.monitoring.v2.retention import RetentionPruner
from app.monitoring.v2.storage import Storage
from app.monitoring.v2.vendors.syrotech import SYRO_OIDS, SyrotechAdapter


def _seed_olt_and_onu():
    olt = NetworkDevice(
        name="SYRO-CORE-OLT-1",
        ip_address="192.168.50.10",
        device_type="gpon_olt",
        vendor="Syrotech",
    )
    db.session.add(olt)
    db.session.flush()

    pon1 = OLTPonPort(olt_id=olt.id, port_id=1, name="GPON0/1", admin_status="UP", oper_status="UP")
    pon2 = OLTPonPort(olt_id=olt.id, port_id=2, name="GPON0/2", admin_status="UP", oper_status="UP")
    db.session.add_all([pon1, pon2])
    db.session.flush()

    onu = OLTOnu(
        olt_id=olt.id,
        pon_port_id=pon1.id,
        onu_index=1,
        name="GPON0/1:1",
        serial_number="SYRO12345678",
        status="ONLINE",
    )
    db.session.add(onu)
    db.session.commit()
    return olt, pon1, pon2, onu


def test_syrotech_gpon_traffic_and_pon_perf_parsing():
    """Verify SyrotechAdapter extracts 12 GPON gOnuStaTable columns and ponPortPerformanceDataTable metrics."""
    mock_snmp = MagicMock()
    sta_base = "1.3.6.1.4.1.37950.1.1.6.1.1.17.1"

    oid_responses = {
        f"{sta_base}.3": [(f"{sta_base}.3.1.2", "12500000")],
        f"{sta_base}.4": [(f"{sta_base}.4.1.2", "1450")],
        f"{sta_base}.5": [(f"{sta_base}.5.1.2", "85500000")],
        f"{sta_base}.6": [(f"{sta_base}.6.1.2", "9200")],
        f"{sta_base}.9": [(f"{sta_base}.9.1.2", "22000000")],
        f"{sta_base}.10": [(f"{sta_base}.10.1.2", "3100")],
        f"{sta_base}.11": [(f"{sta_base}.11.1.2", "142000000")],
        f"{sta_base}.12": [(f"{sta_base}.12.1.2", "15800")],
        f"{sta_base}.13": [(f"{sta_base}.13.1.2", "536870912")],
        f"{sta_base}.14": [(f"{sta_base}.14.1.2", "420000")],
        f"{sta_base}.15": [(f"{sta_base}.15.1.2", "2147483648")],
        f"{sta_base}.16": [(f"{sta_base}.16.1.2", "1850000")],
        SYRO_OIDS["pon_perf_up_octets"]: [(f"{SYRO_OIDS['pon_perf_up_octets']}.1", "104857600")],
        SYRO_OIDS["pon_perf_down_octets"]: [(f"{SYRO_OIDS['pon_perf_down_octets']}.1", "524288000")],
        SYRO_OIDS["pon_perf_up_speed"]: [(f"{SYRO_OIDS['pon_perf_up_speed']}.1", "45.5 Mbps")],
        SYRO_OIDS["pon_perf_down_speed"]: [(f"{SYRO_OIDS['pon_perf_down_speed']}.1", "310.2 Mbps")],
        SYRO_OIDS["pon_perf_up_max_band"]: [(f"{SYRO_OIDS['pon_perf_up_max_band']}.1", "95.0 Mbps")],
        SYRO_OIDS["pon_perf_down_max_band"]: [(f"{SYRO_OIDS['pon_perf_down_max_band']}.1", "620.0 Mbps")],
        SYRO_OIDS["pon_perf_up_proportion"]: [(f"{SYRO_OIDS['pon_perf_up_proportion']}.1", "3.66")],
        SYRO_OIDS["pon_perf_down_proportion"]: [(f"{SYRO_OIDS['pon_perf_down_proportion']}.1", "12.47")],
        SYRO_OIDS["pon_perf_up_ucast"]: [(f"{SYRO_OIDS['pon_perf_up_ucast']}.1", "10000")],
        SYRO_OIDS["pon_perf_up_bcast"]: [(f"{SYRO_OIDS['pon_perf_up_bcast']}.1", "150")],
        SYRO_OIDS["pon_perf_up_mcast"]: [(f"{SYRO_OIDS['pon_perf_up_mcast']}.1", "50")],
        SYRO_OIDS["pon_perf_down_ucast"]: [(f"{SYRO_OIDS['pon_perf_down_ucast']}.1", "40000")],
        SYRO_OIDS["pon_perf_down_bcast"]: [(f"{SYRO_OIDS['pon_perf_down_bcast']}.1", "350")],
        SYRO_OIDS["pon_perf_down_mcast"]: [(f"{SYRO_OIDS['pon_perf_down_mcast']}.1", "220")],
        SYRO_OIDS["pon_perf_up_crc"]: [(f"{SYRO_OIDS['pon_perf_up_crc']}.1", "2")],
        SYRO_OIDS["pon_perf_down_crc"]: [(f"{SYRO_OIDS['pon_perf_down_crc']}.1", "1")],
        SYRO_OIDS["pon_perf_up_drops"]: [(f"{SYRO_OIDS['pon_perf_up_drops']}.1", "4")],
        SYRO_OIDS["pon_perf_down_drops"]: [(f"{SYRO_OIDS['pon_perf_down_drops']}.1", "3")],
        SYRO_OIDS["pon_perf_up_collisions"]: [(f"{SYRO_OIDS['pon_perf_up_collisions']}.1", "1")],
        SYRO_OIDS["pon_perf_down_collisions"]: [(f"{SYRO_OIDS['pon_perf_down_collisions']}.1", "0")],
    }

    mock_snmp.bulk_walk.side_effect = lambda _ip, _comm, oid, **_kw: oid_responses.get(oid, [])
    mock_snmp.walk.side_effect = lambda _ip, _comm, oid, **_kw: oid_responses.get(oid, [])

    adapter = SyrotechAdapter(
        device=SimpleNamespace(ip_address="192.168.50.10", snmp_community="public", snmp_port=161),
        snmp_client=mock_snmp,
    )
    adapter.is_snmp_responsive = lambda: True
    adapter._is_epon_chassis = lambda: False
    adapter._safe_probe = lambda oid, **_kw: oid in oid_responses

    traffic = adapter.get_onu_traffic_metrics(is_epon=False)
    assert (1, 2) in traffic
    row = traffic[(1, 2)]
    assert row["rx_rate_mbps"] == 85.5
    assert row["tx_rate_mbps"] == 12.5
    assert row["rx_peak_mbps"] == 142.0
    assert row["tx_peak_mbps"] == 22.0
    assert row["rx_pps"] == 9200
    assert row["tx_pps"] == 1450
    assert row["rx_peak_pps"] == 15800
    assert row["tx_peak_pps"] == 3100
    assert row["rx_bytes"] == 2147483648
    assert row["tx_bytes"] == 536870912

    pon_perf = adapter.get_pon_performance()
    assert len(pon_perf) == 1
    p1 = pon_perf[0]
    assert p1["pon_index"] == 1
    assert p1["down_speed_mbps"] == 310.2
    assert p1["up_speed_mbps"] == 45.5
    assert p1["down_max_mbps"] == 620.0
    assert p1["up_max_mbps"] == 95.0
    assert p1["down_util_pct"] == 12.47
    assert p1["up_util_pct"] == 3.66
    assert p1["unicast_pkts"] == 50000
    assert p1["broadcast_pkts"] == 500
    assert p1["multicast_pkts"] == 270
    assert p1["crc_errors"] == 3
    assert p1["drops"] == 7
    assert p1["collisions"] == 1


def test_storage_telemetry_and_retention(app):
    """Verify Storage persists ONUTrafficMetric, ONUOpticalMetric.bias_current, OLTPonPerfMetric, and RetentionPruner cleans old rows."""
    with app.app_context():
        olt, pon1, _pon2, onu = _seed_olt_and_onu()
        olt_id = olt.id
        onu_id = onu.id
        Storage._pon_perf_cache.clear()
        Storage._onu_traffic_cache.clear()

        Storage.save_onus(app, olt_id, [{
            "pon_port_num": 1,
            "onu_index": 1,
            "serial_number": "SYRO12345678",
            "status": "ONLINE",
            "rx_bytes": 100_000_000,
            "tx_bytes": 25_000_000,
            "rx_packets": 120_000,
            "tx_packets": 40_000,
            "rx_rate_mbps": 52.4,
            "tx_rate_mbps": 14.2,
            "rx_peak_mbps": 88.0,
            "tx_peak_mbps": 20.5,
            "rx_pps": 5400,
            "tx_pps": 1800,
            "rx_peak_pps": 9100,
            "tx_peak_pps": 2900,
        }])

        t_rows = ONUTrafficMetric.query.filter_by(onu_id=onu_id).all()
        assert len(t_rows) == 1
        assert t_rows[0].rx_rate_mbps == 52.4
        assert t_rows[0].rx_peak_mbps == 88.0
        assert t_rows[0].rx_peak_pps == 9100

        Storage.save_optical(app, olt_id, [{
            "pon_port_num": 1,
            "onu_index": 1,
            "serial_number": "SYRO12345678",
            "rx_power_dbm": -18.5,
            "tx_power_dbm": 2.4,
            "temperature": 43.2,
            "voltage": 3.31,
            "bias_current": 16.4,
        }])
        opt_rows = ONUOpticalMetric.query.filter_by(onu_id=onu_id).all()
        assert len(opt_rows) == 1
        assert opt_rows[0].bias_current == 16.4

        saved_pon1 = Storage.save_pon_performance(app, olt_id, [{
            "pon_index": 1,
            "name": "GPON0/1",
            "down_speed_mbps": 150.0,
            "up_speed_mbps": 35.0,
            "down_max_mbps": 320.0,
            "up_max_mbps": 70.0,
            "down_util_pct": 6.03,
            "up_util_pct": 2.81,
            "down_bytes": 1_000_000_000,
            "up_bytes": 200_000_000,
            "unicast_pkts": 1000,
            "broadcast_pkts": 20,
            "multicast_pkts": 10,
            "crc_errors": 1,
            "drops": 2,
            "collisions": 0,
        }])
        assert saved_pon1 == 1

        saved_pon2 = Storage.save_pon_performance(app, olt_id, [{
            "pon_index": 1,
            "name": "GPON0/1",
            "down_speed_mbps": 180.0,
            "up_speed_mbps": 42.0,
            "down_max_mbps": 340.0,
            "up_max_mbps": 80.0,
            "down_util_pct": 7.23,
            "up_util_pct": 3.38,
            "down_bytes": 1_524_288_000,
            "up_bytes": 304_857_600,
            "unicast_pkts": 1650,
            "broadcast_pkts": 25,
            "multicast_pkts": 18,
            "crc_errors": 3,
            "drops": 5,
            "collisions": 1,
        }])
        assert saved_pon2 == 1
        p_rows = OLTPonPerfMetric.query.filter_by(olt_id=olt_id, pon_index=1).order_by(OLTPonPerfMetric.id.asc()).all()
        assert len(p_rows) == 2
        assert p_rows[1].down_delta_bytes == 524_288_000
        assert p_rows[1].unicast_pkts_delta == 650
        assert p_rows[1].crc_errors_delta == 2
        assert p_rows[1].drops_delta == 3
        assert p_rows[1].collisions_delta == 1

        # Retention pruning removes rows older than 30 days and keeps fresh rows
        stale_ts = datetime.utcnow() - timedelta(days=45)
        db.session.add(ONUTrafficMetric(onu_id=onu_id, olt_id=olt_id, rx_rate_mbps=1.0, created_at=stale_ts))
        db.session.add(OLTPonPerfMetric(olt_id=olt_id, pon_index=1, down_speed_mbps=1.0, created_at=stale_ts))
        db.session.commit()

        pruned = RetentionPruner().prune(app)
        assert pruned["onu_traffic_metrics"] == 1
        assert pruned["olt_pon_perf_metrics"] == 1
        assert ONUTrafficMetric.query.filter_by(onu_id=onu_id).count() == 1
        assert OLTPonPerfMetric.query.filter_by(olt_id=olt_id).count() == 2


def test_telemetry_history_api_endpoints(app, client, admin_headers):
    """Verify optical-history laser fields, onu traffic-history hourly/daily/monthly buckets, and pon-performance-history."""
    with app.app_context():
        olt, pon1, pon2, onu = _seed_olt_and_onu()
        now = datetime.utcnow()

        db.session.add(ONUOpticalMetric(
            onu_id=onu.id,
            olt_id=olt.id,
            rx_power_dbm=-19.2,
            tx_power_dbm=2.1,
            olt_rx_power_dbm=-19.8,
            temperature=44.5,
            voltage=3.29,
            bias_current=15.8,
            created_at=now - timedelta(minutes=15),
        ))
        db.session.add_all([
            ONUTrafficMetric(
                onu_id=onu.id,
                olt_id=olt.id,
                rx_bytes=1024 ** 3,
                tx_bytes=(1024 ** 3) // 4,
                rx_delta_bytes=512 * (1024 ** 2),
                tx_delta_bytes=128 * (1024 ** 2),
                rx_rate_mbps=42.5,
                tx_rate_mbps=11.0,
                rx_peak_mbps=76.0,
                tx_peak_mbps=19.5,
                rx_pps=4200,
                tx_pps=1100,
                rx_peak_pps=7800,
                tx_peak_pps=1900,
                created_at=now - timedelta(hours=2),
            ),
            ONUTrafficMetric(
                onu_id=onu.id,
                olt_id=olt.id,
                rx_bytes=2 * (1024 ** 3),
                tx_bytes=(1024 ** 3) // 2,
                rx_delta_bytes=1024 ** 3,
                tx_delta_bytes=256 * (1024 ** 2),
                rx_rate_mbps=64.0,
                tx_rate_mbps=15.5,
                rx_peak_mbps=98.0,
                tx_peak_mbps=24.0,
                rx_pps=6400,
                tx_pps=1600,
                rx_peak_pps=10200,
                tx_peak_pps=2500,
                created_at=now - timedelta(minutes=20),
            ),
        ])
        db.session.add_all([
            OLTPonPerfMetric(
                olt_id=olt.id,
                pon_port_id=pon1.id,
                pon_index=1,
                port_name="GPON0/1",
                down_speed_mbps=240.0,
                up_speed_mbps=55.0,
                down_max_mbps=450.0,
                up_max_mbps=95.0,
                down_util_pct=9.65,
                up_util_pct=4.42,
                down_delta_bytes=2 * (1024 ** 3),
                up_delta_bytes=512 * (1024 ** 2),
                unicast_pkts_delta=50000,
                broadcast_pkts_delta=300,
                multicast_pkts_delta=150,
                crc_errors_delta=2,
                drops_delta=4,
                collisions_delta=1,
                created_at=now - timedelta(minutes=10),
            ),
            OLTPonPerfMetric(
                olt_id=olt.id,
                pon_port_id=pon2.id,
                pon_index=2,
                port_name="GPON0/2",
                down_speed_mbps=110.0,
                up_speed_mbps=25.0,
                down_max_mbps=210.0,
                up_max_mbps=45.0,
                down_util_pct=4.42,
                up_util_pct=2.01,
                down_delta_bytes=1024 ** 3,
                up_delta_bytes=256 * (1024 ** 2),
                unicast_pkts_delta=20000,
                broadcast_pkts_delta=100,
                multicast_pkts_delta=50,
                crc_errors_delta=0,
                drops_delta=1,
                collisions_delta=0,
                created_at=now - timedelta(minutes=10),
            ),
        ])
        db.session.commit()
        olt_id = olt.id
        onu_id = onu.id

    opt_resp = client.get(f"/api/network/onus/{onu_id}/optical-history?timeframe=24h", headers=admin_headers)
    assert opt_resp.status_code == 200
    opt_data = opt_resp.get_json()
    assert opt_data["has_laser_health"] is True
    assert opt_data["history"][0]["bias_current"] == 15.8
    assert opt_data["history"][0]["temperature"] == 44.5
    assert opt_data["history"][0]["voltage"] == 3.29

    for gran in ("hourly", "daily", "monthly"):
        tr_resp = client.get(
            f"/api/network/onus/{onu_id}/traffic-history?timeframe=24h&granularity={gran}",
            headers=admin_headers,
        )
        assert tr_resp.status_code == 200
        tr_data = tr_resp.get_json()
        assert tr_data["granularity"] == gran
        assert tr_data["points_count"] == 2
        assert tr_data["history"][-1]["rx_peak_mbps"] == 98.0
        assert tr_data["history"][-1]["rx_peak_pps"] == 10200
        assert len(tr_data["usage"]) >= 1
        total_rx_gb = sum(u["rx_gb"] for u in tr_data["usage"])
        assert round(total_rx_gb, 2) == 1.5

    pon_all = client.get(
        f"/api/network/olts/{olt_id}/pon-performance-history?timeframe=24h&pon_index=all",
        headers=admin_headers,
    )
    assert pon_all.status_code == 200
    pon_all_data = pon_all.get_json()
    assert len(pon_all_data["ports"]) == 2
    assert pon_all_data["totals"]["crc_errors"] == 2
    assert pon_all_data["totals"]["drops"] == 5
    assert pon_all_data["totals"]["collisions"] == 1
    assert pon_all_data["totals"]["unicast_pkts"] == 70000
    assert pon_all_data["history"][0]["down_speed_mbps"] == 350.0

    pon_one = client.get(
        f"/api/network/olts/{olt_id}/pon-performance-history?timeframe=24h&pon_index=1",
        headers=admin_headers,
    )
    assert pon_one.status_code == 200
    pon_one_data = pon_one.get_json()
    assert pon_one_data["points_count"] == 1
    assert pon_one_data["history"][0]["down_speed_mbps"] == 240.0
    assert pon_one_data["totals"]["crc_errors"] == 2
