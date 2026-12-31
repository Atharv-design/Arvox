# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The hold-to-talk shortcut: two keys, Ctrl or Shift and then any key the user likes."""
import ctypes
import sys

from pynput import keyboard

WIN = sys.platform == "win32"
CTRL, SHIFT, ALT, WINKEY = {0x11, 0xA2, 0xA3}, {0x10, 0xA0, 0xA1}, {0x12, 0xA4, 0xA5}, {0x5B, 0x5C}
MODS = CTRL | SHIFT | ALT | WINKEY
ESC = 0x1B
NAMES = {0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x14: "Caps Lock", 0x20: "Space", 0x21: "Page Up",
         0x22: "Page Down", 0x23: "End", 0x24: "Home", 0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
         0x2C: "Print Screen", 0x2D: "Insert", 0x2E: "Delete", 0x5D: "Menu", 0x90: "Num Lock", 0x91: "Scroll Lock",
         0x6A: "Num *", 0x6B: "Num +", 0x6D: "Num -", 0x6E: "Num .", 0x6F: "Num /", 0xBA: ";", 0xBB: "=", 0xBC: ",",
         0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'"}
# Shortcuts people use all day. Taking these over would break other apps.
BUSY = {"C": "copying", "V": "pasting", "X": "cutting", "Z": "undo", "Y": "redo", "A": "selecting all", "S": "saving"}
SUGGESTED = ["Ctrl + Space", "Ctrl + D", "Ctrl + F8"]


def key_name(vk):
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A: return chr(vk)
    if 0x60 <= vk <= 0x69: return f"Num {vk - 0x60}"
    if 0x70 <= vk <= 0x87: return f"F{vk - 0x6F}"
    return NAMES.get(vk, "")


CODES = {key_name(v): v for v in range(1, 255) if key_name(v)}


def join(ctrl, shift, name=""):
    return " + ".join(["Ctrl"] * bool(ctrl) + ["Shift"] * bool(shift) + ([name] if name else []))


def parse(text):
    """'Ctrl + D' as (ctrl, shift, key code), or None when it is not a valid shortcut."""
    bits = str(text).split(" + ")
    ctrl, shift, vk = "Ctrl" in bits[:-1], "Shift" in bits[:-1], CODES.get(bits[-1])
    if vk is None or problem(ctrl, shift, vk) or join(ctrl, shift, bits[-1]) != text: return None
    return ctrl, shift, vk


def problem(ctrl, shift, vk):
    """Why this shortcut cannot be used, in plain words. Empty when it is fine."""
    name = key_name(vk)
    if not (ctrl or shift): return "Start with Ctrl or Shift"
    if ctrl and shift: return "Use two keys only, like Ctrl + Space"
    if not name or vk in (ESC, 0x14, 0x90, 0x2C): return "That key cannot be used, try another"
    if shift and not ctrl and not 0x70 <= vk <= 0x87: return f"Shift + {name} is needed for typing, use Ctrl instead"
    if ctrl and name in BUSY: return f"Ctrl + {name} is for {BUSY[name]}, try another"
    if ctrl and vk in (0x08, 0x09, 0x0D, 0x2E, 0x25, 0x26, 0x27, 0x28): return f"{join(ctrl, shift, name)} is needed for editing"
    return ""


class Shortcut:
    """Watches the keyboard. Runs in the hook thread, so it only reports events and never works itself.
    The shortcut's own key is kept away from other apps, so it never types a letter by accident."""

    def __init__(self, text, send):
        self.set(text); self.send = send
        self.active, self.eaten, self.capture, self.busy = False, set(), False, lambda: False
        self.touched = lambda: None                              # a real key was pressed, and not for Arvox
        self.extra = {}                                          # (ctrl, shift, alt, key code): event name, for keys that only open something
        options = {"win32_event_filter": self._windows} if WIN else {}
        self.listener = keyboard.Listener(**options)

    def set(self, text): self.combo = parse(text) or parse(SUGGESTED[0])
    def start(self): self.listener.start()
    def stop(self): self.listener.stop()

    def _windows(self, msg, data):
        if data.flags & 0x10: return False                        # typed by a program, for example our own paste
        held = [any(ctypes.windll.user32.GetAsyncKeyState(v) & 0x8000 for v in group) for group in (CTRL, SHIFT, ALT, WINKEY)]
        if self.key(data.vkCode, msg in (0x100, 0x104), *held): self.listener.suppress_event()
        return False

    def key(self, vk, down, ctrl, shift, alt=False, win=False):
        """Handles one key event. True means other apps must not see it. The modifiers are those held before it."""
        if vk in MODS:
            if self.capture and down: self.send("trying", (ctrl or vk in CTRL, shift or vk in SHIFT))
            elif self.active and not down and ((vk in CTRL and self.combo[0]) or (vk in SHIFT and self.combo[1])):
                self.active = False; self.send("up", None)
            return False
        if not down:
            if vk not in self.eaten: return False
            self.eaten.discard(vk)
            if self.active and vk == self.combo[2]: self.active = False; self.send("up", None)
            return True
        if vk in self.eaten: return True                          # the key repeats while it is held
        if self.capture:
            self.eaten.add(vk); self.send("captured", (ctrl, shift, vk)); return True
        if self.active and vk == ESC:
            self.eaten.add(vk); self.active = False; self.send("cancel", None); return True
        hit = self.extra.get((bool(ctrl), bool(shift), bool(alt), vk))
        if hit and not win:                                       # before plain Esc, so Ctrl + Alt + Esc always stops everything
            self.eaten.add(vk); self.send(hit, None); return True
        if vk == ESC and self.busy():
            self.eaten.add(vk); self.send("stop", None); return True
        if (ctrl, shift, vk) == self.combo and not alt and not win:
            self.eaten.add(vk); self.active = True; self.send("down", None); return True
        self.touched(); return False


def settle():
    """Ctrl + Shift alone switches the keyboard language in Windows. An empty key press in between prevents that."""
    if WIN:
        for flags in (0, 2): ctypes.windll.user32.keybd_event(0xE8, 0, flags, 0)


def modifiers_held():
    if not WIN: return False
    return any(ctypes.windll.user32.GetAsyncKeyState(v) & 0x8000 for v in CTRL | SHIFT | ALT | WINKEY)


def allow_front():
    """Lets the app that is about to open come to the front, instead of only blinking in the taskbar."""
    settle()
    if WIN: ctypes.windll.user32.AllowSetForegroundWindow(-1)
