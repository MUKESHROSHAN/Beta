import pytest
from pathlib import Path
from matcher.resume_matcher import ResumeMatcher

def test_salary_parsing():
    matcher = ResumeMatcher(profile={})
    
    # Test LPA formats
    min_val, max_val = matcher.parse_salary_lpa("10-15 Lacs PA")
    assert min_val == 10.0
    assert max_val == 15.0
    
    # Test raw numeric values
    min_val, max_val = matcher.parse_salary_lpa("1,200,000 - 1,800,000 PA")
    assert min_val == 12.0
    assert max_val == 18.0
    
    # Test Not Disclosed
    min_val, max_val = matcher.parse_salary_lpa("Not Disclosed")
    assert min_val is None
    assert max_val is None

def test_experience_parsing():
    matcher = ResumeMatcher(profile={})
    
    assert matcher.parse_experience_years("3-7 Yrs") == 3
    assert matcher.parse_experience_years("4 Yrs") == 4
    assert matcher.parse_experience_years("Unknown") is None

def test_local_score_calculation():
    profile_mock = {
        "skills": ["Playwright", "Selenium", "Python"],
        "experience": {
            "years": 4.0,
            "expected_ctc_lpa": 12.0
        },
        "job_preferences": {
            "roles": ["SDET"],
            "locations": ["Chennai"]
        }
    }
    matcher = ResumeMatcher(profile=profile_mock, keywords=["sdet"])
    
    job_mock = {
        "title": "Senior SDET Playwright Engineer",
        "company": "Tech Corp",
        "location": "Chennai",
        "experience": "4 Yrs",
        "salary": "12-18 Lacs PA",
        "skills": "Playwright, Selenium, Python",
        "description": "We are seeking a Senior SDET Playwright Engineer to build test automation frameworks using Playwright, Python, and SQL. Experience with Jenkins and CI/CD pipelines is required."
    }
    
    score = matcher.calculate_local_score(job_mock)
    assert score > 50  # Must yield high matching score due to matching skills and role title

def test_special_characters_skill_matching():
    profile_mock = {
        "skills": ["Playwright (TypeScript/Python)", "Selenium (Java)", "AWS (S3)"],
        "experience": {
            "years": 4.0,
            "expected_ctc_lpa": 12.0
        },
        "job_preferences": {
            "roles": ["SDET"],
            "locations": ["Chennai"]
        }
    }
    matcher = ResumeMatcher(profile=profile_mock)
    
    job_mock = {
        "title": "QA Engineer",
        "company": "Tech Corp",
        "location": "Chennai",
        "experience": "4 Yrs",
        "salary": "12 Lacs PA",
        "skills": "Playwright (TypeScript/Python), Selenium (Java), AWS (S3)",
        "description": "Must have hands-on experience in Playwright (TypeScript/Python) and Selenium (Java)."
    }
    
    score = matcher.calculate_local_score(job_mock)
    assert score > 0
    # Let's ensure matched skills are correctly computed
    jd = (job_mock["description"] + " " + job_mock["title"] + " " + job_mock["skills"]).lower()
    matched_skills = []
    import re
    for skill in matcher.skills:
        escaped = re.escape(skill)
        start_boundary = r'(?<!\w)' if skill[0].isalnum() else ''
        end_boundary = r'(?!\w)' if skill[-1].isalnum() else ''
        pattern = start_boundary + escaped + end_boundary
        if re.search(pattern, jd):
            matched_skills.append(skill)
    assert len(matched_skills) == 3

