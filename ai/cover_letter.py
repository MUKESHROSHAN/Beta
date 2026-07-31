import os
import requests
from typing import Dict, Any
from loguru import logger
from openai import AsyncOpenAI

from utils.helpers import is_valid_api_key

class CoverLetterGenerator:
    def __init__(self, settings: Dict[str, Any], resume_profile: Dict[str, Any]):
        self.settings = settings
        self.resume_profile = resume_profile
        self.provider = settings.get("ai_provider", "gemini").lower()
        self.model = settings.get("ai_model", "gemini-3.5-flash")
        self.openai_key = settings.get("openai_api_key") or os.getenv("OPENAI_API_KEY")
        self.gemini_key = settings.get("gemini_api_key") or os.getenv("GEMINI_API_KEY")

    async def generate(self, job_title: str, company: str, jd: str) -> str:
        """Generate cover letter tailored to the job description."""
        from ai.ai_service import AIService
        
        personal = self.resume_profile.get("personal", {})
        skills = ", ".join(self.resume_profile.get("skills", [])[:10])  # Top 10 skills
        experience = self.resume_profile.get("experience", {})
        
        from utils.helpers import clean_job_description
        compressed_jd = clean_job_description(jd)
        
        prompt = f"""
        Write a short, professional, high-impact cover letter (maximum 200 words) for:
        Job Title: {job_title}
        Company: {company}
        
        Candidate Details:
        Name: {personal.get("first_name")} {personal.get("last_name")}
        Email: {personal.get("email")}
        Phone: {personal.get("mobile")}
        Skills: {skills}
        Experience: {experience.get("years")} years
        
        Job Description Snippet:
        {compressed_jd}
        
        Make the letter engaging, highlighting how the candidate's automation skill set matches what the company needs.
        Ensure it is signed off by the candidate. Return ONLY the text of the cover letter.
        """
        
        user_id = self.settings.get("user_id") or 1
        res = await AIService.call_llm(user_id=user_id, prompt=prompt, feature_name="cover_letter")
        if res:
            return res
            
        # Standard Fallback Template
        logger.info("Using standard template fallback for Cover Letter...")
        return f"""Dear Hiring Manager,

I am writing to express my strong interest in the {job_title} position at {company}. With over {experience.get("years")} years of experience in QA Automation and SDET methodologies, combined with my expertise in {', '.join(self.resume_profile.get("skills", [])[:4])}, I am confident in my ability to make a significant contribution to your engineering team.

In my previous roles, I have designed and executed robust automation test suites using tools like Playwright and Selenium. I specialize in building scalable test automation frameworks from scratch, setting up CI/CD pipelines, and collaborating with cross-functional teams to deliver high-quality software.

I am particularly drawn to {company} because of your focus on quality and innovation. I am eager to apply my technical skills to optimize your testing pipelines and help maintain high software standards.

Thank you for your time and consideration. I look forward to the opportunity to discuss my qualifications further.

Sincerely,
{personal.get("first_name")} {personal.get("last_name")}
{personal.get("email")} | {personal.get("mobile")}"""
