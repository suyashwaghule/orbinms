"""
Password Vault Security & 2FA Service
Handles AES Fernet encryption at rest for individual admin credentials,
configuration file attachments, Email OTP generation/dispatch, TOTP authentication,
emergency recovery codes, master password verification, and time-bound session management.
Strict Zero Emojis Policy enforced.
"""

import os
import io
import json
import base64
import hashlib
import hmac
import secrets
import logging
from datetime import datetime, timedelta

from flask import current_app, request
from cryptography.fernet import Fernet
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash, check_password_hash
import pyotp
import qrcode

from app import db
from app.models import AdminVaultItem, AdminVault2FA, AdminVaultHistory, User
from app.utils_time import now_ist, format_iso_ist
from app.services_notification import send_smtp_email

logger = logging.getLogger('vault_service')
_vault_schema_ensured = False


def ensure_vault_schema():
    """Ensure admin_vault_items, admin_vault_2fa, and admin_vault_history tables exist with all required security columns."""
    global _vault_schema_ensured
    if _vault_schema_ensured:
        return
    try:
        inspector = inspect(db.engine)
        table_names = set(inspector.get_table_names())

        if 'admin_vault_items' not in table_names or 'admin_vault_2fa' not in table_names or 'admin_vault_history' not in table_names:
            db.create_all()
            logger.info("Admin Vault tables verified and created successfully.")

        # Check and add newly added columns in admin_vault_items
        if 'admin_vault_items' in set(inspector.get_table_names()):
            cols_items = {col['name'] for col in inspector.get_columns('admin_vault_items')}
            with db.engine.connect() as conn:
                if 'folder' not in cols_items:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_items ADD COLUMN folder VARCHAR(100) DEFAULT 'General';"))
                        conn.commit()
                        logger.info("Added folder column to admin_vault_items.")
                    except Exception as ex:
                        logger.warning(f"Could not add folder column: {ex}")

                if 'tags' not in cols_items:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_items ADD COLUMN tags VARCHAR(255) NULL;"))
                        conn.commit()
                        logger.info("Added tags column to admin_vault_items.")
                    except Exception as ex:
                        logger.warning(f"Could not add tags column: {ex}")

                if 'expires_at' not in cols_items:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_items ADD COLUMN expires_at TIMESTAMP NULL;"))
                        conn.commit()
                        logger.info("Added expires_at column to admin_vault_items.")
                    except Exception as ex:
                        logger.warning(f"Could not add expires_at column: {ex}")

                if 'config_filename' not in cols_items:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_items ADD COLUMN config_filename VARCHAR(150) NULL;"))
                        conn.commit()
                        logger.info("Added config_filename column to admin_vault_items.")
                    except Exception as ex:
                        logger.warning(f"Could not add config_filename column: {ex}")

                if 'config_filesize' not in cols_items:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_items ADD COLUMN config_filesize INTEGER DEFAULT 0;"))
                        conn.commit()
                        logger.info("Added config_filesize column to admin_vault_items.")
                    except Exception as ex:
                        logger.warning(f"Could not add config_filesize column: {ex}")

                if 'encrypted_config' not in cols_items:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_items ADD COLUMN encrypted_config TEXT NULL;"))
                        conn.commit()
                        logger.info("Added encrypted_config column to admin_vault_items.")
                    except Exception as ex:
                        logger.warning(f"Could not add encrypted_config column: {ex}")

                if 'created_by_name' not in cols_items:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_items ADD COLUMN created_by_name VARCHAR(120) NULL;"))
                        conn.commit()
                        logger.info("Added created_by_name column to admin_vault_items.")
                    except Exception as ex:
                        logger.warning(f"Could not add created_by_name column: {ex}")

                if 'last_modified_by_name' not in cols_items:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_items ADD COLUMN last_modified_by_name VARCHAR(120) NULL;"))
                        conn.commit()
                        logger.info("Added last_modified_by_name column to admin_vault_items.")
                    except Exception as ex:
                        logger.warning(f"Could not add last_modified_by_name column: {ex}")

                if 'last_accessed_by_name' not in cols_items:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_items ADD COLUMN last_accessed_by_name VARCHAR(120) NULL;"))
                        conn.commit()
                        logger.info("Added last_accessed_by_name column to admin_vault_items.")
                    except Exception as ex:
                        logger.warning(f"Could not add last_accessed_by_name column: {ex}")

        # Check and add newly added columns in admin_vault_2fa
        if 'admin_vault_2fa' in set(inspector.get_table_names()):
            cols_2fa = {col['name'] for col in inspector.get_columns('admin_vault_2fa')}
            with db.engine.connect() as conn:
                if 'failed_attempts' not in cols_2fa:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_2fa ADD COLUMN failed_attempts INTEGER DEFAULT 0;"))
                        conn.commit()
                        logger.info("Added failed_attempts column to admin_vault_2fa.")
                    except Exception as ex:
                        logger.warning(f"Could not add failed_attempts column: {ex}")

                if 'locked_until' not in cols_2fa:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_2fa ADD COLUMN locked_until TIMESTAMP NULL;"))
                        conn.commit()
                        logger.info("Added locked_until column to admin_vault_2fa.")
                    except Exception as ex:
                        logger.warning(f"Could not add locked_until column: {ex}")

                if 'totp_secret' not in cols_2fa:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_2fa ADD COLUMN totp_secret VARCHAR(64) NULL;"))
                        conn.commit()
                        logger.info("Added totp_secret column to admin_vault_2fa.")
                    except Exception as ex:
                        logger.warning(f"Could not add totp_secret column: {ex}")

                if 'totp_enabled' not in cols_2fa:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_2fa ADD COLUMN totp_enabled BOOLEAN DEFAULT 0;"))
                        conn.commit()
                        logger.info("Added totp_enabled column to admin_vault_2fa.")
                    except Exception as ex:
                        logger.warning(f"Could not add totp_enabled column: {ex}")

                if 'recovery_codes_hash' not in cols_2fa:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_2fa ADD COLUMN recovery_codes_hash TEXT NULL;"))
                        conn.commit()
                        logger.info("Added recovery_codes_hash column to admin_vault_2fa.")
                    except Exception as ex:
                        logger.warning(f"Could not add recovery_codes_hash column: {ex}")

                if 'master_password_hash' not in cols_2fa:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_2fa ADD COLUMN master_password_hash VARCHAR(255) NULL;"))
                        conn.commit()
                        logger.info("Added master_password_hash column to admin_vault_2fa.")
                    except Exception as ex:
                        logger.warning(f"Could not add master_password_hash column: {ex}")

                if 'auto_lock_minutes' not in cols_2fa:
                    try:
                        conn.execute(text("ALTER TABLE admin_vault_2fa ADD COLUMN auto_lock_minutes INTEGER DEFAULT 15;"))
                        conn.commit()
                        logger.info("Added auto_lock_minutes column to admin_vault_2fa.")
                    except Exception as ex:
                        logger.warning(f"Could not add auto_lock_minutes column: {ex}")

        _vault_schema_ensured = True
    except Exception as e:
        logger.error(f"Error ensuring vault schema: {e}")


def get_vault_fernet(version: str = "v1") -> Fernet:
    """
    Derive a deterministic 32-byte urlsafe Fernet key from master key hierarchy:
    1. os.environ.get('VAULT_SECRET_KEY')
    2. Persistent key file in instance/vault_master.key
    3. current_app.config.get('SECRET_KEY')
    4. Fallback master secret
    Guarantees AES-128-CBC + HMAC-SHA256 authenticated symmetric encryption.
    """
    secret = os.environ.get('VAULT_SECRET_KEY')
    if not secret:
        try:
            instance_dir = getattr(current_app, 'instance_path', None) or os.path.abspath('instance')
            key_file = os.path.join(instance_dir, 'vault_master.key')
            if os.path.exists(key_file):
                with open(key_file, 'r', encoding='utf-8') as kf:
                    secret = kf.read().strip()
            elif os.path.isdir(instance_dir):
                new_key = secrets.token_hex(32)
                try:
                    with open(key_file, 'w', encoding='utf-8') as kf:
                        kf.write(new_key)
                    secret = new_key
                    logger.info("Generated persistent instance/vault_master.key for Admin Vault.")
                except Exception:
                    pass
        except Exception:
            pass

    if not secret:
        try:
            secret = current_app.config.get('SECRET_KEY')
        except Exception:
            secret = None

    if not secret:
        secret = 'joitex-fiber-ivm-vault-master-secret-key-2026'

    key_bytes = hashlib.sha256(secret.encode('utf-8')).digest()
    fernet_key = base64.urlsafe_b64encode(key_bytes)
    return Fernet(fernet_key)


def encrypt_vault_password(plaintext: str) -> str:
    """Encrypt a password string into an authenticated versioned ciphertext."""
    if not plaintext:
        return ""
    f = get_vault_fernet("v1")
    ct_bytes = f.encrypt(plaintext.encode('utf-8'))
    return f"v1:{ct_bytes.decode('utf-8')}"


def decrypt_vault_password(ciphertext: str) -> str:
    """Decrypt a ciphertext back into the original password string (supports v1: prefix and legacy)."""
    if not ciphertext:
        return ""
    raw_ct = ciphertext
    version = "v1"
    if ciphertext.startswith("v1:"):
        raw_ct = ciphertext[3:]
        version = "v1"

    f = get_vault_fernet(version)
    pt_bytes = f.decrypt(raw_ct.encode('utf-8'))
    return pt_bytes.decode('utf-8')


def encrypt_vault_config(content_bytes: bytes) -> str:
    """Encrypt configuration file content bytes into an authenticated versioned ciphertext."""
    if not content_bytes:
        return ""
    f = get_vault_fernet("v1")
    ct_bytes = f.encrypt(content_bytes)
    return f"v1:{ct_bytes.decode('utf-8')}"


def decrypt_vault_config(ciphertext: str) -> bytes:
    """Decrypt ciphertext back into the original configuration file content bytes."""
    if not ciphertext:
        return b""
    raw_ct = ciphertext
    version = "v1"
    if ciphertext.startswith("v1:"):
        raw_ct = ciphertext[3:]
        version = "v1"

    f = get_vault_fernet(version)
    return f.decrypt(raw_ct.encode('utf-8'))


def mask_email(email: str) -> str:
    """Mask email for privacy, e.g. 'admin@joitex.com' -> 'ad***@joitex.com'."""
    if not email or '@' not in email:
        return 'your registered email'
    parts = email.split('@')
    user_part = parts[0]
    domain_part = parts[1]
    if len(user_part) <= 2:
        masked_user = user_part[0] + '***'
    else:
        masked_user = user_part[:2] + '***' + user_part[-1]
    return f"{masked_user}@{domain_part}"


def generate_and_send_vault_otp(user: User) -> tuple[bool, str, dict]:
    """
    Generate a 6-digit numeric OTP, save its SHA-256 hash with a 10-minute expiry,
    and dispatch an official 2FA security email containing the raw OTP to the user's address.
    Raw OTP is NEVER stored in plaintext in the database.
    """
    if not user:
        return False, "User does not have a registered email address for 2FA.", {}

    ensure_vault_schema()

    # Determine registered email target: prioritize authenticated user's genuine email,
    # or resolve the registered administrator account if logged in via initial baseline account
    target_email = (user.email or '').strip()
    registered_admin = None
    if not target_email or target_email.lower() == 'admin@joitex.com':
        registered_admin = User.query.filter(
            User.role.in_(['admin', 'system admin', 'administrator']),
            User.email.isnot(None),
            User.email != '',
            User.email != 'admin@joitex.com',
            User.is_active == True,
            User.is_deleted == False
        ).order_by(User.id.desc()).first()

        if registered_admin and registered_admin.email:
            target_email = registered_admin.email.strip()
        else:
            try:
                from app.models import SystemSetting
                setting_email = SystemSetting.get_value("adminEmail") or SystemSetting.get_value("smtpUsername") or SystemSetting.get_value("alertEmail")
                if setting_email and '@' in str(setting_email):
                    target_email = str(setting_email).strip()
            except Exception:
                pass

    if not target_email or '@' not in target_email:
        target_email = user.email or 'admin@joitex.com'

    record = AdminVault2FA.query.filter_by(user_id=user.id).first()
    now_utc = datetime.utcnow()

    # Check if account 2FA is currently frozen / locked due to failed attempts
    if record and record.locked_until and record.locked_until > now_utc:
        remaining_mins = max(1, int((record.locked_until - now_utc).total_seconds() / 60))
        return False, f"2FA verification is temporarily locked due to multiple failed attempts. Please wait {remaining_mins} minutes.", {
            "locked": True,
            "lock_remaining_minutes": remaining_mins
        }

    # Rate limiting: Check if an OTP was sent in the last 45 seconds
    if record and record.otp_expires_at and record.updated_at:
        seconds_since_last = (now_utc - record.updated_at).total_seconds()
        if seconds_since_last < 45:
            remaining = int(45 - seconds_since_last)
            return False, f"Please wait {remaining} seconds before requesting a new verification code.", {}

    # Generate cryptographically secure 6-digit numeric OTP
    otp = f"{secrets.randbelow(900000) + 100000}"
    otp_hash = hashlib.sha256(otp.encode('utf-8')).hexdigest()
    expires_at = now_utc + timedelta(minutes=10)

    if not record:
        record = AdminVault2FA(
            user_id=user.id,
            otp_code=otp_hash,
            otp_expires_at=expires_at,
            failed_attempts=0,
            locked_until=None,
            created_at=now_utc,
            updated_at=now_utc
        )
        db.session.add(record)
    else:
        record.otp_code = otp_hash
        record.otp_expires_at = expires_at
        record.updated_at = now_utc

    db.session.commit()

    # Build Minimal Responsive HTML Email (Zero Emojis Enforced)
    masked_target = mask_email(target_email)
    client_ip = request.remote_addr if request else 'Unknown'
    request_time_ist = now_ist().strftime('%d/%m/%Y %I:%M:%S %p IST')

    email_subject = "Joitex Fiber IVM - Password Vault 2FA Verification Code"
    email_body_text = (
        f"Joitex Fiber IVM - Administrative Password Vault 2FA\n\n"
        f"Your 6-digit verification code is: {otp}\n\n"
        f"This code will expire in 10 minutes.\n"
        f"Requested at: {request_time_ist}\n"
        f"Source IP: {client_ip}\n\n"
        f"If you did not request this verification code, your account credentials may be compromised. "
        f"Please contact your system administrator immediately.\n\n"
        f"Joitex Fiber IVM - Operations Platform"
    )

    email_body_html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Password Vault 2FA Verification</title>
</head>
<body style="margin: 0; padding: 0; background-color: #f1f5f9; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
    <table width="100%" bgcolor="#f1f5f9" cellpadding="0" cellspacing="0" border="0" style="padding: 24px 12px;">
        <tr>
            <td align="center">
                <table width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width: 540px; background: #ffffff; border-radius: 12px; overflow: hidden; border: 1px solid #e2e8f0; box-shadow: 0 4px 16px rgba(0,0,0,0.06);">
                    <tr>
                        <td style="background: #000734; padding: 22px 28px; border-bottom: 3.5px solid #fc012e;">
                            <table width="100%" cellpadding="0" cellspacing="0" border="0">
                                <tr>
                                    <td>
                                        <div style="font-size: 20px; font-weight: 800; color: #ffffff; letter-spacing: -0.3px;">
                                            Joitex <span style="color: #fc012e;">Fiber</span>
                                        </div>
                                        <div style="font-size: 11px; font-weight: 600; color: #94a3b8; letter-spacing: 1.2px; text-transform: uppercase; margin-top: 2px;">
                                            Operations Platform - Password Vault Security
                                        </div>
                                    </td>
                                    <td align="right">
                                        <span style="display: inline-block; padding: 4px 10px; background: rgba(252, 1, 46, 0.15); border: 1px solid rgba(252, 1, 46, 0.4); border-radius: 6px; font-size: 11px; font-weight: 700; color: #ff6b81; letter-spacing: 0.5px;">
                                            2FA SECURITY
                                        </span>
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>
                    <tr>
                        <td style="padding: 28px 30px;">
                            <h2 style="margin: 0 0 10px 0; font-size: 17px; font-weight: 700; color: #0f172a;">
                                Password Vault Access Verification
                            </h2>
                            <p style="margin: 0 0 20px 0; font-size: 14px; line-height: 1.6; color: #475569;">
                                Hello <strong>{user.name or 'Administrator'}</strong>,<br>
                                A request was made to unlock your administrative password vault to view or modify sensitive credentials. Use the 6-digit verification code below to authorize your session:
                            </p>

                            <div style="text-align: center; margin: 24px 0; padding: 18px 20px; background: #f8fafc; border: 1.5px dashed #cbd5e1; border-radius: 10px;">
                                <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 1.5px; color: #64748b; margin-bottom: 8px;">
                                    One-Time Verification Code
                                </div>
                                <div style="font-family: 'Courier New', Courier, monospace, monospace; font-size: 34px; font-weight: 800; letter-spacing: 8px; color: #000734;">
                                    {otp}
                                </div>
                                <div style="font-size: 12px; font-weight: 600; color: #ef4444; margin-top: 8px;">
                                    Valid for 10 minutes only
                                </div>
                            </div>

                            <div style="background: #f1f5f9; border-radius: 8px; padding: 12px 16px; margin-bottom: 20px; font-size: 12px; color: #64748b; line-height: 1.6;">
                                <div><strong>Request Time:</strong> {request_time_ist}</div>
                                <div><strong>Source IP:</strong> {client_ip}</div>
                                <div><strong>Account:</strong> {user.email}</div>
                            </div>

                            <p style="margin: 0; font-size: 12.5px; line-height: 1.5; color: #94a3b8;">
                                If you did not initiate this request, your account may be compromised. Please sign in immediately to reset your administrative password.
                            </p>
                        </td>
                    </tr>
                    <tr>
                        <td style="background: #f8fafc; padding: 16px 28px; border-top: 1px solid #e2e8f0; font-size: 11.5px; color: #64748b; text-align: center;">
                            Joitex Fiber IVM &bull; Confidential &bull; Automated Security Protocol
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>
</body>
</html>"""

    # Dispatch email to resolved registered email address
    email_sent, email_msg = send_smtp_email(
        to_email=target_email,
        subject=email_subject,
        body_text=email_body_text,
        body_html=email_body_html
    )

    logger.info(f"Vault 2FA OTP dispatched for user {user.id} to registered email {target_email}. Success: {email_sent}, Detail: {email_msg}")

    # Also dispatch via Telegram bot if configured for high-priority security 2FA
    try:
        tg_chat_id = getattr(user, 'telegram_chat_id', None)
        if not tg_chat_id and registered_admin:
            tg_chat_id = getattr(registered_admin, 'telegram_chat_id', None)
        if tg_chat_id:
            tg_text = (
                f"<b>Joitex Fiber IVM - Password Vault 2FA</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Your 6-digit verification code is: <code>{otp}</code>\n\n"
                f"Valid for 10 minutes.\n"
                f"Target: <code>{target_email}</code>\n"
                f"Requested at: {request_time_ist}\n"
                f"Source IP: <code>{client_ip}</code>"
            )
            from app.services_notification import send_telegram_message
            send_telegram_message(tg_chat_id, tg_text)
    except Exception as e:
        logger.warning(f"Vault 2FA Telegram notification skipped: {e}")

    return True, f"Verification code sent to registered email ({masked_target}).", {
        "email_masked": masked_target,
        "target_email": target_email,
        "email_sent": email_sent,
        "expires_in": 600
    }


def verify_vault_otp(user_id: int, otp_input: str) -> tuple[bool, str, dict]:
    """
    Verify the 6-digit OTP code against the SHA-256 database record using constant-time comparison.
    Enforces maximum 5 attempts with 15-minute freeze upon repeated failure.
    Upon verification, issues a 64-character time-bound session token based on user's auto_lock_minutes setting.
    """
    if not otp_input or not str(otp_input).strip():
        return False, "Verification code is required.", {}

    ensure_vault_schema()
    clean_otp = str(otp_input).strip()

    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    now_utc = datetime.utcnow()

    if not record:
        return False, "No active verification code found. Please request a new code.", {}

    # 1. Check account lockout state
    if record.locked_until and record.locked_until > now_utc:
        remaining_mins = max(1, int((record.locked_until - now_utc).total_seconds() / 60))
        return False, f"2FA verification is locked due to too many failed attempts. Try again in {remaining_mins} minutes.", {
            "locked": True,
            "lock_remaining_minutes": remaining_mins
        }

    # 2. Check code presence and expiration
    if not record.otp_code or not record.otp_expires_at:
        return False, "No active verification code found. Please request a new code.", {}

    if record.otp_expires_at < now_utc:
        record.otp_code = None
        record.otp_expires_at = None
        db.session.commit()
        return False, "Verification code has expired. Please request a new code.", {}

    # 3. Constant-time comparison against SHA-256 hash
    input_hash = hashlib.sha256(clean_otp.encode('utf-8')).hexdigest()
    if not hmac.compare_digest(record.otp_code, input_hash):
        record.failed_attempts = (record.failed_attempts or 0) + 1

        if record.failed_attempts >= 5:
            record.locked_until = now_utc + timedelta(minutes=15)
            record.otp_code = None
            record.otp_expires_at = None
            record.updated_at = now_utc
            db.session.commit()
            logger.warning(f"Vault 2FA locked for user {user_id} due to 5 failed attempts.")
            return False, "Too many failed verification attempts. 2FA is locked for 15 minutes.", {
                "locked": True,
                "lock_remaining_minutes": 15
            }
        else:
            remaining = 5 - record.failed_attempts
            record.updated_at = now_utc
            db.session.commit()
            return False, f"Invalid verification code. {remaining} attempt(s) remaining.", {
                "attempts_remaining": remaining
            }

    # Code is valid: Clear OTP & failed attempts counter, and issue session token based on auto_lock_minutes
    auto_lock_mins = int(record.auto_lock_minutes or 15)
    session_token = secrets.token_hex(32)
    session_expires = now_utc + timedelta(minutes=auto_lock_mins)

    record.otp_code = None
    record.otp_expires_at = None
    record.failed_attempts = 0
    record.locked_until = None
    record.session_token = session_token
    record.session_expires_at = session_expires
    record.last_verified_at = now_utc
    record.updated_at = now_utc
    db.session.commit()

    logger.info(f"Vault 2FA successfully verified for user {user_id}. Session valid for {auto_lock_mins} minutes.")

    return True, f"2FA authentication successful. Vault unlocked for {auto_lock_mins} minutes.", {
        "vault_token": session_token,
        "expires_in": auto_lock_mins * 60
    }


def setup_vault_totp(user: User) -> tuple[bool, str, dict]:
    """
    Generate a new random base32 TOTP secret and provisioning QR code.
    Saves secret to record (without enabling it until verification code is confirmed).
    """
    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user.id).first()
    now_utc = datetime.utcnow()
    if not record:
        record = AdminVault2FA(user_id=user.id, created_at=now_utc, updated_at=now_utc)
        db.session.add(record)

    secret = pyotp.random_base32()
    totp = pyotp.TOTP(secret)
    account_name = user.email or f"user_{user.id}@joitex.com"
    provisioning_uri = totp.provisioning_uri(name=account_name, issuer_name="Joitex Fiber IVM")

    # Generate QR Code image data URI
    qr_img = qrcode.make(provisioning_uri)
    buf = io.BytesIO()
    qr_img.save(buf, format='PNG')
    qr_data_uri = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}"

    record.totp_secret = secret
    record.updated_at = now_utc
    db.session.commit()

    return True, "TOTP setup initialized. Scan the QR code or enter the secret key into your authenticator app.", {
        "secret": secret,
        "qr_code": qr_data_uri,
        "provisioning_uri": provisioning_uri
    }


def enable_vault_totp(user_id: int, code_input: str) -> tuple[bool, str]:
    """
    Confirm and activate TOTP using a 6-digit code generated by the authenticator app.
    """
    if not code_input or not str(code_input).strip():
        return False, "6-digit authenticator code is required."

    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    if not record or not record.totp_secret:
        return False, "No pending TOTP configuration found. Please start setup again."

    totp = pyotp.TOTP(record.totp_secret)
    clean_code = str(code_input).strip()
    if not totp.verify(clean_code, valid_window=1):
        return False, "Invalid authenticator code. Check that your device clock is synchronized and try again."

    record.totp_enabled = True
    record.updated_at = datetime.utcnow()
    db.session.commit()

    logger.info(f"TOTP enabled successfully for user {user_id}.")
    return True, "Authenticator app (TOTP) successfully configured and enabled."


def disable_vault_totp(user_id: int) -> tuple[bool, str]:
    """
    Disable TOTP authentication for the user's vault.
    """
    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    if record:
        record.totp_enabled = False
        record.totp_secret = None
        record.updated_at = datetime.utcnow()
        db.session.commit()
    logger.info(f"TOTP disabled for user {user_id}.")
    return True, "Authenticator app (TOTP) disabled successfully."


def verify_vault_totp(user_id: int, code_input: str) -> tuple[bool, str, dict]:
    """
    Verify 6-digit TOTP code from user's authenticator app to unlock vault.
    Enforces failed attempts / lockout and configurable auto-lock duration.
    """
    if not code_input or not str(code_input).strip():
        return False, "Authenticator code is required.", {}

    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    now_utc = datetime.utcnow()

    if not record or not record.totp_enabled or not record.totp_secret:
        return False, "TOTP is not enabled for this account. Please use Email OTP.", {}

    if record.locked_until and record.locked_until > now_utc:
        remaining_mins = max(1, int((record.locked_until - now_utc).total_seconds() / 60))
        return False, f"2FA verification is locked due to too many failed attempts. Try again in {remaining_mins} minutes.", {
            "locked": True,
            "lock_remaining_minutes": remaining_mins
        }

    totp = pyotp.TOTP(record.totp_secret)
    clean_code = str(code_input).strip()
    if not totp.verify(clean_code, valid_window=1):
        record.failed_attempts = (record.failed_attempts or 0) + 1
        if record.failed_attempts >= 5:
            record.locked_until = now_utc + timedelta(minutes=15)
            record.updated_at = now_utc
            db.session.commit()
            logger.warning(f"Vault locked for user {user_id} due to 5 failed TOTP attempts.")
            return False, "Too many failed verification attempts. Vault is locked for 15 minutes.", {
                "locked": True,
                "lock_remaining_minutes": 15
            }
        else:
            remaining = 5 - record.failed_attempts
            record.updated_at = now_utc
            db.session.commit()
            return False, f"Invalid authenticator code. {remaining} attempt(s) remaining.", {
                "attempts_remaining": remaining
            }

    auto_lock_mins = int(record.auto_lock_minutes or 15)
    session_token = secrets.token_hex(32)
    session_expires = now_utc + timedelta(minutes=auto_lock_mins)

    record.failed_attempts = 0
    record.locked_until = None
    record.session_token = session_token
    record.session_expires_at = session_expires
    record.last_verified_at = now_utc
    record.updated_at = now_utc
    db.session.commit()

    logger.info(f"Vault unlocked via TOTP for user {user_id}.")
    return True, f"TOTP verification successful. Vault unlocked for {auto_lock_mins} minutes.", {
        "vault_token": session_token,
        "expires_in": auto_lock_mins * 60
    }


def generate_recovery_codes(user_id: int) -> tuple[bool, str, list[str]]:
    """
    Generate 5 single-use emergency recovery codes (e.g. ABCD-1234).
    Plain codes are returned once to user; SHA-256 hashes are stored in the database.
    """
    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    now_utc = datetime.utcnow()
    if not record:
        record = AdminVault2FA(user_id=user_id, created_at=now_utc, updated_at=now_utc)
        db.session.add(record)

    plain_codes = []
    hashes = []
    for _ in range(5):
        part1 = secrets.token_hex(2).upper()
        part2 = secrets.token_hex(2).upper()
        code = f"{part1}-{part2}"
        plain_codes.append(code)
        normalized = code.replace('-', '').strip().upper()
        h = hashlib.sha256(normalized.encode('utf-8')).hexdigest()
        hashes.append(h)

    record.recovery_codes_hash = json.dumps(hashes)
    record.updated_at = now_utc
    db.session.commit()

    logger.info(f"Generated 5 new emergency recovery codes for user {user_id}.")
    return True, "5 emergency recovery codes generated. Store them in a secure place.", plain_codes


def verify_recovery_code(user_id: int, code_input: str) -> tuple[bool, str, dict]:
    """
    Verify and consume a single-use emergency recovery code to unlock the vault.
    """
    if not code_input or not str(code_input).strip():
        return False, "Emergency recovery code is required.", {}

    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    now_utc = datetime.utcnow()

    if not record or not record.recovery_codes_hash:
        return False, "No emergency recovery codes have been generated for this account.", {}

    if record.locked_until and record.locked_until > now_utc:
        remaining_mins = max(1, int((record.locked_until - now_utc).total_seconds() / 60))
        return False, f"2FA verification is locked due to too many failed attempts. Try again in {remaining_mins} minutes.", {
            "locked": True,
            "lock_remaining_minutes": remaining_mins
        }

    try:
        hashes = json.loads(record.recovery_codes_hash)
        if not isinstance(hashes, list):
            hashes = []
    except Exception:
        hashes = []

    normalized = str(code_input).replace('-', '').strip().upper()
    input_hash = hashlib.sha256(normalized.encode('utf-8')).hexdigest()

    matched_hash = None
    for h in hashes:
        if hmac.compare_digest(h, input_hash):
            matched_hash = h
            break

    if not matched_hash:
        record.failed_attempts = (record.failed_attempts or 0) + 1
        if record.failed_attempts >= 5:
            record.locked_until = now_utc + timedelta(minutes=15)
            record.updated_at = now_utc
            db.session.commit()
            return False, "Too many failed verification attempts. Vault is locked for 15 minutes.", {
                "locked": True,
                "lock_remaining_minutes": 15
            }
        else:
            remaining = 5 - record.failed_attempts
            record.updated_at = now_utc
            db.session.commit()
            return False, f"Invalid emergency recovery code. {remaining} attempt(s) remaining.", {
                "attempts_remaining": remaining
            }

    # Burn code
    hashes.remove(matched_hash)
    record.recovery_codes_hash = json.dumps(hashes)

    auto_lock_mins = int(record.auto_lock_minutes or 15)
    session_token = secrets.token_hex(32)
    session_expires = now_utc + timedelta(minutes=auto_lock_mins)

    record.failed_attempts = 0
    record.locked_until = None
    record.session_token = session_token
    record.session_expires_at = session_expires
    record.last_verified_at = now_utc
    record.updated_at = now_utc
    db.session.commit()

    logger.info(f"Vault unlocked via emergency recovery code for user {user_id}. {len(hashes)} codes remaining.")
    return True, f"Emergency recovery code accepted. Vault unlocked for {auto_lock_mins} minutes.", {
        "vault_token": session_token,
        "expires_in": auto_lock_mins * 60,
        "remaining_recovery_codes": len(hashes)
    }


def set_vault_master_password(user_id: int, new_password: str) -> tuple[bool, str]:
    """Set or update an individual admin's dedicated Vault Master Password."""
    if not new_password or len(str(new_password).strip()) < 8:
        return False, "Vault master password must be at least 8 characters in length."

    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    now_utc = datetime.utcnow()
    if not record:
        record = AdminVault2FA(user_id=user_id, created_at=now_utc, updated_at=now_utc)
        db.session.add(record)

    record.master_password_hash = generate_password_hash(str(new_password).strip())
    record.updated_at = now_utc
    db.session.commit()

    logger.info(f"Vault master password set for user {user_id}.")
    return True, "Vault master password set successfully."


def verify_vault_master_password(user: User, password_input: str) -> tuple[bool, str, dict]:
    """
    Verify vault master password (or user account password if dedicated vault master password not set).
    """
    if not password_input or not str(password_input).strip():
        return False, "Password is required.", {}

    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user.id).first()
    now_utc = datetime.utcnow()

    if record and record.locked_until and record.locked_until > now_utc:
        remaining_mins = max(1, int((record.locked_until - now_utc).total_seconds() / 60))
        return False, f"2FA verification is locked due to too many failed attempts. Try again in {remaining_mins} minutes.", {
            "locked": True,
            "lock_remaining_minutes": remaining_mins
        }

    is_valid = False
    clean_pw = str(password_input).strip()
    if record and record.master_password_hash:
        is_valid = check_password_hash(record.master_password_hash, clean_pw)
    elif hasattr(user, 'check_password'):
        is_valid = user.check_password(clean_pw)

    if not is_valid:
        if record:
            record.failed_attempts = (record.failed_attempts or 0) + 1
            if record.failed_attempts >= 5:
                record.locked_until = now_utc + timedelta(minutes=15)
                record.updated_at = now_utc
                db.session.commit()
                return False, "Too many failed attempts. Vault is locked for 15 minutes.", {
                    "locked": True,
                    "lock_remaining_minutes": 15
                }
            remaining = 5 - record.failed_attempts
            record.updated_at = now_utc
            db.session.commit()
            return False, f"Invalid master password. {remaining} attempt(s) remaining.", {
                "attempts_remaining": remaining
            }
        return False, "Invalid master password.", {}

    if not record:
        record = AdminVault2FA(user_id=user.id, created_at=now_utc, updated_at=now_utc)
        db.session.add(record)

    auto_lock_mins = int(record.auto_lock_minutes or 15)
    session_token = secrets.token_hex(32)
    session_expires = now_utc + timedelta(minutes=auto_lock_mins)

    record.failed_attempts = 0
    record.locked_until = None
    record.session_token = session_token
    record.session_expires_at = session_expires
    record.last_verified_at = now_utc
    record.updated_at = now_utc
    db.session.commit()

    logger.info(f"Vault unlocked via master password for user {user.id}.")
    return True, f"Master password verified. Vault unlocked for {auto_lock_mins} minutes.", {
        "vault_token": session_token,
        "expires_in": auto_lock_mins * 60
    }


def update_vault_settings(user_id: int, auto_lock_minutes: int) -> tuple[bool, str, dict]:
    """Configure auto-lock duration for user's vault (5, 10, 15, or 30 minutes)."""
    if auto_lock_minutes not in [5, 10, 15, 30]:
        return False, "Invalid auto-lock duration. Supported values are 5, 10, 15, or 30 minutes.", {}

    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    now_utc = datetime.utcnow()
    if not record:
        record = AdminVault2FA(user_id=user_id, created_at=now_utc, updated_at=now_utc)
        db.session.add(record)

    record.auto_lock_minutes = int(auto_lock_minutes)
    record.updated_at = now_utc
    db.session.commit()

    logger.info(f"Vault auto-lock set to {auto_lock_minutes} minutes for user {user_id}.")
    return True, f"Vault auto-lock timeout updated to {auto_lock_minutes} minutes.", {
        "auto_lock_minutes": int(auto_lock_minutes)
    }


def detect_credential_anomalies(user_id: int, title: str, username: str, url: str, plaintext_password: str, exclude_id: int = None) -> dict:
    """
    Detect credential anomalies for the user's vault:
    1. Duplicate account: Existing active entry with the same non-empty username and same domain/URL.
    2. Password reuse: Reusing the same plaintext password across other active entries in this vault.
    """
    warnings = {}
    clean_username = (username or '').strip().lower()
    clean_url = (url or '').strip().lower()

    items_query = AdminVaultItem.query.filter_by(user_id=user_id, is_deleted=False)
    if exclude_id:
        items_query = items_query.filter(AdminVaultItem.id != exclude_id)
    active_items = items_query.all()

    # 1. Duplicate Account Detection
    if clean_username and clean_url:
        for item in active_items:
            item_un = (item.username or '').strip().lower()
            item_url = (item.url or '').strip().lower()
            if item_un == clean_username and item_url == clean_url:
                warnings['duplicate_account'] = f"Another credential '{item.title}' already exists for username '{username}' at this URL."
                break

    # 2. Password Reuse Detection
    if plaintext_password:
        reused_titles = []
        for item in active_items:
            if not item.encrypted_password:
                continue
            try:
                decrypted = decrypt_vault_password(item.encrypted_password)
                if decrypted == plaintext_password:
                    reused_titles.append(item.title)
            except Exception:
                pass
        if reused_titles:
            sample_titles = ', '.join(f"'{t}'" for t in reused_titles[:3])
            more_suffix = f" and {len(reused_titles) - 3} more" if len(reused_titles) > 3 else ""
            warnings['password_reused'] = f"This password is reused in {len(reused_titles)} other credential(s): {sample_titles}{more_suffix}. Using unique passwords improves security."

    return warnings


def validate_vault_session(user_id: int, token: str) -> bool:
    """Verify if the provided vault token is currently valid and unexpired for the user."""
    if not token or not str(token).strip():
        return False

    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    if not record or not record.session_token or not record.session_expires_at:
        return False

    now_utc = datetime.utcnow()
    # Check if account is locked
    if record.locked_until and record.locked_until > now_utc:
        return False

    # Constant-time token match
    if hmac.compare_digest(record.session_token, str(token).strip()) and record.session_expires_at > now_utc:
        return True

    return False


def get_vault_session_status(user_id: int, token: str = None) -> dict:
    """Get the current unlock status, remaining time, and security configuration for a user's vault."""
    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    if not record:
        return {
            "is_unlocked": False,
            "is_locked": False,
            "lock_remaining": 0,
            "failed_attempts": 0,
            "expires_in": 0,
            "last_verified_at": None,
            "totp_enabled": False,
            "has_master_password": False,
            "remaining_recovery_codes": 0,
            "auto_lock_minutes": 15
        }

    now_utc = datetime.utcnow()
    is_locked = bool(record.locked_until and record.locked_until > now_utc)
    lock_remaining = int((record.locked_until - now_utc).total_seconds()) if is_locked else 0

    is_valid = bool(
        not is_locked and
        record.session_token and
        record.session_expires_at and
        record.session_expires_at > now_utc and
        (token is None or hmac.compare_digest(record.session_token, str(token).strip()))
    )
    seconds_remaining = int((record.session_expires_at - now_utc).total_seconds()) if is_valid else 0

    rc_count = 0
    if record.recovery_codes_hash:
        try:
            rc_list = json.loads(record.recovery_codes_hash)
            rc_count = len(rc_list) if isinstance(rc_list, list) else 0
        except Exception:
            rc_count = 0

    return {
        "is_unlocked": is_valid,
        "is_locked": is_locked,
        "lock_remaining": max(0, lock_remaining),
        "failed_attempts": int(record.failed_attempts or 0),
        "expires_in": max(0, seconds_remaining),
        "last_verified_at": format_iso_ist(record.last_verified_at) if record.last_verified_at else None,
        "totp_enabled": bool(record.totp_enabled),
        "has_master_password": bool(record.master_password_hash),
        "remaining_recovery_codes": rc_count,
        "auto_lock_minutes": int(record.auto_lock_minutes or 15)
    }


def revoke_vault_session(user_id: int) -> bool:
    """Explicitly lock the vault and invalidate any active 2FA session token."""
    ensure_vault_schema()
    record = AdminVault2FA.query.filter_by(user_id=user_id).first()
    if record:
        record.session_token = None
        record.session_expires_at = None
        record.updated_at = datetime.utcnow()
        db.session.commit()
    logger.info(f"Vault session locked for user {user_id}.")
    return True

