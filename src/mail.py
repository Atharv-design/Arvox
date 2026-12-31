"""Gmail drafts through IMAP (0.42.0). Arvox only ever puts a draft into the person's Drafts folder: SMTP is never opened, so it
cannot send mail. The Gmail address and an app password (made at myaccount.google.com/apppasswords) are kept in the Windows
Credential Manager, never in a file and never sent anywhere but Gmail.

A reply is threaded the way Gmail does it: "Re: " plus the original subject, and the original's Message-ID in In-Reply-To and
References. After saving, the Drafts folder is searched for the new draft's own Message-ID; only then is it reported as saved."""
import email.message
import email.utils
import imaplib
import re
import time

import keyring

from ai import Problem

APP, USER, SECRET = "Arvox", "gmail-address", "gmail-app-password"
HOST = "imap.gmail.com"


def connected():
    try: return bool(keyring.get_password(APP, USER) and keyring.get_password(APP, SECRET))
    except Exception: return False


def save_login(address, password):
    """Checks the login once, then keeps it. Raises Problem with the reason."""
    address, password = address.strip(), "".join(password.split())
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", address, re.I): raise Problem("That is not an email address", "bad")
    try:
        m = imaplib.IMAP4_SSL(HOST, 993, timeout=20); m.login(address, password); m.logout()
    except imaplib.IMAP4.error: raise Problem("Gmail said no. Use an app password (16 letters), not your normal password", "bad")
    except OSError: raise Problem("Could not reach Gmail. Check the internet", "net")
    keyring.set_password(APP, USER, address); keyring.set_password(APP, SECRET, password)


def forget_login():
    for k in (USER, SECRET):
        try: keyring.delete_password(APP, k)
        except Exception: pass


def open_box():
    if not connected(): raise Problem("Connect Gmail first: say \u201cgmail jodo\u201d", "bad")
    try:
        m = imaplib.IMAP4_SSL(HOST, 993, timeout=20); m.login(keyring.get_password(APP, USER), keyring.get_password(APP, SECRET)); return m
    except imaplib.IMAP4.error: raise Problem("Gmail did not accept the saved login. Say \u201cgmail jodo\u201d again", "bad")
    except OSError: raise Problem("Could not reach Gmail. Check the internet", "net")


def special(m, flag):
    """The folder with this special use (\\Drafts, \\All), whatever its name in the person's language."""
    typ, data = m.list()
    for line in data or []:
        text = line.decode("utf-8", "replace") if isinstance(line, bytes) else str(line)
        if flag.lower() in text.lower():
            name = re.search(r'"([^"]+)"\s*$', text) or re.search(r"\s(\S+)\s*$", text)
            if name: return '"' + name.group(1).strip('"') + '"'
    return {"\\Drafts": '"[Gmail]/Drafts"', "\\All": "INBOX"}[flag]                     # All Mail hidden from IMAP in Gmail's settings: the inbox


def clean_query(text):
    return re.sub(r'[^\w@.+\- ]', "", text or "")[:80].strip()


def newest_from(who):
    """Headers of the newest mail from this address or name, for a threaded reply. None when there is none."""
    m = open_box()
    try:
        m.select(special(m, "\\All"), readonly=True)
        typ, data = m.search(None, "FROM", '"' + clean_query(who) + '"')
        ids = (data[0] or b"").split() if data else []
        if not ids: return None
        typ, got = m.fetch(ids[-1], "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID SUBJECT FROM REFERENCES DATE)])")
        raw = next((x[1] for x in got if isinstance(x, tuple)), b"")
        h = email.message_from_bytes(raw)
        return {"message_id": (h.get("Message-ID") or "").strip(), "subject": h.get("Subject") or "", "from": h.get("From") or "", "references": h.get("References") or ""}
    finally:
        try: m.logout()
        except Exception: pass


def people(name, most=200):
    """Who wrote to the person or got mail from them with this name, newest first: [{"name", "email"}]. Read on demand, never collected."""
    m = open_box(); out = []
    try:
        m.select(special(m, "\\All"), readonly=True)
        typ, data = m.search(None, "OR", "FROM", '"' + clean_query(name) + '"', "TO", '"' + clean_query(name) + '"')
        ids = (data[0] or b"").split()[-most:] if data else []
        for i in reversed(ids[-40:]):
            typ, got = m.fetch(i, "(BODY.PEEK[HEADER.FIELDS (FROM TO)])")
            raw = next((x[1] for x in got if isinstance(x, tuple)), b"")
            h = email.message_from_bytes(raw)
            for nm, addr in email.utils.getaddresses([h.get("From", ""), h.get("To", "")]):
                if addr and name.lower().split()[0] in (nm + " " + addr).lower() and addr.lower() not in [o["email"] for o in out]:
                    out.append({"name": nm or addr.split("@")[0], "email": addr.lower()})
    finally:
        try: m.logout()
        except Exception: pass
    return out[:5]


def compose(ai, name, about, reply=None):
    """Subject and body, written from the person's own words only (short, nothing added)."""
    import guide, json
    system = ("Write a short email from the user's words. Reply with JSON only: {\"subject\": \"...\", \"body\": \"...\"}. Use only what the user said; "
              "add no facts, no promises, no dates they did not say. Same language as their words (Hinglish stays Hinglish in Roman letters). "
              "Start with a greeting to the person's first name, end with a short sign-off without a name.")

    def check(row):
        b = str(row.get("body") or "").strip()
        if len(b) < 5: raise ValueError
        return str(row.get("subject") or "").strip()[:120], b[:3000]
    subject, body = guide.ask_ai(ai, system, json.dumps({"to": name, "user_words": about})[:1500], check)
    if reply: subject = reply["subject"] if re.match(r"(?i)re:", reply["subject"]) else "Re: " + reply["subject"]
    return subject or "Hello", body


def build(sender, to, subject, body, reply=None):
    one = lambda x: re.sub(r"[\r\n]+", " ", x or "").strip()                         # header fields are one line: nothing can be slipped in
    msg = email.message.EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = one(sender), one(to), one(subject)
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid(domain="arvox.draft")
    if reply and reply.get("message_id"):
        msg["In-Reply-To"] = reply["message_id"]
        msg["References"] = ((reply.get("references") or "") + " " + reply["message_id"]).strip()
    msg.set_content(body)
    return msg


def save_draft(to, subject, body, reply=None):
    """Puts the draft into Drafts, then finds it there by its own Message-ID. Returns a short proof; raises Problem when not found."""
    m = open_box()
    try:
        msg = build(keyring.get_password(APP, USER), to, subject, body, reply)
        box = special(m, "\\Drafts")
        typ, _ = m.append(box, "(\\Draft)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
        if typ != "OK": raise Problem("Gmail did not take the draft", "bad")
        m.select(box, readonly=True)
        typ, data = m.search(None, "HEADER", "Message-ID", msg["Message-ID"])
        if not (data and data[0].split()): raise Problem("The draft was sent to Gmail but could not be found in Drafts. Please look", "unsure")
        return "Checked in Drafts."
    finally:
        try: m.logout()
        except Exception: pass
