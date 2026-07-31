import json
from pathlib import Path

from ai.local_matcher import score_job
from utils.config_loader import load_profile
from utils.json_utils import write_json

ROOT = Path(__file__).resolve().parent.parent
JOBS_FILE = ROOT / "output" / "jobs.json"
OUTPUT_FILE = ROOT / "output" / "scored_jobs.json"


def score_jobs(jobs: list[dict] | None = None) -> list[dict]:
    profile = load_profile()
    skills = [skill.lower() for skill in profile.get("skills", [])]

    if jobs is None:
        with open(JOBS_FILE, "r", encoding="utf-8") as handle:
            jobs = json.load(handle)

    results = [score_job(job, skills) for job in jobs]
    results.sort(key=lambda item: item["score"], reverse=True)
    write_json(OUTPUT_FILE, results)

    print("=" * 50)
    for job in results[:10]:
        print(f"{job['score']} | {job['company']} | {job['role']}")
    print("=" * 50)
    print(f"Saved {len(results)} jobs")
    print(f"Output -> {OUTPUT_FILE}")
    return results


if __name__ == "__main__":
    score_jobs()