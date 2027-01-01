# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""NVIDIA NOCA's computer controller as Arvox's hands, inside Arvox's own process.

NOCA (src/noca, Apache-2.0, vendored unchanged) is built here the way its own server builds it (computer_controller/core/lifespan.py),
only without FastAPI, HTTP, a port, a terminal or a virtual machine: the same scheduler, root registry, state stores, reconciler,
action coordinator and idempotent mutation service, called as plain Python. Its Windows UI Automation reader runs in NOCA's own
supervised worker process (hidden, pythonw), so a hung app is cut off and the worker replaced without freezing Arvox.

What Arvox gets from it:
- background actions through UI Automation patterns (no mouse, no keys, no window brought forward): set text, toggle, expand and
  collapse, select, slider values, increment and decrement, scrolling one list, focus;
- keyboard and mouse through NOCA's SendInput executor with its held-input ledger: a key or button that went down is always let go,
  on stop, error, deadline or exit;
- strong window identity (HWND + UI Automation RuntimeId + process start time), state-bound actions (a reading has a state_id and
  expires; an action on an old reading is refused) and an idempotency key per action (sent twice, done once);
- the secure desktop (UAC, lock screen) stops all input; password boxes are never read and, when it cannot be told, count as passwords;
- bounded reading of long documents (TextPattern), in physical pixels on every monitor (per-monitor-v2 DPI).

Arvox stays the brain and the guard: the firewall, typing rules, the Action Contract, settle/proof and the ghost pointer all run before
anything here is called. When NOCA cannot start or cannot do an action, Arvox's own way is used, exactly as before. A NOCA refusal
(stale reading, ambiguity, protected value, locked desktop) is never retried around with a riskier way.
Settings: noca_engine (default on)."""
import hashlib
import json
import logging
import os
import re
import sys
import threading
import time

on = True                                    # Settings: noca_engine. Off = Arvox's own way exactly
HERE = os.path.dirname(os.path.abspath(__file__))
NOCA = os.path.join(HERE, "noca")
PRINCIPAL = "arvox:in-process"
SCOPES = ("computer.act.semantic", "computer.act.visual", "computer.debug", "computer.observe.semantic", "computer.observe.visual")
STALE = {"state_stale", "state_expired", "state_not_found", "root_gone", "target_gone", "native_look_stale", "visual_target_stale",
         "visual_geometry_changed", "wrong_service_instance", "root_not_found"}
REFUSE = {"protected_target", "policy_refused", "target_ambiguous", "idempotency_conflict", "visual_target_occluded",
          "visual_focus_precondition_failed", "desktop_unavailable", "scope_required"}
KIND_ROLES = {"button": {"button", "split_button", "menu_item", "link", "list_item", "tab", "checkbox", "radio_button", "combobox", "push_button", "toggle_button"},
              "checkbox": {"checkbox", "radio_button", "button"}, "list": {"combobox", "list"}, "text box": {"textbox", "combobox", "document", "text", "entry", "password_field", "password_text", "edit"},
              "link": {"link", "button"}, "item": {"list_item", "tree_item", "cell", "menu_item"}, "menu item": {"menu_item", "button"},
              "option": {"radio_button", "list_item"}, "tab": {"tab"}, "tree item": {"tree_item"}, "slider": {"slider", "spinbutton", "scrollbar"}}
log = logging.getLogger("arvox.noca")


class Unsupported(Exception):
    """NOCA cannot do this one (not started, no pattern, not found uniquely): Arvox's own way is used."""


class Refused(Exception):
    """NOCA refused before acting (protected, ambiguous, locked desktop) or the result is uncertain. Never retried another way."""
    def __init__(self, text, code="", stale=False, uncertain=False):
        super().__init__(text); self.code, self.stale, self.uncertain = code, stale, uncertain


class Node:
    """One control of a NOCA reading: ref (@e12), role, name, value, states, actions, box (left, top, right, bottom, physical px)."""
    def __init__(self, n):
        from computer_controller.contracts.base import UnsetType
        get = lambda f: None if isinstance(f.value, UnsetType) else f.value
        self.ref, self.role, self.protected = n.ref, n.role, bool(n.protected)
        self.name, self.value, self.text = (get(n.name) or ""), (None if n.protected else get(n.value)), ("" if n.protected else get(n.text) or "")
        self.states, self.actions = set(n.states), {a.value for a in n.actions}
        b = n.bounds
        self.box = None if isinstance(b, UnsetType) else (round(b.x), round(b.y), round(b.x + b.width), round(b.y + b.height))

    def __repr__(self): return f"Node({self.ref} {self.role} {self.name[:30]!r} {sorted(self.actions)})"


class Reading:
    """A NOCA semantic reading of one window: it is bound to state_id, and expires."""
    def __init__(self, state, hwnd=0):
        self.state_id, self.root_id, self.hwnd = state.header.state_id, state.header.root_id, hwnd
        self.nodes = [Node(n) for n in state.outline]; self.at = time.time()
        self.expires = state.header.expires_at

    def by_ref(self, ref): return next((n for n in self.nodes if n.ref == ref), None)


class Cancel:
    """NOCA's cancellation object: cancelled when Arvox stops the job (cancel_all) or the caller's stop check says so."""
    def __init__(self, clock, stopped=None):
        self.cancellation_id = "cancel_arvox_" + os.urandom(6).hex(); self._clock, self._gen, self._stopped = clock, _gen[0], stopped

    def cancel(self): self._gen = -1

    def is_cancelled(self):
        if self._gen != _gen[0]: return True
        if self._stopped is not None:
            try: return bool(self._stopped())
            except Exception: return True
        return False

    def checkpoint(self, deadline_ns):
        if self.is_cancelled(): raise RuntimeError("request was cancelled")
        if self._clock.monotonic_ns() >= deadline_ns: raise TimeoutError("absolute request deadline exceeded")


_gen = [0]


def cancel_all():
    """Arvox stopped the job: every NOCA action in flight is cancelled; held keys and buttons are let go by NOCA's ledger."""
    _gen[0] += 1


def _worker_python():
    """The hidden Python for NOCA's worker process: runtime\\pythonw.exe next to Arvox (Arvox.exe itself would start Arvox again)."""
    if sys.platform != "win32": return None
    base = os.path.dirname(sys.executable)
    for p in (os.path.join(base, "runtime", "pythonw.exe"), os.path.join(base, "pythonw.exe"), os.path.join(os.path.dirname(getattr(sys, "_base_executable", "") or base), "pythonw.exe")):
        if os.path.isfile(p): return p
    return None


_spawn_lock = threading.Lock()


def _lifespan_tables():
    """computer_controller.core.lifespan, for its key tables. It names FastAPI only as a type, so a stand-in is used for that one import
    and taken away again (Arvox does not ship FastAPI and never loads it)."""
    import types
    if "computer_controller.core.lifespan" in sys.modules: return sys.modules["computer_controller.core.lifespan"]
    stub = None
    if "fastapi" not in sys.modules:                                        # never load the real FastAPI for a type name
        stub = types.ModuleType("fastapi"); stub.FastAPI = object; sys.modules["fastapi"] = stub
    try:
        from computer_controller.core import lifespan
        return lifespan
    finally:
        if stub is not None and sys.modules.get("fastapi") is stub: del sys.modules["fastapi"]


def _start_quietly(make):
    """Starts NOCA's worker with a stand-in __main__, so the child never runs arvox.py (or a test script) again."""
    import types
    with _spawn_lock:
        real = sys.modules.get("__main__")
        sys.modules["__main__"] = types.ModuleType("__mp_main__")
        try: return make()
        finally:
            if real is not None: sys.modules["__main__"] = real


class Runtime:
    """NOCA's computer controller objects, wired as core/lifespan.py wires them, minus FastAPI."""
    def __init__(self, handler_factory=None, visual=True, semantic=True):
        if NOCA not in sys.path: sys.path.insert(0, NOCA)
        import multiprocessing
        import platform
        import secrets
        import tempfile
        from pathlib import Path
        from computer_controller.contracts.adapters import AdapterPlatform
        from computer_controller.contracts.config import get_runtime_config
        from computer_controller.contracts.scalars import AuthContext
        from computer_controller.contracts.stores import RootLifecycle
        from computer_controller.core.artifacts import BaseArtifactStore
        from computer_controller.core.identities import identity_authority
        from computer_controller.core.idempotency import BoundedIdempotencyStore
        from computer_controller.core.physical_input import physical_input_authority, resolve_desktop_resource_key
        from computer_controller.core.resource_lifecycle import RootSchedulerLifecycle
        from computer_controller.core.resource_keys import clipboard_resource_key_for_desktop
        from computer_controller.core.root_registry import BoundedRootRegistry, SystemClock
        from computer_controller.core.reconciler import SemanticWorkerSnapshot, StrictReconciler, VisualPlanningSnapshot
        from computer_controller.core.scheduler import BoundedResourceScheduler
        from computer_controller.core.semantic import CachedSemanticReader, SemanticCursorCodec
        from computer_controller.core.semantic_worker import PipeSemanticWorkerClient, Slot0SemanticWorkerSupervisor
        from computer_controller.core.states import SemanticStateStore, VisualStateStore, semantic_state_limits, visual_state_limits
        L = _lifespan_tables()                                                 # NOCA's own key tables for the visual lane
        from computer_controller.services.root_discovery import RootDiscoveryService
        from computer_controller.services.coordinator import ActionCoordinator, VisualExecutionBinding
        from computer_controller.services.idempotency import IdempotentMutationService, idempotency_owner_lost_response
        from computer_controller.services.http_surface import Phase1HttpApplicationService
        from computer_controller.services.semantic import SemanticObservationService
        from computer_controller.services.successors import BasicSuccessorService
        from computer_controller.services.visual_capture import VisualCaptureService
        from computer_controller.services.visual_preflight import VisualPreflightService
        self.identities, self.authority = identity_authority, physical_input_authority
        config = self.config = get_runtime_config()
        clock = self.clock = SystemClock()
        ph = identity_authority.principal_hash(PRINCIPAL)
        self.auth = AuthContext(principal_id=PRINCIPAL, principal_hash=ph, scopes=list(SCOPES), token_fingerprint=hashlib.sha256(PRINCIPAL.encode()).hexdigest())
        scheduler = self.scheduler = BoundedResourceScheduler(clock=clock, physical_input=physical_input_authority,
                                                              pending_global_max=config.scheduler_pending_global_max, pending_owner_max=config.scheduler_pending_owner_max,
                                                              pending_resource_max=config.scheduler_pending_resource_max, resource_entries_max=config.scheduler_resource_entries_max)
        desktop_key = self.desktop_key = resolve_desktop_resource_key()
        if desktop_key is not None:
            scheduler.register_resource(desktop_key, identity_authority.service_instance_id)
            scheduler.register_resource(clipboard_resource_key_for_desktop(desktop_key), identity_authority.service_instance_id)
        scheduler.startup()
        visual_adapter = visual_provider = visual_platform = watch_repaint = None
        keys, aliases = frozenset(), {}
        semantic_provider = semantic_factory = None
        system = platform.system()
        if system == "Linux":
            from computer_controller.platforms.linux.semantic import LINUX_ATSPI_PROVIDER, linux_atspi_semantic_handler_factory
            semantic_provider, semantic_factory = LINUX_ATSPI_PROVIDER, linux_atspi_semantic_handler_factory
            if visual and os.environ.get("DISPLAY"):
                from computer_controller.platforms.linux.visual import LINUX_PROVIDER, LinuxVisualAdapter
                from computer_controller.platforms.linux.x11 import X11VisualNative
                visual_adapter = LinuxVisualAdapter(native=X11VisualNative(), scheduler=scheduler)
                visual_provider, visual_platform, keys, aliases = LINUX_PROVIDER, AdapterPlatform.LINUX, L._LINUX_VISUAL_KEYS, L._COMMON_VISUAL_KEY_ALIASES
        elif system == "Windows":
            from computer_controller.platforms.windows.semantic import WINDOWS_UIA_PROVIDER, windows_uia_semantic_handler_factory
            semantic_provider, semantic_factory = WINDOWS_UIA_PROVIDER, windows_uia_semantic_handler_factory
            if visual:
                from computer_controller.platforms.windows.native import WINDOWS_PROVIDER, WindowsVisualNative
                from computer_controller.platforms.windows.visual import WindowsVisualAdapter
                visual_adapter = WindowsVisualAdapter(native=WindowsVisualNative(), scheduler=scheduler)
                visual_provider, visual_platform, keys, aliases = WINDOWS_PROVIDER, AdapterPlatform.WINDOWS, L._WINDOWS_VISUAL_KEYS, L._WINDOWS_VISUAL_KEY_ALIASES
        if handler_factory is not None: semantic_factory = handler_factory
        if not semantic: semantic_factory = None
        self.semantic_provider, self.visual_provider, self.visual_adapter = semantic_provider, visual_provider, visual_adapter
        self.keys, self.aliases = keys, aliases
        root_registry = self.root_registry = BoundedRootRegistry(identities=identity_authority, clock=clock, max_entries=config.root_registry_entries_max,
                                                                 retired_ttl_ms=config.retired_root_ttl_ms, durable_grace_ms=config.durable_root_reconciliation_grace_ms,
                                                                 lifecycle_sink=RootSchedulerLifecycle(scheduler))
        self._artifacts_dir = tempfile.TemporaryDirectory(prefix=f"arvox-noca-{identity_authority.service_instance_id}-")
        artifact_store = self.artifact_store = BaseArtifactStore(root=Path(self._artifacts_dir.name), identities=identity_authority, clock=clock,
                                                                 count_max=config.visual_states_global, bytes_max=config.visual_bytes_max,
                                                                 staging_count_max=config.visual_states_global + 1, staging_bytes_max=config.visual_bytes_max * 2)

        def root_is_current(root_id, principal_hash, root_generation):
            record = root_registry.lookup(root_id, principal_hash)
            return bool(record is not None and record.lifecycle == RootLifecycle.ACTIVE and record.descriptor.root_generation == root_generation)
        visual_states = self.visual_states = VisualStateStore(service_instance_id=identity_authority.service_instance_id, clock=clock, limits=visual_state_limits(config),
                                                              root_validator=root_is_current, on_eviction=artifact_store.delete_state_artifacts)
        holder = {}
        semantic_states = self.semantic_states = SemanticStateStore(service_instance_id=identity_authority.service_instance_id, clock=clock, limits=semantic_state_limits(config),
                                                                    root_validator=root_is_current,
                                                                    release_native_look=lambda owner: holder.get("s") and holder["s"].release_native_look(owner))
        discovery = RootDiscoveryService(root_registry, identity_authority.service_instance_id, desktop_resource_key=desktop_key)
        worker = semantic_service = None
        if semantic_factory is not None:
            context = multiprocessing.get_context("spawn")                     # never fork a Qt app with threads
            exe = _worker_python()
            if exe:
                context.set_executable(exe)
            elif sys.platform == "win32":                                      # sys.executable is Arvox.exe: a spawned child would open a second Arvox
                raise RuntimeError("runtime\\pythonw.exe is missing, so NOCA's hidden worker cannot start")
            grace = config.ax_deadline_transport_grace_ms
            worker = Slot0SemanticWorkerSupervisor(
                clock=clock, pending_max=config.ax_pending_per_worker_max,
                client_factory=lambda generation: _start_quietly(lambda: PipeSemanticWorkerClient(generation=generation, clock=clock, handler_factory=semantic_factory,
                                                                                                   transport_grace_ms=grace, mp_context=context)))
            reader = CachedSemanticReader(semantic_states, SemanticCursorCodec(secrets.token_bytes(32)), identity_authority.service_instance_id)
            semantic_service = holder["s"] = SemanticObservationService(identities=identity_authority, clock=clock, scheduler=scheduler, state_store=semantic_states,
                                                                         worker=worker, reader=reader, state_ttl_ms=config.semantic_state_ttl_ms, nodes_max=config.semantic_nodes_max,
                                                                         depth_max=config.semantic_depth_max, outline_nodes_max=config.progressive_page_nodes_max)
        self.worker, self.semantic_service = worker, semantic_service
        binding = capture = None
        if visual_adapter is not None and desktop_key is not None:
            preflight = VisualPreflightService(adapter=visual_adapter, config=config)
            capture = VisualCaptureService(adapter=visual_adapter, state_store=visual_states, artifact_store=artifact_store, identities=identity_authority, clock=clock, config=config)
            binding = VisualExecutionBinding(provider=visual_provider, platform=visual_platform, adapter=visual_adapter, preflight=preflight, watch_repaint=watch_repaint)
        self.capture = capture

        def visual_planning(root):
            if visual_adapter is None or desktop_key is None or root.descriptor.provider != visual_provider: return None
            return VisualPlanningSnapshot(provider=visual_provider, capabilities=visual_adapter.capabilities(), desktop_resource_key=desktop_key,
                                          valid_keys=keys, key_aliases=aliases, geometry_tolerance_px=config.visual_geometry_tolerance_px)

        def semantic_planning():
            if worker is None or semantic_provider is None: return None
            return SemanticWorkerSnapshot(provider=semantic_provider, slot_id=worker.slot_id, generation=worker.generation)
        reconciler = StrictReconciler(semantic_state_store=semantic_states, visual_state_store=visual_states, root_registry=root_registry, scheduler=scheduler,
                                      identities=identity_authority, clock=clock, semantic_worker=semantic_planning, visual=visual_planning,
                                      confidence_threshold=config.verification_confidence_threshold)
        successors = BasicSuccessorService(clock=clock, semantic_state_store=semantic_states, visual_state_store=visual_states, semantic_service=semantic_service, visual_capture=capture)
        coordinator = ActionCoordinator(reconciler=reconciler, scheduler=scheduler, semantic_state_store=semantic_states, visual_state_store=visual_states,
                                        identities=identity_authority, clock=clock, successors=successors, semantic_service=semantic_service, visual=binding)
        store = BoundedIdempotencyStore(service_instance_id=identity_authority.service_instance_id, clock=clock, records_max=config.idempotency_records_max,
                                        result_bytes_max=config.idempotency_result_bytes_max, ttl_ms=config.idempotency_ttl_ms, unfinished_response=idempotency_owner_lost_response())
        self.mutations = IdempotentMutationService(reconciler=reconciler, coordinator=coordinator, store=store, clock=clock)
        self.surface = Phase1HttpApplicationService(identities=identity_authority, clock=clock, scheduler=scheduler, root_discovery=discovery, visual_adapter=visual_adapter,
                                                    visual_provider=visual_provider, visual_platform=visual_platform, visual_capture=capture, semantic_worker=worker,
                                                    semantic_provider=semantic_provider, semantic_service=semantic_service)
        physical_input_authority.startup()
        self._stop = threading.Event(); self.closed = False
        self._reaper = threading.Thread(target=self._retry_cleanup, name="noca-cleanup", daemon=True); self._reaper.start()

    def _retry_cleanup(self):
        while not self._stop.is_set():
            try: self.authority.retry_cleanup()
            except Exception: pass
            self._stop.wait(.1)

    # -- time and ids
    def deadline(self, ms): return self.clock.monotonic_ns() + ms * 1_000_000
    def request_id(self): return self.identities.new_request_id()

    # -- reading
    def roots(self, transient=True):
        """Every window NOCA can see: dicts with root_id, provider, title, pid, hwnd (Windows), identity (HWND + RuntimeId hash), generation."""
        from computer_controller.contracts.base import UnsetType
        from computer_controller.contracts.roots import RootQuery
        data = self.surface.roots(RootQuery(include_transient=transient, limit=500), principal_hash=self.auth.principal_hash,
                                  absolute_deadline_monotonic_ns=self.deadline(10_000), cancellation=Cancel(self.clock))
        out = []
        for d in data.roots:
            rec = self.root_registry.lookup(d.root_id, self.auth.principal_hash)
            surface = rec.native_surface_identity if rec else ""
            m = re.match(r"(?:window:(\d+)|win32-window:([0-9a-f]+))$", surface)
            hwnd = int(m.group(1)) if m and m.group(1) else int(m.group(2), 16) if m else 0
            un = lambda v: None if isinstance(v, UnsetType) else v
            out.append({"root_id": d.root_id, "provider": d.provider, "title": un(d.title) or "", "pid": un(d.pid), "hwnd": hwnd, "kind": d.kind.value,
                        "active": d.active, "identity": rec.provider_identity if rec else "", "generation": d.root_generation,
                        "process_generation": un(rec.process_generation) if rec else None, "surface": surface})
        return out

    def root_for(self, hwnd=0, pid=None, title=None, provider=None):
        """The root_id of one window, by its HWND (Windows) or by its process and title (Linux). None when it is not clearly one."""
        provider = provider or self.semantic_provider
        rows = [r for r in self.roots() if r["provider"] == provider and r["kind"] != "desktop"]
        if hwnd: rows = [r for r in rows if r["hwnd"] == hwnd]
        if pid: rows = [r for r in rows if r["pid"] == pid]
        if title: rows = [r for r in rows if title.lower() in r["title"].lower()] or ([] if hwnd else rows[:0])
        return rows[0]["root_id"] if len(rows) == 1 else None

    def observe(self, root_id, nodes=2000, depth=40, hwnd=0, deadline_ms=8000, text_limit=2048):
        """A fresh semantic reading of one window, bound to a new state_id. Password boxes come back redacted."""
        from computer_controller.contracts.states import RootScope, SemanticObserveRequest, SemanticView
        request = SemanticObserveRequest(scope=RootScope(type="root", root_id=root_id), view=SemanticView.ACTIONABLE, max_nodes=nodes, max_depth=depth, deadline_ms=deadline_ms,
                                         value_limit=max(0, min(int(text_limit), 65_536)), description_limit=512)
        try:
            data = self.surface.semantic_observe(request, principal_hash=self.auth.principal_hash,
                                                 absolute_deadline_monotonic_ns=self.deadline(deadline_ms), cancellation=Cancel(self.clock))
        except Exception as e:
            code = getattr(getattr(e, "code", None), "value", "") or type(e).__name__
            raise Unsupported(f"NOCA could not read the window ({code})") from None
        return Reading(data.state, hwnd)

    def read_text(self, state_id, ref, offset=0, length=4096, live=False):
        """A bounded piece of a control's text (TextPattern for documents). (text, complete, next_offset); None for a password box."""
        from computer_controller.contracts.states import SemanticReadTextRequest
        length = max(1, min(int(length), 65_536))
        data = self.surface.semantic_read_text(SemanticReadTextRequest(state_id=state_id, ref=ref, offset=offset, length=length, source="live" if live else "snapshot"),
                                               principal_hash=self.auth.principal_hash)
        from computer_controller.contracts.base import UnsetType
        if data.text.status.value != "present" or isinstance(data.text.value, UnsetType): return None
        return data.text.value, data.complete, data.next_offset

    def capture_state(self, root_id=None):
        """A visual reading (screenshot state) for the visual lane: its state_id."""
        from computer_controller.contracts.states import VisualCaptureQuery
        if self.capture is None: raise Unsupported("NOCA has no visual lane here")
        query = VisualCaptureQuery(root_id=root_id) if root_id else VisualCaptureQuery()
        try:
            data = self.surface.visual_capture(query, principal_hash=self.auth.principal_hash, absolute_deadline_monotonic_ns=self.deadline(10_000), cancellation=Cancel(self.clock))
        except Exception as e:
            raise Unsupported(f"NOCA could not take the screen ({getattr(getattr(e, 'code', None), 'value', '') or type(e).__name__})") from None
        return data.state.header.state_id

    def desktop_root(self):
        rows = [r for r in self.roots(False) if r["provider"] == self.visual_provider and r["kind"] == "desktop"]
        return rows[0]["root_id"] if rows else None

    # -- acting
    def submit(self, state_id, actions, key=None, stopped=None, deadline_ms=30_000):
        """One NOCA action transaction. Returns the result data. Raises Refused (no fallback), Unsupported (fallback is safe: nothing was sent)."""
        from computer_controller.contracts.actions import ActionTransactionRequest
        from computer_controller.contracts.execution import CoordinatorCompleted
        body = {"state_id": state_id, "deadline_ms": deadline_ms, "actions": actions}
        if key: body["idempotency_key"] = key[:128]
        try: request = ActionTransactionRequest.model_validate_json(json.dumps(body))                # JSON mode, exactly like NOCA's HTTP body
        except Exception as e: raise Unsupported(f"NOCA cannot express this action ({str(e)[:80]})") from None
        rid = self.request_id()
        result = self.mutations.submit(request, auth=self.auth, request_id=rid, trace_id=rid, cancellation=Cancel(self.clock, stopped), route="/actions")
        if not isinstance(result, CoordinatorCompleted):
            if _maybe_started(result):                                         # NOCA's idempotency owner lost track: it may have happened
                raise Refused("I am not sure that step went through. Please check it", result.error.code.value, uncertain=True)
            _raise(result.error, dispatched=False)
        data = result.data
        for r in data.results:
            ex = r.execution
            started = ex.native_call_started is not False or r.dispatched               # None = NOCA cannot tell whether the native call began
            if ex.status.value == "dispatched" and r.dispatched: continue
            from computer_controller.contracts.base import UnsetType
            err = None if isinstance(r.error, UnsetType) else r.error
            if ex.status.value == "unknown" or r.dispatched or ex.native_call_started is True or (started and ex.status.value == "failed"):
                raise Refused("I am not sure that step went through. Please check it", err.code.value if err else "unknown", uncertain=True)
            if err is not None: _raise(err, dispatched=started)
            if ex.status.value != "dispatched": raise Unsupported(f"NOCA did not run it ({ex.status.value})")
        return data

    def close(self):
        """Stops NOCA: no new input, held keys and buttons let go, the worker process ended, readings dropped."""
        if self.closed: return
        self.closed = True; self._stop.set()
        end = self.clock.monotonic_ns() + 5_000_000_000
        for step in (lambda: self.mutations.shutdown(), lambda: self.visual_adapter and self.visual_adapter.close(), self.semantic_states.shutdown,
                     lambda: self.worker and self.worker.close(), self.visual_states.shutdown, self.artifact_store.shutdown, self._artifacts_dir.cleanup,
                     lambda: self.scheduler.shutdown(end), lambda: self.authority.shutdown(end)):
            try: step()
            except Exception: log.exception("NOCA shutdown step failed")


def _maybe_started(rejected):
    """True when a NOCA rejection does not prove that nothing was sent: an unknown cleanup, a lost or joined idempotency owner, an
    internal error. Only a plain refusal before the first action (NOCA's ordinary rejections) may fall back to Arvox's own way."""
    try:
        if rejected.cleanup.status.value == "unknown": return True
        code = rejected.error.code.value
        d = rejected.error.details
        category = str((d.get("category", "") if isinstance(d, dict) else getattr(d, "category", "")) or "")
        return code == "internal_error" or category.startswith("idempotency_") or "duplicate request" in rejected.error.message
    except Exception: return True


def _raise(error, dispatched):
    code = error.code.value
    text = error.message[:160]
    if code in STALE: raise Refused(f"the screen changed since it was read ({code})", code, stale=True)
    if code in REFUSE or dispatched: raise Refused(f"NOCA refused it: {text} ({code})", code)
    raise Unsupported(f"{text} ({code})")


# -- the one runtime of this Arvox
_rt, _why, _lock = None, "", threading.Lock()


def deps():
    """'' when NOCA's libraries are there, else what is missing."""
    import importlib.util
    for m in ("pydantic", "pydantic_core", "rfc8785", "re2", "annotated_types", "typing_inspection") + (("comtypes",) if sys.platform == "win32" else ()):
        try:
            if importlib.util.find_spec(m) is None: return m
        except Exception: return m
    return "" if os.path.isdir(os.path.join(NOCA, "computer_controller")) else "src/noca"


def runtime(start=True):
    """The running NOCA, started on first use. None when the setting is off or NOCA cannot start here (then Arvox's own way is used)."""
    global _rt, _why
    if not on: return None
    if _rt is not None and not _rt.closed: return _rt
    if not start or _why: return None
    with _lock:
        if _rt is not None and not _rt.closed: return _rt
        missing = deps()
        if missing: _why = f"missing {missing}"; return None
        try: _rt = Runtime()
        except Exception as e:
            _why = f"{type(e).__name__}: {str(e)[:120]}"; log.warning("NOCA could not start: %s", _why); _rt = None
        return _rt


def why(): return _why


def warm():
    """Starts NOCA in the background, so the first voice order does not wait for it."""
    if on and not _rt and not _why: threading.Thread(target=runtime, name="noca-start", daemon=True).start()


def shutdown():
    global _rt, _why
    _why = _why or "closed"                                                  # Arvox is closing: a job thread never starts NOCA again
    cancel_all()
    if _rt is not None:
        try: _rt.close()
        except Exception: pass
    _rt = None


def reset():
    """Forget a failed start (tests, or after the user installs what was missing)."""
    global _why
    shutdown(); _why = ""


import atexit                                                    # Arvox closing or crashing out of Python: keys and buttons are let go
atexit.register(shutdown)


# -- the secure desktop
def desktop_ok():
    """(True, "") when input may go to the desktop; (False, why) on the lock screen, a UAC prompt or another secure desktop.
    Uses NOCA's own session check (OpenInputDesktop must be the user's "Default" desktop). Where it cannot be told, True."""
    if not on or sys.platform != "win32": return True, ""
    try:
        if NOCA not in sys.path: sys.path.insert(0, NOCA)
        api = _session_api()
        s = api.session_snapshot()
        return (True, "") if s.interactive else (False, s.reason or (s.desktop_name or "secure desktop"))
    except Exception: return True, ""


_api = []


def _session_api():
    if not _api:
        try:
            from computer_controller.platforms.windows.native import CtypesWindowsApi
            _api.append(CtypesWindowsApi())
        except Exception:
            _api.append(None)                                                 # NOCA cannot load here: not tried again every action
    if _api[0] is None: raise RuntimeError("no session check")
    return _api[0]


LOCKED = "The screen is locked or a Windows security prompt is open, so I stopped. Nothing was typed"


# -- Arvox's controls on NOCA's readings
def _clean(s): return " ".join(re.sub(r"[^\w]+", " ", str(s or "").lower()).split())


def match(reading, thing):
    """The one node of a NOCA reading that is Arvox's control `thing` (same name, a fitting role, the same place). None when not clearly one."""
    name, kind = _clean(getattr(thing, "name", "") or getattr(thing, "hint", "")), getattr(thing, "kind", "")
    box = getattr(thing, "box", None)
    roles = KIND_ROLES.get(kind)

    def near(n):
        if not box or not n.box: return False
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        return n.box[0] - 3 <= cx <= n.box[2] + 3 and n.box[1] - 3 <= cy <= n.box[3] + 3

    same = [n for n in reading.nodes if (roles is None or n.role in roles) and _clean(n.name) == name and (name or n.box)]
    placed = [n for n in same if near(n)]
    if len(placed) == 1: return placed[0]
    if len(placed) > 1:                                                     # nested (a list item and its button): the smallest box
        placed.sort(key=lambda n: (n.box[2] - n.box[0]) * (n.box[3] - n.box[1]))
        a, b = placed[0].box, placed[1].box
        return placed[0] if (a[2] - a[0]) * (a[3] - a[1]) * 1.5 < (b[2] - b[0]) * (b[3] - b[1]) else None
    if not box and len(same) == 1: return same[0]
    return None


def key_for(*parts):
    """The idempotency key of one action: the same action on the same reading gets the same key, so a re-send is done once."""
    return "arvox-" + hashlib.sha256("\x1f".join(str(p) for p in parts).encode("utf-8", "replace")).hexdigest()[:40]


VK_NAMES = {0x0D: "enter", 0x1B: "escape", 0x09: "tab", 0x08: "backspace", 0x2E: "delete", 0x20: "space", 0x25: "left", 0x26: "up", 0x27: "right",
            0x28: "down", 0x24: "home", 0x23: "end", 0x21: "pageup", 0x22: "pagedown", 0x2D: "insert", 0x11: "ctrl", 0x10: "shift", 0x12: "alt",
            0x5B: "win", 0x14: "capslock", 0x90: "numlock", **{0x70 + i: f"f{i + 1}" for i in range(12)},
            **{c: chr(c).lower() for c in range(0x41, 0x5B)}, **{c: chr(c) for c in range(0x30, 0x3A)}}


def key_names(vks):
    """Windows key codes as NOCA key names, or None when one has no NOCA name (then Arvox's own way presses it)."""
    out = [VK_NAMES.get(v) for v in vks]
    return None if not out or None in out else out


class Hands:
    """What Arvox's jobs call. Every call: the secure desktop is checked first; then NOCA does it, or says Unsupported (Arvox's own way)."""
    def __init__(self, rt): self.rt = rt

    def _desk(self):
        ok, why_ = desktop_ok()
        if not ok: raise Refused(LOCKED, "desktop_unavailable")

    def reading_for(self, hwnd, pid=None, title=None, text_limit=2048, deadline_ms=8000):
        root = self.rt.root_for(hwnd=hwnd, pid=pid, title=title)
        if not root: raise Unsupported("NOCA does not see that window clearly")
        return self.rt.observe(root, hwnd=hwnd, text_limit=text_limit, deadline_ms=deadline_ms)

    def semantic(self, op, thing, hwnd, value=None, amount=1, stopped=None, reading=None, pid=None, title=None, job=""):
        """A background action on Arvox's control: op is press/toggle/invoke/focus/set_text/set_value/increment/decrement/select/expand/
        collapse/scroll_up/down/left/right. Bound to a fresh reading's state_id. A stale reading is read again once, and only a control that
        is clearly the same is used; otherwise Refused. Returns the node acted on."""
        self._desk()
        for attempt in (0, 1):
            r = reading if (reading is not None and attempt == 0) else self.reading_for(hwnd, pid, title)
            node = match(r, thing)
            if node is None:
                if attempt: raise Refused("I looked again and could not find that control clearly", "target_gone", stale=True)
                raise Unsupported("NOCA's reading has no clear match for that control")
            if node.protected and op in ("set_text", "set_value", "focus", "type"): raise Refused("I never touch passwords, codes or card details", "protected_target")
            action = _semantic_action(op, node, value, amount)
            try:
                self.rt.submit(r.state_id, [action], key=key_for(job, r.state_id, node.ref, op, value, amount), stopped=stopped)
                return node
            except Refused as e:
                if e.stale and attempt == 0: continue                              # re-read once, never guess
                raise
        raise Refused("the screen kept changing", "state_stale", stale=True)

    def visual(self, actions, root_id=None, stopped=None, job=""):
        """Keyboard and mouse through NOCA's SendInput executor and held-input ledger, bound to a fresh screenshot state."""
        self._desk()
        for attempt in (0, 1):
            state = self.rt.capture_state(root_id or self.rt.desktop_root())
            try: return self.rt.submit(state, actions, key=key_for(job, state, repr(actions)), stopped=stopped)
            except Refused as e:
                if e.stale and attempt == 0: continue
                raise

    def click(self, x, y, button="left", count=1, stopped=None, job=""):
        return self.visual([{"action": "click", "target": _pt(x, y), "button": button, "count": count}], stopped=stopped, job=job)

    def move(self, x, y, stopped=None, job=""):
        return self.visual([{"action": "move_pointer", "target": _pt(x, y), "duration_ms": 120}], stopped=stopped, job=job)

    def drag(self, a, b, stopped=None, job=""):
        return self.visual([{"action": "drag", "from": _pt(*a), "to": _pt(*b), "duration_ms": 500, "steps": 12}], stopped=stopped, job=job)

    def scroll_at(self, x, y, direction, amount=5, stopped=None, job=""):
        return self.visual([{"action": "scroll", "target": _pt(x, y), "direction": direction, "amount": amount}], stopped=stopped, job=job)

    def type_text(self, text, stopped=None, job=""):
        return self.visual([{"action": "type_text", "target": {"focused": True}, "text": text}], stopped=stopped, job=job)

    def key(self, name, presses=1, stopped=None, job=""):
        return self.visual([{"action": "key_press", "target": {"focused": True}, "key": name, "presses": presses}], stopped=stopped, job=job)

    def hotkey(self, names, stopped=None, job=""):
        if len(names) == 1: return self.key(names[0], stopped=stopped, job=job)
        return self.visual([{"action": "hotkey", "target": {"focused": True}, "keys": list(names)}], stopped=stopped, job=job)

    def scroll_list(self, hwnd, direction, amount=3, stopped=None, pid=None, title=None, job=""):
        """Scrolls the biggest scrollable list or page of the window through UI Automation: no mouse. Unsupported when none can."""
        self._desk()
        r = self.reading_for(hwnd, pid, title)
        op = f"scroll_{direction}"
        can = [n for n in r.nodes if op in n.actions and n.box]
        if not can: raise Unsupported("nothing here scrolls without the mouse")
        big = max(can, key=lambda n: (n.box[2] - n.box[0]) * (n.box[3] - n.box[1]))
        self.rt.submit(r.state_id, [{"action": "scroll", "target": {"ref": big.ref}, "direction": direction, "amount": amount}],
                       key=key_for(job, r.state_id, big.ref, op, amount), stopped=stopped)
        return big

    def document_text(self, hwnd, most=20_000, pid=None, title=None):
        """The words of the biggest document or text area in the window, at most `most` characters, in 4096-character pieces. '' when none."""
        r = self.reading_for(hwnd, pid, title, text_limit=min(most, 65_536))
        docs = [n for n in r.nodes if n.role in ("document", "textbox", "text") and not n.protected and n.box]
        if not docs: return ""
        doc = max(docs, key=lambda n: (n.box[2] - n.box[0]) * (n.box[3] - n.box[1]))
        out, offset = [], 0
        while offset < most:
            got = self.rt.read_text(r.state_id, doc.ref, offset, min(4096, most - offset))
            if got is None: break
            text, complete, nxt = got; out.append(text)
            if complete or nxt <= offset: break
            offset = nxt
        return "".join(out)[:most]


def _pt(x, y): return {"point": {"space": "desktop_px", "x": float(x), "y": float(y)}}


def _semantic_action(op, node, value, amount):
    ref = {"ref": node.ref}
    if op in ("press", "toggle", "click"): return {"action": "press", "target": ref}
    if op in ("invoke", "focus", "select", "expand", "collapse"): return {"action": op, "target": ref}
    if op == "set_text": return {"action": "set_text", "target": ref, "text": str(value or "")}
    if op == "set_value":
        try: v = float(value)
        except (TypeError, ValueError): raise Unsupported("a slider needs a number") from None
        return {"action": "set_value", "target": ref, "value": int(v) if v.is_integer() else v}
    if op in ("increment", "decrement"): return {"action": op, "target": ref, "amount": max(1, int(amount or 1))}
    if op.startswith("scroll_"): return {"action": "scroll", "target": ref, "direction": op[7:], "amount": max(1, int(amount or 1))}
    raise Unsupported(f"no NOCA action for {op}")


def hands(start=True):
    """NOCA's hands, or None (setting off, or NOCA cannot start): then the caller uses Arvox's own way. start=False: only if already running."""
    rt = runtime(start)
    return Hands(rt) if rt is not None else None


# -- Arvox's job steps (auto.perform and Worker._act call these after every Arvox check has passed)
def _problem(text, kind):
    from ai import Problem
    return Problem(text, kind)


def _refusal(e):
    """A NOCA refusal as Arvox's answer: a password box or the secure desktop is a "bad" (the job stops); a reading that went stale
    even after one fresh look is an "again" (Arvox reads the screen again and decides anew); a step that may or may not have happened
    stops the job and the user checks it (never done twice)."""
    if e.code in ("protected_target",): return _problem("I never touch passwords, codes or card details", "bad")
    if e.code == "desktop_unavailable": return _problem(LOCKED, "bad")
    if e.uncertain: return _problem(str(e), "bad")                           # maybe done: the job stops, nothing is done twice
    if e.stale: return _problem("the screen changed since it was read, or the control is not clearly the same. Look again", "again")
    return _problem(f"{e}. Look again", "again")


def _browser(window):
    try:
        import screen
        return screen.program_of(window) in screen.BROWSERS
    except Exception: return False


def _state(node):
    return "on" if "checked" in node.states else "off" if ("unchecked" in node.states or "checkable" in node.states) else ""


def perform(do, t, words, window, spot=None):
    """One job step through NOCA. True: NOCA did it (in the background where it can). False: Arvox's own way is used (setting off, NOCA
    not running, no clear match, no pattern), which is safe because nothing was sent. Raises ai.Problem when NOCA refused or the result is
    uncertain: that is never tried again another way."""
    h = hands()
    if h is None: return False
    hwnd = getattr(t, "window", 0) or window
    try:
        if do == "switch":
            r = h.reading_for(hwnd); node = match(r, t)
            if node is None or "press" not in node.actions and "invoke" not in node.actions: return False
            want, now = ("on" if words == "on" else "off"), _state(node)
            if not now: return False                                          # NOCA cannot see on or off here: Arvox's own switch reads it
            if now == want: return True
            h.semantic("press", t, hwnd, reading=r)
            end = time.time() + 2
            while True:
                node2 = match(h.reading_for(hwnd), t)
                if node2 is not None and _state(node2) == want: return True
                if time.time() > end: raise _problem("it did not switch", "again")
                time.sleep(.15)
        if do == "set":
            h.semantic("set_value", t, hwnd, value=words); return True
        if do == "press" and t.kind == "option":
            try: h.semantic("select", t, hwnd)
            except Unsupported: h.semantic("press", t, hwnd)
            return True
        if do == "press":
            h.semantic("press", t, hwnd); return True
        if do in ("type", "enter"):
            if _browser(window): return False                                 # web pages listen for real keys: Arvox's own typing
            h.semantic("set_text", t, hwnd, value=words)
            if do == "enter":
                h.semantic("focus", t, hwnd)
                try: h.key("enter")
                except Unsupported:
                    import screen
                    screen.press(0x0D)
            return True
        if do in ("right", "double", "hover", "drag") and not spot: return False   # pointer actions need the spot Arvox checked (auto.clear_spot)
        if do in ("right", "double"):
            x, y = spot; h.click(x, y, "right" if do == "right" else "left", 2 if do == "double" else 1); return True
        if do == "hover":
            h.move(*spot); time.sleep(.7); return True
        if do == "drag":
            h.drag(spot[0], spot[1]); return True
    except Unsupported as e:
        log.info("NOCA: Arvox's own way for %s (%s)", do, e); return False
    except Refused as e:
        raise _refusal(e) from None
    return False


def scroll(window, up):
    """Arvox's "scroll" step: the biggest list or page of the window, through UI Automation (no mouse). False: Arvox's own wheel."""
    h = hands()
    if h is None: return False
    try: h.scroll_list(window, "up" if up else "down", 3); return True
    except Unsupported: return False
    except Refused as e: raise _refusal(e) from None


def keys(names):
    """A key or shortcut (NOCA key names) through NOCA's SendInput executor and held-input ledger. False: Arvox's own keys."""
    h = hands()
    if h is None or not names: return False
    try: h.hotkey(names); return True
    except Unsupported: return False
    except Refused as e: raise _refusal(e) from None


def presser(fallback):
    """A drop-in for screen.press(vk, *mods) that goes through NOCA's ledger when it can, else the old way."""
    def press(vk, *mods):
        names = key_names(list(mods) + [vk])
        if names and keys(names): return
        fallback(vk, *mods)
    return press


def long_text(window, thing, most=20_000, budget=2.5):
    """The words of a long document control (Notepad, Word), read through NOCA's bounded TextPattern reading. '' when not possible.
    Never slows a job down: at most `budget` seconds in all, and never starts NOCA itself (a reading of the screen is no moment to wait
    for NOCA's worker); whatever is not read in time, Arvox's own reading keeps."""
    h = hands(start=False)
    if h is None: return ""
    end = time.monotonic() + budget
    try:
        r = h.reading_for(getattr(thing, "window", 0) or window, text_limit=min(most, 65_536), deadline_ms=int(budget * 1000))
        node = match(r, thing)
        if node is None or node.protected: return ""
        out, offset = [], 0
        while offset < most and time.monotonic() < end:
            got = h.rt.read_text(r.state_id, node.ref, offset, min(4096, most - offset))
            if got is None: break
            text, complete, nxt = got; out.append(text)
            if complete or nxt <= offset: break
            offset = nxt
        return "".join(out)[:most]
    except Exception: return ""


def guard_desktop():
    """Before any input of a job: on the lock screen or a UAC prompt, nothing is typed or clicked (ai.Problem "bad")."""
    ok, _ = desktop_ok()
    if not ok: raise _problem(LOCKED, "bad")
