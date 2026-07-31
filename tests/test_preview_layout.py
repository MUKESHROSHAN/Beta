import os
import time
import socket
import pytest
from multiprocessing import Process
import uvicorn
from playwright.sync_api import sync_playwright
from api.app import app
from utils.database import engine, SQLModel, get_default_user_id, get_user_profile

def get_free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("", 0))
    port = s.getsockname()[1]
    s.close()
    return port

def run_server(port):
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")

@pytest.fixture(scope="module")
def live_server():
    # Ensure tables are created
    SQLModel.metadata.create_all(engine)
    
    port = get_free_port()
    proc = Process(target=run_server, args=(port,), daemon=True)
    proc.start()
    
    # Wait for server to start
    time.sleep(2)
    yield f"http://127.0.0.1:{port}"
    proc.terminate()
    proc.join()

def test_preview_iframe_height(live_server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        # Create a large viewport
        context = browser.new_context(viewport={"width": 1280, "height": 953})
        page = context.new_page()
        
        # Navigate to home
        page.goto(live_server)
        
        # Bypass authentication using localStorage
        # We also need a default user profile to ensure template rendering works
        user_id = get_default_user_id()
        profile = get_user_profile(user_id)
        
        # Sign the user ID to bypass auth correctly
        from api.app import sign_user_id
        signed_token = sign_user_id(user_id)
        
        page.evaluate(f"""() => {{
            localStorage.setItem('isAuthenticated', 'true');
            localStorage.setItem('userId', '{signed_token}');
            localStorage.setItem('username', 'testuser');
        }}""")
        
        # Reload to apply changes and bypass auth
        page.goto(live_server)
        
        # Verify dashboard is visible
        page.wait_for_selector("#menu-templates")
        
        # Navigate to Resume Forge
        page.click("#menu-templates")
        page.wait_for_selector("#sect-templates")
        
        # Trigger Live Preview for Resume
        page.evaluate("""() => {
            loadLivePreview('professional', 'resume', null);
        }""")
        
        # Wait for the preview modal to open and iframe to become visible
        page.wait_for_selector("#preview-modal:not(.hidden)")
        page.wait_for_selector("#preview-iframe")
        
        # Small wait for layout stability
        page.wait_for_timeout(1000)
        
        # Get bounding box of the iframe and its parent (.modal-body)
        iframe_box = page.locator("#preview-iframe").bounding_box()
        modal_body_box = page.locator("#preview-modal .modal-body").bounding_box()
        
        print("Iframe bounding box:", iframe_box)
        print("Modal body bounding box:", modal_body_box)
        
        assert iframe_box is not None, "Iframe must be rendered and visible"
        assert modal_body_box is not None, "Modal body must be rendered and visible"
        
        # Verify that the height is significantly larger than the old 500px restriction
        assert iframe_box["height"] > 550, f"Iframe height {iframe_box['height']}px is still constrained! Expected it to be > 550px."
        assert modal_body_box["height"] > 550, f"Modal body height {modal_body_box['height']}px is still constrained! Expected it to be > 550px."
        
        browser.close()

def test_coverletter_live_preview_title_and_pdf(live_server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 953})
        page = context.new_page()
        
        page.goto(live_server)
        user_id = get_default_user_id()
        from api.app import sign_user_id
        signed_token = sign_user_id(user_id)
        
        page.evaluate(f"""() => {{
            localStorage.setItem('isAuthenticated', 'true');
            localStorage.setItem('userId', '{signed_token}');
            localStorage.setItem('username', 'testuser');
        }}""")
        
        page.goto(live_server)
        page.wait_for_selector("#menu-templates")
        
        # Test 1: Open Resume Preview -> Header should say "Resume Live Preview"
        page.click("#menu-templates")
        page.evaluate("""() => {
            loadLivePreview('professional', 'resume', null);
        }""")
        page.wait_for_selector("#preview-modal:not(.hidden)")
        
        title_text = page.locator("#preview-modal-title").inner_text()
        assert title_text == "Resume Live Preview", f"Expected 'Resume Live Preview', got '{title_text}'"
        
        # Close modal
        page.locator("#btn-close-preview").click(force=True)
        page.wait_for_selector("#preview-modal", state="hidden")
        
        # Test 2: Trigger Cover Letter Preview from JS -> Header should say "Coverletter Live Preview"
        page.evaluate("""() => {
            loadLivePreview('professional', 'coverletter', null, 'Dear Hiring Manager, this is a test cover letter text.', 'Tech Corp', 'QA Engineer');
        }""")
        
        page.wait_for_selector("#preview-modal:not(.hidden)")
        cl_title_text = page.locator("#preview-modal-title").inner_text()
        assert cl_title_text == "Coverletter Live Preview", f"Expected 'Coverletter Live Preview', got '{cl_title_text}'"
        
        # Wait for PDF loading
        page.wait_for_timeout(2000)
        
        # Check iframe srcdoc does not contain 'Failed to compile PDF preview'
        iframe = page.locator("#preview-iframe")
        srcdoc = iframe.get_attribute("srcdoc") or ""
        assert "Failed to compile PDF preview" not in srcdoc, "Cover letter PDF preview compilation failed inside iframe!"
        
        browser.close()

