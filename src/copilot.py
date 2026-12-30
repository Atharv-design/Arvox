# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Interview & Meeting Copilot engine for Arvox.

Provides session context (resume, job description, role, interview type, language, provider/model choice),
real-time Q&A, key points, coding/screen help, follow-ups, mock interviews, local session history, zero-numpy mic
recording, and optional Windows screen-share privacy (SetWindowDisplayAffinity)."""
import array
import ctypes
import json
import math
import os
import re
import sys
import time
from datetime import datetime

from ai import Problem, chat
import guide

DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox")
CTX_FILE = os.path.join(DATA_DIR, "copilot.json")
HIST_DIR = os.path.join(DATA_DIR, "interviews")
WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011

INTERVIEW_TYPES = [
    "Behavioral (STAR)",
    "Technical / Coding",
    "System Design",
    "HR / General",
    "Mock Interview",
]
LANGUAGES = ["English", "Hinglish"]
MODES = ["Answer", "Bullets", "Code", "Follow-up", "Mock"]

DEFAULT_CTX = {
    "role": "",
    "company": "",
    "interview_type": "Behavioral (STAR)",
    "language": "English",
    "provider": "",
    "model": "",
    "extra": "",
    "resume": "",
    "notes": "",
}

MODE_PROMPTS = {
    "Answer": (
        "Draft a direct, natural, spoken-ready first-person answer (3-5 crisp sentences). "
        "Start immediately with the answer — no filler, no meta commentary. "
        "Ground personal details strictly in the resume when provided; never invent employers or metrics."
    ),
    "Bullets": (
        "Return 3 to 5 ultra-short, scannable bullet talking points (max 12 words per line). "
        "Start immediately with the bullets."
    ),
    "Code": (
        "Give a direct approach (2 lines), clean working code, key edge cases, and time/space complexity. "
        "No long intro."
    ),
    "Follow-up": (
        "Give 2-3 sharp follow-up details or clarifying questions worth mentioning next. One line each."
    ),
    "Mock": (
        "You are a realistic interviewer. If the user just answered, give 2 short lines of feedback "
        "(strength + one fix), then ask ONE follow-up question. Otherwise ask one strong opening question."
    ),
}

TYPE_HINTS = {
    "Behavioral (STAR)": "Focus: behavioral questions (weave in STAR naturally).",
    "Technical / Coding": "Focus: technical concepts, DSA, debugging, clean code.",
    "System Design": "Focus: requirements, architecture, trade-offs, scaling.",
    "HR / General": "Focus: motivation, culture fit, goals, strengths.",
    "Mock Interview": "Focus: interactive practice with honest feedback.",
}

# Lower score = faster response (sorted first in model dropdown).
_FAST_RANK = [
    (re.compile(r"auto:fast", re.I), 0),
    (re.compile(r"instant|8b|flash-lite|nano|mini", re.I), 1),
    (re.compile(r"20b|flash|small|fast|haiku|turbo", re.I), 2),
    (re.compile(r"auto$", re.I), 3),
    (re.compile(r"70b|120b|sonnet|pro", re.I), 4),
]


def speed_rank(model_id):
    s = str(model_id or "")
    for pat, rank in _FAST_RANK:
        if pat.search(s):
            return (rank, len(s), s.lower())
    return (5, len(s), s.lower())


def _provider_url(router, provider):
    """Resolve base URL for both Arvox core providers and Agents' 23 providers."""
    try:
        u = router.url(provider)
        if u:
            return u
    except Exception:
        pass
    try:
        import agents
        info = agents.INFO.get(provider)
        if info and info[0]:
            return info[0]
    except Exception:
        pass
    return ""


def _provider_key(router, provider):
    """Resolve API key from Arvox's router or Windows Credential Manager."""
    try:
        k = router.get_key(provider)
        if k:
            return k
    except Exception:
        pass
    try:
        import keyring
        return keyring.get_password("Arvox", provider) or ""
    except Exception:
        return ""


def list_models_fast(router, provider):
    """Return available chat models for a provider sorted fastest-first."""
    if not provider:
        return []
    raw = []
    if router:
        try:
            raw = [m[0] for m in router.models(provider, "chat") if m and m[0]]
        except Exception:
            raw = []
    if not raw:
        try:
            import agents
            key = _provider_key(router, provider)
            if key or not agents.needs_key(provider):
                raw = [m for m in agents.list_models(provider, key, router) if m and not agents.NOT_CHAT.search(m)]
        except Exception:
            raw = []
    seen, out = set(), []
    for m in sorted(raw, key=speed_rank):
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out


def load_context():
    out = dict(DEFAULT_CTX)
    try:
        with open(CTX_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for k in DEFAULT_CTX:
                if k in data and data[k] is not None:
                    out[k] = str(data[k])[:14000]
    except (OSError, ValueError):
        pass
    if out["interview_type"] not in INTERVIEW_TYPES:
        out["interview_type"] = INTERVIEW_TYPES[0]
    if out["language"] not in LANGUAGES:
        out["language"] = "English"
    return out


def save_context(ctx):
    os.makedirs(DATA_DIR, exist_ok=True)
    clean = {k: str(ctx.get(k, DEFAULT_CTX[k]))[:14000] for k in DEFAULT_CTX}
    with open(CTX_FILE, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)


def save_session(ctx, transcript):
    if not transcript:
        return ""
    os.makedirs(HIST_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(HIST_DIR, f"interview-{stamp}.json")
    payload = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "role": ctx.get("role", ""),
        "company": ctx.get("company", ""),
        "interview_type": ctx.get("interview_type", ""),
        "language": ctx.get("language", "English"),
        "turns": transcript[-80:],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


def list_sessions(limit=15):
    if not os.path.isdir(HIST_DIR):
        return []
    files = sorted(
        (os.path.join(HIST_DIR, f) for f in os.listdir(HIST_DIR) if f.endswith(".json")),
        reverse=True,
    )[:limit]
    items = []
    for p in files:
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                data["path"] = p
                items.append(data)
        except (OSError, ValueError):
            continue
    return items


def delete_session(path):
    try:
        if path and os.path.abspath(path).startswith(os.path.abspath(HIST_DIR)) and os.path.isfile(path):
            os.remove(path)
            return True
    except OSError:
        pass
    return False


def format_session(data):
    head = data.get("created_at", "")
    role = data.get("role", "") or "Interview"
    company = data.get("company", "")
    title = f"{role} @ {company}" if company else role
    lines = [f"{title}  ({head}, {data.get('interview_type', '')})", ""]
    for t in data.get("turns", []):
        who = t.get("role", "?")
        mode = f" [{t['mode']}]" if t.get("mode") else ""
        lines.append(f"{who}{mode}: {t.get('text', '')}")
        lines.append("")
    return "\n".join(lines).strip()


def read_screen_context(most=7000):
    page = guide.read_page(wait=1.2, fresh=True)
    if not page:
        return ""
    return guide.private(guide.as_text(page, most=most))


def set_private_window(hwnd, on):
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        fn = ctypes.windll.user32.SetWindowDisplayAffinity
        fn.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        fn.restype = ctypes.c_int
        return bool(fn(int(hwnd), WDA_EXCLUDEFROMCAPTURE if on else WDA_NONE))
    except Exception:
        return False


def build_messages(mode, question, ctx=None, screen_text="", history=None):
    ctx = ctx or DEFAULT_CTX
    lang = ctx.get("language", "English")
    lang_rule = (
        "Reply in natural Hinglish (Roman script only, never Devanagari)."
        if lang == "Hinglish"
        else "Reply in clear, natural English."
    )
    parts = [
        "You are Arvox Interview Copilot. Answer directly and concisely for live speaking.",
        TYPE_HINTS.get(ctx.get("interview_type", ""), ""),
        MODE_PROMPTS.get(mode, MODE_PROMPTS["Answer"]),
        lang_rule,
    ]
    role, company = (ctx.get("role") or "").strip(), (ctx.get("company") or "").strip()
    if role or company:
        parts.append(f"TARGET ROLE: {role}" + (f" at {company}" if company else ""))
    if (ctx.get("extra") or "").strip():
        parts.append("PREFERENCES: " + guide.private(ctx["extra"].strip())[:1000])
    if (ctx.get("resume") or "").strip():
        parts.append("RESUME:\n" + guide.private(ctx["resume"].strip())[:8000])
    if (ctx.get("notes") or "").strip():
        parts.append("JOB / NOTES:\n" + guide.private(ctx["notes"].strip())[:5000])
    if screen_text and screen_text.strip():
        parts.append("SCREEN TEXT:\n" + guide.private(screen_text.strip())[:7000])

    system = "\n\n".join(p for p in parts if p)
    msgs = [{"role": "system", "content": system}]
    for m in (history or [])[-10:]:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and m.get("content"):
            msgs.append({"role": m["role"], "content": str(m["content"])[:1800]})
    msgs.append({"role": "user", "content": guide.private((question or "").strip())[:3500]})
    return msgs


def ask(router, providers, mode, question, ctx=None, screen_text="", history=None,
        provider="", model="", limit=22):
    """Call Arvox's AI router (or a chosen provider+model first, with fast automatic fallback).
    Returns (text, used_provider, used_model)."""
    if not router or not providers:
        raise Problem("Add an AI key first on Set up or Providers.", "bad")
    if mode == "Code" and not screen_text:
        screen_text = read_screen_context()
    q = (question or "").strip()
    if not q:
        if mode == "Mock":
            q = "Start a mock interview based on my resume and target role."
        elif mode == "Code" and screen_text:
            q = "Solve the coding or technical problem on my screen concisely."
        elif mode == "Follow-up":
            q = "Give 2-3 smart follow-ups or deeper details for the last answer."
        else:
            raise Problem("Type or speak a question first.", "bad")

    order = list(providers)
    if provider and provider in order:
        order = [provider] + [p for p in order if p != provider]
    elif provider:
        order = [provider] + order

    msgs = build_messages(mode, q, ctx=ctx, screen_text=screen_text, history=history)

    # Try explicitly selected provider/model first (works for both core & Agents providers).
    errors = []
    if provider and model and model != "Auto (fastest)":
        key, url = _provider_key(router, provider), _provider_url(router, provider)
        if url and (key or provider in ("Ollama", "LM Studio", "FreeLLMAPI")):
            try:
                text = chat(url, key, model, msgs, min(limit, 14), provider).strip()
                if text:
                    return text, provider, model
            except Exception as e:
                errors.append(f"{provider}/{model}: {e}")

    def work(p_name, url, key, m_name, how, left):
        return chat(url, key, m_name, msgs, min(left, 16), p_name).strip()

    try:
        res = router.run("chat", order, work, limit, patience=0.9)
        if res and res[0]:
            return res[0], res[1], res[2]
    except Exception as e:
        errors.append(str(e))

    # Direct fallback for extra Agents providers (not inside core ai.PROVIDERS).
    for p_name in order:
        url, key = _provider_url(router, p_name), _provider_key(router, p_name)
        if not url or not key:
            continue
        models = list_models_fast(router, p_name)[:2]
        for m_name in models:
            try:
                text = chat(url, key, m_name, msgs, 14, p_name).strip()
                if text:
                    return text, p_name, m_name
            except Exception as e:
                errors.append(f"{p_name}/{m_name}: {e}")

    raise Problem(errors[-1] if errors else "No connected AI provider answered. Check your API key.", "bad")


def transcribe_clip(router, providers, pcm, language="English"):
    """Transcribe a 16kHz mono int16 PCM clip using Arvox's existing STT router."""
    if not router or not providers:
        raise Problem("Add a speech AI key first on Set up or Providers.", "bad")
    if not pcm or len(pcm) < 6400:
        return ""
    lang_code = "hi" if language == "Hinglish" else "en"
    raw, _, _ = router.transcribe(providers, pcm, lang_code, hinglish=(language == "Hinglish"))
    return (raw or "").strip()


def _pcm_rms(raw_bytes):
    """Fast RMS loudness of 16-bit signed PCM using Python stdlib only (no numpy required)."""
    if not raw_bytes:
        return 0.0
    samples = array.array("h")
    usable = len(raw_bytes) - (len(raw_bytes) % 2)
    samples.frombytes(raw_bytes[:usable])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return 0.0
    total = 0.0
    for s in samples:
        total += s * s
    return math.sqrt(total / len(samples))


def record_until_silence(stop_event, max_seconds=14.0, silence_seconds=1.0, threshold=110.0):
    """Record a single spoken utterance from the default mic as 16kHz mono int16 PCM bytes (stdlib only, no numpy)."""
    import sounddevice as sd

    rate = 16000
    chunk = 1600  # 100 ms
    frames = []
    heard = False
    quiet = 0
    started = time.time()

    with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16", blocksize=chunk) as stream:
        while not stop_event.is_set() and (time.time() - started) < max_seconds:
            data, _ = stream.read(chunk)
            raw = bytes(data)
            level = _pcm_rms(raw)
            frames.append(raw)
            if level >= threshold:
                heard = True
                quiet = 0
            elif heard:
                quiet += 1
                if quiet * 0.1 >= silence_seconds:
                    break
    return b"".join(frames) if heard else b""
