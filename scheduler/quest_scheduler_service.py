import asyncio
import re
import os
import time
import shutil
import tempfile
import psutil
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
from zoneinfo import ZoneInfo
from loguru import logger
from sqlmodel import Session, select, func

from core.state import AutomationStateManager, current_user_id
from utils.database import (
    engine,
    QuestScheduler,
    QuestExecutionHistory,
    Job,
    Application
)
from run_pipeline import run_realtime_pipeline

# Global dictionary tracking running quest tasks by user_id
_RUNNING_QUESTS: Dict[int, bool] = {}
_SCHEDULER_TASK: Optional[asyncio.Task] = None


def parse_time_str(time_str: str) -> tuple[int, int]:
    """Parses '20:30', '08:30 PM', '8:30 AM', or '08:30' into (hour, minute) 24h format."""
    if not time_str:
        return (20, 30)
    
    clean_str = time_str.strip()
    match_ampm = re.match(r"^(\d{1,2}):(\d{2})\s*(AM|PM)$", clean_str, re.IGNORECASE)
    if match_ampm:
        hr = int(match_ampm.group(1))
        mn = int(match_ampm.group(2))
        ampm = match_ampm.group(3).upper()
        if ampm == "PM" and hr < 12:
            hr += 12
        elif ampm == "AM" and hr == 12:
            hr = 0
        return (hr, mn)
    
    match_24 = re.match(r"^(\d{1,2}):(\d{2})$", clean_str)
    if match_24:
        return (int(match_24.group(1)), int(match_24.group(2)))
    
    return (20, 30)


def calculate_next_run(
    schedule_type: str,
    run_date_str: Optional[str],
    run_time_str: Optional[str],
    now: Optional[datetime] = None,
    timezone_str: str = "UTC"
) -> Optional[datetime]:
    """Calculates next run datetime based on schedule type, time, and target timezone, returned in naive UTC."""
    stype = (schedule_type or "manual").lower()
    if stype == "manual":
        return None
    
    if now is None:
        now = datetime.utcnow()
        
    # Ensure now is timezone-aware UTC
    if now.tzinfo is None:
        now_utc = now.replace(tzinfo=timezone.utc)
    else:
        now_utc = now.astimezone(timezone.utc)
        
    try:
        tz = ZoneInfo(timezone_str or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
        
    now_local = now_utc.astimezone(tz)
    hr, mn = parse_time_str(run_time_str or "20:30")
    
    if stype == "one_time":
        if not run_date_str:
            target_date = now_local.date()
        else:
            try:
                target_date = datetime.strptime(run_date_str, "%Y-%m-%d").date()
            except ValueError:
                target_date = now_local.date()
        target_dt_local = datetime(target_date.year, target_date.month, target_date.day, hr, mn, tzinfo=tz)
        if target_dt_local <= now_local:
            target_dt_local += timedelta(days=1)
        return target_dt_local.astimezone(timezone.utc).replace(tzinfo=None)
        
    elif stype == "daily":
        target_dt_local = datetime(now_local.year, now_local.month, now_local.day, hr, mn, tzinfo=tz)
        if target_dt_local <= now_local:
            target_dt_local += timedelta(days=1)
        return target_dt_local.astimezone(timezone.utc).replace(tzinfo=None)
        
    elif stype == "weekly":
        target_dt_local = datetime(now_local.year, now_local.month, now_local.day, hr, mn, tzinfo=tz)
        if target_dt_local <= now_local:
            target_dt_local += timedelta(days=7)
        return target_dt_local.astimezone(timezone.utc).replace(tzinfo=None)
        
    elif stype == "monthly":
        try:
            target_dt_local = datetime(now_local.year, now_local.month, now_local.day, hr, mn, tzinfo=tz)
        except Exception:
            target_dt_local = now_local + timedelta(days=30)
        if target_dt_local <= now_local:
            month = now_local.month % 12 + 1
            year = now_local.year + (now_local.month // 12)
            day = min(now_local.day, 28)
            target_dt_local = datetime(year, month, day, hr, mn, tzinfo=tz)
        return target_dt_local.astimezone(timezone.utc).replace(tzinfo=None)
        
    return (now_local + timedelta(hours=24)).astimezone(timezone.utc).replace(tzinfo=None)


async def execute_quest_pipeline(
    user_id: int,
    trigger_type: str = "Scheduled",
    retry_count_attempt: int = 0
) -> Dict[str, Any]:
    """
    Main orchestration sequence for automated Quest execution:
    Load User -> History Record -> Pre-generation -> Scrape -> Match -> Apply -> History Update.
    """
    if _RUNNING_QUESTS.get(user_id, False):
        logger.warning(f"Quest pipeline already running for user_id={user_id}. Skipping execution.")
        return {"status": "Skipped", "reason": "Pipeline already active"}
    
    _RUNNING_QUESTS[user_id] = True
    start_time = datetime.utcnow()
    
    # 1. Create history log record
    history_id = None
    with Session(engine) as session:
        hist = QuestExecutionHistory(
            user_id=user_id,
            trigger_type=trigger_type,
            started_at=start_time,
            status="Running"
        )
        session.add(hist)
        session.commit()
        session.refresh(hist)
        history_id = hist.id
        
        # Update Scheduler Status
        sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()
        if sched:
            sched.status = f"Running ({trigger_type})"
            sched.updated_at = datetime.utcnow()
            session.add(sched)
            session.commit()

    logger.info(f"🚀 Launching Quest Pipeline for user_id={user_id} [Trigger: {trigger_type}, History ID: {history_id}]")
    
    error_msg = None
    exec_status = "Completed"
    
    try:
        # Pre-execution sequence
        with Session(engine) as session:
            sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()
            if sched and sched.resume_generation:
                logger.info("Generating latest resume before quest launch...")
                from api.app import map_profile_to_resume_json
                map_profile_to_resume_json(user_id)
        
        # Call main automation engine with correct logging context and user status tracking
        token = current_user_id.set(user_id)
        state = AutomationStateManager.get_state(user_id)
        state.is_running = True
        state.task = asyncio.current_task()
        state.logs = []
        state.log_counter = 0
        try:
            await run_realtime_pipeline(user_id=user_id)
        finally:
            state.is_running = False
            state.task = None
            current_user_id.reset(token)
        
    except Exception as e:
        exec_status = "Failed"
        error_msg = str(e)
        logger.error(f"Quest execution error for user_id={user_id}: {e}")
        
    finally:
        end_time = datetime.utcnow()
        duration_sec = int((end_time - start_time).total_seconds())
        hrs, rem = divmod(duration_sec, 3600)
        mins, secs = divmod(rem, 60)
        duration_fmt = f"{hrs:02d}:{mins:02d}:{secs:02d}"
        
        # Count jobs found/matched/applied during this run
        with Session(engine) as session:
            jobs_found = session.exec(
                select(func.count(Job.id))
                .where(Job.user_id == user_id)
                .where(Job.scraped_at >= start_time)
            ).one()
            jobs_matched = session.exec(
                select(func.count(Job.id))
                .where(Job.user_id == user_id)
                .where(Job.status == "matched")
                .where(Job.scraped_at >= start_time)
            ).one()
            jobs_applied = session.exec(
                select(func.count(Application.id))
                .where(Application.user_id == user_id)
                .where(Application.applied_at >= start_time)
            ).one()
            
            # Update History Entry
            if history_id:
                h_rec = session.get(QuestExecutionHistory, history_id)
                if h_rec:
                    h_rec.completed_at = end_time
                    h_rec.duration = duration_fmt
                    h_rec.jobs_found = jobs_found
                    h_rec.jobs_matched = jobs_matched
                    h_rec.jobs_applied = jobs_applied
                    h_rec.status = exec_status
                    h_rec.errors = error_msg
                    session.add(h_rec)
            
            # Update QuestScheduler record next_run & status
            sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()
            if sched:
                sched.last_run = end_time
                if sched.enabled:
                    next_dt = calculate_next_run(sched.schedule_type, sched.run_date, sched.run_time, now=end_time, timezone_str=sched.timezone)
                    sched.next_run = next_dt
                    sched.status = "Enabled" if exec_status == "Completed" else "Failed"
                else:
                    sched.status = "Manual Mode"
                sched.updated_at = end_time
                session.add(sched)
            
            session.commit()
            
        _RUNNING_QUESTS[user_id] = False

        # Retry logic if configured
        if exec_status == "Failed":
            with Session(engine) as session:
                sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()
                if sched and sched.retry_enabled and retry_count_attempt < sched.retry_count:
                    delay_min = sched.retry_delay or 5
                    logger.info(f"Scheduling retry attempt #{retry_count_attempt + 1} for user_id={user_id} in {delay_min} minutes.")
                    asyncio.create_task(schedule_retry(user_id, delay_min, retry_count_attempt + 1))

    return {
        "status": exec_status,
        "duration": duration_fmt,
        "errors": error_msg
    }


def scavenge_orphaned_browsers():
    """Scavenges orphaned browser processes and cleans system temp dirs."""
    logger.info("🧹 Running browser resource scavenger...")
    current_pid = os.getpid()
    
    # 1. Kill orphaned chromium/chrome/playwright processes running for >15 minutes
    for proc in psutil.process_iter(['pid', 'name', 'create_time', 'ppid', 'cmdline']):
        try:
            name = (proc.info['name'] or '').lower()
            if 'chrome' in name or 'chromium' in name or 'playwright' in name:
                # To prevent killing the user's personal browser, check if this is an automation instance
                is_automation = False
                if 'playwright' in name:
                    is_automation = True
                else:
                    cmdline = proc.info.get('cmdline') or []
                    cmdline_str = " ".join(cmdline).lower()
                    if any(flag in cmdline_str for flag in ['automationcontrolled', 'enable-automation', 'remote-debugging-port', 'questforge-profile']):
                        is_automation = True

                if is_automation:
                    elapsed_seconds = time.time() - proc.info['create_time']
                    # If process has been running for more than 15 minutes, terminate it
                    if elapsed_seconds > 900:
                        logger.warning(f"Killing dangling browser process {proc.info['name']} (PID {proc.info['pid']}) running for {int(elapsed_seconds)}s")
                        proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
            
    # 2. Clean temporary directories matching questforge-profile-*
    temp_dir = Path(tempfile.gettempdir())
    for item in temp_dir.glob("questforge-profile-*"):
        try:
            stat = item.stat()
            # If folder is older than 30 mins, delete it
            if time.time() - stat.st_mtime > 1800:
                logger.info(f"Removing orphaned profile temp folder: {item}")
                shutil.rmtree(item, ignore_errors=True)
        except Exception as e:
            logger.warning(f"Failed deleting temp folder {item}: {e}")


async def schedule_retry(user_id: int, delay_minutes: int, attempt: int):
    """Wait delay minutes and trigger a retry execution."""
    await asyncio.sleep(delay_minutes * 60)
    await execute_quest_pipeline(user_id, trigger_type=f"Retry #{attempt}", retry_count_attempt=attempt)


async def background_scheduler_daemon():
    """Background polling loop evaluating active QuestScheduler configurations."""
    logger.info("⏰ Quest Scheduler Background Daemon started.")
    last_scavenge = time.time()
    
    # Run an initial scavenger pass at startup
    try:
        scavenge_orphaned_browsers()
    except Exception as se:
        logger.warning(f"Failed initial browser scavenger run: {se}")
        
    # Clean up any stale past-due schedules on startup to prevent unwanted auto-triggering
    try:
        with Session(engine) as session:
            stale_schedulers = session.exec(
                select(QuestScheduler).where(QuestScheduler.enabled == True)
            ).all()
            start_now = datetime.utcnow()
            for sched in stale_schedulers:
                if sched.next_run and start_now > (sched.next_run + timedelta(minutes=15)):
                    logger.info(f"Disabling stale past-due schedule for user_id={sched.user_id} (scheduled was {sched.next_run})")
                    if sched.schedule_type in ["one_time", "manual"]:
                        sched.enabled = False
                        sched.next_run = None
                        sched.status = "Manual Mode"
                    else:
                        next_dt = calculate_next_run(
                            schedule_type=sched.schedule_type,
                            run_date_str=sched.run_date,
                            run_time_str=sched.run_time,
                            now=start_now,
                            timezone_str=sched.timezone or "UTC"
                        )
                        sched.next_run = next_dt
                        sched.status = f"Scheduled for {next_dt.strftime('%Y-%m-%d %H:%M')}" if next_dt else "Manual Mode"
                    session.add(sched)
            session.commit()
    except Exception as init_err:
        logger.warning(f"Error checking stale schedules: {init_err}")
        
    while True:
        try:
            await asyncio.sleep(15)
            now = datetime.utcnow()
            
            # Run scavenger check every 10 minutes
            if time.time() - last_scavenge >= 600:
                try:
                    scavenge_orphaned_browsers()
                except Exception as se:
                    logger.warning(f"Failed browser scavenger run: {se}")
                last_scavenge = time.time()
                
            with Session(engine) as session:
                active_schedulers = session.exec(
                    select(QuestScheduler).where(QuestScheduler.enabled == True)
                ).all()
                
                for sched in active_schedulers:
                    if sched.next_run and now >= sched.next_run:
                        if not _RUNNING_QUESTS.get(sched.user_id, False):
                            logger.info(f"Triggering scheduled quest for user_id={sched.user_id} (scheduled for {sched.next_run})")
                            
                            # Immediately update next_run or disable one-time schedule before starting task
                            if sched.schedule_type in ["one_time", "manual"]:
                                sched.enabled = False
                                sched.next_run = None
                                sched.status = "Completed"
                            else:
                                next_dt = calculate_next_run(
                                    schedule_type=sched.schedule_type,
                                    run_date_str=sched.run_date,
                                    run_time_str=sched.run_time,
                                    now=now,
                                    timezone_str=sched.timezone or "UTC"
                                )
                                if next_dt and next_dt > now:
                                    sched.next_run = next_dt
                                    sched.status = f"Scheduled for {next_dt.strftime('%Y-%m-%d %H:%M')}"
                                else:
                                    sched.enabled = False
                                    sched.next_run = None
                                    sched.status = "Completed"
                            
                            sched.last_run = now
                            session.add(sched)
                            session.commit()

                            asyncio.create_task(execute_quest_pipeline(sched.user_id, trigger_type="Scheduled"))
        except asyncio.CancelledError:
            logger.info("Quest Scheduler Background Daemon cancelled.")
            break
        except Exception as e:
            logger.error(f"Error in background scheduler daemon: {e}")


def start_scheduler_service():
    """Starts the background scheduler daemon task if not already running."""
    global _SCHEDULER_TASK
    if _SCHEDULER_TASK is None or _SCHEDULER_TASK.done():
        try:
            loop = asyncio.get_event_loop()
            _SCHEDULER_TASK = loop.create_task(background_scheduler_daemon())
        except Exception as e:
            logger.error(f"Failed to start scheduler daemon: {e}")
