"""P2 (13 Dec 2026): the standard tables reach the contract.

Before this module the tables existed and nothing used them: `catalog.fastener("M6")` knew the ISO 4762 head, the
ISO 4032 nut and the ISO 7089 washer, `iso286.limits(20, "H7")` knew the fit, and `catalog.BEARINGS` knew a 6204 --
but a brief that said "lubang tap M6" or "dudukan bearing 6204" came back with no such row. Here the words in the
brief become **contract items**, labelled `assumed` with the table they came from, so a reviewer can open the
standard and check the number and the judge measures the part against it.

Two kinds are used, and the difference is the point:

* `dimension` -- a size the part must have, so it is measured: the tap drill of a tapped hole (ISO 2306) is the
  diameter the hole is drilled at, and a hole that is not that diameter fails.
* `standard` -- a table value that is quoted, not measured (a screw head, a nut, a washer, a bearing's boundary
  dimensions, an O-ring cord, an ISO 286 fit, an ISO 2768 note). The contract shows it with the table it came from;
  a build cannot measure a citation, so the row never claims the part meets it.

Nothing is invented: a table cell that is empty stays empty and the row says so.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from physics import catalog, iso2768, iso286

_THREAD_WORDS = ("tap", "tapped", "thread", "threaded", "ulir", "drat", "bor", "drill")
_BOLT_WORDS = ("bolt", "screw", "baut", "skrup", "sekrup", "shcs", "iso 4762")
_BEARING_WORDS = ("bearing", "bantalan", "laher")
_ORING_WORDS = ("o-ring", "o ring", "oring", "seal", "segel")

_METRIC_SIZE = re.compile(r"(?<![\w.])m(\d{1,2}(?:\.\d)?)(?![\w.])", re.I)
_FIT = re.compile(r"(?:Ø|ø|d)?\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:mm)?\s*(H7|H8|h6|h7|k6|k5|m6|m5|N7)(?![\w])")
_ISO2768 = re.compile(r"iso\s*2768(?:\s*[-–]\s*([a-z]{1,2}))?", re.I)
_ORING = re.compile(r"o[\s-]?ring[^\d]{0,12}(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:x|×|\*)\s*(\d{1,2}(?:[.,]\d{1,2})?)",
                    re.I)


def _text(brief) -> str:
    return " " + " ".join(str(brief or "").lower().split()) + " "


def _raw(brief) -> str:
    """The brief with its case kept: in ISO 286 the letter's case is the meaning (H is a hole, h is a shaft)."""
    return " " + " ".join(str(brief or "").split()) + " "


def _has(text: str, words) -> bool:
    return any(re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text) for w in words)


def _item(cid: str, name: str, value, unit: str, *, kind: str, note=None, quote=None, source=None, extra=None) -> dict:
    """One table value -> one contract item. `label: assumed` is the point: the brief did not give this, the table
    did, and `assumed_source` is the table it came from."""
    out = {"id": f"std:{cid}", "kind": kind, "quote": quote or name, "value": value,
           "value_mm": value if unit == "mm" else None, "unit": unit, "target": f"standard: {cid}",
           "note": note, "source": "standard", "label": "assumed",
           "assumed_why": note, "assumed_source": source, "unlabelled": False}
    if extra:
        out.update(extra)
    return out


def threads(brief) -> list[dict]:
    """`lubang tap M6` -> the ISO 261 pitch and the ISO 2306 tap drill, as the diameter the hole is drilled at."""
    t = _text(brief)
    if not _has(t, _THREAD_WORDS):
        return []
    out = []
    for m in _METRIC_SIZE.finditer(t):
        f = catalog.fastener("M" + m.group(1))
        if not f:
            continue
        out.append(_item(
            f"thread_{f['size'].lower()}", f"{f['size']} tapped hole: tap drill (ISO 2306)", f["tap_drill"], "mm",
            kind="dimension", quote=f"{f['size']} thread", source=catalog.SOURCES["pitch_tap"],
            note=(f"{f['size']} coarse pitch {f['pitch']:g} mm (ISO 261), so the tap drill is "
                  f"{f['tap_drill']:g} mm (ISO 2306: nominal minus pitch); a hole that is not {f['tap_drill']:g} mm "
                  f"is not drilled for this tap"),
            extra={"thread_size": f["size"], "pitch_mm": f["pitch"], "tap_drill_mm": f["tap_drill"],
                   "standard": "ISO 261 / ISO 2306"}))
    return out


def fasteners(brief) -> list[dict]:
    """`baut M6` -> ISO 4762 head, ISO 4032 nut, ISO 7089 washer, each with the table it came from."""
    t = _text(brief)
    if not _has(t, _BOLT_WORDS):
        return []
    out = []
    for m in _METRIC_SIZE.finditer(t):
        f = catalog.fastener("M" + m.group(1))
        if not f:
            continue
        size = f["size"].lower()
        head, nut, was = f.get("socket_head") or {}, f.get("nut") or {}, f.get("washer") or {}
        if head:
            out.append(_item(
                f"bolt_head_{size}", f"{f['size']} socket head cap screw (ISO 4762)", head.get("dk"), "mm",
                kind="standard", quote=f"{f['size']} bolt", source=catalog.SOURCES.get("shcs"),
                note=(f"ISO 4762 head: dk {head.get('dk'):g} mm max, k {head.get('k'):g} mm, hex key "
                      f"{head.get('s'):g} mm"),
                extra={"dk_mm": head.get("dk"), "k_mm": head.get("k"), "s_mm": head.get("s"),
                       "standard": "ISO 4762"}))
        if nut:
            out.append(_item(
                f"nut_{size}", f"{f['size']} hex nut (ISO 4032)", nut.get("m"), "mm", kind="standard",
                quote=f"{f['size']} nut", source=catalog.SOURCES.get("nut"),
                note=f"ISO 4032: m {nut.get('m'):g} mm, s {nut.get('s'):g} mm",
                extra={"m_mm": nut.get("m"), "s_mm": nut.get("s"), "standard": "ISO 4032"}))
        if was:
            out.append(_item(
                f"washer_{size}", f"{f['size']} plain washer (ISO 7089)", was.get("h"), "mm", kind="standard",
                quote=f"{f['size']} washer", source=catalog.SOURCES.get("washer"),
                note=(f"ISO 7089: d1 {was.get('d1'):g} mm, d2 {was.get('d2'):g} mm, h {was.get('h'):g} mm"),
                extra={"d1_mm": was.get("d1"), "d2_mm": was.get("d2"), "h_mm": was.get("h"),
                       "standard": "ISO 7089"}))
    return out


def fits(brief) -> list[dict]:
    """`Ø20 H7` -> the ISO 286 limits as a range, written for the drawing and never claimed as measured."""
    t = _raw(brief)
    out, seen = [], set()
    for m in _FIT.finditer(t):
        d = float(m.group(1).replace(",", "."))
        fit = m.group(2)
        if (d, fit) in seen:
            continue
        seen.add((d, fit))
        try:
            hi, lo = iso286.limits(d, fit)
        except (ValueError, KeyError):
            continue
        out.append(_item(
            f"fit_{d:g}_{fit.lower()}", f"fit {iso286.label(d, fit)}", None, "mm", kind="standard",
            quote=m.group(0).strip(),
            source="ISO 286-1/-2: limits and fits (the table in physics/iso286.py)",
            note=(f"ISO 286 limits for {iso286.label(d, fit)}: +{hi * 1000:g} / {lo * 1000:+g} µm, i.e. "
                  f"{d + lo:g}..{d + hi:g} mm. A tolerance cannot be measured from a nominal model; it is written "
                  f"for the drawing, and the judge measures the nominal diameter only"),
            extra={"nominal_mm": d, "upper_dev_mm": hi, "lower_dev_mm": lo, "max_mm": round(d + hi, 6),
                   "min_mm": round(d + lo, 6), "standard": "ISO 286-1/-2"}))
    return out


def general_tolerance(brief) -> list[dict]:
    """`ISO 2768-m` -> the general tolerance note a drawing needs, for the sizes the brief names."""
    t = _text(brief)
    m = _ISO2768.search(t)
    if not m:
        return []
    cls = (m.group(1) or "m").lower()
    sizes = [float(x.replace(",", ".")) for x in re.findall(r"(?<![\w.])(\d{1,4}(?:[.,]\d{1,2})?)(?![\w.])", t)]
    sizes = [s for s in sizes if 0.5 <= s <= 4000][:12] or [30.0]
    try:
        text = iso2768.note(sizes, cls)
    except (KeyError, IndexError):
        return []
    return [_item(f"iso2768_{cls}", f"general tolerances ISO 2768-{cls}", None, "mm", kind="standard",
                  quote=m.group(0), source="ISO 2768-1:1989, general tolerances (the table in physics/iso2768.py)",
                  note=text, extra={"note_text": text, "class": cls, "standard": "ISO 2768-1"})]


def bearings(brief) -> list[dict]:
    """`dudukan bearing 6204` -> the ISO 15 boundary dimensions d / D / B from the table."""
    t = _text(brief)
    if not _has(t, _BEARING_WORDS):
        return []
    out = []
    for code in re.findall(r"(?<![\w.])(\d{4})(?![\w.])", t):
        row = catalog.BEARINGS.get(code)
        if not row:
            continue
        d, D, B, _C, _C0, src, ok = row
        out.append(_item(
            f"bearing_{code}", f"bearing {code}: boundary dimensions", d, "mm", kind="standard",
            quote=f"bearing {code}",
            source=src or "ISO 15:2017, rolling bearings -- radial bearings -- boundary dimensions",
            note=(f"{code}: bore {d:g} mm, outside diameter {D:g} mm, width {B:g} mm"
                  + ("" if ok else "; the boundary dimensions are ISO 15, the load ratings are not held")),
            extra={"bore_mm": d, "od_mm": D, "width_mm": B, "standard": "ISO 15:2017",
                   "ratings_known": bool(ok)}))
    return out


def o_rings(brief) -> list[dict]:
    """`O-ring 20 x 2,5` -> the ISO 3601-1 cord size the table holds nearest to it."""
    t = _text(brief)
    if not _has(t, _ORING_WORDS):
        return []
    path = Path(__file__).with_name("data") / "o-ring_parameters.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    out, seen = [], set()
    for m in _ORING.finditer(t):
        want_id, want_w = float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))
        best, best_err = None, None
        for r in rows:
            try:
                rid, rw = float(r["iso3601:id"]), float(r["iso3601:w"])
            except (KeyError, TypeError, ValueError):
                continue
            err = abs(rid - want_id) + 2.0 * abs(rw - want_w)
            if best_err is None or err < best_err:
                best, best_err = (r, rid, rw), err
        if not best or best[2] in seen:
            continue
        r, rid, rw = best
        seen.add(rw)
        out.append(_item(
            f"oring_{r.get('Size')}", f"O-ring {want_id:g} x {want_w:g}: ISO 3601-1 cord", rid, "mm",
            kind="standard", quote=m.group(0),
            source="ISO 3601-1 (the table in physics/data/o-ring_parameters.csv)",
            note=(f"nearest ISO 3601-1 size: id {rid:g} mm (±{r.get('iso3601:id_tol')} mm), cord w {rw:g} mm "
                  f"(±{r.get('iso3601:w_tol')} mm); requested {want_id:g} x {want_w:g}"),
            extra={"id_mm": rid, "cord_mm": rw, "id_tol_mm": r.get("iso3601:id_tol"),
                   "cord_tol_mm": r.get("iso3601:w_tol"), "standard": "ISO 3601-1"}))
    return out


def items(brief) -> list[dict]:
    """Every standard item the brief asks for: threads, bolts, fits, ISO 2768, bearings, O-rings."""
    out, seen = [], set()
    for fn in (threads, fasteners, fits, general_tolerance, bearings, o_rings):
        for item in fn(brief):
            if item["id"] in seen:          # the same M6 in two phrases is one contract row, not two
                continue
            seen.add(item["id"])
            out.append(item)
    return out


# The name this module used while it was written; both spellings do the same thing.
rows = items


def attach(contract: dict) -> list[dict]:
    """The items for a contract's brief text (the caller adds them to `items` if their ids are not there yet)."""
    return items((contract or {}).get("brief_text") or "")
