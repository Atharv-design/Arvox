# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Just "Arvox", heard the first time (setting "wake_gates", on by default; off = the old "Hey Arvox" rules exactly).

A wake goes through gates in this order, and nothing is sent to speech to text before the last one:
  1. the ear on this PC hears a candidate (a little more gently than before: 2 of 4 pieces, at the user's own level),
  2. the owner's voice is checked on this PC, when a voice was recorded and "only my voice" is on (wake.Listener.allowed),
  3. speech must follow within FOLLOW seconds, or the name and the order were said in one breath,
  4. speech to text, with "Arvox" given as a hint word.
Once all gates passed, an order is never dropped only because the text spells the name oddly ("Arwox", "our box",
"अर्वॉक्स"): the name is taken off the front when it is recognisable, otherwise the whole text is the order.

The level of the ear is learned only from confirmed wakes (an order that then ran, or "Yes" on "Was that you?"),
stays between FLOOR and the default, and is kept in the user's Arvox folder. Wakes that led to nothing raise it again
for the session when they come too often. Nothing here sends anything anywhere."""
import json
import os
import re
import threading
import time

from rules import romanize

KEY = "wake_gates"                   # the setting
DEFAULT, FLOOR = .5, .36             # the ear's level: the default (wake.SURE) and the lowest it may learn
NEED = 2                             # pieces of 80 ms out of the last four that must reach the level (the old rule: 3)
MARGIN, RATE = .04, .25              # a confirmed wake moves the level a quarter of the way to just under its score
FOLLOW = 1.2                         # seconds in which speech must follow the name
ASK_SECONDS = 4.0                    # how long "Was that you?" stays
FALSE_LIMIT, FALSE_WINDOW = 3, 600   # more wakes that led to nothing than this, in this many seconds, and the level goes up for the session
FILE = "wake.json"

GREETING = re.compile(r"(?i)^(h[ae]+y*|e+y+|hi+|hai|hello|hel+o|he|ok|okay|okey|a+y|arey|arre|yo)$")
SEP = " \t,.!?:;-\u2013\u2014\u0964\"'\u201c\u201d\u2018\u2019()"


# ---------------------------------------------------------------- the name, spelled in many ways
def letters(word):
    """One word in plain Latin letters, small, without marks: "अर्वॉक्स," -> "arvoks"."""
    return re.sub(r"[^a-z]", "", romanize(word).lower())


def sound(word):
    """How a spelling of the name sounds, written one fixed way. Two spellings that sound alike end up the same."""
    s = re.sub(r"([^aeiou])\1+", r"\1", letters(word))     # "Arrvoxx" -> "arvox"; "oo" stays, "books" is not "box"
    s = re.sub(r"^h(?=[aeiou])", "", s)                     # "Harvox" -> "arvox"
    s = s.replace("ph", "f").replace("ck", "k").replace("c", "k").replace("q", "k")
    s = s.replace("bh", "v").replace("vh", "v").replace("w", "v").replace("b", "v")
    s = re.sub(r"k(?:e|a)?s$", "x", s).replace("xs", "x").replace("ks", "x")         # "-oks", "-okes", "-ocks" -> "-ox"
    s = re.sub(r"^(?:a+i?|ae|ai|e+|i|o+u?|u+|au)?r+e?(?=v)", "ar", s)               # "our", "are", "air", "er", "aar", "r" before the v
    return re.sub(r"([^aeiou])\1+", r"\1", s)


ONE = re.compile(r"^ar?v(?:o|a|au|ou|oa|e)(?:x|k)$")       # arvox, avox, arvax, arvoks, arvok
TWO = re.compile(r"^arvo(?:x|k)$")                          # two words must sound exactly like it: "our box", "are vox", "aar voks"


def distance(a, b):
    """Edits that turn a into b (Levenshtein)."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1): last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def is_name(*words):
    """True when one word, or two words said together, sound like "Arvox". "Arvind", "our books" and "carbox" do not."""
    if not words or not all(letters(w) for w in words): return False
    s = sound("".join(words))
    if len(words) == 1:
        if ONE.match(s): return True
        # one more sound wrong, but it starts like the name and has no other vowel that would make another word
        return 4 <= len(s) <= 6 and s.startswith("arv") and distance(s, "arvox") <= 1 and not re.search(r"oo|u|i|y", s) and s[-1] not in "lmnr"   # "Harbor", "अरबों" (arbon)
    return bool(TWO.match(s)) and len(letters(words[0])) <= 4


def strip_name(text, sure=False):
    """(what was said after the name, True) when the text starts with the name, otherwise (the whole text, False).
    "Hey Arvox, Arvox, open Chrome" -> ("open Chrome", True). The words stay in their own script, for the AI.
    With sure (the ear was very sure), a greeting and one odd word are taken off too: "Hey Arbaaz, open Chrome"."""
    spoken = (text or "").split()
    words = [w.strip(SEP) for w in spoken]
    i, found = 0, False
    while True:
        j = i
        while j < len(words) and (not letters(words[j]) or GREETING.match(letters(words[j]))): j += 1      # "...", "hey hey", "- " before the name
        if j < len(words) and is_name(words[j]): i, found = j + 1, True; continue
        if j + 1 < len(words) and is_name(words[j], words[j + 1]): i, found = j + 2, True; continue
        break
    while i < len(words) and not words[i]: i += 1              # a lone "," left between
    if found: return " ".join(spoken[i:]), True
    if sure and len(words) > 2 and GREETING.match(letters(words[0]) or "-") and re.match(r"[aeiouh]", letters(words[1]) or "-"):
        return " ".join(spoken[2:]), True
    return (text or "").strip(), False


def order_from(text, trusted, sure=False):
    """The order after a wake that passed every gate. trusted: the owner's voice was checked, or the ear was as sure
    as the old rule needed. Then the order is kept even when the name cannot be found in the text. Otherwise the name
    must be there, as before. None when there is no order."""
    rest, found = strip_name(text, sure)
    if found or (trusted and re.search(r"\w", rest)): return rest          # no words at all is not an order (live mode: the name is not passed)
    return None


# ---------------------------------------------------------------- did speech follow the name?
class Follow:
    """Speech must begin within FOLLOW seconds of the wake. When the name and the order are said in one breath, the
    voice simply goes on after the name, so this passes at once."""
    def __init__(self, began, heard, window=FOLLOW):
        self.began, self.start, self.window, self.passed = began, heard, window, False

    def look(self, heard, now):
        """"ok" when speech followed, "wait" while there is still time, "none" when nothing followed in time."""
        if self.passed: return "ok"
        if heard - self.start >= 2: self.passed = True; return "ok"
        return "none" if now - self.began > self.window else "wait"


# ---------------------------------------------------------------- the user's own level
class Level:
    """How sure the ear must be, learned from this user's confirmed wakes and kept in their Arvox folder."""
    def __init__(self, folder, default=DEFAULT, floor=FLOOR):
        self.folder, self.default, self.floor, self.lock = folder, default, floor, threading.Lock()
        self.value, self.confirmed, self.session, self.false_at, self.strict = default, 0, None, [], False
        self.load()

    def load(self):
        try:
            with open(os.path.join(self.folder, FILE), encoding="utf-8") as f: kept = json.load(f)
            v = float(kept.get("level", self.default))
            if v == v: self.value = min(self.default, max(self.floor, v))         # not NaN, and inside the bounds whatever the file says
            self.confirmed = max(0, int(kept.get("confirmed", 0)))
        except (OSError, ValueError, TypeError, AttributeError, OverflowError): pass       # {"confirmed": Infinity} must not stop Arvox from starting

    def save(self):
        try:
            os.makedirs(self.folder, exist_ok=True); path = os.path.join(self.folder, FILE)
            with open(path + ".new", "w", encoding="utf-8") as f: json.dump({"level": round(self.value, 4), "confirmed": self.confirmed}, f)
            os.replace(path + ".new", path)
        except OSError: pass

    def sure(self):
        """The level the ear uses now: the learned one, or higher for this session after many false wakes."""
        return self.value if self.session is None else max(self.value, self.session)

    def need(self): return 3 if self.strict else NEED

    def confirm(self, score):
        """A wake that was really the user. Its score moves the level, never below FLOOR and never above the default."""
        try: score = float(score)
        except (TypeError, ValueError): return self.value
        if not 0 < score <= 1.5: return self.value
        with self.lock:
            goal = min(self.default, max(self.floor, score - MARGIN))
            self.value = min(self.default, max(self.floor, self.value + (goal - self.value) * RATE)); self.confirmed += 1
            self.save()
        return self.value

    def false_wake(self, now=None):
        """A wake that led to nothing, or "No". Only counted for this session; it never teaches the level."""
        now = time.time() if now is None else now
        with self.lock:
            self.false_at = [t for t in self.false_at if now - t < FALSE_WINDOW] + [now]
            if len(self.false_at) > FALSE_LIMIT:                                            # too many: back toward the default, for this session
                self.session = self.sure() + (self.default - self.sure()) / 2; self.strict = True; self.false_at = []
                return True
        return False

    def reset(self):
        """The name was taught again: what was learned from the old recordings no longer counts."""
        with self.lock: self.value, self.confirmed, self.session, self.strict, self.false_at = self.default, 0, None, False, []
        self.save()

    def apply(self, ear):
        """Gives the level to the ear (wake.Ear)."""
        if ear is not None: ear.sure, ear.need = self.sure(), self.need()


def doubtful(how, sure=DEFAULT):
    """A wake the old ear would not have taken (weaker than its level): the user may be asked "Was that you?"."""
    return how < sure
