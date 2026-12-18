"""Polls Bambu cloud print history and deducts grams from the spool in LOADED_LOCATION."""
import os
import time

import api
import bambu_cloud as bc
import store
from printsbee import Printsbee
from state import STATE

STATE_DIR = os.environ.get("STATE_DIR", "/data")
REGION = os.environ.get("BAMBU_REGION", "global")
SERIAL = os.environ.get("BAMBU_DEVICE_SERIAL", "").strip()
POLL = int(os.environ.get("POLL_SECONDS", "300"))
LOADED = os.environ.get("LOADED_LOCATION", "A1")
DRY_RUN = os.environ.get("DRY_RUN", "true").lower() == "true"
FINISHED = {2}   # confirmed: finished prints show status 2 and successPrinted true

db = store.connect(STATE_DIR)
store.init(db)
printsbee = Printsbee(os.environ["PRINTSBEE_URL"])


def seen(task_id: str) -> bool:
    return db.execute("SELECT 1 FROM prints WHERE id=?", (task_id,)).fetchone() is not None


def record(t: dict, spool_id, outcome: str, grams_used=None):
    db.execute(
        "INSERT INTO prints (id,title,grams,status,spool_id,outcome,grams_used,model_id,profile_id,end_time,filament_type,color)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (t["id"], t["title"], t["grams"], str(t["status"]), spool_id, outcome, grams_used,
         t.get("model_id"), t.get("profile_id"), t.get("end"), t.get("filament_type"), t.get("color")),
    )
    db.commit()
    print(f"[{outcome}] {t['title']} | {t['grams']} g | status={t['status']} | spool={spool_id}", flush=True)


def handle(t: dict):
    if t["status"] not in FINISHED:
        # Not finished (cancelled/failed): cloud reports full sliced weight, so only log an estimate.
        est = bc.estimate_used(t)
        record(t, None, f"needs_review_est_{est}g")
        return
    spools = printsbee.spools_in_location(LOADED)
    if len(spools) != 1:
        record(t, None, f"needs_review_loaded_spools={len(spools)}")
        return
    spool = spools[0]
    material = ((spool.get("filament") or {}).get("material") or "").upper()
    if material and t["filament_type"] and material != t["filament_type"].upper():
        record(t, spool["id"], f"needs_review_type_mismatch_{material}_vs_{t['filament_type']}")
        return
    if DRY_RUN:
        record(t, spool["id"], "dry_run")
        return
    printsbee.use_weight(spool["id"], t["grams"])
    record(t, spool["id"], "deducted", grams_used=t["grams"])


def main():
    print(f"bridge started, dry_run={DRY_RUN}, poll={POLL}s, printer={SERIAL or 'any'}", flush=True)
    api.start()
    while True:
        try:
            token = bc.load_token(STATE_DIR)
            STATE["token_present"] = True
            tasks = [bc.normalise(r) for r in reversed(bc.fetch_tasks(token, REGION))]  # oldest first
            tasks = [t for t in tasks if not (SERIAL and t["device"] and t["device"] != SERIAL)]
            if db.execute("SELECT COUNT(*) FROM prints").fetchone()[0] == 0:
                # First run: mark existing history as already handled so old prints are never deducted.
                for t in tasks:
                    record(t, None, "baseline")
            else:
                for t in tasks:
                    if seen(t["id"]):
                        store.touch_meta(db, t)
                    else:
                        handle(t)
            STATE.update(last_poll=api.now_iso(), last_error=None, auth_expired=False)
        except FileNotFoundError:
            STATE.update(token_present=False, last_poll=api.now_iso())
            print("No Bambu token file yet (data/bridge/bambu_token).", flush=True)
        except bc.AuthExpired:
            STATE.update(auth_expired=True, last_poll=api.now_iso())
            print("Bambu token rejected or expired. Re-copy the token cookie.", flush=True)
        except Exception as e:  # keep the loop alive
            STATE.update(last_error=repr(e), last_poll=api.now_iso())
            print(f"error: {e!r}", flush=True)
        time.sleep(POLL)


if __name__ == "__main__":
    main()
