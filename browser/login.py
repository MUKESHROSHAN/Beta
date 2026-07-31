import os
import asyncio
from loguru import logger
from playwright.async_api import Page, TimeoutError
from browser.playwright_manager import PlaywrightManager
from dotenv import load_dotenv

load_dotenv()

class LoginManager:
    NAUKRI_HOME = "https://www.naukri.com/mnjuser/homepage"
    NAUKRI_LOGIN = "https://www.naukri.com/"

    LINKEDIN_HOME = "https://www.linkedin.com/feed/"
    LINKEDIN_LOGIN = "https://www.linkedin.com/login/"

    # ---------------------------------------------------------------------------
    # Naukri
    # ---------------------------------------------------------------------------

    @classmethod
    async def is_naukri_logged_in(cls, page: Page, user_id: int = None) -> bool:
        try:
            logger.info("Navigating to Naukri homepage to verify session...")
            timeout_val = 20000
            if user_id is not None:
                try:
                    from utils.database import get_user_settings
                    timeout_val = get_user_settings(user_id).get("timeout", 20000)
                except Exception:
                    pass
            await page.goto(cls.NAUKRI_HOME, wait_until="domcontentloaded", timeout=timeout_val)
            await page.wait_for_timeout(5000) # Wait 5 seconds for page load / redirect / hydration

            url = page.url.lower()
            logger.info(f"Current page URL: {url}")

            # If redirected to login, register, or not on mnjuser homepage, we are definitely logged out
            if "login" in url or "register" in url or "homepage" not in url or "mnjuser" not in url:
                logger.info("Redirected to a non-homepage/login URL. Logged out.")
                return False

            # If we are on the protected mnjuser homepage URL, we are logged in
            if "mnjuser/homepage" in url or ("mnjuser" in url and "homepage" in url):
                logger.info("Session verified via protected dashboard URL.")
                return True

            # If login buttons/layers are visible, we are logged out
            login_btn = page.locator('a[id="login_Layer"], button:has-text("Login"), button:has-text("Sign in")')
            if await login_btn.count() > 0 and await login_btn.first.is_visible():
                logger.info("Login buttons are visible. Logged out.")
                return False

            # Check for standard logged-in page elements (logout links, profile avatars, dashboard selectors)
            profile_selectors = [
                ".naukri-drawer",
                "a:has-text('Logout')",
                "a:has-text('Log out')",
                ".avatar",
                ".profile-summary",
                ".crossIcon"
            ]
            for selector in profile_selectors:
                if await page.locator(selector).count() > 0 and await page.locator(selector).first.is_visible():
                    logger.info(f"Session verified via profile element: {selector}")
                    return True

            # Fallback: check if the page source contains logout text
            page_content = await page.content()
            if "logout" in page_content.lower() or "log out" in page_content.lower():
                logger.info("Session verified via logout text in page content.")
                return True

            logger.warning("No logged-in indicators found. Assuming logged out.")
            return False
        except Exception as e:
            logger.warning(f"Failed to verify Naukri session: {str(e)})")
        return False

    @classmethod
    async def login_naukri(cls, page: Page, manager: PlaywrightManager, username: str = None, password: str = None, user_id: int = None) -> bool:
        """Automate login using credentials or fall back to manual intervention.
        
        Session is always re-saved after successful login OR after confirming a
        pre-existing session is still valid, so cookies stay fresh across runs.
        """
        logger.info("Verifying Naukri session status...")
        if await cls.is_naukri_logged_in(page, user_id=user_id):
            # Session loaded from file is still valid — re-save to keep cookies fresh
            logger.info("Naukri session is valid. Refreshing session cache...")
            await manager.save_session("naukri")
            return True

        logger.info("Session expired or missing. Launching Naukri login flow...")

        timeout_val = 20000
        if user_id is not None:
            try:
                from utils.database import get_user_settings
                timeout_val = get_user_settings(user_id).get("timeout", 20000)
            except Exception:
                pass

        # Go to main landing page first to allow Cloudflare check to pass naturally, then click Login button
        try:
            logger.info("Navigating to Naukri main landing page...")
            await page.goto(cls.NAUKRI_LOGIN, wait_until="domcontentloaded", timeout=timeout_val)
            await page.wait_for_timeout(3000)
        except Exception as e:
            logger.warning(f"Main landing page load failed: {e}. Falling back to direct login URL.")
            await page.goto("https://www.naukri.com/nlogin/login", wait_until="domcontentloaded", timeout=timeout_val)
            await page.wait_for_timeout(3000)

        u_name = username or os.getenv("NAUKRI_USERNAME")
        p_word = password or os.getenv("NAUKRI_PASSWORD")

        try:
            # If not directly on login page, click Login Layer Button if available
            if "nlogin/login" not in page.url.lower():
                login_btn = page.locator('a[id="login_Layer"], a:has-text("Login"), button:has-text("Login")').first
                try:
                    logger.info("Waiting for login layer button...")
                    await login_btn.wait_for(state="visible", timeout=5000)
                    logger.info("Clicking login layer button...")
                    await login_btn.click()
                    await page.wait_for_timeout(2000)
                except Exception as e:
                    logger.warning(f"Could not click login layer button: {e}")


            # Locate input fields with backup selectors
            email_field = page.locator('input[placeholder*="Email ID"], input[placeholder*="Username"], input#usernameField, input[name="email"]').first
            pass_field = page.locator('input[placeholder*="password"], input#passwordField, input[name="password"]').first
            submit_btn = page.locator('button[type="submit"], button:has-text("Login"), button:has-text("Sign in")').first

            # Wait up to 10 seconds for inputs to be visible
            try:
                await email_field.wait_for(state="visible", timeout=10000)
            except Exception as wait_e:
                logger.warning(f"Timeout waiting for email input field: {wait_e}")

            if u_name and p_word and await email_field.is_visible():
                logger.info("Filling Naukri credentials...")
                await email_field.fill(u_name)
                await pass_field.fill(p_word)
                await page.wait_for_timeout(1000)

                logger.info("Submitting login form...")
                await submit_btn.click()
                await page.wait_for_timeout(5000)

                # Check if we logged in or hit OTP/CAPTCHA
                if await cls.is_naukri_logged_in(page, user_id=user_id):
                    logger.info("Automated Naukri login successful. Saving session...")
                    await manager.save_session("naukri")
                    return True

                logger.warning("Automated submit did not reach homepage. Might need manual OTP/CAPTCHA resolution.")
            else:
                logger.warning(f"Cannot perform automated login. Credentials present: {bool(u_name and p_word)}. Input visible: {await email_field.is_visible()}")
        except Exception as e:
            logger.error(f"Error executing automated login steps: {e}")

        # Manual Fallback
        logger.warning("\n" + "="*80 + "\n"
                       "ACTION REQUIRED: Automated login did not succeed.\n"
                       "Please solve any OTP, CAPTCHA, or verification in the opened browser window.\n"
                       "Navigate until you reach your Naukri Home/Dashboard page.\n"
                       "Type 'ok' in the CLI/FastAPI when you have logged in.\n"
                       + "="*80 + "\n")

        # We wait for home URL in a loop as a smart alternative to blocking on standard input.
        for attempt in range(120):  # Wait up to 4 minutes
            await asyncio.sleep(2)
            url = page.url.lower()
            if "homepage" in url or "mnjuser" in url:
                await page.wait_for_timeout(2000)
                if await cls.is_naukri_logged_in(page):
                    logger.info("Manual login detected and verified! Saving session details...")
                    await manager.save_session("naukri")
                    return True

        logger.error("Login timeout exceeded. Manual session login failed.")
        return False

    # ---------------------------------------------------------------------------
    # LinkedIn
    # ---------------------------------------------------------------------------

    @classmethod
    async def is_linkedin_logged_in(cls, page: Page, user_id: int = None) -> bool:
        try:
            timeout_val = 15000
            if user_id is not None:
                try:
                    from utils.database import get_user_settings
                    timeout_val = get_user_settings(user_id).get("timeout", 15000)
                except Exception:
                    pass
            await page.goto(cls.LINKEDIN_HOME, wait_until="commit", timeout=timeout_val)
            await page.wait_for_timeout(3000)
            return "feed" in page.url
        except Exception:
            return False

    @classmethod
    async def login_linkedin(cls, page: Page, manager: PlaywrightManager, username: str = None, password: str = None, user_id: int = None) -> bool:
        """Plugin structure for LinkedIn.
        
        Session is always re-saved after successful login OR after confirming a
        pre-existing session is still valid, so cookies stay fresh across runs.
        """
        logger.info("Verifying LinkedIn session status...")
        if await cls.is_linkedin_logged_in(page, user_id=user_id):
            # Session loaded from file is still valid — re-save to keep cookies fresh
            logger.info("LinkedIn session is valid. Refreshing session cache...")
            await manager.save_session("linkedin")
            return True

        logger.info("Session expired or missing. Launching LinkedIn login flow...")
        timeout_val = 20000
        if user_id is not None:
            try:
                from utils.database import get_user_settings
                timeout_val = get_user_settings(user_id).get("timeout", 20000)
            except Exception:
                pass
        try:
            await page.goto(cls.LINKEDIN_LOGIN, wait_until="domcontentloaded", timeout=timeout_val)
            await page.wait_for_timeout(3000)
        except Exception as e:
            logger.warning(f"Failed to load LinkedIn login page: {e}")

        u_name = username or os.getenv("LINKEDIN_USERNAME")
        p_word = password or os.getenv("LINKEDIN_PASSWORD")

        try:
            if u_name and p_word:
                # Wait for the form to be visible
                email_field = page.locator("#username")
                pass_field = page.locator("#password")
                try:
                    await email_field.wait_for(state="visible", timeout=10000)
                except Exception as wait_e:
                    logger.warning(f"Timeout waiting for LinkedIn email field: {wait_e}")

                if await email_field.is_visible():
                    logger.info("Filling LinkedIn credentials...")
                    await email_field.fill(u_name)
                    await pass_field.fill(p_word)
                    await page.click('button[type="submit"]')
                    await page.wait_for_timeout(5000)

                    if await cls.is_linkedin_logged_in(page):
                        logger.info("Automated LinkedIn login successful. Saving session...")
                        await manager.save_session("linkedin")
                        return True

                    logger.warning("Automated LinkedIn login did not reach feed. May need manual CAPTCHA resolution.")
                else:
                    logger.warning("LinkedIn login form not visible. Cannot auto-fill credentials.")
        except Exception as e:
            logger.error(f"Error executing LinkedIn automated login: {e}")

        # Manual fallback — wait for user to manually log in
        logger.warning("\n" + "="*80 + "\n"
                       "ACTION REQUIRED: LinkedIn automated login did not succeed.\n"
                       "Please log in manually in the browser window. Waiting up to 3 minutes...\n"
                       + "="*80 + "\n")
        for _ in range(90):
            await asyncio.sleep(2)
            if "feed" in page.url:
                logger.info("Manual LinkedIn login detected. Saving session...")
                await manager.save_session("linkedin")
                return True
        return False

    # ---------------------------------------------------------------------------
    # Utilities
    # ---------------------------------------------------------------------------

    @classmethod
    def has_credentials(cls, platform: str, user_id: int = None) -> bool:
        """Check if portal credentials exist for the platform."""
        try:
            from utils.database import get_default_user_id, get_user_settings
            uid = user_id or get_default_user_id()
            db_settings = get_user_settings(uid)
        except Exception:
            db_settings = {}

        if platform == "naukri":
            u_name = db_settings.get("naukri_username") or os.getenv("NAUKRI_USERNAME")
            p_word = db_settings.get("naukri_password") or os.getenv("NAUKRI_PASSWORD")
        elif platform == "linkedin":
            u_name = db_settings.get("linkedin_username") or os.getenv("LINKEDIN_USERNAME")
            p_word = db_settings.get("linkedin_password") or os.getenv("LINKEDIN_PASSWORD")
        elif platform == "indeed":
            u_name = db_settings.get("indeed_username") or os.getenv("INDEED_USERNAME")
            p_word = db_settings.get("indeed_password") or os.getenv("INDEED_PASSWORD")
        else:
            return False

        return bool(u_name and str(u_name).strip() and p_word and str(p_word).strip())

    @classmethod
    async def ensure_login(cls, platform: str, manager: PlaywrightManager, user_id: int = None, force_public: bool = False) -> bool:
        """Unified entrypoint to guarantee active session for selected platform.
        
        Always creates a fresh browser context (loading saved session cookies from
        the encrypted session file) so that each run can resume without re-login
        when the saved session is still valid.
        """
        if user_id is not None and manager.user_id is None:
            manager.user_id = user_id

        # Always initialise context — loads encrypted session file if it exists
        if not manager.page:
            logger.info(f"Initialising browser context for {platform} (loading saved session if available)...")
            await manager.get_context(platform)

        if force_public or not cls.has_credentials(platform, user_id=user_id):
            logger.info(f"[JOB SCRAPER MODE] Operating in Public Job Scraper Mode for {platform.capitalize()}.")
            return True

        try:
            from utils.database import get_default_user_id, get_user_settings
            uid = user_id or get_default_user_id()
            db_settings = get_user_settings(uid)
        except Exception as e:
            logger.warning(f"Failed to load credentials from database, falling back to env: {e}")
            db_settings = {}

        if platform == "naukri":
            u_name = db_settings.get("naukri_username") or os.getenv("NAUKRI_USERNAME")
            p_word = db_settings.get("naukri_password") or os.getenv("NAUKRI_PASSWORD")
            return await cls.login_naukri(manager.page, manager, username=u_name, password=p_word, user_id=user_id)
        elif platform == "linkedin":
            u_name = db_settings.get("linkedin_username") or os.getenv("LINKEDIN_USERNAME")
            p_word = db_settings.get("linkedin_password") or os.getenv("LINKEDIN_PASSWORD")
            return await cls.login_linkedin(manager.page, manager, username=u_name, password=p_word, user_id=user_id)
        else:
            logger.error(f"Platform {platform} login handler not implemented.")
            return False
