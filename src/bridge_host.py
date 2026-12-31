"""Arvox's native messaging host (0.43.0). Chrome or Edge starts it when Arvox's extension asks; it only passes messages between the
extension (stdin/stdout, Chrome's framing) and the running Arvox app (127.0.0.1, with the token from the DPAPI-sealed bridge file).
It reads nothing else, writes nothing, and ends when the browser closes the link."""
import json
import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def chrome_read():
    head = sys.stdin.buffer.read(4)
    if len(head) < 4: return None
    n = struct.unpack("<I", head)[0]
    return json.loads(sys.stdin.buffer.read(n).decode("utf-8"))


out_lock = threading.Lock()


def chrome_write(obj):
    data = json.dumps(obj).encode("utf-8")
    with out_lock:
        sys.stdout.buffer.write(struct.pack("<I", len(data)) + data); sys.stdout.buffer.flush()


def arvox():
    """A connection to the running Arvox, or None when it is not running."""
    import vault, browser
    try:
        info = json.loads(vault.read_sealed(os.path.join(vault.HOME, "bridge.sealed")).decode())
        s = socket.create_connection(("127.0.0.1", int(info["port"])), timeout=3); s.settimeout(None)
        browser.send_frame(s, {"token": info["token"]})
        return s
    except Exception: return None


def main():
    import browser
    state = {"sock": None}
    lock = threading.Lock()

    def link():
        with lock:
            if state["sock"] is None: state["sock"] = arvox()
            return state["sock"]

    def from_arvox():
        while True:
            s = link()
            if s is None: time.sleep(2); continue
            try:
                while True: chrome_write(browser.read_frame(s))
            except Exception:
                with lock:
                    if state["sock"] is s: state["sock"] = None
                time.sleep(1)

    threading.Thread(target=from_arvox, daemon=True).start()
    while True:
        msg = chrome_read()
        if msg is None: return                                     # the browser closed the link
        s = link()
        if s is None:
            if msg.get("id"): chrome_write({"id": msg["id"], "ok": False, "error": "Arvox is not running"})
            continue
        try: browser.send_frame(s, msg)
        except OSError:
            with lock: state["sock"] = None
            if msg.get("id"): chrome_write({"id": msg["id"], "ok": False, "error": "Arvox closed the link"})


if __name__ == "__main__":
    main()
