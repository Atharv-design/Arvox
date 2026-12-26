"""How the PC and Arvox are doing: CPU, memory, disk, Arvox's own use, the microphone, the internet and the AI providers.

Everything is measured on this PC with Windows' own counters. Nothing is sent anywhere. Logs and the diagnostic report pass through
redact() first, so e-mail addresses, phone and card numbers, keys and the Windows user name never appear in them."""
import ctypes
import json
import os
import re
import sys
import threading
import time

WIN = os.name == "nt"
FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox")


# ---------------------------------------------------------------- keeping private things out of logs
SECRETS = [
    (re.compile(r"\b(gsk_|sk-|sk_|AIza|nvapi-|hf_|ghp_|xox[bp]-)[A-Za-z0-9_\-]{8,}"), "[key]"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "[email]"),
    (re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"), "[number]"),
    (re.compile(r"(?<!\d)(?:\+?91[ -]?)?[6-9]\d{9}(?!\d)"), "[phone]"),
    (re.compile(r"(?i)([?&](?:token|key|code|password|pass|auth|session|sig)[^=&\s]*=)[^&\s]+"), r"\1[hidden]"),
    (re.compile(r"(?i)(password|passwd|pin|otp)(\s*[:=]\s*)\S+"), r"\1\2[hidden]"),
]


def redact(text):
    """The text with keys, e-mail addresses, long numbers, phone numbers, secrets in web addresses and the user's folder name taken out."""
    if not text: return text
    out = str(text)
    for pattern, put in SECRETS: out = pattern.sub(put, out)
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    out = re.sub(r"(?i)([\\/](?:Users|home)[\\/])[^\\/\s\"']+", r"\1[you]", out)
    if len(user) > 2: out = re.sub(rf"(?i)\b{re.escape(user)}\b", "[you]", out)
    return out


# ---------------------------------------------------------------- the PC
def _ft(ft): return (ft.dwHighDateTime << 32 | ft.dwLowDateTime) / 1e7


def cpu_times():
    if not WIN: return None
    from ctypes import wintypes
    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)): return None
    return _ft(idle), _ft(kernel) + _ft(user)


def cpu_percent(wait=.5):
    """How busy the processor is, 0 to 100, measured over a short moment."""
    a = cpu_times()
    if not a: return None
    time.sleep(wait); b = cpu_times()
    total = b[1] - a[1]; idle = b[0] - a[0]
    return round(100 * (1 - idle / total), 1) if total > 0 else None


def memory():
    """(used percent, used GB, total GB) of the PC's memory."""
    if not WIN: return None

    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("pt", ctypes.c_ulonglong),
                    ("pf", ctypes.c_ulonglong), ("vt", ctypes.c_ulonglong), ("vf", ctypes.c_ulonglong), ("ve", ctypes.c_ulonglong)]
    s = Status(); s.size = ctypes.sizeof(Status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)): return None
    gb = 1024 ** 3
    return s.load, round((s.total - s.free) / gb, 1), round(s.total / gb, 1)


def disk(path=None):
    """(free percent, free GB, total GB) of the drive Windows is on."""
    import shutil
    try:
        u = shutil.disk_usage(path or os.environ.get("SystemDrive", "C:") + "\\" if WIN else "/")
        return round(100 * u.free / u.total, 1), round(u.free / 1024 ** 3, 1), round(u.total / 1024 ** 3, 1)
    except OSError: return None


# ---------------------------------------------------------------- Arvox itself
def own_memory_mb():
    """How much memory Arvox uses now (working set), in MB."""
    if WIN:
        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong), ("peak", ctypes.c_size_t), ("ws", ctypes.c_size_t), ("a", ctypes.c_size_t), ("b", ctypes.c_size_t),
                        ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("pagefile", ctypes.c_size_t), ("peakpage", ctypes.c_size_t)]
        c = Counters(); c.cb = ctypes.sizeof(Counters)
        k = ctypes.windll.kernel32; k.GetCurrentProcess.restype = ctypes.c_void_p
        try:
            if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.byref(c), c.cb): return round(c.ws / 1024 ** 2, 1)
        except (OSError, AttributeError): pass
        return None
    try:
        with open("/proc/self/statm") as f: return round(int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1024 ** 2, 1)
    except (OSError, ValueError): return None


def own_cpu_seconds():
    t = os.times(); return t.user + t.system


class Watch:
    """Arvox's own memory over time, to notice a slow leak: a rise of more than 150 MB over an hour that keeps going up."""
    def __init__(self, every=300, keep=24): self.every, self.keep, self.rows, self.told = every, keep, [], 0.0

    def add(self, mb, at=None):
        if mb is None: return
        self.rows.append((at or time.time(), mb)); del self.rows[:-self.keep]

    def leaking(self):
        if len(self.rows) < 8: return False
        first, last = self.rows[0], self.rows[-1]
        if last[0] - first[0] < 3000 or last[1] - first[1] < 150: return False
        ups = sum(1 for a, b in zip(self.rows, self.rows[1:]) if b[1] >= a[1] - 2)
        return ups >= len(self.rows) - 2                                      # it went up nearly every time, not once and back

    def summary(self):
        if not self.rows: return "not measured yet"
        span = (self.rows[-1][0] - self.rows[0][0]) / 60
        return f"{self.rows[-1][1]:.0f} MB now, {self.rows[-1][1] - self.rows[0][1]:+.0f} MB over {span:.0f} min" + (" - rising, possibly a leak" if self.leaking() else "")


watch = Watch()


# ---------------------------------------------------------------- what else runs
def top_processes(n=5, wait=1.0):
    """The programs using the most processor right now: [(name, percent)]."""
    if not WIN: return []
    from ctypes import wintypes
    k = ctypes.windll.kernel32

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_void_p), ("module", wintypes.DWORD),
                    ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("prio", ctypes.c_long), ("flags", wintypes.DWORD), ("exe", ctypes.c_wchar * 260)]
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p; k.OpenProcess.restype = ctypes.c_void_p

    def sample():
        snap = k.CreateToolhelp32Snapshot(2, 0); out = {}; e = Entry(); e.size = ctypes.sizeof(Entry)
        try:
            ok = k.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(e))
            while ok:
                h = k.OpenProcess(0x1000, False, e.pid)
                if h:
                    c, x, kt, ut = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
                    if k.GetProcessTimes(ctypes.c_void_p(h), ctypes.byref(c), ctypes.byref(x), ctypes.byref(kt), ctypes.byref(ut)): out[e.pid] = (e.exe, _ft(kt) + _ft(ut))
                    k.CloseHandle(ctypes.c_void_p(h))
                ok = k.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(e))
        finally: k.CloseHandle(ctypes.c_void_p(snap))
        return out
    a = sample(); t = time.time(); time.sleep(wait); b = sample(); span = (time.time() - t) * (os.cpu_count() or 1)
    use = {}
    for pid, (name, cpu) in b.items():
        if pid in a and name.lower() not in ("system idle process", "[system process]"): use[name] = use.get(name, 0) + max(0.0, cpu - a[pid][1])
    return [(name, round(100 * v / span, 1)) for name, v in sorted(use.items(), key=lambda x: -x[1])[:n]]


# ---------------------------------------------------------------- the microphone
def audio_check(seconds=1.5):
    """The microphones, the one in use, and how loud the room is when nobody speaks. Nothing is kept or sent."""
    out = {"devices": [], "default": "", "noise_db": None, "advice": ""}
    try:
        import sounddevice as sd
        devs = sd.query_devices(); default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
        out["devices"] = [d["name"] for d in devs if d.get("max_input_channels", 0) > 0][:8]
        if default_in is not None and default_in >= 0: out["default"] = devs[default_in]["name"]
        rec = sd.rec(int(16000 * seconds), samplerate=16000, channels=1, dtype="int16"); sd.wait()
        data = rec.reshape(-1).tolist() if hasattr(rec, "reshape") else list(rec)
    except Exception as e:
        out["advice"] = "No microphone could be opened. In Windows Settings, open Privacy, then Microphone, and allow desktop apps"
        return out
    out.update(level(data))
    try:
        import vad
        out["engine"] = "Silero voice detection" if vad.load() else "loudness only (voice model not found)"
        if vad.last_health: out["last"] = dict(vad.last_health)
        if vad.mic_changed(): out["advice"] += ". Windows has a new default microphone; Arvox switches to it after this"
    except Exception: pass
    return out


def level(samples):
    """dBFS of the room and of its loudest moment, and what that means."""
    import math
    if not samples: return {"noise_db": None, "advice": "Nothing was heard from the microphone"}
    rms = math.sqrt(sum(int(x) * int(x) for x in samples) / len(samples)) or 1; peak = max(abs(int(x)) for x in samples) or 1
    db, top = round(20 * math.log10(rms / 32768), 1), round(20 * math.log10(peak / 32768), 1)
    if top > -0.5: advice = "The microphone is too loud and clips. Lower its level in Windows sound settings"
    elif db > -35: advice = "The room is loud. Arvox's noise cleaning helps; a headset mic works best"
    elif db < -75: advice = "Almost silent. If you were speaking, the microphone may be muted or the wrong one"
    else: advice = "The room is quiet enough"
    return {"noise_db": db, "peak_db": top, "advice": advice}


# ---------------------------------------------------------------- internet and AI providers
def online():
    import socket
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53)):
        try: socket.create_connection((host, port), 2).close(); return True
        except OSError: continue
    return False


def providers_status(router, order):
    """Each AI provider with a key: does it answer, and how fast."""
    import ai
    out = []
    for p in order:
        url = ai.PROVIDERS.get(p, {}).get("url") or (router.custom_url() if hasattr(router, "custom_url") else "")
        key = router.get_key(p) if hasattr(router, "get_key") else ""
        if not url or not key: continue
        t = time.time()
        try: ai.call("GET", url + "/models", key, 6, listing=True); out.append((p, "ok", round(time.time() - t, 2)))
        except ai.Problem as e: out.append((p, {"key": "key not accepted", "limit": "free limit reached", "net": "no connection"}.get(e.kind, str(e)[:40]), None))
        except Exception as e: out.append((p, type(e).__name__, None))
    return out


# ---------------------------------------------------------------- crashes
def flag(): return os.path.join(FOLDER, "running.flag")


def started(version=""):
    """Notes that Arvox is running. True when the last run of the same version did not end cleanly (it crashed, or Windows stopped
    it). After an update the old version was closed by the installer, which is not a crash."""
    crashed = False
    try:
        with open(flag(), encoding="utf-8") as f: crashed = f.read().split("|")[-1].strip() == version
    except (OSError, ValueError): pass
    try:
        os.makedirs(FOLDER, exist_ok=True)
        with open(flag(), "w", encoding="utf-8") as f: f.write(f"{time.time()}|{version}")
    except OSError: pass
    return crashed


def stopped_cleanly():
    try: os.remove(flag())
    except OSError: pass


# ---------------------------------------------------------------- the report
def report(cfg=None, router=None, order=(), version=""):
    """A plain text report for finding a problem: versions, settings without keys, health, recent timings and the last error.
    Private things are taken out. It is written on this PC only."""
    import platform
    lines = [f"Arvox {version}", f"Windows {platform.version()} ({platform.machine()})", f"Python {sys.version.split()[0]}", time.strftime("Made %Y-%m-%d %H:%M"), ""]
    if cfg:
        safe = {k: v for k, v in cfg.items() if k in ("provider", "language", "style", "hotkey", "hey", "live", "only_me", "index", "files", "notify", "memory_mb", "a11y_contrast", "a11y_rate", "a11y_voice", "a11y_text")}
        lines += ["Settings: " + json.dumps(safe), ""]
    cpu, mem, dsk = cpu_percent(.3), memory(), disk()
    lines += [f"PC: processor {cpu}% busy, memory {mem[0]}% used ({mem[1]} of {mem[2]} GB)" if mem else f"PC: processor {cpu}%",
              f"Disk: {dsk[0]}% free ({dsk[1]} of {dsk[2]} GB)" if dsk else "Disk: unknown",
              f"Arvox: {own_memory_mb()} MB, {threading.active_count()} threads, {own_cpu_seconds():.0f} s of processor so far; {watch.summary()}",
              f"Internet: {'yes' if online() else 'no'}"]
    try:
        import instant
        lines.append("Speed: " + instant.summary().replace("\n", "; "))
    except Exception: pass
    if router and order:
        lines.append("Providers: " + ", ".join(f"{p} {s}" + (f" {t}s" if t else "") for p, s, t in providers_status(router, order)))
    try:
        with open(os.path.join(FOLDER, "engine.json"), encoding="utf-8") as f: rows = json.load(f)[-15:]
        lines += ["", "Last tasks (time, steps, AI calls, result):"] + [f"  {r.get('kind')} {r.get('seconds')}s steps={r.get('steps')} ai={r.get('ai')} {r.get('result', r.get('intent', ''))}" for r in rows]
    except (OSError, ValueError): pass
    try:
        with open(os.path.join(FOLDER, "error.txt"), encoding="utf-8") as f: lines += ["", "Last error:", f.read()[-3000:]]
    except OSError: lines += ["", "Last error: none"]
    return redact("\n".join(lines))


def save_report(text):
    """Writes the report to Documents\\Arvox report.txt and returns the path."""
    home = os.path.join(os.path.expanduser("~"), "Documents")
    os.makedirs(home, exist_ok=True)
    path = os.path.join(home, "Arvox report.txt")
    with open(path, "w", encoding="utf-8") as f: f.write(text)
    return path


def summary(router=None, order=()):
    """A short card about the PC and Arvox."""
    cpu, mem, dsk = cpu_percent(), memory(), disk()
    lines = []
    if cpu is not None: lines.append(f"Processor: {cpu}% busy")
    if mem: lines.append(f"Memory: {mem[0]}% used ({mem[1]} of {mem[2]} GB)")
    if dsk: lines.append(f"Disk: {dsk[1]} GB free of {dsk[2]} GB" + ("  - almost full" if dsk[0] < 8 else ""))
    lines.append(f"Arvox: {own_memory_mb()} MB of memory, {threading.active_count()} threads")
    lines.append("Internet: " + ("connected" if online() else "not connected"))
    heavy = [(n, p) for n, p in top_processes(3, .8) if p >= 1]
    if heavy: lines.append("Busiest now: " + ", ".join(f"{n} {p}%" for n, p in heavy))
    warn = [x for x in (mem and mem[0] > 90 and "Memory is almost full: close some apps",
                        dsk and dsk[0] < 8 and "The disk is almost full: free some space",
                        watch.leaking() and "Arvox's memory keeps growing: restart it once") if x]
    return "\n".join(lines + ([""] + warn if warn else []))
