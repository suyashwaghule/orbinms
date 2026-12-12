"""Cisco Discovery Protocol (CISCO-CDP-MIB) Neighbor Discovery."""

import logging
import re
from typing import Any, Dict, List, Optional

from app.monitoring.v2.snmp_client import SNMPClient, SNMPv3Config, decode_telecom_string, resolve_snmp_target

logger = logging.getLogger('orbinms.auto_discovery.cdp')

OID_CDP_CACHE_ADDRESS = '1.3.6.1.4.1.9.9.23.1.2.1.1.4'
OID_CDP_CACHE_DEVICE_ID = '1.3.6.1.4.1.9.9.23.1.2.1.1.6'
OID_CDP_CACHE_DEVICE_PORT = '1.3.6.1.4.1.9.9.23.1.2.1.1.7'
OID_CDP_CACHE_PLATFORM = '1.3.6.1.4.1.9.9.23.1.2.1.1.8'
OID_CDP_CACHE_CAPABILITIES = '1.3.6.1.4.1.9.9.23.1.2.1.1.9'

_CDP_CAP_FLAGS = (
    (0x01, 'Router'),
    (0x02, 'Transparent Bridge'),
    (0x04, 'Source Route Bridge'),
    (0x08, 'Switch'),
    (0x10, 'Host'),
    (0x20, 'IGMP'),
    (0x40, 'Repeater'),
)


def _decode_cdp_ip(raw_val: Any) -> str:
    """Decode CISCO-CDP-MIB cdpCacheAddress (hex 4-byte IP or dotted IPv4 string)."""
    if not raw_val:
        return ''
    s = str(raw_val).strip()
    if re.match(r'^\d{1,3}(\.\d{1,3}){3}$', s):
        return s
    hex_clean = re.sub(r'[^0-9A-Fa-f]', '', s)
    if len(hex_clean) == 8:
        try:
            octets = [str(int(hex_clean[i:i + 2], 16)) for i in range(0, 8, 2)]
            ip_s = '.'.join(octets)
            if ip_s not in ('0.0.0.0', '255.255.255.255'):
                return ip_s
        except ValueError:
            pass
    return ''


def _decode_cdp_capabilities(raw_val: Any) -> str:
    if raw_val is None:
        return ''
    try:
        if isinstance(raw_val, int):
            bits = raw_val
        else:
            s = str(raw_val).strip()
            hex_clean = re.sub(r'[^0-9A-Fa-f]', '', s)
            bits = int(hex_clean, 16) if hex_clean else 0
        caps = [name for mask, name in _CDP_CAP_FLAGS if bits & mask]
        return ', '.join(caps)
    except Exception:
        return ''


def discover_cdp_neighbors(
    snmp_client: SNMPClient,
    ip_address: str,
    community: Optional[str] = None,
    port: int = 161,
    timeout: float = 2.5,
    retries: int = 1,
    v3_config: Optional[SNMPv3Config] = None,
    interfaces_by_index: Optional[Dict[int, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Walk CISCO-CDP-MIB cache table and return confirmed neighbor entries with
    DeviceID, management IP, local interface, remote port, platform, and capabilities.
    """
    host, eff_port = resolve_snmp_target(ip_address, port=port, default_port=161)

    dev_id_rows = snmp_client.bulk_walk(
        host, community=community, base_oid=OID_CDP_CACHE_DEVICE_ID,
        port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config,
    )
    if not dev_id_rows:
        return []

    def _by_suffix(base_oid: str) -> Dict[str, Any]:
        rows = snmp_client.bulk_walk(
            host, community=community, base_oid=base_oid,
            port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config,
        )
        prefix = base_oid + '.'
        return {str(o).lstrip('.')[len(prefix):]: v for o, v in (rows or []) if str(o).lstrip('.').startswith(prefix)}

    addr_map = _by_suffix(OID_CDP_CACHE_ADDRESS)
    port_map = _by_suffix(OID_CDP_CACHE_DEVICE_PORT)
    plat_map = _by_suffix(OID_CDP_CACHE_PLATFORM)
    cap_map = _by_suffix(OID_CDP_CACHE_CAPABILITIES)

    neighbors: List[Dict[str, Any]] = []
    prefix_id = OID_CDP_CACHE_DEVICE_ID + '.'
    for oid_s, raw_id in dev_id_rows:
        c = str(oid_s).lstrip('.')
        if not c.startswith(prefix_id):
            continue
        suffix = c[len(prefix_id):]
        dev_id = decode_telecom_string(str(raw_id or '')) or ''
        if not dev_id:
            continue

        parts = suffix.split('.')
        loc_if_idx = int(parts[0]) if parts and parts[0].isdigit() else None
        loc_iface = ''
        if loc_if_idx is not None:
            loc_iface = (interfaces_by_index or {}).get(loc_if_idx, {}).get('if_name') or f"ifIndex/{loc_if_idx}"

        rem_port = decode_telecom_string(str(port_map.get(suffix) or '')) or ''
        rem_ip = _decode_cdp_ip(addr_map.get(suffix))
        rem_platform = decode_telecom_string(str(plat_map.get(suffix) or '')) or ''
        rem_caps = _decode_cdp_capabilities(cap_map.get(suffix))

        # Normalize domain suffixes common in CDP (e.g., switch01.corp.local -> switch01)
        clean_sys = dev_id.split('(')[0].strip()

        neighbors.append({
            'protocol': 'CDP',
            'local_interface': loc_iface[:100],
            'local_port_num': loc_if_idx,
            'remote_device_id_str': dev_id[:160],
            'remote_sys_name': clean_sys[:160],
            'remote_port_id': rem_port[:120],
            'remote_port_desc': rem_port[:160],
            'remote_mgmt_ip': rem_ip[:64],
            'remote_mac': '',
            'remote_platform': rem_platform[:160],
            'remote_capabilities': rem_caps[:160],
            'confidence': 0.92,
            'is_confirmed': True,
        })

    return neighbors
