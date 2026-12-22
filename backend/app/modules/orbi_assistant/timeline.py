"""Unified minute-by-minute timeline correlator and data freshness helpers for Orbi AI."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import desc, or_

from app.models import AuditLog, NotificationLog
from app.models_network import (
    DeviceConfigSnapshot,
    DeviceMetricHistory,
    DeviceWriteAuditLog,
    InterfaceMetricHistory,
    MaintenanceWindow,
    NetworkDevice,
    NetworkIncident,
    OLTAlarm,
    OLTAuditLog,
    OLTDowntimeLog,
    OLTEvent,
    OLTHealthMetric,
    OLTMacOfflineLog,
    OLTOnu,
    OLTPonPerfMetric,
    ONUDowntimeLog,
    ONUEvent,
    ONUOpticalMetric,
    ONUTrafficMetric,
    PollerDeviceLease,
    PollerNode,
    SNMPTrapEvent,
    SyslogMessage,
)
from app.routes.auth_utils import apply_device_tenant_scope

from .llm_router import sanitize_for_external_llm


def _fmt_ago(dt: Optional[datetime], now_u: datetime) -> str:
    if not dt:
        return "never"
    sec = max(0, int((now_u - dt).total_seconds()))
    if sec < 60:
        return f"{sec}s ago"
    mins, rem = divmod(sec, 60)
    if mins < 60:
        return f"{mins}m {rem}s ago" if rem and mins < 10 else f"{mins}m ago"
    hrs, rmins = divmod(mins, 60)
    if hrs < 24:
        return f"{hrs}h {rmins}m ago" if rmins else f"{hrs}h ago"
    days, rhrs = divmod(hrs, 24)
    return f"{days}d {rhrs}h ago"


def _fmt_local_hm(dt_utc_naive: Optional[datetime], tz: ZoneInfo) -> str:
    if not dt_utc_naive:
        return "--:--"
    return dt_utc_naive.replace(tzinfo=timezone.utc).astimezone(tz).strftime("%m-%d %H:%M:%S")


def _fmt_local_minute(dt_utc_naive: datetime, tz: ZoneInfo) -> str:
    return dt_utc_naive.replace(tzinfo=timezone.utc).astimezone(tz).strftime("%m-%d %H:%M")


def _safe_tz(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return ZoneInfo("UTC")


def _safe_num(val: Any, digits: int = 1) -> str:
    if val is None:
        return "-"
    try:
        return str(round(float(val), digits))
    except (TypeError, ValueError):
        return "-"


def get_freshness_summary(
    device: Optional[NetworkDevice],
    tz_name: str = "Asia/Kolkata",
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build live polling freshness and poller heartbeat metadata."""
    now_u = now_utc or datetime.utcnow()
    parts: List[str] = []
    stale = False

    if device:
        last_poll = device.last_polled_at or device.last_ping_poll
        parts.append(f"Polled {_fmt_ago(last_poll, now_u)}")
        if device.last_ping_poll:
            parts.append(f"Ping {_fmt_ago(device.last_ping_poll, now_u)}")
        if device.last_optical_poll:
            parts.append(f"Optical {_fmt_ago(device.last_optical_poll, now_u)}")
        if last_poll and (now_u - last_poll).total_seconds() > max(300, (device.telemetry_interval or 60) * 4):
            stale = True

        lease = PollerDeviceLease.query.filter(
            PollerDeviceLease.device_id == device.id,
            PollerDeviceLease.is_deleted.is_(False),
        ).first()
        if lease and lease.expires_at and lease.expires_at < now_u:
            stale = True
            parts.append("Lease expired")

    # Quick poller node heartbeat check
    nodes = PollerNode.query.filter(PollerNode.is_deleted.is_(False)).all()
    if nodes:
        stale_nodes = [
            n for n in nodes
            if not n.last_heartbeat or (now_u - n.last_heartbeat).total_seconds() > 180
        ]
        if stale_nodes:
            stale = True
            parts.append(f"{len(stale_nodes)}/{len(nodes)} poller stale")
        else:
            parts.append(f"Poller OK ({len(nodes)})")

    parts.append(f"TZ: {tz_name}")
    return {
        "label": " | ".join(parts),
        "stale": stale,
        "tz_name": tz_name,
    }


def _build_metric_minute_rows(
    device: Optional[NetworkDevice],
    onu: Optional[OLTOnu],
    start_utc: datetime,
    end_utc: datetime,
    tz: ZoneInfo,
) -> List[Dict[str, Any]]:
    """Aggregate raw telemetry into chronological minute buckets."""
    buckets: Dict[str, Dict[str, Any]] = {}

    def _slot(ts: Optional[datetime]) -> Optional[Dict[str, Any]]:
        if not ts:
            return None
        key = ts.strftime("%Y-%m-%d %H:%M")
        if key not in buckets:
            buckets[key] = {
                "minute_key": key,
                "ts": ts.replace(second=0, microsecond=0),
                "display_time": _fmt_local_minute(ts, tz),
                "cpu": None,
                "mem": None,
                "temp": None,
                "rtt": None,
                "loss": None,
                "rx_dbm": None,
                "pon_down": None,
                "if_err": 0,
            }
        return buckets[key]

    if onu:
        opt_rows = (
            ONUOpticalMetric.query.filter(
                ONUOpticalMetric.onu_id == onu.id,
                ONUOpticalMetric.created_at >= start_utc,
                ONUOpticalMetric.created_at <= end_utc,
            )
            .order_by(ONUOpticalMetric.created_at.asc())
            .limit(400)
            .all()
        )
        for r in opt_rows:
            s = _slot(r.sample_timestamp or r.created_at)
            if s and r.rx_power_dbm is not None:
                s["rx_dbm"] = round(float(r.rx_power_dbm), 2)

        tr_rows = (
            ONUTrafficMetric.query.filter(
                ONUTrafficMetric.onu_id == onu.id,
                ONUTrafficMetric.created_at >= start_utc,
                ONUTrafficMetric.created_at <= end_utc,
            )
            .order_by(ONUTrafficMetric.created_at.asc())
            .limit(400)
            .all()
        )
        for r in tr_rows:
            s = _slot(r.created_at)
            if s:
                s["pon_down"] = round(float(r.rx_rate_mbps or 0.0), 2)
    elif device:
        olt_rows = (
            OLTHealthMetric.query.filter(
                OLTHealthMetric.olt_id == device.id,
                OLTHealthMetric.created_at >= start_utc,
                OLTHealthMetric.created_at <= end_utc,
            )
            .order_by(OLTHealthMetric.created_at.asc())
            .limit(400)
            .all()
        )
        for r in olt_rows:
            s = _slot(r.created_at)
            if s:
                s["cpu"] = round(float(r.cpu_usage or 0.0), 1)
                s["mem"] = round(float(r.memory_usage or 0.0), 1)
                s["temp"] = round(float(r.temperature or 0.0), 1)
                s["rtt"] = round(float(r.response_time_ms or 0.0), 1)

        hist_rows = (
            DeviceMetricHistory.query.filter(
                DeviceMetricHistory.device_id == device.id,
                DeviceMetricHistory.created_at >= start_utc,
                DeviceMetricHistory.created_at <= end_utc,
            )
            .order_by(DeviceMetricHistory.created_at.asc())
            .limit(800)
            .all()
        )
        for r in hist_rows:
            s = _slot(r.created_at)
            if not s or r.value is None:
                continue
            mt = (r.metric_type or "").lower()
            if mt == "cpu":
                s["cpu"] = round(float(r.value), 1)
            elif mt == "memory":
                s["mem"] = round(float(r.value), 1)
            elif mt == "temperature":
                s["temp"] = round(float(r.value), 1)
            elif mt == "latency":
                s["rtt"] = round(float(r.value), 1)
            elif mt == "packet_loss":
                s["loss"] = round(float(r.value), 1)

        if_rows = (
            InterfaceMetricHistory.query.filter(
                InterfaceMetricHistory.device_id == device.id,
                InterfaceMetricHistory.created_at >= start_utc,
                InterfaceMetricHistory.created_at <= end_utc,
            )
            .order_by(InterfaceMetricHistory.created_at.asc())
            .limit(600)
            .all()
        )
        for r in if_rows:
            s = _slot(r.created_at)
            if s:
                s["if_err"] += int((r.in_errors or 0) + (r.out_errors or 0))

        pon_rows = (
            OLTPonPerfMetric.query.filter(
                OLTPonPerfMetric.olt_id == device.id,
                OLTPonPerfMetric.created_at >= start_utc,
                OLTPonPerfMetric.created_at <= end_utc,
            )
            .order_by(OLTPonPerfMetric.created_at.asc())
            .limit(600)
            .all()
        )
        for r in pon_rows:
            s = _slot(r.created_at)
            if s and r.down_speed_mbps is not None:
                s["pon_down"] = round(float(r.down_speed_mbps), 2)

    return sorted(buckets.values(), key=lambda x: x["ts"], reverse=True)


def _collect_timeline_events(
    device: Optional[NetworkDevice],
    onu: Optional[OLTOnu],
    start_utc: datetime,
    end_utc: datetime,
    user: Any,
    tz: ZoneInfo,
) -> List[Dict[str, Any]]:
    """Collect and correlate all timestamped operational events within [start_utc, end_utc]."""
    events: List[Dict[str, Any]] = []

    scoped_dev_ids: Optional[List[int]] = None
    if not device and not onu:
        devs = apply_device_tenant_scope(
            NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)),
            NetworkDevice,
            user,
        ).all()
        scoped_dev_ids = [d.id for d in devs]
        if not scoped_dev_ids:
            return []

    def _add(ts: Optional[datetime], kind: str, title: str, detail: str, severity: str = "info") -> None:
        if not ts:
            return
        events.append({
            "ts": ts,
            "time_label": _fmt_local_hm(ts, tz),
            "kind": kind,
            "severity": (severity or "info").lower(),
            "title": sanitize_for_external_llm(title)[:120],
            "detail": sanitize_for_external_llm(detail)[:180],
        })

    # 1. Alarms
    alarm_q = OLTAlarm.query.filter(OLTAlarm.created_at >= start_utc, OLTAlarm.created_at <= end_utc)
    if device:
        alarm_q = alarm_q.filter(OLTAlarm.olt_id == device.id)
    elif scoped_dev_ids is not None:
        alarm_q = alarm_q.filter(OLTAlarm.olt_id.in_(scoped_dev_ids))
    for a in alarm_q.order_by(desc(OLTAlarm.created_at)).limit(60).all():
        _add(a.created_at, "ALARM", f"Alarm [{(a.severity or 'info').upper()}] {a.alarm_type}", a.message or "", a.severity or "warning")

    # 2. OLT & ONU events
    if onu:
        for ev in (
            ONUEvent.query.filter(
                ONUEvent.onu_id == onu.id,
                ONUEvent.created_at >= start_utc,
                ONUEvent.created_at <= end_utc,
            ).order_by(desc(ONUEvent.created_at)).limit(60).all()
        ):
            _add(ev.created_at, "ONU_EVENT", f"ONU {ev.event_type}: {ev.status_from or '?'} -> {ev.status_to or '?'}", ev.reason or "", "warning")
    elif device:
        for ev in (
            OLTEvent.query.filter(
                OLTEvent.olt_id == device.id,
                OLTEvent.created_at >= start_utc,
                OLTEvent.created_at <= end_utc,
            ).order_by(desc(OLTEvent.created_at)).limit(60).all()
        ):
            _add(ev.created_at, "DEVICE_EVENT", f"Event: {ev.event_type}", ev.description or "", ev.severity or "info")
        for ev in (
            ONUEvent.query.filter(
                ONUEvent.olt_id == device.id,
                ONUEvent.created_at >= start_utc,
                ONUEvent.created_at <= end_utc,
            ).order_by(desc(ONUEvent.created_at)).limit(40).all()
        ):
            _add(ev.created_at, "ONU_EVENT", f"ONU #{ev.onu_id} {ev.event_type} -> {ev.status_to or '?'}", ev.reason or "", "warning")
    elif scoped_dev_ids is not None:
        for ev in (
            OLTEvent.query.filter(
                OLTEvent.olt_id.in_(scoped_dev_ids),
                OLTEvent.created_at >= start_utc,
                OLTEvent.created_at <= end_utc,
            ).order_by(desc(OLTEvent.created_at)).limit(40).all()
        ):
            _add(ev.created_at, "DEVICE_EVENT", f"OLT #{ev.olt_id} {ev.event_type}", ev.description or "", ev.severity or "info")

    # 3. Downtime logs
    if onu:
        for dl in (
            ONUDowntimeLog.query.filter(
                ONUDowntimeLog.onu_id == onu.id,
                ONUDowntimeLog.started_at >= start_utc,
                ONUDowntimeLog.started_at <= end_utc,
            ).order_by(desc(ONUDowntimeLog.started_at)).limit(30).all()
        ):
            _add(dl.started_at, "DOWNTIME", f"ONU Downtime ({dl.status})", f"{dl.cause or 'unknown'} | {int(dl.duration_seconds or 0)}s", "critical")
    else:
        dt_q = OLTDowntimeLog.query.filter(OLTDowntimeLog.started_at >= start_utc, OLTDowntimeLog.started_at <= end_utc)
        if device:
            dt_q = dt_q.filter(OLTDowntimeLog.olt_id == device.id)
        elif scoped_dev_ids is not None:
            dt_q = dt_q.filter(OLTDowntimeLog.olt_id.in_(scoped_dev_ids))
        for dl in dt_q.order_by(desc(OLTDowntimeLog.started_at)).limit(30).all():
            _add(dl.started_at, "DOWNTIME", f"Downtime ({dl.status}) {dl.failure_code or ''}", f"{dl.cause or 'unknown'} | {int(dl.duration_seconds or 0)}s", "critical")

    # 4. MAC offline transitions
    mac_q = OLTMacOfflineLog.query.filter(OLTMacOfflineLog.offline_at >= start_utc, OLTMacOfflineLog.offline_at <= end_utc)
    if onu:
        mac_q = mac_q.filter(OLTMacOfflineLog.onu_id == onu.id)
    elif device:
        mac_q = mac_q.filter(OLTMacOfflineLog.olt_id == device.id)
    elif scoped_dev_ids is not None:
        mac_q = mac_q.filter(OLTMacOfflineLog.olt_id.in_(scoped_dev_ids))
    for ml in mac_q.order_by(desc(OLTMacOfflineLog.offline_at)).limit(30).all():
        _add(ml.offline_at, "MAC_OFFLINE", f"MAC offline {ml.mac_address}", f"VLAN {ml.vlan_id} | Status {ml.status}", "warning")

    # 5. Network incidents (scoped by device name if targeted)
    inc_q = NetworkIncident.query.filter(NetworkIncident.started_at >= start_utc, NetworkIncident.started_at <= end_utc)
    if device and device.name:
        inc_q = inc_q.filter(NetworkIncident.device_name == device.name)
    for inc in inc_q.order_by(desc(NetworkIncident.started_at)).limit(20).all():
        _add(inc.started_at, "INCIDENT", f"Incident {inc.incident_number}: {inc.title}", f"{inc.severity} | {inc.root_cause or inc.status}", inc.severity or "critical")

    # 6. SNMP traps & Syslog
    trap_q = SNMPTrapEvent.query.filter(SNMPTrapEvent.received_at >= start_utc, SNMPTrapEvent.received_at <= end_utc)
    if device:
        trap_q = trap_q.filter(or_(SNMPTrapEvent.device_id == device.id, SNMPTrapEvent.source_ip == device.ip_address))
    elif scoped_dev_ids is not None:
        trap_q = trap_q.filter(SNMPTrapEvent.device_id.in_(scoped_dev_ids))
    for tr in trap_q.order_by(desc(SNMPTrapEvent.received_at)).limit(40).all():
        _add(tr.received_at, "TRAP", f"Trap {tr.trap_name or tr.trap_oid}", tr.summary or tr.source_ip or "", tr.severity or "warning")

    sys_q = SyslogMessage.query.filter(SyslogMessage.received_at >= start_utc, SyslogMessage.received_at <= end_utc)
    if device:
        sys_q = sys_q.filter(or_(SyslogMessage.device_id == device.id, SyslogMessage.source_ip == device.ip_address))
    elif scoped_dev_ids is not None:
        sys_q = sys_q.filter(SyslogMessage.device_id.in_(scoped_dev_ids))
    for sl in sys_q.order_by(desc(SyslogMessage.received_at)).limit(40).all():
        _add(sl.received_at, "SYSLOG", f"Syslog ({sl.severity_label or 'info'}) {sl.app_name or ''}", sl.message or "", sl.severity_label or "info")

    # 7. Config snapshots & changes
    cfg_q = DeviceConfigSnapshot.query.filter(DeviceConfigSnapshot.created_at >= start_utc, DeviceConfigSnapshot.created_at <= end_utc)
    if device:
        cfg_q = cfg_q.filter(DeviceConfigSnapshot.device_id == device.id)
    elif scoped_dev_ids is not None:
        cfg_q = cfg_q.filter(DeviceConfigSnapshot.device_id.in_(scoped_dev_ids))
    for cfg in cfg_q.order_by(desc(DeviceConfigSnapshot.created_at)).limit(20).all():
        tag = "CHANGED" if cfg.has_changes else "BACKUP"
        _add(cfg.created_at, "CONFIG", f"Config {tag} ({(cfg.sha256_hash or '')[:8]})", f"By {cfg.captured_by or 'system'}", "warning" if cfg.has_changes else "info")

    # 8. Maintenance windows overlapping range
    mw_q = MaintenanceWindow.query.filter(
        MaintenanceWindow.start_time <= end_utc,
        MaintenanceWindow.end_time >= start_utc,
    )
    if device:
        mw_q = mw_q.filter(or_(MaintenanceWindow.device_id == device.id, MaintenanceWindow.device_id.is_(None)))
    for mw in mw_q.order_by(desc(MaintenanceWindow.start_time)).limit(10).all():
        _add(mw.start_time, "MAINTENANCE", f"Maintenance: {mw.title}", mw.reason or "Scheduled suppression", "info")

    # 9. Write audits, OLT audits, general audits & notifications
    wa_q = DeviceWriteAuditLog.query.filter(DeviceWriteAuditLog.created_at >= start_utc, DeviceWriteAuditLog.created_at <= end_utc)
    if device:
        wa_q = wa_q.filter(DeviceWriteAuditLog.device_id == device.id)
    elif scoped_dev_ids is not None:
        wa_q = wa_q.filter(DeviceWriteAuditLog.device_id.in_(scoped_dev_ids))
    for wa in wa_q.order_by(desc(DeviceWriteAuditLog.created_at)).limit(25).all():
        _add(wa.created_at, "WRITE_AUDIT", f"RW {wa.operation} ({wa.status})", f"By {wa.user_name or 'operator'} via {wa.transport}", "warning")

    if device:
        for oa in (
            OLTAuditLog.query.filter(
                OLTAuditLog.olt_id == device.id,
                OLTAuditLog.created_at >= start_utc,
                OLTAuditLog.created_at <= end_utc,
            ).order_by(desc(OLTAuditLog.created_at)).limit(20).all()
        ):
            _add(oa.created_at, "OLT_AUDIT", f"OLT Audit: {oa.action}", f"By {oa.user_name or 'system'} | {oa.details or ''}", "info")

    # Notification delivery proof inside window
    nl_q = NotificationLog.query.filter(NotificationLog.created_at >= start_utc, NotificationLog.created_at <= end_utc)
    if device and device.name:
        nl_q = nl_q.filter(or_(NotificationLog.reference_id == str(device.id), NotificationLog.message_body.ilike(f"%{device.name}%")))
    for nl in nl_q.order_by(desc(NotificationLog.created_at)).limit(20).all():
        _add(nl.created_at, "NOTIFICATION", f"Alert {nl.channel} ({nl.status})", f"{nl.event_key} -> {nl.recipient}", "info" if nl.status != "FAILED" else "warning")

    # System audit log (when viewing fleet timeline or device id match)
    aud_q = AuditLog.query.filter(AuditLog.timestamp >= start_utc, AuditLog.timestamp <= end_utc)
    if device:
        aud_q = aud_q.filter(AuditLog.record_id == str(device.id))
    for al in aud_q.order_by(desc(AuditLog.timestamp)).limit(20).all():
        _add(al.timestamp, "SYS_AUDIT", f"Audit: {al.module}/{al.action}", f"By {al.user_name or 'system'}", "info")

    events.sort(key=lambda e: e["ts"], reverse=True)
    return events


def paginate_items(
    items: List[Any],
    client: str,
    offset: int = 0,
    custom_limit: Optional[int] = None,
) -> Tuple[List[Any], Dict[str, Any]]:
    """Slice items using locked mobile=20 / web=50 defaults and return pagination dict."""
    default_limit = 20 if (client or "web").lower() == "mobile" else 50
    limit = max(1, min(custom_limit or default_limit, 100))
    safe_offset = max(0, int(offset or 0))
    total = len(items)
    sliced = items[safe_offset:safe_offset + limit]
    next_offset = safe_offset + len(sliced)
    has_more = next_offset < total
    return sliced, {
        "offset": safe_offset,
        "limit": limit,
        "total": total,
        "has_more": has_more,
        "next_token": f"off_{next_offset}" if has_more else None,
    }


def parse_pagination_offset(session_state: Optional[Dict[str, Any]], message: str) -> int:
    """Resume offset only when the user explicitly asks for the next page."""
    low = (message or "").lower()
    wants_more = any(tok in low for tok in ("show next", "next 20", "next 50", "next page", "load more", "more rows", "more events")) or low.strip() == "more"
    if not wants_more:
        return 0
    cursor = str((session_state or {}).get("pagination_cursor") or "")
    if cursor.startswith("off_"):
        try:
            return max(0, int(cursor[4:]))
        except ValueError:
            return 0
    return 0


def build_minute_timeline(
    device: Optional[NetworkDevice],
    onu: Optional[OLTOnu],
    time_window: Dict[str, Any],
    user: Any,
    client: str = "web",
    offset: int = 0,
    wants_raw_metrics: bool = False,
) -> Dict[str, Any]:
    """Build correlated minute-by-minute timeline response with freshness and pagination."""
    start_utc: datetime = time_window["start_utc"]
    end_utc: datetime = time_window["end_utc"]
    tz_name: str = time_window.get("tz_name") or "Asia/Kolkata"
    tz = _safe_tz(tz_name)

    freshness = get_freshness_summary(device, tz_name=tz_name)
    events = _collect_timeline_events(device, onu, start_utc, end_utc, user, tz)
    metric_rows = _build_metric_minute_rows(device, onu, start_utc, end_utc, tz) if (device or onu) else []

    target_label = (
        f"ONU {onu.serial_number}" if onu else (f"{device.name} ({device.ip_address})" if device else "Fleet")
    )

    page_events, pagination = paginate_items(events, client=client, offset=offset)
    cards: List[Dict[str, Any]] = []
    suggestions: List[str] = []

    if wants_raw_metrics and metric_rows:
        page_metrics, m_pg = paginate_items(metric_rows, client=client, offset=offset)
        pagination = m_pg
        if onu:
            cols = ["Time", "Rx dBm", "Down Mbps"]
            rows = [[m["display_time"], _safe_num(m["rx_dbm"], 2), _safe_num(m["pon_down"], 2)] for m in page_metrics]
        else:
            cols = ["Time", "CPU%", "RAM%", "Temp", "RTT ms", "IF Err"]
            rows = [
                [
                    m["display_time"],
                    _safe_num(m["cpu"], 1),
                    _safe_num(m["mem"], 1),
                    _safe_num(m["temp"], 1),
                    _safe_num(m["rtt"], 1),
                    str(m["if_err"]),
                ]
                for m in page_metrics
            ]
        cards.append({
            "type": "table",
            "title": f"Minute-by-Minute Telemetry ({target_label})",
            "columns": cols,
            "rows": rows,
        })
        if page_events and offset == 0:
            cards.append({
                "type": "timeline",
                "title": f"Correlated Events ({len(events)} total)",
                "items": [
                    {
                        "title": f"[{e['time_label']}] {e['kind']} - {e['title']}",
                        "meta": e["detail"],
                    }
                    for e in page_events[:10]
                ],
            })
    elif page_events:
        cards.append({
            "type": "timeline",
            "title": f"Timeline: {target_label} ({time_window['label']})",
            "items": [
                {
                    "title": f"[{e['time_label']}] {e['kind']} - {e['title']}",
                    "meta": e["detail"],
                }
                for e in page_events
            ],
        })
    elif metric_rows:
        # No discrete events, show concise minute table fallback when explicitly asked
        page_metrics, pagination = paginate_items(metric_rows, client=client, offset=offset)
        if onu:
            cols = ["Time", "Rx dBm", "Down Mbps"]
            rows = [[m["display_time"], _safe_num(m["rx_dbm"], 2), _safe_num(m["pon_down"], 2)] for m in page_metrics]
        else:
            cols = ["Time", "CPU%", "RAM%", "Temp", "RTT ms", "IF Err"]
            rows = [
                [
                    m["display_time"],
                    _safe_num(m["cpu"], 1),
                    _safe_num(m["mem"], 1),
                    _safe_num(m["temp"], 1),
                    _safe_num(m["rtt"], 1),
                    str(m["if_err"]),
                ]
                for m in page_metrics
            ]
        cards.append({
            "type": "table",
            "title": f"Minute-by-Minute Telemetry ({target_label})",
            "columns": cols,
            "rows": rows,
        })

    if pagination.get("has_more"):
        suggestions.append(f"Show next {pagination['limit']}")
    if device or onu:
        if not wants_raw_metrics and metric_rows:
            suggestions.append("Show minute-by-minute metrics in that same window")
        suggestions.append(f"Check health of {device.name}" if device else "Show fleet overview")
    else:
        suggestions.append("Show fleet overview")

    has_crit = any(e["severity"] in ("critical", "error", "emergency", "alert") for e in events)
    has_warn = any(e["severity"] in ("warning", "warn") for e in events)
    state = "critical" if has_crit else ("warning" if (has_warn or freshness["stale"]) else "healthy")

    stale_note = " Warning: polling data appears stale." if freshness["stale"] else ""
    reply = (
        f"Timeline for {target_label} over {time_window['label']}: "
        f"found {len(events)} correlated event(s) and {len(metric_rows)} minute telemetry bucket(s). "
        f"({freshness['label']}).{stale_note}"
    )

    return {
        "state": state,
        "reply": reply,
        "cards": cards,
        "suggestions": suggestions[:4],
        "actions": [{"label": "Open Downtime Logs", "href": "/portals/network/downtime.html"}],
        "pagination": pagination,
        "data_scope": "on_demand_detail",
        "analyzer_used": "minute_timeline",
        "freshness": freshness,
    }
