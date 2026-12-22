"""IDRIS Layup on CalculiX: a flat laminate as layered shells (*SHELL SECTION, COMPOSITE).

The laminate of `laminate_clt` (#211) is built as S8R shells with one layer per ply,
each layer with its own `*ORIENTATION`, plies listed from the bottom (z = -h/2) up,
the same order `physics/laminate.abd` uses. The plate is free and loaded by in-plane
edge forces N at the mid-surface, so the exact solution is the uniform CLT state:
mid-plane strains eps0 and curvatures kappa from [eps0; kappa] = ABD^-1 [N; M].
CalculiX's result is read back as

* eps_x, eps_y from the edge displacements,
* kappa_x from the deflection at the edge middle: w(a/2, 0) = -kappa_x a^2 / 8,

and compared with the CLT computed here (the same formulas as physics/laminate.py,
cross-checked in tests/test_layup_shell_22des.py).

The ply's through-thickness constants are needed by the shell expansion but not by
CLT: E3 = E2, nu13 = nu12, G13 = G12 (transverse isotropy) and nu23 = 0.4 unless
given, labelled `assumed`; they do not enter the in-plane benchmark.

Units: mm, N, MPa.
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
import threading
import time

import numpy as np

from .. import capabilities, frd
from . import static_linear as sl

ANALYSIS = "layup_shell"
NU23_ASSUMED = 0.4

# T300/5208 (Tsai & Hahn 1980; the material of Kaw's worked examples), as in physics/laminate.py
T300 = {"E1": 181000.0, "E2": 10300.0, "G12": 7170.0, "nu12": 0.28,
        "source": "T300/5208, Tsai & Hahn 1980 (Kaw, Mechanics of Composite Materials, Table 2.1)"}

_gate_cache = None
_gate_lock = threading.Lock()


# -- CLT (same formulas as physics/laminate.py) ------------------------------
def q_matrix(m):
    nu21 = m["nu12"] * m["E2"] / m["E1"]
    d = 1.0 - m["nu12"] * nu21
    return np.array([[m["E1"] / d, m["nu12"] * m["E2"] / d, 0.0],
                     [m["nu12"] * m["E2"] / d, m["E2"] / d, 0.0], [0.0, 0.0, m["G12"]]])


def q_bar(Q, theta):
    c, s = math.cos(math.radians(theta)), math.sin(math.radians(theta))
    Q11, Q12, Q22, Q66 = Q[0, 0], Q[0, 1], Q[1, 1], Q[2, 2]
    c2, s2, c4, s4 = c * c, s * s, c ** 4, s ** 4
    b11 = Q11 * c4 + Q22 * s4 + 2 * (Q12 + 2 * Q66) * s2 * c2
    b12 = (Q11 + Q22 - 4 * Q66) * s2 * c2 + Q12 * (c4 + s4)
    b22 = Q11 * s4 + Q22 * c4 + 2 * (Q12 + 2 * Q66) * s2 * c2
    b16 = (Q11 - Q12 - 2 * Q66) * c ** 3 * s - (Q22 - Q12 - 2 * Q66) * s ** 3 * c
    b26 = (Q11 - Q12 - 2 * Q66) * c * s ** 3 - (Q22 - Q12 - 2 * Q66) * c ** 3 * s
    b66 = (Q11 + Q22 - 2 * Q12 - 2 * Q66) * s2 * c2 + Q66 * (s4 + c4)
    return np.array([[b11, b12, b16], [b12, b22, b26], [b16, b26, b66]])


def clt(plies, mat, N, M=(0.0, 0.0, 0.0)):
    """plies: [(angle_deg, thickness_mm)] bottom to top. -> (eps0[3], kappa[3], A, B, D)."""
    h = sum(t for _, t in plies)
    z = [-h / 2.0]
    for _, t in plies:
        z.append(z[-1] + t)
    A, B, D = np.zeros((3, 3)), np.zeros((3, 3)), np.zeros((3, 3))
    Q = q_matrix(mat)
    for k, (ang, _) in enumerate(plies):
        Qb = q_bar(Q, ang)
        A += Qb * (z[k + 1] - z[k])
        B += Qb * (z[k + 1] ** 2 - z[k] ** 2) / 2.0
        D += Qb * (z[k + 1] ** 3 - z[k] ** 3) / 3.0
    abd = np.block([[A, B], [B, D]])
    sol = np.linalg.solve(abd, np.concatenate([N, M]))
    return sol[:3], sol[3:], A, B, D


# -- deck -------------------------------------------------------------------
def _fmt(x):
    return "%.9g" % float(x)


def plate_mesh(a, n):
    """S8R mesh of a square a x a centred at the origin: (nodes {id: xyz}, elements [8 ids])."""
    step = a / (2 * n)
    ids, nodes = {}, {}

    def node(i, j):
        key = (i, j)
        if key not in ids:
            ids[key] = len(ids) + 1
            nodes[ids[key]] = (-a / 2 + i * step, -a / 2 + j * step, 0.0)
        return ids[key]
    elements = []
    for ex in range(n):
        for ey in range(n):
            i, j = 2 * ex, 2 * ey
            c = [node(i, j), node(i + 2, j), node(i + 2, j + 2), node(i, j + 2)]
            mids = [node(i + 1, j), node(i + 2, j + 1), node(i + 1, j + 2), node(i, j + 1)]
            elements.append(c + mids)
    return nodes, elements, ids


def write_deck(path, a, n, plies, mat, N):
    nodes, elements, ids = plate_mesh(a, n)
    nu23 = float(mat.get("nu23", NU23_ASSUMED))
    E2 = mat["E2"]
    lines = ["*HEADING", "IDRIS Layup shell", "*NODE, NSET=NALL"]
    for k, (x, y, z) in sorted(nodes.items()):
        lines.append("%d, %s, %s, %s" % (k, _fmt(x), _fmt(y), _fmt(z)))
    lines.append("*ELEMENT, TYPE=S8R, ELSET=EALL")
    for e, conn in enumerate(elements, start=1):
        lines.append("%d, %s" % (e, ", ".join(str(c) for c in conn)))
    lines += ["*MATERIAL, NAME=PLY", "*ELASTIC, TYPE=ENGINEERING CONSTANTS",
              "%s, %s, %s, %s, %s, %s, %s, %s" % tuple(_fmt(v) for v in (
                  mat["E1"], E2, E2, mat["nu12"], mat["nu12"], nu23, mat["G12"], mat["G12"])),
              "%s, 0." % _fmt(E2 / (2.0 * (1.0 + nu23)))]
    angles = sorted({ang for ang, _ in plies})
    for ang in angles:
        c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        lines += ["*ORIENTATION, NAME=OR%d, SYSTEM=RECTANGULAR" % angles.index(ang),
                  "%s, %s, 0., %s, %s, 0." % (_fmt(c), _fmt(s), _fmt(-s), _fmt(c))]
    lines.append("*SHELL SECTION, ELSET=EALL, COMPOSITE")
    for ang, t in plies:
        lines.append("%s, , PLY, OR%d" % (_fmt(t), angles.index(ang)))
    centre = ids[(n, n)]
    lines += ["*STEP", "*STATIC", "*BOUNDARY", "%d, 1, 6, 0.0" % centre, "*CLOAD"]
    # consistent nodal forces of a uniform edge load on quadratic edges: le/6, 4 le/6, le/6
    le = a / n
    for side, sign in ((2 * n, 1.0), (0, -1.0)):
        for ey in range(n):
            j = 2 * ey
            for jj, w in ((j, 1 / 6), (j + 1, 4 / 6), (j + 2, 1 / 6)):
                fx, fy = sign * N[0] * le * w, sign * N[2] * le * w
                k = ids[(side, jj)]
                if fx:
                    lines.append("%d, 1, %s" % (k, _fmt(fx)))
                if fy:
                    lines.append("%d, 2, %s" % (k, _fmt(fy)))
    for side, sign in ((2 * n, 1.0), (0, -1.0)):
        for ex in range(n):
            i = 2 * ex
            for ii, w in ((i, 1 / 6), (i + 1, 4 / 6), (i + 2, 1 / 6)):
                fy, fx = sign * N[1] * le * w, sign * N[2] * le * w
                k = ids[(ii, side)]
                if fy:
                    lines.append("%d, 2, %s" % (k, _fmt(fy)))
                if fx:
                    lines.append("%d, 1, %s" % (k, _fmt(fx)))
    # OUTPUT=2D: results on the shell's own nodes; by default CalculiX writes the expanded 3D nodes,
    # whose numbers are not the mesh's (KeyError on the first CI run)
    lines += ["*NODE FILE, OUTPUT=2D", "U", "*END STEP"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return ids


def solve(a, n, plies, mat, N, cfg):
    ok, reason = sl._binaries()
    if not ok:
        raise ValueError(reason)
    workdir = tempfile.mkdtemp(prefix="idris-layup-")
    try:
        inp = os.path.join(workdir, "job.inp")
        ids = write_deck(inp, a, n, plies, mat, N)
        proc = subprocess.run([shutil.which("ccx"), "-i", "job"], cwd=workdir, capture_output=True, text=True,
                              timeout=cfg.timeout_s)
        out = proc.stdout + proc.stderr
        if proc.returncode != 0 or "*error" in out.lower():
            errs = [l.strip() for l in out.splitlines() if "error" in l.lower()] or out.splitlines()[-4:]
            raise ValueError("CalculiX stopped: " + " | ".join(errs[-4:]))
        disp = frd.displacement(frd.parse(os.path.join(workdir, "job.frd")))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    u = lambda i, j: disp[ids[(i, j)]]
    eps_x = (u(2 * n, n)[0] - u(0, n)[0]) / a
    eps_y = (u(n, 2 * n)[1] - u(n, 0)[1]) / a
    kappa_x = -8.0 * (u(2 * n, n)[2] - u(n, n)[2]) / a ** 2
    return {"eps_x": eps_x, "eps_y": eps_y, "kappa_x": kappa_x}


# -- benchmarks -------------------------------------------------------------
PLATE = {"a": 100.0, "n": 10, "t": 0.125, "Nx": 10.0}


def _symmetric(cfg):
    """[0/90]s, Nx = 10 N/mm: eps_x against a11 Nx (B = 0, no curvature)."""
    plies = [(0, PLATE["t"]), (90, PLATE["t"]), (90, PLATE["t"]), (0, PLATE["t"])]
    eps0, kap, *_ = clt(plies, T300, np.array([PLATE["Nx"], 0, 0]))
    r = solve(PLATE["a"], PLATE["n"], plies, T300, (PLATE["Nx"], 0, 0), cfg)
    return {"measured": r["eps_x"], "reference": float(eps0[0]), "unit": "strain",
            "also": abs(r["eps_y"] - eps0[1]) <= 0.02 * abs(eps0[1]),
            "extra": {"eps_y": [r["eps_y"], float(eps0[1])], "kappa_x": r["kappa_x"]}}


def _unsymmetric(cfg):
    """[0/90] (not symmetric), Nx = 10 N/mm: the plate bends; kappa_x against ABD^-1."""
    plies = [(0, PLATE["t"]), (90, PLATE["t"])]
    eps0, kap, *_ = clt(plies, T300, np.array([PLATE["Nx"], 0, 0]))
    r = solve(PLATE["a"], PLATE["n"], plies, T300, (PLATE["Nx"], 0, 0), cfg)
    return {"measured": r["kappa_x"], "reference": float(kap[0]), "unit": "1/mm",
            "also": abs(r["eps_x"] - eps0[0]) <= 0.02 * abs(eps0[0]),
            "extra": {"eps_x": [r["eps_x"], float(eps0[0])]}}


def _reversed(cfg):
    """Wrong case on purpose: [90/0] is [0/90] upside down. It must bend the other way.

    Passes when the curvature flips sign with the same size (within 3 %); a solver that
    ignored the ply order would give the same number twice."""
    a = solve(PLATE["a"], PLATE["n"], [(0, PLATE["t"]), (90, PLATE["t"])], T300, (PLATE["Nx"], 0, 0), cfg)
    b = solve(PLATE["a"], PLATE["n"], [(90, PLATE["t"]), (0, PLATE["t"])], T300, (PLATE["Nx"], 0, 0), cfg)
    flipped = a["kappa_x"] * b["kappa_x"] < 0 and abs(abs(a["kappa_x"]) - abs(b["kappa_x"])) <= 0.03 * abs(a["kappa_x"])
    return {"measured": 1.0 if flipped else 0.0, "reference": 1.0, "unit": "flipped",
            "extra": {"kappa_0_90": a["kappa_x"], "kappa_90_0": b["kappa_x"]}}


BENCHMARKS = (
    ("symmetric_laminate_strain", _symmetric, 2.0,
     "[0/90]s T300/5208, Nx 10 N/mm: eps_x (and eps_y) against CLT a11, a12"),
    ("unsymmetric_laminate_curvature", _unsymmetric, 3.0,
     "[0/90] T300/5208, Nx 10 N/mm: kappa_x against ABD^-1 (bending-extension coupling)"),
    ("wrong_case_reversed_order", _reversed, 0.0,
     "[90/0] against [0/90]: the curvature must flip sign"),
)


def _gate(cfg, force=False):
    global _gate_cache
    if not cfg.run_benchmarks:
        return {"validated": False, "benchmarks": [],
                "reason": "the benchmark gate is off (FEA_RUN_BENCHMARKS=0)"}
    if not force and not getattr(cfg, "gate_on_start", True) and _gate_cache is None:
        return {"validated": False, "benchmarks": [], "reason": "gate not run yet: call GET /verify"}
    with _gate_lock:
        if _gate_cache is None or force:
            cases = []
            for name, fn, tolerance, description in BENCHMARKS:
                started = time.time()
                try:
                    r = fn(cfg)
                    error = abs(r["measured"] - r["reference"]) / max(abs(r["reference"]), 1e-30) * 100.0
                    cases.append({"name": name, "description": description,
                                  "reference": r["reference"], "measured": r["measured"],
                                  "unit": r["unit"], "error_pct": round(error, 3), "tolerance_pct": tolerance,
                                  "passed": bool(error <= tolerance and r.get("also", True) is not False),
                                  "extra": r.get("extra"), "seconds": round(time.time() - started, 2)})
                except Exception as ex:
                    cases.append({"name": name, "description": description, "passed": False,
                                  "tolerance_pct": tolerance, "error": "%s: %s" % (type(ex).__name__, ex),
                                  "seconds": round(time.time() - started, 2)})
            _gate_cache = {"validated": all(c["passed"] for c in cases), "benchmarks": cases}
            _gate_cache["reason"] = "" if _gate_cache["validated"] else \
                "benchmark gate failed: " + ", ".join(c["name"] for c in cases if not c["passed"])
        return _gate_cache


def run(payload, cfg):
    """{"plies": [{"angle_deg", "thickness_mm"}], "material": {E1, E2, G12, nu12[, nu23]},
        "Nx", "Ny", "Nxy", "plate_mm": 100} -> CalculiX layered-shell strains and curvature next to CLT."""
    gate = _gate(cfg)
    raw = payload.get("plies")
    if not isinstance(raw, list) or not raw:
        raise ValueError("plies are required: [{angle_deg, thickness_mm}] from the bottom up")
    plies = [(float(p["angle_deg"]), float(p["thickness_mm"])) for p in raw]
    mat = payload.get("material") or {}
    try:
        mat = {k: float(mat[k]) for k in ("E1", "E2", "G12", "nu12")} | (
            {"nu23": float(mat["nu23"])} if mat.get("nu23") is not None else {})
    except (KeyError, TypeError, ValueError):
        raise ValueError("material needs E1, E2, G12 and nu12 (MPa)")
    N = [float(payload.get(k) or 0.0) for k in ("Nx", "Ny", "Nxy")]
    if not any(N):
        raise ValueError("give an in-plane load Nx, Ny or Nxy (N/mm)")
    if not gate.get("validated"):
        return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                "reason": "the layered-shell benchmark gate has not passed on this worker: "
                          + (gate.get("reason") or "not run"), "benchmarks": gate.get("benchmarks", [])}
    a = float(payload.get("plate_mm") or 100.0)
    r = solve(a, 10, plies, mat, N, cfg)
    eps0, kap, *_ = clt(plies, mat, np.array(N))
    return {"ok": True, "analysis": ANALYSIS, "calculix": r,
            "clt": {"eps_x": float(eps0[0]), "eps_y": float(eps0[1]), "kappa_x": float(kap[0])},
            "nu23": {"value": mat.get("nu23", NU23_ASSUMED),
                     "origin": "given" if "nu23" in mat else "assumed",
                     "note": "through-thickness only; does not enter the in-plane result"},
            "not_checked": ["interlaminar and free-edge stress", "ply failure (use laminate_clt)",
                            "curved or stiffened panels (this version is a flat free plate)"],
            "solver": {"ccx": capabilities.tool_version("ccx", "-v")}}


def probe(cfg):
    ok, reason = sl._binaries()
    if not ok:
        return {"available": False, "validated": False, "benchmarks": [], "reason": reason}
    gate = _gate(cfg)
    return {"available": True, "validated": gate["validated"],
            "benchmarks": gate["benchmarks"], "reason": gate.get("reason", "")}


def verify(cfg):
    ok, reason = sl._binaries()
    if not ok:
        return {"available": False, "validated": False, "benchmarks": [], "reason": reason}
    started = time.time()
    gate = _gate(cfg, force=True)
    return {"available": True, "validated": gate["validated"],
            "benchmarks": gate["benchmarks"], "reason": gate.get("reason", ""),
            "seconds": round(time.time() - started, 2)}
