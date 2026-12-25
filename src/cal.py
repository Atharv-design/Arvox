# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The calendar by voice. Understands dates and times said in Hinglish or English, opens a new entry that is already
filled in, in the calendar the user uses, and saves it only after the user has seen it and said yes."""
import datetime as dt
import os
import re
import tempfile
import urllib.parse

from roman import romanize

DAYS = {"monday": 0, "somvar": 0, "somvaar": 0, "mon": 0, "tuesday": 1, "mangalvar": 1, "mangalvaar": 1, "tue": 1, "wednesday": 2, "budhvar": 2, "budhvaar": 2, "wed": 2,
        "thursday": 3, "guruvar": 3, "guruvaar": 3, "brihaspativar": 3, "thu": 3, "friday": 4, "shukravar": 4, "shukravaar": 4, "fri": 4,
        "saturday": 5, "shanivar": 5, "shanivaar": 5, "sat": 5, "sunday": 6, "ravivar": 6, "ravivaar": 6, "itvaar": 6, "itwar": 6, "sun": 6}
MONTHS = {m: i + 1 for i, ms in enumerate(["jan january", "feb february", "mar march", "apr april", "may", "jun june", "jul july", "aug august", "sep sept september", "oct october", "nov november", "dec december"]) for m in ms.split()}
WORDS = {"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "baarah": 12,
         "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
H = r"(\d{1,2}|ek|do|teen|chaa?r|paa?nch|chhe|che|saat|aath|nau|das|gyarah|baa?rah|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"


class Event:
    def __init__(self, title, start, end, place="", notes="", allday=False): self.title, self.start, self.end, self.place, self.notes, self.allday = title, start, end, place, notes, allday

    def text(self):
        """How it is shown to the user before it is saved."""
        day = self.start.strftime("%a %d %b %Y")
        when = day if self.allday else f"{day}, {clock(self.start)} to {clock(self.end)}"
        return "\n".join([self.title, when] + ([f"Place: {self.place}"] if self.place else []))


def clock(t): return t.strftime("%I:%M %p").lstrip("0")


def number(w): return int(w) if w.isdigit() else WORDS.get(w, 0)


def day_of(t, now):
    """The date that was said, or None."""
    today = now.date()
    if re.search(r"\b(aaj|today|abhi)\b", t): return today
    if re.search(r"\b(parso|parson|day after tomorrow)\b", t): return today + dt.timedelta(2)
    if re.search(r"\b(kal|tomorrow|kl)\b", t): return today + dt.timedelta(1)
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(" + "|".join(MONTHS) + r")\b|\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b", t)
    if m:
        d, mon = (int(m.group(1)), MONTHS[m.group(2)]) if m.group(1) else (int(m.group(4)), MONTHS[m.group(3)])
        try:
            out = dt.date(today.year, mon, d)
            return out if out >= today else dt.date(today.year + 1, mon, d)
        except ValueError: return None
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", t)
    if m:
        y = int(m.group(3)) + (2000 if m.group(3) and len(m.group(3)) == 2 else 0) if m.group(3) else today.year
        try: out = dt.date(y, int(m.group(2)), int(m.group(1)))                                   # day first, as in India
        except ValueError: return None
        return out if m.group(3) or out >= today else dt.date(y + 1, out.month, out.day)
    m = re.search(r"\b(agle|agla|next|is|this|aane wale|coming)?\s*(" + "|".join(DAYS) + r")\b", t)
    if m:
        ahead = (DAYS[m.group(2)] - today.weekday()) % 7
        if m.group(1) in ("agle", "agla", "next") and ahead < 7: ahead = ahead + 7 if ahead == 0 or re.search(r"\b(agle hafte|next week)\b", t) else ahead
        if ahead == 0 and not m.group(1) in ("is", "this"): ahead = 7
        return today + dt.timedelta(ahead)
    if re.search(r"\b(agle hafte|next week)\b", t): return today + dt.timedelta(7 - today.weekday())
    return None


def time_of(t):
    """(hour, minute, (end hour, end minute) or None) that was said, in 24 hours, or None."""
    part = "pm" if re.search(r"\b(pm|shaam|sham|evening|raat|night|dopahar|afternoon)\b", t) else "am" if re.search(r"\b(am|subah|morning|savere|savera)\b", t) else ""
    m = re.search(rf"\b{H}(?:[:.](\d{{2}}))?\s*(?:se|to|-|till|tak se)\s*{H}(?:[:.](\d{{2}}))?\s*(?:baje|bje|o clock|am|pm|tak)?", t)
    one = re.search(rf"\b(saade|sade|sawa|sava|paune|pone)\s+{H}\b", t) or re.search(r"\b(dedh|dhai|dhaai)\b(?:\s+baje)?", t)
    if not m and not one: m2 = re.search(rf"\b{H}(?:[:.](\d{{2}}))?\s*(baje|bje|o clock|am|pm)\b", t) or re.search(rf"\bat\s+{H}(?:[:.](\d{{2}}))?\b", t)
    else: m2 = None

    def fix(h, mi):
        if part == "pm" and h < 12: h += 12
        elif part == "am" and h == 12: h = 0
        elif not part and 1 <= h <= 7: h += 12                                                      # "5 baje" means the evening, "9 baje" the morning
        return h % 24, mi
    if one:
        if one.group(1) in ("dedh",): return fix(1, 30) + (None,)
        if one.group(1) in ("dhai", "dhaai"): return fix(2, 30) + (None,)
        h = number(one.group(2)); k = one.group(1)
        if k in ("saade", "sade"): return fix(h, 30) + (None,)
        if k in ("sawa", "sava"): return fix(h, 15) + (None,)
        return fix(h - 1 if h > 1 else 12, 45) + (None,)
    if m:
        a, b = fix(number(m.group(1)), int(m.group(2) or 0)), fix(number(m.group(3)), int(m.group(4) or 0))
        if b <= a and b[0] + 12 < 24: b = (b[0] + 12, b[1])
        return a + (b,)
    if m2:
        if m2.lastindex >= 3 and m2.group(3) in ("am", "pm"):
            h = number(m2.group(1)); h = h + 12 if m2.group(3) == "pm" and h < 12 else 0 if m2.group(3) == "am" and h == 12 else h
            return h % 24, int(m2.group(2) or 0), None
        return fix(number(m2.group(1)), int(m2.group(2) or 0)) + (None,)
    if re.search(r"\b(noon|dopahar 12)\b", t): return 12, 0, None
    return None


LEAVE = (r"\b(calendar|calender|google calendar|outlook)\b|\b(me|mein|main|pe|par|mai|in|on|to|my|mere|mera|meri)\s+(?:calendar|calender)\b|\b(daal\w*|dal do|add\w*|set\w*|laga\w*|bana\w*|create|schedule\w*|book|rakh\w*|save|kar do|kardo|karo|kar|do|please|ek)\b|\b(?:naya|nayi|new)\s+(?:event|entry|reminder)\b"
         r"|\b(aaj|today|kal|kl|tomorrow|parso|parson|day after tomorrow|agle hafte|next week|agle|agla|next|is|this|coming|aane wale)\b|\b(subah|savere|savera|shaam|sham|raat|dopahar|morning|evening|night|afternoon|noon)\b"
         r"|\b(baje|bje|o clock|am|pm|ko|ke liye|for|at|se|to|tak|till|from|ghante|ghanta|hour|hours|minute|minutes|mins|saade|sade|sawa|sava|paune|pone|dedh|dhai|dhaai)\b")


def title_of(t, said=""):
    """What the entry is called: the words that are not about the date, the time or the calendar. Names keep their capitals."""
    t = re.sub(r"\b([a-z]+) ke (?:saath|sath)\s+([a-z]+)", r"\2 with \1", t)
    t = re.sub(r"\b\d{1,2}(?:[:./-]\d{1,2})*(?:st|nd|rd|th)?\b", " ", t)
    t = re.sub(r"\b(" + "|".join(list(DAYS) + list(MONTHS) + list(WORDS)) + r")\b", " ", t)
    words = [w for w in re.sub(LEAVE, " ", t).split() if w not in ("ka", "ki", "ke", "the", "a", "an", "event", "entry", "reminder", "me", "mein", "main", "mai", "pe", "par")]
    cased = {w.lower(): w for w in re.findall(r"[A-Za-z]+", romanize(said)) if w[:1].isupper()}
    out = " ".join(cased.get(w, w) for w in words).strip(" ,.")
    out = re.sub(r"\b(ka|ki|ke)\s*$", "", out).strip()
    return (out[:1].upper() + out[1:])[:80] if out else "Event"


def event(said, now=None):
    """The entry the user asked for, or None when no date or time was said."""
    now = now or dt.datetime.now(); t = " " + re.sub(r"[^a-z0-9:./-]+", " ", romanize(said).lower()) + " "
    day, when = day_of(t, now), time_of(t)
    if not day and not when: return None
    day = day or (now.date() if when and dt.datetime.combine(now.date(), dt.time(when[0], when[1])) > now else now.date() + dt.timedelta(1))
    m = re.search(r"\b(\d+|ek|do|teen|aadha|half)\s*(ghante|ghanta|hour|hours|hr|hrs|minute|minutes|mins|min)\b", t)
    length = dt.timedelta(hours=1)
    if m:
        n = .5 if m.group(1) in ("aadha", "half") else number(m.group(1)) or 1
        length = dt.timedelta(minutes=n) if m.group(2).startswith("min") else dt.timedelta(hours=n)
    place = ""
    pm = re.search(r"\b(?:at|in|location|jagah|venue)\s+([a-z][a-z ]{2,30}?)(?:\s+(?:me|mein|pe|par|ko|par)\b|$)", t)
    if when is None:
        start = dt.datetime.combine(day, dt.time(0, 0)); return Event(title_of(t, said), start, start + dt.timedelta(days=1), place, allday=True)
    start = dt.datetime.combine(day, dt.time(when[0], when[1]))
    end = dt.datetime.combine(day, dt.time(*when[2])) if when[2] else start + length
    return Event(title_of(t, said), start, end, place)


def where_to(site, program, said):
    """Which calendar: "google", "outlook" (the web) or "app" (the calendar app of Windows, through a file)."""
    s = romanize(said).lower()
    if "google" in s or "calendar.google" in site: return "google"
    if "outlook" in s and program not in ("outlook.exe", "olk.exe") or re.search(r"outlook\.(live|office)", site): return "outlook"
    if program in ("outlook.exe", "olk.exe", "hxoutlook.exe") or re.search(r"\b(windows calendar|outlook app)\b", s): return "app"
    return "google"


def stamp(t): return t.strftime("%Y%m%dT%H%M%S")


def new_entry(e, where, office=False):
    """A link or a file that opens the entry already filled in, but not yet saved."""
    if where == "google":
        dates = f"{e.start:%Y%m%d}/{e.end:%Y%m%d}" if e.allday else f"{stamp(e.start)}/{stamp(e.end)}"
        q = {"action": "TEMPLATE", "text": e.title, "dates": dates}
        if e.place: q["location"] = e.place
        if e.notes: q["details"] = e.notes
        return "https://calendar.google.com/calendar/render?" + urllib.parse.urlencode(q)
    if where == "outlook":
        q = {"subject": e.title, "startdt": e.start.isoformat(), "enddt": e.end.isoformat(), "allday": "true" if e.allday else "false"}
        if e.place: q["location"] = e.place
        return f"https://outlook.{'office' if office else 'live'}.com/calendar/0/deeplink/compose?" + urllib.parse.urlencode(q)
    folder = os.path.join(tempfile.gettempdir(), "Arvox"); os.makedirs(folder, exist_ok=True); path = os.path.join(folder, "Arvox entry.ics")
    esc = lambda s: s.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")
    when = [f"DTSTART;VALUE=DATE:{e.start:%Y%m%d}", f"DTEND;VALUE=DATE:{e.end:%Y%m%d}"] if e.allday else [f"DTSTART:{stamp(e.start)}", f"DTEND:{stamp(e.end)}"]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Arvox//EN", "BEGIN:VEVENT", f"UID:{stamp(dt.datetime.now())}-arvox", f"DTSTAMP:{stamp(dt.datetime.now())}", *when, f"SUMMARY:{esc(e.title)}"]
    if e.place: lines.append(f"LOCATION:{esc(e.place)}")
    with open(path, "w", encoding="utf-8", newline="\r\n") as f: f.write("\n".join(lines + ["END:VEVENT", "END:VCALENDAR"]) + "\n")
    return path


def view(day, where, span="day", office=False):
    """A link that shows a date in the calendar."""
    if where == "outlook": return f"https://outlook.{'office' if office else 'live'}.com/calendar/0/view/{'workweek' if span == 'week' else span}/{day.year}/{day.month}/{day.day}"
    return f"https://calendar.google.com/calendar/r/{span}/{day.year}/{day.month}/{day.day}"
