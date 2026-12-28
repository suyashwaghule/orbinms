"""IPAM Pools, SubPools, and Allocation routes (extracted domain blueprint)."""

import ipaddress
import logging
from datetime import datetime
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from app import db, limiter
from app.models_network import IPPool, IPSubPool, IPAllocation
from app.routes.auth_utils import permission_required, apply_device_tenant_scope, can_access_device, get_current_authenticated_user
from app.utils_time import safe_isoformat
from .common import validate_id_range

logger = logging.getLogger(__name__)
ipam_bp = Blueprint("network_ipam", __name__)

def _current_tenant_id():
    u = get_current_authenticated_user()
    return getattr(u, 'tenant_id', None) if u else None


def _check_pool_access(pool):
    if not can_access_device(pool):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    return None


@ipam_bp.route('/ipam/pools', methods=['GET'])
@jwt_required()
def get_ip_pools():
    pools = apply_device_tenant_scope(IPPool.query, IPPool).all()
    return jsonify([p.to_dict() for p in pools])

@ipam_bp.route('/ipam/pools', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_ip_pool():
    data = request.get_json(silent=True) or {}
    import ipaddress
    cidr = data.get('cidr', '').strip()
    try:
        net = ipaddress.ip_network(cidr)
        total_ips = net.num_addresses
    except Exception:
        total_ips = 254

    pool = IPPool(
        name=data.get('name'),
        cidr=cidr,
        gateway=data.get('gateway'),
        type=data.get('pool_type', 'public'),
        total_ips=total_ips,
        used_ips=0,
        description=data.get('description'),
        tenant_id=_current_tenant_id(),
    )
    db.session.add(pool)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] create_ip_pool commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create IP pool'}), 500
    return jsonify(pool.to_dict()), 201

@ipam_bp.route('/ipam/pools/<int:id>', methods=['GET'])
@jwt_required()
def get_ip_pool(id):
    """Retrieve single IP pool by ID."""
    pool = IPPool.query.get_or_404(id)
    denied = _check_pool_access(pool)
    if denied:
        return denied
    return jsonify(pool.to_dict()), 200

@ipam_bp.route('/ipam/pools/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_ip_pool(id):
    """Update IP pool attributes."""
    pool = IPPool.query.get_or_404(id)
    denied = _check_pool_access(pool)
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    if 'name' in data and data['name']:
        pool.name = data['name'].strip()
    if 'cidr' in data and data['cidr']:
        cidr = data['cidr'].strip()
        pool.cidr = cidr
        try:
            import ipaddress
            net = ipaddress.ip_network(cidr, strict=False)
            pool.total_ips = net.num_addresses
        except Exception:
            pass
    if 'gateway' in data:
        pool.gateway = data['gateway'].strip() if data['gateway'] else None
    if 'pool_type' in data:
        pool.type = data['pool_type']
    elif 'type' in data:
        pool.type = data['type']
    if 'description' in data:
        pool.description = data['description']
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] update_ip_pool commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update IP pool'}), 500
    return jsonify(pool.to_dict()), 200

@ipam_bp.route('/ipam/pools/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('network:write')
def delete_ip_pool(id):
    """Safely decommission and delete an IP pool if unused."""
    pool = IPPool.query.get_or_404(id)
    denied = _check_pool_access(pool)
    if denied:
        return denied
    active_allocs = IPAllocation.query.filter_by(pool_id=pool.id, status='active').count()
    if active_allocs > 0:
        return jsonify({'error': f'Cannot delete pool with {active_allocs} active allocations. Release allocated IPs first.'}), 400
    try:
        IPAllocation.query.filter_by(pool_id=pool.id).delete()
        IPSubPool.query.filter_by(pool_id=pool.id).delete()
        db.session.delete(pool)
        db.session.commit()
        return jsonify({'success': True, 'message': 'IP pool deleted successfully'}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting IP pool #{id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete IP pool'}), 500

@ipam_bp.route('/ipam/pools/<int:id>/ips', methods=['GET'])
@jwt_required()
def get_ip_pool_ips(id):
    """List all individual host IPs in a parent pool, detailing sub-pool mapping & allocations."""
    import ipaddress
    pool = IPPool.query.get_or_404(id)
    denied = _check_pool_access(pool)
    if denied:
        return denied
    try:
        net = ipaddress.ip_network(pool.cidr, strict=False)
    except Exception as e:
        return jsonify({'error': str(e)}), 400

    sub_pools = IPSubPool.query.filter_by(pool_id=pool.id).all()
    sub_nets = []
    for sp in sub_pools:
        try:
            sub_nets.append({
                'sub_pool': sp,
                'network': ipaddress.ip_network(sp.cidr, strict=False)
            })
        except Exception:
            pass

    allocations = IPAllocation.query.filter_by(pool_id=pool.id).all()
    alloc_map = {a.ip_address: a for a in allocations if a.status in ('active', 'reserved')}

    gateway_ip = pool.gateway.strip() if pool.gateway else None
    
    # Generate host IPs (cap at 2048 for extremely large blocks)
    if net.prefixlen < 21:
        hosts = list(net.hosts())[:2048]
    else:
        hosts = list(net.hosts()) if net.prefixlen < 31 else list(net)

    ip_list = []
    sub_pool_ip_count = 0
    direct_assigned_count = 0

    for host in hosts:
        ip_str = str(host)
        alloc = alloc_map.get(ip_str)
        is_gw = (ip_str == gateway_ip)

        # Check if IP falls inside any sub-pool
        matched_sp = None
        for sn in sub_nets:
            if host in sn['network']:
                matched_sp = sn['sub_pool']
                break

        if matched_sp:
            sub_pool_ip_count += 1
            status = 'sub_pool_allocated'
            if alloc:
                assigned_to = alloc.assigned_to or alloc.customer_name or 'Assigned in Sub-Pool'
                device_type = alloc.device_type or matched_sp.purpose or 'Device'
                description = alloc.description or ''
                alloc_status = alloc.status
            else:
                assigned_to = f"Carved into {matched_sp.name}"
                device_type = matched_sp.purpose or 'Sub-Pool Host'
                description = f"Sub-pool range {matched_sp.cidr}"
                alloc_status = 'sub_pool_free'

            ip_list.append({
                'ip_address': ip_str,
                'status': status,
                'alloc_status': alloc_status,
                'in_sub_pool': True,
                'sub_pool_id': matched_sp.id,
                'sub_pool_name': matched_sp.name,
                'sub_pool_cidr': matched_sp.cidr,
                'sub_pool_purpose': matched_sp.purpose or 'General',
                'assigned_to': assigned_to,
                'device_type': device_type,
                'description': description,
                'allocation_id': alloc.id if alloc else None,
                'is_gateway': is_gw
            })
        elif alloc:
            direct_assigned_count += 1
            ip_list.append({
                'ip_address': ip_str,
                'status': 'direct_allocated',
                'alloc_status': alloc.status,
                'in_sub_pool': False,
                'sub_pool_id': None,
                'sub_pool_name': None,
                'sub_pool_cidr': None,
                'sub_pool_purpose': None,
                'assigned_to': alloc.assigned_to or alloc.customer_name or 'Allocated',
                'device_type': alloc.device_type or 'Customer',
                'description': alloc.description or '',
                'allocation_id': alloc.id,
                'is_gateway': is_gw
            })
        elif is_gw:
            ip_list.append({
                'ip_address': ip_str,
                'status': 'gateway',
                'alloc_status': 'gateway',
                'in_sub_pool': False,
                'sub_pool_id': None,
                'sub_pool_name': None,
                'sub_pool_cidr': None,
                'sub_pool_purpose': None,
                'assigned_to': 'Parent Pool Default Gateway',
                'device_type': 'Gateway',
                'description': f'Default gateway for {pool.name}',
                'allocation_id': None,
                'is_gateway': True
            })
        else:
            ip_list.append({
                'ip_address': ip_str,
                'status': 'available',
                'alloc_status': 'available',
                'in_sub_pool': False,
                'sub_pool_id': None,
                'sub_pool_name': None,
                'sub_pool_cidr': None,
                'sub_pool_purpose': None,
                'assigned_to': '',
                'device_type': '',
                'description': '',
                'allocation_id': None,
                'is_gateway': False
            })

    return jsonify({
        'pool': pool.to_dict(),
        'sub_pools': [sp.to_dict() for sp in sub_pools],
        'ips': ip_list,
        'total_hosts': len(hosts),
        'sub_pool_hosts': sub_pool_ip_count,
        'in_sub_pools': sub_pool_ip_count,
        'direct_assigned_hosts': direct_assigned_count,
        'direct_allocated': direct_assigned_count,
        'available_hosts': sum(1 for item in ip_list if item['status'] == 'available')
    }), 200

# ---------------------------------------------------------------------------
# IPAM Sub-Pools & Purpose Subnets Endpoints
# ---------------------------------------------------------------------------

@ipam_bp.route('/ipam/sub-pools', methods=['GET'])
@jwt_required()
def get_ip_sub_pools():
    """List sub-pools with optional filter by pool_id or purpose."""
    pool_id = request.args.get('pool_id', type=int)
    purpose = request.args.get('purpose')
    scoped_pool_ids = apply_device_tenant_scope(IPPool.query, IPPool).with_entities(IPPool.id).subquery()
    query = IPSubPool.query.filter(IPSubPool.pool_id.in_(db.session.query(scoped_pool_ids.c.id)))
    if pool_id:
        query = query.filter_by(pool_id=pool_id)
    if purpose:
        query = query.filter_by(purpose=purpose)
    sub_pools = query.order_by(IPSubPool.created_at.desc()).all()
    return jsonify([sp.to_dict() for sp in sub_pools]), 200

@ipam_bp.route('/ipam/sub-pools', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def create_ip_sub_pool():
    """Carve out a new sub-pool inside an existing parent IP pool with purpose."""
    import ipaddress
    data = request.get_json(silent=True) or {}
    pool_id = data.get('pool_id')
    name = (data.get('name') or '').strip()
    cidr = (data.get('cidr') or '').strip()
    purpose = (data.get('purpose') or 'General').strip()

    if not pool_id or not name or not cidr:
        return jsonify({'error': 'Parent Pool, Sub-pool Name, and CIDR are required'}), 400

    parent_pool = IPPool.query.get_or_404(pool_id)
    denied = _check_pool_access(parent_pool)
    if denied:
        return denied

    try:
        parent_net = ipaddress.ip_network(parent_pool.cidr, strict=False)
    except Exception:
        return jsonify({'error': f'Parent pool has invalid CIDR: {parent_pool.cidr}'}), 400

    try:
        sub_net = ipaddress.ip_network(cidr, strict=False)
    except Exception as e:
        return jsonify({'error': f'Invalid Sub-pool CIDR "{cidr}": {str(e)}'}), 400

    # Validate that sub_net is a subnet of parent_net
    if not sub_net.subnet_of(parent_net):
        return jsonify({
            'error': f'Subnet {cidr} is not within parent pool CIDR {parent_pool.cidr}. Must be a valid subnet of {parent_pool.cidr}.'
        }), 400

    # Validate no overlap with existing sibling sub-pools
    existing_sub_pools = IPSubPool.query.filter_by(pool_id=parent_pool.id).all()
    for esp in existing_sub_pools:
        try:
            esp_net = ipaddress.ip_network(esp.cidr, strict=False)
            if sub_net.overlaps(esp_net):
                return jsonify({
                    'error': f'Subnet {cidr} overlaps with existing sub-pool "{esp.name}" ({esp.cidr})'
                }), 400
        except Exception:
            pass

    gateway = (data.get('gateway') or '').strip() or None
    vlan_id = data.get('vlan_id')
    try:
        vlan_id = int(vlan_id) if vlan_id is not None and str(vlan_id).strip() != '' else None
    except (ValueError, TypeError):
        vlan_id = None

    # Usable host count: for /31 and /32, num_addresses; for others, num_addresses - 2
    total_ips = sub_net.num_addresses if sub_net.prefixlen >= 31 else max(1, sub_net.num_addresses - 2)

    sub_pool = IPSubPool(
        pool_id=parent_pool.id,
        tenant_id=parent_pool.tenant_id or _current_tenant_id(),
        name=name,
        cidr=str(sub_net),
        purpose=purpose,
        gateway=gateway or (str(list(sub_net.hosts())[0]) if sub_net.prefixlen < 31 else None),
        vlan_id=vlan_id,
        total_ips=total_ips,
        used_ips=0,
        description=data.get('description', '').strip()
    )
    db.session.add(sub_pool)
    db.session.flush()

    # Link any matching existing allocations in parent pool into this sub_pool
    existing_allocs = IPAllocation.query.filter_by(pool_id=parent_pool.id, status='active').all()
    used_count = 0
    for a in existing_allocs:
        try:
            if ipaddress.ip_address(a.ip_address) in sub_net:
                a.sub_pool_id = sub_pool.id
                used_count += 1
        except Exception:
            pass

    sub_pool.used_ips = used_count
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] create_ip_sub_pool commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create sub-pool'}), 500
    return jsonify(sub_pool.to_dict()), 201

@ipam_bp.route('/ipam/sub-pools/<int:id>', methods=['GET'])
@jwt_required()
def get_ip_sub_pool(id):
    """Retrieve single sub-pool details."""
    sub_pool = IPSubPool.query.get_or_404(id)
    denied = _check_pool_access(sub_pool.parent_pool or sub_pool)
    if denied:
        return denied
    return jsonify(sub_pool.to_dict()), 200

@ipam_bp.route('/ipam/sub-pools/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('network:write')
def update_ip_sub_pool(id):
    """Update sub-pool attributes (name, purpose, gateway, vlan, description)."""
    sub_pool = IPSubPool.query.get_or_404(id)
    denied = _check_pool_access(sub_pool.parent_pool or sub_pool)
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    if 'name' in data and data['name']:
        sub_pool.name = data['name'].strip()
    if 'purpose' in data and data['purpose']:
        sub_pool.purpose = data['purpose'].strip()
    if 'gateway' in data:
        sub_pool.gateway = data['gateway'].strip() if data['gateway'] else None
    if 'vlan_id' in data:
        try:
            sub_pool.vlan_id = int(data['vlan_id']) if data['vlan_id'] is not None and str(data['vlan_id']).strip() != '' else None
        except (ValueError, TypeError):
            sub_pool.vlan_id = None
    if 'description' in data:
        sub_pool.description = data['description']
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] update_ip_sub_pool commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update sub-pool'}), 500
    return jsonify(sub_pool.to_dict()), 200

@ipam_bp.route('/ipam/sub-pools/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('network:write')
def delete_ip_sub_pool(id):
    """Delete sub-pool and release or remove its allocations."""
    sub_pool = IPSubPool.query.get_or_404(id)
    denied = _check_pool_access(sub_pool.parent_pool or sub_pool)
    if denied:
        return denied
    try:
        allocs = IPAllocation.query.filter_by(sub_pool_id=sub_pool.id).all()
        for a in allocs:
            if a.status == 'active' and sub_pool.parent_pool and sub_pool.parent_pool.used_ips > 0:
                sub_pool.parent_pool.used_ips -= 1
            db.session.delete(a)
        db.session.delete(sub_pool)
        db.session.commit()
        return jsonify({'success': True, 'message': f'Sub-pool "{sub_pool.name}" deleted successfully'}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting sub-pool #{id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete sub-pool'}), 500

@ipam_bp.route('/ipam/sub-pools/<int:id>/ips', methods=['GET'])
@jwt_required()
def get_sub_pool_ips(id):
    """
    Generate and list all addresses in this sub-pool with explicit distinction between
    network address, broadcast address, gateway, and usable assignable host IPs.
    """
    import ipaddress
    sub_pool = IPSubPool.query.get_or_404(id)
    denied = _check_pool_access(sub_pool.parent_pool or sub_pool)
    if denied:
        return denied
    try:
        sub_net = ipaddress.ip_network(sub_pool.cidr, strict=False)
    except Exception as e:
        return jsonify({'error': str(e)}), 400

    allocations = IPAllocation.query.filter_by(sub_pool_id=sub_pool.id).all()
    alloc_map = {a.ip_address: a for a in allocations if a.status in ('active', 'reserved')}

    gateway_ip = sub_pool.gateway.strip() if sub_pool.gateway else None
    ip_list = []

    prefixlen = sub_net.prefixlen
    net_addr = sub_net.network_address
    bcast_addr = sub_net.broadcast_address if prefixlen < 31 else None

    # For safety on very large parent allocations, cap at 2048
    if prefixlen < 21:
        addrs = list(sub_net)[:2048]
    else:
        addrs = list(sub_net)

    usable_host_count = sub_net.num_addresses
    first_usable_str = str(sub_net.network_address)
    last_usable_str = str(sub_net.broadcast_address)

    subnet_details = {
        'cidr': str(sub_net),
        'netmask': str(sub_net.netmask),
        'prefixlen': prefixlen,
        'network_address': str(net_addr),
        'broadcast_address': str(bcast_addr) if bcast_addr else None,
        'first_usable': first_usable_str,
        'last_usable': last_usable_str,
        'total_addresses': sub_net.num_addresses,
        'usable_addresses': usable_host_count
    }

    assigned_count = 0

    for addr in addrs:
        ip_str = str(addr)
        alloc = alloc_map.get(ip_str)
        is_gw = (ip_str == gateway_ip)
        is_net = (addr == net_addr)
        is_bcast = (bcast_addr is not None and addr == bcast_addr)

        # 1. Active or Reserved Allocation (User-assigned / reserved, including network or broadcast addresses)
        if alloc:
            assigned_count += 1
            exp_date_str = alloc.expiry_date.strftime('%Y-%m-%d') if getattr(alloc, 'expiry_date', None) else None
            days_rem = (alloc.expiry_date.date() - datetime.utcnow().date()).days if getattr(alloc, 'expiry_date', None) else None
            ip_list.append({
                'ip_address': ip_str,
                'status': alloc.status,
                'ip_type': 'NETWORK_BASE' if is_net else ('SUBNET_BROADCAST' if is_bcast else 'USABLE_HOST'),
                'assigned_to': alloc.assigned_to or alloc.customer_name or '',
                'customer_name': alloc.customer_name or '',
                'customer_phone': getattr(alloc, 'customer_phone', None) or '',
                'device_type': alloc.device_type or ('Network ID' if is_net else ('Broadcast' if is_bcast else 'Server')),
                'ccr_name': getattr(alloc, 'ccr_name', None) or getattr(alloc, 'nas_address', None) or '',
                'nas_address': getattr(alloc, 'nas_address', None) or '',
                'description': alloc.description or '',
                'amount': getattr(alloc, 'amount', 0.0) or 0.0,
                'expiry_date': exp_date_str,
                'validity_date': exp_date_str,
                'days_remaining': days_rem,
                'assigned_at': alloc.assigned_at.isoformat() if alloc.assigned_at else None,
                'allocation_id': alloc.id,
                'is_gateway': is_gw,
                'is_network': is_net,
                'is_broadcast': is_bcast,
                'is_usable': True
            })
        # 2. Configured Gateway
        elif is_gw:
            assigned_count += 1
            ip_list.append({
                'ip_address': ip_str,
                'status': 'gateway',
                'ip_type': 'GATEWAY',
                'assigned_to': 'Subnet Default Gateway',
                'customer_name': 'Infrastructure',
                'device_type': 'Gateway',
                'ccr_name': '',
                'nas_address': '',
                'description': f'Default gateway for {sub_pool.name}',
                'amount': 0.0,
                'expiry_date': None,
                'validity_date': None,
                'days_remaining': None,
                'assigned_at': sub_pool.created_at.isoformat() if sub_pool.created_at else None,
                'allocation_id': None,
                'is_gateway': True,
                'is_network': is_net,
                'is_broadcast': is_bcast,
                'is_usable': True
            })
        # 3. Free Available Host (Network and Broadcast addresses are NOT reserved by default; user can select, assign, or reserve)
        else:
            default_dev = 'Network ID' if is_net else ('Broadcast' if is_bcast else '')
            default_desc = f'Subnet base network address for {sub_net}' if is_net else (f'Subnet directed broadcast for {sub_net}' if is_bcast else '')
            ip_list.append({
                'ip_address': ip_str,
                'status': 'available',
                'ip_type': 'NETWORK_BASE' if is_net else ('SUBNET_BROADCAST' if is_bcast else 'USABLE_HOST'),
                'assigned_to': '',
                'customer_name': '',
                'device_type': default_dev,
                'ccr_name': '',
                'nas_address': '',
                'description': default_desc,
                'amount': 0.0,
                'expiry_date': None,
                'validity_date': None,
                'days_remaining': None,
                'assigned_at': None,
                'allocation_id': None,
                'is_gateway': False,
                'is_network': is_net,
                'is_broadcast': is_bcast,
                'is_usable': True
            })

    available_count = max(0, usable_host_count - assigned_count)

    return jsonify({
        'sub_pool': sub_pool.to_dict(),
        'subnet_details': subnet_details,
        'ips': ip_list,
        'total_addresses': sub_net.num_addresses,
        'usable_hosts': usable_host_count,
        'total_hosts': usable_host_count,
        'assigned_hosts': assigned_count,
        'available_hosts': available_count
    }), 200

def sync_customer_static_ip_to_finance(customer_name, customer_phone, ip_address, ccr_name, amount=0.0, expiry_date=None, auto_commit=False):
    """
    Ensure the customer static IP allocation is synchronized into the Finance module (CompanyCustomer).
    If a customer record exists with matching phone or username, update their static_ip, ccr_name, amount, and expiry.
    If not, create a new CompanyCustomer record so it immediately shows up in Customer Collections & Static IP Collections.
    """
    try:
        from app.models_finance import CompanyCustomer
        import re
        import time
        c_name = (customer_name or '').strip()
        c_phone = (customer_phone or '').strip()
        if not c_name:
            return

        clean_phone = re.sub(r'[^0-9]', '', c_phone)
        customer = None
        if clean_phone and len(clean_phone) >= 7:
            customer = CompanyCustomer.query.filter(
                CompanyCustomer.is_deleted == False,
                CompanyCustomer.phone.ilike(f"%{clean_phone[-10:]}%")
            ).first()

        if not customer and c_name:
            customer = CompanyCustomer.query.filter(
                CompanyCustomer.is_deleted == False,
                CompanyCustomer.customer_name.ilike(c_name)
            ).first()

        exp_d = expiry_date.date() if (expiry_date and hasattr(expiry_date, 'date')) else None

        with db.session.begin_nested():
            if customer:
                customer.static_ip = ip_address
                if ccr_name:
                    customer.ccr_name = ccr_name
                if exp_d:
                    customer.expiry_date = exp_d
                if amount and float(amount) > 0:
                    customer.total_amount = float(amount)
            else:
                # Generate clean unique username
                base_user = re.sub(r'[^a-zA-Z0-9]', '_', c_name.lower())[:20].strip('_') or 'cust'
                suffix = clean_phone[-4:] if len(clean_phone) >= 4 else str(int(time.time()))[-4:]
                cand_username = f"{base_user}_{suffix}"
                idx = 1
                while CompanyCustomer.query.filter_by(username=cand_username).first():
                    cand_username = f"{base_user}_{suffix}_{idx}"
                    idx += 1

                customer = CompanyCustomer(
                    username=cand_username,
                    customer_name=c_name,
                    phone=c_phone or 'NA',
                    status='ACTIVE',
                    plan_name='Static IP Broadband',
                    static_ip=ip_address,
                    ccr_name=ccr_name or '',
                    total_amount=float(amount) if amount else 500.0,
                    expiry_date=exp_d,
                    created_from='IPAM Static IP',
                    reseller_lco_name='Company Own (Direct)',
                    paid_status='NOT PAID',
                    area='Main Zone'
                )
                db.session.add(customer)

        if auto_commit:
            db.session.commit()
    except Exception as e:
        logger.error(f"[IPAM SYNC] Error syncing to CompanyCustomer: {e}", exc_info=True)

@ipam_bp.route('/ipam/sub-pools/<int:id>/assign-ip', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def assign_sub_pool_ip(id):
    """Assign or update plain-text information for an individual host IP in this sub-pool."""
    import ipaddress
    sub_pool = IPSubPool.query.get_or_404(id)
    denied = _check_pool_access(sub_pool.parent_pool or sub_pool)
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    ip_addr = (data.get('ip_address') or '').strip()
    assigned_to = (data.get('assigned_to') or '').strip()
    device_type = (data.get('device_type') or 'Server').strip()
    description = (data.get('description') or '').strip()
    status = data.get('status', 'active')
    ccr_name = (data.get('ccr_name') or data.get('nas_address') or '').strip()

    amount = data.get('amount')
    parsed_amount = 0.0
    if amount is not None and str(amount).strip() != '':
        try:
            parsed_amount = float(amount)
        except Exception:
            parsed_amount = 0.0

    customer_phone = (data.get('customer_phone') or data.get('phone') or '').strip()
    validity_date_str = data.get('validity_date') or data.get('expiry_date')
    parsed_expiry = None
    if validity_date_str:
        try:
            parsed_expiry = datetime.strptime(str(validity_date_str)[:10], '%Y-%m-%d')
        except Exception:
            parsed_expiry = None

    if not ip_addr:
        return jsonify({'error': 'IP Address is required'}), 400
    if not assigned_to:
        return jsonify({'error': 'Assigned To (Plain-text info e.g. Server Name / Location) is required'}), 400

    try:
        target_ip = ipaddress.ip_address(ip_addr)
        sub_net = ipaddress.ip_network(sub_pool.cidr, strict=False)
        if target_ip not in sub_net:
            return jsonify({'error': f'IP Address {ip_addr} does not belong to sub-pool CIDR {sub_pool.cidr}'}), 400
    except Exception as e:
        return jsonify({'error': f'Invalid IP Address: {str(e)}'}), 400

    sub_purpose = (getattr(sub_pool, 'purpose', '') or '').lower()
    parent_type = (getattr(sub_pool.parent_pool, 'type', '') or '').lower() if getattr(sub_pool, 'parent_pool', None) else ''
    is_cust = (
        device_type.lower() in ('customer', 'broadband', 'subscriber', 'client', 'static ip') or
        'customer' in sub_purpose or
        'customer' in parent_type
    )

    cust_name = assigned_to if is_cust else None
    cust_phone = customer_phone if is_cust else None
    parsed_amt = parsed_amount if is_cust else 0.0
    parsed_exp = parsed_expiry if is_cust else None

    existing = IPAllocation.query.filter_by(pool_id=sub_pool.pool_id, ip_address=ip_addr).first()
    if existing and existing.status in ('active', 'reserved') and existing.sub_pool_id and existing.sub_pool_id != sub_pool.id:
        return jsonify({'error': f'IP Address {ip_addr} is already allocated in another sub-pool'}), 400

    if existing:
        existing.sub_pool_id = sub_pool.id
        existing.pool_id = sub_pool.pool_id
        existing.tenant_id = sub_pool.tenant_id or (sub_pool.parent_pool.tenant_id if sub_pool.parent_pool else _current_tenant_id())
        existing.assigned_to = assigned_to
        existing.customer_name = cust_name
        existing.customer_phone = cust_phone
        existing.device_type = device_type
        existing.nas_address = ccr_name
        existing.ccr_name = ccr_name
        existing.description = description
        existing.amount = parsed_amt
        existing.expiry_date = parsed_exp
        existing.status = status
        existing.assigned_at = datetime.utcnow()
        alloc = existing
    else:
        alloc = IPAllocation(
            pool_id=sub_pool.pool_id,
            sub_pool_id=sub_pool.id,
            tenant_id=sub_pool.tenant_id or (sub_pool.parent_pool.tenant_id if sub_pool.parent_pool else _current_tenant_id()),
            ip_address=ip_addr,
            customer_name=cust_name,
            customer_phone=cust_phone,
            assigned_to=assigned_to,
            device_type=device_type,
            nas_address=ccr_name,
            ccr_name=ccr_name,
            description=description,
            amount=parsed_amt,
            expiry_date=parsed_exp,
            status=status,
            assigned_at=datetime.utcnow()
        )
        db.session.add(alloc)

    # Sync to Finance CompanyCustomer if Customer assignment or Customer Broadband pool
    sub_purpose = (getattr(sub_pool, 'purpose', '') or '').lower()
    parent_type = (getattr(sub_pool.parent_pool, 'type', '') or '').lower() if getattr(sub_pool, 'parent_pool', None) else ''
    is_cust = (
        device_type.lower() in ('customer', 'broadband', 'subscriber', 'client') or
        'customer' in sub_purpose or
        'customer' in parent_type
    )
    if is_cust:
        sync_customer_static_ip_to_finance(
            customer_name=assigned_to,
            customer_phone=customer_phone,
            ip_address=ip_addr,
            ccr_name=ccr_name,
            amount=parsed_amount,
            expiry_date=parsed_expiry,
            auto_commit=False
        )

    # Recount active allocations for sub_pool and parent pool
    db.session.flush()
    active_in_sub = IPAllocation.query.filter(
        IPAllocation.sub_pool_id == sub_pool.id,
        IPAllocation.status.in_(['active', 'reserved'])
    ).count()
    sub_pool.used_ips = active_in_sub
    if sub_pool.parent_pool:
        active_in_parent = IPAllocation.query.filter(
            IPAllocation.pool_id == sub_pool.parent_pool.id,
            IPAllocation.status.in_(['active', 'reserved'])
        ).count()
        sub_pool.parent_pool.used_ips = active_in_parent

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] assign_sub_pool_ip commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to assign IP address'}), 500
    return jsonify({
        'success': True,
        'message': f'IP {ip_addr} successfully assigned to "{assigned_to}"',
        'allocation': alloc.to_dict()
    }), 200

@ipam_bp.route('/ipam/sub-pools/<int:id>/release-ip/<path:ip>', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def release_sub_pool_ip(id, ip):
    """Release an IP in this sub-pool back to available."""
    sub_pool = IPSubPool.query.get_or_404(id)
    denied = _check_pool_access(sub_pool.parent_pool or sub_pool)
    if denied:
        return denied
    alloc = IPAllocation.query.filter_by(sub_pool_id=sub_pool.id, ip_address=ip.strip()).first()
    if not alloc:
        alloc = IPAllocation.query.filter_by(pool_id=sub_pool.pool_id, ip_address=ip.strip()).first()

    if alloc:
        alloc.status = 'released'
        alloc.assigned_to = ''
        alloc.description = f'Released on {datetime.utcnow().strftime("%Y-%m-%d %H:%M")}'

    db.session.flush()
    active_in_sub = IPAllocation.query.filter(
        IPAllocation.sub_pool_id == sub_pool.id,
        IPAllocation.status.in_(['active', 'reserved'])
    ).count()
    sub_pool.used_ips = max(0, active_in_sub)
    if sub_pool.parent_pool:
        active_in_parent = IPAllocation.query.filter(
            IPAllocation.pool_id == sub_pool.parent_pool.id,
            IPAllocation.status.in_(['active', 'reserved'])
        ).count()
        sub_pool.parent_pool.used_ips = max(0, active_in_parent)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] release_sub_pool_ip commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to release IP'}), 500
    return jsonify({'success': True, 'message': f'IP {ip} released back to available.'}), 200

@ipam_bp.route('/ipam/sub-pools/<int:id>/batch-assign-ips', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def batch_assign_sub_pool_ips(id):
    """Assign one or multiple host IPs in this sub-pool to an OLT, Switch, Server, Customer, or Task."""
    import ipaddress
    sub_pool = IPSubPool.query.get_or_404(id)
    denied = _check_pool_access(sub_pool.parent_pool or sub_pool)
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    ip_addresses = data.get('ip_addresses') or []
    if isinstance(ip_addresses, str):
        ip_addresses = [ip.strip() for ip in ip_addresses.split(',') if ip.strip()]

    if not ip_addresses:
        return jsonify({'error': 'At least one IP address is required for assignment'}), 400

    target_type = (data.get('target_type') or 'Device').strip() # OLT, Switch, Server, Customer, Custom
    target_id = data.get('target_id')
    assigned_to = (data.get('assigned_to') or '').strip()
    device_type = (data.get('device_type') or target_type).strip()
    task_name = (data.get('task_name') or '').strip()
    description = (data.get('description') or '').strip()
    status = data.get('status', 'active')
    ccr_name = (data.get('ccr_name') or data.get('nas_address') or '').strip()

    amount = data.get('amount')
    parsed_amount = 0.0
    if amount is not None and str(amount).strip() != '':
        try:
            parsed_amount = float(amount)
        except Exception:
            parsed_amount = 0.0

    customer_phone = (data.get('customer_phone') or data.get('phone') or '').strip()
    validity_date_str = data.get('validity_date') or data.get('expiry_date')
    parsed_expiry = None
    if validity_date_str:
        try:
            parsed_expiry = datetime.strptime(str(validity_date_str)[:10], '%Y-%m-%d')
        except Exception:
            parsed_expiry = None

    if not assigned_to:
        return jsonify({'error': 'Assigned To / Target Name is required'}), 400

    full_desc = description
    if task_name and task_name not in full_desc:
        full_desc = f"{task_name} - {full_desc}" if full_desc else task_name

    try:
        sub_net = ipaddress.ip_network(sub_pool.cidr, strict=False)
    except Exception as e:
        return jsonify({'error': f'Invalid sub-pool CIDR: {str(e)}'}), 400

    assigned_ips = []
    for ip_addr in ip_addresses:
        ip_addr = ip_addr.strip()
        try:
            target_ip = ipaddress.ip_address(ip_addr)
            if target_ip not in sub_net:
                return jsonify({'error': f'IP Address {ip_addr} does not belong to sub-pool CIDR {sub_pool.cidr}'}), 400
        except Exception as e:
            return jsonify({'error': f'Invalid IP Address {ip_addr}: {str(e)}'}), 400

        existing = IPAllocation.query.filter_by(pool_id=sub_pool.pool_id, ip_address=ip_addr).first()
        if existing and existing.status in ('active', 'reserved') and existing.sub_pool_id and existing.sub_pool_id != sub_pool.id:
            return jsonify({'error': f'IP Address {ip_addr} is already allocated in another sub-pool'}), 400

        sub_purpose = (getattr(sub_pool, 'purpose', '') or '').lower()
        parent_type = (getattr(sub_pool.parent_pool, 'type', '') or '').lower() if getattr(sub_pool, 'parent_pool', None) else ''
        is_cust = (
            device_type.lower() in ('customer', 'broadband', 'subscriber', 'client', 'static ip') or
            'customer' in sub_purpose or
            'customer' in parent_type
        )
        cust_name = assigned_to if is_cust else None
        cust_phone = customer_phone if is_cust else None
        parsed_amt = parsed_amount if is_cust else 0.0
        parsed_exp = parsed_expiry if is_cust else None

        if existing:
            existing.sub_pool_id = sub_pool.id
            existing.pool_id = sub_pool.pool_id
            existing.tenant_id = sub_pool.tenant_id or (sub_pool.parent_pool.tenant_id if sub_pool.parent_pool else _current_tenant_id())
            existing.assigned_to = assigned_to
            existing.customer_name = cust_name
            existing.customer_phone = cust_phone
            existing.device_type = device_type
            existing.nas_address = ccr_name
            existing.ccr_name = ccr_name
            existing.description = full_desc
            existing.amount = parsed_amt
            existing.expiry_date = parsed_exp
            existing.status = status
            existing.assigned_at = datetime.utcnow()
        else:
            alloc = IPAllocation(
                pool_id=sub_pool.pool_id,
                sub_pool_id=sub_pool.id,
                tenant_id=sub_pool.tenant_id or (sub_pool.parent_pool.tenant_id if sub_pool.parent_pool else _current_tenant_id()),
                ip_address=ip_addr,
                customer_name=cust_name,
                customer_phone=cust_phone,
                assigned_to=assigned_to,
                device_type=device_type,
                nas_address=ccr_name,
                ccr_name=ccr_name,
                description=full_desc,
                amount=parsed_amt,
                expiry_date=parsed_exp,
                status=status,
                assigned_at=datetime.utcnow()
            )
            db.session.add(alloc)
        assigned_ips.append(ip_addr)

    # Sync to Finance CompanyCustomer if Customer assignment or Customer Broadband pool
    sub_purpose = (getattr(sub_pool, 'purpose', '') or '').lower()
    parent_type = (getattr(sub_pool.parent_pool, 'type', '') or '').lower() if getattr(sub_pool, 'parent_pool', None) else ''
    is_cust = (
        device_type.lower() in ('customer', 'broadband', 'subscriber', 'client') or
        'customer' in sub_purpose or
        'customer' in parent_type
    )
    if is_cust:
        for a_ip in assigned_ips:
            sync_customer_static_ip_to_finance(
                customer_name=assigned_to,
                customer_phone=customer_phone,
                ip_address=a_ip,
                ccr_name=ccr_name,
                amount=parsed_amount,
                expiry_date=parsed_expiry,
                auto_commit=False
            )

    db.session.flush()
    active_in_sub = IPAllocation.query.filter(
        IPAllocation.sub_pool_id == sub_pool.id,
        IPAllocation.status.in_(['active', 'reserved'])
    ).count()
    sub_pool.used_ips = active_in_sub
    if sub_pool.parent_pool:
        active_in_parent = IPAllocation.query.filter(
            IPAllocation.pool_id == sub_pool.parent_pool.id,
            IPAllocation.status.in_(['active', 'reserved'])
        ).count()
        sub_pool.parent_pool.used_ips = active_in_parent

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] batch_assign_sub_pool_ips commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to assign IPs'}), 500
    return jsonify({
        'success': True,
        'assigned_count': len(assigned_ips),
        'assigned_ips': assigned_ips,
        'message': f"Successfully assigned {len(assigned_ips)} IP(s) to '{assigned_to}' ({device_type})"
    }), 200

@ipam_bp.route('/ipam/sub-pools/<int:id>/batch-release-ips', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def batch_release_sub_pool_ips(id):
    """Release multiple selected IPs back to available using single WHERE in query (Defect 464)."""
    if not validate_id_range(id):
        return jsonify({'error': 'Invalid ID parameter range'}), 400
    sub_pool = IPSubPool.query.get_or_404(id)
    denied = _check_pool_access(sub_pool.parent_pool or sub_pool)
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    ip_addresses = data.get('ip_addresses') or []
    if isinstance(ip_addresses, str):
        ip_addresses = [ip.strip() for ip in ip_addresses.split(',') if ip.strip()]

    clean_ips = [ip.strip() for ip in ip_addresses if ip.strip()]
    if not clean_ips:
        return jsonify({'error': 'No IP addresses specified for release'}), 400

    # Bulk fetch using single WHERE IN query instead of sequential loop (Defect 464)
    allocs = IPAllocation.query.filter(
        IPAllocation.ip_address.in_(clean_ips),
        or_(IPAllocation.sub_pool_id == sub_pool.id, IPAllocation.pool_id == sub_pool.pool_id),
        IPAllocation.status.in_(['active', 'reserved'])
    ).all()

    release_note = f'Released on {safe_isoformat(datetime.utcnow())}'
    released_count = len(allocs)
    for alloc in allocs:
        alloc.status = 'released'
        alloc.assigned_to = ''
        alloc.description = release_note

    db.session.flush()
    active_in_sub = IPAllocation.query.filter(
        IPAllocation.sub_pool_id == sub_pool.id,
        IPAllocation.status.in_(['active', 'reserved'])
    ).count()
    sub_pool.used_ips = max(0, active_in_sub)
    if sub_pool.parent_pool:
        active_in_parent = IPAllocation.query.filter(
            IPAllocation.pool_id == sub_pool.parent_pool.id,
            IPAllocation.status.in_(['active', 'reserved'])
        ).count()
        sub_pool.parent_pool.used_ips = max(0, active_in_parent)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] batch_release_sub_pool_ips commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to release IPs'}), 500
    return jsonify({
        'success': True,
        'released_count': released_count,
        'message': f"{released_count} IP(s) successfully released back to available."
    }), 200

@ipam_bp.route('/ipam/allocations/batch-release', methods=['POST'])
@jwt_required()
@permission_required('network:write')
def batch_release_allocations():
    """Bulk release IP allocations using a single WHERE id IN (...) query (Defect 464)."""
    data = request.get_json(silent=True) or {}
    ids = data.get('ids') or data.get('allocation_ids') or []
    if isinstance(ids, str):
        ids = [int(i.strip()) for i in ids.split(',') if i.strip().isdigit()]
    elif isinstance(ids, list):
        ids = [int(i) for i in ids if str(i).isdigit() and validate_id_range(int(i))]
    if not ids:
        return jsonify({'error': 'No allocation IDs provided for bulk release'}), 400

    scoped_pool_ids = apply_device_tenant_scope(IPPool.query, IPPool).with_entities(IPPool.id).subquery()
    allocs = IPAllocation.query.filter(
        IPAllocation.id.in_(ids),
        IPAllocation.pool_id.in_(db.session.query(scoped_pool_ids.c.id)),
        IPAllocation.status == 'active',
    ).all()
    pool_ids_affected = set()
    for alloc in allocs:
        alloc.status = 'released'
        alloc.assigned_to = ''
        if alloc.pool_id:
            pool_ids_affected.add(alloc.pool_id)

    db.session.flush()
    for pid in pool_ids_affected:
        pool = IPPool.query.get(pid)
        if pool:
            active_cnt = IPAllocation.query.filter_by(pool_id=pid, status='active').count()
            pool.used_ips = active_cnt

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] batch_release_allocations failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to batch release allocations'}), 500

    return jsonify({'success': True, 'released_count': len(allocs)}), 200


@ipam_bp.route('/ipam/allocations', methods=['GET'])
@jwt_required()
def get_ip_allocations():
    scoped_pool_ids = apply_device_tenant_scope(IPPool.query, IPPool).with_entities(IPPool.id).subquery()
    allocations = (
        IPAllocation.query
        .filter(IPAllocation.pool_id.in_(db.session.query(scoped_pool_ids.c.id)))
        .order_by(IPAllocation.assigned_at.desc())
        .all()
    )
    return jsonify([a.to_dict() for a in allocations])

@ipam_bp.route('/ipam/available-ips', methods=['GET'])
@jwt_required()
def get_available_ips():
    """Retrieve all available unallocated IPs across configured IP pools or a specific pool."""
    import ipaddress
    try:
        pool_id_filter = request.args.get('pool_id', type=int)
        search_query = (request.args.get('search') or '').strip().lower()
        limit_param = request.args.get('limit', type=int)
        max_limit = limit_param if (limit_param and limit_param > 0) else 50000

        base_pools_q = apply_device_tenant_scope(IPPool.query, IPPool)
        if pool_id_filter:
            pools = base_pools_q.filter_by(id=pool_id_filter).all()
        else:
            pools = base_pools_q.order_by(IPPool.id.asc()).all()

        pool_ids = [p.id for p in pools]
        if not pool_ids:
            return jsonify([]), 200

        allocations = IPAllocation.query.filter(
            IPAllocation.pool_id.in_(pool_ids),
            IPAllocation.status.in_(['active', 'reserved'])
        ).all()
        allocated_ips = set(a.ip_address for a in allocations)

        # Also collect all gateways from sub-pools and pools so they are not misclassified as available host IPs
        sub_pools = IPSubPool.query.filter(IPSubPool.pool_id.in_(pool_ids)).all()
        for sp in sub_pools:
            if sp.gateway:
                allocated_ips.add(sp.gateway.strip())

        available_list = []
        for pool in pools:
            try:
                net = ipaddress.ip_network(pool.cidr, strict=False)
                gateway_ip = pool.gateway.strip() if pool.gateway else None
                hosts = list(net.hosts()) if net.prefixlen < 31 else list(net)
                for ip in hosts:
                    ip_str = str(ip)
                    if ip_str != gateway_ip and ip_str not in allocated_ips:
                        if search_query:
                            if (search_query not in ip_str.lower() and 
                                search_query not in (pool.name or '').lower() and 
                                search_query not in (pool.cidr or '').lower()):
                                continue

                        available_list.append({
                            'ip_address': ip_str,
                            'pool_id': pool.id,
                            'pool_name': pool.name,
                            'pool_type': pool.type,
                            'gateway': pool.gateway,
                            'cidr': pool.cidr
                        })
                        if len(available_list) >= max_limit:
                            break
                if len(available_list) >= max_limit:
                    break
            except Exception:
                pass

        return jsonify(available_list), 200
    except Exception as e:
        logger.error(f"[IPAM Error] get_all_available_ips failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve available IPs due to an internal server error', 'message': 'Internal Server Error'}), 500

@ipam_bp.route('/ipam/allocate', methods=['POST'])
@ipam_bp.route('/ipam/allocations', methods=['POST'])
@limiter.limit("60 per minute")
@jwt_required()
@permission_required('network:write')
def allocate_ip():
    """Allocate an IP address atomically with concurrent collision protection (Defect 453)."""
    data = request.get_json(silent=True) or {}
    pool_id = data.get('pool_id')
    ip_addr = data.get('ip_address')
    if not pool_id or not ip_addr:
        return jsonify({'error': 'Pool ID and IP Address are required'}), 400

    pool = IPPool.query.get_or_404(pool_id)
    denied = _check_pool_access(pool)
    if denied:
        return denied
    ccr_name = (data.get('ccr_name') or data.get('nas_address') or '').strip()
    customer_name = (data.get('customer_name') or data.get('assigned_to') or 'Manual Allocation').strip()
    customer_phone = (data.get('customer_phone') or data.get('phone') or '').strip()
    device_type = (data.get('device_type') or 'Customer').strip()

    amount = data.get('amount')
    parsed_amount = 0.0
    if amount is not None and str(amount).strip() != '':
        try:
            parsed_amount = float(amount)
        except Exception:
            parsed_amount = 0.0

    validity_date_str = data.get('validity_date') or data.get('expiry_date')
    parsed_expiry = None
    if validity_date_str:
        try:
            parsed_expiry = datetime.strptime(str(validity_date_str)[:10], '%Y-%m-%d')
        except Exception:
            parsed_expiry = None

    # Atomic transaction execution with nested transaction guard (Defect 453)
    try:
        with db.session.begin_nested():
            existing = IPAllocation.query.filter_by(pool_id=pool.id, ip_address=ip_addr, status='active').first()
            if existing:
                return jsonify({'error': f'IP Address {ip_addr} is already actively allocated'}), 409

            alloc = IPAllocation(
                pool_id=pool.id,
                tenant_id=pool.tenant_id or _current_tenant_id(),
                ip_address=ip_addr,
                customer_name=customer_name,
                customer_phone=customer_phone,
                assigned_to=customer_name,
                device_type=device_type,
                mac_address=data.get('mac_address', ''),
                nas_address=ccr_name,
                ccr_name=ccr_name,
                description=data.get('description', ''),
                amount=parsed_amount,
                expiry_date=parsed_expiry,
                status='active',
                assigned_at=datetime.utcnow()
            )
            db.session.add(alloc)
            pool.used_ips = (pool.used_ips or 0) + 1

        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': f'Concurrent conflict: IP {ip_addr} was already allocated by another session'}), 409
    except Exception as e:
        db.session.rollback()
        logger.error(f"[IPAM Error] allocate_ip commit failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to allocate IP address'}), 500

    if device_type.lower() in ('customer', 'broadband', 'subscriber', 'client'):
        sync_customer_static_ip_to_finance(
            customer_name=customer_name,
            customer_phone=customer_phone,
            ip_address=ip_addr,
            ccr_name=ccr_name,
            amount=parsed_amount,
            expiry_date=parsed_expiry,
            auto_commit=True
        )

    return jsonify(alloc.to_dict()), 201

@ipam_bp.route('/ipam/allocations/<int:id>/release', methods=['POST'])
@ipam_bp.route('/ipam/allocations/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('network:write')
def release_ip_allocation(id):
    alloc = IPAllocation.query.get_or_404(id)
    denied = _check_pool_access(alloc.pool or alloc)
    if denied:
        return denied
    if alloc.status == 'active':
        alloc.status = 'released'
        if alloc.pool and alloc.pool.used_ips > 0:
            alloc.pool.used_ips -= 1
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"[IPAM Error] release_ip_allocation commit failed: {e}", exc_info=True)
            return jsonify({'error': 'Failed to release IP'}), 500
    return jsonify({'success': True, 'message': f'IP {alloc.ip_address} successfully released.'}), 200

# ===========================================================================
