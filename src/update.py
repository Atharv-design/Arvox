"""Updates straight from the main branch on GitHub: pushing a new Arvox-Setup.exe and update.json is all it takes.
Settings and keys live outside the app folder, so they always stay."""
import hashlib
import os
import re
import shutil
import subprocess

import requests

REPO = "Atharv-design/Arvox"
MAIN = f"https://raw.githubusercontent.com/{REPO}/main/"
LATEST = MAIN + "update.json"
FILE = MAIN + "Arvox-Setup.exe"
NAME = "Arvox-Setup.exe"

HERE = os.path.dirname(os.path.abspath(__file__))
PLACES = [os.path.join(HERE, "VERSION"), os.path.join(HERE, "..", "VERSION")]       # installed, or run from source
with open(next(p for p in PLACES if os.path.exists(p)), encoding="utf-8") as f:
    VERSION = f.read().strip()


class UpdateError(Exception):
    pass


def parts(version):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(version).strip())
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


def check():
    """The newest version as a dict, or None when this one is already the newest."""
    try:
        r = requests.get(LATEST, timeout=8, headers={"Cache-Control": "no-cache"})
    except requests.RequestException:
        raise UpdateError("No internet")
    if r.status_code == 404: return None                       # nothing published yet
    if r.status_code != 200: raise UpdateError("GitHub is busy, try later")
    try:
        new = r.json(); version, digest, size = str(new["version"]), str(new["sha256"]), int(new["size"])
        news = [str(x)[:57] for x in new.get("news") or []][:3]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise UpdateError("GitHub is busy, try later")
    if parts(version) <= parts(VERSION) or not re.fullmatch(r"[0-9a-f]{64}", digest): return None
    return {"version": version, "url": f"{FILE}?v={version}", "size": size, "sha256": digest, "news": news}


def download(new, folder, progress):
    """Saves the installer and proves that it is exactly the file named in update.json."""
    clean(folder)
    os.makedirs(folder, exist_ok=True)
    path, seen, done = os.path.join(folder, NAME), hashlib.sha256(), 0
    try:
        with requests.get(new["url"], stream=True, timeout=(8, 30)) as r, open(path, "wb") as f:
            if r.status_code != 200: raise UpdateError("Download failed, try again")
            for block in r.iter_content(65536):
                f.write(block); seen.update(block); done += len(block)
                if done > 300_000_000: raise UpdateError("Download failed, try again")
                progress(done, new["size"])
    except (requests.RequestException, OSError):
        clean(folder); raise UpdateError("Download stopped, try again")
    if seen.hexdigest() != new["sha256"]:
        clean(folder); raise UpdateError("Not ready yet, try in 5 minutes")   # GitHub still serves the old copy
    return path


def install(path):
    subprocess.Popen([path], close_fds=True, cwd=os.path.dirname(os.path.dirname(path)))


def clean(folder):
    shutil.rmtree(folder, ignore_errors=True)
