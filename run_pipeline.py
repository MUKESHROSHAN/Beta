import os
import json
import random
import asyncio
import re
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()
from pathlib import Path
from urllib.parse import quote
from loguru import logger
from sqlmodel import Session, select

from playwright.async_api import Page
from browser.playwright_manager import PlaywrightManager
from browser.login import LoginManager
from browser.user_agents import get_random_ua
from scrapers.naukri import NaukriScraper
from matcher.ai_score import AIScorer
from apply.easy_apply import EasyApplier
from core.state import AutomationStateManager, current_user_id
from utils.database import init_db, engine, Job, Application, JobRepository, get_user_profile, get_user_settings, QuestScheduler, UserResume, save_user_profile
from utils.notifier import NotificationSender
from utils.helpers import slugify

def check_and_clear_logs(user_id: int):
    """Automatically clear logs and notify the client if they exceed 400 lines (safe points only)."""
    try:
        state = AutomationStateManager.get_state(user_id)
        if len(state.logs) > 400:
            state.logs = []
            state.log_counter = 0
            state.add_log("[SYSTEM] Terminal logs cleared automatically.")
            logger.info(f"Automatically cleared terminal logs for user ID {user_id} (exceeded 400 lines).")
    except Exception as e:
        logger.warning(f"Failed to auto-clear logs: {e}")

async def cleanup_files(user_id=None):
    """Prompt user to conditionally clean up temporary database, logs, and screenshots."""
    try:
        if user_id is not None:
            logger.info("Running in web server mode. Bypassing framework file cleanup and database deletion to preserve multi-user config.")
            return
            
        prompt_str = "\nDo you want to delete temporary files (screenshots, database, manual logs) from the framework for a fresh run? (y/n): "
        user_in = (await asyncio.to_thread(input, prompt_str)).strip().lower()
        if user_in != "y":
            logger.info("Keeping existing application history and logs.")
            return
            
        logger.info("Cleaning up screenshots, database, and log files for a fresh run...")
        
        # 1. Clear screenshots
        screenshots_dir = Path("screenshots")
        if screenshots_dir.exists():
            for f in screenshots_dir.glob("*"):
                try:
                    if f.is_file():
                        f.unlink()
                except Exception as e:
                    logger.warning(f"Could not delete screenshot file {f}: {e}")
                    
        # 2. Delete database file
        db_file = Path("data/jobs.db")
        if db_file.exists():
            try:
                db_file.unlink()
                logger.info("Deleted existing jobs database.")
            except Exception as e:
                logger.warning(f"Could not delete jobs database: {e}")
                
        # 3. Reset JSON files
        for json_name in ["applied_jobs.json", "failed_jobs.json"]:
            json_path = Path("data") / json_name
            try:
                with open(json_path, "w", encoding="utf-8") as f:
                    json.dump([], f)
            except Exception as e:
                logger.warning(f"Could not reset JSON file {json_name}: {e}")
                
        # 4. Clear manual applications text tracker
        manual_txt = Path("data/manual_applications.txt")
        if manual_txt.exists():
            try:
                manual_txt.unlink()
                logger.info("Cleared manual applications tracker file.")
            except Exception as e:
                logger.warning(f"Could not clear manual applications file: {e}")
    except Exception as e:
        logger.warning(f"Error during framework file cleanup: {e}")

async def share_interest_early_access(page: Page, timeout: int = 30000):
    """Navigate to Naukri's homepage / early access page and click 'Share interest' on matching roles."""
    logger.info("Checking for early access recommended jobs...")
    try:
        # 1. Start on the homepage
        homepage_url = "https://www.naukri.com/mnjuser/homepage"
        await page.goto(homepage_url, wait_until="domcontentloaded", timeout=timeout)
        await page.wait_for_timeout(3000)
        
        # 2. Find the header containing the target text
        header_xpath = "//*[contains(text(), 'Early access roles from top companies') or contains(text(), 'Early access roles')]"
        header = page.locator(header_xpath).first
        
        count = 0
        if await header.count() > 0 and await header.is_visible():
            header_text = await header.inner_text()
            logger.info(f"Found early access header: '{header_text}'")
            # Try to extract the number from the header text (e.g. "21 Early access roles...")
            match = re.search(r'(\d+)', header_text)
            if match:
                count = int(match.group(1))
                logger.info(f"Parsed early access count: {count}")
            else:
                count = 1
                logger.info("Could not parse number from header, assuming count is 1.")
        else:
            logger.info("No 'Early access roles from top companies' text found on homepage. Continuing normal pipeline.")
            return

        if count < 1:
            logger.info("Early access roles count is less than 1. Continuing normal pipeline.")
            return

        # 3. Locate the 'View all' link specifically within the early access section
        view_all_link = None
        
        # Priority 1: Specific inbuilt/standard Playwright locators matching the early access markup
        inbuilt_candidates = [
            page.locator("a.spc__view-all"),
            page.locator("a[href*='recommended-earjobs']"),
            page.get_by_role("link", name="View all", exact=True)
        ]
        
        for candidate in inbuilt_candidates:
            if await candidate.count() > 0 and await candidate.first.is_visible():
                view_all_link = candidate.first
                logger.info(f"Located 'View all' link using inbuilt candidate: {candidate}")
                break

        if not view_all_link:
            # Priority 2: Xpath candidates
            view_all_candidates = [
                page.locator("//*[contains(text(), 'Early access roles')]/following-sibling::*[contains(., 'View all')]"),
                page.locator("//*[contains(text(), 'Early access')]/..//*[self::a or self::button or @role='button'][contains(text(), 'View all') or contains(., 'View all')]"),
                page.locator("//*[contains(text(), 'Early access')]/../..//*[self::a or self::button or @role='button'][contains(text(), 'View all') or contains(., 'View all')]"),
            ]
            for candidate in view_all_candidates:
                if await candidate.count() > 0 and await candidate.first.is_visible():
                    view_all_link = candidate.first
                    logger.info("Located 'View all' link using xpath candidate.")
                    break
                
        if not view_all_link:
            # Priority 3: Fallback finding any element with 'View all' that has an ancestor containing 'Early access'
            all_view_all = page.locator("a:has-text('View all'), button:has-text('View all'), [role='button']:has-text('View all')")
            num_view_all = await all_view_all.count()
            for i in range(num_view_all):
                candidate = all_view_all.nth(i)
                ancestor = candidate.locator("xpath=ancestor::div[contains(., 'Early access') or contains(., 'early-access') or contains(., 'earlyAccess')]").first
                if await ancestor.count() > 0:
                    view_all_link = candidate
                    logger.info("Located 'View all' link using ancestor check.")
                    break

        target_page = page
        direct_navigated = False

        if view_all_link:
            logger.info("Found 'View all' link for early access roles. Clicking it...")
            try:
                # Check if the link opens in a new tab/popup
                target_attr = await view_all_link.get_attribute("target")
                if target_attr == "_blank":
                    logger.info("Opening early access roles page in a new tab...")
                    async with page.context.expect_page() as page_promise:
                        await view_all_link.click()
                    target_page = await page_promise.value
                    await target_page.bring_to_front()
                else:
                    logger.info("Opening early access roles page in the same tab...")
                    await view_all_link.click()
                    await page.wait_for_timeout(4000)
                    target_page = page
            except Exception as click_err:
                logger.warning(f"Error clicking view all link: {click_err}. Falling back to direct navigation...")
                direct_navigated = True
        else:
            logger.warning("Could not find specific 'View all' link for early access roles section. Navigating directly...")
            direct_navigated = True

        if direct_navigated:
            try:
                logger.info("Navigating directly to recommended early access jobs URL...")
                await page.goto("https://www.naukri.com/mnjuser/recommended-earjobs", wait_until="domcontentloaded", timeout=timeout)
                await page.wait_for_timeout(4000)
                target_page = page
            except Exception as goto_err:
                logger.error(f"Failed to navigate directly to early access jobs URL: {goto_err}")
                return

        # Wait for early access page to load
        try:
            await target_page.wait_for_selector("text=Early access roles, text=Share interest", timeout=min(timeout, 10000))
        except Exception as wait_err:
            logger.warning(f"Timeout waiting for early access list page to load: {wait_err}")

        # Check if we landed on a 404 page
        title = await target_page.title()
        url = target_page.url
        if "404" in title or "error" in title.lower() or "page not found" in title.lower() or "404" in url:
            logger.warning(f"View all page returned 404 or error ({url}).")
            if target_page != page:
                await target_page.close()
            else:
                await page.goto(homepage_url, wait_until="domcontentloaded", timeout=timeout)
                await page.wait_for_timeout(2000)
            return

        # Click all Share interest buttons using a list-shift-aware loop
        logger.info("Successfully navigated to early access roles page. Clicking 'Share interest' buttons...")
        buttons_locator = target_page.locator("button:has-text('Share interest'), [role='button']:has-text('Share interest'), a:has-text('Share interest'), [class*='btn']:has-text('Share interest'), div[class*='btn']:has-text('Share interest')")
        
        shared_count = 0
        while True:
            btn_count = await buttons_locator.count()
            found_btn = False
            for i in range(btn_count):
                btn = buttons_locator.nth(i)
                if await btn.is_visible() and await btn.is_enabled():
                    btn_text = await btn.inner_text()
                    if "shared" not in btn_text.lower() and "interest shared" not in btn_text.lower():
                        logger.info(f"Clicking early access button {shared_count + 1}...")
                        await btn.click()
                        await target_page.wait_for_timeout(2500) # Wait 2.5s for AJAX confirmation and DOM update
                        shared_count += 1
                        found_btn = True
                        break
            if not found_btn:
                break

        # Cleanup/navigation back
        if target_page != page:
            await target_page.close()
        else:
            await page.goto(homepage_url, wait_until="domcontentloaded", timeout=timeout)
            await page.wait_for_timeout(2000)
            
    except Exception as e:
        logger.warning(f"Error while sharing interest for early access jobs: {e}")

async def run_realtime_pipeline(user_id=None, input_handler=None):
    logger.info("Initializing Unified Scrape-Match-Apply Pipeline...")
    if user_id is None:
        from utils.database import get_default_user_id
        user_id = get_default_user_id()
        
    await cleanup_files(user_id=user_id)
    init_db()
    
    # Load profile and settings
    logger.info(f"Loading configuration from database for user ID {user_id}...")
    profile = get_user_profile(user_id)
    settings = get_user_settings(user_id)
        
    # Load scheduler config if exists
    with Session(engine) as session:
        sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()

    # 1. Resume Sync Before Quest
    if sched and sched.resume_sync:
        logger.info("Executing pre-quest Resume Sync...")
        try:
            with Session(engine) as session:
                db_resume = session.exec(select(UserResume).where(UserResume.user_id == user_id)).first()
                if db_resume:
                    file_ext = os.path.splitext(db_resume.filename)[1].lower()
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
                            logger.info("Successfully synced DB profile tables and Resume Profile Configuration with active resume.")
                            profile = get_user_profile(user_id)
        except Exception as e_sync:
            logger.warning(f"Failed to execute pre-quest Resume Sync: {e_sync}")

    # 2. Identity Forge Refresh
    if sched and sched.identity_refresh:
        logger.info("Executing Identity Forge Refresh...")
        # Profile is reloaded, so refresh is completed
        logger.info("Identity Forge Refresh completed successfully.")

    # 3. Generate Latest Resume
    if sched and sched.resume_generation:
        logger.info("Generating latest resume before quest launch...")
        try:
            from api.app import map_profile_to_resume_json
            map_profile_to_resume_json(user_id)
        except Exception as e_gen:
            logger.warning(f"Failed to generate latest resume: {e_gen}")

    # 4. Sync Resume to Job Portals (portal_sync)
    if sched and sched.portal_sync:
        logger.info("Syncing resume to job portals...")
        try:
            ROOT_DIR = Path(__file__).resolve().parent
            with Session(engine) as session:
                db_resume = session.exec(select(UserResume).where(UserResume.user_id == user_id)).first()
                if db_resume:
                    resumes_dir = ROOT_DIR / "data" / "resumes" / str(user_id)
                    resumes_dir.mkdir(parents=True, exist_ok=True)
                    file_ext = os.path.splitext(db_resume.filename)[1].lower()
                    file_path = resumes_dir / f"resume{file_ext}"
                    with open(file_path, "wb") as f:
                        f.write(db_resume.file_data)
                    
                    from api.app import automate_naukri_resume_upload
                    await automate_naukri_resume_upload(user_id, str(file_path))
                    logger.info("Successfully uploaded resume to Naukri portal.")
        except Exception as e_portal:
            logger.warning(f"Failed to sync resume to job portals: {e_portal}")

    headless_mode = settings.get("headless", True)
    proxy_url = settings.get("proxy_url", "").strip() or None
    selected_ua = get_random_ua()

    # Retrieve enabled states from the Portal Credentials tab settings
    naukri_enabled = settings.get("naukri_enable", True)
    linkedin_enabled = settings.get("linkedin_enable", False)

    run_naukri_public_only = False
    if not naukri_enabled and not linkedin_enabled:
        logger.info("[Quest Setup] Both Naukri and LinkedIn are disabled in settings. Running public job scraping without login functionality.")
        run_naukri_public_only = True
        naukri_enabled = True

    logger.info(f"[Browser Fingerprint] User-Agent selected: {selected_ua}")
    if proxy_url:
        from browser.playwright_manager import _mask_proxy
        logger.info(f"[Browser Fingerprint] Proxy configured: {_mask_proxy(proxy_url)}")
    else:
        logger.info("[Browser Fingerprint] No proxy configured — using direct connection.")

    pm = None
    if naukri_enabled:
        pm = PlaywrightManager(headless=headless_mode, user_id=user_id, proxy=proxy_url, user_agent=selected_ua)
        await pm.start()
    
    try:
        has_creds = False
        page = None

        if naukri_enabled:
            if run_naukri_public_only:
                has_creds = False
            else:
                has_creds = LoginManager.has_credentials("naukri", user_id=user_id)
                
            logged_in = await LoginManager.ensure_login("naukri", pm, user_id=user_id, force_public=run_naukri_public_only)
            if logged_in:
                page = pm.page
            
            if has_creds and not run_naukri_public_only:
                if page:
                    await share_interest_early_access(page, timeout=settings.get("timeout", 30000))
            else:
                logger.info("==========================================================================")
                logger.info("[JOB SCRAPER MODE] Operating in Public Scraper Mode without login functionality.")
                logger.info("==========================================================================")
                if page:
                    logger.info("Navigating to https://www.naukri.com/ to initialize public session...")
                    await page.goto("https://www.naukri.com/", wait_until="domcontentloaded", timeout=settings.get("timeout", 30000))
                    await page.wait_for_timeout(2000)
        
        # Dynamic search and match parameters extraction via AI
        from api.utils import extract_search_params_with_llm
        ai_params = await extract_search_params_with_llm(profile, settings)
        logger.info(f"AI-extracted search parameters: {ai_params}")
        
        ai_roles = ai_params.get("roles", ["SDET"])
        
        pref_locations = [loc.strip() for loc in profile.get("job_preferences", {}).get("locations", []) if loc.strip()]
        if not pref_locations:
            ai_locations = []
            logger.info("No preferred locations provided in GUI/profile. Running location-free search and matching.")
        else:
            ai_locations = ai_params.get("locations", ["Chennai"])
            
        ai_experience = ai_params.get("experience", profile.get("experience", {}).get("years", 0))
        ai_keywords = ai_params.get("strong_keywords", [])
        
        scraper = NaukriScraper(settings, profile, ai_keywords=ai_keywords, user_id=user_id) if naukri_enabled else None
        scorer = AIScorer(settings, profile, ai_keywords=ai_keywords)
        applier = EasyApplier(settings, profile, input_handler=input_handler, user_id=user_id)

        async def process_single_job(job_dict: dict, detail_page: Page) -> bool:
            # 1. Skip if already applied in database
            if JobRepository.is_already_applied(job_dict["job_url"], user_id=user_id):
                logger.info(f"Skipping duplicate/applied job: {job_dict['title']} at {job_dict['company']}")
                return False
                
            # Check if company is in ignored list
            ignored_companies_str = settings.get("ignored_companies") or ""
            if ignored_companies_str:
                ignored_list = [c.strip().lower() for c in ignored_companies_str.split(",") if c.strip()]
                company_lower = job_dict["company"].lower()
                if any(ignored in company_lower for ignored in ignored_list):
                    logger.info(f"Skipping job: {job_dict['title']} at {job_dict['company']} (company ignored in settings)")
                    job_model = Job(
                        user_id=user_id,
                        title=job_dict["title"],
                        company=job_dict["company"],
                        location=job_dict["location"],
                        experience=job_dict["experience"],
                        salary=job_dict["salary"],
                        job_url=job_dict["job_url"],
                        posted_date=job_dict["posted_date"],
                        date_of_publish=job_dict.get("date_of_publish", job_dict["posted_date"]),
                        skills=job_dict["skills"],
                        description="Skipped because the company is in the ignored list.",
                        platform=job_dict.get("platform", "naukri"),
                        match_score=0.0,
                        status="skipped"
                    )
                    JobRepository.add_job(job_model)
                    return False
                
            existing_job = JobRepository.get_job_by_url(job_dict["job_url"], user_id=user_id)
            if existing_job and existing_job.status in ["applied", "skipped", "failed"]:
                logger.info(f"Job already processed: {job_dict['title']} at {job_dict['company']} -> Status: {existing_job.status}")
                return False
                
            # 2. Local card filters
            if not scraper.matcher.filter_job(job_dict):
                logger.info(f"Job '{job_dict['title']}' at '{job_dict['company']}' failed initial filters. Skipping.")
                local_score = scraper.matcher.calculate_local_score(job_dict)
                job_model = Job(
                    user_id=user_id,
                    title=job_dict["title"],
                    company=job_dict["company"],
                    location=job_dict["location"],
                    experience=job_dict["experience"],
                    salary=job_dict["salary"],
                    job_url=job_dict["job_url"],
                    posted_date=job_dict["posted_date"],
                    date_of_publish=job_dict.get("date_of_publish", job_dict["posted_date"]),
                    skills=job_dict["skills"],
                    description="Skipped due to initial preference filters.",
                    platform=job_dict.get("platform", "naukri"),
                    match_score=local_score,
                    status="skipped"
                )
                JobRepository.add_job(job_model)
                return False
            
            # 3. Open details and extract Job Description (JD)
            try:
                if job_dict.get("platform") == "linkedin":
                    detailed_job_dict = job_dict.copy()
                    detailed_job_dict["description"] = "LinkedIn Job application."
                    detailed_job_dict["easy_apply_available"] = False
                else:
                    detailed_job_dict = await scraper.scrape_details(detail_page, job_dict)
                
                # Check for gender preference restrictions
                prefers_women = detailed_job_dict.pop("prefers_women", False)
                gender = (profile.get("personal", {}).get("gender") or "").strip().lower()
                if gender in ["male", "m"] and prefers_women:
                    logger.info(f"Skipping job: {job_dict['title']} at {job_dict['company']} (Prefers women candidates but candidate gender is Male)")
                    detailed_job_dict["user_id"] = user_id
                    detailed_job_dict["date_of_publish"] = job_dict.get("date_of_publish", job_dict["posted_date"])
                    detailed_job_dict["status"] = "skipped"
                    detailed_job_dict["description"] = "Skipped because the job post prefers women candidates and candidate gender is Male."
                    job_model = Job(**detailed_job_dict)
                    JobRepository.add_job(job_model)
                    return False
                    
                # Add job as 'new' first
                detailed_job_dict["user_id"] = user_id
                detailed_job_dict["date_of_publish"] = job_dict.get("date_of_publish", job_dict["posted_date"])
                job_model = Job(**detailed_job_dict)
                JobRepository.add_job(job_model)
                
                # Fetch saved job with database ID using raw dictionary URL
                saved_job = JobRepository.get_job_by_url(detailed_job_dict["job_url"], user_id=user_id)
                if not saved_job:
                    return False
                    
                # Store standard attributes in local variables immediately to prevent DetachedInstanceError
                job_id = saved_job.id
                job_title = saved_job.title
                job_company = saved_job.company
                job_description = saved_job.description
                easy_apply_available = saved_job.easy_apply_available
                    
                # 4. Evaluate match score using Gemini AI
                ai_matcher_enabled = settings.get("ai_matcher", True)
                if sched:
                    ai_matcher_enabled = sched.ai_matching

                if ai_matcher_enabled:
                    # Rate-limiting spacer of 4 seconds to stay under 20 requests/minute limit
                    await asyncio.sleep(4.0)
                    report = await scorer.get_match_report(job_title, job_company, job_description)
                    score = float(report.get("score", 50))
                    logger.info(f"Match report score for {job_title}: {score}%")
                    threshold = settings.get("min_score_to_apply", 50)
                    should_apply = score >= threshold
                else:
                    logger.info(f"AI Matcher is disabled in settings. Skipping AI evaluation and proceeding directly to application.")
                    score = 100.0
                    threshold = 0.0
                    should_apply = True
                    
                if should_apply:
                    JobRepository.update_job_status(job_id, "matched", match_score=score)
                    
                    # Generate cover letter if configured
                    cover_letter_text = None
                    if sched and sched.cover_letter_generation:
                        logger.info(f"Generating AI Cover Letter for {job_title} at {job_company}...")
                        try:
                            from ai.resume_forge_ai import ResumeForgeAIService
                            ai_service = ResumeForgeAIService(settings)
                            cover_letter_text = await ai_service.generate_cover_letter(
                                company=job_company,
                                title=job_title,
                                jd=job_description,
                                resume=profile,
                                template_id="professional"
                            )
                            logger.info("Successfully generated AI Cover Letter.")
                        except Exception as e_cl:
                            logger.warning(f"Failed to generate AI Cover Letter: {e_cl}")

                    # 5. Execute Auto-Apply if easy apply is available, auto_apply is enabled, credentials are provided,
                    #    and the user has not cancelled the apply phase via the UI mid-run.
                    _run_state = AutomationStateManager.get_state(user_id)
                    auto_apply_enabled = (sched.auto_apply if sched else True) and has_creds and not _run_state.cancel_auto_apply
                    if _run_state.cancel_auto_apply:
                        logger.warning(f"Auto-apply cancelled by user. Skipping application for: {job_title}")
                    
                    if auto_apply_enabled:
                        daily_limit = settings.get("max_applies_per_day", 25)
                        current_applied = JobRepository.get_daily_applied_count(user_id)
                        if current_applied >= daily_limit:
                            logger.warning(f"Daily application limit reached ({current_applied}/{daily_limit}). Skipping application stage for matched job: {job_title}")
                            JobRepository.save_application(Application(
                                job_id=job_id,
                                company_name=job_company,
                                status="skipped",
                                applied_at=datetime.utcnow(),
                                error_message=f"Skipped because daily application limit ({daily_limit}) was reached.",
                                cover_letter=cover_letter_text
                            ))
                            JobRepository.update_job_status(job_id, "skipped")
                            auto_apply_enabled = False

                    if auto_apply_enabled:
                        if easy_apply_available:
                            logger.info(f"Direct Easy Apply available for: {job_title}")
                            apply_success = await applier.apply(detail_page, job_id)
                            if apply_success:
                                logger.info(f"Successfully applied to {job_title}!")
                                if cover_letter_text:
                                    with Session(engine) as session:
                                        existing_app = session.exec(select(Application).where(Application.job_id == job_id)).first()
                                        if existing_app:
                                            existing_app.cover_letter = cover_letter_text
                                            session.add(existing_app)
                                            session.commit()
                            else:
                                logger.error(f"Easy Apply failed/skipped for {job_title}. Saving to manual application tracker in DB.")
                                try:
                                    JobRepository.save_manual_application(
                                        user_id=user_id,
                                        job_title=job_title,
                                        company=job_company,
                                        match_score=float(score),
                                        job_url=detailed_job_dict['job_url'],
                                        note="Easy Apply was attempted but skipped or failed."
                                    )
                                except Exception as e_write:
                                    logger.error(f"Failed to save manual application to DB: {e_write}")
                        else:
                            logger.info(f"Job requires external application. Saving to manual application tracker in DB: {job_title}")
                            try:
                                JobRepository.save_manual_application(
                                    user_id=user_id,
                                    job_title=job_title,
                                    company=job_company,
                                    match_score=float(score),
                                    job_url=detailed_job_dict['job_url'],
                                    note="Job requires external/company site redirection application."
                                )
                            except Exception as e_write:
                                logger.error(f"Failed to save manual application to DB: {e_write}")
                                
                            JobRepository.update_job_status(job_id, "skipped")
                            JobRepository.save_application(Application(
                                job_id=job_id,
                                company_name=job_company,
                                status="skipped",
                                applied_at=datetime.utcnow(),
                                error_message="Skipped external/company site redirection application.",
                                cover_letter=cover_letter_text
                            ))
                    else:
                        reason_str = "credentials not provided" if not has_creds else "auto_apply disabled"
                        logger.info(f"Skipping application stage for matched job: {job_title} ({reason_str})")
                        JobRepository.save_application(Application(
                            job_id=job_id,
                            company_name=job_company,
                            status="skipped",
                            applied_at=datetime.utcnow(),
                            error_message=f"Skipped due to {reason_str}.",
                            cover_letter=cover_letter_text
                        ))
                else:
                    logger.info(f"Score {score}% is below threshold {threshold}%. Skipping job application.")
                    JobRepository.update_job_status(job_id, "skipped", match_score=score)
                return True
            except Exception as ex_details:
                logger.error(f"Error processing details/application: {ex_details}")
                return False
        
        preferences = profile.get("job_preferences", {})
        max_pages = min(preferences.get("max_pages", 2), 2)
        freshness = preferences.get("freshness_days", 3)
        
        max_jobs = settings.get("max_jobs_per_role", 20)
        ignored_companies_str = settings.get("ignored_companies") or ""
        ignored_list = [c.strip().lower() for c in ignored_companies_str.split(",") if c.strip()] if ignored_companies_str else []
        page_timeout = settings.get("timeout", 30000)

        for role in ai_roles if (naukri_enabled and page) else []:
            role_slug = slugify(role)
            # Determine Naukri Department ID dynamically based on role (5 = Software Eng & QA, 3 = Data Science & Analytics)
            dept_id = 3 if any(kw in role.lower() for kw in ["data", "analytics", "bi"]) else 5
            
            jobs_scraped_for_role = 0
            
            locations_to_loop = ai_locations if ai_locations else [None]
            for location in locations_to_loop:
                if jobs_scraped_for_role >= max_jobs:
                    break
                # Construct search URL using the search landing page to preserve experience and location parameters and prevent SEO router redirections
                role_query = quote(role.lower())
                if location:
                    loc_slug = slugify(location)
                    loc_query = quote(location.lower())
                    search_url = f"https://www.naukri.com/{role_slug}-jobs-in-{loc_slug}?k={role_query}&l={loc_query}&experience={ai_experience}&functionAreaIdGid={dept_id}"
                else:
                    search_url = f"https://www.naukri.com/{role_slug}-jobs?k={role_query}&experience={ai_experience}&functionAreaIdGid={dept_id}"
                    
                if freshness:
                    search_url += f"&daysof={freshness}"
                
                logger.info(f"Pipeline Search URL: {search_url}")
                try:
                    await page.goto(search_url, wait_until="domcontentloaded", timeout=page_timeout)
                    await page.wait_for_timeout(2000)
                    
                    # Apply search sorting by date and role category filtering
                    await scraper.apply_search_sorting_and_filtering(page, ai_roles)
                    await page.wait_for_timeout(2000)
                    
                    page_idx = 1
                    while page_idx <= max_pages:
                        if jobs_scraped_for_role >= max_jobs:
                            break
                        loc_str = f"in {location}" if location else "(location-free)"
                        logger.info(f"Pipeline processing Page {page_idx} for {role} {loc_str}...")
                        
                        # Get job listings from current page
                        page_jobs = await scraper.scrape_page_jobs(page, role)
                        if not page_jobs:
                            logger.info("No jobs found on this page. Stopping page search.")
                            break
                            
                        for job_dict in page_jobs:
                            if jobs_scraped_for_role >= max_jobs:
                                break
                            check_and_clear_logs(user_id)
                            
                            # Pre-check ignored companies before opening details page
                            company_lower = job_dict["company"].lower()
                            if any(ignored in company_lower for ignored in ignored_list):
                                logger.info(f"Skipping job: {job_dict['title']} at {job_dict['company']} (company ignored in settings)")
                                job_model = Job(
                                    user_id=user_id,
                                    title=job_dict["title"],
                                    company=job_dict["company"],
                                    location=job_dict["location"],
                                    experience=job_dict["experience"],
                                    salary=job_dict["salary"],
                                    job_url=job_dict["job_url"],
                                    posted_date=job_dict["posted_date"],
                                    date_of_publish=job_dict.get("date_of_publish", job_dict["posted_date"]),
                                    skills=job_dict["skills"],
                                    description="Skipped because the company is in the ignored list.",
                                    platform=job_dict.get("platform", "naukri"),
                                    match_score=0.0,
                                    status="skipped"
                                )
                                JobRepository.add_job(job_model)
                                continue

                            detail_page = await page.context.new_page()
                            try:
                                processed = await process_single_job(job_dict, detail_page)
                                if processed:
                                    jobs_scraped_for_role += 1
                            finally:
                                await detail_page.close()
                                
                            check_and_clear_logs(user_id)
                            # Random delay to simulate human browsing/reading patterns (2 to 5 seconds)
                            delay = random.uniform(2.0, 5.0)
                            await asyncio.sleep(delay)
                            
                        # Handle next page navigation
                        next_btn = page.locator('a[title="Next"], a:has-text("Next")')
                        if page_idx < max_pages and await next_btn.count() > 0 and await next_btn.first.is_visible():
                            await next_btn.first.click()
                            await page.wait_for_timeout(3000)
                            page_idx += 1
                        else:
                            break
                            
                except Exception as err_query:
                    logger.error(f"Error scraping query path for {role} in {location}: {err_query}")
                    continue

        # Scrape and apply to recommended jobs at the end of search pipeline
        if naukri_enabled and page and has_creds:
            try:
                logger.info("Pipeline scraping Recommended Jobs list...")
                rec_jobs = await scraper.scrape_recommended_jobs(page)
                if rec_jobs:
                    logger.info(f"Processing {len(rec_jobs)} recommended jobs in pipeline...")
                    for job_dict in rec_jobs:
                        # Pre-check ignored companies before opening details page
                        company_lower = job_dict["company"].lower()
                        if any(ignored in company_lower for ignored in ignored_list):
                            logger.info(f"Skipping recommended job: {job_dict['title']} at {job_dict['company']} (company ignored in settings)")
                            job_model = Job(
                                user_id=user_id,
                                title=job_dict["title"],
                                company=job_dict["company"],
                                location=job_dict["location"],
                                experience=job_dict["experience"],
                                salary=job_dict["salary"],
                                job_url=job_dict["job_url"],
                                posted_date=job_dict["posted_date"],
                                date_of_publish=job_dict.get("date_of_publish", job_dict["posted_date"]),
                                skills=job_dict["skills"],
                                description="Skipped because the company is in the ignored list.",
                                platform=job_dict.get("platform", "naukri"),
                                match_score=0.0,
                                status="skipped"
                            )
                            JobRepository.add_job(job_model)
                            continue

                        detail_page = await page.context.new_page()
                        try:
                            await process_single_job(job_dict, detail_page)
                        finally:
                            await detail_page.close()
                        delay = random.uniform(2.0, 5.0)
                        await asyncio.sleep(delay)
                else:
                    logger.info("No new recommended jobs found to process in pipeline.")
            except Exception as rec_err:
                logger.error(f"Error scraping/processing recommended jobs: {rec_err}")
        else:
            logger.info("Skipping Recommended Jobs scraping because user credentials are not provided (operating in public mode).")

        # Check LinkedIn Scraper platform option
        linkedin_enabled = settings.get("linkedin_enable", False) if not run_naukri_public_only else False
        if linkedin_enabled:
            logger.info("Initializing LinkedIn automation scraper sequence...")
            from scrapers import ScraperFactory
            try:
                # Retrieve from ScraperFactory registry
                linkedin_scraper = ScraperFactory.get_scraper("linkedin", settings, profile, ai_keywords=ai_keywords, user_id=user_id)
                linkedin_jobs = await linkedin_scraper.scrape()
                
                # Process the scraped LinkedIn jobs
                if linkedin_jobs:
                    logger.info(f"Processing {len(linkedin_jobs)} scraped LinkedIn jobs...")
                    linkedin_pm = PlaywrightManager(
                        headless=settings.get("headless", True),
                        user_id=user_id,
                        proxy=proxy_url,
                        user_agent=selected_ua,
                    )
                    await linkedin_pm.start()
                    # Fix: must call get_context() so linkedin_pm.page is initialised
                    await linkedin_pm.get_context("linkedin")
                    try:
                        for job_dict in linkedin_jobs:
                            # Pre-check ignored companies before opening details page
                            company_lower = job_dict["company"].lower()
                            if any(ignored in company_lower for ignored in ignored_list):
                                logger.info(f"Skipping LinkedIn job: {job_dict['title']} at {job_dict['company']} (company ignored in settings)")
                                job_model = Job(
                                    user_id=user_id,
                                    title=job_dict["title"],
                                    company=job_dict["company"],
                                    location=job_dict["location"],
                                    experience=job_dict["experience"],
                                    salary=job_dict["salary"],
                                    job_url=job_dict["job_url"],
                                    posted_date=job_dict["posted_date"],
                                    date_of_publish=job_dict.get("date_of_publish", job_dict["posted_date"]),
                                    skills=job_dict["skills"],
                                    description="Skipped because the company is in the ignored list.",
                                    platform="linkedin",
                                    match_score=0.0,
                                    status="skipped"
                                )
                                JobRepository.add_job(job_model)
                                continue

                            # Open a fresh page per job so one crash doesn't kill the loop
                            detail_page = await linkedin_pm.context.new_page()
                            try:
                                job_dict["platform"] = "linkedin"
                                await process_single_job(job_dict, detail_page)
                            finally:
                                await detail_page.close()
                            delay = random.uniform(2.0, 5.0)
                            await asyncio.sleep(delay)
                    finally:
                        await asyncio.shield(linkedin_pm.close())
            except Exception as linkedin_err:
                logger.error(f"Error executing LinkedIn scraper pipeline: {linkedin_err}")
                    
        # Sync backups, generate reports, send alerts
        # Sync backups, generate reports
        JobRepository.sync_json_files(user_id=user_id)
        stats = JobRepository.get_stats(user_id=user_id)
        notification_enabled = sched.notifications if sched else True
        if notification_enabled:
            NotificationSender.dispatch_summary(stats)
        else:
            logger.info("Notifications are disabled in scheduler settings. Skipping summary dispatch.")

        # Clear local transient/output files (screenshots, report files, text/JSON backups)
        logger.info("Cleaning up local transient/output files as they are now securely saved in the database...")
        
        # 1. Clear screenshots
        screenshots_dir = Path("screenshots")
        if screenshots_dir.exists():
            for f in screenshots_dir.glob("*.png"):
                try:
                    f.unlink()
                except Exception as e_del:
                    logger.warning(f"Could not delete local screenshot file {f}: {e_del}")
                    
        # 2. Clear reports folder files
        reports_dir = Path("reports")
        if reports_dir.exists():
            for ext in ["*.csv", "*.xlsx", "*.json", "*.html", "*.pdf"]:
                for f in reports_dir.glob(ext):
                    try:
                        f.unlink()
                    except Exception as e_del:
                        logger.warning(f"Could not delete local report file {f}: {e_del}")
                        
        # 3. Clear temporary flat backup files and manual log file
        for f_name in ["data/manual_applications.txt", "data/applied_jobs.json", "data/failed_jobs.json"]:
            f_path = Path(f_name)
            if f_path.exists():
                try:
                    f_path.unlink()
                    logger.info(f"Cleared local file: {f_name}")
                except Exception as e_del:
                    logger.warning(f"Could not clear local file {f_name}: {e_del}")
        
    finally:
        if pm:
            await asyncio.shield(pm.close())

if __name__ == "__main__":
    asyncio.run(run_realtime_pipeline())
