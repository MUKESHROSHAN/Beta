import pytest
import json
from fastapi.testclient import TestClient

from api.app import app
from utils.resume_health import calculate_resume_health, generate_resume_diff
from utils.exporter import Exporter

client = TestClient(app)

@pytest.fixture
def sample_resume():
    return {
        "personal": {
            "first_name": "Mukesh",
            "last_name": "S",
            "email": "mukesh@example.com",
            "mobile": "+919876543210",
            "current_location": "Chennai",
            "summary": "Senior SDET with 5 years experience in building automated frameworks using Playwright, Python, and Java."
        },
        "skills": ["Playwright", "Python", "Java", "Selenium", "API Testing", "Jenkins"],
        "experience": [
            {
                "company_name": "Tech Corp",
                "job_title": "Senior SDET",
                "join_date": "2021",
                "end_date": "Present",
                "description": "Architected automated regression suites improving build stability by 40%."
            }
        ],
        "education": [
            {
                "degree": "B.Tech Computer Science",
                "institution": "Anna University",
                "year": "2020"
            }
        ]
    }

def test_resume_health_check(sample_resume):
    res = calculate_resume_health(sample_resume)
    assert "health_score" in res
    assert res["health_score"] >= 80
    assert res["is_ready"] is True

def test_resume_diff(sample_resume):
    opt = json.loads(json.dumps(sample_resume))
    opt["personal"]["summary"] = "Senior SDET and Automation Architect specializing in Playwright and Python CI/CD pipelines."
    diff = generate_resume_diff(sample_resume, opt)
    assert "summary_diff_html" in diff
    assert "diff-add" in diff["summary_diff_html"]

def test_pdf_export(sample_resume):
    pdf_bytes = Exporter.generate_pdf_bytes(sample_resume)
    assert pdf_bytes.startswith(b"%PDF")

def test_docx_export(sample_resume):
    docx_bytes = Exporter.generate_docx_bytes(sample_resume)
    assert len(docx_bytes) > 0

def test_get_templates_api():
    response = client.get("/api/resume-forge/templates")
    assert response.status_code == 200
    templates = response.json()
    assert len(templates) >= 8
    assert any(t["id"] == "qa-automation" for t in templates)

def test_ats_text_export(sample_resume):
    from utils.ats_extractor import ATSExtractor
    text = ATSExtractor.get_plain_text(sample_resume)
    assert "MUKESH S" in text
    assert "TECHNICAL SKILLS & COMPETENCIES" in text
    assert "Playwright" in text
    assert "PROFESSIONAL WORK HISTORY" in text

def test_keyword_highlighter_slash_split():
    from utils.exporter import KeywordHighlighter
    resume_data = {
        "skill_categories": [
            {
                "category_name": "Automation Tools",
                "skills": "Playwright (TypeScript/Python), Selenium (Java)"
            }
        ]
    }
    highlighter = KeywordHighlighter(resume_data)
    # Ensure "Playwright" and "Playwright (TypeScript/Python)" are in extracted keywords
    # but NOT "Playwright (TypeScript" or "Python)"
    assert "Playwright" in highlighter.keywords
    assert "Playwright (TypeScript/Python)" in highlighter.keywords
    assert "Playwright (TypeScript" not in highlighter.keywords
    assert "Python)" not in highlighter.keywords

    # Test html highlighting of the phrase
    text = "Experienced in Playwright (TypeScript/Python) and Selenium."
    highlighted = highlighter.highlight_html(text)
    # The whole phrase "Playwright (TypeScript/Python)" should be bolded (or "Playwright") without partial unclosed tag splits
    assert "<b>Playwright (TypeScript/Python)</b>" in highlighted or "<b>Playwright</b> (TypeScript/Python)" in highlighted
    assert "<b>Playwright (TypeScript</b>/<b>Python)</b>" not in highlighted

def test_ats_text_export_with_dictionary_certifications():
    from utils.ats_extractor import ATSExtractor
    resume_data = {
        "personal": {
            "first_name": "Mukesh",
            "last_name": "S"
        },
        "certifications": [
            {"name": "ISTQB Foundation", "issuer": "ISTQB", "year": "2021"},
            "AWS Certified Developer"
        ]
    }
    text = ATSExtractor.get_plain_text(resume_data)
    assert "MUKESH S" in text
    assert "PROFESSIONAL CERTIFICATIONS" in text
    assert "ISTQB Foundation (ISTQB) - 2021" in text
    assert "AWS Certified Developer" in text

def test_cover_letter_generation_and_compilation(sample_resume):
    import asyncio
    from ai.resume_forge_ai import ResumeForgeAIService
    from utils.exporter import Exporter
    
    # Initialize service and generate cover letter body
    service = ResumeForgeAIService(settings={})
    letter_body = asyncio.run(service.generate_cover_letter(
        company="Tech Giant",
        title="Senior QA Lead",
        jd="Looking for an automation lead with Playwright and Python expertise.",
        resume=sample_resume
    ))
    
    assert "Tech Giant" in letter_body
    assert "Senior QA Lead" in letter_body
    assert "Playwright" in letter_body
    
    # Test cover letter PDF compiling fallback
    cl_data = {
        "personal": sample_resume.get("personal", {}),
        "company_name": "Tech Giant",
        "job_title": "Senior QA Lead",
        "letter_content": letter_body
    }
    
    pdf_bytes = Exporter.compile_pdf_from_latex(
        latex_source="",
        resume_data=cl_data,
        is_cover_letter=True
    )
    
    assert pdf_bytes.startswith(b"%PDF")




