"""Run: python3 bot/test_bot.py  (no network; Printsbee, bridge and Telegram are faked)."""
import tempfile
from datetime import datetime, timedelta, timezone

import bot
import ideas

IST = timezone(timedelta(hours=5, minutes=30))
NOON = datetime(2026, 12, 18, 12, 0, tzinfo=IST)  # a Friday
NIGHT = NOON.replace(hour=23)

sent = []
stock = []
rows = []
bot.STATE_DIR = ideas.STATE_DIR = tempfile.mkdtemp()
ideas.init()
bot.CHAT_ID = "-100"
bot.send = lambda text, buttons=None: sent.append((text, buttons))
bot.telegram = lambda *a, **k: {}
bot.spools = lambda archived=False: stock
bot.prints = lambda: rows


def spool(i, grams, hex_="FFFFFF"):
    return {"id": i, "remaining_weight": grams, "price": 1000, "initial_weight": 1000,
            "filament": {"id": i, "material": "PLA", "name": f"c{hex_}", "color_hex": hex_}}


def job(i, outcome="dry_run", status="2"):
    return {"id": i, "title": f"job{i}", "grams": 10.0, "status": status, "outcome": outcome,
            "spool_id": 1, "end_time": "2026-12-18T05:00:00Z"}


# A full spare spool of the same colour means it is not low.
state = {}
stock[:] = [spool(1, 20), spool(2, 900)]
bot.check_stock(state, NOON)
assert not sent

# Low alerts once, waits out quiet hours, respects the buttons.
stock[:] = [spool(1, 100)]
bot.check_stock(state, NIGHT)
assert not sent
bot.check_stock(state, NOON)
bot.check_stock(state, NOON)
assert len(sent) == 1 and "Low" in sent[0][0]
data = sent[0][1][1]["callback_data"]
assert len(data.encode()) <= 64
press = {"callback_query": {"id": "1", "data": data, "message": {"chat": {"id": -999}}}}
bot.handle(press, state, NOON)
assert "until" not in list(state["low"].values())[0]  # strangers are ignored
press["callback_query"]["message"]["chat"]["id"] = -100
bot.handle(press, state, NOON)
bot.check_stock(state, NOON + timedelta(days=1))
assert len(sent) == 1
bot.check_stock(state, NOON + timedelta(days=4))
assert len(sent) == 2
press["callback_query"]["data"] = data.replace("snooze", "ordered")
bot.handle(press, state, NOON)
stock[:] = [spool(1, 0)]
bot.check_stock(state, NOON + timedelta(days=9))
assert len(sent) == 2
stock[:] = [spool(1, 800)]
bot.check_stock(state, NOON)
assert state["low"] == {}

# History is silent; new finished prints wait for morning, failures do not.
sent.clear()
rows[:] = [job("1", "baseline")]
bot.check_prints(state, NOON)
rows[:] = [job("3", "needs_review_est_2g", "3"), job("2"), job("1", "baseline")]
bot.check_prints(state, NIGHT)
assert len(sent) == 1 and "failed" in sent[0][0]
bot.check_prints(state, NOON)
bot.check_prints(state, NOON)
assert len(sent) == 2 and "800 g left" in sent[1][0]

# A failed send is retried.
rows.insert(0, job("4"))
good = bot.send


def broken(*a):
    raise OSError


bot.send = broken
bot.attempt("x", bot.check_prints, state, NOON)
bot.send = good
bot.check_prints(state, NOON)
assert "job4" in sent[-1][0]

# Bridge: expired login is reported once, then recovery, then a stale bridge.
sent.clear()
status = {"poll_seconds": 300, "last_poll": NOON.isoformat(), "auth_expired": True, "token_present": True,
          "last_error": None}
bot.get_json = lambda *a, **k: status
bot.check_bridge(state, NOON)
bot.check_bridge(state, NOON)
status["auth_expired"] = False
bot.check_bridge(state, NOON)
assert [t[0][0] for t in sent] == ["🔑", "✅"]
sent.clear()
bot.check_bridge(state, NOON + timedelta(hours=1))  # last_poll is now old
assert len(sent) == 1 and "stopped" in sent[0][0]

# Digest and weekly summary go out once.
sent.clear()
sunday = NOON.replace(day=20, hour=19)
bot.check_schedule(state, sunday)
bot.check_schedule(state, sunday)
assert [t[0][0] for t in sent][-1] == "📊" and len(sent) == 2
assert "₹" in bot.weekly(rows, stock, NOON)
print("ok")
