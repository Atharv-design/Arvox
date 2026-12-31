"""The engine: what a command means (intent and its parts), how risky each step is, the order steps run in,
the check of a plan the AI made, the check after opening apps and sites, and the numbers that show how fast Arvox is.
Code decides every action. The AI only says what the user wants, in the fixed shape of steps."""
import json
import os
import re
import time

from roman import romanize

# ---------------------------------------------------------------- risk
LEVELS = ("read", "change", "send", "money", "delete")
POLICY = {"read": "silent", "change": "silent", "send": "yes", "money": "never", "delete": "yes"}
STEP_LEVEL = {"ask": "read", "show": "read", "guide": "read", "find": "read", "numbers": "read", "cal_view": "read", "link": "read", "scroll": "read", "tab": "read",
              "check": "read", "take": "read", "picked": "read", "yes": "read", "no": "read", "mark": "read", "clear": "read",
              "app": "change", "url": "change", "site": "change", "google": "change", "youtube": "change", "write": "change", "close": "change", "min": "change",
              "max": "change", "restore": "change", "media": "change", "key": "change", "set": "change", "select": "change", "click": "change", "tap": "change",
              "erase": "change", "notes": "change", "event": "change", "save_entry": "send", "work": "change", "step": "change"}
MONEY = r"\b(pay|payment|buy|buy now|place (?:your )?order|order now|purchase|proceed to pay|donate|transfer|send money|subscribe and pay|rent|complete purchase|make payment|bhu[gk]a?ta+n\w*|kh?ar[ie]+d\w*|(?:order|ordar) (?:kar|karo|kare|karen|karein|karien)|abhi (?:order|ordar))\b"
GONE = r"\b(delete[ds]?|permanent\w*|remove[ds]?|erase[ds]?|discard|empty|uninstall|format|hata\w*|mita\w*|reset)\b"
OUT = r"\b(send|submit|post|publish|share|tweet|reply|forward|invite|apply|register|follow|unfollow|connect|like|repost|confirm|book|reserve|bhej\w*|pushti\w*|sabmit\w*|jama kar\w*|aavedan\w*|avedan\w*)\b"


def clean(text): return " ".join(re.sub(r"[^a-z0-9]+", " ", romanize(text or "").lower()).split())


def commas(text): return " ".join(re.sub(r"[^a-z0-9,]+", " ", romanize(text or "").lower()).replace(",", " , ").split())


def level(do, what=""):
    """The risk of a step of a command: read, change, send, money or delete."""
    if do == "file":
        act = getattr(what, "act", "") or ""
        return "delete" if act == "delete" else "read" if act in ("find", "open", "select", "sort") else "change"
    return STEP_LEVEL.get(do, "change")


def button_level(name):
    """The risk of pressing a control with this name."""
    t = clean(name)
    if re.search(MONEY, t) and not re.fullmatch(r"(?:proceed to (?:checkout|buy)|checkout|check out|go to checkout)(?: \d+ items?)?", t): return "money"
    if re.search(GONE, t): return "delete"
    if re.match(r"(?:book|start|write|create|share|send|post|compose|new) (?:a|an|new|your)\b", t) or re.search(r"\b(?:options|settings|menu)\b", t): return "change"          # it only opens a form or a menu
    if re.search(OUT, t): return "send"
    return "change"


def policy(lvl): return POLICY[lvl]


def order(steps):
    """Reads and safe steps first, steps that need a yes last. The order of everything else is kept.
    Nothing moves when text is written, because writing depends on the window opened before it."""
    if any(s[0] == "write" for s in steps): return list(steps)
    late = [s for s in steps if policy(level(s[0], s[1])) != "silent"]
    return [s for s in steps if s not in late] + late


# ---------------------------------------------------------------- intent
INTENTS = (("buy", r"\b(cart|checkout|kharid\w*|order karo|buy)\b"), ("post", r"\b(post|tweet|caption)\b.*\b(likh\w*|kar\w*|edit|share|publish)\b"),
           ("send", r"\b(send|bhej\w*|reply|forward|mail karo|email karo)\b"), ("delete", GONE), ("fill", r"\b(bhar\w*|fill|likh\w* (?:do|de)? ?(?:me|mein))\b"),
           ("move", r"\b(move|shift|le jao|copy|paste)\b"), ("find", r"\b(search|dhoondh?\w*|dhundh?\w*|find|khoj\w*|kahan|where)\b"),
           ("open", r"\b(open|khol\w*|start|chalu|launch|dikhao|pe jao|par jao)\b"), ("close", r"\b(close|band kar\w*|bandh|exit|quit)\b"),
           ("switch", r"\b(on|off|enable|disable)\b"), ("create", r"\b(daal\w*|add|bana\w*|create|new|naya|nayi|set|laga\w*)\b"), ("play", r"\b(play|chala\w*|bajao|pause|resume)\b"))


def entities(raw):
    """The parts of a command: apps and sites by name, numbers, amounts, a time or a day, a person, a file."""
    t = clean(raw); out = {}
    names = [w.strip() for w in re.split(r"\s*(?:,|\baur\b|\band\b|\bphir\b|\bthen\b)\s*", commas(raw)) if w.strip(" ,")]
    found = [target(re.sub(r"^(?:open|kholo|khol do|start|launch|please)\s+|\s+(?:kholo|khol do|open karo|open|start karo|chalu karo|karo|kar do)$", "", n)) for n in names]
    if any(found): out["targets"] = [f for f in found if f]
    m = re.findall(r"(?:rs\.?|inr|\u20b9)\s*(\d[\d,]*)|(\d[\d,]*)\s*(?:rs|rupees|rupaye)\b", t)
    if m: out["amounts"] = [a or b for a, b in m]
    n = re.findall(r"\b\d+\b", t)
    if n: out["numbers"] = n
    try:
        import cal
        when = cal.time_of(" " + t + " ")
        if when: out["time"] = f"{when[0]:02d}:{when[1]:02d}"
        day = cal.day_of(" " + t + " ", __import__("datetime").datetime.now())
        if day: out["day"] = day.strftime("%Y-%m-%d")
    except Exception: pass
    try:
        import auto
        who = auto.target_of(raw)
        if who: out["person"] = who
        file_ = auto.wanted_file(raw)
        if file_: out["file"] = file_
    except Exception: pass
    return out


def intent(raw, steps=()):
    """(name, parts): what the user wants and its parts. Steps already understood decide first, the words next."""
    t = clean(raw); kinds = {s[0] for s in steps}
    if kinds and kinds <= {"app", "url", "site"}: name = "open"
    elif kinds & {"work"}: name = next((n for n, p in INTENTS if re.search(p, t)), "work")
    else: name = next((n for n, p in INTENTS if re.search(p, t)), "other")
    return name, entities(raw)


# ---------------------------------------------------------------- apps and sites by name
SITE_NAMES = {"gmail": "mail.google.com", "google mail": "mail.google.com", "youtube": "youtube.com", "yt": "youtube.com", "google": "google.com",
              "github": "github.com", "instagram": "instagram.com", "insta": "instagram.com", "facebook": "facebook.com", "linkedin": "linkedin.com",
              "chatgpt": "chatgpt.com", "google calendar": "calendar.google.com", "calendar": "calendar.google.com", "google drive": "drive.google.com",
              "drive": "drive.google.com", "google docs": "docs.google.com", "google sheets": "sheets.google.com", "google maps": "maps.google.com", "maps": "maps.google.com",
              "twitter": "x.com", "reddit": "reddit.com", "netflix": "netflix.com", "amazon": "amazon.in", "flipkart": "flipkart.com", "wikipedia": "wikipedia.org",
              "outlook": "outlook.live.com", "whatsapp web": "web.whatsapp.com", "spotify web": "open.spotify.com", "naukri": "naukri.com"}
TITLE_WORDS = {"mail.google.com": ("gmail", "inbox"), "calendar.google.com": ("calendar",), "youtube.com": ("youtube",), "x.com": ("x", "twitter"), "drive.google.com": ("drive",),
               "docs.google.com": ("docs",), "sheets.google.com": ("sheets",), "maps.google.com": ("maps",), "outlook.live.com": ("outlook", "mail"), "web.whatsapp.com": ("whatsapp",)}


def target(name):
    """("app", Name) or ("site", address) for a plain name, or None."""
    import commands
    name = " ".join(name.split())
    if not name: return None
    if name in SITE_NAMES: return ("site", SITE_NAMES[name])                    # same as "youtube kholo" alone: the website
    app = commands.known_app(name)
    return ("app", app) if app else None


def open_list(raw):
    """"Open Gmail, YouTube and Google Calendar" or "gmail, youtube aur calendar kholo": steps for each name, or None.
    Every part must be a known app or site, otherwise the usual way reads it."""
    t = commas(raw)
    m = re.fullmatch(r"(?:(?:please|bhai|bro|zara|arvox) )*(?:open|kholo|khol do|start|launch)(?: (?:the|my))? (?P<x>.+?)", t) or \
        re.fullmatch(r"(?:(?:please|bhai|bro|zara|arvox) )*(?P<x>.+?) (?:kholo|khol do|open karo|open kar do|open|start karo|chalu karo|launch karo)(?: (?:please|na|bhai))*", t)
    if not m: return None
    parts = [p.strip() for p in re.split(r"\s*,\s*(?:(?:aur|and|or|phir|then)\s+)?|\s+(?:aur|and|or|phir|then|tatha)\s+", re.sub(r"\b(?:ko|bhi|teeno|dono|sab)\b", " ", m.group("x"))) if p.strip()]
    if not parts or len(parts) > 6: return None
    found = []
    for p in parts:
        one = target(p)
        if not one and len(p.split()) > 1:                                  # "gmail youtube": names said one after another
            singles = [target(w) for w in p.split()]
            if all(singles): found += singles; continue
        found.append(one)
    if not all(found) or len(found) < 2: return None
    return found


def title_words(kind, what):
    if kind == "app": return tuple(clean(what).split()[:1])
    site = re.sub(r"^https?://|^www\.", "", what).split("/")[0]
    return TITLE_WORDS.get(site, (site.split(".")[0],))


def browser_tabs():
    """The names of the tabs in every browser window."""
    import look, screen
    names = []
    try:
        with look.Eyes() as eyes:
            for w in screen.windows():
                if screen.program_of(w) in screen.BROWSERS:
                    names += [t.name for t in eyes.things(w) if t.kind == "tab" and t.name]
    except Exception: pass
    return names


def opened(expect, stopped=lambda: False, wait=8.0):
    """Waits until every app and site in expect [(kind, what)] can be seen as a window or a browser tab. Returns the ones not seen."""
    import screen
    end = time.time() + wait
    while True:
        seen = [clean(screen.title(w)) for w in screen.windows()] + [clean(screen.program_of(w)) for w in screen.windows()]
        seen += [clean(n) for n in browser_tabs()]
        missing = [(k, w) for k, w in expect if not any(any(re.search(rf"\b{re.escape(x)}\b", s) for x in title_words(k, w)) for s in seen)]
        if not missing or time.time() >= end or stopped(): return missing
        time.sleep(.4)


# ---------------------------------------------------------------- the plan of the AI
def vet(steps, raw):
    """Drops steps of a plan from the AI that open an app or a site the user never named. The engine runs only what was asked."""
    import auto
    said = clean(raw); out = []
    for s in steps:
        do, what = s[0], s[1]
        if do in ("app", "site"):
            names = [k for k, v in SITE_NAMES.items() if v == re.sub(r"^https?://|^www\.", "", str(what)).split("/")[0]] + [str(what)]
            if not any(auto.spoken(n, said) for n in names) and not re.search(r"\b(it|this|wahi|wohi|ye|yeh|usko|isko)\b", said): continue
        out.append(s)
    return out


# ---------------------------------------------------------------- how fast it is
FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox")


def note(kind, **numbers):
    """Keeps the numbers of the last 200 tasks on this PC: time, steps, screen readings and AI calls. Never words."""
    path = os.path.join(FOLDER, "engine.json")
    try:
        try:
            with open(path, encoding="utf-8") as f: rows = json.load(f)
        except (OSError, ValueError): rows = []
        rows = rows[-199:] + [{"kind": kind, "at": round(time.time()), **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in numbers.items()}}]
        os.makedirs(FOLDER, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f: json.dump(rows, f)
    except (OSError, TypeError): pass


def summary():
    """Averages per kind of task, from the kept numbers."""
    try:
        with open(os.path.join(FOLDER, "engine.json"), encoding="utf-8") as f: rows = json.load(f)
    except (OSError, ValueError): return {}
    out = {}
    for r in rows:
        k = out.setdefault(r["kind"], {"tasks": 0})
        k["tasks"] += 1
        for f in ("seconds", "steps", "reads", "ai"):
            if isinstance(r.get(f), (int, float)): k[f] = k.get(f, 0) + r[f]
    for k in out.values():
        for f in ("seconds", "steps", "reads", "ai"):
            if f in k: k[f] = round(k[f] / k["tasks"], 2)
    return out
