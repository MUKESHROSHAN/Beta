import os
import json
import requests
from typing import Dict, Any, List
from loguru import logger
from openai import AsyncOpenAI
from matcher.resume_matcher import ResumeMatcher

from utils.helpers import is_valid_api_key

class AIScorer:
    def __init__(self, settings: Dict[str, Any], resume_profile: Dict[str, Any], ai_keywords: List[str] = None):
        self.settings = settings
        self.resume_profile = resume_profile
        self.provider = settings.get("ai_provider", "gemini").lower()
        self.model = settings.get("ai_model", "gemini-3.5-flash")
        self.openai_key = settings.get("openai_api_key") or os.getenv("OPENAI_API_KEY")
        self.gemini_key = settings.get("gemini_api_key") or os.getenv("GEMINI_API_KEY")
        from typing import List
        self.local_matcher = ResumeMatcher(profile=resume_profile, keywords=ai_keywords)


    async def get_match_report(self, job_title: str, company: str, jd: str) -> Dict[str, Any]:
        """Asynchronously call LLM to compute score, strong/missing skills, and reasons with local pre-filtering."""
        from ai.ai_service import AIService
        from utils.helpers import clean_job_description
        
        # 1. Run local pre-filtering to avoid unnecessary LLM calls
        job_meta = {"title": job_title, "company": company, "description": jd, "skills": ""}
        local_score = self.local_matcher.calculate_local_score(job_meta)
        
        # Determine strong matching skills locally for report population
        strong_skills = []
        for skill in self.resume_profile.get("skills", []):
            if skill.lower() in jd.lower():
                strong_skills.append(skill)
                
        # Tier A: Skip LLM on Low Match (<40%)
        if local_score < 40:
            logger.info(f"[AI Cost Optimization] Skipping LLM for {job_title} at {company} (Heuristic match {local_score}% < 40%)")
            return {
                "score": local_score,
                "strong_skills": strong_skills[:3],
                "missing_skills": ["Filtered out by local relevancy check"],
                "weak_skills": [],
                "reasons": [
                    f"Local pre-filtering calculated a score of {local_score}%, which is below the 40% LLM threshold.",
                    "Job omitted due to low skill set alignment."
                ]
            }
            
        # Tier B: Skip LLM on Perfect Match (>90%)
        if local_score >= 90:
            logger.info(f"[AI Cost Optimization] Skipping LLM for {job_title} at {company} (Heuristic match {local_score}% >= 90%)")
            return {
                "score": local_score,
                "strong_skills": strong_skills[:5],
                "missing_skills": [],
                "weak_skills": [],
                "reasons": [
                    f"Local pre-filtering identified an excellent match score of {local_score}%.",
                    "Directly qualified based on strong matching keyword indices."
                ]
            }

        # Optimize prompt inputs (top 10 skills)
        skills = ", ".join(self.resume_profile.get("skills", [])[:10])
        experience_years = self.resume_profile.get("experience", {}).get("years", 4)
        roles = self.resume_profile.get("job_preferences", {}).get("roles", [])
        
        # Clean and compress Job Description
        compressed_jd = clean_job_description(jd)
        
        prompt = f"""
        You are an expert ATS (Applicant Tracking System) parser and SDET Recruiter.
        Analyze the following Job Description (JD) snippet and Candidate Resume Profile.
        
        Job Title: {job_title}
        Company: {company}
        Job Description Snippet:
        {compressed_jd}
        
        Candidate Profile:
        Preferred Roles: {", ".join(roles)}
        Core Skills: {skills}
        Experience: {experience_years} years
        
        Compare the candidate's skills and experience against the JD.
        You must return a strictly formatted JSON object with the following keys:
        - "score": A number between 0 and 100 representing the match percentage.
        - "strong_skills": A list of skills the candidate has that are highly relevant to the JD.
        - "missing_skills": A list of key skills/tools mentioned in the JD that are not in the candidate's resume.
        - "weak_skills": Skills the candidate lists but might need more experience with.
        - "reasons": A list of bullet points detailing why this score was given.
        
        Return ONLY raw JSON. No markdown backticks like ```json.
        """
        
        user_id = self.settings.get("user_id") or 1
        res = await AIService.call_llm(user_id=user_id, prompt=prompt, feature_name="job_match")
        
        if res:
            try:
                # Strip markdown wrapper if AI included it
                clean_res = res.strip()
                if clean_res.startswith("```"):
                    lines = clean_res.split("\n")
                    if lines[0].startswith("```"):
                        lines = lines[1:]
                    if lines[-1].startswith("```"):
                        lines = lines[:-1]
                    clean_res = "\n".join(lines).strip()
                return json.loads(clean_res)
            except Exception as parse_err:
                logger.error(f"Failed to parse AI JSON response: {parse_err}. Response was: {res}")
                
        # Fallback Heuristic matching (if no key or API failure)
        logger.warning("AI match score failed or returned invalid data. Falling back to local heuristic matching...")
        
        # Simple heuristic details
        strong_skills = []
        missing_skills = []
        for skill in self.resume_profile.get("skills", []):
            if skill.lower() in jd.lower():
                strong_skills.append(skill)
            else:
                missing_skills.append(skill)
                
        return {
            "score": local_score,
            "strong_skills": strong_skills[:5],
            "missing_skills": missing_skills[:4],
            "weak_skills": [],
            "reasons": [
                f"Computed via local heuristic scoring based on {len(strong_skills)} matching skills.",
                "Verify AI configurations to enable deep LLM analysis."
            ]
        }
