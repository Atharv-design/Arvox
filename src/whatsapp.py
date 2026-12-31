"""WhatsApp messages (0.42.0): Arvox gets the message ready in WhatsApp Desktop and never presses Send by itself.

With a known number it opens whatsapp://send?phone=...&text=... (WhatsApp's own link). Otherwise it uses WhatsApp's chat search.
Before asking, it reads the window back through Windows UI Automation: the chat's name at the top must be the person, and the
message box must hold exactly the text. "Haan bhej do" within two minutes presses Enter, after the same two checks again; then the
message must be gone from the box and seen in the chat."""
import hashlib
import os
import re
import time
import urllib.parse

from ai import Problem

APPS = ("whatsapp.exe", "whatsapp.root.exe", "applicationframehost.exe")


def norm(s): return " ".join(re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower()).split())


def front_is_whatsapp():
    import screen
    if not screen.WIN: return True
    w = screen.front()
    return screen.program_of(w).lower() in APPS and "whatsapp" in screen.title(w).lower()


def read_chat():
    """(names at the top of the open chat, text in the message box, the chat's recent lines) from the window in front."""
    import look, screen
    with look.Eyes() as eyes:
        things = eyes.things(screen.front(), True)
    boxes = [t for t in things if t.kind in ("text box", "document") and not t.off]
    box = max(boxes, key=lambda t: t.box[1], default=None)                         # the message box is the lowest text box
    tops = [t.name for t in things if t.name and box and t.box[1] < box.box[1] - 200 and t.kind in ("button", "text", "heading")][:40]
    lines = [t.name for t in things if t.name and t.kind in ("text", "item", "list item") and box and t.box[1] < box.box[1]][-30:]
    return tops, (box.value if box else "") or "", lines


def matches(name, tops):
    want = norm(name).split()
    return bool(want) and any(all(w in norm(t).split() for w in want) for t in tops)


def type_text(text):
    import screen
    screen.send(*[(0, ord(c), up) for c in text for up in (0, 1)])


def prepare(contact, text, ask_yes):
    """Opens the chat, puts the text in the box, checks both, then asks for the yes (through skills.ask_yes)."""
    import commands, keys, screen
    name, phone = contact.get("name") or "", contact.get("phone") or ""
    if not text.strip(): raise Problem("What should the message say?", "bad")
    if phone:
        os.startfile("whatsapp://send?" + urllib.parse.urlencode({"phone": phone, "text": text}))
    else:
        commands.open_app("WhatsApp"); wait_front(8)
        keys.press("ctrl+f"); time.sleep(.4); type_text(name); time.sleep(1.2); screen.press(0x0D); time.sleep(.9)
        tops, box, _ = read_chat()
        if not matches(name, tops): screen.press(0x1B); raise Problem(f"I could not open a chat called {name} in WhatsApp. Check the name", "bad")
        type_text(text); time.sleep(.4)
    wait_front(8); time.sleep(.6)
    tops, box, _ = read_chat()
    if name and not matches(name, tops): raise Problem(f"The chat open is not {name}'s. Nothing was sent", "bad")
    if norm(box) != norm(text): raise Problem("The message box does not hold the text I typed. Nothing was sent", "bad")
    header = " | ".join(tops[:3])
    key = "wa-" + hashlib.sha1("\x00".join((header, text, phone or "search:" + norm(name))).encode("utf-8")).hexdigest()[:12]
    who = name or ("+" + phone if phone else "them")
    import skills
    ask_yes(key, f"Ready in WhatsApp for {who}:\n\n\u201c{text}\u201d\n\nSay \u201chaan bhej do\u201d to send.", "WhatsApp message", "Sent",
            lambda: send(name, text), phrase=skills.SEND_WORDS)          # a plain "haan" never sends a message


def send(name, text):
    """The yes: the same chat and the same text are checked again, then Enter, then the message must have left the box."""
    import screen
    if not front_is_whatsapp(): raise Problem("WhatsApp is not in front any more, so nothing was sent", "bad")
    tops, box, _ = read_chat()
    if name and not matches(name, tops): raise Problem("Another chat is open now, so nothing was sent", "bad")
    if not norm(box) or norm(box) != norm(text): raise Problem("The message box changed, so nothing was sent", "bad")
    before = sum(1 for l in read_chat()[2] if norm(text)[:40] in norm(l))                 # the same words sent earlier must not count as proof
    screen.press(0x0D); time.sleep(1.2)
    tops, box, lines = read_chat()
    if norm(box): time.sleep(.8); tops, box, lines = read_chat()                            # the box can be slow to empty
    if norm(box): raise Problem("Pressed Send, but the text is still in the box. Please look", "unsure")
    if sum(1 for l in lines if norm(text)[:40] in norm(l)) <= before: return f"Sent to {name or 'them'} (the box is empty; the new message was not seen yet, please look)"
    return f"Sent to {name or 'them'} on WhatsApp (seen in the chat)"


def wait_front(seconds):
    end = time.time() + seconds
    while time.time() < end and not front_is_whatsapp(): time.sleep(.2)
    if not front_is_whatsapp(): raise Problem("WhatsApp did not open. Is WhatsApp Desktop installed?", "bad")
