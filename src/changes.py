"""Knowing when a window changed, without reading it again.

Windows tells every app when something on the screen changes (WinEvents: a control appears or goes away, its name, value or state
changes, a window comes to the front). Arvox listens to these, a counter per window, on its own thread. When a window's counter has
not moved since Arvox last read it, the same window and title are still in front and the reading is only a few seconds old, the
earlier reading is used again instead of asking the window for everything once more. Anything that changes the window, a different
window or title, or an old reading means a fresh read. Moving carets and the mouse pointer are ignored: they say nothing about content."""
import ctypes
import threading
import time

WIN = hasattr(ctypes, "WinDLL")
FOREGROUND, OBJ_FIRST, OBJ_LAST = 0x0003, 0x8000, 0x800E
LOCATION, CARET, CURSOR = 0x800B, -8, -9
counts = {}                                                                        # top-level window -> how many changes so far
lock = threading.Lock()
state = {"on": False, "thread": None, "front": 0, "since": 0.0}


def seen(root):
    """How many changes this window has had (0 when none were heard)."""
    with lock: return counts.get(root, 0)


def note(root):
    with lock:
        counts[root] = counts.get(root, 0) + 1
        if len(counts) > 4000:                                                     # windows that closed long ago are let go; a fresh read follows
            for k in list(counts)[:2000]: counts.pop(k, None)


def running(): return state["on"]


def start():
    """Starts listening, once. Returns True when Windows is being listened to."""
    if state["on"] or not WIN: return state["on"]
    ready = threading.Event()

    def loop():
        user = ctypes.WinDLL("user32")
        Proc = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_long, ctypes.c_long, ctypes.c_uint, ctypes.c_uint)
        user.SetWinEventHook.restype = ctypes.c_void_p
        user.SetWinEventHook.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, Proc, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
        user.GetAncestor.restype = ctypes.c_void_p; user.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]

        def heard(hook, event, hwnd, obj, child, thread, when):
            try:
                if event == FOREGROUND:
                    state["front"], state["since"] = hwnd or 0, time.time(); note(hwnd or 0); return
                if event == LOCATION and obj in (CARET, CURSOR): return
                if not hwnd: return
                note(user.GetAncestor(hwnd, 2) or hwnd)                                  # the top-level window it belongs to
            except Exception: pass
        state["proc"] = Proc(heard)                                                       # kept, or Windows would call freed memory
        hooks = [user.SetWinEventHook(FOREGROUND, FOREGROUND, None, state["proc"], 0, 0, 0x0002),          # out of context, skip own process
                 user.SetWinEventHook(OBJ_FIRST, OBJ_LAST, None, state["proc"], 0, 0, 0x0002)]
        state["on"] = all(hooks); ready.set()
        if not state["on"]: return
        msg = ctypes.create_string_buffer(64)
        while user.GetMessageW(msg, None, 0, 0) > 0:
            user.TranslateMessage(msg); user.DispatchMessageW(msg)
    t = threading.Thread(target=loop, daemon=True, name="arvox-changes"); state["thread"] = t; t.start()
    ready.wait(2)
    return state["on"]


class Cache:
    """The last reading of each window, used again only while nothing in that window changed.
    Only for programs that are known to report their changes; every few uses the reading is checked against a fresh one, and a
    program whose reading turned out wrong is never cached again in this run."""
    def __init__(self, fresh_for=4.0, check_every=3):
        self.fresh_for, self.check_every, self.rows = fresh_for, check_every, {}
        self.hits = self.misses = 0; self.untrusted, self.uses = set(), {}

    def get(self, window, title, program=""):
        """The earlier reading, or None when it must be read again (also when it is time to check it)."""
        got = self.rows.get(window)
        if not got or not running() or program in self.untrusted: self.misses += 1; return None
        at, mark, old_title, page = got
        if old_title != title or seen(window) != mark or time.time() - at > self.fresh_for or mark <= 0:
            self.rows.pop(window, None); self.misses += 1; return None
        if len(self.uses) > 200: self.uses.clear()
        self.uses[window] = self.uses.get(window, 0) + 1
        if self.uses[window] % self.check_every == 0: self.misses += 1; return None      # time to check the reading against a fresh one
        self.hits += 1; return page

    def checked(self, window, program, fresh_rows):
        """Compares a fresh reading with the cached one. A program whose reading had gone stale is not cached again."""
        got = self.rows.get(window)
        if not got or not self.uses.get(window): return True
        same = [(t.kind, t.name, t.value, t.state) for t in got[3].rows] == [(t.kind, t.name, t.value, t.state) for t in fresh_rows]
        if not same and got[1] == seen(window): self.untrusted.add(program)               # it changed without telling Windows
        return same

    def put(self, window, title, page, mark=None):
        self.rows = {k: v for k, v in self.rows.items() if time.time() - v[0] < 30}       # old readings are let go
        while len(self.rows) >= 8: self.rows.pop(min(self.rows, key=lambda k: self.rows[k][0]))      # and at most a few windows are kept
        self.rows[window] = (time.time(), seen(window) if mark is None else mark, title, page)

    def drop(self, window=None):
        """Forgets a reading (after Arvox itself did something there), or all of them."""
        if window is None: self.rows.clear()
        else: self.rows.pop(window, None)


cache = Cache()
