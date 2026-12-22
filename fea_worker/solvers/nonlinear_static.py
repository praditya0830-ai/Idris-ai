"""IDRIS Yield (#13): nonlinear static, bilinear plasticity and large deformation.

The material is bilinear: elastic to the yield strength, then a straight line with
the tangent modulus E_t. CalculiX wants `*PLASTIC` as true stress against plastic
strain, so the tangent modulus is turned into the plastic hardening slope
H = E * E_t / (E - E_t) and written as two points. Large deformation is `NLGEOM`.
The load goes on in increments (`*STEP, INC=...`) and the answer carries the
load-displacement history, one point per converged increment.

What is refused:

* a load beyond the plastic collapse load does not converge; the answer is then
  `not_checked` with "beyond the collapse load", never a safety factor;
* an increment cut down to the minimum is reported with CalculiX's own message,
  not hidden behind the last converged increment;
* nothing is published before the gate (bar past yield against the bilinear hand
  calculation, large-deflection cantilever against the exact elastica, the collapse
  case) has passed.

Units: mm, N, MPa, tonne, s.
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
from .. import mesh as meshing
from ..limits import check_elements
from . import static_linear as sl

ANALYSIS = "nonlinear_static"

_gate_cache = None
_gate_lock = threading.Lock()


class SolverStopped(ValueError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def classify(output, returncode):
    """None when CalculiX finished; otherwise why it stopped, in CalculiX's own words.

    A converged run also prints 'no convergence' for the iterations it cut back, so the
    words alone mean nothing: only a run that did not finish is classified.
    """
    low = (output or "").lower()
    if returncode == 0 and "job finished" in low and "*error" not in low:
        return None
    if ("increment size smaller" in low or "too many cutbacks" in low or "did not converge" in low
            or "no convergence" in low or "divergence" in low):
        return "not_converged"
    if "singular" in low or "zero pivot" in low:
        return "singular"
    return "failed"


def _tail(text, n=6):
    """CalculiX's ERROR lines, or its last lines; '____' rulers carry no information."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip() and set(l.strip()) != {"_"}]
    errors = [l for l in lines if "error" in l.lower()]
    return " | ".join((errors or lines)[-n:]) or "no output"


def hardening_slope(E, Et):
    """Plastic slope H (stress per plastic strain) from the tangent modulus E_t."""
    if not (0 <= Et < E):
        raise ValueError("tangent_mpa must be at least 0 and below E")
    return E * Et / (E - Et)


def bilinear_stress(E, sy, Et, strain):
    """Uniaxial stress at a total strain for the bilinear material (small strain)."""
    if strain <= sy / E:
        return E * strain
    H = hardening_slope(E, Et)
    return (sy + H * strain) / (1.0 + H / E)


def elastica(alpha, n=4000):
    """Exact tip of a cantilever under a vertical end load, alpha = P L^2 / (E I).

    The inextensible elastica theta'' = -alpha cos(theta), theta(0) = 0, theta'(1) = 0
    (Bisshopp & Drucker, Q. Appl. Math. 3, 1945), integrated with RK4 and shot on
    theta'(0). Returns (tip slope rad, x_tip / L, y_tip / L).
    """
    def shoot(k):
        h = 1.0 / n
        th, w, x, y = 0.0, k, 0.0, 0.0
        for _ in range(n):
            a1, b1 = w, -alpha * math.cos(th)
            a2, b2 = w + h / 2 * b1, -alpha * math.cos(th + h / 2 * a1)
            a3, b3 = w + h / 2 * b2, -alpha * math.cos(th + h / 2 * a2)
            a4, b4 = w + h * b3, -alpha * math.cos(th + h * a3)
            x += h / 6 * (math.cos(th) + 2 * math.cos(th + h / 2 * a1) + 2 * math.cos(th + h / 2 * a2)
                          + math.cos(th + h * a3))
            y += h / 6 * (math.sin(th) + 2 * math.sin(th + h / 2 * a1) + 2 * math.sin(th + h / 2 * a2)
                          + math.sin(th + h * a3))
            th += h / 6 * (a1 + 2 * a2 + 2 * a3 + a4)
            w += h / 6 * (b1 + 2 * b2 + 2 * b3 + b4)
        return w, th, x, y
    lo, hi = 0.0, alpha + 1e-9
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if shoot(mid)[0] > 0:
            hi = mid
        else:
            lo = mid
    _, th, x, y = shoot(0.5 * (lo + hi))
    return th, x, y


# -- deck -------------------------------------------------------------------
def _fmt(x):
    return "%.9g" % float(x)


def write_deck(path, m, material, boundary, cloads, nlgeom, increments=100, first=0.05, max_inc=0.1,
               min_inc=1e-5):
    element_type = "C3D10" if m.order == 2 else "C3D4"
    lines = ["*HEADING", "IDRIS nonlinear static", "*NODE, NSET=NALL"]
    for i, (x, y, z) in enumerate(m.nodes, start=1):
        lines.append("%d, %s, %s, %s" % (i, _fmt(x), _fmt(y), _fmt(z)))
    lines.append("*ELEMENT, TYPE=%s, ELSET=EALL" % element_type)
    for i, e in enumerate(m.tets, start=1):
        lines.append("%d, %s" % (i, ", ".join(str(int(n) + 1) for n in e)))
    for b, item in enumerate(boundary, start=1):
        lines.append("*NSET, NSET=B%d" % b)
        nodes = [int(n) + 1 for n in item["nodes"]]
        for i in range(0, len(nodes), 8):
            lines.append(", ".join(str(n) for n in nodes[i:i + 8]))
    lines += ["*MATERIAL, NAME=MAT", "*ELASTIC", "%s, %s" % (_fmt(material["E_mpa"]), _fmt(material["nu"]))]
    if material.get("yield_mpa") and material.get("plastic", True):
        sy = float(material["yield_mpa"])
        H = hardening_slope(material["E_mpa"], float(material.get("tangent_mpa", 0.0)))
        lines += ["*PLASTIC", "%s, 0.0" % _fmt(sy)]
        if H > 0:
            # a second point far out on the line keeps the hardening linear over any strain
            lines.append("%s, 1.0" % _fmt(sy + H))
    lines += ["*SOLID SECTION, ELSET=EALL, MATERIAL=MAT",
              "*STEP%s, INC=%d" % (", NLGEOM" if nlgeom else "", int(increments)), "*STATIC",
              "%s, 1.0, %s, %s" % (_fmt(first), _fmt(min_inc), _fmt(max_inc)), "*BOUNDARY"]
    for b, item in enumerate(boundary, start=1):
        for dof in item["dofs"]:
            lines.append("B%d, %d, %d, %s" % (b, dof, dof, _fmt(item.get("value", 0.0))))
    if cloads:
        lines.append("*CLOAD")
        for node, force in sorted(cloads.items()):
            for dof, value in enumerate(force, start=1):
                if abs(value) > 0:
                    lines.append("%d, %d, %s" % (int(node) + 1, dof, _fmt(value)))
    lines += ["*NODE FILE", "U, RF", "*EL FILE", "S, PEEQ", "*END STEP"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")


def history(path, node, dof):
    """[(step time, displacement of `node` in `dof`)] for every increment in the .frd."""
    out = []
    time_now = None
    reading = False
    with open(path, errors="replace") as fh:
        for line in fh:
            if line.startswith("  100C"):
                parts = line.split()
                try:
                    time_now = float(parts[2])
                except (IndexError, ValueError):
                    time_now = None
                continue
            if line.startswith(" -4"):
                reading = line[4:].split()[0] == "DISP"
                continue
            if line.startswith(" -3"):
                reading = False
                continue
            if reading and line.startswith(" -1"):
                try:
                    n = int(line[3:13])
                except ValueError:
                    continue
                if n == node + 1:
                    value = float(line[13 + 12 * (dof - 1): 25 + 12 * (dof - 1)].replace("D", "E"))
                    out.append((time_now, value))
    return out


def solve(m, material, boundary, cloads, cfg, nlgeom, **steps):
    ok, reason = sl._binaries()
    if not ok:
        raise ValueError(reason)
    check_elements(len(m.tets), cfg)
    workdir = tempfile.mkdtemp(prefix="idris-nl-")
    try:
        inp = os.path.join(workdir, "job.inp")
        write_deck(inp, m, material, boundary, cloads, nlgeom, **steps)
        proc = subprocess.run([shutil.which("ccx"), "-i", "job"], cwd=workdir, capture_output=True,
                              text=True, timeout=cfg.timeout_s)
        out = proc.stdout + proc.stderr
        kind = classify(out, proc.returncode)
        frd_path = os.path.join(workdir, "job.frd")
        if kind is not None or not os.path.exists(frd_path):
            raise SolverStopped(kind or "failed", "CalculiX stopped: " + _tail(out))
        data = frd.parse(frd_path)
        return data, frd_path and _copy_history(frd_path)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _copy_history(path):
    with open(path, errors="replace") as fh:
        return fh.read()


def _history_from_text(text, node, dof):
    tmp = tempfile.NamedTemporaryFile("w", suffix=".frd", delete=False)
    try:
        tmp.write(text)
        tmp.close()
        return history(tmp.name, node, dof)
    finally:
        os.unlink(tmp.name)


# -- benchmarks -------------------------------------------------------------
BAR = {"L": 100.0, "W": 10.0, "H": 10.0, "E": 210000.0, "nu": 0.3, "sy": 250.0, "Et": 2100.0, "u": 0.5}


def _bar_past_yield(cfg):
    """Uniaxial bar pulled to 0.5 % strain, bilinear E 210 GPa, yield 250, E_t 2.1 GPa.

    Rollers (ux on x = 0, uy on y = 0, uz on z = 0) keep the state uniaxial; the end is
    moved 0.5 mm. Hand calculation: sigma = (sy + H eps) / (1 + H / E), F = sigma A.
    """
    L, W, H = BAR["L"], BAR["W"], BAR["H"]
    m = meshing.geometry_mesh(meshing.box_builder(L, W, H), 5.0, 2)
    x = m.nodes
    end = np.flatnonzero(x[:, 0] > L - 1e-6)
    boundary = [{"nodes": np.flatnonzero(x[:, 0] < 1e-6), "dofs": [1]},
                {"nodes": np.flatnonzero(x[:, 1] < 1e-6), "dofs": [2]},
                {"nodes": np.flatnonzero(x[:, 2] < 1e-6), "dofs": [3]},
                {"nodes": end, "dofs": [1], "value": BAR["u"]}]
    mat = {"E_mpa": BAR["E"], "nu": BAR["nu"], "yield_mpa": BAR["sy"], "tangent_mpa": BAR["Et"]}
    data, text = solve(m, mat, boundary, {}, cfg, nlgeom=False, first=0.1, max_inc=0.1)
    rf = frd.reactions(data)
    force = sum(rf.get(int(n) + 1, (0, 0, 0))[0] for n in end)
    reference = bilinear_stress(BAR["E"], BAR["sy"], BAR["Et"], BAR["u"] / L) * W * H
    curve = _history_from_text(text, int(end[0]), 1)
    return {"measured": force, "reference": reference, "unit": "N", "elements": int(len(m.tets)),
            "extra": {"strain": BAR["u"] / L, "H_mpa": round(hardening_slope(BAR["E"], BAR["Et"]), 3),
                      "increments": len(curve)}}


CANT = {"L": 100.0, "b": 5.0, "h": 5.0, "E": 210000.0, "nu": 0.3, "alpha": 1.9}


def _large_cantilever(cfg):
    """Cantilever 100 x 5 x 5 mm, vertical end load with P L^2 / EI = 1.9, NLGEOM.

    Exact elastica: y/L = 0.4788, x/L = 0.8497 (tip slope 43.3 deg); the load keeps
    its direction (CalculiX *CLOAD). Elastic only, no plasticity.
    """
    L, b, h, E = CANT["L"], CANT["b"], CANT["h"], CANT["E"]
    inertia = b * h ** 3 / 12.0
    P = CANT["alpha"] * E * inertia / L ** 2
    m = meshing.geometry_mesh(meshing.box_builder(L, b, h), 2.5, 2)
    x = m.nodes
    root = np.flatnonzero(x[:, 0] < 1e-6)
    tip = np.flatnonzero(x[:, 0] > L - 1e-6)
    loads = {int(n): [0.0, 0.0, -P / len(tip)] for n in tip}
    mat = {"E_mpa": E, "nu": CANT["nu"], "plastic": False}
    data, _ = solve(m, mat, [{"nodes": root, "dofs": [1, 2, 3]}], loads, cfg, nlgeom=True,
                    first=0.05, max_inc=0.1, increments=200)
    disp = frd.displacement(data)
    dz = -float(np.mean([disp[int(n) + 1][2] for n in tip]))
    dx = -float(np.mean([disp[int(n) + 1][0] for n in tip]))
    _, xe, ye = elastica(CANT["alpha"])
    return {"measured": dz / L, "reference": ye, "unit": "y/L", "elements": int(len(m.tets)),
            "extra": {"x_tip_over_L": round((L - dx) / L, 5), "x_exact_over_L": round(xe, 5),
                      "load_n": round(P, 3)}}


def _collapse(cfg):
    """Wrong case on purpose: perfectly plastic cantilever at 1.3 x its collapse load.

    Collapse load P_c = M_p / L with M_p = sy b h^2 / 4. CalculiX cannot converge past it;
    the gate passes only if the stop is classified as not_converged, never if a
    displacement comes out.
    """
    L, b, h = 50.0, 5.0, 5.0
    sy = 250.0
    Pc = sy * b * h * h / 4.0 / L
    m = meshing.geometry_mesh(meshing.box_builder(L, b, h), 2.5, 2)
    x = m.nodes
    root = np.flatnonzero(x[:, 0] < 1e-6)
    tip = np.flatnonzero(x[:, 0] > L - 1e-6)
    loads = {int(n): [0.0, 0.0, -1.3 * Pc / len(tip)] for n in tip}
    mat = {"E_mpa": 210000.0, "nu": 0.3, "yield_mpa": sy, "tangent_mpa": 0.0}
    try:
        solve(m, mat, [{"nodes": root, "dofs": [1, 2, 3]}], loads, cfg, nlgeom=False,
              first=0.1, max_inc=0.1, increments=60, min_inc=1e-4)
    except SolverStopped as ex:
        ok = ex.kind == "not_converged"
        return {"measured": 1.0 if ok else 0.0, "reference": 1.0, "unit": "stopped",
                "extra": {"kind": ex.kind, "collapse_load_n": round(Pc, 3), "message": str(ex)[:300]}}
    return {"measured": 0.0, "reference": 1.0, "unit": "stopped",
            "extra": {"kind": None, "message": "CalculiX converged beyond the collapse load"}}


BENCHMARKS = (
    ("bar_past_yield", _bar_past_yield, 1.0,
     "bar pulled to 0.5 % strain, bilinear 250 MPa / E_t 2.1 GPa: force against the hand calculation"),
    ("large_deflection_cantilever", _large_cantilever, 3.0,
     "cantilever with P L^2 / EI = 1.9, NLGEOM: tip y/L against the exact elastica (0.4788)"),
    ("wrong_case_collapse", _collapse, 0.0,
     "perfectly plastic cantilever at 1.3 x the collapse load: must not converge"),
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
                    case = {"name": name, "description": description,
                            "reference": round(r["reference"], 6), "measured": round(r["measured"], 6),
                            "unit": r["unit"], "error_pct": round(error, 3), "tolerance_pct": tolerance,
                            "passed": error <= tolerance, "elements": r.get("elements"),
                            "seconds": round(time.time() - started, 2), "extra": r.get("extra")}
                    cases.append(case)
                except Exception as ex:
                    cases.append({"name": name, "description": description, "passed": False,
                                  "tolerance_pct": tolerance, "error": "%s: %s" % (type(ex).__name__, ex),
                                  "seconds": round(time.time() - started, 2)})
            _gate_cache = {"validated": all(c["passed"] for c in cases), "benchmarks": cases}
            _gate_cache["reason"] = "" if _gate_cache["validated"] else \
                "benchmark gate failed: " + ", ".join(c["name"] for c in cases if not c["passed"])
        return _gate_cache


# -- requests ---------------------------------------------------------------
def _material(value):
    base = sl._material(value)
    raw = value if isinstance(value, dict) else {}
    if base.get("yield_mpa") in (None, 0):
        raise ValueError("a plasticity run needs yield_mpa")
    Et = raw.get("tangent_mpa")
    if Et in (None, ""):
        raise ValueError("material.tangent_mpa (the slope after yield, 0 for perfectly plastic) is "
                         "required; IDRIS does not assume a hardening")
    base["tangent_mpa"] = float(Et)
    hardening_slope(base["E_mpa"], base["tangent_mpa"])
    base["tangent_source"] = str(raw.get("tangent_source") or "given by the caller, source not stated")
    return base


def run(payload, cfg):
    gate = _gate(cfg)
    if not isinstance(payload.get("material"), dict):
        raise ValueError("material must be an object with E_mpa, nu, yield_mpa and tangent_mpa")
    material = _material(payload["material"])
    probe = dict(payload)
    spec = sl._spec(probe)
    nlgeom = bool((payload.get("options") or {}).get("nlgeom", True))
    if not gate.get("validated"):
        return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                "reason": "the nonlinear benchmark gate has not passed on this worker: "
                          + (gate.get("reason") or "not run"), "benchmarks": gate.get("benchmarks", [])}
    workdir = tempfile.mkdtemp(prefix="idris-nl-")
    try:
        builder = spec["builder"] or meshing.write_geometry_file(payload, workdir)
        m = meshing.geometry_mesh(builder, spec["size_mm"], spec["order"], spec.get("refine"))
        boundary = [{"nodes": c["selector"](m).nodes, "dofs": c["dofs"]} for c in spec["constraints"]]
        cloads = {}
        watch = None
        for load in spec["loads"]:
            if "force_n" not in load:
                raise ValueError("a nonlinear run takes force_n loads (pressure follows the surface)")
            sel = load["selector"](m)
            watch = int(sel.nodes[0]) if watch is None else watch
            for n in sel.nodes:
                cloads[int(n)] = [cloads.get(int(n), [0, 0, 0])[i] + load["force_n"][i] / len(sel.nodes)
                                  for i in range(3)]
        try:
            data, text = solve(m, material, boundary, cloads, cfg, nlgeom=nlgeom, increments=200)
        except SolverStopped as ex:
            reason = {"not_converged": "beyond the collapse load, or the increment was cut to the "
                                       "minimum: no safety factor is given",
                      "singular": "the part is not held"}.get(ex.kind, "CalculiX stopped")
            return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                    "reason": "%s (%s)" % (reason, ex), "stop": ex.kind}
        disp = frd.displacement(data)
        stress = frd.stress(data)
        vm = {n: frd.von_mises(v) for n, v in stress.items()}
        pe = data.get("PE") or {}
        peeq = max((v[0] for v in pe.get("values", {}).values() if v), default=0.0)
        curve = _history_from_text(text, watch, 3) if watch is not None else []
        return {"ok": True, "analysis": ANALYSIS, "nlgeom": nlgeom,
                "material": material,
                "max_disp_mm": round(max(float(np.linalg.norm(v)) for v in disp.values()), 6),
                "max_von_mises_mpa": round(max(vm.values()), 4),
                "max_equivalent_plastic_strain": round(float(peeq), 6),
                "yielded": bool(peeq > 0),
                "load_displacement": [{"load_fraction": t, "uz_mm": round(u, 6)} for t, u in curve],
                "safety_factor": {"value": None, "reason": "after yield a stress ratio is not a safety "
                                                          "factor; judge by plastic strain and the "
                                                          "collapse margin"},
                "not_checked": ["mesh convergence (one mesh)", "strain-rate and temperature effects",
                                "fracture and necking", "cyclic plasticity and fatigue"],
                "solver": {"ccx": capabilities.tool_version("ccx", "-v")},
                "mesh": {"elements": int(len(m.tets))}}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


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
