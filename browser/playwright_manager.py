import os
import json
import asyncio
from pathlib import Path
from typing import Optional
from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from loguru import logger
from utils.security import SessionEncryptor

ROOT = Path(__file__).resolve().parent.parent
SESSIONS_DIR = ROOT / "config" / "sessions"
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)

class PlaywrightManager:
    _semaphore: Optional[asyncio.Semaphore] = None
    _max_concurrent = int(os.getenv("MAX_CONCURRENT_BROWSERS", "5"))

    @classmethod
    def get_semaphore(cls) -> asyncio.Semaphore:
        if cls._semaphore is None:
            cls._semaphore = asyncio.Semaphore(cls._max_concurrent)
        return cls._semaphore

    def __init__(
        self,
        headless: bool = False,
        user_id: Optional[int] = None,
        proxy: Optional[str] = None,
        user_agent: Optional[str] = None,
    ):
        self.headless = headless
        self.user_id = user_id
        # proxy expects a URL string like "http://user:pass@host:port" or "socks5://host:port"
        self.proxy = proxy or ""
        # user_agent to use for this browser context (rotating per run)
        self.user_agent = user_agent or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._acquired = False

    async def start(self) -> "PlaywrightManager":
        """Initialize Playwright and launch Chrome with concurrency control."""
        sem = self.get_semaphore()
        logger.info(f"Waiting for concurrent browser slot (active limit: {self._max_concurrent})...")
        await sem.acquire()
        self._acquired = True
        logger.info("Concurrency slot acquired. Starting Playwright driver...")
        
        try:
            chrome_args = [
                "--disable-blink-features=AutomationControlled",
                "--start-maximized",
                "--disable-dev-shm-usage",
                "--disable-http2",
                "--no-sandbox",
                '--js-flags="--max-old-space-size=256"'
            ]
            if self.headless:
                chrome_args.extend(["--disable-gpu", "--disable-software-rasterizer"])

            self.playwright = await async_playwright().start()
            
            # Launch Chromium with anti-bot evasion arguments
            self.browser = await self.playwright.chromium.launch(
                headless=self.headless,
                channel="chrome",
                slow_mo=50,
                args=chrome_args
            )
        except Exception as e:
            sem.release()
            self._acquired = False
            raise e
        return self
        
    async def get_context(self, platform: str) -> BrowserContext:
        """Create a browser context loading from the encrypted session file if it exists."""
        prefix = f"{self.user_id}_" if self.user_id else ""
        session_file = SESSIONS_DIR / f"{prefix}{platform}_session.json"
        
        context_args = {
            "viewport": {"width": 1280, "height": 800},
            "ignore_https_errors": True,
            "accept_downloads": True,
            "user_agent": self.user_agent,
        }

        # Attach proxy configuration if provided, fallback to global rotating proxy pool
        active_proxy = self.proxy
        if not active_proxy:
            try:
                from utils.database import get_global_rotating_proxies
                global_proxies = get_global_rotating_proxies()
                if global_proxies:
                    import random
                    active_proxy = random.choice(global_proxies)
                    logger.info("Using randomly selected global rotating proxy.")
            except Exception as e:
                logger.warning(f"Failed to fetch global proxies: {e}")

        if active_proxy:
            proxy_config = _parse_proxy_url(active_proxy)
            if proxy_config:
                context_args["proxy"] = proxy_config
                _masked = _mask_proxy(active_proxy)
                logger.info(f"Browser context using proxy: {_masked}")
            else:
                logger.warning(f"Could not parse proxy URL, running without proxy.")
        
        if session_file.exists():
            try:
                decrypted_bytes = SessionEncryptor.decrypt_file_to_bytes(str(session_file))
                if decrypted_bytes:
                    saved = json.loads(decrypted_bytes.decode("utf-8"))
                    # If the session bundle contains a stored UA, reuse it to prevent
                    # session invalidation from a User-Agent mismatch between runs.
                    stored_ua = saved.pop("_ua", None)
                    if stored_ua:
                        context_args["user_agent"] = stored_ua
                        logger.info(f"Reusing stored UA for {platform} session: {stored_ua[:60]}...")
                    context_args["storage_state"] = saved
                    logger.info(f"Loaded existing encrypted session state for user {self.user_id} on {platform}.")
            except Exception as e:
                logger.warning(f"Could not load session state from {session_file}: {e}. Starting fresh context.")
                
        self.context = await self.browser.new_context(**context_args)
        
        # Add comprehensive stealth script to evade modern automation detection engines
        await self.context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', { get: () => undefined });"
            "Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });"
            "Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });"
            "window.chrome = { runtime: {} };"
            "const originalQuery = window.navigator.permissions.query;"
            "window.navigator.permissions.query = (parameters) => parameters.name === 'notifications' ? "
            "Promise.resolve({ state: Notification.permission }) : originalQuery(parameters);"
        )
        
        self.page = await self.context.new_page()
        self.page.set_default_timeout(30000)
        return self.context

    async def save_session(self, platform: str):
        """Persist session cookies & state to encrypted JSON file."""
        if not self.context:
            return
        prefix = f"{self.user_id}_" if self.user_id else ""
        session_file = SESSIONS_DIR / f"{prefix}{platform}_session.json"
        
        try:
            state = await self.context.storage_state()
            # Bundle the UA used in this session so the next run can reuse it,
            # preventing session invalidation due to User-Agent mismatch.
            state["_ua"] = self.user_agent
            state_json = json.dumps(state)

            SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
            encrypted_str = SessionEncryptor.encrypt_string(state_json)
            with open(session_file, "wb") as f:
                f.write(encrypted_str.encode("utf-8"))
            logger.info(f"Saved encrypted session state to {session_file} for user {self.user_id} on {platform}.")
        except Exception as e:
            logger.error(f"Failed to save session state: {e}")


    async def close(self):
        """Clean up and close browser instance safely, releasing the concurrency slot."""
        logger.info("Shutting down browser and Playwright driver...")
        try:
            if self.page:
                try:
                    await self.page.close()
                except Exception:
                    pass
            if self.context:
                try:
                    await self.context.close()
                except Exception:
                    pass
            if self.browser:
                try:
                    await self.browser.close()
                except Exception:
                    pass
            if self.playwright:
                try:
                    await self.playwright.stop()
                except Exception:
                    pass
        finally:
            if getattr(self, "_acquired", False):
                self.get_semaphore().release()
                self._acquired = False


# ---------------------------------------------------------------------------
# Proxy helpers
# ---------------------------------------------------------------------------

def _parse_proxy_url(proxy_url: str) -> Optional[dict]:
    """
    Parse a proxy URL string into Playwright's proxy dict format.

    Supported formats:
      http://user:pass@host:port
      http://host:port
      socks5://host:port
      socks5://user:pass@host:port
    """
    try:
        from urllib.parse import urlparse
        parsed = urlparse(proxy_url.strip())
        if not parsed.scheme or not parsed.hostname:
            return None
        server = f"{parsed.scheme}://{parsed.hostname}"
        if parsed.port:
            server += f":{parsed.port}"
        result: dict = {"server": server}
        if parsed.username:
            result["username"] = parsed.username
        if parsed.password:
            result["password"] = parsed.password
        return result
    except Exception:
        return None


def _mask_proxy(proxy_url: str) -> str:
    """Replace the password in a proxy URL with *** for safe logging."""
    try:
        from urllib.parse import urlparse, urlunparse
        p = urlparse(proxy_url)
        if p.password:
            masked = p._replace(netloc=f"{p.username}:***@{p.hostname}" + (f":{p.port}" if p.port else ""))
            return urlunparse(masked)
    except Exception:
        pass
    return proxy_url
