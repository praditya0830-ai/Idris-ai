"""IDRIS Layup (#16): flat laminate by classical lamination theory, first-ply failure. See physics/laminate.py."""
import math

from ace_core import SolverSpec, Benchmark, Check, register
from physics import laminate as L

CRITERIA = ("tsai_wu", "tsai_hill", "max_stress")
_OBJ = {"type": "object"}


def _plies(p):
    raw = p.get("plies") or []
    if not raw:
        raise ValueError("at least one ply is required")
    mat_default = p.get("material", "T300/5208")
    plies, mats = [], []
    for i, ply in enumerate(raw):
        if not isinstance(ply, dict):
            raise ValueError(f"ply {i + 1}: must be an object with angle_deg and thickness_mm")
        try:
            ang, t = float(ply.get("angle_deg")), float(ply.get("thickness_mm"))
        except (TypeError, ValueError):
            raise ValueError(f"ply {i + 1}: angle_deg and thickness_mm must be numbers")
        if not (math.isfinite(ang) and -90.0 <= ang <= 90.0):
            raise ValueError(f"ply {i + 1}: angle_deg must be between -90 and 90")
        if not (math.isfinite(t) and 0 < t <= 50):
            raise ValueError(f"ply {i + 1}: thickness_mm must be between 0 and 50")
        plies.append({"angle": ang, "thickness": t})
        mats.append(L.ply_material(ply.get("material", mat_default)))
    return plies, mats


def _run(p):
    try:
        plies, mats = _plies(p)
    except ValueError as e:
        return {"ok": False, "errors": [str(e)]}
    N = [float(p.get(k, 0.0)) for k in ("Nx", "Ny", "Nxy")]
    M = [float(p.get(k, 0.0)) for k in ("Mx", "My", "Mxy")]
    crit = str(p.get("criterion") or "tsai_wu")
    df = float(p.get("design_factor") or 1.5)
    try:
        r = L.analyse(plies, mats, N, M)
    except Exception as e:                                       # a singular ABD (e.g. zero thickness)
        return {"ok": False, "errors": [f"the laminate stiffness could not be solved: {e}"]}
    warnings = ["Classical lamination theory: thin flat laminate, plane stress, perfect bonding, first-ply failure. "
                "Interlaminar/free-edge stress, temperature and moisture strain and progressive failure are not "
                "covered."]
    if crit == "tsai_wu":
        warnings.append("Tsai-Wu interaction term F12 = -1/2 sqrt(F11 F22) (Tsai & Hahn 1980), assumed.")
    if not r["symmetric"]:
        warnings.append("The laminate is not symmetric (B != 0): in-plane load bends and twists it.")
    sources = sorted({m["source"] for m in mats})
    checks, worst = [], None
    loaded = any(abs(v) > 0 for v in N + M)
    have_strength = all(all(k in m for k in L.STRENGTH_KEYS) for m in mats)
    for row in r["plies"]:
        sr = (row.get("strength_ratio") or {}).get(crit)
        if sr is not None and (worst is None or sr < worst["strength_ratio"]):
            worst = {"ply": row["ply"], "angle_deg": row["angle_deg"], "position": row["position"],
                     "strength_ratio": sr}
    if not loaded:
        warnings.append("no load was given, so only the stiffness is computed and nothing is judged")
    elif not have_strength:
        warnings.append("a ply material has no strengths (Xt, Xc, Yt, Yc, S), so failure is not judged")
        checks.append(Check("first-ply failure strength ratio", 0.0, df, "-", "min",
                            note="ply strengths missing", status="not_checked"))
    elif worst is not None:
        sr = worst["strength_ratio"]
        checks.append(Check(f"first-ply failure strength ratio ({crit.replace('_', '-')}), ply {worst['ply']} "
                            f"({worst['angle_deg']:g} deg, {worst['position']})",
                            sr if math.isfinite(sr) else 1e9, df, "-", "min",
                            note="R = load multiplier at first-ply failure"))
    out = {"A_N_per_mm": r["A"].tolist(), "B_N": r["B"].tolist(), "D_Nmm": r["D"].tolist(),
           "thickness_mm": r["h"], "symmetric": r["symmetric"], "effective": r["effective"],
           "midplane_strain": r["midplane_strain"].tolist(), "curvature_per_mm": r["curvature_per_mm"].tolist(),
           "plies": r["plies"], "criterion": crit, "governing_ply": worst, "design_factor": df,
           "material_sources": sources}
    return {"outputs": out, "checks": checks, "warnings": warnings}


_P = 0.125
QI = {"material": "T300/5208", "criterion": "tsai_wu",
      "plies": [{"angle_deg": a, "thickness_mm": _P} for a in (0, 45, -45, 90, 90, -45, 45, 0)], "Nx": 100.0}
UNI = {"material": "T300/5208", "plies": [{"angle_deg": 60, "thickness_mm": 1.0}]}

register(SolverSpec(
    name="laminate_clt", version="0.1.0", domain="structural", fidelity="L1",
    summary="IDRIS Layup: flat composite laminate by classical lamination theory - ABD matrices, effective moduli, "
            "ply stresses and first-ply failure (Tsai-Wu, Tsai-Hill or maximum stress) under line forces and moments.",
    method="Kaw (2006) eq. 2.93/2.104 (Q, Q-bar), eq. 4.28-4.29 (ABD); failure criteria Kaw sec. 2.8; Tsai-Wu F12 "
           "per Tsai & Hahn (1980)",
    schema={
        "material": {"type": "string", "enum": list(L.MATERIALS), "default": "T300/5208"},
        "plies": {"type": "array", "min_items": 1, "max_items": 200, "items_rule": _OBJ, "required": True},
        "Nx": {"type": "number", "unit": "N/mm"}, "Ny": {"type": "number", "unit": "N/mm"},
        "Nxy": {"type": "number", "unit": "N/mm"},
        "Mx": {"type": "number", "unit": "N*mm/mm"}, "My": {"type": "number", "unit": "N*mm/mm"},
        "Mxy": {"type": "number", "unit": "N*mm/mm"},
        "criterion": {"type": "string", "enum": list(CRITERIA), "default": "tsai_wu"},
        "design_factor": {"type": "number", "min": 1.0, "max": 10.0, "default": 1.5},
    },
    run=_run,
    benchmarks=[
        Benchmark("kaw-example-2.7-qbar-60deg",
                  "Kaw, Mechanics of Composite Materials 2nd ed., Example 2.7: T300/5208 lamina at 60 deg, "
                  "Q-bar11 = 23.65, Q-bar22 = 109.4, Q-bar16 = 20.05, Q-bar26 = 54.19, Q-bar66 = 36.74 GPa "
                  "(1 mm ply, so A = Q-bar in N/mm)",
                  UNI, {"outputs.A_N_per_mm.0.0": 23650.0, "outputs.A_N_per_mm.1.1": 109400.0,
                        "outputs.A_N_per_mm.0.2": 20050.0, "outputs.A_N_per_mm.1.2": 54190.0,
                        "outputs.A_N_per_mm.2.2": 36740.0}, 0.002),
    ],
    limitations=["thin flat laminate, plane stress, perfect bonding, linear elastic plies",
                 "first-ply failure only (no progressive damage); no interlaminar or free-edge stress",
                 "no temperature or moisture strain; no curved shell (a layered shell in CalculiX comes later)"],
    example=QI,
))
