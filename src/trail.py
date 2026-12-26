"""What a job did, step by step: when, the screen before and after, the result, and the proof.

Every step of the worker becomes one entry. The screen is kept as a short fingerprint of its title and text, never the text itself.
An entry's result is one of:
- "verified": an important press with proof that it worked (the proof is kept)
- "unverified": an important press without proof
- "no change": nothing on the screen changed after it
- "done": the screen changed after it
- "waiting": the next look has not happened yet
This history is used for the report when a job stops part way, for going on from the last verified step, and so that a public
action (send, post, delete...) is never done twice by itself."""
import hashlib
import time

RESULTS = ("verified", "unverified", "no change", "done", "waiting")
MARK = {"verified": "\u2713", "done": "\u2022", "unverified": "?", "no change": "\u2013", "waiting": "\u2022"}


def key(title, text):
    """A short fingerprint of a screen: the same screen gives the same key, and nothing of its words can be read back."""
    return hashlib.sha1(f"{title}\n{text}".encode("utf-8", "ignore")).hexdigest()[:12]


class Trail:
    def __init__(self):
        self.rows = []

    def add(self, note, before, at=None):
        """A step that was just done. before is the key of the screen it was done on."""
        row = {"at": at or time.time(), "step": note[:160], "before": before, "after": "", "result": "waiting", "proof": ""}
        self.rows.append(row); del self.rows[:-80]
        return row

    def looked(self, after):
        """The next look after a step: did the screen change?"""
        for row in reversed(self.rows):
            if row["result"] == "waiting":
                row["after"] = after; row["result"] = "done" if after != row["before"] else "no change"
            break

    def saw(self, proof):
        """The words stayed the same, but the picture of the window changed: the step did something."""
        if self.rows and self.rows[-1]["result"] in ("no change", "waiting"): self.rows[-1]["result"], self.rows[-1]["proof"] = "done", proof[:120]

    def proved(self, name, proof):
        """An important press was checked: with proof it is verified, without it stays unverified."""
        for row in reversed(self.rows):
            if name and name.lower() in row["step"].lower():
                row["result"], row["proof"] = ("verified", proof[:120]) if proof else ("unverified", "")
                return row
        return None

    def last_verified(self):
        """How many steps are safely behind: up to and with the last verified one, or the last one that changed the screen."""
        for i in range(len(self.rows) - 1, -1, -1):
            if self.rows[i]["result"] in ("verified", "done"): return i + 1
        return 0

    def counts(self):
        out = {r: 0 for r in RESULTS}
        for row in self.rows: out[row["result"]] += 1
        return out

    def report(self, left=(), most=12):
        """Plain lines for the person: what was done, how sure it is, and what is left."""
        if not self.rows: return ""
        lines = []
        for row in self.rows[-most:]:
            when = time.strftime("%H:%M:%S", time.localtime(row["at"]))
            extra = f" ({row['proof']})" if row["proof"] else " (not confirmed)" if row["result"] == "unverified" else " (nothing changed)" if row["result"] == "no change" else ""
            lines.append(f"{MARK[row['result']]} {when}  {row['step']}{extra}")
        if len(self.rows) > most: lines.insert(0, f"... {len(self.rows) - most} earlier steps")
        c = self.counts()
        head = f"{len(self.rows)} steps: {c['verified']} checked, {c['done'] + c['waiting']} done, {c['unverified']} not confirmed, {c['no change']} changed nothing"
        tail = ["", "Still left: " + ", ".join(left)[:200]] if left else []
        return "\n".join([head, ""] + lines + tail)

    def dump(self): return [dict(r) for r in self.rows]

    def load(self, rows):
        self.rows = [dict(r) for r in rows if isinstance(r, dict) and r.get("result") in RESULTS][-80:]
        return self
