"""Muse 2 Jan 2027 (worker v0.5.0 live): the benchmark gate stopped at 3 of 10 and started again from 0 on every new
instance, and a gate that was running kept its CalculiX next to the request's. These tests check the two fixes
without CalculiX: gate results stored at image build are used only on a fingerprint match, and a running gate's
process group is stopped while a request solves and continued afterwards."""
import json
import os
import subprocess
import sys
import time

import pytest

from fea_worker import app as worker_app
from fea_worker import capabilities, gate_store
from fea_worker.config import Config


def _stub_tools(monkeypatch):
    monkeypatch.setattr(capabilities, "binaries", lambda cfg=None: {"ccx": "/x/ccx", "gmsh": "/x/gmsh"})
    monkeypatch.setattr(capabilities, "tool_version", lambda exe, flag: "stub")
    monkeypatch.setattr(capabilities, "gmsh_version", lambda: ("stub", None))


def test_stored_gates_are_used_only_for_the_same_code_and_binaries(tmp_path, monkeypatch):
    _stub_tools(monkeypatch)
    path = tmp_path / "gate_baked.json"
    monkeypatch.setattr(gate_store, "BAKED", str(path))
    entry = {"available": True, "validated": True, "benchmarks": [{"name": "cantilever", "passed": True}], "reason": ""}
    fp = gate_store.fingerprint()
    path.write_text(json.dumps({"fingerprint": fp, "made_utc": "2027-01-02T12:00:00Z",
                                "entries": {"static_linear": entry}}))
    got, why = gate_store.load()
    assert why == "" and got["static_linear"]["validated"] is True
    assert "when this image was built (2027-01-02T12:00:00Z)" in got["static_linear"]["gate_source"]
    # another build (different source or binaries) has another fingerprint: nothing is reused
    path.write_text(json.dumps({"fingerprint": "0" * 64, "entries": {"static_linear": entry}}))
    got, why = gate_store.load()
    assert got == {} and "different code or binaries" in why
    # no file at all: the gates run in the container, as before
    path.unlink()
    got, why = gate_store.load()
    assert got == {} and "no gate results" in why


def test_the_fingerprint_follows_the_ccx_version(monkeypatch):
    _stub_tools(monkeypatch)
    a = gate_store.fingerprint()
    monkeypatch.setattr(capabilities, "tool_version", lambda exe, flag: "other ccx")
    assert gate_store.fingerprint() != a


def test_a_new_instance_starts_with_the_stored_gates_done(monkeypatch):
    _stub_tools(monkeypatch)
    entry = {"available": True, "validated": True, "benchmarks": [], "reason": "", "gate_source": "image build"}
    monkeypatch.setattr(gate_store, "load", lambda fp=None: ({n: dict(entry) for n in capabilities.ANALYSES}, ""))
    state = worker_app.State(Config({"FEA_WORKER_TOKEN": "t"}), background=True)
    caps = state.caps_now()
    assert caps["gate"]["state"] == "done" and len(caps["gate"]["done"]) == len(capabilities.ANALYSES)
    assert state.gate_thread is None, "nothing left to run in the container"
    g = state.gate_of("static_linear")
    assert g == {"validated": True, "state": "done", "reason": "", "source": "image build"}


def test_switched_off_stored_gates_run_in_the_container(monkeypatch):
    _stub_tools(monkeypatch)
    monkeypatch.setattr(gate_store, "load", lambda fp=None: pytest.fail("must not be read"))
    monkeypatch.setattr(worker_app.State, "_gates", lambda self: None)
    state = worker_app.State(Config({"FEA_WORKER_TOKEN": "t", "FEA_USE_BAKED_GATES": "0"}), background=True)
    assert state.caps_now()["gate"]["state"] == "running" and not state.done


def _proc_state(pid):
    with open(f"/proc/{pid}/stat") as fh:
        return fh.read().split(")")[-1].split()[0]


@pytest.mark.skipif(not os.path.exists("/proc/self/stat"), reason="needs /proc")
def test_a_running_gate_is_stopped_while_a_request_solves_and_continued_after(monkeypatch):
    _stub_tools(monkeypatch)
    monkeypatch.setattr(worker_app.State, "_gates", lambda self: None)
    state = worker_app.State(Config({"FEA_WORKER_TOKEN": "t", "FEA_USE_BAKED_GATES": "0"}), background=True)
    # a stand-in gate: a process group with a child, as the real one has python + gmsh/ccx
    proc = subprocess.Popen([sys.executable, "-c", "import subprocess,sys,time; "
                             "c=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); "
                             "print(c.pid, flush=True); time.sleep(30)"],
                            stdout=subprocess.PIPE, text=True, start_new_session=True)
    try:
        child = int(proc.stdout.readline())
        state.gate_proc = proc
        state.queue(+1)
        state.pause_gate()
        time.sleep(0.2)
        assert _proc_state(proc.pid) == "T" and _proc_state(child) == "T", "the whole group is stopped"
        state.resume_gate()                      # still a request waiting: stays stopped
        assert _proc_state(proc.pid) == "T"
        state.queue(-1)
        state.resume_gate()
        time.sleep(0.2)
        assert _proc_state(proc.pid) in ("S", "R") and _proc_state(child) in ("S", "R")
    finally:
        os.killpg(proc.pid, 9)
        proc.wait()


def test_a_gate_in_a_child_process_answers_its_capability_entry():
    proc = gate_store.start_probe("cfd_3d")          # never built here: answers at once, no CalculiX needed
    entry = gate_store.read_entry(proc, timeout=60)
    assert entry["available"] is False and "OpenFOAM" in entry["reason"] and "gate_seconds" in entry
