"""
api/services/settings_service.py — User automation settings business logic.

Extracted from api/app.py as part of Phase B decomposition.
Contains get_user_settings (with credentials decryption).
"""

import os
import json
from pathlib import Path

from sqlmodel import Session, select
from loguru import logger

from utils.database import engine, AutomationSettings, PlatformSettings, is_global_headless_enabled
from utils.security import SessionEncryptor

# ---------------------------------------------------------------------------
# Config paths (fallback pre-population for user 1 only)
# ---------------------------------------------------------------------------

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SETTINGS_FILE = ROOT_DIR / "config" / "settings.json"


# ---------------------------------------------------------------------------
# Settings reader
# ---------------------------------------------------------------------------

def get_user_settings(user_id: int) -> dict:
    """
    Load automation settings for a user, creating defaults from settings.json if missing.
    Portal passwords are transparently decrypted before returning.
    """
    with Session(engine) as session:
        settings = session.exec(
            select(AutomationSettings).where(AutomationSettings.user_id == user_id)
        ).first()

        if not settings:
            # Fallback pre-population from settings.json only for user 1
            settings_data: dict = {}
            if user_id == 1 and SETTINGS_FILE.exists():
                try:
                    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                        settings_data = json.load(f)
                except Exception as e:
                    logger.error(f"Error reading settings config: {e}")

            settings = AutomationSettings(
                user_id=user_id,
                headless=settings_data.get("headless", False),
                timeout=settings_data.get("timeout", 30000),
                max_jobs_per_role=settings_data.get("max_jobs_per_role", 20),
                max_applies_per_day=settings_data.get("max_applies_per_day", 25),
                min_score_to_apply=settings_data.get("min_score_to_apply", 50),
                ai_matcher=settings_data.get("ai_matcher", False),
                ai_provider=settings_data.get("ai_provider", "gemini"),
                ai_model=settings_data.get("ai_model", "gemini-3.5-flash"),
                enable_easy_apply=settings_data.get("enable_easy_apply", True),
                enable_notifications=settings_data.get("enable_notifications", False),
                gemini_api_key=os.getenv("GEMINI_API_KEY", "") if user_id == 1 else "",
                openai_api_key=os.getenv("OPENAI_API_KEY", "") if user_id == 1 else "",
                naukri_enable=True,
                naukri_username=os.getenv("NAUKRI_USERNAME", "") if user_id == 1 else "",
                naukri_password=os.getenv("NAUKRI_PASSWORD", "") if user_id == 1 else "",
                linkedin_enable=False,
                linkedin_username=os.getenv("LINKEDIN_USERNAME", "") if user_id == 1 else "",
                linkedin_password=os.getenv("LINKEDIN_PASSWORD", "") if user_id == 1 else "",
                indeed_enable=False,
                indeed_username=os.getenv("INDEED_USERNAME", "") if user_id == 1 else "",
                indeed_password=os.getenv("INDEED_PASSWORD", "") if user_id == 1 else "",
            )
            session.add(settings)
            session.commit()
            session.refresh(settings)

        # Check for Super Admin global platform settings overrides
        p_timeout = session.exec(select(PlatformSettings).where(PlatformSettings.key == "timeout")).first()
        p_max_jobs = session.exec(select(PlatformSettings).where(PlatformSettings.key == "max_jobs_per_role")).first()
        
        timeout_val = settings.timeout
        if p_timeout and p_timeout.value and str(p_timeout.value).strip().isdigit():
            val = int(str(p_timeout.value).strip())
            if val > 0:
                timeout_val = val

        max_jobs_val = settings.max_jobs_per_role
        if p_max_jobs and p_max_jobs.value and str(p_max_jobs.value).strip().isdigit():
            val = int(str(p_max_jobs.value).strip())
            if val > 0:
                max_jobs_val = val

        return {
            "headless": is_global_headless_enabled(),
            "timeout": timeout_val,
            "max_jobs_per_role": max_jobs_val,
            "max_applies_per_day": settings.max_applies_per_day,
            "min_score_to_apply": settings.min_score_to_apply,
            "ai_matcher": settings.ai_matcher,
            "ai_provider": settings.ai_provider,
            "ai_model": settings.ai_model,
            "enable_easy_apply": settings.enable_easy_apply,
            "enable_notifications": settings.enable_notifications,
            # Decrypt API keys or default to plaintext
            "gemini_api_key": SessionEncryptor.decrypt_string(settings.gemini_api_key or ""),
            "openai_api_key": SessionEncryptor.decrypt_string(settings.openai_api_key or ""),
            "naukri_enable": settings.naukri_enable,
            "naukri_username": settings.naukri_username or "",
            # Transparently decrypt portal passwords so the automation layer gets plaintext
            "naukri_password": SessionEncryptor.decrypt_string(settings.naukri_password or ""),
            "linkedin_enable": settings.linkedin_enable,
            "linkedin_username": settings.linkedin_username or "",
            "linkedin_password": SessionEncryptor.decrypt_string(settings.linkedin_password or ""),
            "indeed_enable": settings.indeed_enable,
            "indeed_username": settings.indeed_username or "",
            "indeed_password": SessionEncryptor.decrypt_string(settings.indeed_password or ""),
            "proxy_url": settings.proxy_url or "",
        }
