# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The Browser Pack: the libraries NVIDIA NOCA's browser controller needs (browser-use and its few real dependencies, about 20 MB),
kept out of the installer so it stays small. It is downloaded ONLY after the person says yes to a clear question, from Arvox's own
GitHub release, and used only when its signature checks out with Arvox's public key (signing.py, the same key as updates).

  arvox-browser-pack-<VERSION>.zip        the site-packages folder, zipped
  arvox-browser-pack-<VERSION>.zip.sig    JSON {"name", "version", "size", "sha256", "files", "sig"}; "sig" is RSA/SHA-256 over the rest

No signature, a bad signature, another version, another size or another SHA-256: refused, nothing is extracted. A zip entry that
would land outside its folder is refused too. Without the pack, Arvox keeps using its browser extension and Windows' own reading."""
import hashlib
import io
import json
import os
import re
import shutil
import sys
import zipfile

from signing import signed

REPO = "Atharv-design/Arvox"
NAME = "arvox-browser-pack"
APPROX = 11_000_000                            # the pack's size, said in the question (build/mkbrowserpack.py prints the real one)
MOST = 80_000_000                              # no pack is ever this big: a bigger download is refused as it arrives
UNPACKED = 400_000_000                         # nor this big unpacked (a zip bomb is refused before anything is written)
HERE = os.path.dirname(os.path.abspath(__file__))


def version():
    for p in (os.path.join(HERE, "VERSION"), os.path.join(HERE, "..", "VERSION")):
        try:
            with open(p, encoding="utf-8") as f: return f.read().strip()
        except OSError: continue
    return "0.0.0"


def home():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox", "browserpack")


def folder(ver=None): return os.path.join(home(), ver or version())


def urls(ver=None):
    v = ver or version(); base = f"https://github.com/{REPO}/releases/download/v{v}/{NAME}-{v}.zip"
    return base, base + ".sig"


def ready(ver=None):
    """The pack's site-packages folder when it is installed and was verified, else ""."""
    d = folder(ver)
    site = os.path.join(d, "site-packages")
    return site if os.path.isfile(os.path.join(d, "VERIFIED.json")) and os.path.isdir(os.path.join(site, "browser_use")) else ""


class PackError(Exception):
    pass


def check_sig(meta, data, ver=None):
    """Raises PackError unless meta is signed by Arvox and describes exactly these bytes."""
    if not isinstance(meta, dict) or not meta.get("sig"): raise PackError("The Browser Pack has no signature, so it was not used")
    if not signed(meta): raise PackError("The Browser Pack is not signed by Arvox, so it was not used")
    if meta.get("name") != NAME or str(meta.get("version")) != (ver or version()): raise PackError("The Browser Pack is for another Arvox version")
    if int(meta.get("size", -1)) != len(data) or not re.fullmatch(r"[0-9a-f]{64}", str(meta.get("sha256", ""))): raise PackError("The Browser Pack's size does not match its signature")
    if hashlib.sha256(data).hexdigest() != meta["sha256"]: raise PackError("The Browser Pack was changed after it was signed, so it was not used")
    return True


def extract(data, meta, ver=None):
    """Checks the signature, then unpacks to %LOCALAPPDATA%\\Arvox\\browserpack\\<version> (an old copy is replaced)."""
    check_sig(meta, data, ver)
    d = folder(ver); tmp = d + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = os.path.realpath(tmp)
            if sum(i.file_size for i in z.infolist()) > UNPACKED: raise PackError("The Browser Pack is too big when unpacked, so it was not used")
            for info in z.infolist():
                if (info.external_attr >> 16) & 0o170000 == 0o120000: raise PackError("The Browser Pack has a link in it, so it was not used")
                name = info.filename.replace("\\", "/")
                if name.startswith("/") or ".." in name.split("/") or ":" in name: raise PackError("The Browser Pack has a bad file name")
                if not os.path.realpath(os.path.join(tmp, name)).startswith(root + os.sep): raise PackError("The Browser Pack has a bad file name")
            z.extractall(tmp)
        with open(os.path.join(tmp, "VERIFIED.json"), "w", encoding="utf-8") as f: json.dump({k: v for k, v in meta.items()}, f)
        shutil.rmtree(d, ignore_errors=True); os.replace(tmp, d)
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)                  # nothing half-unpacked is ever left or used
        if isinstance(e, PackError): raise
        raise PackError("The Browser Pack could not be unpacked, so it was not used")
    return os.path.join(d, "site-packages")


def size_words(n): return f"about {max(1, round(n / 1_000_000))} MB"


def question(meta_or_size):
    """The exact question the person sees before anything is downloaded."""
    n = meta_or_size if isinstance(meta_or_size, int) else int((meta_or_size or {}).get("size", 0))
    return f"Download Browser Pack, {size_words(n)}?\n\nIt lets Arvox work in a browser tab in the background, in Chrome with its own Arvox profile. It comes from Arvox's GitHub release and is checked with Arvox's signature first."


def fetch_meta(ver=None, get=None):
    """The signed description (small). Raises PackError."""
    import requests
    get = get or requests.get
    try: r = get(urls(ver)[1], timeout=10)
    except Exception: raise PackError("No internet")
    if getattr(r, "status_code", 0) == 404: raise PackError("The Browser Pack is not published for this version yet")
    if getattr(r, "status_code", 0) != 200: raise PackError("GitHub is busy, try later")
    try: meta = json.loads(r.text if hasattr(r, "text") else r.content)
    except ValueError: raise PackError("The Browser Pack has no signature, so it was not used")
    if not isinstance(meta, dict) or not signed(meta): raise PackError("The Browser Pack is not signed by Arvox, so it was not used")
    return meta


def download(yes, progress=lambda done, total: None, ver=None, get=None):
    """Downloads, verifies and unpacks the pack. `yes` is called with the question first and must return True (the person said
    yes); otherwise nothing at all is fetched, not even the small signature file. Returns the site-packages folder. Raises PackError."""
    if not yes(question(APPROX)): raise PackError("Not downloaded")
    meta = fetch_meta(ver, get)
    import requests
    get = get or requests.get
    buf, done = io.BytesIO(), 0
    try:
        with get(urls(ver)[0], stream=True, timeout=(8, 30)) as r:
            if r.status_code != 200: raise PackError("Download failed, try again")
            for block in r.iter_content(65536):
                buf.write(block); done += len(block)
                if done > MOST or done > int(meta.get("size", 0)): raise PackError("The Browser Pack is bigger than its signature says, so it was not used")
                progress(done, int(meta.get("size", 0)))
    except PackError: raise
    except Exception: raise PackError("Download stopped, try again")
    return extract(buf.getvalue(), meta, ver)
