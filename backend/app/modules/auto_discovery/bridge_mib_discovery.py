"""BRIDGE-MIB & Q-BRIDGE-MIB Switch Forwarding Database (FDB) & VLAN Discovery."""

import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional

from app.monitoring.v2.snmp_client import SNMPClient, SNMPv3Config, resolve_snmp_target
from .discovery_utils import normalize_mac

logger = logging.getLogger('orbinms.auto_discovery.bridge_mib')

# RFC 4188 BRIDGE-MIB
OID_DOT1D_BASE_BRIDGE_ADDR = '1.3.6.1.2.1.17.1.1.0'
OID_DOT1D_BASE_PORT_IFINDEX = '1.3.6.1.2.1.17.1.4.1.2'
OID_DOT1D_TP_FDB_ADDRESS = '1.3.6.1.2.1.17.4.3.1.1'
OID_DOT1D_TP_FDB_PORT = '1.3.6.1.2.1.17.4.3.1.2'
OID_DOT1D_TP_FDB_STATUS = '1.3.6.1.2.1.17.4.3.1.3'

# RFC 4363 Q-BRIDGE-MIB (VLAN-aware FDB)
OID_DOT1Q_TP_FDB_PORT = '1.3.6.1.2.1.17.7.1.2.2.1.2'


def _mac_from_oid_octets(parts: List[str]) -> str:
    if len(parts) < 6:
        return ''
    try:
        vals = [int(p) for p in parts[-6:]]
        if any(v < 0 or v > 255 for v in vals):
            return ''
        return ':'.join(f'{v:02X}' for v in vals)
    except ValueError:
        return ''


def discover_bridge_fdb(
    snmp_client: SNMPClient,
    ip_address: str,
    community: Optional[str] = None,
    port: int = 161,
    timeout: float = 2.5,
    retries: int = 1,
    v3_config: Optional[SNMPv3Config] = None,
    interfaces_by_index: Optional[Dict[int, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Walk BRIDGE-MIB and Q-BRIDGE-MIB forwarding tables to extract:
    - bridge base MAC
    - bridge port -> ifIndex -> interface name mapping
    - MAC-to-port and VLAN memberships
    """
    host, eff_port = resolve_snmp_target(ip_address, port=port, default_port=161)

    _, _, raw_bridge_mac, _ = snmp_client.get_single(
        host, community=community, oid=OID_DOT1D_BASE_BRIDGE_ADDR,
        port=eff_port, timeout=timeout, retries=retries, v3_config=v3_config,
    )
    bridge_mac = normalize_mac(raw_bridge_mac)

    port_if_rows = snmp_client.bulk_walk(
        host, community=community, base_oid=OID_DOT1D_BASE_PORT_IFINDEX,
        port=eff_port, timeout=timeout, retries=retries, max_rows=1024, v3_config=v3_config,
    )
    bridge_port_to_ifindex: Dict[int, int] = {}
    prefix_p = OID_DOT1D_BASE_PORT_IFINDEX + '.'
    for oid_s, val in port_if_rows or []:
        c = str(oid_s).lstrip('.')
        if c.startswith(prefix_p):
            bp = c[len(prefix_p):]
            if bp.isdigit():
                try:
                    bridge_port_to_ifindex[int(bp)] = int(val)
                except (TypeError, ValueError):
                    pass

    # Q-BRIDGE-MIB first (carries VLAN ID + MAC -> bridge port)
    q_rows = snmp_client.bulk_walk(
        host, community=community, base_oid=OID_DOT1Q_TP_FDB_PORT,
        port=eff_port, timeout=timeout, retries=retries, max_rows=2000, v3_config=v3_config,
    )
    entries: List[Dict[str, Any]] = []
    seen_mac_port = set()

    if q_rows:
        prefix_q = OID_DOT1Q_TP_FDB_PORT + '.'
        for oid_s, bp_val in q_rows:
            c = str(oid_s).lstrip('.')
            if not c.startswith(prefix_q):
                continue
            parts = c[len(prefix_q):].split('.')
            if len(parts) < 7 or not parts[0].isdigit():
                continue
            vlan_id = int(parts[0])
            mac = normalize_mac(_mac_from_oid_octets(parts[1:7]))
            try:
                bp = int(bp_val)
            except (TypeError, ValueError):
                continue
            if not mac or bp <= 0:
                continue
            key = (mac, bp, vlan_id)
            if key in seen_mac_port:
                continue
            seen_mac_port.add(key)
            if_idx = bridge_port_to_ifindex.get(bp)
            if_name = (interfaces_by_index or {}).get(if_idx, {}).get('if_name') if if_idx else None
            entries.append({
                'mac_address': mac,
                'bridge_port': bp,
                'if_index': if_idx,
                'local_interface': if_name or (f"ifIndex/{if_idx}" if if_idx else f"BridgePort-{bp}"),
                'vlan_id': vlan_id,
            })

    # Fallback/supplement from standard dot1dTpFdbPort
    if not entries:
        d_rows = snmp_client.bulk_walk(
            host, community=community, base_oid=OID_DOT1D_TP_FDB_PORT,
            port=eff_port, timeout=timeout, retries=retries, max_rows=2000, v3_config=v3_config,
        )
        prefix_d = OID_DOT1D_TP_FDB_PORT + '.'
        for oid_s, bp_val in d_rows or []:
            c = str(oid_s).lstrip('.')
            if not c.startswith(prefix_d):
                continue
            parts = c[len(prefix_d):].split('.')
            mac = normalize_mac(_mac_from_oid_octets(parts))
            try:
                bp = int(bp_val)
            except (TypeError, ValueError):
                continue
            if not mac or bp <= 0:
                continue
            key = (mac, bp, None)
            if key in seen_mac_port:
                continue
            seen_mac_port.add(key)
            if_idx = bridge_port_to_ifindex.get(bp)
            if_name = (interfaces_by_index or {}).get(if_idx, {}).get('if_name') if if_idx else None
            entries.append({
                'mac_address': mac,
                'bridge_port': bp,
                'if_index': if_idx,
                'local_interface': if_name or (f"ifIndex/{if_idx}" if if_idx else f"BridgePort-{bp}"),
                'vlan_id': None,
            })

    # Count MACs per port so downstream correlation can distinguish dedicated access ports from shared uplinks
    macs_per_port: Dict[int, int] = defaultdict(int)
    for e in entries:
        macs_per_port[e['bridge_port']] += 1

    neighbor_rows: List[Dict[str, Any]] = []
    for e in entries:
        cnt = macs_per_port[e['bridge_port']]
        # Single-MAC (<=2 MACs) on port gives higher physical port attachment confidence than dense trunks
        conf = 0.80 if cnt <= 2 else 0.55
        neighbor_rows.append({
            'protocol': 'BRIDGE_MIB',
            'local_interface': e['local_interface'][:100],
            'local_port_num': e['if_index'] or e['bridge_port'],
            'remote_device_id_str': e['mac_address'],
            'remote_sys_name': '',
            'remote_port_id': '',
            'remote_port_desc': '',
            'remote_mgmt_ip': '',
            'remote_mac': e['mac_address'],
            'remote_platform': '',
            'remote_capabilities': f"macs_on_port={cnt}",
            'vlan_id': e['vlan_id'],
            'confidence': conf,
            'is_confirmed': cnt <= 2,
        })

    return {
        'has_bridge_mib': bool(bridge_mac or bridge_port_to_ifindex or entries),
        'bridge_mac': bridge_mac,
        'port_to_ifindex': bridge_port_to_ifindex,
        'fdb_entries': entries,
        'neighbors': neighbor_rows,
    }
