"""Who the person means (0.42.0): a small sealed contact book, learned only from what the person confirmed (an address they said,
a choice they made), plus their own Gmail searched for that one name when Gmail is connected. Never a silent guess: two people
with the same name become a numbered question, showing the full address."""
import json
import os
import re
import time

import vault

PATH = lambda: os.path.join(vault.HOME, "contacts.sealed")
OLD = 365 * 86400                                    # an entry not used for a year is asked about again


def load():
    try: return json.loads(vault.read_sealed(PATH()).decode("utf-8"))
    except Exception: return {}


def save(book):
    try:
        os.makedirs(vault.HOME, exist_ok=True); vault.write_sealed(PATH(), json.dumps(book).encode("utf-8"))
    except Exception: pass


def key(name): return " ".join(re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower()).split())


def learn(name, email="", phone=""):
    """Remembers a confirmed address or number for a name (the newest first)."""
    k = key(name)
    if not k or not (email or phone): return
    book = load(); rows = book.get(k, [])
    hit = next((r for r in rows if (email and r.get("email") == email.lower()) or (phone and r.get("phone") == phone)), None)
    if hit: hit["used"] = time.time(); hit.update({x: y for x, y in (("email", email.lower()), ("phone", phone)) if y})
    else: rows.append({"name": name, "email": email.lower(), "phone": phone, "used": time.time()})
    book[k] = sorted(rows, key=lambda r: -r.get("used", 0))[:6]; save(book)


def find(name, what="email"):
    """Everyone this name could mean, with this kind of address: from the book (recent ones) and, for email, from Gmail."""
    k = key(name); now = time.time(); out = []
    book = load()
    for bk, rows in book.items():
        if bk == k or (len(k) > 2 and (bk.startswith(k + " ") or k in bk.split())):
            out += [r for r in rows if r.get(what) and now - r.get("used", 0) < OLD]
    if what == "email":
        try:
            import mail
            if mail.connected():
                for p in mail.people(name):
                    if p["email"] not in [o.get("email") for o in out]: out.append(p)
        except Exception: pass
    seen, uniq = set(), []
    for r in out:
        v = r.get(what)
        if v and v not in seen: seen.add(v); uniq.append(r)
    return uniq
