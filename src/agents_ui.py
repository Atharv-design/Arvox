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

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLineEdit, QMessageBox, QPlainTextEdit, QVBoxLayout, QWidget)

import agents
import apps

TABS = ["Chat", "Agents", "Providers", "Apps", "Data sources", "Logs", "Engine"]
DEFAULT_AGENT = "orchestrator"
SHOWN_AGENTS = ["orchestrator", "simple", "deep_research", "native_react", "monitor_operative", "morning_digest"]


def screen_titles(check=False):
    """The titles of the browser windows now (only what Windows shows in the taskbar). With check: can this PC tell at all."""
    try:
        import screen
        if not screen.WIN: return False if check else []
        got = [screen.title(x) for x in screen.windows() if screen.program_of(x) in screen.BROWSERS]
        return True if check else got
    except Exception: return False if check else []


def authorize(parent, k, name):
    """Arvox's own Authorize screen: what Arvox may do with the app and what it never does. True when the person allows it."""
    from PySide6.QtWidgets import QDialog, QLabel
    group, what = apps.CATALOG[name][:2]
    can, never = apps.permissions(name)
    d = QDialog(parent); d.setWindowTitle(f"Connect {name}"); d.setModal(True); d.setMinimumWidth(380)
    d.setStyleSheet(f"QDialog {{ background: {k.CREAM}; }}")
    col = QVBoxLayout(d); col.setContentsMargins(22, 20, 22, 18); col.setSpacing(8)
    col.addWidget(k.label(f"Arvox wants to connect to {name}", 17, 800))
    col.addWidget(k.label(what, 12, 400, k.SOFT, True))
    col.addWidget(k.label("Arvox will be able to", 13, 700, k.GOOD))
    for line in can: col.addWidget(k.label("\u2713  " + line, 13, 400, k.INK, True))
    col.addWidget(k.label("Arvox will never", 13, 700, k.RED))
    for line in never: col.addWidget(k.label("\u2715  " + line, 13, 400, k.INK, True))
    col.addWidget(k.label(apps.next_step(name), 12, 400, k.SOFT, True))
    row = QHBoxLayout(); row.addStretch()
    no = k.button("Cancel", "link", d.reject); yes = k.button("Authorize", "soft", d.accept)
    yes.setDefault(True); yes.setAccessibleName(f"Authorize Arvox for {name}")
    row.addWidget(no); row.addWidget(yes); col.addLayout(row)
    return d.exec() == QDialog.Accepted


def short(n):
    n = float(n or 0)
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.1f}k" if n >= 1e4 else f"{n:g}"


class Pages:
    def __init__(self, win, kit):
        self.w, self.k, self.app = win, kit, win.app
        self.agents_cache = {}
        self.watching, self.data_on = {}, set()                    # websites waiting for a sign-in; agent data apps that are connected
        self.watch_timer = QTimer(); self.watch_timer.setInterval(1500); self.watch_timer.timeout.connect(self.watch_tick)                                    # agent type -> an instance id in the engine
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
        return [self.chat_page(), self.agents_page(), self.providers_page(), self.apps_page(), self.data_page(), self.logs_page(), self.engine_page()]

    def shown(self, name):
        """A page came into view: its numbers are fetched again (the engine is started first if needed)."""
        if name == "Providers": self.fill_providers(); return                  # keys and providers need no engine
        if name == "Apps": self.fill_apps(); return                            # websites need no engine; data apps start it on Connect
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
    def apps_page(self):
        """Job portals, everyday websites and the agents' data apps. Separate from the AI providers: no API keys here."""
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
        c = self.card("Apps", "Press Connect. Websites open their sign-in page in your browser and connect once you are in; Arvox never sees your password. Agent data apps ask for just what they need, kept on this PC.")
        self.app_group = apps.JOBS
        self.app_chips = k.Chips(list(apps.GROUPS), self.app_group, self.pick_group, 12); c.box.addWidget(self.app_chips)
        self.app_filter = self.field("Search apps"); self.app_filter.setAccessibleName("Search apps"); self.app_filter.textChanged.connect(lambda _: self.fill_apps())
        c.box.addWidget(self.app_filter)
        self.app_rows = QVBoxLayout(); self.app_rows.setSpacing(4); c.box.addLayout(self.app_rows); col.addWidget(c)
        return p

    def pick_group(self, group): self.app_group = group; self.app_chips.paint(group); self.fill_apps()

    def signed(self): return list(self.app.cfg.get("apps_signed") or [])

    def fill_apps(self):
        k = self.k; self.clear(self.app_rows); signed = self.signed(); look = self.app_filter.text().strip().lower()
        names = [n for n in apps.CATALOG if (apps.CATALOG[n][0] == self.app_group if not look else look in (n + " " + apps.CATALOG[n][1]).lower())]
        for name in names:
            group, what = apps.CATALOG[name][:2]
            on = name in (self.data_on if group == apps.DATA else signed); waiting = name in self.watching
            row = QHBoxLayout(); row.setSpacing(4)
            row.addWidget(k.label(f"{name}  \u00b7  {what}" + ("  \u00b7  connected" if on else "  \u00b7  waiting for your sign-in" if waiting else ""),
                                  13, 600 if on else 400, k.GOOD if on else k.INK if waiting else k.SOFT, True), 1)
            if on: row.addWidget(k.button("Disconnect", "link", lambda n=name: self.disconnect_app(n)))
            else: row.addWidget(k.button("Connect", "soft", lambda n=name: self.connect_app(n)))
            self.app_rows.addLayout(row)
        if not names: self.app_rows.addWidget(k.label("No app with that name yet.", 13, 400, k.SOFT))
        if self.app_group == apps.DATA and agents.engine.running() and not getattr(self, "data_asked", False): self.refresh_data_on()
        QTimer.singleShot(0, self.w.fit)

    # websites: one Connect. The sign-in page opens in the person's browser; Arvox sees from window titles when they are in.
    def connect_app(self, name):
        if not authorize(self.w, self.k, name): self.state(f"{name} was not connected.", None); return
        if apps.CATALOG[name][0] == apps.DATA: self.connect_data(name); return
        login, home = apps.CATALOG[name][3], apps.CATALOG[name][2]
        if not login: self.mark(name, True); webbrowser.open(home); self.state(f"{name} needs no sign-in. Connected.", True); return
        webbrowser.open(login)
        if name in apps.NO_TITLE_CHANGE or not screen_titles(True):
            self.state(f"{name} is open in your browser. Sign in there; Arvox cannot see when this site is signed in, so it is not marked.", None); return
        self.watching[name] = {"start": time.time(), "before": set(screen_titles()), "saw": False}
        self.state(f"Sign in to {name} in your browser. Arvox connects it as soon as you are in.", True)
        if not self.watch_timer.isActive(): self.watch_timer.start()
        self.fill_apps()

    def watch_tick(self):
        titles = screen_titles()
        for name, w in list(self.watching.items()):
            new = [t for t in titles if t not in w["before"]]
            w["saw"], ok = apps.sign_in_seen(name, new, w["saw"])
            if not ok and not w["saw"] and time.time() - w["start"] > 4:            # signed in already: the sign-in address went straight to the site
                still_login, seen = apps.sign_in_seen(name, titles, False)
                ok = seen and not still_login
            if ok:
                del self.watching[name]; self.mark(name, True); self.state(f"{name} connected: Arvox saw you signed in.", True)
            elif time.time() - w["start"] > 300:
                del self.watching[name]; self.state(f"Did not see a sign-in to {name}. Press Connect again when you are ready.", False); self.fill_apps()
        if not self.watching: self.watch_timer.stop()

    def disconnect_app(self, name):
        if apps.CATALOG[name][0] == apps.DATA:
            cid = apps.CATALOG[name][2]
            if self.ask("Disconnect", f"Disconnect {name}? The agents will stop reading it."):
                self.later(lambda: agents.engine.post(f"/v1/connectors/{cid}/disconnect", {}), lambda r: self.after_data(r, name, False))
            return
        if self.ask("Disconnect", f"Forget {name}? This does not sign you out of the website; do that on the site if you want."): self.mark(name, False)

    def mark(self, name, on):
        signed = [n for n in self.signed() if n != name] + ([name] if on else [])
        self.app.put(apps_signed=signed); self.fill_apps()

    # agent data apps: one Connect, the right way for each app, through the engine
    def refresh_data_on(self):
        self.data_asked = True

        def done(r):
            self.data_asked = False
            if isinstance(r, Exception): return
            ids = {c.get("connector_id") for c in r.get("connectors", []) if c.get("connected")}
            self.data_on = {n for n in apps.in_group(apps.DATA) if apps.CATALOG[n][2] in ids}
            if self.app_group == apps.DATA: self.fill_apps()
        self.later(lambda: agents.engine.get("/v1/connectors"), done)

    def connect_data(self, name):
        cid = apps.CATALOG[name][2]; way, page, ask = apps.CONNECT.get(name, ("oauth", "", ""))
        body = {}
        if way == "password":
            webbrowser.open(page)
            email, ok = QInputDialog.getText(self.w, f"Connect {name}", f"Your {ask}")
            if not ok or not email.strip(): return
            secret, ok = QInputDialog.getText(self.w, f"Connect {name}", "App password from the page that just opened (hidden, kept on this PC)", QLineEdit.Password)
            if not ok or not secret.strip(): return
            body = {"email": email.strip(), "password": secret.replace(" ", "")}
        elif way == "token":
            webbrowser.open(page)
            secret, ok = QInputDialog.getText(self.w, f"Connect {name}", f"Paste your {ask} from the page that just opened (hidden, kept on this PC)", QLineEdit.Password)
            if not ok or not secret.strip(): return
            body = {"token": secret.strip()}
        elif way == "folder":
            path = QFileDialog.getExistingDirectory(self.w, f"Choose {ask}")
            if not path: return
            body = {"path": path}
        self.state(f"Connecting {name}\u2026")
        if way == "oauth": self.later(lambda: (self.engine(), self.consent(cid))[1], lambda r: self.after_consent(r, name, cid, page)); return
        self.later(lambda: (self.engine(), agents.engine.post(f"/v1/connectors/{cid}/connect", body, timeout=120))[1], lambda r: self.after_data(r, name, True))

    def consent(self, cid):
        try: return agents.engine.oauth_url(cid)
        except Exception as e: return e

    def after_consent(self, r, name, cid, page):
        if isinstance(r, str) and r.startswith("http"):
            webbrowser.open(r); self.state(f"Allow Arvox in your browser for {name}. It shows connected when you come back.", True)
            QTimer.singleShot(20000, self.refresh_data_on); return
        # the provider needs its app registration once (Google's covers Calendar, Drive, Contacts and Tasks together)
        webbrowser.open(page)
        if not self.ask(f"Connect {name}", f"{name} first needs a client ID and secret, made once on the page that just opened "
                        "(choose a Desktop app). Enter them now?"):
            self.state(f"{name} is not connected: {r}", False); return
        cid_text, ok = QInputDialog.getText(self.w, f"Connect {name}", "Client ID")
        if not ok or not cid_text.strip(): return
        secret, ok = QInputDialog.getText(self.w, f"Connect {name}", "Client secret (hidden, kept on this PC)", QLineEdit.Password)
        if not ok or not secret.strip(): return
        pair = f"{cid_text.strip()}:{secret.strip()}"
        self.later(lambda: (agents.engine.post(f"/v1/connectors/{cid}/connect", {"token": pair}, timeout=60), self.consent(cid))[1],
                   lambda r2: self.after_consent(r2, name, cid, page) if isinstance(r2, str) else self.state(f"{name} is not connected: {r2}", False))

    def after_data(self, r, name, on):
        if isinstance(r, Exception): self.state(f"{name} is not connected: {r}", False); return
        self.state(f"{name} {'connected' if on else 'disconnected'}.", True); self.refresh_data_on()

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
