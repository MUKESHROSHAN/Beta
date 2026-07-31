import json
from typing import Dict, Any

class ATSExtractor:
    @staticmethod
    def get_plain_text(resume: dict) -> str:
        """Converts a structured Resume JSON into a standardized clean text representation as parsed by an ATS compiler."""
        personal = resume.get("personal", {})
        first_name = personal.get("first_name", "Candidate")
        last_name = personal.get("last_name", "")
        email = personal.get("email", "")
        mobile = personal.get("mobile", "")
        location = personal.get("current_location", "")
        summary = personal.get("summary") or personal.get("personal_summary") or ""
        
        skills = resume.get("skills", [])
        experience = resume.get("experience", [])
        projects = resume.get("projects", [])
        education = resume.get("education", [])
        certifications = resume.get("certifications", [])
        achievements = resume.get("achievements", [])
        languages = resume.get("languages", [])
        social = resume.get("social_links", {})

        output = []
        
        # 1. Contact Info Block
        output.append(f"{first_name.upper()} {last_name.upper()}")
        contact_items = []
        if email: contact_items.append(email)
        if mobile: contact_items.append(mobile)
        if location: contact_items.append(location)
        output.append(" | ".join(contact_items))
        
        social_items = []
        if isinstance(social, dict):
            for site, url in social.items():
                if url:
                    social_items.append(f"{site.capitalize()}: {url}")
        if social_items:
            output.append(" | ".join(social_items))
        output.append("\n" + "="*50 + "\n")

        # 2. Professional Summary
        if summary:
            output.append("PROFESSIONAL SUMMARY")
            output.append("-"*30)
            output.append(summary)
            output.append("")

        # 3. Core Competencies / Technical Skills
        if skills:
            output.append("TECHNICAL SKILLS & COMPETENCIES")
            output.append("-"*30)
            # Render skills cleanly comma-separated
            output.append(", ".join(skills))
            output.append("")

        # 4. Work Experience
        if experience:
            output.append("PROFESSIONAL WORK HISTORY")
            output.append("-"*30)
            for exp in experience:
                title = exp.get("job_title", "Engineer")
                company = exp.get("company_name", "Company")
                join_d = exp.get("join_date", "")
                end_d = exp.get("end_date", "Present")
                desc = exp.get("description", "") or exp.get("details", "")
                
                output.append(f"{title.upper()} - {company.upper()} ({join_d} - {end_d})")
                if desc:
                    # Clean bullets if any
                    for line in desc.split("\n"):
                        if line.strip():
                            cleaned = line.strip().lstrip("-").lstrip("*").strip()
                            output.append(f"  • {cleaned}")
                output.append("")

        # 5. Selected Projects
        if projects:
            output.append("SELECTED PROJECTS")
            output.append("-"*30)
            for proj in projects:
                name = proj.get("name", "")
                role = proj.get("role", "")
                desc = proj.get("description", "")
                output.append(f"{name.upper()} - {role.upper()}")
                if desc:
                    output.append(f"  {desc}")
                output.append("")

        # 6. Education
        if education:
            output.append("EDUCATION HISTORY")
            output.append("-"*30)
            for edu in education:
                degree = edu.get("degree", "")
                inst = edu.get("institution", "")
                yr = edu.get("year", "")
                output.append(f"• {degree} - {inst} ({yr})")
            output.append("")

        # 7. Professional Certifications
        if certifications:
            output.append("PROFESSIONAL CERTIFICATIONS")
            output.append("-"*30)
            cert_strs = []
            for c in certifications:
                if isinstance(c, dict):
                    name = c.get("name", "")
                    issuer = c.get("issuer", "")
                    yr = c.get("year", "")
                    val = name
                    if issuer:
                        val += f" ({issuer})"
                    if yr:
                        val += f" - {yr}"
                    if val:
                        cert_strs.append(val)
                else:
                    if str(c).strip():
                        cert_strs.append(str(c).strip())
            output.append(", ".join(cert_strs))
            output.append("")

        # 8. Key Achievements
        if achievements:
            output.append("KEY ACHIEVEMENTS")
            output.append("-"*30)
            for ach in achievements:
                output.append(f"• {ach}")
            output.append("")

        # 9. Languages
        if languages:
            output.append("LANGUAGES")
            output.append("-"*30)
            output.append(", ".join(languages))
            output.append("")

        return "\n".join(output)
