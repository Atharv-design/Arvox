"""Keeping Arvox's memory safe on this PC.

- The memory folder is encrypted by Windows itself (EFS) where Windows offers it (Pro, Education, Enterprise), and in every edition it is
  made readable only by this Windows account. A copy taken to another PC or another account cannot be read.
- Learned tasks and the daily backup are sealed with Windows' DPAPI: only this Windows account on this PC can open them.
- Deleting the memory or the learned tasks can be locked: Windows Hello (face, fingerprint or the Windows PIN) or an Arvox PIN is asked first.
- Deleted memory is kept 7 days in a trash folder, so "memory wapas lao" brings it back. After 7 days it is gone for good.

What this does not do: a program running as this same Windows account can read what the account can read; no app can stop that.
And the PC's owner can always delete the folder by hand or uninstall Arvox: it is their PC."""
import base64
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import time

WIN = os.name == "nt"
HOME = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox")
KEEP_DAYS = 7
MAGIC = b"ARVOXSEALED1\n"


# ------------------------------------------------------------------ DPAPI
class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data, protect):
    crypt, kernel = ctypes.WinDLL("crypt32"), ctypes.WinDLL("kernel32")
    buf = ctypes.create_string_buffer(data, len(data)); inp = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))); out = _Blob()
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    ok = fn(ctypes.byref(inp), None if not protect else "Arvox", None, None, None, 0x1, ctypes.byref(out))            # 0x1: never show a window
    if not ok: raise OSError("DPAPI refused")
    try: return ctypes.string_at(out.data, out.size)
    finally: kernel.LocalFree(out.data)


def seal(data):
    """Bytes only this Windows account on this PC can open again. Off Windows (tests), marked but not encrypted."""
    if not WIN: return MAGIC + b"plain\n" + base64.b64encode(data)
    return MAGIC + b"dpapi\n" + base64.b64encode(_dpapi(data, True))


def unseal(data):
    """The bytes back. Data that was never sealed is returned as it is, so old files keep working."""
    if not data.startswith(MAGIC): return data
    kind, body = data[len(MAGIC):].split(b"\n", 1)
    raw = base64.b64decode(body)
    return _dpapi(raw, False) if kind == b"dpapi" else raw


def write_sealed(path, data):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f: f.write(seal(data))
    os.replace(tmp, path)


def read_sealed(path):
    with open(path, "rb") as f: return unseal(f.read())


# ------------------------------------------------------------------ the folder
def protect_folder(path):
    """Encrypts the folder with Windows (EFS) when the edition allows it, and lets only this account (and Windows itself) open it.
    Returns what was done: {"efs": bool, "owner_only": bool}. Never raises: protection is a help, never a reason to stop."""
    done = {"efs": False, "owner_only": False}
    if not WIN or not os.path.isdir(path): return done
    try:
        adv = ctypes.WinDLL("advapi32"); adv.EncryptFileW.argtypes = [ctypes.c_wchar_p]
        if adv.EncryptFileW(path):
            done["efs"] = True
            for top, _, names in os.walk(path):
                for n in names: adv.EncryptFileW(os.path.join(top, n))
    except (OSError, AttributeError): pass
    try:
        user = os.environ.get("USERNAME", "")
        if user:
            r = subprocess.run(["icacls", path, "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F", "/T", "/C", "/Q"],
                               capture_output=True, timeout=60, creationflags=0x08000000)
            done["owner_only"] = r.returncode == 0
    except (OSError, subprocess.SubprocessError): pass
    return done


# ------------------------------------------------------------------ the lock
SETTINGS = os.path.join(HOME, "lock.sealed")


def lock_settings():
    try: return json.loads(read_sealed(SETTINGS))
    except (OSError, ValueError): return {"on": True, "pin": ""}


def save_lock(settings):
    os.makedirs(HOME, exist_ok=True); write_sealed(SETTINGS, json.dumps(settings).encode())


def pin_hash(pin, salt=None):
    salt = salt or os.urandom(16)
    return base64.b64encode(salt).decode() + "$" + hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 200_000).hex()


def pin_ok(pin, stored):
    try:
        salt, want = stored.split("$", 1)
        return hashlib.pbkdf2_hmac("sha256", pin.encode(), base64.b64decode(salt), 200_000).hex() == want
    except (ValueError, TypeError): return False


def set_pin(pin):
    if not (pin.isdigit() and 4 <= len(pin) <= 8): raise ValueError("A PIN is 4 to 8 digits")
    s = lock_settings(); s["pin"] = pin_hash(pin); save_lock(s)


HELLO = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
[Windows.Security.Credentials.UI.UserConsentVerifier, Windows.Security.Credentials.UI, ContentType=WindowsRuntime] | Out-Null
$a = Await ([Windows.Security.Credentials.UI.UserConsentVerifier]::CheckAvailabilityAsync()) ([Windows.Security.Credentials.UI.UserConsentVerifierAvailability])
if ($a -ne 'Available') { Write-Output "unavailable:$a"; exit }
$r = Await ([Windows.Security.Credentials.UI.UserConsentVerifier]::RequestVerificationAsync('MESSAGE')) ([Windows.Security.Credentials.UI.UserConsentVerificationResult])
Write-Output "result:$r"
"""


def hello(message):
    """Windows Hello: "yes", "no", or "unavailable" (not set up on this PC, or not Windows)."""
    if not WIN: return "unavailable"
    try:
        script = HELLO.replace("MESSAGE", message.replace("'", "")[:120])
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], capture_output=True, text=True, timeout=120, creationflags=0x08000000)
        out = (r.stdout or "").strip().splitlines()[-1:] or [""]
        if out[0] == "result:Verified": return "yes"
        if out[0].startswith("result:"): return "no"                             # Windows Hello asked and was cancelled or not confirmed
        return "unavailable"                                                    # not set up, or PowerShell could not ask: the PIN decides
    except (OSError, subprocess.SubprocessError): return "unavailable"


ASK_PIN = None                                       # set by the app: a function that shows a PIN box and returns what was typed, or None


def allowed(message, ask_pin=None):
    """Whether a delete may go on: (True, how) or (False, why). With the lock off, always allowed."""
    s = lock_settings()
    if not s.get("on", True): return True, "the lock is off"
    h = hello(message)
    if h == "yes": return True, "Windows Hello"
    ask = ask_pin or ASK_PIN
    if h == "no" and not s.get("pin"): return False, "Windows Hello did not confirm it"
    if s.get("pin"):
        typed = ask("Arvox PIN, to delete the memory") if ask else None
        if typed and pin_ok(typed, s["pin"]): return True, "your Arvox PIN"
        return False, "the PIN was not right" if typed else "no PIN was typed"
    return False, "the memory is locked. Set up Windows Hello, or set an Arvox PIN in Preferences, then try again"


# ------------------------------------------------------------------ trash: 7 days to change your mind
def trash_root(folder): return os.path.join(folder, "trash")


def to_trash(folder, names):
    """Moves these files of the folder into trash/<time>/. Returns the trash folder, or "" when nothing moved."""
    there = [n for n in names if os.path.exists(os.path.join(folder, n))]
    if not there: return ""
    box = os.path.join(trash_root(folder), str(int(time.time())))
    os.makedirs(box, exist_ok=True)
    for n in there: shutil.move(os.path.join(folder, n), os.path.join(box, n))
    return box


def latest_trash(folder, now=None):
    """The newest trash folder still within 7 days, or ""."""
    now = now or time.time(); root = trash_root(folder)
    try: boxes = sorted((int(b), b) for b in os.listdir(root) if b.isdigit())
    except OSError: return ""
    boxes = [b for t, b in boxes if now - t < KEEP_DAYS * 86400]
    return os.path.join(root, boxes[-1]) if boxes else ""


def from_trash(folder, box):
    """Puts the files of a trash folder back. Files there now are set aside first, never lost. Returns how many came back."""
    n = 0
    for name in os.listdir(box):
        dst = os.path.join(folder, name)
        if os.path.exists(dst): os.replace(dst, dst + f".replaced-{int(time.time())}")
        shutil.move(os.path.join(box, name), dst); n += 1
    shutil.rmtree(box, ignore_errors=True)
    return n


def empty_old_trash(folder, now=None):
    """Removes trash older than 7 days, for good. Returns how many were removed."""
    now = now or time.time(); root = trash_root(folder); gone = 0
    try: boxes = [b for b in os.listdir(root) if b.isdigit()]
    except OSError: return 0
    for b in boxes:
        if now - int(b) >= KEEP_DAYS * 86400: shutil.rmtree(os.path.join(root, b), ignore_errors=True); gone += 1
    return gone
