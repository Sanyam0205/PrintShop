"""Runs Printsbee, the bridge and the bot in one container.

The first service is the one the container lives for: if it exits, everything stops and Docker restarts
the container. The others are restarted on their own, so a crashing bot does not take Printsbee down.
"""
import os
import signal
import subprocess
import sys
import threading
import time

PYTHON = "/usr/local/bin/python3"  # the system one: Printsbee's virtualenv comes first on PATH
SERVICES = {  # name: (command, folder, extra environment)
    "printsbee": (["/home/app/printsbee/entrypoint.sh"], "/home/app/printsbee", {}),
    "bridge": ([PYTHON, "bridge.py"], "/app/bridge", {"STATE_DIR": "/data/bridge"}),
    "bot": ([PYTHON, "bot.py"], "/app/bot", {"STATE_DIR": "/data/bot"}),
}


def relay(name: str, pipe):
    """Each log line says which service wrote it."""
    for line in pipe:
        sys.stdout.buffer.write(f"{name:8} | ".encode() + line)
        sys.stdout.flush()


def start(name: str, command: list, folder: str, env: dict) -> subprocess.Popen:
    process = subprocess.Popen(command, cwd=folder, env={**os.environ, "PYTHONUNBUFFERED": "1", **env},
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    threading.Thread(target=relay, args=(name, process.stdout), daemon=True).start()
    return process


def run(services: dict, stop: threading.Event, delay: float = 10) -> int:
    main = next(iter(services))
    running = {name: start(name, *spec) for name, spec in services.items()}
    due, code = {}, 0
    while not stop.wait(0.2):
        if running[main].poll() is not None:
            code = running[main].returncode or 1
            break
        for name, process in running.items():
            if process.poll() is None:
                continue
            if name not in due:
                print(f"{name} stopped (exit {process.returncode}); restarting in {delay:g} s", flush=True)
                due[name] = time.monotonic() + delay
            elif time.monotonic() >= due[name]:
                del due[name]
                running[name] = start(name, *services[name])
    for process in running.values():
        process.terminate()
    deadline = time.monotonic() + 8  # Docker kills the container after 10
    for process in running.values():
        try:
            process.wait(max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            process.kill()
    return code


if __name__ == "__main__":
    stopping = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stopping.set())
    sys.exit(run(SERVICES, stopping))
