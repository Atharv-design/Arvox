"""What is on the calendar (0.42.0), read from the person's own calendar's private iCal address (Google Calendar: Settings, your
calendar, "Secret address in iCal format"). The address is a key to the calendar, so it is kept in the Windows Credential Manager,
never in a file, never in logs and never sent to an AI. Read-only: nothing on the calendar can be changed this way."""
import datetime as dt
import re
import urllib.request

import keyring

from ai import Problem

APP, KEY = "Arvox", "calendar-ics"


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None                    # the calendar's own host only: a redirect is refused


NOREDIRECT = urllib.request.build_opener(_Stay)


def connected():
    try: return bool(keyring.get_password(APP, KEY))
    except Exception: return False


def save_address(url):
    url = url.strip()
    if not re.match(r"https://(calendar\.google\.com/calendar/ical/|outlook\.(live|office365)\.com/owa/calendar/)\S+\.ics$", url): raise Problem("That is not a private iCal address (it ends in .ics)", "bad")
    keyring.set_password(APP, KEY, url)


def unfold(text): return re.sub(r"\r?\n[ \t]", "", text)


def when(value, params):
    """A DTSTART/DTEND value as a local datetime (or a date for all-day events)."""
    if "VALUE=DATE" in params or re.fullmatch(r"\d{8}", value): return dt.datetime.strptime(value[:8], "%Y%m%d").date()
    t = dt.datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"): return t.replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)
    return t                                                       # local or a named zone: taken as the PC's own time


def events(text):
    out = []
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfold(text), re.S):
        f = {}
        for line in block.strip().splitlines():
            m = re.match(r"([A-Z-]+)((?:;[^:]*)?):(.*)", line)
            if m: f.setdefault(m.group(1), (m.group(2), m.group(3)))
        if "DTSTART" not in f: continue
        try: start = when(f["DTSTART"][1], f["DTSTART"][0])
        except ValueError: continue
        title = f.get("SUMMARY", ("", "(no title)"))[1].replace("\\,", ",").replace("\\n", " ")
        rule = f.get("RRULE", ("", ""))[1]
        out.append({"start": start, "title": title[:80], "rule": rule})
    return out


def on_day(evs, day):
    """The events on this date, repeating daily and weekly ones included, in time order."""
    hits = []
    for e in evs:
        s = e["start"]; d0 = s if isinstance(s, dt.date) and not isinstance(s, dt.datetime) else s.date()
        ok = d0 == day
        if not ok and e["rule"] and d0 <= day:
            r = dict(x.split("=", 1) for x in e["rule"].split(";") if "=" in x)
            until = r.get("UNTIL", "")[:8]
            if until and day > dt.datetime.strptime(until, "%Y%m%d").date(): continue
            n = int(r.get("INTERVAL", "1") or 1)
            if r.get("FREQ") == "DAILY": ok = (day - d0).days % n == 0
            elif r.get("FREQ") == "WEEKLY":
                days = r.get("BYDAY", "").split(",") if r.get("BYDAY") else [["MO", "TU", "WE", "TH", "FR", "SA", "SU"][d0.weekday()]]
                ok = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"][day.weekday()] in [x[-2:] for x in days] and ((day - d0).days // 7) % n == 0
        if ok: hits.append((s.time() if isinstance(s, dt.datetime) else None, e["title"]))
    return sorted(hits, key=lambda h: (h[0] is not None, h[0] or dt.time()))


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def day_of(words, today=None):
    today = today or dt.date.today(); w = (words or "today").lower()
    if re.search(r"\b(parso|day after tomorrow)\b", w): return today + dt.timedelta(2)
    if re.search(r"\b(kal|tomorrow)\b", w): return today + dt.timedelta(1)
    m = re.search(r"\b(\d{1,2})\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", w)
    if m:
        d = dt.date(today.year, MONTHS[m.group(2)], int(m.group(1)))
        return d if d >= today else d.replace(year=today.year + 1)
    return today


def say_day(words, fetch=None, today=None):
    if not connected() and fetch is None: raise Problem("Connect your calendar first: say \u201ccalendar jodo\u201d", "bad")
    day = day_of(words, today)
    try:
        text = fetch() if fetch else NOREDIRECT.open(keyring.get_password(APP, KEY), timeout=20).read(8_000_000).decode("utf-8", "replace")
    except OSError: raise Problem("Could not read the calendar. Check the internet", "net")
    hits = on_day(events(text), day)
    label = "Today" if day == dt.date.today() else day.strftime("%a %d %b")
    if not hits: return f"{label}: nothing on the calendar"
    import guide
    raise guide.Show(card="\n".join(f"{t.strftime('%I:%M %p').lstrip('0') if t else 'All day'}  {title}" for t, title in hits), title=f"Calendar \u00b7 {label}")
