"""
Joitex Fiber IVM - Flask Application Package
=============================================
This file sets up the Flask app, database, and extensions.
All routes (API + frontend pages) are registered here.
"""

import os
import logging
from flask import Flask, send_from_directory, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_socketio import SocketIO
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths to frontend folders (portals/ and assets/ live alongside backend/)
# ---------------------------------------------------------------------------
ROOT_DIR    = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
PORTALS_DIR = os.path.join(ROOT_DIR, 'portals')
ASSETS_DIR  = os.path.join(ROOT_DIR, 'assets')

# Load environment variables
env_path = os.path.join(ROOT_DIR, '.env')
if os.path.exists(env_path):
    load_dotenv(dotenv_path=env_path)
else:
    load_dotenv()

# ---------------------------------------------------------------------------
# Extensions (importable from other modules: `from app import db, limiter, migrate, socketio`)
# ---------------------------------------------------------------------------
_async_mode = os.getenv('SOCKETIO_ASYNC_MODE')
if not _async_mode:
    try:
        import gevent  # noqa: F401
        _async_mode = 'gevent'
    except ImportError:
        _async_mode = 'threading'

db  = SQLAlchemy()
jwt = JWTManager()
limiter = Limiter(key_func=get_remote_address, default_limits=["120 per minute", "2000 per hour"])
migrate = Migrate()
socketio = SocketIO(cors_allowed_origins="*", async_mode=_async_mode)


def create_app(config_override=None):
    """Create and configure the Flask application."""

    app = Flask(__name__, static_folder=None)

    # ── Config ────────────────────────────────────────────────────────────
    from .config import Config
    app.config.from_object(Config)
    if config_override and isinstance(config_override, dict):
        app.config.update(config_override)
    elif config_override and isinstance(config_override, str) and config_override.lower() in ('testing', 'test'):
        app.config['TESTING'] = True
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    if ('PYTEST_CURRENT_TEST' in os.environ or app.config.get('TESTING')) and 'sqlite:///:memory:' not in app.config.get('SQLALCHEMY_DATABASE_URI', ''):
        if not (config_override and isinstance(config_override, dict) and 'SQLALCHEMY_DATABASE_URI' in config_override):
            app.config['TESTING'] = True
            app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['JWT_ACCESS_TOKEN_EXPIRES'] = 86400  # 24 Hours in seconds

    # ── Extensions ────────────────────────────────────────────────────────
    db.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)
    migrate.init_app(app, db)
    allowed_origins = app.config.get('ALLOWED_ORIGINS') or [
        'http://localhost:5000', 'http://127.0.0.1:5000',
        'http://localhost:5002', 'http://127.0.0.1:5002',
        'http://localhost:5003', 'http://127.0.0.1:5003',
        'https://mgmt.joitex.com', 'http://mgmt.joitex.com',
        'https://joitex.com', 'http://joitex.com',
        'https://www.joitex.com', 'http://www.joitex.com'
    ]
    socketio.init_app(app, cors_allowed_origins="*")
    CORS(app, origins=allowed_origins, supports_credentials=True)

    # ── JWT Error Handlers (Return 401 for invalid/expired tokens instead of 422) ──
    @jwt.invalid_token_loader
    def handle_invalid_token(err_msg):
        return jsonify({
            "success": False,
            "error": "Invalid authorization token",
            "message": f"Token verification failed: {err_msg}"
        }), 401

    @jwt.expired_token_loader
    def handle_expired_token(jwt_header, jwt_payload):
        return jsonify({
            "success": False,
            "error": "Token expired",
            "message": "Authorization token has expired. Please log in again."
        }), 401

    @jwt.unauthorized_loader
    def handle_unauthorized(err_msg):
        return jsonify({
            "success": False,
            "error": "Unauthorized",
            "message": f"Missing authorization credentials: {err_msg}"
        }), 401

    @jwt.token_verification_loader
    def verify_token_active_user(_jwt_header, jwt_data):
        identity = jwt_data.get("sub")
        if not identity:
            return False
        try:
            from .models import User
            uid = int(identity) if str(identity).isdigit() else identity
            user = db.session.get(User, uid) if isinstance(uid, int) else User.query.filter_by(email=str(identity)).first()
            if user is not None:
                if getattr(user, 'is_deleted', False) in (True, 1) or getattr(user, 'is_active', True) in (False, 0):
                    return False
            return True
        except Exception:
            return True

    @jwt.token_verification_failed_loader
    def handle_token_verification_failed(_jwt_header, jwt_data):
        return jsonify({
            "success": False,
            "error": "Account deactivated or invalid",
            "message": "The user account associated with this token is deactivated, deleted, or does not exist."
        }), 401

    # ── Sanitize Pseudo-Headers Middleware ────────────────────────────────
    @app.before_request
    def sanitize_authorization_header():
        auth_header = request.headers.get('Authorization', '').strip().lower()
        if auth_header in ('bearer null', 'bearer undefined', 'bearer none', 'bearer [object object]', 'bearer', 'null', 'undefined'):
            request.environ.pop('HTTP_AUTHORIZATION', None)

    # ── HTTP Security Headers Middleware ──────────────────────────────────
    @app.after_request
    def add_security_headers(response):
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Permissions-Policy'] = 'geolocation=(), microphone=(), camera=()'
        return response

    # ── API Error Handlers (Ensure JSON responses for API calls) ─────────
    @app.errorhandler(500)
    @app.errorhandler(Exception)
    def handle_500_error(e):
        from werkzeug.exceptions import HTTPException
        if isinstance(e, HTTPException):
            return e

        logger.error(f"[Server Error] Unhandled exception on {request.method} {request.path}: {e}", exc_info=True)
        if request.path.startswith('/api/'):
            return jsonify({
                "success": False,
                "error": "Internal server error occurred",
                "message": "Internal Server Error. Please check server logs."
            }), 500
        return e

    @app.errorhandler(404)
    def handle_404_error(e):
        if request.path.startswith('/api/'):
            desc = getattr(e, 'description', '') or ''
            is_generic_werkzeug = 'requested URL was not found on the server' in desc
            endpoint = request.endpoint

            if desc and not is_generic_werkzeug:
                return jsonify({
                    "success": False,
                    "error": "Not Found",
                    "message": str(desc)
                }), 404
            elif endpoint and endpoint != 'serve_page':
                return jsonify({
                    "success": False,
                    "error": "Not Found",
                    "message": f"Requested resource not found on {request.method} {request.path}."
                }), 404
            else:
                return jsonify({
                    "success": False,
                    "error": "Endpoint Not Found",
                    "message": f"API route {request.method} {request.path} does not exist."
                }), 404
        return e

    @app.errorhandler(413)
    def handle_413_error(e):
        logger.warning(f"[Perimeter Security] Request payload size exceeded 16MB limit from {get_remote_address()}")
        if request.path.startswith('/api/'):
            return jsonify({
                "success": False,
                "error": "Payload Too Large",
                "message": "Request payload exceeds maximum allowed size (16MB)."
            }), 413
        return jsonify({"error": "Payload Too Large", "message": "Request payload exceeds maximum allowed size (16MB)."}), 413

    @app.errorhandler(429)
    def handle_429_error(e):
        logger.warning(f"[Rate Limit] Limit exceeded on {request.method} {request.path} from {get_remote_address()}")
        if request.path.startswith('/api/'):
            return jsonify({
                "success": False,
                "error": "Too Many Requests",
                "message": "Rate limit exceeded. Please slow down and try again later."
            }), 429
        return jsonify({"error": "Too Many Requests", "message": "Rate limit exceeded. Please slow down and try again later."}), 429

    # ── Frontend Page Routes (single port serves everything) ──────────────
    @app.route('/')
    @limiter.exempt
    def index():
        serve_dir = ROOT_DIR if os.path.exists(os.path.join(ROOT_DIR, 'index.html')) else PORTALS_DIR
        response = send_from_directory(serve_dir, 'index.html')
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

    @app.route('/portals/<path:filename>')
    @limiter.exempt
    def serve_portals(filename):
        response = send_from_directory(PORTALS_DIR, filename)
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

    @app.route('/portal/<token>')
    @limiter.exempt
    def serve_magic_portal(token):
        response = send_from_directory(os.path.join(PORTALS_DIR, 'finance'), 'magic-portal.html')
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

    @app.route('/api/public/portal/<token>', methods=['GET'])
    @limiter.exempt
    def public_magic_portal_get(token):
        from .routes.finance_invoices import get_magic_portal_invoice
        return get_magic_portal_invoice(token)

    @app.route('/api/public/portal/<token>/sign', methods=['POST'])
    @limiter.exempt
    def public_magic_portal_sign(token):
        from .routes.finance_invoices import sign_magic_portal_invoice
        return sign_magic_portal_invoice(token)

    @app.route('/api/public/portal/<token>/pdf', methods=['GET'])
    @limiter.exempt
    def public_magic_portal_pdf(token):
        from .routes.finance_invoices import get_magic_portal_pdf
        return get_magic_portal_pdf(token)

    @app.route('/service-worker.js')
    @limiter.exempt
    def serve_service_worker():
        return send_from_directory(ROOT_DIR, 'service-worker.js', mimetype='application/javascript')

    @app.route('/manifest.json')
    @limiter.exempt
    def serve_manifest():
        return send_from_directory(ROOT_DIR, 'manifest.json', mimetype='application/json')

    @app.route('/favicon_io/<path:filename>')
    @limiter.exempt
    def serve_favicon_io(filename):
        response = send_from_directory(os.path.join(ROOT_DIR, 'favicon_io'), filename)
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

    @app.route('/favicon.ico')
    @limiter.exempt
    def serve_favicon_ico():
        return send_from_directory(os.path.join(ROOT_DIR, 'favicon_io'), 'favicon.ico')

    @app.route('/logo/<path:filename>')
    @limiter.exempt
    def serve_logo(filename):
        response = send_from_directory(os.path.join(ROOT_DIR, 'logo'), filename)
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

    @app.route('/api/system/letterhead-config', methods=['GET'])
    @limiter.exempt
    def get_system_letterhead_config():
        try:
            from app.services_letterhead import get_letterhead_config
            cfg = get_letterhead_config()
            return jsonify({'success': True, 'settings': cfg}), 200
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    @app.route('/assets/<path:filename>')
    @limiter.exempt
    def serve_assets(filename):
        response = send_from_directory(ASSETS_DIR, filename)
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

    @app.route('/<path:filename>')
    @limiter.exempt
    def serve_page(filename):
        if filename.startswith('api/'):
            return jsonify({
                "success": False,
                "error": "Endpoint Not Found",
                "message": f"API route {request.method} /{filename} does not exist."
            }), 404
        full_path = os.path.join(PORTALS_DIR, filename)
        root_path = os.path.join(ROOT_DIR, filename)
        if os.path.isfile(full_path):
            response = send_from_directory(PORTALS_DIR, filename)
        elif os.path.isfile(root_path):
            response = send_from_directory(ROOT_DIR, filename)
        else:
            serve_dir = ROOT_DIR if os.path.exists(os.path.join(ROOT_DIR, 'index.html')) else PORTALS_DIR
            response = send_from_directory(serve_dir, 'index.html')
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

    # ── API Routes ────────────────────────────────────────────────────────
    from .routes.auth       import bp          as auth_bp
    from .routes.admin      import bp          as admin_bp
    from .routes.dashboard  import bp          as dashboard_bp
    from .routes.callcenter import bp          as callcenter_bp
    from .routes.finance    import finance_bp
    from .routes.inventory  import inventory_bp
    from .routes.network    import network_bp
    from .routes.sales      import sales_bp
    from .routes.sales_exec import sales_exec_bp
    from .routes.notifications import notifications_bp

    app.register_blueprint(auth_bp,       url_prefix='/api/auth')
    app.register_blueprint(auth_bp,       url_prefix='/api', name='auth_root')
    app.register_blueprint(admin_bp,      url_prefix='/api/admin')
    app.register_blueprint(dashboard_bp,  url_prefix='/api/dashboard')
    app.register_blueprint(callcenter_bp, url_prefix='/api/callcenter')
    app.register_blueprint(finance_bp,    url_prefix='/api/finance')
    app.register_blueprint(inventory_bp,  url_prefix='/api/inventory')
    app.register_blueprint(inventory_bp,  url_prefix='/api', name='inventory_root')
    app.register_blueprint(network_bp,    url_prefix='/api/network')
    app.register_blueprint(sales_bp,      url_prefix='/api/sales')
    app.register_blueprint(sales_exec_bp, url_prefix='/api/salesexec')
    app.register_blueprint(notifications_bp, url_prefix='/api/notifications')

    @app.route('/api/notifications/webhook/whatsapp', methods=['GET', 'POST'])
    @limiter.exempt
    def root_whatsapp_dlr_webhook():
        from .routes.admin import whatsapp_dlr_webhook
        return whatsapp_dlr_webhook()

    # ── Create DB tables & Seed defaults on startup ───────────────────────
    with app.app_context():
        # Import all domain models to ensure complete registration in metadata
        from . import models
        from . import models_network
        from . import models_finance
        from . import models_inventory
        from . import models_sales
        from . import models_inquiry
        from . import models_job
        from . import models_roster
        try:
            db.create_all()
        except Exception as e_create:
            logger.warning(f"[DB Init] db.create_all encountered notice: {e_create}")
            try:
                db.session.rollback()
            except Exception:
                pass

        from sqlalchemy import inspect, text
        inspector = inspect(db.engine)
        existing_tables = inspector.get_table_names()
        is_postgres = 'postgres' in str(db.engine.url).lower()

        # Comprehensive column schema to ensure present across existing tables
        soft_delete_cols = [
            ('is_deleted', "BOOLEAN DEFAULT FALSE"),
            ('deleted_at', "TIMESTAMP")
        ]

        user_cols = soft_delete_cols + [
            ('totp_secret', "VARCHAR(64)"),
            ('is_totp_enabled', "BOOLEAN DEFAULT FALSE"),
            ('assigned_store_id', "INTEGER")
        ]

        table_columns_schema = {
            'user': user_cols,
            'users': user_cols,
            'roles': soft_delete_cols + [
                ('is_system', "BOOLEAN DEFAULT FALSE"),
                ('color', "VARCHAR(20) DEFAULT '#1976d2'"),
                ('permissions_json', "TEXT"),
                ('description', "VARCHAR(200)")
            ],
            'lead': soft_delete_cols + [
                ('service_type', "VARCHAR(50) DEFAULT 'broadband'"),
                ('city', "VARCHAR(50)"),
                ('pincode', "VARCHAR(10)"),
                ('is_urgent', "BOOLEAN DEFAULT FALSE"),
                ('inquiry_id', "INTEGER"),
                ('inquiry_number', "VARCHAR(30)"),
                ('callback_time', "TIMESTAMP"),
                ('callback_status', "VARCHAR(20)"),
                ('callback_notes', "TEXT"),
                ('cctv_camera_count', "INTEGER"),
                ('cctv_channel_count', "INTEGER"),
                ('cctv_premises_type', "VARCHAR(50)"),
                ('cctv_storage_days', "INTEGER"),
                ('cctv_issue_description', "TEXT"),
                ('cctv_brand', "VARCHAR(100)"),
                ('cctv_amc_status', "VARCHAR(50)")
            ],
            'leads': soft_delete_cols + [
                ('service_type', "VARCHAR(50) DEFAULT 'broadband'"),
                ('city', "VARCHAR(50)"),
                ('pincode', "VARCHAR(10)"),
                ('is_urgent', "BOOLEAN DEFAULT FALSE"),
                ('inquiry_id', "INTEGER"),
                ('inquiry_number', "VARCHAR(30)"),
                ('callback_time', "TIMESTAMP"),
                ('callback_status', "VARCHAR(20)"),
                ('callback_notes', "TEXT"),
                ('cctv_camera_count', "INTEGER"),
                ('cctv_channel_count', "INTEGER"),
                ('cctv_premises_type', "VARCHAR(50)"),
                ('cctv_storage_days', "INTEGER"),
                ('cctv_issue_description', "TEXT"),
                ('cctv_brand', "VARCHAR(100)"),
                ('cctv_amc_status', "VARCHAR(50)")
            ],
            'inquiry_callbacks': [
                ('lead_id', "INTEGER"),
                ('lead_number', "VARCHAR(30)"),
                ('module', "VARCHAR(20) DEFAULT 'callcenter'")
            ],
            'inquiry': [
                ('plan_details', "VARCHAR(150)"),
                ('lead_id', "INTEGER"),
                ('lead_number', "VARCHAR(30)"),
                ('callback_time', "TIMESTAMP"),
                ('callback_status', "VARCHAR(20)"),
                ('callback_notes', "TEXT")
            ],
            'inquiries': [
                ('plan_details', "VARCHAR(150)"),
                ('lead_id', "INTEGER"),
                ('lead_number', "VARCHAR(30)"),
                ('callback_time', "TIMESTAMP"),
                ('callback_status', "VARCHAR(20)"),
                ('callback_notes', "TEXT")
            ],
            'broadband_plans': [
                ('plan_type', "VARCHAR(20) DEFAULT 'home'")
            ],
            'customer': soft_delete_cols,
            'customers': soft_delete_cols,
            'olt': soft_delete_cols,
            'product': soft_delete_cols,
            'system_settings': soft_delete_cols,
            'operators': soft_delete_cols + [
                ('monthly_amount', "FLOAT DEFAULT 0.0"),
                ('bandwidth_speed', "VARCHAR(100) DEFAULT '1 Gbps CIR'"),
                ('due_day', "INTEGER DEFAULT 10")
            ],
            'operator_remittances': soft_delete_cols,
            'operator_follow_ups': soft_delete_cols,
            'company_customers': soft_delete_cols + [
                ('area', "VARCHAR(100)"),
                ('connection_type', "VARCHAR(50) DEFAULT 'Fiber FTTH'"),
                ('static_ip', "VARCHAR(50)"),
                ('ccr_name', "VARCHAR(100)"),
                ('notes', "TEXT")
            ],
            'company_customer_payments': soft_delete_cols + [
                ('receipt_number', "VARCHAR(50)"),
                ('customer_id', "INTEGER"),
                ('settlement_month', "VARCHAR(20)"),
                ('amount', "FLOAT DEFAULT 0.0"),
                ('payment_mode', "VARCHAR(30) DEFAULT 'upi'"),
                ('payment_date', "DATE"),
                ('reference_number', "VARCHAR(100)"),
                ('validity_days', "INTEGER DEFAULT 30"),
                ('extended_expiry', "DATE"),
                ('received_by', "VARCHAR(100) DEFAULT 'Accounts Department'"),
                ('status', "VARCHAR(20) DEFAULT 'received'"),
                ('notes', "TEXT")
            ],
            'company_customer_follow_ups': soft_delete_cols,
            'network_devices': soft_delete_cols + [
                ('vendor', "VARCHAR(50) DEFAULT 'SyROtech'"),
                ('model', "VARCHAR(50) DEFAULT 'SyROtech GPON/EPON'"),
                ('serial_number', "VARCHAR(100)"),
                ('site', "VARCHAR(100)"),
                ('description', "TEXT"),
                ('management_port', "INTEGER DEFAULT NULL"),
                ('ssh_port', "INTEGER DEFAULT 22"),
                ('telnet_port', "INTEGER DEFAULT 23"),
                ('ssh_username', "VARCHAR(100) DEFAULT 'admin'"),
                ('ssh_password', "VARCHAR(500)"),
                ('ssh_enable_password', "VARCHAR(500)"),
                ('write_privilege_enabled', "BOOLEAN DEFAULT FALSE"),
                ('snmp_version', "VARCHAR(10) DEFAULT 'v2c'"),
                ('snmp_community', "VARCHAR(500) DEFAULT 'public'"),
                ('snmp_port', "INTEGER DEFAULT 161"),
                ('is_monitored', "BOOLEAN DEFAULT TRUE"),
                ('monitoring_interval', "INTEGER DEFAULT 60"),
                ('ping_interval', "INTEGER DEFAULT 15"),
                ('snmp_health_interval', "INTEGER DEFAULT 15"),
                ('health_interval', "INTEGER DEFAULT 15"),
                ('telemetry_interval', "INTEGER DEFAULT 30"),
                ('interface_interval', "INTEGER DEFAULT 60"),
                ('onu_status_interval', "INTEGER DEFAULT 60"),
                ('pon_interval', "INTEGER DEFAULT 60"),
                ('pon_traffic_interval', "INTEGER DEFAULT 60"),
                ('optical_interval', "INTEGER DEFAULT 120"),
                ('discovery_interval', "INTEGER DEFAULT 1800"),
                ('next_ping_poll', "TIMESTAMP"),
                ('next_snmp_health_poll', "TIMESTAMP"),
                ('next_health_poll', "TIMESTAMP"),
                ('next_telemetry_poll', "TIMESTAMP"),
                ('next_interface_poll', "TIMESTAMP"),
                ('next_onu_status_poll', "TIMESTAMP"),
                ('next_onu_poll', "TIMESTAMP"),
                ('next_pon_poll', "TIMESTAMP"),
                ('next_pon_traffic_poll', "TIMESTAMP"),
                ('next_optical_poll', "TIMESTAMP"),
                ('next_discovery_poll', "TIMESTAMP"),
                ('last_ping_poll', "TIMESTAMP"),
                ('last_snmp_health_poll', "TIMESTAMP"),
                ('last_health_poll', "TIMESTAMP"),
                ('last_telemetry_poll', "TIMESTAMP"),
                ('last_interface_poll', "TIMESTAMP"),
                ('last_onu_status_poll', "TIMESTAMP"),
                ('last_onu_poll', "TIMESTAMP"),
                ('last_pon_poll', "TIMESTAMP"),
                ('last_pon_traffic_poll', "TIMESTAMP"),
                ('last_optical_poll', "TIMESTAMP"),
                ('last_discovery_poll', "TIMESTAMP"),
                ('monitoring_state', "TEXT DEFAULT '{}'"),
                ('maintenance_mode', "BOOLEAN DEFAULT FALSE"),
                ('maintenance_reason', "VARCHAR(255)"),
                ('maintenance_started_at', "TIMESTAMP"),
                ('maintenance_expected_end', "TIMESTAMP"),
                ('tags', "VARCHAR(255) DEFAULT ''"),
                ('notes', "TEXT"),
                ('consecutive_failures', "INTEGER DEFAULT 0"),
                ('consecutive_successes', "INTEGER DEFAULT 0"),
                ('uptime_days', "INTEGER DEFAULT 0"),
                ('uptime_seconds', "INTEGER DEFAULT 0"),
                ('last_polled_at', "TIMESTAMP"),
                ('last_online_at', "TIMESTAMP"),
                ('last_offline_at', "TIMESTAMP"),
                ('last_response_time_ms', "FLOAT DEFAULT 0.0"),
                ('last_packet_loss', "FLOAT DEFAULT 0.0"),
                ('cpu_usage', "FLOAT DEFAULT 0.0"),
                ('memory_usage', "FLOAT DEFAULT 0.0"),
                ('temperature', "FLOAT DEFAULT 0.0"),
                ('total_pon_ports', "INTEGER DEFAULT 0"),
                ('total_onus', "INTEGER DEFAULT 0"),
                ('online_onus', "INTEGER DEFAULT 0"),
                ('offline_onus', "INTEGER DEFAULT 0"),
                ('active_alarms_count', "INTEGER DEFAULT 0"),
                ('capabilities_json', "TEXT DEFAULT '{}'"),
                ('last_discovery_at', "TIMESTAMP"),
                ('last_success_at', "TIMESTAMP"),
                ('poll_status', "VARCHAR(30) DEFAULT 'SUCCESS'"),
                ('last_poll_status_message', "VARCHAR(255)"),
                ('device_type', "VARCHAR(50) DEFAULT 'olt'"),
                ('role', "VARCHAR(100)"),
                ('total_ports', "INTEGER DEFAULT 24"),
                ('os_platform', "VARCHAR(100)"),
                ('cpu_specs', "VARCHAR(100)"),
                ('ram_specs', "VARCHAR(100)"),
                ('disk_specs', "VARCHAR(100)"),
                ('latitude', "FLOAT"),
                ('longitude', "FLOAT")
            ],
            'leased_lines': soft_delete_cols + [
                ('circuit_id', "VARCHAR(100)"),
                ('provider', "VARCHAR(100) DEFAULT 'Tata Teleservices'"),
                ('customer_name', "VARCHAR(150)"),
                ('bandwidth_mbps', "INTEGER DEFAULT 100"),
                ('endpoint_device_id', "INTEGER"),
                ('endpoint_a', "VARCHAR(150)"),
                ('endpoint_b', "VARCHAR(150)"),
                ('ip_address', "VARCHAR(50)"),
                ('port_name', "VARCHAR(100) DEFAULT 'sfp-sfpplus1'"),
                ('monitoring_enabled', "BOOLEAN DEFAULT TRUE"),
                ('icmp_enabled', "BOOLEAN DEFAULT TRUE"),
                ('snmp_enabled', "BOOLEAN DEFAULT FALSE"),
                ('snmp_version', "VARCHAR(10) DEFAULT 'v2c'"),
                ('snmp_community', "VARCHAR(500) DEFAULT 'public'"),
                ('snmp_port', "INTEGER DEFAULT 161"),
                ('health_interval', "INTEGER DEFAULT 15"),
                ('interface_interval', "INTEGER DEFAULT 60"),
                ('next_health_poll', "TIMESTAMP"),
                ('next_interface_poll', "TIMESTAMP"),
                ('status', "VARCHAR(30) DEFAULT 'ONLINE'"),
                ('consecutive_failures', "INTEGER DEFAULT 0"),
                ('consecutive_successes', "INTEGER DEFAULT 0"),
                ('latency_ms', "FLOAT DEFAULT 0.0"),
                ('packet_loss', "FLOAT DEFAULT 0.0"),
                ('last_polled_at', "TIMESTAMP"),
                ('last_success_at', "TIMESTAMP"),
                ('last_failure_at', "TIMESTAMP"),
                ('interface_status', "VARCHAR(20) DEFAULT 'up'"),
                ('rx_rate_mbps', "FLOAT DEFAULT 0.0"),
                ('tx_rate_mbps', "FLOAT DEFAULT 0.0"),
                ('notes', "TEXT")
            ],
            'device_interface_states': soft_delete_cols + [
                ('device_id', "INTEGER NOT NULL"),
                ('if_index', "INTEGER NOT NULL"),
                ('name', "VARCHAR(100) NOT NULL"),
                ('alias', "VARCHAR(150)"),
                ('mac_address', "VARCHAR(50)"),
                ('speed_mbps', "INTEGER DEFAULT 1000"),
                ('admin_status', "VARCHAR(20) DEFAULT 'up'"),
                ('oper_status', "VARCHAR(20) DEFAULT 'up'"),
                ('in_octets', "BIGINT DEFAULT 0"),
                ('out_octets', "BIGINT DEFAULT 0"),
                ('rx_rate_mbps', "FLOAT DEFAULT 0.0"),
                ('tx_rate_mbps', "FLOAT DEFAULT 0.0"),
                ('in_errors', "INTEGER DEFAULT 0"),
                ('out_errors', "INTEGER DEFAULT 0"),
                ('in_discards', "INTEGER DEFAULT 0"),
                ('out_discards', "INTEGER DEFAULT 0"),
                ('updated_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            ],
            'olt_onus': soft_delete_cols + [
                ('onu_index', "INTEGER DEFAULT 1"),
                ('vendor_id', "VARCHAR(50)"),
                ('customer_name', "VARCHAR(100)"),
                ('customer_id', "VARCHAR(50)"),
                ('plan_name', "VARCHAR(100)"),
                ('service_id', "VARCHAR(100)"),
                ('address', "VARCHAR(255)"),
                ('status', "VARCHAR(30) DEFAULT 'ONLINE'"),
                ('vendor_raw_status', "VARCHAR(50)"),
                ('offline_reason', "VARCHAR(100)"),
                ('last_down_reason', "VARCHAR(100)"),
                ('reason_source', "VARCHAR(50) DEFAULT 'poll'"),
                ('registration_failure_count', "INTEGER DEFAULT 0"),
                ('rx_power_dbm', "FLOAT"),
                ('tx_power_dbm', "FLOAT"),
                ('olt_rx_power_dbm', "FLOAT"),
                ('rx_power_baseline_dbm', "FLOAT"),
                ('rx_power_delta_db', "FLOAT"),
                ('rx_power_trend', "VARCHAR(30) DEFAULT 'STABLE'"),
                ('last_optical_sample_at', "TIMESTAMP"),
                ('temperature', "FLOAT"),
                ('voltage', "FLOAT"),
                ('bias_current', "FLOAT"),
                ('distance_m', "INTEGER"),
                ('firmware_version', "VARCHAR(100)"),
                ('hardware_version', "VARCHAR(100)"),
                ('model', "VARCHAR(100)"),
                ('mac_address', "VARCHAR(50)"),
                ('vlan_id', "INTEGER DEFAULT 100"),
                ('service_profile_id', "VARCHAR(100)"),
                ('management_capability_json', "TEXT DEFAULT '[\"reboot\", \"optical\", \"status\"]'"),
                ('rx_bytes', "BIGINT DEFAULT 0"),
                ('tx_bytes', "BIGINT DEFAULT 0"),
                ('rx_rate_mbps', "FLOAT DEFAULT 0.0"),
                ('tx_rate_mbps', "FLOAT DEFAULT 0.0"),
                ('uptime_seconds', "INTEGER DEFAULT 0"),
                ('last_seen_at', "TIMESTAMP"),
                ('last_online_at', "TIMESTAMP"),
                ('last_offline_at', "TIMESTAMP"),
                ('last_status_change_at', "TIMESTAMP"),
                ('last_reboot_at', "TIMESTAMP"),
                ('reboot_count', "INTEGER DEFAULT 0"),
                ('downtime_seconds', "INTEGER DEFAULT 0"),
                ('outages_count', "INTEGER DEFAULT 0"),
                ('longest_outage_minutes', "INTEGER DEFAULT 0"),
                ('repeat_failures_count', "INTEGER DEFAULT 0"),
                ('customer_impact_minutes', "INTEGER DEFAULT 0"),
                ('mttr_minutes', "FLOAT DEFAULT 0.0"),
                ('mtbf_hours', "FLOAT DEFAULT 0.0"),
                ('availability_pct', "FLOAT DEFAULT 100.0"),
                ('availability_coverage_pct', "FLOAT DEFAULT 100.0"),
                ('lifecycle_status', "VARCHAR(30) DEFAULT 'ACTIVE'"),
                ('poll_status', "VARCHAR(30) DEFAULT 'SUCCESS'"),
                ('router_status', "VARCHAR(30) DEFAULT 'UNKNOWN'"),
                ('router_ip', "VARCHAR(50)"),
                ('router_mac', "VARCHAR(50)"),
                ('ont_lan_status', "VARCHAR(20) DEFAULT 'unknown'"),
                ('service_status', "VARCHAR(30) DEFAULT 'ONLINE'"),
                ('last_success_at', "TIMESTAMP"),
                ('latitude', "FLOAT"),
                ('longitude', "FLOAT"),
                ('created_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"),
                ('updated_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            ],
            'olt_pon_ports': soft_delete_cols + [
                ('slot_id', "INTEGER DEFAULT 0"),
                ('port_id', "INTEGER DEFAULT 0"),
                ('admin_status', "VARCHAR(20) DEFAULT 'up'"),
                ('oper_status', "VARCHAR(20) DEFAULT 'up'"),
                ('capacity', "INTEGER DEFAULT 128"),
                ('registered_onus', "INTEGER DEFAULT 0"),
                ('online_onus', "INTEGER DEFAULT 0"),
                ('offline_onus', "INTEGER DEFAULT 0"),
                ('los_count', "INTEGER DEFAULT 0"),
                ('poll_status', "VARCHAR(30) DEFAULT 'SUCCESS'"),
                ('tx_power_dbm', "FLOAT"),
                ('rx_power_dbm', "FLOAT"),
                ('avg_rx_power_dbm', "FLOAT"),
                ('lowest_rx_power_dbm', "FLOAT"),
                ('fec_corrected_blocks', "BIGINT DEFAULT 0"),
                ('fec_uncorrectable_blocks', "BIGINT DEFAULT 0"),
                ('ber_rate', "FLOAT"),
                ('registration_churn_count', "INTEGER DEFAULT 0"),
                ('updated_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            ],
            'onu_optical_metrics': [
                ('rx_power_delta_db', "FLOAT"),
                ('source', "VARCHAR(50) DEFAULT 'snmp_poll'"),
                ('quality', "VARCHAR(20) DEFAULT 'GOOD'"),
                ('sample_timestamp', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            ],
            'olt_pon_mac_entries': [
                ('pon_port_id', "INTEGER"),
                ('onu_id', "INTEGER"),
                ('vlan_id', "INTEGER DEFAULT 1"),
                ('mac_address', "VARCHAR(50)"),
                ('mac_type', "VARCHAR(20) DEFAULT 'Dynamic'"),
                ('pon_id', "INTEGER DEFAULT 1"),
                ('onu_index', "INTEGER DEFAULT 1"),
                ('interface_index', "INTEGER"),
                ('status', "VARCHAR(20) DEFAULT 'ACTIVE'"),
                ('gemport_index', "INTEGER DEFAULT 1"),
                ('gemport_id', "INTEGER"),
                ('first_seen_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"),
                ('last_seen_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"),
                ('last_seen', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            ],
            'ip_allocations': soft_delete_cols + [
                ('nas_address', "VARCHAR(100)"),
                ('ccr_name', "VARCHAR(100)"),
                ('description', "TEXT"),
                ('sub_pool_id', "INTEGER"),
                ('assigned_to', "VARCHAR(200)"),
                ('device_type', "VARCHAR(50)"),
                ('amount', "FLOAT DEFAULT 0.0"),
                ('expiry_date', "TIMESTAMP")
            ],
            'device_metric_history': [
                ('device_id', "INTEGER NOT NULL"),
                ('metric_type', "VARCHAR(50) NOT NULL"),
                ('value', "FLOAT NOT NULL"),
                ('created_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            ],
            'interface_metric_history': [
                ('device_id', "INTEGER NOT NULL"),
                ('if_index', "INTEGER NOT NULL"),
                ('rx_rate_mbps', "FLOAT DEFAULT 0.0"),
                ('tx_rate_mbps', "FLOAT DEFAULT 0.0"),
                ('in_errors', "INTEGER DEFAULT 0"),
                ('out_errors', "INTEGER DEFAULT 0"),
                ('created_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            ],
            'categories': [
                ('category_type', "VARCHAR(50) DEFAULT 'consumable'")
            ],
            'stores': [
                ('store_type', "VARCHAR(50) DEFAULT 'Main Warehouse'"),
                ('parent_id', "INTEGER")
            ],
            'materials': soft_delete_cols + [
                ('daily_demand', "FLOAT DEFAULT 5.0"),
                ('lead_time_days', "INTEGER DEFAULT 7"),
                ('safety_stock', "INTEGER DEFAULT 15"),
                ('min_stock_alert', "INTEGER DEFAULT 10"),
                ('unit_price', "FLOAT DEFAULT 0.0"),
                ('category_name', "VARCHAR(50)"),
                ('material_type', "VARCHAR(20) DEFAULT 'consumable'"),
                ('unit', "VARCHAR(20) DEFAULT 'pcs'"),
                ('status', "VARCHAR(20) DEFAULT 'active'"),
                ('description', "TEXT")
            ],
            'material_returns': soft_delete_cols + [
                ('return_number', "VARCHAR(50)"),
                ('engineer_id', "INTEGER"),
                ('engineer_name', "VARCHAR(100)"),
                ('store_id', "INTEGER"),
                ('material_id', "INTEGER"),
                ('serial_number', "VARCHAR(100)"),
                ('quantity', "INTEGER DEFAULT 1"),
                ('condition', "VARCHAR(20) DEFAULT 'GOOD'"),
                ('action_taken', "VARCHAR(100)"),
                ('target_type', "VARCHAR(30) DEFAULT 'COMPANY_CUSTOMER'"),
                ('reseller_id', "INTEGER"),
                ('reseller_name', "VARCHAR(150)"),
                ('reseller_customer_name', "VARCHAR(150)"),
                ('status', "VARCHAR(30) DEFAULT 'COMPLETED'"),
                ('reason', "TEXT"),
                ('created_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            ],
            'material_serials': [
                ('target_type', "VARCHAR(30) DEFAULT 'CUSTOMER'"),
                ('reseller_id', "INTEGER"),
                ('reseller_name', "VARCHAR(150)"),
                ('reseller_customer_name', "VARCHAR(150)"),
                ('unit_cost', "FLOAT DEFAULT 0.0"),
                ('notes', "TEXT"),
                ('warranty_months', "INTEGER DEFAULT 0"),
                ('warranty_start_date', "DATE"),
                ('warranty_expiry_date', "DATE"),
                ('warranty_notes', "VARCHAR(255)"),
                ('vendor_id', "INTEGER"),
                ('vendor_warranty_terms', "VARCHAR(255)"),
                ('grn_id', "INTEGER")
            ],
            'vendors': [
                ('contact_person', "VARCHAR(100)"),
                ('phone', "VARCHAR(20)"),
                ('email', "VARCHAR(100)"),
                ('payment_terms', "VARCHAR(50)"),
                ('address', "TEXT"),
                ('gst_number', "VARCHAR(50)"),
                ('pan_number', "VARCHAR(50)"),
                ('default_warranty_terms', "VARCHAR(255)"),
                ('bank_name', "VARCHAR(100) DEFAULT 'HDFC Bank'"),
                ('bank_account', "VARCHAR(50) DEFAULT '50200018920194'"),
                ('bank_ifsc', "VARCHAR(20) DEFAULT 'HDFC0000102'"),
                ('monthly_cost', "FLOAT DEFAULT 0.0"),
                ('status', "VARCHAR(20) DEFAULT 'active'")
            ],
            'inventory_vendors': [
                ('contact_person', "VARCHAR(100)"),
                ('phone', "VARCHAR(20)"),
                ('email', "VARCHAR(100)"),
                ('address', "TEXT"),
                ('gst_number', "VARCHAR(50)"),
                ('default_warranty_terms', "VARCHAR(255)"),
                ('notes', "TEXT"),
                ('status', "VARCHAR(20) DEFAULT 'active'")
            ],
            'licenses': [
                ('annual_cost', "FLOAT DEFAULT 0.0"),
                ('notes', "TEXT"),
                ('status', "VARCHAR(20) DEFAULT 'active'")
            ],
            'invoices': soft_delete_cols + [
                ('magic_token', "VARCHAR(64)"),
                ('user_id', "VARCHAR(36)"),
                ('client_id', "VARCHAR(36)"),
                ('project_id', "VARCHAR(36)"),
                ('document_type', "VARCHAR(30) DEFAULT 'invoice'"),
                ('invoice_number', "VARCHAR(50)"),
                ('issue_date', "DATE"),
                ('due_date', "DATE"),
                ('status', "VARCHAR(30) DEFAULT 'draft'"),
                ('currency', "VARCHAR(10) DEFAULT 'INR'"),
                ('subtotal', "NUMERIC(12, 2) DEFAULT 0.00"),
                ('tax_rate', "NUMERIC(5, 2) DEFAULT 0.00"),
                ('tax_amount', "NUMERIC(12, 2) DEFAULT 0.00"),
                ('discount_rate', "NUMERIC(5, 2) DEFAULT 0.00"),
                ('discount_amount', "NUMERIC(12, 2) DEFAULT 0.00"),
                ('total', "NUMERIC(12, 2) DEFAULT 0.00"),
                ('paid_amount', "NUMERIC(12, 2) DEFAULT 0.00"),
                ('tds_rate', "NUMERIC(5, 2) DEFAULT 0.00"),
                ('tds_amount', "NUMERIC(12, 2) DEFAULT 0.00"),
                ('net_receivable', "NUMERIC(12, 2) DEFAULT 0.00"),
                ('tds_section', "VARCHAR(30)"),
                ('form_26as_status', "VARCHAR(30) DEFAULT 'pending'"),
                ('is_export_under_lut', "BOOLEAN DEFAULT FALSE"),
                ('lut_number', "VARCHAR(64)"),
                ('firc_number', "VARCHAR(64)"),
                ('original_invoice_id', "VARCHAR(36)"),
                ('original_invoice_number', "VARCHAR(50)"),
                ('reason_for_credit', "VARCHAR(255)"),
                ('valid_until', "DATE"),
                ('timeline_estimate', "VARCHAR(100)"),
                ('payment_schedule', "VARCHAR(255)"),
                ('payment_method', "VARCHAR(50)"),
                ('transaction_id', "VARCHAR(100)"),
                ('payment_terms', "VARCHAR(100) DEFAULT 'Net 30'"),
                ('notes', "TEXT"),
                ('last_whatsapp_reminder_at', "TIMESTAMP"),
                ('whatsapp_reminders_count', "INTEGER DEFAULT 0"),
                ('is_recurring', "BOOLEAN DEFAULT FALSE"),
                ('recurrence_pattern', "VARCHAR(50)"),
                ('client_name', "VARCHAR(150)"),
                ('client_email', "VARCHAR(120)"),
                ('client_phone', "VARCHAR(50)"),
                ('client_address', "TEXT"),
                ('client_gstin', "VARCHAR(20)"),
                ('client_state_code', "VARCHAR(10)"),
                ('seller_name', "VARCHAR(150)"),
                ('seller_address', "TEXT"),
                ('seller_gstin', "VARCHAR(20)"),
                ('seller_pan', "VARCHAR(20)"),
                ('seller_cin', "VARCHAR(30)"),
                ('seller_phone', "VARCHAR(50)"),
                ('seller_email', "VARCHAR(120)"),
                ('seller_website', "VARCHAR(120)"),
                ('footer_tagline', "VARCHAR(200)"),
                ('bank_name', "VARCHAR(100)"),
                ('bank_account_no', "VARCHAR(50)"),
                ('bank_ifsc', "VARCHAR(30)"),
                ('bank_swift', "VARCHAR(30)"),
                ('bank_account_type', "VARCHAR(50)"),
                ('upi_id', "VARCHAR(100)"),
                ('accent_color', "VARCHAR(20) DEFAULT '#4f46e5'"),
                ('font_family', "VARCHAR(50) DEFAULT 'Plus Jakarta Sans'"),
                ('template_name', "VARCHAR(50) DEFAULT 'Modern Studio'"),
                ('signature_data', "TEXT"),
                ('signature_signer_name', "VARCHAR(100)"),
                ('signature_signer_company', "VARCHAR(150)"),
                ('signature_signer_title', "VARCHAR(100)"),
                ('signature_signer_email', "VARCHAR(100)"),
                ('signature_ip', "VARCHAR(50)"),
                ('signature_certificate_id', "VARCHAR(100)"),
                ('signed_at', "TIMESTAMP"),
                ('company_preset_id', "VARCHAR(64) DEFAULT 'preset_default_joitex'"),
                ('seller_brand_name', "VARCHAR(128)"),
                ('seller_tagline', "VARCHAR(255)"),
                ('seller_logo_url', "VARCHAR(512)"),
                ('seller_watermark_url', "VARCHAR(512)"),
                ('watermark_enabled', "BOOLEAN DEFAULT TRUE"),
                ('watermark_opacity', "FLOAT DEFAULT 0.04"),
                ('updated_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            ],
            'payroll_staff': soft_delete_cols + [
                ('name', "VARCHAR(150) NOT NULL"),
                ('designation', "VARCHAR(100) DEFAULT 'Staff Member'"),
                ('department', "VARCHAR(100) DEFAULT 'Operations'"),
                ('phone', "VARCHAR(20)"),
                ('email', "VARCHAR(120)"),
                ('joining_date', "DATE"),
                ('actual_salary', "FLOAT DEFAULT 0.0"),
                ('ot_rate_per_hour', "FLOAT DEFAULT 100.0"),
                ('bank_name', "VARCHAR(100)"),
                ('account_number', "VARCHAR(50)"),
                ('ifsc_code', "VARCHAR(20)"),
                ('account_holder_name', "VARCHAR(150)"),
                ('user_id', "INTEGER"),
                ('engineer_id', "INTEGER"),
                ('is_active', "BOOLEAN DEFAULT TRUE"),
            ],
            'monthly_payroll_records': soft_delete_cols + [
                ('month', "VARCHAR(20) NOT NULL"),
                ('staff_id', "INTEGER NOT NULL"),
                ('staff_name', "VARCHAR(150) NOT NULL"),
                ('designation', "VARCHAR(100)"),
                ('department', "VARCHAR(100)"),
                ('joining_date', "DATE"),
                ('actual_salary', "FLOAT DEFAULT 0.0"),
                ('total_days', "INTEGER DEFAULT 30"),
                ('present_days', "FLOAT DEFAULT 30.0"),
                ('paid_leaves', "FLOAT DEFAULT 0.0"),
                ('unpaid_leaves', "FLOAT DEFAULT 0.0"),
                ('payable_days', "FLOAT DEFAULT 30.0"),
                ('earned_basic', "FLOAT DEFAULT 0.0"),
                ('ot_hours', "FLOAT DEFAULT 0.0"),
                ('ot_rate', "FLOAT DEFAULT 100.0"),
                ('ot_amount', "FLOAT DEFAULT 0.0"),
                ('ot_notes', "VARCHAR(255)"),
                ('lead_commission', "FLOAT DEFAULT 0.0"),
                ('commission_details_json', "TEXT DEFAULT '[]'"),
                ('other_allowances', "FLOAT DEFAULT 0.0"),
                ('deductions', "FLOAT DEFAULT 0.0"),
                ('final_salary', "FLOAT DEFAULT 0.0"),
                ('bank_name', "VARCHAR(100)"),
                ('account_number', "VARCHAR(50)"),
                ('ifsc_code', "VARCHAR(20)"),
                ('payment_status', "VARCHAR(20) DEFAULT 'PENDING'"),
                ('paid_amount', "FLOAT DEFAULT 0.0"),
                ('payment_mode', "VARCHAR(50) DEFAULT 'BANK_TRANSFER'"),
                ('payment_date', "DATE"),
                ('reference_no', "VARCHAR(100)"),
                ('payment_history_json', "TEXT DEFAULT '[]'"),
                ('voucher_no', "VARCHAR(50)"),
                ('notes', "TEXT"),
            ],
            'company_expenses': soft_delete_cols + [
                ('voucher_no', "VARCHAR(50)"),
                ('category', "VARCHAR(50)"),
                ('title', "VARCHAR(255)"),
                ('expense_month', "VARCHAR(10)"),
                ('expense_date', "DATE"),
                ('amount', "FLOAT DEFAULT 0.0"),
                ('payment_status', "VARCHAR(30) DEFAULT 'PAID'"),
                ('payment_mode', "VARCHAR(50) DEFAULT 'BANK_TRANSFER'"),
                ('payment_date', "DATE"),
                ('reference_no', "VARCHAR(100)"),
                ('paid_to', "VARCHAR(150)"),
                ('beneficiary_type', "VARCHAR(50) DEFAULT 'EMPLOYEE'"),
                ('employee_id', "INTEGER"),
                ('employee_name', "VARCHAR(150)"),
                ('employee_phone', "VARCHAR(20)"),
                ('sim_number', "VARCHAR(20)"),
                ('sim_operator', "VARCHAR(50)"),
                ('department', "VARCHAR(100)"),
                ('office_location', "VARCHAR(150)"),
                ('is_recurring', "BOOLEAN DEFAULT FALSE"),
                ('gst_rate', "FLOAT DEFAULT 0.0"),
                ('gst_amount', "FLOAT DEFAULT 0.0"),
                ('gst_number', "VARCHAR(30)"),
                ('base_amount', "FLOAT"),
                ('notes', "TEXT"),
                ('receipt_url', "VARCHAR(255)"),
                ('recorded_by', "VARCHAR(100) DEFAULT 'Finance Officer'"),
                ('paid_amount', "FLOAT DEFAULT 0.0"),
                ('payment_history_json', "TEXT DEFAULT '[]'"),
                ('sub_entries_json', "TEXT DEFAULT '[]'"),
            ],
            'operators': soft_delete_cols + [
                ('monthly_amount', "FLOAT DEFAULT 0.0"),
                ('bandwidth_speed', "VARCHAR(100) DEFAULT '1 Gbps CIR'"),
                ('due_day', "INTEGER DEFAULT 10"),
                ('bank_name', "VARCHAR(100)"),
                ('bank_account', "VARCHAR(50)"),
                ('bank_ifsc', "VARCHAR(20)"),
                ('upi_id', "VARCHAR(100)"),
                ('gst_number', "VARCHAR(50)"),
                ('pan_number', "VARCHAR(50)"),
                ('customer_count', "INTEGER DEFAULT 0"),
                ('agreement_type', "VARCHAR(50)"),
                ('partner_type', "VARCHAR(50) DEFAULT 'operator'"),
                ('notes', "TEXT")
            ],
            'operator_remittances': soft_delete_cols + [
                ('cheque_date', "DATE"),
                ('cheque_bank', "VARCHAR(100)"),
                ('deposit_account', "VARCHAR(100) DEFAULT 'Cash Counter / Drawer'"),
                ('received_by', "VARCHAR(100) DEFAULT 'Accounts Department'"),
                ('customer_count_reported', "INTEGER")
            ],
            'operator_follow_ups': soft_delete_cols + [
                ('contact_person', "VARCHAR(100)"),
                ('contact_phone', "VARCHAR(20)"),
                ('call_status', "VARCHAR(50) DEFAULT 'promised_to_pay'"),
                ('promised_date', "DATE"),
                ('recorded_by', "VARCHAR(100) DEFAULT 'Accounts Officer'")
            ],
            'grns': [
                ('subtotal', "FLOAT DEFAULT 0.0"),
                ('has_gst', "BOOLEAN DEFAULT FALSE"),
                ('gst_rate', "FLOAT DEFAULT 0.0"),
                ('gst_amount', "FLOAT DEFAULT 0.0"),
                ('total_amount', "FLOAT DEFAULT 0.0"),
                ('physical_invoice_total', "FLOAT DEFAULT 0.0"),
                ('is_verified', "BOOLEAN DEFAULT FALSE")
            ],
            'grn_items': [
                ('unit_price', "FLOAT DEFAULT 0.0"),
                ('total_price', "FLOAT DEFAULT 0.0"),
                ('gst_rate', "FLOAT DEFAULT 0.0"),
                ('warranty_months', "INTEGER DEFAULT 0"),
                ('warranty_start_date', "DATE"),
                ('warranty_expiry_date', "DATE"),
                ('vendor_warranty_terms', "VARCHAR(255)"),
                ('warranty_notes', "VARCHAR(255)")
            ],
            'company_customers': soft_delete_cols + [
                ('area', "VARCHAR(100)"),
                ('connection_type', "VARCHAR(50) DEFAULT 'Fiber FTTH'"),
                ('static_ip', "VARCHAR(50)"),
                ('ccr_name', "VARCHAR(100)")
            ],
            'ip_allocations': [
                ('customer_phone', "VARCHAR(50)"),
                ('amount', "FLOAT DEFAULT 0.0"),
                ('expiry_date', "TIMESTAMP")
            ],
            'material_issues': [
                ('settlement_history_json', "TEXT")
            ],
            'google_leads': [
                ('campaign_name', "VARCHAR(150)"),
                ('adgroup_name', "VARCHAR(150)"),
                ('first_name', "VARCHAR(80)"),
                ('last_name', "VARCHAR(80)"),
                ('work_email', "VARCHAR(120)"),
                ('phone_verified', "BOOLEAN DEFAULT FALSE"),
                ('lead_stage', "VARCHAR(50) DEFAULT 'Raw lead'"),
                ('lead_source', "VARCHAR(80) DEFAULT 'LEAD_FORM'"),
                ('submit_time_ist', "VARCHAR(50)")
            ],
            'staff_roster_entries': soft_delete_cols + [
                ('roster_date', "DATE"),
                ('week_start_date', "DATE"),
                ('staff_type', "VARCHAR(20) DEFAULT 'EMPLOYEE'"),
                ('staff_id', "INTEGER"),
                ('staff_name', "VARCHAR(120)"),
                ('phone', "VARCHAR(30)"),
                ('department', "VARCHAR(80)"),
                ('designation', "VARCHAR(80)"),
                ('status', "VARCHAR(30) DEFAULT 'OFFICE'"),
                ('shift', "VARCHAR(60) DEFAULT 'General (10 AM - 7 PM)'"),
                ('notes', "VARCHAR(255)"),
                ('updated_by_id', "INTEGER"),
                ('updated_by_name', "VARCHAR(100)")
            ],
            'notification_rules': soft_delete_cols + [
                ('event_key', "VARCHAR(50)"),
                ('event_name', "VARCHAR(100)"),
                ('category', "VARCHAR(30)"),
                ('module_page', "VARCHAR(100)"),
                ('description', "VARCHAR(255)"),
                ('dispatch_mode', "VARCHAR(20) DEFAULT 'MANUAL'"),
                ('enable_whatsapp_direct', "BOOLEAN DEFAULT FALSE"),
                ('enable_whatsapp_group', "BOOLEAN DEFAULT FALSE"),
                ('enable_email', "BOOLEAN DEFAULT TRUE"),
                ('enable_in_app', "BOOLEAN DEFAULT TRUE"),
                ('target_group_name', "VARCHAR(100)"),
                ('target_roles', "VARCHAR(255)"),
                ('target_emails', "TEXT"),
                ('target_phone', "VARCHAR(50)"),
                ('quiet_hours_enabled', "BOOLEAN DEFAULT TRUE"),
                ('quiet_hours_start', "VARCHAR(10) DEFAULT '22:00'"),
                ('quiet_hours_end', "VARCHAR(10) DEFAULT '07:00'"),
                ('scheduled_digest_time', "VARCHAR(10)"),
                ('scheduled_frequency', "VARCHAR(20) DEFAULT 'INSTANT'"),
                ('template_body', "TEXT"),
                ('whatsapp_template_name', "VARCHAR(100)"),
                ('whatsapp_template_lang', "VARCHAR(10) DEFAULT 'en'"),
                ('whatsapp_template_params', "TEXT"),
                ('is_active', "BOOLEAN DEFAULT TRUE")
            ],
            'notification_logs': soft_delete_cols + [
                ('channel', "VARCHAR(30)"),
                ('dispatch_type', "VARCHAR(20)"),
                ('operator_id', "INTEGER"),
                ('operator_name', "VARCHAR(100)"),
                ('recipient', "VARCHAR(150)"),
                ('event_key', "VARCHAR(50)"),
                ('reference_id', "VARCHAR(100)"),
                ('subject', "VARCHAR(200)"),
                ('message_body', "TEXT"),
                ('status', "VARCHAR(30) DEFAULT 'SENT'"),
                ('external_msg_id', "VARCHAR(100)"),
                ('error_details', "TEXT"),
                ('retry_count', "INTEGER DEFAULT 0"),
                ('next_retry_at', "TIMESTAMP")
            ],
            'in_app_notifications': soft_delete_cols + [
                ('user_id', "INTEGER"),
                ('target_role', "VARCHAR(50)"),
                ('title', "VARCHAR(150)"),
                ('message', "TEXT"),
                ('category', "VARCHAR(50) DEFAULT 'SYSTEM'"),
                ('event_key', "VARCHAR(50)"),
                ('reference_id', "VARCHAR(100)"),
                ('module_page', "VARCHAR(100)"),
                ('is_read', "BOOLEAN DEFAULT FALSE"),
                ('read_at', "TIMESTAMP")
            ],
            'user_notification_schedules': soft_delete_cols + [
                ('user_id', "INTEGER NOT NULL"),
                ('channel', "VARCHAR(30) NOT NULL"),
                ('is_enabled', "BOOLEAN DEFAULT TRUE"),
                ('schedule_type', "VARCHAR(20) DEFAULT 'INSTANT'"),
                ('delivery_time', "VARCHAR(10) DEFAULT '09:00'"),
                ('days_of_week', "VARCHAR(100) DEFAULT 'MON'"),
                ('interval_days', "INTEGER DEFAULT 1"),
                ('last_delivered_at', "TIMESTAMP"),
                ('quiet_hours_enabled', "BOOLEAN DEFAULT FALSE"),
                ('quiet_hours_start', "VARCHAR(10) DEFAULT '22:00'"),
                ('quiet_hours_end', "VARCHAR(10) DEFAULT '07:00'"),
                ('allow_critical_instant', "BOOLEAN DEFAULT TRUE"),
                ('categories', "VARCHAR(255) DEFAULT 'ALL'")
            ]
        }

        with db.engine.connect() as conn:
            # Drop legacy plaintext password column if present
            for u_tbl in ['user', 'users']:
                if u_tbl in existing_tables:
                    try:
                        u_cols = {c['name'] for c in inspector.get_columns(u_tbl)}
                        if 'plain_password' in u_cols:
                            tbl_ref = f'"{u_tbl}"' if is_postgres else u_tbl
                            conn.execute(text(f"ALTER TABLE {tbl_ref} DROP COLUMN plain_password;"))
                            conn.commit()
                    except Exception:
                        try:
                            conn.rollback()
                        except Exception:
                            pass

            # 1. Apply explicitly defined schema overrides
            for tbl_name, col_list in table_columns_schema.items():
                if tbl_name in existing_tables:
                    try:
                        existing_cols = {c['name'] for c in inspector.get_columns(tbl_name)}
                        for col_name, col_def in col_list:
                            if col_name not in existing_cols:
                                try:
                                    tbl_ref = f'"{tbl_name}"'
                                    col_ref = f'"{col_name}"'
                                    if is_postgres:
                                        conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN IF NOT EXISTS {col_ref} {col_def};"))
                                    else:
                                        conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN {col_ref} {col_def};"))
                                    conn.commit()
                                except Exception:
                                    try:
                                        conn.rollback()
                                    except Exception:
                                        pass
                    except Exception:
                        pass

            # 1B. PostgreSQL Column Widening for Encrypted Credentials (Fernet) & Stock Transactions
            if is_postgres:
                widening_stmts = [
                    'ALTER TABLE "network_devices" ALTER COLUMN "snmp_community" TYPE VARCHAR(500);',
                    'ALTER TABLE "olt_credentials" ALTER COLUMN "community" TYPE VARCHAR(500);',
                    'ALTER TABLE "olt_credentials" ALTER COLUMN "v3_auth_password" TYPE VARCHAR(500);',
                    'ALTER TABLE "olt_credentials" ALTER COLUMN "v3_priv_password" TYPE VARCHAR(500);',
                    'ALTER TABLE "stock_transactions" ALTER COLUMN "serial_number" TYPE TEXT;',
                    'ALTER TABLE "stock_transactions" ALTER COLUMN "notes" TYPE TEXT;',
                    'ALTER TABLE "google_leads" ALTER COLUMN "lead_id" TYPE VARCHAR(512);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "gcl_id" TYPE VARCHAR(512);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "customer_name" TYPE VARCHAR(255);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "first_name" TYPE VARCHAR(120);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "last_name" TYPE VARCHAR(120);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "phone" TYPE VARCHAR(50);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "email" TYPE VARCHAR(255);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "work_email" TYPE VARCHAR(255);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "company_name" TYPE VARCHAR(255);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "campaign_name" TYPE VARCHAR(255);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "adgroup_name" TYPE VARCHAR(255);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "city" TYPE VARCHAR(150);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "pincode" TYPE VARCHAR(30);',
                    'ALTER TABLE "google_leads" ALTER COLUMN "plan_interest" TYPE VARCHAR(255);'
                ]
                for stmt in widening_stmts:
                    try:
                        conn.execute(text(stmt))
                        conn.commit()
                    except Exception:
                        try:
                            conn.rollback()
                        except Exception:
                            pass

            # 1C. Relax network_devices single-column unique constraint on ip_address to composite (ip_address, snmp_port, management_port)
            if 'network_devices' in existing_tables:
                try:
                    if is_postgres:
                        conn.execute(text('ALTER TABLE "network_devices" DROP CONSTRAINT IF EXISTS "network_devices_ip_address_key";'))
                        conn.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS "uq_network_device_endpoint" ON "network_devices" ("ip_address", "snmp_port", "management_port");'))
                        conn.commit()
                    else:
                        res = conn.execute(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='network_devices'")).fetchone()
                        if res and res[0] and "UNIQUE (ip_address)" in res[0] and "UNIQUE (ip_address, snmp_port" not in res[0]:
                            sql = res[0]
                            conn.execute(text("PRAGMA foreign_keys=OFF;"))
                            new_sql = sql.replace("UNIQUE (ip_address)", "UNIQUE (ip_address, snmp_port, management_port)")
                            temp_sql = new_sql.replace("CREATE TABLE network_devices", "CREATE TABLE network_devices_new")
                            conn.execute(text(temp_sql))
                            conn.execute(text("INSERT OR IGNORE INTO network_devices_new SELECT * FROM network_devices;"))
                            conn.execute(text("DROP TABLE network_devices;"))
                            conn.execute(text("ALTER TABLE network_devices_new RENAME TO network_devices;"))
                            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_network_devices_ip_address ON network_devices (ip_address);"))
                            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_network_devices_next_ping_poll ON network_devices (next_ping_poll);"))
                            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_network_devices_next_health_poll ON network_devices (next_health_poll);"))
                            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_network_devices_next_snmp_health_poll ON network_devices (next_snmp_health_poll);"))
                            conn.execute(text("PRAGMA foreign_keys=ON;"))
                            conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass

            # 1D. Clean legacy default port 22 on OLT management_port (management_port is optional and must not default to 22)
            if 'network_devices' in existing_tables:
                try:
                    conn.execute(text("UPDATE network_devices SET management_port = NULL WHERE management_port = 22 AND (device_type LIKE '%olt%' OR device_type IS NULL);"))
                    conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass

            # 1D-2. PostgreSQL Invoices UUID Column Type Conversion & Dependent Tables
            if is_postgres and 'invoices' in existing_tables:
                try:
                    col_info = inspector.get_columns('invoices')
                    id_col = next((c for c in col_info if c['name'] == 'id'), None)
                    if id_col and 'int' in str(id_col['type']).lower():
                        conn.execute(text('ALTER TABLE "invoices" ALTER COLUMN "id" DROP DEFAULT;'))
                        conn.execute(text('ALTER TABLE "invoices" ALTER COLUMN "id" TYPE VARCHAR(36) USING "id"::text;'))
                        conn.execute(text('DROP SEQUENCE IF EXISTS "invoices_id_seq" CASCADE;'))
                        conn.commit()
                    
                    # Remove legacy NOT NULL constraints so modern polymorphic invoices insert cleanly
                    for col in ['vendor_id', 'base_amount', 'net_payable', 'invoice_date', 'due_date', 'po_id', 'grn_id']:
                        try:
                            conn.execute(text(f'ALTER TABLE "invoices" ALTER COLUMN "{col}" DROP NOT NULL;'))
                            conn.commit()
                        except Exception:
                            try:
                                conn.rollback()
                            except Exception:
                                pass
                    try:
                        conn.execute(text("""
                            DO $$
                            DECLARE
                                r RECORD;
                            BEGIN
                                FOR r IN (
                                    SELECT column_name 
                                    FROM information_schema.columns 
                                    WHERE table_schema = 'public' 
                                      AND table_name = 'invoices' 
                                      AND is_nullable = 'NO'
                                      AND column_name NOT IN ('id', 'magic_token', 'document_type', 'invoice_number', 'issue_date', 'due_date', 'status', 'currency', 'subtotal', 'tax_rate', 'tax_amount', 'discount_rate', 'discount_amount', 'total', 'paid_amount', 'tds_rate', 'tds_amount', 'net_receivable', 'is_deleted')
                                ) LOOP
                                    EXECUTE 'ALTER TABLE "invoices" ALTER COLUMN "' || r.column_name || '" DROP NOT NULL;';
                                END LOOP;
                            END $$;
                        """))
                        conn.commit()
                    except Exception:
                        try:
                            conn.rollback()
                        except Exception:
                            pass
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass

            # 2. Dynamic Universal Model Auto-Migration: ensure every column in every SQLAlchemy model exists
            try:
                for tbl_name, tbl in db.metadata.tables.items():
                    if tbl_name in existing_tables:
                        try:
                            existing_cols = {c['name'] for c in inspector.get_columns(tbl_name)}
                            for col in tbl.columns:
                                if col.name not in existing_cols:
                                    try:
                                        compiled_type = col.type.compile(db.engine.dialect)
                                        default_clause = ""
                                        if col.server_default is not None:
                                            default_clause = f" DEFAULT {col.server_default.arg}"
                                        elif col.default is not None and hasattr(col.default, 'arg') and not callable(col.default.arg):
                                            val = col.default.arg
                                            if isinstance(val, bool):
                                                default_clause = f" DEFAULT {'TRUE' if val else 'FALSE'}"
                                            elif isinstance(val, (int, float)):
                                                default_clause = f" DEFAULT {val}"
                                            elif isinstance(val, str):
                                                default_clause = f" DEFAULT '{val}'"
                                        elif col.name == 'is_deleted':
                                            default_clause = " DEFAULT FALSE"

                                        tbl_ref = f'"{tbl_name}"'
                                        col_ref = f'"{col.name}"'
                                        if is_postgres:
                                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN IF NOT EXISTS {col_ref} {compiled_type}{default_clause};"))
                                        else:
                                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN {col_ref} {compiled_type}{default_clause};"))
                                        conn.commit()
                                    except Exception:
                                        try:
                                            conn.rollback()
                                        except Exception:
                                            pass
                        except Exception:
                            pass
            except Exception:
                pass

            # 2b. PostgreSQL Legacy Column Constraint Fixes
            if is_postgres:
                try:
                    conn.execute(text("""
                        DO $$
                        BEGIN
                            IF EXISTS (
                                SELECT 1 FROM information_schema.columns 
                                WHERE table_name = 'material_returns' AND column_name = 'to_store_id'
                            ) THEN
                                ALTER TABLE material_returns ALTER COLUMN to_store_id DROP NOT NULL;
                            END IF;
                        END $$;
                    """))
                    conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass

            # 2c. Ensure all dependent domain tables (invoice_items, invoice_payments, payroll) are created
            try:
                db.create_all()
            except Exception:
                try:
                    db.session.rollback()
                except Exception:
                    pass

            # 3. PostgreSQL Autoincrement Sequence Auto-Synchronization (prevents duplicate key errors)
            if is_postgres:
                try:
                    seq_query = text("""
                        SELECT c.relname AS table_name, a.attname AS column_name, s.relname AS sequence_name
                        FROM pg_class s
                        JOIN pg_depend d ON d.objid = s.oid
                        JOIN pg_class c ON d.refobjid = c.oid
                        JOIN pg_attribute a ON (d.refobjid, d.refobjsubid) = (a.attrelid, a.attnum)
                        JOIN pg_namespace n ON n.oid = s.relnamespace
                        WHERE s.relkind = 'S' AND n.nspname = 'public';
                    """)
                    sequences = conn.execute(seq_query).fetchall()
                    for t_name, c_name, s_name in sequences:
                        try:
                            sync_sql = text(f"""
                                SELECT setval('"{s_name}"', COALESCE((SELECT MAX("{c_name}") FROM "{t_name}"), 1));
                            """)
                            conn.execute(sync_sql)
                        except Exception:
                            conn.rollback()
                            continue
                    conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass

        from .seed import seed_database
        seed_database()

        # Migrate unencrypted legacy credentials at rest to Fernet encryption
        try:
            from .models_network import NetworkDevice, OLTCredential
            from .crypto_utils import encrypt_credential, is_fernet_token
            migrated = False
            for dev in NetworkDevice.query.all():
                raw_val = getattr(dev, '_snmp_community', None)
                if raw_val and not is_fernet_token(raw_val):
                    dev._snmp_community = encrypt_credential(raw_val)
                    migrated = True
            for cred in OLTCredential.query.all():
                raw_c = getattr(cred, '_community', None)
                if raw_c and not is_fernet_token(raw_c):
                    cred._community = encrypt_credential(raw_c)
                    migrated = True
                raw_p1 = getattr(cred, '_v3_auth_password', None)
                if raw_p1 and not is_fernet_token(raw_p1):
                    cred._v3_auth_password = encrypt_credential(raw_p1)
                    migrated = True
                raw_p2 = getattr(cred, '_v3_priv_password', None)
                if raw_p2 and not is_fernet_token(raw_p2):
                    cred._v3_priv_password = encrypt_credential(raw_p2)
                    migrated = True
            if migrated:
                db.session.commit()
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass

        # Configure SQLite for high concurrency (WAL Mode & busy timeout) - DO NOT wipe data
        if not is_postgres:
            with db.engine.connect() as conn:
                try:
                    conn.execute(text("PRAGMA journal_mode=WAL;"))
                    conn.execute(text("PRAGMA busy_timeout=5000;"))
                    conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass

        # Standalone Monitoring Architecture:
        # Monitoring engine runs as an independent daemon (backend/monitor_service.py) via systemd (joitex-monitor.service).
        # We do NOT run monitoring threads in Gunicorn web workers to keep web/API requests completely responsive.
        import sys
        is_gunicorn = any('gunicorn' in arg.lower() for arg in sys.argv) or 'SERVER_SOFTWARE' in os.environ and 'gunicorn' in os.environ.get('SERVER_SOFTWARE', '').lower()
        is_prod = os.environ.get('FLASK_ENV') == 'production' or os.environ.get('ENV') == 'production' or is_gunicorn
        should_run_in_flask = (
            os.environ.get('DEV_MONITORING_IN_FLASK', '').lower() == 'true' or
            (not is_prod and not os.environ.get('IS_STANDALONE_MONITOR') and os.environ.get('DISABLE_BACKGROUND_WORKERS') != 'true' and not app.config.get('TESTING'))
        )

        if should_run_in_flask:
            try:
                from .monitoring.v2.scheduler import monitoring_scheduler
                from .monitoring.v2.retention import retention_pruner
                monitoring_scheduler.start(app)
                retention_pruner.start(app)
                from .monitoring.v2.leased_line_poller import start_leased_line_poller
                start_leased_line_poller(app, 60)
            except Exception as we:
                logger.warning(f"In-Flask monitoring init deferred: {we}")

    return app

