import pytest
from utils.helpers import clean_job_description, minify_resume_json

def test_clean_job_description_basic():
    jd = "We are seeking a senior SDET with strong Playwright skills. About the company: TechCorp is a leading provider..."
    cleaned = clean_job_description(jd)
    assert "Playwright" in cleaned
    assert "About the company" not in cleaned

def test_clean_job_description_boilerplate_cutoff():
    jd = "Requirements: Python, SQL. Benefits: 401k, health insurance."
    cleaned = clean_job_description(jd)
    assert "Requirements" in cleaned
    assert "Benefits" not in cleaned

def test_clean_job_description_word_limit():
    jd = " ".join(["word"] * 300)
    cleaned = clean_job_description(jd)
    words = cleaned.split()
    assert len(words) <= 201  # 200 words + '...'
    assert cleaned.endswith("...")

def test_minify_resume_json():
    resume = {
        "id": 1,
        "user_id": 4,
        "personal": {
            "first_name": "John",
            "last_name": "",
            "email": "john@example.com",
            "phone": None
        },
        "skills": ["Python", "", None, "SQL"],
        "experience": [],
        "education": {},
        "projects": [
            {
                "id": 10,
                "name": "Project A",
                "details": None
            }
        ]
    }
    
    minified = minify_resume_json(resume)
    
    assert "id" not in minified
    assert "user_id" not in minified
    assert minified["personal"]["first_name"] == "John"
    assert "last_name" not in minified["personal"]
    assert "phone" not in minified["personal"]
    assert minified["skills"] == ["Python", "SQL"]
    assert "experience" not in minified
    assert "education" not in minified
    assert "id" not in minified["projects"][0]
    assert minified["projects"][0]["name"] == "Project A"
    assert "details" not in minified["projects"][0]
