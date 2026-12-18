"""SQLite storage for processed prints (shared by the poller and the web API)."""
import os
import sqlite3

COLUMNS = {
    "grams_used": "REAL",      # grams actually taken off a spool (auto or manual)
    "model_id": "TEXT",
    "profile_id": "TEXT",
    "end_time": "TEXT",
    "filament_type": "TEXT",
    "color": "TEXT",
}


def connect(state_dir: str) -> sqlite3.Connection:
    db = sqlite3.connect(os.path.join(state_dir, "bridge.db"), timeout=10)
    db.row_factory = sqlite3.Row
    return db


def init(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS prints (
      id TEXT PRIMARY KEY, title TEXT, grams REAL, status TEXT,
      spool_id INTEGER, outcome TEXT, seen_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    have = {r["name"] for r in db.execute("PRAGMA table_info(prints)")}
    for name, typ in COLUMNS.items():
        if name not in have:
            db.execute(f"ALTER TABLE prints ADD COLUMN {name} {typ}")
    db.commit()


def touch_meta(db: sqlite3.Connection, t: dict) -> None:
    """Fill in file/filament details for prints recorded before these columns existed."""
    db.execute(
        "UPDATE prints SET model_id=?, profile_id=?, end_time=?, filament_type=?, color=? WHERE id=?",
        (t.get("model_id"), t.get("profile_id"), t.get("end"), t.get("filament_type"), t.get("color"), t["id"]),
    )
    db.commit()
