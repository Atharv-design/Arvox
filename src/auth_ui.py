# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The Authorize window: one place where any app is asked for, connected for real, and checked.

1. Request: the app, its icon, what Arvox may do and what it never does, with Allow Access and Deny Access.
2. Connecting: the real connection for that app (a website sign-in in the person's browser, an app password, a token,
   a folder, or the app's own allow-access page in the browser), with each step shown as it happens.
3. Authorized only after a check that the connection works; otherwise the real error and Retry.

Nothing here pretends: a website counts as connected only when its signed-in page was seen in the browser (window titles,
never the page, its passwords or cookies); a data app only when the agent engine reports it connected after the step.
"""
import time
import webbrowser

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QVBoxLayout

import agents
import apps
import auth

WAIT = 300                     # seconds to wait for a sign-in or an allow-access answer in the browser
COLOURS = ["#C4531F", "#2E7D5B", "#3B5BA9", "#8E44AD", "#A86A12", "#1F7A8C", "#B3392F", "#5B6B2E"]


def screen_titles(check=False):
    """The titles of the browser windows now (what the taskbar shows). With check: can this PC tell at all."""
    try:
        import screen
        if not screen.WIN: return False if check else []
        got = [screen.title(x) for x in screen.windows() if screen.program_of(x) in screen.BROWSERS]
        return True if check else got
    except Exception: return False if check else []


def method_of(name):
    group = apps.CATALOG[name][0]
    return "website" if group != apps.DATA else apps.CONNECT.get(name, ("oauth",))[0]


METHOD_WORDS = {"website": "Sign in on the website, in your browser", "password": "App password", "token": "Access token",
                "folder": "A folder on this PC", "oauth": "Allow access in your browser (OAuth)"}


def icon(k, name, size=44):
    """The app's mark: its first letter on a colour of its own (no logos are copied)."""
    lab = QLabel(name[:1].upper()); lab.setFixedSize(size, size); lab.setAlignment(Qt.AlignCenter)
    colour = COLOURS[sum(map(ord, name)) % len(COLOURS)]
    lab.setStyleSheet(f"background: {colour}; color: white; border-radius: {size // 4}px; font-size: {size // 2}px; font-weight: 800;")
    lab.setAccessibleName(f"{name} icon")
    return lab


class AuthDialog(QDialog):
    def __init__(self, pages, name, check=False):
        super().__init__(pages.w)
        self.pages, self.k, self.name, self.check = pages, pages.k, name, check
        self.group, self.what = apps.CATALOG[name][:2]; self.method = method_of(name)
        self.cid = apps.CATALOG[name][2] if self.group == apps.DATA else ""
        self.timer = QTimer(self); self.timer.setInterval(1500); self.timer.timeout.connect(self.tick)
        self.result = None; self.watch = None; self.busy = False
        k = self.k
        self.setWindowTitle(f"Connect {name}"); self.setModal(True); self.setMinimumWidth(420)
        self.setStyleSheet(f"QDialog {{ background: {k.CREAM}; }}")
        col = QVBoxLayout(self); col.setContentsMargins(22, 18, 22, 16); col.setSpacing(8)
        top = QHBoxLayout(); top.addWidget(k.label("Authorization request", 13, 700, k.SOFT)); top.addStretch()
        self.badge = QLabel(); top.addWidget(self.badge); col.addLayout(top)
        head = QHBoxLayout(); head.setSpacing(12); head.addWidget(icon(k, name))
        words = QVBoxLayout(); words.setSpacing(0)
        words.addWidget(k.label(f"Arvox wants access to {name}", 17, 800)); words.addWidget(k.label(self.what, 12, 400, k.SOFT, True))
        head.addLayout(words, 1); col.addLayout(head)
        can, never = apps.permissions(name)
        col.addWidget(k.label("Permissions requested", 13, 700, k.GOOD))
        for line in can: col.addWidget(k.label("\u2713  " + line, 13, 400, k.INK, True))
        col.addWidget(k.label("Arvox will never", 13, 700, k.RED))
        for line in never: col.addWidget(k.label("\u2715  " + line, 13, 400, k.INK, True))
        col.addWidget(k.label("How it connects: " + METHOD_WORDS[self.method], 12, 600, k.SOFT, True))
        self.status = k.label(apps.next_step(name), 13, 400, k.SOFT, True); self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(self.status)
        row = QHBoxLayout(); row.addStretch()
        self.deny = k.button("Deny Access", "link", self.on_deny); self.allow = k.button("Allow Access", "soft", self.on_allow)
        self.allow.setDefault(True); self.allow.setAccessibleName(f"Allow Arvox access to {name}")
        row.addWidget(self.deny); row.addWidget(self.allow); col.addLayout(row)
        self.paint("Pending")
        if check: QTimer.singleShot(0, self.on_allow)

    # ------------------------------------------------------------ look
    def paint(self, word):
        k = self.k
        colour = {"Pending": k.AMBER, "Connecting": k.AMBER, "Checking": k.AMBER, "Authorized": k.GOOD, "Failed": k.RED, "Denied": k.SOFT}[word]
        self.badge.setText(word)
        self.badge.setStyleSheet(f"color: {colour}; border: 1px solid {colour}; border-radius: 9px; padding: 2px 10px; font-weight: 700;")

    def say(self, text, tone=None):
        k = self.k
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {k.GOOD if tone is True else k.RED if tone is False else k.INK}; font-size: 13px;")

    def buttons(self, left, right):
        """(text, action) for each button; None hides it."""
        for b, spec in ((self.deny, left), (self.allow, right)):
            b.setVisible(bool(spec))
            if spec:
                b.setText(spec[0])
                try: b.clicked.disconnect()
                except (RuntimeError, TypeError): pass
                b.clicked.connect(spec[1])

    # ------------------------------------------------------------ the person's choice
    def on_deny(self):
        if not self.check:
            r = auth.get(self.name)
            if not r or r.get("status") != auth.CONNECTED: auth.put(self.name, status=auth.REVOKED if r else "denied", error="Access was denied.")
        self.result = "denied"; self.reject()

    def on_allow(self):
        if not self.check: auth.grant(self.name, self.method, apps.permissions(self.name)[0])
        self.paint("Checking" if self.check else "Connecting"); self.buttons(("Cancel", self.cancel), None)
        try:
            if self.method == "website": self.start_website()
            else: self.start_data()
        except Exception as e: self.fail(e)

    def cancel(self):
        self.timer.stop(); self.busy = False
        self.fail("Stopped before the connection was finished.", retry=True)

    # ------------------------------------------------------------ endings
    def done_ok(self, how):
        self.timer.stop(); self.busy = False
        auth.connected(self.name, how); self.result = "connected"
        self.paint("Authorized"); self.say(f"Application connected and checked: {how}.", True)
        self.buttons(None, ("Done", self.accept))
        self.pages.after_auth(self.name)

    def fail(self, error, retry=True):
        self.timer.stop(); self.busy = False
        msg = (str(error) or "Something went wrong.").rstrip(".") + "."
        auth.failed(self.name, msg); self.result = "failed"
        self.paint("Failed"); self.say(msg, False)
        self.buttons(("Close", self.reject), ("Retry", self.on_allow) if retry else None)
        self.pages.after_auth(self.name)

    def done(self, code):
        self.timer.stop(); super().done(code)

    # ------------------------------------------------------------ websites
    def start_website(self):
        home, login = apps.CATALOG[self.name][2], apps.CATALOG[self.name][3]
        if not login:
            webbrowser.open(home); self.done_ok(f"{self.name} needs no sign-in; it opened in your browser"); return
        if self.name in apps.NO_TITLE_CHANGE:
            webbrowser.open(login)
            self.fail(f"{self.name} opened in your browser, but its page looks the same before and after signing in, so Arvox cannot check "
                      "a sign-in and will not mark it connected. Arvox can still work in it when you ask.", retry=False); return
        if not screen_titles(True):
            self.fail("Arvox cannot see the browser windows on this PC, so it cannot check a sign-in.", retry=False); return
        self.watch = {"start": time.time(), "before": set(screen_titles()), "saw": False}
        webbrowser.open(home if self.check else login)
        self.say(f"{self.name} is open in your browser. " + ("Arvox is checking that you are still signed in\u2026" if self.check
                 else f"Sign in there yourself; this window shows Authorized as soon as Arvox sees you signed in."), None)
        self.timer.start()

    def tick(self):
        if self.method != "website": self.tick_data(); return
        w = self.watch; titles = screen_titles()
        new = [t for t in titles if t not in w["before"]]
        w["saw"], ok = apps.sign_in_seen(self.name, new, w["saw"])
        if not ok and not w["saw"] and time.time() - w["start"] > 4:           # already signed in: the address went straight to the site
            still_login, seen = apps.sign_in_seen(self.name, titles, False)
            ok = seen and not still_login
        if ok: self.done_ok(f"Arvox saw the signed-in {self.name} page in your browser"); return
        if self.check and w["saw"] and time.time() - w["start"] > 6:
            self.fail(f"{self.name} shows its sign-in page: you are signed out there. Sign in again with Retry."); return
        if time.time() - w["start"] > WAIT:
            self.fail(f"Arvox did not see you signed in to {self.name} within {WAIT // 60} minutes. Sign in in your browser, then press Retry.")

    # ------------------------------------------------------------ the agents' data apps
    def start_data(self):
        way, page, ask = apps.CONNECT.get(self.name, ("oauth", "", ""))
        body = None
        if self.check: self.say(f"Asking the agent engine whether {self.name} is connected\u2026")
        elif way == "password":
            webbrowser.open(page)
            email, ok = QInputDialog.getText(self, f"Connect {self.name}", f"Your {ask}")
            if not ok or not email.strip(): self.fail("No email was given.", retry=True); return
            secret, ok = QInputDialog.getText(self, f"Connect {self.name}", "App password from the page that just opened (hidden, kept on this PC)", QLineEdit.Password)
            if not ok or not secret.strip(): self.fail("No app password was given.", retry=True); return
            body = {"email": email.strip(), "password": secret.replace(" ", "")}
        elif way == "token":
            webbrowser.open(page)
            secret, ok = QInputDialog.getText(self, f"Connect {self.name}", f"Paste your {ask} from the page that just opened (hidden, kept on this PC)", QLineEdit.Password)
            if not ok or not secret.strip(): self.fail("No token was given.", retry=True); return
            body = {"token": secret.strip()}
        elif way == "folder":
            path = QFileDialog.getExistingDirectory(self, f"Choose {ask}")
            if not path: self.fail("No folder was chosen.", retry=True); return
            body = {"path": path}
        self.busy = True
        if not agents.engine.running(): self.say("Starting the agent engine (it can take up to a minute the first time)\u2026")
        cid = self.cid

        def work():
            self.pages.engine()
            if self.check: return ("check", None)
            if way == "oauth": return ("oauth", consent(cid))
            agents.engine.post(f"/v1/connectors/{cid}/connect", body, timeout=120)
            return ("sent", None)
        self.pages.later(work, self.after_step)

    def after_step(self, r):
        if not self.busy: return                                                # cancelled meanwhile
        if isinstance(r, Exception): self.fail(r); return
        kind, value = r
        if kind == "oauth":
            if isinstance(value, str) and value.startswith("http"):
                webbrowser.open(value); self.oauth_since = time.time()
                self.say(f"{self.name} is asking you in your browser to allow access. Allow it there; this window shows Authorized "
                         "once the connection is confirmed.", None)
                self.timer.start(); return
            self.need_client(value); return
        self.say(f"Checking with the agent engine that {self.name} works\u2026"); self.verify()

    def need_client(self, error):
        """The provider needs its own app registration once (one Google client covers Calendar, Drive, Contacts and Tasks)."""
        way, page, _ = apps.CONNECT.get(self.name, ("oauth", "", ""))
        if page: webbrowser.open(page)
        cid_text, ok = QInputDialog.getText(self, f"Connect {self.name}", f"{self.name} needs a client ID and secret first, made once on the page "
                                            "that just opened (choose \"Desktop app\").\n\nClient ID:")
        if not ok or not cid_text.strip(): self.fail(f"{self.name} needs a client ID first: {error}", retry=True); return
        secret, ok = QInputDialog.getText(self, f"Connect {self.name}", "Client secret (hidden, kept on this PC)", QLineEdit.Password)
        if not ok or not secret.strip(): self.fail("No client secret was given.", retry=True); return
        pair, cid = f"{cid_text.strip()}:{secret.strip()}", self.cid
        self.busy = True
        self.pages.later(lambda: (agents.engine.post(f"/v1/connectors/{cid}/connect", {"token": pair}, timeout=60), ("oauth", consent(cid)))[1],
                         self.after_step)

    def tick_data(self):
        """Waiting for the browser to come back from the allow-access page."""
        out = agents.relay.outcome(self.cid)
        if out and not out[0]: self.fail(out[1]); return
        if out and out[0]: self.timer.stop(); self.say(f"Checking with the agent engine that {self.name} works\u2026"); self.verify(); return
        if time.time() - getattr(self, "oauth_since", time.time()) > WAIT:
            self.fail(f"No answer came back from the browser within {WAIT // 60} minutes. Allow access there, then press Retry.")

    def verify(self):
        cid = self.cid; self.busy = True
        self.pages.later(lambda: agents.engine.get("/v1/connectors"), self.after_verify)

    def after_verify(self, r):
        if not self.busy: return
        if isinstance(r, Exception): self.fail(r); return
        row = next((c for c in r.get("connectors", []) if c.get("connector_id") == self.cid), None)
        if not row: self.fail(f"The agent engine does not know {self.name} ({self.cid}).", retry=False); return
        if row.get("connected"): self.done_ok(f"the agent engine reports {self.name} connected"); return
        self.fail(f"The agent engine reports {self.name} as not connected" + (": the step did not take." if not self.check else ". Connect it again with Retry."))


def consent(cid):
    """The allow-access address, or the error that says a client ID is needed first."""
    try: return agents.oauth_url(cid)
    except Exception as e: return e
