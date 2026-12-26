# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Finds the order that was meant when speech to text wrote it down wrong. "Rom open kar" and "Cromopan gar" both sound like "Chrome open kar".
Everything is compared by sound with the orders Arvox knows, on this PC, and a sentence that is not close to one stays as it is."""
import functools
import re
import unicodedata

SAID = {"Chrome": ["krom"], "Google Chrome": ["gugal krom"], "Notepad": ["notpaid", "notpad"], "YouTube": ["yutub", "yutyub"], "WhatsApp": ["vatsap", "vatsaip"], "Spotify": ["spotifai"], "Settings": ["setings", "seting"], "Calculator": ["kailkuletar"],
        "File Explorer": ["fail eksplorar"], "Telegram": ["teligram"], "Instagram": ["instagram"], "Gmail": ["jimel"], "GitHub": ["githab"], "LinkedIn": ["linkdin"], "Facebook": ["fesbuk"], "ChatGPT": ["chait jipiti"], "VS Code": ["vi es kod"],
        "Word": ["vard"], "Excel": ["eksel"], "PowerPoint": ["pavarpoint"], "Paint": ["pent"], "Discord": ["diskord"], "Camera": ["kaimra"], "Calendar": ["kailendar"], "Task Manager": ["task mainejar"]}
SITES = {"YouTube": "youtube.com", "Instagram": "instagram.com", "Gmail": "mail.google.com", "GitHub": "github.com", "LinkedIn": "linkedin.com", "Facebook": "facebook.com", "ChatGPT": "chatgpt.com"}
VERBS = [("app", ["open kar", "open karo", "ko open kar", "ko open karo", "open kar do", "kholo", "khol do", "ko kholo", "chalu karo"]), ("close", ["band karo", "band kar do", "ko band karo", "band kar", "klos karo", "klos kar"]),
         ("min", ["minimaij karo", "ko minimaij karo", "chota karo"]), ("max", ["maiksimaij karo", "bada karo"])]
FIXED = {("tab", "new"): ["naya taib kholo", "nyu taib", "nyu taib open karo", "nyu taib kholo", "ek naya taib kholo"], ("tab", "close"): ["taib band karo", "ye taib band karo", "klos taib"], ("tab", "next"): ["agla taib", "nekst taib"], ("tab", "previous"): ["pichla taib", "previas taib"],
         ("tab", "back"): ["piche jao", "bek jao"], ("tab", "refresh"): ["rifresh karo", "pej rifresh karo"], ("scroll", "down"): ["skrol daun", "skrol daun karo", "niche skrol karo", "niche jao"], ("scroll", "up"): ["skrol ap", "skrol ap karo", "upar skrol karo", "upar jao"],
         ("media", "pause"): ["vidiyo poj karo", "vidiyo poj kar do", "poj karo", "vidiyo roko", "gana band karo", "yutub ka vidiyo poj karo"], ("media", "next"): ["agla gana", "nekst vidiyo"], ("media", "mute"): ["myut karo", "myut kar do"],
         ("media", "louder"): ["valyum badhao", "avaj badhao", "valyum jyada karo", "valyum ap"], ("media", "quieter"): ["valyum kam karo", "valyum kam kar do", "avaj kam karo", "valyum daun"], ("tap", "skip"): ["aid skip karo", "skip aid", "aid hatao"],
         ("close", ""): ["ye vindo band karo", "vindo band karo"], ("min", "all"): ["sab minimaij karo"], ("max", ""): ["bada karo", "ise bada karo"], ("min", ""): ["chota karo", "ise chota karo"]}
NEAR = [set("pbf"), set("td"), set("kgx"), set("rl"), set("mn"), set("szjc"), set("vbu"), set("lnr"), set("hk")]
VOWELS = set("aeiou")


@functools.lru_cache(4096)
def key(text):
    """The text as simple sounds without spaces."""
    t = re.sub(r"[^a-z]", " ", "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c)))
    for a, b in (("chrome", "krom"), ("ck", "k"), ("sch", "sk"), ("ch", "c"), ("sh", "s"), ("ph", "f"), ("kh", "k"), ("gh", "g"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("jh", "j"), ("wh", "v"), ("w", "v"), ("q", "k"), ("x", "ks"), ("z", "j"),
                 ("ee", "i"), ("oo", "u"), ("ou", "u"), ("au", "o"), ("ai", "e"), ("ei", "e"), ("ay", "e"), ("aa", "a"), ("y", "i")): t = t.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", t.replace(" ", ""))


def swap(a, b):
    if a == b: return 0
    if a in VOWELS and b in VOWELS: return .3
    if any(a in g and b in g for g in NEAR): return .4
    return 1


@functools.lru_cache(1)
def costs():
    """swap() for every pair of letters, worked out once: the same numbers, read from a table."""
    letters = "abcdefghijklmnopqrstuvwxyz"
    return {x: {y: swap(x, y) for y in letters} for x in letters}


def distance(a, b, most):
    """How far the heard sounds a are from the order b. A lost first sound and vowels cost little."""
    table = costs(); row = [0.0]
    add = [(.35 if c in VOWELS or j == 0 else .8) for j, c in enumerate(b)]
    for j in range(len(b)): row.append(row[-1] + add[j])
    for x in a:
        lose = .4 if x in VOWELS else .8; near = table.get(x)
        new = [row[0] + lose]
        for j, y in enumerate(b):
            s = near.get(y, 1) if near else swap(x, y)
            new.append(min(row[j] + s, row[j + 1] + lose, new[j] + add[j]))
        row = new
        if min(row) > most: return 9.0
    return row[-1]


@functools.lru_cache(1)
def orders():
    out = [(key(s), (*step, 0)) for step, all_ in FIXED.items() for s in all_]
    out += [(key(v), None) for _, verbs in VERBS for v in verbs if v not in ("bada karo", "chota karo")]          # "band karo" alone names no app, so it must not become one
    for name, sounds in SAID.items():
        for sound in sounds:
            for do, verbs in VERBS:
                for v in verbs: out.append((key(sound + " " + v), ("site", SITES[name], 0) if do == "app" and name in SITES else (do, name, 0)))
    return out


def meant(text, strict=False):
    """The order this sounds like, as a step, or None. With strict, only when there is hardly any doubt."""
    heard = key(text); size = len(heard)
    if not 5 <= size <= 30 or re.search(r"\d", text) or len(text.split()) > 7: return None
    best = {}
    for sounds, step in orders():
        if abs(len(sounds) - size) > 6: continue
        d = distance(heard, sounds, .3 * len(sounds)) / max(len(sounds), size)
        if d < best.get(step, 9): best[step] = d
    if not best: return None
    rows = sorted(best.items(), key=lambda r: r[1]); first = rows[0][1]; second = rows[1][1] if len(rows) > 1 else 1
    if not rows[0][0]: return None
    careful = strict or rows[0][0][0] == "close"                                              # writing is not broken off, and no wrong window is closed, on a guess
    return rows[0][0] if first <= (.17 if careful else .2) and second - first >= (.05 if careful else .02) else None
