"""
api/services/profile_service.py — User profile business logic.

Extracted from api/app.py as part of Phase B decomposition.
Contains get_user_profile, save_user_profile, and map_profile_to_resume_json.
"""

import re
import json
import os
from pathlib import Path
from typing import Any, Dict

from sqlmodel import Session, select
from loguru import logger

from utils.database import (
    engine,
    ResumeProfile,
    WorkExperience,
    DomainExperience,
    LanguageSkill,
    TechnicalSkillCategory,
    CertificationDetail,
    EducationDetail,
)

# ---------------------------------------------------------------------------
# Config paths (fallback pre-population for user 1 only)
# ---------------------------------------------------------------------------

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
RESUME_FILE = ROOT_DIR / "config" / "resume.json"


# ---------------------------------------------------------------------------
# Profile reader
# ---------------------------------------------------------------------------

def get_user_profile(user_id: int) -> dict:
    """Load the full profile dict for a user, creating defaults if missing."""
    with Session(engine) as session:
        profile = session.exec(
            select(ResumeProfile).where(ResumeProfile.user_id == user_id)
        ).first()

        if not profile:
            profile_data: Dict[str, Any] = {}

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
                preferred_locations=", ".join(job_pref.get("locations", [])),
                notes=profile_data.get("notes", ""),
                certifications=", ".join(
                    profile_data.get(
                        "certifications",
                        ["ISTQB Automation Specialist", "AWS Certified Cloud Practitioner"],
                    )
                ),
                languages="English",
            )
            session.add(profile)
            session.commit()
            session.refresh(profile)

        experiences = session.exec(
            select(WorkExperience).where(WorkExperience.user_id == user_id)
        ).all()
        domains = session.exec(
            select(DomainExperience).where(DomainExperience.user_id == user_id)
        ).all()
        languages_list = session.exec(
            select(LanguageSkill).where(LanguageSkill.user_id == user_id)
        ).all()
        skill_cats = session.exec(
            select(TechnicalSkillCategory).where(TechnicalSkillCategory.user_id == user_id)
        ).all()
        skill_cats = [
            c for c in skill_cats
            if c.category_name
            and str(c.category_name).strip().lower() not in ["none", "null"]
            and c.skills
            and str(c.skills).strip().lower() not in ["none", "null"]
        ]
        certs_list = session.exec(
            select(CertificationDetail).where(CertificationDetail.user_id == user_id)
        ).all()
        edu_list = session.exec(
            select(EducationDetail).where(EducationDetail.user_id == user_id)
        ).all()

        # Populate defaults for categories if empty
        if not skill_cats:
            default_cat = TechnicalSkillCategory(
                user_id=user_id,
                category_name="Technical Skills",
                skills=profile.skills or "Playwright, Java, Python",
            )
            session.add(default_cat)
            session.commit()
            skill_cats = [default_cat]

        # Populate defaults for languages if empty
        if not languages_list:
            default_lang = LanguageSkill(
                user_id=user_id,
                language="English",
                proficiency="Professional Fluent",
            )
            session.add(default_lang)
            session.commit()
            languages_list = [default_lang]

        # Populate defaults for certifications if empty
        if not certs_list:
            if profile.certifications:
                raw_certs = [c.strip() for c in profile.certifications.split(",") if c.strip()]
                for c_item in raw_certs:
                    new_c = CertificationDetail(user_id=user_id, name=c_item, issuer="", year="")
                    session.add(new_c)
                    certs_list.append(new_c)
                session.commit()
            else:
                c1 = CertificationDetail(
                    user_id=user_id,
                    name="ISTQB Certified Automation Specialist",
                    issuer="ISTQB",
                    year="2023",
                )
                c2 = CertificationDetail(
                    user_id=user_id,
                    name="AWS Certified Cloud Practitioner",
                    issuer="AWS",
                    year="2024",
                )
                session.add(c1)
                session.add(c2)
                session.commit()
                certs_list = [c1, c2]

        # Populate defaults for education if empty
        if not edu_list:
            default_edu = EducationDetail(
                user_id=user_id,
                degree="Bachelor of Engineering",
                stream="Information Technology",
                institution="Anna University",
                duration="2018 - 2022",
                score="8.5 CGPA",
            )
            session.add(default_edu)
            session.commit()
            edu_list = [default_edu]

        return {
            "personal": {
                "first_name": profile.first_name,
                "last_name": profile.last_name or "",
                "email": profile.email,
                "mobile": profile.mobile,
                "current_location": profile.current_location,
                "personal_summary": profile.personal_summary or "",
                "dob": profile.dob or "",
                "gender": profile.gender or "",
            },
            "social_links": {
                "linkedin": getattr(profile, "linkedin_url", "") or "",
                "github": getattr(profile, "github_url", "") or "",
                "portfolio": getattr(profile, "portfolio_url", "") or "",
            },
            "experience": {
                "years": profile.years_of_experience,
                "notice_period_days": profile.notice_period_days,
                "current_ctc_lpa": profile.current_ctc_lpa,
                "expected_ctc_lpa": profile.expected_ctc_lpa,
                "current_company": profile.current_company or "",
            },
            "skills": (
                [s.strip() for s in profile.skills.split(",") if s.strip()]
                if profile.skills
                else []
            ),
            "notes": profile.notes or "",
            "certifications": [c.name for c in certs_list],
            "certifications_list": [
                {"name": c.name, "issuer": c.issuer or "", "year": c.year or ""}
                for c in certs_list
            ],
            "education_list": [
                {
                    "degree": e.degree,
                    "stream": e.stream or "",
                    "institution": e.institution,
                    "duration": e.duration or "",
                    "score": e.score or "",
                }
                for e in edu_list
            ],
            "languages": [
                {"language": l.language, "proficiency": l.proficiency}
                for l in languages_list
            ],
            "skill_categories": [
                {"category_name": c.category_name, "skills": c.skills} for c in skill_cats
            ],
            "job_preferences": {
                "roles": (
                    [r.strip() for r in profile.preferred_roles.split(",") if r.strip()]
                    if profile.preferred_roles
                    else []
                ),
                "locations": (
                    [l.strip() for l in profile.preferred_locations.split(",") if l.strip()]
                    if profile.preferred_locations
                    else []
                ),
                "minimum_salary_lpa": int(profile.expected_ctc_lpa),
                "experience_filter": profile.years_of_experience,
                "work_modes": ["Remote", "Hybrid", "Work From Office"],
                "freshness_days": 3,
                "max_pages": 5,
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
                    "notice_period": exp.notice_period,
                    "client_name": exp.client_name or "",
                    "domain_name": exp.domain_name or "",
                }
                for exp in experiences
            ],
            "domains": [
                {"domain_name": dom.domain_name, "years_of_experience": dom.years_of_experience}
                for dom in domains
            ],
        }


# ---------------------------------------------------------------------------
# Profile writer
# ---------------------------------------------------------------------------

def save_user_profile(user_id: int, profile_dict: dict) -> None:
    """Persist the full profile dict for a user."""
    personal = profile_dict.get("personal", {})
    experience = profile_dict.get("experience", {})
    skills = profile_dict.get("skills", [])
    job_pref = profile_dict.get("job_preferences", {})
    work_exps = profile_dict.get("work_experiences", [])
    domains_list = profile_dict.get("domains", [])
    notes = profile_dict.get("notes", "")
    certifications = profile_dict.get("certifications", [])
    certifications_list = profile_dict.get("certifications_list", [])
    education_list = profile_dict.get("education_list", [])
    languages = profile_dict.get("languages", [])
    skill_categories = profile_dict.get("skill_categories", [])

    with Session(engine) as session:
        profile = session.exec(
            select(ResumeProfile).where(ResumeProfile.user_id == user_id)
        ).first()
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
        profile.notes = notes
        profile.certifications = (
            ", ".join(
                [c.get("name", "") if isinstance(c, dict) else str(c) for c in certifications_list]
            )
            if certifications_list
            else ", ".join(certifications)
        )

        social_links = profile_dict.get("social_links", {})
        if hasattr(profile, "linkedin_url"):
            profile.linkedin_url = social_links.get("linkedin", "")
            profile.github_url = social_links.get("github", "")
            profile.portfolio_url = social_links.get("portfolio", "")

        session.add(profile)
        session.commit()

        # Clear and update work experiences
        old_exps = session.exec(
            select(WorkExperience).where(WorkExperience.user_id == user_id)
        ).all()
        for exp in old_exps:
            session.delete(exp)
        for we in work_exps:
            session.add(
                WorkExperience(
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
                    notice_period=we.get("notice_period", ""),
                    client_name=we.get("client_name", ""),
                    domain_name=we.get("domain_name", ""),
                )
            )

        # Clear and update domains
        old_doms = session.exec(
            select(DomainExperience).where(DomainExperience.user_id == user_id)
        ).all()
        for dom in old_doms:
            session.delete(dom)
        for dom in domains_list:
            session.add(
                DomainExperience(
                    user_id=user_id,
                    domain_name=dom.get("domain_name", ""),
                    years_of_experience=float(dom.get("years_of_experience", 0.0)),
                )
            )

        # Clear and update languages
        old_langs = session.exec(
            select(LanguageSkill).where(LanguageSkill.user_id == user_id)
        ).all()
        for lang in old_langs:
            session.delete(lang)
        for lang in languages:
            session.add(
                LanguageSkill(
                    user_id=user_id,
                    language=lang.get("language", ""),
                    proficiency=lang.get("proficiency", ""),
                )
            )

        # Clear and update skill categories
        old_cats = session.exec(
            select(TechnicalSkillCategory).where(TechnicalSkillCategory.user_id == user_id)
        ).all()
        for cat in old_cats:
            session.delete(cat)
        for cat in skill_categories:
            session.add(
                TechnicalSkillCategory(
                    user_id=user_id,
                    category_name=cat.get("category_name", ""),
                    skills=cat.get("skills", ""),
                )
            )

        # Clear and update certifications_list
        old_certs = session.exec(
            select(CertificationDetail).where(CertificationDetail.user_id == user_id)
        ).all()
        for c in old_certs:
            session.delete(c)
        for c in certifications_list:
            session.add(
                CertificationDetail(
                    user_id=user_id,
                    name=c.get("name", ""),
                    issuer=c.get("issuer", ""),
                    year=c.get("year", ""),
                )
            )

        # Clear and update education list
        old_edus = session.exec(
            select(EducationDetail).where(EducationDetail.user_id == user_id)
        ).all()
        for e in old_edus:
            session.delete(e)
        for e in education_list:
            session.add(
                EducationDetail(
                    user_id=user_id,
                    degree=e.get("degree", ""),
                    stream=e.get("stream", ""),
                    institution=e.get("institution", ""),
                    duration=e.get("duration", ""),
                    score=e.get("score", ""),
                )
            )

        session.commit()


# ---------------------------------------------------------------------------
# Resume JSON mapper (used by resume-forge export)
# ---------------------------------------------------------------------------

def map_profile_to_resume_json(user_id: int) -> dict:
    """Map a user's DB profile to the resume JSON format consumed by the LaTeX exporter."""
    from utils.exporter import Exporter  # local import to avoid circular dependency

    user_prof = get_user_profile(user_id)
    personal = user_prof.get("personal", {})
    work_exps = user_prof.get("work_experiences", [])
    domains = user_prof.get("domains", [])
    notes = user_prof.get("notes", "")
    certifications_list = user_prof.get("certifications_list", [])
    education_list = user_prof.get("education_list", [])
    languages = user_prof.get("languages", [])
    skill_categories = user_prof.get("skill_categories", [])

    mapped_exps = []
    for we in work_exps:
        desc = we.get("project_details", "")
        bullets = []
        if we.get("client_name"):
            bullets.append(f"Client: {re.sub(r'</?[^>]+>', '', str(we.get('client_name')))}")
        if we.get("domain_name"):
            bullets.append(f"Domain: {re.sub(r'</?[^>]+>', '', str(we.get('domain_name')))}")
        if desc:
            clean_desc = re.sub(r"</?[^>]+>", "", str(desc))
            bullets.extend(
                [Exporter.fix_concatenated_words(b.strip()) for b in clean_desc.split("\n") if b.strip()]
            )
        mapped_exps.append(
            {
                "company_name": Exporter.fix_concatenated_words(
                    re.sub(r"</?[^>]+>", "", str(we.get("company_name", "")))
                ),
                "job_title": Exporter.fix_concatenated_words(
                    re.sub(r"</?[^>]+>", "", str(we.get("job_title", "")))
                ),
                "join_date": we.get("join_date", ""),
                "end_date": we.get("end_date", "Present"),
                "description": "\n".join(bullets),
            }
        )

    raw_summary = re.sub(
        r"</?[^>]+>",
        "",
        str(personal.get("personal_summary", "Experienced SDET and QA Automation Engineer.")),
    )
    return {
        "personal": {
            "first_name": personal.get("first_name", "User"),
            "last_name": personal.get("last_name", ""),
            "email": personal.get("email", ""),
            "mobile": personal.get("mobile", ""),
            "current_location": personal.get("current_location", "Chennai"),
            "summary": Exporter.fix_concatenated_words(raw_summary),
        },
        "notes": notes,
        "skill_categories": skill_categories,
        "experience": mapped_exps,
        "education": (
            [
                {
                    "degree": edu.get("degree", ""),
                    "stream": edu.get("stream", ""),
                    "institution": edu.get("institution", ""),
                    "year": edu.get("duration", ""),
                    "duration": edu.get("duration", ""),
                }
                for edu in education_list
            ]
            if education_list
            else [
                {
                    "degree": "B.Tech Computer Science (Engineering / IT)",
                    "institution": "Anna University",
                    "year": "2020",
                }
            ]
        ),
        "certifications": certifications_list if certifications_list else user_prof.get("certifications", []),
        "achievements": ["Improved release cycle delivery by 35% through test parallelization."],
        "languages": languages,
        "domains": domains,
        "social_links": user_prof.get(
            "social_links", {"linkedin": "", "github": "", "portfolio": ""}
        ),
    }
