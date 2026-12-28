# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""The built-in agent engine: agents, skills, memory, research, briefings, schedules, data sources and channels.

It runs as a second process from Arvox's own Python, on 127.0.0.1 only, on a free port, with a new random token each time it
starts (nothing else on the PC can use it without that token). It uses the AI provider and key already set in Arvox; the key is
handed to it in memory and never written to a file. Arvox closes it when Arvox closes; Windows closes it if Arvox crashes.

Private by default: the engine's usage analytics are off, and its checks of cloud services that the user did not choose
(NVIDIA's model catalogue) are pointed at nothing, so it only talks to the provider the user picked."""
import ctypes
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE_DIR = os.path.join(os.path.dirname(HERE), "engine")
PYTHON = os.path.join(os.path.dirname(HERE), "runtime", "python.exe")


def python():
    """The real python.exe for the engine. Inside Arvox, sys.executable is Arvox.exe (it runs Python in its own process),
    and starting that again only finds Arvox already running and quits, so the engine would end without a word."""
    return PYTHON if os.path.isfile(PYTHON) else sys.executable
DATA = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox", "engine")
NOWHERE = "http://127.0.0.1:9"                                       # a port nothing listens on
BOOT = ("import os, sys; sys.path[:0] = [os.environ['ARVOX_ENGINE_DIR']]; "
        "sys.argv = ['arvox', 'serve', '--host', '127.0.0.1', '--port', os.environ['ARVOX_ENGINE_PORT'], "
        "'-e', os.environ['ARVOX_ENGINE_KIND'], '-m', os.environ['ARVOX_ENGINE_MODEL']]; "
        "from arvox_engine.cli import main; main()")
# AI providers the agents can use: (name, address ending in /v1, where to get a key, "cloud" or "local" or "arvox").
# "arvox" ones are the providers set up on Arvox's first page; their address comes from Arvox itself.
CATALOG = [
    ("Groq", "https://api.groq.com/openai/v1", "https://console.groq.com/keys", "arvox"),
    ("NVIDIA", "https://integrate.api.nvidia.com/v1", "https://build.nvidia.com/settings/api-keys", "arvox"),
    ("OpenAI", "https://api.openai.com/v1", "https://platform.openai.com/api-keys", "arvox"),
    ("FreeLLMAPI", "", "https://freellmapi.co", "arvox"),
    ("Custom", "", "", "arvox"),
    ("OpenRouter", "https://openrouter.ai/api/v1", "https://openrouter.ai/keys", "cloud"),
    ("Anthropic", "https://api.anthropic.com/v1", "https://console.anthropic.com/settings/keys", "cloud"),
    ("Mistral", "https://api.mistral.ai/v1", "https://console.mistral.ai/api-keys", "cloud"),
    ("DeepSeek", "https://api.deepseek.com/v1", "https://platform.deepseek.com/api_keys", "cloud"),
    ("xAI", "https://api.x.ai/v1", "https://console.x.ai", "cloud"),
    ("Together", "https://api.together.xyz/v1", "https://api.together.ai/settings/api-keys", "cloud"),
    ("Fireworks", "https://api.fireworks.ai/inference/v1", "https://fireworks.ai/account/api-keys", "cloud"),
    ("Cerebras", "https://api.cerebras.ai/v1", "https://cloud.cerebras.ai", "cloud"),
    ("SambaNova", "https://api.sambanova.ai/v1", "https://cloud.sambanova.ai/apis", "cloud"),
    ("Hugging Face", "https://router.huggingface.co/v1", "https://huggingface.co/settings/tokens", "cloud"),
    ("Cohere", "https://api.cohere.ai/compatibility/v1", "https://dashboard.cohere.com/api-keys", "cloud"),
    ("Moonshot", "https://api.moonshot.ai/v1", "https://platform.moonshot.ai/console/api-keys", "cloud"),
    ("Qwen (Alibaba)", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "https://modelstudio.console.alibabacloud.com", "cloud"),
    ("Hyperbolic", "https://api.hyperbolic.xyz/v1", "https://app.hyperbolic.xyz/settings", "cloud"),
    ("Nebius", "https://api.studio.nebius.com/v1", "https://studio.nebius.com/settings/api-keys", "cloud"),
    ("Ollama", "http://127.0.0.1:11434/v1", "https://ollama.com/download", "local"),
    ("LM Studio", "http://127.0.0.1:1234/v1", "https://lmstudio.ai", "local"),
    ("Jan", "http://127.0.0.1:1337/v1", "https://jan.ai", "local"),
]
INFO = {name: (url, keys, kind) for name, url, keys, kind in CATALOG}
NAMES = [c[0] for c in CATALOG]
BETTER = [r"gpt-oss-120b", r"llama-3\.3-70b", r"deepseek-chat|deepseek-v3", r"qwen.*(max|plus|72b|235b)", r"mistral-large", r"claude.*sonnet", r"grok-\d",
          r"kimi|moonshot", r"command-a|command-r-plus", r"llama-4", r"qwen", r"llama", r"mistral", r"claude", r"gpt-\d"]
NOT_CHAT = __import__("re").compile(r"whisper|transcri|tts|speech|audio|realtime|embed|rerank|guard|moderation|image|vision|ocr|dall|sora|video", __import__("re").I)


def needs_key(name): return INFO.get(name, ("", "", "cloud"))[2] == "cloud" or name in ("Groq", "NVIDIA", "OpenAI", "Custom")


def address(name, router=None):
    """Where a provider's OpenAI-style API is, ending in /v1."""
    url = INFO.get(name, ("", "", ""))[0]
    if (not url or INFO[name][2] == "arvox") and router is not None:
        try: url = router.url(name)
        except Exception: pass
    return (url or "").rstrip("/")


def best_model(ids):
    """The model to use for agents from a provider's list: a strong chat model, never speech, pictures or embeddings."""
    import re
    ids = [i for i in ids if i and not NOT_CHAT.search(i)]
    for p in BETTER:
        hit = [i for i in ids if re.search(p, i, re.I)]
        if hit: return sorted(hit, key=len)[0]
    return ids[0] if ids else ""


def list_models(name, key, router=None, timeout=12):
    """The models a provider offers with this key: proves the key works."""
    url = address(name, router)
    if not url: raise Problem(f"Set the address for {name} first")
    req = urllib.request.Request(url + "/models", headers={"Authorization": "Bearer " + key} if key else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise Problem("The key was not accepted" if e.code in (401, 403) else f"{name} answered {e.code}", "key" if e.code in (401, 403) else "http")
    except (urllib.error.URLError, TimeoutError, socket.timeout, ValueError):
        raise Problem(f"{name} is not running on this PC" if INFO.get(name, ("", "", ""))[2] == "local" else f"Could not reach {name}", "net")
    items = data.get("data", data.get("models", [])) if isinstance(data, dict) else data
    return [str(m.get("id") or m.get("name") or "") if isinstance(m, dict) else str(m) for m in items or []]


class Problem(Exception):
    def __init__(self, text, kind="engine"):
        super().__init__(text); self.kind = kind


def installed(): return os.path.isdir(os.path.join(ENGINE_DIR, "arvox_engine"))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


def config_text(host):
    """The engine's settings file: where the AI provider is. No keys in it."""
    return (f"[engine]\ndefault = \"vllm\"\n\n[engine.vllm]\nhost = {json.dumps(host)}\n\n[analytics]\nenabled = false\n\n"
            "[server]\nhost = \"127.0.0.1\"\n")


def provider_for(router, providers):
    """The first provider in the given order that has a key (or needs none) and an address ending in /v1: (name, host, key)."""
    for name in providers:
        if name not in INFO: continue
        key = router.get_key(name) or ""
        if needs_key(name) and not key: continue
        url = address(name, router)
        if not url.endswith("/v1"): continue
        return name, url[:-3], key or "local"
    raise Problem("Connect an AI provider on the Providers page first. The agents need one")


class Engine:
    def __init__(self):
        self.proc, self.port, self.token, self.job, self.provider, self.model = None, 0, "", None, "", ""
        self.lock = threading.Lock(); self.started = 0.0; self.log = None; self.args = None

    def note(self, text):
        """A line from Arvox itself in arvox-notes.log, so it is known why the engine stopped or started again."""
        try:
            os.makedirs(DATA, exist_ok=True)
            # its own file: on Windows the engine keeps writing engine.log from where it was, over any line added beside it
            with open(os.path.join(DATA, "arvox-notes.log"), "a", encoding="utf-8") as f: f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + text + "\n")
        except OSError: pass

    # ------------------------------------------------------------ start and stop
    def running(self): return bool(self.proc and self.proc.poll() is None)

    def start(self, router, providers, model, wait=60):
        """model: a model name, or a function that gives the chat model for a provider."""
        """Starts the engine (once) and waits until it answers. Returns its address."""
        with self.lock:
            if self.running(): return self.base()
            if not installed(): raise Problem("The agent engine is not part of this Arvox")
            self.args = (router, providers, model)                               # to start it again if it stops answering
            name, host, key = provider_for(router, providers)
            if callable(model): model = model(name)
            self.model = model
            os.makedirs(DATA, exist_ok=True)
            cfg = os.path.join(DATA, "config.toml")
            with open(cfg, "w", encoding="utf-8") as f: f.write(config_text(host))
            self.port, self.token, self.provider = free_port(), secrets.token_urlsafe(32), name
            env = {k: v for k, v in os.environ.items() if not k.upper().endswith(("_API_KEY", "_TOKEN"))}   # no other keys leak in
            env.update(ARVOX_ENGINE_DIR=ENGINE_DIR, ARVOX_ENGINE_PORT=str(self.port), ARVOX_ENGINE_KIND="vllm", ARVOX_ENGINE_MODEL=model,
                       ARVOX_ENGINE_HOME=DATA, ARVOX_ENGINE_CONFIG=cfg, ARVOX_ENGINE_API_KEY=self.token,
                       VLLM_HOST=host, VLLM_API_KEY=key, NIM_HOST=NOWHERE,
                       DO_NOT_TRACK="1", HF_HUB_DISABLE_TELEMETRY="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
            self.log = open(os.path.join(DATA, "engine.log"), "ab")
            flags = 0x08000000 if os.name == "nt" else 0                  # CREATE_NO_WINDOW
            self.proc = subprocess.Popen([python(), "-I", "-c", BOOT], env=env, cwd=DATA, stdout=self.log, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, creationflags=flags)
            self.started = time.time(); self.tie(); self.note(f"started the engine (process {self.proc.pid}, port {self.port}, {name})")
        end = time.time() + wait
        while time.time() < end:
            if not self.running():
                code = self.proc.poll() if self.proc else None
                self.note(f"the engine ended while starting, exit code {code}")
                raise Problem(f"The agent engine stopped while starting (code {code}). The last lines are in {os.path.join(DATA, 'engine.log')}")
            try:
                if self.call("GET", "/health", None, 2, again=False) is not None: return self.base()          # not answering yet is normal here
            except Exception: pass
            time.sleep(.4)
        self.stop(); raise Problem("The agent engine did not start in time")

    def tie(self):
        """Windows closes the engine when Arvox closes or crashes (a job object that kills its processes when closed)."""
        if os.name != "nt" or not self.proc: return
        try:
            k = ctypes.WinDLL("kernel32"); k.CreateJobObjectW.restype = ctypes.c_void_p
            job = k.CreateJobObjectW(None, None)

            class Limits(ctypes.Structure):
                _fields_ = [("a", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32), ("rest", ctypes.c_byte * 124)]
            info = Limits(); info.flags = 0x2000                             # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(info), ctypes.sizeof(info))
            k.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(int(self.proc._handle)))
            self.job = job
        except Exception: self.job = None

    def stop(self, why="asked"):
        with self.lock:
            p, self.proc = self.proc, None
            if p and p.poll() is None: self.note(f"Arvox stopped the engine (process {p.pid}): {why}")
            if p and p.poll() is None:
                p.terminate()
                try: p.wait(5)
                except subprocess.TimeoutExpired: p.kill()
            if self.log: self.log.close(); self.log = None
        try: relay.stop()
        except NameError: pass

    # ------------------------------------------------------------ talking to it
    def base(self): return f"http://127.0.0.1:{self.port}"

    def call(self, method, path, body=None, timeout=60, again=True):
        if not self.running() and again and self.args: self.heal("it was not running")
        if not self.running(): raise Problem("The agent engine is not running")
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base() + path, data=data, method=method,
                                     headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return json.loads(raw) if raw[:1] in (b"{", b"[") else raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            try: detail = json.loads(e.read()).get("detail")
            except Exception: detail = ""
            raise Problem(f"The agent engine said: {detail or e.reason} ({e.code})", "http")
        except (urllib.error.URLError, TimeoutError, socket.timeout) as e:
            refused = isinstance(getattr(e, "reason", e), ConnectionError) or "refused" in str(e).lower() or "10061" in str(e)
            if refused and again and self.args:
                self.heal(f"nothing answered on port {self.port}")                # it ended or stopped listening: start it again and ask once more
                return self.call(method, path, body, timeout, again=False)
            raise Problem(f"The agent engine did not answer ({getattr(e, 'reason', e)})", "net")

    def heal(self, why):
        p = self.proc; code = p.poll() if p else None
        self.note(f"the engine stopped answering ({why}); its process {'ended with exit code ' + str(code) if p and code is not None else 'was still there'}; starting it again")
        if p and code is None: self.stop("it stopped answering")
        else:
            with self.lock: self.proc = None
        self.start(*self.args, wait=180)

    def events(self, path, body, timeout=300):
        """A streamed answer (text/event-stream): every JSON event, in order."""
        if not self.running(): raise Problem("The agent engine is not running")
        req = urllib.request.Request(self.base() + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json", "Accept": "text/event-stream"})
        out = []
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                for line in r:
                    line = line.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"): continue
                    data = line[5:].strip()
                    if data == "[DONE]": break
                    try: ev = json.loads(data)
                    except ValueError: continue
                    out.append(ev)
                    if isinstance(ev, dict) and ev.get("type") == "done": break
        except urllib.error.HTTPError as e: raise Problem(f"The agent engine said: {e.reason} ({e.code})", "http")
        except (urllib.error.URLError, TimeoutError, socket.timeout) as e: raise Problem(f"The agent engine did not answer ({getattr(e, 'reason', e)})", "net")
        return out

    def get(self, path, timeout=30): return self.call("GET", path, None, timeout)
    def post(self, path, body=None, timeout=120): return self.call("POST", path, body or {}, timeout)

    def chat(self, messages, model, timeout=180):
        """One answer from the engine's chat (its default agent, with its tools and memory)."""
        out = self.post("/v1/chat/completions", {"model": model, "messages": messages}, timeout)
        try: return out["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError): raise Problem("The agent engine gave no answer")


class Relay:
    """Signing in to a data source (Google, Dropbox...) ends with the browser coming back to the engine, which cannot carry
    the engine's token. This small relay on 127.0.0.1 passes only those two sign-in addresses on, with the token added."""
    PATHS = __import__("re").compile(r"^/v1/connectors/[A-Za-z0-9_\-]+/oauth/(start|callback)(\?.*)?$")

    def __init__(self, eng): self.eng, self.server, self.port, self.results = eng, None, 0, {}

    def outcome(self, connector_id):
        """How the browser came back for this data source: None while waiting, else (ok, message)."""
        return self.results.get(connector_id)

    def start(self):
        if self.server: return self.port
        import http.server
        eng, paths, relay_self = self.eng, self.PATHS, self

        class Pass(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                if not paths.match(self.path) or not eng.running(): self.send_error(404); return
                req = urllib.request.Request(eng.base() + self.path, headers={"Authorization": "Bearer " + eng.token, "Host": self.headers.get("Host", "")})
                opener = urllib.request.build_opener(NoRedirect)
                try: r = opener.open(req, timeout=60); code, headers, body = r.status, r.headers, r.read()
                except urllib.error.HTTPError as e: code, headers, body = e.code, e.headers, e.read()
                m = paths.match(self.path)
                if m.group(1) == "callback":                                        # remember how it ended, for the Authorize screen
                    from urllib.parse import parse_qs, urlsplit
                    cid = self.path.split("/")[3]; q = parse_qs(urlsplit(self.path).query)
                    if q.get("error"):
                        relay_self.results[cid] = (False, "The app said: " + " ".join(q.get("error_description") or q["error"]).replace("_", " "))
                    elif code >= 400:
                        text = __import__("re").sub(r"<[^>]+>|\s+", " ", body.decode("utf-8", "replace")).strip()
                        relay_self.results[cid] = (False, f"The connection could not be finished ({code}): {text[:200]}")
                    else: relay_self.results[cid] = (True, "")
                self.send_response(code)
                for k in ("Content-Type", "Location"):
                    if headers.get(k): self.send_header(k, headers.get(k))
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pass); self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self.port

    def stop(self):
        if self.server: self.server.shutdown(); self.server.server_close(); self.server = None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None


engine = Engine()
relay = Relay(engine)


def oauth_url(connector_id):
    """Where the browser must go to sign in to a data source. The way back comes through the relay."""
    port = relay.start(); relay.results.pop(connector_id, None)
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/connectors/{connector_id}/oauth/start")
    try: r = urllib.request.build_opener(NoRedirect).open(req, timeout=30); loc, body = r.headers.get("Location"), r.read()
    except urllib.error.HTTPError as e:
        loc, body = e.headers.get("Location"), e.read()
        if not loc:
            try: detail = json.loads(body).get("detail")
            except Exception: detail = ""
            raise Problem(detail or f"Could not start signing in ({e.code})", "http")
    if not loc: raise Problem("The data source gave no sign-in page")
    return loc


Engine.oauth_url = lambda self, cid: oauth_url(cid)
