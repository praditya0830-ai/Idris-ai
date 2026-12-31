"""The CalculiX engine behind `/part-check` (P0-B of 12 Dec 2026).

The Part Stress panel is still the UI, but its number now comes from the same worker the rest of IDRIS solves on
(`fea_worker/solvers/static_linear.py`: gmsh, C3D10, two element sizes, reaction equilibrium). The voxel solver
stays as the "quick screening" engine, and its result is marked screening (P0-A), never a pass.

What this module does is the join the browser could not do alone:

    the request's selectors   `{"plane": "x", "side": "min"}`, `{"box": [...]}`, `{"cylinder": {...}}`
    a face on the worker      `{"point": [...], "normal": [...]}` - a whole planar face, with its outward normal
    the request's material    the exact grade from `physics/part_fea.MATERIALS`, sent as {E_mpa, nu, yield_mpa}

Two things it refuses instead of guessing:

* a selector that covers more than one face, or a curved face, is an error with the selector in it. The worker
  takes a planar face, and a point plus an average normal cannot describe a bore or two walls.
* a material with no yield strength (cast iron) is an error for this engine: CalculiX compares von Mises with a
  yield stress, and this material has none. The screening engine reports Rankine for it.

A worker that is not there is not an error either: the caller falls back to the voxel engine and marks the answer
as screening, with the worker's own reason written on it.
"""
from __future__ import annotations

import math
import base64
import struct

import numpy as np

from physics import part_fea as pf

ENGINE = "calculix"
SOLVER_NAME = "idris-fea static_linear (CalculiX + gmsh, C3D10)"
# The share of the selected area one planar face must hold for the worker to take it. Below this the selection is
# two walls, a bore or a fillet, and sending one average normal would be a guess in disguise.
FACE_SHARE_MIN = 0.8
MESH_WHY = ("the smaller of one fortieth of the part's largest dimension and half its smallest dimension, at least "
            "0.2 mm; C3D10 (order 2), two mesh sizes for convergence")


# The 80-byte STL header must carry text. A header of NUL bytes made gmsh 4.15.2 read a binary STL as ASCII and
# answer "Error loading '<file>'", which is how the first real run of the plate gate failed on 13 Dec 2026. The reader
# stops its header line at the first NUL; with spaces it sees a binary file and takes the triangle count.
STL_HEADER = b"IDRIS part, binary STL".ljust(80, b" ")


def stl_b64(tri: np.ndarray) -> str:
    """Binary STL of the triangle soup, base64: the form the worker's gmsh step takes."""
    tri = np.asarray(tri, float).reshape(-1, 3, 3)
    out = bytearray(STL_HEADER + struct.pack("<I", len(tri)))
    for a, b, c in tri:
        n = np.cross(b - a, c - a)
        length = float(np.linalg.norm(n))
        n = n / length if length > 0 else np.zeros(3)
        out += struct.pack("<3f9fH", *n, *a, *b, *c, 0)
    return base64.b64encode(bytes(out)).decode()


def _mask(centroids: np.ndarray, where: dict, tol: float) -> np.ndarray:
    if "plane" in where:
        ax = "xyz".index(str(where["plane"]))
        v = centroids[:, ax]
        target = v.min() if str(where.get("side", "min")) == "min" else v.max()
        return np.abs(v - target) <= tol
    if "box" in where:
        lo, hi = np.asarray(where["box"], float)
        lo, hi = np.minimum(lo, hi) - tol, np.maximum(lo, hi) + tol
        return np.all((centroids >= lo) & (centroids <= hi), axis=1)
    if "cylinder" in where:
        cy = where["cylinder"]
        ax = "xyz".index(str(cy.get("axis", "z")))
        d = centroids - np.asarray(cy["center"], float)
        rad = np.linalg.norm(np.delete(d, ax, axis=1), axis=1)
        along = d[:, ax]
        L = float(cy.get("length", 1e9))
        return (rad <= float(cy["radius"]) + tol) & (np.abs(along) <= L / 2 + tol)
    raise ValueError("selector needs plane, box or cylinder")


def face_of(tri: np.ndarray, where: dict, centre: np.ndarray, tol: float) -> dict:
    """One planar face for the worker: -> {"point", "normal"}, or ValueError that names the selector.

    The normal is made outward (away from the part's centre), because the worker selects by point and direction
    and an inward normal would pick the opposite wall or nothing at all.
    """
    tri = np.asarray(tri, float).reshape(-1, 3, 3)
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    cen = (a + b + c) / 3.0
    mask = _mask(cen, where, tol) & (area > 0)
    if not mask.any():
        raise ValueError(f"selector {where} selects no surface of the part")
    nx = np.cross(b[mask] - a[mask], c[mask] - a[mask])
    nx = nx / np.maximum(np.linalg.norm(nx, axis=1, keepdims=True), 1e-12)
    outward = np.einsum("ij,ij->i", nx, cen[mask] - centre) >= 0
    nx[~outward] *= -1.0
    key = [tuple(np.round(v, 1)) for v in nx]
    groups, total = {}, float(area[mask].sum())
    for k, ar, point in zip(key, area[mask], cen[mask]):
        g = groups.setdefault(k, {"area": 0.0, "sum": np.zeros(3)})
        g["area"] += float(ar)
        g["sum"] += float(ar) * point
    best = max(groups.items(), key=lambda kv: kv[1]["area"])
    share = best[1]["area"] / total if total > 0 else 0.0
    if share < FACE_SHARE_MIN:
        raise ValueError(
            f"selector {where} covers more than one face (the largest planar part is {share * 100:.0f} % of it). "
            "The CalculiX engine assigns a whole planar face; pick one face, or use the screening engine for "
            "a bore or a curved surface")
    point = best[1]["sum"] / best[1]["area"]
    return {"point": [round(float(v), 4) for v in point], "normal": [round(float(v), 4) for v in best[0]]}


def material_of(p: dict) -> dict:
    """The exact grade from IDRIS's own table, sent to the worker as numbers - never mapped to the worker's name.

    The worker's material named "steel" is 355 MPa yield; S235 is 235 MPa. Mapping one to the other is how a part
    passes on paper and fails in the workshop, so E, nu and yield always travel explicitly with their source.
    """
    key = str(p.get("material") or "aluminium").lower()
    row = pf.MATERIALS.get(key)
    if row is None:
        raise ValueError(f"unknown material '{key}'; available: {', '.join(sorted(pf.MATERIALS))}")
    mat = {"name": row["name"], "E_mpa": float(row["E"]), "nu": float(row["nu"]),
           "yield_mpa": float(row["Sy"])}
    for k_in, k in (("E_MPa", "E_mpa"), ("nu", "nu"), ("yield_MPa", "yield_mpa")):
        if p.get(k_in):
            mat[k] = float(p[k_in])
            mat["name"] += " (values from the request)"
    if row.get("brittle") or p.get("criterion") == "rankine":
        raise ValueError(
            f"{row['name']} is brittle: CalculiX compares von Mises with a yield strength, and this material has "
            "no yield point. Use the screening engine, which judges it by Rankine against Rm")
    return {"material": mat, "source": row.get("source"), "table": "physics/part_fea.MATERIALS"}


def payload(p: dict) -> dict:
    """The worker's request for one `/part-check` part. Every number is the request's, the table's or measured."""
    tri = pf.triangles_from_input(p)
    if pf.mesh_volume(tri) <= 0:
        raise ValueError("the geometry has no volume (is the mesh closed?)")
    lo, hi = tri.reshape(-1, 3).min(axis=0), tri.reshape(-1, 3).max(axis=0)
    centre = (lo + hi) / 2.0
    tol = max(0.01 * float(np.linalg.norm(hi - lo)), 0.5)
    mat = material_of(p)
    size = p.get("element_size_mm")
    if size in (None, ""):
        # 12 Dec 2026: a thin plate (100 x 40 x 3) needs elements through its thickness, not only along its length.
        # One fortieth of the largest dimension alone gave 2.5 mm on that plate, one element through 3 mm.
        extent = float(np.max(hi - lo))
        thin = float(np.min(hi - lo))
        size = max(min(extent / 40.0, thin / 2.0), 0.2)
    size = float(size)
    supports = []
    for s in p.get("supports") or []:
        supports.append({"face": face_of(tri, s.get("where") or {}, centre, tol), "dofs": [1, 2, 3]})
    if not supports:
        raise ValueError("at least one support is needed")
    loads = []
    for ld in p.get("loads") or []:
        # 22 Dec 2026 (uji-100 brief 51): a pressure load was read as force_N [0, 0, 0] - the part was solved with no
        # load at all and could pass. A pressure goes to the worker as *DLOAD (positive pushes into the surface,
        # CalculiX's convention); a load with neither a force nor a pressure is refused, never solved as zero.
        pr = ld.get("pressure_MPa", ld.get("pressure_mpa"))
        has_force = ld.get("force_N") is not None
        if pr is not None and has_force:
            raise ValueError("a load takes force_N or pressure_MPa, not both: split it into two loads")
        if pr is None and not has_force:
            raise ValueError("each load needs force_N [fx, fy, fz] in newtons or pressure_MPa")
        face = face_of(tri, ld.get("where") or {}, centre, tol)
        if pr is not None:
            pr = float(pr)
            if not math.isfinite(pr) or pr == 0:
                raise ValueError(f"pressure_MPa must be a non-zero number, got {ld.get('pressure_MPa', ld.get('pressure_mpa'))}")
            loads.append({"face": face, "pressure_mpa": pr})
            continue
        force = [float(v) for v in ld.get("force_N")]
        if len(force) != 3:
            raise ValueError("load.force_N must be [fx, fy, fz] in newtons")
        loads.append({"face": face, "force_n": force})
    if not loads:
        raise ValueError("at least one load is needed")
    return {"stl_b64": stl_b64(tri), "mesh": {"size_mm": round(size, 3), "order": 2},
            "material": mat["material"], "constraints": supports, "loads": loads,
            "options": {"fos_required": float(p.get("design_factor") or 2.0),
                        "yield_mpa": mat["material"]["yield_mpa"]},
            "note": {"material_source": mat["source"], "material_table": mat["table"], "mesh_why": MESH_WHY,
                     "triangles": int(len(tri)), "volume_mm3": round(float(pf.mesh_volume(tri)), 3)}}


def outputs(answer: dict, body: dict, tri: np.ndarray, design_factor: float) -> dict:
    """The worker's answer in the `/part-check` shape, with the numbers a reader needs to judge it."""
    yield_mpa = float((answer.get("material") or {}).get("yield_mpa") or body["material"]["yield_mpa"])
    stress = float(answer["max_von_mises_mpa"])
    conv = answer.get("convergence") or {}
    eq = answer.get("equilibrium") or {}
    mesh = answer.get("mesh") or {}
    sf = answer.get("safety_factor") or {}
    volume = float(pf.mesh_volume(tri))
    # The volume error is a check, and a check that did not run is not 0.0 (12 Dec 2026, review of #138). A worker
    # that sends its mesh volume lets it be measured; one that does not leaves the field None with the reason.
    mesh_volume = ((answer.get("volume") or {}).get("mesh_mm3") or answer.get("mesh_volume_mm3")
                   or mesh.get("volume_mm3"))
    if mesh_volume:
        volume_row = {"mm3": round(volume, 3), "mesh_mm3": round(float(mesh_volume), 3),
                      "error_pct": round((float(mesh_volume) - volume) / volume * 100.0, 3),
                      "source": "the worker's mesh volume against the exact volume of the triangle mesh"}
    else:
        volume_row = {"mm3": round(volume, 3), "mesh_mm3": None, "error_pct": None,
                      "note": "not measured on the CalculiX path: the worker does not send its mesh volume, and "
                              "0.0 would claim a check that did not run"}
    # The 99.5th percentile is computed from the surface stress field the worker sends, and only from it. It is not
    # the peak under a second name: the peak at a clamp edge is mesh dependent, this percentile is steadier.
    von = [float(v) for v in ((answer.get("surface") or {}).get("von_mises") or []) if v is not None]
    p995 = round(float(np.percentile(von, 99.5)), 3) if len(von) >= 20 else None
    row = next((r for r in pf.MATERIALS.values() if r["name"] == body["material"].get("name")), None)
    mass = volume * float((row or {}).get("rho", 0.0)) / 1e9
    # 31 Dec 2026: the worker answers at once from a cold start and says whether the benchmark gate of its analysis had
    # passed on that instance when it solved. A CalculiX answer before its gate is shown, but as screening, never a pass.
    # Only the "still running" state is new here; a gate that finished unvalidated (benchmarks switched off, as in the
    # CI smoke container) keeps the behaviour it had before this flag existed.
    gate = answer.get("gate") or {}
    gate_ok = not (gate.get("state") == "running" and gate.get("validated") is False)
    decided = bool(conv.get("converged")) and bool(eq.get("pass")) and gate_ok
    return {
        "engine": ENGINE,
        "solver_name": SOLVER_NAME,
        "solver": answer.get("solver"),
        "element_type": mesh.get("element_type"),
        "elements": mesh.get("elements"), "nodes": mesh.get("nodes"),
        "mesh_size_mm": mesh.get("size_mm"),
        "mesh_sizes_mm": [lv.get("size_mm") for lv in (conv.get("levels") or [])],
        "convergence": conv,
        "equilibrium": eq,
        "equilibrium_error": float(eq.get("error_pct") or 0.0) / 100.0,
        "max_von_mises_MPa": stress, "von_mises_p995_MPa": p995,
        "von_mises_p995_note": (f"99.5th percentile of the {len(von)} nodal von Mises values on the surface the "
                                "worker sent" if p995 is not None else
                                "not computed: the worker sent no surface stress field to take a percentile from"),
        "max_von_mises_at_mm": answer.get("max_von_mises_at_mm"),
        "max_displacement_mm": float(answer["max_disp_mm"]),
        "max_disp_at_mm": answer.get("max_disp_at_mm"),
        "min_safety_factor": float(sf.get("value")) if sf.get("value") is not None else yield_mpa / max(stress, 1e-9),
        "yield_mpa": yield_mpa, "strength_MPa": yield_mpa, "critical_stress_MPa": stress,
        "material": answer.get("material"),
        "criterion": {"id": "von_mises",
                      "label": "von Mises equivalent stress vs Rp0.2 (ductile yielding)",
                      "strength_basis": "0.2 % proof stress, compared by CalculiX"},
        "mesh": {"elements": mesh.get("elements"), "nodes": mesh.get("nodes"), "order": mesh.get("order", 2),
                 "size_mm": mesh.get("size_mm"), "element_size_mm": mesh.get("size_mm"),
                 "element_type": mesh.get("element_type")},
        "volume": volume_row,
        "mass_kg": round(mass, 6),
        "design_factor": float(design_factor),
        "margin_of_safety": (round(float(sf.get("value")) / float(design_factor) - 1.0, 4)
                             if sf.get("value") is not None else None),
        "reaction_N": (eq.get("reactions_n") or [0.0, 0.0, 0.0]),
        "applied_loads": [({"pressure_MPa": ld["pressure_mpa"], "face": ld.get("face")} if "pressure_mpa" in ld
                           else {"force_N": ld.get("force_n"), "face": ld.get("face")}) for ld in body.get("loads") or []],
        "solve_time_s": answer.get("seconds"),
        "max_principal_MPa": answer.get("max_principal_mpa"), "min_principal_MPa": answer.get("min_principal_mpa"),
        "hot_spot": answer.get("hot_spot"),
        "safety_note": "von Mises from CalculiX, compared with the material's yield strength",
        "surface": answer.get("surface"),
        "not_checked": answer.get("not_checked") or [],
        "decided": decided,
        "screening": not decided,
        "gate": gate or None,
        "peak_note": conv.get("peak_note"),
        "screening_reason": (None if decided else
                             ("the CalculiX benchmark gate of this worker instance had not finished when it solved "
                              "(it runs once after the worker starts); run again in a minute for a checked result")
                             if not gate_ok else
                             ("the displacement or the 99.5 % von Mises moved more than the limit between the two mesh sizes"
                              if conv.get("delta_p995_pct") is not None else "the two mesh sizes moved more than the limit")
                             if conv.get("converged") is False else
                             "the reactions do not balance the applied load" if eq and not eq.get("pass") else
                             "the worker did not run two mesh sizes, so the peak stress is not shown converged"),
    }
