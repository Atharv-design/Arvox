# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Interview & Meeting Copilot engine for Arvox.

Provides session context (resume, job description, role, interview type, language), real-time Q&A, key talking points,
coding/screen help, mock interviews, follow-ups, local session history, and optional Windows screen-share privacy via
SetWindowDisplayAffinity (WDA_EXCLUDEFROMCAPTURE). Sensitive numbers are redacted with guide.private before any AI call."""
import ctypes
import json
import os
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
MODES = ["Answer", "Key points", "Code", "Follow-up", "Mock"]

DEFAULT_CTX = {
    "role": "",
    "company": "",
    "interview_type": "Behavioral (STAR)",
    "language": "English",
    "extra": "",
    "resume": "",
    "notes": "",
}

MODE_PROMPTS = {
    "Answer": (
        "Draft a natural, spoken-ready first-person answer (4-7 concise sentences). "
        "Ground every detail strictly in the resume and job notes when provided; never invent employers, metrics, or facts. "
        "For behavioral questions, weave in STAR (Situation, Task, Action, Result) naturally without rigid headings."
    ),
    "Key points": (
        "Return 3 to 5 crisp, scannable bullet talking points (one short line each) tailored to the resume and role. "
        "Never invent facts not in the resume."
    ),
    "Code": (
        "Provide a clear step-by-step approach, clean well-structured code solution, edge cases to mention, "
        "and time/space complexity. Keep prose concise so it is easy to scan live."
    ),
    "Follow-up": (
        "Give either: (a) a concise deeper explanation of the previous answer if the question asks for detail, "
        "or (b) 2-3 smart clarifying/follow-up questions the candidate can ask the interviewer."
    ),
    "Mock": (
        "You are a realistic, supportive interviewer. If the user just answered your previous question, give 2 crisp lines "
        "of honest feedback (what worked + one concrete improvement), then ask ONE focused follow-up question tailored to "
        "the resume and role. If starting fresh, ask a single strong opening question."
    ),
}

TYPE_HINTS = {
    "Behavioral (STAR)": "Interview focus: behavioral / experience questions using STAR.",
    "Technical / Coding": "Interview focus: data structures, algorithms, debugging, and clean code.",
    "System Design": "Interview focus: requirements, high-level architecture, trade-offs, scaling, and bottlenecks.",
    "HR / General": "Interview focus: motivation, culture fit, career goals, strengths, and compensation clarity.",
    "Mock Interview": "Interview focus: interactive practice with honest feedback and follow-ups.",
}


def load_context():
    """Load saved interview setup context from local disk."""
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
    """Save interview setup context locally."""
    os.makedirs(DATA_DIR, exist_ok=True)
    clean = {k: str(ctx.get(k, DEFAULT_CTX[k]))[:14000] for k in DEFAULT_CTX}
    with open(CTX_FILE, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)


def save_session(ctx, transcript):
    """Persist an interview transcript locally as JSON. Returns saved path or '' if empty."""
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
    """Return recent saved interview sessions (newest first)."""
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
    """Remove a saved interview session file safely."""
    try:
        if path and os.path.abspath(path).startswith(os.path.abspath(HIST_DIR)) and os.path.isfile(path):
            os.remove(path)
            return True
    except OSError:
        pass
    return False


def format_session(data):
    """Format a saved interview session for readable display."""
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
    """Read visible active window text on this PC (redacted via guide.private)."""
    page = guide.read_page(wait=1.5, fresh=True)
    if not page:
        return ""
    return guide.private(guide.as_text(page, most=most))


def set_private_window(hwnd, on):
    """Exclude or restore a window from Windows screen capture (Windows 10 2004+). Returns True on success."""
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
    """Build OpenAI-compatible chat messages for the interview copilot."""
    ctx = ctx or DEFAULT_CTX
    lang = ctx.get("language", "English")
    lang_rule = (
        "Respond in natural Hinglish (Roman script only, never Devanagari)."
        if lang == "Hinglish"
        else "Respond in clear, natural English."
    )
    parts = [
        "You are Arvox Interview Copilot, helping the candidate respond clearly in real time.",
        TYPE_HINTS.get(ctx.get("interview_type", ""), ""),
        MODE_PROMPTS.get(mode, MODE_PROMPTS["Answer"]),
        lang_rule,
    ]
    role, company = (ctx.get("role") or "").strip(), (ctx.get("company") or "").strip()
    if role or company:
        parts.append(f"TARGET ROLE: {role}" + (f" at {company}" if company else ""))
    if (ctx.get("extra") or "").strip():
        parts.append("EXTRA PREFERENCES: " + guide.private(ctx["extra"].strip())[:1000])
    if (ctx.get("resume") or "").strip():
        parts.append("RESUME:\n" + guide.private(ctx["resume"].strip())[:8000])
    if (ctx.get("notes") or "").strip():
        parts.append("JOB DESCRIPTION / NOTES:\n" + guide.private(ctx["notes"].strip())[:5000])
    if screen_text and screen_text.strip():
        parts.append("VISIBLE SCREEN TEXT:\n" + guide.private(screen_text.strip())[:7000])

    system = "\n\n".join(p for p in parts if p)
    msgs = [{"role": "system", "content": system}]
    for m in (history or [])[-12:]:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and m.get("content"):
            msgs.append({"role": m["role"], "content": str(m["content"])[:2000]})
    msgs.append({"role": "user", "content": guide.private((question or "").strip())[:3500]})
    return msgs


def ask(router, providers, mode, question, ctx=None, screen_text="", history=None, limit=25):
    """Call Arvox's AI router with automatic model/provider fallback."""
    if not router or not providers:
        raise Problem("Add an AI key first on Set up or Providers.", "bad")
    if mode == "Code" and not screen_text:
        screen_text = read_screen_context()
    q = (question or "").strip()
    if not q:
        if mode == "Mock":
            q = "Start a mock interview based on my resume and the target role."
        elif mode == "Code" and screen_text:
            q = "Analyze the coding or technical problem on my screen and solve it step by step."
        elif mode == "Follow-up":
            q = "Suggest smart follow-up questions I can ask, or deepen the last answer."
        else:
            raise Problem("Type or speak a question first.", "bad")

    msgs = build_messages(mode, q, ctx=ctx, screen_text=screen_text, history=history)

    def work(provider, url, key, model, how, left):
        return chat(url, key, model, msgs, min(left, 20), provider).strip()

    text, _ = router.run("chat", providers, work, limit)
    return text


def transcribe_clip(router, providers, pcm, language="English"):
    """Transcribe a 16kHz mono int16 PCM clip using Arvox's existing STT router."""
    if not router or not providers:
        raise Problem("Add a speech AI key first on Set up or Providers.", "bad")
    if not pcm or len(pcm) < 6400:
        return ""
    lang_code = "hi" if language == "Hinglish" else "en"
    raw, _, _ = router.transcribe(providers, pcm, lang_code, hinglish=(language == "Hinglish"))
    return (raw or "").strip()


def record_until_silence(stop_event, max_seconds=18.0, silence_seconds=1.4, threshold=260):
    """Record a single spoken utterance from the default mic as 16kHz mono int16 PCM bytes."""
    import numpy as np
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
            arr = np.frombuffer(raw, dtype=np.int16)
            level = float(np.sqrt(np.mean(arr.astype(np.float32) ** 2))) if arr.size else 0.0
            frames.append(raw)
            if level >= threshold:
                heard = True
                quiet = 0
            elif heard:
                quiet += 1
                if quiet * 0.1 >= silence_seconds:
                    break
    return b"".join(frames) if heard else b""
