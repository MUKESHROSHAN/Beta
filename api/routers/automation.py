"""
api/routers/automation.py — Automation pipeline, jobs, logs, and resume upload endpoints.

Routes: /api/resume/status, /api/resume/upload, /api/naukri/sync-resume,
        /api/automation/respond, /api/automation/start, /api/automation/stop,
        /api/automation/status, /api/jobs, /api/jobs/clear, /api/logs, /api/logs/clear
"""

import os
import asyncio
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, File, UploadFile
from pydantic import BaseModel
from sqlmodel import Session, select, delete
from sqlalchemy import outerjoin
from loguru import logger
from datetime import datetime, timezone

from utils.database import (
    engine, init_db, JobRepository, UserResume, Job, Application,
)
from api.deps import get_current_user_id
from api.services.profile_service import save_user_profile
from api.services.settings_service import get_user_settings
from core.state import AutomationStateManager, current_user_id
from run_pipeline import run_realtime_pipeline

router = APIRouter(tags=["Automation"])

ROOT_DIR = Path(__file__).resolve().parent.parent.parent

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class TerminalResponse(BaseModel):
    response: str


# ---------------------------------------------------------------------------
# Naukri resume sync helpers (kept here — only used in this module)
# ---------------------------------------------------------------------------

async def automate_naukri_resume_upload(user_id: int, file_path: str) -> bool:
    from browser.playwright_manager import PlaywrightManager
    from browser.login import LoginManager

    logger.info("Initializing Playwright browser for Naukri profile update...")
    settings = get_user_settings(user_id)
    proxy_url = settings.get("proxy_url", "").strip() or None
    from browser.user_agents import get_random_ua
    selected_ua = get_random_ua()

    pm = PlaywrightManager(
        headless=settings.get("headless", True),
        user_id=user_id,
        proxy=proxy_url,
        user_agent=selected_ua
    )
    await pm.start()

    try:
        logged_in = await LoginManager.ensure_login("naukri", pm, user_id=user_id)
        if not logged_in:
            logger.error("Unable to update Naukri resume: Login failure.")
            return False

        page = pm.page
        logger.info("Navigating to Naukri profile page...")
        await page.goto("https://www.naukri.com/mnjuser/profile", wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(6000)
        logger.info(f"Uploading resume from server path: {file_path}")

        success = False
        try:
            file_input_selector = 'input[type="file"]'
            await page.wait_for_selector(file_input_selector, state="attached", timeout=30000)
            inputs = page.locator(file_input_selector)
            count = await inputs.count()
            logger.info(f"Found {count} file input element(s) on Naukri profile page.")
            for i in range(count):
                try:
                    await inputs.nth(i).set_input_files(file_path)
                    logger.info(f"Resume uploaded via file input index {i}.")
                    success = True
                    break
                except Exception as ex:
                    logger.warning(f"Failed to set file on input index {i}: {ex}")
        except Exception as e:
            logger.warning(f"Direct file input upload failed: {e}. Trying button trigger fallback...")

        if not success:
            try:
                btn_locators = [
                    "button:has-text('Update resume')", "button:has-text('Update Resume')",
                    "span:has-text('Update resume')", "span:has-text('Update Resume')",
                    "label:has-text('Update resume')", "label:has-text('Update Resume')",
                    ".attachCV", "#attachCV", "text='Update resume'", "text='Upload resume'",
                ]
                btn = None
                for selector in btn_locators:
                    try:
                        await page.wait_for_selector(selector, state="visible", timeout=2000)
                        loc = page.locator(selector)
                        if await loc.count() > 0 and await loc.first.is_visible():
                            btn = loc.first
                            logger.info(f"Found visible button with selector: {selector}")
                            break
                    except Exception:
                        continue
                if btn:
                    async with page.expect_file_chooser(timeout=10000) as fc_info:
                        await btn.click()
                    file_chooser = await fc_info.value
                    await file_chooser.set_files(file_path)
                    logger.info("Resume uploaded using file chooser event.")
                    success = True
                else:
                    logger.error("Could not find resume upload/update button on page.")
            except Exception as e:
                logger.error(f"File chooser upload failed: {e}")

        if success:
            await page.wait_for_timeout(5000)
            toast = page.locator(".toast, .message, div:has-text('uploaded')").first
            if await toast.count() > 0 and await toast.is_visible():
                logger.info(f"Naukri notification: '{await toast.inner_text()}'")
            logger.info("Successfully updated resume on Naukri profile page!")
            return True
        else:
            logger.error("Resume upload flow failed to complete.")
            try:
                os.makedirs("screenshots", exist_ok=True)
                await page.screenshot(path="screenshots/naukri_upload_failure.png")
            except Exception as se:
                logger.error(f"Failed to save failure screenshot: {se}")
            return False

    except Exception as e:
        logger.error(f"Unexpected error during Naukri resume sync: {e}")
        return False
    finally:
        await asyncio.shield(pm.close())
        logger.info("Playwright browser closed.")


async def run_naukri_sync_wrapper(user_id: int, file_path: str):
    token = current_user_id.set(user_id)
    state = AutomationStateManager.get_state(user_id)
    try:
        state.is_running = True
        state.waiting_for_input = False
        logger.info("Starting Naukri Resume Sync Automation...")
        success = await automate_naukri_resume_upload(user_id, file_path)
        if success:
            logger.info("Naukri Resume Sync Automation completed successfully.")
        else:
            logger.error("Naukri Resume Sync Automation failed.")
    except Exception as e:
        logger.error(f"Error during resume sync: {e}")
    finally:
        state.is_running = False
        state.task = None
        current_user_id.reset(token)


# ---------------------------------------------------------------------------
# Pipeline wrapper
# ---------------------------------------------------------------------------

async def run_pipeline_wrapper(user_id: int):
    """Background task executing the unified pipeline."""
    token = current_user_id.set(user_id)
    state = AutomationStateManager.get_state(user_id)
    try:
        state.is_running = True
        state.waiting_for_input = False
        logger.info(f"Background Automation run started for user ID: {user_id}.")

        async def handle_pipeline_input(prompt: str, options: list = None, timeout: float = None) -> str:
            state.input_prompt = prompt
            sanitized_options = []
            if options:
                for opt in options:
                    if isinstance(opt, (list, tuple)):
                        sanitized_options.append(str(opt[0]))
                    else:
                        sanitized_options.append(str(opt))
            state.input_options = sanitized_options
            state.user_response = ""
            state.waiting_for_input = True
            logger.warning(f"[ACTION REQUIRED] {prompt}")
            if sanitized_options:
                for idx, opt in enumerate(sanitized_options):
                    logger.warning(f"  [{idx + 1}] {opt}")

            start_time = asyncio.get_event_loop().time()
            while state.waiting_for_input:
                if timeout is not None:
                    elapsed = asyncio.get_event_loop().time() - start_time
                    if elapsed >= timeout:
                        logger.warning(f"Timeout of {timeout}s reached; resuming with default answer.")
                        state.waiting_for_input = False
                        return ""
                await asyncio.sleep(0.5)
            return state.user_response

        await run_realtime_pipeline(user_id=user_id, input_handler=handle_pipeline_input)
        logger.info("Background Automation run completed successfully.")
    except Exception as e:
        logger.error(f"Background Automation run encountered an error: {e}")
    finally:
        state.is_running = False
        state.task = None
        state.waiting_for_input = False
        current_user_id.reset(token)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/api/resume/status")
def get_resume_status(user_id: int = Depends(get_current_user_id)):
    with Session(engine) as session:
        db_resume = session.exec(select(UserResume).where(UserResume.user_id == user_id)).first()
        if db_resume:
            return {
                "has_resume": True,
                "filename": db_resume.filename,
                "uploaded_at": db_resume.uploaded_at.isoformat(),
            }
        return {"has_resume": False}


@router.post("/api/resume/upload")
async def upload_resume(file: UploadFile = File(...), user_id: int = Depends(get_current_user_id)):
    file_ext = os.path.splitext(file.filename)[1].lower()
    if file_ext not in [".pdf", ".docx", ".doc"]:
        raise HTTPException(status_code=400, detail="Invalid file type. Only PDF and Word files (.pdf, .docx, .doc) are supported.")
    try:
        contents = await file.read()
        MAX_RESUME_SIZE = 10 * 1024 * 1024  # 10 MB
        if len(contents) > MAX_RESUME_SIZE:
            raise HTTPException(status_code=400, detail="File too large. Maximum allowed size is 10 MB.")

        with Session(engine) as session:
            db_resume = session.exec(select(UserResume).where(UserResume.user_id == user_id)).first()
            if db_resume:
                db_resume.filename = file.filename
                db_resume.file_data = contents
                # Fix #7: Use timezone-aware datetime
                db_resume.uploaded_at = datetime.now(timezone.utc).replace(tzinfo=None)
                session.add(db_resume)
            else:
                session.add(UserResume(user_id=user_id, filename=file.filename, file_data=contents))
            session.commit()

        resumes_dir = ROOT_DIR / "data" / "resumes" / str(user_id)
        if resumes_dir.exists():
            for f in resumes_dir.glob("resume*"):
                try:
                    f.unlink()
                except Exception as e:
                    logger.warning(f"Could not delete old resume file {f}: {e}")
        else:
            resumes_dir.mkdir(parents=True, exist_ok=True)

        disk_path = resumes_dir / f"resume{file_ext}"
        with open(disk_path, "wb") as f:
            f.write(contents)

        logger.info(f"Saved resume {file.filename} for user ID {user_id}.")

        try:
            settings = get_user_settings(user_id)
            extracted_text = ""
            if file_ext == ".pdf":
                from api.utils import extract_text_from_pdf
                extracted_text = extract_text_from_pdf(contents)
            elif file_ext == ".docx":
                from api.utils import extract_text_from_docx
                extracted_text = extract_text_from_docx(contents)

            if extracted_text.strip():
                from api.utils import parse_resume_with_llm
                parsed_profile = await parse_resume_with_llm(extracted_text, settings)
                if parsed_profile:
                    save_user_profile(user_id, parsed_profile)
                    logger.info("Successfully parsed and updated candidate profile from resume.")
        except Exception as e:
            logger.warning(f"Failed to auto-parse uploaded resume: {e}")

        return {"status": "success", "filename": file.filename}
    except Exception as e:
        logger.error(f"Failed to upload resume: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/naukri/sync-resume")
async def sync_resume(user_id: int = Depends(get_current_user_id)):
    state = AutomationStateManager.get_state(user_id)
    if state.is_running:
        raise HTTPException(status_code=400, detail="An automation process is already running.")

    with Session(engine) as session:
        db_resume = session.exec(select(UserResume).where(UserResume.user_id == user_id)).first()
        if not db_resume:
            raise HTTPException(status_code=400, detail="No resume uploaded yet. Please upload a resume first.")

        resumes_dir = ROOT_DIR / "data" / "resumes" / str(user_id)
        resumes_dir.mkdir(parents=True, exist_ok=True)
        file_ext = os.path.splitext(db_resume.filename)[1].lower()
        file_path = resumes_dir / f"resume{file_ext}"

        with open(file_path, "wb") as f:
            f.write(db_resume.file_data)

    try:
        settings = get_user_settings(user_id)
        extracted_text = ""
        if file_ext == ".pdf":
            from api.utils import extract_text_from_pdf
            extracted_text = extract_text_from_pdf(db_resume.file_data)
        elif file_ext == ".docx":
            from api.utils import extract_text_from_docx
            extracted_text = extract_text_from_docx(db_resume.file_data)

        if extracted_text.strip():
            from api.utils import parse_resume_with_llm
            parsed_profile = await parse_resume_with_llm(extracted_text, settings)
            if parsed_profile:
                save_user_profile(user_id, parsed_profile)
                logger.info(f"Successfully synced DB profile for user ID {user_id}.")
    except Exception as e:
        logger.warning(f"Internal profile DB sync warning: {e}")

    loop = asyncio.get_running_loop()
    state.task = loop.create_task(run_naukri_sync_wrapper(user_id, str(file_path)))
    return {"status": "success", "message": "Resume synced to internal profile DB & Naukri portal sync triggered."}


@router.post("/api/automation/respond")
def respond_automation(data: TerminalResponse, user_id: int = Depends(get_current_user_id)):
    """Receive live response from dashboard terminal input."""
    state = AutomationStateManager.get_state(user_id)
    state.user_response = data.response
    state.waiting_for_input = False
    logger.info(f"Interactive response submitted for user {user_id}: '{data.response}'")
    return {"status": "success", "message": "Response submitted."}


@router.post("/api/automation/start")
async def start_automation(user_id: int = Depends(get_current_user_id)):
    """Trigger the job apply pipeline in a background task."""
    state = AutomationStateManager.get_state(user_id)
    if state.is_running:
        return {"status": "already_running", "message": "Automation is already in progress."}

    init_db()
    state.logs = []
    state.log_counter = 0
    loop = asyncio.get_running_loop()
    state.task = loop.create_task(run_pipeline_wrapper(user_id))
    return {"status": "success", "message": "Automation triggered successfully."}


@router.post("/api/automation/stop")
async def stop_automation(user_id: int = Depends(get_current_user_id)):
    """Cancel the active automation run."""
    state = AutomationStateManager.get_state(user_id)
    if not state.is_running or not state.task:
        return {"status": "not_running", "message": "Automation is not currently running."}

    logger.info(f"Request received to cancel background automation for user {user_id}...")
    state.task.cancel()
    state.is_running = False
    state.task = None
    state.waiting_for_input = False
    return {"status": "success", "message": "Automation execution stopped."}


@router.post("/api/automation/cancel-apply")
async def cancel_auto_apply(user_id: int = Depends(get_current_user_id)):
    """Signal the running pipeline to skip auto-apply for remaining jobs."""
    state = AutomationStateManager.get_state(user_id)
    if not state.is_running:
        return {"status": "not_running", "message": "No active automation to cancel apply for."}
    state.cancel_auto_apply = True
    logger.info(f"User {user_id} cancelled auto-apply phase mid-run.")
    return {"status": "success", "message": "Auto-apply cancelled. Remaining jobs will be skipped (no application submitted)."}


@router.get("/api/automation/status")
def get_automation_status(user_id: int = Depends(get_current_user_id)):
    """Check automation status, current logs size, and database metrics."""
    try:
        stats = JobRepository.get_stats(user_id=user_id)
    except Exception as e:
        logger.error(f"Error querying database stats: {e}")
        stats = {"scraped": 0, "matched": 0, "applied": 0, "failed": 0, "pending": 0}

    state = AutomationStateManager.get_state(user_id)
    return {
        "is_running": state.is_running,
        "waiting_for_input": state.waiting_for_input,
        "input_prompt": state.input_prompt,
        "input_options": state.input_options,
        "cancel_auto_apply": state.cancel_auto_apply,
        "stats": stats,
    }


@router.get("/api/jobs")
def get_jobs(user_id: int = Depends(get_current_user_id)):
    """Fetch scraped job applications from SQLite database."""
    try:
        with Session(engine) as session:
            # Fix #5: Single JOIN query instead of N+1 loop
            j = Job
            a = Application
            joined = outerjoin(
                j, a,
                (a.job_id == j.id) & (a.user_id == user_id)
            )
            rows = session.exec(
                select(j, a)
                .select_from(joined)
                .where(j.user_id == user_id)
                .order_by(j.scraped_at.desc())
            ).all()

            result = []
            for job_obj, app_rec in rows:
                job_dict = job_obj.model_dump()
                job_dict["applied_at"] = app_rec.applied_at.isoformat() if app_rec and app_rec.applied_at else None
                job_dict["company_name"] = (app_rec.company_name if app_rec else None) or job_obj.company
                if not job_dict.get("date_of_publish"):
                    job_dict["date_of_publish"] = job_obj.posted_date or "N/A"
                if not job_dict.get("date_of_applied"):
                    job_dict["date_of_applied"] = job_dict["applied_at"]
                result.append(job_dict)
            return result
    except Exception as e:
        logger.error(f"Failed to query jobs list: {e}")
        return []


@router.post("/api/jobs/clear")
def clear_jobs_history(user_id: int = Depends(get_current_user_id)):
    """Delete all scraped job entries and application records for the active user."""
    try:
        from utils.database import JobRepository
        JobRepository.clear_all_jobs(user_id)
        logger.info(f"Cleared all scraped jobs, application history, and QA cache for user ID {user_id}.")
        return {"status": "success", "message": "History cleared successfully."}
    except Exception as e:
        logger.error(f"Failed to clear history for user {user_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/logs")
def get_logs(last_id: int = 0, user_id: int = Depends(get_current_user_id)):
    """Return the recent captured execution logs."""
    state = AutomationStateManager.get_state(user_id)
    reset_client = False
    if last_id > state.log_counter:
        reset_client = True
        last_id = 0
    new_logs = [log for log in state.logs if log["id"] > last_id]
    return {"logs": new_logs, "reset": reset_client}


@router.post("/api/logs/clear")
def clear_logs(user_id: int = Depends(get_current_user_id)):
    """Clear captured execution logs manually."""
    state = AutomationStateManager.get_state(user_id)
    state.logs = []
    state.log_counter = 0
    logger.info(f"Execution logs cleared via UI console for user ID {user_id}.")
    return {"status": "success", "message": "Logs cleared successfully."}
