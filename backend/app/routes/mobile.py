"""
mobile.py - Lightweight Mobile Bootstrap, Push Token Registration & Field Endpoints (/api/mobile/*)
====================================================================================================
Designed for Android / Capacitor / Flutter field apps:
- Single-call bootstrap (user/RBAC, app version gate, fleet KPI summary, top unread alerts)
- FCM device token register / unregister / list / test dispatch
- Strictly tenant-scoped, bounded-pagination alerts and compact device lists (<= 50/page)
"""

import os
from datetime import datetime
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import func

from app import db
from app.models import MobilePushToken, SystemSetting
from app.models_network import NetworkDevice, OLTAlarm
from app.routes.auth_utils import (
    auth_or_apikey_required,
    apply_device_tenant_scope,
    get_current_authenticated_user,
    get_user_effective_permissions,
    is_user_active,
)
from app.services_notification import dispatch_mobile_push, is_fcm_configured

mobile_bp = Blueprint('mobile', __name__)

_ALLOWED_PLATFORMS = {'android', 'ios', 'web'}
_ALLOWED_MIN_SEVERITY = {'ALL', 'WARNING', 'CRITICAL'}


def _parse_bool_setting(key: str, default: bool = False) -> bool:
    env_val = os.environ.get(key.upper())
    if env_val is not None:
        return env_val.strip().lower() in ('1', 'true', 'yes', 'on')
    try:
        row = SystemSetting.query.filter_by(key=key).first()
        if row and row.value is not None:
            return str(row.value).strip().lower() in ('1', 'true', 'yes', 'on')
    except Exception:
        pass
    return default


def _parse_str_setting(key: str, default: str) -> str:
    env_val = os.environ.get(key.upper())
    if env_val:
        return env_val.strip()
    try:
        row = SystemSetting.query.filter_by(key=key).first()
        if row and row.value:
            return str(row.value).strip()
    except Exception:
        pass
    return default


@mobile_bp.route('/bootstrap', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_bootstrap():
    """Single-call mobile bootstrap with user profile, version gate, fleet KPIs, and top alerts."""
    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    dev_q = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user)
    status_rows = dev_q.with_entities(NetworkDevice.status, func.count(NetworkDevice.id)).group_by(NetworkDevice.status).all()
    counts = {str(st or 'UNKNOWN').upper(): int(cnt) for st, cnt in status_rows}
    total_devices = sum(counts.values())
    online_devices = counts.get('ONLINE', 0)
    offline_devices = counts.get('OFFLINE', 0) + counts.get('PING_UNAVAILABLE', 0)
    degraded_devices = counts.get('DEGRADED', 0) + counts.get('SNMP_UNAVAILABLE', 0)

    scoped_ids_sq = dev_q.with_entities(NetworkDevice.id).subquery()
    active_alarm_q = (
        OLTAlarm.query
        .filter(OLTAlarm.is_resolved.is_(False))
        .filter(OLTAlarm.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
    )
    active_alerts = active_alarm_q.count()
    critical_alerts = active_alarm_q.filter(func.lower(OLTAlarm.severity) == 'critical').count()
    recent_rows = active_alarm_q.order_by(OLTAlarm.created_at.desc()).limit(10).all()

    recent_alerts = []
    for a in recent_rows:
        d = a.to_dict()
        recent_alerts.append({
            'id': d.get('id'),
            'olt_id': d.get('olt_id'),
            'olt_name': d.get('olt_name'),
            'alarm_type': d.get('alarm_type'),
            'severity': d.get('severity'),
            'source': d.get('source'),
            'message': d.get('message'),
            'is_acknowledged': bool(d.get('is_acknowledged')),
            'created_at': d.get('created_at'),
        })

    uid = getattr(user, 'id', None)
    push_count = MobilePushToken.query.filter_by(user_id=uid, is_active=True).count() if uid else 0

    return jsonify({
        'success': True,
        'user': {
            'id': uid,
            'name': getattr(user, 'name', '') or getattr(user, 'email', ''),
            'email': getattr(user, 'email', ''),
            'role': getattr(user, 'role', 'viewer'),
            'tenant_id': getattr(user, 'tenant_id', None),
            'permissions': sorted(get_user_effective_permissions(user)),
        },
        'app_gate': {
            'api_version': '1.0',
            'min_android_version': _parse_str_setting('orbi_min_android_version', '1.0.0'),
            'recommended_android_version': _parse_str_setting('orbi_rec_android_version', '1.0.0'),
            'maintenance_mode': _parse_bool_setting('orbi_mobile_maintenance_mode', False),
            'fcm_configured': is_fcm_configured(),
        },
        'fleet': {
            'total_devices': total_devices,
            'online_devices': online_devices,
            'offline_devices': offline_devices,
            'degraded_devices': degraded_devices,
            'active_alerts': active_alerts,
            'critical_alerts': critical_alerts,
        },
        'recent_alerts': recent_alerts,
        'push_devices_count': push_count,
    }), 200


@mobile_bp.route('/push/register', methods=['POST'])
@jwt_required()
def register_push_token():
    """Register or refresh an FCM/WebPush device token for background alert notifications."""
    user = get_current_authenticated_user()
    if not user or not is_user_active(user):
        return jsonify({'success': False, 'error': 'Unauthorized or inactive account'}), 401

    payload = request.get_json() or {}
    token = str(payload.get('device_token') or '').strip()
    if len(token) < 16 or len(token) > 512:
        return jsonify({'success': False, 'error': 'device_token must be between 16 and 512 characters'}), 400

    platform = str(payload.get('platform') or 'android').strip().lower()
    if platform not in _ALLOWED_PLATFORMS:
        return jsonify({'success': False, 'error': 'Invalid platform; expected android, ios, or web'}), 400

    min_sev = str(payload.get('min_severity') or 'CRITICAL').strip().upper()
    if min_sev not in _ALLOWED_MIN_SEVERITY:
        min_sev = 'CRITICAL'

    device_name = str(payload.get('device_name') or 'Android Field Device').strip()[:120]
    app_version = str(payload.get('app_version') or '').strip()[:32]
    now = datetime.utcnow()

    existing = MobilePushToken.query.filter_by(device_token=token).first()
    if existing:
        existing.user_id = user.id
        existing.tenant_id = getattr(user, 'tenant_id', None)
        existing.platform = platform
        existing.device_name = device_name
        existing.app_version = app_version
        existing.min_severity = min_sev
        existing.is_active = True
        existing.last_seen_at = now
        existing.last_error = None
        row = existing
    else:
        row = MobilePushToken(
            user_id=user.id,
            tenant_id=getattr(user, 'tenant_id', None),
            device_token=token,
            platform=platform,
            device_name=device_name,
            app_version=app_version,
            min_severity=min_sev,
            is_active=True,
            last_seen_at=now,
        )
        db.session.add(row)

    db.session.commit()
    return jsonify({'success': True, 'device': row.to_dict(), 'fcm_configured': is_fcm_configured()}), 200


@mobile_bp.route('/push/unregister', methods=['POST'])
@jwt_required()
def unregister_push_token():
    """Deactivate a registered mobile push token (e.g. on operator logout)."""
    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    payload = request.get_json() or {}
    token = str(payload.get('device_token') or '').strip()
    if not token:
        return jsonify({'success': False, 'error': 'device_token is required'}), 400

    row = MobilePushToken.query.filter_by(user_id=user.id, device_token=token).first()
    if not row:
        return jsonify({'success': True, 'deactivated': False}), 200

    row.is_active = False
    db.session.commit()
    return jsonify({'success': True, 'deactivated': True}), 200


@mobile_bp.route('/push/devices', methods=['GET'])
@jwt_required()
def list_push_devices():
    """List current user's registered mobile push devices (tokens masked)."""
    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    rows = (
        MobilePushToken.query
        .filter_by(user_id=user.id, is_active=True)
        .order_by(MobilePushToken.last_seen_at.desc())
        .all()
    )
    return jsonify({'success': True, 'devices': [r.to_dict() for r in rows], 'fcm_configured': is_fcm_configured()}), 200


@mobile_bp.route('/push/test', methods=['POST'])
@jwt_required()
def test_mobile_push():
    """Send a test push notification to current user's active mobile devices."""
    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    if not is_fcm_configured():
        return jsonify({
            'success': False,
            'configured': False,
            'message': 'FCM service account is not configured yet (set FCM_SERVICE_ACCOUNT_JSON or SystemSetting fcm_service_account_json).'
        }), 400

    payload = request.get_json() or {}
    title = str(payload.get('title') or 'OrbiNMS Mobile Test Alert').strip()[:120]
    body = str(payload.get('body') or 'FCM push delivery verified for your OrbiNMS NOC session.').strip()[:400]
    result = dispatch_mobile_push(
        title=title,
        body=body,
        severity='CRITICAL',
        user_id=user.id,
        data={'event_key': 'MOBILE_PUSH_TEST', 'target_page': 'alerts.html'},
    )
    return jsonify({'success': bool(result.get('sent', 0) > 0), **result}), 200


@mobile_bp.route('/alerts', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_list_alerts():
    """Paginated compact alert feed (max 50/page) scoped to operator tenant."""
    user = get_current_authenticated_user()
    page = max(1, request.args.get('page', default=1, type=int) or 1)
    per_page = min(50, max(1, request.args.get('per_page', default=20, type=int) or 20))
    severity = (request.args.get('severity') or '').strip().lower()
    include_resolved = str(request.args.get('include_resolved', 'false')).lower() == 'true'

    scoped_ids_sq = (
        apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user)
        .with_entities(NetworkDevice.id)
        .subquery()
    )
    q = OLTAlarm.query.filter(OLTAlarm.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
    if not include_resolved:
        q = q.filter(OLTAlarm.is_resolved.is_(False))
    if severity:
        q = q.filter(func.lower(OLTAlarm.severity) == severity)

    total = q.count()
    items = q.order_by(OLTAlarm.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
    compact = []
    for a in items:
        d = a.to_dict()
        compact.append({
            'id': d.get('id'),
            'olt_id': d.get('olt_id'),
            'olt_name': d.get('olt_name'),
            'alarm_type': d.get('alarm_type'),
            'severity': d.get('severity'),
            'source': d.get('source'),
            'message': d.get('message'),
            'is_acknowledged': bool(d.get('is_acknowledged')),
            'is_resolved': bool(d.get('is_resolved')),
            'created_at': d.get('created_at'),
        })

    return jsonify({
        'success': True,
        'alerts': compact,
        'pagination': {
            'page': page,
            'per_page': per_page,
            'total': total,
            'has_more': (page * per_page) < total,
        },
    }), 200


@mobile_bp.route('/devices', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_list_devices():
    """Paginated compact device inventory (max 50/page) for mobile 4G views."""
    user = get_current_authenticated_user()
    page = max(1, request.args.get('page', default=1, type=int) or 1)
    per_page = min(50, max(1, request.args.get('per_page', default=20, type=int) or 20))
    status = (request.args.get('status') or '').strip().upper()
    category = (request.args.get('category') or '').strip().lower()
    search = (request.args.get('q') or '').strip()

    q = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user)
    if status:
        q = q.filter(func.upper(NetworkDevice.status) == status)
    if category:
        q = q.filter(
            db.or_(
                func.lower(NetworkDevice.device_category) == category,
                func.lower(NetworkDevice.device_type).contains(category),
            )
        )
    if search:
        like_pat = f"%{search}%"
        q = q.filter(db.or_(NetworkDevice.name.ilike(like_pat), NetworkDevice.ip_address.ilike(like_pat)))

    total = q.count()
    rows = q.order_by(NetworkDevice.status.desc(), NetworkDevice.name.asc()).offset((page - 1) * per_page).limit(per_page).all()
    devices = [
        {
            'id': d.id,
            'name': d.name,
            'ip_address': d.ip_address,
            'device_type': d.device_type,
            'device_category': d.device_category or '',
            'vendor': d.vendor or '',
            'model': d.model or '',
            'status': (d.status or 'UNKNOWN').upper(),
            'latency_ms': round(float(d.last_response_time_ms or 0.0), 1),
            'cpu_usage': round(float(d.cpu_usage or 0.0), 1),
            'memory_usage': round(float(d.memory_usage or 0.0), 1),
            'active_alarms_count': int(d.active_alarms_count or 0),
            'online_onus': int(d.online_onus or 0),
            'total_onus': int(d.total_onus or 0),
            'site': d.site or d.location or '',
        }
        for d in rows
    ]
    return jsonify({
        'success': True,
        'devices': devices,
        'pagination': {
            'page': page,
            'per_page': per_page,
            'total': total,
            'has_more': (page * per_page) < total,
        },
    }), 200
