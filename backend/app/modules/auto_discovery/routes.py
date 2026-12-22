"""REST API Blueprint for Automatic Network Discovery & Topology Engine (/api/auto-discovery)."""

from datetime import datetime, timedelta
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func, or_

from app import db
from app.models_network import TopologyLink
from app.routes.auth_utils import (
    auth_or_apikey_required,
    get_current_authenticated_user,
    is_global_tenant_user,
)
from .device_synchronizer import (
    import_discovered_device,
    import_discovered_devices_bulk,
    reclassify_monitoring_device,
    resolve_monitoring_portal_meta,
    unmonitor_discovered_device,
)
from .discovery_controller import discovery_controller, rescan_discovered_device
from .discovery_scheduler import discovery_scheduler
from .discovery_tasks import launch_discovery_job
from .discovery_utils import record_discovery_history, verify_authorized_scope
from .models import (
    DiscoveredDevice,
    DiscoveryCredential,
    DiscoveryHistory,
    DiscoveryJob,
    DiscoverySubnet,
)
from .schemas import (
    ValidationError,
    validate_bulk_import_payload,
    validate_credential_payload,
    validate_start_discovery_payload,
    validate_subnet_payload,
)
from .topology_builder import correlate_and_build_topology, get_cytoscape_topology

auto_discovery_bp = Blueprint('auto_discovery', __name__)


def _tenant_for_user():
    user = get_current_authenticated_user()
    if user and not is_global_tenant_user(user):
        return getattr(user, 'tenant_id', None)
    return None


def _actor_name():
    user = get_current_authenticated_user()
    if user:
        return getattr(user, 'email', None) or getattr(user, 'name', None) or 'admin'
    ident = get_jwt_identity()
    return str(ident) if ident else 'api'


@auto_discovery_bp.route('/overview', methods=['GET'])
@auth_or_apikey_required('network:read')
def get_discovery_overview():
    """Overview KPI counters for Discovery Dashboard HUD."""
    tenant_id = _tenant_for_user()
    dq = DiscoveredDevice.query.filter_by(is_deleted=False, ignored=False)
    iq = DiscoveredDevice.query.filter_by(is_deleted=False, ignored=True)
    jq = DiscoveryJob.query.filter_by(is_deleted=False)
    if tenant_id is not None:
        dq = dq.filter(or_(DiscoveredDevice.tenant_id == tenant_id, DiscoveredDevice.tenant_id.is_(None)))
        iq = iq.filter(or_(DiscoveredDevice.tenant_id == tenant_id, DiscoveredDevice.tenant_id.is_(None)))
        jq = jq.filter(or_(DiscoveryJob.tenant_id == tenant_id, DiscoveryJob.tenant_id.is_(None)))

    devices = dq.all()
    total = len(devices)
    online = sum(1 for d in devices if d.availability == 'ONLINE')
    offline = sum(1 for d in devices if d.availability == 'OFFLINE')
    new_cnt = sum(1 for d in devices if d.import_status == 'NEW')
    unknown_cnt = sum(1 for d in devices if (d.device_type or '') == 'Unknown Device')
    vendors = sorted({d.vendor for d in devices if d.vendor and d.vendor != 'Unknown'})

    total_links = TopologyLink.query.filter_by(is_deleted=False).count()
    confirmed_links = TopologyLink.query.filter_by(is_deleted=False, is_confirmed=True).count()
    active_jobs = jq.filter(DiscoveryJob.status.in_(['PENDING', 'RUNNING', 'PAUSED'])).count()
    last_job = jq.order_by(DiscoveryJob.created_at.desc()).first()

    return jsonify({
        'success': True,
        'overview': {
            'total_devices': total,
            'online_devices': online,
            'offline_devices': offline,
            'new_devices': new_cnt,
            'ignored_devices': iq.count(),
            'unknown_devices': unknown_cnt,
            'vendors_count': len(vendors),
            'vendors': vendors,
            'total_connections': total_links,
            'confirmed_connections': confirmed_links,
            'active_jobs': active_jobs,
            'last_discovery_at': last_job.completed_at.isoformat() if (last_job and last_job.completed_at) else (
                last_job.created_at.isoformat() if last_job else None
            ),
        },
    }), 200


@auto_discovery_bp.route('/start', methods=['POST'])
@auth_or_apikey_required('network:write')
def start_discovery_job():
    """Validate target scope & credentials, create persistent DiscoveryJob, and launch background scan."""
    data = request.get_json(silent=True) or {}
    try:
        cfg = validate_start_discovery_payload(data)
    except ValidationError as ve:
        return jsonify({'success': False, 'error': ve.message}), ve.status_code

    tenant_id = _tenant_for_user()
    auth_subnets = DiscoverySubnet.query.filter_by(is_authorized=True, is_deleted=False).all()
    auth_cidrs = [s.cidr for s in auth_subnets]

    # Enforce authorized scope boundary (RFC1918/CGNAT/loopback allowed OR explicit authorized subnet required for external IPs)
    scope_ok, blocked_ips = verify_authorized_scope(cfg['expanded_ips'], auth_cidrs, allow_rfc1918=True)
    if not scope_ok:
        return jsonify({
            'success': False,
            'error': 'Unauthorized target IP(s) outside approved discovery scope',
            'blocked_sample': blocked_ips[:5],
        }), 403

    scope_key = tenant_id or 'global'
    # Auto-register valid internal/approved CIDR targets for tracking
    for tok in cfg['targets']:
        if '/' in tok:
            existing_sub = DiscoverySubnet.query.filter_by(cidr=tok, scope_key=scope_key, is_deleted=False).first()
            if not existing_sub:
                db.session.add(DiscoverySubnet(
                    cidr=tok,
                    name=tok,
                    site=cfg['site'],
                    tenant_id=tenant_id,
                    scope_key=scope_key,
                    source='manual',
                    credential_id=cfg['credential_id'],
                    is_authorized=True,
                ))

    next_run = None
    if cfg['schedule_interval_minutes']:
        next_run = datetime.utcnow() + timedelta(minutes=cfg['schedule_interval_minutes'])

    user = get_current_authenticated_user()
    job = DiscoveryJob(
        name=cfg['name'],
        snmp_version=cfg['snmp_version'],
        credential_id=cfg['credential_id'],
        timeout_sec=cfg['timeout_sec'],
        retries=cfg['retries'],
        max_concurrency=cfg['max_concurrency'],
        schedule_cron=cfg['schedule_cron'],
        schedule_interval_minutes=cfg['schedule_interval_minutes'],
        next_run_at=next_run,
        auto_expand_subnets=cfg['auto_expand_subnets'],
        site=cfg['site'],
        tenant_id=tenant_id,
        created_by=getattr(user, 'id', None) if user else None,
        total_ips=len(cfg['expanded_ips']),
        status='PENDING',
        current_phase='QUEUED',
    )
    job.targets = cfg['targets']
    job.scan_methods = cfg['scan_methods']
    policy = dict(cfg['auto_import_policy'] or {})
    if data.get('reinclude_ignored'):
        policy['reinclude_ignored'] = True
    job.auto_import_policy = policy

    db.session.add(job)
    db.session.commit()

    app_obj = current_app._get_current_object()
    if cfg['run_sync']:
        res = launch_discovery_job(app_obj, job.id, inline_community=cfg['inline_community'], run_sync=True)
        return jsonify({'success': True, 'job': res}), 200

    launch_discovery_job(app_obj, job.id, inline_community=cfg['inline_community'], run_sync=False)
    return jsonify({'success': True, 'job': job.to_dict()}), 202


@auto_discovery_bp.route('/jobs', methods=['GET'])
@auth_or_apikey_required('network:read')
def list_discovery_jobs():
    tenant_id = _tenant_for_user()
    q = DiscoveryJob.query.filter_by(is_deleted=False)
    if tenant_id is not None:
        q = q.filter(or_(DiscoveryJob.tenant_id == tenant_id, DiscoveryJob.tenant_id.is_(None)))
    limit = max(1, min(100, int(request.args.get('limit', 25) or 25)))
    jobs = q.order_by(DiscoveryJob.created_at.desc()).limit(limit).all()
    return jsonify({'success': True, 'jobs': [j.to_dict() for j in jobs]}), 200


@auto_discovery_bp.route('/jobs/<int:job_id>', methods=['GET'])
@auth_or_apikey_required('network:read')
def get_discovery_job(job_id):
    job = DiscoveryJob.query.filter_by(id=job_id, is_deleted=False).first_or_404()
    return jsonify({'success': True, 'job': job.to_dict()}), 200


@auto_discovery_bp.route('/jobs/<int:job_id>/pause', methods=['POST'])
@auth_or_apikey_required('network:write')
def pause_discovery_job(job_id):
    job = DiscoveryJob.query.filter_by(id=job_id, is_deleted=False).first_or_404()
    signaled = discovery_controller.pause_job(job.id)
    if signaled:
        job.status = 'PAUSED'
        job.current_phase = 'PAUSED'
        db.session.commit()
        discovery_controller.emit_progress(job)
    return jsonify({'success': True, 'signaled': signaled, 'job': job.to_dict()}), 200


@auto_discovery_bp.route('/jobs/<int:job_id>/resume', methods=['POST'])
@auth_or_apikey_required('network:write')
def resume_discovery_job(job_id):
    job = DiscoveryJob.query.filter_by(id=job_id, is_deleted=False).first_or_404()
    if discovery_controller.resume_job(job.id):
        job.status = 'RUNNING'
        db.session.commit()
        discovery_controller.emit_progress(job)
        return jsonify({'success': True, 'job': job.to_dict()}), 200
    # Re-launch if job was INTERRUPTED by server restart
    if job.status in ('INTERRUPTED', 'PAUSED', 'FAILED'):
        launch_discovery_job(current_app._get_current_object(), job.id)
        return jsonify({'success': True, 'restarted': True, 'job': job.to_dict()}), 202
    return jsonify({'success': True, 'job': job.to_dict()}), 200


@auto_discovery_bp.route('/jobs/<int:job_id>/cancel', methods=['POST'])
@auth_or_apikey_required('network:write')
def cancel_discovery_job(job_id):
    job = DiscoveryJob.query.filter_by(id=job_id, is_deleted=False).first_or_404()
    signaled = discovery_controller.cancel_job(job.id)
    if job.status in ('PENDING', 'RUNNING', 'PAUSED', 'INTERRUPTED'):
        job.status = 'CANCELLED'
        job.current_phase = 'CANCELLED'
        job.completed_at = datetime.utcnow()
        record_discovery_history('JOB_CANCELLED', f"Job '{job.name}' cancelled by {_actor_name()}", job_id=job.id, actor=_actor_name(), tenant_id=job.tenant_id)
        db.session.commit()
        discovery_controller.emit_completed(job)
    return jsonify({'success': True, 'signaled': signaled, 'job': job.to_dict()}), 200


@auto_discovery_bp.route('/devices', methods=['GET'])
@auth_or_apikey_required('network:read')
def list_discovered_devices():
    """List discovered devices with search, multi-filter, sort, and pagination."""
    tenant_id = _tenant_for_user()
    q = DiscoveredDevice.query.filter_by(is_deleted=False)
    if tenant_id is not None:
        q = q.filter(or_(DiscoveredDevice.tenant_id == tenant_id, DiscoveredDevice.tenant_id.is_(None)))

    include_ignored = str(request.args.get('include_ignored', 'false')).lower() == 'true'
    import_status_filter = (request.args.get('import_status') or '').strip().upper()
    if import_status_filter == 'IGNORED':
        include_ignored = True
    if not include_ignored:
        q = q.filter(DiscoveredDevice.ignored.is_(False))

    if request.args.get('vendor'):
        q = q.filter(DiscoveredDevice.vendor.ilike(request.args['vendor'].strip()))
    if request.args.get('device_type'):
        q = q.filter(DiscoveredDevice.device_type.ilike(request.args['device_type'].strip()))
    if request.args.get('availability'):
        q = q.filter(DiscoveredDevice.availability == request.args['availability'].strip().upper())
    if request.args.get('snmp_status'):
        q = q.filter(DiscoveredDevice.snmp_status == request.args['snmp_status'].strip().upper())
    if request.args.get('import_status'):
        q = q.filter(DiscoveredDevice.import_status == request.args['import_status'].strip().upper())
    if request.args.get('subnet'):
        q = q.filter(DiscoveredDevice.subnet_cidr == request.args['subnet'].strip())

    search = (request.args.get('search') or '').strip()
    if search:
        like_pat = f"%{search}%"
        q = q.filter(or_(
            DiscoveredDevice.hostname.ilike(like_pat),
            DiscoveredDevice.sys_name.ilike(like_pat),
            DiscoveredDevice.ip_address.ilike(like_pat),
            DiscoveredDevice.mac_address.ilike(like_pat),
            DiscoveredDevice.vendor.ilike(like_pat),
            DiscoveredDevice.model.ilike(like_pat),
        ))

    sort_by = (request.args.get('sort_by') or 'last_discovered_at').strip()
    sort_dir = (request.args.get('sort_dir') or 'desc').strip().lower()
    sort_cols = {
        'hostname': DiscoveredDevice.hostname,
        'ip_address': DiscoveredDevice.ip_address,
        'vendor': DiscoveredDevice.vendor,
        'model': DiscoveredDevice.model,
        'device_type': DiscoveredDevice.device_type,
        'availability': DiscoveredDevice.availability,
        'snmp_status': DiscoveredDevice.snmp_status,
        'last_discovered_at': DiscoveredDevice.last_discovered_at,
    }
    col = sort_cols.get(sort_by, DiscoveredDevice.last_discovered_at)
    q = q.order_by(col.asc() if sort_dir == 'asc' else col.desc())

    page = max(1, int(request.args.get('page', 1) or 1))
    per_page = max(5, min(200, int(request.args.get('per_page', 25) or 25)))
    total = q.count()
    items = q.offset((page - 1) * per_page).limit(per_page).all()

    mon_ids = [d.monitoring_device_id for d in items if d.monitoring_device_id]
    mon_map = {}
    if mon_ids:
        from app.models_network import NetworkDevice
        for m in NetworkDevice.query.filter(NetworkDevice.id.in_(mon_ids)).all():
            mon_map[m.id] = m

    devices_payload = []
    for d in items:
        row = d.to_dict(include_details=False)
        if d.monitoring_device_id:
            row.update(resolve_monitoring_portal_meta(mon_map.get(d.monitoring_device_id)))
        devices_payload.append(row)

    return jsonify({
        'success': True,
        'devices': devices_payload,
        'pagination': {
            'page': page,
            'per_page': per_page,
            'total': total,
            'pages': max(1, (total + per_page - 1) // per_page),
        },
    }), 200


@auto_discovery_bp.route('/devices/<int:device_id>', methods=['GET'])
@auth_or_apikey_required('network:read')
def get_discovered_device_details(device_id):
    dev = DiscoveredDevice.query.filter_by(id=device_id, is_deleted=False).first_or_404()
    hist = DiscoveryHistory.query.filter_by(discovered_device_id=dev.id, is_deleted=False).order_by(DiscoveryHistory.created_at.desc()).limit(30).all()
    payload = dev.to_dict(include_details=True)
    if dev.monitoring_device_id:
        from app.models_network import NetworkDevice
        payload.update(resolve_monitoring_portal_meta(db.session.get(NetworkDevice, dev.monitoring_device_id)))
    payload['history'] = [h.to_dict() for h in hist]
    return jsonify({'success': True, 'device': payload}), 200


@auto_discovery_bp.route('/devices/<int:device_id>/rescan', methods=['POST'])
@auth_or_apikey_required('network:write')
def rescan_discovered_device_api(device_id):
    try:
        updated = rescan_discovered_device(current_app._get_current_object(), device_id)
        return jsonify({'success': True, 'device': updated}), 200
    except ValueError as ve:
        return jsonify({'success': False, 'error': str(ve)}), 404


@auto_discovery_bp.route('/devices/<int:device_id>/ignore', methods=['POST'])
@auth_or_apikey_required('network:write')
def ignore_discovered_device(device_id):
    dev = DiscoveredDevice.query.filter_by(id=device_id, is_deleted=False).first_or_404()
    data = request.get_json(silent=True) or {}
    ignored = bool(data.get('ignored', True))
    dev.ignored = ignored
    dev.import_status = 'IGNORED' if ignored else ('IMPORTED' if dev.monitoring_device_id else 'NEW')
    record_discovery_history(
        'DEVICE_IGNORED' if ignored else 'DEVICE_RESTORED',
        f"{'Ignored' if ignored else 'Restored'} discovered device {dev.ip_address}",
        discovered_device_id=dev.id,
        actor=_actor_name(),
        tenant_id=dev.tenant_id,
    )
    db.session.commit()
    return jsonify({'success': True, 'device': dev.to_dict()}), 200


@auto_discovery_bp.route('/devices/<int:device_id>/import', methods=['POST'])
@auth_or_apikey_required('network:write')
def import_discovered_device_api(device_id):
    data = request.get_json(silent=True) or {}
    try:
        res = import_discovered_device(
            device_id,
            is_monitored=bool(data.get('is_monitored', True)),
            monitoring_interval=int(data.get('monitoring_interval', 60) or 60),
            site=data.get('site'),
            overwrite_existing=bool(data.get('overwrite_existing', False)),
            category_override=data.get('device_category') or data.get('category'),
            actor=_actor_name(),
            commit=True,
        )
        return jsonify({'success': True, **res}), 200
    except ValueError as ve:
        return jsonify({'success': False, 'error': str(ve)}), 400


@auto_discovery_bp.route('/devices/<int:device_id>/unmonitor', methods=['POST'])
@auth_or_apikey_required('network:write')
def unmonitor_discovered_device_api(device_id):
    data = request.get_json(silent=True) or {}
    delete_mon = bool(data.get('delete_monitoring_device', True))
    try:
        res = unmonitor_discovered_device(
            device_id,
            delete_monitoring_device=delete_mon,
            actor=_actor_name(),
            commit=True,
        )
        return jsonify({'success': True, **res}), 200
    except ValueError as ve:
        return jsonify({'success': False, 'error': str(ve)}), 404


@auto_discovery_bp.route('/devices/<int:device_id>/reclassify', methods=['POST'])
@auth_or_apikey_required('network:write')
def reclassify_discovered_device_api(device_id):
    data = request.get_json(silent=True) or {}
    new_cat = data.get('device_category') or data.get('category') or ''
    try:
        res = reclassify_monitoring_device(
            device_id,
            new_category=new_cat,
            actor=_actor_name(),
            commit=True,
        )
        return jsonify({'success': True, **res}), 200
    except ValueError as ve:
        return jsonify({'success': False, 'error': str(ve)}), 400


@auto_discovery_bp.route('/devices/import-bulk', methods=['POST'])
@auth_or_apikey_required('network:write')
def import_discovered_devices_bulk_api():
    data = request.get_json(silent=True) or {}
    try:
        cfg = validate_bulk_import_payload(data)
    except ValidationError as ve:
        return jsonify({'success': False, 'error': ve.message}), ve.status_code

    res = import_discovered_devices_bulk(
        cfg['device_ids'],
        is_monitored=cfg['is_monitored'],
        monitoring_interval=cfg['monitoring_interval'],
        site=cfg['site'],
        actor=_actor_name(),
    )
    return jsonify({'success': True, **res}), 200


@auto_discovery_bp.route('/topology', methods=['GET'])
@auth_or_apikey_required('network:read')
def get_auto_discovery_topology():
    """Return Cytoscape.js topology graph (nodes, edges with confirmed vs inferred flags, stats)."""
    tenant_id = _tenant_for_user()
    topo = get_cytoscape_topology(
        tenant_id=tenant_id,
        vendor=request.args.get('vendor'),
        device_type=request.args.get('device_type'),
        status=request.args.get('status'),
        subnet_cidr=request.args.get('subnet_cidr'),
        site=request.args.get('site'),
        confirmed_only=str(request.args.get('confirmed_only', 'false')).lower() == 'true',
        include_monitored=str(request.args.get('include_monitored', 'false')).lower() == 'true',
    )
    return jsonify({'success': True, **topo}), 200


@auto_discovery_bp.route('/topology/rebuild', methods=['POST'])
@auth_or_apikey_required('network:write')
def rebuild_auto_discovery_topology():
    tenant_id = _tenant_for_user()
    summary = correlate_and_build_topology(tenant_id=tenant_id, commit=True)
    return jsonify({'success': True, **summary}), 200


@auto_discovery_bp.route('/subnets', methods=['GET'])
@auth_or_apikey_required('network:read')
def list_discovery_subnets():
    tenant_id = _tenant_for_user()
    q = DiscoverySubnet.query.filter_by(is_deleted=False)
    if tenant_id is not None:
        q = q.filter(or_(DiscoverySubnet.tenant_id == tenant_id, DiscoverySubnet.tenant_id.is_(None)))
    rows = q.order_by(DiscoverySubnet.created_at.desc()).all()
    return jsonify({'success': True, 'subnets': [r.to_dict() for r in rows]}), 200


@auto_discovery_bp.route('/subnets', methods=['POST'])
@auth_or_apikey_required('network:write')
def create_or_update_discovery_subnet():
    data = request.get_json(silent=True) or {}
    try:
        cfg = validate_subnet_payload(data)
    except ValidationError as ve:
        return jsonify({'success': False, 'error': ve.message}), ve.status_code

    tenant_id = _tenant_for_user()
    scope_key = tenant_id or 'global'
    row = DiscoverySubnet.query.filter_by(cidr=cfg['cidr'], scope_key=scope_key, is_deleted=False).first()
    if not row:
        row = DiscoverySubnet(cidr=cfg['cidr'], scope_key=scope_key, tenant_id=tenant_id)
        db.session.add(row)
    row.name = cfg['name']
    row.site = cfg['site']
    row.is_authorized = cfg['is_authorized']
    row.auto_expand = cfg['auto_expand']
    row.max_hosts = cfg['max_hosts']
    row.credential_id = cfg['credential_id']
    db.session.commit()
    return jsonify({'success': True, 'subnet': row.to_dict()}), 201


@auto_discovery_bp.route('/subnets/<int:subnet_id>', methods=['DELETE'])
@auth_or_apikey_required('network:write')
def delete_discovery_subnet(subnet_id):
    row = DiscoverySubnet.query.filter_by(id=subnet_id, is_deleted=False).first_or_404()
    row.soft_delete()
    db.session.commit()
    return jsonify({'success': True}), 200


@auto_discovery_bp.route('/credentials', methods=['GET'])
@auth_or_apikey_required('network:read')
def list_discovery_credentials():
    """List encrypted SNMP credential profiles (metadata only; secrets never returned)."""
    tenant_id = _tenant_for_user()
    q = DiscoveryCredential.query.filter_by(is_deleted=False)
    if tenant_id is not None:
        q = q.filter(or_(DiscoveryCredential.tenant_id == tenant_id, DiscoveryCredential.tenant_id.is_(None)))
    rows = q.order_by(DiscoveryCredential.is_default.desc(), DiscoveryCredential.name.asc()).all()
    return jsonify({'success': True, 'credentials': [r.to_dict() for r in rows]}), 200


@auto_discovery_bp.route('/credentials', methods=['POST'])
@auth_or_apikey_required('network:write')
def create_discovery_credential():
    data = request.get_json(silent=True) or {}
    try:
        cfg = validate_credential_payload(data)
    except ValidationError as ve:
        return jsonify({'success': False, 'error': ve.message}), ve.status_code

    tenant_id = _tenant_for_user()
    user = get_current_authenticated_user()
    if cfg.get('is_default'):
        DiscoveryCredential.query.filter_by(tenant_id=tenant_id, is_deleted=False).update({'is_default': False})

    row = DiscoveryCredential(
        name=cfg['name'],
        description=cfg.get('description', ''),
        snmp_version=cfg['snmp_version'],
        snmp_port=cfg['snmp_port'],
        is_default=cfg.get('is_default', False),
        tenant_id=tenant_id,
        created_by=getattr(user, 'id', None) if user else None,
    )
    if cfg['snmp_version'] == 'v2c':
        row.community = cfg['community']
    else:
        row.v3_username = cfg['v3_username']
        row.v3_sec_level = cfg['v3_sec_level']
        row.v3_auth_proto = cfg['v3_auth_proto']
        if cfg.get('v3_auth_password'):
            row.v3_auth_password = cfg['v3_auth_password']
        row.v3_priv_proto = cfg['v3_priv_proto']
        if cfg.get('v3_priv_password'):
            row.v3_priv_password = cfg['v3_priv_password']
        row.v3_context_name = cfg.get('v3_context_name', '')

    db.session.add(row)
    db.session.commit()
    return jsonify({'success': True, 'credential': row.to_dict()}), 201


@auto_discovery_bp.route('/credentials/<int:cred_id>', methods=['DELETE'])
@auth_or_apikey_required('network:write')
def delete_discovery_credential(cred_id):
    row = DiscoveryCredential.query.filter_by(id=cred_id, is_deleted=False).first_or_404()
    row.soft_delete()
    db.session.commit()
    return jsonify({'success': True}), 200


@auto_discovery_bp.route('/history', methods=['GET'])
@auth_or_apikey_required('network:read')
def list_discovery_history():
    tenant_id = _tenant_for_user()
    q = DiscoveryHistory.query.filter_by(is_deleted=False)
    if tenant_id is not None:
        q = q.filter(or_(DiscoveryHistory.tenant_id == tenant_id, DiscoveryHistory.tenant_id.is_(None)))
    if request.args.get('job_id'):
        q = q.filter(DiscoveryHistory.job_id == int(request.args['job_id']))
    limit = max(1, min(200, int(request.args.get('limit', 50) or 50)))
    rows = q.order_by(DiscoveryHistory.created_at.desc()).limit(limit).all()
    return jsonify({'success': True, 'history': [r.to_dict() for r in rows]}), 200
