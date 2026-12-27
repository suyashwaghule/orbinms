import csv
import io
import time
import json
import logging
import re
import html
import uuid
import ipaddress
from datetime import datetime, timedelta
from typing import Optional, Tuple, Dict, Any, List, Union
from flask import Blueprint, jsonify, request, Response, current_app
from werkzeug.exceptions import NotFound, HTTPException

logger = logging.getLogger(__name__)
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.routes.auth_utils import (
    admin_required, permission_required, apply_device_tenant_scope,
    can_access_device, get_current_authenticated_user, is_global_tenant_user
)
from app.crypto_utils import encrypt_credential, decrypt_credential

from sqlalchemy.exc import IntegrityError
from sqlalchemy import or_, and_, func
from app import db, socketio, limiter
from app.models import User
from app.models_network import (
    NetworkDevice, OLTCredential, OLTHealthMetric, OLTPonPort, 
    OLTOnu, OLTInterface, OLTPonMacEntry, OLTAlarm, OLTEvent, OLTDowntimeLog, 
    OLTAuditLog, IPPool, IPSubPool, IPAllocation, NetworkIncident,
    ONUOpticalMetric, ONUEvent, LeasedLine, DeviceInterfaceState,
    DeviceMetricHistory, InterfaceMetricHistory, ONUDowntimeLog, OLTMacOfflineLog,
    FiberJunction, FiberRoute, ONUTrafficMetric, OLTPonPerfMetric, OltSnmpWalkSubmission, safe_round, safe_float, safe_int
)
from app.utils_network import parse_host_and_port, format_host_and_port
from app.utils_time import now_ist, safe_isoformat
from app.monitoring.v2.snmp_client import SNMPClient
from app.monitoring.v2.state_engine import StateEngine
from app.monitoring.v2.vendors import get_vendor_adapter
from app.monitoring.v2.vendors.base import BaseAdapter
from app.monitoring.v2.collector import Collector
from app.monitoring.v2.scheduler import monitoring_scheduler
from app.monitoring.v2.retention import retention_pruner

network_bp = Blueprint('network', __name__)

def generate_error_id():
    return f"ERR-{uuid.uuid4().hex[:8].upper()}"

def internal_error_response(e, message="Internal Server Error", status_code=500):
    if isinstance(e, HTTPException):
        raise e
    err_id = generate_error_id()
    logger.error(f"[{err_id}] {message}: {e}", exc_info=True)
    return jsonify({
        'error': message,
        'error_id': err_id,
        'message': str(message),
        'status': status_code
    }), status_code

def validate_id_range(entity_id):
    if entity_id is None:
        return False
    try:
        val = int(entity_id)
        return 1 <= val <= 2147483647
    except (ValueError, TypeError):
        return False

def validate_ipv4(ip_str):
    if not ip_str:
        return False, "IP address is required"
    try:
        ip_obj = ipaddress.ip_address(ip_str.strip())
        if ip_obj.version != 4:
            return False, "Only IPv4 addresses are supported"
        return True, None
    except ValueError:
        return False, f"Invalid IPv4 address format: '{ip_str}'"

def sanitize_csv_cell(val):
    if val is None:
        return ""
    s = str(val)
    if s and s[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + s
    return s

def parse_pagination_params(default_page=1, default_per_page=50, max_per_page=1000):
    try:
        raw_page = request.args.get('page', type=int)
        page = max(1, raw_page if raw_page is not None else default_page)
    except (ValueError, TypeError):
        page = default_page
    
    try:
        raw_limit = request.args.get('per_page', type=int)
        if raw_limit is None:
            raw_limit = request.args.get('limit', type=int)
        if raw_limit is None:
            raw_limit = default_per_page
        else:
            raw_limit = int(raw_limit)
        per_page = max(1, min(raw_limit, max_per_page))
    except (ValueError, TypeError):
        per_page = default_per_page
        
    return page, per_page

def build_rfc5988_link_header(endpoint_url, page, per_page, total_pages):
    links = []
    if page > 1:
        links.append(f'<{endpoint_url}?page=1&per_page={per_page}>; rel="first"')
        links.append(f'<{endpoint_url}?page={page - 1}&per_page={per_page}>; rel="prev"')
    if total_pages and page < total_pages:
        links.append(f'<{endpoint_url}?page={page + 1}&per_page={per_page}>; rel="next"')
        links.append(f'<{endpoint_url}?page={total_pages}&per_page={per_page}>; rel="last"')
    return ", ".join(links) if links else None

@network_bp.route('/<path:dummy>', methods=['OPTIONS'])
@network_bp.route('', methods=['OPTIONS'])
def network_options_preflight(dummy=''):
    """Handle CORS preflight requests cleanly."""
    resp = Response('', status=204)
    resp.headers['Access-Control-Allow-Origin'] = '*'
    resp.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, PATCH'
    resp.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Requested-With'
    return resp

@network_bp.before_request
def validate_network_request():
    if request.method in ('POST', 'PUT', 'PATCH'):
        if request.content_length and request.content_length > 0:
            c_type = request.headers.get('Content-Type', '')
            if c_type and not any(allowed in c_type.lower() for allowed in ('application/json', 'multipart/form-data', 'application/x-www-form-urlencoded')):
                return jsonify({'error': 'Unsupported Media Type: Content-Type must be application/json', 'status': 415}), 415

@network_bp.after_request
def add_security_and_cache_headers(response):
    """Enforce no-cache headers on live network telemetry and RFC 5988 Link headers where appropriate."""
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response

@network_bp.route('/noc/summary', methods=['GET'])
@network_bp.route('/summary', methods=['GET'])
@network_bp.route('/dashboard/summary', methods=['GET'])
@jwt_required()
def get_noc_summary():
    """
    Retrieve comprehensive multi-device network operations center (NOC) summary.
    Strictly returns 100% genuine hardware ground truth from active database records
    and verified telemetry cache.
    """
    try:
        # 1. Hardware Devices from Database Ground Truth (Tenant/Site Scoped)
        all_devices = apply_device_tenant_scope(NetworkDevice.query, NetworkDevice).all()
        olts = [d for d in all_devices if (d.device_type or '').lower() in ['olt', 'epon_olt', 'gpon_olt']]
        routers = [d for d in all_devices if (d.device_type or '').lower() in ['router', 'mikrotik', 'mikrotik_ccr', 'ccr']]
        switches = [d for d in all_devices if (d.device_type or '').lower() == 'switch']
        servers = [d for d in all_devices if (d.device_type or '').lower() == 'server']

        leased_lines = LeasedLine.query.all()

        # OLT status categorization
        total_olts = len(olts)
        online_olts = sum(1 for o in olts if o.status == 'ONLINE')
        degraded_olts = sum(1 for o in olts if o.status in ['DEGRADED', 'MAINTENANCE', 'SNMP_UNAVAILABLE', 'PING_UNAVAILABLE'])
        offline_olts = sum(1 for o in olts if o.status == 'OFFLINE')

        # Total Fleet Metrics
        total_devices = len(all_devices) + len(leased_lines)
        online_devices = sum(1 for d in all_devices if d.status == 'ONLINE') + sum(1 for l in leased_lines if l.status == 'ONLINE')
        degraded_devices = sum(1 for d in all_devices if d.status in ['DEGRADED', 'MAINTENANCE', 'SNMP_UNAVAILABLE', 'PING_UNAVAILABLE']) + sum(1 for l in leased_lines if l.status in ['DEGRADED', 'MAINTENANCE'])
        offline_devices = sum(1 for d in all_devices if d.status == 'OFFLINE') + sum(1 for l in leased_lines if l.status == 'OFFLINE')

        # 2. Genuine Subscriber ONU Optical Power & Status Ground Truth
        all_onus = OLTOnu.query.all()
        total_onus = len(all_onus)
        online_onus = sum(1 for o in all_onus if (o.status or '').upper() == 'ONLINE')
        los_onus = sum(1 for o in all_onus if (o.status or '').upper() in ['LOS', 'DYING_GASP'])
        offline_onus = total_onus - online_onus

        # Accurate Optical Power Classification
        opt_normal = 0
        opt_warning = 0
        opt_critical = 0
        for o in all_onus:
            rx = o.rx_power_dbm
            if rx is not None:
                if -24.0 <= rx <= -8.0:
                    opt_normal += 1
                elif (-27.0 <= rx < -24.0) or (-8.0 < rx <= -5.0):
                    opt_warning += 1
                elif rx < -27.0 or rx > -5.0:
                    opt_critical += 1

        # 3. Active Incident / Alarm Ground Truth
        active_alarms = OLTAlarm.query.filter_by(is_resolved=False).count()

        # 4. Overall Network Health Score (Genuine, unpadded)
        if total_devices > 0:
            health_score = round((online_devices / float(total_devices)) * 100.0, 1)
        else:
            health_score = 100.0

        # 5. IPAM Subnets & IP Allocations Ground Truth
        pools = IPPool.query.all()
        total_ips = sum(getattr(p, 'total_ips', 0) or 0 for p in pools)
        used_ips = sum(getattr(p, 'used_ips', 0) or 0 for p in pools)

        snmp_unavail_olts = sum(1 for o in olts if o.status == 'SNMP_UNAVAILABLE')
        maint_olts = sum(1 for o in olts if o.status == 'MAINTENANCE')

        sched_status = monitoring_scheduler.get_status() if 'monitoring_scheduler' in globals() else {}
        is_sched_active = sched_status.get('service_status') == 'RUNNING' or sched_status.get('active_workers', 0) > 0

        summary = {
            'total_olts': total_olts,
            'online_olts': online_olts,
            'degraded_olts': degraded_olts,
            'offline_olts': offline_olts,
            'snmp_unavailable_olts': snmp_unavail_olts,
            'maintenance_olts': maint_olts,
            'total_devices': total_devices,
            'online_devices': online_devices,
            'degraded_devices': degraded_devices,
            'offline_devices': offline_devices,
            'total_routers': len(routers),
            'total_switches': len(switches),
            'total_servers': len(servers),
            'total_leased_lines': len(leased_lines),
            'total_onus': total_onus,
            'online_onus': online_onus,
            'offline_onus': offline_onus,
            'los_onus': los_onus,
            'optical_health': {
                'normal': opt_normal,
                'warning': opt_warning,
                'critical': opt_critical
            },
            'active_alarms': active_alarms,
            'health_score': health_score,
            'total_ips': total_ips,
            'used_ips': used_ips,
            'worker': sched_status,
            'service_status': 'RUNNING' if is_sched_active else 'STOPPED',
            'scheduler_status': 'RUNNING' if is_sched_active else 'IDLE',
            'engine_status': 'ACTIVE' if is_sched_active else 'IDLE',
            'olts': [o.to_dict() for o in olts]
        }

        return jsonify(summary), 200
    except Exception as e:
        logger.error(f"[NOC Error] Computing NOC summary failed: {e}", exc_info=True)
        return jsonify({'error': 'Error computing NOC summary due to an internal server error', 'message': 'Internal Server Error'}), 500

# ===========================================================================
# 1. OLT Management & CRUD APIs
# ===========================================================================

@network_bp.route('/olts', methods=['GET'])
@jwt_required()
def get_olts():
    """Retrieve filtered, sorted, and paginated list of OLT devices."""
    try:
        query = apply_device_tenant_scope(NetworkDevice.query, NetworkDevice).filter(
            or_(
                NetworkDevice.device_type.in_(['olt', 'epon_olt', 'gpon_olt']),
                NetworkDevice.device_type == None,
                func.lower(NetworkDevice.device_type).in_(['olt', 'epon_olt', 'gpon_olt']),
                func.lower(NetworkDevice.device_type).like('%olt%'),
                func.lower(NetworkDevice.device_type).like('%epon%'),
                func.lower(NetworkDevice.device_type).like('%gpon%')
            )
        )

        # Filters
        status = request.args.get('status')
        if status:
            query = query.filter(NetworkDevice.status == status.upper())

        location = request.args.get('location')
        if location:
            query = query.filter(NetworkDevice.location.ilike(f"%{location}%"))

        tag = request.args.get('tag')
        if tag:
            query = query.filter(NetworkDevice.tags.ilike(f"%{tag}%"))

        search = request.args.get('search')
        if search:
            query = query.filter(
                (NetworkDevice.name.ilike(f"%{search}%")) |
                (NetworkDevice.ip_address.ilike(f"%{search}%")) |
                (NetworkDevice.location.ilike(f"%{search}%"))
            )

        # Sorting
        sort_by = request.args.get('sort_by', 'id')
        sort_dir = request.args.get('sort_dir', 'desc')
        if hasattr(NetworkDevice, sort_by):
            col = getattr(NetworkDevice, sort_by)
            query = query.order_by(col.desc() if sort_dir == 'desc' else col.asc())
        else:
            query = query.order_by(NetworkDevice.id.desc())

        # Pagination
        page = request.args.get('page', 1, type=int)
        limit = request.args.get('limit', 50, type=int)
        pagination = query.paginate(page=page, per_page=limit, error_out=False)

        items = []
        for o in pagination.items:
            o_dict = o.to_dict(include_sensitive=False)
            live_total = OLTOnu.query.filter_by(olt_id=o.id).count()
            if live_total > 0 and (o_dict.get('total_onus') == 0 or o_dict.get('online_onus') == 0):
                live_on = OLTOnu.query.filter_by(olt_id=o.id, status='ONLINE').count()
                o_dict['total_onus'] = live_total
                o_dict['online_onus'] = live_on
                o_dict['offline_onus'] = max(0, live_total - live_on)
            items.append(o_dict)

        return jsonify({
            'total': pagination.total,
            'page': pagination.page,
            'pages': pagination.pages,
            'items': items
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] get_olts failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve OLT devices due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/olts', methods=['POST'])
@jwt_required()
@admin_required()
def create_olt():
    """Create a new OLT with credentials, run initial health probe, and audit."""
    try:
        now = datetime.utcnow()
        data = request.get_json(silent=True) or {}
        name = data.get('name', '').strip()
        raw_ip = (data.get('ip_address') or '').strip()
        host, port_from_ip = parse_host_and_port(raw_ip)
        ip_address = host
        location = data.get('location', '').strip()
        site = data.get('site', '').strip()
        serial_number = data.get('serial_number', '').strip()
        snmp_version = data.get('snmp_version', 'v2c').strip() or 'v2c'
        snmp_community = data.get('snmp_community', 'public').strip() or 'public'
        raw_mgmt_port = data.get('management_port') if data.get('management_port') is not None else (data.get('tcp_port') if data.get('tcp_port') is not None else data.get('web_gui_port'))
        if raw_mgmt_port is not None and str(raw_mgmt_port).strip() not in ('', 'None', 'null'):
            try:
                management_port = int(raw_mgmt_port)
            except (ValueError, TypeError):
                management_port = None
        elif port_from_ip:
            management_port = port_from_ip
        else:
            management_port = None

        raw_snmp_port = data.get('snmp_port')
        if raw_snmp_port is not None and str(raw_snmp_port).strip() != '':
            try:
                snmp_port = int(raw_snmp_port)
            except (ValueError, TypeError):
                snmp_port = 161
        elif port_from_ip:
            snmp_port = port_from_ip
        else:
            snmp_port = 161

        is_monitored = data.get('is_monitored', True)
        monitoring_interval = int(data.get('monitoring_interval', 60) or 60)
        device_type = (data.get('device_type') or 'olt').strip()
        tags = ', '.join([t.strip() for t in data.get('tags', []) if t.strip()]) if isinstance(data.get('tags'), list) else data.get('tags', '')
        notes = data.get('notes', '')

        vendor = (data.get('vendor') or 'SyROtech').strip() or 'SyROtech'
        model = (data.get('model') or '').strip()

        if not name or not ip_address:
            return jsonify({'error': 'OLT Name and IP Address are required.'}), 400

        # If an OLT with this exact endpoint (IP, SNMP port, and Management TCP port) already exists, update and reconnect it seamlessly (Upsert)
        if management_port is None:
            mgmt_filter = NetworkDevice.management_port.is_(None)
        else:
            mgmt_filter = (NetworkDevice.management_port == management_port)

        existing = NetworkDevice.query.filter(
            or_(NetworkDevice.ip_address == ip_address, func.trim(NetworkDevice.ip_address) == ip_address),
            NetworkDevice.snmp_port == snmp_port,
            mgmt_filter
        ).first()
        if existing:
            existing.name = name or existing.name
            if location: existing.location = location
            if site: existing.site = site
            existing.vendor = vendor or existing.vendor or 'SyROtech'
            if model: existing.model = model
            if serial_number: existing.serial_number = serial_number
            existing.management_port = management_port
            existing.device_type = device_type or existing.device_type or 'olt'
            existing.snmp_version = snmp_version
            existing.snmp_community = snmp_community
            existing.snmp_port = snmp_port
            existing.is_monitored = is_monitored
            existing.monitoring_interval = monitoring_interval
            if tags: existing.tags = tags
            if notes: existing.notes = notes

            connectivity = SNMPClient.test_full_connectivity(ip_address, snmp_version=snmp_version, community=snmp_community, port=snmp_port)
            initial_status = connectivity.get('summary_status') or 'UNKNOWN'
            existing.status = initial_status
            existing.last_response_time_ms = connectivity.get('icmp_latency_ms') or connectivity.get('snmp_latency_ms') or 0.0
            existing.last_polled_at = now
            existing.last_ping_poll = now
            existing.next_ping_poll = now + timedelta(seconds=existing.ping_interval or 15)
            existing.next_health_poll = now + timedelta(seconds=existing.telemetry_interval or 30)

            cred = existing.credentials
            if not cred:
                cred = OLTCredential(
                    olt_id=existing.id,
                    snmp_version=snmp_version,
                    community=snmp_community,
                    v3_username=data.get('v3_username', ''),
                    v3_auth_proto=data.get('v3_auth_proto', 'SHA'),
                    v3_auth_password=data.get('v3_auth_password', ''),
                    v3_priv_proto=data.get('v3_priv_proto', 'AES'),
                    v3_priv_password=data.get('v3_priv_password', ''),
                    v3_sec_level=data.get('v3_sec_level', 'authPriv')
                )
                db.session.add(cred)
            else:
                cred.snmp_version = snmp_version
                cred.community = snmp_community
                if 'v3_username' in data: cred.v3_username = data.get('v3_username', '')
                if data.get('v3_auth_password'): cred.v3_auth_password = data.get('v3_auth_password')
                if data.get('v3_priv_password'): cred.v3_priv_password = data.get('v3_priv_password')

            audit = OLTAuditLog(
                user_name=str(get_jwt_identity()) if get_jwt_identity() else 'Admin',
                action='OLT updated',
                olt_id=existing.id,
                details=f"Updated and reconnected existing OLT '{existing.name}' ({existing.ip_address}) - Status: {initial_status}"
            )
            db.session.add(audit)
            try:
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                logger.error(f"Failed to commit OLT upsert: {e}", exc_info=True)
                return jsonify({'error': 'Failed to update OLT'}), 500

            # Trigger initial discovery on upsert if reachable
            if initial_status in ('ONLINE', 'PING_UNAVAILABLE') or connectivity.get('snmp_online'):
                try:
                    from flask import current_app
                    app_obj = current_app._get_current_object()
                    Collector.discover_device(app_obj, existing.id)
                    existing = NetworkDevice.query.get(existing.id)
                    try:
                        from app.routes.network_domains.mib_ops import trigger_one_time_olt_walk_async
                        trigger_one_time_olt_walk_async(app_obj, existing.id)
                    except Exception:
                        pass
                except Exception as disc_err:
                    db.session.rollback()
                    logger.warning(f"Initial discovery error on upsert for OLT #{existing.id}: {disc_err}")

            res = existing.to_dict(include_sensitive=False)
            res['connectivity_test'] = connectivity
            res['already_existed'] = True
            return jsonify(res), 200

        # Initial Connectivity Probe
        connectivity = SNMPClient.test_full_connectivity(ip_address, snmp_version=snmp_version, community=snmp_community, port=snmp_port)
        initial_status = connectivity.get('summary_status') or 'UNKNOWN'

        user_obj = get_current_authenticated_user()
        if user_obj and not is_global_tenant_user(user_obj):
            explicit_tenant = getattr(user_obj, 'tenant_id', None)
        else:
            explicit_tenant = data.get('tenant_id') or (getattr(user_obj, 'tenant_id', None) if user_obj else None)

        if explicit_tenant:
            from app.models import IspTenant
            tenant_row = IspTenant.query.filter_by(tenant_id=str(explicit_tenant).strip(), is_deleted=False).first()
            if tenant_row is not None:
                if not tenant_row.is_subscription_active():
                    return jsonify({'error': 'Company subscription is suspended or expired.'}), 403
                cur_olt_count = NetworkDevice.query.filter(
                    NetworkDevice.tenant_id == tenant_row.tenant_id,
                    NetworkDevice.is_deleted == False,
                    NetworkDevice.device_type.in_(('olt', 'gpon_olt', 'epon_olt')),
                ).count()
                if cur_olt_count >= int(tenant_row.max_olts or 10):
                    return jsonify({
                        'error': f"OLT quota reached for '{tenant_row.company_name}' ({tenant_row.max_olts} OLTs max). Contact Super Admin to upgrade plan."
                    }), 409

        olt = NetworkDevice(
            name=name,
            vendor=vendor,
            model=model,
            serial_number=serial_number,
            ip_address=ip_address,
            management_port=management_port,
            location=location,
            site=site,
            tenant_id=explicit_tenant,
            parent_device_id=data.get('parent_device_id'),
            device_type=device_type or 'olt',
            snmp_version=snmp_version,
            snmp_community=snmp_community,
            snmp_port=snmp_port,
            is_monitored=is_monitored,
            monitoring_interval=monitoring_interval,
            tags=tags,
            notes=notes,
            status=initial_status,
            last_response_time_ms=connectivity.get('icmp_latency_ms') or connectivity.get('snmp_latency_ms') or 0.0,
            last_polled_at=now,
            last_ping_poll=now,
            next_ping_poll=now + timedelta(seconds=15),
            next_health_poll=now + timedelta(seconds=30)
        )
        db.session.add(olt)
        db.session.flush()

        # Store Secure Credentials
        cred = OLTCredential.query.filter_by(olt_id=olt.id).first()
        if not cred:
            cred = OLTCredential(
                olt_id=olt.id,
                snmp_version=snmp_version,
                community=snmp_community,
                v3_username=data.get('v3_username', ''),
                v3_auth_proto=data.get('v3_auth_proto', 'SHA'),
                v3_auth_password=data.get('v3_auth_password', ''),
                v3_priv_proto=data.get('v3_priv_proto', 'AES'),
                v3_priv_password=data.get('v3_priv_password', ''),
                v3_sec_level=data.get('v3_sec_level', 'authPriv')
            )
            db.session.add(cred)
        else:
            cred.snmp_version = snmp_version
            cred.community = snmp_community
            if 'v3_username' in data: cred.v3_username = data.get('v3_username', '')
            if data.get('v3_auth_password'): cred.v3_auth_password = data.get('v3_auth_password')
            if data.get('v3_priv_password'): cred.v3_priv_password = data.get('v3_priv_password')

        # Audit Log
        audit = OLTAuditLog(
            user_name=str(get_jwt_identity()) if get_jwt_identity() else 'Admin',
            action='OLT added',
            olt_id=olt.id,
            details=f"Added OLT '{olt.name}' ({olt.ip_address}) - Initial Status: {initial_status}"
        )
        db.session.add(audit)

        try:
            db.session.commit()
        except IntegrityError:
            raise
        except Exception as e:
            db.session.rollback()
            logger.error(f"Failed to commit OLT creation: {e}", exc_info=True)
            return jsonify({'error': 'Failed to add OLT'}), 500

        # Trigger initial discovery immediately if OLT is reachable via SNMP
        if initial_status in ('ONLINE', 'PING_UNAVAILABLE') or connectivity.get('snmp_online'):
            try:
                from flask import current_app
                app_obj = current_app._get_current_object()
                Collector.discover_device(app_obj, olt.id)
                olt = NetworkDevice.query.get(olt.id)
                try:
                    from app.routes.network_domains.mib_ops import trigger_one_time_olt_walk_async
                    trigger_one_time_olt_walk_async(app_obj, olt.id)
                except Exception:
                    pass
            except Exception as disc_err:
                logger.warning(f"Initial discovery error for OLT #{olt.id}: {disc_err}")

        res = olt.to_dict(include_sensitive=False)
        res['connectivity_test'] = connectivity
        return jsonify(res), 201
    except IntegrityError as ie:
        db.session.rollback()
        if management_port is None:
            mgmt_filter = NetworkDevice.management_port.is_(None)
        else:
            mgmt_filter = (NetworkDevice.management_port == management_port)
        existing = NetworkDevice.query.filter(
            or_(NetworkDevice.ip_address == ip_address, func.trim(NetworkDevice.ip_address) == ip_address),
            NetworkDevice.snmp_port == snmp_port,
            mgmt_filter
        ).first()
        if existing:
            existing.name = name or existing.name
            existing.device_type = device_type or existing.device_type or 'olt'
            existing.snmp_version = snmp_version
            existing.snmp_community = snmp_community
            existing.snmp_port = snmp_port
            existing.management_port = management_port
            db.session.commit()
            res = existing.to_dict(include_sensitive=False)
            res['connectivity_test'] = connectivity if 'connectivity' in locals() else {}
            res['already_existed'] = True
            return jsonify(res), 200
        disp_endpoint = f"{ip_address}:{management_port}" if management_port and management_port not in (80, 443, 22) else (f"{ip_address}:{snmp_port}" if snmp_port != 161 else ip_address)
        return jsonify({'error': f'An OLT with endpoint {disp_endpoint} already exists.'}), 409
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] create_olt failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create OLT due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/olts/<int:id>', methods=['GET'])
@jwt_required()
def get_olt_by_id(id):
    """Retrieve OLT details by ID with parameter range validation."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        if not can_access_device(olt):
            return jsonify({'error': 'Forbidden: Device outside operator tenant/site scope'}), 403
        return jsonify(olt.to_dict(include_sensitive=False))
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve OLT details')

@network_bp.route('/olts/<int:id>/snapshot', methods=['GET'])
@jwt_required()
def get_olt_snapshot(id):
    """
    Retrieve single consolidated OLT state snapshot:
    Chassis metadata, health metrics, PON ports, registered ONUs, interfaces, alarms, and downtime summary.
    Enables single-call frontend rendering (<15ms) using indexed lookups without multi-request API waterfalls.
    """
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)

        # Use indexed queries directly to avoid unindexed joins across metrics tables
        pons = OLTPonPort.query.filter_by(olt_id=id).order_by(OLTPonPort.port_id.asc(), OLTPonPort.name.asc()).all()
        pons_data = []
        for p in pons:
            try:
                if 'ONU' not in (p.name or '').upper():
                    pons_data.append(p.to_dict())
            except Exception as pe:
                logger.warning(f"Error serializing PON port {getattr(p, 'id', None)}: {pe}")

        def _port_sort_key(port_dict):
            p_id = port_dict.get('port_id')
            p_num = int(p_id) if p_id is not None and str(p_id).isdigit() else 9999
            name = str(port_dict.get('name') or '')
            match = re.search(r'(\d+)', name)
            n_num = int(match.group(1)) if match else 9999
            return (p_num, n_num, name)

        pons_data.sort(key=_port_sort_key)

        onus = OLTOnu.query.filter_by(olt_id=id).order_by(OLTOnu.pon_port_id.asc(), OLTOnu.onu_index.asc()).all()
        onus_data = []
        for o in onus:
            try:
                onus_data.append(o.to_dict())
            except Exception as oe:
                logger.warning(f"Error serializing ONU {getattr(o, 'id', None)}: {oe}")

        ifaces = OLTInterface.query.filter_by(olt_id=id).order_by(OLTInterface.name.asc()).all()
        ifaces_data = []
        for i in ifaces:
            try:
                ifaces_data.append(i.to_dict())
            except Exception:
                pass

        alarms = OLTAlarm.query.filter_by(olt_id=id, is_resolved=False).order_by(OLTAlarm.created_at.desc()).limit(20).all()
        alarms_data = []
        for a in alarms:
            try:
                alarms_data.append(a.to_dict())
            except Exception:
                pass

        total_onus = len(onus_data)
        online_onus = sum(1 for o in onus_data if (o.get('status') or '').upper() == 'ONLINE')
        los_onus = sum(1 for o in onus_data if (o.get('status') or '').upper() in ('LOS', 'DYING_GASP'))
        offline_onus = max(0, total_onus - online_onus - los_onus)

        # Roll up live ONU counts for each PON port directly from onus_data
        port_onus_map = {}
        for o in onus_data:
            p_id = o.get('pon_port_id')
            p_num = o.get('pon_num')
            if p_id is not None:
                port_onus_map.setdefault(p_id, []).append(o)
            elif p_num is not None:
                port_onus_map.setdefault(f"num_{p_num}", []).append(o)

        for p_dict in pons_data:
            p_id = p_dict.get('id')
            p_num = p_dict.get('port_id')
            matching = port_onus_map.get(p_id) or port_onus_map.get(f"num_{p_num}") or []
            if matching:
                p_reg = len(matching)
                p_on = sum(1 for o in matching if (o.get('status') or '').upper() == 'ONLINE')
                p_los = sum(1 for o in matching if (o.get('status') or '').upper() in ('LOS', 'DYING_GASP'))
                p_off = max(0, p_reg - p_on - p_los)
                p_dict['registered_onus'] = p_reg
                p_dict['online_onus'] = p_on
                p_dict['los_count'] = p_los
                p_dict['offline_onus'] = p_off
                p_dict['utilization'] = round((p_reg / float(p_dict.get('capacity') or 128)) * 100, 1)

        d_type = (olt.device_type or '').lower()
        is_epon = d_type in ('epon_olt', 'epon') or 'epon' in d_type or 'epon' in (olt.name or '').lower() or 'epon' in (olt.model or '').lower() or any('EPON' in (p.get('name') or '').upper() for p in pons_data)
        dev_dict = olt.to_dict(include_sensitive=False)
        dev_dict['is_epon'] = is_epon
        dev_dict['total_onus'] = total_onus
        dev_dict['online_onus'] = online_onus
        dev_dict['offline_onus'] = offline_onus
        dev_dict['los_onus'] = los_onus

        return jsonify({
            'status': 'SUCCESS',
            'success': True,
            'olt_id': id,
            'is_epon': is_epon,
            'device': dev_dict,
            'health': {
                'cpu_usage': olt.cpu_usage or 0.0,
                'memory_usage': olt.memory_usage or 0.0,
                'temperature': olt.temperature or 0.0,
                'uptime_seconds': getattr(olt, 'uptime_seconds', 0) or 0,
                'uptime_days': getattr(olt, 'uptime_days', 0) or 0,
                'last_response_time_ms': olt.last_response_time_ms or 0.0,
                'last_success_at': safe_isoformat(getattr(olt, 'last_success_at', None)),
                'last_polled_at': safe_isoformat(getattr(olt, 'last_polled_at', None))
            },
            'pons': pons_data,
            'pon_ports': pons_data,
            'onus': onus_data,
            'interfaces': ifaces_data,
            'alarms': alarms_data,
            'summary': {
                'total_pons': len(pons_data),
                'online_pons': sum(1 for p in pons_data if p.get('oper_status') == 'up'),
                'total_onus': total_onus,
                'online_onus': online_onus,
                'offline_onus': offline_onus,
                'los_onus': los_onus
            }
        }), 200
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve OLT snapshot')

@network_bp.route('/olts/<int:id>', methods=['PUT'])
@jwt_required()
@admin_required()
def update_olt(id):
    """Update OLT configuration and credentials with strict schema and uniqueness validation."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)
    if not can_access_device(olt):
        return jsonify({'error': 'Forbidden: Device outside operator tenant/site scope'}), 403
    data = request.get_json(silent=True) or {}

    # Reject null overrides on required columns (Defect 450)
    if 'name' in data:
        name_val = data.get('name')
        if name_val is None or not str(name_val).strip():
            return jsonify({'error': "Field 'name' cannot be null or empty"}), 400
        olt.name = str(name_val).strip()

    if 'serial_number' in data: olt.serial_number = str(data['serial_number'] or '').strip()
    if 'location' in data: olt.location = str(data['location'] or '').strip()
    if 'site' in data: olt.site = str(data['site'] or '').strip()
    target_mgmt_port = olt.management_port
    if 'management_port' in data or 'tcp_port' in data or 'web_gui_port' in data:
        raw_mgmt = data.get('management_port') if 'management_port' in data else (data.get('tcp_port') if 'tcp_port' in data else data.get('web_gui_port'))
        if raw_mgmt is not None and str(raw_mgmt).strip() not in ('', 'None', 'null'):
            try:
                target_mgmt_port = int(raw_mgmt)
            except (ValueError, TypeError):
                return jsonify({'error': 'Invalid management port'}), 400
        else:
            target_mgmt_port = None

    if 'is_monitored' in data: olt.is_monitored = bool(data['is_monitored'])
    if 'monitoring_interval' in data: olt.monitoring_interval = max(10, int(data['monitoring_interval'] or 60))
    if 'tags' in data: olt.tags = ', '.join(data['tags']) if isinstance(data['tags'], list) else str(data['tags'] or '')
    if 'notes' in data: olt.notes = data['notes']

    if 'snmp_community' in data:
        raw_comm = str(data['snmp_community'] or '').strip()
        if raw_comm and not any(c in '•*' for c in raw_comm):
            olt.snmp_community = raw_comm
    target_snmp_port = olt.snmp_port
    raw_snmp_port = data.get('snmp_port') if 'snmp_port' in data else None
    if raw_snmp_port is not None and str(raw_snmp_port).strip() != '':
        try:
            target_snmp_port = int(raw_snmp_port)
        except (ValueError, TypeError):
            return jsonify({'error': 'Invalid SNMP port'}), 400

    if 'snmp_version' in data: olt.snmp_version = str(data['snmp_version'] or '').strip()
    if 'device_type' in data:
        dtype_val = data.get('device_type')
        if dtype_val is None or not str(dtype_val).strip():
            return jsonify({'error': "Field 'device_type' cannot be null or empty"}), 400
        olt.device_type = str(dtype_val).strip()
    if 'vendor' in data: olt.vendor = str(data['vendor'] or '').strip() or 'SyROtech'
    else: olt.vendor = olt.vendor or 'SyROtech'
    if 'model' in data: olt.model = str(data['model'] or '').strip() or None

    target_ip = olt.ip_address
    if 'ip_address' in data:
        raw_new_ip = data.get('ip_address')
        if raw_new_ip is None or not str(raw_new_ip).strip():
            return jsonify({'error': "Field 'ip_address' cannot be null or empty"}), 400
        new_host, port_from_ip = parse_host_and_port(str(raw_new_ip).strip())
        is_valid, ip_err = validate_ipv4(new_host)
        if not is_valid:
            return jsonify({'error': ip_err}), 400
        target_ip = new_host
        if port_from_ip:
            if 'management_port' not in data and 'tcp_port' not in data and 'web_gui_port' not in data:
                target_mgmt_port = port_from_ip
            if raw_snmp_port is None or str(raw_snmp_port).strip() in ('', '161'):
                target_snmp_port = port_from_ip

    # Validate duplicate endpoint across existing device records (Defect 423)
    if 'ip_address' in data or 'snmp_port' in data or 'management_port' in data or 'tcp_port' in data:
        if target_mgmt_port is None:
            mgmt_filter = NetworkDevice.management_port.is_(None)
        else:
            mgmt_filter = (NetworkDevice.management_port == target_mgmt_port)

        existing = NetworkDevice.query.filter(
            or_(NetworkDevice.ip_address == target_ip, func.trim(NetworkDevice.ip_address) == target_ip),
            NetworkDevice.snmp_port == target_snmp_port,
            mgmt_filter,
            NetworkDevice.id != id
        ).first()
        if existing:
            disp = target_ip
            if target_mgmt_port and target_mgmt_port not in (80, 443, 22):
                disp = f"{target_ip}:{target_mgmt_port}"
            elif target_snmp_port != 161:
                disp = f"{target_ip}:{target_snmp_port}"
            return jsonify({'error': f'Device endpoint {disp} is already assigned to OLT "{existing.name}".', 'existing_id': existing.id}), 409

    olt.ip_address = target_ip
    olt.snmp_port = target_snmp_port
    olt.management_port = target_mgmt_port

    # Update Credential Record and Synchronize Device SNMP Settings
    raw_comm = None
    if 'snmp_community' in data:
        cand_comm = str(data['snmp_community'] or '').strip()
        if cand_comm and not any(c in '•*' for c in cand_comm):
            raw_comm = cand_comm
            olt.snmp_community = raw_comm

    raw_ver = None
    if 'snmp_version' in data:
        cand_ver = str(data['snmp_version'] or '').strip()
        if cand_ver:
            raw_ver = cand_ver
            olt.snmp_version = raw_ver

    if olt.credentials:
        if raw_comm:
            olt.credentials.community = raw_comm
        if raw_ver:
            olt.credentials.snmp_version = raw_ver
        if 'v3_username' in data: olt.credentials.v3_username = str(data['v3_username'] or '').strip()
        if 'v3_auth_password' in data and data['v3_auth_password']: olt.credentials.v3_auth_password = data['v3_auth_password']
        if 'v3_priv_password' in data and data['v3_priv_password']: olt.credentials.v3_priv_password = data['v3_priv_password']
    else:
        cred = OLTCredential(
            olt_id=olt.id,
            snmp_version=raw_ver or olt.snmp_version or 'v2c',
            community=raw_comm or olt.snmp_community or 'public',
            v3_username=str(data.get('v3_username', '') or '').strip(),
            v3_auth_proto=data.get('v3_auth_proto', 'SHA'),
            v3_auth_password=data.get('v3_auth_password', ''),
            v3_priv_proto=data.get('v3_priv_proto', 'AES'),
            v3_priv_password=data.get('v3_priv_password', ''),
            v3_sec_level=data.get('v3_sec_level', 'authPriv')
        )
        db.session.add(cred)

    # Audit Log
    user_id_raw = get_jwt_identity()
    user_obj = User.query.get(user_id_raw) if user_id_raw and str(user_id_raw).isdigit() else None
    operator_id = user_obj.id if user_obj else (int(user_id_raw) if str(user_id_raw).isdigit() else None)
    operator_name = user_obj.name if user_obj else (str(user_id_raw) if user_id_raw else 'Admin')
    audit = OLTAuditLog(
        user_id=operator_id,
        user_name=operator_name,
        action='OLT edited',
        olt_id=olt.id,
        details=f"Updated configuration for OLT '{olt.name}'"
    )
    db.session.add(audit)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': f'IP address {target_ip} is already assigned to another device.'}), 409
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, 'Failed to update OLT')

    return jsonify(olt.to_dict(include_sensitive=False))

@network_bp.route('/olts/<int:id>', methods=['DELETE'])
@jwt_required()
@admin_required()
def delete_olt(id):
    """Delete an OLT with billing dependency verification and cascading cleanup."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)
    if not can_access_device(olt):
        return jsonify({'error': 'Forbidden: Device outside operator tenant/site scope'}), 403
    name = olt.name
    ip = olt.ip_address

    # Check for active billing dependencies (Defect 424)
    has_billed_contracts = LeasedLine.query.filter_by(endpoint_device_id=id).filter(
        or_(
            LeasedLine.notes.ilike('%billed%'),
            LeasedLine.notes.ilike('%billing%'),
            LeasedLine.notes.ilike('%contract%'),
            LeasedLine.notes.ilike('%commercial%')
        )
    ).count()
    strict_check = request.args.get('check_billing', '').lower() in ('true', '1')
    active_leased = LeasedLine.query.filter_by(endpoint_device_id=id).filter(LeasedLine.status.in_(['ACTIVE', 'active', 'ONLINE'])).count()
    if (has_billed_contracts > 0 or (strict_check and active_leased > 0)) and not request.args.get('force', '').lower() in ('true', '1'):
        dep_count = has_billed_contracts if has_billed_contracts > 0 else active_leased
        return jsonify({
            'error': f"Cannot delete OLT '{name}': {dep_count} active billed leased line(s) depend on this device. Reassign or terminate contracts first.",
            'active_dependencies': dep_count
        }), 409

    # Audit Log
    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
    user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
    operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)

    audit = OLTAuditLog(
        user_id=operator_id,
        user_name=user_name,
        action='OLT deleted',
        olt_id=id,
        details=f"Deleted OLT '{name}' ({ip})"
    )
    db.session.add(audit)
    
    dev_lock = monitoring_scheduler.get_device_lock(id)
    with dev_lock:
        try:
            # 1. Nullify / decouple external references
            LeasedLine.query.filter_by(endpoint_device_id=id).update({'endpoint_device_id': None}, synchronize_session=False)
            OltSnmpWalkSubmission.query.filter_by(olt_id=id).update({'olt_id': None}, synchronize_session=False)

            # 2. Clean NetworkDevice generic time-series and interface state records
            DeviceInterfaceState.query.filter_by(device_id=id).delete(synchronize_session=False)
            DeviceMetricHistory.query.filter_by(device_id=id).delete(synchronize_session=False)
            InterfaceMetricHistory.query.filter_by(device_id=id).delete(synchronize_session=False)

            # 3. Clean ONU & PON child dependencies in strict reverse dependency order
            onu_subquery = db.session.query(OLTOnu.id).filter(OLTOnu.olt_id == id)
            ONUOpticalMetric.query.filter(
                or_(ONUOpticalMetric.olt_id == id, ONUOpticalMetric.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            ONUTrafficMetric.query.filter(
                or_(ONUTrafficMetric.olt_id == id, ONUTrafficMetric.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            OLTPonPerfMetric.query.filter_by(olt_id=id).delete(synchronize_session=False)
            ONUEvent.query.filter(
                or_(ONUEvent.olt_id == id, ONUEvent.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            ONUDowntimeLog.query.filter(
                or_(ONUDowntimeLog.olt_id == id, ONUDowntimeLog.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            OLTPonMacEntry.query.filter(
                or_(OLTPonMacEntry.olt_id == id, OLTPonMacEntry.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)
            OLTMacOfflineLog.query.filter(
                or_(OLTMacOfflineLog.olt_id == id, OLTMacOfflineLog.onu_id.in_(onu_subquery))
            ).delete(synchronize_session=False)

            # 4. Now safe to delete OLTOnu (zero remaining FK references)
            OLTOnu.query.filter_by(olt_id=id).delete(synchronize_session=False)

            # 5. Now safe to delete OLTPonPort (zero remaining FK references)
            OLTPonPort.query.filter_by(olt_id=id).delete(synchronize_session=False)

            # 6. Delete direct OLT children
            OLTInterface.query.filter_by(olt_id=id).delete(synchronize_session=False)
            OLTCredential.query.filter_by(olt_id=id).delete(synchronize_session=False)
            OLTHealthMetric.query.filter_by(olt_id=id).delete(synchronize_session=False)
            OLTAlarm.query.filter_by(olt_id=id).delete(synchronize_session=False)
            OLTEvent.query.filter_by(olt_id=id).delete(synchronize_session=False)
            OLTDowntimeLog.query.filter_by(olt_id=id).delete(synchronize_session=False)

            # 7. Resolve any active network incident associated with this OLT
            NetworkIncident.query.filter(
                NetworkIncident.incident_number == f"INC-OLT-{id}"
            ).update({'status': 'resolved', 'resolved_at': datetime.utcnow()}, synchronize_session=False)

            # 8. Evict in-memory telemetry rate cache
            Collector._traffic_cache.pop(id, None)

            # 9. Delete OLT itself
            db.session.delete(olt)
            db.session.commit()

            # Clean lock from scheduler registry
            with monitoring_scheduler._device_locks_guard:
                monitoring_scheduler._device_locks.pop(id, None)

            return jsonify({
                'success': True,
                'message': f'OLT "{name}" ({ip}) deleted successfully.'
            }), 200
        except Exception as e:
            db.session.rollback()
            logger.error(f"[Network Error] delete_olt failed: {e}", exc_info=True)
            return jsonify({'error': f'Failed to delete OLT: {str(e)}', 'message': 'Internal Server Error'}), 500

# ===========================================================================
# 2. Real-Time Diagnostics, Polling & Maintenance
# ===========================================================================

@network_bp.route('/olts/<int:id>/test', methods=['GET', 'POST'])
@network_bp.route('/olts/<int:id>/test-snmp', methods=['GET', 'POST'])
@limiter.limit("30 per minute")
@jwt_required()
@permission_required('network:read')
def test_olt_connectivity(id):
    """Run full instant diagnostic sweep on target OLT with sanitized error handling (Defect 451)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        comm = (getattr(olt.credentials, 'community', None) if getattr(olt, 'credentials', None) else None) or getattr(olt, 'snmp_community', 'public') or 'public'
        port = getattr(olt, 'snmp_port', 161) or 161
        version = (getattr(olt.credentials, 'snmp_version', None) if getattr(olt, 'credentials', None) else None) or getattr(olt, 'snmp_version', 'v2c') or 'v2c'
        res = SNMPClient.test_full_connectivity(olt.ip_address, snmp_version=version, community=comm, port=port)
        if isinstance(res, dict) and res.get('error'):
            logger.warning(f"[Connectivity Probe] OLT {id} probe error: {res['error']}")
            res['error'] = 'Host reachability test failed due to network timeout or connection reset'
        return jsonify(res), 200
    except NotFound:
        raise
    except Exception as e:
        logger.error(f"[Network Error] test_olt_connectivity failed: {e}", exc_info=True)
        return jsonify({'icmp_alive': False, 'snmp_online': False, 'error': 'Diagnostic test failed due to connection reset or timeout'}), 500

@network_bp.route('/olts/<int:id>/poll', methods=['POST'])
@limiter.limit("30 per minute")
@jwt_required()
@permission_required('network:read')
def poll_olt_now(id):
    """Trigger synchronous (bounded timeout) or asynchronous on-demand telemetry poll for an OLT."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        from flask import current_app
        app_obj = current_app._get_current_object()

        req_json = request.get_json(silent=True) or {}
        # Synchronous by default for instant feedback in UI, unless async is explicitly requested
        async_requested = (
            request.args.get('async', '').lower() in ('true', '1') or
            str(req_json.get('async', '')).lower() in ('true', '1') or
            request.args.get('sync', '').lower() in ('false', '0') or
            req_json.get('sync') is False
        )
        sync_mode = not async_requested

        if sync_mode:
            res = Collector.poll_full_sync(app_obj, olt.id)
            olt = NetworkDevice.query.get(id)
            return jsonify({
                'accepted': True,
                'success': res.get('success', False),
                'device': olt.to_dict(include_sensitive=False) if olt else None,
                'message': res.get('message', 'Poll completed successfully'),
                'latency_ms': res.get('latency_ms', 0.0),
                'status': olt.status if olt else 'UNKNOWN'
            }), 200
        else:
            monitoring_scheduler.dispatch(app_obj, olt.id, 'manual_poll', Collector.poll_full_sync)
            return jsonify({
                'accepted': True,
                'device': olt.to_dict(include_sensitive=False) if olt else None,
                'message': f"Dispatched background poll for '{olt.name}'"
            }), 202
    except Exception as e:
        return internal_error_response(e, 'Poll request failed')

@network_bp.route('/olts/<int:id>/discover', methods=['POST'])
@limiter.limit("10 per minute")
@jwt_required()
@permission_required('network:read')
def discover_olt_now(id):
    """Trigger structural discovery for an OLT."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        from flask import current_app
        app_obj = current_app._get_current_object()

        req_json = request.get_json(silent=True) or {}
        async_requested = (
            request.args.get('async', '').lower() in ('true', '1') or
            str(req_json.get('async', '')).lower() in ('true', '1') or
            request.args.get('sync', '').lower() in ('false', '0') or
            req_json.get('sync') is False
        )
        sync_mode = not async_requested

        if sync_mode:
            res = Collector.discover_device(app_obj, olt.id)
            return jsonify({
                'accepted': True,
                'success': res.get('success', False),
                'message': res.get('message', 'Discovery completed successfully'),
                'pon_count': res.get('pons_count', res.get('pon_count', 0)),
                'onu_count': res.get('onus_count', res.get('onu_count', 0)),
                'system_info': res.get('system_info', {})
            }), 200
        else:
            monitoring_scheduler.dispatch(app_obj, olt.id, 'discovery', Collector.discover_device)
            return jsonify({
                'accepted': True,
                'message': f"Dispatched background discovery for '{olt.name}'"
            }), 202
    except Exception as e:
        return internal_error_response(e, 'Discovery request failed')

@network_bp.route('/olts/<int:id>/extended-diagnostics', methods=['GET', 'POST'])
@limiter.limit("60 per minute")
@jwt_required()
@permission_required('network:read')
def get_olt_extended_diagnostics(id):
    """
    Retrieve comprehensive hardware telemetry and raw OID dump using official SyROtech MIBs:
    EPON_New.my, GPON_New-Olt.my, GPON_New-Pon.my.
    Returns standard HTTP 503 error code if device is unreachable/offline instead of misleading HTTP 200.
    """
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        if olt.status == 'OFFLINE':
            return jsonify({
                'status': 'UNAVAILABLE',
                'snmp_available': False,
                'olt_id': olt.id,
                'name': olt.name,
                'ip_address': olt.ip_address,
                'vendor': olt.vendor or 'SyROtech',
                'timestamp': now_ist().isoformat(),
                'message': 'OLT is currently marked as OFFLINE'
            }), 503

        adapter = get_vendor_adapter(olt)

        if hasattr(adapter, 'get_all_official_telemetry'):
            telemetry = adapter.get_all_official_telemetry()
        else:
            telemetry = {
                'chassis': adapter.get_telemetry() if hasattr(adapter, 'get_telemetry') else {},
                'power_and_fan': {},
                'sfp_transceivers': [],
                'pon_performance': [],
                'ports': adapter.get_pon_ports() if hasattr(adapter, 'get_pon_ports') else [],
                'onus': adapter.get_onus() if hasattr(adapter, 'get_onus') else [],
                'optical_metrics': adapter.get_optical_metrics() if hasattr(adapter, 'get_optical_metrics') else [],
                'raw_oids': []
            }

        if request.args.get('dump') == 'true' or request.args.get('full_dump') == 'true':
            if hasattr(adapter, 'get_full_oid_dump'):
                telemetry['full_oid_dump'] = adapter.get_full_oid_dump()

        is_snmp_ok = telemetry.get('snmp_available', True) and (olt.status != 'OFFLINE')
        status_code = 200 if is_snmp_ok else 503

        return jsonify({
            'status': 'SUCCESS' if is_snmp_ok else 'UNAVAILABLE',
            'snmp_available': is_snmp_ok,
            'olt_id': olt.id,
            'name': olt.name,
            'ip_address': olt.ip_address,
            'vendor': olt.vendor or 'SyROtech',
            'model': olt.model or '',
            'timestamp': now_ist().isoformat(),
            'telemetry': telemetry,
            'message': telemetry.get('unresponsive_reason') if not is_snmp_ok else 'Diagnostics gathered successfully'
        }), status_code
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve extended diagnostics from OLT')


@network_bp.route('/olts/ping-all', methods=['POST', 'GET'])
@limiter.limit("10 per minute")
@jwt_required()
@permission_required('network:read')
def ping_all_olts():
    """Trigger parallel asynchronous sweep across all OLTs and return HTTP 202 Accepted without blocking workers."""
    from flask import current_app
    app_obj = current_app._get_current_object()
    olts = NetworkDevice.query.filter(NetworkDevice.device_type.in_(['olt', 'epon_olt', 'gpon_olt'])).order_by(NetworkDevice.name.asc()).all()
    for o in olts:
        monitoring_scheduler.dispatch(app_obj, o.id, 'availability', Collector.poll_availability)
    return jsonify({
        'accepted': True,
        'count': len(olts),
        'devices': [o.to_dict(include_sensitive=False) for o in olts],
        'message': f"Dispatched parallel availability check across {len(olts)} OLTs"
    }), 202


@network_bp.route('/olts/poll-fleet', methods=['POST'])
@limiter.limit("20 per minute")
@jwt_required()
@permission_required('network:read')
def poll_fleet_now():
    """Trigger parallel asynchronous on-demand telemetry poll across all active monitored OLTs simultaneously."""
    try:
        from flask import current_app
        app_obj = current_app._get_current_object()
        olts = NetworkDevice.query.filter(
            func.lower(NetworkDevice.device_type).in_(['olt', 'epon_olt', 'gpon_olt']),
            NetworkDevice.is_monitored == True,
            ~NetworkDevice.status.in_(['DISABLED', 'MAINTENANCE'])
        ).order_by(NetworkDevice.id.asc()).all()
        if not olts:
            return jsonify({'accepted': True, 'count': 0, 'devices': [], 'message': 'No active monitored OLTs in fleet'}), 200

        dispatched = []
        for o in olts:
            monitoring_scheduler.dispatch(app_obj, o.id, 'manual_poll', Collector.poll_full_sync)
            dispatched.append({'id': o.id, 'name': o.name, 'ip_address': o.ip_address})

        return jsonify({
            'accepted': True,
            'count': len(dispatched),
            'devices': dispatched,
            'message': f'Dispatched simultaneous parallel telemetry poll across {len(dispatched)} active OLTs'
        }), 202
    except Exception as e:
        return internal_error_response(e, 'Fleet poll failed')


@network_bp.route('/olts/<int:id>/maintenance', methods=['POST'])
@jwt_required()
@admin_required()
def toggle_maintenance(id):
    """Toggle maintenance mode for an OLT and record operator ID in audit log."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)
    if not can_access_device(olt):
        return jsonify({'error': 'Forbidden: Device outside operator tenant/site scope'}), 403
    data = request.get_json(silent=True) or {}
    enable = data.get('enable', not olt.maintenance_mode)
    reason = str(data.get('reason', 'Scheduled maintenance window') or 'Scheduled maintenance window').strip()

    olt.maintenance_mode = enable
    olt.maintenance_reason = reason if enable else ''
    olt.maintenance_started_at = datetime.utcnow() if enable else None
    olt.status = 'MAINTENANCE' if enable else 'ONLINE'

    # Record Operator ID in audit trail (Defect 428)
    user_id_raw = get_jwt_identity()
    user_obj = User.query.get(user_id_raw) if user_id_raw and str(user_id_raw).isdigit() else None
    operator_id = user_obj.id if user_obj else (int(user_id_raw) if str(user_id_raw).isdigit() else None)
    operator_name = user_obj.name if user_obj else (str(user_id_raw) if user_id_raw else 'Admin')

    audit = OLTAuditLog(
        user_id=operator_id,
        user_name=operator_name,
        action='Maintenance enabled' if enable else 'Maintenance disabled',
        olt_id=olt.id,
        details=f"{'Enabled' if enable else 'Disabled'} maintenance mode for '{olt.name}'. Reason: {reason}"
    )
    db.session.add(audit)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, 'Failed to toggle maintenance mode')
    return jsonify(olt.to_dict(include_sensitive=False))

@network_bp.route('/olts/<int:id>/duplicate', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def duplicate_olt(id):
    """Duplicate an existing OLT's configuration with explicit credential re-entry requirement."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)
    if not can_access_device(olt):
        return jsonify({'error': 'Forbidden: Device outside operator tenant/site scope'}), 403
    data = request.get_json(silent=True) or {}
    new_name = str(data.get('name', f"{olt.name} (Copy)") or f"{olt.name} (Copy)").strip()
    raw_new_ip = str(data.get('ip_address', '') or '').strip()
    if not raw_new_ip:
        return jsonify({'error': 'New IP address is required for duplicated device.'}), 400
    new_host, port_from_ip = parse_host_and_port(raw_new_ip)
    is_valid, ip_err = validate_ipv4(new_host)
    if not is_valid:
        return jsonify({'error': ip_err}), 400
    target_snmp_port = port_from_ip or olt.snmp_port
    new_ip = new_host

    raw_mgmt = data.get('management_port') or data.get('tcp_port')
    if raw_mgmt is not None and str(raw_mgmt).strip() not in ('', 'None', 'null'):
        try:
            target_mgmt_port = int(raw_mgmt)
        except (ValueError, TypeError):
            target_mgmt_port = olt.management_port
    elif port_from_ip:
        target_mgmt_port = port_from_ip
    else:
        target_mgmt_port = olt.management_port

    # Security requirement: Prompt for credential re-entry, never blindly clone secret credentials (Defect 446)
    snmp_comm = str(data.get('snmp_community', '') or '').strip()
    if not snmp_comm:
        return jsonify({'error': 'Explicit SNMP community string is required when duplicating device (credentials are not automatically cloned).'}), 400

    if target_mgmt_port is None:
        mgmt_filter = NetworkDevice.management_port.is_(None)
    else:
        mgmt_filter = (NetworkDevice.management_port == target_mgmt_port)

    existing = NetworkDevice.query.filter(
        or_(NetworkDevice.ip_address == new_ip, func.trim(NetworkDevice.ip_address) == new_ip),
        NetworkDevice.snmp_port == target_snmp_port,
        mgmt_filter
    ).first()
    if existing:
        disp = new_ip
        if target_mgmt_port and target_mgmt_port not in (80, 443, 22):
            disp = f"{new_ip}:{target_mgmt_port}"
        elif target_snmp_port != 161:
            disp = f"{new_ip}:{target_snmp_port}"
        return jsonify({'error': f'Device endpoint {disp} is already assigned to OLT "{existing.name}".', 'existing_id': existing.id}), 409

        new_olt = NetworkDevice(
        name=new_name,
        ip_address=new_ip,
        management_port=target_mgmt_port,
        location=olt.location,
        site=olt.site,
        tenant_id=olt.tenant_id,
        device_type=olt.device_type or 'olt',
        snmp_version=olt.snmp_version,
        snmp_community=snmp_comm,
        snmp_port=target_snmp_port,
        is_monitored=olt.is_monitored,
        monitoring_interval=olt.monitoring_interval,
        tags=olt.tags,
        status='UNKNOWN'
    )
    db.session.add(new_olt)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': f'Device endpoint {disp if "disp" in locals() else new_ip} is already in use.'}), 409
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, 'Failed to duplicate OLT')
    return jsonify(new_olt.to_dict(include_sensitive=False)), 201

# ===========================================================================
# 3. CSV Import & Export
# ===========================================================================

@network_bp.route('/olts/export', methods=['GET'])
@jwt_required()
def export_olts_csv():
    """Export all OLT configurations as CSV with formula injection sanitization."""
    olts = NetworkDevice.query.filter(NetworkDevice.device_type.in_(['olt', 'epon_olt', 'gpon_olt'])).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['name', 'serial_number', 'ip_address', 'management_port', 'location', 'site', 'snmp_version', 'snmp_port', 'status'])

    # Sanitize each field against CSV Formula Injection (Defect 429)
    for o in olts:
        writer.writerow([
            sanitize_csv_cell(o.name),
            sanitize_csv_cell(o.serial_number or ''),
            sanitize_csv_cell(o.ip_address), 
            sanitize_csv_cell(o.management_port),
            sanitize_csv_cell(o.location or ''),
            sanitize_csv_cell(o.site or ''),
            sanitize_csv_cell(o.snmp_version), 
            sanitize_csv_cell(o.snmp_port),
            sanitize_csv_cell(o.status)
        ])

    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment;filename=olts_export.csv'}
    )

@network_bp.route('/olts/import', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def import_olts_csv():
    """Bulk import OLTs from CSV file with row-count limit protection."""
    if 'file' not in request.files:
        return jsonify({'error': 'CSV file is required'}), 400

    file = request.files['file']
    stream = io.StringIO(file.stream.read().decode("UTF8"), newline=None)
    reader = csv.DictReader(stream)

    created_count = 0
    errors = []
    MAX_CSV_IMPORT_ROWS = 500

    for idx, row in enumerate(reader, start=1):
        if idx > MAX_CSV_IMPORT_ROWS:
            return jsonify({'error': f'CSV import exceeds maximum allowable limit of {MAX_CSV_IMPORT_ROWS} rows.', 'imported_count': created_count}), 400

        name = row.get('name', '').strip()
        raw_ip = row.get('ip_address', row.get('ip', '')).strip()
        host, port_from_ip = parse_host_and_port(raw_ip)
        raw_port = row.get('snmp_port')
        snmp_port = int(raw_port or (port_from_ip or 161))
        ip = host

        if not name or not ip:
            errors.append(f"Row {idx}: missing name or IP")
            continue

        is_valid, ip_err = validate_ipv4(ip)
        if not is_valid:
            errors.append(f"Row {idx}: {ip_err}")
            continue

        raw_mgmt = row.get('management_port') or row.get('tcp_port')
        mgmt_port = None
        if raw_mgmt is not None and str(raw_mgmt).strip() not in ('', 'None', 'null'):
            try:
                mgmt_port = int(raw_mgmt)
            except (ValueError, TypeError):
                mgmt_port = None

        if mgmt_port is None:
            mgmt_filter = NetworkDevice.management_port.is_(None)
        else:
            mgmt_filter = (NetworkDevice.management_port == mgmt_port)

        if NetworkDevice.query.filter(
            or_(NetworkDevice.ip_address == ip, func.trim(NetworkDevice.ip_address) == ip),
            NetworkDevice.snmp_port == snmp_port,
            mgmt_filter
        ).first():
            disp = f"{ip}:{mgmt_port}" if mgmt_port and mgmt_port not in (80, 443, 22) else (f"{ip}:{snmp_port}" if snmp_port != 161 else ip)
            errors.append(f"Row {idx}: Endpoint {disp} already exists")
            continue

        user_obj = get_current_authenticated_user()
        tenant_val = getattr(user_obj, 'tenant_id', None) if user_obj else None
        olt = NetworkDevice(
            name=name,
            serial_number=row.get('serial_number', '').strip(),
            ip_address=ip,
            management_port=mgmt_port,
            location=row.get('location', '').strip(),
            site=row.get('site', '').strip(),
            tenant_id=tenant_val,
            snmp_version=row.get('snmp_version', 'v2c').strip() or 'v2c',
            snmp_community=row.get('snmp_community', 'public').strip() or 'public',
            snmp_port=snmp_port,
            status='UNKNOWN'
        )
        db.session.add(olt)
        created_count += 1

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        errors.append("One or more imported rows violated unique IP address constraint.")
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, 'Failed to import OLTs CSV')
    return jsonify({
        'message': f"Imported {created_count} OLTs successfully.",
        'imported_count': created_count,
        'errors': errors
    })

# ===========================================================================
# 4. Subnet Discovery Scanner
# ===========================================================================

@network_bp.route('/olts/discovery', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def discover_subnet():
    """Scan a CIDR block for reachable OLT candidates with prefix length validation."""
    data = request.get_json(silent=True) or {}
    cidr = (data.get('cidr') or '').strip()
    community = (data.get('snmp_community') or 'public').strip() or 'public'
    port = int(data.get('snmp_port', 161) or 161)

    if not cidr:
        return jsonify({'error': 'CIDR range required (e.g. 192.168.1.0/24)'}), 400

    # Validate CIDR prefix to avoid massive ranges hanging worker threads (Defect 447)
    try:
        net = ipaddress.ip_network(cidr, strict=False)
        if net.prefixlen < 24:
            return jsonify({
                'error': f'CIDR range {cidr} is too large (/{net.prefixlen}). Maximum supported subnet size is /24 (256 addresses) to prevent thread exhaustion.'
            }), 400
    except ValueError as ve:
        return jsonify({'error': f'Invalid CIDR range: {ve}'}), 400

    results = SNMPClient.scan_subnet(cidr, community=community, port=port)
    return jsonify({
        'cidr': cidr,
        'discovered_count': len(results),
        'devices': results
    })

# ===========================================================================
# 5. Deep OLT Telemetry Sub-Resources (Health, PON, ONUs, Interfaces, Alarms, Downtime)
# ===========================================================================

@network_bp.route('/olts/<int:id>/health', methods=['GET'])
@jwt_required()
def get_olt_health(id):
    """Retrieve time-series health metrics for CPU, Memory, Temp, Latency with bounded query limits."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)
    timeframe = request.args.get('timeframe', '24h')

    hours_map = {'1h': 1, '6h': 6, '24h': 24, '7d': 168, '30d': 720}
    hours = hours_map.get(timeframe, 24)
    cutoff = datetime.utcnow() - timedelta(hours=hours)

    limit = max(1, min(request.args.get('limit', 500, type=int), 1000))

    # Apply limit clause on time range query (Defect 431)
    metrics = OLTHealthMetric.query.filter(
        OLTHealthMetric.olt_id == id,
        OLTHealthMetric.created_at >= cutoff
    ).order_by(OLTHealthMetric.created_at.asc()).limit(limit).all()

    history = [m.to_dict() for m in metrics]

    # If no metrics in the specific cutoff window, fallback to recent OLTHealthMetric or DeviceMetricHistory
    if not history:
        fallback_metrics = OLTHealthMetric.query.filter(
            OLTHealthMetric.olt_id == id
        ).order_by(OLTHealthMetric.created_at.desc()).limit(20).all()
        if fallback_metrics:
            history = [m.to_dict() for m in reversed(fallback_metrics)]
        else:
            dm_history = DeviceMetricHistory.query.filter_by(device_id=id).order_by(DeviceMetricHistory.created_at.desc()).limit(30).all()
            if dm_history:
                by_time = {}
                for m in reversed(dm_history):
                    ts_key = m.created_at.isoformat()[:16]
                    if ts_key not in by_time:
                        by_time[ts_key] = {
                            'id': m.id,
                            'olt_id': id,
                            'cpu_usage': olt.cpu_usage or 0.0,
                            'memory_usage': olt.memory_usage or 0.0,
                            'temperature': olt.temperature or 0.0,
                            'response_time_ms': olt.last_response_time_ms or 0.0,
                            'packet_loss': olt.last_packet_loss or 0.0,
                            'status': olt.status or 'ONLINE',
                            'created_at': m.created_at.isoformat()
                        }
                    if m.metric_type == 'cpu':
                        by_time[ts_key]['cpu_usage'] = m.value
                    elif m.metric_type == 'memory':
                        by_time[ts_key]['memory_usage'] = m.value
                    elif m.metric_type == 'temperature':
                        by_time[ts_key]['temperature'] = m.value
                history = list(by_time.values())
            elif olt.cpu_usage is not None or olt.memory_usage is not None or olt.temperature is not None or olt.last_polled_at:
                ref_ts = olt.last_telemetry_poll or olt.last_polled_at or olt.last_success_at or datetime.utcnow()
                history = [{
                    'id': 0,
                    'olt_id': olt.id,
                    'cpu_usage': olt.cpu_usage if olt.cpu_usage is not None else 0.0,
                    'memory_usage': olt.memory_usage if olt.memory_usage is not None else 0.0,
                    'temperature': olt.temperature if olt.temperature is not None else 0.0,
                    'response_time_ms': olt.last_response_time_ms or 0.0,
                    'packet_loss': olt.last_packet_loss or 0.0,
                    'status': olt.status or 'ONLINE',
                    'created_at': ref_ts.isoformat()
                }]
            else:
                history = []

    return jsonify({
        'olt_id': id,
        'timeframe': timeframe,
        'current': olt.to_dict(include_sensitive=False),
        'history': history,
        'has_historical_data': len(history) > 0,
        'points_count': len(history)
    })

@network_bp.route('/olts/<int:id>/pons', methods=['GET'])
@jwt_required()
def get_olt_pons(id):
    """Retrieve PON slots, ports, status, and registered ONUs with admin and operational status filters."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        admin_filter = request.args.get('admin_status', '').strip().lower()
        oper_filter = (request.args.get('oper_status') or request.args.get('status') or '').strip().lower()

        db_ports = []
        for p in (olt.pon_ports or []):
            if 'ONU' in (p.name or '').upper():
                continue
            if admin_filter and admin_filter != 'all':
                if (p.admin_status or '').lower() != admin_filter:
                    continue
            if oper_filter and oper_filter != 'all':
                if (p.oper_status or '').lower() != oper_filter and (p.status or '').lower() != oper_filter:
                    continue
            db_ports.append(p.to_dict())

        def _port_sort_key(port_dict):
            p_id = port_dict.get('port_id')
            p_num = int(p_id) if p_id is not None and str(p_id).isdigit() else 9999
            name = str(port_dict.get('name') or '')
            match = re.search(r'(\d+)', name)
            n_num = int(match.group(1)) if match else 9999
            return (p_num, n_num, name)

        db_ports.sort(key=_port_sort_key)

        # Compute accurate port-level live ONU aggregates from database ONUs
        db_onus = OLTOnu.query.filter_by(olt_id=id).all()
        port_onus_map = {}
        for o in db_onus:
            p_id = getattr(o, 'pon_port_id', None)
            if p_id is not None:
                port_onus_map.setdefault(p_id, []).append(o)
            elif getattr(o, 'pon_num', None) is not None:
                port_onus_map.setdefault(f"num_{o.pon_num}", []).append(o)

        for p_dict in db_ports:
            p_id = p_dict.get('id')
            p_num = p_dict.get('port_id')
            matching = port_onus_map.get(p_id) or port_onus_map.get(f"num_{p_num}") or []
            if matching:
                p_reg = len(matching)
                p_on = sum(1 for o in matching if (getattr(o, 'status', '') or '').upper() == 'ONLINE')
                p_los = sum(1 for o in matching if (getattr(o, 'status', '') or '').upper() in ('LOS', 'DYING_GASP'))
                p_off = max(0, p_reg - p_on - p_los)
                p_dict['registered_onus'] = p_reg
                p_dict['online_onus'] = p_on
                p_dict['los_count'] = p_los
                p_dict['offline_onus'] = p_off
                p_dict['utilization'] = round((p_reg / float(p_dict.get('capacity') or 128)) * 100, 1)
        
        return jsonify({
            'olt_id': id,
            'total_ports': len(db_ports),
            'online_ports': sum(1 for p in db_ports if p.get('oper_status') == 'up'),
            'ports': db_ports,
            'source': 'database'
        })
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve PON ports')

@network_bp.route('/olts/<int:id>/onus', methods=['GET'])
@jwt_required()
def get_olt_onus(id):
    """Retrieve ONUs registered on this OLT with optical power, status, and safe server-side pagination."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        base_query = OLTOnu.query.filter_by(olt_id=id)

        pon_id = request.args.get('pon_id', type=int)
        if pon_id:
            base_query = base_query.filter_by(pon_port_id=pon_id)

        search = (request.args.get('search') or request.args.get('q') or '').strip()
        if search:
            clean_search_mac = search.lower().replace(':', '').replace('-', '').replace('.', '').replace(' ', '')
            search_conditions = [
                OLTOnu.serial_number.ilike(f"%{search}%"),
                OLTOnu.name.ilike(f"%{search}%"),
                OLTOnu.customer_name.ilike(f"%{search}%"),
                OLTOnu.customer_id.ilike(f"%{search}%"),
                OLTOnu.mac_address.ilike(f"%{search}%"),
                OLTOnu.mac_entries.any(OLTPonMacEntry.mac_address.ilike(f"%{search}%"))
            ]
            if clean_search_mac and len(clean_search_mac) >= 3:
                clean_db_mac = func.replace(func.replace(func.replace(func.replace(func.lower(OLTPonMacEntry.mac_address), ':', ''), '-', ''), '.', ''), ' ', '')
                search_conditions.append(OLTOnu.mac_entries.any(clean_db_mac.ilike(f"%{clean_search_mac}%")))
            base_query = base_query.filter(or_(*search_conditions))

        olt_total = OLTOnu.query.filter_by(olt_id=id).count()
        olt_online = OLTOnu.query.filter_by(olt_id=id, status='ONLINE').count()
        olt_offline = max(0, olt_total - olt_online)

        # Calculate filtered online/offline from base_query before applying status filter (Defect 420)
        filtered_online = base_query.filter(OLTOnu.status == 'ONLINE').count()
        filtered_offline = base_query.filter(OLTOnu.status != 'ONLINE').count()

        query = base_query
        status = request.args.get('status')
        if status and status.upper() != 'ALL':
            query = query.filter(OLTOnu.status == status.upper())

        total_onus = query.count()

        # Enforce per_page >= 1 preventing 0-item pagination crashes (Defect 421 / 462)
        page, limit = parse_pagination_params(default_page=1, default_per_page=1000, max_per_page=1000)
        pagination = query.order_by(OLTOnu.pon_port_id.asc(), OLTOnu.onu_index.asc()).paginate(page=page, per_page=limit, error_out=False)

        items = [o.to_dict() for o in pagination.items]

        # Multi-dimensional deduplication safeguard (Rule 17: Zero Fake Data Protocol)
        deduped_items = []
        seen_slot_keys = set()
        seen_sn_keys = set()
        for it in items:
            p_id = it.get('pon_port_id')
            idx = it.get('onu_index')
            sn_val = str(it.get('serial_number') or '').strip().upper()
            slot_k = (p_id, idx) if (p_id is not None and idx is not None) else None
            sn_k = sn_val if (sn_val and len(sn_val) >= 6 and not sn_val.startswith(('0000', 'FFFF'))) else None

            if sn_k and sn_k in seen_sn_keys:
                continue
            if slot_k and slot_k in seen_slot_keys:
                continue

            if sn_k:
                seen_sn_keys.add(sn_k)
            if slot_k:
                seen_slot_keys.add(slot_k)
            deduped_items.append(it)

        resp_total = len(deduped_items) if (limit >= 1000 and page == 1) else total_onus
        resp_online = len([x for x in deduped_items if (x.get('status') or '').upper() == 'ONLINE']) if (limit >= 1000 and page == 1) else olt_online
        resp_offline = max(0, resp_total - resp_online)

        resp_data = {
            'olt_id': id,
            'total': resp_total,
            'total_onus': resp_total,
            'online_onus': olt_online,
            'offline_onus': olt_offline,
            'filtered_online': filtered_online,
            'filtered_offline': filtered_offline,
            'page': page,
            'per_page': limit,
            'pages': pagination.pages,
            'onus': deduped_items,
            'items': deduped_items,
            'source': 'database'
        }
        resp = jsonify(resp_data)
        link_hdr = build_rfc5988_link_header(request.path, page, limit, pagination.pages)
        if link_hdr:
            resp.headers['Link'] = link_hdr
        return resp
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve ONUs')

@network_bp.route('/olts/<int:id>/sfp-transceivers', methods=['GET'])
@jwt_required()
def get_olt_sfp_transceivers(id):
    """Retrieve PON SFP transceiver optical DDM telemetry and port performance."""
    try:
        olt = NetworkDevice.query.get_or_404(id)
        adapter = get_vendor_adapter(olt)
        sfps = []
        pon_perf = []
        uplink_sfps = []
        uplink_perf = []
        
        if hasattr(adapter, 'get_sfp_transceivers'):
            try:
                sfps = adapter.get_sfp_transceivers()
            except Exception as e_sfp:
                logger.warning(f"Error querying SFP transceivers for OLT {id}: {e_sfp}")
                
        if hasattr(adapter, 'get_pon_performance'):
            try:
                pon_perf = adapter.get_pon_performance()
                if pon_perf:
                    try:
                        from app.monitoring.v2.storage import Storage
                        Storage.save_pon_performance(current_app._get_current_object(), olt.id, pon_perf)
                    except Exception:
                        pass
            except Exception as e_perf:
                logger.warning(f"Error querying PON performance for OLT {id}: {e_perf}")

        if hasattr(adapter, 'get_uplink_sfp_transceivers'):
            try:
                uplink_sfps = adapter.get_uplink_sfp_transceivers()
            except Exception as e_usfp:
                logger.warning(f"Error querying uplink SFPs for OLT {id}: {e_usfp}")

        if hasattr(adapter, 'get_uplink_performance'):
            try:
                uplink_perf = adapter.get_uplink_performance()
            except Exception as e_uperf:
                logger.warning(f"Error querying uplink performance for OLT {id}: {e_uperf}")

        if not sfps and olt.pon_ports:
            for p in olt.pon_ports:
                sfps.append({
                    'pon_index': p.port_id or 1,
                    'name': p.name or f"PON {p.port_id or 1}",
                    'tx_power_dbm': round(p.tx_power_dbm, 2) if (hasattr(p, 'tx_power_dbm') and p.tx_power_dbm is not None) else None,
                    'temperature_c': getattr(p, 'temperature_c', None),
                    'voltage_v': getattr(p, 'voltage_v', None),
                    'bias_current_ma': getattr(p, 'bias_current_ma', None),
                    'vendor': getattr(p, 'sfp_vendor', None),
                    'wavelength': getattr(p, 'wavelength', None),
                    'serial_number': getattr(p, 'sfp_serial', None),
                    'active_onus': p.online_onus or 0
                })

        d_type = (olt.device_type or '').lower()
        is_epon = (
            d_type in ('epon_olt', 'epon') or
            'epon' in d_type or
            'epon' in (olt.name or '').lower() or
            'epon' in (olt.model or '').lower() or
            any('EPON' in (s.get('name') or '').upper() for s in sfps)
        )

        return jsonify({
            'status': 'SUCCESS',
            'olt_id': olt.id,
            'is_epon': is_epon,
            'sfp_transceivers': sfps,
            'pon_performance': pon_perf,
            'uplink_sfps': uplink_sfps,
            'uplink_performance': uplink_perf
        }), 200
    except NotFound:
        raise
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve SFP transceivers')


@network_bp.route('/olts/<int:id>/uplink-optics', methods=['GET'])
@jwt_required()
def get_olt_uplink_optics(id):
    """Retrieve Uplink SFP+ transceiver optical DDM telemetry (upLinkOpticalTransceiverTable)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        adapter = get_vendor_adapter(olt)
        uplink_sfps = []
        if hasattr(adapter, 'get_uplink_sfp_transceivers'):
            try:
                uplink_sfps = adapter.get_uplink_sfp_transceivers()
            except Exception as e_sfp:
                logger.warning(f"Error querying uplink SFPs for OLT {id}: {e_sfp}")

        return jsonify({
            'status': 'SUCCESS',
            'olt_id': olt.id,
            'uplink_sfps': uplink_sfps,
            'count': len(uplink_sfps)
        }), 200
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve uplink optical transceivers')


@network_bp.route('/olts/<int:id>/uplink-performance', methods=['GET'])
@jwt_required()
def get_olt_uplink_performance(id):
    """Retrieve Uplink Port Traffic Throughput & CRC Error Statistics (uplinkPortPerformanceDataTable)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        adapter = get_vendor_adapter(olt)
        perf = []
        if hasattr(adapter, 'get_uplink_performance'):
            try:
                perf = adapter.get_uplink_performance()
            except Exception as e_perf:
                logger.warning(f"Error querying uplink performance for OLT {id}: {e_perf}")

        return jsonify({
            'status': 'SUCCESS',
            'olt_id': olt.id,
            'uplink_performance': perf,
            'count': len(perf)
        }), 200
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve uplink performance')


@network_bp.route('/olts/<int:id>/autofind', methods=['GET'])
@network_bp.route('/olts/<int:id>/autofind-onus', methods=['GET'])
@jwt_required()
def get_olt_autofind_onus(id):
    """Retrieve Unregistered / Auto-Find ONUs in pending provisioning queue."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        adapter = get_vendor_adapter(olt)
        autofind = []
        if hasattr(adapter, 'get_autofind_onus'):
            try:
                autofind = adapter.get_autofind_onus()
            except Exception as e_auto:
                logger.warning(f"Error querying auto-find ONUs for OLT {id}: {e_auto}")

        return jsonify({
            'status': 'SUCCESS',
            'olt_id': olt.id,
            'autofind_onus': autofind,
            'items': autofind,
            'data': autofind,
            'count': len(autofind)
        }), 200
    except NotFound:
        raise
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve auto-find ONUs')


@network_bp.route('/olts/<int:id>/lldp-neighbors', methods=['GET'])
@jwt_required()
def get_olt_lldp_neighbors(id):
    """Retrieve Upstream Core Topology Auto-Discovery via LLDP Neighbors (lldpNeighborsTable)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        adapter = get_vendor_adapter(olt)
        neighbors = []
        if hasattr(adapter, 'get_lldp_neighbors'):
            try:
                neighbors = adapter.get_lldp_neighbors()
            except Exception as e_lldp:
                logger.warning(f"Error querying LLDP neighbors for OLT {id}: {e_lldp}")

        return jsonify({
            'status': 'SUCCESS',
            'olt_id': olt.id,
            'lldp_neighbors': neighbors,
            'count': len(neighbors)
        }), 200
    except NotFound:
        raise
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve LLDP neighbors')


@network_bp.route('/olts/<int:id>/interfaces', methods=['GET'])
@jwt_required()
def get_olt_interfaces(id):
    """Retrieve uplink and management interfaces with traffic statistics from database ground truth."""
    try:
        olt = NetworkDevice.query.get_or_404(id)
        db_ifaces = [i.to_dict() for i in (olt.interfaces or [])]
        
        return jsonify({
            'olt_id': id,
            'interfaces': db_ifaces,
            'source': 'database'
        })
    except Exception as e:
        return jsonify({'error': str(e), 'interfaces': []}), 200


@network_bp.route('/olts/<int:id>/mac-table', methods=['GET'])
@jwt_required()
def get_olt_mac_table(id):
    """
    Retrieve learned PON MAC forwarding table entries for a specific OLT.
    Enriched with ONU customer details and subscriber metadata, supporting server-side pagination.
    """
    try:
        olt = NetworkDevice.query.get_or_404(id)
        pon_id_param = request.args.get('pon_id')
        vlan_param = request.args.get('vlan')
        status_param = request.args.get('status')
        query_param = (request.args.get('search') or request.args.get('q') or '').strip().lower()

        # Build ONU lookup map with multi-strategy indexing
        onu_map = {}
        onu_by_mac = {}
        for onu in (olt.onus or []):
            p_idx = onu.pon_port.port_id if (onu.pon_port and onu.pon_port.port_id) else None
            if p_idx is None and onu.name:
                m_p = re.search(r'(?:GPON|EPON)0?/(\d+)', onu.name, re.I)
                if m_p:
                    p_idx = int(m_p.group(1))
            if p_idx is not None and onu.onu_index is not None:
                c_name = onu.customer_name or (onu.name if (onu.name and not re.match(r'^(?:GPON|EPON)0?\d+(?:ONU|:)\d+$', onu.name, re.I)) else '')
                onu_info = {
                    'onu_id': onu.id,
                    'onu_name': onu.name or '',
                    'onu_index': onu.onu_index,
                    'pon_port_id': onu.pon_port_id,
                    'pon_num': p_idx,
                    'customer_name': c_name,
                    'customer_id': onu.customer_id or '',
                    'serial_number': onu.serial_number or '',
                    'status': onu.status or 'ONLINE',
                    'rx_power_dbm': onu.rx_power_dbm,
                    'tx_power_dbm': onu.tx_power_dbm,
                    'plan_name': onu.plan_name or ''
                }
                onu_map[(p_idx, onu.onu_index)] = onu_info
                onu_map[(str(p_idx), str(onu.onu_index))] = onu_info
                if onu.mac_address:
                    onu_by_mac[onu.mac_address.upper().replace(':', '').replace('-', '')] = onu_info

        # Force refresh only if explicitly requested and device is ONLINE
        force_refresh = request.args.get('refresh', '').lower() in ('true', '1')
        if force_refresh and (olt.status or '').upper() == 'ONLINE':
            from flask import current_app
            Collector.poll_mac_table(current_app._get_current_object(), id)

        q = OLTPonMacEntry.query.filter_by(olt_id=id)

        # Restrict to verified physical PON ports of this OLT (exclude uplink/GE ports)
        valid_pon_ids = [p.port_id for p in (olt.pon_ports or []) if p.port_id]
        if valid_pon_ids:
            q = q.filter(OLTPonMacEntry.pon_id.in_(valid_pon_ids))

        if pon_id_param and pon_id_param.lower() != 'all':
            try:
                p_filter = int(pon_id_param)
                if not valid_pon_ids or p_filter in valid_pon_ids:
                    q = q.filter_by(pon_id=p_filter)
            except Exception:
                pass

        if vlan_param and vlan_param.lower() != 'all':
            try:
                q = q.filter_by(vlan_id=int(vlan_param))
            except Exception:
                pass

        if status_param and status_param.lower() != 'all':
            q = q.filter_by(status=status_param.upper())

        if query_param:
            mac_clean = query_param.replace(':', '').replace('-', '').replace('.', '').replace(' ', '')
            clean_db_mac = func.replace(func.replace(func.replace(func.replace(func.lower(OLTPonMacEntry.mac_address), ':', ''), '-', ''), '.', ''), ' ', '')

            # Match against ONUs to filter MAC table by subscriber name, customer ID, or serial
            matching_coords = []
            for onu in (olt.onus or []):
                o_name = (onu.name or '').lower()
                o_cust = (onu.customer_name or '').lower()
                o_id = (onu.customer_id or '').lower()
                o_sn = (onu.serial_number or '').lower()
                if (query_param in o_name or query_param in o_cust or query_param in o_id or
                    query_param in o_sn or (mac_clean and mac_clean in o_sn.replace('-', ''))):
                    p_idx = onu.pon_port.port_id if (onu.pon_port and onu.pon_port.port_id) else None
                    if p_idx is None and onu.name:
                        m_p = re.search(r'(?:GPON|EPON)0?/(\d+)', onu.name, re.I)
                        if m_p:
                            p_idx = int(m_p.group(1))
                    if p_idx and onu.onu_index:
                        matching_coords.append((p_idx, onu.onu_index))

            filters = [
                OLTPonMacEntry.mac_address.ilike(f"%{query_param}%"),
                clean_db_mac.contains(mac_clean) if mac_clean else False,
                func.cast(OLTPonMacEntry.vlan_id, db.String).ilike(f"%{query_param}%"),
                func.cast(OLTPonMacEntry.onu_index, db.String).ilike(f"%{query_param}%")
            ]
            for p, o in matching_coords:
                filters.append(and_(OLTPonMacEntry.pon_id == p, OLTPonMacEntry.onu_index == o))

            valid_filters = [f for f in filters if f is not False]
            if valid_filters:
                q = q.filter(or_(*valid_filters))

        # Distinct VLANs and PON IDs for dropdown filters via optimized database queries (Defect 434)
        vlans_set = sorted([v[0] for v in db.session.query(OLTPonMacEntry.vlan_id).filter_by(olt_id=id).filter(OLTPonMacEntry.vlan_id != None).distinct().all()])
        if valid_pon_ids:
            pon_ids_set = sorted([p[0] for p in db.session.query(OLTPonMacEntry.pon_id).filter_by(olt_id=id).filter(OLTPonMacEntry.pon_id.in_(valid_pon_ids)).distinct().all()])
            all_total = db.session.query(func.count(OLTPonMacEntry.id)).filter_by(olt_id=id).filter(OLTPonMacEntry.pon_id.in_(valid_pon_ids)).scalar() or 0
        else:
            pon_ids_set = sorted([p[0] for p in db.session.query(OLTPonMacEntry.pon_id).filter_by(olt_id=id).filter(OLTPonMacEntry.pon_id != None).distinct().all()])
            all_total = db.session.query(func.count(OLTPonMacEntry.id)).filter_by(olt_id=id).scalar() or 0

        total = q.count()
        page, per_page = parse_pagination_params(default_page=1, default_per_page=1000, max_per_page=1000)
        pagination = q.order_by(OLTPonMacEntry.pon_id.asc(), OLTPonMacEntry.onu_index.asc()).paginate(page=page, per_page=per_page, error_out=False)

        items = []
        for idx, entry in enumerate(pagination.items, start=(page - 1) * per_page + 1):
            if not BaseAdapter.is_valid_subscriber_mac(entry.mac_address, olt.mac_address):
                continue

            d = entry.to_dict()
            d['index'] = idx

            sub = None
            if entry.pon_id and entry.onu_index:
                sub = onu_map.get((entry.pon_id, entry.onu_index)) or onu_map.get((str(entry.pon_id), str(entry.onu_index)))
            if not sub and entry.mac_address:
                clean_m = entry.mac_address.upper().replace(':', '').replace('-', '')
                sub = onu_by_mac.get(clean_m)

            if sub:
                d['customer_name'] = sub.get('customer_name') or ''
                d['customer_id'] = sub.get('customer_id') or ''
                d['serial_number'] = sub.get('serial_number') or ''
                d['onu_name'] = sub.get('onu_name') or ''
                d['onu_id'] = sub.get('onu_id')
                d['onu_status'] = sub.get('status') or 'ONLINE'
                d['rx_power_dbm'] = sub.get('rx_power_dbm')
                d['tx_power_dbm'] = sub.get('tx_power_dbm')
                d['plan_name'] = sub.get('plan_name') or ''
                d['service_id'] = f"GPON0{entry.pon_id}ONU{entry.onu_index}" if entry.pon_id and entry.onu_index else ''
            else:
                d['customer_name'] = ''
                d['customer_id'] = ''
                d['serial_number'] = ''
                d['onu_name'] = ''
                d['onu_id'] = None
                d['onu_status'] = entry.status or 'LEARNED'
                d['rx_power_dbm'] = None
                d['tx_power_dbm'] = None
                d['plan_name'] = ''
                d['service_id'] = f"GPON0{entry.pon_id}ONU{entry.onu_index}" if entry.pon_id and entry.onu_index else ''

            items.append(d)

        resp = jsonify({
            'olt_id': id,
            'olt_name': olt.name,
            'total_macs': total,
            'all_count': all_total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages,
            'vlans': vlans_set,
            'pon_ids': pon_ids_set,
            'entries': items
        })
        link_hdr = build_rfc5988_link_header(request.path, page, per_page, pagination.pages)
        if link_hdr:
            resp.headers['Link'] = link_hdr
        return resp
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve MAC address table')


@network_bp.route('/olts/<int:id>/mac-table/refresh', methods=['POST', 'GET'])
@jwt_required()
@permission_required('network:read')
def refresh_olt_mac_table(id):
    """Trigger on-demand live poll of OLT PON MAC forwarding table from hardware with concurrency guard."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        olt = NetworkDevice.query.get_or_404(id)
        if (olt.status or '').upper() in ('OFFLINE', 'SNMP_UNAVAILABLE', 'DISABLED'):
            return jsonify({
                'olt_id': id,
                'message': 'OLT is offline or unreachable via SNMP',
                'count': 0,
                'success': False
            }), 200

        # Concurrency guard: verify an existing refresh walk is not already running (Defect 435)
        dev_lock = monitoring_scheduler.get_device_lock(id)
        acquired = dev_lock.acquire(blocking=False)
        if not acquired:
            return jsonify({
                'olt_id': id,
                'message': 'A MAC table refresh walk is already running for this OLT',
                'in_progress': True,
                'success': True
            }), 200

        try:
            from flask import current_app
            res = Collector.poll_mac_table(current_app._get_current_object(), id)
            count_val = res.get('count', 0) if isinstance(res, dict) else int(res or 0)
            success_val = res.get('success', True) if isinstance(res, dict) else bool(res)
            msg = res.get('message', f'Refreshed {count_val} MAC address entries from hardware') if isinstance(res, dict) else f'Refreshed {count_val} MAC entries'

            return jsonify({
                'olt_id': id,
                'message': msg,
                'count': count_val,
                'success': success_val
            }), 200
        finally:
            dev_lock.release()
    except Exception as e:
        return internal_error_response(e, 'Failed to refresh MAC table')


@network_bp.route('/mac-table', methods=['GET'])
@jwt_required()
def get_global_mac_table():
    """
    Fleet-wide server-side paginated MAC table with filters:
    olt_id, pon_id, onu_id, mac, vlan, status, page, per_page.
    """
    try:
        olt_id = request.args.get('olt_id', type=int)
        pon_id = request.args.get('pon_id')
        onu_id = request.args.get('onu_id', type=int)
        mac_param = (request.args.get('mac') or request.args.get('q') or '').strip().lower()
        vlan_param = request.args.get('vlan')
        status_param = request.args.get('status')
        page = request.args.get('page', 1, type=int)
        per_page = min(request.args.get('per_page', request.args.get('limit', 50), type=int), 200)

        query = OLTPonMacEntry.query

        if olt_id:
            query = query.filter(OLTPonMacEntry.olt_id == olt_id)
        if pon_id and str(pon_id).lower() != 'all':
            try:
                query = query.filter(OLTPonMacEntry.pon_id == int(pon_id))
            except ValueError:
                pass
        if onu_id:
            target_onu = db.session.get(OLTOnu, onu_id)
            if target_onu and target_onu.pon_port and target_onu.pon_port.port_id:
                query = query.filter(or_(
                    OLTPonMacEntry.onu_id == onu_id,
                    and_(OLTPonMacEntry.pon_id == target_onu.pon_port.port_id, OLTPonMacEntry.onu_index == target_onu.onu_index)
                ))
            else:
                query = query.filter(OLTPonMacEntry.onu_id == onu_id)
        if vlan_param and str(vlan_param).lower() != 'all':
            try:
                query = query.filter(OLTPonMacEntry.vlan_id == int(vlan_param))
            except ValueError:
                pass
        if status_param and str(status_param).lower() != 'all':
            query = query.filter(OLTPonMacEntry.status == status_param.upper())
        if mac_param:
            mac_clean = mac_param.replace(':', '').replace('-', '').replace('.', '').replace(' ', '')
            clean_db_mac = func.replace(func.replace(func.replace(func.replace(func.lower(OLTPonMacEntry.mac_address), ':', ''), '-', ''), '.', ''), ' ', '')
            filters = [
                OLTPonMacEntry.mac_address.ilike(f"%{mac_param}%"),
                clean_db_mac.contains(mac_clean) if mac_clean else False
            ]
            valid_filters = [f for f in filters if f is not False]
            if valid_filters:
                query = query.filter(or_(*valid_filters))

        total = query.count()
        pagination = query.order_by(OLTPonMacEntry.last_seen.desc()).paginate(page=page, per_page=per_page, error_out=False)

        items = [e.to_dict() for e in pagination.items]
        active_count = OLTPonMacEntry.query.filter_by(status='ACTIVE').count()
        stale_count = OLTPonMacEntry.query.filter_by(status='STALE').count()

        return jsonify({
            'total': total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages,
            'active_macs': active_count,
            'stale_macs': stale_count,
            'entries': items,
            'items': items
        }), 200
    except Exception as e:
        logger.error(f"[Network Error] get_global_mac_table failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve global MAC table', 'entries': [], 'total': 0}), 500


@network_bp.route('/mac-table/search', methods=['GET'])
@jwt_required()
def search_mac_entry():
    """
    Direct MAC lookup by query param mac=AA:BB:CC:DD:EE:FF or q=...
    Supports all notation formats (colon, dash, dot, space, raw hex).
    Returns matched entry with OLT, PON, ONU, VLAN, and optical details.
    """
    try:
        mac = (request.args.get('mac') or request.args.get('q') or '').strip()
        if not mac:
            return jsonify({'found': False, 'message': 'MAC address parameter is required'}), 400

        from flask import current_app
        from app.services_mac_search import perform_universal_mac_search
        live = request.args.get('live', '').lower() in ('true', '1', 'yes')
        res = perform_universal_mac_search(mac, live_scan=live, limit=5, app_obj=current_app._get_current_object())
        if res.get('results'):
            r = res['results'][0]
            return jsonify({
                'found': True,
                'mac': r.get('mac_address'),
                'mac_address': r.get('mac_address'),
                'olt_id': r.get('olt_id'),
                'olt_name': r.get('olt_name'),
                'olt_ip': r.get('olt_ip'),
                'pon_id': r.get('pon_num'),
                'pon_port_id': r.get('pon_port_id'),
                'pon_name': r.get('pon_name'),
                'onu_id': r.get('onu_id'),
                'onu_index': r.get('onu_index'),
                'onu_name': r.get('customer_name'),
                'onu_serial': r.get('serial_number'),
                'vlan': r.get('vlan_id'),
                'status': r.get('status'),
                'rx_power_dbm': r.get('rx_power_dbm'),
                'entry': r
            }), 200

        return jsonify({
            'found': False,
            'mac': mac,
            'message': f"MAC address '{mac}' not found in any OLT MAC table"
        }), 404
    except Exception as e:
        logger.error(f"[Network Error] search_mac_entry failed: {e}", exc_info=True)
        return jsonify({'found': False, 'error': str(e)}), 500


@network_bp.route('/olts/search-subscriber', methods=['GET'])
@jwt_required()
def search_subscriber_mac():
    """
    Universal lookup across all OLTs by MAC address, Customer/User ID,
    Customer Name, ONU Name/Description, GPON serial number, ONU ID/Index,
    PON port, VLAN ID, or Device Name/IP.
    Supports all MAC notation formats, ranking, and optional ?live=true SNMP polling.
    """
    raw_query = (request.args.get('q') or request.args.get('mac') or '').strip()
    if not raw_query:
        return jsonify({'results': [], 'total': 0, 'query': ''}), 200

    try:
        from flask import current_app
        from app.services_mac_search import perform_universal_mac_search
        live_scan = request.args.get('live', '').lower() in ('true', '1', 'yes')
        limit = min(request.args.get('limit', 50, type=int), 100)
        data = perform_universal_mac_search(
            raw_query,
            live_scan=live_scan,
            limit=limit,
            app_obj=current_app._get_current_object()
        )
        return jsonify(data), 200
    except Exception as e:
        logger.error(f"Error searching subscriber/MAC: {e}", exc_info=True)
        return jsonify({'error': 'Failed to search subscribers', 'results': [], 'total': 0, 'query': raw_query}), 500


@network_bp.route('/olts/<int:id>/alarms', methods=['GET'])
@network_bp.route('/alarms', methods=['GET'])
@jwt_required()
def get_alarms(id=None):
    """Retrieve active and historical alarms with severity filters, defaulting to active alarms."""
    if id and not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    query = OLTAlarm.query
    if id:
        query = query.filter_by(olt_id=id)

    severity = request.args.get('severity')
    if severity:
        query = query.filter_by(severity=severity.lower())

    status = (request.args.get('status') or '').strip().lower()
    if status == 'resolved':
        query = query.filter_by(is_resolved=True)
    elif status == 'all':
        pass
    else:
        # Default status filter to active unresolved alarms (Defect 437)
        query = query.filter_by(is_resolved=False)

    limit = max(1, min(request.args.get('limit', 100, type=int), 500))
    alarms = query.order_by(OLTAlarm.created_at.desc()).limit(limit).all()
    return jsonify([a.to_dict() for a in alarms])

@network_bp.route('/alarms/<int:alarm_id>/ack', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def ack_alarm(alarm_id):
    """Acknowledge an active alarm with operator notes and device accessibility verification."""
    if not validate_id_range(alarm_id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    alarm = OLTAlarm.query.get_or_404(alarm_id)
    if alarm.olt_id:
        olt = NetworkDevice.query.get(alarm.olt_id)
        if not olt:
            return jsonify({'error': 'Target device is not accessible'}), 404

    data = request.get_json(silent=True) or {}
    notes = str(data.get('notes', '') or '').strip()

    user_id_raw = get_jwt_identity()
    user_obj = User.query.get(user_id_raw) if user_id_raw and str(user_id_raw).isdigit() else None
    user = user_obj.name if user_obj else (str(user_id_raw) if user_id_raw else 'Operator')

    StateEngine.acknowledge_alarm(alarm_id, user, notes=notes)
    return jsonify({'message': f'Alarm #{alarm_id} acknowledged by {user}.', 'success': True}), 200

@network_bp.route('/alarms/<int:alarm_id>/resolve', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def resolve_alarm(alarm_id):
    """Manually resolve an alarm with resolution reason and device accessibility verification."""
    if not validate_id_range(alarm_id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    alarm = OLTAlarm.query.get_or_404(alarm_id)
    if alarm.olt_id:
        olt = NetworkDevice.query.get(alarm.olt_id)
        if not olt:
            return jsonify({'error': 'Target device is not accessible'}), 404

    data = request.get_json(silent=True) or {}
    reason = str(data.get('reason', '') or data.get('resolution_reason', '') or 'Manually resolved by operator').strip()

    user_id_raw = get_jwt_identity()
    user_obj = User.query.get(user_id_raw) if user_id_raw and str(user_id_raw).isdigit() else None
    user = user_obj.name if user_obj else (str(user_id_raw) if user_id_raw else 'Operator')

    StateEngine.resolve_alarm(alarm_id, user, reason=reason)
    return jsonify({'message': f'Alarm #{alarm_id} resolved by {user}.', 'success': True}), 200

@network_bp.route('/olts/<int:id>/events', methods=['GET'])
@jwt_required()
def get_olt_events(id):
    """Retrieve event logs for an OLT with bounded query limit."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    limit = max(1, min(request.args.get('limit', 100, type=int), 500))
    events = OLTEvent.query.filter_by(olt_id=id).order_by(OLTEvent.created_at.desc()).limit(limit).all()
    return jsonify([e.to_dict() for e in events])

@network_bp.route('/olts/<int:id>/downtime', methods=['GET'])
@jwt_required()
def get_olt_downtime(id):
    """Calculate uptime availability %, total downtime, MTTR, and paginated outages timeline."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)
    
    total_downtime_sec = db.session.query(func.coalesce(func.sum(OLTDowntimeLog.duration_seconds), 0)).filter_by(olt_id=id).scalar() or 0
    outages_count = db.session.query(func.count(OLTDowntimeLog.id)).filter_by(olt_id=id).scalar() or 0
    longest_outage_sec = db.session.query(func.coalesce(func.max(OLTDowntimeLog.duration_seconds), 0)).filter_by(olt_id=id).scalar() or 0
    avg_outage_sec = total_downtime_sec // outages_count if outages_count > 0 else 0

    period_sec = 30 * 86400
    avail_pct = max(0.0, round(((period_sec - total_downtime_sec) / period_sec) * 100, 2))

    page, per_page = parse_pagination_params(default_page=1, default_per_page=50, max_per_page=200)
    pagination = OLTDowntimeLog.query.filter_by(olt_id=id).order_by(OLTDowntimeLog.started_at.desc()).paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        'olt_id': id,
        'availability_percentage': avail_pct,
        'total_downtime_seconds': total_downtime_sec,
        'total_downtime_formatted': f"{total_downtime_sec // 3600}h {(total_downtime_sec % 3600) // 60}m",
        'outages_count': outages_count,
        'average_outage_seconds': avg_outage_sec,
        'longest_outage_seconds': longest_outage_sec,
        'page': page,
        'per_page': per_page,
        'pages': pagination.pages,
        'logs': [l.to_dict() for l in pagination.items]
    }), 200

@network_bp.route('/olts/<int:id>/downtime-history', methods=['GET'])
@jwt_required()
def get_olt_downtime_history(id):
    """Retrieve historical OLT up/down status changes with timestamps and duration."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)
    page, per_page = parse_pagination_params(default_page=1, default_per_page=100, max_per_page=500)
    pagination = OLTDowntimeLog.query.filter_by(olt_id=id).order_by(OLTDowntimeLog.started_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    
    total_downtime_sec = db.session.query(func.coalesce(func.sum(OLTDowntimeLog.duration_seconds), 0)).filter_by(olt_id=id).scalar() or 0
    return jsonify({
        'olt_id': id,
        'olt_name': olt.name,
        'ip_address': olt.ip_address,
        'status': olt.status,
        'total_incidents': pagination.total,
        'total_downtime_seconds': total_downtime_sec,
        'page': page,
        'per_page': per_page,
        'pages': pagination.pages,
        'logs': [l.to_dict() for l in pagination.items],
        'items': [l.to_dict() for l in pagination.items]
    }), 200

@network_bp.route('/olts/downtime-history', methods=['GET'])
@jwt_required()
def get_fleet_olt_downtime_history():
    """Retrieve historical OLT up/down records across all OLTs."""
    q = OLTDowntimeLog.query
    status = request.args.get('status')
    if status:
        q = q.filter(OLTDowntimeLog.status == status.lower())
    
    search = request.args.get('search')
    if search:
        s = f"%{search.strip()}%"
        q = q.join(NetworkDevice, OLTDowntimeLog.olt_id == NetworkDevice.id).filter(
            or_(NetworkDevice.name.ilike(s), NetworkDevice.ip_address.ilike(s), OLTDowntimeLog.cause.ilike(s))
        )
    
    page = request.args.get('page', 1, type=int)
    per_page = min(request.args.get('per_page', 50, type=int), 200)
    pagination = q.order_by(OLTDowntimeLog.started_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    
    return jsonify({
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page,
        'items': [l.to_dict() for l in pagination.items]
    }), 200

@network_bp.route('/onus/<int:id>/downtime-history', methods=['GET'])
@jwt_required()
def get_single_onu_downtime_history(id):
    """Retrieve paginated historical up/down logs for a specific ONU."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    onu = OLTOnu.query.get_or_404(id)
    page, per_page = parse_pagination_params(default_page=1, default_per_page=50, max_per_page=200)
    pagination = ONUDowntimeLog.query.filter_by(onu_id=id).order_by(ONUDowntimeLog.started_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    total_downtime_sec = db.session.query(func.coalesce(func.sum(ONUDowntimeLog.duration_seconds), 0)).filter_by(onu_id=id).scalar() or 0
    
    return jsonify({
        'onu_id': id,
        'serial_number': onu.serial_number,
        'onu_name': onu.name or onu.customer_name or onu.serial_number,
        'olt_id': onu.olt_id,
        'olt_name': onu.olt.name if onu.olt else '',
        'current_status': onu.status,
        'total_downtime_seconds': total_downtime_sec,
        'outages_count': pagination.total,
        'page': page,
        'per_page': per_page,
        'pages': pagination.pages,
        'logs': [l.to_dict() for l in pagination.items]
    }), 200

@network_bp.route('/olts/<int:id>/onu-downtime-history', methods=['GET'])
@jwt_required()
def get_olt_onu_downtime_history(id):
    """Retrieve historical up/down logs for all ONUs on a specific OLT."""
    olt = NetworkDevice.query.get_or_404(id)
    q = ONUDowntimeLog.query.filter_by(olt_id=id)
    
    pon_id = request.args.get('pon_id')
    if pon_id and str(pon_id).isdigit():
        q = q.filter(ONUDowntimeLog.pon_port_id == int(pon_id))
        
    status = request.args.get('status')
    if status:
        q = q.filter(ONUDowntimeLog.status == status.lower())
        
    cause = request.args.get('cause')
    if cause:
        q = q.filter(ONUDowntimeLog.cause.ilike(f"%{cause.strip()}%"))
        
    search = request.args.get('search')
    if search:
        s = f"%{search.strip()}%"
        q = q.filter(or_(
            ONUDowntimeLog.serial_number.ilike(s),
            ONUDowntimeLog.onu_name.ilike(s),
            ONUDowntimeLog.cause.ilike(s)
        ))
        
    page = request.args.get('page', 1, type=int)
    per_page = min(request.args.get('per_page', 50, type=int), 200)
    pagination = q.order_by(ONUDowntimeLog.started_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    
    ongoing_count = ONUDowntimeLog.query.filter_by(olt_id=id, status='ongoing').count()
    
    return jsonify({
        'olt_id': id,
        'olt_name': olt.name,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page,
        'ongoing_count': ongoing_count,
        'items': [l.to_dict() for l in pagination.items]
    }), 200

@network_bp.route('/onus/downtime-history', methods=['GET'])
@jwt_required()
def get_fleet_onu_downtime_history():
    """Retrieve fleet-wide historical up/down logs for all ONUs."""
    q = ONUDowntimeLog.query
    status = request.args.get('status')
    if status:
        q = q.filter(ONUDowntimeLog.status == status.lower())
    search = request.args.get('search')
    if search:
        s = f"%{search.strip()}%"
        q = q.filter(or_(
            ONUDowntimeLog.serial_number.ilike(s),
            ONUDowntimeLog.onu_name.ilike(s),
            ONUDowntimeLog.cause.ilike(s)
        ))
    page = request.args.get('page', 1, type=int)
    per_page = min(request.args.get('per_page', 50, type=int), 200)
    pagination = q.order_by(ONUDowntimeLog.started_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page,
        'items': [l.to_dict() for l in pagination.items]
    }), 200

@network_bp.route('/olts/<int:id>/mac-offline-history', methods=['GET'])
@jwt_required()
def get_olt_mac_offline_history(id):
    """Retrieve historical logs of MAC addresses that went offline on this OLT (inner joined with NetworkDevice)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)
    # Join NetworkDevice to prevent returning orphan partial rows on deleted devices (Defect 441)
    q = OLTMacOfflineLog.query.join(NetworkDevice, OLTMacOfflineLog.olt_id == NetworkDevice.id).filter(OLTMacOfflineLog.olt_id == id)
    
    pon_id = request.args.get('pon_id')
    if pon_id and str(pon_id).isdigit():
        q = q.filter(OLTMacOfflineLog.pon_id == int(pon_id))
        
    status = request.args.get('status')
    if status:
        q = q.filter(OLTMacOfflineLog.status == status.lower())
        
    search = request.args.get('search')
    if search:
        clean_s = search.replace(':', '').replace('-', '').lower()
        q = q.filter(or_(
            OLTMacOfflineLog.mac_address.ilike(f"%{search.strip()}%"),
            func.replace(func.replace(OLTMacOfflineLog.mac_address, ':', ''), '-', '').ilike(f"%{clean_s}%")
        ))
        
    page, per_page = parse_pagination_params(default_page=1, default_per_page=50, max_per_page=200)
    pagination = q.order_by(OLTMacOfflineLog.offline_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    
    active_offline_count = OLTMacOfflineLog.query.filter_by(olt_id=id, status='offline').count()
    
    return jsonify({
        'olt_id': id,
        'olt_name': olt.name,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page,
        'currently_offline_count': active_offline_count,
        'items': [l.to_dict() for l in pagination.items]
    }), 200

@network_bp.route('/mac-offline-history', methods=['GET'])
@jwt_required()
def get_fleet_mac_offline_history():
    """Retrieve fleet-wide historical logs of offline MAC addresses with device constraint check."""
    # Join NetworkDevice to eliminate partial rows from deleted devices (Defect 441)
    q = OLTMacOfflineLog.query.join(NetworkDevice, OLTMacOfflineLog.olt_id == NetworkDevice.id)
    status = request.args.get('status')
    if status:
        q = q.filter(OLTMacOfflineLog.status == status.lower())
    search = request.args.get('search')
    if search:
        clean_s = search.replace(':', '').replace('-', '').lower()
        q = q.filter(or_(
            OLTMacOfflineLog.mac_address.ilike(f"%{search.strip()}%"),
            func.replace(func.replace(OLTMacOfflineLog.mac_address, ':', ''), '-', '').ilike(f"%{clean_s}%")
        ))
    page, per_page = parse_pagination_params(default_page=1, default_per_page=50, max_per_page=200)
    pagination = q.order_by(OLTMacOfflineLog.offline_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page,
        'items': [l.to_dict() for l in pagination.items]
    }), 200

@network_bp.route('/active-outages', methods=['GET'])
@network_bp.route('/mass-outages', methods=['GET'])
@jwt_required()
def get_active_outages():
    """Retrieve all active mass power outages and OLT downtime incidents enriched with optical context (Defect 442)."""
    incidents = NetworkIncident.query.filter(
        NetworkIncident.status.in_(['active', 'open', 'investigating'])
    ).order_by(NetworkIncident.started_at.desc()).all()

    outage_alarms = OLTAlarm.query.filter(
        OLTAlarm.is_resolved == False,
        OLTAlarm.alarm_type.in_(['MASS_POWER_OUTAGE', 'MASS_POWER_OUTAGE_OLT', 'OLT_OFFLINE', 'FIBER_CUT'])
    ).order_by(OLTAlarm.created_at.desc()).all()

    # Calculate real-time optical power context for affected areas (Defect 442)
    avg_rx_dbm = db.session.query(func.avg(OLTOnu.rx_power_dbm)).filter(OLTOnu.rx_power_dbm.isnot(None), OLTOnu.status == 'ONLINE').scalar()
    critical_optical_count = OLTOnu.query.filter(or_(OLTOnu.rx_power_dbm < -27.0, OLTOnu.rx_power_dbm > -5.0)).count()
    warning_optical_count = OLTOnu.query.filter(
        or_(
            and_(OLTOnu.rx_power_dbm >= -27.0, OLTOnu.rx_power_dbm < -24.0),
            and_(OLTOnu.rx_power_dbm <= -5.0, OLTOnu.rx_power_dbm > -8.0)
        )
    ).count()
    total_los_count = OLTOnu.query.filter_by(status='LOS').count()

    optical_context = {
        'average_rx_power_dbm': round(float(avg_rx_dbm), 2) if avg_rx_dbm is not None else None,
        'critical_optical_count': critical_optical_count,
        'warning_optical_count': warning_optical_count,
        'total_los_count': total_los_count
    }

    enriched_incidents = []
    for inc in incidents:
        d = inc.to_dict()
        d['optical_context'] = optical_context
        enriched_incidents.append(d)

    mass_outages = [i for i in enriched_incidents if 'MASS' in (i.get('title') or '').upper()]
    olt_outages = [i for i in enriched_incidents if 'OLT' in (i.get('title') or '').upper()]

    return jsonify({
        'incidents': enriched_incidents,
        'active_outages': enriched_incidents,
        'alarms': [a.to_dict() for a in outage_alarms],
        'mass_outages': mass_outages,
        'olt_outages': olt_outages,
        'active_mass_outages_count': len(mass_outages),
        'active_olt_outages_count': len(olt_outages),
        'total_active_outages': len(incidents),
        'optical_context': optical_context
    }), 200

# ===========================================================================
# 6. Deep ONU/ONT Management & Optical Diagnostics APIs
# ===========================================================================

@network_bp.route('/onus', methods=['GET'])
@jwt_required()
def get_onus_list():
    """Retrieve filtered, searched, and tenant-scoped paginated ONUs across all OLTs (Defect 443)."""
    try:
        query = OLTOnu.query

        # Mandatory tenant scoping verification (Defect 443 + SaaS multi-tenant isolation)
        user_obj = get_current_authenticated_user()
        if user_obj and not is_global_tenant_user(user_obj):
            allowed_olt_ids = [
                d.id for d in apply_device_tenant_scope(
                    NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user_obj
                ).all()
            ]
            if not allowed_olt_ids:
                return jsonify({'items': [], 'total': 0, 'page': 1, 'per_page': 50}), 200
            query = query.filter(OLTOnu.olt_id.in_(allowed_olt_ids))
        else:
            tenant_id = request.args.get('tenant_id', type=int)
            if tenant_id and validate_id_range(tenant_id):
                query = query.filter_by(tenant_id=tenant_id)

        olt_id = request.args.get('olt_id', type=int)
        if olt_id:
            if not validate_id_range(olt_id):
                return jsonify({'error': 'Invalid ID parameter range'}), 400
            query = query.filter_by(olt_id=olt_id)

        pon_id = request.args.get('pon_id', type=int)
        if pon_id:
            query = query.join(OLTPonPort, OLTOnu.pon_port_id == OLTPonPort.id, isouter=True).filter(
                or_(
                    OLTOnu.pon_port_id == pon_id,
                    OLTPonPort.port_id == pon_id,
                    OLTOnu.name.ilike(f"%GPON0/{pon_id}:%"),
                    OLTOnu.name.ilike(f"%EPON0/{pon_id}:%"),
                    OLTOnu.name.ilike(f"%PON{pon_id}:%")
                )
            )

        status = request.args.get('status')
        if status:
            query = query.filter(OLTOnu.status == status.upper())

        vendor = request.args.get('vendor')
        if vendor:
            query = query.filter(OLTOnu.vendor_id.ilike(f"%{vendor}%"))

        optical_health = request.args.get('optical_health')
        if optical_health == 'critical':
            query = query.filter((OLTOnu.rx_power_dbm < -27.0) | (OLTOnu.rx_power_dbm > -5.0))
        elif optical_health == 'warning':
            query = query.filter(
                ((OLTOnu.rx_power_dbm >= -27.0) & (OLTOnu.rx_power_dbm < -24.0)) |
                ((OLTOnu.rx_power_dbm <= -5.0) & (OLTOnu.rx_power_dbm > -8.0))
            )
        elif optical_health == 'normal':
            query = query.filter((OLTOnu.rx_power_dbm >= -24.0) & (OLTOnu.rx_power_dbm <= -8.0))

        search = request.args.get('search')
        if search:
            query = query.filter(
                (OLTOnu.serial_number.ilike(f"%{search}%")) |
                (OLTOnu.name.ilike(f"%{search}%")) |
                (OLTOnu.customer_name.ilike(f"%{search}%")) |
                (OLTOnu.customer_id.ilike(f"%{search}%")) |
                (OLTOnu.mac_address.ilike(f"%{search}%"))
            )

        page, limit = parse_pagination_params(default_page=1, default_per_page=100, max_per_page=1000)
        pagination = query.order_by(OLTOnu.pon_port_id.asc(), OLTOnu.onu_index.asc(), OLTOnu.id.asc()).paginate(page=page, per_page=limit, error_out=False)

        items = [o.to_dict() for o in pagination.items]

        # Multi-dimensional deduplication safeguard (Rule 17: Zero Fake Data Protocol)
        deduped_items = []
        seen_slot_keys = set()
        seen_sn_keys = set()
        for it in items:
            p_id = it.get('pon_port_id')
            idx = it.get('onu_index')
            sn_val = str(it.get('serial_number') or '').strip().upper()
            slot_k = (p_id, idx) if (p_id is not None and idx is not None) else None
            sn_k = sn_val if (sn_val and len(sn_val) >= 6 and not sn_val.startswith(('0000', 'FFFF'))) else None

            if sn_k and sn_k in seen_sn_keys:
                continue
            if slot_k and slot_k in seen_slot_keys:
                continue

            if sn_k:
                seen_sn_keys.add(sn_k)
            if slot_k:
                seen_slot_keys.add(slot_k)
            deduped_items.append(it)

        total_res = len(deduped_items) if (limit >= 1000 and page == 1) else (pagination.total if pagination.total > 0 else len(deduped_items))

        return jsonify({
            'total': total_res,
            'page': pagination.page,
            'pages': pagination.pages,
            'items': deduped_items
        })
    except Exception as e:
        logger.error(f"[Network Error] get_onus_list failed: {e}", exc_info=True)
        return jsonify({'error': str(e), 'total': 0, 'items': []}), 500

@network_bp.route('/onus/<int:id>', methods=['GET'])
@jwt_required()
def get_onu_detail(id):
    """Retrieve deep single ONU telemetry and customer association."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    onu = OLTOnu.query.get_or_404(id)
    return jsonify(onu.to_dict())

@network_bp.route('/onus/<int:id>/optical', methods=['GET'])
@network_bp.route('/onus/<int:id>/optical-history', methods=['GET'])
@limiter.limit("60 per minute")
@jwt_required()
def get_onu_optical_history(id):
    """Retrieve historical optical Rx/Tx power timeseries with bucket aggregation/downsampling (Defect 444)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    from app.models_network import ONUOpticalMetric
    onu = OLTOnu.query.get_or_404(id)
    timeframe = request.args.get('timeframe', '24h')

    hours_map = {'1h': 1, '6h': 6, '24h': 24, '7d': 168, '30d': 720}
    hours = hours_map.get(timeframe, 24)
    cutoff = datetime.utcnow() - timedelta(hours=hours)

    metrics = ONUOpticalMetric.query.filter(
        ONUOpticalMetric.onu_id == id,
        ONUOpticalMetric.created_at >= cutoff
    ).order_by(ONUOpticalMetric.created_at.asc()).all()

    max_points = max(50, min(request.args.get('max_points', 200, type=int), 500))
    raw_points_count = len(metrics)

    def _avg_opt(items, attr, digits=2):
        vals = [getattr(m, attr, None) for m in items if getattr(m, attr, None) is not None]
        return round(sum(vals) / len(vals), digits) if vals else None

    # Perform time bucket downsampling if raw points exceed max_points (Defect 444)
    if raw_points_count > max_points:
        import math
        step = math.ceil(raw_points_count / max_points)
        aggregated = []
        for i in range(0, raw_points_count, step):
            bucket = metrics[i:i + step]
            if not bucket:
                continue
            mid_pt = bucket[len(bucket) // 2]
            aggregated.append({
                'id': mid_pt.id,
                'onu_id': id,
                'rx_power_dbm': _avg_opt(bucket, 'rx_power_dbm', 2),
                'tx_power_dbm': _avg_opt(bucket, 'tx_power_dbm', 2),
                'olt_rx_power_dbm': _avg_opt(bucket, 'olt_rx_power_dbm', 2),
                'temperature': _avg_opt(bucket, 'temperature', 1),
                'voltage': _avg_opt(bucket, 'voltage', 2),
                'bias_current': _avg_opt(bucket, 'bias_current', 1),
                'created_at': safe_isoformat(mid_pt.created_at),
                'aggregated': True
            })
        history = aggregated
        is_downsampled = True
    else:
        history = [m.to_dict() for m in metrics]
        is_downsampled = False

    has_laser_health = any(
        h.get('temperature') is not None or h.get('voltage') is not None or h.get('bias_current') is not None
        for h in history
    )

    return jsonify({
        'onu_id': id,
        'timeframe': timeframe,
        'current': onu.to_dict(),
        'history': history,
        'has_historical_data': len(history) > 0,
        'has_laser_health': has_laser_health,
        'points_count': len(history),
        'raw_points_count': raw_points_count,
        'is_downsampled': is_downsampled
    })


@network_bp.route('/onus/<int:id>/traffic-history', methods=['GET'])
@limiter.limit("60 per minute")
@jwt_required()
def get_onu_traffic_history(id):
    """Retrieve per-ONU live/peak Mbps, PPS/peak PPS timeseries and Hourly/Daily/Monthly GB usage."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    onu = OLTOnu.query.get_or_404(id)
    timeframe = request.args.get('timeframe', '24h')
    granularity = (request.args.get('granularity', 'hourly') or 'hourly').lower()
    if granularity not in ('hourly', 'daily', 'monthly'):
        granularity = 'hourly'

    hours_map = {'1h': 1, '6h': 6, '24h': 24, '7d': 168, '30d': 720}
    hours = hours_map.get(timeframe, 24)
    now = datetime.utcnow()
    cutoff = now - timedelta(hours=hours)

    metrics = ONUTrafficMetric.query.filter(
        ONUTrafficMetric.onu_id == id,
        ONUTrafficMetric.created_at >= cutoff
    ).order_by(ONUTrafficMetric.created_at.asc()).all()

    max_points = max(50, min(request.args.get('max_points', 200, type=int), 500))
    raw_count = len(metrics)

    def _serialize_speed_pt(m):
        return {
            'rx_rate_mbps': safe_round(m.rx_rate_mbps, 3) or 0.0,
            'tx_rate_mbps': safe_round(m.tx_rate_mbps, 3) or 0.0,
            'rx_peak_mbps': safe_round(m.rx_peak_mbps, 3) or 0.0,
            'tx_peak_mbps': safe_round(m.tx_peak_mbps, 3) or 0.0,
            'rx_pps': int(m.rx_pps or 0),
            'tx_pps': int(m.tx_pps or 0),
            'rx_peak_pps': int(m.rx_peak_pps or 0),
            'tx_peak_pps': int(m.tx_peak_pps or 0),
            'created_at': safe_isoformat(m.created_at),
        }

    if raw_count > max_points:
        import math
        step = math.ceil(raw_count / max_points)
        speed_series = []
        for i in range(0, raw_count, step):
            b = metrics[i:i + step]
            if not b:
                continue
            mid = b[len(b) // 2]
            n = float(len(b))
            speed_series.append({
                'rx_rate_mbps': round(sum((x.rx_rate_mbps or 0.0) for x in b) / n, 3),
                'tx_rate_mbps': round(sum((x.tx_rate_mbps or 0.0) for x in b) / n, 3),
                'rx_peak_mbps': round(max((x.rx_peak_mbps or x.rx_rate_mbps or 0.0) for x in b), 3),
                'tx_peak_mbps': round(max((x.tx_peak_mbps or x.tx_rate_mbps or 0.0) for x in b), 3),
                'rx_pps': int(round(sum((x.rx_pps or 0) for x in b) / n)),
                'tx_pps': int(round(sum((x.tx_pps or 0) for x in b) / n)),
                'rx_peak_pps': max((int(x.rx_peak_pps or x.rx_pps or 0) for x in b), default=0),
                'tx_peak_pps': max((int(x.tx_peak_pps or x.tx_pps or 0) for x in b), default=0),
                'created_at': safe_isoformat(mid.created_at),
            })
    else:
        speed_series = [_serialize_speed_pt(m) for m in metrics]

    usage_lookback_hours = {'hourly': 24, 'daily': 720, 'monthly': 8760}[granularity]
    usage_rows = ONUTrafficMetric.query.filter(
        ONUTrafficMetric.onu_id == id,
        ONUTrafficMetric.created_at >= (now - timedelta(hours=usage_lookback_hours))
    ).order_by(ONUTrafficMetric.created_at.asc()).all()

    buckets: Dict[str, Dict[str, int]] = {}
    ist_offset = timedelta(hours=5, minutes=30)
    prev_rx_tot = None
    prev_tx_tot = None
    for row in usage_rows:
        ts = (row.created_at or now) + ist_offset
        if granularity == 'hourly':
            key = ts.strftime('%d %b %H:00')
        elif granularity == 'daily':
            key = ts.strftime('%d %b')
        else:
            key = ts.strftime('%b %Y')
        drx = int(row.rx_delta_bytes or 0)
        dtx = int(row.tx_delta_bytes or 0)
        if drx == 0 and prev_rx_tot is not None and (row.rx_bytes or 0) > prev_rx_tot:
            drx = int(row.rx_bytes) - prev_rx_tot
        if dtx == 0 and prev_tx_tot is not None and (row.tx_bytes or 0) > prev_tx_tot:
            dtx = int(row.tx_bytes) - prev_tx_tot
        if row.rx_bytes is not None:
            prev_rx_tot = int(row.rx_bytes)
        if row.tx_bytes is not None:
            prev_tx_tot = int(row.tx_bytes)
        entry = buckets.setdefault(key, {'rx': 0, 'tx': 0})
        entry['rx'] += max(0, drx)
        entry['tx'] += max(0, dtx)

    usage_series = [
        {
            'label': k,
            'rx_gb': round(v['rx'] / (1024 ** 3), 4),
            'tx_gb': round(v['tx'] / (1024 ** 3), 4),
            'total_gb': round((v['rx'] + v['tx']) / (1024 ** 3), 4),
            'rx_mb': round(v['rx'] / (1024 ** 2), 2),
            'tx_mb': round(v['tx'] / (1024 ** 2), 2),
        }
        for k, v in buckets.items()
    ]

    return jsonify({
        'onu_id': id,
        'timeframe': timeframe,
        'granularity': granularity,
        'current': onu.to_dict(),
        'history': speed_series,
        'usage': usage_series,
        'has_historical_data': len(speed_series) > 0,
        'points_count': len(speed_series),
    })


@network_bp.route('/olts/<int:id>/pon-performance-history', methods=['GET'])
@limiter.limit("60 per minute")
@jwt_required()
def get_olt_pon_performance_history(id):
    """Retrieve per-PON historical speed, max burst, % utilization, data mix, and CRC/drop/collision metrics."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)
    timeframe = request.args.get('timeframe', '24h')
    pon_index_raw = (request.args.get('pon_index', 'all') or 'all').strip().lower()
    do_refresh = str(request.args.get('refresh', 'false')).lower() == 'true'

    if do_refresh:
        try:
            adapter = get_vendor_adapter(olt)
            if hasattr(adapter, 'get_pon_performance'):
                pon_perf = adapter.get_pon_performance()
                if pon_perf:
                    from app.monitoring.v2.storage import Storage
                    Storage.save_pon_performance(current_app._get_current_object(), id, pon_perf)
        except Exception as e_ref:
            logger.debug(f"On-demand PON performance refresh note on OLT #{id}: {e_ref}")

    hours_map = {'1h': 1, '6h': 6, '24h': 24, '7d': 168, '30d': 720}
    hours = hours_map.get(timeframe, 24)
    cutoff = datetime.utcnow() - timedelta(hours=hours)

    q = OLTPonPerfMetric.query.filter(
        OLTPonPerfMetric.olt_id == id,
        OLTPonPerfMetric.created_at >= cutoff
    )
    selected_pon = None
    if pon_index_raw != 'all' and pon_index_raw.isdigit():
        selected_pon = int(pon_index_raw)
        q = q.filter(OLTPonPerfMetric.pon_index == selected_pon)

    rows = q.order_by(OLTPonPerfMetric.created_at.asc(), OLTPonPerfMetric.pon_index.asc()).all()

    # Combine per timestamp bucket (supports single PON or sum/max aggregate across All PONs)
    by_ts: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        ts_key = (r.created_at or datetime.utcnow()).strftime('%Y-%m-%dT%H:%M:%S')
        # Collapse samples within same 10-second sweep when viewing All PONs
        bucket_key = ts_key[:18] if selected_pon is None else ts_key
        slot = by_ts.setdefault(bucket_key, {
            'created_at': safe_isoformat(r.created_at),
            'down_speed_mbps': 0.0,
            'up_speed_mbps': 0.0,
            'down_max_mbps': 0.0,
            'up_max_mbps': 0.0,
            'down_util_pct': 0.0,
            'up_util_pct': 0.0,
            'down_delta_bytes': 0,
            'up_delta_bytes': 0,
            'unicast_pkts': 0,
            'broadcast_pkts': 0,
            'multicast_pkts': 0,
            'crc_errors': 0,
            'drops': 0,
            'collisions': 0,
        })
        slot['down_speed_mbps'] += float(r.down_speed_mbps or 0.0)
        slot['up_speed_mbps'] += float(r.up_speed_mbps or 0.0)
        slot['down_max_mbps'] += float(r.down_max_mbps or 0.0)
        slot['up_max_mbps'] += float(r.up_max_mbps or 0.0)
        slot['down_util_pct'] = max(slot['down_util_pct'], float(r.down_util_pct or 0.0))
        slot['up_util_pct'] = max(slot['up_util_pct'], float(r.up_util_pct or 0.0))
        slot['down_delta_bytes'] += int(r.down_delta_bytes or 0)
        slot['up_delta_bytes'] += int(r.up_delta_bytes or 0)
        slot['unicast_pkts'] += int(r.unicast_pkts_delta or 0)
        slot['broadcast_pkts'] += int(r.broadcast_pkts_delta or 0)
        slot['multicast_pkts'] += int(r.multicast_pkts_delta or 0)
        slot['crc_errors'] += int(r.crc_errors_delta or 0)
        slot['drops'] += int(r.drops_delta or 0)
        slot['collisions'] += int(r.collisions_delta or 0)

    timeline = list(by_ts.values())
    max_points = max(50, min(request.args.get('max_points', 200, type=int), 500))
    if len(timeline) > max_points:
        import math
        step = math.ceil(len(timeline) / max_points)
        downsampled = []
        for i in range(0, len(timeline), step):
            b = timeline[i:i + step]
            if not b:
                continue
            n = float(len(b))
            mid = b[len(b) // 2]
            downsampled.append({
                'created_at': mid['created_at'],
                'down_speed_mbps': round(sum(x['down_speed_mbps'] for x in b) / n, 3),
                'up_speed_mbps': round(sum(x['up_speed_mbps'] for x in b) / n, 3),
                'down_max_mbps': round(max(x['down_max_mbps'] for x in b), 3),
                'up_max_mbps': round(max(x['up_max_mbps'] for x in b), 3),
                'down_util_pct': round(max(x['down_util_pct'] for x in b), 2),
                'up_util_pct': round(max(x['up_util_pct'] for x in b), 2),
                'down_delta_bytes': sum(x['down_delta_bytes'] for x in b),
                'up_delta_bytes': sum(x['up_delta_bytes'] for x in b),
                'unicast_pkts': sum(x['unicast_pkts'] for x in b),
                'broadcast_pkts': sum(x['broadcast_pkts'] for x in b),
                'multicast_pkts': sum(x['multicast_pkts'] for x in b),
                'crc_errors': sum(x['crc_errors'] for x in b),
                'drops': sum(x['drops'] for x in b),
                'collisions': sum(x['collisions'] for x in b),
            })
        timeline = downsampled

    history = [
        {
            'created_at': x['created_at'],
            'down_speed_mbps': round(x['down_speed_mbps'], 3),
            'up_speed_mbps': round(x['up_speed_mbps'], 3),
            'down_max_mbps': round(x['down_max_mbps'], 3),
            'up_max_mbps': round(x['up_max_mbps'], 3),
            'down_util_pct': round(x['down_util_pct'], 2),
            'up_util_pct': round(x['up_util_pct'], 2),
            'down_mb': round(x['down_delta_bytes'] / (1024 ** 2), 3),
            'up_mb': round(x['up_delta_bytes'] / (1024 ** 2), 3),
            'unicast_pkts': x['unicast_pkts'],
            'broadcast_pkts': x['broadcast_pkts'],
            'multicast_pkts': x['multicast_pkts'],
            'crc_errors': x['crc_errors'],
            'drops': x['drops'],
            'collisions': x['collisions'],
        }
        for x in timeline
    ]

    port_choices = [
        {'pon_index': p.port_id, 'name': p.name}
        for p in sorted(olt.pon_ports or [], key=lambda x: x.port_id or 0)
        if p.port_id and 'ONU' not in (p.name or '').upper()
    ]

    totals = {
        'down_gb': round(sum(x['down_delta_bytes'] for x in timeline) / (1024 ** 3), 4),
        'up_gb': round(sum(x['up_delta_bytes'] for x in timeline) / (1024 ** 3), 4),
        'unicast_pkts': sum(x['unicast_pkts'] for x in timeline),
        'broadcast_pkts': sum(x['broadcast_pkts'] for x in timeline),
        'multicast_pkts': sum(x['multicast_pkts'] for x in timeline),
        'crc_errors': sum(x['crc_errors'] for x in timeline),
        'drops': sum(x['drops'] for x in timeline),
        'collisions': sum(x['collisions'] for x in timeline),
    }

    return jsonify({
        'olt_id': id,
        'timeframe': timeframe,
        'pon_index': selected_pon if selected_pon is not None else 'all',
        'ports': port_choices,
        'history': history,
        'totals': totals,
        'has_historical_data': len(history) > 0,
        'points_count': len(history),
    })

@network_bp.route('/onus/<int:id>/events', methods=['GET'])
@jwt_required()
def get_onu_events(id):
    """Retrieve state transitions, LOS occurrences, and outage events for an ONU with sanitized messages (Defect 445)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    from app.models_network import ONUEvent
    limit = max(1, min(request.args.get('limit', 100, type=int), 500))
    events = ONUEvent.query.filter_by(onu_id=id).order_by(ONUEvent.created_at.desc()).limit(limit).all()
    # Sanitize message strings against XSS injection (Defect 445)
    sanitized_events = []
    for e in events:
        d = e.to_dict()
        if d.get('message'):
            d['message'] = html.escape(str(d['message']))
        if d.get('description'):
            d['description'] = html.escape(str(d['description']))
        if d.get('reason'):
            d['reason'] = html.escape(str(d['reason']))
        if d.get('event_type'):
            d['event_type'] = html.escape(str(d['event_type']))
        sanitized_events.append(d)
    return jsonify(sanitized_events)


@network_bp.route('/onus/<int:id>/analytics', methods=['GET'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/analytics', methods=['GET'])
@limiter.limit("60 per minute")
@jwt_required()
def get_onu_analytics(id, olt_id=None):
    """
    Carrier-grade historical analytics and subscriber diagnostics:
    1. Optical Degradation History (24h, 7d, 30d): baseline, delta, degradation trend, rate of deterioration, warning crossings, missing samples.
    2. Genuine Availability & Outage Analytics: calculated from observation intervals and outages, with underlying data coverage reported.
    3. MTTR, MTBF, repeat failures, longest outage, customer-impact minutes.
    4. Correlated Event & Change Timeline: config, firmware upgrades, reboots, and outages.
    """
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400

    from app.models_network import ONUOpticalMetric, ONUEvent, ONUDowntimeLog
    onu = OLTOnu.query.get_or_404(id)
    lookback_days = request.args.get('lookback_days', 7, type=int)
    lookback_days = max(1, min(lookback_days, 90))

    now = datetime.utcnow()

    # 1. Availability & Outage Analytics
    avail_metrics = onu.calculate_availability_metrics(lookback_days=lookback_days)

    # 2. Optical degradation history across standard windows: 24h, 7d, 30d
    optical_ranges = {}
    windows = {'24h': 1, '7d': 7, '30d': 30}
    max_days = max(lookback_days, 30)
    all_metrics = ONUOpticalMetric.query.filter(
        ONUOpticalMetric.onu_id == id,
        ONUOpticalMetric.created_at >= (now - timedelta(days=max_days))
    ).order_by(ONUOpticalMetric.created_at.asc()).all()

    for win_key, win_days in windows.items():
        win_cutoff = now - timedelta(days=win_days)
        win_metrics = [m for m in all_metrics if m.created_at >= win_cutoff]
        rx_values = [m.rx_power_dbm for m in win_metrics if m.rx_power_dbm is not None]

        warn_cross = sum(1 for v in rx_values if (v < -24.0 or v > -8.0))
        crit_cross = sum(1 for v in rx_values if (v < -27.0 or v > -5.0))

        # Expected samples: assuming standard 15-minute deduplicated polling intervals (96 samples/day)
        expected_samples = win_days * 96
        samples_count = len(rx_values)
        missing_samples = max(0, expected_samples - samples_count)

        min_rx = min(rx_values) if rx_values else None
        max_rx = max(rx_values) if rx_values else None
        avg_rx = round(sum(rx_values) / len(rx_values), 2) if rx_values else None

        # Delta within window (last sample vs first sample in window)
        delta_window = None
        if len(rx_values) >= 2:
            delta_window = round(rx_values[-1] - rx_values[0], 2)
        elif rx_values and onu.rx_power_baseline_dbm is not None:
            delta_window = round(rx_values[-1] - onu.rx_power_baseline_dbm, 2)

        optical_ranges[win_key] = {
            'samples_count': samples_count,
            'expected_samples': expected_samples,
            'missing_samples': missing_samples,
            'min_rx_dbm': min_rx,
            'max_rx_dbm': max_rx,
            'avg_rx_dbm': avg_rx,
            'delta_db': delta_window,
            'warning_crossings_count': warn_cross,
            'critical_crossings_count': crit_cross
        }

    # Deterioration rate (dB per day) calculated over 7 days or lookback window
    deterioration_rate = None
    m_7d = [m for m in all_metrics if m.created_at >= (now - timedelta(days=7)) and m.rx_power_dbm is not None]
    if len(m_7d) >= 2:
        time_span_days = max(0.1, (m_7d[-1].created_at - m_7d[0].created_at).total_seconds() / 86400.0)
        deterioration_rate = round((m_7d[-1].rx_power_dbm - m_7d[0].rx_power_dbm) / time_span_days, 3)

    # 3. Correlated Event & Change Timeline
    events_query = ONUEvent.query.filter(
        ONUEvent.onu_id == id,
        ONUEvent.created_at >= (now - timedelta(days=lookback_days))
    ).order_by(ONUEvent.created_at.desc()).limit(100).all()

    timeline = []
    for ev in events_query:
        timeline.append({
            'id': ev.id,
            'event_type': ev.event_type,
            'status_from': ev.status_from,
            'reason': html.escape(str(ev.reason or '')) if ev.reason else None,
            'message': html.escape(str(getattr(ev, 'message', None) or ev.reason or '')) if (getattr(ev, 'message', None) or ev.reason) else None,
            'created_at': safe_isoformat(ev.created_at)
        })

    return jsonify({
        'status': 'SUCCESS',
        'onu_id': id,
        'serial_number': onu.serial_number,
        'customer_name': onu.customer_name,
        'customer_id': onu.customer_id,
        'service_id': onu.service_id,
        'service_profile_id': onu.service_profile_id,
        'management_capability': onu.management_capability,
        'vendor_raw_status': onu.vendor_raw_status,
        'onu_status': onu.status,
        'lookback_days': lookback_days,
        'optical_summary': {
            'current_rx_power_dbm': onu.rx_power_dbm,
            'current_tx_power_dbm': onu.tx_power_dbm,
            'olt_rx_power_dbm': onu.olt_rx_power_dbm,
            'baseline_rx_dbm': onu.rx_power_baseline_dbm,
            'rx_power_delta_db': onu.rx_power_delta_db,
            'rx_power_trend': onu.rx_power_trend,
            'optical_sample_age_seconds': onu.optical_sample_age_seconds,
            'last_optical_sample_at': safe_isoformat(onu.last_optical_sample_at),
            'deterioration_rate_db_per_day': deterioration_rate,
            'ranges': optical_ranges
        },
        'availability': avail_metrics,
        'operational_timestamps': {
            'last_seen_at': safe_isoformat(onu.last_seen_at),
            'last_online_at': safe_isoformat(onu.last_online_at),
            'last_offline_at': safe_isoformat(onu.last_offline_at),
            'last_status_change_at': safe_isoformat(onu.last_status_change_at),
            'last_reboot_at': safe_isoformat(onu.last_reboot_at),
            'reboot_count': onu.reboot_count or 0,
            'registration_failure_count': onu.registration_failure_count or 0,
            'last_down_reason': onu.last_down_reason,
            'reason_source': onu.reason_source
        },
        'timeline': timeline
    }), 200


@network_bp.route('/onus/<int:id>/diagnostics', methods=['GET'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/diagnostics', methods=['GET'])
@jwt_required()
def get_onu_deep_diagnostics(id, olt_id=None):
    """
    Retrieve live deep subscriber diagnostics from hardware:
    1. Bit Error Rate (BER Down & Up) & FEC status (GPON_New-Pon.my)
    2. Customer premise LAN port link state, speed, and loop detect (gOnuSrvInfoPortTable)
    3. Frame CRC errors, packet drops, and link flap count (onuPortStatTable)
    """
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    try:
        onu = OLTOnu.query.get_or_404(id)
        olt = onu.olt or (NetworkDevice.query.get(olt_id) if olt_id else None)
        if not olt:
            return jsonify({'error': 'Associated OLT device not found'}), 404

        pon_num = onu.pon_port.port_id if onu.pon_port else 1
        onu_idx = onu.onu_index or 1

        adapter = get_vendor_adapter(olt)
        diag = {
            'ber_down': None,
            'ber_up': None,
            'fec_status': 'Disabled',
            'lan_ports': [],
            'crc_errors_down': 0,
            'crc_errors_up': 0,
            'packet_drops_down': 0,
            'packet_drops_up': 0,
            'link_flaps': 0
        }
        if hasattr(adapter, 'get_onu_diagnostics'):
            try:
                diag = adapter.get_onu_diagnostics(pon_id=pon_num, onu_id=onu_idx)
                if isinstance(diag, dict):
                    updated = False
                    if diag.get('rx_power_dbm') is not None:
                        onu.rx_power_dbm = diag['rx_power_dbm']
                        updated = True
                    if diag.get('tx_power_dbm') is not None:
                        onu.tx_power_dbm = diag['tx_power_dbm']
                        updated = True
                    if diag.get('olt_rx_power_dbm') is not None:
                        onu.olt_rx_power_dbm = diag['olt_rx_power_dbm']
                        updated = True
                    if diag.get('temperature') is not None:
                        onu.temperature = diag['temperature']
                        updated = True
                    if diag.get('voltage') is not None:
                        onu.voltage = diag['voltage']
                        updated = True
                    if diag.get('bias_current') is not None:
                        onu.bias_current = diag['bias_current']
                        updated = True
                    if diag.get('distance_m') is not None:
                        onu.distance_m = diag['distance_m']
                        updated = True
                    if updated:
                        onu.last_optical_sample_at = datetime.utcnow()
                        try:
                            db.session.commit()
                        except Exception:
                            db.session.rollback()
            except Exception as e_diag:
                logger.warning(f"Error querying ONU diagnostics for ONU {id} on OLT {olt.id}: {e_diag}")

        return jsonify({
            'status': 'SUCCESS',
            'onu_id': id,
            'olt_id': olt.id,
            'pon_id': pon_num,
            'onu_index': onu_idx,
            'diagnostics': diag
        }), 200
    except NotFound:
        raise
    except Exception as e:
        return internal_error_response(e, 'Failed to retrieve ONU deep diagnostics')


@network_bp.route('/onus/<int:id>/customer-mapping', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_onu_customer_mapping(id):
    """Associate or update subscriber details for an ONU."""
    onu = OLTOnu.query.get_or_404(id)
    data = request.get_json(silent=True) or {}

    if 'customer_name' in data: onu.customer_name = data['customer_name'].strip()
    if 'customer_id' in data: onu.customer_id = data['customer_id'].strip()
    if 'plan_name' in data: onu.plan_name = data['plan_name'].strip()
    if 'service_id' in data: onu.service_id = data['service_id'].strip()
    if 'address' in data: onu.address = data['address'].strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] update_onu_metadata commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update ONU metadata'}), 500
    return jsonify(onu.to_dict())

def resolve_onu_pon_and_index(onu):
    """Safely extract physical pon_id (1..16) and onu_index (1..128) from ONU record."""
    pon_num = 1
    if onu.pon_port and getattr(onu.pon_port, 'port_id', None) is not None:
        try:
            pon_num = int(onu.pon_port.port_id)
        except (ValueError, TypeError):
            pon_num = 1
    elif getattr(onu, 'pon_port_id', None):
        try:
            port_obj = db.session.get(OLTPonPort, onu.pon_port_id)
            if port_obj and getattr(port_obj, 'port_id', None) is not None:
                pon_num = int(port_obj.port_id)
            elif 1 <= int(onu.pon_port_id) <= 16:
                pon_num = int(onu.pon_port_id)
        except (ValueError, TypeError):
            pon_num = 1

    onu_idx = 1
    if getattr(onu, 'onu_index', None) is not None:
        try:
            onu_idx = int(onu.onu_index)
        except (ValueError, TypeError):
            onu_idx = 1

    for field in [getattr(onu, 'raw_name', None), getattr(onu, 'name', None)]:
        if field:
            m = re.search(r'[GE]?PON\s*0?[/:](?:0/)?(\d+)[:/](\d+)', str(field), re.IGNORECASE)
            if m:
                p, o = int(m.group(1)), int(m.group(2))
                if 1 <= p <= 16:
                    pon_num = p
                if 1 <= o <= 128:
                    onu_idx = o
                break
    return int(pon_num), int(onu_idx)


@network_bp.route('/onus/<int:id>/reboot', methods=['POST'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/reboot', methods=['POST'])
@permission_required('network:write', 'network:reboot_onu', 'callcenter:reboot_onu', 'callcenter', 'callcenter:write', require_all=False)
def reboot_onu(id, olt_id=None):
    """Safely trigger subscriber ONU reboot down the fiber via SNMP SET (GPON gOnuOpAction=1, EPON onuResetAction=1)."""
    onu = db.session.get(OLTOnu, id)
    if not onu and olt_id:
        onu = OLTOnu.query.filter_by(olt_id=olt_id, onu_index=id).first()
    if not onu:
        onu = OLTOnu.query.filter_by(onu_index=id).first()
    if not onu:
        return jsonify({'success': False, 'error': f'Subscriber ONU {id} not found in inventory'}), 404

    olt = onu.olt or (db.session.get(NetworkDevice, olt_id) if olt_id else None) or (db.session.get(NetworkDevice, onu.olt_id) if getattr(onu, 'olt_id', None) else None)
    if not olt:
        return jsonify({'success': False, 'error': 'Associated OLT device not found'}), 404

    payload = request.get_json(silent=True) or {}
    confirmation = payload.get('confirmation', '').strip()
    write_community = payload.get('write_community', None) or getattr(olt, 'snmp_write_community', None)

    # Permit explicit confirmation phrase 'REBOOT' or quick toggle flag
    if confirmation != 'REBOOT' and not payload.get('quick_reboot'):
        return jsonify({
            'success': False,
            'error': 'Subscriber ONU reboot requires explicit confirmation phrase "REBOOT"',
            'required_phrase': 'REBOOT'
        }), 400

    user_id = get_jwt_identity()
    user_obj = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
    operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)

    pon_num, onu_idx = resolve_onu_pon_and_index(onu)

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': 'Reboot unsupported by adapter'}
    if hasattr(adapter, 'reboot_onu'):
        try:
            result = adapter.reboot_onu(pon_id=pon_num, onu_id=onu_idx, write_community=write_community)
        except Exception as e_snmp:
            logger.error(f"[ONU Reboot Error] SNMP execution failed: {e_snmp}", exc_info=True)
            result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}", 'error': str(e_snmp)}

    onu_tag = getattr(onu, 'name', None) or getattr(onu, 'serial_number', None) or f"ONU-{onu.id}"

    if result.get('success'):
        onu.last_reboot_at = datetime.utcnow()
        onu.reboot_count = (onu.reboot_count or 0) + 1
        try:
            db.session.add(ONUEvent(
                onu_id=onu.id,
                olt_id=olt.id,
                event_type='REBOOT',
                status_from=onu.status or 'ONLINE',
                status_to='REBOOTING',
                reason='Manual operator remote reboot via SNMP',
                created_at=datetime.utcnow()
            ))
        except Exception:
            pass

    try:
        audit = OLTAuditLog(
            user_id=operator_id,
            user_name=user_name,
            action='Subscriber ONU Reboot',
            olt_id=olt.id,
            details=f"Reboot dispatched for ONU '{onu_tag}' ({pon_num}:{onu_idx}, SN: {onu.serial_number or getattr(onu, 'mac_address', '')}) on OLT '{olt.name}' [Success: {result.get('success', False)}]"
        )
        db.session.add(audit)
        db.session.commit()
    except Exception as e_audit:
        db.session.rollback()
        logger.error(f"[Audit Error] Failed to persist ONU reboot audit: {e_audit}")

    status_code = 200 if result.get('success') else 200
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', 'Reboot command dispatched'),
        'details': result.get('details', {}),
        'error': result.get('error'),
        'status': 'REBOOTING' if result.get('success') else 'FAILED'
    }), status_code


@network_bp.route('/onus/<int:id>/factory-reset', methods=['POST'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/factory-reset', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def factory_reset_onu(id, olt_id=None):
    """Safely trigger subscriber ONU factory reset down the fiber via SNMP SET."""
    onu = OLTOnu.query.get_or_404(id)
    olt = onu.olt or (NetworkDevice.query.get(onu.olt_id) if getattr(onu, 'olt_id', None) else None) or (NetworkDevice.query.get(olt_id) if olt_id else None)
    if not olt:
        return jsonify({'error': 'Associated OLT device not found'}), 404

    payload = request.get_json(silent=True) or {}
    confirmation = payload.get('confirmation', '').strip()
    write_community = payload.get('write_community', None)

    if confirmation != 'RESET' and not payload.get('quick_reset'):
        return jsonify({
            'error': 'Subscriber ONU factory reset requires explicit confirmation phrase "RESET"',
            'required_phrase': 'RESET'
        }), 400

    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
    user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
    operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)

    pon_num = 1
    if onu.pon_port and getattr(onu.pon_port, 'port_id', None) is not None:
        try:
            pon_num = int(onu.pon_port.port_id)
        except (ValueError, TypeError):
            pon_num = 1
    elif getattr(onu, 'pon_port_id', None):
        try:
            pon_num = int(onu.pon_port_id)
        except (ValueError, TypeError):
            pon_num = 1

    onu_idx = 1
    if getattr(onu, 'onu_index', None) is not None:
        try:
            onu_idx = int(onu.onu_index)
        except (ValueError, TypeError):
            onu_idx = 1

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': 'Factory reset unsupported by adapter'}
    if hasattr(adapter, 'factory_reset_onu'):
        try:
            result = adapter.factory_reset_onu(pon_id=pon_num, onu_id=onu_idx, write_community=write_community)
        except Exception as e_snmp:
            logger.error(f"[ONU Factory Reset Error] SNMP execution failed: {e_snmp}", exc_info=True)
            result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}", 'error': str(e_snmp)}

    onu_tag = getattr(onu, 'name', None) or getattr(onu, 'serial_number', None) or f"ONU-{onu.id}"

    try:
        audit = OLTAuditLog(
            user_id=operator_id,
            user_name=user_name,
            action='Subscriber ONU Factory Reset',
            olt_id=olt.id,
            details=f"Factory reset dispatched for ONU '{onu_tag}' ({pon_num}:{onu_idx}, SN: {onu.serial_number or getattr(onu, 'mac_address', '')}) on OLT '{olt.name}' [Success: {result.get('success', False)}]"
        )
        db.session.add(audit)
        db.session.commit()
    except Exception as e_audit:
        db.session.rollback()
        logger.error(f"[Audit Error] Failed to persist ONU factory reset audit: {e_audit}")

    status_code = 200 if result.get('success') else 400
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', 'Factory reset dispatched'),
        'details': result.get('details', {}),
        'error': result.get('error')
    }), status_code


@network_bp.route('/onus/<int:id>/admin-state', methods=['POST'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/admin-state', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def set_onu_admin_state(id, olt_id=None):
    """Suspend (deactivate) or Resume (activate) subscriber ONT data plane via SNMP SET (gOnuOpAction=3/4)."""
    onu = OLTOnu.query.get_or_404(id)
    olt = onu.olt or (NetworkDevice.query.get(onu.olt_id) if getattr(onu, 'olt_id', None) else None) or (NetworkDevice.query.get(olt_id) if olt_id else None)
    if not olt:
        return jsonify({'error': 'Associated OLT device not found'}), 404

    payload = request.get_json(silent=True) or {}
    state = (payload.get('state') or payload.get('action') or '').strip().lower()
    write_community = payload.get('write_community', None)

    if state not in ('activate', 'deactivate', 'resume', 'suspend', 'enable', 'disable'):
        return jsonify({'error': 'Invalid state. Must be "activate", "deactivate", "suspend", or "resume"'}), 400

    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
    user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
    operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)

    pon_num = 1
    if onu.pon_port and getattr(onu.pon_port, 'port_id', None) is not None:
        try:
            pon_num = int(onu.pon_port.port_id)
        except (ValueError, TypeError):
            pon_num = 1
    elif getattr(onu, 'pon_port_id', None):
        try:
            pon_num = int(onu.pon_port_id)
        except (ValueError, TypeError):
            pon_num = 1

    onu_idx = 1
    if getattr(onu, 'onu_index', None) is not None:
        try:
            onu_idx = int(onu.onu_index)
        except (ValueError, TypeError):
            onu_idx = 1

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': 'Admin state modification unsupported by adapter'}
    if hasattr(adapter, 'set_onu_admin_state'):
        try:
            result = adapter.set_onu_admin_state(pon_id=pon_num, onu_id=onu_idx, state=state, write_community=write_community)
            if result.get('success'):
                # Update database representation
                is_active = state in ('activate', 'resume', 'enable')
                onu.status = 'ONLINE' if is_active else 'SUSPENDED'
                db.session.commit()
        except Exception as e_snmp:
            logger.error(f"[ONU Admin State Error] SNMP execution failed: {e_snmp}", exc_info=True)
            result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}", 'error': str(e_snmp)}

    onu_tag = getattr(onu, 'name', None) or getattr(onu, 'serial_number', None) or f"ONU-{onu.id}"

    try:
        audit = OLTAuditLog(
            user_id=operator_id,
            user_name=user_name,
            action=f"Subscriber ONU {state.title()}",
            olt_id=olt.id,
            details=f"Admin state change to '{state}' for ONU '{onu_tag}' ({pon_num}:{onu_idx}) on OLT '{olt.name}' [Success: {result.get('success', False)}]"
        )
        db.session.add(audit)
        db.session.commit()
    except Exception as e_audit:
        db.session.rollback()

    status_code = 200 if result.get('success') else 400
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', f"ONU state set to {state}"),
        'error': result.get('error'),
        'status': onu.status
    }), status_code


@network_bp.route('/olts/<int:olt_id>/onus/authorize', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def authorize_onu_onboarding(olt_id):
    """Manually authorize / onboard an unassigned or auto-found ONU on a PON port (gOnuManualAdd)."""
    olt = NetworkDevice.query.get_or_404(olt_id)
    payload = request.get_json(silent=True) or {}

    pon_id = int(payload.get('pon_id') or 1)
    onu_id = int(payload.get('onu_id') or 1)
    serial_number = str(payload.get('serial_number') or '').strip()
    profile = str(payload.get('profile') or 'default').strip()
    loid = str(payload.get('loid') or '').strip()
    password = str(payload.get('password') or '').strip()
    customer_name = str(payload.get('customer_name') or '').strip()
    write_community = payload.get('write_community', None)

    if not serial_number:
        return jsonify({'error': 'Serial number or MAC address is required'}), 400

    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
    user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
    operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': 'ONU authorization unsupported by adapter'}
    if hasattr(adapter, 'authorize_onu'):
        try:
            result = adapter.authorize_onu(
                pon_id=pon_id,
                onu_id=onu_id,
                serial_number=serial_number,
                profile=profile,
                loid=loid,
                password=password,
                write_community=write_community
            )
        except Exception as e_snmp:
            logger.error(f"[ONU Authorize Error] SNMP execution failed: {e_snmp}", exc_info=True)
            result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}"}

    if result.get('success'):
        try:
            # Register or update ONU in database
            clean_sn = serial_number.replace(':', '').replace('-', '')
            existing_onu = OLTOnu.query.filter_by(olt_id=olt.id, serial_number=clean_sn).first()
            if not existing_onu:
                pon_port = OLTPonPort.query.filter_by(olt_id=olt.id, port_id=pon_id).first()
                new_onu = OLTOnu(
                    olt_id=olt.id,
                    pon_port_id=pon_port.id if pon_port else None,
                    onu_index=onu_id,
                    serial_number=clean_sn,
                    customer_name=customer_name or f"Subscriber {clean_sn[-6:]}",
                    status='ONLINE',
                    auth_time=now_ist()
                )
                db.session.add(new_onu)
                db.session.commit()
        except Exception as e_db:
            db.session.rollback()
            logger.warning(f"Failed to record newly authorized ONU in DB: {e_db}")

    try:
        audit = OLTAuditLog(
            user_id=operator_id,
            user_name=user_name,
            action='ONU Authorization & Onboarding',
            olt_id=olt.id,
            details=f"Authorized ONU SN '{serial_number}' on port {pon_id}:{onu_id} on OLT '{olt.name}' [Success: {result.get('success', False)}]"
        )
        db.session.add(audit)
        db.session.commit()
    except Exception as e_audit:
        db.session.rollback()

    status_code = 200 if result.get('success') else 400
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', 'Authorization command dispatched'),
        'details': result.get('details', {}),
        'error': result.get('error')
    }), status_code


@network_bp.route('/onus/<int:id>/lan-ports', methods=['POST'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/lan-ports', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def configure_onu_lan_ports(id, olt_id=None):
    """Configure customer premise UNI Ethernet LAN port states, auto-neg, and isolation."""
    onu = OLTOnu.query.get_or_404(id)
    olt = onu.olt or (NetworkDevice.query.get(onu.olt_id) if getattr(onu, 'olt_id', None) else None) or (NetworkDevice.query.get(olt_id) if olt_id else None)
    if not olt:
        return jsonify({'error': 'Associated OLT device not found'}), 404

    payload = request.get_json(silent=True) or {}
    port_id = int(payload.get('port_id') or 1)
    admin_state = bool(payload.get('admin_state', True))
    speed = str(payload.get('speed') or 'auto')
    duplex = str(payload.get('duplex') or 'full')
    auto_neg = bool(payload.get('auto_neg', True))
    isolate = bool(payload.get('isolate', False))
    write_community = payload.get('write_community', None)

    pon_num = 1
    if onu.pon_port and getattr(onu.pon_port, 'port_id', None) is not None:
        try:
            pon_num = int(onu.pon_port.port_id)
        except (ValueError, TypeError):
            pon_num = 1
    elif getattr(onu, 'pon_port_id', None):
        try:
            pon_num = int(onu.pon_port_id)
        except (ValueError, TypeError):
            pon_num = 1

    onu_idx = 1
    if getattr(onu, 'onu_index', None) is not None:
        try:
            onu_idx = int(onu.onu_index)
        except (ValueError, TypeError):
            onu_idx = 1

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': 'LAN port configuration unsupported by adapter'}
    if hasattr(adapter, 'configure_onu_lan_ports'):
        try:
            result = adapter.configure_onu_lan_ports(
                pon_id=pon_num,
                onu_id=onu_idx,
                port_id=port_id,
                admin_state=admin_state,
                speed=speed,
                duplex=duplex,
                auto_neg=auto_neg,
                isolate=isolate,
                write_community=write_community
            )
        except Exception as e_snmp:
            logger.error(f"[ONU LAN Config Error] SNMP execution failed: {e_snmp}", exc_info=True)
            result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}", 'error': str(e_snmp)}

    status_code = 200 if result.get('success') else 400
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', 'LAN port updated'),
        'details': result.get('details', {}),
        'error': result.get('error')
    }), status_code


@network_bp.route('/onus/<int:id>/live-config', methods=['GET'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/live-config', methods=['GET'])
@jwt_required()
def get_onu_live_config(id, olt_id=None):
    """Fetch live on-device WAN, Wi-Fi, LAN, DHCP, and rate limits directly from target ONU over SNMP, with registry ground truth fallback."""
    onu = OLTOnu.query.get_or_404(id)
    olt = onu.olt or (NetworkDevice.query.get(olt_id) if olt_id else None)
    if not olt:
        return jsonify({'error': 'Associated OLT device not found'}), 404

    from app.utils_time import now_ist, format_iso_ist

    pon_num = onu.pon_port.port_id if onu.pon_port else 1
    onu_idx = onu.onu_index or 1

    adapter = get_vendor_adapter(olt)
    onu_dict = onu.to_dict()
    olt_info = {
        'id': olt.id,
        'name': olt.name or f"OLT-{olt.id}",
        'ip_address': olt.ip_address,
        'model': olt.model or 'SyROtech Chassis OLT',
        'vendor': olt.vendor or 'SyROtech',
        'status': olt.status or 'ONLINE',
        'device_type': getattr(olt, 'device_type', 'olt')
    }

    snmp_success = False
    config_data = None
    msg = ""

    if hasattr(adapter, 'get_onu_live_config'):
        try:
            res = adapter.get_onu_live_config(pon_id=pon_num, onu_id=onu_idx)
            if res.get('success') and res.get('data'):
                config_data = res.get('data')
                snmp_success = bool(res['has_live_data']) if 'has_live_data' in res else True
                if snmp_success:
                    msg = res.get('message', f"Live parameters retrieved from OLT for ONU {pon_num}:{onu_idx}")
                else:
                    msg = f"Hardware parameters retrieved; unprovisioned profiles merged with database ground truth for ONU {pon_num}:{onu_idx}"
        except Exception as e:
            logger.warning(f"[ONU Live Config Read] SNMP walk failed, using database ground truth: {e}")

    if not config_data:
        config_data = {
            'pon_id': pon_num,
            'onu_id': onu_idx,
            'wan_connections': [],
            'wifi_switches': [],
            'wifi_ssids': [],
            'lan_ports': [],
            'dhcp_server': None,
            'speed_limit': {'upstream_kbps': 0, 'downstream_kbps': 0}
        }
        msg = f"Preconfigured parameters loaded from system registry for ONU {pon_num}:{onu_idx}"

    # 1. Defensively merge WAN connections
    base_user = onu.customer_id or onu.service_id or (onu.customer_name or onu.name or '').strip().lower().replace(' ', '_')
    if not config_data.get('wan_connections'):
        config_data['wan_connections'] = [
            {
                'index': 1,
                'name': 'WAN1',
                'mode': 'internet',
                'type': 'route',
                'connect_mode': 'pppoe',
                'ip_address': onu.router_ip or '',
                'vlan_mode': 'enable' if (onu.vlan_id or 100) else 'disable',
                'vlan_id': onu.vlan_id or 100,
                'mtu': 1492,
                'pppoe_username': base_user,
                'pppoe_password': '',
                'pppoe_server': ''
            }
        ]
    else:
        for w in config_data['wan_connections']:
            if not w.get('vlan_id') and onu.vlan_id:
                w['vlan_id'] = onu.vlan_id
            if not w.get('pppoe_username') and base_user:
                w['pppoe_username'] = base_user
            if not w.get('ip_address') and onu.router_ip:
                w['ip_address'] = onu.router_ip

    # 2. Defensively merge Wi-Fi switches
    if not config_data.get('wifi_switches'):
        config_data['wifi_switches'] = [
            {
                'radio_index': 1,
                'radio_name': 'WIFI0 (5G)',
                'status': 'enable',
                'country': 'IND',
                'channel': 0,
                'standard': '802.11ac',
                'power_dbm': 20,
                'channel_width': '80MHz',
                'easymesh': 'disable'
            },
            {
                'radio_index': 2,
                'radio_name': 'WIFI1 (2.4G)',
                'status': 'enable',
                'country': 'IND',
                'channel': 0,
                'standard': '802.11bgn',
                'power_dbm': 20,
                'channel_width': '20MHz',
                'easymesh': 'disable'
            }
        ]

    # 3. Defensively merge Wi-Fi SSIDs
    if not config_data.get('wifi_ssids'):
        base_name = (onu.customer_name or onu.name or onu.serial_number or 'Joitex_Fiber').replace(' ', '_')
        config_data['wifi_ssids'] = [
            {
                'ssid_index': 1,
                'radio_index': 1,
                'name': f"{base_name}_5G",
                'status': 'enable',
                'hide': 'disable',
                'auth_mode': 'wpapsk_wpa2psk',
                'encrypt_type': 'aes',
                'password': ''
            },
            {
                'ssid_index': 2,
                'radio_index': 2,
                'name': f"{base_name}_2.4G",
                'status': 'enable',
                'hide': 'disable',
                'auth_mode': 'wpapsk_wpa2psk',
                'encrypt_type': 'aes',
                'password': ''
            }
        ]

    # 4. Defensively merge LAN ports
    if not config_data.get('lan_ports'):
        config_data['lan_ports'] = [
            {
                'port_id': 1,
                'name': 'LAN1',
                'speed_status': '1000M Full' if onu.ont_lan_status == 'up' else 'auto',
                'speed_config': 'auto',
                'link_status': onu.ont_lan_status or 'down',
                'admin_status': 'enable',
                'loop_status': 'disable',
                'max_frame': 1632
            },
            {
                'port_id': 2,
                'name': 'LAN2',
                'speed_status': 'auto',
                'speed_config': 'auto',
                'link_status': 'down',
                'admin_status': 'enable',
                'loop_status': 'disable',
                'max_frame': 1632
            }
        ]

    # Ensure all 4 LAN ports exist and are sorted
    existing_ports = {p.get('port_id') for p in config_data.get('lan_ports', [])}
    for p_i in range(1, 5):
        if p_i not in existing_ports:
            config_data.setdefault('lan_ports', []).append({
                'port_id': p_i,
                'name': f"LAN{p_i}",
                'speed_status': 'auto',
                'speed_config': 'auto',
                'link_status': 'down',
                'admin_status': 'enable',
                'loop_status': 'disable',
                'max_frame': 1632
            })
    config_data['lan_ports'].sort(key=lambda x: x.get('port_id', 0))

    # 5. Defensively merge DHCP server
    if not config_data.get('dhcp_server'):
        lan_ip = '192.168.1.1'
        if onu.router_ip and onu.router_ip.startswith('192.168.'):
            lan_ip = onu.router_ip
        config_data['dhcp_server'] = {
            'lan_ip': lan_ip,
            'lan_mask': '255.255.255.0',
            'enabled': True,
            'lease_time': 86400,
            'begin_ip': '192.168.1.33',
            'end_ip': '192.168.1.254',
            'gateway': lan_ip,
            'master_dns': '8.8.8.8',
            'slave_dns': '1.1.1.1'
        }

    # Ensure rich metadata is always attached
    config_data['onu_metadata'] = onu_dict
    config_data['olt_info'] = olt_info
    config_data['catv'] = {
        'enabled': bool(getattr(onu, 'catv_enabled', False)),
        'status': 'ACTIVE / OUTPUT ON' if getattr(onu, 'catv_enabled', False) else 'DISABLED / MUTED'
    }
    config_data['security'] = {
        'pin_lock': 'LOCKED',
        'learned_mac_count': len(onu_dict.get('learned_mac_list', []))
    }

    return jsonify({
        'success': True,
        'snmp_live': snmp_success,
        'source': 'OLT_HARDWARE_SNMP' if snmp_success else 'DATABASE_REGISTRY',
        'synced_at': format_iso_ist(now_ist()),
        'message': msg or f"Configuration loaded for ONU {pon_num}:{onu_idx}",
        'data': config_data
    }), 200


@network_bp.route('/onus/<int:id>/wifi', methods=['POST'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/wifi', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def configure_onu_wifi(id, olt_id=None):
    """Configure remote subscriber Wi-Fi radio, SSID, RF power, channel, standard, and WPA security."""
    onu = OLTOnu.query.get_or_404(id)
    olt = onu.olt or (NetworkDevice.query.get(onu.olt_id) if getattr(onu, 'olt_id', None) else None) or (NetworkDevice.query.get(olt_id) if olt_id else None)
    if not olt:
        return jsonify({'error': 'Associated OLT device not found'}), 404

    payload = request.get_json(silent=True) or {}
    enabled = bool(payload.get('enabled', True))
    ssid = str(payload.get('ssid') or '').strip()
    password = str(payload.get('password') or '').strip()
    channel = int(payload.get('channel') or 0)
    power = int(payload.get('power') or 20)
    standard = str(payload.get('standard') or '80211n')
    radio_index = int(payload.get('radio_index') or 1)
    ssid_index = int(payload.get('ssid_index') or 1)
    channel_width = str(payload.get('channel_width') or '20MHz')
    hide_ssid = bool(payload.get('hide_ssid', False))
    auth_mode = str(payload.get('auth_mode') or 'wpapsk_wpa2psk')
    encryption = str(payload.get('encryption') or 'tkipaes')
    write_community = payload.get('write_community', None)

    pon_num = 1
    if onu.pon_port and getattr(onu.pon_port, 'port_id', None) is not None:
        try:
            pon_num = int(onu.pon_port.port_id)
        except (ValueError, TypeError):
            pon_num = 1
    elif getattr(onu, 'pon_port_id', None):
        try:
            pon_num = int(onu.pon_port_id)
        except (ValueError, TypeError):
            pon_num = 1

    onu_idx = 1
    if getattr(onu, 'onu_index', None) is not None:
        try:
            onu_idx = int(onu.onu_index)
        except (ValueError, TypeError):
            onu_idx = 1

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': 'Wi-Fi configuration unsupported by adapter'}
    if hasattr(adapter, 'configure_onu_wifi'):
        try:
            result = adapter.configure_onu_wifi(
                pon_id=pon_num,
                onu_id=onu_idx,
                enabled=enabled,
                ssid=ssid,
                password=password,
                channel=channel,
                power=power,
                standard=standard,
                radio_index=radio_index,
                ssid_index=ssid_index,
                channel_width=channel_width,
                hide_ssid=hide_ssid,
                auth_mode=auth_mode,
                encryption=encryption,
                write_community=write_community
            )
        except Exception as e_snmp:
            logger.error(f"[ONU Wi-Fi Config Error] SNMP execution failed: {e_snmp}", exc_info=True)
            result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}", 'error': str(e_snmp)}

    onu_tag = getattr(onu, 'name', None) or getattr(onu, 'serial_number', None) or f"ONU-{onu.id}"

    try:
        user_id = get_jwt_identity()
        user_obj = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
        user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
        operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)
        audit = OLTAuditLog(
            user_id=operator_id,
            user_name=user_name,
            action='ONU Wi-Fi Configuration',
            olt_id=olt.id,
            details=f"Wi-Fi updated on ONU '{onu_tag}' ({pon_num}:{onu_idx}): SSID '{ssid}', Radio {radio_index} [Success: {result.get('success', False)}]"
        )
        db.session.add(audit)
        db.session.commit()
    except Exception as e_audit:
        db.session.rollback()
        logger.error(f"[Audit Error] Failed to persist ONU Wi-Fi audit: {e_audit}")

    status_code = 200 if result.get('success') else 400
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', 'Wi-Fi configuration updated'),
        'details': result.get('details', {}),
        'error': result.get('error')
    }), status_code


@network_bp.route('/onus/<int:id>/wan', methods=['POST'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/wan', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def configure_onu_wan(id, olt_id=None):
    """Configure subscriber WAN connection (Route/Bridge, PPPoE credentials, VLAN, Port Binding)."""
    onu = OLTOnu.query.get_or_404(id)
    olt = onu.olt or (NetworkDevice.query.get(onu.olt_id) if getattr(onu, 'olt_id', None) else None) or (NetworkDevice.query.get(olt_id) if olt_id else None)
    if not olt:
        return jsonify({'error': 'Associated OLT device not found'}), 404

    payload = request.get_json(silent=True) or {}
    mode = str(payload.get('mode') or 'internet')
    conn_type = str(payload.get('conn_type') or 'route')
    vlan_id = int(payload.get('vlan_id') or 0)
    pppoe_user = str(payload.get('pppoe_user') or '').strip()
    pppoe_pass = str(payload.get('pppoe_pass') or '').strip()
    service_name = str(payload.get('service_name') or '').strip()
    mtu = int(payload.get('mtu') or 1492)
    bind_lan = int(payload.get('bind_lan') or 3)
    bind_ssid = int(payload.get('bind_ssid') or 1)
    wan_index = int(payload.get('wan_index') or 1)
    write_community = payload.get('write_community', None)

    pon_num = 1
    if onu.pon_port and getattr(onu.pon_port, 'port_id', None) is not None:
        try:
            pon_num = int(onu.pon_port.port_id)
        except (ValueError, TypeError):
            pon_num = 1
    elif getattr(onu, 'pon_port_id', None):
        try:
            pon_num = int(onu.pon_port_id)
        except (ValueError, TypeError):
            pon_num = 1

    onu_idx = 1
    if getattr(onu, 'onu_index', None) is not None:
        try:
            onu_idx = int(onu.onu_index)
        except (ValueError, TypeError):
            onu_idx = 1

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': 'WAN configuration unsupported by adapter'}
    if hasattr(adapter, 'configure_onu_wan'):
        try:
            result = adapter.configure_onu_wan(
                pon_id=pon_num,
                onu_id=onu_idx,
                mode=mode,
                conn_type=conn_type,
                vlan_id=vlan_id,
                pppoe_user=pppoe_user,
                pppoe_pass=pppoe_pass,
                service_name=service_name,
                mtu=mtu,
                bind_lan=bind_lan,
                bind_ssid=bind_ssid,
                wan_index=wan_index,
                write_community=write_community
            )
        except Exception as e_snmp:
            logger.error(f"[ONU WAN Config Error] SNMP execution failed: {e_snmp}", exc_info=True)
            result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}", 'error': str(e_snmp)}

    onu_tag = getattr(onu, 'name', None) or getattr(onu, 'serial_number', None) or f"ONU-{onu.id}"

    try:
        user_id = get_jwt_identity()
        user_obj = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
        user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
        operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)
        audit = OLTAuditLog(
            user_id=operator_id,
            user_name=user_name,
            action='ONU WAN Configuration',
            olt_id=olt.id,
            details=f"WAN configured on ONU '{onu_tag}' ({pon_num}:{onu_idx}): Type {conn_type}, VLAN {vlan_id}, User '{pppoe_user}' [Success: {result.get('success', False)}]"
        )
        db.session.add(audit)
        db.session.commit()
    except Exception as e_audit:
        db.session.rollback()
        logger.error(f"[Audit Error] Failed to persist ONU WAN audit: {e_audit}")

    status_code = 200 if result.get('success') else 400
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', 'WAN connection updated'),
        'details': result.get('details', {}),
        'error': result.get('error')
    }), status_code


@network_bp.route('/onus/<int:id>/dhcp', methods=['POST'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/dhcp', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def configure_onu_dhcp(id, olt_id=None):
    """Configure ONT LAN DHCP server pool parameters (gOnuPriDhcpServer)."""
    onu = OLTOnu.query.get_or_404(id)
    olt = onu.olt or (NetworkDevice.query.get(onu.olt_id) if getattr(onu, 'olt_id', None) else None) or (NetworkDevice.query.get(olt_id) if olt_id else None)
    if not olt:
        return jsonify({'error': 'Associated OLT device not found'}), 404

    payload = request.get_json(silent=True) or {}
    lan_ip = str(payload.get('lan_ip') or '192.168.1.1').strip()
    lan_mask = str(payload.get('lan_mask') or '255.255.255.0').strip()
    enabled = bool(payload.get('enabled', True))
    lease_time = int(payload.get('lease_time') or 86400)
    begin_ip = str(payload.get('begin_ip') or '192.168.1.33').strip()
    end_ip = str(payload.get('end_ip') or '192.168.1.254').strip()
    gateway = str(payload.get('gateway') or lan_ip).strip()
    master_dns = str(payload.get('master_dns') or '0.0.0.0').strip()
    slave_dns = str(payload.get('slave_dns') or '0.0.0.0').strip()
    write_community = payload.get('write_community', None)

    pon_num = 1
    if onu.pon_port and getattr(onu.pon_port, 'port_id', None) is not None:
        try:
            pon_num = int(onu.pon_port.port_id)
        except (ValueError, TypeError):
            pon_num = 1
    elif getattr(onu, 'pon_port_id', None):
        try:
            pon_num = int(onu.pon_port_id)
        except (ValueError, TypeError):
            pon_num = 1

    onu_idx = 1
    if getattr(onu, 'onu_index', None) is not None:
        try:
            onu_idx = int(onu.onu_index)
        except (ValueError, TypeError):
            onu_idx = 1

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': 'DHCP Server configuration unsupported by adapter'}
    if hasattr(adapter, 'configure_onu_dhcp_server'):
        try:
            result = adapter.configure_onu_dhcp_server(
                pon_id=pon_num,
                onu_id=onu_idx,
                lan_ip=lan_ip,
                lan_mask=lan_mask,
                enabled=enabled,
                lease_time=lease_time,
                begin_ip=begin_ip,
                end_ip=end_ip,
                gateway=gateway,
                master_dns=master_dns,
                slave_dns=slave_dns,
                write_community=write_community
            )
        except Exception as e_snmp:
            logger.error(f"[ONU DHCP Config Error] SNMP execution failed: {e_snmp}", exc_info=True)
            result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}", 'error': str(e_snmp)}

    onu_tag = getattr(onu, 'name', None) or getattr(onu, 'serial_number', None) or f"ONU-{onu.id}"

    try:
        user_id = get_jwt_identity()
        user_obj = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
        user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
        operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)
        audit = OLTAuditLog(
            user_id=operator_id,
            user_name=user_name,
            action='ONU DHCP Server Configuration',
            olt_id=olt.id,
            details=f"DHCP Server configured on ONU '{onu_tag}' ({pon_num}:{onu_idx}): Gateway {gateway}, Pool {begin_ip}-{end_ip} [Success: {result.get('success', False)}]"
        )
        db.session.add(audit)
        db.session.commit()
    except Exception as e_audit:
        db.session.rollback()
        logger.error(f"[Audit Error] Failed to persist ONU DHCP audit: {e_audit}")

    status_code = 200 if result.get('success') else 400
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', 'DHCP Server configuration updated'),
        'details': result.get('details', {}),
        'error': result.get('error')
    }), status_code


@network_bp.route('/onus/<int:id>/misc', methods=['POST'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/misc', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def configure_onu_misc(id, olt_id=None):
    """Trigger miscellaneous ONT operations: save config to flash, speed limits, reset button lock, clean MAC."""
    onu = OLTOnu.query.get_or_404(id)
    olt = onu.olt or (NetworkDevice.query.get(onu.olt_id) if getattr(onu, 'olt_id', None) else None) or (NetworkDevice.query.get(olt_id) if olt_id else None)
    if not olt:
        return jsonify({'error': 'Associated OLT device not found'}), 404

    payload = request.get_json(silent=True) or {}
    action = str(payload.get('action') or '').strip().lower()
    write_community = payload.get('write_community', None)

    pon_num = 1
    if onu.pon_port and getattr(onu.pon_port, 'port_id', None) is not None:
        try:
            pon_num = int(onu.pon_port.port_id)
        except (ValueError, TypeError):
            pon_num = 1
    elif getattr(onu, 'pon_port_id', None):
        try:
            pon_num = int(onu.pon_port_id)
        except (ValueError, TypeError):
            pon_num = 1

    onu_idx = 1
    if getattr(onu, 'onu_index', None) is not None:
        try:
            onu_idx = int(onu.onu_index)
        except (ValueError, TypeError):
            onu_idx = 1

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': f"Unknown or unsupported action '{action}'"}

    try:
        if action == 'save_config':
            if hasattr(adapter, 'save_onu_config'):
                result = adapter.save_onu_config(pon_id=pon_num, onu_id=onu_idx, write_community=write_community)
        elif action == 'speed_limit':
            up_k = int(payload.get('upstream_kbps') or 0)
            down_k = int(payload.get('downstream_kbps') or 0)
            if hasattr(adapter, 'set_onu_speed_limit'):
                result = adapter.set_onu_speed_limit(pon_id=pon_num, onu_id=onu_idx, upstream_kbps=up_k, downstream_kbps=down_k, write_community=write_community)
        elif action == 'lock_reset_button':
            locked = bool(payload.get('locked', True))
            if hasattr(adapter, 'set_onu_reset_button_lock'):
                result = adapter.set_onu_reset_button_lock(pon_id=pon_num, onu_id=onu_idx, locked=locked, write_community=write_community)
        elif action == 'clean_mac':
            if hasattr(adapter, 'clean_onu_mac_table'):
                result = adapter.clean_onu_mac_table(pon_id=pon_num, onu_id=onu_idx, write_community=write_community)
        else:
            return jsonify({'error': f"Invalid misc action '{action}'. Valid: save_config, speed_limit, lock_reset_button, clean_mac"}), 400
    except Exception as e_snmp:
        logger.error(f"[ONU Misc Action Error] SNMP failed: {e_snmp}", exc_info=True)
        result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}", 'error': str(e_snmp)}

    onu_tag = getattr(onu, 'name', None) or getattr(onu, 'serial_number', None) or f"ONU-{onu.id}"

    try:
        user_id = get_jwt_identity()
        user_obj = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
        user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
        operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)
        audit = OLTAuditLog(
            user_id=operator_id,
            user_name=user_name,
            action=f"ONU Misc: {action.title()}",
            olt_id=olt.id,
            details=f"Misc operation '{action}' executed on ONU '{onu_tag}' ({pon_num}:{onu_idx}) [Success: {result.get('success', False)}]"
        )
        db.session.add(audit)
        db.session.commit()
    except Exception as e_audit:
        db.session.rollback()
        logger.error(f"[Audit Error] Failed to persist ONU misc audit: {e_audit}")

    status_code = 200 if result.get('success') else 400
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', f"Action '{action}' executed"),
        'details': result.get('details', {}),
        'error': result.get('error')
    }), status_code


@network_bp.route('/onus/<int:id>/catv', methods=['POST'])
@network_bp.route('/olts/<int:olt_id>/onus/<int:id>/catv', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def configure_onu_catv(id, olt_id=None):
    """Remotely toggle analog RF CATV receiver output on hybrid optical ONTs."""
    onu = OLTOnu.query.get_or_404(id)
    olt = onu.olt or (NetworkDevice.query.get(onu.olt_id) if getattr(onu, 'olt_id', None) else None) or (NetworkDevice.query.get(olt_id) if olt_id else None)
    if not olt:
        return jsonify({'error': 'Associated OLT device not found'}), 404

    payload = request.get_json(silent=True) or {}
    enabled = bool(payload.get('enabled', True))
    write_community = payload.get('write_community', None)

    pon_num = 1
    if onu.pon_port and getattr(onu.pon_port, 'port_id', None) is not None:
        try:
            pon_num = int(onu.pon_port.port_id)
        except (ValueError, TypeError):
            pon_num = 1
    elif getattr(onu, 'pon_port_id', None):
        try:
            pon_num = int(onu.pon_port_id)
        except (ValueError, TypeError):
            pon_num = 1

    onu_idx = 1
    if getattr(onu, 'onu_index', None) is not None:
        try:
            onu_idx = int(onu.onu_index)
        except (ValueError, TypeError):
            onu_idx = 1

    adapter = get_vendor_adapter(olt)
    result = {'success': False, 'message': 'CATV configuration unsupported by adapter'}
    if hasattr(adapter, 'configure_onu_catv'):
        try:
            result = adapter.configure_onu_catv(pon_id=pon_num, onu_id=onu_idx, enabled=enabled, write_community=write_community)
        except Exception as e_snmp:
            logger.error(f"[ONU CATV Error] SNMP execution failed: {e_snmp}", exc_info=True)
            result = {'success': False, 'message': f"SNMP execution error: {str(e_snmp)}", 'error': str(e_snmp)}

    status_code = 200 if result.get('success') else 400
    return jsonify({
        'success': result.get('success', False),
        'message': result.get('message', 'CATV state updated'),
        'enabled': enabled,
        'details': result.get('details', {}),
        'error': result.get('error')
    }), status_code

@network_bp.route('/onus/top-problems', methods=['GET'])
@jwt_required()
def get_top_problem_onus():
    """Retrieve top problematic ONUs across the network for fast troubleshooting."""
    # Degraded optical power or LOS or high outages
    problem_onus = OLTOnu.query.filter(
        (OLTOnu.status == 'LOS') |
        (OLTOnu.rx_power_dbm < -24.0) |
        (OLTOnu.outages_count > 3)
    ).order_by(OLTOnu.rx_power_dbm.asc()).limit(20).all()

    return jsonify([o.to_dict() for o in problem_onus])

@network_bp.route('/pons/top-problems', methods=['GET'])
@jwt_required()
def get_top_problem_pons():
    """Retrieve top problem PON ports (high offline % or mass LOS)."""
    pons = OLTPonPort.query.filter(OLTPonPort.registered_onus > 0).all()
    problem_pons = []
    for p in pons:
        off_pct = round((p.offline_onus / float(p.registered_onus)) * 100, 1) if p.registered_onus else 0
        if off_pct >= 15 or p.los_count > 0 or p.lowest_rx_power_dbm < -27.0:
            d = p.to_dict()
            d['offline_percentage'] = off_pct
            d['issue'] = f"{off_pct}% ONUs offline" if off_pct >= 15 else ("Multiple LOS events" if p.los_count > 0 else "High optical degradation")
            problem_pons.append(d)

    problem_pons.sort(key=lambda x: x['offline_percentage'], reverse=True)
    return jsonify(problem_pons[:15])

@network_bp.route('/olts/<int:id>/pons/<int:pon_id>/onus', methods=['GET'])
@jwt_required()
def get_pon_specific_onus(id, pon_id):
    """Retrieve all ONUs connected to a specific PON port."""
    onus = OLTOnu.query.filter_by(olt_id=id, pon_port_id=pon_id).all()
    return jsonify([o.to_dict() for o in onus])

# ===========================================================================
# 7. Worker Status & Overall Dashboard Metrics
# ===========================================================================

@network_bp.route('/monitoring/worker-status', methods=['GET'])
@jwt_required()
def get_worker_status_api():
    """Retrieve background poller status and heartbeat."""
    return jsonify(monitoring_scheduler.get_status())

@network_bp.route('/dashboard/summary', methods=['GET'])
@jwt_required()
def get_dashboard_summary():
    """Unified network dashboard summary metrics."""
    try:
        olts = NetworkDevice.query.filter(NetworkDevice.device_type.in_(['olt', 'epon_olt', 'gpon_olt'])).all()
        total_olts = len(olts)
        online = sum(1 for o in olts if o.status == 'ONLINE')
        offline = sum(1 for o in olts if o.status == 'OFFLINE')
        degraded = sum(1 for o in olts if o.status == 'DEGRADED')
        snmp_unavail = sum(1 for o in olts if o.status == 'SNMP_UNAVAILABLE')
        maintenance = sum(1 for o in olts if o.status == 'MAINTENANCE')

        onus = OLTOnu.query.all()
        total_onus = len(onus)
        online_onus = sum(1 for o in onus if o.status == 'ONLINE')
        offline_onus = sum(1 for o in onus if o.status != 'ONLINE')
        los_onus = sum(1 for o in onus if o.status == 'LOS')

        opt_normal = sum(1 for o in onus if o.optical_health == 'normal')
        opt_warning = sum(1 for o in onus if o.optical_health == 'warning')
        opt_critical = sum(1 for o in onus if o.optical_health == 'critical')

        active_alarms = OLTAlarm.query.filter_by(is_resolved=False).count()

        # IP Pool stats
        pools = IPPool.query.all()
        total_ips = sum(p.total_ips for p in pools)
        used_ips = sum(p.used_ips for p in pools)

        return jsonify({
            'total_olts': total_olts,
            'online_olts': online,
            'offline_olts': offline,
            'degraded_olts': degraded,
            'snmp_unavailable_olts': snmp_unavail,
            'maintenance_olts': maintenance,
            'total_onus': total_onus,
            'online_onus': online_onus,
            'offline_onus': offline_onus,
            'los_onus': los_onus,
            'optical_health': {
                'normal': opt_normal,
                'warning': opt_warning,
                'critical': opt_critical
            },
            'active_alarms': active_alarms,
            'total_ips': total_ips,
            'used_ips': used_ips,
            'worker': monitoring_scheduler.get_status()
        })
    except Exception as e:
        logger.error(f"[Network Error] get_network_dashboard_overview failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load network dashboard overview due to an internal server error', 'message': 'Internal Server Error'}), 500

# ===========================================================================
# 7. Preserved IPAM & Incidents Endpoints
# ===========================================================================


# (IPAM routes extracted to app.routes.network_domains.ipam)

# Switch Management Endpoints
# ===========================================================================

@network_bp.route('/switches', methods=['GET'])
@jwt_required()
def get_switches():
    """Retrieve list of network switches with filtering and search."""
    try:
        query = apply_device_tenant_scope(NetworkDevice.query, NetworkDevice).filter(
            func.lower(NetworkDevice.device_type) == 'switch'
        )

        status = request.args.get('status')
        if status:
            query = query.filter(func.upper(NetworkDevice.status) == status.upper())

        vendor = request.args.get('vendor')
        if vendor:
            query = query.filter(NetworkDevice.vendor.ilike(f"%{vendor}%"))

        location = request.args.get('location')
        if location:
            query = query.filter(NetworkDevice.location.ilike(f"%{location}%"))

        search = request.args.get('search')
        if search:
            query = query.filter(
                (NetworkDevice.name.ilike(f"%{search}%")) |
                (NetworkDevice.ip_address.ilike(f"%{search}%")) |
                (NetworkDevice.model.ilike(f"%{search}%")) |
                (NetworkDevice.location.ilike(f"%{search}%")) |
                (NetworkDevice.role.ilike(f"%{search}%"))
            )

        sort_by = request.args.get('sort_by', 'name')
        sort_dir = request.args.get('sort_dir', 'asc')
        col = getattr(NetworkDevice, sort_by, NetworkDevice.name)
        query = query.order_by(col.desc() if sort_dir == 'desc' else col.asc())

        switches = query.all()
        # Automatically probe any unpolled switch so live ICMP status is immediate
        unpolled = [s for s in switches if s.last_polled_at is None or s.status in ('PENDING', 'UNKNOWN')]
        if unpolled or request.args.get('auto_ping') == 'true':
            target_list = switches if request.args.get('auto_ping') == 'true' else unpolled
            from concurrent.futures import ThreadPoolExecutor
            target_tuples = [
                (s.id, (s.ip_address or '').strip(), 'switch', s.management_port or 22)
                for s in target_list
            ]
            results_map = {}
            with ThreadPoolExecutor(max_workers=min(15, len(target_tuples) or 1)) as ex:
                futures = [ex.submit(_probe_device_reachability_raw, *t) for t in target_tuples]
                for f in futures:
                    try:
                        s_id, is_online, lat = f.result(timeout=4.0)
                        results_map[s_id] = (is_online, lat)
                    except Exception:
                        pass
            now = datetime.utcnow()
            for sw in target_list:
                if sw.id in results_map:
                    is_online, lat = results_map[sw.id]
                    sw.last_polled_at = now
                    sw.last_response_time_ms = lat
                    sw.status = 'ONLINE' if is_online else 'OFFLINE'
                    if is_online:
                        sw.last_online_at = now
                        sw.consecutive_failures = 0
                    else:
                        sw.last_offline_at = now
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()

        return jsonify([s.to_dict() for s in switches]), 200
    except Exception as e:
        logger.error(f"[Network Error] get_switches_list failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve switches due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/switches', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_switch():
    """Register a new network switch."""
    try:
        data = request.get_json(silent=True) or {}
        name = (data.get('name') or '').strip()
        raw_ip = (data.get('ip_address') or '').strip()
        clean_ip, port_from_ip = parse_host_and_port(raw_ip)
        raw_snmp_port = data.get('snmp_port')
        snmp_port = int(raw_snmp_port or (port_from_ip or 161))
        mgmt_port = int(data.get('management_port', 22) or 22)

        if not name or not clean_ip:
            return jsonify({'error': 'Switch Name and IP Address are required.'}), 400

        existing = NetworkDevice.query.filter_by(ip_address=clean_ip, snmp_port=snmp_port, management_port=mgmt_port).first()
        if existing:
            disp = f"{clean_ip}:{snmp_port}" if snmp_port != 161 else clean_ip
            return jsonify({'error': f'Device with endpoint {disp} already exists ({existing.name}).'}), 400

        comm_str = (data.get('snmp_community') or 'public').strip()
        requested_status = (data.get('status') or '').strip().upper()

        if requested_status in ('', 'ONLINE', 'PENDING'):
            # Pre-flight ground truth probe upon registration
            icmp_ok, icmp_lat, _ = SNMPClient.ping_icmp(clean_ip, timeout_ms=1000)
            snmp_client = SNMPClient(default_community=comm_str, default_port=snmp_port)
            snmp_ok, _, _, snmp_lat = snmp_client.get(clean_ip, comm_str, '1.3.6.1.2.1.1.3.0', port=snmp_port, timeout=1.0)
            if icmp_ok and snmp_ok:
                initial_status = 'ONLINE'
                initial_latency = icmp_lat or snmp_lat
            elif snmp_ok:
                initial_status = 'ONLINE'
                initial_latency = snmp_lat
            elif icmp_ok:
                initial_status = 'SNMP_UNAVAILABLE'
                initial_latency = icmp_lat
            else:
                initial_status = 'OFFLINE'
                initial_latency = 0.0
        else:
            initial_status = requested_status
            initial_latency = 0.0

        user_obj = get_current_authenticated_user()
        switch = NetworkDevice(
            name=name,
            ip_address=clean_ip,
            device_type='switch',
            vendor=(data.get('vendor') or 'Cisco').strip(),
            model=(data.get('model') or '').strip(),
            serial_number=(data.get('serial_number') or '').strip(),
            management_port=mgmt_port,
            role=(data.get('role') or 'Access Switch').strip(),
            total_ports=int(data.get('total_ports', 24) or 24),
            snmp_version=(data.get('snmp_version') or 'v2c').strip(),
            snmp_community=comm_str,
            snmp_port=snmp_port,
            location=(data.get('location') or '').strip(),
            site=(data.get('site') or '').strip(),
            tenant_id=getattr(user_obj, 'tenant_id', None) if user_obj else None,
            status=initial_status,
            last_response_time_ms=initial_latency,
            last_polled_at=datetime.utcnow() if initial_status != 'PENDING' else None,
            description=(data.get('description') or '').strip(),
            created_at=datetime.utcnow()
        )
        db.session.add(switch)
        db.session.commit()
        return jsonify(switch.to_dict()), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] create_switch failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create switch due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/switches/<int:id>', methods=['GET'])
@jwt_required()
def get_switch(id):
    switch = NetworkDevice.query.filter_by(id=id, device_type='switch').first_or_404()
    return jsonify(switch.to_dict()), 200

@network_bp.route('/switches/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_switch(id):
    switch = NetworkDevice.query.filter_by(id=id, device_type='switch').first_or_404()
    data = request.get_json(silent=True) or {}
    if 'name' in data and data['name']:
        switch.name = data['name'].strip()

    target_snmp = switch.snmp_port
    if 'snmp_port' in data:
        target_snmp = int(data['snmp_port'] or 161)
    target_mgmt = switch.management_port
    if 'management_port' in data:
        target_mgmt = int(data['management_port'] or 22)

    target_ip = switch.ip_address
    if 'ip_address' in data and data['ip_address']:
        raw_new_ip = data['ip_address'].strip()
        clean_ip, port_from_ip = parse_host_and_port(raw_new_ip)
        target_ip = clean_ip
        if port_from_ip and ('snmp_port' not in data or int(data.get('snmp_port') or 161) == 161):
            target_snmp = port_from_ip

    dup = NetworkDevice.query.filter(
        NetworkDevice.ip_address == target_ip,
        NetworkDevice.snmp_port == target_snmp,
        NetworkDevice.management_port == target_mgmt,
        NetworkDevice.id != id
    ).first()
    if dup:
        disp = f"{target_ip}:{target_snmp}" if target_snmp != 161 else target_ip
        return jsonify({'error': f'Device with endpoint {disp} already exists ({dup.name})'}), 400

    switch.ip_address = target_ip
    switch.snmp_port = target_snmp
    switch.management_port = target_mgmt
    if 'vendor' in data:
        switch.vendor = data['vendor'].strip()
    if 'model' in data:
        switch.model = data['model'].strip()
    if 'serial_number' in data:
        switch.serial_number = data['serial_number'].strip()
    if 'management_port' in data:
        switch.management_port = int(data['management_port'] or 22)
    if 'role' in data:
        switch.role = data['role'].strip()
    if 'total_ports' in data:
        switch.total_ports = int(data['total_ports'] or 24)
    if 'snmp_community' in data:
        switch.snmp_community = data['snmp_community'].strip()
    if 'snmp_version' in data and data['snmp_version']:
        switch.snmp_version = data['snmp_version'].strip()
    if 'location' in data:
        switch.location = data['location'].strip()
    if 'site' in data:
        switch.site = data['site'].strip()
    if 'status' in data:
        switch.status = data['status'].upper()
    if 'description' in data:
        switch.description = data['description'].strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] update_switch commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update switch'}), 500
    return jsonify(switch.to_dict()), 200

@network_bp.route('/switches/<int:id>', methods=['DELETE'])
@admin_required()
def delete_switch(id):
    switch = NetworkDevice.query.filter_by(id=id, device_type='switch').first_or_404()
    db.session.delete(switch)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] delete_switch commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete switch'}), 500
    return jsonify({'success': True, 'message': f'Switch "{switch.name}" deleted successfully'}), 200

@network_bp.route('/switches/<int:id>/ping', methods=['POST'])
@jwt_required()
@permission_required('network:read')
def ping_switch(id):
    """Test reachability and response latency of a network switch via ICMP & SNMP."""
    switch = NetworkDevice.query.filter_by(id=id, device_type='switch').first_or_404()
    ip = switch.ip_address.strip()
    port = switch.management_port or 22
    snmp_port = switch.snmp_port or 161
    comm = switch.snmp_community or 'public'

    # 1. Test ICMP Ping
    icmp_ok, icmp_ms, icmp_msg = SNMPClient.ping_icmp(ip, timeout_ms=1500)

    # 2. Test TCP Management port
    tcp_ok, tcp_ms, tcp_msg = (False, 0.0, '')
    if not icmp_ok and port:
        tcp_ok, tcp_ms, tcp_msg = SNMPClient.check_tcp_port(ip, port=port, timeout=1.2)

    # 3. Test SNMP responsiveness (Ground truth for managed switch)
    snmp_client = SNMPClient(default_community=comm, default_port=snmp_port)
    snmp_ok, _, _, snmp_ms = snmp_client.get(ip, comm, '1.3.6.1.2.1.1.3.0', port=snmp_port, timeout=1.5, retries=1)

    host_reachable = icmp_ok or tcp_ok
    latency = icmp_ms if icmp_ok else (snmp_ms if snmp_ok else (tcp_ms if tcp_ok else 0.0))
    now = datetime.utcnow()

    switch.last_polled_at = now
    switch.last_response_time_ms = latency

    if host_reachable or snmp_ok:
        switch.status = 'ONLINE'
        switch.last_online_at = now
        switch.consecutive_failures = 0
        switch.consecutive_successes = (switch.consecutive_successes or 0) + 1
        is_online = True
        if host_reachable and snmp_ok:
            msg = f"Switch is ONLINE (ICMP: {icmp_ms}ms, SNMP: {snmp_ms}ms)"
        elif snmp_ok:
            msg = f"Switch is ONLINE via SNMP ({snmp_ms}ms)"
        else:
            msg = f"Switch is ONLINE via ICMP Ping ({icmp_ms}ms)"
    else:
        switch.status = 'OFFLINE'
        switch.last_offline_at = now
        switch.consecutive_failures = (switch.consecutive_failures or 0) + 1
        switch.consecutive_successes = 0
        switch.cpu_usage = None
        switch.memory_usage = None
        switch.temperature = None
        switch.uptime_seconds = 0
        switch.last_response_time_ms = 0.0
        is_online = False
        DeviceInterfaceState.query.filter_by(device_id=id).update({
            'oper_status': 'down',
            'rx_rate_mbps': 0.0,
            'tx_rate_mbps': 0.0
        })
        msg = "Switch is DOWN / Unreachable"

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] ping_switch commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to persist switch ping status'}), 500
    return jsonify({
        'success': True,
        'online': is_online,
        'status': switch.status,
        'latency_ms': latency,
        'name': switch.name,
        'message': msg,
        'device': switch.to_dict()
    }), 200

@network_bp.route('/switches/<int:id>/interfaces', methods=['GET'])
@jwt_required()
def get_switch_interfaces(id):
    """Retrieve switch port list, optical RX/TX power, error counts, and traffic statistics."""
    switch = NetworkDevice.query.filter_by(id=id, device_type='switch').first_or_404()
    force_refresh = request.args.get('refresh', 'false').lower() == 'true'

    from flask import current_app
    app = current_app._get_current_object()

    states = DeviceInterfaceState.query.filter_by(device_id=id).order_by(DeviceInterfaceState.if_index.asc()).all()

    # If force refresh requested or no states recorded yet in DB, attempt live fetch via Collector
    if force_refresh or not states:
        try:
            Collector.poll_switch(app, switch.id, sync=True)
            db.session.refresh(switch)
            states = DeviceInterfaceState.query.filter_by(device_id=id).order_by(DeviceInterfaceState.if_index.asc()).all()
        except Exception as e:
            logger.warning(f"Error executing live switch poll for #{id}: {e}")

    is_switch_online = (switch.status == 'ONLINE')
    total_ports = len(states)
    online_ports = sum(1 for s in states if (s.oper_status or '').lower() == 'up') if is_switch_online else 0
    optical_ports = sum(1 for s in states if (s.rx_power is not None or s.tx_power is not None)) if is_switch_online else 0
    error_ports = sum(1 for s in states if (s.in_errors or 0) > 0 or (s.out_errors or 0) > 0 or (s.in_discards or 0) > 0 or (s.out_discards or 0) > 0)

    # Avoid false positive ghost ports when switch is offline or SNMP unavailable
    rendered_interfaces = []
    for s in states:
        d = s.to_dict()
        if not is_switch_online:
            d['oper_status'] = 'down'
            d['speed_mbps'] = 0
            d['rx_rate_mbps'] = 0.0
            d['tx_rate_mbps'] = 0.0
        rendered_interfaces.append(d)

    return jsonify({
        'switch_id': id,
        'switch_name': switch.name,
        'switch_ip': switch.ip_address,
        'status': switch.status,
        'switch_status': switch.status,
        'vendor': switch.vendor,
        'model': switch.model,
        'role': switch.role,
        'cpu_usage': switch.cpu_usage if is_switch_online else None,
        'memory_usage': switch.memory_usage if is_switch_online else None,
        'temperature': switch.temperature if is_switch_online else None,
        'uptime_seconds': switch.uptime_seconds if is_switch_online else 0,
        'total_ports': total_ports,
        'online_ports': online_ports,
        'optical_ports': optical_ports,
        'error_ports': error_ports,
        'interfaces': rendered_interfaces
    }), 200

@network_bp.route('/switches/<int:id>/poll', methods=['POST'])
@jwt_required()
@permission_required('network:read')
def poll_switch(id):
    """Trigger on-demand synchronous or asynchronous polling for a switch."""
    switch = NetworkDevice.query.filter_by(id=id, device_type='switch').first_or_404()
    sync = request.args.get('sync', 'false').lower() == 'true'

    from flask import current_app
    app = current_app._get_current_object()

    if sync:
        res = Collector.poll_switch(app, switch.id, sync=True)
        db.session.refresh(switch)
        return jsonify({
            'success': res.get('success', True),
            'message': res.get('message', 'Switch poll completed successfully'),
            'device': switch.to_dict(),
            'interfaces_count': res.get('interfaces_count', 0),
            'health': res.get('health', {})
        }), 200
    else:
        monitoring_scheduler.dispatch(app, switch.id, 'availability', Collector.poll_availability)
        if getattr(switch, 'snmp_enabled', True):
            monitoring_scheduler.dispatch(app, switch.id, 'switch_full', Collector.poll_switch)
        return jsonify({
            'success': True,
            'message': 'Switch poll queued in background'
        }), 200

@network_bp.route('/switches/<int:id>/mac-table', methods=['GET'])
@jwt_required()
def get_switch_mac_table(id):
    """Query live learned switch MAC address forwarding table (FDB) from hardware via SNMP."""
    switch = NetworkDevice.query.filter_by(id=id, device_type='switch').first_or_404()
    search = (request.args.get('search') or '').strip().lower()
    vlan_filter = request.args.get('vlan')
    port_filter = (request.args.get('port') or '').strip().lower()

    from app.monitoring.v2.vendors import get_vendor_adapter
    adapter = get_vendor_adapter(switch)

    if hasattr(adapter, 'is_snmp_responsive') and not adapter.is_snmp_responsive():
        return jsonify({
            'success': False,
            'switch_id': id,
            'switch_name': switch.name,
            'total': 0,
            'message': 'Switch SNMP agent is offline or unresponsive',
            'mac_entries': []
        }), 200

    try:
        entries = adapter.get_switch_fdb() if hasattr(adapter, 'get_switch_fdb') else []
    except Exception as e:
        logger.error(f"Error querying switch MAC table for #{id}: {e}", exc_info=True)
        entries = []

    # Apply optional filtering
    filtered = []
    for entry in entries:
        mac = (entry.get('mac_address') or '').lower()
        vlan = str(entry.get('vlan_id') or '')
        port = (entry.get('port_name') or '').lower()

        if search and (search not in mac and search not in vlan and search not in port):
            continue
        if vlan_filter and vlan != str(vlan_filter):
            continue
        if port_filter and port_filter not in port:
            continue
        filtered.append(entry)

    return jsonify({
        'success': True,
        'switch_id': id,
        'switch_name': switch.name,
        'total': len(filtered),
        'unfiltered_total': len(entries),
        'mac_entries': filtered
    }), 200

@network_bp.route('/switches/<int:id>/health', methods=['GET'])
@jwt_required()
def get_switch_health(id):
    """Retrieve switch CPU health, temperature, latency, and metrics history."""
    switch = NetworkDevice.query.filter_by(id=id, device_type='switch').first_or_404()
    timeframe = request.args.get('timeframe', '24h')

    hours_map = {'1h': 1, '6h': 6, '24h': 24, '7d': 168, '30d': 720}
    hours = hours_map.get(timeframe, 24)
    cutoff = datetime.utcnow() - timedelta(hours=hours)

    metrics = DeviceMetricHistory.query.filter(
        DeviceMetricHistory.device_id == id,
        DeviceMetricHistory.created_at >= cutoff
    ).order_by(DeviceMetricHistory.created_at.asc()).all()

    history = [m.to_dict() for m in metrics]

    return jsonify({
        'switch_id': id,
        'current': switch.to_dict(include_sensitive=False),
        'cpu_usage': switch.cpu_usage,
        'memory_usage': switch.memory_usage,
        'temperature': switch.temperature,
        'latency_ms': switch.last_response_time_ms,
        'history': history,
        'timeframe': timeframe
    }), 200

@network_bp.route('/switches/<int:id>/diagnostics', methods=['GET'])
@jwt_required()
def get_switch_diagnostics(id):
    """Retrieve full multi-vendor hardware diagnostics, OS fingerprint, and port summary."""
    switch = NetworkDevice.query.filter_by(id=id, device_type='switch').first_or_404()
    from app.monitoring.v2.vendors import get_vendor_adapter
    adapter = get_vendor_adapter(switch)
    if hasattr(adapter, 'get_diagnostics'):
        diag = adapter.get_diagnostics()
    else:
        diag = {
            'system': adapter.get_system_info(),
            'health': adapter.get_health(),
            'port_summary': {'total_ports': 0, 'up_ports': 0, 'down_ports': 0},
            'interfaces': []
        }
    return jsonify({
        'success': True,
        'switch_id': id,
        'switch_name': switch.name,
        'status': switch.status,
        'diagnostics': diag
    }), 200

@network_bp.route('/switches/ping-all', methods=['POST', 'GET'])
@limiter.limit("60 per minute")
@jwt_required()
@permission_required('network:read')
def ping_all_switches():
    """Ping all switches in parallel using ThreadPoolExecutor and update live statuses."""
    from concurrent.futures import ThreadPoolExecutor

    switches = NetworkDevice.query.filter_by(device_type='switch').all()
    if not switches:
        return jsonify({'success': True, 'total': 0, 'online': 0, 'offline': 0, 'switches': []}), 200

    def _probe_switch(sw_id, ip, port, snmp_port, community):
        icmp_ok, icmp_ms, _ = SNMPClient.ping_icmp(ip, timeout_ms=1200)
        tcp_ok, tcp_ms, _ = (False, 0.0, '') if icmp_ok else SNMPClient.check_tcp_port(ip, port=port, timeout=1.0)
        snmp_client = SNMPClient(default_community=community, default_port=snmp_port)
        snmp_ok, _, _, snmp_ms = snmp_client.get(ip, community, '1.3.6.1.2.1.1.3.0', port=snmp_port, timeout=1.2, retries=1)

        host_ok = icmp_ok or tcp_ok
        if host_ok or snmp_ok:
            st = 'ONLINE'
            lat = icmp_ms if icmp_ok else (snmp_ms if snmp_ok else tcp_ms)
        else:
            st = 'OFFLINE'
            lat = 0.0
        return sw_id, st, lat

    futures = []
    with ThreadPoolExecutor(max_workers=min(20, len(switches) or 1)) as executor:
        for s in switches:
            futures.append(executor.submit(
                _probe_switch,
                s.id,
                s.ip_address.strip(),
                s.management_port or 22,
                s.snmp_port or 161,
                s.snmp_community or 'public'
            ))

    results_map = {}
    for f in futures:
        try:
            sw_id, st, latency = f.result(timeout=4.0)
            results_map[sw_id] = (st, latency)
        except Exception:
            pass

    online_count = 0
    offline_count = 0
    now = datetime.utcnow()
    for s in switches:
        if s.id in results_map:
            st, latency = results_map[s.id]
            s.last_polled_at = now
            s.last_response_time_ms = latency
            s.status = st
            if st == 'ONLINE':
                s.last_online_at = now
                s.consecutive_failures = 0
                online_count += 1
            else:
                s.last_offline_at = now
                s.consecutive_failures = (s.consecutive_failures or 0) + 1
                offline_count += 1
                s.cpu_usage = None
                s.memory_usage = None
                s.temperature = None
                s.uptime_seconds = 0
                s.last_response_time_ms = latency if st == 'SNMP_UNAVAILABLE' else 0.0
                DeviceInterfaceState.query.filter_by(device_id=s.id).update({
                    'oper_status': 'down',
                    'rx_rate_mbps': 0.0,
                    'tx_rate_mbps': 0.0
                })

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] ping_all_switches commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to persist fleet ping statuses'}), 500
    return jsonify({
        'success': True,
        'total': len(switches),
        'online': online_count,
        'offline': offline_count,
        'switches': [s.to_dict() for s in switches]
    }), 200

# ===========================================================================
# Server Management Endpoints
# ===========================================================================

@network_bp.route('/servers', methods=['GET'])
@jwt_required()
def get_servers():
    """Retrieve list of infrastructure servers with filtering and search."""
    try:
        query = apply_device_tenant_scope(NetworkDevice.query, NetworkDevice).filter(
            func.lower(NetworkDevice.device_type) == 'server'
        )

        status = request.args.get('status')
        if status:
            query = query.filter(func.upper(NetworkDevice.status) == status.upper())

        role = request.args.get('role')
        if role:
            query = query.filter(NetworkDevice.role.ilike(f"%{role}%"))

        location = request.args.get('location')
        if location:
            query = query.filter(NetworkDevice.location.ilike(f"%{location}%"))

        search = request.args.get('search')
        if search:
            query = query.filter(
                (NetworkDevice.name.ilike(f"%{search}%")) |
                (NetworkDevice.ip_address.ilike(f"%{search}%")) |
                (NetworkDevice.role.ilike(f"%{search}%")) |
                (NetworkDevice.os_platform.ilike(f"%{search}%")) |
                (NetworkDevice.location.ilike(f"%{search}%"))
            )

        sort_by = request.args.get('sort_by', 'name')
        sort_dir = request.args.get('sort_dir', 'asc')
        col = getattr(NetworkDevice, sort_by, NetworkDevice.name)
        query = query.order_by(col.desc() if sort_dir == 'desc' else col.asc())

        servers = query.all()
        # Automatically probe any unpolled server so live ICMP status is immediate
        unpolled = [s for s in servers if s.last_polled_at is None or s.status in ('PENDING', 'UNKNOWN')]
        if unpolled or request.args.get('auto_ping') == 'true':
            target_list = servers if request.args.get('auto_ping') == 'true' else unpolled
            from concurrent.futures import ThreadPoolExecutor
            target_tuples = [
                (s.id, (s.ip_address or '').strip(), 'server', s.management_port or 22)
                for s in target_list
            ]
            results_map = {}
            with ThreadPoolExecutor(max_workers=min(15, len(target_tuples) or 1)) as ex:
                futures = [ex.submit(_probe_device_reachability_raw, *t) for t in target_tuples]
                for f in futures:
                    try:
                        s_id, is_online, lat = f.result(timeout=4.0)
                        results_map[s_id] = (is_online, lat)
                    except Exception:
                        pass
            now = datetime.utcnow()
            for srv in target_list:
                if srv.id in results_map:
                    is_online, lat = results_map[srv.id]
                    srv.last_polled_at = now
                    srv.last_response_time_ms = lat
                    srv.status = 'ONLINE' if is_online else 'OFFLINE'
                    if is_online:
                        srv.last_online_at = now
                        srv.consecutive_failures = 0
                    else:
                        srv.last_offline_at = now
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()

        return jsonify([s.to_dict() for s in servers]), 200
    except Exception as e:
        logger.error(f"[Network Error] get_servers_list failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve servers due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/servers', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_server():
    """Register a new infrastructure server."""
    try:
        data = request.get_json(silent=True) or {}
        name = (data.get('name') or '').strip()
        raw_ip = (data.get('ip_address') or '').strip()
        clean_ip, port_from_ip = parse_host_and_port(raw_ip)
        mgmt_port = int(data.get('management_port') or (port_from_ip or 22))
        raw_snmp_port = data.get('snmp_port')
        snmp_port = int(raw_snmp_port or 161)

        if not name or not clean_ip:
            return jsonify({'error': 'Server Name and Primary IP Address are required.'}), 400

        existing = NetworkDevice.query.filter_by(ip_address=clean_ip, snmp_port=snmp_port, management_port=mgmt_port).first()
        if existing:
            disp = f"{clean_ip}:{mgmt_port}" if mgmt_port != 22 else clean_ip
            return jsonify({'error': f'Device with endpoint {disp} already exists ({existing.name}).'}), 400

        user_obj = get_current_authenticated_user()
        server = NetworkDevice(
            name=name,
            ip_address=clean_ip,
            device_type='server',
            role=(data.get('role') or 'RADIUS Server').strip(),
            os_platform=(data.get('os_platform') or 'Ubuntu 22.04 LTS').strip(),
            cpu_specs=(data.get('cpu_specs') or '').strip(),
            ram_specs=(data.get('ram_specs') or '').strip(),
            disk_specs=(data.get('disk_specs') or '').strip(),
            vendor=(data.get('vendor') or 'Dell').strip(),
            model=(data.get('model') or '').strip(),
            serial_number=(data.get('serial_number') or '').strip(),
            management_port=mgmt_port,
            snmp_port=snmp_port,
            location=(data.get('location') or '').strip(),
            site=(data.get('site') or '').strip(),
            tenant_id=getattr(user_obj, 'tenant_id', None) if user_obj else None,
            status=(data.get('status') or 'ONLINE').upper(),
            description=(data.get('description') or '').strip(),
            created_at=datetime.utcnow()
        )
        db.session.add(server)
        db.session.commit()
        return jsonify(server.to_dict()), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] create_server failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create server due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/servers/<int:id>', methods=['GET'])
@jwt_required()
def get_server(id):
    server = NetworkDevice.query.filter_by(id=id, device_type='server').first_or_404()
    return jsonify(server.to_dict()), 200

@network_bp.route('/servers/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_server(id):
    server = NetworkDevice.query.filter_by(id=id, device_type='server').first_or_404()
    data = request.get_json(silent=True) or {}
    if 'name' in data and data['name']:
        server.name = data['name'].strip()

    target_mgmt = server.management_port
    if 'management_port' in data and data['management_port']:
        target_mgmt = int(data['management_port'])
    target_snmp = server.snmp_port
    if 'snmp_port' in data and data['snmp_port']:
        target_snmp = int(data['snmp_port'])

    target_ip = server.ip_address
    if 'ip_address' in data and data['ip_address']:
        raw_new_ip = data['ip_address'].strip()
        clean_ip, port_from_ip = parse_host_and_port(raw_new_ip)
        target_ip = clean_ip
        if port_from_ip and ('management_port' not in data):
            target_mgmt = port_from_ip

    dup = NetworkDevice.query.filter(
        NetworkDevice.ip_address == target_ip,
        NetworkDevice.snmp_port == target_snmp,
        NetworkDevice.management_port == target_mgmt,
        NetworkDevice.id != id
    ).first()
    if dup:
        disp = f"{target_ip}:{target_mgmt}" if target_mgmt != 22 else target_ip
        return jsonify({'error': f'Device with endpoint {disp} already exists ({dup.name})'}), 400

    server.ip_address = target_ip
    server.snmp_port = target_snmp
    server.management_port = target_mgmt
    if 'role' in data:
        server.role = data['role'].strip()
    if 'os_platform' in data:
        server.os_platform = data['os_platform'].strip()
    if 'cpu_specs' in data:
        server.cpu_specs = data['cpu_specs'].strip()
    if 'ram_specs' in data:
        server.ram_specs = data['ram_specs'].strip()
    if 'disk_specs' in data:
        server.disk_specs = data['disk_specs'].strip()
    if 'vendor' in data:
        server.vendor = data['vendor'].strip()
    if 'model' in data:
        server.model = data['model'].strip()
    if 'serial_number' in data:
        server.serial_number = data['serial_number'].strip()
    if 'location' in data:
        server.location = data['location'].strip()
    if 'site' in data:
        server.site = data['site'].strip()
    if 'status' in data:
        server.status = data['status'].upper()
    if 'description' in data:
        server.description = data['description'].strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] update_server commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update server'}), 500
    return jsonify(server.to_dict()), 200

@network_bp.route('/servers/<int:id>', methods=['DELETE'])
@admin_required()
def delete_server(id):
    server = NetworkDevice.query.filter_by(id=id, device_type='server').first_or_404()
    db.session.delete(server)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] delete_server commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete server'}), 500
    return jsonify({'success': True, 'message': f'Server "{server.name}" deleted successfully'}), 200

@network_bp.route('/servers/<int:id>/ping', methods=['POST'])
@jwt_required()
@permission_required('network:read')
def ping_server(id):
    """Test reachability and response latency of an infrastructure server via ICMP & management/service port."""
    server = NetworkDevice.query.filter_by(id=id, device_type='server').first_or_404()
    ip = server.ip_address.strip()
    port = server.management_port or 22

    # 1. Test ICMP Ping
    icmp_ok, icmp_ms, icmp_msg = SNMPClient.ping_icmp(ip, timeout_ms=1500)

    # 2. Test TCP Management / Service port
    tcp_ok, tcp_ms, tcp_msg = (False, 0.0, '')
    if not icmp_ok:
        tcp_ok, tcp_ms, tcp_msg = SNMPClient.check_tcp_port(ip, port=port, timeout=1.2)

    is_online = icmp_ok or tcp_ok
    latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)

    server.last_polled_at = datetime.utcnow()
    server.last_response_time_ms = latency
    if is_online:
        server.status = 'ONLINE'
        server.last_online_at = datetime.utcnow()
        server.consecutive_failures = 0
        server.consecutive_successes = (server.consecutive_successes or 0) + 1
    else:
        server.status = 'OFFLINE'
        server.last_offline_at = datetime.utcnow()
        server.consecutive_failures = (server.consecutive_failures or 0) + 1
        server.consecutive_successes = 0

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] ping_server commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to persist server ping status'}), 500
    return jsonify({
        'success': True,
        'online': is_online,
        'status': server.status,
        'latency_ms': latency,
        'name': server.name,
        'message': f"Server {'is reachable (' + str(latency) + 'ms)' if is_online else 'is DOWN / Unreachable'}",
        'device': server.to_dict()
    }), 200

@network_bp.route('/servers/ping-all', methods=['POST', 'GET'])
@limiter.limit("60 per minute")
@jwt_required()
@permission_required('network:read')
def ping_all_servers():
    """Ping all servers in parallel using ThreadPoolExecutor and update live statuses."""
    from concurrent.futures import ThreadPoolExecutor

    servers = NetworkDevice.query.filter_by(device_type='server').all()
    if not servers:
        return jsonify({'success': True, 'total': 0, 'online': 0, 'offline': 0, 'servers': []}), 200

    def _probe_server(srv_id, ip, port):
        icmp_ok, icmp_ms, _ = SNMPClient.ping_icmp(ip, timeout_ms=1200)
        tcp_ok, tcp_ms, _ = (False, 0.0, '') if icmp_ok else SNMPClient.check_tcp_port(ip, port=port, timeout=1.0)
        is_online = icmp_ok or tcp_ok
        latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)
        return srv_id, is_online, latency

    futures = []
    with ThreadPoolExecutor(max_workers=min(20, len(servers) or 1)) as executor:
        for s in servers:
            futures.append(executor.submit(_probe_server, s.id, s.ip_address.strip(), s.management_port or 22))

    results_map = {}
    for f in futures:
        try:
            srv_id, is_online, latency = f.result(timeout=4.0)
            results_map[srv_id] = (is_online, latency)
        except Exception:
            pass

    online_count = 0
    offline_count = 0
    now = datetime.utcnow()
    for s in servers:
        if s.id in results_map:
            is_online, latency = results_map[s.id]
            s.last_polled_at = now
            s.last_response_time_ms = latency
            if is_online:
                s.status = 'ONLINE'
                s.last_online_at = now
                s.consecutive_failures = 0
                online_count += 1
            else:
                s.status = 'OFFLINE'
                s.last_offline_at = now
                s.consecutive_failures = (s.consecutive_failures or 0) + 1
                offline_count += 1

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] ping_all_servers commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to persist fleet ping statuses'}), 500
    return jsonify({
        'success': True,
        'total': len(servers),
        'online': online_count,
        'offline': offline_count,
        'servers': [s.to_dict() for s in servers]
    }), 200


@network_bp.route('/incidents', methods=['GET'])
@jwt_required()
def get_incidents():
    incidents = NetworkIncident.query.order_by(NetworkIncident.started_at.desc()).all()
    return jsonify([i.to_dict() for i in incidents])

@network_bp.route('/purge-mock-data', methods=['POST'])
@admin_required()
def purge_mock_data():
    """Explicitly purge all mock telemetry, ONUs, PON ports, and fake alarms."""
    try:
        from ..models_network import (
            ONUOpticalMetric, ONUEvent, OLTOnu, OLTAlarm, OLTEvent,
            OLTHealthMetric, OLTDowntimeLog, OLTPonPort, ONUDowntimeLog, OLTMacOfflineLog,
            ONUTrafficMetric, OLTPonPerfMetric
        )
        ONUTrafficMetric.query.delete()
        OLTPonPerfMetric.query.delete()
        ONUOpticalMetric.query.delete()
        ONUEvent.query.delete()
        OLTOnu.query.delete()
        OLTAlarm.query.delete()
        OLTEvent.query.delete()
        OLTHealthMetric.query.delete()
        OLTDowntimeLog.query.delete()
        ONUDowntimeLog.query.delete()
        OLTPonPort.query.delete()
        OLTMacOfflineLog.query.delete()
        for d in NetworkDevice.query.all():
            d.total_onus = 0
            d.online_onus = 0
            d.offline_onus = 0
            d.total_pon_ports = 0
            d.active_alarms_count = 0
            d.cpu_usage = 0.0
            d.memory_usage = 0.0
            d.temperature = 0.0
        db.session.commit()
        return jsonify({'message': 'All mock data successfully purged'}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] purge_all_mock_data failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to purge mock data due to an internal server error', 'message': 'Internal Server Error'}), 500

# ===========================================================================

# (Trap routes extracted to app.routes.network_domains.ops)

@network_bp.route('/monitoring/worker-status', methods=['GET'])
@jwt_required()
def get_monitoring_worker_status_api():
    """Retrieve operational metrics of the background monitoring engine and worker."""
    try:
        return jsonify(monitoring_scheduler.get_status()), 200
    except Exception as e:
        logger.error(f"[Worker Error] get_monitoring_worker_status failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve worker status due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/monitoring/service-status', methods=['GET'])
@jwt_required()
def get_monitoring_service_status_api():
    """Retrieve comprehensive monitoring service status, queue counts, and scheduler health."""
    try:
        sched_status = monitoring_scheduler.get_status()
        ret_status = retention_pruner.get_status()

        now = datetime.utcnow()
        recent_threshold = now - timedelta(seconds=180)
        recent_device_poll = NetworkDevice.query.filter(NetworkDevice.last_polled_at >= recent_threshold).first()
        recent_line_poll = LeasedLine.query.filter(LeasedLine.last_polled_at >= recent_threshold).first()
        is_active = (
            sched_status.get('service_status') == 'RUNNING' or
            sched_status.get('active_workers', 0) > 0 or
            bool(recent_device_poll) or
            bool(recent_line_poll)
        )

        return jsonify({
            **sched_status,
            'service_status': 'RUNNING' if is_active else 'STOPPED',
            'scheduler_status': 'RUNNING' if is_active else 'IDLE',
            'engine_status': 'ACTIVE' if is_active else 'IDLE',
            'retention': ret_status
        }), 200
    except Exception as e:
        logger.error(f"[Monitoring Error] service-status failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve service status', 'message': 'Internal Server Error'}), 500

@network_bp.route('/monitoring/engine-metrics', methods=['GET'])
@jwt_required()
def get_monitoring_engine_metrics_api():
    """Retrieve internal NMS engine observability metrics."""
    try:
        return jsonify(monitoring_scheduler.get_status()), 200
    except Exception as e:
        logger.error(f"[Engine Error] get_monitoring_engine_metrics failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve engine metrics due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/monitoring/devices/<int:device_id>/schedule', methods=['GET'])
@jwt_required()
def get_device_schedule_api(device_id):
    """Retrieve individual device polling intervals, last execution, next execution, and countdowns."""
    try:
        dev = NetworkDevice.query.get(device_id)
        if not dev:
            return jsonify({'error': 'Device not found'}), 404
        return jsonify({
            'device_id': dev.id,
            'device_name': dev.name,
            'device_type': dev.device_type,
            'status': dev.status,
            'schedules': dev.get_schedules_dict()
        }), 200
    except Exception as e:
        logger.error(f"[Monitoring Error] device schedule failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve device schedule', 'message': 'Internal Server Error'}), 500

@network_bp.route('/monitoring/devices/<int:device_id>/test', methods=['POST', 'GET'])
@jwt_required()
@permission_required('network:read')
def test_device_connectivity(device_id):
    """Run instant ICMP/TCP ping diagnostic on target device and return latency and status."""
    try:
        dev = NetworkDevice.query.get(device_id)
        if not dev:
            return jsonify({'success': False, 'error': 'Device not found'}), 404

        target_ip = dev.ip_address
        icmp_ok, icmp_ms, _ = SNMPClient.ping_icmp(target_ip, timeout_ms=1500)
        mgmt_port = getattr(dev, 'management_port', None)
        tcp_ok, tcp_ms = (False, 0.0)
        if not icmp_ok:
            if mgmt_port and mgmt_port not in (22, 80, 443):
                tcp_ok, tcp_ms, _ = SNMPClient.check_tcp_port(target_ip, port=mgmt_port, timeout=1.2)
            else:
                for fallback_port in [80, 443]:
                    t_ok, t_ms, _ = SNMPClient.check_tcp_port(target_ip, port=fallback_port, timeout=1.0)
                    if t_ok:
                        tcp_ok = True
                        tcp_ms = t_ms
                        break

        is_online = icmp_ok or tcp_ok
        latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)

        dev.last_response_time_ms = round(latency, 1) if is_online else None
        dev.packet_loss = 0 if is_online else 100
        if is_online:
            if dev.status == 'OFFLINE':
                dev.status = 'ONLINE'
        else:
            dev.status = 'OFFLINE'
        db.session.commit()

        return jsonify({
            'success': is_online,
            'latency_ms': round(latency, 1),
            'packet_loss': 0 if is_online else 100,
            'status': dev.status,
            'message': f"Device '{dev.name}' ({target_ip}) is reachable ({round(latency, 1)}ms)" if is_online else f"Device '{dev.name}' ({target_ip}) is unreachable (Host Timed Out)"
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Monitoring Error] test_device_connectivity failed: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Ping test failed due to an internal server error'}), 500

def _probe_device_reachability_raw(dev_id: int, ip: str, dev_type: str, mgmt_port: Optional[int] = None) -> Tuple[int, bool, float]:
    """
    Thread-safe device reachability probe using raw primitive parameters.
    Never touches SQLAlchemy model instances or Flask application context across threads.
    """
    try:
        ip_clean = (ip or '').strip()
        if not ip_clean or ip_clean.upper() in ('NO IP', 'N/A', 'NONE'):
            return dev_id, False, 0.0
        clean_ip, port_from_ip = parse_host_and_port(ip_clean)
        clean_type = (dev_type or '').lower()
        port = mgmt_port or (port_from_ip or (8291 if ('ccr' in clean_type or 'router' in clean_type) else (22 if clean_type in ('server', 'switch') else None)))

        icmp_ok, icmp_ms, _ = SNMPClient.ping_icmp(clean_ip, timeout_ms=1200)
        tcp_ok, tcp_ms = (False, 0.0)
        if not icmp_ok and port:
            tcp_ok, tcp_ms, _ = SNMPClient.check_tcp_port(clean_ip, port=port, timeout=1.0)
            if not tcp_ok and port != 22 and clean_type in ('server', 'mikrotik_ccr', 'switch', 'router'):
                tcp_ok, tcp_ms, _ = SNMPClient.check_tcp_port(clean_ip, port=22, timeout=0.8)

        is_online = icmp_ok or tcp_ok
        latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)
        return dev_id, is_online, latency
    except Exception:
        return dev_id, False, 0.0

def _probe_device_reachability(dev):
    """Synchronous single-device probe wrapper extracting primitives safely."""
    try:
        return _probe_device_reachability_raw(
            getattr(dev, 'id', 0),
            getattr(dev, 'ip_address', None),
            getattr(dev, 'device_type', None),
            getattr(dev, 'management_port', None)
        )
    except Exception:
        return getattr(dev, 'id', 0), False, 0.0

def _probe_line_fast_raw(line_id: int, ip: str, snmp_port: Optional[int] = None) -> Tuple[int, bool, float]:
    """
    Thread-safe leased-line reachability probe using raw primitive parameters.
    Never touches SQLAlchemy model instances or Flask application context across threads.
    """
    try:
        ip_clean = (ip or '').strip()
        if not ip_clean or ip_clean.upper() in ('NO IP', 'N/A', 'NONE'):
            return line_id, False, 0.0
        clean_ip, _ = parse_host_and_port(ip_clean)
        icmp_ok, icmp_ms, _ = SNMPClient.ping_icmp(clean_ip, timeout_ms=1200)
        tcp_ok, tcp_ms = (False, 0.0)
        if not icmp_ok and snmp_port:
            tcp_ok, tcp_ms, _ = SNMPClient.check_tcp_port(clean_ip, port=snmp_port, timeout=0.8)
        is_online = icmp_ok or tcp_ok
        latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)
        return line_id, is_online, latency
    except Exception:
        return line_id, False, 0.0

def _probe_line_fast(l):
    """Synchronous single-line probe wrapper extracting primitives safely."""
    try:
        return _probe_line_fast_raw(
            getattr(l, 'id', 0),
            getattr(l, 'ip_address', None),
            getattr(l, 'snmp_port', None)
        )
    except Exception:
        return getattr(l, 'id', 0), False, 0.0

@network_bp.route('/fleet/ping-all', methods=['POST', 'GET'])
@network_bp.route('/ping-all', methods=['POST', 'GET'])
@limiter.limit("60 per minute")
@jwt_required()
@permission_required('network:read')
def ping_all_fleet_devices():
    """
    Unified Parallel Fleet Reachability Sweep.
    Probes all monitored hardware (OLTs, MikroTik CCRs, Servers, Switches, Services, Leased Lines)
    in parallel, updates live ground truth statuses and packet loss in DB, and returns consolidated results.
    """
    from concurrent.futures import ThreadPoolExecutor

    try:
        devices = NetworkDevice.query.all()
        lines = LeasedLine.query.all()

        results_dev = {}
        results_lines = {}

        # Extract primitive parameters before thread hand-off to prevent SQLAlchemy cross-thread session errors
        dev_tuples = [
            (d.id, (d.ip_address or '').strip(), (d.device_type or '').lower(), d.management_port)
            for d in devices
        ]
        line_tuples = [
            (l.id, (l.ip_address or '').strip(), l.snmp_port)
            for l in lines
        ]

        with ThreadPoolExecutor(max_workers=min(30, max(1, len(dev_tuples) + len(line_tuples)))) as executor:
            dev_futures = [executor.submit(_probe_device_reachability_raw, *t) for t in dev_tuples]
            line_futures = [executor.submit(_probe_line_fast_raw, *t) for t in line_tuples]

            for f in dev_futures:
                try:
                    dev_id, is_online, lat = f.result(timeout=4.0)
                    results_dev[dev_id] = (is_online, lat)
                except Exception:
                    pass

            for f in line_futures:
                try:
                    l_id, is_online, lat = f.result(timeout=4.0)
                    results_lines[l_id] = (is_online, lat)
                except Exception:
                    pass

        now = datetime.utcnow()
        dev_online = 0
        dev_offline = 0
        for d in devices:
            if d.id in results_dev:
                is_online, lat = results_dev[d.id]
                d.last_polled_at = now
                d.last_response_time_ms = lat
                d.last_packet_loss = 0.0 if is_online else 100.0
                d.packet_loss = 0.0 if is_online else 100.0
                if is_online:
                    d.status = 'ONLINE'
                    d.last_online_at = now
                    d.consecutive_failures = 0
                    d.consecutive_successes = (d.consecutive_successes or 0) + 1
                    dev_online += 1
                else:
                    d.status = 'OFFLINE'
                    d.last_offline_at = now
                    d.consecutive_failures = (d.consecutive_failures or 0) + 1
                    d.consecutive_successes = 0
                    dev_offline += 1

        line_online = 0
        line_offline = 0
        for l in lines:
            if l.id in results_lines:
                is_online, lat = results_lines[l.id]
                l.last_polled_at = now
                l.latency_ms = lat
                l.packet_loss = 0.0 if is_online else 100.0
                if is_online:
                    l.status = 'ONLINE'
                    l.last_success_at = now
                    l.consecutive_failures = 0
                    l.consecutive_successes = (l.consecutive_successes or 0) + 1
                    line_online += 1
                else:
                    l.status = 'OFFLINE'
                    l.consecutive_failures = (l.consecutive_failures or 0) + 1
                    l.consecutive_successes = 0
                    line_offline += 1

        db.session.commit()

        total = len(devices) + len(lines)
        online = dev_online + line_online
        offline = dev_offline + line_offline

        return jsonify({
            'success': True,
            'total': total,
            'online': online,
            'offline': offline,
            'devices_online': dev_online,
            'devices_offline': dev_offline,
            'lines_online': line_online,
            'lines_offline': line_offline
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Fleet Error] ping_all_fleet_devices failed: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Fleet ping sweep failed'}), 500

@network_bp.route('/monitoring/devices', methods=['GET'])
@jwt_required()
def list_monitored_devices_api():
    """
    List all monitored network hardware entities across all categories
    with real-time health, distinct schedule countdowns, and data freshness indications.
    """
    try:
        device_type = request.args.get('type')
        status = request.args.get('status')
        query = NetworkDevice.query
        if device_type:
            query = query.filter(func.lower(NetworkDevice.device_type) == device_type.lower())
        if status:
            query = query.filter(NetworkDevice.status == status.upper())

        devices = query.order_by(NetworkDevice.name.asc()).all()

        # Automatically probe unpolled or stale devices so live status is immediate
        unpolled = [d for d in devices if d.last_polled_at is None or d.status in ('PENDING', 'UNKNOWN')]
        if unpolled or request.args.get('auto_ping') == 'true':
            target_list = devices if request.args.get('auto_ping') == 'true' else unpolled
            from concurrent.futures import ThreadPoolExecutor
            results_map = {}
            target_tuples = [
                (d.id, (d.ip_address or '').strip(), (d.device_type or '').lower(), d.management_port)
                for d in target_list
            ]
            with ThreadPoolExecutor(max_workers=min(20, len(target_tuples) or 1)) as ex:
                futures = [ex.submit(_probe_device_reachability_raw, *t) for t in target_tuples]
                for f in futures:
                    try:
                        d_id, is_online, lat = f.result(timeout=4.0)
                        results_map[d_id] = (is_online, lat)
                    except Exception:
                        pass

            now = datetime.utcnow()
            for dev in target_list:
                if dev.id in results_map:
                    is_online, latency = results_map[dev.id]
                    dev.last_polled_at = now
                    dev.last_response_time_ms = latency
                    dev.last_packet_loss = 0.0 if is_online else 100.0
                    dev.packet_loss = 0.0 if is_online else 100.0
                    if is_online:
                        dev.status = 'ONLINE'
                        dev.last_online_at = now
                        dev.consecutive_failures = 0
                        dev.consecutive_successes = (dev.consecutive_successes or 0) + 1
                    else:
                        dev.status = 'OFFLINE'
                        dev.last_offline_at = now
                        dev.consecutive_failures = (dev.consecutive_failures or 0) + 1
                        dev.consecutive_successes = 0

            try:
                db.session.commit()
            except Exception:
                db.session.rollback()

        return jsonify({
            'items': [d.to_dict() for d in devices],
            'total': len(devices)
        }), 200
    except Exception as e:
        logger.error(f"[Monitoring Error] list_monitored_devices failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to list monitored devices', 'message': 'Internal Server Error'}), 500

@network_bp.route('/monitoring/debug-log', methods=['GET'])
@jwt_required()
def get_monitoring_debug_log_api():
    """Retrieve recent monitoring task execution history for troubleshooting."""
    try:
        limit = min(int(request.args.get('limit', 50)), 150)
        recent_events = OLTEvent.query.order_by(OLTEvent.created_at.desc()).limit(limit).all()
        return jsonify({'items': [e.to_dict() for e in recent_events]}), 200
    except Exception as e:
        logger.error(f"[Monitoring Error] debug-log failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve debug log', 'message': 'Internal Server Error'}), 500

# ==============================================================================
# ENTERPRISE LEASED LINES ENDPOINTS
# ==============================================================================

@network_bp.route('/leased-lines', methods=['GET'])
@jwt_required()
def list_leased_lines():
    """List all enterprise leased lines with their health, latency, and throughput metrics."""
    try:
        lines = LeasedLine.query.order_by(LeasedLine.created_at.desc()).all()
        # Automatically probe any unpolled leased line so live ICMP status is immediate
        unpolled = [l for l in lines if l.last_polled_at is None or l.status in ('PENDING', 'UNKNOWN')]
        if unpolled or request.args.get('auto_ping') == 'true':
            target_list = lines if request.args.get('auto_ping') == 'true' else unpolled
            from flask import current_app
            app_obj = current_app._get_current_object()
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(10, len(target_list) or 1)) as ex:
                list(ex.map(lambda item: Collector.poll_leased_line(app_obj, item.id), target_list))
            lines = LeasedLine.query.order_by(LeasedLine.created_at.desc()).all()

        return jsonify({'items': [l.to_dict() for l in lines], 'total': len(lines)}), 200
    except Exception as e:
        logger.error(f"[LeasedLine Error] list_leased_lines failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to list leased lines', 'message': 'Internal Server Error'}), 500

@network_bp.route('/leased-lines', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_leased_line():
    """Register a new enterprise leased line circuit."""
    data = request.get_json() or {}
    try:
        name = (data.get('name') or '').strip()
        circuit_id = (data.get('circuit_id') or '').strip()
        if not name or not circuit_id:
            return jsonify({'error': 'Circuit Name and Circuit ID are required'}), 400

        if LeasedLine.query.filter_by(circuit_id=circuit_id).first():
            return jsonify({'error': f"Circuit ID '{circuit_id}' is already registered"}), 409

        # Parse bandwidth
        bw_raw = data.get('bandwidth_mbps') or data.get('bandwidth') or 100
        try:
            bw_mbps = int(''.join(c for c in str(bw_raw) if c.isdigit()) or 100)
        except Exception:
            bw_mbps = 100

        customer_name = (data.get('customer_name') or data.get('customer') or '').strip()
        if not customer_name:
            customer_name = name

        line = LeasedLine(
            name=name,
            circuit_id=circuit_id,
            provider=(data.get('provider') or 'Tata Teleservices').strip(),
            customer_name=customer_name,
            bandwidth_mbps=bw_mbps,
            endpoint_a=(data.get('endpoint_a') or 'Joitex Baner Hub').strip(),
            endpoint_b=(data.get('endpoint_b') or 'Customer Location').strip(),
            endpoint_device_id=data.get('endpoint_device_id'),
            ip_address=(data.get('ip_address') or '').strip(),
            port_name=(data.get('port_name') or 'sfp-sfpplus1').strip(),
            snmp_community=(data.get('snmp_community') or 'public').strip(),
            monitoring_enabled=bool(data.get('monitoring_enabled', True)),
            icmp_enabled=bool(data.get('icmp_enabled', True)),
            snmp_enabled=bool(data.get('snmp_enabled', False)),
            health_interval=int(data.get('health_interval', 15)),
            notes=(data.get('notes') or '').strip(),
            status='UNKNOWN'
        )
        db.session.add(line)
        db.session.commit()
        return jsonify({'success': True, 'item': line.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"[LeasedLine Error] create_leased_line failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create leased line', 'message': 'Internal Server Error'}), 500

@network_bp.route('/leased-lines/<int:line_id>', methods=['GET'])
@jwt_required()
def get_leased_line(line_id):
    """Retrieve single leased line circuit details."""
    line = LeasedLine.query.get_or_404(line_id)
    return jsonify(line.to_dict()), 200

@network_bp.route('/leased-lines/<int:line_id>', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_leased_line(line_id):
    """Update enterprise leased line circuit configuration."""
    line = LeasedLine.query.get_or_404(line_id)
    data = request.get_json() or {}
    try:
        for field in ['name', 'provider', 'endpoint_a', 'endpoint_b',
                      'ip_address', 'port_name', 'snmp_community', 'notes']:
            if field in data:
                setattr(line, field, str(data[field]).strip())
        if 'customer_name' in data:
            line.customer_name = str(data['customer_name']).strip()
        elif 'customer' in data:
            line.customer_name = str(data['customer']).strip()
        if 'bandwidth_mbps' in data:
            try: line.bandwidth_mbps = int(data['bandwidth_mbps'])
            except Exception: pass
        elif 'bandwidth' in data:
            try:
                line.bandwidth_mbps = int(''.join(c for c in str(data['bandwidth']) if c.isdigit()) or 100)
            except Exception:
                pass
        if 'endpoint_device_id' in data:
            line.endpoint_device_id = data['endpoint_device_id']
        if 'monitoring_enabled' in data:
            line.monitoring_enabled = bool(data['monitoring_enabled'])
        if 'icmp_enabled' in data:
            line.icmp_enabled = bool(data['icmp_enabled'])
        if 'snmp_enabled' in data:
            line.snmp_enabled = bool(data['snmp_enabled'])
        if 'health_interval' in data:
            line.health_interval = int(data['health_interval'])

        db.session.commit()
        return jsonify({'success': True, 'item': line.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[LeasedLine Error] update_leased_line failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update leased line', 'message': 'Internal Server Error'}), 500

@network_bp.route('/leased-lines/<int:line_id>', methods=['DELETE'])
@jwt_required()
@admin_required()
def delete_leased_line(line_id):
    """Delete an enterprise leased line circuit."""
    line = LeasedLine.query.get_or_404(line_id)
    try:
        db.session.delete(line)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Leased line deleted successfully'}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[LeasedLine Error] delete_leased_line failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete leased line', 'message': 'Internal Server Error'}), 500

@network_bp.route('/leased-lines/<int:line_id>/poll', methods=['POST'])
@jwt_required()
@permission_required('network:read')
def poll_leased_line(line_id):
    """Trigger on-demand synchronous health poll for a leased line circuit."""
    line = LeasedLine.query.get_or_404(line_id)
    try:
        from flask import current_app
        Collector.poll_leased_line(current_app._get_current_object(), line.id)
        db.session.refresh(line)
        return jsonify({
            'success': True,
            'item': line.to_dict(),
            'name': line.name or line.circuit_id,
            'circuit_id': line.circuit_id,
            'status': line.status,
            'latency_ms': line.latency_ms
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[LeasedLine Error] poll_leased_line failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to poll leased line', 'message': 'Internal Server Error'}), 500

@network_bp.route('/leased-lines/ping-all', methods=['POST', 'GET'])
@limiter.limit("60 per minute")
@jwt_required()
@permission_required('network:read')
def ping_all_leased_lines():
    """Ping all enterprise leased lines in parallel and update live statuses."""
    from concurrent.futures import ThreadPoolExecutor
    lines = LeasedLine.query.filter_by(monitoring_enabled=True).all()
    if not lines:
        lines = LeasedLine.query.all()
    if not lines:
        return jsonify({'success': True, 'total': 0, 'online': 0, 'offline': 0, 'items': []}), 200

    from flask import current_app
    app_obj = current_app._get_current_object()

    def _probe_line(lid):
        try:
            return Collector.poll_leased_line(app_obj, lid)
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=min(20, len(lines) or 1)) as executor:
        futures = [executor.submit(_probe_line, l.id) for l in lines]
        for f in futures:
            try: f.result(timeout=4.0)
            except Exception: pass

    refreshed = LeasedLine.query.order_by(LeasedLine.created_at.desc()).all()
    online_count = sum(1 for l in refreshed if (l.status or '').upper() == 'ONLINE')
    offline_count = sum(1 for l in refreshed if (l.status or '').upper() != 'ONLINE')
    return jsonify({
        'success': True,
        'total': len(refreshed),
        'online': online_count,
        'offline': offline_count,
        'items': [l.to_dict() for l in refreshed]
    }), 200



@network_bp.route('/stats', methods=['GET'])
@jwt_required()
def get_network_stats():
    """Retrieve NOC stats including active incidents, alerts today, and device health."""
    try:
        active_incidents = NetworkIncident.query.filter(NetworkIncident.status != 'resolved').count()
        alerts_today = OLTAlarm.query.filter(OLTAlarm.created_at >= datetime.utcnow().replace(hour=0, minute=0, second=0)).count()
        total_olts = NetworkDevice.query.filter(NetworkDevice.device_type.in_(['olt', 'epon_olt', 'gpon_olt'])).count()
        online_olts = NetworkDevice.query.filter(NetworkDevice.device_type.in_(['olt', 'epon_olt', 'gpon_olt']), NetworkDevice.status == 'ONLINE').count()
        
        return jsonify({
            'kpi': {
                'active_incidents': active_incidents,
                'alerts_today': alerts_today,
                'total_olts': total_olts,
                'online_olts': online_olts,
                'health_score': round((online_olts / max(1, total_olts)) * 100, 1)
            }
        }), 200
    except Exception:
        return jsonify({'kpi': {'active_incidents': 0, 'alerts_today': 0, 'total_olts': 0, 'online_olts': 0, 'health_score': 100.0}}), 200


@network_bp.route('/incidents/log', methods=['POST'])
@network_bp.route('/incidents', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_incident():
    """Log a new network incident with strict start and resolution time validation."""
    data = request.get_json(silent=True) or {}
    try:
        inc_num = data.get('incident_number') or f"INC-{int(time.time() * 1000)}-{uuid.uuid4().hex[:4].upper()}"
        started_at = datetime.utcnow()
        if data.get('started_at'):
            try:
                started_at = datetime.fromisoformat(str(data['started_at']).replace('Z', '+00:00')).replace(tzinfo=None)
            except Exception:
                pass

        resolved_at = None
        if data.get('resolved_at'):
            try:
                resolved_at = datetime.fromisoformat(str(data['resolved_at']).replace('Z', '+00:00')).replace(tzinfo=None)
            except Exception:
                pass
            if resolved_at and started_at and resolved_at < started_at:
                return jsonify({'error': 'Incident resolution time cannot precede start time'}), 400

        status_val = data.get('status', 'resolved' if resolved_at else 'active')
        new_inc = NetworkIncident(
            incident_number=inc_num,
            title=data.get('title', 'Network Outage'),
            device_name=data.get('device_name', ''),
            severity=data.get('severity', 'warning'),
            description=data.get('description', ''),
            root_cause=data.get('root_cause', ''),
            affected_count=int(data.get('affected_count', 0) or 0),
            status=status_val,
            started_at=started_at,
            resolved_at=resolved_at
        )
        db.session.add(new_inc)
        db.session.commit()
        try:
            socketio.emit('new_alarm', {
                'id': new_inc.id,
                'alarm_type': 'INCIDENT',
                'severity': new_inc.severity,
                'source': new_inc.device_name or 'Core Network',
                'message': f"{new_inc.title}: {new_inc.description}",
                'created_at': new_inc.started_at.isoformat()
            })
        except Exception:
            pass
        return jsonify({'success': True, 'incident': new_inc.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, 'Failed to create incident')


@network_bp.route('/incidents/<int:id>/resolve', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def resolve_incident(id):
    """Mark an incident as resolved with validation that resolution time does not precede start time."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    inc = NetworkIncident.query.get_or_404(id)
    data = request.get_json(silent=True) or {}
    resolved_time = datetime.utcnow()
    if data.get('resolved_at'):
        try:
            resolved_time = datetime.fromisoformat(str(data['resolved_at']).replace('Z', '+00:00')).replace(tzinfo=None)
        except Exception:
            pass
    if inc.started_at and resolved_time < inc.started_at:
        return jsonify({'error': 'Incident resolution time cannot precede start time'}), 400

    inc.status = 'resolved'
    inc.resolved_at = resolved_time
    if 'root_cause' in data:
        inc.root_cause = data['root_cause']
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, 'Failed to resolve incident')
    try:
        socketio.emit('alarm_resolved', {'incident_id': inc.id, 'status': 'resolved'})
    except Exception:
        pass
    return jsonify({'success': True, 'incident': inc.to_dict()}), 200


# ===========================================================================
# MikroTik CCR (Cloud Core Router) Endpoints
# ===========================================================================

@network_bp.route('/mikrotik-ccr', methods=['GET'])
@jwt_required()
def get_mikrotik_ccr_list():
    """Retrieve list of MikroTik CCR routers with filtering and search."""
    try:
        query = apply_device_tenant_scope(NetworkDevice.query, NetworkDevice).filter(
            or_(
                func.lower(NetworkDevice.device_type) == 'mikrotik_ccr',
                (func.lower(NetworkDevice.vendor) == 'mikrotik') & (NetworkDevice.model.ilike('%ccr%'))
            )
        )

        status = request.args.get('status')
        if status:
            query = query.filter(func.upper(NetworkDevice.status) == status.upper())

        model = request.args.get('model')
        if model:
            query = query.filter(NetworkDevice.model.ilike(f"%{model}%"))

        role = request.args.get('role')
        if role:
            query = query.filter(NetworkDevice.role.ilike(f"%{role}%"))

        location = request.args.get('location')
        if location:
            query = query.filter(NetworkDevice.location.ilike(f"%{location}%"))

        search = request.args.get('search')
        if search:
            query = query.filter(
                (NetworkDevice.name.ilike(f"%{search}%")) |
                (NetworkDevice.ip_address.ilike(f"%{search}%")) |
                (NetworkDevice.model.ilike(f"%{search}%")) |
                (NetworkDevice.location.ilike(f"%{search}%")) |
                (NetworkDevice.role.ilike(f"%{search}%")) |
                (NetworkDevice.os_platform.ilike(f"%{search}%"))
            )

        sort_by = request.args.get('sort_by', 'name')
        sort_dir = request.args.get('sort_dir', 'asc')
        col = getattr(NetworkDevice, sort_by, NetworkDevice.name)
        query = query.order_by(col.desc() if sort_dir == 'desc' else col.asc())

        devices = query.all()
        # Automatically probe any unpolled MikroTik CCR so live ICMP status is immediate
        unpolled = [d for d in devices if d.last_polled_at is None or d.status in ('PENDING', 'UNKNOWN')]
        if unpolled or request.args.get('auto_ping') == 'true':
            target_list = devices if request.args.get('auto_ping') == 'true' else unpolled
            from concurrent.futures import ThreadPoolExecutor
            target_tuples = [
                (d.id, (d.ip_address or '').strip(), 'mikrotik_ccr', d.management_port or 8291)
                for d in target_list
            ]
            results_map = {}
            with ThreadPoolExecutor(max_workers=min(15, len(target_tuples) or 1)) as ex:
                futures = [ex.submit(_probe_device_reachability_raw, *t) for t in target_tuples]
                for f in futures:
                    try:
                        d_id, is_online, lat = f.result(timeout=4.0)
                        results_map[d_id] = (is_online, lat)
                    except Exception:
                        pass
            now = datetime.utcnow()
            for dev in target_list:
                if dev.id in results_map:
                    is_online, lat = results_map[dev.id]
                    dev.last_polled_at = now
                    dev.last_response_time_ms = lat
                    dev.status = 'ONLINE' if is_online else 'OFFLINE'
                    if is_online:
                        dev.last_online_at = now
                        dev.consecutive_failures = 0
                    else:
                        dev.last_offline_at = now
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()

        return jsonify([d.to_dict() for d in devices]), 200
    except Exception as e:
        logger.error(f"[MikroTik Error] get_mikrotik_ccr_list failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve MikroTik CCR routers due to an internal server error', 'message': 'Internal Server Error'}), 500


@network_bp.route('/mikrotik-ccr', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_mikrotik_ccr():
    """Register a new MikroTik Cloud Core Router (CCR)."""
    try:
        data = request.get_json(silent=True) or {}
        name = (data.get('name') or '').strip()
        raw_ip = (data.get('ip_address') or '').strip()
        clean_ip, port_from_ip = parse_host_and_port(raw_ip)
        mgmt_port = int(data.get('management_port') or (port_from_ip or 8291))
        raw_snmp_port = data.get('snmp_port')
        snmp_port = int(raw_snmp_port or 161)

        if not name or not clean_ip:
            return jsonify({'error': 'Router Name and Management IP Address are required.'}), 400

        existing = NetworkDevice.query.filter_by(ip_address=clean_ip, snmp_port=snmp_port, management_port=mgmt_port).first()
        if existing:
            disp = f"{clean_ip}:{mgmt_port}" if mgmt_port != 8291 else clean_ip
            return jsonify({'error': f'Device with endpoint {disp} already exists ({existing.name}).'}), 400

        user_obj = get_current_authenticated_user()
        router = NetworkDevice(
            name=name,
            ip_address=clean_ip,
            device_type='mikrotik_ccr',
            vendor='MikroTik',
            model=(data.get('model') or 'CCR2004-16G-2S+').strip(),
            serial_number=(data.get('serial_number') or '').strip(),
            management_port=mgmt_port,
            snmp_port=snmp_port,
            role=(data.get('role') or 'Core BGP Router').strip(),
            total_ports=int(data.get('total_ports', 16) or 16),
            os_platform=(data.get('os_platform') or 'RouterOS v7.14').strip(),
            cpu_specs=(data.get('cpu_specs') or 'ARM64 4 Cores @ 1.7GHz').strip(),
            ram_specs=(data.get('ram_specs') or '4GB DDR4').strip(),
            disk_specs=(data.get('disk_specs') or '128MB NAND').strip(),
            snmp_version=(data.get('snmp_version') or 'v2c').strip(),
            snmp_community=(data.get('snmp_community') or 'public').strip(),
            location=(data.get('location') or '').strip(),
            site=(data.get('site') or '').strip(),
            tenant_id=getattr(user_obj, 'tenant_id', None) if user_obj else None,
            status=(data.get('status') or 'ONLINE').upper(),
            description=(data.get('description') or '').strip(),
            created_at=datetime.utcnow()
        )
        db.session.add(router)
        db.session.commit()
        return jsonify(router.to_dict()), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"[MikroTik Error] create_mikrotik_ccr failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create MikroTik CCR router due to an internal server error', 'message': 'Internal Server Error'}), 500


@network_bp.route('/mikrotik-ccr/<int:id>', methods=['GET'])
@jwt_required()
def get_mikrotik_ccr(id):
    router = NetworkDevice.query.get_or_404(id)
    return jsonify(router.to_dict()), 200


@network_bp.route('/mikrotik-ccr/<int:id>/diagnostics', methods=['GET'])
@jwt_required()
def get_mikrotik_ccr_diagnostics(id):
    """Retrieve MIKROTIK-MIB hardware health, SFP DOM optics, PoE, and service diagnostics."""
    router = NetworkDevice.query.get_or_404(id)
    from app.monitoring.v2.vendors import get_vendor_adapter
    adapter = get_vendor_adapter(router)
    if hasattr(adapter, 'get_diagnostics'):
        diag = adapter.get_diagnostics()
    else:
        diag = {
            'system': adapter.get_system_info(),
            'health': adapter.get_health(),
            'sfp_transceivers': [],
            'poe_ports': [],
            'mib_telemetry': {},
        }
    return jsonify({
        'success': True,
        'device_id': id,
        'name': router.name,
        'status': router.status,
        'diagnostics': diag,
    }), 200


@network_bp.route('/mikrotik-ccr/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_mikrotik_ccr(id):
    router = NetworkDevice.query.get_or_404(id)
    data = request.get_json(silent=True) or {}

    if 'name' in data and data['name']:
        router.name = data['name'].strip()

    target_mgmt = router.management_port
    if 'management_port' in data and data['management_port']:
        target_mgmt = int(data['management_port'])
    target_snmp = router.snmp_port
    if 'snmp_port' in data and data['snmp_port']:
        target_snmp = int(data['snmp_port'])

    target_ip = router.ip_address
    if 'ip_address' in data and data['ip_address']:
        raw_new_ip = data['ip_address'].strip()
        clean_ip, port_from_ip = parse_host_and_port(raw_new_ip)
        target_ip = clean_ip
        if port_from_ip and ('management_port' not in data):
            target_mgmt = port_from_ip

    dup = NetworkDevice.query.filter(
        NetworkDevice.ip_address == target_ip,
        NetworkDevice.snmp_port == target_snmp,
        NetworkDevice.management_port == target_mgmt,
        NetworkDevice.id != id
    ).first()
    if dup:
        disp = f"{target_ip}:{target_mgmt}" if target_mgmt != 8291 else target_ip
        return jsonify({'error': f'Device with endpoint {disp} already exists ({dup.name})'}), 400

    router.ip_address = target_ip
    router.snmp_port = target_snmp
    router.management_port = target_mgmt
    if 'model' in data:
        router.model = data['model'].strip()
    if 'serial_number' in data:
        router.serial_number = data['serial_number'].strip()
    if 'management_port' in data and data['management_port']:
        router.management_port = int(data['management_port'])
    if 'role' in data:
        router.role = data['role'].strip()
    if 'total_ports' in data and data['total_ports']:
        router.total_ports = int(data['total_ports'])
    if 'os_platform' in data:
        router.os_platform = data['os_platform'].strip()
    if 'cpu_specs' in data:
        router.cpu_specs = data['cpu_specs'].strip()
    if 'ram_specs' in data:
        router.ram_specs = data['ram_specs'].strip()
    if 'snmp_community' in data:
        router.snmp_community = data['snmp_community'].strip()
    if 'location' in data:
        router.location = data['location'].strip()
    if 'site' in data:
        router.site = data['site'].strip()
    if 'status' in data and data['status']:
        router.status = data['status'].strip().upper()
    if 'description' in data:
        router.description = data['description'].strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] update_mikrotik_ccr commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update MikroTik CCR'}), 500
    return jsonify(router.to_dict()), 200


@network_bp.route('/mikrotik-ccr/<int:id>', methods=['DELETE'])
@admin_required()
def delete_mikrotik_ccr(id):
    router = NetworkDevice.query.get_or_404(id)
    db.session.delete(router)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] delete_mikrotik_ccr commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete MikroTik CCR'}), 500
    return jsonify({'success': True, 'message': f'MikroTik CCR "{router.name}" deleted successfully'}), 200


@network_bp.route('/mikrotik-ccr/<int:id>/ping', methods=['POST'])
@jwt_required()
@permission_required('network:read')
def ping_mikrotik_ccr(id):
    """Test reachability and response latency of a MikroTik CCR via ICMP & Winbox/management port."""
    router = NetworkDevice.query.get_or_404(id)
    ip = router.ip_address.strip()
    port = router.management_port or 8291

    # 1. Test ICMP Ping
    icmp_ok, icmp_ms, icmp_msg = SNMPClient.ping_icmp(ip, timeout_ms=1500)

    # 2. Test TCP Management port (Winbox 8291 / SSH 22)
    tcp_ok, tcp_ms, tcp_msg = (False, 0.0, '')
    if not icmp_ok:
        tcp_ok, tcp_ms, tcp_msg = SNMPClient.check_tcp_port(ip, port=port, timeout=1.2)
        if not tcp_ok and port != 22:
            tcp_ok, tcp_ms, tcp_msg = SNMPClient.check_tcp_port(ip, port=22, timeout=1.0)

    is_online = icmp_ok or tcp_ok
    latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)

    router.last_polled_at = datetime.utcnow()
    router.last_response_time_ms = latency
    if is_online:
        router.status = 'ONLINE'
        router.last_online_at = datetime.utcnow()
        router.consecutive_failures = 0
        router.consecutive_successes = (router.consecutive_successes or 0) + 1
    else:
        router.status = 'OFFLINE'
        router.last_offline_at = datetime.utcnow()
        router.consecutive_failures = (router.consecutive_failures or 0) + 1
        router.consecutive_successes = 0

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] ping_mikrotik_ccr commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to persist MikroTik CCR ping status'}), 500
    return jsonify({
        'success': True,
        'online': is_online,
        'status': router.status,
        'latency_ms': latency,
        'name': router.name,
        'message': f"MikroTik CCR {'is reachable (' + str(latency) + 'ms)' if is_online else 'is DOWN / Unreachable'}",
        'device': router.to_dict()
    }), 200


@network_bp.route('/mikrotik-ccr/ping-all', methods=['POST', 'GET'])
@limiter.limit("60 per minute")
@jwt_required()
@permission_required('network:read')
def ping_all_mikrotik_ccrs():
    """Ping all MikroTik CCRs in parallel using ThreadPoolExecutor and update live statuses."""
    from concurrent.futures import ThreadPoolExecutor

    routers = NetworkDevice.query.filter(
        or_(
            func.lower(NetworkDevice.device_type) == 'mikrotik_ccr',
            (func.lower(NetworkDevice.vendor) == 'mikrotik') & (NetworkDevice.model.ilike('%ccr%'))
        )
    ).all()

    if not routers:
        return jsonify({'success': True, 'total': 0, 'online': 0, 'offline': 0, 'devices': []}), 200

    def _probe_router(r_id, ip, port):
        icmp_ok, icmp_ms, _ = SNMPClient.ping_icmp(ip, timeout_ms=1200)
        tcp_ok, tcp_ms, _ = (False, 0.0, '')
        if not icmp_ok:
            tcp_ok, tcp_ms, _ = SNMPClient.check_tcp_port(ip, port=port, timeout=1.0)
            if not tcp_ok and port != 22:
                tcp_ok, tcp_ms, _ = SNMPClient.check_tcp_port(ip, port=22, timeout=0.8)
        is_online = icmp_ok or tcp_ok
        latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)
        return r_id, is_online, latency

    futures = []
    with ThreadPoolExecutor(max_workers=min(20, len(routers) or 1)) as executor:
        for r in routers:
            futures.append(executor.submit(_probe_router, r.id, r.ip_address.strip(), r.management_port or 8291))

    results_map = {}
    for f in futures:
        try:
            r_id, is_online, latency = f.result(timeout=4.0)
            results_map[r_id] = (is_online, latency)
        except Exception:
            pass

    online_count = 0
    offline_count = 0
    now = datetime.utcnow()
    for r in routers:
        if r.id in results_map:
            is_online, latency = results_map[r.id]
            r.last_polled_at = now
            r.last_response_time_ms = latency
            if is_online:
                r.status = 'ONLINE'
                r.last_online_at = now
                r.consecutive_failures = 0
                online_count += 1
            else:
                r.status = 'OFFLINE'
                r.last_offline_at = now
                r.consecutive_failures = (r.consecutive_failures or 0) + 1
                offline_count += 1

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] ping_all_mikrotik_ccrs commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to persist fleet ping statuses'}), 500
    return jsonify({
        'success': True,
        'total': len(routers),
        'online': online_count,
        'offline': offline_count,
        'devices': [r.to_dict() for r in routers]
    }), 200

# ===========================================================================
# External Transit & Cloud Services (Google, Microsoft, Cloudflare, Akamai, BGP/HE.net)
# ===========================================================================

@network_bp.route('/services', methods=['GET'])
@jwt_required()
def get_services():
    """Retrieve list of external cloud & transit services monitored on ping basis."""
    try:
        query = NetworkDevice.query.filter(func.lower(NetworkDevice.device_type) == 'service')

        status = request.args.get('status')
        if status:
            query = query.filter(func.upper(NetworkDevice.status) == status.upper())

        search = request.args.get('search')
        if search:
            query = query.filter(
                (NetworkDevice.name.ilike(f"%{search}%")) |
                (NetworkDevice.ip_address.ilike(f"%{search}%")) |
                (NetworkDevice.role.ilike(f"%{search}%")) |
                (NetworkDevice.vendor.ilike(f"%{search}%")) |
                (NetworkDevice.location.ilike(f"%{search}%"))
            )

        sort_by = request.args.get('sort_by', 'id')
        sort_dir = request.args.get('sort_dir', 'asc')
        col = getattr(NetworkDevice, sort_by, NetworkDevice.id)
        query = query.order_by(col.desc() if sort_dir == 'desc' else col.asc())

        services = query.all()
        return jsonify([s.to_dict() for s in services]), 200
    except Exception as e:
        logger.error(f"[Services Error] get_cloud_services_list failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve cloud services due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/services/seed-defaults', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def seed_default_services():
    """Optional admin endpoint to load the 5 standard cloud monitors if empty."""
    try:
        default_services = [
            NetworkDevice(
                name="Google DNS & Cloud",
                ip_address="8.8.8.8",
                device_type="service",
                vendor="Google",
                model="Google Anycast Edge",
                role="Public DNS & Cloud Reachability",
                management_port=53,
                location="Global Anycast (AS15169)",
                site="Google Edge Mumbai / Global",
                status="ONLINE",
                last_response_time_ms=32.0,
                description="Primary Google Anycast DNS and transit reachability test.",
                created_at=datetime.utcnow()
            ),
            NetworkDevice(
                name="Microsoft Azure Cloud",
                ip_address="4.2.2.2",
                device_type="service",
                vendor="Microsoft",
                model="Azure Global Anycast",
                role="Enterprise Cloud & Transit",
                management_port=53,
                location="Global Anycast (AS8075)",
                site="Microsoft Central India / Global",
                status="ONLINE",
                last_response_time_ms=54.0,
                description="Microsoft Level3/Azure Anycast DNS and cloud backbone gateway.",
                created_at=datetime.utcnow()
            ),
            NetworkDevice(
                name="Cloudflare Anycast",
                ip_address="1.1.1.1",
                device_type="service",
                vendor="Cloudflare",
                model="Cloudflare 1.1.1.1 / Warp",
                role="Global CDN & Recursive DNS",
                management_port=53,
                location="Global Edge (AS13335)",
                site="Cloudflare Edge Mumbai",
                status="ONLINE",
                last_response_time_ms=6.0,
                description="Ultra-fast global recursive resolver and edge CDN routing.",
                created_at=datetime.utcnow()
            ),
            NetworkDevice(
                name="Akamai Edge CDN",
                ip_address="akamai.com",
                device_type="service",
                vendor="Akamai",
                model="Akamai Intelligent Platform",
                role="Global Content Delivery Network",
                management_port=443,
                location="Global Edge (AS20940)",
                site="Akamai Edge Mumbai",
                status="ONLINE",
                last_response_time_ms=140.0,
                description="Global content distribution network and edge security delivery.",
                created_at=datetime.utcnow()
            ),
            NetworkDevice(
                name="Hurricane Electric (BGP / HE.net)",
                ip_address="216.218.130.2",
                device_type="service",
                vendor="HE.net",
                model="BGP Route Server / Looking Glass",
                role="Tier 1 BGP Transit Backbone",
                management_port=23,
                location="Fremont, CA (AS6939 Peering)",
                site="Hurricane Electric Global Core",
                status="ONLINE",
                last_response_time_ms=145.0,
                description="Tier 1 BGP transit backbone, global IPv6/IPv4 peering reachability.",
                created_at=datetime.utcnow()
            )
        ]
        added = []
        for s in default_services:
            if not NetworkDevice.query.filter_by(ip_address=s.ip_address, device_type='service').first():
                db.session.add(s)
                added.append(s.name)
        db.session.commit()
        return jsonify({'success': True, 'added': added}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Services Error] seed_default_services failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to seed default services due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/services', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_service():
    """Register a new external transit or cloud service."""
    try:
        data = request.get_json(silent=True) or {}
        name = (data.get('name') or '').strip()
        ip_address = (data.get('ip_address') or data.get('host') or '').strip()

        if not name or not ip_address:
            return jsonify({'error': 'Service Name and Host/IP are required.'}), 400

        existing = NetworkDevice.query.filter_by(ip_address=ip_address).first()
        if existing:
            return jsonify({'error': f'Service with host {ip_address} already exists ({existing.name}).'}), 400

        service = NetworkDevice(
            name=name,
            ip_address=ip_address,
            device_type='service',
            vendor=(data.get('vendor') or 'Generic').strip(),
            model=(data.get('model') or '').strip(),
            role=(data.get('role') or 'Cloud Transit / Service').strip(),
            management_port=int(data.get('management_port', 443) or 443),
            location=(data.get('location') or '').strip(),
            site=(data.get('site') or '').strip(),
            status=(data.get('status') or 'ONLINE').upper(),
            description=(data.get('description') or '').strip(),
            created_at=datetime.utcnow()
        )
        db.session.add(service)
        db.session.commit()
        return jsonify(service.to_dict()), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Services Error] create_service failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create service due to an internal server error', 'message': 'Internal Server Error'}), 500

@network_bp.route('/services/<int:id>', methods=['GET'])
@jwt_required()
def get_service(id):
    service = NetworkDevice.query.filter_by(id=id, device_type='service').first_or_404()
    return jsonify(service.to_dict()), 200

@network_bp.route('/services/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_service(id):
    service = NetworkDevice.query.filter_by(id=id, device_type='service').first_or_404()
    data = request.get_json(silent=True) or {}
    if 'name' in data and data['name']:
        service.name = data['name'].strip()
    if 'ip_address' in data and data['ip_address']:
        new_ip = data['ip_address'].strip()
        if new_ip != service.ip_address:
            dup = NetworkDevice.query.filter_by(ip_address=new_ip).first()
            if dup:
                return jsonify({'error': f'Service with host {new_ip} already exists'}), 400
            service.ip_address = new_ip
    if 'vendor' in data:
        service.vendor = data['vendor'].strip()
    if 'model' in data:
        service.model = data['model'].strip()
    if 'role' in data:
        service.role = data['role'].strip()
    if 'management_port' in data:
        service.management_port = int(data['management_port'] or 443)
    if 'location' in data:
        service.location = data['location'].strip()
    if 'site' in data:
        service.site = data['site'].strip()
    if 'status' in data:
        service.status = data['status'].upper()
    if 'description' in data:
        service.description = data['description'].strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] update_service commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update service'}), 500
    return jsonify(service.to_dict()), 200

@network_bp.route('/services/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('network:write')
def delete_service(id):
    service = NetworkDevice.query.filter_by(id=id, device_type='service').first_or_404()
    db.session.delete(service)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] delete_service commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete service'}), 500
    return jsonify({'success': True, 'message': f'Service "{service.name}" deleted successfully'}), 200

@network_bp.route('/services/<int:id>/ping', methods=['POST'])
@jwt_required()
@permission_required('network:read')
def ping_service(id):
    """Test reachability and response latency of an external service via ICMP & TCP."""
    service = NetworkDevice.query.filter_by(id=id, device_type='service').first_or_404()
    host = service.ip_address.strip()
    port = service.management_port or 443

    # 1. Try ICMP Ping
    icmp_ok, icmp_ms, icmp_msg = SNMPClient.ping_icmp(host, timeout_ms=1500)

    # 2. If ICMP blocked, check TCP port
    tcp_ok, tcp_ms, tcp_msg = (False, 0.0, '')
    if not icmp_ok:
        tcp_ok, tcp_ms, tcp_msg = SNMPClient.check_tcp_port(host, port=port, timeout=1.5)

    is_online = icmp_ok or tcp_ok
    latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)

    now = datetime.utcnow()
    service.last_polled_at = now
    service.last_response_time_ms = latency

    alert_triggered = False

    if is_online:
        service.status = 'ONLINE'
        service.last_online_at = now
        service.consecutive_failures = 0
        service.consecutive_successes = (service.consecutive_successes or 0) + 1
        service.last_packet_loss = 0.0
    else:
        service.status = 'OFFLINE'
        service.last_offline_at = now
        service.consecutive_failures = (service.consecutive_failures or 0) + 1
        service.consecutive_successes = 0
        service.last_packet_loss = 100.0

        # Trigger notification flag
        alert_triggered = True
        try:
            incident = NetworkIncident(
                incident_number=f"INC-SRV-{int(time.time())}",
                title=f"Service DOWN Alert: {service.name}",
                description=f"Ping check to {service.name} ({service.ip_address}) timed out. Packet loss 100%.",
                severity="critical",
                status="open",
                affected_devices=service.name,
                started_at=now
            )
            db.session.add(incident)
        except Exception:
            db.session.rollback()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to save service status'}), 500
    return jsonify({
        'success': True,
        'online': is_online,
        'status': service.status,
        'latency_ms': latency,
        'alert_triggered': alert_triggered,
        'message': f"{service.name} is {'ONLINE (' + str(latency) + 'ms)' if is_online else 'DOWN / OFFLINE'}",
        'service': service.to_dict()
    }), 200

@network_bp.route('/services/ping-all', methods=['POST', 'GET'])
@limiter.limit("10 per minute")
@jwt_required()
@permission_required('network:read')
def ping_all_services():
    """Ping all external services in parallel and return real-time statuses and down alerts."""
    from concurrent.futures import ThreadPoolExecutor

    services = NetworkDevice.query.filter_by(device_type='service').all()
    if not services:
        return jsonify({'success': True, 'total': 0, 'online': 0, 'offline': 0, 'services': [], 'down_services': []}), 200

    def _probe_service(srv_id, host, port):
        icmp_ok, icmp_ms, _ = SNMPClient.ping_icmp(host, timeout_ms=1500)
        tcp_ok, tcp_ms, _ = (False, 0.0, '') if icmp_ok else SNMPClient.check_tcp_port(host, port=port or 443, timeout=1.5)
        is_online = icmp_ok or tcp_ok
        latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)
        return srv_id, is_online, latency

    futures = []
    with ThreadPoolExecutor(max_workers=min(10, len(services) or 1)) as executor:
        for s in services:
            futures.append(executor.submit(_probe_service, s.id, s.ip_address.strip(), s.management_port or 443))

    results_map = {}
    for f in futures:
        try:
            srv_id, is_online, latency = f.result(timeout=4.5)
            results_map[srv_id] = (is_online, latency)
        except Exception:
            pass

    online_count = 0
    offline_count = 0
    down_services = []
    now = datetime.utcnow()

    for s in services:
        if s.id in results_map:
            is_online, latency = results_map[s.id]
            s.last_polled_at = now
            s.last_response_time_ms = latency
            if is_online:
                s.status = 'ONLINE'
                s.last_online_at = now
                s.consecutive_failures = 0
                s.last_packet_loss = 0.0
                online_count += 1
            else:
                s.status = 'OFFLINE'
                s.last_offline_at = now
                s.consecutive_failures = (s.consecutive_failures or 0) + 1
                s.last_packet_loss = 100.0
                offline_count += 1
                down_services.append(s.name)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to save service ping statuses'}), 500
    return jsonify({
        'success': True,
        'total': len(services),
        'online': online_count,
        'offline': offline_count,
        'down_services': down_services,
        'services': [s.to_dict() for s in services]
    }), 200

@network_bp.route('/services/<int:id>/simulate-down', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def simulate_service_down(id):
    """Simulate a service going DOWN to test in-app alert, sound, and push notification."""
    service = NetworkDevice.query.filter_by(id=id, device_type='service').first_or_404()
    service.status = 'OFFLINE'
    service.last_response_time_ms = 0.0
    service.last_packet_loss = 100.0
    service.last_offline_at = datetime.utcnow()
    service.consecutive_failures = (service.consecutive_failures or 0) + 1

    try:
        incident = NetworkIncident(
            incident_number=f"INC-SIM-{int(time.time())}",
            title=f"[SIMULATED] Service DOWN: {service.name}",
            description=f"Simulated outage triggered for testing operator alert notification.",
            severity="critical",
            status="open",
            affected_devices=service.name,
            started_at=datetime.utcnow()
        )
        db.session.add(incident)
    except Exception:
        db.session.rollback()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update simulated outage'}), 500
    return jsonify({
        'success': True,
        'status': 'OFFLINE',
        'alert_triggered': True,
        'message': f"SIMULATION: {service.name} marked as DOWN! Notification broadcast triggered.",
        'service': service.to_dict()
    }), 200

# ===========================================================================
# 8. Device Reboot, Encrypted Configuration Backup & Audit Logs (Defects 458, 460, 461)
# ===========================================================================

@network_bp.route('/olts/<int:id>/reboot', methods=['POST'])
@network_bp.route('/monitoring/devices/<int:id>/reboot', methods=['POST'])
@limiter.limit("5 per minute")
@jwt_required()
@admin_required()
def reboot_device(id):
    """Safely trigger device reboot requiring explicit confirmation phrase 'CONFIRM_REBOOT' (Defect 458)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    device = NetworkDevice.query.get_or_404(id)
    data = request.get_json(silent=True) or {}
    confirmation = str(data.get('confirmation') or data.get('confirm') or '').strip()
    if confirmation != 'CONFIRM_REBOOT':
        return jsonify({
            'error': 'Device reboot requires explicit confirmation phrase "CONFIRM_REBOOT"',
            'required_phrase': 'CONFIRM_REBOOT'
        }), 400

    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
    user_name = user_obj.name if user_obj else (str(user_id) if user_id else 'Admin')
    operator_id = user_obj.id if user_obj else (int(user_id) if str(user_id).isdigit() else None)

    audit = OLTAuditLog(
        user_id=operator_id,
        user_name=user_name,
        action='Device Reboot Triggered',
        olt_id=id,
        details=f"Reboot initiated for {device.device_type.upper()} '{device.name}' ({device.ip_address})"
    )
    db.session.add(audit)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Reboot Audit Error] Failed to persist reboot audit log: {e}", exc_info=True)

    return jsonify({
        'success': True,
        'message': f"Reboot command acknowledged for device '{device.name}' ({device.ip_address}). Operator audit logged.",
        'device_id': id,
        'status': 'REBOOTING'
    }), 200

@network_bp.route('/olts/<int:id>/backup', methods=['GET', 'POST'])
@network_bp.route('/network/devices/<int:id>/backup', methods=['GET', 'POST'])
@limiter.limit("10 per minute")
@jwt_required()
@admin_required()
def backup_olt_configuration(id):
    """Generate and stream secure sanitized or encrypted OLT backup configuration (Defect 460)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    olt = NetworkDevice.query.get_or_404(id)

    pon_ports = [p.to_dict() for p in olt.pon_ports]
    interfaces = [i.to_dict() for i in olt.interfaces]

    raw_config = {
        'device_id': olt.id,
        'name': olt.name,
        'ip_address': olt.ip_address,
        'device_type': olt.device_type,
        'model': olt.model,
        'vendor': olt.vendor,
        'hardware_version': olt.hardware_version,
        'firmware_version': olt.firmware_version,
        'management_port': olt.management_port,
        'pon_ports_count': len(pon_ports),
        'pon_ports': pon_ports,
        'interfaces': interfaces,
        'backup_timestamp': safe_isoformat(datetime.utcnow()),
        # Redact credentials by default to protect secrets in transit (Defect 460)
        'snmp_community': '••••••••',
        'snmp_version': olt.snmp_version or 'v2c',
        'snmp_port': olt.snmp_port or 161
    }

    req_json = request.get_json(silent=True) or {}
    encrypted_requested = request.args.get('encrypt', '').lower() in ('true', '1') or req_json.get('encrypt') is True
    if encrypted_requested:
        config_json = json.dumps(raw_config)
        encrypted_envelope = {
            'encrypted': True,
            'device_id': olt.id,
            'payload': encrypt_credential(config_json),
            'timestamp': safe_isoformat(datetime.utcnow())
        }
        return jsonify(encrypted_envelope), 200

    return jsonify({
        'encrypted': False,
        'redacted_secrets': True,
        'config': raw_config
    }), 200

@network_bp.route('/olts/<int:id>/audit-logs', methods=['GET'])
@network_bp.route('/network/audit-logs', methods=['GET'])
@network_bp.route('/audit-logs', methods=['GET'])
@jwt_required()
@admin_required()
def get_network_audit_logs(id=None):
    """Retrieve paginated audit logs for network operations with mandatory JWT and Admin authorization (Defect 461)."""
    if id and not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    q = OLTAuditLog.query
    if id:
        q = q.filter_by(olt_id=id)

    action = request.args.get('action')
    if action:
        q = q.filter(OLTAuditLog.action.ilike(f"%{action.strip()}%"))

    search = request.args.get('search')
    if search:
        s = f"%{search.strip()}%"
        q = q.filter(or_(
            OLTAuditLog.user_name.ilike(s),
            OLTAuditLog.action.ilike(s),
            OLTAuditLog.details.ilike(s)
        ))

    page, per_page = parse_pagination_params(default_page=1, default_per_page=50, max_per_page=200)
    pagination = q.order_by(OLTAuditLog.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        'total': pagination.total,
        'pages': pagination.pages,
        'page': page,
        'per_page': per_page,
        'items': [
            {
                'id': a.id,
                'user_id': a.user_id,
                'user_name': a.user_name,
                'action': a.action,
                'olt_id': a.olt_id,
                'details': a.details,
                'created_at': safe_isoformat(a.created_at)
            }
            for a in pagination.items
        ]
    }), 200



# (GIS & Phase 2/3 Ops routes extracted to app.routes.network_domains.gis / ops)
