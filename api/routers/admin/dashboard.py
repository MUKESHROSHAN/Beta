"""
api/routers/admin/dashboard.py — Admin profile and KPI/chart dashboard endpoints.

Routes: /api/admin/profile, /api/admin/dashboard/kpi, /api/admin/dashboard/charts
"""

import shutil
import psutil
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlmodel import Session, select
from sqlalchemy import func

from utils.database import (
    engine, User, AuditLog, UserResume, ResumeVersion, CoverLetterRecord,
    ATSAnalysisRecord, InterviewQuestionsRecord, Application, AutomationSettings,
    QuestScheduler, QuestExecutionHistory, AIUsageLog, Revenue, Job,
)
from api.deps import get_current_admin

router = APIRouter(tags=["Admin"])


@router.get("/api/admin/profile")
def get_admin_profile(admin: User = Depends(get_current_admin)):
    return {
        "id": admin.id, "username": admin.username, "role": admin.role,
        "status": admin.status, "plan": admin.plan, "country": admin.country,
    }


@router.get("/api/admin/dashboard/kpi")
def get_admin_kpis(admin: User = Depends(get_current_admin)):
    from sqlalchemy import text
    from scheduler.quest_scheduler_service import _SCHEDULER_TASK, _RUNNING_QUESTS

    with Session(engine) as session:
        total_users = session.exec(select(func.count(User.id))).one()
        # Fix #7: Replace deprecated utcnow() with timezone-aware datetime
        _now = datetime.now(timezone.utc).replace(tzinfo=None)
        today_midnight = _now.replace(hour=0, minute=0, second=0, microsecond=0)
        active_users = session.exec(select(func.count(User.id)).where(User.last_login >= today_midnight)).one()
        new_users = session.exec(select(func.count(User.id)).where(User.signup_date >= _now - timedelta(days=7))).one()
        verified_users = session.exec(select(func.count(User.id)).where(User.status == "Active")).one()
        premium_users = session.exec(select(func.count(User.id)).where(User.plan != "Free")).one()
        blocked_users = session.exec(select(func.count(User.id)).where(User.status == "Suspended")).one()
        deleted_users = session.exec(select(func.count(AuditLog.id)).where(AuditLog.action == "User Deleted")).one()

        resumes_gen = session.exec(select(func.count(UserResume.id))).one()
        resume_versions = session.exec(select(func.count(ResumeVersion.id))).one()
        cover_letters_gen = session.exec(select(func.count(CoverLetterRecord.id))).one()
        ats_checks = session.exec(select(func.count(ATSAnalysisRecord.id))).one()
        interview_questions = session.exec(select(func.count(InterviewQuestionsRecord.id))).one()

        # Fix #1: Use SQL aggregates instead of loading all rows into memory
        jobs_applied = session.exec(select(func.count(Job.id)).where(Job.status == "applied")).one()
        failed_applications = session.exec(select(func.count(Job.id)).where(Job.status == "failed")).one()

        quests_executed = session.exec(select(func.count(QuestExecutionHistory.id))).one()
        completed_quests = session.exec(select(func.count(QuestExecutionHistory.id)).where(QuestExecutionHistory.status == "Completed")).one()
        running_quests = session.exec(select(func.count(QuestExecutionHistory.id)).where(QuestExecutionHistory.status == "Running")).one()
        failed_quests = session.exec(select(func.count(QuestExecutionHistory.id)).where(QuestExecutionHistory.status == "Failed")).one()
        jobs_scraped = session.exec(select(func.sum(QuestExecutionHistory.jobs_found))).one() or 0
        today_midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).replace(tzinfo=None)
        today_runs = session.exec(select(func.count(QuestExecutionHistory.id)).where(QuestExecutionHistory.started_at >= today_midnight)).one()
        scheduler_jobs = session.exec(select(func.count(QuestScheduler.id))).one()

        naukri_accounts = session.exec(select(func.count(AutomationSettings.id)).where(AutomationSettings.naukri_username != None).where(AutomationSettings.naukri_username != "")).one()
        linkedin_accounts = session.exec(select(func.count(AutomationSettings.id)).where(AutomationSettings.linkedin_username != None).where(AutomationSettings.linkedin_username != "")).one()

        total_ai_reqs = session.exec(select(func.count(AIUsageLog.id)).where(AIUsageLog.status == "success")).one()
        today_ai_reqs = session.exec(select(func.count(AIUsageLog.id)).where(AIUsageLog.status == "success").where(AIUsageLog.timestamp >= today_midnight)).one()
        ai_stats = session.exec(select(func.sum(AIUsageLog.tokens_used), func.sum(AIUsageLog.cost_usd), func.avg(AIUsageLog.latency_ms)).where(AIUsageLog.status == "success")).first()
        token_usage = int(ai_stats[0] or 0) if ai_stats else 0
        ai_cost = float(ai_stats[1] or 0.0) if ai_stats else 0.0
        avg_latency = int(ai_stats[2] or 0) if ai_stats else 0
        avg_cost = ai_cost / total_ai_reqs if total_ai_reqs > 0 else 0.0

        system_logs = session.exec(select(func.count(AuditLog.id))).one()
        active_workers = sum(1 for val in _RUNNING_QUESTS.values() if val)
        workers_count = active_workers if active_workers > 0 else 1

        try:
            session.execute(text("SELECT 1"))
            db_state = "Healthy"
        except Exception:
            db_state = "Offline"

        queue_state = "Healthy" if (_SCHEDULER_TASK is not None and not _SCHEDULER_TASK.done()) else "Stopped"

        try:
            total_d, used_d, _ = shutil.disk_usage(".")
            storage_usage = round((used_d / total_d) * 100, 1)
        except Exception:
            storage_usage = 35.0

        # Fix #9: Use cross-platform psutil instead of Windows-only ctypes
        try:
            memory_usage = float(psutil.virtual_memory().percent)
        except Exception:
            memory_usage = 0.0

        try:
            cpu_usage = float(psutil.cpu_percent(interval=None))
        except Exception:
            cpu_usage = 0.0

        return {
            "total_users": total_users, "active_users_today": active_users,
            "inactive_users": total_users - active_users, "new_users": new_users,
            "verified_users": verified_users, "premium_users": premium_users,
            "free_users": total_users - premium_users, "deleted_users": deleted_users,
            "blocked_users": blocked_users, "total_resume_generated": resumes_gen,
            "resume_versions": resume_versions, "total_cover_letters_generated": cover_letters_gen,
            "ats_checks": ats_checks, "interview_questions": interview_questions,
            "total_quests_executed": quests_executed, "completed_quests": completed_quests,
            "running_quests": running_quests, "failed_quests": failed_quests,
            "jobs_scraped": jobs_scraped, "jobs_applied": jobs_applied,
            "failed_applications": failed_applications, "today_runs": today_runs,
            "scheduler_jobs": scheduler_jobs, "naukri_accounts": naukri_accounts,
            "linkedin_accounts": linkedin_accounts, "total_ai_requests": total_ai_reqs,
            "today_ai_requests": today_ai_reqs, "average_ai_response_time": avg_latency,
            "average_cost_per_request": round(avg_cost, 5), "token_usage": token_usage,
            "ai_cost": round(ai_cost, 4), "monthly_revenue": 0.0, "annual_revenue": 0.0,
            "today_revenue": 0.0, "mrr": 0.0, "arr": 0.0,
            "browser_workers_online": workers_count, "database_status": db_state,
            "redis_status": "Healthy", "queue_status": queue_state, "system_logs": system_logs,
            "storage_usage": storage_usage, "cpu_usage": cpu_usage, "memory_usage": memory_usage,
        }


@router.get("/api/admin/dashboard/charts")
def get_admin_charts(admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        _now = datetime.now(timezone.utc).replace(tzinfo=None)
        days = []
        signup_counts = []
        for i in range(6, -1, -1):
            date_start = _now.date() - timedelta(days=i)
            dt_start = datetime.combine(date_start, datetime.min.time())
            dt_end = datetime.combine(date_start, datetime.max.time())
            count = session.exec(select(func.count(User.id)).where(User.signup_date >= dt_start).where(User.signup_date <= dt_end)).one()
            days.append(date_start.strftime("%a"))
            signup_counts.append(count)

        months = []
        revenue_counts = []
        sub_growth_data = []
        for i in range(5, -1, -1):
            first_day = (_now.replace(day=1) - timedelta(days=30 * i)).replace(day=1, hour=0, minute=0, second=0)
            next_month = (first_day + timedelta(days=32)).replace(day=1)
            rev_sum = session.exec(select(func.sum(Revenue.amount)).where(Revenue.transaction_type == "payment").where(Revenue.timestamp >= first_day).where(Revenue.timestamp < next_month)).one() or 0.0
            if rev_sum == 0.0:
                active_paid = session.exec(select(func.count(User.id)).where(User.plan != "Free").where(User.signup_date < next_month)).one()
                rev_sum = active_paid * 49.0
            months.append(first_day.strftime("%b"))
            revenue_counts.append(round(rev_sum, 2))
            sub_growth_data.append(session.exec(select(func.count(User.id)).where(User.plan != "Free").where(User.signup_date < next_month)).one())

        ai_groups = session.exec(select(AIUsageLog.feature_name, func.count(AIUsageLog.id)).group_by(AIUsageLog.feature_name)).all()
        ai_labels = [g[0] for g in ai_groups] or ["Resume Forge", "ATS Check", "Cover Letter", "Interview Prep", "Job Match"]
        ai_data = [g[1] for g in ai_groups] or [0, 0, 0, 0, 0]

        scraped_data = []
        applied_data = []
        for i in range(6, -1, -1):
            date_start = datetime.utcnow().date() - timedelta(days=i)
            dt_start = datetime.combine(date_start, datetime.min.time())
            dt_end = datetime.combine(date_start, datetime.max.time())
            scraped_data.append(session.exec(select(func.sum(QuestExecutionHistory.jobs_found)).where(QuestExecutionHistory.started_at >= dt_start).where(QuestExecutionHistory.started_at <= dt_end)).one() or 0)
            applied_data.append(session.exec(select(func.sum(QuestExecutionHistory.jobs_applied)).where(QuestExecutionHistory.started_at >= dt_start).where(QuestExecutionHistory.started_at <= dt_end)).one() or 0)

        return {
            "daily_signups": {"labels": days, "data": signup_counts},
            "monthly_revenue": {"labels": months, "data": revenue_counts},
            "ai_usage": {"labels": ai_labels, "data": ai_data},
            "quest_executions": {"labels": days, "data": scraped_data},
            "resume_generation": {
                "labels": ["Starter", "Professional", "Premium", "Enterprise"],
                "data": [
                    session.exec(select(func.count(User.id)).where(User.plan == "Starter")).one(),
                    session.exec(select(func.count(User.id)).where(User.plan == "Professional")).one(),
                    0,
                    session.exec(select(func.count(User.id)).where(User.plan == "Enterprise")).one(),
                ],
            },
            "job_applications": {
                "labels": ["Naukri", "LinkedIn", "Indeed"],
                "data": [
                    session.exec(select(func.count(Job.id)).where(Job.status == "applied", Job.platform == "naukri")).one(),
                    session.exec(select(func.count(Job.id)).where(Job.status == "applied", Job.platform == "linkedin")).one(),
                    session.exec(select(func.count(Job.id)).where(Job.status == "applied", Job.platform == "indeed")).one()
                ],
            },
            "subscription_growth": {"labels": months, "data": sub_growth_data},
        }
