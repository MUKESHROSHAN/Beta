"""
api/routers/scheduler.py — Quest Scheduler endpoints.

Routes: /api/scheduler/config, /api/scheduler/toggle,
        /api/scheduler/history, /api/scheduler/trigger-now
"""

import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select
from loguru import logger

from utils.database import engine, QuestScheduler, QuestExecutionHistory
from api.deps import get_current_user_id, check_user_plan_limit
from scheduler.quest_scheduler_service import calculate_next_run, execute_quest_pipeline

router = APIRouter(tags=["Scheduler"])

# ---------------------------------------------------------------------------
# Request model
# ---------------------------------------------------------------------------

class QuestSchedulerConfigPayload(BaseModel):
    enabled: Optional[bool] = False
    schedule_type: Optional[str] = "manual"
    run_date: Optional[str] = None
    run_time: Optional[str] = "20:30"
    timezone: Optional[str] = "Asia/Kolkata"
    time_format: Optional[str] = "12h"
    retry_enabled: Optional[bool] = False
    retry_count: Optional[int] = 3
    retry_delay: Optional[int] = 5
    run_headless: Optional[bool] = True
    identity_refresh: Optional[bool] = False
    resume_sync: Optional[bool] = False
    resume_generation: Optional[bool] = False
    cover_letter_generation: Optional[bool] = False
    portal_sync: Optional[bool] = False
    ai_matching: Optional[bool] = True
    auto_apply: Optional[bool] = True
    notifications: Optional[bool] = True
    run_immediately_after_login: Optional[bool] = False
    prevent_duplicate_runs: Optional[bool] = True
    skip_if_running: Optional[bool] = True


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/api/scheduler/config")
def get_scheduler_config(user_id: int = Depends(get_current_user_id)):
    with Session(engine) as session:
        sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()
        if not sched:
            sched = QuestScheduler(user_id=user_id, status="Manual Mode")
            session.add(sched)
            session.commit()
            session.refresh(sched)
        return sched.model_dump()


@router.post("/api/scheduler/config")
def save_scheduler_config(payload: QuestSchedulerConfigPayload, user_id: int = Depends(get_current_user_id)):
    if payload.enabled:
        if not check_user_plan_limit(user_id, "quests"):
            raise HTTPException(status_code=403, detail="Active scheduler quest limit exceeded for your current plan. Please upgrade.")
    with Session(engine) as session:
        sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()
        if not sched:
            sched = QuestScheduler(user_id=user_id)

        data = payload.model_dump(exclude_unset=True)
        for key, val in data.items():
            setattr(sched, key, val)

        sched.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        if sched.enabled:
            sched.next_run = calculate_next_run(sched.schedule_type, sched.run_date, sched.run_time, timezone_str=sched.timezone)
            sched.status = "Enabled"
        else:
            sched.next_run = None
            sched.status = "Manual Mode"

        session.add(sched)
        session.commit()
        session.refresh(sched)
        return sched.model_dump()


@router.post("/api/scheduler/toggle")
def toggle_scheduler(payload: Dict[str, Any], user_id: int = Depends(get_current_user_id)):
    enabled = payload.get("enabled", False)
    if enabled:
        if not check_user_plan_limit(user_id, "quests"):
            raise HTTPException(status_code=403, detail="Active scheduler quest limit exceeded for your current plan. Please upgrade.")
    with Session(engine) as session:
        sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()
        if not sched:
            sched = QuestScheduler(user_id=user_id)

        sched.enabled = enabled
        sched.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        if enabled:
            sched.next_run = calculate_next_run(sched.schedule_type, sched.run_date, sched.run_time, timezone_str=sched.timezone)
            sched.status = "Enabled"
        else:
            sched.next_run = None
            sched.status = "Manual Mode"

        session.add(sched)
        session.commit()
        session.refresh(sched)
        return sched.model_dump()


@router.get("/api/scheduler/history")
def get_scheduler_history(user_id: int = Depends(get_current_user_id)):
    with Session(engine) as session:
        history = session.exec(
            select(QuestExecutionHistory)
            .where(QuestExecutionHistory.user_id == user_id)
            .order_by(QuestExecutionHistory.started_at.desc())
            .limit(20)
        ).all()
        return [h.model_dump() for h in history]


@router.post("/api/scheduler/trigger-now")
async def trigger_quest_now(user_id: int = Depends(get_current_user_id)):
    from core.state import AutomationStateManager
    # Fix #15: Store task reference to prevent garbage collection by the event loop
    state = AutomationStateManager.get_state(user_id)
    loop = asyncio.get_running_loop()
    task = loop.create_task(execute_quest_pipeline(user_id, trigger_type="Manual"))
    state.task = task
    return {"status": "success", "message": "Manual Quest execution launched in background."}
