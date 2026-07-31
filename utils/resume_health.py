import re
import difflib
from typing import Dict, Any, List

def calculate_resume_health(resume: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates quality and completeness of a resume JSON structure before ATS checks.
    Returns score (0-100), issue list, and warning count.
    """
    score = 100
    issues = []
    
    personal = resume.get("personal", {})
    summary = personal.get("summary") or personal.get("personal_summary", "")
    experience = resume.get("experience", [])
    skills = resume.get("skills", [])
    projects = resume.get("projects", [])
    education = resume.get("education", [])

    # 1. Contact Details Validation
    if not personal.get("email") or "@" not in personal.get("email", ""):
        score -= 15
        issues.append({"type": "critical", "message": "Missing or invalid Email address."})
    
    if not personal.get("mobile") and not personal.get("phone"):
        score -= 10
        issues.append({"type": "warning", "message": "Missing Mobile / Contact Number."})
        
    social = resume.get("social_links", {})
    if isinstance(social, dict) and not social.get("linkedin"):
        score -= 5
        issues.append({"type": "suggestion", "message": "LinkedIn profile link is missing."})

    # 2. Professional Summary Validation
    if not summary:
        score -= 15
        issues.append({"type": "critical", "message": "Professional Summary section is empty."})
    elif len(summary.split()) < 20:
        score -= 10
        issues.append({"type": "warning", "message": "Professional Summary is too short (under 20 words)."})

    # 3. Work Experience Metrics & Action Verbs
    action_verbs = {"engineered", "spearheaded", "architected", "developed", "built", "implemented", "optimized", "designed", "automated", "led", "managed", "orchestrated", "transformed", "scaled"}
    
    if not experience:
        score -= 20
        issues.append({"type": "critical", "message": "No Work Experience listed."})
    else:
        metric_found = False
        verb_count = 0
        total_bullets = 0
        
        for exp in experience:
            desc = exp.get("description", "") or exp.get("details", "") or exp.get("project_details", "")
            bullets = [b.strip() for b in desc.split("\n") if b.strip()] if isinstance(desc, str) else desc
            total_bullets += len(bullets)
            
            for b in bullets:
                if re.search(r'\b\d+(?:\.\d+)?%|\b\d+\b', b):
                    metric_found = True
                first_word = b.split()[0].lower() if b.split() else ""
                if first_word in action_verbs:
                    verb_count += 1
                    
        if not metric_found:
            score -= 10
            issues.append({"type": "warning", "message": "No measurable metrics (%, numbers, performance stats) found in experience bullets."})
            
        if total_bullets > 0 and (verb_count / total_bullets) < 0.4:
            score -= 10
            issues.append({"type": "suggestion", "message": "Fewer than 40% of experience bullet points start with strong action verbs."})

    # 4. Skills & Duplicate Check
    if not skills:
        score -= 15
        issues.append({"type": "critical", "message": "Skills section is empty."})
    else:
        unique_skills = set(s.lower() for s in skills if isinstance(s, str))
        if len(unique_skills) < len(skills):
            score -= 5
            issues.append({"type": "suggestion", "message": "Duplicate skills detected in skills section."})

    # 5. Education Check
    if not education:
        score -= 10
        issues.append({"type": "warning", "message": "Education details are missing."})

    final_score = max(0, min(100, score))
    return {
        "health_score": final_score,
        "issues": issues,
        "is_ready": final_score >= 70
    }

def generate_resume_diff(master: Dict[str, Any], optimized: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generates structured HTML diff between Master Resume and Optimized Resume with green/red highlighting.
    """
    def diff_text(old_t: str, new_t: str) -> str:
        old_words = old_t.split()
        new_words = new_t.split()
        matcher = difflib.SequenceMatcher(None, old_words, new_words)
        out = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == 'equal':
                out.append(" ".join(old_words[i1:i2]))
            elif tag == 'delete':
                out.append(f'<span class="diff-del" style="background:rgba(239,68,68,0.25); color:#fca5a5; text-decoration:line-through; padding:0 3px; border-radius:3px;">{" ".join(old_words[i1:i2])}</span>')
            elif tag == 'insert':
                out.append(f'<span class="diff-add" style="background:rgba(34,197,94,0.25); color:#86efac; font-weight:600; padding:0 3px; border-radius:3px;">{" ".join(new_words[j1:j2])}</span>')
            elif tag == 'replace':
                out.append(f'<span class="diff-del" style="background:rgba(239,68,68,0.25); color:#fca5a5; text-decoration:line-through; padding:0 3px; border-radius:3px;">{" ".join(old_words[i1:i2])}</span>')
                out.append(f'<span class="diff-add" style="background:rgba(34,197,94,0.25); color:#86efac; font-weight:600; padding:0 3px; border-radius:3px;">{" ".join(new_words[j1:j2])}</span>')
        return " ".join(out)

    old_sum = master.get("personal", {}).get("summary") or master.get("personal", {}).get("personal_summary", "")
    new_sum = optimized.get("personal", {}).get("summary") or optimized.get("personal", {}).get("personal_summary", "")
    
    summary_diff = diff_text(old_sum, new_sum)
    
    return {
        "summary_diff_html": summary_diff,
        "old_summary": old_sum,
        "new_summary": new_sum,
        "master_skills": master.get("skills", []),
        "optimized_skills": optimized.get("skills", [])
    }
