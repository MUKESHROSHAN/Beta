import os
import tempfile
import pytest
from utils.security import SessionEncryptor

def test_encryption_decryption_flow():
    # Create a temporary file with plain JSON content
    test_content = b'{"cookies": [{"name": "li_at", "value": "xyz123"}], "origins": []}'
    
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp.write(test_content)
        tmp_path = tmp.name
        
    try:
        # Encrypt the file
        success = SessionEncryptor.encrypt_file(tmp_path)
        assert success is True
        
        # Verify the file is actually modified and not starting with raw test_content
        with open(tmp_path, "rb") as f:
            encrypted_content = f.read()
        assert encrypted_content != test_content
        assert encrypted_content.startswith(b"gAAAA")  # Fernet tokens start with gAAAA
        
        # Decrypt file content back to bytes
        decrypted_bytes = SessionEncryptor.decrypt_file_to_bytes(tmp_path)
        assert decrypted_bytes == test_content
        
    finally:
        # Cleanup
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
            
def test_encryption_non_existent_file():
    success = SessionEncryptor.encrypt_file("non_existent_file_path.json")
    assert success is False
    
def test_decryption_non_existent_file():
    decrypted = SessionEncryptor.decrypt_file_to_bytes("non_existent_file_path.json")
    assert decrypted == b""

def test_password_hashing_and_legacy_verification():
    from utils.database import hash_password, verify_password
    import hashlib

    # 1. PBKDF2 hashing
    password = "MySecurePassword123!"
    hashed = hash_password(password)
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password(password, hashed) is True
    assert verify_password("wrong_password", hashed) is False

    # 2. Legacy verification fallback
    legacy_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
    assert verify_password(password, legacy_hash) is True
    assert verify_password("wrong_password", legacy_hash) is False

def test_token_signing_and_verification():
    from api.app import sign_user_id, verify_signed_user_id
    
    user_id = 42
    token = sign_user_id(user_id)
    assert token.startswith("42.")
    
    # Valid verification
    assert verify_signed_user_id(token) == user_id
    
    # Invalid token verification
    assert verify_signed_user_id("42.invalid_signature") is None
    assert verify_signed_user_id("invalid_token") is None
    assert verify_signed_user_id("") is None

