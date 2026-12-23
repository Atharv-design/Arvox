"""Updates from GitHub Releases. Settings and keys live outside the app folder, so they always stay."""
import hashlib
import os
import re
import shutil
import subprocess

import requests

REPO = "Atharv-design/Arvox"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
FILES = f"https://github.com/{REPO}/releases/download/"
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


def news(body):
    """Up to three short lines from the release notes, as plain text."""
    lines = [re.sub(r"[*_`#>]|\[|\]\([^)]*\)", "", x).strip(" -\t") for x in str(body or "").splitlines()
             if x.strip().startswith(("- ", "* "))]
    return [x if len(x) < 58 else x[:55].rstrip() + "..." for x in lines if x and "http" not in x][:3]


def check():
    """The newest release as a dict, or None when this version is already the newest."""
    try:
        r = requests.get(LATEST, timeout=8, headers={"Accept": "application/vnd.github+json"})
    except requests.RequestException:
        raise UpdateError("No internet")
    if r.status_code == 404: return None                       # nothing released yet
    if r.status_code != 200: raise UpdateError("GitHub is busy, try later")
    try: data = r.json()
    except ValueError: raise UpdateError("GitHub is busy, try later")
    if parts(data.get("tag_name")) <= parts(VERSION): return None
    for a in data.get("assets") or []:
        digest = str(a.get("digest") or "")
        if a.get("name") == NAME and str(a.get("browser_download_url")).startswith(FILES) \
                and re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            return {"version": data["tag_name"].lstrip("v"), "url": a["browser_download_url"],
                    "size": int(a.get("size") or 0), "sha256": digest[7:], "news": news(data.get("body"))}
    return None                                                # the installer is still being uploaded


def download(new, folder, progress):
    """Saves the installer and proves that it is exactly the file GitHub published."""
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
        clean(folder); raise UpdateError("The file was damaged, try again")
    return path


def install(path):
    subprocess.Popen([path], close_fds=True, cwd=os.path.dirname(os.path.dirname(path)))


def clean(folder):
    shutil.rmtree(folder, ignore_errors=True)
