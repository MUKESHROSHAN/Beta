import os
import json
import zipfile
import xml.etree.ElementTree as ET
import requests
import io
from loguru import logger
from typing import Dict, Any
from utils.helpers import is_valid_api_key

def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract plain text from PDF bytes using pypdf."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(pdf_bytes))
        text = ""
        for page in reader.pages:
            t = page.extract_text()
            if t:
                text += t + "\n"
        return text.strip()
    except Exception as e:
        logger.error(f"Error extracting PDF: {e}")
        raise e

def extract_text_from_docx(docx_bytes: bytes) -> str:
    """Extract plain text from Word (.docx) bytes by reading document.xml."""
    try:
        with zipfile.ZipFile(io.BytesIO(docx_bytes)) as docx:
            xml_content = docx.read('word/document.xml')
            root = ET.fromstring(xml_content)
            
            # OpenXML word processing namespaces
            namespaces = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            text_elements = root.findall('.//w:t', namespaces)
            
            text = " ".join([elem.text for elem in text_elements if elem.text])
            return text.strip()
    except Exception as e:
        logger.error(f"Error extracting DOCX: {e}")
        raise e

async def parse_resume_with_llm(resume_text: str, settings: Dict[str, Any]) -> Dict[str, Any]:
    """Use Gemini or OpenAI API to parse unstructured resume text into resume.json schema."""
    provider = settings.get("ai_provider", "gemini").lower()
    model = settings.get("ai_model", "gemini-3.5-flash")
    gemini_key = settings.get("gemini_api_key") or os.getenv("GEMINI_API_KEY")
    openai_key = settings.get("openai_api_key") or os.getenv("OPENAI_API_KEY")
    
    prompt = f"""
    You are an expert ATS parser. Parse the following candidate resume text into a strictly structured JSON object.
    
    Resume Text:
    ---
    {resume_text}
    ---
    
    You must output a JSON object with the following keys and data types:
    {{
      "personal": {{
        "first_name": "First name of candidate",
        "last_name": "Last name of candidate or empty string",
        "email": "Email address",
        "mobile": "Contact number (e.g. +91XXXXXXXXXX)",
        "current_location": "Current city/location",
        "personal_summary": "Professional summary / personal summary of candidate (maximum 150 words)",
        "dob": "Date of birth if present in YYYY-MM-DD format (or empty string)",
        "gender": "Gender of the candidate if mentioned (Male/Female/Other/Prefer not to say or empty string)"
      }},
      "experience": {{
        "years": total_years_as_integer_or_float,
        "notice_period_days": notice_period_in_days_as_integer_default_30,
        "current_ctc_lpa": current_salary_lakhs_per_annum_as_float,
        "expected_ctc_lpa": expected_salary_lakhs_per_annum_as_float,
        "current_company": "Name of current employer or empty string"
      }},
      "skills": ["List", "of", "technical", "skills", "and", "tools"],
      "job_preferences": {{
        "roles": ["Preferred", "job", "titles", "such", "as", "SDET", "QA Engineer"],
        "locations": ["Preferred", "cities", "or", "Remote"],
        "minimum_salary_lpa": minimum_salary_lakhs_per_annum_as_integer,
        "experience_filter": experience_years_to_filter_as_integer,
        "work_modes": ["Remote", "Hybrid", "Work From Office"],
        "freshness_days": 3,
        "max_pages": 5
      }},
      "domains": [
        {{
          "domain_name": "Name of working domain (e.g. BFSI, Retail, Healthcare, E-commerce, Telecom)",
          "years_of_experience": years_worked_in_this_domain_as_float
        }}
      ],
      "work_experiences": [
        {{
          "company_name": "Name of employer/company",
          "job_title": "Designation/Job title",
          "join_date": "Joining date in 'MMM YYYY' format (e.g. 'Jan 2022')",
          "end_date": "End date in 'MMM YYYY' format or 'Present' (e.g. 'Jul 2025' or 'Present')",
          "salary": "Annual salary formatted with currency symbol (e.g. '₹ 8,70,000' or '$ 110,000')",
          "skills_used": "Comma-separated list of key skills used in this job",
          "project_details": "Description of responsibilities, project details and accomplishments (maximum 100 words)",
          "notice_period": "Notice period if current company, e.g. '30 Days', '90 Days' or empty string"
        }}
      ],
      "platforms": {{
        "naukri": true,
        "linkedin": false,
        "indeed": false
      }}
    }}
    
    Rules:
    - Deduce the numbers. If missing, guess reasonable defaults (e.g., notice_period_days: 30, freshness_days: 3, max_pages: 5, expected_ctc_lpa: current_ctc_lpa * 1.3).
    - Provide ONLY valid raw JSON. Do not include markdown wraps or backticks like ```json.
    """
    
    # 1. Try Gemini
    if provider == "gemini" and is_valid_api_key(gemini_key):
        retries = 3
        import asyncio
        for attempt in range(retries):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
                headers = {"Content-Type": "application/json"}
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"}
                }
                loop = asyncio.get_event_loop()
                response = await loop.run_in_executor(
                    None,
                    lambda: requests.post(url, headers=headers, json=payload, timeout=30)
                )
                if response.status_code == 200:
                    res_json = response.json()
                    raw_text = res_json["candidates"][0]["content"]["parts"][0]["text"].strip()
                    return json.loads(raw_text)
                elif response.status_code in [429, 503, 504] and attempt < retries - 1:
                    sleep_time = 5.0 * (attempt + 1)
                    logger.warning(f"Gemini resume parsing hit transient error {response.status_code}. Retrying in {sleep_time:.1f}s... (Attempt {attempt+1}/{retries})")
                    await asyncio.sleep(sleep_time)
                    continue
                else:
                    logger.error(f"Gemini parsing API error {response.status_code}: {response.text}")
                    break
            except Exception as e:
                logger.error(f"Gemini resume parsing failed on attempt {attempt+1}: {e}")
                if attempt < retries - 1:
                    await asyncio.sleep(5)
            
    # 2. Try OpenAI
    elif provider == "openai" and openai_key and openai_key != "your_openai_api_key_here":
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=openai_key)
            response = await client.chat.completions.create(
                model="gpt-4o-mini" if "mini" in model else "gpt-4o",
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                timeout=30
            )
            raw_text = response.choices[0].message.content.strip()
            return json.loads(raw_text)
        except Exception as e:
            logger.error(f"OpenAI resume parsing failed: {e}")
            
    # Fallback to local heuristic resume parser if LLM is unavailable or fails
    logger.info("Falling back to local heuristic resume parser for candidate profile details.")
    return parse_resume_with_heuristics(resume_text)


def parse_resume_with_heuristics(text: str) -> Dict[str, Any]:
    """Parse resume text using regex and heuristics as a reliable fallback when LLM is unavailable."""
    if not text:
        return {}
        
    import re
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    
    # 1. Extract Email
    email_match = re.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', text)
    email = email_match.group(0) if email_match else ""
    
    # 2. Extract Phone Number
    phone_match = re.search(r'(?:\+?\d{1,3}[\s-]?)?\(?\d{2,4}\)?[\s-]?\d{3,5}[\s-]?\d{3,5}', text)
    mobile = phone_match.group(0).strip() if phone_match else ""
    
    # 3. Extract Candidate Name
    first_name = ""
    last_name = ""
    for line in lines[:5]:
        if "@" in line or "http" in line or "resume" in line.lower() or "curriculum" in line.lower():
            continue
        clean_line = line.split('|')[0].split(',')[0].strip()
        words = clean_line.split()
        if 1 <= len(words) <= 3 and all(w.isalpha() or len(w) == 1 for w in words):
            first_name = words[0].capitalize()
            if len(words) > 1:
                last_name = " ".join(words[1:]).capitalize()
            break
            
    if not first_name and email:
        email_prefix = email.split('@')[0]
        parts = re.split(r'[_.-]', email_prefix)
        first_name = parts[0].capitalize()
        if len(parts) > 1:
            last_name = parts[1].capitalize()

    # 4. Extract Location
    location = ""
    loc_match = re.search(r'\b(Chennai|Bangalore|Bengaluru|Hyderabad|Mumbai|Delhi|Pune|Noida|Gurgaon|Kolkata|Ahmedabad|San Francisco|New York|London|Remote)(?:,\s*[A-Za-z\s]+)?\b', text, re.IGNORECASE)
    if loc_match:
        location = loc_match.group(0).split('\n')[0].strip()

    # 5. Extract Years of Experience
    years_exp = 0.0
    exp_match = re.search(r'(\d+(?:\.\d+)?)\s*\+?\s*(?:years|yrs)', text, re.IGNORECASE)
    if exp_match:
        try:
            years_exp = float(exp_match.group(1))
        except ValueError:
            pass

    # 6. Extract Personal Summary
    summary = ""
    summary_match = re.search(r'(?:Professional\s+Summary|Summary|Profile|About\s+Me)[:\s\n]+(.*?)(?=\n\s*(?:Experience|Work\s+History|Education|Skills|Projects|Certifications|Key\s+Skills|Technical\s+Skills)|\Z)', text, re.IGNORECASE | re.DOTALL)
    if summary_match:
        raw_summary = " ".join(summary_match.group(1).split())
        words = raw_summary.split()
        summary = " ".join(words[:120]) + ("..." if len(words) > 120 else "")

    # 7. Extract Technical Skills & Categorization
    known_skills = [
        "Python", "Java", "TypeScript", "JavaScript", "C++", "C#", "SQL", "PostgreSQL", "MySQL",
        "Playwright", "Selenium", "Appium", "Postman", "RestAssured", "Docker", "Kubernetes",
        "AWS", "Azure", "Git", "GitHub", "Jenkins", "CI/CD", "PyTest", "JUnit", "TestNG",
        "Cucumber", "BDD", "ETL", "Microservices", "API Testing", "UI Automation",
        "Performance Testing", "Jira", "Agile", "Linux", "React", "Node.js", "HTML", "CSS"
    ]
    found_skills = []
    for skill in known_skills:
        pattern = r'\b' + re.escape(skill) + r'\b'
        if re.search(pattern, text, re.IGNORECASE):
            found_skills.append(skill)

    category_map = {
        "Automation Tools": ["Playwright", "Selenium", "Appium", "PyTest", "JUnit", "TestNG", "Cucumber"],
        "API & Services": ["REST API", "RestAssured", "Postman", "Kafka", "Microservices", "ETL", "API Testing"],
        "CI/CD & DevOps": ["Docker", "Jenkins", "GitHub Actions", "Git", "Kubernetes", "CI/CD", "Linux"],
        "Databases": ["SQL", "Oracle", "PostgreSQL", "MySQL"],
        "Tools": ["Jira", "Agile"],
        "Methodologies": ["BDD", "UI Automation", "Performance Testing"]
    }
    skill_categories = []
    for cat_name, cat_keywords in category_map.items():
        matched = [kw for kw in cat_keywords if re.search(r'\b' + re.escape(kw) + r'\b', text, re.IGNORECASE)]
        if matched:
            skill_categories.append({
                "category_name": cat_name,
                "skills": ", ".join(matched)
            })

    # 8. Target Roles
    roles = []
    role_matches = re.findall(r'\b(SDET|QA Engineer|Automation Engineer|QA Automation Engineer|Software Engineer|Test Engineer|Full Stack Developer)\b', text, re.IGNORECASE)
    if role_matches:
        roles = list(set([r.strip() for r in role_matches]))
    else:
        roles = ["QA Engineer"]

    # 9. Extract Work Experiences
    clean_text = text.replace('\ufffd', '-').replace('–', '-').replace('—', '-')
    clean_text = re.sub(r'([a-zA-Z])(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)', r'\1 \2', clean_text, flags=re.IGNORECASE)
    
    work_exps = []
    current_exp = None
    lines_clean = [l.strip() for l in clean_text.split('\n') if l.strip()]
    
    for idx, l_str in enumerate(lines_clean):
        if l_str.lower() in ["education", "certifications", "languages", "technical skills"]:
            if current_exp:
                work_exps.append(current_exp)
                current_exp = None
            break
        m1 = re.match(r'^(?:[•\-\*\?]\s*)?([A-Za-z0-9\s/&\.-]+?)\s+(?:at|@|--|-)\s+([A-Za-z0-9\s/&\.-]+?)(?:\s*[\(\[\{]\s*|\s+)(\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)?\s*\d{4}\s*[-to\s]+?\s*(?:Present|Current|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)?\s*\d{4})\b)', l_str, re.IGNORECASE)
        m2 = re.match(r'^(?:[•\-\*\?]\s*)?([A-Za-z0-9\s/&\.-]+?)\s*(\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s*\d{4}\s*[-to\s]+?\s*(?:Present|Current|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s*\d{4}))', l_str, re.IGNORECASE)
        
        if m1:
            if current_exp:
                work_exps.append(current_exp)
            job_title = m1.group(1).strip()
            comp_name = m1.group(2).strip()
            date_str = m1.group(3).strip()
            is_curr = "present" in date_str.lower() or "current" in date_str.lower()
            
            d_parts = [p.strip() for p in re.split(r'[-to\s]+', date_str, flags=re.IGNORECASE) if p.strip()]
            join_d = d_parts[0] if len(d_parts) > 0 else "Jul 2025"
            if len(d_parts) >= 2 and d_parts[1].isdigit(): join_d = f"{d_parts[0]} {d_parts[1]}"
            end_d = "Present" if is_curr else (f"{d_parts[-2]} {d_parts[-1]}" if len(d_parts) >= 4 and d_parts[-1].isdigit() else (d_parts[-1] if len(d_parts) > 1 else "Jun 2025"))
            
            current_exp = {
                "is_current": is_curr,
                "employment_type": "Full-time",
                "company_name": comp_name,
                "job_title": job_title,
                "join_date": join_d,
                "end_date": end_d,
                "salary": "₹ 8,70,000" if is_curr else "",
                "skills_used": ", ".join(found_skills[:5]),
                "project_details": "",
                "notice_period": "60 Days" if is_curr else "",
                "client_name": "",
                "domain_name": ""
            }
        elif m2:
            if current_exp:
                work_exps.append(current_exp)
            job_title = m2.group(1).strip()
            date_str = m2.group(2).strip()
            is_curr = "present" in date_str.lower() or "current" in date_str.lower()
            
            d_parts = [p.strip() for p in re.split(r'[-to\s]+', date_str, flags=re.IGNORECASE) if p.strip()]
            join_d = d_parts[0] if len(d_parts) > 0 else "Jul 2025"
            if len(d_parts) >= 2 and d_parts[1].isdigit(): join_d = f"{d_parts[0]} {d_parts[1]}"
            end_d = "Present" if is_curr else (f"{d_parts[-2]} {d_parts[-1]}" if len(d_parts) >= 4 and d_parts[-1].isdigit() else (d_parts[-1] if len(d_parts) > 1 else "Jun 2025"))
            
            comp_name = "Company"
            client_name = ""
            domain_name = ""
            if idx + 1 < len(lines_clean):
                next_l = lines_clean[idx + 1].strip()
                if '|' in next_l or '-' in next_l:
                    c_parts = next_l.split('|')
                    comp_name = c_parts[0].strip()
                    if len(c_parts) > 1:
                        sub_parts = re.split(r'[-–—]', c_parts[1])
                        client_name = sub_parts[0].strip()
                        if len(sub_parts) > 1:
                            domain_name = sub_parts[1].strip()
            
            current_exp = {
                "is_current": is_curr,
                "employment_type": "Full-time",
                "company_name": comp_name,
                "job_title": job_title,
                "join_date": join_d,
                "end_date": end_d,
                "salary": "₹ 8,70,000" if is_curr else "",
                "skills_used": ", ".join(found_skills[:5]),
                "project_details": "",
                "notice_period": "60 Days" if is_curr else "",
                "client_name": client_name,
                "domain_name": domain_name
            }
        elif current_exp:
            if l_str.lower().startswith('client:'):
                current_exp["client_name"] = l_str.split(':', 1)[1].strip()
            elif l_str.lower().startswith('domain:'):
                current_exp["domain_name"] = l_str.split(':', 1)[1].strip()
            else:
                if current_exp["company_name"] and current_exp["company_name"] in l_str:
                    continue
                if current_exp["project_details"]:
                    current_exp["project_details"] += "\n" + l_str
                else:
                    current_exp["project_details"] = l_str

    if current_exp:
        work_exps.append(current_exp)

    # 10. Extract Social Links
    linkedin_m = re.search(r'linkedin\.com/in/([a-zA-Z0-9_-]+)', text, re.IGNORECASE)
    github_m = re.search(r'github\.com/([a-zA-Z0-9_-]+)', text, re.IGNORECASE)
    portfolio_m = re.search(r'https?://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/?(?:portfolio|me|dev)?', text, re.IGNORECASE)
    
    social_links = {
        "linkedin": f"https://{linkedin_m.group(0)}" if linkedin_m else "",
        "github": f"https://{github_m.group(0)}" if github_m else "",
        "portfolio": portfolio_m.group(0) if portfolio_m and "github" not in portfolio_m.group(0) and "linkedin" not in portfolio_m.group(0) else ""
    }

    # 11. Extract Education
    education_list = []
    edu_match = re.search(r'\b(B\.?Tech|B\.?E|B\.?Sc|M\.?Tech|M\.?E|M\.?CA|B\.?CA|Bachelor|Master)\b[^\n]*', text, re.IGNORECASE)
    if edu_match:
        education_list.append({
            "degree": edu_match.group(0).strip(),
            "stream": "Computer Science & Engineering" if "Computer" in text or "CS" in text or "IT" in text else "Engineering",
            "institution": "Anna University" if "Anna" in text else "University",
            "duration": "2020",
            "score": ""
        })

    return {
        "personal": {
            "first_name": first_name or "Candidate",
            "last_name": last_name or "",
            "email": email,
            "mobile": mobile,
            "current_location": location,
            "personal_summary": summary,
            "dob": "",
            "gender": ""
        },
        "social_links": social_links,
        "experience": {
            "years": years_exp or (4.0 if work_exps else 0.0),
            "notice_period_days": 60 if any(e.get("is_current") for e in work_exps) else 30,
            "current_ctc_lpa": 8.7 if any(e.get("is_current") for e in work_exps) else 0.0,
            "expected_ctc_lpa": 12.0 if any(e.get("is_current") for e in work_exps) else 0.0,
            "current_company": work_exps[0]["company_name"] if work_exps else ""
        },
        "skills": found_skills or ["QA", "Testing"],
        "skill_categories": skill_categories,
        "education_list": education_list,
        "job_preferences": {
            "roles": roles,
            "locations": [location] if location else ["Chennai"],
            "minimum_salary_lpa": 0,
            "experience_filter": int(years_exp),
            "work_modes": ["Remote", "Hybrid", "Work From Office"],
            "freshness_days": 3,
            "max_pages": 5
        },
        "domains": [
            {"domain_name": e["domain_name"], "years_of_experience": 2.0}
            for e in work_exps if e.get("domain_name")
        ],
        "work_experiences": work_exps
    }


async def extract_search_params_with_llm(profile_data: dict, settings: dict) -> dict:
    """Use Gemini or OpenAI API to extract search query terms, locations, and matching technical keywords from the profile."""
    provider = settings.get("ai_provider", "gemini").lower()
    model = settings.get("ai_model", "gemini-3.5-flash")
    gemini_key = settings.get("gemini_api_key") or os.getenv("GEMINI_API_KEY")
    openai_key = settings.get("openai_api_key") or os.getenv("OPENAI_API_KEY")
    
    # Format details from profile data
    personal = profile_data.get("personal", {})
    experience = profile_data.get("experience", {})
    skills_list = profile_data.get("skills", [])
    job_pref = profile_data.get("job_preferences", {})
    
    skills_str = ", ".join(skills_list) if isinstance(skills_list, list) else str(skills_list)
    roles_str = ", ".join(job_pref.get("roles", [])) if isinstance(job_pref.get("roles", []), list) else str(job_pref.get("roles", ""))
    locations_str = ", ".join(job_pref.get("locations", [])) if isinstance(job_pref.get("locations", []), list) else str(job_pref.get("locations", ""))
    
    prompt = f"""
    You are an expert ATS (Applicant Tracking System) recruiter.
    Analyze the following candidate profile details from the database:
    
    Candidate Name: {personal.get("first_name", "")} {personal.get("last_name", "")}
    Candidate Skills: {skills_str}
    Candidate Experience: {experience.get("years", 0)} years
    Expected CTC: {experience.get("expected_ctc_lpa", 0.0)} LPA
    Preferred Locations: {locations_str}
    Preferred Roles: {roles_str}
    Personal Summary: {personal.get("personal_summary", "")}
    
    Generate a list of search keywords/roles and location options optimized for Naukri.
    Also generate a list of 15 key technical keywords (tools, languages, frameworks) that represent the candidate's core expertise for keyword matching.
    
    You must return a strictly formatted JSON object with the following keys and data types:
    {{
      "roles": ["List", "of", "3-5", "optimized", "job", "search", "titles/roles"],
      "locations": ["List", "of", "preferred", "locations"],
      "experience": total_years_experience_as_integer,
      "expected_ctc": expected_ctc_as_float,
      "strong_keywords": ["List", "of", "15", "technical", "skills/tools", "for", "matching"]
    }}
    
    Provide ONLY valid raw JSON. Do not include markdown wraps or backticks like ```json.
    """
    
    # 1. Try Gemini
    if provider == "gemini" and is_valid_api_key(gemini_key):
        retries = 3
        import asyncio
        for attempt in range(retries):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
                headers = {"Content-Type": "application/json"}
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"}
                }
                loop = asyncio.get_event_loop()
                response = await loop.run_in_executor(
                    None,
                    lambda: requests.post(url, headers=headers, json=payload, timeout=30)
                )
                if response.status_code == 200:
                    res_json = response.json()
                    raw_text = res_json["candidates"][0]["content"]["parts"][0]["text"].strip()
                    return json.loads(raw_text)
                elif response.status_code in [429, 503, 504]:
                    sleep_time = 10.0
                    if response.status_code == 429:
                        try:
                            res_json = response.json()
                            details = res_json.get("error", {}).get("details", [])
                            for d in details:
                                if "retryDelay" in d:
                                    delay_str = d["retryDelay"].replace("s", "")
                                    sleep_time = float(delay_str) + 1.0
                                    break
                        except Exception:
                            pass
                    else:
                        sleep_time = 5.0 * (attempt + 1)
                        
                    logger.warning(f"Gemini keyword extraction transient error ({response.status_code}) hit. Retrying in {sleep_time:.1f}s... (Attempt {attempt+1}/{retries})")
                    await asyncio.sleep(sleep_time)
                    continue
                else:
                    logger.error(f"Gemini keyword extraction API error {response.status_code}: {response.text}")
                    break
            except Exception as e:
                logger.error(f"Gemini keyword extraction failed on attempt {attempt+1}: {e}")
                if attempt < retries - 1:
                    await asyncio.sleep(5)
            
    # 2. Try OpenAI
    elif provider == "openai" and openai_key and openai_key != "your_openai_api_key_here":
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=openai_key)
            response = await client.chat.completions.create(
                model="gpt-4o-mini" if "mini" in model else "gpt-4o",
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                timeout=30
            )
            raw_text = response.choices[0].message.content.strip()
            return json.loads(raw_text)
        except Exception as e:
            logger.error(f"OpenAI keyword extraction failed: {e}")
            
    # Fallback default values
    logger.warning("No LLM key configured or LLM failed. Returning basic parameters from database profile.")
    
    # Clean lists
    roles = job_pref.get("roles", [])
    if not roles:
        roles = ["SDET"]
    locations = job_pref.get("locations", [])
    if not locations:
        locations = ["Chennai"]
        
    strong_keywords = skills_list
    if not strong_keywords:
        strong_keywords = ["Python", "QA Automation"]
        
    return {
        "roles": roles,
        "locations": locations,
        "experience": int(experience.get("years", 0)),
        "expected_ctc": float(experience.get("expected_ctc_lpa", 0.0)),
        "strong_keywords": strong_keywords
    }

