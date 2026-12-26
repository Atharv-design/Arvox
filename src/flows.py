"""Workflows: tasks of several steps, saved under a name and run again, by voice or on a schedule.

A workflow is a list of steps. A step is one of:
- {"say": "chrome kholo"}                         a command, said the way the user says it ({name} is a variable)
- {"if": {"see": "words"} | {"app": "Chrome"} | {"var": "x", "is": "y"}, "then": [...], "else": [...]}
- {"repeat": 3, "do": [...]}                       never with steps that send, post, delete, buy or pay
- {"wait": 5}                                      seconds
- {"set": "price", "what": "the price"}            a fact from the page in front, kept in a variable for later steps
Saved sealed (DPAPI) in flows.sealed with up to five older versions of each, the last 20 runs, the schedules, and where a stopped run
can go on: from the step after the last one that was confirmed. Running is done by FlowRun, with the app's own ways to do a step."""
import json
import os
import re
import threading
import time

import vault

MOST_STEPS, MOST_REPEAT, KEEP_VERSIONS, KEEP_RUNS = 30, 20, 5, 20
PUBLIC = re.compile(r"\b(send|bhej\w*|post|publish|share|tweet|delete|hata\w*|mita\w*|remove|buy|kharid\w*|pay|payment|order|book|follow|like|subscribe|reply|forward|submit|apply)\b")
lock = threading.Lock()
DAYS = {"monday": 0, "somvar": 0, "tuesday": 1, "mangalvar": 1, "wednesday": 2, "budhvar": 2, "thursday": 3, "guruvar": 3, "friday": 4, "shukravar": 4,
        "saturday": 5, "shanivar": 5, "sunday": 6, "ravivar": 6, "itvar": 6}
TEMPLATES = {
    "research": {"name": "research", "steps": [{"say": "chrome kholo"}, {"say": "google pe {topic} search karo"}, {"say": "pehla link kholo"}, {"say": "is page ka summary batao"}], "template": True},
    "page note": {"name": "page note", "steps": [{"say": "{what} copy karke notepad me likho"}], "template": True},
    "youtube": {"name": "youtube", "steps": [{"say": "youtube kholo"}, {"say": "search for {video}"}, {"say": "pehla result kholo"}], "template": True},
}


def path(): return os.path.join(vault.HOME, "flows.sealed")


def load():
    try:
        if os.path.exists(path()):
            data = json.loads(vault.read_sealed(path()).decode("utf-8"))
            if isinstance(data, dict): return {"flows": data.get("flows", {}), "schedules": data.get("schedules", []), "resume": data.get("resume"), "aliases": data.get("aliases", {}), "trash": data.get("trash", {})}
    except Exception: pass
    return {"flows": {}, "schedules": [], "resume": None}


def save(data):
    os.makedirs(vault.HOME, exist_ok=True)
    vault.write_sealed(path(), json.dumps(data).encode("utf-8"))


def key(name): return " ".join(re.sub(r"[^a-z0-9 ]+", " ", name.lower()).split())[:60]


# ---------------------------------------------------------------- understanding a workflow that is said
THEN = r"\s*(?:,|;|\bphir\b|\bfir\b|\buske baad\b|\bthen\b|\band then\b|\baur phir\b)\s*"


def step_of(part):
    """One spoken part as a step, or None when it is empty."""
    p = " ".join(part.strip(" .").split())
    if not p: return None
    m = re.fullmatch(r"(?:agar|if)\s+(?:screen pe |page pe |you see |i see )?(?P<c>.+?)\s+(?:dikhe|dikhta hai|dikhai de|is there|appears|is shown|hai|khula hai|is open)\s+(?:to|toh|then)\s+(?P<a>.+?)(?:\s+(?:warna|nahi to|varna|else|otherwise)\s+(?P<b>.+))?", p)
    if m:
        c = m.group("c").strip(); opened = re.search(r"\b(khula hai|is open)\b", p[:m.end("c") + 14])
        cond = {"app": c} if opened else {"see": c}
        return {"if": cond, "then": [{"say": m.group("a").strip()}], "else": [{"say": m.group("b").strip()}] if m.group("b") else []}
    m = re.fullmatch(r"repeat (?P<c>.+?) (?P<k>\d+) times|(?P<n>\d+|ek|do|teen|chaar|paanch|das|two|three|four|five|ten) (?:baar|times?) (?P<a>.+)|(?P<b>.+?) (?P<m>\d+|do|teen|chaar|paanch|das|two|three|four|five|ten) (?:baar|times)(?: karo| kar do)?", p)
    if m:
        words = {"ek": 1, "do": 2, "teen": 3, "chaar": 4, "paanch": 5, "das": 10, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10}
        n = m.group("n") or m.group("m") or m.group("k"); n = int(n) if n.isdigit() else words.get(n, 1)
        return {"repeat": min(n, MOST_REPEAT), "do": [{"say": (m.group("a") or m.group("b") or m.group("c")).strip()}]}
    m = re.fullmatch(r"(?P<n>\d+) (?:second|seconds|sec|minute|minutes|min)(?: tak)? (?:ruko|wait karo|wait)|wait (?:for )?(?P<k>\d+) (?:second|seconds|minute|minutes)", p)
    if m:
        n = int(m.group("n") or m.group("k")); return {"wait": min(n * (60 if "min" in p else 1), 600)}
    m = re.fullmatch(r"(?:is page se |page se |yahan se )?(?P<w>.+?) (?:ko )?(?:variable )?(?P<v>[a-z][a-z0-9_]{0,20}) (?:me|mein|main) (?:rakho|rakh lo|save karo|yaad rakho)|(?:save|remember|keep) (?P<x>.+?) as (?:variable )?(?P<y>[a-z][a-z0-9_]{0,20})", p)
    if m: return {"set": (m.group("v") or m.group("y")), "what": (m.group("w") or m.group("x")).strip()}
    p = re.sub(r"\bvariable ([a-z][a-z0-9_]{0,20})\b", r"{\1}", p)                       # "notepad me variable price likho"
    return {"say": p}


def parse(text):
    """The steps of a spoken or typed workflow: "chrome kholo, phir gmail kholo, agar inbox dikhe to compose kholo"."""
    out = []
    for part in re.split(THEN, text):
        s = step_of(part)
        if s: out.append(s)
    return out[:MOST_STEPS]


def check(steps):
    """Why these steps cannot be saved, or "". Repeating a public action is never allowed."""
    def walk(items, repeated):
        for s in items:
            if "repeat" in s:
                r = walk(s["do"], True)
                if r: return r
            elif "if" in s:
                r = walk(s["then"], repeated) or walk(s.get("else", []), repeated)
                if r: return r
            elif "say" in s and repeated and PUBLIC.search(s["say"].lower()): return f"\"{s['say']}\" reaches other people or cannot be undone, so it is never repeated"
            elif "say" in s and re.search(r"\b(pay|payment|upi|card)\b", s["say"].lower()): return "Arvox never pays"
        return ""
    if not steps: return "No steps"
    return walk(steps, False)


def variables(steps):
    """The {names} the steps use, and the ones they set themselves."""
    found, made = [], []
    def walk(items):
        for s in items:
            if "say" in s: found.extend(x for x in re.findall(r"\{([a-z][a-z0-9_]*)\}", s["say"]) if x not in found)
            if "set" in s and s["set"] not in made: made.append(s["set"])
            if "if" in s:
                if "var" in s["if"]: found.append(s["if"]["var"])
                walk(s["then"]); walk(s.get("else", []))
            if "repeat" in s: walk(s["do"])
    walk(steps)
    return [x for x in found if x not in made], made


def describe(flow):
    """The steps as short plain lines."""
    lines = []
    def walk(items, pad=""):
        for s in items:
            if "say" in s: lines.append(pad + s["say"])
            elif "wait" in s: lines.append(pad + f"wait {s['wait']} s")
            elif "set" in s: lines.append(pad + f"{s['what']} -> {{{s['set']}}}")
            elif "repeat" in s: lines.append(pad + f"{s['repeat']} times:"); walk(s["do"], pad + "   ")
            elif "if" in s:
                c = s["if"]; cond = f"you see \"{c['see']}\"" if "see" in c else f"{c['app']} is open" if "app" in c else f"{{{c['var']}}} is {c.get('is')}"
                lines.append(pad + f"if {cond}:"); walk(s["then"], pad + "   ")
                if s.get("else"): lines.append(pad + "else:"); walk(s["else"], pad + "   ")
    walk(flow["steps"])
    return "\n".join(f"{i}. {l}" if not l.startswith(" ") else l for i, l in enumerate(lines, 1))


# ---------------------------------------------------------------- keeping workflows
def put(name, steps):
    """Saves a workflow. A workflow with this name already there becomes an older version."""
    why = check(steps)
    if why: raise ValueError(why)
    k = key(name)
    if not k: raise ValueError("Say a name for it")
    with lock:
        data = load(); old = data["flows"].get(k)
        versions = (old.get("versions", []) + [{"steps": old["steps"], "at": old.get("changed", old.get("made", time.time()))}])[-KEEP_VERSIONS:] if old else []
        data["flows"][k] = {"name": name.strip()[:60], "steps": steps, "made": old.get("made", time.time()) if old else time.time(), "changed": time.time(),
                            "versions": versions, "runs": old.get("runs", []) if old else []}
        save(data)
    return data["flows"][k]


def get(name):
    k = key(name); data = load()
    return data["flows"].get(k) or (dict(TEMPLATES[k]) if k in TEMPLATES else None)


def names():
    data = load(); return [f["name"] for f in data["flows"].values()]


def remove(name):
    """Takes a workflow away; it can come back with "wapas lao" for as long as Arvox keeps its trash."""
    k = key(name)
    with lock:
        data = load(); f = data["flows"].pop(k, None)
        if not f: return False
        data.setdefault("trash", {})[k] = f
        data["schedules"] = [s for s in data["schedules"] if s["flow"] != k]
        save(data)
    return True


def older(name):
    """Brings back the version before the last change. False when there is none."""
    k = key(name)
    with lock:
        data = load(); f = data["flows"].get(k)
        if not f or not f.get("versions"): return False
        last = f["versions"].pop()
        f["versions"] = f["versions"][-KEEP_VERSIONS:]
        f["steps"], f["changed"] = last["steps"], time.time()
        save(data)
    return True


def note_run(name, result, done, total, safe):
    k = key(name)
    with lock:
        data = load(); f = data["flows"].get(k)
        if not f: return
        f["runs"] = (f.get("runs", []) + [{"at": time.time(), "result": result, "done": done, "of": total, "safe": safe}])[-KEEP_RUNS:]
        save(data)


def history(name):
    f = get(name)
    if not f: return ""
    lines = [f"{time.strftime('%d %b %H:%M', time.localtime(r['at']))}  {r['result']}  ({r['done']} of {r['of']} steps)" for r in f.get("runs", [])[-10:]]
    v = len(f.get("versions", []))
    return ("\n".join(lines) if lines else "Not run yet") + (f"\n\n{v} older version(s) kept" if v else "")


# ---------------------------------------------------------------- aliases: the person's own words for a command
def alias_put(phrase, command):
    k = key(phrase)
    if not k or not command.strip(): raise ValueError("Say both: your words, and what they should do")
    if PUBLIC.search(command.lower()) and re.search(r"\b(pay|payment|upi)\b", command.lower()): raise ValueError("Arvox never pays")
    with lock:
        data = load(); data.setdefault("aliases", {})[k] = command.strip()[:300]; save(data)


def alias_for(text):
    """The command an alias stands for, or None."""
    data = load(); return (data.get("aliases") or {}).get(key(text))


def aliases():
    return load().get("aliases") or {}


def alias_remove(phrase):
    k = key(phrase)
    with lock:
        data = load(); got = (data.get("aliases") or {}).pop(k, None); save(data)
    return got is not None


# ---------------------------------------------------------------- schedules
def when_of(text, now=None):
    """When a workflow should run, from words: "roz 9 baje", "har friday shaam 6 baje", "har ghante", "kal 7 baje". None when unclear."""
    now = now or time.time(); t = text.lower()
    m = re.search(r"(\d{1,2})(?:[:.](\d{2}))?\s*(?:baje|bje|o'?clock|am|pm|\b)", t)
    h, mi = (int(m.group(1)), int(m.group(2) or 0)) if m else (None, 0)
    if h is not None and (re.search(r"\b(shaam|sham|evening|raat|night|pm|dopahar|afternoon)\b", t) and h < 12): h += 12
    if h is not None and not 0 <= h < 24: return None
    if re.search(r"\b(har ghante|every hour|hourly|har ek ghante)\b", t): return {"kind": "every", "minutes": 60}
    m2 = re.search(r"\b(?:har|every) (\d+) (?:ghante|hours?)\b", t)
    if m2: return {"kind": "every", "minutes": 60 * max(1, int(m2.group(1)))}
    day = next((d for w, d in DAYS.items() if re.search(rf"\b{w}\b", t)), None)
    if day is not None and h is not None: return {"kind": "weekly", "day": day, "h": h, "m": mi}
    if re.search(r"\b(roz|rozana|har din|daily|every day|everyday|har roz|har subah|every morning)\b", t) and h is not None: return {"kind": "daily", "h": h, "m": mi}
    if h is not None:
        base = time.localtime(now); target = time.mktime((base.tm_year, base.tm_mon, base.tm_mday + (1 if re.search(r"\b(kal|tomorrow)\b", t) else 0), h, mi, 0, 0, 0, -1))
        if target <= now: target += 86400
        return {"kind": "once", "at": target}
    return None


def next_time(when, after):
    """The next moment this schedule is due, after the given time."""
    if when["kind"] == "once": return when["at"] if when["at"] > after else None
    if when["kind"] == "every": return after + when["minutes"] * 60
    b = time.localtime(after)
    for add in range(0, 8):
        t = time.mktime((b.tm_year, b.tm_mon, b.tm_mday + add, when["h"], when["m"], 0, 0, 0, -1))
        if t > after and (when["kind"] == "daily" or time.localtime(t).tm_wday == when["day"]): return t
    return None


def schedule(name, when, values=None, now=None):
    k = key(name); now = now or time.time()
    if not get(name): raise ValueError(f"There is no workflow called {name}")
    with lock:
        data = load()
        data["schedules"] = [s for s in data["schedules"] if s["flow"] != k] + [{"flow": k, "when": when, "next": next_time(when, now), "vars": values or {}}]
        save(data)


def unschedule(name):
    k = key(name)
    with lock:
        data = load(); before = len(data["schedules"]); data["schedules"] = [s for s in data["schedules"] if s["flow"] != k]; save(data)
    return before != len(data["schedules"])


def due(now=None, late=2 * 3600):
    """Schedules that are due now, and moves each to its next time. A run missed by more than two hours (the PC was off) is skipped."""
    now = now or time.time(); out = []
    with lock:
        data = load(); changed = False
        for s in data["schedules"]:
            if s.get("next") and s["next"] <= now:
                if now - s["next"] <= late: out.append(s)
                s["next"] = next_time(s["when"], now); changed = True
        data["schedules"] = [s for s in data["schedules"] if s.get("next")]
        if changed: save(data)
    return out


def when_words(when):
    if when["kind"] == "every": return f"every {when['minutes'] // 60} hour(s)" if when["minutes"] % 60 == 0 else f"every {when['minutes']} min"
    if when["kind"] == "once": return time.strftime("once, %d %b %H:%M", time.localtime(when["at"]))
    at = f"{when['h']:02d}:{when['m']:02d}"
    return f"every day at {at}" if when["kind"] == "daily" else f"every {('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')[when['day']]} at {at}"


# ---------------------------------------------------------------- running
def keep_resume(name, index, values):
    with lock:
        data = load(); data["resume"] = {"flow": key(name), "index": index, "vars": values, "at": time.time()} if index is not None else None; save(data)


def resume_point():
    data = load(); r = data.get("resume")
    return r if r and time.time() - r.get("at", 0) < 86400 else None


class Stop(Exception):
    pass


class FlowRun:
    """Runs a workflow step by step. ways is a dict of the app's own abilities:
    do(text) -> "done" | "unsure" | "failed: why" ; see(words) -> bool ; app() -> name of the app in front ; fact(what) -> text ;
    stopped() -> bool ; tell(words) for progress. Each confirmed step is a checkpoint: a stopped run goes on after it."""
    def __init__(self, flow, values, ways, start=0):
        self.flow, self.vars, self.ways, self.start = flow, dict(values or {}), ways, start
        self.count, self.done, self.safe, self.log = 0, 0, start, []

    def fill(self, text):
        missing = [x for x in re.findall(r"\{([a-z][a-z0-9_]*)\}", text) if x not in self.vars]
        if missing: raise Stop(f"Say the value of {missing[0]} first")
        return re.sub(r"\{([a-z][a-z0-9_]*)\}", lambda m: str(self.vars[m.group(1)]), text)

    def holds(self, cond):
        if "see" in cond: return bool(self.ways["see"](self.fill(cond["see"])))
        if "app" in cond: return cond["app"].lower() in (self.ways["app"]() or "").lower()
        if "var" in cond: return str(self.vars.get(cond["var"], "")).lower() == str(cond.get("is", "")).lower()
        return False

    def steps(self, items):
        for s in items:
            if self.ways["stopped"](): raise Stop("Stopped")
            if "repeat" in s:
                for _ in range(min(int(s["repeat"]), MOST_REPEAT)): self.steps(s["do"])
                continue
            if "if" in s:
                yes = self.holds(s["if"]); self.log.append(f"checked: {'yes' if yes else 'no'}")
                self.steps(s["then"] if yes else s.get("else", [])); continue
            self.count += 1
            if self.count <= self.start: continue                                 # done before the stop
            if "wait" in s:
                end = time.time() + s["wait"]
                while time.time() < end:
                    if self.ways["stopped"](): raise Stop("Stopped")
                    time.sleep(.2)
                self.done += 1; self.safe = self.count; continue
            if "set" in s:
                got = self.ways["fact"](self.fill(s["what"]))
                if not got: raise Stop(f"Could not find {s['what']} on the screen")
                self.vars[s["set"]] = got; self.log.append(f"{s['set']} = {got[:40]}"); self.done += 1; self.safe = self.count; continue
            text = self.fill(s["say"]); self.ways["tell"](f"Step {self.count}: {text[:40]}")
            result = self.ways["do"](text); self.log.append(f"{text[:50]}: {result}")
            if result == "done": self.done += 1; self.safe = self.count; keep_resume(self.flow["name"], self.safe, self.vars)
            elif result == "unsure": raise Stop(f"Step {self.count} was done, but I could not confirm it: {text[:40]}. Please check")
            else: raise Stop(f"Step {self.count} did not work: {text[:40]}. {result.replace('failed: ', '')}")

    def run(self):
        """Returns (kind, words): "done", or "stopped" with the reason. The run is noted in the workflow's history."""
        name = self.flow["name"]
        try:
            self.steps(self.flow["steps"])
            keep_resume(name, None, {}); note_run(name, "done", self.done, self.count, self.count)
            return "done", f"{name}: all {self.count} steps done"
        except Stop as s:
            keep_resume(name, self.safe, self.vars); note_run(name, "stopped", self.done, max(self.count, self.safe), self.safe)
            return "stopped", f"{s} Say 'jahan ruka tha wahan se karo' to go on from step {self.safe + 1}."
