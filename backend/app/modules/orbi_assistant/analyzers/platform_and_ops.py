"""Notification delivery proof, poller/platform health, audits, and incidents/maintenance analyzers."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from sqlalchemy import desc, or_

from app.models import (
    AuditLog,
    InAppNotification,
    MobilePairedDevice,
    MobilePushToken,
    NotificationLog,
    NotificationRule,
    Role,
    User,
    UserNotificationSchedule,
)
from app.models_network import (
    ApiKey,
    DeviceWriteAuditLog,
    MaintenanceWindow,
    NetworkDevice,
    NetworkIncident,
    OLTAuditLog,
    OLTDowntimeLog,
    OLTNotificationRule,
    ONUDowntimeLog,
    PollerDeviceLease,
    PollerNode,
    TenantBranding,
    WebhookIntegration,
)
from app.routes.auth_utils import apply_device_tenant_scope, is_global_tenant_user

from ..llm_router import sanitize_for_external_llm
from ..timeline import paginate_items


def analyze_notification_delivery(
    device: Optional[NetworkDevice],
    time_window: Dict[str, Any],
    user: Any,
    client: str = "web",
    offset: int = 0,
) -> Dict[str, Any]:
    """Explain why an alert was or was not delivered using rules, schedules, quiet hours, and logs."""
    user_id = getattr(user, "id", None)
    rules_cnt = NotificationRule.query.count()
    disabled_rules = NotificationRule.query.filter(NotificationRule.dispatch_mode == "DISABLED").count()
    olt_rules_cnt = OLTNotificationRule.query.filter(OLTNotificationRule.is_enabled.is_(True)).count()

    logs_q = NotificationLog.query.filter(
        NotificationLog.created_at >= time_window["start_utc"],
        NotificationLog.created_at <= time_window["end_utc"],
    )
    if device and device.name:
        logs_q = logs_q.filter(
            or_(NotificationLog.reference_id == str(device.id), NotificationLog.message_body.ilike(f"%{device.name}%"))
        )
    logs = logs_q.order_by(desc(NotificationLog.created_at)).limit(120).all()
    failed = sum(1 for l in logs if (l.status or "").upper() == "FAILED")

    # User's own push prefs & quiet hours (never expose raw device_token!)
    push_summary = "No mobile push registration found"
    if user_id:
        toks = MobilePushToken.query.filter_by(user_id=user_id).all()
        if toks:
            t0 = toks[0]
            qh = f"quiet {t0.quiet_hours_start}-{t0.quiet_hours_end}" if t0.quiet_hours_enabled else "quiet hours OFF"
            push_summary = f"{len(toks)} device(s), min severity {t0.min_severity}, {qh}"

    sched_count = UserNotificationSchedule.query.filter_by(user_id=user_id).count() if user_id else 0
    in_app_unread = (
        InAppNotification.query.filter_by(user_id=user_id, is_read=False).count()
        if user_id and hasattr(InAppNotification, "is_read")
        else 0
    )

    page_logs, pg = paginate_items(logs, client=client, offset=offset)
    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": "Alert Rules & Delivery Health",
            "items": [
                {"label": "Rules (Off)", "value": f"{rules_cnt} ({disabled_rules})", "tone": "brand"},
                {"label": "OLT Rules On", "value": str(olt_rules_cnt), "tone": "success" if olt_rules_cnt else "neutral"},
                {"label": "Sent / Failed", "value": f"{len(logs) - failed} / {failed}", "tone": "danger" if failed else "success"},
                {"label": "Unread In-App", "value": str(in_app_unread), "tone": "neutral"},
            ],
        }
    ]
    if page_logs:
        cards.append({
            "type": "list",
            "title": f"Notification Delivery Log ({len(logs)})",
            "items": [
                {
                    "title": f"[{l.status}] {l.channel} - {l.event_key}",
                    "meta": f"To {l.recipient} | {l.created_at.strftime('%m-%d %H:%M') if l.created_at else '-'}" + (f" | Err: {l.error_details[:80]}" if l.error_details else ""),
                }
                for l in page_logs
            ],
        })

    return {
        "state": "warning" if failed else "healthy",
        "reply": (
            f"Notification check ({time_window['label']}): {len(logs)} delivery record(s) ({failed} failed). "
            f"Mobile push: {push_summary}. Personal schedules configured: {sched_count}."
        ),
        "cards": cards,
        "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Show active maintenance windows", "Show fleet overview"],
        "actions": [{"label": "Open Notifications", "href": "/portals/network/notifications.html"}],
        "pagination": pg,
        "data_scope": "on_demand_detail",
        "analyzer_used": "notification_delivery",
    }


def analyze_poller_and_platform(
    user: Any,
    client: str = "web",
) -> Dict[str, Any]:
    """Summarize PollerNode heartbeats, leases, webhooks, API keys (metadata only), roles & paired devices."""
    now_u = datetime.utcnow()
    nodes = PollerNode.query.filter(PollerNode.is_deleted.is_(False)).all()
    leases_active = PollerDeviceLease.query.filter(
        PollerDeviceLease.is_deleted.is_(False),
        PollerDeviceLease.expires_at >= now_u,
    ).count()
    stale_nodes = [
        n for n in nodes if not n.last_heartbeat or (now_u - n.last_heartbeat).total_seconds() > 180
    ]

    is_admin = bool(is_global_tenant_user(user))
    webhooks = WebhookIntegration.query.filter(WebhookIntegration.is_deleted.is_(False)).all()
    wh_items = [
        {
            "title": f"{w.name} ({w.connector_type})",
            "meta": f"Host: {urlparse(w.target_url or '').netloc or 'invalid'} | Active: {bool(w.is_active)} | Last HTTP: {w.last_status_code or '-'}",
        }
        for w in webhooks[:10]
    ]

    # Strict metadata only on ApiKey (NEVER key_hash!)
    api_keys_active = ApiKey.query.filter(ApiKey.is_active.is_(True), ApiKey.revoked.is_(False)).count()
    branding = TenantBranding.query.filter(TenantBranding.is_deleted.is_(False)).first()

    metric_items = [
        {"label": "Pollers (Stale)", "value": f"{len(nodes)} ({len(stale_nodes)})", "tone": "danger" if stale_nodes else "success"},
        {"label": "Active Leases", "value": str(leases_active), "tone": "brand"},
        {"label": "Webhooks", "value": str(len(webhooks)), "tone": "neutral"},
        {"label": "API Keys On", "value": str(api_keys_active), "tone": "neutral"},
    ]
    if is_admin:
        metric_items.append({"label": "Users / Roles", "value": f"{User.query.count()} / {Role.query.count()}", "tone": "neutral"})
        paired_cnt = MobilePairedDevice.query.filter_by(is_active=True).count()
        metric_items.append({"label": "Paired Mobiles", "value": str(paired_cnt), "tone": "brand"})
    else:
        uid = getattr(user, "id", None)
        my_paired = MobilePairedDevice.query.filter_by(user_id=uid, is_active=True).count() if uid else 0
        metric_items.append({"label": "My Mobiles", "value": str(my_paired), "tone": "brand"})

    cards: List[Dict[str, Any]] = [{"type": "metrics", "title": "Poller & Platform Health", "items": metric_items}]
    if wh_items:
        cards.append({"type": "list", "title": "Webhook Connectors (Secrets Redacted)", "items": wh_items})

    org_label = branding.org_name if branding else "OrbiNMS"
    return {
        "state": "warning" if stale_nodes else "healthy",
        "reply": (
            f"Platform status ({org_label}): {len(nodes)} poller node(s) ({len(stale_nodes)} stale), "
            f"{leases_active} active device lease(s), {len(webhooks)} webhook connector(s), {api_keys_active} active API key(s)."
        ),
        "cards": cards,
        "suggestions": ["Show audit logs", "Show fleet overview"],
        "actions": [{"label": "Open Settings", "href": "/portals/network/settings.html"}],
        "data_scope": "on_demand_detail",
        "analyzer_used": "poller_platform",
    }


def analyze_audit_logs(
    device: Optional[NetworkDevice],
    time_window: Dict[str, Any],
    user: Any,
    client: str = "web",
    offset: int = 0,
) -> Dict[str, Any]:
    """Query DeviceWriteAuditLog, OLTAuditLog, and AuditLog (who changed what and when)."""
    is_admin = bool(is_global_tenant_user(user))
    scoped_ids = [device.id] if device else [
        d.id for d in apply_device_tenant_scope(NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)), NetworkDevice, user).all()
    ]
    rows: List[Dict[str, Any]] = []

    wq = DeviceWriteAuditLog.query.filter(
        DeviceWriteAuditLog.created_at >= time_window["start_utc"],
        DeviceWriteAuditLog.created_at <= time_window["end_utc"],
    )
    if scoped_ids:
        wq = wq.filter(DeviceWriteAuditLog.device_id.in_(scoped_ids))
    for w in wq.order_by(desc(DeviceWriteAuditLog.created_at)).limit(80).all():
        rows.append({
            "ts": w.created_at,
            "title": f"[RW/{w.status}] {w.operation} on {w.device_name or w.device_ip}",
            "meta": f"By {w.user_name or 'operator'} via {w.transport}" + (f" | Reason: {w.reason}" if getattr(w, "reason", None) else ""),
        })

    oq = OLTAuditLog.query.filter(
        OLTAuditLog.created_at >= time_window["start_utc"],
        OLTAuditLog.created_at <= time_window["end_utc"],
    )
    if scoped_ids:
        oq = oq.filter(OLTAuditLog.olt_id.in_(scoped_ids))
    for o in oq.order_by(desc(OLTAuditLog.created_at)).limit(60).all():
        rows.append({
            "ts": o.created_at,
            "title": f"[OLT] {o.action} (OLT #{o.olt_id})",
            "meta": f"By {o.user_name or 'system'} | {sanitize_for_external_llm(o.details or '')[:120]}",
        })

    if is_admin and not device:
        aq = AuditLog.query.filter(
            AuditLog.timestamp >= time_window["start_utc"],
            AuditLog.timestamp <= time_window["end_utc"],
        )
        for a in aq.order_by(desc(AuditLog.timestamp)).limit(60).all():
            rows.append({
                "ts": a.timestamp,
                "title": f"[SYS/{a.module}] {a.action}",
                "meta": f"By {a.user_name or 'system'} | Record {a.record_id or '-'}",
            })

    rows.sort(key=lambda r: r["ts"] or time_window["start_utc"], reverse=True)
    page_rows, pg = paginate_items(rows, client=client, offset=offset)

    cards = []
    if page_rows:
        cards.append({
            "type": "timeline",
            "title": f"Audit Trail ({len(rows)} matched)",
            "items": [
                {
                    "title": f"[{r['ts'].strftime('%m-%d %H:%M') if r['ts'] else '--'}] {r['title']}",
                    "meta": r["meta"],
                }
                for r in page_rows
            ],
        })

    return {
        "state": "healthy" if rows else "idle",
        "reply": f"Found {len(rows)} audit entry/entries over {time_window['label']}.",
        "cards": cards,
        "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Show config diff", "Show fleet overview"],
        "actions": [{"label": "Open Ops Workbench", "href": "/portals/network/workbench.html"}],
        "pagination": pg,
        "data_scope": "on_demand_detail",
        "analyzer_used": "audit_logs",
    }


def analyze_incidents_and_maintenance(
    device: Optional[NetworkDevice],
    time_window: Dict[str, Any],
    user: Any,
    client: str = "web",
    offset: int = 0,
) -> Dict[str, Any]:
    """Summarize NetworkIncident, MaintenanceWindow, and recent downtime logs."""
    mw_q = MaintenanceWindow.query.filter(
        MaintenanceWindow.start_time <= time_window["end_utc"],
        MaintenanceWindow.end_time >= time_window["start_utc"],
    )
    if device:
        mw_q = mw_q.filter(or_(MaintenanceWindow.device_id == device.id, MaintenanceWindow.device_id.is_(None)))
    mws = mw_q.order_by(desc(MaintenanceWindow.start_time)).limit(30).all()

    inc_q = NetworkIncident.query.filter(
        NetworkIncident.started_at >= time_window["start_utc"],
        NetworkIncident.started_at <= time_window["end_utc"],
    )
    if device and device.name:
        inc_q = inc_q.filter(NetworkIncident.device_name == device.name)
    incs = inc_q.order_by(desc(NetworkIncident.started_at)).limit(40).all()

    scoped_ids = [device.id] if device else [
        d.id for d in apply_device_tenant_scope(NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)), NetworkDevice, user).all()
    ]
    olt_dts = (
        OLTDowntimeLog.query.filter(
            OLTDowntimeLog.olt_id.in_(scoped_ids),
            OLTDowntimeLog.started_at >= time_window["start_utc"],
        ).count()
        if scoped_ids else 0
    )
    onu_dts = (
        ONUDowntimeLog.query.filter(
            ONUDowntimeLog.olt_id.in_(scoped_ids),
            ONUDowntimeLog.started_at >= time_window["start_utc"],
        ).count()
        if scoped_ids else 0
    )

    items = [
        {
            "title": f"[MAINT] {mw.title} ({'ACTIVE' if mw.is_active else 'OFF'})",
            "meta": f"{mw.start_time.strftime('%m-%d %H:%M') if mw.start_time else '?'} to {mw.end_time.strftime('%m-%d %H:%M') if mw.end_time else '?'} | {mw.reason or ''}",
        }
        for mw in mws
    ] + [
        {
            "title": f"[INCIDENT/{inc.severity.upper()}] {inc.incident_number}: {inc.title}",
            "meta": f"Status {inc.status} | Affected {inc.affected_count or 0} | Root cause: {inc.root_cause or 'pending'}",
        }
        for inc in incs
    ]

    page_items, pg = paginate_items(items, client=client, offset=offset)
    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": "Incidents, Maintenance & Downtime",
            "items": [
                {"label": "Incidents", "value": str(len(incs)), "tone": "danger" if any(i.status != "resolved" for i in incs) else "success"},
                {"label": "Maintenance", "value": str(len(mws)), "tone": "brand"},
                {"label": "OLT Downtimes", "value": str(olt_dts), "tone": "warning" if olt_dts else "success"},
                {"label": "ONU Downtimes", "value": str(onu_dts), "tone": "warning" if onu_dts else "success"},
            ],
        }
    ]
    if page_items:
        cards.append({"type": "list", "title": "Maintenance Windows & Incidents", "items": page_items})

    return {
        "state": "critical" if any(i.status != "resolved" for i in incs) else ("warning" if mws else "healthy"),
        "reply": f"Over {time_window['label']}: {len(incs)} incident(s), {len(mws)} overlapping maintenance window(s), {olt_dts} OLT downtime event(s), and {onu_dts} ONU downtime event(s).",
        "cards": cards,
        "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Show timeline in same window", "Show fleet overview"],
        "actions": [{"label": "Open Downtime Logs", "href": "/portals/network/downtime.html"}],
        "pagination": pg,
        "data_scope": "on_demand_detail",
        "analyzer_used": "incidents_maintenance",
    }
