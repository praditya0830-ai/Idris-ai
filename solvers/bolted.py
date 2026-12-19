"""Bolted joint solver (cover bolts, dowels) — Shigley 10e ch. 8, ISO 898-1, VDI 2230-style checks."""
import math
from ace_core import SolverSpec, Benchmark, Check, register
from physics.bolted_joint import (METRIC, CLASSES, CLAMP_MATERIALS, joint_check, member_stiffness,
                                  wileman_stiffness, proof_load, bolt_shear_resistance, tensile_area,
                                  E_STEEL, TAN30)


_AT_M8 = math.pi / 4 * (8 - 0.9382 * 1.25) ** 2
_KB_M8 = _AT_M8 * E_STEEL / 16.0
_KM_M8 = 0.5774 * math.pi * E_STEEL * 8 / (2 * math.log(5 * (0.5774 * 16 + 0.5 * 8) / (0.5774 * 16 + 2.5 * 8)))
_C_M8 = _KB_M8 / (_KB_M8 + _KM_M8)


def _run(p):
    pos = p.get("bolt_positions_mm") or [[-30, -30], [30, -30], [-30, 30], [30, 30]]
    # Clamped-member material is never a silent default: a named clamp_material
    # sets E from the catalog design value; explicit E_cover/E_body override it;
    # neither given -> steel is ASSUMED and labelled (plus a verdict warning).
    warnings = []
    mat = p.get("clamp_material")
    if mat:
        e_mat, e_basis = CLAMP_MATERIALS[mat]
        mat_basis = f"given: clamp material {mat}; {e_basis}"
    else:
        mat, (e_mat, e_basis) = "steel", CLAMP_MATERIALS["steel"]
        mat_basis = f"assumed: clamp material not stated, steel taken; {e_basis} — confirm the clamped material"
        if not (p.get("E_cover_mpa") and p.get("E_body_mpa")):
            warnings.append(mat_basis)
    e_cover = p.get("E_cover_mpa") or e_mat
    e_body = p.get("E_body_mpa") or e_mat
    r = joint_check(p["size"], p["property_class"], p["cover_thickness_mm"], e_cover,
                    e_body, [tuple(x) for x in pos], p["shear_n"],
                    (p["moment_x_nmm"], p["moment_y_nmm"]), p["axial_n"], mu=p["friction"],
                    n_dowels=p["dowels"], d_dowel=p.get("dowel_diameter_mm"),
                    Su_body=p.get("Su_body_mpa"), Sy_cover=p.get("Sy_cover_mpa"))
    r.update({"clamp_material": mat, "clamp_material_basis": mat_basis,
              "E_cover_mpa": e_cover, "E_body_mpa": e_body})
    if warnings:
        r["verdict_warnings"] = warnings
    checks = []
    for k, v in r["safety_factors"].items():
        if r["applicable"][k] and v is not None:
            checks.append(Check(f"{k} safety factor", v, r["targets"][k], "-", "min"))
        else:  # irrelevant / unstated-strength check: shown, never a 1e9 pass
            checks.append(Check(f"{k} safety factor", 0.0, r["targets"][k], "-", "min",
                                note=r["not_checked_reasons"].get(k, "not applicable"),
                                status="not_checked"))
    return {"outputs": r, "checks": checks, "warnings": warnings}


def _run_stiffness(p):
    d, l, E = p["d_mm"], p["grip_mm"], p["E_mpa"]
    km = member_stiffness(d, [(l / 2, E), (l / 2, E)])
    # Shigley eq. 8-22: two identical members, 30° frusta, d_w = 1.5 d (closed form)
    closed = 0.5774 * math.pi * E * d / (2 * math.log(5 * (0.5774 * l + 0.5 * d) / (0.5774 * l + 2.5 * d)))
    return {"outputs": {"km_frustum_n_mm": km, "km_shigley_8_22_n_mm": closed,
                        "km_wileman_n_mm": wileman_stiffness(d, l, E, p["material"])}}


def _run_proof(p):
    size = p.get("size") or "M8"
    cls = p.get("property_class") or "8.8"
    d, pitch, _, _ = METRIC[size]
    plane = p.get("shear_plane") or "thread"
    planes = p.get("shear_planes") or 1
    out = {"size": size, "size_basis": "given" if p.get("size") else "assumed: size not stated, M8 taken",
           "property_class": cls,
           "property_class_basis": ("given" if p.get("property_class")
                                    else "assumed: property class not stated, 8.8 taken — confirm"),
           "tensile_area_mm2": round(tensile_area(d, pitch), 2),
           "proof_load_n": proof_load(size, cls)}
    res = bolt_shear_resistance(d, pitch, cls, plane)
    checks, warnings = [], []
    if res is None:
        out["shear_resistance_basis"] = (f"not checked: EN 1993-1-8 Table 3.1 does not cover class {cls}; "
                                         "no Fv,Rd claimed")
        if p.get("shear_total_n") is not None:
            checks.append(Check("bolt shear EN 1993-1-8 Fv,Rd", 0.0, 0.0, "N", "max",
                                note=out["shear_resistance_basis"], status="not_checked"))
    else:
        out.update({"Fv_Rd_n": round(res["Fv_Rd_n"], 1), "alpha_v": res["alpha_v"],
                    "fub_mpa": res["fub_mpa"], "gamma_M2": res["gamma_M2"],
                    "shear_area_mm2": round(res["shear_area_mm2"], 2),
                    "shear_plane": plane, "shear_planes": planes,
                    "shear_resistance_basis": res["basis"]})
    if p.get("shear_total_n") is not None and res is not None:
        count = p.get("count") or 1
        per_bolt = p["shear_total_n"] / count
        capacity = res["Fv_Rd_n"] * planes
        out.update({"shear_total_n": p["shear_total_n"], "count": count,
                    "count_basis": "given" if p.get("count") else "assumed: count not stated, 1 bolt taken",
                    "shear_per_bolt_n": round(per_bolt, 1),
                    "shear_capacity_per_bolt_n": round(capacity, 1),
                    "shear_utilization": round(per_bolt / capacity, 4) if capacity else None,
                    "shear_safety_factor": round(capacity / per_bolt, 3) if per_bolt > 0 else None})
        checks.append(Check("bolt shear EN 1993-1-8 Fv,Rd", per_bolt, capacity, "N", "max",
                            note=(f"per-bolt shear = {p['shear_total_n']:.0f} N / {count} bolt(s) (computed); "
                                  + res["basis"])))
    if not p.get("property_class"):
        warnings.append(out["property_class_basis"])
        out["verdict_warnings"] = warnings
    return {"outputs": out, "checks": checks, "warnings": warnings}


SCHEMA = {
    "size": {"type": "string", "enum": list(METRIC), "default": "M5"},
    "property_class": {"type": "string", "enum": list(CLASSES), "default": "8.8"},
    "cover_thickness_mm": {"type": "number", "exclusive_min": 0, "max": 200, "default": 4.0},
    "clamp_material": {"type": "string", "enum": list(CLAMP_MATERIALS),
                       "desc": "clamped-member material; sets E (steel 210000 MPa EN 1993-1-1, "
                               "aluminium 70000 MPa EN 1999-1-1). Unstated -> steel assumed, labelled"},
    "E_cover_mpa": {"type": "number", "exclusive_min": 0,
                    "desc": "explicit cover modulus; overrides clamp_material"},
    "E_body_mpa": {"type": "number", "exclusive_min": 0,
                   "desc": "explicit body modulus; overrides clamp_material"},
    "bolt_positions_mm": {"type": "array", "desc": "[[x, y], ...] in the joint plane"},
    "shear_n": {"type": "number", "min": 0, "default": 0.0},
    "moment_x_nmm": {"type": "number", "default": 0.0},
    "moment_y_nmm": {"type": "number", "default": 0.0},
    "axial_n": {"type": "number", "min": 0, "default": 0.0},
    "friction": {"type": "number", "min": 0.05, "max": 0.6, "default": 0.15},
    "dowels": {"type": "integer", "min": 0, "max": 8, "default": 0,
               "desc": "dowel pins carrying in-plane shear; 0 = none stated, slip check decides"},
    "dowel_diameter_mm": {"type": "number", "exclusive_min": 0},
    "Su_body_mpa": {"type": "number", "exclusive_min": 0,
                    "desc": "tapped-body ultimate strength; unstated -> stripping not_checked"},
    "Sy_cover_mpa": {"type": "number", "exclusive_min": 0,
                     "desc": "cover yield strength; unstated -> head pressure not_checked"},
}

register(SolverSpec(
    name="bolted_joint", version="0.1.0", domain="machine_elements", fidelity="L0",
    summary="Bolted cover joint: preload, joint constant, yield / load-factor / separation / slip safety, "
            "dowel shear, thread stripping in the tapped housing and head pressure.",
    method="Shigley 10e ch. 8 (eq. 8-17, 8-20, 8-24, 8-28…8-31), ISO 898-1 proof stress, VDI 2230-style slip, "
           "stripping and head-pressure checks; preload 0.75 F_p with ± 25 % torque scatter",
    schema=SCHEMA, run=_run, warn_verdict=True,
    benchmarks=[Benchmark(
        "shigley-8-22-joint-constant-m8",
        "Independent hand calculation, Shigley 10e: tapped steel joint M8, cover 12 mm → l' = h + d/2 = 16 mm "
        "(Table 8-7), k_b = A_t E / l' (eq. 8-17), k_m by eq. 8-22 (identical members), C = k_b/(k_b + k_m) "
        "(eq. 8-24), F_i = 0.75 S_p A_t, separation n_0 = 0.75 F_i / (P (1 − C)) at P = 2 kN",
        {"size": "M8", "cover_thickness_mm": 12.0, "E_cover_mpa": E_STEEL, "E_body_mpa": E_STEEL,
         "bolt_positions_mm": [[0, 0]], "axial_n": 2000.0, "Su_body_mpa": 600.0, "Sy_cover_mpa": 600.0},
        {"outputs.joint_constant": round(_C_M8, 4),
         "outputs.safety_factors.separation": round(0.75 * 0.75 * 580 * _AT_M8 / (2000 * (1 - _C_M8)), 3)}, 0.005)],
    limitations=["static loads (no bolt fatigue check yet)", "metric coarse ISO 4762 screws into tapped holes",
                 "thread engagement 2·d and stripping area 0.5·π·d·L_e are guideline values, not VDI 2230 full",
                 "clamp material unstated -> steel E assumed and labelled; member strengths unstated -> "
                 "stripping/head-pressure not_checked, never a silent aluminium default",
                 "checks with no load to check (slip/dowel without shear, separation without axial load) "
                 "are not_checked/applicable=false, never an infinite safety factor",
                 "friction μ = 0.15 unless given"],
    example={"size": "M10", "property_class": "8.8", "clamp_material": "steel",
             "bolt_positions_mm": [[0, 0]], "axial_n": 10000.0},
))

register(SolverSpec(
    name="bolted_stiffness", version="0.1.0", domain="machine_elements", fidelity="L0",
    summary="Member stiffness of a bolted joint from 30° pressure frusta (used by bolted_joint).",
    method="Frusta in series (Shigley eq. 8-20); compared with Shigley eq. 8-22 and Wileman's FE fit (eq. 8-23)",
    schema={"d_mm": {"type": "number", "exclusive_min": 0, "default": 10.0},
            "grip_mm": {"type": "number", "exclusive_min": 0, "default": 20.0},
            "E_mpa": {"type": "number", "exclusive_min": 0, "default": E_STEEL},
            "material": {"type": "string", "enum": ["steel", "aluminum"], "default": "steel"}},
    run=_run_stiffness,
    benchmarks=[
        Benchmark("shigley-8-22-closed-form", "Shigley 10e eq. 8-22: two identical members, 30° frusta, "
                  "d_w = 1.5 d (independent closed form), d = 10 mm, l = 20 mm, steel",
                  {"d_mm": 10.0, "grip_mm": 20.0, "E_mpa": E_STEEL},
                  {"outputs.km_frustum_n_mm": 0.5774 * math.pi * E_STEEL * 10.0 /
                   (2 * math.log(5 * (0.5774 * 20 + 5.0) / (0.5774 * 20 + 25.0)))}, 0.001),
        Benchmark("wileman-fe-fit-l-2d", "Wileman et al. (1991) FE fit, Shigley 10e eq. 8-23 / Table 8-8 (steel: "
                  "A = 0.78715, B = 0.62873); frusta agree within ±10 % for 0.5 ≤ l/d ≤ 4, checked here at l/d = 2",
                  {"d_mm": 10.0, "grip_mm": 20.0, "E_mpa": E_STEEL},
                  {"outputs.km_frustum_n_mm": E_STEEL * 10.0 * 0.78715 * math.exp(0.62873 * 10.0 / 20.0)}, 0.05),
    ],
    limitations=["axisymmetric pressure-cone model; valid when the members are wide compared with d_w"],
    example={"d_mm": 5.0, "grip_mm": 6.5, "E_mpa": 71700.0, "material": "aluminum"},
))

register(SolverSpec(
    name="bolt_proof_load", version="0.1.0", domain="machine_elements", fidelity="L0",
    summary="Proof load of a metric coarse screw (ISO 898-1) plus the EN 1993-1-8 Table 3.4 design shear "
            "resistance Fv,Rd = αv·fub·A/γM2 per shear plane; with shear_total_n + count, the per-bolt "
            "shear is computed and checked against Fv,Rd.",
    method="ISO 898-1 tensile stress area A_t = π/4 (d − 0.9382 P)² × proof stress; EN 1993-1-8 Table 3.4 "
           "shear (αv/fub/γM2 labelled catalog in the output; thread in plane unless shear_plane = shank)",
    schema={"size": {"type": "string", "enum": list(METRIC),
                     "desc": "unstated -> M8 assumed, labelled"},
            "property_class": {"type": "string", "enum": list(CLASSES),
                               "desc": "unstated -> 8.8 assumed, labelled"},
            "shear_total_n": {"type": "number", "min": 0,
                              "desc": "total in-plane shear shared by `count` bolts"},
            "count": {"type": "integer", "min": 1, "max": 1000,
                      "desc": "number of bolts sharing shear_total_n; per-bolt shear is computed"},
            "shear_plane": {"type": "string", "enum": ["thread", "shank"], "default": "thread",
                            "desc": "thread (A = As, conservative default) or shank (A = gross area)"},
            "shear_planes": {"type": "integer", "min": 1, "max": 4, "default": 1}},
    run=_run_proof, warn_verdict=True,
    benchmarks=[Benchmark(f"iso-898-1-{s.lower()}-8.8", f"ISO 898-1 proof load table, {s} coarse, class 8.8: {v:,} N",
                          {"size": s, "property_class": "8.8"}, {"outputs.proof_load_n": float(v)}, 0.01)
                for s, v in (("M5", 8230), ("M8", 21200), ("M10", 33700))]
               + [Benchmark("en1993-1-8-m12-8.8-shear",
                            "EN 1993-1-8 Table 3.4 worked values (public tables, accessed 2026-12-19): "
                            "M12 class 8.8, thread in shear plane, As = 84.3 mm² -> "
                            "Fv,Rd = 0.6·800·84.3/1.25 = 32.4 kN per shear plane",
                            {"size": "M12", "property_class": "8.8", "shear_total_n": 32400.0, "count": 1},
                            {"outputs.Fv_Rd_n": 32400.0}, 0.01)],
    limitations=["d ≤ 16 mm proof stresses",
                 "EN 1993-1-8 is the Eurocode steel-joints standard (perintah 21 Des explicitly orders it); "
                 "γM2 = 1.25 recommended value, National Annex may differ; class 12.9 is outside its "
                 "Table 3.1, so shear is not_checked there; bearing/tear-out of the connected plates "
                 "is not checked here"],
    example={"size": "M8", "shear_total_n": 8000.0, "count": 4},
))
