"""Microphone: opens only while it is needed, keeps audio in memory only."""
import math
import time
from array import array

import sounddevice as sd

RATE = 16000
BLOCK = 480            # 30 ms


class Recorder:
    def __init__(self):
        self.level, self.speaking, self.live = 0.0, False, False

    def start(self):
        self.data, self.heard, self.last, self.floor = [], 0, 0, None
        self.level, self.speaking, self.live = 0.0, False, False
        self.stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", latency="low",
                                        blocksize=BLOCK, callback=self._block)
        self.stream.start()

    def _block(self, raw, frames, when, status):
        raw = bytes(raw)
        self.data.append(raw)
        self.live = True
        s = array("h", raw)
        rms = math.sqrt(sum(v * v for v in s) / max(1, len(s)))
        if self.floor is None: self.floor = min(rms, 400)
        self.floor = rms if rms < self.floor else self.floor * 1.003
        self.speaking = rms > max(130, self.floor * 2.5)
        if self.speaking: self.heard += 1; self.last = len(self.data)
        self.level = min(1.0, rms / 3500) if self.speaking else 0.0

    def silence(self):
        """Seconds since the last voice."""
        return (len(self.data) - self.last) * BLOCK / RATE

    def so_far(self): return louder(b"".join(list(self.data)))

    def finish_word(self, limit=.2):
        """Keeps the last syllable when the key is let go early. Returns at once if the voice already stopped."""
        end = time.time() + limit
        while time.time() < end and self.silence() < .15: time.sleep(.01)

    def stop(self):
        try:
            self.stream.stop(); self.stream.close()
        finally:
            self.level, self.speaking, self.live = 0.0, False, False
        return louder(b"".join(self.data)), self.heard >= 5      # at least 150 ms of voice


def louder(pcm):
    """Quiet microphones are misheard more often, so soft speech is turned up before sending."""
    s = array("h", pcm)
    peak = max(max(s, default=0), -min(s, default=0))
    if not 200 < peak < 12000: return pcm
    gain = min(8.0, 20000 / peak)
    return array("h", [int(v * gain) for v in s]).tobytes()
