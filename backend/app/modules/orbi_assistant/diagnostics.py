"""Deterministic live diagnostics, setup guidance, and MIB advisors for Orbi."""

from datetime import datetime, timedelta
import difflib
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, or_

from app.models_network import (
    DeviceConfigSnapshot,
    DeviceInterfaceState,
    DeviceMetricHistory,
    NetworkDevice,
    OLTAlarm,
    OLTDowntimeLog,
    OLTHealthMetric,
    OLTOnu,
    OLTPonPort,
    ONUDowntimeLog,
    ONUOpticalMetric,
    SNMPTrapEvent,
    SyslogMessage,
    TopologyLink,
)
from app.monitoring.v2.mib_catalog import infer_trap_severity, mib_catalog
from app.monitoring.v2.vendors.profiles import VENDOR_PROFILES
from app.routes.auth_utils import apply_device_tenant_scope, can_access_device

from .advisors import (
    analyze_auto_discovery,
    analyze_ipam_deep,
    analyze_services_and_circuits,
    get_domain_context_alert,
)
from .analytics import (
    compute_device_baselines,
    compute_onu_traffic_baseline,
    compute_optical_drift_slope,
)
from .analyzers import (
    analyze_audit_logs,
    analyze_config_diff,
    analyze_discovery_deep,
    analyze_fiber_and_topology,
    analyze_incidents_and_maintenance,
    analyze_interface_details,
    analyze_ipam_subpools,
    analyze_mac_table_and_offline_logs,
    analyze_notification_delivery,
    analyze_poller_and_platform,
    analyze_traps_and_syslog,
)
from .calculators import calculate_cidr_subnet, calculate_optical_budget, calculate_sla
from .intent_engine import parse_query
from .knowledge_base import answer_knowledge_query, detect_audience_level
from .llm_router import maybe_enhance_with_llm
from .ml_engine import predict_onu_failure_risk, score_device_isolation_anomaly
from .playbooks import detect_playbook_trigger, run_playbook_step
from .reports import generate_comparison, generate_incident_report_draft, generate_shift_handover
from .time_parser import parse_time_window, serialize_time_window
from .timeline import build_minute_timeline, get_freshness_summary, parse_pagination_offset


_CATEGORY_SETUP_PLAYBOOKS: Dict[str, Dict[str, Any]] = {
    "olt": {
        "title": "OLT Chassis Onboarding & SNMP/SSH Setup",
        "portal_steps": [
            "Open OLT Management and click Add Chassis (or import directly from Auto-Discovery).",
            "Enter Chassis Name, Management IP, Vendor, and Architecture (GPON or EPON).",
            "Configure SNMP Port (161), Version (v2c or v3), and Read-Only Community matching the OLT.",
            "Optional: Save Encrypted SNMP RW Community or SSH credentials for guarded ONU provisioning.",
            "Click Test Connectivity to confirm ICMP + SNMP reachability before saving.",
        ],
        "troubleshooting": [
            "ICMP online but SNMP unreachable: verify community spelling, SNMPv2c enabled, and OLT ACL permits OrbiNMS on UDP/161.",
            "Empty PON/ONU graphs: allow 2 polling cycles (60s default) or trigger Poll Now.",
        ],
        "default_cli": (
            "# Generic OLT SNMPv2c + Trap Configuration\n"
            "configure terminal\n"
            "snmp-server community <RO_COMMUNITY> ro\n"
            "snmp-server community <RW_COMMUNITY> rw\n"
            "snmp-server host <ORBINMS_IP> version 2c <RO_COMMUNITY>\n"
            "write memory"
        ),
    },
    "onu": {
        "title": "ONU / ONT Operations & Diagnostics Guide",
        "portal_steps": [
            "Ensure the parent OLT is already added and polling cleanly under OLT Management.",
            "Select the target OLT, PON Port, and ONU from the Target Selection Strip.",
            "Confirm parent OLT Write Privilege (RW Community or SSH) before rebooting or provisioning WAN/VLAN/Wi-Fi.",
        ],
        "troubleshooting": [
            "ONUs do not require direct SNMP on LAN/WAN; OrbiNMS reads and controls them via the parent OLT (OMCI / OAM MIBs).",
            "Stale optical readings: click Fetch Live Settings or Poll Now on the parent OLT.",
        ],
        "default_cli": "# Verify parent OLT responds to SNMP system & ONU walk\nsnmpget -v2c -c <RO_COMMUNITY> <OLT_IP> 1.3.6.1.2.1.1.1.0",
    },
    "switch": {
        "title": "L2/L3 Managed Switch Setup",
        "portal_steps": [
            "Open Switches -> Add Switch (or import from Auto-Discovery).",
            "Enter Management IP, Switch Role (Core, Distribution, Access), Vendor, and SNMP RO community.",
            "Optional: Enable LLDP/CDP on switch uplinks so OrbiNMS builds L2 TopologyLink edges automatically.",
        ],
        "troubleshooting": [
            "Missing neighbor links: verify lldp run / cdp run is enabled on trunk ports.",
            "High interface errors: inspect duplex mismatch, SFP optical Rx, or CRC counters on uplinks.",
        ],
        "default_cli": (
            "# Cisco / Standard Switch SNMPv2c + LLDP\n"
            "configure terminal\n"
            "snmp-server community <RO_COMMUNITY> RO\n"
            "lldp run\n"
            "end\n"
            "write memory"
        ),
    },
    "router": {
        "title": "Router & BGP/OSPF Edge Monitoring Setup",
        "portal_steps": [
            "Open Routers (or MikroTik CCR) and add the router's loopback or management IP.",
            "Configure SNMPv2c or SNMPv3 credentials and verify UDP/161 firewall filter rules.",
            "Enable Syslog export to OrbiNMS UDP/514 for instant BGP/OSPF adjacency and link logs.",
        ],
        "troubleshooting": [
            "Router reachable via ping but SNMP times out: check input firewall chain for UDP/161 from OrbiNMS IP.",
        ],
        "default_cli": (
            "# MikroTik RouterOS SNMPv2c\n"
            "/snmp community add name=<RO_COMMUNITY> addresses=<ORBINMS_IP>/32 read-access=yes\n"
            "/snmp set enabled=yes trap-version=2 trap-community=<RO_COMMUNITY>"
        ),
    },
    "firewall": {
        "title": "Firewall & Security Gateway Setup",
        "portal_steps": [
            "Allow SNMP polling (UDP/161) from the OrbiNMS server IP on the trusted management interface.",
            "Add the device under Firewalls with SNMPv2c/v3 credentials and test connectivity.",
        ],
        "troubleshooting": [
            "Interfaces missing on FortiGate/pfSense: check SNMP trusted-hosts / allow-access SNMP toggle on the mgmt port.",
        ],
        "default_cli": (
            "# FortiGate CLI SNMPv2c\n"
            "config system snmp sysinfo\n"
            "    set status enable\n"
            "end\n"
            "config system snmp community\n"
            "    edit 1\n"
            "        set name \"<RO_COMMUNITY>\"\n"
            "    next\n"
            "end"
        ),
    },
    "wireless": {
        "title": "Wireless AP / Controller Setup",
        "portal_steps": [
            "Enable SNMP in the AP or Controller settings (UniFi, MikroTik CAPsMAN, Aruba, Cambium).",
            "Add the controller or standalone APs under Wireless and verify client/radio OIDs.",
        ],
        "troubleshooting": [
            "UniFi APs require SNMP enabled inside Network Application -> Settings -> System -> Advanced.",
        ],
        "default_cli": "# Standard SNMPv2c verification\nsnmpget -v2c -c <RO_COMMUNITY> <AP_IP> 1.3.6.1.2.1.1.1.0",
    },
    "power": {
        "title": "UPS / PDU / Power Monitoring Setup",
        "portal_steps": [
            "Enable SNMP agent on the Network Management Card (APC, Eaton, CyberPower, Vertiv).",
            "Add under Power & UPS to track battery charge %, runtime remaining, input voltage, and load %.",
        ],
        "troubleshooting": [
            "Verify PowerNet-MIB or RFC1628 UPS-MIB is enabled on the NMC web interface.",
        ],
        "default_cli": "# Verify standard UPS-MIB battery charge\nsnmpget -v2c -c <RO_COMMUNITY> <UPS_IP> 1.3.6.1.2.1.33.1.2.4.0",
    },
    "server": {
        "title": "Linux / Windows Server Monitoring Setup",
        "portal_steps": [
            "Install and enable snmpd (Linux) or SNMP Service (Windows) allowing OrbiNMS IP on UDP/161.",
            "Add the host under Servers to collect CPU, RAM, disk, load average, and NIC throughput.",
        ],
        "troubleshooting": [
            "Linux snmpd returning only system OIDs: set 'view all included .1' or 'rocommunity <COMM> <ORBINMS_IP>' in /etc/snmp/snmpd.conf.",
        ],
        "default_cli": (
            "# Ubuntu / Debian net-snmp quick setup\n"
            "sudo apt-get update && sudo apt-get install -y snmpd\n"
            "echo 'rocommunity <RO_COMMUNITY> <ORBINMS_IP>' | sudo tee -a /etc/snmp/snmpd.conf\n"
            "sudo systemctl restart snmpd"
        ),
    },
    "discovery": {
        "title": "Auto-Discovery Scan & Import Guide",
        "portal_steps": [
            "Open Auto-Discovery and create or select a Subnet Scope (e.g. 10.0.0.0/24).",
            "Add candidate SNMP RO profiles (v2c/v3) before launching a scan.",
            "Run Scan, review fingerprinted Vendor/Category results, and click Import to add into live monitoring.",
        ],
        "troubleshooting": [
            "Devices marked Ignored are skipped by default; toggle Show Ignored or enable Re-include previously ignored IPs.",
            "ICMP responds but vendor shows generic: check SNMP community profile order and UDP/161 ACLs.",
        ],
        "default_cli": "# Quick subnet SNMP reachability check from OrbiNMS host\nsnmpget -v2c -c <RO_COMMUNITY> -t 2 <TARGET_IP> 1.3.6.1.2.1.1.2.0",
    },
}


def _safe_round(val: Any, digits: int = 2) -> Optional[float]:
    if val is None:
        return None
    try:
        return round(float(val), digits)
    except (TypeError, ValueError):
        return None


def _fmt_duration(seconds: Optional[int]) -> str:
    sec = max(0, int(seconds or 0))
    days, rem = divmod(sec, 86400)
    hrs, rem = divmod(rem, 3600)
    mins, _ = divmod(rem, 60)
    if days:
        return f"{days}d {hrs}h"
    if hrs:
        return f"{hrs}h {mins}m"
    return f"{mins}m"


def _resolve_target_device_and_onu(
    parsed: Dict[str, Any],
    user: Any,
    session_state: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[NetworkDevice], Optional[OLTOnu]]:
    """Resolve target NetworkDevice and/or OLTOnu respecting tenant/site scope and follow-ups."""
    ctx = parsed.get("context") or {}
    entities = parsed.get("entities") or {}
    sess = session_state or {}

    base_q = apply_device_tenant_scope(
        NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)),
        NetworkDevice,
        user,
    )

    onu: Optional[OLTOnu] = None
    device: Optional[NetworkDevice] = None

    # 1. Explicit ONU serial from text or context
    for serial in entities.get("onu_serials") or []:
        candidate_onu = OLTOnu.query.filter(OLTOnu.serial_number.ilike(f"%{serial}%")).first()
        if candidate_onu:
            parent = base_q.filter(NetworkDevice.id == candidate_onu.olt_id).first()
            if parent:
                onu = candidate_onu
                device = parent
                break

    if not onu and ctx.get("onu_id"):
        try:
            candidate_onu = OLTOnu.query.filter(OLTOnu.id == int(ctx["onu_id"])).first()
            if candidate_onu:
                parent = base_q.filter(NetworkDevice.id == candidate_onu.olt_id).first()
                if parent:
                    onu = candidate_onu
                    device = parent
        except (TypeError, ValueError):
            pass

    if not onu and ctx.get("onu_serial"):
        candidate_onu = OLTOnu.query.filter(
            OLTOnu.serial_number.ilike(f"%{str(ctx['onu_serial']).strip()}%")
        ).first()
        if candidate_onu:
            parent = base_q.filter(NetworkDevice.id == candidate_onu.olt_id).first()
            if parent:
                onu = candidate_onu
                device = parent

    # 2. Explicit IP from message
    if not device and entities.get("ips"):
        for ip in entities["ips"]:
            found = base_q.filter(NetworkDevice.ip_address == ip).first()
            if found:
                device = found
                break

    # 3. Quoted name or fuzzy hostname token match
    if not device and entities.get("quoted_names"):
        for qname in entities["quoted_names"]:
            found = base_q.filter(NetworkDevice.name.ilike(f"%{qname}%")).first()
            if found:
                device = found
                break

    if not device:
        raw_low = (parsed.get("raw") or "").lower()
        all_devs = base_q.limit(200).all()
        for dev in all_devs:
            if dev.name and len(dev.name) >= 3 and dev.name.lower() in raw_low:
                device = dev
                break
        if not device and all_devs:
            # Fuzzy fallback on significant tokens >= 4 chars
            tokens = [t for t in raw_low.replace(",", " ").split() if len(t) >= 4]
            names = {d.name.lower(): d for d in all_devs if d.name}
            for tok in tokens:
                matches = difflib.get_close_matches(tok, list(names.keys()), n=1, cutoff=0.78)
                if matches:
                    device = names[matches[0]]
                    break

    # 4. Page UI context fallback (selected OLT or device_id)
    if not device:
        ctx_id = ctx.get("device_id") or ctx.get("olt_id")
        if ctx_id is not None:
            try:
                cand = base_q.filter(NetworkDevice.id == int(ctx_id)).first()
                if cand and can_access_device(cand, user):
                    device = cand
            except (TypeError, ValueError):
                pass

    # 5. Conversational follow-up fallback from session_state ("its CPU", "same window", "show next 20")
    raw_low = (parsed.get("raw") or "").lower()
    is_followup = any(
        tok in raw_low
        for tok in (
            "its ", "that device", "that olt", "that onu", "same window", "same time",
            "that window", "show next", "next 20", "next 50", "next page", "more",
            "any traps", "any syslog", "any config", "timeline", "minute",
        )
    )
    if not onu and is_followup and sess.get("last_onu_id"):
        try:
            cand_onu = OLTOnu.query.filter(OLTOnu.id == int(sess["last_onu_id"])).first()
            if cand_onu:
                parent = base_q.filter(NetworkDevice.id == cand_onu.olt_id).first()
                if parent:
                    onu = cand_onu
                    device = parent
        except (TypeError, ValueError):
            pass

    if not device and is_followup and sess.get("last_device_id"):
        try:
            cand = base_q.filter(NetworkDevice.id == int(sess["last_device_id"])).first()
            if cand and can_access_device(cand, user):
                device = cand
        except (TypeError, ValueError):
            pass

    return device, onu


def _analyze_fleet_overview(user: Any) -> Dict[str, Any]:
    devs = apply_device_tenant_scope(
        NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)),
        NetworkDevice,
        user,
    ).all()

    total = len(devs)
    if total == 0:
        return {
            "state": "idle",
            "reply": (
                "Your OrbiNMS inventory currently has 0 devices. I can walk you through adding your first OLT, "
                "switch, router, or running an Auto-Discovery subnet scan."
            ),
            "cards": [
                {
                    "type": "metrics",
                    "title": "Inventory Status",
                    "items": [
                        {"label": "Devices", "value": "0", "tone": "neutral"},
                        {"label": "Status", "value": "Ready for Setup", "tone": "brand"},
                    ],
                }
            ],
            "suggestions": [
                "How do I add an OLT?",
                "How do I run Auto-Discovery?",
                "Show MikroTik router setup",
            ],
            "actions": [
                {"label": "Open Auto-Discovery", "href": "/portals/network/auto-discovery.html"},
                {"label": "Open OLT Management", "href": "/portals/network/olt-details.html"},
            ],
        }

    online = sum(1 for d in devs if (d.status or "").upper() == "ONLINE")
    offline = sum(1 for d in devs if (d.status or "").upper() in ("OFFLINE", "PING_UNAVAILABLE"))
    degraded = sum(1 for d in devs if (d.status or "").upper() in ("DEGRADED", "SNMP_UNAVAILABLE"))
    dev_ids = [d.id for d in devs]

    active_alarms = (
        OLTAlarm.query.filter(
            OLTAlarm.olt_id.in_(dev_ids),
            OLTAlarm.is_resolved.is_(False),
        )
        .order_by(desc(OLTAlarm.created_at))
        .limit(5)
        .all()
    )
    crit_alarms = sum(1 for a in active_alarms if (a.severity or "").lower() == "critical")

    attention = [
        d for d in devs
        if (d.status or "").upper() != "ONLINE"
        or (d.cpu_usage or 0) >= 85
        or (d.temperature or 0) >= 70
        or (d.los_onus or 0) > 0
    ][:5]

    state = "critical" if (offline > 0 or crit_alarms > 0) else ("warning" if (degraded > 0 or active_alarms) else "healthy")
    reply = (
        f"Fleet check across {total} managed devices: {online} online, {degraded} degraded/SNMP-warn, "
        f"and {offline} offline. There are {len(active_alarms)} recent unresolved alarms."
    )
    if attention:
        names = ", ".join(f"{d.name} ({d.status})" for d in attention[:3])
        reply += f" Priority nodes needing attention: {names}."

    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": "Live Fleet Summary",
            "items": [
                {"label": "Total", "value": str(total), "tone": "brand"},
                {"label": "Online", "value": str(online), "tone": "success"},
                {"label": "Degraded", "value": str(degraded), "tone": "warning"},
                {"label": "Offline", "value": str(offline), "tone": "danger" if offline else "neutral"},
            ],
        }
    ]

    if attention:
        cards.append({
            "type": "list",
            "title": "Nodes Needing Attention",
            "items": [
                {
                    "title": f"{d.name} ({d.ip_address})",
                    "meta": f"{(d.device_category or d.device_type or 'device').upper()} | {d.status} | CPU {_safe_round(d.cpu_usage, 0) or 0}%",
                }
                for d in attention
            ],
        })

    suggestions = [
        f"Check health of {attention[0].name}" if attention else f"Check health of {devs[0].name}",
        "Why are devices offline?" if offline else "Show IPAM subnet usage",
        "How do I enable SNMP on Huawei OLT?",
    ]
    return {
        "state": state,
        "reply": reply,
        "cards": cards,
        "suggestions": suggestions,
        "actions": [{"label": "View Alerts Hub", "href": "/portals/network/alerts.html"}],
    }


def _analyze_device_health(device: NetworkDevice, window_hours: int) -> Dict[str, Any]:
    since = datetime.utcnow() - timedelta(hours=window_hours)
    cat = (device.device_category or device.device_type or "device").upper()
    findings: List[str] = []
    severity = "healthy"

    status_up = (device.status or "UNKNOWN").upper()
    if status_up in ("OFFLINE", "PING_UNAVAILABLE"):
        severity = "critical"
        findings.append(f"Device is currently {status_up} (consecutive failures: {device.consecutive_failures or 0}).")
    elif status_up in ("DEGRADED", "SNMP_UNAVAILABLE"):
        severity = "warning"
        findings.append(f"Device status is {status_up}: {device.last_poll_status_message or 'check SNMP community or UDP/161 ACL'}.")

    cpu = _safe_round(device.cpu_usage, 1) or 0.0
    mem = _safe_round(device.memory_usage, 1) or 0.0
    temp = _safe_round(device.temperature, 1) or 0.0
    lat = _safe_round(device.last_response_time_ms, 1) or 0.0
    loss = _safe_round(device.last_packet_loss, 1) or 0.0

    if cpu >= 90:
        severity = "critical"
        findings.append(f"High CPU saturation at {cpu}%.")
    elif cpu >= 75:
        if severity == "healthy":
            severity = "warning"
        findings.append(f"Elevated CPU usage at {cpu}%.")

    if mem >= 90:
        severity = "critical"
        findings.append(f"Memory pressure critical at {mem}%.")
    elif mem >= 80 and severity == "healthy":
        severity = "warning"
        findings.append(f"Memory utilization elevated at {mem}%.")

    if temp >= 75:
        severity = "critical"
        findings.append(f"Chassis temperature critical ({temp} C).")
    elif temp >= 65 and severity == "healthy":
        severity = "warning"
        findings.append(f"Chassis temperature warm ({temp} C).")

    if loss >= 5:
        severity = "critical" if loss >= 25 else ("warning" if severity == "healthy" else severity)
        findings.append(f"Packet loss detected at {loss}% (RTT {lat} ms).")

    # Historical rolling check
    hist = (
        DeviceMetricHistory.query.filter(
            DeviceMetricHistory.device_id == device.id,
            DeviceMetricHistory.created_at >= since,
        )
        .order_by(desc(DeviceMetricHistory.created_at))
        .limit(120)
        .all()
    )
    cpu_samples = [m.value for m in hist if m.metric_type == "cpu" and m.value is not None]
    avg_cpu = _safe_round(sum(cpu_samples) / len(cpu_samples), 1) if cpu_samples else None

    # Interface error check
    ifaces = (
        DeviceInterfaceState.query.filter(
            DeviceInterfaceState.device_id == device.id,
            DeviceInterfaceState.is_deleted.is_(False),
        ).all()
    )
    noisy_ifaces = sorted(
        [i for i in ifaces if (i.in_errors or 0) + (i.out_errors or 0) + (i.in_discards or 0) > 0],
        key=lambda x: (x.in_errors or 0) + (x.out_errors or 0) + (x.in_discards or 0),
        reverse=True,
    )[:3]
    if noisy_ifaces:
        if severity == "healthy":
            severity = "warning"
        top = noisy_ifaces[0]
        findings.append(
            f"Interface {top.name} has {(top.in_errors or 0) + (top.out_errors or 0)} errors and {top.in_discards or 0} discards."
        )

    # OLT PON / ONU summary
    pon_ports = []
    if cat == "OLT" or (device.total_pon_ports or 0) > 0:
        pon_ports = OLTPonPort.query.filter(
            OLTPonPort.olt_id == device.id,
            OLTPonPort.is_deleted.is_(False),
        ).all()
        if (device.los_onus or 0) > 0:
            if severity == "healthy":
                severity = "warning"
            findings.append(f"{device.los_onus} ONUs reporting LOS out of {device.total_onus or 0} total.")

    alarms = (
        OLTAlarm.query.filter(OLTAlarm.olt_id == device.id, OLTAlarm.is_resolved.is_(False))
        .order_by(desc(OLTAlarm.created_at))
        .limit(4)
        .all()
    )

    # 7-day rolling statistical baseline & sigma anomaly detection + Phase 5 ML IsolationForest
    baseline = compute_device_baselines(device, days=7)
    if baseline["anomalies"]:
        if severity == "healthy":
            severity = "warning"
        findings.extend(baseline["anomalies"])

    ml_anom = score_device_isolation_anomaly(device, days=7)
    if ml_anom.get("available") and ml_anom.get("ml_anomaly"):
        if severity == "healthy":
            severity = "warning"
        findings.append(
            f"ML {ml_anom['model']} flagged multi-metric anomaly (score {ml_anom['anomaly_score']} over {ml_anom['sample_count']} samples)."
        )

    if not findings:
        findings.append(
            f"All monitored vitals look normal over the last {window_hours}h "
            f"(RTT {lat} ms, 0% packet loss, uptime {_fmt_duration(device.uptime_seconds)})."
        )

    reply = f"Health diagnosis for {device.name} ({device.ip_address}, {device.vendor or cat}): " + " ".join(findings)

    metric_items = [
        {"label": "Status", "value": status_up, "tone": "danger" if severity == "critical" else ("warning" if severity == "warning" else "success")},
        {"label": "CPU / RAM", "value": f"{cpu}% / {mem}%", "tone": "warning" if cpu >= 75 or mem >= 80 else "neutral"},
        {"label": "Temp / RTT", "value": f"{temp} C / {lat} ms", "tone": "neutral"},
        {"label": "Uptime", "value": _fmt_duration(device.uptime_seconds), "tone": "neutral"},
    ]
    if avg_cpu is not None:
        metric_items.append({"label": f"{window_hours}h Avg CPU", "value": f"{avg_cpu}%", "tone": "brand"})
    if pon_ports:
        metric_items.append({"label": "ONUs (On/LOS)", "value": f"{device.online_onus or 0}/{device.los_onus or 0}", "tone": "warning" if (device.los_onus or 0) else "success"})

    cards: List[Dict[str, Any]] = [{"type": "metrics", "title": f"{device.name} Live Vitals", "items": metric_items}]

    # 7-day statistical baseline & ML card when historical samples exist
    stat_items: List[Dict[str, str]] = []
    for key, label in (("cpu", "CPU 7d Mean/P95"), ("latency", "RTT 7d Mean/P95"), ("iface_rx_mbps", "IF Rx P95 (Mbps)"), ("pon_down_mbps", "PON Down P95")):
        st = baseline["metrics"].get(key)
        if st and st.get("count", 0) >= 2:
            val_str = f"{st['mean']} / {st['p95']}" if "Mean" in label else f"{st['p95']}"
            if st.get("z_score") is not None:
                val_str += f" ({st['z_score']:+.1f}s)"
            stat_items.append({
                "label": label,
                "value": val_str,
                "tone": "warning" if st.get("is_anomaly") else "neutral",
            })
    if ml_anom.get("available"):
        stat_items.append({
            "label": f"ML ({ml_anom['model']})",
            "value": f"Score {ml_anom['anomaly_score']} ({'ANOMALY' if ml_anom['ml_anomaly'] else 'NORMAL'})",
            "tone": "warning" if ml_anom["ml_anomaly"] else "success",
        })
    if stat_items:
        cards.append({"type": "metrics", "title": "7-Day Statistical & ML Baselines", "items": stat_items})

    if alarms:
        cards.append({
            "type": "list",
            "title": "Active Unresolved Alarms",
            "items": [
                {
                    "title": f"[{(a.severity or 'INFO').upper()}] {a.alarm_type or 'Alarm'}",
                    "meta": (a.message or "")[:140],
                }
                for a in alarms
            ],
        })
    if noisy_ifaces:
        cards.append({
            "type": "list",
            "title": "Interfaces With Errors / Discards",
            "items": [
                {
                    "title": f"{iface.name} ({iface.oper_status or 'unknown'})",
                    "meta": f"InErr {iface.in_errors or 0} | OutErr {iface.out_errors or 0} | Discards {iface.in_discards or 0}",
                }
                for iface in noisy_ifaces
            ],
        })

    return {
        "state": severity,
        "reply": reply,
        "cards": cards,
        "suggestions": [
            f"Why did {device.name} have alerts or drops?" if (alarms or severity != "healthy") else f"Check topology neighbors of {device.name}",
            f"Show {device.vendor or cat} setup CLI",
            "Show fleet overview",
        ],
        "actions": [
            {"label": "Open OLT / Device Portal", "href": "/portals/network/olt-details.html" if cat == "OLT" else f"/portals/network/{cat.lower()}s.html" if cat.lower() in ("switch", "router", "firewall", "server") else "/portals/network/dashboard.html"},
            {"type": "orbi_action", "action_id": "test_connectivity", "device_id": device.id, "label": "Test Connectivity", "confirm_text": f"Run live ICMP + SNMP test on {device.name}?"},
            {"type": "orbi_action", "action_id": "poll_now", "device_id": device.id, "label": "Poll Now", "confirm_text": f"Trigger immediate telemetry poll on {device.name}?"},
            {"type": "orbi_action", "action_id": "config_backup", "device_id": device.id, "label": "Backup Config", "confirm_text": f"Capture live SSH config snapshot for {device.name}?"},
        ],
    }


def _analyze_onu_optical(onu: OLTOnu, olt: Optional[NetworkDevice], window_hours: int) -> Dict[str, Any]:
    rx = _safe_round(onu.rx_power_dbm, 2)
    tx = _safe_round(onu.tx_power_dbm, 2)
    olt_rx = _safe_round(onu.olt_rx_power_dbm, 2)
    bias = _safe_round(onu.bias_current, 2)
    temp = _safe_round(onu.temperature, 1)
    volt = _safe_round(onu.voltage, 2)
    dist = onu.distance_m

    since = datetime.utcnow() - timedelta(hours=window_hours)
    samples = (
        ONUOpticalMetric.query.filter(
            ONUOpticalMetric.onu_id == onu.id,
            ONUOpticalMetric.created_at >= since,
        )
        .order_by(ONUOpticalMetric.created_at.asc())
        .all()
    )
    rx_vals = [s.rx_power_dbm for s in samples if s.rx_power_dbm is not None]
    rx_drift = _safe_round(rx_vals[-1] - rx_vals[0], 2) if len(rx_vals) >= 2 else _safe_round(onu.rx_power_delta_db, 2)

    severity = "healthy"
    notes: List[str] = []
    if (onu.status or "").upper() in ("LOS", "OFFLINE", "DYING_GASP", "POWER_OFF"):
        severity = "critical"
        notes.append(f"ONU status is {onu.status} (reason: {onu.offline_reason or onu.last_down_reason or 'unknown'}).")
    if rx is not None:
        if rx < -28.0 or rx > -7.0:
            severity = "critical"
            notes.append(f"Optical Rx {rx} dBm is outside safe GPON/EPON operating bounds (-27 to -8 dBm).")
        elif rx < -25.0:
            if severity == "healthy":
                severity = "warning"
            notes.append(f"Optical Rx {rx} dBm is approaching low-signal margin (-25 dBm warning band); inspect patch cord, splice, or splitter.")
        else:
            notes.append(f"Optical Rx {rx} dBm is within healthy link budget.")
    drift = compute_optical_drift_slope(onu, days=7)
    traffic_base = compute_onu_traffic_baseline(onu, days=7)
    ml_risk = predict_onu_failure_risk(onu, days=7)

    if drift["trend_class"] == "SHARP_DROP":
        if severity == "healthy":
            severity = "warning"
        notes.append(f"Sharp 7d optical drop of {drift['net_change_db']} dB ({drift['slope_db_per_day']} dB/day).")
    elif drift["trend_class"] == "GRADUAL_DRIFT":
        if severity == "healthy":
            severity = "warning"
        proj = f" (~{drift['projected_days_to_critical']}d to -28 dBm critical floor)" if drift["projected_days_to_critical"] else ""
        notes.append(f"Gradual optical drift at {drift['slope_db_per_day']} dB/day{proj}.")
    elif rx_drift is not None and rx_drift <= -1.5:
        if severity == "healthy":
            severity = "warning"
        notes.append(f"Detected {rx_drift} dB optical signal drop over {window_hours}h.")
    if bias is not None and bias > 45.0:
        if severity == "healthy":
            severity = "warning"
        notes.append(f"High laser bias current ({bias} mA) indicates aging optical transceiver.")
    if ml_risk["risk_tier"] in ("HIGH", "CRITICAL") and severity == "healthy":
        severity = "warning"
    if ml_risk["risk_tier"] in ("HIGH", "CRITICAL"):
        notes.append(f"ML failure risk predicted at {ml_risk['risk_pct']}% ({ml_risk['risk_tier']}).")

    parent_name = olt.name if olt else f"OLT #{onu.olt_id}"
    reply = f"Optical & laser diagnostics for ONU {onu.serial_number} on {parent_name}: " + " ".join(notes)

    metric_items = [
        {"label": "Status", "value": onu.status or "UNKNOWN", "tone": "danger" if severity == "critical" else "success"},
        {"label": "Rx / Tx (dBm)", "value": f"{rx if rx is not None else '-'} / {tx if tx is not None else '-'}", "tone": "warning" if (rx is not None and rx < -25) else "neutral"},
        {"label": "OLT Rx / Dist", "value": f"{olt_rx if olt_rx is not None else '-'} dBm / {dist if dist is not None else '-'} m", "tone": "neutral"},
        {"label": "Temp / Bias", "value": f"{temp if temp is not None else '-'} C / {bias if bias is not None else '-'} mA", "tone": "neutral"},
        {"label": "Voltage / Trend", "value": f"{volt if volt is not None else '-'} V / {onu.rx_power_trend or 'STABLE'}", "tone": "brand"},
        {"label": "ML Failure Risk", "value": f"{ml_risk['risk_pct']}% ({ml_risk['risk_tier']})", "tone": "danger" if ml_risk["risk_tier"] == "CRITICAL" else ("warning" if ml_risk["risk_tier"] == "HIGH" else "success")},
    ]
    if drift["slope_db_per_day"] is not None:
        slope_label = f"{drift['slope_db_per_day']:+.2f} dB/d"
        if drift["projected_days_to_critical"] is not None:
            slope_label += f" (~{drift['projected_days_to_critical']}d)"
        metric_items.append({"label": "7d Drift Slope", "value": slope_label, "tone": "warning" if drift["trend_class"] != "STABLE" else "success"})
    if traffic_base.get("rx_mbps") and traffic_base["rx_mbps"].get("p95") is not None:
        metric_items.append({"label": "7d Rx P95 (Mbps)", "value": str(traffic_base["rx_mbps"]["p95"]), "tone": "neutral"})

    cards = [
        {
            "type": "metrics",
            "title": f"ONU {onu.serial_number} Diagnostics",
            "items": metric_items,
        }
    ]

    return {
        "state": severity,
        "reply": reply,
        "cards": cards,
        "suggestions": [
            f"Why did {onu.serial_number} go offline?",
            f"Check health of {parent_name}",
            "How do I provision an ONU?",
        ],
        "actions": [{"label": "Open ONU Operations", "href": "/portals/network/onu-operations.html"}],
    }


def _analyze_root_cause(
    device: Optional[NetworkDevice], onu: Optional[OLTOnu], window_hours: int, user: Any
) -> Dict[str, Any]:
    if not device and not onu:
        return _analyze_fleet_overview(user)

    since = datetime.utcnow() - timedelta(hours=window_hours)
    causes: List[str] = []
    evidence_items: List[Dict[str, str]] = []
    severity = "warning"

    if onu and onu.pon_port_id:
        peer_down = OLTOnu.query.filter(
            OLTOnu.olt_id == onu.olt_id,
            OLTOnu.pon_port_id == onu.pon_port_id,
            OLTOnu.status.in_(["LOS", "OFFLINE", "DYING_GASP", "POWER_OFF"]),
        ).count()
        if peer_down >= 3:
            severity = "critical"
            causes.append(
                f"{peer_down} ONUs on the same PON port are currently down — this strongly indicates an upstream feeder fiber, "
                "splitter, or OLT PON SFP fault rather than an individual customer drop."
            )
        elif (onu.status or "").upper() == "DYING_GASP":
            causes.append(f"ONU {onu.serial_number} sent a Dying Gasp frame, indicating local power outage at the subscriber premises.")
        elif (onu.status or "").upper() == "LOS":
            causes.append(f"Single-ONU LOS on {onu.serial_number} with peers healthy points to subscriber drop fiber, patch cord, or ONU transceiver fault.")

        dt_logs = (
            ONUDowntimeLog.query.filter(
                ONUDowntimeLog.onu_id == onu.id,
                ONUDowntimeLog.started_at >= since,
            )
            .order_by(desc(ONUDowntimeLog.started_at))
            .limit(4)
            .all()
        )
        for dl in dt_logs:
            evidence_items.append({
                "title": f"ONU Downtime ({dl.status})",
                "meta": f"Cause: {dl.cause} | Duration: {_fmt_duration(dl.duration_seconds)}",
            })

    if device:
        if device.maintenance_mode:
            causes.append(f"{device.name} is in Maintenance Mode ({device.maintenance_reason or 'scheduled window'}).")

        # Parent/Child topology blast radius
        if device.parent_device_id:
            parent = NetworkDevice.query.filter(NetworkDevice.id == device.parent_device_id).first()
            if parent and (parent.status or "").upper() != "ONLINE":
                severity = "critical"
                causes.append(f"Upstream parent {parent.name} ({parent.ip_address}) is {parent.status} — downstream reachability loss is expected.")

        downstream_count = NetworkDevice.query.filter(
            NetworkDevice.parent_device_id == device.id,
            NetworkDevice.is_deleted.is_(False),
        ).count()
        topo_neighbors = TopologyLink.query.filter(
            or_(TopologyLink.source_device_id == device.id, TopologyLink.target_device_id == device.id),
            TopologyLink.is_deleted.is_(False),
        ).count()
        if downstream_count or topo_neighbors:
            evidence_items.append({
                "title": "Topology Blast Radius",
                "meta": f"{downstream_count} direct child devices | {topo_neighbors} LLDP/CDP topology links",
            })

        # Traps, Syslog, and Config Diffs
        traps = (
            SNMPTrapEvent.query.filter(
                or_(SNMPTrapEvent.device_id == device.id, SNMPTrapEvent.source_ip == device.ip_address),
                SNMPTrapEvent.received_at >= since,
            )
            .order_by(desc(SNMPTrapEvent.received_at))
            .limit(4)
            .all()
        )
        for tr in traps:
            evidence_items.append({
                "title": f"SNMP Trap: {tr.trap_name or tr.trap_oid}",
                "meta": f"[{tr.severity}] {tr.summary or 'Received trap event'}",
            })

        syslogs = (
            SyslogMessage.query.filter(
                or_(SyslogMessage.device_id == device.id, SyslogMessage.source_ip == device.ip_address),
                SyslogMessage.received_at >= since,
            )
            .order_by(desc(SyslogMessage.received_at))
            .limit(4)
            .all()
        )
        for sl in syslogs:
            evidence_items.append({
                "title": f"Syslog ({sl.severity_label or 'info'})",
                "meta": (sl.message or "")[:140],
            })

        cfg = (
            DeviceConfigSnapshot.query.filter(
                DeviceConfigSnapshot.device_id == device.id,
                DeviceConfigSnapshot.has_changes.is_(True),
                DeviceConfigSnapshot.created_at >= since,
            )
            .order_by(desc(DeviceConfigSnapshot.created_at))
            .first()
        )
        if cfg:
            causes.append(f"A running-config change was captured recently (revision {(cfg.sha256_hash or '')[:10]}), which may correlate with behavior changes.")

        olt_dts = (
            OLTDowntimeLog.query.filter(
                OLTDowntimeLog.olt_id == device.id,
                OLTDowntimeLog.started_at >= since,
            )
            .order_by(desc(OLTDowntimeLog.started_at))
            .limit(3)
            .all()
        )
        for od in olt_dts:
            if od.status == "ongoing":
                severity = "critical"
            evidence_items.append({
                "title": f"Downtime Log ({od.status})",
                "meta": f"{od.failure_code}: {od.cause} ({_fmt_duration(od.duration_seconds)})",
            })

    if not causes:
        target_label = onu.serial_number if onu else (device.name if device else "target")
        causes.append(
            f"No active parent outage, config change, or multi-ONU PON failure found for {target_label} in the last {window_hours}h."
        )
        if not evidence_items:
            severity = "healthy"

    cards: List[Dict[str, Any]] = []
    if evidence_items:
        cards.append({"type": "list", "title": f"Correlated Events (Last {window_hours}h)", "items": evidence_items[:6]})

    actions: List[Dict[str, Any]] = [{"label": "Open Downtime Logs", "href": "/portals/network/downtime.html"}]
    if device:
        actions.append({
            "type": "orbi_action",
            "action_id": "test_connectivity",
            "device_id": device.id,
            "label": "Test Connectivity",
            "confirm_text": f"Run live ICMP + SNMP test on {device.name}?",
        })
    if onu and device:
        actions.append({
            "type": "orbi_action",
            "action_id": "onu_reboot",
            "device_id": device.id,
            "onu_id": onu.id,
            "label": f"Reboot ONU {onu.serial_number}",
            "confirm_text": f"Reboot ONU {onu.serial_number} via {device.name}? (Requires write privilege & is audited)",
        })

    return {
        "state": severity,
        "reply": " ".join(causes),
        "cards": cards,
        "suggestions": [
            f"Check health of {device.name}" if device else "Show fleet overview",
            "Show downtime logs",
            "How do I enable SNMP traps?",
        ],
        "actions": actions,
    }


def _build_setup_guidance(parsed: Dict[str, Any], device: Optional[NetworkDevice]) -> Dict[str, Any]:
    entities = parsed.get("entities") or {}
    vendor = entities.get("vendor") or (device.vendor.lower() if device and device.vendor else None)
    category = entities.get("category") or (device.device_category if device else None) or "olt"
    playbook = _CATEGORY_SETUP_PLAYBOOKS.get(category, _CATEGORY_SETUP_PLAYBOOKS["olt"])

    cli_block = playbook["default_cli"]
    title = playbook["title"]
    extra_notes: List[str] = []

    if vendor and vendor in VENDOR_PROFILES:
        prof = VENDOR_PROFILES[vendor]
        title = f"{prof.get('vendor', vendor.title())} — {playbook['title']}"
        models = ", ".join(prof.get("models") or [])
        if models:
            extra_notes.append(f"Supported models: {models}.")
        cli_prov = prof.get("cli_onu_provision")
        if isinstance(cli_prov, list):
            cli_block = "\n".join(str(line) for line in cli_prov)
        elif isinstance(cli_prov, str) and cli_prov.strip():
            cli_block = cli_prov.strip()

    cards: List[Dict[str, Any]] = [
        {
            "type": "steps",
            "title": title,
            "steps": playbook["portal_steps"],
            "tips": playbook["troubleshooting"] + extra_notes,
        },
        {
            "type": "cli",
            "title": f"Reference CLI ({vendor.title() if vendor else category.upper()})",
            "code": cli_block,
        },
    ]

    return {
        "state": "idle",
        "reply": (
            f"Here is the step-by-step setup guide for {title}. "
            "Follow the portal steps and paste the CLI template after replacing placeholders."
        ),
        "cards": cards,
        "suggestions": [
            "SNMP works via ping but fails OID walk",
            "How do I configure SNMPv3?",
            "Show Auto-Discovery steps",
        ],
        "actions": [
            {"label": "Open Setup Guide Modal", "action": "open_device_guide", "category": category}
        ],
    }


def _lookup_mib_or_trap(parsed: Dict[str, Any]) -> Dict[str, Any]:
    entities = parsed.get("entities") or {}
    oids = entities.get("oids") or []
    raw = parsed.get("raw") or ""
    cards: List[Dict[str, Any]] = []

    if oids:
        oid = oids[0]
        hit = mib_catalog.lookup_oid(oid) or mib_catalog.lookup_trap(oid)
        if hit:
            sym = hit.get("symbol") or "Unknown"
            mod = hit.get("module") or "Standard"
            access = hit.get("access") or "read-only"
            sev = infer_trap_severity(sym)
            reply = f"OID {oid} maps to {mod}::{sym} (access: {access}, vendor: {hit.get('vendor', 'standard')})."
            cards.append({
                "type": "metrics",
                "title": f"MIB Symbol: {sym}",
                "items": [
                    {"label": "OID", "value": hit.get("oid", oid), "tone": "brand"},
                    {"label": "Module", "value": mod, "tone": "neutral"},
                    {"label": "Access", "value": access, "tone": "warning" if "write" in access else "success"},
                    {"label": "Trap Severity", "value": sev.upper(), "tone": "neutral"},
                ],
            })
        else:
            ent = mib_catalog.resolve_enterprise(oid)
            if ent:
                reply = f"OID {oid} belongs to Enterprise PEN {ent.get('pen')} ({ent.get('vendor')}). Exact leaf symbol is not indexed in the local catalog."
            else:
                reply = f"OID {oid} was not found in the local MIB catalog. Check vendor MIBs under mibs/vendors/."
        return {
            "state": "idle",
            "reply": reply,
            "cards": cards,
            "suggestions": ["Search optical rx OIDs", "How do I enable SNMP on SyROtech?"],
            "actions": [],
        }

    # Keyword search in MIB catalog
    _stop = {
        "mib", "mibs", "oid", "oids", "what", "find", "show", "search", "for",
        "the", "snmp", "lookup", "about", "check", "list", "give", "please",
    }
    words = [
        w.strip(".,?!:;\"'()[]")
        for w in raw.lower().split()
    ]
    words = [w for w in words if len(w) >= 3 and w not in _stop]
    query_kw = words[0] if words else "optical"
    vendor = entities.get("vendor") or ""

    def _run_mib_search(kw: str, vend: str) -> List[Dict[str, Any]]:
        if not mib_catalog.is_available():
            return []
        res_obj = mib_catalog.search_oids(query=kw, vendor=vend, limit=5)
        if isinstance(res_obj, dict):
            items = res_obj.get("items") or []
            return [r for r in items if isinstance(r, dict)]
        if isinstance(res_obj, list):
            return [r for r in res_obj if isinstance(r, dict)]
        return []

    results = _run_mib_search(query_kw, vendor)
    if not results and vendor:
        results = _run_mib_search(query_kw, "")
    if not results and len(words) > 1:
        for alt_kw in words[1:]:
            results = _run_mib_search(alt_kw, "")
            if results:
                query_kw = alt_kw
                break

    if results:
        cards.append({
            "type": "list",
            "title": f"MIB Matches for '{query_kw}'",
            "items": [
                {
                    "title": f"{r.get('module') or 'MIB'}::{r.get('symbol') or 'Unknown'}",
                    "meta": f"{r.get('oid', '')} | {r.get('access', 'read-only')}",
                }
                for r in results
            ],
        })
        reply = f"Found {len(results)} MIB objects matching '{query_kw}'."
    else:
        reply = f"No MIB symbols matched '{query_kw}' in the local catalog. Try pasting a numeric OID like 1.3.6.1.2.1.1.5."

    return {
        "state": "idle",
        "reply": reply,
        "cards": cards,
        "suggestions": ["Lookup 1.3.6.1.2.1.2.2.1.7", "How do I configure SNMP RW?"],
        "actions": [],
    }


def _greeting_response(page_key: str) -> Dict[str, Any]:
    return {
        "state": "wave",
        "reply": (
            "Hello! I am Orbi, your OrbiNMS operations assistant. Ask me to diagnose any OLT, ONU, switch, or router, "
            "trace outage root causes, look up SNMP OIDs/MIBs, or guide you step-by-step through device setup."
        ),
        "cards": [],
        "suggestions": get_page_suggestions(page_key),
        "actions": [],
    }


def get_page_suggestions(page_key: str) -> List[str]:
    """Return contextual starter prompts tailored to the user's current portal page."""
    mapping = {
        "olt-details": [
            "Check health of selected OLT",
            "Run PON LOS triage",
            "How do I add a SyROtech / Huawei OLT?",
        ],
        "onu-operations": [
            "Diagnose optical Rx/Tx and laser bias",
            "Debug ONU auth failure",
            "Why did this ONU go offline?",
        ],
        "switches": [
            "Check switch interface errors & health",
            "Troubleshoot SNMP unreachable",
            "How do I enable SNMP and LLDP on a switch?",
        ],
        "routers": [
            "Check router latency & CPU health",
            "Troubleshoot high latency",
            "How do I configure MikroTik SNMPv2c?",
        ],
        "mikrotik-ccr": [
            "Show MikroTik RouterOS SNMP setup CLI",
            "Check router CPU & interface drops",
            "Lookup MikroTik MIB OIDs",
        ],
        "auto-discovery": [
            "Check Auto-Discovery scan & missed hosts",
            "How do I run an Auto-Discovery scan?",
            "Show fleet overview",
        ],
        "ip-management": [
            "Audit IPAM pools, overlaps & free IPs",
            "Show fleet overview",
            "How do I add an OLT?",
        ],
        "leased-lines": [
            "Check leased lines and circuit SLAs",
            "Troubleshoot high latency",
            "Show fleet overview",
        ],
        "services": [
            "Check synthetic probes, TLS & leased lines",
            "Show fleet overview",
            "How do I setup Linux snmpd?",
        ],
    }
    return mapping.get(page_key, [
        "Show fleet overview",
        "How do I add an OLT or switch?",
        "Why are devices offline?",
    ])


def ask_orbi(
    message: str,
    context: Optional[Dict[str, Any]],
    user: Any,
    session_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Process a user query and return Orbi's structured response payload."""
    parsed = parse_query(message, context)
    intent = parsed["intent"]
    sess = session_state or {}
    ctx = context or {}
    client_channel = str(ctx.get("client") or "web").strip().lower()
    if client_channel not in ("mobile", "web"):
        client_channel = "web"

    tz_name = str(ctx.get("tz") or getattr(user, "timezone", None) or "Asia/Kolkata")
    time_window = parse_time_window(
        message,
        tz_name=tz_name,
        session_state=sess,
        default_minutes=60,
    )
    device, onu = _resolve_target_device_and_onu(parsed, user, session_state=sess)
    window_hours = time_window["window_hours"] if time_window["is_explicit"] else parsed["entities"]["window_hours"]

    active_pb = sess.get("playbook_id")
    active_step = sess.get("step")

    low_msg = (parsed["raw"] or "").lower()
    wants_pagination = any(
        tok in low_msg
        for tok in ("show next", "next 20", "next 50", "next page", "load more", "more rows", "more events")
    ) or low_msg.strip() == "more"
    if wants_pagination and sess.get("last_intent"):
        intent = str(sess["last_intent"])
    wants_raw_metrics = any(
        tok in low_msg
        for tok in ("minute-by-minute", "minute by minute", "per minute", "every minute", "raw metrics", "metric table")
    )
    wants_timeline = (
        intent == "timeline"
        or wants_raw_metrics
        or (
            intent not in (
                "mac_lookup", "interface_detail", "config_diff", "traps_syslog",
                "fiber_topology", "discovery_deep", "ipam_subpools",
                "notification_delivery", "poller_platform", "audit_logs",
                "incidents_maintenance",
            )
            and time_window["is_explicit"]
            and time_window["window_minutes"] <= 180
            and any(k in low_msg for k in ("what happened", "events", "traps", "syslog", "cpu", "latency", "rx", "flap"))
        )
    )

    offset = parse_pagination_offset(sess, message)

    # Continue active troubleshooting playbook first; only trigger a new one if none is active
    # or the user explicitly switches to a different playbook.
    triggered_pb = detect_playbook_trigger(message)
    if active_pb and active_step and not parsed["entities"]["oids"] and (not triggered_pb or triggered_pb == active_pb):
        res = run_playbook_step(str(active_pb), str(active_step), message, device=device, onu=onu)
        intent = "playbook"
        res.setdefault("data_scope", "playbook")
        res.setdefault("analyzer_used", f"playbook:{active_pb}")
    elif triggered_pb:
        res = run_playbook_step(triggered_pb, "start", message, device=device, onu=onu)
        intent = "playbook"
        res.setdefault("data_scope", "playbook")
        res.setdefault("analyzer_used", f"playbook:{triggered_pb}")
    elif intent == "mac_lookup":
        wants_offline = ("offline" in low_msg or "flap" in low_msg) or (wants_pagination and sess.get("last_analyzer") == "mac_offline_logs")
        res = analyze_mac_table_and_offline_logs(
            device=device,
            onu=onu,
            macs=parsed["entities"]["macs"],
            time_window=time_window,
            user=user,
            client=client_channel,
            offset=offset,
            wants_offline=wants_offline,
        )
    elif intent == "interface_detail":
        res = analyze_interface_details(
            device=device,
            time_window=time_window,
            user=user,
            client=client_channel,
            offset=offset,
            errors_only=("error" in low_msg or "discard" in low_msg or "crc" in low_msg),
        )
    elif intent == "config_diff":
        res = analyze_config_diff(device=device, user=user, client=client_channel)
    elif intent == "traps_syslog":
        mode = "traps" if ("trap" in low_msg and "syslog" not in low_msg) else ("syslog" if ("syslog" in low_msg and "trap" not in low_msg) else "both")
        res = analyze_traps_and_syslog(
            device=device,
            time_window=time_window,
            user=user,
            client=client_channel,
            offset=offset,
            mode=mode,
        )
    elif intent == "fiber_topology":
        res = analyze_fiber_and_topology(
            device=device,
            user=user,
            client=client_channel,
            offset=offset,
        )
    elif intent == "discovery_deep":
        focus = "history" if "history" in low_msg else ("interfaces" if "interface" in low_msg else "neighbors")
        res = analyze_discovery_deep(
            user=user,
            client=client_channel,
            offset=offset,
            focus=focus,
        )
    elif intent == "ipam_subpools":
        res = analyze_ipam_subpools(
            user=user,
            raw_text=parsed["raw"],
            client=client_channel,
            offset=offset,
        )
    elif intent == "notification_delivery":
        res = analyze_notification_delivery(
            device=device,
            time_window=time_window,
            user=user,
            client=client_channel,
            offset=offset,
        )
    elif intent == "poller_platform":
        res = analyze_poller_and_platform(user=user, client=client_channel)
    elif intent == "audit_logs":
        res = analyze_audit_logs(
            device=device,
            time_window=time_window,
            user=user,
            client=client_channel,
            offset=offset,
        )
    elif intent == "incidents_maintenance":
        res = analyze_incidents_and_maintenance(
            device=device,
            time_window=time_window,
            user=user,
            client=client_channel,
            offset=offset,
        )
    elif intent == "calc_optical":
        res = calculate_optical_budget(parsed["raw"])
    elif intent == "calc_cidr":
        res = calculate_cidr_subnet(parsed["raw"])
    elif intent == "calc_sla":
        res = calculate_sla(parsed["raw"], device=device, onu=onu, time_window=time_window, user=user)
    elif intent == "shift_handover":
        handover_tw = time_window if time_window["is_explicit"] else parse_time_window("last 12 hours", tz_name=tz_name)
        res = generate_shift_handover(user=user, time_window=handover_tw)
    elif intent == "incident_report":
        report_tw = time_window if time_window["is_explicit"] else parse_time_window("last 24 hours", tz_name=tz_name)
        res = generate_incident_report_draft(device=device, onu=onu, time_window=report_tw, user=user)
    elif intent == "compare":
        res = generate_comparison(parsed["raw"], user=user, fallback_device=device)
    elif intent == "knowledge_qa":
        res = answer_knowledge_query(parsed["raw"])
    elif wants_timeline:
        res = build_minute_timeline(
            device=device,
            onu=onu,
            time_window=time_window,
            user=user,
            client=client_channel,
            offset=offset,
            wants_raw_metrics=wants_raw_metrics,
        )
        intent = "timeline"
    elif intent == "greeting":
        res = _greeting_response(parsed["page_key"])
        res.setdefault("data_scope", "summary")
        res.setdefault("analyzer_used", "greeting")
    elif intent == "mib_lookup":
        res = _lookup_mib_or_trap(parsed)
        res.setdefault("data_scope", "on_demand_detail")
        res.setdefault("analyzer_used", "mib_catalog")
    elif intent == "setup_guide":
        res = _build_setup_guidance(parsed, device)
        res.setdefault("data_scope", "on_demand_detail")
        res.setdefault("analyzer_used", "setup_guide")
    elif intent == "root_cause":
        res = _analyze_root_cause(device, onu, window_hours, user)
        res.setdefault("data_scope", "summary")
        res.setdefault("analyzer_used", "root_cause")
    elif intent == "optical_diag":
        if onu:
            res = _analyze_onu_optical(onu, device, window_hours)
            res.setdefault("analyzer_used", "onu_optical")
        elif device:
            res = _analyze_device_health(device, window_hours)
            res.setdefault("analyzer_used", "device_health")
        else:
            res = _analyze_fleet_overview(user)
            res.setdefault("analyzer_used", "fleet_overview")
        res.setdefault("data_scope", "summary")
    elif intent == "discovery_diag":
        res = analyze_auto_discovery(user)
        res.setdefault("data_scope", "summary")
        res.setdefault("analyzer_used", "auto_discovery")
    elif intent == "ipam_services":
        if any(k in low_msg for k in ("leased line", "circuit", "probe", "synthetic", "ssl", "tls")):
            res = analyze_services_and_circuits(user)
            res.setdefault("analyzer_used", "services_circuits")
        else:
            res = analyze_ipam_deep(user, raw_text=parsed["raw"])
            res.setdefault("analyzer_used", "ipam_deep")
        res.setdefault("data_scope", "summary")
    elif intent == "device_health":
        if onu and not ("olt" in low_msg):
            res = _analyze_onu_optical(onu, device, window_hours)
            res.setdefault("analyzer_used", "onu_optical")
        elif device:
            res = _analyze_device_health(device, window_hours)
            res.setdefault("analyzer_used", "device_health")
        else:
            res = _analyze_fleet_overview(user)
            res.setdefault("analyzer_used", "fleet_overview")
        res.setdefault("data_scope", "summary")
    else:
        res = _analyze_fleet_overview(user)
        res.setdefault("data_scope", "summary")
        res.setdefault("analyzer_used", "fleet_overview")

    res["intent"] = intent
    res["confidence"] = parsed["confidence"]
    res.setdefault("audience", detect_audience_level(message))
    if "playbook_state" not in res:
        res["playbook_state"] = None
    if "freshness" not in res and (device or intent in ("device_health", "root_cause", "optical_diag")):
        res["freshness"] = get_freshness_summary(device, tz_name=tz_name)
    if device:
        res["resolved_device"] = {"id": device.id, "name": device.name, "ip_address": device.ip_address}
    if onu:
        res["resolved_onu"] = {"id": onu.id, "serial_number": onu.serial_number, "status": onu.status}

    if device and client_channel == "mobile" and res.get("data_scope") == "summary":
        sugs = list(res.get("suggestions") or [])
        if len(sugs) < 4 and "Show learned MAC table" not in sugs and (device.device_category or "").lower() == "olt":
            sugs.append("Show learned MAC table")
        elif len(sugs) < 4 and "Show config diff" not in sugs:
            sugs.append("Show config diff")
        res["suggestions"] = sugs

    pb_out = res.get("playbook_state") or {}
    pg_out = res.get("pagination") or {}
    res["session_state"] = {
        "playbook_id": pb_out.get("playbook_id") if isinstance(pb_out, dict) else None,
        "step": pb_out.get("step") if isinstance(pb_out, dict) else None,
        "last_device_id": device.id if device else None,
        "last_onu_id": onu.id if onu else None,
        "last_intent": intent,
        "last_analyzer": res.get("analyzer_used"),
        "last_time_window": serialize_time_window(time_window),
        "pagination_cursor": pg_out.get("next_token") if isinstance(pg_out, dict) else None,
    }

    if intent != "playbook":
        res = maybe_enhance_with_llm(message, res)
    else:
        res["ai_provider"] = "deterministic"
    return res


def get_context_summary(context: Optional[Dict[str, Any]], user: Any) -> Dict[str, Any]:
    """Return lightweight mascot state, proactive status line, and page starter chips."""
    parsed = parse_query("", context)
    device, onu = _resolve_target_device_and_onu(parsed, user)

    state = "idle"
    banner = "Orbi is ready to help with setup and live diagnostics."

    if onu:
        st = (onu.status or "").upper()
        if st in ("LOS", "OFFLINE", "DYING_GASP"):
            state = "critical"
            banner = f"ONU {onu.serial_number} is {st} ({onu.offline_reason or 'check optical path'})."
        elif onu.rx_power_dbm is not None and onu.rx_power_dbm < -25.0:
            state = "warning"
            banner = f"ONU {onu.serial_number} Rx is {round(onu.rx_power_dbm, 2)} dBm (low optical margin)."
        else:
            state = "healthy"
            banner = f"ONU {onu.serial_number} is {st}."
    elif device:
        st = (device.status or "").upper()
        if st in ("OFFLINE", "PING_UNAVAILABLE"):
            state = "critical"
            banner = f"{device.name} is {st}."
        elif st in ("DEGRADED", "SNMP_UNAVAILABLE") or (device.los_onus or 0) > 0:
            state = "warning"
            banner = f"{device.name} needs attention ({st}, {device.los_onus or 0} LOS ONUs)."
        else:
            state = "healthy"
            banner = f"{device.name} is ONLINE (CPU {round(device.cpu_usage or 0, 0)}%, RTT {round(device.last_response_time_ms or 0, 1)} ms)."
    else:
        domain_alert = get_domain_context_alert(parsed["page_key"], user)
        if domain_alert is not None:
            state, banner = domain_alert
        else:
            devs = apply_device_tenant_scope(
                NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)),
                NetworkDevice,
                user,
            ).all()
            offline = sum(1 for d in devs if (d.status or "").upper() in ("OFFLINE", "PING_UNAVAILABLE"))
            degraded = sum(1 for d in devs if (d.status or "").upper() in ("DEGRADED", "SNMP_UNAVAILABLE"))
            if offline > 0:
                state = "critical"
                banner = f"{offline} device(s) offline across your fleet."
            elif degraded > 0:
                state = "warning"
                banner = f"{degraded} device(s) degraded across your fleet."
            elif devs:
                state = "healthy"
                banner = f"All {len(devs)} monitored devices are online."

    return {
        "state": state,
        "banner": banner,
        "page_key": parsed["page_key"],
        "suggestions": get_page_suggestions(parsed["page_key"]),
    }
