# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""What is open right now: windows, browsers and their current tab. Reads window titles only, never page content."""
import ctypes
import os
import re
import sys
import threading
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
    class Thread(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("flags", w.DWORD)] + [(n, w.HWND) for n in ("active", "focus", "capture", "menu", "move", "caret")] \
            + [("place", w.RECT)]
    USER.GetGUIThreadInfo.argtypes = [w.DWORD, ctypes.POINTER(Thread)]
    USER.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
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


# ---------------------------------------------------------------- where the cursor is
BOXES, NOT_BOXES = {50004, 50003}, {50000, 50002, 50005, 50006, 50007, 50008, 50009, 50011, 50013, 50014, 50018, 50019, 50020, 50021, 50023, 50024, 50028, 50029}
PAGE = 50030                            # a web page in a browser, but the writing area in Word


def judge(kind, program, name, class_name, automation_id):
    """'box' for a place to write, 'address' for a browser's address bar, 'none' for anything else, '' when unsure."""
    browser_ = program in BROWSERS
    if browser_ and (automation_id == "urlbar-input" or "Omnibox" in class_name or name == "Address and search bar"): return "address"
    if kind in BOXES: return "box"
    if kind == PAGE: return "none" if browser_ else "box"
    return "none" if kind in NOT_BOXES else ""


def caret(window):
    """True when the window shows the blinking writing line that classic Windows programs use."""
    info = Thread(); info.size = ctypes.sizeof(Thread)
    if not USER.GetGUIThreadInfo(USER.GetWindowThreadProcessId(window, None), ctypes.byref(info)): return False
    name = ctypes.create_unicode_buffer(64)
    if info.focus: USER.GetClassNameW(info.focus, name, 64)
    return bool(info.caret) or bool(re.match(r"(?i)(rich)?edit|scintilla", name.value))


def focus():
    """Asks Windows which element has the keyboard. Reads what kind of element it is, never what is written in it."""
    if not WIN: return ""
    window = front(); program = program_of(window) if window else ""
    pid = w.DWORD(); USER.GetWindowThreadProcessId(window, ctypes.byref(pid))
    if pid.value == os.getpid(): return "box"                              # Arvox's own try-it box
    if program not in BROWSERS and caret(window): return "box"
    ole, held, P, R = ctypes.WinDLL("ole32"), [], ctypes.c_void_p, ctypes.c_long

    def call(thing, place, *args):
        """Calls one method of a Windows object by its place in the object's table."""
        table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        return ctypes.WINFUNCTYPE(R, P, *[type(a) if not hasattr(a, "_obj") else P for a in args])(table[place])(thing, *args)

    def text(thing, place):
        out = P()
        if call(thing, place, ctypes.byref(out)) or not out.value: return ""
        value = ctypes.wstring_at(out.value); free = ctypes.WinDLL("oleaut32").SysFreeString; free.argtypes = [P]; free(out)
        return value
    started = ole.CoInitializeEx(None, 0) >= 0
    try:
        def guid(s): g = (ctypes.c_byte * 16)(); ole.CLSIDFromString(ctypes.c_wchar_p(s), g); return g
        auto, item, kind = P(), P(), ctypes.c_int()
        ole.CoCreateInstance.argtypes = [P, P, w.DWORD, P, P]
        if ole.CoCreateInstance(guid("{ff48dba4-60ef-4201-aa87-54103eef594e}"), None, 1, guid("{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}"),
                                ctypes.byref(auto)) or not auto.value: return ""
        held.append(auto)
        if call(auto, 8, ctypes.byref(item)) or not item.value: return ""   # GetFocusedElement
        held.append(item)
        if call(item, 21, ctypes.byref(kind)): return ""                    # its control type
        return judge(kind.value, program, text(item, 23) if program in BROWSERS else "", text(item, 30), text(item, 29))
    except (OSError, ValueError): return ""
    finally:
        for thing in reversed(held): call(thing, 2)                         # Release
        if started: ole.CoUninitialize()


class Spot:
    """Where the user was when they pressed the key: a text box or not, and on which site."""
    def __init__(self, look=True):
        self.box, self.site, self.ready = "", "", threading.Event()
        if look: threading.Thread(target=self.look, daemon=True).start()
        else: self.ready.set()

    def look(self):
        try:
            self.site = showing()
            now = front()
            if not self.site and now and program_of(now) in BROWSERS and tab(title(now)) == "new": self.site = "Google"
            self.box = focus()
            if self.box == "address" and not self.site: self.site = "Google"      # words in an address bar are a search
        except Exception: pass                                                    # unsure is always a safe answer
        finally: self.ready.set()
