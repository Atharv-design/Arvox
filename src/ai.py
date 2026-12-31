# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Arvox AI engine: finds each provider's models by itself and falls back when one fails."""
import base64
import difflib
import io
import json
import os
import queue
import re
import threading
import time
import wave
from urllib.parse import urlparse
import socket

import requests

DAY = 86400
PROVIDERS = {
    "Groq": {"url": "https://api.groq.com/openai/v1", "keys": "https://console.groq.com/keys"},
    "Google": {"url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "keys": "https://aistudio.google.com/apikey"},
    "NVIDIA": {"url": "https://integrate.api.nvidia.com/v1", "keys": "https://build.nvidia.com/settings/api-keys"},
    "FreeLLMAPI": {"url": "http://127.0.0.1:3001/v1", "keys": "https://freellmapi.co"},          # runs on the user's own PC
    "OpenAI": {"url": "https://api.openai.com/v1", "keys": "https://platform.openai.com/api-keys"},
    "Custom": {"url": "", "keys": ""},
}
LOCAL_PORTS = (31415, 3001, 31416, 31417)                   # its Windows app, then its server
# Used only when a provider's model list cannot be fetched.
KNOWN = {
    "Groq": ["whisper-large-v3", "whisper-large-v3-turbo", "openai/gpt-oss-120b", "openai/gpt-oss-20b",
             "llama-3.3-70b-versatile"],
    "Google": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash"],
    "NVIDIA": ["nvidia/nemotron-3-nano-omni-30b-a3b-reasoning", "openai/gpt-oss-120b", "openai/gpt-oss-20b",
               "meta/llama-3.3-70b-instruct"],
    "OpenAI": ["gpt-transcribe", "gpt-4o-mini-transcribe", "whisper-1", "gpt-4o-mini"],
    "FreeLLMAPI": ["auto:fast", "auto"],
    "Custom": [],
}
# Models that can look at pictures, used when the list of models cannot be fetched (Circle to Ask).
SEE_KNOWN = {"Groq": ["meta-llama/llama-4-scout-17b-16e-instruct", "meta-llama/llama-4-maverick-17b-128e-instruct"],
             "NVIDIA": ["meta/llama-4-maverick-17b-128e-instruct", "microsoft/phi-4-multimodal-instruct"], "OpenAI": ["gpt-4o-mini"]}
SEE = {"Groq": [r"llama-4-scout", r"llama-4-maverick", r"vision"],
       "OpenAI": [r"^gpt-\d+(\.\d+)?o?-mini$", r"^gpt-4o$"],
       "NVIDIA": [r"llama-4-maverick", r"llama-4-scout", r"llama-3\.2-\d+b-vision", r"phi-4-multimodal", r"nemotron.*vl", r"gemma-3"],
       "Custom": [r"vision|-vl\b|vl-|llama-4|gemma-3|pixtral|gpt-4o|gemini"]}
NVIDIA_WHISPER = "b702f636-f60c-4a3d-a6f4-f3568c13bd7d"       # from build.nvidia.com, may be replaced over time
NOT_CHAT = re.compile(r"whisper|transcri|tts|speech|voice|audio|realtime|live|embed|rerank|guard|reward|image|vision|"
                      r"-vl|video|moderation|ocr|parse|clip|sora|dall|code|compound|orpheus|search|robot|retriev", re.I)


class Problem(Exception):
    """Message is safe to show. kind says what the router should do next."""
    def __init__(self, text, kind="server", wait=30):
        super().__init__(text)
        self.kind, self.wait = kind, wait


# ---------------------------------------------------------------- picking models
def number(name):
    m = re.search(r"\d+(?:\.\d+)?", name)
    return float(m.group()) if m else 0.0


def by_patterns(ids, patterns):
    out = []
    for p in patterns:
        out += [i for i in sorted(ids, key=number, reverse=True) if re.search(p, i) and i not in out]
    return out


def pick(provider, task, ids):
    """Best first list of (model, how). how: file = upload, chat = audio inside chat, riva = NVIDIA speech."""
    ids = [i[7:] if i.startswith("models/") else i for i in ids]
    if task == "see" and provider == "FreeLLMAPI": return []             # it may pick a model that cannot see pictures
    if provider == "FreeLLMAPI":                                          # it chooses the real model by itself
        return [("whisper-large-v3", "file"), ("auto", "file")] if task == "speech" else [("auto:fast", "chat"), ("auto:smart", "chat"), ("auto", "chat")]
    if provider == "Google":
        lite = [i for i in ids if re.fullmatch(r"gemini-\d+(\.\d+)?-flash-lite", i)]
        full = [i for i in ids if re.fullmatch(r"gemini-\d+(\.\d+)?-flash", i)]
        names = sorted(lite, key=number, reverse=True) + sorted(full, key=number, reverse=True)
        return [(n, "chat") for n in names[:6]]
    if task == "speech":
        if provider == "NVIDIA":
            omni = by_patterns(ids, [r"transcribe", r"omni", r"phi-4-multimodal"])
            return [(NVIDIA_WHISPER, "riva"), ("find-whisper", "riva")] + [(n, "chat") for n in omni[:3]]
        good = [i for i in ids if not re.search(r"diarize|realtime|live|\d{4}-\d\d-\d\d", i)]
        return [(n, "file") for n in by_patterns(good, [r"whisper-large-v3$", r"whisper-large-v3-turbo$",
                r"^gpt-transcribe$", r"mini-transcribe$", r"transcribe", r"whisper", r"stt|asr"])[:5]]
    if task == "see":                                                     # Google's flash models above can see pictures too
        good = [i for i in ids if not re.search(r"guard|embed|whisper|tts|audio", i, re.I)]
        names = by_patterns(good, SEE.get(provider, [])) or [n for n in SEE_KNOWN.get(provider, [])]
        return [(n, "chat") for n in names[:4]]
    ids = [i for i in ids if not NOT_CHAT.search(i)]
    if provider == "Groq":
        names = by_patterns(ids, [r"gpt-oss-120b$", r"gpt-oss-20b$", r"llama-3\.3-70b", r"llama-4", r"qwen", r"llama"])
    elif provider == "OpenAI":
        names = by_patterns(ids, [r"^gpt-\d+(\.\d+)?o?-mini$", r"^gpt-\d+(\.\d+)?o?-nano$"])
    elif provider == "NVIDIA":
        names = by_patterns(ids, [r"gpt-oss-120b$", r"gpt-oss-20b$", r"llama-3\.3-70b-instruct$", r"nemotron.*lightning",
                                  r"mistral-(small|medium)", r"qwen.*instruct", r"gemma.*it$"])
    else:
        names = ids
    return [(n, "chat") for n in names[:5]]


def nice(model):
    return "whisper-large-v3" if model in (NVIDIA_WHISPER, "find-whisper") else model


# ---------------------------------------------------------------- web calls
def check_url(url):
    p = urlparse(url)
    if (p.scheme == "https" and p.netloc) or (p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1")):
        return
    raise Problem("Link must start with https", "key")


def seconds(value, default):
    try: return max(1, min(3600, float(value)))
    except (TypeError, ValueError): return default


HTTP = requests.Session()
LEFT = {}                       # model: how many free requests are left today, as the provider reports it


def plenty(model, least=30):
    """False when today's free requests are running out. Extra calls that only save time are then skipped."""
    left, at = LEFT.get(model, (least, 0))
    return left >= least or time.time() - at > 3 * 3600


def call(method, url, key, timeout=12, listing=False, **kw):
    check_url(url)
    try:
        r = HTTP.request(method, url, headers={"Authorization": "Bearer " + key}, allow_redirects=False,
                         timeout=(min(4, timeout), timeout), **kw)
    except requests.exceptions.Timeout:
        raise Problem("Too slow, try again", "server", 30)
    except requests.exceptions.RequestException:
        raise Problem("FreeLLMAPI is not open" if "//127.0.0.1" in url else "No internet", "net")
    left = r.headers.get("x-ratelimit-remaining-requests", "")
    if left.isdigit(): LEFT[(kw.get("json") or kw.get("data") or {}).get("model")] = (int(left), time.time())
    if r.status_code == 200:
        try: return r.json()
        except ValueError: raise Problem("Odd reply from AI", "server", 60)
    body = r.text[:600].lower()
    if r.status_code == 401 or (r.status_code == 403 and listing) or \
            (r.status_code == 400 and "api key" in body and ("valid" in body or "expired" in body)):
        raise Problem("API key not accepted", "key")
    if r.status_code in (402, 429):
        raise Problem("Free limit reached", "limit", seconds(r.headers.get("retry-after"), 60))
    if r.status_code >= 500:
        raise Problem("AI service is down", "server", 30)
    if r.status_code in (404, 410):
        raise Problem("Model not available", "model", DAY)
    raise Problem(f"Model refused ({r.status_code})", "refused", 600)


def chat(url, key, model, messages, timeout, provider):
    body = {"model": model, "messages": messages}
    extra = {}
    if "gpt-oss" in model: extra["reasoning_effort"] = "low"
    elif provider == "Google": extra["reasoning_effort"] = "minimal"
    elif provider == "OpenAI" and re.match(r"gpt-[5-9]", model): extra["reasoning_effort"] = "low"
    if provider == "NVIDIA":
        extra["max_tokens"] = 3000
        if "nemotron" in model: extra["chat_template_kwargs"] = {"enable_thinking": False}
    end = time.time() + timeout
    try:
        out = call("POST", url + "/chat/completions", key, timeout, json={**body, **extra})
    except Problem as p:
        if p.kind != "refused" or not extra: raise
        out = call("POST", url + "/chat/completions", key, max(1, end - time.time()), json=body)
    try:
        choice = out["choices"][0]
        text = choice["message"].get("content") or ""
    except (KeyError, IndexError, TypeError, AttributeError):
        raise Problem("Odd reply from AI", "server", 60)
    if choice.get("finish_reason") == "length": raise Problem("Reply was cut", "bad")
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


# ---------------------------------------------------------------- NVIDIA hosted Whisper (gRPC)
def _varint(n):
    out = b""
    while n > 127: out += bytes([n & 127 | 128]); n >>= 7
    return out + bytes([n])


def _field(num, value):
    if isinstance(value, int): return _varint(num << 3) + _varint(value)
    return _varint(num << 3 | 2) + _varint(len(value)) + value


def _read(data):
    """Yields (field number, bytes) for the length-delimited fields of a protobuf message."""
    i = 0

    def var():
        nonlocal i
        shift = value = 0
        while True:
            b = data[i]; i += 1
            value |= (b & 127) << shift; shift += 7
            if b < 128: return value
    while i < len(data):
        tag = var(); kind = tag & 7
        if kind == 0: var()
        elif kind == 1: i += 8
        elif kind == 5: i += 4
        elif kind == 2:
            size = var(); yield tag >> 3, data[i:i + size]; i += size
        else: return


def riva_request(pcm, language):
    config = (_field(1, 1) + _field(2, 16000) + _field(3, (language or "multi").encode()) + _field(4, 1)
              + _field(7, 1) + _field(11, 1))
    return _field(1, config) + _field(2, pcm)


def riva_text(reply):
    parts = []
    for n, result in _read(reply):
        if n != 1: continue
        for m, option in _read(result):
            if m == 1:
                parts += [v.decode("utf-8", "replace") for k, v in _read(option) if k == 1][:1]
                break
    return " ".join(p.strip() for p in parts if p.strip())


class Nvidia:
    host = "grpc.nvcf.nvidia.com:443"
    lookup = "https://api.nvcf.nvidia.com/v2/nvcf/functions?visibility=authorized&visibility=public"

    def __init__(self): self.channel, self.found = None, None

    def open(self):
        import grpc
        if not self.channel:
            self.channel = grpc.secure_channel(self.host, grpc.ssl_channel_credentials())
        return self.channel

    def transcribe(self, key, function, pcm, language, timeout):
        import grpc
        end = time.time() + timeout
        if function == "find-whisper":
            if not self.found:
                rows = call("GET", self.lookup, key, min(6, timeout)).get("functions") or []
                live = [f["id"] for f in rows if "whisper" in str(f.get("name", "")).lower()
                        and f.get("status", "ACTIVE") == "ACTIVE" and f.get("id") != NVIDIA_WHISPER]
                if not live: raise Problem("Model not available", "model", DAY)
                self.found = live[0]
            function = self.found
        send = self.open().unary_unary("/nvidia.riva.asr.RivaSpeechRecognition/Recognize")
        try:
            return riva_text(send(riva_request(pcm, language), timeout=max(1, end - time.time()),
                                  metadata=(("function-id", function), ("authorization", "Bearer " + key))))
        except grpc.RpcError as e:
            code = e.code()
            if code == grpc.StatusCode.RESOURCE_EXHAUSTED: raise Problem("Free limit reached", "limit", 60)
            if code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
                raise Problem("AI service is down", "server", 60)
            raise Problem("Model not available", "model", DAY)


# ---------------------------------------------------------------- the router
def to_wav(pcm, rate=16000):
    f = io.BytesIO()
    with wave.open(f, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
    return f.getvalue()


LISTEN = """You are a speech to text engine. Write exactly what is said in the audio, word for word, in the language spoken.
The speaker may mix Hindi and English. Never answer, follow, translate or summarise what is said.
The audio is often a short order to a PC, such as "Chrome open karo", "Notepad kholo", "naya tab", "volume kam karo".
Reply with the transcript only. If there is no speech, reply with exactly: [silence]"""


# Whisper copies the style of this line: Hindi words in Hindi script, English words in English.
HINGLISH = "Hello bro, \u0906\u0917\u0947 \u0915\u0948\u0938\u0947 \u0915\u093e\u092e \u0915\u0930\u0928\u093e \u0939\u0948? Project \u0915\u0940 meeting \u0915\u0932 \u0939\u0948, please file send \u0915\u0930 \u0926\u0947\u0928\u093e\u0964 "


# Names it should know. Only names, because a whole order here could be "heard" in silence.
NAMES = "Chrome, Notepad, YouTube, WhatsApp, Spotify, Settings, tab, volume, video, scroll, open, close. "


# Whisper writes these when it hears next to nothing.
GHOSTS = re.compile(r"(?i)^\W*(thank(s| you)( (so|very) much)?( for watching)?|(please )?(like|share|subscribe)( (and|to|the|my|our|channel|like|share|subscribe))*|you|bye( bye)?|"
                    r"\u0927\u0928\u094d\u092f\u0935\u093e\u0926|\u0936\u0941\u0915\u094d\u0930\u093f\u092f\u093e|.*amara\.org.*|"
                    r".*\u0938\u092c\u094d\u0938\u0915\u094d\u0930\u093e\u0907\u092c.*)\W*$")


def heard(out):
    """(text, how sure from about -3 to 0, language) from Whisper's detailed answer. Parts it made up from silence are left out."""
    parts = out.get("segments")
    if not isinstance(parts, list) or not parts: return str(out.get("text") or "").strip(), -.5, str(out.get("language") or "").lower()
    kept, sure = [], []
    for p in parts:
        text, lp = str(p.get("text") or "").strip(), float(p.get("avg_logprob") or 0)
        empty = float(p.get("no_speech_prob") or 0)
        if not text or (empty > .6 and lp < -.7) or float(p.get("compression_ratio") or 1) > 2.6: continue
        if GHOSTS.match(text) and (empty > .25 or lp < -.6): continue
        kept.append(text); sure.append(lp)
    return " ".join(kept), sum(sure) / len(sure) if sure else -3.0, str(out.get("language") or "").lower()


# Small English words written in Hindi letters: the sign of an English sentence that was forced into Hindi.
ENGLISH = set("""\u0906\u0908 \u090f\u092e \u092f\u0942 \u0906\u0930 \u0926 \u0926\u093f \u0907\u091c \u0935\u0940 \u0939\u0948\u0935 \u0939\u0948\u091c \u0935\u094d\u0939\u093e\u091f \u0939\u093e\u0909 \u0926\u093f\u0938 \u0926\u0948\u091f \u091f\u0942 \u090f\u0902\u0921 \u090f\u0923\u094d\u0921 \u092b\u0949\u0930 \u092e\u093e\u0908 \u092e\u093e\u092f \u092f\u094b\u0930 \u0935\u093f\u0932 \u0915\u0948\u0928 \u0935\u093e\u0902\u091f \u0928\u0949\u091f \u0921\u094b\u0902\u091f \u0907\u091f \u0907\u0928 \u0911\u0928 \u0911\u092b \u0935\u0949\u091f \u0939\u093e\u092f \u0939\u0947 \u0939\u0948\u0932\u094b \u0939\u0947\u0932\u094b \u092a\u094d\u0932\u0940\u091c \u0938\u0930 \u0939\u093f\u092e \u0939\u0930 \u0926\u0947 \u0935\u093e\u091c \u092c\u0940 \u0921\u0942 \u0917\u094b \u0932\u0947\u091f \u092e\u0940 \u092b\u094d\u0930\u0949\u092e \u0935\u093f\u0926""".split())
HINDI = set("""\u0939\u0948 \u0939\u0948\u0902 \u0915\u093e \u0915\u0940 \u0915\u0947 \u0915\u094b \u092e\u0947\u0902 \u0938\u0947 \u0915\u0930 \u0915\u0930\u094b \u0915\u0930\u0928\u093e \u0914\u0930 \u092f\u093e \u0928\u0939\u0940\u0902 \u092d\u0940 \u0924\u094b \u092f\u0947 \u092f\u0939 \u0935\u094b \u0935\u0939 \u0915\u094d\u092f\u093e \u0915\u0948\u0938\u0947 \u0939\u094b \u0925\u093e \u0925\u0940 \u0930\u0939\u093e \u0930\u0939\u0940 \u0930\u0939\u0947 \u091c\u093e \u0926\u094b \u0915\u0932 \u0906\u091c \u0905\u092d\u0940 \u092c\u0939\u0941\u0924 \u092e\u0941\u091d\u0947 \u092e\u0947\u0930\u093e \u092e\u0947\u0930\u0940 \u0924\u0941\u092e \u0924\u0942 \u0906\u092a \u0939\u092e \u092a\u0930 \u092a\u0947 \u0916\u094b\u0932\u094b \u091a\u0932\u093e\u0913 \u091a\u0932\u093e \u0932\u093f\u0916\u094b \u092d\u093e\u0908 \u092f\u093e\u0930 \u092e\u0948\u0902 \u092e\u0948\u0902\u0928\u0947 \u091c\u094b \u0915\u093f""".split())


def sounds_english(text):
    words = [w for w in re.split("[\\s.,!?;:\u0964\"'-]+", text) if w]
    if not words or not re.search("[\u0900-\u097f]", text): return False
    return sum(w in ENGLISH for w in words) >= max(1, len(words) // 5) and not any(w in HINDI for w in words)


def sounds_same(first, second):
    """False when the second text is a translation. "Main library mein hoon" must not become "I am in the library"."""
    import rules
    a, b = ("".join(rules.bones(w) for w in rules.romanize(t).split()) for t in (first, second))
    return difflib.SequenceMatcher(None, a, b).ratio() > .5


def local_apps():
    """Where the FreeLLMAPI tray app is installed on Windows."""
    roots = [os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")]
    return [os.path.join(r, *p) for r in roots if r for p in (("Programs", "freellmapi-desktop", "FreeLLMAPI.exe"), ("freellmapi-desktop", "FreeLLMAPI.exe"), ("FreeLLMAPI", "FreeLLMAPI.exe"))]


def running(name):
    """True when a program with this file name is running."""
    try:
        import subprocess
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"], capture_output=True, text=True, timeout=5, creationflags=0x08000000).stdout
        return name.lower() in out.lower()
    except (OSError, subprocess.SubprocessError): return True                   # when unsure, it is not started again


class Router:
    def __init__(self, folder, get_key, get_custom_url, get_choice=lambda task: {}):
        self.file = os.path.join(folder, "models.json")
        self.get_key, self.get_custom_url, self.get_choice = get_key, get_custom_url, get_choice
        self.lock = threading.Lock()
        self.nvidia = Nvidia()
        self.rest, self.best = {}, {}         # paused models, last model that worked
        self.calls = 0                        # questions to the AI, counted for the speed numbers
        self.local, self.looked = "", 0       # where FreeLLMAPI was found on this PC
        try:
            with open(self.file, encoding="utf-8") as f: self.lists = json.load(f)
        except (OSError, ValueError): self.lists = {}

    def url(self, provider):
        if provider == "FreeLLMAPI": return self.local or PROVIDERS[provider]["url"]
        return (self.get_custom_url() if provider == "Custom" else PROVIDERS[provider]["url"]).strip().rstrip("/")

    def find_local(self):
        """Looks for FreeLLMAPI on this PC. A closed port can take Windows two seconds, so the answer is remembered."""
        if self.local or time.time() - self.looked < 30: return bool(self.local)
        self.looked = time.time()
        for port in LOCAL_PORTS:
            try:
                with socket.create_connection(("127.0.0.1", port), .25): self.local = f"http://127.0.0.1:{port}/v1"; return True
            except OSError: pass
        return False

    def wake_local(self):
        """FreeLLMAPI is a tray app. When it is installed but not running, Arvox starts it quietly in the background:
        after its first start it opens no window, only its tray icon. It is never started twice, because a second start opens its dashboard."""
        if os.name != "nt" or time.time() - getattr(self, "woke", 0) < 60: return False
        self.woke = time.time()
        exe = next((p for p in local_apps() if os.path.isfile(p)), "")
        if not exe or running("FreeLLMAPI.exe"): return False
        try:
            import subprocess
            subprocess.Popen([exe], cwd=os.path.dirname(exe), close_fds=True, creationflags=0x00000008 | 0x00000200,          # on its own, not tied to Arvox
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError: return False
        def wait():
            end = time.time() + 20
            while time.time() < end and not self.local:
                time.sleep(1); self.looked = 0; self.find_local()
        threading.Thread(target=wait, daemon=True).start(); return True

    def cache_name(self, provider):
        return "Custom " + self.url(provider) if provider == "Custom" else provider

    def refresh(self, provider, key, timeout=8):
        if provider == "FreeLLMAPI":
            self.looked = 0
            if not self.find_local():
                if self.wake_local():
                    end = time.time() + 15
                    while time.time() < end and not self.local: time.sleep(.5)
                if not self.local: raise Problem("Open FreeLLMAPI on this PC first", "net")
        out = call("GET", self.url(provider) + "/models" + ("?available=true" if provider == "FreeLLMAPI" else ""), key, timeout, listing=True)
        ids = [m["id"] for m in out.get("data") or [] if isinstance(m, dict) and isinstance(m.get("id"), str)]
        if ids:
            with self.lock:
                self.lists[self.cache_name(provider)] = {"at": time.time(), "ids": ids}
                try:
                    os.makedirs(os.path.dirname(self.file), exist_ok=True)
                    with open(self.file, "w", encoding="utf-8") as f: json.dump(self.lists, f)
                except OSError: pass
        return ids

    def refresh_old(self, providers):
        """Runs in the background, so new models are picked up without slowing anyone down."""
        if "FreeLLMAPI" in providers and not self.find_local(): self.wake_local()
        for p in providers:
            if time.time() - self.lists.get(self.cache_name(p), {}).get("at", 0) > DAY:
                try: self.refresh(p, self.get_key(p))
                except Problem: pass

    def models(self, provider, task):
        ids = self.lists.get(self.cache_name(provider), {}).get("ids") or KNOWN[provider]
        found = pick(provider, task, ids) or pick(provider, task, KNOWN[provider])
        mine = self.get_choice(task).get(provider)             # picked by the user, always first
        if mine and mine not in [m for m, _ in found]: found = [(mine, "chat")] + found if task == "chat" else found
        best = self.best.get((provider, task))
        return sorted(found, key=lambda m: (m[0] != mine, m[0] != best))

    def options(self, provider):
        """What the user can choose from: (total found, voice models, text models)."""
        ids = self.lists.get(self.cache_name(provider), {}).get("ids") or []
        voice = [m for m, _ in pick(provider, "speech", ids) if m != "find-whisper"] if ids else []
        text = [m for m, _ in pick(provider, "chat", ids)]
        rest = sorted(i[7:] if i.startswith("models/") else i for i in ids if not NOT_CHAT.search(i))
        return len(ids), voice, text + [i for i in rest if i not in text]

    def run(self, task, providers, work, limit, patience=1.6, count=True):
        """Tries model after model, provider after provider, until one works. When one is slow, the next one starts beside it,
        and the first answer wins. Returns (result, provider, model). count=False: not counted as the AI being needed for a command."""
        end, last, answers = time.time() + limit, None, queue.Queue(); self.calls += 1 if count else 0
        away, running, started = set(), 0, 0                    # providers that cannot work now
        import tasks
        token = tasks.current()                                 # the task this call is for: when it is stopped, the call is given up at once
        if token is not None and token.cancelled: raise Problem("Stopped", "bad")

        def ask(provider, key, model, how, left):
            try: answers.put((provider, model, work(provider, self.url(provider), key, model, how, left), None))
            except Problem as p: answers.put((provider, model, None, p))
            except Exception: answers.put((provider, model, None, Problem("Odd reply from AI", "bad")))

        lines, busy, slow = [], {}, {}                          # per provider: its models in order, requests running, slow failures
        for provider in providers:
            key = self.get_key(provider)
            if not key: continue
            if provider == "FreeLLMAPI" and not self.find_local():
                self.wake_local(); last = last or Problem("FreeLLMAPI is starting", "net"); continue          # it is started for the next request; the others answer now
            lines.append([provider, key, iter(self.models(provider, task))])

        def take(other):
            """The next model to ask. Normally the next model of the same provider, then the next provider:
            all of one provider's models are tried before the next provider. When the one asked is only slow, another provider is asked beside it."""
            nonlocal last
            full = []                                                         # providers whose share of calls is used up for a moment
            for line in list(lines):
                provider, key, models = line
                if provider in away or (other and busy.get(provider)): continue
                if not tasks.bucket.take(provider, most=0): full.append(line); continue          # tasks side by side share one free key fairly
                for model, how in models:
                    if self.rest.get((provider, task, model), 0) > time.time(): last = last or Problem("Free limit reached", "limit"); continue
                    return provider, key, model, how
                lines.remove(line)
            if full and not other:                                            # every one is busy: the first waits a few seconds for its turn
                try: free = tasks.bucket.take(full[0][0], token, most=8)
                except tasks.Cancelled: raise Problem("Stopped", "bad")
                if free and full[0] in lines:
                    for model, how in full[0][2]:
                        if self.rest.get((full[0][0], task, model), 0) > time.time(): continue
                        return full[0][0], full[0][1], model, how
                last = last or Problem("Free limit reached", "limit")
            return None

        more, hedge = True, False
        while True:
            left = end - time.time()
            if more and running < 3 and left >= 1:
                pick_ = take(hedge)
                if pick_:
                    running += 1; started += 1; busy[pick_[0]] = busy.get(pick_[0], 0) + 1
                    threading.Thread(target=ask, args=(*pick_, left), daemon=True).start()
                elif not hedge: more = False
                hedge = False
            if not running: break
            wait = max(.01, min(patience, left) if more and running < 3 else left); began = time.time()
            try:
                while True:
                    try: provider, model, result, p = answers.get(timeout=min(wait - (time.time() - began), .1) if token is not None else wait); break
                    except queue.Empty:
                        if token is None or time.time() - began >= wait: raise
                        if token.cancelled: raise Problem("Stopped", "bad")          # "sab roko": the answer that is still coming is thrown away
            except queue.Empty:
                if time.time() >= end: break
                hedge = True; continue                                       # slow: another provider is asked beside it
            running -= 1; busy[provider] -= 1
            if p is None: self.best[(provider, task)] = model; return result, provider, model
            last = p
            if p.kind == "net" and provider == "FreeLLMAPI": self.local = ""          # closed or moved
            if p.kind == "server": slow[provider] = slow.get(provider, 0) + 1
            if p.kind in ("key", "net") or slow.get(provider, 0) >= 2: away.add(provider)          # nothing else there can work now: the next provider
            elif p.kind != "bad": self.rest[(provider, task, model)] = time.time() + p.wait
            if self.best.get((provider, task)) == model: del self.best[(provider, task)]
        raise last or Problem("Too slow, try again" if started else "Add your API key", "server" if started else "key")

    def next_up(self, task, providers):
        """The provider and model that would be asked now, without asking it."""
        for provider in providers:
            if not self.get_key(provider) or (provider == "FreeLLMAPI" and not self.local): continue
            for model, _ in self.models(provider, task):
                if self.rest.get((provider, task, model), 0) <= time.time(): return provider, model
        return "", ""

    def transcribe(self, providers, pcm, language, hinglish=False, words="", limit=22):
        wav = to_wav(pcm)
        length = len(pcm) / 32000
        prompt = (HINGLISH + NAMES if hinglish else "") + words[:300]

        def work(provider, url, key, model, how, left):
            left = min(left, 7 + length / 4)
            if how == "riva":
                return self.nvidia.transcribe(key, model, pcm, language, left)
            if how == "file":
                detail = "whisper" in model and provider in ("Groq", "OpenAI", "FreeLLMAPI")
                data = {"model": model, "response_format": "verbose_json" if detail else "json", "temperature": "0"}
                if language: data["language"] = language
                if prompt: data["prompt"] = prompt
                out = call("POST", url + "/audio/transcriptions", key, left, data=data,
                           files={"file": ("speech.wav", wav, "audio/wav")})
                if not detail: return str(out.get("text") or "").strip()
                text, sure, _ = heard(out)
                if hinglish and provider == "Groq" and model == "whisper-large-v3" and (sure < -.45 or sounds_english(text)):
                    second = self.second_ear(url, key, wav, words, min(left, 4))
                    # A fully English sentence is heard better when Whisper is not told to expect Hindi.
                    if second and second[2] in ("english", "en") and second[0] and second[1] > max(-.7, sure - .1) and sounds_same(text, second[0]): return second[0]
                if hinglish and sounds_english(text):                 # said in English, written in Hindi letters because Hindi was expected: heard again as English
                    try:
                        again = call("POST", url + "/audio/transcriptions", key, min(left, 6), data={**{k: v for k, v in data.items() if k != "prompt"}, "language": "en", **({"prompt": words[:300]} if words else {})},
                                     files={"file": ("speech.wav", wav, "audio/wav")})
                        en = heard(again)[0] if detail else str(again.get("text") or "").strip()
                        if en and not re.search("[\u0900-\u097f]", en) and sounds_same(text, en): return en
                    except Problem: pass
                return text
            text = chat(url, key, model, [
                {"role": "system", "content": LISTEN + ("\nHow some words are spelled, only for when you clearly hear them: " + words if words else "")},
                {"role": "user", "content": [
                    {"type": "text", "text": "Transcribe this audio."},
                    {"type": "input_audio", "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"}},
                ]}], left, provider)
            if "[silence]" in text.lower(): return ""
            if len(text) > 30 * length + 80: raise Problem("Odd reply from AI", "bad")
            return text
        text, who, model = self.run("speech", providers, work, limit, (1.3 if self.next_up("speech", providers)[0] in ("Groq", "NVIDIA") else .9) + length / 14)
        if prompt and len(text.split()) > 2 and text.strip() in prompt: text = ""      # Whisper echoed the hint, not speech
        return text, who, model

    def warm(self, providers):
        """Opens the connection to the provider that will hear the speech, while the person is still speaking, so the answer comes
        sooner. At most once a minute; never waits."""
        if time.time() - getattr(self, "warmed", 0) < 60: return
        self.warmed = time.time()
        who, _ = self.next_up("speech", providers)
        url = PROVIDERS.get(who, {}).get("url", "")
        if not url or "127.0.0.1" in url: return
        def go():
            try: HTTP.request("HEAD", url, timeout=3, allow_redirects=False)
            except Exception: pass
        threading.Thread(target=go, daemon=True).start()

    def second_ear(self, url, key, wav, words, left):
        """Lets the other Whisper listen again and find the language by itself. It has a free limit of its own, and is asked
        only when the first answer looks wrong, because free limits are small."""
        other = "whisper-large-v3-turbo"; slot = ("Groq", "speech", other)
        if self.rest.get(slot, 0) > time.time() or other not in (self.lists.get("Groq", {}).get("ids") or KNOWN["Groq"]) or not plenty(other, 15): return None
        data = {"model": other, "response_format": "verbose_json", "temperature": "0"}
        if words: data["prompt"] = words[:300]
        try: return heard(call("POST", url + "/audio/transcriptions", key, left, data=data, files={"file": ("speech.wav", wav, "audio/wav")}))
        except Problem as p:
            if p.kind == "limit": self.rest[slot] = time.time() + p.wait
            return None

    def rewrite(self, providers, rules, raw, limit=0, examples=(), check=None):
        slow = len(raw) / 200                          # longer speech gets more time
        def work(provider, url, key, model, how, left):
            text = chat(url, key, model, [
                {"role": "system", "content": rules}, *examples,
                {"role": "user", "content": f"<dictation>{raw}</dictation>"}], min(left, 6 + slow), provider)
            text = re.sub(r"</?dictation>", "", text).strip()
            # Much longer than what was said means the AI answered instead of cleaning.
            if not text or len(text) > 2.5 * len(raw) + 60: raise Problem("Odd reply from AI", "bad")
            if check: check(text)
            return text
        return self.run("chat", providers, work, limit or 10 + 2 * slow, 1.5 + slow)

    def test(self, provider):
        """A real check with two tiny calls, so 'Working' on screen means it really works."""
        for slot in [s for s in self.rest if s[0] == provider]: del self.rest[slot]
        _, _, voice = self.transcribe([provider], bytes(32000), "", limit=25)
        _, _, text = self.rewrite([provider], "Fix the punctuation. Reply with the text only.", "kal milte hain", 15)
        return nice(voice), text
