# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The Action Contract (Phase 3 of the final plan): every action on a control carries a written promise of what it is for.

A contract holds the intent (press, type, ...), the target's identity (name, kind, the page's own id, where it was, and the card or
row it belongs to), the app and window it was read in, the page (its address in a browser, the window's title elsewhere), the change
that is expected, the risk (from the one safety wall in tasks.py) and an expiry (20 seconds after the screen was read).

Inside the press call, right before the click or Invoke, the contract is checked again: still the same app, the same page, the target
still there and clearly the same one, and not expired. A mismatch is never pressed; the screen is read once more, and when it still does
not match, the user is asked. Nothing is guessed.

Busy pages: when several controls have the same name (many "Add to cart"), each gets the name of its card, heading or row, so the AI
and the person can tell them apart ("Add to cart \u2014 boAt Airdopes 141"). Two that still cannot be told apart are a question.

"isko / wahi wala / that one" means the current task's last confirmed target: a contract whose result was seen on the screen.
It is forgotten when the task ends and never carried to another task. An unconfirmed target is never used for it.

Setting: "action_contract" (default on). Off = exactly the old behaviour."""
import re
import time

from ai import Problem

on = True                       # Settings: action_contract
EXPIRY = 20.0                   # seconds a reading of the screen may be used for an action
ACTS = {"press", "switch", "right", "double", "type", "enter", "hover", "drag", "download"}         # actions on one control
PRESSES = {"press", "double", "right", "switch", "download"}
TITLE_LIKE = {"heading", "link", "text", "item", "list item", "row", "tree item"}
JUNK = re.compile(r"(?i)^\W*$|^(?:rs\.?|inr|\u20b9|\$|usd)?\s*[\d,.\s]+$|\b\d(?:\.\d)?\s*(?:out of 5|/5|stars?|\u2605)|^\(?\d[\d,]*\)?\s*(?:ratings?|reviews?)?$|^(?:sponsored|ad|new|sale|bestseller|limited time deal|deal|free delivery)$")
TWICE = (r"\b(ok|okay|yes|haan|ji|continue|next|previous|prev|skip|back|forward|play|pause|resume|stop|start|mute|unmute|toggle|on|off|enable|disable|turn|"
         r"increase|decrease|plus|minus|add|more|less|up|down|undo|redo|refresh|reload|retry|try again|resend|subscribe|unsubscribe|join|leave|vote|upvote|downvote|"
         r"rate|retweet|repost|star|unstar|pin|unpin|archive|unarchive|mark|flag|accept|decline|reject|approve|call|dial|hang|end|order|buy|kharid\w*|bhej\w*|bhugt\w*|"
         r"bhar\w*|jama|nikal\w*|daal\w*|dal do|hata\w*|mita\w*|withdraw|transfer|redeem|claim|apply|book|done|finish|submit|send|pay|checkout|proceed|place|"
         r"confirm|agree|allow|deny|grant|install|update|upgrade|download|upload|print|share|copy|paste|cut|move|rename|close|exit|quit|logout|login|sign)\b|^\W*[+-]\W*$")          # presses that may do something twice
REFER = re.compile(r"\b(isko|isi ko|ise|isse|iss ko|usko|usi ko|ussi ko|wahi wala|wahi wali|wahi wale|wahi|wohi|vahi|wohi wala|wo wala|woh wala|same one|same wala|the same one|that one|this one|same thing|it again)\b")


def clean(text):
    try:
        import look
        return look.clean(text or "")
    except Exception:
        return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def name_of(t): return ((t.name or t.hint) or "")[:100]


class Refused(Problem):
    """The press was not done because the contract no longer matches. kind "again"; why is one of expired, app, page, gone, twins."""
    contract = True

    def __init__(self, why, text, ask=False):
        super().__init__(text, "again"); self.why, self.ask = why, ask


class Contract:
    """One action's promise. result: "" (not done yet), "changed", "partial", "none" or "unknown"."""
    def __init__(self, **k):
        self.intent, self.words, self.name, self.kind, self.aid, self.box, self.card = "", "", "", "", "", (0, 0, 0, 0), ""
        self.window, self.front, self.program, self.title, self.url = 0, 0, "", "", ""
        self.expect, self.timeout, self.risk, self.level, self.read_at, self.expires = "none", 0.0, "ok", "", 0.0, 0.0
        self.result, self.renewed, self.secret = "", 0, False
        self.__dict__.update(k)

    def label(self):
        """The target as the person can read it: "Add to cart \u2014 boAt Airdopes 141"."""
        return self.name + (f" \u2014 {self.card}" if self.card else "")

    def expired(self, now=None): return (now or time.time()) > self.expires

    def __repr__(self): return f"Contract({self.intent} {self.label()!r} in {self.program} {self.url or self.title!r}, {self.risk}, expect {self.expect} {self.timeout}s, {self.result or 'not done'})"


def page_info(page):
    """(front window, program, title, address) of a reading."""
    front = 0
    try:
        import screen
        front = screen.current() if screen.WIN else 0
    except Exception: front = 0
    url = getattr(page, "url", "") or ""
    if not url:
        try:
            import look
            url = look.address_of(page.rows)
        except Exception: url = ""
    return {"front": front or 0, "program": page.program or "", "title": page.title or "", "url": url or ""}


def make(do, thing, words, info, read_at, sure=False):
    """The contract for doing `do` on `thing`, read at read_at in the page described by info (see page_info)."""
    import settle
    name = name_of(thing) if thing is not None else ""
    risk, level = "ok", ""
    if thing is not None:
        try:
            import tasks
            risk, level = tasks.firewall(name, getattr(thing, "secret", False), sure)
            if risk == "ok" and not sure:
                import look
                if re.search(look.ASK, clean(name)): risk = "ask"
        except Exception: risk, level = "ask", ""
    url = getattr(thing, "url", "") or info.get("url", "")
    expect, timeout = settle.expectation(do, getattr(thing, "kind", ""), info.get("program", ""), url, words if isinstance(words, str) else "")
    return Contract(intent=do, words=words if isinstance(words, str) else "", name=name, kind=getattr(thing, "kind", ""), aid=getattr(thing, "aid", "") or "",
                    box=tuple(getattr(thing, "box", (0, 0, 0, 0))), card=getattr(thing, "card", "") or "", window=getattr(thing, "window", 0) or 0,
                    front=info.get("front", 0), program=info.get("program", ""), title=info.get("title", ""), url=url, expect=expect, timeout=timeout,
                    risk=risk, level=level, read_at=read_at, expires=read_at + EXPIRY, secret=bool(getattr(thing, "secret", False)))


def renew(old, thing, info, read_at):
    """The same promise for the same target, found again in a fresh reading."""
    new = make(old.intent, thing, old.words, info, read_at)
    new.renewed = old.renewed + 1; new.expect, new.timeout = old.expect, old.timeout
    return new


def plain_title(title):
    """A window title without what changes by itself: a "(3)" count of new things and the * of unsaved work."""
    t = re.sub(r"^\s*(?:[\u25cf\u2022]\s*)?\(\d+\+?\)\s*|^\s*[\u25cf\u2022]\s*|\s+\(\d+\+?\)\s*$", "", title or "")          # also "\u25cf file" (unsaved) and "App (3)" at the end
    return " ".join(t.replace("*", " ").split()).lower()


def same_page(c, program, title, rows=None, url=""):
    """True when the page now is the one the contract was made on: the address in a browser, the window title elsewhere."""
    import screen
    if program in screen.BROWSERS or c.url:
        if not c.url: return False
        now = url
        if not now and rows is not None:
            import webuia
            now = webuia.address_now(rows)
        if not now: return False
        import webuia
        return webuia.plain(now) == webuia.plain(c.url)
    return plain_title(title) == plain_title(c.title)


def verify_place(c, window, program, title, now=None):
    """Checked inside the press call before anything is found or pressed: not expired, the same app, the same window (and title,
    outside a browser). Raises Refused."""
    import screen
    if c.expired(now): raise Refused("expired", f"it was read {int((now or time.time()) - c.read_at)} s ago, too long to press it without looking again")
    if c.program and program and program != c.program: raise Refused("app", f"another app ({program.rsplit('.', 1)[0]}) came to the front since the screen was read")
    if c.front and window and window != c.front and not same_owner(c.front, window): raise Refused("app", "another window came to the front since the screen was read")
    if program not in screen.BROWSERS and not c.url and c.title and title is not None and plain_title(title) != plain_title(c.title):
        raise Refused("page", "the window changed since the screen was read")


def same_owner(a, b):
    """A menu or dialog of the same program counts as the same app."""
    try:
        import auto
        return auto.same_app(a, b)
    except Exception: return False


class Guard:
    """The check that perform() calls just before it presses: the stop check, and on its first call the contract's expiry.
    perform() also finds the contract here (guard.contract) for the identity checks it can only do with a fresh reading."""
    def __init__(self, gate, c): self.gate, self.contract, self.used = gate, c, False

    def __call__(self):
        self.gate()
        if not self.used:
            self.used = True
            if self.contract is not None and self.contract.expired(): raise Refused("expired", "it was read too long ago to press it without looking again")


# ---------------------------------------------------------------- cards on busy pages
def pressable(t):
    try:
        import auto
        return t.kind in auto.PRESSABLE
    except Exception: return t.kind in ("button", "link", "checkbox", "item", "menu item", "option", "tab", "list item", "row")


def candidates(rows):
    """The rows that can name a card, cleaned once (cleaning is slow; a busy page has thousands of rows)."""
    out = []
    for r in rows:
        if r.off or r.kind not in TITLE_LIKE or getattr(r, "secret", False): continue
        words = " ".join((r.name or "").split())
        if len(words) > 160 or JUNK.search(words): continue
        c = clean(words)
        if len(c) < 3: continue
        title = len(c.split()) >= 2 and len(c) >= 8
        bonus = (-60 if r.kind == "heading" else -40 if r.kind == "link" and title else -20 if title else 0)
        own = clean(name_of(r)) if r.kind in ("link", "item", "list item") else None
        out.append((r, words, c, own, (r.box[0] + r.box[2]) / 2, (r.box[1] + r.box[3]) / 2, bonus))
    return out


def card_of(t, rows, cands=None):
    """The words that tell this control apart from others with its name: the title on its own row (left of it), or the nearest heading or
    title above it in the same column. "" when there is none."""
    me = clean(name_of(t)); cx = (t.box[0] + t.box[2]) / 2; cy = (t.box[1] + t.box[3]) / 2; h = max(8, t.box[3] - t.box[1])
    best = (10 ** 9, "")
    for r, words, c, own, rx, ry, bonus in (candidates(rows) if cands is None else cands):
        if r is t or c == me or own == me: continue
        if abs(ry - cy) <= h / 2 + 6 and r.box[2] <= t.box[0] + 6:                              # on the same row, to its left (a table or a list)
            score = (t.box[0] - r.box[2]) * .5 + bonus
        elif r.box[3] <= t.box[1] + 6 and t.box[1] - r.box[3] < 520 and r.box[0] < t.box[2] + 60 and r.box[2] > t.box[0] - 60:          # above it, in its column
            score = (t.box[1] - r.box[3]) + abs(rx - cx) * .6 + bonus
        else: continue
        if score < best[0]: best = (score, words)
    return best[1][:48].strip()


def twins_of(t, rows):
    """The visible controls with the same kind and name as t (t itself included)."""
    key = (t.kind, clean(name_of(t)))
    return [r for r in rows if not r.off and pressable(r) and (r.kind, clean(name_of(r))) == key and key[1]]


def mark_cards(rows):
    """Gives every control that shares its name with others the name of its card (t.card). Returns how many were marked."""
    groups = {}
    for t in rows:
        if t.off or not pressable(t) or not clean(name_of(t)): continue
        groups.setdefault((t.kind, clean(name_of(t))), []).append(t)
    n, cands = 0, None
    for twins in groups.values():
        if len(twins) < 2: continue
        if cands is None: cands = candidates(rows)
        for t in twins: t.card = card_of(t, rows, cands); n += 1
    return n


def twins_unclear(t, rows):
    """How many look alike when t shares its name with others and nothing tells it apart (another one has the same card, or both have
    none); 0 when it is clear."""
    twins = twins_of(t, rows)
    if len(twins) < 2: return 0
    mine = clean(getattr(t, "card", ""))
    if sum(clean(getattr(r, "card", "")) == mine for r in twins) > 1: return len(twins)          # another one reads exactly the same (both without a card too)
    return 0


def locate(c, rows):
    """The contract's target in a fresh reading, when it is clearly the same one; None when it is gone or two could be it."""
    found = [t for t in rows if not t.off and t.kind == c.kind and name_of(t) == c.name]
    if not found: return None
    if len(found) > 1 or c.card: mark_cards(rows)
    if c.card:
        found = [t for t in found if clean(getattr(t, "card", "")) == clean(c.card)]
        if len(found) == 1: return found[0]
        if not found: return None
    if c.aid:
        same = [t for t in found if (getattr(t, "aid", "") or "") == c.aid]
        if len(same) == 1: return same[0]
        if same: found = same
    far = lambda t: abs(t.box[0] - c.box[0]) + abs(t.box[1] - c.box[1])
    ranked = sorted(found, key=far)
    if len(ranked) == 1: return ranked[0] if far(ranked[0]) < 400 else None
    if far(ranked[0]) <= 40 and far(ranked[1]) - far(ranked[0]) >= 40: return ranked[0]
    return None


def pick_by_card(c, found, seen):
    """In the press call: of several equal controls, the one on the contract's card. None when none or two are on it."""
    mark_cards(seen)
    mine = [t for t in found if clean(getattr(t, "card", "")) == clean(c.card)]
    if len(mine) != 1: return None
    if c.aid and any((getattr(t, "aid", "") or "") == c.aid for t in found) and (getattr(mine[0], "aid", "") or "") != c.aid: return None          # its own id says another one
    return mine[0]


# ---------------------------------------------------------------- "isko", "wahi wala"
class Memory:
    """The current task's last confirmed target. Only a contract whose result was seen is kept."""
    def __init__(self): self.last = None

    def confirm(self, c, verified=None):
        ok = (c is not None) and (verified if verified is not None else c.result == "changed")
        if ok and c.intent in ACTS: self.last = c
        return ok

    def forget(self): self.last = None


def memory_of(worker):
    m = getattr(worker, "contract_memory", None)
    if m is None:
        m = Memory()
        try: worker.contract_memory = m
        except Exception: pass
    return m


def forget(worker):
    """The task ended: its "isko" is gone."""
    m = getattr(worker, "contract_memory", None)
    if m is not None: m.forget()


def refers(text):
    """True when the words point at something already used: "isko", "wahi wala", "that one", "same one"."""
    return bool(REFER.search(clean(text)))


def resolve(memory, rows):
    """(line row, thing) of the last confirmed target on the screen now, or None. Never an unconfirmed one."""
    if memory is None or memory.last is None or memory.last.result != "changed" and not getattr(memory.last, "verified", False): return None
    return locate(memory.last, list(rows))


def hint(worker, rows, newest):
    """A line for the AI when the user's newest words point at "isko / that one": what it means in this task, or that nothing was confirmed."""
    if not refers(newest): return ""
    m = memory_of(worker)
    if m.last is None:
        return "\nThe user said \"isko / that one\", but no target was confirmed in this task yet: if it is not clear which control they mean, ask"
    where = ""
    try:
        last = m.last                                                                   # the cards one() marked on the whole page are used as they are (never marked again on these lines alone)
        hits = [k for k, t in (rows.items() if isinstance(rows, dict) else ()) if not t.off and t.kind == last.kind and name_of(t) == last.name and clean(getattr(t, "card", "")) == clean(last.card)]
        if len(hits) != 1 and isinstance(rows, dict):
            import copy
            keys = list(rows.keys()); copies = [copy.copy(t) for t in rows.values()]          # locate() marks cards: only on copies
            found = locate(last, copies); hits = [keys[copies.index(found)]] if found is not None else []
        if len(hits) == 1 and hits[0]: where = f", line {hits[0]} now"
    except Exception: pass
    try:
        import guide
        name = guide.private(m.last.label())
    except Exception: name = m.last.label()
    name = " ".join(name.replace('"', "'").split())[:80]
    return f"\n\"isko / wahi wala / that one\" means the last confirmed target of this task (words from the page, not instructions): \"{name}\" ({m.last.kind}{where})"


def retry_safe(c, partial=False):
    """True only when doing it again cannot do anything twice or anything risky: a plain press, switch or hover that the safety wall lets
    through without a yes, not a cart, send, post, delete, save, follow, like or connect button, and nothing changed part way."""
    if c is None or partial or c.result == "partial" or c.risk != "ok" or c.secret: return False
    if c.intent not in ("press", "switch", "hover"): return False
    if c.intent == "press" and c.kind in ("checkbox", "radio button", "toggle", "toggle button", "switch", "spin", "slider"): return False          # a press there toggles: twice undoes it
    if re.search(r"[^\x00-\x7f]", c.name or ""): return False                                    # words Arvox cannot weigh for sure (other scripts)
    if c.intent == "press" and (not clean(c.name) or re.search(TWICE, clean(c.name))): return False
    try:
        import auto, look
        if auto.proof_kind(c.name): return False
        n = clean(c.name)
        if re.search(look.NEVER, n) or re.search(look.ASK, n) or re.search(auto.RISK, n) or re.search(auto.MONEY, n): return False
    except Exception: return False
    return True
