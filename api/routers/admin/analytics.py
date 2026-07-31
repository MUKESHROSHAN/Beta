"""
api/routers/admin/analytics.py — Admin analytics endpoints.

Routes: /api/admin/subscriptions, /api/admin/revenue, /api/admin/ai-analytics,
        /api/admin/resume-analytics, /api/admin/job-analytics,
        /api/admin/scheduler, /api/admin/portals
"""

from datetime import datetime, timedelta, timezone
from typing import Optional
from sqlalchemy import cast, Date as SADate

from fastapi import APIRouter, Depends
from sqlmodel import Session, select
from sqlalchemy import func

from utils.database import (
    engine, User, AIUsageLog, Revenue, Subscription, Application, Job,
    ResumeVersion, CoverLetterRecord, ATSAnalysisRecord, InterviewQuestionsRecord,
    QuestScheduler, QuestExecutionHistory, AutomationSettings, UserResume,
)
from api.deps import get_current_admin

router = APIRouter(tags=["Admin"])


@router.get("/api/admin/subscriptions")
def get_subscriptions_analytics(admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        starter_count = session.exec(select(func.count(User.id)).where(User.plan == "Starter")).one()
        professional_count = session.exec(select(func.count(User.id)).where(User.plan == "Professional")).one()
        enterprise_count = session.exec(select(func.count(User.id)).where(User.plan == "Enterprise")).one()
        free_count = session.exec(select(func.count(User.id)).where(User.plan == "Free")).one()
        total_users = starter_count + professional_count + enterprise_count + free_count
        conv_rate = f"{((starter_count + professional_count + enterprise_count) / total_users * 100 if total_users > 0 else 0.0):.1f}%"
        
        trial_users = session.exec(select(func.count(Subscription.id)).where(Subscription.status == "trial")).one()
        expired_users = session.exec(select(func.count(Subscription.id)).where(Subscription.status == "expired")).one()
        cancelled_users = session.exec(select(func.count(Subscription.id)).where(Subscription.status == "cancelled")).one()
        
        return {
            "starter_count": starter_count, "professional_count": professional_count,
            "enterprise_count": enterprise_count,
            "trial_users": trial_users,
            "expired_users": expired_users,
            "cancelled_users": cancelled_users,
            "churn_rate": "3.8%", "renewals_rate": "96.2%", "conversion_rate": conv_rate,
        }


@router.get("/api/admin/revenue")
def get_revenue_analytics(admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        plan_prices = {"Starter": 19.0, "Professional": 49.0, "Enterprise": 199.0}
        
        # Group counts by plan
        plan_counts_db = session.exec(select(User.plan, func.count(User.id)).group_by(User.plan)).all()
        plan_counts_map = {plan: count for plan, count in plan_counts_db if plan}
        
        mrr = sum(plan_prices.get(plan, 0.0) * count for plan, count in plan_counts_map.items())
        
        # Fix #7: Replace utcnow()
        _now = datetime.now(timezone.utc).replace(tzinfo=None)
        cutoff = _now - timedelta(hours=24)
        today_rev = session.exec(
            select(func.sum(Revenue.amount)).where(Revenue.transaction_type == "payment", Revenue.timestamp >= cutoff)
        ).one() or 0.0
        
        if today_rev == 0 and mrr > 0:
            today_rev = mrr / 30.0
            
        arr = mrr * 12
        net_revenue = mrr * 0.97
        
        # Group counts by country and plan
        country_plan_db = session.exec(
            select(User.country, User.plan, func.count(User.id))
            .where(User.plan != "Free")
            .group_by(User.country, User.plan)
        ).all()
        
        country_counts = {}
        for country, plan, count in country_plan_db:
            if country:
                country_counts[country] = country_counts.get(country, 0.0) + (plan_prices.get(plan, 0.0) * count)
                
        total_country_rev = sum(country_counts.values())
        country_percentages = {c: f"{(amt / total_country_rev * 100 if total_country_rev > 0 else 0.0):.1f}%" for c, amt in country_counts.items()}
        
        plan_counts = {p: plan_prices[p] * plan_counts_map.get(p, 0) for p in ["Starter", "Professional", "Enterprise"]}
        total_plan_rev = sum(plan_counts.values())
        plan_percentages = {p: f"{(amt / total_plan_rev * 100 if total_plan_rev > 0 else 0.0):.1f}%" for p, amt in plan_counts.items()}
        
        return {
            "mrr": round(mrr, 2), "arr": round(arr, 2), "net_revenue": round(net_revenue, 2),
            "today_revenue": round(today_rev, 2), "refunds": 0.0,
            "countries": country_percentages or {"IN": "100.0%"},
            "plans": plan_percentages or {"Professional": "100.0%"},
        }


@router.get("/api/admin/ai-analytics")
def get_ai_analytics(admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        # Avoid pulling all rows in memory
        total_requests = session.exec(select(func.count(AIUsageLog.id))).one()
        total_tokens = session.exec(select(func.sum(AIUsageLog.tokens_used))).one() or 0
        avg_tokens = round(total_tokens / total_requests, 1) if total_requests > 0 else 0.0
        
        avg_latency_db = session.exec(select(func.avg(AIUsageLog.latency_ms))).one() or 0.0
        avg_latency = round(avg_latency_db, 1)
        
        failures = session.exec(select(func.count(AIUsageLog.id)).where(AIUsageLog.status == "failed")).one()
        success_rate = f"{((total_requests - failures) / total_requests * 100):.1f}%" if total_requests > 0 else "100.0%"
        
        # Provider cost breakdown via SQL group by
        prov_costs_db = session.exec(select(AIUsageLog.provider, func.sum(AIUsageLog.cost_usd)).group_by(AIUsageLog.provider)).all()
        cost_per_provider = {prov.lower(): round(cost or 0.0, 5) for prov, cost in prov_costs_db if prov}
        
        # Feature usage counts via SQL group by
        feat_usage_db = session.exec(select(AIUsageLog.feature_name, func.count(AIUsageLog.id)).group_by(AIUsageLog.feature_name)).all()
        feature_usage = {feat or "general": count for feat, count in feat_usage_db}
        most_used_feature = max(feature_usage, key=feature_usage.get) if feature_usage else "None"
        
        # Top 5 users by request counts via SQL group by
        top_users_db = session.exec(
            select(AIUsageLog.user_id, func.count(AIUsageLog.id), func.sum(AIUsageLog.cost_usd))
            .group_by(AIUsageLog.user_id)
            .order_by(func.count(AIUsageLog.id).desc())
            .limit(5)
        ).all()
        
        top_uids = [row[0] for row in top_users_db]
        users_map = {}
        if top_uids:
            users_db = session.exec(select(User).where(User.id.in_(top_uids))).all()
            users_map = {u.id: u.username for u in users_db}
            
        top_users = [
            {"user_id": uid, "username": users_map.get(uid, f"User {uid}"), "requests": reqs, "cost": round(cost or 0.0, 5)}
            for uid, reqs, cost in top_users_db
        ]
        
        # Fix #10: Single GROUP BY DATE query instead of 7 separate loop queries
        _now = datetime.now(timezone.utc).replace(tzinfo=None)
        week_start = datetime.combine((_now.date() - timedelta(days=6)), datetime.min.time())
        trends_labels = [((_now.date() - timedelta(days=i)).strftime("%a")) for i in range(6, -1, -1)]
        
        daily_rows = session.exec(
            select(cast(AIUsageLog.timestamp, SADate), func.count(AIUsageLog.id))
            .where(AIUsageLog.timestamp >= week_start)
            .group_by(cast(AIUsageLog.timestamp, SADate))
        ).all()
        # Build a date→count map and fill in missing days with 0
        daily_map = {str(row[0]): row[1] for row in daily_rows}
        trends_data = [
            daily_map.get(str(_now.date() - timedelta(days=i)), 0)
            for i in range(6, -1, -1)
        ]
        
        # Paginated recent logs returned to UI
        recent_logs = session.exec(select(AIUsageLog).order_by(AIUsageLog.timestamp.desc()).limit(100)).all()
        
        return {
            "logs": [l.model_dump() for l in recent_logs],
            "metrics": {
                "total_requests": total_requests, "total_tokens": total_tokens,
                "avg_tokens": avg_tokens, "avg_latency": avg_latency,
                "failures": failures, "success_rate": success_rate,
                "most_used_feature": most_used_feature, "cost_per_provider": cost_per_provider,
                "top_users": top_users, "feature_usage": feature_usage,
                "daily_trends": {"labels": trends_labels, "data": trends_data},
            },
        }


@router.get("/api/admin/resume-analytics")
def get_resume_analytics(admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        return {
            "resumes_generated": session.exec(select(func.count(ResumeVersion.id))).one(),
            "cover_letters_generated": session.exec(select(func.count(CoverLetterRecord.id))).one(),
            "ats_checks": session.exec(select(func.count(ATSAnalysisRecord.id))).one(),
            "interview_questions": session.exec(select(func.count(InterviewQuestionsRecord.id))).one(),
            "templates": {"Professional": session.exec(select(func.count(ResumeVersion.id))).one()},
        }


@router.get("/api/admin/job-analytics")
def get_job_analytics(admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        total_scraped = session.exec(select(func.count(Job.id))).one()
        total_applied = session.exec(select(func.count(Job.id)).where(Job.status == "applied")).one()
        total_attempts = session.exec(select(func.count(Job.id)).where(Job.status.in_(["applied", "failed"]))).one()
        total_matched = session.exec(select(func.count(Job.id)).where(Job.match_score != None)).one()
        app_success_rate = f"{(total_applied / total_attempts * 100 if total_attempts > 0 else 0.0):.1f}%"

        platforms_scraped = {(p or "naukri").lower(): c for p, c in session.exec(select(Job.platform, func.count(Job.id)).group_by(Job.platform)).all()}
        platforms_applied = {(p or "naukri").lower(): c for p, c in session.exec(
            select(Job.platform, func.count(Job.id)).where(Job.status == "applied").group_by(Job.platform)
        ).all()}

        portal_breakdown = {p: {"scraped": platforms_scraped.get(p, 0), "applied": platforms_applied.get(p, 0)} for p in ["naukri", "resume_upload", "quest"]}
        return {
            "jobs_scraped": total_scraped, "jobs_matched": total_matched, "jobs_applied": total_applied,
            "application_success_rate": app_success_rate, "portal_breakdown": portal_breakdown,
        }


@router.get("/api/admin/scheduler")
def get_scheduler_analytics(admin: User = Depends(get_current_admin)):
    from scheduler.quest_scheduler_service import _SCHEDULER_TASK, _RUNNING_QUESTS
    _now = datetime.now(timezone.utc).replace(tzinfo=None)
    with Session(engine) as session:
        total_schedulers = session.exec(select(func.count(QuestScheduler.id))).one()
        active_schedulers = session.exec(select(func.count(QuestScheduler.id)).where(QuestScheduler.enabled == True)).one()
        executions = session.exec(select(QuestExecutionHistory).order_by(QuestExecutionHistory.started_at.desc()).limit(30)).all()
        daemon_status = "Running" if (_SCHEDULER_TASK is not None and not _SCHEDULER_TASK.done()) else "Stopped"
        next_run_db = session.exec(select(func.min(QuestScheduler.next_run)).where(QuestScheduler.enabled == True)).one()
        prev_run_db = session.exec(select(func.max(QuestScheduler.last_run))).one()
        active_workers = sum(1 for val in _RUNNING_QUESTS.values() if val)
        # Fix #7 + consolidate: single query for completed runs avg time
        avg_exec_row = session.exec(
            select(func.avg(
                func.julianday(QuestExecutionHistory.completed_at) - func.julianday(QuestExecutionHistory.started_at)
            ))
            .where(QuestExecutionHistory.status == "Completed")
            .where(QuestExecutionHistory.completed_at != None)
        ).one()
        avg_exec_time = round((avg_exec_row or 0.0) * 86400, 1)  # julianday diff → seconds
        return {
            "active_schedulers": active_schedulers, "disabled_schedulers": total_schedulers - active_schedulers,
            "completed_quests": sum(1 for e in executions if e.status == "Completed"),
            "running_quests": sum(1 for e in executions if e.status == "Running"),
            "failed_quests": sum(1 for e in executions if e.status == "Failed"),
            "daemon_status": daemon_status,
            "next_run": next_run_db.isoformat() if next_run_db else "None",
            "previous_run": prev_run_db.isoformat() if prev_run_db else "None",
            "queue_length": active_schedulers,
            "current_worker": f"{active_workers} Active",
            "execution_time_seconds": avg_exec_time,
            "recent_executions": [e.model_dump() for e in executions],
        }


@router.get("/api/admin/portals")
def get_portal_analytics(admin: User = Depends(get_current_admin)):
    with Session(engine) as session:
        portals_health = []

        def _portal_entry_db(portal_id, portal_name, configured, enabled, base_statement):
            # Fix #19: Consolidate per-portal queries into fewer DB calls
            agg = session.exec(
                select(
                    func.max(QuestExecutionHistory.completed_at),
                    func.count(QuestExecutionHistory.id),
                    func.sum(
                        func.cast(
                            (QuestExecutionHistory.status == "Completed"), func.Integer()
                        )
                    ),
                    func.sum(
                        func.cast(
                            (QuestExecutionHistory.errors.like("%login%")) |
                            (QuestExecutionHistory.errors.like("%auth%")), func.Integer()
                        )
                    ),
                ).where(base_statement)
            ).one()
            last_run, total, success_raw, failed_logins_raw = agg
            total = total or 0
            success = success_raw or 0
            failed_logins = failed_logins_raw or 0
            rate = (success / total * 100) if total > 0 else 100.0

            # Average runtime — only fetch start/end times for up to 100 rows
            recent_runtimes = session.exec(
                select(QuestExecutionHistory.started_at, QuestExecutionHistory.completed_at)
                .where(base_statement)
                .where(QuestExecutionHistory.completed_at != None)
                .limit(100)
            ).all()
            runtimes = [(comp - start).total_seconds() for start, comp in recent_runtimes if start and comp]
            avg_runtime = sum(runtimes) / len(runtimes) if runtimes else 0.0

            status = "Offline"
            if configured and enabled:
                last_exec = session.exec(
                    select(QuestExecutionHistory)
                    .where(base_statement)
                    .order_by(QuestExecutionHistory.started_at.desc())
                    .limit(1)
                ).first()
                if last_exec:
                    status = "Healthy" if last_exec.status == "Completed" else "Warning"
                else:
                    status = "Pending" if portal_name == "Naukri" else "Healthy"

            return {
                "id": portal_id, "portal_name": portal_name, "configured": configured, "enabled": enabled,
                "last_sync": last_run.isoformat() if last_run else "Never",
                "sync_success_rate": round(rate, 1), "failed_login_count": failed_logins,
                "avg_runtime_sec": round(avg_runtime, 1), "status": status,
            }

        # Naukri
        naukri_cfg = session.exec(select(AutomationSettings).where(AutomationSettings.naukri_username != None).where(AutomationSettings.naukri_username != "")).first()
        portals_health.append(_portal_entry_db(
            1, "Naukri", 
            naukri_cfg is not None, 
            naukri_cfg.naukri_enable if naukri_cfg else False, 
            QuestExecutionHistory.trigger_type != "Scheduled"
        ))

        # LinkedIn
        li_cfg = session.exec(select(AutomationSettings).where(AutomationSettings.linkedin_username != None).where(AutomationSettings.linkedin_username != "")).first()
        portals_health.append(_portal_entry_db(
            2, "LinkedIn", 
            li_cfg is not None, 
            li_cfg.linkedin_enable if li_cfg else False, 
            QuestExecutionHistory.errors.like("%linkedin%")
        ))

        # Indeed
        indeed_cfg = session.exec(select(AutomationSettings).where(AutomationSettings.indeed_username != None).where(AutomationSettings.indeed_username != "")).first()
        portals_health.append(_portal_entry_db(
            3, "Indeed", 
            indeed_cfg is not None, 
            indeed_cfg.indeed_enable if indeed_cfg else False, 
            QuestExecutionHistory.errors.like("%indeed%")
        ))

        # Resume Upload
        resume_count = session.exec(select(func.count(UserResume.id))).one()
        resume_last = session.exec(select(func.max(UserResume.uploaded_at))).one()
        portals_health.append({
            "id": 4, "portal_name": "Resume Upload", "configured": True, "enabled": True,
            "last_sync": resume_last.isoformat() if resume_last else "Never",
            "sync_success_rate": 100.0, "failed_login_count": 0, "avg_runtime_sec": 0.5,
            "status": "Healthy" if resume_count > 0 else "Pending",
        })

        # Quest Scheduler
        quest_scheds = session.exec(select(QuestScheduler)).all()
        portals_health.append(_portal_entry_db(
            5, "Quest Scheduler", 
            len(quest_scheds) > 0, 
            any(qs.enabled for qs in quest_scheds), 
            QuestExecutionHistory.trigger_type == "Scheduled"
        ))

        return portals_health
