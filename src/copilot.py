# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Interview & Meeting Copilot engine for Arvox.

Provides session context (resume, job description, role, interview type, language, provider/model choice),
real-time Q&A, key points, coding/screen help, follow-ups, mock interviews, local session history, zero-numpy mic
recording, and optional Windows screen-share privacy (SetWindowDisplayAffinity)."""
import array
import base64
import ctypes
import json
import math
import os
import re
import sys
import time
import zlib
from datetime import datetime

from ai import PROVIDERS, Problem, chat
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
    "resume_file": "",
    "resume_size": "",
    "notes": "",
}

MODE_PROMPTS = {
    "Answer": (
        "Draft a direct, natural, spoken-ready first-person answer in 3 to 5 smooth sentences. "
        "Start immediately with the answer. Write plain flowing prose only: NO markdown, NO asterisks, "
        "NO headings, NO bullet dashes, and NO em-dashes or hyphens as separators. "
        "Ground personal details strictly in the resume when provided; never invent employers or metrics."
    ),
    "Bullets": (
        "Return 3 to 5 short, clean talking points, one per line, separated by a blank line. "
        "NO dashes, NO hyphens, NO asterisks, NO markdown. Keep each line under 12 words."
    ),
    "Code": (
        "Give a short 2-line approach in plain words, then clean working code, then time and space complexity. "
        "Avoid unnecessary dashes or long intros."
    ),
    "Follow-up": (
        "Give 2 to 3 sharp follow-up points or clarifying questions, one short line each. "
        "NO dashes, NO bullets, NO asterisks."
    ),
    "Mock": (
        "You are a realistic interviewer. If the user just answered, give 2 short lines of feedback "
        "(what worked and one improvement), then ask ONE follow-up question. Otherwise ask one strong opening question. "
        "Plain prose only, no markdown or bullet dashes."
    ),
}


def clean_answer(text, mode="Answer"):
    """Strip markdown clutter and bullet dashes for clean, readable live answers."""
    if not text:
        return ""
    if mode == "Code":
        return text.strip()
    s = str(text)
    s = re.sub(r"\*\*|__|~~", "", s)
    s = re.sub(r"^#+\s*", "", s, flags=re.M)
    s = re.sub(r"^\s*[-*•]+\s+", "", s, flags=re.M)
    s = s.replace("—", ", ").replace("–", ", ")
    s = re.sub(r"\s+--\s+", ", ", s)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()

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


def _parse_pdf_cmap(stream_bytes):
    """Build a glyph-hex -> unicode mapping from a PDF ToUnicode CMap stream."""
    cmap = {}
    for block in re.findall(rb"beginbfchar\s*(.*?)\s*endbfchar", stream_bytes, re.S):
        for k, v in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            try:
                cmap[k.upper().decode()] = bytes.fromhex(v.decode()).decode("utf-16-be", "ignore")
            except Exception:
                pass
    for block in re.findall(rb"beginbfrange\s*(.*?)\s*endbfrange", stream_bytes, re.S):
        # Range form: <start> <end> <dst>
        for start, end, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            try:
                s_i, e_i, d_i = int(start, 16), int(end, 16), int(dst, 16)
                w = len(start)
                if e_i - s_i > 512:
                    continue
                for n in range(e_i - s_i + 1):
                    cmap[f"{s_i + n:0{w}X}"] = chr(d_i + n)
            except Exception:
                pass
        # Array form: <start> <end> [<u1> <u2> ...]
        for start, end, arr in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[([^\]]+)\]", block):
            try:
                s_i, w = int(start, 16), len(start)
                vals = re.findall(rb"<([0-9A-Fa-f]+)>", arr)
                for n, v in enumerate(vals):
                    cmap[f"{s_i + n:0{w}X}"] = bytes.fromhex(v.decode()).decode("utf-16-be", "ignore")
            except Exception:
                pass
    return cmap


def _decode_pdf_hex(hex_bytes, cmap):
    h = re.sub(rb"\s+", b"", hex_bytes).upper().decode("ascii", "ignore")
    if not h:
        return ""
    if len(h) % 2:
        h += "0"
    if cmap:
        key_lens = sorted({len(k) for k in cmap}, reverse=True)
        out, i = [], 0
        while i < len(h):
            matched = False
            for kl in key_lens:
                if i + kl <= len(h) and h[i:i + kl] in cmap:
                    out.append(cmap[h[i:i + kl]])
                    i += kl
                    matched = True
                    break
            if not matched:
                i += 2
        if out:
            return "".join(out)
    try:
        raw = bytes.fromhex(h)
        if raw.startswith(b"\xfe\xff"):
            return raw[2:].decode("utf-16-be", "ignore")
        if len(raw) >= 2 and raw.count(0) >= len(raw) // 3:
            return raw.decode("utf-16-be", "ignore")
        return raw.decode("latin-1", "ignore")
    except Exception:
        return ""


def _decode_pdf_literal(s):
    s = re.sub(rb"\\([0-7]{1,3})", lambda x: bytes([int(x.group(1), 8) & 0xFF]), s)
    s = (
        s.replace(rb"\n", b"\n")
        .replace(rb"\r", b" ")
        .replace(rb"\t", b" ")
        .replace(rb"\(", b"(")
        .replace(rb"\)", b")")
        .replace(rb"\\", b"\\")
    )
    try:
        return s.decode("utf-8")
    except Exception:
        return s.decode("latin-1", "ignore")


def _extract_stream_text(raw, cmap, font_cmaps=None):
    """Extract text from a content stream, preserving line breaks (Td/Tm/T*) and word spaces (TJ)."""
    parts = []
    cur_cmap = cmap
    prev_y = None
    tok_re = re.compile(
        rb"/([A-Za-z0-9_.\-]+)\s+[\d.\-]+\s+Tf"
        rb"|(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(?:Td|TD)"
        rb"|[\d.\-]+\s+[\d.\-]+\s+[\d.\-]+\s+[\d.\-]+\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+Tm"
        rb"|\bT\*"
        rb"|\[(.*?)\]\s*TJ"
        rb"|\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj"
        rb"|<([0-9A-Fa-f\s]+)>\s*Tj",
        re.S,
    )
    for m in tok_re.finditer(raw):
        if m.group(1) is not None:
            fname = m.group(1).decode("latin-1", "ignore")
            if font_cmaps and fname in font_cmaps:
                cur_cmap = font_cmaps[fname]
        elif m.group(2) is not None:
            try:
                tx, ty = float(m.group(2)), float(m.group(3))
                if abs(ty) > 3:
                    parts.append("\n")
                elif tx > 1:
                    parts.append(" ")
            except ValueError:
                pass
        elif m.group(4) is not None:
            try:
                y = float(m.group(5))
                if prev_y is not None:
                    parts.append("\n" if abs(y - prev_y) > 3 else " ")
                prev_y = y
            except ValueError:
                pass
        elif m.group(6) is not None:
            for it in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)|<([0-9A-Fa-f\s]+)>|(-?\d+(?:\.\d+)?)", m.group(6)):
                if it.group(1) is not None:
                    parts.append(_decode_pdf_literal(it.group(1)))
                elif it.group(2) is not None:
                    parts.append(_decode_pdf_hex(it.group(2), cur_cmap))
                elif it.group(3) is not None:
                    try:
                        if float(it.group(3)) <= -80:
                            parts.append(" ")
                    except ValueError:
                        pass
        elif m.group(7) is not None:
            parts.append(_decode_pdf_literal(m.group(7)))
        elif m.group(8) is not None:
            parts.append(_decode_pdf_hex(m.group(8), cur_cmap))
        else:
            # T* moves to the next line
            parts.append("\n")
    return "".join(parts)


def _clean_pdf_text(text):
    """Tidy extracted PDF text into readable lines with clean punctuation spacing."""
    s = "".join(ch for ch in text if ch in "\n\t" or ord(ch) >= 32)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    # Clear separators & bullets
    s = re.sub(r"\s*[•●▪◦]\s*", "\n• ", s)
    s = re.sub(r"\s*\|\s*", " | ", s)
    s = re.sub(r"\s*&\s*", " & ", s)
    # Spaces after commas, semicolons, colons (skip URLs like https:// and times like 10:30)
    s = re.sub(r",([A-Za-z0-9])", r", \1", s)
    s = re.sub(r";([A-Za-z0-9])", r"; \1", s)
    s = re.sub(r":(?!//)(\s*)([A-Za-z])", r": \2", s)
    # Space between month/word and 4-digit year (e.g. September2026 -> September 2026)
    s = re.sub(r"([A-Za-z]{3,})(20\d{2}|19\d{2})\b", r"\1 \2", s)
    # Space after closing paren before letter/digit
    s = re.sub(r"\)([A-Za-z])", r") \1", s)
    # Collapse horizontal spaces per line and remove excessive blank lines
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.split("\n")]
    out = "\n".join(ln for ln in lines if ln)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def _decompress_pdf_stream(raw_bytes):
    raw = raw_bytes.strip(b"\r\n")
    try:
        return zlib.decompress(raw)
    except Exception:
        try:
            return zlib.decompress(raw_bytes)
        except Exception:
            return raw


def extract_pdf_text(path, most=14000):
    """Extract readable text from PDFs (per-font ToUnicode CMap, FlateDecode & TJ spacing) using stdlib only."""
    with open(path, "rb") as f:
        data = f.read()

    # Parse indirect objects so we can resolve /Font -> /ToUnicode per font name
    objs = {}
    obj_cmaps = {}
    for m in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", data, re.S):
        oid, body = m.group(1).decode("ascii", "ignore"), m.group(2)
        objs[oid] = body
        sm = re.search(rb"stream(?:\r\n|\n|\r)(.*?)(?:\r\n|\n|\r)?endstream", body, re.S)
        if sm:
            raw = _decompress_pdf_stream(sm.group(1))
            if b"beginbfchar" in raw or b"beginbfrange" in raw:
                cm = _parse_pdf_cmap(raw)
                if cm:
                    obj_cmaps[oid] = cm

    # Map font object IDs to their ToUnicode CMap
    font_obj_cmaps = {}
    for oid, body in objs.items():
        tu = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", body)
        if tu and tu.group(1).decode("ascii", "ignore") in obj_cmaps:
            font_obj_cmaps[oid] = obj_cmaps[tu.group(1).decode("ascii", "ignore")]

    # Map font resource aliases (/F1, /F2, /TT1, ...) to their CMaps
    font_name_cmaps = {}
    for body in objs.values():
        if b"/Font" not in body:
            continue
        for fname, fid in re.findall(rb"/([A-Za-z0-9_.\-]+)\s+(\d+)\s+\d+\s+R", body):
            fid_s = fid.decode("ascii", "ignore")
            if fid_s in font_obj_cmaps:
                font_name_cmaps.setdefault(fname.decode("latin-1", "ignore"), font_obj_cmaps[fid_s])

    streams = []
    cmaps = []
    for m in re.finditer(rb"stream(?:\r\n|\n|\r)(.*?)(?:\r\n|\n|\r)?endstream", data, re.S):
        raw = _decompress_pdf_stream(m.group(1))
        if b"beginbfchar" in raw or b"beginbfrange" in raw:
            cm = _parse_pdf_cmap(raw)
            if cm:
                cmaps.append(cm)
        streams.append(raw)

    # First-seen mapping per code as fallback for unlinked streams
    cmap = {}
    for cm in cmaps:
        for k, v in cm.items():
            cmap.setdefault(k, v)

    chunks = []
    for raw in streams:
        if b"BT" not in raw and b"Tj" not in raw and b"TJ" not in raw:
            continue
        t = _extract_stream_text(raw, cmap, font_name_cmaps)
        if t.strip():
            chunks.append(t)

    out = _clean_pdf_text("\n".join(chunks))
    return out[:most]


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


def build_messages(mode, question, ctx=None, screen_text="", history=None, image_b64=""):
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
    q_text = guide.private((question or "").strip())[:3500]
    if image_b64:
        msgs.append({
            "role": "user",
            "content": [
                {"type": "text", "text": q_text},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
            ],
        })
    else:
        msgs.append({"role": "user", "content": q_text})
    return msgs


def ask(router, providers, mode, question, ctx=None, screen_text="", history=None,
        provider="", model="", image_b64="", limit=22):
    """Call Arvox's AI router (or a chosen provider+model first, with fast automatic fallback).
    If image_b64 is given, tries sending the screenshot image first, then falls back to text-only."""
    if not router or not providers:
        raise Problem("Add an AI key first on Set up or Providers.", "bad")
    if mode == "Code" and not screen_text and not image_b64:
        screen_text = read_screen_context()
    q = (question or "").strip()
    if not q:
        if mode == "Mock":
            q = "Start a mock interview based on my resume and target role."
        elif image_b64 or (mode == "Code" and screen_text):
            q = "Read the question or problem shown in the screenshot and answer it directly."
        elif mode == "Follow-up":
            q = "Give 2-3 smart follow-ups or deeper details for the last answer."
        else:
            raise Problem("Type or speak a question first.", "bad")

    order = list(providers)
    if provider and provider in order:
        order = [provider] + [p for p in order if p != provider]
    elif provider:
        order = [provider] + order

    msg_attempts = [build_messages(mode, q, ctx=ctx, screen_text=screen_text, history=history, image_b64=image_b64)]
    if image_b64:
        msg_attempts.append(build_messages(mode, q, ctx=ctx, screen_text=screen_text, history=history, image_b64=""))

    # Try explicitly selected provider/model first (works for both core & Agents providers).
    errors = []
    for msgs in msg_attempts:
        if provider and model and model != "Auto (fastest)":
            key, url = _provider_key(router, provider), _provider_url(router, provider)
            if url and (key or provider in ("Ollama", "LM Studio", "FreeLLMAPI")):
                try:
                    text = chat(url, key, model, msgs, min(limit, 14), provider).strip()
                    if text:
                        return clean_answer(text, mode), provider, model
                except Exception as e:
                    errors.append(f"{provider}/{model}: {e}")

        def work(p_name, url, key, m_name, how, left, _m=msgs):
            return chat(url, key, m_name, _m, min(left, 16), p_name).strip()

        try:
            res = router.run("chat", order, work, limit, patience=0.9)
            if res and res[0]:
                return clean_answer(res[0], mode), res[1], res[2]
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
                        return clean_answer(text, mode), p_name, m_name
                except Exception as e:
                    errors.append(f"{p_name}/{m_name}: {e}")

    raise Problem(errors[-1] if errors else "No connected AI provider answered. Check your API key.", "bad")


def transcribe_clip(router, providers, pcm, language="English"):
    """Transcribe a 16kHz mono int16 PCM clip using Arvox's existing STT router."""
    speech_provs = [p for p in (providers or []) if p in PROVIDERS]
    if not speech_provs:
        # Fallback: check any core Arvox speech provider that has a saved key
        speech_provs = [p for p in ("Groq", "OpenAI", "Google", "NVIDIA", "FreeLLMAPI") if _provider_key(router, p)]
    if not router or not speech_provs:
        raise Problem("Add a speech key (Groq, Google or OpenAI) on Set up.", "bad")
    if not pcm or len(pcm) < 6400:
        return ""
    lang_code = "hi" if language == "Hinglish" else "en"
    raw, _, _ = router.transcribe(speech_provs, pcm, lang_code, hinglish=(language == "Hinglish"))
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


def _resample_16k(raw_bytes, src_rate):
    """Linearly resample mono int16 PCM from src_rate to 16000 Hz (stdlib only)."""
    if not raw_bytes or src_rate == 16000:
        return raw_bytes
    src = array.array("h")
    usable = len(raw_bytes) - (len(raw_bytes) % 2)
    src.frombytes(raw_bytes[:usable])
    if sys.byteorder != "little":
        src.byteswap()
    n = len(src)
    if n < 2:
        return raw_bytes
    out_n = max(1, int(n * 16000 / src_rate))
    out = array.array("h", [0] * out_n)
    step = (n - 1) / max(1, out_n - 1)
    for i in range(out_n):
        pos = i * step
        j = int(pos)
        frac = pos - j
        a = src[j]
        b = src[j + 1] if j + 1 < n else a
        out[i] = int(a + (b - a) * frac)
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def _open_mic_stream(block_ms=100):
    """Open the best available Windows mic stream (WASAPI -> default -> native rate)."""
    import sounddevice as sd
    if sys.platform == "win32":
        try:
            ctypes.windll.ole32.CoInitializeEx(None, 0)
        except Exception:
            pass
    tries = []
    if sys.platform == "win32":
        try:
            api = next(a for a in sd.query_hostapis() if a["name"] == "Windows WASAPI")
            if api["default_input_device"] >= 0:
                tries.append((16000, {"device": api["default_input_device"], "extra_settings": sd.WasapiSettings(auto_convert=True)}))
        except Exception:
            pass
    tries.append((16000, {}))
    try:
        dev = sd.query_devices(kind="input")
        native = int(dev.get("default_samplerate") or 48000)
        if native != 16000:
            tries.append((native, {}))
    except Exception:
        pass
    last_err = None
    for rate, opts in tries:
        try:
            chunk = max(256, int(rate * block_ms / 1000))
            st = sd.RawInputStream(samplerate=rate, channels=1, dtype="int16", blocksize=chunk, **opts)
            st.start()
            return st, rate, chunk
        except Exception as e:
            last_err = e
    raise Problem(f"Microphone unavailable: {last_err or 'no input device'}", "bad")


def record_until_silence(stop_event, max_seconds=14.0, silence_seconds=1.1, on_speech=None):
    """Record a single spoken utterance using adaptive noise floor + pre-roll buffer (stdlib only)."""
    stream, rate, chunk = _open_mic_stream(100)
    pre = []
    frames = []
    floor_samples = []
    floor = 80.0
    heard = False
    quiet = 0
    started = time.time()
    try:
        while not stop_event.is_set() and (time.time() - started) < max_seconds:
            data, _ = stream.read(chunk)
            raw = bytes(data)
            level = _pcm_rms(raw)
            if not heard:
                pre.append(raw)
                if len(pre) > 5:  # keep 0.5s before speech starts
                    pre.pop(0)
                if len(floor_samples) < 4:
                    floor_samples.append(level)
                    floor = max(45.0, min(600.0, sum(floor_samples) / len(floor_samples)))
                    continue
                thresh = max(95.0, floor * 2.2)
                if level >= thresh:
                    heard = True
                    frames.extend(pre)
                    frames.append(raw)
                    quiet = 0
                    if on_speech:
                        on_speech()
                else:
                    floor = max(45.0, min(600.0, floor * 0.9 + level * 0.1))
            else:
                frames.append(raw)
                thresh = max(80.0, floor * 1.8)
                if level >= thresh:
                    quiet = 0
                else:
                    quiet += 1
                    if quiet * 0.1 >= silence_seconds:
                        break
    finally:
        try:
            stream.stop()
            stream.close()
        except Exception:
            pass
    if not heard:
        return b""
    pcm = b"".join(frames)
    return _resample_16k(pcm, rate)


def record_system_until_silence(stop_event, max_seconds=14.0, silence_seconds=1.1, on_speech=None):
    """Capture interviewer audio directly from Windows output (headphones, Bluetooth, speakers) via WASAPI loopback."""
    import loopback

    stream = loopback.LoopbackStream()
    pre = []
    frames = []
    floor = 40.0
    heard = False
    quiet = 0
    started = time.time()
    try:
        while not stop_event.is_set() and (time.time() - started) < max_seconds:
            raw = stream.read_16k(80)
            if not raw:
                continue
            level = _pcm_rms(raw)
            if not heard:
                pre.append(raw)
                if len(pre) > 6:
                    pre.pop(0)
                if level >= max(75.0, floor * 2.2):
                    heard = True
                    frames.extend(pre)
                    frames.append(raw)
                    quiet = 0
                    if on_speech:
                        on_speech()
                else:
                    floor = max(25.0, min(350.0, floor * 0.92 + level * 0.08))
            else:
                frames.append(raw)
                if level >= max(60.0, floor * 1.8):
                    quiet = 0
                else:
                    quiet += 1
                    if quiet * 0.08 >= silence_seconds:
                        break
    finally:
        stream.close()
    return b"".join(frames) if heard else b""
