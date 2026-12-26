# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Microphone: opens only while it is needed, keeps audio in memory only."""
import ctypes
import math
import sys
import threading
import time
from array import array

import sounddevice as sd

import vad

RATE = 16000
BLOCK = 480            # 30 ms


def fast_mic():
    """The modern Windows sound system opens a microphone several times faster than the default one."""
    try:
        api = next(a for a in sd.query_hostapis() if a["name"] == "Windows WASAPI")
        if api["default_input_device"] < 0: return {}
        return {"device": api["default_input_device"], "extra_settings": sd.WasapiSettings(auto_convert=True)}
    except Exception: return {}


def open_stream(callback, fast=True):
    """An open microphone, the fast way first and the older way if that fails."""
    fast = fast and sys.platform == "win32"
    if fast: ctypes.windll.ole32.CoInitializeEx(None, 0)
    for options in ([fast_mic()] if fast else []) + [{}]:
        try:
            stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=BLOCK, callback=callback, **options)
            stream.start(); return stream
        except Exception:
            if not options: raise


class Lent:
    """Stands in for a microphone that belongs to the "Hey Arvox" listener."""
    def __init__(self, give_back): self.stop = give_back
    def close(self): pass


class Recorder:
    def __init__(self):
        self.level, self.speaking, self.live, self.closing = 0.0, False, False, None
        self.fast = sys.platform == "win32"; self.guard, self.stranger, self.refused = None, False, False
        self.engine, self.health, self.why = None, vad.Health(), ""

    def voice(self):
        """The voice engine (Silero), started once. None when it cannot run here: then loudness decides, as before."""
        if self.engine is None: self.engine = vad.Engine()
        return self.engine if self.engine.ok else None

    def clear(self):
        self.data, self.eheard, self.first, self.elast, self.floor = [], 0, 0, 0, None
        self.run, self.loud, self.bar = 0, [], 0
        self.level, self.speaking, self.live = 0.0, False, False
        self.health.reset(); e = self.voice()
        if e: e.reset(); e.out = self.loud

    @property
    def heard(self):
        """How many 30 ms blocks had a voice so far."""
        e = self.engine if self.engine and self.engine.ok else None
        return int(e.speech * vad.STEP / vad.BLOCK) if e else self.eheard

    @property
    def last(self):
        e = self.engine if self.engine and self.engine.ok else None
        return (e.last + 1 if e.last >= 0 else 0) if e else self.elast

    def borrow(self, past, give_back):
        """Records from a microphone that is already open, beginning with the sound of a moment ago."""
        self.clear(); self.stream = Lent(give_back)
        for raw in past: self.take(raw)

    def take(self, raw): self._block(self.data, raw, len(raw) // 2, None, None)

    def start(self):
        self.clear()
        if self.closing: self.closing.join()                   # never open and close at the same moment
        data = self.data
        if self.fast: ctypes.windll.ole32.CoInitializeEx(None, 0)         # the modern sound system needs this in every thread
        for options in ([fast_mic()] if self.fast else []) + [{}]:
            try:
                self.stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", latency="low", blocksize=BLOCK,
                                                callback=lambda *block: self._block(data, *block), **options)
                self.stream.start(); vad.open_streams[0] += 1
                if not options or self.alive(): return
                self.stream.close(); vad.open_streams[0] -= 1
            except Exception:
                if not options: raise
            self.fast = False; data.clear()                        # this PC needs the slower, older way

    def alive(self, limit=.5):
        """Waits for the first sound, which proves that the quick way really works here."""
        end = time.time() + limit
        while time.time() < end:
            if self.live: return True
            time.sleep(.005)
        return False

    def _block(self, data, raw, frames, when, status):
        if data is not self.data: return                       # the last sounds of an earlier recording
        raw = bytes(raw)
        self.data.append(raw)
        self.live = True
        self.health.add(raw, status)
        e = self.engine
        if e and e.ok: e.add(raw)                              # speech or not is worked out on the voice engine's own thread
        s = array("h", raw)
        rms = math.sqrt(sum(v * v for v in s) / max(1, len(s)))
        if self.floor is None: self.floor = min(rms, 400)
        self.floor = rms if rms < self.floor else self.floor * 1.003
        self.speaking = rms > max(130, self.floor * 2.5, self.bar)
        self.loud.append(rms if self.speaking else 0); self.run = self.run + 1 if self.speaking else 0
        if self.speaking: self.eheard += 1
        if self.run >= 3:                                              # a click of a key or the mouse is too short to be a voice
            self.elast = len(self.data); self.first = self.first or self.elast - 2
        self.level = min(1.0, rms / 3500) if self.speaking else 0.0

    def near(self):
        """From now on, only a voice about as loud as the last words counts. A TV or people further away are silence then."""
        said = sorted(v for v in self.loud[-45:] if v)
        if len(said) > 6: self.bar = .22 * said[int(len(said) * .75)]

    def silence(self):
        """Seconds since the last voice."""
        e = self.engine if self.engine and self.engine.ok else None
        if e: return e.silence(len(self.data))
        return (len(self.data) - self.elast) * BLOCK / RATE

    def mine(self, data, loud):
        """Leaves out what other people said. None when the user did not speak at all."""
        if not self.guard: return data
        drop = self.guard.judge(data, loud)
        if drop is None: return None
        return [b for i, b in enumerate(data) if not any(a <= i < z for a, z in drop)] if drop else data

    def so_far(self): data = list(self.data); kept = self.mine(data, self.loud); self.stranger = kept is None; return louder(b"".join(kept or []))

    def finish_word(self, limit=.2):
        """Keeps the last syllable when the key is let go early. Returns at once if the voice already stopped."""
        end = time.time() + limit
        while time.time() < end and self.silence() < .15: time.sleep(.01)

    def stop(self):
        """Hands over the sound at once. Closing the microphone takes Windows a moment, so that happens on the side."""
        stream, data, heard, loud = self.stream, self.data, self.heard, self.loud; self.refused = False
        self.data = []

        def close():
            try:
                stream.stop(); stream.close()
                if not isinstance(stream, Lent): vad.open_streams[0] = max(0, vad.open_streams[0] - 1)
            except Exception: pass                                 # it was already gone
            try:
                if vad.mic_changed(): vad.refresh()               # Windows has another default microphone now: the next recording uses it
            except Exception: pass
        self.closing = threading.Thread(target=close); self.closing.start()
        self.level, self.speaking, self.live = 0.0, False, False
        vad.last_health.clear(); vad.last_health.update(self.health.summary())
        e = self.engine if self.engine and self.engine.ok else None
        if e and e.caught_up():                                     # the voice engine decides: speech, and where it begins and ends
            heard, spoke = int(e.speech * vad.STEP / vad.BLOCK), e.spoke()
            first = max(0, e.first - 18) if e.first >= 0 else 0; last = e.last + 12 if e.last >= 0 else 0
            self.why = "" if spoke else self.health.why_nothing(e.speech, sum(1 for v in loud if v))
        else:
            first = max(0, (self.first or 0) - 18); last = self.elast + 12       # silence at the ends only invites guesses
            spoke = heard >= 7 and self.elast > 0
            self.why = "" if spoke else self.health.why_nothing(0)
        if spoke: data, loud = [bytes(BLOCK * 2)] * first + data[first:last], [0] * first + loud[first:last]; kept = self.mine(data, loud); self.refused = kept is None; data = kept[first:] if kept else []; first, last = 0, len(data)
        return louder(b"".join(data[first:last] if heard else data)), spoke                  # at least 0.2 seconds of voice


def louder(pcm):
    """Quiet microphones are misheard more often, so soft speech is turned up before sending."""
    s = array("h", pcm)
    peak = max(max(s, default=0), -min(s, default=0))
    if not 200 < peak < 12000: return pcm
    gain = min(8.0, 20000 / peak)
    return array("h", [int(v * gain) for v in s]).tobytes()
