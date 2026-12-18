"""Run: python3 bot/test_ideas.py  (temporary database, local port, no network)."""
import base64
import json
import tempfile
import urllib.error
import urllib.request

import bot
import ideas

ideas.STATE_DIR = bot.STATE_DIR = tempfile.mkdtemp()
server = ideas.start(0)
base = f"http://127.0.0.1:{server.server_address[1]}"
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n0000").decode()


def call(path, body=None, ctype="application/json"):
    req = urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(),
                                 {"Content-Type": ctype})
    try:
        with urllib.request.urlopen(req) as r:
            data = r.read()
            return r.status, (json.loads(data) if r.headers["Content-Type"] == "application/json" else data)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


link = "https://www.instagram.com/reel/abc/?igsh=zz"
code, idea = call("/ideas", {"url": link, "name": "Cable holder", "image": PNG})
assert code == 200 and idea["status"] == "new" and idea["has_image"]
assert call(f"/ideas/{idea['id']}/image")[1].startswith(b"\x89PNG")

# duplicates, bad links, bad pictures, cross-site style posts
assert call("/ideas", {"url": "https://instagram.com/reel/abc"})[0] == 409
assert call("/ideas", {"url": "https://x.com/other", "name": "cable HOLDER"})[0] == 409
assert call("/ideas", {"url": "https://instagram.com/reel/abc", "force": True})[0] == 200
assert call("/ideas", {"url": "javascript:alert(1)"})[0] == 400
assert call("/ideas", {"url": "https://x.com/1", "image": base64.b64encode(b"<svg/>").decode()})[0] == 400
assert call("/ideas", {"url": "https://x.com/1"}, "text/plain")[0] == 415
assert call(f"/ideas/{idea['id']}", {"status": "nope"})[0] == 400
assert call("/ideas/999", {"status": "listed"})[0] == 404

assert call(f"/ideas/{idea['id']}", {"status": "shortlist"})[1]["status"] == "shortlist"

assert call(f"/ideas/{idea['id']}", {"grams": "40", "hours": "2", "sell_price": "150"})[1]["grams"] == 40
assert call(f"/ideas/{idea['id']}", {"grams": "-1"})[0] == 400


def broken(rows):
    raise OSError


ideas.extra = broken
assert call("/ideas")[1]["stock_error"] == "OSError" and call("/ideas")[1]["ideas"]
ideas.extra = None

# Telegram: announce once, add with /idea, vote with a button
sent = []
bot.CHAT_ID = "-100"
bot.send = lambda text, buttons=None: sent.append((text, buttons))
bot.telegram = lambda *a, **k: {}
noon = bot.datetime(2026, 12, 18, 12, 0).astimezone()
bot.check_ideas({}, noon.replace(hour=23))
assert not sent
bot.check_ideas({}, noon)
bot.check_ideas({}, noon)
assert len(sent) == 2 and "Cable holder" in sent[0][0]


def message(text, name="Asha"):
    return {"message": {"chat": {"id": -100}, "from": {"first_name": name}, "text": text}}


sent.clear()
bot.handle(message("/idea https://x.com/vase Wavy vase"), {}, noon)
assert "Wavy vase" in sent[0][0] and ideas.all_ideas()[0]["added_by"] == "Asha"
bot.check_ideas({}, noon)
assert len(sent) == 1  # the reply was the announcement
bot.handle(message("/idea https://x.com/vase"), {}, noon)
assert "Already" in sent[1][0]
bot.handle(message("/idea"), {}, noon)
assert "/idea <link>" in sent[2][0]
new = ideas.all_ideas()[0]
bot.handle({"callback_query": {"id": "1", "data": f"short:{new['id']}", "message": {"chat": {"id": -100}}}}, {}, noon)
assert ideas.get(new["id"])["status"] == "shortlist"
# delete: gone from the board, its id is not reused, you may re-add it but the scout may not
last = ideas.all_ideas()[0]
assert call("/ideas/delete", {"ids": [last["id"]]}) [1] == {"deleted": 1}
assert ideas.get(last["id"]) is None and last["id"] not in [i["id"] for i in ideas.all_ideas()]
try:
    ideas.add(last["url"], last["name"], by="Scout · YouTube")
    raise AssertionError("scout re-added a deleted idea")
except ideas.Duplicate:
    pass
assert ideas.add(last["url"], last["name"], by="Asha")["id"] > last["id"]
assert call("/ideas/delete", {})[0] == 400
server.shutdown()
print("ok")
