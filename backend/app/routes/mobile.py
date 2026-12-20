"""
mobile.py - Lightweight Mobile Bootstrap, Push Token Registration & Field Endpoints (/api/mobile/*)
====================================================================================================
Designed for Android / Capacitor / Flutter field apps:
- Single-call bootstrap (user/RBAC, app version gate, fleet KPI summary, top unread alerts)
- FCM device token register / unregister / list / test dispatch
- Strictly tenant-scoped, bounded-pagination alerts and compact device lists (<= 50/page)
"""

import hashlib
import os
import re
import secrets
from datetime import datetime, timedelta
from urllib.parse import quote

import qrcode
import qrcode.image.svg

from flask import Blueprint, jsonify, request, send_file
from flask_jwt_extended import create_access_token, jwt_required
from sqlalchemy import func

from app import db, limiter
from app.models import AuditLog, MobilePairedDevice, MobilePairingCode, MobilePushToken, SystemSetting, User
from app.models_network import NetworkDevice, OLTAlarm, OLTDowntimeLog, OLTInterface, OLTOnu, OLTPonPort, ONUDowntimeLog
from app.routes.auth_utils import (
    admin_required,
    auth_or_apikey_required,
    apply_device_tenant_scope,
    get_current_authenticated_user,
    get_user_effective_permissions,
    is_user_active,
)
from app.services_notification import dispatch_mobile_push, is_fcm_configured
from app.utils_time import format_iso_ist

mobile_bp = Blueprint('mobile', __name__)

_ALLOWED_PLATFORMS = {'android', 'ios', 'web'}
_ALLOWED_MIN_SEVERITY = {'ALL', 'WARNING', 'CRITICAL'}
_HHMM_RE = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')


def _normalize_hhmm(raw):
    val = str(raw or '').strip()
    return val if _HHMM_RE.match(val) else None


def _compute_optical_summary(olt_id: int) -> dict:
    """Server-side optical health bucket counts without transferring full ONU payloads."""
    base = OLTOnu.query.filter(OLTOnu.olt_id == olt_id, OLTOnu.is_deleted.is_(False))
    optimal = base.filter(OLTOnu.rx_power_dbm.isnot(None), OLTOnu.rx_power_dbm >= -24.0, OLTOnu.rx_power_dbm <= -8.0).count()
    marginal = base.filter(
        OLTOnu.rx_power_dbm.isnot(None),
        db.or_(
            db.and_(OLTOnu.rx_power_dbm < -24.0, OLTOnu.rx_power_dbm >= -27.0),
            db.and_(OLTOnu.rx_power_dbm > -8.0, OLTOnu.rx_power_dbm <= -5.0),
        ),
    ).count()
    critical = base.filter(
        OLTOnu.rx_power_dbm.isnot(None),
        db.or_(OLTOnu.rx_power_dbm < -27.0, OLTOnu.rx_power_dbm > -5.0),
    ).count()
    noddm = base.filter(OLTOnu.rx_power_dbm.is_(None)).count()
    return {
        'optimal': optimal,
        'marginal': marginal,
        'critical': critical,
        'noddm': noddm,
        'total': optimal + marginal + critical + noddm,
    }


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
    warning_alerts = active_alarm_q.filter(func.lower(OLTAlarm.severity).in_(['warning', 'major', 'minor'])).count()
    recent_rows = active_alarm_q.order_by(OLTAlarm.created_at.desc()).limit(10).all()

    attention_rows = (
        dev_q
        .filter(func.upper(NetworkDevice.status).in_(['OFFLINE', 'PING_UNAVAILABLE', 'DEGRADED', 'SNMP_UNAVAILABLE']))
        .order_by(NetworkDevice.active_alarms_count.desc(), NetworkDevice.last_offline_at.desc())
        .limit(10)
        .all()
    )
    attention_devices = [
        {
            'id': d.id,
            'name': d.name,
            'ip_address': d.ip_address,
            'device_type': d.device_type or '',
            'device_category': d.device_category or '',
            'status': (d.status or 'UNKNOWN').upper(),
            'site': d.site or d.location or '',
            'latency_ms': round(float(d.last_response_time_ms or 0.0), 1),
            'active_alarms_count': int(d.active_alarms_count or 0),
        }
        for d in attention_rows
    ]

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
            'warning_alerts': warning_alerts,
        },
        'attention_devices': attention_devices,
        'recent_alerts': recent_alerts,
        'synced_at': format_iso_ist(datetime.utcnow()),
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

    qh_enabled = bool(payload.get('quiet_hours_enabled', False))
    qh_start = _normalize_hhmm(payload.get('quiet_hours_start')) if qh_enabled else _normalize_hhmm(payload.get('quiet_hours_start'))
    qh_end = _normalize_hhmm(payload.get('quiet_hours_end')) if qh_enabled else _normalize_hhmm(payload.get('quiet_hours_end'))
    if qh_enabled and (not qh_start or not qh_end):
        return jsonify({'success': False, 'error': 'quiet_hours_start and quiet_hours_end must use HH:MM format'}), 400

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
        existing.quiet_hours_enabled = qh_enabled
        existing.quiet_hours_start = qh_start
        existing.quiet_hours_end = qh_end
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
            quiet_hours_enabled=qh_enabled,
            quiet_hours_start=qh_start,
            quiet_hours_end=qh_end,
            is_active=True,
            last_seen_at=now,
        )
        db.session.add(row)

    db.session.commit()
    return jsonify({'success': True, 'device': row.to_dict(), 'fcm_configured': is_fcm_configured()}), 200


@mobile_bp.route('/push/preferences', methods=['PUT', 'PATCH'])
@jwt_required()
def update_push_preferences():
    """Update min_severity & quiet hours across the current user's active push tokens."""
    user = get_current_authenticated_user()
    if not user or not is_user_active(user):
        return jsonify({'success': False, 'error': 'Unauthorized or inactive account'}), 401

    payload = request.get_json() or {}
    min_sev = str(payload.get('min_severity') or '').strip().upper()
    if min_sev and min_sev not in _ALLOWED_MIN_SEVERITY:
        return jsonify({'success': False, 'error': 'min_severity must be ALL, WARNING, or CRITICAL'}), 400

    qh_enabled = payload.get('quiet_hours_enabled')
    qh_start = _normalize_hhmm(payload.get('quiet_hours_start'))
    qh_end = _normalize_hhmm(payload.get('quiet_hours_end'))
    if qh_enabled is True and (not qh_start or not qh_end):
        return jsonify({'success': False, 'error': 'quiet_hours_start and quiet_hours_end must use HH:MM format'}), 400

    rows = MobilePushToken.query.filter_by(user_id=user.id, is_active=True).all()
    for r in rows:
        if min_sev:
            r.min_severity = min_sev
        if qh_enabled is not None:
            r.quiet_hours_enabled = bool(qh_enabled)
        if qh_start is not None:
            r.quiet_hours_start = qh_start
        if qh_end is not None:
            r.quiet_hours_end = qh_end
    db.session.commit()
    return jsonify({
        'success': True,
        'updated_count': len(rows),
        'preferences': {
            'min_severity': min_sev or (rows[0].min_severity if rows else 'CRITICAL'),
            'quiet_hours_enabled': bool(qh_enabled) if qh_enabled is not None else (bool(rows[0].quiet_hours_enabled) if rows else False),
            'quiet_hours_start': qh_start or (rows[0].quiet_hours_start if rows else '') or '',
            'quiet_hours_end': qh_end or (rows[0].quiet_hours_end if rows else '') or '',
        },
    }), 200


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
    summary_base = OLTAlarm.query.filter(OLTAlarm.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
    if not include_resolved:
        summary_base = summary_base.filter(OLTAlarm.is_resolved.is_(False))
    sev_rows = summary_base.with_entities(func.lower(OLTAlarm.severity), func.count(OLTAlarm.id)).group_by(func.lower(OLTAlarm.severity)).all()
    sum_crit = 0
    sum_warn = 0
    sum_info = 0
    for s_val, s_cnt in sev_rows:
        sn = str(s_val or 'info').lower()
        if sn == 'critical':
            sum_crit += int(s_cnt)
        elif sn in ('warning', 'major', 'minor'):
            sum_warn += int(s_cnt)
        else:
            sum_info += int(s_cnt)
    sum_unacked = summary_base.filter(OLTAlarm.is_acknowledged.is_(False), OLTAlarm.is_resolved.is_(False)).count()

    q = summary_base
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
            'acknowledged_by': d.get('acknowledged_by'),
            'acknowledged_at': d.get('acknowledged_at'),
            'created_at': d.get('created_at'),
        })

    return jsonify({
        'success': True,
        'alerts': compact,
        'summary': {
            'critical': sum_crit,
            'warning': sum_warn,
            'info': sum_info,
            'unacked': sum_unacked,
            'total': sum_crit + sum_warn + sum_info,
        },
        'pagination': {
            'page': page,
            'per_page': per_page,
            'total': total,
            'has_more': (page * per_page) < total,
        },
    }), 200


@mobile_bp.route('/alerts/grouped', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_list_grouped_alerts():
    """Collapse active Mass LOS / repeated alarms by (olt_id, source, alarm_type) for calm mobile triage."""
    user = get_current_authenticated_user()
    severity = (request.args.get('severity') or '').strip().lower()
    unacked_only = str(request.args.get('unacked_only', 'false')).lower() == 'true'

    scoped_ids_sq = (
        apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user)
        .with_entities(NetworkDevice.id)
        .subquery()
    )
    q = (
        OLTAlarm.query
        .filter(OLTAlarm.is_resolved.is_(False))
        .filter(OLTAlarm.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
    )
    if severity:
        q = q.filter(func.lower(OLTAlarm.severity) == severity)
    if unacked_only:
        q = q.filter(OLTAlarm.is_acknowledged.is_(False))

    rows = q.order_by(OLTAlarm.created_at.desc()).limit(500).all()
    sev_rank = {'critical': 4, 'major': 3, 'warning': 2, 'minor': 1, 'info': 0}
    groups_map = {}
    for a in rows:
        d = a.to_dict()
        olt_id = d.get('olt_id')
        src = str(d.get('source') or '').strip()
        atype = str(d.get('alarm_type') or 'ALERT').strip().upper()
        # Normalize ONU-level source strings like "PON 0/4 ONU 12" -> "PON 0/4" for Mass LOS collapsing
        group_src = re.sub(r'\s*ONU\s*[:#]?\s*\d+.*$', '', src, flags=re.IGNORECASE).strip() or src or 'Device'
        gkey = f'{olt_id}|{group_src.lower()}|{atype}'
        created_iso = d.get('created_at')
        sev_low = str(d.get('severity') or 'info').lower()

        if gkey not in groups_map:
            groups_map[gkey] = {
                'group_key': gkey,
                'olt_id': olt_id,
                'olt_name': d.get('olt_name') or '',
                'source': group_src,
                'alarm_type': atype,
                'severity': sev_low,
                'count': 0,
                'unacked_count': 0,
                'alarm_ids': [],
                'message': d.get('message') or atype,
                'started_at': created_iso,
                'latest_at': created_iso,
                'is_mass_outage': False,
            }
        g = groups_map[gkey]
        g['count'] += 1
        if not d.get('is_acknowledged'):
            g['unacked_count'] += 1
        g['alarm_ids'].append(d.get('id'))
        if sev_rank.get(sev_low, 0) > sev_rank.get(g['severity'], 0):
            g['severity'] = sev_low
        if created_iso:
            g['started_at'] = created_iso  # rows ordered desc, last seen is earliest

    groups = list(groups_map.values())
    for g in groups:
        g['is_mass_outage'] = bool(g['count'] >= 3 and ('LOS' in g['alarm_type'] or 'OFFLINE' in g['alarm_type'] or 'DOWN' in g['alarm_type']))
    groups.sort(key=lambda x: (sev_rank.get(x['severity'], 0), x['count'], x['latest_at'] or ''), reverse=True)

    return jsonify({
        'success': True,
        'groups': groups,
        'total_groups': len(groups),
        'total_alarms': len(rows),
    }), 200


@mobile_bp.route('/alerts/bulk-ack', methods=['POST'])
@auth_or_apikey_required('network:read')
def mobile_bulk_ack_alerts():
    """Tenant-scoped server-side bulk alert acknowledgement returning exact acked and failed lists."""
    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    payload = request.get_json() or {}
    raw_ids = payload.get('alarm_ids')
    if not isinstance(raw_ids, list) or not raw_ids:
        return jsonify({'success': False, 'error': 'alarm_ids must be a non-empty list'}), 400
    if len(raw_ids) > 500:
        return jsonify({'success': False, 'error': 'Cannot acknowledge more than 500 alerts per request'}), 400

    clean_ids = []
    failed = []
    for rid in raw_ids:
        try:
            clean_ids.append(int(rid))
        except (TypeError, ValueError):
            failed.append({'id': rid, 'error': 'Invalid alarm id'})

    scoped_ids_sq = (
        apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user)
        .with_entities(NetworkDevice.id)
        .subquery()
    )
    found_rows = (
        OLTAlarm.query
        .filter(OLTAlarm.id.in_(clean_ids))
        .filter(OLTAlarm.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
        .all()
    ) if clean_ids else []
    found_map = {r.id: r for r in found_rows}

    actor = getattr(user, 'name', None) or getattr(user, 'email', None)
    now_dt = datetime.utcnow()
    acked_ids = []
    for aid in clean_ids:
        row = found_map.get(aid)
        if not row:
            failed.append({'id': aid, 'error': 'Alert not found or out of scope'})
            continue
        row.is_acknowledged = True
        if hasattr(row, 'acknowledged_by'):
            row.acknowledged_by = actor
        if hasattr(row, 'acknowledged_at'):
            row.acknowledged_at = now_dt
        acked_ids.append(aid)

    db.session.commit()
    return jsonify({
        'success': True,
        'acked_ids': acked_ids,
        'acked_count': len(acked_ids),
        'failed': failed,
    }), 200


@mobile_bp.route('/devices', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_list_devices():
    """Paginated compact device inventory (max 50/page) with vendor/site/alert filters, sort & facets."""
    user = get_current_authenticated_user()
    page = max(1, request.args.get('page', default=1, type=int) or 1)
    per_page = min(50, max(1, request.args.get('per_page', default=20, type=int) or 20))
    status = (request.args.get('status') or '').strip().upper()
    category = (request.args.get('category') or '').strip().lower()
    vendor = (request.args.get('vendor') or '').strip().lower()
    site = (request.args.get('site') or '').strip().lower()
    has_alerts = str(request.args.get('has_alerts') or 'false').strip().lower() == 'true'
    sort_by = (request.args.get('sort') or 'status').strip().lower()
    search = (request.args.get('q') or '').strip()

    base_q = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user)
    vendor_rows = base_q.with_entities(NetworkDevice.vendor).filter(NetworkDevice.vendor.isnot(None), NetworkDevice.vendor != '').distinct().all()
    site_rows = base_q.with_entities(NetworkDevice.site).filter(NetworkDevice.site.isnot(None), NetworkDevice.site != '').distinct().all()
    facets = {
        'vendors': sorted({str(v[0]).strip() for v in vendor_rows if v[0] and str(v[0]).strip()}, key=str.lower),
        'sites': sorted({str(s[0]).strip() for s in site_rows if s[0] and str(s[0]).strip()}, key=str.lower),
    }

    q = base_q
    if status:
        if status == 'OFFLINE':
            q = q.filter(func.upper(NetworkDevice.status).in_(['OFFLINE', 'PING_UNAVAILABLE']))
        elif status == 'DEGRADED':
            q = q.filter(func.upper(NetworkDevice.status).in_(['DEGRADED', 'SNMP_UNAVAILABLE']))
        else:
            q = q.filter(func.upper(NetworkDevice.status) == status)
    if category:
        q = q.filter(
            db.or_(
                func.lower(NetworkDevice.device_category) == category,
                func.lower(NetworkDevice.device_type).contains(category),
            )
        )
    if vendor:
        q = q.filter(func.lower(NetworkDevice.vendor) == vendor)
    if site:
        q = q.filter(db.or_(func.lower(NetworkDevice.site) == site, func.lower(NetworkDevice.location) == site))
    if has_alerts:
        q = q.filter(NetworkDevice.active_alarms_count > 0)
    if search:
        like_pat = f"%{search}%"
        q = q.filter(db.or_(
            NetworkDevice.name.ilike(like_pat),
            NetworkDevice.ip_address.ilike(like_pat),
            NetworkDevice.vendor.ilike(like_pat),
            NetworkDevice.model.ilike(like_pat),
            NetworkDevice.site.ilike(like_pat),
        ))

    if sort_by == 'name':
        order_expr = [NetworkDevice.name.asc()]
    elif sort_by == 'latency':
        order_expr = [NetworkDevice.last_response_time_ms.desc().nullslast(), NetworkDevice.name.asc()]
    elif sort_by == 'cpu':
        order_expr = [NetworkDevice.cpu_usage.desc().nullslast(), NetworkDevice.name.asc()]
    elif sort_by == 'alerts':
        order_expr = [NetworkDevice.active_alarms_count.desc().nullslast(), NetworkDevice.name.asc()]
    else:
        order_expr = [NetworkDevice.status.desc(), NetworkDevice.active_alarms_count.desc().nullslast(), NetworkDevice.name.asc()]

    total = q.count()
    rows = q.order_by(*order_expr).offset((page - 1) * per_page).limit(per_page).all()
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
        'facets': facets,
        'pagination': {
            'page': page,
            'per_page': per_page,
            'total': total,
            'has_more': (page * per_page) < total,
        },
    }), 200


# ==========================================================================
# Mobile App Activation (QR / Random Code), Download Sharing & Persistent Auth
# ==========================================================================
_PAIR_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # excludes 0/O/1/I for easy typing
_PAIR_TTL_MINUTES = 10


def _hash_secret(raw: str) -> str:
    return hashlib.sha256(str(raw).encode('utf-8')).hexdigest()


def _normalize_pairing_code(raw: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9]', '', str(raw or '')).upper()
    if cleaned.startswith('ORBI') and len(cleaned) == 12:
        return cleaned
    return cleaned


def _generate_pairing_code() -> str:
    part1 = ''.join(secrets.choice(_PAIR_ALPHABET) for _ in range(4))
    part2 = ''.join(secrets.choice(_PAIR_ALPHABET) for _ in range(4))
    return f'ORBI-{part1}-{part2}'


def _resolve_server_url() -> str:
    configured = _parse_str_setting('orbi_public_server_url', '')
    if configured:
        return configured.rstrip('/')
    host_url = (request.host_url or '').rstrip('/')
    # Respect reverse proxy forwarded proto if present
    fwd_proto = request.headers.get('X-Forwarded-Proto', '').split(',')[0].strip()
    if fwd_proto in ('http', 'https') and host_url.startswith('http://') and fwd_proto == 'https':
        host_url = 'https://' + host_url[len('http://'):]
    return host_url or 'https://orbi.shyamsundarwaghule.online'


def _upsert_setting(key: str, value: str):
    row = SystemSetting.query.filter_by(key=key).first()
    if row:
        row.value = value
    else:
        row = SystemSetting(key=key, value=value, category='mobile')
        db.session.add(row)


def _log_mobile_audit(action: str, user, record_id=None, details: str = ''):
    try:
        entry = AuditLog(
            user_id=getattr(user, 'id', None),
            user_name=getattr(user, 'name', None) or getattr(user, 'email', None) or 'Mobile',
            action=action,
            module='MobileApp',
            record_id=str(record_id) if record_id is not None else None,
            new_value=details[:500] if details else '',
            ip_address=request.remote_addr or '',
        )
        db.session.add(entry)
    except Exception:
        pass


def _find_server_apk_path():
    # Repo root is 3 levels above backend/app/routes/mobile.py
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
    candidates = [
        os.environ.get('ORBINMS_APK_PATH', '').strip(),
        os.path.join(repo_root, 'downloads', 'orbinms-latest.apk'),
        os.path.join(repo_root, 'mobile', 'android', 'app', 'build', 'outputs', 'apk', 'release', 'app-release.apk'),
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return None


def _render_qr_svg(data: str) -> str:
    """Render a crisp, pure-SVG QR code (zero Pillow, zero external CDN)."""
    img = qrcode.make(
        data,
        image_factory=qrcode.image.svg.SvgPathImage,
        border=2,
        box_size=8,
    )
    svg = img.to_string(encoding='unicode')
    # Ensure responsive scaling inside white-frame QR containers
    if 'viewBox' in svg and 'width=' in svg:
        svg = re.sub(r'\swidth="[^"]+"', '', svg, count=1)
        svg = re.sub(r'\sheight="[^"]+"', '', svg, count=1)
    return svg


def _get_app_info_payload():
    server_url = _resolve_server_url()
    apk_path = _find_server_apk_path()
    default_dl = f'{server_url}/api/mobile/download'
    configured_dl = _parse_str_setting('orbi_mobile_apk_url', '')
    download_url = configured_dl or default_dl
    rec_ver = _parse_str_setting('orbi_rec_android_version', '1.0.0')
    min_ver = _parse_str_setting('orbi_min_android_version', '1.0.0')
    apk_size_mb = round(os.path.getsize(apk_path) / (1024 * 1024), 2) if apk_path else None
    download_qr_svg = ''
    try:
        download_qr_svg = _render_qr_svg(download_url)
    except Exception:
        download_qr_svg = ''
    return {
        'server_url': server_url,
        'download_url': download_url,
        'download_qr_svg': download_qr_svg,
        'mobile_web_url': None,
        'recommended_version': rec_ver,
        'min_version': min_ver,
        'apk_configured': bool(configured_dl or apk_path),
        'apk_size_mb': apk_size_mb,
    }


@mobile_bp.route('/download', methods=['GET'])
def download_mobile_apk():
    """Serve the built OrbiNMS Android APK directly from the server."""
    apk_path = _find_server_apk_path()
    if not apk_path:
        return jsonify({
            'success': False,
            'error': 'Android APK is not uploaded on this server yet.'
        }), 404
    return send_file(
        apk_path,
        mimetype='application/vnd.android.package-archive',
        as_attachment=True,
        download_name='OrbiNMS-Mobile.apk',
    )


@mobile_bp.route('/app-info', methods=['GET'])
@jwt_required()
def get_mobile_app_info():
    """Return mobile app download link, version info, and scannable download QR SVG."""
    return jsonify({'success': True, **_get_app_info_payload()}), 200


@mobile_bp.route('/app-info', methods=['POST'])
@admin_required()
def update_mobile_app_info():
    """Admin-only update of mobile APK download URL and version gates."""
    payload = request.get_json() or {}
    if 'download_url' in payload:
        dl = str(payload.get('download_url') or '').strip()
        if dl and not re.match(r'^https?://', dl, re.I):
            return jsonify({'success': False, 'error': 'download_url must start with http:// or https://'}), 400
        _upsert_setting('orbi_mobile_apk_url', dl)
    if 'recommended_version' in payload:
        _upsert_setting('orbi_rec_android_version', str(payload.get('recommended_version') or '1.0.0').strip()[:32])
    if 'min_version' in payload:
        _upsert_setting('orbi_min_android_version', str(payload.get('min_version') or '1.0.0').strip()[:32])
    db.session.commit()
    return jsonify({'success': True, **_get_app_info_payload()}), 200


@mobile_bp.route('/pairing/create', methods=['POST'])
@jwt_required()
def create_mobile_pairing_code():
    """Generate a one-time random activation code + SVG QR code for first-time mobile login."""
    user = get_current_authenticated_user()
    if not user or not is_user_active(user):
        return jsonify({'success': False, 'error': 'Unauthorized or inactive account'}), 401

    now = datetime.utcnow()
    # Expire previous unused codes generated by this user so only the latest code is active
    (
        MobilePairingCode.query
        .filter_by(user_id=user.id, is_used=False)
        .filter(MobilePairingCode.expires_at > now)
        .update({'expires_at': now}, synchronize_session=False)
    )

    code = _generate_pairing_code()
    norm_code = _normalize_pairing_code(code)
    code_hash = _hash_secret(norm_code)
    # Guard against rare collision
    while MobilePairingCode.query.filter_by(code_hash=code_hash).first():
        code = _generate_pairing_code()
        norm_code = _normalize_pairing_code(code)
        code_hash = _hash_secret(norm_code)

    server_url = _resolve_server_url()
    expires_at = now + timedelta(minutes=_PAIR_TTL_MINUTES)

    pairing = MobilePairingCode(
        user_id=user.id,
        tenant_id=getattr(user, 'tenant_id', None),
        code_hash=code_hash,
        code_hint=norm_code[-4:],
        server_url=server_url,
        created_by_ip=request.remote_addr or '',
        expires_at=expires_at,
        is_used=False,
        created_at=now,
    )
    db.session.add(pairing)
    db.session.commit()

    app_info = _get_app_info_payload()
    qr_payload = f'orbinms://pair?server={quote(server_url, safe="")}&code={quote(code, safe="")}'
    qr_svg = ''
    try:
        qr_svg = _render_qr_svg(qr_payload)
    except Exception:
        qr_svg = ''

    return jsonify({
        'success': True,
        'pairing_id': pairing.id,
        'code': code,
        'server_url': server_url,
        'qr_payload': qr_payload,
        'qr_svg': qr_svg,
        'download_qr_svg': app_info.get('download_qr_svg', ''),
        'expires_at': format_iso_ist(expires_at),
        'ttl_seconds': _PAIR_TTL_MINUTES * 60,
        'download_url': app_info['download_url'],
        'mobile_web_url': app_info['mobile_web_url'],
        'recommended_version': app_info['recommended_version'],
        'apk_configured': app_info['apk_configured'],
        'apk_size_mb': app_info['apk_size_mb'],
    }), 201


@mobile_bp.route('/pairing/status/<int:pairing_id>', methods=['GET'])
@jwt_required()
def get_mobile_pairing_status(pairing_id: int):
    """Poll whether a generated pairing code was scanned/activated by a mobile device."""
    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    pairing = db.session.get(MobilePairingCode, pairing_id)
    if not pairing or (pairing.user_id != user.id and str(getattr(user, 'role', '')).lower() != 'admin'):
        return jsonify({'success': False, 'error': 'Pairing request not found'}), 404

    if pairing.is_used:
        dev = db.session.get(MobilePairedDevice, pairing.paired_device_id) if pairing.paired_device_id else None
        return jsonify({
            'success': True,
            'status': 'paired',
            'used_at': format_iso_ist(pairing.used_at) if pairing.used_at else None,
            'device': dev.to_dict() if dev else None,
        }), 200

    if pairing.expires_at and pairing.expires_at < datetime.utcnow():
        return jsonify({'success': True, 'status': 'expired'}), 200

    remaining = max(0, int((pairing.expires_at - datetime.utcnow()).total_seconds())) if pairing.expires_at else 0
    return jsonify({'success': True, 'status': 'pending', 'remaining_seconds': remaining}), 200


@mobile_bp.route('/pairing/exchange', methods=['POST'])
@limiter.limit('10 per minute')
def exchange_mobile_pairing_code():
    """Exchange a one-time QR/text pairing code for a persistent mobile session."""
    payload = request.get_json() or {}
    raw_code = str(payload.get('code') or '').strip()
    norm_code = _normalize_pairing_code(raw_code)
    if len(norm_code) < 8:
        return jsonify({'success': False, 'error': 'Valid activation code is required.'}), 400

    code_hash = _hash_secret(norm_code)
    pairing = MobilePairingCode.query.filter_by(code_hash=code_hash).first()
    now = datetime.utcnow()

    if not pairing:
        return jsonify({'success': False, 'error': 'Invalid activation code.'}), 401
    if pairing.is_used:
        return jsonify({'success': False, 'error': 'This activation code has already been used. Generate a new code on the web app.'}), 401
    if pairing.expires_at and pairing.expires_at < now:
        return jsonify({'success': False, 'error': 'This activation code has expired. Generate a new code on the web app.'}), 401

    user = db.session.get(User, pairing.user_id)
    if not user or not is_user_active(user):
        return jsonify({'success': False, 'error': 'The user account for this code is inactive or removed.'}), 403

    platform = str(payload.get('platform') or 'android').strip().lower()
    if platform not in _ALLOWED_PLATFORMS:
        platform = 'android'
    device_name = str(payload.get('device_name') or 'Mobile Device').strip()[:120] or 'Mobile Device'
    device_model = str(payload.get('device_model') or '').strip()[:120]
    app_version = str(payload.get('app_version') or '1.0.0').strip()[:32]

    # Persistent, never-expiring revocable device refresh token
    raw_device_token = f'orbi_md_{secrets.token_urlsafe(48)}'
    device_token_hash = _hash_secret(raw_device_token)

    device = MobilePairedDevice(
        user_id=user.id,
        tenant_id=getattr(user, 'tenant_id', None),
        device_name=device_name,
        device_model=device_model,
        platform=platform,
        app_version=app_version,
        device_token_hash=device_token_hash,
        is_active=True,
        paired_at=now,
        last_active_at=now,
        last_ip=request.remote_addr or '',
    )
    db.session.add(device)
    db.session.flush()

    pairing.is_used = True
    pairing.used_at = now
    pairing.paired_device_id = device.id

    _log_mobile_audit(
        'MOBILE_DEVICE_PAIRED',
        user,
        record_id=device.id,
        details=f'Paired {device_name} ({platform}) via code ****{pairing.code_hint or ""}',
    )
    db.session.commit()

    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={'role': user.role, 'mobile_device_id': device.id},
    )

    return jsonify({
        'success': True,
        'access_token': access_token,
        'device_refresh_token': raw_device_token,
        'device': device.to_dict(),
        'user': {
            'id': user.id,
            'name': getattr(user, 'name', '') or getattr(user, 'email', ''),
            'email': getattr(user, 'email', ''),
            'role': getattr(user, 'role', 'viewer'),
            'tenant_id': getattr(user, 'tenant_id', None),
            'permissions': sorted(get_user_effective_permissions(user)),
        },
        'server_url': pairing.server_url or _resolve_server_url(),
    }), 200


@mobile_bp.route('/auth/refresh', methods=['POST'])
@limiter.limit('30 per minute')
def refresh_mobile_device_session():
    """Mint a fresh short-lived JWT from a persistent never-expiring paired device token."""
    payload = request.get_json(silent=True) or {}
    raw_token = (
        payload.get('device_refresh_token')
        or request.headers.get('X-Orbi-Device-Token')
        or ''
    ).strip()
    if not raw_token:
        return jsonify({'success': False, 'error': 'device_refresh_token is required', 'reauth_required': True}), 401

    device = MobilePairedDevice.query.filter_by(device_token_hash=_hash_secret(raw_token)).first()
    if not device or not device.is_active:
        return jsonify({
            'success': False,
            'error': 'Mobile session was logged out or revoked. Scan QR or enter code from the web app.',
            'reauth_required': True,
        }), 401

    user = db.session.get(User, device.user_id)
    if not user or not is_user_active(user):
        return jsonify({
            'success': False,
            'error': 'Account deactivated or removed.',
            'reauth_required': True,
        }), 403

    device.last_active_at = datetime.utcnow()
    device.last_ip = request.remote_addr or device.last_ip
    if payload.get('app_version'):
        device.app_version = str(payload.get('app_version')).strip()[:32]
    db.session.commit()

    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={'role': user.role, 'mobile_device_id': device.id},
    )

    return jsonify({
        'success': True,
        'access_token': access_token,
        'device': device.to_dict(),
        'user': {
            'id': user.id,
            'name': getattr(user, 'name', '') or getattr(user, 'email', ''),
            'email': getattr(user, 'email', ''),
            'role': getattr(user, 'role', 'viewer'),
            'tenant_id': getattr(user, 'tenant_id', None),
            'permissions': sorted(get_user_effective_permissions(user)),
        },
    }), 200


@mobile_bp.route('/auth/logout', methods=['POST'])
def logout_mobile_device():
    """Explicit mobile logout: permanently revokes the persistent device token."""
    payload = request.get_json(silent=True) or {}
    raw_token = (
        payload.get('device_refresh_token')
        or request.headers.get('X-Orbi-Device-Token')
        or ''
    ).strip()
    push_token = str(payload.get('push_token') or '').strip()

    if raw_token:
        device = MobilePairedDevice.query.filter_by(device_token_hash=_hash_secret(raw_token)).first()
        if device and device.is_active:
            device.is_active = False
            device.revoked_at = datetime.utcnow()
            device.revoked_by = device.user_id
            user = db.session.get(User, device.user_id)
            _log_mobile_audit('MOBILE_DEVICE_LOGOUT', user, record_id=device.id, details=f'Logged out {device.device_name}')
            if push_token:
                pt = MobilePushToken.query.filter_by(user_id=device.user_id, device_token=push_token).first()
                if pt:
                    pt.is_active = False
            db.session.commit()
    elif push_token:
        pt = MobilePushToken.query.filter_by(device_token=push_token).first()
        if pt:
            pt.is_active = False
            db.session.commit()

    return jsonify({'success': True, 'message': 'Logged out. Scan QR or enter code to activate again.'}), 200


@mobile_bp.route('/devices/paired', methods=['GET'])
@jwt_required()
def list_paired_mobile_devices():
    """List activated mobile devices (own devices, or all for admins with ?scope=all)."""
    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    is_admin = str(getattr(user, 'role', '')).lower() in ('admin', 'superadmin', 'superuser')
    scope = str(request.args.get('scope') or '').lower()
    include_revoked = str(request.args.get('include_revoked') or 'false').lower() == 'true'

    q = MobilePairedDevice.query
    if not (is_admin and scope == 'all'):
        q = q.filter_by(user_id=user.id)
    if not include_revoked:
        q = q.filter_by(is_active=True)

    rows = q.order_by(MobilePairedDevice.is_active.desc(), MobilePairedDevice.last_active_at.desc()).all()
    return jsonify({'success': True, 'devices': [r.to_dict() for r in rows]}), 200


@mobile_bp.route('/devices/paired/<int:device_id>/revoke', methods=['POST'])
@jwt_required()
def revoke_paired_mobile_device(device_id: int):
    """Revoke an activated mobile device so it is forced back to the QR/code activation screen."""
    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    device = db.session.get(MobilePairedDevice, device_id)
    if not device:
        return jsonify({'success': False, 'error': 'Device not found'}), 404

    is_admin = str(getattr(user, 'role', '')).lower() in ('admin', 'superadmin', 'superuser')
    if device.user_id != user.id and not is_admin:
        return jsonify({'success': False, 'error': 'Forbidden'}), 403

    device.is_active = False
    device.revoked_at = datetime.utcnow()
    device.revoked_by = user.id
    _log_mobile_audit('MOBILE_DEVICE_REVOKED', user, record_id=device.id, details=f'Revoked {device.device_name}')
    db.session.commit()
    return jsonify({'success': True, 'device': device.to_dict()}), 200


@mobile_bp.route('/alerts/<int:alarm_id>/ack', methods=['POST'])
@auth_or_apikey_required('network:read')
def mobile_ack_alert(alarm_id: int):
    """Compact 1-tap alarm acknowledgement for mobile alert cards."""
    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    scoped_ids_sq = (
        apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user)
        .with_entities(NetworkDevice.id)
        .subquery()
    )
    alarm = (
        OLTAlarm.query
        .filter(OLTAlarm.id == alarm_id)
        .filter(OLTAlarm.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
        .first()
    )
    if not alarm:
        return jsonify({'success': False, 'error': 'Alert not found'}), 404

    alarm.is_acknowledged = True
    if hasattr(alarm, 'acknowledged_by'):
        alarm.acknowledged_by = getattr(user, 'name', None) or getattr(user, 'email', None)
    if hasattr(alarm, 'acknowledged_at'):
        alarm.acknowledged_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True, 'id': alarm.id, 'is_acknowledged': True}), 200


@mobile_bp.route('/devices/<int:device_id>', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_device_detail(device_id: int):
    """Single consolidated mobile detail payload for any monitored device."""
    user = get_current_authenticated_user()
    dev = (
        apply_device_tenant_scope(NetworkDevice.query.filter_by(id=device_id, is_deleted=False), NetworkDevice, user=user)
        .first()
    )
    if not dev:
        return jsonify({'success': False, 'error': 'Device not found'}), 404

    ifaces = (
        OLTInterface.query
        .filter_by(olt_id=dev.id)
        .order_by(OLTInterface.if_index.asc())
        .limit(80)
        .all()
    )
    alarms = (
        OLTAlarm.query
        .filter_by(olt_id=dev.id, is_resolved=False)
        .order_by(OLTAlarm.created_at.desc())
        .limit(25)
        .all()
    )
    downtime = (
        OLTDowntimeLog.query
        .filter_by(olt_id=dev.id)
        .order_by(OLTDowntimeLog.started_at.desc())
        .limit(15)
        .all()
    )

    return jsonify({
        'success': True,
        'device': {
            'id': dev.id,
            'name': dev.name,
            'ip_address': dev.ip_address,
            'device_type': dev.device_type or '',
            'device_category': dev.device_category or '',
            'vendor': dev.vendor or '',
            'model': dev.model or '',
            'serial_number': dev.serial_number or '',
            'os_platform': dev.os_platform or '',
            'role': dev.role or '',
            'site': dev.site or dev.location or '',
            'description': dev.description or '',
            'status': (dev.status or 'UNKNOWN').upper(),
            'monitoring_state': dev.monitoring_state or '',
            'uptime_seconds': int(dev.uptime_seconds or 0),
            'latency_ms': round(float(dev.last_response_time_ms or 0.0), 1),
            'packet_loss': round(float(dev.last_packet_loss or 0.0), 1),
            'cpu_usage': round(float(dev.cpu_usage or 0.0), 1),
            'memory_usage': round(float(dev.memory_usage or 0.0), 1),
            'temperature': round(float(dev.temperature or 0.0), 1) if dev.temperature is not None else None,
            'total_ports': int(dev.total_ports or 0),
            'total_pon_ports': int(dev.total_pon_ports or 0),
            'total_onus': int(dev.total_onus or 0),
            'online_onus': int(dev.online_onus or 0),
            'offline_onus': int(dev.offline_onus or 0),
            'los_onus': int(dev.los_onus or 0),
            'active_alarms_count': int(dev.active_alarms_count or len(alarms)),
            'cpu_specs': dev.cpu_specs or '',
            'ram_specs': dev.ram_specs or '',
            'disk_specs': dev.disk_specs or '',
            'snmp_version': dev.snmp_version or '',
            'write_privilege_enabled': bool(dev.write_privilege_enabled),
            'maintenance_mode': bool(dev.maintenance_mode),
            'latitude': dev.latitude,
            'longitude': dev.longitude,
            'last_polled_at': format_iso_ist(dev.last_polled_at) if dev.last_polled_at else None,
            'last_online_at': format_iso_ist(dev.last_online_at) if dev.last_online_at else None,
            'last_offline_at': format_iso_ist(dev.last_offline_at) if dev.last_offline_at else None,
        },
        'interfaces': [
            {
                'id': i.id,
                'if_index': i.if_index,
                'name': i.name or f'if{i.if_index}',
                'if_type': i.if_type or '',
                'speed_mbps': int(i.speed_mbps or 0),
                'admin_status': (i.admin_status or '').upper(),
                'oper_status': (i.oper_status or '').upper(),
                'rx_bytes_sec': float(i.rx_bytes_sec or 0.0),
                'tx_bytes_sec': float(i.tx_bytes_sec or 0.0),
                'rx_errors': int(i.rx_errors or 0),
                'tx_errors': int(i.tx_errors or 0),
                'rx_power_dbm': round(float(i.rx_power_dbm), 2) if i.rx_power_dbm is not None else None,
                'tx_power_dbm': round(float(i.tx_power_dbm), 2) if i.tx_power_dbm is not None else None,
            }
            for i in ifaces
        ],
        'alarms': [
            {
                'id': a.id,
                'severity': a.severity or 'info',
                'source': a.source or '',
                'message': a.message or '',
                'alarm_type': a.alarm_type or '',
                'is_acknowledged': bool(a.is_acknowledged),
                'created_at': format_iso_ist(a.created_at) if a.created_at else None,
            }
            for a in alarms
        ],
        'downtime': [
            {
                'id': dt.id,
                'status': dt.status or '',
                'cause': dt.cause or '',
                'duration_seconds': int(dt.duration_seconds or 0),
                'started_at': format_iso_ist(dt.started_at) if dt.started_at else None,
                'resolved_at': format_iso_ist(dt.resolved_at) if dt.resolved_at else None,
            }
            for dt in downtime
        ],
    }), 200


@mobile_bp.route('/olts/<int:device_id>/overview', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_olt_overview(device_id: int):
    """Single-call compact OLT overview: KPIs, PON port summary, optics & top alarms."""
    user = get_current_authenticated_user()
    dev = (
        apply_device_tenant_scope(NetworkDevice.query.filter_by(id=device_id, is_deleted=False), NetworkDevice, user=user)
        .first()
    )
    if not dev:
        return jsonify({'success': False, 'error': 'OLT not found'}), 404

    pons = (
        OLTPonPort.query
        .filter_by(olt_id=dev.id, is_deleted=False)
        .order_by(OLTPonPort.slot_id.asc(), OLTPonPort.port_id.asc())
        .all()
    )
    alarms = (
        OLTAlarm.query
        .filter_by(olt_id=dev.id, is_resolved=False)
        .order_by(OLTAlarm.created_at.desc())
        .limit(15)
        .all()
    )

    return jsonify({
        'success': True,
        'olt': {
            'id': dev.id,
            'name': dev.name,
            'ip_address': dev.ip_address,
            'vendor': dev.vendor or '',
            'model': dev.model or '',
            'serial_number': dev.serial_number or '',
            'os_platform': dev.os_platform or '',
            'device_type': dev.device_type or 'gpon',
            'status': (dev.status or 'UNKNOWN').upper(),
            'site': dev.site or dev.location or '',
            'latency_ms': round(float(dev.last_response_time_ms or 0.0), 1),
            'cpu_usage': round(float(dev.cpu_usage or 0.0), 1),
            'memory_usage': round(float(dev.memory_usage or 0.0), 1),
            'temperature': round(float(dev.temperature or 0.0), 1) if dev.temperature is not None else None,
            'uptime_seconds': int(dev.uptime_seconds or 0),
            'total_onus': int(dev.total_onus or 0),
            'online_onus': int(dev.online_onus or 0),
            'offline_onus': int(dev.offline_onus or 0),
            'los_onus': int(dev.los_onus or 0),
            'last_polled_at': format_iso_ist(dev.last_polled_at) if dev.last_polled_at else None,
        },
        'pons': [
            {
                'id': p.id,
                'slot_id': p.slot_id,
                'port_id': p.port_id,
                'name': p.name or f'PON {p.port_id}',
                'oper_status': (p.oper_status or 'UNKNOWN').upper(),
                'registered_onus': int(p.registered_onus or 0),
                'online_onus': int(p.online_onus or 0),
                'offline_onus': int(p.offline_onus or 0),
                'los_count': int(p.los_count or 0),
                'tx_power_dbm': round(float(p.tx_power_dbm), 2) if p.tx_power_dbm is not None else None,
                'rx_power_dbm': round(float(p.rx_power_dbm), 2) if p.rx_power_dbm is not None else None,
                'avg_rx_power_dbm': round(float(p.avg_rx_power_dbm), 2) if p.avg_rx_power_dbm is not None else None,
                'lowest_rx_power_dbm': round(float(p.lowest_rx_power_dbm), 2) if p.lowest_rx_power_dbm is not None else None,
                'temperature_c': round(float(p.temperature_c), 1) if p.temperature_c is not None else None,
                'voltage_v': round(float(p.voltage_v), 2) if p.voltage_v is not None else None,
                'bias_current_ma': round(float(p.bias_current_ma), 1) if p.bias_current_ma is not None else None,
                'sfp_vendor': p.sfp_vendor or '',
                'sfp_serial': p.sfp_serial or '',
                'sfp_part_number': p.sfp_part_number or '',
                'wavelength': p.wavelength or '',
            }
            for p in pons
        ],
        'alarms': [
            {
                'id': a.id,
                'severity': a.severity or 'info',
                'source': a.source or '',
                'message': a.message or '',
                'is_acknowledged': bool(a.is_acknowledged),
                'created_at': format_iso_ist(a.created_at) if a.created_at else None,
            }
            for a in alarms
        ],
        'optical_summary': _compute_optical_summary(dev.id),
    }), 200


@mobile_bp.route('/search', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_global_search():
    """Bounded cross-fleet mobile search across devices, ONUs, and active alerts."""
    user = get_current_authenticated_user()
    q_raw = (request.args.get('q') or '').strip()
    if len(q_raw) < 2:
        return jsonify({'success': True, 'devices': [], 'onus': [], 'alerts': []}), 200

    like = f'%{q_raw}%'
    dev_q = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user)
    scoped_ids_sq = dev_q.with_entities(NetworkDevice.id).subquery()

    devs = (
        dev_q.filter(db.or_(
            NetworkDevice.name.ilike(like),
            NetworkDevice.ip_address.ilike(like),
            NetworkDevice.serial_number.ilike(like),
            NetworkDevice.site.ilike(like),
        ))
        .limit(12)
        .all()
    )
    onus = (
        OLTOnu.query
        .filter(OLTOnu.is_deleted.is_(False))
        .filter(OLTOnu.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
        .filter(db.or_(
            OLTOnu.name.ilike(like),
            OLTOnu.customer_name.ilike(like),
            OLTOnu.serial_number.ilike(like),
            OLTOnu.mac_address.ilike(like),
        ))
        .limit(12)
        .all()
    )
    alerts = (
        OLTAlarm.query
        .filter(OLTAlarm.is_resolved.is_(False))
        .filter(OLTAlarm.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
        .filter(db.or_(OLTAlarm.message.ilike(like), OLTAlarm.source.ilike(like)))
        .order_by(OLTAlarm.created_at.desc())
        .limit(10)
        .all()
    )

    return jsonify({
        'success': True,
        'devices': [
            {
                'id': d.id,
                'name': d.name,
                'ip_address': d.ip_address,
                'device_category': d.device_category or d.device_type or '',
                'status': (d.status or 'UNKNOWN').upper(),
                'site': d.site or d.location or '',
            }
            for d in devs
        ],
        'onus': [
            {
                'id': o.id,
                'olt_id': o.olt_id,
                'name': o.customer_name or o.name or f'ONU {o.onu_index}',
                'serial_number': o.serial_number or '',
                'status': (o.status or 'UNKNOWN').upper(),
                'rx_power_dbm': round(float(o.rx_power_dbm), 2) if o.rx_power_dbm is not None else None,
            }
            for o in onus
        ],
        'alerts': [
            {
                'id': a.id,
                'olt_id': a.olt_id,
                'severity': a.severity or 'info',
                'source': a.source or '',
                'message': a.message or '',
            }
            for a in alerts
        ],
    }), 200


@mobile_bp.route('/analytics/home', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_home_analytics():
    """Tenant-scoped 24h alert spike buckets, optical fleet health counts & top offline devices."""
    user = get_current_authenticated_user()
    dev_q = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user)
    scoped_ids_sq = dev_q.with_entities(NetworkDevice.id).subquery()

    now_utc = datetime.utcnow()
    ist_offset = timedelta(hours=5, minutes=30)
    cutoff_utc = now_utc - timedelta(hours=24)

    # 24 hourly buckets ending at the current hour (IST labels)
    bucket_keys = []
    bucket_labels = []
    bucket_counts = {}
    bucket_crit = {}
    bucket_warn = {}
    bucket_info = {}
    base_hour_utc = now_utc.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
    for idx in range(24):
        b_dt = base_hour_utc + timedelta(hours=idx)
        key = b_dt.strftime('%Y-%m-%d %H')
        ist_dt = b_dt + ist_offset
        bucket_keys.append(key)
        bucket_labels.append(ist_dt.strftime('%H:00'))
        bucket_counts[key] = 0
        bucket_crit[key] = 0
        bucket_warn[key] = 0
        bucket_info[key] = 0

    alarm_rows = (
        OLTAlarm.query
        .with_entities(OLTAlarm.created_at, func.lower(OLTAlarm.severity))
        .filter(OLTAlarm.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
        .filter(OLTAlarm.created_at >= cutoff_utc)
        .all()
    )
    for created_at, sev_low in alarm_rows:
        if created_at:
            k = created_at.strftime('%Y-%m-%d %H')
            if k in bucket_counts:
                bucket_counts[k] += 1
                s = str(sev_low or 'info').lower()
                if s == 'critical':
                    bucket_crit[k] += 1
                elif s in ('warning', 'major', 'minor'):
                    bucket_warn[k] += 1
                else:
                    bucket_info[k] += 1

    # Severity breakdown across active alerts
    sev_rows = (
        OLTAlarm.query
        .with_entities(func.lower(OLTAlarm.severity), func.count(OLTAlarm.id))
        .filter(OLTAlarm.is_resolved.is_(False))
        .filter(OLTAlarm.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
        .group_by(func.lower(OLTAlarm.severity))
        .all()
    )
    severity_counts = {'critical': 0, 'major': 0, 'warning': 0, 'minor': 0, 'info': 0}
    for sev, cnt in sev_rows:
        s = str(sev or 'info').lower()
        if s in severity_counts:
            severity_counts[s] += int(cnt)
        else:
            severity_counts['info'] += int(cnt)

    # Optical fleet health counts from OLTOnu.rx_power_dbm
    onu_base = (
        OLTOnu.query
        .filter(OLTOnu.is_deleted.is_(False))
        .filter(OLTOnu.olt_id.in_(db.session.query(scoped_ids_sq.c.id)))
    )
    optical_optimal = onu_base.filter(OLTOnu.rx_power_dbm.isnot(None), OLTOnu.rx_power_dbm >= -24.0).count()
    optical_marginal = onu_base.filter(OLTOnu.rx_power_dbm.isnot(None), OLTOnu.rx_power_dbm < -24.0, OLTOnu.rx_power_dbm >= -27.0).count()
    optical_critical = onu_base.filter(OLTOnu.rx_power_dbm.isnot(None), OLTOnu.rx_power_dbm < -27.0).count()
    optical_noddm = onu_base.filter(OLTOnu.rx_power_dbm.is_(None)).count()

    # Top offline devices (up to 5)
    top_offline_rows = (
        dev_q
        .filter(func.upper(NetworkDevice.status).in_(['OFFLINE', 'PING_UNAVAILABLE', 'DEGRADED', 'SNMP_UNAVAILABLE']))
        .order_by(NetworkDevice.last_offline_at.desc().nullslast(), NetworkDevice.active_alarms_count.desc())
        .limit(5)
        .all()
    )
    top_offline = [
        {
            'id': d.id,
            'name': d.name,
            'ip_address': d.ip_address,
            'device_category': d.device_category or d.device_type or '',
            'status': (d.status or 'UNKNOWN').upper(),
            'site': d.site or d.location or '',
            'last_offline_at': format_iso_ist(d.last_offline_at) if d.last_offline_at else None,
            'active_alarms_count': int(d.active_alarms_count or 0),
        }
        for d in top_offline_rows
    ]

    return jsonify({
        'success': True,
        'alert_spikes_24h': {
            'labels': bucket_labels,
            'counts': [bucket_counts[k] for k in bucket_keys],
            'critical': [bucket_crit[k] for k in bucket_keys],
            'warning': [bucket_warn[k] for k in bucket_keys],
            'info': [bucket_info[k] for k in bucket_keys],
            'total': sum(bucket_counts.values()),
        },
        'severity_counts': severity_counts,
        'optical_fleet': {
            'optimal': optical_optimal,
            'marginal': optical_marginal,
            'critical': optical_critical,
            'noddm': optical_noddm,
            'total': optical_optimal + optical_marginal + optical_critical + optical_noddm,
        },
        'top_offline': top_offline,
        'synced_at': format_iso_ist(now_utc),
    }), 200


@mobile_bp.route('/onus/<int:onu_id>/summary', methods=['GET'])
@auth_or_apikey_required('network:read')
def mobile_onu_summary(onu_id: int):
    """Single-call tenant-scoped ONU summary with optical trend, traffic KPIs & active outage status."""
    user = get_current_authenticated_user()
    onu = OLTOnu.query.filter_by(id=onu_id, is_deleted=False).first()
    if not onu:
        return jsonify({'success': False, 'error': 'ONU not found'}), 404

    olt = (
        apply_device_tenant_scope(NetworkDevice.query.filter_by(id=onu.olt_id, is_deleted=False), NetworkDevice, user=user)
        .first()
    )
    if not olt:
        return jsonify({'success': False, 'error': 'ONU not found'}), 404

    pon = db.session.get(OLTPonPort, onu.pon_port_id) if onu.pon_port_id else None
    active_outage = (
        ONUDowntimeLog.query
        .filter_by(onu_id=onu.id, status='ongoing')
        .order_by(ONUDowntimeLog.started_at.desc())
        .first()
    )
    last_outage = active_outage or (
        ONUDowntimeLog.query
        .filter_by(onu_id=onu.id)
        .order_by(ONUDowntimeLog.started_at.desc())
        .first()
    )

    def _rf(val, nd=2):
        return round(float(val), nd) if val is not None else None

    pon_avg_rx = None
    if onu.pon_port_id:
        avg_val = (
            db.session.query(func.avg(OLTOnu.rx_power_dbm))
            .filter(OLTOnu.pon_port_id == onu.pon_port_id, OLTOnu.is_deleted.is_(False), OLTOnu.rx_power_dbm.isnot(None))
            .scalar()
        )
        if avg_val is not None:
            pon_avg_rx = round(float(avg_val), 2)
        elif pon and pon.avg_rx_power_dbm is not None:
            pon_avg_rx = round(float(pon.avg_rx_power_dbm), 2)

    rx_val = _rf(onu.rx_power_dbm, 2)
    delta_vs_pon = round(rx_val - pon_avg_rx, 2) if (rx_val is not None and pon_avg_rx is not None) else None

    return jsonify({
        'success': True,
        'rx_thresholds': {
            'warn_low': -24.0,
            'crit_low': -27.0,
            'warn_high': -8.0,
            'crit_high': -5.0,
        },
        'onu': {
            'id': onu.id,
            'olt_id': onu.olt_id,
            'olt_name': olt.name,
            'parent_olt_name': olt.name,
            'olt_vendor': olt.vendor or '',
            'pon_port_id': onu.pon_port_id,
            'pon_name': (pon.name if pon else '') or '',
            'pon_avg_rx_dbm': pon_avg_rx,
            'delta_vs_pon_db': delta_vs_pon,
            'slot_id': pon.slot_id if pon else None,
            'port_id': pon.port_id if pon else None,
            'onu_index': onu.onu_index,
            'serial_number': onu.serial_number or '',
            'name': onu.name or '',
            'customer_name': onu.customer_name or onu.name or f'ONU {onu.onu_index}',
            'customer_id': onu.customer_id or '',
            'plan_name': onu.plan_name or '',
            'service_id': onu.service_id or '',
            'address': onu.address or '',
            'status': (onu.status or 'UNKNOWN').upper(),
            'offline_reason': onu.offline_reason or onu.last_down_reason or '',
            'rx_power_dbm': _rf(onu.rx_power_dbm, 2),
            'tx_power_dbm': _rf(onu.tx_power_dbm, 2),
            'olt_rx_power_dbm': _rf(onu.olt_rx_power_dbm, 2),
            'rx_power_baseline_dbm': _rf(onu.rx_power_baseline_dbm, 2),
            'rx_power_delta_db': _rf(onu.rx_power_delta_db, 2),
            'rx_power_trend': onu.rx_power_trend or 'NO_DATA',
            'temperature': _rf(onu.temperature, 1),
            'voltage': _rf(onu.voltage, 2),
            'bias_current': _rf(onu.bias_current, 1),
            'distance_m': int(onu.distance_m) if onu.distance_m is not None else None,
            'firmware_version': onu.firmware_version or '',
            'hardware_version': onu.hardware_version or '',
            'model': onu.model or '',
            'mac_address': onu.mac_address or '',
            'vlan_id': onu.vlan_id,
            'service_profile_id': onu.service_profile_id or '',
            'router_status': onu.router_status or '',
            'router_ip': onu.router_ip or '',
            'router_mac': onu.router_mac or '',
            'ont_lan_status': onu.ont_lan_status or '',
            'service_status': onu.service_status or '',
            'rx_rate_mbps': _rf(onu.rx_rate_mbps, 2) or 0.0,
            'tx_rate_mbps': _rf(onu.tx_rate_mbps, 2) or 0.0,
            'rx_peak_mbps': _rf(onu.rx_peak_mbps, 2) or 0.0,
            'tx_peak_mbps': _rf(onu.tx_peak_mbps, 2) or 0.0,
            'rx_pps': int(onu.rx_pps or 0),
            'tx_pps': int(onu.tx_pps or 0),
            'uptime_seconds': int(onu.uptime_seconds or 0),
            'downtime_seconds': int(onu.downtime_seconds or 0),
            'outages_count': int(onu.outages_count or 0),
            'reboot_count': int(onu.reboot_count or 0),
            'registration_failure_count': int(onu.registration_failure_count or 0),
            'availability_pct': _rf(onu.availability_pct, 2),
            'mttr_minutes': _rf(onu.mttr_minutes, 1),
            'last_online_at': format_iso_ist(onu.last_online_at) if onu.last_online_at else None,
            'last_offline_at': format_iso_ist(onu.last_offline_at) if onu.last_offline_at else None,
            'last_optical_sample_at': format_iso_ist(onu.last_optical_sample_at) if onu.last_optical_sample_at else None,
        },
        'active_outage': {
            'is_ongoing': bool(active_outage),
            'cause': (last_outage.cause if last_outage else '') or '',
            'status': (last_outage.status if last_outage else '') or '',
            'started_at': format_iso_ist(last_outage.started_at) if (last_outage and last_outage.started_at) else None,
            'resolved_at': format_iso_ist(last_outage.resolved_at) if (last_outage and last_outage.resolved_at) else None,
            'duration_seconds': int(last_outage.duration_seconds or 0) if last_outage else 0,
        } if last_outage else None,
    }), 200
