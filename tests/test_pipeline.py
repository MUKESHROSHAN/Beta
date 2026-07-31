import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from run_pipeline import run_realtime_pipeline

@pytest.mark.asyncio
async def test_realtime_pipeline_orchestration(monkeypatch):
    # Clean up any residual QuestScheduler records from previous tests
    from utils.database import engine, QuestScheduler, User, AutomationSettings
    from sqlmodel import Session, select
    from utils.security import hash_password
    with Session(engine) as session:
        sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == 1)).first()
        if sched:
            session.delete(sched)
            session.commit()

        # Ensure database has a valid user with profile and credentials for the pipeline test
        test_user = session.exec(select(User).where(User.username == "test_pipeline_user")).first()
        if not test_user:
            test_user = User(
                username="test_pipeline_user",
                password=hash_password("Password123!"),
                role="User",
                plan="Starter",
                status="Active"
            )
            session.add(test_user)
            session.commit()
            session.refresh(test_user)
        
        # Ensure AutomationSettings with credentials exist
        settings = session.exec(select(AutomationSettings).where(AutomationSettings.user_id == test_user.id)).first()
        if not settings:
            settings = AutomationSettings(
                user_id=test_user.id,
                naukri_enable=True,
                naukri_username="test_user",
                naukri_password="password",
                linkedin_enable=False
            )
            session.add(settings)
            session.commit()
            
        test_user_id = test_user.id

    # Mock PlaywrightManager
    mock_pm = MagicMock()
    mock_pm.start = AsyncMock(return_value=mock_pm)
    mock_pm.close = AsyncMock()
    
    mock_page = MagicMock()
    mock_page.goto = AsyncMock()
    mock_page.wait_for_timeout = AsyncMock()
    
    mock_context = MagicMock()
    mock_context.new_page = AsyncMock(return_value=mock_page)
    mock_page.context = mock_context
    
    mock_locator = MagicMock()
    mock_locator.count = AsyncMock(return_value=0)
    mock_locator.first = MagicMock()
    mock_locator.first.is_visible = AsyncMock(return_value=False)
    mock_page.locator = MagicMock(return_value=mock_locator)
    
    mock_pm.page = mock_page
    
    # Mock LoginManager
    mock_login = AsyncMock(return_value=True)
    
    # Mock Scraper
    mock_scraper_inst = MagicMock()
    mock_scraper_inst.scrape_page_jobs = AsyncMock(return_value=[
        {
            "title": "QA Automation Engineer",
            "company": "Test Company",
            "location": "Chennai",
            "experience": "4 Yrs",
            "salary": "12-15 Lacs PA",
            "job_url": "https://www.naukri.com/job-mock-1",
            "posted_date": "1 day ago",
            "skills": "Playwright, Python",
            "platform": "naukri"
        }
    ])
    mock_scraper_inst.scrape_details = AsyncMock(return_value={
        "title": "QA Automation Engineer",
        "company": "Test Company",
        "location": "Chennai",
        "experience": "4 Yrs",
        "salary": "12-15 Lacs PA",
        "job_url": "https://www.naukri.com/job-mock-1",
        "posted_date": "1 day ago",
        "skills": "Playwright, Python",
        "platform": "naukri",
        "description": "Job details...",
        "recruiter": "Recruiter Name",
        "easy_apply_available": True
    })
    # Filter allows mock
    mock_scraper_inst.apply_search_sorting_and_filtering = AsyncMock()
    mock_scraper_inst.scrape_recommended_jobs = AsyncMock(return_value=[])
    mock_scraper_inst.matcher.filter_job.return_value = True
    mock_scraper_inst.matcher.calculate_local_score.return_value = 85.0
    
    # Mock AIScorer
    mock_scorer_inst = MagicMock()
    mock_scorer_inst.get_match_report = AsyncMock(return_value={"score": 85.0})
    
    # Mock EasyApplier
    mock_applier_inst = MagicMock()
    mock_applier_inst.apply = AsyncMock(return_value=True)
    
    # Mock Database
    mock_db_init = MagicMock()
    mock_is_applied = MagicMock(return_value=False)
    mock_add_job = MagicMock(return_value=True)
    
    mock_get_job_saved = MagicMock()
    mock_get_job_saved.title = "QA Automation Engineer"
    mock_get_job_saved.company = "Test Company"
    mock_get_job_saved.description = "Job details..."
    mock_get_job_saved.easy_apply_available = True
    mock_get_job_saved.id = 42
    mock_get_job_saved.job_url = "https://www.naukri.com/job-mock-1"
    
    # Patch all dependencies
    monkeypatch.setattr("run_pipeline.PlaywrightManager", lambda *args, **kwargs: mock_pm)
    monkeypatch.setattr("run_pipeline.LoginManager.ensure_login", mock_login)
    monkeypatch.setattr("run_pipeline.NaukriScraper", lambda *args, **kwargs: mock_scraper_inst)
    monkeypatch.setattr("run_pipeline.AIScorer", lambda *args, **kwargs: mock_scorer_inst)
    monkeypatch.setattr("run_pipeline.EasyApplier", lambda *args, **kwargs: mock_applier_inst)
    monkeypatch.setattr("run_pipeline.init_db", mock_db_init)
    
    monkeypatch.setattr("run_pipeline.JobRepository.is_already_applied", mock_is_applied)
    monkeypatch.setattr("run_pipeline.JobRepository.get_job_by_url", lambda url, *args, **kwargs: mock_get_job_saved if "mock-1" in url else None)
    monkeypatch.setattr("run_pipeline.JobRepository.add_job", mock_add_job)
    monkeypatch.setattr("run_pipeline.JobRepository.update_job_status", MagicMock())
    monkeypatch.setattr("run_pipeline.JobRepository.save_application", MagicMock())
    monkeypatch.setattr("run_pipeline.JobRepository.sync_json_files", MagicMock())
    monkeypatch.setattr("run_pipeline.JobRepository.get_stats", MagicMock(return_value={}))
    
    monkeypatch.setattr("run_pipeline.get_user_profile", lambda uid: {
        "platforms": {"naukri": True},
        "experience": {"years": 4},
        "job_preferences": {
            "roles": ["SDET"],
            "locations": ["Chennai"],
            "max_pages": 1,
            "freshness_days": 3,
            "work_modes": []
        }
    })
    monkeypatch.setattr("run_pipeline.get_user_settings", lambda uid: {
        "headless": True
    })

    # Override configs
    with patch("builtins.open", MagicMock()):
        with patch("json.load", return_value={
            "platforms": {"naukri": True},
            "experience": {"years": 4},
            "job_preferences": {
                "roles": ["SDET"],
                "locations": ["Chennai"],
                "max_pages": 1,
                "freshness_days": 3,
                "work_modes": []
            }
        }):
            await run_realtime_pipeline(user_id=test_user_id)
            
    # Verify mock invocations
    assert mock_pm.start.call_count == 1
    assert mock_login.call_count == 1
    assert mock_scraper_inst.scrape_page_jobs.call_count == 1
    assert mock_applier_inst.apply.call_count == 1
    assert mock_pm.close.call_count == 1
