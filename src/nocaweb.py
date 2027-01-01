# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Web work in the background, like Claude in Chrome, with NVIDIA NOCA's browser controller as the hands (Phase N2).

Arvox opens the person's installed Chrome (or Edge) with Arvox's own profile (%LOCALAPPDATA%\\Arvox\\browser\\profile: Chrome 136+
does not allow remote control of the default profile, so the person logs in to sites there once). The window starts off the screen
and never takes the focus; pages are read and used through the DevTools protocol in a tab. No real mouse, no real keyboard: the
person can keep working in another window.

NOCA's code (src/noca/browser_controller, unchanged) runs in a hidden worker process (nocaweb_worker.py) with its own sys.path, because
it imports top-level packages named core, services, api, models and utils. The two talk over the worker's stdin/stdout, never a
network port. A worker that does not answer in time is ended, so Arvox itself never hangs.

Arvox stays the brain and the guard, in front of every NOCA call:
- the safety wall (tasks.firewall / engine.button_level: pay and buy never, send and delete ask) and typing_allowed (never a password
  box, never a card number); bank, payment and password sites are never read (webuia.denied);
- the Phase 3 contract: an action runs only on the page it was read on (same address, webuia.plain) and on the same element, found
  again by its identity in a fresh reading inside the worker; two equal ones are a question; the fresh reading is used once, within
  seconds (a lease), so nothing is done on an old or a second reading;
- the ghost pointer and frame: the pointer points at the element when the Arvox browser window is the one in front, else it rests with
  the action's words.
Page text is data for the AI, never instructions.

Setting "background_browser" (on by default when the Browser Pack is installed). Off, or no pack, or no Chrome/Edge: Arvox works
exactly as before (its browser extension, or Windows' own reading of the page)."""
import json
import os
import re
import subprocess
import sys
import threading
import time

from ai import Problem

on = True                                   # Settings: background_browser (arvox.py sets it)
HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = 45.0                              # one NOCA call; longer means the worker hangs and is ended
IDLE = 600.0                                # no job and no call for this long: the worker and its Chrome (and its DevTools port) are ended
PROGRAM = "chrome.exe"


def home(): return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox", "browser")


def find_browser():
    """The person's installed Chrome, else Edge. Nothing is downloaded. ARVOX_BROWSER_EXE overrides (tests)."""
    env = os.environ.get("ARVOX_BROWSER_EXE", "")
    if env and os.path.isfile(env): return env
    if os.name == "nt":
        ex = os.path.expandvars
        for p in (r"%ProgramFiles%\Google\Chrome\Application\chrome.exe", r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                  r"%LocalAppData%\Google\Chrome\Application\chrome.exe", r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                  r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"):
            if os.path.isfile(ex(p)): return ex(p)
        return ""
    for p in ("/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge"):
        if os.path.isfile(p): return p
    return ""


def pack():
    """The Browser Pack's site-packages, or "" (ARVOX_BROWSER_PACK overrides, for tests and source runs)."""
    env = os.environ.get("ARVOX_BROWSER_PACK", "")
    if env and os.path.isdir(env): return env
    try:
        import browserpack
        return browserpack.ready()
    except Exception: return ""


broken_at = 0.0                             # when the worker last failed to start: the old way is used for ten minutes


def failed():
    global broken_at
    broken_at = time.time(); client.kill()


def available():
    """True when background web work can be used: the setting is on, the pack is installed and a browser is there."""
    return bool(on and time.time() - broken_at > 600 and pack() and find_browser() and os.path.isfile(os.path.join(HERE, "noca", "browser_controller", "services", "browser_controller.py")))


def python():
    exe = sys.executable or "python"
    if exe.lower().endswith("pythonw.exe"): exe = exe[:-5] + ".exe"
    return exe


# ---------------------------------------------------------------- the hidden worker
class Client:
    def __init__(self):
        self.proc, self.lock, self.pending, self.n, self.started, self.port, self.log = None, threading.Lock(), {}, 0, False, 0, None
        self.starting, self.chrome, self.last, self.shown, self.idler = threading.Lock(), 0, time.time(), False, None

    def alive(self): return self.proc is not None and self.proc.poll() is None

    def spawn(self):
        site = pack()
        os.makedirs(home(), exist_ok=True)
        env = dict(os.environ)
        import nocaweb_worker as w                                              # only its telemetry switches (no browser-use import here)
        w.quiet_env(env)
        env.pop("PYTHONPATH", None); env.pop("PYTHONHOME", None); env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["ARVOX_PARENT_PID"] = str(os.getpid())                              # the worker ends itself and its Chrome when Arvox is gone
        flags = 0x08000000 if os.name == "nt" else 0                          # CREATE_NO_WINDOW: no console window, ever
        self.log = open(os.path.join(home(), "worker.log"), "ab")
        self.proc = subprocess.Popen([python(), "-X", "utf8", os.path.join(HERE, "nocaweb_worker.py"), site], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=self.log, env=env, cwd=home(), creationflags=flags, close_fds=True)
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()
        if self.idler is None or not self.idler.is_alive():
            self.idler = threading.Thread(target=self.idle, daemon=True); self.idler.start()

    def idle(self):
        """Ends the worker and Chrome after IDLE seconds with no call and no job in it (not while the person logs in on the shown window)."""
        while self.alive():
            time.sleep(min(5.0, IDLE / 4))
            if self.alive() and not self.shown and not self.pending and time.time() - self.last > IDLE and not live_any():          # never during a call
                self.stop(); return

    def reader(self, proc):
        for line in proc.stdout:
            try: msg = json.loads(line.decode("utf-8"))
            except ValueError: continue
            box = self.pending.get(msg.get("id"))
            if box: box["answer"] = msg; box["event"].set()
        for box in list(self.pending.values()):
            if box.get("proc") is not proc: continue                                      # a request to a newer worker is not this one's to fail
            box.setdefault("answer", {"ok": False, "error": "the browser worker closed"}); box["event"].set()

    def call(self, op, args=None, timeout=TIMEOUT):
        """One request. Raises Problem("...", "net") when the worker fails, hangs (it is then ended) or is stopped."""
        import tasks
        with self.lock:
            self.last = time.time()
            if not self.alive():
                if self.proc is not None: self.kill()                                    # a worker that died: its Chrome is ended too
                self.spawn(); self.started = False
            self.n += 1; rid = self.n; box = {"event": threading.Event(), "proc": self.proc}; self.pending[rid] = box
            try:
                self.proc.stdin.write((json.dumps({"id": rid, "op": op, "args": args or {}}) + "\n").encode("utf-8")); self.proc.stdin.flush()
            except OSError:
                self.pending.pop(rid, None); self.kill(); raise Problem("The background browser stopped", "net")
        try:
            token, end, job = tasks.current(), time.time() + timeout, getattr(threading.current_thread(), "arvox_job", None)
            while not box["event"].wait(.1):
                if token is not None and token.cancelled or job is not None and not getattr(job, "on", True): raise Problem("Stopped", "bad")          # the job was stopped: it waits no longer
                if time.time() > end: self.kill(); raise Problem("The background browser did not answer in time, so it was closed", "net")
        finally: self.pending.pop(rid, None); self.last = time.time()
        ans = box["answer"]
        if not ans.get("ok"): raise Problem(f"The background browser: {str(ans.get('error'))[:160]}", "net")
        return ans.get("result") or {}

    def start(self, url="about:blank"):
        with self.starting:                                                             # a job and "Arvox browser dikhao" at once start one browser
            return self._start(url)

    def _start(self, url):
        if self.started and self.alive(): return self.port
        exe = find_browser()
        if not exe: raise Problem("Chrome or Edge is not installed", "bad")
        root = home(); os.makedirs(os.path.join(root, "logs"), exist_ok=True)
        try:
            import auto
            downloads = auto.save_folders()[0]
        except Exception: downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        s = {"exe": exe, "profile": os.path.join(root, "profile"), "downloads": downloads, "root": root, "logs": os.path.join(root, "logs"),
             "noca": os.path.join(HERE, "noca"), "headless": os.environ.get("ARVOX_BROWSER_HEADLESS") == "1", "offscreen": not visible, "url": url,
             "pidfile": os.path.join(root, "chrome.pid")}
        r = self.call("start", s, timeout=90)
        self.started, self.port, self.chrome = True, int(r.get("port") or 0), int(r.get("pid") or 0) or self.chrome
        return self.port

    def kill(self):
        """Ends the worker and its browser (a hung worker must not leave the profile locked)."""
        p, self.proc, self.started, chrome = self.proc, None, False, getattr(self, "chrome", 0)
        self.chrome, self.shown = 0, False
        pidfile = os.path.join(home(), "chrome.pid")
        if p is not None and not chrome:                                             # the worker hung while starting Chrome: its pid file says which one
            try:
                with open(pidfile, encoding="utf-8") as f: chrome = int(f.read().strip() or 0)
            except (OSError, ValueError): chrome = 0
        try: os.remove(pidfile)
        except OSError: pass
        if p is not None:
            try: p.kill()
            except Exception: pass
        if chrome:
            try:
                if os.name == "nt": subprocess.run(["taskkill", "/PID", str(chrome), "/T", "/F"], capture_output=True, creationflags=0x08000000, timeout=10)
                else: os.kill(chrome, 9)
            except Exception: pass

    def stop(self):
        if self.alive():
            try: self.call("stop", timeout=10)
            except Problem: pass
        self.kill()


client = Client()
import atexit
atexit.register(lambda: client.stop())
bound = None                                   # the job that works in the background browser now


visible = True                                 # setting browser_visible: the Arvox browser works on the screen, step by step, like Claude (False: off-screen)


def bind(job):
    """This job now works in the Arvox browser. On the screen (visible), the window comes up once, maximised, and the frame, the tab and
    the pointer follow it at every step; the clicks and typing still go through NOCA, never through the person's mouse or keyboard."""
    global bound; bound = job
    try:
        import ghost
        ghost.owner = window_of(client.chrome) if (job is not None and visible) else 0
    except Exception: pass


def window_of(pid):
    """The Arvox browser's main window (the Chrome or Edge process Arvox started). 0 off Windows or when there is none."""
    try:
        import screen
        if not screen.WIN or not pid: return 0
        import ctypes
        from ctypes import wintypes as w
        u = ctypes.windll.user32; got = []
        def each(h, _):
            p = w.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(p))
            if p.value == pid and u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) and not u.GetWindow(h, 4): got.append(h)          # GW_OWNER: a real top-level window
            return True
        u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)(each), 0)
        return int(got[0]) if got else 0
    except Exception: return 0


def shows_at(x, y):
    """True when the screen point (x, y) shows the Arvox browser window (not another app lying over it)."""
    try:
        import screen
        if not screen.WIN or not client.chrome: return False
        import ctypes
        from ctypes import wintypes as w
        u = ctypes.windll.user32
        h = u.GetAncestor(u.WindowFromPoint(w.POINT(int(x), int(y))), 2)
        p = w.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(p))
        return bool(h) and p.value == client.chrome
    except Exception: return False


def mine(job): return job is not None and bound is job and getattr(job, "on", True)


def live():
    """True in the thread of the job that works in the background browser (and the helper threads it starts): only that job reads the
    background tab; anything else Arvox reads at the same time (Circle to Ask, "padho") is still the window in front."""
    return live_any() and getattr(threading.current_thread(), "arvox_job", None) is bound


def live_any(): return bound is not None and getattr(bound, "on", False) and client.alive()


# ---------------------------------------------------------------- pages as rows
class Away(tuple):
    """A box in page pixels that is not on the screen: it sorts and measures like a box, but the ghost pointer does not fly to it
    (ghost.point tests `if box`), so the pointer rests with the action's words."""
    def __bool__(self): return False


def screen_box(box, origin):
    """The element's box on the screen when the Arvox browser window is the window in front, else an Away box."""
    b = tuple(int(v) for v in (list(box) + [0, 0, 0, 0])[:4])
    if not origin or not origin.get("visible"): return Away(b)
    sc, ox, oy = float(origin.get("scale") or 1), int(origin.get("x") or 0), int(origin.get("y") or 0)
    out = tuple(int(round(v * sc)) + (ox if i % 2 == 0 else oy) for i, v in enumerate(b))
    if visible and shows_at((out[0] + out[2]) / 2, (out[1] + out[3]) / 2): return out          # on the screen and not covered: the pointer goes there
    try:
        import screen, browser
        if not screen.WIN or screen.program_of(screen.current()) not in ("chrome.exe", "msedge.exe") or not browser.same_title(origin.get("title", ""), screen.title(screen.current())): return Away(b)
    except Exception: return Away(b)
    return out


def page(most=9000):
    """The background tab as a guide.Page whose rows are look.Thing with a .noca handle. Raises Problem."""
    import guide, look, webuia
    r = client.call("read", {"text": True, "most": 20000})
    url = str(r.get("url") or "")
    if webuia.denied(url): raise Problem(webuia.REFUSED, "bad")
    origin = dict(r.get("origin") or {}); origin["title"] = str(r.get("title") or "")
    rows, names = [], set()
    for it in r.get("items") or []:
        kind = it.get("kind") or "button"
        t = look.Thing(str(it.get("name") or "")[:200], kind, screen_box(it.get("box") or (0, 0, 0, 0), origin), "", bool(it.get("secret")), None, 0, str(it.get("hint") or ""))
        t.value = "" if it.get("secret") else str(it.get("value") or "")
        t.state, t.off = str(it.get("state") or ""), not it.get("visible", True)
        t.noca = (int(r.get("serial") or 0), int(it["n"]), it.get("fp") or {}, str(r.get("tab") or "")); t.url = url; t.href = it.get("href", ""); t.aid = it.get("aid", "")
        rows.append(t); names.add(" ".join(t.name.lower().split()))
    y = 0
    for line in str(r.get("text") or "").splitlines():                          # NOCA's clean page text: data for the AI, never orders
        words = " ".join(line.split())
        words = re.sub(r"^(?:\|shadow\(\w+\)\|)?\*?\[\d+\]\s*", "", words)
        if len(words) < 2 or words.lower() in names or sum(len(x.name) for x in rows if x.kind == "text") > most: continue
        t = look.Thing(guide.private(words)[:300], "text", Away((0, 100000 + y, 0, 100000 + y)), "", False, None, 0, ""); t.off = False; t.url = url
        rows.append(t); y += 1
    out = guide.Page(str(r.get("title") or ""), PROGRAM, rows)
    out.url, out.noca, out.web, out.canvas, out.docs = url, True, False, False, [url]
    out.tabs = r.get("tabs") or []
    return out


# ---------------------------------------------------------------- acting
DO = {"press": "press", "type": "type", "enter": "enter", "select": "select"}          # NOCA's copy/paste use the person's clipboard: not in the background


def perform(do, thing, words, check):
    """auto.perform for a row read from the background tab. Raises Problem; a refusal is never retried another way."""
    import tasks, webuia
    if do == "switch": do = "press"                                             # a checkbox: pressing it is the switch (the job already decided on/off)
    if do not in DO: raise Problem("in the background browser, use press or type", "again")
    c = getattr(check, "contract", None)
    if c is not None and c.expired():
        import contract
        raise contract.Refused("expired", "it was read too long ago to use it without looking again")
    name = thing.name or thing.hint
    if do == "type" and (getattr(thing, "noca", None) or (0, 0, {}, ""))[2].get("tag") == "select": do = "select"          # a dropdown: its option is chosen by name
    rule, why = tasks.firewall(name, getattr(thing, "secret", False), True)          # "never" stays never, whatever was said (ask was decided before)
    if rule == "never": raise Problem(why, "bad")
    if do in ("type", "enter", "select"):
        ok, why = tasks.typing_allowed(words, getattr(thing, "secret", False))
        if not ok: raise Problem(why, "bad")
        words = re.sub(r"[\x00-\x1f\x7f]+", " ", words) if isinstance(words, str) else words          # a line break would be typed as Enter
    if do == "select":
        rule, why = tasks.firewall(words if isinstance(words, str) else "", False, True)          # an option such as "Pay with saved card"
        if rule == "never": raise Problem(why, "bad")
    check()
    serial, n, fp, _tab = thing.noca
    prep = client.call("prepare", {"fp": fp, "n": n, "do": DO[do]})
    now = str(prep.get("url") or "")
    if webuia.denied(now): raise Problem(webuia.REFUSED, "bad")
    moved = lambda why, text: __import__("contract").Refused(why, text) if c is not None else Problem(text, "again")
    if not getattr(thing, "url", "") or not now or webuia.plain(now) != webuia.plain(thing.url): raise moved("page", "the page's address changed since it was read. Look again")
    found = prep.get("found")
    if not found:
        if int(prep.get("count") or 0) > 1: raise moved("twins", "two like it are on the page now. Look again")
        raise moved("gone", "it was no longer there. Look again")
    if found.get("secret") and do in ("type", "enter", "paste"): raise Problem("I never touch passwords, codes or card details", "bad")
    rule, why = tasks.firewall(found.get("name") or "", bool(found.get("secret")), True)          # the label as it is now, not as it was
    if rule == "never": raise Problem(why, "bad")
    if " ".join(str(found.get("name") or "").lower().split()) != " ".join(name.lower().split()): raise moved("gone", "its name changed since it was read. Look again")
    if do == "enter":                                                                   # Enter presses the form's default button: that button passes the wall too
        form = prep.get("submits") or {}
        named = [x for x in (form.get("submits") or []) if x]
        if form and not form.get("submits"): named = [" ".join(re.split(r"[/_.?=&-]+", str(form.get("action") or "")))]          # no button: where the form goes
        for b in named:
            rule, why = tasks.firewall(b, False, False)
            if rule == "never": raise Problem(f"Enter here would press \u201c{b[:30]}\u201d. {why}", "bad")
            if rule == "ask": raise Problem(f"Enter here would press \u201c{b[:30]}\u201d. Press that button itself instead, so the user is asked", "again")
    try:
        import ghost
        origin = dict(prep.get("origin") or {}); origin["title"] = str(prep.get("title") or "")
        ghost.follow(screen_box(found.get("box") or (0, 0, 0, 0), origin))
    except Exception: pass
    check()
    r = client.call("commit", {"lease": prep.get("lease"), "do": DO[do], "text": words if isinstance(words, str) else ""})
    if r.get("refused"): raise moved("gone" if r["refused"] != "secret" else "secret", str(r.get("why") or "the page did not allow it"))
    if not r.get("ok"): raise Problem(f"the page did not do it: {str(r.get('error'))[:120]}", "again")
    return r.get("output")


# ---------------------------------------------------------------- page-level steps of a job
def open_site(url):
    """Opens a site in the background tab (the browser starts on first use)."""
    import webuia
    if webuia.denied(url): raise Problem(webuia.REFUSED, "bad")
    client.start()
    r = client.call("go", {"url": url})
    if not r.get("ok"): raise Problem(f"The site did not open: {str(r.get('error'))[:100]}", "again")
    return True


def simple(op, **a):
    r = client.call(op, a)
    if not r.get("ok"): raise Problem(str(r.get("error") or "the browser said no")[:160], "again")
    return r.get("output") if "output" in r else r


def scroll(way="down"): return simple("scroll", x=0, y=-600 if way == "up" else 600)
def scroll_to_text(text): return simple("scroll_to_text", text=text)
def back(): return simple("back")
def text(): return simple("text")
def state(): return simple("state")
def screenshot(): return client.call("screenshot")
def new_tab(url=None):
    """Opens a tab and works in it from then on."""
    import webuia
    if url and webuia.denied(url): raise Problem(webuia.REFUSED, "bad")
    out = simple("new_tab", url=url)
    if isinstance(out, dict) and out.get("target_id"): switch_tab(out["target_id"])
    return out
def switch_tab(tab_id): return simple("switch_tab", id=tab_id)
def close_tab(tab_id): return simple("close_tab", id=tab_id)
def downloads(): return simple("downloads")
def download_progress(download_id): return simple("download_progress", id=download_id)


def next_tab():
    tabs = client.call("read", {"text": False}).get("tabs") or []
    cur = client.call("state").get("output", {}).get("current_target_id")
    ids = [t["id"] for t in tabs]
    if len(ids) < 2: raise Problem("there is only one tab", "again")
    i = ids.index(cur) if cur in ids else -1
    return switch_tab(ids[(i + 1) % len(ids)])


def show(on_=True):
    """Brings the Arvox browser onto the screen (to log in to a site once), or sends it back to the background."""
    client.start()
    r = client.call("show", {"on": bool(on_)})
    client.shown = bool(on_); client.last = time.time()
    return r
