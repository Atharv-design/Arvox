"""Ready-made app skills (0.42.0): Excel, VS Code tests, Gmail drafts, WhatsApp, calendar check and contacts.

A skill is a typed call from a fixed list, never code an AI wrote. The AI only turns the person's words into {"skill": name, "args": {...}};
every argument is checked against the skill's schema (type, length, allowed values) and must come from what the person said. Then
Arvox's own code does the work and reads the result back: a skill is "done" only when the read-back shows it happened.

What leaves the PC or cannot be undone waits for a yes, bound to exactly that action: sending a WhatsApp message ("haan bhej do",
within two minutes, same chat and same text), sorting an Excel sheet (Excel's Undo does not undo changes made this way), and running a
project's tests the first time in that folder (tests run the project's own scripts). A draft in Gmail is safe: Arvox never opens SMTP,
so it cannot send mail at all. Contacts are never guessed: two people with the same name means a numbered question."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time

from ai import Problem

HERE = os.path.dirname(os.path.abspath(__file__))
PENDING = {}                                    # key -> waiting action (a yes, or a choice between two contacts)
KEEP = 120                                      # seconds a yes stays valid


# ---------------------------------------------------------------- the list
class Skill:
    def __init__(self, name, about, args, risk="change", needs=""):
        self.name, self.about, self.args, self.risk, self.needs = name, about, args, risk, needs

    def schema(self):
        return {"skill": self.name, "about": self.about, "args": {k: v.get("about", v["type"]) for k, v in self.args.items()}}


def arg(type_, about="", need=True, most=120, choices=None, lo=None, hi=None):
    return {"type": type_, "about": about, "need": need, "most": most, "choices": choices, "lo": lo, "hi": hi}


AGG = ["sum", "count", "average", "max", "min"]
CHARTS = ["column", "bar", "line", "pie"]
SKILLS = {s.name: s for s in [
    Skill("excel_pivot", "make a pivot table of the open Excel sheet", {
        "rows": arg("str", "column name for the rows"), "values": arg("str", "column name to add up"),
        "columns": arg("str", "column name across the top", need=False), "agg": arg("str", "how to add up", need=False, choices=AGG),
        "sheet": arg("str", "sheet name, only if the person named one", need=False)}, "change", "excel"),
    Skill("excel_sort", "sort the open Excel sheet by a column", {
        "column": arg("str", "column name"), "order": arg("str", "a to z or z to a", need=False, choices=["ascending", "descending"]),
        "sheet": arg("str", need=False)}, "yes", "excel"),
    Skill("excel_filter", "filter the open Excel sheet: show only rows where a column has a value", {
        "column": arg("str", "column name"), "value": arg("str", "the value to keep; empty clears the filter", need=False), "sheet": arg("str", need=False)}, "change", "excel"),
    Skill("excel_chart", "make a chart from two columns of the open Excel sheet", {
        "x": arg("str", "column for the labels"), "y": arg("str", "column with the numbers"),
        "type": arg("str", need=False, choices=CHARTS), "sheet": arg("str", need=False)}, "change", "excel"),
    Skill("vscode_tests", "run the tests of the project open in VS Code", {}, "change", "code"),
    Skill("vscode_command", "run a VS Code command from its command palette", {"command": arg("str", "one of the listed commands", choices=None)}, "change", "code"),
    Skill("mail_draft", "write an email draft into Gmail Drafts (never sends)", {
        "to": arg("str", "the person's name or email, as said"), "about": arg("str", "what the mail should say, in the person's words", most=600),
        "reply": arg("bool", "true when it answers their latest mail", need=False)}, "change", ""),
    Skill("whatsapp_message", "get a WhatsApp message ready; it is sent only after the person says yes", {
        "to": arg("str", "the person's name or number, as said"), "text": arg("str", "the message, in the person's words", most=600)}, "send", ""),
    Skill("calendar_check", "say what is on the person's calendar", {"day": arg("str", "today, tomorrow, or a date like 5 jan", need=False)}, "read", ""),
]}

VSCODE_COMMANDS = {                                         # palette titles, fixed: the AI can only pick one of these
    "format document": "Format Document", "toggle terminal": "View: Toggle Terminal", "new terminal": "Terminal: Create New Terminal",
    "save all": "File: Save All", "toggle word wrap": "View: Toggle Word Wrap", "reload window": "Developer: Reload Window",
    "close all editors": "View: Close All Editors", "toggle sidebar": "View: Toggle Primary Side Bar Visibility",
    "git pull": "Git: Pull", "git status": "Git: Show Git Output", "zen mode": "View: Toggle Zen Mode", "go to file": "Go to File...",
}
SKILLS["vscode_command"].args["command"]["choices"] = list(VSCODE_COMMANDS)


# ---------------------------------------------------------------- which words are for a skill
EXCEL_WORDS = r"\b(pivot|sort|sorting|filter|chart|graph|ascending|descending|a to z|z to a|bada se chhota|chhota se bada)\b"
WANTS = [
    ("excel", lambda t, app: app.lower() in ("excel", "excel.exe", "microsoft excel") and re.search(EXCEL_WORDS, t)),
    ("code", lambda t, app: re.search(r"\b(tests?|test cases?)\b.*\b(chalao|chala do|run|karo|chalaao)\b|\brun (?:the |all )?tests?\b", t) or
                            (re.search(r"\b(vs ?code|vscode)\b", t) and re.search(r"\b(format|terminal|save all|word wrap|zen|git)\b", t))),
    ("mail", lambda t, app: re.search(r"\b(mail|email|e mail)\b", t) and re.search(r"\b(draft|likho|likh do|likh ke|reply|jawab|bhejne ke liye ready|ready karo)\b", t)
                            and not re.search(r"\b(job|naukri|hiring|recruiter|outreach|cold)\b", t)),
    ("whatsapp", lambda t, app: re.search(r"\b(whatsapp|whats app|watsapp)\b", t) and re.search(r"\b(message|msg|bolo|bol do|likho|bhejo|bhej do|batao|bata do|send)\b", t)),
    ("calendar", lambda t, app: re.search(r"\b(calendar|calender|schedule|meetings?)\b", t) and re.search(r"\b(kya hai|kya kya|check|dikhao|batao|what|whats|show|hai kya)\b", t)
                                and not re.search(r"\b(daalo|dal do|add|banao|bana do|create|set|book|schedule karo)\b", t)),
]


def wanted(t, app=""):
    """Which kind of skill these words are for, or ""."""
    t = " ".join((t or "").lower().split())
    for kind, test in WANTS:
        try:
            if test(t, app or ""): return kind
        except Exception: pass
    return ""


# ---------------------------------------------------------------- words -> a checked call
def check_args(skill, args, said):
    """The arguments, cleaned, or ValueError. Strings must be short and (for names and columns) come from the person's words."""
    if not isinstance(args, dict): raise ValueError("args")
    out = {}
    for k, v in args.items():
        if k not in skill.args: raise ValueError(f"unknown argument {k}")
    low = " ".join(re.sub(r"[^a-z0-9@.+ ]+", " ", said.lower()).split())
    for k, spec in skill.args.items():
        v = args.get(k)
        if v in (None, ""):
            if spec["need"]: raise ValueError(f"missing {k}")
            continue
        if spec["type"] == "bool": out[k] = bool(v) if not isinstance(v, str) else v.lower() in ("true", "yes", "1"); continue
        v = " ".join(str(v).split())[:spec["most"]]
        if spec["choices"]:
            v = v.lower()
            if v not in spec["choices"]: raise ValueError(f"{k} must be one of {spec['choices']}")
        elif k in ("rows", "columns", "values", "column", "x", "y", "to", "sheet", "value"):
            words = [w for w in re.sub(r"[^a-z0-9@.+ ]+", " ", v.lower()).split() if len(w) > 1]
            if not words or not all(w in low for w in words): raise ValueError(f"{k} must be said by the person")          # never a name the AI made up
        out[k] = v
    return out


def plan(raw, ai, kind, app="", title=""):
    """One question to the AI: which skill of this kind, with which arguments. Checked here, never trusted."""
    import guide
    names = [s for s in SKILLS.values() if (s.needs or kind) == kind or s.name.startswith({"mail": "mail", "whatsapp": "whatsapp", "calendar": "calendar"}.get(kind, "~"))]
    if kind == "excel": names = [s for s in SKILLS.values() if s.needs == "excel"]
    elif kind == "code": names = [s for s in SKILLS.values() if s.needs == "code"]
    system = ("Turn the person's words into one call of these skills. Reply with JSON only: {\"skill\": name, \"args\": {...}}. "
              "Use only words the person said for names, columns, people and messages; never add facts. Leave out an argument they did not give. "
              "If nothing fits, reply {\"skill\": \"\"}.\nSkills: " + json.dumps([s.schema() for s in names]) +
              (f"\nVS Code commands: {', '.join(VSCODE_COMMANDS)}" if kind == "code" else ""))

    def check(row):
        name = str(row.get("skill") or "")
        if not name: raise Problem("I did not understand which work that is", "bad")
        if name not in [s.name for s in names]: raise ValueError(name)
        return name, check_args(SKILLS[name], row.get("args") or {}, raw)
    return guide.ask_ai(ai, system, f"Words: {raw[:600]}\nApp in front: {app} {title[:80]}", check)


def handle(raw, ai, stopped=lambda: False, app="", title="", kind=None):
    """Runs a skill for these words. Returns the words to show; raises Problem (or guide.Show for a card, a question or a yes)."""
    kind = kind or wanted(raw, app)
    if not kind: raise Problem("That is not a skill I have", "bad")
    name, args = plan(raw, ai, kind, app, title)
    if stopped(): raise Problem("Stopped", "bad")
    return RUN[name](args, {"ai": ai, "raw": raw, "stopped": stopped, "app": app, "title": title})


SEND_WORDS = r"(?:(?:hey|arvox|haan|han|ha|yes|ok|okay|ji) )*(?:bhej do|bhejo|bhej de|bhej dijiye|send|send karo|send kar do|send it)(?: (?:do|karo|please|bhai|now|abhi))*"


def ask_yes(key, card, title, note, run, phrase=None):
    """Waits for the person's yes for exactly this action (two minutes). The yes runs run(). With phrase, only words that match it
    count (a message goes out only on "haan bhej do", never on a stray "haan")."""
    import commands, guide
    PENDING.clear(); PENDING[key] = {"run": run, "at": time.time()}
    commands.waiting.clear()
    if phrase: commands.waiting.update(choices=[(phrase, [("skill_yes", key, 0)], note)], until=time.time() + KEEP, note=note)
    else: commands.waiting.update(steps=[("skill_yes", key, 0)], until=time.time() + KEEP, note=note)
    raise guide.Show(card=card, title=title)


def confirm(key):
    """The yes came: runs the waiting action, if it is still the one asked about and not too old."""
    job = PENDING.pop(key, None)
    if not job or time.time() - job["at"] > KEEP: raise Problem("That question has expired. Say it again", "bad")
    return job["run"]()


def ask_pick(options, title, run):
    """Two or more matches: a numbered question. Saying a number runs run(chosen)."""
    import commands, guide
    nums = [("1|ek|one|pehla|pehli|first", 1), ("2|do|two|doosra|doosri|dusra|dusri|second", 2), ("3|teen|three|teesra|teesri|third", 3)]
    key = "pick-" + str(time.time())
    PENDING.clear(); PENDING[key] = {"run": run, "at": time.time(), "options": options}
    choices = [(rf"(?:(?:number|no|wala|wali|option) )?(?:{rx})(?: (?:wala|wali|number|option|vala|vali))?", [("skill_pick", (key, n - 1), 0)], "Chosen") for rx, n in nums[:len(options)]]
    commands.waiting.clear(); commands.waiting.update(choices=choices, until=time.time() + KEEP, note="Chosen")
    raise guide.Show(card="\n".join(f"{i}. {o}" for i, o in enumerate(options, 1)) + "\n\nSay the number.", title=title)


def picked(key, n):
    job = PENDING.pop(key, None)
    if not job or time.time() - job["at"] > KEEP or not 0 <= n < len(job["options"]): raise Problem("That question has expired. Say it again", "bad")
    return job["run"](n)


# ---------------------------------------------------------------- Excel, through fixed PowerShell scripts
def powershell(script, args, timeout=60):
    """Runs one of Arvox's own scripts with its arguments in a JSON file (never pasted into the script). Returns its JSON answer."""
    if os.name != "nt": raise Problem("Excel skills work on Windows only", "bad")
    path = os.path.join(HERE, "ps", script)
    if not os.path.isfile(path): raise Problem("A part of Arvox is missing. Please reinstall", "bad")
    folder = tempfile.mkdtemp(prefix="arvox-skill-"); inp, out = os.path.join(folder, "in.json"), os.path.join(folder, "out.json")
    try:
        with open(inp, "w", encoding="utf-8") as f: json.dump(args, f)
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", path, "-In", inp, "-Out", out],
                       timeout=timeout, capture_output=True, creationflags=0x08000000)          # no console window
        with open(out, encoding="utf-8-sig") as f: got = json.load(f)
    except subprocess.TimeoutExpired: raise Problem("Excel took too long to answer", "bad")
    except (OSError, ValueError): raise Problem("Excel did not answer. Is the workbook open?", "bad")
    finally:
        for p in (inp, out):
            try: os.remove(p)
            except OSError: pass
        try: os.rmdir(folder)
        except OSError: pass
    if not got.get("ok"): raise Problem(str(got.get("error") or "Excel said no")[:120], "bad")
    return got


def excel(action, args):
    """One Excel action on the workbook in front: the window's title is passed too, so a different workbook is never changed."""
    import screen
    front = screen.front() if screen.WIN else 0
    return powershell("excel.ps1", {"action": action, "window": screen.title(front) if front else "", "hwnd": int(front or 0), **args})


def run_excel_pivot(a, ctx):
    got = excel("pivot", {"rows": a["rows"], "values": a["values"], "columns": a.get("columns", ""), "agg": a.get("agg") or "sum", "sheet": a.get("sheet", "")})
    if a["rows"].lower() not in [x.lower() for x in got.get("row_fields", [])] or not got.get("data_fields"):
        raise Problem("The pivot table was made, but its fields could not be checked. Please look at it", "unsure")
    return f"Pivot table on sheet {got.get('sheet')}: {', '.join(got['row_fields'])} by {', '.join(got['data_fields'])} (checked)"


def run_excel_sort(a, ctx):
    order = a.get("order") or "ascending"
    key = "sort-" + hashlib.sha1(json.dumps(a, sort_keys=True).encode()).hexdigest()[:10]

    def go():
        got = excel("sort", {"column": a["column"], "order": order, "sheet": a.get("sheet", "")})
        if not got.get("sorted"): raise Problem("Sorted, but the first rows are not in order. Please look at it", "unsure")
        return f"Sorted by {got.get('column')}, {order} (checked the first {len(got.get('first', []))} rows)"
    ask_yes(key, f"Sort the sheet by \u201c{a['column']}\u201d, {order}?\n\nExcel's Undo cannot undo this. Say yes to sort.", "Sort in Excel", "Sorted", go)


def run_excel_filter(a, ctx):
    got = excel("filter", {"column": a["column"], "value": a.get("value", ""), "sheet": a.get("sheet", "")})
    if a.get("value") and not got.get("on"): raise Problem("The filter could not be checked. Please look at it", "unsure")
    return f"Showing only {a['column']} = {a['value']} (checked)" if a.get("value") else f"Filter on {a['column']} cleared"


def run_excel_chart(a, ctx):
    got = excel("chart", {"x": a["x"], "y": a["y"], "type": a.get("type") or "column", "sheet": a.get("sheet", "")})
    want = {"column": 51, "bar": 57, "line": 4, "pie": 5}[a.get("type") or "column"]
    if got.get("charts_after", 0) <= got.get("charts_before", 0) or got.get("series", 0) < 1 or got.get("chart_type") not in (want, None):
        raise Problem("The chart could not be checked. Please look at it", "unsure")
    return f"{(a.get('type') or 'column').title()} chart of {a['y']} by {a['x']} (checked)"


# ---------------------------------------------------------------- VS Code
TRUSTED = lambda: os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox", "tests-allowed.json")


def vscode_folder():
    """The folder open in the VS Code window used last, from VS Code's own storage. "" when it cannot be told."""
    path = os.path.join(os.environ.get("APPDATA", ""), "Code", "User", "globalStorage", "storage.json")
    try:
        with open(path, encoding="utf-8") as f: d = json.load(f)
        ws = (d.get("windowsState") or {}).get("lastActiveWindow") or {}
        uri = ws.get("folder") or ws.get("folderUri") or ""
        if uri.startswith("file:///"):
            import urllib.parse
            p = urllib.parse.unquote(uri[8:]).replace("/", os.sep)
            return p if os.path.isdir(p) else ""
    except (OSError, ValueError, AttributeError): pass
    return ""


def test_command(folder):
    """The project's own test command, from its files. ("", why) when there is none."""
    j = lambda *p: os.path.join(folder, *p)
    try:
        with open(j("package.json"), encoding="utf-8") as f: pkg = json.load(f)
        test = (pkg.get("scripts") or {}).get("test", "")
        if test and "no test specified" not in test: return ["npm.cmd" if os.name == "nt" else "npm", "test", "--silent"], f"npm test ({test[:60]})"
    except (OSError, ValueError): pass
    if any(os.path.exists(j(x)) for x in ("pytest.ini", "conftest.py", "tox.ini")) or os.path.isdir(j("tests")) and any(n.startswith("test") and n.endswith(".py") for n in os.listdir(j("tests"))):
        return ["python", "-m", "pytest", "-q"], "pytest"
    if os.path.exists(j("go.mod")): return ["go", "test", "./..."], "go test"
    if os.path.exists(j("Cargo.toml")): return ["cargo", "test"], "cargo test"
    return [], "no test setup found (package.json test script, pytest, go.mod or Cargo.toml)"


def trust_key(folder, cmd):
    """The folder (its real path) and the exact command: a changed test script asks again."""
    return os.path.normcase(os.path.realpath(folder)) + "|" + hashlib.sha1(" ".join(cmd).encode()).hexdigest()[:12]


def allowed_folders():
    try:
        with open(TRUSTED(), encoding="utf-8") as f: return set(json.load(f))
    except (OSError, ValueError): return set()


def allow_folder(key):
    got = allowed_folders() | {key}
    try:
        os.makedirs(os.path.dirname(TRUSTED()), exist_ok=True)
        with open(TRUSTED(), "w", encoding="utf-8") as f: json.dump(sorted(got), f)
    except OSError: pass


def run_tests(folder, cmd, how, stopped=lambda: False):
    """Runs the tests, shows the result card. The exit code is the proof."""
    import guide
    try:
        p = subprocess.run(cmd, cwd=folder, capture_output=True, text=True, timeout=900, creationflags=0x08000000 if os.name == "nt" else 0)
    except FileNotFoundError: raise Problem(f"{cmd[0]} is not installed on this PC", "bad")
    except subprocess.TimeoutExpired: raise Problem("The tests ran for 15 minutes and were stopped", "bad")
    tail = "\n".join((p.stdout + "\n" + p.stderr).strip().splitlines()[-14:])
    word = "All tests passed" if p.returncode == 0 else f"Tests failed (exit code {p.returncode})"
    raise guide.Show(card=f"{word}\n{os.path.basename(folder)} \u00b7 {how}\n\n{tail}", title="Tests")


def run_vscode_tests(a, ctx):
    folder = vscode_folder()
    if not folder: raise Problem("I could not tell which folder VS Code has open. Open the project in VS Code first", "bad")
    folder = os.path.realpath(folder)
    import screen
    if screen.WIN and os.path.basename(folder).lower() not in screen.title(screen.front()).lower():          # VS Code's note may be old: the project must be the one in front
        raise Problem(f"Bring the VS Code window of {os.path.basename(folder)} to the front first", "bad")
    cmd, how = test_command(folder)
    if not cmd: raise Problem(f"No tests here: {how}", "bad")
    key = trust_key(folder, cmd)
    if key in allowed_folders(): return run_tests(folder, cmd, how, ctx["stopped"])

    def go():
        allow_folder(key); return run_tests(folder, cmd, how)
    ask_yes("tests-" + hashlib.sha1(folder.encode()).hexdigest()[:10], f"Run the tests of {os.path.basename(folder)}?\n\n{folder}\nCommand: {' '.join(cmd)}\n\n"
            "Tests run the project's own scripts, so I ask once for each folder, and again if its test command changes. Say yes to run.", "Run tests", "Tests started", go)


def run_vscode_command(a, ctx):
    import keys, screen
    title = VSCODE_COMMANDS[a["command"]]
    if screen.WIN and screen.program_of(screen.front()).lower() != "code.exe": raise Problem("Bring VS Code to the front first", "bad")
    keys.press("ctrl+shift+p"); time.sleep(.35)
    screen.send(*[(0, ord(c), up) for c in title for up in (0, 1)]); time.sleep(.45)
    if screen.WIN and not palette_has(title):                                     # never Enter on something else
        screen.press(0x1B); raise Problem(f"VS Code did not offer \u201c{title}\u201d", "bad")
    screen.press(0x0D)
    return f"Ran {title} in VS Code"


def palette_has(title):
    """The first entry of VS Code's command palette is this command (read through Windows UI Automation)."""
    import look, screen
    try:
        with look.Eyes() as eyes:
            items = [t for t in eyes.things(screen.front(), True) if t.kind in ("option", "item", "list item") and t.name]
        want = title.lower()
        return bool(items) and want in items[0].name.lower()
    except Exception: return False


# ---------------------------------------------------------------- contacts
def misheard(who, kind, again, as_heard=None):
    """A name that is not in the book but sounds like one in it (hotwords.py, setting "smart_names"): asked, never guessed and never
    replaced. One close name: "Did you mean Riya Sharma?" (yes runs again(name)). Two or more: which one. Nothing close: returns.
    With as_heard, the name as said is offered too (the last choice), so an order that worked before (a WhatsApp chat that is not in
    the book) still can."""
    try:
        import hotwords
        if not hotwords.ON: return
        hotwords.forget(); known = hotwords.people(wait=True, kind=kind)
        if kind == "phone":
            import whatsapp
            if whatsapp.front_is_whatsapp(): known += hotwords.clean(hotwords.screen_names(), hotwords.MOST_SCREEN)     # chats on the screen
        q = hotwords.resolve(who, known)
    except Exception: return
    if not q: return
    names = q["names"][:2 if as_heard else 3]                                         # a pick has at most three numbers
    if as_heard:
        ask_pick(names + [f"{who} (as I heard it)"], f"Which one did you mean by \u201c{who}\u201d?",
                 lambda n: again(names[n]) if n < len(names) else as_heard())
    if q["status"] == "confirm":
        ask_yes("name-" + hashlib.sha1(f"{kind}\x00{who}\x00{names[0]}".encode("utf-8")).hexdigest()[:10],
                f"Did you mean {names[0]}?\n\nI heard \u201c{who}\u201d. Say yes to use {names[0]}. Nothing goes out before you check it.",
                "Which person?", "OK", lambda: again(names[0]))
    ask_pick(names, f"Which one did you mean by \u201c{who}\u201d?", lambda n: again(names[n]))


def run_mail_draft(a, ctx):
    import contacts, mail
    if not mail.connected(): raise Problem("Connect Gmail first: say \u201cgmail jodo\u201d", "bad")
    who = a["to"]

    def write(c):
        to = c["email"]
        reply = mail.newest_from(to) if a.get("reply") or re.search(r"\b(reply|jawab)\b", ctx["raw"].lower()) else None
        subject, body = mail.compose(ctx["ai"], c.get("name") or who, a["about"], reply)
        proof = mail.save_draft(to, subject, body, reply)
        contacts.learn(c.get("name") or who, email=to)
        return f"Draft saved in Gmail Drafts for {to}" + (f" (a reply to \u201c{reply['subject'][:50]}\u201d)" if reply else "") + ". Not sent. " + proof
    m = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", who)
    if m:                                                                                    # "Riya ka mail riya@x.com": the address said once is learned
        name = " ".join(re.sub(r"\b(ka|ki|ke|mail|email|id|address|pe|par|ko)\b", " ", who.replace(m.group(), " "), flags=re.I).split())
        return write({"email": m.group().lower(), "name": name})
    found = contacts.find(who, "email")
    if not found and not a.get("named"): misheard(who, "email", lambda name: run_mail_draft({**a, "to": name, "named": True}, ctx))
    if not found: raise Problem(f"I do not know {who}'s email yet. Say it once with the address, like: {who} ka mail abc@gmail.com", "bad")
    if len(found) == 1: return write(found[0])
    ask_pick([f"{c.get('name') or who} \u00b7 {c['email']}" for c in found[:3]], f"Which {who}?", lambda n: write(found[n]))


def run_whatsapp(a, ctx):
    import contacts, whatsapp
    who = a["to"]
    if re.fullmatch(r"\+?\d[\d -]{7,}", who): return whatsapp.prepare({"name": "", "phone": re.sub(r"\D", "", who)}, a["text"], ask_yes)
    found = contacts.find(who, "phone")
    if not found and not a.get("named"): misheard(who, "phone", lambda name: run_whatsapp({**a, "to": name, "named": True}, ctx),     # a chosen name is not asked about again
                           lambda: whatsapp.prepare({"name": who, "phone": ""}, a["text"], ask_yes))
    if len(found) > 1: ask_pick([f"{c.get('name') or who} \u00b7 {c['phone']}" for c in found[:3]], f"Which {who}?", lambda n: whatsapp.prepare(found[n], a["text"], ask_yes))
    return whatsapp.prepare(found[0] if found else {"name": who, "phone": ""}, a["text"], ask_yes)


def run_calendar(a, ctx):
    import calics
    return calics.say_day(a.get("day") or "today")


RUN = {"excel_pivot": run_excel_pivot, "excel_sort": run_excel_sort, "excel_filter": run_excel_filter, "excel_chart": run_excel_chart,
       "vscode_tests": run_vscode_tests, "vscode_command": run_vscode_command, "mail_draft": run_mail_draft, "whatsapp_message": run_whatsapp,
       "calendar_check": run_calendar}
