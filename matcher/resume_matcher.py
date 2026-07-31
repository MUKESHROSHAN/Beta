import re
import json
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional
from loguru import logger

ROOT = Path(__file__).resolve().parent.parent

class ResumeMatcher:
    def __init__(self, resume_path: Path = None, keywords_path: Path = None, profile: Dict[str, Any] = None, keywords: List[str] = None):
        if profile is not None:
            self.profile = profile
        else:
            path = resume_path or (ROOT / "config" / "resume.json")
            try:
                with open(path, "r", encoding="utf-8") as f:
                    self.profile = json.load(f)
            except Exception:
                self.profile = {}
                
        if keywords is not None:
            self.keywords_dict = {"strong_keywords": keywords}
        else:
            path = keywords_path or (ROOT / "config" / "keywords.json")
            try:
                with open(path, "r", encoding="utf-8") as f:
                    self.keywords_dict = json.load(f)
            except Exception:
                self.keywords_dict = {"strong_keywords": []}
            
        self.skills = [s.lower() for s in self.profile.get("skills", [])]
        self.preferences = self.profile.get("job_preferences", {})
        self.expected_salary = self.profile.get("experience", {}).get("expected_ctc_lpa", 0.0)
        self.current_salary = self.profile.get("experience", {}).get("current_ctc_lpa", 0.0)
        
        # Normalize absolute INR values to LPA
        if self.expected_salary > 1000:
            self.expected_salary /= 100000.0
        if self.current_salary > 1000:
            self.current_salary /= 100000.0
            
        self.years_exp = self.profile.get("experience", {}).get("years", 0.0)
        self.preferred_locations = [loc.lower() for loc in self.preferences.get("locations", []) if loc.strip()]


    def parse_salary_lpa(self, salary_str: str) -> Tuple[Optional[float], Optional[float]]:
        """Parse salary text (e.g., '10-15 Lacs PA', '12,000,000 - 18,000,000 PA') to LPA min/max."""
        salary_str = salary_str.lower().replace(",", "")
        
        # Check for Lacs/LPA
        if "lacs" in salary_str or "lakh" in salary_str or "lpa" in salary_str:
            nums = re.findall(r"\d+\.?\d*", salary_str)
            if len(nums) >= 2:
                return float(nums[0]), float(nums[1])
            elif len(nums) == 1:
                return float(nums[0]), float(nums[0])
                
        # Check for raw numbers (e.g. 800000 - 1500000)
        nums = re.findall(r"\d+", salary_str)
        if len(nums) >= 2:
            try:
                min_val = float(nums[0]) / 100000 if float(nums[0]) > 10000 else float(nums[0])
                max_val = float(nums[1]) / 100000 if float(nums[1]) > 10000 else float(nums[1])
                return min_val, max_val
            except Exception:
                pass
                
        return None, None

    def parse_experience_years(self, exp_str: str) -> Optional[int]:
        """Extract minimum experience years from text (e.g., '3-7 Yrs', '4 Yrs')."""
        nums = re.findall(r"\d+", exp_str)
        if nums:
            return int(nums[0])
        return None

    def filter_job(self, job: Dict[str, Any]) -> bool:
        """Filter jobs based on location, salary, experience, freshness preferences."""
        # Freshness filter
        posted = job.get("posted_date", "").lower()
        freshness_limit = self.preferences.get("freshness_days", 3)
        if "day" in posted:
            days = re.findall(r"\d+", posted)
            if days and int(days[0]) > freshness_limit:
                logger.info(f"Filtered out {job['title']} at {job['company']}: Posted {days[0]} days ago (Limit is {freshness_limit} days).")
                return False
                
        # Location filter
        job_loc = job.get("location", "").lower()
        location_matched = False
        
        # Check if job is remote
        is_remote_preferred = "remote" in self.preferred_locations
        is_job_remote = "remote" in job_loc or "work from home" in job_loc
        
        if is_job_remote and is_remote_preferred:
            location_matched = True
        else:
            for loc in self.preferred_locations:
                if loc in job_loc:
                    location_matched = True
                    break
                    
        # Location filter based on user profile preferences
        if self.preferred_locations and not location_matched:
            logger.info(f"Filtered out {job['title']} at {job['company']}: Location '{job_loc}' is not in preferred locations {self.preferred_locations}.")
            return False

        # Experience filter
        min_job_exp = self.parse_experience_years(job.get("experience", ""))
        max_pref_exp = self.preferences.get("experience_filter", self.years_exp)
        if min_job_exp is not None and min_job_exp > max_pref_exp:
            logger.info(f"Filtered out {job['title']} at {job['company']}: Job requires min {min_job_exp} years, user filters max {max_pref_exp} years.")
            return False

        # Salary filter
        salary_text = job.get("salary", "")
        if "not disclosed" not in salary_text.lower():
            min_sal, max_sal = self.parse_salary_lpa(salary_text)
            threshold_salary = self.current_salary if self.current_salary > 0 else self.expected_salary
            if max_sal is not None and max_sal < threshold_salary:
                logger.info(f"Filtered out {job['title']} at {job['company']}: Offered max salary ({max_sal} LPA) is lower than threshold CTC ({threshold_salary} LPA).")
                return False

        return True

    def calculate_local_score(self, job: Dict[str, Any]) -> float:
        """Calculate heuristic keyword matching score."""
        jd = (job.get("description", "") + " " + job.get("title", "") + " " + job.get("skills", "")).lower()
        
        matched_skills = []
        for skill in self.skills:
            if not skill:
                continue
            # Handle special characters (like parentheses, slashes) in skill name gracefully
            escaped = re.escape(skill)
            start_boundary = r'(?<!\w)' if skill[0].isalnum() else ''
            end_boundary = r'(?!\w)' if skill[-1].isalnum() else ''
            pattern = start_boundary + escaped + end_boundary
            if re.search(pattern, jd):
                matched_skills.append(skill)
                
        strong_keyword_matches = 0
        for kw in self.keywords_dict.get("strong_keywords", []):
            if not kw:
                continue
            kw_lower = kw.lower()
            escaped = re.escape(kw_lower)
            start_boundary = r'(?<!\w)' if kw_lower[0].isalnum() else ''
            end_boundary = r'(?!\w)' if kw_lower[-1].isalnum() else ''
            pattern = start_boundary + escaped + end_boundary
            if re.search(pattern, jd):
                strong_keyword_matches += 1
                
        # Score computation
        skill_ratio = len(matched_skills) / max(len(self.skills), 1)
        base_score = skill_ratio * 60.0
        
        # Title matching boost
        title = job.get("title", "").lower()
        title_boost = 0.0
        for pref_role in self.preferences.get("roles", []):
            if pref_role.lower() in title:
                title_boost = 25.0
                break
                
        # Keyword matches boost
        kw_boost = min(strong_keyword_matches * 3.0, 15.0)
        
        final_score = min(base_score + title_boost + kw_boost, 100.0)
        return round(final_score, 1)
