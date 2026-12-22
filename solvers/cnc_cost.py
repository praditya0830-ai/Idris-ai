"""IDRIS Costline (#7, 22 Dec 2026): an estimate of CNC milling time and cost from the part's mesh.

This is an ESTIMATE, never a verdict: the answer has no pass/fail row (RAN_NOT_JUDGED), and every number that is
not measured from the mesh is listed under `assumptions` with its value, so the engineer can replace it with the
shop's own. It is not CAM: there is no toolpath, so pocket shape, tool changes and air cuts are not modelled.

Measured from the mesh: part volume, surface area, bounding box, and the number of setups (the six-direction
tool-access test of dfm_part).

    stock               bounding box + allowance on every side (rectangular bar or plate)
    cutting data        n = vc * 1000 / (pi * D),  vf = fz * z * n,  Q = ap * ae * vf / 1000  [cm3/min]
                        (Sandvik Coromant, milling formulas and definitions)
    roughing time       (stock volume - part volume) / Q_rough
    finishing time      surface area / (vf_finish * finishing stepover)
    cycle time          (roughing + finishing) * non-cutting factor + setups * load time
    per part            cycle time + (setups * setup time + programming time) / batch quantity
    cost                stock mass * material price + per-part time * machine rate   (only when both are given)
"""
import math

import numpy as np

from ace_core import SolverSpec, Benchmark, register
from physics import dfm_part as dp
from physics.part_fea import mesh_volume, triangles_from_input

# Density (kg/m3) of the usual wrought alloys - handbook values. Cutting data: ASSUMED starting values for a
# solid carbide end mill, to be replaced by the tool supplier's data (they are shown in the answer as assumed).
MATERIALS = {
    "aluminium": {"density": 2700.0, "vc": 300.0, "fz": 0.08, "name": "aluminium alloy (6061/6082 class)"},
    "steel": {"density": 7850.0, "vc": 150.0, "fz": 0.06, "name": "carbon / low-alloy steel"},
    "stainless": {"density": 8000.0, "vc": 100.0, "fz": 0.05, "name": "austenitic stainless steel"},
    "titanium": {"density": 4430.0, "vc": 50.0, "fz": 0.05, "name": "Ti-6Al-4V"},
    "brass": {"density": 8500.0, "vc": 200.0, "fz": 0.08, "name": "free-cutting brass"},
}
DEFAULTS = {
    "stock_allowance_mm": 3.0, "tool_diameter_mm": 10.0, "flutes": 3, "ap_over_D": 1.0, "ae_over_D": 0.25,
    "finish_feed_factor": 0.5, "finish_stepover_over_D": 0.5, "non_cutting_factor": 1.2,
    "load_time_min": 2.0, "setup_time_min": 30.0, "programming_time_min": 60.0,
}
ASSUMED = "assumed starting value: replace with your shop's or your tool supplier's"


def cutting(vc, fz, z, D, ap, ae):
    n = vc * 1000.0 / (math.pi * D)
    vf = fz * z * n
    return {"rpm": n, "feed_mm_min": vf, "mrr_cm3_min": ap * ae * vf / 1000.0}


def _num(p, k, lo, hi):
    v = p.get(k)
    if v is None:
        return None
    v = float(v)
    if not (math.isfinite(v) and lo <= v <= hi):
        raise ValueError(f"{k} must be between {lo:g} and {hi:g}")
    return v


def _run(p, progress):
    try:
        tri = triangles_from_input(p)
        vol = mesh_volume(tri)
        if vol <= 0:
            raise ValueError("the geometry has no volume (is the mesh closed?)")
        mat_key = str(p.get("material") or "aluminium").lower()
        if mat_key not in MATERIALS:
            raise ValueError(f"unknown material '{mat_key}'; known: {', '.join(MATERIALS)}")
        qty = int(_num(p, "quantity", 1, 1e7) or 1)
        price = _num(p, "material_price_per_kg", 0, 1e5)
        rate = _num(p, "machine_rate_per_h", 0, 1e5)
    except (ValueError, TypeError) as e:
        return {"ok": False, "errors": [str(e)]}
    mat = MATERIALS[mat_key]
    used, assumptions = {}, []

    def take(key, default, lo, hi, unit, why=ASSUMED):
        v = _num(p, key, lo, hi)
        if v is None:
            assumptions.append({"name": key, "value": default, "unit": unit, "source": why})
            return default
        used[key] = v
        return v

    try:
        allow = take("stock_allowance_mm", DEFAULTS["stock_allowance_mm"], 0, 100, "mm")
        D = take("tool_diameter_mm", DEFAULTS["tool_diameter_mm"], 0.5, 100, "mm")
        z = take("flutes", DEFAULTS["flutes"], 1, 12, "-")
        vc = take("cutting_speed_m_min", mat["vc"], 1, 3000, "m/min")
        fz = take("feed_per_tooth_mm", mat["fz"], 0.001, 2, "mm")
        ap = D * take("ap_over_D", DEFAULTS["ap_over_D"], 0.01, 5, "x D")
        ae = D * take("ae_over_D", DEFAULTS["ae_over_D"], 0.01, 1, "x D")
        ff = take("finish_feed_factor", DEFAULTS["finish_feed_factor"], 0.05, 2, "x roughing feed")
        so = D * take("finish_stepover_over_D", DEFAULTS["finish_stepover_over_D"], 0.01, 1, "x D")
        ncf = take("non_cutting_factor", DEFAULTS["non_cutting_factor"], 1, 5, "x cutting time")
        load = take("load_time_min", DEFAULTS["load_time_min"], 0, 600, "min per setup")
        setup = take("setup_time_min", DEFAULTS["setup_time_min"], 0, 6000, "min per setup")
        prog = take("programming_time_min", DEFAULTS["programming_time_min"], 0, 60000, "min per batch")
    except (ValueError, TypeError) as e:
        return {"ok": False, "errors": [str(e)]}
    progress("Measuring setups", 0.3)
    ta = dp.tool_access6(tri)
    setups = int(p["setups"]) if p.get("setups") is not None else max(1, int(ta["setups"]))
    flip_note = None
    if p.get("setups") is None and allow > 0 and setups < 2:
        # stock allowance on every side means the face on the table is machined too: the part is turned over once
        setups, flip_note = 2, "2 setups: with stock allowance on every side the face on the table is machined too"
    pts = np.asarray(tri, float).reshape(-1, 3)
    box = np.ptp(pts, axis=0)
    stock = box + 2.0 * allow
    stock_vol = float(np.prod(stock))
    removed = max(stock_vol - vol, 0.0)
    area = float(dp._normals_areas(tri)[2].sum())
    cd = cutting(vc, fz, z, D, ap, ae)
    rough = removed / 1000.0 / cd["mrr_cm3_min"]
    finish = area / (cd["feed_mm_min"] * ff * so)
    cycle = (rough + finish) * ncf + setups * load
    per_part = cycle + (setups * setup + prog) / qty
    stock_kg = stock_vol * 1e-9 * mat["density"]
    part_kg = vol * 1e-9 * mat["density"]
    out = {
        "estimate": True, "material": mat["name"], "quantity": qty,
        "part_volume_mm3": round(vol, 1), "surface_area_mm2": round(area, 1),
        "bounding_box_mm": [round(float(x), 2) for x in box], "stock_mm": [round(float(x), 2) for x in stock],
        "stock_kg": round(stock_kg, 4), "part_kg": round(part_kg, 4), "removed_mm3": round(removed, 1),
        "buy_to_fly": round(stock_vol / vol, 3),
        "cutting": {"rpm": round(cd["rpm"], 0), "feed_mm_min": round(cd["feed_mm_min"], 1),
                    "mrr_cm3_min": round(cd["mrr_cm3_min"], 3), "tool_diameter_mm": D, "ap_mm": ap, "ae_mm": ae},
        "setups": setups, "setup_axes": ta.get("setup_axes"), "setups_note": flip_note,
        "time_min": {"roughing": round(rough, 2), "finishing": round(finish, 2), "cycle_per_part": round(cycle, 2),
                     "setup_and_programming_per_part": round((setups * setup + prog) / qty, 2),
                     "per_part": round(per_part, 2), "batch": round(per_part * qty, 1)},
        "assumptions": assumptions, "given": used,
        "method_note": "estimate from volumes and surface area (no toolpath)",
    }
    warnings = ["Estimate, not a quote and not CAM: no toolpath, so pocket shape, tool changes and air cuts are "
                "only covered by the non-cutting factor. " + f"{len(assumptions)} input(s) are assumed starting "
                "values (listed under assumptions); replace them with your shop's numbers."]
    if price is not None and rate is not None:
        mat_cost = stock_kg * price
        mach = per_part / 60.0 * rate
        out["cost_per_part"] = {"material": round(mat_cost, 2), "machining": round(mach, 2),
                                "total": round(mat_cost + mach, 2)}
        out["cost_batch"] = round((mat_cost + mach) * qty, 2)
        out["currency"] = str(p.get("currency") or "")
    else:
        warnings.append("No money figure: give both material_price_per_kg and machine_rate_per_h (market prices "
                        "are not guessed).")
    if ta.get("undercut_fraction", 0) > dp.UNDERCUT_FRACTION_FAIL:
        warnings.append("Part of the surface is a true undercut no 3-axis setup reaches: run the DFM check; the time "
                        "for that surface is not realistic.")
    progress("Done", 1.0)
    return {"outputs": out, "checks": [], "warnings": warnings}


def _box(L, W, H):
    from assembly3d import build_box
    v, f = build_box(0, L, 0, W, 0, H)
    T = np.asarray(v, float)[np.asarray(f)]
    return {"positions": T.reshape(-1).tolist(), "indices": list(range(len(T) * 3))}


SPEC_SCHEMA = {
        "stl_base64": {"type": "string", "max_len": 30_000_000},
        "positions": {"type": "array", "items_type": "number", "max_items": 3_000_000},
        "indices": {"type": "array", "items_type": "integer", "max_items": 3_000_000},
        "material": {"type": "string", "enum": list(MATERIALS), "default": "aluminium"},
        "quantity": {"type": "integer", "min": 1, "max": 10_000_000, "default": 1},
        "material_price_per_kg": {"type": "number", "min": 0}, "machine_rate_per_h": {"type": "number", "min": 0},
        "currency": {"type": "string", "max_len": 8},
        "setups": {"type": "integer", "min": 1, "max": 20},
        **{k: {"type": "number", "min": 0} for k in DEFAULTS},
        "cutting_speed_m_min": {"type": "number", "exclusive_min": 0},
        "feed_per_tooth_mm": {"type": "number", "exclusive_min": 0},
}

PLATE = {**_box(100, 100, 10), "material": "aluminium", "stock_allowance_mm": 5.0, "quantity": 10}
_Q = cutting(300.0, 0.08, 3, 10.0, 10.0, 2.5)["mrr_cm3_min"]

register(SolverSpec(
    name="cnc_cost", version="0.1.0", domain="manufacturing", fidelity="L0",
    summary="IDRIS Costline: estimate of CNC milling time and cost of a part from its mesh - stock, removed "
            "volume, roughing and finishing time from cutting data, setups, batch spread, and cost when the "
            "engineer gives material price and machine rate. An estimate: never a pass/fail.",
    method="Sandvik Coromant milling formulas (n, vf, Q = ap ae vf); volumes and area from the mesh; setups from "
           "the six-direction tool-access test",
    schema=SPEC_SCHEMA,
    run=_run, progress=True,
    benchmarks=[
        Benchmark("plate-roughing-time",
                  "Hand calculation of the Sandvik formulas (not a published example): 100 x 100 x 10 aluminium "
                  "plate, 5 mm allowance -> stock 110 x 110 x 20, removed 142 000 mm3; D10 z3 vc300 fz0.08 "
                  "ap 10 ae 2.5 -> Q = 57.30 cm3/min, roughing = 142 / Q min",
                  PLATE, {"outputs.removed_mm3": 142000.0, "outputs.time_min.roughing": 142.0 / _Q}, 0.005),
    ],
    limitations=["estimate only: no pass/fail, no quote",
                 "3-axis milling from rectangular stock; no turning, no near-net stock, no toolpath",
                 "cutting data defaults are assumed starting values for a carbide end mill, listed as assumed",
                 "no money figure unless both material price and machine rate are given"],
    example=PLATE,
))
