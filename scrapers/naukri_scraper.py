from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

from utils.config_loader import load_profile, load_settings
from utils.json_utils import write_json

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_FILE = ROOT / "output" / "jobs.json"


def scrape_jobs() -> list[dict]:
    profile = load_profile()
    settings = load_settings()

    experience = profile["experience"]["years"]
    roles = profile["job_preferences"]["roles"]
    all_jobs = []
    seen = set()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=settings.get("headless", True))
        page = browser.new_page()

        for role in roles:
            role_slug = role.lower().replace(" ", "-")
            url = f"https://www.naukri.com/{role_slug}-jobs?experience={experience}"
            print(f"\nSearching: {role}")

            try:
                page.goto(url, wait_until="networkidle", timeout=settings.get("timeout", 60000))
                page.wait_for_timeout(5000)

                cards = page.locator("div.cust-job-tuple")
                count = min(cards.count(), settings.get("max_jobs_per_role", 20))

                for i in range(count):
                    try:
                        card = cards.nth(i)
                        title = ""
                        company = ""
                        location = ""
                        link = ""

                        title_locator = card.locator("a.title")
                        if title_locator.count():
                            title = title_locator.first.inner_text().strip()
                            link = title_locator.first.get_attribute("href")

                        company_locator = card.locator("a.comp-name")
                        if company_locator.count():
                            company = company_locator.first.inner_text().strip()

                        location_locator = card.locator("span.locWdth")
                        if location_locator.count():
                            location = location_locator.first.inner_text().strip()

                        key = f"{company}_{title}"
                        if title and key not in seen:
                            seen.add(key)
                            all_jobs.append({
                                "search_role": role,
                                "role": title,
                                "company": company,
                                "location": location,
                                "job_url": link,
                                "scraped_at": datetime.now().isoformat(),
                                "status": "new",
                                "applied": False,
                            })
                    except Exception:
                        pass
            except Exception as exc:
                print(exc)

        browser.close()

    write_json(OUTPUT_FILE, all_jobs)
    print(f"\nSaved {len(all_jobs)} jobs")
    return all_jobs


if __name__ == "__main__":
    scrape_jobs()