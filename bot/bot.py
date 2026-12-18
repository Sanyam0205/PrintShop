"""Telegram bot: alerts, commands and product ideas. Reads Printsbee and the bridge over HTTP.

One thread: long-poll Telegram, and once a minute check for things to report. Something is marked
as reported only after Telegram accepted it, so failures and quiet hours simply retry later.
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

import ideas
import linkinfo
import orders
import scout

STATE_DIR = os.environ.get("STATE_DIR", "/data")
PRINTSBEE_URL = os.environ.get("PRINTSBEE_URL", "http://printsbee:8000")
BRIDGE_URL = os.environ.get("BRIDGE_URL", "http://bridge:8100")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
LOW_GRAMS = float(os.environ.get("LOW_STOCK_GRAMS") or 150)
QUIET_FROM, QUIET_TO = map(int, (os.environ.get("QUIET_HOURS") or "22-8").split("-"))
DIGEST_HOUR = 9
WEEKLY_DAY, WEEKLY_HOUR = 6, 18  # Sunday evening
SNOOZE = timedelta(days=3)
LINK = re.compile(r"https?://\S+")
RESTOCK_DAYS = float(os.environ.get("RESTOCK_DAYS") or 7)  # warn this long before running out
RATE_WINDOW = timedelta(days=30)
LOADED_LOCATION = os.environ.get("LOADED_LOCATION") or "A1"


def setting(name: str, default: float) -> float:
    return float(os.environ.get(name) or default)


PRINTER_WATTS = setting("PRINTER_WATTS", 100)          # average while printing, an estimate
ELECTRICITY_RATE = setting("ELECTRICITY_RATE", 8)      # INR per kWh
FAILURE_PERCENT = setting("FAILURE_PERCENT", 10)
PACKAGING_COST = setting("PACKAGING_COST", 10)         # INR per piece
MARKUP_PERCENT = setting("MARKUP_PERCENT", 100)
PRICE_PER_KG = setting("FILAMENT_PRICE_PER_KG", 0)     # used when a spool has no price
HELP = "/stock all filament\n/low what is running low\n/orders filament on the way\n/due open customer orders\n/prints recent prints\nSend a screenshot to save it as a recommendation.\nSend any link to save it; add time and weight if you like: <link> Cable holder 2h 40g\n/shortlist ideas you picked\n/scout [niche] find popular ideas, e.g. /scout desk organisers (or mention me: @bot desk organisers)"


# -- HTTP -------------------------------------------------------------------
def get_json(url: str, body: dict | None = None, timeout: int = 20):
    req = urllib.request.Request(
        url, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def token() -> str:
    with open(os.path.join(STATE_DIR, "telegram_token")) as f:
        return f.read().strip()


def telegram(method: str, body: dict, timeout: int = 20):
    # The URL holds the token: never log it.
    return get_json(f"https://api.telegram.org/bot{token()}/{method}", body, timeout)["result"]


def send(text: str, buttons: list | None = None, ask: bool = False):
    body = {"chat_id": CHAT_ID, "text": text[:4000]}
    if buttons:
        body["reply_markup"] = {"inline_keyboard": [buttons]}
    elif ask:
        body["reply_markup"] = {"force_reply": True}  # opens the reply box
    return telegram("sendMessage", body)


def spools(archived: bool = False) -> list:
    return get_json(f"{PRINTSBEE_URL}/api/v1/spool?allow_archived={str(archived).lower()}")


def prints() -> list:
    return get_json(f"{BRIDGE_URL}/prints?limit=100")["prints"]


# -- state ------------------------------------------------------------------
def load_state() -> dict:
    try:
        with open(os.path.join(STATE_DIR, "state.json")) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_state(state: dict):
    path = os.path.join(STATE_DIR, "state.json")
    with open(path + ".tmp", "w") as f:
        json.dump(state, f)
    os.replace(path + ".tmp", path)


# -- formatting and pure logic ---------------------------------------------
def quiet(now: datetime) -> bool:
    if QUIET_FROM > QUIET_TO:
        return now.hour >= QUIET_FROM or now.hour < QUIET_TO
    return QUIET_FROM <= now.hour < QUIET_TO


def label(spool: dict) -> str:
    f = spool.get("filament") or {}
    parts = [(f.get("vendor") or {}).get("name"), f.get("material"), f.get("name")]
    return " ".join(p for p in parts if p) or f"spool #{spool['id']}"


def colour_key(spool: dict) -> str:
    f = spool.get("filament") or {}
    colour = f.get("color_hex") or f.get("multi_color_hexes") or f"filament{f.get('id')}"
    return hashlib.sha1(f"{f.get('material')}|{colour}".lower().encode()).hexdigest()[:12]


def colours(all_spools: list) -> dict:
    """Stock per material + colour, so a full spare spool means the colour is not low."""
    out = {}
    for s in sorted(all_spools, key=lambda s: s["id"]):
        f = s.get("filament") or {}
        c = out.setdefault(colour_key(s), {"grams": 0.0, "known": True, "days": None})
        # the newest spool of a colour is the one a reorder copies
        c.update(name=label(s), hex=(f.get("color_hex") or "")[:6].lower(), material=(f.get("material") or "").upper(),
                 spool={"filament_id": f.get("id"), "price": s.get("price"),
                        "initial_weight": s.get("initial_weight"), "spool_weight": s.get("spool_weight")})
        c["per_gram"] = cost(s, 1) or c.get("per_gram")
        if s.get("remaining_weight") is None:
            c["known"] = False  # cannot tell how much is left
        else:
            c["grams"] += s["remaining_weight"]
    return out


def forecast(current: dict, all_spools: list, rows: list, now: datetime) -> dict:
    """Fill in "days": stock divided by the average grams per day of the last 30 days."""
    keys = {s["id"]: colour_key(s) for s in all_spools}
    recent = [p for p in since(rows, now, RATE_WINDOW) if str(p.get("status")) == "2"]
    if not recent:
        return current
    # at least a week of history, so one big print on day one does not look like a daily habit
    days = max(7.0, (now - min(map(when, recent))) / timedelta(days=1))
    total = {}
    for p in recent:
        key = keys.get(p.get("spool_id"))
        if not key:  # no spool recorded: match the printed colour and material
            hex_, kind = (p.get("color") or "")[:6].lower(), (p.get("filament_type") or "").upper()
            key = next((k for k, c in current.items() if hex_ and c["hex"] == hex_ and c["material"].startswith(kind)), None)
        if key:
            total[key] = total.get(key, 0) + used(p)
    for key, c in current.items():
        if c["known"] and total.get(key):
            c["days"] = int(c["grams"] / (total[key] / days))
    return current


def stock_now(now: datetime) -> dict:
    current = colours(spools())
    try:
        return forecast(current, spools(archived=True), prints(), now)
    except (OSError, ValueError, KeyError):
        return current  # bridge down: grams still work, the day estimate waits


def level(colour: dict) -> str | None:
    if not colour["known"]:
        return None
    if colour["grams"] < 1:
        return "out"
    soon = colour["days"] is not None and colour["days"] <= RESTOCK_DAYS
    return "low" if soon or colour["grams"] <= LOW_GRAMS else None


def left(colour: dict) -> str:
    if not colour["known"]:
        return "unknown"
    days = f", about {colour['days']} days" if colour["days"] is not None and colour["grams"] >= 1 else ""
    return f"{colour['grams']:.0f} g{days}"


def calc(idea: dict, current: dict, loaded: list) -> dict | None:
    """Cost per piece, suggested price and whether the loaded spool is enough."""
    grams, hours = idea.get("grams"), idea.get("hours")
    if not grams:
        return None
    spool = loaded[0] if len(loaded) == 1 else None
    want = current.get(idea.get("colour") or "")
    out = {"fits": None, "fit_note": f"Put exactly one spool in location {LOADED_LOCATION} to check the fit."}
    if spool:
        remaining = spool.get("remaining_weight")
        if want and colour_key(spool) != idea["colour"]:
            out.update(fits=False, fit_note=f"Load {want['name']} first.")
        elif remaining is not None:
            out.update(fits=remaining >= grams, fit_note=f"Loaded spool has {remaining:.0f} g, this needs {grams:g} g.")
    per_gram = (want["per_gram"] if want else cost(spool, 1)) or PRICE_PER_KG / 1000
    if not per_gram:
        out["price_note"] = "No filament price: set it on the spool, or FILAMENT_PRICE_PER_KG in .env."
        return out
    power = (hours or 0) * PRINTER_WATTS / 1000 * ELECTRICITY_RATE
    total = (grams * per_gram + power) * (1 + FAILURE_PERCENT / 100) + PACKAGING_COST
    out.update(cost=round(total, 2), suggested=round(total * (1 + MARKUP_PERCENT / 100)))
    if idea.get("sell_price") is not None:
        out["margin"] = round(idea["sell_price"] - total, 2)
    if not hours:
        out["price_note"] = "Add print hours to include electricity."
    return out


def ideas_extra(rows: list) -> dict:
    """Stock forecast and costing, merged into the Ideas API answer."""
    current = stock_now(datetime.now().astimezone())
    loaded = [s for s in spools() if s.get("location") == LOADED_LOCATION]
    for idea in rows:
        idea["calc"] = calc(idea, current, loaded)
    return {"colours": [{"key": k, **{n: c[n] for n in ("name", "grams", "days", "known", "hex")}}
                        for k, c in current.items()]}


def cost(spool: dict | None, grams: float) -> float | None:
    if not spool:
        return None
    f = spool.get("filament") or {}
    price = spool.get("price") or f.get("price")
    weight = spool.get("initial_weight") or f.get("weight")
    return grams * price / weight if price and weight else None


def when(p: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(p["end_time"].replace("Z", "+00:00"))
    except (KeyError, AttributeError, ValueError):
        return None


def since(rows: list, now: datetime, span: timedelta) -> list:
    return [p for p in rows if (t := when(p)) and now - span <= t <= now]


def used(p: dict) -> float:
    return p.get("grams_used") or p.get("grams") or 0


def print_message(p: dict, by_id: dict) -> tuple[str, bool]:
    """(text, urgent) for one new print."""
    outcome, title = p.get("outcome") or "", p.get("title")
    spool = by_id.get(p.get("spool_id"))
    left = ""
    if spool and spool.get("remaining_weight") is not None:
        left = f"\n{spool['remaining_weight']:.0f} g left on {label(spool)}"
    if str(p.get("status")) != "2":
        return f"❌ Print failed or cancelled: {title}\nCheck it in the Prints tab. Nothing was deducted.", True
    if outcome.startswith("needs_review"):
        return f"⚠️ Print needs review: {title} ({p.get('grams')} g)\nPick the spool in the Prints tab.", True
    note = " (dry run, not deducted)" if outcome == "dry_run" else ""
    return f"✅ Print finished: {title}\n{used(p):.1f} g{note}{left}", False


def weekly(rows: list, all_spools: list, now: datetime) -> str:
    week = since(rows, now, timedelta(days=7))
    done = [p for p in week if str(p.get("status")) == "2"]
    by_id = {s["id"]: s for s in all_spools}
    costs = [cost(by_id.get(p.get("spool_id")), used(p)) for p in done]
    known = [c for c in costs if c is not None]
    spend = f"₹{sum(known):,.0f} ({len(known)} of {len(done)} prints priced)" if known else "no prices set"
    return (f"📊 Last 7 days\nFinished prints: {len(done)}\nFailed or cancelled: {len(week) - len(done)}\n"
            f"Filament: {sum(map(used, done)):.0f} g\nFilament spend: {spend}")


def stock_text(current: dict, only_low: bool = False) -> str:
    rows = sorted(current.values(), key=lambda c: c["grams"])
    if only_low:
        rows = [c for c in rows if level(c)]
    lines = [f"{c['name']}: {left(c)}" for c in rows]
    return "\n".join(lines) or ("Nothing is low." if only_low else "No spools yet.")


def prints_text(rows: list) -> str:
    return "\n".join(f"{p.get('title')}: {used(p):.1f} g, {p.get('outcome')}" for p in rows[:10]) or "No prints yet."


# -- checks -----------------------------------------------------------------
def check_stock(state: dict, now: datetime):
    alerts = state.setdefault("low", {})
    current = stock_now(now)
    pending = state.setdefault("orders", {})
    for key in [k for k in pending if k in current and current[k]["known"] and not level(current[k])]:
        del pending[key]  # restocked by hand
    for key in [k for k in alerts if k not in current or (current[k]["known"] and not level(current[k]))]:
        del alerts[key]  # restocked or gone: alert afresh next time
    for key, colour in current.items():
        lvl, a = level(colour), alerts.get(key, {})
        if not lvl or quiet(now) or a.get("ordered") or key in pending:
            continue
        snoozed = a.get("until")
        if snoozed and now < datetime.fromisoformat(snoozed):
            continue
        if a.get("level") == lvl and not snoozed:
            continue  # already told
        head = "🔴 Out of" if lvl == "out" else "🟡 Low:"
        send(f"{head} {colour['name']} ({left(colour)} left)",
             [{"text": "Ordered", "callback_data": f"ordered:{key}"},
              {"text": "Snooze 3 days", "callback_data": f"snooze:{key}"}])
        alerts[key] = {"level": lvl}
        save_state(state)


def check_prints(state: dict, now: datetime):
    rows = prints()
    if "seen" not in state:
        if rows:  # first run: do not announce history
            state["seen"] = [p["id"] for p in rows]
            save_state(state)
        return
    seen = set(state["seen"])
    new = [p for p in reversed(rows) if p["id"] not in seen]
    if not new:
        return
    by_id = {s["id"]: s for s in spools(archived=True)}
    for p in new:
        if p.get("outcome") != "baseline":
            text, urgent = print_message(p, by_id)
            if quiet(now) and not urgent:
                continue
            send(text)
        state["seen"] = (state["seen"] + [p["id"]])[-500:]
        save_state(state)


def check_bridge(state: dict, now: datetime):
    status = None
    try:
        status = get_json(f"{BRIDGE_URL}/status")
    except (OSError, ValueError):
        pass
    poll = timedelta(seconds=(status or {}).get("poll_seconds", 300))
    last = (status or {}).get("last_poll")
    if status and last and not status.get("last_error") and now - datetime.fromisoformat(last) < 3 * poll:
        state["bridge_ok"] = now.isoformat()
    state.setdefault("bridge_ok", now.isoformat())
    if status and last and (status.get("auth_expired") or not status.get("token_present")):
        problem = "🔑 Bambu login expired or missing. Paste a new token; prints are not being tracked."
    elif now - datetime.fromisoformat(state["bridge_ok"]) > max(3 * poll, timedelta(minutes=15)):
        problem = "🛑 The bridge has stopped checking for prints. See: docker compose logs bridge"
    elif status and last and not status.get("last_error"):
        problem = None
    else:
        return  # not sure yet: keep whatever was last reported
    if problem == state.get("problem") or quiet(now):
        return
    send(problem or "✅ Print tracking is working again.")
    state["problem"] = problem
    save_state(state)


def check_schedule(state: dict, now: datetime):
    if quiet(now):
        return
    today = now.date().isoformat()
    if now.hour >= DIGEST_HOUR and state.get("digest") != today:
        rows, current = prints(), stock_now(now)
        parts = []
        if any(level(c) for c in current.values()):
            parts.append("Running low:\n" + stock_text(current, only_low=True))
        review = [p for p in rows if str(p.get("outcome")).startswith("needs_review")]
        if review:
            parts.append(f"{len(review)} print(s) waiting for review in the Prints tab.")
        if due := orders.due(orders.everything(), now.date()):
            parts.append("Orders due:\n" + "\n".join(map(orders.line, due)))
        if day := since(rows, now, timedelta(days=1)):
            parts.append(f"Last 24 h: {len(day)} print(s), {sum(map(used, day)):.0f} g sliced.")
        if parts:
            send("☀️ Daily digest\n\n" + "\n\n".join(parts))
        state["digest"] = today
        save_state(state)
    if now.weekday() == WEEKLY_DAY and now.hour >= WEEKLY_HOUR and state.get("weekly") != today:
        added = ideas.added_since(now - timedelta(days=7))
        week = orders.summary(orders.everything(), now.date() - timedelta(days=6))
        money = f"\nSales: {week['sales']}, ₹{week['revenue']:,.0f}, profit ₹{week['profit']:,.0f}\nUnpaid: ₹{week['unpaid']:,.0f}"
        send(weekly(prints(), spools(archived=True), now) + f"\nIdeas added: {added}" + money)
        state["weekly"] = today
        save_state(state)


def idea_buttons(idea_id: int) -> list:
    return [{"text": "⭐ Shortlist", "callback_data": f"short:{idea_id}"}, {"text": "✖ Pass", "callback_data": f"pass:{idea_id}"}]


def idea_text(idea: dict) -> str:
    notes = f"\n{idea['notes']}" if idea.get("notes") else ""
    links = "".join(f"\n{link}" for link in (idea["url"], idea.get("file_url")) if link)
    return f"💡 {idea['added_by']}: {idea['name']}{notes}{links}"


def run_scout(state: dict, now: datetime, niche: str = "") -> int:
    added, failed = scout.run(now, niche)
    if not niche:  # a niche search does not replace the daily run
        state["scout"] = now.date().isoformat()
        save_state(state)
    if failed:
        send("Scout could not read: " + ", ".join(failed))
    return added


def check_scout(state: dict, now: datetime):
    """Once a day; what it adds is announced by check_ideas."""
    if not quiet(now) and now.hour >= DIGEST_HOUR and state.get("scout") != now.date().isoformat():
        run_scout(state, now)


def check_ideas(state: dict, now: datetime, asked: bool = False):
    """Announce new ideas; straight away if someone in the group asked for them."""
    if quiet(now) and not asked:
        return
    for idea in ideas.unannounced():
        send(idea_text(idea), idea_buttons(idea["id"]))
        ideas.mark_announced(idea["id"])


def photo(message: dict) -> bytes | None:
    sizes = [p for p in message.get("photo", []) if p.get("file_size", 0) <= ideas.MAX_IMAGE]
    if not sizes:
        return None
    path = telegram("getFile", {"file_id": sizes[-1]["file_id"]})["file_path"]
    # The URL holds the token: never log it.
    with urllib.request.urlopen(f"https://api.telegram.org/file/bot{token()}/{path}", timeout=30) as r:
        return r.read(ideas.MAX_IMAGE + 1)


def add_idea(words: list, message: dict, by: str):
    if len(words) < 2:
        send("Send it like this: /idea <link> <name>")
        return
    try:
        url, text = ideas.web_link(words[1]), " ".join(words[2:])
        found = {} if ideas.known(url) else linkinfo.lookup(url, text)
        idea = ideas.add(url, found.get("name", ""), found.get("notes", ""), by, photo(message) or found.get("image"),
                         announced=True, details=found.get("details"))
    except ideas.Duplicate as e:
        send(f"Already on the board: {e.idea['name']} ({e.idea['status']})")
    except ValueError as e:
        send(str(e))
    else:
        send(idea_text(idea), idea_buttons(idea["id"]))


# -- screenshots ------------------------------------------------------------
def remember(state: dict, message: dict | None, draft: dict):
    """Ties a question we asked to what it was about, so the button or reply finds it."""
    drafts = state.setdefault("drafts", {})
    drafts[str((message or {}).get("message_id"))] = draft
    for old in list(drafts)[:-30]:  # unanswered questions do not pile up
        del drafts[old]
    save_state(state)


def offer_screenshot(state: dict, message: dict, words: list, by: str):
    asked = send("Save this as a recommendation?", [{"text": "💾 Save", "callback_data": "save:0"},
                                                    {"text": "Ignore", "callback_data": "drop:0"}])
    remember(state, asked, {"photo": message["photo"], "by": by, "name": " ".join(words)})


def save_screenshot(state: dict, draft: dict, text: str):
    link = LINK.search(text)
    name, hours, grams = linkinfo.typed(LINK.sub("", text))
    try:
        idea = ideas.add("", name, "", draft["by"], photo(draft), force=True, announced=True)
        idea = ideas.update(idea["id"], {"hours": hours, "grams": grams, "file_url": link[0] if link else ""})
    except ValueError as e:
        send(str(e))
        return
    buttons = idea_buttons(idea["id"])
    if link:
        send(idea_text(idea), buttons)
        return
    asked = send(f"Saved “{idea['name']}” for review. Do you have the link to the file? Reply to this with it.",
                 [{"text": "Not yet", "callback_data": f"nofile:{idea['id']}"}, *buttons])
    remember(state, asked, {"idea": idea["id"]})


def answer_question(state: dict, key: str, text: str):
    """A reply to "what is it called?" or "do you have the file link?"."""
    draft = state["drafts"][key]
    if "idea" not in draft:
        del state["drafts"][key]
        save_state(state)
        save_screenshot(state, draft, text)
        return
    link = LINK.search(text)
    if not link:
        send("No link in that. Reply with one, or add it later on the Ideas tab.")
        return
    try:
        idea = ideas.update(draft["idea"], {"file_url": link[0]})
    except ValueError as e:
        send(str(e))
        return
    del state["drafts"][key]
    save_state(state)
    send(f"📎 File link saved for {idea['name']}." if idea else "That idea is gone.")


def arrived_button(key: str) -> list:
    return [{"text": "📦 Arrived", "callback_data": f"arrived:{key}"}]


def order(state: dict, key: str, now: datetime) -> str:
    colour = colours(spools(archived=True)).get(key)
    if not colour:
        return "That filament is no longer in Printsbee."
    pending = state.setdefault("orders", {})
    if key not in pending:
        pending[key] = {"name": colour["name"], "spool": colour["spool"], "at": now.date().isoformat()}
        save_state(state)
        send(f"🚚 Ordered: {colour['name']}. Press Arrived when it is here.", arrived_button(key))
    return "Marked as ordered."


def arrive(state: dict, key: str) -> str:
    item = state.get("orders", {}).get(key)
    if not item:
        return "Already added, or no longer on order."
    body = {k: v for k, v in item["spool"].items() if v is not None}
    get_json(f"{PRINTSBEE_URL}/api/v1/spool", body)  # raises on failure, so the order stays
    del state["orders"][key]
    state.get("low", {}).pop(key, None)
    save_state(state)
    send(f"✅ Added a new spool of {item['name']}.")
    return "Added to Printsbee."


# -- incoming ---------------------------------------------------------------
def handle(update: dict, state: dict, now: datetime):
    query = update.get("callback_query")
    message = (query or update).get("message") or {}
    chat = str((message.get("chat") or {}).get("id", ""))
    if not CHAT_ID:
        if chat:
            print(f"Message from chat id {chat}. Put TELEGRAM_CHAT_ID={chat} in .env if that is your group.", flush=True)
        return
    if chat != CHAT_ID:
        return  # everyone else is ignored
    person = ((query or message).get("from") or {})
    name = "" if person.get("is_bot") else person.get("first_name", "")
    if query:
        action, _, key = query.get("data", "").partition(":")
        if action in ("short", "pass"):
            idea = ideas.update(int(key), {"status": "shortlist" if action == "short" else "rejected"})
            reply = f"Saved. {idea['name']} is {idea['status']}." if idea else "That idea is gone."
            telegram("answerCallbackQuery", {"callback_query_id": query["id"], "text": reply[:200]})
            return
        if action in ("save", "drop", "nofile"):
            draft = state.get("drafts", {}).pop(str(message.get("message_id")), None)
            save_state(state)
            reply = "No problem. Add it later on the Ideas tab." if action == "nofile" else "Ignored."
            if action == "save":
                reply = "Saving." if draft else "That question has expired; send the screenshot again."
            telegram("answerCallbackQuery", {"callback_query_id": query["id"], "text": reply})
            if action == "save" and draft:
                if draft["name"]:  # the caption was the name
                    save_screenshot(state, draft, draft["name"])
                else:
                    remember(state, send("What is the product called? Reply to this message.", ask=True), draft)
            return
        alert = state.get("low", {}).get(key)
        reply = "This alert is no longer active."
        if action == "arrived":
            reply = arrive(state, key)
        elif alert and action == "ordered":
            reply = order(state, key, now)
        elif alert and action == "snooze":
            alert["until"] = (now + SNOOZE).isoformat()
            reply = "Snoozed for 3 days."
        save_state(state)
        telegram("answerCallbackQuery", {"callback_query_id": query["id"], "text": reply})
        return
    said = (message.get("text") or message.get("caption") or "").split()
    words = [w for w in said if not re.fullmatch(r"@\w+bot", w, re.I)]  # "@our_bot <link>" addresses us
    command = words[0].split("@")[0].lower() if words else ""
    asked = str((message.get("reply_to_message") or {}).get("message_id"))
    if words and not command.startswith("/") and asked in state.get("drafts", {}):
        answer_question(state, asked, " ".join(words))
    elif command == "/stock":
        send(stock_text(stock_now(now)))
    elif command == "/low":
        send(stock_text(stock_now(now), only_low=True))
    elif command == "/orders":
        pending = state.get("orders", {})
        for key, item in pending.items():
            send(f"🚚 {item['name']}, ordered {item['at']}", arrived_button(key))
        if not pending:
            send("Nothing on order.")
    elif command == "/due":
        rows = sorted((r for r in orders.everything() if r["status"] == "open"), key=lambda r: r["due"] or "9999")
        send("\n".join(map(orders.line, rows)) or "No open orders.")
    elif command == "/prints":
        send(prints_text(prints()))
    elif command == "/idea":
        add_idea(words, message, name)
    elif command == "/shortlist":
        picked = [i for i in ideas.all_ideas() if i["status"] == "shortlist"]
        send("\n\n".join(f"{i['name']}\n{i['url']}" for i in picked[:15]) or "Nothing shortlisted yet.")
    elif command == "/scout" or (words != said and words and not command.startswith("/")
                                 and not LINK.search(" ".join(words))):  # "@our_bot desk organisers"
        niche = " ".join(words[1:] if command == "/scout" else words)
        added = run_scout(state, now, niche)
        about = f" for “{niche}”" if niche else ""
        send(f"Scout added {added} new idea(s){about}." if added else f"Scout found nothing new{about}.")
        check_ideas(state, now, asked=True)
    elif not command.startswith("/") and (link := LINK.search(" ".join(words))):
        # any link shared into the group; needs the bot's privacy mode off in @BotFather
        add_idea(["/idea", link[0], *(w for w in words if w != link[0])], message, name)
    elif message.get("photo") and not command.startswith("/"):
        offer_screenshot(state, message, words, name)
    elif command in ("/start", "/help"):
        send(HELP)


def attempt(what: str, fn, *args):
    """Run one step; a failure is logged and retried on a later loop."""
    try:
        fn(*args)
    except urllib.error.HTTPError as e:
        print(f"{what}: HTTP {e.code}", flush=True)
    except Exception as e:  # keep the loop alive; type only, so the token URL never reaches the log
        print(f"{what}: {type(e).__name__}", flush=True)


def main():
    print(f"bot started, chat={CHAT_ID or 'not set'}, low<={LOW_GRAMS:g} g, quiet={QUIET_FROM}-{QUIET_TO}", flush=True)
    ideas.extra = ideas_extra
    ideas.lookup = linkinfo.lookup
    ideas.find = lambda niche: scout.run(datetime.now().astimezone(), niche)
    ideas.start()  # the dashboard works even before Telegram is set up
    state = load_state()
    checked = 0.0
    while True:
        try:
            updates = telegram("getUpdates", {"offset": state.get("offset", 0), "timeout": 30}, timeout=45)
        except FileNotFoundError:
            print("No Telegram token yet (data/bot/telegram_token).", flush=True)
            time.sleep(60)
            continue
        except Exception as e:
            print(f"telegram: {getattr(e, 'code', type(e).__name__)}", flush=True)
            time.sleep(15)
            updates = []
        for u in updates:
            state["offset"] = u["update_id"] + 1
            attempt("command", handle, u, state, datetime.now().astimezone())
            save_state(state)
        if CHAT_ID and time.monotonic() - checked >= 60:
            checked = time.monotonic()
            now = datetime.now().astimezone()
            for check in (check_bridge, check_prints, check_stock, check_scout, check_ideas, check_schedule):
                attempt(check.__name__, check, state, now)


if __name__ == "__main__":
    main()
