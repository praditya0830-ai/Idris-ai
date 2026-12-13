"""P1: a fillet weld checked against its own table, and what a heat-affected zone needs before it can be judged.

The joining stage (v0.42) already wrote a weld leg into every joint, taken from AWS D1.1/D1.1M:2025 Clause 7.13,
Table 7.7 through `physics.dfm_rules.weld_fillet_min_mm`. What it never did was CHECK the leg: a drawing leg of
2 mm on 8 mm plate was written down and nothing compared it with the table. Here the leg on the drawing is
compared with the table, per joint, and a leg below the table is a failure -- not a warning, because the table is a
verified clause.

The check is dispatched by joint kind (`weld_size_check`): Table 7.7 sizes FILLET welds only, so a butt weld is
`not_checked` with that reason and a pointer to its joint preparation (CJP/PJP), never a fillet leg.

Two base thicknesses meet at a fillet, and Table 7.7 governs by the thicker part while the leg need not exceed the
thinner part. Both halves are applied: `limit = min(table(thicker), thinner)`. The thickness itself comes from the
declared volume of each part (its smallest bounding-box side), so the check says `estimate` next to the number --
the same fidelity the overlap check carries.

The HAZ is NOT judged here, and this module does not pretend otherwise. A heat-affected zone has a width, a peak
temperature and a softened strength; each of them needs the process, the filler metal, the heat input (volts, amps,
travel speed) and the base metal's temper. What the module can do with the data it is given:

  * `arc_energy_kj_mm` computes the arc energy from volts, amps and travel speed. It is the definition
    Q = 60 * U * I / (1000 * v), with no efficiency factor invented: a "heat input" with a made-up arc efficiency
    is a number nobody can check.
  * with a WPS limit from the engineer, the arc energy is compared with it (pass / fail), and the WPS is the source.
  * otherwise the HAZ is `not_checked` and says exactly which inputs are missing. It never becomes a pass, and no
    strength derating factor is invented for a material whose HAZ strength was not looked up.

13 Dec 2026, P1 of the 13 Dec order.
"""
from __future__ import annotations

from physics import dfm_rules, haz

WELD_TABLE = "AWS D1.1/D1.1M:2025 Clause 7.13, Table 7.7 (Minimum Fillet Weld Sizes)"
ARC_ENERGY_SOURCE = ("Arc energy, definition: Q = 60 * U * I / (1000 * v) with U in volts, I in amps and v in "
                     "mm/min, so Q is in kJ/mm. No arc-efficiency factor is applied here; an efficiency factor "
                     "belongs to a heat-input figure from a WPS, not to this definition.")
HAZ_MISSING = ("process", "filler metal", "heat input (volts, amps, travel speed)", "base-metal temper")
BUTT_SOURCE = ("AWS D1.1/D1.1M:2025 Table 7.7 (Minimum Fillet Weld Sizes) sizes FILLET welds only: it is not a "
               "butt-weld size table")
BUTT_NOTE = ("Table 7.7 sizes fillet welds only. A butt weld is sized by its joint preparation (a CJP or a PJP "
             "groove), which the drawing must state, so no leg is compared here.")


def leg_limit_mm(t_a: float, t_b: float) -> dict:
    """The Table 7.7 minimum fillet leg for two base thicknesses, with the reading that produced it.

    `limit_mm` is None when a thickness is unknown or not positive: then the leg cannot be judged, and the caller
    reports `not_checked` with the message, never a pass.
    """
    try:
        a, b = float(t_a), float(t_b)
    except (TypeError, ValueError):
        return {"limit_mm": None, "status": "not_checked", "source": dfm_rules.WELD_SOURCE,
                "source_status": dfm_rules.VERIFIED,
                "message": "base thickness not known, so the fillet leg table cannot be applied"}
    if a <= 0 or b <= 0:
        return {"limit_mm": None, "status": "not_checked", "source": dfm_rules.WELD_SOURCE,
                "source_status": dfm_rules.VERIFIED,
                "message": f"base thickness {a:g} / {b:g} mm is not positive, so the leg table cannot be applied"}
    thicker, thinner = max(a, b), min(a, b)
    step = dfm_rules.weld_fillet_min_mm(thicker)
    limit = min(step, thinner)
    if limit < step:
        why = (f"{step:g} mm for {thicker:g} mm base metal, but the leg need not exceed the thinner part "
               f"({thinner:g} mm), so the minimum here is {limit:g} mm")
    else:
        why = f"{step:g} mm for {thicker:g} mm base metal (thinner part {thinner:g} mm)"
    return {"limit_mm": limit, "table_mm": step, "thicker_mm": thicker, "thinner_mm": thinner,
            "status": "checked", "source": dfm_rules.WELD_SOURCE, "source_status": dfm_rules.VERIFIED,
            "message": f"{WELD_TABLE}: {why}"}


def leg_check(t_a: float, t_b: float, leg_mm=None, between=None) -> dict:
    """One check row: the leg on the drawing against the Table 7.7 minimum for this pair of parts.

    A missing leg is `not_checked` (the drawing does not size the weld); a leg below the table is `fail`.
    """
    lim = leg_limit_mm(t_a, t_b)
    row = {"id": "weld_leg", "check": "fillet weld leg against AWS D1.1 Table 7.7", "unit": "mm",
           "between": list(between or []), "source": lim["source"], "source_status": lim["source_status"],
           "fidelity": "estimate", "table_mm": lim.get("table_mm")}
    if lim["limit_mm"] is not None:
        row["limit"] = lim["limit_mm"]
    try:
        leg = float(leg_mm)
    except (TypeError, ValueError):
        row.update(status="not_checked",
                   message=f"{lim['message']}; the drawing gives no leg for this joint, so none can be compared")
        return row
    if lim["limit_mm"] is None:
        row.update(status="not_checked", value=leg, message=f"{lim['message']}; the leg {leg:g} mm is not compared")
        return row
    ok = leg + 1e-9 >= lim["limit_mm"]
    row.update(status="pass" if ok else "fail", value=leg,
               message=(f"{leg:g} mm leg >= {lim['limit_mm']:g} mm minimum ({lim['message']})" if ok else
                        f"{leg:g} mm leg is below the {lim['limit_mm']:g} mm minimum ({lim['message']})"))
    return row


def weld_size_check(kind, t_a: float, t_b: float, size_mm=None, between=None) -> dict:
    """Dispatch on the joint kind: a fillet weld against Table 7.7, a butt weld left `not_checked`.

    A butt weld has no "minimum leg": its size is the depth of the joint preparation (CJP/PJP), which only the
    drawing can state. Running the fillet table on it would be a number about a different joint, so the row says
    what it is and claims nothing.
    """
    kind = str(kind or "")
    if kind in ("butt", "butt_weld"):
        return {"id": "weld_size", "check": "butt weld size follows the joint preparation (CJP/PJP)",
                "unit": "mm", "kind": kind, "between": list(between or []),
                "status": "not_checked", "source": BUTT_SOURCE, "source_status": dfm_rules.VERIFIED,
                "message": BUTT_NOTE}
    row = leg_check(t_a, t_b, size_mm, between)
    row["kind"] = kind
    return row


def arc_energy_kj_mm(volts=None, amps=None, travel_mm_min=None) -> dict:
    """Arc energy from the three numbers a WPS carries. `value` is None when any of them is missing."""
    try:
        u, i, v = float(volts), float(amps), float(travel_mm_min)
    except (TypeError, ValueError):
        return {"value": None, "source": ARC_ENERGY_SOURCE, "source_status": dfm_rules.VERIFIED,
                "message": "arc energy needs volts, amps and travel speed (mm/min); one of them is missing"}
    if u <= 0 or i <= 0 or v <= 0:
        return {"value": None, "source": ARC_ENERGY_SOURCE, "source_status": dfm_rules.VERIFIED,
                "message": "volts, amps and travel speed must all be positive"}
    q = 60.0 * u * i / (1000.0 * v)
    return {"value": round(q, 4), "volts": u, "amps": i, "travel_mm_min": v,
            "source": ARC_ENERGY_SOURCE, "source_status": dfm_rules.VERIFIED,
            "message": f"{u:g} V x {i:g} A / {v:g} mm/min = {q:.3f} kJ/mm arc energy"}


def haz_check(*, material=None, process=None, filler=None, arc=None, wps_max_kj_mm=None,
              between=None, proof_mpa=None) -> dict:
    """The heat-affected zone, stated for what it is: judged only against a WPS the engineer gave.

    `arc` is a dict with volts, amps and travel_mm_min. With a `wps_max_kj_mm` the arc energy is compared with it,
    and the WPS is the source. Without one, the row is `not_checked` and lists the missing inputs by name.
    """
    a = arc if isinstance(arc, dict) else {}
    q = arc_energy_kj_mm(a.get("volts"), a.get("amps"), a.get("travel_mm_min"))
    # P1h: the softened strength of the alloy, looked up in the sourced (and, until a page is read, empty) table.
    soft = haz.softening(material) if material else None
    row = {"id": "haz", "check": "heat-affected zone", "between": list(between or []),
           "material": material, "process": process, "filler": filler,
           "arc_energy_kj_mm": q.get("value"), "arc_energy_source": q["source"],
           "source_status": q["source_status"],
           "haz_softening_factor": None if soft is None else soft["rho_haz"],
           "haz_strength_mpa": (haz.strength_mpa(material, proof_mpa)["value"]
                                if material and proof_mpa else None),
           "haz_note": None if soft is None else soft["message"]}
    missing = [name for name, have in (("process", process), ("filler metal", filler),
                                        ("heat input (volts, amps, travel speed)", q.get("value")),
                                        ("base-metal temper", material)) if not have]
    try:
        limit = float(wps_max_kj_mm)
    except (TypeError, ValueError):
        limit = None
    if limit is not None and q.get("value") is not None:
        ok = q["value"] <= limit + 1e-9
        row.update(status="pass" if ok else "fail", unit="kJ/mm", value=q["value"], limit=limit,
                   source="the engineer's WPS heat-input limit",
                   message=(f"{q['value']:.3f} kJ/mm arc energy <= the WPS limit {limit:g} kJ/mm" if ok else
                            f"{q['value']:.3f} kJ/mm arc energy is above the WPS limit {limit:g} kJ/mm"))
        row["haz_width_mm"] = None
        row["note"] = ("HAZ width and softened strength are not computed: the WPS limits the heat input, and the "
                       "HAZ that follows from it is measured on a macro section, not derived here.")
        return row
    why = (f"HAZ not judged: no {' and no '.join(missing)}" if missing else
           "HAZ not judged: no WPS heat-input limit to compare with")
    alloy_note = f" {soft['message']}" if soft is not None else ""
    row.update(status="not_checked", unit="kJ/mm" if q.get("value") is not None else None,
               message=(f"{why}. A HAZ width or a softened strength would be a guess, so neither is reported."
                        + alloy_note))
    return row
