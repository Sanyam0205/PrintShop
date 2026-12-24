"""Plans: what is being worked on (an idea, a new print, a product), with a checklist of steps. Lives in ideas.db."""
import json
from datetime import date

import ideas

KINDS = ("idea", "print", "product", "plan")
STAGES = ("todo", "doing", "done")
MAX_STEPS = 50


def init():
    with ideas.db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS plans (
          id INTEGER PRIMARY KEY, title TEXT, kind TEXT DEFAULT 'plan', stage TEXT DEFAULT 'todo',
          notes TEXT DEFAULT '', due TEXT DEFAULT '', steps TEXT DEFAULT '[]',
          created TEXT, updated TEXT, done_at TEXT DEFAULT '')""")


def clean(body: dict) -> dict:
    """Validated columns from a request; unknown keys are dropped."""
    out = {}
    if "title" in body:
        out["title"] = str(body["title"] or "").strip()[:200]
        if not out["title"]:
            raise ValueError("Give the plan a name")
    if "kind" in body:
        if body["kind"] not in KINDS:
            raise ValueError("Unknown kind")
        out["kind"] = body["kind"]
    if "stage" in body:
        if body["stage"] not in STAGES:
            raise ValueError("Unknown stage")
        out["stage"] = body["stage"]
        out["done_at"] = date.today().isoformat() if body["stage"] == "done" else ""
    if "notes" in body:
        out["notes"] = str(body["notes"] or "")[:5000]
    if "due" in body:
        out["due"] = date.fromisoformat(body["due"]).isoformat() if body["due"] else ""
    if "steps" in body:
        steps = body["steps"]
        if not isinstance(steps, list) or len(steps) > MAX_STEPS:
            raise ValueError(f"Give a list of at most {MAX_STEPS} steps")
        steps = [{"text": str(s["text"]).strip()[:200], "done": bool(s.get("done"))} for s in steps]
        out["steps"] = json.dumps([s for s in steps if s["text"]])
    return out


def everything() -> list:
    with ideas.db() as con:
        return [{**dict(r), "steps": json.loads(r["steps"])} for r in con.execute("SELECT * FROM plans ORDER BY id DESC")]


def get(plan_id: int) -> dict | None:
    return next((p for p in everything() if p["id"] == plan_id), None)


def add(body: dict) -> dict:
    row = clean({"kind": "plan", "stage": "todo", **body})
    if not row.get("title"):
        raise ValueError("Give the plan a name")
    row["created"] = row["updated"] = date.today().isoformat()
    with ideas.db() as con:
        # column names come from clean() and the line above, never from the request
        cur = con.execute(f"INSERT INTO plans ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
    return get(cur.lastrowid)


def update(plan_id: int, body: dict) -> dict | None:
    row = clean(body)
    if row:
        row["updated"] = date.today().isoformat()
        with ideas.db() as con:
            con.execute(f"UPDATE plans SET {','.join(k + '=?' for k in row)} WHERE id=?", (*row.values(), plan_id))
    return get(plan_id)


def delete(ids: list) -> int:
    """Removed for good: unlike ideas, no Telegram button carries a plan id."""
    with ideas.db() as con:
        return sum(con.execute("DELETE FROM plans WHERE id=?", (int(i),)).rowcount for i in ids)
