"""Smart waiting: wait for the screen to be ready instead of a fixed time, and learn how fast each app is.

After a step, Arvox waits until the window in front and its title have stopped changing and Windows no longer shows a busy pointer,
for a short quiet moment. A fast app is ready in a fraction of a second, so nothing waits for nothing; a slow app or a slow page gets
more time, up to a limit that grows with how slow that app has been before. The speeds are kept per program in waits.json (speed.json holds dictation timings)."""
import json
import os
import threading
import time

import screen

FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox")
lock = threading.Lock()
speeds = {}
loaded = [False]
MOST = 15.0
import re
LOADING = re.compile(r"(?i)\b(loading|please wait|connecting|starting)\b")                                                                     # no single wait is ever longer than this


def _load():
    if loaded[0]: return
    loaded[0] = True
    try:
        with open(os.path.join(FOLDER, "waits.json"), encoding="utf-8") as f: data = json.load(f)
        speeds.update({str(k): float(v) for k, v in data.items() if isinstance(v, (int, float)) and 0 < v < 120})
    except (OSError, ValueError, AttributeError): pass


def _save():
    try:
        os.makedirs(FOLDER, exist_ok=True); tmp = os.path.join(FOLDER, "waits.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f: json.dump(dict(list(speeds.items())[-200:]), f)
        os.replace(tmp, os.path.join(FOLDER, "waits.json"))
    except OSError: pass


def typical(key):
    """How long this app usually needs to be ready, in seconds, or 0 when it is new."""
    with lock: _load(); return speeds.get(key, 0.0)


def note(key, seconds):
    """Remembers how long an app needed this time (a running average that follows changes slowly)."""
    if not key or seconds <= 0: return
    with lock:
        _load(); old = speeds.get(key); speeds[key] = round(seconds if old is None else old * .7 + seconds * .3, 3)
        speeds[key] = speeds.pop(key); _save()                                   # most recently used last, so the oldest drop off first


def budget(key, base):
    """The longest wait for this app: at least the usual base, more for an app that has been slow before, never more than MOST."""
    return min(MOST, max(base, typical(key) * 2.5))


def until(check, limit, stopped=lambda: False, step=.05):
    """Waits until check() is true, at most limit seconds. True when it came true."""
    end = time.time() + limit
    while True:
        try:
            if check(): return True
        except Exception: pass
        if time.time() >= end or stopped(): return False
        time.sleep(step)


def ready(stopped=lambda: False, base=1.0, key="", least=.12, quiet=.25, look=None, busy=None, gate=None):
    """Waits until the screen has settled after a step: the same window and title for `quiet` seconds and no busy pointer.
    Returns (seconds waited, True when it settled before the limit). The limit is budget(key, base); the time it took is learned for `key`."""
    look = look or screen.look_now; busy = busy or screen.busy
    start = time.time(); limit = budget(key, base); last = first = None; since = start; changed = False
    while True:
        if gate: gate()
        now = time.time()
        if stopped(): return now - start, False
        try: seen = look()
        except Exception: seen = None
        if first is None: first = seen
        elif seen != first: changed = True
        if seen != last: last, since = seen, now
        # a screen that has not changed at all may simply not have reacted yet, so it gets a little longer than one that changed and went quiet
        if now - start >= least and now - since >= quiet and (changed or now - start >= base * .6):
            try: working = busy() or bool(LOADING.search(str(seen[1] if isinstance(seen, tuple) and len(seen) > 1 else "")))
            except Exception: working = False
            if not working:
                took = since - start
                if key: note(key, max(took, .05))
                return now - start, True
        if now - start >= limit:
            if key: note(key, limit)
            return now - start, False
        time.sleep(.04)
