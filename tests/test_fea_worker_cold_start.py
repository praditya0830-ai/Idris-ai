"""Muse's retest of commit 4169199 (30 Dec 2026): "CalculiX live does not answer within 120 s; the von Mises at
129.9 s came from voxel screening". The worker ran the benchmark gate of every analysis before it opened its port, so
the first static request of a cold start waited behind all of them. These tests stand in slow gates (no CalculiX here)
and check what the worker does now: the port answers at once, /capabilities says which gates are still running, a
static request waits only for the static gate, and the other gates do not run while it solves."""
import json
import threading
import time
import types
import urllib.request

import pytest

from fea_worker import app as worker_app
from fea_worker import capabilities
from fea_worker.config import Config

TOKEN = "t" * 40
GATE_S = 1.5                 # each stand-in gate; nine of them used to come before the first byte


SLOW = {}                    # name -> seconds, for a gate that is much slower than the rest


def fake_module(name, log):
    m = types.SimpleNamespace()
    def probe(cfg):
        log.append(("gate-start", name, time.time()))
        time.sleep(SLOW.get(name, GATE_S))
        log.append(("gate-end", name, time.time()))
        return {"available": True, "validated": True, "benchmarks": [{"name": name + "_case", "passed": True}]}
    def run(payload, cfg):
        log.append(("run-start", name, time.time()))
        time.sleep(0.3)
        log.append(("run-end", name, time.time()))
        return {"ok": True, "solved_by": name}
    m.probe, m.run, m.verify = probe, run, probe
    return m


@pytest.fixture
def slow_worker(monkeypatch):
    log = []
    mods = {n: fake_module(n, log) for n in capabilities.ANALYSES if n != "cfd_3d"}
    monkeypatch.setattr(capabilities, "solver_modules", lambda: dict(mods))
    monkeypatch.setattr(capabilities, "binaries", lambda cfg=None: {"ccx": "/x/ccx", "gmsh": "/x/gmsh"})
    monkeypatch.setattr(capabilities, "tool_version", lambda exe, flag: "stub")
    monkeypatch.setattr(capabilities, "gmsh_version", lambda: ("stub", None))
    t0 = time.time()
    httpd, state = worker_app.create_server(Config({"PORT": "0", "FEA_WORKER_TOKEN": TOKEN}), port=0)
    made_s = time.time() - t0
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        yield httpd.server_address[1], state, log, made_s
    finally:
        httpd.shutdown()
        httpd.server_close()


def get(port, path, body=None, timeout=30):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method="POST" if data else "GET")
    req.add_header("Authorization", "Bearer " + TOKEN)
    if data:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode())


def test_the_port_opens_before_any_gate_has_run(slow_worker):
    port, state, log, made_s = slow_worker
    assert made_s < 0.5, f"the server took {made_s:.2f} s to be made (it used to run every gate first)"
    t = time.time()
    code, caps = get(port, "/capabilities", timeout=2)
    assert code == 200 and time.time() - t < 0.5
    assert caps["gate"]["state"] == "running"
    pending = [n for n, a in caps["analyses"].items() if a.get("pending")]
    assert pending, "an analysis whose gate has not finished is listed as pending"
    a = caps["analyses"][pending[-1]]
    assert a["available"] is True and a["validated"] is False and "still running" in a["reason"]


def test_a_static_request_waits_only_for_the_static_gate(slow_worker):
    port, state, log, _ = slow_worker
    t = time.time()
    code, body = get(port, "/fea/static", {"nodes": [], "elements": []}, timeout=30)
    took = time.time() - t
    assert code == 200 and body["solved_by"] == "static_linear"
    # the static gate (1.5 s) plus the solve (0.3 s), with slack - never all nine gates (13.5 s)
    assert took < 2 * GATE_S + 1.0, f"the first static request took {took:.1f} s"
    starts = [e for e in log if e[0] == "gate-start"]
    run_s = next(e[2] for e in log if e[0] == "run-start")
    run_e = next(e[2] for e in log if e[0] == "run-end")
    assert starts[0][1] == "static_linear", "the static gate runs first"
    # no other gate runs while the static request is solving
    assert not [e for e in log if e[0] == "gate-start" and run_s <= e[2] < run_e]


def test_every_gate_finishes_and_capabilities_end_validated(slow_worker):
    port, state, log, _ = slow_worker
    state.gate_thread.join(timeout=30)
    code, caps = get(port, "/capabilities")
    assert caps["gate"]["state"] == "done"
    assert all(caps["analyses"][n]["validated"] for n in capabilities.ANALYSES if n != "cfd_3d")
    assert not any(a.get("pending") for a in caps["analyses"].values())


def test_a_static_request_does_not_wait_for_a_slow_gate_of_another_analysis(monkeypatch):
    """CI on 30 Dec 2026 measured the joint gate at 249.8 s on real CalculiX. A static request that arrives while it
    runs is answered at once."""
    monkeypatch.setitem(SLOW, capabilities.ANALYSES[1], 8.0)
    log = []
    mods = {n: fake_module(n, log) for n in capabilities.ANALYSES if n != "cfd_3d"}
    monkeypatch.setattr(capabilities, "solver_modules", lambda: dict(mods))
    monkeypatch.setattr(capabilities, "binaries", lambda cfg=None: {"ccx": "/x/ccx", "gmsh": "/x/gmsh"})
    monkeypatch.setattr(capabilities, "tool_version", lambda exe, flag: "stub")
    monkeypatch.setattr(capabilities, "gmsh_version", lambda: ("stub", None))
    httpd, state = worker_app.create_server(Config({"PORT": "0", "FEA_WORKER_TOKEN": TOKEN}), port=0)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        port = httpd.server_address[1]
        slow = capabilities.ANALYSES[1]
        deadline = time.time() + 10
        while time.time() < deadline and not any(e[0] == "gate-start" and e[1] == slow for e in log):
            time.sleep(0.05)
        assert any(e[0] == "gate-start" and e[1] == slow for e in log), "the slow gate started"
        t = time.time()
        code, body = get(port, "/fea/static", {"nodes": [], "elements": []}, timeout=30)
        took = time.time() - t
        assert code == 200 and body["solved_by"] == "static_linear"
        assert took < 2.0, f"the static request waited {took:.1f} s behind the {slow} gate"
    finally:
        httpd.shutdown()
        httpd.server_close()
