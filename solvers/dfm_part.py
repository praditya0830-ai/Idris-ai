"""DFM of any part from its triangle mesh (v0.39 P3): POST /dfm/part, and the same code behind /solve/dfm_part.

The rules and their sources are in physics/dfm_rules.py; the measurements are in physics/dfm_part.py. This
module only adapts them to the solver contract, so the numbers and the verdicts stay in one place.
"""
import os

import numpy as np

from ace_core import SolverSpec, Benchmark, Check, register
from physics import dfm_part as dp
from physics import dfm_rules

MATERIALS = sorted({m for per in dfm_rules.WALL_MIN_MM.values() for m in per})
PROCESSES = sorted(dfm_rules.WALL_MIN_MM)


def _run(p, progress):
    progress("Measuring the mesh", 0.2)
    try:
        m = dp.measure(p)
    except ValueError as e:
        return {"ok": False, "errors": [str(e)]}
    progress("Applying the rules", 0.9)
    checks = []
    for c in m["checks"]:
        # a rule whose source is not verified is a warning, never a failed check; only a rule with two
        # numbers can be a pass/fail criterion (a list of odd drill diameters cannot)
        if c["status"] not in ("pass", "fail", "warn"):
            continue
        if not isinstance(c.get("value"), (int, float)) or not isinstance(c.get("limit"), (int, float)):
            continue
        # E2: bend radius, hole-to-bend, inside corner and fillet leg pass at or above their limit, like a wall
        kind = "min" if c["id"] in ("min_wall", "sheet_bend", "sheet_hole_bend", "bend_radius",
                                    "hole_to_bend", "inside_corner_radius", "weld_min_fillet",
                                    "shop_tolerance") else "max"
        # a warning is shown beside its limit but is not a decision: a guideline whose source is not verified
        # must never turn the panel into a FAIL (contract.Check: status="not_checked")
        checks.append(Check(str(c["check"]), float(c["value"]), float(c["limit"]), str(c.get("unit") or "mm"),
                            kind, (c.get("source") or c["status"].upper())[:300],
                            status="not_checked" if c["status"] == "warn" else ""))
    warnings = [f"{c['check']}: {c['message']}" for c in m["checks"] if c["status"] == "not_checked"]
    warnings += [f"{c['check']}: {c['message']}" for c in m["failed"] if c["id"] == "drill_size"]
    warnings += [f"{c['check']}: {c['message']}" for c in m["warned"]]
    if m["failed"]:
        warnings.append(f"{len(m['failed'])} rule(s) failed: "
                        + "; ".join(f"{c['check']}: {c['message']}" for c in m["failed"]))
    out = {k: v for k, v in m.items() if k not in ("checks", "failed", "warned", "not_checked")}
    # every field of a check is passed on, not a fixed list: X1b put `diameters_mm` on the drill finding and
    # a fixed whitelist here silently dropped it, so the route could never answer with the table it built.
    out["findings"] = [dict(c) for c in m["checks"]]
    out["not_checked"] = len(m["not_checked"])
    out["summary"] = dp.summary(m)
    # P12: a guideline row that did not pass is a warning with its number and its limit, listed by name so an
    # OK verdict can never hide it. A clean DFM (no warned row, nothing failed) leaves this empty and stays OK.
    # E2: an applicable rule that could not be judged is named here too, so the envelope gives
    # OK_WITH_WARNINGS instead of a plain PASS over an unchecked registered rule (briefs 40/41/43/99).
    out["verdict_warnings"] = [f"{c['check']}: {c['message']}" for c in m["warned"]]
    out["verdict_warnings"] += [f"belum dicek: {c['check']}: {c['message']}" for c in m["not_checked"]
                                if c.get("applicable", True)]
    out["verdict_failed"] = [f"{c['check']}: {c['message']}" for c in m["failed"]]
    progress("Done", 1.0)
    if m.get("winding_inconsistent"):
        # E2 (briefs 46/99): inconsistent winding is an ERROR, not a quiet not_checked beside a PASS — a
        # normal there does not say which side the material is on, so no verdict is issued for this mesh.
        wd = m.get("winding") or {}
        return {"ok": False, "outputs": out, "checks": checks, "warnings": warnings,
                "errors": [f"orientasi muka tidak konsisten: {wd.get('same_direction')} dari "
                           f"{wd.get('shared_edges')} shared edges are traversed the same way by both faces; "
                           f"fix the mesh winding and re-run — no DFM verdict is issued for this mesh"]}
    return {"outputs": out, "checks": checks, "warnings": warnings}


def _box_mesh(L, W, H):
    from assembly3d import build_box
    v, f = build_box(0, L, 0, W, 0, H)
    T = np.asarray(v, float)[np.asarray(f)]
    return {"positions": T.reshape(-1).tolist(), "indices": list(range(len(T) * 3))}


PLATE = {**_box_mesh(20, 20, 2), "process": "cnc", "material": "aluminium"}
BLOCK = {**_box_mesh(40, 20, 10), "process": "fdm", "material": "pla"}

register(SolverSpec(
    name="dfm_part", version="1.4.0", domain="manufacturing", fidelity="L2",
    summary="Manufacturability of any part from its triangle mesh: measured wall thickness (exact ray-triangle "
            "cast), undercuts and 3-axis tool access, inside corners, FDM overhang, cast draft, declared hole "
            "diameters against the drill series, each with the rule's source and source status.",
    method="Exact Moller-Trumbore ray casting from every sampled surface triangle along its inward normal, "
           "accelerated by a uniform triangle grid, for wall thickness (a voxel fallback reports its cell size "
           "above 150k triangles); a ray along the tool axis and the face normals for undercuts and 3-axis tool "
           "access; the angle between the two faces that share an edge for inside corners; face-normal angles "
           "for FDM overhang and cast draft; limits from physics/dfm_rules.py (AWS D1.1 Table 7.7, DIN 338 / "
           "ISO 235 series, workshop guidelines marked as such)",
    schema={
        "stl_base64": {"type": "string", "max_len": 30_000_000},
        "positions": {"type": "array", "items_type": "number", "max_items": 3_000_000},
        "indices": {"type": "array", "items_type": "integer", "max_items": 3_000_000},
        "process": {"type": "string", "enum": PROCESSES, "default": "cnc"},
        "material": {"type": "string", "enum": MATERIALS, "default": "aluminium"},
        "holes": {"type": "array", "max_items": 200, "items_type": "object"},
        "build_direction": {"type": "array", "items_type": "number", "max_items": 3},
        "pull_direction": {"type": "array", "items_type": "number", "max_items": 3},
        "overhang_deg": {"type": "number", "min": 0, "max": 90, "default": 45.0},
        "draft_deg": {"type": "number", "min": 0, "max": 20, "default": 1.0},
        "tool_axis": {"type": "array", "items_type": "number", "max_items": 3},
        "tool_radius_mm": {"type": "number", "min": 0.1, "max": 100},
        # E2: the registered sheet/weld rules need their declared numbers; bend fields used to be rejected
        # as unknown, so brief 40 could not even state its bend radius.
        "sheet": {"type": "object"},
        "bends": {"type": "array", "max_items": 200, "items_type": "object"},
        "bend_radius_mm": {"type": "number", "min": 0, "max": 1000},
        "sheet_thickness_mm": {"type": "number", "min": 0, "max": 1000},
        "thickness_mm": {"type": "number", "min": 0, "max": 1000},
        "flange_mm": {"type": "number", "min": 0, "max": 10000},
        "flange_length_mm": {"type": "number", "min": 0, "max": 10000},
        "weld": {"type": "object"},
        "fillet_leg_mm": {"type": "number", "min": 0, "max": 1000},
        "weld_fillet_leg_mm": {"type": "number", "min": 0, "max": 1000},
        "weld_thickness_mm": {"type": "number", "min": 0, "max": 1000},
        # IDRIS Shopfloor (#8): one shop's own limits; rows that use them FAIL for that shop and name it
        "shop_profile": {"type": "object"},
        "tolerances": {"type": "array", "max_items": 500, "items_type": "object"},
    },
    run=_run, progress=True, warn_verdict=True,
    benchmarks=[
        Benchmark("plate-20x20x2-wall",
                  "Geometry self-check, not a published benchmark: a 20 x 20 x 2 mm plate has a 2 mm wall, and "
                  "the exact ray cast must return 2 mm within 0.25 mm",
                  PLATE, {"outputs.wall.p5_mm": 2.0}, 0.25),
        Benchmark("block-40x20x10-wall",
                  "Geometry self-check, not a published benchmark: a 40 x 20 x 10 mm block has a 10 mm wall",
                  BLOCK, {"outputs.wall.min_mm": 10.0}, 0.15),
    ],
    limitations=[
        "wall thickness comes from an exact ray-triangle cast, so it is as accurate as the mesh; a wall the ray "
        "leaves through an opening in an unclosed mesh cannot be measured and is counted as unresolved, never "
        "reported as a thick wall",
        "above 150k triangles the voxel fallback is used and reports its cell as resolution_mm; a limit finer "
        "than a quarter of that cell is not_checked instead of pass/fail",
        "holes are only checked when the caller declares them; a hole cannot be recognised reliably in a "
        "triangle mesh",
        "undercuts are judged from the six directions a mill can hold the part in: only a surface no direction "
        "reaches is a true undercut and fails; a surface another direction reaches costs a setup, and the number "
        "of setups is reported as a line-of-sight count (cutter length is the separate reach row). A declared "
        "tool_axis judges that single setup instead",
        "an inside corner is measured only where the mesh folds: a sharp crease is R0 and warns; a faceted "
        "corner gets a facet-chord radius estimate judged against a declared tool_radius_mm, and without a "
        "declared tool it is not_checked with the reason, never absent",
        "tool reach is measured per surface (depth below the top face to the first surface a downward ray "
        "meets), not by recognising a pocket: a step and a pocket give the same measurement, which is what the "
        "cutter sees; the 4 x diameter limit is a shop guideline, so it warns",
        "a mesh that is not wound consistently is an ERROR (orientasi muka tidak konsisten) and gets no DFM "
        "verdict: a normal there does not say which side the material is on",
        "every registered rule for the requested process emits a numeric row or not_checked with its reason; "
        "an applicable not_checked row blocks a plain PASS and is named in the summary as belum dicek",
        "sheet bend/hole-to-bend and weld fillet are judged from declared numbers (bend_radius_mm, "
        "sheet_thickness_mm, holes[].to_bend_mm edge distance or center_to_bend_mm, fillet_leg_mm); an "
        "undeclared thickness falls back to the measured wall and is labelled assumed",
        "a closed cavity is detected as a closed internal shell inside the part; a cavity formed by one "
        "connected shell with no internal shell is not detected by this check",
        "overhang and draft limits are workshop guidelines, not clauses in a standard, so they are warnings",
        "the wall minimum for cnc, fdm, sls, sheet and cast is a guideline (unverified source); only the weld "
        "fillet leg and the drill series are quoted from a standard",
        "a shop_profile replaces the general guideline with that shop's stated capability (wall, smallest cutter, "
        "reach, drills, machine travel, tolerance); those rows are judged pass/fail for that shop and name the "
        "profile, because the number is the shop's fact, not a workshop rule of thumb",
        "no cost, no cycle time, no tolerance stack-up",
    ],
    example=dict(PLATE, holes=[{"d": 6.0}, {"d": 6.2}]),
))
