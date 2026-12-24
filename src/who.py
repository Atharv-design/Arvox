# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Whose voice is it? Compares speech with the user's own recordings, on this PC only, before anything is sent to an AI.
It keeps other people and the TV out. It is not a lock: a good recording of the user can still fool it."""
import ctypes
import os
import sys
import threading
from array import array

from mic import BLOCK, RATE

HERE = os.path.dirname(os.path.abspath(__file__))
SIZE = 512                                      # numbers that describe a voice
PAUSE, LONG = 12, 100                           # in blocks of 30 ms: a pause that ends a part, and the longest part judged at once
FOREIGN = .28                                   # a part of the speech below this is somebody else's


def enough(blocks):
    """How alike it must be. Short speech says less about a voice, so it is judged more gently."""
    return .42 if blocks >= 80 else .40 if blocks >= 40 else .36 if blocks >= 28 else .28 if blocks >= 18 else .16


class Model:
    """CAM++ from 3D-Speaker through ONNX Runtime (src/voice/who.c). Loaded once, when it is first needed."""
    def __init__(self): self.lock, self.me, self.failed = threading.Lock(), None, False

    def load(self):
        if self.me or self.failed: return bool(self.me)
        with self.lock:
            if self.me or self.failed: return bool(self.me)
            try:
                end = "dll" if sys.platform == "win32" else "so"
                engine = ctypes.CDLL(os.path.join(HERE, "onnxruntime." + end)); engine.OrtGetApiBase.restype = ctypes.c_void_p
                lib = ctypes.CDLL(os.path.join(HERE, "voiceprint." + end))
                lib.who_new.restype = ctypes.c_void_p; lib.who_new.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
                lib.who_print.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p]
                path = os.path.join(HERE, "who.onnx")
                with open(path if os.path.isfile(path) else os.path.join(HERE, "voice", "who.onnx"), "rb") as f: self.data = f.read()
                self.keep, self.lib = engine, lib; self.me = lib.who_new(engine.OrtGetApiBase(), self.data, len(self.data)); self.failed = not self.me
            except (OSError, AttributeError): self.failed = True
        return bool(self.me)

    def print(self, raw):
        """The voice in this sound as numbers, or None when it is too short."""
        if not self.load(): return None
        out = (ctypes.c_float * SIZE)()
        with self.lock: bad = self.lib.who_print(self.me, raw, len(raw) // 2, out)
        return None if bad else array("f", out)


model = Model()


def like(a, b): return sum(x * y for x, y in zip(a, b))


def average(rows):
    total = [sum(col) for col in zip(*rows)]; size = sum(v * v for v in total) ** .5 or 1
    return array("f", [v / size for v in total])


def calling(lines, names):
    """How the user sounds while saying the name. Such short speech is judged against both, which is far more exact."""
    return array("f", [(a + b) / 2 for a, b in zip(average(lines), average(names))])


def trimmed(raw):
    """Only the part with speech in it."""
    s = array("h", raw); loud = [max(max(s[i:i + BLOCK]), -min(s[i:i + BLOCK])) for i in range(0, len(s) - BLOCK + 1, BLOCK)]
    if not loud: return raw
    at = [i for i, v in enumerate(loud) if v > max(loud) * .12]
    return raw[max(0, at[0] - 2) * BLOCK * 2:(at[-1] + 3) * BLOCK * 2]


class Guard:
    """Judges one recording while it grows. Finished parts are remembered, so the answer is ready when the user stops."""
    def __init__(self, mine): self.mine, self.known, self.best, self.lock = mine, {}, 0, threading.Lock()

    def score(self, data, start, end):
        if (start, end) not in self.known:
            one = model.print(b"".join(data[start:end])); self.known[start, end] = None if one is None else like(one, self.mine)
        return self.known[start, end]

    def runs(self, loud):
        """Speech without a real pause in it, as (first block, last block + 1)."""
        out = []
        for i, v in enumerate(loud):
            if not v: continue
            if out and i - out[-1][1] < PAUSE: out[-1][1] = i + 1
            else: out.append([i, i + 1])
        return out

    def judge(self, data, loud, done=True):
        """The parts to leave out, as a list of (start, end), or None when this is not the user's voice."""
        with self.lock:
            data, loud = list(data), list(loud); total = min(len(data), len(loud)); runs, sure, drop, short = self.runs(loud[:total]), False, [], []
            if not done: runs = [r for r in runs if total - r[1] >= PAUSE] + [r for r in runs if total - r[1] < PAUSE and r[1] - r[0] >= LONG]
            judged = []
            for start, end in runs:
                size = end - start
                if size < 33: short.append((start, end)); continue
                cuts = list(range(start, end, LONG)); cuts = cuts[:-1] if len(cuts) > 1 and end - cuts[-1] < 33 else cuts
                parts = [(a, b) for a, b in zip(cuts, cuts[1:] + [end])]
                if not done: [self.score(data, a, b) for a, b in parts if b - a == LONG or total - b >= PAUSE]; continue
                found = [(self.score(data, a, b), b - a) for a, b in parts]; found = [(v, n) for v, n in found if v is not None]
                if not found: continue
                judged.append((sum(x * n for x, n in found) / sum(n for _, n in found), start, end))
            if not done: return []
            self.best = max((v for v, _, _ in judged), default=0)
            for v, start, end in judged:                       # next to clear speech of the user, a similar voice stands out sooner
                if v < max(FOREIGN, min(.42, .55 * self.best)): drop.append((start, end))
                elif v >= enough(end - start): sure = True
            if not sure:                                         # nothing long enough was clearly the user, so everything that is left is judged together
                rest = [r for r in runs if tuple(r) not in drop]; blocks = sum(b - a for a, b in rest)
                if not rest: return None if drop else []
                if blocks < 9 and not drop: return []                   # "Yes" in a quarter of a second says nothing about a voice
                one = model.print(b"".join(b"".join(data[max(0, a - 2):b + 2]) for a, b in rest)); v = like(one, self.mine) if one else 0
                self.best = max(self.best, v)
                if v < enough(blocks): return None
            if drop:                                                   # a short word between two foreign parts belongs to them
                for a, b in short:
                    near = min((r for r in runs if r[1] - r[0] >= 33), key=lambda r: min(abs(r[0] - b), abs(a - r[1])), default=None)
                    if near and tuple(near) in drop: drop.append((a, b))
            return drop
