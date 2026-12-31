"""Static FEA of any part (Mark 1 #7): triangle mesh from the browser -> voxel hex FEA. POST /part-check."""
import math
import os

import numpy as np

import fea3d
import fea_calculix
from ace_core import SolverSpec, Benchmark, Check, register
from physics import part_fea as pf
from physics.gci import celik_gci, converged

MAX_ELEMENTS = int(os.environ.get("IDRIS_FEA_MAX_ELEMENTS", "60000"))
_SEL = {"type": "object"}
ENGINES = ("calculix", "voxel")


class WorkerWaking(RuntimeError):
    """The CalculiX worker is deployed and still starting (cold start).

    That is not a failure and it is not a reason to answer with a different engine: the Studio is told to wait and
    run again (the waking flow of #133/#104). A voxel number under a CalculiX request would be a guess with a label.
    """


def _calculix(p: dict, progress):
    """Solve on the worker. -> (result, None) or (None, the reason the worker could not answer).

    A request the worker cannot take (a selector over two faces, a brittle material) raises ValueError; that is an
    error in the request, not a reason to fall back to a different engine silently.
    """
    body = fea_calculix.payload(p)
    # the worker plans its second mesh inside what this call will wait (700e68c retest, 31 Dec)
    body["options"] = {**(body.get("options") or {}), "budget_s": max(30.0, fea3d.RUN_TIMEOUT_S - 15.0)}
    progress("Meshing and solving (CalculiX)", 0.1)
    _code, answer = fea3d.static_analysis(body)
    if answer.get("state") == "waking":
        raise WorkerWaking(str(answer.get("reason") or fea3d.WAKING))
    if (not answer.get("ok")) or answer.get("deployed") is False:
        return None, str(answer.get("reason") or answer.get("error") or "the FEA worker did not answer")
    progress("Post-processing", 1.0)
    o = fea_calculix.outputs(answer, body, pf.triangles_from_input(p), float(p.get("design_factor") or 2.0))
    sf = o["min_safety_factor"]
    decided = bool(o["decided"])
    # E1 of 15 Dec 2026: a safety factor below its limit is a decided failure even when the mesh did not
    # converge or the reactions do not balance. Refinement usually raises the peak stress, so an unconverged
    # failure stays a failure; only an unconverged pass remains screening (`not_checked`, never `pass`).
    sf_failed = sf < o["design_factor"]
    sf_note = o.get("screening_reason") or ""
    if sf_failed and not decided:
        sf_note = (sf_note + "; " if sf_note else "") + (
            "mesh belum konvergen; puncak tegangan biasanya naik dengan mesh lebih halus, "
            "jadi gagal tetap gagal")
    checks = [Check(f"part safety factor \u2014 {o['criterion']['label']}", sf, o["design_factor"], "-", "min",
                    note=sf_note, status="" if (decided or sf_failed) else "not_checked"),
              Check("force equilibrium error", o["equilibrium_error"], 5e-3, "-", "max",
                    "sum of the reactions against the applied load (worker limit 0.5 %)")]
    conv = o.get("convergence") or {}
    if conv.get("delta_disp_pct") is not None:
        checks.append(Check("peak displacement change between the two meshes", conv["delta_disp_pct"],
                            float(conv.get("limit_pct") or 5.0), "%", "max",
                            "the same model at two element sizes; more than 5 % is not converged",
                            status="" if conv.get("converged") else "not_checked"))
    if conv.get("delta_p995_pct") is not None:
        checks.append(Check("99.5 % von Mises change between the two meshes", conv["delta_p995_pct"],
                            float(conv.get("limit_pct") or 5.0), "%", "max",
                            "the steady stress measure next to a singular peak; more than 5 % is not converged",
                            status="" if conv.get("converged") else "not_checked"))
    if conv.get("delta_stress_pct") is not None and conv.get("peak_converged") is False:
        # shown beside the decision, never as one: a singular peak has no converged value to judge
        checks.append(Check("peak von Mises change between the two meshes (singular, shown only)", conv["delta_stress_pct"],
                            float(conv.get("limit_pct") or 5.0), "%", "max",
                            conv.get("peak_note") or "the peak at a sharp edge is mesh-dependent",
                            status="not_checked"))
    mesh = (o.get("solver") or {})
    warnings = list(answer.get("warnings") or [])
    warnings.append(
        f"Solved by {fea_calculix.SOLVER_NAME}: CalculiX {mesh.get('ccx') or '?'}, gmsh {mesh.get('gmsh') or '?'}; "
        f"{o.get('element_type')} mesh, {o.get('elements')} elements, {o.get('nodes')} nodes, sizes "
        f"{o.get('mesh_sizes_mm')} mm; E {o['material'].get('E_mpa'):g} MPa, nu {o['material'].get('nu'):g}, "
        f"yield {o['yield_mpa']:g} MPa from {body['note']['material_table']}.")
    if o.get("max_von_mises_at_mm"):
        warnings.append(f"Max von Mises at {o['max_von_mises_at_mm']} mm.")
    if o.get("von_mises_p995_MPa") is not None:
        warnings.append(f"99.5th percentile of the surface von Mises {o['von_mises_p995_MPa']:g} MPa: the steadier "
                        "number, away from the peak node.")
    # A fully clamped edge has no finite peak stress in a linear-elastic model: the value rises with every refinement.
    # Said next to every CalculiX answer, so a low safety factor from that peak is read as the conservative number it is.
    warnings.append("The peak von Mises at a support edge depends on the mesh (the linear-elastic stress there is "
                    "singular); the safety factor from that peak is conservative.")
    if not decided and sf_failed:
        warnings.append("FAIL: " + (o.get("screening_reason") or "the mesh did not converge") +
                        ". The safety factor is below its limit, and mesh refinement usually raises the peak "
                        "stress, so the failure stands even though the result is not converged.")
    elif not decided:
        warnings.append("SCREENING: " + (o.get("screening_reason") or "the mesh did not converge") +
                        ". The safety factor is shown with its limit but it is not a decision.")
    if o.get("not_checked"):
        warnings.append("Not covered by this analysis: " + "; ".join(o["not_checked"]) + ".")
    return {"outputs": o, "checks": checks, "warnings": warnings}, None


def _run(p, progress):
    p = dict(p, _max_elements=MAX_ELEMENTS)
    # P0-B of 12 Dec 2026: the panel's number comes from the CalculiX worker. The voxel engine stays as the quick
    # screening option, and a worker that does not answer falls back to it - marked screening, never a pass.
    worker_note = None
    row = pf.MATERIALS.get(str(p.get("material") or "aluminium").lower()) or {}
    if str(p.get("engine") or "calculix").lower() == "calculix":
        if row.get("brittle"):
            # A brittle material has no yield point, and this engine compares von Mises with one. The voxel engine
            # judges it by Rankine against Rm, so the request is solved there and the answer says why.
            worker_note = ("the material is brittle (no yield point), so the CalculiX path cannot judge it; these are "
                           "the voxel screening engine's Rankine numbers")
        else:
            try:
                got, worker_note = _calculix(p, progress)
            except WorkerWaking as e:
                # No voxel fallback here: the worker is deployed and starting. The Studio shows this state and the
                # engineer runs again in a few seconds (#133/#104).
                return {"ok": False, "checks": [], "errors": [str(e)], "warnings": [str(e)],
                        "outputs": {"state": "waking", "deployed": True, "retry_after_s": 30}}
            if got is not None:
                return got
    warnings = [pf.MATERIAL_NOTE,
                "Voxel mesh: curved faces are stair-stepped; peak stress at sharp corners, small holes and at the "
                "supports is mesh-dependent (singular) - read von_mises_p995_MPa, max_principal_MPa and the "
                "convergence study; the safety factor is the peak stress / strength of the criterion above.",
                "Supports are fully clamped (no sliding, no bolt flexibility); loads are spread evenly over the "
                "selected area."]
    try:
        o = pf.run(p, progress)
    except ValueError as e:
        return {"ok": False, "errors": [str(e)] + ([f"the CalculiX worker did not answer: {worker_note}"] if worker_note else [])}
    df = float(p.get("design_factor") or 2.0)
    crit = o.get("criterion") or {}
    sf = o.get("min_safety_factor")
    o["design_factor"] = df
    o["margin_of_safety"] = (sf / df - 1) if sf is not None else None
    # the label travels with the number: a brittle part is not judged on yield, and the check says which rule it is
    warnings.append(f"Strength criterion: {crit.get('label')}; strength {o['strength_MPa']:g} MPa "
                    f"({crit.get('strength_basis')}).")
    checks = []
    # P0-A of 12 Dec 2026: a voxel result that was never checked against a second mesh, or whose volume is off by
    # more than 5 %, is screening. Its safety factor is shown with its limit but it is NOT a pass or a fail: the
    # voxel model is too stiff for thin plates (measured: deflection -32 %, von Mises -41 % on a cantilever plate),
    # so a green number here would be a false pass.
    screen = _screening(o, bool(o.get("mesh_convergence")))
    if worker_note:
        screen = [f"the CalculiX worker did not answer: {worker_note}; these are the voxel screening engine's "
                  f"numbers"] + screen
    o["engine"] = "voxel"
    o["screening"] = bool(screen)
    o["screening_reason"] = "; ".join(screen) or None
    if sf is not None:
        checks.append(Check(f"part safety factor \u2014 {crit.get('label')}", sf, df, "-", "min",
                            note=("screening voxel result, not converged - not a decision number: "
                                  + "; ".join(screen)) if screen else "",
                            status="not_checked" if screen else ""))
        if screen:
            warnings.append("Safety factor SF %.3g is SCREENING, not a decision: %s. The number is shown grey, "
                            "never green." % (sf, "; ".join(screen)))
    else:
        warnings.append(o.get("safety_note") or "no safety factor was computed for this load case")
    checks += [Check("force equilibrium error", o["equilibrium_error"], 1e-3, "-", "max", "solver self-check"),
               Check("voxel volume error", abs(o["volume"]["error_pct"]), 5.0, "%", "max",
                     "geometry fidelity of the voxel mesh vs the exact part volume")]
    if p.get("max_deflection_mm"):
        checks.append(Check("max deflection", o["max_displacement_mm"], float(p["max_deflection_mm"]), "mm", "max"))
    if p.get("convergence_study"):
        h1 = o["mesh"]["element_size_mm"]
        hs, res = [h1], [o]
        for r_ in (1.3, 1.69):
            progress("Convergence study", 0.9)
            try:
                res.append(pf.run(p, _h=h1 * r_))
                hs.append(h1 * r_)
            except ValueError as e:
                warnings.append(f"convergence level skipped: {e}")
                break
        if len(res) == 3:
            mc = {}
            for key, label in (("max_displacement_mm", "peak displacement"), ("von_mises_p995_MPa", "99.5 % von Mises")):
                rep = celik_gci([r[key] for r in res], hs)
                rep["converged"] = converged(rep)
                mc[key] = rep
                if not rep["converged"]:
                    warnings.append(f"{label} not converged on these meshes ({rep.get('convergence')}); "
                                    "treat it as screening.")
            o["mesh_convergence"] = mc
        for r in res[1:]:
            r.pop("surface", None)
    if abs(o["volume"]["error_pct"]) > 5:
        warnings.append(f"Voxel volume differs {o['volume']['error_pct']:+.1f} % from the part: refine element_size_mm.")
    if o["margin_of_safety"] is not None and o["margin_of_safety"] < 0:
        warnings.append(f"Margin of safety {o['margin_of_safety']:.2f} < 0 at design factor {df:g}.")
    progress("Post-processing", 1.0)
    return {"outputs": o, "checks": checks, "warnings": warnings}


def _screening(o: dict, study_ran: bool) -> list:
    """The reasons this result is screening only. Empty means the numbers can carry a pass or a fail."""
    reasons = []
    if not study_ran:
        reasons.append("the convergence study did not run")
    else:
        for key, label in (("max_displacement_mm", "peak displacement"),
                           ("von_mises_p995_MPa", "99.5 % von Mises")):
            rep = (o.get("mesh_convergence") or {}).get(key) or {}
            if not rep.get("converged"):
                reasons.append(f"{label} did not converge between the meshes")
    error = abs(float((o.get("volume") or {}).get("error_pct") or 0.0))
    if error > 5.0:
        reasons.append(f"the voxel volume is {error:.1f} % off the part")
    return reasons


def _box_mesh(L, W, H):
    from assembly3d import build_box
    v, f = build_box(0, L, 0, W, 0, H)
    T = np.asarray(v, float)[np.asarray(f)]
    return {"positions": T.reshape(-1).tolist(), "indices": list(range(len(T) * 3))}


def _rod_mesh(d, L, n=128):
    from assembly3d import build_shaft
    v, f = build_shaft(d, d / 2, d / 2, 0, L, n=n)
    T = np.asarray(v, float)[np.asarray(f)]
    return {"positions": T.reshape(-1).tolist(), "indices": list(range(len(T) * 3))}


_STEEL = {"E_MPa": 200000.0, "nu": 0.3, "yield_MPa": 250.0}
BOX_EX = {**_box_mesh(100, 10, 10), **_STEEL, "element_size_mm": 1.25,
          "supports": [{"where": {"plane": "x", "side": "min"}}],
          "loads": [{"force_N": [0, -1000, 0], "where": {"plane": "x", "side": "max"}}]}
_I, _A, _k = math.pi * 10**4 / 64, math.pi * 25, 6 * 1.3 / (7 + 6 * 0.3)
ROD_EX = {**_rod_mesh(10, 100), **_STEEL, "element_size_mm": 0.7,
          "supports": [{"where": {"plane": "z", "side": "min"}}],
          "loads": [{"force_N": [1000, 0, 0], "where": {"plane": "z", "side": "max"}}]}

register(SolverSpec(
    name="fea_part_3d", version="0.1.0", domain="structural_fea", fidelity="L2",
    summary="Static FEA of any part from its triangle mesh (STL or positions/indices): supports, loads, "
            "von Mises, displacement, safety factor, optional mesh-convergence study.",
    method="Ray-cast voxelization (Z rays through voxel centres) -> 8-node hexahedra with incompatible modes, "
           "matrix-free PCG (same engine as fea_solid_block / fea_housing_3d)",
    schema={
        "stl_base64": {"type": "string", "max_len": 30_000_000},
        "positions": {"type": "array", "items_type": "number", "max_items": 3_000_000},
        "indices": {"type": "array", "items_type": "integer", "max_items": 3_000_000},
        "material": {"type": "string", "enum": list(pf.MATERIALS), "default": "aluminium"},
        "E_MPa": {"type": "number", "exclusive_min": 0, "max": 1e6},
        "nu": {"type": "number", "min": 0, "max": 0.49},
        "yield_MPa": {"type": "number", "exclusive_min": 0, "max": 1e4},
        "density_kg_m3": {"type": "number", "exclusive_min": 0, "max": 25000},
        "supports": {"type": "array", "min_items": 1, "max_items": 12, "items_type": "object"},
        "loads": {"type": "array", "min_items": 1, "max_items": 12, "items_type": "object"},
        "element_size_mm": {"type": "number", "exclusive_min": 0, "max": 500},
        "target_elements": {"type": "integer", "min": 500, "max": MAX_ELEMENTS, "default": 20000},
        "design_factor": {"type": "number", "min": 1.0, "max": 10.0, "default": 2.0},
        "max_deflection_mm": {"type": "number", "exclusive_min": 0},
        "convergence_study": {"type": "boolean", "default": False},
        "engine": {"type": "string", "enum": list(ENGINES), "default": "calculix"},
    },
    run=_run, progress=True,
    benchmarks=[
        Benchmark("cantilever-box-timoshenko",
                  "Square bar 100x10x10 from a triangle mesh, clamped face, 1 kN tip load: "
                  "Timoshenko δ = PL³/3EI + PL/(κGA), κ = 5/6",
                  BOX_EX, {"outputs.max_displacement_mm": 1000 * 100**3 / (3 * 200000 * 10**4 / 12)
                           + 1000 * 100 / (5 / 6 * 200000 / 2.6 * 100)}, 0.02),
        Benchmark("cantilever-round-bar-voxelized",
                  "Round bar Ø10 x 100 (128-facet mesh, voxelized, 0.7 mm): δ = PL³/3EI + PL/(κGA), "
                  "κ = 6(1+ν)/(7+6ν) (circular section) - checks the stair-stepped geometry",
                  ROD_EX, {"outputs.max_displacement_mm": 1000 * 100**3 / (3 * 200000 * _I)
                           + 1000 * 100 / (_k * 200000 / 2.6 * _A)}, 0.03),
    ],
    limitations=["linear elastic, small displacement, static", "voxel (cube) elements: curved faces stair-stepped",
                 "clamped supports only; no contact, no bolt preload, no gravity loads yet",
                 "pressure loads (pressure_MPa, positive into the surface) on the CalculiX worker only; the voxel "
                 "screening engine refuses them by name",
                 "peak stress at sharp corners/supports is singular: use p99.5 stress and the convergence study",
                 f"at most {MAX_ELEMENTS} elements (Render 512 MB)"],
    example=dict(BOX_EX, element_size_mm=2.5),
))
