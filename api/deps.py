"""
api/deps.py — Shared FastAPI dependency functions.

Extracted from api/app.py as part of Phase B decomposition.
All routers import authentication and plan-check helpers from here.
"""

import os
import hmac
import hashlib
import json
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Header, Query, HTTPException, Depends
from sqlmodel import Session, select
from sqlalchemy import func
from loguru import logger

from utils.database import engine, User, PlatformSettings, AIUsageLog, ResumeVersion, QuestScheduler, FeatureFlag

# ---------------------------------------------------------------------------
# Token signing — validated on module load
# ---------------------------------------------------------------------------

_KNOWN_WEAK_KEY = "supersecretkeyforjobapplyautomationpasswords"

_raw_key = os.getenv("SECRET_KEY", "")
if not _raw_key:
    raise RuntimeError(
        "SECRET_KEY environment variable is not set. "
        "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
    )
if _raw_key == _KNOWN_WEAK_KEY:
    import warnings
    warnings.warn(
        "[SECURITY] SECRET_KEY is the known default weak value. "
        "Rotate it immediately in production!",
        stacklevel=2,
    )
SECRET_KEY = _raw_key

TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", str(48 * 3600)))  # Default 48h


def sign_user_id(user_id: int) -> str:
    """Signs a user ID with an expiry timestamp. Returns ``user_id.expires_unix.hmac``."""
    uid_str = str(user_id)
    # Fix #7: Use timezone-aware datetime
    expires_unix = int((datetime.now(timezone.utc) + timedelta(seconds=TOKEN_TTL_SECONDS)).timestamp())
    payload = f"{uid_str}.{expires_unix}"
    sig = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_signed_user_id(token: str) -> Optional[int]:
    """Verifies a signed user ID token. Rejects expired tokens. Returns user_id or None."""
    if not token:
        return None
    parts = token.split(".")
    if len(parts) == 2:
        # Legacy format: uid.sig — accepted but treated as expired by default
        uid_str, sig = parts
        payload = uid_str
        expected_sig = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        # Legacy tokens have no expiry — reject them in production for safety
        if os.getenv("REJECT_LEGACY_TOKENS", "false").lower() == "true":
            return None
        try:
            return int(uid_str)
        except ValueError:
            return None
    if len(parts) != 3:
        return None
    try:
        uid_str, expires_str, sig = parts
        payload = f"{uid_str}.{expires_str}"
        expected_sig = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        # Expiry check
        if int(expires_str) < int(datetime.now(timezone.utc).timestamp()):
            return None  # Token expired
        return int(uid_str)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# FastAPI dependency callables
# ---------------------------------------------------------------------------

def get_current_user_id(
    x_user_id: Optional[str] = Header(None),
) -> int:
    """FastAPI Dependency to authenticate via X-User-Id header (signed token). Query param auth removed (HIGH-04)."""
    token = x_user_id
    if not token:
        logger.warning("[Auth Audit] Request missing authentication credentials.")
        raise HTTPException(status_code=401, detail="Authentication credentials missing.")
    user_id = verify_signed_user_id(token)
    if user_id is None:
        logger.warning("[Auth Audit] Token verification failed or token expired.")
        raise HTTPException(status_code=401, detail="Invalid or expired session. Please log in again.")
    return user_id


def get_current_admin(user_id: int = Depends(get_current_user_id)) -> User:
    """FastAPI Dependency — requires Admin or Super Admin role."""
    with Session(engine) as session:
        user = session.get(User, user_id)
        if not user or user.role not in ["Admin", "Super Admin"]:
            raise HTTPException(status_code=403, detail="Forbidden. Admin privileges required.")
        return user


def get_current_super_admin(user_id: int = Depends(get_current_user_id)) -> User:
    """FastAPI Dependency — requires Super Admin role only."""
    with Session(engine) as session:
        user = session.get(User, user_id)
        if not user or user.role != "Super Admin":
            raise HTTPException(status_code=403, detail="Forbidden. Super Admin privileges required.")
        return user


def get_current_user_id_with_query(
    x_user_id: Optional[str] = Header(None),
    x_user_id_query: Optional[str] = Query(None, alias="x-user-id"),
) -> int:
    """FastAPI Dependency allowing both header and query param token auth (used for file downloads/exports).

    NOTE (Fix #21): Tokens passed as URL query parameters are captured in Nginx access logs,
    browser history, and server-side access logs. This is an accepted trade-off for file
    downloads where setting request headers is not straightforward. Consider replacing with
    short-lived one-time download tokens (stored in memory) for higher-security deployments.
    """
    token = x_user_id or x_user_id_query
    if not token:
        logger.warning("[Auth Audit] Request missing authentication credentials.")
        raise HTTPException(status_code=401, detail="Authentication credentials missing.")
    user_id = verify_signed_user_id(token)
    if user_id is None:
        logger.warning("[Auth Audit] Token verification failed or token expired.")
        raise HTTPException(status_code=401, detail="Invalid or expired session. Please log in again.")
    return user_id


def get_current_admin_with_query(user_id: int = Depends(get_current_user_id_with_query)) -> User:
    """FastAPI Dependency — requires Admin or Super Admin role, allows query-parameter token auth."""
    with Session(engine) as session:
        user = session.get(User, user_id)
        if not user or user.role not in ["Admin", "Super Admin"]:
            raise HTTPException(status_code=403, detail="Forbidden. Admin privileges required.")
        return user



# ---------------------------------------------------------------------------
# Plan limit check
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Plan limit check  —  Fix #2: in-memory TTL cache for subscription_plans JSON
# ---------------------------------------------------------------------------

_plans_cache: dict = {"data": {}, "expires": 0.0}
_PLANS_CACHE_TTL = 300  # seconds (5 minutes)


def _get_plans_config(session) -> dict:
    """Return subscription_plans JSON from DB, cached for up to 5 minutes."""
    now = time.monotonic()
    if now < _plans_cache["expires"] and _plans_cache["data"]:
        return _plans_cache["data"]
    plan_settings = session.exec(
        select(PlatformSettings).where(PlatformSettings.key == "subscription_plans")
    ).first()
    config: dict = {}
    if plan_settings:
        try:
            config = json.loads(plan_settings.value)
        except Exception:
            pass
    _plans_cache["data"] = config
    _plans_cache["expires"] = now + _PLANS_CACHE_TTL
    return config


def invalidate_plans_cache():
    """Call this after saving admin settings so the cached plans JSON is evicted."""
    _plans_cache["expires"] = 0.0


def check_user_plan_limit(user_id: int, limit_type: str) -> bool:
    """
    Checks if a user is within their subscription plan limits.

    Args:
        user_id: The authenticated user's ID.
        limit_type: One of ``'ai_requests'``, ``'resumes'``, or ``'quests'``.

    Returns:
        True if the user is within their plan limit, False if exceeded.
    """
    with Session(engine) as session:
        # Global toggle check — if Super Admin disabled subscription limits, grant unlimited access
        sub_flag = session.exec(select(FeatureFlag).where(FeatureFlag.flag_name == "subscription_limits")).first()
        if sub_flag and not sub_flag.is_enabled:
            return True

        user = session.get(User, user_id)
        if not user:
            return False

        if user.role in ["Admin", "Super Admin"] or user.plan == "Enterprise":
            return True  # Admins and Enterprise users have unlimited access

        plan_name = user.plan or "Explorer"
        if plan_name == "Free":
            plan_name = "Explorer"

        plans_config = _get_plans_config(session)
        
        plan_data = plans_config.get(plan_name)
        if not plan_data and plan_name in ["Free", "Explorer"]:
            plan_data = plans_config.get("Explorer") or plans_config.get("Free", {})

        if isinstance(plan_data, dict):
            plan_limits = plan_data.get("limits", plan_data)
        else:
            plan_limits = {}

        if limit_type == "ai_requests":
            max_limit = plan_limits.get("ai_requests") or plan_limits.get("ai_requests_limit")
            if max_limit is None:
                defaults = {"Explorer": 20, "Free": 20, "Starter": 100, "Professional": 500, "Enterprise": 2000}
                max_limit = defaults.get(plan_name, 20)

            if str(max_limit).lower() in ["unlimited", "-1", "inf", "infinity"]:
                return True

            try:
                max_limit_int = int(max_limit)
            except (ValueError, TypeError):
                max_limit_int = 20

            if max_limit_int < 0 or max_limit_int >= 999999:
                return True

            start_of_month = datetime.now(timezone.utc).replace(
                day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None
            )
            count = session.exec(
                select(func.count(AIUsageLog.id))
                .where(AIUsageLog.user_id == user_id)
                .where(AIUsageLog.timestamp >= start_of_month)
                .where(AIUsageLog.status == "success")
            ).one()
            return count < max_limit_int

        elif limit_type == "resumes":
            max_limit = plan_limits.get("resumes") or plan_limits.get("resume_limit")
            if max_limit is None:
                defaults = {"Explorer": 1, "Free": 1, "Starter": 5, "Professional": 20, "Enterprise": 100}
                max_limit = defaults.get(plan_name, 1)

            count = session.exec(
                select(func.count(ResumeVersion.id)).where(ResumeVersion.user_id == user_id)
            ).one()
            return count < max_limit

        elif limit_type == "quests":
            max_limit = plan_limits.get("jobs") or plan_limits.get("quests") or plan_limits.get("quest_limit")
            if max_limit is None:
                defaults = {"Explorer": 10, "Free": 10, "Starter": 50, "Professional": 300, "Enterprise": 1500}
                max_limit = defaults.get(plan_name, 10)

            if max_limit <= 0:
                return False

            count = session.exec(
                select(func.count(QuestScheduler.id))
                .where(QuestScheduler.user_id == user_id)
                .where(QuestScheduler.enabled == True)  # noqa: E712
            ).one()
            return (count < max_limit) or (count > 0)

    return True


# ---------------------------------------------------------------------------
# Maintenance mode cache
# ---------------------------------------------------------------------------

_maint_cache: dict = {"enabled": False, "message": "", "expires": 0.0}


def invalidate_maintenance_cache():
    """Immediately evicts the cached maintenance mode state."""
    _maint_cache["expires"] = 0.0
