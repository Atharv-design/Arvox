"""Long tasks (Phase 5): the task spine, checkpoint-and-continue, no blind retry, no false "done".

A long job keeps a three-line spine instead of an ever longer list of steps:
  1. Goal: the user's order, word for word.
  2. Done (checked): short facts built by Python from step results that were seen to work (the screen changed after them),
     never from what the AI says; plus "Tried, did not work: ..." so the AI does not go round in circles.
  3. Now: where the job is (app, page title or web address, the control used last).
Every 8 steps the old steps are folded into it, and the AI then reads the spine plus the last few raw steps. No AI call is
made for this: it is plain Python, the same every time.

A single job that runs past PROMOTE steps without finishing becomes a milestone plan (planner.Run): the facts already done are
its first milestones, marked done, and the job goes on from the screen it is on. It is never started again, so a filled form or a
cart stays as it is. The spine is kept with the task (tasks.py SQLite, and resume.sealed), so after a crash the job goes on with it.

Loops stop and ask: the same action on the same screen three times, or four steps after which the screen did not change.
A long job is reported done only when the AI says done and the last action was seen to change the screen; otherwise it says
"I think it's done, please check".

Setting: long_tasks (default on). Off = the old behaviour exactly: this module is then never used."""
import hashlib
import json
import re

on = True                    # Settings: long_tasks
EVERY = 8                    # steps between two foldings of the old steps into the spine
RAW = 6                      # raw steps the AI still reads after the spine
PROMOTE = 16                 # steps after which a single job becomes a milestone plan (checkpoint-and-continue)
SAME_ACT = 3                 # the same action on the same screen this often: a loop
UNCHANGED = 4                # this many steps in a row with no change on the screen: a loop
FACTS, TRIED = 8, 4          # how many done facts and failed tries the spine shows (older ones are counted)

ACTION = re.compile(r"^(pressed|typed|searched|opened|switched|scrolled|right clicked|double clicked|moved the mouse|dragged|chose the file|downloaded|noted)\b")
CHANGED = "[the words stayed, but the screen changed]"
NEUTRAL = re.compile(r"^(noted|waited)\b")              # steps that are not expected to change the screen


def bare(note):
    """A step without the notes in brackets that were added to it."""
    return re.sub(r"\s*\[[^\]]*\]", "", note or "").strip()


def screen_key(seen):
    """A short fingerprint of what was on the screen (title and text)."""
    if not seen: return ""
    try: title, text = seen
    except (TypeError, ValueError): title, text = str(seen), ""
    return hashlib.sha1(f"{title}\n{text}".encode("utf-8", "replace")).hexdigest()[:16]


def fact_of(note):
    """A short fact for a step that worked, or "" when it is not a milestone (a scroll, a key, a hover).
    Typed values are never kept, only the name of the box."""
    n = bare(note)
    m = re.match(r'^opened the app (.+)$', n)
    if m: return f"opened {m.group(1)[:40]}"
    m = re.match(r"^opened (.+)$", n)
    if m: return f"opened {m.group(1)[:50]}"
    m = re.match(r'^searched "(.*)" in ', n)
    if m: return f"searched '{m.group(1)[:40]}'"
    m = re.match(r'^typed ".*" into (.+)$', n, re.S)
    if m: return "filled " + m.group(1)[:30]
    m = re.match(r"^switched (.+) (on|off)$", n)
    if m: return f"switched {m.group(1)[:30]} {m.group(2)}"
    m = re.match(r'^chose the file for "(.+)"$', n)
    if m: return f"chose the file {m.group(1)[:40]}"
    m = re.match(r"^downloaded with (.+)$", n)
    if m: return f"downloaded ({m.group(1)[:30]})"
    m = re.match(r"^noted: (.+)$", n)
    if m: return f"noted {m.group(1)[:40]}"
    m = re.match(r"^pressed the shortcut (.+)$", n)
    if m: return f"used {m.group(1)[:30]}"
    m = re.match(r"^(pressed|double clicked) (.+)$", n)
    if m and not n.startswith("pressed the "): return f"pressed {m.group(2)[:40]}"
    m = re.match(r"^dragged (.+)$", n)
    if m: return f"dragged {m.group(1)[:40]}"
    return ""


class Spine:
    def __init__(self, goal):
        self.goal = " ".join((goal or "").split())[:400]
        self.done, self.tried = [], []            # facts (checked) and tries that did not work
        self.earlier = 0                          # done facts folded away
        self.anchor = ""
        self.text = ""                            # the three lines, rebuilt every EVERY steps
        self.covered = 0                          # steps folded into the spine (raw steps before this are not shown)
        self.folded_at = 0                        # len(steps) at the last folding
        self.folds = 0
        self.base = 0                             # steps of earlier runs of this task (before a crash or stop)
        self.pending = None                       # (index of the step, screen before it) of the last action, judged at the next look
        self.last_ok = None                       # was the last judged action seen to change the screen?
        self.seen_len, self.seen_obj = 0, None
        self.acts = {}                            # (screen, step) -> times, for loops
        self.unchanged = 0
        self.promoted, self.milestones = False, []
        self.loops = 0

    # ---------------------------------------------------------------- facts
    def add_fact(self, fact, page=""):
        if not fact: return
        if fact.startswith("filled ") and self.done and self.done[-1][0].startswith("filled ") and self.done[-1][1] == page:
            names = self.done[-1][0][7:].split("+")
            new = fact[7:]
            if new not in names: names.append(new)
            self.done[-1] = ("filled " + "+".join(names)[:80], page); return
        if self.done and self.done[-1][0] == fact: return
        self.done.append((fact, page))
        if len(self.done) > 40: self.earlier += len(self.done) - 40; self.done = self.done[-40:]

    def add_tried(self, note):
        t = bare(note)[:60]
        if not t: return
        if t in self.tried: self.tried.remove(t)
        self.tried.append(t); self.tried = self.tried[-12:]

    # ---------------------------------------------------------------- the three lines
    def lines(self):
        facts = [f for f, _ in self.done]
        main = [i for i, f in enumerate(facts) if not f.startswith("pressed ")][-(FACTS - 3):]          # what was typed, searched, opened, chosen
        late = [i for i, f in enumerate(facts) if f.startswith("pressed ")][-(FACTS - len(main)):]       # and the latest presses
        shown = [facts[i] for i in sorted(set(main) | set(late))]
        more = self.earlier + len(facts) - len(shown)
        done = "; ".join(shown) or "nothing checked yet"
        if more: done = f"(+{more} earlier) " + done
        tried = self.tried[-TRIED:]
        if tried: done += ". Tried, did not work (do not repeat): " + "; ".join(tried)
        return [f"Goal (the user's own words): {self.goal}", f"Done (checked): {done}", f"Now: {self.anchor or 'just started'}"]

    def rebuild(self, job):
        self.anchor = anchor_of(job)
        self.text = "\n".join(self.lines())

    def history(self, job):
        """What the AI reads as the steps so far: the spine (with where the job is right now), then the raw steps after it."""
        if not self.text: return None
        steps = job.steps
        self.rebuild(job)
        start = min(self.covered, len(steps))
        raw = "\n".join(f"{i}. {s}" for i, s in enumerate(steps[start:], start + 1)) or "none since"
        return f"Task spine (older steps folded in):\n{self.text}\nLatest steps:\n{raw}"

    # ---------------------------------------------------------------- saving
    def dump(self):
        return {"goal": self.goal, "done": [list(x) for x in self.done[-40:]], "tried": self.tried[-12:], "earlier": self.earlier, "anchor": self.anchor,
                "n": self.base, "promoted": self.promoted, "milestones": self.milestones, "folds": self.folds}

    @classmethod
    def load(cls, d):
        s = cls(d.get("goal", ""))
        s.done = [tuple(x) for x in d.get("done", []) if isinstance(x, (list, tuple)) and len(x) == 2]
        s.tried = [str(x) for x in d.get("tried", [])][-12:]
        s.earlier, s.anchor, s.base = int(d.get("earlier", 0)), str(d.get("anchor", "")), int(d.get("n", 0))
        s.promoted, s.milestones, s.folds = bool(d.get("promoted")), list(d.get("milestones", [])), int(d.get("folds", 0))
        return s


# ---------------------------------------------------------------- the job's side
def anchor_of(job):
    """Where the job is now: the app, the page (title, and the web address in a browser), and the control used last."""
    parts = []
    prog = getattr(job, "program", "") or ""
    if prog: parts.append(prog.rsplit(".", 1)[0])
    here = getattr(job, "here", "") or ""
    if here: parts.append(f"window \"{here[:70]}\"")
    try:
        import look
        url = look.address_of(list((getattr(job, "everything", None) or {}).values()))
        if url: parts.append(url[:80])
    except Exception: pass
    last = next((bare(s) for s in reversed(getattr(job, "steps", [])) if ACTION.match(s) and "[" not in s), "")
    m = re.match(r"^(?:pressed|typed \".*\" into|searched \".*\" in|switched|double clicked|right clicked) (.+?)(?: (?:on|off))?$", last, re.S)
    if m: parts.append(f"last used: {m.group(1)[:40]}")
    return " | ".join(parts)[:240]


def of(job):
    """The job's spine, made when first needed. None when long tasks are off."""
    if not on: return None
    s = getattr(job, "spine", None)
    if s is None:
        s = job.spine = Spine(getattr(job, "said", "") or getattr(job, "goal", ""))
        s.seen_len = len(job.steps)
    return s


def before(job):
    """Before each step: the AI's last answer is forgotten, so "done" is only judged for the step it was said in."""
    if not on: return
    job.ai_said = ""
    of(job)


def after(job, how):
    """Never stops the job by breaking: a mistake here only means no spine for this step."""
    try: return _after(job, how)
    except Exception: return ""


def _after(job, how):
    """After each step: the last action is judged, facts and failed tries are noted, the spine is folded every EVERY steps,
    a long single job is promoted to milestones, the spine is saved with the task, and loops are found.
    Returns the words to ask the user with when a loop was found, else ""."""
    s = of(job)
    if s is None: return ""
    steps = job.steps
    fresh = job.seen is not None and job.seen is not s.seen_obj                    # this step read the screen again
    now = screen_key(job.seen)
    loop = ""
    if fresh and s.pending is not None:
        i, was = s.pending; s.pending = None
        note = steps[i] if i < len(steps) else ""
        if NEUTRAL.match(note): pass
        else:
            ok = (now != was or CHANGED in note) and "[nothing changed]" not in note
            s.last_ok = ok
            if ok:
                s.unchanged = 0
                s.add_fact(fact_of(note), getattr(job, "here", ""))
            else:
                s.unchanged += 1
                s.add_tried(note)
                if s.unchanged >= UNCHANGED: loop = f"The screen did not change for {s.unchanged} steps. What should I do?"
    if fresh: s.seen_obj = job.seen
    new = steps[s.seen_len:] if len(steps) >= s.seen_len else []
    start = s.seen_len
    s.seen_len = len(steps)
    for k, note in enumerate(new):
        last = start + k == len(steps) - 1
        if not ACTION.match(note): continue
        key = (screen_key(job.seen), bare(note))
        named = len(bare(note).split()) > 1 and not re.fullmatch(r"(pressed|typed .* into|double clicked|right clicked|switched)\s*(on|off)?", bare(note))
        if how == "did" and last and named and not note.startswith("waited"):                   # done for real (a refused step was not done, so not retried)
            s.acts[key] = s.acts.get(key, 0) + 1
            if s.acts[key] >= SAME_ACT and not loop: loop = f"I did \u201c{bare(note)[:30]}\u201d {s.acts[key]} times and it did not help. What should I do?"
        if how == "did" and last:
            if NEUTRAL.match(note):
                if note.startswith("noted"): s.add_fact(fact_of(note), getattr(job, "here", ""))
            else: s.pending = (start + k, screen_key(job.seen))
        elif "[" in note and "the user is asked" not in note and "[Arvox" not in note: s.add_tried(note)            # refused or did not work
    if len(steps) - s.folded_at >= EVERY and len(steps) > RAW:                              # every 8 steps: the old ones are folded in
        s.folded_at = len(steps); s.covered = len(steps) - RAW; s.folds += 1; s.rebuild(job)
    if not s.promoted and getattr(job, "plan", None) is None and s.base + job.count >= PROMOTE: promote(job)
    elif how == "did" and s.folds: save(job)                                                # with the task, after each step of a long job
    if loop:
        s.loops += 1; s.acts.clear(); s.unchanged = 0; s.pending = None
        last = getattr(job, "last_act", None)
        if last and getattr(job, "here", None) is not None: job.dead.add((job.here,) + tuple(last))          # never done again the same way by itself
        job.steps.append(f"Arvox stopped and asked the user [{bare(loop)[:60]}]"); s.seen_len = len(job.steps)
        if job.steps[-2:-1]: s.add_tried(job.steps[-2])
        s.rebuild(job); save(job)
    return loop


def promote(job):
    """Checkpoint-and-continue: the single job becomes a milestone plan. The facts done so far are its first milestones, already
    done; the rest of the order is the milestone that runs now, from this very screen. Nothing is undone or opened again."""
    s = of(job)
    if s is None or s.promoted: return None
    import planner
    facts = [f for f, _ in s.done]
    if len(facts) > planner.MOST - 1:                                                       # at most 8 milestones: the oldest are put together
        keep = planner.MOST - 2
        old = facts[:-keep]
        main = [f for f in old if not f.startswith("pressed ")][:3] or old[:1]          # what was typed, searched or opened says more than a press
        facts = [f"{len(old)} earlier steps: " + ", ".join(main)[:120]] + facts[-keep:]
    risky = bool(re.search(planner.RISKY, s.goal.lower()))
    ms = [{"goal": f, "app": "", "done_when": "", "risky": False} for f in facts] + [{"goal": s.goal[:200], "app": "", "done_when": "", "risky": risky}]
    run = planner.Run(s.goal, ms, "promoted")
    for m in run.ms[:-1]: m["state"] = "done"; m["note"] = "checked"
    run.at = len(run.ms) - 1; run.ms[-1]["state"] = "running"; run.ms[-1]["tries"] = 1
    job.promoted = run
    s.promoted, s.milestones = True, [m["goal"] for m in run.ms]
    s.rebuild(job)
    if not s.covered: s.covered, s.folded_at = max(0, len(job.steps) - RAW), len(job.steps)
    try: job.tell_progress(f"Long task: {len(run.ms) - 1} parts done, going on")
    except Exception: pass
    save(job)
    return run


def save(job):
    """The spine goes with the task: into the task's row in tasks.py's SQLite (when the job has a task) and into resume.sealed."""
    s = getattr(job, "spine", None)
    if s is None: return False
    task = getattr(job, "task", None)
    ok = False
    if task is not None:
        try: task.engine.store.save_spine(task.id, dump(job)); ok = True
        except Exception: pass
    return ok


def dump(job):
    s = getattr(job, "spine", None)
    if s is None: return None
    try: s.anchor = anchor_of(job) or s.anchor
    except Exception: pass
    d = s.dump(); d["n"] = s.base + getattr(job, "count", 0)
    return d


def restore(job, d):
    """A job that goes on after a stop or a crash: its spine as it was, with every old step folded in."""
    if not on or not d: return None
    try: s = Spine.load(d)
    except Exception: return None
    job.spine = s
    s.seen_len = len(job.steps)
    s.covered = max(0, len(job.steps) - RAW); s.folded_at = len(job.steps)
    s.text = "\n".join(s.lines())
    if s.promoted:
        import planner
        ms = [{"goal": g, "app": "", "done_when": "", "risky": False} for g in s.milestones[:-1]] + [{"goal": (s.milestones[-1] if s.milestones else s.goal)[:200], "app": "", "done_when": "", "risky": bool(re.search(planner.RISKY, s.goal.lower()))}]
        run = planner.Run(s.goal, ms, "promoted")
        for m in run.ms[:-1]: m["state"] = "done"
        run.at = len(run.ms) - 1; run.ms[-1]["state"] = "running"
        job.promoted = run
    return s


def judge(job, kind, words):
    """No false "done": in a long job (the spine is in use), the AI's "done" counts only when the last action was seen to change
    the screen. Otherwise the job ends as not confirmed. Done that Python itself checked is never touched."""
    if not on or kind != "done" or getattr(job, "ai_said", "") != "done": return kind, words
    s = getattr(job, "spine", None)
    if s is None or not s.folds: return kind, words                                      # a short job: as before
    proof = getattr(job, "proof", None)                                                 # a stronger check, when one is there (Phase 3-4)
    if proof is True: return kind, words
    if proof is False: return "unsure", "I think it's done, but I could not see it. Please check"
    ok = s.last_ok
    if s.pending is not None:
        i, was = s.pending
        note = job.steps[i] if i < len(job.steps) else ""
        ok = NEUTRAL.match(note) is not None or ((screen_key(job.seen) != was or CHANGED in note) and "[nothing changed]" not in note)
    if ok: return kind, words
    return "unsure", "I think it's done, but the screen did not change after the last step. Please check"
