"""Knowing what comes next, so Arvox is ready before it comes.

After "file save karo", Arvox does not press Ctrl + S and wait to be told what to do. From the app and its window it knows what has to
follow: an untitled file opens the Save As window, a named file just saves, "save karo naam report desktop pe" needs Save As. The
file name and the folder are worked out before the key is pressed. Windows' own events (the window in front changed, a control
appeared) say when the expected window is there, and the next action is done at once: the name is put in the File name box and Save
is pressed. Then the result is checked: the app's title shows the new name, or the file is on the disk.

No AI is asked for any of this. Every expectation is a fixed rule for a known state ("untitled" + "save" means "Save As window"). What
happened is noted per app (app names only, never file names), and an app that keeps doing something else (Word's own Save window, a
slow app) gets a longer wait and the right first key next time.

Never by itself: replacing a file that is already there, choosing "Don't save" when an app is closed, printing. These are asked."""
import collections
import ctypes
import datetime
import json
import os
import re
import threading
import time

WIN = hasattr(ctypes, "WinDLL")
FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox")
OFFICE = {"Word", "Excel", "PowerPoint"}
UNTITLED = re.compile(r"^\W*(Untitled(?:-\d+)?|Document\d*|Book\d+|Presentation\d+|New Text Document|Unbenannt)\b(?! \S+\.\w{1,5}\b)", re.I)
DIRTY = re.compile(r"^\s*[*\u25cf\u2022]|[*\u25cf]\s*(?:-|\u2014|$)")
GENERIC = re.compile(r"^\s*(\*\.\w+|Untitled(?:-\d+)?(?:\.\w+)?|Document\d*(?:\.\w+)?|Book\d+(?:\.\w+)?|Presentation\d+(?:\.\w+)?|New Text Document(?:\.\w+)?|)\s*$", re.I)
SAVE_TITLES = re.compile(r"^(save as|save|save file|save a copy|save file as|save document)$", re.I)
REPLACE_TITLES = re.compile(r"^(confirm save as|replace file|confirm file replace)$", re.I)
PRINT_TITLES = re.compile(r"^print$", re.I)
BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
lock = threading.Lock()
history = collections.deque(maxlen=40)                                         # (time, app, action, outcome, seconds), this run only
learned = {}                                                                   # "app|action|state" -> {outcome: count}
SAVE_KEYS = {"save": (0x53, 0x11), "save_as": (0x53, 0x11, 0x10), "f12": (0x7B,)}


class Problem(Exception):
    def __init__(self, text, kind="bad"):
        super().__init__(text); self.kind = kind


# ---------------------------------------------------------------- what the window says about its file
def name_in_title(title, app=""):
    """The file's name from a window title: "*notes.txt - Notepad" -> "notes.txt"."""
    t = re.sub(r"^\s*[*\u25cf\u2022]\s*", "", title or "")
    parts = re.split(r"\s+[-\u2013\u2014|]\s+", t)
    return parts[0].strip(" *\u25cf") if parts else ""


def state_of(title, app=""):
    """The state of a document window, from its title alone: untitled or named, with unsaved changes or not."""
    name = name_in_title(title, app)
    return {"name": name, "untitled": bool(UNTITLED.match(name)) or not name, "dirty": bool(DIRTY.search(title or ""))}


# ---------------------------------------------------------------- where the file goes
def folder_of(place):
    """Desktop, Documents or Downloads, where Windows really keeps them (OneDrive can move Desktop and Documents)."""
    place = (place or "").lower()
    if not place: return ""
    if WIN:
        try:
            ids = {"desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
                   "downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}
            class GUID(ctypes.Structure): _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]
            g = GUID(); ctypes.oledll.ole32.CLSIDFromString(ids[place], ctypes.byref(g))
            out = ctypes.c_wchar_p(); ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out))
            path = out.value; ctypes.windll.ole32.CoTaskMemFree(out)
            if path: return path
        except Exception: pass
    return os.path.join(os.path.expanduser("~"), place.capitalize())


def file_name(said, suggested, now=None):
    """The name to give the file. What the user said comes first; a real name the app suggests stays; "Untitled" is never kept."""
    said = BAD_NAME.sub(" ", said or "").strip(" .")
    if said: return " ".join(said.split())[:120]
    if suggested and not GENERIC.match(suggested): return suggested
    return "Arvox note " + (now or datetime.datetime.now()).strftime("%Y-%m-%d %H%M")


def plan(app, title, said_name="", place="", as_new=False):
    """What to press and what to expect, before anything is pressed. Pure rules: no AI, no reading the screen."""
    st = state_of(title, app)
    new_file = st["untitled"] or bool(said_name) or bool(place) or as_new
    if not new_file: key = "save"
    elif app in OFFICE: key = "f12"                                           # Office's own Save window has no folder box; F12 is the Windows one
    elif st["untitled"]: key = "save"
    else: key = "save_as"
    expect = "save_window" if new_file else "saved"
    seen = learned.get(f"{app}|save|{'new' if new_file else 'named'}", {})
    if expect == "saved" and seen.get("save_window", 0) > seen.get("saved", 0) + 1: expect = "save_window"      # this app always asks
    return {"key": key, "expect": expect, "state": st, "name": said_name, "place": place, "folder": folder_of(place)}


# ---------------------------------------------------------------- noting what happened
def path(): return os.path.join(FOLDER, "predict.json")


def load():
    global learned
    try:
        with open(path(), encoding="utf-8") as f: data = json.load(f)
        learned = {k: {o: int(n) for o, n in v.items()} for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}
    except (OSError, ValueError): learned = {}


def note(app, action, state, outcome, seconds):
    """Keeps what an app did after an action. App names only; at most 200 entries."""
    with lock:
        history.append((time.time(), app, action, outcome, round(seconds, 2)))
        key = f"{app}|{action}|{state}"[:80]
        row = learned.pop(key, {}); row[outcome] = min(row.get(outcome, 0) + 1, 50); learned[key] = row
        while len(learned) > 200: learned.pop(next(iter(learned)))
        try:
            os.makedirs(FOLDER, exist_ok=True)
            with open(path() + ".tmp", "w", encoding="utf-8") as f: json.dump(learned, f)
            os.replace(path() + ".tmp", path())
        except OSError: pass


def recent(n=10): return list(history)[-n:]


# ---------------------------------------------------------------- talking to Windows (one small layer, so it can be tested)
class Windows:
    def __init__(self):
        import screen
        self.screen = screen
        if WIN:
            self.user = ctypes.WinDLL("user32")
            self.user.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_size_t)]
            self.user.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
            self.user.GetParent.restype = ctypes.c_void_p; self.user.GetParent.argtypes = [ctypes.c_void_p]

    def front(self): return self.screen.front()
    def title(self, w): return self.screen.title(w) if w else ""
    def cls(self, w): return self.screen.class_of(w) if w else ""
    def alive(self, w): return bool(w) and bool(self.user.IsWindow(ctypes.c_void_p(w))) and bool(self.user.IsWindowVisible(ctypes.c_void_p(w)))

    def pid(self, w):
        p = ctypes.c_ulong(); self.user.GetWindowThreadProcessId(ctypes.c_void_p(w), ctypes.byref(p)); return p.value

    def changes(self, w):
        try:
            import changes
            return changes.seen(w) if changes.running() else None
        except Exception: return None

    def name_box(self, dialog):
        """The File name box of a Windows Save or Open window: an Edit inside a ComboBox inside a ComboBoxEx32."""
        found = []
        Each = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def each(w, _):
            if self.cls(w) == "Edit" and self.user.IsWindowVisible(ctypes.c_void_p(w)):
                p = self.user.GetParent(w); g = self.user.GetParent(p) if p else 0
                if p and self.cls(p) == "ComboBox" and g and self.cls(g) == "ComboBoxEx32": found.append(w); return False
            return True
        self.user.EnumChildWindows(ctypes.c_void_p(dialog), Each(each), None)
        if found: return found[0]
        self.user.GetDlgItem.restype = ctypes.c_void_p; self.user.GetDlgItem.argtypes = [ctypes.c_void_p, ctypes.c_int]
        for cid in (1148, 1152):                                              # the File name control by its fixed id (new and old Save windows)
            h = self.user.GetDlgItem(ctypes.c_void_p(dialog), cid)
            if not h: continue
            if self.cls(h) == "Edit" and self.user.IsWindowVisible(ctypes.c_void_p(h)): return h
            inner = []

            def edit(w, _):
                if self.cls(w) == "Edit" and self.user.IsWindowVisible(ctypes.c_void_p(w)): inner.append(w); return False
                return True
            self.user.EnumChildWindows(ctypes.c_void_p(h), Each(edit), None)
            if inner: return inner[0]
        return 0

    def words(self, window):
        """The fixed words inside a Windows message box (its Static controls), such as "File already exists"."""
        out = []
        Each = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def each(w, _):
            if self.cls(w) == "Static" and len(out) < 12: out.append(self.text(w))
            return True
        self.user.EnumChildWindows(ctypes.c_void_p(window), Each(each), None)
        return " ".join(out)

    def text(self, box):
        buf = ctypes.create_unicode_buffer(1024); r = ctypes.c_size_t()
        self.user.SendMessageTimeoutW(ctypes.c_void_p(box), 0x000D, ctypes.c_void_p(1024), ctypes.cast(buf, ctypes.c_void_p), 0x0002, 1500, ctypes.byref(r))     # WM_GETTEXT
        return buf.value

    def set_text(self, box, text):
        buf = ctypes.create_unicode_buffer(text); r = ctypes.c_size_t()
        ok = self.user.SendMessageTimeoutW(ctypes.c_void_p(box), 0x000C, None, ctypes.cast(buf, ctypes.c_void_p), 0x0002, 1500, ctypes.byref(r))                # WM_SETTEXT
        return bool(ok) and self.text(box) == text

    def command(self, dialog, button): return bool(self.user.PostMessageW(ctypes.c_void_p(dialog), 0x0111, ctypes.c_void_p(button), None))    # WM_COMMAND, does not wait
    def press(self, *keys): self.screen.press(*keys)
    def owner_of(self, w):
        self.user.GetWindow.restype = ctypes.c_void_p; self.user.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        return self.user.GetWindow(ctypes.c_void_p(w), 4) or 0                 # GW_OWNER

    def tap(self, window, names):
        """Presses a button by its name (an app's own "Save changes?" question). True when pressed."""
        import look
        for name in names:
            try: look.tap(name, 0, name, (None, []), True); return True
            except Exception: continue
        return False

    def names(self, window):
        """The names of the buttons in a window, through UI Automation."""
        try:
            import look
            with look.Eyes() as eyes: return [t.name for x in look.surfaces(window) for t in eyes.things(x) if t.kind == "button" and t.name]
        except Exception: return []


ui = None


def windows():
    global ui
    if ui is None: ui = Windows()
    return ui


# ---------------------------------------------------------------- waiting for what was expected
def watch(check, limit, stopped=lambda: False):
    """Waits until check() gives something, at most limit seconds. Looks again as soon as Windows says the screen changed, and at
    least every 0.3 seconds when it says nothing (some windows are not heard). Returns what check() gave, or None."""
    u, end, last, looked = windows(), time.time() + limit, None, 0.0
    while True:
        now = time.time()
        front = u.front(); mark = (front, u.changes(front))
        if mark != last or mark[1] is None or now - looked > .3:
            last, looked = mark, now
            try:
                got = check()
                if got: return got
            except Exception: pass
        if now >= end or stopped(): return None
        time.sleep(.03 if mark[1] is not None else .08)


def kind_of(window, owner_pid):
    """What a window in front is, by fixed rules: "save_window", "replace", "print" or ""."""
    u = windows()
    if not window or u.pid(window) != owner_pid: return ""
    title, cls = u.title(window).strip(), u.cls(window)
    if cls == "#32770":
        if REPLACE_TITLES.match(title): return "replace"
        if SAVE_TITLES.match(title) or u.name_box(window): return "save_window"
        if PRINT_TITLES.match(title): return "print"
        if re.search(r"already exists|want to replace|replace it\?", u.words(window) + " " + title, re.I): return "replace"
    return ""


# ---------------------------------------------------------------- save
def save(app, said_name="", place="", as_new=False, stopped=lambda: False, base=3.0):
    """Saves the file in front, ready for what comes next. Returns what to show. Raises Problem("...", "ask") before replacing a file."""
    import waits
    u = windows()
    window = u.front()
    if not window: raise Problem("No window is open")
    owner = u.pid(window)
    if kind_of(window, owner) == "save_window":                               # the Save window is already open: it is filled, nothing is pressed or learned
        main = getattr(u, "owner_of", lambda w: 0)(window) or window
        return fill(window, main, owner, app, plan(app, u.title(main), said_name, place, True), stopped)
    title = u.title(window)
    p = plan(app, title, said_name, place, as_new)
    plain = not (p["state"]["untitled"] or said_name or place or as_new)
    began = time.time(); key = f"predict save {app}"
    u.press(*SAVE_KEYS[p["key"]])

    def outcome():
        now = u.front()
        k = kind_of(now, owner)
        if k == "save_window": return ("save_window", now)
        if k == "replace": return ("replace", now)
        if now == window:
            st = state_of(u.title(window), app)
            if plain and not st["dirty"] and (p["state"]["dirty"] or time.time() - began > .4): return ("saved", window)   # a named file saves where it is
            if not plain and not st["dirty"] and not st["untitled"] and st["name"] != p["state"]["name"]: return ("saved", window)
        return None
    limit = waits.budget(key, base if p["expect"] == "save_window" else 1.5)
    got = watch(outcome, limit, stopped)
    if stopped(): raise Problem("Stopped")
    if not got:
        note(app, "save", "new" if p["expect"] == "save_window" else "named", "nothing", limit)
        if plain and not state_of(u.title(window), app)["dirty"]: return "Saved"                # it was saved before; nothing to see
        raise Problem("Saved, not confirmed: no change was seen", "unsure")
    waits.note(key, time.time() - began)
    note(app, "save", "new" if p["state"]["untitled"] or p["name"] or p["place"] else "named", got[0], time.time() - began)
    if got[0] == "saved": return "Saved"
    if got[0] == "replace": return ask_replace(got[1], app, window, "")
    return fill(got[1], window, owner, app, p, stopped)


def fill(dialog, window, owner, app, p, stopped=lambda: False, closing=False):
    """The Save As window is there: the name (and folder) go in the File name box, then Save. Then the result is checked."""
    u = windows()
    box = u.name_box(dialog)
    if not box:
        u.press(0x4E, 0x12)                                                   # Alt + N: the File name box
        box = watch(lambda: u.name_box(dialog), 1.0, stopped)
    if not box: raise Problem("The Save window is open. Please type the name yourself", "unsure")
    suggested = u.text(box)
    name = file_name(p["name"], suggested)
    target = os.path.join(p["folder"], name) if p["folder"] else name
    if not u.set_text(box, target): raise Problem("The Save window is open. Please type the name yourself", "unsure")
    u.command(dialog, 1)                                                      # IDOK: Save
    began = time.time()

    def after():
        now = u.front()
        k = kind_of(now, owner)
        if k == "replace": return ("replace", now)
        if k == "save_window" and time.time() - began > .6 and not gone.get("again"):     # some Save windows open the folder first and need Save once more
            gone.clear(); gone["again"] = 1
            again = u.name_box(now)
            if again and (u.text(again).strip() in ("", name, target) or u.set_text(again, name)): u.command(now, 1)
            return None
        if closing and not u.alive(dialog) and not u.alive(window): return ("named", now)     # the app closes only after the file was saved
        if not u.alive(dialog) and (now == window or u.pid(now) == owner):
            gone.setdefault("at", time.time())
            shown = state_of(u.title(window), app)["name"].lower()
            base = os.path.splitext(name)[0].lower()
            if base and base in shown: return ("named", now)
            if p["folder"] and any(os.path.exists(os.path.join(p["folder"], f)) for f in (name, name + ".txt", name + ".docx", name + ".xlsx", name + ".pptx")): return ("named", now)
            return ("closed", now) if time.time() - gone["at"] > 1.5 else None          # the file can be written a moment later
        return None
    gone = {}
    got = watch(after, 5.0, stopped)
    note(app, "save_window", "fill", got[0] if got else "nothing", time.time() - began)
    if got and got[0] == "replace": return ask_replace(got[1], app, window, name)
    if got and got[0] == "named": return "Saved as " + name[:40] + (" on " + p["place"].capitalize() if p["place"] else "")
    if got and got[0] == "closed": raise Problem("Saved, not confirmed: the title did not change", "unsure")
    raise Problem("The Save window is still open. Please check it", "unsure")


pending = {}


def ask_replace(dialog, app, window, name):
    pending.clear(); pending.update(kind="replace", dialog=dialog, window=window, app=app, name=name, at=time.time())
    raise Problem(f"{(name or 'This file')[:40]} is already there. Replace it? Say yes", "ask")


def replace(stopped=lambda: False):
    """The user said yes to replacing the file: only if that same question is still in front."""
    u = windows()
    p, pending_ = dict(pending), pending.clear()
    if p.get("kind") != "replace" or time.time() - p.get("at", 0) > 60 or u.front() != p.get("dialog") or not u.alive(p["dialog"]):
        raise Problem("That question is not on the screen any more")
    u.command(p["dialog"], 6)                                                 # IDYES
    if watch(lambda: not u.alive(p["dialog"]), 1.2, stopped) is None:
        u.press(0x59, 0x12)                                                   # Alt + Y, for windows that do not take the message
    if watch(lambda: not u.alive(p["dialog"]), 2.0, stopped) is None: raise Problem("The question is still open. Please answer it yourself", "unsure")
    return "Replaced " + (p.get("name") or "the file")[:40]


# ---------------------------------------------------------------- closing a window that has unsaved work
SAVE_BUTTONS, DONT_BUTTONS, CANCEL_BUTTONS = ("Save", "Save changes"), ("Don't save", "Don't Save", "Do not save", "No"), ("Cancel",)


def closing(window, app, stopped=lambda: False):
    """After a close: the window went away (closed), or the app asks to save. The app's question is never answered by Arvox alone."""
    u = windows()
    owner, began = u.pid(window), time.time()

    def after():
        if not u.alive(window): return ("closed", 0)
        now = u.front()
        if now != window and u.pid(now) == owner and u.cls(now) == "#32770": return ("asks", now)
        if time.time() - began > .8:
            names = u.names(now if u.pid(now) == owner else window)
            if any(n.lower().replace("\u2019", "'") in ("don't save", "do not save") for n in names): return ("asks", now)
        return None
    got = watch(after, 2.5, stopped)
    note(app, "close", "any", got[0] if got else "nothing", time.time() - began)
    if not got: raise Problem("Asked to close, not confirmed", "unsure")
    if got[0] == "closed": return "Closed"
    pending.clear(); pending.update(kind="unsaved", dialog=got[1], window=window, app=app, at=time.time())
    raise Problem(f"{app or 'The app'} has unsaved work. Say 'save karo', 'save mat karo' or 'rehne do'", "choose")


def answer(choice, stopped=lambda: False):
    """The user's answer to "save changes?": save, dont or cancel. Pressed only while that question is still there."""
    u = windows()
    p = dict(pending); pending.clear()
    if p.get("kind") != "unsaved" or time.time() - p.get("at", 0) > 120 or not u.alive(p.get("window")):
        raise Problem("That question is not on the screen any more")
    dialog = p["dialog"]
    classic = dialog != p["window"] and u.cls(dialog) == "#32770"
    if classic: u.command(dialog, {"save": 6, "dont": 7, "cancel": 2}[choice])
    elif not u.tap(dialog, {"save": SAVE_BUTTONS, "dont": DONT_BUTTONS, "cancel": CANCEL_BUTTONS}[choice]):
        raise Problem("I could not press it. Please answer the app yourself", "unsure")
    if choice == "cancel": return "Kept open"
    if choice == "save":
        got = watch(lambda: kind_of(u.front(), u.pid(p["window"])) == "save_window" and u.front() or not u.alive(p["window"]) and "closed", 3.0, stopped)
        if got and got != "closed":
            pl = plan(p["app"], u.title(p["window"]), "", "", True)
            return fill(got, p["window"], u.pid(p["window"]), p["app"], pl, stopped, True).replace("Saved", "Saved and closed", 1)
        if got == "closed": return "Saved and closed"
        raise Problem("Saved, not confirmed", "unsure")
    if watch(lambda: not u.alive(p["window"]), 2.5, stopped): return "Closed without saving"
    raise Problem("Asked to close, not confirmed", "unsure")


# ---------------------------------------------------------------- print: only the window, never the printing
def printing(app, stopped=lambda: False):
    u = windows()
    window = u.front(); owner = u.pid(window)
    u.press(0x50, 0x11)
    got = watch(lambda: kind_of(u.front(), owner) == "print" or (u.front() == window and "print" in " ".join(u.names(window)).lower() and "printer" in " ".join(u.names(window)).lower()), 3.0, stopped)
    note(app, "print", "any", "print" if got else "nothing", 0)
    if not got: raise Problem("Print window not seen yet", "unsure")
    return "Print window open. Check it and press Print yourself"


load()
