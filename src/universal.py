"""One way to work in every app, without knowing the app.

Arvox does not need a list of apps for save, search, fill a box, delete the selected item, or copy a page. It asks Windows what is
in front: the window, its program and title, the control that has the keyboard (its name, its kind, its automation id) and what
that control can do (UI Automation patterns). Then it does the action the most direct way the control offers, and checks the result:

  1. the control's own action: UI Automation Invoke, Value (set text), SelectionItem, without moving the mouse
  2. the older accessibility layer (MSAA, through UI Automation's LegacyIAccessible pattern) for apps that only have that
  3. a Windows message to a classic control (WM_SETTEXT to an Edit box)
  4. the keyboard (Ctrl + S, Delete), only where the meaning is the same in every app
  5. a picture of the screen (OCR, vision.py), only when nothing above found the control

The same safety rules hold everywhere: nothing is deleted, replaced or closed without saving unless the user says yes to that exact
item, password boxes are never touched, and "done" needs proof."""
import ctypes
import re
import time

WIN = hasattr(ctypes, "WinDLL")
TYPES = {50000: "button", 50002: "checkbox", 50003: "combo", 50004: "text box", 50005: "link", 50006: "image", 50007: "list item", 50008: "list",
         50011: "menu item", 50019: "tab", 50020: "text", 50023: "tree", 50024: "tree item", 50025: "custom", 50029: "data item", 50030: "document",
         50032: "window", 50033: "pane", 50036: "table", 50026: "group"}
ITEMS = {"list item", "tree item", "data item", "custom", "tab"}
INVOKE, SELECTION_ITEM, VALUE, TEXT, LEGACY = 10000, 10010, 10002, 10014, 10018


class Problem(Exception):
    def __init__(self, text, kind="bad"):
        super().__init__(text); self.kind = kind


# ---------------------------------------------------------------- what is in front, for any app
class Context:
    """The app in front as Windows describes it. Nothing here depends on the app's name."""
    def __init__(self, **kw):
        self.window, self.program, self.title, self.cls, self.pid, self.app = 0, "", "", "", 0, ""
        self.dialog, self.doc, self.focus = "", {}, {}
        self.__dict__.update(kw)

    def document_like(self):
        """A window that holds a file: its title names one, says Untitled, or shows unsaved changes."""
        return bool(self.doc.get("untitled") or self.doc.get("dirty") or re.search(r"\S\.[A-Za-z0-9]{1,5}\b", self.doc.get("name", "")))


def element_info(eyes, el):
    """Name, kind, automation id, class and what the element can do, read from UI Automation."""
    if not el: return {}
    info = {"name": " ".join(eyes.text(el, 23).split())[:200], "kind": TYPES.get(eyes.number(el, 21), "other"), "id": eyes.text(el, 29)[:80],
            "class": eyes.text(el, 30)[:80], "password": bool(eyes.number(el, 35)), "hwnd": eyes.number(el, 36) & 0xFFFFFFFF}
    info["can"] = [n for n, p in (("invoke", INVOKE), ("value", VALUE), ("select", SELECTION_ITEM), ("text", TEXT), ("legacy", LEGACY))
                   if eyes.get(el, 16, ctypes.c_int(p))]
    return info


def context():
    """Reads the front window and the control that has the keyboard."""
    import screen, predict
    ctx = Context()
    if not WIN: return ctx
    window = screen.current()
    if not window: return ctx
    u = predict.windows()
    ctx.window, ctx.program, ctx.title, ctx.cls, ctx.pid = window, screen.program_of(window), screen.title(window), screen.class_of(window), u.pid(window)
    ctx.app = screen.app_now()
    ctx.dialog = predict.kind_of(window, ctx.pid) or ("dialog" if ctx.cls == "#32770" else "")
    ctx.doc = predict.state_of(ctx.title, ctx.app)
    try:
        import look
        with look.Eyes() as eyes:
            ctx.focus = element_info(eyes, eyes.get(eyes.auto, 8))                     # GetFocusedElement
    except Exception: ctx.focus = {}
    return ctx


# ---------------------------------------------------------------- doing things the most direct way
def bstr(text):
    make = ctypes.WinDLL("oleaut32").SysAllocString; make.restype = ctypes.c_void_p; make.argtypes = [ctypes.c_wchar_p]
    return ctypes.c_void_p(make(text))


def free(s):
    f = ctypes.WinDLL("oleaut32").SysFreeString; f.argtypes = [ctypes.c_void_p]; f(s)


def press(eyes, thing):
    """Presses a control: Invoke, then select (list items), then MSAA's default action. Returns the way it worked, or ""."""
    way = eyes.get(thing.press, 16, ctypes.c_int(INVOKE))
    if way and eyes.call(way, 3) == 0: return "invoke"
    way = eyes.get(thing.press, 16, ctypes.c_int(SELECTION_ITEM))
    if way and eyes.call(way, 3) == 0: return "select"
    way = eyes.get(thing.press, 16, ctypes.c_int(LEGACY))
    if way and eyes.call(way, 4) == 0: return "msaa"                                   # DoDefaultAction
    return ""


def read_value(eyes, item):
    way = eyes.get(item, 16, ctypes.c_int(VALUE))
    return eyes.text(way, 4) if way else ""                                             # CurrentValue


def set_value(eyes, thing, text):
    """Puts text in a box: Value pattern, then MSAA, then WM_SETTEXT, then the keyboard. True only when the box then holds it."""
    import screen
    if thing.secret: raise Problem("I never use password boxes")
    way = eyes.get(thing.press, 16, ctypes.c_int(VALUE))
    if way:
        s = bstr(text); eyes.call(way, 3, s); free(s)
        if read_value(eyes, thing.press) == text: return "value"
    way = eyes.get(thing.press, 16, ctypes.c_int(LEGACY))
    if way and eyes.call(way, 5, ctypes.c_wchar_p(text)) == 0 and (eyes.text(way, 9) == text or read_value(eyes, thing.press) == text): return "msaa"     # LegacyIAccessible CurrentValue
    hwnd = eyes.number(thing.press, 36) & 0xFFFFFFFF
    if hwnd and screen.class_of(hwnd) in ("Edit", "RichEdit20W", "RICHEDIT50W"):
        import predict
        if predict.windows().set_text(hwnd, text): return "message"
    import look
    look.click(thing, eyes); time.sleep(.15)
    if screen.focus() != "box": return ""
    screen.press(0x41, screen.CTRL); time.sleep(.05)
    screen.send(*[(0, ord(c), up) for c in text for up in (0, 1)]); time.sleep(.2)
    return "keys" if read_value(eyes, thing.press) in (text, "") else ""


def boxes(eyes, window):
    import look
    return [t for x in look.surfaces(window) for t in eyes.things(x, True) if t.kind in ("text box", "list") and not t.off]


# ---------------------------------------------------------------- fill a box ("dialog me file name report bhar do")
def fill(label, text, ctx=None, stopped=lambda: False):
    """Fills a box in the window in front. The file name box of a Save or Open window is filled through Windows itself; any other
    box is found by its label, or is the box that has the keyboard, or the only box there is. Nothing is pressed after it."""
    import predict, look
    ctx = ctx or context()
    if not ctx.window: raise Problem("No window is open")
    text = text.strip()
    if not text: raise Problem("Say what to write in it")
    u = predict.windows()
    if ctx.dialog in ("save_window",) or re.search(r"file ?name|naam", label or "", re.I) and u.name_box(ctx.window):
        box = u.name_box(ctx.window)
        if box and u.set_text(box, text): return f"File name: {text[:40]}"
    with look.Eyes() as eyes:
        found = boxes(eyes, ctx.window)
        if not found: raise Problem("I see no box to fill here")
        open_ = [t for t in found if not t.secret]
        pick = look.find(label, open_) if label else None
        if not pick and ctx.focus.get("kind") in ("text box", "combo", "document") and not ctx.focus.get("password"):
            pick = next((t for t in open_ if t.name == ctx.focus.get("name") and t.name), None)
        if not pick and len(open_) == 1: pick = open_[0]
        if not pick:
            if any(t.secret for t in found) and len(open_) == 0: raise Problem("I never use password boxes")
            raise Problem("Which box? Say its name, like 'file name me report bharo'", "bad")
        how = set_value(eyes, pick, text)
        if not how: raise Problem("I could not write in that box. Please type it yourself", "unsure")
        return f"{(pick.name or 'Box')[:30]}: {text[:40]}"


# ---------------------------------------------------------------- what Arvox learned about each program, this run
profiles = {}                                                                   # program -> {"blind": bool, "save": "button"|"none", "ref": name}


def profile(program):
    p = profiles.setdefault(program or "?", {"blind": False, "save": "", "ref": "", "at": time.time()})
    while len(profiles) > 100: profiles.pop(next(iter(profiles)))
    return p


def quick_find(eyes, window, name):
    """A control found again by its exact name with one Windows question (FindFirst), instead of reading the whole window."""
    import look
    root = eyes.get(eyes.auto, 6, ctypes.c_void_p(window))
    if not root or not name: return None
    s = bstr(name)
    try:
        cond = eyes.get(eyes.auto, 23, ctypes.c_int(30005), look.Variant(8, 0, 0, 0, s.value or 0, 0))     # Name == name
        el = eyes.get(root, 5, ctypes.c_int(4), cond) if cond else None                                 # FindFirst, all descendants
    finally: free(s)
    if not el or eyes.number(el, 38): return None                                                      # gone or out of sight
    box = eyes.place(el) if hasattr(eyes, "place") else (0, 0, 10, 10)
    return look.Thing(name, "button", box or (0, 0, 10, 10), "", False, el, window) if box else None


# ---------------------------------------------------------------- save, in any app
def save(name="", place="", as_new=False, stopped=lambda: False):
    """Saves in the app in front. A window that holds a file is saved with predict.py (Ctrl + S, the Save window, the proof). Any other
    app is saved with its own Save button, found by Windows' description, never by guessing a key."""
    import predict, look
    ctx = context()
    if not ctx.window: raise Problem("No window is open")
    if ctx.document_like() or name or place or as_new or ctx.dialog == "save_window":
        try: return predict.save(ctx.app, name, place, as_new, stopped)
        except predict.Problem as p: raise Problem(str(p), p.kind)
    prof = profile(ctx.program)
    if prof["save"] == "none" and time.time() - prof["at"] < 600: raise Problem("This app shows no Save button. Say what to press, or press it yourself")
    with look.Eyes() as eyes:
        thing = quick_find(eyes, ctx.window, prof["ref"]) if prof["ref"] else None           # the Save button found last time, asked for by its name
        if not thing:
            things = [] if prof["blind"] and time.time() - prof["at"] < 600 else [t for x in look.surfaces(ctx.window) for t in eyes.things(x)]
            prof["blind"], prof["at"] = not things, time.time()
            named = [t for t in things if t.kind in ("button", "menu item", "item") and re.fullmatch(r"(?i)\s*(save|save changes|save file|save all|save now|apply and save)\s*", t.name or "")]
            if not named:
                prof["save"] = "none"
                raise Problem("This app shows no Save button. Say what to press, or press it yourself")
            thing = named[0]; prof.update(save="button", ref=thing.name)
        how = press(eyes, thing)
        if not how:
            look.click(thing, eyes); how = "click"
    before = ctx.title

    def proof():
        now = predict.windows().front()
        if predict.kind_of(now, ctx.pid) == "save_window": return "window"
        if now == ctx.window and predict.state_of(predict.windows().title(now))["dirty"] is False and predict.state_of(before)["dirty"]: return "title"
        with look.Eyes() as eyes:
            again = [t for x in look.surfaces(ctx.window) for t in eyes.things(x) if t.name == thing.name and t.kind == thing.kind]
            if not again: return "gone"                                                 # a Save button that goes away (or greys out) after saving
        return None
    got = predict.watch(proof, 2.0, stopped)
    if got == "window":
        try: return predict.save(ctx.app, name, place, True, stopped)
        except predict.Problem as p: raise Problem(str(p), p.kind)
    if got: return "Saved"
    raise Problem("Pressed Save, not confirmed", "unsure")


# ---------------------------------------------------------------- delete the selected item, in any app
pending = {}


def selected(ctx):
    """The item that has the keyboard, when it is an item in a list, tree or table (an email, a song, a row). Text is not an item."""
    f = ctx.focus or {}
    if f.get("kind") in ITEMS and f.get("name") and not f.get("password"): return f
    return None


def ask_delete(stopped=lambda: False):
    """First step of "selected item delete karo": names the exact item and asks. Nothing is pressed."""
    ctx = context()
    if not ctx.window: raise Problem("No window is open")
    item = selected(ctx)
    if not item:
        if (ctx.focus or {}).get("kind") in ("text box", "document"): raise Problem("That is text. Say 'ye text mita do' to erase it")
        raise Problem("I cannot see which item is selected. Click it once, then say it again")
    pending.clear(); pending.update(kind="delete", window=ctx.window, item=item, app=ctx.app, at=time.time())
    raise Problem(f"Delete \u201c{item['name'][:50]}\u201d{' in ' + ctx.app if ctx.app else ''}? Say yes", "ask")


def delete(stopped=lambda: False):
    """The user said yes: Delete is pressed only if the same item still has the keyboard in the same window. Then it is checked."""
    import screen, predict, look
    p = dict(pending); pending.clear()
    if p.get("kind") == "confirm": return confirm(p, stopped)
    if p.get("kind") != "delete" or time.time() - p.get("at", 0) > 60: raise Problem("Say it again, please: nothing is waiting")
    ctx = context()
    now = selected(ctx)
    if ctx.window != p["window"] or not now or now.get("name") != p["item"]["name"]: raise Problem("The selection changed, so nothing was deleted")
    name = p["item"]["name"]
    count = lambda eyes: sum(1 for x in look.surfaces(ctx.window) for t in eyes.things(x, True) if t.name == name)
    with look.Eyes() as eyes: before = count(eyes)
    screen.press(0x2E)                                                                  # Delete: the same meaning in every app

    def proof():
        front = predict.windows().front()
        if front != ctx.window and predict.windows().pid(front) == ctx.pid: return ("asks", front)
        with look.Eyes() as eyes:
            if count(eyes) < before: return ("gone", 0)
        return None
    got = predict.watch(proof, 2.5, stopped)
    if got and got[0] == "asks":
        pending.clear(); pending.update(kind="confirm", window=ctx.window, dialog=got[1], name=name, pid=ctx.pid, at=time.time())
        raise Problem(f"The app asks again before deleting \u201c{name[:40]}\u201d. Say yes to confirm", "ask")
    if got: return f"Deleted {name[:40]}"
    raise Problem("Pressed Delete, not confirmed", "unsure")


def confirm(p, stopped=lambda: False):
    """The app's own "are you sure?" after the user said yes twice. Its Delete, Yes or OK button is pressed, only in that window."""
    import predict, look
    u = predict.windows()
    if time.time() - p.get("at", 0) > 60 or u.front() != p["dialog"] or not u.alive(p["dialog"]): raise Problem("That question is not on the screen any more")
    with look.Eyes() as eyes:
        things = [t for t in eyes.things(p["dialog"]) if t.kind == "button"]
        pick = next((t for want in ("delete", "yes", "remove", "ok", "move to trash", "move to recycle bin") for t in things if (t.name or "").strip().lower().replace("&", "") == want), None)
        if not pick: raise Problem("Please answer the app's question yourself", "unsure")
        if not press(eyes, pick): look.click(pick, eyes)
    if predict.watch(lambda: not u.alive(p["dialog"]), 2.5, stopped): return f"Deleted {p['name'][:40]}"
    raise Problem("Pressed it, not confirmed", "unsure")


# ---------------------------------------------------------------- the whole text of a page, without AI
PAGE_TEXT = re.compile(r"(?:(?:is|iss|this|current|the|ye|yeh) )?(?:(?:page|window|screen|document|file|app)(?: ka| ki| ke| of| on)? )?(?:(?:poora|pura|saara|sara|sabhi|all|whole|full|entire|the) )*(?:text|likha hua|content|matter)(?: (?:of|on|from) (?:the |this )?(?:page|window|screen|document))?", re.I)


def native_text(window):
    """The text of a classic Windows text box in the window (Notepad, many older apps), straight from the control. "" when none."""
    if not WIN or not window: return ""
    import screen, predict
    u, found = predict.windows(), []
    Each = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def each(w, _):
        if screen.class_of(w) in ("Edit", "RichEdit20W", "RICHEDIT50W", "RichEditD2DPT") and u.user.IsWindowVisible(ctypes.c_void_p(w)):
            style = u.user.GetWindowLongW(ctypes.c_void_p(w), -16)
            if style & 0x0004 and not style & 0x0020: found.append(w)               # many lines (ES_MULTILINE), not a password box (ES_PASSWORD)
        return True
    u.user.EnumChildWindows(ctypes.c_void_p(window), Each(each), None)
    texts = [u.text(w) for w in found[:4]]
    return max(texts, key=len) if texts else ""


def page_text(most=20000):
    """Every text the window shows, in order, word for word: from a classic text box first, then UI Automation, then the screen's
    picture (OCR). Codes, passwords and card numbers stop it."""
    import guide, screen
    text = ""
    try: text = native_text(screen.current())[:most]
    except Exception: text = ""
    if not text.strip():
        try:
            page = guide.read_page()
            out, last = [], None
            for t in page.rows:
                if t.off or t.secret: continue
                words = t.value if t.kind == "document" and t.value else t.name if t.kind in ("text", "heading", "link", "document") else ""
                words = (words or "").strip()
                if not words or words == last: continue
                out.append(words); last = words
                if sum(len(x) for x in out) > most: break
            text = "\n".join(out)[:most]
        except Exception: text = ""
    if not text.strip() and WIN:
        try:
            import vision
            text = "\n".join(line for line, _, _ in vision.read(screen.current()))[:most]       # the picture stays on the PC and is deleted at once
        except Exception: text = ""
    if not text.strip(): raise Problem("I see no text on this page")
    if re.search(r"(?i)\b(otp|password|passcode|cvv|verification code)\b", text) or re.search(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)", text):
        raise Problem("This page has a code, password or card number, so I do not copy it")
    return text


def cleaned_search(what):
    """"is app mein python" -> "python": the words about where to search are not searched for."""
    w = re.sub(r"^(?:(?:is|iss|this|isi|current|ye|yeh) )?(?:app|application|window|program|software|page|site|website)(?: (?:me|mein|main|par|pe|in|on))? ", "", what.strip(), flags=re.I)
    w = re.sub(r"^(?:yahan|yaha|yahaan|isme|ismein|isme|here|idhar)(?: (?:pe|par|me|mein))? ", "", w, flags=re.I)
    w = re.sub(r" (?:yahan|isme|ismein|here|is app me|is app mein|in this app)$", "", w, flags=re.I)
    return w.strip() or what
