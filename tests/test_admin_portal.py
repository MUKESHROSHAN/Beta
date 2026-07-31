import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from api.app import app, sign_user_id
from utils.database import engine, User, AuditLog, FeatureFlag, PlatformSettings, hash_password

@pytest.fixture
def client():
    return TestClient(app)

@pytest.fixture
def setup_users():
    with Session(engine) as session:
        # Create user
        usr = session.exec(select(User).where(User.username == "test_user_normal")).first()
        if not usr:
            usr = User(username="test_user_normal", password=hash_password("pw"), role="User", plan="Free")
            session.add(usr)
        
        # Create admin
        adm = session.exec(select(User).where(User.username == "test_user_admin")).first()
        if not adm:
            adm = User(username="test_user_admin", password=hash_password("pw"), role="Admin", plan="Professional")
            session.add(adm)

        # Create superadmin
        sadm = session.exec(select(User).where(User.username == "test_user_super")).first()
        if not sadm:
            sadm = User(username="test_user_super", password=hash_password("pw"), role="Super Admin", plan="Enterprise")
            session.add(sadm)
            
        session.commit()
        session.refresh(usr)
        session.refresh(adm)
        session.refresh(sadm)
        return usr, adm, sadm

def test_admin_portal_rbac_isolation(client, setup_users):
    usr, adm, sadm = setup_users
    
    # 1. Normal user tries to access admin profile
    usr_token = sign_user_id(usr.id)
    res = client.get("/api/admin/profile", headers={"X-User-Id": usr_token})
    assert res.status_code == 403
    
    # 2. Normal user tries to access settings
    res = client.get("/api/admin/settings", headers={"X-User-Id": usr_token})
    assert res.status_code == 403
    
    # 3. Admin user accesses admin profile
    adm_token = sign_user_id(adm.id)
    res = client.get("/api/admin/profile", headers={"X-User-Id": adm_token})
    assert res.status_code == 200
    assert res.json()["role"] == "Admin"
    
    # 4. Admin user can fetch settings
    res = client.get("/api/admin/settings", headers={"X-User-Id": adm_token})
    assert res.status_code == 200
    
    # 5. Admin user tries to SAVE settings (forbidden, Super Admin only)
    res = client.post("/api/admin/settings", json={"settings": {}, "flags": {}}, headers={"X-User-Id": adm_token})
    assert res.status_code == 403

def test_super_admin_portal_operations(client, setup_users):
    _, adm, sadm = setup_users
    sadm_token = sign_user_id(sadm.id)
    
    # Super Admin saves settings successfully
    payload = {
        "settings": {
            "ai_provider_priority": '["openai", "gemini"]',
            "test_api_key": "secret_key_123"
        },
        "flags": {
            "maintenance_mode": True,
            "announcements": False
        }
    }
    res = client.post("/api/admin/settings", json=payload, headers={"X-User-Id": sadm_token})
    assert res.status_code == 200
    assert res.json()["status"] == "success"
    
    # Verify settings are saved in DB and test_api_key is encrypted
    with Session(engine) as session:
        setting = session.exec(select(PlatformSettings).where(PlatformSettings.key == "test_api_key")).first()
        assert setting is not None
        assert setting.is_encrypted is True
        assert setting.value != "secret_key_123"  # must be encrypted Fernet string

        flag = session.exec(select(FeatureFlag).where(FeatureFlag.flag_name == "maintenance_mode")).first()
        assert flag is not None
        assert flag.is_enabled is True

def test_audit_logs_query_and_export(client, setup_users):
    _, adm, _ = setup_users
    adm_token = sign_user_id(adm.id)
    
    # Fetch audit logs
    res = client.get("/api/admin/audit-logs", headers={"X-User-Id": adm_token})
    assert res.status_code == 200
    logs = res.json()
    assert len(logs) > 0
    
    # Export audit logs to CSV via query parameters token authentication
    res = client.get(f"/api/admin/audit-logs/export?x-user-id={adm_token}")
    assert res.status_code == 200
    assert res.headers["content-type"] == "text/csv; charset=utf-8"
    assert "Log ID" in res.text
