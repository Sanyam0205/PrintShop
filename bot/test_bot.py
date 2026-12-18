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
ideas.init()  # also creates the sales table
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
bot.handle(press, state, NOON)  # a second press does not order twice
assert len(sent) == 3 and "Ordered" in sent[2][0]
stock[:] = [spool(1, 0)]
bot.check_stock(state, NOON + timedelta(days=9))
assert len(sent) == 3

# Arrived adds one spool, once; a failure keeps the order.
posted = []
press["callback_query"]["data"] = sent[2][1][0]["callback_data"]
real_get = bot.get_json


def down(*a, **k):
    raise OSError


bot.get_json = down
bot.attempt("x", bot.handle, press, state, NOON)
assert state["orders"]
bot.get_json = lambda url, body=None, **k: posted.append(body)
bot.handle(press, state, NOON)
bot.handle(press, state, NOON)
assert posted == [{"filament_id": 1, "price": 1000, "initial_weight": 1000}] and not state["orders"]
bot.get_json = real_get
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

# Forecast: 70 g in the last week of history is 10 g a day.
day = [{**job("9"), "grams": 70.0}]
current = bot.forecast(bot.colours([spool(1, 300)]), [spool(1, 300)], day, NOON)
colour = next(iter(current.values()))
assert colour["days"] == 30 and bot.level(colour) is None
colour["days"] = 5
assert bot.level(colour) == "low"  # running out soon counts as low before 150 g

# Costing: 100 g at 1 per g + 5 h x 100 W x 8 = 4; +10% failures; +10 packaging.
one = [spool(1, 300)]
idea = {"grams": 100, "hours": 5, "colour": "", "sell_price": 200}
got = bot.calc(idea, bot.colours(one), one)
assert got["fits"] and got["cost"] == 124.4 and got["suggested"] == 249 and got["margin"] == 75.6
assert bot.calc({**idea, "grams": 400}, bot.colours(one), one)["fits"] is False
other = bot.colours([spool(2, 500, "000000")])
assert "Load" in bot.calc({**idea, "colour": next(iter(other))}, other, one)["fit_note"]
assert bot.calc({"grams": None}, {}, one) is None
priced = {"id": 5, "remaining_weight": 500, "filament": {"id": 5, "material": "PLA", "color_hex": "111111", "price": 2000, "weight": 1000}}
chosen = bot.colours([priced])
assert bot.calc({"grams": 10, "colour": next(iter(chosen))}, chosen, [])["cost"] == 32.0  # filament-level price

# Digest and weekly summary go out once.
sent.clear()
sunday = NOON.replace(day=20, hour=19)
bot.check_schedule(state, sunday)
bot.check_schedule(state, sunday)
assert [t[0][0] for t in sent][-1] == "📊" and len(sent) == 2
assert "₹" in bot.weekly(rows, stock, NOON)
print("ok")
