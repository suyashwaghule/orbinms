import os
import base64
import hashlib
import logging
from cryptography.fernet import Fernet, MultiFernet, InvalidToken

logger = logging.getLogger(__name__)

_FERNET_INSTANCE = None


def _get_legacy_secret_fernet_key() -> bytes:
    """Derive legacy deterministic Fernet key from SECRET_KEY for backward decryption."""
    secret = os.environ.get('SECRET_KEY', 'you-will-never-guess')
    derived_digest = hashlib.sha256(secret.encode('utf-8')).digest()
    return base64.urlsafe_b64encode(derived_digest)


def get_fernet_key() -> bytes:
    """
    Retrieve primary 32-byte URL-safe base64 Fernet key.
    Prefers dedicated CREDENTIAL_ENCRYPTION_KEY; derives from SECRET_KEY only if unset.
    """
    raw_key = os.environ.get('CREDENTIAL_ENCRYPTION_KEY', '').strip()
    if raw_key:
        try:
            decoded = base64.urlsafe_b64decode(raw_key.encode('utf-8'))
            if len(decoded) == 32:
                return raw_key.encode('utf-8')
            logger.warning("[Crypto] CREDENTIAL_ENCRYPTION_KEY is not a valid 32-byte URL-safe base64 Fernet key; falling back.")
        except Exception:
            logger.warning("[Crypto] Invalid CREDENTIAL_ENCRYPTION_KEY format; falling back.")

    return _get_legacy_secret_fernet_key()


def get_fernet() -> MultiFernet:
    """Singleton getter returning MultiFernet supporting primary + legacy key rotation."""
    global _FERNET_INSTANCE
    if _FERNET_INSTANCE is None:
        primary_key = get_fernet_key()
        legacy_key = _get_legacy_secret_fernet_key()
        keys = [Fernet(primary_key)]
        if legacy_key != primary_key:
            keys.append(Fernet(legacy_key))
        _FERNET_INSTANCE = MultiFernet(keys)
    return _FERNET_INSTANCE


def reset_fernet_instance():
    """Reset cached Fernet instance (useful for unit testing key changes)."""
    global _FERNET_INSTANCE
    _FERNET_INSTANCE = None


def is_fernet_token(token: str) -> bool:
    """Check if string matches standard Fernet token format and decrypts under active keyring."""
    if not isinstance(token, str):
        return False
    if token.startswith('gAAAAA') and len(token) >= 100:
        try:
            get_fernet().decrypt(token.encode('utf-8'))
            return True
        except (InvalidToken, Exception):
            return False
    return False


def encrypt_credential(plaintext: str) -> str:
    """
    Encrypt a credential string using primary Fernet key.
    Idempotent: if already encrypted with valid keyring, returns original token.
    """
    if plaintext is None:
        return ''
    plaintext_str = str(plaintext).strip()
    if not plaintext_str:
        return ''

    if is_fernet_token(plaintext_str):
        return plaintext_str

    try:
        fernet = get_fernet()
        token_bytes = fernet.encrypt(plaintext_str.encode('utf-8'))
        return token_bytes.decode('utf-8')
    except Exception as e:
        logger.error(f"[Crypto] Failed to encrypt credential: {e}")
        return plaintext_str


def decrypt_credential(ciphertext: str) -> str:
    """
    Decrypt a Fernet encrypted credential string.
    Returns empty string on InvalidToken so ciphertext is never leaked onto SNMP/SSH wire.
    Legacy unencrypted plaintext values (non-Fernet prefix) are returned as-is until migrated.
    """
    if ciphertext is None:
        return ''
    ciphertext_str = str(ciphertext).strip()
    if not ciphertext_str:
        return ''

    if not ciphertext_str.startswith('gAAAAA'):
        return ciphertext_str

    try:
        fernet = get_fernet()
        decrypted_bytes = fernet.decrypt(ciphertext_str.encode('utf-8'))
        return decrypted_bytes.decode('utf-8')
    except InvalidToken:
        logger.error("[Crypto] InvalidToken during credential decryption (key mismatch or corrupted ciphertext). Refusing to return raw ciphertext.")
        return ''
    except Exception as e:
        logger.error(f"[Crypto] Decryption error: {e}. Refusing to return raw ciphertext.")
        return ''
