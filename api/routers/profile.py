"""
api/routers/profile.py — User profile, settings, and credentials endpoints.

Routes: /api/profile, /api/settings, /api/credentials
"""

from typing import Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select
from loguru import logger

from utils.database import engine, AutomationSettings
from utils.security import SessionEncryptor
from utils.database import save_user_settings
from api.deps import get_current_user_id
from api.services.profile_service import get_user_profile, save_user_profile
from api.services.settings_service import get_user_settings

router = APIRouter(tags=["Profile"])

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class ProfileUpdate(BaseModel):
    profile: Dict[str, Any]

class SettingsUpdate(BaseModel):
    settings: Dict[str, Any]

class CredentialsUpdate(BaseModel):
    naukri_enable: bool
    naukri_username: str = ""
    naukri_password: str = ""
    linkedin_enable: bool = False
    linkedin_username: str = ""
    linkedin_password: str = ""
    indeed_enable: bool = False
    indeed_username: str = ""
    indeed_password: str = ""
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/api/profile")
def get_profile(user_id: int = Depends(get_current_user_id)):
    """Retrieve resume details and work history from the database for the active user."""
    return get_user_profile(user_id)


@router.post("/api/profile")
def update_profile(data: ProfileUpdate, user_id: int = Depends(get_current_user_id)):
    """Save user manual edits to database."""
    try:
        save_user_profile(user_id, data.profile)
        logger.info(f"Updated profile details in database for user ID {user_id}.")
        return {"status": "success", "message": "Profile updated successfully."}
    except Exception as e:
        logger.error(f"Failed to update profile: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/settings")
def get_settings(user_id: int = Depends(get_current_user_id)):
    """Retrieve settings from the database for the active user."""
    return get_user_settings(user_id)


@router.post("/api/settings")
def update_settings(data: SettingsUpdate, user_id: int = Depends(get_current_user_id)):
    """Save settings database records."""
    try:
        settings_dict = data.settings
        # Auto-detect provider based on which API key is present
        gemini_key = str(settings_dict.get("gemini_api_key", "") or "").strip()
        openai_key = str(settings_dict.get("openai_api_key", "") or "").strip()

        has_gemini = bool(gemini_key) and not (gemini_key.startswith("*") or gemini_key.startswith("•"))
        has_openai = bool(openai_key) and not (openai_key.startswith("*") or openai_key.startswith("•"))

        with Session(engine) as session:
            db_s = session.exec(select(AutomationSettings).where(AutomationSettings.user_id == user_id)).first()
            if db_s:
                if not has_gemini and db_s.gemini_api_key:
                    has_gemini = True
                if not has_openai and db_s.openai_api_key:
                    has_openai = True

        if has_openai and not has_gemini:
            settings_dict["ai_provider"] = "openai"
            settings_dict["ai_model"] = "gpt-4o-mini"
        else:
            settings_dict["ai_provider"] = "gemini"
            settings_dict["ai_model"] = "gemini-3.5-flash"

        save_user_settings(user_id, settings_dict)
        logger.info(f"Updated automation settings in database for user ID {user_id}.")
        return {"status": "success", "message": "Settings updated successfully."}
    except Exception as e:
        logger.error(f"Failed to update settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/credentials")
def get_credentials(user_id: int = Depends(get_current_user_id)):
    """Retrieve portal credentials database status."""
    with Session(engine) as session:
        settings = session.exec(
            select(AutomationSettings).where(AutomationSettings.user_id == user_id)
        ).first()
        if not settings:
            return {
                "naukri_enable": True, "naukri_username": "", "naukri_has_password": False,
                "linkedin_enable": False, "linkedin_username": "", "linkedin_has_password": False,
                "indeed_enable": False, "indeed_username": "", "indeed_has_password": False,
                "gemini_api_key": "", "openai_api_key": "",
            }
        return {
            "naukri_enable": settings.naukri_enable,
            "naukri_username": settings.naukri_username or "",
            "naukri_has_password": bool(settings.naukri_password),
            "linkedin_enable": settings.linkedin_enable,
            "linkedin_username": settings.linkedin_username or "",
            "linkedin_has_password": bool(settings.linkedin_password),
            "indeed_enable": False,
            "indeed_username": "",
            "indeed_has_password": False,
            # Mask AI API keys — never return full plaintext key to frontend
            "gemini_api_key": "••••••••" if settings.gemini_api_key else "",
            "openai_api_key": "••••••••" if settings.openai_api_key else "",
        }


@router.post("/api/credentials")
def update_credentials(data: CredentialsUpdate, user_id: int = Depends(get_current_user_id)):
    """Update credentials inside settings database record. Passwords are encrypted at rest."""
    try:
        with Session(engine) as session:
            settings = session.exec(
                select(AutomationSettings).where(AutomationSettings.user_id == user_id)
            ).first()
            if not settings:
                settings = AutomationSettings(user_id=user_id)

            settings.naukri_enable = data.naukri_enable
            settings.naukri_username = data.naukri_username
            if data.naukri_password and not (data.naukri_password.startswith("•") or data.naukri_password.startswith("*")):
                settings.naukri_password = SessionEncryptor.encrypt_string(data.naukri_password)

            settings.linkedin_enable = data.linkedin_enable
            settings.linkedin_username = data.linkedin_username
            if data.linkedin_password and not (data.linkedin_password.startswith("•") or data.linkedin_password.startswith("*")):
                settings.linkedin_password = SessionEncryptor.encrypt_string(data.linkedin_password)

            settings.indeed_enable = False
            settings.indeed_username = ""
            settings.indeed_password = ""

            if data.gemini_api_key is not None:
                g_val = data.gemini_api_key.strip()
                if g_val and not (g_val.startswith("•") or g_val.startswith("*")):
                    settings.gemini_api_key = SessionEncryptor.encrypt_string(g_val)
                elif not g_val:
                    settings.gemini_api_key = ""

            if data.openai_api_key is not None:
                o_val = data.openai_api_key.strip()
                if o_val and not (o_val.startswith("•") or o_val.startswith("*")):
                    settings.openai_api_key = SessionEncryptor.encrypt_string(o_val)
                elif not o_val:
                    settings.openai_api_key = ""

            session.add(settings)
            session.commit()

        logger.info(f"Updated portal credentials (encrypted at rest) for user ID {user_id}.")
        return {"status": "success", "message": "Credentials updated successfully."}
    except Exception as e:
        logger.error(f"Failed to update credentials: {e}")
        raise HTTPException(status_code=500, detail=str(e))
