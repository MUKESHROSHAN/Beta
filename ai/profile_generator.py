import os
import json
import requests
from typing import Dict, Any, List
from loguru import logger
from openai import AsyncOpenAI

from utils.helpers import is_valid_api_key

class ProfileGenerator:
    def __init__(self, settings: Dict[str, Any], resume_profile: Dict[str, Any]):
        self.settings = settings
        self.resume_profile = resume_profile
        self.provider = settings.get("ai_provider", "gemini").lower()
        self.model = settings.get("ai_model", "gemini-3.5-flash")
        self.openai_key = settings.get("openai_api_key") or os.getenv("OPENAI_API_KEY")
        self.gemini_key = settings.get("gemini_api_key") or os.getenv("GEMINI_API_KEY")
        
    async def call_llm(self, prompt: str, feature_name: str = "profile_generator") -> str:
        """Helper to invoke selected LLM provider or return empty string on error."""
        from ai.ai_service import AIService
        user_id = self.settings.get("user_id") or 1
        return await AIService.call_llm(user_id=user_id, prompt=prompt, feature_name=feature_name)

    async def _call_llm_safe(self, prompt: str, feature_name: str) -> str:
        import inspect
        try:
            sig = inspect.signature(self.call_llm)
            params = list(sig.parameters.values())
            param_names = [p.name for p in params if p.name != 'self']
            if len(param_names) >= 2 or any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params):
                return await self.call_llm(prompt, feature_name)
        except Exception:
            pass
        return await self.call_llm(prompt)

    async def generate_profile_headline(self) -> str:
        """Generate a professional, high-impact profile headline based on candidate's profile."""
        personal = self.resume_profile.get("personal", {})
        experience = self.resume_profile.get("experience", {})
        skills = self.resume_profile.get("skills", [])
        roles = self.resume_profile.get("job_preferences", {}).get("roles", [])
        
        prompt = f"""
        Generate a professional, punchy, single-line profile headline (maximum 12 words) for a candidate with the following details:
        Name: {personal.get("first_name")}
        Preferred Roles: {", ".join(roles)}
        Years of Experience: {experience.get("years")} years
        Top Skills: {", ".join(skills[:5])}
        
        Example format: "Senior SDET | 4+ Yrs | QA Test Automation Frameworks Architect (Playwright & Python)"
        Return ONLY the headline text. Do not wrap in quotes or markdown.
        """
        
        headline = await self._call_llm_safe(prompt, "profile_headline")
        if headline:
            return headline
            
        # Local Heuristic Fallback
        logger.info("Using local fallback for profile headline.")
        primary_role = roles[0] if roles else "SDET"
        skills_str = " & ".join(skills[:3])
        return f"Senior {primary_role} | {experience.get('years', 4)}+ Years Experience | Expert in {skills_str}"

    async def generate_professional_summary(self) -> str:
        """Generate a concise professional summary paragraph."""
        personal = self.resume_profile.get("personal", {})
        experience = self.resume_profile.get("experience", {})
        skills = self.resume_profile.get("skills", [])[:10]  # Limit to top 10 skills
        roles = self.resume_profile.get("job_preferences", {}).get("roles", [])
        
        prompt = f"""
        Generate a professional summary paragraph (maximum 100 words) highlighting the candidate's career.
        Preferred Roles: {", ".join(roles)}
        Experience: {experience.get("years")} years
        Core Technical Skills: {", ".join(skills)}
        Current Location: {personal.get("current_location")}
        
        Return ONLY the summary paragraph. Do not wrap in markdown or quotes.
        """
        
        summary = await self._call_llm_safe(prompt, "profile_summary")
        if summary:
            return summary
            
        # Local Heuristic Fallback
        logger.info("Using local fallback for professional summary.")
        skills_str = ", ".join(skills[:5])
        return (
            f"Results-oriented Software Development Engineer in Test (SDET) and QA Automation professional "
            f"with over {experience.get('years', 4)} years of experience designing, developing, and executing robust automation frameworks. "
            f"Expertise spans key tools and frameworks including {skills_str}. Proven track record of improving test coverage, "
            f"optimizing CI/CD release cycles, and collaborating across engineering departments to deliver exceptional product quality."
        )

    async def generate_top_skills(self, jd: str) -> List[str]:
        """Extract top matching skills between candidate resume and job description."""
        from utils.helpers import clean_job_description
        skills = self.resume_profile.get("skills", [])[:12]  # Limit input list
        
        # Crop Job Description to first 200 words and remove boilerplate
        compressed_jd = clean_job_description(jd)
        
        prompt = f"""
        Compare the candidate's skills list against the following Job Description (JD) snippet and identify the top matching technical skills.
        
        Candidate Skills: {", ".join(skills)}
        
        Job Description Snippet:
        {compressed_jd}
        
        Return exactly the matching skills as a comma-separated list of values. Example: "Playwright, Python, SQL".
        Do not return any extra chat, explanations, or formatting.
        """
        
        res = await self._call_llm_safe(prompt, "top_skills")
        if res:
            return [s.strip() for s in res.split(",") if s.strip()]
            
        # Local Heuristic Fallback
        logger.info("Using local fallback for top matching skills.")
        matched = []
        for skill in skills:
            if skill.lower() in jd.lower():
                matched.append(skill)
        return matched if matched else skills[:4]

    async def generate_reasons_for_applying(self, job_title: str, jd: str) -> List[str]:
        """Generate short bullet points on why the candidate is a strong fit for this job."""
        from utils.helpers import clean_job_description
        experience = self.resume_profile.get("experience", {})
        skills = self.resume_profile.get("skills", [])[:10]  # Limit list
        
        # Crop Job Description and remove boilerplate
        compressed_jd = clean_job_description(jd)
        
        prompt = f"""
        Provide exactly 3 professional bullet-point reasons (maximum 30 words per bullet point) explaining why the candidate is an excellent fit for the position of "{job_title}".
        
        Candidate Details:
        - Experience: {experience.get("years")} years in QA/SDET
        - Core Skills: {", ".join(skills)}
        
        Job Description Snippet:
        {compressed_jd}
        
        Return ONLY the 3 bullet points, each on a new line, starting with "- ". Do not include headers.
        """
        
        res = await self._call_llm_safe(prompt, "reasons_applying")
        if res:
            return [line.strip("- ") for line in res.split("\n") if line.strip()]
            
        # Local Heuristic Fallback
        logger.info("Using local fallback for reasons for applying.")
        return [
            f"Over {experience.get('years', 4)} years of specialized test automation experience directly aligned with core requirements.",
            f"Deep hands-on proficiency in {', '.join(skills[:3])} to construct scalable, clean automation frameworks.",
            f"Strong track record in CI/CD pipeline integrations and test execution reports to improve build stability."
        ]
