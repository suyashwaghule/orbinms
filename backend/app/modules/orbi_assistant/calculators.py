"""Live field engineering calculators for Optical Link Budget, CIDR Subnets, and SLA %."""

import ipaddress
import re
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from app.models_network import NetworkDevice, OLTDowntimeLog, ONUDowntimeLog, OLTOnu
from app.routes.auth_utils import apply_device_tenant_scope


_SPLITTER_LOSS_DB = {
    2: 3.5,
    4: 7.2,
    8: 10.5,
    16: 13.8,
    32: 17.2,
    64: 20.5,
}

_CIDR_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)/\d{1,2}\b")
_SPLIT_RE = re.compile(r"\b1\s*:\s*(2|4|8|16|32|64)\b")
_KM_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*km\b", re.IGNORECASE)
_TX_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*dbm\b", re.IGNORECASE)
_CONN_RE = re.compile(r"\b(\d{1,2})\s*(?:connector|patch|sc|apc|upc)\b", re.IGNORECASE)
_SPLICE_RE = re.compile(r"\b(\d{1,2})\s*splice", re.IGNORECASE)
_SLA_RE = re.compile(r"\b(9\d(?:\.\d{1,4})?)\s*%")


def calculate_optical_budget(text: str) -> Dict[str, Any]:
    """Calculate expected ONU Rx dBm using standard GPON loss parameters."""
    m_split = _SPLIT_RE.search(text or "")
    split_ratio = int(m_split.group(1)) if m_split else 32
    splitter_loss = _SPLITTER_LOSS_DB.get(split_ratio, 17.2)

    m_km = _KM_RE.search(text or "")
    distance_km = float(m_km.group(1)) if m_km else 2.0

    m_tx = _TX_RE.search(text or "")
    olt_tx = float(m_tx.group(1)) if m_tx else 4.0  # Typical Class B+/C+ SFP Tx

    m_conn = _CONN_RE.search(text or "")
    connectors = int(m_conn.group(1)) if m_conn else 4

    m_spl = _SPLICE_RE.search(text or "")
    splices = int(m_spl.group(1)) if m_spl else 4

    fiber_loss = round(distance_km * 0.35, 2)  # 1310nm worst-case dB/km
    conn_loss = round(connectors * 0.5, 2)
    splice_loss = round(splices * 0.1, 2)
    total_loss = round(splitter_loss + fiber_loss + conn_loss + splice_loss, 2)
    expected_rx = round(olt_tx - total_loss, 2)

    if expected_rx < -28.0:
        state = "critical"
        verdict = "FAIL (below -28 dBm GPON B+ floor)"
    elif expected_rx < -25.0:
        state = "warning"
        verdict = "MARGINAL (-25 to -28 dBm warning band)"
    elif expected_rx > -7.0:
        state = "warning"
        verdict = "TOO HOT (add inline attenuator)"
    else:
        state = "healthy"
        verdict = "PASS (healthy GPON margin)"

    reply = (
        f"Optical link budget ({olt_tx:+.1f} dBm Tx, 1:{split_ratio} splitter, {distance_km} km, "
        f"{connectors} connectors, {splices} splices): total loss {total_loss} dB -> "
        f"expected ONU Rx {expected_rx} dBm — {verdict}."
    )
    return {
        "state": state,
        "reply": reply,
        "cards": [
            {
                "type": "metrics",
                "title": "GPON Optical Link Budget",
                "items": [
                    {"label": "OLT Tx", "value": f"{olt_tx:+.1f} dBm", "tone": "brand"},
                    {"label": f"1:{split_ratio} Split", "value": f"-{splitter_loss} dB", "tone": "neutral"},
                    {"label": f"Fiber ({distance_km} km)", "value": f"-{fiber_loss} dB", "tone": "neutral"},
                    {"label": "Conn + Splice", "value": f"-{round(conn_loss + splice_loss, 2)} dB", "tone": "neutral"},
                    {"label": "Total Loss", "value": f"{total_loss} dB", "tone": "warning" if total_loss > 28 else "neutral"},
                    {"label": "Est. ONU Rx", "value": f"{expected_rx} dBm", "tone": "danger" if state == "critical" else ("warning" if state == "warning" else "success")},
                ],
            }
        ],
        "suggestions": ["Explain LOS vs Dying Gasp", "Optical budget 1:16 3km", "Show fleet overview"],
        "actions": [],
        "data_scope": "on_demand_detail",
        "analyzer_used": "calc_optical_budget",
    }


def calculate_cidr_subnet(text: str) -> Dict[str, Any]:
    """Compute IPv4/IPv6 CIDR network details."""
    m = _CIDR_RE.search(text or "")
    if not m:
        return {
            "state": "idle",
            "reply": "Include a CIDR block to calculate, e.g. 'subnet 10.10.20.0/26'.",
            "cards": [],
            "suggestions": ["subnet 10.10.20.0/26", "Audit IPAM pools"],
            "actions": [],
            "data_scope": "on_demand_detail",
            "analyzer_used": "calc_cidr",
        }
    try:
        net = ipaddress.ip_network(m.group(0), strict=False)
    except ValueError as exc:
        return {
            "state": "warning",
            "reply": f"Invalid CIDR '{m.group(0)}': {exc}",
            "cards": [],
            "suggestions": ["subnet 10.10.20.0/26"],
            "actions": [],
            "data_scope": "on_demand_detail",
            "analyzer_used": "calc_cidr",
        }

    total = net.num_addresses
    usable = max(0, total - 2) if (net.version == 4 and net.prefixlen <= 30) else total
    hosts = list(net.hosts()) if (net.version == 4 and net.prefixlen >= 16) else []
    first_h = str(hosts[0]) if hosts else str(net.network_address)
    last_h = str(hosts[-1]) if hosts else str(net.broadcast_address)

    return {
        "state": "healthy",
        "reply": f"CIDR {net}: {usable} usable host(s) ({first_h} to {last_h}), netmask {net.netmask}.",
        "cards": [
            {
                "type": "metrics",
                "title": f"Subnet Calculator: {net}",
                "items": [
                    {"label": "Network", "value": str(net.network_address), "tone": "brand"},
                    {"label": "Broadcast", "value": str(net.broadcast_address), "tone": "neutral"},
                    {"label": "Netmask", "value": str(net.netmask), "tone": "neutral"},
                    {"label": "Usable Hosts", "value": f"{usable} ({total} total)", "tone": "success"},
                    {"label": "Host Range", "value": f"{first_h} - {last_h}", "tone": "neutral"},
                ],
            }
        ],
        "suggestions": ["Audit IPAM pools", "Show IP sub-pools"],
        "actions": [{"label": "Open IP Management", "href": "/portals/network/ip-management.html"}],
        "data_scope": "on_demand_detail",
        "analyzer_used": "calc_cidr",
    }


def calculate_sla(
    text: str,
    device: Optional[NetworkDevice],
    onu: Optional[OLTOnu],
    time_window: Dict[str, Any],
    user: Any,
) -> Dict[str, Any]:
    """Compute either SLA downtime allowance (e.g. 'sla 99.9%') or live measured SLA from downtime logs."""
    m_sla = _SLA_RE.search(text or "")
    if m_sla and not device and not onu:
        pct = float(m_sla.group(1))
        down_frac = max(0.0, (100.0 - pct) / 100.0)
        day_m = round(down_frac * 1440.0, 2)
        month_m = round(down_frac * 43200.0, 1)
        year_h = round(down_frac * 8760.0, 2)
        return {
            "state": "healthy",
            "reply": f"{pct}% SLA allows {day_m} min/day, {month_m} min/month (30d), or {year_h} hours/year of downtime.",
            "cards": [
                {
                    "type": "metrics",
                    "title": f"SLA Budget: {pct}%",
                    "items": [
                        {"label": "Per Day", "value": f"{day_m} min", "tone": "neutral"},
                        {"label": "Per 30 Days", "value": f"{month_m} min", "tone": "brand"},
                        {"label": "Per Year", "value": f"{year_h} hrs", "tone": "neutral"},
                    ],
                }
            ],
            "suggestions": ["Show fleet overview", "Show incidents and maintenance"],
            "actions": [],
            "data_scope": "on_demand_detail",
            "analyzer_used": "calc_sla",
        }

    # Live measured SLA over time window
    start_u = time_window["start_utc"]
    end_u = time_window["end_utc"]
    span_sec = max(60.0, (end_u - start_u).total_seconds())

    if onu:
        logs = ONUDowntimeLog.query.filter(ONUDowntimeLog.onu_id == onu.id, ONUDowntimeLog.started_at >= start_u).all()
        target = f"ONU {onu.serial_number}"
    elif device:
        logs = OLTDowntimeLog.query.filter(OLTDowntimeLog.olt_id == device.id, OLTDowntimeLog.started_at >= start_u).all()
        target = device.name
    else:
        devs = apply_device_tenant_scope(NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)), NetworkDevice, user).all()
        dev_ids = [d.id for d in devs]
        logs = OLTDowntimeLog.query.filter(OLTDowntimeLog.olt_id.in_(dev_ids), OLTDowntimeLog.started_at >= start_u).all() if dev_ids else []
        target = f"Fleet ({len(dev_ids)} devices)"
        span_sec *= max(1, len(dev_ids))

    total_down_sec = sum(max(0, int(l.duration_seconds or 0)) for l in logs)
    uptime_pct = round(max(0.0, min(100.0, (1.0 - (total_down_sec / span_sec)) * 100.0)), 3)
    down_mins = round(total_down_sec / 60.0, 1)

    state = "healthy" if uptime_pct >= 99.5 else ("warning" if uptime_pct >= 98.0 else "critical")
    return {
        "state": state,
        "reply": f"Measured SLA for {target} ({time_window['label']}): {uptime_pct}% uptime ({down_mins} min downtime across {len(logs)} event(s)).",
        "cards": [
            {
                "type": "metrics",
                "title": f"Measured SLA: {target}",
                "items": [
                    {"label": "Availability", "value": f"{uptime_pct}%", "tone": "success" if state == "healthy" else ("warning" if state == "warning" else "danger")},
                    {"label": "Downtime", "value": f"{down_mins} min", "tone": "neutral"},
                    {"label": "Outages", "value": str(len(logs)), "tone": "warning" if logs else "success"},
                ],
            }
        ],
        "suggestions": ["sla 99.9%", "Show downtime logs", "Show fleet overview"],
        "actions": [{"label": "Open Downtime Logs", "href": "/portals/network/downtime.html"}],
        "data_scope": "on_demand_detail",
        "analyzer_used": "calc_sla",
    }
