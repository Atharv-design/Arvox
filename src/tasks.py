"""The task engine (0.40.0): every order Arvox carries out is a task, and tasks can run side by side.

Two lanes only. The screen lane does one thing at a time, because there is one mouse and one keyboard. The background lane
(a small pool of threads) does what needs no screen: a question to the AI, a file, a note. A command starts on the screen lane
and, once it has read what it needs from the screen, steps off it with leave_screen(), so the next order can be spoken while
the slow part goes on. Each task has a cancel token: "sab roko" or two quick presses of Esc cancel every token, end every job,
drop every question waiting for a yes, and the AI call that is in flight is given up at once (its answer is thrown away).

Tasks and their steps are kept in a small SQLite file in Arvox's own folder, so the tray can show them and a task that was cut
short by a crash or a shutdown is marked as interrupted when Arvox starts again. Titles and step lines are sealed with DPAPI
(only this Windows account can read them), like resume.sealed; states and times are plain.

firewall() is the one deterministic safety check every press goes through, whatever an AI says: passwords, codes and card
details are never touched, pay and buy buttons are never pressed, and send, post, delete and the like need a yes first."""
import collections
import contextlib
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor

FINISHED = ("done", "failed", "stopped", "interrupted", "unsure")
LIVE = ("queued", "waiting", "running", "background", "paused", "asking", "parked")
KEEP_DAYS, KEEP_MOST, MOST_PARKED = 7, 200, 3
SHOWN = ("show", "numbers", "pick", "ask")


class Cancelled(Exception):
    """The task was stopped: by the user, by "sab roko", or because Arvox is closing."""


# ---------------------------------------------------------------- cancel tokens
class Token:
    def __init__(self):
        self._set, self.why, self._hooks, self._lock = threading.Event(), "", [], threading.Lock()

    @property
    def cancelled(self): return self._set.is_set()

    def cancel(self, why="stopped"):
        with self._lock:
            if self._set.is_set(): return False
            self.why = why; self._set.set(); hooks = list(self._hooks)
        for fn in hooks:
            try: fn()
            except Exception: pass
        return True

    def on_cancel(self, fn):
        """fn runs once when the token is cancelled (at once if it already is)."""
        with self._lock:
            if not self._set.is_set(): self._hooks.append(fn); return
        try: fn()
        except Exception: pass

    def check(self):
        if self._set.is_set(): raise Cancelled(self.why or "stopped")

    def sleep(self, seconds):
        if self._set.wait(max(0.0, seconds)): raise Cancelled(self.why or "stopped")


_here = threading.local()


def current():
    """The cancel token of the task this thread works for, or None."""
    return getattr(_here, "token", None)


def current_task(): return getattr(_here, "task", None)


@contextlib.contextmanager
def use(token, task=None):
    """Everything this thread does inside belongs to this token (and task): an AI call made here is given up when it is cancelled."""
    old = getattr(_here, "token", None), getattr(_here, "task", None)
    _here.token, _here.task = token, task
    try: yield token
    finally: _here.token, _here.task = old


def away():
    """True once the command this thread runs has stepped off the screen: what it shows from then on waits for a quiet moment."""
    return getattr(_here, "away", False)


def fresh_turn(window=None):
    """A new spoken command starts on this thread: on the screen, in front of this window."""
    _here.away, _here.window = False, window


def window_of_turn(): return getattr(_here, "window", None)


def check():
    t = current()
    if t is not None: t.check()


def wait_for(fn, token=None, step=.1):
    """Runs fn in its own thread and waits for it, but gives up the moment the token is cancelled. fn's result is then thrown away.
    fn itself is not killed (Python cannot): use it only for work with no effect on the screen, such as a question to the AI."""
    token = token or current()
    if token is None: return fn()
    out, done = {}, threading.Event()

    task = current_task()

    def run():
        with use(token, task):                                   # an AI call made inside fn is stopped too
            try: out["got"] = fn()
            except BaseException as e: out["bad"] = e
            finally: done.set()
    threading.Thread(target=run, daemon=True).start()
    while not done.wait(step): token.check()
    token.check()
    if "bad" in out: raise out["bad"]
    return out.get("got")


# ---------------------------------------------------------------- AI key limits
class Bucket:
    """A token bucket per provider, so tasks that run side by side do not use up one free key in a burst.
    Normal use never waits: the limits are well above what one person causes."""
    def __init__(self, per_minute=40, burst=10):
        self.rate, self.burst, self.lock, self.state = per_minute / 60.0, burst, threading.Lock(), {}

    def _try(self, name):
        with self.lock:
            now = time.monotonic(); have, at = self.state.get(name, (self.burst, now))
            have = min(self.burst, have + (now - at) * self.rate)
            if have >= 1: self.state[name] = (have - 1, now); return 0.0
            self.state[name] = (have, now); return (1 - have) / self.rate

    def take(self, name, token=None, most=6.0):
        """True when a call to this provider may start now; waits up to most seconds for one. False: ask another provider."""
        end = time.monotonic() + most
        while True:
            wait = self._try(name)
            if not wait: return True
            if time.monotonic() + wait > end: return False
            if token is not None: token.sleep(min(wait, .25))
            else: time.sleep(min(wait, .25))


bucket = Bucket(per_minute=60, burst=15)


# ---------------------------------------------------------------- the safety wall
SECRET = r"\b(password|passcode|passwd|pin|upi pin|mpin|otp|one time|cvv|cvc|security code|verification code|card number|card no|name on card|expiry|account number|ifsc|aadhaa?r|pan number|ssn)\b"
CARD = r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)"


def firewall(name, secret=False, sure=False):
    """("never" | "ask" | "ok", why) for pressing or typing into a control with this name. Code decides, never the AI:
    password boxes and codes are never touched, pay and buy are never pressed, send, post and delete wait for a yes."""
    import engine
    t = engine.clean(name)
    if secret or re.search(SECRET, t): return "never", "I never touch passwords, codes or card details"
    level = engine.button_level(name)
    rule = engine.policy(level)
    if rule == "never": return "never", "I never press pay or buy buttons"
    if rule == "yes" and not sure: return "ask", f"Press \u201c{(name or '')[:22]}\u201d? Say yes"
    return "ok", level


def typing_allowed(words, secret=False):
    """Words Arvox may type: never into a password box, never a card number."""
    if secret: return False, "I never type into password boxes"
    if re.search(CARD, words or ""): return False, "I never type card numbers"
    return True, ""


# ---------------------------------------------------------------- the file
class Store:
    """tasks.db: one row per task and per step. Never fails the work: a broken file only means no history."""
    def __init__(self, path, seal=None, unseal=None):
        self.path, self.lock = path, threading.Lock()
        self.seal = seal or (lambda b: b); self.unseal = unseal or (lambda b: b)
        self.db = None
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            self.db = sqlite3.connect(path, check_same_thread=False, timeout=5)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, title BLOB, lane TEXT, kind TEXT, state TEXT, made REAL, began REAL, ended REAL, steps INTEGER, note BLOB)")
            self.db.execute("CREATE TABLE IF NOT EXISTS steps (task INTEGER, n INTEGER, label BLOB, state TEXT, proof BLOB, at REAL, PRIMARY KEY (task, n))")
            self.db.execute("CREATE TABLE IF NOT EXISTS spines (task INTEGER PRIMARY KEY, data BLOB, at REAL)")          # a long job's task spine (spine.py), sealed
            self.db.commit()
        except Exception: self.db = None

    def _s(self, text): return sqlite3.Binary(self.seal((text or "").encode("utf-8")))
    def _u(self, blob):
        try: return self.unseal(bytes(blob or b"")).decode("utf-8")
        except Exception: return ""

    def _run(self, sql, args=(), many=False):
        if self.db is None: return None
        try:
            with self.lock:
                cur = self.db.executemany(sql, args) if many else self.db.execute(sql, args); self.db.commit(); return cur
        except Exception: return None

    def next_id(self):
        cur = self._run("SELECT COALESCE(MAX(id), 0) FROM tasks")
        try: return int(cur.fetchone()[0]) + 1
        except Exception: return int(time.time() * 1000) % 10_000_000

    def save(self, t):
        self._run("INSERT OR REPLACE INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?)", (t.id, self._s(t.title), t.lane, t.kind, t.state, t.made, t.began, t.ended, len(t.steps), self._s(t.note)))

    def save_step(self, t, n):
        s = t.steps[n]
        self._run("INSERT OR REPLACE INTO steps VALUES (?,?,?,?,?,?)", (t.id, n, self._s(s["label"]), s["state"], self._s(s["proof"]), s["at"]))

    def recover(self):
        """Tasks that were going on when Arvox last stopped: marked interrupted. Returns how many."""
        cur = self._run("UPDATE tasks SET state='interrupted', ended=? WHERE state IN (%s)" % ",".join("?" * len(LIVE)), (time.time(), *LIVE))
        try: return cur.rowcount if cur else 0
        except Exception: return 0

    def prune(self, now=None):
        now = now or time.time()
        self._run("DELETE FROM tasks WHERE made < ? AND id NOT IN (SELECT id FROM tasks ORDER BY id DESC LIMIT ?)", (now - KEEP_DAYS * 86400, KEEP_MOST))
        self._run("DELETE FROM tasks WHERE id NOT IN (SELECT id FROM tasks ORDER BY id DESC LIMIT ?)", (KEEP_MOST * 2,))
        self._run("DELETE FROM steps WHERE task NOT IN (SELECT id FROM tasks)")
        self._run("DELETE FROM spines WHERE task NOT IN (SELECT id FROM tasks)")

    def recent(self, n=20):
        cur = self._run("SELECT id, title, lane, kind, state, made, ended, steps, note FROM tasks ORDER BY id DESC LIMIT ?", (n,))
        rows = cur.fetchall() if cur else []
        return [{"id": r[0], "title": self._u(r[1]), "lane": r[2], "kind": r[3], "state": r[4], "made": r[5], "ended": r[6], "steps": r[7], "note": self._u(r[8])} for r in rows]

    def steps_of(self, task_id):
        cur = self._run("SELECT n, label, state, proof FROM steps WHERE task=? ORDER BY n", (task_id,))
        return [{"n": r[0], "label": self._u(r[1]), "state": r[2], "proof": self._u(r[3])} for r in (cur.fetchall() if cur else [])]

    def save_spine(self, task_id, data):
        """A long job's spine (goal, checked milestones, where it is), sealed, so the task goes on with it after a crash."""
        import json
        self._run("INSERT OR REPLACE INTO spines VALUES (?,?,?)", (task_id, self._s(json.dumps(data)), time.time()))

    def load_spine(self, task_id):
        import json
        cur = self._run("SELECT data FROM spines WHERE task=?", (task_id,))
        try:
            row = cur.fetchone() if cur else None
            return json.loads(self._u(row[0])) if row else None
        except Exception: return None

    def close(self):
        if self.db is not None:
            try:
                with self.lock: self.db.close()
            except Exception: pass
            self.db = None


# ---------------------------------------------------------------- one task
class Task:
    def __init__(self, engine, tid, title, lane, kind):
        self.engine, self.id, self.title, self.lane, self.kind = engine, tid, (title or "Task")[:120], lane, kind
        self.state, self.note, self.token = "queued", "", Token()
        self.made, self.began, self.ended = time.time(), None, None
        self.steps, self.stop_hook, self.pause_hook, self.resume_hook, self.data = [], None, None, None, None
        self.holds_screen = False
        self.retry_hook = None                                  # "retry": how to do this task again (a job's goal, a plan's failed milestone)

    @property
    def live(self): return self.state in LIVE

    def step(self, label):
        """A new step; the one before it counts as done. Returns its number."""
        with self.engine.lock:
            if self.steps and self.steps[-1]["state"] == "running":
                self.steps[-1]["state"] = "done"; self.engine.store.save_step(self, len(self.steps) - 1)
            self.steps.append({"label": (label or "")[:120], "state": "running", "proof": "", "at": time.time()})
            n = len(self.steps) - 1
        self.engine.store.save_step(self, n); self.engine.changed(self); return n

    def proved(self, proof, state="done"):
        """What shows the last step worked (or did not)."""
        with self.engine.lock:
            if not self.steps: return
            s = self.steps[-1]; s["proof"], s["state"] = (proof or "")[:200], state
        self.engine.store.save_step(self, len(self.steps) - 1); self.engine.changed(self)

    def set(self, state, note=None):
        with self.engine.lock:
            if self.state in FINISHED: return False
            self.state = state
            if note is not None: self.note = (note or "")[:200]
            if state == "running" and self.began is None: self.began = time.time()
            if state in FINISHED:
                self.ended = time.time()
                if self.steps and self.steps[-1]["state"] == "running": self.steps[-1]["state"] = "done" if state == "done" else state
        if state in FINISHED and self.steps: self.engine.store.save_step(self, len(self.steps) - 1)
        self.engine.store.save(self); self.engine.changed(self)
        if state in FINISHED: self.engine.retire(self)
        return True

    def stop(self, why="stopped"):
        """Stops this task: its token, its own stop (a job, a workflow), and its place in the screen lane."""
        if not self.live: return False
        self.token.cancel(why)
        if self.stop_hook:
            try: self.stop_hook()
            except Exception: pass
        self.engine.screen.leave_line(self)                     # a holder keeps the screen until its own thread lets go: never two at once
        self.set("stopped", why); return True

    def elapsed(self): return (self.ended or time.time()) - (self.began or self.made)

    def line(self):
        """One short line for the tray and for "kya chal raha hai"."""
        now = self.steps[-1]["label"] if self.steps and self.state not in FINISHED else ""
        word = {"queued": "Waiting", "waiting": "Waiting until the screen is free", "running": "Working", "background": "Working in the background",
                "paused": "Paused", "asking": "Needs your yes", "parked": "Waiting its turn", "done": "Done", "failed": "Did not work",
                "stopped": "Stopped", "interrupted": "Cut short", "unsure": "Not confirmed"}.get(self.state, self.state)
        return f"{self.title} \u2014 {word}" + (f": {now}" if now else "") + (f" ({self.note})" if self.note and self.state in FINISHED and self.note != self.state else "")


# ---------------------------------------------------------------- the screen lane
class Lane:
    """One holder at a time, in the order they came; waiting can always be cancelled."""
    def __init__(self, engine):
        self.engine, self.cond, self.holder, self.line, self.said = engine, threading.Condition(), None, collections.deque(), set()

    def acquire(self, task, spoken=False):
        """spoken: an order just given takes the screen even while a job works (the job waits for it, as before).
        Anything else that needs the screen also waits until no job is working on it."""
        with self.cond:
            if self.holder is task: return
            if spoken:                                           # ahead of work that is not spoken, behind earlier spoken orders
                at = next((i for i, x in enumerate(self.line) if x not in self.said), len(self.line))
                self.line.insert(at, task); self.said.add(task)
            else: self.line.append(task)
            try:
                while True:
                    task.token.check()
                    if self.holder is None and self.line[0] is task and not self.engine.held.is_set() and (spoken or (not self.engine.job_working() and self.engine.free())): break
                    with self.engine.lock:
                        moved = task.state == "queued"
                        if moved: task.state = "waiting"
                    if moved: self.engine.changed(task)
                    self.cond.wait(.1)
            except BaseException:
                if task in self.line: self.line.remove(task)
                self.said.discard(task); self.cond.notify_all(); raise
            self.line.popleft(); self.said.discard(task); self.holder = task; task.holds_screen = True

    def release(self, task):
        with self.cond:
            if self.holder is task: self.holder = None
            task.holds_screen = False; self.cond.notify_all()

    def leave_line(self, task):
        """Out of the waiting line, but the holder keeps the screen until its own thread lets go (its click may still be happening)."""
        with self.cond:
            if task in self.line: self.line.remove(task)
            self.said.discard(task); self.cond.notify_all()

    def forget(self, task):
        with self.cond:
            if task in self.line: self.line.remove(task)
            self.said.discard(task)
            if self.holder is task: self.holder = None
            task.holds_screen = False; self.cond.notify_all()

    def poke(self):
        with self.cond: self.cond.notify_all()


# ---------------------------------------------------------------- the engine
class Engine:
    def __init__(self, store=None, workers=3):
        self.store = store or Store(":memory:")
        self.lock = threading.RLock()
        self.active = collections.OrderedDict()                  # id -> Task, live ones
        self.recent = collections.deque(maxlen=20)                # finished in this session, newest last
        self.parked = []                                          # jobs pushed aside by a newer order, newest last
        self.listeners, self.stoppers, self.on_leave = [], [], None
        self.pool = ThreadPoolExecutor(workers, thread_name_prefix="arvox-task")
        self.screen = Lane(self)
        self.held = threading.Event()                             # set: everything paused ("sab pause karo")
        self.ids = self.store.next_id()
        self.turns = set()                                        # tokens of spoken turns still thinking, before they become tasks
        self.free = lambda: True                                  # the app sets it: the person is not typing, moving the mouse or watching full screen
        self.stopped_at = 0.0                                     # the last "sab roko": anything older that is still waiting to be shown is dropped
        self.orders = collections.deque(maxlen=40)                # (time, ids of live tasks in the order shown): "dusra wala" means what was shown
        self.first_hook = None                                    # the app: put this waiting task before the work that runs now

    def watch(self, token):
        """A spoken turn's token, so "sab roko" stops it even before its command starts (while the AI decides what was meant)."""
        with self.lock: self.turns.add(token)
        return token

    def unwatch(self, token):
        with self.lock: self.turns.discard(token)

    def job_working(self):
        with self.lock: return any(t.kind == "job" and t.state == "running" for t in self.active.values())

    # -- bookkeeping
    def on_change(self, fn): self.listeners.append(fn)

    def changed(self, task=None):
        ids = [t.id for t in self.order()]
        with self.lock:
            if not self.orders or self.orders[-1][1] != ids: self.orders.append((time.monotonic(), ids))
        for fn in list(self.listeners):
            try: fn(task)
            except Exception: pass

    def make(self, title, lane="screen", kind="command"):
        with self.lock:
            t = Task(self, self.ids, title, lane, kind); self.ids += 1; self.active[t.id] = t
        self.store.save(t); self.changed(t); return t

    def retire(self, task):
        with self.lock:
            if self.active.pop(task.id, None) is not None: self.recent.append(task)
            if task in self.parked: self.parked.remove(task)

    def live(self):
        with self.lock: return [t for t in self.active.values() if t.live]

    def busy(self): return bool(self.live())

    def finish(self, task, state, note=""):
        if task is None: return
        self.screen.release(task); task.set(state, note)

    # -- running work
    @contextlib.contextmanager
    def turn(self, title, kind="command", token=None):
        """A command spoken now: it holds the screen while inside, unless it steps off with leave_screen().
        Cancelled and the usual problems end the task with the right state; the exception goes on to the caller."""
        t = self.make(title, "screen", kind)
        if token is not None: t.token = token
        try:
            with use(t.token, t):
                self.screen.acquire(t, spoken=kind == "command"); t.set("running")
                yield t
            self.finish(t, "done")
        except Cancelled as c: self.finish(t, "stopped", str(c)); raise
        except BaseException as e:
            kind = getattr(e, "kind", "")
            if kind in SHOWN: self.finish(t, "done", "shown" if kind != "ask" else "asked for a yes")      # a card or a question is how it finished
            else:
                stopped = t.token.cancelled or str(e) == "Stopped"
                self.finish(t, "stopped" if stopped else "failed", "" if stopped else str(e)[:120])
            raise
        finally: self.screen.release(t)

    def submit(self, title, work, lane="back", kind="task"):
        """work(task) runs on the pool; a screen task first waits for the screen. Returns the task at once."""
        t = self.make(title, lane, kind)

        def run():
            try:
                with use(t.token, t):
                    while self.held.is_set(): t.token.sleep(.1)
                    if lane == "screen": self.screen.acquire(t)
                    t.set("running" if lane == "screen" else "background")
                    out = work(t)
                self.finish(t, out if out in FINISHED else "done")
            except Cancelled as c: self.finish(t, "stopped", str(c))
            except Exception as e: self.finish(t, "failed", str(e)[:120])
            finally: self.screen.release(t)
        if lane == "screen": threading.Thread(target=run, daemon=True).start()          # waiting for the screen never takes a pool thread
        else: self.pool.submit(run)
        return t

    def leave_screen(self, task=None):
        """The task needs the screen no more: the next order can use it. Called from inside the task's own thread."""
        task = task or current_task()
        if task is None or not task.holds_screen: return False
        self.screen.release(task)
        if task is current_task(): _here.away = True
        if task.state == "running": task.set("background")
        if self.on_leave:
            try: self.on_leave(task)
            except Exception: pass
        return True

    def need_screen(self, task=None):
        """The task needs the screen again (to open a file it made): it waits its turn behind whatever holds it."""
        task = task or current_task()
        if task is None or task.holds_screen: return
        self.screen.acquire(task)
        if task.state == "background": task.set("running")

    def track(self, title, kind="job", stop=None, pause=None, resume=None):
        """Work that runs by itself (a job, a workflow, a Job Outreach run): shown and stoppable, its own code does the rest."""
        t = self.make(title, "screen" if kind == "job" else "back", kind)
        t.stop_hook, t.pause_hook, t.resume_hook = stop, pause, resume
        t.set("running"); return t

    # -- jobs pushed aside
    def park(self, title, data, kind="job", task=None):
        """A job a newer order pushed aside. It goes on, newest first, when the screen is free again. At most three are kept.
        task: the job's own task, which then waits in the list instead of a new one."""
        t = task if task is not None and task.live else self.make(title, "screen", kind)
        with self.lock:
            if t in self.parked: return t
        t.data, t.stop_hook, t.pause_hook, t.resume_hook = data, None, None, None; t.set("parked")
        with self.lock:
            self.parked.append(t); old = self.parked[:-MOST_PARKED]
        for o in old: o.stop("too many waiting")
        return t

    def take_parked(self):
        """The job to go on with now, or None. It leaves the list; the job that goes on keeps the same task (see adopt)."""
        with self.lock:
            if not self.parked: return None
            return self.parked.pop()

    def adopt(self, task, stop=None, pause=None, resume=None):
        """A waiting task runs again, with the hooks of the job that now does its work."""
        task.stop_hook, task.pause_hook, task.resume_hook, task.data = stop, pause, resume, None
        task.set("running"); return task

    # -- the user in charge
    def stop_all(self, why="sab roko"):
        """Stops everything: every task, every parked job, and whatever the app registered (questions waiting for a yes, the turn
        in progress). Returns how many tasks were stopped."""
        with self.lock: tasks, turns = list(self.active.values()), list(self.turns)
        self.held.clear(); self.stopped_at = time.monotonic()
        n = sum(1 for t in tasks if t.stop(why))
        for tok in turns: tok.cancel(why)
        for fn in list(self.stoppers):
            try: fn(why)
            except Exception: pass
        self.screen.poke(); return n

    def stop(self, task_id, why="stopped"):
        with self.lock: t = self.active.get(task_id)
        return bool(t and t.stop(why))

    def pause_all(self):
        """Nothing new starts, and running jobs pause where they are, until resume_all."""
        self.held.set()
        for t in self.live():
            if t.pause_hook and t.state in ("running", "background"):
                try: t.pause_hook(); t.set("paused")
                except Exception: pass
        self.changed()

    def resume_all(self):
        was = self.held.is_set(); self.held.clear(); self.screen.poke()
        for t in self.live():
            if t.state == "paused":
                try:
                    if t.resume_hook: t.resume_hook()
                    t.set("running")
                except Exception: pass
        self.changed(); return was

    def order(self):
        """Live tasks in the order the tray and "kya chal raha hai" number them: oldest first, by their id, which never changes."""
        with self.lock: return sorted((t for t in self.active.values() if t.live), key=lambda t: t.id)

    def summary(self):
        """What is going on, in a few short numbered lines (the numbers are what "dusra wala roko" means)."""
        now = self.order()
        if not now:
            last = list(self.recent)[-1:]
            return "Nothing is running" + (f". Last: {last[0].line()}" if last else "")
        return "\n".join(f"{i + 1}. {t.line()}" for i, t in enumerate(now[:6])) + (f"\n+{len(now) - 6} more" if len(now) > 6 else "")

    def nth(self, n, said_at=None):
        """The task numbered n (1 = first, -1 = last) as the list stood when the person began to speak (said_at, monotonic; about
        four seconds ago when not known), so a task that finishes while they speak does not move the others under their words.
        Returns (task, why): task None with why "gone" (it finished meanwhile) or "none" (no such number)."""
        at = (time.monotonic() - 4.0) if said_at is None else said_at
        with self.lock:
            ids = next((o[1] for o in reversed(self.orders) if o[0] <= at), None)
            if ids is None: ids = [t.id for t in self.order()]
        if not ids: return None, "none"
        if n == -1: n = len(ids)
        if n < 1 or n > len(ids): return None, "none"
        tid = ids[n - 1]
        with self.lock: t = self.active.get(tid)
        if t is None or not t.live: return None, "gone"
        return t, ""

    def stop_nth(self, n, said_at=None):
        t, why = self.nth(n, said_at)
        if t is None: return None, why
        return (t if t.stop("you stopped it") else None), ("" if t.live is False else "gone")

    def waiting(self):
        """Tasks that wait for their turn, newest first."""
        with self.lock: return sorted((t for t in self.active.values() if t.state in ("queued", "waiting", "parked")), key=lambda t: -t.id)

    def first(self):
        """"isko pehle karo": the newest waiting task goes before everything else. Returns it, or None when nothing waits."""
        w = self.waiting()
        if not w: return None
        t = w[0]
        with self.screen.cond:
            if t in self.screen.line:
                self.screen.line.remove(t); self.screen.line.appendleft(t); self.screen.said.add(t); self.screen.cond.notify_all()
        with self.lock:
            if t in self.parked: self.parked.remove(t); self.parked.append(t)          # take_parked takes the newest end first
        if self.first_hook:
            try: self.first_hook(t)
            except Exception: pass
        self.changed(t); return t

    def retry(self, most_age=900):
        """"retry": the newest task that did not work (failed, not confirmed, cut short) and knows how to run again.
        Returns the task whose retry started, or None."""
        now = time.time()
        with self.lock: done = [t for t in list(self.recent)[::-1] if t.state in ("failed", "interrupted", "stopped") and t.retry_hook and now - (t.ended or now) < most_age]          # "not confirmed" may have gone through: never
        for t in done:
            hook, t.retry_hook = t.retry_hook, None                 # one retry per order: saying it twice does not run it twice
            try: hook(); return t
            except Exception: t.retry_hook = hook
        return None

    def close(self):
        self.stop_all("Arvox is closing")
        try: self.pool.shutdown(wait=False, cancel_futures=True)
        except Exception: pass
        self.store.close()


engine = None


def start(folder, seal=None, unseal=None):
    """The app's one engine, with its file in Arvox's folder. Tasks cut short last time are marked interrupted."""
    global engine
    store = Store(os.path.join(folder, "tasks.db"), seal, unseal)
    store.recover(); store.prune()
    engine = Engine(store)
    return engine


def get():
    """The app's engine; a memory-only one when start() was not called (tests, tools)."""
    global engine
    if engine is None: engine = Engine()
    return engine


# ---------------------------------------------------------------- what the user says
ALL_STOP = r"^(?:(?:arvox|bhai|ok|please|ab|abhi) )*(?:sab(?: kuch| kaam)?|saare? (?:kaam|tasks?)|saari cheezein|everything|all(?: tasks)?|stop everything|stop all)(?: (?:ko|tasks?|kaam))? ?(?:roko|rok do|rok de|stop(?: karo| kar do)?|band karo|band kar do|cancel(?: karo| kar do)?|khatam karo|ruk jao|hatao)?(?: (?:arvox|bhai|please|abhi|turant|jaldi))*$"
ALL_PAUSE = r"^(?:(?:arvox|bhai|ok|please|ab|abhi) )*(?:sab|saare? kaam|everything|all tasks)(?: kuch)? (?:pause(?: karo| kar do)?|thoda ruko|hold karo|ruko ek minute)(?: (?:arvox|bhai|please))*$|^pause (?:everything|all)$"
ALL_GO = r"^(?:(?:arvox|bhai|ok|please|ab|haan) )*(?:sab|saare? kaam|everything|all tasks)(?: kuch)? (?:chalu karo|continue karo|resume karo|phir se chalao|aage badhao|wapas chalu karo)(?: (?:arvox|bhai|please))*$|^resume (?:everything|all)$"
WHAT_NOW = r"^(?:(?:arvox|bhai|ok|please|ab|abhi|zara) )*(?:kya chal raha hai|kya kya chal raha hai|kya ho raha hai|kya kar rahe ho|kya kar raha hai|tasks? dikhao|kaam dikhao|what(?: is|s) (?:running|going on)|show (?:the )?tasks|status batao|kahan tak hua|kitna hua)(?: (?:abhi|arvox|bhai|please|batao))*\??$"


NTH = {"pehla": 1, "pahla": 1, "pehle": 1, "first": 1, "1": 1, "1st": 1, "ek": 1, "number 1": 1,
       "dusra": 2, "doosra": 2, "dusre": 2, "doosre": 2, "second": 2, "2": 2, "2nd": 2, "number 2": 2,
       "teesra": 3, "tisra": 3, "teesre": 3, "third": 3, "3": 3, "3rd": 3, "teen": 3, "number 3": 3,
       "chautha": 4, "chotha": 4, "fourth": 4, "4": 4, "4th": 4, "char": 4, "number 4": 4,
       "paanchva": 5, "panchva": 5, "fifth": 5, "5": 5, "5th": 5, "number 5": 5,
       "aakhri": -1, "akhri": -1, "last": -1, "antim": -1}
_N = "|".join(sorted((re.escape(k) for k in NTH), key=len, reverse=True))
STOP_NTH = rf"^(?:(?:arvox|bhai|ok|please|ab|abhi|zara) )*(?:(?:task|kaam|number|no\.?) )?(?P<n>{_N})(?: (?:wala|vala|wali|vali|waala|task|kaam|number|wale|vale))?(?: (?:task|kaam|ko|wala))? (?:roko|rok do|rok de|stop(?: karo| kar do)?|band karo|band kar do|cancel(?: karo| kar do)?|hatao|hata do|khatam karo)(?: (?:arvox|bhai|please|abhi))*$|^stop (?:the )?(?:task )?(?:number )?(?P<m>{_N})(?: (?:one|task))?$"
FIRST = r"^(?:(?:arvox|bhai|ok|please|ab|abhi|haan) )*(?:isko|isse|ise|ye|yeh|is wale ko|is kaam ko|ye wala|yeh wala|naya wala|abhi wala)(?: kaam| task)? (?:pehle|pahle|sabse pehle|upar|aage)(?: karo| kar do| kar| chalao| le lo| rakho)?(?: (?:arvox|bhai|please|abhi))*$|^(?:pehle|pahle) (?:ye|yeh|isko)(?: wala)? karo$|^do this (?:one )?first$|^this (?:one )?first$"
RETRY = r"^(?:(?:arvox|bhai|ok|please|ab|haan|zara) )*(?:retry|re try|re-try|dobara try|fir se try|phir se try|ek baar aur try|try again|one more try|ek aur try)(?: karo| kar do| kar| karke dekho| kijiye)?(?: (?:arvox|bhai|please|abhi|na))*$"


def heard(t):
    """"stop", "pause", "go" or "what" when the words are about all tasks; ("stop", n) for one task by its number ("dusra wala roko");
    "first" for "isko pehle karo"; "retry" for "retry" / "dobara try karo"; else "". ("phir se karo" is not retry: it repeats an order.)"""
    t = " ".join((t or "").lower().split())
    if not t: return ""
    m = re.fullmatch(STOP_NTH, t)
    if m: return ("stop", NTH[m.group("n") or m.group("m")])
    if re.fullmatch(FIRST, t): return "first"
    if re.fullmatch(RETRY, t): return "retry"
    if re.fullmatch(WHAT_NOW, t): return "what"
    if re.fullmatch(ALL_PAUSE, t): return "pause"
    if re.fullmatch(ALL_GO, t): return "go"
    if re.fullmatch(ALL_STOP, t) and re.search(r"\b(sab|saare?|saari|everything|all)\b", t) and (re.search(r"\b(roko|rok|stop|band|cancel|khatam|ruk|hatao)\b", t) or t in ("stop everything", "stop all")): return "stop"
    return ""
