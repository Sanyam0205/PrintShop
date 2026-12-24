"""Product ideas: SQLite store, plus the small JSON API behind the Ideas, Orders and Plans tabs.

The API is reached only through Printsbee's /ideas-api proxy; the port is not published.
"""
import base64
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlencode, urlsplit

import orders
import plans

STATE_DIR = os.environ.get("STATE_DIR", "/data")
STATUSES = ("new", "shortlist", "printing", "listed", "rejected")
MAX_IMAGE = 3 * 1024 * 1024
TRACKING = re.compile(r"utm_|igsh|fbclid$|si$")
FIELDS = "id,name,url,notes,status,added_by,created,grams,hours,colour,sell_price,details,file_url,image IS NOT NULL AS has_image"
ADDED = {"grams": "REAL", "hours": "REAL", "colour": "TEXT", "sell_price": "REAL", "details": "TEXT", "file_url": "TEXT", "deleted": "INTEGER DEFAULT 0"}  # columns added after phase 2
NUMBERS = {"sell_price": 1_000_000, "grams": 10_000, "hours": 1_000}  # name: largest allowed
lookup = None  # set by bot.py: linkinfo.lookup, reads a pasted link
find = None  # set by bot.py: fn(niche) -> (added, failed sources)
extra = None  # set by bot.py: fn(ideas) -> stock forecast, and adds "calc" to each idea


class Duplicate(Exception):
    def __init__(self, idea: dict):
        super().__init__("already on the board")
        self.idea = idea


@contextmanager
def db():
    con = sqlite3.connect(os.path.join(STATE_DIR, "ideas.db"), timeout=10)
    con.row_factory = sqlite3.Row
    try:
        with con:  # commit, or roll back on error
            yield con
    finally:
        con.close()


def init():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS ideas (
          id INTEGER PRIMARY KEY, name TEXT, url TEXT, url_key TEXT, notes TEXT DEFAULT '',
          status TEXT DEFAULT 'new', added_by TEXT, created TEXT, image BLOB, image_type TEXT,
          announced INTEGER DEFAULT 0)""")
        have = {r["name"] for r in con.execute("PRAGMA table_info(ideas)")}
        for name, kind in ADDED.items():
            if name not in have:
                con.execute(f"ALTER TABLE ideas ADD COLUMN {name} {kind}")
    orders.init()
    plans.init()


def web_link(url: str) -> str:
    """Only http(s): these end up as links on the dashboard."""
    url = (url or "").strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or len(url) > 2000:
        raise ValueError("Give a full http or https link")
    return url


def url_key(url: str) -> str:
    """Same product link, ignoring www, trailing slash and tracking parameters."""
    p = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(p.query) if not TRACKING.match(k)])
    return f"{p.netloc.lower().removeprefix('www.')}{p.path.rstrip('/')}?{query}"


def image_type(data: bytes) -> str:
    if len(data) > MAX_IMAGE:
        raise ValueError("Picture is too large (3 MB at most)")
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise ValueError("Picture must be JPEG, PNG or WebP")


def as_dict(row: sqlite3.Row) -> dict:
    return {**dict(row), "details": json.loads(row["details"] or "null"), "has_image": bool(row["has_image"])}


def get(idea_id: int) -> dict | None:
    with db() as con:
        row = con.execute(f"SELECT {FIELDS} FROM ideas WHERE id=? AND deleted=0", (idea_id,)).fetchone()
    return as_dict(row) if row else None


def all_ideas() -> list:
    with db() as con:
        return [as_dict(r) for r in con.execute(f"SELECT {FIELDS} FROM ideas WHERE deleted=0 ORDER BY id DESC")]


def known(url: str) -> bool:
    with db() as con:
        return con.execute("SELECT 1 FROM ideas WHERE url_key=? AND deleted=0", (url_key(url),)).fetchone() is not None


def add(url: str, name: str = "", notes: str = "", by: str = "", image: bytes | None = None,
        force: bool = False, announced: bool = False, details: dict | None = None) -> dict:
    url = web_link(url) if (url or "").strip() else ""  # a screenshot needs no link
    if not url and not image:
        raise ValueError("Give a link or a screenshot")
    name = (name or "").strip()[:200]
    kind = image_type(image) if image else None
    key = url_key(url) if url else ""
    with db() as con:
        if not force:
            row = con.execute(
                f"SELECT {FIELDS} FROM ideas WHERE ((? != '' AND url_key=?) OR (? != '' AND lower(name)=lower(?)))"
                " AND (deleted=0 OR ?)",  # you may re-add what you deleted; the scout may not
                (key, key, name, name, by.startswith("Scout"))).fetchone()
            if row:
                raise Duplicate(as_dict(row))
        parts = urlsplit(url)
        cur = con.execute(
            "INSERT INTO ideas (name,url,url_key,notes,added_by,created,image,image_type,announced)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (name or f"{parts.netloc.removeprefix('www.')}{parts.path.rstrip('/')}"[:80] or "Screenshot", url, key,
             (notes or "")[:2000], (by or "Dashboard")[:60], datetime.now(timezone.utc).isoformat(),
             image, kind, int(announced)))
        if details:
            # the first print profile feeds the cost and fit calculation
            first = (details.get("variations") or [{}])[0]
            con.execute("UPDATE ideas SET details=?, grams=?, hours=? WHERE id=?",
                        (json.dumps(details), first.get("grams"), first.get("hours"), cur.lastrowid))
    return get(cur.lastrowid)


def update(idea_id: int, patch: dict) -> dict | None:
    clean = {}
    if "name" in patch and str(patch["name"]).strip():
        clean["name"] = str(patch["name"]).strip()[:200]
    if "notes" in patch:
        clean["notes"] = str(patch["notes"])[:2000]
    if "file_url" in patch:
        link = str(patch["file_url"] or "").strip()
        clean["file_url"] = web_link(link) if link else ""
    if "status" in patch:
        if patch["status"] not in STATUSES:
            raise ValueError("Unknown status")
        clean["status"] = patch["status"]
    for field, largest in NUMBERS.items():
        if field in patch:
            value = None if patch[field] in (None, "") else float(patch[field])
            if value is not None and not 0 <= value <= largest:
                raise ValueError(f"{field.replace('_', ' ').capitalize()} is out of range")
            clean[field] = value
    if "colour" in patch:
        clean["colour"] = str(patch["colour"] or "")[:12]
    if clean:
        with db() as con:
            # column names come from the fixed list above, never from the request
            con.execute(f"UPDATE ideas SET {','.join(k + '=?' for k in clean)} WHERE id=?",
                        (*clean.values(), idea_id))
    return get(idea_id)


def delete(ids: list) -> int:
    """Hidden rather than dropped: an id is never reused (old Telegram buttons carry it)."""
    ids = [int(i) for i in ids]
    with db() as con:
        return sum(con.execute("UPDATE ideas SET deleted=1, image=NULL WHERE id=? AND deleted=0", (i,)).rowcount
                   for i in ids)


def unannounced() -> list:
    with db() as con:
        return [as_dict(r) for r in con.execute(f"SELECT {FIELDS} FROM ideas WHERE announced=0 AND deleted=0 ORDER BY id")]


def mark_announced(idea_id: int):
    with db() as con:
        con.execute("UPDATE ideas SET announced=1 WHERE id=?", (idea_id,))


def added_since(moment: datetime) -> int:
    return sum(datetime.fromisoformat(i["created"]) >= moment for i in all_ideas())


# -- HTTP -------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body, content_type: str = "application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        if self.path == "/orders":
            rows = orders.everything()
            return self._send(200, {"orders": rows, "summary": orders.summary(rows)})
        if self.path == "/plans":
            return self._send(200, {"plans": plans.everything()})
        if self.path == "/ideas":
            rows = all_ideas()
            body = {"ideas": rows, "colours": []}
            if extra:
                try:
                    body.update(extra(rows))
                except Exception as e:  # ideas must still load when Printsbee is down
                    body["stock_error"] = type(e).__name__
            return self._send(200, body)
        m = re.fullmatch(r"/ideas/(\d+)/image", self.path)
        if m:
            with db() as con:
                row = con.execute("SELECT image, image_type FROM ideas WHERE id=?", (int(m[1]),)).fetchone()
            if row and row["image"]:
                return self._send(200, row["image"], row["image_type"])
        self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        m = re.fullmatch(r"/ideas(?:/(\d+))?|/orders(?:/(\d+))?|/plans(?:/(\d+))?|/scout|/ideas/delete|/plans/delete", self.path)
        if not m:
            return self._send(404, {"error": "not found"})
        # Demanding JSON makes browsers refuse cross-site form posts.
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._send(415, {"error": "send JSON"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= MAX_IMAGE * 3 // 2:
                return self._send(413, {"error": "Request is empty or too large"})
            body = json.loads(self.rfile.read(size))
            if self.path == "/scout":
                niche = str(body.get("query", "")).strip()
                if not niche or not find:
                    raise ValueError("Say what kind of product to look for")
                added, failed = find(niche)
                return self._send(200, {"added": added, "failed": failed})
            if self.path == "/ideas/delete":
                return self._send(200, {"deleted": delete(body["ids"])})
            if self.path.startswith("/orders"):
                row = orders.update(int(m[2]), body) if m[2] else orders.add(body)
                return self._send(200, row) if row else self._send(404, {"error": "unknown order"})
            if self.path == "/plans/delete":
                return self._send(200, {"deleted": plans.delete(body["ids"])})
            if self.path.startswith("/plans"):
                row = plans.update(int(m[3]), body) if m[3] else plans.add(body)
                return self._send(200, row) if row else self._send(404, {"error": "unknown plan"})
            if not m[1]:
                image = body.get("image")
                image = base64.b64decode(image.split(",", 1)[-1], validate=True) if image else None
                url, name, notes = body.get("url") or "", body.get("name", ""), body.get("notes", "")
                page = body.get("page")  # sent by the Save to shop button: what the owner's browser saw
                found = {}
                # a known link is refused by add() below, so do not fetch it again
                if lookup and url and (body.get("force") or not known(web_link(url))):
                    found = lookup(url, name, notes, page)
                idea = add(url, found.get("name", name), found.get("notes", notes), body.get("by", ""),
                           image or found.get("image"), bool(body.get("force")), details=found.get("details"))
            else:
                idea = update(int(m[1]), body)
        except Duplicate as e:
            return self._send(409, {"error": f"Already on the board: {e.idea['name']}", "duplicate": e.idea})
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            return self._send(400, {"error": str(e) or "bad request"})
        if not idea:
            return self._send(404, {"error": "unknown idea"})
        if extra:
            try:
                extra([idea])
            except Exception:
                pass  # the change is saved; the next page load fills in the costing
        self._send(200, idea)

    def log_message(self, *args):
        pass


def start(port: int = 8200) -> ThreadingHTTPServer:
    init()
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
