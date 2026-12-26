# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The voice engine: is someone speaking, and is the microphone healthy. On its own thread, so the microphone never waits.

Silero VAD (MIT, 1.2 MB, run by the ONNX Runtime Arvox already has) gives every 32 ms a chance that it is speech. Measured on
speech and noise recordings before it was used: a very soft voice was heard 100% of the time (the old loudness rule: 17%), and a
fan, a keyboard, rain, a clock and an engine were never taken for speech (the old rule: 8 to 75% of the time). When the model
cannot be loaded, the old loudness rule is used as before.

The health monitor counts what the microphone delivers: sound that is exactly zero (a muted or wrong microphone), sound that is
too loud (clipping), sound that is too quiet, and blocks that Windows dropped. That is how Arvox can say why it heard nothing."""
import ctypes
import os
import queue
import threading
import time
from array import array

HERE = os.path.dirname(os.path.abspath(__file__))
RATE, STEP, BLOCK = 16000, 512, 480
SPEECH = .5                                             # a step with a higher chance than this is speech
lib, model, failed = None, None, [False]
load_lock = threading.Lock()


def load():
    """The model, once. None when it cannot be used on this PC (then the loudness rule is used)."""
    global lib, model
    with load_lock:
        if model or failed[0]: return model
        try:
            end = "dll" if os.name == "nt" else "so"
            engine = ctypes.CDLL(os.path.join(HERE, "onnxruntime." + end)); engine.OrtGetApiBase.restype = ctypes.c_void_p
            lib = ctypes.CDLL(os.path.join(HERE, "silero." + end))
            lib.vad_new.restype = ctypes.c_void_p; lib.vad_new.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
            lib.vad_step.restype = ctypes.c_float; lib.vad_step.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
            lib.vad_reset.argtypes = [ctypes.c_void_p]; lib.vad_free.argtypes = [ctypes.c_void_p]
            with open(os.path.join(HERE, "vad.onnx"), "rb") as f: data = f.read()
            model = (engine, data)
        except (OSError, AttributeError): failed[0] = True; model = None
        return model


class Health:
    """What the microphone delivered during one recording."""
    def __init__(self): self.reset()

    def reset(self):
        self.blocks = self.zero = self.clipped = self.dropped = 0; self.peak = 0; self.sum = 0.0; self.began = time.time()

    def add(self, raw, status=None):
        s = array("h", raw)
        if not s: return
        top = max(max(s), -min(s)); self.blocks += 1; self.peak = max(self.peak, top)
        self.zero += top == 0; self.clipped += top >= 32600
        self.sum += sum(v * v for v in s[::8]) / max(1, len(s[::8]))
        try: self.dropped += bool(status and (status.input_overflow or status.input_underflow))
        except AttributeError: pass

    def silent_device(self): return self.blocks >= 20 and self.zero >= self.blocks * .95            # exactly zero: muted, or the wrong microphone
    def level(self): return (self.sum / self.blocks) ** .5 if self.blocks else 0.0

    def why_nothing(self, speech_steps, noise_steps=0):
        """Why no voice was found, in plain words. "" when there is nothing to say."""
        if self.blocks < 5: return "The microphone gave no sound. Check that it is plugged in"
        if self.silent_device(): return "The microphone sends only silence. Is it muted, or is another microphone chosen in Windows?"
        if self.clipped > self.blocks * .2: return "The microphone is too loud and the sound breaks. Turn its level down in Windows"
        if self.peak < 300: return "Your voice is very quiet. Come closer to the microphone or turn its level up"
        if noise_steps: return "I heard sound, but no voice"
        return ""

    def summary(self):
        if not self.blocks: return {}
        return {"seconds": round(self.blocks * BLOCK / RATE, 1), "level": round(self.level()), "peak": self.peak, "zero": round(self.zero / self.blocks, 2),
                "clipped": round(self.clipped / self.blocks, 2), "dropped": self.dropped}


class Engine:
    """Speech or not, for each block of one recording, worked out on a thread of its own.
    voice[i] is the chance for block i (30 ms); -1 until it is known."""
    def __init__(self):
        self.q, self.ok, self.v = queue.Queue(), False, None
        m = load()
        if m:
            try: self.v = lib.vad_new(m[0].OrtGetApiBase(), m[1], len(m[1])); self.ok = bool(self.v)
            except OSError: self.ok = False
        self.lock = threading.Lock(); self.reset()
        if self.ok: threading.Thread(target=self.run, daemon=True, name="arvox-voice").start()

    def reset(self):
        """A new recording. Old blocks still in the queue are not counted."""
        with self.lock:
            self.gen = getattr(self, "gen", 0) + 1; self.voice, self.pending, self.at, self.done_blocks = [], b"", 0, 0
            self.steps = self.speech = 0; self.first = self.last = -1; self.out = None
            if self.ok: lib.vad_reset(self.v)

    def add(self, raw):
        """Called by the microphone for every block. Never waits."""
        with self.lock: self.voice.append(-1.0); gen = self.gen
        if self.ok: self.q.put((gen, raw))

    def run(self):
        while True:
            gen, raw = self.q.get()
            if gen is None: return
            with self.lock:
                if gen != self.gen: continue
                self.pending += raw; self.done_blocks += 1
                while len(self.pending) >= STEP * 2:
                    step, self.pending = self.pending[:STEP * 2], self.pending[STEP * 2:]
                    p = lib.vad_step(self.v, step)
                    if p < 0: self.ok = False; return
                    a, b = self.at * STEP // BLOCK, ((self.at + 1) * STEP - 1) // BLOCK      # the 30 ms blocks this 32 ms step covers
                    out = getattr(self, "out", None)
                    for i in range(a, min(b + 1, len(self.voice))):
                        self.voice[i] = max(self.voice[i], p)
                        if out is not None and i < len(out): out[i] = max(out[i], 1.0) if self.voice[i] > SPEECH else 0.0     # live mode and the voice filter see speech, not noise
                    self.at += 1; self.steps += 1
                    if p > SPEECH:
                        self.speech += 1; self.last = b
                        if self.first < 0: self.first = a

    def caught_up(self, wait=.15):
        """Waits until every block so far was looked at (it takes well under a millisecond each). False when it lags."""
        end = time.time() + wait
        while time.time() < end:
            with self.lock:
                if self.done_blocks >= len(self.voice) - 1 and self.q.empty(): return True
            time.sleep(.003)
        return False

    def spoke(self): return self.speech >= 6                                          # about 0.2 seconds of speech
    def silence(self, blocks_now):
        """Seconds since the last speech, by the model."""
        return (blocks_now - 1 - self.last) * BLOCK / RATE if self.last >= 0 else blocks_now * BLOCK / RATE

    def close(self):
        if self.ok: self.q.put((None, None))
        try:
            if self.v: lib.vad_free(self.v); self.v = None
        except OSError: pass


# ---------------------------------------------------------------- which microphone Windows uses now
def default_mic_id():
    """The id of Windows' default microphone, through Windows' own audio interface. "" when it cannot be asked."""
    if os.name != "nt": return ""
    ole = ctypes.WinDLL("ole32"); P = ctypes.c_void_p
    def guid(s): g = (ctypes.c_byte * 16)(); ole.CLSIDFromString(ctypes.c_wchar_p(s), g); return g

    def call(thing, place, *args):
        table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        return ctypes.WINFUNCTYPE(ctypes.c_long, P, *[type(a) for a in args])(table[place])(thing, *args)
    started = ole.CoInitializeEx(None, 0) >= 0
    enum, dev, text = P(), P(), ctypes.c_wchar_p()
    try:
        ole.CoCreateInstance.argtypes = [P, P, ctypes.c_ulong, P, P]
        if ole.CoCreateInstance(guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), None, 1, guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}"), ctypes.byref(enum)) or not enum.value: return ""
        if call(enum, 4, ctypes.c_int(1), ctypes.c_int(0), ctypes.byref(dev)) or not dev.value: return ""        # GetDefaultAudioEndpoint(capture, console)
        if call(dev, 5, ctypes.byref(text)) or not text.value: return ""                                         # GetId
        out = text.value; ole.CoTaskMemFree(text)
        return out
    except Exception: return ""
    finally:
        for x in (dev, enum):
            if x.value: call(x, 2)
        if started: ole.CoUninitialize()


last_health = {}                                        # the last recording: seconds, level, silent or clipped parts, dropped blocks
known = {"id": None}
open_streams = [0]
refresh_lock = threading.Lock()


def mic_changed():
    """True when Windows' default microphone is not the one the sound library knew when it started."""
    now = default_mic_id()
    if not now: return False
    if known["id"] is None: known["id"] = now; return False
    return now != known["id"]


def refresh():
    """Lets the sound library see the new default microphone. Only when no microphone is open. True when it was done."""
    with refresh_lock:
        if open_streams[0] > 0: return False
        try:
            import sounddevice as sd
            sd._terminate(); sd._initialize()
            known["id"] = default_mic_id() or known["id"]
            return True
        except Exception: return False
