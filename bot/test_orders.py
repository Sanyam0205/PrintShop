"""Run: python3 bot/test_orders.py  (temporary database, local port, no network)."""
import json
import tempfile
import urllib.error
import urllib.request
from datetime import date, timedelta

import bot
import ideas
import orders

ideas.STATE_DIR = bot.STATE_DIR = tempfile.mkdtemp()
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


today = date.today()
soon = (today + timedelta(days=1)).isoformat()
later = (today + timedelta(days=9)).isoformat()
code, a = call("/orders", {"item": "Cable holder", "customer": "Test A", "qty": 2, "price": "300", "cost": 90,
                           "due": soon, "channel": "Instagram"})
assert code == 200 and a["status"] == "open" and a["paid"] is False
b = call("/orders", {"item": "Vase", "price": 500, "due": later})[1]
assert call("/orders", {"item": ""})[0] == 400
assert call("/orders", {"item": "x", "qty": 0})[0] == 400
assert call("/orders", {"item": "x", "due": "tomorrow"})[0] == 400
assert call(f"/orders/{a['id']}", {"status": "nope"})[0] == 400
assert call("/orders/999", {"paid": True})[0] == 404
assert [r["id"] for r in orders.due(orders.everything(), today)] == [a["id"]]

got = call("/orders")[1]
assert got["summary"]["sales"] == 0 and got["summary"]["unpaid"] == 800
call(f"/orders/{a['id']}", {"status": "done", "paid": True})
s = call("/orders")[1]["summary"]
assert (s["revenue"], s["profit"], s["unpaid"]) == (300, 210, 500) and s["best"] == [["Cable holder", 2]]
call(f"/orders/{b['id']}", {"status": "cancelled"})
assert call("/orders")[1]["summary"]["unpaid"] == 0

# Telegram: /due and the digest line
sent = []
bot.CHAT_ID = "-100"
bot.send = lambda text, buttons=None: sent.append(text)
bot.spools = lambda archived=False: []
bot.prints = lambda: []
call("/orders", {"item": "Keychain", "customer": "Test B", "due": today.isoformat()})
bot.handle({"message": {"chat": {"id": -100}, "text": "/due"}}, {}, bot.datetime.now().astimezone())
assert "Keychain for Test B" in sent[0]
sent.clear()
bot.check_schedule({"weekly": today.isoformat()}, bot.datetime.now().astimezone().replace(hour=10))
assert len(sent) == 1 and "Keychain" in sent[0]
server.shutdown()
print("ok")
