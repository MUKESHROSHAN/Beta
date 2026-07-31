"""
api/routers/admin/settings.py — Admin system settings, audit logs, and system health endpoints.

Routes: /api/admin/system-health, /api/admin/audit-logs,
        /api/admin/audit-logs/export, /api/admin/settings
"""

import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from utils.database import (
    engine, User, AuditLog, SystemHealth, FeatureFlag, PlatformSettings,
)
from api.deps import get_current_admin, get_current_super_admin, get_current_admin_with_query, invalidate_plans_cache, invalidate_maintenance_cache

router = APIRouter(tags=["Admin"])

# ---------------------------------------------------------------------------
# Request model
# ---------------------------------------------------------------------------

class SaveSettingsRequest(BaseModel):
    settings: Dict[str, Any]
    flags: Dict[str, bool]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/api/admin/system-health")
def get_system_health_analytics(admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        health = session.exec(select(SystemHealth).order_by(SystemHealth.timestamp.desc()).limit(10)).all()
        return [h.model_dump() for h in health]


@router.get("/api/admin/audit-logs")
def get_admin_audit_logs(
    search: Optional[str] = None,
    action: Optional[str] = None,
    user_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 100,
    admin: User = Depends(get_current_admin),
):
    with Session(engine) as session:
        statement = select(AuditLog).order_by(AuditLog.timestamp.desc())
        if search:
            statement = statement.where(
                (AuditLog.details.like(f"%{search}%")) |
                (AuditLog.action.like(f"%{search}%")) |
                (AuditLog.ip_address.like(f"%{search}%"))
            )
        if action:
            statement = statement.where(AuditLog.action == action)
        if user_id:
            statement = statement.where(AuditLog.user_id == user_id)
        
        # Apply pagination (offset and limit)
        statement = statement.offset(skip).limit(limit)
        logs = session.exec(statement).all()
        return [l.model_dump() for l in logs]


@router.get("/api/admin/audit-logs/export")
def export_audit_logs(admin: User = Depends(get_current_admin_with_query)):
    # Fix #6: Stream in batches to avoid loading the entire audit log table into memory
    def _generate_csv():
        header = ["Log ID", "User ID", "Action", "Details", "IP Address", "Timestamp"]
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(header)
        yield output.getvalue().encode("utf-8")

        with Session(engine) as session:
            for log in session.exec(
                select(AuditLog).order_by(AuditLog.timestamp.desc())
            ).yield_per(500):
                output = io.StringIO()
                writer = csv.writer(output)
                writer.writerow([log.id, log.user_id, log.action, log.details, log.ip_address, log.timestamp.isoformat()])
                yield output.getvalue().encode("utf-8")

    return StreamingResponse(
        _generate_csv(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=questforge_audit_logs.csv"},
    )


@router.get("/api/admin/settings")
def get_admin_settings(admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        flags = session.exec(select(FeatureFlag)).all()
        settings = session.exec(select(PlatformSettings)).all()
        settings_dict = {}
        for s in settings:
            val = s.value
            if s.is_encrypted:
                from utils.security import SessionEncryptor
                val = SessionEncryptor.decrypt_string(s.value)
            settings_dict[s.key] = val
        if "timeout" not in settings_dict or not settings_dict["timeout"]:
            settings_dict["timeout"] = "30000"
        if "max_jobs_per_role" not in settings_dict or not settings_dict["max_jobs_per_role"]:
            settings_dict["max_jobs_per_role"] = "20"
        return {
            "flags": {f.flag_name: f.is_enabled for f in flags},
            "settings": settings_dict,
        }


@router.post("/api/admin/settings")
def save_admin_settings(data: SaveSettingsRequest, super_admin: User = Depends(get_current_super_admin)):
    with Session(engine) as session:
        for name, enabled in data.flags.items():
            flag = session.exec(select(FeatureFlag).where(FeatureFlag.flag_name == name)).first()
            if not flag:
                flag = FeatureFlag(flag_name=name)
            flag.is_enabled = enabled
            flag.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
            session.add(flag)

        for key, val in data.settings.items():
            setting = session.exec(select(PlatformSettings).where(PlatformSettings.key == key)).first()
            if not setting:
                setting = PlatformSettings(key=key, value="")
            is_sens = any(s in key.lower() for s in ["key", "secret", "password", "token"])
            val_str = str(val).strip() if val is not None else ""
            if is_sens:
                # If value is empty or placeholder and setting already has value, don't overwrite with blank
                if (not val_str or val_str.startswith("••")) and setting.value:
                    continue
                from utils.security import SessionEncryptor
                setting.value = SessionEncryptor.encrypt_string(val_str)
                setting.is_encrypted = True
            else:
                setting.value = val_str
                setting.is_encrypted = False
            setting.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
            session.add(setting)

        session.add(AuditLog(user_id=super_admin.id, action="System Settings Saved", details=f"Super Admin {super_admin.username} updated global configurations and feature flags."))
        session.commit()
        # Evict cached subscription_plans so next plan-limit check reads fresh config
        invalidate_plans_cache()
        # Immediately evict cached maintenance flag so users feel the toggle instantly
        invalidate_maintenance_cache()
        return {"status": "success", "message": "Settings and feature flags saved successfully."}
