import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from utils.database import engine, init_db, User, hash_password

@pytest.fixture(autouse=True)
def setup_db():
    from api.app import app
    app.state.limiter.enabled = False
    init_db()
    with Session(engine) as session:
        # Cleanup existing test users if any
        test_users = session.exec(select(User).where(User.username.like("test_beta_%"))).all()
        for u in test_users:
            session.delete(u)
        session.commit()
    yield
    app.state.limiter.enabled = True

def test_password_complexity_and_username_validation():
    from api.app import app
    client = TestClient(app)

    # 1. Too short username
    res = client.post("/api/auth/register", json={"username": "ab", "password": "Password123!"})
    assert res.status_code == 400
    assert "3 and 30 characters" in res.json()["detail"]

    # 2. Invalid username characters
    res = client.post("/api/auth/register", json={"username": "test<script>", "password": "Password123!"})
    assert res.status_code == 400
    assert "only contain letters, numbers" in res.json()["detail"]

    # 3. Weak password (no uppercase)
    res = client.post("/api/auth/register", json={"username": "test_beta_user1", "password": "password123!"})
    assert res.status_code == 400
    assert "uppercase letter" in res.json()["detail"]

    # 4. Weak password (no special char)
    res = client.post("/api/auth/register", json={"username": "test_beta_user1", "password": "Password1234"})
    assert res.status_code == 400
    assert "special character" in res.json()["detail"]

    # 5. Short password
    res = client.post("/api/auth/register", json={"username": "test_beta_user1", "password": "P1!"})
    assert res.status_code == 400
    assert "between 8 and 128" in res.json()["detail"]


def test_beta_registration_code_and_approval_flow():
    from api.app import app
    client = TestClient(app)

    # 1. Register valid user
    reg_res = client.post("/api/auth/register", json={
        "username": "test_beta_user1",
        "password": "StrongPassword123!"
    })
    assert reg_res.status_code == 200
    data = reg_res.json()
    assert data["status"] == "pending_approval"
    beta_code = data["beta_code"]
    assert beta_code.startswith("BETA-")

    # Verify DB state
    with Session(engine) as session:
        u = session.exec(select(User).where(User.username == "test_beta_user1")).first()
        assert u is not None
        assert u.status == "Pending Approval"
        assert u.beta_code == beta_code
        new_uid = u.id

    # 2. Login attempt before approval should be blocked with 403
    login_res = client.post("/api/auth/login", json={
        "username": "test_beta_user1",
        "password": "StrongPassword123!"
    })
    assert login_res.status_code == 403
    assert "pending Super Admin approval" in login_res.json()["detail"]
    assert beta_code in login_res.json()["detail"]

    # 3. Super Admin retrieves pending users
    # Setup admin user session token
    from api.deps import sign_user_id
    with Session(engine) as session:
        admin_user = session.exec(select(User).where(User.role.in_(["Admin", "Super Admin"]))).first()
        if not admin_user:
            admin_user = User(username="test_beta_admin", password=hash_password("AdminPass123!"), role="Super Admin", status="Active")
            session.add(admin_user)
            session.commit()
            session.refresh(admin_user)
        admin_token = sign_user_id(admin_user.id)

    pending_res = client.get("/api/admin/users/pending", headers={"X-User-Id": admin_token})
    assert pending_res.status_code == 200
    pending_list = pending_res.json()
    assert any(p["username"] == "test_beta_user1" for p in pending_list)

    # 4. Super Admin approves user access
    approve_res = client.post(f"/api/admin/users/{new_uid}/approve", headers={"X-User-Id": admin_token})
    assert approve_res.status_code == 200
    assert approve_res.json()["status"] == "success"

    # Verify user is now active in DB
    with Session(engine) as session:
        u = session.get(User, new_uid)
        assert u.status == "Active"
        assert u.approved_by == admin_user.id

    # 5. Login attempt after approval should now succeed
    approved_login = client.post("/api/auth/login", json={
        "username": "test_beta_user1",
        "password": "StrongPassword123!"
    })
    assert approved_login.status_code == 200
    assert approved_login.json()["status"] == "success"
    assert "user_id" in approved_login.json()
