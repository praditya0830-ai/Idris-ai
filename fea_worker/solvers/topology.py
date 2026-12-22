"""IDRIS Carve (#17): topology optimisation, SIMP with CalculiX as the solver.

The method is the one of the 99/88-line codes (Sigmund 2001; Andreassen et al.
2011, "top88"): density per element, stiffness E(x) = Emin + x^p (E0 - Emin) with
p = 3, sensitivity filter of radius rmin, optimality-criteria update with move 0.2.
Every iteration is one CalculiX static solve on a plane-stress mesh (CPS4, unit
squares), each element with its own modulus; the element strain energy comes back
from CalculiX (`*EL PRINT ELSE`), so the sensitivity is -p x^(p-1) (E0-Emin) * 2U/E.

The same loop is also written in plain numpy with the top88 element matrix (`top88`
below). The gate runs both on the MBB beam and on the L-bracket and requires the
CalculiX loop to follow the reference: compliance within 1 % and the density field
within 0.05 everywhere after the same number of iterations.

After the optimisation the density field is rebuilt as a solid: elements above 0.5
are kept, the rest removed, the kept squares are extruded to the plate thickness and
written as STL. The rebuilt part is then solved again in CalculiX at full stiffness
with the engineer's load and yield strength; it is offered only if its safety factor
meets the requirement. The DFM check still has to run on the API side before the
part is shown as an option (`dfm_required`).

Units: mm, N, MPa.
"""
from __future__ import annotations

import base64
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

import numpy as np

from .. import capabilities, frd
from . import static_linear as sl

ANALYSIS = "topology"
PENAL = 3.0
EMIN_RATIO = 1e-9
MOVE = 0.2
FOS_REQUIRED = sl.FOS_REQUIRED

_gate_cache = None
_gate_lock = threading.Lock()


# -- the top88 reference, plain numpy ---------------------------------------
def ke_q4(nu=0.3):
    """top88's 8 x 8 stiffness of a unit square bilinear plane-stress element, E = 1."""
    A11 = np.array([[12, 3, -6, -3], [3, 12, 3, 0], [-6, 3, 12, -3], [-3, 0, -3, 12]], float)
    A12 = np.array([[-6, -3, 0, 3], [-3, -6, -3, -6], [0, -3, -6, 3], [3, -6, 3, -6]], float)
    B11 = np.array([[-4, 3, -2, 9], [3, -4, -9, 4], [-2, -9, -4, -3], [9, 4, -3, -4]], float)
    B12 = np.array([[2, -3, 4, -9], [-3, 2, 9, -2], [4, 9, 2, 3], [-9, -2, 3, 2]], float)
    A = np.block([[A11, A12], [A12.T, A11]])
    B = np.block([[B11, B12], [B12.T, B11]])
    return 1.0 / (1.0 - nu ** 2) / 24.0 * (A + nu * B)


class Problem:
    """A plane-stress design domain on unit squares, top88 numbering (columns, y down).

    node(i, j): column i = 0..nelx, row j = 0..nely, index i*(nely+1) + j.
    element(ex, ey): index ex*nely + ey.
    fixed: list of global dofs (2*node for x, 2*node+1 for y). loads: {dof: value}.
    passive: element indices held at 0 (a void the part must not fill).
    """

    def __init__(self, nelx, nely, fixed, loads, passive=(), name=""):
        self.nelx, self.nely = int(nelx), int(nely)
        self.fixed = sorted(set(int(d) for d in fixed))
        self.loads = {int(k): float(v) for k, v in loads.items()}
        self.passive = np.array(sorted(set(int(e) for e in passive)), dtype=int)
        self.name = name

    def node(self, i, j):
        return i * (self.nely + 1) + j

    def edof(self):
        nelx, nely = self.nelx, self.nely
        rows = []
        for ex in range(nelx):
            for ey in range(nely):
                n1 = self.node(ex, ey + 1)          # lower left (MATLAB n1 = (nely+1)*(elx-1)+ely)
                n2 = self.node(ex + 1, ey + 1)      # lower right
                # top88 order: [2n1-1 2n1 2n2-1 2n2 2n2+1 2n2+2 2n1+1 2n1+2] with n1, n2 upper nodes
                u1 = self.node(ex, ey)
                u2 = self.node(ex + 1, ey)
                rows.append([2 * n1, 2 * n1 + 1, 2 * n2, 2 * n2 + 1,
                             2 * u2, 2 * u2 + 1, 2 * u1, 2 * u1 + 1])
        return np.array(rows, dtype=int)

    @property
    def n_el(self):
        return self.nelx * self.nely

    def centroids(self):
        ex, ey = np.divmod(np.arange(self.n_el), self.nely)
        return np.stack([ex + 0.5, ey + 0.5], axis=1)


def mbb(nelx=60, nely=20):
    """Half MBB beam of the 99-line paper: rollers on the left edge (x), the bottom-right
    corner held in y, unit load down at the top-left corner."""
    p = Problem(nelx, nely, [], {}, name="MBB %dx%d" % (nelx, nely))
    fixed = [2 * p.node(0, j) for j in range(nely + 1)] + [2 * p.node(nelx, nely) + 1]
    return Problem(nelx, nely, fixed, {2 * p.node(0, 0) + 1: -1.0}, name=p.name)


def l_bracket(n=40, arm=16):
    """L-bracket: the top edge of the vertical arm clamped, unit load down at the tip of the
    horizontal arm (mid-height of its right edge); the top-right square is a passive void."""
    p = Problem(n, n, [], {})
    fixed = []
    for i in range(arm + 1):
        nd = p.node(i, 0)
        fixed += [2 * nd, 2 * nd + 1]
    passive = [ex * n + ey for ex in range(arm, n) for ey in range(0, n - arm)]
    tip = p.node(n, n - arm // 2)
    return Problem(n, n, fixed, {2 * tip + 1: -1.0}, passive=passive, name="L-bracket %d" % n)


def filter_matrix(problem, rmin):
    c = problem.centroids()
    d = np.linalg.norm(c[:, None, :] - c[None, :, :], axis=2)
    H = np.maximum(0.0, rmin - d)
    return H, H.sum(axis=1)


def oc_update(x, dc, volfrac, passive):
    n = len(x)
    dv = np.ones(n)
    l1, l2 = 0.0, 1e9
    active = np.ones(n, dtype=bool)
    active[passive] = False
    target = volfrac * n
    while (l2 - l1) / (l1 + l2) > 1e-3:
        lmid = 0.5 * (l2 + l1)
        xnew = np.maximum(0.0, np.maximum(x - MOVE, np.minimum(1.0, np.minimum(
            x + MOVE, x * np.sqrt(np.maximum(-dc, 0.0) / dv / lmid)))))
        xnew[passive] = 0.0
        if xnew.sum() > target:
            l1 = lmid
        else:
            l2 = lmid
    return xnew


def sensitivity_filter(H, Hs, x, dc):
    return (H @ (x * dc)) / Hs / np.maximum(1e-3, x)


def top88(problem, volfrac, rmin, iterations, E0=1.0, nu=0.3):
    """The reference loop. Returns (x, compliance history)."""
    KE = ke_q4(nu)
    edof = problem.edof()
    ndof = 2 * (problem.nelx + 1) * (problem.nely + 1)
    free = np.setdiff1d(np.arange(ndof), problem.fixed)
    F = np.zeros(ndof)
    for d, v in problem.loads.items():
        F[d] = v
    H, Hs = filter_matrix(problem, rmin)
    x = np.full(problem.n_el, volfrac)
    x[problem.passive] = 0.0
    if len(problem.passive):
        x[np.setdiff1d(np.arange(problem.n_el), problem.passive)] = volfrac * problem.n_el / (problem.n_el - len(problem.passive))
    history = []
    Emin = EMIN_RATIO * E0
    for _ in range(iterations):
        E = Emin + x ** PENAL * (E0 - Emin)
        K = np.zeros((ndof, ndof))
        for e in range(problem.n_el):
            idx = edof[e]
            K[np.ix_(idx, idx)] += E[e] * KE
        U = np.zeros(ndof)
        U[free] = np.linalg.solve(K[np.ix_(free, free)], F[free])
        ue = U[edof]
        ce = np.einsum("ij,jk,ik->i", ue, KE, ue)
        history.append(float((E * ce).sum()))
        dc = -PENAL * (E0 - Emin) * x ** (PENAL - 1) * ce
        dc = sensitivity_filter(H, Hs, x, dc)
        x = oc_update(x, dc, volfrac, problem.passive)
    return x, history


# -- the CalculiX loop ------------------------------------------------------
def _fmt(v):
    return "%.9g" % float(v)


def write_deck(path, problem, E, nu=0.3, thickness=1.0, scale=1.0, loads=None):
    """CPS4 plane-stress deck, one material per element. Node (i, j) sits at (i, -j)*scale."""
    nelx, nely = problem.nelx, problem.nely
    lines = ["*HEADING", "IDRIS Carve", "*NODE, NSET=NALL"]
    for i in range(nelx + 1):
        for j in range(nely + 1):
            lines.append("%d, %s, %s, 0" % (problem.node(i, j) + 1, _fmt(i * scale), _fmt(-j * scale)))
    lines.append("*ELEMENT, TYPE=CPS4, ELSET=EALL")
    for ex in range(nelx):
        for ey in range(nely):
            e = ex * nely + ey
            ll, lr = problem.node(ex, ey + 1), problem.node(ex + 1, ey + 1)
            ur, ul = problem.node(ex + 1, ey), problem.node(ex, ey)
            lines.append("%d, %d, %d, %d, %d" % (e + 1, ll + 1, lr + 1, ur + 1, ul + 1))
    for e in range(problem.n_el):
        lines += ["*ELSET, ELSET=E%d" % (e + 1), str(e + 1)]
    for e in range(problem.n_el):
        lines += ["*MATERIAL, NAME=M%d" % (e + 1), "*ELASTIC", "%s, %s" % (_fmt(E[e]), _fmt(nu)),
                  "*SOLID SECTION, ELSET=E%d, MATERIAL=M%d" % (e + 1, e + 1), _fmt(thickness)]
    lines += ["*STEP", "*STATIC", "*BOUNDARY"]
    for d in problem.fixed:
        lines.append("%d, %d, %d, 0.0" % (d // 2 + 1, d % 2 + 1, d % 2 + 1))
    lines.append("*CLOAD")
    for d, v in sorted((loads if loads is not None else problem.loads).items()):
        lines.append("%d, %d, %s" % (d // 2 + 1, d % 2 + 1, _fmt(v)))
    lines += ["*NODE FILE", "U", "*EL FILE", "S", "*EL PRINT, ELSET=EALL", "ELSE", "*END STEP"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")


_ROW = re.compile(r"^\s*(\d+)\s+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*$")


def element_energies(dat_text, n_el):
    """Element internal energies from the last ELSE block of the .dat file."""
    blocks = dat_text.split("internal energy")
    if len(blocks) < 2:
        raise ValueError("CalculiX printed no element energies (ELSE)")
    out = np.zeros(n_el)
    seen = 0
    for line in blocks[-1].splitlines()[1:]:
        m = _ROW.match(line)
        if not m:
            if seen:
                break
            continue
        e = int(m.group(1)) - 1
        if 0 <= e < n_el:
            out[e] = float(m.group(2))
            seen += 1
    if seen < n_el:
        raise ValueError("CalculiX printed energies for %d of %d elements" % (seen, n_el))
    return out


def solve_ccx(problem, E, cfg, nu=0.3, thickness=1.0, scale=1.0, loads=None, stress=False):
    ok, reason = sl._binaries()
    if not ok:
        raise ValueError(reason)
    workdir = tempfile.mkdtemp(prefix="idris-carve-")
    try:
        inp = os.path.join(workdir, "job.inp")
        write_deck(inp, problem, E, nu, thickness, scale, loads)
        proc = subprocess.run([shutil.which("ccx"), "-i", "job"], cwd=workdir, capture_output=True,
                              text=True, timeout=cfg.timeout_s)
        out = proc.stdout + proc.stderr
        if proc.returncode != 0 or "*error" in out.lower():
            lines = [l.strip() for l in out.splitlines() if "error" in l.lower()] or out.splitlines()[-4:]
            raise ValueError("CalculiX stopped: " + " | ".join(lines[-4:]))
        energy = element_energies(open(os.path.join(workdir, "job.dat"), errors="replace").read(),
                                  problem.n_el)
        vm = None
        if stress:
            data = frd.parse(os.path.join(workdir, "job.frd"))
            vm = max(frd.von_mises(v) for v in frd.stress(data).values())
        return energy, vm
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def carve_ccx(problem, volfrac, rmin, iterations, cfg, E0=1.0, nu=0.3):
    """The top88 loop with CalculiX in place of the numpy solve."""
    H, Hs = filter_matrix(problem, rmin)
    x = np.full(problem.n_el, volfrac)
    x[problem.passive] = 0.0
    if len(problem.passive):
        x[np.setdiff1d(np.arange(problem.n_el), problem.passive)] = volfrac * problem.n_el / (problem.n_el - len(problem.passive))
    history = []
    Emin = EMIN_RATIO * E0
    for _ in range(iterations):
        E = Emin + x ** PENAL * (E0 - Emin)
        U, _ = solve_ccx(problem, E, cfg, nu)
        ce = 2.0 * U / E
        history.append(float(2.0 * U.sum()))
        dc = -PENAL * (E0 - Emin) * x ** (PENAL - 1) * ce
        dc = sensitivity_filter(H, Hs, x, dc)
        x = oc_update(x, dc, volfrac, problem.passive)
    return x, history


# -- rebuild ----------------------------------------------------------------
def rebuild_stl(problem, x, thickness, scale=1.0, threshold=0.5):
    """ASCII STL of the kept squares extruded to `thickness` (only the outer faces)."""
    keep = (x > threshold).reshape(problem.nelx, problem.nely)
    tris = []

    def quad(a, b, c, d):
        tris.append((a, b, c))
        tris.append((a, c, d))
    for ex in range(problem.nelx):
        for ey in range(problem.nely):
            if not keep[ex, ey]:
                continue
            x0, x1 = ex * scale, (ex + 1) * scale
            y0, y1 = -(ey + 1) * scale, -ey * scale
            z0, z1 = 0.0, thickness
            quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))
            quad((x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0))
            if ex == 0 or not keep[ex - 1, ey]:
                quad((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0))
            if ex == problem.nelx - 1 or not keep[ex + 1, ey]:
                quad((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1))
            if ey == problem.nely - 1 or not keep[ex, ey + 1]:
                quad((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1))
            if ey == 0 or not keep[ex, ey - 1]:
                quad((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0))
    out = ["solid idris_carve"]
    for a, b, c in tris:
        n = np.cross(np.subtract(b, a), np.subtract(c, a))
        n = n / (np.linalg.norm(n) or 1.0)
        out.append("facet normal %g %g %g\n outer loop\n  vertex %g %g %g\n  vertex %g %g %g\n"
                   "  vertex %g %g %g\n endloop\nendfacet" % (tuple(n) + tuple(a) + tuple(b) + tuple(c)))
    out.append("endsolid idris_carve")
    return "\n".join(out) + "\n", int(keep.sum())


def rebuilt_check(problem, x, cfg, E, nu, thickness, scale, loads, yield_mpa, required):
    """Solve the kept squares at full stiffness (removed ones at Emin) with the real load."""
    keep = x > 0.5
    Evec = np.where(keep, E, E * EMIN_RATIO)
    _, vm = solve_ccx(problem, Evec, cfg, nu, thickness, scale, loads, stress=True)
    sf = yield_mpa / vm if vm and vm > 0 else None
    return {"max_von_mises_mpa": round(float(vm), 3) if vm is not None else None,
            "safety_factor": round(sf, 3) if sf is not None else None, "required": required,
            "pass": bool(sf is not None and sf >= required),
            "note": "stress at the stair-step edges of the rebuilt squares is over-estimated, "
                    "which errs on the safe side"}


# -- benchmarks -------------------------------------------------------------
def _compare(problem, volfrac, rmin, iterations, cfg):
    xr, hr = top88(problem, volfrac, rmin, iterations)
    xc, hc = carve_ccx(problem, volfrac, rmin, iterations, cfg)
    dx = float(np.max(np.abs(xr - xc)))
    return {"measured": hc[-1], "reference": hr[-1], "unit": "compliance (E = 1, F = 1)",
            "elements": problem.n_el, "also": dx <= 0.05,
            "extra": {"max_density_difference": round(dx, 5), "iterations": iterations,
                      "compliance_first": [round(hr[0], 4), round(hc[0], 4)],
                      "volume_fraction": round(float(xc.mean()), 4),
                      "reference_code": "top88 (Andreassen et al. 2011), sensitivity filter, ported to numpy"}}


def _mbb(cfg):
    return _compare(mbb(60, 20), 0.5, 1.5, 30, cfg)


def _lbracket(cfg):
    return _compare(l_bracket(40, 16), 0.4, 1.5, 30, cfg)


def _too_little(cfg):
    """Wrong case on purpose: 5 % material for a load the part cannot carry.

    A 60 x 20 mm steel MBB half-beam, 5 mm thick, 6 kN, yield 355 MPa. With 5 % material
    the rebuilt part must fail the safety factor and must not be offered.
    """
    p = mbb(60, 20)
    x, _ = carve_ccx(p, 0.05, 1.5, 25, cfg)
    loads = {d: v * 6000.0 for d, v in p.loads.items()}
    check = rebuilt_check(p, x, cfg, 210000.0, 0.3, 5.0, 1.0, loads, 355.0, FOS_REQUIRED)
    offered = check["pass"]
    return {"measured": 0.0 if offered else 1.0, "reference": 1.0, "unit": "not offered",
            "extra": check}


BENCHMARKS = (
    ("mbb_beam_vs_top88", _mbb, 1.0,
     "half MBB beam 60 x 20, volfrac 0.5, p 3, rmin 1.5, 30 iterations: compliance and densities vs top88"),
    ("l_bracket_vs_top88", _lbracket, 1.0,
     "L-bracket 40 x 40 with a 24 x 24 void, volfrac 0.4: compliance and densities vs top88"),
    ("wrong_case_too_little_material", _too_little, 0.0,
     "5 % material under 6 kN: the rebuilt part fails the safety factor and is not offered"),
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
                    error = abs(r["measured"] - r["reference"]) / max(abs(r["reference"]), 1e-9) * 100.0
                    cases.append({"name": name, "description": description,
                                  "reference": round(r["reference"], 6), "measured": round(r["measured"], 6),
                                  "unit": r["unit"], "error_pct": round(error, 3), "tolerance_pct": tolerance,
                                  "passed": bool(error <= tolerance and r.get("also", True) is not False),
                                  "elements": r.get("elements"), "extra": r.get("extra"),
                                  "seconds": round(time.time() - started, 2)})
                except Exception as ex:
                    cases.append({"name": name, "description": description, "passed": False,
                                  "tolerance_pct": tolerance, "error": "%s: %s" % (type(ex).__name__, ex),
                                  "seconds": round(time.time() - started, 2)})
            _gate_cache = {"validated": all(c["passed"] for c in cases), "benchmarks": cases}
            _gate_cache["reason"] = "" if _gate_cache["validated"] else \
                "benchmark gate failed: " + ", ".join(c["name"] for c in cases if not c["passed"])
        return _gate_cache


# -- requests ---------------------------------------------------------------
EDGES = ("left", "right", "top", "bottom")


def _problem_from(payload):
    dom = payload.get("domain") or {}
    try:
        width, height = float(dom["width_mm"]), float(dom["height_mm"])
        thickness = float(dom["thickness_mm"])
        nelx = int(dom.get("nelx") or 60)
    except (KeyError, TypeError, ValueError):
        raise ValueError("domain needs width_mm, height_mm, thickness_mm (and nelx)")
    if min(width, height, thickness) <= 0 or not (10 <= nelx <= 200):
        raise ValueError("domain sizes must be positive and nelx between 10 and 200")
    scale = width / nelx
    nely = max(4, int(round(height / scale)))
    probe = Problem(nelx, nely, [], {})
    fixed = []
    for s in payload.get("supports") or []:
        edge = s.get("edge")
        if edge not in EDGES:
            raise ValueError("support edge must be one of %s" % (EDGES,))
        dofs = [int(d) for d in s.get("dofs", [1, 2])]
        if edge in ("left", "right"):
            i = 0 if edge == "left" else nelx
            nodes = [probe.node(i, j) for j in range(nely + 1)]
        else:
            j = 0 if edge == "top" else nely
            nodes = [probe.node(i, j) for i in range(nelx + 1)]
        for n in nodes:
            fixed += [2 * n + d - 1 for d in dofs if d in (1, 2)]
    if not fixed:
        raise ValueError("supports are required (edge + dofs)")
    loads = {}
    for item in payload.get("loads") or []:
        px, py = [float(v) for v in item["point_mm"]]
        i = int(round(px / scale))
        j = int(round((height - py) / scale))
        if not (0 <= i <= nelx and 0 <= j <= nely):
            raise ValueError("load point %s is outside the domain" % item["point_mm"])
        fx, fy = [float(v) for v in item["force_n"][:2]]
        n = probe.node(i, j)
        loads[2 * n] = loads.get(2 * n, 0.0) + fx
        loads[2 * n + 1] = loads.get(2 * n + 1, 0.0) + fy
    if not loads:
        raise ValueError("loads are required (point_mm + force_n)")
    unit = {d: v / max(abs(v) for v in loads.values()) for d, v in loads.items()}
    return Problem(nelx, nely, fixed, unit), scale, thickness, loads


def run(payload, cfg):
    gate = _gate(cfg)
    problem, scale, thickness, loads = _problem_from(payload)
    material = sl._material(payload.get("material"))
    volfrac = float(payload.get("volume_fraction") or 0)
    if not (0.05 <= volfrac <= 0.95):
        raise ValueError("volume_fraction between 0.05 and 0.95 is required")
    if not material.get("yield_mpa"):
        raise ValueError("material.yield_mpa is required: the rebuilt part is judged on it")
    if not gate.get("validated"):
        return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                "reason": "the topology benchmark gate has not passed on this worker: "
                          + (gate.get("reason") or "not run"), "benchmarks": gate.get("benchmarks", [])}
    iterations = int((payload.get("options") or {}).get("iterations") or 40)
    rmin = float((payload.get("options") or {}).get("rmin") or 1.5)
    x, history = carve_ccx(problem, volfrac, rmin, iterations, cfg)
    stl, kept = rebuild_stl(problem, x, thickness, scale)
    check = rebuilt_check(problem, x, cfg, material["E_mpa"], material["nu"], thickness, scale, loads,
                          material["yield_mpa"], float((payload.get("options") or {}).get("fos_required")
                                                       or FOS_REQUIRED))
    mass_ratio = kept / problem.n_el
    offered = check["pass"] and mass_ratio < 1.0
    return {"ok": True, "analysis": ANALYSIS, "method": "SIMP p 3, sensitivity filter, OC (top88), CalculiX CPS4",
            "iterations": iterations, "compliance_history": [round(c, 6) for c in history],
            "density": [round(float(v), 4) for v in x], "grid": [problem.nelx, problem.nely],
            "element_mm": scale, "mass_ratio": round(mass_ratio, 4), "rebuilt": check,
            "offered": offered, "dfm_required": True,
            "stl_b64": base64.b64encode(stl.encode()).decode(),
            "note": "not offered until the rebuilt part passes the safety factor here and the DFM check "
                    "on the API side",
            "not_checked": ["3D topology (this version optimises a plate in plane stress)",
                            "fatigue, buckling and manufacturing constraints in the optimisation"],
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
