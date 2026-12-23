"""
Idris Core — design variant generator (v0)
===========================================

Sweeps the gear design space (module, pinion teeth, face width), keeps only
designs that satisfy ALL hard constraints (envelope, bending safety factor,
contact safety factor, ratio accuracy), scores them, and returns up to five
variants taken from the Pareto front (no variant is beaten on both scores by
another one).

Scores (0-100 %), both computed from numbers, nothing invented:

  physics_pct = 70 % safety margin above the required minimum
                    (full marks at 1.5x the required safety factors)
              + 30 % lightness (mass relative to the feasible set)

  design_pct  = 40 % compactness (envelope volume relative to the feasible set)
              + 30 % smoothness (transverse contact ratio: more overlap -> quieter)
              + 30 % manufacturability rules (standard module, no near-undercut
                pinion, sensible face-width / pinion-diameter ratio, tight ratio)

NOTE: "design" here is engineering design quality / manufacturability. A real
aesthetic metric (surface styling) does not exist at this stage and is not
claimed.
"""

from __future__ import annotations

import math
from .gears import web_volume_mm3
from collections import Counter

from dataclasses import replace

from physics.gears import (
    Requirements, evaluate, stages_for_ratio,
    GEAR_MATERIALS, HOUSING_MATERIALS, STANDARD_MODULES,
)

try:                                   # ACE shaft + bearing check (tim solver); optional at import time
    from physics.variant_shafts import check_variant_shafts, shaft_plan
except Exception:                      # pragma: no cover
    check_variant_shafts = shaft_plan = None

try:                                   # ACE Goal Engine G1 (tim solver): thermal screen + engineer goals
    from physics import goal_engine
except Exception:                      # pragma: no cover
    goal_engine = None

MODULE_SWEEP = (1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0, 3.5, 4.0)
PINION_TEETH_SWEEP = range(17, 37)
FACE_WIDTH_FACTORS = range(8, 21, 2)       # b = k * m; b/m ≤ 20 (same guideline as /review DFM, v0.11)
MAX_WIDTH_TO_DIAMETER = 1.2                # b / pinion pitch diameter (same guideline as /review DFM, v0.11)


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _norm_low_is_good(value: float, lo: float, hi: float) -> float:
    return 1.0 if hi - lo < 1e-12 else 1.0 - (value - lo) / (hi - lo)


def _dfm_points(r: dict) -> float:
    d = r["design"]
    dp = d["module_mm"] * d["pinion_teeth"]
    pts = 0
    pts += d["module_mm"] in STANDARD_MODULES
    pts += d["pinion_teeth"] >= 18
    pts += 0.5 <= d["face_width_mm"] / dp <= 1.2
    pts += abs(r["kinematics"]["ratio_error_pct"]) <= 1.0
    return pts / 4.0


def sweep(req: Requirements) -> tuple[list[dict], Counter]:
    """Evaluate the whole design space. Returns (feasible designs, rejection counter)."""
    feasible: list[dict] = []
    rejected: Counter = Counter()
    total = 0
    for m in MODULE_SWEEP:
        for zp in PINION_TEETH_SWEEP:
            for k in FACE_WIDTH_FACTORS:
                b = round(k * m)
                if b / (m * zp) > MAX_WIDTH_TO_DIAMETER:
                    continue
                total += 1
                r = evaluate(req, m, zp, b)
                if r["feasible"]:
                    feasible.append(r)
                else:
                    for v in r["violations"]:
                        rejected[v] += 1
    rejected["_total_candidates"] = total
    return feasible, rejected


def _score(feasible: list[dict], req: Requirements) -> None:
    masses = [r["mass_kg"]["total"] for r in feasible]
    vols = [r["envelope_needed_mm"]["width"] * r["envelope_needed_mm"]["height"] * r["envelope_needed_mm"]["depth"]
            for r in feasible]
    m_lo, m_hi, v_lo, v_hi = min(masses), max(masses), min(vols), max(vols)

    for r, vol in zip(feasible, vols):
        sf_b, sf_h = r["stress"]["sf_bending"], r["stress"]["sf_contact"]
        margin = min(sf_b / req.min_sf_bending, sf_h / req.min_sf_contact)     # >= 1 for feasible designs
        safety = _clip01((margin - 1.0) / 0.5)
        lightness = _norm_low_is_good(r["mass_kg"]["total"], m_lo, m_hi)
        compact = _norm_low_is_good(vol, v_lo, v_hi)
        smooth = _clip01((r["stress"]["contact_ratio"] - 1.2) / 0.6)
        dfm = _dfm_points(r)
        physics = 0.7 * safety + 0.3 * lightness
        design = 0.4 * compact + 0.3 * smooth + 0.3 * dfm
        r["_margin"] = margin
        r["_vol"] = vol
        r["_phys"] = physics
        r["_des"] = design
        r["scores"] = {
            "physics_pct": int(round(physics * 100)),
            "design_pct": int(round(design * 100)),
            "breakdown": {
                "safety_margin": round(safety, 3), "lightness": round(lightness, 3),
                "compactness": round(compact, 3), "smoothness": round(smooth, 3),
                "manufacturability": round(dfm, 3),
            },
        }


def _pareto_layers(items: list[dict]) -> list[list[dict]]:
    """Peel off successive Pareto fronts on (physics, design); higher is better for both."""
    remaining = list(items)
    layers = []
    while remaining:
        front = [a for a in remaining
                 if not any(b["_phys"] >= a["_phys"] and b["_des"] >= a["_des"]
                            and (b["_phys"] > a["_phys"] or b["_des"] > a["_des"]) for b in remaining)]
        layers.append(front)
        remaining = [r for r in remaining if r not in front]
    return layers


def _pick_spread(front: list[dict], n: int) -> list[dict]:
    """Up to n designs evenly spread along a front sorted by physics score."""
    front = sorted(front, key=lambda r: (-r["_phys"], -r["_des"]))
    if len(front) <= n:
        return front
    idx = sorted({round(i * (len(front) - 1) / (n - 1)) for i in range(n)})
    return [front[i] for i in idx]


def _select(feasible: list[dict], n: int) -> list[dict]:
    """Prefer the Pareto front; if it has fewer than n designs, add the best of the next layers."""
    layers = _pareto_layers(feasible)
    chosen = _pick_spread(layers[0], n)
    for r in chosen:
        r["pareto_layer"] = 1
    li = 1
    seen = {(r["design"]["module_mm"], r["design"]["pinion_teeth"], r["design"]["face_width_mm"]) for r in chosen}
    while len(chosen) < n and li < len(layers):
        for r in sorted(layers[li], key=lambda r: -(r["_phys"] + r["_des"])):
            sig = (r["design"]["module_mm"], r["design"]["pinion_teeth"], r["design"]["face_width_mm"])
            if sig not in seen and len(chosen) < n:
                seen.add(sig)
                r["pareto_layer"] = li + 1
                chosen.append(r)
        li += 1
    return chosen


_CRITERIA = [   # (key, label, sort key: smaller = better), in tag priority order
    ("safety",   "Maximum structural safety margin", lambda r: -r["_margin"]),
    ("light",    "Lightweight optimized",            lambda r: r["mass_kg"]["total"]),
    ("compact",  "Compact footprint",                lambda r: r["_vol"]),
    ("smooth",   "Smoothest and easiest to make",    lambda r: -r["_des"]),
    ("balanced", "Balanced performance",             lambda r: -(r["_phys"] + r["_des"])),
]
_PHRASE = {"safety": "safety margin", "light": "weight", "compact": "footprint",
           "smooth": "smoothness / manufacturability", "balanced": "overall balance"}


def _ordinal(k: int) -> str:
    return {1: "Best", 2: "2nd best", 3: "3rd best"}.get(k, f"{k}th best")


def _label(chosen: list[dict]) -> None:
    """
    Labels are computed AFTER selection and only state facts about the chosen set:
    `strengths` = criteria where this variant is #1 among the chosen ones; `tag` = its
    first strength, or (if it wins none) its best rank, e.g. "2nd best weight".
    """
    ranks: dict[int, dict[str, int]] = {id(r): {} for r in chosen}
    for key, _label_text, sk in _CRITERIA:
        for rank, r in enumerate(sorted(chosen, key=sk), start=1):
            ranks[id(r)][key] = rank
    for r in chosen:
        rk = ranks[id(r)]
        r["strengths"] = [lbl for key, lbl, _ in _CRITERIA if rk[key] == 1]
        if r["strengths"]:
            r["tag"] = r["strengths"][0]
        else:
            key = min(rk, key=lambda k: (rk[k], [c[0] for c in _CRITERIA].index(k)))
            r["tag"] = f"{_ordinal(rk[key])} {_PHRASE[key]}"
        r["ranks_among_variants"] = rk


def _suggestions(rejected: Counter) -> list[str]:
    tips = []
    total = rejected.get("_total_candidates", 0) or 1
    if rejected["envelope"] / total > 0.4:
        tips.append("Most candidates do not fit the envelope: enlarge it, or lower the gear ratio.")
    if rejected["bending"] or rejected["contact"]:
        tips.append("Many candidates are too weak for the load: raise the input speed (lower torque), "
                    "choose a stronger gear material, or accept lower minimum safety factors.")
    if rejected["ratio"]:
        tips.append("Some candidates miss the requested ratio: allow a larger ratio tolerance.")
    if rejected["speed"]:
        tips.append("Some meshes run faster than the dynamic-factor formula allows for this gear accuracy: "
                    "specify a higher AGMA accuracy (gear_quality_qv, e.g. 10 for ground gears) or lower the "
                    "input speed. Those meshes are not rated, so they are not offered.")
    return tips


# ---------------------------------------------------------------------------- repair loop
_MATERIAL_STRENGTH_ORDER = sorted(GEAR_MATERIALS, key=lambda k: GEAR_MATERIALS[k]["sigma_F_lim"])


def _envelope_for(req: Requirements, k: int = 5):
    """Envelope that fits the k smallest designs meeting strength + ratio (size unconstrained)."""
    big = replace(req, env_w=1e6, env_h=1e6, env_d=1e6)
    feas, _ = sweep(big)
    if not feas:
        return None
    vol = lambda r: r["envelope_needed_mm"]["width"] * r["envelope_needed_mm"]["height"] * r["envelope_needed_mm"]["depth"]
    best = sorted(feas, key=vol)[:k]
    return {d: max(r["envelope_needed_mm"][d] for r in best) for d in ("width", "height", "depth")}


def propose_repairs(req: Requirements, rejected: Counter, limit: int = 4) -> list[dict]:
    """
    Solver-proposed parameter changes when no design is feasible. Each proposal is re-checked
    by running the full sweep again, so `feasible_variants` is a computed count, not a guess.
    Safety factors are never lowered automatically (that would hide a weak design).
    """
    repairs = []

    def trial(change: dict, why: str):
        feas, _ = sweep(replace(req, **change))
        if feas:
            repairs.append({"change": change, "feasible_variants": len(feas), "reason": why})
        return len(feas)

    def env_change(env):
        return {"env_w": float(max(req.env_w, env["width"])), "env_h": float(max(req.env_h, env["height"])),
                "env_d": float(max(req.env_d, env["depth"]))}

    stronger = [k for k in _MATERIAL_STRENGTH_ORDER
                if GEAR_MATERIALS[k]["sigma_F_lim"] > GEAR_MATERIALS[req.gear_material]["sigma_F_lim"]]
    # 1) stronger gear material, same envelope
    for mat in stronger:
        if trial({"gear_material": mat}, f"stronger gear steel ({GEAR_MATERIALS[mat]['label']})"):
            break
    # 2) larger envelope with the current material (sized to give several variants)
    env = _envelope_for(req)
    if env:
        trial(env_change(env), f"enlarge the envelope to {env['width']}×{env['height']}×{env['depth']} mm")
    # 3) strongest material + the (smaller) envelope it needs
    if stronger:
        env2 = _envelope_for(replace(req, gear_material=stronger[-1]))
        if env2 and (not env or env2["width"] * env2["height"] * env2["depth"]
                     < env["width"] * env["height"] * env["depth"]):
            trial({"gear_material": stronger[-1], **env_change(env2)},
                  f"{GEAR_MATERIALS[stronger[-1]]['label']} and an envelope of "
                  f"{env2['width']}×{env2['height']}×{env2['depth']} mm")
    # 4) ratio tolerance, only if the ratio was a real blocker
    if rejected.get("ratio") and req.max_ratio_error < 0.05:
        trial({"max_ratio_error": 0.05}, "allow ±5 % ratio tolerance")
    # 5) higher gear accuracy when meshes were too fast for the K_v formula (a manufacturing requirement:
    #    ground gears cost more, so it is offered, never applied silently)
    if rejected.get("speed"):
        for qv in range(max(req.gear_quality_qv + 1, 9), 12):
            if trial({"gear_quality_qv": qv},
                     f"higher gear accuracy AGMA Q_v = {qv} (ground gears; raises cost)"):
                break
    # 6) thinner housing wall frees space (never below 3 mm)
    if rejected.get("envelope") and req.wall_thickness > 3.0:
        trial({"wall_thickness": 3.0}, "thinner housing wall (3 mm)")
    repairs.sort(key=lambda r: -r["feasible_variants"])
    names = {"env_w": "envelope_width", "env_h": "envelope_height", "env_d": "envelope_depth"}
    for r in repairs:                                   # API field names, as /generate-variants expects
        r["change"] = {names.get(k, k): v for k, v in r["change"].items()}
    return repairs[:limit]


def _repair_text(r: dict) -> str:
    ch = ", ".join(f"{k} = {v:g}" if isinstance(v, (int, float)) else f"{k} = {v}" for k, v in r["change"].items())
    return f"Solver check: {r['reason']} ({ch}) gives {r['feasible_variants']} feasible designs."


def generate_variants(req: Requirements, n: int = 5, envelope_basis: str = "housing",
                      goals: dict | None = None, ambient_c: float = 25.0, compare_basis: bool = True) -> dict:
    """Variants for the requested envelope basis, plus (Arya, 17 Oct) `envelope_choice`: when the answer
    depends on whether the shaft ends count, the result of the OTHER basis is computed too so the engineer
    can choose in the chat — e.g. "housing fits: 5 variants" vs "whole unit at 183 mm: 3 variants"."""
    out = _generate_basis(req, n, envelope_basis, goals, ambient_c)
    if compare_basis and goal_engine is not None:
        try:
            out["envelope_choice"] = _envelope_choice(req, n, envelope_basis, goals, ambient_c, out)
        except Exception as e:          # never block the main result on the comparison
            out["envelope_choice"] = None
            out.setdefault("suggestions", []).append(f"envelope comparison unavailable: {e}")
    return out


def _option(basis, req, res, selected):
    vs = res.get("variants", [])
    env = [req.env_w, req.env_h, req.env_d]
    if basis == "housing":
        label = (f"Housing within {env[0]:g} × {env[1]:g} × {env[2]:g} mm; shaft ends stick out for the "
                 f"couplings: {len(vs)} variant(s)")
    else:
        label = (f"Whole unit (shaft ends, bosses and breather included) within {env[0]:g} × {env[1]:g} × "
                 f"{env[2]:g} mm: {len(vs)} variant(s)")
    return {"basis": basis, "envelope_mm": env, "variant_count": len(vs), "label": label, "selected": selected,
            "request_change": {"envelope_basis": basis, "envelope_width": env[0], "envelope_height": env[1],
                               "envelope_depth": env[2]},
            "overall_box_mm": [v["envelope_fit"]["overall_box_mm"] for v in vs if v.get("envelope_fit")],
            "variants": None if selected else vs}


def _envelope_choice(req, n, basis, goals, ambient_c, out):
    """The other basis, computed with the real manufacturable assembly. If it gives nothing at the
    requested envelope, its re-checked repair envelope is used (and said so)."""
    vs = out.get("variants", [])
    other = "overall" if basis == "housing" else "housing"
    if basis == "housing" and vs and all(v["envelope_fit"]["fits_overall"] for v in vs):
        return None                                   # nothing to choose: the whole unit already fits
    if basis == "overall" and not vs:
        pass                                          # the housing basis may still give variants
    elif basis == "overall":
        return None                                   # whole unit fits: the stricter question is answered
    req2 = req
    alt = _generate_basis(req2, n, other, goals, ambient_c)
    repaired = False
    min_depth = None
    if not alt.get("variants") and other == "overall":
        rep = next((r for r in alt.get("repairs", []) if "envelope_depth" in r["change"]), None)
        if rep:
            ch = rep["change"]
            req2 = replace(req, env_w=ch.get("envelope_width", req.env_w), env_h=ch.get("envelope_height", req.env_h),
                           env_d=ch["envelope_depth"])
            alt = _generate_basis(req2, n, other, goals, ambient_c)
            repaired = True
            min_depth = req2.env_d
            # the smallest depth often leaves a single design; offer the depth that gives a real choice
            want = min(3, n)
            if 0 < len(alt.get("variants", [])) < want:
                cand = alt["diagnostics"].get("overall_depth_candidates_mm") or []
                if len(cand) >= want:
                    req3 = replace(req2, env_d=float(cand[want - 1]))
                    alt3 = _generate_basis(req3, n, other, goals, ambient_c)
                    if len(alt3.get("variants", [])) > len(alt["variants"]):
                        req2, alt = req3, alt3
    if not alt.get("variants") and not vs:
        return None
    opts = [_option(basis, req, out, True), _option(other, req2, alt, False)]
    if repaired:
        opts[1]["label"] += f" (depth enlarged from {req.env_d:g} to {req2.env_d:g} mm: nothing fits at {req.env_d:g})"
        opts[1]["enlarged_from_mm"] = [req.env_w, req.env_h, req.env_d]
        opts[1]["min_depth_mm"] = min_depth
        if min_depth is not None and min_depth < req2.env_d:
            opts[1]["label"] += f"; the smallest whole unit needs {min_depth:g} mm (1 variant)"
    q = ("Does your envelope include the shaft ends? The housing fits, but with the shaft ends the unit is "
         f"{max(b[2] for b in opts[0]['overall_box_mm']):g} mm deep." if basis == "housing" and opts[0]["overall_box_mm"]
         else "Does your envelope include the shaft ends?")
    return {"question": q, "options": opts,
            "note": "Both options are computed by the solver with the full manufacturable assembly; "
                    "the shaft ends are where the motor and the load are coupled."}


def _generate_basis(req: Requirements, n: int, envelope_basis: str, goals: dict | None, ambient_c: float,
                    **kw) -> dict:
    """envelope_basis "overall": the shaft ends (sized for boss + seal + coupling) must also fit."""
    if envelope_basis not in ("housing", "overall"):
        raise ValueError("envelope_basis must be 'housing' or 'overall'")
    if envelope_basis == "overall":
        stick = 2 * (goal_engine.SHAFT_STICKOUT_MM if goal_engine else 22.0)
        if req.env_d - stick <= 0:
            raise ValueError(f"envelope_depth must be larger than {stick:g} mm when shaft ends are included")
        out = _generate(replace(req, env_d=req.env_d - stick), n, goals, ambient_c, overall_d=req.env_d, **kw)
        for r in out.get("repairs", []):          # report depth in the engineer's (overall) terms
            if "envelope_depth" in r["change"] and not r.pop("_overall", False):
                r["change"]["envelope_depth"] = r["change"]["envelope_depth"] + stick
        if not out.get("variants"):
            # gear-level repairs assume the minimum 22 mm shaft ends; re-check the first one with the real
            # manufacturable assembly (bearing bosses, seals, couplings) so the count we report is honest
            for r in out.get("repairs", [])[:1]:
                ch = r["change"]
                if "envelope_depth" not in ch:
                    continue
                req2 = replace(req, env_w=ch.get("envelope_width", req.env_w), env_h=ch.get("envelope_height", req.env_h),
                               env_d=ch["envelope_depth"])
                for _ in range(3):
                    chk = _generate(replace(req2, env_d=req2.env_d - stick), n, goals, ambient_c, overall_d=req2.env_d)
                    if chk.get("variants"):
                        break
                    more = [x for x in chk.get("repairs", []) if x.pop("_overall", False)]
                    if not more:
                        break
                    req2 = replace(req2, env_d=more[0]["change"]["envelope_depth"])
                ch["envelope_depth"] = float(req2.env_d)
                r["feasible_variants"] = len(chk.get("variants", []))
                r["reason"] = (f"enlarge the envelope to {ch.get('envelope_width', req.env_w):g}×"
                               f"{ch.get('envelope_height', req.env_h):g}×{req2.env_d:g} mm overall "
                               "(manufacturable housing + shaft ends, re-checked)")
                r["_overall"] = True
            out["suggestions"] = [f"Solver check: {r['reason']} gives {r['feasible_variants']} buildable variants."
                                  for r in out.get("repairs", []) if r.get("_overall")] + \
                                 [s_ for s_ in out.get("suggestions", []) if not s_.startswith("Solver check")]
        out["suggestions"] = [s.replace("(shaft ends excluded)", "") for s in out.get("suggestions", [])]
        for r in out.get("repairs", []):
            r.pop("_overall", None)
        out["envelope_basis"] = "overall"
        out["envelope_note"] = (f"Depth checked as housing + both shaft ends ≤ {req.env_d:g} mm; each shaft end "
                                f"is sized for its bearing boss, lip seal and coupling (≥ {stick / 2:g} mm).")
        return out
    out = _generate(req, n, goals, ambient_c, **kw)
    for r in out.get("repairs", []):
        r.pop("_overall", None)
    out["envelope_basis"] = "housing"
    return out


def _generate(req: Requirements, n: int, goals: dict | None, ambient_c: float, overall_d: float | None = None,
              only: tuple | None = None, score_pool: list | None = None) -> dict:
    """only = (module, pinion teeth, face width): evaluate just that design (POST /edit-variant);
    score_pool = the full feasible design space, so its scores stay comparable with /generate-variants."""
    if req.gear_material not in GEAR_MATERIALS:
        raise ValueError(f"unknown gear_material '{req.gear_material}', choose one of {list(GEAR_MATERIALS)}")
    if req.housing_material not in HOUSING_MATERIALS:
        raise ValueError(f"unknown housing_material '{req.housing_material}', choose one of {list(HOUSING_MATERIALS)}")
    if req.power_kw <= 0 or req.input_rpm <= 0:
        raise ValueError("power_kw and input_rpm must be positive")
    stages_for_ratio(req.gear_ratio)          # raises for unsupported ratios

    if only:
        r0 = evaluate(req, *only)
        feasible = [r0] if r0["feasible"] else []
        rejected = Counter(r0["violations"])
        rejected["_total_candidates"] = 1
    else:
        feasible, rejected = sweep(req)
    diagnostics = {
        "candidates_evaluated": rejected.pop("_total_candidates"),
        "feasible": len(feasible),
        "rejected_by": dict(rejected),
    }
    if not feasible and only:
        return {"variants": [], "diagnostics": diagnostics, "repairs": [],
                "suggestions": [f"This change fails: {v}" for v in rejected if v != "_total_candidates"]}
    if not feasible:
        repairs = propose_repairs(req, rejected)
        extra = [] if repairs else [
            "No single change inside the current design space (module ≤ 4 mm, 1–2 stages, spur gears) makes this "
            "feasible: the load is too high for this gearbox type — consider more stages, helical gears or a "
            "planetary layout (roadmap)."]
        return {"variants": [], "diagnostics": diagnostics, "repairs": repairs,
                "suggestions": [_repair_text(r) for r in repairs] + extra + _suggestions(rejected)}

    goal_note = None
    if goals and goal_engine is not None and len(feasible) <= 4000:
        # G1: screen EVERY feasible design against the engineer's goals, then pick variants from the
        # designs that meet them all (if any) — goals steer the search, they are not just a label.
        g = goals
        meeting = []
        for r in feasible:
            env = r["envelope_needed_mm"]
            r["housing_params"] = {"envelope_width": env["width"], "envelope_height": env["height"],
                                   "envelope_depth": env["depth"]}
            r["thermal_screen"] = goal_engine.thermal_screen(
                r, req.power_kw, req.input_rpm, req.housing_material, req.wall_thickness, ambient_c,
                float(g.get("oil_temp_max_c", goal_engine.OIL_LIMIT_C)), g.get("cooling_allowed"),
                    (req.env_w, req.env_h, req.env_d))
            r["goal_check"] = goal_engine.check_goals(r, g)
            if all(x["pass"] for x in r["goal_check"].values()):
                meeting.append(r)
        diagnostics["meeting_goals"] = len(meeting)
        if meeting:
            feasible = meeting
        else:
            goal_note = ("No feasible design meets all goals; showing the best designs on strength and size. "
                         "See goal_summary.blocking_goals and each variant's goal_check.")
    if score_pool:
        _score(score_pool + feasible, req)     # duplicates of the edited design do not change min/max
    else:
        _score(feasible, req)
    # manufacturable housing (layout v4): every candidate gets its real shafts + bearings, and the
    # housing is sized around them (bearing bosses, central web for 2-stage). A design is only offered
    # when that housing can actually be made and still fits the envelope.
    chosen, made_rejects, depth_need, spare = [], Counter(), [], []
    pool = _select(feasible, max(3 * n, n + 6)) if shaft_plan is not None else _select(feasible, n)
    for r in pool:
        if len(chosen) >= n:
            break
        if shaft_plan is None:
            chosen.append(r)
            continue
        env = r["envelope_needed_mm"]
        r["housing_params"] = {"envelope_width": env["width"], "envelope_height": env["height"],
                               "envelope_depth": env["depth"], "gear_ratio": r["kinematics"]["ratio_actual"],
                               "wall_thickness": req.wall_thickness,
                               "bore_diameter": r["shaft"]["output_diameter_mm"] + 2.0,
                               # room per side for outside screw lugs on the cover joint (envelope minus box)
                               "flange_allow_mm": [round(max(0.0, (req.env_w - env["width"]) / 2.0), 2),
                                                   round(max(0.0, (req.env_h - env["height"]
                                                                   - (goal_engine.BREATHER_H_MM if overall_d and goal_engine else 0.0)) / 2.0), 2)]}
        r["materials"] = {"gear": req.gear_material, "housing": req.housing_material}
        # output thrust and life target go into the shaft design, so the bearings are chosen for them
        if (goals or {}).get("output_thrust_n"):
            r["housing_params"]["output_thrust_n"] = float(goals["output_thrust_n"])
        if (goals or {}).get("bearing_life_h"):
            r["housing_params"]["bearing_life_h"] = float(goals["bearing_life_h"])
        try:
            plan = shaft_plan({**r, "housing_params": {k: v for k, v in r["housing_params"].items()
                                                        if k != "envelope_depth"}}, req.input_rpm)
        except Exception:
            plan = None
        if plan is None:
            made_rejects["shaft/bearing design"] += 1
            continue
        if not plan["manufacturable"]:
            made_rejects["bearing does not fit"] += 1
            continue
        depth = float(plan["depth_needed_mm"])
        st = plan["hp"].get("stickout_mm") or [22.0, 22.0]
        over = depth + float(st[0]) + float(st[1])
        depth_need.append(over if overall_d else depth)
        too_tall = bool(overall_d) and goal_engine is not None and \
            env["height"] + goal_engine.BREATHER_H_MM > req.env_h + 1e-6
        if too_tall or ((over > overall_d + 1e-6) if overall_d else (depth > req.env_d + 1e-6)):
            made_rejects["envelope (manufacturable housing depth)"] += 1
            continue
        hp = dict(plan["hp"], envelope_depth=depth)
        r["housing_params"] = {**r["housing_params"], **hp}
        r["envelope_needed_mm"] = {**env, "depth": depth}
        t_ = req.wall_thickness
        W_, H_ = env["width"], env["height"]
        tc_ = float(hp.get("cover_mm", t_))
        vol = W_ * H_ * depth - (W_ - 2 * t_) * (H_ - 2 * t_) * (depth - 2 * tc_)
        if hp.get("web_mm"):
            vol += web_volume_mm3(W_ - 2 * t_, H_ - 2 * t_, hp["web_mm"], t_, hp.get("web_hub_diameter", 0.0),
                                  [hp.get("web_hole_diameter", 0.0)])
        rho = HOUSING_MATERIALS[req.housing_material]["density"]
        r["mass_kg"] = {**r["mass_kg"], "housing": round(vol * 1e-9 * rho, 3)}
        r["mass_kg"]["total"] = round(r["mass_kg"]["gears"] + r["mass_kg"]["housing"], 3)
        if goals and goal_engine is not None and diagnostics.get("meeting_goals"):
            # goals were screened on the gear-level box; re-check them on the manufacturable housing
            g = goals
            r["thermal_screen"] = goal_engine.thermal_screen(
                r, req.power_kw, req.input_rpm, req.housing_material, req.wall_thickness, ambient_c,
                float(g.get("oil_temp_max_c", goal_engine.OIL_LIMIT_C)), g.get("cooling_allowed"),
                (req.env_w, req.env_h, req.env_d))
            if not all(x["pass"] for x in goal_engine.check_goals(r, g).values()):
                made_rejects["goals (re-checked on the manufacturable housing)"] += 1
                spare.append(r)
                continue
        r["_plan"] = plan
        chosen.append(r)
    if chosen and spare and len(chosen) < n:
        # fewer designs than asked keep every goal on the real housing: fill up with the closest ones,
        # each with its honest goal_check (goal_summary.variants_meeting_all names the ones that pass)
        k_meet = len(chosen)
        chosen += spare[:n - len(chosen)]
        goal_note = (f"Only {k_meet} design(s) keep all goals with the "
                     "manufacturable housing; the others are the closest designs (see goal_check).")
    if not chosen and spare:
        # no design keeps every goal once the real housing is in: show the best designs on strength and
        # size (a full, unsteered selection), each with its honest goal_check
        out = _generate(req, n, None, ambient_c, overall_d=overall_d)
        g = goals
        for v in out.get("variants", []):
            v["thermal_screen"] = goal_engine.thermal_screen(
                v, req.power_kw, req.input_rpm, req.housing_material, req.wall_thickness, ambient_c,
                float(g.get("oil_temp_max_c", goal_engine.OIL_LIMIT_C)), g.get("cooling_allowed"),
                (req.env_w, req.env_h, req.env_d))
            v["goal_check"] = goal_engine.check_goals(v, g)
        out["diagnostics"]["meeting_goals"] = diagnostics.get("meeting_goals")
        out["diagnostics"]["meeting_goals_after_housing"] = 0
        out["suggestions"] = [("Designs met all goals on the gear-level estimate, but none still does with the "
                               "manufacturable housing (bearing bosses, thicker sealed covers, central web). "
                               "Showing the best designs on strength and size; see goal_summary.blocking_goals.")] \
            + out.get("suggestions", [])
        out["goal_summary"] = goal_engine.summarize(out.get("variants", []), goals)
        return out
    diagnostics["rejected_manufacturable_housing"] = dict(made_rejects)
    if overall_d and depth_need:
        diagnostics["overall_depth_candidates_mm"] = sorted(math.ceil(d) for d in depth_need)
    if not chosen:
        msg = ("Designs meet strength and ratio, but none can be built in this envelope once the real "
               "bearings, bearing bosses and (2-stage) the central bearing web are included.")
        reps = []
        if depth_need:
            dmin = math.ceil(min(depth_need))
            reps.append({"change": {"envelope_depth": float(dmin)}, "feasible_variants": None,
                         "reason": f"the smallest manufacturable housing needs a depth of {dmin} mm"
                                   + (" including both shaft ends" if overall_d else "")})
            if overall_d:
                reps[-1]["_overall"] = True
        return {"variants": [], "diagnostics": diagnostics, "repairs": reps,
                "suggestions": [msg] + [f"Solver check: {r_['reason']}." for r_ in reps]}
    _label(chosen)
    chosen.sort(key=lambda r: (-r["_phys"], -r["_des"]))        # A = strongest physics ... last = strongest design

    variants = []
    for i, r in enumerate(chosen):
        env = r["envelope_needed_mm"]
        r["name"] = f"Variant {chr(ord('A') + i)}"
        if "housing_params" not in r or shaft_plan is None:
            r["housing_params"] = {                   # feed straight into POST /generate-housing
                "envelope_width": env["width"], "envelope_height": env["height"], "envelope_depth": env["depth"],
                "gear_ratio": r["kinematics"]["ratio_actual"], "wall_thickness": req.wall_thickness,
                "bore_diameter": r["shaft"]["output_diameter_mm"] + 2.0,
            }
        for k in ("_margin", "_vol", "_phys", "_des"):
            r.pop(k)
        # ACE shaft + bearing check on the same geometry as /generate-assembly (additive fields)
        r["warnings"] = []
        if check_variant_shafts is not None:
            try:
                r["shafts"], r["warnings"] = check_variant_shafts(r, req.input_rpm, r.get("_plan"))
                vg_ = (r["shafts"] or [{}])[0].get("oil_iso_vg")
                if vg_:
                    r["lubricant"] = {"iso_vg": vg_, "name": f"ISO VG {vg_}", "basis": "smallest ISO VG giving every bearing ≥ 5000 h modified "
                                                         "life (ISO 281:2007 a_ISO) at 90 °C oil, normal cleanliness"}
            except Exception as e:      # never block variant generation on the extra check
                r["shafts"] = []
                r["warnings"] = [f"shaft/bearing check unavailable: {e}"]
        r.pop("_plan", None)
        if goal_engine is not None:
            try:
                g = goals or {}
                r["assembly_bbox_mm"] = goal_engine.assembly_bbox(r)
                r["envelope_fit"] = goal_engine.envelope_fit(r, (req.env_w, req.env_h, overall_d or req.env_d),
                                                             "overall" if overall_d else "housing")
                r["notes"] = goal_engine.assembly_notes(r)
                r["thermal_screen"] = goal_engine.thermal_screen(
                    r, req.power_kw, req.input_rpm, req.housing_material, req.wall_thickness, ambient_c,
                    float(g.get("oil_temp_max_c", goal_engine.OIL_LIMIT_C)), g.get("cooling_allowed"),
                    (req.env_w, req.env_h, req.env_d))
                if goals:
                    r["goal_check"] = goal_engine.check_goals(r, goals)
            except Exception as e:      # never block variant generation on the extra check
                r["warnings"].append(f"thermal screen unavailable: {e}")
        variants.append(r)

    try:
        from .evidence import EVIDENCE
        for r in variants:
            r["evidence"] = EVIDENCE["variants"]
            # every factor behind S_F and S_H, with formula, source and basis (research 7 Nov: "I need
            # individual factors out as a check")
            from physics.gear_report import factor_report, to_markdown
            r["factor_report"] = factor_report(req, r["design"])
            r["factor_report"]["export_markdown"] = to_markdown(r["factor_report"])
    except Exception:
        pass
    # Assembly judges R2/R3 (23 Dec 2026): a failed assembly check marks the variant, it is not hidden
    try:
        from .assembly_checks import auto_fix
        for r in variants:
            g_ = goals or {}
            fx = auto_fix(r, thrust_n=g_.get("output_thrust_n"), target_h=float(g_.get("bearing_life_h") or 5000.0))
            r["assembly_checks"] = fx["checks"]
            r["auto_fixes"] = fx["fixes"]
            if fx["seals"]:
                r.setdefault("housing_params", {})["seals"] = fx["seals"]
            for f_ in fx["fixes"]:
                r["warnings"].append(f"replaced automatically: {f_['what']} on {f_['shaft']} {f_['from']} -> {f_['to']} "
                                     f"({f_['why']}; {f_['to']} up to {f_['limit_after']:g} m/s)")
            if r["assembly_checks"]["verdict"] == "fail":
                r["warnings"].append("assembly check failed: " + "; ".join(
                    c["message"] for c in r["assembly_checks"]["checks"] if c["status"] == "fail"))
    except Exception as e:
        for r in variants:
            r.setdefault("warnings", []).append(f"assembly checks unavailable: {e}")
    out = {"variants": variants, "diagnostics": diagnostics, "suggestions": [goal_note] if goal_note else [],
           "repairs": []}
    if goals and goal_engine is not None:
        out["goal_summary"] = goal_engine.summarize(variants, goals)
    return out