# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Arvox talks back: a short spoken reply to each command, made for that moment, never read from a list.

The command starts at once; the reply is made at the same time by the AI provider already set in Arvox (its fastest chat
model), from what the person said, what Arvox is doing, the name they want to be called and the manner they chose. So
"Chrome kholo" may get "Okay Atharv, Chrome khol raha hoon", and "YouTube pe sad song lagao" may get "Arey Atharv, kya hua?
Sab theek?" while the song starts. When a command fails, a second short reply says so honestly.

Never: a reply that claims something was done when it was not, Hindi script (Hinglish is written in Roman letters), a
reply while the person is dictating text, or a reply when there is no internet (then Arvox stays quiet rather than say
something fixed). Speaking stops when the person presses the key or starts to speak, and with Esc."""
import json
import re

MANNERS = {
    "Friendly": "warm and friendly, like a close friend who cares",
    "Professional": "polite, calm and to the point, like a good personal assistant",
    "Funny": "playful and witty, a light joke when it fits, never rude",
    "Calm": "soft, gentle and reassuring",
}
DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def rules(cfg):
    name = (cfg.get("call_me") or "").strip()[:40]
    manner = (cfg.get("talk_own") or "").strip()[:300] if cfg.get("talk_manner") == "Own words" else MANNERS.get(cfg.get("talk_manner") or "Friendly", MANNERS["Friendly"])
    lang = cfg.get("language") or "Hinglish"
    tongue = ("Hinglish written only in Roman letters (never Hindi script)" if lang == "Hinglish"
              else "English" if lang in ("English", "Auto") else f"{lang} written in Roman letters")
    return ("You are Arvox, a voice assistant on the user's Windows PC. The user just gave you a spoken command and you are "
            "carrying it out right now. Reply with ONE short spoken sentence, at most 16 words, in " + tongue + ". "
            + (f"Call the user {name}. " if name else "Do not use a name for the user. ")
            + f"Your manner: {manner}. React to the situation like a person would: acknowledge what you are doing; if the request "
            "hints at how they feel (sad songs, tired, stressed, celebrating), react to that with care first. "
            "If 'result' is given, it is what really happened: say it honestly, and never say something worked when it failed. "
            "Never read out passwords, codes or long text. No emojis, no lists, no quotes, no stage directions.")


def tidy(text):
    """One clean spoken line."""
    text = " ".join((text or "").split()).strip(" \"'`*")
    text = re.sub(r"^(?:arvox|assistant)\s*:\s*", "", text, flags=re.I)
    if DEVANAGARI.search(text):
        try:
            from roman import romanize
            text = romanize(text)
        except Exception: text = DEVANAGARI.sub("", text)
    text = re.split(r"(?<=[.!?])\s", text)[0] if len(text) > 160 else text
    return text[:180].strip()


def make(router, providers, said, doing, cfg, result=None, limit=5):
    """The reply to speak, or "" (no provider answered in time: Arvox stays quiet rather than say something fixed)."""
    import ai
    facts = {"user_said": " ".join(str(said).split())[:300], "you_are_doing": str(doing)[:200]}
    if result: facts["result"] = str(result)[:200]
    messages = [{"role": "system", "content": rules(cfg)}, {"role": "user", "content": json.dumps(facts, ensure_ascii=False)}]

    def work(provider, url, key, model, how, left):
        text = tidy(ai.chat(url, key, model, messages, min(left, limit), provider))
        if not text: raise ai.Problem("Empty reply", "bad")
        return text
    try: return router.run("chat", providers, work, limit, 1.2, count=False)[0]
    except Exception: return ""
