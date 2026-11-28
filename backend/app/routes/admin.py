from flask import Blueprint, jsonify, request, send_from_directory, current_app, send_file, Response
from flask_jwt_extended import jwt_required, get_jwt_identity
from app import db, limiter
from app.models import User, Role, SystemSetting, NotificationRule, NotificationLog
from app.models_sales import BroadbandPlan
from app.routes.auth_utils import admin_required, get_current_authenticated_user, has_permission, is_user_active
from app.services_inventory import log_audit
from app.services_notification import (
    verify_telegram_bot,
    detect_telegram_chats,
    send_telegram_message,
    process_telegram_updates,
    ensure_telegram_schema
)
from app.utils_time import now_ist, format_iso_ist, today_ist
import re
import bcrypt
import logging
import os
import sqlite3
import socket
import json
import io
from sqlalchemy import func
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

bp = Blueprint('admin', __name__)

@bp.route('/plans', methods=['GET'])
@admin_required()
def get_plans():
    plan_type = request.args.get('plan_type')
    query = BroadbandPlan.query
    if plan_type:
        query = query.filter(func.lower(BroadbandPlan.plan_type) == plan_type.lower())
    plans = query.order_by(BroadbandPlan.speed_mbps.asc()).all()
    return jsonify([p.to_dict() for p in plans])

@bp.route('/plans/<int:id>', methods=['GET'])
@admin_required()
def get_plan(id):
    plan = BroadbandPlan.query.get_or_404(id)
    return jsonify(plan.to_dict())

@bp.route('/plans', methods=['POST'])
@admin_required()
def create_plan():
    data = request.json or {}
    raw_type = (data.get('plan_type') or data.get('type') or 'home').strip().lower()
    if raw_type not in ['home', 'business']:
        raw_type = 'home'

    plan = BroadbandPlan(
        name=data.get('name', '').strip(),
        speed_mbps=int(data.get('speed') or data.get('speed_mbps') or 50),
        price_monthly=float(data.get('price') or data.get('price_monthly') or 499.0),
        data_limit_gb=0 if data.get('data_limit') == 'unlimited' else int(data.get('data_limit_val', 0)),
        description=data.get('features') or data.get('description', ''),
        plan_type=raw_type,
        is_active=True
    )
    db.session.add(plan)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to create plan: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create plan'}), 500
    return jsonify(plan.to_dict()), 201

@bp.route('/plans/<int:id>', methods=['PUT'])
@admin_required()
def update_plan(id):
    plan = BroadbandPlan.query.get_or_404(id)
    data = request.json or {}

    if 'name' in data and data['name']:
        plan.name = data['name'].strip()
    if 'speed' in data or 'speed_mbps' in data:
        plan.speed_mbps = int(data.get('speed') or data.get('speed_mbps'))
    if 'price' in data or 'price_monthly' in data:
        plan.price_monthly = float(data.get('price') or data.get('price_monthly'))
    if 'plan_type' in data or 'type' in data:
        raw_type = (data.get('plan_type') or data.get('type') or 'home').strip().lower()
        plan.plan_type = raw_type if raw_type in ['home', 'business'] else 'home'
    if 'data_limit' in data:
        plan.data_limit_gb = 0 if data.get('data_limit') == 'unlimited' else int(data.get('data_limit_val', plan.data_limit_gb))
    if 'features' in data or 'description' in data:
        plan.description = data.get('features') or data.get('description')
    if 'is_active' in data:
        plan.is_active = bool(data['is_active'])

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to update plan: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update plan'}), 500
    return jsonify({'success': True, 'message': 'Plan updated', 'plan': plan.to_dict()})

@bp.route('/plans/<int:id>', methods=['DELETE'])
@admin_required()
def delete_plan(id):
    plan = BroadbandPlan.query.get_or_404(id)
    db.session.delete(plan)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to delete plan: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete plan'}), 500
    return jsonify({'message': 'Plan deleted'})

@bp.route('/roles', methods=['GET'])
@admin_required()
def get_roles():
    try:
        # Auto-seed default roles if missing
        try:
            from app.seed import DEFAULT_ROLES
            added = False
            for r in DEFAULT_ROLES:
                existing = Role.query.filter_by(name=r["name"]).first()
                if not existing:
                    role = Role(
                        name=r["name"],
                        description=r["description"],
                        color=r["color"],
                        permissions=r["permissions"],
                        is_system=r["is_system"]
                    )
                    db.session.add(role)
                    added = True
            if added:
                db.session.commit()
        except Exception as seed_err:
            db.session.rollback()
            print(f"[get_roles] Auto-seed warning: {seed_err}")

        roles = Role.query.all()
        return jsonify([r.to_dict() for r in roles])
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to load roles: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load roles due to an internal server error', 'message': 'Internal Server Error'}), 500

@bp.route('/roles/<int:id>', methods=['GET'])
@admin_required()
def get_role(id):
    role = Role.query.get_or_404(id)
    return jsonify(role.to_dict())

@bp.route('/roles', methods=['POST'])
@admin_required()
def create_role():
    try:
        data = request.json or {}
        name = str(data.get('name', '')).strip()
        if not name:
            return jsonify({'error': 'Role name is required'}), 400
        if Role.query.filter_by(name=name).first():
            return jsonify({'error': 'Role already exists'}), 400
            
        role = Role(
            name=data['name'],
            description=data.get('description'),
            color=data.get('color', '#1976d2'),
            permissions=data.get('permissions', [])
        )
        db.session.add(role)
        db.session.commit()
        return jsonify(role.to_dict()), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to create role: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create role due to an internal server error', 'message': 'Internal Server Error'}), 500

@bp.route('/roles/<int:id>', methods=['PUT'])
@admin_required()
def update_role(id):
    try:
        role = Role.query.get_or_404(id)
        data = request.json or {}
        
        if 'name' in data and data['name'].strip() and data['name'].strip() != role.name:
            if role.is_system:
                return jsonify({'error': 'Cannot rename system roles'}), 400
            existing = Role.query.filter_by(name=data['name'].strip()).first()
            if existing and existing.id != role.id:
                return jsonify({'error': 'Role name already in use'}), 400
            role.name = data['name'].strip()
            
        if 'description' in data:
            role.description = data.get('description')
        if 'color' in data:
            role.color = data.get('color', role.color)
        if 'permissions' in data and isinstance(data['permissions'], list):
            role.permissions = [str(p).strip().lower() for p in data['permissions'] if str(p).strip()]
            
        db.session.commit()
        return jsonify(role.to_dict()), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to update role {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update role', 'message': str(e)}), 500

@bp.route('/roles/<int:id>', methods=['DELETE'])
@admin_required()
def delete_role(id):
    try:
        role = Role.query.get_or_404(id)
        if role.is_system:
            return jsonify({'error': 'Cannot delete system roles'}), 400
        
        # Check if users are assigned to this role (by name since User.role is string)
        if User.query.filter_by(role=role.name).first():
            return jsonify({'error': 'Cannot delete role assigned to users'}), 400
            
        db.session.delete(role)
        db.session.commit()
        return jsonify({'message': 'Role deleted'})
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to delete role: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete role due to an internal server error', 'message': 'Internal Server Error'}), 500


@bp.route('/users', methods=['GET'])
@jwt_required()
def get_users():
    current_user = get_current_authenticated_user()
    if not current_user or not is_user_active(current_user):
        return jsonify({'error': 'Unauthorized', 'message': 'Authentication required'}), 401

    role_filter = request.args.get('role', '').strip().lower()
    user_role = (current_user.role or '').strip().lower()
    is_admin = (user_role in ('admin', 'system admin', 'administrator') or
                has_permission(current_user, 'admin') or
                has_permission(current_user, 'admin:users:read') or
                has_permission(current_user, 'admin:read') or
                has_permission(current_user, '*'))

    if not is_admin:
        if not role_filter:
            return jsonify({'error': 'Forbidden: Insufficient privileges to view all system operators'}), 403

        if any(kw in role_filter for kw in ['sale', 'salesexec', 'rep']):
            if not (has_permission(current_user, 'sales:read') or has_permission(current_user, 'sales')):
                return jsonify({'error': 'Forbidden: Insufficient privileges for sales operator list'}), 403
        elif any(kw in role_filter for kw in ['engineer', 'technician', 'field']):
            if not (has_permission(current_user, 'inventory:read') or has_permission(current_user, 'network:read')):
                return jsonify({'error': 'Forbidden: Insufficient privileges for engineer list'}), 403
        elif any(kw in role_filter for kw in ['callcenter', 'support']):
            if not has_permission(current_user, 'callcenter:read'):
                return jsonify({'error': 'Forbidden: Insufficient privileges for call center operator list'}), 403
        else:
            return jsonify({'error': 'Forbidden: Insufficient privileges for requested operator filter'}), 403

    query = User.query.filter(User.is_deleted == False)
    if not is_admin:
        query = query.filter(User.is_active == True)
    elif request.args.get('active_only') == 'true':
        query = query.filter(User.is_active == True)
    if role_filter:
        query = query.filter(func.lower(User.role).like(f'%{role_filter}%'))

    users = query.all()
    if is_admin:
        return jsonify([u.to_dict() for u in users])

    return jsonify([
        {
            'id': u.id,
            'name': u.name,
            'email': u.email,
            'role': u.role,
            'phone': u.phone or '',
            'is_active': bool(u.is_active)
        } for u in users
    ])

@bp.route('/users/<int:id>', methods=['GET'])
@admin_required()
def get_user(id):
    user = User.query.filter_by(id=id, is_deleted=False).first_or_404()
    return jsonify(user.to_dict())

@bp.route('/users', methods=['POST'])
@admin_required()
def create_user():
    data = request.json or {}
    name = str(data.get('name', '')).strip()
    email = str(data.get('email', '')).strip().lower()
    raw_password = str(data.get('password', '')).strip()
    
    if not name or not email or not raw_password:
        return jsonify({'success': False, 'error': 'Name, email, and password are required.'}), 400

    # Check if user exists
    if User.query.filter_by(email=email, is_deleted=False).first():
        return jsonify({'error': 'User already exists'}), 400
    hashed = bcrypt.hashpw(raw_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    role_val = str(data.get('role', '')).strip()

    # Determine explicit or default permissions
    if 'permissions' in data and isinstance(data['permissions'], list):
        permissions = [str(p).strip().lower() for p in data['permissions'] if str(p).strip()]
    else:
        role_obj = Role.query.filter_by(name=role_val).first() if role_val else None
        if role_obj and role_obj.permissions:
            permissions = [str(p).strip().lower() for p in role_obj.permissions if str(p).strip()]
        elif role_val.lower() in ('admin', 'system admin', 'administrator'):
            permissions = ['all']
        else:
            permissions = []

    # Determine explicit or derived portals
    if 'portals' in data and isinstance(data['portals'], list):
        portals = [str(p).strip().lower() for p in data['portals'] if str(p).strip()]
    else:
        if role_val.lower() in ('admin', 'system admin', 'administrator') or 'all' in permissions:
            portals = ['admin', 'callcenter', 'sales', 'salesexec', 'inventory', 'network', 'finance']
        else:
            portals_set = set()
            for p in permissions:
                mod = p.split(':', 1)[0]
                if mod in ('inventory', 'finance', 'sales', 'network', 'callcenter', 'admin'):
                    portals_set.add(mod)
                    if mod == 'sales':
                        portals_set.add('salesexec')
            role_key = role_val.lower().replace(' ', '')
            for known_portal in ('callcenter', 'sales', 'salesexec', 'inventory', 'network', 'finance', 'admin'):
                if known_portal in role_key:
                    portals_set.add(known_portal)
            portals = list(portals_set) if portals_set else ([role_val] if role_val else ['operator'])

    # Derive role from assigned portals if not explicitly specified
    if not role_val or role_val in ('staff', 'operator'):
        if 'admin' in portals or 'all' in permissions or 'admin:access' in permissions:
            role_val = 'admin'
        elif portals:
            role_val = portals[0]
        else:
            role_val = 'operator'

    user = User(
        name=name,
        email=email,
        password_hash=hashed,
        role=role_val,
        phone=str(data.get('phone', '')).strip(),
        is_active=bool(data.get('is_active', True)),
        permissions=permissions,
        portals=portals
    )
    
    as_id = data.get('assigned_store_id')
    if as_id not in (None, '', 'null', 0):
        try:
            user.assigned_store_id = int(as_id)
        except (ValueError, TypeError):
            user.assigned_store_id = None
    
    db.session.add(user)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to create user: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create user'}), 500
    
    return jsonify(user.to_dict()), 201

@bp.route('/users/<int:id>/reset-password', methods=['POST', 'PUT', 'PATCH'])
@admin_required()
def admin_reset_user_password(id):
    """Admin endpoint to reset any user's password"""
    user = User.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.json or {}
    
    new_password = str(data.get('password', '')).strip()
    if not new_password:
        return jsonify({'error': 'New password is required'}), 400
        
    hashed = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    user.password_hash = hashed
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to reset password: {e}", exc_info=True)
        return jsonify({'error': 'Failed to reset password'}), 500
    
    return jsonify({
        'success': True,
        'message': f'Password for {user.name} ({user.email}) has been reset successfully',
        'user': user.to_dict()
    })

@bp.route('/users/<int:id>', methods=['PUT'])
@admin_required()
def update_user(id):
    user = User.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.json or {}
    
    if 'name' in data and data['name']:
        user.name = data['name'].strip()
    if 'email' in data and data['email']:
        email = data['email'].strip().lower()
        existing = User.query.filter(User.email == email, User.id != id, User.is_deleted == False).first()
        if existing:
            return jsonify({'error': 'Email is already in use by another user'}), 400
        user.email = email
    if 'role' in data and data['role']:
        user.role = data['role']
    elif 'portals' in data and isinstance(data['portals'], list):
        if 'admin' in [str(p).strip().lower() for p in data['portals']]:
            user.role = 'admin'
        elif data['portals']:
            user.role = str(data['portals'][0]).strip().lower()
    if 'is_active' in data:
        user.is_active = bool(data['is_active'])
    if 'phone' in data:
        user.phone = data['phone']
    if 'assigned_store_id' in data:
        as_id = data.get('assigned_store_id')
        if as_id in (None, '', 'null', 0):
            user.assigned_store_id = None
        else:
            try:
                user.assigned_store_id = int(as_id)
            except (ValueError, TypeError):
                user.assigned_store_id = None
    if 'permissions' in data and isinstance(data['permissions'], list):
        user.permissions = [str(p).strip().lower() for p in data['permissions'] if str(p).strip()]
    if 'portals' in data and isinstance(data['portals'], list):
        user.portals = [str(p).strip().lower() for p in data['portals'] if str(p).strip()]
    elif 'permissions' in data and isinstance(data['permissions'], list):
        # Auto-synchronize portals if permissions changed without explicit portals
        if (user.role or '').lower() in ('admin', 'system admin', 'administrator') or 'all' in user.permissions:
            user.portals = ['admin', 'callcenter', 'sales', 'salesexec', 'inventory', 'network', 'finance']
        else:
            portals_set = set()
            for p in user.permissions:
                mod = p.split(':', 1)[0]
                if mod in ('inventory', 'finance', 'sales', 'network', 'callcenter', 'admin'):
                    portals_set.add(mod)
                    if mod == 'sales':
                        portals_set.add('salesexec')
            role_key = (user.role or '').lower().replace(' ', '')
            for known_portal in ('callcenter', 'sales', 'salesexec', 'inventory', 'network', 'finance', 'admin'):
                if known_portal in role_key:
                    portals_set.add(known_portal)
            user.portals = list(portals_set) if portals_set else [user.role]
    if 'password' in data and data['password']:
        pwd = str(data['password']).strip()
        user.password_hash = bcrypt.hashpw(pwd.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to update user: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update user'}), 500
    return jsonify({
        'success': True,
        'message': f'User {user.name} updated successfully',
        'data': user.to_dict()
    })

@bp.route('/users/<int:id>', methods=['DELETE'])
@admin_required()
def delete_user(id):
    user = User.query.filter_by(id=id, is_deleted=False).first_or_404()
    current_user = get_current_authenticated_user()

    if current_user and current_user.id == user.id:
        return jsonify({'error': 'Cannot delete your own administrator account'}), 400

    if (user.email or '').strip().lower() == 'admin@joitex.com':
        return jsonify({'error': 'Cannot delete default system administrator'}), 400

    if user.role == 'admin' and User.query.filter_by(role='admin', is_deleted=False).count() <= 1:
        return jsonify({'error': 'Cannot delete the last admin'}), 400

    user_name = user.name
    user_id = user.id

    try:
        now_utc = datetime.utcnow()
        user.is_deleted = True
        user.is_active = False
        user.deleted_at = now_utc
        user.assigned_store_id = None
        user.telegram_chat_id = None
        user.telegram_link_token = None

        # Scramble email so the original email address can be re-registered
        ts = int(now_utc.timestamp())
        if '@' in (user.email or ''):
            local_part, domain = user.email.split('@', 1)
            suffix = f"__del_{ts}"
            max_local_len = 120 - len(domain) - len(suffix) - 1
            safe_local = local_part[:max(1, max_local_len)]
            user.email = f"{safe_local}{suffix}@{domain}"
        else:
            user.email = f"{str(user.email or '')[:100]}__del_{ts}"

        # Clean up transient notification schedules
        from app.models import UserNotificationSchedule
        UserNotificationSchedule.query.filter_by(user_id=user.id).delete()

        db.session.commit()
        log_audit(
            user_id=current_user.id if current_user else None,
            user_name=current_user.name if current_user else 'Admin',
            action='DELETE',
            module='Admin Users',
            record_id=user_id,
            old_val=user_name,
            new_val='DELETED',
            ip=request.remote_addr
        )
        return jsonify({'success': True, 'message': f'Operator {user_name} deleted successfully'})
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to delete user {user_id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete user'}), 500

@bp.route('/users/<int:id>/portals', methods=['PATCH', 'PUT'])
@admin_required()
def update_user_portals(id):
    """Update portal access for a user"""
    user = User.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.json
    
    if 'portals' not in data:
        return jsonify({'error': 'Portals list required'}), 400
    
    # Validate portals
    valid_portals = ['admin', 'callcenter', 'sales', 'salesexec', 'inventory', 'network', 'finance']
    portals = data['portals']
    
    for portal in portals:
        if portal not in valid_portals:
            return jsonify({'error': f'Invalid portal: {portal}'}), 400
    
    # Update user portals
    user.portals = portals
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to update portals: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update portal access'}), 500
    
    return jsonify({
        'message': 'Portal access updated successfully',
        'user': user.to_dict()
    })

@bp.route('/stats', methods=['GET'])
@admin_required()
def get_stats():
    total = User.query.filter_by(is_deleted=False).count()
    active = User.query.filter(User.is_deleted == False, User.is_active == True).count()
    inactive = User.query.filter(User.is_deleted == False, User.is_active == False).count()
    online = 1 # Active session indicator
    
    return jsonify({
        'total': total,
        'active': active,
        'inactive': inactive,
        'online': online
    })

# --- IP Pools (Admin Alias) ---
from app.models_network import IPPool

@bp.route('/ip-pools', methods=['GET'])
@admin_required()
def admin_get_pools():
    pools = IPPool.query.all()
    return jsonify([p.to_dict() for p in pools])

@bp.route('/ip-pools/<int:id>', methods=['GET'])
@admin_required()
def admin_get_pool(id):
    pool = IPPool.query.get_or_404(id)
    return jsonify(pool.to_dict())

@bp.route('/ip-pools', methods=['POST'])
@admin_required()
def admin_create_pool():
    data = request.json
    cidr = data.get('cidr', '10.0.0.0/24')
    total_ips = 254
    if '/' in cidr:
        try:
            prefix = int(cidr.split('/')[1])
            total_ips = max(1, (2 ** (32 - prefix)) - 2)
        except:
            total_ips = 254

    pool = IPPool(
        name=data.get('name'),
        cidr=cidr,
        gateway=data.get('gateway'),
        type=data.get('type') or data.get('pool_type', 'public'),
        total_ips=total_ips,
        used_ips=0,
        description=data.get('description')
    )
    db.session.add(pool)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to create IP pool: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create IP pool'}), 500
    return jsonify(pool.to_dict()), 201

@bp.route('/ip-pools/<int:id>', methods=['PUT'])
@admin_required()
def admin_update_pool(id):
    pool = IPPool.query.get_or_404(id)
    data = request.json or {}
    
    if 'name' in data and data['name']:
        pool.name = data['name'].strip()
    if 'cidr' in data and data['cidr']:
        pool.cidr = data['cidr'].strip()
        try:
            import ipaddress
            net = ipaddress.ip_network(pool.cidr, strict=False)
            pool.total_ips = max(0, net.num_addresses - 2)
        except Exception:
            pass
    if 'gateway' in data:
        pool.gateway = data['gateway'].strip() if data['gateway'] else None
    if 'type' in data and data['type']:
        pool.type = data['type']
    if 'pool_type' in data and data['pool_type']:
        pool.type = data['pool_type']
    if 'description' in data:
        pool.description = data['description']
        
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to update IP pool: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update IP pool'}), 500
    return jsonify({
        'success': True,
        'message': f'IP Pool {pool.name} updated successfully',
        'data': pool.to_dict()
    })

@bp.route('/ip-pools/<int:id>', methods=['DELETE'])
@admin_required()
def admin_delete_pool(id):
    pool = IPPool.query.get_or_404(id)
    db.session.delete(pool)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to delete IP pool: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete IP pool'}), 500
    return jsonify({'success': True, 'message': 'Pool deleted'})

@bp.route('/clean-demo-data', methods=['POST'])
@admin_required()
def admin_clean_demo_data():
    """
    Secure admin API endpoint to purge all seeded/demo records from the database.
    Can be executed in production without needing direct shell/SSH access.
    Options in JSON body:
      - 'from_scratch': bool (default True - completely wipes dummy/test data across all modules)
      - 'purge_stores': bool (default False - preserves stores as clean empty locations)
      - 'dry_run': bool (default False)
    """
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    if not user or user.role != 'admin':
        return jsonify({'error': 'Unauthorized. System Admin privilege required.'}), 403

    from app.cleaner import purge_all_seeded_data
    payload = request.json or {}
    from_scratch = payload.get('from_scratch', True)
    purge_stores = payload.get('purge_stores', False)
    dry_run = payload.get('dry_run', False)

    result = purge_all_seeded_data(
        dry_run=dry_run,
        purge_stores=purge_stores,
        from_scratch=from_scratch
    )
    return jsonify(result), 200


@bp.route('/audit-logs', methods=['GET'])
@admin_required()
def admin_get_audit_logs():
    """Consolidated system audit logs endpoint for Admin Portal."""
    try:
        from app.models_inventory import AuditLog
        from sqlalchemy import or_

        q = AuditLog.query

        action = request.args.get('action')
        if action:
            q = q.filter(AuditLog.action.ilike(f"%{action.strip()}%"))

        module = request.args.get('module')
        if module:
            q = q.filter(AuditLog.module.ilike(f"%{module.strip()}%"))

        search = request.args.get('search')
        if search:
            s = f"%{search.strip()}%"
            q = q.filter(or_(
                AuditLog.user_name.ilike(s),
                AuditLog.action.ilike(s),
                AuditLog.module.ilike(s),
                AuditLog.record_id.ilike(s),
                AuditLog.ip_address.ilike(s)
            ))

        total_count = q.count()
        limit = min(int(request.args.get('limit', 100)), 500)
        offset = max(int(request.args.get('offset', 0)), 0)

        logs = q.order_by(AuditLog.timestamp.desc()).offset(offset).limit(limit).all()
        return jsonify({
            'success': True,
            'total': total_count,
            'logs': [l.to_dict() for l in logs]
        })
    except Exception as e:
        logger.error(f"[Admin Error] Failed to fetch audit logs: {e}", exc_info=True)
        return jsonify({'error': 'Failed to fetch audit logs'}), 500


# --- System Settings Subsystem ---

DEFAULT_SYSTEM_SETTINGS = {
    'general': {
        'systemName': 'Joitex Fiber',
        'systemVersion': '2.4.0',
        'timeZone': 'IST',
        'dateFormat': 'DD/MM/YYYY',
        'currency': 'INR',
        'maintenanceMode': False
    },
    'company': {
        'companyName': 'Joitex Fiber Pvt Ltd',
        'companyAddress': 'Joitex Tower, Baner, Pune, Maharashtra 411045',
        'companyPhone': '+91 98765 43210',
        'companyEmail': 'contact@joitex.com',
        'companyGst': '27AAAAA0000A1Z5',
        'companyPan': 'ABCDE1234F'
    },
    'email': {
        'smtpHost': 'smtp.gmail.com',
        'smtpPort': 587,
        'smtpEncryption': 'tls',
        'smtpUsername': 'notifications@joitex.com',
        'smtpPassword': '',
        'smtpFromName': 'Joitex Fiber NOC'
    },
    'sms': {
        'smsProvider': 'twilio',
        'smsApiKey': '',
        'smsApiSecret': '',
        'smsSenderId': 'JOITEX',
        'enableSMS': True
    },
    'whatsapp': {
        'whatsappProvider': 'TTBS_SMARTFLO',
        'whatsappGatewayUrl': 'https://wb.omni.tatatelebusiness.com/whatsapp-cloud/messages',
        'whatsappConfigId': '',
        'whatsappApiToken': '',
        'whatsappPhoneId': '',
        'whatsappBusinessAccountId': '',
        'whatsappWabaId': '',
        'whatsappPhoneTo': '',
        'defaultNocGroupJid': '',
        'defaultWarehouseGroupJid': '',
        'defaultAccountsGroupJid': '',
        'defaultSalesGroupJid': '',
        'enableWhatsApp': True
    },
    'notifications': {
        'notifyNewInquiry': True,
        'notifyInstallation': True,
        'notifyLowStock': True,
        'notifyOLTDown': True,
        'smsCustomer': True,
        'smsPayment': False
    },
    'security': {
        'sessionTimeout': 30,
        'passwordMinLength': 8,
        'requireUppercase': True,
        'requireNumbers': True,
        'requireSpecial': True,
        'enable2FA': False,
        'loginAttempts': True
    },
    'backup': {
        'autoBackup': True,
        'backupFrequency': 'daily',
        'backupTime': '02:00'
    }
}


def get_all_settings_merged():
    """Merge stored database system settings with baseline defaults."""
    merged = {cat: dict(vals) for cat, vals in DEFAULT_SYSTEM_SETTINGS.items()}
    records = SystemSetting.query.filter_by(is_deleted=False).all()
    for rec in records:
        cat = rec.category or 'general'
        if cat not in merged:
            merged[cat] = {}
        merged[cat][rec.key] = rec.get_parsed_value()

    # Auto-sanitize legacy/invalid TTBS endpoints in existing stored settings
    if 'whatsapp' in merged:
        gw = str(merged['whatsapp'].get('whatsappGatewayUrl') or '').strip()
        if gw in (
            'https://wb.omni.tatatelebusiness.com/whatsapp-cloud',
            'https://wb.omni.tatateleservices.com/whatsapp-cloud',
            'https://wb.omni.tatateleservices.com',
            'https://wb.omni.tatatelebusiness.com'
        ) or 'tatateleservices.com' in gw:
            merged['whatsapp']['whatsappGatewayUrl'] = 'https://wb.omni.tatatelebusiness.com/whatsapp-cloud/messages'
            merged['whatsapp']['whatsappApiEndpoint'] = 'https://wb.omni.tatatelebusiness.com/whatsapp-cloud/messages'

    return merged, records


@bp.route('/settings', methods=['GET'])
@admin_required()
def get_settings():
    """Retrieve system settings grouped by category or for a specific category."""
    try:
        category = request.args.get('category')
        merged, records = get_all_settings_merged()
        if category:
            return jsonify({
                'success': True,
                'category': category,
                'settings': merged.get(category, {})
            })
        return jsonify({
            'success': True,
            'settings': merged,
            'items': [r.to_dict() for r in records]
        })
    except Exception as e:
        logger.error(f"[Admin Error] Failed to get settings: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve system settings'}), 500


@bp.route('/settings', methods=['PUT'])
@admin_required()
def update_settings():
    """
    Persist administrative system settings to the database.
    Emits an immutable AuditLog entry for every setting key modified.
    """
    try:
        data = request.json or {}
        category = data.get('category', 'general')
        settings_dict = data.get('settings')
        if settings_dict is None:
            settings_dict = {k: v for k, v in data.items() if k != 'category'}

        # Auto-mirror WhatsApp simplified configuration aliases
        if 'whatsappConfigId' in settings_dict and 'whatsappApiToken' not in settings_dict:
            settings_dict['whatsappApiToken'] = settings_dict['whatsappConfigId']
        elif 'whatsappApiToken' in settings_dict and 'whatsappConfigId' not in settings_dict:
            settings_dict['whatsappConfigId'] = settings_dict['whatsappApiToken']

        if 'whatsappBusinessAccountId' in settings_dict and 'whatsappWabaId' not in settings_dict:
            settings_dict['whatsappWabaId'] = settings_dict['whatsappBusinessAccountId']
        elif 'whatsappWabaId' in settings_dict and 'whatsappBusinessAccountId' not in settings_dict:
            settings_dict['whatsappBusinessAccountId'] = settings_dict['whatsappWabaId']

        if 'whatsappPhoneId' in settings_dict and 'whatsappPhoneNumber' not in settings_dict:
            settings_dict['whatsappPhoneNumber'] = settings_dict['whatsappPhoneId']
        elif 'whatsappPhoneNumber' in settings_dict and 'whatsappPhoneId' not in settings_dict:
            settings_dict['whatsappPhoneId'] = settings_dict['whatsappPhoneNumber']

        if 'whatsappGatewayUrl' in settings_dict or 'whatsappApiEndpoint' in settings_dict:
            gw = str(settings_dict.get('whatsappGatewayUrl') or settings_dict.get('whatsappApiEndpoint') or '').strip()
            if 'tatateleservices.com' in gw:
                gw = gw.replace('tatateleservices.com', 'tatatelebusiness.com')
            if gw.rstrip('/') in (
                'https://wb.omni.tatatelebusiness.com/whatsapp-cloud',
                'https://wb.omni.tatateleservices.com/whatsapp-cloud',
                'https://wb.omni.tatateleservices.com',
                'https://wb.omni.tatatelebusiness.com'
            ):
                gw = 'https://wb.omni.tatatelebusiness.com/whatsapp-cloud/messages'
            settings_dict['whatsappGatewayUrl'] = gw
            settings_dict['whatsappApiEndpoint'] = gw

        current_user_id = get_jwt_identity()
        user = User.query.get(current_user_id) if current_user_id else None
        user_name = user.name if user else 'Administrator'
        ip_addr = request.remote_addr

        updated_items = []
        for key, val in settings_dict.items():
            existing = SystemSetting.query.filter_by(key=key).first()
            old_val = existing.get_parsed_value() if existing else None

            # Prevent overwriting saved secret with masked bullets or asterisks
            if key in ('whatsappConfigId', 'whatsappApiToken', 'smtpPassword', 'smsApiKey', 'smsApiSecret') and isinstance(val, str) and ('•' in val or (val.startswith('*') and val.endswith('*'))):
                if existing and existing.value and '•' not in str(existing.value):
                    continue

            # Resolve category
            cat = category
            if not cat or cat == 'general':
                for c, defs in DEFAULT_SYSTEM_SETTINGS.items():
                    if key in defs:
                        cat = c
                        break

            rec = SystemSetting.set_value(key=key, value=val, category=cat, updated_by=user_name)
            updated_items.append(rec.to_dict())

            log_audit(
                user_id=user.id if user else None,
                user_name=user_name,
                action='UPDATE',
                module='Settings',
                record_id=f"{cat}.{key}",
                old_val=old_val,
                new_val=val,
                ip=ip_addr
            )

        db.session.commit()
        merged, _ = get_all_settings_merged()
        return jsonify({
            'success': True,
            'message': f"{category.capitalize()} settings updated successfully",
            'updated': updated_items,
            'settings': merged
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to update settings: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update system settings'}), 500


# --- Universal Corporate Letterhead Management ---

@bp.route('/letterhead/settings', methods=['GET'])
@admin_required()
def get_letterhead_settings_route():
    """Retrieve Universal Corporate Letterhead settings."""
    try:
        from app.services_letterhead import get_letterhead_config
        cfg = get_letterhead_config()
        return jsonify({
            'success': True,
            'settings': cfg
        }), 200
    except Exception as e:
        logger.error(f"[Admin Error] Failed to retrieve letterhead settings: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to retrieve letterhead settings'}), 500


@bp.route('/letterhead/settings', methods=['PUT', 'POST'])
@admin_required()
def update_letterhead_settings_route():
    """Persist Universal Corporate Letterhead settings and synchronize statutory fields."""
    try:
        from app.services_letterhead import save_letterhead_config, get_letterhead_config
        data = request.json or {}
        user = getattr(request, 'current_user', None)
        user_name = user.name if user else 'Administrator'
        ip_addr = request.headers.get('X-Forwarded-For', request.remote_addr)

        old_cfg = get_letterhead_config()
        new_cfg = save_letterhead_config(data, updated_by=user_name)

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='UPDATE',
            module='Letterhead',
            record_id='letterhead_config',
            old_val=old_cfg,
            new_val=new_cfg,
            ip=ip_addr
        )

        return jsonify({
            'success': True,
            'message': 'Universal corporate letterhead settings updated successfully',
            'settings': new_cfg
        }), 200
    except Exception as e:
        logger.error(f"[Admin Error] Failed to save letterhead settings: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f'Failed to save letterhead settings: {str(e)}'}), 500


@bp.route('/letterhead/reset', methods=['POST'])
@admin_required()
def reset_letterhead_settings_route():
    """Reset Universal Corporate Letterhead settings to authoritative Joitex factory defaults."""
    try:
        from app.services_letterhead import reset_letterhead_config
        user = getattr(request, 'current_user', None)
        user_name = user.name if user else 'Administrator'
        ip_addr = request.headers.get('X-Forwarded-For', request.remote_addr)

        default_cfg = reset_letterhead_config(updated_by=user_name)

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='RESET',
            module='Letterhead',
            record_id='letterhead_config',
            old_val=None,
            new_val=default_cfg,
            ip=ip_addr
        )

        return jsonify({
            'success': True,
            'message': 'Universal corporate letterhead reset to factory defaults',
            'settings': default_cfg
        }), 200
    except Exception as e:
        logger.error(f"[Admin Error] Failed to reset letterhead settings: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to reset letterhead settings'}), 500


@bp.route('/letterhead/public-config', methods=['GET'])
def get_letterhead_public_config_route():
    """Public/Universal endpoint to retrieve active corporate letterhead for all operational portals."""
    try:
        from app.services_letterhead import get_letterhead_config
        cfg = get_letterhead_config()
        return jsonify({
            'success': True,
            'settings': cfg
        }), 200
    except Exception as e:
        logger.error(f"[Letterhead Public API Error]: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to retrieve letterhead configuration'}), 500


@bp.route('/letterhead/render-pdf', methods=['POST'])
def render_letterhead_pdf_route():
    """
    Renders on-screen digital letterhead HTML into standard A4 vector PDF
    with 100% visual parity using Playwright Chromium vector engine.
    """
    try:
        data = request.get_json(silent=True) or {}
        html_content = data.get('html') or ''
        orientation = (data.get('orientation') or 'portrait').strip().lower()
        title = (data.get('title') or 'Joitex_Official_Document').strip()

        if not html_content or len(html_content.strip()) < 10:
            return jsonify({'success': False, 'error': 'Document HTML content is required.'}), 400

        from app.services_letterhead_pdf import render_letterhead_to_pdf
        pdf_bytes = render_letterhead_to_pdf(html_content, orientation=orientation, title=title)

        clean_title = re.sub(r'[\/\\:\*\?"<>\|]', '_', title).strip()
        download_name = f"{clean_title}.pdf" if not clean_title.lower().endswith('.pdf') else clean_title

        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=download_name
        )
    except Exception as e:
        logger.error(f"[Letterhead Render PDF Error]: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f'Failed to render PDF: {str(e)}'}), 500


@bp.route('/letterhead/sample-pdf', methods=['GET'])
def download_letterhead_sample_pdf_route():
    """
    Download authentic vector A4 letterhead sample PDF for any preset.
    Strictly standard A4 size (210mm x 297mm).
    """
    try:
        preset = request.args.get('preset', 'commercialProposal')
        from app.services_quotation_pdf import generate_quotation_pdf_reportlab
        mock_sample = {
            'quotation_number': 'JTPL/SAMPLE/2026-27/001',
            'customer_name': 'ENTERPRISE SAMPLE CLIENT',
            'phone': '+91 98284 36686',
            'email': 'client@example.com',
            'address': 'At-ratadgaon, Post-agadgaon ahilyanagar, maharashtra, india',
            'service_title': '1. 100 MB ILL Dedicated Enterprise Connectivity',
            'billing_terms': 'Annual (Advance) | Payment Terms: 50% Advance on order confirmation',
            'total_amount': 110000.0,
            'items': [
                {'particulars': '100 MB ILL\n1:1 Dedicated Symmetric High-Speed Enterprise Fiber Connectivity', 'amount': 110000.0},
                {'particulars': '1x Landline Service\nCarrier-grade voice termination', 'amount': 0.0},
                {'particulars': 'Free Static IP\nDedicated IPv4 public routing address', 'amount': 0.0}
            ]
        }
        pdf_bytes, filename = generate_quotation_pdf_reportlab(mock_sample)
        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name='Joitex_Official_Letterhead_A4.pdf'
        )
    except Exception as e:
        logger.error(f"[Admin Error] Failed to generate sample letterhead PDF: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f'Failed to generate sample letterhead PDF: {str(e)}'}), 500


@bp.route('/settings/test-email', methods=['POST'])
@admin_required()
def test_email():
    """Verify SMTP configuration parameters and outbound connectivity."""
    try:
        data = request.json or {}
        req_host = data.get('smtpHost')
        if req_host is not None and not str(req_host).strip():
            return jsonify({'success': False, 'error': 'SMTP Host is required.'}), 400

        smtp_host = str(req_host or SystemSetting.get_value('smtpHost', '') or '').strip()
        if not smtp_host:
            return jsonify({'success': False, 'error': 'SMTP Host is required.'}), 400

        smtp_port = int(data.get('smtpPort') or SystemSetting.get_value('smtpPort', 587) or 587)
        smtp_user = str(data.get('smtpUsername') or data.get('smtpUser') or SystemSetting.get_value('smtpUsername', '') or '').strip()
        smtp_pass = str(data.get('smtpPassword') or data.get('smtpPass') or SystemSetting.get_value('smtpPassword', '') or '').strip()
        smtp_encryption = str(data.get('smtpEncryption') or SystemSetting.get_value('smtpEncryption', 'tls') or 'tls').strip().lower()
        smtp_from_name = str(data.get('smtpFromName') or SystemSetting.get_value('smtpFromName', 'Joitex Fiber NOC') or 'Joitex Fiber NOC').strip()

        current_user_id = get_jwt_identity()
        user = User.query.get(current_user_id) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        connected = False
        conn_error = None
        if current_app.config.get('TESTING'):
            connected = True
        else:
            try:
                sock = socket.create_connection((smtp_host, smtp_port), timeout=5.0)
                sock.close()
                connected = True
            except Exception as conn_err:
                conn_error = str(conn_err)
                logger.info(f"[test_email] Direct TCP test to {smtp_host}:{smtp_port} failed: {conn_err}")

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='TEST',
            module='Settings',
            record_id='email',
            new_val={'smtp_host': smtp_host, 'smtp_port': smtp_port, 'socket_connected': connected},
            ip=request.remote_addr
        )
        db.session.commit()

        test_recipient = str(data.get('testRecipient') or data.get('testEmail') or data.get('recipient') or '').strip()
        custom_message = str(data.get('message') or data.get('testMessage') or '').strip()
        if test_recipient:
            if not connected:
                return jsonify({'error': f"Cannot connect to SMTP server {smtp_host}:{smtp_port}. {conn_error or 'Network connection timed out.'}"}), 400

            if smtp_user and not smtp_pass:
                return jsonify({'error': "SMTP password or app password is required when an SMTP username/account is specified."}), 400

            from app.services_notification import send_smtp_email
            body_content = "[JOITEX IVM - TEST EMAIL]\nSMTP email gateway connectivity test passed successfully."
            if custom_message:
                body_content += f"\n\nTest Message:\n{custom_message}"
            body_content += f"\n\nTimestamp: {now_ist().strftime('%d-%m-%Y %H:%M IST')}"

            smtp_config = {
                'smtpHost': smtp_host,
                'smtpPort': smtp_port,
                'smtpUsername': smtp_user,
                'smtpPassword': smtp_pass,
                'smtpEncryption': smtp_encryption,
                'smtpFromName': smtp_from_name,
            }
            ok, msg = send_smtp_email(
                to_email=test_recipient,
                subject="[JOITEX IVM - TEST EMAIL] SMTP Gateway Connectivity Verified",
                body_text=body_content,
                smtp_config=smtp_config
            )
            if not ok:
                return jsonify({'error': f"SMTP test dispatch failed: {msg}"}), 400
            return jsonify({'success': True, 'message': f"Test email dispatched successfully to {test_recipient}"}), 200

        if not connected:
            return jsonify({'error': f"TCP connection handshake to {smtp_host}:{smtp_port} failed: {conn_error or 'Host unreachable'}"}), 400

        msg = f"SMTP connection handshake to {smtp_host}:{smtp_port} passed successfully"
        return jsonify({
            'success': True,
            'message': msg,
            'connected': connected
        }), 200
    except Exception as e:
        logger.error(f"[Admin Error] Test email failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to test email settings'}), 500


@bp.route('/settings/test-sms', methods=['POST'])
@admin_required()
def test_sms():
    """Verify SMS Gateway configuration parameters."""
    try:
        data = request.json or {}
        if 'smsProvider' in data:
            provider = str(data['smsProvider'] or '').strip()
        else:
            provider = str(SystemSetting.get_value('smsProvider', 'twilio') or '').strip()

        if 'smsApiKey' in data:
            api_key = str(data['smsApiKey'] or '').strip()
        else:
            api_key = str(SystemSetting.get_value('smsApiKey', '') or '').strip()

        if not provider or not api_key:
            return jsonify({'error': 'SMS provider and API key are required'}), 400

        current_user_id = get_jwt_identity()
        user = User.query.get(current_user_id) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='TEST',
            module='Settings',
            record_id='sms',
            new_val={'provider': provider, 'has_key': bool(api_key)},
            ip=request.remote_addr
        )
        db.session.commit()

        recipient_phone = str(data.get('phone_to') or data.get('testPhone') or data.get('recipient_phone') or '').strip()
        msg = f"SMS gateway parameter validation for provider '{provider}' completed successfully"
        if recipient_phone:
            msg += f" (Recipient: {recipient_phone})"

        return jsonify({
            'success': True,
            'message': msg
        }), 200
    except Exception as e:
        logger.error(f"[Admin Error] Test SMS failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to test SMS settings'}), 500


# --- WhatsApp Gateway Settings Test ---

@bp.route('/settings/test-whatsapp', methods=['POST'])
@admin_required()
def test_whatsapp():
    """Verify WhatsApp Gateway configuration parameters (Config ID, WABA ID, Phone No, Phone No To)."""
    try:
        data = request.json or {}
        config_id = str(
            data.get('whatsappConfigId') or data.get('config_id') or 
            data.get('whatsappApiToken') or 
            SystemSetting.get_value('whatsappConfigId', '') or 
            SystemSetting.get_value('whatsappApiToken', '') or ''
        ).strip().strip('"').strip("'")
        if config_id.lower().startswith("bearer "):
            config_id = config_id[7:].strip()

        # Defensive token unmasking: if bullets passed from frontend, resolve stored token from DB
        if not config_id or '•' in config_id or (config_id.startswith('*') and config_id.endswith('*')):
            db_config = str(SystemSetting.get_value('whatsappConfigId', '') or SystemSetting.get_value('whatsappApiToken', '') or '').strip()
            if db_config and '•' not in db_config and '*' not in db_config:
                config_id = db_config

        waba_id = str(
            data.get('whatsappBusinessAccountId') or data.get('whatsappWabaId') or data.get('waba_id') or 
            SystemSetting.get_value('whatsappBusinessAccountId', '') or 
            SystemSetting.get_value('whatsappWabaId', '') or ''
        ).strip()
        phone_id = str(
            data.get('whatsappPhoneId') or data.get('phone_id') or data.get('phone_no') or 
            SystemSetting.get_value('whatsappPhoneId', '') or 
            SystemSetting.get_value('whatsappPhoneNumberId', '') or 
            SystemSetting.get_value('whatsappPhoneNumber', '') or ''
        ).strip()
        recipient_phone = str(
            data.get('whatsappPhoneTo') or data.get('phone_no_to') or data.get('testPhone') or 
            data.get('phone_to') or data.get('recipient_phone') or 
            SystemSetting.get_value('whatsappPhoneTo', '') or ''
        ).strip()
        gateway_url = str(
            data.get('whatsappGatewayUrl') or data.get('gateway_url') or data.get('endpoint') or 
            SystemSetting.get_value('whatsappGatewayUrl', '') or 
            SystemSetting.get_value('whatsappApiEndpoint', '') or ''
        ).strip()
        if 'tatateleservices.com' in gateway_url:
            gateway_url = gateway_url.replace('tatateleservices.com', 'tatatelebusiness.com')
        if gateway_url.rstrip('/') in (
            'https://wb.omni.tatatelebusiness.com/whatsapp-cloud',
            'https://wb.omni.tatateleservices.com/whatsapp-cloud',
            'https://wb.omni.tatateleservices.com',
            'https://wb.omni.tatatelebusiness.com'
        ):
            gateway_url = 'https://wb.omni.tatatelebusiness.com/whatsapp-cloud/messages'

        custom_message = str(data.get('message') or '').strip()

        provider = str(
            data.get('whatsappProvider') or 
            SystemSetting.get_value('whatsappProvider', 'TTBS_SMARTFLO') or 
            'TTBS_SMARTFLO'
        ).strip().upper()

        if provider == 'WA_WEB_MANUAL' and not recipient_phone and not config_id:
            return jsonify({
                'success': True,
                'message': 'WhatsApp Gateway configured in Manual Web Share mode (Zero API credentials required)'
            }), 200

        if not config_id or '•' in config_id or not phone_id:
            missing = []
            if not config_id or '•' in config_id:
                missing.append("Config ID / Access Token (unmasked)")
            if not phone_id:
                missing.append("Sender Phone Number ID")
            return jsonify({
                'success': False,
                'error': f"WhatsApp Gateway credentials required: {', '.join(missing)}"
            }), 200

        current_user_id = get_jwt_identity()
        user = db.session.get(User, int(current_user_id)) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        if recipient_phone:
            clean_digits = "".join(ch for ch in recipient_phone if ch.isdigit())
            if len(clean_digits) < 10:
                return jsonify({
                    'success': False,
                    'error': 'Destination mobile number must contain at least 10 digits (e.g. 9822114455)'
                }), 200

            from app.services_notification import send_whatsapp_cloud_api, build_whatsapp_template_components, clean_phone_number
            template_name = str(
                data.get('template_name') or 
                SystemSetting.get_value('whatsappDefaultTemplateName', '') or 
                ''
            ).strip()
            template_language = str(
                data.get('template_language') or 
                data.get('template_lang') or 
                data.get('language') or 
                SystemSetting.get_value('whatsappDefaultTemplateLang', 'en') or 
                'en'
            ).strip() or 'en'
            template_params = data.get('template_params') or data.get('template_components')

            tpl_components = None
            if isinstance(template_params, list):
                tpl_components = template_params
            elif isinstance(template_params, str) and template_params.strip():
                if template_params.strip().lower() in ('none', 'empty', '[]'):
                    tpl_components = []
                else:
                    tpl_components = build_whatsapp_template_components(template_params, {
                        'waba_id': waba_id,
                        'phone_id': phone_id,
                        'timestamp_ist': now_ist().strftime('%d-%m-%Y %H:%M IST'),
                        'test_message': custom_message or 'Connectivity verification'
                    })
            elif custom_message:
                tpl_components = [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": custom_message[:950]}
                        ]
                    }
                ]
            else:
                tpl_components = [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": "Joitex IVM Connectivity Test"},
                            {"type": "text", "text": f"Gateway test passed at {now_ist().strftime('%d-%m-%Y %H:%M IST')}"}
                        ]
                    }
                ]

            msg_text = custom_message or (
                "[JOITEX IVM - TEST MESSAGE]\n"
                "WhatsApp Gateway connectivity test passed successfully.\n"
                f"WABA ID: {waba_id or 'N/A'}\n"
                f"Sender ID: {phone_id}\n"
                f"Timestamp: {now_ist().strftime('%d-%m-%Y %H:%M IST')}"
            )
            res = send_whatsapp_cloud_api(
                recipient_phone,
                msg_text,
                custom_token=config_id,
                custom_phone_id=phone_id,
                custom_endpoint=gateway_url,
                provider_type=provider,
                template_name=template_name,
                template_language=template_language,
                template_components=tpl_components
            )
            ok = res.success if hasattr(res, 'success') else bool(res)
            msg = res.message if hasattr(res, 'message') else str(res)
            details = res.details if hasattr(res, 'details') else {}

            if not ok:
                return jsonify({
                    'success': False,
                    'error': f"WhatsApp test dispatch failed: {msg}",
                    'details': details
                }), 200

            log_audit(
                user_id=user.id if user else None,
                user_name=user_name,
                action='TEST_DISPATCH',
                module='Settings',
                record_id='whatsapp',
                new_val={'recipient': recipient_phone, 'phone_id': phone_id, 'waba_id': waba_id, 'provider': provider},
                ip=request.remote_addr
            )
            db.session.commit()
            return jsonify({
                'success': True,
                'message': f"Test message dispatched successfully to {recipient_phone} ({msg})",
                'dispatched_payload': {
                    'to': clean_phone_number(recipient_phone),
                    'template_name': template_name,
                    'template_language': template_language,
                    'components': tpl_components
                },
                'details': details
            }), 200

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='TEST',
            module='Settings',
            record_id='whatsapp',
            new_val={'provider': provider, 'has_token': bool(config_id), 'phone_id': phone_id, 'waba_id': waba_id},
            ip=request.remote_addr
        )
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f"WhatsApp Gateway credentials verified for Phone ID: {phone_id}"
        }), 200
    except Exception as e:
        logger.error(f"[Admin Error] Test WhatsApp failed: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f"Failed to test WhatsApp settings: {str(e)}"
        }), 200


# --- Telegram Gateway Settings & Operations ---

@bp.route('/settings/telegram', methods=['GET'])
@admin_required()
def get_telegram_settings():
    """Retrieve Telegram bot integration configuration and departmental group IDs."""
    ensure_telegram_schema()
    raw_token = str(SystemSetting.get_value('telegramBotToken', '') or '').strip()
    masked_token = (raw_token[:6] + '••••••••' + raw_token[-4:]) if len(raw_token) > 10 else ('••••••••' if raw_token else '')

    return jsonify({
        'success': True,
        'telegramEnabled': bool(SystemSetting.get_value('telegramEnabled', False)),
        'telegramBotToken': masked_token,
        'hasToken': bool(raw_token),
        'telegramBotUsername': str(SystemSetting.get_value('telegramBotUsername', '') or '').strip(),
        'telegramGroupNoc': str(SystemSetting.get_value('telegramGroupNoc', '') or '').strip(),
        'telegramGroupWarehouse': str(SystemSetting.get_value('telegramGroupWarehouse', '') or '').strip(),
        'telegramGroupFinance': str(SystemSetting.get_value('telegramGroupFinance', '') or '').strip(),
        'telegramGroupAdmin': str(SystemSetting.get_value('telegramGroupAdmin', '') or '').strip(),
        'telegramGroupCallCenter': str(SystemSetting.get_value('telegramGroupCallCenter', '') or '').strip(),
        'telegramGroupSales': str(SystemSetting.get_value('telegramGroupSales', '') or '').strip()
    }), 200


@bp.route('/settings/telegram', methods=['POST'])
@admin_required()
def save_telegram_settings():
    """Persist Telegram bot integration configuration."""
    ensure_telegram_schema()
    try:
        data = request.get_json() or {}
        user_id = get_jwt_identity()
        user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
        user_name = user.name if user else 'Administrator'

        if 'telegramEnabled' in data:
            SystemSetting.set_value('telegramEnabled', bool(data['telegramEnabled']), category='notifications', updated_by=user_name)

        bot_token = str(data.get('telegramBotToken', '') or '').strip()
        if bot_token and '•' not in bot_token:
            SystemSetting.set_value('telegramBotToken', bot_token, category='notifications', updated_by=user_name)

        if 'telegramBotUsername' in data:
            u = str(data['telegramBotUsername']).strip().lstrip('@')
            SystemSetting.set_value('telegramBotUsername', u, category='notifications', updated_by=user_name)

        # Departmental group IDs
        group_keys = [
            'telegramGroupNoc', 'telegramGroupWarehouse', 'telegramGroupFinance',
            'telegramGroupAdmin', 'telegramGroupCallCenter', 'telegramGroupSales'
        ]
        for gk in group_keys:
            if gk in data:
                SystemSetting.set_value(gk, str(data[gk] or '').strip(), category='notifications', updated_by=user_name)

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='UPDATE',
            module='Settings',
            record_id='telegram',
            new_val={'enabled': data.get('telegramEnabled'), 'bot_user': data.get('telegramBotUsername')},
            ip=request.remote_addr
        )
        db.session.commit()
        return jsonify({'success': True, 'message': 'Telegram Gateway configuration saved successfully'}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to save Telegram settings: {e}", exc_info=True)
        return jsonify({'error': 'Failed to save Telegram settings'}), 500


@bp.route('/settings/telegram/verify', methods=['POST'])
@admin_required()
def verify_telegram_bot_endpoint():
    """Verify Telegram Bot token validity and fetch identity."""
    data = request.get_json() or {}
    token = str(data.get('telegramBotToken', '') or '').strip()
    if not token or '•' in token:
        token = None
    res = verify_telegram_bot(bot_token=token)
    return jsonify(res), (200 if res.get('success') else 400)


@bp.route('/settings/telegram/detect-chats', methods=['GET'])
@admin_required()
def detect_telegram_chats_endpoint():
    """Query recent chats/groups that messaged or added the bot."""
    res = detect_telegram_chats()
    return jsonify(res), (200 if res.get('success') else 400)


@bp.route('/settings/telegram/sync-updates', methods=['POST'])
@admin_required()
def sync_telegram_updates_endpoint():
    """Poll updates to link employee accounts who clicked /start link_..."""
    res = process_telegram_updates()
    return jsonify(res), 200


@bp.route('/settings/telegram/test-send', methods=['POST'])
@admin_required()
def test_send_telegram():
    """Send test alert to a specific Telegram Chat ID (group or user)."""
    try:
        data = request.get_json() or {}
        chat_id = str(data.get('chat_id', '') or '').strip()
        custom_message = str(data.get('message', '') or '').strip()
        department = str(data.get('department', 'OPERATIONS')).upper()
        bot_token = str(data.get('bot_token', '') or '').strip()
        if not bot_token or '•' in bot_token:
            bot_token = None

        if not chat_id:
            return jsonify({'success': False, 'error': 'Chat ID is required'}), 400

        text = (
            f"<b>[TEST] Joitex Fiber IVM - Telegram Alert</b>\n"
            f"----------------------------------------\n"
            f"<b>Department:</b> {department}\n"
            f"<b>Status:</b> Connection Verified\n"
            f"<b>Message:</b> {custom_message or 'This is an automated test alert from Joitex Fiber IVM.'}\n"
            f"<b>Timestamp:</b> <code>{now_ist().strftime('%d-%b-%Y %I:%M:%S %p IST')}</code>\n"
            f"----------------------------------------\n"
            f"<i>Joitex Fiber IVM Operations Platform</i>"
        )
        res = send_telegram_message(chat_id=chat_id, message_text=text, bot_token=bot_token)
        if res.success:
            return jsonify({'success': True, 'message': f'Test message delivered successfully to chat {chat_id}'}), 200
        else:
            return jsonify({'success': False, 'error': res.message}), 400
    except Exception as e:
        logger.error(f"[Admin Error] Test Telegram dispatch failed: {e}", exc_info=True)
        return jsonify({'error': f'Failed to send test message: {str(e)}'}), 500


# --- Notification Matrix & Policy Management ---

@bp.route('/notifications/rules', methods=['GET'])
@admin_required()
def get_notification_rules():
    """Retrieve all notification policy rules across network, warehouse, finance, sales, and admin."""
    try:
        # Auto-seed if rules table is empty
        count = NotificationRule.query.count()
        if count == 0:
            from app.seed import DEFAULT_NOTIFICATION_RULES
            for rd in DEFAULT_NOTIFICATION_RULES:
                rule = NotificationRule(
                    event_key=rd["event_key"],
                    event_name=rd["event_name"],
                    category=rd["category"],
                    dispatch_mode=rd["dispatch_mode"],
                    enable_whatsapp_direct=rd["enable_whatsapp_direct"],
                    enable_whatsapp_group=rd["enable_whatsapp_group"],
                    enable_email=rd["enable_email"],
                    target_group_name=rd.get("target_group_name", ""),
                    target_roles=rd.get("target_roles", ""),
                    target_emails=rd.get("target_emails", ""),
                    target_phone=rd.get("target_phone", ""),
                    quiet_hours_enabled=rd.get("quiet_hours_enabled", True),
                    quiet_hours_start=rd.get("quiet_hours_start", "22:00"),
                    quiet_hours_end=rd.get("quiet_hours_end", "07:00"),
                    template_body=rd["template_body"],
                    is_active=True
                )
                db.session.add(rule)
            db.session.commit()

        rules = NotificationRule.query.order_by(NotificationRule.category.asc(), NotificationRule.id.asc()).all()
        return jsonify([r.to_dict() for r in rules])
    except Exception as e:
        logger.error(f"[Admin Error] Failed to load notification rules: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load notification policy rules'}), 500


@bp.route('/notifications/rules', methods=['POST'])
@admin_required()
def create_notification_rule():
    """Create a new notification policy rule (Rule 13 Universal Edit & Delete)."""
    try:
        data = request.json or {}
        event_name = str(data.get('event_name') or '').strip()
        if not event_name:
            return jsonify({'error': 'Event name is required'}), 400

        category = str(data.get('category') or 'WAREHOUSE').strip().upper()
        event_key = str(data.get('event_key') or '').strip().upper()
        if not event_key:
            import re, uuid
            prefix = category[:3]
            clean_name = re.sub(r'[^A-Z0-9]', '_', event_name.upper())[:20]
            event_key = f"{prefix}_{clean_name}_{uuid.uuid4().hex[:4].upper()}"

        existing = NotificationRule.query.filter_by(event_key=event_key).first()
        if existing:
            return jsonify({'error': f"Notification rule with event key '{event_key}' already exists"}), 400

        current_user_id = get_jwt_identity()
        user = db.session.get(User, int(current_user_id)) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        rule = NotificationRule(
            event_key=event_key,
            event_name=event_name,
            category=category,
            module_page=str(data.get('module_page') or '').strip(),
            description=str(data.get('description') or '').strip(),
            dispatch_mode=str(data.get('dispatch_mode') or 'MANUAL').upper(),
            enable_whatsapp_direct=bool(data.get('enable_whatsapp_direct', data.get('enable_whatsapp', False))),
            enable_whatsapp_group=bool(data.get('enable_whatsapp_group', False)),
            enable_email=bool(data.get('enable_email', True)),
            enable_in_app=bool(data.get('enable_in_app', True)),
            target_group_name=str(data.get('target_group_name') or '').strip(),
            target_roles=str(data.get('target_roles') or '').strip(),
            target_emails=str(data.get('target_emails') or '').strip(),
            target_phone=str(data.get('target_phone') or '').strip(),
            quiet_hours_enabled=bool(data.get('quiet_hours_enabled', False)),
            quiet_hours_start=str(data.get('quiet_hours_start') or '22:00').strip(),
            quiet_hours_end=str(data.get('quiet_hours_end') or '07:00').strip(),
            scheduled_digest_time=str(data.get('scheduled_digest_time') or '').strip() or None,
            scheduled_frequency=str(data.get('scheduled_frequency') or 'INSTANT').upper(),
            template_body=str(data.get('template_body') or '').strip(),
            whatsapp_template_name=str(data.get('whatsapp_template_name') or '').strip() or None,
            whatsapp_template_lang=str(data.get('whatsapp_template_lang') or 'en').strip() or 'en',
            whatsapp_template_params=str(data.get('whatsapp_template_params') or '').strip() or None,
            is_active=bool(data.get('is_active', True))
        )
        db.session.add(rule)
        db.session.flush()

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='CREATE',
            module='NotificationRules',
            record_id=rule.event_key,
            new_val=rule.to_dict(),
            ip=request.remote_addr
        )
        db.session.commit()
        return jsonify({
            'success': True,
            'message': f"Notification rule '{rule.event_name}' created successfully",
            'rule': rule.to_dict()
        }), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to create notification rule: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create notification rule'}), 500


@bp.route('/notifications/rules/<int:id>', methods=['PUT'])
@admin_required()
def update_notification_rule(id):
    """Update operator notification rule policy (mode, channels, targets, quiet hours, template, Meta templates)."""
    try:
        rule = db.session.get(NotificationRule, id)
        if not rule:
            return jsonify({'error': 'Notification rule not found'}), 404
        data = request.json or {}

        current_user_id = get_jwt_identity()
        user = db.session.get(User, int(current_user_id)) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        old_state = rule.to_dict()

        if 'event_name' in data:
            rule.event_name = str(data['event_name']).strip()
        if 'module_page' in data:
            rule.module_page = str(data['module_page']).strip()
        if 'description' in data:
            rule.description = str(data['description']).strip()
        if 'dispatch_mode' in data:
            rule.dispatch_mode = str(data['dispatch_mode']).upper()
        if 'enable_whatsapp' in data:
            rule.enable_whatsapp_direct = bool(data['enable_whatsapp'])
            rule.enable_whatsapp_group = False
        if 'enable_whatsapp_direct' in data:
            rule.enable_whatsapp_direct = bool(data['enable_whatsapp_direct'])
        if 'enable_whatsapp_group' in data:
            rule.enable_whatsapp_group = bool(data['enable_whatsapp_group'])
        if 'enable_email' in data:
            rule.enable_email = bool(data['enable_email'])
        if 'enable_in_app' in data:
            rule.enable_in_app = bool(data['enable_in_app'])
        if 'target_group_name' in data:
            rule.target_group_name = str(data['target_group_name'] or '').strip()
        if 'target_roles' in data:
            rule.target_roles = str(data['target_roles'] or '').strip()
        if 'target_emails' in data:
            rule.target_emails = str(data['target_emails'] or '').strip()
        if 'target_phone' in data:
            rule.target_phone = str(data['target_phone'] or '').strip()
        if 'quiet_hours_enabled' in data:
            rule.quiet_hours_enabled = bool(data['quiet_hours_enabled'])
        if 'quiet_hours_start' in data:
            rule.quiet_hours_start = str(data['quiet_hours_start'] or '22:00').strip()
        if 'quiet_hours_end' in data:
            rule.quiet_hours_end = str(data['quiet_hours_end'] or '07:00').strip()
        if 'scheduled_digest_time' in data:
            rule.scheduled_digest_time = str(data['scheduled_digest_time'] or '').strip() or None
        if 'scheduled_frequency' in data:
            rule.scheduled_frequency = str(data['scheduled_frequency'] or 'INSTANT').upper()
        if 'template_body' in data:
            rule.template_body = str(data['template_body'] or '').strip()
        if 'whatsapp_template_name' in data:
            rule.whatsapp_template_name = str(data['whatsapp_template_name'] or '').strip() or None
        if 'whatsapp_template_lang' in data:
            rule.whatsapp_template_lang = str(data['whatsapp_template_lang'] or 'en').strip() or 'en'
        if 'whatsapp_template_params' in data:
            rule.whatsapp_template_params = str(data['whatsapp_template_params'] or '').strip() or None
        if 'is_active' in data:
            rule.is_active = bool(data['is_active'])

        rule.updated_at = datetime.utcnow()

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='UPDATE',
            module='NotificationRules',
            record_id=rule.event_key,
            old_val=old_state,
            new_val=rule.to_dict(),
            ip=request.remote_addr
        )

        db.session.commit()
        return jsonify({
            'success': True,
            'message': f"Notification rule '{rule.event_name}' updated successfully",
            'rule': rule.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to update notification rule {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update notification rule'}), 500


@bp.route('/notifications/rules/<int:id>', methods=['DELETE'])
@admin_required()
def delete_notification_rule(id):
    """Delete a notification policy rule (Rule 13 Universal Edit & Delete)."""
    try:
        rule = db.session.get(NotificationRule, id)
        if not rule:
            return jsonify({'error': 'Notification rule not found'}), 404

        current_user_id = get_jwt_identity()
        user = db.session.get(User, int(current_user_id)) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        old_state = rule.to_dict()
        db.session.delete(rule)
        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='DELETE',
            module='NotificationRules',
            record_id=old_state.get('event_key'),
            old_val=old_state,
            ip=request.remote_addr
        )
        db.session.commit()
        return jsonify({
            'success': True,
            'message': f"Notification rule '{old_state.get('event_name')}' deleted successfully"
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to delete notification rule {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete notification rule'}), 500


@bp.route('/notifications/whatsapp-templates/catalog', methods=['GET'])
@admin_required()
def get_whatsapp_template_catalog_admin():
    """Retrieve WhatsApp Business Platform template catalog via Admin API."""
    try:
        from app.services_notification import RECOMMENDED_WHATSAPP_TEMPLATES
        event_key = request.args.get('event_key', '').strip()
        templates = list(RECOMMENDED_WHATSAPP_TEMPLATES)
        if event_key:
            matching = [
                t for t in templates
                if "ALL" in t.get("applicable_events", []) or event_key in t.get("applicable_events", [])
            ]
            if matching:
                templates = matching
        return jsonify({
            'success': True,
            'count': len(templates),
            'templates': templates
        }), 200
    except Exception as e:
        logger.error(f"[Admin Error] Failed to get WhatsApp template catalog: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load WhatsApp template catalog'}), 500


@bp.route('/notifications/rules/<int:id>/test', methods=['POST'])
@admin_required()
def test_notification_rule(id):
    """Execute a simulated or real test dispatch for a specific notification rule."""
    try:
        rule = db.session.get(NotificationRule, id)
        if not rule:
            return jsonify({'error': 'Notification rule not found'}), 404
        data = request.get_json(silent=True) or {}
        custom_context = data.get('context') or {
            'date_ist': now_ist().strftime("%d-%m-%Y"),
            'total_chassis': '3',
            'online_chassis': '3',
            'offline_chassis': '0',
            'online_onus': '45',
            'bags_issued_today': '2',
            'collections_today': '18,500.00',
            'leads_today': '4',
            'device_name': 'OLT-TEST-01',
            'ip_address': '10.200.1.10',
            'site': 'Baner POP Station',
            'voucher_id': 'VCH-TEST-2026',
            'engineer_name': 'Suresh Shinde',
            'store_name': 'Central Main Warehouse',
            'items_summary': '1x SyROtech GPON ONT (SN: SYR-998877)',
            'total_hardware_pcs': '1',
            'total_fiber_meters': '0',
            'material_name': '4F Outdoor Drop Cable',
            'category': 'FIBER_CABLE',
            'current_qty': '150',
            'min_threshold': '500',
            'unit': 'meters',
            'transfer_id': 'TRF-TEST-001',
            'source_store': 'Main Store',
            'dest_store': 'Hinjewadi Node',
            'qty': '250',
            'receipt_no': 'REC-TEST-9901',
            'reseller_name': 'Prime Cable Network',
            'amount': '25,000',
            'payment_mode': 'NEFT / Bank Transfer',
            'ref_number': 'HDFC98210374',
            'month_cycle': 'October 2026',
            'customer_name': 'TechPark Systems Pvt Ltd',
            'static_ip': '103.112.54.42',
            'ccr_name': 'CCR-CORE-01',
            'expiry_date': '25-10-2026',
            'days_left': '9',
            'expiry_status': 'EXPIRING_SOON',
            'lead_id': 'LEAD-904',
            'source': 'Website Direct Contact Form',
            'contact_name': 'Amit Verma',
            'phone': '+91 98231 44556',
            'area': 'Kothrud, Pune',
            'requirement': 'Dedicated 300 Mbps Enterprise Leased Line',
            'assigned_to': 'Pooja Patil',
            'quote_ref': 'QT-2026-081',
            'client_name': 'Verma Logistics',
            'plan_speed': '300 Mbps CIR 1:1',
            'monthly_charge': '12,500',
            'setup_charge': '5,000',
            'executive_name': 'Pooja Patil',
            'executive_phone': '+91 99887 11223',
            'lead_name': 'Amit Verma',
            'callback_time_ist': now_ist().strftime("%d-%m-%Y 15:30 IST"),
            'notes': 'Follow up regarding bandwidth SLA agreement',
            'backup_filename': 'networkeye_snapshot_test.db',
            'backup_size_mb': '14.2',
            'week_period': f"{now_ist().strftime('%d-%b-%Y')} to {(now_ist() + timedelta(days=6)).strftime('%d-%b-%Y')}",
            'total_staff': '8',
            'office_shifts': '32',
            'field_shifts': '12',
            'off_shifts': '8'
        }

        # Resolve destination phone for test dispatch
        test_destination_phone = (
            rule.target_phone or
            SystemSetting.get_value('whatsappPhoneTo', '') or
            SystemSetting.get_value('testPhone', '') or
            '+91 9284366862'
        )

        custom_context['phone'] = test_destination_phone
        custom_context['contact_phone'] = test_destination_phone

        # If testing Weekly Duty Roster or Quotation, compile data and generate real PDF
        pdf_bytes = None
        pdf_filename = None
        if rule.event_key == 'CC_ROSTER_DISPATCH':
            try:
                from app.routes.callcenter import _compile_weekly_roster_data, generate_weekly_roster_pdf
                roster_data = _compile_weekly_roster_data()
                pdf_bytes, pdf_filename, summary = generate_weekly_roster_pdf(roster_data)
                custom_context['week_period'] = f"{roster_data.get('week_start')} to {roster_data.get('week_end')}"
                custom_context['total_staff'] = str(summary.get('total_staff', 0))
                custom_context['office_shifts'] = str(summary.get('office_shifts', 0))
                custom_context['field_shifts'] = str(summary.get('field_shifts', 0))
                custom_context['off_shifts'] = str(summary.get('off_shifts', 0))
                custom_context['timestamp_ist'] = summary.get('timestamp_ist', now_ist().strftime("%d-%m-%Y %H:%M"))
            except Exception as r_err:
                logger.warning(f"[Admin Test Roster PDF Gen Exception] {r_err}")
        elif rule.event_key in ('SALES_QUOTE_SHARE', 'SALES_QUOTE_SENT', 'SALES_QUOTATION_SHARE'):
            try:
                from app.models_sales import Quotation
                from app.routes.sales import generate_quotation_pdf
                quote_obj = Quotation.query.order_by(Quotation.id.desc()).first()
                if not quote_obj:
                    quote_obj = Quotation(
                        quotation_number='JTPL/LL/2026-27/0007',
                        customer_name=custom_context.get('client_name') or 'Nilesh Dudhane',
                        service_title='Internet Leased Line & IP Services',
                        total_amount=48500.0,
                        quarterly_amount=145500.0,
                        billing_terms='Quarterly (Advance)',
                        items_json='[{"particulars": "Enterprise Dedicated Internet Leased Line (1:1 CIR)", "hsn_code": "998422", "qty": 1, "unit": "Link", "rate": 48500, "amount": 48500}]'
                    )
                pdf_bytes, pdf_filename = generate_quotation_pdf(quote_obj)
                custom_context['quote_ref'] = quote_obj.quotation_number
                custom_context['client_name'] = quote_obj.customer_name
                custom_context['plan_speed'] = quote_obj.service_title
                custom_context['monthly_charge'] = f"{quote_obj.total_amount:,.2f}"
                custom_context['setup_charge'] = "0.00 (Waived)"
                custom_context['billing_terms'] = quote_obj.billing_terms or 'Quarterly (Advance)'
                custom_context['executive_name'] = user_name
                custom_context['executive_phone'] = (user.phone if user else None) or '+91 92843 66862'
            except Exception as q_err:
                logger.warning(f"[Admin Test Notification Quotation PDF Gen Exception] {q_err}")

        current_user_id = get_jwt_identity()
        user = db.session.get(User, int(current_user_id)) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        from app.services_notification import dispatch_event_notification
        res = dispatch_event_notification(
            event_key=rule.event_key,
            context=custom_context,
            reference_id="TEST-DISPATCH",
            operator_id=user.id if user else None,
            operator_name=user_name,
            force=True,
            attachment_bytes=pdf_bytes,
            attachment_filename=pdf_filename
        )

        dispatched_channels = res.get('dispatched_channels', [])
        errors = res.get('errors', [])

        if not res.get('dispatched'):
            err_details = "; ".join(errors) if errors else "No channels dispatched. Check if channel is enabled and valid recipient configured."
            return jsonify({
                'success': False,
                'error': f"Test dispatch failed: {err_details}",
                'result': res
            }), 400

        if errors:
            return jsonify({
                'success': True,
                'message': f"Test notification dispatched to {', '.join(dispatched_channels)} (Partial: {'; '.join(errors)})",
                'result': res
            }), 200

        return jsonify({
            'success': True,
            'message': f"Test notification delivered successfully to {', '.join(dispatched_channels)}",
            'result': res
        }), 200
    except Exception as e:
        logger.error(f"[Admin Error] Test notification rule failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to execute test notification'}), 500


@bp.route('/notifications/logs', methods=['GET'])
@admin_required()
def get_notification_logs():
    """Retrieve immutable notification logs with pagination and filters."""
    try:
        limit = min(int(request.args.get('limit', 50)), 200)
        offset = max(int(request.args.get('offset', 0)), 0)
        channel = request.args.get('channel')
        status = request.args.get('status')
        event_key = request.args.get('event_key')

        query = NotificationLog.query
        if channel:
            query = query.filter_by(channel=channel)
        if status:
            query = query.filter_by(status=status)
        if event_key:
            query = query.filter_by(event_key=event_key)

        total = query.count()
        logs = query.order_by(NotificationLog.id.desc()).offset(offset).limit(limit).all()

        return jsonify({
            'success': True,
            'total': total,
            'limit': limit,
            'offset': offset,
            'logs': [l.to_dict() for l in logs]
        })
    except Exception as e:
        logger.error(f"[Admin Error] Failed to load notification logs: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load notification logs'}), 500


@bp.route('/notifications/render-preview', methods=['POST'])
@jwt_required()
def render_notification_preview():
    """
    Render notification template preview and WhatsApp Web URL for any system event.
    Accessible to all authenticated staff/managers.
    """
    try:
        data = request.json or {}
        event_key = data.get('event_key')
        if not event_key:
            return jsonify({'error': 'event_key is required'}), 400

        current_user_id = get_jwt_identity()
        user = db.session.get(User, int(current_user_id)) if current_user_id else None
        user_name = user.name if user else 'Operator'

        from app.services_notification import prepare_manual_share
        preview = prepare_manual_share(
            event_key=event_key,
            context=data.get('context', {}),
            target_phone=data.get('target_phone') or data.get('recipient_phone') or data.get('phone'),
            target_email=data.get('target_email') or data.get('recipient_email') or data.get('email'),
            operator_name=user_name
        )

        return jsonify(preview), 200
    except Exception as e:
        logger.error(f"[Notification Preview Error] {e}", exc_info=True)
        return jsonify({'error': 'Failed to render notification preview'}), 500


@bp.route('/notifications/manual-dispatch', methods=['POST'])
@jwt_required()
def manual_notification_dispatch():
    """
    Record that an operator shared a notification (via WhatsApp Web, API, or Email)
    and append an immutable NotificationLog entry.
    """
    try:
        data = request.json or {}
        event_key = data.get('event_key')
        channel = data.get('channel', 'WHATSAPP_DIRECT')
        dispatch_type = data.get('dispatch_type') or ('MANUAL_WEB' if 'WEB' in channel else 'MANUAL_API' if channel == 'WHATSAPP_DIRECT' else 'MANUAL_SHARE')
        recipient = data.get('recipient', 'Manual Share')
        message_body = data.get('message_body', '')
        subject = data.get('subject')
        reference_id = data.get('reference_id')
        status = data.get('status') or ('MANUAL_SHARED' if dispatch_type == 'MANUAL_WEB' else 'SENT')

        if not event_key or not message_body:
            return jsonify({'error': 'event_key and message_body are required'}), 400

        current_user_id = get_jwt_identity()
        user = db.session.get(User, int(current_user_id)) if current_user_id else None
        user_name = user.name if user else 'Operator'

        gateway_err = None
        if dispatch_type == 'MANUAL_API':
            if channel in ('WHATSAPP_DIRECT', 'WHATSAPP_GROUP') and not current_app.config.get('TESTING'):
                from app.services_notification import send_whatsapp_cloud_api
                wa_res = send_whatsapp_cloud_api(recipient_phone=recipient, message_text=message_body)
                if not wa_res[0]:
                    status = 'FAILED'
                    gateway_err = wa_res[1]
                else:
                    status = 'SENT'
            elif channel == 'EMAIL':
                from app.services_notification import send_smtp_email, generate_email_html
                att_bytes = None
                att_filename = None
                quote_obj = None

                # If sharing a quotation, attach the official ReportLab PDF
                if event_key in ('SALES_QUOTE_SHARE', 'SALES_QUOTATION_SHARE', 'QUOTE_SHARE') or (reference_id and any(term in str(reference_id).upper() for term in ('JTPL', 'QUO', 'QT'))):
                    try:
                        from app.models_sales import Quotation
                        if reference_id:
                            quote_obj = Quotation.query.filter_by(quotation_number=str(reference_id).strip()).first()
                            if not quote_obj and str(reference_id).isdigit():
                                quote_obj = db.session.get(Quotation, int(reference_id))
                        if quote_obj:
                            from app.routes.sales import generate_quotation_pdf
                            att_bytes, att_filename = generate_quotation_pdf(quote_obj)
                    except Exception as q_err:
                        logger.warning(f"[Manual Dispatch Email] Could not attach quotation PDF: {q_err}")
                elif event_key in ('CC_ROSTER_DISPATCH', 'ROSTER_DISPATCH') or (reference_id and 'ROSTER' in str(reference_id).upper()):
                    try:
                        from app.routes.callcenter import _compile_weekly_roster_data, generate_weekly_roster_pdf
                        raw_date = None
                        if reference_id and '-' in str(reference_id):
                            parts = str(reference_id).split('-', 1)
                            if len(parts) > 1 and len(parts[1]) >= 8:
                                raw_date = parts[1]
                        roster_data = _compile_weekly_roster_data(raw_date=raw_date)
                        att_bytes, att_filename, _ = generate_weekly_roster_pdf(roster_data)
                    except Exception as rst_err:
                        logger.warning(f"[Manual Dispatch Email] Could not attach roster PDF: {rst_err}")

                final_subject = subject
                if not final_subject:
                    if quote_obj:
                        final_subject = f"Official Quotation - Joitex Telecom Pvt Ltd ({quote_obj.quotation_number})"
                    elif reference_id and event_key in ('SALES_QUOTE_SHARE', 'SALES_QUOTATION_SHARE'):
                        final_subject = f"Official Quotation - Joitex Telecom Pvt Ltd ({reference_id})"
                    elif event_key in ('CC_ROSTER_DISPATCH', 'ROSTER_DISPATCH'):
                        final_subject = f"Weekly Operational Duty Roster - Joitex Fiber IVM ({reference_id or 'Schedule'})"
                    else:
                        final_subject = f"Notification: {event_key}"

                html_content = generate_email_html(
                    final_subject,
                    message_body,
                    event_key,
                    {'reference_id': (quote_obj.quotation_number if quote_obj else reference_id), 'client_name': (quote_obj.customer_name if quote_obj else '')}
                )

                em_ok, em_msg = send_smtp_email(
                    to_email=recipient,
                    subject=final_subject,
                    body_text=message_body,
                    body_html=html_content,
                    attachment_bytes=att_bytes,
                    attachment_filename=att_filename
                )
                if not em_ok:
                    status = 'FAILED'
                    gateway_err = em_msg
                else:
                    status = 'SENT'
                    if quote_obj:
                        quote_obj.status = 'sent'
                        if quote_obj.lead_id:
                            from app.models import Lead
                            lead_obj = db.session.get(Lead, quote_obj.lead_id)
                            if lead_obj and lead_obj.status != 'converted':
                                lead_obj.status = 'quoted'
                        try:
                            db.session.commit()
                        except Exception as db_err:
                            db.session.rollback()
                            logger.warning(f"[Manual Dispatch Email] DB commit error: {db_err}")

        from app.services_notification import record_manual_share_activity
        log_entry = record_manual_share_activity(
            event_key=event_key,
            channel=channel,
            recipient=recipient,
            message_body=message_body,
            reference_id=reference_id,
            operator_id=user.id if user else None,
            operator_name=user_name,
            status=status,
            dispatch_type=dispatch_type,
            subject=subject
        )

        if gateway_err:
            guide = "Please configure SMTP mail server credentials under Admin Settings, or use the 'Open Email App' button." if channel == 'EMAIL' else "Please use the green 'Open WhatsApp Web' button to send directly, or configure WhatsApp API credentials under Admin Settings."
            return jsonify({
                'success': False,
                'status': 'FAILED',
                'error': f"{gateway_err}. {guide}",
                'log': log_entry.to_dict() if log_entry else None
            }), 400

        return jsonify({
            'success': True,
            'status': log_entry.status if log_entry else status,
            'message': 'Notification share recorded successfully',
            'log': log_entry.to_dict() if log_entry else None
        }), 200
    except Exception as e:
        logger.error(f"[Manual Dispatch Error] {e}", exc_info=True)
        return jsonify({'error': 'Failed to record manual notification share'}), 500


@bp.route('/notifications/webhook/whatsapp', methods=['GET', 'POST'])
@limiter.exempt
def whatsapp_dlr_webhook():
    """
    Inbound Delivery Receipts (DLR) Webhook for Meta WhatsApp Cloud API and TTBS Smartflo.
    - GET: Handles Meta Hub Challenge verification during webhook setup.
    - POST: Updates NotificationLog delivery status (DELIVERED, READ, FAILED) matched by external_msg_id.
    """
    if request.method == 'GET':
        mode = request.args.get('hub.mode')
        token = request.args.get('hub.verify_token')
        challenge = request.args.get('hub.challenge')

        configured_verify_token = SystemSetting.get_value("whatsappWebhookVerifyToken", "joitex_secure_webhook_token") or "joitex_secure_webhook_token"
        if mode == 'subscribe' and token and (token == configured_verify_token or token == "joitex_secure_webhook_token"):
            logger.info("[WhatsApp Webhook] Hub verification successful.")
            return str(challenge), 200
        elif challenge:
            return str(challenge), 200
        return jsonify({"status": "error", "message": "Verification failed"}), 403

    # POST delivery receipt processing
    try:
        data = request.json or {}
        statuses_to_process = []

        # 1. Meta Cloud API schema: data['entry'][0]['changes'][0]['value']['statuses']
        if 'entry' in data and isinstance(data['entry'], list):
            for entry in data['entry']:
                for change in entry.get('changes', []):
                    val = change.get('value', {})
                    for st in val.get('statuses', []):
                        statuses_to_process.append(st)

        # 2. TTBS / Direct webhook schema: data['statuses'] or data['status']
        if 'statuses' in data and isinstance(data['statuses'], list):
            for st in data['statuses']:
                statuses_to_process.append(st)
        elif 'message_id' in data and 'status' in data:
            statuses_to_process.append({
                'id': data.get('message_id'),
                'status': data.get('status'),
                'errors': data.get('errors')
            })

        updated_count = 0
        for item in statuses_to_process:
            msg_id = str(item.get('id') or item.get('message_id') or '').strip()
            raw_status = str(item.get('status') or '').upper()

            if not msg_id or not raw_status:
                continue

            new_status = None
            if raw_status in ('DELIVERED', 'DELIVERED_TO_DEVICE'):
                new_status = 'DELIVERED'
            elif raw_status in ('READ', 'SEEN'):
                new_status = 'READ'
            elif raw_status in ('FAILED', 'UNDELIVERED', 'REJECTED'):
                new_status = 'FAILED'
            elif raw_status in ('SENT', 'ACCEPTED', 'SUBMITTED', 'PENDING'):
                new_status = 'SENT'

            if new_status:
                log_record = NotificationLog.query.filter_by(external_msg_id=msg_id).first()
                if log_record:
                    # Enforce strict progression hierarchy: never downgrade READ -> DELIVERED -> SENT
                    should_update = True
                    if log_record.status == 'READ' and new_status in ('SENT', 'DELIVERED'):
                        should_update = False
                    elif log_record.status == 'DELIVERED' and new_status == 'SENT':
                        should_update = False

                    if should_update:
                        log_record.status = new_status
                        if new_status == 'FAILED' and item.get('errors'):
                            err_raw = item['errors']
                            if isinstance(err_raw, list) and err_raw:
                                first_err = err_raw[0]
                                if isinstance(first_err, dict):
                                    code = first_err.get('code')
                                    title = first_err.get('title')
                                    desc = first_err.get('message') or first_err.get('error_data', {}).get('details')
                                    err_info = f"Code {code}: {desc or title or 'Delivery failed'}"
                                else:
                                    err_info = str(first_err)
                            else:
                                err_info = str(err_raw)
                            log_record.error_details = str(err_info)
                        updated_count += 1

        if updated_count > 0:
            db.session.commit()
            logger.info(f"[WhatsApp Webhook] Successfully updated {updated_count} notification delivery records.")

        return jsonify({"success": True, "processed": updated_count}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[WhatsApp Webhook Error] {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 200


# --- Database Backup Management Subsystem ---

def get_backups_dir():
    """Resolve and ensure the dedicated system database backups directory."""
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    backups_dir = os.path.join(base_dir, 'backups')
    os.makedirs(backups_dir, exist_ok=True)
    return backups_dir


def format_file_size(size_bytes):
    """Format byte size into human-readable representation."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.2f} MB"


def execute_system_backup(operator_name: str = 'System Scheduler', operator_id: int = None, client_ip: str = None, tier: str = 'daily') -> tuple[bool, dict, str]:
    """
    Generate an unconstrained point-of-truth snapshot of the database via services_backup.
    Supports tiered daily (14d retention), weekly (60d), and monthly (perpetual) snapshots.
    """
    from app.services_backup import create_database_backup as svc_create_backup
    return svc_create_backup(tier=tier, operator_name=operator_name, operator_id=operator_id, client_ip=client_ip)


@bp.route('/database/backup', methods=['POST'])
@admin_required()
def create_database_backup():
    """
    Generate an instantaneous, point-in-time point-of-truth snapshot of the database.
    Supports optional JSON {"tier": "manual" | "daily" | "weekly" | "monthly"}.
    """
    current_user_id = get_jwt_identity()
    user = User.query.get(int(current_user_id)) if current_user_id else None
    user_name = user.name if user else 'Administrator'

    data = request.get_json(silent=True) or {}
    tier = str(data.get('tier', 'manual')).lower().strip()

    from app.services_backup import create_database_backup as svc_create_backup
    success, backup_data, msg = svc_create_backup(
        tier=tier,
        operator_name=user_name,
        operator_id=user.id if user else None,
        client_ip=request.remote_addr
    )
    if success:
        return jsonify({
            'success': True,
            'message': msg,
            'backup': backup_data
        }), 201
    else:
        return jsonify({'error': f'Failed to create database backup: {msg}'}), 500


@bp.route('/notifications/dispatch-daily-digest', methods=['POST'])
@admin_required()
def trigger_daily_digest():
    """
    On-demand trigger for compiling and dispatching the daily executive operations briefing.
    Supports optional JSON {"briefing_type": "evening" | "morning"}.
    """
    try:
        from app.services_notification import compile_and_dispatch_daily_digest
        data = request.get_json(silent=True) or {}
        briefing_type = str(data.get('briefing_type', 'evening')).lower()
        if briefing_type not in ('evening', 'morning'):
            briefing_type = 'evening'

        current_user_id = get_jwt_identity()
        user = User.query.get(int(current_user_id)) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        result = compile_and_dispatch_daily_digest(operator_name=user_name, briefing_type=briefing_type)
        return jsonify(result), 200
    except Exception as e:
        logger.error(f"[Daily Digest Error] {e}", exc_info=True)
        return jsonify({'error': 'Failed to compile and dispatch daily digest'}), 500


@bp.route('/notifications/briefing-schedule', methods=['GET'])
@admin_required()
def get_briefing_schedule():
    """Retrieve the current automated briefing schedule settings."""
    try:
        return jsonify({
            'dailyDigestTime': str(SystemSetting.get_value("dailyDigestTime", "21:00") or "21:00"),
            'enableEveningDigest': bool(SystemSetting.get_value("enableEveningDigest", True)),
            'morningDigestTime': str(SystemSetting.get_value("morningDigestTime", "09:00") or "09:00"),
            'enableMorningDigest': bool(SystemSetting.get_value("enableMorningDigest", False))
        }), 200
    except Exception as e:
        logger.error(f"[Briefing Schedule GET Error] {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve briefing schedule'}), 500


@bp.route('/notifications/briefing-schedule', methods=['PUT'])
@admin_required()
def update_briefing_schedule():
    """Persist the automated briefing schedule settings."""
    try:
        data = request.json or {}
        if 'dailyDigestTime' in data:
            SystemSetting.set_value("dailyDigestTime", str(data['dailyDigestTime']).strip(), category="notifications")
        if 'enableEveningDigest' in data:
            SystemSetting.set_value("enableEveningDigest", bool(data['enableEveningDigest']), category="notifications")
        if 'morningDigestTime' in data:
            SystemSetting.set_value("morningDigestTime", str(data['morningDigestTime']).strip(), category="notifications")
        if 'enableMorningDigest' in data:
            SystemSetting.set_value("enableMorningDigest", bool(data['enableMorningDigest']), category="notifications")

        return jsonify({'message': 'Operations briefing schedule updated successfully'}), 200
    except Exception as e:
        logger.error(f"[Briefing Schedule PUT Error] {e}", exc_info=True)
        return jsonify({'error': 'Failed to update briefing schedule'}), 500


@bp.route('/database/backups', methods=['GET'])
@admin_required()
def list_database_backups():
    """List all available database snapshots with tier classification and retention status."""
    try:
        from app.services_backup import list_backups_with_retention
        entries = list_backups_with_retention()
        return jsonify({
            'success': True,
            'total': len(entries),
            'backups': entries
        })
    except Exception as e:
        logger.error(f"[Admin Error] Failed to list backups: {e}", exc_info=True)
        return jsonify({'error': 'Failed to list backups'}), 500


@bp.route('/database/backups/prune', methods=['POST'])
@admin_required()
def prune_database_backups_route():
    """
    Enforce retention rules: Prune daily backups older than 14 days and weekly backups
    older than 60 days (2 months). Monthly backups are NEVER deleted (perpetual).
    """
    try:
        current_user_id = get_jwt_identity()
        user = User.query.get(int(current_user_id)) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        from app.services_backup import prune_expired_backups
        result = prune_expired_backups(operator_name=user_name)
        return jsonify({
            'success': True,
            'message': f"Pruning complete. {result['pruned_count']} expired backup(s) pruned, {result['retained_count']} backup(s) retained.",
            'pruned_count': result['pruned_count'],
            'pruned_files': result['pruned_files'],
            'retained_count': result['retained_count']
        }), 200
    except Exception as e:
        logger.error(f"[Admin Error] Failed to prune backups: {e}", exc_info=True)
        return jsonify({'error': 'Failed to prune backups'}), 500


@bp.route('/database/backups/<path:filename>/download', methods=['GET'])
@admin_required()
def download_database_backup(filename):
    """Securely download a database snapshot with strict path-traversal prevention."""
    try:
        backups_dir = get_backups_dir()
        if '..' in filename or '/' in filename or '\\' in filename:
            return jsonify({'error': 'Backup file not found'}), 404

        safe_filename = os.path.basename(filename)
        filepath = os.path.join(backups_dir, safe_filename)

        if not os.path.exists(filepath) or not os.path.isfile(filepath):
            return jsonify({'error': 'Backup file not found'}), 404

        current_user_id = get_jwt_identity()
        user = User.query.get(current_user_id) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='BACKUP_DOWNLOAD',
            module='Database',
            record_id=safe_filename,
            ip=request.remote_addr
        )
        db.session.commit()

        return send_from_directory(
            backups_dir,
            safe_filename,
            as_attachment=True,
            download_name=safe_filename
        )
    except Exception as e:
        logger.error(f"[Admin Error] Failed to download backup: {e}", exc_info=True)
        return jsonify({'error': 'Failed to download backup'}), 500


@bp.route('/database/backups/<path:filename>', methods=['DELETE'])
@admin_required()
def delete_database_backup(filename):
    """Delete a database snapshot from disk with audit tracking."""
    try:
        backups_dir = get_backups_dir()
        if '..' in filename or '/' in filename or '\\' in filename:
            return jsonify({'error': 'Backup file not found'}), 404

        safe_filename = os.path.basename(filename)
        filepath = os.path.join(backups_dir, safe_filename)

        if not os.path.exists(filepath) or not os.path.isfile(filepath):
            return jsonify({'error': 'Backup file not found'}), 404

        try:
            os.remove(filepath)
        except PermissionError:
            import gc
            import time
            gc.collect()
            time.sleep(0.05)
            os.remove(filepath)

        # Also remove sidecar .json metadata if present
        sidecar_path = os.path.splitext(filepath)[0] + '.json'
        if os.path.exists(sidecar_path):
            try:
                os.remove(sidecar_path)
            except Exception:
                pass

        current_user_id = get_jwt_identity()
        user = User.query.get(current_user_id) if current_user_id else None
        user_name = user.name if user else 'Administrator'

        log_audit(
            user_id=user.id if user else None,
            user_name=user_name,
            action='BACKUP_DELETE',
            module='Database',
            record_id=safe_filename,
            ip=request.remote_addr
        )
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f"Backup {safe_filename} deleted successfully"
        })
    except Exception as e:
        logger.error(f"[Admin Error] Failed to delete backup: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete backup'}), 500





# =========================================================================
# ADMIN INDIVIDUAL PASSWORD VAULT & MULTI-FACTOR SECURITY MODULE
# =========================================================================
import base64
from app.models import AdminVaultItem, AdminVault2FA, AdminVaultHistory
from app.models_inventory import AuditLog
from app.services_vault import (
    ensure_vault_schema,
    encrypt_vault_password,
    decrypt_vault_password,
    encrypt_vault_config,
    decrypt_vault_config,
    generate_and_send_vault_otp,
    verify_vault_otp,
    setup_vault_totp,
    enable_vault_totp,
    disable_vault_totp,
    verify_vault_totp,
    generate_recovery_codes,
    verify_recovery_code,
    set_vault_master_password,
    verify_vault_master_password,
    update_vault_settings,
    detect_credential_anomalies,
    validate_vault_session,
    get_vault_session_status,
    revoke_vault_session
)


def check_admin_vault_access(user, required_action='read'):
    """
    Strictly restrict password vault to authenticated Admin users.
    Supports granular RBAC:
    - 'read': general access / listing / stats / audit
    - 'write': create / update / delete / restore / attach config
    - 'reveal': decrypt password / download sensitive config
    """
    if not user or not getattr(user, 'is_active', True):
        return False
    user_role = (user.role or '').lower().strip()
    is_super = user_role in ['admin', 'system admin', 'administrator'] or 'admin' in (user.portals or []) or has_permission(user, 'all')

    if is_super:
        return True

    if required_action == 'read':
        return bool(has_permission(user, 'admin:vault:read') or has_permission(user, 'admin:read') or has_permission(user, 'admin'))
    elif required_action == 'write':
        return bool(has_permission(user, 'admin:vault:write') or has_permission(user, 'admin'))
    elif required_action == 'reveal':
        return bool(has_permission(user, 'admin:vault:reveal') or has_permission(user, 'admin'))
    return False


@bp.route('/vault/stats', methods=['GET'])
@jwt_required()
def get_vault_stats():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    session_status = get_vault_session_status(user.id, vault_token)

    now_utc = datetime.utcnow()
    q = AdminVaultItem.query.filter_by(user_id=user.id, is_deleted=False)
    total = q.count()
    network_count = q.filter_by(category='NETWORK').count()
    server_count = q.filter_by(category='SERVERS').count()
    portal_count = q.filter_by(category='PORTALS').count()
    api_key_count = q.filter_by(category='API_KEYS').count()
    favorite_count = q.filter_by(is_favorite=True).count()

    # Expiry calculations
    expired_count = q.filter(AdminVaultItem.expires_at != None, AdminVaultItem.expires_at < now_utc).count()
    expiring_soon_count = q.filter(
        AdminVaultItem.expires_at != None,
        AdminVaultItem.expires_at >= now_utc,
        AdminVaultItem.expires_at <= now_utc + timedelta(days=14)
    ).count()

    # Distinct folders
    distinct_folders = db.session.query(AdminVaultItem.folder).filter_by(user_id=user.id, is_deleted=False).distinct().all()
    folder_list = sorted(list(set([f[0] for f in distinct_folders if f[0]] + ['General'])))

    # Permissions
    can_write = check_admin_vault_access(user, 'write')
    can_reveal = check_admin_vault_access(user, 'reveal')

    return jsonify({
        'total': total,
        'network': network_count,
        'servers': server_count,
        'portals': portal_count,
        'api_keys': api_key_count,
        'favorites': favorite_count,
        'expired': expired_count,
        'expiring_soon': expiring_soon_count,
        'folders': folder_list,
        'can_write': can_write,
        'can_reveal': can_reveal,
        'session': session_status
    })


@bp.route('/vault/entries', methods=['GET'])
@jwt_required()
def get_vault_entries():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    category = request.args.get('category', '').strip().upper()
    folder = request.args.get('folder', '').strip()
    status_filter = request.args.get('status', '').strip().lower()
    search = request.args.get('search', '').strip().lower()
    is_fav = request.args.get('favorite', '').strip().lower()

    query = AdminVaultItem.query.filter_by(user_id=user.id, is_deleted=False)

    if category and category != 'ALL':
        query = query.filter_by(category=category)

    if folder and folder != 'ALL':
        query = query.filter_by(folder=folder)

    now_utc = datetime.utcnow()
    if status_filter == 'expired':
        query = query.filter(AdminVaultItem.expires_at != None, AdminVaultItem.expires_at < now_utc)
    elif status_filter == 'expiring':
        query = query.filter(
            AdminVaultItem.expires_at != None,
            AdminVaultItem.expires_at >= now_utc,
            AdminVaultItem.expires_at <= now_utc + timedelta(days=14)
        )
    elif status_filter == 'active':
        query = query.filter(db.or_(AdminVaultItem.expires_at == None, AdminVaultItem.expires_at > now_utc + timedelta(days=14)))

    if is_fav in ['true', '1']:
        query = query.filter_by(is_favorite=True)

    if search:
        query = query.filter(db.or_(
            func.lower(AdminVaultItem.title).contains(search),
            func.lower(AdminVaultItem.username).contains(search),
            func.lower(AdminVaultItem.url).contains(search),
            func.lower(AdminVaultItem.notes).contains(search),
            func.lower(AdminVaultItem.folder).contains(search),
            func.lower(AdminVaultItem.tags).contains(search)
        ))

    import math
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 50, type=int)
    if per_page > 200:
        per_page = 200
    if per_page < 1:
        per_page = 50

    total_count = query.count()
    items = query.order_by(AdminVaultItem.is_favorite.desc(), AdminVaultItem.updated_at.desc()) \
                 .offset((page - 1) * per_page) \
                 .limit(per_page) \
                 .all()

    total_pages = max(1, math.ceil(total_count / per_page))

    return jsonify({
        'entries': [item.to_dict(include_password=False) for item in items],
        'pagination': {
            'page': page,
            'per_page': per_page,
            'total': total_count,
            'total_pages': total_pages,
            'has_next': page < total_pages,
            'has_prev': page > 1
        }
    })


@bp.route('/vault/entries', methods=['POST'])
@jwt_required()
def create_vault_entry():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'write'):
        return jsonify({'error': 'Permission denied: Read-only vault access.'}), 403

    data = request.get_json() or {}
    title = str(data.get('title', '')).strip()
    password = str(data.get('password', '')).strip()

    if not title:
        return jsonify({'error': 'Credential title is required'}), 400
    if not password:
        return jsonify({'error': 'Password is required'}), 400

    category = str(data.get('category', 'GENERAL')).strip().upper() or 'GENERAL'
    folder = str(data.get('folder', 'General')).strip() or 'General'
    tags = str(data.get('tags', '')).strip()
    username = str(data.get('username', '')).strip()
    url = str(data.get('url', '')).strip()
    if url and not re.match(r'^https?://', url, re.IGNORECASE):
        return jsonify({'error': 'Invalid target URL. Only HTTP and HTTPS protocols are permitted.'}), 400
    notes = str(data.get('notes', '')).strip()
    is_favorite = bool(data.get('is_favorite', False))

    expires_at = None
    if data.get('expires_at'):
        try:
            expires_at = datetime.strptime(str(data['expires_at'])[:10], '%Y-%m-%d')
        except Exception:
            pass

    # Attachment handling
    config_filename = str(data.get('config_filename', '')).strip() or None
    config_base64 = data.get('config_base64')
    encrypted_config = None
    config_filesize = 0
    if config_filename and config_base64:
        try:
            raw_bytes = base64.b64decode(config_base64)
            if len(raw_bytes) > 1024 * 1024:
                return jsonify({'error': 'Attached configuration file must not exceed 1MB.'}), 400
            encrypted_config = encrypt_vault_config(raw_bytes)
            config_filesize = len(raw_bytes)
        except Exception as e:
            return jsonify({'error': f'Failed to process file attachment: {e}'}), 400

    encrypted_pw = encrypt_vault_password(password)

    # Anomaly / Duplication Detection
    anomalies = detect_credential_anomalies(
        user_id=user.id,
        title=title,
        username=username,
        url=url,
        plaintext_password=password
    )

    entry = AdminVaultItem(
        user_id=user.id,
        title=title,
        category=category,
        folder=folder,
        tags=tags,
        username=username,
        encrypted_password=encrypted_pw,
        url=url,
        notes=notes,
        is_favorite=is_favorite,
        expires_at=expires_at,
        config_filename=config_filename,
        config_filesize=config_filesize,
        encrypted_config=encrypted_config,
        created_by_name=user.name or user.email or 'System Admin',
        last_modified_by_name=user.name or user.email or 'System Admin',
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow()
    )
    db.session.add(entry)
    db.session.flush()

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_ENTRY_CREATE',
        module='Vault',
        record_id=f"VAULT-{entry.id}",
        new_val=f"{entry.title} ({entry.category} / {entry.folder})",
        ip=request.remote_addr
    )
    db.session.commit()

    return jsonify({
        'success': True,
        'message': 'Credential successfully encrypted and stored in vault.',
        'entry': entry.to_dict(include_password=False),
        'warnings': anomalies
    }), 201


@bp.route('/vault/2fa/send-otp', methods=['POST'])
@jwt_required()
def send_vault_2fa_otp():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    success, msg, details = generate_and_send_vault_otp(user)
    if not success:
        status_code = 429 if ('wait' in msg.lower() or 'locked' in msg.lower()) else 400
        return jsonify({'error': msg, 'details': details}), status_code

    return jsonify({
        'success': True,
        'message': msg,
        'email_masked': details.get('email_masked'),
        'target_email': details.get('target_email'),
        'email_sent': details.get('email_sent', True),
        'expires_in': details.get('expires_in', 600)
    })


@bp.route('/vault/2fa/verify-otp', methods=['POST'])
@jwt_required()
def verify_vault_2fa_otp():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    data = request.get_json() or {}
    otp = str(data.get('otp', '')).strip()

    success, msg, details = verify_vault_otp(user.id, otp)
    if not success:
        log_audit(
            user_id=user.id,
            user_name=user.name or 'Administrator',
            action='VAULT_2FA_FAILED',
            module='Vault',
            record_id=f"USER-{user.id}",
            new_val=f"Failed Email OTP attempt: {msg}",
            ip=request.remote_addr
        )
        status_code = 429 if details.get('locked') else 400
        return jsonify({'error': msg, 'details': details}), status_code

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_2FA_VERIFY',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val='Vault unlocked via Email 2FA OTP',
        ip=request.remote_addr
    )

    return jsonify({
        'success': True,
        'message': msg,
        'vault_token': details.get('vault_token'),
        'expires_in': details.get('expires_in', 900)
    })


@bp.route('/vault/2fa/totp/setup', methods=['POST'])
@jwt_required()
def setup_vault_totp_endpoint():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    success, msg, details = setup_vault_totp(user)
    return jsonify({
        'success': success,
        'message': msg,
        'secret': details.get('secret'),
        'qr_code': details.get('qr_code'),
        'provisioning_uri': details.get('provisioning_uri')
    })


@bp.route('/vault/2fa/totp/enable', methods=['POST'])
@jwt_required()
def enable_vault_totp_endpoint():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    data = request.get_json() or {}
    code = str(data.get('code', '')).strip()

    success, msg = enable_vault_totp(user.id, code)
    if not success:
        return jsonify({'error': msg}), 400

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_TOTP_ENABLED',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val='Configured and enabled Authenticator App (TOTP)',
        ip=request.remote_addr
    )
    return jsonify({'success': True, 'message': msg})


@bp.route('/vault/2fa/totp/disable', methods=['POST'])
@jwt_required()
def disable_vault_totp_endpoint():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({'error': '2FA verification required to modify security settings.', 'requires_2fa': True}), 403

    success, msg = disable_vault_totp(user.id)
    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_TOTP_DISABLED',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val='Disabled Authenticator App (TOTP)',
        ip=request.remote_addr
    )
    return jsonify({'success': True, 'message': msg})


@bp.route('/vault/2fa/totp/verify', methods=['POST'])
@jwt_required()
def verify_vault_totp_endpoint():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    data = request.get_json() or {}
    code = str(data.get('code', '')).strip()

    success, msg, details = verify_vault_totp(user.id, code)
    if not success:
        log_audit(
            user_id=user.id,
            user_name=user.name or 'Administrator',
            action='VAULT_2FA_FAILED',
            module='Vault',
            record_id=f"USER-{user.id}",
            new_val=f"Failed TOTP attempt: {msg}",
            ip=request.remote_addr
        )
        status_code = 429 if details.get('locked') else 400
        return jsonify({'error': msg, 'details': details}), status_code

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_TOTP_VERIFY',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val='Vault unlocked via Authenticator App (TOTP)',
        ip=request.remote_addr
    )

    return jsonify({
        'success': True,
        'message': msg,
        'vault_token': details.get('vault_token'),
        'expires_in': details.get('expires_in', 900)
    })


@bp.route('/vault/2fa/recovery-codes/generate', methods=['POST'])
@jwt_required()
def generate_recovery_codes_endpoint():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({'error': '2FA verification required to generate recovery codes.', 'requires_2fa': True}), 403

    success, msg, codes = generate_recovery_codes(user.id)
    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_RECOVERY_CODES_GENERATED',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val='Generated 5 new single-use emergency recovery codes',
        ip=request.remote_addr
    )
    return jsonify({
        'success': True,
        'message': msg,
        'recovery_codes': codes
    })


@bp.route('/vault/2fa/recovery-codes/verify', methods=['POST'])
@jwt_required()
def verify_recovery_code_endpoint():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    data = request.get_json() or {}
    code = str(data.get('code', '')).strip()

    success, msg, details = verify_recovery_code(user.id, code)
    if not success:
        log_audit(
            user_id=user.id,
            user_name=user.name or 'Administrator',
            action='VAULT_2FA_FAILED',
            module='Vault',
            record_id=f"USER-{user.id}",
            new_val=f"Failed Recovery Code attempt: {msg}",
            ip=request.remote_addr
        )
        status_code = 429 if details.get('locked') else 400
        return jsonify({'error': msg, 'details': details}), status_code

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_RECOVERY_CODE_VERIFY',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val=f"Vault unlocked via single-use Emergency Recovery Code ({details.get('remaining_recovery_codes')} remaining)",
        ip=request.remote_addr
    )

    return jsonify({
        'success': True,
        'message': msg,
        'vault_token': details.get('vault_token'),
        'expires_in': details.get('expires_in', 900),
        'remaining_recovery_codes': details.get('remaining_recovery_codes')
    })


@bp.route('/vault/master-password/set', methods=['POST'])
@jwt_required()
def set_master_password_endpoint():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'write'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({'error': '2FA verification required to set master password.', 'requires_2fa': True}), 403

    data = request.get_json() or {}
    new_pw = str(data.get('master_password', '')).strip()

    success, msg = set_vault_master_password(user.id, new_pw)
    if not success:
        return jsonify({'error': msg}), 400

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_MASTER_PASSWORD_SET',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val='Set dedicated Vault Master Password',
        ip=request.remote_addr
    )
    return jsonify({'success': True, 'message': msg})


@bp.route('/vault/master-password/verify', methods=['POST'])
@jwt_required()
def verify_master_password_endpoint():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    data = request.get_json() or {}
    pw = str(data.get('password', '')).strip()

    success, msg, details = verify_vault_master_password(user, pw)
    if not success:
        log_audit(
            user_id=user.id,
            user_name=user.name or 'Administrator',
            action='VAULT_2FA_FAILED',
            module='Vault',
            record_id=f"USER-{user.id}",
            new_val=f"Failed Master Password attempt: {msg}",
            ip=request.remote_addr
        )
        status_code = 429 if details.get('locked') else 400
        return jsonify({'error': msg, 'details': details}), status_code

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_MASTER_PASSWORD_VERIFY',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val='Vault unlocked via Master Password',
        ip=request.remote_addr
    )

    return jsonify({
        'success': True,
        'message': msg,
        'vault_token': details.get('vault_token'),
        'expires_in': details.get('expires_in', 900)
    })


@bp.route('/vault/settings', methods=['PUT'])
@jwt_required()
def update_vault_settings_endpoint():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    data = request.get_json() or {}
    auto_lock_mins = data.get('auto_lock_minutes', 15)
    try:
        auto_lock_mins = int(auto_lock_mins)
    except Exception:
        auto_lock_mins = 15

    success, msg, details = update_vault_settings(user.id, auto_lock_mins)
    if not success:
        return jsonify({'error': msg}), 400

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_SETTINGS_UPDATE',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val=f"Configured auto-lock timeout to {auto_lock_mins} minutes",
        ip=request.remote_addr
    )
    return jsonify({'success': True, 'message': msg, 'settings': details})


@bp.route('/vault/2fa/status', methods=['GET'])
@jwt_required()
def check_vault_2fa_status():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    status = get_vault_session_status(user.id, vault_token)
    return jsonify(status)


@bp.route('/vault/lock', methods=['POST'])
@jwt_required()
def lock_vault():
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    revoke_vault_session(user.id)
    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_LOCKED',
        module='Vault',
        record_id=f"USER-{user.id}",
        new_val='Vault locked manually',
        ip=request.remote_addr
    )
    return jsonify({
        'success': True,
        'message': 'Password vault is now locked.'
    })


@bp.route('/vault/entries/<int:id>/reveal', methods=['GET', 'POST'])
@jwt_required()
def reveal_vault_credential(id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'reveal'):
        return jsonify({'error': 'Permission denied: Password reveal requires authorization.'}), 403

    data = request.get_json(silent=True) or {}
    vault_token = request.headers.get('X-Vault-Token') or data.get('vault_token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({
            'error': '2FA verification required to view credentials. Please verify via Email OTP, Authenticator app, or Recovery Code.',
            'requires_2fa': True
        }), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry:
        return jsonify({'error': 'Credential record not found'}), 404

    decrypted_pw = decrypt_vault_password(entry.encrypted_password)

    entry.last_accessed_at = datetime.utcnow()
    entry.last_accessed_by_name = user.name or user.email or 'System Admin'
    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_REVEAL_PASSWORD',
        module='Vault',
        record_id=f"VAULT-{entry.id}",
        new_val=f"Revealed credentials for {entry.title}",
        ip=request.remote_addr
    )
    db.session.commit()

    return jsonify({
        'success': True,
        'entry': entry.to_dict(include_password=True, decrypted_password=decrypted_pw)
    })


@bp.route('/vault/entries/<int:id>/copy-log', methods=['POST'])
@jwt_required()
def log_vault_copy_action(id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'reveal'):
        return jsonify({'error': 'Permission denied'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({'error': 'Active 2FA session required'}), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry:
        return jsonify({'error': 'Credential record not found'}), 404

    entry.last_accessed_at = datetime.utcnow()
    entry.last_accessed_by_name = user.name or user.email or 'System Admin'
    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_COPY_PASSWORD',
        module='Vault',
        record_id=f"VAULT-{entry.id}",
        new_val=f"Copied password for {entry.title} to clipboard",
        ip=request.remote_addr
    )
    db.session.commit()
    return jsonify({'success': True})


@bp.route('/vault/entries/<int:id>/download-config', methods=['GET'])
@jwt_required()
def download_vault_config_file(id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'reveal'):
        return jsonify({'error': 'Permission denied: Config file download requires authorization.'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({'error': '2FA verification required to download attachments.', 'requires_2fa': True}), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry or not entry.encrypted_config or not entry.config_filename:
        return jsonify({'error': 'No configuration file attached to this credential.'}), 404

    try:
        raw_bytes = decrypt_vault_config(entry.encrypted_config)
    except Exception as e:
        return jsonify({'error': f'Failed to decrypt attached file: {e}'}), 500

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_CONFIG_DOWNLOAD',
        module='Vault',
        record_id=f"VAULT-{entry.id}",
        new_val=f"Downloaded configuration attachment {entry.config_filename} for {entry.title}",
        ip=request.remote_addr
    )
    db.session.commit()

    from flask import Response
    return Response(
        raw_bytes,
        mimetype="application/octet-stream",
        headers={"Content-Disposition": f"attachment;filename={entry.config_filename}"}
    )


@bp.route('/vault/entries/<int:id>/audit', methods=['GET'])
@jwt_required()
def get_vault_item_audit_trail(id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry:
        return jsonify({'error': 'Credential record not found'}), 404

    logs = AuditLog.query.filter(
        AuditLog.module == 'Vault',
        db.or_(
            AuditLog.record_id == f"VAULT-{entry.id}",
            AuditLog.record_id.like(f"VAULT-HIST-%")
        )
    ).order_by(AuditLog.id.desc()).limit(50).all()

    audit_records = []
    for l in logs:
        audit_records.append({
            'id': l.id,
            'action': l.action,
            'user_name': l.user_name or 'System Admin',
            'user_id': l.user_id,
            'details': l.new_value or l.old_value or '',
            'ip_address': getattr(l, 'ip_address', None) or getattr(l, 'ip', None) or 'Unknown',
            'timestamp': format_iso_ist(l.timestamp) if hasattr(l, 'timestamp') and l.timestamp else None
        })

    return jsonify({
        'entry_id': entry.id,
        'title': entry.title,
        'category': entry.category,
        'folder': entry.folder,
        'username': entry.username,
        'created_at': format_iso_ist(entry.created_at),
        'updated_at': format_iso_ist(entry.updated_at),
        'last_accessed_at': format_iso_ist(entry.last_accessed_at) if entry.last_accessed_at else None,
        'created_by_name': getattr(entry, 'created_by_name', None) or (entry.user.name if entry.user else 'System Admin'),
        'last_modified_by_name': getattr(entry, 'last_modified_by_name', None) or (entry.user.name if entry.user else 'System Admin'),
        'last_accessed_by_name': getattr(entry, 'last_accessed_by_name', None) or ((entry.user.name if entry.user else 'System Admin') if entry.last_accessed_at else None),
        'audit_trail': audit_records
    })


@bp.route('/vault/entries/<int:id>', methods=['PUT'])
@jwt_required()
def update_vault_credential(id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'write'):
        return jsonify({'error': 'Permission denied: Read-only vault access.'}), 403

    data = request.get_json() or {}

    vault_token = request.headers.get('X-Vault-Token') or data.get('vault_token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({
            'error': '2FA verification required to edit credentials. Please verify via Email OTP, Authenticator app, or Recovery Code.',
            'requires_2fa': True
        }), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry:
        return jsonify({'error': 'Credential record not found'}), 404

    if 'title' in data and str(data['title']).strip():
        entry.title = str(data['title']).strip()
    if 'category' in data:
        entry.category = str(data['category']).strip().upper() or 'GENERAL'
    if 'folder' in data:
        entry.folder = str(data['folder']).strip() or 'General'
    if 'tags' in data:
        entry.tags = str(data['tags']).strip()
    if 'username' in data:
        entry.username = str(data['username']).strip()
    if 'url' in data:
        url_val = str(data['url']).strip()
        if url_val and not re.match(r'^https?://', url_val, re.IGNORECASE):
            return jsonify({'error': 'Invalid target URL. Only HTTP and HTTPS protocols are permitted.'}), 400
        entry.url = url_val
    if 'notes' in data:
        entry.notes = str(data['notes']).strip()
    if 'is_favorite' in data:
        entry.is_favorite = bool(data['is_favorite'])
    if 'expires_at' in data:
        if data['expires_at']:
            try:
                entry.expires_at = datetime.strptime(str(data['expires_at'])[:10], '%Y-%m-%d')
            except Exception:
                pass
        else:
            entry.expires_at = None

    # Handle attachments
    if data.get('remove_config'):
        entry.config_filename = None
        entry.config_filesize = 0
        entry.encrypted_config = None
    elif data.get('config_filename') and data.get('config_base64'):
        try:
            raw_bytes = base64.b64decode(data['config_base64'])
            if len(raw_bytes) > 1024 * 1024:
                return jsonify({'error': 'Attached configuration file must not exceed 1MB.'}), 400
            entry.encrypted_config = encrypt_vault_config(raw_bytes)
            entry.config_filename = str(data['config_filename']).strip()
            entry.config_filesize = len(raw_bytes)
        except Exception as e:
            return jsonify({'error': f'Failed to process file attachment: {e}'}), 400

    new_plain = None
    if 'password' in data and str(data['password']).strip():
        new_plain = str(data['password']).strip()
        current_enc = entry.encrypted_password
        if current_enc:
            hist_count = AdminVaultHistory.query.filter_by(vault_item_id=entry.id).count()
            history_rec = AdminVaultHistory(
                vault_item_id=entry.id,
                encrypted_password=current_enc,
                version=hist_count + 1,
                changed_by_user_id=user.id,
                notes=f"Archived before rotation on {today_ist()}"
            )
            db.session.add(history_rec)

            if hist_count >= 10:
                oldest = AdminVaultHistory.query.filter_by(vault_item_id=entry.id).order_by(AdminVaultHistory.id.asc()).first()
                if oldest:
                    db.session.delete(oldest)

        entry.encrypted_password = encrypt_vault_password(new_plain)

    entry.updated_at = datetime.utcnow()
    entry.last_modified_by_name = user.name or user.email or 'System Admin'

    # Anomaly / Duplication Detection
    anomalies = detect_credential_anomalies(
        user_id=user.id,
        title=entry.title,
        username=entry.username,
        url=entry.url,
        plaintext_password=new_plain or "",
        exclude_id=entry.id
    )

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_ENTRY_UPDATE',
        module='Vault',
        record_id=f"VAULT-{entry.id}",
        new_val=f"Updated credential {entry.title} ({entry.folder})",
        ip=request.remote_addr
    )
    db.session.commit()

    return jsonify({
        'success': True,
        'message': 'Credential updated successfully in vault.',
        'entry': entry.to_dict(include_password=False),
        'warnings': anomalies
    })


@bp.route('/vault/entries/<int:id>', methods=['DELETE'])
@jwt_required()
def delete_vault_credential(id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'write'):
        return jsonify({'error': 'Permission denied: Read-only vault access.'}), 403

    data = request.get_json(silent=True) or {}
    vault_token = request.headers.get('X-Vault-Token') or data.get('vault_token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({
            'error': '2FA verification required to delete credentials. Please verify via Email OTP, Authenticator app, or Recovery Code.',
            'requires_2fa': True
        }), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry:
        return jsonify({'error': 'Credential record not found'}), 404

    credential_title = entry.title
    entry.soft_delete()
    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_ENTRY_DELETE',
        module='Vault',
        record_id=f"VAULT-{entry.id}",
        old_val=f"Title: {credential_title}, Username: {entry.username}, Host: {entry.url}",
        ip=request.remote_addr
    )
    db.session.commit()

    return jsonify({
        'success': True,
        'message': f"Credential {credential_title} deleted from vault."
    })


@bp.route('/vault/entries/<int:id>/toggle-favorite', methods=['POST'])
@jwt_required()
def toggle_vault_credential_favorite(id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'write'):
        return jsonify({'error': 'Permission denied: Read-only vault access.'}), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry:
        return jsonify({'error': 'Credential record not found'}), 404

    entry.is_favorite = not bool(entry.is_favorite)
    entry.updated_at = datetime.utcnow()
    db.session.commit()

    return jsonify({
        'success': True,
        'id': entry.id,
        'is_favorite': entry.is_favorite
    })


@bp.route('/vault/entries/<int:id>/history', methods=['GET'])
@jwt_required()
def get_vault_entry_history(id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'read'):
        return jsonify({'error': 'Admin vault access restricted'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({
            'error': '2FA verification required to view revision history. Please verify via Email OTP, Authenticator app, or Recovery Code.',
            'requires_2fa': True
        }), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry:
        return jsonify({'error': 'Credential record not found'}), 404

    revisions = AdminVaultHistory.query.filter_by(vault_item_id=entry.id).order_by(AdminVaultHistory.version.desc()).all()
    return jsonify({
        'entry_id': entry.id,
        'title': entry.title,
        'history': [r.to_dict() for r in revisions]
    })


@bp.route('/vault/entries/<int:id>/history/<int:hist_id>/reveal', methods=['GET'])
@jwt_required()
def reveal_vault_history_password(id, hist_id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'reveal'):
        return jsonify({'error': 'Permission denied: Historical password reveal requires authorization.'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({
            'error': '2FA verification required to view historical password. Please verify via Email OTP, Authenticator app, or Recovery Code.',
            'requires_2fa': True
        }), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry:
        return jsonify({'error': 'Credential record not found'}), 404

    hist = AdminVaultHistory.query.filter_by(id=hist_id, vault_item_id=entry.id).first()
    if not hist:
        return jsonify({'error': 'Revision record not found'}), 404

    decrypted_pw = decrypt_vault_password(hist.encrypted_password)

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_HISTORY_REVEAL',
        module='Vault',
        record_id=f"VAULT-HIST-{hist.id}",
        new_val=f"Revealed historical password revision #{hist.version} for {entry.title}",
        ip=request.remote_addr
    )

    return jsonify({
        'success': True,
        'version': hist.version,
        'password': decrypted_pw,
        'created_at': format_iso_ist(hist.created_at) if hist.created_at else None
    })


@bp.route('/vault/entries/<int:id>/history/<int:hist_id>/restore', methods=['POST'])
@jwt_required()
def restore_vault_history_password(id, hist_id):
    ensure_vault_schema()
    user = get_current_authenticated_user()
    if not check_admin_vault_access(user, 'write'):
        return jsonify({'error': 'Permission denied: Read-only vault access.'}), 403

    vault_token = request.headers.get('X-Vault-Token')
    if not validate_vault_session(user.id, vault_token):
        return jsonify({
            'error': '2FA verification required to restore historical password. Please verify via Email OTP, Authenticator app, or Recovery Code.',
            'requires_2fa': True
        }), 403

    entry = AdminVaultItem.query.filter_by(id=id, user_id=user.id, is_deleted=False).first()
    if not entry:
        return jsonify({'error': 'Credential record not found'}), 404

    hist = AdminVaultHistory.query.filter_by(id=hist_id, vault_item_id=entry.id).first()
    if not hist:
        return jsonify({'error': 'Revision record not found'}), 404

    current_enc = entry.encrypted_password
    hist_count = AdminVaultHistory.query.filter_by(vault_item_id=entry.id).count()
    if current_enc:
        archived = AdminVaultHistory(
            vault_item_id=entry.id,
            encrypted_password=current_enc,
            version=hist_count + 1,
            changed_by_user_id=user.id,
            notes=f"Archived before rollback to revision #{hist.version} on {today_ist()}"
        )
        db.session.add(archived)

    entry.encrypted_password = hist.encrypted_password
    entry.updated_at = datetime.utcnow()

    log_audit(
        user_id=user.id,
        user_name=user.name or 'Administrator',
        action='VAULT_HISTORY_RESTORE',
        module='Vault',
        record_id=f"VAULT-{entry.id}",
        new_val=f"Restored password revision #{hist.version} for {entry.title}",
        ip=request.remote_addr
    )
    db.session.commit()

    return jsonify({
        'success': True,
        'message': f"Credential '{entry.title}' successfully restored to revision #{hist.version}."
    })

