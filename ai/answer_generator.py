import os
import requests
from typing import Dict, Any
from loguru import logger
from openai import AsyncOpenAI

from utils.helpers import is_valid_api_key

class AnswerGenerator:
    def __init__(self, settings: Dict[str, Any], resume_profile: Dict[str, Any]):
        self.settings = settings
        self.resume_profile = resume_profile
        self.provider = settings.get("ai_provider", "gemini").lower()
        self.model = settings.get("ai_model", "gemini-3.5-flash")
        self.openai_key = settings.get("openai_api_key") or os.getenv("OPENAI_API_KEY")
        self.gemini_key = settings.get("gemini_api_key") or os.getenv("GEMINI_API_KEY")

    async def generate_answer(self, question: str, job_title: str, jd: str) -> str:
        """Formulate an answer to a custom application form question based on resume and JD."""
        from ai.ai_service import AIService
        
        personal = self.resume_profile.get("personal", {})
        skills = ", ".join(self.resume_profile.get("skills", [])[:10])  # Send only top 10 skills
        experience = self.resume_profile.get("experience", {})
        
        # Send only last 2 work experiences to optimize prompt token usage
        work_exps = self.resume_profile.get("work_experiences", [])[:2]
        work_exps_summary = "\n".join([
            f"- {we.get('job_title')} at {we.get('company_name')} ({we.get('join_date')} to {we.get('end_date')})"
            for we in work_exps
        ]) if work_exps else "None specified"
        
        prompt = f"""
        Formulate a professional, concise job application answer for:
        Question: "{question}"
        Job Title: {job_title}
        Candidate Skills: {skills}
        Experience: {experience.get("years")} years
        Last Experiences:
        {work_exps_summary}
        
        Guidelines: Write in first person, professional tone, maximum 100 words. Return ONLY the answer.
        """
        
        user_id = self.settings.get("user_id") or 1
        res = await AIService.call_llm(user_id=user_id, prompt=prompt, feature_name="answer_generator")
        if res:
            return res
                
        # Fallback Local Rule-based heuristics
        logger.info("Using local heuristic template for question answering...")
        question_lower = question.lower()
        if "gender" in question_lower or question_lower == "sex":
            return personal.get("gender") or "Male"
        elif "birth" in question_lower or "dob" in question_lower:
            return personal.get("dob") or ""
        elif "salary" in question_lower or "ctc" in question_lower:
            return f"My expected CTC is {experience.get('expected_ctc_lpa')} LPA."
        elif "notice" in question_lower or "join" in question_lower:
            return f"My notice period is {experience.get('notice_period_days')} days."
        elif "experience" in question_lower or "years" in question_lower:
            return f"I have {experience.get('years')} years of hands-on experience in software test automation."
        elif "why" in question_lower or "interest" in question_lower:
            return f"I am excited to join as a {job_title} where I can leverage my expertise in Playwright and QA automation to drive efficiency."
        
        return f"With {experience.get('years')} years of experience, I have developed expertise in core skills like {', '.join(self.resume_profile.get('skills', [])[:3])}."
