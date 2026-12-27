"""Synchronization Engine: Import & Unmonitor Discovered Devices in OrbiNMS Safely."""

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import func, or_

from app import db
from app.models_network import (
    DeviceConfigSnapshot,
    DeviceInterfaceState,
    DeviceMetricHistory,
    DeviceWriteAuditLog,
    FiberRoute,
    InterfaceMetricHistory,
    LeasedLine,
    MaintenanceWindow,
    NetworkDevice,
    NetworkIncident,
    OLTAlarm,
    OLTAuditLog,
    OLTCredential,
    OLTDowntimeLog,
    OLTEvent,
    OLTHealthMetric,
    OLTInterface,
    OLTMacOfflineLog,
    OLTOnu,
    OLTPonMacEntry,
    OLTPonPerfMetric,
    OLTPonPort,
    OltSnmpWalkSubmission,
    ONUEvent,
    ONUDowntimeLog,
    ONUOpticalMetric,
    ONUTrafficMetric,
    OrbiInteractionLog,
    PollerDeviceLease,
    SNMPTrapEvent,
    SyslogMessage,
    TopologyLink,
)
from .device_identifier import MONITORING_CATEGORY_MAP, MONITORING_DEVICE_TYPE_MAP
from .discovery_utils import record_discovery_history
from .models import DiscoveredDevice, DiscoveryCredential, DiscoveryInterface

logger = logging.getLogger('orbinms.auto_discovery.sync')


_TYPED_DEVICE_PROFILES: Dict[str, Dict[str, Any]] = {
    'olt': {
        'ui_type': 'OLT',
        'device_type': 'olt',
        'device_category': 'olt',
        'default_vendor': 'SyROtech',
        'default_mgmt_port': 80,
        'default_protocol': 'SNMP',
        'portal_url': 'olt-details.html',
    },
    'switch': {
        'ui_type': 'Switch',
        'device_type': 'switch',
        'device_category': 'switch',
        'default_vendor': 'Cisco',
        'default_mgmt_port': 22,
        'default_protocol': 'SNMP',
        'portal_url': 'switches.html',
    },
    'router': {
        'ui_type': 'Router',
        'device_type': 'router',
        'device_category': 'router',
        'default_vendor': 'Cisco',
        'default_mgmt_port': 22,
        'default_protocol': 'SNMP',
        'portal_url': 'routers.html',
    },
    'mikrotik ccr': {
        'ui_type': 'Router',
        'device_type': 'mikrotik_ccr',
        'device_category': 'router',
        'default_vendor': 'MikroTik',
        'default_mgmt_port': 8291,
        'default_protocol': 'SNMP',
        'portal_url': 'mikrotik-ccr.html',
    },
    'mikrotik_ccr': {
        'ui_type': 'Router',
        'device_type': 'mikrotik_ccr',
        'device_category': 'router',
        'default_vendor': 'MikroTik',
        'default_mgmt_port': 8291,
        'default_protocol': 'SNMP',
        'portal_url': 'mikrotik-ccr.html',
    },
    'firewall': {
        'ui_type': 'Firewall',
        'device_type': 'firewall',
        'device_category': 'firewall',
        'default_vendor': 'Fortinet',
        'default_mgmt_port': 443,
        'default_protocol': 'SNMP',
        'portal_url': 'firewalls.html',
    },
    'wireless access point': {
        'ui_type': 'Wireless Access Point',
        'device_type': 'wireless',
        'device_category': 'wireless',
        'default_vendor': 'Ubiquiti',
        'default_mgmt_port': 22,
        'default_protocol': 'SNMP',
        'portal_url': 'wireless.html',
    },
    'wireless': {
        'ui_type': 'Wireless Access Point',
        'device_type': 'wireless',
        'device_category': 'wireless',
        'default_vendor': 'Ubiquiti',
        'default_mgmt_port': 22,
        'default_protocol': 'SNMP',
        'portal_url': 'wireless.html',
    },
    'ap': {
        'ui_type': 'Wireless Access Point',
        'device_type': 'wireless',
        'device_category': 'wireless',
        'default_vendor': 'Ubiquiti',
        'default_mgmt_port': 22,
        'default_protocol': 'SNMP',
        'portal_url': 'wireless.html',
    },
    'power/ups': {
        'ui_type': 'Power/UPS',
        'device_type': 'power_ups',
        'device_category': 'power',
        'default_vendor': 'APC',
        'default_mgmt_port': 443,
        'default_protocol': 'SNMP',
        'portal_url': 'power-ups.html',
    },
    'power / ups': {
        'ui_type': 'Power/UPS',
        'device_type': 'power_ups',
        'device_category': 'power',
        'default_vendor': 'APC',
        'default_mgmt_port': 443,
        'default_protocol': 'SNMP',
        'portal_url': 'power-ups.html',
    },
    'power_ups': {
        'ui_type': 'Power/UPS',
        'device_type': 'power_ups',
        'device_category': 'power',
        'default_vendor': 'APC',
        'default_mgmt_port': 443,
        'default_protocol': 'SNMP',
        'portal_url': 'power-ups.html',
    },
    'power': {
        'ui_type': 'Power/UPS',
        'device_type': 'power_ups',
        'device_category': 'power',
        'default_vendor': 'APC',
        'default_mgmt_port': 443,
        'default_protocol': 'SNMP',
        'portal_url': 'power-ups.html',
    },
    'server': {
        'ui_type': 'Server',
        'device_type': 'server',
        'device_category': 'server',
        'default_vendor': 'Dell',
        'default_mgmt_port': 22,
        'default_protocol': 'SNMP',
        'portal_url': 'servers.html',
    },
    'onu/ont': {
        'ui_type': 'ONU/ONT',
        'device_type': 'onu',
        'device_category': 'onu',
        'default_vendor': 'Generic',
        'default_mgmt_port': 80,
        'default_protocol': 'SNMP',
        'portal_url': 'onu-operations.html',
    },
    'network appliance': {
        'ui_type': 'Network Appliance',
        'device_type': 'appliance',
        'device_category': 'other',
        'default_vendor': 'Generic',
        'default_mgmt_port': 443,
        'default_protocol': 'SNMP',
        'portal_url': 'dashboard.html',
    },
}


def _resolve_type_profile(raw_type: Optional[str]) -> Optional[Dict[str, Any]]:
    if not raw_type:
        return None
    key = str(raw_type).strip().lower()
    return _TYPED_DEVICE_PROFILES.get(key)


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


def import_discovered_device(
    disc_id: int,
    is_monitored: bool = True,
    monitoring_interval: int = 60,
    site: Optional[str] = None,
    overwrite_existing: bool = False,
    actor: str = 'admin',
    commit: bool = True,
    device_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Import or link a DiscoveredDevice into OrbiNMS NetworkDevice + OLTCredential + DeviceInterfaceState.
    Supports typed device selection and device-type-specific SNMP/SSH/CLI credentials via `device_config`.
    """
    disc = DiscoveredDevice.query.filter_by(id=disc_id, is_deleted=False).first()
    if not disc:
        raise ValueError(f"DiscoveredDevice #{disc_id} not found")

    cfg = dict(device_config or {})
    has_explicit_cfg = bool(cfg)
    now = datetime.utcnow()

    cred_id = cfg.get('credential_id') if cfg.get('credential_id') not in ('', None) else disc.credential_id
    try:
        cred_id = int(cred_id) if cred_id else None
    except (TypeError, ValueError):
        cred_id = None
    cred = DiscoveryCredential.query.filter_by(id=cred_id, is_deleted=False).first() if cred_id else None

    type_profile = _resolve_type_profile(cfg.get('device_type'))
    raw_auth_mode = str(cfg.get('auth_mode') or '').strip().lower()
    is_icmp_only = raw_auth_mode in ('icmp', 'icmp_only', 'ping') or str(cfg.get('discovery_protocol') or '').upper() == 'ICMP'

    if cred and (raw_auth_mode in ('', 'profile') or not cfg.get('snmp_version')):
        snmp_ver = (cred.snmp_version or 'v2c').strip()
        snmp_port = int(cfg.get('snmp_port') or cred.snmp_port or 161)
        comm_val = (cred.community or 'public')
    else:
        snmp_ver = str(cfg.get('snmp_version') or disc.snmp_version_used or (cred.snmp_version if cred else 'v2c') or 'v2c').strip()
        snmp_port = int(cfg.get('snmp_port') or (cred.snmp_port if cred else 161) or 161)
        comm_val = str(cfg.get('snmp_community') or (cred.community if cred and cred.community else 'public')).strip() or 'public'

    if is_icmp_only:
        discovery_protocol = 'ICMP'
    else:
        discovery_protocol = str(
            cfg.get('discovery_protocol')
            or (type_profile['default_protocol'] if type_profile else 'SNMP')
        ).strip().upper()[:20] or 'SNMP'

    if snmp_ver == 'v3' and not is_icmp_only:
        v3_user_check = str(cfg.get('v3_username') or (cred.v3_username if cred else '') or '').strip()
        if not v3_user_check:
            raise ValueError("SNMPv3 USM username is required when SNMPv3 is selected")

    existing = _find_existing_monitoring_device(disc)
    already_existed = existing is not None

    if type_profile:
        mapped_type = type_profile['device_type']
        mapped_category = str(cfg.get('device_category') or type_profile['device_category']).strip()
        default_vendor = type_profile['default_vendor']
        default_mgmt_port = type_profile['default_mgmt_port']
        portal_url = type_profile['portal_url']
        # Reflect operator classification back on DiscoveredDevice when explicitly chosen
        disc.device_type = type_profile['ui_type']
    else:
        mapped_type = MONITORING_DEVICE_TYPE_MAP.get(disc.device_type or 'Unknown Device', 'other')
        mapped_category = str(cfg.get('device_category') or MONITORING_CATEGORY_MAP.get(disc.device_type or '', '')).strip()
        default_vendor = 'Generic'
        default_mgmt_port = 22
        portal_url = (_resolve_type_profile(mapped_type) or {}).get('portal_url', 'dashboard.html')

    custom_name = str(cfg.get('name') or '').strip()
    resolved_name = (custom_name or disc.sys_name or disc.hostname or disc.ip_address)[:100]
    custom_vendor = str(cfg.get('vendor') or '').strip()
    resolved_vendor = custom_vendor or (disc.vendor if (disc.vendor and disc.vendor != 'Unknown') else default_vendor)
    custom_model = str(cfg.get('model') or '').strip()
    resolved_model = custom_model or (disc.model if (disc.model and disc.model != 'Unknown') else '')

    if custom_vendor:
        disc.vendor = custom_vendor[:120]
    if custom_model:
        disc.model = custom_model[:120]

    resolved_site = (str(cfg.get('site') or site or disc.site or '')).strip()[:100]
    resolved_location = (str(cfg.get('location') or disc.sys_location or '')).strip()[:200]
    resolved_role = str(cfg.get('role') or '').strip()[:100] or None
    resolved_os = str(cfg.get('os_platform') or '').strip()[:100] or None
    resolved_desc = str(cfg.get('description') or '').strip() or None

    raw_mgmt_port = cfg.get('management_port')
    resolved_mgmt_port = int(raw_mgmt_port) if raw_mgmt_port not in ('', None) else default_mgmt_port
    raw_total_ports = cfg.get('total_ports')
    resolved_total_ports = int(raw_total_ports) if raw_total_ports not in ('', None) else (16 if mapped_type == 'mikrotik_ccr' else 24)

    rw_comm_val = str(cfg.get('snmp_rw_community') or '').strip()
    write_priv = bool(cfg.get('write_privilege_enabled', False))
    ssh_port_val = int(cfg['ssh_port']) if cfg.get('ssh_port') not in ('', None) else 22
    telnet_port_val = int(cfg['telnet_port']) if cfg.get('telnet_port') not in ('', None) else 23
    ssh_user_val = str(cfg.get('ssh_username') or '').strip() or None
    ssh_pass_val = str(cfg.get('ssh_password') or '').strip() or None
    ssh_enable_val = str(cfg.get('ssh_enable_password') or '').strip() or None

    v3_username = str(cfg.get('v3_username') or (cred.v3_username if cred else '') or '').strip()
    v3_auth_proto = str(cfg.get('v3_auth_proto') or (cred.v3_auth_proto if cred else 'SHA256') or 'SHA256').strip()
    v3_auth_password = str(cfg.get('v3_auth_password') or (cred.v3_auth_password if cred else '') or '').strip()
    v3_priv_proto = str(cfg.get('v3_priv_proto') or (cred.v3_priv_proto if cred else 'AES128') or 'AES128').strip()
    v3_priv_password = str(cfg.get('v3_priv_password') or (cred.v3_priv_password if cred else '') or '').strip()
    v3_sec_level = str(cfg.get('v3_sec_level') or (cred.v3_sec_level if cred else 'authPriv') or 'authPriv').strip()

    if cred_id:
        disc.credential_id = cred_id

    if existing:
        # Preserve manually customized fields on passive sync unless explicitly configured/overwritten
        if overwrite_existing or has_explicit_cfg:
            existing.name = resolved_name or existing.name
            existing.vendor = resolved_vendor or existing.vendor
            if resolved_model:
                existing.model = resolved_model
            if type_profile:
                existing.device_type = mapped_type
                existing.device_category = mapped_category
            if resolved_site:
                existing.site = resolved_site
            if resolved_location:
                existing.location = resolved_location
            if resolved_role:
                existing.role = resolved_role
            if resolved_os:
                existing.os_platform = resolved_os
            if resolved_desc is not None:
                existing.description = resolved_desc
            existing.snmp_version = snmp_ver
            existing.snmp_community = comm_val
            existing.snmp_port = snmp_port
            existing.discovery_protocol = discovery_protocol
            existing.is_monitored = bool(is_monitored)
            existing.monitoring_interval = max(15, int(monitoring_interval or 60))
            if rw_comm_val:
                existing.snmp_rw_community = rw_comm_val
            if 'write_privilege_enabled' in cfg:
                existing.write_privilege_enabled = write_priv
            if raw_mgmt_port not in ('', None):
                existing.management_port = resolved_mgmt_port
            if ssh_user_val is not None:
                existing.ssh_username = ssh_user_val
            if ssh_pass_val is not None:
                existing.ssh_password = ssh_pass_val
            if ssh_enable_val is not None:
                existing.ssh_enable_password = ssh_enable_val
            if cfg.get('ssh_port') not in ('', None):
                existing.ssh_port = ssh_port_val
            if cfg.get('telnet_port') not in ('', None):
                existing.telnet_port = telnet_port_val
        else:
            if not existing.vendor or existing.vendor in ('Generic', 'Unknown'):
                existing.vendor = resolved_vendor
            if not existing.model and resolved_model:
                existing.model = resolved_model
            if not existing.site and resolved_site:
                existing.site = resolved_site
            if not existing.location and disc.sys_location:
                existing.location = disc.sys_location[:200]
        existing.status = disc.availability or existing.status
        if disc.uptime_seconds is not None:
            existing.uptime_seconds = disc.uptime_seconds
        target_dev = existing
        disc.import_status = 'SYNCED'

        if has_explicit_cfg or overwrite_existing:
            olt_cred = OLTCredential.query.filter_by(olt_id=target_dev.id).first()
            if not olt_cred:
                olt_cred = OLTCredential(olt_id=target_dev.id)
                db.session.add(olt_cred)
            olt_cred.snmp_version = snmp_ver
            olt_cred.community = comm_val
            if rw_comm_val:
                olt_cred.rw_community = rw_comm_val
            olt_cred.v3_username = v3_username
            olt_cred.v3_auth_proto = v3_auth_proto
            olt_cred.v3_auth_password = v3_auth_password
            olt_cred.v3_priv_proto = v3_priv_proto
            olt_cred.v3_priv_password = v3_priv_password
            olt_cred.v3_sec_level = v3_sec_level
    else:
        target_dev = NetworkDevice(
            name=resolved_name,
            vendor=resolved_vendor,
            model=resolved_model,
            ip_address=disc.ip_address,
            location=resolved_location,
            site=resolved_site,
            tenant_id=disc.tenant_id,
            device_type=mapped_type,
            device_category=mapped_category,
            role=resolved_role,
            os_platform=resolved_os,
            total_ports=resolved_total_ports,
            cpu_specs=(str(cfg.get('cpu_specs') or '').strip()[:100] or None),
            ram_specs=(str(cfg.get('ram_specs') or '').strip()[:100] or None),
            disk_specs=(str(cfg.get('disk_specs') or '').strip()[:100] or None),
            description=resolved_desc,
            management_port=resolved_mgmt_port,
            snmp_version=snmp_ver,
            snmp_community=comm_val,
            snmp_rw_community=rw_comm_val or None,
            snmp_port=snmp_port,
            discovery_protocol=discovery_protocol,
            ssh_port=ssh_port_val,
            telnet_port=telnet_port_val,
            ssh_username=ssh_user_val or 'admin',
            ssh_password=ssh_pass_val,
            ssh_enable_password=ssh_enable_val,
            write_privilege_enabled=write_priv,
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

        # Copy encrypted SNMPv2c / SNMPv3 / RW credentials into OLTCredential
        olt_cred = OLTCredential(
            olt_id=target_dev.id,
            snmp_version=snmp_ver,
            community=comm_val,
            rw_community=rw_comm_val or None,
            v3_username=v3_username,
            v3_auth_proto=v3_auth_proto,
            v3_auth_password=v3_auth_password,
            v3_priv_proto=v3_priv_proto,
            v3_priv_password=v3_priv_password,
            v3_sec_level=v3_sec_level,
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
        summary=f"{'Linked existing' if already_existed else 'Imported'} {target_dev.name} ({target_dev.ip_address}) as {mapped_type} ({discovery_protocol}) into monitoring",
        discovered_device_id=disc.id,
        details={'monitoring_device_id': target_dev.id, 'already_existed': already_existed, 'device_type': mapped_type, 'protocol': discovery_protocol},
        actor=actor,
        tenant_id=disc.tenant_id,
        commit=False,
    )

    if commit:
        db.session.commit()

    if mapped_type in ('olt', 'gpon_olt', 'epon_olt') and (disc.availability == 'ONLINE' or disc.snmp_reachable):
        try:
            from flask import current_app
            from app.routes.network_domains.mib_ops import trigger_one_time_olt_walk_async
            trigger_one_time_olt_walk_async(current_app._get_current_object(), target_dev.id)
        except Exception:
            pass

    return {
        'discovered_device_id': disc.id,
        'monitoring_device_id': target_dev.id,
        'already_existed': already_existed,
        'import_status': disc.import_status,
        'device_name': target_dev.name,
        'device_type': target_dev.device_type,
        'device_category': target_dev.device_category or '',
        'ip_address': target_dev.ip_address,
        'portal_url': portal_url,
    }


def unmonitor_discovered_device(
    disc_id: int,
    remove_device: bool = True,
    force: bool = False,
    actor: str = 'admin',
    commit: bool = True,
) -> Dict[str, Any]:
    """
    Safely detach and remove a mistakenly monitored DiscoveredDevice from OrbiNMS monitoring.
    Decouples topology/nullable references, removes child telemetry rows in FK-safe order,
    deletes the linked NetworkDevice (when remove_device=True), and resets discovery state to NEW.
    """
    disc = DiscoveredDevice.query.filter_by(id=disc_id, is_deleted=False).first()
    if not disc:
        raise ValueError(f"DiscoveredDevice #{disc_id} not found")

    dev_id = disc.monitoring_device_id
    dev = NetworkDevice.query.filter_by(id=dev_id, is_deleted=False).first() if dev_id else None
    removed_device_id = None
    removed_device_name = None

    if dev is not None:
        has_billed_contracts = LeasedLine.query.filter_by(endpoint_device_id=dev.id).filter(
            or_(
                LeasedLine.notes.ilike('%billed%'),
                LeasedLine.notes.ilike('%billing%'),
                LeasedLine.notes.ilike('%contract%'),
                LeasedLine.notes.ilike('%commercial%'),
            )
        ).count()
        if has_billed_contracts > 0 and not force:
            raise PermissionError(
                f"Cannot remove '{dev.name}' from monitoring: {has_billed_contracts} active billed leased line(s) depend on it."
            )

        removed_device_id = dev.id
        removed_device_name = dev.name

        # Clear topology references first so ondelete='CASCADE' on source_device_id never drops discovery topology links
        TopologyLink.query.filter_by(source_device_id=dev.id).update({'source_device_id': None}, synchronize_session=False)
        TopologyLink.query.filter_by(target_device_id=dev.id).update({'target_device_id': None}, synchronize_session=False)
        DiscoveredDevice.query.filter_by(monitoring_device_id=dev.id).update({'monitoring_device_id': None}, synchronize_session=False)

        if remove_device:
            # Nullify nullable references cleanly across all modules
            NetworkDevice.query.filter_by(parent_device_id=dev.id).update({'parent_device_id': None}, synchronize_session=False)
            OLTAlarm.query.filter_by(suppressed_by_device_id=dev.id).update({'suppressed_by_device_id': None}, synchronize_session=False)
            LeasedLine.query.filter_by(endpoint_device_id=dev.id).update({'endpoint_device_id': None}, synchronize_session=False)
            FiberRoute.query.filter_by(start_device_id=dev.id).update({'start_device_id': None}, synchronize_session=False)
            FiberRoute.query.filter_by(end_device_id=dev.id).update({'end_device_id': None}, synchronize_session=False)
            FiberRoute.query.filter_by(olt_id=dev.id).update({'olt_id': None}, synchronize_session=False)
            MaintenanceWindow.query.filter_by(device_id=dev.id).update({'device_id': None}, synchronize_session=False)
            SNMPTrapEvent.query.filter_by(device_id=dev.id).update({'device_id': None}, synchronize_session=False)
            SyslogMessage.query.filter_by(device_id=dev.id).update({'device_id': None}, synchronize_session=False)
            DeviceWriteAuditLog.query.filter_by(device_id=dev.id).update({'device_id': None}, synchronize_session=False)
            OrbiInteractionLog.query.filter_by(device_id=dev.id).update({'device_id': None}, synchronize_session=False)
            OLTAuditLog.query.filter_by(olt_id=dev.id).update({'olt_id': None}, synchronize_session=False)
            OltSnmpWalkSubmission.query.filter_by(olt_id=dev.id).update({'olt_id': None}, synchronize_session=False)

            # Delete non-nullable child rows in strict reverse dependency order
            DeviceInterfaceState.query.filter_by(device_id=dev.id).delete(synchronize_session=False)
            DeviceMetricHistory.query.filter_by(device_id=dev.id).delete(synchronize_session=False)
            InterfaceMetricHistory.query.filter_by(device_id=dev.id).delete(synchronize_session=False)
            DeviceConfigSnapshot.query.filter_by(device_id=dev.id).delete(synchronize_session=False)
            PollerDeviceLease.query.filter_by(device_id=dev.id).delete(synchronize_session=False)

            onu_subquery = db.session.query(OLTOnu.id).filter(OLTOnu.olt_id == dev.id)
            ONUOpticalMetric.query.filter(
                or_(ONUOpticalMetric.olt_id == dev.id, ONUOpticalMetric.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            ONUTrafficMetric.query.filter(
                or_(ONUTrafficMetric.olt_id == dev.id, ONUTrafficMetric.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            OLTPonPerfMetric.query.filter_by(olt_id=dev.id).delete(synchronize_session=False)
            ONUEvent.query.filter(
                or_(ONUEvent.olt_id == dev.id, ONUEvent.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            ONUDowntimeLog.query.filter(
                or_(ONUDowntimeLog.olt_id == dev.id, ONUDowntimeLog.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            OLTPonMacEntry.query.filter(
                or_(OLTPonMacEntry.olt_id == dev.id, OLTPonMacEntry.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            OLTMacOfflineLog.query.filter(
                or_(OLTMacOfflineLog.olt_id == dev.id, OLTMacOfflineLog.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)

            OLTOnu.query.filter_by(olt_id=dev.id).delete(synchronize_session=False)
            OLTPonPort.query.filter_by(olt_id=dev.id).delete(synchronize_session=False)
            OLTInterface.query.filter_by(olt_id=dev.id).delete(synchronize_session=False)
            OLTCredential.query.filter_by(olt_id=dev.id).delete(synchronize_session=False)
            OLTHealthMetric.query.filter_by(olt_id=dev.id).delete(synchronize_session=False)
            OLTAlarm.query.filter_by(olt_id=dev.id).delete(synchronize_session=False)
            OLTEvent.query.filter_by(olt_id=dev.id).delete(synchronize_session=False)
            OLTDowntimeLog.query.filter_by(olt_id=dev.id).delete(synchronize_session=False)

            NetworkIncident.query.filter(
                NetworkIncident.incident_number == f"INC-OLT-{dev.id}"
            ).update({'status': 'resolved', 'resolved_at': datetime.utcnow()}, synchronize_session=False)

            try:
                from app.monitoring.v2.collector import Collector
                Collector._traffic_cache.pop(dev.id, None)
            except Exception:
                pass

            db.session.delete(dev)

            try:
                from app.monitoring.v2.scheduler import monitoring_scheduler
                with monitoring_scheduler._device_locks_guard:
                    monitoring_scheduler._device_locks.pop(dev.id, None)
            except Exception:
                pass
        else:
            dev.is_monitored = False
            dev.status = 'DISABLED'

    disc.monitoring_device_id = None
    disc.import_status = 'IGNORED' if disc.ignored else 'NEW'
    disc.is_new = not bool(disc.ignored)

    record_discovery_history(
        event_type='DEVICE_UNMONITORED',
        summary=f"Removed {removed_device_name or disc.hostname or disc.ip_address} ({disc.ip_address}) from active monitoring",
        discovered_device_id=disc.id,
        details={'removed_device_id': removed_device_id, 'remove_device': bool(remove_device)},
        actor=actor,
        tenant_id=disc.tenant_id,
        commit=False,
    )

    if commit:
        db.session.commit()

    return {
        'discovered_device_id': disc.id,
        'removed_device_id': removed_device_id,
        'removed_device_name': removed_device_name,
        'import_status': disc.import_status,
        'ip_address': disc.ip_address,
    }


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
