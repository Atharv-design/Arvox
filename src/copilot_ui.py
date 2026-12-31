# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Compact, Parakeet-AI-style floating Interview Overlay for Arvox.

Shown ONLY during an active interview; ending it saves the transcript and returns straight to normal Arvox."""
import base64
import threading
import time

from PySide6.QtCore import QBuffer, QIODevice, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut, QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSizeGrip,
    QVBoxLayout,
    QWidget,
)

import copilot

BG = "#000000"
PANEL = "#050505"
ALT = "#0C1A15"
BORDER = "#143529"
INK = "#00FF9C"
MUTED = "#00C8D7"
ACCENT = "#00FF9C"
ACCENT_HOVER = "#5CFFC0"
GREEN = "#00FF9C"
BAD = "#FF5C77"

STYLE = f"""
QWidget#root {{
    background: {BG};
    border: 1px solid {BORDER};
    border-radius: 14px;
    color: {INK};
}}
QLabel {{ color: {MUTED}; background: transparent; }}
QPushButton {{
    background: {PANEL};
    color: {MUTED};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px 7px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton:hover {{ background: {ALT}; color: {INK}; border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #2D4D42; }}
QPushButton#accent {{
    background: {ACCENT};
    color: #000000;
    border: 1px solid {ACCENT};
}}
QPushButton#accent:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#activePill {{
    background: {ALT};
    border: 1px solid {ACCENT};
    color: {ACCENT};
}}
QPushButton#ok {{
    background: #062118;
    border: 1px solid {GREEN};
    color: {GREEN};
}}
QComboBox {{
    background: {PANEL};
    color: {MUTED};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 3px 8px;
    font-size: 11px;
}}
QComboBox QAbstractItemView {{
    background: {BG};
    color: {INK};
    border: 1px solid {BORDER};
    selection-background-color: {ALT};
    selection-color: {ACCENT};
}}
QLineEdit, QPlainTextEdit, QListWidget {{
    background: {PANEL};
    color: {INK};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 7px 9px;
    selection-background-color: {ALT};
    selection-color: {INK};
}}
QScrollBar:vertical {{
    background: {BG};
    width: 5px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER};
    border-radius: 2px;
    min-height: 24px;
}}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    height: 0;
    background: none;
}}
QListWidget::item {{ padding: 4px 6px; border-radius: 5px; color: {MUTED}; }}
QListWidget::item:selected {{ background: {ALT}; color: {ACCENT}; }}
QCheckBox {{ color: {MUTED}; font-size: 11px; spacing: 4px; }}
QCheckBox::indicator {{ width: 13px; height: 13px; border-radius: 4px; border: 1px solid {BORDER}; background: {PANEL}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
"""


class InterviewWindow(QWidget):
    """Compact, translucent, always-on-top Interview Copilot overlay."""

    def __init__(self, app, router, providers_fn, ctx, on_close=None):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.app = app
        self.router = router
        self.providers_fn = providers_fn
        self.ctx = dict(ctx)
        self.on_close = on_close

        self.history = []
        self.transcript = []
        self.screen_text = ""
        self.image_b64 = ""
        self.last_q = ""
        self.mode = "Answer"
        self.length = ctx.get("length") if ctx.get("length") in copilot.LENGTHS else "Medium"
        self.font_pt = 12
        self.saved_font_pt = 12
        self.teleprompter_on = False
        self.normal_size = (620, 380)
        self.compact_on = False
        self.docked = False
        self.auto_dim_on = True
        self.dim_active = False
        self.last_active_at = time.time()
        self.hovered = False
        self.opacity = 0.94
        self.busy = False
        self.private_on = False
        self.drag_pos = None

        self.listen_stop = threading.Event()
        self.listening = False
        self.started_at = time.time()

        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(STYLE)
        self.setCursor(Qt.ArrowCursor)
        self.setWindowOpacity(self.opacity)
        self.resize(620, 380)
        self.setMinimumSize(420, 260)

        self._build_ui()
        self._bind_shortcuts()

        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self._tick)
        self.clock.start()

        if copilot.set_private_window(int(self.winId()), True):
            self.private_on = True
            self._set_btn_state(self.priv_btn, "Hidden", "ok")

        rlen = len((self.ctx.get("resume") or "").strip())
        if rlen:
            self.set_status(f"Ready  ·  Resume active ({rlen:,} chars)", True)
        else:
            self.set_status("Ready  ·  No resume loaded (generic answers)", None)

    def _set_btn_state(self, btn, text, obj=""):
        btn.setText(text)
        btn.setObjectName(obj)
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 7)
        root.setSpacing(6)

        # Row 1: draggable header
        top = QHBoxLayout()
        top.setSpacing(5)
        role = self.ctx.get("role") or "Interview"
        company = self.ctx.get("company") or ""
        badge = QLabel(f"● {role}" + (f" · {company}" if company else ""))
        badge.setStyleSheet(f"color: {INK}; font-size: 12px; font-weight: 700;")
        top.addWidget(badge)
        top.addStretch()

        self.timer_lbl = QLabel("00:00")
        self.timer_lbl.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: 600;")
        top.addWidget(self.timer_lbl)

        self.priv_btn = QPushButton("Visible")
        self.priv_btn.setToolTip("Hide from screen share (Ctrl+H)")
        self.priv_btn.clicked.connect(self._toggle_private)
        top.addWidget(self.priv_btn)

        self.dock_btn = QPushButton("Dock")
        self.dock_btn.setToolTip("Snap to top-center under webcam (Ctrl+D)")
        self.dock_btn.clicked.connect(self._dock_top_center)
        top.addWidget(self.dock_btn)

        self.op_lbl = QPushButton(f"{int(self.opacity * 100)}%")
        self.op_lbl.setToolTip("Opacity: Ctrl+[ less / Ctrl+] more")
        self.op_lbl.clicked.connect(lambda: self._step_opacity(-0.10 if self.opacity > 0.65 else 0.40))
        top.addWidget(self.op_lbl)

        b_min = QPushButton("A-")
        b_min.setFixedWidth(28)
        b_min.clicked.connect(lambda: self._resize_font(-1))
        b_pls = QPushButton("A+")
        b_pls.setFixedWidth(28)
        b_pls.clicked.connect(lambda: self._resize_font(1))
        top.addWidget(b_min)
        top.addWidget(b_pls)

        end_btn = QPushButton("End")
        end_btn.setObjectName("accent")
        end_btn.setToolTip("Save transcript & return to normal Arvox")
        end_btn.clicked.connect(self.end_interview)
        top.addWidget(end_btn)
        root.addLayout(top)

        # Row 2: provider + fastest model selector
        pm = QHBoxLayout()
        pm.setSpacing(5)
        self.prov_pick = QComboBox()
        self.prov_pick.setToolTip("Connected AI provider")
        self.prov_pick.setMinimumWidth(115)
        provs = list(self.providers_fn() or [])
        self.prov_pick.addItems(provs or ["None"])
        want_p = self.ctx.get("provider") or (provs[0] if provs else "")
        if want_p and want_p in provs:
            self.prov_pick.setCurrentText(want_p)
        self.prov_pick.currentTextChanged.connect(self._fill_models)
        pm.addWidget(self.prov_pick)

        self.model_pick = QComboBox()
        self.model_pick.setToolTip("Fastest models listed first")
        self.model_pick.currentTextChanged.connect(self._model_changed)
        pm.addWidget(self.model_pick, 1)

        self.src_pick = QComboBox()
        self.src_pick.setToolTip("Audio source: Call audio captures interviewer even on headphones")
        self.src_pick.addItems(["Call", "Mic"])
        pm.addWidget(self.src_pick)

        self.len_pick = QComboBox()
        self.len_pick.setToolTip("Answer length: applies immediately to every answer")
        self.len_pick.addItems(copilot.LENGTHS)
        self.len_pick.setCurrentText(self.length)
        self.len_pick.currentTextChanged.connect(self._length_changed)
        pm.addWidget(self.len_pick)

        self.listen_btn = QPushButton("Listen")
        self.listen_btn.setToolTip("Start/stop listening (Ctrl+L)")
        self.listen_btn.clicked.connect(self._toggle_listen)
        pm.addWidget(self.listen_btn)

        self.screen_btn = QPushButton("Screen (S)")
        self.screen_btn.setToolTip("Read screen & answer immediately (press S)")
        self.screen_btn.clicked.connect(lambda: self._read_screen(force_answer=True))
        pm.addWidget(self.screen_btn)

        self.auto_cb = QCheckBox("Auto")
        self.auto_cb.setToolTip("Auto-answer heard questions & captured screens")
        self.auto_cb.setChecked(True)
        pm.addWidget(self.auto_cb)
        root.addLayout(pm)

        # Row 3: mode pills + Copy + History toggle
        modes_row = QHBoxLayout()
        modes_row.setSpacing(4)
        self.mode_btns = {}
        for m in copilot.MODES:
            b = QPushButton(m)
            if m == self.mode:
                b.setObjectName("activePill")
            b.clicked.connect(lambda _=False, mode=m: self._set_mode(mode, auto_ask=bool(self.last_q)))
            self.mode_btns[m] = b
            modes_row.addWidget(b)
        modes_row.addStretch()

        self.slim_btn = QPushButton("Slim")
        self.slim_btn.setToolTip("Compact 460px reading width (Ctrl+W)")
        self.slim_btn.clicked.connect(self._toggle_compact)
        modes_row.addWidget(self.slim_btn)

        self.read_btn = QPushButton("Read")
        self.read_btn.setToolTip("Teleprompter large-font mode (Ctrl+T)")
        self.read_btn.clicked.connect(self._toggle_teleprompter)
        modes_row.addWidget(self.read_btn)

        self.dim_btn = QPushButton("Dim")
        self.dim_btn.setObjectName("activePill")
        self.dim_btn.setToolTip("Auto-dim after 10s idle")
        self.dim_btn.clicked.connect(self._toggle_auto_dim)
        modes_row.addWidget(self.dim_btn)

        self.hist_btn = QPushButton("History")
        self.hist_btn.clicked.connect(self._toggle_hist)
        modes_row.addWidget(self.hist_btn)

        copy_btn = QPushButton("Copy")
        copy_btn.setToolTip("Copy answer")
        copy_btn.clicked.connect(self._copy_answer)
        modes_row.addWidget(copy_btn)

        clear_btn = QPushButton("Clear")
        clear_btn.setToolTip("Pause listening & clear screen/answer (Esc)")
        clear_btn.clicked.connect(self._panic_clear)
        modes_row.addWidget(clear_btn)
        root.addLayout(modes_row)

        # Optional collapsible history drawer
        self.q_list = QListWidget()
        self.q_list.setMaximumHeight(90)
        self.q_list.hide()
        self.q_list.itemClicked.connect(self._reask_item)
        root.addWidget(self.q_list)

        # Screenshot thumbnail preview bar (shown after pressing S / Screen)
        self.shot_bar = QWidget()
        srow = QHBoxLayout(self.shot_bar)
        srow.setContentsMargins(0, 0, 0, 0)
        srow.setSpacing(6)
        self.shot_img = QLabel()
        self.shot_img.setFixedSize(136, 76)
        self.shot_img.setStyleSheet(f"border: 1px solid {BORDER}; border-radius: 6px; background: {PANEL};")
        self.shot_img.setAlignment(Qt.AlignCenter)
        srow.addWidget(self.shot_img)
        self.shot_info = QLabel("Screenshot attached")
        self.shot_info.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        srow.addWidget(self.shot_info, 1)
        x_btn = QPushButton("Clear")
        x_btn.clicked.connect(self._clear_shot)
        srow.addWidget(x_btn)
        self.shot_bar.hide()
        root.addWidget(self.shot_bar)

        # Main answer area with compact question line
        self.q_lbl = QLabel("Q: —")
        self.q_lbl.setWordWrap(True)
        self.q_lbl.setStyleSheet(f"color: {MUTED}; font-size: 11px; padding: 0 2px;")
        root.addWidget(self.q_lbl)

        self.ans_box = QPlainTextEdit()
        self.ans_box.setReadOnly(True)
        self.ans_box.setTextInteractionFlags(Qt.NoTextInteraction)
        self.ans_box.setCursor(Qt.ArrowCursor)
        self.ans_box.viewport().setCursor(Qt.ArrowCursor)
        self.ans_box.setPlaceholderText("Answer appears here instantly. Click Listen, Screen, or type below.")
        self._apply_font()
        root.addWidget(self.ans_box, 1)

        # Bottom input row
        bot = QHBoxLayout()
        bot.setSpacing(5)
        self.inp = QLineEdit()
        self.inp.setCursor(Qt.ArrowCursor)
        self.inp.setPlaceholderText("Ask or paste question (Enter to answer)…")
        self.inp.returnPressed.connect(lambda: self._ask_now(self.inp.text()))
        bot.addWidget(self.inp, 1)
        self.ask_btn = QPushButton("Ask")
        self.ask_btn.setObjectName("accent")
        self.ask_btn.clicked.connect(lambda: self._ask_now(self.inp.text()))
        bot.addWidget(self.ask_btn)
        root.addLayout(bot)

        # Footer status + resize grip
        foot = QHBoxLayout()
        foot.setContentsMargins(2, 0, 0, 0)
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        foot.addWidget(self.status_lbl, 1)
        foot.addWidget(QSizeGrip(self))
        root.addLayout(foot)

        self._fill_models(self.prov_pick.currentText())

    def _scroll_answer(self, delta):
        self._touch_active()
        bar = self.ans_box.verticalScrollBar()
        bar.setValue(bar.value() + delta)

    def _bind_shortcuts(self):
        self._shortcuts = []
        bindings = [
            ("Up", lambda: self._scroll_answer(-54)),
            ("Down", lambda: self._scroll_answer(54)),
            ("PageUp", lambda: self._scroll_answer(-180)),
            ("PageDown", lambda: self._scroll_answer(180)),
            ("Ctrl+D", self._dock_top_center),
            ("Ctrl+W", self._toggle_compact),
            ("Ctrl+T", self._toggle_teleprompter),
            ("Ctrl+L", self._toggle_listen),
            ("Ctrl+H", self._toggle_private),
            ("Ctrl+[", lambda: self._step_opacity(-0.08)),
            ("Ctrl+]", lambda: self._step_opacity(0.08)),
            ("Escape", self._on_esc),
        ]
        for key, fn in bindings:
            sc = QShortcut(QKeySequence(key), self, fn)
            sc.setContext(Qt.ApplicationShortcut)
            self._shortcuts.append(sc)
        # Single-key 'S' captures screen and answers immediately (unless typing in the input box)
        self.s_key = QShortcut(QKeySequence("S"), self, self._on_s_key)
        self.s_key.setContext(Qt.WindowShortcut)
        self._shortcuts.append(self.s_key)
        self.inp.installEventFilter(self)

    def keyPressEvent(self, event):
        mods = event.modifiers()
        key = event.key()
        if mods & Qt.ControlModifier:
            if key == Qt.Key_D:
                self._dock_top_center(); event.accept(); return
            if key == Qt.Key_W:
                self._toggle_compact(); event.accept(); return
            if key == Qt.Key_T:
                self._toggle_teleprompter(); event.accept(); return
            if key == Qt.Key_L:
                self._toggle_listen(); event.accept(); return
            if key == Qt.Key_H:
                self._toggle_private(); event.accept(); return
            if key == Qt.Key_BracketLeft:
                self._step_opacity(-0.08); event.accept(); return
            if key == Qt.Key_BracketRight:
                self._step_opacity(0.08); event.accept(); return
        if key == Qt.Key_Escape:
            self._on_esc(); event.accept(); return
        super().keyPressEvent(event)

    def eventFilter(self, obj, event):
        if obj is getattr(self, "inp", None):
            et = event.type()
            if et == event.Type.FocusIn:
                self._touch_active()
                if hasattr(self, "s_key"):
                    self.s_key.setEnabled(False)
            elif et == event.Type.FocusOut and hasattr(self, "s_key"):
                self.s_key.setEnabled(True)
        return super().eventFilter(obj, event)

    def enterEvent(self, event):
        self.hovered = True
        self._touch_active()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovered = False
        self.last_active_at = time.time()
        super().leaveEvent(event)

    def _touch_active(self):
        self.last_active_at = time.time()
        if self.dim_active:
            self.dim_active = False
            self.setWindowOpacity(self.opacity)

    def _on_s_key(self):
        if not self.inp.hasFocus():
            self._touch_active()
            self._read_screen(force_answer=True)

    # ------------------------------------------------------------ window chrome
    def mousePressEvent(self, event):
        self._touch_active()
        if event.button() == Qt.LeftButton and event.position().y() < 38:
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.docked = False
            self.move(event.globalPosition().toPoint() - self.drag_pos)
            event.accept()

    def mouseReleaseEvent(self, _):
        self.drag_pos = None

    def _tick(self):
        s = int(time.time() - self.started_at)
        self.timer_lbl.setText(f"{s // 60:02d}:{s % 60:02d}")
        if self.auto_dim_on and not self.hovered and not self.busy and not self.inp.hasFocus():
            idle = time.time() - self.last_active_at
            if idle >= 10.0 and not self.dim_active:
                self.dim_active = True
                self.setWindowOpacity(max(0.42, round(self.opacity * 0.58, 2)))
        elif self.dim_active:
            self.dim_active = False
            self.setWindowOpacity(self.opacity)

    def _dock_top_center(self):
        scr = self.screen() or QApplication.primaryScreen()
        if not scr:
            return
        geo = scr.availableGeometry()
        x = geo.left() + (geo.width() - self.width()) // 2
        y = geo.top() + 8
        self.move(x, y)
        self.raise_()
        self.docked = True
        self._touch_active()
        self.set_status("Docked top-center under webcam (Ctrl+D)", True)

    def _toggle_compact(self):
        self._touch_active()
        if not self.compact_on:
            self.normal_size = (self.width(), self.height())
            self.compact_on = True
            self.resize(460, 360)
            self._set_btn_state(self.slim_btn, "Slim", "activePill")
            self.set_status("Compact reading width (460px · Ctrl+W)", True)
        else:
            self.compact_on = False
            self.resize(*self.normal_size)
            self._set_btn_state(self.slim_btn, "Slim", "")
            self.set_status("Normal width restored (Ctrl+W)", None)
        if self.docked:
            scr = self.screen() or QApplication.primaryScreen()
            if scr:
                geo = scr.availableGeometry()
                self.move(geo.left() + (geo.width() - self.width()) // 2, geo.top() + 8)

    def _toggle_auto_dim(self):
        self.auto_dim_on = not self.auto_dim_on
        self._set_btn_state(self.dim_btn, "Dim", "activePill" if self.auto_dim_on else "")
        if not self.auto_dim_on and self.dim_active:
            self.dim_active = False
            self.setWindowOpacity(self.opacity)
        else:
            self._touch_active()
        self.set_status("Auto-dim ON (fades after 10s idle)" if self.auto_dim_on else "Auto-dim OFF", True if self.auto_dim_on else None)

    def _toggle_teleprompter(self):
        self._touch_active()
        if not self.teleprompter_on:
            self.saved_font_pt = self.font_pt
            self.teleprompter_on = True
            self.font_pt = 16
            self._set_btn_state(self.read_btn, "Read", "activePill")
            self.set_status("Teleprompter reading mode ON (Ctrl+T)", True)
        else:
            self.teleprompter_on = False
            self.font_pt = self.saved_font_pt
            self._set_btn_state(self.read_btn, "Read", "")
            self.set_status("Normal font restored (Ctrl+T)", None)
        self._apply_font()

    def _apply_font(self):
        f = self.ans_box.font()
        f.setPointSize(self.font_pt)
        self.ans_box.setFont(f)
        doc = self.ans_box.document()
        cur = QTextCursor(doc)
        cur.select(QTextCursor.Document)
        fmt = QTextBlockFormat()
        fmt.setLineHeight(140 if self.teleprompter_on else 115, QTextBlockFormat.ProportionalHeight.value)
        cur.mergeBlockFormat(fmt)

    def _resize_font(self, delta):
        self._touch_active()
        self.font_pt = max(9, min(20, self.font_pt + delta))
        self._apply_font()

    def _step_opacity(self, delta):
        self._touch_active()
        self.opacity = max(0.30, min(1.0, round(self.opacity + delta, 2)))
        self.setWindowOpacity(self.opacity)
        self.op_lbl.setText(f"{int(round(self.opacity * 100))}%")
        self.set_status(f"Opacity: {int(round(self.opacity * 100))}%  (Ctrl+[ / Ctrl+])", None)

    def _toggle_private(self):
        self._touch_active()
        want = not self.private_on
        if not copilot.set_private_window(int(self.winId()), want):
            self.set_status("Screen-share privacy needs Windows 10 2004+ / Windows 11.", False)
            return
        self.private_on = want
        self._set_btn_state(self.priv_btn, "Hidden" if want else "Visible", "ok" if want else "")
        self.set_status("Hidden from screen capture." if want else "Visible in screen capture.", True)

    def _toggle_hist(self):
        self._touch_active()
        show = not self.q_list.isVisible()
        self.q_list.setVisible(show)
        self._set_btn_state(self.hist_btn, "History" if not show else "Hide hist", "activePill" if show else "")

    def _copy_answer(self):
        self._touch_active()
        txt = self.ans_box.toPlainText()
        if txt:
            QApplication.clipboard().setText(txt)
            self.set_status("Answer copied.", True)

    def _panic_clear(self):
        if self.listening:
            self.listening = False
            self.listen_stop.set()
            self._set_btn_state(self.listen_btn, "Listen", "")
        self.inp.clear()
        self.ans_box.clear()
        self.q_lbl.setText("Q: —")
        self.last_q = ""
        self._clear_shot()
        self._touch_active()
        self.set_status("Paused & cleared.", None)

    def _on_esc(self):
        if self.inp.hasFocus() and self.inp.text():
            self.inp.clear()
            return
        self._panic_clear()

    def _fill_models(self, provider):
        self.model_pick.blockSignals(True)
        self.model_pick.clear()
        models = ["Auto (fastest)"] + copilot.list_models_fast(self.router, provider if provider != "None" else "")
        self.model_pick.addItems(models)
        saved_m = self.ctx.get("model") or ""
        if saved_m and saved_m in models:
            self.model_pick.setCurrentText(saved_m)
        self.model_pick.blockSignals(False)
        self.ctx["provider"] = provider if provider != "None" else ""
        self.ctx["model"] = self.model_pick.currentText()

    def _model_changed(self, model):
        self.ctx["model"] = model
        try:
            copilot.save_context(self.ctx)
        except OSError:
            pass

    def _length_changed(self, length):
        if length not in copilot.LENGTHS:
            return
        self.length = length
        self.ctx["length"] = length
        try:
            copilot.save_context(self.ctx)
        except OSError:
            pass
        self._touch_active()
        self.set_status(f"Answer length: {length}", True)
        if self.last_q and not self.busy:
            self._ask_now(self.last_q, add_to_list=False)

    def set_status(self, text, good=None):
        color = GREEN if good else BAD if good is False else MUTED
        self.status_lbl.setText(text)
        self.status_lbl.setStyleSheet(f"color: {color}; font-size: 11px;")

    def _set_mode(self, mode, auto_ask=False):
        self.mode = mode
        for m, b in self.mode_btns.items():
            self._set_btn_state(b, m, "activePill" if m == mode else "")
        if auto_ask and self.last_q:
            self._ask_now(self.last_q, add_to_list=False)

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
    def _clear_shot(self):
        self.image_b64 = ""
        self.screen_text = ""
        self.shot_img.clear()
        self.shot_bar.hide()

    def _capture_shot_jpeg(self):
        """Capture the full primary screen via Qt and return (pixmap, base64_jpeg)."""
        scr = QApplication.primaryScreen()
        if not scr:
            return None, ""
        pix = scr.grabWindow(0)
        if pix.isNull():
            return None, ""
        if pix.width() > 1280:
            pix = pix.scaledToWidth(1280, Qt.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        pix.save(buf, "JPEG", 72)
        b64 = base64.b64encode(bytes(buf.data())).decode("ascii")
        buf.close()
        return pix, b64

    def _read_screen(self, force_answer=False):
        if self.busy:
            return
        self.set_status("Taking screenshot…")
        self.screen_btn.setEnabled(False)

        old_op = self.opacity
        self.setWindowOpacity(0.0)
        QApplication.processEvents()
        time.sleep(0.10)
        try:
            pix, b64 = self._capture_shot_jpeg()
        finally:
            self.setWindowOpacity(old_op)

        if pix is not None and b64:
            self.image_b64 = b64
            thumb = pix.scaled(self.shot_img.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.shot_img.setPixmap(thumb)
            self.shot_info.setText(f"Screenshot ready ({pix.width()}x{pix.height()})")
            self.shot_bar.show()

        def work():
            try:
                return copilot.read_screen_context()
            except Exception:
                return ""

        def done(txt):
            self.screen_btn.setEnabled(True)
            self.screen_text = txt if isinstance(txt, str) else ""
            if not self.image_b64 and not self.screen_text:
                self.set_status("Could not capture screen.", False)
                return
            do_ans = force_answer or self.auto_cb.isChecked()
            self.set_status("Screenshot captured. Answering…" if do_ans else "Screenshot captured.", True)
            if do_ans:
                self._ask_now("Read the question or problem on my screen and answer it directly.")

        self._later(work, done)

    def _toggle_listen(self):
        if self.listening:
            self.listening = False
            self.listen_stop.set()
            self._set_btn_state(self.listen_btn, "Listen", "")
            self.set_status("Stopped listening.", None)
            return

        self.listening = True
        self.listen_stop.clear()
        src = self.src_pick.currentText()
        self._set_btn_state(self.listen_btn, "Listening…", "ok")
        self.set_status("Listening to call audio (headphones/speakers)…" if src == "Call" else "Listening to mic…", True)

        def loop():
            while self.listening and not self.listen_stop.is_set():
                try:
                    use_call = (self.src_pick.currentText() == "Call")
                    rec = copilot.record_system_until_silence if use_call else copilot.record_until_silence
                    pcm = rec(
                        self.listen_stop,
                        on_speech=lambda: self.app.events.put(("call", lambda: self.set_status("Hearing speech…", True))),
                    )
                    if not pcm or self.listen_stop.is_set():
                        continue
                    self.app.events.put(("call", lambda: self.set_status("Transcribing…")))
                    text = copilot.transcribe_clip(self.router, self.providers_fn(), pcm, self.ctx.get("language", "English"))
                    if text and len(text.strip()) >= 2:
                        def on_text(t=text):
                            self.inp.setText(t)
                            self.q_lbl.setText(f"Q: {t[:110]}")
                            if self.auto_cb.isChecked():
                                self._ask_now(t)
                            else:
                                self._add_question(t)
                                self.set_status("Heard question. Press Enter to answer.", True)
                        self.app.events.put(("call", on_text))
                    else:
                        self.app.events.put(("call", lambda: self.set_status("Listening…", True)))
                except Exception as e:
                    msg = str(e)
                    self.app.events.put(("call", lambda m=msg: (self.ans_box.setPlainText(f"[Audio error] {m}"), self.set_status(f"Audio error: {m}", False))))
                    time.sleep(2.0)

        threading.Thread(target=loop, daemon=True).start()

    def _add_question(self, text):
        short = text if len(text) <= 72 else text[:69] + "…"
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
        img_b64 = self.image_b64
        order = self.providers_fn()
        sel_p = self.prov_pick.currentText()
        if sel_p == "None":
            sel_p = ""
        sel_m = self.model_pick.currentText()

        self.busy = True
        self.ask_btn.setEnabled(False)
        shown = q or f"[{mode}]"
        self.last_q = shown
        self.q_lbl.setText(f"Q: {shown[:110]}")
        self.set_status(f"Answering ({mode})…")
        if add_to_list:
            self._add_question(shown)

        t0 = time.time()
        first_tok = [None]

        def on_chunk(partial):
            if first_tok[0] is None:
                first_tok[0] = time.time() - t0
            def _show(txt=partial, ttft=first_tok[0]):
                if not self.busy:
                    return
                self.ans_box.setPlainText(txt)
                self._apply_font()
                self._touch_active()
                if ttft is not None:
                    self.set_status(f"Streaming… first word {ttft:.1f}s", True)
            self.app.events.put(("call", _show))

        def work():
            return copilot.ask(
                self.router, order, mode, q,
                ctx=self.ctx, screen_text=screen_text, history=list(self.history),
                provider=sel_p, model=sel_m, image_b64=img_b64, on_chunk=on_chunk,
            )

        def done(r):
            self.busy = False
            self.ask_btn.setEnabled(True)
            if isinstance(r, Exception):
                msg = str(r)
                self.ans_box.setPlainText(f"[Error] {msg}")
                self.set_status(msg, False)
                return
            text, used_p, used_m = r
            dt = time.time() - t0
            self.inp.clear()
            self.screen_text = ""
            self.ans_box.setPlainText(text)
            self._apply_font()
            self._touch_active()
            self.history.append({"role": "user", "content": shown})
            self.history.append({"role": "assistant", "content": text})
            self.transcript.append({"role": "Question", "mode": mode, "text": shown})
            self.transcript.append({"role": "Copilot", "mode": mode, "text": text})
            self.set_status(f"{used_p} · {used_m} · {dt:.1f}s", True)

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
