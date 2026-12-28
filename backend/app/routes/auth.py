from flask import Blueprint, request, jsonify
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    jwt_required,
    get_jwt_identity,
    set_access_cookies,
    set_refresh_cookies,
    unset_jwt_cookies
)
from .. import db, limiter
from ..models import User, SystemSetting, IspTenant, UserActivationCode, CommandCenterAuditLog, PasswordResetToken
from ..services_notification import send_telegram_message, process_telegram_updates, ensure_telegram_schema
from ..utils_time import now_ist, format_iso_ist
from .auth_utils import admin_required, is_user_active, is_super_admin, is_tenant_subscription_active, get_current_authenticated_user
import bcrypt
import time
import secrets
import hashlib
import re
import pyotp
import logging
from datetime import datetime, timedelta

bp = Blueprint('auth', __name__)
logger = logging.getLogger('auth')

@bp.route('/login', methods=['POST'])
@limiter.limit("5 per minute")
def login():
    try:
        data = request.get_json() or {}
        email = str(data.get('email', '')).strip().lower()
        password = str(data.get('password', '')).strip()

        if not email or not password:
            return jsonify({"success": False, "message": "Email and password required"}), 400

        user = User.query.filter(User.email.ilike(email)).first()

        if user and str(getattr(user, 'password_hash', '') or '').startswith('!PENDING!'):
            return jsonify({
                "success": False,
                "needs_activation": True,
                "email": user.email,
                "error": "Account pending activation",
                "message": "Your account is awaiting first-time activation. Switch to 'Activate Account' and enter your one-time activation code to set your password."
            }), 403

        if user and bcrypt.checkpw(password.encode('utf-8'), user.password_hash.encode('utf-8')):
            if not is_tenant_subscription_active(user):
                return jsonify({
                    "success": False,
                    "subscription_blocked": True,
                    "error": "Subscription suspended",
                    "message": "Your company subscription is currently suspended or expired. Please contact OrbiNMS platform administration."
                }), 403
            if not is_user_active(user):
                return jsonify({
                    "success": False,
                    "error": "Account deactivated",
                    "message": "Your account has been deactivated. Please contact an administrator."
                }), 403

            if getattr(user, 'is_totp_enabled', False) and user.totp_secret:
                totp_code = str(data.get('totp_code') or data.get('otp_code') or '').strip()
                if not totp_code:
                    return jsonify({
                        "success": False,
                        "requires_totp": True,
                        "message": "Two-factor authentication code is required."
                    }), 403
                if not pyotp.TOTP(user.totp_secret).verify(totp_code, valid_window=1):
                    return jsonify({
                        "success": False,
                        "requires_totp": True,
                        "message": "Invalid two-factor authentication code."
                    }), 401

            access_token = create_access_token(identity=str(user.id), additional_claims={"role": user.role})
            refresh_token = create_refresh_token(identity=str(user.id))
            redirect_url = "/portals/command-center/index.html" if is_super_admin(user) else "/portals/network/dashboard.html"
            resp = jsonify({
                "success": True,
                "access_token": access_token,
                "refresh_token": refresh_token,
                "user": user.to_dict(),
                "redirectUrl": redirect_url
            })
            set_access_cookies(resp, access_token)
            set_refresh_cookies(resp, refresh_token)
            return resp, 200

        return jsonify({"success": False, "message": "Invalid email or password"}), 401
    except Exception as e:
        logger.error(f"[Auth Error] Server error during authentication: {e}", exc_info=True)
        return jsonify({"success": False, "message": "An internal server error occurred during authentication."}), 500

@bp.route('/refresh', methods=['POST'])
@jwt_required(refresh=True)
def refresh_token():
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else User.query.get(user_id)
    if not is_user_active(user):
        return jsonify({
            "success": False,
            "error": "Account deactivated or not found",
            "message": "The user account associated with this token is deactivated, deleted, or does not exist."
        }), 403
        
    access_token = create_access_token(identity=str(user.id), additional_claims={"role": user.role})
    new_refresh_token = create_refresh_token(identity=str(user.id))
    resp = jsonify({
        "success": True,
        "access_token": access_token,
        "refresh_token": new_refresh_token
    })
    set_access_cookies(resp, access_token)
    set_refresh_cookies(resp, new_refresh_token)
    return resp, 200

@bp.route('/logout', methods=['POST', 'GET'])
def logout():
    resp = jsonify({
        "success": True,
        "message": "Logged out successfully"
    })
    unset_jwt_cookies(resp)
    # Extra defensive deletion of access and refresh cookies across root and refresh paths
    resp.delete_cookie('access_token_cookie', path='/')
    resp.delete_cookie('refresh_token_cookie', path='/api/auth/refresh')
    resp.delete_cookie('access_token_cookie')
    resp.delete_cookie('refresh_token_cookie')
    return resp, 200

@bp.route('/me', methods=['GET'])
@jwt_required()
def get_me():
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else User.query.get(user_id)
    if not is_user_active(user):
        return jsonify({
            "success": False,
            "error": "Account deactivated or not found",
            "message": "The user account associated with this token is deactivated, deleted, or does not exist."
        }), 403
    return jsonify({
        "success": True,
        "user": user.to_dict()
    }), 200

@bp.route('/activate-account', methods=['POST'])
@limiter.limit("10 per minute")
def activate_account():
    """First-time user onboarding: redeem one-time activation code, set password, and issue JWT session."""
    data = request.get_json(silent=True) or {}
    email = str(data.get('email') or '').strip().lower()
    raw_code = str(data.get('activation_code') or data.get('code') or '').strip()
    new_password = str(data.get('password') or data.get('new_password') or '').strip()

    if not email or not raw_code or not new_password:
        return jsonify({
            "success": False,
            "message": "Email, activation code, and new password are required."
        }), 400

    if len(new_password) < 8:
        return jsonify({
            "success": False,
            "message": "Password must be at least 8 characters long."
        }), 400

    norm_code = re.sub(r'[^A-Z0-9]', '', raw_code.upper())
    code_hash = hashlib.sha256(norm_code.encode('utf-8')).hexdigest()

    code_row = UserActivationCode.query.filter_by(code_hash=code_hash, is_deleted=False).first()
    if not code_row or (code_row.email or '').strip().lower() != email:
        return jsonify({"success": False, "message": "Invalid email or activation code."}), 400

    if code_row.is_revoked:
        return jsonify({"success": False, "message": "This activation code has been revoked."}), 403
    if code_row.used_at is not None:
        return jsonify({"success": False, "message": "This activation code has already been used."}), 409
    if code_row.expires_at < datetime.utcnow():
        return jsonify({"success": False, "message": "This activation code has expired. Request a new code from Super Admin."}), 410

    user = db.session.get(User, code_row.user_id)
    if not user or getattr(user, 'is_deleted', False) or not getattr(user, 'is_active', True) or is_super_admin(user):
        return jsonify({"success": False, "message": "Account is unavailable or disabled."}), 403

    if not is_tenant_subscription_active(user):
        return jsonify({
            "success": False,
            "subscription_blocked": True,
            "message": "Your company subscription is suspended or expired. Contact OrbiNMS platform administration."
        }), 403

    hashed = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    user.password_hash = hashed
    code_row.used_at = datetime.utcnow()
    db.session.add(CommandCenterAuditLog(
        actor_user_id=user.id,
        actor_email=user.email,
        action="user_activated",
        target_tenant_id=user.tenant_id,
        target_user_email=user.email,
        details=f"User {user.email} redeemed activation code {code_row.code_preview} and set initial password",
    ))

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({"success": False, "message": "Failed to activate account."}), 500

    access_token = create_access_token(identity=str(user.id), additional_claims={"role": user.role})
    refresh_token = create_refresh_token(identity=str(user.id))
    resp = jsonify({
        "success": True,
        "message": "Account activated successfully.",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "user": user.to_dict(),
        "redirectUrl": "/portals/network/dashboard.html",
    })
    set_access_cookies(resp, access_token)
    set_refresh_cookies(resp, refresh_token)
    return resp, 200


@bp.route('/forgot-password', methods=['POST'])
@limiter.limit("5 per minute")
def forgot_password():
    data = request.get_json() or {}
    email = str(data.get('email', '')).strip().lower()
    
    # Generic timing-safe response to prevent user account enumeration
    user = User.query.filter(User.email.ilike(email), User.is_deleted == False).first()
    
    if user:
        now = datetime.utcnow()
        # Prune expired/used tokens for hygiene
        try:
            PasswordResetToken.query.filter(
                (PasswordResetToken.expires_at < now) | (PasswordResetToken.used_at.isnot(None))
            ).delete(synchronize_session=False)
        except Exception:
            db.session.rollback()

        raw_reset_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_reset_token.encode('utf-8')).hexdigest()
        db.session.add(PasswordResetToken(
            token_hash=token_hash,
            user_id=user.id,
            expires_at=now + timedelta(minutes=15),
        ))
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
        logger.info("[Auth Security] Password reset token generated for user_id=%s", user.id)
        
    return jsonify({
        "success": True,
        "message": "If an account associated with that email exists, password reset instructions have been generated."
    }), 200

@bp.route('/reset-password', methods=['POST'])
@limiter.limit("5 per minute")
def reset_password():
    data = request.get_json() or {}
    reset_token = str(data.get('reset_token', '')).strip()
    new_password = str(data.get('new_password', '')).strip()
    
    if not reset_token or not new_password:
        return jsonify({"success": False, "message": "Reset token and new password required"}), 400
        
    if len(new_password) < 8:
        return jsonify({"success": False, "message": "Password must be at least 8 characters long"}), 400
        
    token_hash = hashlib.sha256(reset_token.encode('utf-8')).hexdigest()
    now = datetime.utcnow()
    token_row = PasswordResetToken.query.filter_by(token_hash=token_hash).first()
    
    if not token_row or token_row.used_at is not None or token_row.expires_at < now:
        return jsonify({"success": False, "message": "Invalid or expired reset token"}), 400
        
    user = db.session.get(User, token_row.user_id)
    if not user or getattr(user, 'is_deleted', False):
        return jsonify({"success": False, "message": "User not found"}), 404
        
    hashed = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    user.password_hash = hashed
    token_row.used_at = now
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({"success": False, "message": "Failed to update password"}), 500
    
    return jsonify({"success": True, "message": "Password reset successfully"}), 200

@bp.route('/2fa/setup', methods=['POST'])
@jwt_required()
def setup_2fa():
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else User.query.get(user_id)
    if not user:
        return jsonify({"success": False, "message": "User not found"}), 404
        
    # Generate cryptographic Base32 TOTP secret (RFC 6238)
    secret = pyotp.random_base32()
    user.totp_secret = secret
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "message": "Failed to save 2FA secret"}), 500
    
    qr_uri = pyotp.totp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="OrbiNMS")
    return jsonify({
        "success": True,
        "user_email": user.email,
        "totp_secret": secret,
        "qr_uri": qr_uri
    }), 200

@bp.route('/2fa/verify', methods=['POST'])
@jwt_required()
def verify_2fa():
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else User.query.get(user_id)
    if not user or not user.totp_secret:
        return jsonify({"success": False, "message": "2FA TOTP setup has not been initialized for this account"}), 400
        
    data = request.get_json() or {}
    code = str(data.get('code', '')).strip()
    
    if not code:
        return jsonify({"success": False, "message": "Verification code is required"}), 400
        
    totp = pyotp.TOTP(user.totp_secret)
    if totp.verify(code, valid_window=1):
        user.is_totp_enabled = True
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({"success": False, "message": "Failed to enable 2FA"}), 500
        return jsonify({"success": True, "message": "2FA TOTP verified and activated successfully"}), 200
        
    return jsonify({"success": False, "message": "Invalid 2FA TOTP verification code"}), 400

@bp.route('/register', methods=['POST'])
@admin_required()
def register():
    """Administrative user registration endpoint guarded strictly by server-side RBAC and tenant scope."""
    data = request.get_json() or {}
    email = (data.get('email') or '').strip().lower()
    password = str(data.get('password') or '').strip()
    name = (data.get('name') or '').strip()
    role = (data.get('role') or 'user').strip().lower()
    
    if not email or not password or not name:
        return jsonify({"message": "Email, password, and name are required"}), 400

    if role == 'super_admin':
        return jsonify({"message": "Forbidden: cannot assign super_admin role"}), 403

    caller = get_current_authenticated_user()
    caller_tenant = getattr(caller, 'tenant_id', None) if caller else None
    requested_tenant = (str(data.get('tenant_id')).strip() if data.get('tenant_id') else None)
    if caller_tenant and requested_tenant and requested_tenant != caller_tenant:
        return jsonify({"message": "Forbidden: cannot register users outside your company tenant"}), 403

    target_tenant = caller_tenant if caller_tenant else requested_tenant
    if caller_tenant and role in ('admin', 'system admin', 'administrator'):
        # Tenant-scoped admins may create tenant admins only within their own tenant (already bound above)
        pass
        
    if User.query.filter_by(email=email).first():
        return jsonify({"message": "User already exists"}), 400
        
    hashed = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    new_user = User(
        email=email,
        password_hash=hashed,
        name=name,
        role=role,
        tenant_id=target_tenant,
        permissions=data.get('permissions', []),
        portals=data.get('portals', [role])
    )
    if isinstance(data.get('allowed_sites'), list):
        new_user.allowed_sites = data.get('allowed_sites')
    
    db.session.add(new_user)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({"message": "Failed to create user"}), 500
    
    return jsonify({"message": "User created successfully", "user": new_user.to_dict()}), 201


# --- Employee Telegram Alerts Self-Service Linking ---

@bp.route('/profile', methods=['GET'])
@jwt_required()
def get_user_profile():
    """Retrieve authenticated employee profile with Telegram linking status."""
    ensure_telegram_schema()
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    if not user or not is_user_active(user):
        return jsonify({"success": False, "message": "User account inactive or not found"}), 403

    bot_username = str(SystemSetting.get_value("telegramBotUsername", "") or "").strip()
    return jsonify({
        "success": True,
        "user": user.to_dict(),
        "telegram": {
            "linked": bool(user.telegram_chat_id),
            "chat_id": user.telegram_chat_id or "",
            "username": user.telegram_username or "",
            "bot_username": bot_username,
            "bot_configured": bool(SystemSetting.get_value("telegramBotToken", ""))
        }
    }), 200


@bp.route('/telegram/generate-link', methods=['POST'])
@jwt_required()
def generate_telegram_link():
    """Generate secure deep-link and token for 1-click employee Telegram binding."""
    ensure_telegram_schema()
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    if not user:
        return jsonify({"success": False, "message": "User not found"}), 404

    token = secrets.token_hex(6)
    user.telegram_link_token = token
    db.session.commit()

    bot_username = str(SystemSetting.get_value("telegramBotUsername", "") or "").strip().lstrip('@')
    deep_link = f"https://t.me/{bot_username}?start=link_{token}" if bot_username else ""

    return jsonify({
        "success": True,
        "token": token,
        "bot_username": bot_username,
        "deep_link": deep_link
    }), 200


@bp.route('/telegram/manual-link', methods=['POST'])
@jwt_required()
def manual_telegram_link():
    """Link employee Telegram using explicit chat ID and username."""
    ensure_telegram_schema()
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    if not user:
        return jsonify({"success": False, "message": "User not found"}), 404

    data = request.get_json() or {}
    chat_id = str(data.get("chat_id", "") or "").strip()
    username = str(data.get("username", "") or "").strip().lstrip('@')

    if not chat_id:
        return jsonify({"success": False, "message": "Telegram Chat ID is required"}), 400

    user.telegram_chat_id = chat_id
    if username:
        user.telegram_username = username
    user.telegram_link_token = None
    db.session.commit()

    # Dispatch welcome message to confirm connection
    welcome_text = (
        f"<b>OrbiNMS - Account Linked</b>\n"
        f"----------------------------------------\n"
        f"Hello <b>{user.name}</b>,\n"
        f"Your personal Telegram account has been linked to OrbiNMS.\n"
        f"You will receive your direct operational task notifications and escalations here.\n"
        f"----------------------------------------\n"
        f"<i>OrbiNMS Operations Platform</i>"
    )
    send_telegram_message(chat_id, welcome_text)

    return jsonify({
        "success": True,
        "message": f"Telegram account linked successfully to Chat ID: {chat_id}",
        "telegram_chat_id": chat_id,
        "telegram_username": user.telegram_username
    }), 200


@bp.route('/telegram/unlink', methods=['POST'])
@jwt_required()
def unlink_telegram():
    """Unlink Telegram from authenticated employee profile."""
    ensure_telegram_schema()
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    if not user:
        return jsonify({"success": False, "message": "User not found"}), 404

    user.telegram_chat_id = None
    user.telegram_username = None
    user.telegram_link_token = None
    db.session.commit()

    return jsonify({"success": True, "message": "Telegram account unlinked successfully"}), 200


@bp.route('/telegram/test', methods=['POST'])
@jwt_required()
def test_user_telegram():
    """Send personal test alert to employee's linked Telegram."""
    ensure_telegram_schema()
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    if not user or not user.telegram_chat_id:
        return jsonify({"success": False, "message": "No linked Telegram account found for your profile"}), 400

    test_msg = (
        f"<b>[PERSONAL TEST] OrbiNMS Alert</b>\n"
        f"----------------------------------------\n"
        f"Hello <b>{user.name}</b>,\n"
        f"This is a test notification confirming that direct personal alerts are active.\n"
        f"<b>Role:</b> {user.role or 'Staff'}\n"
        f"<b>Email:</b> <code>{user.email}</code>\n"
        f"<b>Timestamp:</b> <code>{now_ist().strftime('%d-%b-%Y %I:%M:%S %p IST')}</code>\n"
        f"----------------------------------------\n"
        f"<i>OrbiNMS Operations Platform</i>"
    )
    res = send_telegram_message(user.telegram_chat_id, test_msg)
    if res.success:
        return jsonify({"success": True, "message": f"Test alert delivered to Telegram ({user.telegram_chat_id})"}), 200
    else:
        return jsonify({"success": False, "error": res.message}), 400


@bp.route('/telegram/status', methods=['GET'])
@jwt_required()
def get_user_telegram_status():
    """Check live status of Telegram linking, polling pending updates if waiting."""
    ensure_telegram_schema()
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    if not user:
        return jsonify({"success": False, "message": "User not found"}), 404

    if not user.telegram_chat_id and user.telegram_link_token:
        # Check if the user clicked /start link_... recently
        try:
            process_telegram_updates()
            db.session.refresh(user)
        except Exception:
            pass

    return jsonify({
        "success": True,
        "linked": bool(user.telegram_chat_id),
        "chat_id": user.telegram_chat_id or "",
        "username": user.telegram_username or ""
    }), 200


@bp.route('/preferences', methods=['GET', 'PUT'])
@jwt_required()
def user_locale_preferences():
    """Operator timezone (IANA UTC-first) & UI locale preference endpoint."""
    from zoneinfo import ZoneInfo
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    if not user:
        return jsonify({"success": False, "error": "User not found"}), 404

    if request.method == 'PUT':
        data = request.get_json(silent=True) or {}
        if 'timezone' in data:
            tz_val = str(data['timezone'] or 'UTC').strip()
            try:
                ZoneInfo(tz_val)
            except Exception:
                return jsonify({"success": False, "error": f"Invalid IANA timezone: {tz_val}"}), 400
            user.timezone = tz_val
        if 'locale' in data:
            user.locale = str(data['locale'] or 'en-US').strip()[:32]
        db.session.commit()

    return jsonify({
        "success": True,
        "timezone": getattr(user, 'timezone', None) or 'UTC',
        "locale": getattr(user, 'locale', None) or 'en-US',
    }), 200

