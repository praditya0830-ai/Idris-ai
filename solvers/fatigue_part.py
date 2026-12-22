"""IDRIS Endure (#2, 22 Dec 2026): stress-life fatigue of any part from its FEA hot-spot stress.

The stress comes from a decided FEA result (CalculiX). A voxel/screening stress is refused as a decision input: the
answer is computed and marked not_checked, because a fatigue verdict on a screening stress would be a false pass.

    endurance limit      S_e = k_a k_b k_c k_d k_e S_e',  S_e' = 0.5 S_ut (S_ut <= 1400 MPa) else 700 MPa
                         (Shigley's Mechanical Engineering Design, 10th ed., eq. 6-8, 6-18; k_a Table 6-2,
                         k_b eq. 6-20 with the equivalent diameter of eq. 6-24/6-25, k_c 0.85 axial / 0.59 torsion
                         eq. 6-26, k_e eq. 6-28)
    mean-stress          Goodman 1/n = s_a/S_e + s_m/S_ut (or Soderberg, Gerber, ASME-elliptic, eq. 6-41..6-47);
                         first-cycle yield (Langer) n_y = S_y / (s_a + s_m)
    life                 S-N line from 10^3 to 10^6 cycles: S_f = a N^b, a = (f S_ut)^2 / S_e,
                         b = -1/3 log10(f S_ut / S_e) (eq. 6-13..6-15), f from the fit of Fig. 6-18
                         (f = 1.06 - 2.8e-3 S + 6.9e-6 S^2, S = S_ut in kpsi, 70..200 kpsi; 0.9 below 70 kpsi)
                         with the fully reversed equivalent s_rev = s_a / (1 - s_m / S_ut) (eq. 6-59)
    damage               Palmgren-Miner D = sum n_i / N_i (eq. 6-58); failure predicted at D >= 1

Validity: high-cycle steel (10^3..10^6 and the endurance limit beyond), uniaxial stress at the hot spot (the FEA
max principal or a signed von Mises), constant amplitude per block. Not covered: multiaxial non-proportional
loading, crack growth, aluminium (no endurance limit: refused here), corrosion, temperature above 300 C.
"""
import math

from ace_core import SolverSpec, Benchmark, Check, register
from physics import shaft as S

LOADING_KC = {"bending": 1.0, "axial": 0.85, "torsion": 0.59}
CRITERIA = ("goodman", "soderberg", "gerber", "asme")
SOURCES = ("calculix", "hand", "voxel")
_OBJ = {"type": "object"}


def f_fraction(sut_mpa: float) -> float:
    """Fatigue strength fraction f at 10^3 cycles (Shigley Fig. 6-18 fit), S_ut in MPa."""
    s = sut_mpa / 6.894757
    if s < 70:
        return 0.9
    s = min(s, 200.0)
    return 1.06 - 2.8e-3 * s + 6.9e-6 * s * s


def life_cycles(s_rev: float, sut: float, se: float) -> float:
    """Cycles to failure on the S-N line; inf at or below S_e; None above f*S_ut (low-cycle, outside the line)."""
    if s_rev <= se:
        return math.inf
    f = f_fraction(sut)
    if s_rev > f * sut:
        return None
    a = (f * sut) ** 2 / se
    b = -math.log10(f * sut / se) / 3.0
    return (s_rev / a) ** (1.0 / b)


def s_rev_from(sa: float, sm: float, sut: float):
    """Fully reversed equivalent of (s_a, s_m) by Goodman; compressive mean is not credited (s_m < 0 -> s_a)."""
    if sm <= 0:
        return sa
    if sm >= sut:
        return math.inf
    return sa / (1.0 - sm / sut)


def _material(p):
    key = p.get("material")
    if key:
        if key not in S.SHAFT_MATERIALS:
            raise ValueError(f"unknown material '{key}'; known: {', '.join(S.SHAFT_MATERIALS)} (or give Sut_MPa, Sy_MPa)")
        m = S.SHAFT_MATERIALS[key]
        return float(m["Sut"]), float(m["Sy"]), m["name"]
    if p.get("Sut_MPa") is None or p.get("Sy_MPa") is None:
        raise ValueError("give a material or both Sut_MPa and Sy_MPa")
    sut, sy = float(p["Sut_MPa"]), float(p["Sy_MPa"])
    if not (0 < sy <= sut):
        raise ValueError("Sy_MPa must be positive and not above Sut_MPa")
    return sut, sy, "custom steel"


MEASURES = {"signed_von_mises": "hot_spot_signed_von_mises_MPa", "max_principal": "max_principal_MPa"}


def from_cases(d):
    """sigma_max / sigma_min and the stress source from two Loadbook case rows (S7, Endure <- CalculiX).

    `from_cases`: {"max": <case row>, "min": <case row>, "measure": "signed_von_mises" | "max_principal"}.
    A row from the voxel engine or one still screening makes the source "voxel": computed, never judged.
    -> (sigma_max, sigma_min, source) or None when the request has no from_cases.
    """
    fc = d.get("from_cases")
    if not fc:
        return None
    if not isinstance(fc, dict) or not isinstance(fc.get("max"), dict) or not isinstance(fc.get("min"), dict):
        raise ValueError("from_cases needs the two Loadbook rows: {max: row, min: row}")
    key = MEASURES.get(str(fc.get("measure") or "signed_von_mises"))
    if key is None:
        raise ValueError("from_cases.measure must be signed_von_mises or max_principal")
    vals = []
    for which in ("max", "min"):
        v = fc[which].get(key)
        if v is None:
            raise ValueError(f"the {which} case row has no {key}: run it with the CalculiX engine")
        vals.append(float(v))
    decided = all(str(fc[w].get("engine") or "") == "calculix" and not fc[w].get("screening") for w in ("max", "min"))
    return max(vals), min(vals), ("calculix" if decided else "voxel")


def _amp_mean(d):
    if d.get("sigma_max_MPa") is not None and d.get("sigma_min_MPa") is not None:
        smax, smin = float(d["sigma_max_MPa"]), float(d["sigma_min_MPa"])
        if smin > smax:
            raise ValueError("sigma_min_MPa is above sigma_max_MPa")
        return (smax - smin) / 2.0, (smax + smin) / 2.0
    if d.get("sigma_a_MPa") is not None:
        return abs(float(d["sigma_a_MPa"])), float(d.get("sigma_m_MPa", 0.0))
    raise ValueError("give sigma_max_MPa and sigma_min_MPa, or sigma_a_MPa (and sigma_m_MPa)")


def _run(p):
    try:
        sut, sy, mname = _material(p)
        fc = from_cases(p)
        if fc is not None:
            p = dict(p, sigma_max_MPa=fc[0], sigma_min_MPa=fc[1], stress_source=fc[2])
        sa, sm = _amp_mean(p)
    except (ValueError, TypeError) as e:
        return {"ok": False, "errors": [str(e)]}
    finish = str(p.get("finish") or "machined")
    loading = str(p.get("loading") or "bending")
    d = float(p["size_mm"])
    rel = float(p.get("reliability", 0.5))
    kd = float(p.get("kd", 1.0))
    crit = str(p.get("criterion") or "goodman")
    source = str(p.get("stress_source") or "calculix")
    nd = float(p.get("design_factor") or 1.5)
    se_d = S.endurance_limit(sut, d, finish, rel, kd=kd, kf_misc=LOADING_KC[loading])
    se = se_d["Se"]
    if loading == "axial":
        se = se / se_d["kb"]                  # Shigley: k_b = 1 for axial loading
        se_d["kb"] = 1.0
    se_d["kc"] = LOADING_KC[loading]
    n_f = S.fatigue_safety(sa, max(sm, 0.0), se, sut, sy, crit)
    n_y = sy / (sa + abs(sm)) if (sa + abs(sm)) > 0 else math.inf
    s_rev = s_rev_from(sa, sm, sut)
    N = life_cycles(s_rev, sut, se)
    screening = source == "voxel"
    st = "not_checked" if screening else ""
    note = "the stress is a voxel screening value, so nothing here is a decision" if screening else ""
    warnings = [f"Endurance limit S_e = {se:.1f} MPa from S_ut {sut:g} MPa ({mname}), finish {finish} "
                f"(k_a {se_d['ka']:.3f}), size {d:g} mm (k_b {se_d['kb']:.3f}), {loading} (k_c {se_d['kc']:g}), "
                f"reliability {rel:g} (k_e {se_d['ke']:.3f}).",
                "The FEA hot-spot stress already includes the notch (K_t); no notch-sensitivity reduction is taken, "
                "which is conservative."]
    if sm < 0:
        warnings.append("Compressive mean stress is not credited (the alternating stress alone is judged).")
    if screening:
        warnings.insert(0, "The stress comes from the voxel screening engine: fatigue is computed but NOT judged. "
                           "Run the CalculiX FEA and use its stress.")
    checks = [Check(f"fatigue safety factor ({crit})", n_f if math.isfinite(n_f) else 1e9, nd, "-", "min",
                    note=note, status=st),
              Check("first-cycle yield safety factor (Langer)", n_y if math.isfinite(n_y) else 1e9, 1.0, "-", "min",
                    note=note, status=st)]
    out = {"Se_MPa": se, "Se_prime_MPa": se_d["Se_prime"], "marin": se_d, "sigma_a_MPa": sa, "sigma_m_MPa": sm,
           "sigma_rev_MPa": s_rev, "fatigue_safety_factor": n_f, "yield_safety_factor": n_y,
           "life_cycles": ("infinite" if N == math.inf else N), "criterion": crit, "stress_source": source,
           "f_fraction": f_fraction(sut)}
    if N is None:
        warnings.append("The equivalent stress is above f*S_ut: low-cycle fatigue, outside the S-N line; life is "
                        "not computed.")
        out["life_cycles"] = None
    target = p.get("required_life_cycles")
    if target is not None and N is not None:
        checks.append(Check("life (cycles)", 1e12 if N == math.inf else N, float(target), "cycles", "min",
                            note=note, status=st))
    blocks = p.get("spectrum") or []
    if blocks:
        D, rows, unrated = 0.0, [], []
        for i, b in enumerate(blocks):
            try:
                ba, bm = _amp_mean(b)
                n = float(b["cycles"])
            except (ValueError, TypeError, KeyError) as e:
                return {"ok": False, "errors": [f"spectrum block {i + 1}: {e}"]}
            sr = s_rev_from(ba, bm, sut)
            Ni = life_cycles(sr, sut, se)
            di = 0.0 if Ni == math.inf else (None if Ni is None else n / Ni)
            if di is None:
                unrated.append(i + 1)
            else:
                D += di
            rows.append({"block": i + 1, "sigma_a_MPa": ba, "sigma_m_MPa": bm, "sigma_rev_MPa": sr, "cycles": n,
                         "life_cycles": ("infinite" if Ni == math.inf else Ni), "damage": di})
        out["spectrum"] = rows
        out["miner_damage"] = D
        dlim = float(p.get("miner_limit", 1.0))
        if unrated:
            warnings.append("Blocks above f*S_ut (low-cycle) cannot be rated on the S-N line: "
                            + ", ".join(map(str, unrated)) + "; the damage sum is NOT judged.")
        checks.append(Check("Miner damage sum", D, dlim, "-", "max",
                            note=note or ("low-cycle blocks not rated" if unrated else ""),
                            status="not_checked" if (screening or unrated) else ""))
    return {"outputs": out, "checks": checks, "warnings": warnings}


HAND = {"material": "1045_CD", "finish": "machined", "size_mm": 25.0, "loading": "bending", "reliability": 0.5,
        "sigma_a_MPa": 100.0, "sigma_m_MPa": 150.0, "stress_source": "hand"}
_ka = 4.51 * 630 ** -0.265
_kb = 1.24 * 25 ** -0.107
_SE = _ka * _kb * 315.0

register(SolverSpec(
    name="fatigue_part", version="0.1.0", domain="structural", fidelity="L1",
    summary="IDRIS Endure: stress-life fatigue of any steel part from its FEA hot-spot stress - endurance limit with "
            "Marin factors, Goodman/Soderberg/Gerber/ASME safety factor, life on the S-N line, Miner damage for a "
            "load spectrum. A voxel screening stress is computed but never judged.",
    method="Shigley 10th ed. ch. 6: eq. 6-8, 6-13..6-15, 6-18..6-28, 6-41..6-47, 6-58, 6-59; f from the Fig. 6-18 fit",
    schema={
        "material": {"type": "string", "enum": list(S.SHAFT_MATERIALS)},
        "Sut_MPa": {"type": "number", "exclusive_min": 0, "max": 3000},
        "Sy_MPa": {"type": "number", "exclusive_min": 0, "max": 3000},
        "sigma_max_MPa": {"type": "number"}, "sigma_min_MPa": {"type": "number"},
        "sigma_a_MPa": {"type": "number"}, "sigma_m_MPa": {"type": "number"},
        "stress_source": {"type": "string", "enum": list(SOURCES), "default": "calculix"},
        "from_cases": {"type": "object"},
        "finish": {"type": "string", "enum": list(S.SURFACE), "default": "machined"},
        "size_mm": {"type": "number", "exclusive_min": 0, "max": 1000, "required": True},
        "loading": {"type": "string", "enum": list(LOADING_KC), "default": "bending"},
        "reliability": {"type": "number", "min": 0.5, "max": 0.99999, "default": 0.5},
        "kd": {"type": "number", "exclusive_min": 0, "max": 1.1, "default": 1.0},
        "criterion": {"type": "string", "enum": list(CRITERIA), "default": "goodman"},
        "design_factor": {"type": "number", "min": 1.0, "max": 10.0, "default": 1.5},
        "required_life_cycles": {"type": "number", "exclusive_min": 0},
        "spectrum": {"type": "array", "max_items": 100, "items_rule": _OBJ},
        "miner_limit": {"type": "number", "exclusive_min": 0, "max": 1.0, "default": 1.0},
    },
    run=_run,
    benchmarks=[
        Benchmark("hand-goodman-1045",
                  "Hand calculation of Shigley's published formulas (not a textbook example): 1045 CD S_ut 630 MPa, "
                  "machined, d 25 mm, R 0.5, s_a 100 / s_m 150 MPa: S_e = 4.51*630^-0.265 * 1.24*25^-0.107 * 315, "
                  "n = 1/(s_a/S_e + s_m/S_ut)",
                  HAND, {"outputs.Se_MPa": _SE, "outputs.fatigue_safety_factor": 1 / (100 / _SE + 150 / 630)}, 1e-3),
    ],
    limitations=["steels only (endurance limit); aluminium and other metals without one are not covered",
                 "uniaxial hot-spot stress, constant amplitude per block; no multiaxial non-proportional loading",
                 "no crack growth, corrosion or high-temperature fatigue",
                 "the stress must come from a decided CalculiX result: a voxel stress is never judged"],
    example=HAND,
))
