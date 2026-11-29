"""Steady-state heat transfer 3D: conduction, surface flux, film, generation.

Same rule as the static solver: no number is published without the check that can
invalidate it. Every answer carries

* `energy_balance` — the heat that went in (surface flux, generation, film) against
  the heat the fixed-temperature nodes carried away, summed from CalculiX's `RFL`
  reactions. A solve whose balance does not close is flagged, not hidden;
* `convergence` — the hot spot at two element sizes, because one mesh cannot say
  whether the peak is real or where the tets landed;
* `not_checked` — the physics this analysis does not model (radiation, transient,
  temperature-dependent conductivity, contact conductance, conjugate convection).

Units follow the rest of the worker: mm, tonne, s, so heat is milliwatt
(1 mW = 1 N mm / s) and conductivity in mW/(mm K) equals its value in W/(m K),
which is why the material table can carry the handbook numbers unchanged.
A Celsius scale is fine as long as the film sink uses the same one: the problem
is linear, so the offset cancels.

The one thing that had to be measured rather than assumed is the element face
label CalculiX wants for `*DFLUX, S<n>` and `*FILM, F<n>`; see
`Mesh.element_faces`, which records the check against CalculiX 2.24, and the
wall benchmarks below, which exercise both paths end to end.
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

from .. import capabilities, deck, frd
from .. import mesh as meshing
from ..limits import check_elements

ANALYSIS = "thermal_steady"
CONVERGENCE_LIMIT = 3.0      # percent change of the hot spot between the two mesh sizes
BALANCE_LIMIT = 5.0          # percent: the film term is averaged over face corners

# W/m2 -> mW/mm2, W/m2K -> mW/mm2K, W/m3 -> mW/mm3 (mm, tonne, s units).
W_M2_TO_MW_MM2 = 1e-3
W_M2K_TO_MW_MM2K = 1e-3
W_M3_TO_MW_MM3 = 1e-6

MATERIALS = {
    "steel": {"name": "Steel", "k_w_mk": 50.0},
    "stainless": {"name": "Stainless 304", "k_w_mk": 16.2},
    "aluminium": {"name": "Aluminium 6061-T6", "k_w_mk": 167.0},
    "aluminum": {"name": "Aluminium 6061-T6", "k_w_mk": 167.0},
    "copper": {"name": "Copper", "k_w_mk": 385.0},
    "titanium": {"name": "Titanium Ti-6Al-4V", "k_w_mk": 6.7},
    "concrete": {"name": "Concrete", "k_w_mk": 1.7},
}

# The four rows of Incropera et al., Fundamentals of Heat and Mass Transfer, 6th
# ed., Table 1.1 (typical values of the convection coefficient h, W/m2K). These
# are the same ranges solvers/thermal_lumped.py uses, and the same rule: a named
# correlation gives the geometric mean of its printed range, never an invented
# coefficient. The source string travels with the answer.
H_TABLE = {
    "air_natural": (2.0, 25.0,
                    "Incropera et al., Fundamentals of Heat and Mass Transfer, 6th ed., "
                    "Table 1.1: free convection, gases, 2-25 W/m2K"),
    "liquid_natural": (50.0, 1000.0,
                       "Incropera et al., Fundamentals of Heat and Mass Transfer, 6th ed., "
                       "Table 1.1: free convection, liquids, 50-1000 W/m2K"),
    "air_forced": (25.0, 250.0,
                   "Incropera et al., Fundamentals of Heat and Mass Transfer, 6th ed., "
                   "Table 1.1: forced convection, gases, 25-250 W/m2K"),
    "liquid_forced": (100.0, 20000.0,
                      "Incropera et al., Fundamentals of Heat and Mass Transfer, 6th ed., "
                      "Table 1.1: forced convection, liquids, 100-20,000 W/m2K"),
}


def _h_from(correlation, own):
    """(h, source): the caller's number wins, a named range gives its geometric mean."""
    if own is not None:
        h = float(own)
        if not (h > 0):
            raise ValueError("h_W_m2K must be positive")
        return h, "given by the caller"
    key = str(correlation or "").strip().lower()
    if key not in H_TABLE:
        raise ValueError("give h_W_m2K, or name a correlation: %s" % sorted(H_TABLE))
    lo, hi, src = H_TABLE[key]
    mean = math.sqrt(lo * hi)
    return mean, "table: %s (geometric mean of %g-%g W/m2K, %.1f W/m2K) - %s" % (key, lo, hi, mean, src)


_gate_cache = None
_gate_lock = threading.Lock()


# -- request validation ------------------------------------------------------
def _material(value):
    if value is None:
        raise ValueError("material is required: name it (steel, aluminium, copper, ...) "
                         'or send {"k_w_mk": 50}')
    if isinstance(value, str):
        key = value.strip().lower().replace(" ", "-")
        if key not in MATERIALS:
            raise ValueError("unknown material '%s'; available: %s"
                             % (value, ", ".join(sorted(MATERIALS))))
        out = dict(MATERIALS[key])
        out["source"] = ("typical value at 300 K from the material table in this worker; "
                         "give material.source to cite your own")
        return out
    if isinstance(value, dict):
        try:
            k = float(value.get("k_w_mk", value.get("k")))
        except (TypeError, ValueError):
            raise ValueError("material needs k_w_mk (conductivity in W/(m K))")
        if not (k > 0):
            raise ValueError("material.k_w_mk must be positive")
        return {"name": str(value.get("name") or "custom"), "k_w_mk": k,
                "source": str(value.get("source") or "given by the caller, source not stated")}
    raise ValueError("material must be a name or an object")


def _list(value, what):
    if value is None:
        raise ValueError("%s is required" % what)
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list) and value:
        return value
    raise ValueError("%s must be a non-empty object or list" % what)


def _face_selector(ref):
    def select(m):
        return m.select_face(ref)
    return select


def _line_selector(ref):
    def select(m):
        return m.select_line(ref)
    return select


def _geometry(payload):
    geometry = payload.get("geometry") if isinstance(payload.get("geometry"), dict) else {}
    box = geometry.get("box_mm") or payload.get("box_mm")
    if box:
        values = [float(v) for v in box]
        if len(values) != 3 or min(values) <= 0:
            raise ValueError("geometry.box_mm must be [length, width, height] in millimetres")
        return meshing.box_builder(*values), "box %.3g x %.3g x %.3g mm" % tuple(values)
    if any(geometry.get(key) or payload.get(key)
           for key in ("step_b64", "step", "stl_b64", "stl")):
        return None, "uploaded geometry"
    raise ValueError("geometry is required: box_mm, or step_b64 / stl_b64 of a solid")


def _from_conditions(payload):
    """Map a `conditions` list on the documented form onto constraints and loads.

    {"face": ..., "type": "temperature", "T_C": 80}
    {"face": ..., "type": "heat_flux", "q_W_m2": 5000}
    {"face": ..., "type": "convection", "h_W_m2K": 25 | "correlation": "air_natural", "T_inf_C": 20}
    """
    raw = payload.get("conditions")
    if not raw:
        return payload
    if not isinstance(raw, list) or not raw:
        raise ValueError("conditions must be a non-empty list")
    out = dict(payload)
    constraints = list(payload.get("constraints") or [])
    loads = list(payload.get("loads") or [])
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("each condition must be an object")
        face = item.get("face")
        if not isinstance(face, dict):
            raise ValueError("each condition needs a face {point, normal}")
        kind = str(item.get("type") or "").strip().lower()
        if kind == "temperature":
            if item.get("T_C") is None:
                raise ValueError("a temperature condition needs T_C")
            constraints.append({"face": face, "temperature_c": float(item["T_C"])})
        elif kind == "heat_flux":
            if item.get("q_W_m2") is None:
                raise ValueError("a heat_flux condition needs q_W_m2")
            loads.append({"face": face, "heat_flux_w_m2": float(item["q_W_m2"])})
        elif kind == "convection":
            h, source = _h_from(item.get("correlation"), item.get("h_W_m2K"))
            if item.get("T_inf_C") is None:
                raise ValueError("a convection condition needs T_inf_C")
            loads.append({"face": face, "film": {"h_w_m2k": h, "sink_c": float(item["T_inf_C"]),
                                                 "h_source": source}})
        else:
            raise ValueError("condition type must be temperature, heat_flux or convection")
    out["constraints"] = constraints
    out["loads"] = loads
    return out


def _spec(payload):
    """Normalise the request into one structure the solver and the gate share."""
    payload = _from_conditions(payload)
    mesh_opts = payload.get("mesh") if isinstance(payload.get("mesh"), dict) else {}
    size = mesh_opts.get("size_mm", payload.get("size_mm"))
    if size in (None, ""):
        raise ValueError("mesh.size_mm is required (element size in millimetres, "
                         "about 1/40 of the part's largest dimension)")
    try:
        size = float(size)
    except (TypeError, ValueError):
        raise ValueError("mesh.size_mm must be a number")
    if size <= 0:
        raise ValueError("mesh.size_mm must be positive")
    order = int(mesh_opts.get("order", 2))
    if order not in (1, 2):
        raise ValueError("mesh.order must be 1 or 2")

    options = payload.get("options") if isinstance(payload.get("options"), dict) else {}
    constraints = []
    for item in _list(payload.get("constraints") or payload.get("constraint"), "constraints"):
        if not isinstance(item, dict):
            raise ValueError("each constraint must be an object")
        if item.get("temperature_c") is None:
            raise ValueError("each thermal constraint needs temperature_c")
        try:
            value = float(item["temperature_c"])
        except (TypeError, ValueError):
            raise ValueError("constraint.temperature_c must be a number")
        if "line" in item:
            selector = _line_selector(item["line"])
        else:
            selector = _face_selector(item.get("face") or item)
        constraints.append({"selector": selector, "value_c": value})

    generation = payload.get("heat_generation_w_m3")
    loads = []
    raw = payload.get("loads") or payload.get("load")
    for item in (_list(raw, "loads") if raw else []):
        if not isinstance(item, dict):
            raise ValueError("each load must be an object")
        selector = _face_selector(item.get("face") or {})
        if item.get("heat_flux_w_m2") is not None:
            loads.append({"selector": selector,
                          "flux_mw": float(item["heat_flux_w_m2"]) * W_M2_TO_MW_MM2})
        elif isinstance(item.get("film"), dict):
            film = item["film"]
            try:
                h = float(film.get("h_w_m2k", film.get("h")))
                sink = float(film.get("sink_c", film.get("sink_temperature_c")))
            except (TypeError, ValueError):
                raise ValueError("film needs h_w_m2k and sink_c")
            if not (h > 0):
                raise ValueError("film.h_w_m2k must be positive")
            loads.append({"selector": selector,
                          "film": {"h_mw": h * W_M2K_TO_MW_MM2K, "sink_c": sink,
                                   "h_w_m2k": h, "sink_c_given": sink}})
        elif item.get("heat_generation_w_m3") is not None:
            generation = item["heat_generation_w_m3"]
        else:
            raise ValueError("each load needs heat_flux_w_m2, film {h_w_m2k, sink_c} "
                             "or heat_generation_w_m3")
    # A wall held at two different temperatures is a complete problem: heat flows
    # between the constraints, so no load is needed. One temperature alone is not.
    if not loads and generation in (None, "") \
            and len({c["value_c"] for c in constraints}) < 2:
        raise ValueError("no heat is defined: add a heat_flux_w_m2, a film or "
                         "heat_generation_w_m3 (or hold two surfaces at different "
                         "temperatures)")
    generation_mw = None
    if generation not in (None, ""):
        generation_mw = float(generation) * W_M3_TO_MW_MM3

    builder, note = _geometry(payload)
    return {
        "builder": builder,
        "payload": payload,
        "geometry_note": note,
        "size_mm": size,
        "order": order,
        "material": _material(payload.get("material")),
        "constraints": constraints,
        "loads": loads,
        "generation_mw": generation_mw,
        "convergence": bool(options.get("convergence", True)),
    }


# -- one solve ---------------------------------------------------------------
class ThermalResult:
    """Everything one solve measured, before it is shaped into the HTTP answer."""

    def __init__(self, mesh, temp, reactions, applied_mw, film_mw, reaction_mw,
                 constrained, seconds, order, size_mm):
        self.mesh = mesh
        self.temp = temp
        self.reactions = reactions
        self.applied_mw = applied_mw
        self.film_mw = film_mw
        self.reaction_mw = reaction_mw
        self.constrained = constrained
        self.seconds = seconds
        self.order = order
        self.size_mm = size_mm

        values = np.array([temp[n] for n in temp]) if temp else np.zeros(1)
        self.max_c = float(values.max())
        self.min_c = float(values.min())
        self.max_node = int(list(temp.keys())[int(values.argmax())]) if temp else 0
        self.min_node = int(list(temp.keys())[int(values.argmin())]) if temp else 0


def _volume_mm3(mesh):
    corners = mesh.nodes[mesh.tets[:, :4]]
    a = corners[:, 1] - corners[:, 0]
    b = corners[:, 2] - corners[:, 0]
    c = corners[:, 3] - corners[:, 0]
    return float(np.abs(np.einsum("ij,ij->i", a, np.cross(b, c))).sum() / 6.0)


def _binaries():
    missing = [name for name in ("ccx", "gmsh") if shutil.which(name) is None]
    if missing:
        return False, "this worker is missing " + ", ".join(missing)
    return True, ""


def _last_error(text):
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    errors = [line for line in lines if "ERROR" in line.upper()]
    return (errors[-1] if errors else (lines[-1] if lines else "no output"))


def _solve(spec, size_mm, cfg, workdir):
    ok, reason = _binaries()
    if not ok:
        raise ValueError(reason)
    started = time.time()
    builder = spec["builder"]
    if builder is None:
        builder = meshing.write_geometry_file(spec["payload"], workdir)
        if builder is None:
            raise ValueError("no geometry found in the request")
    m = meshing.geometry_mesh(builder, size_mm, spec["order"])
    check_elements(len(m.tets), cfg)

    fixed = []
    constrained = []
    for constraint in spec["constraints"]:
        selection = constraint["selector"](m)
        fixed.append({"nodes": selection.nodes, "value_c": constraint["value_c"]})
        constrained.append(selection.nodes)

    applied_mw = 0.0
    flux_groups = []
    film_groups = []
    film_faces = []
    for load in spec["loads"]:
        selection = load["selector"](m)
        if len(selection.triangles) == 0:
            raise meshing.MeshError("a heat load was given a selection with no surface")
        pairs = m.element_faces(selection.triangles)
        if not pairs:
            raise meshing.MeshError("could not match the picked surface to the volume elements")
        by_label = {}
        for element, label in pairs:
            by_label.setdefault(int(label), set()).add(int(element))
        if "flux_mw" in load:
            for label, elements in sorted(by_label.items()):
                flux_groups.append((label, sorted(elements), load["flux_mw"]))
            applied_mw += load["flux_mw"] * selection.area
        else:
            for label, elements in sorted(by_label.items()):
                film_groups.append((label, sorted(elements), load["film"]["sink_c"],
                                    load["film"]["h_mw"]))
            film_faces.append({"triangles": selection.triangles,
                               "h_mw": load["film"]["h_mw"],
                               "sink_c": load["film"]["sink_c"]})

    volume = _volume_mm3(m)
    if spec["generation_mw"] is not None:
        applied_mw += spec["generation_mw"] * volume

    inp = deck.deck_path(workdir)
    deck.write_thermal(inp, m, spec["material"]["k_w_mk"], fixed, flux_groups, film_groups,
                       generation=spec["generation_mw"],
                       title="IDRIS %s, %.4g mm elements" % (ANALYSIS, size_mm))
    ccx = shutil.which("ccx")
    proc = subprocess.run([ccx, "-i", os.path.splitext(os.path.basename(inp))[0]],
                          cwd=workdir, capture_output=True, text=True, timeout=cfg.timeout_s)
    if proc.returncode != 0:
        raise ValueError("CalculiX failed: " + _last_error(proc.stdout + proc.stderr))

    datasets = frd.parse(os.path.join(workdir, "job.frd"))
    temp = {node - 1: value for node, value in frd.temperature(datasets).items()}
    if not temp:
        raise ValueError("CalculiX did not write a temperature field (NDTEMP)")
    reactions = {node - 1: value for node, value in frd.heat_flux_reactions(datasets).items()}

    constrained_nodes = np.unique(np.concatenate(constrained)) if constrained \
        else np.zeros(0, dtype=int)
    reaction_mw = float(sum(reactions.get(int(node), 0.0) for node in constrained_nodes))

    # Film heat is recovered from the surface temperature rather than from a
    # reaction, so it is an estimate: the corner average of each triangle.
    film_mw = 0.0
    for item in film_faces:
        for tri in item["triangles"]:
            corners = m.surface3[tri]
            surface_c = float(np.mean([temp.get(int(n), 0.0) for n in corners]))
            film_mw += item["h_mw"] * float(m.areas[tri]) * (item["sink_c"] - surface_c)

    return ThermalResult(m, temp, reactions, applied_mw, film_mw, reaction_mw,
                         constrained_nodes, time.time() - started, spec["order"], size_mm)


# -- checks ------------------------------------------------------------------
def _balance(result):
    applied_w = result.applied_mw / 1000.0
    film_w = result.film_mw / 1000.0
    reaction_w = result.reaction_mw / 1000.0
    net = applied_w + film_w + reaction_w
    if abs(applied_w) + abs(film_w) < 1e-9:
        # Two fixed temperatures and nothing else: heat flows from one support to
        # the other, so the reactions cancel and there is nothing to balance
        # against. Saying "pass" here would be a check of zero against zero.
        return {"applied_w": 0.0, "film_w": 0.0, "reactions_w": round(reaction_w, 4),
                "pass": None,
                "reason": "no heat enters from outside: every watt flows between the fixed "
                          "temperatures, so the reactions cancel and there is nothing to "
                          "balance against"}
    scale = max(abs(applied_w) + abs(film_w), 1e-9)
    error = abs(net) / scale * 100.0
    return {
        "applied_w": round(applied_w, 4),
        "film_w": round(film_w, 4),
        "reactions_w": round(reaction_w, 4),
        "error_pct": round(error, 3),
        "pass": error <= BALANCE_LIMIT,
        "limit_pct": BALANCE_LIMIT,
        "note": "heat in (flux and generation) plus film against the heat the fixed "
                "temperatures carried away; the film term is a face-corner estimate",
    }


def _convergence(first, second):
    dmax = abs(second.max_c - first.max_c) / max(abs(first.max_c), 1e-9) * 100.0
    dmin = abs(second.min_c - first.min_c) / max(abs(first.min_c), 1e-9) * 100.0
    return {
        "levels": [
            {"size_mm": round(first.size_mm, 4), "elements": int(len(first.mesh.tets)),
             "max_temperature_c": round(first.max_c, 4),
             "min_temperature_c": round(first.min_c, 4)},
            {"size_mm": round(second.size_mm, 4), "elements": int(len(second.mesh.tets)),
             "max_temperature_c": round(second.max_c, 4),
             "min_temperature_c": round(second.min_c, 4)},
        ],
        "delta_max_pct": round(dmax, 3),
        "delta_min_pct": round(dmin, 3),
        "converged": dmax <= CONVERGENCE_LIMIT,
        "limit_pct": CONVERGENCE_LIMIT,
    }


def _surface(m, result, max_triangles=60000):
    tri = m.surface3
    stride = max(1, int(np.ceil(len(tri) / max_triangles)))
    tri = tri[::stride]
    used, inverse = np.unique(tri, return_inverse=True)
    return {
        "positions": np.round(m.nodes[used], 4).ravel().tolist(),
        "indices": inverse.ravel().tolist(),
        "temperature": [round(float(result.temp.get(int(n), 0.0)), 4) for n in used],
        "units": {"positions": "mm", "temperature": "degC"},
        "stride": stride,
    }


NOT_CHECKED = [
    "radiation (all surfaces are treated as adiabatic unless a film is given)",
    "transient heating and thermal inertia",
    "temperature-dependent conductivity, density and specific heat",
    "thermal stress and the displacement it causes (run the static analysis after this)",
    "contact conductance between parts and imperfect surface contact",
    "conjugate convection inside a fluid and boiling or condensation",
]


def _answer(spec, first, second=None):
    out = {
        "ok": True,
        "analysis": ANALYSIS,
        "fidelity": "3D FEA, steady conduction + convection, CalculiX",
        "solver": {"ccx": capabilities.tool_version("ccx", "-v"),
                   "gmsh": capabilities.tool_version("gmsh", "--version")},
        "material": spec["material"],
        "mesh": {"elements": int(len(first.mesh.tets)), "nodes": int(len(first.mesh.nodes)),
                 "order": first.order, "size_mm": round(first.size_mm, 4),
                 "element_type": "C3D10" if first.order == 2 else "C3D4"},
        "max_temperature_c": round(first.max_c, 4),
        "max_temperature_at_mm": [round(float(v), 3) for v in first.mesh.nodes[first.max_node]],
        "min_temperature_c": round(first.min_c, 4),
        "min_temperature_at_mm": [round(float(v), 3) for v in first.mesh.nodes[first.min_node]],
        "delta_temperature_c": round(first.max_c - first.min_c, 4),
        "energy_balance": _balance(first),
        "not_checked": NOT_CHECKED,
        "seconds": round(first.seconds, 2),
        "surface": _surface(first.mesh, first),
    }
    if second is not None:
        out["convergence"] = _convergence(first, second)
    else:
        out["convergence"] = {"converged": None,
                              "reason": "only one mesh was solved (options.convergence=false)"}
    warnings = []
    if first.order == 1:
        warnings.append("linear tets (order 1) misplace the gradient near a surface; "
                        "use order 2 for a temperature you will act on")
    if out["convergence"].get("converged") is False:
        warnings.append("the hot spot moved more than %.0f%% between the two mesh sizes; "
                        "refine mesh.size_mm before trusting it" % CONVERGENCE_LIMIT)
    if out["energy_balance"]["pass"] is False:
        warnings.append("the heat in does not balance the reactions; check the film, the "
                        "flux sign and whether every part of the surface is accounted for")
    if first.min_c <= 0.0:
        warnings.append("a temperature at or below 0 degC: this analysis has no radiation "
                        "and no phase change, so only trust the conduction field")
    out["warnings"] = warnings
    return out


# -- public surface ----------------------------------------------------------
def run(payload, cfg):
    spec = _spec(payload)
    workdir = tempfile.mkdtemp(prefix="idris-thm-")
    try:
        first = _solve(spec, spec["size_mm"], cfg, workdir)
        second = None
        if spec["convergence"] and len(first.mesh.tets) * 4 <= cfg.max_elements \
                and first.seconds < cfg.timeout_s / 3.0:
            try:
                second = _solve(spec, spec["size_mm"] * 0.7, cfg, workdir)
            except Exception:                 # a refinement failure must not lose the answer
                second = None
        return _answer(spec, first, second)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# -- benchmark gate ----------------------------------------------------------
def _run_case(spec, size_mm, cfg):
    workdir = tempfile.mkdtemp(prefix="idris-thm-bench-")
    try:
        return _solve(spec, size_mm, cfg, workdir)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _wall_spec(k_w_mk, constraints, loads, generation_mw=None):
    return {"builder": meshing.box_builder(100.0, 10.0, 10.0),
            "payload": {}, "geometry_note": "benchmark wall",
            "size_mm": 5.0, "order": 2,
            "material": {"name": "benchmark", "k_w_mk": k_w_mk},
            "constraints": constraints, "loads": loads,
            "generation_mw": generation_mw, "convergence": False}


def _wall_conduction(cfg):
    """100 mm wall, 100 degC on one side and 0 on the other: 50 degC mid-thickness."""
    spec = _wall_spec(50.0, [
        {"selector": _face_selector({"point": [0.0, 0.0, 0.0], "normal": [-1, 0, 0]}),
         "value_c": 100.0},
        {"selector": _face_selector({"point": [100.0, 0.0, 0.0], "normal": [1, 0, 0]}),
         "value_c": 0.0},
    ], [])
    result = _run_case(spec, 5.0, cfg)
    target = np.array([50.0, 5.0, 5.0])
    node = int(np.argmin(np.linalg.norm(result.mesh.nodes - target, axis=1)))
    return {"measured": float(result.temp[node]), "reference": 50.0, "unit": "degC",
            "elements": int(len(result.mesh.tets))}


def _wall_film(cfg):
    """100 mm wall, 100 degC held on one side, h = 1000 W/m2K into a 0 degC room."""
    k, h, t0, tinf = 50.0, 1000.0, 100.0, 0.0
    thickness = 0.1                                   # metres
    flux = (t0 - tinf) / (thickness / k + 1.0 / h)     # W/m2
    reference = tinf + flux / h
    spec = _wall_spec(k, [
        {"selector": _face_selector({"point": [0.0, 0.0, 0.0], "normal": [-1, 0, 0]}),
         "value_c": t0},
    ], [{"selector": _face_selector({"point": [100.0, 0.0, 0.0], "normal": [1, 0, 0]}),
         "film": {"h_mw": h * W_M2K_TO_MW_MM2K, "sink_c": tinf}}])
    result = _run_case(spec, 5.0, cfg)
    surface = np.where(result.mesh.nodes[:, 0] > 100.0 - 1e-6)[0]
    measured = float(np.mean([result.temp[int(n)] for n in surface]))
    return {"measured": measured, "reference": reference, "unit": "degC",
            "elements": int(len(result.mesh.tets))}


def _wall_flux(cfg):
    """100 mm wall, 0 degC held on one side, 10 kW/m2 pushed in on the other."""
    k, q, thickness = 50.0, 10000.0, 0.1
    reference = q * thickness / k                     # 20 degC
    spec = _wall_spec(k, [
        {"selector": _face_selector({"point": [0.0, 0.0, 0.0], "normal": [-1, 0, 0]}),
         "value_c": 0.0},
    ], [{"selector": _face_selector({"point": [100.0, 0.0, 0.0], "normal": [1, 0, 0]}),
         "flux_mw": q * W_M2_TO_MW_MM2}])
    result = _run_case(spec, 5.0, cfg)
    surface = np.where(result.mesh.nodes[:, 0] > 100.0 - 1e-6)[0]
    measured = float(np.mean([result.temp[int(n)] for n in surface]))
    return {"measured": measured, "reference": reference, "unit": "degC",
            "elements": int(len(result.mesh.tets))}


def _wall_two_films(cfg):
    """Both faces convective and the sides adiabatic: q = dT / (1/h1 + L/k + 1/h2)."""
    k, h1, h2 = 50.0, 25.0, 10.0
    t_inf_hot, t_inf_cold, thickness = 100.0, 20.0, 0.1
    flux = (t_inf_hot - t_inf_cold) / (1.0 / h1 + thickness / k + 1.0 / h2)
    reference = t_inf_hot - flux / h1
    spec = _wall_spec(k, [], [
        {"selector": _face_selector({"point": [0.0, 0.0, 0.0], "normal": [-1, 0, 0]}),
         "film": {"h_mw": h1 * W_M2K_TO_MW_MM2K, "sink_c": t_inf_hot}},
        {"selector": _face_selector({"point": [100.0, 0.0, 0.0], "normal": [1, 0, 0]}),
         "film": {"h_mw": h2 * W_M2K_TO_MW_MM2K, "sink_c": t_inf_cold}},
    ])
    result = _run_case(spec, 5.0, cfg)
    hot = np.where(result.mesh.nodes[:, 0] < 1e-6)[0]
    measured = float(np.mean([result.temp[int(n)] for n in hot]))
    return {"measured": measured, "reference": reference, "unit": "degC",
            "elements": int(len(result.mesh.tets))}


def _fin_rod(cfg):
    """Straight bar fin with convection from the tip (Incropera Table 3.4, case A).

    t = 10 mm square, L = 100 mm, k = 50 W/mK, h = 20 W/m2K, base 100 degC in
    20 degC air: with the corrected length Lc = L + t/2 the tip is
    ambient + (Tb - ambient) / cosh(m Lc).
    """
    length, t, k, h = 100.0, 10.0, 50.0, 20.0
    base_c, ambient = 100.0, 20.0
    perimeter = 4.0 * t * 1e-3
    area = (t * 1e-3) ** 2
    m = math.sqrt(h * perimeter / (k * area))
    reference = ambient + (base_c - ambient) / math.cosh(m * (length + t / 2.0) * 1e-3)
    film = {"h_mw": h * W_M2K_TO_MW_MM2K, "sink_c": ambient}
    spec = _wall_spec(k, [
        {"selector": _face_selector({"point": [0.0, 0.0, 0.0], "normal": [-1, 0, 0]}),
         "value_c": base_c},
    ], [
        {"selector": _face_selector({"point": [100.0, 0.0, 0.0], "normal": [1, 0, 0]}), "film": film},
        {"selector": _face_selector({"point": [50.0, 0.0, 0.0], "normal": [0, -1, 0]}), "film": film},
        {"selector": _face_selector({"point": [50.0, 10.0, 0.0], "normal": [0, 1, 0]}), "film": film},
        {"selector": _face_selector({"point": [50.0, 0.0, 0.0], "normal": [0, 0, -1]}), "film": film},
        {"selector": _face_selector({"point": [50.0, 0.0, 10.0], "normal": [0, 0, 1]}), "film": film},
    ])
    result = _run_case(spec, 2.5, cfg)
    tip = np.where(result.mesh.nodes[:, 0] > 100.0 - 1e-6)[0]
    measured = float(np.mean([result.temp[int(n)] for n in tip]))
    return {"measured": measured, "reference": reference, "unit": "degC",
            "elements": int(len(result.mesh.tets))}


BENCHMARKS = (
    ("wall_two_films", _wall_two_films, 1.0,
     "100 mm steel wall, h = 25 -> 100 degC and h = 10 -> 20 degC, hot surface = "
     "T - q/h1 from the 1D resistance network"),
    ("fin_rod_tip_temperature", _fin_rod, 2.0,
     "100 x 10 x 10 mm bar fin, base 100 degC, h = 20 W/m2K into 20 degC, tip by "
     "Incropera Table 3.4 case A (corrected length)"),
    ("wall_conduction_midpoint", _wall_conduction, 2.0,
     "100 mm steel wall, 100 degC to 0 degC, temperature at mid-thickness = 50 degC"),
    ("wall_film_surface_temperature", _wall_film, 3.0,
     "100 mm steel wall, 100 degC held, h = 1000 W/m2K to 0 degC, surface = 33.3 degC"),
    ("wall_heat_flux", _wall_flux, 3.0,
     "100 mm steel wall, 0 degC held, 10 kW/m2 in, surface = 20 degC"),
)


def _gate(cfg, force=False):
    global _gate_cache
    if not cfg.run_benchmarks:
        return {"validated": False, "benchmarks": [],
                "reason": "the benchmark gate is off (FEA_RUN_BENCHMARKS=0)"}
    with _gate_lock:
        if _gate_cache is None or force:
            cases = []
            for name, fn, tolerance, description in BENCHMARKS:
                started = time.time()
                try:
                    result = fn(cfg)
                    error = abs(result["measured"] - result["reference"]) \
                        / max(abs(result["reference"]), 1e-9) * 100.0
                    cases.append({
                        "name": name, "description": description,
                        "reference": round(result["reference"], 4),
                        "measured": round(result["measured"], 4),
                        "unit": result["unit"],
                        "error_pct": round(error, 3),
                        "tolerance_pct": tolerance,
                        "passed": error <= tolerance,
                        "elements": result.get("elements"),
                        "seconds": round(time.time() - started, 2),
                    })
                except Exception as ex:
                    cases.append({"name": name, "description": description,
                                  "passed": False, "tolerance_pct": tolerance,
                                  "error": "%s: %s" % (type(ex).__name__, ex),
                                  "seconds": round(time.time() - started, 2)})
            _gate_cache = {"validated": all(c["passed"] for c in cases), "benchmarks": cases}
            _gate_cache["reason"] = "" if _gate_cache["validated"] else \
                "benchmark gate failed: " + ", ".join(c["name"] for c in cases if not c["passed"])
        return _gate_cache


def probe(cfg):
    ok, reason = _binaries()
    if not ok:
        return {"available": False, "validated": False, "benchmarks": [], "reason": reason}
    gate = _gate(cfg)
    return {"available": True, "validated": gate["validated"],
            "benchmarks": gate["benchmarks"], "reason": gate.get("reason", "")}


def verify(cfg):
    ok, reason = _binaries()
    if not ok:
        return {"available": False, "validated": False, "benchmarks": [], "reason": reason}
    started = time.time()
    gate = _gate(cfg, force=True)
    return {"available": True, "validated": gate["validated"],
            "benchmarks": gate["benchmarks"], "reason": gate.get("reason", ""),
            "seconds": round(time.time() - started, 2)}
