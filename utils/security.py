import os
import base64
import hashlib
import secrets
from typing import Optional
from cryptography.fernet import Fernet
from loguru import logger

class SessionEncryptor:
    @classmethod
    def get_fernet(cls) -> Fernet:
        """Derive a URL-safe 32-byte base64 Fernet key from SECRET_KEY in .env."""
        secret = os.getenv("SECRET_KEY", "supersecretkeyforjobapplyautomationpasswords")
        # Generate exactly 32 bytes using SHA-256 hash
        key_bytes = hashlib.sha256(secret.encode("utf-8")).digest()
        key_b64 = base64.urlsafe_b64encode(key_bytes)
        return Fernet(key_b64)
        
    @classmethod
    def encrypt_file(cls, filepath: str) -> bool:
        """Encrypts the content of a file in place."""
        if not os.path.exists(filepath):
            logger.warning(f"File {filepath} not found for encryption.")
            return False
        try:
            with open(filepath, "rb") as f:
                raw_data = f.read()
            # If already encrypted (Fernet tokens start with gAAAA), skip
            if raw_data.startswith(b"gAAAA"):
                logger.debug(f"File {filepath} already encrypted.")
                return True
                
            encrypted = cls.get_fernet().encrypt(raw_data)
            with open(filepath, "wb") as f:
                f.write(encrypted)
            logger.info(f"Encrypted session state file: {filepath}")
            return True
        except Exception as e:
            logger.error(f"Failed to encrypt file {filepath}: {e}")
            return False
            
    @classmethod
    def decrypt_file_to_bytes(cls, filepath: str) -> bytes:
        """Decrypts a file and returns the raw bytes without writing them back to disk."""
        if not os.path.exists(filepath):
            logger.warning(f"File {filepath} not found for decryption.")
            return b""
        try:
            with open(filepath, "rb") as f:
                encrypted_data = f.read()
            
            # If not encrypted (doesn't start with Fernet signature), return raw
            if not encrypted_data.startswith(b"gAAAA"):
                logger.debug(f"File {filepath} is not encrypted. Returning raw bytes.")
                return encrypted_data
                
            decrypted = cls.get_fernet().decrypt(encrypted_data)
            return decrypted
        except Exception as e:
            logger.error(f"Failed to decrypt file {filepath}: {e}")
            return b""

    @classmethod
    def encrypt_string(cls, plaintext: str) -> str:
        """Encrypts a string value."""
        if not plaintext:
            return ""
        try:
            return cls.get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")
        except Exception as e:
            logger.error(f"Failed to encrypt string: {e}")
            return plaintext

    @classmethod
    def decrypt_string(cls, ciphertext: str) -> str:
        """Decrypts a string value. Returns original value if not encrypted."""
        if not ciphertext:
            return ""
        try:
            # Fernet encrypted strings usually start with gAAAA
            if ciphertext.startswith("gAAAA"):
                return cls.get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
            return ciphertext
        except Exception as e:
            logger.debug(f"Decryption failed, returning ciphertext: {e}")
            return ciphertext


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """PBKDF2 password hashing helper."""
    if not salt:
        salt_bytes = secrets.token_bytes(16)
        salt_hex = salt_bytes.hex()
    else:
        salt_hex = salt

    pwd_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        100000
    ).hex()
    return f"pbkdf2_sha256$100000${salt_hex}${pwd_hash}"


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify password against its PBKDF2 hash."""
    if hashed_password.startswith("pbkdf2_sha256$"):
        try:
            parts = hashed_password.split("$")
            iterations = int(parts[1])
            salt_hex = parts[2]
            pwd_hash = parts[3]
            check_hash = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                bytes.fromhex(salt_hex),
                iterations
            ).hex()
            return pwd_hash == check_hash
        except Exception:
            return False
    # Legacy unsalted SHA-256 fallback
    legacy_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
    return legacy_hash == hashed_password


