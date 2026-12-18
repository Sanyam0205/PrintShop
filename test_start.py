"""Run: python3 test_start.py  (short-lived stand-in processes)."""
import sys
import tempfile
import threading
import time

import start

folder = tempfile.mkdtemp()


def job(code: str, env: dict | None = None):
    return ([sys.executable, "-c", code], folder, env or {})


# a crashing side service is restarted; the main one ending stops everything and sets the exit code
started = time.monotonic()
code = start.run({
    "main": job("import time; time.sleep(1.5); raise SystemExit(3)"),
    "side": job("import os; open(os.environ['MARK'], 'a').write('x')", {"MARK": "runs"}),
    "forever": job("import time; time.sleep(60)"),
}, threading.Event(), delay=0.1)
assert code == 3 and time.monotonic() - started < 10
with open(f"{folder}/runs") as f:
    assert len(f.read()) >= 2

# a stop request ends it cleanly
stop = threading.Event()
threading.Timer(0.5, stop.set).start()
assert start.run({"main": job("import time; time.sleep(60)")}, stop) == 0
print("ok")
