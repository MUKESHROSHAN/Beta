import asyncio
from datetime import datetime
from loguru import logger
from apscheduler.schedulers.blocking import BlockingScheduler
from utils.database import JobRepository, init_db
from utils.notifier import NotificationSender
from reports.generator import ReportGenerator
from run_pipeline import run_realtime_pipeline

# Define execution flow synchronously wrapping the async tasks
def run_automation_flow_sync():
    """Sync wrapper to execute async orchestration flow within APScheduler thread context."""
    logger.info("Scheduler triggered automation flow run...")
    try:
        asyncio.run(run_realtime_pipeline())
    except Exception as e:
        logger.error(f"Scheduler job execution error: {e}")


async def run_automation_flow():
    """Main orchestration sequence: Scrape -> Match -> Apply -> Report -> Notify."""
    logger.info(f"Automation execution started at {datetime.now()}")
    init_db()
    
    # 1. Scraping Naukri
    from browser.playwright_manager import PlaywrightManager
    from browser.login import LoginManager
    from scrapers.naukri import NaukriScraper
    from utils.database import get_default_user_id, get_user_profile, get_user_settings
    from api.utils import extract_search_params_with_llm
    
    # Load config profile from DB
    user_id = get_default_user_id()
    profile = get_user_profile(user_id)
    settings = get_user_settings(user_id)
    
    # Call AI parameters extraction
    ai_params = await extract_search_params_with_llm(profile, settings)
    ai_keywords = ai_params.get("strong_keywords", [])
        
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
        # Check platforms enabled
        if profile.get("platforms", {}).get("naukri", True):
            logged_in = await LoginManager.ensure_login("naukri", pm, user_id=user_id)
            if logged_in:
                scraper = NaukriScraper(settings, profile, ai_keywords=ai_keywords)
                # Page context
                page = pm.page
                scraped_jobs = await scraper.run_scrape(page)
                logger.info(f"Scraper returned {len(scraped_jobs)} jobs.")
            else:
                logger.error("Unable to execute scraping due to Naukri login failure.")
                
        # 2. Score jobs in Database
        from matcher.ai_score import AIScorer
        from utils.database import engine, Job
        from sqlmodel import Session, select
        
        scorer = AIScorer(settings, profile, ai_keywords=ai_keywords)
        with Session(engine) as session:
            # Query all 'new' status jobs
            statement = select(Job).where(Job.status == "new")
            new_jobs = session.exec(statement).all()
            logger.info(f"Scoring {len(new_jobs)} new jobs via AI Matcher...")
            
            # Get ignored companies list
            ignored_companies_str = settings.get("ignored_companies", "")
            ignored_list = [c.strip().lower() for c in ignored_companies_str.split(",") if c.strip()] if ignored_companies_str else []
            
            for job in new_jobs:
                # Filter by ignored companies
                if any(ignored in job.company.lower() for ignored in ignored_list):
                    logger.info(f"Skipping match evaluation for {job.title} at {job.company} (ignored company)")
                    JobRepository.update_job_status(job.id, "skipped", match_score=0.0)
                    continue
                    
                # Validate against local preferences first to avoid API costs
                job_dict = job.model_dump()
                if not scorer.local_matcher.filter_job(job_dict):
                    local_score = scorer.local_matcher.calculate_local_score(job_dict)
                    logger.info(f"Job {job.title} at {job.company} filtered out by scheduler. Status -> skipped.")
                    JobRepository.update_job_status(job.id, "skipped", match_score=local_score)
                    continue
                    
                report = await scorer.get_match_report(job.title, job.company, job.description)
                score = float(report.get("score", 50))
                
                # Filter criteria validation
                status = "matched" if score >= settings.get("min_score_to_apply", 50) else "skipped"
                JobRepository.update_job_status(job.id, status, match_score=score)
                logger.info(f"Scored job {job.title}: {score}% -> Status: {status}")
                
        # 3. Easy Apply to Matched Jobs
        if settings.get("enable_easy_apply", True):
            from apply.easy_apply import EasyApplier
            applier = EasyApplier(settings, profile, user_id=user_id)
            
            with Session(engine) as session:
                # Query matched jobs
                statement = select(Job).where(Job.status == "matched")
                matched_jobs = session.exec(statement).all()
                logger.info(f"Attempting Easy Apply on {len(matched_jobs)} matched jobs...")
                
                for m_job in matched_jobs:
                    # Execute applying
                    success = await applier.apply(pm.page, m_job.id)
                    await asyncio.sleep(2) # rate limiting throttle
                    
        # Sync DB entries to applied/failed backup JSON files
        JobRepository.sync_json_files()
        
        # 4. Generate Daily Report
        ReportGenerator.generate_all()
        
        # 5. Notify Summary stats
        stats = JobRepository.get_stats()
        NotificationSender.dispatch_summary(stats)
        
    finally:
        await asyncio.shield(pm.close())

def start_scheduler():
    """Start blocking cron scheduler running at 9am, 12pm, 3pm, 6pm."""
    logger.info("Initializing Daily Automation Cron Scheduler (9 AM, 12 PM, 3 PM, 6 PM)...")
    init_db()
    
    scheduler = BlockingScheduler()
    
    # Run at hour 9, 12, 15, 18 (9AM, 12PM, 3PM, 6PM) every day
    scheduler.add_job(
        run_automation_flow_sync, 
        'cron', 
        hour='9,12,15,18', 
        minute=0, 
        id='job_apply_sync_run'
    )
    
    # Add a backup trigger in case user runs scheduler command and wants immediate first-time validation
    logger.info("First run execution scheduled in 5 seconds to verify initial execution...")
    scheduler.add_job(
        run_automation_flow_sync,
        'date',
        run_date=datetime.now(),
        id='test_run_now'
    )
    
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler execution halted.")
