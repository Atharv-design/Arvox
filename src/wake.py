# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""\"Hey Arvox\": waits for its name on this PC. Nothing is saved or sent anywhere until the name is heard."""
import ctypes
import difflib
import os
import re
import sys
import threading
import time
from array import array
from collections import deque

from mic import BLOCK, RATE, open_stream
from rules import bones, romanize

STEP = 1280                          # the ear works in pieces of 80 ms
SURE, NEED, CERTAIN = .5, 3, .8                   # so many pieces out of the last four must be this sure
BACK = 2.0                           # seconds handed over from before the name was recognised
LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ear.dll" if sys.platform == "win32" else "ear.so")
NAME = re.compile(r"\b(?:h[ae]y+|e+y|hi|hai|hello|hel+o|he|ok|okay|a+y|are|arey|arre)?[\s,.!]*\b(a+r+[vwb][aou]+(?:x|ks|cks|kes|cs|xs|chs|cas|kas)|arvo|a+r+vo[ck]+|harvo(?:x|ks)|har?box|arbox|r ?vox|our ?(?:vox|box|works)|"
                  r"are ?(?:vox|box|works)|a+r+[\s-]?(?:vox|box|voks|walks|works)|airvox|avox|ar[bv]ocs|ervox|orvox|urvox|marvox|hervox)\b[\s,.!?:;-]*", re.I)


def after_name(text):
    """What was said after "Hey Arvox", or None when the name is not in the text. Speech to text spells the name in
    many ways, so words that sound like it count too."""
    plain, spoken, found = romanize(text), text.split(), None
    same = len(spoken) == len(plain.split())
    keep = lambda rest: " ".join(spoken[len(spoken) - len(rest.split()):]) if same else rest.strip()       # in its own script, for the AI
    for found in NAME.finditer(plain):
        hey = plain[found.start():found.start(1)].strip(" ,.!")
        if hey or re.fullmatch(r"(?i)a+r+v[aou]+(x|ks|cks|kes|cs|xs|chs)", found.group(1)): return keep(plain[found.end():])       # "our box" alone is not the name
    words = plain.split()
    for i in range(min(8, len(words))):
        for size in (1, 2):                                # "Arbocks" or "Are walks"
            sound = "".join(words[i:i + size])
            hey = i > 0 and re.match(r"(h[ae]y+|hi|hello|ok|okay)\W*$", words[i - 1], re.I)
            if re.match(r"\W*[aeiouh]", sound, re.I) and difflib.SequenceMatcher(None, bones(sound), "rvks").ratio() >= (.78 if hey else 2):
                return keep(" ".join(words[i + size:]))
    return None


def locked():
    """Nobody should be able to give orders to a locked PC."""
    if sys.platform != "win32": return False
    desk = ctypes.windll.user32.OpenInputDesktop(0, False, 0x100)
    if desk: ctypes.windll.user32.CloseDesktop(ctypes.c_void_p(desk))
    return not desk


class Ear:
    """The small speech model, written in C (src/ear/ear.c)."""
    def __init__(self):
        self.lib = ctypes.CDLL(LIB)
        self.lib.ear_new.restype = ctypes.c_void_p; self.lib.ear_feed.restype = ctypes.c_float
        self.lib.ear_feed.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        self.lib.ear_reset.argtypes = [ctypes.c_void_p]
        self.me = self.lib.ear_new(); self.last, self.how = deque(maxlen=4), 0

    def reset(self): self.lib.ear_reset(self.me); self.last.clear()

    def hears(self, raw):
        """True at the moment the name was said."""
        self.last.append(self.lib.ear_feed(self.me, raw, len(raw) // 2, None, None))
        self.how = sorted(self.last)[-NEED:][0] if len(self.last) >= NEED else 0         # the weakest of the three best
        return sum(v > SURE for v in self.last) >= NEED


class Listener:
    """Keeps the microphone open and calls `heard` when the name is said. The same open microphone is then lent to the
    recorder, so not a single word is lost."""
    def __init__(self, heard):
        self.heard, self.ear, self.stream, self.guest = heard, Ear(), None, None
        self.on, self.back, self.wait = True, deque(maxlen=int(BACK * RATE / BLOCK)), deque(maxlen=400)
        self.bell, self.beat, self.calm, self.fast, self.works = threading.Event(), 0, 0, True, False
        threading.Thread(target=self.run, daemon=True).start()

    def block(self, raw, frames, when, status):
        raw = bytes(raw); self.beat, self.works = time.time(), True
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

    def give_back(self): self.guest = None; self.wait.clear(); self.calm = -1

    def stop(self): self.on = False; self.bell.set()

    def close(self):
        stream, self.stream = self.stream, None
        try:
            if stream: stream.stop(); stream.close()
        except Exception: pass

    def run(self):
        again, piece, quiet = 0, b"", deque(maxlen=5)
        while self.on:
            if not self.stream:
                if time.time() >= again:
                    try: self.works, self.beat = False, time.time(); self.stream = open_stream(self.block, self.fast)
                    except Exception: self.stream = None
                    again = time.time() + 10
                if not self.stream: time.sleep(.3); continue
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
                        how = self.ear.how; self.ear.reset(); piece = b""
                        if not locked(): self.heard(how)
        self.close()
