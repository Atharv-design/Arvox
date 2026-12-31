"""Big orders in milestones (0.43.0).

"Riya ko mail ka draft banao, kal 4 baje meeting calendar me check karo, aur VS Code me tests chalao" is three pieces of work. One AI call
turns it into 2 to 8 milestones, each a short goal for the usual job (auto.Worker) with a sentence that says how to know it is done.
The milestones run one after another; a milestone that fails is tried once more with what went wrong, then the person is asked.
Finished milestones are never done again: "retry" goes on from the one that failed.

Checks, because the AI is never trusted:
- every milestone is made of the person's own words (a milestone with words they did not say is dropped, so nothing is invented);
- a milestone that may already have gone out (send, post, submit, pay, book, delete) is never tried again by itself: Arvox asks;
- small orders are not planned at all: one job, as before.

A plan that finished is kept (sealed, on this PC only). The next order of the same shape (the same apps and the same kind of work,
with only names or items changed, like "Riya" for "Priya") reuses it at once with the new words put in, without asking the AI."""
import json
import os
import re
import threading
import time

from ai import Problem

MOST, LEAST = 8, 2
RISKY = r"\b(send|bhej\w*|post|publish|submit|apply|pay|buy|order|book|reserve|delete|remove|hata\w*|mita\w*|transfer|share|reply|invite|forward|cart|checkout|upload|accept|confirm|place|unsubscribe|subscribe|cancel|sort|tweet|comment|like|follow|connect|daal\w*)\b"
UI = set("open kholo khol click press go jao page menu tab search dhoondo select choose download dashboard section settings app website site window screen list button link login sign home first top new".split())
JOIN = r"\b(aur|and|phir|then|uske baad|after that|also|bhi|plus|saath hi)\b|[,;]"
ACTIONS = r"\b(open|khol\w*|search|dhoondh\w*|khoj\w*|mail|email|draft|message|msg|whatsapp|bhej\w*|send|check|dekh\w*|chala\w*|run|play|bajao|download|upload|likh\w*|write|type|save|book|calendar|meeting|test\w*|sort|filter|pivot|chart|copy|paste|note|add|jodo|bana\w*|create|make|fill|bhar\w*|compare|reply)\b"
STOP = set("a an the to of in on at for and or me mujhe mera meri mere ko ka ki ke se par pe hai hain karo kar do de dena please bhai arvox ek yeh ye wo woh is us aur phir then also bhi kya".split())
APPS = {"gmail": "mail", "mail": "mail", "email": "mail", "draft": "mail", "whatsapp": "whatsapp", "calendar": "calendar", "meeting": "calendar",
        "excel": "excel", "sheet": "excel", "pivot": "excel", "vs": "code", "vscode": "code", "code": "code", "tests": "code", "chrome": "web",
        "youtube": "youtube", "amazon": "shop", "flipkart": "shop", "zomato": "food", "swiggy": "food", "github": "github", "linkedin": "linkedin",
        "notepad": "notepad", "word": "word", "explorer": "files", "folder": "files", "file": "files"}


def words(text): return [w for w in re.findall(r"[a-z0-9@.+#-]+", (text or "").lower()) if w]


def content(text): return [w for w in words(text) if w not in STOP and len(w) > 1]


def big(said):
    """True when the order is several pieces of work (two or more joined actions, long enough). A small order stays one job."""
    t = (said or "").lower()
    if len(words(t)) < 7: return False
    pieces = [p for p in re.split(JOIN, t) if p and re.search(ACTIONS, p)]
    if len(pieces) >= 3: return True
    return len(pieces) >= 2 and len(re.findall(ACTIONS, t)) >= 2 and len(apps_of(t)) >= 2          # two things in two different apps


def apps_of(text):
    return sorted({APPS[w] for w in words(text) if w in APPS})


# ---------------------------------------------------------------- making a plan
SYSTEM = ("Split the person's order into {least} to {most} milestones, in the order they should be done. Each milestone is one piece of work "
          "that one computer helper can do on its own. Reply with JSON only: {{\"milestones\": [{{\"goal\": short order in the person's own words, "
          "\"app\": the app or website, \"done_when\": what will be on the screen when it is done}}]}}. Rules: use only the person's words and facts; "
          "never add a person, a message, a time or a step they did not ask for; keep names, times and messages exactly as said; one milestone per "
          "separate thing asked; if the order is really one piece of work, reply with one milestone.")


def checked(said, rows):
    """The AI's milestones, kept only when they are made of the person's words. Raises ValueError when too little is left."""
    have = set(content(said)) | {w.rstrip("s") for w in content(said)}
    out = []
    for r in rows[:MOST]:
        goal = " ".join(str(r.get("goal") or "").split())[:200]
        mine = content(goal)
        if not goal or not mine: continue
        new = [w for w in mine if w not in have and w.rstrip("s") not in have and not w.isdigit() and w not in UI]
        if len(new) > max(1, len(mine) // 3): continue                       # words the person did not say: dropped, never invented
        if any(re.fullmatch(RISKY, w) for w in mine if w not in have): continue          # a sending, paying or deleting word they did not say
        if any(re.search(r"\d", w) for w in mine if w not in have and w.rstrip("s") not in have): continue          # a number they did not say
        out.append({"goal": goal, "app": str(r.get("app") or "")[:40], "done_when": " ".join(str(r.get("done_when") or "").split())[:160],
                    "risky": bool(re.search(RISKY, goal.lower()))})
    seen, kept = set(), []
    for m in out:                                                            # the same milestone twice is done once
        k = " ".join(content(m["goal"]))
        if k not in seen: seen.add(k); kept.append(m)
    return kept


def make(said, ai, store=None):
    """The milestones for an order: a saved plan of the same shape with the new words put in, else one AI call. Returns (milestones, how)."""
    store = store or Plans()
    reused = store.reuse(said)
    if reused: return reused, "saved"
    import guide

    def check(row):
        ms = checked(said, row.get("milestones") or [])
        if not ms: raise ValueError("no milestones")
        return ms
    ms = guide.ask_ai(ai, SYSTEM.format(least=LEAST, most=MOST), f"Order: {said[:700]}", check)
    return ms, "ai"


# ---------------------------------------------------------------- saved plans
def shape(said):
    """What makes two orders the same kind of work: the apps and the action words, in order."""
    t = (said or "").lower()
    return {"apps": apps_of(t), "acts": re.findall(ACTIONS, t)}


def swap(old_said, new_said):
    """When two orders differ only in a few words at the same places ("Riya" -> "Priya", "biryani" -> "pizza"), the pairs that changed.
    None when they differ in shape (other words, other length, or an action word changed)."""
    a, b = words(old_said), words(new_said)
    if len(a) != len(b) or not a: return None
    pairs = [(x, y) for x, y in zip(a, b) if x != y]
    if not pairs or len(pairs) > max(2, len(a) // 4): return None
    if any(re.fullmatch(ACTIONS, x) or re.fullmatch(ACTIONS, y) or re.fullmatch(RISKY, x) or re.fullmatch(RISKY, y) for x, y in pairs): return None
    return pairs


class Plans:
    """Finished plans, sealed in Arvox's folder. At most 60; the oldest go first; a plan unused for 90 days is forgotten."""
    def __init__(self, path=None):
        import vault
        self.path = path or os.path.join(vault.HOME, "plans.sealed")
        self.lock = threading.Lock()

    def all(self):
        import vault
        try: rows = json.loads(vault.read_sealed(self.path).decode("utf-8"))
        except Exception: return []
        now = time.time()
        return [r for r in rows if now - r.get("used", 0) < 90 * 86400]

    def keep(self, said, milestones):
        import vault
        with self.lock:
            rows = [r for r in self.all() if r.get("said") != said]
            rows.append({"said": said, "shape": shape(said), "milestones": [{k: m[k] for k in ("goal", "app", "done_when", "risky")} for m in milestones], "used": time.time()})
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            vault.write_sealed(self.path, json.dumps(rows[-60:]).encode("utf-8"))

    def reuse(self, said):
        """The milestones of a kept plan of the same shape, with the changed words put in; None when there is none."""
        want = shape(said)
        for r in reversed(self.all()):
            if r.get("shape") != want: continue
            pairs = swap(r["said"], said)
            if r["said"].lower().split() == said.lower().split(): pairs = []
            if pairs is None: continue
            out = []
            for m in r["milestones"]:
                goal = m["goal"]
                for x, y in pairs: goal = re.sub(rf"(?i)\b{re.escape(x)}\b", y, goal)
                done = m.get("done_when", "")
                for x, y in pairs: done = re.sub(rf"(?i)\b{re.escape(x)}\b", y, done)
                out.append({**m, "goal": goal, "done_when": done, "risky": bool(re.search(RISKY, goal.lower()))})
            if checked(said, out) == out: return out                       # the new goals are still made of the new order's words
        return None


# ---------------------------------------------------------------- running a plan
class Run:
    """One plan going through its milestones. The app calls next() to get the next goal, and finished() with each job's result.
    finished() answers ("next", goal) / ("again", goal) / ("ask", words) / ("done", words)."""
    def __init__(self, said, milestones, how="ai"):
        self.said, self.how, self.ms = said, how, [dict(m, state="waiting", tries=0, note="") for m in milestones]
        self.at, self.over, self.made = 0, False, time.time()

    def current(self): return self.ms[self.at] if self.at < len(self.ms) else None

    def goal(self, m=None):
        m = m or self.current()
        return m["goal"] + (f" (it is done when {m['done_when']})" if m.get("done_when") else "")

    def next(self):
        m = self.current()
        if m is None or self.over: return None
        m["state"] = "running"; m["tries"] += 1
        return self.goal(m)

    def finished(self, kind, words="", changed=False):
        m = self.current()
        if m is None: return ("done", self.report())
        m["note"] = (words or "")[:160]
        if kind == "done":
            m["state"] = "done"; self.at += 1
            if self.current() is None: self.over = True; return ("done", self.report())
            return ("next", self.next())
        if kind in ("stopped", "gone"):
            m["state"] = "stopped"; self.over = True; return ("stopped", self.report())
        m["state"] = "failed"
        if kind == "unsure":                                                 # pressed but not confirmed: never done again by itself
            m["unsure"] = True; self.over = True
            if m["risky"]: return ("ask", f"Step {self.at + 1} may have gone through already ({m['goal'][:60]}). Please check it. If it did not go, say that order again.")
            return ("ask", f"Step {self.at + 1} is not confirmed ({m['goal'][:60]}). Please check it. Say retry to do it again, or skip it.")
        if m["tries"] < 2 and not m["risky"] and not changed:                # a try that changed the screen part way is not started over by itself
            m["state"] = "running"; m["tries"] += 1
            return ("again", self.goal(m) + f". The last try did not work: {m['note'][:100]}. Try another way")
        self.over = True
        return ("ask", f"Step {self.at + 1} did not work: {m['note'][:80] or m['goal'][:60]}. Say retry to try it again, or skip it.")

    def retry(self):
        """"retry": the milestone that failed again (finished ones stay done). Returns the goal, or None."""
        m = self.current()
        if m is None or m["state"] not in ("failed", "stopped"): return None
        if m.get("unsure") and m["risky"]: return None                      # it may have gone out already: only a new order does it again
        self.over = False; m["tries"] = 0; m.pop("unsure", None)
        return self.next()

    def skip(self):
        m = self.current()
        if m is None: return None
        m["state"] = "skipped"; self.at += 1; self.over = False
        if self.current() is None: self.over = True; return None
        return self.next()

    def can_retry(self):
        m = self.current()
        return bool(m and m["state"] in ("failed", "stopped") and not (m.get("unsure") and m["risky"]))

    def done_all(self): return self.at >= len(self.ms) and all(m["state"] in ("done", "skipped") for m in self.ms)

    def report(self):
        mark = {"done": "done", "skipped": "skipped", "failed": "did not work", "stopped": "stopped", "running": "was working", "waiting": "not started"}
        return "\n".join(f"{i + 1}. {m['goal'][:70]} - {mark.get(m['state'], m['state'])}" for i, m in enumerate(self.ms))

    def lines(self): return [f"{i + 1}. {m['goal'][:60]}" for i, m in enumerate(self.ms)]
