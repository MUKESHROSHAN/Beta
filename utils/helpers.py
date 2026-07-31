import re

def ensure_list(value):
    if isinstance(value, list):
        return value
    return [value] if value else []


def slugify(text: str) -> str:
    """Sanitize and format string to a slug compatible with Naukri search path URLs."""
    if not text:
        return ""
    # Convert to lowercase and remove non-alphanumeric except hyphen and space
    text = text.lower()
    text = re.sub(r'[^a-z0-9\s\-]', '', text)
    # Replace spaces/hyphens with a single hyphen
    text = re.sub(r'[\s\-]+', '-', text)
    return text.strip('-')


def is_valid_api_key(key: str) -> bool:
    """Check if the provided key is non-empty and not a standard placeholder."""
    if not key:
        return False
    k = key.strip().lower()
    return k not in ["", "your_gemini_api_key_here", "your_openai_api_key_here", "your_api_key_here"]


def clean_job_description(jd: str) -> str:
    """
    Strips boilerplate corporate sections (benefits, about us, EEO)
    and limits the word count to reduce LLM input token usage.
    """
    if not jd:
        return ""
    
    # Common headers indicating the start of boilerplate content
    boilerplate_markers = [
        r'\babout\s+(?:the\s+)?(?:company|us|our\s+team)\b',
        r'\bwhat\s+we\s+offer\b',
        r'\bbenefits\b',
        r'\bperks\b',
        r'\bequal\s+opportunity\b',
        r'\beeo\b',
        r'\bdiversity\s+and\s+inclusion\b',
        r'\bapply\s+now\b',
        r'\bhow\s+to\s+apply\b',
        r'\bcontact\s+us\b'
    ]
    
    # Find the earliest occurrence of any boilerplate marker
    cutoff_idx = len(jd)
    jd_lower = jd.lower()
    
    for marker in boilerplate_markers:
        match = re.search(marker, jd_lower)
        if match:
            cutoff_idx = min(cutoff_idx, match.start())
            
    # Slice the job description up to the cutoff
    cleaned = jd[:cutoff_idx].strip()
    
    # Enforce word limit (max 200 words)
    words = cleaned.split()
    if len(words) > 200:
        cleaned = " ".join(words[:200]) + "..."
        
    return cleaned


def minify_resume_json(resume: dict) -> dict:
    """
    Recursively removes empty values (None, empty strings, empty lists/dicts)
    and internal system keys (id, user_id, timestamps) to reduce token count.
    """
    if not isinstance(resume, dict):
        return resume
        
    keys_to_skip = {"id", "user_id", "created_at", "updated_at"}
    minified = {}
    
    for k, v in resume.items():
        if k in keys_to_skip:
            continue
            
        # Recursive cleaning for nested dicts
        if isinstance(v, dict):
            cleaned_dict = minify_resume_json(v)
            if cleaned_dict:  # Only keep if not empty
                minified[k] = cleaned_dict
        # Recursive cleaning for lists of dicts (like experience, projects)
        elif isinstance(v, list):
            cleaned_list = []
            for item in v:
                if isinstance(item, dict):
                    cleaned_item = minify_resume_json(item)
                    if cleaned_item:
                        cleaned_list.append(cleaned_item)
                elif item not in (None, "", [], {}):
                    cleaned_list.append(item)
            if cleaned_list:  # Only keep if not empty
                minified[k] = cleaned_list
        # Keep non-empty scalar values
        elif v not in (None, "", [], {}):
            minified[k] = v
            
    return minified


