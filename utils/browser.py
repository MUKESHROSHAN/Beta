"""
Browser Manager

Responsibilities
----------------
- Launch Chrome
- Create Browser Context
- Load Existing Session
- Save Session
- Close Browser
"""

from pathlib import Path

from playwright.sync_api import sync_playwright


class BrowserManager:

    def __init__(self, headless=False):

        self.headless = headless

        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None

        ROOT = Path(__file__).resolve().parent.parent

        self.session_file = (
            ROOT
            / "config"
            / "naukri_session.json"
        )

    # ======================================================
    # Start Browser
    # ======================================================

    def start(self):

        self.playwright = sync_playwright().start()

        self.browser = self.playwright.chromium.launch(
            channel="chrome",
            headless=self.headless,
            slow_mo=50,
            args=[
                "--start-maximized",
                "--disable-blink-features=AutomationControlled"
            ]
        )

        return self

    # ======================================================
    # Fresh Browser Context
    # ======================================================

    def new_context(self):

        self.context = self.browser.new_context(
            viewport=None,
            ignore_https_errors=True,
            accept_downloads=True
        )

        self.page = self.context.new_page()

        self.page.set_default_timeout(30000)

        return self.page

    # ======================================================
    # Existing Session
    # ======================================================

    def existing_context(self):

        use_session = (
            self.session_file.exists()
            and
            self.session_file.stat().st_size > 10
        )

        if use_session:

            print("Loading saved Naukri session...")

            self.context = self.browser.new_context(
                storage_state=str(self.session_file),
                viewport=None,
                ignore_https_errors=True,
                accept_downloads=True
            )

        else:

            print("No session found. Creating new context...")

            self.context = self.browser.new_context(
                viewport=None,
                ignore_https_errors=True,
                accept_downloads=True
            )

        self.page = self.context.new_page()

        self.page.set_default_timeout(30000)

        return self.page

    # ======================================================
    # Save Login Session
    # ======================================================

    def save_session(self):

        if self.context:

            self.context.storage_state(
                path=str(self.session_file)
            )

            print("\nSession saved successfully.")

    # ======================================================
    # Close Browser
    # ======================================================

    def close(self):

        if self.context:
            self.context.close()

        if self.browser:
            self.browser.close()

        if self.playwright:
            self.playwright.stop()