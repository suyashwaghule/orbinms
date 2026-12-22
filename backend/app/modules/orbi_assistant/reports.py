"""Compare mode, Shift Handover briefings, and Incident Post-Mortem draft generators."""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import desc

from app.models_network import (
    DeviceConfigSnapshot,
    MaintenanceWindow,
    NetworkDevice,
    OLTAlarm,
    OLTDowntimeLog,
    OLTOnu,
    SNMPTrapEvent,
    SyntheticProbe,
)
from app.routes.auth_utils import apply_device_tenant_scope

from .ml_engine import predict_onu_failure_risk


def _safe(val: Any, suffix: str = "", digits: int = 1) -> str:
    if val is None:
        return "-"
    try:
        return f"{round(float(val), digits)}{suffix}"
    except (TypeError, ValueError):
        return str(val)


def generate_shift_handover(
    user: Any,
    time_window: Dict[str, Any],
) -> Dict[str, Any]:
    """Generate a copyable shift handover / morning NOC briefing covering key fleet events."""
    start_u = time_window["start_utc"]
    devs = apply_device_tenant_scope(
        NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)),
        NetworkDevice,
        user,
    ).all()
    dev_ids = [d.id for d in devs]

    online = sum(1 for d in devs if (d.status or "").upper() == "ONLINE")
    offline = sum(1 for d in devs if (d.status or "").upper() in ("OFFLINE", "PING_UNAVAILABLE"))
    degraded = sum(1 for d in devs if (d.status or "").upper() in ("DEGRADED", "SNMP_UNAVAILABLE"))

    active_alarms = (
        OLTAlarm.query.filter(OLTAlarm.olt_id.in_(dev_ids), OLTAlarm.is_resolved.is_(False))
        .order_by(desc(OLTAlarm.created_at))
        .limit(8)
        .all()
        if dev_ids else []
    )
    crit_alarms = sum(1 for a in active_alarms if (a.severity or "").lower() == "critical")

    downtimes = (
        OLTDowntimeLog.query.filter(OLTDowntimeLog.olt_id.in_(dev_ids), OLTDowntimeLog.started_at >= start_u)
        .order_by(desc(OLTDowntimeLog.started_at))
        .limit(10)
        .all()
        if dev_ids else []
    )
    cfg_changes = (
        DeviceConfigSnapshot.query.filter(
            DeviceConfigSnapshot.device_id.in_(dev_ids),
            DeviceConfigSnapshot.has_changes.is_(True),
            DeviceConfigSnapshot.created_at >= start_u,
        ).count()
        if dev_ids else 0
    )
    active_maint = MaintenanceWindow.query.filter(
        MaintenanceWindow.is_active.is_(True),
        MaintenanceWindow.end_time >= datetime.utcnow(),
    ).count()
    expiring_tls = SyntheticProbe.query.filter(
        SyntheticProbe.is_deleted.is_(False),
        SyntheticProbe.tls_days_remaining.isnot(None),
        SyntheticProbe.tls_days_remaining <= 14,
    ).count()

    high_risk_onus: List[str] = []
    if dev_ids:
        for onu in OLTOnu.query.filter(OLTOnu.olt_id.in_(dev_ids)).limit(80).all():
            risk = predict_onu_failure_risk(onu, days=7)
            if risk["risk_tier"] in ("HIGH", "CRITICAL"):
                high_risk_onus.append(f"{onu.serial_number} ({risk['risk_pct']}%)")
            if len(high_risk_onus) >= 5:
                break

    state = "critical" if (offline > 0 or crit_alarms > 0) else ("warning" if (degraded > 0 or downtimes or expiring_tls) else "healthy")
    reply = (
        f"Shift Handover Briefing ({time_window['label']}): "
        f"{len(devs)} devices ({online} online, {degraded} degraded, {offline} offline), "
        f"{len(active_alarms)} unresolved alarm(s), {len(downtimes)} outage event(s), "
        f"{cfg_changes} config change(s), {active_maint} active maintenance window(s), "
        f"and {expiring_tls} TLS cert(s) expiring within 14d."
    )
    if high_risk_onus:
        reply += f" Watchlist high-risk ONUs: {', '.join(high_risk_onus[:3])}."

    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": "Shift Handover KPIs",
            "items": [
                {"label": "Fleet (On/Deg/Off)", "value": f"{online}/{degraded}/{offline}", "tone": "danger" if offline else ("warning" if degraded else "success")},
                {"label": "Open Alarms", "value": f"{len(active_alarms)} ({crit_alarms} crit)", "tone": "danger" if crit_alarms else ("warning" if active_alarms else "success")},
                {"label": "Outages / Configs", "value": f"{len(downtimes)} / {cfg_changes}", "tone": "warning" if (downtimes or cfg_changes) else "neutral"},
                {"label": "Maint / TLS<=14d", "value": f"{active_maint} / {expiring_tls}", "tone": "warning" if expiring_tls else "neutral"},
            ],
        }
    ]
    if active_alarms:
        cards.append({
            "type": "list",
            "title": "Priority Open Alarms",
            "items": [
                {"title": f"[{(a.severity or 'INFO').upper()}] {a.alarm_type}", "meta": (a.message or "")[:120]}
                for a in active_alarms[:5]
            ],
        })

    return {
        "state": state,
        "reply": reply,
        "cards": cards,
        "suggestions": ["Show incidents and maintenance windows", "Show audit logs", "Show fleet overview"],
        "actions": [{"label": "View Alerts Hub", "href": "/portals/network/alerts.html"}],
        "data_scope": "on_demand_detail",
        "analyzer_used": "shift_handover",
    }


def generate_incident_report_draft(
    device: Optional[NetworkDevice],
    onu: Optional[OLTOnu],
    time_window: Dict[str, Any],
    user: Any,
) -> Dict[str, Any]:
    """Draft a shareable incident post-mortem summary from live downtime, alarm, and trap records."""
    target = f"ONU {onu.serial_number}" if onu else (device.name if device else "Fleet")
    start_u = time_window["start_utc"]
    dt_logs = (
        OLTDowntimeLog.query.filter(OLTDowntimeLog.olt_id == device.id, OLTDowntimeLog.started_at >= start_u)
        .order_by(OLTDowntimeLog.started_at.asc())
        .limit(5)
        .all()
        if device else []
    )
    traps_cnt = (
        SNMPTrapEvent.query.filter(SNMPTrapEvent.device_id == device.id, SNMPTrapEvent.received_at >= start_u).count()
        if device else 0
    )
    cfg_cnt = (
        DeviceConfigSnapshot.query.filter(
            DeviceConfigSnapshot.device_id == device.id,
            DeviceConfigSnapshot.has_changes.is_(True),
            DeviceConfigSnapshot.created_at >= start_u,
        ).count()
        if device else 0
    )

    total_down_min = round(sum(max(0, int(l.duration_seconds or 0)) for l in dt_logs) / 60.0, 1)
    first_cause = dt_logs[0].cause if dt_logs else "No recorded downtime log in window"
    status_str = "Ongoing" if any(l.status == "ongoing" for l in dt_logs) else ("Resolved" if dt_logs else "No Outage Recorded")

    draft_text = (
        f"INCIDENT REPORT DRAFT — {target}\n"
        f"Window: {time_window['label']}\n"
        f"Status: {status_str}\n"
        f"Total Recorded Downtime: {total_down_min} min ({len(dt_logs)} event(s))\n"
        f"Primary Symptom / Cause: {first_cause}\n"
        f"Correlated Signals: {traps_cnt} SNMP trap(s), {cfg_cnt} config change(s)\n"
        f"Recommended Prevention: Verify uplink redundancy, inspect optical/CRC margins, confirm alert escalation path."
    )
    return {
        "state": "critical" if status_str == "Ongoing" else ("warning" if dt_logs else "healthy"),
        "reply": f"Drafted incident post-mortem for {target} ({status_str}, {total_down_min} min downtime). Copy and share with TAC or management.",
        "cards": [{"type": "cli", "title": f"Incident Post-Mortem ({target})", "code": draft_text}],
        "suggestions": ["Show timeline in same window", "Shift handover briefing"],
        "actions": [{"label": "Open Downtime Logs", "href": "/portals/network/downtime.html"}],
        "data_scope": "on_demand_detail",
        "analyzer_used": "incident_report",
    }


def generate_comparison(
    raw_text: str,
    user: Any,
    fallback_device: Optional[NetworkDevice] = None,
) -> Dict[str, Any]:
    """Compare two named devices or two ONU serials side by side."""
    base_q = apply_device_tenant_scope(
        NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)),
        NetworkDevice,
        user,
    )
    all_devs = base_q.limit(200).all()
    low = (raw_text or "").lower()

    matched_devs: List[NetworkDevice] = []
    for d in all_devs:
        if d.name and len(d.name) >= 3 and d.name.lower() in low:
            matched_devs.append(d)
    if len(matched_devs) < 2 and fallback_device and fallback_device not in matched_devs:
        matched_devs.insert(0, fallback_device)

    if len(matched_devs) >= 2:
        a, b = matched_devs[0], matched_devs[1]
        rows = [
            ["Status", a.status or "-", b.status or "-"],
            ["CPU %", _safe(a.cpu_usage, "%"), _safe(b.cpu_usage, "%")],
            ["RAM %", _safe(a.memory_usage, "%"), _safe(b.memory_usage, "%")],
            ["Temp C", _safe(a.temperature, " C"), _safe(b.temperature, " C")],
            ["RTT ms", _safe(a.last_response_time_ms, " ms"), _safe(b.last_response_time_ms, " ms")],
            ["Loss %", _safe(a.last_packet_loss, "%"), _safe(b.last_packet_loss, "%")],
            ["ONUs (On/LOS)", f"{a.online_onus or 0}/{a.los_onus or 0}", f"{b.online_onus or 0}/{b.los_onus or 0}"],
        ]
        return {
            "state": "healthy",
            "reply": f"Side-by-side comparison of {a.name} vs {b.name}.",
            "cards": [
                {
                    "type": "table",
                    "title": f"Compare: {a.name} vs {b.name}",
                    "columns": ["Metric", a.name, b.name],
                    "rows": rows,
                }
            ],
            "suggestions": [f"Check health of {a.name}", f"Check health of {b.name}"],
            "actions": [],
            "data_scope": "on_demand_detail",
            "analyzer_used": "compare_devices",
        }

    # Try comparing two ONU serials mentioned in prompt
    import re
    serials = re.findall(r"\b[A-Za-z]{4}[A-Za-z0-9]{4,14}\b", raw_text or "")
    matched_onus: List[OLTOnu] = []
    seen = set()
    for s in serials:
        if s.lower() in ("compare", "versus", "between"):
            continue
        cand = OLTOnu.query.filter(OLTOnu.serial_number.ilike(f"%{s}%")).first()
        if cand and cand.id not in seen:
            parent = base_q.filter(NetworkDevice.id == cand.olt_id).first()
            if parent:
                matched_onus.append(cand)
                seen.add(cand.id)
        if len(matched_onus) >= 2:
            break

    if len(matched_onus) >= 2:
        a, b = matched_onus[0], matched_onus[1]
        rows = [
            ["Status", a.status or "-", b.status or "-"],
            ["Rx Power", _safe(a.rx_power_dbm, " dBm", 2), _safe(b.rx_power_dbm, " dBm", 2)],
            ["Tx Power", _safe(a.tx_power_dbm, " dBm", 2), _safe(b.tx_power_dbm, " dBm", 2)],
            ["Laser Bias", _safe(a.bias_current, " mA", 1), _safe(b.bias_current, " mA", 1)],
            ["Temp", _safe(a.temperature, " C", 1), _safe(b.temperature, " C", 1)],
            ["Distance", f"{a.distance_m or '-'} m", f"{b.distance_m or '-'} m"],
        ]
        return {
            "state": "healthy",
            "reply": f"Side-by-side optical comparison of ONU {a.serial_number} vs {b.serial_number}.",
            "cards": [
                {
                    "type": "table",
                    "title": f"Compare: {a.serial_number} vs {b.serial_number}",
                    "columns": ["Metric", a.serial_number, b.serial_number],
                    "rows": rows,
                }
            ],
            "suggestions": ["Optical budget 1:32 5km", "Show fleet overview"],
            "actions": [],
            "data_scope": "on_demand_detail",
            "analyzer_used": "compare_onus",
        }

    return {
        "state": "idle",
        "reply": "To compare, name two devices or two ONU serials — e.g. 'Compare OLT-1 vs OLT-2' or 'Compare SYRO001 vs SYRO002'.",
        "cards": [],
        "suggestions": ["Show fleet overview", "Shift handover briefing"],
        "actions": [],
        "data_scope": "on_demand_detail",
        "analyzer_used": "compare_devices",
    }
