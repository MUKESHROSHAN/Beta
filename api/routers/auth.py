"""
api/routers/auth.py — Authentication endpoints.

Routes: /api/auth/register, /api/auth/login, /api/auth/config,
        /api/auth/google, /api/auth/google-demo, /api/auth/delete
"""

import os
import re
import asyncio
import shutil
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session, select, delete
from loguru import logger
from datetime import datetime, timedelta, timezone

from utils.database import (
    engine, init_db, User, ResumeProfile, WorkExperience, UserResume,
    Application, AutomationSettings, QuestScheduler,
    hash_password, verify_password, AuditLog,
)
from api.deps import sign_user_id, get_current_user_id
from api.services.profile_service import get_user_profile
from api.services.settings_service import get_user_settings
from core.state import AutomationStateManager

# Import limiter from app (set up there with SlowAPIMiddleware)
from api.app import limiter

router = APIRouter(tags=["Auth"])

# ---------------------------------------------------------------------------
# Security constants
# ---------------------------------------------------------------------------

MAX_FAILED_ATTEMPTS = 10
LOCKOUT_MINUTES = 15
_IP_RE = re.compile(r'^(\d{1,3}\.){3}\d{1,3}$|^[0-9a-fA-F:]+$')  # IPv4 or IPv6


def _extract_client_ip(request: Request) -> str:
    """Safely extract client IP from headers. Validates against IPv4/IPv6 regex."""
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        candidate = forwarded_for.split(",")[0].strip()
        # Strip non-printable characters
        candidate = re.sub(r'[^\x20-\x7E]', '', candidate)
        if _IP_RE.match(candidate):
            return candidate
    # Fall back to direct connection IP
    if request.client:
        return request.client.host or "unknown"
    return "unknown"

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    username: str
    password: str

class LoginRequest(BaseModel):
    username: str
    password: str

class GoogleLoginRequest(BaseModel):
    credential: str

class GoogleDemoRequest(BaseModel):
    email: str
    name: Optional[str] = "Demo Google User"


# ---------------------------------------------------------------------------
# Helpers used only in this module
# ---------------------------------------------------------------------------

from pathlib import Path
ROOT_DIR = Path(__file__).resolve().parent.parent.parent


async def run_pipeline_wrapper(user_id: int):
    """Thin async wrapper used for post-login immediate run."""
    from run_pipeline import run_realtime_pipeline
    from api.services.settings_service import get_user_settings as _get_settings
    settings = _get_settings(user_id)
    await asyncio.to_thread(run_realtime_pipeline, user_id, settings)


import secrets
from sqlalchemy import func

def validate_username_security(username: str) -> str:
    """Sanitizes and enforces strict format rules on username."""
    if not username:
        raise HTTPException(status_code=400, detail="Username is required.")
    clean = username.strip()
    if len(clean) < 3 or len(clean) > 30:
        raise HTTPException(status_code=400, detail="Username must be between 3 and 30 characters long.")
    if not re.match(r"^[a-zA-Z0-9_-]+$", clean):
        raise HTTPException(status_code=400, detail="Username can only contain letters, numbers, underscores, and hyphens.")
    return clean

def validate_password_complexity(password: str):
    """Enforces strong password policy (length, uppercase, lowercase, digit, special char)."""
    if not password or len(password) < 8 or len(password) > 128:
        raise HTTPException(status_code=400, detail="Password must be between 8 and 128 characters long.")
    if not re.search(r"[A-Z]", password):
        raise HTTPException(status_code=400, detail="Password must contain at least one uppercase letter (A-Z).")
    if not re.search(r"[a-z]", password):
        raise HTTPException(status_code=400, detail="Password must contain at least one lowercase letter (a-z).")
    if not re.search(r"[0-9]", password):
        raise HTTPException(status_code=400, detail="Password must contain at least one numeric digit (0-9).")
    if not re.search(r"[!@#$%^&*()_+\-=\[\]{}|;:,.<>?]", password):
        raise HTTPException(status_code=400, detail="Password must contain at least one special character (!@#$%^&*...).")

def generate_beta_activation_code() -> str:
    """Generates a high-entropy cryptographically secure Beta Access Code."""
    return f"BETA-{secrets.token_hex(4).upper()}"


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/api/auth/register")
@limiter.limit("3/minute")
def register(request: Request, data: RegisterRequest):
    """Register a new dashboard user with security validation and Beta Code generation."""
    clean_username = validate_username_security(data.username)
    validate_password_complexity(data.password)

    logger.info(f"[Auth Audit] Register attempt for username: '{clean_username}'")
    init_db()
    with Session(engine) as session:
        existing = session.exec(
            select(User).where(func.lower(User.username) == clean_username.lower())
        ).first()
        if existing:
            logger.warning(f"[Auth Audit] Register failed: Username '{clean_username}' is already taken.")
            raise HTTPException(status_code=400, detail="Username is already taken.")

        beta_code = generate_beta_activation_code()
        hashed = hash_password(data.password)
        new_user = User(
            username=clean_username,
            password=hashed,
            status="Pending Approval",
            beta_code=beta_code,
        )
        session.add(new_user)
        session.commit()
        session.refresh(new_user)
        logger.info(f"[Auth Audit] Created user '{new_user.username}' (ID: {new_user.id}, Beta Code: {beta_code}, Status: Pending Approval).")

        # Automatically generate default settings and profile for new user
        get_user_profile(new_user.id)
        get_user_settings(new_user.id)

        client_ip = request.client.host if request.client else "Unknown"
        session.add(AuditLog(
            user_id=new_user.id,
            action="User Registered",
            details=f"User {new_user.username} registered with Beta Code {beta_code}. Status: Pending Approval.",
            ip_address=client_ip
        ))
        session.commit()

        return {
            "status": "pending_approval",
            "message": f"Account created successfully! Your Beta Approval Code is {beta_code}. Please request a Super Admin to approve your account.",
            "beta_code": beta_code,
            "username": new_user.username,
        }


@router.post("/api/auth/login")
@limiter.limit("10/minute")
async def login(request: Request, data: LoginRequest):
    """Authenticate and log in dashboard user."""
    logger.info(f"[Auth Audit] Login attempt for username: '{data.username}'")
    init_db()
    with Session(engine) as session:
        user = session.exec(select(User).where(User.username == data.username)).first()

        if not user:
            logger.warning(f"[Auth Audit] Login failed: User '{data.username}' not found.")
            raise HTTPException(status_code=401, detail="Invalid username or password.")

        # Account lockout check
        if user.locked_until and user.locked_until > datetime.utcnow():
            remaining = int((user.locked_until - datetime.utcnow()).total_seconds() / 60) + 1
            logger.warning(f"[Auth Audit] Login blocked for '{data.username}': account locked for {remaining}m.")
            raise HTTPException(
                status_code=429,
                detail=f"Account temporarily locked due to repeated failed logins. Try again in {remaining} minute(s)."
            )

        if not verify_password(data.password, user.password):
            # Increment failed attempts, apply lockout if threshold reached
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                user.locked_until = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=LOCKOUT_MINUTES)
                session.add(user)
                session.commit()
                logger.warning(f"[Auth Audit] Account '{data.username}' locked after {MAX_FAILED_ATTEMPTS} failed attempts.")
                raise HTTPException(
                    status_code=429,
                    detail=f"Account locked for {LOCKOUT_MINUTES} minutes after too many failed login attempts."
                )
            session.add(user)
            session.commit()
            logger.warning(f"[Auth Audit] Login failed: Password mismatch for '{data.username}' (attempt {user.failed_login_attempts}).")
            raise HTTPException(status_code=401, detail="Invalid username or password.")

        # Check Beta approval status
        if user.status == "Pending Approval":
            logger.warning(f"[Auth Audit] Login blocked for '{user.username}': Account pending approval. Beta Code: {user.beta_code}")
            raise HTTPException(
                status_code=403,
                detail=f"Your account is pending Super Admin approval. Your Beta Approval Code is {user.beta_code or 'N/A'}. Please contact your administrator."
            )
        elif user.status == "Suspended":
            logger.warning(f"[Auth Audit] Login blocked for '{user.username}': Account suspended.")
            raise HTTPException(status_code=403, detail="Your account has been suspended. Please contact support.")

        # Successful login — reset lockout counters
        user.failed_login_attempts = 0
        user.locked_until = None
        token = sign_user_id(user.id)
        logger.info(f"[Auth Audit] Login successful for '{user.username}' (ID: {user.id}).")

        try:
            # Fix #7: Replace utcnow()
            user.last_login = datetime.now(timezone.utc).replace(tzinfo=None)
            session.add(user)
            audit_action = "Admin Login" if user.role in ["Admin", "Super Admin"] else "User Login"
            audit_details = f"User {user.username} successfully logged in with role {user.role}."
            client_ip = _extract_client_ip(request)
            session.add(AuditLog(user_id=user.id, action=audit_action, details=audit_details, ip_address=client_ip))
            session.commit()
        except Exception as e:
            logger.warning(f"Failed to record login audit: {e}")

        # Trigger immediate run if configured
        sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user.id)).first()
        if sched and sched.run_immediately_after_login:
            state = AutomationStateManager.get_state(user.id)
            if not state.is_running:
                logger.info(f"Triggering background automation immediately after login for user ID {user.id}")
                state.logs = []
                state.log_counter = 0
                loop = asyncio.get_event_loop()

                async def run_with_delay(delay: float):
                    await asyncio.sleep(delay)
                    await run_pipeline_wrapper(user.id)

                state.task = loop.create_task(run_with_delay(0.5))

        return {"status": "success", "user_id": token, "username": user.username}


@router.get("/api/auth/config")
def get_auth_config():
    """Retrieve auth config, primarily the Google client ID if set."""
    return {"google_client_id": os.getenv("GOOGLE_CLIENT_ID", "")}


@router.post("/api/auth/google")
def google_login(data: GoogleLoginRequest):
    """Authenticate or register user via Google ID Token."""
    id_token_str = data.credential
    email = None
    name = ""

    # Fix #3: Use google-auth library for local JWT verification (no SSRF, no round-trip).
    # Falls back to the tokeninfo endpoint if google-auth is not installed.
    try:
        from google.oauth2 import id_token as google_id_token
        from google.auth.transport import requests as google_requests
        client_id = os.getenv("GOOGLE_CLIENT_ID")
        if not client_id:
            raise ImportError("GOOGLE_CLIENT_ID not set, falling back")
        token_info = google_id_token.verify_oauth2_token(
            id_token_str,
            google_requests.Request(),
            client_id,
        )
        email = token_info.get("email")
        name = token_info.get("name", "")
    except ImportError:
        # Fallback: tokeninfo endpoint (acceptable when google-auth not installed)
        import requests as _requests
        try:
            response = _requests.get(
                f"https://oauth2.googleapis.com/tokeninfo?id_token={id_token_str}", timeout=10
            )
            if response.status_code != 200:
                raise HTTPException(status_code=401, detail="Invalid Google credential.")
            token_info = response.json()
            client_id = os.getenv("GOOGLE_CLIENT_ID")
            if client_id and token_info.get("aud") != client_id:
                raise HTTPException(status_code=401, detail="Audience mismatch.")
            email = token_info.get("email")
            name = token_info.get("name", "")
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error during Google authentication (fallback): {e}")
            raise HTTPException(status_code=401, detail=f"Google authentication failed: {str(e)}")
    except Exception as e:
        logger.error(f"Error during Google ID token verification: {e}")
        raise HTTPException(status_code=401, detail=f"Google authentication failed: {str(e)}")

    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Email not provided by Google.")

    init_db()
    with Session(engine) as session:
        user = session.exec(select(User).where(User.username == email)).first()
        if not user:
            placeholder_pass = hash_password(f"GOOGLE_OAUTH_PLACEHOLDER_{email}")
            user = User(username=email, password=placeholder_pass)
            session.add(user)
            session.commit()
            session.refresh(user)

            profile = session.exec(select(ResumeProfile).where(ResumeProfile.user_id == user.id)).first()
            if not profile:
                first_name = token_info.get("given_name", name.split(" ")[0] if name else "")
                last_name = token_info.get("family_name", " ".join(name.split(" ")[1:]) if name and len(name.split(" ")) > 1 else "")
                session.add(ResumeProfile(
                    user_id=user.id, first_name=first_name, last_name=last_name, email=email,
                    mobile="", current_location="", notes="", certifications="", languages="",
                ))
                session.commit()
            get_user_settings(user.id)

        token = sign_user_id(user.id)
        return {"status": "success", "user_id": token, "username": user.username}


@router.post("/api/auth/google-demo")
def google_demo_login(data: GoogleDemoRequest):
    """Simulate Google Login — DEMO MODE ONLY. Disabled in production."""
    if os.getenv("DEMO_MODE", "").lower() != "true":
        raise HTTPException(
            status_code=403,
            detail="Demo login is disabled. Set DEMO_MODE=true to enable in development environments only."
        )

    email = data.email.strip()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Invalid email address for demo.")

    init_db()
    with Session(engine) as session:
        user = session.exec(select(User).where(User.username == email)).first()
        if not user:
            placeholder_pass = hash_password(f"GOOGLE_OAUTH_PLACEHOLDER_{email}")
            user = User(username=email, password=placeholder_pass)
            session.add(user)
            session.commit()
            session.refresh(user)

            parts = email.split("@")[0].split(".")
            first_name = parts[0].capitalize()
            last_name = parts[1].capitalize() if len(parts) > 1 else "User"
            session.add(ResumeProfile(
                user_id=user.id, first_name=first_name, last_name=last_name, email=email,
                mobile="", current_location="", notes="", certifications="", languages="",
            ))
            session.commit()
            get_user_settings(user.id)

        token = sign_user_id(user.id)
        return {"status": "success", "user_id": token, "username": user.username}


@router.post("/api/auth/delete")
def delete_account(user_id: int = Depends(get_current_user_id)):
    """Permanently delete user account and all associated database records and files."""
    try:
        from utils.database import JobRepository
        JobRepository.delete_user_data(user_id)

        resumes_dir = ROOT_DIR / "data" / "resumes" / str(user_id)
        if resumes_dir.exists():
            shutil.rmtree(resumes_dir, ignore_errors=True)

        user_data_dir = ROOT_DIR / "data" / str(user_id)
        if user_data_dir.exists():
            shutil.rmtree(user_data_dir, ignore_errors=True)

        logger.info(f"User ID {user_id} and all related records were deleted.")
        return {"status": "success", "message": "Account and all associated records deleted successfully."}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting user account {user_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
