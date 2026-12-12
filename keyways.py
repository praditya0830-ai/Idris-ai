"""Keyway sizes from the standard tables (B.3 of 11 Dec 2026, corrected on 12 Dec 2026).

A keyway the brief asks for but does not size is a choice, so the recipe states it in `assumed` with a source. This
module is the source: ANSI B17.1 for an inch shaft, DIN 6885-1 for a metric one. The gate looks the size up for the
shaft the contract states and writes the reason the panel shows ("ANSI B17.1: poros 2 in -> pasak persegi 1/2 x 1/2 in,
keyseat 1/4 in"). A size that is not in the table is not accepted: the row fails with the reason, instead of being
passed off as a standard size.

K1 of 12 Dec 2026: the first version of this table read the wrong column. ANSI B17.1-1967 (R1998) Tabel 1 gives, for
each shaft range, the key width W and two key heights - a square key and a rectangular one - and the keyseat cut into
the shaft is half the height of the key that is used, never the height itself. The old table mixed the rectangular
height with half of it, so a 3.175 mm keyseat on a 2 in shaft passed although the standard cuts 1/4 in (6.35 mm) there.
DIN 6885-1 does not halve the height at all: it gives the shaft depth as its own column, t1 (8 x 7 -> 4.0 mm), which is
why that column is in the table below instead of a division.
"""
from __future__ import annotations

from fractions import Fraction

INCH = 25.4

# ANSI B17.1-1967 (R1998), Tabel 1: (shaft over, shaft to incl.) in inches, key width W, square key height,
# rectangular key height (None where the standard gives only a square key), all in inches.
_ANSI = (
    (5 / 16, 7 / 16, 3 / 32, 3 / 32, None),
    (7 / 16, 9 / 16, 1 / 8, 1 / 8, 3 / 32),
    (9 / 16, 7 / 8, 3 / 16, 3 / 16, 1 / 8),
    (7 / 8, 5 / 4, 1 / 4, 1 / 4, 3 / 16),
    (5 / 4, 11 / 8, 5 / 16, 5 / 16, 1 / 4),
    (11 / 8, 7 / 4, 3 / 8, 3 / 8, 1 / 4),
    (7 / 4, 9 / 4, 1 / 2, 1 / 2, 3 / 8),
    (9 / 4, 11 / 4, 5 / 8, 5 / 8, 7 / 16),
    (11 / 4, 13 / 4, 3 / 4, 3 / 4, 1 / 2),
)

# DIN 6885-1: (shaft over, shaft to incl.) in mm, key width b, key height h, shaft keyseat depth t1, all in mm.
# t1 is the standard's own column (Tabel 1): it is NOT h / 2, and the two differ wherever the key is not square
# (8 x 7 -> t1 4.0, while half of 7 would be 3.5).
_DIN = (
    (6, 8, 2, 2, 1.2),
    (8, 10, 3, 3, 1.8),
    (10, 12, 4, 4, 2.5),
    (12, 17, 5, 5, 3.0),
    (17, 22, 6, 6, 3.5),
    (22, 30, 8, 7, 4.0),
    (30, 38, 10, 8, 5.0),
    (38, 44, 12, 8, 5.0),
    (44, 50, 14, 9, 5.5),
    (50, 58, 16, 10, 6.0),
    (58, 65, 18, 11, 7.0),
    (65, 75, 20, 12, 7.5),
    (75, 85, 22, 14, 9.0),
    (85, 95, 25, 14, 9.0),
    (95, 110, 28, 16, 10.0),
    (110, 130, 32, 18, 11.0),
)


def _fmt_inch(v: float) -> str:
    """0.5 -> "1/2", 1.75 -> "1 3/4", 2.0 -> "2": the way the standard writes an inch size."""
    f = Fraction(v).limit_denominator(64)
    if f.denominator == 1:
        return str(f.numerator)
    whole, rest = divmod(f.numerator, f.denominator)
    return f"{whole} {rest}/{f.denominator}" if whole else f"{rest}/{f.denominator}"


def _fmt_mm(v: float) -> str:
    return f"{v:g}"


def _keys_inch(w: float, h_sq: float, h_rect: float | None) -> list[dict]:
    keys = [{"type": "square", "kind": "persegi", "width_in": w, "height_in": h_sq,
             "width_mm": round(w * INCH, 4), "height_mm": round(h_sq * INCH, 4),
             "keyseat_in": h_sq / 2, "keyseat_mm": round(h_sq * INCH / 2, 4),
             "label": f"pasak persegi {_fmt_inch(w)} x {_fmt_inch(h_sq)} in"}]
    if h_rect:
        keys.append({"type": "rectangular", "kind": "persegi panjang", "width_in": w, "height_in": h_rect,
                     "width_mm": round(w * INCH, 4), "height_mm": round(h_rect * INCH, 4),
                     "keyseat_in": h_rect / 2, "keyseat_mm": round(h_rect * INCH / 2, 4),
                     "label": f"pasak persegi panjang {_fmt_inch(w)} x {_fmt_inch(h_rect)} in"})
    return keys


def _source_inch(d_in: float, key: dict) -> str:
    """The line the panel shows: the shaft, the key, and the keyseat the standard cuts for it."""
    return (f"ANSI B17.1: poros {_fmt_inch(d_in)} in -> {key['label']}, "
            f"keyseat {_fmt_inch(key['keyseat_in'])} in")


def for_shaft_inch(d_in: float) -> dict | None:
    # The ranges read "over lo to hi incl.", so a shaft exactly on a boundary belongs to the lower row (1-3/4 in is
    # the top of the 1-3/8 to 1-3/4 row, not the bottom of the next one).
    for n, (lo, hi, w, h_sq, h_rect) in enumerate(_ANSI):
        above = lo - 1e-9 <= d_in if n == 0 else d_in > lo + 1e-9
        if above and d_in <= hi + 1e-9:
            keys = _keys_inch(w, h_sq, h_rect)
            first = keys[0]
            return {"width_mm": first["width_mm"], "height_mm": first["height_mm"],
                    "width_in": w, "height_in": h_sq, "height_rect_in": h_rect,
                    "keyseat_mm": first["keyseat_mm"], "keys": keys,
                    "label": first["label"], "source": _source_inch(d_in, first),
                    "standard": "ANSI B17.1", "shaft": f"{_fmt_inch(d_in)} in"}
    return None


def for_shaft_mm(d_mm: float) -> dict | None:
    for lo, hi, w, h, t1 in _DIN:
        if lo <= d_mm <= hi:
            key = {"type": "parallel", "kind": "", "width_mm": float(w), "height_mm": float(h),
                   "keyseat_mm": float(t1), "label": f"pasak {_fmt_mm(w)} x {_fmt_mm(h)} mm"}
            source = (f"DIN 6885-1: poros {_fmt_mm(d_mm)} mm -> {key['label']}, "
                      f"keyseat {_fmt_mm(t1)} mm (t1)")
            return {"width_mm": key["width_mm"], "height_mm": key["height_mm"], "keyseat_mm": key["keyseat_mm"],
                    "keys": [key], "label": key["label"], "source": source,
                    "standard": "DIN 6885-1", "shaft": f"{_fmt_mm(d_mm)} mm"}
    return None


def _close(a, b, tol: float) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def _want_text(got: dict) -> str:
    """What this shaft needs, for the reason a wrong size gets: every key type the standard allows there."""
    bits = []
    for key in got["keys"]:
        seat = key["keyseat_mm"]
        unit = "in" if got["standard"] == "ANSI B17.1" else "mm"
        seat_text = (f"{_fmt_inch(key['keyseat_in'])} in = {_fmt_mm(seat)} mm" if unit == "in"
                     else f"{_fmt_mm(seat)} mm")
        bits.append(f"the {key['label']} ({_fmt_mm(key['width_mm'])} x {_fmt_mm(key['height_mm'])} mm, "
                    f"keyseat {seat_text})")
    return " or ".join(bits)


def match(sizes, shaft_mm: float | None, inch_shaft: float | None = None) -> dict:
    """-> {ok, source, why} for the keyway sizes the recipe chose on this shaft.

    `sizes` is every keyway size in mm the recipe assumed, in one set: P2 of 12 Dec 2026, a recipe that writes the
    width and the depth on two `assumed` rows is one keyway, not two wrong ones.

    The table row for the shaft is the only size accepted, and the recipe may write the key two ways: its width and
    its height (`width_mm` and `height_mm`, 12.7 and 12.7 mm for the 1/2 x 1/2 in square key of a 2 in shaft), or its
    width and the keyseat cut into the shaft. The keyseat is half the height of the key that is used for ANSI B17.1
    (6.35 mm there) and the t1 column for DIN 6885-1 (4.0 mm for an 8 x 7 mm key). A number that is neither the key's
    height nor the keyseat of that key is not this keyway: 3.175 mm on a 2 in shaft used to pass, and it is 1/8 in of
    material too shallow (K1 of 12 Dec 2026).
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
    for key in got["keys"]:
        # The width and the height/depth are two numbers: a 1/2 x 1/2 in key has the same number twice, and one
        # 12.7 mm row alone must not answer both (that is how 12.7 with 3.175 passed on a 2 in shaft).
        for i, v in enumerate(pair):
            if not _close(v, key["width_mm"], 0.05):
                continue
            rest = pair[:i] + pair[i + 1:]
            if any(_close(o, key["height_mm"], 0.05) or _close(o, key["keyseat_mm"], 0.05) for o in rest):
                break
        else:
            continue
        source = got["source"] if key is got["keys"][0] else (
            f"{got['standard']}: poros {got['shaft']} -> {key['label']}, keyseat "
            + (_fmt_inch(key["keyseat_in"]) + " in" if got["standard"] == "ANSI B17.1"
               else f"{_fmt_mm(key['keyseat_mm'])} mm (t1)"))
        return {"ok": True, "source": source, "why": None, "label": key["label"],
                "keyway": {"width_mm": key["width_mm"], "height_mm": key["height_mm"],
                           "keyseat_mm": key["keyseat_mm"], "label": key["label"], "type": key["type"]},
                "key": key}
    return {"ok": False, "source": got["source"],
            "why": (f"the keyway {pair} is not {_want_text(got)} that {got['standard']} gives "
                    f"for a {got['shaft']} shaft")}
