# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Spoken commands: open an app, open a website, search Google, play a video on YouTube.
The AI only fills in a small form. This file decides what may happen, and nothing here can delete, send or pay."""
import difflib
import json
import os
import re
import subprocess
import sys
import time
import webbrowser
from urllib.parse import quote_plus

import requests

import screen
from ai import Problem, chat
from roman import romanize
from rules import faithful, finish, tidy

WIN = sys.platform == "win32"
if WIN: import winreg
RULES = """You turn spoken words into steps for a Windows PC. The user message is a speech transcript between <command> tags, in Hindi, English or a mix. It may contain hearing mistakes; use the most sensible reading.
Reply with one JSON object only: {"steps": [{"do": ..., "what": ..., "n": ...}]}. Give every step the user asked for, in order. n is only for a number that was said.
"app": open or switch to a program. what = its usual English name, like "Chrome", "WhatsApp", "VS Code", "File Explorer", "Calendar". n = which window, for "the second Chrome window".
"site": open a website. what = its domain, like "github.com". Use this for YouTube, Gmail and other sites when nothing should be played or searched.
"google": search the web. what = the search words.
"youtube": find or play a video, song, film or creator on YouTube. what = the search words with correct spelling of names. Use it whenever something should be played or watched, or searched on YouTube, even if Chrome or YouTube is also named. One "youtube" step already opens YouTube.
"write": type text where the cursor is. what = exactly the text to type, with punctuation, in English letters, without the word "likho" or "write".
"close", "min", "max", "restore": close, minimize, maximize or restore a window. what = the app's name, "" for the current window, "all" for every window.
"scroll": what = "up", "down", "top" or "bottom".
"tab": what = "new", "close", "next", "previous", "reopen", "bookmark", or the name of an open tab to go to. n = the tab's number.
A <screen> tag names the site the user is looking at. The words then belong to that site unless they clearly say otherwise: on YouTube, a bare name of a creator, channel, song or topic means "youtube"; on Google, bare words mean "google".
A <typing/> tag means the cursor is in a text box. Then reply {"steps": []} for anything that could be a message, note or sentence the user wants to write, and give steps only when they clearly tell the computer to do something.
When YouTube is mentioned but no video, creator or topic is named, use "site" with "youtube.com". Never invent something to play or to write.
For anything else, such as deleting files, sending, buying, or plain talk, reply {"steps": []}. Never add steps that were not asked for."""


def steps(*all_): return json.dumps({"steps": [dict(zip(("do", "what", "n"), s)) for s in all_]})


EXAMPLES = [("", "क्रोम ओपन करो", steps(("app", "Chrome"))),
            ("", "notepad open kar and likh hey i am riya and i am testing this", steps(("app", "Notepad"), ("write", "Hey, I am Riya and I am testing this."))),
            ("", "chrome open karke youtube pe arijit singh ka kesariya chala do", steps(("youtube", "Arijit Singh Kesariya"))),
            ("YouTube", "react tutorial search karo", steps(("youtube", "React tutorial"))),
            ("", "chrome open kar aur youtube search kar", steps(("site", "youtube.com"))),
            ("YouTube", "कैरी मिनाटी", steps(("youtube", "CarryMinati"))),
            ("", "whatsapp band karo aur vs code bada karo", steps(("close", "WhatsApp"), ("app", "VS Code"), ("max", "VS Code"))),
            ("", "doosri chrome window kholo aur naya tab", steps(("app", "Chrome", 2), ("tab", "new"))),
            ("Google", "react js free course", steps(("google", "React JS free course"))),
            ("typing", "bhai tu chrome open karke dekh le", steps()),
            ("typing", "यूट्यूब पे केसरिया चला दो", steps(("youtube", "Kesariya"))),
            ("YouTube", "saari files delete kar do", steps())]
# Commands said most often need no AI at all.
SITES = {"youtube": "youtube.com", "gmail": "mail.google.com", "google": "google.com", "github": "github.com",
         "instagram": "instagram.com", "facebook": "facebook.com", "linkedin": "linkedin.com", "chatgpt": "chatgpt.com"}
PROGRAMS = {"chrome", "whatsapp", "notepad", "calculator", "telegram"}
FILLER = r"\b(please|bhai|bro|zara|jara|ek|baar|ko|open|kholo|khol|kholna|khol do|karo|kar|karna|krna|karde|kardo|do|de|the|app|google(?= chrome))\b"
HEARD = {"krom": "chrome", "kroma": "chrome", "crome": "chrome", "yutyub": "youtube", "yootyoob": "youtube", "yutub": "youtube",
         "you tube": "youtube", "vhatsaep": "whatsapp", "whats app": "whatsapp", "sarch": "search", "sarcha": "search", "serch": "search", "surch": "search", "ple": "play", "skrol": "scroll", "scrol": "scroll", "daaun": "down", "ap": "up", "taib": "tab", "taeb": "tab", "nyu": "new", "nyoo": "new",
         "kloj": "close", "kloz": "close", "nekst": "next", "bukmaark": "bookmark", "minimaaij": "minimize", "minimaaiz": "minimize", "minimise": "minimize",
         "maiksimaaij": "maximize", "maiksimaaiz": "maximize", "maximise": "maximize", "vindo": "window", "notpaid": "notepad", "svich": "switch",
         "raait": "write", "taaip": "type", "opan": "open", "opana": "open", "oopan": "open"}
LINKS = {"calendar": ("outlookcal:", "calendar.google.com"), "google calendar": ("", "calendar.google.com"), "reminders": ("ms-todo:", "tasks.google.com"),
         "reminder": ("ms-todo:", "tasks.google.com"), "clock": ("ms-clock:", ""), "alarm": ("ms-clock:", ""), "whatsapp": ("whatsapp:", "web.whatsapp.com"), "spotify": ("spotify:", "open.spotify.com"),
         "settings": ("ms-settings:", ""), "calculator": ("calculator:", ""), "camera": ("microsoft.windows.camera:", "")}
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36",
           "Accept-Language": "en-IN,en;q=0.9"}


# ---------------------------------------------------------------- understanding
def simple(raw):
    """The words in small Roman letters, with common mishearings put right."""
    t = " ".join(re.sub(r"[^\w\s]", " ", romanize(raw).lower()).split())
    for wrong, right in HEARD.items(): t = re.sub(rf"\b{wrong}\b", right, t)
    return t


WRITE = r"^\W*(likho|likh do|likhna|type karo|type kar|\u0932\u093f\u0916\u094b|\u0932\u093f\u0916 \u0926\u094b|\u091f\u093e\u0907\u092a \u0915\u0930\u094b)(?=[\s,.:]|$)[\s,.:]*"
NAME = r"^(hey |ok )?(arvo?x|arvoks|aarvoks|arvocs|arvaks|aravoks|arvok)\b"
ACTS = r"\b(close|band kar\w*|band kr\w*|minimize|maximize|restore|switch|scroll|(new|naya|nayi|next|agla|agli|pichhla|pichla|previous|close|\d) tab|tab (band|close|khol\w*)|bookmark|window|(chhota|bada) kar\w*|open|khol\w*|launch|start karo|chal[au]\w*|play\w*|bajao?|baja do|sunao|search|dhoondh\w*|dhundh?\w*|khojo?|google karo|(pe|par|pr) (jao|chalo))\b"
LOOK = r"\b(search|dhoondh\w*|dhundh?\w*|khojo?|dikhao?|dikha do|find|show)\b"
PLAY = r"\b(play\w*|chal[au]\w*|bajao?|baja do|sunao|laga ?do|lagao)\b"
PEOPLE = r"\b(tu|tum|tumhe|tujhe|tera|tumhara|aap|aapka|usko|unko|bhai|bro|yaar|sir|you|your|please tell)\b"


def words(raw):
    """What should be written when 'Likho' came first."""
    rest = re.sub(WRITE, "", raw, flags=re.I).strip()
    return rest or raw


def decide(router, order, raw, spot):
    """Write or do? Returns None for writing, otherwise the prepared action. Most sentences need no AI for this."""
    if re.match(WRITE, raw, re.I) and words(raw) != raw: return None
    t = simple(raw); told = re.match(NAME, t)
    if told: raw = " ".join(raw.split()[2 if told.group(1) else 1:]); t = simple(raw)
    spot.ready.wait(.35)
    writing, count = spot.box == "box", len(t.split())
    then_write = re.search(ACTS + r".{0,40}\b(likh\w*|write|type)\b", " ".join(t.split()[:12]))      # "open Notepad and write ..."
    long = count > (90 if then_write else 16)
    if not t or (long and not told): return None
    if not told:
        here = not writing and spot.site                                 # on YouTube or Google, a bare name is enough
        if not re.search(ACTS, t) and not here and (writing or not quick(raw)): return None
    talk = writing and not told
    try: return prepare(router, order, raw, "typing" if talk else spot.site, not (talk and re.search(PEOPLE, t)))
    except Problem: return None                                          # not a command after all, so it is written


THIS = r"(this|ye|yeh|is|current|wala|wali|window|windows|screen|page|ko|please|zara|jara|kar|karo|kardo|karde|kar do|do|de|the|to|a|an|open|kholo|khol)"
NOW = [(r"scroll", r"(up|oopar|upar)", ("scroll", "up")), (r"scroll", r"(top|sabse oopar|sabse upar)", ("scroll", "top")),
       (r"scroll", r"(bottom|end|sabse neeche|sabse niche|last)", ("scroll", "bottom")), (r"scroll", r"(down|neeche|niche)", ("scroll", "down")),
       (r"scroll", r"", ("scroll", "down")), (r"tab", r"(new|naya|nayi|ek naya)", ("tab", "new")), (r"tab", r"(close|band)", ("tab", "close")),
       (r"tab", r"(next|agla|agli|agle)", ("tab", "next")), (r"tab", r"(previous|pichhla|pichla|pichli|pichhli|last|back)", ("tab", "previous")),
       (r"tab", r"(reopen|wapas|vaapas)", ("tab", "reopen")), (r"bookmark", r"(add|save)?", ("tab", "bookmark")),
       (r"minimize", r"(all|sab|sabhi|saari)", ("min", "all")), (r"minimize", r"", ("min", "")), (r"maximize", r"", ("max", "")),
       (r"window", r"(close|band)", ("close", "")), (r"window", r"(chhota|chhoti|small)", ("min", "")), (r"window", r"(bada|badi|big)", ("max", ""))]


def quick(raw):
    """The most common commands, understood at once and without AI. Returns None when the AI should read it."""
    t = simple(raw)
    for key, rest, step in NOW:
        if re.search(rf"\b{key}\b", t):
            left = " ".join(re.sub(rf"\b({key}|{THIS})\b", " ", t).split())
            if re.fullmatch(rest, left): return [step + (0,)]
    name = " ".join(re.sub(FILLER, " ", t).split())
    if t != name and not re.search(r"\b(open|khol\w*)\b", t): return None              # a bare "YouTube" is enough
    if name in SITES: return [("site", SITES[name], 0)]
    if name in PROGRAMS: return [("app", name.capitalize() if name != "whatsapp" else "WhatsApp", 0)]
    return None


ACTIONS = {"app", "site", "google", "youtube", "write", "close", "min", "max", "restore", "scroll", "tab"}


def read_form(text):
    """The AI's answer as a list of (do, what, n). Anything unexpected counts as a bad answer."""
    m = re.search(r"\{.*\}", text, re.S)
    try: rows = json.loads(m.group())["steps"]
    except (AttributeError, ValueError, KeyError, TypeError): raise Problem("Odd reply from AI", "bad")
    if not isinstance(rows, list) or len(rows) > 8: raise Problem("Odd reply from AI", "bad")
    out = []
    for r in rows:
        do, what, n = (r.get("do"), r.get("what") or "", r.get("n") or 0) if isinstance(r, dict) else (None, "", 0)
        if do not in ACTIONS or not isinstance(what, str): raise Problem("Odd reply from AI", "bad")
        what = romanize(what).strip() if do == "write" else " ".join(romanize(what).split())[:120]
        out.append((do, what, n if isinstance(n, int) and 0 < n < 10 else 0))
    return out


def understand(router, order, raw, where="", fast=True):
    found = quick(raw) if fast else None
    if found: return found
    messages = [{"role": "system", "content": RULES}]
    def ask(site, said): return ("<typing/>" if site == "typing" else f"<screen>{site}</screen>" if site else "") + f"<command>{said}</command>"
    for site, said, answer in EXAMPLES:
        messages += [{"role": "user", "content": ask(site, said)}, {"role": "assistant", "content": answer}]
    messages.append({"role": "user", "content": ask(where, raw[:900])})
    form, _, _ = router.run("chat", order, lambda provider, url, key, model, how, left:
                            read_form(chat(url, key, model, messages, min(left, 7), provider)), 11)
    return form


def first_video(page):
    """(id, title) of the first normal video on a YouTube results page. Adverts and Shorts are stored under other names."""
    m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
    if not m: return None
    t = re.compile(r'"title":\{"runs":\[\{"text":("(?:[^"\\]|\\.)*")').search(page, m.end(), m.end() + 6000)
    try: title = json.loads(t.group(1)) if t else ""
    except ValueError: title = ""
    return m.group(1), title


def prepare(router, order, raw, where="", fast=True):
    """Everything that can be done before the key is let go. Returns (steps ready to run, words to show)."""
    ready, notes = [], []
    for do, what, n in understand(router, order, raw, where, fast):
        if do == "youtube" and what.lower() in ("", "youtube", "video", "videos"): do, what = "site", "youtube.com"
        if do in ("app", "site", "google", "youtube", "write") and not what: raise Problem("Not a command", "bad")
        if do == "write" and not faithful(raw, what): what = finish(tidy(after_write(raw), "Clean"), "Clean")          # only what was really said
        if do in ("site", "google", "youtube"): target, note = link(do, what, raw); ready.append(("url", target, n))
        else:
            ready.append((do, what, n))
            note = {"app": "Opening " + what, "write": "Written", "close": "Closing " + (what or "window"), "min": "Minimized", "max": "Maximized",
                    "restore": "Restored", "scroll": "Scrolling", "tab": {"new": "New tab", "close": "Tab closed", "bookmark": "Bookmarked"}.get(what, "Switching tab")}[do]
        notes.append(note)
    if not ready: raise Problem("Not a command", "bad")
    return ready, " \u2192 ".join(notes)[:70]


def after_write(raw):
    """The words that follow 'likho' or 'write' in a longer command."""
    m = re.search(r"(?i)(\blikh\w*|\bwrite|\btype|\u0932\u093f\u0916\S*|\u091f\u093e\u0907\u092a|\u0930\u093e\u0907\u091f)(\s+(ki|kar|karo|do|de|\u0915\u0930|\u0915\u0930\u094b|\u0926\u094b|\u0915\u093f))*[\s,.:]+(.+)$", raw, re.S)
    return m.group(4) if m else raw


def link(do, what, raw):
    """The address for a website, a Google search or a video, and the words to show."""
    if do == "site":
        host = re.sub(r"^https?://", "", what.lower()).strip("/ ")
        if not re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}(/[\w./-]*)?", host): return search(what), "Searching " + what
        return "https://" + host, "Opening " + host
    if do == "google": return search(what), "Searching " + what
    page = "https://www.youtube.com/results?search_query=" + quote_plus(what)
    t = simple(raw)
    if re.search(LOOK, t) and not re.search(PLAY, t): return page, "Searching " + what          # "search" never starts a video
    try:
        r = requests.get(page + "&hl=en", headers=BROWSER, timeout=4)
        video = first_video(r.text) if r.status_code == 200 else None
    except requests.RequestException: video = None
    if video: return "https://www.youtube.com/watch?v=" + video[0], "Playing " + (video[1] or what)
    return page, "Pick a video"                                # YouTube did not answer, so its results page opens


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


def known_link(name):
    """True when an installed app answers to links such as ms-todo:"""
    for root, path in ((winreg.HKEY_CLASSES_ROOT, name), (winreg.HKEY_CURRENT_USER, "Software\\Classes\\" + name)) if WIN else ():
        try: winreg.CloseKey(winreg.OpenKey(root, path)); return True
        except OSError: pass
    return False


STORE = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox", "apps.json")


def store_apps(fresh=False):
    """Every app Windows can start, with Store apps such as Calculator. Asking Windows takes a second, so the list is kept for a day."""
    try:
        if not fresh and time.time() - os.path.getmtime(STORE) < 86400:
            with open(STORE, encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError): pass
    if not WIN: return {}
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                              "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                             capture_output=True, timeout=12, creationflags=0x08000000).stdout.decode("utf-8", "replace")
        rows = json.loads(out); rows = rows if isinstance(rows, list) else [rows]
        apps = {r["Name"]: r["AppID"] for r in rows if r.get("Name") and r.get("AppID") and not re.search(r"uninstall|remove|repair|reset", r["Name"], re.I)
                and not re.match(r"https?:", r["AppID"])}
        os.makedirs(os.path.dirname(STORE), exist_ok=True)
        with open(STORE, "w", encoding="utf-8") as f: json.dump(apps, f)
        return apps
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError): return {}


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


def open_url(url, new=False):
    """Uses the current tab when nothing is lost by it, otherwise a new tab in Chrome or the user's own browser."""
    window = 0 if new else screen.browser()
    if window and screen.same_tab(screen.tab(screen.title(window)), url) and screen.go(window, url): return
    chrome = program("chrome.exe")
    if chrome: subprocess.Popen([chrome, url])
    else: webbrowser.open(url)


def run(ready, raw="", stopped=lambda: False):
    """Does the steps one after another. Returns text that still has to be typed, because typing needs the clipboard."""
    new_tab = bool(re.search(r"\b(new|naya|naye|nayi|dusre|doosre) tab\b", simple(raw)))
    text = None
    for i, (do, what, n) in enumerate(ready):
        if stopped(): raise Problem("Stopped", "bad")
        before = screen.front()
        if text is not None: break                                          # nothing after the writing, so no text goes to a wrong place
        if do == "url": open_url(what, new_tab)
        elif do == "app": open_app(what, n, fresh=any(s[0] == "write" for s in ready[i:]))
        elif do == "write": text = what
        elif do == "scroll": scroll(what)
        elif do == "tab": tab(what, n)
        else: window(do, what)
        if i + 1 < len(ready): settle((do, what, n), ready[i + 1][0], before, stopped)
    return text


def settle(step, then, before, stopped):
    """Waits until the last step has really happened, so that the next one lands in the right window."""
    did, what, _ = step
    if did not in ("app", "url"): time.sleep(.15); return
    here = lambda x: bool(x) and did == "app" and screen.fits(what, screen.program_of(x), screen.title(x)) > 0
    start, limit = time.time(), 6 if then == "write" else 2.5
    already = here(before)                                                    # its window was in front before, so look a little longer
    while time.time() - start < limit and not stopped():
        time.sleep(.06)
        now, waited = screen.front(), time.time() - start
        arrived = (now != before and (did == "url" or here(now) or waited > 1.5)) or (waited > (1.0 if already or did == "url" else 2.0) and (already or did == "url"))
        if arrived and (then != "write" or screen.focus() == "box"): time.sleep(.2); return
    if then == "write": raise Problem("Could not find where to write", "bad")


def window(do, name):
    if name.lower() == "all":
        if do != "min": raise Problem("Please name one app", "bad")
        screen.press(0x4D, 0x5B); return                                     # Windows + M
    found = screen.windows_of(name) if name else [x for x in [screen.current()] if x]
    if not found: raise Problem(f"{name[:24]} is not open", "bad")
    if screen.program_of(found[0]) == "explorer.exe" and screen.title(found[0]) in ("", "Program Manager"): raise Problem("No window is open", "bad")
    if do == "close": screen.close(found[0]); return
    if do != "min": screen.bring(found[0])
    screen.shape(found[0], do)


def scroll(where):
    if where == "top": screen.press(0x24, screen.CTRL)
    elif where == "bottom": screen.press(0x23, screen.CTRL)
    else: screen.scroll(6 if where == "up" else -6)


def tab(what, n):
    here = screen.browser()
    if not here: raise Problem("No browser is open", "bad")
    if not screen.bring(here): raise Problem("The browser did not open", "bad")
    c, s, name = screen.CTRL, screen.SHIFT, what.lower()
    keys = {"new": (0x54, c), "close": (0x57, c), "next": (0x09, c), "previous": (0x09, c, s), "reopen": (0x54, c, s), "bookmark": (0x44, c)}
    if n: screen.press(0x30 + n, c)
    elif name in keys: screen.press(*keys[name])
    elif screen.program_of(here) in ("chrome.exe", "msedge.exe", "brave.exe"):  # the browser's own tab search
        screen.press(0x41, c, s); time.sleep(.5)
        screen.send(*[(0, ord(ch), up) for ch in what for up in (0, 1)]); time.sleep(.35); screen.press(0x0D)
    else: raise Problem("Say the tab's number", "bad")


def open_app(target, n=0, fresh=False):
    """Brings an open app to the front, or starts it."""
    name = plain(target)
    if not fresh or n > 1:
        found = screen.windows_of(target)
        if n > len(found) > 0: raise Problem(f"Only {len(found)} {target[:20]} open", "bad")
        if n > 1 and not found: raise Problem(f"{target[:24]} is not open", "bad")
        if found and screen.bring(found[max(0, n - 1)]): return
    if name in ("chrome", "google chrome") and program("chrome.exe"): subprocess.Popen([program("chrome.exe")]); return
    apps = start_menu(); found = match(target, apps)
    if found: os.startfile(apps[found]); return
    exe = {"notepad": "notepad.exe", "paint": "mspaint.exe", "file explorer": "explorer.exe", "explorer": "explorer.exe", "files": "explorer.exe",
           "task manager": "taskmgr.exe", "command prompt": "cmd.exe"}.get(name)
    if exe: subprocess.Popen([exe], creationflags=0x10 if exe == "cmd.exe" else 0); return
    link_, site = LINKS.get(name, ("", SITES.get(name, "")))
    if link_ and known_link(link_.rstrip(":")): os.startfile(link_); return
    store = store_apps(); found = match(target, store)
    if found: os.startfile("shell:AppsFolder\\" + store[found]); return
    if site: open_url("https://" + site); return
    raise Problem(f"{target[:24]} is not on this PC", "bad")
