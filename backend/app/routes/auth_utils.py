"""
Authentication & Authorization Security Utilities
=================================================
Enforces server-side Role-Based Access Control (RBAC) and claim verification.
Zero tolerance for client-side-only security checks.
"""

from datetime import datetime
import hashlib
from functools import wraps
from flask import jsonify, request
from flask_jwt_extended import verify_jwt_in_request, get_jwt, get_jwt_identity
from app.models import User, Role
from app import db
from sqlalchemy import func


class _ApiKeyPrincipal:
    """Lightweight principal representing a validated scoped M2M ApiKey."""

    def __init__(self, key_row):
        self.id = None
        self.api_key_id = key_row.id
        self.email = f"apikey:{key_row.key_prefix}"
        self.name = f"APIKey:{key_row.name}"
        self.role = "apikey"
        self.is_active = True
        self.is_deleted = False
        self.tenant_id = key_row.tenant_id
        self.allowed_sites = key_row.allowed_sites
        self.permissions = key_row.scopes
        self.portals = ["network"]


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256((raw_key or "").encode("utf-8")).hexdigest()


def extract_request_api_key():
    key = (request.headers.get("X-API-Key") or "").strip()
    if key:
        return key
    auth_hdr = (request.headers.get("Authorization") or "").strip()
    if auth_hdr.lower().startswith("bearer "):
        tok = auth_hdr[7:].strip()
        if tok.startswith("orbi_"):
            return tok
    return None


def resolve_api_key_principal():
    """Validate X-API-Key / Bearer orbi_... token against api_keys table."""
    raw = extract_request_api_key()
    if not raw:
        return None
    try:
        from app.models_network import ApiKey
        digest = hash_api_key(raw)
        row = ApiKey.query.filter_by(key_hash=digest, is_deleted=False).first()
        if not row or not row.is_active or row.revoked:
            return None
        if row.expires_at and row.expires_at < datetime.utcnow():
            return None
        row.last_used_at = datetime.utcnow()
        db.session.commit()
        return _ApiKeyPrincipal(row)
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return None


def get_user_effective_permissions(user):
    """
    Resolve the complete, flattened set of effective permissions for a user.
    Aggregates:
    1. Unconditional wildcard ('*', 'all') for administrative roles ('admin', 'system admin', 'administrator').
    2. Direct user permissions stored in User.permissions_json when explicitly configured (authoritative).
    3. Fallback to role-level permissions in Role.permissions_json if direct user permissions are not configured.
    """
    if not user:
        return set()

    role_name = (user.role or '').strip().lower()
    if role_name in ('admin', 'system admin', 'administrator'):
        return {'*', 'all'}

    ROLE_PORTAL_MAP = {
        'finance': 'finance manager',
        'callcenter': 'call center',
        'call center': 'call center',
        'sales': 'sales manager',
        'sales manager': 'sales manager',
        'salesexec': 'sales executive',
        'sales executive': 'sales executive',
        'inventory': 'inventory manager',
        'inventory manager': 'inventory manager',
        'network': 'network admin',
        'network admin': 'network admin',
        'admin': 'admin'
    }

    # 1. Direct user permissions if explicitly configured (authoritative per-user configuration)
    if user.permissions is not None and isinstance(user.permissions, (list, set, tuple)):
        return {str(p).strip().lower() for p in user.permissions if isinstance(p, str) and p.strip()}

    perms = set()
    # 2. Inherit from Role table if direct user permissions are not customized
    if user.role:
        try:
            target_alias = ROLE_PORTAL_MAP.get(role_name, role_name)
            role_obj = Role.query.filter(
                (func.lower(Role.name) == role_name) |
                (func.lower(Role.name) == target_alias) |
                (func.lower(Role.name).like(f"{role_name}%"))
            ).first()
            if role_obj and role_obj.permissions:
                for p in role_obj.permissions:
                    if isinstance(p, str) and p.strip():
                        perms.add(p.strip().lower())
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass

    # 3. Fallback: if role permissions not configured, infer module wildcard from assigned role/portal
    if not perms:
        for mod in ('finance', 'callcenter', 'sales', 'salesexec', 'inventory', 'network'):
            if role_name == mod or (getattr(user, 'portals', None) and mod in [str(x).strip().lower() for x in user.portals]):
                perms.add(mod)

    return perms


def is_super_admin(user) -> bool:
    """True strictly for the isolated Orbi Command Center platform owner role."""
    if user is None:
        return False
    return (getattr(user, 'role', '') or '').strip().lower() == 'super_admin'


def is_tenant_subscription_active(user) -> bool:
    """Verify that the user's ISP company subscription (if registered in IspTenant) is active/trial and unexpired."""
    if user is None:
        return False
    if is_super_admin(user):
        return True
    tenant_id = getattr(user, 'tenant_id', None)
    if not tenant_id:
        return True
    try:
        from app.models import IspTenant
        tenant = IspTenant.query.filter_by(tenant_id=str(tenant_id).strip(), is_deleted=False).first()
        if tenant is not None:
            return bool(tenant.is_subscription_active())
        return True
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return True


def is_user_active(user):
    """Returns True if the user exists, is not marked deleted, is active, and has an active tenant subscription."""
    if user is None:
        return False
    if getattr(user, 'is_deleted', False) in (True, 1):
        return False
    if getattr(user, 'is_active', True) in (False, 0):
        return False
    if not is_tenant_subscription_active(user):
        return False
    return True


def has_permission(user, *required_permissions, require_all=False):
    """
    Check if a user possesses the requested permission(s).
    - Inactive or deleted users always evaluate to False.
    - Isolated super_admin NEVER holds company network/operational permissions (Command Center only).
    - System/company administrators ('admin', 'system admin', 'administrator') evaluate to True within their scope.
    - Permissions with wildcard ('*', 'all') satisfy any requirement.
    - Module wildcards (e.g. 'inventory:*') satisfy granular child permissions.
    - A write permission (e.g. 'inventory:write') satisfies read queries (e.g. 'inventory:read').
    - A read permission (e.g. 'inventory:read') NEVER satisfies write queries (e.g. 'inventory:write').
    - Any module permission (e.g. 'inventory:read' or 'inventory:write') satisfies module presence queries (e.g. 'inventory').
    """
    if not is_user_active(user):
        return False

    if is_super_admin(user):
        if required_permissions and all(str(p).strip().lower().startswith('command_center') for p in required_permissions):
            return True
        return False

    role_name = (user.role or '').strip().lower()
    if role_name in ('admin', 'system admin', 'administrator'):
        return True

    eff_perms = get_user_effective_permissions(user)
    if '*' in eff_perms or 'all' in eff_perms:
        return True

    if not required_permissions:
        return True

    def _matches_one(req):
        req_norm = req.strip().lower()
        if req_norm in eff_perms:
            return True

        if ':' in req_norm:
            parts = req_norm.split(':')
            mod = parts[0]
            action = parts[-1]

            # Explicit module wildcard like 'sales:*' grants all actions in that module
            if f"{mod}:*" in eff_perms:
                return True

            # Check if this user has explicit granular sub-module page permissions configured for this module
            has_granular_in_mod = any(p.startswith(f"{mod}:") and len(p.split(':')) >= 3 for p in eff_perms)

            # Top-level module name or coarse write/read grants all actions ONLY if user is not restricted granularly
            if not has_granular_in_mod:
                if mod in eff_perms:
                    return True
                # General module write grants all actions in module
                if f"{mod}:write" in eff_perms:
                    return True
                # General module read grants sub-module read
                if action == 'read' and f"{mod}:read" in eff_perms:
                    return True

            # 3-part check (e.g. 'sales:leads:read' or 'sales:leads:write')
            if len(parts) >= 3:
                sub = parts[1]
                if f"{mod}:{sub}:*" in eff_perms:
                    return True
                # Sub-module write grants sub-module read
                if action == 'read' and f"{mod}:{sub}:write" in eff_perms:
                    return True

            # 2-part general write check: any sub-module write grants general module write
            if len(parts) == 2 and action == 'write':
                if any(p.startswith(f"{mod}:") and (p.endswith(":write") or p.endswith(":*") or p.endswith(":admin")) for p in eff_perms):
                    return True

            # 2-part general read check: any sub-module permission in that module grants general module read
            if len(parts) == 2 and action == 'read':
                if any(p.startswith(f"{mod}:") for p in eff_perms):
                    return True

            # sales:approve grants sales:write
            if action == 'write' and mod == 'sales' and ('sales:approve' in eff_perms or 'sales:feasibility:write' in eff_perms):
                return True

            return False
        else:
            # req is a module check (e.g. 'inventory'), any permission in that module satisfies it
            if any(p.startswith(f"{req_norm}:") for p in eff_perms):
                return True
            return False

    if require_all:
        return all(_matches_one(p) for p in required_permissions)
    return any(_matches_one(p) for p in required_permissions)


def permission_required(*required_permissions, require_all=False):
    """
    Decorator enforcing granular Role-Based Access Control (RBAC).
    - Unconditional administrator bypass for 'admin', 'system admin', 'administrator' or permissions containing '*' / 'all'.
    - Immediate 403 Forbidden rejection for deactivated or deleted accounts.
    - Resolves permissions across User and Role records.
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            raw_api_key = extract_request_api_key()
            if raw_api_key is not None:
                api_principal = resolve_api_key_principal()
                if api_principal is None:
                    return jsonify({
                        "success": False,
                        "error": "Unauthorized: Invalid, expired, or revoked API key"
                    }), 401
                if not has_permission(api_principal, *required_permissions, require_all=require_all):
                    perms_label = ", ".join(required_permissions)
                    return jsonify({
                        "success": False,
                        "error": "Forbidden: API key lacks required scope",
                        "required_permissions": list(required_permissions),
                        "message": f"Requires scope [{perms_label}]."
                    }), 403
                return fn(*args, **kwargs)

            verify_jwt_in_request()
            user = get_current_authenticated_user()

            if not user:
                # Check token claims as fallback (e.g. test synthetic claims)
                claims = get_jwt()
                token_role = (claims.get("role") or "").strip().lower()
                if token_role in ('admin', 'system admin', 'administrator'):
                    return fn(*args, **kwargs)
                return jsonify({
                    "success": False,
                    "error": "Unauthorized: User not found or session invalid"
                }), 401

            if not is_user_active(user):
                return jsonify({
                    "success": False,
                    "error": "Account deactivated",
                    "message": "Your account has been deactivated. Please contact an administrator."
                }), 403

            if not has_permission(user, *required_permissions, require_all=require_all):
                perms_label = ", ".join(required_permissions)
                return jsonify({
                    "success": False,
                    "error": "Forbidden: Insufficient privileges to perform this action",
                    "required_permissions": list(required_permissions),
                    "message": f"Requires permission [{perms_label}]."
                }), 403

            return fn(*args, **kwargs)
        return wrapper
    return decorator


def roles_required(*allowed_roles):
    """
    Decorator enforcing that the authenticated JWT subject possesses one of the allowed roles.
    Administrator ('admin') role is unconditionally authorized across all administrative actions.
    Deactivated accounts are immediately rejected with HTTP 403.
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            user_role = (claims.get("role") or "").strip().lower()

            identity = get_jwt_identity()
            if identity:
                try:
                    uid = int(identity) if str(identity).isdigit() else identity
                    user = db.session.get(User, uid) if isinstance(uid, int) else User.query.get(uid)
                    if user:
                        if not is_user_active(user):
                            return jsonify({
                                "success": False,
                                "error": "Account deactivated",
                                "message": "Your account has been deactivated. Please contact an administrator."
                            }), 403
                        if not user_role and user.role:
                            user_role = user.role.strip().lower()
                except Exception:
                    try:
                        db.session.rollback()
                    except Exception:
                        pass

            normalized_allowed = [r.strip().lower() for r in allowed_roles]
            if "super_admin" in normalized_allowed and len(normalized_allowed) == 1:
                if user_role != "super_admin":
                    return jsonify({
                        "success": False,
                        "error": "Forbidden: Orbi Command Center Super Admin access required"
                    }), 403
                return fn(*args, **kwargs)

            if user_role == "super_admin" and "super_admin" not in normalized_allowed:
                return jsonify({
                    "success": False,
                    "error": "Forbidden: Super Admin cannot access company operational routes"
                }), 403

            if "admin" not in normalized_allowed:
                normalized_allowed.append("admin")

            if user_role not in normalized_allowed:
                return jsonify({
                    "success": False,
                    "error": "Forbidden: Insufficient privileges to perform this action"
                }), 403

            return fn(*args, **kwargs)
        return wrapper
    return decorator


def admin_required():
    """Shorthand decorator enforcing administrative access (tenant-scoped when user has tenant_id)."""
    return roles_required('admin')


def super_admin_required():
    """Decorator strictly enforcing isolated Super Admin access for Orbi Command Center."""
    return roles_required('super_admin')


def auth_or_apikey_required(*required_permissions):
    """Accept either a valid JWT user or a valid scoped X-API-Key."""
    return permission_required(*required_permissions)


def get_current_authenticated_user():
    """Resolve and return the currently authenticated User or _ApiKeyPrincipal."""
    api_principal = resolve_api_key_principal()
    if api_principal is not None:
        return api_principal
    try:
        verify_jwt_in_request(optional=True)
        identity = get_jwt_identity()
        if not identity:
            return None
        uid = int(identity) if str(identity).isdigit() else identity
        if isinstance(uid, int):
            return db.session.get(User, uid)
        return User.query.filter_by(email=str(identity)).first()
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return None


def enforce_store_access(target_store_id):
    """
    Validates that the current user has operational permission on target_store_id.
    Returns (True, None) if authorized.
    Returns (False, error_response_tuple) if unauthorized (HTTP 403).
    - Admins and unassigned users (global managers) have unrestricted access.
    - Scoped users are strictly restricted to target_store_id == assigned_store_id.
    """
    if target_store_id is None or target_store_id == '':
        return True, None

    user = get_current_authenticated_user()
    if not user:
        return True, None

    user_role = (user.role or '').strip().lower()
    if user_role in ['admin', 'system admin', 'administrator']:
        return True, None

    if not user.assigned_store_id:
        return True, None

    try:
        req_store_id = int(target_store_id)
    except (ValueError, TypeError):
        return False, (jsonify({
            "success": False,
            "error": "Invalid store identification parameter"
        }), 400)

    if user.assigned_store_id != req_store_id:
        store_name = f"Store #{user.assigned_store_id}"
        return False, (jsonify({
            "success": False,
            "error": f"Access denied: You are assigned to '{store_name}' and cannot perform inventory operations on another store."
        }), 403)

    return True, None


def is_global_tenant_user(user) -> bool:
    """True only for legacy unscoped admins without tenant_id/allowed_sites; false for super_admin, company-scoped users, and non-admin operators."""
    if not user:
        return False
    if is_super_admin(user):
        return False
    has_tenant = bool(getattr(user, 'tenant_id', None))
    has_sites = bool(getattr(user, 'allowed_sites', None))
    if has_tenant or has_sites:
        return False
    role_name = (getattr(user, 'role', '') or '').strip().lower()
    if role_name in ('admin', 'system admin', 'administrator'):
        return True
    perms = get_user_effective_permissions(user)
    if '*' in perms or 'all' in perms:
        return True
    return False


def apply_device_tenant_scope(query, model_cls=None, user=None):
    """Restrict SQLAlchemy NetworkDevice / IPPool / MaintenanceWindow query to user's tenant_id and allowed_sites."""
    u = user or get_current_authenticated_user()
    if not u:
        return query
    if is_super_admin(u):
        return query.filter(False)
    if is_global_tenant_user(u):
        return query
    if model_cls is None:
        from app.models_network import NetworkDevice
        model_cls = NetworkDevice

    tenant_id = getattr(u, 'tenant_id', None)
    if tenant_id and hasattr(model_cls, 'tenant_id'):
        query = query.filter(model_cls.tenant_id == tenant_id)

    sites = [s for s in (getattr(u, 'allowed_sites', None) or []) if s]
    if sites and hasattr(model_cls, 'site'):
        query = query.filter(model_cls.site.in_(sites))
    return query


def can_access_device(device, user=None) -> bool:
    """Return False if the current scoped operator lacks tenant/site access for this device."""
    if device is None:
        return True
    u = user or get_current_authenticated_user()
    if not u:
        return True
    if is_super_admin(u):
        return False
    if is_global_tenant_user(u):
        return True
    tenant_id = getattr(u, 'tenant_id', None)
    if tenant_id and getattr(device, 'tenant_id', None) != tenant_id:
        return False
    sites = [s.lower() for s in (getattr(u, 'allowed_sites', None) or []) if s]
    if sites:
        dev_site = (getattr(device, 'site', None) or '').strip().lower()
        if dev_site not in sites:
            return False
    return True
