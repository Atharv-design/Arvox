"""Spoken commands: open an app, open a website, search Google, play a video on YouTube.
The AI only fills in a small form. This file decides what may happen, and nothing here can delete, send or pay."""
import difflib
import json
import os
import re
import subprocess
import sys
import webbrowser
from urllib.parse import quote_plus

import requests

from ai import Problem, chat
from roman import romanize

WIN = sys.platform == "win32"
if WIN: import winreg
CAN = "Say: open, search or play"
RULES = """You turn one spoken command into JSON. The user message is a speech transcript between <command> tags, in Hindi, English or a mix. It may contain small hearing mistakes; use the most sensible reading.
Reply with one JSON object only: {"do": ..., "what": ...}
"app": open a program on this PC. what = its usual English name, like "Chrome", "WhatsApp", "VS Code".
"site": open a website. what = its domain, like "github.com". Use this for YouTube, Gmail and other sites when nothing should be played or searched.
"google": search the web. what = the search words.
"youtube": find and play a video, song or film on YouTube. what = the search words with correct spelling of names. This is the choice whenever something should be played or watched, even if Chrome or YouTube is also mentioned.
"none": anything else, such as deleting, sending, buying, or plain talk. what = "".
Write "what" in English letters. Never add words that were not said."""
EXAMPLES = [("क्रोम ओपन करो", "app", "Chrome"),
            ("chrome open karke youtube pe arijit singh ka kesariya chala do", "youtube", "Arijit Singh Kesariya"),
            ("यूट्यूब खोलो", "site", "youtube.com"),
            ("google pe search karo mumbai ka weather", "google", "Mumbai weather"),
            ("saari files delete kar do", "none", "")]
# Commands said most often need no AI at all.
SITES = {"youtube": "youtube.com", "gmail": "mail.google.com", "google": "google.com", "github": "github.com",
         "instagram": "instagram.com", "facebook": "facebook.com", "linkedin": "linkedin.com", "chatgpt": "chatgpt.com"}
PROGRAMS = {"chrome", "whatsapp", "notepad", "calculator", "telegram"}
FILLER = r"\b(please|bhai|bro|zara|jara|ek|baar|ko|open|kholo|khol|kholna|khol do|karo|kar|karna|krna|karde|kardo|do|de|the|app|google(?= chrome))\b"
HEARD = {"krom": "chrome", "kroma": "chrome", "crome": "chrome", "yutyub": "youtube", "yootyoob": "youtube", "yutub": "youtube",
         "you tube": "youtube", "vhatsaep": "whatsapp", "whats app": "whatsapp", "opan": "open", "opana": "open", "oopan": "open"}
LINKS = {"whatsapp": ("whatsapp:", "web.whatsapp.com"), "spotify": ("spotify:", "open.spotify.com"),
         "settings": ("ms-settings:", ""), "calculator": ("calculator:", ""), "camera": ("microsoft.windows.camera:", "")}
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36",
           "Accept-Language": "en-IN,en;q=0.9"}


# ---------------------------------------------------------------- understanding
def quick(raw):
    """Plain 'open Chrome' in any common wording. Returns None when the AI should read it."""
    t = " ".join(re.sub(r"[^\w\s]", " ", romanize(raw).lower()).split())
    for wrong, right in HEARD.items(): t = re.sub(rf"\b{wrong}\b", right, t)
    if not re.search(r"\b(open|khol\w*)\b", t): return None
    name = " ".join(re.sub(FILLER, " ", t).split())
    if name in SITES: return "site", SITES[name]
    if name in PROGRAMS: return "app", name.capitalize() if name != "whatsapp" else "WhatsApp"
    return None


def read_form(text):
    """The AI's answer as (do, what). Anything unexpected counts as a bad answer."""
    m = re.search(r"\{.*?\}", text, re.S)
    try: form = json.loads(m.group())
    except (AttributeError, ValueError): raise Problem("Odd reply from AI", "bad")
    do, what = form.get("do"), form.get("what")
    if do not in ("app", "site", "google", "youtube", "none") or not isinstance(what, str):
        raise Problem("Odd reply from AI", "bad")
    return do, " ".join(romanize(what).split())[:120]


def understand(router, order, raw):
    found = quick(raw)
    if found: return found
    messages = [{"role": "system", "content": RULES}]
    for said, do, what in EXAMPLES:
        messages += [{"role": "user", "content": f"<command>{said}</command>"},
                     {"role": "assistant", "content": json.dumps({"do": do, "what": what})}]
    messages.append({"role": "user", "content": f"<command>{raw[:400]}</command>"})
    form, _, _ = router.run("chat", order, lambda provider, url, key, model, how, left:
                            read_form(chat(url, key, model, messages, min(left, 6), provider)), 10)
    return form


def first_video(page):
    """(id, title) of the first normal video on a YouTube results page. Adverts and Shorts are stored under other names."""
    m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
    if not m: return None
    t = re.compile(r'"title":\{"runs":\[\{"text":("(?:[^"\\]|\\.)*")').search(page, m.end(), m.end() + 6000)
    try: title = json.loads(t.group(1)) if t else ""
    except ValueError: title = ""
    return m.group(1), title


def prepare(router, order, raw):
    """Everything that can be done before the key is let go. Returns (kind, target, words to show)."""
    do, what = understand(router, order, raw)
    if do == "none" or not what: raise Problem(CAN, "bad")
    if do == "app": return "app", what, "Opening " + what
    if do == "site":
        host = re.sub(r"^https?://", "", what.lower()).strip("/ ")
        if not re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}(/[\w./-]*)?", host): return "url", search(what), "Searching " + what
        return "url", "https://" + host, "Opening " + host
    if do == "google": return "url", search(what), "Searching " + what
    page = "https://www.youtube.com/results?search_query=" + quote_plus(what)
    try:
        r = requests.get(page + "&hl=en", headers=BROWSER, timeout=4)
        video = first_video(r.text) if r.status_code == 200 else None
    except requests.RequestException: video = None
    if video: return "url", "https://www.youtube.com/watch?v=" + video[0], "Playing " + (video[1] or what)
    return "url", page, "Pick a video"                         # YouTube did not answer, so its results page opens


def search(words): return "https://www.google.com/search?q=" + quote_plus(words)


# ---------------------------------------------------------------- doing
def program(exe):
    """Where Windows says a program is, for example chrome.exe."""
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE) if WIN else ():
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe) as k:
                path = winreg.QueryValueEx(k, "")[0].strip('"')
                if os.path.isfile(path): return path
        except OSError: pass
    return ""


def start_menu():
    """The names and shortcuts in the Start menu: the only programs a command can open."""
    out = {}
    for base in ("ProgramData", "APPDATA"):
        top = os.path.join(os.environ.get(base) or "", "Microsoft", "Windows", "Start Menu", "Programs")
        for folder, _, files in os.walk(top):
            for f in files:
                name, kind = os.path.splitext(f)
                if kind.lower() == ".lnk" and not re.search(r"uninstall|remove|repair|reset", name, re.I): out[name] = os.path.join(folder, f)
    return out


def plain(name): return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())


def match(name, names):
    """The installed app that was meant, or None. A weak guess opens nothing."""
    want = plain(re.sub(r"(?i)\bvs ?code\b", "visual studio code", name))
    if len(want) < 2: return None
    all_ = {plain(n): n for n in sorted(names, key=len, reverse=True)}       # the shortest name wins a tie
    if want in all_: return all_[want]
    words = [p for p in all_ if set(want.split()) <= set(p.split())]
    if words: return all_[min(words, key=len)]
    near = difflib.get_close_matches(want, list(all_), 1, .82)
    return all_[near[0]] if near else None


def open_url(url):
    """Opens in Chrome when it is installed, otherwise in the user's own browser."""
    chrome = program("chrome.exe")
    if chrome: subprocess.Popen([chrome, url])
    else: webbrowser.open(url)


def run(kind, target):
    if kind == "url": open_url(target); return
    name = plain(target)
    if name in ("chrome", "google chrome") and program("chrome.exe"): subprocess.Popen([program("chrome.exe")]); return
    apps = start_menu(); found = match(target, apps)
    if found: os.startfile(apps[found]); return
    if name in ("notepad", "paint"): subprocess.Popen(["notepad.exe" if name == "notepad" else "mspaint.exe"]); return
    link, site = LINKS.get(name, ("", SITES.get(name, "")))
    if link and WIN:
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, link.rstrip(":"))); os.startfile(link); return
        except OSError: pass
    if site: open_url("https://" + site); return
    raise Problem(f"{target[:24]} is not on this PC", "bad")
