# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Dedicated Parakeet-AI-style floating Interview Overlay for Arvox.

Shown ONLY during an active interview session; closing/ending it returns the user straight to normal Arvox without
altering any existing Arvox page or behavior."""
import threading
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSizeGrip,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

import copilot

BG = "#0D1117"
PANEL = "#151B23"
PANEL_ALT = "#1C2430"
BORDER = "#2A3443"
INK = "#F0F4F8"
MUTED = "#94A3B8"
ACCENT = "#FF6B57"
GREEN = "#34D399"
BAD = "#F87171"

STYLE = f"""
QWidget#root {{
    background: {BG};
    border: 1px solid {BORDER};
    border-radius: 14px;
    color: {INK};
}}
QLabel {{ color: {INK}; background: transparent; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#status {{ color: {MUTED}; font-size: 11px; }}
QPushButton {{
    background: {PANEL_ALT};
    color: {INK};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton:hover {{ background: #263142; border-color: #3E4C63; }}
QPushButton:disabled {{ color: #64748B; }}
QPushButton#accent {{
    background: {ACCENT};
    color: #0D1117;
    border: 1px solid {ACCENT};
}}
QPushButton#accent:hover {{ background: #FF8270; }}
QPushButton#activePill {{
    background: #2D3B4F;
    border: 1px solid {ACCENT};
    color: {INK};
}}
QPushButton#listenOn {{
    background: #103829;
    border: 1px solid {GREEN};
    color: {GREEN};
}}
QLineEdit, QPlainTextEdit, QListWidget {{
    background: {PANEL};
    color: {INK};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px;
    selection-background-color: {ACCENT};
    selection-color: #0D1117;
}}
QListWidget::item {{
    padding: 6px 8px;
    border-radius: 6px;
    margin-bottom: 2px;
}}
QListWidget::item:selected {{
    background: {PANEL_ALT};
    color: {INK};
}}
QCheckBox {{ color: {MUTED}; font-size: 11px; spacing: 5px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border-radius: 4px; border: 1px solid {BORDER}; background: {PANEL}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QSplitter::handle {{ background: {BORDER}; width: 1px; margin: 4px 2px; }}
"""


class InterviewWindow(QWidget):
    """Floating, dark, Parakeet-AI-style interview copilot window."""

    def __init__(self, app, router, providers_fn, ctx, on_close=None):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.app = app
        self.router = router
        self.providers_fn = providers_fn
        self.ctx = dict(ctx)
        self.on_close = on_close

        self.history = []          # OpenAI-style turns for AI context
        self.transcript = []       # Full saved session turns
        self.screen_text = ""
        self.mode = "Mock" if ctx.get("interview_type") == "Mock Interview" else "Answer"
        self.font_pt = 13
        self.busy = False
        self.private_on = False
        self.translucent = False
        self.drag_pos = None

        self.listen_stop = threading.Event()
        self.listening = False
        self.started_at = time.time()

        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(STYLE)
        self.resize(840, 500)
        self.setMinimumSize(620, 360)

        self._build_ui()

        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self._tick)
        self.clock.start()

        # Apply screen-share privacy by default if supported on Windows 10 2004+/11
        if copilot.set_private_window(int(self.winId()), True):
            self.private_on = True
            self.priv_btn.setText("Hidden")
            self.priv_btn.setObjectName("listenOn")
            self.priv_btn.style().unpolish(self.priv_btn)
            self.priv_btn.style().polish(self.priv_btn)

        self.set_status("Interview mode active · Press Listen or type a question.", True)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Top draggable bar
        top = QHBoxLayout()
        top.setSpacing(6)
        role = self.ctx.get("role") or "Interview"
        company = self.ctx.get("company") or ""
        badge = QLabel(f"●  {role}" + (f" · {company}" if company else ""))
        badge.setStyleSheet(f"color: {INK}; font-size: 13px; font-weight: 700;")
        top.addWidget(badge)

        kind = QLabel(self.ctx.get("interview_type", ""))
        kind.setObjectName("muted")
        kind.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        top.addWidget(kind)
        top.addStretch()

        self.timer_lbl = QLabel("00:00")
        self.timer_lbl.setStyleSheet(f"color: {MUTED}; font-size: 12px; font-weight: 600; padding-right: 4px;")
        top.addWidget(self.timer_lbl)

        self.priv_btn = QPushButton("Visible")
        self.priv_btn.setToolTip("Toggle Windows screen-share privacy (WDA_EXCLUDEFROMCAPTURE)")
        self.priv_btn.clicked.connect(self._toggle_private)
        top.addWidget(self.priv_btn)

        self.op_btn = QPushButton("90%")
        self.op_btn.setToolTip("Toggle window opacity")
        self.op_btn.clicked.connect(self._toggle_opacity)
        top.addWidget(self.op_btn)

        b_minus = QPushButton("A-")
        b_minus.setFixedWidth(34)
        b_minus.clicked.connect(lambda: self._resize_font(-1))
        b_plus = QPushButton("A+")
        b_plus.setFixedWidth(34)
        b_plus.clicked.connect(lambda: self._resize_font(1))
        top.addWidget(b_minus)
        top.addWidget(b_plus)

        end_btn = QPushButton("End Interview")
        end_btn.setObjectName("accent")
        end_btn.clicked.connect(self.end_interview)
        top.addWidget(end_btn)
        root.addLayout(top)

        # Action / mode pills bar
        bar = QHBoxLayout()
        bar.setSpacing(5)
        self.mode_btns = {}
        for m in copilot.MODES:
            b = QPushButton(m)
            if m == self.mode:
                b.setObjectName("activePill")
            b.clicked.connect(lambda _=False, mode=m: self._set_mode(mode, auto_ask=bool(self.q_list.currentItem())))
            self.mode_btns[m] = b
            bar.addWidget(b)
        bar.addSpacing(8)
        self.screen_btn = QPushButton("Read Screen")
        self.screen_btn.clicked.connect(self._read_screen)
        bar.addWidget(self.screen_btn)

        self.listen_btn = QPushButton("Listen")
        self.listen_btn.clicked.connect(self._toggle_listen)
        bar.addWidget(self.listen_btn)

        self.auto_cb = QCheckBox("Auto-answer")
        self.auto_cb.setChecked(True)
        bar.addWidget(self.auto_cb)
        bar.addStretch()

        copy_btn = QPushButton("Copy")
        copy_btn.clicked.connect(lambda: (QApplication.clipboard().setText(self.ans_box.toPlainText()), self.set_status("Answer copied.", True)))
        bar.addWidget(copy_btn)
        root.addLayout(bar)

        # Main split area: Transcript (left) | Answer (right)
        split = QSplitter(Qt.Horizontal)

        left = QWidget()
        lcol = QVBoxLayout(left)
        lcol.setContentsMargins(0, 0, 4, 0)
        lcol.setSpacing(4)
        lhead = QLabel("Questions / Transcript")
        lhead.setObjectName("muted")
        lhead.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: 700;")
        lcol.addWidget(lhead)
        self.q_list = QListWidget()
        self.q_list.itemClicked.connect(self._reask_item)
        lcol.addWidget(self.q_list, 1)
        split.addWidget(left)

        right = QWidget()
        rcol = QVBoxLayout(right)
        rcol.setContentsMargins(4, 0, 0, 0)
        rcol.setSpacing(4)
        self.ans_head = QLabel(f"AI Copilot  ·  {self.mode}")
        self.ans_head.setStyleSheet(f"color: {ACCENT}; font-size: 11px; font-weight: 700;")
        rcol.addWidget(self.ans_head)
        self.ans_box = QPlainTextEdit()
        self.ans_box.setReadOnly(True)
        self.ans_box.setPlaceholderText("Your tailored answer will appear here...")
        self._apply_font()
        rcol.addWidget(self.ans_box, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 5)
        root.addWidget(split, 1)

        # Bottom input row
        bot = QHBoxLayout()
        bot.setSpacing(6)
        self.inp = QLineEdit()
        self.inp.setPlaceholderText("Type a question, paste a prompt, or hit Listen to capture speech...")
        self.inp.returnPressed.connect(lambda: self._ask_now(self.inp.text()))
        bot.addWidget(self.inp, 1)
        self.ask_btn = QPushButton("Ask")
        self.ask_btn.setObjectName("accent")
        self.ask_btn.clicked.connect(lambda: self._ask_now(self.inp.text()))
        bot.addWidget(self.ask_btn)
        root.addLayout(bot)

        # Status + resize grip
        foot = QHBoxLayout()
        foot.setContentsMargins(2, 0, 0, 0)
        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("status")
        foot.addWidget(self.status_lbl, 1)
        foot.addWidget(QSizeGrip(self))
        root.addLayout(foot)

    # ------------------------------------------------------------ window chrome
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.position().y() < 46:
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_pos)
            event.accept()

    def mouseReleaseEvent(self, _):
        self.drag_pos = None

    def _tick(self):
        secs = int(time.time() - self.started_at)
        self.timer_lbl.setText(f"{secs // 60:02d}:{secs % 60:02d}")

    def _apply_font(self):
        f = self.ans_box.font()
        f.setPointSize(self.font_pt)
        self.ans_box.setFont(f)

    def _resize_font(self, delta):
        self.font_pt = max(10, min(22, self.font_pt + delta))
        self._apply_font()

    def _toggle_opacity(self):
        self.translucent = not self.translucent
        self.setWindowOpacity(0.86 if self.translucent else 1.0)
        self.op_btn.setText("86%" if self.translucent else "100%")

    def _toggle_private(self):
        want = not self.private_on
        if not copilot.set_private_window(int(self.winId()), want):
            self.set_status("Screen-share privacy needs Windows 10 2004+ / Windows 11.", False)
            return
        self.private_on = want
        self.priv_btn.setText("Hidden" if want else "Visible")
        self.priv_btn.setObjectName("listenOn" if want else "")
        self.priv_btn.style().unpolish(self.priv_btn)
        self.priv_btn.style().polish(self.priv_btn)
        self.set_status("Hidden from screen capture." if want else "Visible in screen capture.", True)

    def set_status(self, text, good=None):
        color = GREEN if good else BAD if good is False else MUTED
        self.status_lbl.setText(text)
        self.status_lbl.setStyleSheet(f"color: {color}; font-size: 11px;")

    def _set_mode(self, mode, auto_ask=False):
        self.mode = mode
        for m, b in self.mode_btns.items():
            b.setObjectName("activePill" if m == mode else "")
            b.style().unpolish(b)
            b.style().polish(b)
        self.ans_head.setText(f"AI Copilot  ·  {mode}")
        if auto_ask and self.q_list.currentItem():
            q = self.q_list.currentItem().data(Qt.UserRole)
            if q:
                self._ask_now(q, add_to_list=False)

    # ------------------------------------------------------------ threading
    def _later(self, work, done):
        def run():
            try:
                res = work()
            except Exception as e:
                res = e
            self.app.events.put(("call", lambda: done(res)))
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------ actions
    def _read_screen(self):
        self.set_status("Reading active window...")
        self.screen_btn.setEnabled(False)

        def work():
            was_visible = self.isVisible()
            if was_visible:
                self.setWindowOpacity(0.0)
                time.sleep(0.15)
            try:
                return copilot.read_screen_context()
            finally:
                if was_visible:
                    self.app.events.put(("call", lambda: self.setWindowOpacity(0.86 if self.translucent else 1.0)))

        def done(r):
            self.screen_btn.setEnabled(True)
            if isinstance(r, Exception) or not r:
                self.set_status("Could not read screen text.", False)
                return
            self.screen_text = r
            self._set_mode("Code")
            self.set_status(f"Captured {len(r)} chars from screen. Press Ask or wait.", True)
            if self.auto_cb.isChecked():
                self._ask_now("Analyze what is on my screen and help me answer or solve it step by step.")

        self._later(work, done)

    def _toggle_listen(self):
        if self.listening:
            self.listening = False
            self.listen_stop.set()
            self.listen_btn.setText("Listen")
            self.listen_btn.setObjectName("")
            self.listen_btn.style().unpolish(self.listen_btn)
            self.listen_btn.style().polish(self.listen_btn)
            self.set_status("Stopped listening.", None)
            return

        self.listening = True
        self.listen_stop.clear()
        self.listen_btn.setText("Listening…")
        self.listen_btn.setObjectName("listenOn")
        self.listen_btn.style().unpolish(self.listen_btn)
        self.listen_btn.style().polish(self.listen_btn)
        self.set_status("Listening for a question…", True)

        def loop():
            while self.listening and not self.listen_stop.is_set():
                try:
                    pcm = copilot.record_until_silence(self.listen_stop)
                    if not pcm or self.listen_stop.is_set():
                        continue
                    self.app.events.put(("call", lambda: self.set_status("Transcribing…")))
                    text = copilot.transcribe_clip(self.router, self.providers_fn(), pcm, self.ctx.get("language", "English"))
                    if text and len(text.split()) >= 2:
                        def on_text(t=text):
                            self.inp.setText(t)
                            if self.auto_cb.isChecked():
                                self._ask_now(t)
                            else:
                                self._add_question(t)
                                self.set_status("Heard question. Press Ask.", True)
                        self.app.events.put(("call", on_text))
                    else:
                        self.app.events.put(("call", lambda: self.set_status("Listening for a question…", True)))
                except Exception as e:
                    msg = str(e)
                    self.app.events.put(("call", lambda m=msg: self.set_status(m, False)))
                    time.sleep(1.5)

        threading.Thread(target=loop, daemon=True).start()

    def _add_question(self, text):
        short = text if len(text) <= 80 else text[:77] + "…"
        item = QListWidgetItem(short)
        item.setData(Qt.UserRole, text)
        item.setToolTip(text)
        self.q_list.addItem(item)
        self.q_list.setCurrentItem(item)
        self.q_list.scrollToBottom()

    def _reask_item(self, item):
        q = item.data(Qt.UserRole)
        if q:
            self.inp.setText(q)
            self._ask_now(q, add_to_list=False)

    def _ask_now(self, raw_q, add_to_list=True):
        if self.busy:
            return
        q = (raw_q or "").strip()
        mode = self.mode
        screen_text = self.screen_text
        order = self.providers_fn()
        self.busy = True
        self.ask_btn.setEnabled(False)
        self.set_status(f"Thinking ({mode})…")

        shown = q or f"[{mode}]"
        if add_to_list:
            self._add_question(shown)

        def work():
            return copilot.ask(self.router, order, mode, q, ctx=self.ctx, screen_text=screen_text, history=list(self.history))

        def done(r):
            self.busy = False
            self.ask_btn.setEnabled(True)
            if isinstance(r, Exception):
                self.set_status(str(r), False)
                return
            self.inp.clear()
            self.screen_text = ""
            self.ans_box.setPlainText(r)
            self.history.append({"role": "user", "content": shown})
            self.history.append({"role": "assistant", "content": r})
            self.transcript.append({"role": "Question", "mode": mode, "text": shown})
            self.transcript.append({"role": "Copilot", "mode": mode, "text": r})
            self.set_status(f"Ready · {mode}", True)

        self._later(work, done)

    def end_interview(self):
        self.listening = False
        self.listen_stop.set()
        self.clock.stop()
        saved = ""
        try:
            saved = copilot.save_session(self.ctx, self.transcript)
        except OSError:
            pass
        if self.on_close:
            self.on_close(saved)
        self.close()
        self.deleteLater()

    def closeEvent(self, event):
        self.listening = False
        self.listen_stop.set()
        self.clock.stop()
        super().closeEvent(event)
