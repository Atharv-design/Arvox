"""Seeing the screen, on this PC only.

When an app does not tell Windows the names of its buttons (games, canvas apps, some Flutter and older apps), Arvox looks at a
picture of that window and reads its words with Windows' own text reader (Windows.Media.Ocr), which works offline. The picture is
written to a temporary file only for the reader, and deleted at once. Neither the picture nor the words read from it are sent to any
AI or anywhere else: they are used here, to find what to click and to see whether something changed.

- read(window): the lines of text in the window, with where each word is
- find(window, words): the place of those words on the screen
- clickables(window): words and compact shapes (icons, buttons) that can be numbered and pressed
- snapshot(window) and changed(a, b): a small grey copy of the window, and how much of it changed and where
The pixel work is in sight.c (sight.dll), so it is fast."""
import base64
import ctypes
import json
import os
import queue
import re
import subprocess
import tempfile
import threading
import time

WIN = os.name == "nt"
HERE = os.path.dirname(os.path.abspath(__file__))
lib = None


def sight():
    """The small C library that counts pixels."""
    global lib
    if lib is None:
        for name in ("sight.dll", "sight.so"):
            path = os.path.join(HERE, name)
            if os.path.exists(path):
                try:
                    lib = ctypes.CDLL(path)
                    lib.gdiff.restype = ctypes.c_double
                    break
                except OSError: continue
        if lib is None: lib = False
    return lib or None


class Shot:
    """A picture of a part of the screen: BGRA pixels, top row first. x and y are where it is on the screen."""
    def __init__(self, x, y, w, h, data): self.x, self.y, self.w, self.h, self.data = x, y, w, h, data


def rect_of(window):
    if not WIN: return None
    from ctypes import wintypes
    r = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(wintypes.HWND(window), ctypes.byref(r)): return None
    return r.left, r.top, r.right, r.bottom


def capture(box):
    """The pixels of a part of the screen, as the user sees it. None when it cannot be taken."""
    if not WIN or not box: return None
    x, y, x2, y2 = box; w, h = x2 - x, y2 - y
    if w < 8 or h < 8 or w * h > 40_000_000: return None
    from ctypes import wintypes
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    u.GetDC.restype = wintypes.HDC; g.CreateCompatibleDC.restype = wintypes.HDC; g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    g.SelectObject.restype = wintypes.HGDIOBJ
    screen_dc = u.GetDC(None); mem = g.CreateCompatibleDC(screen_dc); bmp = g.CreateCompatibleBitmap(screen_dc, w, h)
    try:
        old = g.SelectObject(mem, bmp)
        g.BitBlt(mem, 0, 0, w, h, screen_dc, x, y, 0x00CC0020 | 0x40000000)        # SRCCOPY | CAPTUREBLT
        g.SelectObject(mem, old)

        class Header(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("w", wintypes.LONG), ("h", wintypes.LONG), ("planes", wintypes.WORD), ("bits", wintypes.WORD),
                        ("comp", wintypes.DWORD), ("img", wintypes.DWORD), ("xp", wintypes.LONG), ("yp", wintypes.LONG), ("used", wintypes.DWORD), ("imp", wintypes.DWORD)]
        head = Header(ctypes.sizeof(Header), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)       # a negative height: top row first
        buf = ctypes.create_string_buffer(w * h * 4)
        if not g.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(head), 0): return None
        return Shot(x, y, w, h, buf.raw)
    finally:
        g.DeleteObject(bmp); g.DeleteDC(mem); u.ReleaseDC(None, screen_dc)


def write_bmp(path, shot):
    """A 32-bit picture file for the text reader."""
    import struct
    size = len(shot.data)
    with open(path, "wb") as f:
        f.write(b"BM" + struct.pack("<IHHI", 54 + size, 0, 0, 54))
        f.write(struct.pack("<IiiHHIIiiII", 40, shot.w, -shot.h, 1, 32, 0, size, 2835, 2835, 0, 0))
        f.write(shot.data)


# ---------------------------------------------------------------- reading words: Windows' own offline text reader
READER = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$as = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait($op, [Type]$t) { $task = $as.MakeGenericMethod($t).Invoke($null, @($op)); $null = $task.Wait(-1); $task.Result }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($engine -eq $null) { [Console]::Out.WriteLine('{"ok":0,"why":"no reader"}') }
else { [Console]::Out.WriteLine('{"ok":1,"ready":1}') }
[Console]::Out.Flush()
while (($path = [Console]::In.ReadLine()) -ne $null) {
  try {
    $file = Wait ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
    $stream = Wait ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Wait ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Wait ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Wait ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $stream.Dispose()
    $out = New-Object System.Text.StringBuilder
    $null = $out.Append('{"ok":1,"lines":[')
    $first = $true
    foreach ($line in $result.Lines) {
      if (-not $first) { $null = $out.Append(',') }; $first = $false
      $null = $out.Append('[')
      $fw = $true
      foreach ($word in $line.Words) {
        if (-not $fw) { $null = $out.Append(',') }; $fw = $false
        $r = $word.BoundingRect
        $null = $out.Append('[' + (ConvertTo-Json -Compress $word.Text) + ',' + [int]$r.X + ',' + [int]$r.Y + ',' + [int]$r.Width + ',' + [int]$r.Height + ']')
      }
      $null = $out.Append(']')
    }
    $null = $out.Append(']}')
    [Console]::Out.WriteLine($out.ToString())
  } catch { [Console]::Out.WriteLine('{"ok":0}') }
  [Console]::Out.Flush()
}
"""


class Reader:
    """One PowerShell that keeps Windows' text reader open, so only the first reading is slow."""
    def __init__(self): self.proc, self.out, self.lock, self.ok, self.failed = None, queue.Queue(), threading.Lock(), None, 0.0

    def start(self):
        if self.proc and self.proc.poll() is None and self.ok: return True
        if self.ok is False and time.time() - self.failed < 600: return False          # not on this PC: not tried again for ten minutes
        code = base64.b64encode(READER.encode("utf-16-le")).decode()
        try:
            self.proc = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", code],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000, text=True, encoding="utf-8")
        except OSError: self.ok, self.failed = False, time.time(); return False
        threading.Thread(target=self.pump, daemon=True).start()
        try: first = json.loads(self.out.get(timeout=10))
        except (queue.Empty, ValueError): first = {}
        self.ok = bool(first.get("ok"))
        if not self.ok:
            self.failed = time.time()
            try: self.proc.kill()
            except OSError: pass
        return self.ok

    def pump(self):
        for line in self.proc.stdout: self.out.put(line.strip())

    def read(self, path, wait=8):
        with self.lock:
            if not self.start(): return None
            while not self.out.empty(): self.out.get_nowait()
            try:
                self.proc.stdin.write(path + "\n"); self.proc.stdin.flush()
                got = json.loads(self.out.get(timeout=wait))
            except (OSError, queue.Empty, ValueError): return None
        return got.get("lines") if got.get("ok") else None


reader = Reader()


class Seen:
    """A word, a line or a shape found in a picture of the screen. It behaves like a control found through Windows."""
    def __init__(self, name, box, kind="seen text", window=0):
        self.name, self.box, self.kind, self.window = name, box, kind, window
        self.help, self.hint, self.value, self.state, self.secret, self.press, self.off = "", "", "", "", False, None, False

    def middle(self): return (self.box[0] + self.box[2]) // 2, (self.box[1] + self.box[3]) // 2


def parse(lines, at=(0, 0)):
    """The reader's answer as lines: [(line text, box, [(word, box), ...]), ...], in screen places."""
    out = []
    for line in lines or []:
        words = []
        for item in line if isinstance(line, list) else []:
            try:
                text, x, y, w, h = item; words.append((str(text), (at[0] + int(x), at[1] + int(y), at[0] + int(x) + int(w), at[1] + int(y) + int(h))))
            except (TypeError, ValueError): continue
        if words:
            box = (min(b[0] for _, b in words), min(b[1] for _, b in words), max(b[2] for _, b in words), max(b[3] for _, b in words))
            out.append((" ".join(t for t, _ in words), box, words))
    return out


def read(window, box=None):
    """The text of a window, read from a picture of it. [] when nothing could be read. The picture is deleted at once."""
    box = box or rect_of(window); shot = capture(box)
    if not shot: return []
    path = os.path.join(tempfile.gettempdir(), f"arvox-see-{os.getpid()}-{int(time.time() * 1000) % 100000}.bmp")
    try:
        write_bmp(path, shot)
        return not_ours(parse(reader.read(path), (shot.x, shot.y)))
    finally:
        try: os.remove(path)
        except OSError: pass


def not_ours(lines):
    """Lines read from a picture, without any that stand on Arvox's own tab or pointer word (0.47.0)."""
    try:
        import ghost; ours = ghost.mine()
    except Exception: ours = []
    if not ours: return lines
    return [x for x in lines if not any(x[1][0] < o[2] and o[0] < x[1][2] and x[1][1] < o[3] and o[1] < x[1][3] for o in ours)]


def flat(text): return re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split()


def find_in(lines, want):
    """Where the words wanted stand, in lines that were read: a whole phrase in one line first, then the closest line."""
    w = flat(want)
    if not w: return None
    for text, box, words in lines:
        tokens = [flat(t) for t, _ in words]; joined = [x for t in tokens for x in t]
        for i in range(len(words)):                                              # the words, one after another, in this line
            got, j, k = [], i, 0
            while j < len(words) and k < len(w):
                parts = flat(words[j][0])
                if not parts or parts[0] != w[k]: break
                got.append(words[j][1]); k += len(parts); j += 1
            if k >= len(w):
                bx = (min(b[0] for b in got), min(b[1] for b in got), max(b[2] for b in got), max(b[3] for b in got))
                return Seen(" ".join(words[x][0] for x in range(i, j)), bx)
    import difflib
    best = max(lines, key=lambda l: difflib.SequenceMatcher(None, " ".join(flat(l[0])), " ".join(w)).ratio(), default=None)
    if best and difflib.SequenceMatcher(None, " ".join(flat(best[0])), " ".join(w)).ratio() >= .8: return Seen(best[0], best[1])
    return None


def find(window, want):
    """The words on the screen, read from a picture of the window, or None."""
    got = find_in(read(window), want)
    if got: got.window = window
    return got


# ---------------------------------------------------------------- shapes and changes
SCALE = 2


def small(shot, f=SCALE):
    lib_ = sight()
    if not lib_ or not shot: return None
    w, h = shot.w // f, shot.h // f; out = ctypes.create_string_buffer(w * h)
    lib_.shrink(shot.data, shot.w, shot.h, shot.w * 4, f, out)
    return (w, h, out.raw, shot.x, shot.y, f)


def shapes(shot, most=80):
    """Boxes of compact shapes with clear edges: icons and buttons, on the screen."""
    s = small(shot); lib_ = sight()
    if not s or not lib_: return []
    w, h, grey, x, y, f = s; boxes = (ctypes.c_int * (most * 4))()
    n = lib_.blobs(grey, w, h, 60, 6, 40, boxes, most)
    return [(x + boxes[i * 4] * f, y + boxes[i * 4 + 1] * f, x + boxes[i * 4 + 2] * f, y + boxes[i * 4 + 3] * f) for i in range(n)]


def clickables(window, most=60):
    """What can be numbered in a window that names nothing to Windows: its lines of text, and icons and buttons that have no text."""
    box = rect_of(window); shot = capture(box)
    if not shot: return []
    lines = read(window, box)
    try:
        import ghost; ours = ghost.mine()                                        # Arvox's own tab and pointer word are never controls
    except Exception: ours = []
    inside = lambda b: any(b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3] for o in ours)
    lines = [x for x in lines if not inside(x[1])]
    out = [Seen(t, b, "seen text", window) for t, b, _ in lines if len(t.strip()) > 1][:most]
    taken = [s.box for s in out]
    for b in shapes(shot):
        if inside(b) or any(b[0] < t[2] and t[0] < b[2] and b[1] < t[3] and t[1] < b[3] for t in taken): continue
        out.append(Seen("", b, "seen shape", window)); taken.append(b)
        if len(out) >= most: break
    return sorted(out, key=lambda s: ((s.box[1] + s.box[3]) // 2 // 14, s.box[0]))


def snapshot(window):
    """A small grey copy of the window, to see later whether it changed. Kept in memory only."""
    return small(capture(rect_of(window)), 4)


def changed(a, b, thr=24):
    """How much of the window changed between two snapshots (0 to 1), and where, on the screen. (0, None) when unknown.
    A blinking text cursor alone is too small to count: fewer than ten small pixels are taken as no change."""
    lib_ = sight()
    if not a or not b or not lib_ or a[:2] != b[:2]: return 0.0, None
    w, h = a[0], a[1]; box = (ctypes.c_int * 4)()
    part = lib_.gdiff(a[2], b[2], w, h, thr, box)
    if part * w * h < 10: return 0.0, None
    f, x, y = a[5], a[3], a[4]
    return part, (x + box[0] * f, y + box[1] * f, x + box[2] * f, y + box[3] * f)


def tap_seen(want, window, click, n=0):
    """Presses words read on the screen: found in a fresh picture, so a moved layout is taken into account. Returns the words pressed,
    or "" when they are not there. Whether the window then changed is checked too."""
    before = snapshot(window)
    got = find(window, want)
    if not got: return ""
    click(got)
    time.sleep(.5)
    part, _ = changed(before, snapshot(window))
    return got.name + ("" if part > 0 or before is None else " [nothing changed on the screen]")
