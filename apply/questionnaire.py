import re
from typing import Dict, Any
from loguru import logger
from ai.answer_generator import AnswerGenerator

def parse_partial_date_to_ymd(date_str: str) -> str:
    """Converts a partial date string like 'Jan 2022' to '2022-01-01'."""
    date_str = date_str.strip()
    if not date_str:
        return ""
    if "-" in date_str and len(date_str.split("-")[0]) == 4:
        return date_str
    
    months_map = {
        "jan": "01", "feb": "02", "mar": "03", "apr": "04", "may": "05", "jun": "06",
        "jul": "07", "aug": "08", "sep": "09", "oct": "10", "nov": "11", "dec": "12",
        "january": "01", "february": "02", "march": "03", "april": "04", "june": "06",
        "july": "07", "august": "08", "september": "09", "october": "10", "november": "11", "december": "12"
    }
    
    parts = date_str.lower().split()
    if len(parts) == 2:
        mon, yr = parts
        mon_num = months_map.get(mon, "01")
        if len(yr) == 2:
            yr = "20" + yr
        return f"{yr}-{mon_num}-01"
    return date_str

def format_date_dynamically(date_str: str, context: str) -> str:
    """
    Format a date string (expected in YYYY-MM-DD or standard formats) 
    based on the format hints found in context (question label, placeholder, etc.).
    """
    if not date_str:
        return ""
        
    date_str = date_str.replace("/", "-").strip()
    parts = date_str.split("-")
    
    year, month, day = "", "", ""
    if len(parts) == 3:
        if len(parts[0]) == 4:
            year, month, day = parts[0], parts[1], parts[2]
        elif len(parts[2]) == 4:
            year, month, day = parts[2], parts[1], parts[0]
        else:
            day, month, year = parts[0], parts[1], parts[2]
            
    if not year or not month or not day:
        return date_str
        
    context_lower = context.lower()
    
    # Check if a layout hint is present in the context text
    has_format_specifier = "/" in context_lower or "-" in context_lower or "dd" in context_lower or "mm" in context_lower or "yy" in context_lower
    if not has_format_specifier:
        return f"{year}-{month}-{day}"
        
    sep = "-" if "-" in context_lower else "/"
    short_year = year[-2:]
    
    if "dd/mm/yyyy" in context_lower or "dd-mm-yyyy" in context_lower:
        return f"{day}{sep}{month}{sep}{year}"
    elif "dd/mm/yy" in context_lower or "dd-mm-yy" in context_lower:
        return f"{day}{sep}{month}{sep}{short_year}"
    elif "mm/dd/yyyy" in context_lower or "mm-dd-yyyy" in context_lower:
        return f"{month}{sep}{day}{sep}{year}"
    elif "mm/dd/yy" in context_lower or "mm-dd-yy" in context_lower:
        return f"{month}{sep}{day}{sep}{short_year}"
    elif "yyyy/mm/dd" in context_lower or "yyyy-mm-dd" in context_lower:
        return f"{year}{sep}{month}{sep}{day}"
    elif "yyyy/dd/mm" in context_lower or "yyyy-dd-mm" in context_lower:
        return f"{year}{sep}{day}{sep}{month}"
    elif "yy/dd/mm" in context_lower or "yy-dd-mm" in context_lower:
        return f"{short_year}{sep}{day}{sep}{month}"
    elif "yy/mm/dd" in context_lower or "yy-mm-dd" in context_lower:
        return f"{short_year}{sep}{month}{sep}{day}"
        
    if "dd" in context_lower and "mm" in context_lower and "yy" in context_lower:
        dd_idx = context_lower.find("dd")
        mm_idx = context_lower.find("mm")
        yy_idx = context_lower.find("yy")
        
        yr = short_year if "yyyy" not in context_lower else year
        order = sorted([(dd_idx, "D"), (mm_idx, "M"), (yy_idx, "Y")])
        res_parts = []
        for _, token in order:
            if token == "D":
                res_parts.append(day)
            elif token == "M":
                res_parts.append(month)
            elif token == "Y":
                res_parts.append(yr)
        return sep.join(res_parts)
        
    if "dd" in context_lower or "day" in context_lower:
        return f"{day}{sep}{month}{sep}{year}"
        
    return f"{day}{sep}{month}{sep}{year}"

class QuestionnaireHandler:
    def __init__(self, settings: Dict[str, Any], resume_profile: Dict[str, Any]):
        self.resume_profile = resume_profile
        self.experience = resume_profile.get("experience", {})
        self.personal = resume_profile.get("personal", {})
        self.skills = resume_profile.get("skills", [])
        self.ai_generator = AnswerGenerator(settings, resume_profile)

    def match_simple_question(self, label_text: str, placeholder: str = "") -> str:
        """Analyze label text and map to simple profile configs."""
        label_lower = label_text.lower()
        
        is_question_word = any(qw in label_lower for qw in ["what", "which", "how", "who", "where", "when", "why"])
        
        is_yes_no = (
            label_lower.startswith("do you") or 
            label_lower.startswith("are you") or 
            label_lower.startswith("have you") or 
            label_lower.startswith("would you") or
            label_lower.startswith("will you") or
            label_lower.startswith("is ") or
            "willing to" in label_lower or
            "willingness" in label_lower or
            (label_lower.endswith("?") and not is_question_word)
        )
        
        # Check if it's a domain-related yes/no question
        if is_yes_no:
            user_domains = self.resume_profile.get("domains", [])
            matched_user_domain = None
            for dom in user_domains:
                dom_name = dom.get("domain_name", "").lower()
                clean_dom = dom_name.replace("domain", "").replace("industry", "").replace("sector", "").strip()
                if clean_dom and clean_dom in label_lower:
                    matched_user_domain = dom
                    break
            
            if matched_user_domain:
                years_val = matched_user_domain.get("years_of_experience", 0.0)
                return "Yes" if years_val > 0 else "No"
            
            common_domains = [
                "healthcare", "medical", "clinical", "bfsi", "banking", "finance", "financial", 
                "insurance", "retail", "telecom", "telecommunication", "automotive", "aviation", 
                "energy", "pharma", "pharmaceutical", "logistics", "supply chain", "e-commerce", 
                "ecommerce", "hospitality", "manufacturing", "chemical", "gaming"
            ]
            if any(cd in label_lower for cd in common_domains):
                return "No"
                
            return ""
        
        # Check if it is a domain-specific experience question
        is_domain_q = False
        if any(w in label_lower for w in ["domain", "industry", "sector", "vertical"]):
            is_domain_q = True
            
        user_domains = self.resume_profile.get("domains", [])
        matched_user_domain = None
        for dom in user_domains:
            dom_name = dom.get("domain_name", "").lower()
            clean_dom = dom_name.replace("domain", "").replace("industry", "").replace("sector", "").strip()
            if clean_dom and clean_dom in label_lower:
                matched_user_domain = dom
                is_domain_q = True
                break
                
        if is_domain_q:
            if matched_user_domain:
                years_val = matched_user_domain.get("years_of_experience", 0.0)
                if years_val == int(years_val):
                    return str(int(years_val))
                return str(years_val)
            else:
                common_domains = [
                    "healthcare", "medical", "clinical", "bfsi", "banking", "finance", "financial", 
                    "insurance", "retail", "telecom", "telecommunication", "automotive", "aviation", 
                    "energy", "pharma", "pharmaceutical", "logistics", "supply chain", "e-commerce", 
                    "ecommerce", "hospitality", "manufacturing", "chemical", "gaming"
                ]
                if any(cd in label_lower for cd in common_domains) or "domain" in label_lower:
                    return "0"
        
        # 1. Experience
        if ("total experience" in label_lower or "overall experience" in label_lower or "years of experience" in label_lower or "experience in years" in label_lower or label_lower == "experience" or label_lower == "exp" or "yrs" in label_lower or "years" in label_lower):
            return str(self.experience.get("years", 4))
            
        # 2. Notice Period
        if "notice" in label_lower or "days" in label_lower or "lwp" in label_lower:
            days = self.experience.get("notice_period_days", 30)
            if "months" in label_lower:
                return str(round(days / 30))
            return str(days)
            
        # 3. Current CTC
        if "current ctc" in label_lower or "fixed ctc" in label_lower or "current salary" in label_lower:
            return str(self.experience.get("current_ctc_lpa", 8.7))
            
        # 4. Expected CTC
        if "expected ctc" in label_lower or "expected salary" in label_lower or "ctc expectation" in label_lower:
            return str(self.experience.get("expected_ctc_lpa", 15.0))
            
        # 5. Mobile / Phone
        if "mobile" in label_lower or "phone" in label_lower or "contact" in label_lower:
            is_mobile_dev_or_testing = any(kw in label_lower for kw in [
                "testing", "automation", "app", "application", "development", 
                "platform", "web", "experience", "work", "device", "os", "android", "ios"
            ])
            if not is_mobile_dev_or_testing:
                return self.personal.get("mobile", "")
            
        # 6. Email
        if "email" in label_lower:
            return self.personal.get("email", "")
            
        # 7. Current Location
        if "current location" in label_lower or "city" in label_lower:
            return self.personal.get("current_location", "Chennai")
            
        # 8. Current Company
        if "current company" in label_lower or "employer" in label_lower:
            return self.experience.get("current_company", "")
            
        # 9. DOB / Date of Birth
        if "date of birth" in label_lower or "dob" in label_lower or "birth date" in label_lower or "birthdate" in label_lower:
            dob_val = self.personal.get("dob", "")
            if dob_val:
                return format_date_dynamically(dob_val, label_text + " " + placeholder)
            return dob_val
            
        # 10. Gender
        if "gender" in label_lower or label_lower.rstrip(":").strip() == "sex":
            return self.personal.get("gender", "")
            
        # 11. DOJ / Date of Joining in current organization
        if "joining date" in label_lower or "doj" in label_lower or "date of joining" in label_lower or "date of joinning" in label_lower or "join date" in label_lower:
            doj_val = ""
            for exp in self.resume_profile.get("work_experiences", []):
                if exp.get("is_current") or exp.get("end_date") == "Present":
                    join_str = exp.get("join_date", "")
                    if join_str:
                        doj_val = parse_partial_date_to_ymd(join_str)
                        break
            if doj_val:
                return format_date_dynamically(doj_val, label_text + " " + placeholder)

        return ""

    async def answer_question(self, label_text: str, job_title: str, jd: str) -> str:
        """Get best response for any screening question, using simple match or AI."""
        simple_ans = self.match_simple_question(label_text)
        if simple_ans:
            logger.info(f"Answered simple question '{label_text}' -> '{simple_ans}'")
            return simple_ans
            
        logger.info(f"Invoking AI to answer question: '{label_text}'")
        ai_ans = await self.ai_generator.generate_answer(label_text, job_title, jd)
        return ai_ans
