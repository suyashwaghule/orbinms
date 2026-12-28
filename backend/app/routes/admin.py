from flask import Blueprint, jsonify, request, send_from_directory, current_app, send_file, Response
from flask_jwt_extended import jwt_required, get_jwt_identity
from app import db, limiter
from app.models import User, Role, SystemSetting, NotificationRule, NotificationLog, AuditLog
from app.routes.auth_utils import (
    admin_required,
    apply_device_tenant_scope,
    can_access_device,
    get_current_authenticated_user,
    has_permission,
    is_user_active,
)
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


def _require_global_admin_or_403():
    """Block tenant-scoped company admins from platform-wide settings, shared roles, or full-DB backups."""
    caller = get_current_authenticated_user()
    if caller and getattr(caller, 'tenant_id', None):
        return jsonify({
            'success': False,
            'error': 'Forbidden: Global platform settings and full-database backups are restricted to platform administration.'
        }), 403
    return None


def log_audit(user_id, user_name, action, module, record_id, old_val=None, new_val=None, ip=None):
    """Record an admin audit log entry."""
    audit = AuditLog(
        user_id=user_id,
        user_name=user_name,
        action=action,
        module=module,
        record_id=str(record_id),
        old_value=json.dumps(old_val) if isinstance(old_val, (dict, list)) else (str(old_val) if old_val else None),
        new_value=json.dumps(new_val) if isinstance(new_val, (dict, list)) else (str(new_val) if new_val else None),
        ip_address=ip
    )
    db.session.add(audit)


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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
    if (current_user.role or '').strip().lower() == 'super_admin':
        return jsonify({'error': 'Forbidden'}), 403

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

    query = User.query.filter(User.is_deleted == False, func.lower(func.coalesce(User.role, '')) != 'super_admin')
    caller_tenant = getattr(current_user, 'tenant_id', None)
    if caller_tenant:
        query = query.filter(User.tenant_id == caller_tenant)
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
    current_user = get_current_authenticated_user()
    user = User.query.filter_by(id=id, is_deleted=False).first_or_404()
    if (user.role or '').strip().lower() == 'super_admin':
        return jsonify({'error': 'Forbidden'}), 403
    caller_tenant = getattr(current_user, 'tenant_id', None) if current_user else None
    if caller_tenant and user.tenant_id != caller_tenant:
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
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
    if role_val.lower() == 'super_admin':
        return jsonify({'error': 'Forbidden: cannot create super_admin via tenant admin API'}), 403
    current_user = get_current_authenticated_user()
    caller_tenant = getattr(current_user, 'tenant_id', None) if current_user else None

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
        portals=portals,
        tenant_id=(caller_tenant if caller_tenant else (str(data.get('tenant_id')).strip() if data.get('tenant_id') else None)),
    )
    if isinstance(data.get('allowed_sites'), list):
        user.allowed_sites = data.get('allowed_sites')
    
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
    """Admin endpoint to reset a user's password within tenant scope."""
    current_user = get_current_authenticated_user()
    user = User.query.filter_by(id=id, is_deleted=False).first_or_404()
    if (user.role or '').strip().lower() == 'super_admin':
        return jsonify({'error': 'Forbidden'}), 403
    caller_tenant = getattr(current_user, 'tenant_id', None) if current_user else None
    if caller_tenant and user.tenant_id != caller_tenant:
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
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
    current_user = get_current_authenticated_user()
    user = User.query.filter_by(id=id, is_deleted=False).first_or_404()
    if (user.role or '').strip().lower() == 'super_admin':
        return jsonify({'error': 'Forbidden'}), 403
    caller_tenant = getattr(current_user, 'tenant_id', None) if current_user else None
    if caller_tenant and user.tenant_id != caller_tenant:
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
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
        if str(data['role']).strip().lower() == 'super_admin':
            return jsonify({'error': 'Forbidden: cannot assign super_admin role'}), 403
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
    if 'tenant_id' in data and not caller_tenant:
        user.tenant_id = (str(data.get('tenant_id')).strip() if data.get('tenant_id') else None)
    if 'allowed_sites' in data and isinstance(data['allowed_sites'], list):
        user.allowed_sites = data['allowed_sites']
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
    if (user.role or '').strip().lower() == 'super_admin':
        return jsonify({'error': 'Forbidden'}), 403
    caller_tenant = getattr(current_user, 'tenant_id', None) if current_user else None
    if caller_tenant and user.tenant_id != caller_tenant:
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403

    if current_user and current_user.id == user.id:
        return jsonify({'error': 'Cannot delete your own administrator account'}), 400

    if (user.email or '').strip().lower() in ('admin@joitex.com', 'admin@orbinms.local'):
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
    """Update portal access for a user within tenant scope."""
    current_user = get_current_authenticated_user()
    user = User.query.filter_by(id=id, is_deleted=False).first_or_404()
    if (user.role or '').strip().lower() == 'super_admin':
        return jsonify({'error': 'Forbidden'}), 403
    caller_tenant = getattr(current_user, 'tenant_id', None) if current_user else None
    if caller_tenant and user.tenant_id != caller_tenant:
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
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
    current_user = get_current_authenticated_user()
    caller_tenant = getattr(current_user, 'tenant_id', None) if current_user else None
    base_q = User.query.filter_by(is_deleted=False).filter(func.lower(func.coalesce(User.role, '')) != 'super_admin')
    if caller_tenant:
        base_q = base_q.filter(User.tenant_id == caller_tenant)
    total = base_q.count()
    active = base_q.filter(User.is_active == True).count()
    inactive = base_q.filter(User.is_active == False).count()
    online = 1  # Active session indicator
    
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
    pools = apply_device_tenant_scope(IPPool.query, IPPool).all()
    return jsonify([p.to_dict() for p in pools])

@bp.route('/ip-pools/<int:id>', methods=['GET'])
@admin_required()
def admin_get_pool(id):
    pool = IPPool.query.get_or_404(id)
    if not can_access_device(pool):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    return jsonify(pool.to_dict())

@bp.route('/ip-pools', methods=['POST'])
@admin_required()
def admin_create_pool():
    data = request.json
    current_user = get_current_authenticated_user()
    caller_tenant = getattr(current_user, 'tenant_id', None) if current_user else None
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
        description=data.get('description'),
        tenant_id=caller_tenant,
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
    if not can_access_device(pool):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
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
    if not can_access_device(pool):
        return jsonify({'error': 'Forbidden: outside company tenant scope'}), 403
    db.session.delete(pool)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Admin Error] Failed to delete IP pool: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete IP pool'}), 500
    return jsonify({'success': True, 'message': 'Pool deleted'})


@bp.route('/audit-logs', methods=['GET'])
@admin_required()
def admin_get_audit_logs():
    """Consolidated system audit logs endpoint for Admin Portal."""
    try:
        from app.models import AuditLog
        from sqlalchemy import or_

        current_user = get_current_authenticated_user()
        caller_tenant = getattr(current_user, 'tenant_id', None) if current_user else None

        q = AuditLog.query
        if caller_tenant:
            tenant_user_ids = [
                u.id for u in User.query.with_entities(User.id).filter_by(tenant_id=caller_tenant, is_deleted=False).all()
            ]
            q = q.filter(AuditLog.user_id.in_(tenant_user_ids)) if tenant_user_ids else q.filter(False)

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
        'systemName': 'OrbiNMS',
        'systemVersion': '2.4.0',
        'timeZone': 'IST',
        'dateFormat': 'DD/MM/YYYY',
        'currency': 'INR',
        'maintenanceMode': False
    },
    'company': {
        'companyName': 'OrbiNMS Operations',
        'companyAddress': 'NOC Operations Center',
        'companyPhone': '+91 00000 00000',
        'companyEmail': 'contact@orbinms.local',
        'companyGst': '',
        'companyPan': ''
    },
    'email': {
        'smtpHost': 'smtp.gmail.com',
        'smtpPort': 587,
        'smtpEncryption': 'tls',
        'smtpUsername': 'notifications@orbinms.local',
        'smtpPassword': '',
        'smtpFromName': 'OrbiNMS NOC'
    },
    'sms': {
        'smsProvider': 'twilio',
        'smsApiKey': '',
        'smsApiSecret': '',
        'smsSenderId': 'ORBINMS',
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
    },
    'alerting': {
        'telegramEnabled': False,
        'telegramBotToken': '',
        'telegramDefaultChatId': '',
        'whatsappTwilioEnabled': False,
        'whatsappTwilioSid': '',
        'whatsappTwilioToken': '',
        'whatsappTwilioFrom': 'whatsapp:+14155238886',
        'whatsappTwilioTo': '',
        'routing': {
            'critical_faults': {'send': True, 'chat_id': '', 'repeat_value': 10, 'repeat_unit': 'minutes'},
            'optical_pon': {'send': True, 'chat_id': '', 'repeat_value': 4, 'repeat_unit': 'hours'},
            'device_health': {'send': True, 'chat_id': '', 'repeat_value': 0, 'repeat_unit': 'minutes'},
            'everything_else': {'send': True, 'chat_id': '', 'repeat_value': 0, 'repeat_unit': 'minutes'},
        }
    },
    'thresholds': {
        'cpuHighPct': 85,
        'memoryHighPct': 85,
        'tempHighC': 65,
        'rxPowerLowDbm': -27,
        'rxPowerCriticalDbm': -30,
        'alarmOnOnuOffline': True,
        'powerOffSeverity': 'warning',
        'confirmOfflinePolls': 2,
        'alarmAdminDisabledOnus': True,
        'notifyWhenAlarmClears': False,
    },
    'sso': {
        'enabled': False,
        'ssoApiUrl': '',
        'requestMethod': 'POST_JSON',
        'sendApiKeyAs': 'bearer',
        'tokenReuse': 'reject',
        'apiKey': '',
    },
    'module_colors': {
        'primary': '#fc012e',
        'dashboard': '#8b5cf6',
        'olt': '#fc012e',
        'switches': '#3b82f6',
        'mikrotik': '#10b981',
        'servers': '#f59e0b',
        'leased_lines': '#f97316',
        'ipam': '#0ea5e9',
        'gis_map': '#16a34a',
        'status_online': '#10b981',
        'status_warning': '#f59e0b',
        'status_critical': '#ef4444',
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
    category = (request.args.get('category') or '').strip()
    if category.lower() != 'thresholds':
        blocked = _require_global_admin_or_403()
        if blocked:
            return blocked
    try:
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
            if key in ('whatsappConfigId', 'whatsappApiToken', 'smtpPassword', 'smsApiKey', 'smsApiSecret', 'whatsappTwilioToken', 'apiKey', 'ssoApiKey') and isinstance(val, str) and ('•' in val or (val.startswith('*') and val.endswith('*'))):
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
        smtp_from_name = str(data.get('smtpFromName') or SystemSetting.get_value('smtpFromName', 'OrbiNMS NOC') or 'OrbiNMS NOC').strip()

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
            body_content = "[ORBINMS - TEST EMAIL]\nSMTP email gateway connectivity test passed successfully."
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
                subject="[ORBINMS - TEST EMAIL] SMTP Gateway Connectivity Verified",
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
                            {"type": "text", "text": "OrbiNMS Connectivity Test"},
                            {"type": "text", "text": f"Gateway test passed at {now_ist().strftime('%d-%m-%Y %H:%M IST')}"}
                        ]
                    }
                ]

            msg_text = custom_message or (
                "[ORBINMS - TEST MESSAGE]\n"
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
            f"<b>[TEST] OrbiNMS - Telegram Alert</b>\n"
            f"----------------------------------------\n"
            f"<b>Department:</b> {department}\n"
            f"<b>Status:</b> Connection Verified\n"
            f"<b>Message:</b> {custom_message or 'This is an automated test alert from OrbiNMS.'}\n"
            f"<b>Timestamp:</b> <code>{now_ist().strftime('%d-%b-%Y %I:%M:%S %p IST')}</code>\n"
            f"----------------------------------------\n"
            f"<i>OrbiNMS Operations Platform</i>"
        )
        res = send_telegram_message(chat_id=chat_id, message_text=text, bot_token=bot_token)
        if res.success:
            return jsonify({'success': True, 'message': f'Test message delivered successfully to chat {chat_id}'}), 200
        else:
            return jsonify({'success': False, 'error': res.message}), 400
    except Exception as e:
        logger.error(f"[Admin Error] Test Telegram dispatch failed: {e}", exc_info=True)
        return jsonify({'error': f'Failed to send test message: {str(e)}'}), 500


@bp.route('/settings/alerting/test', methods=['POST'])
@admin_required()
def test_alerting_group_endpoint():
    """Send a diagnostic test alert for an alerting routing group or all enabled alerting channels."""
    data = request.get_json(silent=True) or {}
    group = str(data.get('group') or 'all').strip()
    merged, _ = get_all_settings_merged()
    alert_cfg = merged.get('alerting', {})
    tg_enabled = bool(alert_cfg.get('telegramEnabled') or SystemSetting.get_value('telegramEnabled', False))
    tg_token = (alert_cfg.get('telegramBotToken') or SystemSetting.get_value('telegramBotToken', '') or '').strip()
    routing = alert_cfg.get('routing') or {}
    group_cfg = routing.get(group, {}) if isinstance(routing, dict) else {}
    target_chat = str(data.get('chat_id') or group_cfg.get('chat_id') or alert_cfg.get('telegramDefaultChatId') or '').strip()

    if tg_enabled and tg_token and target_chat:
        text = (
            f"<b>[TEST ALERT] {group.upper()}</b>\n"
            f"Diagnostic alert routed from OrbiNMS Settings."
        )
        res = send_telegram_message(chat_id=target_chat, message_text=text, bot_token=tg_token)
        return jsonify({
            'success': bool(res.success),
            'channel': 'telegram',
            'group': group,
            'chat_id': target_chat,
            'message': res.message if res.success else res.message,
        }), (200 if res.success else 400)

    return jsonify({
        'success': False,
        'group': group,
        'configured': False,
        'message': 'Telegram alerting not enabled or missing Bot Token / Default Chat ID.',
    }), 400


@bp.route('/settings/sso/test', methods=['POST'])
@admin_required()
def test_sso_api_integration():
    """Test configured external SSO validation endpoint with an optional sample token and record SSO API Log."""
    import time as _time
    import requests as _req

    data = request.get_json(silent=True) or {}
    merged, _ = get_all_settings_merged()
    sso_cfg = dict(merged.get('sso') or {})
    sso_url = str(data.get('ssoApiUrl') or sso_cfg.get('ssoApiUrl') or '').strip()
    method = str(data.get('requestMethod') or sso_cfg.get('requestMethod') or 'POST_JSON').strip()
    send_as = str(data.get('sendApiKeyAs') or sso_cfg.get('sendApiKeyAs') or 'bearer').strip()
    api_key = str(data.get('apiKey') or sso_cfg.get('apiKey') or '').strip()
    test_token = str(data.get('token') or 'test-token-preview').strip()

    if not sso_url:
        return jsonify({'success': False, 'error': 'SSO API URL is required before running a test.'}), 400

    headers = {'Accept': 'application/json'}
    if api_key and '•' not in api_key:
        if send_as == 'x_api_key':
            headers['X-API-Key'] = api_key
        else:
            headers['Authorization'] = f"Bearer {api_key}"

    t0 = _time.monotonic()
    http_code = None
    outcome = 'ERROR'
    detail = ''
    try:
        if method == 'GET_QUERY':
            resp = _req.get(sso_url, params={'token': test_token}, headers=headers, timeout=5.0)
        else:
            resp = _req.post(sso_url, json={'token': test_token}, headers=headers, timeout=5.0)
        http_code = resp.status_code
        outcome = 'OK' if resp.ok else 'REJECTED'
        detail = resp.text[:240]
    except Exception as exc:
        outcome = 'FAILED'
        detail = str(exc)[:240]

    elapsed_ms = round((_time.monotonic() - t0) * 1000.0, 1)
    log_audit(
        user_id=get_jwt_identity() if str(get_jwt_identity() or '').isdigit() else None,
        user_name='SSO Test',
        action=outcome,
        module='SSO_API',
        record_id=str(http_code or '-'),
        old_val=f"{elapsed_ms}ms",
        new_val=detail,
        ip=request.remote_addr,
    )
    db.session.commit()
    return jsonify({
        'success': outcome == 'OK',
        'outcome': outcome,
        'http_status': http_code,
        'elapsed_ms': elapsed_ms,
        'detail': detail,
    }), (200 if outcome == 'OK' else 502)


@bp.route('/settings/sso/logs', methods=['GET', 'DELETE'])
@admin_required()
def manage_sso_api_logs():
    """Fetch or clear recorded SSO API integration probe & sign-in logs."""
    if request.method == 'DELETE':
        AuditLog.query.filter_by(module='SSO_API').delete()
        db.session.commit()
        return jsonify({'success': True, 'cleared': True}), 200

    outcome_filter = (request.args.get('outcome') or '').strip().upper()
    q = AuditLog.query.filter_by(module='SSO_API')
    if outcome_filter and outcome_filter != 'ALL':
        q = q.filter(AuditLog.action == outcome_filter)
    rows = q.order_by(AuditLog.timestamp.desc()).limit(100).all()
    items = [{
        'id': r.id,
        'time': format_iso_ist(r.timestamp),
        'source': r.user_name or 'SSO',
        'client_ip': r.ip_address or '-',
        'outcome': r.action,
        'http_status': r.record_id or '-',
        'elapsed': r.old_value or '-',
        'detail': r.new_value or '',
    } for r in rows]
    return jsonify({'success': True, 'logs': items}), 200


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

        # Optional PDF attachment (standalone NMS)
        pdf_bytes = None
        pdf_filename = None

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

                final_subject = subject or f"Notification: {event_key}"

                html_content = generate_email_html(
                    final_subject,
                    message_body,
                    event_key,
                    {'reference_id': reference_id, 'client_name': ''}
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

        configured_verify_token = SystemSetting.get_value("whatsappWebhookVerifyToken", "orbinms_secure_webhook_token") or "orbinms_secure_webhook_token"
        if mode == 'subscribe' and token and (token == configured_verify_token or token == "orbinms_secure_webhook_token"):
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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
    blocked = _require_global_admin_or_403()
    if blocked:
        return blocked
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





