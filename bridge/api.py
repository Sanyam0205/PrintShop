"""JSON API for the Prints tab (status, history, files, assign a spool). Reached only through
the Printsbee fork's /bridge-api proxy; the bridge port is not published."""
import json
import os
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests

import bambu_cloud as bc
import store
from printsbee import Printsbee
from state import STATE

STATE_DIR = os.environ.get("STATE_DIR", "/data")
REGION = os.environ.get("BAMBU_REGION", "global")
PRINTSBEE_URL = os.environ.get("PRINTSBEE_URL", "http://printsbee:8000")
PRINT_COLS = "id,title,grams,status,spool_id,outcome,seen_at,grams_used,end_time,filament_type,color,model_id,profile_id"
DEDUCTED = ("deducted", "deducted_manual")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        m_files = re.fullmatch(r"/prints/([^/]+)/files", url.path)
        if url.path == "/status":
            self._send(200, {
                "dry_run": os.environ.get("DRY_RUN", "true").lower() == "true",
                "poll_seconds": int(os.environ.get("POLL_SECONDS", "300")),
                "printer": os.environ.get("BAMBU_DEVICE_SERIAL", "") or "any",
                "loaded_location": os.environ.get("LOADED_LOCATION", "A1"),
                **STATE,
            })
        elif url.path == "/prints":
            try:
                limit = max(1, min(500, int(parse_qs(url.query).get("limit", ["100"])[0])))
            except ValueError:
                limit = 100
            db = store.connect(STATE_DIR)
            try:
                rows = db.execute(
                    f"SELECT {PRINT_COLS} FROM prints ORDER BY end_time DESC, seen_at DESC, rowid DESC LIMIT ?", (limit,)
                ).fetchall()
            finally:
                db.close()
            self._send(200, {"prints": [dict(r) for r in rows]})
        elif m_files:
            self._files(m_files.group(1))
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        m = re.fullmatch(r"/prints/([^/]+)/assign", urlparse(self.path).path)
        if not m:
            return self._send(404, {"error": "not found"})
        try:
            self._assign(m.group(1), self._body())
        except (ValueError, json.JSONDecodeError):
            self._send(400, {"error": "bad request body"})

    # -- file links ---------------------------------------------------------
    def _files(self, print_id: str):
        db = store.connect(STATE_DIR)
        try:
            row = db.execute("SELECT profile_id, model_id FROM prints WHERE id=?", (print_id,)).fetchone()
        finally:
            db.close()
        if not row:
            return self._send(404, {"error": "unknown print"})
        try:
            token = bc.load_token(STATE_DIR)
            found = bc.task_files(token, REGION, print_id)
            full_url, full_err = (None, "No profile id for this print")
            pid = row["profile_id"] or (found or {}).get("profile_id")
            mid = row["model_id"] or (found or {}).get("model_id")
            if pid and mid:
                full_url, full_err = bc.profile_3mf_url(token, REGION, pid, mid)
        except bc.AuthExpired:
            return self._send(401, {"error": "Bambu token rejected or expired"})
        except FileNotFoundError:
            return self._send(401, {"error": "No Bambu token file"})
        except requests.RequestException as e:
            return self._send(502, {"error": f"Bambu unreachable: {e!r}"})
        self._send(200, {
            "file_3mf": full_url,
            "file_3mf_error": None if full_url else full_err,
            "files": (found or {}).get("files", []),
            "listed": found is not None,   # False: print is older than what Bambu still lists
        })

    # -- assign a spool (and optionally deduct) ------------------------------
    def _assign(self, print_id: str, body: dict):
        spool_id = int(body["spool_id"])
        deduct = bool(body.get("deduct"))
        grams = float(body.get("grams") or 0)
        if deduct and not (0 < grams <= 5000):
            return self._send(400, {"error": "grams must be between 0 and 5000"})
        db = store.connect(STATE_DIR)
        try:
            row = db.execute("SELECT outcome FROM prints WHERE id=?", (print_id,)).fetchone()
            if not row:
                return self._send(404, {"error": "unknown print"})
            if deduct and row["outcome"] in DEDUCTED:
                return self._send(409, {"error": "This print was already deducted from a spool"})
            sm = Printsbee(PRINTSBEE_URL)
            try:
                if requests.get(f"{sm.base}/spool/{spool_id}", timeout=15).status_code != 200:
                    return self._send(404, {"error": f"Spool #{spool_id} not found in Printsbee"})
                if deduct:
                    sm.use_weight(spool_id, grams)
            except requests.RequestException as e:
                return self._send(502, {"error": f"Printsbee error: {e!r}"})
            outcome = "deducted_manual" if deduct else "linked_manual"
            db.execute("UPDATE prints SET spool_id=?, outcome=?, grams_used=? WHERE id=?",
                       (spool_id, outcome, grams if deduct else None, print_id))
            db.commit()
        finally:
            db.close()
        print(f"[{outcome}] print {print_id} spool={spool_id} grams={grams if deduct else '-'}", flush=True)
        self._send(200, {"ok": True, "outcome": outcome})

    def log_message(self, *args):  # keep the container log for real events
        pass


def start(port: int = 8100):
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
