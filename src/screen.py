"""What is open right now: windows, browsers and their current tab. Reads window titles only, never page content."""
import ctypes
import os
import re
import sys
import time

WIN = sys.platform == "win32"
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe", "thorium.exe", "firefox.exe"}
if WIN:
    from ctypes import wintypes as w
    USER, KERNEL = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    USER.GetForegroundWindow.restype = w.HWND
    for f in ("GetWindowTextLengthW", "IsWindowVisible", "IsIconic", "SetForegroundWindow"): getattr(USER, f).argtypes = [w.HWND]
    USER.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    USER.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    USER.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    KERNEL.OpenProcess.argtypes, KERNEL.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
    KERNEL.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    KERNEL.CloseHandle.argtypes = [w.HANDLE]
    EACH = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    USER.EnumWindows.argtypes = [EACH, w.LPARAM]

    class Key(ctypes.Structure):
        _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]

    class Input(ctypes.Structure):
        class Any(ctypes.Union):
            _fields_ = [("key", Key), ("room", ctypes.c_byte * (32 if ctypes.sizeof(ctypes.c_void_p) == 8 else 24))]
        _anonymous_ = ("any",)
        _fields_ = [("type", w.DWORD), ("any", Any)]
    USER.SendInput.argtypes = [w.UINT, ctypes.POINTER(Input), ctypes.c_int]


# ---------------------------------------------------------------- windows
def front(): return (USER.GetForegroundWindow() or 0) if WIN else 0


def title(window):
    size = USER.GetWindowTextLengthW(window) + 1
    text = ctypes.create_unicode_buffer(size); USER.GetWindowTextW(window, text, size)
    return text.value


def program_of(window):
    """The program that owns a window, for example chrome.exe."""
    pid = w.DWORD(); USER.GetWindowThreadProcessId(window, ctypes.byref(pid))
    process = KERNEL.OpenProcess(0x1000, False, pid.value)
    if not process: return ""
    try:
        size = w.DWORD(1024); path = ctypes.create_unicode_buffer(1024)
        return os.path.basename(path.value).lower() if KERNEL.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)) else ""
    finally: KERNEL.CloseHandle(process)


def windows():
    """Every visible window with a title, the front one first."""
    out = []

    def add(window, _):
        if USER.IsWindowVisible(window) and USER.GetWindowTextLengthW(window): out.append(window)
        return True
    if WIN: USER.EnumWindows(EACH(add), 0)
    return out


def browser():
    """The browser window a command means: the one in front, otherwise the last used Chrome. 0 when there is none."""
    now = front()
    if now and program_of(now) in BROWSERS: return now
    return next((x for x in windows() if program_of(x) == "chrome.exe"), 0)


def bring(window):
    """Brings a window to the front. True only when it really got there."""
    if front() == window: return True
    if USER.IsIconic(window): USER.ShowWindow(window, 9)
    USER.SetForegroundWindow(window)
    end = time.time() + .6
    while time.time() < end:
        if front() == window: return True
        time.sleep(.01)
    return False


# ---------------------------------------------------------------- the current tab
def tab(text):
    """What the current tab shows, judged by the window title: youtube, google, new or other."""
    page = re.sub(r"\s+[-\u2013\u2014]\s+(Google Chrome|Brave|Opera|Vivaldi|Thorium|Mozilla Firefox|(\S+ [-\u2013] )?Microsoft\W*Edge).*$", "", text)
    if re.search(r"(^|[-\u2013] |\) )YouTube( Music)?$", page): return "youtube"
    if re.search(r"(^Google|[-\u2013] Google Search)$", page): return "google"
    if re.fullmatch(r"(New [Tt]ab|New private tab|Start Page|Speed Dial|Untitled|about:blank|Mozilla Firefox|Google Chrome|)", page): return "new"
    return "other"


def showing():
    """The site in front of the user, so a command can be as short as a name. Empty when no browser is in front."""
    now = front()
    if not now or program_of(now) not in BROWSERS: return ""
    return {"youtube": "YouTube", "google": "Google"}.get(tab(title(now)), "")


def same_tab(kind, url):
    """True when opening url in the current tab loses nothing. Someone's half-written mail or form is never replaced."""
    return kind in ("new", "google") or (kind == "youtube" and bool(re.match(r"https://(www\.)?youtube\.com(/|$)", url)))


# ---------------------------------------------------------------- keys
def send(*keys):
    """Presses keys in one go. Each is (key code, letter, up)."""
    all_ = (Input * len(keys))()
    for i, (vk, letter, up) in zip(all_, keys): i.type = 1; i.key = Key(vk, letter, (4 if letter else 0) | (2 if up else 0), 0, 0)
    USER.SendInput(len(keys), all_, ctypes.sizeof(Input))


def go(window, url):
    """Opens url in the window's current tab, through its address bar. False when the window did not come to the front."""
    if not bring(window): return False
    send((0x11, 0, 0), (0x4C, 0, 0), (0x4C, 0, 1), (0x11, 0, 1)); time.sleep(.09)          # Ctrl + L
    if front() != window: return False
    send(*[(0, ord(c), up) for c in url for up in (0, 1)],                                  # letters, not keys: Caps Lock cannot change them
         (0x2E, 0, 0), (0x2E, 0, 1), (0x0D, 0, 0), (0x0D, 0, 1))                            # Delete drops the browser's own guess
    return True
