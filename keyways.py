"""Keyway sizes from the standard tables (B.3 of 11 Dec 2026).

A keyway the brief asks for but does not size is a choice, so the recipe states it in `assumed` with a source. This
module is the source: ANSI B17.1 for an inch shaft, DIN 6885-1 for a metric one. The gate looks the size up for the
shaft the contract states and writes the reason the panel shows ("ANSI B17.1: poros 2 in -> pasak 1/2 x 1/4 in").
A size that is not in the table is not accepted: the row fails with the reason, instead of being passed off as a
standard size.
"""
from __future__ import annotations

# ANSI B17.1 (inch shafts): shaft diameter range -> key width x height, in inches.
_ANSI = (
    ((0.25, 0.4375), (1 / 8, 1 / 16)),
    ((0.4375, 0.5625), (1 / 8, 1 / 16)),
    ((0.5625, 0.875), (3 / 16, 1 / 8)),
    ((0.875, 1.25), (1 / 4, 3 / 16)),
    ((1.25, 1.375), (5 / 16, 1 / 4)),
    ((1.375, 1.75), (3 / 8, 1 / 4)),
    ((1.75, 2.25), (1 / 2, 1 / 4)),
    ((2.25, 2.5), (5 / 8, 5 / 16)),
    ((2.5, 3.0), (3 / 4, 3 / 8)),
)

# DIN 6885-1 (metric shafts): shaft diameter range in mm -> key width x height in mm.
_DIN = (
    ((6, 8), (2, 2)),
    ((8, 10), (3, 3)),
    ((10, 12), (4, 4)),
    ((12, 17), (5, 5)),
    ((17, 22), (6, 6)),
    ((22, 30), (8, 7)),
    ((30, 38), (10, 8)),
    ((38, 44), (12, 8)),
    ((44, 50), (14, 9)),
    ((50, 58), (16, 10)),
    ((58, 65), (18, 11)),
    ((65, 75), (20, 12)),
    ((75, 85), (22, 14)),
    ((85, 95), (25, 14)),
    ((95, 110), (28, 16)),
)

INCH = 25.4


def _fmt_inch(v: float) -> str:
    from fractions import Fraction
    f = Fraction(v / INCH).limit_denominator(16)
    if f.denominator == 1:
        return str(f.numerator)
    return f"{f.numerator}/{f.denominator}"


def for_shaft_inch(d_in: float) -> dict | None:
    for (lo, hi), (w, h) in _ANSI:
        if lo - 1e-9 <= d_in <= hi + 1e-9:
            return {"width_mm": round(w * INCH, 3), "height_mm": round(h * INCH, 3),
                    "width_in": w, "height_in": h,
                    "label": f"pasak {_fmt_inch(w * INCH)} x {_fmt_inch(h * INCH)} in",
                    "source": (f"ANSI B17.1: poros {d_in:g} in -> pasak {_fmt_inch(w * INCH)} x "
                               f"{_fmt_inch(h * INCH)} in")}
    return None


def for_shaft_mm(d_mm: float) -> dict | None:
    for (lo, hi), (w, h) in _DIN:
        if lo <= d_mm <= hi:
            return {"width_mm": float(w), "height_mm": float(h),
                    "label": f"pasak {w:g} x {h:g} mm",
                    "source": f"DIN 6885-1: poros {d_mm:g} mm -> pasak {w:g} x {h:g} mm"}
    return None


def _close(a, b, tol: float) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def match(sizes, shaft_mm: float | None, inch_shaft: float | None = None) -> dict:
    """-> {ok, source, why} for the keyway sizes the recipe chose on this shaft.

    `sizes` is every keyway size in mm the recipe assumed, in one set: P2 of 12 Dec 2026, a recipe that writes the
    width and the depth on two `assumed` rows is one keyway, not two wrong ones. The table row for the shaft is the
    only size accepted; anything else fails with the row it should have used.

    The two columns are the table's own key: width = `width_mm`, and depth = either the key's height (`height_mm`,
    6.35 mm for a 1/2 x 1/4 in key) or the keyseat depth cut into the shaft, which DIN 6885-1 / ANSI B17.1 define as
    half of that height (3.175 mm for the same key). Both spellings are accepted, because a recipe may write either
    one; the source line always names the table row.
    """
    got = None
    if inch_shaft:
        got = for_shaft_inch(float(inch_shaft))
    if got is None and shaft_mm:
        got = for_shaft_mm(float(shaft_mm))
    if got is None:
        return {"ok": False, "source": None,
                "why": f"no keyway table row for a shaft of {shaft_mm or inch_shaft} mm/in"}
    pair = [float(s) for s in (sizes or []) if s is not None]
    if not pair:
        return {"ok": False, "source": got["source"],
                "why": "the recipe states no keyway width and height, so the table cannot be matched"}
    has_w = any(_close(v, got["width_mm"], 0.05) for v in pair)
    # the key's height, or the keyseat depth in the shaft (half of it): the same keyway, two ways to write it
    has_h = any(_close(v, got["height_mm"], 0.05) or _close(v, got["height_mm"] / 2, 0.05) for v in pair)
    if has_w and has_h:
        return {"ok": True, "source": got["source"], "why": None, "label": got["label"]}
    return {"ok": False, "source": got["source"],
            "why": (f"the keyway {pair} is not {got['label']} ({got['width_mm']:g} x {got['height_mm']:g} mm), "
                    f"the {got['source']} row for this shaft")}
