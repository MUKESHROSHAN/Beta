import os
import json
import hashlib
import re
from datetime import datetime
from typing import List, Optional
from sqlmodel import Field, SQLModel, Session, create_engine, select, Relationship
from pathlib import Path
from loguru import logger
from sqlalchemy import Index

# Ensure data directory exists
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

DEFAULT_DB_URL = f"sqlite:///{DATA_DIR}/jobs.db"
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DB_URL)

# Configure connection pooling and timeout options based on engine type
if "sqlite" in DATABASE_URL:
    engine = create_engine(
        DATABASE_URL,
        echo=False,
        connect_args={"check_same_thread": False, "timeout": 30}
    )
    
    # Enable WAL mode and other performance parameters for SQLite to avoid lock collisions
    from sqlalchemy import event
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.close()
else:
    # Scale connection pool for production databases (PostgreSQL) under high concurrency
    engine = create_engine(
        DATABASE_URL,
        echo=False,
        pool_size=30,
        max_overflow=70,
        pool_recycle=1800,
        pool_pre_ping=True
    )

from utils.security import hash_password, verify_password


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True)
    password: str  # Hashed
    role: str = Field(default="User")  # User / Admin / Super Admin
    status: str = Field(default="Active")  # Active / Suspended / Pending Approval
    plan: str = Field(default="Free")  # Free / Starter / Professional / Enterprise
    country: str = Field(default="IN")
    signup_date: datetime = Field(default_factory=datetime.utcnow)
    last_login: Optional[datetime] = None
    # Brute-force lockout tracking
    failed_login_attempts: int = Field(default=0)
    locked_until: Optional[datetime] = Field(default=None, nullable=True)
    # Beta approval tracking
    beta_code: Optional[str] = Field(default=None, index=True)
    approved_by: Optional[int] = Field(default=None, foreign_key="user.id", nullable=True)
    approved_at: Optional[datetime] = Field(default=None, nullable=True)

class UserRole(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    role: str  # User / Admin / Super Admin

class AdminUser(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    role: str = "Admin"  # Admin / Super Admin
    permissions: str = ""  # Comma separated permissions list

class Subscription(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    plan_name: str  # Free / Starter / Professional / Enterprise
    status: str  # active / expired / cancelled / trial
    expiry_date: datetime
    price_paid: float
    billing_cycle: str  # monthly / yearly
    created_at: datetime = Field(default_factory=datetime.utcnow)

class Revenue(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    amount: float
    currency: str = "USD"
    transaction_type: str  # payment / refund
    plan_name: str
    country: str = "US"
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class PaymentHistory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    amount: float
    currency: str = "USD"
    status: str  # succeeded / failed / refunded
    transaction_id: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class AuditLog(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True, nullable=True)
    action: str
    details: str
    ip_address: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow, index=True)

class SystemHealth(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    api_status: str = "Healthy"
    database_status: str = "Healthy"
    redis_status: str = "Healthy"
    queue_status: str = "Healthy"
    disk_usage_percent: float = 0.0
    cpu_usage_percent: float = 0.0
    memory_usage_percent: float = 0.0
    browser_workers_count: int = 0
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class PortalHealth(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    portal_name: str  # naukri / linkedin / indeed / foundit
    status: str  # Healthy / Warning / Offline
    sync_success_rate: float = 100.0
    avg_login_time_ms: int = 0
    avg_apply_time_ms: int = 0
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class FeatureFlag(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    flag_name: str = Field(unique=True, index=True)
    description: Optional[str] = ""
    is_enabled: bool = True
    updated_at: datetime = Field(default_factory=datetime.utcnow)

class PlatformSettings(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    key: str = Field(unique=True, index=True)
    value: str
    is_encrypted: bool = False
    updated_at: datetime = Field(default_factory=datetime.utcnow)

class ResumeProfile(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    first_name: str
    last_name: Optional[str] = None
    email: str
    mobile: str
    current_location: str
    personal_summary: Optional[str] = None
    dob: Optional[str] = None
    gender: Optional[str] = None
    years_of_experience: float = 0.0
    notice_period_days: int = 30
    current_ctc_lpa: float = 0.0
    expected_ctc_lpa: float = 0.0
    current_company: Optional[str] = None
    skills: str = ""  # Comma-separated
    preferred_roles: str = ""  # Comma-separated
    preferred_locations: str = ""  # Comma-separated
    notes: Optional[str] = ""
    certifications: Optional[str] = ""  # Comma-separated
    languages: Optional[str] = ""  # Comma-separated
    linkedin_url: Optional[str] = ""
    github_url: Optional[str] = ""
    portfolio_url: Optional[str] = ""

class UserResume(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    filename: str
    file_data: bytes  # Binary file data (PDF or Word)
    uploaded_at: datetime = Field(default_factory=datetime.utcnow)

class WorkExperience(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    is_current: bool = False
    employment_type: str = "Full-time"  # Full-time / Internship
    company_name: str
    job_title: str = ""
    join_date: str
    end_date: Optional[str] = ""
    salary: str = ""
    skills_used: str = ""
    project_details: str = ""
    notice_period: str = ""
    client_name: Optional[str] = ""
    domain_name: Optional[str] = ""

class DomainExperience(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    domain_name: str
    years_of_experience: float

class LanguageSkill(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    language: str
    proficiency: str

class TechnicalSkillCategory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    category_name: str
    skills: str = ""

class CertificationDetail(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    name: str
    issuer: Optional[str] = ""
    year: Optional[str] = ""

class EducationDetail(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    degree: str
    stream: Optional[str] = ""
    institution: str
    duration: Optional[str] = ""
    score: Optional[str] = ""

class AutomationSettings(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    headless: bool = True
    timeout: int = 30000
    max_jobs_per_role: int = 20
    max_applies_per_day: int = 25
    min_score_to_apply: int = 50
    ai_matcher: bool = True
    ai_provider: str = "gemini"
    ai_model: str = "gemini-2.0-flash"
    enable_easy_apply: bool = True
    enable_notifications: bool = False
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    naukri_enable: bool = True
    naukri_username: Optional[str] = None
    naukri_password: Optional[str] = None
    linkedin_enable: bool = False
    linkedin_username: Optional[str] = None
    linkedin_password: Optional[str] = None
    indeed_enable: bool = False
    indeed_username: Optional[str] = None
    indeed_password: Optional[str] = None
    ignored_companies: Optional[str] = ""
    proxy_url: Optional[str] = ""  # HTTP/SOCKS proxy URL for browser automation evasion


class QuestScheduler(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    enabled: bool = Field(default=False)
    schedule_type: str = Field(default="manual")  # manual, one_time, daily, weekly, monthly, cron
    run_date: Optional[str] = Field(default=None)  # YYYY-MM-DD
    run_time: Optional[str] = Field(default="20:30")  # HH:MM or 12h/24h format
    timezone: str = Field(default="Asia/Kolkata")
    time_format: str = Field(default="12h")  # 12h or 24h
    retry_enabled: bool = Field(default=False)
    retry_count: int = Field(default=3)
    retry_delay: int = Field(default=5)  # in minutes
    run_headless: bool = Field(default=True)
    identity_refresh: bool = Field(default=False)
    resume_sync: bool = Field(default=False)
    resume_generation: bool = Field(default=False)
    cover_letter_generation: bool = Field(default=False)
    portal_sync: bool = Field(default=False)
    ai_matching: bool = Field(default=True)
    auto_apply: bool = Field(default=True)
    notifications: bool = Field(default=True)
    run_immediately_after_login: bool = Field(default=False)
    prevent_duplicate_runs: bool = Field(default=True)
    skip_if_running: bool = Field(default=True)
    status: str = Field(default="Manual Mode")
    last_run: Optional[datetime] = Field(default=None)
    next_run: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class QuestExecutionHistory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    trigger_type: str = Field(default="Manual")  # Manual, Scheduled, Retry
    started_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = Field(default=None)
    duration: Optional[str] = Field(default=None)  # "HH:MM:SS"
    jobs_found: int = Field(default=0)
    jobs_matched: int = Field(default=0)
    jobs_applied: int = Field(default=0)
    status: str = Field(default="Running")  # Running, Completed, Failed, Cancelled
    errors: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow)



class Job(SQLModel, table=True):
    __table_args__ = (
        Index("ix_job_user_job_url", "user_id", "job_url", unique=True),
    )
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    title: str
    company: str
    location: str
    experience: str
    salary: str
    job_url: str = Field(index=True)
    posted_date: str
    skills: str  # Comma separated
    description: str
    recruiter: Optional[str] = None
    easy_apply_available: bool = False
    scraped_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    match_score: Optional[float] = None
    status: str = "new"  # new, matched, skipped, applied, failed
    platform: str = Field(default="naukri")
    date_of_publish: Optional[str] = Field(default=None, nullable=True)
    date_of_applied: Optional[str] = Field(default=None, nullable=True)
    
    # Relationships
    application: Optional["Application"] = Relationship(back_populates="job")

class Application(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    job_id: int = Field(foreign_key="job.id", unique=True)
    company_name: Optional[str] = Field(default=None, nullable=True)
    status: str  # applied, failed, skipped
    applied_at: datetime = Field(default_factory=datetime.utcnow)
    cover_letter: Optional[str] = None
    answers: Optional[str] = None  # JSON string of responses
    error_message: Optional[str] = None
    
    # Relationships
    job: Optional[Job] = Relationship(back_populates="application")

# --- Resume Forge Models ---

class ResumeForgeMaster(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    title: str = Field(default="Master Resume")
    content_json: str  # JSON payload of complete master resume
    updated_at: datetime = Field(default_factory=datetime.utcnow)

class ResumeVersion(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    version_name: str  # e.g., "Google Resume", "Amazon Resume"
    target_role: Optional[str] = None
    content_json: str  # JSON payload of optimized version
    ats_score: Optional[int] = None
    status: str = Field(default="draft")  # draft, applied, interview, rejected, archived
    created_at: datetime = Field(default_factory=datetime.utcnow)

class CoverLetterRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    company_name: str
    job_title: str
    content: str
    tone: str = Field(default="Professional")
    created_at: datetime = Field(default_factory=datetime.utcnow)

class ATSAnalysisRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    overall_score: int
    matched_keywords: str  # JSON list
    missing_keywords: str  # JSON list
    weak_areas: str  # JSON list
    suggestions: str  # JSON list
    created_at: datetime = Field(default_factory=datetime.utcnow)

class InterviewQuestionsRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    job_title: str
    questions_json: str  # JSON breakdown (technical, hr, behavioral, coding, project)
    created_at: datetime = Field(default_factory=datetime.utcnow)

class AIUsageLog(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    provider: str  # gemini, openai, claude, deepseek
    model: str
    feature_name: str
    tokens_used: int = 0
    prompt_tokens: int = Field(default=0)
    completion_tokens: int = Field(default=0)
    cost_usd: float = 0.0
    latency_ms: int = 0
    status: str = Field(default="success")  # success / failed
    timestamp: datetime = Field(default_factory=datetime.utcnow, index=True)

class AICache(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    cache_key: str = Field(unique=True, index=True)  # MD5 hash of feature_name + prompt
    response_text: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    # TTL: cache entries older than this are pruned by prune_expired_cache()
    expires_at: Optional[datetime] = Field(default=None, nullable=True, index=True)


def prune_expired_cache() -> int:
    """Delete AICache entries whose expires_at has passed. Returns the count removed."""
    try:
        now = datetime.utcnow()
        with Session(engine) as session:
            expired = session.exec(
                select(AICache).where(AICache.expires_at != None, AICache.expires_at < now)
            ).all()
            count = len(expired)
            for entry in expired:
                session.delete(entry)
            session.commit()
            if count:
                logger.info(f"Pruned {count} expired AICache entries.")
            return count
    except Exception as e:
        logger.warning(f"Error pruning AICache: {e}")
        return 0


# Default TTL for new cache entries (hours). Override with AICACHE_TTL_HOURS env var.
AICACHE_TTL_HOURS: int = int(os.getenv("AICACHE_TTL_HOURS", "24"))

class ApplicationPackage(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    job_id: Optional[int] = Field(default=None, foreign_key="job.id", nullable=True)
    company_name: str
    job_title: str
    job_url: Optional[str] = None
    platform: str = "custom"
    salary: Optional[str] = None
    location: Optional[str] = None
    recruiter_name: Optional[str] = None
    recruiter_email: Optional[str] = None
    resume_version_id: Optional[int] = Field(default=None, foreign_key="resumeversion.id", nullable=True)
    cover_letter_id: Optional[int] = Field(default=None, foreign_key="coverletterrecord.id", nullable=True)
    ats_analysis_id: Optional[int] = Field(default=None, foreign_key="atsanalysisrecord.id", nullable=True)
    interview_questions_id: Optional[int] = Field(default=None, foreign_key="interviewquestionsrecord.id", nullable=True)
    ats_score: int = 0
    current_status: str = Field(default="draft")  # draft, approved, applied, interviewing, rejected
    applied_date: Optional[datetime] = None
    notes: Optional[str] = None
    ai_provider: str = "gemini"
    ai_model: str = "gemini-3.6-flash"
    ai_version: str = "1.0"
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ManualApplication(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    job_title: str
    company: str
    match_score: float
    job_url: str
    note: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class UserQACache(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    question: str = Field(index=True)  # Normalized question text
    answer: str

class QARepository:
    @staticmethod
    def get_user_qa_cache(user_id: int) -> dict:
        """Fetch all Q&A cached records for a user and return as a dict."""
        with Session(engine) as session:
            statement = select(UserQACache).where(UserQACache.user_id == user_id)
            records = session.exec(statement).all()
            return {r.question: r.answer for r in records}

    @staticmethod
    def save_user_qa(user_id: int, question: str, answer: str):
        """Save/update a single Q&A record for a user in the database."""
        with Session(engine) as session:
            statement = select(UserQACache).where(
                UserQACache.user_id == user_id, 
                UserQACache.question == question
            )
            existing = session.exec(statement).first()
            if existing:
                existing.answer = answer
                session.add(existing)
            else:
                new_record = UserQACache(user_id=user_id, question=question, answer=answer)
                session.add(new_record)
            session.commit()

def get_default_user_id() -> Optional[int]:
    """Fetch the first user's ID. Returns None if no users exist (never auto-creates)."""
    with Session(engine) as session:
        user = session.exec(select(User)).first()
        return user.id if user else None

def is_global_headless_enabled() -> bool:
    """Check if the global run_headless flag is enabled in the database."""
    try:
        with Session(engine) as session:
            flag = session.exec(select(FeatureFlag).where(FeatureFlag.flag_name == "run_headless")).first()
            return flag.is_enabled if flag else True
    except Exception as e:
        logger.warning(f"Error checking global run_headless flag: {e}")
        return True

def get_global_rotating_proxies() -> list[str]:
    """Retrieve and parse the list of global rotating proxies from PlatformSettings."""
    try:
        with Session(engine) as session:
            setting = session.exec(select(PlatformSettings).where(PlatformSettings.key == "rotating_proxies")).first()
            if not setting or not setting.value:
                return []
            
            # Remove any wrapping quotes from standard settings JSON encoding
            raw_val = setting.value.strip()
            if (raw_val.startswith('"') and raw_val.endswith('"')) or (raw_val.startswith("'") and raw_val.endswith("'")):
                raw_val = raw_val[1:-1].strip()
                
            # Split by commas or newlines, filter out empty lines/comments
            proxies = []
            for item in raw_val.replace("\n", ",").split(","):
                cleaned = item.strip()
                if cleaned and not cleaned.startswith("#"):
                    proxies.append(cleaned)
            return proxies
    except Exception as e:
        logger.warning(f"Error fetching global rotating proxies: {e}")
        return []

def init_db():
    """Create database tables if they do not exist."""
    logger.info("Initializing database schema...")
    SQLModel.metadata.create_all(engine)
    
    # Auto-migration: drop unmaintained tables and optimize application table
    try:
        from sqlalchemy import text
        with Session(engine) as session:
            # 1. Drop unmaintained tables
            session.execute(text("DROP TABLE IF EXISTS automationevidence"))
            session.execute(text("DROP TABLE IF EXISTS userautomationreport"))
            session.commit()

            # Create performance indexes if they don't exist
            session.execute(text("CREATE INDEX IF NOT EXISTS ix_auditlog_timestamp ON auditlog(timestamp)"))
            session.execute(text("CREATE INDEX IF NOT EXISTS ix_aiusagelog_timestamp ON aiusagelog(timestamp)"))
            session.execute(text("CREATE INDEX IF NOT EXISTS ix_aicache_expires_at ON aicache(expires_at)"))
            session.execute(text("CREATE INDEX IF NOT EXISTS ix_job_scraped_at ON job(scraped_at)"))
            session.commit()

            # Migrate legacy aiusage table to aiusagelog if it exists
            from sqlalchemy import inspect
            inspector = inspect(engine)
            if "aiusage" in inspector.get_table_names():
                logger.info("Migrating legacy AIUsage table records to AIUsageLog...")
                try:
                    legacy_records = session.execute(text("SELECT user_id, provider, model, feature_used, input_tokens, output_tokens, total_tokens, cost, latency_ms, status, timestamp FROM aiusage")).all()
                    for row in legacy_records:
                        user_id, provider, model, feature_used, input_tokens, output_tokens, total_tokens, cost, latency_ms, status, timestamp = row
                        
                        if isinstance(timestamp, str):
                            try:
                                from dateutil.parser import parse as parse_date
                                dt = parse_date(timestamp)
                            except Exception:
                                dt = datetime.utcnow()
                        else:
                            dt = timestamp or datetime.utcnow()

                        log = AIUsageLog(
                            user_id=user_id,
                            provider=provider,
                            model=model,
                            feature_name=feature_used,
                            tokens_used=total_tokens or 0,
                            prompt_tokens=input_tokens or 0,
                            completion_tokens=output_tokens or 0,
                            cost_usd=cost or 0.0,
                            latency_ms=latency_ms or 0,
                            status=status or "success",
                            timestamp=dt
                        )
                        session.add(log)
                    session.commit()
                    
                    session.execute(text("DROP TABLE aiusage"))
                    session.commit()
                    logger.info("Successfully migrated legacy AIUsage records and dropped the table.")
                except Exception as e_aiusage:
                    logger.warning(f"Error migrating legacy AIUsage table: {e_aiusage}")

            # Migrate user table columns for admin capabilities if they don't exist
            for col, col_type in [
                ("role", "TEXT"),
                ("status", "TEXT"),
                ("plan", "TEXT"),
                ("country", "TEXT"),
                ("signup_date", "TEXT"),
                ("last_login", "TEXT"),
                ("failed_login_attempts", "INTEGER"),
                ("locked_until", "TEXT"),
                ("beta_code", "TEXT"),
                ("approved_by", "INTEGER"),
                ("approved_at", "TEXT"),
            ]:
                try:
                    session.execute(text(f"SELECT {col} FROM user LIMIT 1"))
                except Exception:
                    logger.info(f"Migrating user table: adding {col} column...")
                    session.execute(text(f"ALTER TABLE user ADD COLUMN {col} {col_type}"))
                    session.commit()

            # Seed default values for existing rows
            try:
                session.execute(text("UPDATE user SET role = 'User' WHERE role IS NULL"))
                session.execute(text("UPDATE user SET status = 'Active' WHERE status IS NULL"))
                session.execute(text("UPDATE user SET plan = 'Free' WHERE plan IS NULL"))
                session.execute(text("UPDATE user SET country = 'IN' WHERE country IS NULL"))
                session.execute(text("UPDATE user SET signup_date = datetime('now') WHERE signup_date IS NULL"))
                session.execute(text("UPDATE user SET failed_login_attempts = 0 WHERE failed_login_attempts IS NULL"))
                session.commit()
            except Exception as e_updates:
                logger.warning(f"Error setting default values for user columns: {e_updates}")
            
            # 2. Add company_name column if it doesn't exist
            try:
                session.execute(text("SELECT company_name FROM application LIMIT 1"))
            except Exception:
                logger.info("Migrating application table: adding company_name column...")
                session.execute(text("ALTER TABLE application ADD COLUMN company_name TEXT"))
                session.commit()

            # Add user_id column to job table if it doesn't exist
            try:
                session.execute(text("SELECT user_id FROM job LIMIT 1"))
            except Exception:
                logger.info("Migrating job table: adding user_id column...")
                session.execute(text("ALTER TABLE job ADD COLUMN user_id INTEGER"))
                session.commit()
                session.execute(text("UPDATE job SET user_id = 1 WHERE user_id IS NULL"))
                session.commit()

            # Migrate job index to be composite (user_id, job_url) instead of global unique job_url
            try:
                session.execute(text("DROP INDEX IF EXISTS ix_job_job_url"))
                session.commit()
                session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_job_user_job_url ON job (user_id, job_url)"))
                session.commit()
                logger.info("Successfully migrated job table unique constraints to composite (user_id, job_url).")
            except Exception as index_err:
                logger.warning(f"Could not migrate composite unique constraints: {index_err}")

            # Add user_id column to application table if it doesn't exist
            try:
                session.execute(text("SELECT user_id FROM application LIMIT 1"))
            except Exception:
                logger.info("Migrating application table: adding user_id column...")
                session.execute(text("ALTER TABLE application ADD COLUMN user_id INTEGER"))
                session.commit()
                session.execute(text("UPDATE application SET user_id = 1 WHERE user_id IS NULL"))
                session.commit()
                
            # 3. Drop columns screenshot_path and screenshot_binary if they exist
            for col in ["screenshot_path", "screenshot_binary"]:
                try:
                    session.execute(text(f"ALTER TABLE application DROP COLUMN {col}"))
                    session.commit()
                    logger.info(f"Dropped column {col} from application table.")
                except Exception:
                    pass
                    
            # Add ignored_companies column to automationsettings table if it doesn't exist
            try:
                session.execute(text("SELECT ignored_companies FROM automationsettings LIMIT 1"))
            except Exception:
                logger.info("Migrating automationsettings table: adding ignored_companies column...")
                session.execute(text("ALTER TABLE automationsettings ADD COLUMN ignored_companies TEXT"))
                session.commit()

            # Add openai_api_key column to automationsettings table if it doesn't exist
            try:
                session.execute(text("SELECT openai_api_key FROM automationsettings LIMIT 1"))
            except Exception:
                logger.info("Migrating automationsettings table: adding openai_api_key column...")
                session.execute(text("ALTER TABLE automationsettings ADD COLUMN openai_api_key TEXT"))
                session.commit()

            # Add proxy_url column to automationsettings table if it doesn't exist
            try:
                session.execute(text("SELECT proxy_url FROM automationsettings LIMIT 1"))
            except Exception:
                logger.info("Migrating automationsettings table: adding proxy_url column...")
                session.execute(text("ALTER TABLE automationsettings ADD COLUMN proxy_url TEXT DEFAULT ''"))
                session.commit()

            # Add max_applies_per_day column to automationsettings table if it doesn't exist
            try:
                session.execute(text("SELECT max_applies_per_day FROM automationsettings LIMIT 1"))
            except Exception:
                logger.info("Migrating automationsettings table: adding max_applies_per_day column...")
                session.execute(text("ALTER TABLE automationsettings ADD COLUMN max_applies_per_day INTEGER DEFAULT 25"))
                session.commit()

            # Add date_of_publish column to job table if it doesn't exist
            try:
                session.execute(text("SELECT date_of_publish FROM job LIMIT 1"))
            except Exception:
                logger.info("Migrating job table: adding date_of_publish column...")
                session.execute(text("ALTER TABLE job ADD COLUMN date_of_publish TEXT"))
                session.commit()

            # Add date_of_applied column to job table if it doesn't exist
            try:
                session.execute(text("SELECT date_of_applied FROM job LIMIT 1"))
            except Exception:
                logger.info("Migrating job table: adding date_of_applied column...")
                session.execute(text("ALTER TABLE job ADD COLUMN date_of_applied TEXT"))
                session.commit()

            # Add dob column to resumeprofile table if it doesn't exist
            try:
                session.execute(text("SELECT dob FROM resumeprofile LIMIT 1"))
            except Exception:
                logger.info("Migrating resumeprofile table: adding dob column...")
                session.execute(text("ALTER TABLE resumeprofile ADD COLUMN dob TEXT"))
                session.commit()

            # Add gender column to resumeprofile table if it doesn't exist
            try:
                session.execute(text("SELECT gender FROM resumeprofile LIMIT 1"))
            except Exception:
                logger.info("Migrating resumeprofile table: adding gender column...")
                session.execute(text("ALTER TABLE resumeprofile ADD COLUMN gender TEXT"))
                session.commit()

            # Add notes column to resumeprofile table if it doesn't exist
            try:
                session.execute(text("SELECT notes FROM resumeprofile LIMIT 1"))
            except Exception:
                logger.info("Migrating resumeprofile table: adding notes column...")
                session.execute(text("ALTER TABLE resumeprofile ADD COLUMN notes TEXT"))
                session.commit()

            # Add certifications column to resumeprofile table if it doesn't exist
            try:
                session.execute(text("SELECT certifications FROM resumeprofile LIMIT 1"))
            except Exception:
                logger.info("Migrating resumeprofile table: adding certifications column...")
                session.execute(text("ALTER TABLE resumeprofile ADD COLUMN certifications TEXT"))
                session.commit()

            # Add social link columns to resumeprofile table if they don't exist
            for col in ["linkedin_url", "github_url", "portfolio_url"]:
                try:
                    session.execute(text(f"SELECT {col} FROM resumeprofile LIMIT 1"))
                except Exception:
                    logger.info(f"Migrating resumeprofile table: adding {col} column...")
                    session.execute(text(f"ALTER TABLE resumeprofile ADD COLUMN {col} TEXT"))
                    session.commit()
                session.commit()

            # Add languages column to resumeprofile table if it doesn't exist
            try:
                session.execute(text("SELECT languages FROM resumeprofile LIMIT 1"))
            except Exception:
                logger.info("Migrating resumeprofile table: adding languages column...")
                session.execute(text("ALTER TABLE resumeprofile ADD COLUMN languages TEXT"))
                session.commit()

            # Add client_name column to workexperience table if it doesn't exist
            try:
                session.execute(text("SELECT client_name FROM workexperience LIMIT 1"))
            except Exception:
                logger.info("Migrating workexperience table: adding client_name column...")
                session.execute(text("ALTER TABLE workexperience ADD COLUMN client_name TEXT"))
                session.commit()

            # Add domain_name column to workexperience table if it doesn't exist
            try:
                session.execute(text("SELECT domain_name FROM workexperience LIMIT 1"))
            except Exception:
                logger.info("Migrating workexperience table: adding domain_name column...")
                session.execute(text("ALTER TABLE workexperience ADD COLUMN domain_name TEXT"))
                session.commit()

            # Add prompt_tokens, completion_tokens, and status columns to aiusagelog table if they don't exist
            for col, col_type in [
                ("prompt_tokens", "INTEGER DEFAULT 0"),
                ("completion_tokens", "INTEGER DEFAULT 0"),
                ("status", "TEXT DEFAULT 'success'")
            ]:
                try:
                    session.execute(text(f"SELECT {col} FROM aiusagelog LIMIT 1"))
                except Exception:
                    logger.info(f"Migrating aiusagelog table: adding {col} column...")
                    session.execute(text(f"ALTER TABLE aiusagelog ADD COLUMN {col} {col_type}"))
                    session.commit()

            # 4. Add expires_at column to aicache table for TTL support
            try:
                session.execute(text("SELECT expires_at FROM aicache LIMIT 1"))
            except Exception:
                logger.info("Migrating aicache table: adding expires_at TTL column...")
                session.execute(text("ALTER TABLE aicache ADD COLUMN expires_at TEXT"))
                session.commit()

            # NOTE: VACUUM has been moved out of startup — it is expensive on large databases.
            # Call prune_expired_cache() from the scheduler or admin panel instead.

    except Exception as migration_err:
        logger.warning(f"Error executing schema migrations: {migration_err}")

    # Auto-migration: Update deprecated gemini-1.5-flash models to gemini-3.5-flash
    try:
        with Session(engine) as session:
            settings_list = session.exec(select(AutomationSettings).where(AutomationSettings.ai_model == "gemini-1.5-flash")).all()
            if settings_list:
                logger.info(f"Migrating {len(settings_list)} records from deprecated 'gemini-1.5-flash' to 'gemini-3.5-flash'...")
                for s in settings_list:
                    s.ai_model = "gemini-3.5-flash"
                    session.add(s)
                session.commit()
    except Exception as e:
        logger.warning(f"Error during gemini-1.5-flash model auto-migration: {e}")

    # Prune expired AI cache entries (cheap, safe to run on every startup)
    prune_expired_cache()

    # -------------------------------------------------------------------------
    # DEMO MODE SEEDING: Only runs when DEMO_MODE=true env var is set.
    # NEVER execute in production — these accounts have known weak credentials.
    # -------------------------------------------------------------------------
    if os.getenv("DEMO_MODE", "").lower() == "true":
        logger.warning("[DEMO MODE] Seeding default demo users. NEVER enable DEMO_MODE in production.")
        try:
            from datetime import timedelta, datetime
            with Session(engine) as session:
                # 1. Demo Users
                test_usr = session.exec(select(User).where(User.username == "test")).first()
                if not test_usr:
                    test_usr = User(username="test", password=hash_password("test"), role="User", plan="Free", status="Active", country="IN")
                    session.add(test_usr)
                    session.commit()

                admin_usr = session.exec(select(User).where(User.username == "admin")).first()
                if not admin_usr:
                    admin_usr = User(username="admin", password=hash_password("admin"), role="Admin", plan="Professional", status="Active", country="US")
                    session.add(admin_usr)
                    session.commit()

                super_usr = session.exec(select(User).where(User.username == "superadmin")).first()
                if not super_usr:
                    super_usr = User(username="superadmin", password=hash_password("superadmin"), role="Super Admin", plan="Enterprise", status="Active", country="US")
                    session.add(super_usr)
                    session.commit()

                # Seed mock users to populate analytics tables
                mock_usernames = ["johndoe", "janedoe", "qa_expert", "dev_ops", "hiring_manager"]
                mock_plans = ["Starter", "Professional", "Enterprise", "Starter", "Free"]
                mock_countries = ["US", "GB", "IN", "DE", "CA"]
                for i, name in enumerate(mock_usernames):
                    existing = session.exec(select(User).where(User.username == name)).first()
                    if not existing:
                        new_u = User(
                            username=name,
                            password=hash_password("password"),
                            role="User",
                            plan=mock_plans[i],
                            status="Active" if i != 3 else "Suspended",
                            country=mock_countries[i],
                            signup_date=datetime.utcnow() - timedelta(days=i * 5 + 1)
                        )
                        session.add(new_u)
                session.commit()

                # 2. Seeding AI usage logs
                all_users = session.exec(select(User)).all()
                ai_logs_count = session.exec(select(AIUsageLog)).all()
                if len(ai_logs_count) == 0:
                    logger.info("Seeding mock AI usage logs...")
                    features = ["resume_forge", "ats_checker", "cover_letter", "interview_prep", "job_match"]
                    providers = ["gemini", "openai", "claude", "deepseek"]
                    models = {
                        "gemini": "gemini-3.5-flash",
                        "openai": "gpt-4o",
                        "claude": "claude-3-sonnet",
                        "deepseek": "deepseek-coder"
                    }
                    for u in all_users:
                        for i in range(15):
                            provider = providers[i % len(providers)]
                            feat = features[i % len(features)]
                            cost = 0.0015 if provider == "openai" else 0.0003
                            input_toks = 1200 + i * 100
                            output_toks = 800 - i * 20
                            log = AIUsageLog(
                                user_id=u.id,
                                provider=provider,
                                model=models[provider],
                                feature_name=feat,
                                tokens_used=input_toks + output_toks,
                                cost_usd=cost,
                                latency_ms=300 + i * 85,
                                timestamp=datetime.utcnow() - timedelta(days=i % 4, hours=i)
                            )
                            session.add(log)
                    session.commit()

                # 3. Seeding Revenue and Subscriptions
                revenue_count = session.exec(select(Revenue)).all()
                if len(revenue_count) == 0:
                    logger.info("Seeding mock subscriptions & revenue transaction logs...")
                    plan_prices = {"Starter": 19.0, "Professional": 49.0, "Enterprise": 199.0}
                    for u in all_users:
                        if u.plan != "Free":
                            price = plan_prices.get(u.plan, 0.0)
                            sub = Subscription(
                                user_id=u.id,
                                plan_name=u.plan,
                                status="active",
                                expiry_date=datetime.utcnow() + timedelta(days=25),
                                price_paid=price,
                                billing_cycle="monthly"
                            )
                            session.add(sub)
                            rev = Revenue(
                                user_id=u.id,
                                amount=price,
                                transaction_type="payment",
                                plan_name=u.plan,
                                country=u.country,
                                timestamp=datetime.utcnow() - timedelta(days=5)
                            )
                            session.add(rev)
                            pay = PaymentHistory(
                                user_id=u.id,
                                amount=price,
                                status="succeeded",
                                transaction_id=f"tx_{u.id}_{int(datetime.utcnow().timestamp())}"
                            )
                            session.add(pay)
                    session.commit()

                # 4. Quest Scheduler history seeding
                quest_count = session.exec(select(QuestExecutionHistory)).all()
                if len(quest_count) == 0:
                    logger.info("Seeding mock scheduler execution records...")
                    for u in all_users:
                        for i in range(5):
                            duration_sec = 240
                            h, m, s = duration_sec // 3600, (duration_sec % 3600) // 60, duration_sec % 60
                            duration_str = f"{h:02d}:{m:02d}:{s:02d}"
                            qe = QuestExecutionHistory(
                                user_id=u.id,
                                trigger_type="Scheduled" if i % 2 == 0 else "Manual",
                                status="Completed" if i != 4 else "Failed",
                                jobs_found=15 + i * 2,
                                jobs_matched=10 + i,
                                jobs_applied=3 + i,
                                errors="Worker timeout during search path interaction" if i == 4 else None,
                                started_at=datetime.utcnow() - timedelta(days=i + 1, hours=i),
                                completed_at=datetime.utcnow() - timedelta(days=i + 1, hours=i) + timedelta(minutes=4),
                                duration=duration_str
                            )
                            session.add(qe)
                    session.commit()

                # 5. Seeding system health
                sys_health_count = session.exec(select(SystemHealth)).all()
                if len(sys_health_count) == 0:
                    logger.info("Seeding mock system health records...")
                    for i in range(10):
                        sh = SystemHealth(
                            api_status="Healthy",
                            database_status="Healthy",
                            redis_status="Healthy" if i != 9 else "Warning",
                            queue_status="Healthy",
                            disk_usage_percent=34.5 + i * 0.2,
                            cpu_usage_percent=12.4 + (i * 3.5) % 15.0,
                            memory_usage_percent=42.1 + i * 0.5,
                            browser_workers_count=4,
                            timestamp=datetime.utcnow() - timedelta(hours=i * 2)
                        )
                        session.add(sh)
                    session.commit()

                # 6. Seeding portal health
                portal_health_count = session.exec(select(PortalHealth)).all()
                if len(portal_health_count) == 0:
                    logger.info("Seeding mock portal health records...")
                    portals = ["naukri", "linkedin", "indeed", "foundit"]
                    for p in portals:
                        ph = PortalHealth(
                            portal_name=p,
                            status="Healthy" if p != "linkedin" else "Warning",
                            sync_success_rate=98.5 if p != "linkedin" else 84.0,
                            avg_login_time_ms=12500,
                            avg_apply_time_ms=8900
                        )
                        session.add(ph)
                    session.commit()

                # 7. Seeding Feature Flags
                flags_to_seed = ["maintenance_mode", "announcements", "email_notifications", "subscription_limits", "run_headless"]
                for flag in flags_to_seed:
                    existing = session.exec(select(FeatureFlag).where(FeatureFlag.flag_name == flag)).first()
                    if not existing:
                        session.add(FeatureFlag(flag_name=flag, description=f"Toggle global {flag} flag", is_enabled=False if flag == "maintenance_mode" else True))
                session.commit()

                # 8. Seeding Platform Settings
                settings_to_seed = [
                    ("ai_provider_priority", '["gemini", "openai", "claude", "deepseek"]', False),
                    ("subscription_plans", '{"Starter": {"price": 19, "limits": {"resumes": 5, "ai_requests": 100, "jobs": 50}}, "Professional": {"price": 49, "limits": {"resumes": 20, "ai_requests": 500, "jobs": 300}}, "Enterprise": {"price": 199, "limits": {"resumes": 100, "ai_requests": 2000, "jobs": 1500}}}', False),
                    ("maintenance_message", '"QuestForge is temporarily undergoing scheduled core upgrade sequence. Please check back in a few minutes."', False),
                    ("rotating_proxies", '""', False)
                ]
                for key, val, enc in settings_to_seed:
                    existing = session.exec(select(PlatformSettings).where(PlatformSettings.key == key)).first()
                    if not existing:
                        session.add(PlatformSettings(key=key, value=val, is_encrypted=enc))
                session.commit()

                # 9. Seeding Audit Logs
                audit_count = session.exec(select(AuditLog)).all()
                if len(audit_count) == 0:
                    logger.info("Seeding mock audit log records...")
                    actions = [
                        ("User Login", "User test successfully logged in.", test_usr.id if test_usr else 1),
                        ("Admin Login", "Administrator admin successfully logged in.", admin_usr.id if admin_usr else 1),
                        ("Resume Generated", "PDF Resume compiled successfully from template Professional.", test_usr.id if test_usr else 1),
                    ]
                    for action, details, uid in actions:
                        session.add(AuditLog(user_id=uid, action=action, details=details, ip_address="127.0.0.1"))
                    session.commit()
        except Exception as e:
            logger.warning(f"Error seeding demo database: {e}")

class JobRepository:
    @staticmethod
    def add_job(job: Job) -> bool:
        """Adds a job. Returns True if successfully added, False if duplicate."""
        if job.user_id is None:
            job.user_id = 1
        with Session(engine) as session:
            # Duplicate check
            statement = select(Job).where(Job.job_url == job.job_url).where(Job.user_id == job.user_id)
            existing = session.exec(statement).first()
            if existing:
                return False
            session.add(job)
            session.commit()
            return True

    @staticmethod
    def get_job_by_url(url: str, user_id: int = 1) -> Optional[Job]:
        with Session(engine) as session:
            statement = select(Job).where(Job.job_url == url).where(Job.user_id == user_id)
            job = session.exec(statement).first()
            if job:
                return Job(**job.model_dump())
            return None

    @staticmethod
    def get_all_jobs(user_id: int = 1) -> List[Job]:
        with Session(engine) as session:
            statement = select(Job).where(Job.user_id == user_id).order_by(Job.scraped_at.desc())
            jobs = session.exec(statement).all()
            return [Job(**j.model_dump()) for j in jobs]

    @staticmethod
    def update_job_status(job_id: int, status: str, match_score: Optional[float] = None):
        with Session(engine) as session:
            job = session.get(Job, job_id)
            if job:
                job.status = status
                if match_score is not None:
                    job.match_score = match_score
                if status == "applied":
                    job.date_of_applied = datetime.now().strftime("%Y-%m-%d")
                session.add(job)
                session.commit()
                session.refresh(job)

    @staticmethod
    def save_application(app: Application):
        if app.user_id is None:
            app.user_id = 1
        with Session(engine) as session:
            with session.no_autoflush:
                # Check if application already exists for this job and user
                statement = select(Application).where(Application.job_id == app.job_id).where(Application.user_id == app.user_id)
                existing = session.exec(statement).first()
            if existing:
                existing.status = app.status
                existing.applied_at = app.applied_at
                existing.company_name = app.company_name or existing.company_name
                existing.cover_letter = app.cover_letter
                existing.answers = app.answers
                existing.error_message = app.error_message
                session.add(existing)
            else:
                session.add(app)
                
            # Keep job status and date_of_applied updated
            if app.status == "applied":
                job = session.get(Job, app.job_id)
                if job:
                    job.date_of_applied = app.applied_at.strftime("%Y-%m-%d") if app.applied_at else datetime.now().strftime("%Y-%m-%d")
                    job.status = "applied"
                    session.add(job)
            session.commit()

    @staticmethod
    def get_applications(user_id: int = 1) -> List[Application]:
        with Session(engine) as session:
            statement = select(Application).where(Application.user_id == user_id).order_by(Application.applied_at.desc())
            return session.exec(statement).all()

    @staticmethod
    def is_already_applied(url: str, user_id: int = 1) -> bool:
        """Check if job has already been successfully applied or currently in database."""
        with Session(engine) as session:
            statement = select(Job).where(Job.job_url == url).where(Job.user_id == user_id)
            job = session.exec(statement).first()
            if not job:
                return False
            
            if job.status == "applied":
                return True
                
            statement_app = select(Application).where(Application.job_id == job.id).where(Application.user_id == user_id)
            app = session.exec(statement_app).first()
            return app is not None and job.status == "applied"

    @staticmethod
    def get_daily_applied_count(user_id: int) -> int:
        """Count the number of successfully applied jobs today for a given user."""
        from sqlalchemy import func
        today_str = datetime.now().strftime("%Y-%m-%d")
        with Session(engine) as session:
            statement = select(func.count(Job.id)).where(Job.user_id == user_id).where(Job.status == "applied").where(Job.date_of_applied == today_str)
            return session.exec(statement).one()

    @staticmethod
    def get_stats(user_id: int = 1) -> dict:
        with Session(engine) as session:
            total_scraped = session.query(Job).filter(Job.user_id == user_id).count()
            matched = session.query(Job).filter(Job.user_id == user_id).filter(Job.match_score >= 80).count()
            applied = session.query(Job).filter(Job.user_id == user_id).filter(Job.status == "applied").count()
            failed = session.query(Job).filter(Job.user_id == user_id).filter(Job.status == "failed").count()
            pending = session.query(Job).filter(Job.user_id == user_id).filter(Job.status == "new").count()
            
            return {
                "scraped": total_scraped,
                "matched": matched,
                "applied": applied,
                "failed": failed,
                "pending": pending
            }

    @staticmethod
    def sync_json_files(user_id: int = 1):
        """Sync applications and failed jobs to data/{user_id}/applied_jobs.json and data/{user_id}/failed_jobs.json."""
        with Session(engine) as session:
            # Query applied jobs
            statement_applied = select(Job).where(Job.user_id == user_id).where(Job.status == "applied")
            applied_jobs = session.exec(statement_applied).all()
            
            # Query failed jobs
            statement_failed = select(Job).where(Job.user_id == user_id).where(Job.status == "failed")
            failed_jobs = session.exec(statement_failed).all()
            
            applied_list = [j.model_dump(mode="json") for j in applied_jobs]
            failed_list = [j.model_dump(mode="json") for j in failed_jobs]
            
            user_data_dir = DATA_DIR / str(user_id)
            user_data_dir.mkdir(parents=True, exist_ok=True)
            
            with open(user_data_dir / "applied_jobs.json", "w", encoding="utf-8") as f:
                json.dump(applied_list, f, indent=2)
                
            with open(user_data_dir / "failed_jobs.json", "w", encoding="utf-8") as f:
                json.dump(failed_list, f, indent=2)
                
            logger.info("JSON application files synchronized successfully.")

    @staticmethod
    def clear_all_jobs(user_id: int):
        """Delete all job, application, manual application, and QA cache entries for a given user from the DB and reset JSON files."""
        from sqlmodel import delete
        with Session(engine) as session:
            session.execute(delete(Application).where(Application.user_id == user_id))
            session.execute(delete(Job).where(Job.user_id == user_id))
            try:
                session.execute(delete(ManualApplication).where(ManualApplication.user_id == user_id))
            except Exception:
                pass
            try:
                session.execute(delete(UserQACache).where(UserQACache.user_id == user_id))
            except Exception:
                pass
            session.commit()

        # Reset user JSON files if present
        try:
            user_data_dir = DATA_DIR / str(user_id)
            if user_data_dir.exists():
                for json_name in ["applied_jobs.json", "failed_jobs.json"]:
                    p = user_data_dir / json_name
                    if p.exists():
                        with open(p, "w", encoding="utf-8") as f:
                            json.dump([], f)
            if user_id == 1:
                for json_name in ["applied_jobs.json", "failed_jobs.json"]:
                    p = DATA_DIR / json_name
                    if p.exists():
                        with open(p, "w", encoding="utf-8") as f:
                            json.dump([], f)
        except Exception as e:
            logger.warning(f"Error resetting JSON files during clear_all_jobs: {e}")

    @staticmethod
    def save_manual_application(user_id: int, job_title: str, company: str, match_score: float, job_url: str, note: Optional[str] = None):
        with Session(engine) as session:
            manual_app = ManualApplication(
                user_id=user_id,
                job_title=job_title,
                company=company,
                match_score=match_score,
                job_url=job_url,
                note=note
            )
            session.add(manual_app)
            session.commit()

    @staticmethod
    def delete_user_data(user_id: int):
        """Cleanly delete all user-related data across all tables to ensure referential integrity."""
        from sqlmodel import delete
        with Session(engine) as session:
            from utils.database import (
                Application, WorkExperience, UserResume, ResumeProfile,
                AutomationSettings, QuestScheduler, QuestExecutionHistory,
                Job, ResumeVersion, CoverLetterRecord, ATSAnalysisRecord,
                InterviewQuestionsRecord, AIUsageLog, ApplicationPackage,
                PaymentHistory, Subscription, DomainExperience, LanguageSkill,
                TechnicalSkillCategory, CertificationDetail, EducationDetail,
                ManualApplication, UserQACache, AuditLog, User
            )
            
            models_to_delete = [
                Application, WorkExperience, UserResume, ResumeProfile,
                AutomationSettings, QuestScheduler, QuestExecutionHistory,
                Job, ResumeVersion, CoverLetterRecord, ATSAnalysisRecord,
                InterviewQuestionsRecord, AIUsageLog, ApplicationPackage,
                PaymentHistory, Subscription, DomainExperience, LanguageSkill,
                TechnicalSkillCategory, CertificationDetail, EducationDetail,
                ManualApplication, UserQACache
            ]
            
            for model in models_to_delete:
                try:
                    session.execute(delete(model).where(model.user_id == user_id))
                except Exception as e:
                    logger.warning(f"Error bulk deleting from {model.__name__}: {e}")
            
            try:
                session.execute(delete(AuditLog).where(AuditLog.user_id == user_id))
            except Exception as e:
                logger.warning(f"Error deleting AuditLog for User {user_id}: {e}")
                
            try:
                session.execute(delete(User).where(User.id == user_id))
            except Exception as e:
                logger.warning(f"Error deleting User {user_id}: {e}")
                
            session.commit()

RESUME_FILE = ROOT / "config" / "resume.json"
SETTINGS_FILE = ROOT / "config" / "settings.json"

def get_user_profile(user_id: int) -> dict:
    with Session(engine) as session:
        profile = session.exec(select(ResumeProfile).where(ResumeProfile.user_id == user_id)).first()
        if not profile:
            profile_data = {}
            
            personal = profile_data.get("personal", {})
            experience = profile_data.get("experience", {})
            skills_list = profile_data.get("skills", [])
            job_pref = profile_data.get("job_preferences", {})
            
            profile = ResumeProfile(
                user_id=user_id,
                first_name=personal.get("first_name", ""),
                last_name=personal.get("last_name", ""),
                email=personal.get("email", ""),
                mobile=personal.get("mobile", ""),
                current_location=personal.get("current_location", ""),
                personal_summary=personal.get("personal_summary", ""),
                dob=personal.get("dob", ""),
                gender=personal.get("gender", ""),
                years_of_experience=float(experience.get("years", 0.0)),
                notice_period_days=int(experience.get("notice_period_days", 30)),
                current_ctc_lpa=float(experience.get("current_ctc_lpa", 0.0)),
                expected_ctc_lpa=float(experience.get("expected_ctc_lpa", 0.0)),
                current_company=experience.get("current_company", ""),
                skills=", ".join(skills_list),
                preferred_roles=", ".join(job_pref.get("roles", [])),
                preferred_locations=", ".join(job_pref.get("locations", []))
            )
            session.add(profile)
            session.commit()
            session.refresh(profile)
            
        experiences = session.exec(select(WorkExperience).where(WorkExperience.user_id == user_id)).all()
        
        return {
            "personal": {
                "first_name": profile.first_name,
                "last_name": profile.last_name or "",
                "email": profile.email,
                "mobile": profile.mobile,
                "current_location": profile.current_location,
                "personal_summary": re.sub(r'</?[^>]+>', '', profile.personal_summary or ""),
                "dob": profile.dob or "",
                "gender": profile.gender or ""
            },
            "experience": {
                "years": profile.years_of_experience,
                "notice_period_days": profile.notice_period_days,
                "current_ctc_lpa": profile.current_ctc_lpa,
                "expected_ctc_lpa": profile.expected_ctc_lpa,
                "current_company": profile.current_company or ""
            },
            "skills": [s.strip() for s in profile.skills.split(",") if s.strip()] if profile.skills else [],
            "job_preferences": {
                "roles": [r.strip() for r in profile.preferred_roles.split(",") if r.strip()] if profile.preferred_roles else [],
                "locations": [l.strip() for l in profile.preferred_locations.split(",") if l.strip()] if profile.preferred_locations else [],
                "minimum_salary_lpa": int(profile.expected_ctc_lpa),
                "experience_filter": profile.years_of_experience,
                "work_modes": ["Remote", "Hybrid", "Work From Office"],
                "freshness_days": 3,
                "max_pages": 5
            },
            "work_experiences": [
                {
                    "is_current": exp.is_current,
                    "employment_type": exp.employment_type,
                    "company_name": exp.company_name,
                    "job_title": exp.job_title,
                    "join_date": exp.join_date,
                    "end_date": exp.end_date,
                    "salary": exp.salary,
                    "skills_used": exp.skills_used,
                    "project_details": exp.project_details,
                    "notice_period": exp.notice_period
                }
                for exp in experiences
            ]
        }

def save_user_profile(user_id: int, profile_dict: dict):
    personal = profile_dict.get("personal", {})
    experience = profile_dict.get("experience", {})
    skills = profile_dict.get("skills", [])
    job_pref = profile_dict.get("job_preferences", {})
    work_exps = profile_dict.get("work_experiences", [])
    domains_list = profile_dict.get("domains", [])
    
    with Session(engine) as session:
        profile = session.exec(select(ResumeProfile).where(ResumeProfile.user_id == user_id)).first()
        if not profile:
            profile = ResumeProfile(user_id=user_id, first_name="")
            
        profile.first_name = personal.get("first_name", "")
        profile.last_name = personal.get("last_name", "")
        profile.email = personal.get("email", "")
        profile.mobile = personal.get("mobile", "")
        profile.current_location = personal.get("current_location", "")
        profile.personal_summary = personal.get("personal_summary", "")
        profile.dob = personal.get("dob", "")
        profile.gender = personal.get("gender", "")
        
        profile.years_of_experience = float(experience.get("years", 0.0))
        profile.notice_period_days = int(experience.get("notice_period_days", 30))
        profile.current_ctc_lpa = float(experience.get("current_ctc_lpa", 0.0))
        profile.expected_ctc_lpa = float(experience.get("expected_ctc_lpa", 0.0))
        profile.current_company = experience.get("current_company", "")
        
        profile.skills = ", ".join(skills)
        profile.preferred_roles = ", ".join(job_pref.get("roles", []))
        profile.preferred_locations = ", ".join(job_pref.get("locations", []))
        
        session.add(profile)
        session.commit()
        
        # Clear out existing work experiences and update
        old_exps = session.exec(select(WorkExperience).where(WorkExperience.user_id == user_id)).all()
        for exp in old_exps:
            session.delete(exp)
            
        for we in work_exps:
            new_exp = WorkExperience(
                user_id=user_id,
                is_current=bool(we.get("is_current", False)),
                employment_type=we.get("employment_type", "Full-time"),
                company_name=we.get("company_name", ""),
                job_title=we.get("job_title", ""),
                join_date=we.get("join_date", ""),
                end_date=we.get("end_date", ""),
                salary=we.get("salary", ""),
                skills_used=we.get("skills_used", ""),
                project_details=we.get("project_details", ""),
                notice_period=we.get("notice_period", "")
            )
            session.add(new_exp)
            
        # Clear out existing domains and update
        old_doms = session.exec(select(DomainExperience).where(DomainExperience.user_id == user_id)).all()
        for dom in old_doms:
            session.delete(dom)
            
        for dom in domains_list:
            new_dom = DomainExperience(
                user_id=user_id,
                domain_name=dom.get("domain_name", ""),
                years_of_experience=float(dom.get("years_of_experience", 0.0))
            )
            session.add(new_dom)
            
        session.commit()

def get_user_settings(user_id: int) -> dict:
    with Session(engine) as session:
        settings = session.exec(select(AutomationSettings).where(AutomationSettings.user_id == user_id)).first()
        if not settings:
            # Fallback pre-population from settings.json
            settings_data = {}
            if SETTINGS_FILE.exists():
                try:
                    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                        settings_data = json.load(f)
                except Exception as e:
                    logger.error(f"Error reading settings config: {e}")
                    
            settings = AutomationSettings(
                user_id=user_id,
                headless=settings_data.get("headless", False),
                timeout=settings_data.get("timeout", 30000),
                max_jobs_per_role=settings_data.get("max_jobs_per_role", 20),
                max_applies_per_day=settings_data.get("max_applies_per_day", 25),
                min_score_to_apply=settings_data.get("min_score_to_apply", 50),
                ai_matcher=settings_data.get("ai_matcher", False),
                ai_provider=settings_data.get("ai_provider", "gemini"),
                ai_model=settings_data.get("ai_model", "gemini-3.5-flash"),
                enable_easy_apply=settings_data.get("enable_easy_apply", True),
                enable_notifications=settings_data.get("enable_notifications", False),
                gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
                openai_api_key=os.getenv("OPENAI_API_KEY", ""),
                naukri_enable=True,
                naukri_username=os.getenv("NAUKRI_USERNAME", ""),
                naukri_password=os.getenv("NAUKRI_PASSWORD", ""),
                linkedin_enable=False,
                linkedin_username=os.getenv("LINKEDIN_USERNAME", ""),
                linkedin_password=os.getenv("LINKEDIN_PASSWORD", ""),
                indeed_enable=False,
                indeed_username=os.getenv("INDEED_USERNAME", ""),
                indeed_password=os.getenv("INDEED_PASSWORD", ""),
                ignored_companies=settings_data.get("ignored_companies", "")
            )
            session.add(settings)
            session.commit()
            session.refresh(settings)
        # Check for Super Admin global platform settings overrides
        p_timeout = session.exec(select(PlatformSettings).where(PlatformSettings.key == "timeout")).first()
        p_max_jobs = session.exec(select(PlatformSettings).where(PlatformSettings.key == "max_jobs_per_role")).first()
        
        timeout_val = settings.timeout
        if p_timeout and p_timeout.value and str(p_timeout.value).strip().isdigit():
            val = int(str(p_timeout.value).strip())
            if val > 0:
                timeout_val = val

        max_jobs_val = settings.max_jobs_per_role
        if p_max_jobs and p_max_jobs.value and str(p_max_jobs.value).strip().isdigit():
            val = int(str(p_max_jobs.value).strip())
            if val > 0:
                max_jobs_val = val

        from utils.security import SessionEncryptor
        return {
            "headless": is_global_headless_enabled(),
            "timeout": timeout_val,
            "max_jobs_per_role": max_jobs_val,
            "max_applies_per_day": settings.max_applies_per_day,
            "min_score_to_apply": settings.min_score_to_apply,
            "ai_matcher": settings.ai_matcher,
            "ai_provider": settings.ai_provider,
            "ai_model": settings.ai_model,
            "enable_easy_apply": settings.enable_easy_apply,
            "enable_notifications": settings.enable_notifications,
            "gemini_api_key": SessionEncryptor.decrypt_string(settings.gemini_api_key or ""),
            "openai_api_key": SessionEncryptor.decrypt_string(settings.openai_api_key or ""),
            "naukri_enable": settings.naukri_enable,
            "naukri_username": settings.naukri_username or "",
            "naukri_password": SessionEncryptor.decrypt_string(settings.naukri_password or ""),
            "linkedin_enable": settings.linkedin_enable,
            "linkedin_username": settings.linkedin_username or "",
            "linkedin_password": SessionEncryptor.decrypt_string(settings.linkedin_password or ""),
            "indeed_enable": settings.indeed_enable,
            "indeed_username": settings.indeed_username or "",
            "indeed_password": SessionEncryptor.decrypt_string(settings.indeed_password or ""),
            "ignored_companies": settings.ignored_companies or "",
            "proxy_url": settings.proxy_url or "",
            "user_id": user_id,
        }

def save_user_settings(user_id: int, settings_dict: dict):
    with Session(engine) as session:
        settings = session.exec(select(AutomationSettings).where(AutomationSettings.user_id == user_id)).first()
        if not settings:
            settings = AutomationSettings(user_id=user_id)
            
        settings.headless = settings_dict.get("headless", True)
        if "timeout" in settings_dict and settings_dict["timeout"] is not None and str(settings_dict["timeout"]).strip().isdigit():
            val = int(str(settings_dict["timeout"]).strip())
            if val > 0:
                settings.timeout = val
        if "max_jobs_per_role" in settings_dict and settings_dict["max_jobs_per_role"] is not None and str(settings_dict["max_jobs_per_role"]).strip().isdigit():
            val = int(str(settings_dict["max_jobs_per_role"]).strip())
            if val > 0:
                settings.max_jobs_per_role = val
        if "max_applies_per_day" in settings_dict and settings_dict["max_applies_per_day"] is not None and str(settings_dict["max_applies_per_day"]).strip().isdigit():
            val = int(str(settings_dict["max_applies_per_day"]).strip())
            if val > 0:
                settings.max_applies_per_day = val
        settings.min_score_to_apply = int(settings_dict.get("min_score_to_apply", 50))
        settings.ai_matcher = settings_dict.get("ai_matcher", True)
        settings.ai_provider = settings_dict.get("ai_provider", "gemini")
        settings.ai_model = settings_dict.get("ai_model", "gemini-3.5-flash")
        settings.enable_easy_apply = settings_dict.get("enable_easy_apply", True)
        settings.enable_notifications = settings_dict.get("enable_notifications", False)
        settings.ignored_companies = settings_dict.get("ignored_companies", "")
        settings.proxy_url = settings_dict.get("proxy_url", "")

        
        from utils.security import SessionEncryptor
        
        if "gemini_api_key" in settings_dict:
            val = settings_dict["gemini_api_key"]
            if val is not None:
                val_str = str(val).strip()
                if val_str and not (val_str.startswith("*") or val_str.startswith("•")):
                    settings.gemini_api_key = SessionEncryptor.encrypt_string(val_str)
                elif not val_str:
                    settings.gemini_api_key = ""
        if "openai_api_key" in settings_dict:
            val = settings_dict["openai_api_key"]
            if val is not None:
                val_str = str(val).strip()
                if val_str and not (val_str.startswith("*") or val_str.startswith("•")):
                    settings.openai_api_key = SessionEncryptor.encrypt_string(val_str)
                elif not val_str:
                    settings.openai_api_key = ""
        if "linkedin_enable" in settings_dict:
            settings.linkedin_enable = bool(settings_dict["linkedin_enable"])
        if "naukri_enable" in settings_dict:
            settings.naukri_enable = bool(settings_dict["naukri_enable"])
            
        session.add(settings)
        session.commit()


