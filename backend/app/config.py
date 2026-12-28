import os
from dotenv import load_dotenv

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
root_env = os.path.join(ROOT_DIR, '.env')
backend_env = os.path.join(ROOT_DIR, 'backend', '.env')

if os.path.exists(backend_env):
    load_dotenv(dotenv_path=backend_env)
elif os.path.exists(root_env):
    load_dotenv(dotenv_path=root_env)
else:
    load_dotenv()

INSECURE_SECRETS = {
    'you-will-never-guess',
    'jwt-secret-string',
    'secret',
    'default',
    'changeme',
    'admin123',
    ''
}

class Config:
    ENV = os.environ.get('FLASK_ENV', os.environ.get('ENV', 'development')).lower()
    IS_PRODUCTION = (ENV == 'production')

    SECRET_KEY = os.environ.get('SECRET_KEY') or 'you-will-never-guess'
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY') or 'jwt-secret-string'

    if IS_PRODUCTION:
        if SECRET_KEY in INSECURE_SECRETS or len(SECRET_KEY) < 32:
            raise RuntimeError(
                "FATAL SECURITY CONFIGURATION: Insecure or default SECRET_KEY in production. "
                "Refusing to boot. Generate a strong cryptographic key (minimum 32 characters) in .env."
            )
        if JWT_SECRET_KEY in INSECURE_SECRETS or len(JWT_SECRET_KEY) < 32:
            raise RuntimeError(
                "FATAL SECURITY CONFIGURATION: Insecure or default JWT_SECRET_KEY in production. "
                "Refusing to boot. Generate a strong cryptographic key (minimum 32 characters) in .env."
            )
        if not os.environ.get('CREDENTIAL_ENCRYPTION_KEY', '').strip():
            if os.environ.get('REQUIRE_SEPARATE_CREDENTIAL_KEY', 'false').lower() == 'true':
                raise RuntimeError(
                    "FATAL SECURITY CONFIGURATION: CREDENTIAL_ENCRYPTION_KEY must be set separately from SECRET_KEY in production."
                )
            import logging as _cfg_log
            _cfg_log.getLogger(__name__).warning(
                "SECURITY NOTICE: CREDENTIAL_ENCRYPTION_KEY is not set; deriving credential key from SECRET_KEY. "
                "Set an independent Fernet CREDENTIAL_ENCRYPTION_KEY in .env to decouple session signing from device secrets."
            )

    CREDENTIAL_ENCRYPTION_KEY = os.environ.get('CREDENTIAL_ENCRYPTION_KEY', '').strip() or None

    _raw_db_uri = os.environ.get('SQLALCHEMY_DATABASE_URI') or 'sqlite:///networkeye.db'
    if _raw_db_uri.startswith('sqlite:///') and not _raw_db_uri.startswith('sqlite:////'):
        _rel_path = _raw_db_uri[len('sqlite:///'):]
        if not os.path.isabs(_rel_path):
            _abs_db_path = os.path.abspath(os.path.join(ROOT_DIR, 'backend', _rel_path)).replace('\\', '/')
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{_abs_db_path}"
        else:
            SQLALCHEMY_DATABASE_URI = _raw_db_uri.replace('\\', '/')
    else:
        SQLALCHEMY_DATABASE_URI = _raw_db_uri
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Maximum Request Payload Size (64MB for full uncompressed OLT SNMP walk uploads)
    MAX_CONTENT_LENGTH = 64 * 1024 * 1024

    # Prevent static asset caching issues in development
    SEND_FILE_MAX_AGE_DEFAULT = 0

    # JWT Cookie & Session Hardening (headers checked first; query_string disabled to prevent URL/log token leaks)
    JWT_TOKEN_LOCATION = ['headers', 'cookies']
    JWT_COOKIE_SECURE = IS_PRODUCTION
    JWT_COOKIE_SAMESITE = os.environ.get('JWT_COOKIE_SAMESITE', 'Lax')
    JWT_COOKIE_CSRF_PROTECT = os.environ.get('JWT_COOKIE_CSRF_PROTECT', 'true').lower() != 'false'
    JWT_CSRF_IN_COOKIES = True
    JWT_CSRF_CHECK_FORM = False
    JWT_ACCESS_COOKIE_NAME = 'access_token_cookie'
    JWT_REFRESH_COOKIE_NAME = 'refresh_token_cookie'
    JWT_ACCESS_COOKIE_PATH = '/'
    JWT_REFRESH_COOKIE_PATH = '/api/auth/refresh'
    JWT_ACCESS_TOKEN_EXPIRES = int(os.environ.get('JWT_ACCESS_TOKEN_EXPIRES', 86400))
    JWT_REFRESH_TOKEN_EXPIRES = int(os.environ.get('JWT_REFRESH_TOKEN_EXPIRES', 86400 * 30))

    # Reverse-Proxy & Rate Limiting Storage (Redis when available, memory:// local fallback)
    ENABLE_PROXY_FIX = os.environ.get('ENABLE_PROXY_FIX', 'true').lower() != 'false'
    RATELIMIT_STORAGE_URI = os.environ.get('RATELIMIT_STORAGE_URI') or os.environ.get('REDIS_URL') or 'memory://'

    _MOBILE_SHELL_ORIGINS = [
        'http://localhost',
        'https://localhost',
        'capacitor://localhost',
        'ionic://localhost',
    ]

    # Strict CORS & Origin Policy (Web + Capacitor/Mobile WebView Origins)
    _raw_origins = os.environ.get(
        'ALLOWED_ORIGINS',
        ','.join([
            'http://localhost:5000', 'http://127.0.0.1:5000',
            'http://localhost:5002', 'http://127.0.0.1:5002',
            'http://localhost:5003', 'http://127.0.0.1:5003',
            'http://localhost:5004', 'http://127.0.0.1:5004',
            'http://localhost', 'https://localhost',
            'capacitor://localhost', 'ionic://localhost',
            'https://orbi.shyamsundarwaghule.online',
        ])
    )
    ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(',') if o.strip()]
    if os.environ.get('STRICT_ALLOWED_ORIGINS_ONLY', 'false').lower() != 'true':
        for _mob_origin in _MOBILE_SHELL_ORIGINS:
            if _mob_origin not in ALLOWED_ORIGINS:
                ALLOWED_ORIGINS.append(_mob_origin)

    # Production PostgreSQL Connection Pooling & Liveness Configuration
    _db_uri = (os.environ.get('SQLALCHEMY_DATABASE_URI') or '').lower()
    if 'postgres' in _db_uri:
        SQLALCHEMY_ENGINE_OPTIONS = {
            'pool_size': int(os.environ.get('DB_POOL_SIZE', 10)),
            'max_overflow': int(os.environ.get('DB_MAX_OVERFLOW', 20)),
            'pool_recycle': int(os.environ.get('DB_POOL_RECYCLE', 300)),
            'pool_pre_ping': True,
        }
    else:
        SQLALCHEMY_ENGINE_OPTIONS = {
            'pool_pre_ping': True,
        }

