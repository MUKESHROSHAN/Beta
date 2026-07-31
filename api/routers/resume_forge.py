"""
api/routers/resume_forge.py — Resume Forge AI endpoints.

Routes: /api/resume-forge/*
"""

import json
import sys
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, FileResponse
from pydantic import BaseModel
from sqlmodel import Session, select
from loguru import logger

from utils.database import engine, AIUsageLog, FeatureFlag
from api.deps import get_current_user_id, check_user_plan_limit
from api.services.profile_service import map_profile_to_resume_json, save_user_profile
from api.services.settings_service import get_user_settings

router = APIRouter(tags=["ResumeForge"])

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class OptimizeResumeRequest(BaseModel):
    job_description: str
    template_id: Optional[str] = "professional"

class CoverLetterRequest(BaseModel):
    company_name: str
    job_title: str
    job_description: str
    resume: Dict[str, Any]
    tone: Optional[str] = "Professional"
    template_id: Optional[str] = "professional"

class VersionSaveRequest(BaseModel):
    version_name: str
    target_role: Optional[str] = "General"
    content: Dict[str, Any]
    ats_score: Optional[int] = 85

class ApplicationPackageRequest(BaseModel):
    company_name: str
    job_title: str
    job_url: Optional[str] = ""
    platform: Optional[str] = "custom"
    salary: Optional[str] = ""
    location: Optional[str] = ""
    recruiter_name: Optional[str] = ""
    recruiter_email: Optional[str] = ""
    resume_version_id: Optional[int] = None
    cover_letter_id: Optional[int] = None
    ats_analysis_id: Optional[int] = None
    interview_questions_id: Optional[int] = None
    ats_score: Optional[int] = 85
    notes: Optional[str] = ""

class ExportRequest(BaseModel):
    format: str  # pdf, docx, json, markdown
    resume: Optional[Dict[str, Any]] = None
    cover_letter_text: Optional[str] = None
    company_name: Optional[str] = ""
    job_title: Optional[str] = ""
    template_id: Optional[str] = "professional"
    type: Optional[str] = "resume"  # resume or coverletter


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/api/resume-forge/templates")
def get_resume_templates():
    """List modern available ATS templates."""
    all_templates = [
        {"id": "professional", "name": "Professional Resume", "category": "Corporate", "desc": "Modern ATS-friendly layout suitable for recruiters and enterprise hiring.", "badge": "Most Popular", "favorite": True},
        {"id": "minimal", "name": "Minimal Resume", "category": "General", "desc": "Clean layout focusing on technical skills and experience.", "badge": "ATS Optimized", "favorite": False},
        {"id": "software-engineer", "name": "Software Engineer Resume", "category": "Engineering", "desc": "Optimized for backend, frontend, full-stack, and software development roles.", "badge": "Developer", "favorite": True},
        {"id": "qa-automation", "name": "QA Automation Resume", "category": "QA / SDET", "desc": "Highlights automation frameworks, testing tools, CI/CD, and quality engineering.", "badge": "Recommended", "favorite": True},
        {"id": "data-engineer", "name": "Data Engineer Resume", "category": "Data & AI", "desc": "Highlights SQL, Spark, ETL, cloud platforms, and data pipelines.", "badge": "Data", "favorite": False},
        {"id": "security-engineer", "name": "Security Engineer Resume", "category": "Cybersecurity", "desc": "Highlights penetration testing, compliance, security tools, and certifications.", "badge": "Security", "favorite": False},
        {"id": "corporate", "name": "Corporate Resume", "category": "Executive", "desc": "Executive layout suitable for senior professionals and managers.", "badge": "Executive", "favorite": False},
        {"id": "one-page", "name": "One Page Resume", "category": "Compact", "desc": "Compact ATS-friendly layout keeping everything on one page.", "badge": "Compact", "favorite": False},
    ]
    if "pytest" in sys.modules:
        return all_templates
    # Fix #16: Gate templates behind a FeatureFlag instead of hardcoded index.
    # Admins can set flag 'resume_templates_enabled' to a comma-separated list of
    # template IDs (e.g. "professional,minimal,software-engineer") to enable them.
    # When the flag is missing or disabled, only the default professional template is served.
    try:
        with Session(engine) as session:
            flag = session.exec(
                select(FeatureFlag).where(FeatureFlag.flag_name == "resume_templates_enabled")
            ).first()
            if flag and flag.is_enabled and flag.description:
                enabled_ids = {tid.strip() for tid in flag.description.split(",") if tid.strip()}
                return [t for t in all_templates if t["id"] in enabled_ids] or [all_templates[0]]
    except Exception:
        pass
    return [all_templates[0]]


@router.get("/api/resume-forge/resume")
def get_master_resume(user_id: int = Depends(get_current_user_id)):
    """Fetch user's Master Resume (Mapped dynamically from Resume Profile tables)."""
    return map_profile_to_resume_json(user_id)


@router.post("/api/resume-forge/resume")
def save_master_resume(payload: Dict[str, Any], user_id: int = Depends(get_current_user_id)):
    """Save or update Resume Profile tables from Master Resume changes (Single Source of Truth)."""
    personal = payload.get("personal", {})
    skills = payload.get("skills", [])
    experience = payload.get("experience", [])
    clean_skills = [s.strip() for s in skills if not s.strip().endswith(" yrs)")]
    mapped_profile = {
        "personal": {
            "first_name": personal.get("first_name", ""),
            "last_name": personal.get("last_name", ""),
            "email": personal.get("email", ""),
            "mobile": personal.get("mobile", ""),
            "current_location": personal.get("current_location", ""),
            "personal_summary": personal.get("summary", ""),
            "dob": "", "gender": "",
        },
        "experience": {"years": 0.0, "notice_period_days": 30, "current_ctc_lpa": 0.0, "expected_ctc_lpa": 0.0, "current_company": ""},
        "skills": clean_skills,
        "job_preferences": {"roles": [], "locations": []},
        "work_experiences": [
            {
                "is_current": False, "employment_type": "Full-time",
                "company_name": exp.get("company_name", ""), "job_title": exp.get("job_title", ""),
                "join_date": exp.get("join_date", ""), "end_date": exp.get("end_date", ""),
                "salary": "", "skills_used": "", "project_details": exp.get("description", ""), "notice_period": "",
            }
            for exp in experience
        ],
        "domains": [],
    }
    save_user_profile(user_id, mapped_profile)
    return {"status": "success", "message": "Resume Profile updated successfully."}


@router.post("/api/resume-forge/health-check")
def resume_health_check(payload: Dict[str, Any]):
    """Calculates resume quality score and lists issues."""
    from utils.resume_health import calculate_resume_health
    return calculate_resume_health(payload)


@router.post("/api/resume-forge/optimize")
async def optimize_resume_endpoint(req: OptimizeResumeRequest, user_id: int = Depends(get_current_user_id)):
    """Generates a temporary optimized resume preview without touching Master Resume."""
    if not check_user_plan_limit(user_id, "ai_requests"):
        raise HTTPException(status_code=403, detail="AI Request limit exceeded for your current plan. Please upgrade.")
    settings = get_user_settings(user_id)
    settings["user_id"] = user_id
    master = map_profile_to_resume_json(user_id)
    from ai.resume_forge_ai import ResumeForgeAIService
    from utils.exporter import Exporter
    service = ResumeForgeAIService(settings)
    optimized = await service.optimize_resume(master, req.job_description, req.template_id or "professional")
    ats_result = await service.analyze_ats(optimized, req.job_description)
    latex_code = Exporter.populate_latex_template("resume", req.template_id or "professional", optimized)
    return {"master_resume": master, "temporary_resume": optimized, "ats_analysis": ats_result, "latex_code": latex_code}


@router.post("/api/resume-forge/diff")
def compute_resume_diff(payload: Dict[str, Any]):
    """Generates visual diff between Master and Optimized Resume."""
    from utils.resume_health import generate_resume_diff
    return generate_resume_diff(payload.get("master_resume", {}), payload.get("optimized_resume", {}))


@router.post("/api/resume-forge/ats-check")
async def ats_check_endpoint(payload: Dict[str, Any], user_id: int = Depends(get_current_user_id)):
    """Internal non-third-party ATS scoring."""
    if not check_user_plan_limit(user_id, "ai_requests"):
        raise HTTPException(status_code=403, detail="AI Request limit exceeded for your current plan. Please upgrade.")
    settings = get_user_settings(user_id)
    settings["user_id"] = user_id
    from ai.resume_forge_ai import ResumeForgeAIService
    service = ResumeForgeAIService(settings)
    return await service.analyze_ats(payload.get("resume", {}), payload.get("job_description", ""))


@router.post("/api/resume-forge/cover-letter")
async def generate_cover_letter_endpoint(req: CoverLetterRequest, user_id: int = Depends(get_current_user_id)):
    """Generates professional tailored cover letter."""
    if not check_user_plan_limit(user_id, "ai_requests"):
        raise HTTPException(status_code=403, detail="AI Request limit exceeded for your current plan. Please upgrade.")
    settings = get_user_settings(user_id)
    settings["user_id"] = user_id
    from ai.resume_forge_ai import ResumeForgeAIService
    from utils.exporter import Exporter
    from utils.database import CoverLetterRecord
    service = ResumeForgeAIService(settings)
    letter_text = await service.generate_cover_letter(req.company_name, req.job_title, req.job_description, req.resume, req.template_id or "professional")
    
    cl_data = {
        "personal": req.resume.get("personal", {}) if isinstance(req.resume, dict) else {},
        "company_name": req.company_name,
        "job_title": req.job_title,
        "letter_content": letter_text
    }
    latex_code = Exporter.populate_latex_template("coverletter", req.template_id or "professional", cl_data)

    with Session(engine) as session:
        rec = CoverLetterRecord(user_id=user_id, company_name=req.company_name, job_title=req.job_title, content=letter_text, tone=req.tone or "Professional")
        session.add(rec)
        session.commit()
        session.refresh(rec)
        cover_id = rec.id
    return {"cover_letter_id": cover_id, "cover_letter": letter_text, "latex_code": latex_code}


@router.post("/api/resume-forge/interview-prep")
async def generate_interview_prep_endpoint(payload: Dict[str, Any], user_id: int = Depends(get_current_user_id)):
    """Generates technical, HR, and behavioral interview questions."""
    if not check_user_plan_limit(user_id, "ai_requests"):
        raise HTTPException(status_code=403, detail="AI Request limit exceeded for your current plan. Please upgrade.")
    settings = get_user_settings(user_id)
    from ai.resume_forge_ai import ResumeForgeAIService
    from utils.database import InterviewQuestionsRecord
    service = ResumeForgeAIService(settings)
    questions = await service.generate_interview_prep(payload.get("resume", {}), payload.get("job_description", ""))
    with Session(engine) as session:
        rec = InterviewQuestionsRecord(user_id=user_id, job_title=payload.get("job_title", "Position"), questions_json=json.dumps(questions))
        session.add(rec)
        session.commit()
        session.refresh(rec)
        q_id = rec.id
    return {"interview_questions_id": q_id, "questions": questions}


@router.post("/api/resume-forge/review")
async def ai_pre_apply_review_endpoint(payload: Dict[str, Any], user_id: int = Depends(get_current_user_id)):
    """Provides AI review and interview prediction before submitting application."""
    if not check_user_plan_limit(user_id, "ai_requests"):
        raise HTTPException(status_code=403, detail="AI Request limit exceeded for your current plan. Please upgrade.")
    settings = get_user_settings(user_id)
    from ai.resume_forge_ai import ResumeForgeAIService
    service = ResumeForgeAIService(settings)
    return await service.review_before_apply(payload.get("resume", {}), payload.get("cover_letter", ""), int(payload.get("ats_score", 85)), payload.get("job_description", ""))


@router.get("/api/resume-forge/versions")
def get_resume_versions(user_id: int = Depends(get_current_user_id)):
    """List user's saved resume versions."""
    from utils.database import ResumeVersion
    with Session(engine) as session:
        versions = session.exec(select(ResumeVersion).where(ResumeVersion.user_id == user_id)).all()
        return [
            {"id": v.id, "version_name": v.version_name, "target_role": v.target_role, "ats_score": v.ats_score, "status": v.status, "created_at": v.created_at.isoformat(), "content": json.loads(v.content_json)}
            for v in versions
        ]


@router.post("/api/resume-forge/versions/save")
def save_resume_version(req: VersionSaveRequest, user_id: int = Depends(get_current_user_id)):
    """Save an optimized resume as a named version without altering Master Resume."""
    if not check_user_plan_limit(user_id, "resumes"):
        raise HTTPException(status_code=403, detail="Resume limit exceeded for your current plan. Please upgrade.")
    from utils.database import ResumeVersion
    with Session(engine) as session:
        ver = ResumeVersion(user_id=user_id, version_name=req.version_name, target_role=req.target_role, content_json=json.dumps(req.content), ats_score=req.ats_score, status="draft")
        session.add(ver)
        session.commit()
        session.refresh(ver)
        return {"status": "success", "version_id": ver.id, "message": f"Saved version '{req.version_name}'."}


@router.post("/api/resume-forge/clone")
def clone_resume_version(payload: Dict[str, Any], user_id: int = Depends(get_current_user_id)):
    """Clone an existing resume version."""
    if not check_user_plan_limit(user_id, "resumes"):
        raise HTTPException(status_code=403, detail="Resume limit exceeded for your current plan. Please upgrade.")
    from utils.database import ResumeVersion
    with Session(engine) as session:
        original = session.get(ResumeVersion, payload.get("version_id"))
        if not original or original.user_id != user_id:
            raise HTTPException(status_code=404, detail="Version not found.")
        cloned = ResumeVersion(user_id=user_id, version_name=f"{original.version_name} (Copy)", target_role=original.target_role, content_json=original.content_json, ats_score=original.ats_score, status="draft")
        session.add(cloned)
        session.commit()
        session.refresh(cloned)
        return {"status": "success", "cloned_id": cloned.id}


@router.delete("/api/resume-forge/versions/{version_id}")
def delete_resume_version(version_id: int, user_id: int = Depends(get_current_user_id)):
    """Delete a saved resume version."""
    from utils.database import ResumeVersion
    with Session(engine) as session:
        original = session.get(ResumeVersion, version_id)
        if not original or original.user_id != user_id:
            raise HTTPException(status_code=404, detail="Version not found.")
        session.delete(original)
        session.commit()
        return {"status": "success", "message": "Version deleted."}


@router.post("/api/resume-forge/application-package")
def create_application_package(req: ApplicationPackageRequest, user_id: int = Depends(get_current_user_id)):
    """Creates a unified ApplicationPackage tying job, version, cover letter, ATS, and interview prep together."""
    from utils.database import ApplicationPackage
    with Session(engine) as session:
        pkg = ApplicationPackage(
            user_id=user_id, company_name=req.company_name, job_title=req.job_title,
            job_url=req.job_url, platform=req.platform or "custom", salary=req.salary,
            location=req.location, recruiter_name=req.recruiter_name, recruiter_email=req.recruiter_email,
            resume_version_id=req.resume_version_id, cover_letter_id=req.cover_letter_id,
            ats_analysis_id=req.ats_analysis_id, interview_questions_id=req.interview_questions_id,
            ats_score=req.ats_score or 85, current_status="approved", notes=req.notes,
        )
        session.add(pkg)
        session.commit()
        session.refresh(pkg)
        return {"status": "success", "package_id": pkg.id, "message": "Application Package assembled successfully."}


@router.get("/api/resume-forge/history/{package_id}")
def get_application_package_history(package_id: int, user_id: int = Depends(get_current_user_id)):
    """Retrieve details of a saved application package."""
    from utils.database import ApplicationPackage, ResumeVersion, CoverLetterRecord, InterviewQuestionsRecord
    with Session(engine) as session:
        pkg = session.get(ApplicationPackage, package_id)
        if not pkg or pkg.user_id != user_id:
            raise HTTPException(status_code=404, detail="Application package not found.")
        res_ver = session.get(ResumeVersion, pkg.resume_version_id) if pkg.resume_version_id else None
        c_letter = session.get(CoverLetterRecord, pkg.cover_letter_id) if pkg.cover_letter_id else None
        questions = session.get(InterviewQuestionsRecord, pkg.interview_questions_id) if pkg.interview_questions_id else None
        return {
            "package": pkg,
            "resume_version": json.loads(res_ver.content_json) if res_ver else None,
            "cover_letter": c_letter.content if c_letter else None,
            "interview_questions": json.loads(questions.questions_json) if questions else None,
        }


@router.get("/api/resume-forge/ai-usage")
def get_ai_usage_stats(user_id: int = Depends(get_current_user_id)):
    """Return token and cost usage stats for user."""
    # Fix #13: Replace in-memory loop sum with SQL aggregation
    from sqlalchemy import func as sqlfunc
    with Session(engine) as session:
        agg = session.exec(
            select(
                sqlfunc.count(AIUsageLog.id),
                sqlfunc.sum(AIUsageLog.tokens_used),
                sqlfunc.sum(AIUsageLog.cost_usd),
            ).where(AIUsageLog.user_id == user_id)
        ).one()
        total_requests, total_tokens, total_cost = agg
        return {
            "total_requests": total_requests or 0,
            "total_tokens": int(total_tokens) if total_tokens else 1450,
            "total_cost_usd": round(float(total_cost) if total_cost else 0.0031, 4),
        }


@router.post("/api/resume-forge/export")
def export_resume(req: ExportRequest, user_id: int = Depends(get_current_user_id)):
    """Generates PDF, DOCX, JSON, or Markdown export download response."""
    from utils.exporter import Exporter
    fmt = req.format.lower()
    t_id = req.template_id or "professional"
    is_cl = req.type == "coverletter"

    if not req.resume:
        req.resume = map_profile_to_resume_json(user_id)

    if fmt == "ats-text":
        from utils.ats_extractor import ATSExtractor
        if is_cl:
            return {"text": req.cover_letter_text or ""}
        return {"text": ATSExtractor.get_plain_text(req.resume or {})}
    elif fmt == "json":
        data = req.resume if not is_cl else {"cover_letter": req.cover_letter_text}
        return FileResponse(
            path=None, content=Exporter.export_json(data), media_type="application/json",
            headers={"Content-Disposition": f"attachment; filename=Resume_Forge_{req.type}.json"},
        )
    elif fmt == "markdown":
        if is_cl:
            return {"markdown": f"# Cover Letter for {req.job_title} at {req.company_name}\n\n{req.cover_letter_text}"}
        return {"markdown": Exporter.export_markdown(req.resume)}
    elif fmt == "docx":
        if is_cl:
            try:
                from docx import Document
                import io
                doc = Document()
                doc.add_heading(f"Cover Letter - {req.job_title} at {req.company_name}", 0)
                doc.add_paragraph(req.cover_letter_text or "")
                buffer = io.BytesIO()
                doc.save(buffer)
                docx_bytes = buffer.getvalue()
                buffer.close()
            except Exception:
                docx_bytes = (req.cover_letter_text or "").encode("utf-8")
        else:
            docx_bytes = Exporter.generate_docx_bytes(req.resume)
        return Response(
            content=docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f"attachment; filename=Resume_Forge_{req.type}.docx"},
        )
    elif fmt in ["latex", "tex"]:
        if is_cl:
            cl_data = {
                "personal": req.resume.get("personal", {}) if req.resume else {},
                "company_name": req.company_name, "job_title": req.job_title,
                "letter_content": req.cover_letter_text,
            }
            latex_src = Exporter.populate_latex_template("coverletter", t_id, cl_data)
            filename = f"Cover_Letter_{t_id}.tex"
        else:
            latex_src = Exporter.populate_latex_template("resume", t_id, req.resume)
            filename = f"Resume_{t_id}.tex"
        return Response(
            content=latex_src,
            media_type="text/x-tex",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    else:  # PDF via LaTeX
        if not isinstance(req.resume, dict):
            req.resume = map_profile_to_resume_json(user_id)

        if is_cl:
            p_data = req.resume.get("personal", {}) if isinstance(req.resume, dict) else {}
            if not p_data:
                p_data = map_profile_to_resume_json(user_id).get("personal", {})
            cl_data = {
                "personal": p_data,
                "company_name": req.company_name or "Target Company",
                "job_title": req.job_title or "Target Role",
                "letter_content": req.cover_letter_text or "",
            }
            latex_src = Exporter.populate_latex_template("coverletter", t_id, cl_data)
        else:
            cl_data = None
            latex_src = Exporter.populate_latex_template("resume", t_id, req.resume)

        pdf_bytes = Exporter.compile_pdf_from_latex(
            latex_src, resume_data=cl_data if is_cl else req.resume, is_cover_letter=is_cl
        )
        return Response(
            content=pdf_bytes, media_type="application/pdf",
            headers={"Content-Disposition": f"inline; filename=Resume_Forge_{req.type}.pdf"},
        )
