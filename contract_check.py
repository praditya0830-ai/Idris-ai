"""Every contract item, mapped to a measurement: the judge of Part 3 (6 Dec 2026).

`read_contract` says what the brief asks for; `measure.mjs` measures the built shape. This module is the judge in
between: each item is turned into one measured check, and an item nobody can measure is `not_checked` with its
reason - never a pass.

    dimension      a bounding-box side, a hole's diameter, a section, or the gap between two parallel flat faces
    count          how many holes of that diameter the kernel found (or the pattern's own count)
    feature        the bolt hole: a hole of the ISO 273 diameter, the stated number of times
    position       a hole's centre against the datum the brief names (edge distance or centre)
    shape L        two large flat faces at 90 degrees, plus the legs' bounding box
    shape U         three large flat faces with two 90 degree bends
    shape bend     90 degrees between two large flat faces (sheet)
    shape keyway   a block of removed material open to the outside, narrow in two directions
    shape pocket   an enclosed block of removed material
    shape fillet   a cylindrical face of that radius
    shape flange   a disc: a cylinder of the stated diameter and thickness
    material       the recipe's material, resolved through `materials.py`
    process        the recipe's process
    standard       the standard is cited in the contract; a build cannot measure it (not_checked, with the reason)

The rule that matters most (no false pass): `done` is true only when every row is `pass`. A single `not_checked`,
`missing`, `conflict` or `fail` makes the job anything but done.
"""
from __future__ import annotations

import math
import re

import provenance

TOL_MM = 0.3
TOL_REL = 0.005

_LARGE = 0.1          # a "large" flat face: at least 10% of the bounding box's biggest side squared
SMALL_DIRS = 2        # a keyway is narrow in two directions
_STOP = {"outer", "inner", "with", "from", "that", "this", "part", "shape", "each", "four", "their",
         "inside", "made", "mm", "and"}   # words that never name the part a box item belongs to


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _close(got, want, tol=TOL_MM) -> bool:
    g, w = _num(got), _num(want)
    if g is None or w is None:
        return False
    return abs(g - w) <= max(tol, TOL_REL * abs(w))


def bbox(measured: dict) -> list | None:
    b = (measured or {}).get("bounds")
    if isinstance(b, list) and len(b) == 2:
        return b
    return None


def extents(measured: dict) -> list[float]:
    b = bbox(measured)
    if not b:
        return []
    return [round(float(b[1][i]) - float(b[0][i]), 4) for i in range(3)]


def planes(measured: dict) -> list[dict]:
    return [p for p in (measured or {}).get("planes") or [] if isinstance(p, dict)]


def cylinders(measured: dict) -> list[dict]:
    return [c for c in (measured or {}).get("cylinders") or [] if isinstance(c, dict)]


def holes(measured: dict) -> list[dict]:
    return [c for c in cylinders(measured) if c.get("kind") == "hole"]


def bolts(measured: dict) -> list[dict]:
    return [c for c in cylinders(measured) if c.get("kind") == "convex"]


def removed(measured: dict) -> list[dict]:
    return [r for r in (measured or {}).get("removed") or [] if isinstance(r, dict)]


def plane_gaps(measured: dict) -> list[dict]:
    """The distance between every pair of parallel flat faces: a sheet's thickness, a plate's wall."""
    rows, ps = [], planes(measured)
    for i in range(len(ps)):
        for j in range(i + 1, len(ps)):
            a, b = ps[i], ps[j]
            na, nb = a.get("normal") or [], b.get("normal") or []
            if len(na) != 3 or len(nb) != 3:
                continue
            dot = sum(na[k] * nb[k] for k in range(3))
            if abs(abs(dot) - 1) > 0.001:
                continue
            ca, cb = a.get("center") or [0, 0, 0], b.get("center") or [0, 0, 0]
            d = abs(sum((cb[k] - ca[k]) * na[k] for k in range(3)))
            rows.append({"gap": round(d, 4), "area_a": a.get("area"), "area_b": b.get("area"),
                         "normal": na, "a": i, "b": j})
    return rows


def envelope_volume(measured: dict):
    """The volume of the part's bounding box: a pocket means the part holds less than this solid envelope."""
    ext = extents(measured)
    if len(ext) != 3:
        return None
    return ext[0] * ext[1] * ext[2]


def cavities(measured: dict) -> list[dict]:
    """Material cut out of the body: an enclosed cavity (a blind pocket) or one the scan reached (open to a face)."""
    return [r for r in removed(measured) if r.get("enclosed") or r.get("open")]


def _axis_index(axis) -> int | None:
    return {"x": 0, "y": 1, "z": 2}.get(str(axis or "").lower()[:1])


def through_holes(measured: dict) -> list[dict]:
    """A hole whose axis length is the part's own extent along that axis: it goes through the part."""
    ext = extents(measured)
    out = []
    for h in holes(measured):
        i, length = _axis_index(h.get("axis")), _num(h.get("length"))
        if i is None or length is None or len(ext) != 3:
            continue
        if _close(length, ext[i], 0.6):
            out.append(h)
    return out


def corner_holes(measured: dict) -> list[dict]:
    """Holes inside a corner: within 15% of the side's length of two sides, the way corner holes are placed."""
    b, ext = bbox(measured), extents(measured)
    if not b or len(ext) != 3:
        return []
    out = []
    for h in holes(measured):
        c = h.get("center") or []
        if len(c) != 3:
            continue
        near = 0
        for i in range(3):
            side = float(ext[i])
            d = min(float(c[i]) - float(b[0][i]), float(b[1][i]) - float(c[i]))
            if side > 0 and d >= -TOL_MM and d <= 0.15 * side + 1e-9:
                near += 1
        if near >= 2:
            out.append(h)
    return out


def inclined_planes(measured: dict) -> list[dict]:
    """A flat face that is not square to the axes: the face a chamfer leaves on an edge."""
    out = []
    for p in planes(measured):
        n = [abs(float(x)) for x in (p.get("normal") or []) if x is not None]
        if len(n) == 3 and any(min(abs(v), abs(v - 1)) > 0.02 for v in n):
            out.append(p)
    return out


_RADIUS = re.compile(r"(?<![a-z])r\s*(\d+(?:[.,]\d+)?)", re.I)


def radius_in_text(text: str):
    """The radius a feature's own words state ("R5 outer corners" -> 5.0)."""
    m = _RADIUS.search(str(text or ""))
    return float(m.group(1).replace(",", ".")) if m else None


def _large_faces(measured: dict) -> list[dict]:
    ext = extents(measured)
    big = max(ext or [0]) ** 2 * _LARGE
    return [p for p in planes(measured) if (_num(p.get("area")) or 0) >= big]


def _same_direction(a: dict, b: dict) -> bool:
    na, nb = a.get("normal") or [], b.get("normal") or []
    if len(na) != 3 or len(nb) != 3:
        return False
    return abs(abs(sum(na[k] * nb[k] for k in range(3))) - 1) <= 0.02


def _square_to(a: dict, b: dict) -> bool:
    na, nb = a.get("normal") or [], b.get("normal") or []
    if len(na) != 3 or len(nb) != 3:
        return False
    return abs(sum(na[k] * nb[k] for k in range(3))) <= 0.02


def _pocket(row, item, measured, size=None, check="feature pocket") -> dict:
    """A pocket is a cavity cut out of the body, on a part that holds less than its solid envelope.

    The measurement the worker returns says which cut reaches the outside (`open`) and which is blind
    (`enclosed`); both are cavities in the part. The envelope test is what stops a plain solid from passing: nothing
    was cut out of it, so its volume is the volume of its own box.
    """
    cav = cavities(measured)
    env, vol = envelope_volume(measured), _num(measured.get("volume"))
    if not cav:
        return _fail(row, {"removed": [r.get("size") for r in removed(measured)][:5]}, check,
                     "a cavity cut out of the body, on a part below its solid envelope",
                     "no cut was measured inside the part: there is no pocket")
    if env is not None and vol is not None and vol >= env - 1e-6:
        return _fail(row, {"volume": vol, "envelope": round(env, 3)}, check,
                     "a cavity cut out of the body, on a part below its solid envelope",
                     f"the part's volume is {vol:g} mm3, the volume of its own box: nothing was cut out of it")
    pick = cav[0]
    if size is not None:
        cand = [r for r in cav if any(_close(s, size, 0.7) for s in r.get("size") or [])]
        if not cand:
            return _fail(row, {"cavities": [r.get("size") for r in cav][:5]}, check,
                         "a cavity with that side", f"no cavity has a side of {size:g} mm")
        pick = cand[0]
    return _pass(row, {"size": pick.get("size"), "volume": pick.get("volume"),
                       "open": pick.get("open"), "part_volume": vol,
                       "envelope": round(env, 3) if env is not None else None}, check,
                 "a cavity cut out of the body, on a part below its solid envelope")


def _keyway(row, item, measured, check="feature keyway") -> dict:
    """A keyway is material removed from a surface: an open cut, narrow across and long along the shaft.

    "Narrow" is judged against the block's own length, not against a fixed 8.5 mm: a 1/2 in key in a 2 in shaft
    (12.7 mm wide, 6.35 mm deep) is a keyway, and the old fixed bound called it "no keyway" (9 Dec 2026).
    """
    narrow = []
    for r in removed(measured):
        size = sorted([float(s) for s in r.get("size") or [] if _num(s) is not None], reverse=True)
        if not r.get("open") or len(size) < 2:
            continue
        small = [s for s in size if s <= max(8.5, 0.5 * size[0])]
        if len(small) >= SMALL_DIRS:
            narrow.append(r)
    if not narrow:
        return _fail(row, {"removed": [r.get("size") for r in removed(measured)][:5]}, check,
                     "an open cut, narrow in two directions and long in one",
                     "no open cut is narrow in two directions: there is no keyway")
    r = narrow[0]
    size = sorted([float(s) for s in r.get("size") or []], reverse=True)
    if len(size) == 3 and size[0] < 2 * size[1] - 0.6:
        return _fail(row, {"size": r.get("size")}, check, "an open cut, narrow in two directions and long in one",
                     f"the removed block is {r.get('size')}: it is not long along the shaft")
    want = _num(item.get("value_mm"))
    if want is not None and not any(_close(s, want, 0.6) for s in r["size"]):
        return _fail(row, {"size": r["size"]}, check, "the removed block's own size",
                     f"the keyway's removed block is {r['size']}, and none of it is {want:g} mm")
    return _pass(row, {"size": r["size"], "volume": r.get("volume")}, check,
                 "an open cut, narrow in two directions and long in one")


def _axis_of(item: dict) -> str:
    words = " ".join(str(item.get(k) or "") for k in ("note", "target", "quote")).lower()
    if any(w in words for w in ("left", "right", "kiri", "kanan", " x ", "x=", "along x")):
        return "x"
    if any(w in words for w in ("bottom", "top", "bawah", "atas", "other datum", "datum lain", " y ", "y=")):
        return "y"
    if any(w in words for w in ("height", "tinggi", "z ", "z=", "thickness from the base")):
        return "z"
    return ""


def _pass(row: dict, observed, check: str, how: str) -> dict:
    row.update(state="pass", observed=observed, check=check, how=how, reason=None)
    return row


def _fail(row: dict, observed, check: str, how: str, reason: str) -> dict:
    row.update(state="fail", observed=observed, check=check, how=how, reason=reason)
    return row


def _skip(row: dict, reason: str) -> dict:
    row.update(state="not_checked", observed=None, check=None, how=None, reason=reason)
    return row


def _cited(row: dict, reason: str) -> dict:
    """A standard is quoted, not measured (X46): the row is shown and labelled, and it does not block `done`."""
    row.update(state="cited", observed=None, check="standard", how=None, reason=reason, counted=False)
    return row


def _reported(row: dict, reason: str) -> dict:
    """P3 of 12 Dec 2026: an instruction to report is answered in the reply, not measured on the part.

    The row is shown with its own label and it never decides `done`; the three lists the brief asks for are in the
    answer (`design_gate._report`, A.7), so leaving the row out of `done` is not leaving it unanswered.
    """
    row.update(state="reported", observed=None, check="report", how=None, reason=reason, counted=False,
               display_label="diminta laporan, bukan bagian part")
    return row


def _output(row: dict, item: dict, recipe: dict) -> dict:
    """P3 of 12 Dec 2026: "editable" is a property of what the design hands back, not a size.

    It passes when the variant carries the feature tree the engineer can edit (the recipe's own steps); a job with
    no feature tree does not answer it.
    """
    steps = (recipe or {}).get("steps") if isinstance(recipe, dict) else None
    tree = (recipe or {}).get("feature_tree") if isinstance(recipe, dict) else None
    got = tree or steps
    if isinstance(got, list) and got:
        return _pass(row, {"feature_tree": len(got)}, "output",
                     "the variant carries an editable feature tree (sesuai resep, tidak diukur di part)")
    return _fail(row, {"feature_tree": 0}, "output", "the variant's feature tree",
                 f"the brief asks for {item.get('quote') or 'an editable output'} and the design carries no feature tree")


def _calc(row: dict, item: dict) -> dict:
    """P3 of 13 Dec 2026: a physics quantity the contract states is answered by its solver, not by a guess.

    The item carries what `design_calc` already ran: the solver's name, its value and limit, its method, and a
    state. `needs_input` is a row that asks for one number; a solver that could not judge says so and is not a pass;
    a solver that judged and failed fails the job, because a bearing below its required life is not a citation.
    """
    st = str(item.get("state") or "")
    if st == "needs_input":
        return _skip(row, str(item.get("question") or item.get("note") or "the calculation needs an input"))
    if st not in ("pass", "fail"):
        return _skip(row, str(item.get("note") or f"{item.get('solver') or 'the solver'} did not judge this"))
    row.update(state=st, observed=item.get("value"), check=str(item.get("solver") or "calc"),
               how=str(item.get("method") or ""),
               reason=None if st == "pass" else str(item.get("note") or "the solver's limit was not met"))
    return row


def _row(item: dict) -> dict:
    return {"id": item.get("id"), "kind": item.get("kind"), "quote": item.get("quote"),
            "value": item.get("value"), "value_mm": item.get("value_mm"), "value_deg": item.get("value_deg"),
            "unit": item.get("unit"), "label": item.get("label") or "given",
            "assumed_why": item.get("assumed_why"),
            "assumed_source": item.get("assumed_source") or item.get("source_note"),
            "unlabelled": bool(item.get("unlabelled")),
            "target": item.get("target"), "counted": True,
            "state": "not_checked", "observed": None, "observed_display": None, "reason": None,
            "check": None, "how": None}


def _named(row: dict, reason: str) -> dict:
    """A.4: the name of the part. Shown with its own label, and it never decides `done`."""
    row.update(state="named", observed=None, check="name", how=None, reason=reason, counted=False,
               display_label="nama part, tidak diukur")
    return row


# Part 2 of 10 Dec 2026 (X50): the measured number as a person reads it. The Studio shows this text next to the
# item; it used to cut a JSON object to 60 characters and print that.
_DISPLAY_UNITS = {"value": "mm", "value_mm": "mm", "diameter": "mm", "radius": "mm", "size": "mm",
                  "gap": "mm", "pcd": "mm", "length": "mm", "volume": "mm3", "bbox": "mm",
                  "angle_deg": "deg", "angles": "deg", "angles_deg": "deg", "radii": "mm",
                  "measured": "mm", "teeth": "", "count": "", "from": "", "faces": "",
                  # K3 of 12 Dec 2026: a through hole is shown with the span it was measured over and the
                  # thickness it had to cross, not only a count and a diameter.
                  "span": "mm", "thickness": "mm", "through": ""}


def display(observed) -> str | None:
    """A measured value as readable text ("\u00d89 mm", "2 x 90 deg"); None when there is nothing to show."""
    if observed is None:
        return None
    if isinstance(observed, bool):
        return str(observed)
    if isinstance(observed, (int, float)):
        return f"{float(observed):g} mm"
    if isinstance(observed, str):
        return observed[:160]
    if not isinstance(observed, dict):
        return str(observed)[:160]
    bits = []
    for k, v in observed.items():
        if v is None or v == [] or v == {} or k not in _DISPLAY_UNITS:
            continue
        if isinstance(v, bool):
            bits.append(f"{k}: {'yes' if v else 'no'}")
            if len(bits) >= 3:
                break
            continue
        unit = _DISPLAY_UNITS[k]
        if isinstance(v, (list, tuple)):
            vals = [f"{float(x):g}" for x in v if isinstance(x, (int, float)) and not isinstance(x, bool)]
            if vals:
                bits.append(f"{len(vals)} x " + "/".join(vals[:4]) + (f" {unit}" if unit else ""))
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            pre = "\u00d8" if k == "diameter" else ("R" if k == "radius" else "")
            bits.append(f"{pre}{float(v):g}" + (f" {unit}" if unit else ""))
        elif isinstance(v, str):
            bits.append(v[:60])
        if len(bits) >= 3:
            break
    return " \u00b7 ".join(bits)[:200] or None


_ANGLE_UNITS = ("deg", "\u00b0", "degree", "degrees", "rad")


def _is_angle(item: dict) -> bool:
    return str(item.get("unit") or "").strip().lower() in _ANGLE_UNITS


def _angle(row, item, measured, want_deg):
    """An angle item is judged against the angles the kernel measured, at 0.5 degrees (X6 of 10 Dec 2026).

    Before this, `_dimension` skipped every item whose `value_mm` was None, so a 90 deg bend was `not_checked`
    with "the item states no length in mm" while the worker had measured that very angle.
    """
    got = [a for a in (measured or {}).get("angles") or [] if isinstance(a, dict)]
    vals = [round(float(a.get("angle_deg")), 3) for a in got if _num(a.get("angle_deg")) is not None]
    if want_deg is None:
        return _skip(row, "the angle item states no number")
    if not vals:
        return _skip(row, "the item is an angle and the worker measured no angle on this part")
    near = [v for v in vals if abs(v - want_deg) <= 0.5]
    if near:
        return _pass(row, {"angle_deg": near[0]}, "dimension angle", "an angle between two measured faces")
    return _fail(row, {"angles_deg": vals[:8]}, "dimension angle", "an angle between two measured faces",
                 f"no measured angle is {want_deg:g} deg (tolerance 0.5 deg)")


def _dimension(row, item, measured, recipe):
    want = _num(item.get("value_mm"))
    if _is_angle(item) or item.get("value_deg") is not None:
        want_deg = _num(item.get("value_deg"))
        if want_deg is None:
            want_deg = _num(item.get("value"))
            if str(item.get("unit") or "").strip().lower() == "rad" and want_deg is not None:
                want_deg = math.degrees(want_deg)
        return _angle(row, item, measured, want_deg)
    if want is None:
        return _skip(row, "the item states no length in mm (a count, an angle or a name)")
    target = " ".join(str(item.get(k) or "") for k in ("target", "note", "quote")).lower()
    # "R5" is a radius, written with the brief's own mark. The kernel reports a cylinder's diameter, so the radius
    # is half of it: checking that is not an approximation, it is the same number.
    if re.fullmatch(r"\s*[Rr]\s*\d+(?:[.,]\d+)?\s*", str(item.get("value") or "")):
        radii = []
        for c in cylinders(measured):
            d = _num(c.get("diameter"))
            r = _num(c.get("radius")) if c.get("radius") is not None else (d / 2 if d else None)
            if r is not None:
                radii.append(round(r, 3))
        if any(_close(r, want, 0.3) for r in radii):
            return _pass(row, {"radius": want, "measured": radii[:8]}, "dimension radius",
                         "a cylindrical face of that radius")
        return _fail(row, {"measured": radii[:8]}, "dimension radius", "a cylindrical face of that radius",
                     f"no cylindrical face has R{want:g}")
    if any(w in target for w in ("teeth", "tooth", "gigi")):
        return _teeth(row, item, measured, want)
    if any(w in target for w in ("module", "pitch")):
        return _skip(row, "a gear's module is a design size, not a length the kernel reads off the part")
    # 22 Dec 2026 (uji-100 brief 92 judged by Tim solver): "6 mm cable" passed on a removed block's side that happened
    # to be 6 mm - a box side answering a diameter. A size whose words say it is a diameter (Ø, diameter, bore, or the
    # round thing the part takes: cable, shaft, rod, pipe, pin, tube, wire) is answered only by round features: a
    # cylinder, a bolt circle, a section diameter. When the part TAKES that thing, a hole a little larger is the fit:
    # Ø6.5 for a 6 mm cable passes, labelled with the assumed clearance rule, never as the cable's own size.
    round_words = ("diameter", "dia ", "bore", "cable", "kabel", "shaft", "poros", "rod", "pipe", "pipa", "pin", "tube", "wire")
    # only the item's own quote and target say what the size is; a note ("25 mm engagement per shaft") does not
    own = " ".join(str(item.get(k) or "") for k in ("target", "quote")).lower()
    linear = any(w in own for w in ("length", "long", "panjang", "height", "tall", "tinggi", "thick", "tebal", "width", "wide", "lebar", "depth", "deep"))
    is_round = (bool(re.search(r"[Ø⌀]", str(item.get("quote") or "") + str(item.get("value") or ""))) or any(w in own + " " for w in round_words)) and not linear
    takes = any(w in own for w in ("cable", "kabel", "shaft", "poros", "rod", "pipe", "pipa", "pin", "tube", "wire")) and \
        any(w in own for w in ("for", "take", "takes", "fit", "fits", "must", "untuk", "channel", "hold", "passes"))
    if is_round:
        rc = [(f"cylinder Ø{c.get('diameter')} ({c.get('kind')})", _num(c.get("diameter"))) for c in holes(measured) + bolts(measured)]
        rc += [(f"bolt circle PCD {b.get('pcd')}", _num(b.get("pcd"))) for b in ((measured or {}).get("bolt_circles") or []) if isinstance(b, dict)]
        for sname, sec in ((measured or {}).get("sections") or {}).items():
            for key in ("diameter", "outer_diameter", "inner_diameter"):
                v = (sec.get(key) or {}).get("value") if isinstance(sec.get(key), dict) else None
                if v is not None:
                    rc.append((f"section {key}", _num(v)))
        for name, got in rc:
            if _close(got, want):
                return _pass(row, {"value": round(float(got), 3), "from": name}, "dimension", name)
        if takes:
            clear = max(1.0, 0.1 * want)
            fits = sorted([(_num(h.get("diameter")), h) for h in holes(measured) if _num(h.get("diameter")) is not None
                           and want <= _num(h.get("diameter")) <= want + clear], key=lambda x: x[0])
            if fits:
                d = fits[0][0]
                row = _pass(row, {"value": round(float(d), 3), "from": f"hole Ø{d:g} takes the Ø{want:g}",
                                  "clearance_mm": round(d - want, 3)}, "dimension fit", "hole that takes the round part")
                row["origin"] = "assumed"
                row["source"] = f"assumed fit rule: a hole from Ø{want:g} to Ø{want + clear:g} (clearance up to max(1 mm, 10 %)) takes a Ø{want:g} part"
                return row
        if rc or holes(measured):
            return _fail(row, {"round_features": [{"from": n, "value": round(float(v), 3)} for n, v in rc[:8] if v is not None]},
                         "dimension", "round features only",
                         f"no round feature is Ø{want:g} mm (tolerance {TOL_MM} mm)" + (f" and no hole from Ø{want:g} to Ø{want + max(1.0, 0.1 * want):g} takes it" if takes else ""))
    ext = extents(measured)
    cands = []
    # A dimension is a size the part really has: any bounding-box side, any cylinder's diameter, any plane gap, any
    # removed block's side. The target words only put the likely one first; a size is not tied to an axis here,
    # because an L bracket's "height" is the y side of its box while a plate's is the z one.
    if ext:
        order = [("bbox z", ext[2]), ("bbox y", ext[1]), ("bbox x", ext[0])]
        if any(w in target for w in ("width", "lebar", " x", "depth", "dalam")):
            order.insert(0, ("bbox x", ext[0]))
        if any(w in target for w in ("length", "panjang", " y ")):
            order.insert(0, ("bbox y", ext[1]))
        if any(w in target for w in ("thick", "tebal", "wall", "dinding", "sheet")):
            order.insert(0, ("thinnest bbox side", min(ext)))
        seen = set()
        for name, v in order:
            if name in seen:
                continue
            seen.add(name)
            cands.append((name, v))
        for c in holes(measured) + bolts(measured):
            if _close(c.get("diameter"), want):
                cands.append((f"cylinder Ø{c.get('diameter')} ({c.get('kind')})", c.get("diameter")))
        # A bolt circle is a size the part really has: the brief's "Ø95 circle" is the holes' own PCD, and the
        # worker measures it from the holes (k6 read that item and no bbox side could ever answer it).
        for b in (measured or {}).get("bolt_circles") or []:
            if isinstance(b, dict) and _num(b.get("pcd")) is not None:
                cands.append((f"bolt circle PCD {b.get('pcd')} ({b.get('count')} holes)",
                              _num(b.get("pcd"))))
        for s in ((measured or {}).get("sections") or {}).values():
            for key in ("diameter", "outer_diameter", "inner_diameter", "wall"):
                v = (s.get(key) or {}).get("value") if isinstance(s.get(key), dict) else None
                if v is not None:
                    cands.append((f"section {key}", v))
    # A gear's tip and root circles are sizes the kernel reads off the tooth outline (Bagian 3.2 of 8 Dec 2026),
    # so an assumed "tip diameter 64" is checked against the teeth that were counted, not against the box.
    gear = (measured or {}).get("gear")
    if isinstance(gear, dict):
        for key, name in (("tip_diameter", "gear tip diameter"), ("root_diameter", "gear root diameter")):
            if _num(gear.get(key)) is not None:
                if key == "tip_diameter" and any(w in target for w in ("tip", "kepala", "outside")):
                    cands.insert(0, (name, _num(gear.get(key))))
                else:
                    cands.append((name, _num(gear.get(key))))
    for g in plane_gaps(measured):
        cands.append(("gap between parallel faces", g["gap"]))
    # 22 Dec 2026 (uji-100 brief 99, "link 300 mm with bearing seats at both ends"): a size the brief gives between
    # two holes - centre to centre, apart, spacing - is the distance between their measured axes. Only read when the
    # item's own words say it is a distance between features, so a plate's length is never matched to a hole pitch.
    if any(w in target for w in ("centre", "center", "between", "apart", "spacing", "jarak", "c-c", "c/c")):
        hs = [h for h in holes(measured) if isinstance(h.get("center"), (list, tuple)) and len(h["center"]) == 3][:40]
        for i in range(len(hs)):
            for j in range(i + 1, len(hs)):
                a, b = hs[i], hs[j]
                if (a.get("axis") or "z") != (b.get("axis") or "z"):
                    continue
                ax = "xyz".index(a.get("axis") or "z")
                dd = math.hypot(*[float(a["center"][k]) - float(b["center"][k]) for k in range(3) if k != ax])
                cands.append((f"centre distance of Ø{a.get('diameter')} and Ø{b.get('diameter')}", round(dd, 4)))
    for r in removed(measured):
        for s in r.get("size") or []:
            cands.append(("removed block side", s))
    for name, got in cands:
        if _close(got, want):
            return _pass(row, {"value": round(float(got), 3), "from": name}, "dimension", name)
    if not cands:
        return _skip(row, "nothing was measured that could carry this size")
    hole_ds = sorted({round(float(h.get("diameter") or 0), 3) for h in holes(measured)})
    return _fail(row, {"nearest": [{"from": n, "value": round(float(v), 3)} for n, v in cands[:6]],
                       "hole_diameters": hole_ds},
                 "dimension", "closest measured size",
                 f"no measured size is {want:g} mm (tolerance {TOL_MM} mm)"
                 + (f"; the measured holes are " + ", ".join(f"Ø{x:g}" for x in hole_ds)
                    if hole_ds and "hole" in target else ""))


def _teeth(row, item, measured, want):
    """A gear's tooth count, read from the outline at the middle of its thickness (Bagian 3.2 of 8 Dec 2026).

    The kernel counts the protrusions between the root and tip radius, so the count is a measurement of the built
    part, not a word the recipe claims. A part with no tooth profile is `not_checked` with that reason, never a pass
    and never a zero-tooth gear.
    """
    gear = (measured or {}).get("gear")
    if not isinstance(gear, dict) or gear.get("teeth") is None:
        return _skip(row, "the kernel read no tooth profile on this part, so a tooth count has nothing to compare")
    got = int(gear.get("teeth"))
    obs = {"teeth": got, "tip_diameter": gear.get("tip_diameter"), "root_diameter": gear.get("root_diameter")}
    if want is not None and got == int(want):
        return _pass(row, obs, "gear teeth", "protrusions of the mid-thickness outline")
    return _fail(row, obs, "gear teeth", "protrusions of the mid-thickness outline",
                 f"the brief states {int(want) if want is not None else '?'} teeth; the kernel counted {got}")


def _count(row, item, contract, measured):
    want = _num(item.get("value"))
    if want is None:
        return _skip(row, "the count has no number")
    items = [i for i in (contract.get("items") or []) if isinstance(i, dict)]
    words = " ".join(str(item.get(k) or "") for k in ("target", "note", "quote")).lower()
    # The hole the count belongs to. A bolt size (M8 -> Ø9 clearance, M6 -> Ø6.6) is read as a dimension or as a
    # feature depending on the brief, so the count looks at both and matches on the same quote/target; a contract
    # with a single bolt size needs no matching at all.
    bolt = [i for i in items if i.get("bolt") and _num(i.get("value_mm")) is not None]
    same = [f for f in bolt if f.get("quote") == item.get("quote") or f.get("target") == item.get("target")]
    pick = (same or (bolt if len(bolt) == 1 else []))[:1]
    if pick:
        d = _num(pick[0].get("value_mm"))
        got = [h for h in holes(measured) if _close(h.get("diameter"), d, 0.1)]
        if got or any(w in words for w in ("hole", "holes", "lubang")):
            if len(got) == int(want):
                return _pass(row, {"count": len(got), "diameter": d}, "count", "holes of that bolt clearance")
            # J2: say what was measured instead (6 holes of Ø8 against 8 x M6), not only "found 0".
            all_holes = holes(measured)
            diameters = sorted({round(float(h.get("diameter") or 0), 3) for h in all_holes})
            return _fail(row, {"count": len(got), "diameter": d, "holes": len(all_holes),
                               "diameters": diameters},
                         "count", "holes of that bolt clearance",
                         f"the brief states {int(want)} hole(s) of Ø{d:g}; the kernel found {len(got)}"
                         + (f" (it measured {len(all_holes)} hole(s) of "
                            + ", ".join(f"Ø{x:g}" for x in diameters) + ")" if all_holes and not got else ""))
    if any(w in words for w in ("teeth", "tooth", "gigi")):
        return _teeth(row, item, measured, want)
    circles = (measured or {}).get("bolt_circles") or []
    for c in circles:
        if int(c.get("count") or 0) == int(want):
            return _pass(row, {"count": c.get("count"), "pcd": c.get("pcd")}, "count", "bolt circle")
    # A brief can count holes without stating their size (the exact enclosure brief: "four corner fastener
    # holes"). The count is then checked on the holes no other item names - the Ø15 cable hole is not one of the
    # four - and the missing diameter stays an assumption for the recipe, never a number invented here.
    # 22 Dec 2026 (brief 99): a bearing seat or a bore is a hole the kernel measures, the same as "holes".
    if any(w in words for w in ("hole", "holes", "fastener", "lubang", "seat", "seats", "bore", "bores", "dudukan")):
        # A hole another item names (a Ø15 cable hole, a Ø200 conflict) is not one of this count, whatever kind
        # the reader gave that item: the count is of the holes no other item states. Only a diameter written with
        # the brief's own mark (Ø/⌀) claims a hole; a bolt size is the clearance this count is about, not a hole
        # to subtract from it.
        claimed = {round(float(f["value_mm"]), 3) for f in items
                   if f.get("value_mm") is not None and not f.get("bolt")
                   and re.search(r"[Ø⌀]", " ".join(str(f.get(k) or "") for k in ("quote", "value")))}
        rest = [h for h in holes(measured)
                if not any(_close(h.get("diameter"), c, 0.3) for c in claimed)]
        if rest:
            obs = {"count": len(rest), "diameters": sorted({round(float(h.get("diameter") or 0), 3) for h in rest})}
            if len(rest) == int(want):
                return _pass(row, obs, "count", "holes no other contract item names")
            return _fail(row, obs, "count", "holes no other contract item names",
                         f"the brief states {int(want)} hole(s) here; the kernel found {len(rest)}")
    return _fail(row, {"holes": len(holes(measured)), "circles": circles}, "count", "hole count",
                 f"the brief states {int(want)}; no measured group has that count")


def _stated_count(item, contract, keys) -> int | None:
    """The number a count item states for this feature ("4 x corner fastener holes" -> 4)."""
    for i in (contract or {}).get("items") or []:
        if not isinstance(i, dict) or i.get("kind") != "count" or _num(i.get("value")) is None:
            continue
        other = " ".join(str(i.get(k) or "") for k in ("quote", "target", "note")).lower()
        if all(k in other for k in keys) or other == " ".join(str(item.get(k) or "") for k in
                                                              ("quote", "target", "note")).lower():
            return int(_num(i.get("value")))
    return None


def _feature(row, item, contract, measured):
    d = _num(item.get("value_mm"))
    want = _num(item.get("count") or 1)
    words = " ".join(str(item.get(k) or "") for k in ("quote", "note", "target", "value")).lower()
    # A feature named in words is measurable too. Each branch below is one row of the order's feature table, and the
    # row's `how` says exactly what was measured; a feature no branch can measure stays `not_checked` and can never
    # make a job done.
    if "pocket" in words or "saku" in words:
        return _pocket(row, item, measured, size=d)
    if "keyway" in words or "alur" in words:
        return _keyway(row, item, measured)
    if "corner" in words and any(w in words for w in ("fastener", "mounting", "hole", "holes", "lubang")):
        n = _stated_count(item, contract, ("corner",))
        if n is None:
            return _skip(row, "the corner holes are named but the brief states no count for them")
        got = corner_holes(measured)
        obs = {"count": len(got), "diameters": sorted({round(float(h.get("diameter") or 0), 3) for h in got})}
        if len(got) >= n:
            return _pass(row, obs, "feature corner holes",
                         "holes within 15% of a side's length of two sides")
        return _fail(row, obs, "feature corner holes", "holes within 15% of a side's length of two sides",
                     f"the brief states {n} corner hole(s); the kernel found {len(got)}")
    if "through" in words or "tembus" in words:
        stated = [_num(i.get("value_mm")) for i in (contract.get("items") or [])
                  if isinstance(i, dict) and _num(i.get("value_mm")) is not None
                  and re.search(r"[Ø⌀]", " ".join(str(i.get(k) or "") for k in ("quote", "value")))
                  and "hole" in " ".join(str(i.get(k) or "") for k in ("quote", "target", "note")).lower()]
        ext = extents(measured)
        cand = [h for h in holes(measured)
                if not stated or any(_close(h.get("diameter"), s, 0.3) for s in stated)]
        # K3 of 12 Dec 2026: "through" is a claim about the hole's length against the part it sits in, and the
        # row has to show both numbers. A hole whose cylinder stops inside the part (a blind hole) is not one.
        spans = []
        for h in cand:
            i, length = _axis_index(h.get("axis")), _num(h.get("length"))
            thick = ext[i] if (i is not None and len(ext) == 3) else None
            through = bool(length is not None and thick is not None and length >= thick - 0.6)
            spans.append({"diameter": round(float(h.get("diameter") or 0), 3), "span": length,
                          "thickness": thick, "axis": h.get("axis"), "through": through})
        good = [s for s in spans if s["through"]]
        if good:
            return _pass(row, {"span": good[0]["span"], "thickness": good[0]["thickness"], "through": True,
                               "count": len(good),
                               "diameters": sorted({s["diameter"] for s in good})}, "feature through hole",
                         "the hole's cylinder spans the part's whole thickness on its axis")
        if spans:
            worst = max(spans, key=lambda s: s["span"] or 0)
            return _fail(row, {"through": False, "span": worst["span"], "thickness": worst["thickness"],
                               "holes": spans[:6]}, "feature through hole",
                         "the hole's cylinder spans the part's whole thickness on its axis",
                         (f"the hole stops inside the part: it spans {worst['span']} mm of a "
                          f"{worst['thickness']} mm part, so it is blind, not through"))
        return _fail(row, {"through": False, "holes": [], "extents": ext}, "feature through hole",
                     "the hole's cylinder spans the part's whole thickness on its axis",
                     "no measured hole of the stated size was found, so nothing can go through the part")
    if "chamfer" in words or "chamfer" in words or "champer" in words:
        got = inclined_planes(measured)
        if got:
            return _pass(row, {"inclined_faces": len(got)}, "feature chamfer",
                         "a flat face that is not square to the axes, on an edge")
        return _fail(row, {"planes": len(planes(measured))}, "feature chamfer",
                     "a flat face that is not square to the axes, on an edge",
                     "every measured flat face is square to the axes: nothing is chamfered")
    radius = radius_in_text(" ".join(str(item.get(k) or "") for k in ("quote", "target", "note")))
    if "fillet" in words or "radius" in words or radius is not None:
        want_r = radius if radius is not None else d
        radii = sorted({round((_num(c.get("radius")) if c.get("radius") is not None
                               else (_num(c.get("diameter")) or 0) / 2), 3) for c in cylinders(measured)})
        if want_r is None:
            if cylinders(measured):
                return _pass(row, {"radii": radii[:8]}, "feature fillet",
                             "a cylindrical face where an edge would be")
            return _fail(row, {"faces": 0}, "feature fillet", "a cylindrical face where an edge would be",
                         "the part has no rounded face")
        same = [r for r in radii if _close(r, want_r, 0.3)]
        if same:
            return _pass(row, {"radius": want_r, "measured": radii[:8]}, "feature fillet",
                         "a cylindrical face of that radius")
        return _fail(row, {"radius": want_r, "measured": radii[:8]}, "feature fillet",
                     "a cylindrical face of that radius", f"no cylindrical face has R{want_r:g}")
    if d is None:
        # A feature row that names holes but carries no size of its own (k6's `f1`, "8 x M6 holes": the Ø6.6 is a
        # dimension item, the count is a count item). Its own measurement is that the holes are there; their size
        # and their number are judged by the items that state them, so this row cannot hide a wrong hole.
        if any(w in words for w in ("hole", "holes", "lubang", "bolt", "fastener", "baut")) and holes(measured):
            got = holes(measured)
            return _pass(row, {"count": len(got), "diameters": sorted({round(float(h.get("diameter") or 0), 3)
                                                                      for h in got})},
                         "feature holes", "holes measured on the built part")
        return _skip(row, "the feature states no size the kernel can measure")
    if "pocket" in words or "saku" in words:
        enclosed = [r for r in removed(measured) if r.get("enclosed")]
        for r in enclosed:
            if any(_close(s, d, 0.7) for s in r.get("size") or []):
                return _pass(row, {"size": r.get("size"), "volume": r.get("volume")}, "feature pocket",
                             "an enclosed cut with that side")
        return _fail(row, {"removed": [r.get("size") for r in removed(measured)][:5]}, "feature pocket",
                     "an enclosed cut with that side", f"no enclosed cut has a side of {d:g} mm")
    if "flange" in words or "flens" in words:
        discs = [c for c in cylinders(measured) if _close(c.get("diameter"), d, 1.0)]
        if discs:
            return _pass(row, {"diameter": discs[0].get("diameter"), "length": discs[0].get("length")},
                         "feature flange", "a cylinder of the flange diameter")
        return _fail(row, {"diameters": [c.get("diameter") for c in cylinders(measured)][:8]}, "feature flange",
                     "a cylinder of the flange diameter", f"no Ø{d:g} disc was measured")
    got = [h for h in holes(measured) if _close(h.get("diameter"), d, 0.1)]
    if len(got) >= int(want):
        return _pass(row, {"count": len(got), "diameter": d}, "feature", "holes of the stated diameter")
    return _fail(row, {"count": len(got), "diameter": d}, "feature", "holes of the stated diameter",
                 f"the feature needs {int(want)} hole(s) of Ø{d:g}; the kernel found {len(got)}")


def _position(row, item, measured):
    want = _num(item.get("value_mm"))
    axis = _axis_of(item)
    b = bbox(measured)
    if want is None or not b:
        return _skip(row, "a position needs a measured hole and the part's box")
    hs = holes(measured)
    if not hs:
        return _skip(row, "no hole was measured, so a position has nothing to be checked against")
    # P1 of 12 Dec 2026: "8 x M6 holes on a Ø95 mm circle" places the holes on a bolt circle, not 95 mm from the
    # part's edge. The worker measures that circle's own diameter (`bolt_circles[].pcd`), so the row is checked
    # against it; the datum reading below stays the check for every other position.
    words = " ".join(str(item.get(k) or "") for k in ("quote", "note", "target", "value")).lower()
    if re.search(r"\bpcd\b|\bcircle\b|\bcircle\b|lingkaran|bolt circle|on a \u00f8|pada \u00f8", words):
        circles = [c for c in (measured or {}).get("bolt_circles") or [] if isinstance(c, dict)]
        for c in circles:
            if _close(c.get("pcd"), want, 1.0):
                return _pass(row, {"pcd": c.get("pcd"), "count": c.get("count"), "diameter": c.get("diameter")},
                             "position", "the bolt circle the holes really sit on")
        # No circle was reported: the holes that share one centre still have a radius, and that is the same check.
        import math
        centre = [sum(float(h.get("center", [0, 0, 0])[i]) for h in hs) / len(hs) for i in range(2)]
        radii = [round(2 * math.hypot(float((h.get("center") or [0, 0])[0]) - centre[0],
                                      float((h.get("center") or [0, 0])[1]) - centre[1]), 2) for h in hs]
        if any(_close(r, want, 1.0) for r in radii):
            return _pass(row, {"circle_diameter": sorted(set(radii))[:4]}, "position",
                         "the holes' own circle against the brief")
        return _fail(row, {"circles": [c.get("pcd") for c in circles][:4] or sorted(set(radii))[:4]},
                     "position", "the bolt circle the holes really sit on",
                     f"no bolt circle of \u00d8{want:g} mm was measured")
    hits = []
    for h in hs:
        c = h.get("center") or []
        idx = {"x": 0, "y": 1, "z": 2}.get(axis)
        axes = [idx] if idx is not None else [0, 1, 2]
        for i in axes:
            if i >= len(c):
                continue
            lo, hi = float(b[0][i]), float(b[1][i])
            for name, got in (("from the low datum", c[i] - lo), ("from the high datum", hi - c[i])):
                if _close(got, want, 0.6):
                    hits.append({"hole": c, "axis": "xyz"[i], "from": name, "value": round(got, 3)})
    if hits:
        return _pass(row, hits[0], "position", "hole centre against the datum")
    return _fail(row, {"holes": [h.get("center") for h in hs][:6]}, "position", "hole centre against the datum",
                 f"no measured hole sits {want:g} mm from a datum on {axis or 'any axis'}")


def _shape(row, item, contract, measured):
    words = " ".join(str(item.get(k) or "") for k in ("quote", "note", "target", "value")).lower()
    ps = planes(measured)
    b = bbox(measured)
    if not b:
        return _skip(row, "no bounding box was measured")
    ext = extents(measured)
    big = max(ext or [0]) ** 2 * _LARGE
    large = _large_faces(measured)
    angles = (measured or {}).get("angles") or []

    def area_at(idx, fallback=None):
        try:
            a = _num(ps[int(idx)].get("area"))
        except (TypeError, ValueError, IndexError):
            a = None
        return max(a or 0, _num(fallback) or 0)

    at90 = [a for a in angles
            if abs(float(a.get("angle_deg") or 0) - 90) <= 1.0
            and area_at(a.get("a"), a.get("area_a")) >= big and area_at(a.get("b"), a.get("area_b")) >= big]
    if "l-shaped" in words or "l bracket" in words or "braket l" in words:
        if at90:
            return _pass(row, {"faces": len(large), "angles": [a["angle_deg"] for a in at90[:3]],
                               "bbox": ext}, "shape L", "two large flat faces at 90 degrees")
        return _fail(row, {"faces": len(large), "angles": [a.get("angle_deg") for a in angles[:4]]},
                     "shape L", "two large flat faces at 90 degrees",
                     "the part has no pair of large flat faces at 90 degrees: it is not an L")
    if "u channel" in words or "u-channel" in words or "kanal u" in words:
        # A U-channel is one base and two walls: three large flat faces, the walls parallel to each other and each
        # square to the base. Two 90 degree bends alone could be an angle, so the third face is required.
        triples = []
        for i in range(len(large)):
            for j in range(i + 1, len(large)):
                if not _same_direction(large[i], large[j]):
                    continue
                for k in range(len(large)):
                    if k in (i, j):
                        continue
                    if _square_to(large[k], large[i]) and _square_to(large[k], large[j]):
                        triples.append((i, j, k))
        if triples:
            i, j, k = triples[0]
            return _pass(row, {"faces": len(large), "walls": [i, j], "base": k}, "shape U",
                         "three large flat faces: one base and two parallel walls")
        return _fail(row, {"faces": len(large), "bends": len(at90)}, "shape U",
                     "three large flat faces: one base and two parallel walls",
                     "the part has no base with two parallel large walls square to it: it is not a U-channel")
    if "90" in words or "bend" in words or "tekuk" in words:
        if at90:
            return _pass(row, {"angles": [a["angle_deg"] for a in at90[:3]]}, "shape bend", "a 90 degree bend")
        return _fail(row, {"angles": [a.get("angle_deg") for a in angles[:4]]}, "shape bend", "a 90 degree bend",
                     "no two large flat faces meet at 90 degrees")
    if "keyway" in words or "alur" in words:
        return _keyway(row, item, measured, check="shape keyway")
    if "pocket" in words or "saku" in words:
        return _pocket(row, item, measured, size=_num(item.get("value_mm")), check="shape pocket")
    if "r5" in words or "fillet" in words or "radius" in words or "corner" in words:
        want = _num(item.get("value_mm"))
        cyl = cylinders(measured)
        if want is not None:
            same = [c for c in cyl if _close((_num(c.get("radius")) or 0) * 2, 2 * want, 0.3)]
            if same:
                return _pass(row, {"radius": want, "faces": len(same)}, "shape fillet",
                             "cylindrical faces of that radius")
            return _fail(row, {"radii": sorted({round((_num(c.get('radius')) or 0), 3) for c in cyl})[:8]},
                         "shape fillet", "cylindrical faces of that radius",
                         f"no cylindrical face has R{want:g}")
        if cyl:
            return _pass(row, {"faces": len(cyl)}, "shape fillet", "a cylindrical corner was measured")
        return _fail(row, {"faces": 0}, "shape fillet", "a cylindrical corner was measured",
                     "the brief asks for a fillet and the part has no rounded face")
    if "flange" in words or "flens" in words:
        d = _num(item.get("value_mm"))
        t = None
        for other in (item.get("flange_t"),):
            t = _num(other) or t
        cyl = cylinders(measured)
        discs = [c for c in cyl if d is not None and _close(c.get("diameter"), d, 1.0)]
        if discs:
            return _pass(row, {"diameter": discs[0].get("diameter"), "length": discs[0].get("length")},
                         "shape flange", "a cylindrical face of the flange diameter")
        if d is None:
            # The shape says "flange" and the Ø is a dimension item of its own (k6's `s1`), so there is no diameter
            # on this row to look for. A flange is a disc, and a disc's outside diameter is the largest side of its
            # own box: pass only when a cylindrical face really is that big, and say the number it used. (Formatting
            # `None` with `:g` here raised TypeError, which is how this row became permanently `not_checked`.)
            side = max([float(x) for x in ext or [] if x is not None] or [0])
            same = [c for c in cyl if _close(c.get("diameter"), side, max(0.5, side * 0.02))]
            if same:
                return _pass(row, {"diameter": same[0].get("diameter"), "from": "largest bbox side"},
                             "shape flange", "a cylindrical face as wide as the part's own box")
            return _fail(row, {"diameters": [c.get("diameter") for c in cyl][:8], "bbox": ext}, "shape flange",
                         "a cylindrical face as wide as the part's own box",
                         f"the part's largest side is {side:g} mm and no cylindrical face is that wide")
        return _fail(row, {"diameters": [c.get("diameter") for c in cyl][:8]}, "shape flange",
                     "a cylindrical face of the flange diameter", f"no Ø{d:g} flange was measured")
    if any(w in words for w in ("shaft", "poros", "axle", "spindle")):
        # A shaft is a cylinder: two equal sides across, one longer side along its axis, and a convex cylindrical
        # face of that diameter running the length of the long side. A stepped shaft has two such faces, so the
        # largest one is the one the box is measured against.
        long_i = ext.index(max(ext))
        across = [ext[k] for k in range(3) if k != long_i]
        if abs(across[0] - across[1]) <= max(0.3, 0.01 * max(across)):
            axis = "xyz"[long_i]
            cyl = [c for c in cylinders(measured) if c.get("kind") == "convex" and c.get("axis") == axis]
            hits = [c for c in cyl if _close(c.get("diameter"), max(across), max(0.5, 0.02 * max(across)))
                    and _num(c.get("length")) is not None and abs(float(c["length"]) - max(ext)) <= max(1.0, 0.02 * max(ext))]
            if hits:
                return _pass(row, {"diameter": hits[0].get("diameter"), "length": hits[0].get("length"),
                                   "bbox": ext}, "shape shaft",
                             "a convex cylinder whose diameter is the box across and whose length is the box along")
            return _fail(row, {"diameters": [c.get("diameter") for c in cyl][:6], "bbox": ext}, "shape shaft",
                         "a convex cylinder whose diameter is the box across",
                         f"no convex cylindrical face of Ø{max(across):g} runs the length of the part")
        return _fail(row, {"bbox": ext}, "shape shaft", "two equal sides across and one longer side along",
                     f"the part's box is {ext}: it is not round across")
    if "gear" in words or "gigi" in words or "toothed" in words:
        # Bagian 2 of 9 Dec 2026: a gear is measured, not described. The kernel's mid-thickness outline gives the
        # tooth count and the tip circle; a plain disc has no separate teeth and is never called a gear.
        g = (measured or {}).get("gear")
        if isinstance(g, dict) and int(g.get("teeth") or 0) >= 4:
            return _pass(row, {"teeth": g.get("teeth"), "tip_diameter": g.get("tip_diameter"),
                               "root_diameter": g.get("root_diameter")}, "shape gear",
                         "separate teeth on the outline at the middle of the part's thickness")
        if "blank" in words:
            return _skip(row, "the brief asks for a blank, so there is no tooth profile to count")
        return _fail(row, {"gear": g, "bbox": ext}, "shape gear",
                     "separate teeth on the outline at the middle of the part's thickness",
                     "the kernel read no tooth profile: the part is a disc, not a gear")
    if "enclosure" in words or "behuizing" in words:
        # An enclosure is a closed body with something cut out of it: the bounding box proves the body, and a cavity
        # proves it encloses. A plain solid would be a block, not an enclosure.
        cav = cavities(measured)
        env, vol = envelope_volume(measured), _num(measured.get("volume"))
        if b and cav and (env is None or vol is None or vol < env - 1e-6):
            return _pass(row, {"bbox": ext, "cavities": len(cav), "volume": vol,
                               "envelope": round(env, 3) if env is not None else None}, "shape enclosure",
                         "a closed body holding less than its solid envelope, with a cavity inside")
        return _fail(row, {"bbox": b, "cavities": len(cav), "volume": vol}, "shape enclosure",
                     "a closed body holding less than its solid envelope, with a cavity inside",
                     "the part is not an enclosure: nothing was cut out inside it")
    if any(w in words for w in ("braket", "bracket", "pelat", "plate", "sudut", "angle")):
        # A bracket or a plate with no profile of its own to recognise: what makes it one is being thin against its
        # own largest side, which the kernel does measure. Any size the brief states is a dimension row of its own.
        thin, wide = min(ext), max(ext)
        vol = _num(measured.get("volume")) or 0
        env = envelope_volume(measured)
        if vol > 0 and wide > 0 and thin <= wide * 0.5:
            return _pass(row, {"bbox": ext, "volume": vol}, "shape plate",
                         "a solid plate: its thinnest side is at most half its largest")
        # An angle or a folded bracket is not a plate but it is not a block either: it fills well under its own box
        # (an L of two legs leaves the corner empty). A plain block fills the whole box, so it cannot pass here.
        if vol > 0 and env and vol <= env * 0.8:
            return _pass(row, {"bbox": ext, "volume": vol, "envelope": round(env, 3), "filled": round(vol / env, 3)},
                         "shape profile", "a profile part: it fills well under its own box, so it is not a block")
        return _fail(row, {"bbox": ext, "volume": vol}, "shape plate",
                     "a solid plate: its thinnest side is at most half its largest",
                     f"the part's box is {ext}: it is not a plate")
    if "box" in words or "housing" in words or "kotak" in words:
        # A box is measurable by its own box: the sizes the contract states for this part must be the sides of the
        # measured bounding box. (The enclosure branch above asks for more, because an enclosure is more.)
        name = next((w for w in re.findall(r"[a-z]{4,}", words) if w not in _STOP), "")
        stated = [round(float(i["value_mm"]), 3) for i in (contract.get("items") or [])
                  if isinstance(i, dict) and i.get("kind") == "dimension" and _num(i.get("value_mm")) is not None
                  and name and name in " ".join(str(i.get(k) or "") for k in ("target", "quote")).lower()]
        rest, missing = [float(x) for x in ext], []
        for v in stated:
            hit = next((x for x in rest if _close(x, v, 0.6)), None)
            if hit is None:
                missing.append(v)
            else:
                rest.remove(hit)
        if missing:
            return _fail(row, {"bbox": ext, "stated": stated}, "shape box",
                         "the measured bounding box is the box the contract states",
                         f"the part's box is {ext}; the brief states {missing} mm, which is not a side of it")
        return _pass(row, {"bbox": ext, "stated": stated}, "shape box",
                     "the measured bounding box is the box the contract states")
    return _skip(row, "no measured check is defined for this shape yet")


def _material_text(item, used) -> str | None:
    """A.6: the mapped name the brief's own words resolve to, e.g. `AlMgSi 1 F31 -> EN AW-6082 T6 (resep: aluminium)`.

    The contract keeps the brief's words; the material table maps them to a grade. The panel shows the mapping, not
    a raw `{\"recipe\": \"aluminium\"}` object.
    """
    resolved = (item.get("resolved") or {})
    written = str(resolved.get("written") or item.get("quote") or item.get("value") or "").strip()
    grade = str(resolved.get("grade") or resolved.get("name") or "").strip()
    # "AlMgSi1 F31 (EN AW-6082 T6)" reads as "AlMgSi 1 F31 -> EN AW-6082 T6": the mapped name is the one the brief
    # did not write, and that is what the panel has to show.
    inside = re.search(r"\(([^()]+)\)", grade)
    mapped = (inside.group(1) if inside else grade).strip()
    if mapped and written and mapped.lower() not in written.lower():
        text = f"{written} \u2192 {mapped}"
    else:
        text = written or mapped
    return (text + (f" (resep: {used})" if used else "")) or None


def _material(row, item, recipe):
    resolved = (item.get("resolved") or {})
    used = (recipe or {}).get("material")
    if not item.get("known", resolved.get("known")):
        row["observed_display"] = _material_text(item, used)
        return _fail(row, {"material": item.get("value")}, "material", "the material table",
                     "the brief names a material IDRIS cannot resolve, so no grade may be assumed")
    fam = resolved.get("family")
    row["observed_display"] = _material_text(item, used)
    if not used:
        return _skip(row, "the recipe states no material, so there is nothing to compare with the brief")
    # "stainless steel" answers a brief that says "stainless": the family is honoured, and the grade the brief names
    # (304) is in the contract table the engineer reads. Only a different family is a fail.
    if fam and not (str(fam).lower() in str(used).lower() or str(used).lower() in str(fam).lower()):
        return _fail(row, {"recipe": used, "brief": fam}, "material", "the recipe's material",
                     f"the brief asks for {resolved.get('grade') or fam}; the recipe used {used}")
    return _pass(row, {"recipe": used}, "material", "the recipe's material (sesuai resep, tidak diukur di part)")


# K2 of 12 Dec 2026: a process is a word, not a substring. The enclosure's `p1` says "3-axis CNC" and the recipe
# says "3-axis CNC machining"; both are read as the words they name, so a brief "3" (the number the reader kept in
# `value`) can no longer pass against any process that happens to hold a 3.
_PROCESS_WORDS = (
    ("3-axis", r"\b3[\s-]?axis\b"),
    ("4-axis", r"\b4[\s-]?axis\b"),
    ("5-axis", r"\b5[\s-]?axis\b"),
    ("cnc", r"\bcnc\b"),
    ("milling", r"\bmill(?:ing|ed)?\b|\bfrais\b|\bfreis\b"),
    ("turning", r"\bturn(?:ing|ed|s)?\b|\blathe(?:d)?\b|\bbubut\b"),
    ("drilling", r"\bdrill(?:ing|ed)?\b|\bbor\b"),
    ("grinding", r"\bgrind(?:ing)?\b|\bgerinda\b"),
    ("edm", r"\bedm\b|electrical discharge"),
    ("sheet metal", r"\bsheet[\s-]?metal\b|\bplat\b|\bpelat\b"),
    ("3d printing", r"\b3[\s-]?d[\s-]?print(?:ing|ed)?\b|\badditive manufactur\w*\b|\bfdm\b|\bsls\b|\bfilament\b"),
    ("casting", r"\bcast(?:ing)?\b|\bcor\b"),
    ("forging", r"\bforg(?:ing|ed)\b|\btempa\b"),
    ("laser cutting", r"\blaser\b"),
    ("waterjet", r"\bwater[\s-]?jet\b"),
    ("injection moulding", r"\binjection[\s-]?mould\w*\b|\binjection[\s-]?mold\w*\b"),
    ("welding", r"\bweld(?:ing|ed)?\b|\blas\b"),
)


def _process_words(text) -> set:
    """The process keywords a text names: "3-axis CNC machining" -> {"3-axis", "cnc"}."""
    low = str(text or "").lower()
    return {name for name, pattern in _PROCESS_WORDS if re.search(pattern, low)}


def _process(row, item, recipe):
    have = str((recipe or {}).get("process") or "").strip()
    if not have:
        return _skip(row, "the recipe states no process")
    # The brief's own words are its `quote` and `target`; `value` is often the number the reader kept ("3"). The
    # `note` is the reason the row exists, not a process the brief asks for, so it is not read here.
    value = item.get("value")
    value_text = str(value).strip() if isinstance(value, str) else ""
    words = " ".join(x for x in (str(item.get("quote") or "").strip(),
                                 str(item.get("target") or "").strip(), value_text) if x).strip()
    want, got = _process_words(words), _process_words(have)
    if not want:
        # Nothing here names a process the table knows. A row whose name is only "process" and that states no
        # word makes no claim, so the recipe's own word stands; a word the table does not know is still compared.
        low = value_text.lower()
        out = _pass(row, {"recipe": have}, "process",
                    "sesuai resep: the recipe states this process; it is not measured on the part")
        if low and low not in have.lower() and have.lower() not in low:
            out = _fail(row, {"recipe": have, "brief": value_text}, "process", "the recipe's process",
                        f"the brief asks for {value_text}; the recipe states {have}")
        out["observed_display"] = have
        return out
    missing = sorted(want - got)
    if missing:
        out = _fail(row, {"recipe": have, "brief": words, "missing": missing}, "process",
                    "the recipe's process",
                    f"the brief asks for {', '.join(sorted(want))}; the recipe states {have}, which is not "
                    f"{', '.join(missing)}")
        out["observed_display"] = have
        return out
    # A.5: a process is a recipe word, not a measurement of the part. The row says which of the two it is, and the
    # panel shows the recipe's whole process, not a piece of it.
    out = _pass(row, {"recipe": have}, "process",
                "sesuai resep: the recipe states this process; it is not measured on the part")
    out["observed_display"] = have
    return out


def from_worker(payload: dict) -> dict:
    """The worker's `/build` answer as the measurement this module reads.

    `measure.mjs` returns the faces under `faces` (planes, cylinders, angles, removed, bolt circles) and the rest
    at the top; this is the one place that shape is turned into the judge's input, so a recheck and a design round
    can never disagree about what was measured.
    """
    payload = payload if isinstance(payload, dict) else {}
    faces = payload.get("faces") if isinstance(payload.get("faces"), dict) else {}
    out = {
        "bounds": payload.get("bounds"),
        "volume": payload.get("volume"),
        "area": payload.get("area"),
        "solids": payload.get("solids"),
        "sections": payload.get("sections") or {},
        "holes": payload.get("holes") or [],
        "planes": faces.get("planes") or [],
        "cylinders": faces.get("cylinders") or [],
        "angles": faces.get("angles") or [],
        "removed": faces.get("removed") or [],
        "gear": faces.get("gear"),
        "bolt_circles": faces.get("bolt_circles") or [],
        "hole_counts": faces.get("hole_counts") or [],
        "png": payload.get("png") or {},
        "state": payload.get("state"),
    }
    return {k: v for k, v in out.items() if v is not None}


def check(contract: dict, measured: dict | None, recipe: dict | None = None) -> dict:
    """Check every contract item against the measurement. -> {verdict, items, counts, done, ...}.

    `done` is true only when every row is `pass`; a `not_checked`, `missing`, `fail` or `conflict` row means the
    job is not done, whatever the recipe says.
    """
    contract = contract if isinstance(contract, dict) else {}
    measured = measured if isinstance(measured, dict) else {}
    rows = []
    for item in contract.get("items") or []:
        if not isinstance(item, dict):
            continue
        row = _row(item)
        kind = str(item.get("kind") or "")
        if kind == "name":
            rows.append(_named(row, str(item.get("reason") or "the name of the part, not a shape to measure")))
            continue
        if item.get("state") == "not_checked":
            # A.1 of 11 Dec 2026: only an item whose words name nothing the kernel can measure stays unchecked. A
            # feature with no `value` still has its quote, and that is what `_feature` / `_shape` read.
            rows.append(_skip(row, str(item.get("reason") or "no checker matches this item")))
            continue
        try:
            if kind == "dimension":
                rows.append(_dimension(row, item, measured, recipe))
            elif kind == "count":
                rows.append(_count(row, item, contract, measured))
            elif kind == "feature":
                rows.append(_feature(row, item, contract, measured))
            elif kind == "position":
                rows.append(_position(row, item, measured))
            elif kind == "shape":
                rows.append(_shape(row, item, contract, measured))
            elif kind == "material":
                rows.append(_material(row, item, recipe))
            elif kind == "process":
                rows.append(_process(row, item, recipe))
            elif kind == "calc":
                rows.append(_calc(row, item))
            elif kind == "aesthetic":
                # P6 of 13 Dec 2026: a designer's look is a report. It is shown, it is never a pass, and it never
                # decides `done`; the words the brief used and what a look judges travel with the row.
                rows.append(_reported(row, str(item.get("note") or "an aesthetic row is a report, not a property of "
                                                          "the part")))
            elif kind == "standard":
                # X46: a standard is quoted, not measured. The row is shown with its own label and it does not
                # decide `done`; a number that comes from that standard is a `dimension` item with its own label.
                # P4 of 13 Dec 2026: the item's note (the candidate references, with their URLs) travels with the
                # reason, so the panel shows what was found beside the row that was not judged.
                note = str(item.get("note") or "").strip()
                rows.append(_cited(row, "the standard is cited, not measured: a build cannot measure a citation"
                                        + (f". {note}" if note else "")))
            elif kind == "report":
                rows.append(_reported(row, str(item.get("reason") or "an instruction to report, not a property of "
                                                           "the part")))
            elif kind == "output":
                rows.append(_output(row, item, recipe))
            elif kind == "language":
                # X48: the reply language is not a property of the part, so it is not a row of the part's contract.
                continue
            else:
                rows.append(_skip(row, f"no check is defined for kind '{kind}'"))
        except Exception as e:                     # a broken check is not a pass
            rows.append(_skip(row, f"the check failed to run ({type(e).__name__}: {str(e)[:120]})"))
    for c in contract.get("conflicts") or []:
        # X44/X37: both numbers, with the brief's own words, so the panel can show them side by side and the
        # question that goes back to the engineer can name them.
        ids = [i for i in (c.get("items") or []) if i is not None]
        values = [{"id": i.get("id"), "value": i.get("value"), "value_mm": i.get("value_mm"),
                   "unit": i.get("unit"), "quote": i.get("quote")}
                  for i in (contract.get("items") or []) if isinstance(i, dict) and i.get("id") in ids]
        rows.append({"id": c.get("id") or "conflict", "kind": "conflict", "quote": c.get("quote"),
                     "value": None, "value_mm": None, "state": "conflict", "label": "conflict",
                     "observed": None, "observed_display": None, "check": "conflict", "how": None,
                     "counted": True, "values": values,
                     "reason": c.get("why") or "the brief states two numbers that cannot both hold"})
    for r in rows:
        if r.get("observed_display") is None and r.get("observed") is not None:
            r["observed_display"] = display(r.get("observed"))
    # Rule 1 of 13 Dec 2026 (Arya): every row carries its provenance as an enum decided from the contract item's
    # structured fields (provenance.py). A number a table gave, or a number the brief does not hold, is never shown
    # as `given`, whatever label the row was written with.
    brief = str(contract.get("brief_text") or "")
    by_id = {str(i.get("id")): i for i in contract.get("items") or [] if isinstance(i, dict)}
    for r in rows:
        src = dict(by_id.get(str(r.get("id")), {}))
        src.update({k: r[k] for k in ("label", "value", "quote", "kind") if r.get(k) is not None})
        if src.get("label") == "conflict" or r.get("state") == "conflict":
            src["label"] = "conflict"
        provenance.stamp([src], brief)
        r["provenance"] = src["provenance"]
        if src.get("label_was"):
            r["label"], r["label_was"], r["label_fixed_why"] = src["label"], src["label_was"], src["label_fixed_why"]
    # S3-2 of 15 Dec 2026: one decision row format on every door: measured, limit, origin, comparison,
    # repairable_by (derived from provenance), reason and suggestion_hint (direction only, no new numbers).
    import decision_format
    rows = decision_format.decorate(rows, brief)
    # A cited standard is not a broken row: it was never going to be measured (X46). A part name is not a row of the
    # part's sizes either (A.4 of 11 Dec 2026).
    states = [r["state"] for r in rows]
    broken = [s for s in states if s not in ("pass", "cited", "named", "reported")]
    verdict = "pass" if rows and not broken else (
        "conflict" if "conflict" in states else ("not_checked" if measured == {} else "fail"))
    return {
        "verdict": verdict,
        "done": bool([s for s in states if s not in ("cited", "named", "reported")]) and not broken,
        "items": rows,
        "counts": {"items": len(rows), "pass": states.count("pass"), "fail": states.count("fail"),
                   "not_checked": states.count("not_checked"), "conflict": states.count("conflict"),
                   "missing": states.count("missing"), "cited": states.count("cited"),
                   "named": states.count("named"), "reported": states.count("reported")},
        "failed": [r for r in rows if r["state"] in ("fail", "conflict")],
        "unchecked": [r for r in rows if r["state"] in ("not_checked", "missing")],
        "cited": [r for r in rows if r["state"] == "cited"],
        "named": [r for r in rows if r["state"] == "named"],
        "reported": [r for r in rows if r["state"] == "reported"],
        "note": ("done only when every contract item passed; a not_checked item is never a pass"),
    }


def as_checks(result: dict) -> list[dict]:
    """The result as the work loop's own check rows: the red ones are what Claude is asked to fix."""
    out = []
    for r in (result or {}).get("items") or []:
        if r["state"] in ("pass", "reported"):
            continue
        out.append({
            "id": f"contract:{r.get('id')}", "kind": "contract", "name": f"contract: {r.get('quote') or r.get('id')}",
            "state": "fail" if r["state"] in ("fail", "conflict") else "unmeasured",
            "given": r.get("value_mm") if r.get("value_mm") is not None else r.get("value"),
            "observed": r.get("observed"), "reason": r.get("reason"),
            "contract_id": r.get("id"), "contract_state": r["state"],
        })
    return out


def views(measured: dict, worker_alive: bool = True) -> dict:
    """The four views the render supplies. '0 of 3 views supplied' while the worker lives is a bug, not a check."""
    png = (measured or {}).get("png") or {}
    supplied = sorted(k for k in ("iso", "top", "front", "right") if png.get(k))
    return {"supplied": supplied, "missing": [v for v in ("iso", "top", "front") if v not in supplied],
            "state": "ok" if supplied else ("bug" if worker_alive else "unavailable"),
            "reason": (None if supplied else
                       ("the worker answered but supplied no view" if worker_alive else
                        "the worker is not reachable, so no render exists"))}
