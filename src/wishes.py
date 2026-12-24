# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Recognises what is said about the screen: a question, "where is it", "how do I", or a mark to draw. No AI is needed for this."""
import re

from roman import romanize

DRAW = r"(?P<shape>circle|gola|ghera|box|arrow|teer|highlight|mark|underline)"
MARK = [rf"(?P<what>.+?) (?:pe|par|pr|ko|ke upar|ke aas paas|ke around) (?:ek )?{DRAW}(?: (?:bana\w*|draw|laga\w*|karo|kar do|kardo|kar|do))*",
        rf"(?:draw |put |make )?(?:a |an )?{DRAW}(?: around| on| to| at| over)(?: the)? (?P<what>.+?)"]
NOTE = [r"(?P<what>.+?) (?:pe|par|pr|ke paas|ke bagal me|ke upar) (?:ek )?note (?:likho|likh do|lagao|laga do|karo|daalo)(?: ki)? (?P<text>.+)",
        r"(?:add|put|write|stick) (?:a )?note (?:on|at|near|next to|to)(?: the)? (?P<what>.+?) (?:saying|that says|with) (?P<text>.+)"]
NOTE_TEXT = r"(?i)\bnote\b[\s,]*(?:likho|likh do|lagao|laga do|karo|daalo)(?:\s+ki\b)?[\s,:]*|\b(?:saying|that says)\b[\s,:]*"
CLEAR = (r"(?:(?:sab|saare|saari|sabhi|all|ye|the) )*(?:marks?|circles?|notes?|nishan|arrows?|highlights?|gola|ghera|drawings?)(?: ko)? (?:hata\w*|clear|remove|mita\w*|saaf)(?: (?:kar|karo|kar do|do))*"
         r"|(?:clear|remove|hatao)(?: (?:the|all|sab))* (?:marks?|circles?|notes?|arrows?|highlights?|drawings?)|screen saaf karo")
WHERE = [r"(?:mujhe |zara )?(?P<what>.+?) (?:kahan|kahaan|kaha|kidhar)(?: (?:pe|par|pr))?(?: (?:hai|he|h|hoga|hogi|milega|milegi|milta hai))?(?: (?:dikha\w*|bata\w*|do))*",
         r"(?:mujhe )?(?:dikha\w*|bata\w*) (?:ki )?(?P<what>.+?) (?:kahan|kaha|kidhar) (?:hai|he|h)", r"(?:where is|wheres|where are|where can i find)(?: the| my)? (?P<what>.+)",
         r"(?:show|tell) me where(?: the)? (?P<what>.+?) (?:is|are)", r"(?:point (?:to|at)|show me)(?: the)? (?P<what>.+? (?:button|option|icon|menu|setting|settings))"]
HOW = (r"(?:.+ )?kaise (?!ho\b|hai\b|hain\b|he\b|h\b|tha\b|the\b)\w+.*|(?:how (?:do|can|to|should)|help me|teach me|guide me|mujhe sikha\w*|step by step)\b.*"
       r"|.+ (?:sikha\w*|step by step.*|guide kar\w*)")
SEEN = (r"\b(screen|(?:is|iss|ye|yeh|this|the) (?:page|document|pdf|mail|email|error|message|button|icon|chart|table|website|app|window|file|article|slide|question|code|option|line|paragraph)|isme|isme[in]|yahan|yaha|ye kya|yeh kya"
        r"|what is this|whats this|isko samjha\w*|ise samjha\w*|explain this|read this|ye padh\w*|ise padh\w*|isko padh\w*|summari[sz]e|summary|saransh)\b")
ASKS = (r"\b(kya|what|whats|kaun|konsa|kaunsa|which|kab|when|kitna|kitne|kitni|how many|how much|kaisa|samjha\w*|explain|summar\w*|saransh|padh\w*|read|bata\w*|tell|matlab|meaning|translate|likha|check|dekh\w*|kis|who|kyu\w*"
        r"|kyon|why)\b")
MINE = r"\b(order|delivery|parcel|package|shipment|schedule|meetings?|class|lecture|events?|calendar|time ?table|appointment)\b"
SURELY = r"\bscreen (?:pe|par|me|mein|ko|ka)\b|\bon (?:my|the) screen\b|\bguide me\b|\bstep by step (?:sikha|bata|guide)|\bmujhe sikhao\b"
FILE = r"\b(files?|folders?|pdfs?|documents?|resume|cv|photos?|images?|pictures?|screenshots?|downloads?|notes|assignments?|ppts?)\b"
SHAPES = {"gola": "circle", "ghera": "circle", "circle": "circle", "arrow": "arrow", "teer": "arrow"}
teaching = {"on": False}                # a lesson is running, so "next" and "stop" belong to it


def about_screen(t, raw, site="", writing=False):
    """The steps for a wish about the screen, or None. t is raw in plain small letters. In a text box these words are usually
    a message to somebody, so there only very clear ones count."""
    if teaching["on"]:
        if re.fullmatch(r"(next|next step|aage|aage badho|aage chalo|agla|agla step|ho gaya|hogaya|kar diya|kardiya|done|ok next|phir|ab kya|now what)( (karo|bata\w*|kya))?", t): return [("step", "next", 0)]
        if re.fullmatch(r"(stop|band karo|bas|bas karo|rehne do|cancel|ruk jao|exit|khatam)( (guide|karo|it))?", t): return [("clear", "", 0)]
    if re.fullmatch(CLEAR, t): return [("clear", "", 0)]
    if writing and not re.search(SURELY, t): return None
    for p in NOTE:
        m = re.fullmatch(p, t)
        if m: return [("mark", ("note", m.group("what"), re.split(NOTE_TEXT, romanize(raw), maxsplit=1)[-1].strip() or m.group("text")), 0)]
    for p in MARK:
        m = re.fullmatch(p, t)
        if m and len(m.group("what").split()) < 7 and not re.search(r"\b(khol\w*|open|email|mail)\b", m.group("what")): return [("mark", (SHAPES.get(m.group("shape"), "box"), m.group("what"), ""), 0)]
    labelled = re.search(r"\b(button|option|icon|menu|settings?)\b", t)
    if not re.search(r"\b(tu|tum|aap|main|hum|ho|bhai log)\b", t) and (labelled or not re.search(FILE, t)):
        for p in WHERE:
            m = re.fullmatch(p, t)
            if m and len(m.group("what").split()) < 8:
                what = " ".join(re.sub(r"\b(ka|ki|ke|wala|wali|button|option|icon|the|ye|yahan|isme|is app me|pe|par)\b", " ", m.group("what")).split())
                return [("show", what or m.group("what"), 0)]
    if re.search(SEEN, t) and re.search(ASKS, t) and not re.fullmatch(HOW, t): return [("ask", raw, 0)]
    if site not in ("YouTube", "Google"):
        if re.search(MINE, t) and re.search(ASKS, t) and re.search(r"\b(mera|meri|mere|my|aaj|kal|today|tomorrow|next|agla|agli|is|ye|the)\b", t): return [("ask", raw, 0)]
        if re.fullmatch(HOW, t): return [("guide", raw, 0)]
    elif re.search(r"\b(guide me|sikha\w*|step by step|yahan|isme|is (?:page|app|site|website))\b", t) and re.fullmatch(HOW, t): return [("guide", raw, 0)]
    return None
