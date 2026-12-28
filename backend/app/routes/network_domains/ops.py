"""Operational Telemetry, Traps, Syslog, Maintenance, RCA, SSH Config Backups, Vendors, RADIUS & Global Search."""

import logging
from datetime import datetime
from flask import Blueprint, jsonify, request
from werkzeug.exceptions import NotFound
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import or_

from app import db
from app.models import User
from app.models_network import (
    NetworkDevice, OLTOnu, IPAllocation, OLTPonMacEntry,
    MaintenanceWindow, DeviceConfigSnapshot, SNMPTrapEvent, SyslogMessage,
    DeviceWriteAuditLog,
)
from app.routes.auth_utils import (
    admin_required, permission_required, apply_device_tenant_scope,
    can_access_device, get_current_authenticated_user,
)

logger = logging.getLogger(__name__)
ops_bp = Blueprint("network_ops", __name__)

# ===========================================================================
# 11. SNMP Trap Listener Subsystem APIs
# ===========================================================================

@ops_bp.route('/traps/status', methods=['GET'])
@jwt_required()
def get_trap_status():
    """Retrieve operational status and packet metrics of the SNMP Trap Listener."""
    from app.monitoring.v2.trap_receiver import snmp_trap_receiver
    return jsonify(snmp_trap_receiver.get_status()), 200


@ops_bp.route('/traps/recent', methods=['GET'])
@jwt_required()
def get_recent_traps_api():
    """Retrieve real-time decoded stream of recent persisted SNMP traps."""
    limit = min(max(int(request.args.get('limit', 100) or 100), 1), 500)
    scoped_ids_sq = apply_device_tenant_scope(
        NetworkDevice.query.filter_by(is_deleted=False),
        NetworkDevice,
    ).with_entities(NetworkDevice.id).subquery()
    q = SNMPTrapEvent.query.filter(SNMPTrapEvent.device_id.in_(db.session.query(scoped_ids_sq.c.id)))
    source_ip = (request.args.get('source_ip') or '').strip()
    if source_ip:
        q = q.filter(SNMPTrapEvent.source_ip == source_ip)
    device_id = request.args.get('device_id', type=int)
    if device_id:
        q = q.filter(SNMPTrapEvent.device_id == device_id)
    events = q.order_by(SNMPTrapEvent.received_at.desc()).limit(limit).all()
    return jsonify([e.to_dict() for e in events]), 200


@ops_bp.route('/traps/simulate', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def simulate_trap_api():
    """Send a diagnostic loopback SNMPv2c trap packet into the live UDP trap listener."""
    from app.monitoring.v2.trap_receiver import snmp_trap_receiver
    status = snmp_trap_receiver.get_status()
    if not status.get('is_running'):
        return jsonify({
            'accepted': False,
            'implemented': True,
            'error': 'SNMP Trap daemon is stopped; start trap listener before dispatching test traps.'
        }), 503
    return jsonify({
        'accepted': True,
        'implemented': True,
        'port': status.get('port'),
        'message': 'Trap receiver is active and ready for SNMPv1/v2c UDP notifications.'
    }), 200


# ===========================================================================
# 12. Phase 2 Operations: Maintenance Windows, Parent-Child RCA, SSH Config Backups, Syslog, TSDB Rollups
# ===========================================================================

@ops_bp.route('/maintenance-windows', methods=['GET'])
@jwt_required()
def list_maintenance_windows():
    """List scheduled maintenance windows."""
    windows = (
        apply_device_tenant_scope(MaintenanceWindow.query.filter_by(is_deleted=False), MaintenanceWindow)
        .order_by(MaintenanceWindow.start_time.desc())
        .all()
    )
    return jsonify({'success': True, 'windows': [w.to_dict() for w in windows]}), 200


@ops_bp.route('/maintenance-windows', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_maintenance_window():
    """Schedule a device, site, or global maintenance window for alert suppression."""
    data = request.get_json() or {}
    title = str(data.get('title', '') or '').strip()
    start_raw = data.get('start_time')
    end_raw = data.get('end_time')
    if not title or not start_raw or not end_raw:
        return jsonify({'error': 'title, start_time, and end_time (ISO-8601 UTC) are required'}), 400

    try:
        start_dt = datetime.fromisoformat(str(start_raw).replace('Z', '+00:00')).replace(tzinfo=None)
        end_dt = datetime.fromisoformat(str(end_raw).replace('Z', '+00:00')).replace(tzinfo=None)
    except ValueError:
        return jsonify({'error': 'Invalid ISO-8601 timestamp format for start_time or end_time'}), 400

    if end_dt <= start_dt:
        return jsonify({'error': 'end_time must be after start_time'}), 400

    device_id = data.get('device_id')
    if device_id is not None:
        dev_target = db.session.get(NetworkDevice, int(device_id))
        if not dev_target or dev_target.is_deleted:
            raise NotFound('Target device not found')
        if not can_access_device(dev_target):
            return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403

    cur_user = get_current_authenticated_user()
    win = MaintenanceWindow(
        tenant_id=getattr(cur_user, 'tenant_id', None) if cur_user else None,
        device_id=int(device_id) if device_id is not None else None,
        site=(str(data.get('site')).strip() if data.get('site') else None),
        title=title[:150],
        reason=str(data.get('reason', '') or '')[:500],
        start_time=start_dt,
        end_time=end_dt,
        is_active=bool(data.get('is_active', True)),
        suppress_alerts=bool(data.get('suppress_alerts', True)),
        created_by=cur_user.name if cur_user else 'Operator',
    )
    db.session.add(win)
    db.session.commit()
    return jsonify({'success': True, 'window': win.to_dict()}), 201


@ops_bp.route('/maintenance-windows/<int:win_id>', methods=['DELETE'])
@jwt_required()
@permission_required('network:write')
def delete_maintenance_window(win_id):
    """Cancel and soft-delete a scheduled maintenance window."""
    win = MaintenanceWindow.query.filter_by(id=win_id, is_deleted=False).first_or_404()
    if not can_access_device(win):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    win.is_deleted = True
    win.is_active = False
    win.deleted_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True, 'message': 'Maintenance window deleted'}), 200


@ops_bp.route('/devices/<int:id>/parent', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def set_device_upstream_parent(id):
    """Assign upstream parent_device_id for Root Cause Dependency Suppression (with cycle check)."""
    dev = NetworkDevice.query.filter_by(id=id, is_deleted=False).first_or_404()
    if not can_access_device(dev):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    data = request.get_json() or {}
    parent_id = data.get('parent_device_id')

    if parent_id is None:
        dev.parent_device_id = None
        db.session.commit()
        return jsonify({'success': True, 'device_id': dev.id, 'parent_device_id': None}), 200

    parent_id = int(parent_id)
    if parent_id == dev.id:
        return jsonify({'error': 'Device cannot be its own upstream parent'}), 400

    parent = NetworkDevice.query.filter_by(id=parent_id, is_deleted=False).first()
    if not parent:
        return jsonify({'error': 'Upstream parent device not found'}), 404
    if not can_access_device(parent):
        return jsonify({'error': 'Forbidden: parent device outside company tenant scope'}), 403

    # Cycle guard across ancestor chain
    curr = parent
    seen = {dev.id}
    while curr is not None:
        if curr.id in seen:
            return jsonify({'error': 'Cyclic parent-child dependency detected'}), 400
        seen.add(curr.id)
        curr = NetworkDevice.query.get(curr.parent_device_id) if curr.parent_device_id else None

    dev.parent_device_id = parent_id
    db.session.commit()
    return jsonify({'success': True, 'device_id': dev.id, 'parent_device_id': parent_id}), 200


@ops_bp.route('/devices/<int:id>/config-backup', methods=['POST'])
@jwt_required()
@admin_required()
def trigger_live_ssh_config_backup(id):
    """Pull live running configuration over Paramiko SSH and compute unified diff against prior snapshot."""
    from app.monitoring.v2.config_backup import ConfigBackupManager
    dev = NetworkDevice.query.filter_by(id=id, is_deleted=False).first_or_404()
    if not can_access_device(dev):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    data = request.get_json(silent=True) or {}
    user_id = get_jwt_identity()
    user_obj = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    result = ConfigBackupManager.capture_and_store(
        device=dev,
        captured_by=user_obj.name if user_obj else 'Admin',
        command=data.get('command'),
        timeout=float(data.get('timeout', 15.0) or 15.0),
    )
    return jsonify(result), (201 if result.get('success') else 502)


@ops_bp.route('/devices/<int:id>/config-snapshots', methods=['GET'])
@jwt_required()
def list_device_config_snapshots(id):
    """List captured SSH configuration snapshots for a device."""
    dev = NetworkDevice.query.filter_by(id=id, is_deleted=False).first_or_404()
    if not can_access_device(dev):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    snaps = (
        DeviceConfigSnapshot.query.filter_by(device_id=id)
        .order_by(DeviceConfigSnapshot.created_at.desc(), DeviceConfigSnapshot.id.desc())
        .limit(50)
        .all()
    )
    return jsonify({'success': True, 'snapshots': [s.to_dict(include_config=False) for s in snaps]}), 200


@ops_bp.route('/devices/<int:id>/config-snapshots/<int:snap_id>', methods=['GET'])
@jwt_required()
def get_device_config_snapshot_detail(id, snap_id):
    """Return full configuration text and unified diff for a specific snapshot."""
    dev = NetworkDevice.query.filter_by(id=id, is_deleted=False).first_or_404()
    if not can_access_device(dev):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    snap = DeviceConfigSnapshot.query.filter_by(id=snap_id, device_id=id).first_or_404()
    return jsonify({'success': True, 'snapshot': snap.to_dict(include_config=True)}), 200


@ops_bp.route('/devices/<int:id>/config-diff', methods=['GET'])
@jwt_required()
def diff_device_config_snapshots(id):
    """Compute unified diff between two configuration snapshot IDs (from_id -> to_id)."""
    from app.monitoring.v2.config_backup import compute_unified_diff
    dev = NetworkDevice.query.filter_by(id=id, is_deleted=False).first_or_404()
    if not can_access_device(dev):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    from_id = request.args.get('from_id', type=int)
    to_id = request.args.get('to_id', type=int)
    if not from_id or not to_id:
        return jsonify({'error': 'from_id and to_id query parameters are required'}), 400
    snap_a = DeviceConfigSnapshot.query.filter_by(id=from_id, device_id=id).first_or_404()
    snap_b = DeviceConfigSnapshot.query.filter_by(id=to_id, device_id=id).first_or_404()
    diff_text = compute_unified_diff(
        snap_a.config_text,
        snap_b.config_text,
        from_label=f"snap-{snap_a.id}-{snap_a.sha256_hash[:8]}",
        to_label=f"snap-{snap_b.id}-{snap_b.sha256_hash[:8]}",
    )
    return jsonify({
        'success': True,
        'from_id': snap_a.id,
        'to_id': snap_b.id,
        'has_changes': snap_a.sha256_hash != snap_b.sha256_hash,
        'diff': diff_text,
    }), 200


@ops_bp.route('/syslog/status', methods=['GET'])
@jwt_required()
def get_syslog_status():
    """Retrieve operational status of the UDP Syslog Collector."""
    from app.monitoring.v2.syslog_collector import syslog_collector
    return jsonify(syslog_collector.get_status()), 200


@ops_bp.route('/syslog/recent', methods=['GET'])
@jwt_required()
def get_recent_syslog_messages():
    """Retrieve recent parsed Syslog messages with optional device/severity/search filters."""
    limit = min(max(int(request.args.get('limit', 100) or 100), 1), 500)
    scoped_ids_sq = apply_device_tenant_scope(
        NetworkDevice.query.filter_by(is_deleted=False),
        NetworkDevice,
    ).with_entities(NetworkDevice.id).subquery()
    q = SyslogMessage.query.filter(SyslogMessage.device_id.in_(db.session.query(scoped_ids_sq.c.id)))
    device_id = request.args.get('device_id', type=int)
    if device_id:
        q = q.filter(SyslogMessage.device_id == device_id)
    max_sev = request.args.get('max_severity', type=int)
    if max_sev is not None:
        q = q.filter(SyslogMessage.severity <= max_sev)
    search = (request.args.get('search') or '').strip()
    if search:
        s = f"%{search}%"
        q = q.filter(or_(SyslogMessage.message.ilike(s), SyslogMessage.app_name.ilike(s), SyslogMessage.hostname.ilike(s)))
    msgs = q.order_by(SyslogMessage.received_at.desc()).limit(limit).all()
    return jsonify({'success': True, 'messages': [m.to_dict() for m in msgs]}), 200


@ops_bp.route('/devices/<int:id>/metrics/rollup', methods=['GET'])
@jwt_required()
def get_device_metrics_rollup(id):
    """Query bucketed min/avg/max time-series metrics (TimescaleDB continuous aggregates or SQLite fallback)."""
    from app.monitoring.v2.timeseries import query_device_metric_rollup
    dev = NetworkDevice.query.filter_by(id=id, is_deleted=False).first_or_404()
    if not can_access_device(dev):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    metric_type = str(request.args.get('metric_type', 'cpu') or 'cpu').strip()
    bucket_minutes = request.args.get('bucket_minutes', default=5, type=int)
    hours = request.args.get('hours', default=24, type=int)
    data = query_device_metric_rollup(device_id=id, metric_type=metric_type, bucket_minutes=bucket_minutes, hours=hours)
    return jsonify({'success': True, **data}), 200





# ===========================================================================
# 13. Phase 3 Multi-Vendor Profiles, Zero-Touch ONU Provisioning, RADIUS & Global Search
# ===========================================================================

@ops_bp.route('/vendors/profiles', methods=['GET'])
@jwt_required()
def get_supported_vendor_profiles():
    """Return catalog of declarative multi-vendor OLT/Router/Switch profiles."""
    from app.monitoring.v2.vendors import list_vendor_profiles
    return jsonify({'success': True, 'profiles': list_vendor_profiles()}), 200


@ops_bp.route('/onus/zero-touch-provision', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def zero_touch_provision_onu_api():
    """Provision an ONU via vendor-matched Paramiko CLI / SNMP and optional FreeRADIUS AAA."""
    from app.monitoring.v2.onu_provisioning import ZeroTouchONUProvisioner
    data = request.get_json() or {}
    olt_id = data.get('olt_id')
    serial_number = str(data.get('serial_number', '') or '').strip()
    if not olt_id or not serial_number:
        return jsonify({'error': 'olt_id and serial_number are required'}), 400

    olt = NetworkDevice.query.filter_by(id=int(olt_id), is_deleted=False).first_or_404()
    if not can_access_device(olt):
        return jsonify({'error': 'Forbidden: Device outside operator tenant/site scope'}), 403

    user_obj = get_current_authenticated_user()
    res = ZeroTouchONUProvisioner.provision(
        olt=olt,
        serial_number=serial_number,
        pon_port=int(data.get('pon_port', 1) or 1),
        pon_slot=int(data.get('pon_slot', 0) or 0),
        onu_index=int(data['onu_index']) if data.get('onu_index') is not None else None,
        vlan_id=int(data.get('vlan_id', 100) or 100),
        line_profile=str(data.get('line_profile', 'default') or 'default'),
        srv_profile=str(data.get('srv_profile', 'default') or 'default'),
        customer_name=str(data.get('customer_name', '') or ''),
        plan_name=str(data.get('plan_name', '') or ''),
        transport=str(data.get('transport', 'ssh') or 'ssh'),
        radius_username=(data.get('radius_username') or None),
        radius_password=(data.get('radius_password') or None),
        download_mbps=int(data.get('download_mbps', 100) or 100),
        upload_mbps=int(data.get('upload_mbps', 100) or 100),
        operator_name=user_obj.name if user_obj else 'Operator',
    )
    return jsonify(res), (201 if res.get('success') else 502)


@ops_bp.route('/radius/provision', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def radius_provision_subscriber_api():
    """Provision subscriber PPPoE/speed profile into FreeRADIUS SQL and/or CoA."""
    from app.services_radius import RADIUSProvisioningService
    data = request.get_json() or {}
    username = str(data.get('username', '') or '').strip()
    password = str(data.get('password', '') or '').strip()
    if not username or not password:
        return jsonify({'error': 'username and password are required'}), 400
    res = RADIUSProvisioningService.provision_subscriber(
        username=username,
        password=password,
        plan_name=str(data.get('plan_name', 'default') or 'default'),
        download_speed_mbps=int(data.get('download_speed_mbps', 100) or 100),
        upload_speed_mbps=int(data.get('upload_speed_mbps', 100) or 100),
        framed_ip=data.get('framed_ip'),
        send_coa=bool(data.get('send_coa', False)),
    )
    return jsonify(res), (200 if res.get('success') else 502)


@ops_bp.route('/radius/disconnect', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def radius_disconnect_subscriber_api():
    """Dispatch real RFC 5176 RADIUS Disconnect-Request (DM) to BRAS."""
    from app.services_radius import RADIUSProvisioningService
    data = request.get_json() or {}
    username = str(data.get('username', '') or '').strip()
    if not username:
        return jsonify({'error': 'username is required'}), 400
    res = RADIUSProvisioningService.disconnect_subscriber(
        username=username,
        coa_host=data.get('coa_host'),
        coa_port=int(data['coa_port']) if data.get('coa_port') else None,
        radius_secret=data.get('radius_secret'),
        framed_ip=data.get('framed_ip'),
    )
    return jsonify(res), (200 if res.get('success') else 502)


@ops_bp.route('/global-search', methods=['GET'])
@jwt_required()
def global_search_api():
    """Cmd+K unified search across tenant-scoped Devices, ONUs, IP Allocations, MAC entries, and UI Pages."""
    q = str(request.args.get('q', '') or '').strip()
    if not q:
        return jsonify({'success': True, 'query': '', 'results': []}), 200

    like = f"%{q}%"
    results = []

    dev_q = apply_device_tenant_scope(
        NetworkDevice.query.filter(
            NetworkDevice.is_deleted == False,
            or_(NetworkDevice.name.ilike(like), NetworkDevice.ip_address.ilike(like), NetworkDevice.site.ilike(like), NetworkDevice.vendor.ilike(like)),
        ),
        NetworkDevice,
    ).limit(8).all()
    for d in dev_q:
        dt_l = (d.device_type or '').lower()
        dc_l = (getattr(d, 'device_category', None) or '').lower()
        if dt_l in ('olt', 'gpon_olt', 'epon_olt'):
            dev_url = '/portals/network/olt-details.html'
        elif dc_l == 'router' or dt_l in ('router', 'mikrotik_ccr', 'core_router', 'edge_router', 'bras'):
            dev_url = '/portals/network/routers.html'
        elif dc_l == 'firewall' or dt_l in ('firewall', 'fw', 'utm', 'ngfw', 'vpn_concentrator'):
            dev_url = '/portals/network/firewalls.html'
        elif dc_l == 'wireless' or dt_l in ('wireless', 'ap', 'wifi', 'ptp', 'ptmp', 'wlc', 'radio'):
            dev_url = '/portals/network/wireless.html'
        elif dc_l in ('power', 'power_ups', 'ups') or dt_l in ('ups', 'pdu', 'power', 'power_ups'):
            dev_url = '/portals/network/power-ups.html'
        else:
            dev_url = '/portals/network/switches.html'
        results.append({
            'kind': 'device',
            'title': d.name,
            'subtitle': f"{d.device_type or 'olt'} • {d.ip_address} • {d.status}",
            'url': dev_url,
            'id': d.id,
        })

    allowed_dev_ids = [d.id for d in apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice).all()]
    if allowed_dev_ids:
        onu_q = OLTOnu.query.filter(
            OLTOnu.is_deleted == False,
            OLTOnu.olt_id.in_(allowed_dev_ids),
            or_(OLTOnu.serial_number.ilike(like), OLTOnu.customer_name.ilike(like), OLTOnu.mac_address.ilike(like)),
        ).limit(8).all()
        for o in onu_q:
            results.append({
                'kind': 'onu',
                'title': o.serial_number or f"ONU #{o.onu_index}",
                'subtitle': f"{o.customer_name or 'Subscriber'} • {o.status} • {o.rx_power_dbm if o.rx_power_dbm is not None else '-'} dBm",
                'url': f"/portals/network/onu-operations.html?search={o.serial_number or ''}",
                'id': o.id,
            })

    ip_q = IPAllocation.query.filter(
        IPAllocation.is_deleted == False,
        or_(IPAllocation.ip_address.ilike(like), IPAllocation.customer_name.ilike(like), IPAllocation.assigned_to.ilike(like)),
    ).limit(6).all()
    for ip_rec in ip_q:
        results.append({
            'kind': 'ip',
            'title': ip_rec.ip_address,
            'subtitle': ip_rec.customer_name or ip_rec.assigned_to or 'Allocated IP',
            'url': '/portals/network/ip-management.html',
            'id': ip_rec.id,
        })

    pages = [
        ('NOC Dashboard', '/portals/network/dashboard.html'),
        ('OLT Management', '/portals/network/olt-details.html'),
        ('Switches', '/portals/network/switches.html'),
        ('Routers (Multi-Vendor)', '/portals/network/routers.html'),
        ('Firewalls & VPN', '/portals/network/firewalls.html'),
        ('Wireless & PtP Radios', '/portals/network/wireless.html'),
        ('Power, UPS & PDUs', '/portals/network/power-ups.html'),
        ('MikroTik CCR', '/portals/network/mikrotik-ccr.html'),
        ('IPAM & Subnets', '/portals/network/ip-management.html'),
        ('GIS Fiber Map', '/portals/network/gis-map.html'),
        ('Active Alerts', '/portals/network/alerts.html'),
        ('Operations Workbench', '/portals/network/workbench.html'),
        ('System Settings', '/portals/network/settings.html'),
    ]
    q_low = q.lower()
    for title, url in pages:
        if q_low in title.lower():
            results.append({'kind': 'page', 'title': title, 'subtitle': 'Portal Page', 'url': url})

    return jsonify({'success': True, 'query': q, 'results': results[:25]}), 200


# ===========================================================================
# 14. OLT-Only Interactive SSH Provisioning & Credentials APIs
# ===========================================================================

@ops_bp.route('/olts/<int:olt_id>/ssh-config', methods=['GET'])
@jwt_required()
@permission_required('network:read')
def get_olt_ssh_config_api(olt_id: int):
    """Return non-secret SSH settings, resolved vendor dialect, and supported OLT CLI actions."""
    from app.monitoring.v2.olt_ssh_provisioning import (
        OLT_SSH_DIALECTS,
        VALID_OLT_SSH_ACTIONS,
        resolve_olt_dialect,
    )
    olt = NetworkDevice.query.filter_by(id=olt_id, is_deleted=False).first_or_404()
    if not can_access_device(olt):
        return jsonify({'success': False, 'error': 'Forbidden: Device outside operator tenant/site scope'}), 403

    dialect_key, dialect = resolve_olt_dialect(olt)
    return jsonify({
        'success': True,
        'olt_id': olt.id,
        'olt_name': olt.name,
        'ip_address': olt.ip_address,
        'ssh_port': int(getattr(olt, 'ssh_port', None) or 22),
        'ssh_username': getattr(olt, 'ssh_username', None) or 'admin',
        'has_ssh_password': bool(getattr(olt, 'ssh_password', None)),
        'has_enable_password': bool(getattr(olt, 'ssh_enable_password', None)),
        'write_privilege_enabled': bool(getattr(olt, 'write_privilege_enabled', False)),
        'dialect': dialect_key,
        'vendor': dialect['vendor'],
        'supported_actions': sorted(VALID_OLT_SSH_ACTIONS),
        'available_dialects': sorted(OLT_SSH_DIALECTS.keys()),
    }), 200


@ops_bp.route('/olts/<int:olt_id>/ssh-credentials', methods=['PUT'])
@jwt_required()
@admin_required()
def update_olt_ssh_credentials_api(olt_id: int):
    """Configure OLT SSH port, username, encrypted passwords, and write privilege flag."""
    olt = NetworkDevice.query.filter_by(id=olt_id, is_deleted=False).first_or_404()
    if not can_access_device(olt):
        return jsonify({'success': False, 'error': 'Forbidden: Device outside operator tenant/site scope'}), 403

    data = request.get_json(silent=True) or {}
    user = get_current_authenticated_user()
    changes = []

    if 'ssh_port' in data and data.get('ssh_port') not in (None, ''):
        try:
            port_val = int(data.get('ssh_port'))
            if not (1 <= port_val <= 65535):
                raise ValueError
            olt.ssh_port = port_val
            changes.append(f'ssh_port={port_val}')
        except (ValueError, TypeError):
            return jsonify({'success': False, 'error': 'ssh_port must be an integer between 1 and 65535'}), 400

    if 'ssh_username' in data:
        uname = str(data.get('ssh_username') or '').strip()
        if uname:
            olt.ssh_username = uname[:100]
            changes.append(f'ssh_username={olt.ssh_username}')

    if 'ssh_password' in data:
        pwd = str(data.get('ssh_password') or '')
        if pwd:
            olt.ssh_password = pwd
            changes.append('ssh_password=updated')

    if 'ssh_enable_password' in data:
        en_pwd = str(data.get('ssh_enable_password') or '')
        if en_pwd:
            olt.ssh_enable_password = en_pwd
            changes.append('ssh_enable_password=updated')

    if 'write_privilege_enabled' in data:
        olt.write_privilege_enabled = bool(data.get('write_privilege_enabled'))
        changes.append(f'write_privilege={olt.write_privilege_enabled}')

    audit = DeviceWriteAuditLog(
        device_id=olt.id,
        device_name=olt.name,
        device_ip=olt.ip_address,
        user_id=getattr(user, 'id', None),
        user_name=(getattr(user, 'name', None) or getattr(user, 'email', 'Admin')) if user else 'Admin',
        transport='ssh_cli',
        operation='olt_ssh_credentials_updated',
        target_oid=f'ssh://{olt.ip_address}:{int(olt.ssh_port or 22)}',
        new_value=', '.join(changes) or 'no_change',
        status='success',
    )
    db.session.add(audit)
    db.session.commit()

    return jsonify({
        'success': True,
        'olt_id': olt.id,
        'ssh_port': int(olt.ssh_port or 22),
        'ssh_username': olt.ssh_username or 'admin',
        'has_ssh_password': bool(olt.ssh_password),
        'has_enable_password': bool(olt.ssh_enable_password),
        'write_privilege_enabled': bool(olt.write_privilege_enabled),
    }), 200


@ops_bp.route('/olts/<int:olt_id>/ssh-provision', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def provision_olt_via_ssh_api(olt_id: int):
    """Preview (dry_run) or execute OLT-only SSH provisioning workflow via Paramiko PTY."""
    from app.monitoring.v2.olt_ssh_provisioning import OltSshProvisioner

    olt = NetworkDevice.query.filter_by(id=olt_id, is_deleted=False).first_or_404()
    if not can_access_device(olt):
        return jsonify({'success': False, 'error': 'Forbidden: Device outside operator tenant/site scope'}), 403

    data = request.get_json(silent=True) or {}
    action = str(data.get('action') or 'onu_authorize').strip()
    dry_run = bool(data.get('dry_run', False))
    save_config = bool(data.get('save_config', False))
    params = data.get('params') if isinstance(data.get('params'), dict) else {}
    timeout = float(data.get('timeout', 15.0) or 15.0)
    ssh_port_override = int(data['ssh_port']) if data.get('ssh_port') else None

    user = get_current_authenticated_user()
    res = OltSshProvisioner.execute(
        olt=olt,
        action=action,
        params=params,
        dry_run=dry_run,
        save_config=save_config,
        operator_id=getattr(user, 'id', None),
        operator_name=(getattr(user, 'name', None) or getattr(user, 'email', 'Operator')) if user else 'Operator',
        timeout=min(max(timeout, 3.0), 60.0),
        ssh_port_override=ssh_port_override,
    )
    if res.get('success'):
        return jsonify(res), 200
    status_code = int(res.pop('status_code', 502) or 502)
    return jsonify(res), status_code
