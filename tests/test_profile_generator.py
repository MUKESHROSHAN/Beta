import pytest
from ai.profile_generator import ProfileGenerator

@pytest.fixture
def mock_resume():
    return {
        "personal": {
            "first_name": "Mukesh",
            "last_name": "",
            "email": "mukesh.email@example.com",
            "mobile": "+919876543210",
            "current_location": "Chennai",
            "personal_summary": ""
        },
        "experience": {
            "years": 4,
            "notice_period_days": 30,
            "current_ctc_lpa": 8.7,
            "expected_ctc_lpa": 15.0,
            "current_company": "Automation Tech Corp"
        },
        "skills": [
            "Playwright",
            "Selenium",
            "Java",
            "Python",
            "TypeScript"
        ],
        "job_preferences": {
            "roles": [
                "SDET",
                "QA Automation Engineer"
            ]
        }
    }

@pytest.fixture
def mock_settings():
    return {
        "ai_provider": "gemini",
        "ai_model": "gemini-3.5-flash"
    }

@pytest.mark.asyncio
async def test_profile_headline_fallback(mock_settings, mock_resume):
    generator = ProfileGenerator(mock_settings, mock_resume)
    # Ensure call_llm returns empty to trigger fallback
    generator.call_llm = lambda prompt: asyncio_empty_string()
    
    async def asyncio_empty_string():
        return ""
        
    headline = await generator.generate_profile_headline()
    assert "SDET" in headline
    assert "4" in headline
    assert "Playwright" in headline

@pytest.mark.asyncio
async def test_profile_summary_fallback(mock_settings, mock_resume):
    generator = ProfileGenerator(mock_settings, mock_resume)
    generator.call_llm = lambda prompt: asyncio_empty_string()
    
    async def asyncio_empty_string():
        return ""
        
    summary = await generator.generate_professional_summary()
    assert "Mukesh" not in summary  # Standard professional summaries are generic/anonymous
    assert "QA Automation" in summary
    assert "Playwright" in summary
    assert "4" in summary

@pytest.mark.asyncio
async def test_top_skills_fallback(mock_settings, mock_resume):
    generator = ProfileGenerator(mock_settings, mock_resume)
    generator.call_llm = lambda prompt: asyncio_empty_string()
    
    async def asyncio_empty_string():
        return ""
        
    jd = "Seeking a QA engineer with experience in Playwright and Java for test automation."
    skills = await generator.generate_top_skills(jd)
    # Playwright and Java should match
    assert "Playwright" in skills
    assert "Java" in skills
    assert "Python" not in skills  # Python is not mentioned in JD

@pytest.mark.asyncio
async def test_reasons_for_applying_fallback(mock_settings, mock_resume):
    generator = ProfileGenerator(mock_settings, mock_resume)
    generator.call_llm = lambda prompt: asyncio_empty_string()
    
    async def asyncio_empty_string():
        return ""
        
    reasons = await generator.generate_reasons_for_applying("SDET", "Job details...")
    assert len(reasons) == 3
    assert any("automation" in r.lower() for r in reasons)

def test_questionnaire_handler_dob_and_gender():
    from apply.questionnaire import QuestionnaireHandler
    resume_profile = {
        "personal": {
            "first_name": "Mukesh",
            "last_name": "S",
            "dob": "1998-12-15",
            "gender": "Male",
            "mobile": "+919876543210"
        },
        "experience": {
            "years": 4,
            "notice_period_days": 30
        },
        "domains": [
            {"domain_name": "BFSI", "years_of_experience": 3.0},
            {"domain_name": "Retail Domain", "years_of_experience": 1.0}
        ],
        "work_experiences": [
            {
                "is_current": True,
                "company_name": "Automation Tech Corp",
                "job_title": "SDET",
                "join_date": "Jan 2022",
                "end_date": "Present",
                "salary": "₹ 8,70,000",
                "skills_used": "Playwright, Python",
                "project_details": "Automation testing",
                "notice_period": "30 Days"
            }
        ]
    }
    settings = {}
    handler = QuestionnaireHandler(settings, resume_profile)
    
    # Test Gender
    assert handler.match_simple_question("What is your gender?") == "Male"
    assert handler.match_simple_question("Sex:") == "Male"
    
    # Test DOB matching and reformatting
    assert handler.match_simple_question("dob") == "1998-12-15"
    assert handler.match_simple_question("date of birth (dd/mm/yyyy)") == "15/12/1998"
    assert handler.match_simple_question("Birth date (dd-mm-yyyy)") == "15-12-1998"
    assert handler.match_simple_question("dob mm/dd/yyyy") == "12/15/1998"
    assert handler.match_simple_question("dob (dd/mm/yy)") == "15/12/98"

    # Test DOJ matching and formatting
    assert handler.match_simple_question("joining date", "(dd/mm/yyyy)") == "01/01/2022"
    assert handler.match_simple_question("date of joining (dd-mm-yy)") == "01-01-22"

    # Test Domain-specific experience
    assert handler.match_simple_question("How many years of experience do you have in Healthcare domain?") == "0"
    assert handler.match_simple_question("experience in BFSI domain") == "3"
    assert handler.match_simple_question("years of experience in Retail") == "1"

    # Test Domain Yes/No questions
    assert handler.match_simple_question("Do you have working experience in Healthcare provider company?") == "No"
    assert handler.match_simple_question("Have you worked in BFSI sector?") == "Yes"
