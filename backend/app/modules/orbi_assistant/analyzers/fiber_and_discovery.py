"""GIS fiber routes/junctions, L2/L3 topology, discovery details, and IP sub-pool analyzers."""

from typing import Any, Dict, List, Optional

from sqlalchemy import desc, or_

from app.models_network import (
    FiberJunction,
    FiberRoute,
    IPAllocation,
    IPPool,
    IPSubPool,
    NetworkDevice,
    TopologyLink,
)
from app.modules.auto_discovery.models import (
    DiscoveredDevice,
    DiscoveryCredential,
    DiscoveryHistory,
    DiscoveryInterface,
    DiscoveryJob,
    DiscoveryNeighbor,
    DiscoverySubnet,
)
from app.routes.auth_utils import apply_device_tenant_scope

from ..timeline import paginate_items


def analyze_fiber_and_topology(
    device: Optional[NetworkDevice],
    user: Any,
    client: str = "web",
    offset: int = 0,
) -> Dict[str, Any]:
    """Inspect GIS FiberRoute, FiberJunction, TopologyLink, and DiscoveryNeighbor tables."""
    routes_q = FiberRoute.query
    if device:
        routes_q = routes_q.filter(
            or_(FiberRoute.start_device_id == device.id, FiberRoute.end_device_id == device.id)
        )
    routes = routes_q.limit(100).all()
    cut_routes = [r for r in routes if (r.status or "").upper() in ("CUT", "DEGRADED")]

    junctions = FiberJunction.query.limit(100).all()
    damaged_j = [j for j in junctions if (j.status or "").upper() in ("DAMAGED", "MAINTENANCE")]

    links_q = TopologyLink.query.filter(TopologyLink.is_deleted.is_(False))
    if device:
        links_q = links_q.filter(
            or_(TopologyLink.source_device_id == device.id, TopologyLink.target_device_id == device.id)
        )
    links = links_q.limit(120).all()

    rows: List[Dict[str, str]] = []
    for r in routes:
        rows.append({
            "kind": "FIBER",
            "title": f"{r.name} ({r.route_code})",
            "meta": f"{r.cable_type} | {int(r.total_length_meters or 0)}m | {r.status} | Atten {r.optical_attenuation_db or 0} dB",
        })
    for l in links:
        rows.append({
            "kind": l.protocol or "LINK",
            "title": f"{l.protocol or 'LLDP'}: {l.source_port or '?'} -> {l.target_sysname} ({l.target_port or '?'})",
            "meta": f"Type: {l.link_type} | Confidence: {round(float(l.confidence or 0) * 100)}%",
        })
    for j in damaged_j:
        rows.append({
            "kind": "JUNCTION",
            "title": f"Junction {j.name} ({j.junction_code})",
            "meta": f"{j.junction_type} | {j.status} | Ports {j.used_ports}/{j.capacity_ports}",
        })

    page_rows, pg = paginate_items(rows, client=client, offset=offset)
    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": "Fiber & Topology Summary",
            "items": [
                {"label": "Fiber Routes", "value": str(len(routes)), "tone": "brand"},
                {"label": "Cut / Degraded", "value": str(len(cut_routes)), "tone": "danger" if cut_routes else "success"},
                {"label": "Junctions", "value": str(len(junctions)), "tone": "neutral"},
                {"label": "Topo Links", "value": str(len(links)), "tone": "success" if links else "neutral"},
            ],
        }
    ]
    if page_rows:
        cards.append({
            "type": "list",
            "title": "Routes, Links & Attention Junctions",
            "items": [{"title": f"[{x['kind']}] {x['title']}", "meta": x["meta"]} for x in page_rows],
        })

    state = "critical" if cut_routes else ("warning" if damaged_j else "healthy")
    return {
        "state": state,
        "reply": (
            f"Fiber & topology view: {len(routes)} fiber route(s) ({len(cut_routes)} cut/degraded), "
            f"{len(junctions)} junction(s) ({len(damaged_j)} damaged/maintenance), and {len(links)} L2/L3 topology link(s)."
        ),
        "cards": cards,
        "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Show LLDP discovery neighbors", "Show fleet overview"],
        "actions": [{"label": "Open GIS Fiber Map", "href": "/portals/network/gis-map.html"}],
        "pagination": pg,
        "data_scope": "on_demand_detail",
        "analyzer_used": "fiber_topology",
    }


def analyze_discovery_deep(
    user: Any,
    client: str = "web",
    offset: int = 0,
    focus: str = "neighbors",
) -> Dict[str, Any]:
    """Deep Auto-Discovery view covering neighbors, interfaces, history, subnets, and cred counts."""
    creds_cnt = apply_device_tenant_scope(DiscoveryCredential.query, DiscoveryCredential, user).count()
    subnets_cnt = apply_device_tenant_scope(DiscoverySubnet.query, DiscoverySubnet, user).count()
    jobs_cnt = apply_device_tenant_scope(DiscoveryJob.query, DiscoveryJob, user).count()
    devs = apply_device_tenant_scope(DiscoveredDevice.query, DiscoveredDevice, user).limit(200).all()
    dev_ids = [d.id for d in devs]

    items: List[Dict[str, str]] = []
    if focus == "history":
        hist_rows = DiscoveryHistory.query.order_by(desc(DiscoveryHistory.created_at)).limit(120).all()
        for h in hist_rows:
            items.append({
                "title": f"[{h.event_type}] {h.summary}",
                "meta": f"By {h.actor or 'system'} | {h.created_at.strftime('%m-%d %H:%M') if h.created_at else '-'}",
            })
        title = f"Discovery History ({len(hist_rows)})"
    elif focus == "interfaces" and dev_ids:
        if_rows = DiscoveryInterface.query.filter(DiscoveryInterface.discovered_device_id.in_(dev_ids)).limit(150).all()
        for i in if_rows:
            items.append({
                "title": f"{i.if_name or i.if_descr or f'if{i.if_index}'} ({i.oper_status})",
                "meta": f"Admin {i.admin_status} | MAC {i.mac_address or '-'} | Dev #{i.discovered_device_id}",
            })
        title = f"Discovered Interfaces ({len(if_rows)})"
    else:
        nbrs = DiscoveryNeighbor.query.limit(150).all()
        for n in nbrs:
            items.append({
                "title": f"[{n.protocol}] {n.local_interface or '?'} -> {n.remote_device_id_str or '?'} ({n.remote_port_id or '?'})",
                "meta": n.remote_port_desc or f"Discovered Dev #{n.discovered_device_id}",
            })
        title = f"LLDP / CDP / Bridge Neighbors ({len(nbrs)})"

    page_items, pg = paginate_items(items, client=client, offset=offset)
    cards: List[Dict[str, Any]] = [
        {
            "type": "metrics",
            "title": "Discovery Scope Summary",
            "items": [
                {"label": "Profiles", "value": str(creds_cnt), "tone": "success" if creds_cnt else "warning"},
                {"label": "Subnets", "value": str(subnets_cnt), "tone": "brand"},
                {"label": "Jobs", "value": str(jobs_cnt), "tone": "neutral"},
                {"label": "Devices", "value": str(len(devs)), "tone": "neutral"},
            ],
        }
    ]
    if page_items:
        cards.append({"type": "list", "title": title, "items": page_items})

    return {
        "state": "healthy" if items else "idle",
        "reply": f"{title}: showing {len(page_items)} row(s). ({creds_cnt} SNMP profile(s), {subnets_cnt} subnet(s), {len(devs)} discovered host(s)).",
        "cards": cards,
        "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Show discovery history", "Show fiber routes and topology"],
        "actions": [{"label": "Open Auto-Discovery", "href": "/portals/network/auto-discovery.html"}],
        "pagination": pg,
        "data_scope": "on_demand_detail",
        "analyzer_used": "discovery_deep",
    }


def analyze_ipam_subpools(
    user: Any,
    raw_text: str = "",
    client: str = "web",
    offset: int = 0,
) -> Dict[str, Any]:
    """Deep IPSubPool breakdown alongside parent IPPool and IPAllocation stats."""
    pools = apply_device_tenant_scope(IPPool.query, IPPool, user).all()
    if not pools:
        return {
            "state": "idle",
            "reply": "No IP pools or sub-pools exist yet.",
            "cards": [],
            "suggestions": ["Show fleet overview"],
            "actions": [{"label": "Open IP Management", "href": "/portals/network/ip-management.html"}],
            "data_scope": "on_demand_detail",
            "analyzer_used": "ipam_subpools",
        }

    pool_ids = [p.id for p in pools]
    sub_pools = IPSubPool.query.filter(IPSubPool.pool_id.in_(pool_ids)).all()
    alloc_count = IPAllocation.query.filter(
        IPAllocation.pool_id.in_(pool_ids),
        IPAllocation.is_deleted.is_(False),
    ).count()

    rows = [
        [
            sp.name,
            sp.cidr,
            sp.purpose or "-",
            f"{sp.used_ips or 0}/{sp.total_ips or 0}",
            str(sp.vlan_id or "-"),
        ]
        for sp in sub_pools
    ]
    page_rows, pg = paginate_items(rows, client=client, offset=offset)

    cards = []
    if page_rows:
        cards.append({
            "type": "table",
            "title": f"IP Sub-Pools ({len(sub_pools)} total)",
            "columns": ["Name", "CIDR", "Purpose", "Used/Total", "VLAN"],
            "rows": page_rows,
        })

    return {
        "state": "healthy",
        "reply": f"IPAM breakdown: {len(pools)} parent pool(s), {len(sub_pools)} sub-pool(s), and {alloc_count} active/reserved IP record(s).",
        "cards": cards,
        "suggestions": ([f"Show next {pg['limit']}"] if pg["has_more"] else []) + ["Audit IPAM overlaps and free IPs", "Show fleet overview"],
        "actions": [{"label": "Open IP Management", "href": "/portals/network/ip-management.html"}],
        "pagination": pg,
        "data_scope": "on_demand_detail",
        "analyzer_used": "ipam_subpools",
    }
