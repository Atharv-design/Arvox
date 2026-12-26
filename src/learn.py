"""Learned tasks: the ways that worked, kept on this PC, so the next time Arvox does the same task without asking the AI.

Two ways to learn:
- Arvox did a task and could prove it worked: the steps it took are kept for that site or app and that goal.
- The user showed a task ("dekh aur seekh", then "bas, iska naam X"): the clicks they made are kept under that name.

What is never kept: anything typed into a password field, and anything on bank, payment, wallet, UPI or government sites.
A kept way is tried again only step by step: each step must find the same button on the screen, every safety rule still
applies to it, and if it does not fit any more, Arvox goes the normal way and learns the new one. A way that fails twice is forgotten."""
import json
import os
import re
import threading
import time

FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox")
lock = threading.Lock()
book = {}
loaded = [False]
MOST = 300                                                                                    # ways kept at most; the least used go first
NEVER_PLACES = re.compile(r"(?i)(bank|banking|netbanking|\bpay\b|payment|paypal|paytm|phonepe|gpay|upi|razorpay|stripe|wallet|\bcard\b|"
                          r"\.gov\b|\.gov\.|\.nic\.in|incometax|epfo|uidai|aadhaar|demat|zerodha|groww|upstox|angelone|crypto|binance|coindcx|wazirx)")
FILLER = {"please", "plz", "jara", "zara", "abhi", "bhai", "yaar", "yr", "na", "ek", "kar", "karo", "kardo", "kar do", "do", "de", "dena", "dijiye", "the", "a", "an", "to", "for", "me", "mein", "main",
          "pe", "par", "ko", "se", "ka", "ki", "ke", "hai", "he", "h", "and", "aur", "now", "just", "can", "you", "would", "kindly"}


def _file(): return os.path.join(FOLDER, "learned.json")


def _load():
    if loaded[0]: return
    loaded[0] = True
    try:
        import vault
        data = json.loads(vault.read_sealed(_file()).decode("utf-8"))                   # sealed with Windows DPAPI; an old plain file also opens
        if isinstance(data, dict): book.update({k: v for k, v in data.items() if isinstance(v, dict) and isinstance(v.get("steps"), list)})
    except (OSError, ValueError): pass


def _save():
    try:
        import vault
        os.makedirs(FOLDER, exist_ok=True); vault.write_sealed(_file(), json.dumps(book, ensure_ascii=False).encode("utf-8"))    # only this Windows account on this PC can open it
    except OSError: pass


def goal_key(goal):
    """The same goal in different words gives the same key: lower case, no filler words, no punctuation."""
    t = re.sub(r"[^\w\s]", " ", str(goal).lower())
    words = [w for w in t.split() if w not in FILLER]
    return " ".join(words)[:160]


def place_of(page):
    """Where a task happens: the website's host in a browser, otherwise the program."""
    try:
        addr = next((t.value for t in page.rows if (t.name or "").strip().lower() == "address and search bar" and t.value), "")
    except Exception: addr = ""
    if addr:
        host = re.sub(r"^[a-z]+://", "", addr.strip().lower()).split("/")[0].split("?")[0]
        host = re.sub(r"^www\d?\.", "", host)
        if host: return host
    return (getattr(page, "program", "") or "").lower()


def allowed_place(place): return bool(place) and not NEVER_PLACES.search(place)


def _key(place, goal): return f"{place}|{goal_key(goal)}"


def clean_steps(steps):
    """Keeps only steps that can be done again safely: no secrets, no questions, no waiting, at most 25."""
    out = []
    for s in steps:
        if not isinstance(s, (list, tuple)) or len(s) != 4: continue
        do, kind, name, words = s
        if do in ("ask", "wait", "done", "stuck", "note", "upload") or words is None: continue
        if do not in ("press", "double", "right", "switch", "type", "enter", "key", "scroll", "open", "site", "download"): continue
        out.append([do, kind or "", (name or "")[:100], (words or "")[:300]])
    return out[:25]


def remember(place, goal, steps, by="arvox", name=""):
    """Keeps a way that worked. Returns True when it was kept."""
    if not allowed_place(place): return False
    steps = clean_steps(steps)
    if not steps or not goal_key(goal or name): return False
    with lock:
        _load(); k = _key(place, name or goal); old = book.get(k, {})
        book[k] = {"place": place, "goal": (name or goal)[:160], "steps": steps, "by": by, "name": name[:60], "uses": old.get("uses", 0), "fails": 0,
                   "made": old.get("made", time.time()), "changed": time.time()}
        if len(book) > MOST:
            for x in sorted(book, key=lambda x: (book[x].get("uses", 0), book[x].get("changed", 0)))[:len(book) - MOST]: book.pop(x, None)
        _save()
    return True


def recall(place, goal):
    """The kept way for this goal at this place, or None."""
    with lock:
        _load(); r = book.get(_key(place, goal))
        return [list(s) for s in r["steps"]] if r and allowed_place(place) else None


def worked(place, goal):
    with lock:
        _load(); r = book.get(_key(place, goal))
        if r: r["uses"] = r.get("uses", 0) + 1; r["fails"] = 0; r["used"] = time.time(); _save()


def failed(place, goal):
    """A kept way did not fit. After two misses in a row it is forgotten."""
    with lock:
        _load(); k = _key(place, goal); r = book.get(k)
        if not r: return
        r["fails"] = r.get("fails", 0) + 1
        if r["fails"] >= 2 and r.get("by") != "you": book.pop(k, None)              # a task the user showed stays until they show it again or forget it
        _save()


def taught(text):
    """A task the user showed and named, when the words name it: (place, name, steps) or None."""
    t = goal_key(re.sub(r"\b(sikha hua|sikhaya hua|seekha hua|learned|wala kaam|wala task|chalao|chala do|run|karo|kar do)\b", " ", str(text).lower()))
    if not t: return None
    with lock:
        _load(); best = None
        for r in book.values():
            if r.get("by") != "you" or not r.get("name"): continue
            n = goal_key(r["name"])
            if n and (t == n or (len(n) > 3 and re.search(rf"\b{re.escape(n)}\b", t))):
                if best is None or len(n) > len(goal_key(best["name"])): best = r
        return (best["place"], best["name"], [list(s) for s in best["steps"]]) if best else None


def listing():
    """Everything kept, the most used first: (name or goal, place, steps, by, uses)."""
    with lock:
        _load()
        return [(r.get("name") or r["goal"], r["place"], len(r["steps"]), r.get("by", "arvox"), r.get("uses", 0)) for r in sorted(book.values(), key=lambda r: (-r.get("uses", 0), -r.get("changed", 0)))]


def forget(text=""):
    """Forgets the ways whose name, goal or place has these words; all of them when text is empty. Returns how many.
    The file as it was goes to the trash for 7 days first, so "seekhe hue kaam wapas lao" can bring it back."""
    with lock:
        _load(); t = goal_key(text)
        gone = [k for k, r in book.items() if not t or t in goal_key(r.get("name") or r["goal"]) or t in r["place"]]
        if gone and os.path.exists(_file()):
            import shutil, vault
            box = os.path.join(vault.trash_root(FOLDER), str(int(time.time()))); os.makedirs(box, exist_ok=True)
            shutil.copy2(_file(), os.path.join(box, "learned.json"))
        for k in gone: book.pop(k, None)
        _save(); return len(gone)


def restore():
    """Brings back the learned tasks as they were before the last forget, within 7 days. Returns how many there are then, or -1 when none."""
    import vault
    root = vault.trash_root(FOLDER); now = time.time()
    try: boxes = sorted((int(b), b) for b in os.listdir(root) if b.isdigit() and os.path.exists(os.path.join(root, b, "learned.json")))
    except OSError: return -1
    boxes = [b for t, b in boxes if now - t < vault.KEEP_DAYS * 86400]
    if not boxes: return -1
    box = os.path.join(root, boxes[-1])
    with lock:
        import shutil
        if os.path.exists(_file()): os.replace(_file(), _file() + f".replaced-{int(now)}")
        shutil.move(os.path.join(box, "learned.json"), _file()); shutil.rmtree(box, ignore_errors=True)
        book.clear(); loaded[0] = False; _load(); return len(book)


# ------------------------------------------------------------------ watching the user ("dekh aur seekh")
class Watch:
    """Watches the user do a task: every click on a named control, and what is written into a box (never a password box).
    It only reads what Windows says is on the screen, a few times a second; it presses and types nothing."""
    def __init__(self, read, point, down, front_program, every=.7):
        self.read, self.point, self.down, self.front_program, self.every = read, point, down, front_program, every
        self.steps, self.place, self.on, self.skipped = [], "", False, False
        self.rows, self.field, self.thread, self.programs = [], None, None, []

    def start(self):
        self.on = True; self.thread = threading.Thread(target=self.loop, daemon=True); self.thread.start()

    def stop(self):
        self.on = False
        if self.thread: self.thread.join(2)
        self.close_field()
        return list(self.steps)

    def refresh(self):
        try: page = self.read()
        except Exception: return
        if page is None: return
        where = place_of(page)
        if not allowed_place(where): self.skipped = True; self.rows = []; return          # bank, payment or government sites are never watched
        if not self.place: self.place = where; self.steps.append(["site" if "." in where else "open", "", where, where])
        elif where != self.place and where not in self.programs:
            self.programs.append(where); self.steps.append(["site" if "." in where else "open", "", where, where])
        self.rows = list(page.rows)
        self.close_field()

    def close_field(self):
        """What the user wrote into the box they clicked before, once they move on."""
        if not self.field: return
        kind, name = self.field
        now = next((t for t in self.rows if (t.kind, (t.name or t.hint)[:100]) == (kind, name)), None)
        if now is not None and not getattr(now, "secret", False) and (now.value or "").strip():
            if not (self.steps and self.steps[-1][:3] == ["type", kind, name]): self.steps.append(["type", kind, name, now.value.strip()[:300]])
            else: self.steps[-1][3] = now.value.strip()[:300]
            self.field = None

    def click(self, x, y):
        self.close_field()                                                      # what was written into the last box counts before anything new
        inside = [t for t in self.rows if t.box and t.box[0] <= x <= t.box[2] and t.box[1] <= y <= t.box[3] and not getattr(t, "off", False) and (t.name or t.hint)]
        if not inside: return
        t = min(inside, key=lambda t: (t.box[2] - t.box[0]) * (t.box[3] - t.box[1]))
        if getattr(t, "secret", False): self.field = None; return
        if t.kind in ("text box", "list"):
            self.field = (t.kind, (t.name or t.hint)[:100]); return
        step = ["press", t.kind, (t.name or t.hint)[:100], ""]
        if not self.steps or self.steps[-1] != step: self.steps.append(step)

    def loop(self):
        last_read, was_down = 0.0, False
        while self.on:
            now = time.time()
            if now - last_read >= self.every: self.refresh(); last_read = time.time()
            try: is_down = self.down()
            except Exception: is_down = False
            if is_down and not was_down:
                try: self.click(*self.point())
                except Exception: pass
            was_down = is_down
            time.sleep(.03)
