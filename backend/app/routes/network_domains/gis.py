"""GIS Topology, Device Coordinates, Fiber Routes & Cut Analysis routes (extracted domain blueprint)."""

import json
import logging
import uuid
from datetime import datetime
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import func

from app import db
from app.models_network import NetworkDevice, OLTPonPort, OLTOnu, OLTAuditLog, FiberJunction, FiberRoute, safe_round
from app.routes.auth_utils import permission_required, apply_device_tenant_scope, can_access_device, get_current_authenticated_user
from app.utils_time import now_ist, safe_isoformat
from .common import internal_error_response, validate_id_range

logger = logging.getLogger(__name__)
gis_bp = Blueprint("network_gis", __name__)

# ==============================================================================
# GIS NETWORK DEVICE MAPPING & FIBER PATH MONITORING MODULE
# ==============================================================================

def calculate_haversine_distance(coord1, coord2):
    """Calculate geographic distance in meters between two [lat, lng] points."""
    import math
    try:
        lat1, lon1 = float(coord1[0]), float(coord1[1])
        lat2, lon2 = float(coord2[0]), float(coord2[1])
    except (ValueError, TypeError, IndexError):
        return 0.0

    r = 6371000.0  # Earth radius in meters
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = math.sin(delta_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return r * c


def calculate_total_path_length(coords):
    """Calculate cumulative distance along a sequence of [lat, lng] coordinates in meters."""
    if not coords or len(coords) < 2:
        return 0.0
    total = 0.0
    for i in range(len(coords) - 1):
        try:
            total += calculate_haversine_distance(coords[i], coords[i + 1])
        except Exception:
            pass
    return round(total, 1)


def interpolate_point_along_path(coords, distance_meters):
    """Interpolate [lat, lng] at a given distance along a polyline path."""
    if not coords:
        return None
    if len(coords) == 1 or distance_meters <= 0:
        return coords[0]

    accumulated = 0.0
    for i in range(len(coords) - 1):
        seg_dist = calculate_haversine_distance(coords[i], coords[i + 1])
        if accumulated + seg_dist >= distance_meters:
            remaining = distance_meters - accumulated
            ratio = remaining / seg_dist if seg_dist > 0 else 0.0
            lat = coords[i][0] + (coords[i + 1][0] - coords[i][0]) * ratio
            lng = coords[i][1] + (coords[i + 1][1] - coords[i][1]) * ratio
            return [round(lat, 6), round(lng, 6)]
        accumulated += seg_dist

    return coords[-1]


@gis_bp.route('/gis/summary', methods=['GET'])
@jwt_required()
def get_gis_summary():
    """Retrieve high-level GIS topology, device count, and fiber plant metrics."""
    try:
        dev_q = apply_device_tenant_scope(
            NetworkDevice.query.filter(
                NetworkDevice.is_deleted == False,
                func.lower(NetworkDevice.device_type) != 'service'
            ),
            NetworkDevice,
        )
        devices = dev_q.all()
        scoped_dev_ids_sq = dev_q.with_entities(NetworkDevice.id).subquery()
        total_devices = len(devices)
        mapped_devices = sum(1 for d in devices if d.latitude is not None and d.longitude is not None)
        unmapped_devices = total_devices - mapped_devices

        online_devices = sum(1 for d in devices if d.latitude is not None and (d.status or '').upper() == 'ONLINE')
        offline_devices = sum(1 for d in devices if d.latitude is not None and (d.status or '').upper() in ('OFFLINE', 'DOWN', 'CRITICAL'))
        warning_devices = sum(1 for d in devices if d.latitude is not None and (d.status or '').upper() in ('DEGRADED', 'WARNING', 'SNMP_UNAVAILABLE'))

        routes = apply_device_tenant_scope(FiberRoute.query, FiberRoute).all()
        total_routes = len(routes)
        healthy_routes = sum(1 for r in routes if (r.status or '').upper() == 'HEALTHY')
        cut_routes = sum(1 for r in routes if (r.status or '').upper() == 'CUT')
        degraded_routes = sum(1 for r in routes if (r.status or '').upper() in ('DEGRADED', 'WARNING'))
        
        total_plant_meters = sum(r.total_length_meters or 0.0 for r in routes)
        total_plant_km = round(total_plant_meters / 1000.0, 2)

        junctions = apply_device_tenant_scope(FiberJunction.query, FiberJunction).all()
        total_junctions = len(junctions)
        civil_poles_count = sum(1 for j in junctions if (j.junction_type or '').upper() == 'UTILITY_POLE')
        civil_chambers_count = sum(1 for j in junctions if (j.junction_type or '').upper() == 'UNDERGROUND_CHAMBER')
        passive_boxes_count = total_junctions - civil_poles_count - civil_chambers_count

        # Customer ONUs (total and mapped) scoped to tenant's OLTs
        onu_base = OLTOnu.query.filter(
            OLTOnu.is_deleted == False,
            OLTOnu.olt_id.in_(db.session.query(scoped_dev_ids_sq.c.id))
        )
        total_onus_count = onu_base.count()
        mapped_onus_count = onu_base.filter(
            OLTOnu.latitude.isnot(None),
            OLTOnu.longitude.isnot(None)
        ).count()

        return jsonify({
            'success': True,
            'summary': {
                'total_devices': total_devices,
                'mapped_devices': mapped_devices,
                'unmapped_devices': unmapped_devices,
                'online_devices': online_devices,
                'offline_devices': offline_devices,
                'warning_devices': warning_devices,
                'total_routes': total_routes,
                'healthy_routes': healthy_routes,
                'cut_routes': cut_routes,
                'degraded_routes': degraded_routes,
                'total_plant_meters': round(total_plant_meters, 1),
                'total_plant_km': total_plant_km,
                'total_junctions': total_junctions,
                'passive_boxes_count': passive_boxes_count,
                'civil_poles_count': civil_poles_count,
                'civil_chambers_count': civil_chambers_count,
                'total_onus_count': total_onus_count,
                'mapped_onus_count': mapped_onus_count
            }
        }), 200
    except Exception as e:
        return internal_error_response(e, "Failed to retrieve GIS summary")


@gis_bp.route('/gis/devices', methods=['GET'])
@jwt_required()
def get_gis_devices():
    """Retrieve all network devices for GIS display with optional type and mapped filters."""
    try:
        q = apply_device_tenant_scope(
            NetworkDevice.query.filter(
                NetworkDevice.is_deleted == False,
                func.lower(NetworkDevice.device_type) != 'service'
            ),
            NetworkDevice,
        )
        dev_type = request.args.get('type')
        if dev_type and dev_type.lower() != 'all':
            q = q.filter(func.lower(NetworkDevice.device_type) == dev_type.lower())

        status_filter = request.args.get('status')
        if status_filter and status_filter.upper() != 'ALL':
            q = q.filter(NetworkDevice.status == status_filter.upper())

        mapped_only = request.args.get('mapped_only', 'false').lower() in ('true', '1')
        if mapped_only:
            q = q.filter(NetworkDevice.latitude.isnot(None), NetworkDevice.longitude.isnot(None))

        devices = q.order_by(NetworkDevice.name.asc()).all()

        device_list = []
        for d in devices:
            device_list.append({
                'id': d.id,
                'name': d.name,
                'device_type': (d.device_type or 'olt').lower(),
                'model': d.device_model or d.model or '',
                'vendor': d.vendor or 'SyROtech',
                'ip_address': d.ip_address,
                'status': d.status or 'UNKNOWN',
                'latitude': d.latitude,
                'longitude': d.longitude,
                'is_mapped': bool(d.latitude is not None and d.longitude is not None),
                'location': d.location or '',
                'site': d.site or '',
                'cpu_usage': safe_round(d.cpu_usage, 1),
                'memory_usage': safe_round(d.memory_usage, 1),
                'temperature': safe_round(d.temperature, 1),
                'last_response_time_ms': safe_round(d.last_response_time_ms, 1),
                'uptime_formatted': d.uptime_formatted,
                'total_pon_ports': getattr(d, 'total_pon_ports', 0) or 0,
                'online_onus': getattr(d, 'online_onus', 0) or 0,
                'offline_onus': getattr(d, 'offline_onus', 0) or 0,
                'last_online_at': safe_isoformat(d.last_online_at),
                'last_offline_at': safe_isoformat(d.last_offline_at),
                'notes': d.notes or ''
            })

        # Include mapped and unmapped ONUs if requested
        include_onus = request.args.get('include_onus', 'false').lower() in ('true', '1')
        onu_list = []
        if include_onus:
            all_onus_flag = request.args.get('all_onus', 'false').lower() in ('true', '1')
            scoped_olt_ids_sq = apply_device_tenant_scope(
                NetworkDevice.query.filter(NetworkDevice.is_deleted == False),
                NetworkDevice,
            ).with_entities(NetworkDevice.id).subquery()
            q_onus = OLTOnu.query.filter(
                OLTOnu.is_deleted == False,
                OLTOnu.olt_id.in_(db.session.query(scoped_olt_ids_sq.c.id))
            )
            if not all_onus_flag:
                q_onus = q_onus.filter(
                    OLTOnu.latitude.isnot(None),
                    OLTOnu.longitude.isnot(None)
                )
            onus_q = q_onus.order_by(OLTOnu.name.asc()).all()
            for o in onus_q:
                onu_list.append({
                    'id': o.id,
                    'olt_id': o.olt_id,
                    'olt_name': o.olt.name if o.olt else 'Unknown OLT',
                    'onu_id': f"PON{o.pon_port.port_id if o.pon_port else 1}:{o.onu_index}",
                    'customer_name': o.customer_name or o.name or 'Subscriber',
                    'serial_number': o.serial_number or '',
                    'status': o.status or 'ONLINE',
                    'rx_power_dbm': safe_round(o.rx_power_dbm, 2),
                    'distance_m': o.distance_m,
                    'latitude': o.latitude,
                    'longitude': o.longitude,
                    'is_mapped': bool(o.latitude is not None and o.longitude is not None),
                    'address': o.address or ''
                })

        return jsonify({
            'success': True,
            'total': len(device_list),
            'devices': device_list,
            'onus': onu_list
        }), 200
    except Exception as e:
        return internal_error_response(e, "Failed to retrieve GIS devices")


@gis_bp.route('/gis/devices/<int:device_id>/location', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_device_location(device_id):
    """Update GPS latitude and longitude coordinates for a network device."""
    try:
        device = NetworkDevice.query.filter_by(id=device_id, is_deleted=False).first()
        if not device:
            return jsonify({'error': 'Device not found'}), 404
        if not can_access_device(device):
            return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403

        data = request.get_json() or {}
        lat = data.get('latitude')
        lng = data.get('longitude')

        if lat is not None:
            try:
                lat = float(lat)
                if not (-90.0 <= lat <= 90.0):
                    return jsonify({'error': 'Latitude must be between -90 and 90'}), 400
            except (ValueError, TypeError):
                return jsonify({'error': 'Invalid latitude format'}), 400

        if lng is not None:
            try:
                lng = float(lng)
                if not (-180.0 <= lng <= 180.0):
                    return jsonify({'error': 'Longitude must be between -180 and 180'}), 400
            except (ValueError, TypeError):
                return jsonify({'error': 'Invalid longitude format'}), 400

        device.latitude = lat
        device.longitude = lng
        if 'location' in data:
            device.location = str(data.get('location') or '')[:100]
        if 'site' in data:
            device.site = str(data.get('site') or '')[:100]

        audit = OLTAuditLog(
            user_name=str(get_jwt_identity()) if get_jwt_identity() else 'Admin',
            action='DEVICE_LOCATION_UPDATED',
            olt_id=device.id if device.device_type == 'olt' else None,
            details=f"Updated GIS location coordinates for '{device.name}' to ({lat}, {lng})"
        )
        db.session.add(audit)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f"Location for '{device.name}' updated successfully",
            'device': {
                'id': device.id,
                'name': device.name,
                'latitude': device.latitude,
                'longitude': device.longitude,
                'location': device.location,
                'site': device.site
            }
        }), 200
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to update device location")


@gis_bp.route('/gis/quick-device', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_gis_quick_device():
    """Quickly register a new network hardware device (Router, Switch, Server, OLT) for GIS mapping."""
    try:
        data = request.get_json() or {}
        name = str(data.get('name', '')).strip()
        device_type = str(data.get('device_type', 'router')).strip().lower()
        ip_address = str(data.get('ip_address', '')).strip()

        if not name:
            return jsonify({'error': 'Device name is required'}), 400
        if not ip_address:
            return jsonify({'error': 'IP address is required'}), 400
        if device_type == 'service':
            return jsonify({'error': 'External services cannot be mapped as physical network hardware'}), 400

        cur_user = get_current_authenticated_user()
        caller_tenant = getattr(cur_user, 'tenant_id', None) if cur_user else None

        existing = NetworkDevice.query.filter_by(ip_address=ip_address, tenant_id=caller_tenant, is_deleted=False).first()
        if existing:
            return jsonify({'error': f"Device with IP '{ip_address}' already exists ({existing.name})"}), 409

        lat = data.get('latitude')
        lng = data.get('longitude')
        if lat is not None and lng is not None:
            lat = float(lat)
            lng = float(lng)

        new_device = NetworkDevice(
            name=name,
            device_type=device_type,
            ip_address=ip_address,
            vendor=str(data.get('vendor') or ('MikroTik' if 'router' in device_type else 'SyROtech')).strip(),
            model=str(data.get('model') or ('CCR' if 'router' in device_type else '')).strip(),
            latitude=lat,
            longitude=lng,
            location=str(data.get('location', '')).strip(),
            site=str(data.get('site', '')).strip(),
            tenant_id=caller_tenant,
            status='ONLINE',
            last_response_time_ms=12.0
        )
        db.session.add(new_device)
        db.session.commit()

        audit = OLTAuditLog(
            user_name=str(get_jwt_identity()) if get_jwt_identity() else 'Admin',
            action='GIS_DEVICE_REGISTERED',
            details=f"Registered new {device_type.upper()} '{name}' ({ip_address}) for GIS mapping"
        )
        db.session.add(audit)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f"Device '{name}' registered successfully",
            'device': new_device.to_dict()
        }), 201
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to register GIS network device")


@gis_bp.route('/gis/onus/<int:onu_id>/location', methods=['PUT', 'POST'])
@jwt_required()
@permission_required('network:write')
def update_onu_location(onu_id):
    """Update GPS latitude and longitude coordinates for an ONU/subscriber."""
    try:
        onu = OLTOnu.query.filter_by(id=onu_id, is_deleted=False).first()
        if not onu:
            return jsonify({'error': 'ONU not found'}), 404
        if onu.olt and not can_access_device(onu.olt):
            return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403

        data = request.get_json() or {}
        if data.get('unmap') or (data.get('latitude') is None and data.get('longitude') is None and 'unmap' in data):
            onu.latitude = None
            onu.longitude = None
            db.session.commit()
            return jsonify({
                'success': True,
                'message': f"Location for ONU '{onu.customer_name or onu.serial_number}' removed successfully",
                'onu': {
                    'id': onu.id,
                    'latitude': None,
                    'longitude': None,
                    'address': onu.address
                }
            }), 200

        lat = data.get('latitude')
        lng = data.get('longitude')

        if lat is not None:
            try:
                lat = float(lat)
                if not (-90.0 <= lat <= 90.0):
                    return jsonify({'error': 'Latitude must be between -90 and 90'}), 400
            except (ValueError, TypeError):
                return jsonify({'error': 'Invalid latitude format'}), 400

        if lng is not None:
            try:
                lng = float(lng)
                if not (-180.0 <= lng <= 180.0):
                    return jsonify({'error': 'Longitude must be between -180 and 180'}), 400
            except (ValueError, TypeError):
                return jsonify({'error': 'Invalid longitude format'}), 400

        onu.latitude = lat
        onu.longitude = lng
        if 'address' in data:
            onu.address = str(data.get('address') or '')[:255]

        db.session.commit()

        return jsonify({
            'success': True,
            'message': f"Location for ONU '{onu.customer_name or onu.serial_number}' updated successfully",
            'onu': {
                'id': onu.id,
                'latitude': onu.latitude,
                'longitude': onu.longitude,
                'address': onu.address
            }
        }), 200
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to update ONU location")


@gis_bp.route('/gis/devices/<int:onu_id>/onu-location', methods=['PUT', 'POST'])
@jwt_required()
@permission_required('network:write')
def update_device_onu_location_alias(onu_id):
    """URL route alias for updating ONU location coordinates from GIS map."""
    return update_onu_location(onu_id)


@gis_bp.route('/gis/fiber-routes', methods=['GET'])
@jwt_required()
def get_gis_fiber_routes():
    """Retrieve all registered fiber routes with polyline coordinates and health status."""
    try:
        q = apply_device_tenant_scope(FiberRoute.query, FiberRoute)
        status_filter = request.args.get('status')
        if status_filter and status_filter.upper() != 'ALL':
            q = q.filter(FiberRoute.status == status_filter.upper())

        role_filter = request.args.get('path_role')
        if role_filter and role_filter.upper() != 'ALL':
            q = q.filter(FiberRoute.path_role == role_filter.upper())

        olt_id = request.args.get('olt_id')
        if olt_id:
            try:
                q = q.filter(FiberRoute.olt_id == int(olt_id))
            except ValueError:
                pass

        routes = q.order_by(FiberRoute.created_at.desc()).all()
        return jsonify({
            'success': True,
            'total': len(routes),
            'items': [r.to_dict() for r in routes]
        }), 200
    except Exception as e:
        return internal_error_response(e, "Failed to retrieve fiber routes")


@gis_bp.route('/gis/fiber-routes', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_gis_fiber_route():
    """Create a new optical fiber route with vector coordinates."""
    try:
        data = request.get_json() or {}
        name = (data.get('name') or '').strip()
        if not name:
            return jsonify({'error': 'Route name is required'}), 400

        route_code = (data.get('route_code') or '').strip()
        if not route_code:
            route_code = f"FR-{uuid.uuid4().hex[:6].upper()}"

        existing = FiberRoute.query.filter_by(route_code=route_code).first()
        if existing:
            return jsonify({'error': f"Route code '{route_code}' already exists"}), 400

        path_coords = data.get('path_coordinates') or []
        if isinstance(path_coords, str):
            try:
                path_coords = json.loads(path_coords)
            except Exception:
                path_coords = []

        total_length = data.get('total_length_meters')
        if not total_length and path_coords:
            total_length = calculate_total_path_length(path_coords)
        else:
            try:
                total_length = float(total_length or 0.0)
            except (ValueError, TypeError):
                total_length = 0.0

        cur_user = get_current_authenticated_user()
        caller_tenant = getattr(cur_user, 'tenant_id', None) if cur_user else None

        new_route = FiberRoute(
            tenant_id=caller_tenant,
            route_code=route_code,
            name=name,
            start_device_id=data.get('start_device_id'),
            end_device_id=data.get('end_device_id'),
            start_junction_id=data.get('start_junction_id'),
            end_junction_id=data.get('end_junction_id'),
            cable_type=str(data.get('cable_type') or '24F'),
            fiber_core_count=int(data.get('fiber_core_count') or 24),
            used_cores_count=int(data.get('used_cores_count') or 1),
            installation_type=str(data.get('installation_type') or 'AERIAL'),
            path_role=str(data.get('path_role') or 'PRIMARY'),
            geojson_path=json.dumps(path_coords),
            total_length_meters=total_length,
            status=str(data.get('status') or 'HEALTHY'),
            optical_attenuation_db=float(data.get('optical_attenuation_db') or 0.0),
            color=str(data.get('color') or '#10b981'),
            olt_id=data.get('olt_id'),
            pon_port_id=data.get('pon_port_id'),
            notes=str(data.get('notes') or '')
        )

        db.session.add(new_route)
        db.session.commit()

        audit = OLTAuditLog(
            user_name=str(get_jwt_identity()) if get_jwt_identity() else 'Admin',
            action='FIBER_ROUTE_CREATED',
            olt_id=new_route.olt_id,
            details=f"Created fiber route '{new_route.name}' ({new_route.route_code}) - Length: {new_route.total_length_meters}m"
        )
        db.session.add(audit)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f"Fiber route '{new_route.name}' created successfully",
            'route': new_route.to_dict()
        }), 201
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to create fiber route")


@gis_bp.route('/gis/fiber-routes/<int:route_id>', methods=['GET'])
@jwt_required()
def get_single_gis_fiber_route(route_id):
    """Retrieve details for a single fiber route."""
    try:
        route = FiberRoute.query.get_or_404(route_id)
        if not can_access_device(route):
            return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
        return jsonify({'success': True, 'route': route.to_dict()}), 200
    except Exception as e:
        return internal_error_response(e, "Failed to retrieve fiber route details")


@gis_bp.route('/gis/fiber-routes/<int:route_id>', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_gis_fiber_route(route_id):
    """Update details, coordinates, or status of an existing fiber route."""
    try:
        route = FiberRoute.query.get_or_404(route_id)
        if not can_access_device(route):
            return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
        data = request.get_json() or {}

        if 'name' in data and data.get('name'):
            route.name = str(data.get('name')).strip()
        if 'cable_type' in data:
            route.cable_type = str(data.get('cable_type'))
        if 'fiber_core_count' in data:
            route.fiber_core_count = int(data.get('fiber_core_count') or 24)
        if 'used_cores_count' in data:
            route.used_cores_count = int(data.get('used_cores_count') or 1)
        if 'installation_type' in data:
            route.installation_type = str(data.get('installation_type'))
        if 'path_role' in data:
            route.path_role = str(data.get('path_role'))
        if 'status' in data:
            route.status = str(data.get('status'))
        if 'optical_attenuation_db' in data:
            route.optical_attenuation_db = float(data.get('optical_attenuation_db') or 0.0)
        if 'fault_distance_meters' in data:
            route.fault_distance_meters = float(data.get('fault_distance_meters')) if data.get('fault_distance_meters') is not None else None
        if 'color' in data:
            route.color = str(data.get('color'))
        if 'start_device_id' in data:
            route.start_device_id = data.get('start_device_id')
        if 'end_device_id' in data:
            route.end_device_id = data.get('end_device_id')
        if 'start_junction_id' in data:
            route.start_junction_id = data.get('start_junction_id')
        if 'end_junction_id' in data:
            route.end_junction_id = data.get('end_junction_id')
        if 'olt_id' in data:
            route.olt_id = data.get('olt_id')
        if 'pon_port_id' in data:
            route.pon_port_id = data.get('pon_port_id')
        if 'notes' in data:
            route.notes = str(data.get('notes') or '')

        if 'path_coordinates' in data:
            coords = data.get('path_coordinates') or []
            if isinstance(coords, str):
                try:
                    coords = json.loads(coords)
                except Exception:
                    coords = []
            route.geojson_path = json.dumps(coords)
            route.total_length_meters = calculate_total_path_length(coords)
        elif 'total_length_meters' in data and data.get('total_length_meters') is not None:
            route.total_length_meters = float(data.get('total_length_meters'))

        db.session.commit()

        audit = OLTAuditLog(
            user_name=str(get_jwt_identity()) if get_jwt_identity() else 'Admin',
            action='FIBER_ROUTE_UPDATED',
            olt_id=route.olt_id,
            details=f"Updated fiber route '{route.name}' ({route.route_code}) - Status: {route.status}"
        )
        db.session.add(audit)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f"Fiber route '{route.name}' updated successfully",
            'route': route.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to update fiber route")


@gis_bp.route('/gis/fiber-routes/<int:route_id>', methods=['DELETE'])
@jwt_required()
@permission_required('network:write')
def delete_gis_fiber_route(route_id):
    """Delete a fiber route record."""
    try:
        route = FiberRoute.query.get_or_404(route_id)
        if not can_access_device(route):
            return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
        r_name = route.name
        r_code = route.route_code
        db.session.delete(route)
        db.session.commit()

        audit = OLTAuditLog(
            user_name=str(get_jwt_identity()) if get_jwt_identity() else 'Admin',
            action='FIBER_ROUTE_DELETED',
            details=f"Deleted fiber route '{r_name}' ({r_code})"
        )
        db.session.add(audit)
        db.session.commit()

        return jsonify({'success': True, 'message': f"Fiber route '{r_name}' deleted successfully"}), 200
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to delete fiber route")


@gis_bp.route('/gis/fiber-junctions', methods=['GET'])
@jwt_required()
def get_gis_fiber_junctions():
    """Retrieve all splitters, joint closures, and fiber distribution nodes."""
    try:
        junctions = apply_device_tenant_scope(FiberJunction.query, FiberJunction).order_by(FiberJunction.created_at.desc()).all()
        return jsonify({
            'success': True,
            'total': len(junctions),
            'items': [j.to_dict() for j in junctions]
        }), 200
    except Exception as e:
        return internal_error_response(e, "Failed to retrieve fiber junctions")


@gis_bp.route('/gis/fiber-junctions', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_gis_fiber_junction():
    """Create a new optical joint closure or optical splitter node."""
    try:
        data = request.get_json() or {}
        name = (data.get('name') or '').strip()
        if not name:
            return jsonify({'error': 'Junction name is required'}), 400

        lat = data.get('latitude')
        lng = data.get('longitude')
        if lat is None or lng is None:
            return jsonify({'error': 'Latitude and longitude coordinates are required'}), 400

        try:
            lat = float(lat)
            lng = float(lng)
        except (ValueError, TypeError):
            return jsonify({'error': 'Invalid numeric coordinates'}), 400

        junction_code = (data.get('junction_code') or '').strip()
        if not junction_code:
            junction_code = f"FJ-{uuid.uuid4().hex[:6].upper()}"

        existing = FiberJunction.query.filter_by(junction_code=junction_code).first()
        if existing:
            return jsonify({'error': f"Junction code '{junction_code}' already exists"}), 400

        cur_user = get_current_authenticated_user()
        caller_tenant = getattr(cur_user, 'tenant_id', None) if cur_user else None

        new_junc = FiberJunction(
            tenant_id=caller_tenant,
            junction_code=junction_code,
            name=name,
            junction_type=str(data.get('junction_type') or 'JOINT_CLOSURE'),
            latitude=lat,
            longitude=lng,
            address=str(data.get('address') or '')[:255],
            capacity_ports=int(data.get('capacity_ports') or 8),
            used_ports=int(data.get('used_ports') or 0),
            status=str(data.get('status') or 'ACTIVE'),
            notes=str(data.get('notes') or '')
        )

        db.session.add(new_junc)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f"Junction '{new_junc.name}' created successfully",
            'junction': new_junc.to_dict()
        }), 201
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to create fiber junction")


@gis_bp.route('/gis/fiber-junctions/<int:junction_id>', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_gis_fiber_junction(junction_id):
    """Update details of a joint closure or splitter node."""
    try:
        junc = FiberJunction.query.get_or_404(junction_id)
        if not can_access_device(junc):
            return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
        data = request.get_json() or {}

        if 'name' in data and data.get('name'):
            junc.name = str(data.get('name')).strip()
        if 'junction_type' in data:
            junc.junction_type = str(data.get('junction_type'))
        if 'latitude' in data and data.get('latitude') is not None:
            junc.latitude = float(data.get('latitude'))
        if 'longitude' in data and data.get('longitude') is not None:
            junc.longitude = float(data.get('longitude'))
        if 'address' in data:
            junc.address = str(data.get('address') or '')[:255]
        if 'capacity_ports' in data:
            junc.capacity_ports = int(data.get('capacity_ports') or 8)
        if 'used_ports' in data:
            junc.used_ports = int(data.get('used_ports') or 0)
        if 'status' in data:
            junc.status = str(data.get('status'))
        if 'notes' in data:
            junc.notes = str(data.get('notes') or '')

        db.session.commit()
        return jsonify({
            'success': True,
            'message': f"Junction '{junc.name}' updated successfully",
            'junction': junc.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to update fiber junction")


@gis_bp.route('/gis/fiber-junctions/<int:junction_id>', methods=['DELETE'])
@jwt_required()
@permission_required('network:write')
def delete_gis_fiber_junction(junction_id):
    """Delete a joint closure or splitter node."""
    try:
        junc = FiberJunction.query.get_or_404(junction_id)
        if not can_access_device(junc):
            return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
        j_name = junc.name
        db.session.delete(junc)
        db.session.commit()
        return jsonify({'success': True, 'message': f"Junction '{j_name}' deleted successfully"}), 200
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to delete fiber junction")


@gis_bp.route('/gis/batch-import', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def batch_import_gis_data():
    """
    Ingest surveyed geographic features (KML/GeoJSON) into GIS topology.
    Creates FiberRoute records for LineStrings and FiberJunction/Civil records for Points.
    """
    try:
        data = request.get_json() or {}
        features = data.get('features') or []
        if not features and data.get('type') == 'FeatureCollection':
            features = data.get('features', [])

        if not features:
            return jsonify({'error': 'No features provided for import'}), 400

        imported_routes = 0
        imported_junctions = 0

        for f in features:
            geom = f.get('geometry') or {}
            props = f.get('properties') or {}
            geom_type = (geom.get('type') or '').upper()
            coords = geom.get('coordinates') or []

            if geom_type == 'LINESTRING' and len(coords) >= 2:
                norm_coords = []
                for pt in coords:
                    if len(pt) >= 2:
                        norm_coords.append([float(pt[1]), float(pt[0])])

                if len(norm_coords) >= 2:
                    route_name = props.get('name') or props.get('route_name') or f"Surveyed Route {uuid.uuid4().hex[:6].upper()}"
                    route_code = props.get('route_code') or f"FR-{uuid.uuid4().hex[:6].upper()}"
                    cable_type = props.get('cable_type') or '24F'
                    inst_type = props.get('installation_type') or 'AERIAL'
                    path_role = props.get('path_role') or 'DISTRIBUTION'
                    length_m = calculate_total_path_length(norm_coords)

                    existing_route = FiberRoute.query.filter_by(route_code=route_code).first()
                    if existing_route:
                        route_code = f"FR-{uuid.uuid4().hex[:6].upper()}"

                    new_route = FiberRoute(
                        tenant_id=getattr(get_current_authenticated_user(), 'tenant_id', None),
                        route_code=route_code,
                        name=route_name,
                        cable_type=cable_type,
                        installation_type=inst_type,
                        path_role=path_role,
                        geojson_path=json.dumps(norm_coords),
                        total_length_meters=length_m,
                        status='HEALTHY',
                        color='#10b981',
                        notes=str(props.get('notes') or 'Imported from GIS survey')
                    )
                    db.session.add(new_route)
                    imported_routes += 1

            elif geom_type == 'POINT' and len(coords) >= 2:
                lat = float(coords[1])
                lng = float(coords[0])
                node_name = props.get('name') or props.get('node_name') or f"Node {uuid.uuid4().hex[:6].upper()}"
                node_code = props.get('junction_code') or f"FJ-{uuid.uuid4().hex[:6].upper()}"
                raw_type = (props.get('junction_type') or props.get('type') or 'JOINT_CLOSURE').upper()

                if 'POLE' in raw_type:
                    j_type = 'UTILITY_POLE'
                elif 'CHAMBER' in raw_type or 'MANHOLE' in raw_type:
                    j_type = 'UNDERGROUND_CHAMBER'
                elif 'FAT' in raw_type:
                    j_type = 'FAT_BOX'
                elif '1:4' in raw_type or 'SPLITTER_1_4' in raw_type:
                    j_type = 'SPLITTER_1_4'
                elif '1:8' in raw_type or 'SPLITTER_1_8' in raw_type:
                    j_type = 'SPLITTER_1_8'
                elif '1:16' in raw_type or 'SPLITTER_1_16' in raw_type:
                    j_type = 'SPLITTER_1_16'
                elif '1:32' in raw_type or 'SPLITTER_1_32' in raw_type:
                    j_type = 'SPLITTER_1_32'
                elif 'ODF' in raw_type:
                    j_type = 'ODF'
                else:
                    j_type = 'JOINT_CLOSURE'

                existing_junc = FiberJunction.query.filter_by(junction_code=node_code).first()
                if existing_junc:
                    node_code = f"FJ-{uuid.uuid4().hex[:6].upper()}"

                new_junc = FiberJunction(
                    tenant_id=getattr(get_current_authenticated_user(), 'tenant_id', None),
                    junction_code=node_code,
                    name=node_name,
                    junction_type=j_type,
                    latitude=lat,
                    longitude=lng,
                    address=str(props.get('address') or '')[:255],
                    capacity_ports=int(props.get('capacity_ports') or (8 if 'SPLITTER' in j_type or 'FAT' in j_type else 0)),
                    used_ports=int(props.get('used_ports') or 0),
                    status='ACTIVE',
                    notes=str(props.get('notes') or 'Imported from GIS survey')
                )
                db.session.add(new_junc)
                imported_junctions += 1

        db.session.commit()

        return jsonify({
            'success': True,
            'imported_routes': imported_routes,
            'imported_junctions': imported_junctions,
            'message': f"Successfully imported {imported_routes} fiber routes and {imported_junctions} nodes"
        }), 201
    except Exception as e:
        db.session.rollback()
        return internal_error_response(e, "Failed to batch import GIS survey data")


@gis_bp.route('/gis/fiber-cut-analysis', methods=['GET'])
@jwt_required()
def analyze_fiber_cuts():
    """
    Automated Fiber Cut & Optical Loss Correlation Engine:
    Correlates OLT PON port telemetry, multi-ONU LOS (Loss of Signal) vs Dying Gasp,
    identifies severed optical paths, estimates distance to cut, and maps affected coordinates.
    """
    try:
        olts = apply_device_tenant_scope(
            NetworkDevice.query.filter_by(device_type='olt', is_deleted=False),
            NetworkDevice,
        ).all()
        incidents = []
        active_cuts_count = 0
        degraded_count = 0

        all_routes = apply_device_tenant_scope(FiberRoute.query, FiberRoute).all()
        routes_by_olt_pon = {}
        for r in all_routes:
            if r.olt_id and r.pon_port_id:
                routes_by_olt_pon[(r.olt_id, r.pon_port_id)] = r
            elif r.olt_id:
                routes_by_olt_pon[(r.olt_id, None)] = r

        for olt in olts:
            for pon in olt.pon_ports:
                onus = [o for o in pon.onus if not o.is_deleted]
                if not onus:
                    continue

                total_onus = len(onus)
                offline_onus = [o for o in onus if (o.status or '').upper() in ('OFFLINE', 'DOWN', 'LOS')]
                
                # Filter for Loss of Signal (optical severed) vs Dying Gasp (power off)
                los_onus = [
                    o for o in offline_onus 
                    if (o.status or '').upper() == 'LOS' or (o.offline_reason or '').upper() == 'LOS'
                ]
                dying_gasp_onus = [
                    o for o in offline_onus 
                    if 'DYING' in (o.offline_reason or '').upper() or 'POWER' in (o.offline_reason or '').upper()
                ]

                # Critical cut criteria: Multiple ONUs in LOS state (not dying gasp)
                # or >= 50% of the port in LOS
                is_cut = False
                if len(los_onus) >= 2 or (total_onus >= 2 and len(los_onus) >= max(1, total_onus // 2)):
                    is_cut = True

                if is_cut:
                    active_cuts_count += 1
                    # Smallest loop distance is closest to the OLT, indicating minimum distance to cut
                    valid_distances = [o.distance_m for o in los_onus if o.distance_m and o.distance_m > 0]
                    est_distance_m = min(valid_distances) if valid_distances else 0

                    correlated_route = routes_by_olt_pon.get((olt.id, pon.id)) or routes_by_olt_pon.get((olt.id, None))
                    est_gps = None

                    if correlated_route:
                        # Auto-update route status if cut detected
                        if correlated_route.status != 'CUT':
                            correlated_route.status = 'CUT'
                            correlated_route.fault_distance_meters = est_distance_m
                            db.session.commit()

                        path_coords = json.loads(correlated_route.geojson_path or '[]')
                        if path_coords and est_distance_m > 0:
                            est_gps = interpolate_point_along_path(path_coords, est_distance_m)

                    incidents.append({
                        'id': f"CUT-{olt.id}-{pon.id}",
                        'type': 'FIBER_CUT',
                        'severity': 'CRITICAL',
                        'olt_id': olt.id,
                        'olt_name': olt.name,
                        'pon_port_id': pon.id,
                        'pon_name': pon.name or f"PON {pon.port_id}",
                        'total_onus': total_onus,
                        'los_onus_count': len(los_onus),
                        'dying_gasp_count': len(dying_gasp_onus),
                        'estimated_cut_distance_m': est_distance_m,
                        'estimated_gps_point': est_gps,
                        'route_code': correlated_route.route_code if correlated_route else None,
                        'route_name': correlated_route.name if correlated_route else None,
                        'cable_type': correlated_route.cable_type if correlated_route else 'Unknown',
                        'diagnostic_message': (
                            f"Fiber cut detected on {olt.name} {pon.name or f'PON {pon.port_id}'}. "
                            f"{len(los_onus)} of {total_onus} ONUs experiencing optical Loss of Signal (LOS) "
                            f"without power-down packets (Dying Gasp). Estimated fault break at ~{est_distance_m}m."
                        ),
                        'recommended_action': "Dispatch optical field technician with OTDR to locate break point."
                    })

                # Check for high attenuation / optical degradation on active ONUs
                degraded_onus = [
                    o for o in onus 
                    if o.status == 'ONLINE' and o.rx_power_dbm is not None and o.rx_power_dbm < -27.0
                ]
                if degraded_onus and not is_cut:
                    degraded_count += 1
                    incidents.append({
                        'id': f"DEG-{olt.id}-{pon.id}",
                        'type': 'OPTICAL_DEGRADATION',
                        'severity': 'WARNING',
                        'olt_id': olt.id,
                        'olt_name': olt.name,
                        'pon_port_id': pon.id,
                        'pon_name': pon.name or f"PON {pon.port_id}",
                        'degraded_onus_count': len(degraded_onus),
                        'min_rx_power_dbm': min(o.rx_power_dbm for o in degraded_onus),
                        'diagnostic_message': (
                            f"High optical attenuation detected on {pon.name or f'PON {pon.port_id}'}. "
                            f"{len(degraded_onus)} ONUs operating below -27.0 dBm threshold. "
                            f"Possible macrobend, dirty connector, or degrading splitter."
                        ),
                        'recommended_action': "Inspect patch cords and clean optical connectors at distribution box."
                    })

        return jsonify({
            'success': True,
            'active_cuts_count': active_cuts_count,
            'degraded_count': degraded_count,
            'incidents': incidents,
            'analyzed_at': safe_isoformat(now_ist())
        }), 200
    except Exception as e:
        return internal_error_response(e, "Failed to analyze fiber cuts")


