"""One authorization record per app Arvox connects to: what the person allowed, how the connection was made, and how and
when Arvox last checked that it works.

The file is sealed with Windows' DPAPI (vault.seal): only this Windows account on this PC can read it. It holds no secret:
passwords never reach Arvox, tokens and app passwords live in the agent engine's own credential store, and AI keys in the
Windows Credential Manager. A record says "connected" only after the connection was checked (verified_at, how_checked).
"""
import json
import os
import threading
import time

import vault

LOCK = threading.Lock()
PENDING, CONNECTED, FAILED, REVOKED = "pending", "connected", "failed", "revoked"


def path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "Arvox", "authorizations.sealed")


def load():
    with LOCK:
        try: return json.loads(vault.read_sealed(path()).decode("utf-8"))
        except (OSError, ValueError): return {}


def save(records):
    with LOCK:
        os.makedirs(os.path.dirname(path()), exist_ok=True)
        vault.write_sealed(path(), json.dumps(records, indent=1).encode("utf-8"))


def get(app): return load().get(app)


def put(app, **fields):
    """Changes one app's record and returns it."""
    records = load(); r = dict(records.get(app) or {"app": app}); r.update(fields); r["changed_at"] = time.time()
    records[app] = r; save(records); return r


def forget(app):
    records = load(); records.pop(app, None); save(records)


def grant(app, method, permissions):
    """The person pressed Allow Access: the request is recorded, nothing is connected yet."""
    return put(app, method=method, permissions=list(permissions), granted_at=time.time(), status=PENDING, error="", how_checked="")


def connected(app, how_checked):
    """Only after a check that the connection works."""
    return put(app, status=CONNECTED, verified_at=time.time(), how_checked=how_checked, error="")


def failed(app, error): return put(app, status=FAILED, error=str(error)[:400])


def revoked(app): return put(app, status=REVOKED, revoked_at=time.time(), error="")


def is_connected(app): return (get(app) or {}).get("status") == CONNECTED


def connected_apps(): return [r for r in load().values() if r.get("status") == CONNECTED]


def migrate(old_signed):
    """Websites marked signed in by earlier versions (before checks existed) become records that still need a check."""
    records = load(); changed = False
    for app in old_signed or []:
        if app not in records:
            records[app] = {"app": app, "method": "website", "permissions": [], "status": PENDING, "granted_at": time.time(),
                            "error": "Connected by an earlier Arvox without a check. Press Check to confirm.", "changed_at": time.time()}
            changed = True
    if changed: save(records)
    return changed


def when(t):
    if not t: return "never"
    d = time.time() - t
    return "just now" if d < 90 else f"{int(d // 60)} min ago" if d < 3600 else f"{int(d // 3600)} h ago" if d < 86400 else time.strftime("%d %b %Y", time.localtime(t))
