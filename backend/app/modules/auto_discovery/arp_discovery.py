"""Layer-2 ARP discovery & Layer-3 SNMP ARP/Routing table collection."""

import logging
import platform
import re
import subprocess
from typing import Any, Dict, List, Optional

from app.monitoring.v2.snmp_client import SNMPClient, SNMPv3Config, resolve_snmp_target
from .discovery_utils import normalize_mac

logger = logging.getLogger('orbinms.auto_discovery.arp')

# RFC 1213 IP-MIB ARP table (ipNetToMediaTable)
OID_IP_NET_TO_MEDIA_PHYS = '1.3.6.1.2.1.4.22.1.2'
OID_IP_NET_TO_MEDIA_NET = '1.3.6.1.2.1.4.22.1.3'
OID_IP_NET_TO_MEDIA_TYPE = '1.3.6.1.2.1.4.22.1.4'

# RFC 1213 / 2096 IP Forwarding / Routing tables
OID_IP_ROUTE_DEST = '1.3.6.1.2.1.4.21.1.1'
OID_IP_ROUTE_IFINDEX = '1.3.6.1.2.1.4.21.1.2'
OID_IP_ROUTE_NEXTHOP = '1.3.6.1.2.1.4.21.1.7'
OID_IP_ROUTE_TYPE = '1.3.6.1.2.1.4.21.1.8'
OID_IP_ROUTE_MASK = '1.3.6.1.2.1.4.21.1.11'


def scan_local_arp(target_ips: List[str], timeout_sec: float = 1.5) -> Dict[str, str]:
    """
    Collect IP -> MAC mappings for local L2 subnets via Scapy ARP broadcast (if available
    and permitted), `/proc/net/arp` (Linux), and `arp -a` fallback.
    """
    ip_to_mac: Dict[str, str] = {}
    target_set = set(target_ips or [])

    # 1. Scapy L2 ARP sweep (best accuracy when running on local L2 with root/CAP_NET_RAW)
    if target_ips:
        try:
            from scapy.all import ARP, Ether, srp  # type: ignore
            if len(target_ips) <= 512:
                ans, _ = srp(
                    Ether(dst='ff:ff:ff:ff:ff:ff') / ARP(pdst=target_ips),
                    timeout=min(2.0, timeout_sec),
                    verbose=0,
                )
                for _, rcv in ans:
                    src_ip = str(getattr(rcv, 'psrc', '') or '').strip()
                    mac = normalize_mac(getattr(rcv, 'hwsrc', ''))
                    if src_ip and mac and (not target_set or src_ip in target_set):
                        ip_to_mac[src_ip] = mac
        except Exception:
            pass

    # 2. Read kernel ARP cache (`/proc/net/arp` on Linux)
    try:
        with open('/proc/net/arp', 'r', encoding='utf-8', errors='ignore') as fh:
            for line in fh.readlines()[1:]:
                cols = line.split()
                if len(cols) >= 4:
                    ip_s, mac_s = cols[0].strip(), normalize_mac(cols[3].strip())
                    if ip_s and mac_s and (not target_set or ip_s in target_set):
                        ip_to_mac.setdefault(ip_s, mac_s)
    except Exception:
        pass

    # 3. Cross-platform `arp -a` kernel cache fallback
    if not ip_to_mac:
        try:
            cmd = ['arp', '-a'] if platform.system().lower() == 'windows' else ['arp', '-an']
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
            if res.returncode == 0 and res.stdout:
                for match in re.finditer(r'(\d{1,3}(?:\.\d{1,3}){3})\D+([0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5})', res.stdout):
                    ip_s = match.group(1)
                    mac_s = normalize_mac(match.group(2))
                    if mac_s and (not target_set or ip_s in target_set):
                        ip_to_mac.setdefault(ip_s, mac_s)
        except Exception:
            pass

    return ip_to_mac


def discover_snmp_arp_table(
    snmp_client: SNMPClient,
    ip_address: str,
    community: Optional[str] = None,
    port: int = 161,
    timeout: float = 2.5,
    retries: int = 1,
    v3_config: Optional[SNMPv3Config] = None,
) -> List[Dict[str, Any]]:
    """
    Walk RFC1213 ipNetToMediaTable on a router/L3 switch.
    Returns inferred IP-to-MAC entries (strictly tagged as L3 ARP evidence, not physical link).
    """
    host, eff_port = resolve_snmp_target(ip_address, port=port, default_port=161)
    phys_rows = snmp_client.bulk_walk(
        host, community=community, base_oid=OID_IP_NET_TO_MEDIA_PHYS,
        port=eff_port, timeout=timeout, retries=retries, max_rows=2000, v3_config=v3_config
    )
    if not phys_rows:
        return []

    type_rows = snmp_client.bulk_walk(
        host, community=community, base_oid=OID_IP_NET_TO_MEDIA_TYPE,
        port=eff_port, timeout=timeout, retries=retries, max_rows=2000, v3_config=v3_config
    )
    type_map: Dict[str, str] = {}
    for oid_s, val in type_rows:
        suffix = oid_s.replace(OID_IP_NET_TO_MEDIA_TYPE + '.', '')
        type_map[suffix] = str(val)

    entries: List[Dict[str, Any]] = []
    for oid_s, val in phys_rows:
        suffix = oid_s.replace(OID_IP_NET_TO_MEDIA_PHYS + '.', '')
        parts = suffix.split('.')
        if len(parts) < 5:
            continue
        try:
            if_index = int(parts[0])
        except ValueError:
            continue
        neighbor_ip = '.'.join(parts[1:5])
        mac = normalize_mac(str(val or ''))
        if not mac or type_map.get(suffix) == '2':  # 2 = invalid
            continue
        entries.append({
            'protocol': 'ARP',
            'local_port_num': if_index,
            'remote_mgmt_ip': neighbor_ip,
            'remote_mac': mac,
            'confidence': 0.40,
            'is_confirmed': False,
        })
    return entries


def discover_snmp_routing_table(
    snmp_client: SNMPClient,
    ip_address: str,
    community: Optional[str] = None,
    port: int = 161,
    timeout: float = 2.5,
    retries: int = 1,
    v3_config: Optional[SNMPv3Config] = None,
) -> List[Dict[str, Any]]:
    """
    Walk RFC1213 ipRouteTable on routers/L3 switches to collect connected subnets and next-hops.
    """
    host, eff_port = resolve_snmp_target(ip_address, port=port, default_port=161)
    dest_rows = snmp_client.bulk_walk(
        host, community=community, base_oid=OID_IP_ROUTE_DEST,
        port=eff_port, timeout=timeout, retries=retries, max_rows=1500, v3_config=v3_config
    )
    if not dest_rows:
        return []

    mask_rows = dict(snmp_client.bulk_walk(
        host, community=community, base_oid=OID_IP_ROUTE_MASK,
        port=eff_port, timeout=timeout, retries=retries, max_rows=1500, v3_config=v3_config
    ))
    nh_rows = dict(snmp_client.bulk_walk(
        host, community=community, base_oid=OID_IP_ROUTE_NEXTHOP,
        port=eff_port, timeout=timeout, retries=retries, max_rows=1500, v3_config=v3_config
    ))
    type_rows = dict(snmp_client.bulk_walk(
        host, community=community, base_oid=OID_IP_ROUTE_TYPE,
        port=eff_port, timeout=timeout, retries=retries, max_rows=1500, v3_config=v3_config
    ))
    if_rows = dict(snmp_client.bulk_walk(
        host, community=community, base_oid=OID_IP_ROUTE_IFINDEX,
        port=eff_port, timeout=timeout, retries=retries, max_rows=1500, v3_config=v3_config
    ))

    routes: List[Dict[str, Any]] = []
    for oid_s, dest_val in dest_rows:
        suffix = oid_s.replace(OID_IP_ROUTE_DEST + '.', '')
        dest_ip = str(dest_val or '').strip()
        if not dest_ip:
            continue
        r_type_raw = str(type_rows.get(f"{OID_IP_ROUTE_TYPE}.{suffix}", '') or '')
        route_type = 'direct' if r_type_raw == '3' else ('indirect' if r_type_raw == '4' else r_type_raw or 'other')
        if r_type_raw == '2':  # invalid
            continue
        if_idx = None
        try:
            if_idx = int(if_rows.get(f"{OID_IP_ROUTE_IFINDEX}.{suffix}"))
        except (TypeError, ValueError):
            pass
        routes.append({
            'dest': dest_ip,
            'mask': str(mask_rows.get(f"{OID_IP_ROUTE_MASK}.{suffix}", '') or '').strip(),
            'next_hop': str(nh_rows.get(f"{OID_IP_ROUTE_NEXTHOP}.{suffix}", '') or '').strip(),
            'route_type': route_type,
            'if_index': if_idx,
        })
    return routes
