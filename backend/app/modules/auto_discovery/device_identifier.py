"""Multi-signal Device Type Classification with Confidence Scoring & Evidence."""

import re
from typing import Any, Dict, List, Optional

ALLOWED_DEVICE_TYPES = (
    'OLT',
    'Router',
    'Switch',
    'Firewall',
    'Wireless Access Point',
    'Power/UPS',
    'Server',
    'ONU/ONT',
    'Network Appliance',
    'Unknown Device',
)

# Maps discovered UI classification strings to existing OrbiNMS NetworkDevice.device_type values
MONITORING_DEVICE_TYPE_MAP = {
    'OLT': 'olt',
    'Router': 'router',
    'Switch': 'switch',
    'Firewall': 'firewall',
    'Wireless Access Point': 'ap',
    'Power/UPS': 'power_ups',
    'Server': 'server',
    'ONU/ONT': 'onu',
    'Network Appliance': 'appliance',
    'Unknown Device': 'other',
}

MONITORING_CATEGORY_MAP = {
    'OLT': 'olt',
    'Router': 'router',
    'Switch': 'switch',
    'Firewall': 'firewall',
    'Wireless Access Point': 'wireless',
    'Power/UPS': 'power',
    'Server': 'server',
}


def classify_device(
    vendor_result: Dict[str, Any],
    sys_descr: str = '',
    sys_object_id: str = '',
    sys_services: Optional[int] = None,
    interfaces: Optional[List[Dict[str, Any]]] = None,
    neighbors: Optional[List[Dict[str, Any]]] = None,
    open_ports: Optional[List[int]] = None,
    has_bridge_mib: bool = False,
    has_ip_forwarding: bool = False,
    route_count: int = 0,
) -> Dict[str, Any]:
    """
    Classify a device into one of the canonical OrbiNMS device types.
    Defaults strictly to 'Unknown Device' whenever evidence confidence is < 0.40.
    """
    scores: Dict[str, float] = {dt: 0.0 for dt in ALLOWED_DEVICE_TYPES}
    evidence: List[Dict[str, Any]] = list(vendor_result.get('evidence') or [])
    descr = (sys_descr or '').strip()
    plugin = vendor_result.get('plugin')
    ifaces = interfaces or []
    ports = set(open_ports or [])

    def _add(dtype: str, weight: float, signal: str, value: Any):
        scores[dtype] = scores.get(dtype, 0.0) + weight
        evidence.append({'signal': signal, 'value': str(value)[:140], 'weight': weight, 'candidate_type': dtype})

    # 1. Explicit model hint from VendorPlugin
    if plugin is not None:
        for pat, default_dtype in plugin.model_patterns:
            if re.search(pat, descr, re.IGNORECASE):
                _add(default_dtype, 0.55, 'model_pattern', pat)
                break

    # 2. Keyword & OS heuristics in sysDescr
    if re.search(r'\b(olt|gpon|epon|smartax|zxa10|an5516|an6000|v1600[gd]|isam)\b', descr, re.IGNORECASE):
        _add('OLT', 0.50, 'sysDescr_olt', descr[:100])
    if re.search(r'\b(ont|onu|zxhn|hg\d{3,4}|v280\d)\b', descr, re.IGNORECASE):
        _add('ONU/ONT', 0.50, 'sysDescr_onu', descr[:100])
    if re.search(r'\b(firewall|fortigate|pfsense|opnsense|sophos|palo alto|asa\d+|srx\d+|usg\d+|firepower)\b', descr, re.IGNORECASE):
        _add('Firewall', 0.55, 'sysDescr_firewall', descr[:100])
    if re.search(r'\b(routeros|mikrotik.*ccr|netengine|ar\d{3,4}|asr\d+|isr\d+|edgerouter|junos.*mx)\b', descr, re.IGNORECASE):
        _add('Router', 0.50, 'sysDescr_router', descr[:100])
    if re.search(r'\b(switch|catalyst|cloudengine|jetstream|edgeswitch|crs\d+|css\d+|ex\d{4}|qfx\d+|nexus)\b', descr, re.IGNORECASE):
        _add('Switch', 0.50, 'sysDescr_switch', descr[:100])
    if re.search(r'\b(access\s*point|unifi.*ap|uap|eap\d{3}|air-ap|wireless\s*lan|airos|nanobeam|litebeam)\b', descr, re.IGNORECASE):
        _add('Wireless Access Point', 0.55, 'sysDescr_ap', descr[:100])
    if re.search(r'\b(smart-ups|symmetra|powerware|eaton\s*\d|ups|pdu|liebert|apc.*ups)\b', descr, re.IGNORECASE):
        _add('Power/UPS', 0.60, 'sysDescr_ups', descr[:100])
    if re.search(r'\b(linux|ubuntu|debian|centos|redhat|rhel|windows\s*server|vmware\s*esxi|proxmox|net-snmp|synology|qnap)\b', descr, re.IGNORECASE):
        _add('Server', 0.55, 'sysDescr_server', descr[:100])

    # 3. Interface inspection (PON ports strongly indicate OLT; large switchport counts indicate Switch)
    pon_ifaces = [
        i for i in ifaces
        if re.search(r'\b(gpon|epon|pon\s*0?/|xgspon)\b', (i.get('if_descr') or '') + ' ' + (i.get('if_name') or ''), re.IGNORECASE)
    ]
    if pon_ifaces:
        _add('OLT', 0.45, 'pon_interfaces', f"{len(pon_ifaces)} PON interfaces")

    eth_ifaces = [
        i for i in ifaces
        if (i.get('if_type') in (6, 62, 117)) or re.search(r'\b(gi|ge|fa|eth|sfp|xge|ether|te|et-)', (i.get('if_name') or i.get('if_descr') or ''), re.IGNORECASE)
    ]
    if len(eth_ifaces) >= 8 and not pon_ifaces:
        _add('Switch', 0.25, 'high_port_density', f"{len(eth_ifaces)} Ethernet interfaces")

    # 4. Routing & Bridge MIB roles
    if has_ip_forwarding or route_count >= 5:
        _add('Router', 0.25, 'ip_forwarding_routes', f"{route_count} routes")
    if has_bridge_mib and not pon_ifaces:
        _add('Switch', 0.25, 'bridge_mib_fdb', 'BRIDGE-MIB active')

    # 5. Neighbor CDP capabilities
    for nbr in neighbors or []:
        caps = str(nbr.get('remote_capabilities') or '').lower()
        if 'router' in caps:
            scores['Router'] += 0.10

    # 6. SNMP sysServices bitmask fallback (bit 1=L1, bit 2=L2 bridge, bit 3=L3 router, bit 7=Host/Apps)
    if sys_services is not None and sys_services > 0:
        if (sys_services & 4) and not (sys_services & 2):
            _add('Router', 0.20, 'sysServices', f"bitmask={sys_services}")
        elif (sys_services & 2) and not (sys_services & 64):
            _add('Switch', 0.20, 'sysServices', f"bitmask={sys_services}")
        elif sys_services & 64:
            _add('Server', 0.20, 'sysServices', f"bitmask={sys_services}")

    # 7. MikroTik Winbox port heuristic when SNMP is unavailable
    if not descr and (8291 in ports or 8728 in ports):
        _add('Router', 0.25, 'tcp_service_port', '8291/8728')

    best_type = 'Unknown Device'
    best_score = 0.0
    for dtype, sc in scores.items():
        if dtype == 'Unknown Device':
            continue
        if sc > best_score:
            best_score = sc
            best_type = dtype

    if best_score < 0.40:
        return {
            'device_type': 'Unknown Device',
            'monitoring_device_type': 'other',
            'confidence': round(min(best_score, 0.39), 2),
            'evidence': evidence,
        }

    return {
        'device_type': best_type,
        'monitoring_device_type': MONITORING_DEVICE_TYPE_MAP.get(best_type, 'other'),
        'confidence': round(min(1.0, best_score), 2),
        'evidence': evidence,
    }
