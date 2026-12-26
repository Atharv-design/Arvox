"""The fast lane: simple commands without waiting for the internet.

Three paths, the fastest that fits:
  hot    short fixed commands (save, close, minimize, copy, paste, scroll, tabs, volume) heard on this PC by Windows' own offline
         recognizer, while the recording also goes to the speech provider. When the PC is sure first, the action starts at once.
  smart  everything that the rules in commands.py understand from the text (no AI): most commands, in about 1-2 ms.
  ai     long or unusual instructions, through the AI.

The PC's ear is checked against the provider's text when that comes in. A phrase the PC heard wrong twice is taken off the hot
path for good (instant.json, phrases only), so the fast lane cannot keep making the same mistake. Only commands that can be
undone or that ask first (closing a window with unsaved work asks) are on the hot path; nothing is deleted, sent or paid from it.

Also here: the same action heard twice within a moment is done once (live mode and Hey Arvox can hear a command twice), commands
run one after another in the order they were said, and how long each stage took is kept for "speed batao"."""
import collections
import difflib
import json
import os
import queue
import re
import threading
import time

FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox")
HOT = {  # phrase the PC listens for -> the words commands.py already understands
    "save karo": "save karo", "file save karo": "save karo", "save this file": "save karo", "save file": "save karo", "save it": "save karo",
    "band karo": "window band karo", "window band karo": "window band karo", "close this window": "window band karo",
    "minimize karo": "minimize karo", "chhota karo": "minimize karo", "maximize karo": "maximize karo", "bada karo": "maximize karo",
    "copy karo": "copy karo", "paste karo": "paste karo", "undo karo": "undo karo", "redo karo": "redo karo",
    "sab select karo": "select all", "neeche scroll karo": "scroll down", "upar scroll karo": "scroll up",
    "naya tab kholo": "new tab", "tab band karo": "close tab", "agla tab": "next tab", "pichla tab": "previous tab",
    "volume badhao": "volume up", "volume kam karo": "volume down", "awaaz badhao": "volume up", "awaaz kam karo": "volume down",
    "gaana roko": "pause", "pause karo": "pause", "play karo": "pause", "agla gaana": "next song", "refresh karo": "refresh", "peeche jao": "go back",
}
ENGLISH_HOT = {"scroll down", "scroll up", "new tab", "close tab", "next tab", "previous tab", "go back", "go forward", "refresh", "volume up",
               "volume down", "mute", "pause", "play", "next song", "minimize", "maximize", "close window", "undo", "redo", "select all", "copy", "paste"}
SINGLE = {"copy", "paste", "undo", "redo", "pause", "play", "mute", "refresh", "minimize", "maximize"}      # one word: easy to say while dictating
SURE, SURE_WRITING, LONGEST = .85, .93, 2.6
REPEATABLE = {"scroll", "media", "number", "erase"}
REPEAT_KEYS = {"tab", "backtab", "enter", "up", "down", "arrowleft", "arrowright", "space", "escape"}
lock = threading.Lock()
turn = threading.Lock()                                                         # commands run one after another
stats = collections.defaultdict(lambda: collections.deque(maxlen=60))
counts = collections.Counter()
last = {"steps": None, "at": 0.0, "window": 0}
trust = {}                                                                      # phrase -> [right, wrong]


# ---------------------------------------------------------------- what the PC's ear is trusted with
def path(): return os.path.join(FOLDER, "instant.json")


def load():
    global trust
    try:
        with open(path(), encoding="utf-8") as f: data = json.load(f)
        trust = {k: [int(v[0]), int(v[1])] for k, v in data.items() if k in HOT or k in ENGLISH_HOT} if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError, IndexError): trust = {}


def save():
    try:
        os.makedirs(FOLDER, exist_ok=True)
        with open(path() + ".tmp", "w", encoding="utf-8") as f: json.dump(trust, f)
        os.replace(path() + ".tmp", path())
    except OSError: pass


def trusted(phrase):
    right, wrong = trust.get(phrase, [0, 0])
    return wrong < 2 or right >= wrong * 6


ENGLISH_ORDER = {"play": "pause", "redo": "redo karo"}                           # Play is the same Play/Pause key


def order_of(phrase):
    """The words commands.py understands, for a phrase the PC heard."""
    p = phrase.lower().strip()
    return HOT.get(p) or ENGLISH_ORDER.get(p) or p


def eligible(seconds, writing=False, hands=False):
    """Only short recordings, only with the key (Hey Arvox needs its name in the text)."""
    return not hands and 0.25 < seconds <= LONGEST


def accept(phrase, sure, writing=False):
    """True when a phrase the PC heard may be acted on without waiting for the provider."""
    p = (phrase or "").lower().strip()
    if p not in HOT and p not in ENGLISH_HOT: return False
    if writing and p in SINGLE: return False                                        # "copy" alone in a text box is more likely dictation
    return float(sure) >= (SURE_WRITING if writing else SURE) and trusted(p)


def same(phrase, cloud_text):
    """Did the provider hear the same command? Compared by sound, so "karo" and "kro", "save" and "seyv" agree."""
    import rules
    a = "".join(rules.bones(w) for w in rules.romanize(order_of(phrase)).split())
    b = "".join(rules.bones(w) for w in rules.romanize(re.sub(r"^(?:hey |ok )?arvox[,.]? ", "", (cloud_text or "").lower())).split())
    c = "".join(rules.bones(w) for w in rules.romanize(phrase).split())
    return max(difflib.SequenceMatcher(None, a, b).ratio(), difflib.SequenceMatcher(None, c, b).ratio()) >= .6


def check(phrase, cloud_text):
    """The provider's text came after the PC acted: right or wrong is kept, per phrase."""
    if not cloud_text or not re.search(r"\w", cloud_text): return None
    ok = same(phrase, cloud_text)
    with lock:
        row = trust.setdefault(phrase, [0, 0]); row[0 if ok else 1] += 1
        row[0], row[1] = min(row[0], 500), min(row[1], 500)
        save()
    counts["hot_right" if ok else "hot_wrong"] += 1
    return ok


# ---------------------------------------------------------------- the race
def race(pcm, cloud, local, writing=False, wait_local=1.2):
    """Runs the provider (cloud()) and the PC's ear (local() -> (phrase, sure)) at the same time.
    Returns (text, who, phrase): who is "local" when the PC was sure first. The provider's answer is still checked afterwards."""
    box = queue.Queue()

    def run(name, fn):
        try: box.put((name, fn(), None))
        except Exception as e: box.put((name, None, e))
    began = time.time()
    threading.Thread(target=run, args=("cloud", cloud), daemon=True).start()
    threading.Thread(target=run, args=("local", local), daemon=True).start()
    got, heard, cloud_error = {}, None, None
    while len(got) < 2:
        try: name, value, error = box.get(timeout=max(.05, 30 - (time.time() - began)))
        except queue.Empty: break
        got[name] = (value, error)
        if name == "local" and value and accept(value[0], value[1], writing):
            heard = value[0]
            if "cloud" not in got:                                                  # the PC was sure first: act now, check later
                note("hot", (time.time() - began) * 1000); counts["hot"] += 1
                threading.Thread(target=later, args=(box, heard), daemon=True).start()
                return "Arvox " + order_of(heard), "local", heard
        if name == "cloud":
            value, cloud_error = got["cloud"]
            if value is not None:
                if heard: check(heard, value[0] if isinstance(value, tuple) else value)
                counts["cloud"] += 1
                return (value[0], value[1], None) if isinstance(value, tuple) else (value, "", None)
            if "local" not in got:                                                  # the provider failed: the PC's answer, if it is sure, is still used
                try:
                    name2, value2, _ = box.get(timeout=wait_local)
                    got[name2] = (value2, None)
                except queue.Empty: pass
            lv = got.get("local", (None, None))[0]
            if lv and accept(lv[0], lv[1], writing): counts["hot_offline"] += 1; return "Arvox " + order_of(lv[0]), "local", lv[0]
            raise cloud_error
    if cloud_error: raise cloud_error
    raise TimeoutError("no answer")


def later(box, heard):
    """The provider's text, once it comes, tells whether the PC heard right."""
    end = time.time() + 30
    while time.time() < end:
        try: name, value, error = box.get(timeout=max(.05, end - time.time()))
        except queue.Empty: return
        if name == "cloud":
            if value is not None and error is None: check(heard, value[0] if isinstance(value, tuple) else value)
            return


# ---------------------------------------------------------------- the same action twice
def steps_key(steps):
    try: return tuple((s[0], repr(s[1])[:80], s[2]) for s in steps)
    except Exception: return None


def duplicate(steps, window=0, gap=1.5):
    """True when exactly these steps were done a moment ago in the same window, and doing them again would not be wanted.
    Scrolling, volume, keys like Tab and numbers can be repeated on purpose."""
    key = steps_key(steps)
    if not key: return False
    repeatable = all(s[0] in REPEATABLE or s[0] == "press" and s[1] in REPEAT_KEYS or s[0] == "tab" and s[1] in ("next", "previous") for s in steps)
    with lock:
        twice = key == last["steps"] and time.time() - last["at"] < gap and window == last["window"] and not repeatable
        last.update(steps=key, at=time.time(), window=window)
    if twice: counts["duplicate"] += 1
    return twice


# ---------------------------------------------------------------- how fast
def note(stage, ms):
    with lock: stats[stage].append(round(ms, 1))


def median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else None


def summary():
    """How fast the last commands were, by stage: for "speed batao" and the diagnostic report."""
    names = {"listen": "Speech to text", "hot": "Heard on this PC", "decide": "Understanding", "act": "Doing it", "total": "Speech end to done"}
    rows = []
    for k in ("hot", "listen", "decide", "act", "total"):
        m = median(stats.get(k, ()))
        if m is not None: rows.append(f"{names[k]}: {m / 1000:.2f} s" if m >= 1000 else f"{names[k]}: {m:.0f} ms")
    c = counts
    if c["hot"] or c["cloud"]: rows.append(f"Heard on this PC: {c['hot']} of {c['hot'] + c['cloud']} commands" + (f", {c['hot_wrong']} heard wrong" if c["hot_wrong"] else ""))
    if c["duplicate"]: rows.append(f"Done once when heard twice: {c['duplicate']}")
    return "\n".join(rows) or "No commands timed yet. Say a few commands, then ask again."


def warm():
    """Starts the PC's ear when the key goes down, so it is ready when speech ends."""
    try:
        import offline
        if os.name == "nt": threading.Thread(target=offline.hearer.start, daemon=True).start()
    except Exception: pass


load()
