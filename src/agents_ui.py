# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The Agents pages of the Arvox window: Chat, Agents, Providers, Apps, Data sources, Logs and Engine.

Every page talks to the built-in agent engine (agents.py) on a background thread; answers come back to the window through
Arvox's own event queue, so the window never freezes. The engine starts when one of these pages is first opened (or when
"Keep agents running" is on), not before: Arvox stays light for people who only type by voice.

Safety, as everywhere in Arvox: deleting an agent asks first, actions an agent wants to take that need approval are shown in
Logs with Approve and Deny, and passwords or tokens for a data source are typed by the user into hidden fields, never shown."""
import json
import os
import threading
import time
import webbrowser

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

import agents
import apps
import auth
import auth_ui
import copilot
import copilot_ui

TABS = ["Chat", "Copilot", "Agents", "Providers", "Apps", "Jobs"]
DEFAULT_AGENT = "orchestrator"
SHOWN_AGENTS = ["orchestrator", "simple", "deep_research", "native_react", "monitor_operative", "morning_digest"]


screen_titles = auth_ui.screen_titles


def short(n):
    n = float(n or 0)
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.1f}k" if n >= 1e4 else f"{n:g}"


class Pages:
    def __init__(self, win, kit):
        self.w, self.k, self.app = win, kit, win.app
        self.agents_cache = {}
        self.dialog = None                                          # the Authorize window while it is open                                    # agent type -> an instance id in the engine
        self.history = []                                         # the chat, this run only
        self.busy = False

    # ------------------------------------------------------------ plumbing
    def later(self, work, done):
        """work() on a thread; done(result or Exception) back on the window's thread."""
        def run():
            try: r = work()
            except Exception as e: r = e
            self.app.events.put(("call", lambda: done(r)))
        threading.Thread(target=run, daemon=True).start()

    def model_for(self, provider):
        chosen = (self.app.cfg.get("agent_models") or {}).get(provider)
        if chosen: return chosen
        try: return self.app.router.models(provider, "chat")[0][0]
        except Exception: return "auto"

    def order(self):
        """The provider the user picked for agents first, then Arvox's own providers."""
        mine = self.app.cfg.get("agent_provider") or ""
        return ([mine] if mine else []) + [p for p in self.k.providers(self.app.cfg) if p != mine]

    def copilot_providers(self):
        """Return ALL actually connected providers (core + Agents) for Interview Copilot."""
        return copilot.connected_providers(self.app.router, self.app.cfg)

    def engine(self):
        """The engine, started if needed. Runs on a background thread. A new provider choice starts it again."""
        mine = self.app.cfg.get("agent_provider") or ""
        if agents.engine.running() and mine and agents.engine.provider != mine: agents.engine.stop(f"the provider for agents is now {mine}")
        return agents.engine.start(self.app.router, self.order(), self.model_for, wait=180)

    def state(self, text, good=None):
        k = self.k
        for t in self.states: t.setText(text); t.setStyleSheet(f"color: {k.GOOD if good else k.BAD if good is False else k.SOFT};")

    def ask(self, title, text):
        return QMessageBox.question(self.w, title, text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def card(self, title, sub=""):
        k = self.k; c = k.Card(); c.box.addWidget(k.label(title, 15, 800))
        if sub: c.box.addWidget(k.label(sub, 12, 400, k.SOFT, True))
        return c

    def page(self):
        p = QWidget(); col = QVBoxLayout(p); col.setContentsMargins(0, 0, 0, 0); col.setSpacing(7)
        st = self.k.label("", 12, 600, self.k.SOFT, True); col.addWidget(st); self.states.append(st)
        return p, col

    def field(self, hint, secret=False):
        f = QLineEdit(); f.setPlaceholderText(hint); f.setFont(self.k.font(13))
        if secret: f.setEchoMode(QLineEdit.Password)
        f.setStyleSheet(f"QLineEdit {{ background: {self.k.CREAM}; border: 1px solid {self.k.LINE}; border-radius: 10px; padding: 6px 9px; color: {self.k.INK}; }}")
        return f

    def text_box(self, h=180):
        t = QPlainTextEdit(); t.setReadOnly(True); t.setFont(self.k.font(13)); t.setMinimumHeight(h)
        t.setStyleSheet(f"QPlainTextEdit {{ background: {self.k.CREAM}; border: 1px solid {self.k.LINE}; border-radius: 12px; padding: 6px; color: {self.k.INK}; }}")
        return t

    def clear(self, box):
        while box.count():
            it = box.takeAt(0)
            w = it.widget()
            if w: w.hide(); w.setParent(None); w.deleteLater()                  # gone now, not after the next paint
            elif it.layout(): self.clear(it.layout())

    def build(self):
        self.states = []
        return [self.chat_page(), self.copilot_page(), self.agents_page(), self.providers_page(), self.apps_page(), self.jobs_page()]

    def shown(self, name):
        """A page came into view: its numbers are fetched again (the engine is started first if needed)."""
        if name == "Providers": self.fill_providers(); return                  # keys and providers need no engine
        if name == "Apps": self.fill_apps(); return                            # websites need no engine; data apps start it on Connect
        if name == "Copilot": self.load_copilot(); return                      # uses Arvox's own AI router, needs no engine
        if name == "Jobs": self.fill_jobs(); return                            # Job Outreach uses Arvox's own AI router, needs no engine
        if not agents.installed(): self.state("The agent engine is not part of this Arvox build.", False); return
        if not agents.engine.running(): self.state("Starting the agent engine\u2026 (the first time can take half a minute)")
        fetch = {"Agents": self.load_agents, "Data sources": self.load_data, "Logs": self.load_logs, "Engine": self.load_engine}.get(name)
        self.later(self.engine, lambda r: self.ready(r, fetch))

    def ready(self, r, then):
        if isinstance(r, Exception): self.state(str(r), False); return
        self.state(f"Agents ready \u00b7 {agents.engine.provider} \u00b7 {agents.engine.model}", True)
        if then: then()

    # ------------------------------------------------------------ Chat
    def chat_page(self):
        k = self.k; p, col = self.page()
        c = self.card("Chat with your agents", "They can use tools, memory and the web. Actions that need your OK show up in Logs.")
        row = QHBoxLayout(); row.addWidget(k.label("Agent", 13, 600)); self.agent_pick = k.Combo(); self.agent_pick.addItems(SHOWN_AGENTS)
        row.addWidget(self.agent_pick, 1); c.box.addLayout(row)
        self.chat_view = self.text_box(240); c.box.addWidget(self.chat_view)
        row = QHBoxLayout(); self.chat_in = self.field("Ask anything, or give a task"); self.chat_in.returnPressed.connect(self.send)
        row.addWidget(self.chat_in, 1); row.addWidget(k.button("Send", "soft", self.send)); c.box.addLayout(row)
        row = QHBoxLayout(); row.addWidget(k.button("New chat", "link", self.new_chat)); row.addStretch(); c.box.addLayout(row)
        col.addWidget(c); return p

    def new_chat(self): self.history.clear(); self.chat_view.setPlainText("")

    # ------------------------------------------------------------ Copilot
    def _cp_group(self, title, widget, right=None, extra_bottom=0):
        wrap = QWidget()
        col = QVBoxLayout(wrap)
        col.setContentsMargins(0, 0, 0, extra_bottom)
        col.setSpacing(8)
        head = QHBoxLayout(); head.setContentsMargins(2, 0, 2, 0); head.setSpacing(8)
        lbl = self.k.label(title, 12, 700, self.k.SOFT)
        lbl.setFixedHeight(18)
        head.addWidget(lbl)
        head.addStretch()
        if right is not None:
            head.addWidget(right)
        col.addLayout(head)
        col.addWidget(widget)
        wrap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        wh = 18 + 8 + max(widget.minimumHeight(), widget.height(), widget.sizeHint().height()) + extra_bottom
        wrap.setFixedHeight(wh)
        return wrap

    def _cp_box(self, placeholder, height):
        """Crisp rounded frame holding a borderless QPlainTextEdit so borders never clip."""
        k = self.k
        frame = QFrame()
        frame.setObjectName("cpBox")
        frame.setFixedHeight(height)
        frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        idle_css = f"#cpBox {{ background: {k.CREAM}; border: 1px solid #E2D5C5; border-radius: 12px; }}"
        focus_css = f"#cpBox {{ background: #FFFFFF; border: 1.5px solid {k.CORAL}; border-radius: 12px; }}"
        frame.setStyleSheet(idle_css)

        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 10, 8, 10)
        lay.setSpacing(0)

        edit = QPlainTextEdit()
        edit.setFrameShape(QFrame.NoFrame)
        edit.setPlaceholderText(placeholder)
        edit.setFont(k.font(13))
        edit.setStyleSheet(
            f"QPlainTextEdit {{ background: transparent; border: none; color: {k.INK}; padding: 0px; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 7px; margin: 2px 0; }}"
            f"QScrollBar::handle:vertical {{ background: #D7C7B4; border-radius: 3px; min-height: 24px; }}"
            f"QScrollBar::handle:vertical:hover {{ background: #C2AD95; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ height: 0; background: none; }}"
        )
        lay.addWidget(edit)

        class _FocusGlow(QObject):
            def eventFilter(self, obj, ev):
                t = ev.type()
                if t == QEvent.FocusIn:
                    frame.setStyleSheet(focus_css)
                elif t == QEvent.FocusOut:
                    frame.setStyleSheet(idle_css)
                return False

        filt = _FocusGlow(frame)
        edit.installEventFilter(filt)
        frame._focus_filter = filt
        return frame, edit

    def _cp_line(self, placeholder):
        k = self.k
        f = self.field(placeholder)
        f.setFont(k.font(13))
        f.setFixedHeight(44)
        f.setStyleSheet(
            f"QLineEdit {{ background: {k.CREAM}; border: 1px solid #E2D5C5; border-radius: 11px; "
            f"padding: 0 12px; color: {k.INK}; }}"
            f"QLineEdit:focus {{ border: 1.5px solid {k.CORAL}; background: #FFFFFF; }}"
        )
        return f

    def _cp_lock_card(self, card, min_h):
        """Force real minimum height so arvox.py fit() never squashes Copilot cards."""
        card.setMinimumHeight(min_h)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

    def _cp_update_count(self):
        if not hasattr(self, "cp_resume_meta"): return
        n = len(self.cp_resume.toPlainText().strip())
        self.cp_resume_meta.setText(f"{n:,} chars" if n else "Empty")

    def copilot_page(self):
        k = self.k; p, col = self.page()
        col.setSpacing(16)
        self.cp_win = None; self.cp_sessions = []

        # Card 1: Interview Setup
        c1 = self.card("Interview Setup", "Choose your role, language, provider and fastest model.")
        c1.box.setContentsMargins(20, 18, 20, 20)
        c1.box.setSpacing(14)

        r1 = QHBoxLayout(); r1.setSpacing(14)
        self.cp_role = self._cp_line("e.g. Full Stack Developer")
        self.cp_company = self._cp_line("Optional")
        r1.addWidget(self._cp_group("Role", self.cp_role), 1)
        r1.addWidget(self._cp_group("Company", self.cp_company), 1)
        c1.box.addLayout(r1)

        r2 = QHBoxLayout(); r2.setSpacing(14)
        self.cp_type = k.Combo(); self.cp_type.addItems(copilot.INTERVIEW_TYPES); self.cp_type.setFixedHeight(40)
        self.cp_lang = k.Combo(); self.cp_lang.addItems(copilot.LANGUAGES); self.cp_lang.setFixedHeight(40)
        r2.addWidget(self._cp_group("Interview type", self.cp_type), 1)
        r2.addWidget(self._cp_group("Language", self.cp_lang), 1)
        c1.box.addLayout(r2)

        r3 = QHBoxLayout(); r3.setSpacing(14)
        self.cp_prov = k.Combo(); self.cp_prov.currentTextChanged.connect(self._cp_fill_models); self.cp_prov.setFixedHeight(40)
        self.cp_model = k.Combo(); self.cp_model.setFixedHeight(40)
        r3.addWidget(self._cp_group("Provider", self.cp_prov), 1)
        r3.addWidget(self._cp_group("Model (fastest first)", self.cp_model), 1)
        c1.box.addLayout(r3)
        self._cp_lock_card(c1, 344)
        col.addWidget(c1)

        # Card 2: Resume & Context (large framed editors, generous spacing, locked height)
        c2 = self.card("Resume & Context", "Upload a PDF or paste text. Saved locally on this PC.")
        c2.box.setContentsMargins(20, 18, 20, 20)
        c2.box.setSpacing(18)

        res_meta_wrap = QWidget()
        res_meta_row = QHBoxLayout(res_meta_wrap); res_meta_row.setContentsMargins(0, 0, 0, 0); res_meta_row.setSpacing(8)
        self.cp_resume_meta = k.label("Empty", 11, 600, k.SOFT)
        clr_btn = k.button("Clear", "link", self._cp_clear_resume, px=11, w=600)
        res_meta_row.addWidget(self.cp_resume_meta)
        res_meta_row.addWidget(clr_btn)

        # Uploaded resume file card (shows attached PDF/txt right inside Resume section)
        self.cp_resume_file = ""; self.cp_resume_size = ""; self.cp_uploading = False
        self.cp_file_card = QFrame()
        self.cp_file_card.setObjectName("cpFileCard")
        self.cp_file_card.setFixedHeight(50)
        self.cp_file_card.setStyleSheet("#cpFileCard { background: #FFF7F0; border: 1px solid #EBD7C5; border-radius: 10px; }")
        fc_row = QHBoxLayout(self.cp_file_card); fc_row.setContentsMargins(12, 6, 12, 6); fc_row.setSpacing(10)
        fc_info = QVBoxLayout(); fc_info.setSpacing(1)
        self.cp_file_name_lbl = k.label("", 12, 700, k.INK)
        self.cp_file_sub_lbl = k.label("", 11, 400, k.SOFT)
        fc_info.addWidget(self.cp_file_name_lbl)
        fc_info.addWidget(self.cp_file_sub_lbl)
        fc_row.addLayout(fc_info, 1)
        self.cp_file_badge = k.label("Ready", 11, 700, k.GOOD)
        self.cp_file_badge.setStyleSheet(f"color: {k.GOOD}; background: #EDF7F0; border: 1px solid #C6E3CE; border-radius: 8px; padding: 2px 8px;")
        fc_row.addWidget(self.cp_file_badge)
        fc_row.addWidget(k.button("Replace", "link", self.cp_load_file, px=11, w=600))
        self.cp_file_card.hide()
        c2.box.addWidget(self.cp_file_card)

        # Uploading progress animation strip
        self.cp_upload_wrap = QWidget()
        self.cp_upload_wrap.setFixedHeight(36)
        uw = QVBoxLayout(self.cp_upload_wrap); uw.setContentsMargins(2, 0, 2, 0); uw.setSpacing(5)
        self.cp_upload_lbl = k.label("", 11, 600, k.CORAL)
        self.cp_upload_bar = QProgressBar()
        self.cp_upload_bar.setRange(0, 100); self.cp_upload_bar.setValue(0); self.cp_upload_bar.setTextVisible(False)
        self.cp_upload_bar.setFixedHeight(6)
        self.cp_upload_bar.setStyleSheet(
            f"QProgressBar {{ background: #F2E6D9; border: none; border-radius: 3px; }}"
            f"QProgressBar::chunk {{ background: {k.CORAL}; border-radius: 3px; }}"
        )
        uw.addWidget(self.cp_upload_lbl)
        uw.addWidget(self.cp_upload_bar)
        self.cp_upload_wrap.hide()
        c2.box.addWidget(self.cp_upload_wrap)

        self.cp_anim_timer = QTimer(c2)
        self.cp_anim_timer.setInterval(40)
        self.cp_anim_timer.timeout.connect(self._cp_anim_tick)
        self.cp_anim_pct = 0
        self.cp_anim_target = 0
        self.cp_anim_name = ""

        resume_frame, self.cp_resume = self._cp_box("Paste your resume text here, or click Upload PDF / txt below", 196)
        self.cp_resume.textChanged.connect(self._cp_update_count)
        c2.box.addWidget(self._cp_group("Resume", resume_frame, right=res_meta_wrap))

        notes_frame, self.cp_notes = self._cp_box("Paste job description, key requirements, or meeting notes (optional)", 140)
        c2.box.addWidget(self._cp_group("Job description / notes", notes_frame))

        self.cp_extra = self._cp_line("e.g. keep answers crisp and under 45 seconds")
        c2.box.addWidget(self._cp_group("Extra instructions", self.cp_extra))

        row = QHBoxLayout(); row.setContentsMargins(0, 6, 0, 0); row.setSpacing(12)
        self.cp_upload_btn = QPushButton("Upload PDF / txt")
        self.cp_upload_btn.setFont(k.font(12, 600)); self.cp_upload_btn.setCursor(Qt.PointingHandCursor); self.cp_upload_btn.setFixedHeight(40)
        self.cp_upload_btn.setStyleSheet(
            f"QPushButton {{ background: #FFF8F2; border: 1px solid #E2D5C5; border-radius: 10px; "
            f"padding: 0 16px; color: {k.INK}; }}"
            f"QPushButton:hover {{ background: #FFF0E4; border-color: #D8B99B; }}"
            f"QPushButton:disabled {{ color: {k.SOFT}; background: #FAF4EE; }}"
        )
        self.cp_upload_btn.clicked.connect(self.cp_load_file)
        row.addWidget(self.cp_upload_btn)

        save_btn = k.button("Save setup", "link", self.cp_save, px=12, w=600)
        save_btn.setFixedHeight(40)
        row.addWidget(save_btn)
        row.addStretch()

        start_btn = QPushButton("Start Interview")
        start_btn.setFont(k.font(13, 700)); start_btn.setCursor(Qt.PointingHandCursor); start_btn.setFixedHeight(42)
        start_btn.setStyleSheet(
            f"QPushButton {{ background: {k.CORAL}; border: none; border-radius: 12px; "
            f"padding: 0 22px; color: #FFFFFF; }}"
            f"QPushButton:hover {{ background: #D8622E; }}"
            f"QPushButton:pressed {{ background: #C25322; }}"
        )
        start_btn.clicked.connect(self.cp_start)
        row.addWidget(start_btn)
        c2.box.addLayout(row)
        self.cp_c2 = c2
        self._cp_lock_card(c2, 676)
        col.addWidget(c2)

        # Card 3: Past interviews
        c3 = self.card("Past interviews", "Saved locally when you end an interview.")
        c3.box.setContentsMargins(20, 18, 20, 20)
        c3.box.setSpacing(10)
        self.cp_hist_rows = QVBoxLayout(); self.cp_hist_rows.setSpacing(10)
        c3.box.addLayout(self.cp_hist_rows)
        self.cp_hist_card = c3
        self._cp_lock_card(c3, 140)
        col.addWidget(c3)
        col.addSpacing(84)  # clear space above the floating mic pill when scrolled
        return p

    def _cp_sync_c2_height(self):
        if not hasattr(self, "cp_c2"): return
        extra = 0
        if hasattr(self, "cp_file_card") and not self.cp_file_card.isHidden(): extra += 68
        if hasattr(self, "cp_upload_wrap") and not self.cp_upload_wrap.isHidden(): extra += 54
        self._cp_lock_card(self.cp_c2, 676 + extra)
        QTimer.singleShot(0, self.w.fit)

    def _cp_show_file_card(self, name, size_text="", chars=0):
        self.cp_resume_file = name or ""
        self.cp_resume_size = size_text or ""
        if not name:
            self.cp_file_card.hide()
            self._cp_sync_c2_height()
            return
        short = name if len(name) <= 34 else name[:31] + "…"
        self.cp_file_name_lbl.setText(short)
        meta = [x for x in (size_text, f"{chars:,} chars" if chars else "") if x]
        self.cp_file_sub_lbl.setText("  ·  ".join(meta) or "Saved locally on this PC")
        self.cp_file_card.show()
        self._cp_sync_c2_height()

    def _cp_clear_resume(self):
        self.cp_resume.clear()
        self._cp_show_file_card("", "", 0)
        self._cp_update_count()
        self.cp_save()

    def _cp_anim_tick(self):
        if self.cp_anim_pct < self.cp_anim_target:
            step = max(2, int((self.cp_anim_target - self.cp_anim_pct) / 4))
            self.cp_anim_pct = min(self.cp_anim_target, self.cp_anim_pct + step)
            self.cp_upload_bar.setValue(self.cp_anim_pct)
            if self.cp_anim_pct < 45:
                self.cp_upload_lbl.setText(f"Reading {self.cp_anim_name}… {self.cp_anim_pct}%")
            elif self.cp_anim_pct < 92:
                self.cp_upload_lbl.setText(f"Extracting text from {self.cp_anim_name}… {self.cp_anim_pct}%")
            else:
                self.cp_upload_lbl.setText(f"Loaded {self.cp_anim_name} (100%)")
        elif self.cp_anim_pct >= 100:
            self.cp_anim_timer.stop()

    def _cp_ctx(self):
        prov = self.cp_prov.currentText()
        return {
            "role": self.cp_role.text().strip(),
            "company": self.cp_company.text().strip(),
            "interview_type": self.cp_type.currentText(),
            "language": self.cp_lang.currentText(),
            "provider": "" if prov == "None" else prov,
            "model": self.cp_model.currentText(),
            "extra": self.cp_extra.text().strip(),
            "resume": self.cp_resume.toPlainText(),
            "resume_file": getattr(self, "cp_resume_file", ""),
            "resume_size": getattr(self, "cp_resume_size", ""),
            "notes": self.cp_notes.toPlainText(),
        }

    def _cp_fill_models(self, provider, want_model=""):
        self.cp_model.blockSignals(True); self.cp_model.clear()
        models = ["Auto (fastest)"] + copilot.list_models_fast(self.app.router, "" if provider == "None" else provider)
        self.cp_model.addItems(models)
        if want_model and want_model in models:
            self.cp_model.setCurrentText(want_model)
        self.cp_model.blockSignals(False)

    def load_copilot(self):
        ctx = copilot.load_context()
        if not self.cp_role.text(): self.cp_role.setText(ctx["role"])
        if not self.cp_company.text(): self.cp_company.setText(ctx["company"])
        if not self.cp_extra.text(): self.cp_extra.setText(ctx["extra"])
        if not self.cp_resume.toPlainText(): self.cp_resume.setPlainText(ctx["resume"])
        if not self.cp_notes.toPlainText(): self.cp_notes.setPlainText(ctx["notes"])
        if ctx.get("resume_file"):
            self._cp_show_file_card(ctx["resume_file"], ctx.get("resume_size", ""), len(ctx.get("resume", "").strip()))
        else:
            self._cp_sync_c2_height()
        self._cp_update_count()
        self.cp_type.setCurrentText(ctx["interview_type"])
        self.cp_lang.setCurrentText(ctx["language"])
        order = self.copilot_providers()
        self.cp_prov.blockSignals(True); self.cp_prov.clear()
        self.cp_prov.addItems(order or ["None"])
        pick_p = ctx.get("provider") if ctx.get("provider") in order else (order[0] if order else "None")
        self.cp_prov.setCurrentText(pick_p); self.cp_prov.blockSignals(False)
        self._cp_fill_models(pick_p, ctx.get("model", ""))
        self.fill_cp_history()
        self.state(f"Ready for interview ({len(order)} connected: {', '.join(order[:3])}{'…' if len(order) > 3 else ''})" if order else "Add an AI key on Set up or Providers first.", bool(order))

    def cp_load_file(self):
        if getattr(self, "cp_uploading", False): return
        path, _ = QFileDialog.getOpenFileName(self.w, "Load resume or notes", "", "Resume files (*.pdf *.txt *.md);;All files (*.*)")
        if not path: return
        name = os.path.basename(path)
        try:
            sz = os.path.getsize(path)
            size_text = f"{sz / 1024:.0f} KB" if sz >= 1024 else f"{sz} B"
        except OSError:
            size_text = ""

        # Start smooth uploading animation on background thread
        self.cp_uploading = True
        self.cp_upload_btn.setEnabled(False)
        self.cp_upload_btn.setText("Uploading…")
        self.cp_anim_name = name
        self.cp_anim_pct = 8
        self.cp_anim_target = 86
        self.cp_upload_bar.setValue(8)
        self.cp_upload_lbl.setText(f"Reading {name}… 8%")
        self.cp_upload_wrap.show()
        self._cp_sync_c2_height()
        self.cp_anim_timer.start()

        def work():
            t0 = time.time()
            if path.lower().endswith(".pdf"):
                text = copilot.extract_pdf_text(path, 14000)
            else:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    text = f.read(14000)
            # Keep animation visible long enough to feel smooth and deliberate
            wait = 0.65 - (time.time() - t0)
            if wait > 0: time.sleep(wait)
            return text

        def done(res):
            self.cp_uploading = False
            self.cp_upload_btn.setEnabled(True)
            self.cp_upload_btn.setText("Upload PDF / txt")
            if isinstance(res, Exception) or not res:
                self.cp_anim_timer.stop()
                self.cp_upload_wrap.hide()
                self._cp_sync_c2_height()
                if isinstance(res, Exception):
                    self.state(f"Could not read file: {res}", False)
                else:
                    self.state("Could not extract text from PDF (scanned image PDF?). Paste text instead.", False)
                return
            self.cp_anim_target = 100
            self.cp_anim_pct = 100
            self.cp_upload_bar.setValue(100)
            self.cp_upload_lbl.setText(f"Loaded {name} ({len(res.strip()):,} chars)")
            self.cp_resume.setPlainText(res)
            self._cp_show_file_card(name, size_text, len(res.strip()))
            self.cp_save()
            self.state(f"Resume uploaded: {name}", True)
            QTimer.singleShot(1100, lambda: (self.cp_upload_wrap.hide(), self._cp_sync_c2_height()) if not getattr(self, "cp_uploading", False) else None)

        self.later(work, done)

    def cp_save(self):
        try:
            copilot.save_context(self._cp_ctx())
            self.state("Interview setup saved on this PC.", True)
        except OSError as e:
            self.state(f"Could not save setup: {e}", False)

    def cp_start(self):
        order = self.copilot_providers()
        if not order:
            self.state("Add an AI key on Set up or Providers first.", False); return
        self.cp_save()
        if self.cp_win is not None:
            try:
                self.cp_win.show(); self.cp_win.raise_(); self.cp_win.activateWindow(); return
            except RuntimeError:
                self.cp_win = None
        ctx = self._cp_ctx()
        self.app.interview_mode = True
        if getattr(self.app, "pill", None): self.app.pill.hide()
        self.w.hide()
        def ended(saved_path):
            self.cp_win = None
            self.app.interview_mode = False
            if getattr(self.app, "pill", None): self.app.pill.show()
            self.w.show(); self.w.raise_(); self.w.activateWindow()
            self.fill_cp_history()
            self.state("Interview ended & transcript saved." if saved_path else "Interview ended. Back to normal Arvox.", True)
        self.cp_win = copilot_ui.InterviewWindow(self.app, self.app.router, self.copilot_providers, ctx, on_close=ended)
        self.cp_win.show(); self.cp_win.raise_(); self.cp_win.activateWindow()

    def fill_cp_history(self):
        k = self.k; self.clear(self.cp_hist_rows)
        sessions = copilot.list_sessions()
        if not sessions:
            self.cp_hist_rows.addWidget(k.label("No saved interviews yet.", 12, 400, k.SOFT))
            if hasattr(self, "cp_hist_card"): self._cp_lock_card(self.cp_hist_card, 140)
            QTimer.singleShot(0, self.w.fit)
            return
        shown = sessions[:8]
        for s in shown:
            role = s.get("role") or "Interview"
            comp = f" · {s['company']}" if s.get("company") else ""
            when = (s.get("created_at") or "").replace("T", " ")[:10]
            short_role = role if len(role) <= 24 else role[:21] + "…"
            item = QFrame()
            item.setObjectName("cpHistRow")
            item.setFixedHeight(54)
            item.setStyleSheet("#cpHistRow { background: #FFFBF6; border: 1px solid #EFE4D7; border-radius: 10px; }")
            row = QHBoxLayout(item); row.setContentsMargins(12, 8, 12, 8); row.setSpacing(8)
            info = QVBoxLayout(); info.setSpacing(2)
            info.addWidget(k.label(f"{short_role}{comp}", 12, 700, k.INK))
            info.addWidget(k.label(when, 11, 400, k.SOFT))
            row.addLayout(info, 1)
            row.addWidget(k.button("View", "link", lambda d=s: QMessageBox.information(self.w, role, copilot.format_session(d)), px=12, w=600))
            row.addWidget(k.button("Copy", "link", lambda d=s: (QApplication.clipboard().setText(copilot.format_session(d)), self.state("Transcript copied.", True)), px=12, w=600))
            row.addWidget(k.button("Delete", "link", lambda p=s["path"]: (copilot.delete_session(p), self.fill_cp_history()), px=12, w=600))
            self.cp_hist_rows.addWidget(item)
        if hasattr(self, "cp_hist_card"):
            self._cp_lock_card(self.cp_hist_card, 108 + len(shown) * 64)
        QTimer.singleShot(0, self.w.fit)

    def say(self, who, text):
        self.chat_view.appendPlainText(f"{who}: {text}\n"); self.chat_view.verticalScrollBar().setValue(self.chat_view.verticalScrollBar().maximum())

    def send(self, text=None):
        text = (text if isinstance(text, str) else self.chat_in.text()).strip()
        if not text or self.busy: return
        self.chat_in.clear(); self.say("You", text); self.busy = True; agent = self.agent_pick.currentText()
        self.history.append({"role": "user", "content": text})

        def work():
            self.engine()
            if agent == DEFAULT_AGENT: return agents.engine.chat(self.history[-20:], agents.engine.model)
            aid = self.agents_cache.get(agent)
            if not aid:
                aid = agents.engine.post("/v1/agents", {"agent_type": agent}).get("agent_id") or agents.engine.post("/v1/agents", {"agent_type": agent}).get("id")
                self.agents_cache[agent] = aid
            out = agents.engine.post(f"/v1/agents/{aid}/message", {"message": text}, timeout=600)
            return out.get("content") or out.get("response") or json.dumps(out)[:2000]

        def done(r):
            self.busy = False
            if isinstance(r, Exception): self.say("Arvox", f"[{r}]"); return
            self.history.append({"role": "assistant", "content": r}); self.say(agent, r)
        self.say("\u2026", "thinking"); self.later(work, done)

    # ------------------------------------------------------------ Agents
    def agents_page(self):
        k = self.k; p, col = self.page()
        c = self.card("New agent", "From a ready template. It runs on its schedule while the engine runs.")
        self.template_pick = k.Combo(); c.box.addWidget(self.template_pick)
        self.template_note = k.label("", 12, 400, k.SOFT, True); c.box.addWidget(self.template_note)
        self.template_pick.currentIndexChanged.connect(self.template_changed)
        row = QHBoxLayout(); self.agent_name = self.field("Name, like Morning helper"); row.addWidget(self.agent_name, 1)
        row.addWidget(k.button("Create", "soft", self.create_agent)); c.box.addLayout(row); col.addWidget(c)
        self.agent_list = self.card("Your agents"); self.agent_rows = QVBoxLayout(); self.agent_list.box.addLayout(self.agent_rows); col.addWidget(self.agent_list)
        self.templates = []; return p

    def template_changed(self, i):
        t = self.templates[i] if 0 <= i < len(self.templates) else None
        self.template_note.setText((t.get("description") or "") if t else "")

    def load_agents(self):
        def work(): return agents.engine.get("/v1/templates"), agents.engine.get("/v1/managed-agents")

        def done(r):
            if isinstance(r, Exception): self.state(str(r), False); return
            self.templates = r[0].get("templates", [])
            self.template_pick.blockSignals(True); self.template_pick.clear()
            self.template_pick.addItems([t.get("name", t.get("id", "?")) for t in self.templates]); self.template_pick.blockSignals(False); self.template_changed(0)
            self.fill_agents(r[1].get("agents", []))
        self.later(work, done)

    def fill_agents(self, agents):
        k = self.k; self.clear(self.agent_rows)
        if not agents: self.agent_rows.addWidget(k.label("No agents yet. Create one above.", 13, 400, k.SOFT)); return
        for a in agents:
            aid, name, status = a.get("id") or a.get("agent_id"), a.get("name", "?"), a.get("status", "")
            row = QHBoxLayout(); row.addWidget(k.label(f"{name}  \u00b7  {status}", 13, 600), 1)
            row.addWidget(k.button("Run", "link", lambda aid=aid: self.agent_do(aid, "run")))
            paused = status in ("paused", "stopped")
            row.addWidget(k.button("Resume" if paused else "Pause", "link", lambda aid=aid, p=paused: self.agent_do(aid, "resume" if p else "pause")))
            row.addWidget(k.button("Task", "link", lambda aid=aid, name=name: self.agent_task(aid, name)))
            row.addWidget(k.button("Delete", "link", lambda aid=aid, name=name: self.agent_delete(aid, name)))
            self.agent_rows.addLayout(row)

    def create_agent(self):
        i = self.template_pick.currentIndex()
        if not (0 <= i < len(self.templates)): return
        t = self.templates[i]; name = self.agent_name.text().strip() or t.get("name", "Agent")

        def work(): return agents.engine.post("/v1/managed-agents", {"name": name, "agent_type": t.get("agent_type", "monitor_operative"), "template_id": t.get("id")})
        self.agent_name.clear(); self.later(work, lambda r: self.state(str(r), False) if isinstance(r, Exception) else self.load_agents())

    def agent_do(self, aid, what):
        self.later(lambda: agents.engine.post(f"/v1/managed-agents/{aid}/{what}"), lambda r: self.state(str(r), False) if isinstance(r, Exception) else self.load_agents())

    def agent_task(self, aid, name):
        text, ok = QInputDialog.getText(self.w, f"Task for {name}", "What should it do?")
        if ok and text.strip(): self.later(lambda: agents.engine.post(f"/v1/managed-agents/{aid}/messages", {"content": text.strip()}), lambda r: self.state(str(r), False) if isinstance(r, Exception) else self.state(f"Sent to {name}", True))

    def agent_delete(self, aid, name):
        if not self.ask("Delete agent", f"Delete \u201c{name}\u201d and its schedule? This cannot be undone."): return
        self.later(lambda: agents.engine.call("DELETE", f"/v1/managed-agents/{aid}"), lambda r: self.state(str(r), False) if isinstance(r, Exception) else self.load_agents())

    # ------------------------------------------------------------ Providers
    def providers_page(self):
        k = self.k; p, col = self.page()
        c = self.card("Active for agents", "Arvox uses your connected provider below. Keys stay safe in Windows' vault on this PC.")
        self.active_lbl = k.label("", 13, 700, k.CORAL, True); c.box.addWidget(self.active_lbl)
        row = QHBoxLayout(); row.setSpacing(6)
        row.addWidget(k.label("Model", 13, 600))
        self.model_pick = k.Combo(); self.model_pick.currentTextChanged.connect(self.model_changed)
        row.addWidget(self.model_pick, 1)
        c.box.addLayout(row)
        self.model_note = k.label("", 12, 400, k.SOFT, True); c.box.addWidget(self.model_note)
        col.addWidget(c)

        c = self.card("Add or switch provider")
        self.prov_search = self.field("Search provider (e.g. Groq, OpenAI, Ollama)")
        self.prov_search.setAccessibleName("Search AI providers")
        self.prov_search.textChanged.connect(lambda: self.fill_providers(refit=False))
        c.box.addWidget(self.prov_search)
        frow = QHBoxLayout(); frow.setSpacing(6)
        self.prov_filter = "all"; self.prov_filter_btns = {}
        for fid, label in (("all", "All"), ("connected", "Connected"), ("local", "On this PC")):
            b = k.button(label, "soft" if fid == "all" else "link", lambda f=fid: self.set_prov_filter(f))
            self.prov_filter_btns[fid] = b; frow.addWidget(b)
        frow.addStretch(); c.box.addLayout(frow)
        self.prov_rows = QVBoxLayout(); self.prov_rows.setSpacing(6); c.box.addLayout(self.prov_rows)
        col.addWidget(c)
        self.models_of = {}; return p

    def set_prov_filter(self, fid):
        self.prov_filter = fid
        for k_id, b in self.prov_filter_btns.items():
            b.setObjectName("soft" if k_id == fid else "link")
            b.style().unpolish(b); b.style().polish(b)
        self.fill_providers()

    def fill_providers(self, refit=True):
        k = self.k; self.clear(self.prov_rows); cfg = self.app.cfg; mine = cfg.get("agent_provider") or ""
        q = self.prov_search.text().strip().lower() if hasattr(self, "prov_search") else ""
        flt = getattr(self, "prov_filter", "all")
        self.active_lbl.setText(f"Using: {mine}" if mine else "Using: same provider as the first page")
        self.state(f"Agents use: {mine or 'the provider on the first page'}", True if mine else None)

        ready_list, other_list = [], []
        for name in agents.NAMES:
            url, keys, kind = agents.INFO[name]
            has = bool(k.get_key(name)); ready = has or not agents.needs_key(name)
            if flt == "connected" and not ready: continue
            if flt == "local" and kind != "local": continue
            if q and q not in name.lower(): continue
            (ready_list if ready else other_list).append((name, url, keys, kind, has, ready))

        if not ready_list and not other_list:
            self.prov_rows.addWidget(k.label("No matching providers found.", 13, 400, k.SOFT))
        else:
            if ready_list:
                self.prov_rows.addWidget(k.label(f"Ready ({len(ready_list)})", 12, 700, k.GOOD))
                for item in ready_list: self._add_prov_row(*item, mine)
            if other_list:
                if ready_list: self.prov_rows.addSpacing(4)
                self.prov_rows.addWidget(k.label(f"Connect a provider ({len(other_list)})", 12, 700, k.SOFT))
                for item in other_list: self._add_prov_row(*item, mine)

        self.fill_models(mine)
        if refit: QTimer.singleShot(0, self.w.fit)

    def _add_prov_row(self, name, url, keys, kind, has, ready, mine):
        k = self.k; is_mine = (name == mine)
        row = QHBoxLayout(); row.setSpacing(6)
        tag = "active" if is_mine else ("on this PC" if kind == "local" else ("connected" if ready else ""))
        title = name + (f"  \u00b7  {tag}" if tag else "")
        row.addWidget(k.label(title, 13, 800 if is_mine else 600 if ready else 400, k.CORAL if is_mine else k.INK if ready else k.SOFT), 1)
        if ready:
            if not is_mine: row.addWidget(k.button("Use", "soft", lambda n=name: self.use(n)))
            row.addWidget(k.button("Test", "link", lambda n=name: self.test(n)))
            if agents.needs_key(name):
                row.addWidget(k.button("Key", "link", lambda n=name: self.add_key(n)))
                if has and kind != "arvox": row.addWidget(k.button("Remove", "link", lambda n=name: self.remove_key(n)))
        else:
            if agents.needs_key(name):
                row.addWidget(k.button("Add key", "soft", lambda n=name: self.add_key(n)))
                if keys: row.addWidget(k.button("Get key", "link", lambda u=keys: webbrowser.open(u)))
            elif keys and kind == "local":
                row.addWidget(k.button("Download", "link", lambda u=keys: webbrowser.open(u)))
        self.prov_rows.addLayout(row)

    def add_key(self, name):
        key, ok = QInputDialog.getText(self.w, f"Connect {name}", f"Paste your {name} API key. It is hidden, and kept in Windows' vault on this PC.", QLineEdit.Password)
        key = (key or "").strip()
        if not ok or not key: return
        self.state(f"Checking the {name} key\u2026")

        def work(): return agents.list_models(name, key, self.app.router)

        def done(r):
            if isinstance(r, Exception): self.state(f"{name}: {r}. The key was not saved.", False); return
            self.k.set_key(name, key); self.models_of[name] = r
            self.state(f"{name} connected: {len(r)} models", True); self.fill_providers()
        self.later(work, done)

    def remove_key(self, name):
        if not self.ask("Remove key", f"Remove the {name} key from this PC?"): return
        self.k.forget_key(name)
        if self.app.cfg.get("agent_provider") == name: self.app.put(agent_provider="")
        self.fill_providers()

    def test(self, name):
        self.state(f"Testing {name}\u2026")
        self.later(lambda: agents.list_models(name, self.k.get_key(name), self.app.router),
                   lambda r: self.state(f"{name}: {r}", False) if isinstance(r, Exception) else (self.models_of.__setitem__(name, r), self.state(f"{name} works: {len(r)} models", True), self.fill_models(self.app.cfg.get("agent_provider") or "")))

    def use(self, name):
        def done(r):
            if isinstance(r, Exception): self.state(f"{name}: {r}", False); return
            self.models_of[name] = r; models = dict(self.app.cfg.get("agent_models") or {})
            if not models.get(name) or models[name] not in r: models[name] = agents.best_model(r) or models.get(name, "")
            self.app.put(agent_provider=name, agent_models=models); self.fill_providers()
            self.state(f"Agents now use {name}, {models[name]}. They start again with it.", True)
            if agents.engine.running(): agents.engine.stop(f"Use for agents: {name}")
        self.later(lambda: agents.list_models(name, self.k.get_key(name), self.app.router), done)

    def fill_models(self, name):
        ids = sorted(i for i in self.models_of.get(name, []) if i and not agents.NOT_CHAT.search(i))
        now = (self.app.cfg.get("agent_models") or {}).get(name, "")
        self.model_pick.blockSignals(True); self.model_pick.clear()
        if name and (ids or now): self.model_pick.addItems(ids or [now]); self.model_pick.setCurrentText(now or ids[0])
        self.model_pick.setEnabled(bool(name)); self.model_pick.blockSignals(False)
        self.model_note.setText(f"From {name}. Press Test to list its models." if name and not ids else f"{len(ids)} model{'' if len(ids) == 1 else 's'} from {name}." if name else "Pick a provider above with Use for agents.")

    def model_changed(self, model):
        name = self.app.cfg.get("agent_provider") or ""
        if not name or not model: return
        models = dict(self.app.cfg.get("agent_models") or {}); models[name] = model; self.app.put(agent_models=models)
        if agents.engine.running() and agents.engine.model != model: agents.engine.stop(f"the model for agents is now {model}")

    # ------------------------------------------------------------ Apps
    # ------------------------------------------------------------ Jobs (Job Outreach)
    def jobs_page(self):
        """From a job link to an email to the person hiring, in a big window that shows every step live."""
        k = self.k; p, col = self.page()
        c = self.card("Job Outreach", "Paste a job link. Arvox reads the post, looks up the company, finds who is hiring and their work email, "
                      "and writes to them from your resume. You read it and send it from your own Gmail.")
        self.job_link = self.field("Job link (LinkedIn, Greenhouse, Lever, a company's job page)"); self.job_link.setAccessibleName("Job link")
        self.job_link.returnPressed.connect(lambda: self.open_outreach())
        c.box.addWidget(self.job_link)
        row = QHBoxLayout(); row.addWidget(k.button("Open Job Outreach", "soft", self.open_outreach)); row.addStretch()
        row.addWidget(k.button("Your profile", "link", self.outreach_profile)); c.box.addLayout(row)
        col.addWidget(c)
        c = self.card("Recent emails", "What Arvox wrote for you, newest first. Opened ones were opened in your Gmail.")
        self.job_rows = QVBoxLayout(); self.job_rows.setSpacing(4); c.box.addLayout(self.job_rows); col.addWidget(c)
        return p

    def fill_jobs(self):
        import outreach
        k = self.k; self.clear(self.job_rows)
        rows = outreach.history()[:8]
        if not rows: self.job_rows.addWidget(k.label("None yet.", 13, 400, k.SOFT)); return
        for r in rows:
            self.job_rows.addWidget(k.label(f"{r.get('title') or 'Job'} at {r.get('company', '')}  \u00b7  {r.get('to', '')}  \u00b7  {r.get('status', '')}",
                                            12, 400, k.GOOD if r.get("status") == "opened in Gmail" else k.SOFT, True))
        QTimer.singleShot(0, self.w.fit)

    def open_outreach(self, url=None):
        import outreach_ui
        if url is None: url = self.job_link.text().strip() if hasattr(self, "job_link") else ""
        if not url:                                                             # a job link already copied is used as is
            got = QApplication.clipboard().text().strip()
            if got.startswith("http") and len(got) < 400: url = got
        w = outreach_ui.OutreachWindow(self, url); self.outreach_win = w
        w.finished.connect(lambda _: self.fill_jobs()); w.show(); w.raise_(); w.activateWindow()

    def outreach_profile(self):
        import outreach_ui
        holder = QWidget(); holder.setStyleSheet(self.w.styleSheet())
        outreach_ui.ProfileDialog(holder, self.k).exec()

    def outreach_ask(self, messages, limit):
        """Arvox's AI for Job Outreach: the user's providers in their order, the first answer wins."""
        import ai

        def work(provider, url, key, model, how, left):
            text = ai.chat(url, key, model, messages, min(left, limit), provider)
            if not (text or "").strip(): raise ai.Problem("Empty reply", "bad")
            return text
        return self.app.router.run("chat", self.k.providers(self.app.cfg), work, limit, 2.0, count=False)[0]

    def apps_page(self):
        """Job portals, everyday websites and the agents' data apps, each connected through the Authorize window."""
        p, col = self.page(); k = self.k
        c = self.card("Find jobs", "Arvox opens the search on the portal. It never applies or sends anything without asking you. Or say: \"Naukri pe python developer jobs dhoondo Mumbai me\".")
        row = QHBoxLayout(); row.setSpacing(6)
        self.job_what = self.field("Job, like python developer"); self.job_where = self.field("City (optional)")
        self.job_what.setAccessibleName("Job to find"); self.job_where.setAccessibleName("City")
        row.addWidget(self.job_what, 3); row.addWidget(self.job_where, 2); c.box.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(6)
        self.job_portal = k.Combo(); self.job_portal.setAccessibleName("Job portal"); self.job_portal.addItems(["Naukri, LinkedIn and Indeed"] + apps.in_group(apps.JOBS))
        row.addWidget(self.job_portal, 1); find = k.button("Find jobs", "soft", self.find_jobs); row.addWidget(find)
        self.job_what.returnPressed.connect(self.find_jobs); self.job_where.returnPressed.connect(self.find_jobs)
        c.box.addLayout(row); col.addWidget(c)
        c = self.card("Connected apps", "Every app you allowed, how it connects, what it may do and when Arvox last checked it. Check it again, or revoke it.")
        self.conn_rows = QVBoxLayout(); self.conn_rows.setSpacing(6); c.box.addLayout(self.conn_rows); col.addWidget(c)
        c = self.card("Apps", "Press Connect: Arvox shows what it asks for, and connects only after you allow it. It says connected only once the connection is checked.")
        self.app_group = apps.JOBS
        self.app_chips = k.Chips(list(apps.GROUPS), self.app_group, self.pick_group, 12); c.box.addWidget(self.app_chips)
        self.app_filter = self.field("Search apps"); self.app_filter.setAccessibleName("Search apps"); self.app_filter.textChanged.connect(lambda _: self.fill_apps())
        c.box.addWidget(self.app_filter)
        self.app_rows = QVBoxLayout(); self.app_rows.setSpacing(4); c.box.addLayout(self.app_rows); col.addWidget(c)
        return p

    def pick_group(self, group): self.app_group = group; self.app_chips.paint(group); self.fill_apps()

    def fill_apps(self):
        k = self.k
        if not getattr(self, "auth_migrated", False):
            self.auth_migrated = True
            if auth.migrate(self.app.cfg.get("apps_signed")): self.app.put(apps_signed=[])
        records = auth.load(); self.fill_connected(records)
        self.clear(self.app_rows); look = self.app_filter.text().strip().lower()
        names = [n for n in apps.CATALOG if (apps.CATALOG[n][0] == self.app_group if not look else look in (n + " " + apps.CATALOG[n][1]).lower())]
        for name in names:
            what = apps.CATALOG[name][1]; r = records.get(name) or {}; st = r.get("status")
            row = QHBoxLayout(); row.setSpacing(4)
            tail = {"connected": "  \u00b7  connected", "failed": "  \u00b7  not connected (see why)", "pending": "  \u00b7  waiting"}.get(st, "")
            row.addWidget(k.label(f"{name}  \u00b7  {what}{tail}", 13, 600 if st == auth.CONNECTED else 400,
                                  k.GOOD if st == auth.CONNECTED else k.RED if st == auth.FAILED else k.SOFT, True), 1)
            if st == auth.CONNECTED: row.addWidget(k.button("Manage", "link", lambda n=name: self.manage(n)))
            else: row.addWidget(k.button("Retry" if st == auth.FAILED else "Connect", "soft", lambda n=name: self.connect_app(n)))
            self.app_rows.addLayout(row)
        if not names: self.app_rows.addWidget(k.label("No app with that name yet.", 13, 400, k.SOFT))
        QTimer.singleShot(0, self.w.fit)

    def fill_connected(self, records):
        k = self.k; self.clear(self.conn_rows)
        shown = [r for r in records.values() if r.get("status") in (auth.CONNECTED, auth.FAILED, auth.PENDING) and r.get("app") in apps.CATALOG]
        if not shown: self.conn_rows.addWidget(k.label("No app connected yet. Press Connect next to an app below.", 13, 400, k.SOFT)); return
        for r in sorted(shown, key=lambda r: (r.get("status") != auth.CONNECTED, r.get("app"))):
            name = r["app"]; st = r.get("status")
            line = {auth.CONNECTED: f"Authorized \u00b7 checked {auth.when(r.get('verified_at'))}", auth.FAILED: "Not connected",
                    auth.PENDING: "Waiting"}[st]
            row = QHBoxLayout(); row.setSpacing(8); row.addWidget(auth_ui.icon(k, name, 30))
            words = QVBoxLayout(); words.setSpacing(0)
            words.addWidget(k.label(f"{name}  \u00b7  {line}", 13, 700, k.GOOD if st == auth.CONNECTED else k.RED if st == auth.FAILED else k.AMBER, True))
            short = {"website": "Website sign-in", "password": "App password", "token": "Token", "folder": "Folder", "oauth": "Allowed in the browser"}.get(r.get("method"), "")
            detail = short + (f" \u00b7 {r['error']}" if st != auth.CONNECTED and r.get("error") else "")
            words.addWidget(k.label(detail, 12, 400, k.SOFT, True)); row.addLayout(words, 1)
            row.addWidget(k.button("Details", "link", lambda n=name: self.details(n)))
            if st == auth.CONNECTED: row.addWidget(k.button("Check", "link", lambda n=name: self.check_app(n)))
            else: row.addWidget(k.button("Retry", "link", lambda n=name: self.connect_app(n)))
            row.addWidget(k.button("Revoke" if st == auth.CONNECTED else "Remove", "link", lambda n=name: self.revoke_app(n)))
            self.conn_rows.addLayout(row)

    def details(self, name):
        """Everything Arvox keeps about this authorization (no secret is ever in it)."""
        r = auth.get(name) or {}
        can, never = apps.permissions(name)
        lines = [f"Status: {r.get('status', 'not connected')}", f"How it connects: {auth_ui.METHOD_WORDS.get(r.get('method'), '')}",
                 f"Allowed: {auth.when(r.get('granted_at'))}", f"Last checked: {auth.when(r.get('verified_at'))}"]
        if r.get("how_checked"): lines.append(f"How it was checked: {r['how_checked']}")
        if r.get("error"): lines.append(f"Last error: {r['error']}")
        lines += ["", "Arvox may:"] + ["  \u2713 " + x for x in (r.get("permissions") or can)] + ["", "Arvox never:"] + ["  \u2715 " + x for x in never]
        QMessageBox.information(self.w, f"{name} authorization", "\n".join(lines))

    def connect_app(self, name):
        d = auth_ui.AuthDialog(self, name); self.dialog = d; d.exec(); self.dialog = None; self.fill_apps()
        return d.result

    def check_app(self, name):
        d = auth_ui.AuthDialog(self, name, check=True); self.dialog = d; d.exec(); self.dialog = None; self.fill_apps()
        return d.result

    def manage(self, name):
        if self.ask("Manage", f"{name} is connected. Check it again now? (Choose No to revoke it instead.)"): self.check_app(name)
        else: self.revoke_app(name)

    def after_auth(self, name):
        self.state(f"{name}: {(auth.get(name) or {}).get('status', '')}.", True if auth.is_connected(name) else False); self.fill_apps()

    def revoke_app(self, name):
        r = auth.get(name) or {}
        if r.get("status") != auth.CONNECTED:
            auth.forget(name); self.fill_apps(); return
        if apps.CATALOG[name][0] == apps.DATA:
            if not self.ask("Revoke", f"Revoke {name}? The agents stop reading it, and its token or password is removed from this PC."): return
            cid = apps.CATALOG[name][2]

            def done(res):
                if isinstance(res, Exception): auth.failed(name, f"Could not revoke: {res}"); self.state(f"{name} could not be revoked: {res}", False)
                else:
                    still = any(c.get("connector_id") == cid and c.get("connected") for c in res.get("connectors", []))
                    if still: self.state(f"{name} still shows as connected in the agent engine. Try Revoke again.", False)
                    else: auth.revoked(name); self.state(f"{name} revoked.", True)
                self.fill_apps()
            self.later(lambda: (self.engine(), agents.engine.post(f"/v1/connectors/{cid}/disconnect", {}), agents.engine.get("/v1/connectors"))[2], done)
            return
        if self.ask("Revoke", f"Revoke {name}? Arvox stops treating it as connected. To end the session on the website itself, sign out there."):
            auth.revoked(name); self.state(f"{name} revoked. Sign out on {name} too if you want the browser session ended.", True); self.fill_apps()

    def find_jobs(self):
        what, where = self.job_what.text().strip(), self.job_where.text().strip()
        if not what: self.state("Write the job first, like python developer.", False); return
        pick = self.job_portal.currentText()
        names = list(apps.FIRST) if pick not in apps.CATALOG else [pick]
        for n in names: webbrowser.open(apps.job_url(n, what, where))
        self.state(f"Opened {what} jobs" + (f" in {where}" if where else "") + " on " + ", ".join(names) + ".", True)

    # ------------------------------------------------------------ Data sources
    def data_page(self):
        p, col = self.page()
        self.data = self.card("Data sources", "What your agents may read. Each one is connected only when you connect it.")
        self.data_rows = QVBoxLayout(); self.data.box.addLayout(self.data_rows); col.addWidget(self.data)
        self.chan = self.card("Channels", "Telegram, Discord, WhatsApp, email and more, where agents can reach you.")
        self.chan_text = self.k.label("", 13, 400, self.k.SOFT, True); self.chan.box.addWidget(self.chan_text); col.addWidget(self.chan)
        return p

    def load_data(self):
        def work(): return agents.engine.get("/v1/connectors"), agents.engine.get("/v1/channels")

        def done(r):
            if isinstance(r, Exception): self.state(str(r), False); return
            k = self.k; self.clear(self.data_rows)
            for c in r[0].get("connectors", []):
                cid, name, on, how = c.get("connector_id"), c.get("display_name", c.get("connector_id")), c.get("connected"), c.get("auth_type", "")
                row = QHBoxLayout(); row.addWidget(k.label(f"{name}" + (f"  \u00b7  {c.get('chunks', 0)} parts" if on else ""), 13, 600 if on else 400, k.INK if on else k.SOFT), 1)
                if on:
                    row.addWidget(k.button("Sync", "link", lambda cid=cid: self.conn(cid, "sync")))
                    row.addWidget(k.button("Disconnect", "link", lambda cid=cid, name=name: self.disconnect(cid, name)))
                else: row.addWidget(k.button("Connect", "link", lambda cid=cid, name=name, how=how: self.connect(cid, name, how)))
                self.data_rows.addLayout(row)
            ch = r[1]; names = [c.get("name") or c.get("type") or str(c) for c in ch.get("channels", [])]
            self.chan_text.setText(", ".join(names) if names else (ch.get("message") or "No channel is set up yet."))
        self.later(work, done)

    def conn(self, cid, what, body=None):
        self.later(lambda: agents.engine.post(f"/v1/connectors/{cid}/{what}", body or {}, timeout=600),
                   lambda r: self.state(str(r), False) if isinstance(r, Exception) else self.load_data())

    def connect(self, cid, name, how):
        if how == "oauth":
            self.later(lambda: agents.engine.oauth_url(cid), lambda r: self.state(str(r), False) if isinstance(r, Exception) else (webbrowser.open(r), self.state(f"Finish connecting {name} in your browser, then come back.", True)))
            return
        body = {}
        if how in ("token", "api_key", "password", "basic"):
            if how == "basic" or how == "password":
                email, ok = QInputDialog.getText(self.w, f"Connect {name}", "Email or user name"); 
                if not ok: return
                body["email"] = email.strip()
            secret, ok = QInputDialog.getText(self.w, f"Connect {name}", "Password" if how in ("basic", "password") else "Token or key (it is not shown)", QLineEdit.Password)
            if not ok or not secret: return
            body["password" if how in ("basic", "password") else "token"] = secret
        elif how == "local" and cid in ("obsidian", "folder", "local_files", "notes_folder"):
            path, ok = QInputDialog.getText(self.w, f"Connect {name}", "Folder path")
            if not ok or not path.strip(): return
            body["path"] = path.strip()
        self.conn(cid, "connect", body)

    def disconnect(self, cid, name):
        if self.ask("Disconnect", f"Disconnect {name}? The agents will stop reading it."): self.conn(cid, "disconnect")

    # ------------------------------------------------------------ Logs
    def logs_page(self):
        p, col = self.page()
        self.appr = self.card("Waiting for your OK", "Actions an agent wants to take. Nothing happens until you approve.")
        self.appr_rows = QVBoxLayout(); self.appr.box.addLayout(self.appr_rows); col.addWidget(self.appr)
        self.trace = self.card("Recent runs"); self.trace_view = self.text_box(180); self.trace.box.addWidget(self.trace_view)
        row = QHBoxLayout(); row.addWidget(self.k.button("Refresh", "link", self.load_logs)); row.addWidget(self.k.button("Open engine log", "link", self.open_log)); row.addStretch()
        self.trace.box.addLayout(row); col.addWidget(self.trace); return p

    def open_log(self):
        path = os.path.join(agents.DATA, "engine.log")
        if os.path.exists(path): os.startfile(path) if os.name == "nt" else None

    def load_logs(self):
        def work(): return agents.engine.get("/v1/approvals/pending"), agents.engine.get("/v1/traces")

        def done(r):
            if isinstance(r, Exception): self.state(str(r), False); return
            k = self.k; self.clear(self.appr_rows); acts = r[0].get("actions", [])
            if not acts: self.appr_rows.addWidget(k.label("Nothing is waiting.", 13, 400, k.SOFT))
            for a in acts:
                aid = a.get("action_id") or a.get("id"); what = a.get("description") or a.get("tool") or a.get("tool_name") or json.dumps(a)[:120]
                row = QHBoxLayout(); row.addWidget(k.label(str(what), 13, 600, k.INK, True), 1)
                row.addWidget(k.button("Approve", "link", lambda aid=aid, what=what: self.approve(aid, what, True)))
                row.addWidget(k.button("Deny", "link", lambda aid=aid, what=what: self.approve(aid, what, False))); self.appr_rows.addLayout(row)
            lines = []
            for t in r[1].get("traces", [])[:40]:
                when = t.get("started_at") or t.get("timestamp") or t.get("created_at") or ""
                if isinstance(when, (int, float)): when = time.strftime("%d %b %H:%M", time.localtime(when))
                lines.append(f"{when}  {t.get('agent') or t.get('agent_type') or ''}  {t.get('status') or t.get('outcome') or ''}  {(t.get('query') or t.get('input') or '')[:80]}")
            self.trace_view.setPlainText("\n".join(lines) or "No runs yet.")
        self.later(work, done)

    def approve(self, aid, what, yes):
        if yes and not self.ask("Approve", f"Let the agent do this?\n\n{what}"): return
        self.later(lambda: agents.engine.post(f"/v1/approvals/{aid}/{'approve' if yes else 'deny'}"), lambda r: self.state(str(r), False) if isinstance(r, Exception) else self.load_logs())

    # ------------------------------------------------------------ Engine
    def engine_page(self):
        k = self.k; p, col = self.page()
        c = self.card("Agent engine", "Runs on this PC, on 127.0.0.1 only, with the AI provider set in Arvox.")
        self.eng_text = k.label("", 13, 400, k.INK, True); c.box.addWidget(self.eng_text)
        row = QHBoxLayout(); row.addWidget(k.button("Start", "link", lambda: self.shown("Engine"))); row.addWidget(k.button("Stop", "link", self.stop)); row.addStretch(); c.box.addLayout(row)
        row = QHBoxLayout(); row.addWidget(k.label("Keep agents running in the background", 13, 400), 1)
        self.keep = k.Switch(self.app.cfg.get("engine_keep", False), "Keep agents running", lambda on: self.app.put(engine_keep=on)); row.addWidget(self.keep); c.box.addLayout(row)
        col.addWidget(c)
        c = self.card("Morning briefing", "Your day in a few lines: calendar, mail and news from the sources you connected.")
        row = QHBoxLayout(); row.addWidget(k.button("Make it now", "link", self.briefing)); row.addStretch(); c.box.addLayout(row)
        row = QHBoxLayout(); row.addWidget(k.label("Every morning at 6", 13, 400), 1)
        self.brief_on = k.Switch(False, "Morning briefing every day", self.brief_schedule); row.addWidget(self.brief_on); c.box.addLayout(row)
        col.addWidget(c)
        c = self.card("Deep research", "Searches, reads and writes an answer with its sources.")
        row = QHBoxLayout(); self.research_in = self.field("What should it find out?"); self.research_in.returnPressed.connect(self.research)
        row.addWidget(self.research_in, 1); row.addWidget(k.button("Research", "soft", self.research)); c.box.addLayout(row); col.addWidget(c)
        c = self.card("Memory", "What the agents remember. Search it, or tell it something to keep.")
        row = QHBoxLayout(); self.mem_in = self.field("Search, or a fact to keep"); row.addWidget(self.mem_in, 1)
        row.addWidget(k.button("Search", "link", self.mem_search)); row.addWidget(k.button("Keep", "link", self.mem_keep)); c.box.addLayout(row); col.addWidget(c)
        c = self.card("Result"); self.result = self.text_box(150); c.box.addWidget(self.result); col.addWidget(c)
        return p

    def load_engine(self):
        def work(): return agents.engine.get("/v1/info"), agents.engine.get("/v1/skills"), agents.engine.get("/v1/tools"), agents.engine.get("/api/digest/schedule")

        def done(r):
            if isinstance(r, Exception): self.state(str(r), False); return
            info, skills, tools, sched = r
            names = [s.get("name") for s in skills.get("skills", [])]
            self.eng_text.setText(f"AI: {agents.engine.provider}, {info.get('model')}\nDefault agent: {info.get('agent')}\n"
                                  f"Tools: {len(tools.get('tools', []))}   Skills: {', '.join(names) if names else 'none yet'}")
            on = bool(sched.get("enabled")); self.brief_on.blockSignals(True); self.brief_on.setChecked(on); self.brief_on.set_at(float(on)); self.brief_on.blockSignals(False)
        self.later(work, done)

    def stop(self): agents.engine.stop("the Stop button"); self.state("The agent engine is stopped.")

    def show(self, text): self.result.setPlainText(text)

    def briefing(self):
        self.show("Making your briefing\u2026")
        self.later(lambda: (self.engine(), agents.engine.post("/api/digest/generate", {}, timeout=600))[1],
                   lambda r: self.show(str(r) if isinstance(r, Exception) else (r.get("text") or json.dumps(r)[:3000])))

    def brief_schedule(self, on):
        self.later(lambda: (self.engine(), agents.engine.post("/api/digest/schedule", {"enabled": bool(on), "cron": "0 6 * * *"}))[1],
                   lambda r: self.state(str(r), False) if isinstance(r, Exception) else self.state("Morning briefing " + ("on" if on else "off"), True))

    def research(self):
        q = self.research_in.text().strip()
        if not q: return
        self.show(f"Researching: {q}\u2026")

        def work():
            self.engine()
            evs = agents.engine.events("/api/research", {"query": q, "model": agents.engine.model}, timeout=900)
            text = "".join(e.get("text", "") for e in evs if e.get("type") == "synthesis")
            err = next((e.get("message") for e in evs if e.get("type") == "error"), "")
            src = next((e.get("sources") for e in reversed(evs) if e.get("sources")), []) or []
            links = "\n".join(f"- {s.get('title') or s.get('source') or ''} {s.get('url') or ''}".rstrip() for s in src[:12] if isinstance(s, dict))
            return (text or err or "No answer.") + (f"\n\nSources:\n{links}" if links else "")
        self.later(work, lambda r: self.show(str(r)))

    def mem_search(self):
        q = self.mem_in.text().strip()
        if not q: return
        self.later(lambda: (self.engine(), agents.engine.post("/v1/memory/search", {"query": q, "top_k": 8}))[1],
                   lambda r: self.show(str(r) if isinstance(r, Exception) else ("\n\n".join(x.get("content", "") for x in r.get("results", [])) or "Nothing found.")))

    def mem_keep(self):
        q = self.mem_in.text().strip()
        if not q: return
        self.later(lambda: (self.engine(), agents.engine.post("/v1/memory/store", {"content": q}))[1],
                   lambda r: self.show(str(r) if isinstance(r, Exception) else "Kept."))
