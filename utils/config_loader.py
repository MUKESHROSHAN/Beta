import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_json(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def load_profile() -> dict:
    try:
        from utils.database import get_default_user_id, get_user_profile
        user_id = get_default_user_id()
        return get_user_profile(user_id)
    except Exception:
        resume_path = ROOT / "config" / "resume.json"
        if resume_path.exists():
            return load_json(resume_path)
        return load_json(ROOT / "config" / "resume_profile.json")


def load_settings() -> dict:
    try:
        from utils.database import get_default_user_id, get_user_settings
        user_id = get_default_user_id()
        return get_user_settings(user_id)
    except Exception:
        return load_json(ROOT / "config" / "settings.json")

