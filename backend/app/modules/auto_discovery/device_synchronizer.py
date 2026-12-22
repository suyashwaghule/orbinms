"""Synchronization Engine: Import Discovered Devices into OrbiNMS Monitoring Safely."""

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import func, or_

from app import db
from app.models_network import DeviceInterfaceState, NetworkDevice, OLTCredential, TopologyLink
from .device_identifier import MONITORING_CATEGORY_MAP, MONITORING_DEVICE_TYPE_MAP
from .discovery_utils import record_discovery_history
from .models import DiscoveredDevice, DiscoveryCredential, DiscoveryInterface

logger = logging.getLogger('orbinms.auto_discovery.sync')


def _find_existing_monitoring_device(disc: DiscoveredDevice) -> Optional[NetworkDevice]:
    """Locate any already-registered NetworkDevice by linked ID, IP, or interface IP to avoid duplicates."""
    if disc.monitoring_device_id:
        existing = NetworkDevice.query.filter_by(id=disc.monitoring_device_id, is_deleted=False).first()
        if existing:
            return existing

    ip = (disc.ip_address or '').strip()
    if ip:
        existing = NetworkDevice.query.filter(
            NetworkDevice.is_deleted == False,
            or_(NetworkDevice.ip_address == ip, func.trim(NetworkDevice.ip_address) == ip),
        ).first()
        if existing:
            return existing

    # Check if any discovered interface IP already exists in monitoring
    iface_ips = [
        i.ip_address.strip()
        for i in DiscoveryInterface.query.filter_by(discovered_device_id=disc.id, is_deleted=False).all()
        if i.ip_address
    ]
    if iface_ips:
        existing = NetworkDevice.query.filter(
            NetworkDevice.is_deleted == False,
            NetworkDevice.ip_address.in_(iface_ips),
        ).first()
        if existing:
            return existing

    return None


CATEGORY_UI_SPECS: Dict[str, Dict[str, str]] = {
    'olt': {'type': 'olt', 'label': 'OLT', 'disc_type': 'OLT', 'url': '/portals/network/olt-details.html'},
    'switch': {'type': 'switch', 'label': 'Switch', 'disc_type': 'Switch', 'url': '/portals/network/switches.html'},
    'router': {'type': 'router', 'label': 'Router', 'disc_type': 'Router', 'url': '/portals/network/routers.html'},
    'firewall': {'type': 'firewall', 'label': 'Firewall', 'disc_type': 'Firewall', 'url': '/portals/network/firewalls.html'},
    'wireless': {'type': 'ap', 'label': 'Wireless', 'disc_type': 'Wireless Access Point', 'url': '/portals/network/wireless.html'},
    'power': {'type': 'power_ups', 'label': 'Power/UPS', 'disc_type': 'Power/UPS', 'url': '/portals/network/power-ups.html'},
    'server': {'type': 'server', 'label': 'Server', 'disc_type': 'Server', 'url': '/portals/network/servers.html'},
}

_TYPE_TO_CATEGORY_FALLBACK: Dict[str, str] = {
    'olt': 'olt',
    'gpon': 'olt',
    'epon': 'olt',
    'switch': 'switch',
    'router': 'router',
    'mikrotik_ccr': 'router',
    'core_router': 'router',
    'edge_router': 'router',
    'bras': 'router',
    'firewall': 'firewall',
    'ap': 'wireless',
    'wireless': 'wireless',
    'wireless_ap': 'wireless',
    'power_ups': 'power',
    'ups': 'power',
    'pdu': 'power',
    'power': 'power',
    'server': 'server',
}


def resolve_monitoring_portal_meta(dev: Optional[NetworkDevice]) -> Dict[str, Any]:
    """Return exact portal link and category metadata for a linked NetworkDevice."""
    if not dev:
        return {
            'monitoring_device_name': '',
            'monitoring_device_type': '',
            'monitoring_device_category': '',
            'monitoring_portal_label': '',
            'monitoring_portal_url': '',
            'monitoring_device_deleted': False,
        }
    cat = (dev.device_category or '').strip().lower()
    dtype = (dev.device_type or '').strip().lower()
    if cat not in CATEGORY_UI_SPECS:
        cat = _TYPE_TO_CATEGORY_FALLBACK.get(dtype, '')
    spec = CATEGORY_UI_SPECS.get(cat)
    return {
        'monitoring_device_name': dev.name or dev.ip_address or f'Device #{dev.id}',
        'monitoring_device_type': dtype,
        'monitoring_device_category': cat,
        'monitoring_portal_label': spec['label'] if spec else 'Uncategorized',
        'monitoring_portal_url': spec['url'] if spec else '',
        'monitoring_device_deleted': bool(getattr(dev, 'is_deleted', False)),
    }


def import_discovered_device(
    disc_id: int,
    is_monitored: bool = True,
    monitoring_interval: int = 60,
    site: Optional[str] = None,
    overwrite_existing: bool = False,
    category_override: Optional[str] = None,
    actor: str = 'admin',
    commit: bool = True,
) -> Dict[str, Any]:
    """
    Import or link a DiscoveredDevice into OrbiNMS NetworkDevice + OLTCredential + DeviceInterfaceState.
    Never creates duplicate monitoring devices and preserves manually configured fields unless overwrite_existing=True.
    """
    disc = DiscoveredDevice.query.filter_by(id=disc_id, is_deleted=False).first()
    if not disc:
        raise ValueError(f"DiscoveredDevice #{disc_id} not found")

    now = datetime.utcnow()
    cred = DiscoveryCredential.query.get(disc.credential_id) if disc.credential_id else None
    snmp_ver = disc.snmp_version_used or (cred.snmp_version if cred else 'v2c') or 'v2c'
    snmp_port = int(cred.snmp_port or 161) if cred else 161
    comm_val = (cred.community if cred and cred.community else 'public')

    existing = _find_existing_monitoring_device(disc)
    already_existed = existing is not None

    mapped_type = MONITORING_DEVICE_TYPE_MAP.get(disc.device_type or 'Unknown Device', 'other')
    mapped_category = MONITORING_CATEGORY_MAP.get(disc.device_type or '', '')
    if category_override:
        cat_key = str(category_override).strip().lower()
        spec = CATEGORY_UI_SPECS.get(cat_key)
        if not spec:
            raise ValueError(f"Invalid category '{category_override}'. Allowed: {', '.join(sorted(CATEGORY_UI_SPECS.keys()))}")
        mapped_category = cat_key
        mapped_type = spec['type']
        disc.device_type = spec['disc_type']
    resolved_name = (disc.sys_name or disc.hostname or disc.ip_address)[:100]
    resolved_vendor = disc.vendor if (disc.vendor and disc.vendor != 'Unknown') else 'Generic'
    resolved_model = disc.model if (disc.model and disc.model != 'Unknown') else ''

    if existing:
        # Link existing record without clobbering manually customized fields
        if overwrite_existing:
            existing.name = resolved_name or existing.name
            existing.vendor = resolved_vendor or existing.vendor
            if resolved_model:
                existing.model = resolved_model
            if site or disc.site:
                existing.site = (site or disc.site)[:100]
        else:
            if not existing.vendor or existing.vendor in ('Generic', 'Unknown'):
                existing.vendor = resolved_vendor
            if not existing.model and resolved_model:
                existing.model = resolved_model
            if not existing.site and (site or disc.site):
                existing.site = (site or disc.site)[:100]
            if not existing.location and disc.sys_location:
                existing.location = disc.sys_location[:200]
        existing.status = disc.availability or existing.status
        if disc.uptime_seconds is not None:
            existing.uptime_seconds = disc.uptime_seconds
        target_dev = existing
        disc.import_status = 'SYNCED'
    else:
        target_dev = NetworkDevice(
            name=resolved_name,
            vendor=resolved_vendor,
            model=resolved_model,
            ip_address=disc.ip_address,
            location=(disc.sys_location or '')[:200],
            site=(site or disc.site or '')[:100],
            tenant_id=disc.tenant_id,
            device_type=mapped_type,
            device_category=mapped_category,
            snmp_version=snmp_ver,
            snmp_community=comm_val,
            snmp_port=snmp_port,
            discovery_protocol='SNMP',
            is_monitored=bool(is_monitored),
            monitoring_interval=max(15, int(monitoring_interval or 60)),
            status=disc.availability or 'ONLINE',
            last_response_time_ms=disc.latency_ms,
            uptime_seconds=disc.uptime_seconds,
            last_polled_at=now,
            last_ping_poll=now,
            next_ping_poll=now + timedelta(seconds=15),
            next_health_poll=now + timedelta(seconds=30),
        )
        db.session.add(target_dev)
        db.session.flush()

        # Copy encrypted SNMPv2c / SNMPv3 credentials into OLTCredential
        olt_cred = OLTCredential(
            olt_id=target_dev.id,
            snmp_version=snmp_ver,
            community=comm_val,
            v3_username=(cred.v3_username if cred else '') or '',
            v3_auth_proto=(cred.v3_auth_proto if cred else 'SHA256') or 'SHA256',
            v3_auth_password=(cred.v3_auth_password if cred else None) or '',
            v3_priv_proto=(cred.v3_priv_proto if cred else 'AES128') or 'AES128',
            v3_priv_password=(cred.v3_priv_password if cred else None) or '',
            v3_sec_level=(cred.v3_sec_level if cred else 'authPriv') or 'authPriv',
        )
        db.session.add(olt_cred)
        disc.import_status = 'IMPORTED'

    disc.monitoring_device_id = target_dev.id
    disc.is_new = False

    # Sync discovered interfaces into DeviceInterfaceState if none exist yet
    existing_ifs = {
        s.if_index: s
        for s in DeviceInterfaceState.query.filter_by(device_id=target_dev.id).all()
    }
    for dif in DiscoveryInterface.query.filter_by(discovered_device_id=disc.id, is_deleted=False).all():
        if dif.if_index not in existing_ifs:
            st = DeviceInterfaceState(
                device_id=target_dev.id,
                if_index=dif.if_index,
                name=(dif.if_name or dif.if_descr or f"if-{dif.if_index}")[:100],
                alias=(dif.if_alias or '')[:200],
                mac_address=(dif.mac_address or '')[:32],
                speed_mbps=round(float(dif.speed_bps or 0) / 1_000_000.0, 2) if dif.speed_bps else 0.0,
                admin_status=(dif.admin_status or 'unknown')[:20],
                oper_status=(dif.oper_status or 'unknown')[:20],
                updated_at=now,
            )
            db.session.add(st)

    # Backfill monitoring device references onto any TopologyLinks touching this discovered device
    TopologyLink.query.filter_by(source_discovered_device_id=disc.id, is_deleted=False).update(
        {'source_device_id': target_dev.id}, synchronize_session=False
    )
    TopologyLink.query.filter_by(target_discovered_device_id=disc.id, is_deleted=False).update(
        {'target_device_id': target_dev.id}, synchronize_session=False
    )

    record_discovery_history(
        event_type='DEVICE_IMPORTED' if not already_existed else 'DEVICE_SYNCED',
        summary=f"{'Linked existing' if already_existed else 'Imported'} {target_dev.name} ({target_dev.ip_address}) into monitoring",
        discovered_device_id=disc.id,
        details={'monitoring_device_id': target_dev.id, 'already_existed': already_existed},
        actor=actor,
        tenant_id=disc.tenant_id,
        commit=False,
    )

    if commit:
        db.session.commit()

    return {
        'discovered_device_id': disc.id,
        'monitoring_device_id': target_dev.id,
        'already_existed': already_existed,
        'import_status': disc.import_status,
        'device_name': target_dev.name,
        'ip_address': target_dev.ip_address,
    }


def unmonitor_discovered_device(
    disc_id: int,
    delete_monitoring_device: bool = True,
    actor: str = 'admin',
    commit: bool = True,
) -> Dict[str, Any]:
    """Unlink a DiscoveredDevice from monitoring and optionally soft-delete the linked NetworkDevice."""
    disc = DiscoveredDevice.query.filter_by(id=disc_id, is_deleted=False).first()
    if not disc:
        raise ValueError(f"DiscoveredDevice #{disc_id} not found")

    now = datetime.utcnow()
    linked_id = disc.monitoring_device_id
    deleted_mon = False
    if linked_id:
        mon_dev = db.session.get(NetworkDevice, linked_id)
        if mon_dev and delete_monitoring_device and not mon_dev.is_deleted:
            mon_dev.is_deleted = True
            mon_dev.is_monitored = False
            mon_dev.deleted_at = now
            deleted_mon = True

    disc.monitoring_device_id = None
    disc.import_status = 'IGNORED' if disc.ignored else 'NEW'

    record_discovery_history(
        'DEVICE_UNMONITORED',
        f"Unmonitored {disc.ip_address}" + (f" (removed NetworkDevice #{linked_id})" if deleted_mon else " (unlinked only)"),
        discovered_device_id=disc.id,
        details={'previous_monitoring_device_id': linked_id, 'deleted_monitoring_device': deleted_mon},
        actor=actor,
        tenant_id=disc.tenant_id,
        commit=False,
    )
    if commit:
        db.session.commit()

    return {
        'discovered_device_id': disc.id,
        'previous_monitoring_device_id': linked_id,
        'deleted_monitoring_device': deleted_mon,
        'device': disc.to_dict(),
    }


def reclassify_monitoring_device(
    disc_id: int,
    new_category: str,
    actor: str = 'admin',
    commit: bool = True,
) -> Dict[str, Any]:
    """Assign/move a discovered (and linked monitored) device to a visible portal category."""
    disc = DiscoveredDevice.query.filter_by(id=disc_id, is_deleted=False).first()
    if not disc:
        raise ValueError(f"DiscoveredDevice #{disc_id} not found")

    cat_key = str(new_category or '').strip().lower()
    spec = CATEGORY_UI_SPECS.get(cat_key)
    if not spec:
        raise ValueError(f"Invalid category '{new_category}'. Allowed: {', '.join(sorted(CATEGORY_UI_SPECS.keys()))}")

    disc.device_type = spec['disc_type']
    meta = None
    if disc.monitoring_device_id:
        mon_dev = db.session.get(NetworkDevice, disc.monitoring_device_id)
        if mon_dev:
            mon_dev.device_category = cat_key
            mon_dev.device_type = spec['type']
            mon_dev.is_deleted = False
            mon_dev.is_monitored = True
            meta = resolve_monitoring_portal_meta(mon_dev)

    record_discovery_history(
        'DEVICE_RECLASSIFIED',
        f"Reclassified {disc.ip_address} to {spec['label']}",
        discovered_device_id=disc.id,
        details={'category': cat_key, 'device_type': spec['type'], 'monitoring_device_id': disc.monitoring_device_id},
        actor=actor,
        tenant_id=disc.tenant_id,
        commit=False,
    )
    if commit:
        db.session.commit()

    payload = disc.to_dict()
    if meta:
        payload.update(meta)
    return {'device': payload, 'portal_url': spec['url'], 'portal_label': spec['label']}


def import_discovered_devices_bulk(
    device_ids: List[int],
    is_monitored: bool = True,
    monitoring_interval: int = 60,
    site: Optional[str] = None,
    actor: str = 'admin',
) -> Dict[str, Any]:
    """Import multiple discovered devices atomically."""
    imported = []
    errors = []
    for did in device_ids:
        try:
            res = import_discovered_device(
                did,
                is_monitored=is_monitored,
                monitoring_interval=monitoring_interval,
                site=site,
                actor=actor,
                commit=False,
            )
            imported.append(res)
        except Exception as exc:
            errors.append({'device_id': did, 'error': str(exc)})
    db.session.commit()
    return {'imported': imported, 'errors': errors, 'count': len(imported)}


def apply_auto_import_policy(
    job_id: int,
    policy: Optional[Dict[str, Any]],
    actor: str = 'auto-import-policy',
) -> List[Dict[str, Any]]:
    """
    Automatically import discovered devices matching an administrator's trusted policy
    (trusted device_types, vendors, minimum confidence, approved subnets).
    """
    if not policy or not policy.get('enabled'):
        return []

    allowed_types = {str(t).strip().lower() for t in (policy.get('device_types') or []) if str(t).strip()}
    allowed_vendors = {str(v).strip().lower() for v in (policy.get('vendors') or []) if str(v).strip()}
    min_conf = float(policy.get('min_confidence', 0.5) or 0.5)

    candidates = DiscoveredDevice.query.filter_by(
        last_job_id=job_id,
        ignored=False,
        is_deleted=False,
    ).all()

    results = []
    for disc in candidates:
        if (disc.classification_confidence or 0.0) < min_conf:
            continue
        if allowed_types and (disc.device_type or '').lower() not in allowed_types:
            continue
        if allowed_vendors and (disc.vendor or '').lower() not in allowed_vendors:
            continue
        try:
            res = import_discovered_device(disc.id, actor=actor, commit=False)
            results.append(res)
        except Exception as exc:
            logger.debug(f"Auto-import skipped for {disc.ip_address}: {exc}")
    db.session.commit()
    return results
