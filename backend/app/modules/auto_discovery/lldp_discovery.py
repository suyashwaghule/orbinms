"""Standard IEEE 802.1AB LLDP-MIB Neighbor Discovery (with enterprise OLT fallback)."""

import logging
from typing import Any, Dict, List, Optional

from app.monitoring.v2.snmp_client import SNMPClient, SNMPv3Config, decode_telecom_string, resolve_snmp_target
from .discovery_utils import normalize_mac

logger = logging.getLogger('orbinms.auto_discovery.lldp')

# IEEE 802.1AB LLDP-MIB
OID_LLDP_LOC_CHASSIS_ID = '1.0.8802.1.1.2.1.3.2.0'
OID_LLDP_LOC_SYS_NAME = '1.0.8802.1.1.2.1.3.3.0'
OID_LLDP_LOC_PORT_ID = '1.0.8802.1.1.2.1.3.7.1.3'
OID_LLDP_LOC_PORT_DESC = '1.0.8802.1.1.2.1.3.7.1.4'

OID_LLDP_REM_CHASSIS_ID = '1.0.8802.1.1.2.1.4.1.1.5'
OID_LLDP_REM_PORT_ID = '1.0.8802.1.1.2.1.4.1.1.7'
OID_LLDP_REM_PORT_DESC = '1.0.8802.1.1.2.1.4.1.1.8'
OID_LLDP_REM_SYS_NAME = '1.0.8802.1.1.2.1.4.1.1.9'
OID_LLDP_REM_SYS_DESC = '1.0.8802.1.1.2.1.4.1.1.10'
OID_LLDP_REM_MAN_ADDR_IF = '1.0.8802.1.1.2.1.4.2.1.4'

# SyROtech / VSOL Enterprise LLDP fallback
OID_SYRO_LLDP_CHASSIS_ID = '1.3.6.1.4.1.37950.1.1.5.10.26.5.1.2'
OID_SYRO_LLDP_SYS_NAME = '1.3.6.1.4.1.37950.1.1.5.10.26.5.1.3'
OID_SYRO_LLDP_SYS_DESC = '1.3.6.1.4.1.37950.1.1.5.10.26.5.1.4'
OID_SYRO_LLDP_PORT_ID = '1.3.6.1.4.1.37950.1.1.5.10.26.5.1.5'


def _suffix_map(rows: List[Any], base_oid: str) -> Dict[str, Any]:
    prefix = base_oid + '.'
    out: Dict[str, Any] = {}
    for oid_s, val in rows or []:
        c = str(oid_s).lstrip('.')
        if c.startswith(prefix):
            out[c[len(prefix):]] = val
    return out


def discover_lldp_neighbors(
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
    Walk IEEE 802.1AB LLDP-MIB (plus SyROtech enterprise LLDP fallback).
    Returns:
      {
        'local_chassis_id': str,
        'local_sys_name': str,
        'neighbors': [ {protocol='LLDP', local_interface, local_port_num, remote_device_id_str,
                        remote_sys_name, remote_port_id, remote_port_desc, remote_mgmt_ip,
                        remote_mac, remote_platform, confidence=0.95, is_confirmed=True}, ... ]
      }
    """
    host, eff_port = resolve_snmp_target(ip_address, port=port, default_port=161)

    scalars = snmp_client.get_multiple(
        host, community=community,
        oids=[OID_LLDP_LOC_CHASSIS_ID, OID_LLDP_LOC_SYS_NAME],
        port=eff_port, timeout=timeout, retries=retries, v3_config=v3_config,
    )
    local_chassis = normalize_mac(scalars.get(OID_LLDP_LOC_CHASSIS_ID)) or str(scalars.get(OID_LLDP_LOC_CHASSIS_ID) or '')
    local_sys_name = decode_telecom_string(str(scalars.get(OID_LLDP_LOC_SYS_NAME) or '')) or ''

    loc_port_id_map = _suffix_map(
        snmp_client.bulk_walk(host, community=community, base_oid=OID_LLDP_LOC_PORT_ID, port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config),
        OID_LLDP_LOC_PORT_ID,
    )
    loc_port_desc_map = _suffix_map(
        snmp_client.bulk_walk(host, community=community, base_oid=OID_LLDP_LOC_PORT_DESC, port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config),
        OID_LLDP_LOC_PORT_DESC,
    )

    rem_sys_name_map = _suffix_map(
        snmp_client.bulk_walk(host, community=community, base_oid=OID_LLDP_REM_SYS_NAME, port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config),
        OID_LLDP_REM_SYS_NAME,
    )
    rem_chassis_map = _suffix_map(
        snmp_client.bulk_walk(host, community=community, base_oid=OID_LLDP_REM_CHASSIS_ID, port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config),
        OID_LLDP_REM_CHASSIS_ID,
    )
    rem_port_id_map = _suffix_map(
        snmp_client.bulk_walk(host, community=community, base_oid=OID_LLDP_REM_PORT_ID, port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config),
        OID_LLDP_REM_PORT_ID,
    )
    rem_port_desc_map = _suffix_map(
        snmp_client.bulk_walk(host, community=community, base_oid=OID_LLDP_REM_PORT_DESC, port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config),
        OID_LLDP_REM_PORT_DESC,
    )
    rem_sys_desc_map = _suffix_map(
        snmp_client.bulk_walk(host, community=community, base_oid=OID_LLDP_REM_SYS_DESC, port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config),
        OID_LLDP_REM_SYS_DESC,
    )

    # Parse management IPs indexed by (timeMark, localPortNum, remIndex, subtype=1, addrLen=4, a, b, c, d)
    mgmt_ip_by_rem_key: Dict[str, str] = {}
    man_rows = snmp_client.bulk_walk(
        host, community=community, base_oid=OID_LLDP_REM_MAN_ADDR_IF,
        port=eff_port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_config,
    )
    prefix_man = OID_LLDP_REM_MAN_ADDR_IF + '.'
    for oid_s, _ in man_rows or []:
        c = str(oid_s).lstrip('.')
        if not c.startswith(prefix_man):
            continue
        parts = c[len(prefix_man):].split('.')
        # Expected: [timeMark, localPortNum, remIndex, addrSubtype, addrLen, o1, o2, o3, o4]
        if len(parts) >= 9 and parts[3] == '1' and parts[4] == '4':
            rem_key = '.'.join(parts[:3])
            ip_cand = '.'.join(parts[5:9])
            if ip_cand not in ('0.0.0.0', '127.0.0.1'):
                mgmt_ip_by_rem_key.setdefault(rem_key, ip_cand)

    neighbors: List[Dict[str, Any]] = []
    all_keys = sorted(set(rem_sys_name_map.keys()) | set(rem_chassis_map.keys()))

    for suffix in all_keys:
        parts = suffix.split('.')
        loc_port_num = None
        if len(parts) >= 2 and parts[1].isdigit():
            loc_port_num = int(parts[1])

        loc_iface = ''
        if loc_port_num is not None:
            loc_iface = (
                decode_telecom_string(str(loc_port_id_map.get(str(loc_port_num)) or ''))
                or decode_telecom_string(str(loc_port_desc_map.get(str(loc_port_num)) or ''))
                or ((interfaces_by_index or {}).get(loc_port_num, {}).get('if_name') or '')
                or f"Port-{loc_port_num}"
            )

        raw_chassis = rem_chassis_map.get(suffix)
        rem_mac = normalize_mac(raw_chassis)
        rem_sys_name = decode_telecom_string(str(rem_sys_name_map.get(suffix) or '')) or ''
        rem_port_id = decode_telecom_string(str(rem_port_id_map.get(suffix) or '')) or ''
        rem_port_desc = decode_telecom_string(str(rem_port_desc_map.get(suffix) or '')) or ''
        rem_platform = decode_telecom_string(str(rem_sys_desc_map.get(suffix) or '')) or ''
        rem_ip = mgmt_ip_by_rem_key.get(suffix, '')

        if not (rem_sys_name or rem_mac or rem_ip):
            continue

        neighbors.append({
            'protocol': 'LLDP',
            'local_interface': loc_iface[:100],
            'local_port_num': loc_port_num,
            'remote_device_id_str': (rem_mac or str(raw_chassis or rem_sys_name))[:160],
            'remote_sys_name': rem_sys_name[:160],
            'remote_port_id': rem_port_id[:120],
            'remote_port_desc': (rem_port_desc or rem_port_id)[:160],
            'remote_mgmt_ip': rem_ip[:64],
            'remote_mac': rem_mac[:64],
            'remote_platform': rem_platform[:160],
            'remote_capabilities': '',
            'confidence': 0.95,
            'is_confirmed': True,
        })

    # Fallback: SyROtech enterprise LLDP table if standard IEEE LLDP returned empty
    if not neighbors:
        syro_names = _suffix_map(
            snmp_client.bulk_walk(host, community=community, base_oid=OID_SYRO_LLDP_SYS_NAME, port=eff_port, timeout=timeout, retries=retries, max_rows=256, v3_config=v3_config),
            OID_SYRO_LLDP_SYS_NAME,
        )
        if syro_names:
            syro_ch = _suffix_map(snmp_client.bulk_walk(host, community=community, base_oid=OID_SYRO_LLDP_CHASSIS_ID, port=eff_port, timeout=timeout, retries=retries, max_rows=256, v3_config=v3_config), OID_SYRO_LLDP_CHASSIS_ID)
            syro_port = _suffix_map(snmp_client.bulk_walk(host, community=community, base_oid=OID_SYRO_LLDP_PORT_ID, port=eff_port, timeout=timeout, retries=retries, max_rows=256, v3_config=v3_config), OID_SYRO_LLDP_PORT_ID)
            syro_desc = _suffix_map(snmp_client.bulk_walk(host, community=community, base_oid=OID_SYRO_LLDP_SYS_DESC, port=eff_port, timeout=timeout, retries=retries, max_rows=256, v3_config=v3_config), OID_SYRO_LLDP_SYS_DESC)
            for idx, rname in syro_names.items():
                rem_name = decode_telecom_string(str(rname or '')) or ''
                rem_mac = normalize_mac(syro_ch.get(idx))
                if not (rem_name or rem_mac):
                    continue
                loc_p = int(idx.split('.')[0]) if idx.split('.')[0].isdigit() else None
                neighbors.append({
                    'protocol': 'LLDP',
                    'local_interface': f"Port-{loc_p}" if loc_p else idx,
                    'local_port_num': loc_p,
                    'remote_device_id_str': (rem_mac or rem_name)[:160],
                    'remote_sys_name': rem_name[:160],
                    'remote_port_id': str(syro_port.get(idx) or '')[:120],
                    'remote_port_desc': str(syro_port.get(idx) or '')[:160],
                    'remote_mgmt_ip': '',
                    'remote_mac': rem_mac[:64],
                    'remote_platform': decode_telecom_string(str(syro_desc.get(idx) or ''))[:160],
                    'remote_capabilities': '',
                    'confidence': 0.92,
                    'is_confirmed': True,
                })

    return {
        'local_chassis_id': local_chassis,
        'local_sys_name': local_sys_name,
        'neighbors': neighbors,
    }
