"""IDRIS Loadbook (#4 of the CAD/FEA/DFM gap list, 21 Dec 2026): one part, several load cases, one table.

A real part sees more than one load: lifting, braking, a drop, a cornering case. Each load case here is solved as its
own static FEA run of `fea_part_3d` (same mesh, same material, same engine), and the answer is one row per case:
peak von Mises, safety factor, peak displacement and that case's status. The governing case is the one with the
lowest safety factor among the cases that could be judged.

Honest rules:
  * Cases are solved one by one. Nothing is superposed, so a non-linear effect cannot be hidden by adding results.
  * A case whose result is screening (voxel, not converged) is shown with its numbers and status not_checked. It
    is never the reason the table says "pass": the verdict is PASS only when every case was judged and passed.
  * A case that fails to solve is reported with its error; the other cases still run.
"""
from ace_core import SolverSpec, Benchmark, Check, register

from . import part_fea as _pf

MAX_CASES = 8
_PART_KEYS = ("stl_base64", "positions", "indices", "material", "E_MPa", "nu", "yield_MPa", "density_kg_m3",
              "element_size_mm", "target_elements", "design_factor", "max_deflection_mm", "convergence_study",
              "engine")


def _case_row(name, res, df):
    o = res.get("outputs") or {}
    checks = res.get("checks") or []
    sf_check = next((c for c in checks if str(c.name).startswith("part safety factor")), None)
    screening = bool(o.get("screening"))
    sf = o.get("min_safety_factor")
    if sf is None:
        status = "not_checked"
    elif screening or (sf_check is not None and not sf_check.decided):
        status = "not_checked"
    else:
        status = "pass" if sf >= df else "fail"
    defl_ok = None
    for c in checks:
        if c.name == "max deflection" and c.decided:
            defl_ok = c.passed
    if status == "pass" and defl_ok is False:
        status = "fail"
    return {"case": name, "engine": o.get("engine"), "von_mises_max_MPa": o.get("max_von_mises_MPa"),
            "von_mises_p995_MPa": o.get("von_mises_p995_MPa"), "min_safety_factor": sf,
            "max_displacement_mm": o.get("max_displacement_mm"), "screening": screening,
            "screening_reason": o.get("screening_reason"), "status": status,
            # S7 of 22 Dec 2026 (Endure <- CalculiX): the hot-spot stresses fatigue_part takes per case
            "max_principal_MPa": o.get("max_principal_MPa"), "min_principal_MPa": o.get("min_principal_MPa"),
            "hot_spot_signed_von_mises_MPa": ((o.get("hot_spot") or {}).get("signed_von_mises_mpa"))}


def _run(p, progress):
    cases = p.get("load_cases") or []
    base = {k: p[k] for k in _PART_KEYS if k in p}
    df = float(p.get("design_factor") or 2.0)
    names = [str(c.get("name") or f"Case {i + 1}") for i, c in enumerate(cases)]
    if len(set(names)) != len(names):
        return {"ok": False, "errors": ["every load case needs its own name"]}
    rows, checks, warnings, errors = [], [], [], []
    for i, (case, name) in enumerate(zip(cases, names)):
        if not isinstance(case, dict) or not case.get("loads"):
            errors.append(f"{name}: a load case needs at least one load")
            rows.append({"case": name, "status": "error", "error": "no loads"})
            continue
        supports = case.get("supports") or p.get("supports")
        if not supports:
            errors.append(f"{name}: no supports (give them on the case or once for all cases)")
            rows.append({"case": name, "status": "error", "error": "no supports"})
            continue
        progress(f"Load case {i + 1}/{len(cases)}: {name}", i / max(len(cases), 1))
        req = dict(base, supports=supports, loads=case["loads"])
        try:
            res = _pf._run(req, lambda *a, **k: None)
        except Exception as e:                      # one broken case must not hide the others
            res = {"ok": False, "errors": [f"{type(e).__name__}: {e}"]}
        if res.get("ok") is False:
            msg = "; ".join(res.get("errors") or ["the case did not solve"])
            errors.append(f"{name}: {msg}")
            rows.append({"case": name, "status": "error", "error": msg})
            continue
        row = _case_row(name, res, df)
        rows.append(row)
        sf = row["min_safety_factor"]
        if sf is not None:
            checks.append(Check(f"{name} \u2014 safety factor", sf, df, "-", "min",
                                note=("screening: " + (row["screening_reason"] or "")) if row["status"] == "not_checked"
                                else "", status="not_checked" if row["status"] == "not_checked" else ""))
        for w in res.get("warnings") or []:
            w = f"{name}: {w}"
            if w not in warnings:
                warnings.append(w)
    judged = [r for r in rows if r.get("status") in ("pass", "fail")]
    governing = min(judged, key=lambda r: r["min_safety_factor"])["case"] if judged else None
    unjudged = [r["case"] for r in rows if r.get("status") not in ("pass", "fail")]
    if unjudged:
        warnings.insert(0, "Not judged: " + ", ".join(unjudged) + ". The table can only pass when every case is "
                        "judged.")
    progress("Load cases done", 1.0)
    out = {"cases": rows, "governing_case": governing, "design_factor": df,
           "all_cases_judged": not unjudged, "method_note": "each case solved separately; no superposition"}
    if errors and not judged and not any(r.get("status") == "not_checked" for r in rows):
        return {"ok": False, "errors": errors, "outputs": out}
    if errors:
        # a case that could not run is a missing check, so the verdict cannot be PASS
        checks.append(Check("load cases that did not solve", float(len([r for r in rows if r.get("status") == "error"])),
                            0.0, "cases", "max", note="; ".join(errors)))
    return {"outputs": out, "checks": checks, "warnings": warnings}


_BOX = _pf._box_mesh(100, 10, 10)
_STEEL = {"E_MPa": 200000.0, "nu": 0.3, "yield_MPa": 250.0}
TWO_CASES = {**_BOX, **_STEEL, "engine": "voxel", "element_size_mm": 1.25,
             "supports": [{"where": {"plane": "x", "side": "min"}}],
             "load_cases": [
                 {"name": "tip bending 1 kN", "loads": [{"force_N": [0, -1000, 0], "where": {"plane": "x", "side": "max"}}]},
                 {"name": "side load 500 N", "loads": [{"force_N": [0, 0, 500], "where": {"plane": "x", "side": "max"}}]},
             ]}

register(SolverSpec(
    name="fea_load_cases", version="0.1.0", domain="structural_fea", fidelity="L2",
    summary="IDRIS Loadbook: static FEA of one part under several named load cases, one row per case "
            "(von Mises, safety factor, displacement, status) and the governing case.",
    method="Each case is a separate fea_part_3d run on the same mesh, material and engine (CalculiX C3D10 by "
           "default, voxel as screening); no superposition",
    schema={
        "stl_base64": {"type": "string", "max_len": 30_000_000},
        "positions": {"type": "array", "items_type": "number", "max_items": 3_000_000},
        "indices": {"type": "array", "items_type": "integer", "max_items": 3_000_000},
        "material": {"type": "string", "enum": list(_pf.pf.MATERIALS), "default": "aluminium"},
        "E_MPa": {"type": "number", "exclusive_min": 0, "max": 1e6},
        "nu": {"type": "number", "min": 0, "max": 0.49},
        "yield_MPa": {"type": "number", "exclusive_min": 0, "max": 1e4},
        "density_kg_m3": {"type": "number", "exclusive_min": 0, "max": 25000},
        "supports": {"type": "array", "max_items": 12, "items_type": "object"},
        "load_cases": {"type": "array", "min_items": 1, "max_items": MAX_CASES, "items_type": "object",
                       "required": True},
        "element_size_mm": {"type": "number", "exclusive_min": 0, "max": 500},
        "target_elements": {"type": "integer", "min": 500, "max": _pf.MAX_ELEMENTS, "default": 20000},
        "design_factor": {"type": "number", "min": 1.0, "max": 10.0, "default": 2.0},
        "max_deflection_mm": {"type": "number", "exclusive_min": 0},
        "convergence_study": {"type": "boolean", "default": False},
        "engine": {"type": "string", "enum": list(_pf.ENGINES), "default": "calculix"},
    },
    run=_run, progress=True,
    benchmarks=[
        Benchmark("two-cases-cantilever-box",
                  "Square bar 100x10x10 steel, clamped: case 1 tip 1 kN (Timoshenko δ = PL³/3EI + PL/κGA), "
                  "case 2 side load 500 N in z (same formula, half the deflection); each case must match its own "
                  "hand result, which proves the cases are solved separately",
                  TWO_CASES,
                  {"outputs.cases.0.max_displacement_mm": 1000 * 100**3 / (3 * 200000 * 10**4 / 12)
                   + 1000 * 100 / (5 / 6 * 200000 / 2.6 * 100),
                   "outputs.cases.1.max_displacement_mm": 500 * 100**3 / (3 * 200000 * 10**4 / 12)
                   + 500 * 100 / (5 / 6 * 200000 / 2.6 * 100)}, 0.02),
    ],
    limitations=["cases are solved separately: no load combination factors, no superposition, no sequence effects",
                 f"at most {MAX_CASES} cases per run; each case has the limits of fea_part_3d",
                 "a screening (voxel, not converged) case is shown but never judged"],
    example=TWO_CASES,
))
