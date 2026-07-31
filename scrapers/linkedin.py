import asyncio
from datetime import datetime
from typing import List, Dict, Any
from urllib.parse import quote
from loguru import logger
from playwright.async_api import Page, TimeoutError

from scrapers.base_scraper import BaseScraper
from utils.database import Job, JobRepository
from matcher.resume_matcher import ResumeMatcher
from browser.login import LoginManager
from browser.playwright_manager import PlaywrightManager

class LinkedInScraper(BaseScraper):
    def __init__(self, settings: Dict[str, Any], resume_profile: Dict[str, Any], ai_keywords: List[str] = None, user_id: int = None):
        super().__init__(settings, resume_profile)
        self.user_id = user_id
        self.max_jobs_per_role = settings.get("max_jobs_per_role", 20)
        self.preferences = resume_profile.get("job_preferences", {})
        self.matcher = ResumeMatcher(profile=resume_profile, keywords=ai_keywords)

    async def scrape(self) -> List[Dict[str, Any]]:
        """Run Playwright LinkedIn job search scraping flow."""
        logger.info("Initializing LinkedIn job scraping sequence...")
        
        # Instantiate playwright browser manager with proxy and rotating user agent
        proxy_url = self.settings.get("proxy_url", "").strip() or None
        from browser.user_agents import get_random_ua
        selected_ua = get_random_ua()
        
        manager = PlaywrightManager(
            headless=self.settings.get("headless", True),
            user_id=self.user_id,
            proxy=proxy_url,
            user_agent=selected_ua
        )
        await manager.start()
        await manager.get_context("linkedin")
        page = manager.page

        # Ensure active logged in session
        logged_in = await LoginManager.ensure_login("linkedin", manager, user_id=self.user_id)
        if not logged_in:
            logger.warning("LinkedIn login failed or skipped. Scraping might encounter restriction panels.")

        all_jobs = []
        roles = self.preferences.get("roles", [])
        if not roles:
            logger.warning("No preferred roles defined in Resume Profile. Skipping LinkedIn scrape.")
            await manager.close()
            return []

        for role in roles:
            logger.info(f"Searching for LinkedIn jobs under title: {role}")
            url_encoded_role = quote(role)
            search_url = f"https://www.linkedin.com/jobs/search/?keywords={url_encoded_role}"
            
            try:
                page_timeout = self.settings.get("timeout", 45000)
                await page.goto(search_url, wait_until="domcontentloaded", timeout=page_timeout)
                await page.wait_for_timeout(3000)

                # Locate search result list elements
                card_selectors = [
                    "div.job-card-container",
                    "ul.jobs-search__results-list li",
                    "div.base-card"
                ]
                
                cards = None
                for selector in card_selectors:
                    locator = page.locator(selector)
                    count = await locator.count()
                    if count > 0:
                        cards = locator
                        logger.info(f"Detected {count} job cards using selector '{selector}'")
                        break

                if not cards:
                    logger.warning(f"Could not find job card elements for role '{role}' on LinkedIn.")
                    continue

                ignored_companies_str = self.settings.get("ignored_companies") or ""
                ignored_list = [c.strip().lower() for c in ignored_companies_str.split(",") if c.strip()] if ignored_companies_str else []

                card_count = await cards.count()
                added_count = 0
                for i in range(card_count):
                    if added_count >= self.max_jobs_per_role:
                        break
                    try:
                        card = cards.nth(i)
                        
                        # Extract job title, link, company, location
                        title_loc = card.locator("a.job-card-list__title, h3.base-search-card__title, a.disabled")
                        title = ""
                        job_url = ""
                        if await title_loc.count() > 0:
                            title = (await title_loc.first.inner_text()).strip()
                            job_url = await title_loc.first.get_attribute("href")

                        if not job_url or not title:
                            continue

                        # Extract company name
                        company_loc = card.locator("div.job-card-container__company-name, h4.base-search-card__subtitle, a.job-card-container__company-name-link")
                        company = "Unknown Company"
                        if await company_loc.count() > 0:
                            company = (await company_loc.first.inner_text()).strip()

                        # Skip ignored companies
                        if any(ignored in company.lower() for ignored in ignored_list):
                            logger.info(f"Skipping LinkedIn job: {title} at {company} during scraping (ignored company)")
                            continue

                        # Extract location
                        loc_loc = card.locator("li.job-card-container__metadata-item, span.job-search-card__location")
                        location = "Remote"
                        if await loc_loc.count() > 0:
                            location = (await loc_loc.first.inner_text()).strip()

                        # Save extracted details
                        all_jobs.append({
                            "title": title,
                            "company": company,
                            "location": location,
                            "experience": "Not Specified",
                            "salary": "Not Disclosed",
                            "job_url": job_url,
                            "skills": "",
                            "posted_date": "Recently",
                            "date_of_publish": "Recently",
                            "platform": "linkedin"
                        })
                        added_count += 1
                    except Exception as e:
                        logger.warning(f"Error extracting single LinkedIn job card: {e}")
            except Exception as e:
                logger.error(f"Error during search navigation for role '{role}': {e}")

        await manager.close()
        logger.info(f"Successfully scraped {len(all_jobs)} jobs from LinkedIn.")
        return all_jobs
