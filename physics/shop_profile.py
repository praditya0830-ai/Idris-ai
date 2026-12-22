"""IDRIS Shopfloor (#8, 22 Dec 2026): the DFM limits of one shop or supplier, given by the engineer.

A general guideline ("a 3 mm cutter", "4 x D reach") is a warning, because its source is a workshop rule. A shop's
own stated capability is different: it is that shop's fact, so the DFM judges against it and a part that the shop
cannot make FAILS for that shop. Every row that used a shop number says so and names the profile.

Profile fields (all optional; an absent field keeps the general rule):
    name                      text shown in every row that used the profile
    min_wall_mm               thinnest wall the shop makes in this process
    min_tool_diameter_mm      smallest end mill the shop runs (inside corner radius = half of it)
    max_reach_ratio           deepest cut / tool diameter the shop's long-reach tools allow
    machine_travel_mm         [x, y, z] travel of the largest machine (the part may be turned in 90 deg steps)
    drill_sizes_mm            the drills on the shop's shelf; a declared hole not in it fails
    achievable_tolerance_mm   tightest +/- tolerance the shop holds; declared tolerances tighter than it fail
    axes                      3 or 5 (informational for now: the undercut check stays the six-direction rule)
"""
import math

import numpy as np

DRILL_TOL_MM = 0.01


def _pos(v, key):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"shop_profile.{key} must be a number")
    if not math.isfinite(x) or x <= 0:
        raise ValueError(f"shop_profile.{key} must be a positive number")
    return x


def parse(raw) -> dict | None:
    """Validate a shop profile. None when there is none. Raises ValueError on a bad field."""
    if raw is None or raw == {}:
        return None
    if not isinstance(raw, dict):
        raise ValueError("shop_profile must be an object")
    known = {"name", "min_wall_mm", "min_tool_diameter_mm", "max_reach_ratio", "machine_travel_mm",
             "drill_sizes_mm", "achievable_tolerance_mm", "axes"}
    extra = sorted(set(raw) - known)
    if extra:
        raise ValueError("shop_profile: unknown field(s) " + ", ".join(extra))
    sp = {"name": str(raw.get("name") or "my shop")[:80]}
    for k in ("min_wall_mm", "min_tool_diameter_mm", "max_reach_ratio", "achievable_tolerance_mm"):
        if raw.get(k) is not None:
            sp[k] = _pos(raw[k], k)
    if raw.get("machine_travel_mm") is not None:
        t = raw["machine_travel_mm"]
        if not isinstance(t, (list, tuple)) or len(t) != 3:
            raise ValueError("shop_profile.machine_travel_mm must be [x, y, z]")
        sp["machine_travel_mm"] = [_pos(x, "machine_travel_mm") for x in t]
    if raw.get("drill_sizes_mm") is not None:
        d = raw["drill_sizes_mm"]
        if not isinstance(d, (list, tuple)) or not d or len(d) > 500:
            raise ValueError("shop_profile.drill_sizes_mm must be a list of 1 to 500 diameters")
        sp["drill_sizes_mm"] = sorted({round(_pos(x, "drill_sizes_mm"), 3) for x in d})
    if raw.get("axes") is not None:
        if raw["axes"] not in (3, 5, "3", "5"):
            raise ValueError("shop_profile.axes must be 3 or 5")
        sp["axes"] = int(raw["axes"])
    return sp


def source(sp) -> str:
    return f"shop profile '{sp['name']}': capability stated by the shop (the engineer's input, not a standard)"


def _row(cid, name, status, sp, *, value=None, limit=None, unit=None, message="", extra=None, applicable=True):
    out = {"id": cid, "check": name, "status": status, "unit": unit, "message": message, "applicable": applicable,
           "source": source(sp), "source_status": "shop", "shop_profile": sp["name"]}
    if value is not None:
        out["value"] = value
    if limit is not None:
        out["limit"] = limit
    if extra:
        out.update(extra)
    return out


def drill_row(holes, sp) -> dict:
    sizes = sp["drill_sizes_mm"]
    bad = []
    for h in holes:
        try:
            d = float(h.get("d", h.get("diameter_mm")))
        except (TypeError, ValueError):
            continue
        if not any(abs(d - s) <= DRILL_TOL_MM for s in sizes):
            bad.append(d)
    name = "hole diameters in the shop's drills"
    if bad:
        return _row("drill_size", name, "fail", sp, value=len(bad), limit=0, unit="holes",
                    message=(f"{len(bad)} hole(s) need a drill the shop does not have: "
                             + ", ".join(f"Ø{d:g}" for d in bad[:10])
                             + "; pick a size the shop stocks or plan a reamer/boring"),
                    extra={"diameters_mm": bad})
    return _row("drill_size", name, "pass", sp, value=0, limit=0, unit="holes",
                message=f"every declared hole matches a drill on the shop's list ({len(sizes)} sizes)")


def travel_row(tri, sp) -> dict:
    pts = np.asarray(tri, float).reshape(-1, 3)
    size = np.ptp(pts, axis=0)
    part = sorted(float(x) for x in size)
    trav = sorted(sp["machine_travel_mm"])
    # turned in 90 deg steps, a box fits when its sorted sides fit the sorted travels
    ok = all(p <= t + 1e-9 for p, t in zip(part, trav))
    worst = max(p / t for p, t in zip(part, trav))
    dims = " x ".join(f"{x:g}" for x in np.round(size, 2))
    return _row("machine_travel", "part fits the shop's machine travel", "pass" if ok else "fail", sp,
                value=round(worst, 4), limit=1.0, unit="ratio",
                message=(f"bounding box {dims} mm fits the travel "
                         f"{' x '.join(f'{t:g}' for t in sp['machine_travel_mm'])} mm (turned in 90 deg steps)"
                         if ok else
                         f"bounding box {dims} mm does not fit the travel "
                         f"{' x '.join(f'{t:g}' for t in sp['machine_travel_mm'])} mm in any 90 deg orientation; "
                         f"pick a bigger machine or split the part"),
                extra={"bounding_box_mm": [round(float(x), 3) for x in size]})


def tolerance_row(tolerances, sp) -> dict:
    lim = sp["achievable_tolerance_mm"]
    vals = []
    for t in tolerances or []:
        if not isinstance(t, dict):
            continue
        try:
            v = abs(float(t.get("plus_minus_mm", t.get("tol_mm"))))
        except (TypeError, ValueError):
            continue
        if math.isfinite(v) and v > 0:
            vals.append({"feature": str(t.get("feature") or "?"), "plus_minus_mm": v})
    name = "declared tolerances the shop can hold"
    if not vals:
        return _row("shop_tolerance", name, "not_checked", sp, applicable=False, unit="mm",
                    message="no tolerances were declared, so the shop's ±%g mm is not compared" % lim)
    tight = [x for x in vals if x["plus_minus_mm"] + 1e-12 < lim]
    if tight:
        return _row("shop_tolerance", name, "fail", sp, value=min(x["plus_minus_mm"] for x in tight), limit=lim,
                    unit="mm", message=(f"{len(tight)} tolerance(s) tighter than the shop's ±{lim:g} mm: "
                                        + ", ".join(f"{x['feature']} ±{x['plus_minus_mm']:g}" for x in tight[:10])
                                        + "; loosen them, or choose a shop that grinds/hones"),
                    extra={"too_tight": tight})
    return _row("shop_tolerance", name, "pass", sp, value=min(x["plus_minus_mm"] for x in vals), limit=lim,
                unit="mm", message=f"every declared tolerance is at or above the shop's ±{lim:g} mm")
