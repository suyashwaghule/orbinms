"""Topology Correlation & NetworkX Graph Engine (Confirmed vs Inferred Relationships)."""

import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app import db
from app.models_network import NetworkDevice, TopologyLink
from .discovery_utils import normalize_mac
from .models import DiscoveredDevice, DiscoveryInterface, DiscoveryNeighbor

logger = logging.getLogger('orbinms.auto_discovery.topology')

try:
    import networkx as nx  # type: ignore
    HAS_NETWORKX = True
except ImportError:
    nx = None
    HAS_NETWORKX = False


def build_discovery_indexes(tenant_id: Optional[str] = None) -> Dict[str, Dict[str, DiscoveredDevice]]:
    """Index all active DiscoveredDevice rows by IP, MAC, and hostname/sysName for fast correlation."""
    q = DiscoveredDevice.query.filter_by(is_deleted=False)
    if tenant_id is not None:
        q = q.filter(db.or_(DiscoveredDevice.tenant_id == tenant_id, DiscoveredDevice.tenant_id.is_(None)))
    devices = q.all()

    by_id: Dict[int, DiscoveredDevice] = {}
    by_ip: Dict[str, DiscoveredDevice] = {}
    by_mac: Dict[str, DiscoveredDevice] = {}
    by_name: Dict[str, DiscoveredDevice] = {}

    for dev in devices:
        by_id[dev.id] = dev
        if dev.ip_address:
            by_ip[dev.ip_address.strip()] = dev
        norm_mac = normalize_mac(dev.mac_address)
        if norm_mac:
            by_mac[norm_mac] = dev
        for nm in (dev.sys_name, dev.hostname):
            if nm and nm.strip():
                by_name[nm.strip().lower()] = dev

    # Also index every interface IP and MAC belonging to discovered devices
    ifaces = DiscoveryInterface.query.filter_by(is_deleted=False).all()
    for iface in ifaces:
        parent = by_id.get(iface.discovered_device_id)
        if not parent:
            continue
        if iface.ip_address:
            by_ip.setdefault(iface.ip_address.strip(), parent)
        imac = normalize_mac(iface.mac_address)
        if imac:
            by_mac.setdefault(imac, parent)

    return {'by_id': by_id, 'by_ip': by_ip, 'by_mac': by_mac, 'by_name': by_name}


def correlate_and_build_topology(
    job_id: Optional[int] = None,
    tenant_id: Optional[str] = None,
    commit: bool = True,
) -> Dict[str, Any]:
    """
    Correlate collected DiscoveryNeighbor records (LLDP, CDP, BRIDGE_MIB, ARP) into
    deduplicated TopologyLink records with explicit confidence & confirmed vs inferred flags.
    Uses NetworkX (with pure-Python graph fallback) to compute graph topology analytics.
    """
    idx = build_discovery_indexes(tenant_id=tenant_id)
    by_ip = idx['by_ip']
    by_mac = idx['by_mac']
    by_name = idx['by_name']
    by_id = idx['by_id']

    monitored_by_name = {
        (d.name or '').strip().lower(): d.id
        for d in NetworkDevice.query.filter_by(is_deleted=False).all()
        if d.name
    }

    q = DiscoveryNeighbor.query.filter_by(is_deleted=False)
    if job_id is not None:
        q = q.filter(DiscoveryNeighbor.job_id == job_id)
    raw_neighbors = q.all()

    now = datetime.utcnow()
    # Best-evidence edge selection per undirected/port-scoped pair
    # key: (src_disc_id, dst_disc_id or remote_name, protocol)
    best_edges: Dict[Tuple[int, str, str], Dict[str, Any]] = {}

    for nbr in raw_neighbors:
        src_dev = by_id.get(nbr.discovered_device_id)
        if not src_dev:
            continue

        proto = (nbr.protocol or '').upper()
        rem_ip = (nbr.remote_mgmt_ip or '').strip()
        rem_mac = normalize_mac(nbr.remote_mac)
        rem_name = (nbr.remote_sys_name or '').strip()

        target_dev = None
        if rem_ip and rem_ip in by_ip:
            target_dev = by_ip[rem_ip]
        elif rem_mac and rem_mac in by_mac:
            target_dev = by_mac[rem_mac]
        elif rem_name and rem_name.lower() in by_name:
            target_dev = by_name[rem_name.lower()]

        # Do not create self-loops or uncorroborated FDB/ARP links unless matched to a known endpoint
        if target_dev and target_dev.id == src_dev.id:
            continue

        if proto in ('LLDP', 'CDP'):
            link_type = 'physical_neighbor'
            is_confirmed = True
            confidence = float(nbr.confidence or (0.95 if proto == 'LLDP' else 0.92))
            if target_dev is None and not (rem_name or rem_ip):
                continue
        elif proto == 'BRIDGE_MIB':
            # Only create topology edges from Bridge MIB FDB if the MAC belongs to another discovered device!
            if target_dev is None:
                continue
            link_type = 'bridge_forwarding'
            is_confirmed = bool(nbr.is_confirmed)
            confidence = float(nbr.confidence or (0.80 if is_confirmed else 0.55))
        elif proto in ('ARP', 'ROUTING'):
            # Strict rule: ARP is NEVER proof of a physical cable; only link to known discovered device as inferred L3 relationship
            if target_dev is None:
                continue
            link_type = 'arp_inferred' if proto == 'ARP' else 'routing_inferred'
            is_confirmed = False
            confidence = float(nbr.confidence or 0.40)
        else:
            continue

        target_label = (
            target_dev.hostname or target_dev.sys_name or target_dev.ip_address
            if target_dev else (rem_name or rem_ip or rem_mac)
        )
        pair_key_target = f"dev:{target_dev.id}" if target_dev else f"ext:{target_label.lower()}"
        edge_key = (src_dev.id, pair_key_target, proto)

        prev = best_edges.get(edge_key)
        if prev is None or confidence > prev['confidence']:
            best_edges[edge_key] = {
                'src_dev': src_dev,
                'target_dev': target_dev,
                'target_sysname': target_label[:150],
                'source_port': (nbr.local_interface or '')[:100],
                'target_port': (nbr.remote_port_desc or nbr.remote_port_id or '')[:100],
                'protocol': proto[:24],
                'link_type': link_type,
                'confidence': round(confidence, 2),
                'is_confirmed': is_confirmed,
                'vlan_id': nbr.vlan_id,
                'remote_mgmt_ip': rem_ip,
                'remote_mac': rem_mac,
            }

    saved_links: List[TopologyLink] = []
    for edge in best_edges.values():
        src_dev = edge['src_dev']
        tgt_dev = edge['target_dev']
        src_mon_id = src_dev.monitoring_device_id
        tgt_mon_id = (tgt_dev.monitoring_device_id if tgt_dev else None) or monitored_by_name.get(edge['target_sysname'].lower())

        existing = TopologyLink.query.filter_by(
            source_discovered_device_id=src_dev.id,
            target_sysname=edge['target_sysname'],
            protocol=edge['protocol'],
            is_deleted=False,
        ).first()

        meta = json.dumps({
            'vlan_id': edge['vlan_id'],
            'remote_mgmt_ip': edge['remote_mgmt_ip'],
            'remote_mac': edge['remote_mac'],
        })

        if existing:
            existing.source_device_id = src_mon_id or existing.source_device_id
            existing.target_device_id = tgt_mon_id or existing.target_device_id
            existing.target_discovered_device_id = tgt_dev.id if tgt_dev else existing.target_discovered_device_id
            existing.discovery_job_id = job_id or existing.discovery_job_id
            existing.source_port = edge['source_port'] or existing.source_port
            existing.target_port = edge['target_port'] or existing.target_port
            existing.link_type = edge['link_type']
            existing.confidence = edge['confidence']
            existing.is_confirmed = edge['is_confirmed']
            existing.metadata_json = meta
            existing.last_verified_at = now
            existing.discovered_at = now
            saved_links.append(existing)
        else:
            row = TopologyLink(
                source_device_id=src_mon_id,
                target_device_id=tgt_mon_id,
                source_discovered_device_id=src_dev.id,
                target_discovered_device_id=tgt_dev.id if tgt_dev else None,
                discovery_job_id=job_id,
                source_port=edge['source_port'],
                target_port=edge['target_port'],
                target_sysname=edge['target_sysname'],
                protocol=edge['protocol'],
                link_type=edge['link_type'],
                confidence=edge['confidence'],
                is_confirmed=edge['is_confirmed'],
                metadata_json=meta,
                discovered_at=now,
                last_verified_at=now,
            )
            db.session.add(row)
            saved_links.append(row)

    if commit:
        db.session.commit()

    return {
        'links_created_or_updated': len(saved_links),
        'confirmed_links': sum(1 for l in saved_links if l.is_confirmed),
        'inferred_links': sum(1 for l in saved_links if not l.is_confirmed),
    }


def get_cytoscape_topology(
    tenant_id: Optional[str] = None,
    vendor: Optional[str] = None,
    device_type: Optional[str] = None,
    status: Optional[str] = None,
    subnet_cidr: Optional[str] = None,
    site: Optional[str] = None,
    confirmed_only: bool = False,
) -> Dict[str, Any]:
    """
    Build Cytoscape.js nodes/edges + NetworkX graph analytics from DiscoveredDevice + TopologyLink.
    Includes external LLDP/CDP endpoint stubs when a neighbor isn't yet scanned.
    """
    dev_q = DiscoveredDevice.query.filter_by(is_deleted=False, ignored=False)
    if tenant_id is not None:
        dev_q = dev_q.filter(db.or_(DiscoveredDevice.tenant_id == tenant_id, DiscoveredDevice.tenant_id.is_(None)))
    if vendor:
        dev_q = dev_q.filter(DiscoveredDevice.vendor.ilike(vendor.strip()))
    if device_type:
        dev_q = dev_q.filter(DiscoveredDevice.device_type.ilike(device_type.strip()))
    if status:
        dev_q = dev_q.filter(DiscoveredDevice.availability == status.strip().upper())
    if subnet_cidr:
        dev_q = dev_q.filter(DiscoveredDevice.subnet_cidr == subnet_cidr.strip())
    if site:
        dev_q = dev_q.filter(DiscoveredDevice.site.ilike(site.strip()))

    devices = dev_q.all()
    dev_by_id = {d.id: d for d in devices}
    dev_by_mon_id = {d.monitoring_device_id: d for d in devices if d.monitoring_device_id}

    link_q = TopologyLink.query.filter_by(is_deleted=False)
    if confirmed_only:
        link_q = link_q.filter(TopologyLink.is_confirmed.is_(True))
    all_links = link_q.all()

    nodes: List[Dict[str, Any]] = []
    node_ids_present = set()
    subnets_set = set()

    for d in devices:
        nid = f"disc_{d.id}"
        node_ids_present.add(nid)
        if d.subnet_cidr:
            subnets_set.add(d.subnet_cidr)
        nodes.append({
            'data': {
                'id': nid,
                'discovered_id': d.id,
                'monitoring_device_id': d.monitoring_device_id,
                'label': d.hostname or d.sys_name or d.ip_address,
                'ip_address': d.ip_address,
                'mac_address': d.mac_address or '',
                'vendor': d.vendor or 'Unknown',
                'model': d.model or 'Unknown',
                'device_type': d.device_type or 'Unknown Device',
                'status': d.availability or 'OFFLINE',
                'snmp_status': d.snmp_status or 'UNPROBED',
                'subnet_cidr': d.subnet_cidr or '',
                'site': d.site or '',
                'import_status': d.import_status or 'NEW',
                'confidence': d.classification_confidence or 0.0,
            }
        })

    # Include un-filtered TopologyLinks whose endpoints match displayed nodes
    edges: List[Dict[str, Any]] = []
    external_stubs_added = set()
    edge_dedupe = set()

    for l in all_links:
        src_disc = dev_by_id.get(l.source_discovered_device_id) if l.source_discovered_device_id else dev_by_mon_id.get(l.source_device_id)
        if not src_disc:
            continue
        tgt_disc = dev_by_id.get(l.target_discovered_device_id) if l.target_discovered_device_id else dev_by_mon_id.get(l.target_device_id)

        src_nid = f"disc_{src_disc.id}"
        if tgt_disc:
            tgt_nid = f"disc_{tgt_disc.id}"
        elif not any([vendor, device_type, status, subnet_cidr, site]):
            stub_key = (l.target_sysname or 'unknown').lower()
            tgt_nid = f"ext_{stub_key}"
            if tgt_nid not in external_stubs_added:
                external_stubs_added.add(tgt_nid)
                nodes.append({
                    'data': {
                        'id': tgt_nid,
                        'discovered_id': None,
                        'label': l.target_sysname,
                        'ip_address': '',
                        'vendor': 'External Neighbor',
                        'model': '',
                        'device_type': 'Unknown Device',
                        'status': 'UNMANAGED',
                        'subnet_cidr': '',
                        'site': src_disc.site or '',
                    }
                })
        else:
            continue

        if src_nid == tgt_nid:
            continue

        # Collapse identical undirected protocol edge for visual clarity while preserving distinct protocols
        pair = tuple(sorted([src_nid, tgt_nid])) + ((l.protocol or 'LLDP'),)
        if pair in edge_dedupe:
            continue
        edge_dedupe.add(pair)

        port_lbl = f"{l.source_port or '?'} <-> {l.target_port or '?'}" if (l.source_port or l.target_port) else (l.protocol or '')
        edges.append({
            'data': {
                'id': f"edge_{l.id}",
                'link_id': l.id,
                'source': src_nid,
                'target': tgt_nid,
                'source_port': l.source_port or '',
                'target_port': l.target_port or '',
                'port_label': port_lbl,
                'protocol': l.protocol or 'LLDP',
                'link_type': l.link_type or 'physical_neighbor',
                'confidence': round(float(l.confidence or 0.9), 2),
                'is_confirmed': bool(l.is_confirmed),
                'last_verified_at': l.last_verified_at.isoformat() if l.last_verified_at else None,
            }
        })

    # NetworkX structural metrics
    graph_stats: Dict[str, Any] = {
        'node_count': len(nodes),
        'edge_count': len(edges),
        'confirmed_edges': sum(1 for e in edges if e['data']['is_confirmed']),
        'inferred_edges': sum(1 for e in edges if not e['data']['is_confirmed']),
        'connected_components': 0,
        'networkx_enabled': HAS_NETWORKX,
    }
    if HAS_NETWORKX and nodes:
        g = nx.Graph()
        for n in nodes:
            g.add_node(n['data']['id'])
        for e in edges:
            g.add_edge(e['data']['source'], e['data']['target'], weight=e['data']['confidence'])
        graph_stats['connected_components'] = nx.number_connected_components(g)
        deg = dict(g.degree())
        for n in nodes:
            n['data']['degree'] = deg.get(n['data']['id'], 0)

    return {
        'nodes': nodes,
        'edges': edges,
        'subnets': sorted(subnets_set),
        'stats': graph_stats,
    }
