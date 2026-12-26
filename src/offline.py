"""Basic commands without internet: Windows' own offline speech recognizer (System.Speech), listening only for a fixed list.

When speech cannot be turned into text because the internet or every provider is gone, the same recording is given to the recognizer
on this PC with a small grammar: open or close a known app, scroll, tabs, back, refresh, media keys, show numbers, a number, stop. What it
hears is one of these phrases or nothing, and it goes on as if it had been typed. The recording is written to a temporary file for the
recognizer and deleted at once. English phrases only, because Windows' offline recognizer is English."""
import base64
import json
import os
import queue
import subprocess
import tempfile
import threading
import time

APPS = ["chrome", "edge", "firefox", "notepad", "calculator", "paint", "word", "excel", "powerpoint", "file explorer", "settings", "whatsapp", "spotify", "vs code", "youtube", "gmail"]
FIXED = ["scroll down", "scroll up", "new tab", "close tab", "next tab", "previous tab", "go back", "go forward", "refresh", "volume up", "volume down", "mute",
         "pause", "play", "next song", "skip ad", "show numbers", "hide numbers", "stop", "minimize", "maximize", "close window", "undo", "redo", "select all",
         "copy", "paste", "press enter", "press tab", "press escape", "page down", "page up"]
NUMBERS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
           "seventeen", "eighteen", "nineteen", "twenty"]


def phrases():
    """Every phrase the offline recognizer listens for."""
    import instant
    return FIXED + [p for p in instant.HOT if p not in FIXED] + [f"open {a}" for a in APPS] + [f"close {a}" for a in APPS] + [f"number {n}" for n in NUMBERS] + [f"press {n}" for n in NUMBERS]


HEARER = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$culture = New-Object System.Globalization.CultureInfo('en-US')
try { $engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine($culture) } catch { $engine = $null }
if ($engine -eq $null) { foreach ($i in [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()) { if ($i.Culture.TwoLetterISOLanguageName -eq 'en') { try { $culture = $i.Culture; $engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine($i); break } catch { } } } }
if ($engine -eq $null) { [Console]::Out.WriteLine('{"ok":0,"why":"no recognizer"}'); [Console]::Out.Flush(); exit }
$choices = New-Object System.Speech.Recognition.Choices
foreach ($p in (PHRASES)) { $choices.Add($p) }
$builder = New-Object System.Speech.Recognition.GrammarBuilder($choices); $builder.Culture = $culture
$engine.LoadGrammar((New-Object System.Speech.Recognition.Grammar($builder)))
[Console]::Out.WriteLine('{"ok":1,"ready":1}'); [Console]::Out.Flush()
while (($path = [Console]::In.ReadLine()) -ne $null) {
  try {
    $engine.SetInputToWaveFile($path)
    $r = $engine.Recognize()
    $engine.SetInputToNull()
    if ($r -eq $null) { [Console]::Out.WriteLine('{"ok":1,"text":""}') }
    else { [Console]::Out.WriteLine('{"ok":1,"text":' + (ConvertTo-Json -Compress $r.Text) + ',"sure":' + [string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0:0.00}', $r.Confidence) + '}') }
  } catch { [Console]::Out.WriteLine('{"ok":0}') }
  [Console]::Out.Flush()
}
"""


class Hearer:
    """One hidden PowerShell that keeps the offline recognizer and its grammar loaded."""
    def __init__(self): self.proc, self.out, self.lock, self.ok, self.failed = None, queue.Queue(), threading.Lock(), None, 0.0

    def script(self): return HEARER.replace("(PHRASES)", "@(" + ",".join("'" + p.replace("'", "") + "'" for p in phrases()) + ")")

    def start(self):
        if self.proc and self.proc.poll() is None and self.ok: return True
        if self.ok is False and time.time() - self.failed < 600: return False
        if os.name != "nt": self.ok, self.failed = False, time.time(); return False
        code = base64.b64encode(self.script().encode("utf-16-le")).decode()
        try:
            self.proc = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", code], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000, text=True, encoding="utf-8")
        except OSError: self.ok, self.failed = False, time.time(); return False
        threading.Thread(target=lambda: [self.out.put(line.strip()) for line in self.proc.stdout], daemon=True).start()
        try: first = json.loads(self.out.get(timeout=10))
        except (queue.Empty, ValueError): first = {}
        self.ok = bool(first.get("ok"))
        if not self.ok:
            self.failed = time.time()
            try: self.proc.kill()
            except OSError: pass
        return self.ok

    def hear(self, wav_path, wait=6):
        with self.lock:
            if not self.start(): return None
            while not self.out.empty(): self.out.get_nowait()
            try:
                self.proc.stdin.write(wav_path + "\n"); self.proc.stdin.flush()
                got = json.loads(self.out.get(timeout=wait))
            except (OSError, queue.Empty, ValueError): return None
        return got if got.get("ok") else None


hearer = Hearer()


def wav(pcm, rate=16000):
    import struct
    return b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm


def command(pcm, least=.6):
    """The fixed phrase heard in a recording (16 kHz, 16-bit mono), or "" when none was heard clearly. On this PC only."""
    if not pcm: return ""
    path = os.path.join(tempfile.gettempdir(), f"arvox-hear-{os.getpid()}-{int(time.time() * 1000) % 100000}.wav")
    try:
        with open(path, "wb") as f: f.write(wav(pcm))
        got = hearer.hear(path)
    finally:
        try: os.remove(path)
        except OSError: pass
    if not got or not got.get("text"): return ""
    return got["text"] if float(got.get("sure", 0)) >= least else ""


def heard(pcm):
    """(phrase, how sure 0-1) for the fast lane, or None. Same ear as command(), with its confidence."""
    if not pcm: return None
    path = os.path.join(tempfile.gettempdir(), f"arvox-fast-{os.getpid()}-{int(time.time() * 1000) % 100000}.wav")
    try:
        with open(path, "wb") as f: f.write(wav(pcm))
        got = hearer.hear(path, wait=3)
    finally:
        try: os.remove(path)
        except OSError: pass
    if not got or not got.get("text"): return None
    return got["text"], float(got.get("sure", 0))


def as_order(text):
    """The phrase in the words Arvox's commands already understand."""
    t = text.lower().strip()
    for i, n in enumerate(NUMBERS, 1):
        if t in (f"number {n}", f"press {n}"): return f"{i} dabao"
    return {"close window": "close this window", "press enter": "enter dabao", "press tab": "tab dabao", "press escape": "escape dabao"}.get(t, t)
