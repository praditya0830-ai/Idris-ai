"""What this build can actually run, and whether its benchmarks passed.

Nothing in this file is hardcoded to `true`. A solver is `available` only when
its module exists in `fea_worker/solvers/` and its binaries are on PATH, and it is
`validated` only when that module's benchmark gate ran in this container and
passed. A worker built without CalculiX or gmsh therefore reports both as false
instead of pretending to solve.

`benchmarks` lists the reference cases the gate uses, with the error each one
measured — the Studio shows that list next to the badge.
"""
from __future__ import annotations

import importlib
import re
import shutil
import subprocess

from .config import Config

# 0.4.0 (31 Dec 2026): port opens at once (#252), requests never wait for a gate (#253), second mesh inside the
# caller's budget (#254). 0.5.0: convergence on displacement + 99.5 % von Mises (#256). The Studio shows this number.
# 0.6.0 (2 Jan 2027): gates stored at image build and loaded on a fingerprint match; a running gate is stopped while a
# request solves; the second mesh stops at the caller's budget instead of losing the answer.
VERSION = "0.6.0"

# F3 of 12 Dec 2026: `gmsh --version` is not a binary flag, it runs a Python script. In an image without `python`
# the command answers with a traceback or "No such file or directory", and that text was reported as the version.
_ERROR_TEXT = re.compile(
    r"no such file|not found|traceback|cannot execute|permission denied|is a directory|^error\b", re.I)

# Analysis names the Studio asks about, in the order it shows them.
ANALYSES = ("static_linear", "thermal_steady", "thermal_stress", "joint", "nonlinear_static", "layup_shell", "modal", "topology", "drop_test", "cfd_3d")

# Analyses that this worker will never do, whatever gets built here.
_NEVER = {
    "cfd_3d": "not CalculiX; needs OpenFOAM",
}
_NOT_BUILT = "not built yet"


def version_from(text):
    """The first line of a version command, or None when that line is an error message.

    A version is a version; a missing interpreter, a missing file or a traceback is not one and must never be
    shown to the Studio as `gmsh_version` (F3 of 12 Dec 2026).
    """
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        return None if _ERROR_TEXT.search(line) else line
    return None


def tool_version(exe, flag):
    """First line of `<exe> <flag>`, or None when the program is not installed or answers with an error."""
    path = shutil.which(exe)
    if not path:
        return None
    try:
        p = subprocess.run([path, flag], capture_output=True, text=True, timeout=25)
    except Exception:
        return None
    return version_from((p.stdout or "") + "\n" + (p.stderr or ""))


def module_version(name):
    """`__version__` of an installed Python module, or None. The worker has gmsh as a Python module already."""
    try:
        mod = importlib.import_module(name)
    except Exception:
        return None
    ver = str(getattr(mod, "__version__", "") or "").strip()
    return ver or None


def gmsh_version():
    """-> (version or None, note or None). The module first; the CLI only if the module is not importable."""
    ver = module_version("gmsh")
    if ver:
        return ver, None
    ver = tool_version("gmsh", "--version")
    if ver:
        return ver, None
    return None, ("gmsh did not report a version in this image: its CLI runs a Python script, and no python "
                  "interpreter was found")


def binaries(cfg=None):
    cfg = cfg or Config()
    return {
        "ccx": shutil.which("ccx"),
        "gmsh": shutil.which("gmsh"),
    }


def solver_modules():
    """name -> module for every solver implemented in this build."""
    found = {}
    for name in ANALYSES:
        try:
            found[name] = importlib.import_module(f".solvers.{name}", __package__)
        except ModuleNotFoundError:
            continue
    return found


def probe_one(name, mod, cfg):
    """The capability entry of one analysis: runs its probe (and with it its benchmark gate)."""
    if name in _NEVER:
        return {"available": False, "reason": _NEVER[name]}
    if mod is None:
        return {"available": False, "validated": False, "benchmarks": [], "reason": _NOT_BUILT}
    try:
        probe = mod.probe(cfg)
    except Exception as ex:                      # a broken solver must not take the worker down
        return {"available": False, "validated": False, "benchmarks": [], "reason": f"{type(ex).__name__}: {ex}"}
    return {
        "available": bool(probe.get("available")),
        "validated": bool(probe.get("validated")),
        "benchmarks": probe.get("benchmarks") or [],
        "reason": probe.get("reason") or "",
    }


GATE_PENDING = ("the benchmark gate of this analysis is still running (it runs once when the worker starts); "
                "a request waits for it, then solves")


def build(cfg=None, pending=False):
    """The /capabilities body. pending=True runs no probe at all (no benchmark): every analysis that is built and whose
    binaries are present is listed as available, not validated, with GATE_PENDING as the reason. The worker answers
    with that body from its first second while the gates run behind it (muse 30 Dec: the first request of a cold
    start waited behind every gate of every analysis and the solver gave up after 120 s)."""
    cfg = cfg or Config()
    mods = solver_modules()
    have = binaries(cfg)
    analyses = {}
    for name in ANALYSES:
        if pending and name not in _NEVER and mods.get(name) is not None:
            analyses[name] = {"available": bool(have.get("ccx") and have.get("gmsh")), "validated": False,
                              "benchmarks": [], "pending": True,
                              "reason": GATE_PENDING if have.get("ccx") and have.get("gmsh") else
                              "ccx or gmsh is missing in this container"}
            continue
        analyses[name] = probe_one(name, mods.get(name), cfg)
    gmsh_ver, gmsh_note = gmsh_version()
    body = {
        "worker": "idris-fea",
        "version": VERSION,
        "ccx_version": tool_version("ccx", "-v"),
        "gmsh_version": gmsh_ver,
        "binaries": {k: bool(v) for k, v in have.items()},
        "analyses": analyses,
        "limits": cfg.describe_limits(),
    }
    if gmsh_note:
        body["gmsh_version_note"] = gmsh_note
    return body
