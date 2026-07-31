import os
import pytest
from pathlib import Path
from sqlmodel import Session, SQLModel, create_engine, select
from utils.database import Job, Application, JobRepository, engine

@pytest.fixture(name="db_session", scope="module")
def session_fixture():
    # SQLite in-memory database for testing
    test_engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(test_engine)
    
    # Patch database engine temporarily for the repository
    import utils.database
    original_engine = utils.database.engine
    utils.database.engine = test_engine
    
    yield test_engine
    
    # Restore original engine
    utils.database.engine = original_engine

def test_add_job_and_duplicate_check(db_session):
    job = Job(
        title="QA Automation Engineer",
        company="GlobalTech Solutions",
        location="Bangalore",
        experience="4 Yrs",
        salary="12-15 Lacs PA",
        job_url="https://www.naukri.com/job-12345",
        posted_date="2 days ago",
        skills="Selenium, Python, Jenkins",
        description="Detailed job description here.",
        platform="naukri",
        status="new"
    )
    
    # Insert job
    success = JobRepository.add_job(job)
    assert success is True
    
    # Try inserting duplicate url
    duplicate_job = Job(
        title="Automation Engineer II",
        company="GlobalTech Solutions",
        location="Bangalore",
        experience="4 Yrs",
        salary="12-15 Lacs PA",
        job_url="https://www.naukri.com/job-12345",  # Duplicate URL
        posted_date="Just now",
        skills="Selenium, Python",
        description="Another description.",
        platform="naukri",
        status="new"
    )
    
    dup_success = JobRepository.add_job(duplicate_job)
    assert dup_success is False

    # Try inserting the same job URL for a different user
    diff_user_job = Job(
        user_id=2,  # Different user
        title="Automation Engineer II",
        company="GlobalTech Solutions",
        location="Bangalore",
        experience="4 Yrs",
        salary="12-15 Lacs PA",
        job_url="https://www.naukri.com/job-12345",  # Same URL
        posted_date="Just now",
        skills="Selenium, Python",
        description="Another description.",
        platform="naukri",
        status="new"
    )
    diff_success = JobRepository.add_job(diff_user_job)
    assert diff_success is True

def test_application_logging_and_status(db_session):
    # Fetch job from previous test
    job = JobRepository.get_job_by_url("https://www.naukri.com/job-12345")
    assert job is not None
    
    # Log Application
    app = Application(
        job_id=job.id,
        company_name=job.company,
        status="applied",
        cover_letter="Dear Hiring Manager...",
        answers="CTC: 15 LPA"
    )
    
    JobRepository.save_application(app)
    JobRepository.update_job_status(job.id, "applied", match_score=85.0)
    
    # Verify updates
    updated_job = JobRepository.get_job_by_url("https://www.naukri.com/job-12345")
    assert updated_job.status == "applied"
    assert updated_job.match_score == 85.0
    
    apps = JobRepository.get_applications()
    assert len(apps) == 1
    assert apps[0].status == "applied"
    assert apps[0].company_name == "GlobalTech Solutions"

def test_user_resume_crud(db_session):
    from utils.database import UserResume
    
    # Create test user resume record
    resume = UserResume(
        user_id=1,
        filename="John_Doe_Resume.pdf",
        file_data=b"%PDF-1.4 test resume data"
    )
    
    # Save to session
    with Session(db_session) as session:
        session.add(resume)
        session.commit()
        
    # Query back and verify
    with Session(db_session) as session:
        fetched = session.exec(select(UserResume).where(UserResume.user_id == 1)).first()
        assert fetched is not None
        assert fetched.filename == "John_Doe_Resume.pdf"
        assert fetched.file_data == b"%PDF-1.4 test resume data"
        assert fetched.uploaded_at is not None

def test_user_deletion_cascade(db_session):
    from utils.database import User, ResumeProfile, AutomationSettings, Job, Application, hash_password
    
    # 1. Create a dummy user
    dummy_user = User(username="delete_me", password=hash_password("dummy"))
    with Session(db_session) as session:
        session.add(dummy_user)
        session.commit()
        session.refresh(dummy_user)
        uid = dummy_user.id
        
        # 2. Add related records
        profile = ResumeProfile(
            user_id=uid,
            first_name="Delete",
            last_name="User",
            email="delete@example.com",
            mobile="1234567890",
            current_location="Chennai"
        )
        settings = AutomationSettings(
            user_id=uid,
            headless=True
        )
        job = Job(
            user_id=uid,
            title="Mock Job",
            company="Mock Company",
            location="Remote",
            experience="1 Yr",
            salary="5 LPA",
            job_url="https://www.naukri.com/delete-mock-1",
            posted_date="1 day ago",
            skills="Python",
            description="Delete testing description.",
            platform="naukri"
        )
        session.add(profile)
        session.add(settings)
        session.add(job)
        session.commit()
        
        session.refresh(job)
        app = Application(
            user_id=uid,
            job_id=job.id,
            company_name="Mock Company",
            status="applied"
        )
        session.add(app)
        session.commit()
        
    # 3. Simulate cascading deletion
    with Session(db_session) as session:
        user_to_delete = session.get(User, uid)
        assert user_to_delete is not None
        
        apps = session.exec(select(Application).where(Application.user_id == uid)).all()
        for a in apps:
            session.delete(a)
            
        jobs = session.exec(select(Job).where(Job.user_id == uid)).all()
        for j in jobs:
            session.delete(j)
            
        profiles = session.exec(select(ResumeProfile).where(ResumeProfile.user_id == uid)).all()
        for p in profiles:
            session.delete(p)
            
        settings_list = session.exec(select(AutomationSettings).where(AutomationSettings.user_id == uid)).all()
        for s in settings_list:
            session.delete(s)
            
        session.delete(user_to_delete)
        session.commit()
        
    # 4. Verify all records are gone
    with Session(db_session) as session:
        assert session.get(User, uid) is None
        assert session.exec(select(ResumeProfile).where(ResumeProfile.user_id == uid)).first() is None
        assert session.exec(select(AutomationSettings).where(AutomationSettings.user_id == uid)).first() is None
        assert session.exec(select(Job).where(Job.user_id == uid)).first() is None
        assert session.exec(select(Application).where(Application.user_id == uid)).first() is None

def test_user_settings_load_save(db_session):
    from utils.database import get_user_settings, save_user_settings
    
    # Save settings with ignored_companies
    test_settings = {
        "headless": True,
        "timeout": 20000,
        "max_jobs_per_role": 15,
        "min_score_to_apply": 60,
        "ai_matcher": True,
        "ai_provider": "gemini",
        "ai_model": "gemini-3.5-flash",
        "enable_easy_apply": True,
        "enable_notifications": False,
        "gemini_api_key": "test_key",
        "ignored_companies": "Google, Microsoft, Amazon"
    }
    
    save_user_settings(user_id=1, settings_dict=test_settings)
    
    # Load settings and verify
    loaded = get_user_settings(user_id=1)
    assert loaded["ignored_companies"] == "Google, Microsoft, Amazon"
    assert loaded["timeout"] == 20000
    assert loaded["max_jobs_per_role"] == 15

def test_get_global_rotating_proxies(db_session):
    from utils.database import get_global_rotating_proxies, PlatformSettings
    
    # 1. Test empty proxies database state
    with Session(db_session) as session:
        # Clear existing rotating_proxies if any
        existing = session.exec(select(PlatformSettings).where(PlatformSettings.key == "rotating_proxies")).first()
        if existing:
            session.delete(existing)
            session.commit()
            
    assert get_global_rotating_proxies() == []
    
    # 2. Seed a multi-line, comma-separated proxy configuration with comments
    test_value = (
        '# This is a comment\n'
        'http://user1:pass1@p1.com:8000,\n'
        'socks5://user2:pass2@p2.com:1080\n'
        '# Another comment\n'
        'http://user3:pass3@p3.com:8080\n'
    )
    with Session(db_session) as session:
        setting = PlatformSettings(key="rotating_proxies", value=test_value)
        session.add(setting)
        session.commit()
        
    proxies = get_global_rotating_proxies()
    assert len(proxies) == 3
    assert proxies[0] == "http://user1:pass1@p1.com:8000"
    assert proxies[1] == "socks5://user2:pass2@p2.com:1080"
    assert proxies[2] == "http://user3:pass3@p3.com:8080"
