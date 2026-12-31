"""The worker's HTTP surface: /health, /capabilities, /verify, /fea/<analysis>.

Only /health is public — Cloud Run's health probe needs it. Everything else needs
`Authorization: Bearer <FEA_WORKER_TOKEN>`; an empty or wrong token is a 401, and the
token is never written to a log line.

Solver modules register themselves in `fea_worker/solvers/<analysis>.py` with
`probe(cfg)`, `verify(cfg)` and `run(payload, cfg)`. A build without that module
answers 501 for the analysis and reports `available: false` in /capabilities, so
nothing here has to claim a capability it does not have.
"""
from __future__ import annotations

import hmac
import json
import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import capabilities
from .config import Config
from .limits import PayloadTooLarge, TooManyElements, check_body_length, check_elements, count_elements

VERSION = capabilities.VERSION
MAX_RESPONSE = 5 * 1024 * 1024        # result fields travel to the Studio's viewer

# The documented URL is short (`/fea/static`); the module is named after the
# analysis in /capabilities, which is where the Studio reads the state from.
ROUTE_NAMES = {"static": "static_linear", "thermal": "thermal_steady", "heatstress": "thermal_stress", "joint": "joint", "yield": "nonlinear_static", "impact": "drop_test", "carve": "topology", "modal": "modal", "layup": "layup_shell"}


class State:
    """What this process can do.

    Muse's retest of 30 Dec 2026: "CalculiX live does not answer within 120 s". Every benchmark gate of every analysis
    (static, thermal, joints, modal, ...) ran here, one after another, before the server was even created, so on a cold
    Cloud Run start the port opened only after all of them and the solver's first static request waited behind them
    until it gave up at 120 s and answered with voxel screening. Now the port opens at once: /capabilities answers
    from the first second (an analysis whose gate has not finished is listed as available, not validated, with the
    reason), and the gates run behind it, static first. A request takes priority: it never waits for a gate (31 Dec),
    its answer carries "gate" (validated or still running), and no new gate starts while a request is solving.
    """

    def __init__(self, cfg, background=None):
        self.cfg = cfg
        self.solvers = capabilities.solver_modules()
        self.started = time.time()
        self.solve_lock = threading.Lock()        # one CalculiX job at a time (Cloud Run concurrency is 1)
        self.waiting = 0                          # requests waiting for the solve lock: the background yields to them
        self.done = set()
        self._count = threading.Lock()
        background = (getattr(cfg, "gate_on_start", True) and getattr(cfg, "run_benchmarks", True)) \
            if background is None else background
        if background:
            self.caps = capabilities.build(cfg, pending=True)
            self.caps["gate"] = {"state": "running", "started_s_ago": 0, "done": []}
            self.gate_thread = threading.Thread(target=self._gates, name="fea-gates", daemon=True)
            self.gate_thread.start()
        else:
            self.caps = capabilities.build(cfg)
            self.caps["gate"] = {"state": "done", "done": list(capabilities.ANALYSES)}
            self.done = set(capabilities.ANALYSES)
            self.gate_thread = None

    def _set(self, name, entry):
        analyses = dict(self.caps["analyses"])
        analyses[name] = entry
        caps = dict(self.caps, analyses=analyses)
        self.done.add(name)
        caps["gate"] = {"state": "done" if len(self.done) >= len(capabilities.ANALYSES) else "running",
                        "done": [n for n in capabilities.ANALYSES if n in self.done]}
        self.caps = caps                         # one assignment: a reader sees the old or the new body, never half

    def queue(self, d):
        with self._count:
            self.waiting += d

    def ensure(self, name):
        """Run the gate of one analysis now if the background has not reached it (the caller holds solve_lock)."""
        if name in self.done:
            return
        self._set(name, capabilities.probe_one(name, self.solvers.get(name), self.cfg))

    def _gates(self):
        # Muse 31 Dec (7af814d): CalculiX live still gave no answer in 120 s after the rebuild. A request used to wait
        # for the static gate under the solve lock; on Cloud Run a background thread gets little CPU between requests,
        # so the gate was still running when the request came and the request waited behind it. Now no gate ever
        # holds the solve lock: a request solves at once, and if the gate of its analysis has not passed yet the
        # answer says so (the solver then marks the result screening, never a pass). New gates do not start while a
        # request is solving.
        # Muse 31 Dec (700e68c): still voxel at 133.7 s. On Cloud Run (2 vCPU) a cold start runs the gates (joint alone
        # 249.8 s of CalculiX in CI) at the same time as the first request, and they shared the CPU evenly. The gate
        # thread now runs at the lowest CPU priority (nice 19; gmsh runs in this thread and every ccx it starts
        # inherits it), so a request's mesh and solve get the CPU first, and the gates start only after a short delay
        # (FEA_GATE_DELAY_S, default 20 s) so the request that woke the worker is usually in before them.
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)
            self.gate_nice = 19
        except (AttributeError, OSError):
            self.gate_nice = None
        delay = float(os.environ.get("FEA_GATE_DELAY_S", "20") or 0)
        t_end = time.time() + max(0.0, delay)
        while time.time() < t_end:
            time.sleep(0.05)
        for name in capabilities.ANALYSES:
            while self.waiting or self.solve_lock.locked():
                time.sleep(0.05)
            self.ensure(name)

    def gate_of(self, name):
        """What the gate of one analysis says right now, written into every answer of that analysis."""
        a = (self.caps.get("analyses") or {}).get(name) or {}
        if name not in self.done:
            return {"validated": False, "state": "running",
                    "reason": "the benchmark gate of this worker instance had not finished when it solved"}
        return {"validated": bool(a.get("validated")), "state": "done", "reason": a.get("reason") or ""}

    def caps_now(self):
        caps = self.caps
        if caps.get("gate", {}).get("state") == "running":
            caps = dict(caps, gate=dict(caps["gate"], started_s_ago=round(time.time() - self.started, 1)))
        return caps


class Handler(BaseHTTPRequestHandler):
    state = None
    server_version = "idris-fea/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("[fea] " + (fmt % args) + "\n")

    # -- plumbing ---------------------------------------------------------
    def _send(self, code, body):
        data = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self):
        token = (self.state.cfg.token or "")
        if not token:
            return False
        return hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + token)

    def _require_auth(self):
        if self._authorized():
            return True
        self._send(401, {"error": "unauthorized",
                         "detail": "send Authorization: Bearer $FEA_WORKER_TOKEN"})
        return False

    def _path(self):
        return (self.path.split("?")[0] or "/").rstrip("/") or "/"

    # -- routes -----------------------------------------------------------
    def do_GET(self):
        path = self._path()
        if path == "/health":
            self._send(200, {"ok": True})
            return
        if not self._require_auth():
            return
        if path == "/capabilities":
            self._send(200, self.state.caps_now())
            return
        if path == "/verify":
            self._send(200, self._verify())
            return
        self._send(404, {"error": "unknown endpoint", "path": path})

    def do_POST(self):
        if not self._require_auth():
            return
        path = self._path()
        try:
            length = check_body_length(self.headers.get("Content-Length"), self.state.cfg)
        except PayloadTooLarge as ex:
            self._send(413, {"error": str(ex)})
            return
        except ValueError as ex:
            self._send(400, {"error": str(ex)})
            return
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception as ex:
            self._send(400, {"error": f"invalid JSON body: {ex}"})
            return
        if not isinstance(payload, dict):
            self._send(400, {"error": "body must be a JSON object"})
            return
        if not path.startswith("/fea/"):
            self._send(404, {"error": "unknown endpoint", "path": path})
            return
        name = path[len("/fea/"):]
        analysis = ROUTE_NAMES.get(name, name)
        mod = self.state.solvers.get(analysis)
        if mod is None:
            self._send(501, {"error": f"{name} is not built in this worker",
                             "available": False,
                             "reason": (self.state.caps["analyses"].get(analysis) or {}).get(
                                 "reason", "not built yet")})
            return
        try:
            check_elements(count_elements(payload), self.state.cfg)
            st = self.state
            st.queue(+1)
            with st.solve_lock:
                st.queue(-1)
                result = mod.run(payload, st.cfg)  # never waits for a gate (see State._gates)
            if isinstance(result, dict):
                result["gate"] = st.gate_of(analysis)
        except TooManyElements as ex:
            self._send(413, {"error": str(ex)})
            return
        except ValueError as ex:
            self._send(400, {"error": str(ex)})
            return
        except Exception as ex:                       # pragma: no cover - defensive
            traceback.print_exc()
            self._send(500, {"error": f"{type(ex).__name__}: {ex}"})
            return
        code = 200 if result.get("ok", True) else 400
        self._send(code, result)

    def _verify(self):
        out = {"worker": "idris-fea", "version": VERSION, "analyses": {}}
        for name, mod in self.state.solvers.items():
            try:
                out["analyses"][name] = mod.verify(self.state.cfg)
            except Exception as ex:                   # a broken gate must not take the worker down
                out["analyses"][name] = {"available": False, "validated": False,
                                         "error": f"{type(ex).__name__}: {ex}"}
        if not self.state.solvers:
            out["note"] = "no solver is built into this worker yet"
        return out


def create_server(cfg=None, port=None):
    """Start the server object; the caller decides whether to serve_forever()."""
    cfg = cfg or Config()
    state = State(cfg)
    handler = type("BoundHandler", (Handler,), {"state": state})
    httpd = ThreadingHTTPServer(("0.0.0.0", cfg.port if port is None else int(port)), handler)
    httpd.daemon_threads = True
    return httpd, state


def main():
    httpd, state = create_server()
    caps = state.caps
    sys.stderr.write("[fea] idris-fea %s listening on :%d  ccx=%s  gmsh=%s\n" % (
        VERSION, httpd.server_address[1], caps.get("ccx_version"), caps.get("gmsh_version")))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:                          # pragma: no cover
        pass


if __name__ == "__main__":
    main()
