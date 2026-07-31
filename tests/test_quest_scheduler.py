import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from utils.database import engine, init_db, QuestScheduler, QuestExecutionHistory, get_default_user_id
from scheduler.quest_scheduler_service import parse_time_str, calculate_next_run
from api.app import app, sign_user_id


@pytest.fixture(autouse=True)
def setup_database():
    init_db()


def test_parse_time_str():
    assert parse_time_str("20:30") == (20, 30)
    assert parse_time_str("08:30 PM") == (20, 30)
    assert parse_time_str("8:30 AM") == (8, 30)
    assert parse_time_str("12:00 AM") == (0, 0)
    assert parse_time_str("12:00 PM") == (12, 0)


def test_calculate_next_run():
    now = datetime(2026, 7, 27, 10, 0, 0) # 10:00 AM
    
    # Manual -> None
    assert calculate_next_run("manual", None, None, now=now) is None
    
    # Daily run at 20:30 -> Today at 20:30
    next_daily = calculate_next_run("daily", None, "20:30", now=now)
    assert next_daily == datetime(2026, 7, 27, 20, 30, 0)
    
    # Daily run at 09:00 -> Passed today, so Tomorrow at 09:00
    next_daily_passed = calculate_next_run("daily", None, "09:00", now=now)
    assert next_daily_passed == datetime(2026, 7, 28, 9, 0, 0)
    
    # Weekly run at 20:30 -> Next week at 20:30
    next_weekly = calculate_next_run("weekly", None, "09:00", now=now)
    assert next_weekly == datetime(2026, 8, 3, 9, 0, 0)
    
    # One time run
    next_onetime = calculate_next_run("one_time", "2026-08-15", "14:00", now=now)
    assert next_onetime == datetime(2026, 8, 15, 14, 0, 0)

    # Timezone-aware Daily Run (Asia/Kolkata timezone)
    # Current UTC time: 09:00 AM UTC (which is 02:30 PM IST)
    # Target time: 02:07 PM IST. Passed today, so tomorrow at 02:07 PM IST -> 08:37 AM UTC tomorrow
    now_utc = datetime(2026, 7, 27, 9, 0, 0)
    next_ist_passed = calculate_next_run("daily", None, "14:07", now=now_utc, timezone_str="Asia/Kolkata")
    assert next_ist_passed == datetime(2026, 7, 28, 8, 37, 0)

    # Current UTC time: 08:00 AM UTC (which is 01:30 PM IST)
    # Target time: 02:07 PM IST. Not passed yet, so today at 02:07 PM IST -> 08:37 AM UTC today
    now_utc_before = datetime(2026, 7, 27, 8, 0, 0)
    next_ist_upcoming = calculate_next_run("daily", None, "14:07", now=now_utc_before, timezone_str="Asia/Kolkata")
    assert next_ist_upcoming == datetime(2026, 7, 27, 8, 37, 0)


def test_scheduler_api_endpoints():
    client = TestClient(app)
    user_id = get_default_user_id()
    token = sign_user_id(user_id)
    headers = {"X-User-Id": token}
    
    # GET /api/scheduler/config
    res_get = client.get("/api/scheduler/config", headers=headers)
    assert res_get.status_code == 200
    config_data = res_get.json()
    assert "enabled" in config_data
    assert config_data["user_id"] == user_id
    
    # POST /api/scheduler/config
    save_payload = {
        "enabled": True,
        "schedule_type": "daily",
        "run_time": "21:00",
        "timezone": "Asia/Kolkata",
        "retry_enabled": True,
        "retry_count": 5,
        "retry_delay": 10
    }
    res_post = client.post("/api/scheduler/config", json=save_payload, headers=headers)
    assert res_post.status_code == 200
    updated_data = res_post.json()
    assert updated_data["enabled"] is True
    assert updated_data["schedule_type"] == "daily"
    assert updated_data["retry_count"] == 5
    assert updated_data["status"] == "Enabled"
    
    # POST /api/scheduler/toggle
    res_toggle = client.post("/api/scheduler/toggle", json={"enabled": False}, headers=headers)
    assert res_toggle.status_code == 200
    toggled_data = res_toggle.json()
    assert toggled_data["enabled"] is False
    assert toggled_data["status"] == "Manual Mode"
    
    # GET /api/scheduler/history
    res_hist = client.get("/api/scheduler/history", headers=headers)
    assert res_hist.status_code == 200
    assert isinstance(res_hist.json(), list)


def test_quest_execution_history_db():
    user_id = get_default_user_id()
    with Session(engine) as session:
        h = QuestExecutionHistory(
            user_id=user_id,
            trigger_type="Scheduled",
            duration="00:02:15",
            jobs_found=15,
            jobs_matched=8,
            jobs_applied=5,
            status="Completed"
        )
        session.add(h)
        session.commit()
        session.refresh(h)
        
        fetched = session.get(QuestExecutionHistory, h.id)
        assert fetched is not None
        assert fetched.trigger_type == "Scheduled"
        assert fetched.jobs_applied == 5
        assert fetched.status == "Completed"


def test_scheduler_execution_pipeline_mapping():
    user_id = get_default_user_id()
    with Session(engine) as session:
        sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()
        if not sched:
            sched = QuestScheduler(user_id=user_id)
        sched.enabled = True
        sched.run_headless = False
        sched.ai_matching = False
        sched.auto_apply = False
        sched.notifications = False
        sched.resume_sync = True
        session.add(sched)
        session.commit()

    with Session(engine) as session:
        sched = session.exec(select(QuestScheduler).where(QuestScheduler.user_id == user_id)).first()
        assert sched.run_headless is False
        assert sched.ai_matching is False
        assert sched.auto_apply is False
        assert sched.notifications is False
        assert sched.resume_sync is True
