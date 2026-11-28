import os
import base64
import hashlib
import logging
from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

_FERNET_INSTANCE = None


def get_fernet_key() -> bytes:
    """
    Retrieve or deterministically derive a 32-byte URL-safe base64 Fernet key.
    Checks CREDENTIAL_ENCRYPTION_KEY first, otherwise derives from SECRET_KEY.
    """
    raw_key = os.environ.get('CREDENTIAL_ENCRYPTION_KEY', '').strip()
    if raw_key:
        try:
            # Validate if it's already a valid 32-byte urlsafe base64 key
            decoded = base64.urlsafe_b64decode(raw_key.encode('utf-8'))
            if len(decoded) == 32:
                return raw_key.encode('utf-8')
        except Exception:
            pass

    # Derive deterministically using SHA-256 hash of application secret
    secret = os.environ.get('SECRET_KEY', 'you-will-never-guess')
    derived_digest = hashlib.sha256(secret.encode('utf-8')).digest()
    return base64.urlsafe_b64encode(derived_digest)


def get_fernet() -> Fernet:
    """Singleton getter for Fernet encryption instance."""
    global _FERNET_INSTANCE
    if _FERNET_INSTANCE is None:
        key = get_fernet_key()
        _FERNET_INSTANCE = Fernet(key)
    return _FERNET_INSTANCE


def reset_fernet_instance():
    """Reset cached Fernet instance (useful for unit testing key changes)."""
    global _FERNET_INSTANCE
    _FERNET_INSTANCE = None


def is_fernet_token(token: str) -> bool:
    """Check if string matches standard Fernet token format."""
    if not isinstance(token, str):
        return False
    # Standard Fernet tokens start with gAAAAA and are base64 strings >= 100 chars
    if token.startswith('gAAAAA') and len(token) >= 100:
        try:
            get_fernet().decrypt(token.encode('utf-8'))
            return True
        except (InvalidToken, Exception):
            return False
    return False


def encrypt_credential(plaintext: str) -> str:
    """
    Encrypt a credential string using Fernet symmetric encryption.
    Idempotent: if already encrypted, returns original token.
    """
    if plaintext is None:
        return ''
    plaintext_str = str(plaintext).strip()
    if not plaintext_str:
        return ''

    # If already a valid Fernet token, do not re-encrypt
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
    Safely falls back to the raw string if legacy plaintext or decryption fails.
    """
    if ciphertext is None:
        return ''
    ciphertext_str = str(ciphertext).strip()
    if not ciphertext_str:
        return ''

    # Fast path: if not starting with Fernet prefix, assume legacy plaintext
    if not ciphertext_str.startswith('gAAAAA'):
        return ciphertext_str

    try:
        fernet = get_fernet()
        decrypted_bytes = fernet.decrypt(ciphertext_str.encode('utf-8'))
        return decrypted_bytes.decode('utf-8')
    except InvalidToken:
        logger.warning("[Crypto] Invalid token encountered during credential decryption. Falling back to raw value.")
        return ciphertext_str
    except Exception as e:
        logger.error(f"[Crypto] Decryption error: {e}. Falling back to raw value.")
        return ciphertext_str
