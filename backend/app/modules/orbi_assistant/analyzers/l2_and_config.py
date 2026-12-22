"""L2 MAC tables, interface counters, config diffs, and SNMP trap/syslog analyzers."""

import difflib
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from sqlalchemy import desc, or_

from app.models_network import (
    DeviceConfigSnapshot,
    DeviceInterfaceState,
    InterfaceMetricHistory,
    NetworkDevice,
    OLTInterface,
    OLTMacOfflineLog,
    OLTOnu,
    OLTPonMacEntry,
    SNMPTrapEvent,
    SyslogMessage,
)
from app.routes.auth_utils import apply_device_tenant_scope

from ..llm_router import sanitize_for_external_llm
from ..timeline import paginate_items


def _scoped_device_ids(user: Any) -> List[int]:
    devs = apply_device_tenant_scope(
        NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)),
        NetworkDevice,
        user,
    ).all()
    return [d.id for d in devs]


def _redact_config_line(line: str) -> str:
    low = line.lower()
    if any(k in low for k in ("password", "secret", "community", "snmp-server host", "rocommunity", "rwcommunity", "priv-key", "auth-key", "enable secret", "wpa-psk", "pre-shared-key", "api-key", "bearer ")):
        cleaned = sanitize_for_external_llm(line)
        if cleaned == line:
            prefix = line.split()[0] if line.split() else ""
            return f"{prefix} [REDACTED]"
        return cleaned
    return line


def analyze_mac_table_and_offline_logs(
    device: Optional[NetworkDevice],
    onu: Optional[OLTOnu],
    macs: List[str],
    time_window: Dict[str, Any],
    user: Any,
    client: str = "web",
    offset: int = 0,
    wants_offline: bool = False,
) -> Dict[str, Any]:
    """Inspect OLTPonMacEntry learned MACs and OLTMacOfflineLog transitions."""
    dev_ids = [device.id] if device else _scoped_device_ids(user)
    if not dev_ids:
        return {
            "state": "idle",
            "reply": "No accessible OLTs found in your scope for MAC table lookup.",
            "cards": [],
            "suggestions": ["Show fleet overview"],
            "actions": [],
            "data_scope": "on_demand_detail",
            "analyzer_used": "mac_table",
        }

    norm_mac = macs[0].lower().replace("-", ":").replace(".", "") if macs else ""

    if wants_offline:
        q = OLTMacOfflineLog.query.filter(OLTMacOfflineLog.olt_id.in_(dev_ids))
        if onu:
            q = q.filter(OLTMacOfflineLog.onu_id == onu.id)
        if norm_mac:
            q = q.filter(OLTMacOfflineLog.mac_address.ilike(f"%{macs[0][:8]}%"))
        if time_window.get("is_explicit"):
            q = q.filter(
                OLTMacOfflineLog.offline_at >= time_window["start_utc"],
                OLTMacOfflineLog.offline_at <= time_window["end_utc"],
            )
        all_rows = q.order_by(desc(OLTMacOfflineLog.offline_at)).limit(200).all()
        page_rows, pg = paginate_items(all_rows, client=client, offset=offset)
        rows = [
            [
                r.mac_address or "-",
                str(r.vlan_id or "-"),
                r.status or "-",
                r.offline_at.strftime("%m-%d %H:%M") if r.offline_at else "-",
            ]
            for r in page_rows
        ]
        cards = []
        if rows:
            cards.append({
                "type": "table",
                "title": f"MAC Offline Logs ({len(all_rows)} matched)",
                "columns": ["MAC", "VLAN", "Status", "Offline UTC"],
                "rows": rows,
            })
        return {
            "state": "warning" if all_rows else "healthy",
            "reply": f"Found {len(all_rows)} MAC offline transition(s)" + (f" for {device.name}." if device else " across your OLTs."),
            "cards": cards,
            "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Show learned MAC table", "Show fleet overview"],
            "actions": [{"label": "Open OLT Management", "href": "/portals/network/olt-details.html"}],
            "pagination": pg,
            "data_scope": "on_demand_detail",
            "analyzer_used": "mac_offline_logs",
        }

    q = OLTPonMacEntry.query.filter(OLTPonMacEntry.olt_id.in_(dev_ids))
    if onu:
        q = q.filter(OLTPonMacEntry.onu_id == onu.id)
    if macs:
        q = q.filter(OLTPonMacEntry.mac_address.ilike(f"%{macs[0][:8]}%"))
    all_entries = q.order_by(desc(OLTPonMacEntry.last_seen_at)).limit(250).all()
    page_entries, pg = paginate_items(all_entries, client=client, offset=offset)

    cards: List[Dict[str, Any]] = []
    if page_entries:
        cards.append({
            "type": "table",
            "title": f"Learned MAC Table ({len(all_entries)} matched)",
            "columns": ["MAC", "PON/ONU", "VLAN", "Status"],
            "rows": [
                [
                    e.mac_address or "-",
                    f"{e.pon_id}/{e.onu_index if e.onu_index is not None else '-'}",
                    str(e.vlan_id or 1),
                    e.status or "ACTIVE",
                ]
                for e in page_entries
            ],
        })
    target = f"ONU {onu.serial_number}" if onu else (device.name if device else "accessible OLTs")
    return {
        "state": "healthy" if all_entries else "idle",
        "reply": f"Found {len(all_entries)} learned MAC entr{'y' if len(all_entries) == 1 else 'ies'} on {target}.",
        "cards": cards,
        "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Show MAC offline logs", "Show fleet overview"],
        "actions": [{"label": "Open OLT Management", "href": "/portals/network/olt-details.html"}],
        "pagination": pg,
        "data_scope": "on_demand_detail",
        "analyzer_used": "mac_table",
    }


def analyze_interface_details(
    device: Optional[NetworkDevice],
    time_window: Dict[str, Any],
    user: Any,
    client: str = "web",
    offset: int = 0,
    errors_only: bool = False,
) -> Dict[str, Any]:
    """Return DeviceInterfaceState and OLTInterface counters with optional error filtering."""
    dev_ids = [device.id] if device else _scoped_device_ids(user)
    if not dev_ids:
        return {
            "state": "idle",
            "reply": "No accessible devices found for interface inspection.",
            "cards": [],
            "suggestions": ["Show fleet overview"],
            "actions": [],
            "data_scope": "on_demand_detail",
            "analyzer_used": "interface_details",
        }

    records: List[Dict[str, Any]] = []
    d_ifaces = (
        DeviceInterfaceState.query.filter(
            DeviceInterfaceState.device_id.in_(dev_ids),
            DeviceInterfaceState.is_deleted.is_(False),
        )
        .limit(200)
        .all()
    )
    for iface in d_ifaces:
        errs = int((iface.in_errors or 0) + (iface.out_errors or 0))
        disc = int((iface.in_discards or 0) + (getattr(iface, "out_discards", 0) or 0))
        if errors_only and errs == 0 and disc == 0:
            continue
        records.append({
            "name": iface.name or f"if{iface.if_index}",
            "status": iface.oper_status or "unknown",
            "errors": errs,
            "discards": disc,
            "rx_mbps": round(float(getattr(iface, "rx_rate_mbps", 0.0) or 0.0), 1),
            "tx_mbps": round(float(getattr(iface, "tx_rate_mbps", 0.0) or 0.0), 1),
        })

    o_ifaces = OLTInterface.query.filter(OLTInterface.olt_id.in_(dev_ids)).limit(200).all()
    for iface in o_ifaces:
        errs = int((iface.rx_errors or 0) + (iface.tx_errors or 0))
        disc = int((iface.rx_discards or 0) + (iface.tx_discards or 0))
        if errors_only and errs == 0 and disc == 0:
            continue
        records.append({
            "name": iface.name or f"if{iface.if_index}",
            "status": iface.oper_status or "unknown",
            "errors": errs,
            "discards": disc,
            "rx_mbps": round(float((iface.rx_bytes_sec or 0) * 8 / 1_000_000.0), 1),
            "tx_mbps": round(float((iface.tx_bytes_sec or 0) * 8 / 1_000_000.0), 1),
        })

    records.sort(key=lambda r: (r["errors"] + r["discards"]), reverse=True)
    page_rows, pg = paginate_items(records, client=client, offset=offset)
    noisy_cnt = sum(1 for r in records if (r["errors"] + r["discards"]) > 0)

    cards: List[Dict[str, Any]] = []
    if page_rows:
        cards.append({
            "type": "table",
            "title": f"Interfaces ({len(records)} total, {noisy_cnt} with errors/discards)",
            "columns": ["Interface", "Status", "Errors", "Discards", "Rx/Tx Mbps"],
            "rows": [
                [r["name"], r["status"], str(r["errors"]), str(r["discards"]), f"{r['rx_mbps']}/{r['tx_mbps']}"]
                for r in page_rows
            ],
        })

    # Include recent InterfaceMetricHistory sample count if explicit device selected
    hist_note = ""
    if device:
        h_cnt = InterfaceMetricHistory.query.filter(
            InterfaceMetricHistory.device_id == device.id,
            InterfaceMetricHistory.created_at >= time_window["start_utc"],
            InterfaceMetricHistory.created_at <= time_window["end_utc"],
        ).count()
        if h_cnt:
            hist_note = f" ({h_cnt} historical counter sample(s) recorded in this window)."

    target = device.name if device else "accessible devices"
    return {
        "state": "warning" if noisy_cnt else "healthy",
        "reply": f"Inspected {len(records)} interface(s) on {target}: {noisy_cnt} with errors or discards{hist_note}",
        "cards": cards,
        "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Show timeline in last 60 minutes", "Show fleet overview"],
        "actions": [],
        "pagination": pg,
        "data_scope": "on_demand_detail",
        "analyzer_used": "interface_details",
    }


def analyze_config_diff(
    device: Optional[NetworkDevice],
    user: Any,
    client: str = "web",
) -> Dict[str, Any]:
    """Compare latest two DeviceConfigSnapshot revisions with strict secret redaction."""
    dev_ids = [device.id] if device else _scoped_device_ids(user)
    if not dev_ids:
        return {
            "state": "idle",
            "reply": "No accessible devices found for config diff inspection.",
            "cards": [],
            "suggestions": ["Show fleet overview"],
            "actions": [],
            "data_scope": "on_demand_detail",
            "analyzer_used": "config_diff",
        }

    q = DeviceConfigSnapshot.query.filter(DeviceConfigSnapshot.device_id.in_(dev_ids))
    snaps = q.order_by(desc(DeviceConfigSnapshot.created_at)).limit(2).all()
    if not snaps:
        return {
            "state": "idle",
            "reply": f"No config backup snapshots captured yet for {device.name if device else 'your devices'}.",
            "cards": [],
            "suggestions": ["Check health of fleet"] + ([f"Backup config of {device.name}"] if device else []),
            "actions": (
                [{"type": "orbi_action", "action_id": "config_backup", "device_id": device.id, "label": "Backup Config", "confirm_text": f"Capture SSH config snapshot for {device.name}?"}]
                if device else []
            ),
            "data_scope": "on_demand_detail",
            "analyzer_used": "config_diff",
        }

    latest = snaps[0]
    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": f"Latest Snapshot ({latest.vendor or 'generic'})",
            "items": [
                {"label": "Revision", "value": (latest.sha256_hash or "")[:10], "tone": "brand"},
                {"label": "Changed", "value": "YES" if latest.has_changes else "NO", "tone": "warning" if latest.has_changes else "success"},
                {"label": "Lines", "value": str(latest.line_count or 0), "tone": "neutral"},
                {"label": "By", "value": latest.captured_by or "system", "tone": "neutral"},
            ],
        }
    ]

    if len(snaps) == 2:
        old_lines = [_redact_config_line(l) for l in (snaps[1].config_text or "").splitlines()]
        new_lines = [_redact_config_line(l) for l in (latest.config_text or "").splitlines()]
        diff_lines = list(
            difflib.unified_diff(
                old_lines,
                new_lines,
                fromfile=f"rev-{(snaps[1].sha256_hash or '')[:8]}",
                tofile=f"rev-{(latest.sha256_hash or '')[:8]}",
                lineterm="",
                n=1,
            )
        )
        max_lines = 40 if client == "mobile" else 100
        if diff_lines:
            cards.append({
                "type": "cli",
                "title": "Secret-Redacted Config Diff",
                "code": "\n".join(diff_lines[:max_lines]),
            })
            reply = f"Found {len([l for l in diff_lines if l.startswith(('+', '-')) and not l.startswith(('+++', '---'))])} changed line(s) between the last two snapshots (secrets redacted)."
            state = "warning"
        else:
            reply = "The latest two configuration snapshots are identical (no drift detected)."
            state = "healthy"
    else:
        reply = f"Only 1 config snapshot exists (revision {(latest.sha256_hash or '')[:10]}). Capture another snapshot to view diffs."
        state = "idle"

    return {
        "state": state,
        "reply": reply,
        "cards": cards,
        "suggestions": ["Show audit logs", "Show fleet overview"],
        "actions": [],
        "data_scope": "on_demand_detail",
        "analyzer_used": "config_diff",
    }


def analyze_traps_and_syslog(
    device: Optional[NetworkDevice],
    time_window: Dict[str, Any],
    user: Any,
    client: str = "web",
    offset: int = 0,
    mode: str = "both",
) -> Dict[str, Any]:
    """Search SNMPTrapEvent and SyslogMessage with secret redaction and pagination."""
    dev_ids = [device.id] if device else _scoped_device_ids(user)
    items: List[Dict[str, Any]] = []

    if mode in ("both", "traps"):
        tq = SNMPTrapEvent.query.filter(
            SNMPTrapEvent.received_at >= time_window["start_utc"],
            SNMPTrapEvent.received_at <= time_window["end_utc"],
        )
        if device:
            tq = tq.filter(or_(SNMPTrapEvent.device_id == device.id, SNMPTrapEvent.source_ip == device.ip_address))
        elif dev_ids:
            tq = tq.filter(SNMPTrapEvent.device_id.in_(dev_ids))
        for tr in tq.order_by(desc(SNMPTrapEvent.received_at)).limit(150).all():
            items.append({
                "ts": tr.received_at,
                "kind": "TRAP",
                "src": tr.source_ip or "-",
                "title": f"{tr.trap_name or tr.trap_oid} [{tr.severity}]",
                "detail": sanitize_for_external_llm(tr.summary or "")[:180],
            })

    if mode in ("both", "syslog"):
        sq = SyslogMessage.query.filter(
            SyslogMessage.received_at >= time_window["start_utc"],
            SyslogMessage.received_at <= time_window["end_utc"],
        )
        if device:
            sq = sq.filter(or_(SyslogMessage.device_id == device.id, SyslogMessage.source_ip == device.ip_address))
        elif dev_ids:
            sq = sq.filter(SyslogMessage.device_id.in_(dev_ids))
        for sl in sq.order_by(desc(SyslogMessage.received_at)).limit(150).all():
            items.append({
                "ts": sl.received_at,
                "kind": "SYSLOG",
                "src": sl.source_ip or "-",
                "title": f"({sl.severity_label or 'info'}) {sl.app_name or 'sys'}",
                "detail": sanitize_for_external_llm(sl.message or "")[:180],
            })

    items.sort(key=lambda x: x["ts"] or time_window["start_utc"], reverse=True)
    page_items, pg = paginate_items(items, client=client, offset=offset)

    cards = []
    if page_items:
        cards.append({
            "type": "timeline",
            "title": f"Traps & Syslog ({len(items)} matched)",
            "items": [
                {
                    "title": f"[{i['ts'].strftime('%m-%d %H:%M:%S') if i['ts'] else '--'}] {i['kind']} {i['title']} ({i['src']})",
                    "meta": i["detail"],
                }
                for i in page_items
            ],
        })

    return {
        "state": "warning" if items else "healthy",
        "reply": f"Found {len(items)} trap/syslog event(s) over {time_window['label']} (secrets redacted).",
        "cards": cards,
        "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Show timeline in same window", "Show fleet overview"],
        "actions": [{"label": "Open Ops Workbench", "href": "/portals/network/workbench.html"}],
        "pagination": pg,
        "data_scope": "on_demand_detail",
        "analyzer_used": "traps_syslog",
    }
