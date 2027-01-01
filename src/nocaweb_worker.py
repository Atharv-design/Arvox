# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Arvox's hidden browser worker: runs NVIDIA NOCA's browser controller (src/noca/browser_controller, browser-use over CDP) in its own
process, so its top-level packages `core`, `services`, `api`, `models` and `utils` never meet Arvox's modules. nocaweb.py starts it
with no console window and talks to it over stdin/stdout, one JSON object per line: there is no HTTP server and no listening port
of Arvox's own. The only port is Chrome's DevTools port, which Chrome itself opens on 127.0.0.1 (a random free port it chooses).

The browser is the person's INSTALLED Chrome (or Edge) with Arvox's own profile folder (Chrome 136+ refuses remote debugging on the
default profile). It starts without taking the focus and works in a background tab: no real mouse and no real keyboard.

Safety in this process (Arvox's own safety stays in front, in nocaweb.py): telemetry off before browser-use is imported; a password
box's text is never read or sent back; nothing is ever typed into a password box; an action runs only on the state reading it was
prepared on (lease), and only within a few seconds of it."""
import json
import os
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LEASE_SECONDS = 6.0

# ---------------------------------------------------------------- telemetry and cloud OFF, before anything of browser-use is imported
QUIET = {"ANONYMIZED_TELEMETRY": "false", "BROWSER_USE_CLOUD_SYNC": "false", "BROWSER_USE_SETUP_LOGGING": "false",
         "BROWSER_USE_LOGGING_LEVEL": "warning", "BROWSER_USE_CALCULATE_COST": "false", "BROWSER_USE_LOG_LEVEL": "WARNING"}


def quiet_env(env=None):
    env = os.environ if env is None else env
    for k, v in QUIET.items(): env[k] = v
    for k in ("BROWSER_USE_API_KEY", "BROWSER_USE_CLOUD_API_URL", "BROWSER_USE_CLOUD_UI_URL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY"):
        env.pop(k, None)
    return env


SECRET_AUTOCOMPLETE = ("current-password", "new-password", "one-time-code", "cc-number", "cc-csc", "cc-exp", "cc-exp-month", "cc-exp-year")
SECRET_WORDS = ("password", "passcode", "passwd", "otp", "cvv", "cvc", "card number", "upi pin", "mpin")


def is_secret(node_name, attrs):
    """A password box, a one-time code, or a card field: its text is never read, and nothing is typed into it here."""
    a = {str(k).lower(): str(v).lower() for k, v in (attrs or {}).items()}
    if a.get("type") == "password": return True
    if any(x in a.get("autocomplete", "") for x in SECRET_AUTOCOMPLETE): return True
    if node_name.lower() in ("input", "textarea"):
        label = " ".join(a.get(k, "") for k in ("name", "id", "aria-label", "placeholder"))
        if any(w in label for w in SECRET_WORDS): return True
    return False


KIND_BY_ROLE = {"button": "button", "link": "link", "textbox": "text box", "searchbox": "text box", "combobox": "list", "listbox": "list", "checkbox": "checkbox",
                "switch": "checkbox", "radio": "option", "option": "option", "tab": "tab", "menuitem": "menu item", "menuitemcheckbox": "menu item",
                "menuitemradio": "menu item", "slider": "slider", "treeitem": "tree item", "row": "row", "gridcell": "item", "heading": "heading"}


def flat(text):
    """Text to type with no line breaks or control characters: browser-use types "\\n" as the Enter key."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(text or ""))


def kind_of(node_name, attrs, role):
    n, a = node_name.lower(), {str(k).lower(): str(v).lower() for k, v in (attrs or {}).items()}
    r = (a.get("role") or role or "").lower()
    if r in KIND_BY_ROLE: return KIND_BY_ROLE[r]
    if n == "a": return "link"
    if n == "select": return "list"
    if n == "textarea": return "text box"
    if n == "input":
        t = a.get("type", "text")
        if t in ("checkbox",): return "checkbox"
        if t in ("radio",): return "option"
        if t in ("range",): return "slider"
        if t in ("button", "submit", "reset", "image"): return "button"
        return "text box"
    if n == "button" or n == "summary": return "button"
    if a.get("contenteditable") in ("", "true"): return "text box"
    return "button"


def no_remote_assets():
    """browser-use draws a loading animation on about:blank tabs that fetches its logo from cf.browser-use.com: a request to a third
    party that Arvox never makes. It is turned off in this process only (browser-use's files are not changed)."""
    try:
        from browser_use.browser.watchdogs import aboutblank_watchdog as ab
        async def nothing(*_a, **_k): return None
        ab.AboutBlankWatchdog._show_dvd_screensaver_on_about_blank_tabs = nothing
        ab.AboutBlankWatchdog._show_dvd_screensaver_loading_animation_cdp = nothing
        return True
    except Exception: return False


class Worker:
    def __init__(self):
        self.util, self.browser_proc, self.port, self.serial, self.lease, self.map, self.settings = None, None, 0, 0, None, {}, {}

    # ------------------------------------------------------------ the browser: the installed Chrome or Edge, Arvox's own profile
    def launch(self, s):
        import subprocess, tempfile
        exe, profile = s["exe"], s["profile"]
        os.makedirs(profile, mode=0o700, exist_ok=True)
        port_file = os.path.join(profile, "DevToolsActivePort")
        try: os.remove(port_file)
        except OSError: pass
        args = [exe, f"--user-data-dir={profile}", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
                "--no-first-run", "--no-default-browser-check", "--disable-component-update", "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding", "--disable-features=CalculateNativeWinOcclusion", f"--window-size={s.get('width', 1366)},{s.get('height', 900)}"]
        if s.get("headless"): args.append("--headless=new")
        elif s.get("offscreen", True): args.append("--window-position=-32000,-32000")        # works in the background; "show Arvox browser" brings it on the screen
        if hasattr(os, "geteuid") and os.geteuid() == 0: args.append("--no-sandbox")          # only in Linux test containers running as root
        args.append("about:blank")
        flags, info = 0, None
        if os.name == "nt":
            flags = 0x08000000 | 0x00000200                                                  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
            info = subprocess.STARTUPINFO(); info.dwFlags |= 1; info.wShowWindow = 4          # STARTF_USESHOWWINDOW, SW_SHOWNOACTIVATE: never takes the focus
        log = open(os.path.join(s.get("logs", tempfile.gettempdir()), "arvox-browser.log"), "ab")
        self.browser_proc = subprocess.Popen(args, stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=flags, startupinfo=info, close_fds=True)
        if s.get("pidfile"):                                                                 # Arvox can end this Chrome even if this worker hangs before it answers
            try:
                with open(s["pidfile"], "w", encoding="utf-8") as f: f.write(str(self.browser_proc.pid))
            except OSError: pass
        end = time.time() + 30
        while time.time() < end:
            if self.browser_proc.poll() is not None: raise RuntimeError("the browser closed at start")
            try:
                with open(port_file, encoding="utf-8") as f: first = f.readline().strip()
                if first.isdigit(): self.port = int(first); break
            except OSError: pass
            time.sleep(.1)
        if not self.port: raise RuntimeError("the browser did not open its local DevTools port")
        return self.port

    def noca_env(self, s):
        """NOCA's own configuration, through its documented environment variables (core/config.py, services/browser_controller.py)."""
        env = quiet_env()
        env.update(BROWSER_CDP_URL=f"http://127.0.0.1:{self.port}", BROWSER_DISABLE_SECURITY="false", BROWSER_BYPASS_CSP="false",
                   BROWSER_HEADLESS="true" if s.get("headless") else "false", BROWSER_USER_DATA_DIR=s["profile"], BROWSER_EXECUTABLE_PATH=s["exe"],
                   BROWSER_DOWNLOADS_PATH=s["downloads"], NOCA_BROWSER_ROOT=s["root"], MAX_SESSIONS="1", BROWSER_USE_CONFIG_DIR=os.path.join(s["root"], "browser-use"),
                   NOCA_LOG_DIR=s.get("logs", s["root"]), NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
        return env

    async def start(self, s):
        if self.util is not None: return {"port": self.port, "again": True, "pid": self.browser_proc.pid if self.browser_proc else 0}
        self.settings = s
        quiet_env()
        self.launch(s)
        self.noca_env(s)
        noca = s["noca"]                                                                     # src/noca: NVIDIA's files, unchanged
        for p in (os.path.join(noca, "browser_controller"), noca):
            if p not in sys.path: sys.path.insert(0, p)
        no_remote_assets()
        from services.browser_controller import BrowserUseUtil                              # NOCA's browser service (it reads core.config at import)
        from core.config import config
        # NOCA's "Linux shared-CDP mode" is for its own persistent Chromium on Linux with browser-use 0.11. Arvox ships NOCA's
        # Windows pin (browser-use 0.9.1) and launches a browser per worker with its own profile: that is NOCA's Windows path, used
        # on every system (on Windows this returns False anyway).
        BrowserUseUtil._is_linux_shared_cdp_mode = lambda self: False
        bc = config.browser_config
        if bc is not None:                                                                   # the shipped config.toml's launch flags are for NOCA's own Chromium; Arvox launched Chrome itself
            bc.extra_chromium_args = []; bc.disable_security = False; bc.bypass_csp = False
        self.util = BrowserUseUtil(session_id="arvox", downloads_path=s["downloads"])
        r = await self.util.go_to_url(s.get("url") or "about:blank")
        if r.error: raise RuntimeError(r.error)
        await self.visible_tab()
        return {"port": self.port, "pid": self.browser_proc.pid}

    async def focus(self):
        browser = await self.util._ensure_browser()
        return browser, (getattr(browser, "agent_focus", None) or await browser.get_or_create_cdp_session())

    async def only_tab(self):
        """Closes the empty start tab, so the tab Arvox works in is the window's visible tab (Chrome draws, and so can show in a
        screenshot, only a window's visible tab)."""
        try:
            browser, focus = await self.focus()
            got = await focus.cdp_client.send.Target.getTargets()
            for t in got.get("targetInfos", []):
                if t.get("type") == "page" and t.get("targetId") != focus.target_id and t.get("url") in ("about:blank", "chrome://newtab/", "chrome://new-tab-page/"):
                    await focus.cdp_client.send.Target.closeTarget(params={"targetId": t["targetId"]})
        except Exception: pass

    async def visible_tab(self):
        """Makes the tab Arvox works in the visible tab of the Arvox window (inside that window only; the window stays where it is)."""
        try:
            browser, focus = await self.focus()
            await focus.cdp_client.send.Target.activateTarget(params={"targetId": focus.target_id})
        except Exception: pass

    # ------------------------------------------------------------ reading
    async def _summary(self):
        browser = await self.util._ensure_browser()
        state = await browser.get_browser_state_summary(include_screenshot=False)
        self.serial += 1
        self.map = dict(state.dom_state.selector_map) if state and state.dom_state else {}
        return browser, state

    def describe(self, index, node):
        attrs = dict(getattr(node, "attributes", None) or {})
        ax = getattr(node, "ax_node", None)
        role = getattr(ax, "role", None) or ""
        name = (getattr(ax, "name", None) or "").strip()
        tag = (getattr(node, "node_name", "") or "").lower()
        secret = is_secret(tag, attrs)
        text = ""
        try: text = " ".join((node.get_all_children_text() or "").split())
        except Exception: pass
        if not name:
            if secret: name = attrs.get("aria-label") or attrs.get("placeholder") or attrs.get("name") or "password"          # never its value
            else: name = attrs.get("aria-label") or text or attrs.get("placeholder") or attrs.get("title") or attrs.get("alt") or attrs.get("name") or attrs.get("value", "")
        name = " ".join(str(name).split())[:200]
        kind = kind_of(tag, attrs, role)
        pos = getattr(node, "absolute_position", None)
        box = [int(pos.x), int(pos.y), int(pos.x + pos.width), int(pos.y + pos.height)] if pos else [0, 0, 0, 0]
        state = ""
        if kind == "checkbox":                                                               # the live state from the accessibility tree, else the attribute
            live = next((str(getattr(pr, "value", "")).lower() for pr in (getattr(ax, "properties", None) or []) if str(getattr(pr, "name", "")).lower() == "checked"), None)
            on = live in ("true", "mixed") if live is not None else ("checked" in attrs or str(attrs.get("aria-checked", "")).lower() == "true")
            state = "on" if on else "off"
        value = "" if secret else str(attrs.get("value", ""))[:300]
        fp = {"tag": tag, "kind": kind, "name": name, "id": attrs.get("id", ""), "nm": attrs.get("name", ""), "href": attrs.get("href", "")[:300], "type": attrs.get("type", "")}
        return {"n": int(index), "name": name, "kind": kind, "box": box, "secret": secret, "value": value, "state": state, "href": fp["href"],
                "hint": "" if secret else attrs.get("placeholder", "")[:100], "aid": attrs.get("id", "")[:80], "fp": fp, "visible": bool(getattr(node, "is_visible", True))}

    async def window_origin(self, browser):
        """Where the page's top-left corner is on the screen and its zoom, so the ghost pointer can point when the window is visible."""
        try:
            focus = getattr(browser, "agent_focus", None) or await browser.get_or_create_cdp_session()
            r = await focus.cdp_client.send.Runtime.evaluate(params={"expression": "JSON.stringify([screenX, screenY, outerWidth - innerWidth, outerHeight - innerHeight, devicePixelRatio, document.visibilityState])", "returnByValue": True}, session_id=focus.session_id)
            x, y, bw, bh, dpr, vis = json.loads(r["result"]["value"])
            k = float(dpr or 1)                                                                 # screenX/Y are in the page's own pixels: times the zoom, as the boxes are
            return {"x": int(round((x + bw / 2) * k)), "y": int(round((y + bh - bw / 2) * k)), "scale": k, "visible": vis == "visible" and x > -10000 and y > -10000}
        except Exception:
            return {"x": 0, "y": 0, "scale": 1.0, "visible": False}

    async def read(self, a):
        browser, state = await self._summary()
        items = [self.describe(i, n) for i, n in sorted(self.map.items())]
        text = ""
        if a.get("text", True):
            r = await self.util.get_page_content()                                           # NOCA's clean page text
            text = "" if r.error else str(r.output)
        most = int(a.get("most", 12000))
        tabs = [{"id": t.target_id, "url": t.url, "title": t.title} for t in (state.tabs or [])]
        focus = getattr(browser, "agent_focus", None)
        return {"serial": self.serial, "url": state.url, "title": state.title, "items": items, "text": text[:most], "cut": len(text) > most, "tabs": tabs,
                "tab": getattr(focus, "target_id", "") if focus else "", "above": state.pixels_above, "below": state.pixels_below, "origin": await self.window_origin(browser)}

    # ------------------------------------------------------------ acting: prepare on a fresh reading, commit only on that reading
    def match(self, fp, index):
        same = [(i, d) for i, d in ((i, self.describe(i, n)) for i, n in self.map.items()) if all(d["fp"].get(k) == v for k, v in fp.items() if k in ("tag", "kind", "name", "id", "nm", "href", "type"))]
        if len(same) == 1: return same[0][1], 1
        if len(same) > 1:
            at = [d for i, d in same if i == index]
            return (at[0] if at else None), len(same)
        return None, 0

    async def prepare(self, a):
        browser, state = await self._summary()
        found, count = self.match(a.get("fp") or {}, int(a.get("n", -1)))
        submits = await self.form_submits(self.map.get(found["n"])) if found and a.get("do") == "enter" else None
        label = await self.label_now(self.map.get(found["n"])) if found else None
        self.lease = {"serial": self.serial, "at": time.time(), "n": found["n"] if found else None, "submits": submits, "label": label}
        return {"lease": self.serial, "url": state.url, "title": state.title, "found": found, "count": count, "submits": submits, "origin": await self.window_origin(browser)}

    FORM_JS = """function(){var f=this.form||(this.closest&&this.closest('form'));if(!f)return JSON.stringify(null);var out=[];
Array.prototype.forEach.call(f.elements,function(b){var t=(b.getAttribute('type')||'').toLowerCase(),g=b.tagName;
if(!((g=='BUTTON'&&(t==''||t=='submit'))||(g=='INPUT'&&(t=='submit'||t=='image'))))return;
out.push(String(b.getAttribute('aria-label')||b.innerText||b.value||b.title||b.alt||'').replace(/\\s+/g,' ').trim().slice(0,100));});
return JSON.stringify({submits:out,action:String(f.getAttribute('action')||'')});}"""

    LABEL_JS = "function(){return JSON.stringify(String(this.getAttribute&&this.getAttribute('aria-label')||this.innerText||(this.tagName=='INPUT'&&/^(submit|button|reset|image)$/i.test(this.type)?this.value:'')||this.title||'').replace(/\\s+/g,' ').trim().slice(0,200))}"

    async def js_on(self, node, fn):
        """Runs a small function on the element itself (its own frame), returns its JSON answer. Raises when it cannot."""
        browser = await self.util._ensure_browser()
        s = await browser.cdp_client_for_node(node)
        r = await s.cdp_client.send.DOM.resolveNode(params={"backendNodeId": node.backend_node_id}, session_id=s.session_id)
        v = await s.cdp_client.send.Runtime.callFunctionOn(params={"functionDeclaration": fn, "objectId": r["object"]["objectId"], "returnByValue": True}, session_id=s.session_id)
        if v.get("exceptionDetails"): raise RuntimeError("the element could not be read")
        return json.loads(v["result"]["value"])

    async def label_now(self, node):
        """The element's label as the page shows it this moment (checked again just before the action: a label changed by the page's
        script between prepare and commit stops the action)."""
        if node is None: return None
        try: return await self.js_on(node, self.LABEL_JS)
        except Exception: return None

    async def form_submits(self, node):
        """What Enter in this box would press: the labels of its form's submit buttons (implicit submission), and the form's action when
        it has none. None when the box is in no form. Raises when it cannot be read: then Enter is not pressed."""
        if node is None: return None
        return await self.js_on(node, self.FORM_JS)

    async def commit(self, a):
        L = self.lease; self.lease = None                                                    # a lease is used once
        if not L or L["serial"] != a.get("lease") or L["serial"] != self.serial: return {"refused": "stale", "why": "the page was read again since; look again"}
        if time.time() - L["at"] > LEASE_SECONDS: return {"refused": "stale", "why": "the reading is too old; look again"}
        n, do = L["n"], a.get("do")
        if n is None: return {"refused": "gone", "why": "it is no longer on the page"}
        node = self.map.get(n)
        d = self.describe(n, node) if node is not None else None
        if d is None: return {"refused": "gone", "why": "it is no longer on the page"}
        u = self.util
        if do in ("type", "enter", "paste") and d["secret"]: return {"refused": "secret", "why": "never a password box"}
        if L.get("label") is None or await self.label_now(node) != L["label"]: return {"refused": "gone", "why": "it changed since it was checked"}
        if do in ("copy", "paste"): return {"refused": "verb", "why": "the clipboard is not used in the background browser"}          # NOCA's copy/paste use the person's clipboard and bring the window to the front
        if do == "enter":                                                                    # Enter presses the form's default button: the same buttons as checked in nocaweb.py
            try: now = await self.form_submits(node)
            except Exception: return {"refused": "gone", "why": "the form around it could not be read, so Enter was not pressed"}
            if now != L.get("submits"): return {"refused": "gone", "why": "the form around it changed since it was checked"}
        if do == "press": r = await u.click_element(n)
        elif do in ("type", "enter"):
            r = await u.input_text(n, flat(a.get("text", "")))          # a newline would be typed as Enter (browser-use) and could submit a form
            if not r.error and do == "enter": r = await self.press_enter()
        elif do == "options": r = await u.get_dropdown_options(n)
        elif do == "select":
            r = await u.get_dropdown_options(n)
            if not r.error:
                want = str(a.get("text", "")).strip().lower(); opts = r.output
                if isinstance(opts, str):
                    try: opts = json.loads(opts)
                    except ValueError: opts = {}
                options = (opts or {}).get("options", []) if isinstance(opts, dict) else []
                if isinstance(options, str):
                    try: options = json.loads(options)
                    except ValueError: options = []
                pick = [o for o in options if isinstance(o, dict) and str(o.get("text", "")).strip().lower() == want]
                if len(pick) != 1: return {"refused": "option", "why": "that choice is not in the list" if not pick else "two choices have that name"}
                r = await u.select_dropdown_option(n, str(pick[0]["index"]))
        elif do in ("scroll_down", "scroll_up"): r = await self.scroll_event(do[7:], int(a.get("text") or 400) if str(a.get("text") or "").isdigit() else 400, node)
        elif do == "copy": r = await u.copy_element_text(n)
        elif do == "paste": r = await u.paste_text(n)
        else: return {"refused": "verb", "why": f"{do} is not done in the background browser"}
        return {"ok": not r.error, "error": r.error, "output": r.output if isinstance(r.output, (str, dict, list, int, float, bool)) or r.output is None else str(r.output), "rejection": getattr(r, "rejection", None)}

    async def scroll_event(self, direction, amount, node):
        """One list or the page scrolled without the mouse (browser-use's ScrollEvent, as NOCA uses it)."""
        from browser_use.browser.events import ScrollEvent
        async with self.util.lock:
            browser = await self.util._ensure_browser()
            ev = ScrollEvent(direction=direction, amount=int(amount), node=node)
            await browser.event_bus.dispatch(ev)
            await ev.event_result(raise_if_any=True, raise_if_none=False)
        class R: error, output = None, f"Scrolled {direction} by {int(amount)}"
        return R()

    async def settled(self, most=1.5):
        """A wheel scroll glides: waits until the page stops moving, so the next reading sees where it ended."""
        import asyncio
        try:
            browser, focus = await self.focus()
            last, end = None, time.time() + most
            while time.time() < end:
                r = await focus.cdp_client.send.Runtime.evaluate(params={"expression": "[scrollX, scrollY].join()", "returnByValue": True}, session_id=focus.session_id)
                now = r.get("result", {}).get("value")
                if now == last: return
                last = now; await asyncio.sleep(.12)
        except Exception: pass

    async def press_enter(self):
        """Enter in the focused box, through CDP in the tab (no real keyboard). It carries the "\\r" character, so a form is submitted
        the way a person's Enter submits it."""
        browser = await self.util._ensure_browser()
        focus = await browser.get_or_create_cdp_session()
        for kind in ("keyDown", "keyUp"):
            p = {"type": kind, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13}
            if kind == "keyDown": p["text"] = "\r"
            await focus.cdp_client.send.Input.dispatchKeyEvent(params=p, session_id=focus.session_id)
        class R: error, output = None, "Pressed Enter"
        return R()

    # ------------------------------------------------------------ page-level operations (NOCA's own methods)
    async def op(self, name, a):
        u = self.util
        if name == "go": r = await u.go_to_url(str(a["url"]))
        elif name == "back": r = await u.go_back()
        elif name == "refresh": r = await u.refresh()
        elif name == "scroll":
            y = int(a.get("y", 500))
            # NOCA's scroll() hands browser-use a negative amount for "up", which browser-use 0.9.1 turns into a scroll down; up is
            # sent with a positive amount here, through the same browser-use event NOCA uses.
            r = await u.scroll(int(a.get("x", 0)), y) if y > 0 else await self.scroll_event("up", -y or 500, None)
            await self.settled()
        elif name == "scroll_to_text":
            r = await u.scroll_to_text(str(a["text"])); await self.settled()
        elif name == "text": r = await u.get_page_content()
        elif name == "state":
            r = await u.get_current_state()
            if not r.error and isinstance(r.output, dict): r.output = {k: v for k, v in r.output.items() if k != "help"}
        elif name == "screenshot": r = await u.screenshot(); return {"ok": not r.error and bool(r.screenshot), "error": r.error, "screenshot": r.screenshot}
        elif name == "new_tab": r = await u.create_new_tab(a.get("url") or "data:text/html,<title>New tab</title>")
        elif name == "switch_tab":
            r = await u.switch_tab(str(a["id"]))
            if not r.error: await self.visible_tab()
        elif name == "close_tab": r = await u.close_tab(str(a["id"]))
        elif name == "downloads": r = await u.get_all_downloads()
        elif name == "download_progress": r = await u.get_download_progress(str(a["id"]))
        elif name == "download_status": r = await u.get_download_status(str(a["id"]))
        elif name == "show": return await self.show(a)
        else: return {"ok": False, "error": f"unknown operation {name}"}
        out = r.output
        if not isinstance(out, (str, dict, list, int, float, bool)) and out is not None: out = str(out)
        return {"ok": not r.error, "error": r.error, "output": out}

    async def show(self, a):
        """Brings Arvox's browser window onto the screen (to log in once), or sends it away again."""
        browser = await self.util._ensure_browser()
        focus = getattr(browser, "agent_focus", None) or await browser.get_or_create_cdp_session()
        c = focus.cdp_client
        w = await c.send.Browser.getWindowForTarget(params={"targetId": focus.target_id})
        if a.get("max") and a.get("on", True):                                                  # a job on the screen: the whole screen, like the person's own browser
            await c.send.Browser.setWindowBounds(params={"windowId": w["windowId"], "bounds": {"left": 0, "top": 0, "windowState": "normal"}})
            bounds = {"windowState": "maximized"}
        else: bounds = {"left": 80, "top": 60, "windowState": "normal"} if a.get("on", True) else {"left": -32000, "top": -32000, "windowState": "normal"}
        await c.send.Browser.setWindowBounds(params={"windowId": w["windowId"], "bounds": bounds})
        if a.get("on", True): await c.send.Page.bringToFront(session_id=focus.session_id)
        return {"ok": True}

    async def stop(self):
        try:
            if self.util is not None: await self.util.cleanup()
        except Exception: pass
        try:
            if self.browser_proc is not None and self.browser_proc.poll() is None:
                self.browser_proc.terminate()
                try: self.browser_proc.wait(5)
                except Exception: self.browser_proc.kill()
        except Exception: pass
        self.util = None
        return {"ok": True}


def watch_parent():
    """When Arvox ends (even killed), this worker and its Chrome end too, so no Chrome is left with an open DevTools port."""
    try: parent = int(os.environ.get("ARVOX_PARENT_PID") or 0)
    except ValueError: parent = 0
    if parent <= 0: return

    def gone():
        if os.name == "nt":
            import ctypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.OpenProcess.restype = ctypes.c_void_p; k.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
            k.WaitForSingleObject.restype = ctypes.c_uint32; k.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
            k.CloseHandle.argtypes = (ctypes.c_void_p,)
            h = k.OpenProcess(0x00100000, 0, parent)                                           # SYNCHRONIZE
            if not h: return True
            try: return k.WaitForSingleObject(h, 0) == 0                                       # WAIT_OBJECT_0: the process ended
            finally: k.CloseHandle(h)
        try: os.kill(parent, 0); return os.getppid() != parent
        except OSError: return True

    def loop():
        while True:
            time.sleep(2)
            try:
                if not gone(): continue
            except Exception: continue
            p = WORKER[0].browser_proc if WORKER else None
            try:
                if p is not None and p.poll() is None:
                    if os.name == "nt":
                        import subprocess
                        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=0x08000000, timeout=10)
                    else: p.kill()
            except Exception: pass
            os._exit(0)
    threading.Thread(target=loop, daemon=True).start()


WORKER = []


async def serve(inp, out):
    import asyncio
    w = Worker(); loop = asyncio.get_running_loop(); WORKER[:] = [w]
    while True:
        line = await loop.run_in_executor(None, inp.readline)
        if not line: break
        try: msg = json.loads(line)
        except ValueError: continue
        rid, op, a = msg.get("id"), msg.get("op"), msg.get("args") or {}
        try:
            if op == "start": res = await w.start(a)
            elif op == "read": res = await w.read(a)
            elif op == "prepare": res = await w.prepare(a)
            elif op == "commit": res = await w.commit(a)
            elif op == "stop": res = await w.stop()
            elif op == "ping": res = {"ok": True, "pid": os.getpid(), "telemetry": os.environ.get("ANONYMIZED_TELEMETRY")}
            elif op == "modules": res = {"modules": sorted({m.split(".")[0] for m in sys.modules})}
            elif w.util is None: raise RuntimeError("the browser is not started")
            else: res = await w.op(op, a)
            reply = {"id": rid, "ok": True, "result": res}
        except Exception as e:
            reply = {"id": rid, "ok": False, "error": f"{type(e).__name__}: {e}"[:500]}
        out.write(json.dumps(reply, default=str) + "\n"); out.flush()
        if op == "stop": break
    await w.stop()


def main():
    quiet_env()
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != HERE]          # Arvox's own modules stay out of this process
    at = next((i for i, q in enumerate(sys.path) if {"site-packages", "dist-packages"} & set(q.replace("\\", "/").split("/"))), len(sys.path))
    for p in [p for p in sys.argv[1:] if os.path.isdir(p) and p not in sys.path]:        # the Browser Pack's site-packages, given by nocaweb.py: after the
        sys.path.insert(at, p); at += 1                                                      # standard library (a pack module never shadows it), before other site-packages
    watch_parent()
    proto = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)                          # the answers go on the original stdout ...
    os.dup2(2, 1); sys.stdout = sys.stderr                                                    # ... and anything a library prints goes to the log
    import asyncio, logging
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    if os.name == "nt": asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(serve(sys.stdin, proto))


if __name__ == "__main__":
    main()
