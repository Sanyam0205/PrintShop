"""Run: python3 bot/test_plans.py  (temporary database, local port, no network)."""
import json
import tempfile
import urllib.error
import urllib.request

import ideas

ideas.STATE_DIR = tempfile.mkdtemp()
server = ideas.start(0)
base = f"http://127.0.0.1:{server.server_address[1]}"


def call(path, body=None):
    req = urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


code, a = call("/plans", {"title": " Desk organiser ", "kind": "product", "due": "2027-01-05",
                          "steps": [{"text": "Buy the file"}, {"text": "Test print", "done": True}, {"text": "  "}]})
assert code == 200 and a["title"] == "Desk organiser" and a["stage"] == "todo" and a["updated"] == a["created"]
assert a["steps"] == [{"text": "Buy the file", "done": False}, {"text": "Test print", "done": True}]
assert call("/plans", {"title": ""})[0] == 400
assert call("/plans", {"kind": "print"})[0] == 400
assert call("/plans", {"title": "x", "kind": "nope"})[0] == 400
assert call("/plans", {"title": "x", "stage": "later"})[0] == 400
assert call("/plans", {"title": "x", "due": "soon"})[0] == 400
assert call("/plans", {"title": "x", "steps": "one"})[0] == 400
assert call("/plans", {"title": "x", "steps": ["one"]})[0] == 400
assert call("/plans", {"title": "x", "steps": [{"text": "s"}] * 51})[0] == 400
assert call("/plans/999", {"stage": "doing"})[0] == 404
assert call(f"/plans/{a['id']}", {"title": " "})[0] == 400

done = call(f"/plans/{a['id']}", {"stage": "done"})[1]
assert done["stage"] == "done" and done["done_at"] and done["title"] == "Desk organiser" and len(done["steps"]) == 2
assert call(f"/plans/{a['id']}", {"stage": "doing", "notes": "PLA, white"})[1]["done_at"] == ""
b = call("/plans", {"title": "Second"})[1]
assert b["kind"] == "plan" and b["steps"] == [] and b["due"] == ""
assert [p["id"] for p in call("/plans")[1]["plans"]] == [b["id"], a["id"]]
assert call("/plans/delete", {"ids": [a["id"], 999]})[1] == {"deleted": 1}
assert [p["id"] for p in call("/plans")[1]["plans"]] == [b["id"]]
server.shutdown()
print("ok")
