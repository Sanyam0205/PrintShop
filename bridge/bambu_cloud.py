"""Bambu cloud print-history source (UNOFFICIAL API, may change).

Isolated here so it can be swapped for a .3mf-folder reader or manual entry.
Fields confirmed from a real A1 account on 2026-12-18 via probe.py.
"""
import os
from datetime import datetime

import requests

BASE = {"global": "https://api.bambulab.com", "china": "https://api.bambulab.cn"}


class AuthExpired(Exception):
    pass


def load_token(state_dir: str) -> str:
    with open(os.path.join(state_dir, "bambu_token")) as f:
        return f.read().strip()


def fetch_tasks(token: str, region: str = "global", limit: int = 20) -> list[dict]:
    r = requests.get(
        f"{BASE[region]}/v1/user-service/my/tasks",
        params={"limit": limit},
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    if r.status_code in (401, 403):
        raise AuthExpired()
    r.raise_for_status()
    data = r.json()
    return data.get("hits", data if isinstance(data, list) else [])


def _ts(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def normalise(task: dict) -> dict:
    """Map a raw cloud task to the fields the bridge needs."""
    ams = (task.get("amsDetailMapping") or [{}])[0]
    start, end = _ts(task.get("startTime")), _ts(task.get("endTime"))
    elapsed = (end - start).total_seconds() if start and end else None
    return {
        "id": str(task.get("id")),
        "title": task.get("designTitle") or task.get("title") or "(untitled)",
        "grams": float(task.get("weight") or 0),
        "status": task.get("status"),            # 2 = finished; 3 looked like cancelled (one sample)
        "device": task.get("deviceId"),
        "end": task.get("endTime"),
        "elapsed_s": elapsed,
        "planned_s": task.get("costTime"),       # sliced estimate, seconds
        "filament_type": ams.get("filamentType"),  # e.g. PLA
        "color": ams.get("targetColor"),          # e.g. FFFFFFFF
        "model_id": task.get("modelId"),
        "profile_id": str(task.get("profileId")) if task.get("profileId") is not None else None,
    }


def estimate_used(t: dict) -> float | None:
    """Rough grams used by an unfinished print: full weight x (time run / planned time)."""
    if not t["elapsed_s"] or not t["planned_s"]:
        return None
    return round(t["grams"] * min(1.0, t["elapsed_s"] / t["planned_s"]), 1)


def task_files(token: str, region: str, task_id: str, limit: int = 100) -> dict | None:
    """Fresh temporary links for one print's files, from the history list. None if it's no longer listed."""
    for raw in fetch_tasks(token, region, limit=limit):
        if str(raw.get("id")) == str(task_id):
            files = [
                {"name": f.get("name"), "url": f.get("url")}
                for f in ((raw.get("extention") or {}).get("modelInfo") or {}).get("configs", [])
                if f.get("url")
            ]
            return {"files": files, "model_id": raw.get("modelId"), "profile_id": raw.get("profileId")}
    return None


def profile_3mf_url(token: str, region: str, profile_id, model_id) -> tuple[str | None, str | None]:
    """Try to get a download link for the whole .3mf. UNVERIFIED endpoint: returns (url, error)."""
    try:
        r = requests.get(
            f"{BASE[region]}/v1/iot-service/api/user/profile/{profile_id}",
            params={"model_id": model_id},
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )
        if r.status_code != 200:
            return None, f"Bambu answered {r.status_code}"
        url = (r.json() or {}).get("url")
        return (url, None) if url else (None, "Bambu returned no download link")
    except Exception as e:  # network/JSON problems
        return None, repr(e)
