"""Benchmark-gate results that outlive a container, and gates that never slow a request.

Muse 2 Jan 2027 (worker v0.5.0 live, idris-fea-00004-xjs): the gate went 0 -> 3 done and stayed at 3 from 351 s to
640 s, and every new instance started it again from 0. On Cloud Run with request-based billing the CPU is given only
while a request is being served, so a gate that runs between requests barely moves (the joint gate alone is ~250 s of
CPU); and its results lived only in the memory of the instance that ran them. Meanwhile a gate that WAS running when a
request came kept its CalculiX process alive next to the request's and took half of the two CPUs.

Two changes, neither touches a benchmark, a tolerance or the convergence rule:

1. The gates run when the image is built (`python3 -m fea_worker.gate_store bake`, a Dockerfile step). The result is
   stored in the image with a fingerprint of everything that decides a benchmark number: the worker's own source, the
   CalculiX and gmsh versions and numpy's. A container loads it only when its own fingerprint is the same, so the
   result describes exactly the code and binaries that will answer; a different build runs its gates again. Each
   entry says where and when its gate ran. A gate that does not finish inside the build's time limit is not stored
   and runs in the container as before.
2. A gate that runs in the container runs in its own process group, and that group is stopped (SIGSTOP) while a
   request waits or solves and continued (SIGCONT) afterwards: a request gets every CPU, the gate loses no work.
"""
from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BAKED = os.environ.get("FEA_GATE_BAKED") or os.path.join(HERE, "gate_baked.json")
# Cheapest first, so a build with a time limit stores as many gates as it can; joint (~250 s of CPU in CI) last.
# cfd_3d is never built here (answers at once); it goes first so a used-up budget never leaves it out.
BAKE_ORDER = ("cfd_3d", "static_linear", "thermal_steady", "modal", "nonlinear_static", "drop_test", "thermal_stress",
              "layup_shell", "topology", "joint")
DEFAULT_BAKE_BUDGET_S = 240.0


def fingerprint():
    """sha256 over the worker's source files and the versions of the tools a benchmark number depends on."""
    from . import capabilities
    h = hashlib.sha256()
    for root, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            if name.endswith(".py"):
                path = os.path.join(root, name)
                h.update(os.path.relpath(path, HERE).encode())
                with open(path, "rb") as fh:
                    h.update(fh.read())
    gmsh_ver, _ = capabilities.gmsh_version()
    try:
        import numpy
        np_ver = numpy.__version__
    except Exception:                                  # pragma: no cover - numpy is in the image
        np_ver = None
    for part in (capabilities.tool_version("ccx", "-v"), gmsh_ver, np_ver):
        h.update(("|" + str(part)).encode())
    return h.hexdigest()


def load(fp=None):
    """{analysis: capability entry} from the baked file when its fingerprint matches this container, else {}."""
    try:
        with open(BAKED) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}, "no gate results were stored in this image"
    fp = fp or fingerprint()
    if data.get("fingerprint") != fp:
        return {}, "the gate results stored in this image are for different code or binaries, so they were not used"
    made = data.get("made_utc") or "?"
    out = {}
    for name, entry in (data.get("entries") or {}).items():
        out[name] = dict(entry, gate_source=f"benchmark gate run when this image was built ({made}), same code and "
                                            "binaries (fingerprint checked at start)")
    return out, ""


def start_probe(name):
    """Run one analysis's gate in its own process group; returns the Popen (stdout is the entry as JSON)."""
    env = dict(os.environ, FEA_RUN_BENCHMARKS="1")
    return subprocess.Popen([sys.executable, "-m", "fea_worker.gate_store", "probe", name],
                            cwd=os.path.dirname(HERE), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=True)


def signal_group(proc, sig):
    """SIGSTOP / SIGCONT / SIGKILL the gate's whole process group (python, gmsh, ccx). Never raises."""
    try:
        if proc is not None and proc.poll() is None:
            os.killpg(proc.pid, sig)
            return True
    except (ProcessLookupError, PermissionError, OSError):
        pass
    return False


def read_entry(proc, timeout=None):
    out, err = proc.communicate(timeout=timeout)
    for line in reversed((out or "").strip().splitlines()):
        try:
            got = json.loads(line)
            if isinstance(got, dict) and "entry" in got:
                return got["entry"]
        except ValueError:
            continue
    return {"available": False, "validated": False, "benchmarks": [],
            "reason": "the benchmark gate process ended without an answer: " + ((err or "").strip().splitlines() or ["?"])[-1][:300]}


def _probe(name):
    from . import capabilities
    from .config import Config
    cfg = Config()
    cfg.run_benchmarks = True
    mods = capabilities.solver_modules()
    t0 = time.time()
    entry = capabilities.probe_one(name, mods.get(name), cfg)
    entry["gate_seconds"] = round(time.time() - t0, 1)
    print(json.dumps({"entry": entry}, default=str))
    return 0


def bake(out_path=BAKED, budget_s=DEFAULT_BAKE_BUDGET_S):
    """Run the gates now (image build) and store what finished inside `budget_s`."""
    from . import capabilities
    started = time.time()
    entries, skipped = {}, {}
    for name in BAKE_ORDER:
        if name not in capabilities.ANALYSES:
            continue
        left = budget_s - (time.time() - started)
        if left < 5:
            skipped[name] = "the build's gate time was used up; this gate runs in the container"
            continue
        proc = start_probe(name)
        try:
            entry = read_entry(proc, timeout=left)
        except subprocess.TimeoutExpired:
            signal_group(proc, signal.SIGKILL)
            proc.communicate()
            skipped[name] = f"did not finish in the {left:.0f} s left of the build's gate time; runs in the container"
            continue
        if entry.get("pending"):
            continue
        entries[name] = entry
        print(f"[gate bake] {name}: validated={entry.get('validated')} in {entry.get('gate_seconds')} s", file=sys.stderr)
    data = {"fingerprint": fingerprint(), "made_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "seconds": round(time.time() - started, 1), "entries": entries, "not_stored": skipped}
    with open(out_path, "w") as fh:
        json.dump(data, fh, indent=1, default=str)
    print(f"[gate bake] stored {len(entries)} gate(s) in {data['seconds']} s; not stored: {sorted(skipped)}",
          file=sys.stderr)
    return 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["probe"] and len(args) == 2:
        return _probe(args[1])
    if args[:1] == ["bake"]:
        budget = float(os.environ.get("FEA_GATE_BAKE_BUDGET_S") or DEFAULT_BAKE_BUDGET_S)
        return bake(BAKED, budget)
    print("usage: python3 -m fea_worker.gate_store bake | probe <analysis>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
