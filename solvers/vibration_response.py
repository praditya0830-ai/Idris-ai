"""IDRIS Resonance (#14, 22 Dec 2026): what the part's natural frequencies do under the vibration that drives them.

Input: the modes (natural frequency, optional effective mass fraction) from modal_part_3d or from the engineer, a
damping ratio, and the excitation: harmonic base acceleration at given frequencies (motor orders, gear mesh) and/or a
random base-acceleration PSD table.

    absolute transmissibility (base excitation)   T(r) = sqrt((1 + (2 zeta r)^2) / ((1 - r^2)^2 + (2 zeta r)^2)),
                                                  r = f / f_n   (Rao, Mechanical Vibrations, 5th ed., eq. 3.68)
    Miles' equation (random, light damping)       G_rms = sqrt(pi/2 * f_n * Q * PSD(f_n)),  Q = 1 / (2 zeta)
                                                  (Miles 1954; Steinberg, Vibration Analysis for Electronic
                                                  Equipment, 3rd ed., sec. 8)
    PSD between table points: straight line on log-log axes (the usual way a test spec is written).
    Separation margin: |f_exc - f_n| / f_n for the nearest mode; the limit is the engineer's (default 15 %, a design
    guideline, not a standard).

Not covered: the stress in the part at resonance (that needs the mode stresses from FEA), non-linear damping, rotor
gyroscopic effects (Campbell diagram is priority 4).
"""
import math

from ace_core import SolverSpec, Benchmark, Check, register

_OBJ = {"type": "object"}


def transmissibility(r: float, zeta: float) -> float:
    num = 1.0 + (2.0 * zeta * r) ** 2
    den = (1.0 - r * r) ** 2 + (2.0 * zeta * r) ** 2
    return math.sqrt(num / den)


def psd_at(table, f):
    """Log-log interpolation in [(f, g2/Hz), ...] sorted by f. None outside the table."""
    if f < table[0][0] or f > table[-1][0]:
        return None
    for (f1, p1), (f2, p2) in zip(table, table[1:]):
        if f1 <= f <= f2:
            if f == f1:
                return p1
            slope = math.log(p2 / p1) / math.log(f2 / f1)
            return p1 * (f / f1) ** slope
    return table[-1][1]


def miles_grms(fn: float, zeta: float, psd: float) -> float:
    return math.sqrt(math.pi / 2.0 * fn * (1.0 / (2.0 * zeta)) * psd)


def _modes(p):
    raw = p.get("modes") or []
    if not raw and p.get("frequencies_hz"):
        raw = [{"f_hz": f} for f in p["frequencies_hz"]]
    if not raw:
        raise ValueError("give the modes (from modal_part_3d) or frequencies_hz")
    out = []
    for i, m in enumerate(raw):
        if not isinstance(m, dict):
            raise ValueError(f"mode {i + 1}: must be an object with f_hz")
        f = m.get("f_hz", m.get("frequency_hz"))
        try:
            f = float(f)
        except (TypeError, ValueError):
            raise ValueError(f"mode {i + 1}: f_hz must be a number")
        if not (math.isfinite(f) and f > 0):
            raise ValueError(f"mode {i + 1}: f_hz must be positive")
        mf = m.get("effective_mass_fraction")
        if mf is None and isinstance(m.get("effective_mass_fraction_xyz"), list):
            mf = m["effective_mass_fraction_xyz"]
        out.append({"mode": i + 1, "f_hz": f, "mass_fraction": mf})
    return out


def _psd_table(p):
    raw = p.get("psd") or []
    if not raw:
        return None
    t = []
    for i, row in enumerate(raw):
        try:
            f, g = float(row["f_hz"]), float(row["g2_per_hz"])
        except (TypeError, ValueError, KeyError):
            raise ValueError(f"psd point {i + 1}: needs f_hz and g2_per_hz")
        if f <= 0 or g <= 0:
            raise ValueError(f"psd point {i + 1}: f_hz and g2_per_hz must be positive")
        t.append((f, g))
    t.sort()
    if len(t) < 2:
        raise ValueError("a PSD table needs at least two points")
    if len({f for f, _ in t}) != len(t):
        raise ValueError("the PSD table has two points at the same frequency")
    return t


def _run(p):
    try:
        modes = _modes(p)
        psd = _psd_table(p)
    except ValueError as e:
        return {"ok": False, "errors": [str(e)]}
    zeta = float(p.get("damping_ratio", 0.05))
    margin_min = float(p.get("separation_margin_pct", 15.0))
    axis = {"x": 0, "y": 1, "z": 2}.get(str(p.get("direction") or "").lower())
    exc = [float(x) for x in (p.get("excitation_hz") or [])]
    a_in = p.get("base_accel_g")
    warnings = [f"Damping ratio {zeta:g} (Q = {1 / (2 * zeta):.1f}) is an assumption unless measured; the response "
                "at resonance scales with 1/damping.",
                "Response accelerations only: the stress in the part at resonance needs the mode stresses from FEA "
                "and is not computed here."]
    checks, harmonic, random_rows = [], [], []
    for f in exc:
        near = min(modes, key=lambda m: abs(f - m["f_hz"]) / m["f_hz"])
        margin = abs(f - near["f_hz"]) / near["f_hz"] * 100.0
        row = {"excitation_hz": f, "nearest_mode": near["mode"], "nearest_f_hz": near["f_hz"],
               "separation_margin_pct": margin,
               "transmissibility": {str(m["mode"]): transmissibility(f / m["f_hz"], zeta) for m in modes}}
        if a_in is not None:
            row["response_accel_g_nearest_mode"] = float(a_in) * row["transmissibility"][str(near["mode"])]
        harmonic.append(row)
        checks.append(Check(f"separation margin at {f:g} Hz (mode {near['mode']} at {near['f_hz']:g} Hz)",
                            margin, margin_min, "%", "min",
                            note="design guideline set by the engineer, not a standard"))
    if psd:
        total2, outside = 0.0, []
        for m in modes:
            g = psd_at(psd, m["f_hz"])
            if g is None:
                outside.append(m["mode"])
                random_rows.append({"mode": m["mode"], "f_hz": m["f_hz"], "psd_g2_per_hz": None,
                                    "grms_miles": None, "status": "not_checked",
                                    "reason": "natural frequency outside the PSD table"})
                continue
            grms = miles_grms(m["f_hz"], zeta, g)
            w = None
            if axis is not None and isinstance(m["mass_fraction"], list):
                w = float(m["mass_fraction"][axis])
            elif isinstance(m["mass_fraction"], (int, float)):
                w = float(m["mass_fraction"])
            random_rows.append({"mode": m["mode"], "f_hz": m["f_hz"], "psd_g2_per_hz": g, "grms_miles": grms,
                                "effective_mass_fraction": w, "status": "computed"})
            if w is not None:
                total2 += w * grms ** 2
        if outside:
            warnings.append("Modes outside the PSD table are not checked: " + ", ".join(map(str, outside)) + ".")
        weighted = [r for r in random_rows if r.get("effective_mass_fraction") is not None]
        if weighted:
            warnings.append("Combined G_rms weights each mode's Miles value by its effective mass fraction (SRSS); "
                            "a screening estimate, not a random-response FEA.")
    out = {"damping_ratio": zeta, "harmonic": harmonic, "random": random_rows,
           "combined_grms_mass_weighted": (math.sqrt(total2) if psd and any(
               r.get("effective_mass_fraction") is not None for r in random_rows) else None),
           "separation_margin_limit_pct": margin_min}
    if not exc and not psd:
        warnings.append("no excitation was given, so nothing is judged")
    return {"outputs": out, "checks": checks, "warnings": warnings}


FLAT = {"modes": [{"f_hz": 100.0}], "damping_ratio": 0.05,
        "psd": [{"f_hz": 20, "g2_per_hz": 0.04}, {"f_hz": 2000, "g2_per_hz": 0.04}],
        "excitation_hz": [100.0], "base_accel_g": 1.0}

register(SolverSpec(
    name="vibration_response", version="0.1.0", domain="structural", fidelity="L1",
    summary="IDRIS Resonance: response of a part's modes to vibration - harmonic base transmissibility at the "
            "excitation frequencies, separation margin, and random-vibration G_rms by Miles' equation from a PSD.",
    method="Single-degree-of-freedom response per mode: absolute transmissibility (Rao eq. 3.68), Miles' equation "
           "(Steinberg sec. 8), PSD log-log interpolation",
    schema={
        "modes": {"type": "array", "max_items": 50, "items_rule": _OBJ},
        "frequencies_hz": {"type": "array", "items_type": "number", "max_items": 50},
        "damping_ratio": {"type": "number", "exclusive_min": 0.0, "max": 0.3, "default": 0.05},
        "excitation_hz": {"type": "array", "items_type": "number", "max_items": 50},
        "base_accel_g": {"type": "number", "exclusive_min": 0},
        "psd": {"type": "array", "max_items": 100, "items_rule": _OBJ},
        "direction": {"type": "string", "enum": ["x", "y", "z"]},
        "separation_margin_pct": {"type": "number", "min": 0, "max": 100, "default": 15.0},
    },
    run=_run,
    benchmarks=[
        Benchmark("rao-transmissibility-at-resonance",
                  "Rao eq. 3.68 at r = 1, zeta = 0.05: T = sqrt(1 + 0.01) / 0.1 = 10.050",
                  FLAT, {"outputs.harmonic.0.transmissibility.1": math.sqrt(1.01) / 0.1}, 1e-4),
        Benchmark("miles-flat-psd",
                  "Miles' equation, f_n = 100 Hz, Q = 10, PSD 0.04 g2/Hz: G_rms = sqrt(pi/2 * 100 * 10 * 0.04) "
                  "= 7.927 g (hand calculation of the published formula)",
                  FLAT, {"outputs.random.0.grms_miles": math.sqrt(math.pi / 2 * 100 * 10 * 0.04)}, 1e-4),
    ],
    limitations=["single-degree-of-freedom response per mode; modes combined only as a mass-weighted SRSS estimate",
                 "accelerations only - no stress at resonance (needs mode stresses from FEA)",
                 "Miles' equation assumes light damping and a PSD that is flat near the mode",
                 "no rotor dynamics (gyroscopic effects, Campbell diagram: priority 4)"],
    example=FLAT,
))
