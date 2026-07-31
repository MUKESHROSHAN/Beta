"""
api/routers/admin/users.py — Admin user management endpoints.

Routes: /api/admin/users, /api/admin/users/{uid},
        /api/admin/users/{uid}/status, /api/admin/users/{uid}/role,
        /api/admin/users/{uid}/plan, /api/admin/users/{uid}/reset-password,
        DELETE /api/admin/users/{uid}
"""

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, select
from sqlalchemy import func, text

from utils.database import (
    engine, User, ResumeProfile, ResumeVersion, CoverLetterRecord,
    QuestScheduler, QuestExecutionHistory, Application, AIUsageLog,
    PaymentHistory, AuditLog, Subscription, hash_password,
)
from api.deps import get_current_admin, get_current_super_admin

router = APIRouter(tags=["Admin"])

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class UpdateStatusRequest(BaseModel):
    status: str

class UpdateRoleRequest(BaseModel):
    role: str

class UpdatePlanRequest(BaseModel):
    plan: str

class ResetPasswordRequest(BaseModel):
    password: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/api/admin/users")
def get_admin_users(
    search: Optional[str] = None,
    role: Optional[str] = None,
    admin: User = Depends(get_current_admin),
):
    with Session(engine) as session:
        # Correlated subqueries to avoid N+1 query loops
        resume_count_sub = select(func.count(ResumeVersion.id)).where(ResumeVersion.user_id == User.id).scalar_subquery()
        job_count_sub = select(func.count(Application.id)).where(Application.user_id == User.id).scalar_subquery()
        last_quest_sub = select(func.max(QuestExecutionHistory.started_at)).where(QuestExecutionHistory.user_id == User.id).scalar_subquery()
        
        statement = select(User, resume_count_sub, job_count_sub, last_quest_sub)
        if search:
            statement = statement.where(User.username.like(f"%{search}%"))
        if role:
            statement = statement.where(User.role == role)
            
        results = session.exec(statement).all()

        user_list = []
        for u, resumes, jobs, last_quest_val in results:
            if isinstance(last_quest_val, datetime):
                last_quest = last_quest_val.isoformat()
            elif isinstance(last_quest_val, str):
                last_quest = last_quest_val
            else:
                last_quest = "Never"

            # Fix #8: Pull real subscription expiry instead of hardcoding +20 days
            sub = session.exec(
                select(Subscription)
                .where(Subscription.user_id == u.id)
                .order_by(Subscription.expiry_date.desc())
            ).first()
            sub_expiry = sub.expiry_date.isoformat() if sub else "N/A"
                
            user_list.append({
                "id": u.id, "username": u.username, "plan": u.plan, "status": u.status,
                "role": u.role, "country": u.country,
                "signup_date": u.signup_date.isoformat() if u.signup_date else "N/A",
                "last_login": u.last_login.isoformat() if u.last_login else "Never",
                "last_quest": last_quest,
                "resume_generated": resumes or 0, "jobs_applied": jobs or 0,
                "subscription_expiry": sub_expiry,
                "beta_code": u.beta_code or "N/A",
            })
        return user_list


@router.get("/api/admin/users/pending")
def get_pending_approval_users(admin: User = Depends(get_current_admin)):
    """Retrieve all users pending Super Admin beta approval."""
    with Session(engine) as session:
        pending_users = session.exec(
            select(User)
            .where(User.status == "Pending Approval")
            .order_by(User.signup_date.desc())
        ).all()
        return [
            {
                "id": u.id,
                "username": u.username,
                "beta_code": u.beta_code or "N/A",
                "signup_date": u.signup_date.isoformat() if u.signup_date else "N/A",
                "status": u.status,
                "role": u.role,
                "plan": u.plan,
            }
            for u in pending_users
        ]


@router.post("/api/admin/users/{uid}/approve")
def approve_pending_user(uid: int, admin: User = Depends(get_current_admin)):
    """Approve a pending user's Beta application account."""
    with Session(engine) as session:
        u = session.get(User, uid)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")
        u.status = "Active"
        u.approved_by = admin.id
        u.approved_at = datetime.utcnow()
        session.add(u)
        session.add(AuditLog(
            user_id=admin.id,
            action="User Beta Access Approved",
            details=f"Admin {admin.username} approved Beta activation for user '{u.username}' (Beta Code: {u.beta_code})."
        ))
        session.commit()
        return {"status": "success", "message": f"Approved access for user '{u.username}'."}


@router.post("/api/admin/users/{uid}/reject")
def reject_pending_user(uid: int, admin: User = Depends(get_current_admin)):
    """Reject and delete a pending user's Beta registration request."""
    with Session(engine) as session:
        u = session.get(User, uid)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")
        username = u.username
        beta_code = u.beta_code
        session.delete(u)
        session.add(AuditLog(
            user_id=admin.id,
            action="User Beta Access Rejected",
            details=f"Admin {admin.username} rejected and deleted pending Beta registration for user '{username}' (Beta Code: {beta_code})."
        ))
        session.commit()
        return {"status": "success", "message": f"Rejected and removed pending access request for user '{username}'."}


@router.get("/api/admin/users/{uid}")
def get_admin_user_details(uid: int, admin: User = Depends(get_current_admin)):
    from browser.login import LoginManager
    with Session(engine) as session:
        u = session.get(User, uid)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")

        profile = session.exec(select(ResumeProfile).where(ResumeProfile.user_id == uid)).first()
        resumes = session.exec(select(ResumeVersion).where(ResumeVersion.user_id == uid)).all()
        cover_letters = session.exec(select(CoverLetterRecord).where(CoverLetterRecord.user_id == uid)).all()
        quests = session.exec(select(QuestExecutionHistory).where(QuestExecutionHistory.user_id == uid).order_by(QuestExecutionHistory.started_at.desc()).limit(15)).all()
        scheduler = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == uid)).first()
        ai_usage = session.exec(select(AIUsageLog).where(AIUsageLog.user_id == uid)).all()
        payments = session.exec(select(PaymentHistory).where(PaymentHistory.user_id == uid)).all()
        # Fix #22: Add missing user_id filter — was previously returning all users' jobs
        jobs = session.exec(
            select(Application)
            .where(Application.user_id == uid)
            .where(Application.job_id != None)
            .limit(50)
        ).all()

        return {
            "user": {
                "id": u.id, "username": u.username, "role": u.role, "status": u.status,
                "plan": u.plan, "country": u.country,
                "signup_date": u.signup_date.isoformat() if u.signup_date else "N/A",
            },
            "profile": profile.model_dump() if profile else None,
            "resumes_count": len(resumes), "cover_letters_count": len(cover_letters),
            "quests": [q.model_dump() for q in quests],
            "scheduler": scheduler.model_dump() if scheduler else None,
            "naukri_credentials_status": "Configured" if LoginManager.has_credentials("naukri", user_id=uid) else "Missing",
            "linkedin_credentials_status": "Configured" if LoginManager.has_credentials("linkedin", user_id=uid) else "Missing",
            "jobs_applied_count": len(jobs), "ai_usage_count": len(ai_usage),
            "payment_history": [p.model_dump() for p in payments],
        }


@router.post("/api/admin/users/{uid}/status")
def update_user_status(uid: int, data: UpdateStatusRequest, admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        u = session.get(User, uid)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")
        u.status = data.status
        session.add(u)
        session.add(AuditLog(user_id=admin.id, action="User Status Updated", details=f"Admin {admin.username} updated status of {u.username} to {data.status}."))
        session.commit()
        return {"status": "success", "message": f"User status set to {data.status}."}


@router.post("/api/admin/users/{uid}/role")
def update_user_role(uid: int, data: UpdateRoleRequest, super_admin: User = Depends(get_current_super_admin)):
    with Session(engine) as session:
        u = session.get(User, uid)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")
        u.role = data.role
        session.add(u)
        session.add(AuditLog(user_id=super_admin.id, action="User Role Updated", details=f"Super Admin {super_admin.username} updated role of {u.username} to {data.role}."))
        session.commit()
        return {"status": "success", "message": f"User role updated to {data.role}."}


@router.post("/api/admin/users/{uid}/plan")
def update_user_plan(uid: int, data: UpdatePlanRequest, admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        u = session.get(User, uid)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")
        u.plan = data.plan
        session.add(u)
        session.add(AuditLog(user_id=admin.id, action="User Plan Updated", details=f"Admin {admin.username} updated subscription plan of {u.username} to {data.plan}."))
        session.commit()
        return {"status": "success", "message": f"User plan updated to {data.plan}."}


@router.post("/api/admin/users/{uid}/reset-password")
def reset_user_password(uid: int, data: ResetPasswordRequest, admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        u = session.get(User, uid)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")
        u.password = hash_password(data.password)
        session.add(u)
        session.add(AuditLog(user_id=admin.id, action="User Password Reset", details=f"Admin {admin.username} reset password for user {u.username}."))
        session.commit()
        return {"status": "success", "message": f"Password reset successfully for {u.username}."}


@router.delete("/api/admin/users/{uid}")
def delete_user(uid: int, admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        u = session.get(User, uid)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")
        username = u.username
        
    from utils.database import JobRepository
    JobRepository.delete_user_data(uid)
    
    with Session(engine) as session:
        session.add(AuditLog(user_id=admin.id, action="User Deleted", details=f"Admin {admin.username} permanently deleted user {username}."))
        session.commit()
    return {"status": "success", "message": f"User {username} permanently deleted."}
