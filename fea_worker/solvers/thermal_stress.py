"""IDRIS Heatstress (#3): thermal stress, a temperature field fed into the static solve.

The temperature comes either as a uniform operating temperature or from the steady
thermal analysis (`thermal_steady`) solved on the very same mesh. The static step
then carries the thermal strain alpha * (T - T0) through CalculiX's own
`*EXPANSION`, `*INITIAL CONDITIONS, TYPE=TEMPERATURE` and `*TEMPERATURE`
(see deck.write_static), so no thermal load is converted by hand.

Rules this module keeps, the same as the rest of the worker:

* a material without an expansion coefficient is refused. A thermal-stress run
  with alpha missing would otherwise report zero stress, which reads as "safe";
* the thermal field must sit on the same nodes as the static mesh. If gmsh did not
  return the same mesh twice, the run is refused instead of interpolated quietly;
* nothing is published before the benchmark gate (free bar, clamped bar, NAFEMS
  LE11) has passed on this worker;
* the fit change at temperature is free thermal growth of each part only, and says
  so: the contact pressure itself is the press-fit solver's job.

Units: mm, N, MPa, tonne, s; temperature in degrees C (only differences matter).
"""
from __future__ import annotations

import math
import shutil
import tempfile
import threading
import time

import numpy as np

from .. import capabilities
from .. import mesh as meshing
from . import static_linear as sl
from . import thermal_steady as ts

ANALYSIS = "thermal_stress"
FOS_REQUIRED = sl.FOS_REQUIRED

# Expansion coefficients with the clause they come from. E, nu and yield are the
# static solver's own table, so both analyses read one set of elastic numbers.
ALPHA = {
    "steel": (12e-6, "EN 1993-1-1:2005, 3.2.6: alpha = 12e-6 per K for structural steel"),
    "steel-4140": (12e-6, "EN 1993-1-1:2005, 3.2.6: alpha = 12e-6 per K (carbon and low-alloy steel)"),
    "stainless": (16e-6, "EN 1993-1-4:2006, Table 2.3: alpha = 16e-6 per K, austenitic 1.4301 (304), 20-100 C"),
    "aluminium": (23e-6, "EN 1999-1-1:2007, 3.2.5: alpha = 23e-6 per K for aluminium alloys"),
    "aluminum": (23e-6, "EN 1999-1-1:2007, 3.2.5: alpha = 23e-6 per K for aluminium alloys"),
}

_gate_cache = None
_gate_lock = threading.Lock()


# -- request validation ------------------------------------------------------
def _material(value):
    """The static material plus alpha_per_k. A missing alpha is an error, never 0."""
    base = sl._material(value)
    if isinstance(value, str):
        key = value.strip().lower().replace(" ", "-")
        if key not in ALPHA:
            raise ValueError("no expansion coefficient is on file for '%s'; send the material as "
                             "an object with alpha_per_k and its source" % value)
        alpha, source = ALPHA[key]
        base["alpha_per_k"] = alpha
        base["alpha_source"] = source
        return base
    raw = value.get("alpha_per_k", value.get("alpha"))
    if raw in (None, ""):
        raise ValueError("material.alpha_per_k is required for a thermal stress run: without it "
                         "the thermal strain would be zero and so would the stress")
    try:
        alpha = float(raw)
    except (TypeError, ValueError):
        raise ValueError("material.alpha_per_k must be a number (per kelvin)")
    if not (alpha > 0) or alpha > 1e-3:
        raise ValueError("material.alpha_per_k must be positive and per kelvin (e.g. 12e-6)")
    base["alpha_per_k"] = alpha
    base["alpha_source"] = str(value.get("alpha_source") or "given by the caller, source not stated")
    return base


def _temperature(payload):
    raw = payload.get("temperature")
    if not isinstance(raw, dict):
        raise ValueError('temperature is required: {"reference_C": 20, "uniform_C": 120} or '
                         '{"reference_C": 20, "thermal": {material, conditions}}')
    if raw.get("reference_C") is None:
        raise ValueError("temperature.reference_C (the stress-free temperature) is required")
    reference = float(raw["reference_C"])
    if raw.get("uniform_C") is not None:
        return {"kind": "uniform", "reference_c": reference, "uniform_c": float(raw["uniform_C"])}
    if isinstance(raw.get("thermal"), dict):
        thermal = dict(raw["thermal"])
        for key in ("geometry", "box_mm", "step_b64", "stl_b64", "mesh", "size_mm"):
            if key in payload and key not in thermal:
                thermal[key] = payload[key]
        return {"kind": "thermal", "reference_c": reference, "spec": ts._spec(thermal)}
    raise ValueError("temperature needs uniform_C or a thermal block")


def _fit(raw, temperature):
    """Diametral interference at the operating temperature from free thermal growth.

    delta_op = delta_0 + d * (alpha_shaft * (T_shaft - T0) - alpha_housing * (T_housing - T0)).
    Positive interference means the shaft is bigger than the bore.
    """
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise ValueError("fit must be an object")
    try:
        d = float(raw["diameter_mm"])
        delta0 = float(raw["interference_um"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("fit needs diameter_mm and interference_um (at the reference temperature)")
    t0 = temperature["reference_c"]
    shaft = _material(raw.get("shaft_material"))
    housing = _material(raw.get("housing_material"))
    try:
        ts_c = float(raw["shaft_C"])
        th_c = float(raw["housing_C"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("fit needs shaft_C and housing_C, the operating temperatures of each part")
    growth_um = d * (shaft["alpha_per_k"] * (ts_c - t0) - housing["alpha_per_k"] * (th_c - t0)) * 1000.0
    out = delta0 + growth_um
    return {
        "diameter_mm": d,
        "interference_at_reference_um": round(delta0, 3),
        "change_um": round(growth_um, 3),
        "interference_at_operating_um": round(out, 3),
        "loose": out < 0,
        "origin": "computed",
        "formula": "delta_0 + d*(alpha_shaft*(T_shaft - T0) - alpha_housing*(T_housing - T0))",
        "alpha_sources": {"shaft": shaft["alpha_source"], "housing": housing["alpha_source"]},
        "scope": "free thermal growth of each part; the contact pressure and the stress it "
                 "causes come from the press-fit (Lame) check, not from here",
    }


def _spec(payload):
    temperature = _temperature(payload)
    material = _material(payload.get("material"))
    probe = dict(payload)
    probe["material"] = {k: material[k] for k in ("E_mpa", "nu") if k in material}
    probe["material"]["yield_mpa"] = material.get("yield_mpa")
    probe["material"]["name"] = material.get("name")
    has_loads = bool(payload.get("loads") or payload.get("load"))
    if not has_loads:
        probe["loads"] = [{"face": {}, "force_n": [0.0, 0.0, 0.0]}]
    spec = sl._spec(probe)
    if not has_loads:
        spec["loads"] = []
    spec["material"] = material
    spec["analysis"] = ANALYSIS
    if temperature["kind"] == "thermal" and spec.get("refine"):
        raise ValueError("mesh.refine cannot be combined with a thermal temperature field: the "
                         "thermal solve meshes without it, so the nodes would not match")
    spec["temperature"] = temperature
    spec["thermal"] = _hook(temperature)
    spec["fit"] = _fit(payload.get("fit"), temperature)
    return spec


# -- the temperature field on the mesh --------------------------------------
def _hook(temperature):
    def field(m, workdir, size_mm):
        if temperature["kind"] == "uniform":
            values = {i: temperature["uniform_c"] for i in range(len(m.nodes))}
        else:
            values = _thermal_on(m, temperature["spec"], workdir, size_mm, field.cfg)
        return {"alpha": field.alpha, "reference_c": temperature["reference_c"],
                "temperatures": values}
    field.alpha = None
    field.cfg = None
    return field


def _thermal_on(m, tspec, workdir, size_mm, cfg):
    sub = tempfile.mkdtemp(prefix="idris-heat-", dir=workdir)
    result = ts._solve(tspec, size_mm, cfg, sub)
    if result.mesh.nodes.shape != m.nodes.shape or \
            not np.allclose(result.mesh.nodes, m.nodes, atol=1e-6):
        raise ValueError("the thermal and the static mesh differ, so the temperature cannot be "
                         "carried node for node; nothing was interpolated")
    return {int(k): float(v) for k, v in result.temp.items()}


def _solve(spec, size_mm, cfg, workdir):
    spec["thermal"].alpha = spec["material"]["alpha_per_k"]
    spec["thermal"].cfg = cfg
    return sl._solve(spec, size_mm, cfg, workdir)


# -- checks and answer ------------------------------------------------------
def _self_equilibrium(result):
    """A free thermal load has no resultant: the reactions must sum to zero."""
    total = np.zeros(3)
    scale = 0.0
    for dof in (1, 2, 3):
        for node in result.fixed.get(dof, ()):
            force = result.reactions.get(int(node))
            if force:
                total[dof - 1] += float(force[dof - 1])
                scale = max(scale, abs(float(force[dof - 1])))
    applied = result.applied
    total = total + applied
    magnitude = max(scale, float(np.linalg.norm(applied)), 1e-9)
    error = float(np.linalg.norm(total)) / magnitude * 100.0
    return {"resultant_n": [round(float(v), 4) for v in total],
            "largest_reaction_n": round(scale, 4),
            "error_pct": round(error, 4),
            "pass": error < 0.5 if scale > 1e-6 or np.linalg.norm(applied) > 0 else None,
            "note": "the thermal strain is self-balanced; reactions plus applied loads must sum to zero"}


NOT_CHECKED = [
    "temperature-dependent E, alpha and yield (one value each, at room temperature)",
    "transient temperature and thermal shock",
    "creep and relaxation at temperature",
    "contact between parts and the press-fit pressure (use the press-fit check)",
    "plasticity and residual stress",
    "fatigue under thermal cycling",
]


def _answer(spec, first, second=None):
    out = sl._answer(spec, first, second)
    out["analysis"] = ANALYSIS
    out["equilibrium"] = _self_equilibrium(first)
    temps = list((first.thermal or {}).get("temperatures", {}).values())
    out["temperature"] = {
        "source": spec["temperature"]["kind"],
        "reference_c": spec["temperature"]["reference_c"],
        "min_c": round(min(temps), 4) if temps else None,
        "max_c": round(max(temps), 4) if temps else None,
        "alpha_per_k": spec["material"]["alpha_per_k"],
        "alpha_source": spec["material"]["alpha_source"],
    }
    if spec.get("fit"):
        out["fit_at_temperature"] = spec["fit"]
    out["not_checked"] = NOT_CHECKED
    warnings = [w for w in out.get("warnings", []) if "reactions do not balance" not in w]
    if out["equilibrium"]["pass"] is False:
        warnings.append("the reactions do not sum to zero; check the constraints")
    out["warnings"] = warnings
    return out


def run(payload, cfg):
    gate = _gate(cfg)
    spec = _spec(payload)
    if not gate.get("validated"):
        return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                "reason": "the thermal-stress benchmark gate has not passed on this worker: "
                          + (gate.get("reason") or "not run"),
                "benchmarks": gate.get("benchmarks", [])}
    workdir = tempfile.mkdtemp(prefix="idris-fea-")
    try:
        first = _solve(spec, spec["size_mm"], cfg, workdir)
        second = None
        if spec["convergence"] and len(first.mesh.tets) * 4 <= cfg.max_elements \
                and first.seconds < cfg.timeout_s / 3.0:
            try:
                second = _solve(spec, spec["size_mm"] * 0.7, cfg, workdir)
            except Exception:
                second = None
        return _answer(spec, first, second)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# -- benchmark gate ---------------------------------------------------------
BAR = (100.0, 10.0, 10.0)
BAR_STEEL = {"name": "benchmark steel", "E_mpa": 210000.0, "nu": 0.3,
             "alpha_per_k": 12e-6, "alpha_source": "benchmark value"}
BAR_DT = (20.0, 120.0)


def _nearest(point, what):
    target = np.asarray(point, dtype=float)

    def select(m):
        node = int(np.argmin(np.linalg.norm(m.nodes - target, axis=1)))
        if np.linalg.norm(m.nodes[node] - target) > 1e-6:
            raise meshing.MeshError("no node sits at %s (%s)" % (point, what))
        return meshing.Selection(np.array([node]), np.zeros(0, dtype=int), 0.0)
    return select


def _bar_spec(constraints):
    temperature = {"kind": "uniform", "reference_c": BAR_DT[0], "uniform_c": BAR_DT[1]}
    return {"builder": meshing.box_builder(*BAR), "material": dict(BAR_STEEL),
            "constraints": constraints, "loads": [], "order": 2, "yield_mpa": None,
            "fos_required": FOS_REQUIRED, "analysis": ANALYSIS,
            "temperature": temperature, "thermal": _hook(temperature)}


def _run_bench(spec, size, cfg):
    workdir = tempfile.mkdtemp(prefix="idris-bench-")
    try:
        return _solve(spec, size, cfg, workdir)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _free_bar(cfg):
    """A free bar heated uniformly: it grows alpha*dT*L and carries no stress.

    3-2-1 support at three corners removes the rigid-body motion without holding
    the expansion back. Reference: L * alpha * dT = 100 * 12e-6 * 100 = 0.12 mm.
    """
    L, W, H = BAR
    spec = _bar_spec([
        {"selector": _nearest((0, 0, 0), "origin"), "dofs": [1, 2, 3]},
        {"selector": _nearest((L, 0, 0), "far corner"), "dofs": [2, 3]},
        {"selector": _nearest((0, W, 0), "side corner"), "dofs": [3]},
    ])
    result = _run_bench(spec, 5.0, cfg)
    far = int(np.argmin(np.linalg.norm(result.mesh.nodes - np.array([L, 0, 0]), axis=1)))
    measured = float(result.disp[far][0])
    reference = L * BAR_STEEL["alpha_per_k"] * (BAR_DT[1] - BAR_DT[0])
    return {"measured": measured, "reference": reference, "unit": "mm",
            "elements": int(len(result.mesh.tets)),
            "extra": {"max_von_mises_mpa": round(result.max_vm_mpa, 6),
                      "restrained_stress_mpa": round(BAR_STEEL["E_mpa"] * BAR_STEEL["alpha_per_k"]
                                                     * (BAR_DT[1] - BAR_DT[0]), 3)},
            # zero stress is the other half of the benchmark: below 0.1 % of E*alpha*dT
            "also": result.max_vm_mpa <= 1e-3 * BAR_STEEL["E_mpa"] * BAR_STEEL["alpha_per_k"]
            * (BAR_DT[1] - BAR_DT[0])}


def _clamped_bar(cfg):
    """Axial expansion fully held, lateral free: sigma_xx = -E*alpha*dT = -252 MPa.

    ux = 0 on both end faces; uy = 0 on the y = 0 face and uz = 0 on the z = 0 face
    are rollers that leave the cross-section free to grow, so the state is uniaxial
    and uniform and the closed form holds exactly.
    """
    L, W, H = BAR
    spec = _bar_spec([
        {"selector": sl._node_selector(lambda x: x[:, 0] < 1e-6, "x = 0"), "dofs": [1]},
        {"selector": sl._node_selector(lambda x: x[:, 0] > L - 1e-6, "x = L"), "dofs": [1]},
        {"selector": sl._node_selector(lambda x: x[:, 1] < 1e-6, "y = 0"), "dofs": [2]},
        {"selector": sl._node_selector(lambda x: x[:, 2] < 1e-6, "z = 0"), "dofs": [3]},
    ])
    result = _run_bench(spec, 5.0, cfg)
    sxx = [result.stress[n][0] for n in result.stress]
    measured = float(np.mean(sxx))
    reference = -BAR_STEEL["E_mpa"] * BAR_STEEL["alpha_per_k"] * (BAR_DT[1] - BAR_DT[0])
    return {"measured": measured, "reference": reference, "unit": "MPa",
            "elements": int(len(result.mesh.tets)),
            "extra": {"sxx_spread_mpa": round(float(np.max(sxx) - np.min(sxx)), 4)}}


# NAFEMS LE11 (TNSB Rev. 3, 1990): solid cylinder / taper / sphere, quarter model.
# Geometry in the r-z plane, metres in the benchmark, millimetres here: the region
# (disk R1400 union polygon P1) minus disk R1000, cut to r in [707.1, 1400],
# z in [0, 1790], revolved 90 degrees about z. P1 = (707.1, 700), (1212.4, 700),
# (1000, 1390), (1000, 1790), (707.1, 1790). E = 210 GPa, nu = 0.3,
# alpha = 2.3e-4 per C, T = sqrt(x^2 + y^2) + z with x, y, z in metres.
# uz = 0 on z = 0 and on the top face z = 1790, ux = 0 on x = 0, uy = 0 on y = 0.
# Target: sigma_zz = -105 MPa at A = (1000, 0, 0) mm.
# The polygon is the one printed with the FEATool LE11 model; the BCs and the target
# are the ones the Abaqus Benchmarks Guide quotes for LE11.
LE11_A = (1000.0, 0.0, 0.0)
LE11_SIZES = (90.0, 60.0)
LE11_TARGET = -105.0


def _le11_builder(gmsh):
    occ = gmsh.model.occ
    outer = occ.addDisk(0.0, 0.0, 0.0, 1400.0, 1400.0)
    inner = occ.addDisk(0.0, 0.0, 0.0, 1000.0, 1000.0)
    pts = [occ.addPoint(x, y, 0.0) for x, y in
           ((707.1, 700.0), (1212.4, 700.0), (1000.0, 1390.0), (1000.0, 1790.0), (707.1, 1790.0))]
    lines = [occ.addLine(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    poly = occ.addPlaneSurface([occ.addCurveLoop(lines)])
    joined, _ = occ.fuse([(2, outer)], [(2, poly)])
    cut, _ = occ.cut(joined, [(2, inner)])
    rect = occ.addRectangle(707.1, 0.0, 0.0, 1400.0 - 707.1, 1790.0)
    section, _ = occ.intersect(cut, [(2, rect)])
    occ.rotate(section, 0, 0, 0, 1, 0, 0, math.pi / 2.0)
    occ.revolve(section, 0, 0, 0, 0, 0, 1, math.pi / 2.0)
    occ.synchronize()
    volumes = gmsh.model.getEntities(3)
    if not volumes:
        raise meshing.MeshError("the LE11 section did not revolve into a solid")


def _le11_hook():
    temperature = {"kind": "field", "reference_c": 0.0}

    def field(m, workdir, size_mm):
        r = np.sqrt(m.nodes[:, 0] ** 2 + m.nodes[:, 1] ** 2)
        values = (r + m.nodes[:, 2]) / 1000.0
        return {"alpha": field.alpha, "reference_c": 0.0,
                "temperatures": {i: float(v) for i, v in enumerate(values)}}
    field.alpha = None
    return temperature, field


def _le11(cfg):
    temperature, hook = _le11_hook()
    tol = 1e-3
    spec = {
        "builder": _le11_builder,
        "material": {"name": "LE11", "E_mpa": 210000.0, "nu": 0.3, "alpha_per_k": 2.3e-4,
                     "alpha_source": "NAFEMS LE11"},
        "constraints": [
            {"selector": sl._node_selector(lambda x: np.abs(x[:, 0]) < tol, "x = 0"), "dofs": [1]},
            {"selector": sl._node_selector(lambda x: np.abs(x[:, 1]) < tol, "y = 0"), "dofs": [2]},
            {"selector": sl._node_selector(lambda x: (np.abs(x[:, 2]) < tol)
                                           | (np.abs(x[:, 2] - 1790.0) < tol), "z = 0 and z = 1790"),
             "dofs": [3]},
        ],
        "loads": [], "order": 2, "yield_mpa": None, "fos_required": FOS_REQUIRED,
        "analysis": ANALYSIS, "temperature": temperature, "thermal": hook,
        "refine": [{"point": np.array(LE11_A), "size_mm": 15.0, "radius_mm": 150.0}],
    }
    levels = []
    result = None
    for size in LE11_SIZES:
        result = _run_bench(spec, size, cfg)
        node = int(np.argmin(np.linalg.norm(result.mesh.nodes - np.array(LE11_A), axis=1)))
        szz = float(result.stress[node][2])
        levels.append({"size_mm": size, "elements": int(len(result.mesh.tets)),
                       "szz_at_a_mpa": round(szz, 4),
                       "error_pct": round(abs(szz - LE11_TARGET) / abs(LE11_TARGET) * 100.0, 3),
                       "node_distance_mm": round(float(np.linalg.norm(result.mesh.nodes[node]
                                                                      - np.array(LE11_A))), 3)})
    return {"measured": levels[-1]["szz_at_a_mpa"], "reference": LE11_TARGET, "unit": "MPa",
            "elements": levels[-1]["elements"], "levels": levels}


BENCHMARKS = (
    ("free_bar_growth", _free_bar, 0.5,
     "100 x 10 x 10 mm steel bar, +100 C, free: grows L*alpha*dT = 0.12 mm with no stress"),
    ("clamped_bar_stress", _clamped_bar, 1.0,
     "same bar, axial growth held: sigma_xx = -E*alpha*dT = -252 MPa"),
    ("nafems_le11", _le11, 3.0,
     "NAFEMS LE11 cylinder/taper/sphere, T = r + z: sigma_zz at A = -105 MPa"),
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
                    passed = error <= tolerance and r.get("also", True) is not False
                    case = {"name": name, "description": description,
                            "reference": round(r["reference"], 6), "measured": round(r["measured"], 6),
                            "unit": r["unit"], "error_pct": round(error, 3), "tolerance_pct": tolerance,
                            "passed": bool(passed), "elements": r.get("elements"),
                            "seconds": round(time.time() - started, 2)}
                    for extra in ("levels", "extra"):
                        if extra in r:
                            case[extra] = r[extra]
                    cases.append(case)
                except Exception as ex:
                    cases.append({"name": name, "description": description, "passed": False,
                                  "tolerance_pct": tolerance,
                                  "error": "%s: %s" % (type(ex).__name__, ex),
                                  "seconds": round(time.time() - started, 2)})
            _gate_cache = {"validated": all(c["passed"] for c in cases), "benchmarks": cases}
            _gate_cache["reason"] = "" if _gate_cache["validated"] else \
                "benchmark gate failed: " + ", ".join(c["name"] for c in cases if not c["passed"])
        return _gate_cache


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
