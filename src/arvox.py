# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Arvox by Atharv Gupta. Hold a key, speak, release: clean text lands at your cursor."""
import ctypes
import json
import math
import os
import queue
import re
import socket
import sys
import threading
import time
import traceback
import webbrowser
from collections import deque

import keyring
from pynput import keyboard
from PySide6.QtCore import (Property, QEasingCurve, QMimeData, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer)
from PySide6.QtGui import QColor, QCursor, QFont, QFontDatabase, QIcon, QPainter, QFontMetrics, QLinearGradient, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QFileDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

import auto
import commands
import instant
import agents
import agents_ui
import reply
import files
import ghost
import guide
import live
import look
import screen
import shortcut
import suggest
import tasks
import update
import wake
import wakegate
import who
import wishes
from ai import PROVIDERS, Problem, Router, nice, plenty
from mic import Recorder, louder
from roman import romanize
from rules import LANGS, STYLES, cleanup
import rules
from update import VERSION, UpdateError

APP, PORT, MAX_SECONDS = "Arvox", 47811, 120
GITHUB = "https://github.com/Atharv-design/Arvox"
LICENSE = GITHUB + "/blob/main/LICENSE"
STORY = ["I'm a growing developer, and I built Arvox so that nobody has to pay for voice typing.",
         "If Arvox saves you some time or money, please give it a star. When you are just starting out, that recognition "
         "means a lot, and it helps more people find my work.",
         "I will keep building more software like this that saves people money. Thank you for being here early."]
WIN = sys.platform == "win32"
HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), APP)
CONFIG = os.path.join(FOLDER, "settings.json")
CREAM, CARD, INK, SOFT, LINE = "#FCF5EC", "#FFFFFF", "#2F2E2A", "#6F685E", "#EFE5D8"
LOGO, CORAL, TINT, GREEN, RED, AMBER = "#E16A32", "#C4531F", "#FDEBDD", "#2E7D5B", "#B3392F", "#A86A12"
STOP_ALL_KEY = (True, False, True, 0x1B)                                    # Ctrl + Alt + Esc: stop every task
CIRCLE_KEY = (True, False, True, 0x20)                    # Ctrl + Alt + Space opens Circle to Ask
DEFAULTS = {"provider": "Groq", "hotkey": shortcut.SUGGESTED[0], "language": "Hinglish", "style": "Clean",
            "words": "", "x": None, "y": None, "custom_url": "", "backup": True, "mic_ok": False, "a11y_contrast": None, "a11y_text": False, "a11y_voice": "", "a11y_rate": 0,
            "voice_model": {}, "text_model": {}, "version": "", "later": ["", 0], "notify": True, "hey": False, "files": True, "folders": [], "only_me": True, "live": False, "voice_asked": False, "index": False, "index_asked": False, "memory_mb": 500, "index_bookmarks": False, "index_history": False, "instant": True, "engine_keep": False, "apps_signed": [], "agent_provider": "", "agent_models": {}, "talk_back": False, "call_me": "", "talk_manner": "Friendly", "talk_own": "", "smart_names": True, "wake_gates": True, "long_tasks": True, "working_frame": True}
DEFAULTS.update(action_contract=True, settle_proof=True, background_browser=True, browser_visible=True, noca_engine=True, click_to_take_over=True, frame_whole_screen=True)          # N2: web jobs in a background tab with NOCA's browser controller (nocaweb.py), when the Browser Pack is installed          # Phase 3: every action has a contract (contract.py); Phase 4: act when ready, prove the change (settle.py)          # NOCA computer controller (nocabridge.py)
NAMES = {"Google": "Google AI"}
FASTEST = ("Groq", "NVIDIA", "Google", "FreeLLMAPI", "OpenAI", "Custom")
TABS = ["Set up", "Commands", "Preferences", "About"]
SAY = [("Ctrl + Alt + Space, or \u201cScreen pe poochho\u201d", "Circle anything on screen and ask"),
       ("\u201cOpen Notepad and write hello\u201d", "Opens any app"),
       ("\u201cPlay Kesariya\u201d", "Or \u201cSearch Mumbai weather\u201d"),
       ("\u201cClose WhatsApp\u201d", "Also minimize, maximize"), ("\u201cNew tab\u201d", "Also scroll, back, refresh"),
       ("\u201cSkip ad\u201d", "Also pause, mute, volume"), ("\u201cDelete last word\u201d", "Also line, all, undo"),
       ("\u201cClick Subscribe\u201d", "Or say \u201cShow numbers\u201d"), ("\u201cOpen my resume\u201d", "Also move, rename, organize"),
       ("\u201cWhere is dark mode?\u201d", "Shows it, or explains a page"), ("\u201cTurn on dark mode\u201d", "Does the steps. Esc stops it"),
       ("\u201cDekh aur seekh\u201d", "Learns a task you show it"), ("\u201cJahan ruka tha wahan se karo\u201d", "Goes on with a stopped task"),
       ("\u201cBold karo\u201d, \u201cSave karo\u201d", "In Word, Excel, PowerPoint, Notepad"),
       ("\u201cWorkflow banao subah: chrome kholo, phir ...\u201d", "Then \u201csubah workflow chalao\u201d"),
       ("\u201cIs page ko padh ke sunao\u201d", "Voice and speed in Preferences"), ("\u201cPC ka health batao\u201d", "Also \u201cmic test karo\u201d, \u201cdiagnostic report banao\u201d"),
       ("\u201cJab main office mode bolu to ...\u201d", "Your own words for a command")]


# ---------------------------------------------------------------- settings
def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError, AttributeError):
        pass
    if cfg["provider"] not in PROVIDERS: cfg["provider"] = "Groq"
    if cfg["language"] not in LANGS: cfg["language"] = "Hinglish"
    if cfg["style"] not in STYLES: cfg["style"] = "Clean"
    if not (isinstance(cfg["later"], list) and len(cfg["later"]) == 2 and isinstance(cfg["later"][1], (int, float))): cfg["later"] = ["", 0]
    if not shortcut.parse(cfg["hotkey"]): cfg["hotkey"], cfg["moved"] = shortcut.SUGGESTED[0], True      # one key or three keys, from older versions
    return cfg


def save_config(cfg):
    os.makedirs(FOLDER, exist_ok=True)
    with open(CONFIG + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)
    os.replace(CONFIG + ".tmp", CONFIG)


def get_key(provider):
    try: return keyring.get_password(APP, provider) or ""
    except Exception: return ""


def set_key(provider, key):
    """A provider's key, into Windows' own vault (Credential Manager) for this Windows account."""
    keyring.set_password(APP, provider, key)


def forget_key(provider):
    try: keyring.delete_password(APP, provider)
    except Exception: pass


def providers(cfg):
    """Every provider that has a key, in the order they are tried: when one fails, the next one answers with its own models.
    The chosen provider comes first; with the switch on, the fastest free one comes first instead.
    OpenAI costs money and Custom is unknown, so they are used only when they are the chosen provider."""
    mine = cfg["provider"]
    have = [p for p in FASTEST if get_key(p) and (p not in ("OpenAI", "Custom") or p == mine)]
    if mine in have and (not cfg["backup"] or mine in ("OpenAI", "Custom")): return [mine] + [p for p in have if p != mine]
    return have


PHANTOMS = {"thank you", "thanks", "thank you so much", "thanks for watching", "thank you for watching", "please subscribe", "subscribe", "like and subscribe",
            "subtitles by the amara org community", "you", "bye", "bye bye", "okay", "ok", "so", "hmm", "uh", "um", "music", "applause", "dhanyavaad", "dhanyawad", "shukriya"}


def phantom(raw, speech_seconds):
    """True for the few words speech-to-text writes when it heard almost no voice ("Thank you.", "Thanks for watching")."""
    t = re.sub(r"[^a-z ]+", " ", romanize(raw or "").lower()); t = " ".join(t.split())
    return t in PHANTOMS and speech_seconds < (2.5 if "watching" in t or "subscribe" in t or "amara" in t else 1.0)


def log_error(info):
    """Error details only. Speech, text and keys are never written here, and names, numbers and keys are taken out (health.redact)."""
    try:
        os.makedirs(FOLDER, exist_ok=True)
        text = "".join(traceback.format_tb(info[2])) + info[0].__name__
        try:
            import health
            text = health.redact(text)
        except Exception: pass
        with open(os.path.join(FOLDER, "error.txt"), "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass


# ---------------------------------------------------------------- Windows helpers
if WIN:
    import winreg
    from ctypes import wintypes
    USER = ctypes.WinDLL("user32")
    USER.GetForegroundWindow.restype = wintypes.HWND
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
MIC = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


def front_window():
    return USER.GetForegroundWindow() if WIN else None


def fullscreen_app():
    if not WIN: return False
    state = ctypes.c_int(0)
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    return state.value in (2, 3, 4)


def calm():
    """True when the user has turned animations off in Windows."""
    if not WIN: return False
    on = ctypes.c_int(1)
    USER.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return not on.value


def reg(path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k: return winreg.QueryValueEx(k, name)[0]
    except (OSError, NameError): return None


def mic_blocked():
    return "Deny" in (reg(MIC, "Value"), reg(MIC + r"\NonPackaged", "Value"))


def starts_with_windows(on=None):
    if not WIN: return False
    if on is not None:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            if on: winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, f'"{os.path.join(os.path.dirname(HERE), "Arvox.exe")}" --quiet')
            elif reg(RUN, APP): winreg.DeleteValue(k, APP)
    return bool(reg(RUN, APP))


# ---------------------------------------------------------------- look
FAMILY = {}


def load_fonts():
    for w in (400, 600, 800):
        n = QFontDatabase.addApplicationFont(os.path.join(HERE, "fonts", f"Nunito-{w}.ttf"))
        FAMILY[w] = (QFontDatabase.applicationFontFamilies(n) or ["Segoe UI"])[0] if n >= 0 else "Segoe UI"


TEXT = [1.0]                                                                  # bigger text, from Preferences > Accessibility


def high_contrast_on():
    """True when Windows' own high contrast is on."""
    if not WIN: return False
    class HC(ctypes.Structure): _fields_ = [("size", ctypes.c_uint), ("flags", ctypes.c_uint), ("scheme", ctypes.c_wchar_p)]
    h = HC(); h.size = ctypes.sizeof(HC)
    try: return bool(USER.SystemParametersInfoW(0x0042, h.size, ctypes.byref(h), 0)) and bool(h.flags & 1)
    except Exception: return False


def apply_a11y(cfg):
    """High contrast (chosen, or Windows' own) and bigger text, before any window is made; the reading voice and its speed."""
    global CREAM, CARD, INK, SOFT, LINE, LOGO, CORAL, TINT, GREEN, RED, AMBER
    if cfg.get("a11y_contrast") or (cfg.get("a11y_contrast") is None and high_contrast_on()):
        CREAM, CARD, INK, SOFT, LINE = "#000000", "#121212", "#FFFFFF", "#E8E8E8", "#FFFFFF"
        LOGO, CORAL, TINT, GREEN, RED, AMBER = "#FFD400", "#FFD400", "#2B2B00", "#7CFC00", "#FF7B7B", "#FFD400"
    TEXT[0] = 1.12 if cfg.get("a11y_text") else 1.0
    guide.voice.name, guide.voice.rate = cfg.get("a11y_voice", "") or "", int(cfg.get("a11y_rate", 0) or 0)


class _Kit:
    """What the Agents pages (agents_ui.py) borrow from this window, read when used so high contrast applies to them too."""
    ALIAS = {"GOOD": "GREEN", "BAD": "RED"}

    def __getattr__(self, name): return globals()[self.ALIAS.get(name, name)]


KIT = _Kit()


def font(px, w=400):
    f = QFont([FAMILY.get(w, "Segoe UI"), "Segoe UI", "Nirmala UI"])
    f.setPixelSize(max(8, round(px * TEXT[0])))
    if FAMILY.get(w) == "Segoe UI": f.setWeight(QFont.Weight(w))
    return f


# The logo: five rounded bars as (centre x, top, bottom) on a 227 x 197 grid.
BARS = [(17, 93, 168), (64, 46, 156), (113.5, 0, 197), (163, 46, 156), (210, 93, 168)]


def draw_logo(p, x, y, h, color, wave=None):
    """Logo centred at x, y with height h. wave: five numbers from 0 to 1 that make the bars move."""
    k = h / 197
    p.setPen(QPen(QColor(color), 33 * k, Qt.SolidLine, Qt.RoundCap))
    for i, (cx, top, bottom) in enumerate(BARS):
        mid, half = (top + bottom) / 2, (bottom - top) / 2 - 16.5
        if wave is not None: half = 2 + (half + 14) * wave[i]
        cx = x + (cx - 113.5) * k
        p.drawLine(QPointF(cx, y + (mid - half - 98.5) * k), QPointF(cx, y + (mid + half - 98.5) * k + .01))


def app_icon():
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s); pm.fill(Qt.transparent)
        p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen); p.setBrush(QColor(LOGO)); p.drawRoundedRect(QRectF(0, 0, s, s), s * .24, s * .24)
        draw_logo(p, s / 2, s / 2, s * (.66 if s < 40 else .6), CREAM); p.end()
        icon.addPixmap(pm)
    return icon


def make_sheet():
    return f"""
QWidget {{ color: {INK}; }}
QToolTip {{ background: {CARD}; color: {INK}; border: 1px solid {LINE}; }}
QLineEdit, QPlainTextEdit, QComboBox {{ background: {CREAM}; border: 1px solid {CREAM}; border-radius: 13px;
  padding: 7px 13px; selection-background-color: #F6C6A8; selection-color: {INK}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border: 1px solid #F0B48F; }}
QComboBox::drop-down {{ border: 0; width: 30px; }}
QComboBox::down-arrow {{ image: none; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; padding: 5px;
  outline: 0; selection-background-color: {TINT}; selection-color: {INK}; }}
QPushButton#link {{ color: {CORAL}; background: transparent; border: 0; padding: 4px 6px; }}
QPushButton#link:hover, QPushButton#link:focus {{ text-decoration: underline; }}
QPushButton#soft {{ color: {CORAL}; background: {TINT}; border: 0; border-radius: 14px; padding: 6px 15px; }}
QPushButton#soft:hover, QPushButton#soft:focus {{ background: #FADCC7; }}
QPushButton#soft:disabled {{ color: #E9B79B; background: #FCF3EC; }}
QPushButton#main {{ color: white; background: {CORAL}; border: 0; border-radius: 19px; padding: 9px; }}
QPushButton#main:hover, QPushButton#main:focus {{ background: #AD4617; }}
QMenu {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 8px; }}
QMenu::item:selected {{ background: {TINT}; }}
QMenu::item:disabled {{ color: {SOFT}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 10px; }}
"""


SHEET = make_sheet()


def label(text, px=14, w=400, color=INK, wrap=False):
    t = QLabel(text); t.setFont(font(px, w)); t.setStyleSheet(f"color: {color};"); t.setWordWrap(wrap)
    return t


def button(text, kind, click, px=13, w=600):
    b = QPushButton(text); b.setObjectName(kind); b.setFont(font(px, w)); b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda: click()); return b


class MainButton(QAbstractButton):
    """The big button. While updating, it fills up with the real progress."""
    def __init__(self, text, click):
        super().__init__()
        self.part, self.busy = 0.0, False
        self.setText(text); self.setFixedHeight(36); self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda: self.busy or click())

    def show_progress(self, text, part, busy=True):
        self.busy, self.part = busy, part; self.setText(text); self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()); shape = QPainterPath(); shape.addRoundedRect(box, 20, 20)
        p.fillPath(shape, QColor("#F6D5BF" if self.busy else "#AD4617" if self.underMouse() or self.hasFocus() else CORAL))
        if self.busy:
            p.setClipPath(shape); p.fillRect(QRectF(0, 0, box.width() * self.part, box.height()), QColor("#EFA679"))
        p.setPen(QColor(INK if self.busy else "white")); p.setFont(font(15, 800)); p.drawText(box, Qt.AlignCenter, self.text())


def line():
    """A thin divider between parts of one card."""
    f = QFrame(); f.setFixedHeight(1); f.setStyleSheet(f"background: {CREAM}; border: 0;"); return f


class Card(QFrame):
    def __init__(self, gap=8):
        super().__init__()
        self.setObjectName("card")
        self.setStyleSheet(f"#card {{ background: {CARD}; border-radius: 20px; }}")
        self.box = QVBoxLayout(self); self.box.setContentsMargins(16, 11, 16, 11); self.box.setSpacing(gap)


class Chips(QWidget):
    """A row of soft choices. Exactly one is on."""
    def __init__(self, names, now, pick, px=13):
        super().__init__()
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(6)
        self.pick, self.items = pick, {}
        for n in names:
            b = QPushButton(NAMES.get(n, n)); b.setFont(font(px, 600)); b.setCursor(Qt.PointingHandCursor)
            b.setAccessibleName(NAMES.get(n, n)); b.clicked.connect(lambda _=0, n=n: self.choose(n))
            row.addWidget(b, 1); self.items[n] = b
        self.paint(now)

    def paint(self, now):
        for n, b in self.items.items():
            on = n == now
            b.setStyleSheet(f"QPushButton {{ background: {TINT if on else CREAM}; color: {CORAL if on else INK};"
                            f" border: 1px solid {'#F0B48F' if on else CREAM}; border-radius: 14px; padding: 6px 4px; }}"
                            f"QPushButton:focus {{ border: 1px solid {CORAL}; }}")

    def choose(self, n): self.paint(n); self.pick(n)


class Sidebar(QWidget):
    """The pages, down the left side, in groups: Arvox's own, then the agents. Exactly one is on."""
    WIDTH = 150

    def __init__(self, groups, now, pick):
        super().__init__()
        col = QVBoxLayout(self); col.setContentsMargins(0, 2, 0, 0); col.setSpacing(3)
        self.pick, self.items = pick, {}
        for title, names in groups:
            head = label(title.upper(), 11, 800, SOFT); head.setContentsMargins(10, 8, 0, 2); col.addWidget(head)
            for n in names:
                b = QPushButton(NAMES.get(n, n)); b.setFont(font(13, 600)); b.setCursor(Qt.PointingHandCursor)
                b.setAccessibleName(NAMES.get(n, n)); b.clicked.connect(lambda _=0, n=n: self.choose(n)); b.setFocusPolicy(Qt.TabFocus)
                col.addWidget(b); self.items[n] = b
        col.addStretch(); self.setFixedWidth(self.WIDTH); self.paint(now)

    def paint(self, now):
        for n, b in self.items.items():
            on = n == now
            b.setStyleSheet(f"QPushButton {{ background: {TINT if on else 'transparent'}; color: {CORAL if on else INK}; text-align: left;"
                            f" border: 1px solid {'#F0B48F' if on else 'transparent'}; border-radius: 12px; padding: 7px 10px; }}"
                            f"QPushButton:hover {{ background: {TINT}; }} QPushButton:focus {{ border: 1px dashed {SOFT}; }}")     # keyboard focus: dashed, so it never looks chosen

    def choose(self, n): self.paint(n); self.pick(n)


def glide(thing, name, start, end, ms=220, curve=QEasingCurve.OutCubic):
    a = QPropertyAnimation(thing, name, thing); a.setStartValue(start); a.setEndValue(end)
    a.setDuration(1 if calm() else ms); a.setEasingCurve(curve); a.start(QPropertyAnimation.DeleteWhenStopped)
    return a


class Switch(QAbstractButton):
    def __init__(self, on, name, change):
        super().__init__()
        self._at = float(on)
        self.setCheckable(True); self.setChecked(on); self.setFixedSize(42, 24); self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name); self.toggled.connect(change)
        self.toggled.connect(lambda v: glide(self, b"at", self._at, float(v)))

    def set_at(self, v): self._at = v; self.update()
    at = Property(float, lambda self: self._at, set_at)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        off, on = QColor("#DCD2C4"), QColor(LOGO)
        mix = [int(a + (b - a) * self._at) for a, b in zip(off.getRgb()[:3], on.getRgb()[:3])]
        p.setPen(QPen(QColor(CORAL), 1) if self.hasFocus() else Qt.NoPen); p.setBrush(QColor(*mix))
        p.drawRoundedRect(QRectF(1, 1, 40, 22), 11, 11)
        p.setPen(Qt.NoPen); p.setBrush(QColor("white")); p.drawEllipse(QPointF(12 + 18 * self._at, 12), 8, 8)


class Combo(QComboBox):
    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(CORAL), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 17, self.height() / 2
        p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])


class Step(QWidget):
    """Number that pops into a green tick when the step is done."""
    def __init__(self, n):
        super().__init__(); self.n, self.done, self._pop = n, False, 1.0; self.setFixedSize(30, 30)

    def set_pop(self, v): self._pop = v; self.update()
    pop = Property(float, lambda self: self._pop, set_pop)

    def set(self, done):
        if done and not self.done: glide(self, b"pop", .3, 1.0, 420, QEasingCurve.OutBack)
        self.done = done; self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen)
        p.translate(15, 15); p.scale(self._pop, self._pop)
        p.setBrush(QColor(GREEN if self.done else TINT)); p.drawEllipse(QPointF(0, 0), 12, 12)
        if self.done: tick(p, 0, 0, 1, "white", 2.4)
        else:
            p.setPen(QColor(CORAL)); p.setFont(font(13, 800)); p.drawText(QRectF(-15, -15, 30, 30), Qt.AlignCenter, str(self.n))


def tick(p, x, y, k, color, width):
    path = QPainterPath(QPointF(x - 5 * k, y + .5 * k)); path.lineTo(x - 1.5 * k, y + 4 * k); path.lineTo(x + 5 * k, y - 4 * k)
    p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.drawPath(path)


class Logo(QWidget):
    def __init__(self, size, tile=True):
        super().__init__(); self.tile, self.wave = tile, None; self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); s = self.width()
        if self.tile:
            p.setPen(Qt.NoPen); p.setBrush(QColor(LOGO)); p.drawRoundedRect(QRectF(0, 0, s, s), s * .28, s * .28)
        draw_logo(p, s / 2, s / 2, s * (.58 if self.tile else .8), CREAM if self.tile else LOGO, self.wave)


# ---------------------------------------------------------------- the floating pill
class Pill(QWidget):
    """Shows what really happens: your voice as a wave, the raw words, then the clean words."""
    BARS = 17

    def __init__(self, app):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.app = app
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Arvox pill"); self.setCursor(Qt.PointingHandCursor); self.setFixedSize(380, 70)
        self.w, self.h, self.grab, self.moved, self.over, self.hot = 54.0, 26.0, None, False, False, False; self.setMouseTracking(True)
        self.wave, self.heard_at = deque([0.0] * self.BARS, self.BARS), 0
        self.last, self.since = "idle", 0.0
        self.big = QFontMetrics(font(14, 600))
        self.calm = calm()
        self.place()
        for sc in QApplication.screens():                                       # Windows scale or resolution changed: the pill stays on the screen
            sc.logicalDotsPerInchChanged.connect(lambda *_: QTimer.singleShot(300, self.keep_inside)); sc.availableGeometryChanged.connect(lambda *_: QTimer.singleShot(300, self.keep_inside))

    def keep_inside(self):
        area = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        if area.contains(self.geometry()): return
        x = min(max(self.x(), area.left()), area.right() - self.width()); y = min(max(self.y(), area.top()), area.bottom() - self.height() - 8)
        self.move(x, y)

    def place(self):
        x, y = self.app.cfg["x"], self.app.cfg["y"]
        area = QApplication.primaryScreen().availableGeometry()
        if isinstance(x, int) and isinstance(y, int):
            for s in QApplication.screens():
                if s.geometry().contains(x + self.width() // 2, y + self.height() // 2): self.move(x, y); self.keep_inside(); return
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 8)

    # -- mouse
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton: self.grab, self.moved = e.position().toPoint(), False

    def mouseMoveEvent(self, e):
        hot = self.on_stop(e.position())
        if hot != self.hot: self.hot = hot; self.setToolTip("Stop" if hot else "Click to type instead" if self.last in ("job", "live") else ""); self.update()
        if self.grab is None: return
        if (e.position().toPoint() - self.grab).manhattanLength() > 5: self.moved = True
        if self.moved: self.move(e.globalPosition().toPoint() - self.grab)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton: return
        if self.moved: self.app.put(x=self.x(), y=self.y())
        elif self.last == "asked" and self.app.state == "asked":                         # "Was that you?": Yes or No
            yes, no = self.ask_chips(); at = e.position()
            if yes.adjusted(-6, -6, 6, 6).contains(at): self.app.wake_answer(True)
            elif no.adjusted(-6, -6, 6, 6).contains(at): self.app.wake_answer(False)
        elif self.last in ("job", "live") and not self.on_stop(e.position()): self.app.type_instead()
        elif self.on_stop(e.position()) and self.last == "job": self.app.end_job("Stopped")
        elif self.on_stop(e.position()): self.app.stop_live() if self.app.live else self.app.up(front_window())             # what was said so far is used. Esc drops it
        elif self.app.state == "idle" and not self.app.job:
            self.app.set_style(STYLES[(STYLES.index(self.app.cfg["style"]) + 1) % 3])
        self.grab = None

    def enterEvent(self, _): self.over = True
    def leaveEvent(self, _): self.over = False
    def contextMenuEvent(self, e): self.app.menu(e.globalPos())

    # -- motion
    def scene(self):
        a = self.app
        if a.state in ("work", "live") and not a.certain: return "idle"                     # listening is always shown at once: a slow reply never looks like a miss
        if a.state == "held": return "wave" if a.rec.live else "wait"
        if a.state == "work": return "clean" if a.heard else "read"
        if a.state == "done": return "words"
        if a.state == "idle" and a.job: return "job"
        return a.state

    def size_for(self, sc):
        text = {"clean": self.app.heard, "words": self.app.said}.get(sc, self.app.note)
        wide = self.big.horizontalAdvance(text[-80:].replace("\n", " "))
        return {"idle": (62, 30) if self.over else (54, 26), "wait": (74, 32), "wave": (222, 42), "live": (330, 44), "read": (58, 44), "job": (min(352, self.big.horizontalAdvance(self.app.job.say if self.app.job else "") + 104), 42),
                "clean": (min(340, wide + 66), 40), "words": (min(340, wide + 66), 40), "asked": (250, 38)}.get(sc, (min(340, wide + 38), 34))

    def moving(self):
        w, h = self.size_for(self.scene())
        return self.app.state != "idle" or bool(self.app.job) or abs(self.w - w) > .3 or abs(self.h - h) > .3

    def step(self):
        now, sc = time.time(), self.scene()
        if sc != self.last:
            if sc in ("wave", "live"): self.wave.extend([0.0] * self.BARS)
            self.last, self.since = sc, now
        w, h = self.size_for(sc)
        self.w += (w - self.w) * .24; self.h += (h - self.h) * .24
        if sc in ("wave", "live") and now - self.heard_at > .055:            # the real voice, moving right to left
            self.heard_at = now
            self.wave.append(max(.16, self.app.rec.level) ** .7 if self.app.rec.speaking else 0.0)
        self.update()

    # -- drawing
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        sc, x, y, t = self.last if self.app.state != "idle" or self.app.job else "idle", self.width() / 2, self.height() / 2, time.time()
        age = t - self.since
        box = QRectF(x - self.w / 2, y - self.h / 2, self.w, self.h); r = self.h / 2
        p.setPen(Qt.NoPen)
        for i in range(11, 0, -1):                                 # soft shadow under the pill
            p.setBrush(QColor(0, 0, 0, 4)); b = box.adjusted(-i, -i + 3, i, i + 3)
            p.drawRoundedRect(b, b.height() / 2, b.height() / 2)
        body = QLinearGradient(box.topLeft(), box.bottomLeft())    # light falls from above
        body.setColorAt(0, QColor("#FFFFFF")); body.setColorAt(.55, QColor("#FEF9F2")); body.setColorAt(1, QColor("#F8ECDD"))
        edge = "#E9B0A8" if sc == "error" else "#EBCB8F" if sc == "unsure" else "#F0B48F" if sc in ("wave", "read", "clean", "live", "job") else "#E7D9C7"
        p.setPen(QPen(QColor(edge), 1)); p.setBrush(body); p.drawRoundedRect(box, r, r)
        clip = QPainterPath(); clip.addRoundedRect(box.adjusted(1, 1, -1, -1), r, r); p.setClipPath(clip)
        getattr(self, "draw_" + sc, self.draw_note)(p, box, x, y, t, age)

    def draw_idle(self, p, box, x, y, t, age):
        draw_logo(p, x, y, self.h * .56, LOGO)
        if self.app.state in ("held", "live"):                                   # the microphone is in use while the name is checked, and that is never hidden
            p.setPen(Qt.NoPen); p.setBrush(QColor(CORAL)); p.drawEllipse(QPointF(box.right() - 10, y), 3, 3)

    def draw_wait(self, p, box, x, y, t, age):
        p.setPen(Qt.NoPen); p.setBrush(QColor("#CDBFAE"))
        for i in range(3): p.drawEllipse(QPointF(x + (i - 1) * 13, y), 2.8, 2.8)

    def bar_x(self, x, i): return x + (i - (self.BARS - 1) / 2) * 6.4

    def draw_wave(self, p, box, x, y, t, age):
        p.setPen(Qt.NoPen); p.setBrush(QColor(225, 106, 50, 255 if self.calm else int(175 + 80 * math.sin(t * 5))))
        p.drawEllipse(QPointF(box.left() + 18, y), 4, 4)            # recording light
        for i, v in enumerate(self.wave):
            c = QColor(LOGO if v else "#E3CDBB"); half = v * 13
            p.setPen(QPen(c, 3.4, Qt.SolidLine, Qt.RoundCap)); bx = self.bar_x(x - 24, i)
            p.drawLine(QPointF(bx, y - half), QPointF(bx, y + half + .01))
        s = int(t - self.app.held_at)
        p.setPen(QColor(SOFT)); p.setFont(font(12, 600))
        p.drawText(QRectF(box.right() - 74, box.top(), 32, box.height()), Qt.AlignCenter, f"{s // 60}:{s % 60:02d}")
        c = self.stop_at(); p.setPen(Qt.NoPen); p.setBrush(QColor("#A8441A" if self.hot else CORAL)); p.drawEllipse(c, 14, 14)      # the stop button
        p.setBrush(QColor(CARD)); p.drawRoundedRect(QRectF(c.x() - 5, c.y() - 5, 10, 10), 2.5, 2.5)

    def draw_live(self, p, box, x, y, t, age):
        """The voice on the left, what is being done in the middle, and the stop button. It stays while the user talks and Arvox works."""
        p.setPen(Qt.NoPen); p.setBrush(QColor(225, 106, 50, 255 if self.calm else int(175 + 80 * math.sin(t * 5)))); p.drawEllipse(QPointF(box.left() + 17, y), 4, 4)
        for i, v in enumerate(list(self.wave)[-9:]):
            half = v * 12; bx = box.left() + 31 + i * 5.6; p.setPen(QPen(QColor(LOGO if v else "#E3CDBB"), 3, Qt.SolidLine, Qt.RoundCap)); p.drawLine(QPointF(bx, y - half), QPointF(bx, y + half + .01))
        s, left = self.app.live, 92; state, note, _ = s.news() if s else ("", "", 0); job = self.app.job
        if s and s.doing: self.ring(p, box.left() + 96, y, 6.5, 2, t); left, text, color = 112, s.doing, "#9A8F82"
        elif job and state != "done": (self.ring(p, box.left() + 96, y, 6.5, 2, t) if not job.paused() else None); left, text, color = 92 if job.paused() else 112, job.say, INK
        elif state == "done": tick(p, box.left() + 97, y, .8, GREEN, 2.4); left, text, color = 112, note, INK
        elif state: text, color = note, RED if state == "error" else AMBER if state == "unsure" else INK
        else: text, color = "Listening. Just talk", "#9A8F82"
        room = QRectF(box.left() + left, box.top(), box.width() - left - 44, box.height()); p.setPen(QColor(color)); p.setFont(font(13, 600))
        p.drawText(room, Qt.AlignVCenter | Qt.AlignLeft, QFontMetrics(font(13, 600)).elidedText(" ".join(text.split()), Qt.ElideRight if state else Qt.ElideLeft, int(room.width())))
        c = self.stop_at(); p.setPen(Qt.NoPen); p.setBrush(QColor("#A8441A" if self.hot else CORAL)); p.drawEllipse(c, 14, 14)
        p.setBrush(QColor(CARD)); p.drawRoundedRect(QRectF(c.x() - 5, c.y() - 5, 10, 10), 2.5, 2.5)

    def draw_job(self, p, box, x, y, t, age):
        """What Arvox is doing on its own, with the button that ends it."""
        job = self.app.job
        if not job: return
        if job.paused():
            p.setPen(Qt.NoPen); p.setBrush(QColor(CORAL))
            for i in (0, 1): p.drawRoundedRect(QRectF(box.left() + 18 + i * 7, y - 6, 4, 12), 1.6, 1.6)
        else: self.ring(p, box.left() + 24, y, 7.5, 2.2, t)
        p.setPen(QColor(INK)); p.setFont(font(14, 600)); room = box.width() - 92
        p.drawText(QRectF(box.left() + 44, box.top(), room, box.height()), Qt.AlignVCenter | Qt.AlignLeft, self.big.elidedText(job.say, Qt.ElideRight, int(room)))
        c = self.stop_at(); p.setPen(Qt.NoPen); p.setBrush(QColor("#A8441A" if self.hot else CORAL)); p.drawEllipse(c, 13, 13)
        p.setBrush(QColor(CARD)); p.drawRoundedRect(QRectF(c.x() - 4.5, c.y() - 4.5, 9, 9), 2.2, 2.2)

    def stop_at(self): return QPointF(self.width() / 2 + self.w / 2 - 21, self.height() / 2)
    def on_stop(self, spot): c = self.stop_at(); return self.last in ("wave", "live", "job") and math.hypot(spot.x() - c.x(), spot.y() - c.y()) < 19

    def ring(self, p, x, y, r, dot, t, start=None):
        """Eight dots turning in a circle. With start, they fly in from the places of the wave."""
        p.setPen(Qt.NoPen); turn = 0 if self.calm else t * 5.6
        for i in range(8):
            a = turn + i * math.pi / 4
            dx, dy = x + r * math.cos(a), y + r * math.sin(a)
            if start is not None and start < 1:
                k = 1 - (1 - start) ** 3; dx, dy = (x + (i - 3.5) * 16) * (1 - k) + dx * k, y * (1 - k) + dy * k
            c = QColor(LOGO); c.setAlphaF(.22 + .78 * (((i + (int(t * 9) if self.calm else 0)) % 8) / 7) ** 1.5); p.setBrush(c)
            p.drawEllipse(QPointF(dx, dy), dot * (.62 + .38 * i / 7), dot * (.62 + .38 * i / 7))

    def draw_read(self, p, box, x, y, t, age):
        """The wave gathers into a circle of dots that turns while the speech is being understood."""
        self.ring(p, x, y, 11, 3.1, t, 1 if self.calm else min(1, age / .3))

    def words(self, p, box, y, text, left, paint):
        """One line of words. When it is too long, the newest words stay visible."""
        p.setFont(font(14, 600))
        text = " ".join(text.split())[-80:]
        room = box.width() - left - 20
        wide = self.big.horizontalAdvance(text)
        x0 = box.left() + left + min(0, room - wide)
        gap = self.big.horizontalAdvance(" ")
        p.save(); p.setClipRect(QRectF(box.left() + left - 2, box.top(), room + 6, box.height()), Qt.IntersectClip)
        for i, w in enumerate(text.split(" ")):
            ww = self.big.horizontalAdvance(w)
            if x0 > box.left() + left - 6: paint(i, w, x0, ww)     # half cut words are not shown
            x0 += ww + gap
        p.restore()

    def draw_clean(self, p, box, x, y, t, age):
        """The raw words, with a warm light moving over them while the AI cleans."""
        light = box.left() - 40 + (age * .9 % 1.2) * (box.width() + 80)
        base = y + self.big.ascent() / 2 - 2

        def paint(i, w, wx, ww):
            near = max(0.0, 1 - abs(wx + ww / 2 - light) / 55)
            extra = re.fullmatch(r"(u+m+|u+h+|h+m+|matlab)[,.]*", w.lower())
            a, b = QColor("#9A8F82"), QColor(LOGO)
            c = QColor(*[int(m + (n - m) * near) for m, n in zip(a.getRgb()[:3], b.getRgb()[:3])])
            if extra: c.setAlphaF(max(.15, 1 - age * 2.2))           # fillers fade away
            p.setPen(c); p.drawText(QPointF(wx, base - 1.6 * near), w)
        self.ring(p, box.left() + 23, y, 7, 2.1, t); self.words(p, box, y, self.app.heard, 41, paint)

    def draw_words(self, p, box, x, y, t, age):
        """The clean words land one by one."""
        grow = 1 if self.calm else min(1, age / .22); grow = 1 - (1 - grow) ** 3
        p.setPen(Qt.NoPen); p.setBrush(QColor(GREEN)); p.drawEllipse(QPointF(box.left() + 23, y), 10 * grow, 10 * grow)
        if grow > .5: tick(p, box.left() + 23, y, .85 * grow, "white", 2.2)
        base = y + self.big.ascent() / 2 - 2
        count = len(" ".join(self.app.said.split())[-80:].split(" "))
        gap = min(.07, .6 / count)

        def paint(i, w, wx, ww):
            k = 1 if self.calm else max(0.0, min(1.0, (age - .05 - i * gap) / .16))
            c = QColor(INK); c.setAlphaF(k); p.setPen(c); p.drawText(QPointF(wx, base + 9 * (1 - k) ** 2), w)
        self.words(p, box, y, self.app.said, 41, paint)

    def ask_chips(self):
        """Where Yes and No are, in "Was that you?"."""
        x, y = self.width() / 2 + self.w / 2, self.height() / 2
        return QRectF(x - 104, y - 12, 46, 24), QRectF(x - 52, y - 12, 42, 24)

    def draw_asked(self, p, box, x, y, t, age):
        """After a doubtful wake that brought no words: one tap tells Arvox whether it was the user."""
        p.setPen(QColor(INK)); p.setFont(font(13, 600))
        p.drawText(QRectF(box.left() + 16, box.top(), box.width() - 120, box.height()), Qt.AlignVCenter | Qt.AlignLeft, self.app.note)
        for r, text, color in zip(self.ask_chips(), ("Yes", "No"), (GREEN, SOFT)):
            p.setPen(Qt.NoPen); p.setBrush(QColor(TINT)); p.drawRoundedRect(r, 12, 12)
            p.setPen(QColor(color)); p.setFont(font(12, 700)); p.drawText(r, Qt.AlignCenter, text)

    def draw_note(self, p, box, x, y, t, age):
        p.setPen(QColor(RED if self.app.state == "error" else AMBER if self.app.state == "unsure" else INK)); p.setFont(font(14, 600))
        p.drawText(box, Qt.AlignCenter, self.app.note)


# ---------------------------------------------------------------- the update popup
class Popup(QWidget):
    """Tells the user about a new version, or that there is none. It never takes the cursor away from their work."""
    def __init__(self, app, new, title="A new Arvox is ready"):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.app, self.new = app, new
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Arvox update"); self.setFixedWidth(372)
        out = QVBoxLayout(self); out.setContentsMargins(30, 26, 30, 32); out.setSpacing(7)
        row = QHBoxLayout(); row.setSpacing(12); self.logo = Logo(38); row.addWidget(self.logo)
        names = QVBoxLayout(); names.setSpacing(0); names.addWidget(label(title, 16, 800))
        size = f"Version {new['version']}, {new['size'] / 1e6:.0f} MB" if new else f"You have version {VERSION}"
        names.addWidget(label(size, 12, 400, SOFT)); row.addLayout(names, 1)
        out.addLayout(row)
        for line in (new.get("news") or ["Your keys and settings stay as they are."]) if new else []:
            t = label("\u2022  " + line, 13, 400, INK, True); t.setTextFormat(Qt.PlainText); out.addWidget(t)
        row = QHBoxLayout(); row.setSpacing(8); row.setContentsMargins(0, 6, 0, 0)
        wait = button("Later" if new else "OK", "soft", self.later if new else self.close, 14)
        wait.setFixedHeight(36); row.addWidget(wait, 1)
        if new: go = MainButton("Update now", self.go); go.setFixedHeight(36); row.addWidget(go, 2)
        out.addLayout(row)

    def appear(self):
        self.adjustSize(); x, y = self.place()
        w = self.app.window
        if w and w.isVisible() and not w.isMinimized():
            mid = w.frameGeometry().center(); x, y = mid.x() - self.width() // 2, mid.y() - self.height() // 2
        self.move(x, y); self.show()
        glide(self, b"pos", QPointF(x, y + 26).toPoint(), QPointF(x, y).toPoint(), 380, QEasingCurve.OutBack)

    def place(self):
        """Moves it next to the pill."""
        pill, area = self.app.pill.geometry(), self.app.pill.screen().availableGeometry()
        x = max(area.left(), min(pill.center().x() - self.width() // 2, area.right() - self.width()))
        y = pill.top() - self.height() + 26
        if y < area.top(): y = pill.bottom() - 20                  # the pill sits at the top of the screen
        y = max(area.top(), min(y, area.bottom() - self.height()))  # always whole on the screen, never under the taskbar
        self.move(x, y); return x, y

    def later(self): self.app.put(later=[self.new["version"], time.time() + 86400]); self.close()
    def go(self): self.close(); self.app.start_update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen)
        box = QRectF(self.rect()).adjusted(12, 10, -12, -16)
        for i in range(12, 0, -1): p.setBrush(QColor(0, 0, 0, 4)); p.drawRoundedRect(box.adjusted(-i, -i + 4, i, i + 4), 20 + i, 20 + i)
        p.setBrush(QColor(CARD)); p.setPen(QPen(QColor("#EBDCCB"), 1)); p.drawRoundedRect(box, 20, 20)


class Typing(QWidget):
    """A small box beside the pill, for saying it without a voice. It hands the cursor back afterwards."""
    def __init__(self, app):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.NoDropShadowWindowHint); self.app, self.back, self.over = app, 0, True
        self.setAttribute(Qt.WA_TranslucentBackground); self.setWindowTitle("Arvox typing"); self.setFixedWidth(420)
        out = QVBoxLayout(self); out.setContentsMargins(26, 22, 26, 30); self.line = QLineEdit(); self.line.setFont(font(14)); self.line.setMaxLength(300); self.line.returnPressed.connect(self.send); out.addWidget(self.line)

    def appear(self, words):
        now = front_window(); self.back = now if now and screen.title(now) != "Arvox typing" else self.back; self.over = False
        self.line.clear(); self.line.setPlaceholderText(words); self.adjustSize(); Popup.place(self); self.show(); self.raise_(); self.activateWindow(); self.line.setFocus()
        if WIN: screen.bring(int(self.winId()))

    def finish(self, text=""):
        """Hides it and brings the user's window back, before anything is done in it."""
        if self.over: return
        self.over = True; self.hide()
        if self.back and WIN: screen.bring(self.back)
        self.app.typed_in(text)

    def send(self): self.finish(self.line.text().strip())
    def changeEvent(self, e):
        if e.type() == e.Type.ActivationChange and self.isVisible() and not self.isActiveWindow(): QTimer.singleShot(150, lambda: self.isVisible() and not self.isActiveWindow() and self.leave())
        super().changeEvent(e)
    def leave(self): self.back = 0; self.finish()                              # the user went somewhere else, so nothing is brought back
    def paintEvent(self, e): Popup.paintEvent(self, e)


# ---------------------------------------------------------------- the window
class Window(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.check_id, self.mic_test, self.takes, self.got, self.name_only = 0, None, None, [], False
        self.teach_clock = QTimer(self); self.teach_clock.timeout.connect(self.teach_step)
        self.setWindowTitle(APP); self.setStyleSheet(f"Window {{ background: {CREAM}; }}")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedWidth(468 + Sidebar.WIDTH + 12)
        out = QVBoxLayout(self); out.setContentsMargins(18, 12, 18, 8); out.setSpacing(8)

        top = QHBoxLayout(); top.setSpacing(11)
        top.addWidget(Logo(40))
        names = QVBoxLayout(); names.setSpacing(0)
        names.addWidget(label("Arvox", 20, 800)); names.addWidget(label("by Atharv Gupta", 12, 400, SOFT))
        top.addLayout(names); top.addStretch()
        top.addWidget(label("Voice", 12, 600, SOFT))                       # Arvox's voice, right by its name: for talking back and reading aloud
        self.head_voice = Combo(); self.head_voice.setFixedWidth(210); self.head_voice.setAccessibleName("Arvox's voice"); self.head_voice.setToolTip("The voice Arvox talks and reads with")
        top.addWidget(self.head_voice)
        out.addLayout(top)
        self.tabs = Sidebar([("Arvox", TABS), ("Agents", agents_ui.TABS)], "Set up", self.show_tab)
        self.pages = QStackedWidget()
        self.scroll = QScrollArea(); self.scroll.setWidget(self.pages); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.NoFrame)        # a small screen, or Windows set to 125% or 150%: the page scrolls instead of being cut
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }"
                                  f"QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 0 4px 2px; }} QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 3px; min-height: 30px; }}"
                                  f"QScrollBar::handle:vertical:hover {{ background: {SOFT}; }} QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}")
        body = QHBoxLayout(); body.setSpacing(12); body.addWidget(self.tabs, 0, Qt.AlignTop); body.addWidget(self.scroll, 1); out.addLayout(body)
        self.pages.addWidget(self.setup_page()); self.pages.addWidget(self.do_page()); self.pages.addWidget(self.prefs_page()); self.pages.addWidget(self.about_page()); self.pages.addWidget(self.voice_page()); self.show_voice()
        self.agent_pages = agents_ui.Pages(self, KIT)
        for pg in self.agent_pages.build(): self.pages.addWidget(pg)              # after the voice page: Chat, Agents, Dashboard, Data sources, Logs, Engine
        self.pages.currentChanged.connect(lambda _: QTimer.singleShot(0, self.fit))
        self.main = MainButton("Done", self.main_clicked); out.addWidget(self.main)
        row = QHBoxLayout(); row.setContentsMargins(4, 0, 4, 0)
        star = self.star = button("\u2605  Star on GitHub", "link", lambda: webbrowser.open(GITHUB)); star.setToolTip(GITHUB)
        row.addWidget(star); row.addStretch()
        self.ver = button("", "link", lambda: app.look_for_update(True)); self.ver.setToolTip("Check for updates")
        row.addWidget(self.ver); out.addLayout(row)

        self.typing = QTimer(self, singleShot=True, interval=700); self.typing.timeout.connect(self.check_key)
        self.load_provider(); self.refresh(); self.show_update(); self.fit()
        for sc in QApplication.screens():                                       # Windows scale or resolution changed: measured again, never left cut or too big
            sc.logicalDotsPerInchChanged.connect(lambda *_: QTimer.singleShot(250, self.fit)); sc.availableGeometryChanged.connect(lambda *_: QTimer.singleShot(250, self.fit))

    def fit(self):
        """The window is as tall as the page on show, not as tall as the longest page, and never taller than the screen."""
        for i in range(self.pages.count()):
            p = self.pages.widget(i)
            p.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred if i == self.pages.currentIndex() else QSizePolicy.Ignored)
            p.updateGeometry()
        m = self.layout().contentsMargins(); inner = self.width() - m.left() - m.right() - Sidebar.WIDTH - 12
        page, ph = self.pages.currentWidget(), 0
        L = page.layout()
        if L:                                                                   # each card measured at the real width, so wrapped text is counted and nothing is cut
            parts = []
            for i in range(L.count()):
                w = L.itemAt(i).widget()
                if not w or w.isHidden(): continue
                hw = w.layout().totalHeightForWidth(inner) if w.layout() else -1
                parts.append(max(hw, w.minimumSizeHint().height()) if hw > 0 else w.sizeHint().height())
            ph = sum(parts) + L.spacing() * max(len(parts) - 1, 0)
        if ph <= 0: ph = self.pages.sizeHint().height()
        self.pages.setFixedWidth(inner); self.pages.setFixedHeight(ph); self.scroll.setFixedHeight(ph)          # as wide as the window, never wider: nothing is cut at the right
        self.layout().activate()
        h = self.layout().totalSizeHint().height()
        if h <= 0: h = self.sizeHint().height()
        room = self.screen().availableGeometry().height() - 60 if self.screen() else 0
        if room and h > room:                                                   # the page scrolls; the buttons below it stay in sight
            self.pages.setFixedWidth(inner - 10)                                 # room for the slim scroll bar
            self.scroll.setFixedHeight(max(90, ph - (h - room))); self.layout().activate(); h = min(self.layout().totalSizeHint().height(), room)
        self.setFixedHeight(h)

    # -- page 1
    def setup_page(self):
        page = QWidget(); col = QVBoxLayout(page); col.setContentsMargins(0, 0, 0, 0); col.setSpacing(7)

        c = Card(); row = QHBoxLayout(); row.setSpacing(11)
        self.s1 = Step(1); row.addWidget(self.s1)
        words = QVBoxLayout(); words.setSpacing(0)
        words.addWidget(label("Microphone", 15, 800))
        self.mic_text = label("Listens only while you hold the shortcut.", 13, 400, SOFT, True); words.addWidget(self.mic_text)
        row.addLayout(words, 1)
        self.wave = Logo(34, tile=False); self.wave.wave = [.06] * 5; self.wave.hide(); row.addWidget(self.wave)
        self.mic_btn = button("Turn on", "soft", self.try_mic); row.addWidget(self.mic_btn)
        c.box.addLayout(row); col.addWidget(c)

        c = Card(9); row = QHBoxLayout(); row.setSpacing(11)
        self.s2 = Step(2); row.addWidget(self.s2); row.addWidget(label("AI key", 15, 800)); row.addStretch()
        self.get = button("Get a free key", "link", lambda: webbrowser.open(PROVIDERS[self.app.cfg["provider"]]["keys"]))
        row.addWidget(self.get); c.box.addLayout(row)
        self.prov = Chips(list(PROVIDERS), self.app.cfg["provider"], self.pick_provider, 11); c.box.addWidget(self.prov)
        self.link = QLineEdit(); self.link.setFont(font(13)); self.link.setPlaceholderText("Provider link, like https://.../v1")
        self.link.setText(self.app.cfg["custom_url"]); self.link.textEdited.connect(self.link_edited)
        c.box.addWidget(self.link)
        self.key = QLineEdit(); self.key.setFont(font(14)); self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("Paste your key here"); self.key.textEdited.connect(lambda _: self.typing.start())
        c.box.addWidget(self.key)
        row = QHBoxLayout(); row.setSpacing(8)
        self.key_text = label("", 12, 400, SOFT, True); row.addWidget(self.key_text, 1)
        self.fetch = button("Fetch models", "soft", self.fetch_models, 12); row.addWidget(self.fetch); c.box.addLayout(row)
        self.picks = QWidget(); row = QHBoxLayout(self.picks); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(8)
        self.voice, self.text = Combo(), Combo()
        for box, name, slot in ((self.voice, "Voice", "voice_model"), (self.text, "Text", "text_model")):
            box.setFont(font(12)); box.view().setFont(font(12)); box.setAccessibleName(name + " model")
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); box.setMinimumContentsLength(8)
            box.activated.connect(lambda _, b=box, s=slot: self.pick_model(b, s)); row.addWidget(box, 1)
        self.picks.hide(); c.box.addWidget(self.picks); col.addWidget(c)

        c = Card(9); row = QHBoxLayout(); row.setSpacing(11)
        self.s3 = Step(3); row.addWidget(self.s3)
        self.try_text = label("", 15, 800); row.addWidget(self.try_text); row.addStretch(); c.box.addLayout(row)
        self.trial = QPlainTextEdit(); self.trial.setFont(font(14)); self.trial.setFixedHeight(66)
        self.trial.setPlaceholderText("Click here to try it.")
        self.trial.setTabChangesFocus(True); c.box.addWidget(self.trial); col.addWidget(c)
        col.addStretch()
        return page

    # -- page 2
    def do_page(self):
        page = QWidget(); col = QVBoxLayout(page); col.setContentsMargins(0, 0, 0, 0); col.setSpacing(7)
        c = Card(2); row = QHBoxLayout(); row.addWidget(label("Voice commands", 15, 800)); row.addStretch()
        self.one_key = label("", 12, 400, SOFT); row.addWidget(self.one_key); c.box.addLayout(row)
        for words, what in SAY:
            row = QHBoxLayout(); row.addWidget(label(words, 13, 600)); row.addStretch(); row.addWidget(label(what, 12, 400, SOFT)); c.box.addLayout(row)
        c.box.addWidget(label("Anything else is typed. To type a command, begin with \u201cLikho\u201d.", 12, 400, SOFT)); col.addWidget(c)
        c = Card(4); row = QHBoxLayout(); row.setSpacing(8); row.addWidget(label("Files by voice", 14, 600)); row.addStretch()
        self.more = button("Add folder", "soft", self.add_folder, 12); row.addWidget(self.more)
        row.addWidget(Switch(self.app.cfg["files"], "Files by voice", self.use_files)); c.box.addLayout(row)
        self.where = label("", 12, 400, SOFT, True); self.where.setTextFormat(Qt.PlainText); c.box.addWidget(self.where); self.show_folders()
        c.box.addWidget(line()); row = QHBoxLayout(); row.setSpacing(10); words = QVBoxLayout(); words.setSpacing(0); words.addWidget(label("Live mode", 14, 600))
        self.live_text = label("", 12, 400, SOFT, True); words.addWidget(self.live_text); row.addLayout(words, 1)
        row.addWidget(Switch(self.app.cfg["live"], "Live mode", self.app.use_live)); c.box.addLayout(row)
        c.box.addWidget(line()); row = QHBoxLayout(); row.setSpacing(10); words = QVBoxLayout(); words.setSpacing(0); words.addWidget(label("Learn my PC", 14, 600))
        words.addWidget(label("Apps, files and downloads, read only. It stays on this PC.", 12, 400, SOFT, True)); row.addLayout(words, 1)
        row.addWidget(Switch(self.app.cfg.get("index", False), "Learn my PC", self.app.set_index)); c.box.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(10); row.addWidget(label("Bookmarks too (names and addresses only)", 12, 400)); row.addStretch()
        row.addWidget(Switch(self.app.cfg.get("index_bookmarks", False), "Bookmarks", lambda on: self.app.set_index("bookmarks" if on else "no bookmarks"))); c.box.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(10); row.addWidget(label("Browser history too (titles and addresses, 90 days)", 12, 400)); row.addStretch()
        row.addWidget(Switch(self.app.cfg.get("index_history", False), "History", lambda on: self.app.set_index("history" if on else "no history"))); c.box.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(10); row.addWidget(label("Memory limit", 12, 400)); row.addStretch()
        self.limit = QComboBox(); self.limit.addItems(["250 MB", "500 MB", "1000 MB", "2000 MB"]); self.limit.setCurrentText(f"{int(self.app.cfg.get('memory_mb') or 500)} MB")
        self.limit.currentTextChanged.connect(lambda t: (self.app.put(memory_mb=int(t.split()[0])), self.app.brain and setattr(self.app.brain, "limit_mb", int(t.split()[0]))))
        self.limit.setFixedHeight(28); row.addWidget(self.limit); c.box.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(10); row.addWidget(label("Lock: Windows Hello or PIN to delete", 12, 400)); row.addStretch()
        pin = button("Set PIN", "soft", self.app.choose_pin, 12); pin.setFixedHeight(26); row.addWidget(pin)
        import vault
        self.lock_switch = Switch(bool(vault.lock_settings().get("on", True)), "Memory lock", self.app.set_lock); row.addWidget(self.lock_switch); c.box.addLayout(row); col.addWidget(c)
        col.addStretch()
        return page

    # -- page 3
    def prefs_page(self):
        cfg, app = self.app.cfg, self.app
        page = QWidget(); col = QVBoxLayout(page); col.setContentsMargins(0, 0, 0, 0); col.setSpacing(7)
        c = Card(7)
        row = QHBoxLayout(); row.addWidget(label("Shortcut", 14, 600)); row.addStretch()
        self.hot = label(cfg["hotkey"], 14, 800); row.addWidget(self.hot)
        self.change = button("Change", "soft", self.catch_key); row.addWidget(self.change); c.box.addLayout(row)
        self.hot_chips = Chips(shortcut.SUGGESTED, cfg["hotkey"], self.set_hotkey, 12); c.box.addWidget(self.hot_chips)
        self.hot_text = label("", 12, 400, SOFT, True); self.hot_text.hide(); c.box.addWidget(self.hot_text)
        row = QHBoxLayout(); row.addWidget(label("Language", 14, 600)); row.addStretch()
        lang = Chips(list(LANGS), cfg["language"], lambda v: app.put(language=v)); lang.setFixedWidth(200)
        row.addWidget(lang); c.box.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(10); words = QVBoxLayout(); words.setSpacing(0)
        words.addWidget(label(f"Say \u201c{app.wake_word()}\u201d to start", 14, 600))
        words.addWidget(label("The mic stays on. Only this PC listens for the name.", 12, 400, SOFT)); row.addLayout(words, 1)
        row.addWidget(Switch(cfg["hey"], f"Say {app.wake_word()} to start", app.set_hey)); c.box.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(10); words = QVBoxLayout(); words.setSpacing(0); words.addWidget(label("Listen only to my voice", 14, 600))
        self.me_text = label("", 12, 400, SOFT); words.addWidget(self.me_text); row.addLayout(words, 1)
        self.me_btn = button("", "soft", self.open_voice, 12); row.addWidget(self.me_btn)
        self.me_switch = Switch(cfg["only_me"] and app.owner is not None, "Listen only to my voice", app.use_voice); row.addWidget(self.me_switch); c.box.addLayout(row)
        col.addWidget(c)

        c = Card(10); row = QHBoxLayout(); row.addWidget(label("Writing style", 14, 600)); row.addStretch()
        self.style_text = label("", 12, 400, SOFT); row.addWidget(self.style_text); c.box.addLayout(row)
        self.style_chips = Chips(STYLES, cfg["style"], self.pick_style); c.box.addWidget(self.style_chips)
        words = QLineEdit(cfg["words"]); words.setFont(font(13)); words.setPlaceholderText("Custom words: names and brands to spell right")
        words.setAccessibleName("Custom words")
        words.setMaxLength(400); words.textEdited.connect(lambda v: app.put(words=v.strip())); c.box.addWidget(words)
        col.addWidget(c)

        c = Card(11)
        for text, on, change in [
                ("Fastest key first, others as backup", cfg["backup"], lambda v: app.put(backup=v)),
                ("Instant commands: short ones heard on this PC", cfg.get("instant", True), lambda v: app.put(instant=v)),
                ("Start with Windows", starts_with_windows(), lambda v: starts_with_windows(v))]:
            row = QHBoxLayout(); row.addWidget(label(text, 14, 400)); row.addStretch()
            row.addWidget(Switch(on, text, change)); c.box.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(10)
        words = QVBoxLayout(); words.setSpacing(0); words.addWidget(label("Update notifications", 14, 600))
        self.news_text = label("Get a popup when new features are out.", 12, 400, SOFT); words.addWidget(self.news_text)
        row.addLayout(words, 1)
        self.look = button("Check now", "soft", lambda: app.look_for_update(True), 12); row.addWidget(self.look)
        row.addWidget(Switch(cfg["notify"], "Update notifications", lambda v: app.put(notify=v)))
        c.box.addLayout(row); col.addWidget(c)
        col.addWidget(self.talk_card()); col.addWidget(self.a11y_card()); col.addStretch()
        self.style_hint(cfg["style"])
        return page

    def talk_card(self):
        """Arvox talks back: on or off, what it calls the person, and its manner (reply.py makes each reply for the moment)."""
        cfg = self.app.cfg; c = Card()
        row = QHBoxLayout(); words = QVBoxLayout(); words.setSpacing(0)
        words.addWidget(label("Arvox talks back", 15, 800))
        words.addWidget(label("A short spoken reply to each command, made by your AI for that moment. What you say goes to your AI provider for it.", 12, 400, SOFT, True))
        row.addLayout(words, 1); row.addWidget(Switch(cfg.get("talk_back", False), "Arvox talks back", lambda on: self.app.put(talk_back=on))); c.box.addLayout(row)
        row = QHBoxLayout(); row.addWidget(label("Call me", 13, 600))
        self.call_me = QLineEdit(cfg.get("call_me", "")); self.call_me.setPlaceholderText("Your name, like Atharv, or Boss, or Bhai"); self.call_me.setFont(font(13))
        self.call_me.setStyleSheet(f"QLineEdit {{ background: {CREAM}; border: 1px solid {LINE}; border-radius: 10px; padding: 6px 9px; color: {INK}; }}")
        self.call_me.editingFinished.connect(lambda: self.app.put(call_me=self.call_me.text().strip()[:40])); row.addWidget(self.call_me, 1); c.box.addLayout(row)
        names = list(reply.MANNERS) + ["Own words"]
        self.manner_chips = Chips(names, cfg.get("talk_manner", "Friendly") if cfg.get("talk_manner") in names else "Friendly", self.set_manner, 12); c.box.addWidget(self.manner_chips)
        self.talk_own = QLineEdit(cfg.get("talk_own", "")); self.talk_own.setPlaceholderText("How Arvox should talk, like: like my elder brother, in short sentences")
        self.talk_own.setFont(font(13)); self.talk_own.setStyleSheet(self.call_me.styleSheet()); self.talk_own.setVisible(cfg.get("talk_manner") == "Own words")
        self.talk_own.editingFinished.connect(lambda: self.app.put(talk_own=self.talk_own.text().strip()[:300])); c.box.addWidget(self.talk_own)
        row = QHBoxLayout(); self.talk_try = button("Try it", "soft", self.try_talk); row.addWidget(self.talk_try)
        self.talk_note = label("", 12, 400, SOFT, True); row.addWidget(self.talk_note, 1); c.box.addLayout(row)
        return c

    def set_manner(self, name):
        self.app.put(talk_manner=name); self.talk_own.setVisible(name == "Own words"); QTimer.singleShot(0, self.fit)

    def try_talk(self):
        """One reply, as if the person had said "YouTube pe sad song lagao": heard, and shown."""
        self.app.put(call_me=self.call_me.text().strip()[:40], talk_own=self.talk_own.text().strip()[:300])
        self.talk_note.setText("Making a reply\u2026")

        def run():
            text = reply.make(self.app.router, providers(self.app.cfg), "YouTube pe sad song lagao", "Playing a sad song on YouTube", self.app.cfg)
            def done():
                self.talk_note.setText(f"\u201c{text}\u201d" if text else "No reply came. Check your AI key on the first page.")
                if text: guide.voice.say(text)
            self.app.events.put(("call", done))
        threading.Thread(target=run, daemon=True).start()

    def a11y_card(self):
        """Accessibility: the reading voice and speed, high contrast and bigger text."""
        cfg, app = self.app.cfg, self.app
        c = Card(7)
        c.box.addWidget(label("Accessibility", 14, 600))
        row = QHBoxLayout(); row.addWidget(label("Reading voice", 13, 400)); row.addStretch()
        self.voice_box = Combo(); self.voice_box.setFixedWidth(220); self.voice_box.setAccessibleName("Reading voice")
        names = ["Windows default"] + guide.voice.voices()
        self.voice_box.addItems(names); self.voice_box.setCurrentIndex(max(0, names.index(cfg["a11y_voice"])) if cfg["a11y_voice"] in names else 0)
        self.voice_box.currentTextChanged.connect(lambda v: self.set_voice("" if v == "Windows default" else v)); row.addWidget(self.voice_box); c.box.addLayout(row)
        self.fill_head_voice(names)
        row = QHBoxLayout(); row.addWidget(label("Reading speed", 13, 400)); row.addStretch()
        speeds = {"Slow": -3, "Normal": 0, "Fast": 3}; now = next((k for k, v in speeds.items() if v == int(cfg["a11y_rate"] or 0)), "Normal")
        sp = Chips(list(speeds), now, lambda v: self.set_rate(speeds[v]), 12); sp.setFixedWidth(210); row.addWidget(sp); c.box.addLayout(row)
        row = QHBoxLayout(); row.addWidget(label("Hear a sample", 13, 400)); row.addStretch()
        row.addWidget(button("Listen", "soft", lambda: guide.voice.say("This is how Arvox reads to you."), 12)); c.box.addLayout(row)
        row = QHBoxLayout(); words = QVBoxLayout(); words.setSpacing(0); words.addWidget(label("High contrast", 13, 400))
        words.addWidget(label("Black, white and yellow. Follows Windows until you choose.", 12, 400, SOFT, True)); row.addLayout(words, 1)
        hc = cfg["a11y_contrast"] if cfg["a11y_contrast"] is not None else high_contrast_on()
        row.addWidget(Switch(bool(hc), "High contrast", lambda v: self.set_look(a11y_contrast=v))); c.box.addLayout(row)
        row = QHBoxLayout(); row.addWidget(label("Bigger text", 13, 400)); row.addStretch()
        row.addWidget(Switch(bool(cfg["a11y_text"]), "Bigger text", lambda v: self.set_look(a11y_text=v))); c.box.addLayout(row)
        self.a11y_note = label("Keyboard: Tab moves, Space or Enter presses, Ctrl+Tab changes the page, Esc closes.", 12, 400, SOFT, True); c.box.addWidget(self.a11y_note)
        return c

    def set_voice(self, name, hear=False):
        """One voice for talking back and reading aloud; the menu by the logo and the one in Accessibility always agree."""
        self.app.put(a11y_voice=name); guide.voice.name = name
        shown = name or "Windows default"
        for box in (getattr(self, "head_voice", None), getattr(self, "voice_box", None)):
            if box is not None and box.currentText() != shown:
                box.blockSignals(True); i = box.findText(shown); box.setCurrentIndex(max(0, i)); box.blockSignals(False)
        if hear: guide.voice.say("Hi" + (f" {self.app.cfg.get('call_me')}" if self.app.cfg.get("call_me") else "") + ", main Arvox hoon. Ye meri nayi aawaaz hai.")

    def fill_head_voice(self, names):
        self.head_voice.blockSignals(True); self.head_voice.clear(); self.head_voice.addItems(names)
        now = self.app.cfg.get("a11y_voice") or "Windows default"; self.head_voice.setCurrentIndex(max(0, self.head_voice.findText(now))); self.head_voice.blockSignals(False)
        self.head_voice.currentTextChanged.connect(lambda v: self.set_voice("" if v == "Windows default" else v, hear=True))

    def set_rate(self, rate): self.app.put(a11y_rate=rate); guide.voice.rate = rate

    def set_look(self, **kw):
        self.app.put(**kw); self.a11y_note.setText("Saved. It shows after Arvox starts again (right click the pill, Quit, then open Arvox).")

    def keyPressEvent(self, e):
        """Keyboard only: Esc closes, Ctrl+Tab and Ctrl+Shift+Tab change the page."""
        if e.key() == Qt.Key_Escape: self.close(); return
        if e.modifiers() & Qt.ControlModifier and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            names = TABS + agents_ui.TABS; i = self.pages.currentIndex()
            now = i if i < len(TABS) else i - 1 if i > len(TABS) else 0
            step = -1 if e.key() == Qt.Key_Backtab or e.modifiers() & Qt.ShiftModifier else 1
            self.show_tab(names[(now + step) % len(names)]); return
        super().keyPressEvent(e)

    # -- the user's voice
    def voice_page(self):
        """Reads a few lines with the user. Afterwards Arvox wakes up for and writes for this voice only."""
        page = QWidget(); col = QVBoxLayout(page); col.setContentsMargins(0, 0, 0, 0); col.setSpacing(7)
        c = Card(10); c.box.addWidget(label("Your voice", 16, 800))
        c.box.addWidget(label("Read each line the way you normally talk. After that, Arvox listens only to you.", 13, 400, SOFT, True)); col.addWidget(c)
        c = Card(14); self.line_no = label("", 13, 600, SOFT); c.box.addWidget(self.line_no)
        self.line = label("", 20, 800, INK, True); self.line.setMinimumHeight(118); self.line.setAlignment(Qt.AlignLeft | Qt.AlignVCenter); c.box.addWidget(self.line)
        row = QHBoxLayout(); self.ear_wave = Logo(34, tile=False); self.ear_wave.wave = [.06] * 5; row.addWidget(self.ear_wave)
        self.line_text = label("", 13, 400, SOFT, True); row.addWidget(self.line_text, 1); c.box.addLayout(row); col.addWidget(c)
        c = Card(8); c.box.addWidget(label("Your voice stays on this PC as a list of numbers. The recordings are deleted. This keeps other people out, but it is not a lock.", 12, 400, SOFT, True))
        row = QHBoxLayout(); self.teach = button("Start", "soft", self.teach_voice, 14, 800); row.addWidget(self.teach); row.addStretch()
        self.name_again = button("Teach the name again", "link", self.app.teach_name, 12); row.addWidget(self.name_again)
        self.forget = button("Forget my voice", "link", self.forget_voice, 12); row.addWidget(self.forget); c.box.addLayout(row); col.addWidget(c)
        col.addStretch(); return page

    def lines(self):
        name = [self.app.wake_word()] * 5                                       # with "wake_gates": plain "Arvox", the way it is said to wake it
        return name if self.name_only else name + (READ_EN if self.app.cfg["language"] == "English" else READ)

    def show_voice(self, text=""):
        """Keeps the voice page and its row in Preferences in step."""
        known, all_, n = self.app.owner is not None, self.lines(), len(self.got)
        self.me_text.setText("Others cannot wake it or write with it." if known else "Read a few lines once. It takes a minute.")
        self.me_btn.setText("Record again" if known else "Record"); self.me_switch.setEnabled(known)
        self.me_switch.blockSignals(True); self.me_switch.setChecked(known and self.app.cfg["only_me"]); self.me_switch.set_at(float(self.me_switch.isChecked())); self.me_switch.blockSignals(False)
        self.forget.setVisible(known and not self.takes); self.teach.setText("Stop" if self.takes else "Start again" if known else "Start")
        if self.takes: self.line_no.setText(f"{n + 1} of {len(all_)}"); self.line.setText(all_[n]); self.line_text.setText(text or ("Say it, then pause." if n < 5 else "Read it aloud."))
        else: self.line_no.setText(""); self.line.setText("Arvox knows your voice." if known else "Five times the name, then five lines."); self.line_text.setText(text or ("Only you can use it now." if known and self.app.cfg["only_me"] else ""))
        self.name_again.setVisible(known and not self.takes and self.app.gates())

    def open_voice(self):
        self.pages.setCurrentIndex(len(TABS)); self.tabs.paint(""); self.got = []; self.name_only = False; self.app.put(voice_asked=True); self.show_voice()

    def forget_voice(self): self.app.learned(None); self.show_voice("Forgotten.")

    def teach_voice(self):
        if self.takes: self.end_teaching(); self.name_only = False; self.show_voice(); return
        if self.mic_test or self.app.state in ("held", "work"): return
        if mic_blocked(): self.show_voice("Allow the microphone in Windows first."); return
        rec = Recorder()
        try:
            if not (self.app.ears and self.app.ears.lend(rec, .1)): rec.start()
        except Exception: self.show_voice("The microphone did not open."); return
        self.takes, self.got, self.teach_until = wake.Takes(rec), [], time.time() + 45; self.show_voice(); self.teach_clock.start(50)

    def end_teaching(self):
        self.teach_clock.stop(); takes, self.takes = self.takes, None
        if takes:
            try: takes.rec.stop()
            except Exception: pass
        return takes

    def teach_step(self):
        rec, n, t = self.takes.rec, len(self.got), time.time()
        for i in range(5):
            goal = max(.3, rec.level) * (.45 + .55 * abs(math.sin(t * (6 + i % 3 * 1.7) + i * 1.3))) if rec.speaking else .06
            self.ear_wave.wave[i] += (goal - self.ear_wave.wave[i]) * .4
        self.ear_wave.update()
        new = self.takes.look() if n < 5 else self.takes.look(1.1, 14, .9)
        if new == "long": self.show_voice("Only the name, then a pause."); return
        if not new:
            if t > self.teach_until: self.end_teaching(); self.show_voice("I could not hear you. Try once more.")
            return
        self.teach_until = t + 45; raw = self.takes.rows[-1]
        if n >= 5:
            one = who.model.print(who.trimmed(raw)); before = [v for v, _ in self.got[5:]]
            if one is None: self.end_teaching(); self.show_voice("This PC cannot run the voice check."); return
            if before and who.like(one, who.average(before)) < .4: self.show_voice("That sounded different. Read it once more."); return
            self.got.append((one, raw))
        else: self.got.append((None, raw))
        if len(self.got) < len(self.lines()): self.show_voice("Good. Next one."); return
        got = self.got; self.end_teaching(); self.got = []; self.show_voice("Learning..."); self.teach.setEnabled(False)

        only_name = self.name_only

        def run():
            try:
                name = wake.learn([raw for _, raw in got[:5]]); mine = who.average([v for v, _ in got[5:]]) if not only_name else self.app.owner      # only the name: the voice lines are kept
                said = who.model.print(b"".join(who.trimmed(raw) for _, raw in got[:5])) if mine is not None else None          # the name must be the same person too
                if said and who.like(said, mine) < .34: name = "other"
                prints = [p for p in (who.model.print(who.trimmed(raw)) for _, raw in got[:5]) if p]
                called = (who.calling([mine], prints) if prints else self.app.called) if only_name and mine is not None else None if only_name else who.calling([v for v, _ in got[5:]], prints)
            except Exception: log_error(sys.exc_info()); name, mine, called = None, None, None
            self.app.events.put(("call", lambda: done(name, mine, called)))

        def done(name, mine, called):
            self.teach.setEnabled(True); self.name_only = False
            if name == "other": self.show_voice("The name and the lines sounded like two people. Try once more."); return
            if not name: self.show_voice("The five names did not sound alike. Try once more."); return
            self.app.learned(name, mine, called); self.show_voice()
        threading.Thread(target=run, daemon=True).start()

    # -- page 4
    def about_page(self):
        page = QWidget(); col = QVBoxLayout(page); col.setContentsMargins(0, 0, 0, 0); col.setSpacing(7)
        c = Card(8); c.box.addWidget(label("Hi, I'm Atharv.", 16, 800))
        for text in STORY:
            t = label(text, 13, 400, INK, True); c.box.addWidget(t)
        c.box.addWidget(button("\u2605  Star Arvox on GitHub", "soft", lambda: webbrowser.open(GITHUB), 14, 800))
        col.addWidget(c)

        c = Card(8); c.box.addWidget(label("What should be free next?", 16, 800))
        self.who = QLineEdit(); self.who.setFont(font(13)); self.who.setPlaceholderText("Your name"); self.who.setMaxLength(60)
        self.idea = QPlainTextEdit(); self.idea.setFont(font(13)); self.idea.setFixedHeight(52); self.idea.setTabChangesFocus(True)
        self.idea.setPlaceholderText("A paid app you would like for free"); c.box.addWidget(self.who); c.box.addWidget(self.idea)
        row = QHBoxLayout(); mail = button(suggest.EMAIL, "link", lambda: webbrowser.open(suggest.mail_link()), 12)
        mail.setToolTip("Write to Atharv"); row.addWidget(mail); self.mail = mail
        self.idea_text = label("", 12, 400, SOFT); self.idea_text.hide(); row.addWidget(self.idea_text); row.addStretch()
        self.send = button("Send", "soft", self.send_idea, 13, 800); self.send.setMinimumWidth(96); row.addWidget(self.send); c.box.addLayout(row)
        col.addWidget(c)
        col.addWidget(button("\u00a9 2026 Atharv Gupta. Free and open source, GPL-3.0", "link", lambda: webbrowser.open(LICENSE), 11), 0, Qt.AlignHCenter)
        col.addStretch()
        return page

    def use_files(self, on): self.app.put(files=on); files.allowed["on"] = on

    def show_folders(self):
        more = [os.path.basename(p) for p in self.app.cfg["folders"]]
        self.where.setText("Works only in Desktop, Documents, Downloads, Pictures, Music, Videos" + (", " + ", ".join(more) if more else "") + ".")
        self.more.setText("Remove added" if len(more) > 3 else "Add folder")

    def add_folder(self):
        """Lets Arvox work in one more folder."""
        have = self.app.cfg["folders"]
        if len(have) > 3: have = []
        else:
            path = QFileDialog.getExistingDirectory(self, "Let Arvox use a folder")
            if not path: return
            path = os.path.normpath(path); why = files.may_add(path)
            if why: self.where.setText(why + "."); return
            have = have + [path] if path not in have else have
        self.app.put(folders=have); files.allowed["more"] = have; files.shelf.stale = True; self.show_folders()

    def send_idea(self):
        name, text = self.who.text().strip(), self.idea.toPlainText().strip()[:1000]

        def tell(words, color=SOFT):
            self.idea_text.setText(words); self.idea_text.setStyleSheet(f"color: {color};"); self.mail.hide(); self.idea_text.show()
        if not name or len(text) < 3: tell("Add your name and a suggestion.", RED); return
        self.send.setEnabled(False); self.send.setText("Sending...")

        def done(result):
            self.send.setEnabled(True); self.send.setText("Send")
            if result == "sent": self.idea.clear(); tell(f"Sent. Thank you, {name}!", GREEN)
            elif result != "mail": tell(result, RED)
            else: webbrowser.open(suggest.mail_link(name, text)); tell("Press send in your email app.")

        def run():
            result = suggest.send(name, text)
            self.app.events.put(("call", lambda: done(result)))
        threading.Thread(target=run, daemon=True).start()

    # -- behaviour
    def show_tab(self, name):
        if self.takes: self.end_teaching(); self.show_voice()
        agents = name in agents_ui.TABS
        self.pages.setCurrentIndex(len(TABS) + 1 + agents_ui.TABS.index(name) if agents else TABS.index(name)); self.tabs.paint(name); self.end_catch(); self.refresh()
        self.main.setVisible(not agents)
        if agents: self.agent_pages.shown(name)
        self.star.setVisible(name != "About")                 # that page has its own star button
        page = self.pages.currentWidget(); fade = QGraphicsOpacityEffect(page); page.setGraphicsEffect(fade)
        glide(fade, b"opacity", 0.0, 1.0, 200).finished.connect(lambda: page.setGraphicsEffect(None))

    # -- updates
    def main_clicked(self): self.app.start_update() if self.app.new else self.close()

    def show_update(self, note=""):
        """Keeps the big button and the version text in step with the update."""
        new = self.app.new
        self.ver.setText(note or f"Version {VERSION}")
        self.news_text.setText(f"Arvox {new['version']} is ready." if new else "Get a popup when new features are out.")
        self.look.setText("See update" if new else "Check now")
        if not self.main.busy: self.main.show_progress(f"Update to Arvox {new['version']}" if new else "Done", 0, False)

    # -- models
    def show_models(self):
        """Fills both lists. Auto stays first, so nobody has to choose."""
        name = self.app.cfg["provider"]
        count, voice, text = self.app.router.options(name)
        self.picks.setVisible(count > 0 and bool(get_key(name)))
        for box, title, ids, slot in ((self.voice, "Voice", voice, "voice_model"), (self.text, "Text", text, "text_model")):
            box.clear(); box.addItem(title + ": Auto", "")
            for i in ids: box.addItem(nice(i), i)
            mine = self.app.cfg[slot].get(name, "")
            box.setCurrentIndex(max(0, box.findData(mine)))
            box.view().setMinimumWidth(300); box.setToolTip(box.currentText())
        QTimer.singleShot(0, self.adjustSize)
        return count, len(voice), len(text)

    def pick_model(self, box, slot):
        chosen = dict(self.app.cfg[slot]); chosen[self.app.cfg["provider"]] = box.currentData()
        self.app.put(**{slot: {k: v for k, v in chosen.items() if v}}); box.setToolTip(box.currentText())

    def fetch_models(self):
        name, router = self.app.cfg["provider"], self.app.router
        key = self.key.text().strip()
        if not key: self.tell("Paste your key first.", RED); self.key.setFocus(); return
        self.check_id += 1
        mine = self.check_id
        self.tell("Fetching models...", SOFT); self.fetch.setEnabled(False)

        def run():
            try: router.refresh(name, key); why = ""
            except Problem as p: why = str(p)
            except Exception: log_error(sys.exc_info()); why = "Something broke"

            def done():
                self.fetch.setEnabled(True)
                if mine != self.check_id: return
                if why: self.tell(why, RED); return
                n, v, t = self.show_models()
                self.tell(f"{n} models found: {v} for voice, {t} for text.", GREEN)
            self.app.events.put(("call", done))
        threading.Thread(target=run, daemon=True).start()

    def refresh(self):
        cfg = self.app.cfg
        self.s1.set(cfg["mic_ok"] and not mic_blocked()); self.s2.set(bool(providers(cfg)))
        self.try_text.setText(f"Hold {cfg['hotkey']} and speak")
        self.hot_chips.paint(cfg["hotkey"]); self.style_chips.paint(cfg["style"]); self.style_hint(cfg["style"])
        if not self.app.keys.capture:
            self.hot.setText(cfg["hotkey"]); self.hot_hint()
        self.one_key.setText(f"Hold {cfg['hotkey']}" + (f" or \u201c{self.app.wake_word()}\u201d" if cfg["hey"] else " and say"))
        self.live_text.setText(f"Keep talking, and each thing is done at once. Tap {cfg['hotkey']} to start and to stop, or say \u201cbas\u201d.")
        if self.s1.done and not self.mic_test:
            self.mic_text.setText("Working"); self.mic_btn.setText("Test")
        for n, b in self.prov.items.items(): b.setText(NAMES.get(n, n) + (" \u2022" if get_key(n) else ""))

    def style_hint(self, name):
        self.style_text.setText({"Chill": "All lowercase, for chats", "Clean": "Your words, with punctuation",
                                 "Boss": "Professional English"}[name])

    def pick_style(self, name): self.app.put(style=name); self.style_hint(name)

    def try_mic(self):
        if mic_blocked(): self.mic_problem(); return
        if self.mic_test or self.app.state in ("held", "work"): return
        rec = Recorder()
        try: rec.start()
        except Exception: self.mic_problem(); return
        self.mic_test = (rec, time.time())
        self.mic_btn.hide(); self.wave.show(); self.mic_text.setText("Say hello...")

    def mic_problem(self):
        self.s1.set(False); self.wave.hide(); self.mic_btn.show()
        if WIN: os.startfile("ms-settings:privacy-microphone")
        self.mic_text.setText('Turn on "Let desktop apps access your microphone" in Windows, then try again.')
        self.mic_btn.setText("Try again")

    def step(self):
        if not self.mic_test: return
        rec, began = self.mic_test
        t = time.time()
        for i in range(5):
            goal = max(.3, rec.level) * (.45 + .55 * abs(math.sin(t * (6 + i % 3 * 1.7) + i * 1.3))) if rec.speaking else .06
            self.wave.wave[i] += (goal - self.wave.wave[i]) * .35
        self.wave.update()
        heard = rec.heard >= 12
        if heard or t - began > 7:
            self.stop_mic()
            if heard: self.app.put(mic_ok=True); self.refresh()
            else: self.mic_text.setText("I could not hear you. Check your mic and try again."); self.mic_btn.setText("Try again")

    def stop_mic(self):
        if self.mic_test:
            rec, self.mic_test = self.mic_test[0], None
            try: rec.stop()
            except Exception: pass
        self.wave.hide(); self.mic_btn.show()

    def pick_provider(self, name): self.app.put(provider=name); self.load_provider()

    def load_provider(self):
        name = self.app.cfg["provider"]
        self.check_id += 1
        self.link.setVisible(name == "Custom"); self.get.setVisible(bool(PROVIDERS[name]["keys"]))
        self.get.setText({"OpenAI": "Get a key", "FreeLLMAPI": "Get FreeLLMAPI"}.get(name, "Get a free key"))
        self.key.setText(get_key(name)); self.hint(); self.fetch.setEnabled(True); self.show_models()

    def hint(self):
        text = "Your key is saved on this PC." if self.key.text() else "Your key stays on this PC."
        if self.app.cfg["provider"] == "Google":
            text += " With free keys, Google may use what you say to improve its products."
        if self.app.cfg["provider"] == "FreeLLMAPI" and not self.key.text(): text = "Open FreeLLMAPI on this PC, then paste its key."
        self.tell(text, SOFT)

    def tell(self, text, color): self.key_text.setText(text); self.key_text.setStyleSheet(f"color: {color};")

    def link_edited(self, text): self.app.put(custom_url=text.strip()); self.typing.start()

    def check_key(self):
        key, name, router = self.key.text().strip(), self.app.cfg["provider"], self.app.router
        self.check_id += 1
        mine = self.check_id
        if not key: self.hint(); return
        self.tell("Testing your key...", SOFT)

        def run():
            try:
                router.refresh(name, key)                      # also proves that the key is right
                try: keyring.set_password(APP, name, key)
                except Exception: raise Problem("Windows could not save the key")
                voice, text = router.test(name)
                res = (f"It works. Voice: {voice}. Text: {text}.", GREEN)
            except Problem as p:
                res = (str(p), RED)
            except Exception:
                log_error(sys.exc_info()); res = ("Something broke", RED)

            def done():
                if mine == self.check_id: self.tell(*res); self.show_models()
                self.refresh()
            self.app.events.put(("call", done))
        threading.Thread(target=run, daemon=True).start()

    # -- shortcut
    def hot_hint(self, text="", color=SOFT):
        self.hot_text.setText(text); self.hot_text.setVisible(bool(text)); self.hot_text.setStyleSheet(f"color: {color};")

    def set_hotkey(self, text): self.end_catch(); self.app.put(hotkey=text); self.app.keys.set(text); self.refresh()

    def catch_key(self):
        if self.app.keys.capture: self.end_catch(); self.refresh(); return
        self.app.keys.capture = True; self.hot_chips.paint(""); self.change.setText("Cancel")
        self.hot.setText("Press keys..."); self.hot_hint("Two keys: hold Ctrl or Shift, then press another.")

    def end_catch(self): self.app.keys.capture = False; self.change.setText("Change")

    def trying(self, ctrl, shift): self.hot.setText(shortcut.join(ctrl, shift) + " + ..." if ctrl or shift else "Press keys...")

    def caught(self, ctrl, shift, vk):
        if vk == shortcut.ESC and not (ctrl or shift): self.end_catch(); self.refresh(); return
        why = shortcut.problem(ctrl, shift, vk)
        if why: self.hot.setText("Press keys..."); self.hot_hint(why + ".", RED); return
        self.set_hotkey(shortcut.join(ctrl, shift, shortcut.key_name(vk))); self.hot_hint("Saved. Try it now.", GREEN)

    def closeEvent(self, e):
        self.end_catch(); self.stop_mic(); self.app.pill.place(); e.accept()
        if self.takes: self.end_teaching(); self.show_voice()


# ---------------------------------------------------------------- the app
FREE = ("Groq", "NVIDIA")              # early work costs extra requests, so it is only done where they are free


class Badges(QWidget):
    """Small numbers over everything that can be pressed. The mouse goes straight through them."""
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating); self.things = []

    def show_for(self, things):
        if not things: return
        x, y = things[0].middle(); home = QApplication.primaryScreen()
        for s in QApplication.screens():                       # Windows counts real pixels, Qt counts scaled ones
            g, k = s.geometry(), s.devicePixelRatio()
            if g.x() <= x < g.x() + g.width() * k and g.y() <= y < g.y() + g.height() * k: home = s
        self.things, self.zero, self.ratio = things, home.geometry().topLeft(), home.devicePixelRatio()
        self.setGeometry(home.geometry()); self.show(); self.raise_(); self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); f = font(11, 800); p.setFont(f); m = QFontMetrics(f)
        for n, t in enumerate(self.things, 1):
            wide = m.horizontalAdvance(str(n)) + 10
            r = QRectF((t.box[0] - self.zero.x()) / self.ratio - 3, (t.box[1] - self.zero.y()) / self.ratio - 3, wide, 17)
            p.setPen(QPen(QColor(CARD), 1)); p.setBrush(QColor(CORAL)); p.drawRoundedRect(r, 7, 7)
            p.setPen(QColor(CARD)); p.drawText(r, Qt.AlignCenter, str(n))


class Stage(QWidget):
    """A clear sheet over the screen on which circles, arrows and notes are drawn. The mouse goes straight through it."""
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.marks, self.zero, self.ratio, self.until = [], QPointF(), 1.0, 0
        self.timer = QTimer(self); self.timer.setInterval(33); self.timer.timeout.connect(self.beat)

    def show_marks(self, marks, seconds=0.0):
        self.marks, self.until = marks, time.time() + seconds if seconds else 0
        self.settle(); self.timer.start()

    def clear(self): self.marks = []; self.timer.stop(); self.hide()

    def settle(self):
        """Lies over the monitor where the marks are. Windows counts real pixels, Qt counts scaled ones."""
        box = next((m.box for m in self.marks if m.box), None)
        if not box: self.hide(); return
        x, y, home = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, QApplication.primaryScreen()
        for s in QApplication.screens():
            g, k = s.geometry(), s.devicePixelRatio()
            if g.x() <= x < g.x() + g.width() * k and g.y() <= y < g.y() + g.height() * k: home = s
        self.zero, self.ratio = home.geometry().topLeft(), home.devicePixelRatio()
        if self.geometry() != home.geometry(): self.setGeometry(home.geometry())
        if not self.isVisible(): self.show(); self.raise_()
        self.update()

    def beat(self):
        now = time.time()
        if self.until and now > self.until: self.clear(); return
        if any(now - m.born < 1.1 for m in self.marks): self.update()             # only while something is being drawn

    def spot(self, m):
        a, b, c, d = m.box; z, k = self.zero, self.ratio
        return QRectF((a - z.x()) / k, (b - z.y()) / k, (c - a) / k, (d - b) / k)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); now, taken = time.time(), []
        for m in self.marks:
            if not m.box: continue
            r, grown = self.spot(m), 1.0 if calm() else min(1.0, (now - m.born) / .55); grown = 1 - (1 - grown) ** 3
            line = QPainterPath()
            if m.shape == "box": r = r.adjusted(-5, -4, 5, 4); line.addRoundedRect(r, 7, 7); p.setPen(Qt.NoPen); p.setBrush(QColor(225, 106, 50, int(34 * grown))); p.drawPath(line)
            elif m.shape == "circle":
                pad = max(10, min(r.width(), r.height()) * .35)
                r = r.adjusted(-pad, -pad * .8, pad, pad * .8); line.arcMoveTo(r, 100); line.arcTo(r, 100, -360 * grown - (12 if grown == 1 else 0))
            elif m.shape == "arrow":
                right = r.left() < self.width() * .75; tip = QPointF(r.right() + 6 if right else r.left() - 6, r.center().y()); way = 1 if right else -1
                tail = QPointF(tip.x() + way * 78 * grown, tip.y() + (52 if tip.y() < self.height() * .8 else -52) * grown)
                line.moveTo(tail); line.quadTo(QPointF(tail.x() - way * 10, tip.y()), tip)
                line.moveTo(QPointF(tip.x() + way * 13, tip.y() - 9)); line.lineTo(tip); line.lineTo(QPointF(tip.x() + way * 13, tip.y() + 9))
            p.setBrush(Qt.NoBrush)
            if m.shape != "note":
                p.setPen(QPen(QColor(255, 255, 255, 215), 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.drawPath(line)
                p.setPen(QPen(QColor(LOGO), 3.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.drawPath(line)
            if m.text.strip() and grown > .5: self.note(p, m, r, taken)

    def note(self, p, m, r, taken):
        """A small label next to the control, on the side where there is room."""
        f = font(13, 600); fm = QFontMetrics(f); want = fm.boundingRect(0, 0, 230, 400, Qt.TextWordWrap, m.text); w, h = want.width() + 26, want.height() + 16; room = QRectF(6, 6, self.width() - 12, self.height() - 12)
        for x, y in ((r.center().x() - w / 2, r.bottom() + 10), (r.center().x() - w / 2, r.top() - h - 10), (r.right() + 12, r.center().y() - h / 2), (r.left() - w - 12, r.center().y() - h / 2)):
            box = QRectF(max(room.left(), min(x, room.right() - w)), y, w, h)
            if room.contains(box) and not box.intersects(r) and not any(box.intersects(o) for o in taken): break
        taken.append(box)
        p.setPen(Qt.NoPen)
        for i in range(8, 0, -1): p.setBrush(QColor(0, 0, 0, 6)); p.drawRoundedRect(box.adjusted(-i, -i + 3, i, i + 3), 11 + i, 11 + i)
        p.setBrush(QColor(CARD)); p.setPen(QPen(QColor("#F0B48F"), 1)); p.drawRoundedRect(box, 11, 11)
        p.setPen(QColor(INK)); p.setFont(f); p.drawText(box.adjusted(13, 8, -11, -7), Qt.TextWordWrap, m.text)


CANCEL_TAIL = r"(?:^|[\s,.!?])(?:cancel(?: karo| kar do| it)?|nahi nahi|nahin nahin|rehne do|rahne do|chhodo|chodo|mat karo|never ?mind|forget it|ruko nahi)(?:[\s,]+(?:yaar|yar|bhai|please|plz|abhi|na))*[\s.!?,\u2026]*$"
CANCEL_ONLY = r"^\W*(?:arvox\W+)?(?:cancel(?: karo| kar do| it)?|nahi nahi|nahin nahin|rehne do|rahne do|chhodo|chodo|mat karo|never ?mind|forget it)(?:[\s,]+(?:yaar|yar|bhai|please|plz|abhi|na))*[\s.!?,\u2026]*$"


def monitors():
    """(Qt screen, left, top, right, bottom) in Windows' real pixels for every monitor, matched by the device name; [] off Windows."""
    if not screen.WIN: return []
    try:
        import ctypes
        from ctypes import wintypes as w
        class INFO(ctypes.Structure): _fields_ = [("size", w.DWORD), ("rc", w.RECT), ("work", w.RECT), ("flags", w.DWORD), ("name", w.WCHAR * 32)]
        out, qs = [], {s.name(): s for s in QApplication.screens()}
        def each(h, dc, rc, data):
            i = INFO(); i.size = ctypes.sizeof(INFO)
            if ctypes.windll.user32.GetMonitorInfoW(h, ctypes.byref(i)) and i.name in qs: out.append((qs[i.name], i.rc.left, i.rc.top, i.rc.right, i.rc.bottom))
            return True
        CB = ctypes.WINFUNCTYPE(ctypes.c_int, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
        ctypes.windll.user32.EnumDisplayMonitors(None, None, CB(each), 0)
        return out
    except Exception:
        return []


class Ghost(QWidget):
    """Arvox's own pointer (ghost.py): it glides to the control Arvox is about to use, a ring goes round it, and a pill says what
    it is doing. Drawn on a clear sheet that every click goes through; it never takes focus and never moves the real mouse.
    The very middle of the control is left clear, so that Windows' check of what is at that point still sees the control."""
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.box, self.text, self.zero, self.ratio, self.born, self.start, self.end = None, "", QPointF(), 1.0, 0.0, QPointF(), QPointF()
        self.verb, self.resting, self.chip = "", False, None
        self.timer = QTimer(self); self.timer.setInterval(16); self.timer.timeout.connect(self.beat)

    def home_for(self, x, y):
        """The Qt screen that holds the physical point (x, y), and that screen's physical top-left corner. Windows gives each
        monitor's real rectangle; Qt's logical geometry alone is wrong when monitors have different scales or one is left of 0."""
        for s, left, top, right, bottom in monitors():
            if left <= x < right and top <= y < bottom: return s, QPointF(left, top)
        home = QApplication.primaryScreen()
        for s in QApplication.screens():
            g, k = s.geometry(), s.devicePixelRatio()
            if g.x() <= x < g.x() + g.width() * k and g.y() <= y < g.y() + g.height() * k: home = s
        return home, QPointF(home.geometry().x(), home.geometry().y())

    def go(self, box, text, verb=""):
        self.text, self.born, self.verb, self.resting = text, time.time(), verb, False
        if not box and ghost.busy and self.isVisible() and not self.end.isNull():          # a key, a scroll: the pointer stays where it is, its word changes
            self.box = None; self.start = self.end; self.timer.start(); self.update(); return
        if box:
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2; home, phys = self.home_for(x, y)
        else:
            home = QApplication.primaryScreen(); box = None; phys = QPointF(home.geometry().x(), home.geometry().y())
        old = self.end if self.isVisible() else None
        self.zero, self.ratio = phys, home.devicePixelRatio()
        if self.geometry() != home.geometry(): self.setGeometry(home.geometry())
        self.box = QRectF((box[0] - self.zero.x()) / self.ratio, (box[1] - self.zero.y()) / self.ratio, (box[2] - box[0]) / self.ratio, (box[3] - box[1]) / self.ratio) if box else None
        if self.box:
            c = self.box.center(); self.end = QPointF(c.x() + 11, c.y() + 11)        # the tip stops just beside the middle, never on it
            here = QCursor.pos() - home.geometry().topLeft()
            self.start = old if old is not None else QPointF(here.x(), here.y())
            if calm(): self.start = self.end
        if not self.isVisible(): self.show(); self.raise_()
        self.timer.start(); self.update()

    def clear(self): self.timer.stop(); self.box = None; self.text = ""; self.chip = None; self.hide()

    def rest(self, words):
        """Between steps of a job: the pointer stays at its last place with a short word beside it ("Thinking"). No glide, no ring."""
        if self.end.isNull(): return
        self.box, self.text, self.verb, self.resting, self.start = None, "", words, True, self.end
        if not self.isVisible(): self.show(); self.raise_()
        self.timer.stop(); self.update()

    def label_rect(self):
        """The word beside the pointer, in Windows' real pixels, so Arvox never reads it as part of the window."""
        if not self.isVisible() or self.chip is None: return None
        r = self.chip
        return (int(self.zero.x() + r.left() * self.ratio), int(self.zero.y() + r.top() * self.ratio), int(self.zero.x() + r.right() * self.ratio), int(self.zero.y() + r.bottom() * self.ratio))

    def beat(self):
        if time.time() - self.born > 1.6:
            if ghost.busy and not self.end.isNull(): self.rest(self.verb or "Working"); return          # a job goes on: the pointer stays, as Claude's does
            self.clear(); return        # gone well before Arvox looks at the screen again
        self.update()

    def tip(self):
        t = 1.0 if calm() else min(1.0, (time.time() - self.born) / ghost.GLIDE); t = 1 - (1 - t) ** 3
        return QPointF(self.start.x() + (self.end.x() - self.start.x()) * t, self.start.y() + (self.end.y() - self.start.y()) * t), t

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        fade = 1.0 if self.resting else max(0.0, min(1.0, (1.6 - (time.time() - self.born)) / .3))
        self.chip = None
        if (self.box or ((self.resting or ghost.busy) and self.verb)) and not self.end.isNull():
            at, t = self.tip() if self.box else (self.end, 1.0)
            if self.box and t > .55:                                 # the ring, round the control, its middle left clear
                r = self.box.adjusted(-6, -5, 6, 5); line = QPainterPath(); line.addRoundedRect(r, 9, 9)
                p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(255, 255, 255, int(200 * fade)), 6)); p.drawPath(line)
                c = QColor(LOGO); c.setAlpha(int(255 * fade)); p.setPen(QPen(c, 2.6)); p.drawPath(line)
            arrow = QPainterPath(); x, y, k = at.x(), at.y(), .82         # a pointer, its tip at `at`: about the size of Windows' own pointer
            for dx, dy in ((0, 0), (0, 21), (5.5, 16), (9.5, 25), (13, 23.5), (9, 14.5), (16, 14.5)):
                (arrow.moveTo if not arrow.elementCount() else arrow.lineTo)(x + dx * k, y + dy * k)
            arrow.closeSubpath()
            p.setPen(Qt.NoPen); p.setBrush(QColor(0, 0, 0, int(60 * fade))); p.drawPath(arrow.translated(1, 1.5))      # a soft shadow
            p.setPen(QPen(QColor(255, 255, 255, int(255 * fade)), 1.4)); c = QColor(LOGO); c.setAlpha(int(255 * fade)); p.setBrush(c); p.drawPath(arrow)
            if self.verb and ghost.busy:                              # the word beside the pointer: "Clicking", "Pressing key", "Thinking"
                f = font(9, 700); fm = QFontMetrics(f); w = fm.horizontalAdvance(self.verb) + 14
                chip = QRectF(at.x() + 14, at.y() + 17, w, 17)
                if chip.right() > self.width() - 6: chip.moveRight(at.x() - 6)
                if chip.bottom() > self.height() - 6: chip.moveBottom(at.y() - 4)
                bg = QColor(LOGO); bg.setAlpha(int(235 * fade)); p.setPen(Qt.NoPen); p.setBrush(bg); p.drawRoundedRect(chip, 8.5, 8.5)
                fg = QColor("#FFFFFF"); fg.setAlpha(int(255 * fade)); p.setPen(fg); p.setFont(f); p.drawText(chip, Qt.AlignCenter, self.verb)
                self.chip = chip
        if self.text and not self.resting:
            f = font(12, 700); fm = QFontMetrics(f); w = min(fm.horizontalAdvance(self.text) + 44, self.width() - 20); h = 30
            if self.box:
                x = max(10, min(self.box.center().x() - w / 2, self.width() - w - 10)); y = max(self.box.bottom() + 16, self.end.y() + 40)       # below the pointer
                if y + h > self.height() - 10: y = self.box.top() - h - 14
            else: x, y = (self.width() - w) / 2, self.height() - h - 70
            pill = QRectF(x, y, w, h); bg = QColor(INK); bg.setAlpha(int(235 * fade))
            p.setPen(Qt.NoPen); p.setBrush(bg); p.drawRoundedRect(pill, 15, 15)
            fg = QColor("#FFFFFF"); fg.setAlpha(int(255 * fade)); p.setPen(fg); p.setFont(f)
            p.drawText(pill.adjusted(16, 0, -12, 0), Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(self.text, Qt.ElideRight, int(w - 28)))


class Frame(QWidget):
    """An orange glow round the window Arvox is working in, like Claude's while it works in a browser (0.47.0). Drawn on a clear
    sheet that every click goes through and that never takes focus. It follows the window when it moves, and hides when the window
    is minimised or gone. The glow never changes while a job runs, so the pixel check of a step never sees it as a change."""
    def __init__(self, stop, go=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.tab = Tab(stop, go); self.hwnd, self.waiting, self.phys, self.at_bottom, self.hushed = 0, False, None, False, False
        self.whole, self.screen_rect = True, None                           # setting frame_whole_screen: the glow goes round the whole screen, taskbar too (Arvox works on the whole PC)
        self.rect_fn = window_rect                                          # tests put their own here
        self.timer = QTimer(self); self.timer.setInterval(250); self.timer.timeout.connect(self.follow)

    def start(self, hwnd, waiting=False, paused=False):
        if hwnd and hwnd != self.hwnd: self.at_bottom = False
        self.hwnd, self.waiting = hwnd or self.hwnd, waiting
        if waiting: self.hushed = False                                     # it asks the person: the tab says so at once
        self.tab.say(waiting, paused); self.follow(); self.timer.start()

    def stop(self):
        self.timer.stop(); self.hwnd, self.phys, self.at_bottom, self.hushed, self.screen_rect = 0, None, False, False, None; self.hide(); self.tab.hide()

    def quiet(self, on):
        """The tab is taken away while Arvox takes a picture of the window, and comes back with the pointer."""
        self.hushed = bool(on)
        if on: self.tab.hide()
        elif self.phys is not None and self.timer.isActive(): self.tab.show(); self.tab.raise_()

    def flip(self):
        """The tab moves to the other edge, so it never covers a control Arvox is about to press."""
        self.at_bottom = not self.at_bottom; self.place_tab()

    def follow(self):
        r = None
        try: r = self.rect_fn(self.hwnd) if self.hwnd else None
        except Exception: r = None
        if self.whole:                                                      # the whole screen the window is on (its taskbar too); a minimised window keeps the last screen
            if r:
                cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
                got = [(left, top, right, bottom) for _, left, top, right, bottom in monitors() if left <= cx < right and top <= cy < bottom]
                if got: self.screen_rect = got[0]
                elif self.screen_rect is None: self.screen_rect = self.qt_screen_rect()
            r = self.screen_rect or (self.qt_screen_rect() if self.timer.isActive() or self.hwnd else None)
        if not r or r[2] - r[0] < 60 or r[3] - r[1] < 60: self.hide(); self.tab.hide(); self.phys = None; return
        if r != self.phys:
            self.phys = r; cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            home, zero, k = QApplication.primaryScreen(), None, 1.0
            for s, left, top, right, bottom in monitors():
                if left <= cx < right and top <= cy < bottom: home, zero = s, (left, top)
            if zero is None: zero = (home.geometry().x(), home.geometry().y())
            k = home.devicePixelRatio() or 1.0; g = home.geometry()
            x, y = g.x() + (r[0] - zero[0]) / k, g.y() + (r[1] - zero[1]) / k
            self.zero, self.k = zero, k
            self.setGeometry(QRect(int(x), int(y), max(1, int((r[2] - r[0]) / k)), max(1, int((r[3] - r[1]) / k))))
            self.place_tab()
        if not self.isVisible(): self.show()
        if not self.tab.isVisible() and not self.hushed: self.tab.show()
        self.raise_()
        if not self.hushed: self.tab.raise_()

    def qt_screen_rect(self):
        """The main screen in real pixels, when Windows' own list of monitors is not there (tests, other systems)."""
        g = QApplication.primaryScreen().geometry(); k = QApplication.primaryScreen().devicePixelRatio() or 1.0
        return (int(g.x() * k), int(g.y() * k), int((g.x() + g.width()) * k), int((g.y() + g.height()) * k))

    def place_tab(self):
        g = self.geometry(); self.tab.adjustSize(); w, h = self.tab.width(), self.tab.height()
        self.tab.move(int(g.x() + (g.width() - w) / 2), int(g.y() + (g.height() - h - 6 if self.at_bottom else 0)))
        self.tab.bottom = self.at_bottom; self.tab.update()

    def tab_rect(self):
        """The tab, in Windows' real pixels; None when it is not shown."""
        if not self.tab.isVisible() or self.phys is None: return None
        g, f = self.tab.geometry(), self.geometry(); k = getattr(self, "k", 1.0)
        x = self.phys[0] + (g.x() - f.x()) * k; y = self.phys[1] + (g.y() - f.y()) * k
        return (int(x), int(y), int(x + g.width() * k), int(y + g.height() * k))

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); r = QRectF(self.rect())
        for i, a in enumerate((70, 44, 26, 14, 6)):                      # a soft glow inside the edge
            c = QColor(LOGO); c.setAlpha(a); p.setPen(QPen(c, 2)); p.setBrush(Qt.NoBrush); p.drawRect(r.adjusted(3 + i * 2, 3 + i * 2, -3 - i * 2, -3 - i * 2))
        c = QColor(LOGO); p.setPen(QPen(c, 3)); p.drawRect(r.adjusted(1.5, 1.5, -1.5, -1.5))


class Tab(QWidget):
    """"Arvox is working here" with Stop, at the middle of the top edge of the window Arvox works in ("Arvox is waiting for you"
    while it asks something). It can be clicked, but never takes focus away from the window."""
    def __init__(self, stop, go=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.stop_fn, self.go_fn, self.bottom, self.words = stop, go, False, "Arvox is working here"
        row = QHBoxLayout(self); row.setContentsMargins(14, 5, 8, 7); row.setSpacing(10)
        self.text = label(self.words, 12, 700, "#FFFFFF"); row.addWidget(self.text)
        self.go = QPushButton("Continue"); self.go.setFont(font(11, 700)); self.go.setCursor(Qt.PointingHandCursor); self.go.setFocusPolicy(Qt.NoFocus)
        self.go.setStyleSheet("QPushButton{background:#FFFFFF;color:%s;border:none;border-radius:10px;padding:3px 12px}QPushButton:hover{background:%s}" % (CORAL, TINT))
        self.go.clicked.connect(lambda: self.go_fn and self.go_fn()); row.addWidget(self.go); self.go.hide()
        self.stop = QPushButton("Stop"); self.stop.setFont(font(11, 700)); self.stop.setCursor(Qt.PointingHandCursor); self.stop.setFocusPolicy(Qt.NoFocus)
        self.stop.setStyleSheet("QPushButton{background:#FFFFFF;color:%s;border:none;border-radius:10px;padding:3px 12px}QPushButton:hover{background:%s}" % (CORAL, TINT))
        self.stop.clicked.connect(lambda: self.stop_fn and self.stop_fn()); row.addWidget(self.stop)

    def say(self, waiting, paused=False):
        self.words = "Paused: you clicked" if paused else "Arvox is waiting for you" if waiting else "Arvox is working here"
        self.text.setText(self.words); self.go.setVisible(bool(paused)); self.adjustSize()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); r = QRectF(self.rect()); path = QPainterPath()
        if self.bottom: path.addRoundedRect(r, 12, 12)
        else:
            path.moveTo(r.left(), r.top()); path.lineTo(r.right(), r.top()); path.lineTo(r.right(), r.bottom() - 12); path.quadTo(r.right(), r.bottom(), r.right() - 12, r.bottom())
            path.lineTo(r.left() + 12, r.bottom()); path.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - 12); path.closeSubpath()
        p.setPen(Qt.NoPen); p.setBrush(QColor(LOGO)); p.drawPath(path)


def window_rect(hwnd):
    """The window's rectangle as seen on the screen (without Windows 10/11's invisible resize border), in real pixels.
    None when it is minimised, hidden or gone."""
    if not screen.WIN or not hwnd: return None
    try:
        import ctypes
        from ctypes import wintypes as w
        u = ctypes.windll.user32
        if not u.IsWindow(w.HWND(hwnd)) or not u.IsWindowVisible(w.HWND(hwnd)) or u.IsIconic(w.HWND(hwnd)): return None
        r = w.RECT()
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(w.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:          # DWMWA_EXTENDED_FRAME_BOUNDS
            if not u.GetWindowRect(w.HWND(hwnd), ctypes.byref(r)): return None
        return (r.left, r.top, r.right, r.bottom)
    except Exception:
        return None


class Talk(QWidget):
    """The card with an answer, or with the next step of a lesson. It never takes the cursor away."""
    def __init__(self, app):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.app, self.speaking, self.avoid, self.plain = app, False, None, True
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating); self.setFixedWidth(424)
        out = QVBoxLayout(self); out.setContentsMargins(30, 24, 30, 32); out.setSpacing(8)
        row = QHBoxLayout(); row.setSpacing(10); row.addWidget(Logo(26)); self.title = label("", 14, 800); row.addWidget(self.title); row.addStretch()
        self.side = label("", 12, 400, SOFT); row.addWidget(self.side); out.addLayout(row)
        self.text = label("", 14, 400, INK, True); self.text.setTextFormat(Qt.PlainText); self.text.setAlignment(Qt.AlignLeft | Qt.AlignTop); out.addWidget(self.text)
        self.foot = label("", 11, 400, SOFT, True); out.addWidget(self.foot)
        self.nav = QWidget(); row = QHBoxLayout(self.nav); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(8)
        self.prev = button("\u2039  Previous", "soft", lambda: self.turn(-1), 13); self.next = button("Next  \u203a", "soft", lambda: self.turn(1), 13)
        self.where = label("", 12, 600, SOFT); self.where.setAlignment(Qt.AlignCenter)
        for x in (self.prev, self.next): x.setFixedHeight(30)
        row.addWidget(self.prev); row.addWidget(self.where, 1); row.addWidget(self.next); out.addWidget(self.nav); self.nav.hide()
        self.pages, self.page, self.full = [], 0, ""
        row = QHBoxLayout(); row.setSpacing(8); self.a, self.b, self.c = (button("", "soft", f, 13) for f in (self.first, self.second, self.third))
        for x in (self.a, self.b, self.c): x.setFixedHeight(32); row.addWidget(x, 1)
        out.addLayout(row); self.kind = ""

    PER_PAGE = 12

    def answer(self, title, text):
        self.kind = "answer"; self.title.setText(title); self.side.setText(""); self.foot.setText("Read as text from the window in front. No picture was made."); self.foot.setVisible(self.plain)
        self.full = text; self.pages = self.split(text); self.page = 0; self.show_page()
        self.a.setText("Listen"); self.b.setText("Copy"); self.c.setText("Close"); self.b.show(); self.appear()

    def room(self):
        """How tall the text may be, so the whole card fits on the screen."""
        area = (self.app.pill.screen() or QApplication.primaryScreen()).availableGeometry()
        return max(160, min(440, area.height() - 260))

    def split(self, text):
        """A long answer becomes pages: at most 12 lines each, and never taller than the screen allows. Lines are never cut in half."""
        lines, width, room = text.split("\n"), self.width() - 60, self.room()
        tall = lambda chunk: (self.text.setText("\n".join(chunk)), self.text.heightForWidth(width))[1]
        if len(lines) <= self.PER_PAGE and tall(lines) <= room: return [text]
        pages, now = [], []
        for line in lines:
            if not now and not line.strip(): continue                       # a page never starts with an empty line
            if now and (len([x for x in now if x.strip()]) >= self.PER_PAGE or tall(now + [line]) > room): pages.append(now); now = [] if not line.strip() else [line]; continue
            now.append(line)
        if any(x.strip() for x in now): pages.append(now)
        return ["\n".join(p).strip("\n") for p in pages] or [text]

    def show_page(self):
        many = len(self.pages) > 1
        self.text.setText(self.pages[self.page] if self.pages else ""); self.nav.setVisible(many)
        if many:
            self.where.setText(f"Page {self.page + 1} of {len(self.pages)}")
            self.prev.setEnabled(self.page > 0); self.next.setEnabled(self.page < len(self.pages) - 1)

    def turn(self, by):
        if not self.pages: return
        self.page = max(0, min(len(self.pages) - 1, self.page + by)); self.show_page(); self.appear()

    def step(self, number, text, done=False, busy=False):
        self.pages, self.full = [], text; self.nav.hide()
        self.kind = "step"; self.title.setText("Done" if done else f"Step {number}"); self.side.setText("Looking..." if busy else ""); self.text.setText(text); self.foot.setText("Do it, and the next step comes by itself. Or say \u201cnext\u201d."); self.foot.setVisible(not done)
        self.a.setText("Listen"); self.b.setText("Next"); self.b.setVisible(not done); self.b.setEnabled(not busy); self.c.setText("Close" if done else "Stop"); self.appear()

    def appear(self):
        w = self.width() - 60
        if len(self.pages) > 1:                                 # every page as tall as the tallest, so the buttons stay in one place
            now = self.text.text(); h = max((self.text.setText(p), self.text.heightForWidth(w))[1] for p in self.pages); self.text.setText(now)
        else: h = self.text.heightForWidth(w)
        self.text.setFixedHeight(h); self.adjustSize(); x, y = Popup.place(self)
        if self.avoid:                                          # never on top of the thing it talks about
            area = self.app.pill.screen().availableGeometry(); mine = QRectF(x, y, self.width(), self.height())
            if mine.intersects(self.avoid):
                for x, y in ((area.right() - self.width(), area.bottom() - self.height()), (area.left(), area.bottom() - self.height()), (area.right() - self.width(), area.top()), (area.left(), area.top())):
                    if not QRectF(x, y, self.width(), self.height()).intersects(self.avoid): self.move(x, y); break
        self.show(); self.raise_()

    def quiet(self): guide.voice.stop(); self.speaking = False; self.a.setText("Listen")

    def first(self):
        if self.speaking: self.quiet(); return
        self.speaking = True; self.a.setText("Stop voice"); guide.voice.say(self.text.text() if self.kind != "answer" else self.full, lambda: self.app.events.put(("call", self.quiet)))

    def second(self): self.app.qt.clipboard().setText(self.full or self.text.text()) or self.b.setText("Copied") if self.kind == "answer" else self.app.next_step("the user asked for the next step")
    def third(self): self.app.clear_stage()
    def hideEvent(self, _): self.speaking and self.quiet()
    def paintEvent(self, e): Popup.paintEvent(self, e)


class Picker(QWidget):
    """A short list of files with numbers. The user says a number, or clicks a line."""
    def __init__(self, app):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.app = app; self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating); self.setFixedWidth(430)
        self.box = QVBoxLayout(self); self.box.setContentsMargins(28, 24, 28, 30); self.box.setSpacing(2)

    def show_for(self, rows):
        while self.box.count(): self.box.takeAt(0).widget().deleteLater()
        self.box.addWidget(label("Which one?", 15, 800))
        for n, r in enumerate(rows, 1):
            line = QPushButton(); line.setCursor(Qt.PointingHandCursor); line.setAccessibleName(f"{n} {r.name}"); line.clicked.connect(lambda _=0, n=n: self.app.choose(n))
            line.setStyleSheet(f"QPushButton {{ background: {CARD}; border: none; border-radius: 10px; }} QPushButton:hover {{ background: {TINT}; }}"); line.setFixedHeight(40)
            row = QHBoxLayout(line); row.setContentsMargins(8, 2, 8, 2); row.setSpacing(10)
            mark = label(str(n), 13, 800, CORAL); mark.setFixedWidth(16); row.addWidget(mark)
            text = QVBoxLayout(); text.setSpacing(0); f = QFontMetrics(font(13, 600))
            name = label(f.elidedText(r.name, Qt.ElideMiddle, 320), 13, 600); name.setTextFormat(Qt.PlainText); text.addWidget(name)
            where = label(f"{os.path.basename(os.path.dirname(r.path))}, {time.strftime('%d %b %Y', time.localtime(r.when))}", 11, 400, SOFT); where.setTextFormat(Qt.PlainText)
            text.addWidget(where); row.addLayout(text, 1); self.box.addWidget(line)
        QTimer.singleShot(0, self.appear)

    def appear(self): self.adjustSize(); Popup.place(self); self.show(); self.raise_()
    def paintEvent(self, e): Popup.paintEvent(self, e)


class Events(queue.Queue):
    """The app's event queue. What a command shows after it went on in the background waits for a quiet moment,
    so it never lands in the middle of the next order (see Arvox.later)."""
    LATER = ("show", "did", "problem", "unsure", "ask", "pick", "numbers", "text")

    def put(self, item, block=True, timeout=None):
        if tasks.away() and isinstance(item, tuple) and item and item[0] in self.LATER: item = ("later", (item, tasks.window_of_turn(), time.monotonic(), tasks.current()))
        super().put(item, block, timeout)


class Tray(QWidget):
    """The tasks that are going on: one line each, with Stop, and Stop all. It shows by itself when work goes on in the background,
    a job waits its turn, or the user asks "kya chal raha hai". It never takes the cursor."""
    DOT = {"running": "GREEN", "background": "GREEN", "waiting": "AMBER", "queued": "AMBER", "parked": "AMBER", "paused": "AMBER", "asking": "CORAL"}

    def __init__(self, app):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.app, self.asked_until, self.idle_since, self.looked = app, 0, 0, 0.0
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating); self.setWindowTitle("Arvox tasks"); self.setFixedWidth(430)
        self.box = QVBoxLayout(self); self.box.setContentsMargins(28, 24, 28, 30); self.box.setSpacing(4)

    def wanted(self, live):
        """Shown only for work worth watching: something in the background, a job, a workflow, or a task waiting its turn."""
        return any(t.kind != "command" or t.state not in ("running",) for t in live)

    def settle(self):
        """Once a second while shown: hides it a moment after the work is over, without building it again."""
        live, now = self.app.tasks.live(), time.time()
        if now < self.asked_until: return
        if live and self.wanted(live): self.idle_since = 0; return
        if not self.idle_since: self.idle_since = now
        if now - self.idle_since > 2.5: self.hide(); self.idle_since = 0

    def refresh(self, asked=False):
        live = self.app.tasks.live(); now = time.time()
        if asked: self.asked_until = now + 8
        if not (asked or now < self.asked_until or (live and self.wanted(live)) or self.isVisible()): return
        if live and self.wanted(live): self.idle_since = 0
        while self.box.count():
            item = self.box.takeAt(0); w = item.widget()
            if w: w.deleteLater()
        ended = [t for t in self.app.tasks.recent if now - (t.ended or 0) < 6][-2:]               # what just finished stays a moment, so it can be read
        head = QHBoxLayout(); head.addWidget(label("Arvox tasks" if live or ended else "Nothing is running", 15, 800), 1)
        if live: stop = button("Stop all", "soft", self.app.stop_everything, 12); stop.setFixedHeight(28); stop.setAccessibleName("Stop all tasks"); head.addWidget(stop)
        holder = QWidget(); holder.setLayout(head); head.setContentsMargins(0, 0, 0, 4); self.box.addWidget(holder)
        shown = (live[:6] + ended[::-1])[:6] or list(self.app.tasks.recent)[-1:]
        for t in shown: self.box.addWidget(self.row(t))
        if len(live) > 6: self.box.addWidget(label(f"+{len(live) - 6} more", 11, 400, SOFT))
        self.adjustSize(); Popup.place(self)
        if not self.isVisible(): self.show()
        self.raise_()

    def row(self, t):
        line = QFrame(); line.setStyleSheet(f"QFrame {{ background: {CARD}; border-radius: 10px; }}")
        out = QHBoxLayout(line); out.setContentsMargins(8, 4, 6, 4); out.setSpacing(10)
        dot = QLabel("\u25cf"); dot.setFont(font(12)); dot.setStyleSheet(f"color: {getattr(KIT, self.DOT.get(t.state, 'SOFT'))};"); out.addWidget(dot)
        words = QVBoxLayout(); words.setSpacing(0); f = QFontMetrics(font(13, 600))
        name = label(f.elidedText(t.title, Qt.ElideRight, 250), 13, 600); name.setTextFormat(Qt.PlainText); words.addWidget(name)
        what = t.line().split(" \u2014 ", 1)[-1]; small = label(QFontMetrics(font(11)).elidedText(what, Qt.ElideRight, 250), 11, 400, SOFT); small.setTextFormat(Qt.PlainText)
        words.addWidget(small); out.addLayout(words, 1)
        if t.state == "parked":
            go = button("Go on", "soft", lambda tid=t.id: self.app.go_on_parked(tid), 11); go.setFixedHeight(26); out.addWidget(go)
        if t.live:
            stop = button("Stop", "soft", lambda tid=t.id: self.app.stop_task(tid), 11); stop.setFixedHeight(26); stop.setAccessibleName(f"Stop {t.title}"); out.addWidget(stop)
        return line

    def paintEvent(self, e): Popup.paintEvent(self, e)


class Banner(QWidget):
    """A thin strip at the top of the screen while a job uses the mouse and keyboard, so the person knows why the pointer moves
    and how to take over. It never takes the cursor and clicks go through it."""
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating); self.setWindowTitle("Arvox is working")
        row = QHBoxLayout(self); row.setContentsMargins(18, 7, 18, 9)
        self.text = label("", 12, 600, CARD); self.text.setTextFormat(Qt.PlainText); row.addWidget(self.text)
        self.looked = 0.0

    def say(self, words):
        if self.text.text() != words: self.text.setText(words); self.adjustSize()
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.top() + 6)
        if not self.isVisible(): self.show()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen); p.setBrush(QColor(INK)); p.setOpacity(.88)
        p.drawRoundedRect(QRectF(self.rect()), self.height() / 2, self.height() / 2)


def named_late(s):
    """Only the name was said and nothing came after it, or it was not the name at all."""
    return s.named and time.time() - s.began > 6


class Early:
    """Text made during a pause, while the key is still down. If nothing more is said, it is ready at release."""
    def __init__(self, heard):
        self.heard, self.done, self.wanted = heard, threading.Event(), False
        self.raw, self.who, self.text, self.why, self.listen, self.clean = "", "", "", "", 0, 0
        self.plan, self.other, self.typed = None, False, False




# Read once, so that Arvox learns the voice in both languages.
READ = ["Aaj mausam accha hai, chalo thodi der bahar ghoomne chalte hain.", "Please open my email and read the first message to me.",
        "Kal subah das baje meeting hai, mujhe time pe yaad dila dena.", "My voice is my own, and Arvox should listen only to me.",
        "Main jo bhi bolta hoon, wo saaf aur jaldi likha jana chahiye."]
READ_EN = ["The weather is lovely today, so let us go for a short walk outside.", "Please open my email and read the first message to me.",
           "The meeting starts at ten tomorrow morning, so remind me on time.", "My voice is my own, and Arvox should listen only to me.",
           "Whatever I say should be written down clearly and quickly."]


class Arvox:
    def __init__(self, qt, server=None, quiet=False):
        self.qt, self.server, self.cfg = qt, server, load_config()
        import hotwords; hotwords.ON = bool(self.cfg.get("smart_names", True))          # names as hints and suggestions (hotwords.py)
        try:
            import spine; spine.on = bool(self.cfg.get("long_tasks", True))          # long tasks (Phase 5); off = the old way exactly
        except Exception: pass
        def clean():                                           # Windows shutting down or signing out is not a crash
            try:
                import health; health.stopped_cleanly()
            except Exception: pass
        try: qt.aboutToQuit.connect(clean); qt.commitDataRequest.connect(lambda *_: clean())
        except Exception: pass
        self.events = Events()
        self.state, self.note, self.until, self.heard = "idle", "", 0, ""
        self.rec, self.opening, self.held_at, self.fail = Recorder(), None, 0, None
        self.ears, self.hands, self.asked, self.live, self.told, self.certain, self.woke, self.voice = None, False, 0, None, 0, True, 0, wake.load_voice(FOLDER); self.kept = None; self.owner, self.called, self.refusals = wake.load_who(FOLDER), wake.load_who(FOLDER, "called"), 0
        self.wake_level, self.wake_score, self.gated, self.trusted, self.followed, self.wake_doubt = wakegate.Level(FOLDER), 0, False, False, True, False      # just "Arvox" (wakegate.py)
        self.window, self.spot, self.said = None, screen.Spot(False), ""
        self.turn, self.halt, self.early, self.used, self.no_early = 0, -1, None, [], 0
        self.last, self.took, self.via, self.unsent = "", None, "", None
        self.router = Router(FOLDER, get_key, lambda: self.cfg["custom_url"],
                             lambda task: self.cfg["voice_model" if task == "speech" else "text_model"])
        self.keys_out = keyboard.Controller()
        self.pill = Pill(self); self.pill.show(); self.badges, self.picker, self.stage, self.talk = Badges(), Picker(self), Stage(), Talk(self)
        self.ghost = Ghost(); ghost.widget = self.ghost; ghost.post = lambda fn: self.on_main(fn)          # Arvox's own pointer shows what it is doing (ghost.py)
        self.frame = Frame(lambda: self.job is not None and self.end_job("Stopped"), lambda: self.job is not None and self.job.go())
        self.frame.whole = bool(self.cfg.get("frame_whole_screen", True))
        if self.cfg.get("working_frame", True): ghost.frame = self.frame          # an orange glow and "Arvox is working here" round the window it works in (0.47.0)
        self.follower, self.lesson, self.count, self.thinking, self.due, self.why, self.showing = None, None, 0, False, 0, "", False
        self.brief = False; self.typing, self.past = Typing(self), None                          # the typing box, and the job that has just ended
        self.job = None                                                     # something that Arvox does on its own, step by step
        import vault
        self.tasks = tasks.start(FOLDER, vault.seal, vault.unseal)          # every order is a task: the tray, "sab roko", and two lanes (tasks.py)
        self.tasks.first_hook = lambda t: self.on_main(lambda: self.go_on_parked(t.id) if t.state == "parked" else (self.job and self.park_job(), self.end_job() if self.job else None))
        self.plan, self.plan_task = None, None
        try:                                                                  # Arvox's browser extension finds Arvox here (browser.py)
            import browser
            browser.bridge.start()
        except Exception: log_error(sys.exc_info())
        self.tray, self.job_task, self.turn_token, self.last_esc, self.tray_due = Tray(self), None, (0, tasks.Token()), 0.0, False
        self.banner = Banner(); self.tasks.free = lambda: screen.person_free()          # work not just asked for waits until the person pauses
        self.tasks.on_change(lambda task: self.events.put(("tasks", None)))
        self.tasks.on_leave = lambda task: self.events.put(("call", self.went_background))
        files.allowed.update(on=self.cfg["files"], more=self.cfg["folders"])
        try:
            import contract, settle
            contract.on, settle.on = bool(self.cfg.get("action_contract", True)), bool(self.cfg.get("settle_proof", True))          # off = the old behaviour exactly
        except Exception: log_error(sys.exc_info())
        try:
            import nocaweb
            auto.CLICK_TO_TAKE_OVER = bool(self.cfg.get("click_to_take_over", True))                 # like Claude: moving the mouse does not stop a job, a click does
            nocaweb.on = bool(self.cfg.get("background_browser", True)); nocaweb.visible = bool(self.cfg.get("browser_visible", True))          # on the screen step by step (False: off-screen)                       # off = the extension / Windows' reading, exactly as before
            import nocabridge                                                 # NVIDIA NOCA's computer controller as the hands of jobs; off = the old way exactly
            nocabridge.on = bool(self.cfg.get("noca_engine", True))
            if nocabridge.on and WIN: nocabridge.warm()
        except Exception: log_error(sys.exc_info())
        self.keys = shortcut.Shortcut(self.cfg["hotkey"], self.on_key)
        self.keys.extra = {CIRCLE_KEY: "circle", STOP_ALL_KEY: "stopall"}    # Circle to Ask: Ctrl + Alt + Space; stop every task: Ctrl + Alt + Esc
        self.keys.touched = lambda: self.job and self.job.touched()
        self.keys.busy = lambda: bool(getattr(self, "circling", None)) or self.showing or bool(self.job) or bool(self.live) or self.state == "work" or (self.hands and self.state == "held"); self.keys.start()
        if server: threading.Thread(target=self.serve, daemon=True).start()
        order = providers(self.cfg)
        if order: threading.Thread(target=self.router.refresh_old, args=(order,), daemon=True).start()
        self.n, self.new, self.looked, self.updating, self.popup = 0, None, 0, False, None
        threading.Thread(target=update.clean, args=(os.path.join(FOLDER, "update"),), daemon=True).start()
        old = self.cfg["version"]
        if old != VERSION:
            self.put(version=VERSION)
            if old: self.show("label", f"Updated to Arvox {VERSION}", 5)
        if self.cfg.pop("moved", False): self.put(); self.show("label", f"Your shortcut is now {self.cfg['hotkey']}", 8)
        self.brain = None; commands.ON_INDEX = lambda on: self.events.put(("call", lambda: self.set_index(on)))
        import vault; vault.ASK_PIN = self.ask_pin
        decided = os.path.join(FOLDER, "learn-decided")                                            # the installer asks until this exists
        if (self.cfg.get("index") or self.cfg.get("index_asked")) and not os.path.exists(decided):
            try: open(decided, "w").close()
            except OSError: pass
        learn = os.path.join(FOLDER, "learn.txt")                                                  # the answer given in the installer
        if os.path.exists(learn):
            try:
                with open(learn, encoding="utf-8") as f: yes = f.read().strip() == "yes"
                self.put(index=yes, index_asked=True)
                if yes: QTimer.singleShot(4000, lambda: self.set_index(True))                          # yes in the installer: learning starts right away
                os.remove(learn); open(decided, "w").close()
            except OSError: pass
        if self.cfg.get("index"): QTimer.singleShot(3000, lambda: self.set_index(True, quiet=True))      # learning goes on from where it was, quietly
        elif not self.cfg.get("index_asked"): QTimer.singleShot(90000, self.ask_index)           # well after start, so it never covers the update popup
        self.looked = time.time(); QTimer.singleShot(1500, self.look_for_update)      # after the pill has settled
        QTimer.singleShot(8000, self.offer_resume)                                      # a task that Arvox was doing when it closed
        self.health_clock = QTimer(); self.health_clock.setInterval(300000); self.health_clock.timeout.connect(self.health_tick); self.health_clock.start()
        QTimer.singleShot(10000, self.health_tick)
        if self.cfg.get("engine_keep") and agents.installed(): QTimer.singleShot(8000, self.keep_engine)      # agents with schedules keep running
        try:
            import health
            import update as _u
            if health.started(_u.VERSION): QTimer.singleShot(12000, self.tell_crash)        # the last run did not end cleanly
        except Exception: pass
        self.flow_clock = QTimer(); self.flow_clock.setInterval(30000); self.flow_clock.timeout.connect(self.flow_due); self.flow_clock.start()          # scheduled workflows
        threading.Thread(target=lambda: (time.sleep(8), commands.store_apps(), files.shelf.warm()), daemon=True).start()
        self.timer = QTimer(); self.timer.timeout.connect(self.tick); self.timer.start(16)
        if self.cfg["hey"]: self.set_hey(True)
        if not quiet or not order: self.open()

    def serve(self):
        """A second start of Arvox only asks this one to open its window, or to quit."""
        while True:
            try:
                c, _ = self.server.accept()
                with c: c.settimeout(1); word = c.recv(8)
                self.events.put(("call", self.quit if word == b"quit" else self.open))
            except OSError:
                if self.server.fileno() < 0: return

    def put(self, **kw):
        self.cfg.update(kw); save_config(self.cfg)
        if "smart_names" in kw: import hotwords; hotwords.ON = bool(kw["smart_names"])
        if wakegate.KEY in kw and getattr(self, "ears", None): self.set_hey(True)         # a fresh ear: off is the old level exactly, on is the learned one
        if "long_tasks" in kw:
            try:
                import spine; spine.on = bool(kw["long_tasks"])
            except Exception: pass
        if getattr(self, "brain", None):
            try: self.brain.memory.preferences(self.cfg)                                          # a copy of the choices travels with the memory
            except Exception: pass

    def ask_index(self):
        """Asks once, before Arvox learns anything about the PC."""
        if self.cfg.get("index_asked"): return
        busy = self.state in ("held", "work", "live") or self.job or (self.popup and self.popup.isVisible()) or self.talk.isVisible() or self.updating
        if busy: QTimer.singleShot(120000, self.ask_index); return                                 # an update waits, or the user is busy: later
        self.put(index_asked=True); self.talk.plain = False; self.talk.avoid = None
        self.talk.answer("Arvox can learn your PC", "Arvox can keep a list of your apps, files and downloads, so it finds things faster and checks new downloads.\n\n"
                         "- Read only: it never opens, moves or deletes anything while it looks\n- It stays on this PC, and updates keep it\n- Passwords and browser data are never read\n\n"
                         "Say 'computer scan karo' to allow it. You can stop it any time.")

    def offer_resume(self, tries=0):
        """Once after start: when Arvox closed in the middle of a task, says so. It never goes on by itself."""
        try:
            import resume
            data = resume.load()
        except Exception: return
        if not data or data.get("why") != "running": return
        busy = self.state in ("held", "work", "live") or self.job or (self.popup and self.popup.isVisible()) or self.talk.isVisible() or self.updating
        if busy:
            if tries < 5: QTimer.singleShot(30000, lambda: self.offer_resume(tries + 1))
            return
        self.talk.plain = False; self.talk.avoid = None
        self.talk.answer("A task stopped part way", resume.describe(data) + ".\n\nSay 'jahan ruka tha wahan se karo' to go on, or 'pichhla kaam bhool jao'.\nAnything already sent or posted is never done again.")

    def set_index(self, on, quiet=False):
        """Starts or stops learning about the PC. What it learned is kept either way, until the user deletes it."""
        try: open(os.path.join(FOLDER, "learn-decided"), "w").close()
        except OSError: pass
        if on in ("history", "no history"):                                                         # history has its own yes too
            self.put(index_history=on == "history")
            if self.brain:
                self.brain.use_history = on == "history"
                if on == "history":
                    import index
                    threading.Thread(target=index.history, args=(self.brain.memory,), daemon=True).start()
                else: self.brain.memory.do("DELETE FROM history")
            if on == "history" and not self.cfg.get("index"): on = True
            else: return
        if on in ("bookmarks", "no bookmarks"):                                                     # bookmarks have their own yes
            self.put(index_bookmarks=on == "bookmarks")
            if self.brain:
                self.brain.use_bookmarks = on == "bookmarks"
                if on == "bookmarks": threading.Thread(target=self.brain.discovery.bookmarks, daemon=True).start()
                else: self.brain.memory.do("DELETE FROM bookmarks")
            if on == "bookmarks" and not self.cfg.get("index"): on = True
            else: return
        self.put(index=bool(on))
        if on:
            if not self.brain:
                import index
                tell = lambda kind, words: self.events.put(("call", lambda: self.brain_news(kind, words)))
                self.brain = index.Brain(tell=tell, limit_mb=int(self.cfg.get("memory_mb") or 500), bookmarks=bool(self.cfg.get("index_bookmarks")), history=bool(self.cfg.get("index_history")))
                self.brain.memory.preferences(self.cfg)
            first = not self.brain.memory.q("SELECT 1 FROM files LIMIT 1")
            commands.BRAIN = self.brain; self.brain.start()
            if not quiet: self.show("label", "Learning your PC, read only" if first else "Learning your PC again", 3)
        else:
            if self.brain: self.brain.stop()
            if not quiet: self.show("label", "Stopped learning. What it knows is kept", 3)

    def brain_news(self, kind, words):
        self.talk.plain = False; self.talk.avoid = None
        self.talk.answer({"flag": "Careful with a download", "ready": "Arvox knows your PC now"}.get(kind, "Arvox memory"), words)

    def open(self):
        if not self.window: self.window = Window(self)
        self.window.load_provider(); self.window.refresh()
        if time.time() - self.looked > 60: self.look_for_update()
        self.window.show(); self.window.raise_(); self.window.activateWindow()
        if self.cfg["mic_ok"] and providers(self.cfg) and not self.owner and not self.cfg["voice_asked"]: self.window.open_voice()       # once, after the first set up
        QTimer.singleShot(250, self.make_room)

    def make_room(self):
        """On small screens the pill steps aside, so it never covers the window's buttons."""
        area = self.pill.screen().availableGeometry()
        if self.window.isVisible() and self.pill.geometry().adjusted(90, 0, -90, 0).intersects(self.window.frameGeometry()):
            self.pill.move(area.right() - self.pill.width() + 120, area.bottom() - self.pill.height() - 8)

    def set_hey(self, on):
        """Starts or stops waiting for "Hey Arvox"."""
        if self.ears: self.ears.stop(); self.ears = None
        if on:
            gates = self.gates(); owner = (self.called if self.called is not None or not gates else self.owner) if self.cfg["only_me"] else None     # gate 2: the voice, before speech to text
            try: self.ears = wake.Listener(lambda how: self.events.put(("wake", how)), self.voice, owner)
            except OSError: log_error(sys.exc_info())
            if getattr(self, "ears", None):
                self.ears.on_refused = lambda: self.tell_once("wake-voice", f"I heard \u201c{self.wake_word()}\u201d, but not in your voice")
                if gates: self.wake_level.apply(self.ears.ear)
        self.put(hey=on)
        if self.window: self.window.refresh()

    def gates(self):
        """Just "Arvox", with the gates of wakegate.py. Off: the old "Hey Arvox" rules exactly."""
        return bool(self.cfg.get(wakegate.KEY, True))

    def wake_word(self): return "Arvox" if self.gates() else "Hey Arvox"

    def learned(self, voice, owner=None, called=None):
        """Keeps or forgets the user's voice and how they say the name, and starts to listen that way."""
        if self.gates() and voice is not self.voice: self.wake_level.reset()           # new recordings of the name: the old level no longer counts
        self.voice, self.owner, self.called = voice, owner, called
        try: wake.save_voice(FOLDER, voice, owner, called)
        except OSError: log_error(sys.exc_info())
        if self.ears: self.set_hey(True)

    def teach_name(self):
        """Records the name again, five times plain "Arvox". The voice lines are kept when a voice is already known."""
        self.open()
        w = self.window
        if not w or w.takes: return
        w.open_voice(); w.name_only = self.owner is not None; w.show_voice(); w.teach_voice()
        if not w.takes: w.name_only = False                                        # it did not start (mic busy or blocked): Start is the full teaching again

    def use_voice(self, on):
        """Listens only to the user's voice, or to everybody."""
        self.put(only_me=on)
        if self.ears: self.set_hey(True)

    def tell_crash(self, tries=0):
        busy = self.state in ("held", "work", "live") or self.job or (self.popup and self.popup.isVisible()) or self.talk.isVisible() or self.updating
        if busy:
            if tries < 5: QTimer.singleShot(30000, lambda: self.tell_crash(tries + 1))
            return
        self.talk.plain = True; self.talk.avoid = None
        self.talk.answer("Arvox closed unexpectedly", "The last time, Arvox did not close normally (an error, or Windows stopped it). A stopped task can go on: say 'jahan ruka tha wahan se karo'.\n\nTo help fix it, say 'diagnostic report banao': it is saved on this PC, without anything private, and nothing is sent.")

    def quit(self):
        try:
            import health
            health.stopped_cleanly()
        except Exception: pass
        self.keys.stop()
        try:
            import nocabridge
            nocabridge.shutdown()                                             # held keys and buttons let go, NOCA's worker ended
        except Exception: pass
        try: self.tasks.close()
        except Exception: pass
        try: agents.engine.stop("Arvox is closing")
        except Exception: pass
        if self.ears: self.ears.stop()
        if self.window: self.window.stop_mic()
        if self.server: self.server.close()
        self.qt.quit()

    # -- updates
    def look_for_update(self, asked=False):
        if self.updating: return
        self.looked = time.time()
        if asked and self.window: self.window.show_update("Checking...")

        def run():
            try: new, note = update.check(), "You are up to date"
            except UpdateError as e: new, note = self.new, str(e)
            except Exception: log_error(sys.exc_info()); new, note = self.new, "Could not check"

            def done():
                self.new = new
                if self.window: self.window.show_update()
                self.offer(asked, note)
            self.events.put(("call", done))
        threading.Thread(target=run, daemon=True).start()

    def offer(self, asked=False, note=""):
        """Shows the popup at once when the user asked. Otherwise it waits until they are free, and respects
        Later and the switch in Preferences."""
        new = self.new
        if self.updating: return
        if not asked:
            version, until = self.cfg["later"]
            if not new or not self.cfg["notify"] or self.state in ("held", "work", "live") or fullscreen_app(): return
            if (version == new["version"] and time.time() < until) or (self.popup and self.popup.isVisible()): return
        if self.popup: self.popup.close()
        self.popup = Popup(self, new) if new else Popup(self, None, note)
        self.popup.appear()

    def start_update(self):
        if self.updating or not self.new: return
        if self.popup: self.popup.close()
        self.open(); self.updating = True
        new, bar, tell = self.new, self.window.main, lambda f: self.events.put(("call", f))
        bar.show_progress("Starting download...", 0)
        seen = [0.0]

        def progress(done, size):
            if time.time() - seen[0] < .05 and done < size: return
            seen[0] = time.time()
            text = f"Downloading {done / 1e6:.1f} of {size / 1e6:.1f} MB"
            tell(lambda: bar.show_progress(text, min(1, done / max(1, size))))

        def run():
            try:
                path = update.download(new, os.path.join(FOLDER, "update"), progress)
                tell(lambda: bar.show_progress("File checked. Installing...", 1))
                time.sleep(.6)
                update.install(path)
                tell(self.quit)
            except (UpdateError, OSError) as e:
                note = str(e) if isinstance(e, UpdateError) else "Update could not start"

                def failed():
                    self.updating = False; bar.busy = False; self.window.show_update(note)
                    QTimer.singleShot(5000, self.window.show_update)
                tell(failed)
        threading.Thread(target=run, daemon=True).start()

    def set_style(self, name):
        self.put(style=name); self.show("label", name, 1.1)
        if self.window: self.window.refresh()

    def menu(self, where):
        m = QMenu(); m.setFont(font(13)); m.setStyleSheet(make_sheet())
        m.setWindowFlags(m.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        m.setAttribute(Qt.WA_TranslucentBackground)
        for s in STYLES:
            m.addAction(s + ("   \u2022" if s == self.cfg["style"] else ""), lambda s=s: self.set_style(s))
        m.addSeparator()
        m.addAction("Type a command", self.type_instead); m.addSeparator()
        if self.took: m.addAction(f"Last: {self.took:.1f} s, {self.via}").setEnabled(False)
        if self.unsent: m.addAction("Try again", self.again)
        m.addAction("Copy last text", lambda: self.qt.clipboard().setText(self.last)).setEnabled(bool(self.last))
        if self.new and not self.updating: m.addAction(f"Update to Arvox {self.new['version']}", self.start_update)
        if self.gates(): m.addAction("Teach the name again", self.teach_name)
        m.addAction("Settings", self.open); m.addAction("Quit Arvox", self.quit)
        m.exec(where)

    def circle(self, question=""):
        """Circle to Ask: the person draws around something on the screen and asks about it (circle.py).
        Only the circled part is sent, to their own AI provider, and only when they ask."""
        if getattr(self, "circling", None): return
        if not providers(self.cfg): self.show("error", "Add your AI key first", 2.5); self.open(); return
        import ai, circle

        def ask(task, messages, limit):
            def work(provider, url, key, model, how, left):
                return ai.chat(url, key, model, messages, min(left, 40), provider)
            answer, provider, _ = self.router.run(task, providers(self.cfg), work, limit, patience=8, count=False)
            return answer, provider

        def hear(pcm):
            return self.router.transcribe(providers(self.cfg), pcm, LANGS[self.cfg["language"]], self.cfg["language"] == "Hinglish", "")[0]

        def hide():
            self.pill.hide()
            if self.talk.isVisible(): self.talk.hide()

        def back(): self.pill.show()

        def ended(): self.circling = None
        self.circling = circle.start(KIT, ask, hear, question, hide, back)
        self.circling.finished.connect(ended)

    def on_key(self, name, value):
        """Called from the keyboard hook, so it only queues."""
        self.events.put((name, front_window() if name == "up" else value))

    # -- talking
    def show(self, state, note="", seconds=0.0):
        if self.live and state != "live":                   # live mode goes on, and only its middle part changes
            if state != "idle": self.live.say("" if state == "work" else state, note or self.said, seconds)
            return
        self.state, self.note = state, note
        self.until = time.time() + seconds if seconds else 0

    def down(self, hands=False, how=1.0):
        """The key went down, or with hands=True, "Hey Arvox" was said."""
        if self.live:
            if not hands: self.stop_live()
            return
        if self.state in ("held", "work"): return          # key repeat, or still busy
        guide.voice.stop()                                    # the person speaks: Arvox stops reading aloud
        try: self.router.warm(providers(self.cfg))            # the connection to the speech provider gets ready while they speak
        except Exception: pass
        if self.cfg.get("instant", True): instant.warm()      # and the PC's own ear, for short commands
        if hands and (not providers(self.cfg) or self.keys.capture or (self.window and (self.window.mic_test or self.window.takes))): return
        self.spot = screen.Spot(); self.spot.hands = hands        # a new look at where the cursor is
        if not providers(self.cfg): self.show("error", "Add your AI key first", 2.5); self.open(); return
        if self.window: self.window.stop_mic(); self.window.takes and self.window.teach_voice()
        if self.job and not self.job.paused(): self.job.hold("listen")                       # it waits while the user speaks
        shortcut.settle()
        self.show("held"); self.held_at, self.fail = time.time(), None
        spot, turn = self.spot, self.turn + 1
        files.shelf.warm()
        look.live.start(lambda: self.turn <= turn and self.state == "held", lambda: spot.box == "box")       # the buttons on the screen, read while the user talks
        self.turn += 1; self.early = None; self.hands = hands
        # A name that was heard clearly shows at once. A doubtful one is only a small light until the words prove it.
        self.certain = not hands or how > wake.CERTAIN or providers(self.cfg)[0] not in FREE; self.woke = round(how, 2) if hands else 0
        self.gated = hands and self.gates(); self.followed = not self.gated                      # gate 3 (speech follows) is still ahead
        if self.gated:
            self.wake_score = getattr(self.ears, "score", 0) or how
            self.wake_doubt = wakegate.doubtful(how)                                             # the old ear would not have woken for it
            self.trusted = not self.wake_doubt or bool(self.ears and self.ears.owner is not None)          # gate 2 was checked, or the ear was as sure as before
        self.rec.guard = who.Guard(self.owner) if self.owner and self.cfg["only_me"] else None
        self.opening = threading.Thread(target=self.open_mic, args=(dict(self.cfg), self.turn), daemon=True); self.opening.start()
        threading.Thread(target=self.warm_up, daemon=True).start()
        if hands and self.cfg["live"] and not self.gated: self.go_live(True)               # with the gates, live mode begins once speech followed the name

    # -- live mode
    def use_live(self, on):
        self.put(live=on)
        if not on and self.live: self.stop_live()

    def go_live(self, named):
        """The recording that has just begun does not end. Two workers go on beside it: one listens, one does things."""
        self.rec.guard = None                                                                             # each part is judged on its own
        self.live = live.Session(named); self.show("live"); s = self.live
        threading.Thread(target=self.live_hear, args=(s, dict(self.cfg), self.turn), daemon=True).start()
        threading.Thread(target=self.live_do, args=(s, dict(self.cfg)), daemon=True).start()

    def stop_live(self, drop=False, why="Stopped listening"):
        """Ends live mode. What was already said is still done, except after Esc."""
        s, self.live = self.live, None
        if not s: return
        s.drop = drop; s.on = False
        if drop: self.halt = self.turn; commands.waiting.clear()
        self.show("label" if self.certain else "idle", why, 1.4)

    def live_hear(self, s, cfg, turn):
        """Cuts the speech into parts and turns each into text, while the next one is already being said."""
        rec, order, last_look = self.rec, providers(cfg), time.time(); cutter = live.Cutter(rec)
        try:
            self.opening.join()
            if self.fail: raise self.fail
            while True:
                on = s.on
                if not on and cutter.rec is rec: cutter.rec = live.Rest(rec.data, rec.loud); rec.stop()          # the microphone is free at once
                part = cutter.next(s.box, not on)
                if not part:
                    if not on: break
                    if time.time() - s.heard > live.QUIET: self.events.put(("call", lambda: self.live is s and self.stop_live())); break
                    if named_late(s): self.events.put(("call", lambda: self.live is s and self.stop_live(True))); break
                    if time.time() - last_look > 3:
                        last_look = time.time()
                        if wake.locked(): self.events.put(("call", lambda: self.live is s and self.stop_live(True))); break
                    time.sleep(.03); continue
                data, loud = part
                while (more := cutter.next(s.box)): data, loud = data + more[0], loud + more[1]          # the AI was slow, so what came in the meantime goes along
                if s.drop: break
                if self.owner and cfg["only_me"]:
                    g = who.Guard(self.owner); out = g.judge(data, loud)
                    if out is None:                                                                       # somebody else. Nothing is sent
                        if g.best >= .25 and time.time() - getattr(self, "told_voice", 0) > 8:           # but it was close: maybe the user in a noisy room, so it is said instead of silence
                            self.told_voice = time.time(); self.events.put(("call", lambda: self.show("label", "Did not sound like you. Say it again", 2.2)))
                        continue
                    if out and time.time() - getattr(self, "told_other", 0) > 20:                     # someone else spoke too: their part is left out, and said so
                        self.told_other = time.time(); self.events.put(("call", lambda: self.show("label", "Another voice was left out", 1.8)))
                    data = [b for i, b in enumerate(data) if not any(a <= i < z for a, z in out)]
                began, pcm = time.time(), louder(b"".join(data))
                guide.voice.stop()                                                                        # the person speaks: Arvox stops reading aloud
                try: raw, who_, _ = self.router.transcribe(order, pcm, LANGS[cfg["language"]], cfg["language"] == "Hinglish", ((("Arvox. " if self.gated else "Hey Arvox. ") if s.named else "") + self.hint_words(cfg)))
                except Problem as p:
                    said = ""
                    if p.kind in ("net", "server"):                                                       # no internet: a few fixed commands still work, heard on this PC
                        try:
                            import offline
                            said = offline.command(pcm)
                        except Exception: said = ""
                    if said: raw, who_ = "Arvox " + offline.as_order(said), "offline"
                    else:
                        self.events.put(("problem", str(p)))
                        if p.kind in ("key", "net"): self.events.put(("call", lambda: self.live is s and self.stop_live(True, str(p)))); break
                        continue
                if self.gated: rest = wakegate.order_from(raw, self.trusted, self.woke > .8) if s.named else wakegate.strip_name(raw)[0]
                else:
                    rest = wake.after_name(raw)
                    if s.named and rest is None and self.woke > .8: rest = wake.drop_name(raw)
                if s.named and rest is not None and self.gated and re.search(r"\w", rest): self.events.put(("call", lambda: self.wake_confirmed()))
                if s.named and rest is None: self.events.put(("call", lambda: self.live is s and self.stop_live(True))); break       # it was not the name after all
                if rest is not None: raw = rest
                s.named, self.certain, s.heard = False, True, time.time()
                if not re.search(r"\w", raw): continue
                job = Early(0); job.raw, job.who, job.listen = raw, who_, time.time() - began; job.done.set()
                s.todo.put((job, pcm, began))
        except Problem as p: self.events.put(("call", lambda: self.live is s and self.stop_live(True, str(p))))
        except Exception: log_error(sys.exc_info()); self.events.put(("call", lambda: self.live is s and self.stop_live(True, "Something broke")))
        finally:
            s.todo.put(None)
            if cutter.rec is rec: rec.stop()

    def live_do(self, s, cfg):
        """Does one thing after the other, in the order they were said."""
        while True:
            got = s.todo.get()
            if got is None or s.drop: return
            job, pcm, began = got
            try:
                spot = self.spot = screen.Spot(); spot.hands = job.typed; spot.ready.wait(.5); s.box = spot.box == "box" and not job.typed
                t = commands.simple(job.raw)
                if self.job and auto.control(t, self.job): self.job_word(job.raw); continue
                if live.is_stop(t, s.box): self.events.put(("call", lambda: self.live is s and self.stop_live())); continue
                s.doing = romanize(job.raw)
                self.think(cfg, front_window(), pcm, began, job)
            except Exception: log_error(sys.exc_info())
            finally: s.doing = ""
            s.done.clear(); self.events.put(("call", s.done.set)); s.done.wait(2)                       # shown and pasted, before the next one begins

    def open_mic(self, cfg, turn):
        t = time.time()
        try:
            if not (self.ears and self.ears.lend(self.rec, wake.BACK if self.hands else .4)): self.rec.start()
        except Exception: self.fail = Problem("Mic is off"); self.hands = False; return
        self.mic_time = time.time() - t
        if self.hands: threading.Thread(target=self.wait_for_end, args=(turn,), daemon=True).start()
        if self.rec.guard: threading.Thread(target=self.know, args=(turn,), daemon=True).start()
        if (providers(cfg) or [""])[0] in FREE:
            threading.Thread(target=self.work_ahead, args=(cfg, turn), daemon=True).start()

    def know(self, turn):
        """Checks whose voice it is while the user is still talking, so that nothing has to wait for it later."""
        rec, guard = self.rec, self.rec.guard
        while self.turn == turn and self.state == "held":
            try: guard.judge(rec.data, rec.loud, False)
            except Exception: log_error(sys.exc_info()); return
            time.sleep(.15)

    def wait_for_end(self, turn):
        """After "Hey Arvox" there is no key to let go, so the end of the speech is noticed instead. A finished command
        is done quickly. Everything else ends two seconds after the last word."""
        rec, began = self.rec, time.time()
        rec.near(); time.sleep(.3); start = rec.heard                                   # the last sound of the name itself
        follow = wakegate.Follow(began, start) if self.gated else None                  # an order in the same breath goes on past this moment, so it passes at once
        while self.turn == turn and self.state == "held":
            time.sleep(.03)
            job, quiet = self.early, rec.silence()
            if follow and not self.followed:                                            # gate 3: speech must follow the name quickly
                seen = follow.look(rec.heard, time.time())
                if seen == "none": self.note_speed(wake=self.woke, name=-1); self.events.put(("cancel", None)); self.events.put(("call", lambda: self.wake_nothing(turn))); return
                if seen != "ok": continue
                self.followed = True
                if self.cfg["live"]: self.events.put(("call", lambda: self.turn == turn and self.state == "held" and not self.live and self.go_live(True))); return
            fresh = job and job.done.is_set() and rec.heard <= job.heard + 1
            if rec.heard - start < 6:
                if time.time() - began > 3.5: self.note_speed(wake=self.woke, name=int(not job.other) if job and job.done.is_set() else -1); self.events.put(("cancel", None)); return
                continue
            if fresh and job.other:                                                                                                    # somebody said something else
                self.note_speed(wake=self.woke, name=0); self.events.put(("cancel", None))
                if self.gated: self.events.put(("call", self.wake_false))
                return
            wait = 2.0
            if fresh and job.raw: wait = (.65 if len(job.plan[0]) == 1 and commands.quick(job.raw) else .9) if job.plan else 2.0
            if fresh and job.raw and self.job and not auto.control(commands.simple(job.raw), self.job): wait = 1.2
            elif fresh and job.raw and self.job: wait = .5
            if quiet > wait: self.events.put(("up", front_window())); return

    def hint_words(self, cfg):
        """Spelling hints for speech to text: the person's own words, the words Arvox learned they say often, and the app in front.
        With "smart_names" on, also the names on the screen and the person's contacts (hotwords.py); never secrets or long text."""
        try:
            import accent
            learned = accent.hints()
        except Exception: learned = ""
        app = (self.spot.app if getattr(self, "spot", None) and self.spot.app else getattr(self.spot, "site", "")) if getattr(self, "spot", None) else ""
        import hotwords
        hotwords.ON = bool(cfg.get("smart_names", True))
        if hotwords.ON:
            try: return hotwords.prompt(cfg["words"], learned, app, hotwords.screen_names(), hotwords.people(), budget=288)     # names on the screen and contacts too
            except Exception: pass
        return ", ".join(x for x in (cfg["words"], learned, app) if x)[:300]

    def text_of(self, cfg, order, pcm, hands, final=False):
        """Speech to text. After "Hey Arvox", the name must really be in it and is taken off. None when it is not there.
        With no internet, a few fixed commands are still understood on this PC (offline.py)."""
        words = self.hint_words(cfg)
        words = (("Arvox. " if self.gated else "Hey Arvox. ") + words).strip() if hands else words          # gate 4: the name as a hint word
        try:
            if final and cfg.get("instant", True) and os.name == "nt" and instant.eligible(len(pcm) / 32000, hands=hands):     # short: the PC listens too, and may be sure first
                import offline
                raw, who, phrase = instant.race(pcm, lambda: self.router.transcribe(order, pcm, LANGS[cfg["language"]], cfg["language"] == "Hinglish", words),
                                                lambda: offline.heard(pcm), getattr(self.spot, "box", "") == "box")
                if phrase: return raw, "local"
            else: raw, who, _ = self.router.transcribe(order, pcm, LANGS[cfg["language"]], cfg["language"] == "Hinglish", words)
        except Problem as p:
            if not final or p.kind not in ("net", "server"): raise
            import offline
            said = offline.command(pcm)
            if not said: raise
            return "Arvox " + offline.as_order(said), "offline"                  # a command, never text to type
        if not hands: return raw, who
        if self.gated: return wakegate.order_from(raw, self.trusted, self.woke > .8), who          # every gate passed: an odd spelling never drops the order
        rest = wake.after_name(raw)
        return (wake.drop_name(raw) if rest is None and self.woke > .8 else rest), who          # a sure ear is believed when the name is spelled strangely

    def allowed(self, what, most):
        """Early work stays well inside the free limits: only so many per minute."""
        now = time.time()
        self.used = [u for u in self.used if now - u[1] < 60]
        if now < self.no_early or sum(u[0] == what for u in self.used) >= most: return False
        self.used.append((what, now)); return True

    def work_ahead(self, cfg, turn):
        """While the key is down, every pause is used to turn the speech so far into text."""
        rec, order, after, seen, spot = self.rec, providers(cfg), 0, 0, self.spot
        here = lambda: self.turn == turn and self.state == "held"
        while here():
            time.sleep(.02)
            # After a pause that was only a pause, a longer one is needed, so free requests are not wasted.
            if rec.heard < 5 or rec.heard <= seen + 1 or rec.silence() < (.6 if seen else .3 if self.hands else .45) or time.time() < after: continue
            if self.hands and not self.followed: continue                                 # the name alone is never sent: speech must follow it first
            who, model = self.router.next_up("speech", order)              # the one that will really be asked, also when Groq's limit is used up
            if not who or not plenty(model, 20 if self.hands else 40) or not self.allowed("listen", 6 if who in ("Groq", "NVIDIA") else 4): continue
            seen, t = rec.heard, time.time()
            pcm = rec.so_far()
            if rec.stranger and not self.hands: continue                       # somebody else so far. Nothing is sent
            job = self.early = Early(seen)
            if rec.stranger: job.other = True; job.done.set(); continue
            try:
                raw, job.who = self.text_of(cfg, order, pcm, self.hands)
                job.raw, job.other = raw or "", raw is None
                if raw is not None: self.certain = True
                job.listen = time.time() - t
                quiet = here() and rec.heard <= seen + 1
                if self.job: continue                                              # first it is found out whether the words belong to the job
                if re.search(r"\w", job.raw) and (job.wanted or (quiet and self.allowed("clean", 4))):
                    t = time.time()
                    job.plan = commands.decide(self.router, order, job.raw, spot)      # only prepared here, done at release
                    if not job.plan: job.text, job.why = cleanup(self.router, order, commands.words(job.raw), cfg["style"], cfg["words"])
                    job.clean = time.time() - t
            except Problem as p:
                if p.kind == "limit": self.no_early = time.time() + 300
            except Exception: log_error(sys.exc_info())
            finally: job.done.set()
            after = time.time() + max(1.0, len(pcm) / 32000 * .3)          # long speech is not sent again and again

    def warm_up(self):
        """Opens the connection while the user is still speaking, which saves time later."""
        order = providers(self.cfg)
        try:
            if order: self.router.refresh(order[0], get_key(order[0]))
            if order and order[0] == "NVIDIA": self.router.nvidia.open()
        except Exception: pass

    def up(self, window, keep=True):
        if self.state != "held": return
        if self.cfg["live"] and not self.hands and window is not False and keep and time.time() - self.held_at < .35: self.certain = True; self.go_live(False); return       # a tap starts live mode, holding works as always
        self.heard = ""
        self.show("work" if keep else "idle")
        threading.Thread(target=self.work, args=(dict(self.cfg), window, keep, time.time()), daemon=True).start()

    def more_keys(self, why):
        """With a single key, a free limit stops everything. Then the way to a second free key is shown, once a day."""
        have = providers({**self.cfg, "backup": True})
        if why != "Free limit reached" or len(have) > 1 or time.time() - self.asked < 86400: return
        self.asked = time.time(); self.open(); w = self.window
        w.tabs.choose("Set up"); w.prov.choose("Google" if have != ["Google"] else "Groq")
        w.tell("Today's free limit is used up. Add a second free key and Arvox goes on by itself.", CORAL)

    # -- the memory lock
    def ask_pin(self, prompt):
        """Shows a PIN box from any thread and waits for it: what was typed, or None."""
        done, out = threading.Event(), [None]

        def show():
            text, ok = QInputDialog.getText(None, "Arvox", prompt, QLineEdit.Password)
            out[0] = text.strip() if ok else None; done.set()
        self.events.put(("call", show)); done.wait(180); return out[0]

    def lock_card(self, text):
        self.talk.plain = False; self.talk.answer("Memory lock", text)

    def choose_pin(self):
        import vault
        def work():
            s = vault.lock_settings()
            if s.get("pin"):                                                          # changing a PIN needs the old one, or Windows Hello
                ok, why = vault.allowed("Arvox: change the PIN")
                if not ok: self.events.put(("call", lambda: self.lock_card(f"PIN not changed: {why}"))); return
            new = self.ask_pin("New Arvox PIN, 4 to 8 digits")
            if not new: return
            again = self.ask_pin("The same PIN again")
            try:
                if new != again: raise ValueError("The two PINs were not the same")
                vault.set_pin(new); msg, color = "PIN saved. Deleting memory now asks for it when Windows Hello is not set up", INK
            except ValueError as e: msg, color = str(e), CORAL
            self.events.put(("call", lambda: self.lock_card(msg)))
        threading.Thread(target=work, daemon=True).start()

    def set_lock(self, on):
        import vault
        def work():
            if not on:                                                                # turning the lock off is itself locked
                ok, why = vault.allowed("Arvox: turn off the memory lock")
                if not ok:
                    def back():
                        sw = getattr(self.window, "lock_switch", None)
                        if sw: sw.blockSignals(True); sw.setChecked(True); sw._at = 1.0; sw.blockSignals(False); sw.update()
                        self.lock_card(f"The lock stays on: {why}")
                    self.events.put(("call", back)); return
            st = vault.lock_settings(); st["on"] = bool(on); vault.save_lock(st)
            self.events.put(("call", lambda: self.lock_card("Memory lock on: deleting needs Windows Hello or your PIN" if on else "Memory lock off: deleting needs only a yes")))
        threading.Thread(target=work, daemon=True).start()

    # -- work that Arvox does on its own
    def begin_job(self, goal, said, recipe=None, plan=None, whole=False):
        if plan is None and self.plan and not getattr(self, "plan_starting", False): self.end_plan("a new order came")          # a new order replaces a plan in progress
        if plan is None and not recipe and not whole and not getattr(self, "plan_starting", False):
            import planner
            if planner.big(said):
                self.plan_starting = True
                try: self.begin_plan(goal, said)
                finally: self.plan_starting = False
                return
        self.park_job() if plan is None else None; self.end_job(); self.clear_stage(); mine = [None]

        def tell(kind, words): self.events.put(("call", lambda: self.job is mine[0] and self.job_news(kind, words)))
        self.job = mine[0] = auto.Worker(goal, said, (self.router, providers(self.cfg)), tell)
        self.job.plan = plan
        if recipe: self.job.follow(*recipe)                                    # a task the user showed: done the same way, every step checked
        self.track_job(self.job)
        if plan is None and self.job_task is not None: self.job_task.retry_hook = lambda g=goal, s=said: self.on_main(lambda: self.begin_job(g, s))          # "retry" runs the same order again
        self.job.start()

    def resume_job(self, data, task=None):
        """Goes on with a job that stopped part way, from where it stopped (resume.py)."""
        import resume
        self.end_job(); self.clear_stage(); mine = [None]

        def tell(kind, words): self.events.put(("call", lambda: self.job is mine[0] and self.job_news(kind, words)))
        self.job = mine[0] = resume.worker(data, (self.router, providers(self.cfg)), tell)
        self.show("label", "Going on: " + data["said"][:50], 1.6)
        self.track_job(self.job, task); self.job.start()

    def browser_pack(self):
        """Background web work (nocaweb.py) needs the Browser Pack. Nothing is downloaded before the person presses Yes on a clear question;
        the pack is used only when Arvox's signature checks out (browserpack.py)."""
        import browserpack
        if browserpack.ready(): self.talk.answer("Browser Pack", "Installed. Arvox works on websites in a background tab of its own Chrome profile."); return
        ask = QMessageBox.question(None, APP, browserpack.question(browserpack.APPROX), QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ask != QMessageBox.Yes: self.show("label", "Not downloaded", 2); return
        def run():
            try:
                browserpack.download(lambda _q: True)                  # the person already said yes above
                self.events.put(("call", lambda: self.talk.answer("Browser Pack", "Installed and checked. Say 'Arvox browser dikhao' to log in to your sites once.")))
            except browserpack.PackError as e: self.events.put(("call", lambda: self.show("error", str(e)[:80], 4)))
            except Exception: log_error(sys.exc_info()); self.events.put(("call", lambda: self.show("error", "Browser Pack download failed", 4)))
        self.show("label", "Downloading Browser Pack", 3); threading.Thread(target=run, daemon=True).start()

    def setup_extension(self):
        """Arvox's own browser extension: Chrome shows its extensions page and Explorer shows the folder; the person turns on Developer mode
        and presses Load unpacked once. Nothing is installed without them, and nothing is downloaded."""
        import browser, subprocess
        try: browser.register()
        except Exception: log_error(sys.exc_info())
        page = browser.store_page("chrome")
        if page:                                                     # listed in the Chrome Web Store: one press on "Add to Chrome", no Developer mode
            webbrowser.open(page)
            self.talk.plain = True; self.talk.avoid = None
            self.talk.answer("Add Arvox to Chrome (once)", "On the page that opened, press Add to Chrome, then Add extension.\n\n"
                             "It only acts when you ask Arvox, never on bank, payment or password pages. Say 'extension status' to check.")
            return
        folder = browser.extension_folder()
        if not folder: self.show("error", "The extension folder is missing. Install Arvox again", 4); return
        try:
            QApplication.clipboard().setText(folder)
            exe = next((p for p in (os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"), os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
                                    os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"), os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe")) if os.path.isfile(p)), "")
            if exe: subprocess.Popen([exe, "chrome://extensions" if "chrome" in exe.lower() else "edge://extensions"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if os.name == "nt": os.startfile(folder)
        except Exception: log_error(sys.exc_info())
        self.talk.plain = True; self.talk.avoid = None
        self.talk.answer("Add Arvox to Chrome (once)", "1. On the Extensions page that opened, turn on Developer mode (top right).\n2. Press Load unpacked.\n"
                         f"3. Choose this folder (already copied, paste it in the box): {folder}\n4. Done. Arvox then reads web pages better and presses the right button.\n\n"
                         "It only acts when you ask Arvox, never on bank, payment or password pages. Say 'extension status' to check.")

    # -- big orders in milestones (planner.py)
    def begin_plan(self, goal, said):
        """A big order: one AI call splits it into milestones (or a saved plan of the same shape is reused), then they run one by one."""
        import planner
        self.end_plan(); self.show("label", "Planning the steps", 2)
        token = tasks.Token()

        def work():
            try:
                ms, how = planner.make(said, (self.router, providers(self.cfg)))
                if token.cancelled: return
                if len(ms) < 2: self.events.put(("call", lambda: not token.cancelled and self.begin_job(goal, said, whole=True))); return
                self.events.put(("call", lambda: self.start_plan(said, ms, how)))
            except Problem: self.events.put(("call", lambda: not token.cancelled and self.begin_job(goal, said, whole=True)))          # no plan: the order is done as one job, as before
            except Exception: log_error(sys.exc_info()); self.events.put(("call", lambda: not token.cancelled and self.begin_job(goal, said, whole=True)))
        self.plan_token = token
        threading.Thread(target=work, daemon=True).start()

    def start_plan(self, said, ms, how):
        import planner
        self.plan = planner.Run(said, ms, how)
        self.plan_task = self.tasks.track(romanize(said)[:60], "plan", stop=lambda: self.on_main(lambda: self.end_plan("Stopped")))
        for line in self.plan.lines(): self.plan_task.step(line)
        self.plan_task.step(self.plan.lines()[0])
        self.show("label", f"{len(ms)} steps" + (" (as last time)" if how == "saved" else ""), 2.2)
        self.plan_step(self.plan.next())

    def plan_step(self, goal):
        if not goal or not self.plan: return
        n = self.plan.at + 1
        ghost.context = f"{n}/{len(self.plan.ms)}"                                                     # the pill says which milestone
        if self.plan_task: self.plan_task.step(f"Step {n}: {goal[:80]}")
        self.begin_job(goal, goal, plan=self.plan)

    def plan_result(self, kind, words):
        """A milestone's job ended: the plan goes on, tries that step once more, or asks."""
        run = self.plan
        if not run: return
        job = getattr(self, "past", None)
        changed = bool(job is not None and getattr(job, "plan", None) is run and any(isinstance(x, str) and not x.endswith("[nothing changed]") and re.match(r"(pressed|typed|chose|switched|searched|dragged)", x) for x in getattr(job, "steps", [])))
        act, what = run.finished({"gone": "stopped"}.get(kind, kind), words, changed)
        if act in ("next", "again"): QTimer.singleShot(900, lambda: self.plan is run and self.plan_step(what)); return
        task = self.plan_task
        if act == "done":
            ghost.context = ""
            try:
                import planner
                planner.Plans().keep(run.said, run.ms)
            except Exception: log_error(sys.exc_info())
            if task: self.tasks.finish(task, "done", f"{len(run.ms)} steps")
            self.plan = self.plan_task = None
            self.talk.plain = True; self.talk.avoid = None; self.talk.answer("All steps done", what); return
        if task:
            if run.can_retry(): task.retry_hook = lambda r=run: self.on_main(lambda: self.retry_plan(r))          # never for a send that may have gone already
            self.tasks.finish(task, "failed" if act == "ask" else "stopped", what.split("\n")[0][:120])
        self.plan_task = None
        if act == "ask": self.talk.plain = True; self.talk.avoid = None; self.talk.answer("A step needs you", what + "\n\n" + run.report())

    def retry_plan(self, run):
        goal = run.retry()
        if not goal: self.show("label", "Nothing to try again", 2); return
        self.plan = run
        self.plan_task = self.tasks.track(romanize(run.said)[:60], "plan", stop=lambda: self.on_main(lambda: self.end_plan("Stopped")))
        self.show("label", f"Trying step {run.at + 1} again", 2); self.plan_step(goal)

    def end_plan(self, note=""):
        ghost.context = ""
        tok = getattr(self, "plan_token", None)
        if tok: tok.cancel("stopped")
        run, self.plan = self.plan, None
        task, self.plan_task = self.plan_task, None
        if run and self.job and getattr(self.job, "plan", None) is run: self.end_job(note or "Stopped")
        if run:
            cur = run.current()
            if cur and cur["state"] == "running": cur["state"] = "stopped"
            run.over = True
            if task and note != "sab roko" and run.can_retry(): task.retry_hook = lambda r=run: self.on_main(lambda: self.retry_plan(r))          # "retry" goes on from the step it was on
        if task: self.tasks.finish(task, "stopped", note or "ended")

    def connect_service(self, act):
        """Gmail drafts and the calendar link, asked in a private box (the password and the link are never shown or said aloud),
        kept only in the Windows Credential Manager."""
        import mail, calics
        if act == "gmail_off": mail.forget_login(); self.show("label", "Gmail disconnected", 2); return
        if act == "gmail":
            webbrowser.open("https://myaccount.google.com/apppasswords")
            address, ok = QInputDialog.getText(None, "Arvox: connect Gmail", "Your Gmail address:")
            if not ok or not address.strip(): return
            password, ok = QInputDialog.getText(None, "Arvox: connect Gmail", "App password (16 letters, from the page that just opened).\nArvox only saves drafts: it can never send mail.", QLineEdit.Password)
            if not ok or not password.strip(): return
            def work():
                try: mail.save_login(address, password); self.events.put(("call", lambda: self.show("label", "Gmail connected: drafts only, never sends", 3)))
                except Problem as p: self.events.put(("problem", str(p)))
            threading.Thread(target=work, daemon=True).start(); return
        url, ok = QInputDialog.getText(None, "Arvox: connect your calendar", "Your calendar's secret iCal address (Google Calendar, Settings, your calendar,\n\"Secret address in iCal format\"). It is kept private and only read.", QLineEdit.Password)
        if not ok or not url.strip(): return
        try: calics.save_address(url); self.show("label", "Calendar connected (read only)", 3)
        except Problem as p: self.show("error", str(p), 4)

    def care(self, act, data):
        """The parts of health and accessibility that belong to the app itself."""
        self.talk.plain = True; self.talk.avoid = None
        if act == "history":
            rows = getattr(self, "history", [])
            text = "\n".join(f"{time.strftime('%H:%M', time.localtime(t))}  {said[:60]}  ->  {what[:40]}" for t, said, what in rows[-20:]) or "No commands yet since Arvox started"
            self.talk.answer("Your last commands", text + "\n\nKept only while Arvox is open, never saved. Say 'command history saaf karo' to clear it.")
        elif act == "forget_history": self.history = []; self.show("label", "Command history cleared", 1.6)
        elif act == "contrast": self.put(a11y_contrast=bool(data)); self.talk.answer("High contrast " + ("on" if data else "off"), "It shows after Arvox starts again: right click the pill, choose Quit, then open Arvox.")
        elif act == "rate": self.put(a11y_rate=int(data)); guide.voice.rate = int(data); self.show("label", {-3: "Reading slower", 3: "Reading faster"}.get(int(data), "Normal reading speed"), 1.6)
        elif act == "window": self.open()
        elif act == "ask_agent":                                      # "Agent, ..." goes to the agents' chat
            self.open(); w = self.window
            if w and "Chat" in agents_ui.TABS: w.show_tab("Chat"); w.tabs.paint("Chat"); w.agent_pages.send(str(data or "")) if data else None
        elif act == "circle":                                         # "screen pe poochho": Circle to Ask, with the question if one was said
            self.circle(str(data or ""))
        elif act in ("gmail", "gmail_off", "calendar_link"): self.connect_service(act)
        elif act == "extension": self.setup_extension()
        elif act == "browser_pack": self.browser_pack()
        elif act == "browser_show":                                   # the Arvox browser on the screen, to log in to a site once (or back to the background)
            try:
                import nocaweb
                if not nocaweb.available(): self.talk.answer("Arvox browser", "Say 'browser pack download karo' first."); return
                threading.Thread(target=lambda: nocaweb.show(bool(data != "off")), daemon=True).start()
                self.talk.answer("Arvox browser", "Log in to your sites here once. Arvox then works in this browser in the background. Say 'Arvox browser chhupao' when done." if data != "off" else "The Arvox browser is back in the background.")
            except Exception: log_error(sys.exc_info())
        elif act == "extension_status":
            import browser
            on = browser.bridge.connected
            self.talk.answer("Browser extension", ("Connected" + (f" (version {browser.bridge.version})" if browser.bridge.version else "") + ". Arvox reads web pages through it in Chrome and Edge.") if on else
                             "Not connected. Say 'extension jodo' to set it up, or open Chrome once if it is set up already.")
        elif act == "outreach":                                       # "is job ke liye email likho": Job Outreach, with the copied link
            self.open(); w = self.window
            if w: w.show_tab("Jobs"); w.tabs.paint("Jobs"); w.agent_pages.open_outreach()
        elif act == "agents":
            self.open(); w = self.window
            if w: w.show_tab(data if data in agents_ui.TABS else "Agents"); w.tabs.paint(data if data in agents_ui.TABS else "Agents")

    def talk_back(self, said, doing, order, result=None):
        """A short spoken reply for this command, made by the AI for this moment (reply.py). Quiet when none comes in time."""
        turn = guide.voice.turn

        def run():
            import reply
            text = reply.make(self.router, order, said, doing, self.cfg, result)
            if text and (result or guide.voice.turn == turn) and not getattr(self.keys, "active", False):        # never over the person's own voice
                guide.voice.say(text)
        threading.Thread(target=run, daemon=True).start()

    def keep_engine(self):
        """Starts the agent engine in the background, for agents that run on a schedule."""
        def run():
            try: agents.engine.start(self.router, providers(self.cfg), lambda p: self.router.models(p, "chat")[0][0], wait=180)
            except Exception as e: log_error(sys.exc_info()) if not isinstance(e, agents.Problem) else None
        threading.Thread(target=run, daemon=True).start()

    def remember_command(self, said, what):
        """Command history for this session only: in memory, never written to disk."""
        self.history = (getattr(self, "history", []) + [(time.time(), " ".join(str(said).split())[:120], str(what)[:80])])[-30:]

    def health_tick(self):
        """Every five minutes: Arvox's own memory, to notice a slow leak; and a nearly full disk. Each said at most once in six hours."""
        try:
            import health
            health.watch.add(health.own_memory_mb())
            now = time.time()
            if now - getattr(self, "health_told", 0) < 6 * 3600 or self.state != "idle": return
            dsk = health.disk()
            note = ("Arvox's memory keeps growing. Restarting it once will help" if health.watch.leaking()
                    else f"The disk is almost full: {dsk[1]} GB free" if dsk and dsk[0] < 5 else "")
            if note: self.health_told = now; self.show("label", note, 4)
        except Exception: pass

    def flow_due(self):
        """Every half minute: a scheduled workflow that is due runs, when Arvox is not busy. It never says yes to anything by itself."""
        busy = self.state in ("held", "work", "live") or self.job or getattr(self, "flowing", None) or self.updating
        if busy: return
        try:
            import flows
            for s in flows.due()[:1]:
                f = flows.get(s["flow"])
                if f: self.show("label", f"Scheduled: {f['name'][:30]}", 2); self.run_flow(f["name"], s.get("vars", {}), 0)
        except Exception: log_error(sys.exc_info())

    def run_flow(self, name, values, start=0):
        """Runs a workflow on its own thread, one step after another, each the way a spoken command is done. Esc stops it."""
        import flows
        flow = flows.get(name)
        if not flow or getattr(self, "flowing", None): return
        state = self.flowing = {"stop": False}; order = providers(self.cfg)
        flow_task = self.tasks.track("Workflow: " + flow["name"][:50], "flow", stop=lambda: state.update(stop=True))

        def stopped(): return state["stop"]

        def tell(words): self.events.put(("call", lambda: self.show("label", words, 1.6)))

        def wait_job():
            end = time.time() + 5
            while self.job is None and time.time() < end and not stopped(): time.sleep(.1)
            job = self.job
            while self.job is job and job is not None and not stopped(): time.sleep(.2)
            if stopped() and self.job: self.events.put(("call", lambda: self.end_job("Stopped")))
            return getattr(job, "kind", "") if job else ""

        def do(text):
            spot = self.spot = screen.Spot(); spot.ready.wait(.5)
            try:
                plan = commands.decide(self.router, order, "Arvox " + text, spot)
                if not plan: return "failed: I did not understand it"
                typed = commands.run(plan[0], text, stopped, (self.router, order), [])
                if typed:
                    time.sleep(.3); screen.send(*[(0, ord(c), up) for c in typed for up in (0, 1)])
                return "done"
            except Problem as p:
                if p.kind == "show":
                    w = p.what
                    if w.get("work"):
                        self.events.put(("call", lambda: self.begin_job(*w["work"], recipe=w.get("recipe"))))
                        kind = wait_job()
                        return "done" if kind == "done" else "unsure" if kind == "unsure" else f"failed: the task ended ({kind or 'stopped'})"
                    self.events.put(("show", w)); return "done"
                if p.kind == "unsure": return "unsure"
                return "failed: " + str(p)

        def see(words):
            try:
                page = guide.read_page(1.2, fresh=True)
                flat = lambda x: " ".join(re.sub(r"[^a-z0-9 ]+", " ", (x or "").lower()).split())
                want = flat(words)
                if any(want and want in flat(f"{t.name} {t.value}") for t in page.rows): return True
            except Problem: pass
            try:
                import vision
                return vision.find(screen.current(), words) is not None          # read on this PC only
            except Exception: return False

        def fact(what):
            try:
                import hands
                return hands.fact(what, (self.router, order))[0]
            except Problem: return ""

        ways = {"do": do, "see": see, "app": lambda: screen.app_now() or screen.program_of(screen.current()), "fact": fact, "stopped": stopped, "tell": tell}

        def work():
            try: kind, words = flows.FlowRun(flow, values, ways, start).run()
            except Exception: log_error(sys.exc_info()); kind, words = "stopped", "Something broke in the workflow"
            finally: self.flowing = None
            self.tasks.finish(flow_task, "done" if kind == "done" else "stopped", (words or "")[:120])
            self.events.put(("call", lambda: (setattr(self.talk, "plain", True), setattr(self.talk, "avoid", None), self.talk.answer(("Workflow done" if kind == "done" else "Workflow stopped"), words))))
        self.show("label", f"Workflow: {flow['name'][:30]}", 1.6)
        threading.Thread(target=work, daemon=True).start()

    def job_news(self, kind, words):
        try:                                                                               # the frame and tab round the window it works in (0.47.0)
            if kind in ("done", "bad", "broke", "gone", "unsure", "report"): ghost.working(False)
            elif self.job is not None and self.job.on: ghost.working(True, waiting=kind in ("pause", "ask", "form", "card"), paused=kind == "pause" and getattr(self.job, "why", "") == "user")
        except Exception: pass
        task = self.job_task
        if task and kind == "step" and words and not re.match(r"(?:Going on|Got it)\b", words): task.step(words)
        if task and kind in ("pause", "ask", "form", "card") and task.state == "running": task.set("asking" if kind in ("ask", "form") else task.state)
        elif task and kind == "step" and task.state == "asking": task.set("running")
        if kind in ("done", "bad", "broke", "gone", "unsure"):
            if task and self.job is not None and (kind == "unsure" or getattr(self.job, "once", None) or getattr(self.job, "public", 0)): task.retry_hook = None          # it pressed send, post or buy: "retry" could do it twice
            if task: self.tasks.finish(task, {"done": "done", "unsure": "unsure", "gone": "stopped"}.get(kind, "failed"), (words or "")[:120]); self.job_task = None
            run = getattr(self.job, "plan", None) if self.job else None
            if run is not None and run is self.plan:                                         # a milestone of a plan ended: the plan decides what comes next
                self.past, self.job = self.job, None
                self.plan_result({"bad": "failed", "broke": "failed"}.get(kind, kind), words)
                if kind in ("done", "unsure", "bad") and not self.plan: QTimer.singleShot(1800, self.next_parked)
                if kind == "bad": self.show("error", words, 3)
                return
            if kind in ("done", "unsure", "bad"): QTimer.singleShot(1800, self.next_parked)          # a job that a newer order pushed aside goes on now
            if self.brain and self.job:
                try: self.brain.memory.task("work", "", (words or "")[:120], {"done": "done", "unsure": "not confirmed"}.get(kind, "stopped"))
                except Exception: pass
            self.past, self.job = self.job, None
        if kind == "broke": log_error((RuntimeError, RuntimeError(words), None)); kind, words = "bad", "Something broke"
        if kind == "done": self.said = words; self.show("done", "", 3.2)
        elif kind == "bad": self.show("error", words, 5); self.more_keys(words)
        elif kind == "unsure": self.show("unsure", words, 5)
        elif kind == "report":                                                            # stopped part way: what got done, checked or not
            self.talk.plain = True; self.talk.avoid = None; self.talk.answer("What got done", words)
        elif kind in ("card", "form"):
            self.talk.plain = True; self.talk.avoid = None; self.talk.answer("Found" if kind == "card" else "Check before it is sent", words + ("" if kind == "card" else "\n\nSay yes to send, or tell me what to change."))
        else: self.pill.update()

    def end_job(self, note=""):
        job, self.job = self.job, None
        ghost.working(False)
        working = bool(job and job.on)
        if job: job.stop()
        task, self.job_task = self.job_task, None
        if task: self.tasks.finish(task, "stopped", note or "ended")
        run = getattr(job, "plan", None) if job else None
        if working and run is not None and run is self.plan: self.plan_result("stopped", note or "Stopped")          # a milestone stopped by hand stops its plan
        if job and note: self.show("label", note, 1.4)
        if job and note == "Stopped" and len(job.trail.rows) >= 2:                       # Esc part way: what got done, so nothing is guessed
            self.talk.plain = True; self.talk.avoid = None; self.talk.answer("Stopped. What got done", job.report() + "\n\nSay 'jahan ruka tha wahan se karo' to go on.")

    # -- tasks (tasks.py)
    def track_job(self, job, task=None):
        """A job is a task: shown in the tray, stopped by Stop or "sab roko", paused by "sab pause karo". task: the waiting task it goes on with."""
        hooks = dict(stop=lambda j=job: self.on_main(lambda: self.job is j and self.end_job("Stopped")), pause=lambda j=job: j.hold("pause", "Paused. Say sab chalu karo"), resume=lambda j=job: j.go())
        self.job_task = self.tasks.adopt(task, **hooks) if task is not None and task.live else self.tasks.track(romanize(job.said or job.goal)[:70], "job", **hooks)
        job.task = self.job_task                                                          # a long job keeps its spine with its task (spine.py)

    def on_main(self, fn):
        """fn on Qt's own thread: at once when already there, else through the event queue."""
        if threading.current_thread() is threading.main_thread(): fn()
        else: self.events.put(("call", fn))

    def park_job(self):
        """A newer order came while a job was working: the job waits its turn and goes on afterwards, from where it was."""
        job = self.job
        if not job or not job.on or not job.steps or getattr(job, "secret_typed", False): return
        try:
            import resume
            self.tasks.park(romanize(job.said or job.goal)[:70], resume.data_of(job, "parked"), task=self.job_task); self.job_task = None          # end_job leaves it waiting
            self.show("label", "The other task waits, and goes on after this", 2.2)
        except Exception: log_error(sys.exc_info())

    def next_parked(self, tries=0):
        """Goes on with the job that waited, when nothing else is happening."""
        if not self.tasks.parked or self.job: return
        if self.state in ("held", "work", "live") or getattr(self, "flowing", None) or not screen.person_free():          # it waits while the person types, moves the mouse or watches full screen
            if tries < 200: QTimer.singleShot(1500, lambda: self.next_parked(tries + 1))
            return
        t = self.tasks.take_parked()
        if t and t.data: self.resume_job(t.data, t)

    def go_on_parked(self, tid):
        """The tray's Go on: this job now, the one running (if any) waits."""
        with self.tasks.lock:
            t = next((x for x in self.tasks.parked if x.id == tid), None)
            if not t: return
            self.tasks.parked.remove(t)                                  # taken out first: the job parked next must not take its place
        self.park_job(); self.end_job()
        if t.data: self.resume_job(t.data, t)

    def stop_task(self, tid):
        self.tasks.stop(tid, "you stopped it"); self.tray_tick(True)

    def stop_everything(self):
        """"sab roko", Ctrl + Alt + Esc, Esc twice, or Stop all: every task, job, workflow and waiting job stops, every question that waits
        for a yes is dropped, and an AI call that is in flight is given up."""
        n = self.tasks.stop_all("sab roko")
        self.end_plan("sab roko")
        self.halt = self.turn; self.turn_token[1].cancel("sab roko")
        if self.job: self.end_job()
        if getattr(self, "flowing", None): self.flowing["stop"] = True
        commands.waiting.clear(); self.badges.hide(); self.picker.hide()
        if getattr(self, "circling", None):
            try: self.circling.cancel()
            except Exception: pass
        if self.state == "held": self.up(None, keep=False)
        self.show("label", "Stopped everything" if n != 1 else "Stopped", 2)
        self.tray_tick()

    def all_tasks(self, word):
        if word == "stop": self.stop_everything()
        elif word == "pause":
            self.tasks.pause_all(); self.show("label", "Everything paused. Say sab chalu karo", 3)
        elif word == "go":
            self.tasks.resume_all()
            if self.job and self.job.paused(): self.job.go()
            self.show("label", "Going on", 1.4)
        elif word == "what":
            self.talk.plain = True; self.talk.avoid = None
            self.talk.answer("What is running", self.tasks.summary() + ("\n\nSay 'dusra wala roko' to stop one by its number." if len(self.tasks.live()) > 1 else "")); self.tray_tick(True)
        elif isinstance(word, tuple) and word[0] == "stop":
            t, why = self.tasks.nth(word[1], getattr(self, "said_at", None))
            if t is None: self.show("label", "That one already finished" if why == "gone" else "There is no task with that number. Say 'kya chal raha hai'", 3); return
            name = t.title[:40]; t.stop("you stopped it")
            if self.job_task is None and self.job and not any(x.kind == "job" and x.live for x in self.tasks.live()): self.end_job("Stopped")
            self.show("label", f"Stopped: {name}", 2.2); self.tray_tick(True)
        elif word == "first":
            t = self.tasks.first()
            self.show("label", f"First: {t.title[:40]}" if t else "Nothing is waiting", 2.2); self.tray_tick(True)
        elif word == "retry":
            t = self.tasks.retry()
            self.show("label", f"Trying again: {t.title[:40]}" if t else "Nothing failed just now", 2.2); self.tray_tick(True)

    def went_background(self):
        """A command stepped off the screen: the person can speak again while it finishes."""
        if self.state == "work": self.show("label", "Working on it. You can speak", 2.2)
        self.tray_tick()

    def later(self, value):
        """What a background command shows, once the person is not speaking or giving an order. Marks are dropped
        when another window is in front now, because they would point at the wrong place."""
        item, window, made, token = value
        if made < self.tasks.stopped_at or (token is not None and token.cancelled): return          # stopped meanwhile ("sab roko", Stop, Esc): never shown
        if self.state in ("held", "work", "live") or self.typing.isVisible() or self.tasks.held.is_set():
            if time.monotonic() - made < 300: QTimer.singleShot(400, lambda: self.events.put(("later", value)))
            return
        name, what = item
        if name == "text": return                                                         # writing never lands in another window later
        if name == "show" and isinstance(what, dict) and what.get("marks") and window and front_window() != window:
            what = dict(what); what["marks"] = []
            if not what.get("card"): return
        self.events.put((name, what))

    def banner_tick(self):
        """The strip shows while a job works on the screen, and goes when it waits, asks, or is done."""
        job = self.job
        try:
            if job and job.on and not job.paused(): self.banner.say(("Arvox is using the screen  \u00b7  click or press Esc to take over" if auto.CLICK_TO_TAKE_OVER else "Arvox is using the screen  \u00b7  move the mouse or press Esc to take over"))
            elif self.banner.isVisible(): self.banner.hide()
        except Exception: log_error(sys.exc_info())

    def tray_tick(self, asked=False):
        try: self.tray.refresh(asked)
        except Exception: log_error(sys.exc_info())

    def go_on(self, past, raw):
        """Words that belong to a job that has just ended, such as "no, the light one"."""
        if self.job: return
        self.past = None; mine = [None]
        past.tell = lambda kind, words: self.events.put(("call", lambda: self.job is mine[0] and self.job_news(kind, words)))
        self.clear_stage(); self.job = mine[0] = past.after(raw); self.track_job(self.job); self.job.start()

    # -- typing instead of talking
    def type_instead(self):
        """The same as talking, for a quiet room. A job waits until the words are there."""
        if not providers(self.cfg): self.open(); return
        if self.state in ("held", "work"): return
        if self.job and (not self.job.paused() or self.job.why == "user"): self.job.why = ""; self.job.hold("listen", "Type what to change")
        self.typing.appear("What should change?" if self.job else "What should Arvox do?")

    def typed_in(self, text):
        """What was typed goes the same way as what was said."""
        if not text: self.heard_nothing(); return
        job = Early(0); job.raw, job.who, job.typed = text, (providers(self.cfg) or [""])[0], True; job.done.set()
        if self.live: self.live.todo.put((job, b"", time.time())); return
        if self.state in ("held", "work"): self.show("label", "Still busy, try again", 2); self.heard_nothing(); return
        self.turn += 1; self.hands = False; self.certain = True; self.spot = screen.Spot(); self.spot.hands = True; self.show("work"); self.heard = text
        threading.Thread(target=self.think, args=(dict(self.cfg), front_window(), b"", time.time(), job), daemon=True).start()

    def tell_once(self, kind, text, every=120):
        """A short note, at most once every so many seconds for the same kind, so the person knows why nothing happened."""
        told = getattr(self, "told_kinds", {})
        if time.time() - told.get(kind, 0) < every: return
        told[kind] = time.time(); self.told_kinds = told
        self.events.put(("call", lambda: QTimer.singleShot(150, lambda: self.state == "idle" and self.show("label", text, 4))))

    # -- just "Arvox": what each wake teaches (wakegate.py)
    def wake_confirmed(self, score=None):
        """The wake led to an order: it was the user, and the ear's level may learn from it."""
        self.wake_level.confirm(self.wake_score if score is None else score)
        if self.ears: self.wake_level.apply(self.ears.ear)

    def wake_false(self):
        """The wake led to nothing. Counted for this session only, never learned from."""
        if self.wake_level.false_wake() and self.ears: self.wake_level.apply(self.ears.ear)

    def wake_nothing(self, turn):
        """No speech followed the name. After a doubtful wake the user is asked, with one tap, whether it was them."""
        if not self.wake_doubt or self.live or self.state not in ("idle", "label", "done") or self.turn != turn: self.wake_false(); return
        self.asking = token = (turn, self.wake_score)
        self.show("asked", "Was that you?", wakegate.ASK_SECONDS)
        QTimer.singleShot(int(wakegate.ASK_SECONDS * 1000) + 60, lambda: self.wake_answer(None, token))

    def wake_answer(self, yes, token=None):
        """Yes counts as a confirmed wake, No (or no answer) as a wake that led to nothing."""
        asking = getattr(self, "asking", None)
        if not asking or (token is not None and token is not asking): return
        self.asking = None
        if yes: self.wake_confirmed(asking[1]); self.show("label", "Thanks. I will listen for you better", 1.6)
        else:
            self.wake_false()
            if self.state == "asked": self.show("idle")

    def heard_nothing(self):
        """The user said nothing after all, so the work goes on."""
        if self.job and self.job.why == "listen": self.job.go(self.job.single)

    def job_word(self, raw):
        """"Wait", "continue", "next step", "stop", "yes", or the answer to a question. True when it was one of these."""
        job, t = self.job, commands.simple(raw); self.brief = False
        word = tasks.heard(t)                                                   # "sab roko", "sab pause karo", "kya chal raha hai": about every task, before any job hears it
        if word: self.events.put(("quiet", None)); self.events.put(("call", lambda: self.all_tasks(word))); return True
        self.spot.ready.wait(.35); writing = self.spot.box == "box" and not getattr(self.spot, "hands", False)
        if not job:
            if self.lesson and not self.lesson.done and re.search(auto.CHANGE, t) and not commands.quick(raw) and not writing:
                self.lesson.change(romanize(raw)); self.events.put(("quiet", None)); self.events.put(("call", lambda: self.next_step("the user changed the goal"))); return True
            past = self.past
            if past and time.time() - past.ended < 90 and auto.follows(t) and not writing and not commands.quick(raw) and "steps" not in commands.waiting: self.events.put(("quiet", None)); self.events.put(("call", lambda: self.go_on(past, raw))); return True
            return False
        word = auto.control(t, job)
        if word or job.asked: self.events.put(("quiet", None))
        if not word and job.asked: job.go(answer=raw); return True
        if not word:
            told = re.match(commands.NAME, t); bare = " ".join(raw.split()[2 if told.group(1) else 1:]) if told else raw
            what = auto.meant(commands.simple(bare), bare, job, commands.quick(bare) or wishes.by_hand(commands.simple(bare), bare), writing, bool(wishes.about_screen(commands.simple(bare), bare, self.spot.site, writing)))
            if what == "add": self.events.put(("quiet", None)); job.add(bare); return True
            if not what: self.events.put(("quiet", None)); return True
            self.brief = not job.paused() or job.why == "listen"; job.hold("other"); return False          # something else is done first, and the work waits
        if word == "stop": self.events.put(("call", lambda: self.end_job("Stopped")))
        elif word == "pause": job.hold("pause")
        else: job.go(word == "next", word == "yes")
        return True

    # -- pointing at things and lessons
    def display(self, what):
        """Puts an answer, marks or a lesson on the screen."""
        self.show("idle")
        if what.get("work") and self.job: self.job.add(what["work"][1]); return             # a switch that is not visible belongs to the work that is going on
        if what.get("work"): self.begin_job(*what["work"], recipe=what.get("recipe")); return
        if what.get("resume"): self.resume_job(what["resume"]); return
        if what.get("flow"): self.run_flow(*what["flow"]); return
        if what.get("care"): self.care(*what["care"]); return
        if what.get("copy"):
            self.kept = None; self.qt.clipboard().setText(what["copy"])
            if not what.get("card"): self.said = "Link copied"; self.show("done", "", 2.4); return
        if what.get("step"): self.next_step("the user said it is done") if self.lesson else self.show("label", "No lesson is running", 2); return
        keep = [m for m in self.stage.marks if m.shape == "note" or m.text == " "] if what.get("marks") and not what.get("card") else []      # drawings stay together
        self.clear_stage()
        if what.get("clear"): self.show("label", "Cleared", 1.2); return
        if what.get("guide"):
            self.lesson, self.count = what["guide"], 0; wishes.teaching["on"] = True; self.talk.avoid = None; self.talk.step(1, "Looking at the window...", busy=True); self.next_step(); return
        marks = keep + (what.get("marks") or []); drawn = any(m.shape == "note" or m.text == " " for m in marks)
        if marks: self.stage.show_marks(marks, 0 if what.get("card") or drawn else 14); self.follow(marks)
        if what.get("card"): self.talk.plain = bool(marks) or what.get("title") == "On your screen"; self.talk.avoid = self.around(marks); self.talk.answer(what.get("title") or "Arvox", what["card"])
        elif what.get("note"): self.said = "Here: " + what["note"] if not drawn else "Marked"; self.show("done", "", 2.4)

    def around(self, marks):
        """The place of the marks in Qt's own measure, so the card can stay clear of it."""
        boxes = [self.stage.spot(m).translated(QPointF(self.stage.zero)) for m in marks if m.box]
        out = boxes[0] if boxes else None
        for b in boxes[1:]: out = out.united(b)
        return out

    def follow(self, marks, event=lambda what: None):
        if self.follower: self.follower.stop()
        mine = [None]
        def tell(now): self.events.put(("call", lambda: self.follower is mine[0] and self.stage.isEnabled() and self.stage.settle()))
        self.follower = mine[0] = guide.Follower(marks, tell, lambda what: self.events.put(("call", lambda: self.follower is mine[0] and event(what))))

    def clear_stage(self):
        if self.follower: self.follower.stop(); self.follower = None
        self.lesson, self.thinking, self.due = None, False, 0; wishes.teaching["on"] = False; self.stage.clear(); self.talk.hide()

    def stepped(self, what):
        """The user pressed the circled control, or the window changed. A moment later the next step is worked out."""
        if not self.lesson or self.lesson.done or self.thinking: return
        if what == "pressed" or (what in ("moved", "title", "enter") and not (self.lesson.thing and what == "title")): self.due = time.time() + (1.0 if what == "pressed" else 1.4); self.why = {"pressed": "the user pressed it"}.get(what, "the window changed")

    def next_step(self, why=""):
        if not self.lesson or self.thinking: return
        self.thinking, self.due, lesson = True, 0, self.lesson; self.stage.clear()
        if self.count: self.talk.step(self.count, self.talk.text.text(), busy=True)

        def run():
            fine = True
            try: out = lesson.next(why)
            except Problem as p: fine = False; out = (str(p) + ". Say \u201cnext\u201d to try again.", None, False)
            except Exception: fine = False; log_error(sys.exc_info()); out = ("Something broke. Say \u201cnext\u201d to try again.", None, False)

            def done():
                if self.lesson is not lesson: return
                self.thinking = False; self.count += fine; say, thing, end = out
                marks = [guide.Mark("circle", thing, "")] if thing else []
                self.stage.show_marks(marks) if marks else self.stage.clear(); self.talk.avoid = self.around(marks)
                self.talk.step(max(1, self.count), say, end); self.follow(marks, self.stepped)
                if end: wishes.teaching["on"] = False; lesson.done = True
            self.events.put(("call", done))
        threading.Thread(target=run, daemon=True).start()

    def choose(self, n):
        """A line in the list of files was clicked instead of said."""
        if self.state in ("held", "work", "live") or "rows" not in commands.waiting: return
        self.turn += 1; self.show("work"); my, order = self.turn, providers(self.cfg)

        def run():
            try: commands.run([("picked", "", n)], "", lambda: self.halt == my, (self.router, order), notes := []); self.events.put(("did", " \u2192 ".join(notes)))
            except Problem as p: self.events.put(("show", p.what) if p.kind == "show" else (p.kind if p.kind in ("ask", "pick", "numbers", "unsure") else "problem", str(p)))
            except Exception: log_error(sys.exc_info()); self.events.put(("problem", "Something broke"))
        threading.Thread(target=run, daemon=True).start()

    def again(self):
        if self.state in ("held", "work", "live") or not self.unsent: return
        self.heard = ""; self.show("work")
        self.spot = screen.Spot(False)
        threading.Thread(target=self.think, args=(dict(self.cfg), "retry", self.unsent, time.time()), daemon=True).start()

    def work(self, cfg, window, keep, t0):
        try:
            self.opening.join()
            if self.fail: raise self.fail
            if keep: self.rec.finish_word()
            pcm, spoke = self.rec.stop()
            if not keep: return
            if self.rec.refused:
                self.refusals += 1; self.note_speed(voice=max(0, self.rec.guard.best), let_in=0)
                if self.hands: self.events.put(("quiet", None)); self.tell_once("voice", "That did not sound like your voice, so I left it"); return
                raise Problem("Not your voice?  Record it again in Preferences" if self.refusals % 3 == 0 else "That is not your voice", "voice")
            self.refusals = 0
            if not spoke:
                self.events.put(("quiet", None))
                why = self.rec.why
                if why and not self.hands and time.time() - self.held_at > .7: self.tell_once("why:" + why[:20], why, 20)     # held the key and said something: say why nothing was heard
                return
            e = self.rec.engine
            self.speech_seconds = e.speech * .032 if e and e.ok else len(pcm) / 32000
            job = self.early
            if job and self.rec.heard <= job.heard + 1: job.wanted = True; job.done.wait()
            else: job = None
            self.think(cfg, window, pcm, t0, job)
        except Problem as p: self.events.put(("unsure" if p.kind == "unsure" else "problem", str(p)))
        except Exception: log_error(sys.exc_info()); self.events.put(("problem", "Something broke"))

    def think(self, cfg, window, pcm, t0, job=None):
        tok = self.tasks.watch(tasks.Token()); self.turn_token = (self.turn, tok); tasks.fresh_turn(window)          # Esc or "sab roko" cancels this turn, its AI call included
        try:
            with tasks.use(tok): self.think_now(cfg, window, pcm, t0, job, tok)
        finally: self.tasks.unwatch(tok)

    def think_now(self, cfg, window, pcm, t0, job, tok):
        try:
            order, my, hands_free = providers(cfg), self.turn, self.hands
            gated, score = hands_free and self.gated, self.wake_score
            stopped = lambda: self.halt == my or tok.cancelled
            self.unsent = pcm
            t = time.time()
            if job and job.raw: raw, who, listen = job.raw, job.who, job.listen
            else:
                job = None
                raw, who = self.text_of(cfg, order, pcm, self.hands, final=True)
                listen = time.time() - t
            self.unsent = None
            if order and who != order[0] and time.time() - self.told > 86400 and any(s[:2] == (order[0], "speech") and u > time.time() + 60 for s, u in dict(self.router.rest).items()):
                self.told = time.time(); slow = f"{NAMES.get(order[0], order[0])} limit reached. {NAMES.get(who, who)} is slower"          # said once a day, so nobody wonders
                self.events.put(("call", lambda: QTimer.singleShot(3000, lambda: self.state == "idle" and self.show("label", slow, 4))))
            if stopped(): return
            if hands_free and raw is not None: self.certain = True
            if hands_free and raw is None and self.woke >= wake.SURE:                          # the ear heard the name, the words did not show it
                self.events.put(("quiet", None)); self.events.put(("call", lambda: self.show("label", "Did not catch \u201cArvox\u201d clearly. Say it again", 2.4))); return
            writing = getattr(self.spot, "box", "") == "box" and not getattr(self.spot, "hands", False)          # words to type into a box: only a bare "cancel" cancels
            if raw and (re.fullmatch(CANCEL_ONLY, romanize(raw).lower()) if writing else re.search(CANCEL_TAIL, romanize(raw).lower())):          # "... nahi, rehne do": the order is dropped
                if self.job and re.fullmatch(CANCEL_ONLY, romanize(raw).lower()):                # only "cancel" while a job works: the job stops
                    self.events.put(("quiet", None)); self.events.put(("call", lambda: self.job and self.end_job("Stopped"))); return
                self.events.put(("quiet", None)); self.events.put(("call", lambda: self.show("label", "Cancelled", 1.6))); return
            if gated:
                nothing = not re.search(r"\w", raw or "") or (who != "local" and phantom(raw, getattr(self, "speech_seconds", 9)))
                self.events.put(("call", (lambda: self.wake_false()) if nothing else (lambda: self.wake_confirmed(score))))      # the level learns only from wakes that led to an order
            if not re.search(r"\w", raw or ""): self.events.put(("quiet", None)); return
            if who != "local" and phantom(raw, getattr(self, "speech_seconds", 9)):           # words speech-to-text makes up from noise
                self.events.put(("quiet", None)); self.tell_once("phantom", "I did not catch that. Say it again", 30); return
            if self.job_word(raw): return
            self.events.put(("heard", romanize(raw)))
            t = time.time(); typed = bool(job and job.typed); later = self.job if self.job and self.brief else None
            made = job and (job.plan or job.text)
            calls = self.router.calls
            plan = job.plan if made else commands.decide(self.router, order, "Arvox " + raw if typed else raw, self.spot)
            if who != "local" and not made: instant.note("listen", listen * 1000)
            instant.note("decide", (time.time() - t) * 1000)
            if typed and not plan and not stopped(): raise Problem("I did not understand that", "bad")
            if stopped(): return
            if plan:
                clean = job.clean if made else time.time() - t
                while shortcut.modifiers_held() and time.time() - t < 3: time.sleep(.01)
                try:
                    shortcut.allow_front()
                    commands.tongue["is"] = "English" if cfg["language"] == "Hinglish" and rules.spoken_english(raw) else cfg["language"]          # asked in English, answered in English
                    if instant.duplicate(plan[0], front_window()): self.events.put(("did", "Done once (heard twice)")); return
                    talk = cfg.get("talk_back") and not typed
                    if talk: self.talk_back(raw, plan[1], order)              # the reply is made while the command runs
                    acted = time.time()
                    with self.tasks.turn(romanize(raw)[:60] or plan[1], "command", tok):         # one command after another on the screen; a slow part can step off it
                        text = commands.run(plan[0], raw, stopped, (self.router, order), notes := [])
                    instant.note("act", (time.time() - acted) * 1000); instant.note("total", (time.time() - t0) * 1000)
                    if text:                                         # the writing part of "open Notepad and write ..."
                        self.spot = screen.Spot(False); self.spot.box = screen.focus()
                        self.events.put(("text", (text, "", front_window(), time.time() - t0)))
                    else: self.events.put(("did", " \u2192 ".join(notes) or plan[1]))
                    if later and later.why == "other" and all(x[0] in auto.SMALL for x in plan[0]): later.go(later.single)
                    import engine
                    engine.note("command", seconds=time.time() - t0, steps=len(plan[0]), ai=self.router.calls - calls, intent=engine.intent(raw, plan[0])[0])
                    self.remember_command(raw, " \u2192 ".join(notes) or plan[1])
                    if self.router.calls - calls > 0 and len(plan[0]) == 1:                    # the AI was needed: next time this way of saying it is known at once
                        try:
                            import accent
                            accent.learn(raw, plan[0][0])
                        except Exception: pass
                    if self.brain:
                        try: self.brain.memory.task("command", engine.intent(raw, plan[0])[0], plan[1], "done")                    # Arvox's own note of what it did, never the user's words
                        except Exception: pass
                    self.note_speed(do=1, step=plan[0][0][0], audio=len(pcm) / 32000, mic=getattr(self, "mic_time", 0), listen=listen, clean=clean,
                                    wait=time.time() - t0, early=bool(job), **look.last); look.last.clear()
                    return
                except Problem as p:
                    if stopped() or (tasks.away() and p.kind == "bad" and str(p) == "Stopped"): return
                    if talk and p.kind not in ("show", "numbers", "pick", "ask", "unsure"): self.talk_back(raw, plan[1], order, f"it did not work: {p}")
                    if look.last: self.note_speed(do=1, step=plan[0][0][0], listen=listen, clean=clean, wait=time.time() - t0, **look.last); look.last.clear()
                    self.remember_command(raw, "shown" if p.kind in ("show", "numbers", "pick") else f"not done: {p}")
                    if p.kind == "show": self.events.put(("show", p.what)); return
                    if p.kind == "ask": self.events.put(("ask", str(p))); return
                    if p.kind == "pick": self.events.put(("pick", str(p))); return
                    if p.kind == "numbers": self.events.put(("numbers", str(p))); return
                    if self.spot.box != "box" or len(plan[0]) > 1 or plan[0][0][0] in ("tap", "find", "erase", "media", "work", "take", "set", "select", "click", "link", "yes", "no", "file", "picked", "key", "press", "result", "fact", "flow", "learn", "care", "ask", "show", "guide", "mark", "clear", "step"): raise                 # in a text box, the words are written instead
            if made and job.text: text, why, clean = job.text, job.why, job.clean
            else:
                text, why = cleanup(self.router, order, commands.words(raw), cfg["style"], cfg["words"]); clean = time.time() - t
            if stopped(): return
            self.via = NAMES.get(who, who)
            self.events.put(("text", (text, why, window, time.time() - t0)))
            self.note_speed(cursor=self.spot.box or "?", audio=len(pcm) / 32000, mic=getattr(self, "mic_time", 0), listen=listen, clean=clean,
                            wait=time.time() - t0, early=bool(job))
        except tasks.Cancelled: pass                                                     # stopped while it waited for the screen
        except Problem as p:
            if tok.cancelled: return                                                    # "sab roko" already said what happened
            self.events.put(("unsure" if p.kind == "unsure" else "problem", str(p)))
        except Exception: log_error(sys.exc_info()); self.events.put(("problem", "Something broke"))

    def note_speed(self, **numbers):
        """Keeps the timing of the last 30 dictations on this PC. Only numbers and which kind of step it was, never words."""
        path = os.path.join(FOLDER, "speed.json")
        try:
            try:
                with open(path, encoding="utf-8") as f: rows = json.load(f)
            except (OSError, ValueError): rows = []
            if not isinstance(rows, list): rows = []                         # 0.19 to 0.24 kept app speeds in this file too; they are in waits.json now
            with open(path, "w", encoding="utf-8") as f:
                json.dump(rows[-29:] + [{k: v if isinstance(v, (str, bool)) or v is None else round(v, 2) for k, v in numbers.items()}], f)
        except Exception: pass                                                # timing notes never stop a command

    def paste(self, text, why, window, took):
        self.last, self.said, self.took = text, text, took
        board = self.qt.clipboard()
        if front_window() != window:                       # user moved to another app
            board.setText(text); self.show("label", "Press Ctrl+V to paste", 3); return
        nowhere = self.spot.box == "none" or (not self.spot.box and screen.showing() != "")          # a web page is not a place to write, so no tick
        if self.live:
            if nowhere: self.show("label", "Nothing to do for that", 2); return                       # talk that is no order is not copied
            if self.live.wrote == window: text = " " + text
            self.live.wrote = window
        old, keep = board.mimeData(), QMimeData()
        if self.kept and board.text() == self.kept[0]: keep = self.kept[1]                           # the last text is still there, so what the user had copied is older
        elif old.hasText(): keep.setText(old.text())
        if not self.kept or keep is not self.kept[1]:
            if old.hasHtml(): keep.setHtml(old.html())
            if old.hasUrls(): keep.setUrls(old.urls())
            if old.hasImage(): keep.setImageData(old.imageData())
        self.kept = (text, keep); board.setText(text); commands.typed["text"] = "" if nowhere else text
        def after():
            if keep.formats() and not nowhere: QTimer.singleShot(700, lambda: self.give_back(text, keep))
        QTimer.singleShot(15, lambda: self.press_paste(after, time.time() + 3))
        if self.window and self.window.isActiveWindow(): self.window.s3.set(True)
        if why: self.show("label", "Not cleaned: " + why.lower(), 3)
        elif nowhere: self.show("label", "Copied. Press Ctrl+V to paste", 3)
        else: self.show("done", "", 1.9)

    def give_back(self, text, keep):
        """Puts back what the user had copied, unless something newer is there."""
        if self.kept and self.kept[0] != text: return                                                # another text followed, and it will do this
        self.kept, board = None, self.qt.clipboard()
        if board.text() == text: board.setMimeData(keep)

    def press_paste(self, after, limit):
        """Waits until Ctrl and Shift are let go, because Ctrl + Shift + V means something else in many apps."""
        if shortcut.modifiers_held() and time.time() < limit:
            QTimer.singleShot(10, lambda: self.press_paste(after, limit)); return
        with self.keys_out.pressed(keyboard.Key.ctrl): self.keys_out.press("v"); self.keys_out.release("v")
        after()

    # -- main loop
    def tick(self):
        try:
            while True:
                name, value = self.events.get_nowait()
                if name == "stop":
                    now_ = time.time(); twice = now_ - self.last_esc < .7; self.last_esc = now_
                    if twice and (self.tasks.busy() or self.job): self.stop_everything(); continue          # Esc twice: everything stops
                if name == "down": self.down()
                elif name == "wake": self.down(True, value)
                elif name == "numbers": self.badges.show_for(commands.waiting.get("things") or []); self.show("label", value, 15)
                elif name == "pick": self.show("label", value, 25); self.picker.show_for(commands.waiting.get("rows") or [])
                elif name == "ask": self.show("label", value, 12)
                elif name == "did":
                    if self.talk.isVisible() and not self.lesson: self.clear_stage()
                    self.said = value; self.show("done", "", 2.4)
                elif name == "up": self.up(value)
                elif name == "cancel" and self.job and self.state == "held" and self.hands: self.up(None, keep=False); self.heard_nothing()
                elif name == "cancel": self.stop_live(True) if self.live else self.up(None, keep=False)
                elif name == "show": self.display(value)
                elif name == "stop" and getattr(self, "circling", None): self.circling.cancel()           # Esc closes Circle to Ask, even without focus
                elif name == "stop" and self.typing.isVisible(): self.typing.finish()
                elif name == "stop" and self.job: self.end_job("Stopped"); self.state == "held" and self.up(None, keep=False)
                elif name == "stop" and getattr(self, "flowing", None): self.flowing["stop"] = True; self.show("label", "Stopping the workflow", 1.4)
                elif name == "stop" and self.live: self.stop_live(True)
                elif name == "stop" and self.state in ("idle", "label", "done", "error", "unsure") and (self.talk.isVisible() or self.stage.isVisible()): self.clear_stage(); self.show("idle")
                elif name == "stop" and self.state == "held" and self.hands: self.up(None, keep=False)
                elif name == "stop" and self.state == "work": self.halt = self.turn; self.turn_token[1].cancel("Esc"); self.show("label", "Stopped", 1.2)
                elif name == "heard": self.heard = value
                elif name == "quiet": self.show("idle"); self.heard_nothing()
                elif name == "text": self.paste(*value)
                elif name == "problem": self.show("error", value, 3); self.more_keys(value)
                elif name == "unsure": self.show("unsure", value, 5)                       # tried, but it could not be confirmed: never shown as done
                elif name in ("captured", "trying") and self.window and self.keys.capture:
                    (self.window.caught if name == "captured" else self.window.trying)(*value)
                elif name == "call": value()
                elif name == "circle": self.circle()
                elif name == "stopall": self.stop_everything()
                elif name == "later": self.later(value)
                elif name == "tasks": self.tray_due = True
        except queue.Empty: pass
        except Exception: log_error(sys.exc_info())
        if time.time() - self.banner.looked > .25: self.banner.looked = time.time(); self.banner_tick()
        if self.tray_due: self.tray_due = False; self.tray_tick()
        elif self.tray.isVisible() and time.time() - self.tray.looked > 1: self.tray.looked = time.time(); self.tray.settle()
        now = time.time(); self.showing = self.talk.isVisible() or self.stage.isVisible() or self.typing.isVisible()        # then Esc clears the screen
        if self.due and now > self.due and self.state not in ("held", "work", "live"): self.next_step(self.why)
        if self.badges.isVisible() and (now > commands.waiting.get("until", 0) or "things" not in commands.waiting): self.badges.hide()
        if self.picker.isVisible() and (now > commands.waiting.get("until", 0) or "rows" not in commands.waiting): self.picker.hide()
        if self.state == "held" and now - self.held_at > MAX_SECONDS: self.up(front_window())
        if self.until and now > self.until: self.show("idle")
        self.n += 1
        if self.n % 900 == 0:                                      # about twice a minute
            if now - self.looked > 120: self.look_for_update()
            elif self.new: self.offer()
        if getattr(self, "interview_mode", False):
            if self.pill.isVisible(): self.pill.hide()
        elif self.n % 90 == 0 and self.state == "idle": self.pill.setVisible(bool(self.job) or not fullscreen_app())
        elif self.state != "idle" and not self.pill.isVisible(): self.pill.show()
        settled = not self.pill.moving()
        if not settled or self.pill.last != self.pill.scene(): self.pill.step()
        if self.window: self.window.step()
        busy = not settled or (self.window and self.window.mic_test)
        pace = 8 if self.state == "work" else 16 if busy or self.state in ("held", "live") else 33
        if self.timer.interval() != pace: self.timer.setInterval(pace)


def ask_running(word):
    try:
        with socket.create_connection(("127.0.0.1", PORT), 1) as c: c.sendall(word)
        return True
    except OSError: return False


def main():
    args = sys.argv[1:]
    os.chdir(os.path.expanduser("~"))                          # programs opened from here must not sit in Arvox's folder
    if "--quit" in args: ask_running(b"quit"); return
    if "--forget" in args:                                     # used by the uninstaller, only if the user says yes
        for p in list(PROVIDERS) + [n for n in agents.NAMES if n not in PROVIDERS]:
            try: keyring.delete_password(APP, p)
            except Exception: pass
        return
    server = socket.socket()
    try: server.bind(("127.0.0.1", PORT)); server.listen()
    except OSError: server = None
    if WIN: ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AtharvGupta.Arvox")
    if not server and ask_running(b"open"): return
    qt = QApplication(sys.argv[:1])
    qt.setStyle("Fusion"); qt.setQuitOnLastWindowClosed(False); qt.setApplicationName(APP)
    try: apply_a11y(load_config())
    except Exception: pass
    load_fonts(); qt.setFont(font(14)); qt.setStyleSheet(make_sheet()); qt.setWindowIcon(app_icon())
    if not server:
        QMessageBox.information(None, APP, "An older Arvox is still open.\nRight click its pill, choose Quit, then open Arvox again.")
        return
    app = Arvox(qt, server, "--quiet" in args)
    app.qt.exec()


if __name__ == "__main__":
    try: main()
    except Exception: log_error(sys.exc_info()); raise
