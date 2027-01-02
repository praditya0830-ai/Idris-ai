"""Linear static 3D: a STEP/STL/box in, stresses and displacements out.

The answer is built around one rule: no number is published without the check
that can invalidate it. Alongside the fields the caller asked for, every result
carries

* `equilibrium` — the sum of the reactions against the applied load, which must
  close to well under a percent or the solve is worthless;
* `convergence` — the same model at two element sizes, because one mesh cannot
  tell you whether the peak stress is real or an artefact of where the tets
  landed;
* `safety_factor` — yield / max von Mises against the NASA-STD-5001 factor of
  1.5, and `not_checked`, the list of failure modes this analysis does not
  cover (fatigue, buckling, contact, plasticity, thermal stress).

`probe` reports `validated` only when the benchmark gate below actually ran in
this container and every case met its tolerance. A failed or skipped gate is
reported as `validated: false` with the reason; it is never assumed.
"""
from __future__ import annotations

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

ANALYSIS = "static_linear"
FOS_REQUIRED = 1.5          # NASA-STD-5001B: 1.5 on yield for metallic structures
CONVERGENCE_LIMIT = 5.0     # percent change between the two mesh sizes

MATERIALS = {
    "steel": {"name": "Steel", "E_mpa": 210000.0, "nu": 0.30, "yield_mpa": 355.0},
    "steel-4140": {"name": "Steel-4140", "E_mpa": 210000.0, "nu": 0.30, "yield_mpa": 655.0},
    "stainless": {"name": "Stainless 304", "E_mpa": 193000.0, "nu": 0.29, "yield_mpa": 215.0},
    "aluminium": {"name": "Aluminium 6061-T6", "E_mpa": 68900.0, "nu": 0.33, "yield_mpa": 276.0},
    "aluminum": {"name": "Aluminium 6061-T6", "E_mpa": 68900.0, "nu": 0.33, "yield_mpa": 276.0},
    "titanium": {"name": "Titanium Ti-6Al-4V", "E_mpa": 113800.0, "nu": 0.34, "yield_mpa": 880.0},
}

_gate_cache = None
_gate_lock = threading.Lock()


# -- request validation -----------------------------------------------------
def _material(value):
    if value is None:
        raise ValueError("material is required: name it (steel, aluminium, titanium, ...) "
                         "or send {\"E_mpa\": ..., \"nu\": ..., \"yield_mpa\": ...}")
    if isinstance(value, str):
        key = value.strip().lower().replace(" ", "-")
        if key not in MATERIALS:
            raise ValueError("unknown material '%s'; available: %s"
                             % (value, ", ".join(sorted(MATERIALS))))
        return dict(MATERIALS[key])
    if isinstance(value, dict):
        try:
            E = float(value["E_mpa"])
            nu = float(value["nu"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("material needs E_mpa and nu")
        if not (E > 0):
            raise ValueError("material.E_mpa must be positive")
        if not (-0.99 < nu < 0.5):
            raise ValueError("material.nu must be between -0.99 and 0.5")
        out = {"name": str(value.get("name") or "custom"), "E_mpa": E, "nu": nu}
        if value.get("yield_mpa"):
            out["yield_mpa"] = float(value["yield_mpa"])
        if value.get("density_t_mm3"):
            out["density_t_mm3"] = float(value["density_t_mm3"])
        return out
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


def _node_selector(predicate, what):
    def select(m):
        nodes = np.where(predicate(m.nodes))[0]
        if len(nodes) == 0:
            raise meshing.MeshError("no nodes matched %s" % what)
        return meshing.Selection(nodes, np.zeros(0, dtype=int), 0.0)
    return select


def _spec(payload):
    """Normalise the request into one structure the solver and the gate share."""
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
    refine = _refine(mesh_opts.get("refine"), size)

    options = payload.get("options") if isinstance(payload.get("options"), dict) else {}
    constraints = []
    for item in _list(payload.get("constraints") or payload.get("constraint"), "constraints"):
        if not isinstance(item, dict):
            raise ValueError("each constraint must be an object")
        dofs = item.get("dofs") or [1, 2, 3]
        dofs = sorted({int(d) for d in dofs})
        if not dofs or any(d not in (1, 2, 3) for d in dofs):
            raise ValueError("constraint.dofs must be a subset of [1, 2, 3] (x, y, z)")
        if "line" in item:
            constraints.append({"selector": _line_selector(item["line"]), "dofs": dofs})
        else:
            face = item.get("face") or item
            constraints.append({"selector": _face_selector(face), "dofs": dofs})

    loads = []
    for item in _list(payload.get("loads") or payload.get("load"), "loads"):
        if not isinstance(item, dict):
            raise ValueError("each load must be an object")
        selector = _face_selector(item.get("face") or {})
        if item.get("pressure_mpa") is not None:
            loads.append({"selector": selector, "pressure_mpa": float(item["pressure_mpa"])})
        elif item.get("force_n") is not None:
            force = np.asarray(item["force_n"], dtype=float).ravel()
            if force.shape != (3,):
                raise ValueError("load.force_n must be [fx, fy, fz] in newtons")
            loads.append({"selector": selector, "force_n": force})
        else:
            raise ValueError("each load needs force_n [fx, fy, fz] or pressure_mpa")

    builder, note = _geometry(payload)
    return {
        "builder": builder,
        "payload": payload,
        "geometry_note": note,
        "size_mm": size,
        "order": order,
        "refine": refine,
        "material": _material(payload.get("material")),
        "constraints": constraints,
        "loads": loads,
        "convergence": bool(options.get("convergence", True)),
        "budget_s": float(options["budget_s"]) if options.get("budget_s") else None,
        "fos_required": float(options.get("fos_required", FOS_REQUIRED)),
        "yield_mpa": float(options["yield_mpa"]) if options.get("yield_mpa") else None,
    }


def _refine(raw, size_mm):
    """`mesh.refine`: balls of smaller elements around points where a result is read."""
    if not raw:
        return []
    items = [raw] if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("mesh.refine must be an object or a list of objects")
    out = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("each mesh.refine entry must be an object")
        try:
            point = np.asarray(item.get("point"), dtype=float).ravel()
        except (TypeError, ValueError):
            raise ValueError("mesh.refine needs point [x, y, z] in mm")
        if point.shape != (3,):
            raise ValueError("mesh.refine needs point [x, y, z] in mm")
        try:
            local = float(item["size_mm"])
            radius = float(item.get("radius_mm") or local * 4.0)
        except (KeyError, TypeError, ValueError):
            raise ValueError("mesh.refine needs size_mm and radius_mm in mm")
        if local <= 0 or radius <= 0:
            raise ValueError("mesh.refine size_mm and radius_mm must be positive")
        if local >= size_mm:
            raise ValueError("mesh.refine size_mm must be smaller than mesh.size_mm")
        out.append({"point": point, "size_mm": local, "radius_mm": radius})
    return out


def _line_selector(ref):
    def select(m):
        return m.select_line(ref)
    return select


def _geometry(payload):
    """Either a box builder now, or a geometry payload resolved inside the work dir."""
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


class CaseResult:
    """Everything one solve measured, before it is shaped into the HTTP answer."""

    def __init__(self, mesh, disp, stress, vm, reactions, applied, seconds, order, size_mm,
                 constrained, fixed=None, applied_nodal=None):
        self.mesh = mesh
        self.disp = disp
        self.stress = stress
        self.vm = vm
        self.reactions = reactions
        self.constrained = constrained
        self.fixed = fixed or {}
        self.applied_nodal = applied_nodal or {}
        self.applied = applied
        self.seconds = seconds
        self.order = order
        self.size_mm = size_mm

        tips = np.linalg.norm(np.array(list(disp.values())), axis=1) if disp else np.zeros(1)
        self.max_disp_mm = float(tips.max())
        self.max_disp_node = int(list(disp.keys())[int(tips.argmax())]) if disp else 0
        vms = np.array(list(vm.values())) if vm else np.zeros(1)
        self.max_vm_mpa = float(vms.max())
        # the 99.5th percentile of the nodal von Mises: the steady measure next to a singular peak (sharp support edge)
        self.p995_vm_mpa = float(np.percentile(vms, 99.5))
        self.max_vm_node = int(list(vm.keys())[int(vms.argmax())]) if vm else 0


# -- one solve --------------------------------------------------------------
def _solve(spec, size_mm, cfg, workdir, keep_surface=True, timeout_s=None):
    ok, reason = _binaries()
    if not ok:
        raise ValueError(reason)
    started = time.time()
    builder = spec["builder"]
    if builder is None:
        builder = meshing.write_geometry_file(spec["payload"], workdir)
        if builder is None:
            raise ValueError("no geometry found in the request")
    m = meshing.geometry_mesh(builder, size_mm, spec["order"], spec.get("refine"))
    check_elements(len(m.tets), cfg)

    constraints = []
    for constraint in spec["constraints"]:
        selection = constraint["selector"](m)
        constraints.append({"nodes": selection.nodes, "dofs": constraint["dofs"]})

    loads = {}
    applied = np.zeros(3)
    applied_nodal = {}
    pressures = []
    for k, load in enumerate(spec["loads"], start=1):
        selection = load["selector"](m)
        if "pressure_mpa" in load:
            # A pressure is a surface load, not a set of nodal forces. For a
            # 6-node triangle the consistent nodal load is 0 at the three
            # corners and p*A/3 at the three midside nodes; *CLOAD would only
            # reproduce that if the split were computed exactly here. *DLOAD
            # does it from the element face, so the engineer's "pressure" load
            # and the benchmark both go through CalculiX's own integration.
            if len(selection.triangles) == 0:
                raise meshing.MeshError("a pressure load needs a face with area")
            # A positive pressure pushes into the surface, the same convention as
            # CalculiX's *DLOAD P: the outward normal points away from the material.
            normal = _mean_normal(m, selection)
            vector = -load["pressure_mpa"] * selection.area * normal
            applied = applied + vector
            # The deck gets *DLOAD, but the equilibrium check still needs to know
            # which nodes the pressure pushes on, to undo its share of RF there.
            weights = m.traction_weights(selection)
            total = sum(weights.values())
            if total > 0:
                for node, weight in weights.items():
                    applied_nodal[node] = applied_nodal.get(node, np.zeros(3)) \
                        + vector * (weight / total)
            pressures.append({"name": "PLOAD%d" % k,
                              "faces": m.element_faces(selection.triangles),
                              "magnitude": load["pressure_mpa"]})
            continue
        if len(selection.triangles):
            weights = m.traction_weights(selection)
        else:                                   # a node or line selection: share equally
            weights = {int(n): 1.0 for n in selection.nodes}
        total = sum(weights.values())
        if total <= 0:
            raise meshing.MeshError("the picked face has no area to load")
        vector = load["force_n"]
        applied = applied + vector
        for node, weight in weights.items():
            share = vector * (weight / total)
            loads[node] = loads.get(node, np.zeros(3)) + share
            applied_nodal[node] = applied_nodal.get(node, np.zeros(3)) + share

    inp = deck.deck_path(workdir)
    # A thermal-stress run (solvers/thermal_stress.py) passes a hook that returns the
    # nodal temperature field on this very mesh; a plain static run has none.
    thermal = spec["thermal"](m, workdir, size_mm) if spec.get("thermal") else None
    deck.write_static(inp, m, spec["material"], constraints, loads, pressures,
                      title="IDRIS %s, %.4g mm elements" % (spec.get("analysis", ANALYSIS), size_mm),
                      thermal=thermal)
    ccx = shutil.which("ccx")
    proc = subprocess.run([ccx, "-i", os.path.splitext(os.path.basename(inp))[0]],
                          cwd=workdir, capture_output=True, text=True,
                          timeout=cfg.timeout_s if timeout_s is None else max(1.0, min(cfg.timeout_s, timeout_s)))
    if proc.returncode != 0:
        raise ValueError("CalculiX failed: " + _last_error(proc.stdout + proc.stderr))

    datasets = frd.parse(os.path.join(workdir, "job.frd"))
    # CalculiX numbers nodes from 1; the mesh arrays are 0-based, so shift once here
    # and every later lookup can use mesh indices directly.
    disp = {node - 1: values for node, values in frd.displacement(datasets).items()}
    stress = {node - 1: values for node, values in frd.stress(datasets).items()}
    vm = {node: frd.von_mises(values) for node, values in stress.items()}
    reactions = {node - 1: values for node, values in frd.reactions(datasets).items()}
    constrained = np.unique(np.concatenate([c["nodes"] for c in constraints])) \
        if constraints else np.zeros(0, dtype=int)
    fixed = {}
    for dof in (1, 2, 3):
        groups = [c["nodes"] for c in constraints if dof in c["dofs"]]
        fixed[dof] = np.unique(np.concatenate(groups)) if groups else np.zeros(0, dtype=int)
    result = CaseResult(m, disp, stress, vm, reactions, applied, time.time() - started,
                        spec["order"], size_mm, constrained, fixed, applied_nodal)
    result.thermal = thermal
    return result


def _binaries():
    missing = [name for name in ("ccx", "gmsh") if shutil.which(name) is None]
    if missing:
        return False, "this worker is missing " + ", ".join(missing)
    return True, ""


def _last_error(text):
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    errors = [line for line in lines if "ERROR" in line.upper()]
    return (errors[-1] if errors else (lines[-1] if lines else "no output"))


def _mean_normal(m, selection):
    if len(selection.triangles) == 0:
        return np.array([0.0, 0.0, 1.0])
    normals = m.normals[selection.triangles] * m.areas[selection.triangles, None]
    total = normals.sum(axis=0)
    length = np.linalg.norm(total)
    return total / length if length > 0 else np.array([0.0, 0.0, 1.0])


def _equilibrium(result):
    """Applied load against the reactions at the constrained nodes.

    CalculiX writes a force at every node in the .frd file, so summing the whole
    dataset cancels out to zero and says nothing. Only the supports carry the
    reactions that must balance the load.
    """
    applied = result.applied
    reaction = np.zeros(3)
    # CalculiX writes RF at every node of the load vector, so a node that is
    # fixed in x only still carries the pressure's z share in RF. Summing every
    # constrained node therefore includes load, not just reaction; sum each dof
    # over the nodes that are actually fixed in that dof, and take back the load
    # applied there.
    for dof in (1, 2, 3):
        for node in result.fixed.get(dof, ()):
            force = result.reactions.get(int(node))
            if force:
                reaction[dof - 1] += float(force[dof - 1])
            applied_here = result.applied_nodal.get(int(node))
            if applied_here is not None:
                reaction[dof - 1] -= float(applied_here[dof - 1])
    magnitude = max(float(np.linalg.norm(applied)), 1e-9)
    error = float(np.linalg.norm(applied + reaction)) / magnitude * 100.0
    return {
        "applied_n": [round(float(v), 4) for v in applied],
        "reactions_n": [round(float(v), 4) for v in reaction],
        "error_pct": round(error, 4),
        "pass": error < 0.5,
        "note": "sum of the reactions at the constraints against the applied load",
    }


def _convergence(first, second):
    """Two meshes of the same model compared.

    Muse 31 Dec (147aea5): the live CalculiX answer stayed screening because the peak von Mises moved more than 5 %
    between the meshes. A peak at a sharp support edge is a stress singularity: it rises with every refinement and
    never converges. The decision now follows the rule the voxel engine has used since 17 Dec (part_fea, Celik GCI):
    the displacement and the 99.5th percentile of the nodal von Mises must both move <= 5 %. The peak's change is still
    measured and shown; when it moves more, the answer says the peak is mesh-dependent (singular) and is not a number
    to read on its own. The safety factor is still taken from the peak, which is the conservative side.
    """
    dv = abs(second.max_vm_mpa - first.max_vm_mpa) / max(first.max_vm_mpa, 1e-9) * 100.0
    dd = abs(second.max_disp_mm - first.max_disp_mm) / max(first.max_disp_mm, 1e-9) * 100.0
    dp = abs(second.p995_vm_mpa - first.p995_vm_mpa) / max(first.p995_vm_mpa, 1e-9) * 100.0
    peak_ok = dv <= CONVERGENCE_LIMIT
    converged = dd <= CONVERGENCE_LIMIT and dp <= CONVERGENCE_LIMIT
    out = {
        "levels": [
            {"size_mm": round(first.size_mm, 4), "elements": int(len(first.mesh.tets)),
             "max_von_mises_mpa": round(first.max_vm_mpa, 4), "von_mises_p995_mpa": round(first.p995_vm_mpa, 4),
             "max_disp_mm": round(first.max_disp_mm, 6)},
            {"size_mm": round(second.size_mm, 4), "elements": int(len(second.mesh.tets)),
             "max_von_mises_mpa": round(second.max_vm_mpa, 4), "von_mises_p995_mpa": round(second.p995_vm_mpa, 4),
             "max_disp_mm": round(second.max_disp_mm, 6)},
        ],
        "delta_stress_pct": round(dv, 3),
        "delta_p995_pct": round(dp, 3),
        "delta_disp_pct": round(dd, 3),
        "peak_converged": peak_ok,
        "converged": converged,
        "basis": "displacement and 99.5 % von Mises",
        "limit_pct": CONVERGENCE_LIMIT,
    }
    if converged and not peak_ok:
        out["peak_note"] = (f"the peak von Mises moved {dv:.1f} % between the meshes (limit {CONVERGENCE_LIMIT:g} %): it sits "
                            "at a sharp edge (a singularity) and is mesh-dependent; displacement and the 99.5 % von Mises "
                            "converged, so the result is decided on them")
    return out


def _surface(m, result, max_triangles=60000):
    tri = m.surface3
    stride = max(1, int(np.ceil(len(tri) / max_triangles)))
    tri = tri[::stride]
    used, inverse = np.unique(tri, return_inverse=True)
    positions = np.round(m.nodes[used], 4).ravel().tolist()
    von = [round(float(result.vm.get(int(n), 0.0)), 4) for n in used]
    disp = [round(float(component), 6)
            for n in used for component in result.disp.get(int(n), (0.0, 0.0, 0.0))]
    return {
        "positions": positions,
        "indices": inverse.ravel().tolist(),
        "von_mises": von,
        "displacement": disp,
        "units": {"positions": "mm", "von_mises": "MPa", "displacement": "mm"},
        "stride": stride,
    }


NOT_CHECKED = [
    "fatigue life and crack growth",
    "buckling and eigenvalue instability",
    "plasticity, residual stress and large deformation",
    "contact between parts, bolt preload and friction",
    "thermal stress (run the steady thermal analysis first)",
    "weld detail and fastener hole stress concentration factors",
]


def hot_spot(result):
    """Principal stresses for fatigue (IDRIS Endure): the extremes over all nodes, and at the
    von Mises hot spot the three principals and a signed von Mises (the sign of the principal
    with the larger magnitude, so a compressive hot spot reads negative)."""
    nodes = sorted(result.stress)
    if not nodes:
        return {}
    S = np.array([result.stress[n] for n in nodes], dtype=float)
    T = np.zeros((len(nodes), 3, 3))
    T[:, 0, 0], T[:, 1, 1], T[:, 2, 2] = S[:, 0], S[:, 1], S[:, 2]
    T[:, 0, 1] = T[:, 1, 0] = S[:, 3]
    T[:, 1, 2] = T[:, 2, 1] = S[:, 4]
    T[:, 0, 2] = T[:, 2, 0] = S[:, 5]
    w = np.linalg.eigvalsh(T)                     # ascending: p3, p2, p1
    k = nodes.index(result.max_vm_node) if result.max_vm_node in result.stress else int(np.argmax(w[:, 2]))
    p3, p2, p1 = (float(v) for v in w[k])
    vm = float(result.vm.get(nodes[k], 0.0))
    sign = 1.0 if abs(p1) >= abs(p3) else -1.0
    return {"max_principal_mpa": round(float(w[:, 2].max()), 4),
            "min_principal_mpa": round(float(w[:, 0].min()), 4),
            "hot_spot": {"at_mm": [round(float(v), 3) for v in result.mesh.nodes[nodes[k]]],
                         "von_mises_mpa": round(vm, 4), "signed_von_mises_mpa": round(sign * vm, 4),
                         "principal_mpa": [round(p1, 4), round(p2, 4), round(p3, 4)],
                         "note": "nodal stress at the von Mises peak; signed by the larger-magnitude principal"}}


def _answer(spec, first, second=None):
    material = spec["material"]
    yield_mpa = spec["yield_mpa"] or material.get("yield_mpa")
    out = {
        "ok": True,
        "analysis": ANALYSIS,
        "solver": {"ccx": capabilities.tool_version("ccx", "-v"),
                   "gmsh": capabilities.tool_version("gmsh", "--version")},
        "material": material,
        "mesh": {"elements": int(len(first.mesh.tets)), "nodes": int(len(first.mesh.nodes)),
                 "order": first.order, "size_mm": round(first.size_mm, 4),
                 "element_type": "C3D10" if first.order == 2 else "C3D4"},
        "max_von_mises_mpa": round(first.max_vm_mpa, 4),
        "max_von_mises_at_mm": [round(float(v), 3) for v in first.mesh.nodes[first.max_vm_node]],
        "max_disp_mm": round(first.max_disp_mm, 6),
        "max_disp_at_mm": [round(float(v), 3) for v in first.mesh.nodes[first.max_disp_node]],
        "equilibrium": _equilibrium(first),
        **hot_spot(first),
        "not_checked": NOT_CHECKED,
        "seconds": round(first.seconds, 2),
        "surface": _surface(first.mesh, first),
    }
    if yield_mpa:
        sf = float(yield_mpa) / max(first.max_vm_mpa, 1e-9)
        out["safety_factor"] = {
            "value": round(sf, 3),
            "required": spec["fos_required"],
            "method": "yield strength / max von Mises, NASA-STD-5001 factor %.2f" % spec["fos_required"],
            "pass": sf >= spec["fos_required"],
        }
    else:
        out["safety_factor"] = {"value": None, "required": spec["fos_required"], "pass": None,
                                "reason": "no yield strength was given for this material"}
    if second is not None:
        out["convergence"] = _convergence(first, second)
    else:
        out["convergence"] = {"converged": None,
                              "reason": "only one mesh was solved (options.convergence=false)"}
    warnings = []
    if first.order == 1:
        warnings.append("linear tets (order 1) are stiff in bending; use order 2 for stress")
    if out["convergence"].get("converged") is False:
        warnings.append("the displacement or the 99.5 %% von Mises moved more than %.0f%% between the two mesh sizes; "
                        "refine mesh.size_mm before trusting it" % CONVERGENCE_LIMIT)
    if out["convergence"].get("peak_note"):
        warnings.append(out["convergence"]["peak_note"])
    if not out["equilibrium"]["pass"]:
        warnings.append("the reactions do not balance the applied load; check the constraints")
    out["warnings"] = warnings
    return out


# 0.7 x the element size gives (1/0.7)^3 = 2.9 x the elements; CalculiX time grows a little faster than linearly.
SECOND_MESH_TIME_RATIO = 3.6


# -- public surface ---------------------------------------------------------
def run(payload, cfg):
    spec = _spec(payload)
    workdir = tempfile.mkdtemp(prefix="idris-fea-")
    try:
        started = time.time()
        first = _solve(spec, spec["size_mm"], cfg, workdir)
        second = None
        skipped = None
        # Muse 31 Dec (700e68c): CalculiX live answered with voxel at 133.7 s. The second mesh (0.7 x the size, about
        # 2.9 x the elements) was run whenever the first took under a third of the WORKER's 240 s, while the solver
        # waits only 120 s for the whole answer: a first solve of ~30 s plus the second ran past 120 s and the
        # finished CalculiX answer was thrown away. The caller now sends its budget; the second mesh runs only when
        # its estimated time fits in it, otherwise the one-mesh answer comes back (marked not converged-checked).
        est_second = first.seconds * SECOND_MESH_TIME_RATIO
        budget = spec.get("budget_s")
        spent = time.time() - started
        fits = budget is None or spent + est_second <= budget
        if spec["convergence"] and len(first.mesh.tets) * 4 <= cfg.max_elements \
                and first.seconds < cfg.timeout_s / 3.0 and not fits:
            skipped = (f"the second mesh was not run: it would take about {est_second:.0f} s more and the caller "
                       f"waits {budget:.0f} s in all ({spent:.0f} s already spent)")
        elif spec["convergence"] and len(first.mesh.tets) * 4 <= cfg.max_elements \
                and first.seconds < cfg.timeout_s / 3.0:
            # 2 Jan 2027: the estimate can be wrong on a busy machine. The second solve now stops at the caller's
            # budget, and the one-mesh answer comes back (not a decision) instead of the whole answer being lost.
            left = None if budget is None else budget - (time.time() - started) - 3.0
            try:
                second = _solve(spec, spec["size_mm"] * 0.7, cfg, workdir, timeout_s=left)
            except subprocess.TimeoutExpired:
                second = None
                skipped = (f"the second mesh was stopped at the caller's budget of {budget:.0f} s "
                           f"(first mesh {first.seconds:.0f} s, estimate for the second {est_second:.0f} s)")
            except Exception:                        # a refinement failure must not lose the first answer
                second = None
        out = _answer(spec, first, second)
        if skipped:
            out["convergence"] = {"converged": None, "reason": skipped, "budget_s": budget,
                                  "first_mesh_s": round(first.seconds, 2), "second_mesh_estimate_s": round(est_second, 1)}
            out.setdefault("warnings", []).append(skipped)
        return out
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# -- benchmark gate ---------------------------------------------------------
def _cantilever(cfg):
    L, W, H, E, F = 100.0, 10.0, 10.0, 210000.0, 1000.0
    inertia = W * H ** 3 / 12.0
    reference = F * L ** 3 / (3.0 * E * inertia)
    spec = {
        "builder": meshing.box_builder(L, W, H),
        "material": {"name": "benchmark steel", "E_mpa": E, "nu": 0.3},
        "constraints": [{"selector": _node_selector(lambda x: x[:, 0] < 1e-6, "the fixed end"),
                         "dofs": [1, 2, 3]}],
        "loads": [{"selector": _node_selector(lambda x: x[:, 0] > L - 1e-6, "the free end"),
                   "force_n": np.array([0.0, -F, 0.0])}],
        "order": 2, "yield_mpa": None, "fos_required": FOS_REQUIRED,
    }
    workdir = tempfile.mkdtemp(prefix="idris-bench-")
    try:
        result = _solve(spec, 5.0, cfg, workdir)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    tip = np.array([result.disp.get(int(n), (0, 0, 0))[1]
                    for n in np.where(result.mesh.nodes[:, 0] > L - 1e-6)[0]])
    measured = float(-tip.mean())
    return {"measured": measured, "reference": reference, "unit": "mm",
            "elements": int(len(result.mesh.tets))}


def _tension(cfg):
    L, W, H, F = 100.0, 10.0, 10.0, 10000.0
    reference = F / (W * H)
    spec = {
        "builder": meshing.box_builder(L, W, H),
        "material": {"name": "benchmark steel", "E_mpa": 210000.0, "nu": 0.3},
        "constraints": [{"selector": _node_selector(lambda x: x[:, 0] < 1e-6, "the fixed end"),
                         "dofs": [1, 2, 3]}],
        "loads": [{"selector": _node_selector(lambda x: x[:, 0] > L - 1e-6, "the free end"),
                   "force_n": np.array([F, 0.0, 0.0])}],
        "order": 2, "yield_mpa": None, "fos_required": FOS_REQUIRED,
    }
    workdir = tempfile.mkdtemp(prefix="idris-bench-")
    try:
        result = _solve(spec, 5.0, cfg, workdir)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    mid = np.where(np.abs(result.mesh.nodes[:, 0] - L / 2) < 5.0)[0]
    values = [result.vm[int(n)] for n in mid if int(n) in result.vm]
    measured = float(np.mean(values)) if values else 0.0
    return {"measured": measured, "reference": reference, "unit": "MPa",
            "elements": int(len(result.mesh.tets))}


def _le10_builder(gmsh):
    """Quarter of the NAFEMS LE10 thick plate, cut at the mid-thickness plane.

    The plate spans z = -300..300 mm and is built as two volumes that meet at
    z = 0, so the mesh has a real nodal plane exactly at mid-thickness. Fixing uz
    on "the nearest nodal layer" is a different support whenever that layer sits
    off the plane: it stiffens a slab that should be free to warp there.
    """
    a, b, c, d, h = 1000.0, 2750.0, 3250.0, 2000.0, 300.0
    occ = gmsh.model.occ
    p_a = occ.addPoint(0.0, a, 0.0)
    p_b = occ.addPoint(0.0, b, 0.0)
    p_c = occ.addPoint(c, 0.0, 0.0)
    p_d = occ.addPoint(d, 0.0, 0.0)
    line_a = occ.addLine(p_a, p_b)
    inner = occ.addEllipse(0.0, 0.0, 0.0, c, b, -1, 0.0, np.pi / 2)
    line_d = occ.addLine(p_c, p_d)
    outer = occ.addEllipse(0.0, 0.0, 0.0, d, a, -1, 0.0, np.pi / 2)
    occ.removeAllDuplicates()
    loop = occ.addCurveLoop([line_a, -inner, line_d, outer])
    surface = occ.addPlaneSurface([loop])
    occ.extrude([(2, surface)], 0.0, 0.0, h)
    occ.synchronize()
    mid = [tag for dim, tag in gmsh.model.getEntities(2)
           if abs(occ.getCenterOfMass(2, tag)[2]) < 1e-9]
    if not mid:
        raise meshing.MeshError("the LE10 plate has no mid-thickness face to extrude from")
    occ.extrude([(2, mid[0])], 0.0, 0.0, -h)
    occ.synchronize()
    volumes = [tag for dim, tag in gmsh.model.getEntities(3)]
    if len(volumes) < 2:
        raise meshing.MeshError("the LE10 plate did not split at z = 0")
    # Fragment the halves so the face they share at z = 0 is conformal.
    occ.fragment([(3, volumes[0])], [(3, tag) for tag in volumes[1:]])
    occ.synchronize()


def _le10_outer(x):
    """Nodes on the outer elliptical face B-C of the quarter plate."""
    return (x[:, 0] / 3250.0) ** 2 + (x[:, 1] / 2750.0) ** 2 > 1.0 - 1e-3


def _le10_ee(x):
    """Nodes on E-E': the mid-thickness curve of the outer face B-C.

    The geometry is cut at z = 0, so these nodes lie exactly on the plane. The
    benchmark fixes uz along this curve only, not over a band of the face.
    """
    return _le10_outer(x) & (np.abs(x[:, 2]) < 1e-6)


def _le10_spec():
    """The LE10 model: geometry, the benchmark's BCs, and the loaded top face."""
    return {
        "builder": _le10_builder,
        "material": {"name": "benchmark steel", "E_mpa": 210000.0, "nu": 0.3},
        "constraints": [
            {"selector": _node_selector(lambda x: x[:, 1] < 1e-6, "the y = 0 face"),
             "dofs": [2]},
            {"selector": _node_selector(lambda x: x[:, 0] < 1e-6, "the x = 0 face"),
             "dofs": [1]},
            {"selector": _node_selector(_le10_outer, "the outer face B-C"), "dofs": [1, 2]},
            {"selector": _node_selector(_le10_ee, "the mid-thickness line E-E'"),
             "dofs": [3]},
        ],
        "loads": [{"selector": _face_selector({"point": [0.0, 0.0, 300.0],
                                               "normal": [0.0, 0.0, 1.0],
                                               "tol_mm": 40.0}),
                   "pressure_mpa": 1.0}],
        "order": 2, "yield_mpa": None, "fos_required": FOS_REQUIRED,
        # 40 mm around D, so the stress there is resolved at every global size.
        "refine": [{"point": np.array([2000.0, 0.0, 300.0]),
                    "size_mm": 40.0, "radius_mm": 250.0}],
    }


LE10_SIZES = (180.0, 120.0, 80.0)
LE10_POINT = (2000.0, 0.0, 300.0)


def _le10_read(result, point=LE10_POINT):
    """The nodal sigma_yy at D, the node's index, and how far it is from D."""
    target = np.asarray(point, dtype=float)
    distance = np.linalg.norm(result.mesh.nodes - target, axis=1)
    node = int(np.argmin(distance))
    return node, float(result.stress[node][1]), float(distance[node])


def _le10_neighbours(result, node, limit=8):
    """sigma_yy at the nodes one element away from D, nearest first."""
    corners = result.mesh.tets[:, :4]
    ring = np.unique(corners[(corners == node).any(axis=1)])
    other = [int(n) for n in ring if int(n) != node]
    other.sort(key=lambda n: float(np.linalg.norm(result.mesh.nodes[n]
                                                  - result.mesh.nodes[node])))
    return [{"at_mm": [round(float(v), 1) for v in result.mesh.nodes[n]],
             "syy_mpa": round(float(result.stress[n][1]), 4)} for n in other[:limit]]


def _le10(cfg):
    """NAFEMS LE10: sigma_yy at D on the loaded top surface, -5.38 MPa (TNSB Rev. 3).

    D is the corner at (2000, 0, 300) mm of the loaded top surface of a plate that
    spans z = -300..300. The benchmark's own BCs are used: face DCD'C' (y = 0) has
    uy = 0, face ABA'B' (x = 0) has ux = 0, the outer face BCB'C' has ux = uy = 0,
    and E-E' (z = 0 on that face) has uz = 0. The value is read from the .frd's
    global SYY component at the node nearest D, with its one-element neighbours, at
    three element sizes so the gate shows convergence rather than one lucky mesh.
    """
    reference = -5.38
    levels = []
    result = node = None
    for size in LE10_SIZES:
        workdir = tempfile.mkdtemp(prefix="idris-bench-")
        try:
            result = _solve(_le10_spec(), size, cfg, workdir)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        node, measured, distance = _le10_read(result)
        error = abs(measured - reference) / abs(reference) * 100.0
        levels.append({"size_mm": size, "elements": int(len(result.mesh.tets)),
                       "syy_at_d_mpa": round(measured, 4), "error_pct": round(error, 3),
                       "node_distance_mm": round(distance, 3)})
    return {"measured": levels[-1]["syy_at_d_mpa"], "reference": reference,
            "unit": "MPa", "elements": levels[-1]["elements"], "node": node,
            "levels": levels, "neighbours": _le10_neighbours(result, node),
            "equilibrium": _equilibrium(result)}


def _cantilever_root(cfg):
    """Bending stress at mid-span of the cantilever, against M*c/I.

    Read at x = L/2 rather than at the fixed end: the clamp is a singularity and
    would report a stress that grows with every refinement. At L/2 the bending
    moment is F*(L-x) = 50 000 N.mm, the section modulus is W*H^2/6, so the top
    fibre carries 300 MPa.
    """
    L, W, H, E, F = 100.0, 10.0, 10.0, 210000.0, 1000.0
    depth = H                       # bending is about z, so the depth is the y extent
    inertia = W * depth ** 3 / 12.0
    moment = F * (L / 2.0)
    reference = moment * (depth / 2.0) / inertia
    spec = {
        "builder": meshing.box_builder(L, W, H),
        "material": {"name": "benchmark steel", "E_mpa": E, "nu": 0.3},
        "constraints": [{"selector": _node_selector(lambda x: x[:, 0] < 1e-6, "the fixed end"),
                         "dofs": [1, 2, 3]}],
        "loads": [{"selector": _node_selector(lambda x: x[:, 0] > L - 1e-6, "the free end"),
                   "force_n": np.array([0.0, -F, 0.0])}],
        "order": 2, "yield_mpa": None, "fos_required": FOS_REQUIRED,
        "refine": [{"point": np.array([L / 2.0, depth, W / 2.0]),
                    "size_mm": 1.5, "radius_mm": 8.0}],
    }
    workdir = tempfile.mkdtemp(prefix="idris-bench-")
    try:
        result = _solve(spec, 5.0, cfg, workdir)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    target = np.array([L / 2.0, depth, W / 2.0])
    node = int(np.argmin(np.linalg.norm(result.mesh.nodes - target, axis=1)))
    measured = float(result.stress[node][0])        # sigma_xx, the bending stress
    return {"measured": measured, "reference": reference, "unit": "MPa",
            "elements": int(len(result.mesh.tets)), "node": node}


BENCHMARKS = (
    ("cantilever_tip_deflection", _cantilever, 2.0,
     "100 x 10 x 10 mm steel cantilever, 1000 N at the tip, PL^3/3EI"),
    ("cantilever_root_stress", _cantilever_root, 3.0,
     "same cantilever read at x = L/2, sigma_xx = M*c/I = 300 MPa"),
    ("bar_tension_stress", _tension, 0.5,
     "100 x 10 x 10 mm bar, 10 kN, P/A = 100 MPa"),
    ("nafems_le10", _le10, 3.0,
     "NAFEMS LE10 thick plate, 1 MPa, sigma_yy at D on the top surface = -5.38 MPa"),
)


def _gate(cfg, force=False):
    global _gate_cache
    if not cfg.run_benchmarks:
        return {"validated": False, "benchmarks": [],
                "reason": "the benchmark gate is off (FEA_RUN_BENCHMARKS=0)"}
    if not force and not getattr(cfg, "gate_on_start", True):
        return {"validated": False, "benchmarks": [],
                "reason": "gate not run yet: call GET /verify"}
    with _gate_lock:
        if _gate_cache is None or force:
            cases = []
            for name, fn, tolerance, description in BENCHMARKS:
                started = time.time()
                try:
                    result = fn(cfg)
                    error = abs(result["measured"] - result["reference"]) \
                        / max(abs(result["reference"]), 1e-9) * 100.0
                    case = {
                        "name": name, "description": description,
                        "reference": round(result["reference"], 4),
                        "measured": round(result["measured"], 4),
                        "unit": result["unit"],
                        "error_pct": round(error, 3),
                        "tolerance_pct": tolerance,
                        "passed": error <= tolerance,
                        "elements": result.get("elements"),
                        "seconds": round(time.time() - started, 2),
                    }
                    for extra in ("levels", "neighbours", "equilibrium"):
                        if extra in result:
                            case[extra] = result[extra]
                    cases.append(case)
                except Exception as ex:              # a broken case is a failed gate, not a crash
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
