# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Act only when ready, prove the result (Phase 4 of the final plan).

Before an action: the window must be ready. Windows tells Arvox about every change in a window (changes.py listens to its events);
when nothing changed since the screen was read and Windows shows no busy pointer, the action goes at once. Otherwise Arvox waits for a
short quiet moment, never longer than a small limit, and then the identity checks of the press call decide.

After an action: its expected change must be seen, within a time that fits the action (typing about 1 s, a click in an app about 2 s,
a page that loads about 8 s, slow government portals such as IRCTC, EPFO or the income tax site about 25 s; see OPS and SLOW_SITES).
A change is proven by a fresh reading of the window that differs from the one the action was chosen on (or, for typing, the box holds
the words). An event alone is not proof: pages animate. When nothing changed, the step is tried once more only when that is safe
(contract.retry_safe), otherwise the user is asked. The AI's "done" is never proof.

Where Windows' events cannot be heard (no Windows, the listener did not start), everything works as before: the old fixed waits.
Setting: "settle_proof" (default on). Off = exactly the old behaviour."""
import re
import time

on = True                       # Settings: settle_proof

# seconds to wait for the expected change, by action; 0 = nothing is expected (a scroll at the end of a page changes nothing)
OPS = {"type": 1.0, "enter": 8.0, "press": 2.0, "double": 2.0, "right": 1.0, "switch": 2.0, "keys": 2.0, "drag": 2.0, "open": 8.0, "site": 8.0,
       "hover": 0.0, "scroll": 0.0, "key": 0.0, "wait": 0.0, "note": 0.0, "upload": 0.0, "download": 0.0}
NAV = 8.0                       # an action in a browser that may load another page
SLOW = 25.0                     # the same on a portal that is known to be slow
SLOW_SITES = [r"(^|\.)irctc\.co\.in$", r"(^|\.)epfindia\.gov\.in$", r"(^|\.)unifiedportal[\w-]*\.epfindia\.gov\.in$",
              r"(^|\.)incometax\.gov\.in$", r"(^|\.)gst\.gov\.in$", r"(^|\.)passportindia\.gov\.in$", r"\.gov\.in$", r"\.nic\.in$"]
BEFORE_QUIET, BEFORE_MOST = .12, .8     # before an action: a quiet moment this long, never waiting longer than this


def slow_site(host):
    """True for a site that is known to answer slowly."""
    h = (host or "").lower().strip(".")
    return bool(h) and any(re.search(p, h) for p in SLOW_SITES)


def host(address):
    try:
        import webuia
        return webuia.host_of(address)
    except Exception: return ""


def expectation(do, kind="", program="", url="", words=""):
    """(what change is expected, seconds to wait for it): "value" (the box holds the words), "nav" (another page may load), "any"
    (the window looks different), or ("none", 0) when nothing has to change."""
    base = OPS.get(do, 0.0)
    if not base: return "none", 0.0
    try:
        import screen
        browsers = screen.BROWSERS
    except Exception: browsers = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"}
    browser = program in browsers
    if do == "type": return "value", base
    where = host(words) if do == "site" else host(url)
    if do in ("open", "site") or (browser and do in ("press", "double", "enter", "keys")): seconds, expect = NAV, "nav"
    else: seconds, expect = base, "any"
    if (browser or do == "site") and slow_site(where): seconds = SLOW
    return expect, seconds


def live():
    """True when Windows' change events are heard, so readiness and changes can be seen as they happen."""
    try:
        import screen, changes
        return bool(screen.WIN and changes.running())
    except Exception: return False


def signature():
    """A cheap look at the screen: the window in front, its title and how many changes Windows reported for it. None when unknown."""
    try:
        import screen, changes
        window, title = screen.look_now()
        return (window, title, changes.seen(window) if window else 0)
    except Exception: return None


def busy():
    try:
        import screen, waits
        seen = screen.look_now()
        return bool(screen.busy() or waits.LOADING.search(str(seen[1] if isinstance(seen, tuple) and len(seen) > 1 else "")))
    except Exception: return False


def wait_ready(probe=None, working=None, mark=None, quiet=BEFORE_QUIET, limit=BEFORE_MOST, gate=None, step=.03):
    """Waits until the screen is ready: nothing changed since `mark` (at once), or no change for `quiet` seconds, and nothing busy.
    Returns (seconds, how): how is "at once", "quiet", or "fallback" when the limit was reached (the action then goes on, and the
    press call's own checks decide)."""
    probe, working = probe or signature, working or busy
    start = time.time()
    try: first = probe()
    except Exception: first = None
    try: idle = not working()
    except Exception: idle = True
    if mark is not None and first == mark and idle: return 0.0, "at once"
    last, since = first, start
    while True:
        if gate: gate()
        now = time.time()
        if now - start >= limit: return now - start, "fallback"
        time.sleep(step)
        try: seen = probe()
        except Exception: seen = None
        now = time.time()
        if seen != last: last, since = seen, now
        if now - since >= quiet:
            try: idle = not working()
            except Exception: idle = True
            if idle: return now - start, "quiet"


def before_act(worker):
    """Just before an action of a job: the window is ready, or a short limit passed. Nothing when the setting is off or events cannot be heard."""
    if not on or not live(): return 0.0, "off"
    return wait_ready(mark=getattr(worker, "settle_mark", None), gate=getattr(worker, "gate", None))


def watch(before, judge, timeout, read, probe=None, pixel=None, gate=None, working=None, quiet=.15, every=1.0, step=.04):
    """After an action: waits for its expected change, at most `timeout` seconds. read() reads the window again (fresh); judge(reading)
    is True when it shows the expected change. Returns "changed", "partial" (Windows reported changes or the pixels moved, but the words did not change), "none", or
    "unknown" (the window could not be read)."""
    probe, working = probe or signature, working or busy
    start = time.time(); end = start + max(.2, timeout); signal = False; last_read = start
    while True:
        if gate: gate()
        try: now_sig = probe()
        except Exception: now_sig = None
        moved = now_sig is not None and before is not None and now_sig != before
        due = time.time() - last_read >= every
        if moved or due or time.time() >= end:
            if moved:                                                             # a change was reported: a short quiet moment for it to finish
                calm_end = min(end, time.time() + 1.5); last, since = now_sig, time.time()
                while time.time() < calm_end:
                    time.sleep(step)
                    try: s = probe()
                    except Exception: s = None
                    if s != last: last, since = s, time.time()
                    elif time.time() - since >= quiet:
                        try:
                            if not working(): break
                        except Exception: break
                before = last; signal = True
            try: got = read()
            except Exception: return "unknown"
            if got is None: return "unknown"
            last_read = time.time()
            try:
                if judge(got): return "changed"
            except Exception: return "unknown"
            if time.time() >= end:
                try: pix = bool(pixel()) if pixel else False
                except Exception: pix = False
                return "partial" if pix or signal else "none"
        time.sleep(step)
