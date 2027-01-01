"""Keyboard first (0.41.0): the shortcuts of the apps people use most, so a job presses a known shortcut instead of hunting for a button.

A shortcut is faster than a click, does not depend on where things are on the screen, on the window's size or on Windows' scaling,
and works the same every time. The AI only names a shortcut from the list of the app in front ("new tab", "command palette");
Arvox looks the keys up in this table and presses them. It never presses keys the AI made up. Each shortcut has a risk level like
a button (tasks.firewall): one that sends or deletes needs a yes first, and nothing here pays.

A shortcut written "alt,n,v" is pressed one key after another (Office ribbon keys); "ctrl+shift+p" is pressed together."""
import re
import time

import screen

VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20, "back": 0x08,
      "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22, "del": 0x2E,
      "plus": 0xBB, "minus": 0xBD, "equals": 0xBB, "slash": 0xBF, "backtick": 0xC0, "period": 0xBE, "comma": 0xBC,
      **{f"f{i}": 0x6F + i for i in range(1, 13)}}

BROWSERS = ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe")

# name: (keys, risk). Risk as in engine.LEVELS: read, change, send, delete. Close, reload and the address bar are left out on purpose:
# closing loses a page, reload loses a form, and the address bar is only for a site the user named (the "site" step does that).
TABLE = {
    "browser": {
        "new tab": ("ctrl+t", "change"), "next tab": ("ctrl+tab", "read"), "previous tab": ("ctrl+shift+tab", "read"),
        "reopen closed tab": ("ctrl+shift+t", "change"), "find on page": ("ctrl+f", "read"), "back": ("alt+left", "read"),
        "forward": ("alt+right", "read"), "zoom in": ("ctrl+plus", "read"), "zoom out": ("ctrl+minus", "read"), "normal zoom": ("ctrl+0", "read"),
        "downloads": ("ctrl+j", "read"), "history": ("ctrl+h", "read"), "bookmark this page": ("ctrl+d", "change"),
        "top of the page": ("home", "read"), "bottom of the page": ("end", "read"), "page down": ("pgdn", "read"), "page up": ("pgup", "read"),
    },
    "code.exe": {
        "command palette": ("ctrl+shift+p", "read"), "quick open file": ("ctrl+p", "read"), "terminal": ("ctrl+backtick", "read"),
        "find": ("ctrl+f", "read"), "find in files": ("ctrl+shift+f", "read"), "replace": ("ctrl+h", "read"), "save": ("ctrl+s", "change"),
        "save all": ("ctrl+k,s", "change"), "new file": ("ctrl+n", "change"), "go to line": ("ctrl+g", "read"), "explorer panel": ("ctrl+shift+e", "read"),
        "source control panel": ("ctrl+shift+g", "read"), "extensions panel": ("ctrl+shift+x", "read"), "toggle comment": ("ctrl+slash", "change"),
        "format document": ("shift+alt+f", "change"), "next editor tab": ("ctrl+pgdn", "read"), "previous editor tab": ("ctrl+pgup", "read"),
        "split editor": ("ctrl+backslash", "read"), "zoom in": ("ctrl+plus", "read"), "zoom out": ("ctrl+minus", "read"),
    },
    "excel.exe": {
        "save": ("ctrl+s", "change"), "find": ("ctrl+f", "read"), "replace": ("ctrl+h", "read"), "go to cell": ("ctrl+g", "read"),
        "select all": ("ctrl+a", "read"), "bold": ("ctrl+b", "change"), "italic": ("ctrl+i", "change"), "filter on or off": ("ctrl+shift+l", "change"),
        "insert pivot table": ("alt,n,v", "change"), "insert chart": ("alt+f1", "change"), "insert table": ("ctrl+t", "change"),
        "new sheet": ("shift+f11", "change"), "autosum": ("alt+equals", "change"), "next sheet": ("ctrl+pgdn", "read"), "previous sheet": ("ctrl+pgup", "read"),
        "sort a to z": ("alt,a,s,a", "change"), "sort z to a": ("alt,a,s,d", "change"), "undo": ("ctrl+z", "change"), "redo": ("ctrl+y", "change"),
    },
    "winword.exe": {
        "save": ("ctrl+s", "change"), "find": ("ctrl+f", "read"), "replace": ("ctrl+h", "read"), "select all": ("ctrl+a", "read"),
        "bold": ("ctrl+b", "change"), "italic": ("ctrl+i", "change"), "underline": ("ctrl+u", "change"), "page break": ("ctrl+enter", "change"),
        "bullet list": ("ctrl+shift+l", "change"), "align centre": ("ctrl+e", "change"), "align left": ("ctrl+l", "change"),
        "undo": ("ctrl+z", "change"), "redo": ("ctrl+y", "change"), "start of document": ("ctrl+home", "read"), "end of document": ("ctrl+end", "read"),
    },
    "powerpnt.exe": {
        "save": ("ctrl+s", "change"), "new slide": ("ctrl+m", "change"), "start slideshow": ("f5", "read"), "find": ("ctrl+f", "read"),
        "duplicate slide": ("ctrl+d", "change"), "undo": ("ctrl+z", "change"),
    },
    "explorer.exe": {
        "address bar": ("alt+d", "read"), "search": ("ctrl+e", "read"), "new folder": ("ctrl+shift+n", "change"), "up one folder": ("alt+up", "read"),
        "back": ("alt+left", "read"), "forward": ("alt+right", "read"), "rename": ("f2", "change"), "properties": ("alt+enter", "read"),
        "select all": ("ctrl+a", "read"), "copy": ("ctrl+c", "read"), "paste": ("ctrl+v", "change"), "details view": ("ctrl+shift+6", "read"),
        "large icons view": ("ctrl+shift+2", "read"), "new window": ("ctrl+n", "read"),
    },
    "notepad.exe": {
        "save": ("ctrl+s", "change"), "save as": ("ctrl+shift+s", "change"), "find": ("ctrl+f", "read"), "replace": ("ctrl+h", "read"),
        "select all": ("ctrl+a", "read"), "go to line": ("ctrl+g", "read"), "new tab": ("ctrl+t", "change"), "undo": ("ctrl+z", "change"),
    },
    "outlook.exe": {
        "new email": ("ctrl+n", "change"), "reply": ("ctrl+r", "change"), "reply all": ("ctrl+shift+r", "change"), "forward": ("ctrl+f", "change"),
        "send": ("ctrl+enter", "send"), "search": ("ctrl+e", "read"), "inbox": ("ctrl+shift+i", "read"), "calendar": ("ctrl+2", "read"), "mail": ("ctrl+1", "read"),
    },
    "olk.exe": {"new email": ("ctrl+n", "change"), "reply": ("ctrl+r", "change"), "forward": ("ctrl+f", "change"), "send": ("ctrl+enter", "send"), "search": ("ctrl+e", "read")},
    "slack.exe": {"quick switcher": ("ctrl+k", "read"), "search": ("ctrl+g", "read"), "all unreads": ("ctrl+shift+a", "read"), "threads": ("ctrl+shift+t", "read")},
    "teams.exe": {"search": ("ctrl+e", "read"), "new chat": ("ctrl+n", "change"), "go to chat": ("ctrl+2", "read"), "go to calendar": ("ctrl+4", "read")},
    "ms-teams.exe": {"search": ("ctrl+e", "read"), "new chat": ("ctrl+n", "change"), "go to chat": ("ctrl+2", "read"), "go to calendar": ("ctrl+4", "read")},
    "whatsapp.exe": {"search chats": ("ctrl+f", "read"), "new chat": ("ctrl+n", "change"), "next chat": ("ctrl+tab", "read"), "previous chat": ("ctrl+shift+tab", "read")},
    "spotify.exe": {"search": ("ctrl+l", "read"), "play or pause": ("space", "read"), "next song": ("ctrl+right", "read"), "previous song": ("ctrl+left", "read")},
}
VK["backslash"] = 0xDC

# What works in nearly every app, used when the app has no table of its own (and added to those that have one).
COMMON = {"select all": ("ctrl+a", "read"), "copy": ("ctrl+c", "read"), "undo": ("ctrl+z", "change"), "close menu": ("esc", "read")}

# A few websites, matched on the browser window's title, with their own keys.
SITES = {                                                         # the site's own name at the end of the tab's title ("Inbox - Gmail - Google Chrome"), not a video about it
    r"\s[-\u2013]\s*gmail(?:\s[-\u2013]|$)": {"compose": ("c", "change"), "search mail": ("slash", "read"), "inbox": ("g,i", "read")},
    r"\s[-\u2013]\s*youtube(?:\s[-\u2013]|$)": {"play or pause": ("k", "read"), "full screen": ("f", "read"), "mute": ("m", "read"), "search youtube": ("slash", "read")},
    r"\s[-\u2013]\s*google docs(?:\s[-\u2013]|$)": {"bold": ("ctrl+b", "change"), "find": ("ctrl+f", "read"), "word count": ("ctrl+shift+c", "read")},
}


def for_app(program, title=""):
    """The shortcuts that can be used in front now: {name: (keys, risk)}."""
    p = (program or "").lower()
    out = dict(COMMON)
    out.update(TABLE["browser"] if p in BROWSERS else TABLE.get(p, {}))
    if p in BROWSERS:
        t = (title or "").lower()
        for pattern, more in SITES.items():
            if re.search(pattern, t): out.update(more)
    return out


def steps(keys):
    """"ctrl+shift+p" -> [[ctrl, shift, p]]; "alt,n,v" -> [[alt], [n], [v]]. Raises ValueError for a key it does not know."""
    out = []
    for part in keys.split(","):
        codes = []
        for k in part.strip().split("+"):
            k = k.strip().lower()
            if k in VK: codes.append(VK[k])
            elif len(k) == 1 and (k.isalnum()): codes.append(ord(k.upper()))
            else: raise ValueError(k)
        if not codes: raise ValueError(part)
        out.append(codes)
    return out


def press(keys, guard=lambda group: None, hit=None):
    """Presses a shortcut: each group held together, groups one after another. guard(group) runs right before every group, after the
    pause, so a stop, another app coming to the front or a password box getting the focus is noticed between ribbon keys too."""
    for i, group in enumerate(steps(keys)):
        if i: time.sleep(.18)                                    # ribbon keys need the menu to open between presses
        guard(group)
        *mods, key = group
        (hit or screen.press)(key, *mods)                       # hit: NOCA's held-input ledger (nocabridge.presser), when on


def find(name, program, title=""):
    """(name, keys, risk) for the shortcut the AI named, matched loosely ("New Tab", "open new tab"), or None."""
    table = for_app(program, title); want = " ".join(re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower()).split())
    if want in table: return (want, *table[want])
    want = re.sub(r"^(open|press|use|the|a|go to|show) ", "", want)
    if want in table: return (want, *table[want])
    close = [k for k in table if k.split() == want.split()[-len(k.split()):] or want in k]
    return (close[0], *table[close[0]]) if len(close) == 1 else None


def menu(program, title=""):
    """The list for the AI: names only, never keys (the AI chooses what, Arvox decides how)."""
    return ", ".join(for_app(program, title))
