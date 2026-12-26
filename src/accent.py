"""Learning how this person is heard.

Whisper hears some people's words a little differently, the same way each time ("rom open kar" for "Chrome open kar"). When a short
order heard one way was understood (by sound or by the AI) as the same step twice, that heard phrase is kept with its step, so next
time it is done at once, without guessing or asking the AI. Only short orders (up to five words) are kept, at most 200, sealed with
Windows (DPAPI) in accent.sealed. The words the person often says are also given to the speech-to-text step as spelling hints."""
import json
import os
import re
import threading
import time

import vault

MOST, WORDS = 200, 5
lock = threading.Lock()
book = {"heard": {}, "said": {}}
loaded = [False]


def path(): return os.path.join(vault.HOME, "accent.sealed")


def _load():
    if loaded[0]: return
    loaded[0] = True
    try:
        if os.path.exists(path()):
            data = json.loads(vault.read_sealed(path()).decode("utf-8"))
            if isinstance(data, dict): book.update({k: v for k, v in data.items() if k in book and isinstance(v, dict)})
    except Exception: pass


def _save():
    try:
        os.makedirs(vault.HOME, exist_ok=True)
        vault.write_sealed(path(), json.dumps(book).encode("utf-8"))
    except Exception: pass


def key(text): return " ".join(re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split())


SAFE = {"app", "close", "min", "max", "restore", "scroll", "tab", "media", "url", "site", "youtube", "google", "press", "key", "erase"}        # never steps that depend on what is on the screen


def learn(heard, step):
    """A short order and the one step it turned out to mean. Kept for use only after the same pair was seen twice. Steps that delete,
    send or change something are never learned."""
    k = key(heard)
    if not k or len(k.split()) > WORDS or not step or step[0] not in SAFE or re.search(r"\b(delete|send|bhej|pay|post|hata|mita)\b", k): return False
    with lock:
        _load(); now = list(step[:3]); row = book["heard"].get(k)
        if row and row.get("step") == now: row["seen"] = row.get("seen", 1) + 1; row["at"] = time.time()
        else: book["heard"][k] = {"step": now, "seen": 1, "at": time.time()}
        for w in k.split():
            if len(w) > 3: book["said"][w] = book["said"].get(w, 0) + 1
        if len(book["heard"]) > MOST:
            for x in sorted(book["heard"], key=lambda x: (book["heard"][x].get("seen", 1), book["heard"][x].get("at", 0)))[:len(book["heard"]) - MOST]: book["heard"].pop(x, None)
        if len(book["said"]) > 400: book["said"] = dict(sorted(book["said"].items(), key=lambda x: -x[1])[:300])
        _save()
    return True


def known(heard):
    """The step this heard phrase meant before, when it was seen at least twice; else None."""
    with lock:
        _load(); row = book["heard"].get(key(heard))
    return tuple(row["step"]) if row and row.get("seen", 1) >= 2 else None


def hints(most=12):
    """Words this person says most, for the speech-to-text step to spell right."""
    with lock:
        _load(); words = sorted(book["said"].items(), key=lambda x: -x[1])
    return ", ".join(w for w, n in words[:most] if n >= 2)


def forget():
    with lock:
        book["heard"], book["said"] = {}, {}; _save()
