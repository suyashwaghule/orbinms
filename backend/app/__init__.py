"""
OrbiNMS - Flask Application Package
===================================
This file sets up the Flask app, database, and extensions.
All routes (API + frontend pages) are registered here.
"""

import os
import gzip
import logging
from flask import Flask, Response, send_from_directory, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from flask_jwt_extended import JWTManager, verify_jwt_in_request, get_jwt_identity
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_socketio import SocketIO
from werkzeug.middleware.proxy_fix import ProxyFix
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

def _rate_limit_key():
    """Key authenticated API traffic by JWT user identity to avoid CGNAT collisions; fall back to client IP."""
    try:
        verify_jwt_in_request(optional=True)
        uid = get_jwt_identity()
        if uid is not None and str(uid).strip():
            return f"user:{uid}"
    except Exception:
        pass
    return get_remote_address()


def _resolve_socketio_message_queue():
    """Return Redis URL for cross-process Socket.IO IPC only when explicitly configured and reachable."""
    explicit = os.environ.get('SOCKETIO_MESSAGE_QUEUE', '').strip()
    if explicit:
        return explicit
    redis_url = os.environ.get('REDIS_URL', '').strip()
    if not redis_url:
        return None
    try:
        import redis
        client = redis.from_url(redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
        client.ping()
        return redis_url
    except Exception:
        return None


db  = SQLAlchemy()
jwt = JWTManager()
limiter = Limiter(
    key_func=_rate_limit_key,
    default_limits=["120 per minute", "2000 per hour"],
    storage_uri=os.environ.get('RATELIMIT_STORAGE_URI') or os.environ.get('REDIS_URL') or 'memory://',
)
socketio = SocketIO(cors_allowed_origins="*", async_mode=_async_mode)
migrate = Migrate()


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

    # ── Extensions ────────────────────────────────────────────────────────
    db.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)
    migrate.init_app(app, db)
    allowed_origins = list(app.config.get('ALLOWED_ORIGINS') or [
        'http://localhost:5000', 'http://127.0.0.1:5000',
        'http://localhost:5002', 'http://127.0.0.1:5002',
        'http://localhost:5003', 'http://127.0.0.1:5003',
        'http://localhost:5004', 'http://127.0.0.1:5004',
        'http://localhost', 'https://localhost',
        'capacitor://localhost', 'ionic://localhost',
        'https://orbi.shyamsundarwaghule.online',
    ])
    if os.environ.get('STRICT_ALLOWED_ORIGINS_ONLY', 'false').lower() != 'true':
        for mob_origin in ('http://localhost', 'https://localhost', 'capacitor://localhost', 'ionic://localhost'):
            if mob_origin not in allowed_origins:
                allowed_origins.append(mob_origin)
    mq_url = None if app.config.get('TESTING') else _resolve_socketio_message_queue()
    socketio.init_app(app, cors_allowed_origins=allowed_origins, message_queue=mq_url)
    CORS(app, origins=allowed_origins, supports_credentials=True)
    # Apply ProxyFix outermost so both Socket.IO handshakes and Flask requests honor Nginx X-Forwarded-* headers
    if app.config.get('ENABLE_PROXY_FIX', True):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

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
            from .models import User, IspTenant
            uid = int(identity) if str(identity).isdigit() else identity
            user = db.session.get(User, uid) if isinstance(uid, int) else User.query.filter_by(email=str(identity)).first()
            if user is not None:
                if getattr(user, 'is_deleted', False) in (True, 1) or getattr(user, 'is_active', True) in (False, 0):
                    return False
                tid = getattr(user, 'tenant_id', None)
                if tid and (getattr(user, 'role', '') or '').strip().lower() != 'super_admin':
                    tenant = IspTenant.query.filter_by(tenant_id=str(tid).strip(), is_deleted=False).first()
                    if tenant is not None and not tenant.is_subscription_active():
                        return False
            return True
        except Exception as exc:
            logger.warning("[Auth] Token active user verification failed closed: %s", exc)
            return False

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

    @app.before_request
    def enforce_saas_tenant_privacy():
        """Block Super Admin from company operational APIs and block suspended tenants."""
        if request.method == 'OPTIONS':
            return None
        path = (request.path or '').lower()
        protected_prefixes = (
            '/api/network',
            '/api/auto-discovery',
            '/api/notifications',
            '/api/mobile',
            '/api/admin',
        )
        if not path.startswith(protected_prefixes):
            return None
        try:
            from .routes.auth_utils import get_current_authenticated_user, is_super_admin, is_tenant_subscription_active
            user = get_current_authenticated_user()
            if user is None:
                return None
            if is_super_admin(user):
                return jsonify({
                    'success': False,
                    'error': 'Privacy policy: Super Admin cannot access company operational or subscriber data. Use Orbi Command Center.'
                }), 403
            if not is_tenant_subscription_active(user):
                return jsonify({
                    'success': False,
                    'subscription_blocked': True,
                    'error': 'Company subscription is suspended or expired. Contact your OrbiNMS administrator.'
                }), 403
        except Exception as exc:
            logger.error("[TenantPrivacy] Privacy guard failed closed: %s", exc)
            return jsonify({
                'success': False,
                'error': 'Authorization verification unavailable'
            }), 503

    # ── HTTP Security Headers Middleware ──────────────────────────────────
    @app.after_request
    def add_security_headers(response):
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Permissions-Policy'] = 'geolocation=(), microphone=(), camera=()'

        # Gzip-compress eligible text/API responses cleanly without breaking SSE/WebSocket streams
        try:
            accept_enc = (request.headers.get('Accept-Encoding') or '').lower()
            mimetype = (response.mimetype or '').lower()
            compressible_types = (
                'text/html',
                'text/css',
                'text/plain',
                'text/markdown',
                'application/javascript',
                'text/javascript',
                'application/json',
                'application/manifest+json',
                'image/svg+xml',
            )
            if (
                'gzip' in accept_enc
                and response.status_code == 200
                and 'Content-Encoding' not in response.headers
                and not request.path.startswith('/socket.io')
                and mimetype in compressible_types
            ):
                response.direct_passthrough = False
                raw_data = response.get_data()
                if raw_data and len(raw_data) >= 512:
                    compressed = gzip.compress(raw_data, compresslevel=6)
                    if len(compressed) < len(raw_data):
                        response.set_data(compressed)
                        response.headers['Content-Encoding'] = 'gzip'
                        response.headers['Content-Length'] = str(len(compressed))
                        vary_vals = [v.strip().lower() for v in response.headers.get_all('Vary')]
                        if not any('accept-encoding' in v for v in vary_vals):
                            response.headers.add('Vary', 'Accept-Encoding')
        except Exception:
            pass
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
    @app.route('/index.html')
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
        response.headers['Cache-Control'] = 'no-cache, must-revalidate'
        return response

    @app.route('/service-worker.js')
    @limiter.exempt
    def serve_service_worker():
        return send_from_directory(ROOT_DIR, 'service-worker.js', mimetype='application/javascript')

    @app.route('/manifest.json')
    @limiter.exempt
    def serve_manifest():
        return send_from_directory(ROOT_DIR, 'manifest.json', mimetype='application/json')

    @app.route('/robots.txt')
    @limiter.exempt
    def serve_robots_txt():
        content = (
            "User-agent: *\n"
            "Allow: /\n"
            "Disallow: /api/\n"
        )
        resp = Response(content, mimetype='text/plain; charset=utf-8')
        resp.headers['Cache-Control'] = 'public, max-age=3600'
        return resp

    @app.route('/llms.txt')
    @limiter.exempt
    def serve_llms_txt():
        content = (
            "# OrbiNMS\n\n"
            "> Enterprise ISP Network Monitoring & Optical Line Terminal (OLT/ONU) Management Console.\n\n"
            "OrbiNMS provides unified SNMPv2c/v3 monitoring, optical diagnostics, IPAM, GIS topology, and alert management.\n\n"
            "## Key Resources\n\n"
            "- [Network Operations Center](/portals/network/dashboard.html): Real-time fleet telemetry and active alarm overview.\n"
            "- [OpenAPI Specification](/api/openapi.json): Machine-readable OpenAPI 3.0.3 contract for OrbiNMS REST endpoints.\n"
            "- [API Documentation](/apidocs): Interactive local Swagger UI for API inspection.\n"
            "- [Service Health Probe](/api/healthz): Liveness and database readiness endpoint.\n"
            "- [Agentic Resource Discovery](/.well-known/ard.json): ARD v1.0 service discovery manifest.\n"
        )
        resp = Response(content, mimetype='text/markdown; charset=utf-8')
        resp.headers['Cache-Control'] = 'public, max-age=3600'
        return resp

    @app.route('/.well-known/ard.json')
    @limiter.exempt
    def serve_ard_manifest():
        manifest = {
            "specVersion": "1.0",
            "host": {
                "name": "OrbiNMS",
                "description": "Enterprise ISP Network Monitoring & OLT/ONU Management Console"
            },
            "entries": [
                {
                    "identifier": "urn:air:orbinms:api:openapi",
                    "displayName": "OrbiNMS REST API (OpenAPI 3.0.3)",
                    "type": "application/vnd.oai.openapi+json",
                    "url": "/api/openapi.json",
                    "representativeQueries": [
                        "List monitored network devices and live telemetry",
                        "Inspect OLT PON ports and subscriber ONU optical levels",
                        "Retrieve active network alarms and health status"
                    ]
                },
                {
                    "identifier": "urn:air:orbinms:docs:llms",
                    "displayName": "OrbiNMS Documentation Index",
                    "type": "text/markdown",
                    "url": "/llms.txt",
                    "representativeQueries": [
                        "Overview of OrbiNMS portals and API documentation",
                        "Discover available OrbiNMS diagnostic endpoints"
                    ]
                }
            ]
        }
        resp = jsonify(manifest)
        resp.headers['Cache-Control'] = 'public, max-age=3600'
        return resp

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

    @app.route('/assets/<path:filename>')
    @limiter.exempt
    def serve_assets(filename):
        response = send_from_directory(ASSETS_DIR, filename)
        response.headers['Cache-Control'] = 'no-cache, must-revalidate'
        return response

    _ROOT_PUBLIC_FILES = frozenset({
        'index.html',
        'select-portal.html',
        'manifest.json',
        'site.webmanifest',
        'service-worker.js',
        'favicon.ico',
    })
    _BLOCKED_PREFIXES = (
        '.', 'backend/', 'deploy/', 'mibs/', 'mobile_flutter/', 'docs/', 'scripts/',
    )
    _BLOCKED_EXTENSIONS = (
        '.env', '.db', '.sqlite', '.sqlite3', '.py', '.pyc', '.sh', '.yml', '.yaml',
        '.toml', '.lock', '.lzb', '.bak', '.sql', '.log', '.md', '.txt', '.json', '.xml', '.map',
    )

    @app.route('/<path:filename>')
    @limiter.exempt
    def serve_page(filename):
        norm_name = (filename or '').lstrip('/').replace('\\', '/')
        lower_name = norm_name.lower()
        if lower_name.startswith('api/'):
            return jsonify({
                "success": False,
                "error": "Endpoint Not Found",
                "message": f"API route {request.method} /{norm_name} does not exist."
            }), 404
        full_path = os.path.join(PORTALS_DIR, norm_name)
        if os.path.isfile(full_path):
            response = send_from_directory(PORTALS_DIR, norm_name)
        elif norm_name in _ROOT_PUBLIC_FILES and os.path.isfile(os.path.join(ROOT_DIR, norm_name)):
            response = send_from_directory(ROOT_DIR, norm_name)
        elif lower_name.startswith(_BLOCKED_PREFIXES) or lower_name.endswith(_BLOCKED_EXTENSIONS):
            return jsonify({
                "success": False,
                "error": "Not Found",
                "message": f"Resource /{norm_name} does not exist."
            }), 404
        else:
            serve_dir = ROOT_DIR if os.path.exists(os.path.join(ROOT_DIR, 'index.html')) else PORTALS_DIR
            response = send_from_directory(serve_dir, 'index.html')
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

    # ── API Routes ────────────────────────────────────────────────────────
    from .routes.auth            import bp               as auth_bp
    from .routes.admin           import bp               as admin_bp
    from .routes.command_center  import command_center_bp
    from .routes.docs            import docs_bp
    from .routes.network         import network_bp
    from .routes.network_domains import (
        ipam_bp, gis_bp, ops_bp, enterprise_bp, mib_ops_bp,
        category_devices_bp, assistant_bp, guided_setup_bp,
        leased_lines_bp, services_bp,
    )
    from .routes.notifications   import notifications_bp
    from .routes.mobile          import mobile_bp
    from .openapi                import openapi_bp
    from .modules.auto_discovery import auto_discovery_bp

    app.register_blueprint(auth_bp,             url_prefix='/api/auth')
    app.register_blueprint(auth_bp,             url_prefix='/api', name='auth_root')
    app.register_blueprint(admin_bp,            url_prefix='/api/admin')
    app.register_blueprint(command_center_bp,   url_prefix='/api/command-center')
    app.register_blueprint(docs_bp,             url_prefix='/api/docs')
    app.register_blueprint(network_bp,          url_prefix='/api/network')
    app.register_blueprint(ipam_bp,             url_prefix='/api/network')
    app.register_blueprint(gis_bp,              url_prefix='/api/network')
    app.register_blueprint(ops_bp,              url_prefix='/api/network')
    app.register_blueprint(enterprise_bp,       url_prefix='/api/network')
    app.register_blueprint(mib_ops_bp,          url_prefix='/api/network')
    app.register_blueprint(category_devices_bp, url_prefix='/api/network')
    app.register_blueprint(assistant_bp,        url_prefix='/api/network')
    app.register_blueprint(guided_setup_bp,     url_prefix='/api/network')
    app.register_blueprint(leased_lines_bp,     url_prefix='/api/network')
    app.register_blueprint(services_bp,         url_prefix='/api/network')
    app.register_blueprint(notifications_bp, url_prefix='/api/notifications')
    app.register_blueprint(mobile_bp,           url_prefix='/api/mobile')
    app.register_blueprint(auto_discovery_bp, url_prefix='/api/auto-discovery')
    limiter.exempt(openapi_bp)
    app.register_blueprint(openapi_bp)

    @app.route('/api/healthz', methods=['GET'])
    @limiter.exempt
    def healthz():
        """Unauthenticated liveness and readiness probe for load balancers and systemd."""
        from sqlalchemy import text
        db_ok = False
        db_error = None
        try:
            db.session.execute(text("SELECT 1"))
            db_ok = True
        except Exception as exc:
            db_error = str(exc)

        scheduler_status = {}
        try:
            from .monitoring.v2.scheduler import monitoring_scheduler
            scheduler_status = monitoring_scheduler.get_status()
        except Exception as exc:
            scheduler_status = {"service_status": "UNAVAILABLE", "error": str(exc)}

        # When web process runs with DISABLE_BACKGROUND_WORKERS=true, read external monitor heartbeat from PollerNode
        mon_service_status = scheduler_status.get("service_status", "STOPPED")
        mon_active_workers = scheduler_status.get("active_workers", 0)
        mon_devices = scheduler_status.get("monitored_devices_count", scheduler_status.get("monitored_devices", 0))
        external_poller = None
        if mon_service_status != "RUNNING" and db_ok:
            try:
                from datetime import datetime, timedelta
                from .models_network import PollerNode
                cutoff = datetime.utcnow() - timedelta(seconds=120)
                node = (
                    PollerNode.query.filter(PollerNode.last_heartbeat >= cutoff)
                    .order_by(PollerNode.last_heartbeat.desc())
                    .first()
                )
                if node is not None:
                    mon_service_status = "RUNNING"
                    mon_active_workers = int(node.workers or 0)
                    external_poller = node.node_id
            except Exception:
                pass

        payload = {
            "status": "ok" if db_ok else "degraded",
            "service": "orbinms",
            "database": "connected" if db_ok else "error",
            "monitoring": {
                "service_status": mon_service_status,
                "active_workers": mon_active_workers,
                "monitored_devices": mon_devices,
                "poller_node_id": external_poller or scheduler_status.get("poller_node_id"),
            }
        }
        if db_error:
            payload["database_error"] = db_error
        return jsonify(payload), (200 if db_ok else 503)

    @app.route('/metrics', methods=['GET'])
    @limiter.exempt
    def prometheus_metrics():
        """Prometheus text-format telemetry metrics (loopback, token, or admin JWT)."""
        from flask import Response
        from .monitoring.v2.timeseries import render_prometheus_metrics

        metrics_public = os.environ.get('METRICS_PUBLIC', 'false').lower() == 'true'
        if not metrics_public:
            authorized = False
            expected_tok = os.environ.get('METRICS_TOKEN', '').strip()
            req_tok = (request.headers.get('X-Metrics-Token') or '').strip()
            if not req_tok:
                auth_h = (request.headers.get('Authorization') or '').strip()
                if auth_h.lower().startswith('bearer '):
                    req_tok = auth_h[7:].strip()
            if expected_tok and req_tok and req_tok == expected_tok:
                authorized = True
            elif (request.remote_addr or '') in ('127.0.0.1', '::1'):
                authorized = True
            else:
                try:
                    from .routes.auth_utils import get_current_authenticated_user, is_super_admin
                    u = get_current_authenticated_user()
                    if u is not None and (is_super_admin(u) or (getattr(u, 'role', '') or '').strip().lower() in ('admin', 'system admin', 'administrator')):
                        authorized = True
                except Exception:
                    pass
            if not authorized:
                return jsonify({"success": False, "error": "Unauthorized metrics access"}), 401

        return Response(render_prometheus_metrics(), mimetype='text/plain; version=0.0.4; charset=utf-8')

    @app.route('/api/notifications/webhook/whatsapp', methods=['GET', 'POST'])
    @limiter.exempt
    def root_whatsapp_dlr_webhook():
        from .routes.admin import whatsapp_dlr_webhook
        return whatsapp_dlr_webhook()

    # ── Initialize DB Schema via Alembic Migrations & Seed Defaults ───────
    with app.app_context():
        # Import core & network domain models so SQLAlchemy metadata & Flask-Migrate detect all tables
        from . import models
        from . import models_network
        from .modules.auto_discovery import models as _auto_discovery_models  # noqa: F401
        from sqlalchemy import inspect, text

        is_postgres = 'postgres' in str(db.engine.url).lower()
        is_memory_db = ':memory:' in str(db.engine.url)
        migrations_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'migrations'))

        if app.config.get('TESTING') or is_memory_db or not os.path.exists(os.path.join(migrations_dir, 'env.py')):
            try:
                db.create_all()
            except Exception as e_create:
                logger.warning(f"[DB Init] db.create_all encountered notice: {e_create}")
                db.session.rollback()
        elif os.environ.get('AUTO_RUN_MIGRATIONS', 'true').lower() == 'true':
            from flask_migrate import upgrade as alembic_upgrade, stamp as alembic_stamp
            inspector = inspect(db.engine)
            existing_tables = set(inspector.get_table_names())
            # Stamp pre-Alembic legacy databases only if tables already exist without alembic_version
            if 'alembic_version' not in existing_tables and 'user' in existing_tables:
                alembic_stamp(directory=migrations_dir, revision='head')
            alembic_upgrade(directory=migrations_dir)

        if not os.environ.get('ORBINMS_SKIP_SEED_ON_BOOT'):
            try:
                inspector = inspect(db.engine)
                if 'user' in set(inspector.get_table_names()):
                    from .seed import seed_database
                    seed_database()
            except Exception as e_seed:
                logger.warning(f"[DB Seed] Startup seeding notice: {e_seed}")
                try:
                    db.session.rollback()
                except Exception:
                    pass

        # Migrate unencrypted legacy credentials at rest to Fernet encryption
        try:
            inspector = inspect(db.engine)
            if 'network_devices' in set(inspector.get_table_names()):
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
                if os.environ.get('ENABLE_DISCOVERY_SCHEDULER', '').lower() == 'true':
                    from .modules.auto_discovery import discovery_scheduler
                    discovery_scheduler.start(app)
                from .monitoring.v2.leased_line_poller import start_leased_line_poller
                start_leased_line_poller(app, 60)
            except Exception as we:
                logger.warning(f"In-Flask monitoring init deferred: {we}")

    return app

