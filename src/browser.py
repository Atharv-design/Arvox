"""The link to Arvox's Chrome / Edge extension (0.43.0): read the page in front and act on it by the page's own elements.

Chrome starts Arvox's small native host (bridge_host.py) when the extension asks for it; only this extension's ID is allowed in the
host's registration. The host connects to the running Arvox on 127.0.0.1 and proves itself with a random token that is kept in a
DPAPI-sealed file (only this Windows account can read it). Nothing listens on the network, and there is no debugging port.

A reading gives the page's buttons, links, boxes and short texts with their accessible names, as numbered rows like the Windows
reading (look.Thing), so the job, the firewall and every check work the same. Each row remembers the reading's token: an old number
can never press something new. Acting is always checked again inside the page (still there, same name, visible, not covered)."""
import hmac
import json
import os
import secrets
import socket
import struct
import sys
import threading
import time
import uuid

from ai import Problem

NAME = "com.arvox.bridge"
EXT_ID = "ddiohalciaheiieklpcigfpaegfolife"            # fixed by the "key" in extension/manifest.json (loaded unpacked)
STORE = {                                                 # the IDs the stores give the same extension; filled in after the first upload
    "chrome": {"id": "", "url": "https://chromewebstore.google.com/detail/{id}"},
    "edge": {"id": "", "url": "https://microsoftedge.microsoft.com/addons/detail/{id}"},
}
EXT_IDS = [EXT_ID] + [v["id"] for v in STORE.values() if v["id"]]
HERE = os.path.dirname(os.path.abspath(__file__))
KINDS = {"button": "button", "link": "link", "text box": "text box", "checkbox": "checkbox", "option": "option", "tab": "tab",
         "menu item": "menu item", "list": "list", "slider": "slider", "tree item": "tree item", "item": "item", "row": "row", "heading": "heading", "text": "text"}
BROWSERS = ("chrome.exe", "msedge.exe")


def home():
    import vault
    return vault.HOME


# ---------------------------------------------------------------- framing (the same as Chrome's native messaging: 4-byte length, then JSON)
def send_frame(sock, obj):
    data = json.dumps(obj).encode("utf-8")
    sock.sendall(struct.pack("<I", len(data)) + data)


def read_frame(sock, most=16_000_000):
    head = b""
    while len(head) < 4:
        part = sock.recv(4 - len(head))
        if not part: raise ConnectionError("closed")
        head += part
    n = struct.unpack("<I", head)[0]
    if n > most: raise ConnectionError("too big")
    body = b""
    while len(body) < n:
        part = sock.recv(min(65536, n - len(body)))
        if not part: raise ConnectionError("closed")
        body += part
    return json.loads(body.decode("utf-8"))


def hangup(sock):
    """Ends a link so the other side sees it at once (a plain close() does not wake a thread that is waiting on the socket)."""
    try: sock.shutdown(socket.SHUT_RDWR)
    except OSError: pass
    try: sock.close()
    except OSError: pass


# ---------------------------------------------------------------- the Arvox side
class Link:
    """One browser's host (Chrome and Edge each start their own)."""
    def __init__(self, sock, n):
        self.sock, self.n, self.version, self.lock, self.pending, self.since = sock, n, "", threading.Lock(), {}, time.time()


class Bridge:
    def __init__(self):
        self.lock, self.links, self.server, self.count, self.seen = threading.Lock(), {}, None, 0, 0.0

    @property
    def connected(self): return bool(self.links)

    @property
    def client(self):
        """The newest link's socket (tests, and the old single-browser callers)."""
        with self.lock: return max(self.links.values(), key=lambda x: x.since).sock if self.links else None

    @property
    def version(self):
        with self.lock: return max(self.links.values(), key=lambda x: x.since).version if self.links else ""

    def start(self):
        """Listens on 127.0.0.1 only, writes the port and a fresh token for the host, and registers the host with Chrome and Edge."""
        import vault
        self.token = secrets.token_hex(24)
        self.server = socket.socket(); self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", 0)); self.server.listen(4)
        port = self.server.getsockname()[1]
        os.makedirs(home(), exist_ok=True)
        vault.write_sealed(os.path.join(home(), "bridge.sealed"), json.dumps({"port": port, "token": self.token, "pid": os.getpid()}).encode())
        threading.Thread(target=self.accept, daemon=True).start()
        try: register()
        except Exception: pass
        return self

    def accept(self):
        while True:
            try: c, addr = self.server.accept()
            except OSError: return
            if addr[0] != "127.0.0.1": c.close(); continue
            threading.Thread(target=self.serve, args=(c,), daemon=True).start()

    def serve(self, c):
        try:
            c.settimeout(5); first = read_frame(c, 4096); c.settimeout(None)
            if not hmac.compare_digest(str(first.get("token", "")), self.token): hangup(c); return          # not our host
        except Exception:
            hangup(c); return
        with self.lock:
            if len(self.links) >= 6: hangup(c); return                      # a few browsers at most
            self.count += 1; link = Link(c, self.count); self.links[link.n] = link
        try:
            while True:
                msg = read_frame(c)
                self.seen = time.time()
                if msg.get("hello"): link.version = str(msg.get("version", ""))[:20]; continue
                box = link.pending.get(msg.get("id"))
                if box: box["answer"] = msg; box["event"].set()
        except Exception: pass
        finally:
            with self.lock: self.links.pop(link.n, None)
            hangup(c)
            for box in list(link.pending.values()):
                box.setdefault("answer", {"ok": False, "error": "the extension went away"}); box["event"].set()

    def all(self):
        with self.lock: return sorted(self.links.values(), key=lambda x: -x.since)

    def request(self, op, args=None, timeout=8.0, tab=None, link=None):
        """One request to the page in front of one browser (link number; the newest when not given). Raises Problem when the
        extension is not there or does not answer. Gives up at once when the task it belongs to is stopped."""
        import tasks
        with self.lock:
            L = self.links.get(link) if link is not None else (max(self.links.values(), key=lambda x: x.since) if self.links else None)
        if L is None: raise Problem("The Arvox browser extension is not connected", "net")
        rid = uuid.uuid4().hex; box = {"event": threading.Event()}
        L.pending[rid] = box
        try:
            with L.lock: send_frame(L.sock, {"id": rid, "op": op, "args": args or {}, "tab": tab})
            token, end = tasks.current(), time.time() + timeout
            while not box["event"].wait(.1):
                if token is not None and token.cancelled: raise Problem("Stopped", "bad")
                if time.time() > end: raise Problem("The browser did not answer in time", "net")
            ans = box["answer"]; ans["link"] = L.n
            return ans
        except OSError:
            with self.lock: self.links.pop(L.n, None)
            hangup(L.sock)
            raise Problem("The Arvox browser extension is not connected", "net")
        finally: L.pending.pop(rid, None)

    def stop(self):
        try: self.server and self.server.close()
        except OSError: pass
        for L in self.all(): hangup(L.sock)


bridge = Bridge()


def ready(window_title=""):
    """The extension answers, and (when a title is given) the tab it sees is the window in front."""
    return bridge.connected


# ---------------------------------------------------------------- registration with Chrome and Edge (per user, no admin)
def host_manifest(path):
    return {"name": NAME, "description": "Arvox voice assistant", "path": path, "type": "stdio", "allowed_origins": [f"chrome-extension://{x}/" for x in EXT_IDS]}


def register():
    """Writes the host's manifest and points Chrome's and Edge's per-user registry keys at it (done at every start, so updates and a
    moved install folder heal themselves)."""
    folder = os.path.join(home(), "bridge"); os.makedirs(folder, exist_ok=True)
    launcher = os.path.join(HERE, "bridge_host.bat" if os.name == "nt" else "bridge_host.sh")
    if os.name == "nt":                                   # a launcher in Arvox's own folder, with full paths: the install folder may have spaces in it
        python = os.path.join(os.path.dirname(HERE), "runtime", "python.exe")
        if not os.path.isfile(python): python = sys.executable.replace("pythonw.exe", "python.exe")
        mine = os.path.join(folder, "arvox-bridge.bat")
        text = f'@echo off\r\n"{python}" -u "{os.path.join(HERE, "bridge_host.py")}" %*\r\n'
        try:
            with open(mine, "r", encoding="utf-8") as f: same = f.read() == text
        except OSError: same = False
        if not same:
            with open(mine, "w", encoding="utf-8", newline="") as f: f.write(text)
        launcher = mine
    path = os.path.join(folder, NAME + ".json")
    with open(path, "w", encoding="utf-8") as f: json.dump(host_manifest(launcher), f, indent=1)
    if os.name != "nt": return path
    import winreg
    for key in (r"Software\Google\Chrome\NativeMessagingHosts\\" + NAME, r"Software\Microsoft\Edge\NativeMessagingHosts\\" + NAME,
                r"Software\Chromium\NativeMessagingHosts\\" + NAME, r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\\" + NAME):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k: winreg.SetValueEx(k, "", 0, winreg.REG_SZ, path)
        except OSError: pass
    return path


def store_page(browser="chrome"):
    """The extension's page in the browser's own store, or "" while it is not listed yet."""
    v = STORE.get(browser) or {}
    return v["url"].format(id=v["id"]) if v.get("id") else ""


def extension_folder():
    """Where the extension's files are, for the person to load once (chrome://extensions, Developer mode, Load unpacked)."""
    for p in (os.path.join(HERE, "extension"), os.path.join(os.path.dirname(HERE), "extension")):
        if os.path.isfile(os.path.join(p, "manifest.json")): return p
    return ""


# ---------------------------------------------------------------- pages as rows
def page(window=0, title=""):
    """The page in front as a guide.Page whose rows are look.Thing objects with a .web = (token, n, tab) handle. Raises Problem."""
    import guide, look
    links = bridge.all()
    if not links: raise Problem("The Arvox browser extension is not connected", "net")
    ans, why, fits = None, "The page could not be read", []
    for L in links:                                                   # Chrome and Edge both open: the one whose tab is the window in front
        try: a = bridge.request("read", timeout=10, link=L.n)
        except Problem as e: why = str(e); continue
        if not a.get("ok"): why = a.get("error") or why; continue
        pt = ((a.get("result") or {}).get("page") or {}).get("title") or a.get("title") or ""
        if not title or same_title(pt, title): fits.append(a)
        else: why = "The browser tab in front is not the window Arvox sees"
    if len(fits) > 1 and window: fits = [a for a in fits if inside(window, ((a.get("result") or {}).get("page") or {}).get("origin"))] or []          # two browsers, one title: the window's place decides
    if len(fits) != 1: raise Problem(why if not fits else "Two browser windows show the same page; Arvox uses Windows' reading", "net")
    ans = fits[0]
    p = (ans.get("result") or {}).get("page") or {}
    rows = []
    o = p.get("origin") or {}
    ox, oy, sc = int(o.get("x") or 0), int(o.get("y") or 0), float(o.get("scale") or 1)
    at = lambda b: tuple(int(round(v * sc)) + (ox if i % 2 == 0 else oy) for i, v in enumerate((list(b) + [0, 0, 0, 0])[:4]))       # page pixels to screen pixels
    for it in p.get("items", []):
        kind = KINDS.get(it.get("kind"), "button")
        b = at(it.get("box") or [0, 0, 0, 0])
        t = look.Thing(str(it.get("name") or "")[:200], kind, b, "", bool(it.get("secret")), None, window, str(it.get("hint") or ""))
        t.off, t.state, t.value = bool(it.get("off")), str(it.get("state") or ""), "" if it.get("secret") else str(it.get("value") or "")
        t.web = (p.get("token"), int(it["n"]), ans.get("tab"), ans.get("link")); t.href = it.get("href", "")
        rows.append(t)
    for ln in p.get("lines", []):
        b = at(ln.get("box") or [0, 0, 0, 0])
        t = look.Thing(str(ln.get("name") or "")[:200], "text", b, "", False, None, window, "")
        t.off, t.state, t.value = False, "", ""
        rows.append(t)
    rows.sort(key=lambda t: (t.box[1], t.box[0]))                    # reading order, like the Windows reading
    prog = "msedge.exe" if "edge" in (title or "").lower() else "chrome.exe"
    out = guide.Page(str(p.get("title") or ans.get("title") or ""), prog, rows)
    out.url, out.web, out.canvas = p.get("url", ""), True, bool(p.get("canvas_app"))
    out.closed_frames, out.dialog, out.more = int(p.get("frames_closed") or 0), str(p.get("dialog") or ""), bool(p.get("more"))
    return out


def web_page(window, program, title):
    """The extension's reading of the browser window in front, or None when Windows' own reading should be used instead:
    the extension is not connected, the page cannot be read by it (a canvas app like Google Docs, a bank page, a browser page),
    or the tab it sees is not this window."""
    if program not in BROWSERS or not bridge.connected: return None
    try: pg = page(window, title)
    except Problem: return None
    if pg.canvas or not any(t.kind != "text" for t in pg.rows): return None
    return pg


DO = {"press": "press", "double": "double", "switch": "switch", "hover": "hover", "type": "type", "enter": "enter"}


def perform(do, thing, words, check):
    """auto.perform for a row read by the extension. Raises Problem("...", "again") with the page's reason when it refuses."""
    if do not in DO: raise Problem("that cannot be done on a web page this way. Choose press or type", "again")
    check()
    try:
        return act(thing, DO[do], words if do in ("type", "enter") else "", words if do == "switch" else "")
    except Problem as p:
        if p.kind == "net": raise Problem("the browser link dropped; look again", "again")
        raise


def highlight(thing, ms=2500):
    """A ring around the web element that a yes card is about to ask for (best effort, never raises)."""
    try:
        token, n, tab, link = (tuple(thing.web) + (None,))[:4]
        bridge.request("show", {"n": n, "token": token, "name": thing.name, "ms": ms}, timeout=3, tab=tab, link=link)
    except Exception: pass


def inside(window, origin):
    """True when the page's top-left corner (screen pixels) is inside this window."""
    try:
        import ctypes, look
        r = look.w.RECT(); look.USER.GetWindowRect(window, ctypes.byref(r))
        return r.left - 16 <= int(origin["x"]) <= r.right and r.top - 16 <= int(origin["y"]) <= r.bottom
    except Exception: return False


def same_title(page_title, window_title):
    """The browser window's title is the page title plus " - Google Chrome" (or Edge's name), sometimes cut short."""
    a = " ".join(page_title.lower().split())[:40]; b = " ".join(window_title.lower().split())
    return bool(a) and (a in b or b.startswith(a[:25]))


def act(thing, do, words="", want=""):
    """Does one action on a row read from the page. Returns the page's proof list. Raises Problem("...", "again") when the page says no."""
    token, n, tab, link = (tuple(thing.web) + (None,))[:4]
    args = {"do": do, "n": n, "token": token, "name": thing.name, "text": words, "want": want}
    ans = bridge.request("act", args, timeout=12, tab=tab, link=link)
    r = ans.get("result") or {}
    if not ans.get("ok") or not r.get("ok"): raise Problem(ans.get("error") or r.get("error") or "the page did not do it", "again")
    return r.get("proof") or []          # nothing changed: the job sees it and reads again. Never a second, real click by itself (it could do the thing twice)
