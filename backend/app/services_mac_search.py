import re
import logging
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy import or_, and_, func

from app import db
from app.models_network import NetworkDevice, OLTPonPort, OLTOnu, OLTPonMacEntry
from app.monitoring.v2.snmp_client import decode_telecom_string, is_generic_slot_identifier

logger = logging.getLogger(__name__)


def normalize_mac_address(raw: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Normalizes a MAC string into:
    (canonical_mac 'aa:bb:cc:dd:ee:ff', clean_hex 'aabbccddeeff')
    Returns (None, clean_hex) if not exactly 12 hex digits.
    """
    if not raw:
        return None, None
    clean = re.sub(r'[^0-9a-fA-F]', '', raw).lower()
    if len(clean) == 12:
        canonical = ':'.join(clean[i:i+2] for i in range(0, 12, 2))
        return canonical, clean
    return None, clean if clean else None


def perform_universal_mac_search(
    query_str: str,
    live_scan: bool = False,
    limit: int = 50,
    app_obj: Any = None
) -> Dict[str, Any]:
    """
    Universal carrier-grade lookup across all OLTs, PON ports, learned MAC forwarding
    tables, physical ONUs, and CRM customer records.

    Supports:
    - Any MAC notation (colon, dash, dot, space, raw hex, partial MAC).
    - ONU coordinates ('1:1', 'GPON0/1:2', '0/1:1').
    - Single port or ONU index ('1', '2').
    - Customer Names, Usernames, Customer IDs.
    - ONU Serials ('GPON0091...').
    - VLAN IDs and IP addresses.
    """
    raw_query = (query_str or '').strip()
    if not raw_query:
        return {'query': '', 'total': 0, 'results': [], 'live_scanned': False}

    q_lower = raw_query.lower()
    canonical_mac, clean_hex = normalize_mac_address(raw_query)
    is_full_mac = canonical_mac is not None
    clean_mac_len = len(clean_hex) if clean_hex else 0
    is_hex_query = bool(clean_hex and re.match(r'^[0-9a-fA-F]+$', clean_hex))

    # Optional Live Hardware Scan
    live_scanned = False
    scanned_devices = []
    if live_scan and app_obj:
        try:
            from app.monitoring.v2.collector import Collector
            online_olts = NetworkDevice.query.filter(
                or_(NetworkDevice.device_type.ilike('%olt%'), NetworkDevice.device_type == 'OLT'),
                NetworkDevice.status.in_(['ONLINE', 'PING_UNAVAILABLE', 'ACTIVE'])
            ).all()
            for dev in online_olts:
                try:
                    Collector.poll_mac_table(app_obj, dev.id)
                    scanned_devices.append(dev.name or dev.ip_address)
                except Exception as poll_err:
                    logger.warning(f"Error polling MAC table on OLT #{dev.id} ({dev.ip_address}): {poll_err}")
            live_scanned = True
        except Exception as ex:
            logger.error(f"Live hardware scan failed: {ex}", exc_info=True)

    # Coordinate detection (e.g. "1:1", "0/1:1", "GPON0/1:1", "1/1")
    pon_target = None
    onu_target_idx = None
    m_pon_onu = re.search(r'^(?:(?:gpon|epon|pon)0?/)?(\d+)[:/](\d+)$', q_lower)
    if m_pon_onu:
        pon_target = int(m_pon_onu.group(1))
        onu_target_idx = int(m_pon_onu.group(2))

    single_num = int(q_lower) if q_lower.isdigit() else None

    m_pon_only = re.search(r'^(?:(?:gpon|epon|pon)0?/|\bpon\s*)(\d+)$', q_lower)
    pon_only_num = int(m_pon_only.group(1)) if m_pon_only else None

    # Determine tokens for textual search (do not split MAC addresses into single byte tokens)
    tokens = []
    if not is_full_mac and not (clean_mac_len >= 4 and is_hex_query and (':' in raw_query or '-' in raw_query)):
        norm_q = q_lower.replace('_', ' ').replace('-', ' ').strip()
        tokens = [t for t in norm_q.split() if len(t) >= 2]

    results: List[Dict[str, Any]] = []
    seen_keys = set()

    # Pre-fetch CRM CompanyCustomers for MAC cross-referencing
    crm_by_clean_mac: Dict[str, Any] = {}
    try:
        from app.models_finance import CompanyCustomer
        if clean_hex and clean_mac_len >= 4:
            clean_crm_mac = func.replace(func.replace(func.replace(func.replace(func.lower(CompanyCustomer.mac_id), ':', ''), '-', ''), '.', ''), ' ', '')
            matched_crms = CompanyCustomer.query.filter(
                and_(
                    CompanyCustomer.is_deleted == False,
                    CompanyCustomer.mac_id.isnot(None),
                    or_(
                        clean_crm_mac.contains(clean_hex),
                        func.lower(CompanyCustomer.customer_name).contains(q_lower),
                        func.lower(CompanyCustomer.username).contains(q_lower)
                    )
                )
            ).limit(20).all()
            for crm in matched_crms:
                if crm.mac_id:
                    c_clean = re.sub(r'[^0-9a-fA-F]', '', crm.mac_id).lower()
                    if c_clean:
                        crm_by_clean_mac[c_clean] = crm
    except Exception as crm_err:
        logger.debug(f"CRM customer lookup skipped: {crm_err}")

    # =========================================================================
    # 1. Search in OLTPonMacEntry (Learned Hardware Forwarding CAM Table)
    # =========================================================================
    clean_entry_mac = func.replace(func.replace(func.replace(func.replace(func.lower(OLTPonMacEntry.mac_address), ':', ''), '-', ''), '.', ''), ' ', '')
    mac_query = OLTPonMacEntry.query.outerjoin(NetworkDevice, OLTPonMacEntry.olt_id == NetworkDevice.id)

    mac_conditions = [
        func.lower(OLTPonMacEntry.mac_address).contains(q_lower),
        func.lower(NetworkDevice.name).contains(q_lower),
        NetworkDevice.ip_address.contains(q_lower)
    ]
    if clean_hex and clean_mac_len >= 2:
        mac_conditions.append(clean_entry_mac.contains(clean_hex))
        if is_full_mac:
            mac_conditions.append(clean_entry_mac == clean_hex)
            if canonical_mac:
                mac_conditions.append(func.lower(OLTPonMacEntry.mac_address) == canonical_mac)

    if pon_target is not None and onu_target_idx is not None:
        mac_conditions.append(and_(OLTPonMacEntry.pon_id == pon_target, OLTPonMacEntry.onu_index == onu_target_idx))

    if single_num is not None:
        mac_conditions.append(OLTPonMacEntry.onu_index == single_num)
        if single_num <= 16:
            mac_conditions.append(OLTPonMacEntry.pon_id == single_num)
        if single_num <= 4094:
            mac_conditions.append(OLTPonMacEntry.vlan_id == single_num)

    if pon_only_num is not None:
        mac_conditions.append(OLTPonMacEntry.pon_id == pon_only_num)

    matching_macs = mac_query.filter(or_(*mac_conditions)).limit(limit).all()

    for me in matching_macs:
        olt = me.olt
        matched_onu = None
        if me.onu_index is not None:
            matched_onu = OLTOnu.query.join(OLTPonPort, OLTOnu.pon_port_id == OLTPonPort.id, isouter=True).filter(
                OLTOnu.olt_id == me.olt_id,
                or_(
                    OLTPonPort.port_id == me.pon_id,
                    OLTOnu.name.ilike(f"%/{me.pon_id}:{me.onu_index}%"),
                    OLTOnu.name.ilike(f"%{me.pon_id}:{me.onu_index}%"),
                    OLTOnu.onu_index == me.onu_index
                )
            ).first()

        is_epon = 'epon' in (olt.device_type or '').lower() if olt else False
        prefix = "EPON0" if is_epon else "GPON0"

        # Resolve subscriber / customer name
        resolved_name = None
        if matched_onu:
            for cand in (matched_onu.customer_name, matched_onu.name):
                if not cand:
                    continue
                d = decode_telecom_string(cand)
                if d and not is_generic_slot_identifier(d):
                    resolved_name = d
                    break

        me_clean = re.sub(r'[^0-9a-fA-F]', '', me.mac_address or '').lower()
        matched_crm = crm_by_clean_mac.get(me_clean)

        if not resolved_name and matched_crm:
            resolved_name = matched_crm.customer_name

        customer_id_val = (matched_onu.customer_id if matched_onu else '') or (matched_crm.username if matched_crm else '')
        plan_name_val = (matched_onu.plan_name if matched_onu else '') or (matched_crm.plan_name if matched_crm else '')
        static_ip_val = getattr(matched_onu, 'ip_address', '') if matched_onu else (matched_crm.static_ip if matched_crm else '')

        # Standardized MAC address formatting
        fmt_mac = me.mac_address.lower() if me.mac_address else ''
        if len(me_clean) == 12:
            fmt_mac = ':'.join(me_clean[i:i+2] for i in range(0, 12, 2))

        # Determine match scoring
        match_score = 100
        match_type = 'HARDWARE'
        if is_full_mac and me_clean == clean_hex:
            match_score = 1000
            match_type = 'EXACT_MAC'
        elif clean_hex and clean_hex in me_clean:
            match_score = 800
            match_type = 'PARTIAL_MAC'
        elif pon_target and me.pon_id == pon_target and me.onu_index == onu_target_idx:
            match_score = 900
            match_type = 'EXACT_ONU'

        onu_tag_val = f"{prefix}/{me.pon_id}:{me.onu_index}" if me.onu_index else f"{prefix}/{me.pon_id}"
        pon_name_val = f"PON {me.pon_id}"

        rx_dbm = matched_onu.rx_power_dbm if matched_onu else None
        tx_dbm = matched_onu.tx_power_dbm if matched_onu else None
        rx_display = f"{rx_dbm:.2f} dBm" if rx_dbm is not None else "-- dBm"

        key = (me.olt_id, me.pon_id, me.onu_index, fmt_mac)
        if key in seen_keys:
            continue
        seen_keys.add(key)

        results.append({
            'olt_id': me.olt_id,
            'olt_name': olt.name if olt else 'Unknown OLT',
            'olt_ip': olt.ip_address if olt else '',
            'olt_location': getattr(olt, 'location', '') or '',
            'olt_status': (olt.status if olt else 'ONLINE').upper(),
            'pon_port_id': matched_onu.pon_port_id if matched_onu else None,
            'pon_port': pon_name_val,
            'pon_name': pon_name_val,
            'pon_num': me.pon_id,
            'onu_id': matched_onu.id if matched_onu else None,
            'onu_index': me.onu_index,
            'onu_tag': onu_tag_val,
            'onu_identifier': onu_tag_val,
            'customer_name': resolved_name or (onu_tag_val if matched_onu else 'Learned PON MAC Device'),
            'customer_id': customer_id_val,
            'username': matched_crm.username if matched_crm else '',
            'phone': matched_crm.phone if matched_crm else '',
            'mac_address': fmt_mac,
            'serial_number': matched_onu.serial_number if matched_onu else '',
            'plan_name': plan_name_val,
            'status': (matched_onu.status if matched_onu else 'ONLINE').upper(),
            'rx_power_dbm': rx_dbm,
            'rx_power_display': rx_display,
            'tx_power_dbm': tx_dbm,
            'vlan_id': me.vlan_id,
            'gemport': me.to_dict().get('gemport_display', '1:1'),
            'ip_address': static_ip_val or '',
            'match_type': match_type,
            'match_score': match_score,
            'source': 'mac_table'
        })

    # =========================================================================
    # 2. Search in OLTOnu (Physical ONU records)
    # =========================================================================
    clean_onu_mac = func.replace(func.replace(func.replace(func.replace(func.lower(OLTOnu.mac_address), ':', ''), '-', ''), '.', ''), ' ', '')
    clean_onu_serial = func.replace(func.replace(func.replace(func.lower(OLTOnu.serial_number), ':', ''), '-', ''), ' ', '')
    norm_onu_name = func.replace(func.replace(func.lower(OLTOnu.name), '_', ' '), '-', ' ')
    norm_cust_name = func.replace(func.replace(func.lower(OLTOnu.customer_name), '_', ' '), '-', ' ')

    onu_query = OLTOnu.query.join(NetworkDevice, OLTOnu.olt_id == NetworkDevice.id)\
                            .outerjoin(OLTPonPort, OLTOnu.pon_port_id == OLTPonPort.id)

    onu_conditions = [
        func.lower(OLTOnu.customer_name).contains(q_lower),
        func.lower(OLTOnu.customer_id).contains(q_lower),
        func.lower(OLTOnu.name).contains(q_lower),
        norm_onu_name.contains(q_lower),
        norm_cust_name.contains(q_lower),
        func.lower(OLTOnu.serial_number).contains(q_lower),
        func.lower(OLTOnu.mac_address).contains(q_lower),
        func.lower(NetworkDevice.name).contains(q_lower),
        NetworkDevice.ip_address.contains(q_lower)
    ]

    if hasattr(OLTOnu, 'ip_address'):
        onu_conditions.append(OLTOnu.ip_address.contains(q_lower))

    for t in tokens:
        onu_conditions.append(norm_onu_name.contains(t))
        onu_conditions.append(norm_cust_name.contains(t))
        onu_conditions.append(func.lower(OLTOnu.serial_number).contains(t))

    if clean_hex and clean_mac_len >= 2:
        onu_conditions.append(clean_onu_mac.contains(clean_hex))
        onu_conditions.append(func.lower(OLTOnu.serial_number).contains(clean_hex))
        if is_full_mac:
            onu_conditions.append(clean_onu_mac == clean_hex)
            if canonical_mac:
                onu_conditions.append(func.lower(OLTOnu.mac_address) == canonical_mac)
            onu_conditions.append(clean_onu_serial == clean_hex)

    if pon_target is not None and onu_target_idx is not None:
        onu_conditions.append(and_(OLTPonPort.port_id == pon_target, OLTOnu.onu_index == onu_target_idx))
        onu_conditions.append(OLTOnu.name.ilike(f"%/{pon_target}:{onu_target_idx}%"))
        onu_conditions.append(OLTOnu.name.ilike(f"%{pon_target}:{onu_target_idx}%"))

    if single_num is not None:
        onu_conditions.append(OLTOnu.onu_index == single_num)
        onu_conditions.append(OLTOnu.name.ilike(f"%:{single_num}"))
        if single_num <= 16:
            onu_conditions.append(OLTPonPort.port_id == single_num)
            onu_conditions.append(OLTOnu.name.ilike(f"%/{single_num}:%"))

    if pon_only_num is not None:
        onu_conditions.append(OLTPonPort.port_id == pon_only_num)
        onu_conditions.append(OLTOnu.name.ilike(f"%/{pon_only_num}:%"))

    matching_onus = onu_query.filter(or_(*onu_conditions)).limit(limit).all()

    for onu in matching_onus:
        olt = onu.olt
        p_num = onu.pon_port.port_id if (onu.pon_port and onu.pon_port.port_id) else None
        if p_num is None and onu.name:
            m_p = re.search(r'(?:GPON|EPON)0?/(\d+)', onu.name, re.I)
            if m_p:
                p_num = int(m_p.group(1))
        if p_num is None:
            p_num = 1

        is_epon = 'epon' in (olt.device_type or '').lower() if olt else False
        prefix = "EPON0" if is_epon else "GPON0"

        resolved_cname = None
        for cand in (onu.customer_name, onu.name):
            if not cand:
                continue
            d = decode_telecom_string(cand)
            if d and not is_generic_slot_identifier(d):
                resolved_cname = d
                break

        onu_clean_mac = re.sub(r'[^0-9a-fA-F]', '', onu.mac_address or '').lower()
        matched_crm = crm_by_clean_mac.get(onu_clean_mac)
        if not resolved_cname and matched_crm:
            resolved_cname = matched_crm.customer_name

        fmt_mac = onu.mac_address.lower() if onu.mac_address else ''
        if len(onu_clean_mac) == 12:
            fmt_mac = ':'.join(onu_clean_mac[i:i+2] for i in range(0, 12, 2))

        # Check if already present from MAC table
        existing = next((r for r in results if r['olt_id'] == onu.olt_id and r['pon_num'] == p_num and r['onu_index'] == onu.onu_index), None)
        if existing:
            # Enrich existing record
            if not existing.get('customer_name') or existing.get('customer_name') == existing.get('onu_tag') or existing.get('customer_name') == 'Learned PON MAC Device':
                if resolved_cname:
                    existing['customer_name'] = resolved_cname
            if not existing.get('customer_id') and onu.customer_id:
                existing['customer_id'] = onu.customer_id
            if not existing.get('serial_number') and onu.serial_number:
                existing['serial_number'] = onu.serial_number
            if not existing.get('plan_name') and onu.plan_name:
                existing['plan_name'] = onu.plan_name
            if not existing.get('mac_address') and fmt_mac:
                existing['mac_address'] = fmt_mac
            if existing.get('rx_power_dbm') is None and onu.rx_power_dbm is not None:
                existing['rx_power_dbm'] = onu.rx_power_dbm
                existing['rx_power_display'] = f"{onu.rx_power_dbm:.2f} dBm"
            if existing.get('tx_power_dbm') is None and onu.tx_power_dbm is not None:
                existing['tx_power_dbm'] = onu.tx_power_dbm
            continue

        key = (onu.olt_id, p_num, onu.onu_index, fmt_mac)
        if key in seen_keys:
            continue
        seen_keys.add(key)

        # Match scoring
        match_score = 100
        match_type = 'ONU_RECORD'
        onu_sn_lower = (onu.serial_number or '').lower()
        if is_full_mac and (onu_clean_mac == clean_hex or onu_sn_lower == clean_hex):
            match_score = 1000
            match_type = 'EXACT_MAC' if onu_clean_mac == clean_hex else 'SERIAL'
        elif pon_target and p_num == pon_target and onu.onu_index == onu_target_idx:
            match_score = 900
            match_type = 'EXACT_ONU'
        elif clean_hex and (clean_hex in onu_clean_mac or clean_hex in onu_sn_lower):
            match_score = 750
            match_type = 'PARTIAL_MAC' if clean_hex in onu_clean_mac else 'SERIAL'
        elif onu.customer_id and q_lower == onu.customer_id.lower():
            match_score = 650
            match_type = 'CUSTOMER_ID'
        elif resolved_cname and q_lower in resolved_cname.lower():
            match_score = 500
            match_type = 'CUSTOMER_NAME'

        pon_name_val = onu.pon_port.name if onu.pon_port else f"PON {p_num}"
        onu_tag_val = f"{prefix}/{p_num}:{onu.onu_index}"
        rx_dbm = onu.rx_power_dbm
        tx_dbm = onu.tx_power_dbm
        rx_display = f"{rx_dbm:.2f} dBm" if rx_dbm is not None else "-- dBm"

        results.append({
            'olt_id': onu.olt_id,
            'olt_name': olt.name if olt else 'Unknown OLT',
            'olt_ip': olt.ip_address if olt else '',
            'olt_location': getattr(olt, 'location', '') or '',
            'olt_status': (olt.status if olt else 'ONLINE').upper(),
            'pon_port_id': onu.pon_port_id,
            'pon_port': pon_name_val,
            'pon_name': pon_name_val,
            'pon_num': p_num,
            'onu_id': onu.id,
            'onu_index': onu.onu_index,
            'onu_tag': onu_tag_val,
            'onu_identifier': onu_tag_val,
            'customer_name': resolved_cname if resolved_cname else onu_tag_val,
            'customer_id': onu.customer_id or (matched_crm.username if matched_crm else ''),
            'username': matched_crm.username if matched_crm else '',
            'phone': matched_crm.phone if matched_crm else '',
            'mac_address': fmt_mac,
            'serial_number': onu.serial_number or '',
            'plan_name': onu.plan_name or (matched_crm.plan_name if matched_crm else ''),
            'status': (onu.status or 'ONLINE').upper(),
            'rx_power_dbm': rx_dbm,
            'rx_power_display': rx_display,
            'tx_power_dbm': tx_dbm,
            'vlan_id': getattr(onu, 'vlan_id', 100) or 100,
            'gemport': '1:1',
            'ip_address': getattr(onu, 'ip_address', '') or (matched_crm.static_ip if matched_crm else ''),
            'match_type': match_type,
            'match_score': match_score,
            'source': 'onu_record'
        })

    # Sort results by match_score descending, then olt_id, pon_num, onu_index
    results.sort(key=lambda r: (
        -r.get('match_score', 0),
        r.get('olt_id', 0),
        r.get('pon_num', 0),
        r.get('onu_index', 0) or 0
    ))

    return {
        'query': raw_query,
        'total': len(results),
        'results': results[:limit],
        'live_scanned': live_scanned,
        'scanned_olts': scanned_devices
    }
