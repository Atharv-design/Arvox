# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The Job Outreach window: paste a job link and watch Arvox read the post, look up the company, find who is hiring,
find and check their email, and write yours. Every page, search and check shows up as it happens."""
import math
import re
import random
import threading
import time
import urllib.parse
import webbrowser

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QTextCharFormat, QTextCursor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import (QDialog, QTextEdit, QFileDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

import outreach

SKY = "#EEF3FB"                     # the soft panel behind the live browser card
BLUE = "#2F6FDE"
PALE = "#DCE6F5"


def look(pages, k):
    """Arvox's own button and field styles (they live on the main window), plus the big coral button of this window."""
    base = pages.w.styleSheet() if getattr(pages, "w", None) is not None else ""
    return base + (f"QDialog {{ background: {k.CREAM}; }}"
                   f"QPushButton#primary {{ background: {k.CORAL}; color: white; border: none; border-radius: 18px; padding: 8px 22px; min-height: 20px; }}"
                   f"QPushButton#primary:hover {{ background: #AD4617; }} QPushButton#primary:disabled {{ background: #F0C7AE; }}")


class Bridge(QObject):
    """Events from the worker thread, delivered on the window's thread."""
    got = Signal(str, object)
    call = Signal(object)                     # a function to run on the window's thread (a timer started in a worker thread never fires)


def favicon(k, text, size=22):
    """A page's mark: the first letter of its site on a dark square (no logos are copied)."""
    host = urllib.parse.urlsplit(text if "//" in text else "https://" + text).netloc.replace("www.", "") or text
    lab = QLabel((host[:1] or "?").upper()); lab.setFixedSize(size, size); lab.setAlignment(Qt.AlignCenter)
    lab.setStyleSheet(f"background: #1E1E1E; color: white; border-radius: {size // 5}px; font-size: {size // 2 + 1}px; font-weight: 800;")
    return lab


def short_url(url, n=46):
    u = url.split("://", 1)[-1].rstrip("/")
    return u if len(u) <= n else u[:n - 1] + "\u2026"


# ------------------------------------------------------------------ small painted pieces
class Dot(QWidget):
    """A step's circle: waiting (grey ring), working (turning arc), done (filled check), failed (red)."""

    def __init__(self, k):
        super().__init__(); self.k, self.state, self.turn = k, "waiting", 0.0
        self.setFixedSize(26, 26)
        self.t = QTimer(self); self.t.setInterval(16); self.t.timeout.connect(self.spin)

    def set(self, state):
        self.state = state
        self.t.start() if state == "working" else self.t.stop()
        self.update()

    def spin(self): self.turn = (self.turn + 6) % 360; self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(3, 3, 20, 20)
        if self.state == "done":
            p.setPen(Qt.NoPen); p.setBrush(QColor(BLUE)); p.drawEllipse(r)
            pen = QPen(QColor("white"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin); p.setPen(pen)
            p.drawPolyline([QPointF(8.5, 13.2), QPointF(11.8, 16.4), QPointF(17.6, 9.8)])
        elif self.state == "failed":
            p.setPen(Qt.NoPen); p.setBrush(QColor(self.k.RED)); p.drawEllipse(r)
            p.setPen(QPen(QColor("white"), 2.4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(9.5, 9.5), QPointF(16.5, 16.5)); p.drawLine(QPointF(16.5, 9.5), QPointF(9.5, 16.5))
        elif self.state == "working":
            p.setPen(QPen(QColor(PALE), 2.2)); p.drawEllipse(r)
            p.setPen(QPen(QColor(BLUE), 2.4, Qt.SolidLine, Qt.RoundCap)); p.drawArc(r, int(-self.turn * 16), 100 * 16)
        else:
            p.setPen(QPen(QColor("#E4E1DC"), 1.6)); p.drawEllipse(r)


class Line(QWidget):
    """The thin line joining one step to the next; it fills with colour, top to bottom, when the step above is done."""

    def __init__(self, h=22):
        super().__init__(); self.setFixedSize(26, h); self.part = 0.0
        self.t = QTimer(self); self.t.setInterval(16); self.t.timeout.connect(self.grow)

    @property
    def on(self): return self.part > 0

    @on.setter
    def on(self, v):
        if v: self.t.start()
        else: self.t.stop(); self.part = 0.0; self.update()

    def grow(self):
        self.part = min(1.0, self.part + 0.06); self.update()
        if self.part >= 1: self.t.stop()

    def paintEvent(self, _):
        p = QPainter(self); h = self.height()
        p.setPen(QPen(QColor("#E9E6E1"), 1.6)); p.drawLine(13, 0, 13, h)
        if self.part: p.setPen(QPen(QColor(BLUE), 1.8)); p.drawLine(13, 0, 13, int(h * self.part))


class Shimmer(QWidget):
    """A grey loading line with light moving across it, while a page is being read."""

    def __init__(self, width_part):
        super().__init__(); self.part, self.x = width_part, 0.0
        self.setFixedHeight(10); self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.t = QTimer(self); self.t.setInterval(30); self.t.timeout.connect(self.move); self.t.start()

    def move(self): self.x = (self.x + 0.025) % 1.6; self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        w = self.width() * self.part
        g = QLinearGradient(0, 0, w, 0)
        for at, c in ((0, "#E3E9F2"), (max(0, self.x - .5) / 1.6, "#E3E9F2"), (min(1, self.x / 1.6), "#F4F7FB"), (1, "#E3E9F2")):
            g.setColorAt(max(0.0, min(1.0, at)), QColor(c))
        p.setPen(Qt.NoPen); p.setBrush(g); p.drawRoundedRect(QRectF(0, 0, w, 10), 5, 5)


def card(radius=18, color="#FFFFFF", border=None):
    f = QFrame(); f.setObjectName("oc")
    f.setStyleSheet(f"#oc {{ background: {color}; border-radius: {radius}px; {'border: 1px solid ' + border + ';' if border else ''} }}")
    return f


# ------------------------------------------------------------------ the cute, moving bits
MESSAGES = {
    "discover": ["Looking for teams hiring right now\u2026", "Skipping the 1,000-applicant posts\u2026", "Peeking at fresh startup boards\u2026",
                 "Asking the internet nicely\u2026", "Almost there, finding the good ones\u2026"],
    0: ["Reading the job post\u2026", "Noting what they really need\u2026", "Spotting the must-haves\u2026"],
    1: ["Finding their real website\u2026", "Making sure it is really theirs\u2026", "Finding out what they build\u2026", "Peeking at their careers page\u2026"],
    2: ["Looking for the person hiring\u2026", "Checking public profiles\u2026", "Matching names with the team\u2026"],
    3: ["Knocking on their mail server\u2026", "Checking the address quietly, nothing is sent\u2026", "Finding the right inbox\u2026"],
    "noaddr": ["No public inbox, but you can still reach them"],
    4: ["Writing in your voice\u2026", "Picking your best projects for this role\u2026", "Making it short and friendly\u2026"],
}


class Buddy(QWidget):
    """Arvox's logo dancing: its five bars move like a wave in a soft glowing circle, three dots hop below,
    and a friendly line under it changes every few seconds."""

    def __init__(self, k, key="discover", size=120, text=True):
        super().__init__(); self.k, self.size, self.t0, self.key = k, size, time.time(), key
        self.lines, self.at = MESSAGES.get(key, MESSAGES["discover"]), 0
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(6)
        self.art = QWidget(); self.art.setFixedSize(size + 40, size + 26); self.art.paintEvent = self.paint_art
        lay.addWidget(self.art, 0, Qt.AlignHCenter)
        self.say = QLabel(self.lines[0] if text else ""); self.say.setAlignment(Qt.AlignCenter)
        self.say.setStyleSheet(f"color: {k.SOFT}; font-size: 13px; font-weight: 600;"); self.say.setVisible(text)
        self.fx = QGraphicsOpacityEffect(self.say); self.say.setGraphicsEffect(self.fx)
        lay.addWidget(self.say)
        self.tick = QTimer(self); self.tick.setInterval(33); self.tick.timeout.connect(self.art.update); self.tick.start()
        self.swap = QTimer(self); self.swap.setInterval(2600); self.swap.timeout.connect(self.next_line); self.swap.start()

    def set_key(self, key):
        if key == self.key: return
        self.key, self.lines, self.at = key, MESSAGES.get(key, MESSAGES["discover"]), 0
        self.say.setText(self.lines[0])

    def next_line(self):
        self.at = (self.at + 1) % len(self.lines)
        a = QPropertyAnimation(self.fx, b"opacity", self); a.setDuration(260); a.setStartValue(0.0); a.setEndValue(1.0)
        self.say.setText(self.lines[self.at]); a.start(); self._a = a

    def paint_art(self, _):
        p = QPainter(self.art); p.setRenderHint(QPainter.Antialiasing)
        t = time.time() - self.t0; s = self.size
        cx, cy = self.art.width() / 2, s / 2 + 4
        glow = 1 + 0.06 * math.sin(t * 2.4)                                       # the circle breathes
        g = QRadialGradient(QPointF(cx, cy), s / 2 * glow)
        g.setColorAt(0, QColor(self.k.TINT)); g.setColorAt(0.75, QColor("#FBE3D2")); g.setColorAt(1, QColor(252, 245, 236, 0))
        p.setPen(Qt.NoPen); p.setBrush(g); p.drawEllipse(QPointF(cx, cy), s / 2 * glow, s / 2 * glow)
        wave = [0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 5.2 - i * 0.75)) for i in range(5)]
        self.k.draw_logo(p, cx, cy, s * 0.42, self.k.LOGO, wave)
        for i in range(3):                                                         # three little dots hopping in turn
            hop = max(0.0, math.sin(t * 6 - i * 0.9)) * 6
            p.setBrush(QColor(self.k.LOGO if i == 1 else "#EFA679")); p.drawEllipse(QPointF(cx - 14 + i * 14, s + 14 - hop), 3.6, 3.6)


class Writing(QWidget):
    """A little letter being written: the page slides up out of the envelope and a pencil draws the lines."""

    def __init__(self, k):
        super().__init__(); self.k, self.t0 = k, time.time(); self.setFixedSize(220, 170)
        self.tick = QTimer(self); self.tick.setInterval(33); self.tick.timeout.connect(self.update); self.tick.start()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        t = time.time() - self.t0; w = self.width()
        lift = 8 * math.sin(min(t, 1.2) / 1.2 * math.pi / 2)
        page = QRectF(w / 2 - 62, 18 - lift, 124, 96)
        p.setPen(QPen(QColor("#E7DCCD"), 1.2)); p.setBrush(QColor("white")); p.drawRoundedRect(page, 8, 8)
        cycle = (t % 4.0) / 4.0                                                     # four lines drawn, then again
        tip = None
        for i, part in enumerate((0.92, 0.78, 0.86, 0.55)):
            done = max(0.0, min(1.0, cycle * 4 - i))
            if done <= 0: break
            y = page.top() + 22 + i * 16; x0 = page.left() + 14; x1 = x0 + (page.width() - 28) * part * done
            p.setPen(QPen(QColor("#F2B48D"), 3, Qt.SolidLine, Qt.RoundCap)); p.drawLine(QPointF(x0, y), QPointF(x1, y))
            if done < 1: tip = QPointF(x1, y)
        if tip is None: tip = QPointF(page.left() + 20, page.top() + 22)
        env = QRectF(w / 2 - 78, 92, 156, 66)                                       # the envelope in front
        p.setPen(Qt.NoPen); p.setBrush(QColor(self.k.LOGO)); p.drawRoundedRect(env, 10, 10)
        p.setBrush(QColor("#E98B58"))
        p.drawPolygon([QPointF(env.left(), env.top() + 4), QPointF(env.center().x(), env.top() + 38), QPointF(env.right(), env.top() + 4),
                       QPointF(env.right(), env.top() + 10), QPointF(env.center().x(), env.top() + 44), QPointF(env.left(), env.top() + 10)])
        p.save(); p.translate(tip + QPointF(0, 2 * math.sin(t * 18))); p.rotate(-35)   # the pencil, wiggling as it writes
        p.setBrush(QColor("#F6C350")); p.drawRoundedRect(QRectF(2, -4, 34, 8), 2, 2)
        p.setBrush(QColor("#F7D9B5")); p.drawPolygon([QPointF(2, -4), QPointF(-8, 0), QPointF(2, 4)])
        p.setBrush(QColor(self.k.INK)); p.drawPolygon([QPointF(-5, -1.3), QPointF(-8, 0), QPointF(-5, 1.3)])
        p.setBrush(QColor("#F29BA0")); p.drawRoundedRect(QRectF(34, -4, 6, 8), 2, 2)
        p.restore()


class Confetti(QWidget):
    """A small burst of paper bits over the panel when the email is ready; it clears itself."""

    COLOURS = ["#E16A32", "#F6C350", "#2F6FDE", "#2E7D5B", "#F29BA0", "#EFA679"]

    def __init__(self, over):
        super().__init__(over); self.setAttribute(Qt.WA_TransparentForMouseEvents); self.setGeometry(over.rect())
        rnd = random.Random(7); w = over.width()
        self.bits = [(rnd.uniform(w * .2, w * .8), rnd.uniform(-6, 6), rnd.uniform(-9, -4), rnd.choice(self.COLOURS), rnd.uniform(0, 360)) for _ in range(46)]
        self.t0 = time.time(); self.show(); self.raise_()
        self.tick = QTimer(self); self.tick.setInterval(16); self.tick.timeout.connect(self.step); self.tick.start()

    def step(self):
        if time.time() - self.t0 > 1.6: self.tick.stop(); self.hide(); self.deleteLater(); return
        self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        t = (time.time() - self.t0) * 60
        fade = max(0.0, 1 - (time.time() - self.t0) / 1.6)
        for x, vx, vy, c, r in self.bits:
            px, py = x + vx * t * .4, 90 + vy * t * .5 + 0.09 * t * t * .5
            col = QColor(c); col.setAlphaF(fade); p.setPen(Qt.NoPen); p.setBrush(col)
            p.save(); p.translate(px, py); p.rotate(r + t * 6); p.drawRoundedRect(QRectF(-4, -2, 8, 4), 1, 1); p.restore()


def appear(w, delay=0, ms=280):
    """Fades a new widget in (and lets it rise a little), so lists fill smoothly instead of popping."""
    fx = QGraphicsOpacityEffect(w); fx.setOpacity(0.0); w.setGraphicsEffect(fx)
    a = QPropertyAnimation(fx, b"opacity", w); a.setDuration(ms); a.setStartValue(0.0); a.setEndValue(1.0); a.setEasingCurve(QEasingCurve.OutCubic)
    a.finished.connect(lambda: w.setGraphicsEffect(None))                        # no lasting effect: keeps text sharp
    w._appear = a
    QTimer.singleShot(delay, a.start)


# ------------------------------------------------------------------ the detective: Arvox's five bars as a little face
class Mascot(QWidget):
    """A round little detective made of Arvox's logo: two eyes that blink and look around, the five bars as its mouth
    (they move while it talks), and a magnifying glass while it searches. mood: search, think, happy, oops."""
    def __init__(self, k, size=64):
        super().__init__(); self.k, self.s, self.mood, self.talk_until, self.t0 = k, size, "search", 0.0, time.time()
        self.setFixedSize(size + 22, size + 8); self.blink_at = time.time() + 2
        self.timer = QTimer(self); self.timer.timeout.connect(self.update); self.timer.start(33)

    def set(self, mood, talk=1.6): self.mood, self.talk_until = mood, time.time() + talk

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); t = time.time() - self.t0; s = self.s
        bob = math.sin(t * 2.4) * 2 if self.mood in ("search", "think") else (abs(math.sin(t * 6)) * -4 if self.mood == "happy" and time.time() < self.talk_until else 0)
        cx, cy, r = s / 2 + 4, s / 2 + 4 + bob, s / 2 - 2
        p.setPen(Qt.NoPen); p.setBrush(QColor(60, 35, 15, 30)); p.drawEllipse(QPointF(cx, s + 2), r * .7, 3)
        g = QRadialGradient(QPointF(cx - r * .3, cy - r * .4), r * 1.4); g.setColorAt(0, QColor("#FFF3E8")); g.setColorAt(1, QColor(self.k.TINT))
        p.setBrush(g); p.setPen(QPen(QColor(self.k.LOGO), 2)); p.drawEllipse(QPointF(cx, cy), r, r)
        blink = time.time() >= self.blink_at
        if time.time() > self.blink_at + .14: self.blink_at = time.time() + random.uniform(2.2, 4.5)
        look = math.sin(t * .9) * r * .12 if self.mood == "search" else 0
        ink = QColor(self.k.INK)
        for side in (-1, 1):
            ex, ey = cx + side * r * .34, cy - r * .18
            if self.mood == "happy":
                p.setPen(QPen(ink, 2.4, Qt.SolidLine, Qt.RoundCap)); p.setBrush(Qt.NoBrush)
                p.drawArc(QRectF(ex - r * .14, ey - r * .08, r * .28, r * .24), 20 * 16, 140 * 16)
            elif blink or self.mood == "oops":
                p.setPen(QPen(ink, 2.4, Qt.SolidLine, Qt.RoundCap)); p.drawLine(QPointF(ex - r * .11, ey), QPointF(ex + r * .11, ey))
            else:
                p.setPen(Qt.NoPen); p.setBrush(QColor("white")); p.drawEllipse(QPointF(ex, ey), r * .15, r * .17)
                p.setBrush(ink); p.drawEllipse(QPointF(ex + look, ey + (r * .03 if self.mood == "think" else 0)), r * .075, r * .085)
                p.setBrush(QColor("white")); p.drawEllipse(QPointF(ex + look + r * .03, ey - r * .04), r * .025, r * .025)
        talking = time.time() < self.talk_until
        wave = [.35 + .65 * (.5 + .5 * math.sin(t * 11 + i * 1.1)) for i in range(5)] if talking else \
               ([.55, .8, 1, .8, .55] if self.mood == "happy" else [.3, .3, .3, .3, .3] if self.mood == "oops" else [.45, .6, .7, .6, .45])
        p.setPen(QPen(QColor(self.k.LOGO), max(2.0, r * .09), Qt.SolidLine, Qt.RoundCap))
        for i, w in enumerate(wave):
            x = cx + (i - 2) * r * .16; half = r * .14 * w
            p.drawLine(QPointF(x, cy + r * .38 - half), QPointF(x, cy + r * .38 + half))
        if self.mood == "happy":                                         # rosy cheeks
            p.setPen(Qt.NoPen); p.setBrush(QColor(240, 128, 100, 70))
            for side in (-1, 1): p.drawEllipse(QPointF(cx + side * r * .58, cy + r * .12), r * .12, r * .07)
        if self.mood == "search":                                        # the magnifying glass, bobbing at its side
            gx, gy = cx + r * .85, cy + r * .35 + math.sin(t * 3) * 3
            p.setPen(QPen(QColor("#8A6A4A"), 3.2, Qt.SolidLine, Qt.RoundCap)); p.drawLine(QPointF(gx + 5, gy + 5), QPointF(gx + 12, gy + 12))
            p.setPen(QPen(QColor(self.k.INK), 2.2)); p.setBrush(QColor(200, 230, 255, 120)); p.drawEllipse(QPointF(gx, gy), 7.5, 7.5)
        if self.mood == "think":                                         # little thought dots
            for i in range(3):
                a = (t * 2 + i * .6) % 3
                p.setPen(Qt.NoPen); p.setBrush(QColor(self.k.SOFT)); p.drawEllipse(QPointF(cx + r * .9 + i * 5, cy - r * .8 - i * 4), 1.6 + i * .6 * (a > i), 1.6 + i * .6 * (a > i))
        p.end()


class MascotBar(QFrame):
    """The detective and what it is saying, in a speech bubble that types itself. Only real events make it speak."""
    def __init__(self, k):
        super().__init__(); self.k = k
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(6)
        self.face = Mascot(k, 56); lay.addWidget(self.face, 0, Qt.AlignVCenter)
        self.bubble = QLabel(""); self.bubble.setWordWrap(True); self.bubble.setMinimumHeight(38)
        self.bubble.setStyleSheet(f"background: white; border: 1.5px solid {k.LINE}; border-radius: 16px; padding: 8px 14px; color: {k.INK}; font-size: 14px; font-weight: 600;")
        lay.addWidget(self.bubble, 1)
        self.full, self.n = "", 0
        self.typer = QTimer(self); self.typer.timeout.connect(self.more)

    def say(self, text, mood="search"):
        """Good news (happy) and problems (oops) stay at least 1.6 s; a plain "working on it" line waits until then."""
        if text == self.full: return
        left = getattr(self, "keep_until", 0) - time.time()
        if left > 0 and mood not in ("happy", "oops"):
            self.pending = (text, mood)
            if not getattr(self, "waiting", False):
                self.waiting = True
                QTimer.singleShot(int(left * 1000) + 30, self.flush)
            return
        self.pending = None
        self.full, self.n = text, 0; self.face.set(mood, min(3.0, .5 + len(text) / 30)); self.typer.start(18)
        if mood in ("happy", "oops"): self.keep_until = time.time() + 1.6

    def flush(self):
        self.waiting = False
        if getattr(self, "pending", None):
            text, mood = self.pending; self.pending = None; self.keep_until = 0; self.say(text, mood)

    def more(self):
        self.n = min(len(self.full), self.n + 2); self.bubble.setText(self.full[:self.n])
        if self.n >= len(self.full): self.typer.stop()


class ScanBeam(QWidget):
    """A soft light that sweeps down over the job post while Arvox reads it."""
    def __init__(self, over, k):
        super().__init__(over); self.k, self.part = k, -1.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents); self.setGeometry(over.rect()); self.raise_()
        self.timer = QTimer(self); self.timer.timeout.connect(self.step)

    def sweep(self, times=1):
        self.left, self.part = times, 0.0; self.setGeometry(self.parentWidget().rect()); self.show(); self.raise_(); self.timer.start(16)

    def step(self):
        self.part += 16 / 1400
        if self.part >= 1:
            self.left -= 1
            if self.left <= 0: self.timer.stop(); self.part = -1; self.hide(); return
            self.part = 0.0
        self.update()

    def paintEvent(self, _):
        if self.part < 0: return
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        e = .5 - .5 * math.cos(math.pi * self.part)                       # in-out: slow at the ends
        y = 54 + (self.height() - 70) * e
        g = QLinearGradient(0, y - 46, 0, y + 6)
        g.setColorAt(0, QColor(255, 200, 120, 0)); g.setColorAt(.8, QColor(255, 190, 110, 70)); g.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(10, y - 46, self.width() - 20, 52), g)
        p.setPen(QPen(QColor(self.k.LOGO), 2)); p.drawLine(QPointF(18, y), QPointF(self.width() - 18, y))
        p.setPen(Qt.NoPen); p.setBrush(QColor(self.k.LOGO))
        for x in (18, self.width() - 18): p.drawEllipse(QPointF(x, y), 3.5, 3.5)
        p.end()


NOTE_COLOURS = ["#FFF2A8", "#FFD6E0", "#D7F5DD", "#D8E8FF", "#FFE2C2", "#E9DDFF", "#D2F2F2", "#FFF2A8", "#FFD6E0", "#D7F5DD"]


class DetectiveBoard(QFrame):
    """Where Arvox looked for the company's website: a sticky note per place, tied with red string to the middle.
    Notes that led nowhere get a hand-drawn cross; the one that found it gets a green pin and the website is circled."""
    def __init__(self, k, company):
        super().__init__(); self.k, self.company, self.notes, self.found, self.t0 = k, company, [], "", time.time()
        self.setMinimumHeight(300); self.found_at = 0.0
        self.timer = QTimer(self); self.timer.timeout.connect(self.update); self.timer.start(33)

    def clue(self, ev):
        n = next((x for x in self.notes if x["source"] == ev["source"]), None)
        if n is None:
            n = {"source": ev["source"], "at": time.time(), "tilt": random.uniform(-6, 6), "colour": NOTE_COLOURS[len(self.notes) % len(NOTE_COLOURS)]}
            self.notes.append(n)
        n.update(state=ev["state"], detail=ev.get("detail", ""), changed=time.time())
        if ev["state"] == "found": self.found, self.found_at = ev.get("detail", ""), time.time()

    def spot(self, i, w, h):
        """Places around the middle, like notes pinned around a photo."""
        slots = [(.14, .2), (.86, .2), (.13, .78), (.87, .78), (.5, .1), (.32, .9), (.68, .9), (.06, .5), (.94, .5), (.5, .93)]
        x, y = slots[i % len(slots)]
        return QPointF(x * w, y * h)

    def jitter_line(self, p, a, b, seed, wobble=1.6):
        rnd = random.Random(seed); path = QPainterPath(a); steps = 6
        for i in range(1, steps + 1):
            t = i / steps; pt = a + (b - a) * t
            path.lineTo(pt + QPointF(rnd.uniform(-wobble, wobble), rnd.uniform(-wobble, wobble)))
        p.drawPath(path)

    def paintEvent(self, _):
        k = self.k; p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); w, h = self.width(), self.height(); now = time.time()
        board = QRectF(1, 1, w - 2, h - 2)
        p.setPen(QPen(QColor("#E6D2B5"), 2)); p.setBrush(QColor("#FBF1E1")); p.drawRoundedRect(board, 18, 18)
        p.setPen(QPen(QColor(222, 200, 170, 80), 1))                      # faint cork speckles
        rnd = random.Random(7)
        for _ in range(70): p.drawPoint(QPointF(rnd.uniform(10, w - 10), rnd.uniform(10, h - 10)))
        f = QFont("Segoe UI"); f.setPixelSize(13); f.setWeight(QFont.DemiBold); p.setFont(f)
        p.setPen(QColor(k.SOFT)); p.drawText(QRectF(18, 10, w - 36, 22), Qt.AlignLeft | Qt.AlignVCenter, f"Case file: where is {self.company}'s website?")
        mid = QPointF(w / 2, h / 2 + 6)
        for i, n in enumerate(self.notes):                                 # red string from each note to the middle, drawn as it appears
            at = self.spot(i, w, h); grow = min(1.0, (now - n["at"]) / .6)
            end = at + (mid - at) * grow
            pen = QPen(QColor(200, 50, 50, 200 if n["state"] in ("checking", "found", "lead") else 90), 1.6, Qt.DashLine); pen.setDashOffset(-(now - n["at"]) * 14)
            p.setPen(pen); p.drawLine(at, end)
        pw, ph = 150, 120                                                  # the photo in the middle
        photo = QRectF(mid.x() - pw / 2, mid.y() - ph / 2, pw, ph)
        p.save(); p.translate(mid); p.rotate(-2); p.translate(-mid)
        p.setPen(Qt.NoPen); p.setBrush(QColor(0, 0, 0, 30)); p.drawRect(photo.translated(3, 4))
        p.setBrush(QColor("white")); p.drawRect(photo)
        inner = photo.adjusted(10, 10, -10, -30)
        p.setBrush(QColor("#EEF3FB" if not self.found else "#E3F4EA")); p.drawRect(inner)
        f2 = QFont("Segoe UI"); f2.setPixelSize(30 if not self.found else 15); f2.setWeight(QFont.Bold); p.setFont(f2)
        p.setPen(QColor(k.SOFT if not self.found else k.GOOD))
        p.drawText(inner, Qt.AlignCenter, "?" if not self.found else self.found)
        f3 = QFont("Segoe UI"); f3.setPixelSize(12); f3.setWeight(QFont.DemiBold); p.setFont(f3); p.setPen(QColor(k.INK))
        p.drawText(QRectF(photo.left(), photo.bottom() - 28, pw, 24), Qt.AlignCenter, "Their website" if not self.found else "Found it!")
        p.restore()
        if self.found:                                                     # a marker circle drawn around the photo
            grow = min(1.0, (now - self.found_at) / .7)
            path = QPainterPath(); rnd = random.Random(3); steps = 48
            for i in range(int(steps * grow) + 1):
                a = -math.pi / 2 + 2.1 * math.pi * i / steps
                rx, ry = pw * .72 + rnd.uniform(-3, 3), ph * .72 + rnd.uniform(-3, 3)
                pt = QPointF(mid.x() + rx * math.cos(a), mid.y() + ry * math.sin(a))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            p.setPen(QPen(QColor(k.GOOD), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(Qt.NoBrush); p.drawPath(path)
        for i, n in enumerate(self.notes):                                 # the sticky notes
            at = self.spot(i, w, h); pop = min(1.0, (now - n["at"]) / .35); sc = .6 + .4 * (1 - (1 - pop) ** 3)
            p.save(); p.translate(at); p.rotate(n["tilt"]); p.scale(sc, sc)
            r = QRectF(-62, -30, 124, 60)
            p.setPen(Qt.NoPen); p.setBrush(QColor(0, 0, 0, 28)); p.drawRect(r.translated(2, 3))
            faded = n["state"] in ("none", "rejected")
            col = QColor(n["colour"]); col.setAlpha(150 if faded else 255); p.setBrush(col); p.drawRect(r)
            pin = {"found": k.GOOD, "none": "#B9B4AC", "rejected": k.RED, "lead": k.AMBER}.get(n["state"], k.LOGO)
            pulse = 1 + .25 * math.sin(now * 8) if n["state"] == "checking" else 1
            p.setBrush(QColor(pin)); p.drawEllipse(QPointF(0, -28), 5 * pulse, 5 * pulse)
            f4 = QFont("Segoe UI"); f4.setPixelSize(12); f4.setWeight(QFont.Bold); p.setFont(f4); p.setPen(QColor(k.INK if not faded else k.SOFT))
            p.drawText(QRectF(-58, -22, 116, 18), Qt.AlignCenter, n["source"])
            f5 = QFont("Segoe UI"); f5.setPixelSize(11); p.setFont(f5); p.setPen(QColor(k.SOFT))
            note = {"checking": "looking…", "found": n["detail"], "none": n["detail"] or "nothing here", "rejected": n["detail"] or "not theirs",
                    "lead": n["detail"]}.get(n["state"], n["detail"])
            fm = p.fontMetrics(); note = fm.elidedText(note, Qt.ElideRight, 112)
            p.drawText(QRectF(-58, -2, 116, 26), Qt.AlignCenter, note)
            if faded:                                                      # a quick hand-drawn cross
                grow = min(1.0, (now - n["changed"]) / .4)
                p.setPen(QPen(QColor(k.RED), 2.4, Qt.SolidLine, Qt.RoundCap)); p.setOpacity(.75)
                self.jitter_line(p, QPointF(-40, -18), QPointF(-40 + 80 * grow, -18 + 36 * grow), i)
                if grow >= 1: self.jitter_line(p, QPointF(40, -18), QPointF(-40, 18), i + 50)
                p.setOpacity(1)
            if n["state"] == "found":
                p.setPen(QPen(QColor(k.GOOD), 2.6, Qt.SolidLine, Qt.RoundCap)); p.setBrush(Qt.NoBrush)
                path = QPainterPath(QPointF(40, 14)); path.lineTo(QPointF(46, 21)); path.lineTo(QPointF(58, 6)); p.drawPath(path)
            p.restore()
        p.end()


class Doodle(QWidget):
    """A marker circle and a little arrow, drawn by hand around a widget (on top of it, never in the way of clicks)."""
    def __init__(self, target, colour, width=0):
        super().__init__(target.parentWidget()); self.target, self.colour, self.t0 = target, colour, time.time()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        g = target.geometry().adjusted(-14, -12, 14, 12)
        if width: g.setLeft(g.center().x() - width // 2); g.setWidth(width)            # around the words only, not the whole box
        self.setGeometry(g); self.raise_(); self.show()
        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(16)

    def tick(self):
        self.update()
        if time.time() - self.t0 > 1.2: self.timer.stop()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); grow = min(1.0, (time.time() - self.t0) / .7)
        w, h = self.width(), self.height(); rnd = random.Random(11); steps = 60; path = QPainterPath()
        for i in range(int(steps * grow) + 1):
            a = math.pi + 2.08 * math.pi * i / steps
            pt = QPointF(w / 2 + (w / 2 - 6 + rnd.uniform(-2, 2)) * math.cos(a), h / 2 + (h / 2 - 6 + rnd.uniform(-2, 2)) * math.sin(a))
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        col = QColor(self.colour); col.setAlpha(230)
        p.setPen(QPen(col, 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(Qt.NoBrush); p.drawPath(path)
        p.end()


class Envelope(QWidget):
    """An envelope that opens when the address is found: the flap lifts and a little letter peeks out with the @."""
    def __init__(self, k):
        super().__init__(); self.k, self.open_at, self.t0 = k, 0.0, time.time()
        self.setFixedSize(120, 92)
        self.timer = QTimer(self); self.timer.timeout.connect(self.update); self.timer.start(33)

    def open(self):
        if not self.open_at: self.open_at = time.time()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); k = self.k; now = time.time()
        bob = math.sin((now - self.t0) * 2.5) * 2 if not self.open_at else 0
        x, y, w, h = 12, 30 + bob, 96, 58
        o = min(1.0, (now - self.open_at) / .5) if self.open_at else 0.0
        o = 1 - (1 - o) ** 3
        tip = y + h * .55 - (h * .55 + 22) * o                              # the flap: down when closed, up when open
        if o > 0:                                                          # open: the flap goes behind, the letter rises in front of it
            p.setPen(QPen(QColor("#D9C3A3"), 1.2)); p.setBrush(QColor("#F2DBB8")); p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + w, y), QPointF(x + w / 2, tip)]))
            rise = 26 * o
            p.setPen(QPen(QColor(k.LINE), 1)); p.setBrush(QColor("white")); p.drawRoundedRect(QRectF(x + 10, y + 8 - rise, w - 20, 40), 4, 4)
            f = QFont("Segoe UI"); f.setPixelSize(20); f.setWeight(QFont.Bold); p.setFont(f); p.setPen(QColor(k.LOGO))
            p.drawText(QRectF(x + 10, y + 6 - rise, w - 20, 26), Qt.AlignCenter, "@")
        p.setPen(QPen(QColor("#D9C3A3"), 1.4)); p.setBrush(QColor("#F7E7CF")); p.drawRoundedRect(QRectF(x, y, w, h), 6, 6)
        p.setPen(QPen(QColor("#D9C3A3"), 1.2))
        p.drawLine(QPointF(x + 2, y + h - 2), QPointF(x + w / 2, y + h * .45)); p.drawLine(QPointF(x + w - 2, y + h - 2), QPointF(x + w / 2, y + h * .45))
        if not o:                                                          # closed: the flap on top, with a little seal
            p.setBrush(QColor("#F2DBB8")); p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + w, y), QPointF(x + w / 2, tip)]))
            p.setPen(Qt.NoPen); p.setBrush(QColor(k.LOGO)); p.drawEllipse(QPointF(x + w / 2, y + h * .5), 7, 7)
        p.end()


def badge(k, status):
    """The honest colour for an address: green when published or confirmed, amber when not confirmed or guessed, red when it bounced."""
    words = {"published": ("Published", k.GOOD, "#E3F4EA"), "confirmed": ("Confirmed", k.GOOD, "#E3F4EA"),
             "listed": ("Listed, not checked", k.AMBER, "#FFF2DA"),
             "unconfirmed": ("Not confirmed", k.AMBER, "#FFF2DA"), "guess": ("Best guess", k.AMBER, "#FFF2DA"),
             "bounced": ("Bounced", k.RED, "#FBE4E1")}.get(status, ("Address needed", k.AMBER, "#FFF2DA"))
    return pill(words[0], words[1], words[2])


def initials(text):
    words = [w for w in re.split(r"[\s&/]+", text or "") if w[:1].isalnum()]
    return "".join(w[0] for w in words[:2]).upper() or "?"


def avatar(k, text, size=40, colour=None):
    a = QLabel(initials(text)); a.setFixedSize(size, size); a.setAlignment(Qt.AlignCenter)
    a.setStyleSheet(f"background: {colour or k.TINT}; color: {k.CORAL}; border-radius: {size // 2}px; font-weight: 800; font-size: {size // 3 + 1}px;")
    return a


def pill(text, colour, back):
    p = QLabel(text); p.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    p.setStyleSheet(f"background: {back}; color: {colour}; border-radius: 10px; padding: 3px 10px; font-size: 12px; font-weight: 700;")
    return p


# ------------------------------------------------------------------ the window
class OutreachWindow(QDialog):
    def __init__(self, pages, url=""):
        super().__init__(None)
        self.pages, self.k, self.run, self.draft_at = pages, pages.k, None, None
        self.bridge = Bridge(); self.bridge.got.connect(self.on_event); self.bridge.call.connect(lambda f: f())
        self.setWindowTitle("Arvox \u00b7 Job Outreach"); self.resize(1180, 760); self.setMinimumSize(980, 640)
        k = self.k
        self.setStyleSheet(look(pages, k))
        outer = QVBoxLayout(self); outer.setContentsMargins(22, 16, 22, 18); outer.setSpacing(14)

        # top: the link box
        top = QHBoxLayout(); top.setSpacing(10)
        mark = QLabel(); mark.setFixedSize(30, 30); mark.paintEvent = lambda e, m=mark: self.logo(m); top.addWidget(mark)
        top.addWidget(k.label("Job Outreach", 18, 800))
        top.addSpacing(10)
        self.link = QLineEdit(url); self.link.setPlaceholderText("Paste a job link (LinkedIn, Greenhouse, Lever, a company page), or the job's text")
        self.link.setMinimumHeight(40); self.link.setAccessibleName("Job link")
        self.link.setStyleSheet(f"QLineEdit {{ background: white; border: 1px solid {k.LINE}; border-radius: 20px; padding: 0 16px; font-size: 14px; color: {k.INK}; }}"
                                f"QLineEdit:focus {{ border: 1.5px solid {k.CORAL}; }}")
        self.link.returnPressed.connect(self.start)
        top.addWidget(self.link, 1)
        self.go = k.button("Find and write", "primary", self.start); self.go.setMinimumHeight(40); top.addWidget(self.go)
        top.addWidget(k.button("Discover", "link", self.open_discover))
        top.addWidget(k.button("Your profile", "link", self.edit_profile))
        top.addWidget(k.button("History", "link", self.show_history))
        outer.addLayout(top)

        self.status = k.label("Nothing is sent without you: the email opens in your own Gmail, and you press Send.", 12, 400, k.SOFT, True)
        outer.addWidget(self.status)

        # body: the steps on the left, the live view on the right
        body = card(26); outer.addWidget(body, 1)
        row = QHBoxLayout(body); row.setContentsMargins(26, 24, 18, 18); row.setSpacing(22)
        left = QVBoxLayout(); left.setSpacing(0)
        self.brand = k.label("Arvox \u00b7 Job Outreach", 13, 700, k.CORAL); left.addWidget(self.brand)
        left.addSpacing(8)
        self.title = QLabel("Paste a job link to begin"); self.title.setWordWrap(True)
        self.title.setStyleSheet(f"font-family: Georgia, 'Times New Roman', serif; font-size: 30px; color: {k.INK};")
        left.addWidget(self.title); left.addSpacing(18)
        self.dots, self.labels, self.details, self.lines = [], [], [], []
        for i, name in enumerate(outreach.STEPS):
            r = QHBoxLayout(); r.setSpacing(12)
            dot = Dot(k); r.addWidget(dot, 0, Qt.AlignTop)
            col = QVBoxLayout(); col.setSpacing(4)
            lab = k.label(name, 15, 700, "#B9B4AC"); col.addWidget(lab)
            det = QLabel(""); det.setWordWrap(False); det.hide(); det.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            det.setStyleSheet(f"background: {PALE}; color: #1F2A44; border-radius: 6px; padding: 3px 8px; font-size: 12px;")
            col.addWidget(det, 0, Qt.AlignLeft)
            r.addLayout(col, 1); left.addLayout(r)
            self.dots.append(dot); self.labels.append(lab); self.details.append(det)
            if i < len(outreach.STEPS) - 1:
                ln = Line(); left.addWidget(ln); self.lines.append(ln)
        left.addSpacing(14)
        self.people_box = QVBoxLayout(); self.people_box.setSpacing(6); left.addLayout(self.people_box)
        left.addStretch()
        lw = QWidget(); lw.setLayout(left); lw.setFixedWidth(380); row.addWidget(lw)

        self.right = card(22, SKY); row.addWidget(self.right, 1)
        self.rlay = QVBoxLayout(self.right); self.rlay.setContentsMargins(26, 22, 26, 22); self.rlay.setSpacing(10)
        self.welcome()
        self.timer = QTimer(self); self.timer.setInterval(12); self.timer.timeout.connect(self.type_more)
        if url: QTimer.singleShot(200, self.start)

    def logo(self, m):
        p = QPainter(m); p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen); p.setBrush(QColor(self.k.LOGO)); p.drawRoundedRect(QRectF(0, 0, 30, 30), 8, 8)
        self.k.draw_logo(p, 15, 15, 17, "white")

    # ------------------------------------------------------------ the right side
    def clear_right(self):
        self.stage_w = self.addr_text = None; self.who_cards = []
        t = getattr(self, "_typer", None)
        if t is not None: t.stop()
        while self.rlay.count():
            it = self.rlay.takeAt(0)
            w = it.widget()
            if w: w.hide(); w.setParent(None); w.deleteLater()
            elif it.layout():
                lay = it.layout()
                while lay.count():
                    x = lay.takeAt(0).widget()
                    if x: x.hide(); x.setParent(None); x.deleteLater()

    def welcome(self):
        k = self.k; self.clear_right()
        self.rlay.addStretch()
        for line, px, w, c in (("From a job link to an email", 26, 800, k.INK),
                               ("Arvox reads the post, looks up the company, finds who is hiring and their work email, and writes to them from your resume.", 14, 400, k.SOFT)):
            lab = k.label(line, px, w, c, True); lab.setAlignment(Qt.AlignCenter); self.rlay.addWidget(lab)
        self.rlay.addWidget(Buddy(k, "discover", 110, text=False), 0, Qt.AlignHCenter)
        extra = QHBoxLayout(); extra.addStretch()
        extra.addWidget(k.button("Job in a PDF or screenshot?", "link", self.job_from_file)); extra.addStretch(); self.rlay.addLayout(extra)
        tips = k.label("Free: it uses your own AI provider. Your profile and history stay on this PC.", 12, 600, BLUE, True)
        tips.setAlignment(Qt.AlignCenter); self.rlay.addWidget(tips)
        self.rlay.addStretch()

    def live_view(self):
        """The browser card (the page being read now) and the list of pages and searches below it."""
        k = self.k; self.clear_right()
        self.mascot = MascotBar(k); self.rlay.addWidget(self.mascot)
        self.mascot.say("Chalo, detective mode ON! Pehle job post padhta hoon\u2026", "search")
        self.board = None
        self.browser = card(18, "white"); self.browser.setMinimumHeight(300)
        b = QVBoxLayout(self.browser); b.setContentsMargins(0, 0, 0, 18); b.setSpacing(0)
        bar = QFrame(); bar.setObjectName("bar"); bar.setStyleSheet("#bar { background: #F6F7F9; border-top-left-radius: 18px; border-top-right-radius: 18px; }")
        bl = QHBoxLayout(bar); bl.setContentsMargins(16, 10, 16, 10); bl.setSpacing(6)
        for c in ("#D7DAE0", "#D7DAE0", "#D7DAE0"):
            d = QLabel(); d.setFixedSize(10, 10); d.setStyleSheet(f"background: {c}; border-radius: 5px;"); bl.addWidget(d)
        bl.addSpacing(8)
        self.addr_box = QHBoxLayout(); self.addr_box.setSpacing(8)
        addr = QFrame(); addr.setObjectName("addr"); addr.setStyleSheet("#addr { background: white; border-radius: 13px; }")
        al = QHBoxLayout(addr); al.setContentsMargins(10, 4, 10, 4); al.setSpacing(8)
        self.addr_icon = favicon(k, "?", 18); al.addWidget(self.addr_icon)
        self.addr = k.label("", 13, 600); al.addWidget(self.addr, 1)
        bl.addWidget(addr, 1); b.addWidget(bar)
        inner = QVBoxLayout(); inner.setContentsMargins(26, 18, 26, 0); inner.setSpacing(10)
        head = QHBoxLayout(); head.setSpacing(10)
        self.page_icon = favicon(k, "?", 34); head.addWidget(self.page_icon)
        self.page_label = k.label("", 14, 600, k.SOFT); head.addWidget(self.page_label); head.addStretch(); inner.addLayout(head)
        self.page_title = QLabel(""); self.page_title.setWordWrap(True)
        self.page_title.setStyleSheet(f"font-family: Georgia, 'Times New Roman', serif; font-size: 24px; color: {k.INK};")
        inner.addWidget(self.page_title)
        self.page_lines = QVBoxLayout(); self.page_lines.setSpacing(9); inner.addLayout(self.page_lines)
        b.addLayout(inner); b.addStretch()
        self.buddy = None
        self.rlay.addWidget(self.browser); appear(self.browser)
        self.beam = ScanBeam(self.browser, k)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame); sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setStyleSheet("QScrollArea { background: transparent; } QScrollBar:vertical { width: 6px; background: transparent; margin: 0; }"
                         "QScrollBar::handle:vertical { background: #C9D4E5; border-radius: 3px; min-height: 30px; }"
                         "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; } QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }")
        sc.viewport().setStyleSheet("background: transparent;")
        holder = QWidget(); holder.setStyleSheet("background: transparent;")
        self.feed = QVBoxLayout(holder); self.feed.setContentsMargins(0, 4, 0, 0); self.feed.setSpacing(8); self.feed.addStretch()
        sc.setWidget(holder); self.feed_scroll = sc
        self.rlay.addWidget(sc, 1)
        self.rows = {}

    def show_page(self, ev):
        k = self.k
        self.addr.setText(short_url(ev["url"], 60)); self.swap_icon("addr_icon", ev["url"], 18)
        self.swap_icon("page_icon", ev["url"], 34)
        self.page_label.setText(ev.get("label", ""))
        while self.page_lines.count():
            w = self.page_lines.takeAt(0).widget()
            if w: w.hide(); w.setParent(None); w.deleteLater()
        if ev["state"] == "reading":
            self.page_title.setText(urllib.parse.urlsplit(ev["url"] if "//" in ev["url"] else "https://" + ev["url"]).netloc.replace("www.", "") or ev["url"])
            for part in (.9, .65, .78): self.page_lines.addWidget(Shimmer(part))
        elif ev["state"] == "read":
            self.page_title.setText(ev.get("title") or ev["url"])
            text = " ".join((ev.get("lines") or "").split())[:260]
            if text:
                t = k.label(text + ("\u2026" if len(ev.get("lines") or "") > 260 else ""), 13, 400, k.SOFT, True); self.page_lines.addWidget(t)
        else:
            self.page_title.setText(ev.get("error", "Could not read this page"))

    def swap_icon(self, attr, url, size):
        old = getattr(self, attr); new = favicon(self.k, url, size)
        old.parentWidget().layout().replaceWidget(old, new); old.hide(); old.deleteLater(); setattr(self, attr, new)

    def feed_row(self, key, url_or_text, right, state, icon=True):
        """One row in the list under the browser card: a page, a search or a check. Updated in place by key."""
        k = self.k
        row = self.rows.get(key)
        if row is None:
            row = card(14, "white"); lay = QHBoxLayout(row); lay.setContentsMargins(14, 10, 14, 10); lay.setSpacing(10)
            row.icon = favicon(k, url_or_text, 20) if icon else QLabel("\u2315")
            if not icon: row.icon.setFixedSize(20, 20); row.icon.setAlignment(Qt.AlignCenter); row.icon.setStyleSheet(f"color: {BLUE}; font-size: 16px; font-weight: 800;")
            lay.addWidget(row.icon)
            row.left = k.label("", 14, 700); lay.addWidget(row.left, 1)
            row.right = k.label("", 13, 400, k.SOFT); lay.addWidget(row.right)
            self.feed.insertWidget(self.feed.count() - 1, row); self.rows[key] = row; appear(row)
        row.left.setText(short_url(url_or_text, 58) if icon else (url_or_text if len(url_or_text) <= 64 else url_or_text[:63] + "\u2026"))
        colour = {"failed": k.RED, "unsure": k.AMBER, "done": k.GOOD}.get(state, k.SOFT)
        row.right.setText(right); row.right.setStyleSheet(f"color: {colour};")
        if state in ("reading", "searching", "checking"): row.left.setStyleSheet(f"color: {k.INK};")
        QTimer.singleShot(30, lambda: self.feed_scroll.verticalScrollBar().setValue(self.feed_scroll.verticalScrollBar().maximum()))

    # ------------------------------------------------------------ running
    def start(self):
        url = self.link.text().strip()
        if not url: self.say("Paste a job link, or the job's text, first.", False); return
        prof = outreach.profile()
        if not prof.get("resume", "").strip():
            self.say("Add your resume once, so the email is about you.", False); self.edit_profile()
            prof = outreach.profile()
            if not prof.get("resume", "").strip(): return
        if self.run: self.run.stop.set()
        for i, d in enumerate(self.dots):
            d.set("waiting"); self.labels[i].setStyleSheet("color: #B9B4AC;"); self.details[i].hide()
        for ln in self.lines: ln.on = False; ln.update()
        self.gen = getattr(self, "gen", 0) + 1; self.drafted, self.stage_until, self.waiting_reveals = False, 0, []
        self.clear_people(); self.title.setText("Reading the job\u2026"); self.live_view()
        self.go.setText("Stop"); self.go.clicked.disconnect(); self.go.clicked.connect(lambda: self.stop())
        self.say("Working\u2026 you can watch every page and check below.", None)
        self.run = outreach.Run(url, prof, self.pages.outreach_ask, lambda kind, data: self.bridge.got.emit(kind, data),
                                hunter_key=self.k.get_key("Hunter"), read_open_tab=self.read_open_tab)
        threading.Thread(target=self.run.go, daemon=True).start()

    def read_open_tab(self):
        """Read text from the browser tab behind Arvox (sanctioned Windows UIA via guide.py)."""
        try:
            import guide
            page = guide.read_page(wait=0.5, fresh=True)
            if not page: return ""
            return guide.as_text(page, most=12000) or ""
        except Exception:
            return ""

    def use_open_tab_now(self):
        self.say("Reading the job from your open browser tab…", None)
        txt = self.read_open_tab()
        if len((txt or "").strip()) < 80:
            self.say("Click your browser window with the job open, or paste the job text instead.", False)
            return
        self.link.setText(txt.strip()[:12000])
        self.start()

    def paste_job_text(self):
        txt, ok = QInputDialog.getMultiLineText(self, "Paste job text", "Copy the job description from your browser and paste it here:")
        if ok and txt.strip():
            self.link.setText(txt.strip()[:12000])
            self.start()

    def job_from_file(self):
        """A job description saved as a PDF, or a screenshot or image someone forwarded: its text is read on this PC, then used."""
        path, _ = QFileDialog.getOpenFileName(self, "Job description file", "", "Job description (*.pdf *.png *.jpg *.jpeg *.bmp *.txt)")
        if not path: return
        self.say("Reading the file on this PC\u2026", None)
        def done(text):
            if isinstance(text, Exception) or len((text or "").strip()) < 60:
                self.say("Could not read enough text in that file. Try a clearer screenshot, or paste the text.", False); return
            self.link.setText(text.strip()[:12000]); self.start()
        self.bridge_run(lambda: outreach.file_text(path), done)

    def open_discover(self):
        role, ok = QInputDialog.getText(self, "Discover hiring startups", "Role or skill (e.g. Full Stack, Python, React):", text="Full Stack Developer")
        if not ok: return
        where, _ = QInputDialog.getText(self, "Location (optional)", "City or Remote (leave blank for anywhere):")
        self.clear_right()
        k = self.k
        self.rlay.addWidget(k.label(f"Finding fresh direct-hiring posts for “{role.strip() or 'engineer'}”…", 15, 800))
        self.rlay.addSpacing(10)
        self.rlay.addWidget(Buddy(k, "discover", 120), 0, Qt.AlignHCenter)
        for n in range(3):                                                         # shimmering cards where results will come
            sk = card(14, "white", k.LINE); sl = QVBoxLayout(sk); sl.setContentsMargins(16, 14, 16, 14); sl.setSpacing(8)
            sl.addWidget(Shimmer(.55)); sl.addWidget(Shimmer(.85)); self.rlay.addWidget(sk); appear(sk, 150 * n)
        self.rlay.addStretch()
        self.say("Searching public HN 'Who is hiring?' threads & startup boards…", None)

        def work():
            return outreach.discover_roles(role.strip(), where.strip(), limit=10)

        def done(rows):
            self.clear_right()
            if isinstance(rows, Exception):                                       # the search failed: say why, offer to try again
                self.rlay.addWidget(k.label("Could not look right now", 18, 800, k.RED))
                self.rlay.addWidget(k.label(str(rows) or "The search did not answer.", 13, 400, k.INK, True))
                self.rlay.addWidget(k.button("Try again", "soft", self.open_discover), 0, Qt.AlignLeft); self.rlay.addStretch()
                self.say(f"Discover failed: {rows}", False); return
            self.rlay.addWidget(k.label(f"Fresh hiring posts ({len(rows)})", 18, 800))
            self.rlay.addWidget(k.label("Click any role to run the full 5-step email outreach.", 12, 400, k.SOFT, True))
            if not rows:
                self.rlay.addWidget(k.label("No matching posts found right now. Try a broader role.", 13, 400, k.SOFT))
                self.rlay.addStretch()
                self.say("No matches found.", None)
                return
            sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame)
            holder = QWidget(); holder.setStyleSheet("background: transparent;")
            col = QVBoxLayout(holder); col.setContentsMargins(0, 4, 0, 4); col.setSpacing(8)
            for item in rows:
                rc = card(14, "white", k.LINE)
                rl = QHBoxLayout(rc); rl.setContentsMargins(14, 10, 14, 10); rl.setSpacing(10)
                info = QVBoxLayout(); info.setSpacing(2)
                info.addWidget(k.label(f"{item['company']}  ·  {item['title']}", 13, 700, k.INK, True))
                info.addWidget(k.label(f"{item['source']}  ·  {item['signal']}  ·  {item['location']}", 11, 400, k.SOFT, True))
                rl.addLayout(info, 1)
                seed = item.get("text") if len(item.get("text") or "") > 100 else item["url"]
                rl.addWidget(k.button("Reach out", "soft", lambda s=seed: (self.link.setText(s), self.start())))
                col.addWidget(rc); appear(rc, 70 * col.count())
            col.addStretch(); sc.setWidget(holder)
            self.rlay.addWidget(sc, 1)
            self.say(f"Found {len(rows)} fresh hiring posts. Pick one to draft your email.", True)

        self.bridge_run(work, done)

    def bridge_run(self, work, done):
        def _t():
            try: r = work()
            except Exception as e: r = e
            self.bridge.call.emit(lambda res=r: done(res))
        threading.Thread(target=_t, daemon=True).start()

    def stop(self):
        if self.run: self.run.stop.set()

    def finish_button(self):
        self.go.setText("Find and write"); self.go.clicked.disconnect(); self.go.clicked.connect(lambda: self.start())

    def say(self, text, tone):
        k = self.k
        self.status.setText(text); self.status.setStyleSheet(f"color: {k.GOOD if tone is True else k.RED if tone is False else k.SOFT}; font-size: 12px;")

    def on_event(self, kind, ev):
        k = self.k
        if kind == "step":
            i, st = ev["index"], ev["state"]
            self.dots[i].set(st)
            self.labels[i].setStyleSheet(f"color: {k.INK if st != 'waiting' else '#B9B4AC'};")
            if ev.get("detail"): self.chip(i, ev["detail"])
            if st == "done" and i < len(self.lines): self.lines[i].on = True
            if st == "working" and getattr(self, "buddy", None) is not None:
                try: self.buddy.set_key(i)
                except RuntimeError: pass
            if st == "working":
                self.speak(["Job post padh raha hoon\u2026", f"{(getattr(self, 'job', {}) or {}).get('company') or 'Company'} ka asli ghar dhoondh raha hoon\u2026",
                            "Ab dekhte hain hiring kaun karta hai\u2026", "Inbox dhoondh raha hoon. Kuch bheja nahi ja raha.",
                            "Aapke resume se email likh raha hoon\u2026"][i], "think" if i == 4 else "search")
            if st == "done" and i == 1 and not ((getattr(self, "comp", {}) or {}).get("domain")):
                self.speak("Inki website kahin nahi mili. Koi baat nahi, aur raaste hain.", "oops")
            if st == "working" and i == 3: self.show_address()
            if st == "working" and i == 4: self.show_writing()
        elif kind == "job":
            self.job = ev; self.show_asks(ev)
            if ev.get("expired"): self.speak("Lagta hai ye job band ho chuki hai. Phir bhi email bana deta hoon.", "oops")
            else: self.speak(("Must-haves mil gaye: " + ", ".join(ev.get("must_have", [])[:2])) if ev.get("must_have") else "Post padh li!", "happy")
            self.title.setText(ev.get("title") or "The job")
            if ev.get("company"): self.labels[1].setText(f"Looking up {ev['company']}")
        elif kind == "page":
            if not self.alive("browser") or not self.browser.isVisible(): pass
            self.show_page(ev)
            if ev.get("step") == 0 and ev["state"] in ("reading", "read") and self.alive("beam"): self.beam.sweep(2 if ev["state"] == "reading" else 1)
            right = {"reading": "reading\u2026", "read": ev.get("label", ""), "failed": "could not read"}[ev["state"]]
            self.feed_row("p:" + ev["url"], ev["url"], right, ev["state"])
        elif kind == "search":
            n, kept = ev.get("count", 0), ev.get("kept", ev.get("count", 0))
            name = ((getattr(self, "job", {}) or {}).get("company") or "them")
            done = f"{n} results" if kept == n else (f"{n} found \u00b7 none about {name}, skipped" if not kept else f"{kept} of {n} about {name}")
            right = {"searching": "searching\u2026", "done": done, "failed": "search failed"}[ev["state"]]
            self.feed_row("s:" + ev["query"], ev.get("shown") or ("Searching: " + ev["query"]), right,
                          "unsure" if ev["state"] == "done" and n and not kept else ev["state"], icon=False)
        elif kind == "company":
            self.comp = ev
            if ev.get("domain"):
                self.chip(1, ev["domain"] + (" \u00b7 " + ev["how"] if ev.get("how") else ""))
            if ev.get("what"): self.show_quote(ev["what"])
        elif kind == "clue":
            if not self.alive("board"):
                self.board = DetectiveBoard(k, (getattr(self, "job", {}) or {}).get("company") or "the company"); self.stage(self.board)
            self.board.clue(ev)
            if ev["state"] == "found":
                self.stage_until = time.time() + 1.8                     # long enough to see the circle drawn
                self.speak(f"Mil gaya! {ev.get('detail', '')}: inki apni site.", "happy")
            elif ev["state"] == "rejected": self.speak(f"{ev.get('detail', 'Ye')}: inka nahi lagta, aage dekhte hain.", "think")
        elif kind == "routes":
            self.routes_now = ev.get("routes") or []
        elif kind == "people":
            self.show_who(ev["people"])
            named = [p for p in ev["people"] if p.get("name")]
            if named: self.speak(f"{named[0]['name']}: ek public source me mile.", "happy")
            elif ev["people"]: self.speak(f"Naam public nahi hai, toh {ev['people'][0].get('role', 'hiring team')} ko likhenge.", "think")
            self.clear_people()
            for n, p in enumerate(ev["people"]):
                chip = self.person_chip(p); self.people_box.addWidget(chip); appear(chip, 120 * n)
        elif kind == "check":
            right = {"checking": "checking\u2026", "done": ev.get("detail", "ok"), "failed": ev.get("detail", "no"), "unsure": "not confirmed"}[ev["state"]]
            self.feed_row("c:" + ev["what"], ev["what"], right, ev["state"], icon=False)
        elif kind == "shape":
            self.reveal_shape(ev)
        elif kind == "emails":
            self.candidates = ev["emails"]; self.reveal_email(ev["emails"])
            best = (ev["emails"] or [{}])[0]
            self.speak({"published": "Unka apna hiring address mila!", "confirmed": "Ye inbox sach mein hai, check ho gaya!",
                        "listed": "Unki site pe ek address mila, par purana ho sakta hai. Form bhi try karna.",
                        "unconfirmed": "Ek address mila, par confirm nahi. Dhyan se.", "guess": "Ye best guess hai, confirm nahi ho paaya."}
                       .get(best.get("status"), "Public email nahi mila, par aur raaste hain."), "happy" if best.get("status") in ("published", "confirmed") else "think")
        elif kind == "draft":
            self.show_draft(ev)
        elif kind == "done":
            self.finish_button(); self.calm(); self.say("Done. Read it, change anything, then Open in Gmail and press Send there.", True)
            self.speak("Draft taiyaar! Ek baar padho aur Send aap dabao.", "happy")
            self.draft_at = outreach.history()[0]["at"] if outreach.history() else None
        elif kind in ("error", "stopped"):
            self.gen = getattr(self, "gen", 0) + 1; self.stage_until = 0
            self.finish_button(); self.calm()
            for d in self.dots:
                if d.state == "working": d.set("failed")
            if kind == "error":
                self.say(ev["message"], False); self.show_error(ev["message"]); self.speak("Oops, yahan atak gaya. Neeche dekho kya kar sakte hain.", "oops")
                if self.title.text().startswith("Reading"): self.title.setText("Could not read the job")
            else: self.say("Stopped.", None)

    def chip(self, i, text):
        """The short note under a step, on one line (cut with … when long; the whole of it on hover)."""
        t = " ".join(str(text).split()); self.details[i].setToolTip(t)
        self.details[i].setText(t if len(t) <= 44 else t[:43] + "\u2026"); self.details[i].show()

    def calm(self):
        """The run ended: the little helper stops."""
        b = getattr(self, "buddy", None)
        if b is not None:
            try: b.hide()
            except RuntimeError: pass

    def show_writing(self):
        """While the email is being written: the letter-and-pencil animation, with what is happening under it."""
        k = self.k
        if getattr(self, "browser", None) is None: return
        if self.later("show_writing"): return
        holder = card(18, "white"); hl = QVBoxLayout(holder); hl.setContentsMargins(20, 22, 20, 22); hl.setSpacing(10)
        tabs = QHBoxLayout(); tabs.addStretch(); self.wtabs = []
        for name in ("The job post", "The role", "You"):
            t = pill(name, k.SOFT, "#F1EEE9"); tabs.addWidget(t); self.wtabs.append(t)
        tabs.addStretch(); hl.addLayout(tabs)
        hl.addWidget(Writing(k), 0, Qt.AlignHCenter)
        talk = Buddy(k, 4, 0); talk.art.hide(); hl.addWidget(talk)
        self.stage(holder, hold=1.6)
        self.wtab_at = 0; self.wtab_timer = QTimer(holder); self.wtab_timer.setInterval(1100); self.wtab_timer.timeout.connect(self.next_wtab)
        self.next_wtab(); self.wtab_timer.start()

    def next_wtab(self):
        """While writing, the three things the email draws on light up in turn."""
        try:
            for n, t in enumerate(self.wtabs):
                on = n == self.wtab_at % 3
                t.setStyleSheet(f"background: {self.k.CORAL if on else '#F1EEE9'}; color: {'white' if on else self.k.SOFT}; border-radius: 10px; padding: 3px 10px; font-size: 12px; font-weight: 700;")
            self.wtab_at += 1
        except RuntimeError: self.wtab_timer.stop()

    # ------------------------------------------------------------ the stages of a run, shown big on the right
    def alive(self, name):
        w = getattr(self, name, None)
        if w is None: return False
        try: w.isVisible(); return True
        except RuntimeError: return False

    def speak(self, text, mood="search"):
        """The detective says what is really happening now."""
        if self.alive("mascot"): self.mascot.say(text, mood)

    def later(self, name, *args):
        """True when the stage now showing needs a little more time on screen: then `name` runs once it has had it."""
        left = getattr(self, "stage_until", 0) - time.time()
        if left <= 0: return False
        gen = getattr(self, "gen", 0)
        QTimer.singleShot(int(left * 1000) + 20, lambda: gen == getattr(self, "gen", 0) and not getattr(self, "drafted", False) and getattr(self, name)(*args))
        return True

    def stage(self, w, hold=0.0):
        """Puts one big card at the top of the right side (the browser card, who hires, the address, the writing), hiding the one before."""
        for old in (getattr(self, "browser", None), getattr(self, "stage_w", None)):
            if old is not None:
                try: old.hide()
                except RuntimeError: pass
        self.stage_w = w; self.rlay.insertWidget(1 if self.alive("mascot") else 0, w); appear(w)
        self.stage_until = time.time() + hold

    def show_asks(self, job):
        """The job is understood: its key asks appear in the browser card one by one, marked like a highlighter."""
        k = self.k
        if getattr(self, "browser", None) is None: return
        try:
            while self.page_lines.count():
                w = self.page_lines.takeAt(0).widget()
                if w: w.hide(); w.setParent(None); w.deleteLater()
            self.page_label.setText("What the post asks for")
            for n, ask in enumerate((job.get("must_have") or [])[:5]):
                row = QLabel("\u2713  " + ask); row.setWordWrap(True)
                row.setStyleSheet(f"background: #FFF2C6; color: {k.INK}; border-radius: 6px; padding: 5px 10px; font-size: 13px; font-weight: 600;")
                self.page_lines.addWidget(row, 0, Qt.AlignLeft); appear(row, 160 * n)
        except RuntimeError: pass

    def show_quote(self, text):
        """What the company does, in a quote box with a marker over it (from their own pages)."""
        k = self.k
        if getattr(self, "browser", None) is None: return
        try:
            q = QLabel("\u201c" + text.strip() + "\u201d"); q.setWordWrap(True)
            q.setStyleSheet(f"background: #FFF7E0; border-left: 4px solid #F6C350; color: {k.INK}; padding: 8px 12px; font-size: 13px; font-style: italic;")
            self.page_lines.addWidget(q); appear(q, 100)
        except RuntimeError: pass

    def show_who(self, people):
        """Who hires for this: cards come in one by one, then the likeliest one is outlined."""
        k = self.k
        if not people: return
        if self.later("show_who", people): return
        box = card(18, "white"); bl = QVBoxLayout(box); bl.setContentsMargins(26, 22, 26, 22); bl.setSpacing(10)
        head = QLabel("Who hires for this?"); head.setAlignment(Qt.AlignCenter)
        head.setStyleSheet(f"font-family: Georgia, 'Times New Roman', serif; font-size: 24px; color: {k.INK};"); bl.addWidget(head)
        roles = bool(people[0].get("is_role"))
        sub = k.label("No one is named in public, so the email goes to the role that hires." if roles else "Only people named in public sources.", 12, 400, k.SOFT, True)
        sub.setAlignment(Qt.AlignCenter); bl.addWidget(sub)
        self.who_cards = []
        for n, p in enumerate(people[:3]):
            c = QFrame(); c.setObjectName("who"); c.setStyleSheet(f"#who {{ background: #FBF8F4; border: 1.5px solid {k.LINE}; border-radius: 14px; }}")
            cl = QHBoxLayout(c); cl.setContentsMargins(14, 10, 14, 10); cl.setSpacing(12)
            cl.addWidget(avatar(k, p.get("name") or p.get("role", ""), 40))
            col = QVBoxLayout(); col.setSpacing(1)
            col.addWidget(k.label(p.get("name") or p.get("role", ""), 15, 800))
            line = p.get("why", "") if roles else " \u00b7 ".join(x for x in (p.get("title", ""), p.get("why", "")) if x)
            col.addWidget(k.label(line, 12, 400, k.SOFT, True)); cl.addLayout(col, 1)
            c.tag = pill("Most likely them", "white", k.CORAL); c.tag.hide(); cl.addWidget(c.tag)
            bl.addWidget(c); appear(c, 220 + 260 * n); self.who_cards.append(c)
        self.stage(box, hold=260 * len(self.who_cards) / 1000 + 1.9)
        QTimer.singleShot(260 * len(self.who_cards) + 650, self.pick_who)

    def pick_who(self):
        try:
            best = self.who_cards[0]
            best.setStyleSheet(f"#who {{ background: #FFF4EC; border: 2px solid {self.k.CORAL}; border-radius: 14px; }}")
            best.tag.show(); appear(best.tag)
            self.who_doodle = Doodle(best, self.k.LOGO)
        except (RuntimeError, IndexError, AttributeError): pass

    def show_address(self):
        """Finding the address: who it is for, the address being worked out, and three checks ticking off."""
        k = self.k
        if self.later("show_address"): return
        people = (getattr(self, "run", None) and self.run.result.get("people")) or []
        who = (people[0].get("name") or people[0].get("role", "")) if people else (getattr(self, "comp", {}) or {}).get("name", "")
        box = card(18, "white"); bl = QVBoxLayout(box); bl.setContentsMargins(26, 24, 26, 24); bl.setSpacing(12)
        top = QHBoxLayout(); top.setSpacing(14); top.addStretch()
        top.addWidget(avatar(k, who, 54))
        col = QVBoxLayout(); col.setSpacing(2)
        col.addWidget(k.label(who or "Their hiring team", 17, 800))
        col.addWidget(k.label("at " + ((getattr(self, "comp", {}) or {}).get("name") or ""), 12, 400, k.SOFT)); top.addLayout(col); top.addStretch()
        bl.addLayout(top)
        self.envelope = Envelope(k); bl.addWidget(self.envelope, 0, Qt.AlignHCenter)
        self.addr_text = QLabel(""); self.addr_text.setAlignment(Qt.AlignCenter); self.addr_text.setMinimumHeight(46)
        self.addr_text.setStyleSheet(f"background: #F6F7F9; border-radius: 12px; font-family: Consolas, 'Courier New', monospace; font-size: 19px; color: {k.INK}; padding: 8px;")
        bl.addWidget(self.addr_text)
        self.addr_note = k.label("Arvox asks their mail server which inboxes exist. Nothing is sent.", 12, 400, k.SOFT, True)
        self.addr_note.setAlignment(Qt.AlignCenter); bl.addWidget(self.addr_note)
        self.ticks = []
        dom = (getattr(self, "comp", {}) or {}).get("domain", "")
        for n, name in enumerate(("Found their website", "How they most likely write addresses", "The exact address")):
            r = QHBoxLayout(); r.setSpacing(10); d = Dot(k); r.addWidget(d)
            lab = k.label(name, 14, 600, k.SOFT); r.addWidget(lab); r.addStretch()
            side = k.label("", 12, 400, k.SOFT); r.addWidget(side); bl.addLayout(r); self.ticks.append((d, lab, side))
        self.stage(box, hold=2.2)
        self.tick(0, "done" if dom else "failed", dom or "no website of theirs found")
        if not dom: self.tick(1, "failed", "needs their website")
        else: self.tick(1, "working")
        if not dom: self.tick(2, "working"); self.type_into(self.addr_text, ("\u2022\u2022\u2022@" + dom) if dom else "\u2022\u2022\u2022")
        for name, ev in getattr(self, "waiting_reveals", []): QTimer.singleShot(500, lambda n=name, e=ev: getattr(self, n)(e))
        self.waiting_reveals = []

    def tick(self, i, state, note=""):
        try:
            d, lab, side = self.ticks[i]; d.set(state)
            lab.setStyleSheet(f"color: {self.k.INK if state != 'waiting' else self.k.SOFT};"); side.setText(note)
        except (RuntimeError, IndexError, AttributeError): pass

    def type_into(self, label, text, ms=28):
        """Types text into a label a letter at a time (replaces what was being typed before)."""
        t = getattr(self, "_typer", None)
        if t is not None: t.stop()
        state = {"n": 0}
        def more():
            try:
                state["n"] += 1; label.setText(text[:state["n"]] + ("\u258f" if state["n"] < len(text) else ""))
                if state["n"] >= len(text): self._typer.stop()
            except RuntimeError: self._typer.stop()
        self._typer = QTimer(self); self._typer.setInterval(ms); self._typer.timeout.connect(more); self._typer.start()

    def reveal_shape(self, ev):
        if getattr(self, "addr_text", None) is None: self.waiting_reveals = getattr(self, "waiting_reveals", []) + [("reveal_shape", ev)]; return
        self.tick(1, "done" if "learned" in ev.get("how", "") else "unsure", "from their own addresses" if "learned" in ev.get("how", "") else "the usual shape")
        self.tick(2, "working")
        try: self.type_into(self.addr_text, ev.get("text", ""))
        except RuntimeError: pass

    def reveal_email(self, emails):
        if getattr(self, "addr_text", None) is None: self.waiting_reveals = getattr(self, "waiting_reveals", []) + [("reveal_email", emails)]; return
        best = emails[0] if emails else {}
        try:
            if self.alive("envelope"): self.envelope.open()
            if best.get("email"):
                self.type_into(self.addr_text, best["email"], 34)
                if best.get("status") in ("published", "confirmed"):
                    QTimer.singleShot(1300, lambda e=best["email"]: self.alive("addr_text") and
                                      Doodle(self.addr_text, self.k.GOOD, self.addr_text.fontMetrics().horizontalAdvance(e) + 70))
                word = {"published": "published", "confirmed": "confirmed", "listed": "listed, not checked", "unconfirmed": "not confirmed", "guess": "best guess"}.get(best.get("status"), "")
                self.tick(2, "done" if best.get("status") in ("published", "confirmed") else "unsure", word)
                self.addr_note.setText(best.get("how", ""))
            else:
                self.tick(2, "failed", "not found")
                self.addr_text.setText("Add the address yourself"); self.addr_note.setText(best.get("how", ""))
        except RuntimeError: pass

    def mark_blanks(self):
        """Parts you fill in yourself, like [your course], are marked so they are easy to spot."""
        marks = []
        fmt = QTextCharFormat(); fmt.setBackground(QColor("#FFE7A8")); fmt.setForeground(QColor("#7A4B00"))
        for m in re.finditer(r"\[[^\]\n]{1,40}\]", self.body.toPlainText()):
            sel = QTextEdit.ExtraSelection(); cur = self.body.textCursor()
            cur.setPosition(m.start()); cur.setPosition(m.end(), QTextCursor.KeepAnchor)
            sel.cursor = cur; sel.format = fmt; marks.append(sel)
        self.body.setExtraSelections(marks)

    def clear_people(self):
        while self.people_box.count():
            w = self.people_box.takeAt(0).widget()
            if w: w.hide(); w.setParent(None); w.deleteLater()

    def person_chip(self, p):
        k = self.k
        c = card(14, "#FBF8F4", k.LINE); lay = QHBoxLayout(c); lay.setContentsMargins(12, 8, 12, 8); lay.setSpacing(10)
        lay.addWidget(avatar(k, p.get("name") or p.get("role", ""), 32))
        col = QVBoxLayout(); col.setSpacing(0)
        why = " ".join(str(p.get("why", "") if p.get("is_role") else (p.get("title") or p.get("why", ""))).split())
        col.addWidget(k.label(p.get("name") or p.get("role", ""), 13, 700))
        col.addWidget(k.label(why if len(why) <= 42 else why[:41] + "\u2026", 11, 400, k.SOFT))
        c.setMinimumHeight(52); lay.addLayout(col, 1)
        conf = k.label("a role" if p.get("is_role") else f"{p.get('confidence', 0)}%", 12, 700, k.SOFT if p.get("is_role") else (k.GOOD if p.get("confidence", 0) >= 70 else k.AMBER)); lay.addWidget(conf)
        c.setToolTip(" ".join(x for x in (p.get("title", ""), p.get("why", "")) if x))
        return c

    # ------------------------------------------------------------ the email
    def show_draft(self, d):
        if self.later("show_draft", d): return
        k = self.k; self.clear_right(); self.draft = d; self.stage_w = None; self.drafted = True
        job, comp = getattr(self, "job", {}) or {}, getattr(self, "comp", {}) or {}
        self.mascot = MascotBar(k); self.rlay.addWidget(self.mascot)
        self.mascot.say("Draft likh diya! Padh lo, kuch badalna ho to badlo." if d.get("to") else
                        "Public email nahi mila, par neeche aur raaste hain. Email taiyaar hai.", "happy" if d.get("to") else "think")
        if job.get("title"):
            strip = card(16, "white"); sl = QHBoxLayout(strip); sl.setContentsMargins(16, 10, 16, 10); sl.setSpacing(12)
            sl.addWidget(favicon(k, comp.get("domain") or job.get("company", "?"), 34))
            col = QVBoxLayout(); col.setSpacing(0)
            col.addWidget(k.label(job.get("company", ""), 12, 600, k.SOFT)); col.addWidget(k.label(job["title"], 15, 800)); sl.addLayout(col, 1)
            if d.get("to_name"):
                roles = [p.get("role") for p in ((self.run.result.get("people") if getattr(self, "run", None) else None) or []) if p.get("is_role")]
                sl.addWidget(pill(("Email the " if d["to_name"] in roles else "Email ") + d["to_name"], "white", k.CORAL))
            self.rlay.addWidget(strip); appear(strip)
        head = QHBoxLayout(); head.addWidget(k.label("Your email", 20, 800))
        best = next((c for c in getattr(self, "candidates", []) if c.get("email") == d.get("to")), {})
        plain = {"published": "The company put this hiring address out itself.",
                 "listed": "Found on their site, but such addresses are sometimes old. Check if it bounced, and use their form too.",
                 "confirmed": "Their mail server said this inbox exists (nothing was sent).",
                 "unconfirmed": "Real, but could not be checked. See where it came from.",
                 "guess": "Worked out from their address pattern: it may bounce."}
        if d.get("to") and plain.get(best.get("status")):
            meaning = k.label(plain[best["status"]], 12, 500, k.GOOD if best.get("status") in ("published", "confirmed") else k.AMBER)
            head.addSpacing(10); head.addWidget(meaning); head.addStretch()
        chip = badge(k, best.get("status") if d.get("to") else "none"); chip.setToolTip(d.get("how", ""))
        head.addWidget(chip); self.rlay.addLayout(head)
        if not d.get("to"): self.no_address_help(job, comp)
        box = card(18, "white"); bl = QVBoxLayout(box); bl.setContentsMargins(20, 16, 20, 16); bl.setSpacing(8)
        to = QHBoxLayout(); to.addWidget(k.label("To", 12, 700, k.SOFT))
        self.to = QLineEdit(d["to"]); self.to.setPlaceholderText("Paste their email here, if you find it")
        self.to.setStyleSheet(f"border: none; border-bottom: 1px solid {k.LINE}; font-size: 14px; padding: 4px; color: {k.INK};")
        to.addWidget(self.to, 1)
        if d.get("to_name"): to.addWidget(k.label(d["to_name"], 12, 600, k.SOFT))
        bl.addLayout(to)
        how = QHBoxLayout(); how.setSpacing(6)
        how.addWidget(k.label(d.get("how", ""), 11, 400, k.SOFT, True), 1)
        if best.get("source", "").startswith("http"):
            how.addWidget(k.button("Where it was found", "link", lambda u=best["source"]: webbrowser.open(u), 11))
        bl.addLayout(how)
        others = [c for c in getattr(self, "candidates", []) if c.get("email") and c["email"] != d["to"]]
        ways = [r for r in getattr(self, "routes_now", []) if r.get("kind") != "email"]
        alt = QHBoxLayout(); alt.setSpacing(4)
        if others:
            alt.addWidget(k.label("Or:", 11, 600, k.SOFT))
            for c in others[:3]:
                dot = "\u25CF "; col = k.GOOD if c.get("status") in ("published", "confirmed") else k.AMBER
                b = k.button(f"{c['email']}", "link", lambda e=c["email"]: self.to.setText(e), 11); b.setToolTip(c.get("how", ""))
                mark = QLabel(dot); mark.setStyleSheet(f"color: {col}; font-size: 10px;"); alt.addWidget(mark); alt.addWidget(b)
        if ways and d.get("to"):
            wl = alt; wl.addSpacing(8); wl.addWidget(k.label("Other ways:", 11, 600, k.SOFT))
            for r in ways[:3]:
                b = k.button({"form": "Their contact form", "apply": "Their Apply page", "linkedin": "LinkedIn"}.get(r["kind"], r["label"]), "link",
                             lambda u=r["value"]: webbrowser.open(u), 11); b.setToolTip(r.get("label", "")); wl.addWidget(b)
        if others or (ways and d.get("to")):
            alt.addStretch(); bl.addLayout(alt)
        sub = QHBoxLayout(); sub.addWidget(k.label("Subject", 12, 700, k.SOFT))
        self.subject = QLineEdit(d["subject"]); self.subject.setStyleSheet(f"border: none; border-bottom: 1px solid {k.LINE}; font-size: 15px; font-weight: 700; padding: 4px; color: {k.INK};")
        sub.addWidget(self.subject, 1); bl.addLayout(sub)
        self.body = QPlainTextEdit(); self.body.setReadOnly(True)
        self.body.setStyleSheet(f"QPlainTextEdit {{ border: none; font-size: 14px; color: {k.INK}; background: white; }}")
        bl.addWidget(self.body, 1)
        self.rlay.addWidget(box, 1)
        acts = QHBoxLayout(); acts.setSpacing(10)
        self.gmail = k.button("Open in Gmail", "primary", self.open_gmail); acts.addWidget(self.gmail)
        acts.addWidget(k.button("Copy", "soft", self.copy))
        acts.addWidget(k.button("Follow-up", "link", self.make_followup))
        acts.addWidget(k.button("Write again", "link", self.start))
        acts.addStretch()
        acts.addWidget(k.label(f"{outreach.opened_today()} of {outreach.DAILY_LIMIT} today", 12, 400, k.SOFT))
        self.rlay.addLayout(acts)
        self.typed, self.full = 0, d["body"]; self.gmail.setEnabled(False); self.timer.start()
        appear(box, 0, 360)
        if d.get("to"): QTimer.singleShot(120, lambda: Confetti(self.right))           # a party only when there is someone to write to

    def no_address_help(self, job, comp):
        """No public address: a friendly card with what Arvox tried and two quick ways to still reach them."""
        k = self.k; name = job.get("company") or "them"
        box = QFrame(); box.setObjectName("help"); box.setStyleSheet(f"#help {{ background: #FFF6E5; border: 1px solid #F3D9A4; border-radius: 16px; }}")
        bl = QHBoxLayout(box); bl.setContentsMargins(16, 12, 16, 12); bl.setSpacing(14)
        face = Mascot(k, 46); face.set("think", 0); bl.addWidget(face)
        col = QVBoxLayout(); col.setSpacing(4)
        col.addWidget(k.label(f"{name} has no public email Arvox could find", 14, 800))
        tried = "Checked " + (comp.get("domain") + " and the usual hiring inboxes" if comp.get("domain") else "for their website, but none was clearly theirs")
        col.addWidget(k.label(tried + ". Your email is ready: send it as a LinkedIn message, or paste their address above.", 12, 400, k.SOFT, True))
        acts = QHBoxLayout(); acts.setSpacing(8)
        ways = [r for r in getattr(self, "routes_now", []) if r.get("kind") != "email"]
        for r in ways[:2]:
            acts.addWidget(k.button({"form": "Open their contact form", "apply": "Open their Apply page", "linkedin": "Open LinkedIn"}.get(r["kind"], r["label"]),
                                    "soft" if r is ways[0] else "link", lambda u=r["value"]: webbrowser.open(u)))
        acts.addWidget(k.button("Copy LinkedIn note", "soft" if not ways else "link", self.copy_note))
        acts.addWidget(k.button("Copy full message", "link", self.copy_dm))
        if not any(r.get("kind") == "linkedin" for r in ways):
            acts.addWidget(k.button(f"Find {name} on LinkedIn", "link", lambda: webbrowser.open(self.company_link(job))))
        acts.addStretch(); col.addLayout(acts)
        bl.addLayout(col, 1)
        self.rlay.addWidget(box); appear(box, 200)

    def company_link(self, job):
        page = job.get("company_page") or ""
        if "linkedin.com/company/" in page: return page
        return "https://www.linkedin.com/search/results/companies/?keywords=" + urllib.parse.quote(job.get("company", ""))

    def copy_dm(self):
        """LinkedIn messages are short: the email without its sign-off links, under LinkedIn's limit."""
        text = self.body.toPlainText().strip()
        QGuiApplication.clipboard().setText(text[:1900])
        self.say("Copied. Open their LinkedIn, press Message, and paste.", True)

    def copy_note(self):
        """A short connection note (under 300 characters) to paste when sending a LinkedIn invite."""
        note = outreach.linkedin_note(self.body.toPlainText(), outreach.profile().get("name", ""))
        QGuiApplication.clipboard().setText(note)
        self.say(f"Copied a {len(note)}-character LinkedIn note. On their profile: Connect, Add a note, paste.", True)

    def make_followup(self):
        if not getattr(self, "draft", None): return
        self.say("Writing a short 3-day follow-up…", None); self.body.setPlainText("Writing your follow-up…")
        orig = {"subject": self.subject.text(), "body": self.body.toPlainText(), "to_name": self.draft.get("to_name", "")}

        def work():
            return outreach.write_followup(self.pages.outreach_ask, orig, outreach.profile())

        def done(res):
            if isinstance(res, Exception):
                self.say(f"Could not draft follow-up: {res}", False); return
            self.subject.setText(res.get("subject", orig["subject"]))
            self.typed, self.full = 0, res.get("body", ""); self.body.setReadOnly(True); self.gmail.setEnabled(False); self.timer.start()
            self.say("Follow-up drafted. Review and Open in Gmail when ready.", True)

        self.bridge_run(work, done)

    def type_more(self):
        """The email appears as if being written, a few letters at a time; then it can be edited."""
        self.typed = min(len(self.full), self.typed + 3)
        self.body.setPlainText(self.full[:self.typed]); self.mark_blanks()
        self.body.verticalScrollBar().setValue(self.body.verticalScrollBar().maximum())
        if self.typed >= len(self.full):
            self.timer.stop(); self.body.setReadOnly(False); self.gmail.setEnabled(True)

    def copy(self):
        QGuiApplication.clipboard().setText(f"To: {self.to.text()}\nSubject: {self.subject.text()}\n\n{self.body.toPlainText()}")
        self.say("Copied.", True)

    def open_gmail(self):
        if outreach.opened_today() >= outreach.DAILY_LIMIT:
            self.say(f"{outreach.DAILY_LIMIT} emails today already. More in one day can get your Gmail marked as spam; try tomorrow.", False); return
        to = self.to.text().strip()
        if "@" not in to: self.say("Write the address first.", False); return
        webbrowser.open(outreach.gmail_link(to, self.subject.text(), self.body.toPlainText()))
        if self.draft_at: outreach.mark_opened(self.draft_at)
        self.say("Opened in your Gmail. Read it once more there and press Send.", True)

    def show_error(self, message):
        k = self.k
        box = card(16, "white"); bl = QVBoxLayout(box); bl.setContentsMargins(18, 14, 18, 14); bl.setSpacing(8)
        bl.addWidget(k.label("Stopped here", 15, 800, k.RED)); bl.addWidget(k.label(message, 13, 400, k.INK, True))
        btns = QHBoxLayout(); btns.setSpacing(8)
        btns.addWidget(k.button("Read open tab", "soft", self.use_open_tab_now))
        btns.addWidget(k.button("Paste job text", "soft", self.paste_job_text))
        btns.addWidget(k.button("Add PDF or screenshot", "soft", self.job_from_file))
        btns.addWidget(k.button("Try again", "link", self.start))
        btns.addStretch()
        bl.addLayout(btns)
        self.rlay.insertWidget(0, box)

    # ------------------------------------------------------------ profile and history
    def edit_profile(self):
        ProfileDialog(self, self.k).exec()

    def show_history(self):
        rows = outreach.history()
        if not rows: QMessageBox.information(self, "History", "No emails yet."); return
        HistoryDialog(self, self.k, rows).exec()

    def closeEvent(self, e):
        if self.run: self.run.stop.set()
        super().closeEvent(e)


class HistoryDialog(QDialog):
    """Past emails, with a way to see whether one bounced: Arvox opens the search in the person's own Gmail (it reads nothing there).
    When it did bounce, the address turns red and the next best way to reach them is offered."""
    def __init__(self, parent, k, rows):
        super().__init__(parent); self.k = k
        self.setWindowTitle("Job Outreach history"); self.resize(760, 520)
        self.setStyleSheet(f"QDialog {{ background: {k.CREAM}; }}")
        lay = QVBoxLayout(self); lay.setContentsMargins(20, 18, 20, 18); lay.setSpacing(10)
        lay.addWidget(k.label("Your emails", 20, 800))
        lay.addWidget(k.label("Sent one a while ago? \u201cCheck bounce\u201d opens a search in your Gmail for a could-not-deliver notice. "
                              "If one is there, press \u201cIt bounced\u201d.", 12, 400, k.SOFT, True))
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame)
        sc.setStyleSheet("QScrollArea { background: transparent; }"); sc.viewport().setStyleSheet("background: transparent;")
        holder = QWidget(); holder.setStyleSheet("background: transparent;"); col = QVBoxLayout(holder); col.setSpacing(8); col.setContentsMargins(0, 0, 6, 0)
        for r in rows[:40]:
            col.addWidget(self.row(r))
        col.addStretch(); sc.setWidget(holder); lay.addWidget(sc, 1)
        close = k.button("Close", "soft", self.accept); lay.addWidget(close, 0, Qt.AlignRight)

    def row(self, r):
        k = self.k; box = card(14, "white"); l = QHBoxLayout(box); l.setContentsMargins(14, 10, 14, 10); l.setSpacing(10)
        col = QVBoxLayout(); col.setSpacing(2)
        col.addWidget(k.label(f"{r.get('title', '')} at {r.get('company', '')}", 14, 700))
        col.addWidget(k.label(f"{time.strftime('%d %b %H:%M', time.localtime(r['at']))} \u00b7 {r.get('to') or 'no address'}", 12, 400, k.SOFT))
        l.addLayout(col, 1)
        st = r.get("status", "")
        l.addWidget(badge(k, "bounced") if st == "bounced" else pill(st or "drafted", k.SOFT, "#F1EEE9"))
        if r.get("to") and st != "bounced":
            l.addWidget(k.button("Check bounce", "link", lambda t=r["to"]: webbrowser.open(outreach.bounce_search(t)), 12))
            l.addWidget(k.button("It bounced", "link", lambda at=r["at"], b=box: self.bounced(at, b), 12))
        return box

    def bounced(self, at, box):
        nxt = outreach.mark_bounced(at)
        if nxt:
            what = nxt.get("value", "")
            if nxt.get("kind") == "email": QGuiApplication.clipboard().setText(what)
            QMessageBox.information(self, "Next best way", f"Marked as bounced.\n\nNext best: {nxt.get('label', what)}\n({nxt.get('how', '')})"
                                    + ("\n\nThe address is copied." if nxt.get("kind") == "email" else ""))
            if nxt.get("kind") != "email" and what.startswith("http"): webbrowser.open(what)
        else:
            QMessageBox.information(self, "Marked as bounced", "Marked as bounced. No other way was found for this one; try their LinkedIn.")
        box.hide()


class ProfileDialog(QDialog):
    """Who the emails are from: name, links, resume, tone, language; and the optional Hunter key."""

    def __init__(self, parent, k):
        super().__init__(parent); self.k = k
        self.setWindowTitle("Your profile"); self.setMinimumSize(560, 600); self.setStyleSheet(parent.styleSheet())
        p = outreach.profile()
        col = QVBoxLayout(self); col.setContentsMargins(22, 18, 22, 18); col.setSpacing(8)
        col.addWidget(k.label("Your profile", 18, 800))
        col.addWidget(k.label("Emails are written only from what is here. It stays on this PC.", 12, 400, k.SOFT, True))
        style = f"background: white; border: 1px solid {k.LINE}; border-radius: 10px; padding: 8px; font-size: 13px; color: {k.INK};"
        self.name = QLineEdit(p.get("name", "")); self.name.setPlaceholderText("Your name"); self.name.setStyleSheet(style); col.addWidget(self.name)
        self.links = QLineEdit(p.get("links", "")); self.links.setPlaceholderText("Links to add at the end (portfolio, LinkedIn, GitHub)"); self.links.setStyleSheet(style)
        col.addWidget(self.links)
        r = QHBoxLayout(); r.addWidget(k.label("Tone", 12, 700))
        self.tone = k.Combo(); self.tone.addItems(["Friendly and professional", "Formal", "Short and direct", "Warm and enthusiastic"])
        self.tone.setCurrentText(p.get("tone", "Friendly and professional")); r.addWidget(self.tone, 1)
        r.addWidget(k.label("Language", 12, 700)); self.lang = k.Combo(); self.lang.addItems(["English", "Hinglish"])
        self.lang.setCurrentText(p.get("language", "English")); r.addWidget(self.lang); col.addLayout(r)
        rr = QHBoxLayout(); rr.addWidget(k.label("Resume", 12, 700)); rr.addStretch()
        rr.addWidget(k.button("Load from a PDF or text file", "link", self.load)); col.addLayout(rr)
        self.resume = QPlainTextEdit(p.get("resume", "")); self.resume.setPlaceholderText("Paste your resume text, or load the file")
        self.resume.setStyleSheet(f"QPlainTextEdit {{ {style} }}"); col.addWidget(self.resume, 1)
        hr = QHBoxLayout()
        self.hunter_note = k.label("Hunter key: " + ("added" if k.get_key("Hunter") else "not added (optional, free plan: 50 searches a month)"), 12, 400, k.SOFT)
        hr.addWidget(self.hunter_note, 1); hr.addWidget(k.button("Hunter key", "link", self.hunter)); col.addLayout(hr)
        b = QHBoxLayout(); b.addStretch(); b.addWidget(k.button("Cancel", "link", self.reject)); b.addWidget(k.button("Save", "primary", self.save)); col.addLayout(b)

    def load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Your resume", "", "Resume (*.pdf *.txt *.md)")
        if not path: return
        try: self.resume.setPlainText(outreach.resume_text(path))
        except Exception as e: QMessageBox.warning(self, "Resume", f"Could not read it: {e}")

    def hunter(self):
        webbrowser.open("https://hunter.io/api-keys")
        key, ok = QInputDialog.getText(self, "Hunter key", "Paste your Hunter API key (hidden, kept in Windows' vault)", QLineEdit.Password)
        if ok and key.strip(): self.k.set_key("Hunter", key.strip()); self.hunter_note.setText("Hunter key: added")

    def save(self):
        outreach.save_profile({"name": self.name.text().strip(), "links": self.links.text().strip(), "resume": self.resume.toPlainText().strip(),
                               "tone": self.tone.currentText(), "language": self.lang.currentText()})
        self.accept()
