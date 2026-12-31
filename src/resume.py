"""A job that stopped part way can go on later from where it stopped.

While a job runs, after every step, what it knows is written to resume.sealed (DPAPI: only this Windows account opens it): the goal,
what the user said, the steps done, the facts noted and the apps used. When it ends well the file is removed. When it was stopped
(Esc, "stop"), paused too long, went wrong, or Arvox or the PC shut down, the file stays, and "jahan ruka tha wahan se karo" starts a
new job with that history. Anything public that was already done (sent, posted, deleted, bought...) is written down as never to be done
again, so going on can never send or post twice. A job older than a day is not offered any more."""
import json
import os
import re
import threading
import time

import vault

lock = threading.Lock()

KEEP = 24 * 3600
PUBLIC_DONE = re.compile(r"^(?:pressed|double clicked) (?P<x>.*?(?:\b(?:send|submit|post|publish|share|tweet|reply|delete|remove|discard|empty|buy|place order|pay|book|confirm|apply|register|invite|follow|connect|like|forward)\b).*?)(?: \[|$)", re.I)


def path(): return os.path.join(vault.HOME, "resume.sealed")


def data_of(job, why="running"):
    """What the job knows, as a dict that worker() can go on from. Also used when a newer order pushes a job aside (tasks.py)."""
    steps = [s for s in job.steps if s != "finished"][-40:]
    data = {"goal": job.goal, "said": job.said, "steps": steps, "news": [list(n) for n in job.news][-12:], "answers": job.answers[-8:],
            "found": list(getattr(job, "found", []))[-10:], "apps": list(getattr(job, "apps", []))[-6:], "why": why, "at": time.time(),
            "count": len(job.steps), "done_public": public_done(job.steps)}
    try:
        import spine
        sp = spine.dump(job)                                                # a long job's spine goes on with it (spine.py)
        if sp: data["spine"] = sp
    except Exception: pass
    t = getattr(job, "trail", None)
    if t is not None: data["trail"], data["safe"], data["safe_of"] = t.dump(), t.last_verified(), len(t.rows)
    return data


def save(job, why="running"):
    """Writes what the job knows. Never fails the job."""
    try:
        if not job or not getattr(job, "said", ""): return False
        data = data_of(job, why)
        os.makedirs(vault.HOME, exist_ok=True)
        with lock:
            if why == "running" and not getattr(job, "on", True): return False        # it was stopped meanwhile: the stop's note stays
            vault.write_sealed(path(), json.dumps(data).encode("utf-8"))
        return True
    except Exception:
        return False


def public_done(steps):
    """The public actions among the steps, by the name that was pressed."""
    out = []
    for s in steps:
        m = PUBLIC_DONE.match(s)
        if m and "[" not in s[:m.end("x")] and m.group("x") not in out: out.append(m.group("x")[:60])
    return out


def load(now=None):
    """What a stopped job knew, or None (nothing, finished, too old, or unreadable)."""
    try:
        if not os.path.exists(path()): return None
        data = json.loads(vault.read_sealed(path()).decode("utf-8"))
        if (now or time.time()) - float(data.get("at", 0)) > KEEP: clear(); return None
        return data if data.get("said") else None
    except Exception:
        return None


def clear():
    with lock:
        try: os.remove(path())
        except OSError: pass


def describe(data):
    """One line for the card: what it was and how far it got."""
    when = time.time() - data.get("at", 0)
    ago = "just now" if when < 90 else f"{int(when // 60)} min ago" if when < 3600 else f"{int(when // 3600)} h ago"
    why = {"running": "Arvox closed before it finished", "stopped": "you stopped it", "gone": "it waited too long", "bad": "it hit a problem", "parked": "a newer order came first"}.get(data.get("why"), "it stopped")
    return f"\"{data['said'][:80]}\": {len(data.get('steps', []))} steps done, stopped {ago} because {why}"


def worker(data, ai, tell):
    """A new job that goes on from the saved one."""
    import auto
    job = auto.Worker(data["goal"], data["said"], ai, tell)
    job.steps = list(data.get("steps", [])) + [f"Arvox stopped here ({data.get('why', 'stopped')}) and now goes on. Look at the window again before the next step"]
    job.news = [tuple(n) for n in data.get("news", [])]
    job.answers = list(data.get("answers", []))
    job.found = list(data.get("found", []))
    job.apps = list(data.get("apps", []))
    for name in data.get("done_public", []):                       # never twice
        words = {w for w in auto.clean(name).split() if len(w) > 2}
        if words: job.never.append(words)
        job.steps.append(f"already done before the stop: pressed {name}. Never press it again")
    if data.get("trail"):
        job.trail.load(data["trail"])
        safe, total = data.get("safe", 0), data.get("safe_of", 0)
        if total > safe: job.steps.append(f"the last {total - safe} step(s) before the stop were not confirmed. Look whether they happened before doing them again")
    job.resumed = True
    if data.get("spine"):
        try:
            import spine
            spine.restore(job, data["spine"])                              # the spine as it was: checked milestones are not done again
        except Exception: pass
    return job
