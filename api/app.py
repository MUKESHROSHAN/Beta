import os
import sys
import time
import asyncio
import html
import builtins
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from loguru import logger
from sqlmodel import Session, select
from dotenv import load_dotenv
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

load_dotenv()

if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from utils.database import init_db, engine, FeatureFlag, PlatformSettings, User
from core.state import AutomationStateManager, current_user_id
from scheduler.quest_scheduler_service import start_scheduler_service
from api.deps import (
    SECRET_KEY,
    sign_user_id,
    verify_signed_user_id,
    get_current_user_id,
    get_current_admin,
    get_current_super_admin,
    check_user_plan_limit,
    _maint_cache,
)

from api.services.profile_service import map_profile_to_resume_json
from api.routers.automation import automate_naukri_resume_upload

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle application startup and shutdown lifecycle."""
    if "pytest" not in sys.modules:
        start_scheduler_service()
    yield

# Rate limiter (slowapi)
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(title="Naukri Job Automation Dashboard API", lifespan=lifespan)

# Attach rate limiter state and error handler
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# CORS configuration  — Fix #12: Read from env var, don't hardcode localhost in prod
_cors_env = os.getenv("CORS_ORIGINS", "").strip()
if _cors_env:
    _cors_origins = [o.strip() for o in _cors_env.split() if o.strip()]
else:
    # Safe production default: only same-host. Set CORS_ORIGINS in .env for dev.
    _cors_origins = ["http://localhost:8000", "http://127.0.0.1:8000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-User-Id", "Authorization"],
)

# Security headers middleware (LOW-04)
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://accounts.google.com https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; "
        "font-src 'self' https://fonts.gstatic.com https://cdn.jsdelivr.net; "
        "img-src 'self' data: https:; "
        "object-src 'self' blob: data:; "
        "frame-src 'self' blob: data:; "
        "child-src 'self' blob: data:; "
        "connect-src 'self' https://accounts.google.com;"
    )
    return response

# Maintenance middleware  — Fix #11: Cache the flag in-memory with a 30s TTL
# to avoid a DB round-trip on every request. Imported from api.deps for instant admin invalidation.
_MAINT_CACHE_TTL = 30  # seconds

@app.middleware("http")
async def check_maintenance_mode(request: Request, call_next):
    if "pytest" in sys.modules:
        return await call_next(request)
    path = request.url.path
    if path.startswith("/static") or path.startswith("/docs") or path.startswith("/openapi.json"):
        return await call_next(request)
    if path in ("/admin", "/admin/") or path.startswith("/api/admin") or path.startswith("/api/auth/login"):
        return await call_next(request)

    try:
        now = time.monotonic()
        if now >= _maint_cache["expires"]:
            # Cache miss — refresh from DB
            with Session(engine) as session:
                flag = session.exec(select(FeatureFlag).where(FeatureFlag.flag_name == "maintenance_mode")).first()
                if flag and flag.is_enabled:
                    maint_msg_setting = session.exec(select(PlatformSettings).where(PlatformSettings.key == "maintenance_message")).first()
                    msg = maint_msg_setting.value if maint_msg_setting else "QuestForge is currently undergoing scheduled maintenance. Please try again later."
                else:
                    msg = ""
                _maint_cache["enabled"] = bool(flag and flag.is_enabled)
                _maint_cache["message"] = msg
                _maint_cache["expires"] = now + _MAINT_CACHE_TTL

        if _maint_cache["enabled"]:
            msg = _maint_cache["message"]

            auth_header = request.headers.get("Authorization") or request.headers.get("X-User-Id")
            token = None
            if auth_header:
                if auth_header.startswith("Bearer "):
                    token = auth_header.split(" ")[1]
                else:
                    token = auth_header

            if token:
                uid = verify_signed_user_id(token)
                if uid is not None:
                    with Session(engine) as session:
                        user = session.get(User, uid)
                        if user and user.role in ["Admin", "Super Admin"]:
                            return await call_next(request)

            if path.startswith("/api"):
                return JSONResponse(status_code=503, content={"status": "maintenance", "message": msg})
            else:
                display_msg = msg
                if display_msg.startswith('"') and display_msg.endswith('"'):
                    display_msg = display_msg[1:-1]
                safe_msg = html.escape(display_msg)
                maint_tmpl = Path(__file__).parent / "templates" / "maintenance.html"
                raw_html = maint_tmpl.read_text(encoding="utf-8")
                html_content = raw_html.replace("{display_msg}", safe_msg)
                return HTMLResponse(status_code=503, content=html_content)
    except Exception as e:
        logger.error(f"Error checking maintenance mode: {e}")

    return await call_next(request)

init_db()

def mock_input(prompt=""):
    logger.warning(f"Blocking input request bypassed in web server mode: '{prompt}'")
    raise RuntimeError("Interactive input is disabled in web server mode.")

builtins.input = mock_input

def web_log_sink(message):
    uid = current_user_id.get(0)
    if "user_id" in message.record["extra"]:
        uid = message.record["extra"]["user_id"]
    if uid > 0:
        state = AutomationStateManager.get_state(uid)
        state.add_log(message.record["message"])
    else:
        for _uid, state in AutomationStateManager._states.items():
            if state.is_running:
                state.add_log(message.record["message"])

logger.add(web_log_sink, format="{message}")

ROOT_DIR = Path(__file__).resolve().parent.parent

@app.get("/")
def read_index():
    index_path = ROOT_DIR / "api" / "static" / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Index HTML page not found. Please build static assets.")
    return FileResponse(index_path)

@app.get("/api/health", include_in_schema=True, tags=["Health"])
def health_check():
    """Public health-check endpoint for load balancers and uptime monitors."""
    return {"status": "ok", "service": "QuestForge API"}

@app.get("/admin")
def serve_admin_portal():
    admin_path = ROOT_DIR / "api" / "static" / "admin.html"
    if not admin_path.exists():
        raise HTTPException(status_code=404, detail="Admin HTML page not found.")
    return FileResponse(admin_path)

# Register routers
from api.routers import auth, profile, automation, resume_forge, scheduler
from api.routers.admin import dashboard, users, analytics, settings

app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(automation.router)
app.include_router(resume_forge.router)
app.include_router(scheduler.router)
app.include_router(dashboard.router)
app.include_router(users.router)
app.include_router(analytics.router)
app.include_router(settings.router)

static_dir = ROOT_DIR / "api" / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
