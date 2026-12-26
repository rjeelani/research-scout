"""Run the long searches in their own process, so leaving or refreshing a page cannot stop them.

The process holds a lock for as long as it lives. If the lock is free but the
status file still says "running", the search was cut short.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime

import config
from automation import _hold_daemon_lock

LOCK = "search.lock"


def _path(name):
    return os.path.join(config.DATA_DIR, name)


def _write(state):
    os.makedirs(config.DATA_DIR, exist_ok=True)
    temporary = _path("search.json.tmp")
    with open(temporary, "w", encoding="utf-8") as f:
        json.dump(state, f)
    for _ in range(5):
        try:
            os.replace(temporary, _path("search.json"))
            return
        except PermissionError:  # Windows: the page is reading it right now
            time.sleep(0.1)


def _read():
    try:
        with open(_path("search.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def status():
    """What the last or current search is doing. `state` is '', running, finished or stopped."""
    state = _read()
    if state.get("state") == "running":
        lock = _hold_daemon_lock(config.DATA_DIR, LOCK)
        if lock:
            lock.close()
            if time.time() - state.get("updated", 0) > 20:  # a new process needs a moment to take the lock
                state["state"] = "stopped"
    return state


def start(kind):
    """Start 'discover' or 'enrich' in the background. Returns False if a search is already running."""
    if config.DEMO or status().get("state") == "running":
        return False
    _write({"state": "running", "kind": kind, "message": "Starting", "progress": 0.0, "problems": [],
            "last_full_search": _read().get("last_full_search", ""),
            "updated": time.time(), "started": datetime.now().isoformat(timespec="seconds")})
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    with open(_path("search.log"), "w", encoding="utf-8") as log:
        subprocess.Popen([sys.executable, os.path.join(config.BASE_DIR, "run.py"), f"--{kind}"],
                         cwd=config.BASE_DIR, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         env={**os.environ, "PYTHONIOENCODING": "utf-8"}, creationflags=flags,
                         start_new_session=os.name != "nt")
    return True


class Search:
    """Used by the search process itself: holds the lock and reports progress."""

    def __init__(self, kind):
        self.kind = kind

    def __enter__(self):
        for _ in range(20):
            self.lock = _hold_daemon_lock(config.DATA_DIR, LOCK)
            if self.lock:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Another search is already running")
        self.state = {"state": "running", "kind": self.kind, "message": "Starting", "progress": 0.0, "problems": [],
                      "last_full_search": _read().get("last_full_search", ""),
                      "started": datetime.now().isoformat(timespec="seconds")}
        self.report("Starting", 0.0)
        return self

    def report(self, message, progress):
        if " failed: " in message:
            self.state["problems"].append(message)
        self.state.update(message=message, progress=min(1.0, progress), updated=time.time())
        _write(self.state)

    def __exit__(self, error_type, error, _):
        self.state["state"] = "stopped" if error_type else "finished"
        if error:
            self.state["problems"].append(str(error) or error_type.__name__)
        self.state["ended"] = datetime.now().isoformat(timespec="seconds")
        if self.kind == "discover" and not error_type:
            self.state["last_full_search"] = self.state["ended"]
        _write(self.state)
        self.lock.close()
