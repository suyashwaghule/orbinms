"""Domain-specific Phase 3 advisors for IPAM, Auto-Discovery, Leased Lines, and Synthetic Probes."""

from collections import Counter
import ipaddress
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc

from app.models_network import IPAllocation, IPPool, LeasedLine, SyntheticProbe
from app.modules.auto_discovery.models import (
    DiscoveryCredential,
    DiscoveryJob,
    DiscoverySubnet,
    DiscoveredDevice,
)
from app.routes.auth_utils import apply_device_tenant_scope


def _suggest_free_ips(pool: IPPool, allocated_set: set, limit: int = 4) -> List[str]:
    """Scan up to 512 hosts in a pool CIDR to suggest unused IPv4 addresses."""
    try:
        net = ipaddress.ip_network(pool.cidr, strict=False)
    except (ValueError, TypeError):
        return []

    excluded = set(allocated_set)
    if pool.gateway:
        excluded.add(pool.gateway.strip())

    free: List[str] = []
    checked = 0
    for host in net.hosts():
        checked += 1
        if checked > 512:
            break
        ip_str = str(host)
        if ip_str not in excluded:
            free.append(ip_str)
            if len(free) >= limit:
                break
    return free


def _find_overlapping_pools(pools: List[IPPool]) -> List[Tuple[str, str]]:
    parsed: List[Tuple[IPPool, ipaddress.IPv4Network]] = []
    for p in pools:
        try:
            net = ipaddress.ip_network(p.cidr, strict=False)
            if isinstance(net, ipaddress.IPv4Network):
                parsed.append((p, net))
        except (ValueError, TypeError):
            continue

    overlaps: List[Tuple[str, str]] = []
    for i in range(len(parsed)):
        for j in range(i + 1, len(parsed)):
            if parsed[i][1].overlaps(parsed[j][1]):
                overlaps.append(
                    (
                        f"{parsed[i][0].name} ({parsed[i][0].cidr})",
                        f"{parsed[j][0].name} ({parsed[j][0].cidr})",
                    )
                )
    return overlaps


def analyze_ipam_deep(user: Any, raw_text: str = "") -> Dict[str, Any]:
    """Audit IPAM pools for exhaustion, CIDR overlaps, duplicate IPs, and suggest free IPs."""
    pools = apply_device_tenant_scope(IPPool.query, IPPool, user).all()
    if not pools:
        return {
            "state": "idle",
            "reply": "No IP pools are configured yet. Create your first IP Pool under IP Management to track subnets and allocations.",
            "cards": [],
            "suggestions": ["Show fleet overview", "How do I add an OLT?"],
            "actions": [{"label": "Open IP Management", "href": "/portals/network/ip-management.html"}],
        }

    pool_ids = [p.id for p in pools]
    allocs = IPAllocation.query.filter(
        IPAllocation.pool_id.in_(pool_ids),
        IPAllocation.is_deleted.is_(False),
    ).all()
    active_ips = [a.ip_address for a in allocs if (a.status or "active").lower() == "active"]
    dup_counts = {ip: cnt for ip, cnt in Counter(active_ips).items() if cnt > 1}
    overlaps = _find_overlapping_pools(pools)

    hot_pools: List[str] = []
    crit_pools: List[str] = []
    for p in pools:
        tot = p.total_ips or 0
        used = p.used_ips or 0
        if tot > 0:
            pct = (used / tot) * 100.0
            if pct >= 95.0:
                crit_pools.append(f"{p.name} ({pct:.0f}%)")
            elif pct >= 80.0:
                hot_pools.append(f"{p.name} ({pct:.0f}%)")

    # Suggest free IPs in either a mentioned pool or the first pool with room
    low_q = (raw_text or "").lower()
    target_pool = next((p for p in pools if p.name and p.name.lower() in low_q), None) or pools[0]
    pool_alloc_ips = {a.ip_address for a in allocs if a.pool_id == target_pool.id and (a.status or "").lower() == "active"}
    free_ips = _suggest_free_ips(target_pool, pool_alloc_ips, limit=4)

    state = "critical" if (crit_pools or dup_counts or overlaps) else ("warning" if hot_pools else "healthy")
    notes = [f"IPAM audit across {len(pools)} pool(s) and {len(active_ips)} active allocation(s):"]
    if crit_pools:
        notes.append(f"Critical exhaustion (>=95%): {', '.join(crit_pools)}.")
    elif hot_pools:
        notes.append(f"High utilization (>=80%): {', '.join(hot_pools)}.")
    else:
        notes.append("All pools have healthy free IP capacity.")
    if overlaps:
        notes.append(f"Detected {len(overlaps)} overlapping CIDR pair(s).")
    if dup_counts:
        notes.append(f"Found {len(dup_counts)} duplicate active IP assignment(s): {', '.join(list(dup_counts.keys())[:3])}.")
    if free_ips:
        notes.append(f"Next free IPs in {target_pool.name} ({target_pool.cidr}): {', '.join(free_ips)}.")

    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": "IPAM Health & Capacity",
            "items": [
                {"label": "Total Pools", "value": str(len(pools)), "tone": "brand"},
                {"label": "Pools >= 80%", "value": str(len(hot_pools) + len(crit_pools)), "tone": "warning" if (hot_pools or crit_pools) else "success"},
                {"label": "CIDR Overlaps", "value": str(len(overlaps)), "tone": "danger" if overlaps else "success"},
                {"label": "Duplicate IPs", "value": str(len(dup_counts)), "tone": "danger" if dup_counts else "success"},
            ],
        }
    ]
    if overlaps:
        cards.append({
            "type": "list",
            "title": "Overlapping Subnets",
            "items": [{"title": a, "meta": f"Overlaps with {b}"} for a, b in overlaps[:4]],
        })

    return {
        "state": state,
        "reply": " ".join(notes),
        "cards": cards,
        "suggestions": ["Check synthetic probes and leased lines", "Show fleet overview"],
        "actions": [{"label": "Open IP Management", "href": "/portals/network/ip-management.html"}],
    }


def analyze_auto_discovery(user: Any) -> Dict[str, Any]:
    """Diagnose Auto-Discovery readiness, missed SNMP hosts, and pending imports."""
    creds = apply_device_tenant_scope(DiscoveryCredential.query, DiscoveryCredential, user).all()
    subnets = apply_device_tenant_scope(DiscoverySubnet.query, DiscoverySubnet, user).all()
    latest_job = (
        apply_device_tenant_scope(DiscoveryJob.query, DiscoveryJob, user)
        .order_by(desc(DiscoveryJob.created_at))
        .first()
    )
    devs = apply_device_tenant_scope(DiscoveredDevice.query, DiscoveredDevice, user).all()

    new_ready = [d for d in devs if (d.import_status or "").upper() == "NEW" and not d.ignored]
    ignored = [d for d in devs if d.ignored or (d.import_status or "").upper() == "IGNORED"]
    snmp_failed = [d for d in devs if (d.snmp_status or "").upper() in ("AUTH_FAILED", "UNREACHABLE", "UNPROBED") and not d.ignored]

    findings: List[str] = []
    state = "healthy"

    if not creds:
        state = "warning"
        findings.append("No Discovery SNMP credentials are saved yet — scans will only detect ICMP/ARP without vendor fingerprinting.")
    if snmp_failed:
        state = "warning"
        findings.append(
            f"{len(snmp_failed)} discovered host(s) responded to ping/ARP but failed SNMP probing "
            "(check SNMP community order, SNMPv3 keys, or UDP/161 ACLs on target devices)."
        )
    if new_ready:
        findings.append(f"{len(new_ready)} newly discovered device(s) are ready to review and import.")
    if ignored:
        findings.append(f"{len(ignored)} host(s) are currently Ignored (toggle Show Ignored or Re-include ignored IPs on scan).")
    if latest_job:
        findings.append(
            f"Latest scan '{latest_job.name}' is {latest_job.status} "
            f"({latest_job.active_hosts}/{latest_job.total_ips} active, {latest_job.snmp_responsive} SNMP responsive)."
        )
    if not findings:
        findings.append(
            f"Auto-Discovery is ready with {len(creds)} credential profile(s) and {len(subnets)} subnet scope(s)."
        )

    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": "Auto-Discovery Pipeline",
            "items": [
                {"label": "SNMP Profiles", "value": str(len(creds)), "tone": "warning" if not creds else "success"},
                {"label": "Subnets", "value": str(len(subnets)), "tone": "brand"},
                {"label": "Ready to Import", "value": str(len(new_ready)), "tone": "brand" if new_ready else "neutral"},
                {"label": "SNMP Missed / Auth Fail", "value": str(len(snmp_failed)), "tone": "warning" if snmp_failed else "success"},
            ],
        }
    ]
    if snmp_failed:
        cards.append({
            "type": "list",
            "title": "Hosts Missing SNMP Response",
            "items": [
                {"title": f"{d.hostname or d.ip_address} ({d.ip_address})", "meta": f"SNMP: {d.snmp_status} | Availability: {d.availability}"}
                for d in snmp_failed[:4]
            ],
        })

    return {
        "state": state,
        "reply": " ".join(findings),
        "cards": cards,
        "suggestions": ["Troubleshoot SNMP unreachable", "Show fleet overview"],
        "actions": [{"label": "Open Auto-Discovery", "href": "/portals/network/auto-discovery.html"}],
    }


def analyze_services_and_circuits(user: Any) -> Dict[str, Any]:
    """Evaluate LeasedLine circuits and SyntheticProbe SLA / TLS expiration health."""
    lines = LeasedLine.query.filter(LeasedLine.is_deleted.is_(False)).all()
    probes = apply_device_tenant_scope(
        SyntheticProbe.query.filter(SyntheticProbe.is_deleted.is_(False)),
        SyntheticProbe,
        user,
    ).all()

    down_lines = [l for l in lines if (l.status or "").upper() != "ONLINE" or (l.interface_status or "").lower() == "down"]
    degraded_lines = [
        l for l in lines
        if l not in down_lines and ((l.latency_ms or 0) >= 80.0 or (l.packet_loss or 0) > 1.0)
    ]

    down_probes = [p for p in probes if (p.last_status or "").upper() == "DOWN"]
    warn_probes = [p for p in probes if (p.last_status or "").upper() == "WARNING"]
    expiring_tls = [
        p for p in probes
        if p.tls_days_remaining is not None and p.tls_days_remaining <= (p.tls_warn_days or 14)
    ]

    state = "critical" if (down_lines or down_probes) else ("warning" if (degraded_lines or warn_probes or expiring_tls) else "healthy")
    notes = [
        f"Circuits & Services check: {len(lines)} leased line(s) ({len(down_lines)} down, {len(degraded_lines)} high-latency/loss) "
        f"and {len(probes)} synthetic probe(s) ({len(down_probes)} down, {len(expiring_tls)} TLS expiring soon)."
    ]
    if down_lines:
        notes.append("Down circuits: " + ", ".join(f"{l.name} ({l.circuit_id})" for l in down_lines[:3]) + ".")
    if expiring_tls:
        notes.append("Expiring TLS certificates: " + ", ".join(f"{p.name} ({p.tls_days_remaining}d left)" for p in expiring_tls[:3]) + ".")

    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": "Leased Lines & Synthetic Probes",
            "items": [
                {"label": "Circuits Down", "value": str(len(down_lines)), "tone": "danger" if down_lines else "success"},
                {"label": "Circuits Degraded", "value": str(len(degraded_lines)), "tone": "warning" if degraded_lines else "success"},
                {"label": "Probes Down", "value": str(len(down_probes)), "tone": "danger" if down_probes else "success"},
                {"label": "TLS Expiring", "value": str(len(expiring_tls)), "tone": "warning" if expiring_tls else "success"},
            ],
        }
    ]
    issue_items = [
        {"title": f"Circuit {l.name} ({l.status})", "meta": f"{l.provider} | RTT {l.latency_ms or 0} ms | Loss {l.packet_loss or 0}%"}
        for l in (down_lines + degraded_lines)[:3]
    ] + [
        {"title": f"Probe {p.name} ({p.last_status})", "meta": f"{(p.probe_type or 'probe').upper()} {p.target} | TLS {p.tls_days_remaining if p.tls_days_remaining is not None else '-'}d"}
        for p in (down_probes + warn_probes + expiring_tls)[:3]
    ]
    if issue_items:
        cards.append({"type": "list", "title": "Circuits & Probes Needing Attention", "items": issue_items})

    return {
        "state": state,
        "reply": " ".join(notes),
        "cards": cards,
        "suggestions": ["Troubleshoot high latency", "Show fleet overview"],
        "actions": [
            {"label": "Open Leased Lines", "href": "/portals/network/leased-lines.html"},
            {"label": "Open Services", "href": "/portals/network/services.html"},
        ],
    }


def get_domain_context_alert(page_key: str, user: Any) -> Optional[Tuple[str, str]]:
    """Return proactive (state, banner) for non-device pages when issues exist."""
    if page_key == "ip-management":
        res = analyze_ipam_deep(user)
        if res["state"] in ("warning", "critical"):
            return res["state"], res["reply"][:140]
        return "healthy", "IPAM pools healthy with no overlapping CIDRs."

    if page_key == "auto-discovery":
        res = analyze_auto_discovery(user)
        return res["state"], res["reply"][:140]

    if page_key in ("services", "leased-lines"):
        res = analyze_services_and_circuits(user)
        return res["state"], res["reply"][:140]

    return None
