"""Customer orders and the sales log: one table, a delivered order is a sale. Lives in ideas.db."""
from datetime import date, timedelta

import ideas

STATUSES = ("open", "done", "cancelled")
TEXT = ("customer", "item", "colour", "channel")
NUMBERS = {"qty": 10_000, "price": 10_000_000, "cost": 10_000_000}  # price and cost are totals, INR
REMIND = timedelta(days=1)


def init():
    with ideas.db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS sales (
          id INTEGER PRIMARY KEY, customer TEXT DEFAULT '', item TEXT, colour TEXT DEFAULT '',
          channel TEXT DEFAULT '', qty REAL DEFAULT 1, price REAL, cost REAL, due TEXT DEFAULT '',
          paid INTEGER DEFAULT 0, status TEXT DEFAULT 'open', created TEXT, done_at TEXT DEFAULT '')""")


def clean(body: dict) -> dict:
    """Validated columns from a request; unknown keys are dropped."""
    out = {}
    for name in TEXT:
        if name in body:
            out[name] = str(body[name] or "").strip()[:200]
    for name, largest in NUMBERS.items():
        if name in body:
            value = None if body[name] in (None, "") else float(body[name])
            if value is not None and not 0 <= value <= largest:
                raise ValueError(f"{name.capitalize()} is out of range")
            out[name] = value
    if "due" in body:
        out["due"] = date.fromisoformat(body["due"]).isoformat() if body["due"] else ""
    if "paid" in body:
        out["paid"] = int(bool(body["paid"]))
    if "status" in body:
        if body["status"] not in STATUSES:
            raise ValueError("Unknown status")
        out["status"] = body["status"]
        out["done_at"] = date.today().isoformat() if body["status"] == "done" else ""
    if out.get("item") == "" or ("qty" in out and not out["qty"]):
        raise ValueError("Give an item and a quantity above 0")
    return out


def everything() -> list:
    with ideas.db() as con:
        return [{**dict(r), "paid": bool(r["paid"])} for r in con.execute("SELECT * FROM sales ORDER BY id DESC")]


def get(order_id: int) -> dict | None:
    return next((r for r in everything() if r["id"] == order_id), None)


def add(body: dict) -> dict:
    row = clean({"qty": 1, "status": "open", **body})
    if not row.get("item"):
        raise ValueError("Give an item")
    row["qty"] = row["qty"] or 1
    row["created"] = date.today().isoformat()
    with ideas.db() as con:
        # column names come from clean() and the line above, never from the request
        cur = con.execute(f"INSERT INTO sales ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
    return get(cur.lastrowid)


def update(order_id: int, body: dict) -> dict | None:
    row = clean(body)
    if row:
        with ideas.db() as con:
            con.execute(f"UPDATE sales SET {','.join(k + '=?' for k in row)} WHERE id=?", (*row.values(), order_id))
    return get(order_id)


def due(rows: list, today: date) -> list:
    """Open orders due by tomorrow, including overdue ones, soonest first."""
    limit = (today + REMIND).isoformat()
    return sorted((r for r in rows if r["status"] == "open" and r["due"] and r["due"] <= limit), key=lambda r: r["due"])


def line(r: dict) -> str:
    who = f" for {r['customer']}" if r["customer"] else ""
    when = f", due {r['due']}" if r["due"] else ""
    money = f", ₹{r['price']:,.0f} {'paid' if r['paid'] else 'unpaid'}" if r["price"] is not None else ""
    return f"{r['qty']:g} x {r['item']}{who}{when}{money}"


def summary(rows: list, since: date | None = None) -> dict:
    """Totals over delivered orders. Profit counts only sales with both price and cost."""
    sold = [r for r in rows if r["status"] == "done" and (not since or r["done_at"] >= since.isoformat())]
    best, channels = {}, {}
    for r in sold:
        best[r["item"]] = best.get(r["item"], 0) + r["qty"]
        if r["channel"]:
            channels[r["channel"]] = channels.get(r["channel"], 0) + (r["price"] or 0)
    costed = [r for r in sold if r["price"] is not None and r["cost"] is not None]
    return {
        "sales": len(sold),
        "revenue": sum(r["price"] or 0 for r in sold),
        "profit": round(sum(r["price"] - r["cost"] for r in costed), 2),
        "costed": len(costed),
        "unpaid": sum(r["price"] or 0 for r in rows if r["status"] != "cancelled" and not r["paid"]),
        "best": sorted(best.items(), key=lambda x: -x[1])[:5],
        "channels": sorted(channels.items(), key=lambda x: -x[1]),
    }
