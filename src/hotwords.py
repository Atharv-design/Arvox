# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Understanding speech better (Phase 2 of the final plan): names as spelling hints, and misheard names only suggested.

prompt() builds the speech-to-text hint (the Whisper prompt, at most 300 characters) in a fixed order: the person's own custom
words, the words Arvox learned they say, the app in front, then the names of what is on the screen now (the window's title and the
buttons, links and tabs already read while the person spoke), then the people they write to most. Junk is dropped: one letter,
numbers, long text, anything from a password field, and anything that looks like an address, an OTP or a card number.
It never walks the screen itself: it only reuses what look.live already read at wake time, so it costs well under a millisecond.

suggest() looks at the words of an order for names that are close to, but not the same as, a known name. One close name becomes a
question ("Did you mean Riya Sharma?"); two or more become "Which one?"; the text itself is never changed.

Setting "smart_names" (default on). Off: the hint is exactly the old one and nothing is suggested."""
import difflib
import re
import threading
import time

ON = True                   # the "smart_names" setting, copied here by the app each time a hint is made
BUDGET = 300                # Whisper reads at most this much of the prompt
MOST_SCREEN, MOST_PEOPLE = 40, 30
LONGEST = 40                # a "name" longer than this is a sentence or a message, not a name
SNAP_AGE = 15               # seconds a screen reading may be old and still be used (same window only)

# Words on almost every screen. Speech to text spells them right already, so they only waste the budget.
COMMON = set("""ok cancel close minimize maximize restore back forward next previous more menu search home settings help save open new
edit view file tools window yes no done submit send reply share like dislike play pause mute unmute stop refresh reload print copy paste
cut undo redo delete remove add sign log in out login logout signin signup up down left right top bottom page tab tabs bookmarks
bookmark extensions profile account notifications options filter sort apply clear reset select all none chrome edge firefox google
microsoft windows new tab address bar""".split())

# A few words that never are a name, so they are never "close to" one.
NEVER = set("""kya kyu kyun hai hain ho ha haan han nahi nahin na ko ka ki ke se me mein par pe aur ya bhi to toh jo wo woh ye yeh
ek do teen bol bolo bhej bhejo bhejna message msg mail email call karo kar kardo de do dena likho likh whatsapp please ji bhai
abhi kal aaj raha rahi rahe hoon hu hun main mai mera meri tera teri uska uski usko isko unko the and a an to of for is are was
send write tell say text""".split())

SECRET_WORDS = re.compile(r"\b(password|passcode|passwd|pin|otp|cvv|cvc|one[- ]time|verification code|security code)\b", re.I)


# ---------------------------------------------------------------- what may go in the hint
def _digits_run(s):
    return max((len(m) for m in re.findall(r"\d+", s)), default=0)


def is_junk(name):
    """True for text that must never be a hint: too short, only numbers, too long, a secret, an address, an OTP or a card number."""
    if not name: return True
    s = " ".join(str(name).split())
    if len(s) < 2 or len(s) > LONGEST: return True
    if not re.search(r"[^\W\d_]", s): return True                        # numbers and signs only
    if len(re.sub(r"\D", "", s)) >= 12 or _digits_run(s) >= 4: return True  # a card number, an account number, an OTP or a phone
    if "@" in s or re.search(r"https?:|www\.|\.(com|in|org|net|io)\b", s, re.I): return True     # an address
    if SECRET_WORDS.search(s): return True
    if re.search(r"\d{1,2}:\d{2}", s): return True                          # a time ("10:30 am"), never a name
    if len(s.split()) > 5: return True                                      # a sentence (a message, a mail's text), not a name
    return False


def tidy(name):
    """The name as it goes into the hint: Hindi script in Roman letters, spaces and stray signs tidied."""
    s = " ".join(str(name or "").split()).strip(" -|:;,.\u2022\u00b7")
    if re.search(r"[\u0900-\u097F\u0600-\u06FF]", s):
        try:
            from roman import romanize
            s = " ".join(romanize(s).split())
        except Exception: return ""
    return s.replace(",", " ")                                              # a comma would split it into two hints


def title_parts(title):
    """'Riya Sharma - WhatsApp' -> ['Riya Sharma', 'WhatsApp']; the parts of a window's title that can be names."""
    return [p for p in re.split(r"\s+[-|\u2013\u2014]\s+|\s*\u00b7\s*", title or "") if p.strip()]


def from_things(things):
    """Names of what can be pressed or read on the screen. Never anything from a password field or a text box's content."""
    out = []
    for t in things or ():
        try:
            if getattr(t, "secret", False) or getattr(t, "kind", "") in ("text box", "document", "text", "list", "row", "status", "progress", "tip"): continue
            if getattr(t, "off", False): continue
            name = getattr(t, "name", "") or ""
            if getattr(t, "kind", "") in ("item", "list item", "tree item") and len(name.split()) > 3: continue     # a message or a mail line, not a name
            out.append(name)
        except Exception: continue
    return out


def clean(names, most):
    """Junk out, duplicates out (any case), at most this many, order kept."""
    seen, out = set(), []
    for n in names:
        s = tidy(n)
        k = s.lower()
        if not k or k in seen or k in COMMON or is_junk(s): continue
        seen.add(k); out.append(s)
        if len(out) >= most: break
    return out


def fit(parts, budget):
    """Joins hints with ", " in priority order, never past the budget. A hint that does not fit is left out whole."""
    out, size = [], 0
    for p in parts:
        add = len(p) + (2 if out else 0)
        if size + add > budget:
            if budget - size < 4: break
            continue
        out.append(p); size += add
    return ", ".join(out)


def prompt(custom="", learned="", app="", screen=None, people=None, budget=BUDGET, on=None):
    """The speech-to-text hint. custom (the person's own words) always comes first. Off: exactly the old hint."""
    on = ON if on is None else on
    if not on: return ", ".join(x for x in (custom, learned, app) if x)[:300]
    head = ", ".join(x for x in (custom, learned) if x)[:budget]           # the person's own words are never cut by names
    seen = {w.strip().lower() for w in re.split(r"[,;\n]", head) if w.strip()}
    app = tidy(app) if app and not is_junk(app) and app.lower() not in seen else ""        # the app in front, as before
    seen |= {app.lower()} if app else set()
    rest = ([app] if app else []) + [x for x in clean(list(screen or ()), MOST_SCREEN) if x.lower() not in seen]
    seen |= {x.lower() for x in rest}
    rest += [x for x in clean(list(people or ()), MOST_PEOPLE) if x.lower() not in seen]
    if not head: return fit(rest, budget)
    tail = fit(rest, budget - len(head) - 2)
    return head + (", " + tail if tail else "")


# ---------------------------------------------------------------- what is on the screen now (already read, never read here)
def screen_names():
    """The window's title parts and the controls look.live read while the person spoke, if they are of this window and recent."""
    try:
        import look, screen
        window = screen.front() if screen.WIN else 0
        title = screen.title(window) if window else ""
        live = look.live
        things = live.things if live.key and live.key[0] == window and live.key[1] == title and time.time() - live.at < SNAP_AGE else []
        return title_parts(title) + from_things(things)
    except Exception: return []


# ---------------------------------------------------------------- the people the person writes to (sealed book, read off the critical path)
_people = {"at": 0.0, "names": [], "busy": False, "rows": {}}
_lock = threading.Lock()


def _read_people():
    try:
        import contacts
        book = contacts.load()
        rows, now, old = {}, time.time(), getattr(contacts, "OLD", 365 * 86400)
        for k, items in book.items():
            for r in items:
                name = r.get("name") or k
                row = rows.setdefault(name, {"used": 0, "email": False, "phone": False})
                fresh = now - (r.get("used", 0) or 0) < old                        # contacts.find skips old entries, so a suggestion must too
                row["used"] = max(row["used"], r.get("used", 0) or 0); row["email"] |= bool(r.get("email")) and fresh; row["phone"] |= bool(r.get("phone")) and fresh
        names = [n for n, _ in sorted(rows.items(), key=lambda x: -x[1]["used"])]
        with _lock: _people.update(names=names, rows=rows, at=time.time())
    except Exception:
        with _lock: _people["at"] = time.time()                                    # a book that cannot be read is not read again on every hint
    finally:
        with _lock: _people["busy"] = False


def people(wait=False, kind=None):
    """Contact names, most recently used first. Read in the background at most once a minute, so a hint never waits for it."""
    if wait: _read_people()                                                       # asked now (a name to check): read now, even while a background read runs
    else:
        with _lock:
            stale = time.time() - _people["at"] > 60 and not _people["busy"]
            if stale: _people["busy"] = True
        if stale: threading.Thread(target=_read_people, daemon=True).start()
    with _lock:
        if kind: return [n for n in _people["names"] if _people["rows"].get(n, {}).get(kind)]
        return list(_people["names"])


def forget():
    with _lock: _people.update(at=0.0, names=[], rows={})


# ---------------------------------------------------------------- misheard names: suggested, never replaced
def sound(word):
    """A rough Hinglish sound key: 'Riyaa', 'Ria', 'रिया' all become 'ria'."""
    w = word.lower()
    if re.search(r"[\u0900-\u097F]", w):
        try:
            from roman import romanize
            w = romanize(w).lower()
        except Exception: pass
    w = re.sub(r"[^a-z]", "", w)
    for a, b in (("ph", "f"), ("sh", "s"), ("kh", "k"), ("gh", "g"), ("ch", "c"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("jh", "j"),
                 ("ck", "k"), ("q", "k"), ("w", "v"), ("z", "j"), ("ee", "i"), ("oo", "u"), ("y", "i"), ("e", "i"), ("aa", "a")):
        w = w.replace(a, b)
    w = re.sub(r"c(?=[aou]|$)", "k", w)
    if len(w) > 3 or re.search(r"[aeiou][ah]+$", w): w = re.sub(r"[ah]+$", "", w)          # Riya / Riyaa / Riyah / Ria
    return re.sub(r"(.)\1+", r"\1", w)


def _norm(s):
    s = s.lower()
    if re.search(r"[\u0900-\u097F]", s):
        try:
            from roman import romanize
            s = romanize(s).lower()
        except Exception: pass
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s).split())


def likeness(a, b):
    """0..1: how alike two words or names sound. Equal sound keys count as 0.95."""
    a, b = _norm(a), _norm(b)
    if not a or not b: return 0.0
    if a == b: return 1.0
    sa, sb = " ".join(sound(x) for x in a.split()), " ".join(sound(x) for x in b.split())
    if sa and sa == sb: return 0.95
    return max(difflib.SequenceMatcher(None, a, b).ratio(), difflib.SequenceMatcher(None, sa, sb).ratio() * .97)


STRONG = .8


def _spans(words):
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            yield i, i + n, " ".join(words[i:i + n])


def suggest(text, known):
    """Names in text that are close to a known name. Returns a list of dicts, one per heard name, each:
    {"heard": words as said, "status": "exact" | "confirm" | "ask", "names": [known names], "question": str, "text": text unchanged}.
    exact: the name was said as known (no question). confirm: one close name ("Did you mean ...?"). ask: two or more fit."""
    if not ON or not text or not known: return []
    known = [k for k in dict.fromkeys(str(k).strip() for k in known) if k and _norm(k)]
    words = _norm(text).split()
    taken, out = set(), []
    keyed = [(k, _norm(k), _norm(k).split()) for k in known]
    for i, j, said in _spans(words):
        if any(x in taken for x in range(i, j)): continue
        if j - i == 1 and (said in NEVER or len(said) < 3 or said.isdigit()): continue
        if j - i > 1 and any(w in NEVER for w in words[i:j]): continue
        full = [k for k, nk, parts in keyed if nk == said]
        part = [k for k, nk, parts in keyed if j - i == 1 and said in parts and not full]
        if full or part:
            hits = full or part
            status = "exact" if len(hits) == 1 else "ask"
            out.append(_row(text, said, status, hits)); taken.update(range(i, j)); continue
        scored = []
        for k, nk, parts in keyed:
            if j - i == 1:
                options = [(likeness(said, nk), nk)] + [(likeness(said, p), p) for p in parts if len(p) >= 3]
                best = max(x for x, _ in options)
                ok = any(_first_ok(said, w, parts) for x, w in options if x >= STRONG)      # the first sound of the part that matched
            elif len(parts) == j - i: best = likeness(said, nk); ok = _first_ok(said, nk, parts)
            else: continue
            if best >= STRONG and ok: scored.append((best, k))
        if not scored: continue
        scored.sort(key=lambda x: -x[0])
        names = [k for _, k in scored]
        out.append(_row(text, said, "confirm" if len(names) == 1 else "ask", names[:3])); taken.update(range(i, j))
    return out


def _first_ok(said, whole, parts):
    """The first sound must be alike (so 'kya' is never 'Riya'), allowing the letters speech to text mixes up."""
    alike = [set("kcq"), set("vw"), set("jz"), set("sz"), set("ie"), set("ou"), set("ae")]
    first = sound(said)[:1]
    keys = [sound(whole)[:1]] if whole else [sound(p)[:1] for p in parts]
    return any(first == f or any(first in g and f in g for g in alike) for f in keys if f)


def _row(text, said, status, names):
    if status == "exact": q = ""
    elif status == "confirm": q = f"Did you mean {names[0]}?"
    else: q = "Which one did you mean?\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(names, 1))
    return {"heard": said, "status": status, "names": list(names), "question": q, "text": text}


def question(found):
    """The first suggestion that needs the person (confirm or ask), or None. Exact names need nobody."""
    return next((r for r in found if r["status"] != "exact"), None)


def resolve(who, known):
    """For a person an order is meant for: None when the name is known as said (or nothing is close), else the suggestion
    (status confirm or ask). The words are never changed here."""
    if not ON or not who or not known: return None
    nw = _norm(who)
    if any(_norm(k) == nw for k in known): return None
    found = suggest(who, known)
    if any(r["status"] == "exact" and r["heard"] == nw for r in found): return None
    return question(found)                                              # None: nothing close, so the old way (search by the name said)
