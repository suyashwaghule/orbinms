"""Time-series rollup queries (TimescaleDB continuous aggregates + SQLite fallback) & Prometheus metrics."""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import text

from ... import db


def query_device_metric_rollup(
    device_id: int,
    metric_type: str = "cpu",
    bucket_minutes: int = 5,
    hours: int = 24,
) -> Dict[str, Any]:
    """Return rolled-up min/avg/max buckets using TimescaleDB continuous aggregates on Postgres or SQLite fallback."""
    since = datetime.utcnow() - timedelta(hours=max(1, min(int(hours), 24 * 90)))
    is_postgres = "postgres" in str(db.engine.url).lower()
    bucket_minutes = max(1, min(int(bucket_minutes), 1440))

    rows: List[Dict[str, Any]] = []
    engine_backend = "sqlite"

    if is_postgres:
        # Check if TimescaleDB continuous aggregate exists when bucket_minutes == 5
        has_cagg = False
        if bucket_minutes == 5:
            try:
                has_cagg = bool(
                    db.session.execute(
                        text("SELECT 1 FROM pg_matviews WHERE matviewname = 'device_metric_5m_rollup'")
                    ).scalar()
                )
            except Exception:
                has_cagg = False

        if has_cagg:
            engine_backend = "timescaledb_cagg"
            res = db.session.execute(
                text("""
                    SELECT bucket, avg_value, min_value, max_value, sample_count
                    FROM device_metric_5m_rollup
                    WHERE device_id = :did AND metric_type = :mtype AND bucket >= :since
                    ORDER BY bucket ASC
                """),
                {"did": device_id, "mtype": metric_type, "since": since},
            ).fetchall()
        else:
            has_tsdb = bool(
                db.session.execute(
                    text("SELECT 1 FROM pg_extension WHERE extname = 'timescaledb'")
                ).scalar()
            )
            bucket_expr = (
                "time_bucket(:interval_str::interval, created_at)"
                if has_tsdb
                else "date_trunc('minute', created_at)"
            )
            engine_backend = "timescaledb" if has_tsdb else "postgresql"
            res = db.session.execute(
                text(f"""
                    SELECT {bucket_expr} AS bucket,
                           AVG(value) AS avg_value,
                           MIN(value) AS min_value,
                           MAX(value) AS max_value,
                           COUNT(*) AS sample_count
                    FROM device_metric_history
                    WHERE device_id = :did AND metric_type = :mtype AND created_at >= :since
                    GROUP BY bucket
                    ORDER BY bucket ASC
                """),
                {"did": device_id, "mtype": metric_type, "since": since, "interval_str": f"{bucket_minutes} minutes"},
            ).fetchall()

        for r in res:
            b = r[0]
            rows.append({
                "bucket": b.isoformat() if hasattr(b, "isoformat") else str(b),
                "avg": round(float(r[1] or 0.0), 3),
                "min": round(float(r[2] or 0.0), 3),
                "max": round(float(r[3] or 0.0), 3),
                "samples": int(r[4] or 0),
            })
    else:
        bucket_secs = bucket_minutes * 60
        res = db.session.execute(
            text("""
                SELECT (CAST(strftime('%s', created_at) AS INTEGER) / :bsec) * :bsec AS bucket_epoch,
                       AVG(value) AS avg_value,
                       MIN(value) AS min_value,
                       MAX(value) AS max_value,
                       COUNT(*) AS sample_count
                FROM device_metric_history
                WHERE device_id = :did AND metric_type = :mtype AND created_at >= :since
                GROUP BY bucket_epoch
                ORDER BY bucket_epoch ASC
            """),
            {"did": device_id, "mtype": metric_type, "since": since, "bsec": bucket_secs},
        ).fetchall()
        for r in res:
            iso = datetime.utcfromtimestamp(int(r[0])).isoformat()
            rows.append({
                "bucket": iso,
                "avg": round(float(r[1] or 0.0), 3),
                "min": round(float(r[2] or 0.0), 3),
                "max": round(float(r[3] or 0.0), 3),
                "samples": int(r[4] or 0),
            })

    return {
        "device_id": device_id,
        "metric_type": metric_type,
        "bucket_minutes": bucket_minutes,
        "hours": hours,
        "backend": engine_backend,
        "series": rows,
    }


def render_prometheus_metrics() -> str:
    """Render standard Prometheus text-format fleet & engine metrics."""
    from ...models_network import NetworkDevice, OLTAlarm, OLTOnu, SNMPTrapEvent, SyslogMessage
    from .scheduler import monitoring_scheduler
    from .trap_receiver import snmp_trap_receiver
    from .syslog_collector import syslog_collector

    total_devs = NetworkDevice.query.filter_by(is_deleted=False).count()
    online_devs = NetworkDevice.query.filter_by(is_deleted=False, status="ONLINE").count()
    offline_devs = NetworkDevice.query.filter_by(is_deleted=False, status="OFFLINE").count()
    maint_devs = NetworkDevice.query.filter_by(is_deleted=False, status="MAINTENANCE").count()

    total_onus = OLTOnu.query.filter_by(is_deleted=False).count()
    online_onus = OLTOnu.query.filter_by(is_deleted=False, status="ONLINE").count()
    active_alarms = OLTAlarm.query.filter_by(is_resolved=False).count()
    suppressed_alarms = OLTAlarm.query.filter_by(is_resolved=False, is_suppressed=True).count()
    traps_stored = SNMPTrapEvent.query.count()
    syslogs_stored = SyslogMessage.query.count()

    sched = monitoring_scheduler.get_status()
    trap_stat = snmp_trap_receiver.get_status()
    sys_stat = syslog_collector.get_status()

    lines = [
        "# HELP orbinms_devices_total Total non-deleted monitored devices",
        "# TYPE orbinms_devices_total gauge",
        f"orbinms_devices_total {total_devs}",
        "# HELP orbinms_devices_status Number of devices by operational state",
        "# TYPE orbinms_devices_status gauge",
        f'orbinms_devices_status{{status="ONLINE"}} {online_devs}',
        f'orbinms_devices_status{{status="OFFLINE"}} {offline_devs}',
        f'orbinms_devices_status{{status="MAINTENANCE"}} {maint_devs}',
        "# HELP orbinms_onus_total Total non-deleted ONUs",
        "# TYPE orbinms_onus_total gauge",
        f"orbinms_onus_total {total_onus}",
        "# HELP orbinms_onus_online Currently online ONUs",
        "# TYPE orbinms_onus_online gauge",
        f"orbinms_onus_online {online_onus}",
        "# HELP orbinms_active_alarms_total Active unresolved alarms",
        "# TYPE orbinms_active_alarms_total gauge",
        f"orbinms_active_alarms_total {active_alarms}",
        "# HELP orbinms_suppressed_alarms_total Active alarms suppressed via parent-child RCA",
        "# TYPE orbinms_suppressed_alarms_total gauge",
        f"orbinms_suppressed_alarms_total {suppressed_alarms}",
        "# HELP orbinms_snmp_traps_stored_total Persisted SNMP trap records",
        "# TYPE orbinms_snmp_traps_stored_total counter",
        f"orbinms_snmp_traps_stored_total {traps_stored}",
        "# HELP orbinms_snmp_traps_received_total UDP SNMP traps received in process lifetime",
        "# TYPE orbinms_snmp_traps_received_total counter",
        f"orbinms_snmp_traps_received_total {trap_stat.get('packets_received', 0)}",
        "# HELP orbinms_syslog_messages_stored_total Persisted syslog records",
        "# TYPE orbinms_syslog_messages_stored_total counter",
        f"orbinms_syslog_messages_stored_total {syslogs_stored}",
        "# HELP orbinms_syslog_messages_received_total UDP syslog datagrams received in process lifetime",
        "# TYPE orbinms_syslog_messages_received_total counter",
        f"orbinms_syslog_messages_received_total {sys_stat.get('messages_received', 0)}",
        "# HELP orbinms_scheduler_executed_total Total monitoring tasks executed",
        "# TYPE orbinms_scheduler_executed_total counter",
        f"orbinms_scheduler_executed_total {sched.get('total_executed', 0)}",
        "# HELP orbinms_scheduler_active_workers Active monitoring worker threads",
        "# TYPE orbinms_scheduler_active_workers gauge",
        f"orbinms_scheduler_active_workers {sched.get('active_workers', 0)}",
    ]
    return "\n".join(lines) + "\n"
