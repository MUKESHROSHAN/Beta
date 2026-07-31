import os
import sys
import json
import asyncio
import subprocess
import typer
from pathlib import Path
from loguru import logger
from dotenv import load_dotenv

# Load Environment variables
load_dotenv()

# Initialize logger configuration
import utils.logger


def _get_venv_python() -> str:
    """Return the .venv Python executable if present, else the current interpreter.
    
    This ensures subprocesses always run in the project's virtual environment,
    regardless of which Python (e.g. system Miniconda) invoked main.py.
    """
    root = Path(__file__).resolve().parent
    # Windows: .venv\Scripts\python.exe  |  Unix: .venv/bin/python
    for candidate in [
        root / ".venv" / "Scripts" / "python.exe",
        root / ".venv" / "bin" / "python",
        root / ".venv" / "bin" / "python3",
    ]:
        if candidate.exists():
            return str(candidate)
    return sys.executable  # fallback: whatever Python is running main.py


app = typer.Typer(help="AI Job Apply Automation Command Line Client")

@app.command()
def run():
    """Execute the unified real-time scrape, match, and apply pipeline."""
    logger.info("Initializing unified automation run CLI command...")
    from run_pipeline import run_realtime_pipeline
    asyncio.run(run_realtime_pipeline())

@app.command()
def scrape():
    """Trigger the browser job scrapers."""
    logger.info("Initializing scraping CLI command...")
    from scheduler.job_scheduler import run_automation_flow
    # Trigger full flow (scrapes and saves to DB)
    asyncio.run(run_automation_flow())

@app.command()
def match():
    """Evaluate scraped jobs against Resume Profile using local/AI scoring."""
    logger.info("Running job match evaluations...")
    from utils.database import engine, Job, JobRepository, get_default_user_id, get_user_profile, get_user_settings
    from sqlmodel import Session, select
    from matcher.ai_score import AIScorer
    from api.utils import extract_search_params_with_llm
    
    user_id = get_default_user_id()
    profile = get_user_profile(user_id)
    settings = get_user_settings(user_id)
    
    # Extract AI keywords for matching
    ai_params = asyncio.run(extract_search_params_with_llm(profile, settings))
    ai_keywords = ai_params.get("strong_keywords", [])
    
    scorer = AIScorer(settings, profile, ai_keywords=ai_keywords)
    
    async def evaluate():
        with Session(engine) as session:
            statement = select(Job).where(Job.status == "new")
            new_jobs = session.exec(statement).all()
            if not new_jobs:
                logger.info("No new jobs found to match.")
                return
                
            ignored_companies_str = settings.get("ignored_companies", "")
            ignored_list = [c.strip().lower() for c in ignored_companies_str.split(",") if c.strip()] if ignored_companies_str else []
            
            for job in new_jobs:
                if any(ignored in job.company.lower() for ignored in ignored_list):
                    logger.info(f"Skipping match evaluation for {job.title} at {job.company} (ignored company)")
                    JobRepository.update_job_status(job.id, "skipped", match_score=0.0)
                    continue
                    
                ai_matcher_enabled = settings.get("ai_matcher", True)
                if ai_matcher_enabled:
                    report = await scorer.get_match_report(job.title, job.company, job.description)
                    score = float(report.get("score", 50))
                    status = "matched" if score >= 80 else "skipped"
                else:
                    logger.info(f"AI Matcher is disabled. Skipping AI evaluation for {job.title}.")
                    score = 100.0
                    status = "matched"
                JobRepository.update_job_status(job.id, status, match_score=score)
                logger.info(f"Evaluated {job.title} at {job.company}: {score}% -> {status}")
                
    asyncio.run(evaluate())
    JobRepository.sync_json_files()

@app.command()
def apply():
    """Execute Auto-Apply workflow for all matched jobs."""
    logger.info("Starting Auto-Apply engine execution...")
    
    async def execute_apply():
        from browser.playwright_manager import PlaywrightManager
        from browser.login import LoginManager
        from apply.easy_apply import EasyApplier
        from utils.database import engine, Job, JobRepository, get_default_user_id, get_user_profile, get_user_settings
        from sqlmodel import Session, select
        
        user_id = get_default_user_id()
        profile = get_user_profile(user_id)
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
                logger.error("Failed to log in to Naukri. Halted apply process.")
                return
                
            applier = EasyApplier(settings, profile)
            with Session(engine) as session:
                statement = select(Job).where(Job.status == "matched")
                matched_jobs = session.exec(statement).all()
                if not matched_jobs:
                    logger.info("No matched jobs ready to apply.")
                    return
                    
                for job in matched_jobs:
                    await applier.apply(pm.page, job.id)
                    await asyncio.sleep(2)
        finally:
            await asyncio.shield(pm.close())
            
    asyncio.run(execute_apply())
    from utils.database import JobRepository
    JobRepository.sync_json_files()

@app.command()
def dashboard():
    """Launch the interactive Streamlit Web Dashboard."""
    logger.info("Launching Streamlit dashboard interface...")
    import sys
    # Try to find streamlit in the same directory as python executable (e.g. for venv)
    venv_dir = Path(sys.executable).parent
    streamlit_cmd = venv_dir / "streamlit"
    if os.name == "nt":
        streamlit_cmd = venv_dir / "streamlit.exe"
    
    cmd = [str(streamlit_cmd) if streamlit_cmd.exists() else "streamlit", "run", "dashboard/app.py"]
    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        logger.info("Dashboard shutdown.")

@app.command()
def api(
    reload: bool = typer.Option(False, "--reload", help="Enable auto-reload for development"),
    port: int = typer.Option(8000, "--port", "-p", help="Port to bind the API server to")
):
    """Launch the FastAPI Backend API Server."""
    python_exe = _get_venv_python()
    logger.info(f"Launching Uvicorn API backend server on port {port}...")
    logger.info(f"Using Python: {python_exe}")
    cmd = [python_exe, "-m", "uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", str(port)]
    if reload:
        cmd.append("--reload")
    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        logger.info("FastAPI Server shutdown.")

@app.command()
def scheduler():
    """Start APScheduler daily cron job daemon."""
    from scheduler.job_scheduler import start_scheduler
    start_scheduler()

@app.command()
def report():
    """Generate Excel/PDF/HTML/CSV reports."""
    logger.info("Generating analytics reports...")
    from reports.generator import ReportGenerator
    paths = ReportGenerator.generate_all()
    for fmt, path in paths.items():
        logger.info(f"Exported {fmt.upper()} report -> {path}")

if __name__ == "__main__":
    app()