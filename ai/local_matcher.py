def score_job(job: dict, skills: list[str]) -> dict:
    """Simple local scoring heuristic for job relevance."""
    role = str(job.get("role", "")).lower()
    company = str(job.get("company", "")).lower()
    full_text = f"{role} {company}"

    score = 0
    for skill in skills:
        if skill.lower() in full_text:
            score += 8

    if "sdet" in role:
        score += 20
    if "automation" in role:
        score += 20
    if "qa" in role:
        score += 15
    if "test" in role:
        score += 10

    if score > 100:
        score = 100

    job["score"] = score
    job["apply"] = score >= 70
    return job
