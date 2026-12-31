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
    for f in ("GetWindowTextLengthW", "IsWindowVisible", "IsIconic", "SetForegroundWindow", "BringWindowToTop"): getattr(USER, f).argtypes = [w.HWND]
    USER.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    USER.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    USER.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    KERNEL.OpenProcess.argtypes, KERNEL.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
    KERNEL.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    KERNEL.CloseHandle.argtypes = [w.HANDLE]
    USER.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    USER.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
    USER.WindowFromPoint.argtypes, USER.WindowFromPoint.restype = [w.POINT], w.HWND
    USER.GetAncestor.argtypes, USER.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
    EACH = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    USER.EnumWindows.argtypes = [EACH, w.LPARAM]

    class Key(ctypes.Structure):
        _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]

    class Mouse(ctypes.Structure):
        _fields_ = [("x", w.LONG), ("y", w.LONG), ("data", w.LONG), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]

    class Input(ctypes.Structure):
        class Any(ctypes.Union):
            _fields_ = [("key", Key), ("mouse", Mouse), ("room", ctypes.c_byte * (32 if ctypes.sizeof(ctypes.c_void_p) == 8 else 24))]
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


def busy():
    """True while Windows shows that the window in front is still working: the spinning or arrow-with-spinner mouse pointer (a page
    or an app still loading), or a window that has stopped answering. Cheap: two Windows questions, nothing is read from the app."""
    if not WIN: return False
    try:
        class Cursor(ctypes.Structure): _fields_ = [("size", w.DWORD), ("flags", w.DWORD), ("cursor", ctypes.c_void_p), ("x", ctypes.c_long), ("y", ctypes.c_long)]
        info = Cursor(); info.size = ctypes.sizeof(Cursor)
        if USER.GetCursorInfo(ctypes.byref(info)) and info.cursor:
            if not BUSY_CURSORS:
                USER.LoadCursorW.restype = ctypes.c_void_p; USER.LoadCursorW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                BUSY_CURSORS.update(c for c in (USER.LoadCursorW(None, ctypes.c_void_p(32514)), USER.LoadCursorW(None, ctypes.c_void_p(32650))) if c)   # wait, app starting
            if info.cursor in BUSY_CURSORS: return True
        window = front()
        return bool(window and USER.IsHungAppWindow(window))
    except Exception: return False                                            # a question Windows cannot answer never stops a job


BUSY_CURSORS = set()


def idle_seconds():
    """Seconds since the person last touched the keyboard or the mouse (Windows' own count). Off Windows: a large number."""
    if not WIN: return 999.0
    try:
        class Last(ctypes.Structure): _fields_ = [("size", w.UINT), ("time", w.DWORD)]
        info = Last(); info.size = ctypes.sizeof(Last)
        if not USER.GetLastInputInfo(ctypes.byref(info)): return 999.0
        return max(0.0, ((ctypes.windll.kernel32.GetTickCount() - info.time) & 0xFFFFFFFF) / 1000.0)
    except Exception: return 999.0


def fullscreen():
    """True when the window in front covers its whole screen: a video, a slideshow, a game or a call. Arvox never takes the screen then."""
    if not WIN: return False
    try:
        window = front()
        if not window or class_of(window) in ("Progman", "WorkerW", "Shell_TrayWnd"): return False          # the desktop itself
        box = w.RECT(); USER.GetWindowRect(window, ctypes.byref(box))
        class Monitor(ctypes.Structure): _fields_ = [("size", w.DWORD), ("area", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
        USER.MonitorFromWindow.restype = ctypes.c_void_p
        mon = USER.MonitorFromWindow(window, 2); info = Monitor(); info.size = ctypes.sizeof(Monitor)
        if not mon or not USER.GetMonitorInfoW(ctypes.c_void_p(mon), ctypes.byref(info)): return False
        a = info.area
        covers = box.left <= a.left and box.top <= a.top and box.right >= a.right and box.bottom >= a.bottom
        return covers and not USER.IsZoomed(window)              # a maximized app (with the taskbar set to hide) is not full screen; a video, a slideshow or F11 is
    except Exception: return False


def person_free(quiet=2.5):
    """The person is not typing or moving the mouse right now, and nothing full screen is in front: work that was not just asked
    for may take the screen."""
    return idle_seconds() >= quiet and not fullscreen()


def look_now():
    """A cheap picture of where the user is: the window in front and its title. When it stops changing, the screen has settled."""
    try:
        window = front()
        return (window, title(window) if window else "")
    except Exception: return (0, "")


def title(window):
    size = USER.GetWindowTextLengthW(window) + 1
    text = ctypes.create_unicode_buffer(size); USER.GetWindowTextW(window, text, size)
    return text.value


def path_of(window):
    """Where the program that owns a window is on the disk."""
    pid = w.DWORD(); USER.GetWindowThreadProcessId(window, ctypes.byref(pid))
    process = KERNEL.OpenProcess(0x1000, False, pid.value)
    if not process: return ""
    try:
        size = w.DWORD(1024); path = ctypes.create_unicode_buffer(1024)
        return path.value if KERNEL.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)) else ""
    finally: KERNEL.CloseHandle(process)


def program_of(window):
    """The program that owns a window, for example chrome.exe."""
    return os.path.basename(path_of(window)).lower()


KNOWN = {"code.exe": "VS Code", "cursor.exe": "Cursor", "winword.exe": "Word", "excel.exe": "Excel", "powerpnt.exe": "PowerPoint", "outlook.exe": "Outlook", "olk.exe": "Outlook", "explorer.exe": "File Explorer", "windowsterminal.exe": "Terminal",
         "notepad.exe": "Notepad", "spotify.exe": "Spotify", "telegram.exe": "Telegram", "discord.exe": "Discord", "vlc.exe": "VLC", "ms-teams.exe": "Teams", "slack.exe": "Slack", "whatsapp.exe": "WhatsApp", "whatsapp.root.exe": "WhatsApp", "acrobat.exe": "Acrobat"}


def app_now():
    """The name of the app the user is working in. Empty for a browser, the desktop, and Arvox itself."""
    now = current()
    if not now: return ""
    program, text, pid = program_of(now), title(now), w.DWORD(); USER.GetWindowThreadProcessId(now, ctypes.byref(pid))
    if program in BROWSERS or pid.value == os.getpid() or program in ("arvox.exe", "searchhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe", "lockapp.exe") or (program == "explorer.exe" and text in ("", "Program Manager")): return ""
    return KNOWN.get(program) or re.split(r"\s[-\u2013|]\s", text)[-1].strip()[:30] or program[:-4].capitalize()


def hidden(window):
    """True for windows that Windows keeps in memory without showing them, such as closed Store apps."""
    flag = ctypes.c_int(0)
    try: ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(w.HWND(window), 14, ctypes.byref(flag), 4)
    except OSError: return False
    return bool(flag.value)


def windows():
    """Every visible window with a title, the front one first."""
    out = []

    def add(window, _):
        if USER.IsWindowVisible(window) and USER.GetWindowTextLengthW(window) and not hidden(window): out.append(window)
        return True
    if WIN: USER.EnumWindows(EACH(add), 0)
    return out


def current():
    """The window the user is looking at. Just after a window closes, Windows can still name the one that is gone."""
    now = front()
    return now if now and USER.IsWindowVisible(now) else next(iter(windows()), 0)


def browser():
    """The browser window a command means: the one in front, otherwise the last used one. 0 when there is none."""
    now = front()
    if now and program_of(now) in BROWSERS: return now
    return next((x for x in windows() if program_of(x) in BROWSERS), 0)


def bring(window):
    """Brings a window to the front. True only when it really got there."""
    if front() == window: return True
    if USER.IsIconic(window): USER.ShowWindow(window, 9)
    USER.BringWindowToTop(window); USER.SetForegroundWindow(window)
    began, helped = time.time(), False
    while time.time() - began < .8:
        if front() == window: return True
        if not helped and time.time() - began > .15:              # Windows sometimes holds other apps back, so for a moment both count as one
            helped = True; mine = KERNEL.GetCurrentThreadId(); other = USER.GetWindowThreadProcessId(front(), None)
            joined = other and other != mine and USER.AttachThreadInput(mine, other, True)
            USER.keybd_event(0x87, 0, 0, 0); USER.keybd_event(0x87, 0, 2, 0)                    # F24, a key that does nothing
            USER.BringWindowToTop(window); USER.SetForegroundWindow(window)
            if joined: USER.AttachThreadInput(mine, other, False)
        time.sleep(.01)
    return False


# The program behind a spoken name, where the two differ.
FILES = {"vs code": "code", "visual studio code": "code", "file explorer": "explorer", "explorer": "explorer", "files": "explorer", "word": "winword",
         "microsoft word": "winword", "powerpoint": "powerpnt", "edge": "msedge", "microsoft edge": "msedge", "google chrome": "chrome",
         "paint": "mspaint", "calculator": "calculatorapp", "terminal": "windowsterminal", "command prompt": "cmd", "task manager": "taskmgr"}


def fits(name, program, text):
    """How well a window matches a spoken name: 2 for the program itself, 1 for its title, 0 for no match."""
    want = " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split()); stem = program.rsplit(".", 1)[0]
    if not want: return 0
    if stem == FILES.get(want, want.replace(" ", "")): return 0 if stem == "explorer" and text == "Program Manager" else 2
    if program in BROWSERS:                                                  # a web app in its own window (Gemini, ChatGPT) or the page in front
        page = " ".join(re.sub(r"[^a-z0-9]+", " ", re.split(r"\s[-\u2013|]\s", text.lower())[0]).split())
        return .5 if page == want else 0                                     # exactly its name, and less than a real program: a page called "Word of the day" is not Word
    if stem == "explorer": return 0
    name_part = " ".join(re.sub(r"[^a-z0-9]+", " ", re.split(r"\s[-\u2013|]\s", text.lower())[-1]).split())       # programs end their title with their name
    return 1 if re.search(rf"(^|\s){re.escape(want)}(\s|$)", name_part) else 0


def windows_of(name):
    """The open windows of an app, the last used one first."""
    mine, found = os.getpid(), []
    for x in windows():
        pid = w.DWORD(); USER.GetWindowThreadProcessId(x, ctypes.byref(pid))
        score = 0 if pid.value == mine else fits(name, program_of(x), title(x))
        if score: found.append((score, x))
    best = max((s for s, _ in found), default=0)
    return [x for s, x in found if s == best]


def shape(window, how): USER.ShowWindow(window, {"min": 6, "max": 3, "restore": 9}[how])
def close(window): USER.PostMessageW(window, 0x10, 0, 0)               # like pressing X, so the app can still ask to save


WEB_VIEWS = re.compile(r"^(Chrome_WidgetWin_\d+|FLUTTER_RUNNER_WIN32_WINDOW|FLUTTERVIEW|Intermediate D3D Window|CefBrowserWindow|WebView2.*)$")


def class_of(window):
    try:
        name = ctypes.create_unicode_buffer(64); USER.GetClassNameW(window, name, 64); return name.value
    except Exception: return ""


def slow_to_show(window):
    """A window that describes its buttons to Windows only when asked, and needs a moment: browsers, and apps built on Chrome (Electron:
    WhatsApp, VS Code, Discord, Teams), on WebView2, or on Flutter. Arvox waits a little longer for them and reads again."""
    try: return program_of(window) in BROWSERS or bool(WEB_VIEWS.match(class_of(window)))
    except Exception: return False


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


CTRL, SHIFT, ALT = 0x11, 0x10, 0x12
MEDIA = {"pause": (0xB3, 1), "next": (0xB0, 1), "previous": (0xB1, 1), "mute": (0xAD, 1), "louder": (0xAF, 5), "quieter": (0xAE, 5)}


def press(vk, *mods):
    """One key with Ctrl or Shift, as in Ctrl + T."""
    send(*[(m, 0, 0) for m in mods], (vk, 0, 0), (vk, 0, 1), *[(m, 0, 1) for m in reversed(mods)])


def media(what):
    """The play, next and volume keys that keyboards have. They reach whatever is playing, in any app."""
    key, times = MEDIA[what]
    for _ in range(times): press(key); time.sleep(.01)


def scroll(notches):
    """Turns the mouse wheel over the front window. Positive is up."""
    window, box, spot = front(), w.RECT(), w.POINT()
    under = lambda: USER.GetAncestor(USER.WindowFromPoint(spot), 2) == window               # the wheel turns whatever is under the pointer
    USER.GetWindowRect(window, ctypes.byref(box)); USER.GetCursorPos(ctypes.byref(spot))
    if not under():
        spot = w.POINT((box.left + box.right) // 2, (box.top + box.bottom) // 2); USER.SetCursorPos(spot.x, spot.y)
    direct, turn = not under(), 120 if notches > 0 else -120
    for _ in range(abs(notches)):
        if direct: USER.PostMessageW(window, 0x20A, (turn & 0xFFFF) << 16, (spot.y & 0xFFFF) << 16 | spot.x & 0xFFFF)      # something covers it
        else:
            one = (Input * 1)(); one[0].type = 0; one[0].mouse = Mouse(0, 0, turn, 0x800, 0, 0); USER.SendInput(1, one, ctypes.sizeof(Input))
        time.sleep(.012)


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
        self.box, self.site, self.app, self.page, self.ready = "", "", "", False, threading.Event()       # page: a normal website, not YouTube or Google
        if look: threading.Thread(target=self.look, daemon=True).start()
        else: self.ready.set()

    def look(self):
        try:
            self.site = showing()
            now = front()
            if not self.site and now and program_of(now) in BROWSERS and tab(title(now)) == "new": self.site = "Google"
            self.app = app_now(); self.page = bool(now) and not self.site and program_of(now) in BROWSERS
            self.box = focus()
            if self.box == "address" and not self.site: self.site = "Google"      # words in an address bar are a search
        except Exception: pass                                                    # unsure is always a safe answer
        finally: self.ready.set()
