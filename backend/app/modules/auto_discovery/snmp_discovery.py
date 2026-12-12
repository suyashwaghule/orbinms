"""SNMPv2c and SNMPv3 Device, Interface (IF-MIB), and IP Address (IP-MIB) Discovery Engine."""

import logging
from typing import Any, Dict, List, Optional, Tuple

from app.monitoring.v2.snmp_client import (
    SNMPClient,
    SNMPv3Config,
    decode_telecom_string,
    resolve_snmp_target,
)
from .discovery_utils import normalize_mac, redact_secrets
from .models import DiscoveryCredential

logger = logging.getLogger('orbinms.auto_discovery.snmp')

# Standard MIB-II System Scalars
OID_SYS_DESCR = '1.3.6.1.2.1.1.1.0'
OID_SYS_OBJECT_ID = '1.3.6.1.2.1.1.2.0'
OID_SYS_UPTIME = '1.3.6.1.2.1.1.3.0'
OID_SYS_CONTACT = '1.3.6.1.2.1.1.4.0'
OID_SYS_NAME = '1.3.6.1.2.1.1.5.0'
OID_SYS_LOCATION = '1.3.6.1.2.1.1.6.0'
OID_SYS_SERVICES = '1.3.6.1.2.1.1.7.0'
OID_SYROTECH_SYS = '1.3.6.1.4.1.37950.1.1.5.10.12.5.11.0'

# IF-MIB Tables
OID_IF_DESCR = '1.3.6.1.2.1.2.2.1.2'
OID_IF_TYPE = '1.3.6.1.2.1.2.2.1.3'
OID_IF_SPEED = '1.3.6.1.2.1.2.2.1.5'
OID_IF_PHYS_ADDR = '1.3.6.1.2.1.2.2.1.6'
OID_IF_ADMIN_STATUS = '1.3.6.1.2.1.2.2.1.7'
OID_IF_OPER_STATUS = '1.3.6.1.2.1.2.2.1.8'
OID_IF_NAME = '1.3.6.1.2.1.31.1.1.1.1'
OID_IF_HIGH_SPEED = '1.3.6.1.2.1.31.1.1.1.15'
OID_IF_ALIAS = '1.3.6.1.2.1.31.1.1.1.18'

# IP-MIB Address & Forwarding check
OID_IP_FORWARDING = '1.3.6.1.2.1.4.1.0'
OID_IP_AD_ENT_IFINDEX = '1.3.6.1.2.1.4.20.1.2'
OID_IP_AD_ENT_NETMASK = '1.3.6.1.2.1.4.20.1.3'

_STATUS_MAP = {
    '1': 'up',
    '2': 'down',
    '3': 'testing',
    '4': 'unknown',
    '5': 'dormant',
    '6': 'notPresent',
    '7': 'lowerLayerDown',
}


def credential_to_snmp_params(cred: Optional[DiscoveryCredential], fallback_community: Optional[str] = None) -> Dict[str, Any]:
    """Convert DiscoveryCredential ORM row into safe runtime SNMP parameters + secret list for redaction."""
    if cred is None:
        comm = fallback_community or 'public'
        return {
            'credential_id': None,
            'snmp_version': 'v2c',
            'port': 161,
            'community': comm,
            'v3_config': None,
            'secrets': [comm],
        }

    ver = (cred.snmp_version or 'v2c').lower()
    if ver == 'v3':
        auth_pw = cred.v3_auth_password
        priv_pw = cred.v3_priv_password
        cfg = SNMPv3Config(
            username=cred.v3_username or '',
            auth_key=auth_pw,
            auth_protocol=cred.v3_auth_proto or 'SHA256',
            priv_key=priv_pw,
            priv_protocol=cred.v3_priv_proto or 'AES128',
            security_level=cred.v3_sec_level or 'authPriv',
            context_name=cred.v3_context_name or '',
        )
        return {
            'credential_id': cred.id,
            'snmp_version': 'v3',
            'port': int(cred.snmp_port or 161),
            'community': None,
            'v3_config': cfg,
            'secrets': [s for s in (auth_pw, priv_pw) if s],
        }

    comm = cred.community or fallback_community or 'public'
    return {
        'credential_id': cred.id,
        'snmp_version': 'v2c',
        'port': int(cred.snmp_port or 161),
        'community': comm,
        'v3_config': None,
        'secrets': [comm],
    }


def _parse_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    try:
        return int(str(val).strip())
    except (TypeError, ValueError):
        return None


def _parse_uptime_seconds(raw: Any) -> Optional[int]:
    val = _parse_int(raw)
    if val is None:
        return None
    # RFC 1213 sysUpTime is in hundredths of a second (centiseconds)
    return max(0, val // 100)


def probe_and_collect_snmp_device(
    snmp_client: SNMPClient,
    ip_address: str,
    credential_profiles: List[Dict[str, Any]],
    timeout: float = 2.0,
    retries: int = 1,
    collect_interfaces: bool = True,
) -> Dict[str, Any]:
    """
    Attempt SNMP discovery against candidate credential profiles in priority order,
    then retrieve MIB-II scalars and IF-MIB/IP-MIB interface tables.
    Never logs credentials.
    """
    host, _ = resolve_snmp_target(ip_address, default_port=161)
    scalar_oids = [
        OID_SYS_DESCR,
        OID_SYS_OBJECT_ID,
        OID_SYS_UPTIME,
        OID_SYS_CONTACT,
        OID_SYS_NAME,
        OID_SYS_LOCATION,
        OID_SYS_SERVICES,
        OID_IP_FORWARDING,
    ]

    matched_profile = None
    scalars: Dict[str, Any] = {}
    latency_ms = 0.0
    last_error = ''
    probe_oids = (OID_SYS_OBJECT_ID, OID_SYS_DESCR, OID_SYS_UPTIME, OID_SYROTECH_SYS)

    for prof in credential_profiles:
        port = int(prof.get('port') or 161)
        comm = prof.get('community')
        v3_cfg = prof.get('v3_config')
        secrets = prof.get('secrets') or []
        try:
            ok = False
            lat = 0.0
            for probe_oid in probe_oids:
                ok, _, _oid_val, lat = snmp_client.get_single(
                    host, community=comm, oid=probe_oid,
                    port=port, timeout=timeout, retries=retries, v3_config=v3_cfg
                )
                if ok:
                    break
                err_txt = getattr(snmp_client, 'last_error', '') or ''
                if err_txt:
                    last_error = redact_secrets(err_txt, secrets)
            if ok:
                matched_profile = prof
                latency_ms = lat or 0.0
                scalars = snmp_client.get_multiple(
                    host, community=comm, oids=scalar_oids,
                    port=port, timeout=timeout, retries=retries, v3_config=v3_cfg
                ) or {}
                if not scalars:
                    # Fallback for embedded SNMP agents (e.g. SyROtech/V-SOL) that reject multi-OID batch if one scalar is absent
                    for f_oid in (OID_SYS_DESCR, OID_SYS_OBJECT_ID, OID_SYS_NAME, OID_SYS_UPTIME, OID_SYS_LOCATION):
                        f_ok, _, f_val, _ = snmp_client.get_single(
                            host, community=comm, oid=f_oid,
                            port=port, timeout=timeout, retries=retries, v3_config=v3_cfg
                        )
                        if f_ok and f_val is not None:
                            scalars[f_oid] = f_val
                break
        except Exception as exc:
            last_error = redact_secrets(str(exc), secrets)
            logger.debug(f"SNMP probe failed on {host}: {last_error}")

    if not matched_profile:
        return {
            'snmp_ok': False,
            'snmp_status': 'UNREACHABLE',
            'snmp_error': last_error or f"No SNMP response on {host} across {len(credential_profiles)} profile(s)",
            'interfaces': [],
            'mac_addresses': [],
        }

    port = int(matched_profile.get('port') or 161)
    comm = matched_profile.get('community')
    v3_cfg = matched_profile.get('v3_config')

    sys_descr = decode_telecom_string(str(scalars.get(OID_SYS_DESCR) or '')) or ''
    sys_oid = str(scalars.get(OID_SYS_OBJECT_ID) or '').strip().lstrip('.')
    sys_name = decode_telecom_string(str(scalars.get(OID_SYS_NAME) or '')) or ''
    sys_loc = decode_telecom_string(str(scalars.get(OID_SYS_LOCATION) or '')) or ''
    sys_contact = decode_telecom_string(str(scalars.get(OID_SYS_CONTACT) or '')) or ''
    uptime_sec = _parse_uptime_seconds(scalars.get(OID_SYS_UPTIME))
    sys_services = _parse_int(scalars.get(OID_SYS_SERVICES))
    has_ip_fwd = _parse_int(scalars.get(OID_IP_FORWARDING)) == 1

    interfaces: List[Dict[str, Any]] = []
    mac_set: List[str] = []

    if collect_interfaces:
        descr_map = _walk_idx_map(snmp_client, host, OID_IF_DESCR, comm, port, timeout, retries, v3_cfg)
        if_name_map = _walk_idx_map(snmp_client, host, OID_IF_NAME, comm, port, timeout, retries, v3_cfg)
        if_alias_map = _walk_idx_map(snmp_client, host, OID_IF_ALIAS, comm, port, timeout, retries, v3_cfg)
        if_type_map = _walk_idx_map(snmp_client, host, OID_IF_TYPE, comm, port, timeout, retries, v3_cfg)
        if_speed_map = _walk_idx_map(snmp_client, host, OID_IF_SPEED, comm, port, timeout, retries, v3_cfg)
        if_hspeed_map = _walk_idx_map(snmp_client, host, OID_IF_HIGH_SPEED, comm, port, timeout, retries, v3_cfg)
        if_mac_map = _walk_idx_map(snmp_client, host, OID_IF_PHYS_ADDR, comm, port, timeout, retries, v3_cfg)
        if_admin_map = _walk_idx_map(snmp_client, host, OID_IF_ADMIN_STATUS, comm, port, timeout, retries, v3_cfg)
        if_oper_map = _walk_idx_map(snmp_client, host, OID_IF_OPER_STATUS, comm, port, timeout, retries, v3_cfg)

        # IP-MIB address -> ifIndex & mask
        ip_by_if: Dict[int, Tuple[str, str]] = {}
        try:
            ip_idx_rows = snmp_client.bulk_walk(host, community=comm, base_oid=OID_IP_AD_ENT_IFINDEX, port=port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_cfg)
            ip_mask_rows = dict(snmp_client.bulk_walk(host, community=comm, base_oid=OID_IP_AD_ENT_NETMASK, port=port, timeout=timeout, retries=retries, max_rows=512, v3_config=v3_cfg))
            for oid_s, idx_v in ip_idx_rows:
                addr = oid_s.replace(OID_IP_AD_ENT_IFINDEX + '.', '')
                if_idx = _parse_int(idx_v)
                mask = str(ip_mask_rows.get(f"{OID_IP_AD_ENT_NETMASK}.{addr}", '') or '')
                if if_idx and addr and if_idx not in ip_by_if:
                    ip_by_if[if_idx] = (addr, mask)
        except Exception:
            pass

        all_indices = sorted(set(descr_map.keys()) | set(if_name_map.keys()))
        for idx in all_indices[:512]:
            mac = normalize_mac(if_mac_map.get(idx))
            if mac and mac not in mac_set:
                mac_set.append(mac)
            hs_mbps = _parse_int(if_hspeed_map.get(idx)) or 0
            raw_bps = _parse_int(if_speed_map.get(idx)) or 0
            speed_bps = hs_mbps * 1_000_000 if hs_mbps > 0 else raw_bps
            ip_addr, mask = ip_by_if.get(idx, ('', ''))
            admin_s = _STATUS_MAP.get(str(if_admin_map.get(idx) or ''), 'unknown')
            oper_s = _STATUS_MAP.get(str(if_oper_map.get(idx) or ''), 'unknown')
            interfaces.append({
                'if_index': idx,
                'if_name': str(if_name_map.get(idx) or descr_map.get(idx) or f'if-{idx}')[:100],
                'if_descr': str(descr_map.get(idx) or '')[:160],
                'if_alias': str(if_alias_map.get(idx) or '')[:200],
                'mac_address': mac,
                'ip_address': ip_addr,
                'subnet_mask': mask,
                'admin_status': admin_s,
                'oper_status': oper_s,
                'speed_bps': speed_bps,
                'if_type': _parse_int(if_type_map.get(idx)),
            })

    return {
        'snmp_ok': True,
        'snmp_status': 'RESPONSIVE',
        'snmp_version': matched_profile.get('snmp_version') or 'v2c',
        'credential_id': matched_profile.get('credential_id'),
        'matched_profile': matched_profile,
        'latency_ms': latency_ms,
        'sys_descr': sys_descr,
        'sys_object_id': sys_oid,
        'sys_name': sys_name,
        'sys_location': sys_loc,
        'sys_contact': sys_contact,
        'uptime_seconds': uptime_sec,
        'sys_services': sys_services,
        'has_ip_forwarding': has_ip_fwd,
        'interfaces': interfaces,
        'mac_addresses': mac_set,
    }


def _walk_idx_map(
    snmp_client: SNMPClient,
    host: str,
    base_oid: str,
    community: Optional[str],
    port: int,
    timeout: float,
    retries: int,
    v3_config: Optional[SNMPv3Config],
) -> Dict[int, Any]:
    """Walk an IF-MIB column keyed by single integer ifIndex."""
    out: Dict[int, Any] = {}
    try:
        rows = snmp_client.bulk_walk(
            host, community=community, base_oid=base_oid,
            port=port, timeout=timeout, retries=retries, max_rows=1024, v3_config=v3_config
        )
        prefix = base_oid + '.'
        for oid_s, val in rows:
            if not oid_s.startswith(prefix):
                continue
            suffix = oid_s[len(prefix):]
            if suffix.isdigit():
                out[int(suffix)] = val
    except Exception:
        pass
    return out
