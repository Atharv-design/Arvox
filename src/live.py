# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Live mode: the microphone stays on, and every part of the speech is done as soon as it was said, while the user goes on talking."""
import queue
import re
import threading
import time

SHORT, NORMAL = 14, 24                          # blocks of 30 ms: the pause that ends an order, and the one that ends a written sentence
LONG, MOST = 200, 400                           # after 6 seconds a tiny pause is enough, and after 12 none is needed
QUIET = 120                                     # seconds without the user's voice, then the microphone is closed
STOP = (r"(?:(?:ok|okay|accha|bhai|hey|arvox|please) )*(?:bas|bas karo|bas kar|bas itna hi|stop|stop it|stop listening|stop now|ruk jao|ruko|ruk ja|sunna band(?: karo| kar do| kar)?|listening band(?: karo| kar do| kar)?|live (?:mode )?(?:band|off|stop)(?: karo| kar do| kar)?|"
        r"that s all|thats all|that is all|i am done|bye)(?: (?:arvox|bhai|now|ab|please|karo))*")
SURE_STOP = r"(?:stop listening|(?:ab )?sunna band(?: karo| kar do| kar)?|listening band(?: karo| kar do| kar)?|live (?:mode )?(?:band|off|stop)(?: karo| kar do| kar)?|(?:arvox )(?:stop|bas|ruk jao|ruko|bas karo)|(?:stop|bas|bas karo|ruk jao|bye) arvox)"


def is_stop(t, writing): return bool(re.fullmatch(SURE_STOP if writing else STOP, t))            # in a text box "bas" can be a word to write


class Rest:
    """What was recorded before the microphone was given back."""
    def __init__(self, data, loud): self.data, self.loud = data, loud


class Cutter:
    """Takes finished parts out of a recording that never stops."""
    def __init__(self, rec): self.rec, self.at, self.freed = rec, 0, 0

    def next(self, writing=False, flush=False):
        """(sound, loudness) of the next finished part, or None."""
        data, loud = self.rec.data, self.rec.loud; n = min(len(data), len(loud))
        first = next((i for i in range(self.at, n - 2) if loud[i] and loud[i + 1] and loud[i + 2]), None)            # a click is shorter than that
        if first is None: self.at = max(self.at, n - 12); self.free(self.at - 14); return None
        last = next(i for i in range(n - 1, first - 1, -1) if loud[i]); end = None
        if flush or n - 1 - last >= (NORMAL if writing else SHORT): end = last + 1
        elif last - first > LONG:
            zeros = 0
            for i in range(n - 1, first + 60, -1):
                zeros = zeros + 1 if not loud[i] else 0
                if zeros == 5: end = i; break
            if end is None and last - first > MOST: end = n
        if end is None: return None
        begin = max(self.at - 4, first - 10, 0); part = data[begin:end + 9], loud[begin:end] + [0] * (len(data[begin:end + 9]) - (end - begin))
        self.at = end; self.free(end - 14)
        return part if sum(v > 0 for v in part[1]) >= 7 else self.next(writing, flush)

    def free(self, until):
        """Forgets sound that is no longer needed. Hours of talking stay small in memory."""
        for i in range(self.freed, min(until, len(self.rec.data))): self.rec.data[i] = b""
        self.freed = max(self.freed, until)


class Session:
    """What is going on in live mode. The app does the work, this only remembers."""
    def __init__(self, named):
        self.on, self.named, self.todo, self.doing, self.note, self.box = True, named, queue.Queue(), "", ("", "", 0), False
        self.heard = self.began = time.time(); self.wrote, self.done, self.drop = 0, threading.Event(), False

    def say(self, state, text, seconds): self.note = (state, text, time.time() + (seconds or 2.5))
    def news(self): return self.note if time.time() < self.note[2] else ("", "", 0)
