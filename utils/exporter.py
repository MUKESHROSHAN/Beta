import os
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Any, List, Optional
from loguru import logger

ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = ROOT_DIR / "templates"

class KeywordHighlighter:
    """
    Format-aware, stateful Keyword Highlighter.
    - Single source of truth: Identity Forge Configuration (skill_categories + skills).
    - Scoped strictly to: Professional Summary & Professional Experience.
    - Maximum 15 highlighted keywords per document.
    - Single occurrence rule: Bolds ONLY the FIRST occurrence of each keyword across the document.
    """
    def __init__(self, resume_data: Optional[dict] = None, max_highlights: int = 15):
        self.bolded_keywords_lower = set()
        self.max_highlights = max_highlights
        self.highlight_count = 0
        self.keywords = self._extract_keywords(resume_data)

    def _extract_keywords(self, resume_data: Optional[dict]) -> List[str]:
        raw_list = []
        if resume_data and isinstance(resume_data, dict):
            # 1. Primary: Technical Skill Categories from Identity Forge Configuration
            cats = resume_data.get("skill_categories", [])
            if isinstance(cats, list):
                for c in cats:
                    if isinstance(c, dict):
                        skills_str = c.get("skills", "")
                        if skills_str:
                            items = re.split(r'[,;]', str(skills_str))
                            for item in items:
                                clean_item = re.sub(r'\(.*?\)', '', item).strip()
                                if clean_item and len(clean_item) > 1:
                                    raw_list.append(clean_item)
                                raw_item = item.strip()
                                if raw_item and len(raw_item) > 1:
                                    raw_list.append(raw_item)
            # 2. Raw skills list from profile
            raw_skills = resume_data.get("skills", [])
            if isinstance(raw_skills, list):
                for s in raw_skills:
                    if isinstance(s, str) and s.strip() and len(s.strip()) > 1:
                        raw_list.append(s.strip())

        # Baseline fallback keywords
        baseline = [
            "Playwright", "Selenium", "Python", "Java", "TypeScript", "JavaScript",
            "Appium", "Postman", "REST Assured", "RestAssured", "Apache Kafka", "Kafka", "Docker",
            "Jenkins", "GitHub Actions", "GitHub", "TeamCity", "SQL", "Oracle", "PostgreSQL",
            "SQLite", "FLEXCUBE", "JIRA", "Zephyr", "UFT", "Cucumber BDD", "Cucumber", "TestNG",
            "PyTest", "REST API", "REST APIs", "BFSI", "Retail", "E2E", "CI/CD",
            "GenAI", "POM", "BDD", "ETL", "ISTQB", "Microservices", "MS Transact-SQL", "PLSQL",
            "Gauge", "Agile/Scrum", "SDLC", "Shift-Left Testing", "Burp Suite", "Kali Linux",
            "GitHub Copilot", "Prompt-based Test Generation", "CASA", "API", "UI", "JSON", "XML", "Maven", "Git"
        ]
        raw_list.extend(baseline)

        seen_lower = set()
        deduped = []
        for kw in raw_list:
            k_clean = kw.strip()
            k_lower = k_clean.lower()
            if k_lower and k_lower not in seen_lower and len(k_clean) > 1:
                seen_lower.add(k_lower)
                deduped.append(k_clean)

        return sorted(deduped, key=len, reverse=True)

    def highlight_text(self, text: str, fmt: str = "latex", section_limit: int = 15) -> str:
        """
        Highlights ONLY the FIRST occurrence of keywords in Summary & Experience.
        fmt can be: 'latex', 'html', 'markdown', or 'plain'
        """
        if not text or self.highlight_count >= self.max_highlights:
            return text or ""

        # Strip pre-existing HTML tags to prevent nested markup or literal tag pollution
        clean_text = re.sub(r'</?[^>]+>', '', str(text))
        cleaned = Exporter.fix_concatenated_words(clean_text, keywords=self.keywords)
        res = cleaned

        section_highlights = 0

        for kw in self.keywords:
            if self.highlight_count >= self.max_highlights or section_highlights >= section_limit:
                break

            kw_lower = kw.lower()
            if kw_lower in self.bolded_keywords_lower:
                continue

            if fmt == "latex":
                kw_tex = Exporter._escape_latex(kw) if not kw.startswith("\\") else kw
                escaped_kw = re.escape(kw_tex)
                pat = r'\\textbf\{[^{}]*\}|(?<![a-zA-Z0-9])(' + escaped_kw + r')(?![a-zA-Z0-9])'
                replaced = False
                def repl(match):
                    nonlocal replaced
                    if match.group(1) and not replaced:
                        replaced = True
                        return f"\\textbf{{{match.group(1)}}}"
                    return match.group(0)
                res = re.sub(pat, repl, res, flags=re.IGNORECASE)
                if replaced:
                    self.bolded_keywords_lower.add(kw_lower)
                    self.highlight_count += 1
                    section_highlights += 1
            elif fmt == "html":
                escaped_kw = re.escape(kw)
                pat = r'<b>.*?</b>|(?<![a-zA-Z0-9])(' + escaped_kw + r')(?![a-zA-Z0-9])'
                replaced = False
                def repl(match):
                    nonlocal replaced
                    if match.group(1) and not replaced:
                        replaced = True
                        return f"<b>{match.group(1)}</b>"
                    return match.group(0)
                res = re.sub(pat, repl, res, flags=re.IGNORECASE)
                if replaced:
                    self.bolded_keywords_lower.add(kw_lower)
                    self.highlight_count += 1
                    section_highlights += 1
            elif fmt == "markdown":
                escaped_kw = re.escape(kw)
                pat = r'\*\*.*?\*\*|(?<![a-zA-Z0-9])(' + escaped_kw + r')(?![a-zA-Z0-9])'
                replaced = False
                def repl(match):
                    nonlocal replaced
                    if match.group(1) and not replaced:
                        replaced = True
                        return f"**{match.group(1)}**"
                    return match.group(0)
                res = re.sub(pat, repl, res, flags=re.IGNORECASE)
                if replaced:
                    self.bolded_keywords_lower.add(kw_lower)
                    self.highlight_count += 1
                    section_highlights += 1

        return res

    def highlight_latex(self, text: str, section_limit: int = 15) -> str:
        return self.highlight_text(text, fmt="latex", section_limit=section_limit)

    def highlight_html(self, text: str, section_limit: int = 15) -> str:
        return self.highlight_text(text, fmt="html", section_limit=section_limit)


class DomainFormatter:
    """Base domain formatter for career tracks."""
    def __init__(self, target_role: str = ""):
        self.target_role = target_role.strip()

    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        return data

class QAFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior SDET & QA Automation Engineer"
        return data

class SoftwareEngineerFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior Software Engineer"
        return data

class DataEngineerFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior Data Engineer"
        return data

class DevOpsFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior DevOps & Cloud Engineer"
        return data

class CyberSecurityFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior Cyber Security Engineer"
        return data

class CloudFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior Cloud Architect & Engineer"
        return data

class AIEngineerFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior AI & Machine Learning Engineer"
        return data

class BusinessAnalystFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior Business Analyst"
        return data

class ProjectManagerFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior Technical Project Manager"
        return data

class SupportEngineerFormatter(DomainFormatter):
    def format(self, resume_data: dict) -> dict:
        data = dict(resume_data)
        if not data.get("target_role"):
            data["target_role"] = "Senior Application Support Engineer"
        return data

def get_domain_formatter(role_or_template: str) -> DomainFormatter:
    r = (role_or_template or "").lower()
    if "qa" in r or "sdet" in r or "test" in r:
        return QAFormatter(role_or_template)
    elif "data" in r:
        return DataEngineerFormatter(role_or_template)
    elif "devops" in r or "sre" in r:
        return DevOpsFormatter(role_or_template)
    elif "security" in r or "cyber" in r:
        return CyberSecurityFormatter(role_or_template)
    elif "cloud" in r:
        return CloudFormatter(role_or_template)
    elif "ai" in r or "machine" in r or "ml" in r:
        return AIEngineerFormatter(role_or_template)
    elif "business" in r or "analyst" in r:
        return BusinessAnalystFormatter(role_or_template)
    elif "project" in r or "pm" in r or "scrum" in r:
        return ProjectManagerFormatter(role_or_template)
    elif "support" in r:
        return SupportEngineerFormatter(role_or_template)
    else:
        return SoftwareEngineerFormatter(role_or_template)


class Exporter:
    @staticmethod
    def export_json(data: dict) -> str:
        return json.dumps(data, indent=2)

    @staticmethod
    def export_markdown(resume: dict) -> str:
        personal = resume.get("personal", {})
        md = []
        md.append(f"# {personal.get('first_name', '')} {personal.get('last_name', '')}".strip())
        md.append(f"**Email:** {personal.get('email', '')} | **Phone:** {personal.get('mobile', '')} | **Location:** {personal.get('current_location', '')}")
        
        social = resume.get("social_links", {})
        if isinstance(social, dict) and social.get("linkedin"):
            md.append(f"**LinkedIn:** {social.get('linkedin')}")
        md.append("\n---\n")
        
        summary = personal.get("summary") or personal.get("personal_summary")
        if summary:
            md.append("## Professional Summary")
            md.append(summary)
            md.append("\n")

        skills = resume.get("skills", [])
        if skills:
            md.append("## Technical Skills")
            md.append(", ".join(skills))
            md.append("\n")

        exp_list = resume.get("experience", [])
        if exp_list:
            md.append("## Work Experience")
            for exp in exp_list:
                comp = exp.get("company_name", "Company")
                title = exp.get("job_title", "Position")
                dates = f"{exp.get('join_date', '')} - {exp.get('end_date', 'Present')}"
                md.append(f"### {title} | {comp} ({dates})")
                desc = exp.get("description", "") or exp.get("details", "")
                if desc:
                    md.append(desc)
                md.append("")

        edu_list = resume.get("education", [])
        if edu_list:
            md.append("## Education")
            for edu in edu_list:
                md.append(f"- **{edu.get('degree', '')}** - {edu.get('institution', '')} ({edu.get('year', '')})")

        return "\n".join(md)

    @staticmethod
    def _escape_latex(val: Any) -> str:
        """Escape standard LaTeX special characters."""
        if val is None:
            return ""
        s = str(val).strip()
        if s.lower() in ["none", "null", "undefined"]:
            return ""
        s = s.replace('\\', '\\textbackslash ')
        for c in ['&', '%', '$', '#', '_', '{', '}']:
            s = s.replace(c, '\\' + c)
        s = s.replace('~', '\\textasciitilde ')
        s = s.replace('^', '\\textasciicircum ')
        return s
    @staticmethod
    def export_json(data: dict) -> str:
        return json.dumps(data, indent=2)

    @staticmethod
    def get_profile_keywords(resume_data: Optional[dict] = None) -> List[str]:
        highlighter = KeywordHighlighter(resume_data)
        return highlighter.keywords

    @staticmethod
    def fix_concatenated_words(text: str, keywords: Optional[List[str]] = None) -> str:
        """Fixes words glued together without spaces (e.g. EnhancedPlaywright -> Enhanced Playwright)."""
        if not text or not isinstance(text, str):
            return ""
            
        t = text
        # 1. Ensure spaces around LaTeX commands if present
        t = re.sub(r'([a-zA-Z0-9])\\textbf{', r'\1 \\textbf{', t)
        t = re.sub(r'}\\textbf{', r'} \\textbf{', t)
        t = re.sub(r'}([a-zA-Z0-9])', r'} \1', t)

        # Common known concatenated terms to split explicitly
        repl_map = {
            "EnhancedPlaywright": "Enhanced Playwright",
            "usingPlaywright": "using Playwright",
            "andGitHub": "and GitHub",
            "ValidatedUI": "Validated UI",
            "microservicesworkflows": "microservices workflows",
            "by60%through": "by 60% through",
            "withTeamCity": "with TeamCity",
            "CI/CDpipelines": "CI/CD pipelines",
            "usingJIRA": "using JIRA",
            "PerformedREST": "Performed REST",
            "AssuredAPI": "Assured API",
            "REST AssuredAPI": "REST Assured API",
            "frameworkfor": "framework for",
            "pipelinesusing": "pipelines using",
            "timeby60%through": "time by 60% through",
            "activitiesusingJIRA": "activities using JIRA",
            "systems.Mentored": "systems. Mentored",
            "execution.Mentored": "execution. Mentored"
        }
        for k, v in repl_map.items():
            t = t.replace(k, v)

        # 2. Dynamic regex split for glued keywords
        if not keywords:
            keywords = Exporter.get_profile_keywords()
            
        for kw in keywords:
            if not kw or len(kw) < 2:
                continue
            escaped_kw = re.escape(kw)
            # Split if lowercase letter immediately precedes keyword (e.g. usingPlaywright -> using Playwright)
            t = re.sub(r'([a-z])(' + escaped_kw + r')', r'\1 \2', t)
            # Split if keyword is immediately followed by lowercase word without space (e.g. Playwrightand -> Playwright and)
            t = re.sub(r'(' + escaped_kw + r')([a-z]{3,})', r'\1 \2', t)

        # 3. Numbers & percentage spacing (e.g. by60%through -> by 60% through)
        t = re.sub(r'([a-zA-Z])(\d+%)', r'\1 \2', t)
        t = re.sub(r'(\d+%)([a-zA-Z])', r'\1 \2', t)
        
        # 4. Clean duplicate spaces
        t = re.sub(r' +', ' ', t)
        return t.strip()

    @staticmethod
    def highlight_html_keywords(text: str, resume_data: Optional[dict] = None) -> str:
        highlighter = KeywordHighlighter(resume_data)
        return highlighter.highlight_html(text)

    @staticmethod
    def highlight_latex_keywords(text: str, resume_data: Optional[dict] = None) -> str:
        highlighter = KeywordHighlighter(resume_data)
        return highlighter.highlight_latex(text)

    @staticmethod
    def populate_latex_template(template_type: str, template_id: str, data: dict) -> str:
        """
        Reads a locally stored Overleaf-compatible LaTeX template and populates it with variables.
        template_type: 'resume' or 'coverletter'
        """
        template_id_clean = template_id.replace("-", "_")
        file_path = TEMPLATES_DIR / template_type / f"{template_id_clean}.tex"
        if not file_path.exists():
            # Fallback to professional.tex
            file_path = TEMPLATES_DIR / template_type / "professional.tex"
            if not file_path.exists():
                logger.error(f"Template file not found at {file_path}")
                return ""

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                template_content = f.read()
        except Exception as e:
            logger.error(f"Failed to read template {template_id}: {e}")
            return ""

        # Prepare LaTeX variables
        personal = data.get("personal", {})
        social = data.get("social_links", {})
        if not isinstance(social, dict):
            social = {}

        l_url = str(social.get("linkedin") or "").strip()
        if l_url == "None": l_url = ""
        g_url = str(social.get("github") or "").strip()
        if g_url == "None": g_url = ""
        p_url = str(social.get("portfolio") or "").strip()
        if p_url == "None": p_url = ""

        social_parts = []
        if l_url:
            social_parts.append(f"LinkedIn: {Exporter._escape_latex(l_url)}")
        if g_url:
            social_parts.append(f"GitHub: {Exporter._escape_latex(g_url)}")
        if p_url:
            social_parts.append(f"Portfolio: {Exporter._escape_latex(p_url)}")

        highlighter = KeywordHighlighter(resume_data=data)

        raw_summary = personal.get("summary") or personal.get("personal_summary") or ""
        summary_escaped = Exporter._escape_latex(raw_summary)
        summary_highlighted = highlighter.highlight_latex(summary_escaped, section_limit=4)

        replacements = {
            "first_name": Exporter._escape_latex(personal.get("first_name") or "Candidate"),
            "last_name": Exporter._escape_latex(personal.get("last_name") or ""),
            "email": Exporter._escape_latex(personal.get("email") or ""),
            "mobile": Exporter._escape_latex(personal.get("mobile") or ""),
            "current_location": Exporter._escape_latex(personal.get("current_location") or ""),
            "linkedin": Exporter._escape_latex(l_url),
            "github": Exporter._escape_latex(g_url),
            "portfolio": Exporter._escape_latex(p_url),
            "social_line": " \\quad|\\quad ".join(social_parts),
            "summary": summary_highlighted or "",
            "skills": Exporter._escape_latex(", ".join(data.get("skills") or [])),
        }

        # Determine target role subtitle
        primary_title = data.get("target_role", "")
        if not primary_title and data.get("experience"):
            exps = data.get("experience", [])
            if isinstance(exps, list) and len(exps) > 0:
                primary_title = exps[0].get("job_title", "")
        if not primary_title and data.get("preferred_roles"):
            roles = data.get("preferred_roles", "")
            if isinstance(roles, list) and len(roles) > 0:
                primary_title = roles[0]
            elif isinstance(roles, str):
                primary_title = roles.split(",")[0].strip()
        if not primary_title:
            t_id = template_id_clean.lower()
            if "qa_automation" in t_id:
                primary_title = "Senior QA Automation Engineer / SDET"
            elif "software_engineer" in t_id:
                primary_title = "Senior Software Engineer"
            elif "data_engineer" in t_id:
                primary_title = "Senior Data Engineer"
            elif "security_engineer" in t_id:
                primary_title = "Senior Security Engineer"
            else:
                primary_title = "Senior SDET & QA Automation Engineer"

        replacements["target_role"] = Exporter._escape_latex(primary_title)

        # Build Experience block with \job command & keyword auto-bolding (FIRST occurrence only)
        exp_lines = []
        raw_exps = data.get("experience", [])
        if isinstance(raw_exps, dict):
            raw_exps = data.get("work_experiences", []) or []
        elif not isinstance(raw_exps, list):
            raw_exps = []
        for exp in raw_exps:
            if not isinstance(exp, dict):
                continue
            title = Exporter._escape_latex(exp.get("job_title", ""))
            comp = Exporter._escape_latex(exp.get("company_name", ""))
            dates = Exporter._escape_latex(f"{exp.get('join_date', '')} -- {exp.get('end_date', 'Present')}")
            desc = exp.get("description", "") or exp.get("details", "")
            
            client_dom = []
            bullets = []
            if desc:
                for line in desc.split("\n"):
                    b_clean = line.strip()
                    if b_clean.startswith("Client:"):
                        client_dom.append(Exporter._escape_latex(b_clean.replace("Client:", "").strip()))
                    elif b_clean.startswith("Domain:"):
                        client_dom.append(Exporter._escape_latex(b_clean.replace("Domain:", "").strip()))
                    elif b_clean:
                        b_clean = re.sub(r'^[\?\-\•\–\*\s\|]+', '', b_clean).strip()
                        if b_clean:
                            b_escaped = Exporter._escape_latex(b_clean)
                            b_bolded = highlighter.highlight_latex(b_escaped)
                            bullets.append(f"\\item {b_bolded}")

            sub_str = " --- ".join(client_dom) if client_dom else "Enterprise Architecture"
            exp_lines.append(f"\\job\n{{{title}}}\n{{{comp}}}\n{{{sub_str}}}\n{{{dates}}}")
            if bullets:
                exp_lines.append("\\vspace{2pt}\n\\begin{itemize}")
                exp_lines.extend(bullets)
                exp_lines.append("\\end{itemize}")
            exp_lines.append("\\vspace{4pt}")
        replacements["experience"] = "\n".join(exp_lines)

        # Build Projects block (unbolded keyword matching)
        proj_lines = []
        for proj in data.get("projects", []):
            name = Exporter._escape_latex(proj.get("name", ""))
            role = Exporter._escape_latex(proj.get("role", ""))
            desc = Exporter._escape_latex(proj.get("description", ""))
            proj_lines.append(f"\\project{{{name}}}{{{role}}}{{{desc}}}")
        replacements["projects"] = "\n".join(proj_lines)

        # Build Education block
        edu_lines = []
        for edu in data.get("education", []):
            degree = Exporter._escape_latex(edu.get("degree", ""))
            stream = Exporter._escape_latex(edu.get("stream", ""))
            inst = Exporter._escape_latex(edu.get("institution", ""))
            yr = Exporter._escape_latex(edu.get("duration", edu.get("year", "")))
            deg_title = f"{degree}"
            if stream:
                deg_title += f" --- {stream}"
            edu_lines.append(f"\\begin{{tabularx}}{{\\linewidth}}{{@{{}}X r@{{}}}}\n\\textbf{{{deg_title}}} &\n\\textbf{{{yr}}}\n\\end{{tabularx}}\n\\textit{{{inst}}}\n\\vspace{{3pt}}")
        replacements["education"] = "\n".join(edu_lines)

        # Format languages with proficiency
        langs = data.get("languages", [])
        if isinstance(langs, list):
            lang_strs = []
            for l in langs:
                if isinstance(l, dict):
                    lang_name = Exporter._escape_latex(l.get('language', ''))
                    prof = Exporter._escape_latex(l.get('proficiency', ''))
                    if lang_name:
                        lang_strs.append(f"{lang_name} --- {prof}" if prof else lang_name)
                else:
                    lang_strs.append(Exporter._escape_latex(str(l)))
            replacements["languages"] = " \\quad\\textbar\\quad ".join(lang_strs)
        else:
            replacements["languages"] = Exporter._escape_latex(str(langs))

        # Format skills category blocks with tabularx alignment (Unbolded skills list)
        skill_cats = data.get("skill_categories", [])
        if skill_cats and isinstance(skill_cats, list):
            cat_strs = []
            for c in skill_cats:
                name_val = c.get("category_name")
                skills_val = c.get("skills")
                if not name_val or not skills_val:
                    continue
                name_clean = Exporter._escape_latex(name_val)
                skills_clean = Exporter._escape_latex(skills_val)
                if name_clean and skills_clean:
                    cat_strs.append(f"{name_clean} &\n{skills_clean}\n\\\\")
            if cat_strs:
                replacements["skills"] = "\\renewcommand{\\arraystretch}{1.16}\n\\begin{tabularx}{\\linewidth}{@{}>{\\bfseries}l X@{}}\n" + "\n\n".join(cat_strs) + "\n\\end{tabularx}"
            else:
                raw_skills = [s for s in data.get("skills", []) if s and str(s).strip().lower() not in ["none", "null"]]
                replacements["skills"] = Exporter._escape_latex(", ".join(raw_skills))
        else:
            raw_skills = [s for s in data.get("skills", []) if s and str(s).strip().lower() not in ["none", "null"]]
            replacements["skills"] = Exporter._escape_latex(", ".join(raw_skills))

        # Format certifications in multicols
        certs = data.get("certifications", [])
        if isinstance(certs, list):
            cert_strs = []
            for c in certs:
                if isinstance(c, dict):
                    name = Exporter._escape_latex(c.get("name", ""))
                    issuer = Exporter._escape_latex(c.get("issuer", ""))
                    yr = Exporter._escape_latex(c.get("year", ""))
                    str_item = f"\\item {name}"
                    if issuer:
                        str_item += f" --- \\textit{{{issuer}}}"
                    if yr:
                        str_item += f" ({yr})"
                    cert_strs.append(str_item)
                else:
                    c_clean = Exporter._escape_latex(str(c))
                    if c_clean:
                        cert_strs.append(f"\\item {c_clean}")
            if cert_strs:
                replacements["certifications"] = "\\begin{multicols}{2}\n\\begin{itemize}\n" + "\n".join(cert_strs) + "\n\\end{itemize}\n\\end{multicols}"
            else:
                replacements["certifications"] = ""
        else:
            replacements["certifications"] = Exporter._escape_latex(str(certs))
        replacements["notes"] = Exporter._escape_latex(data.get("notes") or "")
        replacements["achievements"] = Exporter._escape_latex(", ".join(data.get("achievements") or []))
        
        # Cover letter specific
        replacements["company_name"] = Exporter._escape_latex(data.get("company_name") or "")
        replacements["job_title"] = Exporter._escape_latex(data.get("job_title") or "")
        replacements["letter_content"] = Exporter._escape_latex(data.get("letter_content") or "")

        # Replace placeholders in LaTeX file: ((key))
        if template_type == "coverletter":
            for key, val in replacements.items():
                str_val = str(val) if val is not None else ""
                template_content = template_content.replace(f"(({key}))", str_val)
            return template_content

        # Strip empty social placeholders from template headers cleanly
        if not p_url:
            template_content = re.sub(r'\|\s*Portfolio:\s*\(\(portfolio\)\)', '', template_content)
            template_content = re.sub(r'Portfolio:\s*\(\(portfolio\)\)\s*\|?', '', template_content)
        if not g_url:
            template_content = re.sub(r'\|\s*GitHub:\s*\(\(github\)\)', '', template_content)
            template_content = re.sub(r'GitHub:\s*\(\(github\)\)\s*\|?', '', template_content)
        if not l_url:
            template_content = re.sub(r'\|\s*LinkedIn:\s*\(\(linkedin\)\)', '', template_content)
            template_content = re.sub(r'LinkedIn:\s*\(\(linkedin\)\)\s*\|?', '', template_content)

        # Replace remaining placeholders
        for key, val in replacements.items():
            str_val = str(val) if val is not None else ""
            template_content = template_content.replace(f"(({key}))", str_val)

        # Resume Dynamic Section Mapping Engine
        header_end_idx = template_content.find("\\section{")
        if header_end_idx != -1:
            header = template_content[:header_end_idx]
        else:
            header = template_content

        # Default priorities/weights
        weights = {
            "summary": 100,
            "skills": 90,
            "experience": 80,
            "projects": 70,
            "education": 60,
            "certifications": 50,
            "achievements": 40,
            "languages": 30
        }

        # Override based on strategy/template ID
        t_id = template_id_clean.lower()
        if "qa_automation" in t_id:
            weights = {
                "summary": 100,
                "skills": 95,
                "experience": 90,
                "certifications": 85,
                "projects": 75,
                "education": 60,
                "achievements": 50,
                "languages": 20
            }
        elif "software_engineer" in t_id:
            weights = {
                "summary": 100,
                "experience": 95,
                "skills": 90,
                "projects": 85,
                "education": 70,
                "certifications": 50,
                "achievements": 60,
                "languages": 30
            }
        elif "security_engineer" in t_id:
            weights = {
                "summary": 100,
                "skills": 95,
                "experience": 90,
                "certifications": 85,
                "projects": 80,
                "education": 60,
                "achievements": 40,
                "languages": 20
            }
        elif "data_engineer" in t_id:
            weights = {
                "summary": 100,
                "skills": 95,
                "experience": 90,
                "projects": 85,
                "education": 70,
                "certifications": 60,
                "achievements": 40,
                "languages": 20
            }
        elif "corporate" in t_id:
            weights = {
                "summary": 100,
                "experience": 95,
                "education": 85,
                "skills": 80,
                "certifications": 70,
                "achievements": 60,
                "projects": 40,
                "languages": 30
            }
        elif "one_page" in t_id:
            weights = {
                "summary": 100,
                "skills": 95,
                "experience": 90,
                "education": 80,
                "projects": 0,
                "certifications": 0,
                "achievements": 0,
                "languages": 0
            }

        # Generate body sections dynamically in descending priority order
        section_blocks = []
        for sec, weight in sorted(weights.items(), key=lambda x: x[1], reverse=True):
            if weight <= 0:
                continue

            # Contextual section titles by template strategy
            title = sec.capitalize()
            if sec == "summary":
                title = "Executive Summary" if "corporate" in t_id else "Professional Summary"
            elif sec == "skills":
                title = "Core Competencies" if "corporate" in t_id else "Technical Skills"
            elif sec == "experience":
                title = "Leadership Experience" if "corporate" in t_id else "Work Experience"
            elif sec == "projects":
                title = "Selected Projects"
            elif sec == "certifications":
                title = "Professional Certifications"
            elif sec == "achievements":
                title = "Key Achievements"
            elif sec == "languages":
                title = "Languages"

            sec_content = str(replacements.get(sec) or "")
            if sec_content.strip():
                block = f"\\section{{{title}}}\n{sec_content}\n"
                section_blocks.append(block)

        # Assemble new dynamically sorted LaTeX source document
        template_content = header + "\n".join(section_blocks) + "\n\\end{document}"

        # Replace header global metadata tags
        for key in ["first_name", "last_name", "email", "mobile", "current_location", "linkedin", "github", "portfolio", "target_role", "social_line"]:
            template_content = template_content.replace(f"(({key}))", str(replacements.get(key) or ""))

        return template_content

    @staticmethod
    def compile_pdf_from_latex(latex_source: str, resume_data: Optional[dict] = None, is_cover_letter: bool = False) -> bytes:
        """
        Compiles LaTeX source into PDF bytes using pdflatex.
        Falls back to direct FPDF2 builder matching reference template layout.
        """
        # Try pdflatex subprocess compile if installed
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                tex_path = os.path.join(tmpdir, "resume.tex")
                with open(tex_path, "w", encoding="utf-8") as f:
                    f.write(latex_source)
                
                result = subprocess.run(
                    ["pdflatex", "-interaction=nonstopmode", "-no-shell-escape", "resume.tex"],
                    cwd=tmpdir,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=15
                )
                
                pdf_path = os.path.join(tmpdir, "resume.pdf")
                if os.path.exists(pdf_path):
                    with open(pdf_path, "rb") as f:
                        return f.read()
        except Exception as e:
            logger.warning(f"Native LaTeX compilation bypassed/failed: {e}. Falling back to FPDF2 builder.")

        # Fallback to pristine direct PDF rendering matching reference layout
        return Exporter.render_latex_fallback_pdf(latex_source, resume_data=resume_data, is_cover_letter=is_cover_letter)

    @staticmethod
    def _clean_fpdf_text(text: Any) -> str:
        if text is None:
            return ""
        text_str = str(text)
        replacements = {
            "\u2022": "-",   # bullet •
            "\u2013": "-",   # en dash –
            "\u2014": "-",   # em dash —
            "\u2019": "'",   # right single quote ’
            "\u2018": "'",   # left single quote ‘
            "\u201c": '"',   # left double quote “
            "\u201d": '"',   # right double quote ”
            "\u00a0": " ",   # non-breaking space
            "\u200b": "",    # zero-width space
            "\u2026": "...", # horizontal ellipsis …
        }
        for orig, repl in replacements.items():
            text_str = text_str.replace(orig, repl)
        return text_str.encode("latin-1", "replace").decode("latin-1")

    @staticmethod
    def render_latex_fallback_pdf(latex_source: str, resume_data: Optional[dict] = None, is_cover_letter: bool = False) -> bytes:
        """Renders a clean, highly polished, perfectly aligned single-page ATS PDF matching reference layout."""
        from fpdf import FPDF
        from datetime import datetime
        
        pdf = FPDF(format='a4', unit='mm')
        pdf.set_margins(12, 10, 12)
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=10)

        clean = Exporter._clean_fpdf_text

        # Palette & Styles
        NAVY = (26, 78, 140)      # #1A4E8C
        DARK_TEXT = (33, 37, 41)  # #212529
        MUTED_TEXT = (85, 85, 85) # #555555
        LINE_COLOR = (26, 78, 140)

        if is_cover_letter:
            personal = resume_data.get("personal", {}) if (resume_data and isinstance(resume_data, dict)) else {}
            first = personal.get("first_name", "").strip()
            last = personal.get("last_name", "").strip()
            full_name = f"{first} {last}".strip().upper() or "CANDIDATE"
            
            location = personal.get("current_location") or "Chennai, India"
            mobile = personal.get("mobile") or ""
            email = personal.get("email") or ""
            
            # Header
            pdf.set_font('Helvetica', 'B', 16)
            pdf.set_text_color(*NAVY)
            pdf.cell(0, 6, clean(full_name), new_x="LMARGIN", new_y="NEXT", align='C')
            pdf.ln(1)
            
            # Contact Line
            contact_parts = [p for p in [location, mobile, email] if p]
            if contact_parts:
                pdf.set_font('Helvetica', '', 8.5)
                pdf.set_text_color(*MUTED_TEXT)
                pdf.cell(0, 3.8, clean("  |  ".join(contact_parts)), new_x="LMARGIN", new_y="NEXT", align='C')
            pdf.ln(5)
            
            # Divider Line
            pdf.set_draw_color(*LINE_COLOR)
            pdf.set_line_width(0.4)
            pdf.line(12, pdf.get_y(), 198, pdf.get_y())
            pdf.ln(6)
            
            # Date
            pdf.set_font('Helvetica', '', 9.5)
            pdf.set_text_color(*DARK_TEXT)
            pdf.cell(0, 4.5, clean(datetime.now().strftime("%B %d, %Y")), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)
            
            # To Address
            pdf.set_font('Helvetica', 'B', 9.5)
            pdf.cell(0, 4.5, "To,", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font('Helvetica', '', 9.5)
            company_name = resume_data.get("company_name") or "Hiring Manager"
            pdf.cell(0, 4.5, "Hiring Manager / Recruitment Team", new_x="LMARGIN", new_y="NEXT")
            pdf.cell(0, 4.5, clean(company_name), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(4)
            
            # Subject
            job_title = resume_data.get("job_title") or ""
            if job_title:
                pdf.set_font('Helvetica', 'B', 9.5)
                pdf.cell(0, 4.5, clean(f"Subject: Application for the position of {job_title}"), new_x="LMARGIN", new_y="NEXT")
                pdf.ln(4)
            
            # Salutation
            pdf.set_font('Helvetica', '', 9.5)
            pdf.cell(0, 4.5, "Dear Hiring Manager,", new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)
            
            # Letter Content
            content = resume_data.get("letter_content") or ""
            pdf.set_font('Helvetica', '', 9.5)
            pdf.multi_cell(0, 5, clean(content))
            pdf.ln(8)
            
            # Sign off
            pdf.cell(0, 4.5, "Sincerely,", new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)
            pdf.set_font('Helvetica', 'B', 9.5)
            pdf.cell(0, 4.5, clean(f"{first} {last}".strip() or "Candidate"), new_x="LMARGIN", new_y="NEXT")
            return bytes(pdf.output())

        if not is_cover_letter:
            if not isinstance(resume_data, dict):
                resume_data = {}
            personal = resume_data.get("personal", {}) if isinstance(resume_data, dict) else {}
            if not isinstance(personal, dict):
                personal = {}
            first = personal.get("first_name", "").strip()
            last = personal.get("last_name", "").strip()
            full_name = f"{first} {last}".strip().upper() or "CANDIDATE RESUME"
            
            target_role = resume_data.get("target_role") or "SDET | QA Automation Engineer | API & UI Test Automation"
            location = personal.get("current_location") or "Chennai, India"
            mobile = personal.get("mobile") or ""
            email = personal.get("email") or ""
            social = resume_data.get("social_links", {})
            linkedin = social.get("linkedin") or personal.get("linkedin") or ""
            github = social.get("github") or personal.get("github") or ""
            notes = resume_data.get("notes") or ""

            # 1. Candidate Name Header
            pdf.set_font('Helvetica', 'B', 16)
            pdf.set_text_color(*NAVY)
            pdf.cell(0, 6, clean(full_name), new_x="LMARGIN", new_y="NEXT", align='C')
            pdf.ln(1)

            # 2. Target Role Subtitle
            pdf.set_font('Helvetica', 'B', 9.5)
            pdf.set_text_color(*DARK_TEXT)
            pdf.cell(0, 4.5, clean(target_role), new_x="LMARGIN", new_y="NEXT", align='C')
            pdf.ln(1)

            # 3. Contact Line
            contact_parts = [p for p in [location, mobile, email] if p]
            if contact_parts:
                pdf.set_font('Helvetica', '', 8.5)
                pdf.set_text_color(*MUTED_TEXT)
                pdf.cell(0, 3.8, clean("  |  ".join(contact_parts)), new_x="LMARGIN", new_y="NEXT", align='C')

            # 4. Social Links
            social_parts = []
            if linkedin: social_parts.append(f"linkedin.com/in/{linkedin.split('/')[-1] if '/' in linkedin else linkedin}")
            if github: social_parts.append(f"github.com/{github.split('/')[-1] if '/' in github else github}")
            if social_parts:
                pdf.set_font('Helvetica', '', 8.5)
                pdf.set_text_color(*MUTED_TEXT)
                pdf.cell(0, 3.8, clean("  |  ".join(social_parts)), new_x="LMARGIN", new_y="NEXT", align='C')

            # 5. Notes / Relocation
            if notes:
                pdf.set_font('Helvetica', 'I', 8)
                pdf.set_text_color(*MUTED_TEXT)
                pdf.cell(0, 3.8, clean(notes), new_x="LMARGIN", new_y="NEXT", align='C')

            pdf.ln(2)

            def add_section_header(title_text: str):
                if pdf.get_y() > 265:
                    pdf.add_page()
                pdf.set_font('Helvetica', 'B', 10)
                pdf.set_text_color(*NAVY)
                pdf.cell(0, 4.5, clean(title_text), new_x="LMARGIN", new_y="NEXT", align='L')
                pdf.set_draw_color(*LINE_COLOR)
                pdf.set_line_width(0.35)
                pdf.line(12, pdf.get_y(), 198, pdf.get_y())
                pdf.ln(2)

            highlighter = KeywordHighlighter(resume_data=resume_data)

            # --- Professional Summary ---
            summary = personal.get("summary") or personal.get("personal_summary")
            if summary:
                add_section_header("Professional Summary")
                pdf.set_font('Helvetica', '', 8.5)
                pdf.set_text_color(*DARK_TEXT)
                pdf.set_x(12)
                summary_fixed = highlighter.highlight_html(summary.strip(), section_limit=4)
                pdf.write_html(f'<font font="Helvetica" size="8.5" color="#212529">{clean(summary_fixed)}</font>')
                pdf.ln(3)

            # --- Professional Experience ---
            raw_exps = resume_data.get("experience", [])
            if isinstance(raw_exps, dict):
                raw_exps = resume_data.get("work_experiences", []) or []
            elif not isinstance(raw_exps, list):
                raw_exps = []
            if raw_exps:
                add_section_header("Professional Experience")
                for exp in raw_exps:
                    if not isinstance(exp, dict):
                        continue
                    title = Exporter.fix_concatenated_words(exp.get("job_title", ""))
                    comp = Exporter.fix_concatenated_words(exp.get("company_name", ""))
                    dates = f"{exp.get('join_date', '')} - {exp.get('end_date', 'Present')}"
                    
                    # Row 1: Title & Dates
                    pdf.set_font('Helvetica', 'B', 9)
                    pdf.set_text_color(*DARK_TEXT)
                    pdf.set_x(12)
                    date_w = pdf.get_string_width(dates) + 4
                    pdf.cell(pdf.epw - date_w, 4.2, clean(title), align='L')
                    pdf.set_font('Helvetica', 'B', 8.5)
                    pdf.cell(0, 4.2, clean(dates), align='R', new_x="LMARGIN", new_y="NEXT")

                    # Row 2: Company & Domain
                    bullets = []
                    sub_parts = [comp]
                    desc = exp.get("description", "") or exp.get("details", "")
                    if desc:
                        for line in desc.split("\n"):
                            b_clean = line.strip()
                            if b_clean.startswith("Client:"):
                                sub_parts.append(Exporter.fix_concatenated_words(b_clean.replace("Client:", "").strip()))
                            elif b_clean.startswith("Domain:"):
                                sub_parts.append(Exporter.fix_concatenated_words(b_clean.replace("Domain:", "").strip()))
                            elif b_clean:
                                b_clean = re.sub(r'^[\?\-\•\–\*\s\|]+', '', b_clean).strip()
                                if b_clean:
                                    bullets.append(b_clean)

                    sub_line = " | ".join([p for p in sub_parts if p])
                    if sub_line:
                        pdf.set_font('Helvetica', 'I', 8.5)
                        pdf.set_text_color(70, 75, 85)
                        pdf.cell(0, 3.8, clean(sub_line), new_x="LMARGIN", new_y="NEXT", align='L')

                    # Bullets
                    pdf.set_font('Helvetica', '', 8.5)
                    pdf.set_text_color(*DARK_TEXT)
                    for bullet in bullets:
                        pdf.set_x(15)
                        bullet_html = highlighter.highlight_html(bullet, section_limit=11)
                        pdf.write_html(f'<font font="Helvetica" size="8.5" color="#212529">-  {clean(bullet_html)}</font>')
                        pdf.ln(1)
                    pdf.ln(2)

            # --- Technical Skills ---
            skill_cats = resume_data.get("skill_categories", [])
            raw_skills = resume_data.get("skills", [])
            if skill_cats or raw_skills:
                add_section_header("Technical Skills")
                if skill_cats and isinstance(skill_cats, list):
                    for c_item in skill_cats:
                        cat_n = c_item.get("category_name")
                        cat_s = c_item.get("skills")
                        if cat_n and cat_s and str(cat_n).lower() not in ["none", "null"]:
                            pdf.set_font('Helvetica', 'B', 8.5)
                            pdf.set_text_color(*DARK_TEXT)
                            pdf.set_x(12)
                            cat_n_clean = Exporter.fix_concatenated_words(str(cat_n).strip())
                            pdf.cell(38, 3.8, clean(cat_n_clean), align='L')
                            pdf.set_font('Helvetica', '', 8.5)
                            pdf.set_x(50)
                            cat_s_clean = Exporter.fix_concatenated_words(str(cat_s).strip())
                            pdf.multi_cell(pdf.epw - 38, 3.8, clean(cat_s_clean), border=0, align='L')
                elif raw_skills:
                    pdf.set_font('Helvetica', '', 8.5)
                    pdf.set_text_color(*DARK_TEXT)
                    pdf.set_x(12)
                    raw_skills_clean = [Exporter.fix_concatenated_words(str(s)) for s in raw_skills]
                    pdf.multi_cell(pdf.epw, 3.8, clean(", ".join(raw_skills_clean)), border=0, align='L')
                pdf.ln(2)

            # --- Certifications ---
            certs = resume_data.get("certifications", [])
            if certs:
                add_section_header("Certifications")
                pdf.set_font('Helvetica', '', 8.5)
                pdf.set_text_color(*DARK_TEXT)
                for c_item in certs:
                    if isinstance(c_item, dict):
                        name = c_item.get("name", "")
                        issuer = c_item.get("issuer", "")
                        yr = c_item.get("year", "")
                        str_item = f"-  {name}"
                        if issuer: str_item += f" - {issuer}"
                        if yr: str_item += f" ({yr})"
                    else:
                        str_item = f"-  {str(c_item)}"
                    if str_item.strip() != "-":
                        pdf.set_x(15)
                        pdf.multi_cell(pdf.epw - 3, 3.6, clean(str_item), border=0, align='L')
                pdf.ln(2)

            # --- Education ---
            edus = resume_data.get("education", [])
            if edus:
                add_section_header("Education")
                for edu in edus:
                    deg = edu.get("degree", "")
                    stream = edu.get("stream", "")
                    inst = edu.get("institution", "")
                    yr = edu.get("duration") or edu.get("year", "")
                    
                    deg_title = deg
                    if stream: deg_title += f" -- {stream}"
                    
                    pdf.set_font('Helvetica', 'B', 8.5)
                    pdf.set_text_color(*DARK_TEXT)
                    pdf.set_x(12)
                    yr_w = pdf.get_string_width(clean(yr)) + 4 if yr else 0
                    pdf.cell(pdf.epw - yr_w, 4, clean(deg_title), align='L')
                    if yr:
                        pdf.cell(0, 4, clean(yr), align='R', new_x="LMARGIN", new_y="NEXT")
                    else:
                        pdf.ln(4)
                    if inst:
                        pdf.set_font('Helvetica', 'I', 8.5)
                        pdf.set_text_color(70, 75, 85)
                        pdf.cell(0, 3.8, clean(inst), new_x="LMARGIN", new_y="NEXT", align='L')
                pdf.ln(2)

            # --- Languages ---
            langs = resume_data.get("languages", [])
            if langs:
                add_section_header("Languages")
                pdf.set_font('Helvetica', '', 8.5)
                pdf.set_text_color(*DARK_TEXT)
                lang_items = []
                for l in langs:
                    if isinstance(l, dict):
                        name = l.get("language", "")
                        prof = l.get("proficiency", "")
                        lang_items.append(f"{name} -- {prof}" if prof else name)
                    else:
                        lang_items.append(str(l))
                pdf.set_x(12)
                pdf.multi_cell(pdf.epw, 3.8, clean("    |    ".join(lang_items)), border=0, align='L')

            return bytes(pdf.output())

        # Fallback string cleaner for raw latex string input
        def clean_raw(t: str) -> str:
            if not t: return ""
            t = re.sub(r'\\textbar\\|\\textbar|\textbar', ' | ', t)
            t = re.sub(r'\\quad|\\qquad|\\hfill|\\hline|\\titlerule', ' ', t)
            t = re.sub(r'\\vspace{[^}]*}|\\hspace{[^}]*}', '', t)
            t = re.sub(r'\\color{[^}]*}|\\definecolor{[^}]*}', '', t)
            t = re.sub(r'\\rule{[^}]*}{[^}]*}', '', t)
            t = re.sub(r'\\renewcommand{[^}]*}{[^}]*}', '', t)
            t = re.sub(r'\\begin{[^}]+}(?:\[[^\]]*\])?', '', t)
            t = re.sub(r'\\end{[^}]+}', '', t)
            t = re.sub(r'\\textbf{([^}]*)}', r' \1 ', t)
            t = re.sub(r'\\textit{([^}]*)}', r' \1 ', t)
            t = re.sub(r'\\Huge|\\LARGE|\\Large|\\large|\\small|\\footnotesize|\\scriptsize|\\bfseries|\\noindent|\\job|\\project', '', t)
            t = t.replace(r'\&', '&').replace(r'\_', '_').replace(r'\$', '$')
            t = t.replace(r'\#', '#').replace(r'\%', '%').replace(r'\{', '{').replace(r'\}', '}')
            t = t.replace(r'\textbackslash', '\\').replace(r'\textasciitilde', '~').replace(r'\textasciicircum', '^')
            t = re.sub(r'</?[^>]+>', '', t)
            t = t.replace('{', '').replace('}', '').replace('\\', '')
            t = Exporter.fix_concatenated_words(t)
            t = re.sub(r'\s+', ' ', t)
            return t.strip().encode('latin-1', 'replace').decode('latin-1')

        # Clean latex string fallback
        sections = re.split(r'\\section{([^}]+)}', latex_source)
        pdf.set_font('Helvetica', 'B', 15)
        pdf.set_text_color(*NAVY)
        pdf.cell(0, 6, "MUKESH M", new_x="LMARGIN", new_y="NEXT", align='C')
        pdf.ln(2)

        if len(sections) > 1:
            for idx in range(1, len(sections), 2):
                sec_title = clean_raw(sections[idx])
                sec_body = sections[idx+1]
                pdf.set_font('Helvetica', 'B', 10)
                pdf.set_text_color(*NAVY)
                pdf.cell(0, 4.5, sec_title, new_x="LMARGIN", new_y="NEXT", align='L')
                pdf.set_draw_color(*LINE_COLOR)
                pdf.set_line_width(0.35)
                pdf.line(12, pdf.get_y(), 198, pdf.get_y())
                pdf.ln(2)
                
                pdf.set_font('Helvetica', '', 8.5)
                pdf.set_text_color(*DARK_TEXT)
                clean_b = clean_raw(sec_body)
                if clean_b:
                    pdf.set_x(12)
                    pdf.multi_cell(pdf.epw, 3.8, clean_b, border=0, align='L')
                pdf.ln(2)

        return bytes(pdf.output())

    @staticmethod
    def generate_pdf_bytes(resume: dict) -> bytes:
        """Overloaded helper to match old Exporter signature, compiling professional.tex."""
        latex_source = Exporter.populate_latex_template("resume", "professional", resume)
        return Exporter.compile_pdf_from_latex(latex_source, resume_data=resume)

    @staticmethod
    def generate_docx_bytes(resume: dict) -> bytes:
        """Generates standard Microsoft Word .docx format bytes."""
        try:
            from docx import Document
            import io
            doc = Document()
            personal = resume.get("personal", {})
            doc.add_heading(f"{personal.get('first_name', '')} {personal.get('last_name', '')}".strip(), 0)
            doc.add_paragraph(f"{personal.get('email', '')} | {personal.get('mobile', '')} | {personal.get('current_location', '')}")
            
            summary = personal.get("summary") or personal.get("personal_summary")
            if summary:
                doc.add_heading("Professional Summary", level=1)
                doc.add_paragraph(summary)

            skills = resume.get("skills", [])
            if skills:
                doc.add_heading("Technical Skills", level=1)
                doc.add_paragraph(", ".join(skills))

            exp_list = resume.get("experience", [])
            if exp_list:
                doc.add_heading("Work Experience", level=1)
                for exp in exp_list:
                    p = doc.add_paragraph()
                    p.add_run(f"{exp.get('job_title', '')} at {exp.get('company_name', '')} ").bold = True
                    p.add_run(f"({exp.get('join_date', '')} - {exp.get('end_date', 'Present')})").italic = True
                    desc = exp.get("description", "") or exp.get("details", "")
                    if desc:
                        for line in desc.split("\n"):
                            if line.strip():
                                doc.add_paragraph(line.strip(), style='List Bullet')

            buffer = io.BytesIO()
            doc.save(buffer)
            data = buffer.getvalue()
            buffer.close()
            return data
        except Exception as e:
            return Exporter.export_markdown(resume).encode("utf-8")
