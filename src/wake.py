# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""\"Hey Arvox\" (or just \"Arvox\", see wakegate.py): waits for its name on this PC. Nothing is saved or sent anywhere until the name is heard."""
import base64
import ctypes
import difflib
import json
import math
import os
import random
import re
import sys
import threading
import time
from array import array
from collections import deque
from operator import mul

import vad
import who
from mic import BLOCK, RATE, open_stream
from rules import bones, romanize

STEP = 1280                          # the ear works in pieces of 80 ms
SURE, NEED, CERTAIN = .5, 3, .68                    # so many pieces out of the last four must be this sure
BACK = 2.0                           # seconds handed over from before the name was recognised
LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ear.dll" if sys.platform == "win32" else "ear.so")
NAME = re.compile(r"\b(?:h[ae]y+|e+y|hi|hai|hello|hel+o|he|ok|okay|a+y?|are|arey|arre)?[\s,.!]*\b(a+r+[vwb][aou]+(?:x|ks|cks|kes|cs|xs|chs|cas|kas)|arvo|a+r+vo[ck]+|harvo(?:x|ks)|har?box|arbox|r ?vox|our ?(?:vox|box|works)|"
                  r"are ?(?:vox|box|works)|a+r+[\s-]?(?:vox|box|voks|walks|works)|airvox|avox|ar[bv]ocs|ervox|orvox|urvox|marvox|hervox)\b[\s,.!?:;-]*", re.I)


def after_name(text):
    """What was said after "Hey Arvox", or None when the name is not in the text. Speech to text spells the name in
    many ways, so words that sound like it count too."""
    plain, spoken, found = romanize(text), text.split(), None
    same = len(spoken) == len(plain.split())
    keep = lambda rest: " ".join(spoken[len(spoken) - len(rest.split()):]) if same else rest.strip()       # in its own script, for the AI
    for found in NAME.finditer(plain):
        hey = plain[found.start():found.start(1)].strip(" ,.!")
        if hey or re.fullmatch(r"(?i)a+r+v[aou]+(x|ks|cks|kes|cs|xs|chs)", found.group(1)):                    # "our box" alone is not the name
            again = NAME.match(plain[found.end():])                                                         # "Hey Arvox, Arvox, open Chrome"
            return keep(plain[found.end() + (again.end() if again and re.match(r"(?i)a+r+v", again.group(1)) else 0):])
    words = plain.split()
    for i in range(min(8, len(words))):
        for size in (1, 2):                                # "Arbocks" or "Are walks"
            sound = "".join(words[i:i + size])
            hey = i > 0 and re.match(r"(h[ae]y+|hi|hello|ok|okay)\W*$", words[i - 1], re.I)
            if re.match(r"\W*[aeiouh]", sound, re.I) and difflib.SequenceMatcher(None, bones(sound), "rvks").ratio() >= (.78 if hey else 2):
                return keep(" ".join(words[i + size:]))
    return None


def drop_name(text):
    """For when the ear is sure but the text has another spelling, like "Hey Arbaaz, open Chrome": takes the first two words off."""
    spoken = text.split()
    return " ".join(spoken[2:]) if spoken and re.match(r"(h[ae]+y*|e+y+|hi|hai|hello|he|ok|okay|a+y|are|arey|arre)\W*$", romanize(spoken[0]), re.I) else None


def locked():
    """Nobody should be able to give orders to a locked PC."""
    if sys.platform != "win32": return False
    desk = ctypes.windll.user32.OpenInputDesktop(0, False, 0x100)
    if desk: ctypes.windll.user32.CloseDesktop(ctypes.c_void_p(desk))
    return not desk


PRINT = 1536                         # numbers in one example of the name


class Ear:
    """The small speech model, written in C (src/ear/ear.c). With `mine`, it also knows how the user says the name."""
    def __init__(self, mine=None):
        self.lib = ctypes.CDLL(LIB)
        self.lib.ear_new.restype = ctypes.c_void_p; self.lib.ear_feed.restype = self.lib.ear_like.restype = ctypes.c_float
        self.lib.ear_feed.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        self.lib.ear_like.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]; self.lib.ear_print.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.lib.ear_reset.argtypes = self.lib.ear_free.argtypes = [ctypes.c_void_p]
        self.me = self.lib.ear_new(); self.last, self.how = deque(maxlen=4), 0
        self.sure, self.need, self.score = SURE, NEED, 0                # with the "wake_gates" setting, wakegate.Level sets the user's own level
        self.mine = [(ctypes.c_float * (len(rows) // 4)).from_buffer_copy(rows) for rows in mine or ()]            # said in a quiet room, and with noise added

    def __del__(self):
        try: self.lib.ear_free(self.me)
        except Exception: pass

    def reset(self): self.lib.ear_reset(self.me); self.last.clear()

    def print(self):
        out = (ctypes.c_float * PRINT)(); self.lib.ear_print(self.me, out); return array("f", out)

    def hears(self, raw):
        """True at the moment the name was said."""
        self.last.append(self.lib.ear_feed(self.me, raw, len(raw) // 2, None, None))
        sure, need = self.sure, self.need                                               # SURE and NEED unless the user's own level is used
        self.how = sorted(self.last)[-NEED:][0] if len(self.last) >= NEED else 0         # the weakest of the three best
        self.score = sorted(self.last)[-need:][0] if len(self.last) >= need else 0
        name = sum(v > sure for v in self.last) >= need
        if not self.mine: return name
        clean, noisy = (self.lib.ear_like(self.me, rows, len(rows) // PRINT) for rows in self.mine)
        total = max(clean, noisy + .08) + .25 * self.how          # the word itself and the user's own way of saying it, together
        self.score = total - .05                                   # on the same scale as SURE
        self.how = .9 if total > .65 else .6 if total > .55 or sure >= SURE else max(0.0, total - .05)      # below .55 only with a lower level: a doubtful wake
        return total > .55 + (sure - SURE)


# ---------------------------------------------------------------- learning the user's voice
def noisy_copy(raw, rng):
    """The same words with a steady noise under them, so that a fan or a street does not hide the name later."""
    s = array("h", raw); loud = math.sqrt(sum(v * v for v in s) / max(1, len(s))) + 1; n, rows = 0.0, []
    for _ in s: n = .9 * n + rng.gauss(0, 1); rows.append(n)
    k = loud / 2 / math.sqrt(sum(v * v for v in rows) / max(1, len(rows)))
    return array("h", [max(-32768, min(32767, int((v + e * k) / 2))) for v, e in zip(s, rows)]).tobytes()


def example(raw):
    """What the ear hears during one "Hey Arvox": (numbers for every 80 ms, the moment the name is clearest).
    raw has a little silence on both sides."""
    ear, best, at, rows, sound = Ear(), -1, 0, [], bytes(12800) + raw + bytes(12800)
    end = (len(raw) // 2 + 6400 - .4 * RATE) / STEP + 3                  # normally a moment after its last sound
    for i in range(len(sound) // 2 // STEP):
        v = ear.lib.ear_feed(ear.me, sound[i * STEP * 2:(i + 1) * STEP * 2], STEP, None, None)
        v = max(v, .05 - abs(i - end) * .004); rows.append(ear.print())
        if v > best: best, at = v, i
    return rows, at


def learn(takes):
    """Turns a few recordings of the name into what the ear compares with. The recordings themselves are not kept.
    Returns [clean, noisy], or None when they do not sound alike."""
    rng, dot = random.Random(7), lambda a, b: sum(map(mul, a, b))
    heard = [example(raw) for raw in takes]

    def line_up(ref):
        """For each recording, the moment that is most like the clearest moment of one of them, and how alike it is."""
        model = heard[ref][0][heard[ref][1]]
        return [max((dot(model, rows[i]), i) for i in range(max(0, at - 6), min(len(rows), at + 7))) for rows, at in heard]
    lines = [line_up(ref) for ref in range(len(heard))]
    best = max(lines, key=lambda line: sum(v for v, _ in line))
    keep = [(n, i) for n, (v, i) in enumerate(best) if v > .3]
    if len(keep) < max(3, len(takes) - 1): return None
    clean = [heard[n][0][i] for n, i in keep]; noisy = [example(noisy_copy(takes[n], rng))[0][i] for n, i in keep]
    return [b"".join(row.tobytes() for row in rows) for rows in (clean, noisy)]


def load_voice(folder):
    try:
        with open(os.path.join(folder, "voice.json"), encoding="utf-8") as f: kept = json.load(f)
        rows = [base64.b64decode(kept[k]) for k in ("clean", "noisy")]
        return rows if all(r and len(r) % (PRINT * 4) == 0 for r in rows) else None
    except (OSError, ValueError, KeyError, TypeError): return None


def load_who(folder, part="who"):
    """The numbers that describe the user's voice, or with "called", the voice while saying the name. None when there are none."""
    try:
        with open(os.path.join(folder, "voice.json"), encoding="utf-8") as f: row = array("f", base64.b64decode(json.load(f)[part]))
        return row if len(row) == who.SIZE else None
    except (OSError, ValueError, KeyError, TypeError): return None


def save_voice(folder, rows, *voice):
    path = os.path.join(folder, "voice.json")
    if not rows:
        try: os.remove(path)
        except OSError: pass
        return
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f: json.dump({k: base64.b64encode(r).decode() for k, r in zip(("clean", "noisy", "who", "called"), [*rows] + [v.tobytes() for v in voice if v])}, f)


class Takes:
    """Cuts a running recording into the single times the name was said."""
    def __init__(self, rec): self.rec, self.used, self.rows = rec, 0, []

    def look(self, least=.3, most=2.2, pause=.5):
        """Call this often. True when one more was heard, "long" when it was more than the name, otherwise None."""
        rec = self.rec
        if not rec.first or rec.silence() < pause: return None
        length, data = (rec.last - rec.first) * BLOCK / RATE, list(rec.data)
        cut = b"".join(data[max(self.used, rec.first - 13):rec.last + 13]); self.used = rec.last + 13
        rec.first = rec.heard = rec.run = 0
        if length < least: return None                                  # a cough or a click
        if length > most: return "long"
        self.rows.append(cut); return True


class Listener:
    """Keeps the microphone open and calls `heard` when the name is said. The same open microphone is then lent to the
    recorder, so not a single word is lost."""
    def __init__(self, heard, mine=None, owner=None):
        self.owner = owner                                   # only this voice may wake it
        self.heard, self.ear, self.stream, self.guest = heard, Ear(mine), None, None
        self.on, self.back, self.wait = True, deque(maxlen=int(BACK * RATE / BLOCK)), deque(maxlen=400)
        self.bell, self.beat, self.calm, self.fast, self.works = threading.Event(), 0, 0, True, False
        self.on_refused, self.zero_since, self.checked, self.reopened = None, 0.0, 0.0, 0.0
        self.score = 0                                       # how sure the ear was at the last wake, on its own level's scale
        threading.Thread(target=self.run, daemon=True).start()

    def block(self, raw, frames, when, status):
        raw = bytes(raw); self.beat, self.works = time.time(), True
        if any(raw): self.zero_since = 0.0
        elif not self.zero_since: self.zero_since = self.beat                   # exactly silent: a muted or lost microphone
        self.back.append(raw)
        guest = self.guest
        if guest: guest.take(raw)
        else: self.wait.append(raw)
        self.bell.set()

    def lend(self, recorder, seconds):
        """Hands the open microphone to a recorder, starting a little in the past. False when it is not running."""
        if not self.stream or time.time() - self.beat > .5: return False
        past = list(self.back)[-int(seconds * RATE / BLOCK):]
        recorder.borrow(past, self.give_back); self.guest = recorder
        return True

    def allowed(self):
        """True when the name was said by the user, or when nobody recorded a voice."""
        if not self.owner: return True
        one = who.model.print(who.trimmed(b"".join(list(self.back)[-int(1.5 * RATE / BLOCK):])))
        ok = one is None or who.like(one, self.owner) >= .44
        if not ok and self.on_refused:
            try: self.on_refused()                                        # said so, instead of silence
            except Exception: pass
        return ok

    def give_back(self): self.guest = None; self.wait.clear(); self.calm = -1

    def stop(self): self.on = False; self.bell.set()

    def close(self):
        stream, self.stream = self.stream, None
        try:
            if stream: stream.stop(); stream.close(); vad.open_streams[0] = max(0, vad.open_streams[0] - 1)
        except Exception: pass

    def healthy(self):
        """False when the microphone must be opened again: Windows chose another one, or it has sent only silence for 5 seconds."""
        now = time.time()
        if self.guest or now - self.reopened < 30: return True
        if self.zero_since and now - self.zero_since > 5: return False
        if now - self.checked > 3:
            self.checked = now
            try: return not vad.mic_changed()
            except Exception: return True
        return True

    def run(self):
        again, piece, quiet = 0, b"", deque(maxlen=5)
        while self.on:
            if not self.stream:
                if time.time() >= again:
                    try:
                        self.works, self.beat = False, time.time(); self.stream = open_stream(self.block, self.fast)
                        if self.stream: vad.open_streams[0] += 1
                    except Exception: self.stream = None
                    again = time.time() + 10
                if not self.stream: time.sleep(.3); continue
            if not self.healthy():                                    # another microphone, or a silent one: opened again, the new way
                self.close(); vad.refresh(); self.reopened, self.zero_since, again = time.time(), 0.0, 0; continue
            if time.time() - self.beat > 3:                          # unplugged, or the PC was asleep
                self.fast = self.fast and self.works; self.close(); self.guest = None; again = 0 if self.works or not self.fast else again; continue
            self.bell.wait(1); self.bell.clear()
            if self.calm < 0: self.calm, piece = 0, b""; self.ear.reset(); quiet.clear()
            while self.wait and not self.guest:
                try: piece += self.wait.popleft()
                except IndexError: break
                while len(piece) >= STEP * 2:
                    now, piece = piece[:STEP * 2], piece[STEP * 2:]
                    s = array("h", now)
                    self.calm = self.calm + 1 if max(max(s), -min(s)) < 110 else 0
                    if self.calm > 25: quiet.append(now); continue        # a silent room costs no work
                    hit = False
                    while quiet: hit = self.ear.hears(quiet.popleft()) or hit
                    if self.ear.hears(now) or hit:
                        how, self.score = self.ear.how, self.ear.score; self.ear.reset(); piece = b""
                        if not locked() and self.allowed(): self.heard(how)
        self.close()
