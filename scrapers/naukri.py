import asyncio
from datetime import datetime
from typing import List, Dict, Any
from urllib.parse import quote
from loguru import logger
from playwright.async_api import Page, TimeoutError
from scrapers.base_scraper import BaseScraper
from utils.database import Job, JobRepository
from matcher.resume_matcher import ResumeMatcher
from utils.helpers import slugify

class NaukriScraper(BaseScraper):
    def __init__(self, settings: Dict[str, Any], resume_profile: Dict[str, Any], ai_keywords: List[str] = None, user_id: int = None):
        super().__init__(settings, resume_profile)
        self.user_id = user_id
        self.max_jobs_per_role = settings.get("max_jobs_per_role", 20)
        self.experience = resume_profile["experience"]["years"]
        self.preferences = resume_profile.get("job_preferences", {})
        self.matcher = ResumeMatcher(profile=resume_profile, keywords=ai_keywords)

        
    async def scrape_page_jobs(self, page: Page, role: str) -> List[Dict[str, Any]]:
        """Scrape jobs listed on the current search results page."""
        jobs_scraped = []
        try:
            # Locate job cards
            cards = page.locator("div.cust-job-tuple")
            count = await cards.count()
            logger.info(f"Found {count} job cards on current page for role '{role}'")
            
            # Limit count by settings
            count = min(count, self.max_jobs_per_role)
            
            for i in range(count):
                try:
                    card = cards.nth(i)
                    
                    # Extract title and URL
                    title_loc = card.locator("a.title")
                    title = ""
                    job_url = ""
                    if await title_loc.count() > 0:
                        title = (await title_loc.first.inner_text()).strip()
                        job_url = await title_loc.first.get_attribute("href")
                        
                    if not job_url:
                        continue
                        
                    # Extract company
                    company_loc = card.locator("a.comp-name, span.comp-name")
                    company = ""
                    if await company_loc.count() > 0:
                        company = (await company_loc.first.inner_text()).strip()
                        
                    # Extract location
                    loc_loc = card.locator("span.locWdth")
                    location = "Unknown"
                    if await loc_loc.count() > 0:
                        location = (await loc_loc.first.inner_text()).strip()
                        
                    # Extract experience
                    exp_loc = card.locator("span.expwdth")
                    experience = "0-0 Yrs"
                    if await exp_loc.count() > 0:
                        experience = (await exp_loc.first.inner_text()).strip()
                        
                    # Extract salary
                    sal_loc = card.locator("span.sal-wrap, span.sal")
                    salary = "Not Disclosed"
                    if await sal_loc.count() > 0:
                        salary = (await sal_loc.first.inner_text()).strip()
                        
                    # Extract skills tags
                    skills_loc = card.locator("ul.tags-gt li")
                    skills_count = await skills_loc.count()
                    skills_list = []
                    for s_idx in range(skills_count):
                        skills_list.append(await skills_loc.nth(s_idx).inner_text())
                    skills = ", ".join(skills_list)
                    
                    # Extract posted age
                    posted_loc = card.locator("span.job-post-day, span.job-post-date")
                    posted_date = "Just now"
                    if await posted_loc.count() > 0:
                        posted_date = (await posted_loc.first.inner_text()).strip()
                    
                    jobs_scraped.append({
                        "title": title,
                        "company": company,
                        "location": location,
                        "experience": experience,
                        "salary": salary,
                        "job_url": job_url,
                        "skills": skills,
                        "posted_date": posted_date,
                        "date_of_publish": posted_date,
                        "platform": "naukri"
                    })
                except Exception as ex:
                    logger.warning(f"Error scraping single job card details: {ex}")
                    continue
        except Exception as e:
            logger.error(f"Error locating job cards on page: {e}")
            
        return jobs_scraped

    async def scrape_details(self, page: Page, job_meta: Dict[str, Any]) -> Dict[str, Any]:
        """Navigate to the job details page to fetch JD, Recruiter info, and Apply type."""
        logger.info(f"Opening details page for job: {job_meta['title']} at {job_meta['company']}")
        try:
            page_timeout = self.settings.get("timeout", 20000)
            await page.goto(job_meta["job_url"], wait_until="domcontentloaded", timeout=page_timeout)
            await page.wait_for_timeout(1000)
            
            # Check for CAPTCHA
            from browser.captcha_handler import CaptchaHandler
            await CaptchaHandler.solve_or_wait(page, timeout_seconds=15)
            
            # Get job description text
            desc_selectors = ["section.job-desc", "div.clearBoth.description", ".styles_job-desc-container", "[class*='job-desc']"]
            description = ""
            for selector in desc_selectors:
                loc = page.locator(selector)
                if await loc.count() > 0 and await loc.first.is_visible():
                    description = (await loc.first.inner_text()).strip()
                    break
                    
            if not description:
                description = "No description provided."
                
            # Get Recruiter info
            recruiter_loc = page.locator(".styles_recruiter-details, .recruiter-info")
            recruiter = "Not Specified"
            if await recruiter_loc.count() > 0 and await recruiter_loc.first.is_visible():
                recruiter = (await recruiter_loc.first.inner_text()).strip().replace("\n", " | ")
                
            # Check if easy apply (i.e. apply button doesn't redirect out of naukri)
            apply_btn = page.locator("button.apply-button, button:has-text('Apply'), button#apply-button")
            easy_apply_available = True
            
            # Check if it has a redirect notice or "apply on company website"
            external_hints = ["company", "external", "redirect", "website", "partner"]
            btn_text = ""
            if await apply_btn.count() > 0:
                btn_text = (await apply_btn.first.inner_text()).lower()
            
            for hint in external_hints:
                if hint in btn_text or await page.locator(f"text='{hint}'").count() > 0:
                    easy_apply_available = False
                    break
            
            # Check for women candidate preference
            prefers_women = False
            try:
                body_text = (await page.locator("body").inner_text()).lower()
                if "prefers women candidates" in body_text or "women returning to work" in body_text:
                    prefers_women = True
            except Exception:
                pass
                
            job_meta.update({
                "description": description,
                "recruiter": recruiter,
                "easy_apply_available": easy_apply_available,
                "prefers_women": prefers_women
            })
        except Exception as e:
            logger.warning(f"Failed to scrape details for {job_meta['job_url']}: {e}")
            job_meta.update({
                "description": "Scrape error or timeout.",
                "recruiter": "Unknown",
                "easy_apply_available": False
            })
            
        return job_meta

    async def scrape(self) -> List[Dict[str, Any]]:
        """Orchestrate scraping Naukri based on preferences config."""
        logger.info("Initializing Naukri Scraping Run...")
        return []

    async def run_scrape(self, page: Page) -> List[Dict[str, Any]]:
        roles = self.preferences.get("roles", ["SDET"])
        
        # Filter out empty locations; if none specified, search globally
        locations = [l.strip() for l in self.preferences.get("locations", []) if l.strip()]
        search_locations = locations if locations else [None]
        
        max_pages = self.preferences.get("max_pages", 3)
        freshness = self.preferences.get("freshness_days", 3)
        work_modes = self.preferences.get("work_modes", [])
        
        all_jobs_scraped = []
        
        for role in roles:
            role_slug_clean = slugify(role)
            role_query = quote(role.lower())
            dept_id = 3 if any(kw in role.lower() for kw in ["data", "analytics", "bi"]) else 5
            for location in search_locations:
                if location:
                    loc_slug_clean = slugify(location)
                    loc_query = quote(location.lower())
                    # Construct Naukri search URL using slugified base and query parameters
                    search_url = f"https://www.naukri.com/{role_slug_clean}-jobs-in-{loc_slug_clean}?k={role_query}&l={loc_query}&experience={self.experience}&functionAreaIdGid={dept_id}"
                else:
                    # Global search without location parameter
                    search_url = f"https://www.naukri.com/{role_slug_clean}-jobs?k={role_query}&experience={self.experience}&functionAreaIdGid={dept_id}"
                
                # Apply freshness filter if specified
                if freshness:
                    search_url += f"&daysof={freshness}"
                
                logger.info(f"Scraping Search URL: {search_url}")
                try:
                    page_timeout = self.settings.get("timeout", 30000)
                    await page.goto(search_url, wait_until="domcontentloaded", timeout=page_timeout)
                    await page.wait_for_timeout(2000)
                    
                    # Apply search sorting by date and role category filtering
                    await self.apply_search_sorting_and_filtering(page, roles)
                    await page.wait_for_timeout(2000)
                    
                    page_idx = 1
                    while page_idx <= max_pages:
                        logger.info(f"Processing Page {page_idx} for {role} in {location}...")
                        
                        # Get job meta data lists from results page
                        page_jobs = await self.scrape_page_jobs(page, role)
                        if not page_jobs:
                            logger.info("No jobs found on this page. Stopping page search.")
                            break
                            
                        # Save each job if not already exists, and get full details
                        for job_dict in page_jobs:
                            # Avoid duplicates from previous runs/DB
                            if JobRepository.is_already_applied(job_dict["job_url"]):
                                logger.info(f"Skipping duplicate/applied job: {job_dict['title']} at {job_dict['company']}")
                                continue
                                
                            # Check if company is in ignored list
                            ignored_companies_str = self.settings.get("ignored_companies") or ""
                            if ignored_companies_str:
                                ignored_list = [c.strip().lower() for c in ignored_companies_str.split(",") if c.strip()]
                                company_lower = job_dict["company"].lower()
                                if any(ignored in company_lower for ignored in ignored_list):
                                    logger.info(f"Skipping job: {job_dict['title']} at {job_dict['company']} (company ignored in settings)")
                                    # Save as skipped in DB immediately
                                    job_model = Job(
                                        user_id=self.user_id,
                                        title=job_dict["title"],
                                        company=job_dict["company"],
                                        location=job_dict["location"],
                                        experience=job_dict["experience"],
                                        salary=job_dict["salary"],
                                        job_url=job_dict["job_url"],
                                        posted_date=job_dict["posted_date"],
                                        skills=job_dict["skills"],
                                        description="Skipped because the company is in the ignored list.",
                                        platform="naukri",
                                        match_score=0.0,
                                        status="skipped"
                                    )
                                    JobRepository.add_job(job_model)
                                    continue
                                
                            existing_job = JobRepository.get_job_by_url(job_dict["job_url"])
                            if existing_job:
                                logger.info(f"Job already in database: {job_dict['title']} at {job_dict['company']}")
                                all_jobs_scraped.append(existing_job.model_dump())
                                continue
                            
                            # Run local pre-filtering to save time and API costs
                            if not self.matcher.filter_job(job_dict):
                                logger.info(f"Filtered out {job_dict['title']} at {job_dict['company']} during card scan. Saving as skipped in DB.")
                                # Save as skipped in DB immediately without navigating details page
                                local_score = self.matcher.calculate_local_score(job_dict)
                                job_model = Job(
                                    user_id=self.user_id,
                                    title=job_dict["title"],
                                    company=job_dict["company"],
                                    location=job_dict["location"],
                                    experience=job_dict["experience"],
                                    salary=job_dict["salary"],
                                    job_url=job_dict["job_url"],
                                    posted_date=job_dict["posted_date"],
                                    skills=job_dict["skills"],
                                    description="Skipped due to initial preference filters (location/experience/salary/freshness).",
                                    platform="naukri",
                                    match_score=local_score,
                                    status="skipped"
                                )
                                JobRepository.add_job(job_model)
                                continue
                            
                            # Fetch full details for qualified jobs
                            detail_page = await page.context.new_page()
                            try:
                                detailed_job_dict = await self.scrape_details(detail_page, job_dict)
                                
                                # Save to DB
                                detailed_job_dict["user_id"] = self.user_id
                                job_model = Job(**detailed_job_dict)
                                success = JobRepository.add_job(job_model)
                                if success:
                                    logger.info(f"Saved qualified job: {job_model.title} at {job_model.company} to DB.")
                                    saved_job = JobRepository.get_job_by_url(job_model.job_url)
                                    all_jobs_scraped.append(saved_job.model_dump())
                            finally:
                                await detail_page.close()
                                
                        # Handle next page navigation
                        next_btn = page.locator('a[title="Next"], a:has-text("Next")')
                        if page_idx < max_pages and await next_btn.count() > 0 and await next_btn.first.is_visible():
                            await next_btn.first.click()
                            await page.wait_for_timeout(3000)
                            page_idx += 1
                        else:
                            break
                except Exception as err:
                    logger.error(f"Error scraping search path for {role} in {location}: {err}")
                    continue
                    
        # Scrape recommended jobs at the end of the search run
        try:
            logger.info("Scraping Recommended Jobs list...")
            rec_jobs = await self.scrape_recommended_jobs(page)
            for job_dict in rec_jobs:
                if JobRepository.is_already_applied(job_dict["job_url"]):
                    continue
                    
                ignored_companies_str = self.settings.get("ignored_companies") or ""
                if ignored_companies_str:
                    ignored_list = [c.strip().lower() for c in ignored_companies_str.split(",") if c.strip()]
                    company_lower = job_dict["company"].lower()
                    if any(ignored in company_lower for ignored in ignored_list):
                        logger.info(f"Skipping recommended job: {job_dict['title']} at {job_dict['company']} (company ignored)")
                        job_model = Job(
                            user_id=self.user_id,
                            title=job_dict["title"],
                            company=job_dict["company"],
                            location=job_dict["location"],
                            experience=job_dict["experience"],
                            salary=job_dict["salary"],
                            job_url=job_dict["job_url"],
                            posted_date=job_dict["posted_date"],
                            date_of_publish=job_dict["posted_date"],
                            skills=job_dict["skills"],
                            description="Skipped because the company is in the ignored list.",
                            platform="naukri",
                            match_score=0.0,
                            status="skipped"
                        )
                        JobRepository.add_job(job_model)
                        continue

                existing_job = JobRepository.get_job_by_url(job_dict["job_url"])
                if existing_job:
                    all_jobs_scraped.append(existing_job.model_dump())
                    continue

                if not self.matcher.filter_job(job_dict):
                    local_score = self.matcher.calculate_local_score(job_dict)
                    job_model = Job(
                        user_id=self.user_id,
                        title=job_dict["title"],
                        company=job_dict["company"],
                        location=job_dict["location"],
                        experience=job_dict["experience"],
                        salary=job_dict["salary"],
                        job_url=job_dict["job_url"],
                        posted_date=job_dict["posted_date"],
                        date_of_publish=job_dict["posted_date"],
                        skills=job_dict["skills"],
                        description="Skipped due to initial preference filters.",
                        platform="naukri",
                        match_score=local_score,
                        status="skipped"
                    )
                    JobRepository.add_job(job_model)
                    continue

                detail_page = await page.context.new_page()
                try:
                    detailed_job_dict = await self.scrape_details(detail_page, job_dict)
                    detailed_job_dict["user_id"] = self.user_id
                    detailed_job_dict["date_of_publish"] = job_dict["posted_date"]
                    job_model = Job(**detailed_job_dict)
                    success = JobRepository.add_job(job_model)
                    if success:
                        saved_job = JobRepository.get_job_by_url(job_model.job_url)
                        all_jobs_scraped.append(saved_job.model_dump())
                finally:
                    await detail_page.close()
        except Exception as e:
            logger.error(f"Error executing recommended jobs scraping inside run_scrape: {e}")
                    
        return all_jobs_scraped

    async def apply_search_sorting_and_filtering(self, page: Page, preferred_roles: List[str] = None):
        """Applies sorting by Date and Role Category filtering on the search results page."""
        # 1. Sort by Date
        try:
            logger.info("Sorting results by Date...")
            sort_dropdown = page.locator("div.sort-dropdown, div.sort-container, [class*='sort-by-text'], [class*='sort-dropdown'], span:has-text('Sort by:')").first
            if await sort_dropdown.count() > 0 and await sort_dropdown.is_visible():
                await sort_dropdown.click()
                await page.wait_for_timeout(1000)
                
                # Wait and click the 'Date' option
                date_locators = [
                    page.locator("ul.dropdown-list li").get_by_text("Date", exact=True),
                    page.locator(".dropdown li").get_by_text("Date", exact=True),
                    page.get_by_role("listitem").get_by_text("Date", exact=True),
                    page.get_by_text("Date", exact=True)
                ]
                date_option = None
                for loc in date_locators:
                    if await loc.count() > 0 and await loc.first.is_visible():
                        date_option = loc.first
                        break
                        
                if date_option:
                    await date_option.click()
                    logger.info("Clicked 'Date' sort option successfully.")
                    await page.wait_for_timeout(3000)
                else:
                    logger.warning("Could not find 'Date' option in dropdown.")
            else:
                logger.warning("Could not find 'Sort by' dropdown container.")
        except Exception as e:
            logger.warning(f"Error sorting by Date: {e}")

        # 2. Filter under Role Category
        try:
            if not preferred_roles:
                preferred_roles = self.preferences.get("roles", ["SDET"])
            
            target_category = None
            roles_lower = [r.lower() for r in preferred_roles]
            if any(any(kw in r for kw in ["qa", "test", "sdet", "quality", "assurance"]) for r in roles_lower):
                target_category = "Quality Assurance"
            elif any(any(kw in r for kw in ["devops", "cloud", "site reliability", "sre", "infrastructure"]) for r in roles_lower):
                target_category = "DevOps"
            elif any(any(kw in r for kw in ["developer", "engineer", "backend", "frontend", "fullstack", "software", "programmer"]) for r in roles_lower):
                target_category = "Software Development"
            elif any(any(kw in r for kw in ["data", "analytics", "bi", "science", "ml", "ai"]) for r in roles_lower):
                target_category = "Data Science & Analytics"

            if target_category:
                logger.info(f"Applying Role Category filter for '{target_category}'...")
                
                # Check if checkbox option is already visible (e.g. already expanded)
                checkbox_locators = [
                    page.locator(f"span:has-text('{target_category}')"),
                    page.locator(f"label:has-text('{target_category}')"),
                    page.locator("label").get_by_text(target_category, exact=True),
                    page.locator("span").get_by_text(target_category, exact=True),
                    page.get_by_text(target_category, exact=True)
                ]
                checkbox = None
                for loc in checkbox_locators:
                    if await loc.count() > 0 and await loc.first.is_visible():
                        checkbox = loc.first
                        break
                        
                if checkbox:
                    await checkbox.scroll_into_view_if_needed()
                    await checkbox.click()
                    logger.info(f"Selected Role Category filter: '{target_category}'")
                    await page.wait_for_timeout(3000)
                else:
                    # Look for "Role Category" section block
                    role_section = None
                    section_locators = [
                        page.locator("div.filter-block").get_by_text("Role Category", exact=False),
                        page.locator("div.filter-container").get_by_text("Role Category", exact=False),
                        page.get_by_text("Role Category", exact=False)
                    ]
                    for loc in section_locators:
                        if await loc.count() > 0 and await loc.first.is_visible():
                            role_section = loc.first
                            break
                            
                    if role_section:
                        await role_section.scroll_into_view_if_needed()
                        await page.wait_for_timeout(500)
                        
                        # Click View More if it is visible
                        view_more = None
                        view_more_locators = [
                            role_section.locator("a:has-text('View More')"),
                            role_section.locator("span:has-text('View More')"),
                            role_section.locator("button:has-text('View More')"),
                            role_section.get_by_text("View More", exact=True)
                        ]
                        for loc in view_more_locators:
                            if await loc.count() > 0 and await loc.first.is_visible():
                                view_more = loc.first
                                break
                                
                        if view_more:
                            await view_more.click()
                            await page.wait_for_timeout(1000)
                            
                        # Try to click the checkbox again
                        checkbox_opt = None
                        for loc in checkbox_locators:
                            if await loc.count() > 0 and await loc.first.is_visible():
                                checkbox_opt = loc.first
                                break
                                
                        if checkbox_opt:
                            await checkbox_opt.click()
                            logger.info(f"Selected Role Category filter: '{target_category}'")
                            await page.wait_for_timeout(3000)
                        else:
                            logger.warning(f"Could not find checkbox for '{target_category}' in expanded list.")
                    else:
                        logger.warning("Role Category filter section not found on page.")
            else:
                logger.info("No specific role category filter determined from roles.")
        except Exception as e:
            logger.warning(f"Error applying Role Category filter: {e}")

        # 3. Filter under Department
        try:
            if not preferred_roles:
                preferred_roles = self.preferences.get("roles", ["SDET"])
            roles_lower = [r.lower() for r in preferred_roles]
            
            target_dept = None
            if any(any(kw in r for kw in ["qa", "test", "sdet", "quality", "assurance", "developer", "engineer", "backend", "frontend", "fullstack", "software", "programmer", "devops", "cloud", "site reliability", "sre", "infrastructure"]) for r in roles_lower):
                target_dept = "Engineering - Software & QA"
            elif any(any(kw in r for kw in ["data", "analytics", "bi", "science", "ml", "ai"]) for r in roles_lower):
                target_dept = "Data Science & Analytics"

            if target_dept:
                logger.info(f"Applying Department filter for '{target_dept}'...")
                
                # Check if checkbox option is already visible
                dept_checkbox_locators = [
                    page.locator("span").get_by_text(target_dept, exact=False),
                    page.locator("label").get_by_text(target_dept, exact=False),
                    page.locator("span").get_by_text("Engineering - Soft", exact=False),
                    page.locator("label").get_by_text("Engineering - Soft", exact=False),
                    page.get_by_text(target_dept, exact=False),
                    page.get_by_text("Engineering - Soft", exact=False)
                ]
                
                dept_checkbox = None
                for loc in dept_checkbox_locators:
                    if await loc.count() > 0 and await loc.first.is_visible():
                        dept_checkbox = loc.first
                        break
                        
                if dept_checkbox:
                    await dept_checkbox.scroll_into_view_if_needed()
                    await dept_checkbox.click()
                    logger.info(f"Selected Department filter: '{target_dept}'")
                    await page.wait_for_timeout(3000)
                else:
                    # Look for "Department" section block
                    dept_section = None
                    section_locators = [
                        page.locator("div.filter-block").get_by_text("Department", exact=False),
                        page.locator("div.filter-container").get_by_text("Department", exact=False),
                        page.locator("div[class*='filter']").get_by_text("Department", exact=False),
                        page.get_by_text("Department", exact=False)
                    ]
                    for loc in section_locators:
                        if await loc.count() > 0 and await loc.first.is_visible():
                            dept_section = loc.first
                            break
                            
                    if dept_section:
                        await dept_section.scroll_into_view_if_needed()
                        await page.wait_for_timeout(500)
                        
                        # Click View More if it is visible
                        view_more = None
                        view_more_locators = [
                            dept_section.locator("a:has-text('View More')"),
                            dept_section.locator("span:has-text('View More')"),
                            dept_section.locator("button:has-text('View More')"),
                            dept_section.get_by_text("View More", exact=True)
                        ]
                        for loc in view_more_locators:
                            if await loc.count() > 0 and await loc.first.is_visible():
                                view_more = loc.first
                                break
                                
                        if view_more:
                            await view_more.click()
                            await page.wait_for_timeout(1000)
                            
                        # Try to click the checkbox again
                        dept_checkbox_opt = None
                        for loc in dept_checkbox_locators:
                            if await loc.count() > 0 and await loc.first.is_visible():
                                dept_checkbox_opt = loc.first
                                break
                                
                        if dept_checkbox_opt:
                            await dept_checkbox_opt.click()
                            logger.info(f"Selected Department filter: '{target_dept}'")
                            await page.wait_for_timeout(3000)
                        else:
                            logger.warning(f"Could not find checkbox for '{target_dept}' in expanded Department list.")
                    else:
                        logger.warning("Department filter section not found on page.")
            else:
                logger.info("No specific department filter determined from roles.")
        except Exception as e:
            logger.warning(f"Error applying Department filter: {e}")

    async def scrape_recommended_jobs(self, page: Page) -> List[Dict[str, Any]]:
        """Navigate to Recommended Jobs page and scrape listings."""
        logger.info("Navigating to Naukri Recommended Jobs page...")
        try:
            page_timeout = self.settings.get("timeout", 30000)
            await page.goto("https://www.naukri.com/mnjuser/recommendedjobs", wait_until="domcontentloaded", timeout=page_timeout)
            await page.wait_for_timeout(3000)
            
            # Wait for content or cards to be loaded
            try:
                await page.wait_for_selector("div.cust-job-tuple, div.jobTuple, [class*='job-tuple']", timeout=page_timeout)
            except Exception as wait_err:
                logger.warning(f"Timeout waiting for recommended jobs to load: {wait_err}")
                
            # Reuse scrape_page_jobs to extract card data
            jobs = await self.scrape_page_jobs(page, role="Recommended")
            logger.info(f"Scraped {len(jobs)} jobs from Recommended Jobs page.")
            return jobs
        except Exception as e:
            logger.error(f"Error scraping recommended jobs: {e}")
            return []

