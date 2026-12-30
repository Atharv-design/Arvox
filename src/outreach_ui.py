# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The Job Outreach window: paste a job link and watch Arvox read the post, look up the company, find who is hiring,
find and check their email, and write yours. Every page, search and check shows up as it happens."""
import math
import threading
import time
import urllib.parse
import webbrowser

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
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
    """The thin line joining one step to the next."""

    def __init__(self, h=22): super().__init__(); self.setFixedSize(26, h); self.on = False

    def paintEvent(self, _):
        p = QPainter(self); p.setPen(QPen(QColor(BLUE if self.on else "#E9E6E1"), 1.6)); p.drawLine(13, 0, 13, self.height())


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


# ------------------------------------------------------------------ the window
class OutreachWindow(QDialog):
    def __init__(self, pages, url=""):
        super().__init__(None)
        self.pages, self.k, self.run, self.draft_at = pages, pages.k, None, None
        self.bridge = Bridge(); self.bridge.got.connect(self.on_event)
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
        tips = k.label("Free: it uses your own AI provider. Your profile and history stay on this PC.", 12, 600, BLUE, True)
        tips.setAlignment(Qt.AlignCenter); self.rlay.addWidget(tips)
        self.rlay.addStretch()

    def live_view(self):
        """The browser card (the page being read now) and the list of pages and searches below it."""
        k = self.k; self.clear_right()
        self.browser = card(18, "white"); self.browser.setMinimumHeight(250)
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
        self.rlay.addWidget(self.browser)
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
            self.feed.insertWidget(self.feed.count() - 1, row); self.rows[key] = row
        row.left.setText(short_url(url_or_text, 58) if icon else (url_or_text if len(url_or_text) <= 64 else url_or_text[:63] + "\u2026"))
        colour = {"failed": k.RED, "unsure": k.AMBER, "done": k.GOOD}.get(state, k.SOFT)
        row.right.setText(right); row.right.setStyleSheet(f"color: {colour};")
        row.setGraphicsEffect(None)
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

    def open_discover(self):
        role, ok = QInputDialog.getText(self, "Discover hiring startups", "Role or skill (e.g. Full Stack, Python, React):", text="Full Stack Developer")
        if not ok: return
        where, _ = QInputDialog.getText(self, "Location (optional)", "City or Remote (leave blank for anywhere):")
        self.clear_right()
        k = self.k
        self.rlay.addWidget(k.label(f"Finding fresh direct-hiring posts for “{role.strip() or 'engineer'}”…", 15, 800))
        self.rlay.addStretch()
        self.say("Searching public HN 'Who is hiring?' threads & startup boards…", None)

        def work():
            return outreach.discover_roles(role.strip(), where.strip(), limit=10)

        def done(rows):
            self.clear_right()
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
                col.addWidget(rc)
            col.addStretch(); sc.setWidget(holder)
            self.rlay.addWidget(sc, 1)
            self.say(f"Found {len(rows)} fresh hiring posts. Pick one to draft your email.", True)

        self.bridge_run(work, done)

    def bridge_run(self, work, done):
        def _t():
            try: r = work()
            except Exception as e: r = e
            QTimer.singleShot(0, lambda res=r: done(res))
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
            if st == "done" and i < len(self.lines): self.lines[i].on = True; self.lines[i].update()
        elif kind == "job":
            self.title.setText(ev.get("title") or "The job")
            if ev.get("company"): self.labels[1].setText(f"Looking up {ev['company']}")
        elif kind == "page":
            self.show_page(ev)
            right = {"reading": "reading\u2026", "read": ev.get("label", ""), "failed": "could not read"}[ev["state"]]
            self.feed_row("p:" + ev["url"], ev["url"], right, ev["state"])
        elif kind == "search":
            right = {"searching": "searching\u2026", "done": f"{ev.get('count', 0)} results", "failed": "search failed"}[ev["state"]]
            self.feed_row("s:" + ev["query"], ev.get("shown") or ("Searching: " + ev["query"]), right, ev["state"], icon=False)
        elif kind == "company":
            if ev.get("what"): self.chip(1, ev["what"])
        elif kind == "people":
            self.clear_people()
            for p in ev["people"]:
                self.people_box.addWidget(self.person_chip(p))
        elif kind == "check":
            right = {"checking": "checking\u2026", "done": ev.get("detail", "ok"), "failed": ev.get("detail", "no"), "unsure": "not confirmed"}[ev["state"]]
            self.feed_row("c:" + ev["what"], ev["what"], right, ev["state"], icon=False)
        elif kind == "emails":
            self.candidates = ev["emails"]
        elif kind == "draft":
            self.show_draft(ev)
        elif kind == "done":
            self.finish_button(); self.say("Done. Read it, change anything, then Open in Gmail and press Send there.", True)
            self.draft_at = outreach.history()[0]["at"] if outreach.history() else None
        elif kind in ("error", "stopped"):
            self.finish_button()
            for d in self.dots:
                if d.state == "working": d.set("failed")
            if kind == "error":
                self.say(ev["message"], False); self.show_error(ev["message"])
                if self.title.text().startswith("Reading"): self.title.setText("Could not read the job")
            else: self.say("Stopped.", None)

    def chip(self, i, text):
        """The short note under a step, on one line (cut with … when long; the whole of it on hover)."""
        t = " ".join(str(text).split()); self.details[i].setToolTip(t)
        self.details[i].setText(t if len(t) <= 44 else t[:43] + "\u2026"); self.details[i].show()

    def clear_people(self):
        while self.people_box.count():
            w = self.people_box.takeAt(0).widget()
            if w: w.hide(); w.setParent(None); w.deleteLater()

    def person_chip(self, p):
        k = self.k
        c = card(14, "#FBF8F4", k.LINE); lay = QHBoxLayout(c); lay.setContentsMargins(12, 8, 12, 8); lay.setSpacing(10)
        av = QLabel("".join(w[:1] for w in p["name"].split()[:2]).upper()); av.setFixedSize(32, 32); av.setAlignment(Qt.AlignCenter)
        av.setStyleSheet(f"background: {self.k.TINT}; color: {self.k.CORAL}; border-radius: 16px; font-weight: 800;"); lay.addWidget(av)
        col = QVBoxLayout(); col.setSpacing(0)
        col.addWidget(k.label(p["name"], 13, 700)); col.addWidget(k.label(p.get("title") or p.get("why", ""), 11, 400, k.SOFT, True))
        lay.addLayout(col, 1)
        conf = k.label(f"{p.get('confidence', 0)}%", 12, 700, k.GOOD if p.get("confidence", 0) >= 70 else k.AMBER); lay.addWidget(conf)
        c.setToolTip(p.get("why", ""))
        return c

    # ------------------------------------------------------------ the email
    def show_draft(self, d):
        k = self.k; self.clear_right(); self.draft = d
        head = QHBoxLayout(); head.addWidget(k.label("Your email", 20, 800)); head.addStretch()
        sure = d.get("confidence", 0)
        chip = QLabel(f"{sure}% sure of the address"); chip.setStyleSheet(
            f"color: {k.GOOD if sure >= 80 else k.AMBER}; border: 1px solid {k.GOOD if sure >= 80 else k.AMBER}; border-radius: 10px; padding: 2px 10px; font-weight: 700;")
        head.addWidget(chip); self.rlay.addLayout(head)
        box = card(18, "white"); bl = QVBoxLayout(box); bl.setContentsMargins(20, 16, 20, 16); bl.setSpacing(8)
        to = QHBoxLayout(); to.addWidget(k.label("To", 12, 700, k.SOFT))
        self.to = QLineEdit(d["to"]); self.to.setStyleSheet(f"border: none; border-bottom: 1px solid {k.LINE}; font-size: 14px; padding: 4px; color: {k.INK};")
        to.addWidget(self.to, 1)
        if d.get("to_name"): to.addWidget(k.label(d["to_name"], 12, 600, k.SOFT))
        bl.addLayout(to)
        bl.addWidget(k.label(d.get("how", ""), 11, 400, k.SOFT, True))
        others = [c for c in getattr(self, "candidates", []) if c["email"] != d["to"]]
        if others:
            alt = QHBoxLayout(); alt.addWidget(k.label("Or:", 11, 600, k.SOFT))
            for c in others[:3]:
                alt.addWidget(k.button(f"{c['email']} ({c['confidence']}%)", "link", lambda e=c["email"]: self.to.setText(e), 11))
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

    def make_followup(self):
        if not getattr(self, "draft", None): return
        self.say("Writing a short 3-day follow-up…", None)
        orig = {"subject": self.subject.text(), "body": self.body.toPlainText(), "to_name": self.draft.get("to_name", "")}

        def work():
            return outreach.write_followup(self.pages.outreach_ask, orig, outreach.profile())

        def done(res):
            if isinstance(res, Exception):
                self.say(f"Could not draft follow-up: {res}", False); return
            self.subject.setText(res.get("subject", orig["subject"]))
            self.body.setPlainText(res.get("body", ""))
            self.say("Follow-up drafted. Review and Open in Gmail when ready.", True)

        self.bridge_run(work, done)

    def type_more(self):
        """The email appears as if being written, a few letters at a time; then it can be edited."""
        self.typed = min(len(self.full), self.typed + 3)
        self.body.setPlainText(self.full[:self.typed])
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
        lines = [f"{time.strftime('%d %b %H:%M', time.localtime(r['at']))}  \u00b7  {r.get('title', '')} at {r.get('company', '')}  \u2192  "
                 f"{r.get('to', '')}  ({r.get('status', '')})" for r in rows[:25]]
        QMessageBox.information(self, "History", "\n".join(lines))

    def closeEvent(self, e):
        if self.run: self.run.stop.set()
        super().closeEvent(e)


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
