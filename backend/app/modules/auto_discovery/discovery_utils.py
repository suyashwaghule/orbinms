"""Utility functions for target expansion, scope security, MAC OUI hints, and secret redaction."""

import ipaddress
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app import db

# Supplementary MAC OUI database (first 3 octets XX:XX:XX -> vendor).
# Policy: OUI alone MUST NEVER be used to assert device vendor/type without corroborating SNMP/service evidence.
MAC_OUI_VENDOR_MAP: Dict[str, str] = {
    # Huawei
    '00:E0:FC': 'Huawei', '00:25:9E': 'Huawei', '28:6E:D4': 'Huawei', '48:46:FB': 'Huawei',
    '70:72:3C': 'Huawei', '80:38:BC': 'Huawei', 'AC:E2:15': 'Huawei', 'D4:6A:A8': 'Huawei',
    # ZTE
    '00:19:C6': 'ZTE', '00:22:93': 'ZTE', '2C:95:7F': 'ZTE', '6C:8B:2F': 'ZTE', 'D0:15:4A': 'ZTE',
    # FiberHome
    '00:0A:C2': 'FiberHome', '00:1C:1D': 'FiberHome', '20:08:ED': 'FiberHome', '54:89:98': 'FiberHome',
    # VSOL / SyROtech / Guangzhou V-SOL
    'E0:67:B3': 'VSOL', 'B4:6D:83': 'VSOL', '70:A5:6A': 'VSOL', '00:1E:42': 'SyROtech',
    # MikroTik
    '00:0C:42': 'MikroTik', '4C:5E:0C': 'MikroTik', '64:D1:54': 'MikroTik', '74:4D:28': 'MikroTik',
    'B8:69:F4': 'MikroTik', 'C4:AD:34': 'MikroTik', 'D4:01:C3': 'MikroTik', 'DC:2C:6E': 'MikroTik',
    'E4:8D:8C': 'MikroTik', '48:A9:8A': 'MikroTik',
    # Cisco
    '00:00:0C': 'Cisco', '00:1A:A1': 'Cisco', '00:1B:D5': 'Cisco', '00:23:04': 'Cisco',
    '3C:08:F6': 'Cisco', '58:AC:78': 'Cisco', '6C:9C:ED': 'Cisco', 'F4:CF:E2': 'Cisco',
    # TP-Link
    '14:CC:20': 'TP-Link', '50:C7:BF': 'TP-Link', '54:AF:97': 'TP-Link', '60:E3:27': 'TP-Link',
    '98:DA:C4': 'TP-Link', 'B0:95:75': 'TP-Link', 'C0:06:C3': 'TP-Link', 'E8:94:F6': 'TP-Link',
    # Ubiquiti
    '00:15:6D': 'Ubiquiti', '00:27:22': 'Ubiquiti', '04:18:D6': 'Ubiquiti', '18:E8:29': 'Ubiquiti',
    '24:5A:4C': 'Ubiquiti', '44:D9:E7': 'Ubiquiti', '68:72:51': 'Ubiquiti', '74:83:C2': 'Ubiquiti',
    '80:2A:A8': 'Ubiquiti', 'B4:FB:E4': 'Ubiquiti', 'F0:9F:C2': 'Ubiquiti', 'FC:EC:DA': 'Ubiquiti',
    # Juniper
    '00:05:85': 'Juniper', '00:10:DB': 'Juniper', '28:8A:1C': 'Juniper', '3C:61:04': 'Juniper',
    '54:E0:32': 'Juniper', '84:18:88': 'Juniper', 'F8:C0:01': 'Juniper',
    # Nokia / Alcatel-Lucent
    '00:08:9B': 'Nokia', '00:1E:30': 'Nokia', '00:D0:95': 'Nokia', '34:EA:34': 'Nokia',
    '5C:45:27': 'Nokia', '90:20:3A': 'Nokia',
}

CGNAT_NET = ipaddress.ip_network('100.64.0.0/10')


def normalize_mac(raw: Optional[str]) -> str:
    """Normalize any MAC representation (0011.2233.4455, 00-11-22-..., hex) to AA:BB:CC:DD:EE:FF."""
    if not raw:
        return ''
    s = str(raw).strip()
    if s.lower().startswith('0x'):
        s = s[2:]
    hex_chars = re.sub(r'[^0-9A-Fa-f]', '', s)
    if len(hex_chars) != 12:
        return ''
    if hex_chars == '000000000000' or hex_chars.upper() == 'FFFFFFFFFFFF':
        return ''
    upper = hex_chars.upper()
    return ':'.join(upper[i:i + 2] for i in range(0, 12, 2))


def lookup_mac_oui(mac_str: Optional[str]) -> Optional[str]:
    """Return supplementary vendor hint for a MAC address OUI, or None."""
    norm = normalize_mac(mac_str)
    if not norm:
        return None
    return MAC_OUI_VENDOR_MAP.get(norm[:8])


def redact_secrets(message: str, secrets: Iterable[Optional[str]]) -> str:
    """Scrub SNMP communities and SNMPv3 auth/priv passwords from log strings and errors."""
    out = str(message or '')
    for sec in secrets or ():
        if sec and len(str(sec)) >= 2:
            out = out.replace(str(sec), '***')
    return out


def is_internal_or_loopback_ip(ip_obj: ipaddress.IPv4Address) -> bool:
    """Return True if IP belongs to RFC1918, CGNAT 100.64/10, or loopback."""
    return bool(ip_obj.is_private or ip_obj.is_loopback or ip_obj in CGNAT_NET)


def parse_target_specifications(targets: Any, max_total_hosts: int = 4096) -> Tuple[List[str], List[str]]:
    """
    Parse single IPs, CIDR ranges, and start-end IP ranges into:
    (expanded_ip_list, normalized_target_tokens).
    Rejects multicast, unspecified, link-local-only garbage, and ranges exceeding max_total_hosts.
    """
    if isinstance(targets, str):
        raw_tokens = [t.strip() for t in re.split(r'[\s,;]+', targets) if t.strip()]
    elif isinstance(targets, (list, tuple, set)):
        raw_tokens = []
        for item in targets:
            for t in re.split(r'[\s,;]+', str(item or '')):
                if t.strip():
                    raw_tokens.append(t.strip())
    else:
        raise ValueError("targets must be a string or list of IP/CIDR/range entries")

    if not raw_tokens:
        raise ValueError("At least one target IP, range, or CIDR subnet is required")

    expanded: List[str] = []
    seen_ips = set()
    normalized_tokens: List[str] = []

    def _append_ip(ip_addr: ipaddress.IPv4Address):
        if ip_addr.is_multicast or ip_addr.is_unspecified:
            raise ValueError(f"Unsupported non-unicast IP address: {ip_addr}")
        s = str(ip_addr)
        if s not in seen_ips:
            if len(expanded) >= max_total_hosts:
                raise ValueError(f"Total target count exceeds safety limit of {max_total_hosts} hosts per job")
            seen_ips.add(s)
            expanded.append(s)

    for token in raw_tokens:
        if '-' in token and '/' not in token:
            parts = token.split('-', 1)
            start_s, end_s = parts[0].strip(), parts[1].strip()
            try:
                start_ip = ipaddress.IPv4Address(start_s)
            except ipaddress.AddressValueError as exc:
                raise ValueError(f"Invalid range start IP '{token}': {exc}") from exc

            if '.' not in end_s and end_s.isdigit():
                end_octet = int(end_s)
                if not 0 <= end_octet <= 255:
                    raise ValueError(f"Invalid range end octet '{end_s}' in '{token}'")
                octs = start_s.split('.')
                end_ip = ipaddress.IPv4Address('.'.join(octs[:3] + [str(end_octet)]))
            else:
                try:
                    end_ip = ipaddress.IPv4Address(end_s)
                except ipaddress.AddressValueError as exc:
                    raise ValueError(f"Invalid range end IP '{token}': {exc}") from exc

            if int(end_ip) < int(start_ip):
                raise ValueError(f"IP range start exceeds end in '{token}'")
            count = int(end_ip) - int(start_ip) + 1
            if count > max_total_hosts:
                raise ValueError(f"Range '{token}' contains {count} hosts (limit {max_total_hosts})")
            normalized_tokens.append(f"{start_ip}-{end_ip}")
            for i in range(int(start_ip), int(end_ip) + 1):
                _append_ip(ipaddress.IPv4Address(i))
            continue

        if '/' in token:
            try:
                net = ipaddress.ip_network(token, strict=False)
            except ValueError as exc:
                raise ValueError(f"Invalid CIDR subnet '{token}': {exc}") from exc
            if net.version != 4:
                raise ValueError(f"Only IPv4 discovery targets are supported right now: '{token}'")
            if net.prefixlen < 20:
                raise ValueError(f"CIDR prefix /{net.prefixlen} in '{token}' is too broad (minimum /20)")
            normalized_tokens.append(str(net))
            if net.num_addresses == 1:
                _append_ip(net.network_address)
            elif net.prefixlen == 31:
                for ip_addr in net:
                    _append_ip(ip_addr)
            else:
                for ip_addr in net.hosts():
                    _append_ip(ip_addr)
            continue

        try:
            single_ip = ipaddress.IPv4Address(token)
        except ipaddress.AddressValueError as exc:
            raise ValueError(f"Invalid target '{token}': {exc}") from exc
        normalized_tokens.append(str(single_ip))
        _append_ip(single_ip)

    return expanded, normalized_tokens


def verify_authorized_scope(
    expanded_ips: List[str],
    authorized_cidrs: List[str],
    allow_rfc1918: bool = True,
) -> Tuple[bool, List[str]]:
    """
    Enforce authorized network boundary protections so unrestricted external scans are rejected.
    An IP is permitted if it falls inside an explicitly registered authorized CIDR OR
    (when allow_rfc1918 is True) is RFC1918/CGNAT/loopback.
    """
    auth_nets = []
    for cidr in authorized_cidrs or []:
        try:
            auth_nets.append(ipaddress.ip_network(cidr, strict=False))
        except Exception:
            continue

    blocked: List[str] = []
    for ip_str in expanded_ips:
        ip_obj = ipaddress.IPv4Address(ip_str)
        if any(ip_obj in net for net in auth_nets):
            continue
        if allow_rfc1918 and is_internal_or_loopback_ip(ip_obj):
            continue
        blocked.append(ip_str)

    return len(blocked) == 0, blocked


def extract_candidate_subnets_from_routes(
    routes: List[Dict[str, Any]],
    authorized_cidrs: List[str],
    already_known_cidrs: Iterable[str],
    max_prefix_hosts: int = 1024,
) -> List[Dict[str, Any]]:
    """
    Identify connected/private downstream subnets from router routing tables while
    strictly blocking default routes, public/external space, and loops.
    """
    auth_nets = []
    for c in authorized_cidrs or []:
        try:
            auth_nets.append(ipaddress.ip_network(c, strict=False))
        except Exception:
            continue

    known_set = {str(c).strip() for c in (already_known_cidrs or []) if str(c).strip()}
    discovered: List[Dict[str, Any]] = []
    seen = set()

    for r in routes or []:
        dest = str(r.get('dest') or '').strip()
        mask = str(r.get('mask') or '').strip()
        if not dest or dest in ('0.0.0.0', '127.0.0.0'):
            continue
        try:
            net = ipaddress.ip_network(f"{dest}/{mask}" if mask else dest, strict=False)
        except Exception:
            continue
        if net.version != 4 or net.prefixlen < 22 or net.prefixlen > 30:
            continue
        if net.num_addresses > max_prefix_hosts:
            continue
        if net.is_multicast or net.is_link_local or net.is_loopback or net.is_unspecified:
            continue
        cidr_str = str(net)
        if cidr_str in known_set or cidr_str in seen:
            continue
        in_auth_supernet = any(net.subnet_of(an) or cidr_str == str(an) for an in auth_nets)
        is_private_net = bool(net.is_private or net.subnet_of(CGNAT_NET))
        if not (in_auth_supernet or is_private_net):
            continue
        seen.add(cidr_str)
        discovered.append({
            'cidr': cidr_str,
            'next_hop': r.get('next_hop') or '',
            'route_type': r.get('route_type') or 'direct',
            'authorized': bool(in_auth_supernet),
        })
    return discovered


def record_discovery_history(
    event_type: str,
    summary: str,
    job_id: Optional[int] = None,
    discovered_device_id: Optional[int] = None,
    details: Optional[Dict[str, Any]] = None,
    actor: str = 'system',
    tenant_id: Optional[str] = None,
    commit: bool = False,
) -> None:
    """Append an audit/history record safely without raising on non-critical errors."""
    from .models import DiscoveryHistory
    row = DiscoveryHistory(
        job_id=job_id,
        discovered_device_id=discovered_device_id,
        event_type=str(event_type)[:48],
        summary=str(summary)[:300],
        details_json=json.dumps(details or {}),
        actor=str(actor or 'system')[:100],
        tenant_id=tenant_id,
    )
    db.session.add(row)
    if commit:
        db.session.commit()
