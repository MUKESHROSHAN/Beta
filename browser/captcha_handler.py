import asyncio
from loguru import logger
from playwright.async_api import Page

class CaptchaHandler:
    @staticmethod
    async def detect_captcha(page: Page) -> bool:
        """Detect standard CAPTCHA and bot protection indicators on screen."""
        captcha_indicators = [
            "iframe[src*='recaptcha']",
            "iframe[src*='hcaptcha']",
            "div.g-recaptcha",
            "#cf-challenge",
            "iframe[src*='cloudflare']",
            "text=Verify you are human",
            "text=Please complete the security check"
        ]
        
        for selector in captcha_indicators:
            try:
                locator = page.locator(selector)
                if await locator.count() > 0 and await locator.first.is_visible():
                    logger.warning(f"Detected CAPTCHA indicator matching selector: {selector}")
                    return True
            except Exception:
                pass
        return False

    @classmethod
    async def solve_or_wait(cls, page: Page, timeout_seconds: int = 60) -> bool:
        """Wait for manual solving of CAPTCHA if detected."""
        if not await cls.detect_captcha(page):
            return True
            
        logger.warning(f"CAPTCHA detected. Pausing execution for up to {timeout_seconds} seconds to allow manual solving...")
        
        # Check in a loop if the CAPTCHA is cleared
        for elapsed in range(0, timeout_seconds, 2):
            await asyncio.sleep(2)
            if not await cls.detect_captcha(page):
                logger.info("CAPTCHA cleared. Continuing workflow...")
                return True
                
        logger.error("CAPTCHA not solved within timeframe. Skipping page/operation.")
        return False
