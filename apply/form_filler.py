import os
from pathlib import Path
from loguru import logger
from playwright.async_api import Page, TimeoutError

class FormFiller:
    @staticmethod
    async def fill_text(page: Page, selector: str, value: str):
        """Locate a field, click it, clear it, and type a value."""
        try:
            locator = page.locator(selector).first
            await locator.scroll_into_view_if_needed()
            await locator.click()
            await locator.fill("")
            await locator.type(value, delay=50)
            logger.info(f"Filled field {selector} with value: {value}")
        except Exception as e:
            logger.warning(f"Could not fill field {selector}: {e}")

    @staticmethod
    async def select_option(page: Page, selector: str, option_text: str):
        """Select an option from a standard select element or custom dropdown."""
        try:
            locator = page.locator(selector).first
            await locator.scroll_into_view_if_needed()
            
            # Try standard select tag
            tag_name = await locator.evaluate("el => el.tagName.toLowerCase()")
            if tag_name == "select":
                await locator.select_option(label=option_text)
                logger.info(f"Selected standard option '{option_text}' in dropdown {selector}")
                return
                
            # Try custom dropdown structure
            await locator.click()
            await page.wait_for_timeout(500)
            # Find list option containing the text
            option_locator = page.locator(f"li:has-text('{option_text}'), div:has-text('{option_text}')").first
            if await option_locator.count() > 0:
                await option_locator.click()
                logger.info(f"Selected custom option '{option_text}' in dropdown {selector}")
            else:
                logger.warning(f"Option '{option_text}' not found in custom list.")
        except Exception as e:
            logger.warning(f"Could not select option in {selector}: {e}")

    @staticmethod
    async def click_radio_or_checkbox(page: Page, label_text: str):
        """Click radio/checkbox options matching label text."""
        try:
            # Look for labels containing the text
            label_loc = page.locator(f"label:has-text('{label_text}'), span:has-text('{label_text}')").first
            await label_loc.scroll_into_view_if_needed()
            await label_loc.click()
            logger.info(f"Clicked option matching label: {label_text}")
        except Exception as e:
            logger.warning(f"Could not click option with label '{label_text}': {e}")

    @staticmethod
    async def upload_file(page: Page, selector: str, file_path: str):
        """Upload a file using file chooser or input file element."""
        if not os.path.exists(file_path):
            logger.error(f"File path does not exist: {file_path}")
            return
            
        try:
            locator = page.locator(selector).first
            async with page.expect_file_chooser() as fc_info:
                await locator.click()
            file_chooser = await fc_info.value
            await file_chooser.set_files(file_path)
            logger.info(f"Uploaded file {file_path} using chooser.")
        except Exception:
            try:
                # Direct input fill
                await page.fill(selector, file_path)
                logger.info(f"Directly uploaded file {file_path} to input field.")
            except Exception as e:
                logger.warning(f"Failed to upload file to {selector}: {e}")
