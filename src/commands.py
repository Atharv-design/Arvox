# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Spoken commands: open an app, open a website, search Google, play a video on YouTube.
The AI only fills in a small form. This file decides what may happen. Sending and deleting need a clear yes, and nothing here can pay."""
import ctypes
import difflib
import json
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from urllib.parse import quote_plus

import requests

import files
import guide
import hands
import look
import screen
import waits
import sound
import wishes
from ai import Problem, chat
from roman import romanize
from rules import bones, faithful, finish, tidy

WIN = sys.platform == "win32"
if WIN: import winreg
RULES = """You turn spoken words into steps for a Windows PC. The user message is a speech transcript between <command> tags, in Hindi, English or a mix. It often contains hearing mistakes, above all in short orders; read it by its sound: "room open kar", "rom kholo" and "prom open karo" mean Chrome, "not bad kholo" means Notepad.
Reply with one JSON object only: {"steps": [{"do": ..., "what": ..., "n": ...}]}. Give every step the user asked for, in order. n is only for a number that was said.
"app": open or switch to a program. what = its usual English name, like "Chrome", "WhatsApp", "VS Code", "File Explorer", "Calendar". n = which window, for "the second Chrome window".
"site": open a website. what = its domain, like "github.com". Use this for YouTube, Gmail and other sites when nothing should be played or searched.
"google": search the web. what = the search words. Only when Google, the internet or the web is named, when <screen> is Google, or when there is no <app> tag.
"find": search inside the app or website that is in use now, with its own search box. what = the search words.
"youtube": find or play a video, song, film or creator on YouTube. what = the search words with correct spelling of names. Use it whenever something should be played or watched, or searched on YouTube, even if Chrome or YouTube is also named. One "youtube" step already opens YouTube.
"ask": a question about what is on the screen now, like "what does this page say", "ye error kya hai", "mera order kab aayega". what = the question.
"show": the user wants to know where something is on the screen, not to press it. what = its label.
"work": something that needs several presses in the app, website or Windows Settings, where the buttons in between were not named, like "dark mode on kar do" in a website, "github pe meri repositories kholo", "is video ki quality 720 kar do", "wallpaper badlo", "unread mails dikhao". what = the whole goal in simple English, with every name and word the user said. One "work" step does all of it, so give no other steps with it. Never use it for a single visible button, for playing or searching, or for a question.
"event": put a new entry into the calendar, with a date or a time. what = the whole sentence.
"cal_view": show a date in the calendar. what = the whole sentence.
To change an entry that exists, a task list or a booking page, use "work".
"notes": make study notes or a revision document from what is on the screen. what = "notes" or "revision".
"take": copy information from the page that is open, like an email address, a price or a table. what = what to copy.
"result": open a result of a search page (Google, Bing, YouTube search...): n = its place from the top (1 = first, -1 = last), or what = words of the one wanted ("wikipedia"), with n = 0. Use it after a search step, not "tap".
"guide": the user wants to be taught how to do something in the app that is open. what = the goal.
"write": type text where the cursor is. what = exactly the text to type, with punctuation, in English letters, without the word "likho" or "write".
"close", "min", "max", "restore": close, minimize, maximize or restore a window. what = the app's name, "" for the current window, "all" for every window. For "close everything except Chrome", one "close" with what = "all except Chrome".
When the speaker changes their mind ("no no", "nahi nahi"), give only what they finally want.
"scroll": what = "up", "down", "top" or "bottom".
"tap": press something that is visible on the screen, such as a button, link, icon, menu, field or search result. what = its label as it is written on the screen, usually English, like "Subscribe", "Settings", "Dark mode", "Search box". n = which one, for "the second video link".
"media": control what is playing. what = "pause" (also for resume), "next", "previous", "mute", "louder" or "quieter".
"tab": what = "back", "forward", "refresh", "new", "close", "next", "previous", "reopen", "bookmark", or the name of an open tab to go to. n = the tab's number.
An <app> tag names the program the user is working in. Everything happens inside that program, unless another program, website, Google or YouTube is clearly named: "search ..." is "find", a song or contact name with "play", "open" or "search" is "find". Never add a step that opens a browser or another app on your own.
A <screen> tag names the site the user is looking at. The words then belong to that site unless they clearly say otherwise: on YouTube, a bare name of a creator, channel, song or topic means "youtube"; on Google, bare words mean "google".
A <typing/> tag means the cursor is in a text box. Then reply {"steps": []} for anything that could be a message, note or sentence the user wants to write, and give steps only when they clearly tell the computer to do something.
When YouTube is mentioned but no video, creator or topic is named, use "site" with "youtube.com". Never invent something to play or to write.
To write into a field, first "tap" the field and then "write".
For anything else, such as deleting files, buying, or plain talk, reply {"steps": []}. Never add steps that were not asked for."""


def steps(*all_): return json.dumps({"steps": [dict(zip(("do", "what", "n"), s)) for s in all_]})


EXAMPLES = [("", "क्रोम ओपन करो", steps(("app", "Chrome"))),
            ("", "notepad open kar and likh hey i am riya and i am testing this", steps(("app", "Notepad"), ("write", "Hey, I am Riya and I am testing this."))),
            ("", "chrome open karke youtube pe arijit singh ka kesariya chala do", steps(("youtube", "Arijit Singh Kesariya"))),
            ("YouTube", "react tutorial search karo", steps(("youtube", "React tutorial"))),
            ("", "chrome open kar aur youtube search kar", steps(("site", "youtube.com"))),
            ("YouTube", "कैरी मिनाटी", steps(("youtube", "CarryMinati"))),
            ("", "whatsapp band karo aur vs code bada karo", steps(("close", "WhatsApp"), ("app", "VS Code"), ("max", "VS Code"))),
            ("", "chrome kholo aur google pe python tutorial search karo phir pehla link kholo aur batao ye website kis baare me hai", steps(("app", "Chrome"), ("google", "python tutorial"), ("result", "", 1), ("ask", "What is this website about?"))),
            ("", "open chrome, search for best laptops under 50000, open the wikipedia result and tell me what it says", steps(("app", "Chrome"), ("google", "best laptops under 50000"), ("result", "wikipedia", 0), ("ask", "What does this page say?"))),
            ("", "doosri chrome window kholo aur naya tab", steps(("app", "Chrome", 2), ("tab", "new"))),
            ("Google", "react js free course", steps(("google", "React JS free course"))),
            ("typing", "bhai tu chrome open karke dekh le", steps()),
            ("typing", "यूट्यूब पे केसरिया चला दो", steps(("youtube", "Kesariya"))),
            ("app Spotify", "kesariya chala do", steps(("find", "Kesariya"))),
            ("app WhatsApp", "riya ko search karo", steps(("find", "Riya"))),
            ("app VS Code", "google pe react hooks search karo", steps(("google", "React hooks"))),
            ("app Notepad", "neeche jao aur ye window badi karo", steps(("scroll", "down"), ("max", ""))),
            ("YouTube", "subscribe kar do", steps(("tap", "Subscribe"))),
            ("", "settings wale button pe click karo", steps(("tap", "Settings"))),
            ("", "search box me laptop bag likho", steps(("tap", "Search box"), ("write", "Laptop bag"))),
            ("typing", "send kar do", steps(("tap", "Send"))),
            ("app Settings", "wallpaper ko slideshow kar do", steps(("work", "Set the desktop background to slideshow"))),
            ("YouTube", "is video ki quality 1080 kar do", steps(("work", "Set the quality of this video to 1080p"))),
            ("", "bold karne wala button dikhao kahan hai", steps(("show", "Bold"))),
            ("", "excel me chart banana sikhao", steps(("guide", "Make a chart in Excel"))),
            ("YouTube", "gaana aage badhao", steps(("media", "next"))),
            ("YouTube", "saari files delete kar do", steps())]
FILE_RULES = """You turn spoken words into steps for the files on a Windows PC. The user message is a speech transcript between <command> tags, in Hindi, English or a mix. It may contain hearing mistakes; use the most sensible reading.
Reply with one JSON object only: {"steps": [{"do": ..., ...}]}, in the order that was asked. Leave out fields that were not said.
do: "open", "find" (only show where it is), "open_folder", "new_folder", "rename", "move", "copy", "delete", "select", "sort", "organize", "next", "previous", "undo".
what: words from the name of the file or folder, in English letters, like "resume" or "data science notes". Keep "latest" if it was said. For new_folder, the name of the new folder in good English capitals. Empty when the user means this file, these files or the selected ones.
kind: "pdf", "image", "screenshot", "video", "audio", "word", "powerpoint", "excel", "document", "text", "archive" or "folder", when said.
place: the folder it is in, like "Downloads", when said. "here" for the open folder.
to: for move and copy, the folder it goes to. new: for rename, the new name without the ending, in good English capitals.
all: true for all files of that kind in one folder. days: a number, for files older than so many days.
by: for sort "name", "date", "size" or "type"; for organize "type", "date" or "subject".
"Organize", "clean up" or "arrange" a folder means "organize". Study files by subject means by "subject".
A <typing/> tag means the cursor is in a text box. Then reply {"steps": []} for anything that could be a message to a person, and give steps only when the computer is clearly told to do something with files.
When the words are not about files or folders on the PC, reply {"steps": [{"do": "other"}]}. Never add steps, names or folders that were not said."""
FILE_EXAMPLES = [("mera resume khol do", {"do": "open", "what": "resume"}), ("downloads me jo latest pdf hai wo kholo", {"do": "open", "what": "latest", "kind": "pdf", "place": "Downloads"}),
                 ("desktop pe new projects naam ka folder banao", {"do": "new_folder", "what": "New Projects", "place": "Desktop"}),
                 ("is file ka naam data science unit one kar do", {"do": "rename", "new": "Data Science Unit 1"}),
                 ("invoice wali pdf ko documents me daal do", {"do": "move", "what": "invoice", "kind": "pdf", "to": "Documents"}),
                 ("saare screenshots delete kar do jo ek mahine se purane hai", {"do": "delete", "kind": "screenshot", "all": True, "days": 30}),
                 ("downloads folder ko saaf kar do", {"do": "organize", "place": "Downloads", "by": "type"}),
                 ("college ki files subject ke hisab se arrange karo", {"do": "organize", "place": "College", "by": "subject"}),
                 ("iot ke notes dhoondho", {"do": "find", "what": "iot notes"}), ("chrome me new tab kholo", {"do": "other"})]
FILE_DO = {"open", "find", "open_folder", "new_folder", "rename", "move", "copy", "delete", "select", "sort", "organize", "next", "previous", "undo"}
FILE_THING = r"\b(files?|folders?|directory|pdfs?|documents?|docs?|photos?|images?|pictures?|tasveer\w*|screenshots?|downloads?|desktop|recycle bin|ppts?|presentations?|excel|word file|spreadsheets?|notes|resume|cv|assignments?|study material|ye wali|selected)\b"
FILE_ACT = r"\b(kahan|kidhar|where|open|khol\w*|dikha\w*|show|find|dhoondh?\w*|dhundh?\w*|dhoodh?\w*|khojo?|search|create|make|bana\w*|rename|naam|move|shift|daal\w*|dal do|copy|delete|hata\w*|mita\w*|remove|select|sort|organi[sz]e|arrange|saaf|clean|le jao|rakh\w*|undo|restore)\b"
# Commands said most often need no AI at all.
SITES = {"youtube": "youtube.com", "gmail": "mail.google.com", "google": "google.com", "github": "github.com",
         "instagram": "instagram.com", "facebook": "facebook.com", "linkedin": "linkedin.com", "chatgpt": "chatgpt.com"}
PROGRAMS = {"chrome", "whatsapp", "notepad", "calculator", "telegram"}
FILLER = r"\b(please|bhai|bro|zara|jara|ek|baar|ko|open|kholo|khol|kholna|khol do|karo|kar|karna|krna|karde|kardo|do|de|the|app|google(?= chrome))\b"
HEARD = {"krom": "chrome", "kroma": "chrome", "crome": "chrome", "yutyub": "youtube", "yootyoob": "youtube", "yutub": "youtube",
         "you tube": "youtube", "vhatsaep": "whatsapp", "whats app": "whatsapp", "sarch": "search", "sarcha": "search", "serch": "search", "surch": "search", "ple": "play", "skrol": "scroll", "scrol": "scroll", "daaun": "down", "ap": "up", "taib": "tab", "taeb": "tab", "nyu": "new", "nyoo": "new",
         "laaik": "like", "laik": "like", "sabsakraaib": "subscribe", "sabskraaib": "subscribe", "sabskraib": "subscribe", "sheyar": "share", "sheyara": "share", "seting": "settings", "setings": "settings", "setting": "settings", "nambars": "numbers", "nambarsa": "numbers", "batan": "button", "batana": "button", "link": "link", "linka": "link", "pres": "press", "taip": "tap",
         "daaunlods": "downloads", "daaunlodas": "downloads", "daaunlod": "download", "pest": "paste", "andu": "undo", "pholdar": "folder", "foldar": "folder", "phaails": "files", "faailen": "files", "phaailen": "files", "phaailon": "files", "faail": "file", "rijyoom": "resume", "rijyoome": "resume", "rezyoome": "resume", "rejyoome": "resume", "peedeeeph": "pdf", "peedeeef": "pdf", "skreenshot": "screenshot", "skreenshots": "screenshots", "deskatop": "desktop", "dokyooments": "documents", "dokyuments": "documents", "daakyooments": "documents", "dokyooment": "document", "dokyument": "document", "dileet": "delete", "dilit": "delete", "reenem": "rename", "rinem": "rename", "moov": "move", "kopi": "copy", "kaapi": "copy", "kat": "cut", "selekt": "select", "silekt": "select", "orgenaaij": "organize", "organaaij": "organize", "orgenaaiz": "organize", "foto": "photo", "photoj": "photos", "imej": "image", "imejes": "images", "nots": "notes", "pikchars": "pictures", "phaaind": "find", "kriet": "create", "prejenteshan": "presentation", "eksel": "excel", "letest": "latest", "asaainment": "assignment", "det": "date", "nem": "name", "saaij": "size",
         "skipa": "skip", "eskip": "skip", "iskip": "skip", "skeep": "skip", "aid": "ad", "aed": "ad", "ed": "ad", "aiad": "ad", "eda": "ad", "aids": "ads", "add": "ad", "klik": "click", "poj": "pause", "poz": "pause", "pauz": "pause", "paus": "pause", "pauj": "pause", "pawz": "pause", "myoot": "mute", "myut": "mute", "myoota": "mute", "anamyoot": "unmute", "volyoom": "volume", "volyum": "volume", "voolyoom": "volume", "veediyo": "video", "vidiyo": "video", "riphresh": "refresh", "refresha": "refresh", "baik": "back", "baek": "back", "phul": "full", "ful": "full", "skreen": "screen",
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
ACTS = r"\b(close|band kar\w*|band kr\w*|minimize|maximize|restore|switch|scroll|skip|click|tap karo|daba\w*|press|pause|resume|mute|unmute|volume|refresh|full screen|video (roko|rok do)|(new|naya|nayi|next|agla|agli|pichhla|pichla|previous|close|\d) tab|tab (band|close|khol\w*)|bookmark|window|(chhota|bada) kar\w*|open|khol\w*|launch|start karo|chal[au]\w*|play\w*|bajao?|baja do|sunao|search|dhoondh?\w*|dhundh?\w*|dhoodh?\w*|khojo?|google karo|(pe|par|pr) (jao|chalo)|(?:ye |yeh |is |ab )?(?:message|msg|mail|email|reply)(?: ko)? (?:bhej\w*|send\w*)|(?:job|naukri|role)(?: ke liye| ka| for)? (?:(?:hiring manager|recruiter|hr) (?:ko )?)?(?:cold )?(?:email|mail) (?:likho|likh do|bana do|banao|draft\w*)|job outreach|circle (?:to|and) ask|circle (?:karke|kar ke|kr ke|krke) (?:poochho|pucho|puchho|poocho|batao)|screen (?:pe|par|pr) (?:se )?(?:poochho|pucho|puchho|poocho))\b"
SOFT_ACTS = r"\b(hata+\w*|nika+l\w*|bahar (jao|nikal\w*)|kill|shut|quit|exit|get rid of|cha+hi?ye|chaiye|chahie)\b"          # orders only next to an app's or a site's name
LOOK = r"\b(search|dhoondh?\w*|dhundh?\w*|dhoodh?\w*|khojo?|dikhao?|dikha do|find|show)\b"
PLAY = r"\b(play\w*|chal[au]\w*|bajao?|baja do|sunao|laga ?do|lagao)\b"
PEOPLE = r"\b(tu|tum|tumhe|tujhe|tera|tumhara|aap|aapka|usko|unko|bhai|bro|yaar|sir|you|your|please tell)\b"


def words(raw):
    """What should be written when 'Likho' came first."""
    rest = re.sub(WRITE, "", raw, flags=re.I).strip()
    return rest or raw


AWAY = r"(?:delete|hata\w*|mita\w*|remove|erase|saaf|clear|nikaal\w*|udaa? ?do)" + r"(?: (?:kar|karo|kardo|karde|kr|kro|krdo|do|de|dena|please|bhai|yaar|zara|na))*"
MANY = {"ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "chaar": 4, "char": 4, "four": 4, "paanch": 5, "panch": 5, "five": 5}
BEFORE = r"(?:(?:last|pichh?la|pichh?li|pichh?le|aakhri|akhri|akhiri|aakhiri|ye|yeh|is|the|wala|wali|previous|this) )*"


def erase(t):
    """Changing what is written, only while the cursor is in a text box: ("erase", what, how many) or None."""
    t = re.sub(r"^(?:(?:bhai|bro|please|zara|arvox|hey|ok) )+", "", t)
    if re.fullmatch(r"undo(?: (?:karo|kar|kar do|kro|it|that|please))*|wapas (?:lao|le aao|laao)(?: (?:usko|text))?", t): return ("erase", "undo", 0)
    if re.fullmatch(r"redo(?: (?:karo|kar|kar do|kro|it))*", t): return ("erase", "redo", 0)
    if re.fullmatch(r"(?:new|nayi|nai|naya|agli|next) line(?: (?:pe|par|me|mein))?(?: (?:jao|chalo|lo|karo|do|likho))*", t): return ("erase", "newline", 0)
    num = r"(?P<n>\d|" + "|".join(MANY) + r")"
    m = re.fullmatch(BEFORE + rf"(?:{num} )?" + BEFORE + r"(?P<u>words?|shabd|lines?)(?: ko)? " + AWAY, t) or re.fullmatch(rf"(?:delete|remove|erase|clear) " + BEFORE + rf"(?:{num} )?(?P<u>words?|lines?)", t)
    if m: n = m.group("n"); return ("erase", "line" if m.group("u").startswith("line") else "word", min(9, int(n) if n and n.isdigit() else MANY.get(n, 1)))
    if re.fullmatch(r"(?:(?:ye|yeh|jo) )?(?:sab|sab kuch|saara|sara|saari|poora|pura|puri|poori)(?: (?:text|likha hua|likha|likha hai|message|ye|typing))*(?: ko)? " + AWAY + r"|(?:delete|clear|erase|remove) (?:all|everything|all text|all the text|the whole text)", t): return ("erase", "all", 0)
    if re.fullmatch(r"(?:selected|select kiya hua|jo select kiya hai|jo select hai)(?: (?:text|wala|wo|usko))*(?: ko)? " + AWAY + r"|(?:delete|remove) (?:the )?(?:selected text|selection)", t): return ("erase", "selected", 0)
    if re.fullmatch(r"(?:(?:jo|abhi|wo|ye|yeh|last|pichh?la|pichh?li|aakhri|akhri|akhiri|aakhiri) )*(?:(?:likha|likha hai|likha hua|type kiya|type kiya hai|typing|text|sentence|line likhi|wala|wali|wo|usko|use|isko|ise|ye) ?)*(?:ko )?" + AWAY + r"|(?:delete|remove|erase) (?:that|it|this|the last sentence|last sentence|the last text|last text)|scratch that", t): return ("erase", "last", 0)
    return None


typed = {"text": ""}                    # the last text Arvox wrote


def do_erase(what, n):
    """Presses the keys that every text box knows. All of it can be taken back with "undo"."""
    if screen.focus() == "none" or (screen.focus() != "box" and screen.app_now() == "File Explorer"): raise Problem("Click into the text first", "bad")          # some apps do not say where the cursor is
    c, s = screen.CTRL, screen.SHIFT
    if what not in ("word", "newline"): typed["text"] = ""
    if what in ("last", "undo"): screen.press(0x5A, c)                                            # the last paste goes as a whole
    elif what == "redo": screen.press(0x59, c)
    elif what == "newline": screen.press(0x0D, s)                                                 # Enter alone would send a chat message
    elif what == "selected": screen.press(0x2E)
    elif what == "all": screen.press(0x41, c); time.sleep(.05); screen.press(0x08)
    else:
        for _ in range(n or 1):
            if what == "word":
                text = typed["text"].rstrip()
                if text[-1:] in tuple(".?!,"): screen.press(0x08); time.sleep(.03)             # the full stop that Arvox put there is not a word
                typed["text"] = re.sub(r"\s*\S+\s*$", "", text)
                screen.press(0x25, c, s); time.sleep(.03); screen.press(0x08)
            else: screen.press(0x24, s); time.sleep(.03); screen.press(0x08); time.sleep(.03); screen.press(0x08) if n > 1 else None
            time.sleep(.03)


REPORTED = (r"\b(bola|boli|bole|bolta|bolti|bolte|bol (?:raha|rahi|rahe|diya|di)|keh (?:raha|rahi|rahe|diya)|kehta|kehti|kehte|kaha (?:tha|thi|ki|usne|ki)|puchha?|poochha?|said|says|told|asked|warna|kyunki|kyuki|because)\b")
CHANGED = r"(?i)[\s,.;-]*(?:\b(?:nahi|nahin|nai)[\s,]+(?:nahi|nahin|nai)\b|\bno[\s,]+(?:no|wait)\b|\b(?:i mean|rehne do)\b|\u0928\u0939\u0940\u0902[\s,]+\u0928\u0939\u0940\u0902)[\s,.;-]*"


def last_word(raw):
    """"Open Chrome, no no, open Notepad" means Notepad. Only when there is an order on both sides."""
    parts = re.split(CHANGED, raw)
    return parts[-1] if len(parts) > 1 and all(re.search(ACTS, simple(p)) for p in (parts[0], parts[-1])) else raw


WEB = r"\b(google|chrome|browser|internet|online|net pe|web|website|site|youtube|yt|edge|firefox|brave)\b"
PLAYER = ("Spotify", "VLC", "Media Player", "Apple Music", "iTunes", "Netflix", "Prime Video")


def stay(form, raw, app):
    """Keeps the work in the app or website that is in front. A browser or another app comes in only when the user named it."""
    t, out = simple(raw), []; named = lambda what: any(len(x) > 2 and (x in t or any(bones(x) == bones(y) for y in t.split())) for x in plain(re.sub(r"(?i)\.(com|org|in|net|co|io)\b.*|^(www|mail)\.", "", what)).split())
    for do, what, n in form:
        if do == "google" and not re.search(WEB, t): do = "find"
        elif do == "youtube" and not re.search(WEB, t) and (app in PLAYER or not re.search(PLAY + r"|\b(video|gaana|gana|song|music|movie)\b", t)): do = "find"
        elif do == "site" and not named(what) and not re.search(WEB, t): continue
        elif do == "app" and not named(what) and len(form) > 1 and not re.search(WEB, t): continue
        out.append((do, what, n))
    return out


def decide(router, order, raw, spot):
    """Write or do? Returns None for writing, otherwise the prepared action. Most sentences need no AI for this."""
    if re.match(WRITE, raw, re.I) and words(raw) != raw: return None
    t = simple(raw); told = re.match(NAME, t)
    if told: raw = " ".join(raw.split()[2 if told.group(1) else 1:]); t = simple(raw)
    if waiting and time.time() < waiting["until"]:
        if "rows" in waiting:
            n = spoken_number(t)
            if n: return [("picked", "", n)], "Files"
        elif "things" in waiting:
            n = spoken_number(t)
            if n: return [("number", "", n)], f"Pressed {n}"
        elif "choices" in waiting:
            for rx, steps_, note_ in waiting["choices"]:
                if re.fullmatch(rx, t): return steps_, note_
        elif re.fullmatch(YES, t): return [("yes", "", 0)], waiting["note"]
        if re.fullmatch(NO, t): return [("no", "", 0)], "Cancelled"
    raw = last_word(raw); t = simple(raw)
    try:
        import flows
        meant = flows.alias_for(t)                                                 # the person's own words for a command
        if meant: raw = meant; t = simple(raw)
    except Exception: pass
    bare = re.sub(r"^(?:(?:and|aur|then|phir|fir|now|ab|ok|okay|achha|acha|accha|so|to|bas|please|bhai|bro|arvox)\s+)+", "", t)
    if bare != t and len(bare.split()) >= 2: raw = t = bare                       # "and now open YouTube": the order is "open YouTube", and needs no AI
    spot.ready.wait(.35)
    writing, count = spot.box == "box", len(t.split())
    if writing and not told and re.search(REPORTED, t): return None                       # "Mummy bol rahi thi volume kam karo" is a story, not an order
    if not writing or told:
        try:
            import accent
            learned = accent.known(t)                                              # heard this way before, and it meant this, twice
            if learned: return [learned], "Done"
        except Exception: pass
    fw = fill_wish(raw)
    if fw: return [fw], "Filled"
    try:
        import skills
        kind = skills.wanted(t, getattr(spot, "app", "")) if (spot.box != "box" or told) else ""
        if kind: return [("skill", (raw, kind), 0)], "Working"                     # Excel, tests, a Gmail draft, WhatsApp, the calendar: a ready-made skill
    except Exception: pass
    if not writing and getattr(spot, "app", "") not in ("", "File Explorer") and re.fullmatch(DELETE_SELECTED, t) and not (re.match(r"(?:ise|isko|usko|use|ye|yeh|is|this|that|wo|woh)\b(?! (?:selected|item))", t) and files.last.get("paths")):
        return [("uni", ("delete",), 0)], "Deleted"      # an item in any app, asked first; "isko" after Arvox used a file still means that file
    sv = save_wish(raw, getattr(spot, "app", ""))                         # "save karo naam report desktop pe": the name and the folder, ready before Ctrl + S
    if sv: return [sv], "Saved"
    k = app_key(t, getattr(spot, "app", ""))                               # Word's bold, Notepad's save, Tab for apps that show no buttons to Windows
    if k: return [k], SAID_KEY[k[1]]
    if (writing or (not spot.box and getattr(spot, "app", "") != "File Explorer")) and erase(t): return [erase(t)], "Deleted" if erase(t)[1] not in ("undo", "redo", "newline") else {"undo": "Undone", "redo": "Done again", "newline": "New line"}[erase(t)[1]]
    m = re.fullmatch(wishes.THAT, t) if shown_last["what"] and time.time() - shown_last["at"] < 180 else None
    if m:
        how, what = m.group("how") or m.group("how2"), shown_last["what"]; on = bool(re.fullmatch(wishes.ON, how))
        return [("set", (what, on), 0) if on or re.fullmatch(wishes.OFF, how) else ("tap", what, 0)], "Working"
    hand = wishes.by_hand(t, raw, writing and not told and not getattr(spot, "hands", False))
    if hand: return hand, "Working"
    if not (count > 7 or quick(raw)):
        close = sound.meant(t, writing and not told)                       # "Rom open kar" sounds like "Chrome open kar"
        if close:
            try: return prepare(router, order, raw, form=[close])
            except Problem: pass
    then_write = re.search(ACTS + r".{0,40}\b(likh\w*|write|type)\b", " ".join(t.split()[:12]))      # "open Notepad and write ..."
    long = count > (90 if then_write else 16)
    task = not writing and count <= 80 and len(re.findall(ACTS + "|" + TASK_WORDS, t)) >= 2                # "Chrome kholo, Google pe X search karo, pehla link kholo aur batao": a task in parts, not text to type
    if not t or (long and not told and not task): return None
    see = None if task and re.search(ACTS, t) else wishes.about_screen(t, raw, spot.site, writing and not told and not getattr(spot, "hands", False))          # a long task is planned whole; its question comes at the end
    if see: return see, "Looking"
    if not told:
        here = not writing and spot.site                                 # on YouTube or Google, a bare name is enough
        nowhere = spot.box == "none" and count <= 12                    # no place to write, so it is most likely something to do
        if not (re.search(ACTS, t) or re.search(SOFT_ACTS, t) and names_target(t)) and not about_files(t) and not (quick(raw) or [("",)])[0][0] in ("file", "key") and not here and not nowhere and (writing or not quick(raw)): return None
    talk = writing and not told
    app, page = getattr(spot, "app", ""), getattr(spot, "page", False)
    if (app or page or spot.site in ("YouTube", "Google")) and not talk and len(t.split()) < 12 and not about_files(t) and not re.search(WEB, t):          # "search for X" on YouTube or Google: its own search box
        m = re.fullmatch(r"(?:please )?(?:search|find|look for|dhoondh?o|khojo?)(?: for| karo| kar)? (?P<w>.+)|(?P<x>.+?)(?: ko| naam se)? (?:search|find|dhoondh?\w*|dhundh?\w*|khoj\w*)" + ON_IT, t)
        if m and not re.search(r"\b(aur|and|phir|then|box|bar)\b", t):
            words_ = re.sub(r"(?i)^\W*(please\s+)?(search|find|look for|dhoondh?o|khojo?)(\s+(for|karo|kar))?\s+|(\s+(ko|naam se))?\s+(search|find|dhoondh?\w*|dhundh?\w*|khoj\w*)(\s+(kar|karo|kardo|karde|kr|kro|do|de|dena|please|bhai|na))*\W*$", "", romanize(raw)).strip(" .,?!")
            if re.search(r"[\u0600-\u0dff]", raw): words_ = (m.group("w") or m.group("x")).strip()                    # spoken in Hindi, so the words are already in small Roman letters
            if words_: return [("find", words_, 0)], "Searching " + words_[:30]
    try: return prepare(router, order, raw, "typing" if talk else spot.site, not (talk and re.search(PEOPLE, t)), app, page)
    except Problem: return None                                          # not a command after all, so it is written


TASK_WORDS = r"\b(batao|bata do|samjhao|samjha do|tell me|explain|summar\w*|likho|likh do|write|copy|paste|bhejo|send|link|result|website)\b"
THIS = r"(this|ye|yeh|is|current|wala|wali|window|windows|screen|page|ko|please|zara|jara|kar|karo|kardo|karde|kar do|do|de|the|to|a|an|open|kholo|khol)"
KAR = r"( (kar|karo|kardo|karde|kr|krdo|do|de|dena|please))*"
SCREEN = [(r"((is|ye|this|the|video|youtube) )*(ads?|advertisement|vigyapan)( ko)? (skip|hata\w*|band|close|chhodo?)" + KAR, ("tap", "skip")),
          (r"(please )?skip( (kar|karo|kardo|karde|kr|do|de|this|the|ye|is|ads?|video|please|ko))*", ("tap", "skip")),
          (r"((is|ye|this|the) )*(video|gaana|gana|song|music)?( ko)? ?(pause|roko|rok do)" + KAR, ("media", "pause")),
          (r"pause( (the|this|video|song|music))*" + KAR, ("media", "pause")),
          (r"((video|gaana|gana|song|music) )?(ko )?(resume|wapas chala\w*|phir se chala\w*)( (the|video|song|music))*" + KAR, ("media", "pause")),
          (r"(next|agla|agli) (video|gaana|gana|song|music)( (play|chala\w*|lagao))?" + KAR, ("media", "next")),
          (r"(previous|pichhla|pichla) (video|gaana|gana|song|music)( (play|chala\w*|lagao))?" + KAR, ("media", "previous")),
          (r"(video |sound |awaaz |awaj )?(ko )?(mute|unmute)( (the|video|sound))*" + KAR, ("media", "mute")),
          (r"(volume|awaaz|awaj|sound)( ko)?( thoda| thodi)? (up|badha\w*|tez|increase|high)" + KAR, ("media", "louder")), (r"(increase|turn up)( the)? volume", ("media", "louder")),
          (r"(volume|awaaz|awaj|sound)( ko)?( thoda| thodi)? (down|kam|ghata\w*|decrease|low|dheere)" + KAR, ("media", "quieter")), (r"(decrease|lower|turn down)( the)? volume", ("media", "quieter")),
          (r"(video )?(ko )?full ?screen( (me|mein|par|pe))?" + KAR, ("tap", "full screen")), (r"(exit full ?screen|full ?screen (se bahar|band|hata\w*|exit).*)", ("tap", "exit full screen")),
          (r"(go )?(back|peeche|peechhe|piche|pichhe)( (jao|chalo|ao))?" + KAR, ("tab", "back")), (r"(go )?(forward)( jao)?" + KAR, ("tab", "forward")),
          (r"((page|website|ye|this|the) )*(ko )?(refresh|reload)( (the|this|page))*" + KAR, ("tab", "refresh"))]
# "Subscribe pe click karo", "click on Settings", "Home button dabao": the label can be taken from the words themselves.
TAP = [r"(?:please )?(?:click|tap|press|select|dabao|daba do)(?: on)?(?: the)? (?P<what>.+?)(?: (?:pe|par|pr|ko|karo|kar do|do))*",
       r"(?P<what>.+?) (?:(?:pe|par|pr|ko|wala|wale|wali|button|btn|link) )*(?:click|tap|press|select|daba\w*)(?: (?:kar|karo|kardo|karde|kr|krdo|do|de|dena|karna|please|bhai))*",
       r"(?P<what>like|dislike|subscribe|share|save|follow)(?: (?:button|the|this|video|ko|channel))*(?: (?:kar|karo|kardo|karde|kr|do|de|dabao))+"]
ORDER = {w: n for n, all_ in enumerate(("first pehla pehle pehli", "second doosra dusra doosre doosri dusri", "third teesra tisra teesri", "fourth chautha chauthi", "fifth paanchva panchva"), 1) for w in all_.split()}
DIGITS = {w: n for n, all_ in enumerate(("one ek", "two do", "three teen tin", "four chaar char", "five paanch panch", "six chhe chhah che", "seven saat sat", "eight aath ath", "nine nau", "ten das",
          "eleven gyarah", "twelve barah", "thirteen terah", "fourteen chaudah", "fifteen pandrah", "sixteen solah", "seventeen satrah", "eighteen atharah", "nineteen unnis", "twenty bees"), 1) for w in all_.split()}


def label(t):
    """The label to press, when the sentence says it plainly. Several things in one sentence are left to the AI."""
    if len(t.split()) > 9 or re.search(r"\b(aur|and|phir|then|likh\w*|write|type)\b|\b(right|double) ?click", t): return None
    for p in TAP:
        m = re.fullmatch(p, t)
        if not m: continue
        words_, n = m.group("what").split(), 0
        if len(words_) > 1 and words_[0] in ORDER: n = ORDER[words_.pop(0)]
        words_ = [x for x in words_ if x not in ("the", "ye", "is", "wala", "wale", "wali", "zara", "please", "bhai", "arvox", "ko", "his", "her", "their", "its", "uska", "uski", "uske", "iska", "iski", "iske", "unka", "unki", "unke")]          # "his channel": the channel
        if re.search(r"\b(kab|kya|kyu\w*|kaise|kahan|kaun|hai|hain|he|tha|thi|hoga|hogi|raha|rahi|rahe|gaya|gayi|main|mera|meri|tera|tumne|maine|kal)\b", " ".join(words_)): return None         # "press conference kab hai"
        if words_ and words_ not in (["yahan"], ["here"], ["button"], ["enter"]): return ("tap", " ".join(words_), n)
    return None


def spoken_number(t):
    """12 from "12", "number 12" or "barah"."""
    left = re.sub(r"\b(number|nambar|no|press|click|dabao|daba|do(?= *$)|pe|par|karo|kar|wala|please|button)\b", " ", t).split() or t.split()
    if len(left) != 1: return 0
    return int(left[0]) if left[0].isdigit() and len(left[0]) < 4 else DIGITS.get(left[0], 0)


YES, NO = r"(hey |arvox )*(haan|han|haa|ha|yes|yeah|yep|ok|okay|sure|confirm|ji|haan ji|kar do|karo|yes please|do it)( (kar|karo|kardo|kar do|do|bhai|please|press|bhej|bhejo|bhej do|send|send karo|sort|sort karo|chalao|chala do|run))*", r"(no|nahi|nahin|na|cancel|mat karo|rehne do|stop)"
tongue = {"is": "Hinglish"}             # the language of answers
shown_last = {"what": "", "at": 0}      # what was pointed at, for "now enable it"
waiting = {}                            # a press that waits for a yes: its steps, and until when


NOW = [(r"scroll", r"(up|oopar|upar)", ("scroll", "up")), (r"scroll", r"(top|sabse oopar|sabse upar)", ("scroll", "top")),
       (r"scroll", r"(bottom|end|sabse neeche|sabse niche|last)", ("scroll", "bottom")), (r"scroll", r"(down|neeche|niche)", ("scroll", "down")),
       (r"scroll", r"", ("scroll", "down")), (r"tab", r"(new|naya|nayi|ek naya)", ("tab", "new")), (r"tab", r"(close|band)", ("tab", "close")),
       (r"tab", r"(next|agla|agli|agle)", ("tab", "next")), (r"tab", r"(previous|pichhla|pichla|pichli|pichhli|last|back)", ("tab", "previous")),
       (r"tab", r"(reopen|wapas|vaapas)", ("tab", "reopen")), (r"bookmark", r"(add|save)?", ("tab", "bookmark")),
       (r"minimize", r"(all|sab|sabhi|saari)", ("min", "all")), (r"minimize", r"", ("min", "")), (r"maximize", r"", ("max", "")),
       (r"window", r"(close|band)", ("close", "")), (r"window", r"(chhota|chhoti|small)", ("min", "")), (r"window", r"(bada|badi|big)", ("max", ""))]


DO_IT = r"(?: (?:kar|karo|kardo|karde|kr|krdo|kar do|do|de|dena|please|bhai))*"
OPEN_IT = r"(?: ko)?(?: folder)?(?: ko)? (?:khol\w*|open|dikha\w*|show)" + DO_IT


REF = r"(?:wahi|wohi|vahi|usi|same|that|wo|woh|us|is|ye|yeh)? ?(?:file|document|doc|pdf|photo|image|folder)(?: ko| ka| ki| se)?|(?:usko|usse|use|uska|uski|usse|isko|ise|iska|iski|it|that one|wahi wali|wahi wala|wohi wali|wohi wala)"


def ref_file(t):
    """ "wahi file kholo", "usko rename karo X", "use Documents me daal do", "us file ko delete karo": the file Arvox used last, never a guess.
    Only for words that point back (wahi, usko, use, it); a named file goes the normal way."""
    if not re.search(r"\b(wahi|wohi|vahi|usi|same|usko|usse|use|uska|uski|isko|ise|iska|iski|it|that one|that file|us file|wo file|woh file)\b", t): return None
    if re.search(r"\b(page|site|website|tab|video|song|gaana|app|window|message|mail|post)\b", t): return None
    pre = rf"^(?:{REF})\s+"
    m = re.fullmatch(rf"(?:{REF})\s+(?:ka |ki )?(?:naam|name)\s+(?P<n>.+?)\s+(?:rakh\w*|kar\w*|kr\w*|badal\w*|change\w*)(?: do| de| dena| please)*|(?:rename\s+)?(?:{REF})\s+(?:rename kar do|rename karo|rename kardo|rename)\s+(?:to\s+|as\s+|karke\s+)?(?P<m>.+?)(?:\s+(?:kar do|karo|rakho))?|rename\s+(?:{REF})\s+(?:to|as)\s+(?P<o>.+)", t)
    if m:
        new = next(g for g in m.groups() if g).strip()
        if new: return files.Job("rename", new=new, ref=True)
    m = re.fullmatch(rf"(?:{REF})\s+(?P<p>\w+(?: \w+)?)\s+(?:me|mein|main|pe|par|to|into|in)\s+(?P<v>daal\w*|dal\w*|rakh\w*|move\w*|bhej\w*|copy\w*|le jao)(?: do| de| dena| karo| kar do| please)*|(?P<w>move|copy)\s+(?:{REF})\s+(?:to|into|in)\s+(?P<q>\w+(?: \w+)?)", t)
    if m:
        where = (m.group("p") or m.group("q") or "").strip(); act = "copy" if re.search(r"copy", m.group("v") or m.group("w") or "") else "move"
        if where: return files.Job(act, to=where, ref=True)
    if re.fullmatch(rf"(?:{REF})\s+(?:ko\s+)?(?:delete|hata\w*|mita\w*|trash|bin me daal\w*)(?: do| de| dena| karo| kar do| please)*|delete\s+(?:{REF})", t): return files.Job("delete", ref=True)
    if re.fullmatch(rf"(?:{REF})\s+(?:ko\s+)?(?:phir se |dobara |fir se )?(?:khol\w*|open|dikha\w*|show)(?: do| de| dena| karo| kar do| please)*|(?:open|show)\s+(?:{REF})(?: again)?", t): return files.Job("open", ref=True)
    if re.fullmatch(rf"(?:{REF})\s+(?:ka |ki )?(?:folder|location|jagah)\s+(?:khol\w*|open|dikha\w*)(?: do| de| karo| kar do| please)*|(?:{REF})\s+kahan hai", t): return files.Job("show", ref=True)
    return None


def quick_file(t):
    """File commands that are always said in the same few words."""
    if re.fullmatch(r"(undo|wapas (pehle jaisa|waisa hi)|pehle jaisa)( (karo|kar|kar do|kardo|the last one|last|that))*", t): return files.Job("undo")
    ref = ref_file(t)
    if ref: return ref
    m = re.fullmatch(r"(?:open |show |kholo )(?:the |my |mera )?(\w+)(?: folder)?|(?:mera |my )?(\w+)" + OPEN_IT, t)
    if m:
        name = files.SAME.get(m.group(1) or m.group(2), m.group(1) or m.group(2))
        if name in files.PLACES: return files.Job("open_folder", name)
    if re.fullmatch(r"(next|agla|agli) (file|document|pdf|photo|image|picture)" + r"(?: (?:khol\w*|open|dikha\w*|show))?" + DO_IT, t): return files.Job("next")
    if re.fullmatch(r"(previous|pichhla|pichhli|pichla|pichli) (file|document|pdf|photo|image|picture)" + r"(?: (?:khol\w*|open|dikha\w*|show))?" + DO_IT, t): return files.Job("previous")
    m = re.fullmatch(r"(?:files? (?:ko )?)?(?:sort )?(?:by )?(name|naam|date|size|type)(?: (?:se|ke hisab se|wise))?(?: sort)?" + DO_IT, t)
    if m and "sort" in t: return files.Job("sort", by={"naam": "name"}.get(m.group(1), m.group(1)))
    return None


KEYS = [(r"(ise |isko |ye |this |selected )?(ko )?(copy)" + DO_IT, "copy"), (r"(yahan |yaha |here |ise |isko )?(ko )?(paste)( here)?" + DO_IT, "paste"), (r"(ise |isko |ye )?(ko )?(cut)" + DO_IT, "cut"),
        (r"(select all|sab select|sabko select|sab kuch select|saari files select|saare files select)" + DO_IT, "all"), (r"(ek )?(folder )?(upar|oopar) (wale |ke )?(folder )(me |mein |pe )?(jao|chalo)|(go )?up one folder|parent folder( kholo)?", "up")]


CTRL_, SHIFT_ = 0x11, 0x10
EDITORS = {"Word", "Excel", "PowerPoint", "Outlook", "Notepad", "VS Code", "Cursor", "WordPad", "OneNote"}
OFFICE = {"Word", "Excel", "PowerPoint", "Outlook", "OneNote", "WordPad"}
KAR_ = r"(?: (?:kar|karo|kardo|kar do|karde|kr|kro|do|de|dena|please|bhai|na))*"
IT_ = r"(?:(?:ise|isko|ye|yeh|this|it|text|selected|is text ko|ye text) )?(?:ko )?"
APP_KEYS = [  # (where: "editors" / "office" / app name / "all", pattern, key name)
    ("office", rf"{IT_}bold{KAR_}|make (?:it|this|the text) bold", "bold"), ("office", rf"{IT_}italic{KAR_}|make (?:it|this) italic", "italic"),
    ("office", rf"{IT_}underline{KAR_}|underline (?:it|this)", "underline"),
    ("editors", rf"(?:(?:file|document|doc|ise|isko|ye|presentation|sheet) )?(?:ko )?save{KAR_}|save (?:it|this|the file|the document|my work)", "save"),
    ("office", rf"(?:naya|nayi|new|ek naya|ek nayi) (?:document|file|doc|workbook|presentation){KAR_}(?: (?:kholo|banao|bana do|open))?|create a new (?:document|file)", "new"),
    ("office", rf"(?:print{KAR_}|print (?:it|this|the document))", "print"),
    ("office", rf"{IT_}(?:center|centre|beech me|bich me)(?: align)?{KAR_}|(?:center|centre) (?:it|this|the text)", "center"),
    ("office", rf"{IT_}(?:left|baayein|left side)(?: align)?{KAR_}|align (?:it )?left", "left"), ("office", rf"{IT_}(?:right|daayein|right side)(?: align)?{KAR_}|align (?:it )?right", "right"),
    ("office", rf"(?:font|text|akshar)(?: size)? (?:bada|badha\w*|bigger|increase|large)(?: karo| kar do| kardo)?|make (?:the )?(?:text|font) bigger", "bigger"),
    ("office", rf"(?:font|text|akshar)(?: size)? (?:chhota|chota|smaller|decrease|small|kam)(?: karo| kar do| kardo)?|make (?:the )?(?:text|font) smaller", "smaller"),
    ("PowerPoint", rf"(?:new|naya|nayi|ek naya|ek nayi) slide(?: (?:add|ad|daalo|dalo|banao|bana do|jodo))?{KAR_}|(?:add|ad) (?:a )?(?:new )?slide", "slide"),
    ("PowerPoint", rf"(?:slide ?show|presentation)(?: (?:start|shuru|chalu|chalao))+{KAR_}|start (?:the )?(?:slide ?show|presentation)|present karo", "show"),
    ("all", rf"(?:tab|next field|agla field|agle field|agla box|agle box)(?: (?:dabao|daba do|press|pe jao|me jao))?{KAR_}|press tab|go to the next field", "tab"),
    ("all", rf"(?:shift tab|previous field|pichla field|pichle field|pichla box|pichle box)(?: (?:dabao|daba do|press|pe jao|me jao))?{KAR_}|press shift tab|go to the previous field", "backtab"),
    ("all", rf"enter(?: (?:dabao|daba do|press|maaro|maro))+{KAR_}|press enter|hit enter", "enter"),
    ("all", rf"(?:escape|esc)(?: (?:dabao|daba do|press|maaro|maro))+{KAR_}|press (?:escape|esc)", "escape"),
    ("all", rf"space(?: ?bar)?(?: (?:dabao|daba do|press|maaro|maro))+{KAR_}|press (?:the )?space(?: ?bar)?", "space"),
    ("all", rf"(?P<d>up|down|left|right|upar|neeche|niche|baayein|daayein) (?:wala )?arrow(?: (?:key|dabao|daba do|press))*{KAR_}|(?:press )?(?:the )?(?P<e>up|down|left|right) arrow(?: key)?", "arrow")]
KEY_COMBOS = {"bold": (0x42, CTRL_), "italic": (0x49, CTRL_), "underline": (0x55, CTRL_), "save": (0x53, CTRL_), "new": (0x4E, CTRL_), "print": (0x50, CTRL_), "center": (0x45, CTRL_),
              "left": (0x4C, CTRL_), "right": (0x52, CTRL_), "bigger": (0xDD, CTRL_), "smaller": (0xDB, CTRL_), "slide": (0x4D, CTRL_), "show": (0x74,), "tab": (0x09,),
              "backtab": (0x09, SHIFT_), "enter": (0x0D,), "escape": (0x1B,), "space": (0x20,), "up": (0x26,), "down": (0x28,), "arrowleft": (0x25,), "arrowright": (0x27,)}
SAID_KEY = {"bold": "Bold", "italic": "Italic", "underline": "Underlined", "save": "Saved", "new": "New document", "print": "Print window", "center": "Centered", "left": "Left aligned",
            "right": "Right aligned", "bigger": "Bigger text", "smaller": "Smaller text", "slide": "New slide", "show": "Slide show", "tab": "Next field", "backtab": "Previous field",
            "enter": "Enter", "escape": "Escape", "space": "Space", "up": "Up", "down": "Down", "arrowleft": "Left", "arrowright": "Right"}


def app_key(t, app):
    """A key the app itself has for this: Ctrl + B for bold in Word, Ctrl + S to save, Tab to the next field. Only where it means that."""
    for where, pattern, name in APP_KEYS:
        if where == "office" and app not in OFFICE or where == "editors" and app not in EDITORS or where not in ("office", "editors", "all") and app != where: continue
        m = re.fullmatch(pattern, t)
        if not m: continue
        if name == "arrow":
            d = (m.group("d") or m.group("e") or "").replace("upar", "up").replace("neeche", "down").replace("niche", "down").replace("baayein", "left").replace("daayein", "right")
            name = {"left": "arrowleft", "right": "arrowright"}.get(d, d)
        return ("press", name, 0)
    return None


def place_(g): return rf"(?:(?:on|in|to|into) )?(?:the |my )?(?P<{g}>desktop|documents?|downloads?)(?: folder)?(?: (?:pe|par|me|mein|main|wale folder me))?"
SAVE_ = r"save(?: (?:karo|kar do|kardo|kar|kr|kro|karde|it|this|the file|file|kar dena|please))*"
NAMED_ = r"(?:as|naam|name|named|naam se|ke naam se|with the name|with name|by the name)"
OBJ_ = r"(?:(?:is|iss|this|ye|yeh|meri|my) )?(?:(?:file|document|doc|ise|isko|ye|kaam|work|changes) )?(?:ko )?"
SAVE_WISHES = [rf"{OBJ_}(?:{place_('p')} )?{SAVE_}(?: {NAMED_} (?P<n>.+?))?(?: {place_('p2')})?(?: {NAMED_} (?P<n2>.+?))?",
               rf"{OBJ_}(?:{place_('p')} )?(?:(?:naam|name) )?(?P<n>.+?) (?:naam|name) (?:se|rakh ?ke|rakhkar|rakh kar|de ?ke)(?: {place_('p2')})? {SAVE_}",
               rf"(?:file ka |iska )?(?:naam|name) (?P<n>.+?) (?:rakho|rakh do|rakhke|rakh ke|rakh kar|do) (?:aur |and |phir )?(?:{place_('p')} )?{SAVE_}(?: {place_('p2')})?"]


def save_wish(raw, app):
    """"File save karo", "save as report", "report naam se desktop pe save karo": one save step with the name and the folder.
    Only in editors, and only when nothing else is asked."""
    if not app or app in ("File Explorer", "Terminal"): return None                     # a browser saves web pages, Explorer has nothing to save
    said = " ".join(re.sub(r"[,!?\u0964]+|\.(?=\s|$)", " ", raw).split())
    low = said.lower()
    if "save" not in low or len(low.split()) > 14: return None
    as_new = bool(re.search(r"\bsave (?:it |this |the file )?as\b|\bsave a copy\b|\bnayi file\b|\bnew file\b", low))
    probe = re.sub(r"\bsave as\b(?! \w)", "save", low)
    probe = re.sub(r"\b(?:save a copy|save as)\b", "save as", probe)
    for rx in SAVE_WISHES:
        m = re.fullmatch(rx, probe)
        if not m: continue
        g = m.groupdict()
        name = (g.get("n") or g.get("n2") or "").strip()
        place = g.get("p") or g.get("p2") or ""
        place = {"document": "documents", "download": "downloads"}.get(place, place)
        if name and (re.search(r"\b(save|karo|kholo|band|likho|write|open)\b", name) or len(name.split()) > 6): return None
        if name:                                                               # the name as it was said, with its capital letters
            i = low.find(name); name = said[i:i + len(name)] if i >= 0 else name
        return ("save", (name, place, as_new), 0)
    return None


THEN = r"(?:\b(?:aur (?:phir|fir|uske baad|haan)|and then|and also|uske baad|uske bad|iske baad|iske bad|aur|and|then|phir se(?! )|phir|fir|also|(?<=karo )or(?= )|(?<=kar )or(?= )|(?<=kro )or(?= )|(?<=do )or(?= ))\b|\|)"
APPS = {"chrome", "google chrome", "edge", "microsoft edge", "firefox", "brave", "whatsapp", "telegram", "discord", "spotify", "notepad", "calculator", "paint", "word", "excel", "powerpoint", "outlook", "teams", "zoom", "vlc", "steam",
        "settings", "camera", "calendar", "photos", "file explorer", "explorer", "task manager", "vs code", "visual studio code", "cursor", "obs", "slack", "notion", "figma", "canva", "terminal"}
ON_IT = r"(?: (?:kar|karo|kardo|karde|kr|kro|krdo|krde|kar do|do|de|dena|karna|krna|please|bhai|yaar|zara|jara|na))*"
WINDOW = [("close", r"(?:band|close|exit|quit|bandh|hata+o|hata+ (?:do|de|dena)|hata+|nika+l (?:do|de|dena)|nika+lo|(?:se )?bahar (?:jao|nikalo|nikal do|aao)|kill|shut|get rid of)"), ("min", r"(?:minimi[sz]e|chhota|chhoti|chota|choti|neeche)"), ("max", r"(?:maximi[sz]e|bada|badi)"), ("restore", r"restore"),
          ("app", r"(?:open|launch|start|chalu|khol|kholo|kholna|khol do|kholdo|khol de|chahiye|chaahiye|chaiye|chaahie|chahie)")]
VIDEO = r"(?:(?:youtube|yt)(?: (?:ka|ki|ke|pe|par|pr|me|mein|wala|wali|wale))?(?: (?:jo|chal|raha|rahi|hai|he|wo|woh|vo|ye|us|usko|use))* )?(?:(?:the|ye|is|wo|jo) )*(?:(?:video|gaana|gana|song|music|movie|film)(?: (?:jo|chal|raha|rahi|hai|he|wo|woh|vo|us|usko|use))* )?(?:ko )?"
installed = {"at": 0, "names": set()}


def names_target(t):
    """True when the words name an app on this PC or a known website, so that "hatao" or "chahiye" is an order, not a message."""
    import engine
    w = t.split()
    return any(known_app(" ".join(w[i:j])) or " ".join(w[i:j]) in engine.SITE_NAMES for i in range(len(w)) for j in range(i + 1, min(len(w), i + 3) + 1))


def known_app(name):
    """The name when it is surely a program on this PC, so that no AI is needed to understand it."""
    name = " ".join(re.sub(r"\b(the|app|application|window|ko|se|dono|please|bhai|zara|jara|bro|yaar|mujhe|muje|mere liye|abhi)\b", " ", name).split())
    if time.time() - installed["at"] > 600:
        try: installed.update(at=time.time(), names={plain(x) for x in list(start_menu()) + list(store_apps() if WIN else ())})
        except OSError: installed["at"] = time.time()
    if name in APPS or name in installed["names"]: return {"yt": "YouTube", "whatsapp": "WhatsApp", "vs code": "VS Code", "vlc": "VLC", "obs": "OBS"}.get(name, name.title())
    return ""


def one(t):
    """A single plain command as a step, or None. Only for words that leave no doubt."""
    t = re.sub(r"^(?:(?:bhai|bro|please|zara|jara|arvox) )+(?=\S)", "", t)
    m = re.fullmatch(r"(?P<a>.+?) (?:ke alawa|ke siva|ko chhod\w*|chhod ?ke|chhodkar|ke sivay) (?:(?:baaki|baki|sab|sabhi|saare|saari|kuch|apps?|windows?|ko) )+(?:band|close)" + ON_IT, t) or re.fullmatch(r"close (?:everything|all|all apps|all windows)(?: except| but)(?: for)? (?P<a>.+)", t)
    if m and known_app(m.group("a")): return ("close", "all except " + known_app(m.group("a")), 0)
    m = re.fullmatch(r"(?:(?P<n>\w+) (?:number )?(?:wala |wale )?tab|tab (?:number )?(?P<k>\d))(?: (?:pe|par|ko))?(?: (?:khol\w*|open|jao|chalo|dikhao|switch))?" + ON_IT, t)
    if m and (ORDER.get(m.group("n") or "") or (m.group("k") or m.group("n") or "").isdigit() and len(m.group("k") or m.group("n")) == 1): return ("tab", "", ORDER.get(m.group("n") or "") or int(m.group("k") or m.group("n")))
    if re.fullmatch(r"(?:sound|awaaz|awaj|volume)(?: ko)? (?:band|off|mute|bandh)" + ON_IT, t): return ("media", "mute", 0)
    if re.fullmatch(r"(?:video|gaana|gana|song|music|movie)(?: ko)? (?:band|play|start|chala|chalao|chalu|resume)" + ON_IT, t): return ("media", "pause", 0)
    if re.fullmatch(r"(?:wapas|vapas|vaapas|piche|peeche)(?: (?:jao|chalo|ja|aao|ao))" + ON_IT, t): return ("tab", "back", 0)
    if re.fullmatch(r"(?:page (?:ke|ka|ki) )?(?:sabse|ekdum|bilkul) (?:upar|oopar)(?: (?:jao|chalo|scroll|le chalo))" + ON_IT, t): return ("scroll", "top", 0)
    if re.fullmatch(r"(?:page (?:ke|ka|ki) )?(?:(?:sabse|ekdum|bilkul) (?:neeche|niche)|(?:end|bottom|last)(?: tak| me| mein| pe)?)(?: (?:jao|chalo|scroll|le chalo))" + ON_IT, t): return ("scroll", "bottom", 0)
    if re.fullmatch(r"(?:(?:thoda|thoda sa|aur|page) )*(?:neeche|niche)(?: (?:jao|chalo|scroll))" + ON_IT, t): return ("scroll", "down", 0)
    if re.fullmatch(r"(?:(?:thoda|thoda sa|aur|page) )*(?:upar|oopar)(?: (?:jao|chalo|scroll))" + ON_IT, t): return ("scroll", "up", 0)
    for do, verb in WINDOW:
        m = re.fullmatch(rf"(?P<a>.+?) {verb}{ON_IT}", t) or re.fullmatch(rf"(?:please )?{verb}(?: (?:kar|karo|kro|do|the))* (?P<a>.+?)", t)
        name = m and (known_app(m.group("a")) or (do != "app" and {"youtube": "YouTube", "yt": "YouTube", "gmail": "Gmail", "github": "GitHub", "instagram": "Instagram", "facebook": "Facebook", "linkedin": "LinkedIn", "chatgpt": "ChatGPT"}.get(re.sub(r" (?:ko|se)$", "", m.group("a")).strip())))
        if name: return (do, name, 0)
    if re.fullmatch(VIDEO + r"(?:pause|paus|roko|rok|rok do|stop|resume)" + ON_IT, t) and re.search(r"\b(video|youtube|yt|gaana|gana|song|music|movie|film|pause|paus|resume)\b", t): return ("media", "pause", 0)
    if re.fullmatch(r"(?:pause|stop|resume)(?: the)?(?: (?:youtube|yt))?(?: (?:video|song|music|movie))?", t) and t != "stop": return ("media", "pause", 0)
    return None


def several(raw):
    """Two or more plain commands in one sentence. None when a part is not clear, because then the AI reads all of it."""
    parts = [simple(x) for x in re.split(r"[,;.|\u0964]+", romanize(raw))]
    parts = [" ".join(x.split()) for p in parts for x in re.split(THEN, p) if x.strip()]
    parts = [re.sub(r"^(?:pehle|first|sabse pehle) (?=\S+ \S)", "", p) for p in parts]
    parts = [x for p in parts for x in ([p[:len(p) // 2]] * 2 if len(p) > 11 and p[:len(p) // 2] == p[len(p) // 2 + 1:] else [p])]             # "close tab close tab"
    if not 1 < len(parts) < 7: return None
    out, names = [], []
    for p in parts:
        bare = known_app(p)
        if bare: names.append(bare); continue                      # "Chrome aur Notepad band karo": the verb comes later
        step = one(p); step = [step] if step else (quick(p, False) or wishes.result_wish(p))
        if not step and out and (close := sound.meant(p)): step = [close]                       # one part was misheard
        if not step: return None
        if names and step[0][0] not in ("close", "min", "max", "restore", "app"): return None
        out += [(step[0][0], n, 0) for n in names] + step; names = []
    out = [x for i, x in enumerate(out) if not i or x != out[i - 1] or x[0] not in ("app", "site", "min", "max", "restore")]          # Whisper sometimes writes a short order twice
    if names:                                                      # "Open Chrome and Notepad"
        if not out or out[-1][0] not in ("close", "min", "max", "restore", "app"): return None
        out += [(out[-1][0], n, 0) for n in names]
    return out


def quick(raw, more=True):
    """The most common commands, understood at once and without AI. Returns None when the AI should read it."""
    if more:
        import engine
        names = engine.open_list(raw)
        if names: return [(kind, what, 0) for kind, what in names]                # "Open Gmail, YouTube and Google Calendar": straight, no AI
        found = several(raw)
        if found: return found
    t = simple(raw)
    for words_, step in SCREEN:
        if re.fullmatch(words_, t): return [step + (0,)]
    if re.fullmatch(r"(show|screen pe|screen par)?( the)? ?(numbers?|nambar)( (dikhao?|dikha do|show|karo|lagao))*", t): return [("numbers", "", 0)]
    for words_, key in KEYS:
        if re.fullmatch(words_, t): return [("key", key, 0)]
    file_ = quick_file(t)
    if file_: return [("file", file_, 0)]
    if label(t): return [label(t)]
    for key, rest, step in NOW:
        if re.search(rf"\b{key}\b", t):
            left = " ".join(re.sub(rf"\b({key}|{THIS})\b", " ", t).split())
            if re.fullmatch(rest, left): return [step + (0,)]
    if one(t): return [one(t)]
    name = " ".join(re.sub(FILLER, " ", t).split())
    if t != name and not re.search(r"\b(open|khol\w*)\b", t): return None              # a bare "YouTube" is enough
    if name in SITES: return [("site", SITES[name], 0)]
    if name in PROGRAMS: return [("app", name.capitalize() if name != "whatsapp" else "WhatsApp", 0)]
    return None


def read_files(text):
    """The AI's answer about files as steps, or None when it was about something else."""
    m = re.search(r"\{.*\}", text, re.S)
    try: rows = json.loads(m.group())["steps"]
    except (AttributeError, ValueError, KeyError, TypeError): raise Problem("Odd reply from AI", "bad")
    if not isinstance(rows, list) or len(rows) > 6: raise Problem("Odd reply from AI", "bad")
    out = []
    for r in rows:
        if not isinstance(r, dict): raise Problem("Odd reply from AI", "bad")
        if r.get("do") == "other": return None
        if r.get("do") not in FILE_DO: raise Problem("Odd reply from AI", "bad")
        text_ = lambda key: " ".join(romanize(str(r.get(key) or "")).split())[:120]
        days = r.get("days"); days = days if isinstance(days, int) and 0 < days < 4000 else 0
        out.append(("file", files.Job(r["do"], text_("what"), text_("kind").lower(), text_("place"), text_("to"), r.get("all") is True, days, text_("by").lower(), text_("new")), 0))
    return out


def about_files(t): return bool(re.search(FILE_THING, t) and re.search(FILE_ACT, t))


def understand_files(router, order, raw, where):
    messages = [{"role": "system", "content": FILE_RULES}]
    for said, answer in FILE_EXAMPLES:
        messages += [{"role": "user", "content": f"<command>{said}</command>"}, {"role": "assistant", "content": json.dumps({"steps": [answer]})}]
    messages.append({"role": "user", "content": ("<typing/>" if where == "typing" else "") + f"<command>{raw[:600]}</command>"})
    out, _, _ = router.run("chat", order, lambda provider, url, key, model, how, left: read_files(chat(url, key, model, messages, min(left, 7), provider)), 11)
    return out


ACTIONS = {"app", "site", "google", "youtube", "write", "close", "min", "max", "restore", "scroll", "tab", "tap", "media", "ask", "show", "guide", "find", "work", "take", "notes", "event", "cal_view", "result"}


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
        if do == "tab" and re.fullmatch(r"[1-9]", what): what, n = "", int(what)
        out.append((do, what, n if isinstance(n, int) and 0 < n < 10 else 0))
    return out


def understand(router, order, raw, where="", fast=True, app=""):
    found = quick(raw) if fast else None
    if found: return found
    if files.allowed["on"] and about_files(simple(raw)):
        found = understand_files(router, order, raw, where)
        if found is not None: return found
    messages = [{"role": "system", "content": RULES}]
    def ask(site, said, app=""): return (f"<app>{app}</app>" if app else f"<app>{site[4:]}</app>" if site.startswith("app ") else "") + ("" if site.startswith("app ") else "<typing/>" if site == "typing" else f"<screen>{site}</screen>" if site else "") + f"<command>{said}</command>"
    for site, said, answer in EXAMPLES:
        messages += [{"role": "user", "content": ask(site, said)}, {"role": "assistant", "content": answer}]
    messages.append({"role": "user", "content": ask(where, raw[:900], app)})
    form, _, _ = router.run("chat", order, lambda provider, url, key, model, how, left:
                            read_form(chat(url, key, model, messages, min(left, 7), provider)), 11)
    import engine
    return engine.vet(form, raw)                                       # the AI explains; only what the user named is opened


def first_video(page):
    """(id, title) of the first normal video on a YouTube results page. Adverts and Shorts are stored under other names."""
    m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
    if not m: return None
    t = re.compile(r'"title":\{"runs":\[\{"text":("(?:[^"\\]|\\.)*")').search(page, m.end(), m.end() + 6000)
    try: title = json.loads(t.group(1)) if t else ""
    except ValueError: title = ""
    return m.group(1), title


def prepare(router, order, raw, where="", fast=True, app="", page=False, form=None):
    """Everything that can be done before the key is let go. Returns (steps ready to run, words to show)."""
    ready, notes = [], []
    given = form; form = form or understand(router, order, raw, where, fast, app)
    if (app or page) and not given: form = stay(form, raw, app)
    import engine
    opens = [("app", what) if do == "app" else ("site", what) for do, what, n in form if do in ("app", "site")]
    for do, what, n in form:
        if do == "check": continue
        if do == "index": ready.append((do, what, n)); notes.append("Looking in memory"); continue
        if do == "learn": ready.append((do, what, n)); notes.append("Learned tasks"); continue
        if do in ("event", "cal_view"): ready.append((do, raw, 0)); notes.append("Calendar"); continue
        if do == "notes": ready.append((do, "revision" if "revision" in what.lower() else "notes", 0)); notes.append("Making notes"); continue
        if do in ("work", "take"): ready.append((do, raw if do == "take" else (what or raw, raw), 0)); notes.append("Working"); continue
        if do in ("ask", "show", "guide"): ready.append((do, raw if do == "ask" else what, n)); notes.append("Looking"); continue
        if do == "file": ready.append((do, what, n)); notes.append("Files"); continue
        if do == "find": ready.append((do, what, n) if what else ("tap", "search box", 0)); notes.append("Searching " + what[:30]); continue
        if do == "youtube" and what.lower() in ("", "youtube", "video", "videos"): do, what = "site", "youtube.com"
        if do in ("app", "site", "google", "youtube", "write", "tap", "show", "ask", "guide") and not what: raise Problem("Not a command", "bad")
        if do == "write" and not faithful(raw, what): what = finish(tidy(after_write(raw), "Clean"), "Clean")          # only what was really said
        if do == "media" and what not in screen.MEDIA: raise Problem("Not a command", "bad")
        if do in ("site", "google", "youtube"): target, note = link(do, what, raw); ready.append(("url", target, n))
        else:
            ready.append((do, what, n))
            note = {"app": "Opening " + what, "write": "Written", "close": "Closing " + (what or "window"), "min": "Minimized", "max": "Maximized",
                    "restore": "Restored", "scroll": "Scrolling", "tap": "Pressed " + what,
                    "key": {"copy": "Copied", "paste": "Pasted", "cut": "Cut", "all": "All selected"}.get(what, "Up one folder"),
                    "media": {"next": "Next", "previous": "Previous", "mute": "Mute", "louder": "Volume up", "quieter": "Volume down"}.get(what, "Play or pause"), "numbers": "Numbers", "mark": "Marked", "clear": "Cleared", "step": "Next step", "tab": {"new": "New tab", "close": "Tab closed", "bookmark": "Bookmarked", "back": "Back", "forward": "Forward", "refresh": "Refreshed"}.get(what, "Switching tab")}[do]
        notes.append(note)
    if not ready: raise Problem("Not a command", "bad")
    ready = engine.order(ready)                                        # steps that need a yes come last
    if len(opens) > 1 and not any(s[0] == "write" for s in ready): ready.append(("check", opens, 0))          # several apps and sites: each one is checked after opening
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
        for folder, _, names in os.walk(top):
            for f in names:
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
    for w in (want, re.sub(r"^(?:windows|microsoft|ms) ", "", want), re.sub(r" (?:app|application)$", "", want)):          # "Windows Settings" is Settings
        if w in all_: return all_[w]
    words = [p for p in all_ if set(want.split()) <= set(p.split()) and len(set(p.split()) - set(want.split())) <= 2]          # never a name with many more words ("Windows Subsystem for Linux Settings")
    if words: return all_[min(words, key=len)]
    near = difflib.get_close_matches(want, list(all_), 1, .82)
    return all_[near[0]] if near else None


def open_url(url, new=False):
    """Uses the current tab when nothing is lost by it, otherwise a new tab in Chrome or the user's own browser."""
    front_ = screen.front() if WIN else 0; mine = screen.path_of(front_) if front_ and screen.program_of(front_) in screen.BROWSERS else ""       # the browser in use, not always Chrome
    window = 0 if new else screen.browser()
    if window and screen.same_tab(screen.tab(screen.title(window)), url) and screen.go(window, url): return
    chrome = mine or (screen.path_of(window or screen.browser()) if WIN and (window or screen.browser()) else "") or program("chrome.exe")
    if chrome: subprocess.Popen([chrome, url])
    else: webbrowser.open(url)


def run(ready, raw="", stopped=lambda: False, ai=(None, []), notes=None):
    """Does the steps one after another. notes gets the words to show. Returns text that still has to be typed, because typing needs the clipboard."""
    new_tab = bool(re.search(r"\b(new|naya|naye|nayi|dusre|doosre) tab\b", simple(raw)))
    text, sure, carried = None, False, ""
    if ready[0][0] == "no": waiting.clear(); return None
    if ready[0][0] == "yes": ready, sure = waiting.get("steps") or [], True
    shown, rows, rest = waiting.get("things") or [], waiting.get("rows") or [], waiting.get("rest"); waiting.clear()
    if ready and ready[0][0] == "picked":
        n = ready[0][2]
        if not 0 < n <= len(rows): raise Problem("That number is not there", "bad")
        job = rest[0][1]; job.items = [rows[n - 1].path]; ready = rest
    if not ready: raise Problem("Say it again, please", "bad")
    for i, (do, what, n) in enumerate(ready):
        if stopped(): raise Problem("Stopped", "bad")
        before = screen.front()
        if text is not None: break                                          # nothing after the writing, so no text goes to a wrong place
        if do == "url":
            import engine
            site = re.sub(r"^https?://|^www\.", "", what).split("/")[0]
            words = engine.TITLE_WORDS.get(site, ()) + tuple(k for k, v in engine.SITE_NAMES.items() if v == site)
            if new_tab or site not in engine.SITE_NAMES.values() or not re.fullmatch(r"https?://(?:www\.)?[^/?#]+/?", what) or not open_tab(words[0] if words else site, words): open_url(what, new_tab)          # a site already open in a tab: that tab
        elif do == "check":
            import engine
            missing = engine.opened(what, stopped)
            if stopped(): raise Problem("Stopped", "bad")
            name = lambda k, w: w if k == "app" else next((n.title() for n, v in engine.SITE_NAMES.items() if v == w), w)
            if missing: raise Problem("Opened, not seen yet: " + ", ".join(name(k, w) for k, w in missing)[:60], "unsure")          # tried, but not confirmed: never shown as done
            notes is None or notes.append(f"All {len(what)} open and checked")
        elif do == "app": open_app(what, n, fresh=any(s[0] == "write" for s in ready[i:]))
        elif do == "write":
            text = what or carried
            if not text: raise Problem("Nothing to write", "bad")
        elif do == "result":                                                  # "pehla link kholo" on a search page
            name = look.open_result(what, n or 1, stopped)
            notes is None or notes.append("Opened: " + " ".join(name.split())[:50])
        elif do == "fact":                                                    # "is page se heading copy karke Notepad me likho": the words on the page, then the app
            import universal
            if universal.PAGE_TEXT.fullmatch(what.strip()):                           # the whole text: read, not chosen by the AI
                try: carried = universal.page_text()
                except universal.Problem as p: raise Problem(str(p), p.kind)
            else: carried = hands.fact(what, ai)[0]
            notes is None or notes.append("Copied: " + " ".join(carried.split())[:40])
        elif do == "scroll": scroll(what)
        elif do == "find":
            import universal
            find_in(universal.cleaned_search(what), raw, stopped)
            if WIN and screen.showing() in ("YouTube", "Google"):                    # a misheard name ("Carrie Minati"): the site's own fix is taken, without making the user wait
                here = screen.current(); threading.Thread(target=look.fix_spelling, args=(here, 2.5, lambda: screen.current() != here), daemon=True).start()
        elif do == "erase": do_erase(what, n)
        elif do == "media": screen.media(what)
        elif do == "uni":
            note = universal_step(what, stopped)
            if notes is not None and note: notes.append(note)
        elif do == "save" or do == "press" and what in ("save", "print") or do == "predict":
            note = predicted(do, what, ready, i, stopped)
            if notes is not None and note: notes.append(note)
        elif do == "press": screen.press(*KEY_COMBOS[what])
        elif do == "key": screen.press(*{"copy": (0x43, screen.CTRL), "paste": (0x56, screen.CTRL), "cut": (0x58, screen.CTRL), "all": (0x41, screen.CTRL), "up": (0x26, screen.ALT)}[what])
        elif do == "ask": guide.answer(what, ai, tongue["is"])
        elif do == "show": shown_last.update(what=what, at=time.time()); guide.where(what, n, raw, ai, tongue["is"])
        elif do == "work": raise guide.Show(work=what if isinstance(what, tuple) else (what, what))
        elif do == "take": hands.take(what, ai)
        elif do == "notes": note = hands.notes(what, ai); notes is None or notes.append(note)
        elif do == "event":
            import cal
            e = cal.event(what)
            if not e: raise Problem("Say a day or a time for it", "bad")
            spot = screen.Spot(); spot.ready.wait(.5); where = cal.where_to(spot.site or "", screen.program_of(screen.current()) if WIN else "", what)
            link = cal.new_entry(e, where, "outlook.office" in (spot.site or ""))
            if where == "app": os.startfile(link)
            else: open_url(link, True)
            waiting.update(steps=[("save_entry", where, 0)], until=time.time() + 120, note="Saved in the calendar")
            raise guide.Show(card=e.text() + "\n\nCheck it in the calendar. Say yes to save it.", title="New calendar entry")
        elif do == "index": index_step(what, notes, ai)
        elif do == "learn": learn_step(what, notes)
        elif do == "flow": flow_step(what, notes)
        elif do == "care": care_step(what, notes, ai)
        elif do == "skill":
            import skills
            note = skills.handle(what[0], ai, stopped, getattr(screen, "app_now", lambda: "")() if WIN else "", screen.title(screen.front()) if WIN else "", what[1])
            if notes is not None and note: notes.append(note)
        elif do == "skill_yes":
            import skills
            note = skills.confirm(what)
            if notes is not None and note: notes.append(note)
        elif do == "skill_pick":
            import skills
            note = skills.picked(*what)
            if notes is not None and note: notes.append(note)
        elif do == "save_entry":
            end = time.time() + 10
            while True:
                try: look.tap("save", 0, "save", ai, True, stopped); break
                except Problem:
                    if time.time() > end or stopped(): raise Problem("I cannot see the Save button. Please press it yourself", "bad")
                    time.sleep(.6)
            if notes is not None: notes.append("Saved in the calendar")
        elif do == "cal_view":
            import cal
            day = cal.day_of(" " + simple(what) + " ", __import__("datetime").datetime.now()) or __import__("datetime").date.today()
            spot = screen.Spot(); spot.ready.wait(.5); where = cal.where_to(spot.site or "", screen.program_of(screen.current()) if WIN else "", what)
            if where == "app": where = "google"
            open_url(cal.view(day, where, "week" if re.search(r"\b(week|hafta|hafte)\b", simple(what)) else "day", "outlook.office" in (spot.site or "")))
            if notes is not None: notes.append(day.strftime("%a %d %b"))
        elif do == "link": raise guide.Show(copy=hands.address(), card="", title="")
        elif do == "select": note = hands.select(what); notes is None or notes.append("Selected " + note[:30])
        elif do == "click":
            name = look.tap(what[1], n, raw, ai, sure, stopped, what[0]) if what[1] else look.here(what[0])
            if notes is not None: notes.append(f"{what[0].capitalize()} clicked {name[:30]}")
        elif do == "set":
            try: note = hands.setting(what[0], what[1], screen.app_now(), sure, stopped)
            except Problem as p:
                if p.kind == "ask": waiting.update(steps=ready[i:], until=time.time() + 20, note=what[0].capitalize())
                raise
            sure = False
            if note is None: raise guide.Show(work=(raw, raw))                             # not visible as a switch, so the way there is looked for
            if notes is not None: notes.append(note)
        elif do == "guide": raise guide.Show(guide=guide.Guide(what, ai, tongue["is"]))
        elif do == "step": raise guide.Show(step=what)
        elif do == "clear": raise guide.Show(clear=True)
        elif do == "mark":
            shape, name, words_ = what
            if re.fullmatch(r"(ye|yeh|is|iss|this|it|yahan|here|mouse)", name): guide.at_pointer(shape, words_)
            guide.where(name, n, raw, ai, tongue["is"], shape, words_ or " ")
        elif do == "file":
            if what.act == "undo" and (time.time() - files.changed["at"] > 900 or screen.focus() == "box"): screen.press(0x5A, screen.CTRL); continue      # nothing of Arvox's own to undo, so it is the app's undo
            try: note = files.do(what, sure, ai)
            except Problem as p:
                if p.kind == "ask": waiting.update(steps=[("file", p.job, 0)] + ready[i + 1:], until=time.time() + 25, note="Files")
                if p.kind == "pick": waiting.update(rows=p.rows, rest=[("file", p.job, 0)] + ready[i + 1:], until=time.time() + 25, note="Files")
                raise
            sure = False
            if notes is not None: notes.append(note)
        elif do == "numbers": show_numbers(look.all_numbers(), ())
        elif do == "number":
            thing = what if isinstance(what, look.Thing) else shown[n - 1] if 0 < n <= len(shown) else None
            if not thing: raise Problem("That number is not there", "bad")
            try: name = look.press_number(thing, sure)
            except Problem as p:
                if p.kind == "ask": waiting.update(steps=[("number", thing, 0)], until=time.time() + 20, note="Pressed")
                raise
            sure = False
            if notes is not None: notes.append("Pressed " + name[:40])
        elif do == "tap":
            picked = hands.either(what, raw)
            if picked:
                if notes is not None: notes.append("Selected " + picked[:30])
                continue
            try: name = look.tap("skip" if what == "skip" else what, n, raw, ai, sure, stopped)
            except Problem as p:
                if p.kind == "ask": waiting.update(steps=ready[i:], until=time.time() + 20, note="Pressed " + what)
                if p.kind == "numbers": show_numbers(p.things, ready[i + 1:])
                raise
            sure = False                                                    # one yes is for one press
            if notes is not None: notes.append("Ad skipped" if what == "skip" else "Pressed " + name[:40])
        elif do == "tab": tab(what, n, raw)
        else:
            try:
                note = window(do, what, sure)
                if note and notes is not None: notes.append(note)
            except Problem as p:
                if p.kind == "ask" and "choices" not in waiting: waiting.update(steps=ready[i:], until=time.time() + 20, note="Closing the others")
                raise
            sure = False
        if i + 1 < len(ready): settle((do, what, n), ready[i + 1][0], before, stopped)
    return text


def show_numbers(things, then):
    """Everything gets a number on the screen, and the next words can simply be that number."""
    waiting.update(things=things, until=time.time() + 15, note="")
    raise Problem("Say the number", "numbers")


def settle(step, then, before, stopped):
    """Waits until the last step has really happened, so that the next one lands in the right window."""
    did, what, _ = step
    if did == "tap" and then == "write":
        end = time.time() + 2
        while time.time() < end and not stopped():
            time.sleep(.08)
            place = screen.focus()
            if place in ("box", "address") or (not place and look.last.get("box") and time.time() > end - 1): return
        raise Problem("Could not find where to write", "bad")
    if did not in ("app", "url"):                                              # wait only until the screen has settled, not a fixed time
        if did == "tap":
            try: key = screen.program_of(screen.front()) if screen.WIN and screen.front() else ""
            except Exception: key = ""
            waits.ready(stopped, base=.9, key=key, least=.1)
        else: time.sleep(.15)
        return
    if then in ("url", "app", "check") and did in ("url", "app"): time.sleep(.3); return          # one after another: the check at the end looks at all of them together
    here = lambda x: bool(x) and did == "app" and screen.fits(what, screen.program_of(x), screen.title(x)) > 0
    key = f"open {did}:{str(what).lower()[:40]}"
    start, limit = time.time(), waits.budget(key, 6 if then == "write" else 2.5)          # an app that was slow before gets more time
    already = here(before)                                                    # its window was in front before, so look a little longer
    while time.time() - start < limit and not stopped():
        time.sleep(.06)
        now, waited = screen.front(), time.time() - start
        arrived = (now != before and (did == "url" or here(now) or waited > 1.5)) or (waited > (1.0 if already or did == "url" else 2.0) and (already or did == "url"))
        if arrived and (then != "write" or screen.focus() == "box"):
            waits.note(key, time.time() - start); waits.until(lambda: not screen.busy(), .6, stopped); return
    waits.note(key, limit)
    if then == "write": raise Problem("Could not find where to write", "bad")


def predicted(do, what, ready, i, stopped):
    """Steps that know what comes next (predict.py): save, print, and the answers to "replace?" and "save changes?"."""
    import predict
    try:
        if do == "predict":
            return predict.replace(stopped) if what[0] == "replace" else predict.answer(what[1], stopped)
        if not WIN:
            screen.press(*KEY_COMBOS["save" if do == "save" else what]); return SAID_KEY["save" if do == "save" else what]
        app = screen.app_now()
        if do == "press" and what == "print": return predict.printing(app, stopped)
        name, place, as_new = what if do == "save" else ("", "", False)
        if app in EDITORS: return predict.save(app, name, place, as_new, stopped)
        import universal
        try: return universal.save(name, place, as_new, stopped)
        except universal.Problem as p:
            if not p.kind == "bad" or not str(p).startswith("This app shows no Save"): raise Problem(str(p), p.kind)
            return "Pressed " + look.tap("save", 0, "save", (None, []), False, stopped)[:40]          # an app's own "Save to library" and the like, as before
    except predict.Problem as p:
        if p.kind == "ask": waiting.update(steps=[("predict", ("replace",), 0)], until=time.time() + 60, note="Replaced")
        if p.kind == "choose":
            waiting.update(choices=UNSAVED_CHOICES, until=time.time() + 120, note="Done"); raise Problem(str(p), "ask")
        raise Problem(str(p), p.kind)


def universal_step(what, stopped):
    """Steps that work in any app (universal.py): fill a box, delete the selected item (asked first)."""
    import universal
    try:
        if what[0] == "fill": return universal.fill(what[1], what[2], stopped=stopped)
        if what[0] == "delete": universal.ask_delete(stopped)
        if what[0] == "delete_yes": return universal.delete(stopped)
    except universal.Problem as p:
        if p.kind == "ask": waiting.update(steps=[("uni", ("delete_yes",), 0)], until=time.time() + 60, note="Deleted")
        raise Problem(str(p), p.kind)


LABEL_ = r"(?P<l>file ?name|file ka naam|naam|name|search(?: box)?|email|e-mail|title|subject|address|username|user name|[a-z]+ (?:box|field))"
FILL_VERB_ = r"(?:bhar do|bharo|bhar de|bhardo|bhar dena|fill karo|fill kar do|fill|daal do|daalo|dalo|daldo|type karo|type kar do|enter karo)"
DIALOG_ = r"(?:(?:jo |is |iss |the |this |open )?(?:dialog|window|box|form|popup)(?: (?:khula hai|khuli hai|open hai|jo khula hai|that is open|which is open))?(?: (?:usme|usmein|us me|isme|ismein|me|mein|main|in it|in))? )?"
FILL_WISHES = [rf"{DIALOG_}{LABEL_}(?: (?:wale|wali))?(?: (?:box|field|jagah))?(?: (?:me|mein|main|par|pe|in))? (?P<t>.+?) {FILL_VERB_}",
               rf"{DIALOG_}(?P<t>.+?) (?:naam|name|file name) {FILL_VERB_}",
               rf"fill (?:the )?{LABEL_}(?: box| field)? with (?P<t>.+)", rf"(?:type|enter|put|write) (?P<t>.+?) in(?:to)? the {LABEL_}(?: box| field)?"]
DELETE_SELECTED = r"(?:(?:is|iss|this) (?:app|application|window|list)(?: (?:me|mein|main|in))? )?(?:(?:jo )?(?:selected|select kiya hua|select kiya|select kiye hue|chuna hua|highlighted|ye|yeh|ise|isko|this|is|that|wo|woh)(?: (?:hai|wala|wali|item|cheez|chiz|row|entry|email|mail|song|gaana|note|message|task|one))*)(?: (?:usko|use|ise|isko|ko))? (?:delete|remove|hata|hatao|hata do|mita do|delete it)(?: (?:karo|kar do|kardo|kr do|kro|please|de|do))*|delete (?:the )?selected(?: item| one| row| entry)?"


def fill_wish(raw):
    """"File name me report bharo", "jo dialog khula hai usmein file name report bhar do": (label, text), the text as it was said."""
    said = " ".join(re.sub(r"[,!?\u0964]+|\.(?=\s|$)", " ", raw).split()); low = said.lower()
    if not re.search(r"\b(bhar|fill|daal|dal|likh|type|enter|put|write)", low) or len(low.split()) > 18: return None
    for rx in FILL_WISHES:
        m = re.fullmatch(rx, low)
        if not m: continue
        label, text = m.groupdict().get("l") or "file name", m.group("t").strip()
        if not text or re.search(r"\b(password|passcode|otp|pin|cvv)\b", label + " " + text): return None
        if re.fullmatch(r"(me|mein|main|usme|usmein|isme|ismein|in|it|ye|yeh)", text): return None
        i = low.rfind(text); text = said[i:i + len(text)] if i >= 0 else text
        return ("uni", ("fill", label.replace("file ka naam", "file name").replace("naam", "file name") if label in ("naam", "file ka naam") else label, text), 0)
    return None


UNSAVED_CHOICES = [(r"(?:(?:haan|han|ha|yes|ok|okay) )?(?:save(?: (?:karo|kar do|kardo|kar|kr|kro|it|changes|please|kar ke band karo|karke band karo))*|haan|yes|ok|okay)", [("predict", ("answer", "save"), 0)], "Saved"),
                   (r"(?:save mat karo|save nahi karna|save nahi|mat save karo|bina save(?: kiye)?(?: band karo)?|don'?t save|don ?t save|do not save|no don'?t save|discard|nahi save karna)", [("predict", ("answer", "dont"), 0)], "Closed without saving"),
                   (r"(?:rehne do|rahne do|cancel|nahi|no|mat karo|band mat karo|stop|ruko)", [("predict", ("answer", "cancel"), 0)], "Kept open")]


def window(do, name, sure=False):
    if name.lower().startswith("all except "):
        keep = set(screen.windows_of(name[11:])); rest = [x for x in screen.windows() if x not in keep and screen.title(x) and screen.program_of(x) not in ("explorer.exe", "arvox.exe", "python.exe") or
                                                              (screen.program_of(x) == "explorer.exe" and screen.title(x) not in ("", "Program Manager") and x not in keep)]
        if not keep: raise Problem(f"{name[11:35]} is not open", "bad")
        if not rest: raise Problem("Nothing else is open", "bad")
        if not sure: raise Problem(f"Close {len(rest)} other windows? Say yes", "ask")
        for x in rest: screen.close(x)
        return
    if name.lower() == "all":
        if do != "min": raise Problem("Please name one app", "bad")
        screen.press(0x4D, 0x5B); return                                     # Windows + M
    found = screen.windows_of(name) if name else [x for x in [screen.current()] if x]
    if not found and plain(name) in SITES:                                   # a website lives in a tab, and the other tabs stay open
        found = [x for x in screen.windows() if screen.program_of(x) in screen.BROWSERS and plain(name) in plain(screen.title(x)).split()][:1]
        if found and do == "close":
            if not screen.bring(found[0]): raise Problem("The browser did not open", "bad")
            screen.press(0x57, screen.CTRL); return
    if not found: raise Problem(f"{name[:24]} is not open", "bad")
    if screen.program_of(found[0]) == "explorer.exe" and screen.title(found[0]) in ("", "Program Manager"): raise Problem("No window is open", "bad")
    if do == "close":
        app = (screen.app_now() if not name else name) if WIN else ""
        screen.close(found[0])
        if not WIN: return
        import predict
        try: return predict.closing(found[0], app)
        except predict.Problem as p:
            if p.kind == "choose": waiting.update(choices=UNSAVED_CHOICES, until=time.time() + 120, note="Done"); raise Problem(str(p), "ask")
            raise Problem(str(p), p.kind)
    if do != "min": screen.bring(found[0])
    screen.shape(found[0], do)


def scroll(where):
    if where == "top": screen.press(0x24, screen.CTRL)
    elif where == "bottom": screen.press(0x23, screen.CTRL)
    else: screen.scroll(6 if where == "up" else -6)


CHATS = ("WhatsApp", "Telegram", "Discord", "Teams", "Slack", "Outlook", "Word", "Notepad", "Acrobat")         # there, Enter would open or change something
FIND_KEY = {"explorer.exe": (0x45, 0x11), "notepad.exe": (0x46, 0x11), "winword.exe": (0x46, 0x11), "excel.exe": (0x46, 0x11), "code.exe": (0x46, 0x11), "cursor.exe": (0x46, 0x11), "spotify.exe": (0x4B, 0x11), "whatsapp.exe": (0x46, 0x11),
            "whatsapp.root.exe": (0x46, 0x11), "telegram.exe": (0x46, 0x11), "discord.exe": (0x4B, 0x11), "slack.exe": (0x4B, 0x11), "ms-teams.exe": (0x45, 0x11), "outlook.exe": (0x45, 0x11), "olk.exe": (0x45, 0x11), "acrobat.exe": (0x46, 0x11)}


def small_box():
    """True when the cursor is in a field of one line, such as a search box."""
    with look.Eyes() as eyes:
        now = eyes.get(eyes.auto, 8); place = eyes.place(now) if now else None                # the element with the cursor
        return bool(place) and place[3] - place[1] < 110


def find_in(what, raw="", stopped=lambda: False):
    """Searches with the search box of the app or website in front. Never types when it is not sure that the cursor is in that box."""
    window = screen.current(); program_ = screen.program_of(window); app = screen.app_now()
    with look.Eyes() as eyes:
        end = time.time() + (1.6 if program_ in screen.BROWSERS else .4)
        while True:
            fields = [t for x in look.surfaces(window) for t in eyes.things(x) if not t.secret and re.search(r"\b(search|khoj\w*|find)\b", look.clean(t.name) + " " + look.clean(t.help) + " " + t.hint) and look.clean(t.name) != "address and search bar" and "address" not in look.clean(t.name)]
            boxes = [t for t in fields if t.kind in ("text box", "list")]; found = (boxes or [t for t in fields if t.kind == "button" and len(t.name) < 40] or [None])[0]
            if found or time.time() > end: break
            time.sleep(.15)
        if stopped(): raise Problem("Stopped", "bad")
        if found and program_ not in FIND_KEY or boxes: look.click(found, eyes)
        elif program_ in FIND_KEY: screen.press(*FIND_KEY[program_])
        elif program_ in screen.BROWSERS: open_url(search(what), True); return                 # a page without a search of its own
        else: raise Problem("No search box here", "bad")
    end = time.time() + 1.5
    while not (screen.focus() == "box" and small_box()):                                      # the page of a document is a box too, but a tall one
        if time.time() > end or stopped(): raise Problem("No search box here", "bad")
        time.sleep(.08)
    if screen.current() != window and screen.program_of(screen.current()) != program_: raise Problem("The window changed", "bad")
    if boxes: screen.press(0x41, screen.CTRL)                                                  # an old search is replaced
    time.sleep(.12); screen.send(*[(0, ord(c), up) for c in what for up in (0, 1)])
    if app not in CHATS: time.sleep(.15); screen.press(0x0D)


def tab(what, n, raw=""):
    app = screen.app_now()
    if app and not re.search(WEB, simple(raw)): return app_tab(app, what.lower(), n)
    here = screen.browser()
    if not here: raise Problem("No browser is open", "bad")
    if not screen.bring(here): raise Problem("The browser did not open", "bad")
    c, s, name = screen.CTRL, screen.SHIFT, what.lower()
    keys = {"new": (0x54, c), "close": (0x57, c), "next": (0x09, c), "previous": (0x09, c, s), "reopen": (0x54, c, s), "bookmark": (0x44, c), "back": (0x25, screen.ALT), "forward": (0x27, screen.ALT), "refresh": (0x74,)}
    if n: screen.press(0x30 + n, c)
    elif name in keys: screen.press(*keys[name])
    elif screen.program_of(here) in ("chrome.exe", "msedge.exe", "brave.exe"):  # the browser's own tab search
        screen.press(0x41, c, s); time.sleep(.5)
        screen.send(*[(0, ord(ch), up) for ch in what for up in (0, 1)]); time.sleep(.35); screen.press(0x0D)
    else: raise Problem("Say the tab's number", "bad")


TABBED = ("File Explorer", "Notepad", "Terminal", "VS Code", "Cursor")


def app_tab(app, name, n):
    """Tabs, back and refresh in the app that is in front. Apps without tabs say so, instead of starting something in the browser."""
    c, s, a = screen.CTRL, screen.SHIFT, screen.ALT
    keys = {"back": (0x25, a), "forward": (0x27, a), "refresh": (0x74,)}
    if app in TABBED:
        keys.update({"new": (0x54, c), "close": (0x57, c), "next": (0x09, c), "previous": (0x09, c, s)})
        if app == "Terminal": keys.update({"new": (0x54, c, s), "close": (0x57, c, s)})
        if app in ("VS Code", "Cursor"): keys.update({"new": (0x4E, c), "reopen": (0x54, c, s)})
        if n and app == "File Explorer": screen.press(0x30 + n, c); return
    if name not in keys or n: raise Problem(f"{app} has no such tab. For the browser, say Chrome", "bad")
    screen.press(*keys[name])


BRAIN = None                                    # what Arvox knows about this PC (index.Brain), set by the app when the user allowed it
ON_INDEX = lambda on: None                      # the app saves the choice and starts or stops learning


def ai_filters(ai, words):
    """When the plain rules find nothing: the AI turns the sentence into search words (name, type, when, where). It only explains; the search is Arvox's."""
    router, order = ai if ai else (None, [])
    if not router: return ""
    messages = [{"role": "system", "content": 'The user looks for a file on their PC. Reply only with JSON {"name": "words in the file name", "type": "pdf|word|excel|ppt|photo|video|song|zip|", "when": "aaj|kal|is hafte|is mahine|", "where": "downloads|desktop|documents|pictures|videos|"}. Leave unknown parts empty. Never invent a file.'},
                {"role": "user", "content": words[:300]}]
    def read(text):
        m = re.search(r"\{.*\}", text or "", re.S); d = json.loads(m.group(0)) if m else {}
        return " ".join(str(d.get(k, "")) for k in ("name", "type", "when", "where")).strip()
    try: out, _, _ = router.run("chat", order, lambda provider, url, key, model, how, left: read(chat(url, key, model, messages, min(left, 6), provider)), 8)
    except Exception: return ""
    return out if isinstance(out, str) else ""


WATCH = {"w": None}


def locked():
    import vault
    return bool(vault.lock_settings().get("on", True))


def unlock(what):
    """With the memory lock on, Windows Hello or the Arvox PIN must agree before anything is deleted."""
    import vault
    ok, why = vault.allowed(f"Arvox: {what}")
    if not ok: raise Problem(f"Nothing was deleted: {why}"[:120], "bad")


def care_step(what, notes, ai=(None, [])):
    """Health, diagnostics, reading aloud, history, aliases and accessibility."""
    import health, flows
    act, data = what
    say = lambda words: notes is None or notes.append(words)
    if act == "alias":
        phrase, command = data
        try: flows.alias_put(phrase, command)
        except ValueError as e: raise Problem(str(e), "bad")
        say(f"Now \"{phrase[:30]}\" does: {command[:40]}"); return
    if act == "unalias": say("Alias removed" if flows.alias_remove(data) else "There was no such alias"); return
    if act == "aliases":
        a = flows.aliases()
        raise guide.Show(card="\n".join(f"\"{k}\" -> {v}" for k, v in a.items()) or "No aliases yet. Say: jab main office mode bolu to notepad kholo", title="Your aliases")
    if act == "read":
        if not WIN: raise Problem("This works on Windows only", "bad")
        page = guide.read_page(1.5)
        text = ". ".join(" ".join((t.name or "").split()) for t in page.rows if t.kind in ("heading", "text", "link", "document", "row") and not t.off and t.name and not t.secret)
        if len(text) < 20: raise Problem("I find nothing to read here", "bad")
        guide.voice.say(text[:4000]); say("Reading aloud. Say: padhna band karo"); return
    if act == "quiet": guide.voice.stop(); say("Stopped reading"); return
    if act == "speed":
        import instant
        raise guide.Show(card=instant.summary(), title="How fast Arvox is")
    if act == "health": raise guide.Show(card=health.summary(*ai), title="PC and Arvox")
    if act == "net":
        lines = ["Internet: " + ("connected" if health.online() else "not connected")]
        router, order = ai
        if router and order: lines += [f"{p}: {s}" + (f" ({t} s)" if t else "") for p, s, t in health.providers_status(router, order)]
        raise guide.Show(card="\n".join(lines), title="Internet and AI")
    if act == "mic":
        a = health.audio_check()
        last = a.get("last") or {}
        text = (f"Microphone in use: {a['default'] or 'unknown'}\n" + (f"Room noise: {a['noise_db']} dB\n" if a.get("noise_db") is not None else "") + a.get("advice", "")
                + (f"\nHearing speech with: {a['engine']}" if a.get("engine") else "")
                + (f"\nLast recording: {last.get('seconds')} s" + (", silent parts" if last.get("zero", 0) > .5 else "") + (", too loud in parts" if last.get("clipped", 0) > .05 else "")
                   + (f", {last['dropped']} blocks lost" if last.get("dropped") else "") if last else "")
                + ("\n\nMicrophones: " + ", ".join(a["devices"]) if a.get("devices") else ""))
        raise guide.Show(card=text, title="Microphone check")
    if act == "report":
        import update
        text = health.report(None, ai[0], ai[1], update.VERSION)
        path = health.save_report(text)
        raise guide.Show(card=f"Saved on this PC: {path}\n\nNothing private is in it (keys, e-mails, numbers and your name are taken out). Nothing was sent.", title="Diagnostic report")
    if act in ("history", "forget_history", "contrast", "rate", "window", "ask_agent", "agents", "outreach", "circle", "gmail", "gmail_off", "calendar_link"): raise guide.Show(care=(act, data))
    raise Problem("Not a command", "bad")


def flow_step(what, notes):
    """Workflows: make, list, run, history, older version, remove, schedule."""
    import flows
    act, data = what
    say = lambda words: notes is None or notes.append(words)
    if act == "make":
        name, text = data; steps = flows.parse(text)
        try: f = flows.put(name, steps)
        except ValueError as e: raise Problem(str(e), "bad")
        need, made = flows.variables(steps)
        raise guide.Show(card=flows.describe(f) + (f"\n\nIt asks for: {', '.join(need)}" if need else "") + f"\n\nSay '{f['name']} workflow chalao' to run it.", title=f"Workflow saved: {f['name']}")
    if act == "list":
        data_ = flows.load(); mine = [f["name"] for f in data_["flows"].values()]
        sched = [f"{s['flow']}: {flows.when_words(s['when'])}" for s in data_["schedules"]]
        text = ("Yours:\n" + "\n".join(f"- {n}" for n in mine) if mine else "No workflows yet. Say: workflow banao subah ka kaam: chrome kholo, phir gmail kholo")
        text += "\n\nTemplates:\n" + "\n".join(f"- {n} ({', '.join(flows.variables(t['steps'])[0])})" for n, t in flows.TEMPLATES.items())
        if sched: text += "\n\nScheduled:\n" + "\n".join(f"- {x}" for x in sched)
        raise guide.Show(card=text, title="Workflows")
    if act == "run":
        name, values = data; flow = flows.get(name)
        if not flow: raise Problem(f"There is no workflow called {name}", "bad")
        need, _ = flows.variables(flow["steps"]); missing = [x for x in need if x not in values]
        if missing: raise Problem(f"Say it with {missing[0]}, like: {flow['name']} chalao {missing[0]} ...", "bad")
        raise guide.Show(flow=(flow["name"], values, 0))
    if act == "history": raise guide.Show(card=flows.history(data) or "Not run yet", title=f"History: {data}")
    if act == "older":
        if not flows.older(data): raise Problem("There is no older version of it", "bad")
        raise guide.Show(card=flows.describe(flows.get(data)), title=f"Back to the older version: {data}")
    if act == "remove":
        waiting.update(steps=[("flow", ("remove_now", data), 0)], until=time.time() + 60, note=f"Workflow {data} removed")
        raise Problem(f"Remove the workflow {data[:30]}? Say yes", "ask")
    if act == "remove_now":
        if not flows.remove(data): raise Problem(f"There is no workflow called {data}", "bad")
        say(f"Workflow {data} removed"); return
    if act == "schedule":
        name, when = data
        try: flows.schedule(name, when)
        except ValueError as e: raise Problem(str(e), "bad")
        say(f"{name}: {flows.when_words(when)}. It runs while Arvox is open"); return
    if act == "unschedule":
        say(f"{data}: schedule removed" if flows.unschedule(data) else f"{data} had no schedule"); return
    raise Problem("Not a command", "bad")


def learn_step(what, notes):
    """Tasks Arvox learned: watch the user do one, save it under a name, do it again by name, list them, forget them."""
    import learn
    act, words = what
    if act == "watch":
        if not WIN: raise Problem("This works on Windows only", "bad")
        if WATCH["w"]: WATCH["w"].stop()
        import auto
        user = ctypes.windll.user32
        w = learn.Watch(read=lambda: guide.read_page(.5), point=auto.place, down=lambda: bool(user.GetAsyncKeyState(1) & 0x8000), front_program=lambda: screen.program_of(screen.current()))
        WATCH["w"] = w; w.start()
        notes is None or notes.append("Watching. Do the task, then say: bas, iska naam ... rakho"); return
    if act in ("save", "cancel"):
        w = WATCH["w"]; WATCH["w"] = None
        if not w: raise Problem("Say 'dekh aur seekh' first, then do the task", "bad")
        steps = w.stop()
        if act == "cancel": notes is None or notes.append("Stopped watching. Nothing was kept"); return
        if w.skipped and not [x for x in steps if x[0] in ("press", "type")]: raise Problem("Bank, payment and government sites are never learned", "bad")
        if not [x for x in steps if x[0] in ("press", "type")]: raise Problem("I saw no clicks to learn. Say 'dekh aur seekh' and do the task again", "bad")
        name = re.sub(r"\s+", " ", words).strip(" .")[:60]
        if not name: raise Problem("Give it a name: bas, iska naam ... rakho", "bad")
        if not learn.remember(w.place, name, steps, by="you", name=name): raise Problem("This could not be kept", "bad")
        shown = [f"- {'open' if d in ('open', 'site') else d} {n or wd}"[:70] for d, _, n, wd in learn.clean_steps(steps)]
        raise guide.Show(card="\n".join(shown) + f"\n\nSay \u201c{name} chalao\u201d and Arvox does it the same way, checking every step. Typed passwords are never kept.", title=f"Learned: {name}")
    if act == "list":
        rows = learn.listing()
        if not rows: raise Problem("Nothing learned yet. Say 'dekh aur seekh' to show me a task", "bad")
        raise guide.Show(card="\n".join(f"- {n} ({p}, {k} steps, {'shown by you' if by == 'you' else 'learned'}{f', used {u} times' if u else ''})" for n, p, k, by, u in rows), title="Learned tasks")
    if act == "forget":
        if not words:
            waiting.update(steps=[("learn", ("forget_all", ""), 0)], until=time.time() + 60, note="Learned tasks forgotten")
            raise guide.Show(card=f"This forgets all {len(learn.listing())} learned tasks. Arvox will go the normal way again.\n\nSay yes to forget them.", title="Forget learned tasks")
        if not any(words.lower() in (x[0] + " " + x[1]).lower() for x in learn.listing()): raise Problem(f"No learned task like \u201c{words[:30]}\u201d", "bad")
        unlock(f"forget the learned task {words[:30]}")
        n = learn.forget(words)
        notes is None or notes.append(f"Forgot {n} learned task{'s' if n > 1 else ''}. 'Seekhe hue kaam wapas lao' brings it back within 7 days"); return
    if act == "forget_all":
        unlock("forget all learned tasks")
        n = learn.forget(""); notes is None or notes.append(f"Forgot {n} learned tasks. 'Seekhe hue kaam wapas lao' brings them back within 7 days"); return
    if act == "restore":
        n = learn.restore()
        if n < 0: raise Problem("No learned tasks were forgotten in the last 7 days", "bad")
        notes is None or notes.append(f"{n} learned tasks are back"); return
    if act in ("lock_on", "lock_off"):
        import vault
        if act == "lock_off": unlock("turn off the memory lock")
        st = vault.lock_settings(); st["on"] = act == "lock_on"; vault.save_lock(st)
        notes is None or notes.append("Memory lock on: deleting needs Windows Hello or your PIN" if act == "lock_on" else "Memory lock off: deleting needs only a yes"); return
    if act == "run":
        place, name, steps = words
        raise guide.Show(work=(name, name), recipe=(place, name, steps))
    if act in ("resume", "resume_forget"):
        import resume, flows
        data = resume.load(); point = flows.resume_point()
        if act == "resume" and point and (not data or point["at"] >= data.get("at", 0)):            # a workflow stopped more recently than a task
            flow = flows.get(point["flow"])
            if flow: raise guide.Show(flow=(flow["name"], point.get("vars", {}), point.get("index", 0)))
        if act == "resume_forget" and point: flows.keep_resume(point["flow"], None, {})
        if act == "resume_forget":
            resume.clear(); notes is None or notes.append("Forgot the stopped task" if data else "There was no stopped task"); return
        if not data: raise Problem("There is no stopped task to go on with", "bad")
        raise guide.Show(resume=data)
    raise Problem("Not a command", "bad")


def index_step(what, notes, ai=(None, [])):
    """Apps, files and downloads that Arvox knows, the size of its memory, and the two changes to it that need a yes."""
    import index
    act, words = what
    if act == "on": ON_INDEX(True); notes is None or notes.append("Learning your apps and files: read only, on this PC"); return
    if act == "off": ON_INDEX(False); notes is None or notes.append("Stopped learning. What it knows is kept"); return
    if BRAIN is None: raise Problem("Say 'computer scan karo' first, so Arvox can learn your apps and files", "bad")
    m = BRAIN.memory
    if act == "where":
        found = index.find(m, words)
        if not found:
            better = ai_filters(ai, words)                                              # the AI only rewrites the words; every answer is still checked on disk
            if better: found = [(c * .9, "file", n, p) for c, n, p in index.find_context(m, better)[1]] or index.find(m, better)
        if not found: raise Problem(f"{words[:30]} is not on this PC as far as Arvox knows", "bad")
        sure = lambda c: "sure" if c >= 1 else "likely" if c >= .8 else "maybe"
        top = [p for c, k, n, p in found if k == "file" and os.path.isfile(p)][:1]
        if top: files.last.update(path=top[0], paths=top)                               # "use kholo" next means this file
        raise guide.Show(card="\n".join(f"- {n} ({k}, {sure(c)}): {p}" for c, k, n, p in found) + "\n\nEvery place was checked on disk just now.", title=f"Where {words[:30]} is")
    if act == "context":
        understood, found = index.find_context(m, words)
        if understood and not found:
            better = ai_filters(ai, words)
            if better: understood, found = index.find_context(m, better)
        if not understood: raise Problem("Say what kind of file, from when or where", "bad")
        if not found: raise Problem(f"No such files ({understood[:40]})", "bad")
        raise guide.Show(card="\n".join(f"- {n}: {p}" for _, n, p in found) + f"\n\nLooked for: {understood}. Every place was checked on disk just now.", title="Files")
    if act == "assoc":
        ext = "." + re.sub(r"^\.", "", words.lower().split()[0]) if words else ""
        ext = {".photo": ".jpg", ".image": ".jpg", ".video": ".mp4", ".song": ".mp3", ".word": ".docx", ".excel": ".xlsx", ".ppt": ".pptx", ".text": ".txt"}.get(ext, ext)
        row = m.q("SELECT app, progid FROM assoc WHERE ext=?", (ext,))
        if not row: raise Problem(f"Arvox does not know yet what opens {ext} files", "bad")
        raise guide.Show(card=f"{ext} files open with {row[0][0] or row[0][1]}.\n\nThis is read from Windows' own settings.", title="Opens with")
    if act == "appdata":
        rows = [(p, a, pl) for p, a, pl in m.q("SELECT path, app, place FROM appdata WHERE lower(app) LIKE ? OR lower(path) LIKE ?", (f"%{words.lower()}%", f"%{os.sep}%{words.lower()}%")) if os.path.isdir(p)]
        conf = [(p, k) for p, k in m.q("SELECT path, kind FROM appfiles WHERE lower(app) LIKE ? OR lower(path) LIKE ? ORDER BY kind DESC LIMIT 8", (f"%{words.lower()}%", f"%{os.sep}%{words.lower()}%")) if os.path.exists(p)]
        if not rows and not conf: raise Problem(f"No data folder found for {words[:24]}", "bad")
        raise guide.Show(card="\n".join([f"- {p} ({pl})" for p, a, pl in rows[:5]] + [f"- {os.path.basename(p)} ({k}): {p}" for p, k in conf]) + "\n\nArvox knows names and places only, never what is inside.", title=f"Where {words[:24]} keeps its data")
    if act == "volumes":
        rows = m.q("SELECT letters, label, fs, total, free FROM volumes ORDER BY letters = '', letters")
        if not rows: raise Problem("No drives seen yet", "bad")
        gb = lambda b: f"{b / 1073741824:.1f} GB"
        raise guide.Show(card="\n".join(f"- {l or '(no letter)'} {lab or ''} {fs}: {gb(t)} ({gb(f)} free)" + ("  hidden partition, Arvox never opens it" if not l else "") for l, lab, fs, t, f in rows), title="Drives and partitions")
    if act == "tasks":
        rows = m.q("SELECT at, note, result FROM tasks WHERE at > ? ORDER BY at DESC LIMIT 15", (time.time() - (86400 if re.search(r"\b(aaj|today)\b", words) else 7 * 86400),))
        if not rows: raise Problem("No tasks recorded yet", "bad")
        raise guide.Show(card="\n".join(f"- {time.strftime('%d %b %H:%M', time.localtime(a))}: {n} ({r})" for a, n, r in rows), title="What Arvox did")
    if act == "history":
        rows = index.find_history(m, words)
        if not m.q("SELECT 1 FROM history LIMIT 1"): raise Problem("Browser history is off. Say 'history bhi seekho' to allow it", "bad")
        if not rows: raise Problem("Nothing like that in your browser history", "bad")
        raise guide.Show(card="\n".join(f"- {time.strftime('%d %b %H:%M', time.localtime(v))} {t[:50] or u[:50]} ({b}): {u[:80]}" for t, u, b, v in rows), title="From your browser history")
    if act in ("history_on", "history_off"): ON_INDEX("history" if act == "history_on" else "no history"); notes is None or notes.append("History: titles, addresses and times only, last 90 days" if act == "history_on" else "History forgotten"); return
    if act == "sandbox":
        found = index.find(m, words) if words else []
        target = next((p for c, k, n, p in found if k == "file" and os.path.isfile(p)), "")
        if not target: raise Problem(f"Which file? {words[:24]} was not found", "bad")
        waiting.update(steps=[("index", ("sandbox_now", target), 0)], until=time.time() + 60, note="Windows Sandbox opened")
        raise guide.Show(card=f"{os.path.basename(target)} will be shared read only into Windows Sandbox, with the internet off. Open it there; nothing reaches your PC, and everything there is gone when the sandbox closes.\n\nSay yes to open the sandbox.", title="Check in Windows Sandbox")
    if act == "sandbox_now":
        try: index.sandbox(words)
        except (OSError, FileNotFoundError) as e: raise Problem(str(e)[:70], "bad")
        notes is None or notes.append("Windows Sandbox opened, internet off, file read only"); return
    if act in ("bookmarks_on", "bookmarks_off"): ON_INDEX("bookmarks" if act == "bookmarks_on" else "no bookmarks"); notes is None or notes.append("Bookmarks: names and addresses only" if act == "bookmarks_on" else "Bookmarks forgotten"); return
    if act == "apps":
        rows = m.q("SELECT MIN(name), MAX(version) FROM apps WHERE gone IS NULL GROUP BY lower(name) ORDER BY lower(name)")        # every app once, A to Z; long lists are shown in pages
        if not rows: raise guide.Show(card="No apps are known yet. Arvox is still learning your PC.", title="Apps on this PC")
        raise guide.Show(card=f"{len(rows)} apps on this PC, A to Z:\n" + "\n".join(f"- {n}" + (f" {v}" if v else "") for n, v in rows), title="Apps on this PC")
    if act == "downloads":
        rows = m.q("SELECT name, state, verdict, reasons, origin, app FROM downloads ORDER BY COALESCE(done, seen) DESC LIMIT 10")
        if not rows: raise Problem("No downloads seen yet", "bad")
        say = lambda s, v, r, a: ("still arriving" if s == "partial" else f"installed {a}" if s == "installed" else {"clean": "checked, nothing found", "unsigned": "checked: not signed by its maker", "flagged": "careful: " + "; ".join(json.loads(r or "[]"))}.get(v, v))
        raise guide.Show(card="\n".join(f"- {n}: {say(s, v, r, a)}" + (f" (from {o})" if o else "") for n, s, v, r, o, a in rows), title="Latest downloads")
    if act == "size":
        s = BRAIN.summary()
        raise guide.Show(card=f"- Apps: {s['apps']}\n- Files: {s['files']}\n- Folders: {s['folders']}\n- Downloads seen: {s['downloads']}\n- Memory: {s['size_mb']} MB of {s['limit_mb']} MB" + ("\n- Learning now..." if s["state"] == "scanning" else ""), title="What Arvox knows")
    if act == "compress":
        waiting.update(steps=[("index", ("compress_now", ""), 0)], until=time.time() + 120, note="Memory compressed")
        raise guide.Show(card=f"Arvox memory is {m.size_mb():.1f} MB. Compressing would save about {m.savings():.1f} MB. Nothing is deleted: old activity is packed, and everything is checked after.\n\nSay yes to compress.", title="Compress memory")
    if act == "compress_now":
        r = m.compress()
        if not r["ok"]: raise Problem("Compression could not be checked, so nothing was changed for good", "bad")
        notes is None or notes.append(f"Memory {r['before_mb']} MB to {r['after_mb']} MB, all checked"); return
    if act == "forget":
        waiting.update(steps=[("index", ("forget_now", ""), 0)], until=time.time() + 60, note="Memory deleted")
        raise guide.Show(card="This deletes everything Arvox learned about your apps, files and downloads, and its backups. It stays in the trash for 7 days, "
                         "so \u201cmemory wapas lao\u201d can bring it back; after that it is gone for good.\n\nSay yes to delete it." + (" Windows Hello or your PIN is asked first." if locked() else ""), title="Delete Arvox memory")
    if act == "forget_now":
        unlock("delete Arvox memory")
        m.forget(); notes is None or notes.append("Memory deleted. Say 'memory wapas lao' within 7 days to bring it back"); return
    if act == "restore":
        n = m.restore()
        if not n: raise Problem("There is no deleted memory from the last 7 days", "bad")
        notes is None or notes.append("Memory brought back"); return
    if act == "protection":
        p = m.protection(); import vault
        lines = [("- Encrypted by Windows (EFS)" if p.get("efs") else "- Windows encryption (EFS) is not part of this Windows edition"),
                 ("- Only your Windows account can open the memory folder" if p.get("owner_only") else "- The folder's access could not be limited"),
                 "- Learned tasks and the backup are sealed for this Windows account on this PC",
                 ("- Deleting needs Windows Hello or your PIN" if locked() else "- Deleting needs only a yes (the lock is off)"),
                 "- Deleted memory stays 7 days in the trash"]
        raise guide.Show(card="\n".join(lines), title="How your memory is kept safe")
    raise Problem("Not a command", "bad")


def open_tab(name, words=()):
    """Goes to a browser tab that is already open for this name (or one of words), in any browser window. True when it got there."""
    import engine
    want = [w for w in ((name,) + tuple(words)) if w and len(w) > 2]
    if not want or not screen.WIN: return False
    try:
        with look.Eyes() as eyes:
            for x in screen.windows():
                if screen.program_of(x) not in screen.BROWSERS: continue
                parts = lambda text: {engine.clean(p) for p in re.split(r"\s[-\u2013|\u00b7]\s", text)}           # "Song - YouTube" is YouTube; "Word of the day" is not Word
                if any(engine.clean(w) in parts(screen.title(x)) for w in want): return screen.bring(x)          # it is the tab in front of that window
                for t in eyes.things(x):
                    if t.kind == "tab" and t.name and any(engine.clean(w) in parts(t.name) for w in want):
                        if not screen.bring(x): return False
                        import auto
                        auto.perform("press", t, "", lambda: None); time.sleep(.3); return True
    except Exception: return False
    return False


def open_app(target, n=0, fresh=False):
    """Brings an open app to the front, or starts it."""
    name = plain(target)
    if not fresh or n > 1:
        found = screen.windows_of(target)
        if n > len(found) > 0: raise Problem(f"Only {len(found)} {target[:20]} open", "bad")
        if n > 1 and not found: raise Problem(f"{target[:24]} is not open", "bad")
        if found and screen.bring(found[max(0, n - 1)]): return
    if not fresh and open_tab(name): return                                  # it is open in a browser tab: that tab, not a new one
    if name in ("chrome", "google chrome") and program("chrome.exe"): subprocess.Popen([program("chrome.exe")]); return
    if re.fullmatch(r"(?:windows |pc |system )?settings?(?: app)?", name) and WIN: os.startfile("ms-settings:"); return          # Windows Settings itself, never another app's settings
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
