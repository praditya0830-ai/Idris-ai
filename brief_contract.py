"""The brief's own feature contract, compared with a recipe before anyone calls that recipe valid.

Evidence (uji 5 Dec 2026, commit `2e7aa0a`): the brief asked for one Ø15 hole at (20, 25) and four mounting holes
at the corners. The recipe came back with two Ø15 holes at (±20, 0) and no corner hole at all, and nothing compared
the two: `feature_recipe.validate` checks the recipe's structure and buildability, never whether it is the part the
engineer asked for. The result was a recipe reported as valid and a model reported as exportable while it was a
different part.

This module builds the contract from the brief's own words and compares it with a recipe, deterministically: no AI
call, no guess. Rule 3 (a number nobody stated is not used), rule 5 (the part is the features the engineer asked
for) and rule 10 (a preview is not a result) of `specs/aturan-desain-idris.md` are the rules it enforces.

Contract fields, each kept only when the brief states it (with the quote):

    material    the designation written in the brief, resolved through `materials.py` (label `given`);
    dimensions  the named sizes the reader took from the brief (label `given`);
    holes       an explicit hole: diameter, position, and how many of it the brief states;
    patterns    a hole pattern: "four mounting holes at the corners" (count and pattern, no invented diameter);
    pockets     how many pockets the brief names;
    fillets     the fillet radius the brief names, when it names one.

`compare()` returns `ok`, `mismatch` or `unverified` (`not_stated` when the brief names no feature at all). A
`mismatch` or an `unverified` recipe is never validated and never exportable.

Part 1 of 5 Dec 2026: a mismatch is not a question for the engineer. Rules 4 and 11 of
`specs/aturan-desain-idris.md` (Arya's decision of 2 Dec) say IDRIS does not ask, it fixes the part itself in the
work loop, with a different approach each round. `check_rows()` turns a verdict into red checks for that loop, so
the contract is one more judge beside the measured numbers; it never parks the job at `needs_input`.
"""
from __future__ import annotations

import re

import hole_sizes
import materials

_COUNTS = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7, "delapan": 8,
           "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}

_SENTENCE = re.compile(r"(?<=[.;!?])\s+|\n+")

# "one Ø15 hole at (20, 25)" / "satu lubang Ø15 di (20, 25)" / "4 holes diameter 6 mm at (0, 0)"
_HOLE_D = re.compile(r"(?:(\d+|" + "|".join(_COUNTS) + r")\s+)?"
                     r"(?:lubang|holes?)\s+(?:ukuran\s+|diameter\s+|dia\.?\s*|d\s*[.:]?\s*|Ø\s*)?"
                     r"(\d+(?:[.,]\d+)?)\s*(?:mm)?", re.I)
_HOLE_D_BEFORE = re.compile(r"(?:Ø|diameter|dia\.?)\s*(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*"
                            r"(?:[A-Za-z]+\s+){0,2}(?:lubang|holes?)", re.I)
# "4 x M6 tapped holes", "8 x M6 clearance holes": the brief names the BOLT, and the hole the bolt needs is read
# from `physics/catalog.py` (Part 3c of 5 Dec 2026). A numeric "Ø6.6" stays a stated diameter.
_HOLE_M = re.compile(r"(?:(\d+|" + "|".join(_COUNTS) + r")\s*[x×]\s*)?(M\s*\d+(?:[.,]\d+)?)"
                     r"(?:\s+[A-Za-z]+){0,3}\s+(?:lubang|holes?)\b", re.I)
_COORD = re.compile(r"(?:\bdi\b|\bat\b|\bpada\b)\s*\(?\s*(-?\d+(?:[.,]\d+)?)\s*(?:mm)?\s*[,;/]\s*"
                    r"(-?\d+(?:[.,]\d+)?)\s*(?:mm)?\s*\)?", re.I)
_CORNER = re.compile(r"\b(?:sudut|corner|pojok)s?\b", re.I)
_POCKET = re.compile(r"\b(?:pockets?|saku)\b", re.I)
_FILLET = re.compile(r"\b(?:fillet|filet)\b", re.I)
_FILLET_R = re.compile(r"(?:\br\s*=?\s*|radius\s+|fillet\s+|filet\s+)(\d+(?:[.,]\d+)?)\s*(?:mm)?", re.I)
# "a 3 mm fillet" writes the size before the noun, the way the plate brief in the tests does.
_FILLET_R_BEFORE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:mm\s+)?(?:fillet|filet)\b", re.I)
# "four mounting holes" / "empat lubang pengikat": the count is separated from the noun by up to three words.
# The words between the count and its noun may carry a size ("four M6 mounting holes"): M6 is alphanumeric, so a
# letters-only gap missed the count and the brief's four corner holes came back with no number at all.
_COUNT_NEAR = re.compile(r"(?:(?<![\w.])(\d+|" + "|".join(_COUNTS) + r")\s+(?:[A-Za-z0-9.\-/]+\s+){0,3})?"
                         r"(?:lubang|holes?|pockets?|saku)\b", re.I)
_MATERIAL_WORDS = re.compile(r"\b(?:material|bahan|dari|from|in|of|made of|terbuat dari|use|using|"
                             r"menggunakan|pakai|dengan)\s+([A-Za-z0-9][A-Za-z0-9 .\-/]{1,40})", re.I)

# Part 1 of 5 Dec 2026: the patterns engineers actually write, in the briefs the solver tests with. The reader and
# these rules must find the same features; every row keeps the words it matched, so each quote is a real substring
# of the brief (rule 3: a feature nobody stated is never invented, and a quote is never rewritten).
_ENVELOPE = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)\s*[x×]\s*"
                       r"(\d+(?:[.,]\d+)?)\s*(mm|cm)?", re.I)
_SIDE_WORDS = {"short": "short", "long": "long", "left": "left", "right": "right", "top": "top",
               "bottom": "bottom", "pendek": "short", "panjang": "long", "kiri": "left", "kanan": "right",
               "atas": "top", "bawah": "bottom"}
_EDGE_FROM = re.compile(r"(\d+(?:[.,]\d+)?)\s*mm\s+(?:from\s+the|dari\s+sisi)\s+"
                        r"(short|long|left|right|top|bottom|pendek|panjang|kiri|kanan|atas|bawah)\s*"
                        r"(?:edge|side|sisi)?", re.I)
_OTHER_DATUM = re.compile(r"(\d+(?:[.,]\d+)?)\s*mm\s+(?:from\s+the\s+other|dari\s+datum\s+lainnya|"
                          r"dari\s+sisi\s+lainnya)\s*(?:datum|edge|side|sisi)?", re.I)
_RADIUS = re.compile(r"(?:\bR\s*(\d+(?:[.,]\d+)?)\b|corner\s+radius\s*(\d+(?:[.,]\d+)?)|"
                     r"radius\s*(\d+(?:[.,]\d+)?)\s+(?:on|at)\s+the\s+(?:[A-Za-z]+\s+){0,2}edges?)", re.I)
_BOLT_CIRCLE_EN = re.compile(r"(?:(\d+)\s*[x×]\s*)?(M\s*\d+(?:[.,]\d+)?)(?:\s+[A-Za-z]+){0,3}\s+"
                             r"(?:holes?|lubang)\s+(?:on|pada)\s+(?:a\s+|an\s+)?(?:Ø\s*)?"
                             r"(\d+(?:[.,]\d+)?)\s*mm\s*(?:PCD|circle|lingkaran)", re.I)
_BOLT_CIRCLE_ID = re.compile(r"(?:(\d+)\s+)?(?:lubang|holes?)\s+(M\s*\d+(?:[.,]\d+)?)\s+"
                             r"(?:pada|di|on)\s+(?:lingkaran|circle)\s*(?:Ø\s*)?(\d+(?:[.,]\d+)?)\s*mm",
                             re.I)
# Part 3b of 5 Dec 2026: the flange. "flange 110 mm x 8 mm", "inlet flange Ø110 mm, 8 mm thick" and
# "flens Ø110 tebal 8" all state the same two numbers, and before this the contract dropped them: the nozzle
# contract came back with `flanges: []` while the brief sized one, so nothing compared the flange with the recipe.
_FLANGE_WORD = re.compile(r"\b(?:flanges?|flens)\b", re.I)
_FLANGE_D = re.compile(r"(?:Ø|⌀|ø|\bdiameter\s*|\bOD\s*)\s*(\d+(?:[.,]\d+)?)", re.I)
_FLANGE_X = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*[x×]\s*(\d+(?:[.,]\d+)?)\s*mm", re.I)
_FLANGE_THICK = re.compile(r"(\d+(?:[.,]\d+)?)\s*mm\s*(?:thick|tebal)\b|\b(?:thick|tebal)\s*(\d+(?:[.,]\d+)?)\s*mm",
                           re.I)


def _num(tok) -> float | None:
    try:
        return float(str(tok).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _count(tok) -> int | None:
    if tok is None:
        return None
    text = str(tok).strip().lower()
    if text.isdigit():
        return int(text)
    return _COUNTS.get(text)


def _looks_like_a_designation(written: str) -> bool:
    """A material nobody can name is still a material when it looks like a grade or a trade name.

    "Unobtainium X9" has a capital and a number; "the inlet" (the words after "from" in "at 96 mm from the
    inlet") is a preposition and a noun. Without this, the contract read the nozzle brief as asking for a material
    called "the" - unknown, so a mismatch on every recipe - and the work loop could never be green.
    """
    return bool(re.search(r"\d", written) or re.search(r"[A-Z]", written))


def _material_quote(text: str) -> str | None:
    """The brief's own spelling of a material, trimmed to the words IDRIS can name.

    "Use AlMgSi 1 F31." is copied as "AlMgSi 1 F31", and "in AlMgSi 1 F31" inside a longer clause as the same
    words: the quote must be a substring of the brief, and the resolved name ("AlMgSi1 F31") is not one - IDRIS
    writes the spacing of its table, not of the engineer.
    """
    def known(span: str) -> bool:
        return bool(span) and materials.resolve(span).get("known")

    for m in _MATERIAL_WORDS.finditer(text):
        words = m.group(1).strip(" .,;:").split()
        while words:
            span = " ".join(words)
            if known(span):
                return span
            words.pop()
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9 .\-/]{2,40}", text):
        words = m.group(0).strip(" .,;:").split()
        for n in range(len(words), 0, -1):
            span = " ".join(words[:n])
            if known(span):
                return span
    return None


def _place_from_edges(entry: dict, seg: str, start: int, dims: list) -> None:
    """A hole the brief places from an edge, not as an (x, y) pair.

    "centered 20 mm from the short edge and 25 mm from the other datum" states a position; which axis runs along
    which edge is IDRIS's reading of the datum, not the engineer's words, so the hole is labelled `assumed` with
    that reason and stays in the numbers table (rule 3, rule 4).
    """
    left = re.search(r"(\d+(?:[.,]\d+)?)\s*mm\s+(?:from\s+the\s+left|dari\s+sisi\s+kiri)\s*"
                     r"(?:edge|side|sisi)?", seg[start:], re.I)
    if left:
        entry["x_mm"] = _num(left.group(1))
        entry["label"] = "assumed"
        entry["assumed_why"] = (f"the brief measures {entry['x_mm']:g} mm from the left edge; x runs from it, "
                                "and the other datum it names is y")
        return
    edge = _EDGE_FROM.search(seg, start)
    if not edge:
        return
    a = _num(edge.group(1))
    other = _OTHER_DATUM.search(seg, edge.end())
    b = _num(other.group(1)) if other else None
    have = {d["k"]: d["value"] for d in dims}
    length, width = have.get("length_mm"), have.get("width_mm")
    side = _SIDE_WORDS.get(edge.group(2).lower(), edge.group(2).lower())
    if side in ("short", "long"):
        x, y = (a, b) if side == "short" else (b, a)
    else:
        x, y = a, b
    entry["x_mm"], entry["y_mm"] = x, y
    entry["label"] = "assumed"
    why_envelope = (f"the envelope is {length:g} x {width:g} mm, so a distance from the {side} edge runs along "
                    f"its {'long' if side == 'short' else 'short'} side" if length and width else
                    "the brief states no envelope, so the short edge is taken as the width and the other datum "
                    "as the length")
    entry["assumed_why"] = (f"the brief measures {a:g} mm from the {side} edge"
                            + (f" and {b:g} mm from the other datum" if b is not None else "")
                            + f"; {why_envelope}")


def _flange_rows(text: str) -> list[dict]:
    """The flanges a brief sizes -> [{d_mm, t_mm, quote}], with the quote copied from the brief.

    Only a flange with **both** numbers becomes a row: a brief that says "a flange" and nothing else states no size,
    and a size nobody stated is never invented (rule 3). The diameter is written with a Ø/OD in front, or as
    "flange 110 x 8 mm"; the thickness as "8 mm thick", "tebal 8", or the second number of the pair.
    """
    rows = []
    for seg in _SENTENCE.split(str(text or "")):
        for m in _FLANGE_WORD.finditer(seg):
            tail = seg[m.start():]
            pair = _FLANGE_X.search(tail)
            thick = _FLANGE_THICK.search(tail)
            dia = _FLANGE_D.search(tail)
            if pair:
                d, t = _num(pair.group(1)), _num(pair.group(2))
                end = pair.end()
            else:
                d = _num(dia.group(1)) if dia else None
                t = _num((thick.group(1) or thick.group(2))) if thick else None
                end = max(dia.end() if dia else 0, thick.end() if thick else 0)
            if not d or not t:
                continue
            quote = tail[:end].strip(" .,;")[:160]
            rows.append({"d_mm": float(d), "t_mm": float(t), "quote": quote, "label": "given"})
    return rows


def flange_sections(contract: dict) -> dict:
    """The heights the worker has to measure for the flanges: the middle of each flange's own thickness."""
    out = {}
    for fl in (contract or {}).get("flanges") or []:
        t = _num(fl.get("t_mm"))
        if t:
            out[f"z={round(t / 2.0, 3):g}"] = {"z": t / 2.0, "axis": "z"}
    return out


def material_of(text: str) -> dict | None:
    """The material the brief names, resolved through the IDRIS table, or None when it names none.

    `known: False` is kept (with the words the engineer wrote): the contract then says the brief asked for a
    material IDRIS cannot name, which is a mismatch, never a silent default (rule 3).
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    got = materials.from_text(raw)
    if got:
        # P9 of 14 Dec 2026: a word without a grade ("bronze", "steel plate") is the nearest grade of the table,
        # labelled `assumed` with the reason. It used to be `given`, which read as if the brief had named CuSn8.
        return {"text": str(got.get("name") or raw)[:60], "known": bool(got.get("known")),
                "family": got.get("family"), "grade": got.get("grade"),
                "standard": got.get("standard"), "source": got.get("source"),
                "density_kg_m3": got.get("density_kg_m3"), "density_source": got.get("density_source"),
                "assumed": bool(got.get("assumed")), "assumed_why": got.get("assumed_why"),
                "label": "assumed" if got.get("assumed") else "given",
                "quote": (_material_quote(raw) or str(got.get("name") or raw))[:80]}
    m = _MATERIAL_WORDS.search(raw)
    if not m:
        return None
    written = m.group(1).strip(" .,")[:40]
    resolved = materials.resolve(written)
    if not resolved.get("known") and not _looks_like_a_designation(written):
        return None
    return {"text": written, "known": bool(resolved.get("known")), "family": resolved.get("family"),
            "grade": resolved.get("grade"), "standard": resolved.get("standard"),
            "source": resolved.get("source") or resolved.get("why"),
            "density_kg_m3": resolved.get("density_kg_m3"), "density_source": resolved.get("density_source"),
            "assumed": bool(resolved.get("assumed")), "assumed_why": resolved.get("assumed_why"),
            "label": "assumed" if resolved.get("assumed") else "given",
            "quote": m.group(0)[:80]}


def from_brief(text: str, read_out: dict | None = None) -> dict:
    """Build the brief's feature contract, from the words and the reader's named sizes.

    Every row keeps the quote it came from, so the Studio can show the sentence behind a mismatch. A feature the
    brief does not name is absent from the contract, never assumed.
    """
    text = str(text or "")
    read_out = read_out if isinstance(read_out, dict) else {}
    dims = []
    for p in read_out.get("parameters") or read_out.get("sizes") or []:
        k, v = str((p or {}).get("k") or ""), (p or {}).get("value")
        if not k or not isinstance(v, (int, float)) or isinstance(v, bool):
            continue
        dims.append({"k": k, "value": float(v), "unit": (p or {}).get("unit") or "mm",
                     "label": (p or {}).get("label") or "given",
                     "quote": str((p or {}).get("quote") or (p or {}).get("text") or "")[:120]})
    # The envelope an engineer writes as a chain ("80 x 50 x 30 mm") is three given sizes (Part 1, 5 Dec 2026).
    have = {d["k"] for d in dims}
    env = _ENVELOPE.search(text)
    if env and not {"length_mm", "width_mm", "height_mm"} <= have:
        unit = (env.group(4) or "mm").lower()
        for k, i in (("length_mm", 1), ("width_mm", 2), ("height_mm", 3)):
            v = _num(env.group(i))
            if k not in have and v is not None:
                dims.append({"k": k, "value": v, "unit": unit, "label": "given", "quote": env.group(0)[:120]})
    holes, patterns, bolt_patterns = [], [], []
    for seg in _SENTENCE.split(text):
        if not seg.strip():
            continue
        # A bolt circle is read by its own pass below (count, bolt size and PCD together); its "M6" holes are not
        # also added here as loose holes.
        is_bolt_circle = bool(_BOLT_CIRCLE_EN.search(seg) or _BOLT_CIRCLE_ID.search(seg))
        found, spans = [], []
        for m in _HOLE_D.finditer(seg):
            if not _num(m.group(2)):
                continue
            found.append({"count": _count(m.group(1)) or 1, "d_mm": _num(m.group(2)),
                          "quote": m.group(0)[:120], "start": m.start()})
            spans.append(m.span())
        for m in _HOLE_D_BEFORE.finditer(seg):
            if any(a <= m.start() < b for a, b in spans):       # the same hole, written diameter first
                continue
            found.append({"count": 1, "d_mm": _num(m.group(1)), "quote": m.group(0)[:120],
                          "start": m.start()})
        if not is_bolt_circle:
            for m in _HOLE_M.finditer(seg):
                if any(a <= m.start() < b for a, b in spans):
                    continue
                size = hole_sizes.resolve(m.group(2), seg)
                if not size:
                    continue
                found.append({"count": _count(m.group(1)) or 1, "d_mm": size["d_mm"], "quote": m.group(0)[:120],
                              "start": m.start(), "size": size})
                spans.append(m.span())
        for row in found:
            coord = _COORD.search(seg, row["start"])
            entry = {"kind": "hole", "count": row["count"], "d_mm": row["d_mm"], "quote": row["quote"]}
            if row.get("size"):
                entry.update({"label": "assumed", "assumed_why": row["size"]["assumed_why"],
                              "d_source": row["size"]["source"], "bolt": row["size"]["size"],
                              "hole_kind": row["size"]["kind"], "thread": bool(row["size"]["thread"])})
            if coord:
                entry["x_mm"], entry["y_mm"] = _num(coord.group(1)), _num(coord.group(2))
            else:
                _place_from_edges(entry, seg, row["start"], dims)
            holes.append(entry)
        # A corner pattern is its own feature: a sentence may state both "one Ø15 hole at (20, 25)" and "four
        # mounting holes at the corners", and both belong in the contract.
        # The last corner in the sentence is the one the holes belong to: an Indonesian brief can name a corner
        # radius first ("sudut luar R5") and the corner holes later in the same sentence.
        corners = list(_CORNER.finditer(seg))
        corner = corners[-1] if corners else None
        if corner and (re.search(r"\b(?:lubang|holes?)\b", seg, re.I) or re.search(r"\bM\s*\d+", seg)):
            # The count that belongs to the corner clause: the last counted hole phrase before the corner word.
            # "satu lubang Ø10 di (10, 10) dan empat lubang pengikat di sudut" -> 4, not the 1 of the first hole.
            n = None
            for m in _COUNT_NEAR.finditer(seg):
                got = _count(m.group(1))
                if got and m.end() <= corner.start():
                    n = got
            if n is None:
                m4 = re.search(r"(\d+)\s*[x×]\s*M\s*\d+", seg[:corner.start()] or seg, re.I)
                n = _count(m4.group(1)) if m4 else None
            if n is None:
                for m in _COUNT_NEAR.finditer(seg):
                    n = _count(m.group(1))
                    if n:
                        break
            clause = re.findall(r"[^,;]*(?:sudut|corner|pojok)s?[^,;]*", seg, re.I)
            quote = (clause[-1] if clause else seg).strip()
            quote = re.split(r"\b(?:and|dan|serta)\b", quote, flags=re.I)[-1].strip(" ,;")
            dm = re.search(r"\bM\s*(\d+(?:[.,]\d+)?)", quote, re.I)
            entry = {"kind": "corner", "count": n, "d_mm": _num(dm.group(1)) if dm else None,
                     "quote": quote[:160]}
            if dm:
                size = hole_sizes.resolve("M" + dm.group(1), quote)
                if size:
                    entry.update({"d_mm": size["d_mm"], "label": "assumed", "assumed_why": size["assumed_why"],
                                  "d_source": size["source"], "bolt": size["size"], "hole_kind": size["kind"],
                                  "thread": bool(size["thread"])})
            patterns.append(entry)
    pockets = 0
    # The count belongs to the pocket's own words: "empat lubang M8 ... satu pocket" is one pocket, not four. The
    # loose count before any noun in the sentence read the four holes as four pockets.
    near_pocket = re.compile(r"(?:(?<![\w.])(\d+|" + "|".join(_COUNTS) + r")\s+(?:[A-Za-z]+\s+){0,1})?"
                             r"(?:pockets?|saku)\b", re.I)
    for seg in _SENTENCE.split(text):
        if _POCKET.search(seg):
            n = 1
            for m in near_pocket.finditer(seg):
                got = _count(m.group(1))
                if got:
                    n = got
            pockets += n
    # A bolt circle the brief names: "8 x M6 clearance holes on a 95 mm PCD", "8 lubang M6 pada lingkaran Ø95".
    for seg in _SENTENCE.split(text):
        m = _BOLT_CIRCLE_EN.search(seg) or _BOLT_CIRCLE_ID.search(seg)
        if not m:
            continue
        bolt = "M" + re.sub(r"[^\d.,]", "", m.group(2))
        size = hole_sizes.resolve(bolt, seg)
        entry = {"kind": "circle", "count": _count(m.group(1)) or 1,
                 "d_mm": size["d_mm"] if size else _num(re.sub(r"[^\d.,]", "", m.group(2))),
                 "pcd_mm": _num(m.group(3)), "quote": m.group(0)[:160]}
        if size:
            entry.update({"label": "assumed", "assumed_why": size["assumed_why"], "d_source": size["source"],
                          "bolt": size["size"], "hole_kind": size["kind"], "thread": bool(size["thread"])})
        bolt_patterns.append(entry)
    fillets = []
    for seg in _SENTENCE.split(text):
        if not (_FILLET.search(seg) or _CORNER.search(seg)):
            continue
        m = _RADIUS.search(seg) or _FILLET_R.search(seg) or _FILLET_R_BEFORE.search(seg)
        r = next((_num(g) for g in m.groups() if g), None) if m else None
        if r is None and not _FILLET.search(seg):
            # "holes at the corners" names a corner, not a radius: only a sentence that writes a fillet radius (or
            # asks for a fillet with no size) is a fillet row.
            continue
        clause = [c for c in re.split(r"[,;]| and | dan | with | dengan ", seg)
                  if re.search(r"R\s*\d|corner radius|radius\s*\d|fillet", c, re.I)]
        fillets.append({"r_mm": r, "edges": "vertical" if re.search(r"vertical", seg, re.I) else None,
                        "quote": (clause[0] if clause else seg).strip()[:160]})
    mat = material_of(text)
    flanges = _flange_rows(text)
    stated = bool(mat or dims or holes or patterns or pockets or fillets or bolt_patterns or flanges)
    return {"text": text[:2000], "material": mat, "dimensions": dims, "holes": holes,
            "patterns": patterns, "bolt_patterns": bolt_patterns, "flanges": flanges, "pockets": pockets,
            "fillets": fillets,
            "stated": stated,
            "note": ("only what the brief states; a feature nobody named is absent, so it is never added to "
                     "the part by the contract itself")}


# ------------------------------------------------------------------ the contract from the reader's own features
# Part 2 of 5 Dec 2026: the regexes below read the first paragraph and miss sentences they were not written for
# ("8 x M6 bolt holes on a Ø95 mm circle", a brief in Indonesian). Stage 1 already has Claude reading the brief
# (`design_flow.read`), so it now names the part's features too, each with the words it copied from the brief. The
# regexes stay: as the fallback when the reader is down, and as a cross-check of what the reader found.
_FALLBACK_LABEL = "found by fallback rules"
_FEATURE_TYPES = ("hole", "pattern", "hole_pattern", "pocket", "fillet", "filet", "bolt_pattern",
                  "flange", "flange_disc", "slot")


def _hole_size_of(f: dict, text: str | None = None) -> dict | None:
    """The hole a feature states -> {d_mm, ...}, resolving a bolt size to the hole it needs (Part 3c of 5 Dec 2026).

    \"6\" or \"6 mm\" is a stated diameter and is used as written. \"M6\" is a bolt, not a hole: it becomes the ISO 273
    medium clearance Ø6.6 (or the Ø5.0 tap drill when the words say tapped), labelled `assumed` with the reason, so a
    recipe is never built at the bolt's own Ø6 again.
    """
    words = " ".join(str(x) for x in (f.get("kind"), f.get("role"), f.get("note"), text or f.get("quote") or "") if x)
    for key in ("d", "d_mm", "diameter", "dia"):
        v = f.get(key)
        if hole_sizes.is_designation(v):
            got = hole_sizes.resolve(v, words)
            return {**got, "hole_kind": got["kind"]} if got else None
        got = _num(v) if not isinstance(v, bool) else None
        if got is not None:
            return {"d_mm": got, "label": "given", "hole_kind": "stated"}
    return None


def _hole_d_of(f: dict, text: str | None = None) -> float | None:
    """The diameter a feature states, written as 6, \"6 mm\" or \"M6\" (the last resolved by `hole_sizes`)."""
    got = _hole_size_of(f, text)
    return got["d_mm"] if got else None


def _xy_of(f: dict) -> tuple:
    """A feature's position: [x, y], {x, y}, \"(20, 25)\" or \"at 20, 25 mm\"."""
    at = f.get("at", f.get("position"))
    if isinstance(at, dict):
        return _num(at.get("x")), _num(at.get("y"))
    if isinstance(at, (list, tuple)) and len(at) >= 2:
        return _num(at[0]), _num(at[1])
    if isinstance(at, str):
        m = re.search(r"(-?\d+(?:[.,]\d+)?)\s*(?:mm)?\s*[,;/]\s*(-?\d+(?:[.,]\d+)?)", at)
        if m:
            return _num(m.group(1)), _num(m.group(2))
    return None, None


def _feature_rows(feats: list, text: str) -> dict:
    """The reader's features -> the contract's own rows. A feature without a quote in the brief is dropped."""
    flat = re.sub(r"\s+", " ", str(text or "")).strip().lower()
    rows = {"holes": [], "patterns": [], "bolt_patterns": [], "pockets": 0, "fillets": [], "flanges": [],
            "dropped": []}
    for f in feats if isinstance(feats, list) else []:
        if not isinstance(f, dict):
            rows["dropped"].append({"raw": str(f)[:80], "why": "not a feature object"})
            continue
        kind = re.sub(r"[^a-z0-9_]+", "_", str(f.get("type") or f.get("kind") or "").strip().lower()).strip("_")
        quote = re.sub(r"\s+", " ", str(f.get("quote") or f.get("text") or "")).strip()
        if kind not in _FEATURE_TYPES:
            rows["dropped"].append({"raw": kind or "?", "why": "not a feature type the contract compares"})
            continue
        if not quote:
            rows["dropped"].append({"raw": kind, "why": "no quote: a feature is kept only with the brief's own words"})
            continue
        if flat and quote.lower() not in flat:
            rows["dropped"].append({"raw": kind, "why": f"the quote is not in the brief (quote: {quote[:80]})"})
            continue
        row = {"quote": quote[:200], "source": "read by claude", "label": "given"}
        count = _count(f.get("count")) or 1
        size = _hole_size_of({**f, "quote": quote}, quote)
        d = size["d_mm"] if size else None
        if size and size.get("hole_kind") == "clearance" or size and size.get("hole_kind") == "tapped":
            # The brief named the bolt, IDRIS read the hole: keep both numbers and the reason on the row.
            row.update({"label": "assumed", "assumed_why": size.get("assumed_why"),
                        "d_source": size.get("source"), "bolt": size.get("size"),
                        "hole_kind": size.get("hole_kind"), "thread": bool(size.get("thread"))})
        pattern = str(f.get("pattern") or "").strip().lower()
        pcd = _num(f.get("pcd", f.get("pcd_mm")))
        if kind == "hole" and pattern in ("corner", "corners", "sudut"):
            rows["patterns"].append({"kind": "corner", "count": count, "d_mm": d, **row})
        elif kind == "hole":
            x, y = _xy_of(f)
            rows["holes"].append({"kind": "hole", "count": count, "d_mm": d, "x_mm": x, "y_mm": y, **row})
        elif kind in ("pattern", "hole_pattern", "bolt_pattern"):
            if pcd or pattern in ("circle", "pcd", "bolt_circle", "lingkaran"):
                rows["bolt_patterns"].append({"kind": "bolt", "count": count, "d_mm": d, "pcd_mm": pcd, **row})
            else:
                x, y = _xy_of(f)
                rows["patterns"].append({"kind": pattern or "corner", "count": count, "d_mm": d,
                                         "x_mm": x, "y_mm": y, **row})
        elif kind == "pocket":
            rows["pockets"] += count
        elif kind in ("fillet", "filet"):
            rows["fillets"].append({"r_mm": _num(f.get("r", f.get("r_mm"))), **row})
        elif kind in ("flange", "flange_disc"):
            rows["flanges"].append({"d_mm": d or _num(f.get("od")), "t_mm": _num(f.get("t", f.get("t_mm"))), **row})
        elif kind == "slot":
            # A slot is cut like a pocket from the reader's point of view; the contract only needs to know a cut
            # was stated, and the recipe has a pocket/cut step for it.
            rows["pockets"] += count
    return rows


def from_read(read_out: dict | None) -> dict:
    """The contract from the reader's own features, with the regexes as fallback and cross-check (Part 2).

    Every reader feature is kept only with a quote that really appears in the brief; one without it is dropped, and
    the dropped row says why. The regex pass still runs: a feature it finds and the reader missed is added, labelled
    `found by fallback rules`, so a reading that forgot a hole cannot quietly shrink the part. The comparison with a
    recipe (`compare`) stays deterministic: no AI decides whether the recipe matches.
    """
    ro = read_out if isinstance(read_out, dict) else {}
    text = str(ro.get("brief") or ro.get("request") or "")
    base = from_brief(text, {**ro, "features": []})
    feats = ro.get("features") if isinstance(ro.get("features"), list) else []
    rows = _feature_rows(feats, text)
    if not feats:
        # No reader feature survived, so the contract is the rules' own: every row says that is where it came from,
        # the same label a row added to a reader's contract carries.
        return {**base,
                "holes": [{**h, "source": _FALLBACK_LABEL} for h in base.get("holes") or []],
                "patterns": [{**p, "source": _FALLBACK_LABEL} for p in base.get("patterns") or []],
                "bolt_patterns": [{**b, "source": _FALLBACK_LABEL} for b in base.get("bolt_patterns") or []],
                "flanges": [{**fl, "source": _FALLBACK_LABEL} for fl in base.get("flanges") or []],
                "fillets": [{**f, "source": _FALLBACK_LABEL} for f in base.get("fillets") or []],
                "dropped_features": rows["dropped"], "feature_source": "fallback rules"}

    def _sig_hole(h):
        return (h.get("d_mm"), h.get("x_mm"), h.get("y_mm"), int(h.get("count") or 1))

    def _sig_pat(p):
        # The same group of holes stated twice is one pattern; the reader's diameter is the more precise row.
        return (str(p.get("kind") or "corner"), p.get("count"))

    holes = list(rows["holes"])
    for h in base.get("holes") or []:
        if _sig_hole(h) not in {_sig_hole(x) for x in holes}:
            holes.append({**h, "source": _FALLBACK_LABEL, "label": h.get("label") or "given"})
    patterns = list(rows["patterns"])
    for p in base.get("patterns") or []:
        if _sig_pat(p) not in {_sig_pat(x) for x in patterns}:
            patterns.append({**p, "source": _FALLBACK_LABEL, "d_mm": p.get("d_mm")})
    def _sig_bolt(b):
        return (int(b.get("count") or 0), _num(b.get("d_mm")), _num(b.get("pcd_mm")))

    bolts = list(rows["bolt_patterns"])
    for b in base.get("bolt_patterns") or []:
        if _sig_bolt(b) not in {_sig_bolt(x) for x in bolts}:
            bolts.append({**b, "source": _FALLBACK_LABEL, "label": b.get("label") or "given"})
    fillets = list(rows["fillets"])
    for f in base.get("fillets") or []:
        if not _num(f.get("r_mm")) or not any(_num(x.get("r_mm")) == _num(f.get("r_mm")) for x in fillets):
            fillets.append({**f, "source": _FALLBACK_LABEL})
    # A flange the reader names and the rules also read is one flange; one only the rules find is kept as the
    # fallback row, so a reading that forgot the flange cannot quietly shrink the part (Part 3b).
    flanges = list(rows["flanges"])
    for fl in base.get("flanges") or []:
        same = any(abs((_num(x.get("d_mm")) or -1) - (_num(fl.get("d_mm")) or -2)) <= 0.05
                   and abs((_num(x.get("t_mm")) or -1) - (_num(fl.get("t_mm")) or -2)) <= 0.05 for x in flanges)
        if not same:
            flanges.append({**fl, "source": _FALLBACK_LABEL})
    contract = {**base, "holes": holes, "patterns": patterns,
                "bolt_patterns": bolts, "flanges": flanges,
                "pockets": max(int(base.get("pockets") or 0), int(rows["pockets"] or 0)),
                "fillets": fillets, "dropped_features": rows["dropped"],
                "feature_source": "the reader's features, checked against the brief and cross-checked by the rules"}
    contract["stated"] = bool(contract.get("material") or contract.get("dimensions") or holes or patterns
                              or contract["bolt_patterns"] or contract["flanges"] or contract["pockets"]
                              or fillets)
    return contract


def check_rows(verdict: dict) -> list:
    """A verdict as the work loop's own red checks (rule 11), so a mismatch is retried, never asked back.

    -> [{id, kind: "contract", name, state: "fail", given, observed, reason}]. `given` is the brief's words and
    `observed` what the recipe has, which is exactly what `work_loop_ai`'s prompt prints for a red number.
    """
    rows = []
    for m in (verdict or {}).get("mismatches") or []:
        if not isinstance(m, dict):
            continue
        what = str(m.get("what") or "feature")[:40]
        rows.append({"id": f"contract:{what}", "kind": "contract", "name": f"contract: {what}",
                     "state": "fail", "label": "given",
                     "given": str(m.get("brief") or "")[:160],
                     "observed": str(m.get("recipe") or "")[:160],
                     "reason": str(m.get("why") or "")[:300]})
    return rows


def _holes_of(steps: list) -> list:
    """The recipe's hole steps -> [{D, x, y, id}], whatever wrapper the caller passes."""
    out = []
    for s in steps or []:
        if not isinstance(s, dict):
            continue
        if str(s.get("type") or s.get("op") or "") != "hole":
            continue
        p = s.get("p") if isinstance(s.get("p"), dict) else s
        d, x, y = _num(p.get("D")), _num(p.get("x")), _num(p.get("y"))
        if d is None:
            continue
        out.append({"D": d, "x": x, "y": y, "id": s.get("id")})
    return out


def _outline(steps: list) -> tuple:
    """The base outline: width, height, and where its lower-left corner sits.

    The corner of the outline matters: `feature_recipe` draws its sketches from the origin (`u=0, v=0`), while a
    profile in the middle of the part is centred (`u=-W/2`). Reading only the size made every recipe whose plate
    starts at (0, 0) look as if it had no corner holes at all, because the test assumed the plate was centred.
    """
    for s in steps or []:
        if not isinstance(s, dict) or str(s.get("type") or s.get("op") or "") != "sketch":
            continue
        p = s.get("p") if isinstance(s.get("p"), dict) else s
        w, h = _num(p.get("W")), _num(p.get("Hh") or p.get("H"))
        if w and h:
            # A sketch that states where it starts says so (`u`, `v`); one that does not is drawn about the origin,
            # which is how the older recipes were written, so its corners are at +-W/2 and +-H/2.
            return w, h, _num(p.get("u")), _num(p.get("v"))
        pts = []
        for e in p.get("ents") or []:
            if isinstance(e, dict):
                for key in ("a", "b"):
                    if isinstance(e.get(key), (list, tuple)) and len(e[key]) == 2:
                        pts.append((_num(e[key][0]), _num(e[key][1])))
        pts = [(x, y) for x, y in pts if x is not None and y is not None]
        if pts:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            return (round(max(xs) - min(xs), 6), round(max(ys) - min(ys), 6),
                    round(min(xs), 6), round(min(ys), 6))
    return None


def _flange_disc(steps: list, d: float, t: float) -> dict | None:
    """The steps that make a Ød disc t thick: a circle sketch and the push that gives it its thickness.

    The flange is not checked by "the number 110 is somewhere in the recipe" - a nozzle's exit diameter can be 110
    by accident. It is checked by the pair: a circular sketch of Ø110 followed by an extrude of 8 mm, which is what
    makes a flange (Part 3b). When the worker measured a section at the flange's own height, that measurement is
    the judge and this structural reading is only the fallback.
    """
    prev = None
    for s in steps or []:
        if not isinstance(s, dict):
            continue
        kind = str(s.get("type") or s.get("op") or "")
        p = s.get("p") if isinstance(s.get("p"), dict) else s
        if kind == "sketch":
            prof = str(p.get("prof") or p.get("shape") or "").lower()
            dd = _num(p.get("D") if p.get("D") is not None else p.get("d"))
            prev = dd if prof in ("circle", "disc") else None
        elif kind in ("push", "extrude") and prev is not None:
            depth = _num(p.get("dist") if p.get("dist") is not None else
                         (p.get("depth") if p.get("depth") is not None else p.get("d")))
            if depth is not None and abs(prev - d) <= 0.05 and abs(abs(depth) - t) <= 0.05:
                return {"disc_mm": prev, "thickness_mm": abs(depth), "step": s.get("id")}
            prev = None
        else:
            prev = None
    return None


def _flange_measured(measured: dict | None, t: float) -> float | None:
    """The outer diameter the worker measured at the middle of a flange of thickness t, if it measured one."""
    for s in ((measured or {}).get("sections") or {}).values():
        if not isinstance(s, dict) or s.get("state") != "measured":
            continue
        try:
            if abs(float(s.get("at")) - t / 2.0) > 0.51:
                continue
        except (TypeError, ValueError):
            continue
        obs = s.get("outer_diameter")
        if isinstance(obs, dict) and obs.get("value") is not None:
            return float(obs["value"])
    return None


def _all_numbers(steps: list) -> list:
    """Every number a recipe's steps carry, whatever key they use: a flange's D and its 8 mm are both here."""
    out = []

    def walk(node, depth=0):
        if depth > 4:
            return
        if isinstance(node, dict):
            for v in node.values():
                walk(v, depth + 1)
        elif isinstance(node, (list, tuple)):
            for v in node:
                walk(v, depth + 1)
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            out.append(float(node))

    walk(steps or [])
    return out


def _at_corner(hole: dict, width: float, height: float, u: float = 0.0, v: float = 0.0) -> bool:
    """A hole is a corner hole when it sits at a corner of the outline (within a quarter of each half-extent)."""
    if not (width and height) or hole.get("x") is None or hole.get("y") is None:
        return False
    hx, hy = width / 2.0, height / 2.0
    centred = abs(abs(hole["x"]) - hx) <= 0.25 * hx and abs(abs(hole["y"]) - hy) <= 0.25 * hy
    if u is None or v is None:
        return centred
    # A plate drawn from (u, v) has its corners there; a recipe whose sketch states an origin but whose holes are
    # written about the middle of the part is still a plate with corner holes, and both readings are accepted.
    offset = (min(abs(hole["x"] - u), abs(hole["x"] - (u + width))) <= 0.25 * hx
              and min(abs(hole["y"] - v), abs(hole["y"] - (v + height))) <= 0.25 * hy)
    return centred or offset


def compare(contract: dict, steps: list | None = None, cad: dict | None = None,
            material: str | None = None, measured: dict | None = None) -> dict:
    """Compare the brief's contract with a recipe. -> {status, mismatches, checked, counts, note}.

    `status` is `ok` only when every stated feature is found with the same numbers; `mismatch` when the recipe is
    a different part; `unverified` when the recipe cannot be checked (a corner pattern with no readable outline);
    `not_stated` when the brief names no feature that can be compared. The comparison never guesses: a hole is
    either at the stated position and diameter, or it is not.
    """
    contract = contract if isinstance(contract, dict) else {}
    if steps is None and isinstance(cad, dict):
        steps = cad.get("feature_tree") or []
    steps = [s for s in (steps or []) if isinstance(s, dict)]
    if not contract.get("stated"):
        return {"status": "not_stated", "mismatches": [], "checked": {},
                "counts": {"expected": 0, "found": len(_holes_of(steps))},
                "note": "the brief names no feature that a recipe can be compared with"}
    bad, checked = [], {}
    holes = _holes_of(steps)
    used = set()

    mat = contract.get("material") or None
    if mat:
        if not mat.get("known"):
            bad.append({"what": "material", "brief": str(mat.get("text"))[:80],
                        "recipe": str(material or "(unknown)")[:80],
                        "why": ("the brief names a material IDRIS cannot resolve, so no grade, density or "
                                "strength may be assumed for it (rule 3)")})
            checked["material"] = "mismatch"
        elif not material and mat.get("family"):
            # A designation with no density class (Inconel 718 in the IDRIS table) has no family to compare; the
            # grade itself is still known, so the material is not a mismatch.
            bad.append({"what": "material", "brief": str(mat.get("text"))[:80],
                        "recipe": "(none)",
                        "why": ("the brief names this material, but the reader did not recognize it, so the recipe "
                                "was written without the grade the engineer asked for")})
            checked["material"] = "mismatch"
        elif mat.get("family") and str(material).lower() != str(mat["family"]).lower():
            bad.append({"what": "material", "brief": str(mat.get("text"))[:80],
                        "recipe": str(material)[:80],
                        "why": f"the brief asks for {mat.get('grade') or mat.get('text')}, the recipe used another material"})
            checked["material"] = "mismatch"
        else:
            checked["material"] = "ok"

    expected = 0
    for bp in contract.get("bolt_patterns") or []:
        expected += int(bp.get("count") or 0)
    unstated = False
    for h in contract.get("holes") or []:
        expected += int(h.get("count") or 1)
        for _ in range(int(h.get("count") or 1)):
            if h.get("x_mm") is None or h.get("y_mm") is None:
                unstated = True
                continue
            match = next((i for i, r in enumerate(holes) if i not in used and r.get("x") is not None
                          and abs(r["D"] - float(h["d_mm"])) <= 0.01
                          and abs(r["x"] - float(h["x_mm"])) <= 0.01
                          and abs(r["y"] - float(h["y_mm"])) <= 0.01), None)
            if match is None:
                bad.append({"what": "hole position", "brief": h.get("quote"),
                            "recipe": ", ".join(f"Ø{r['D']:g} at ({r['x']:g}, {r['y']:g})" for r in holes
                                               if r.get("x") is not None) or "(no hole)",
                            "why": (f"the brief states Ø{h['d_mm']:g} at ({h['x_mm']:g}, {h['y_mm']:g}); "
                                    "the recipe has no hole there")})
            else:
                used.add(match)
    width, height, ou, ov = _outline(steps) or (None, None, None, None)
    for pat in contract.get("patterns") or []:
        want = pat.get("count")
        if want:
            expected += int(want)
        if not (width and height):
            # Not a mismatch: the recipe may well be right, but its outline is not a rectangle, so the corner
            # pattern cannot be shown to be there. It is `unverified` - its own status, with its own reason -
            # and the item stays in the list so the work loop can ask for a recipe that makes it verifiable.
            bad.append({"what": "hole pattern", "brief": pat.get("quote"),
                        "recipe": f"{len(holes)} hole(s), outline not readable", "unverified": True,
                        "why": ("the brief states a hole pattern at the corners, and the recipe's outline is not a "
                                "rectangle, so the pattern cannot be shown to be there")})
            checked["pattern"] = "unverified"
            continue
        at_corner = [h for h in holes if h.get("x") is not None and _at_corner(h, width, height, ou, ov)]
        if want and len(at_corner) < int(want):
            bad.append({"what": "hole pattern", "brief": pat.get("quote"),
                        "recipe": f"{len(at_corner)} corner hole(s)",
                        "why": (f"the brief asks for {want} hole(s) at the corners of the {width:g} x {height:g} mm "
                                f"outline; the recipe has {len(at_corner)}")})
            checked["pattern"] = "mismatch"
        elif not want and not at_corner:
            bad.append({"what": "hole pattern", "brief": pat.get("quote"), "recipe": "no corner hole",
                        "why": "the brief asks for hole(s) at the corners; the recipe has none"})
            checked["pattern"] = "mismatch"
        else:
            checked["pattern"] = "ok"

    # A bolt circle ("8 x M6 holes on a Ø95 mm circle"): the count, the hole size, and the circle they sit on.
    for bp in contract.get("bolt_patterns") or []:
        want = int(bp.get("count") or 0)
        d, pcd = _num(bp.get("d_mm")), _num(bp.get("pcd_mm"))
        same = [h for h in holes if d is None or abs(h["D"] - d) <= 0.05]
        if want and len(same) < want:
            bad.append({"what": "bolt pattern", "brief": bp.get("quote"),
                        "recipe": f"{len(same)} hole(s)" + (f" of Ø{d:g}" if d else ""),
                        "why": (f"the brief states {want} hole(s)" + (f" of Ø{d:g}" if d else "")
                                + f" on a Ø{pcd:g} mm circle; the recipe has {len(same)}")})
            checked["bolt_pattern"] = "mismatch"
            continue
        if pcd and same:
            radii = [abs(complex(h["x"], h["y"])) for h in same if h.get("x") is not None
                     and h.get("y") is not None]
            on = [r for r in radii if abs(r - pcd / 2.0) <= 1.0]
            if len(on) < want:
                bad.append({"what": "bolt pattern", "brief": bp.get("quote"),
                            "recipe": f"{len(on)} hole(s) on Ø{pcd:g} mm",
                            "why": (f"the brief puts {want} hole(s) on a Ø{pcd:g} mm circle; {len(on)} of the "
                                    f"recipe's holes sit on it")})
                checked["bolt_pattern"] = "mismatch"
                continue
        checked["bolt_pattern"] = "ok"

    # A flange the brief sizes ("flange Ø110 x 8 mm"): the recipe has to make that disc, and the kernel's own
    # section at the flange's height is the judge when one was measured (Part 3b).
    flange_evidence = []
    for fl in contract.get("flanges") or []:
        d, t = _num(fl.get("d_mm")), _num(fl.get("t_mm"))
        if not d or not t:
            continue
        disc = _flange_disc(steps, d, t)
        measured_d = _flange_measured(measured, t)
        if measured_d is not None:
            if abs(measured_d - d) > 1.0:
                bad.append({"what": "flange", "brief": fl.get("quote"),
                            "recipe": f"Ø{measured_d:g} at z={t / 2:g}",
                            "why": (f"the brief sizes a Ø{d:g} x {t:g} mm flange; the kernel measured Ø{measured_d:g} "
                                    f"at the middle of the flange")})
                checked["flange"] = "mismatch"
                continue
            flange_evidence.append({"brief": f"Ø{d:g} x {t:g}", "measured_at_z": t / 2.0,
                                    "measured_d_mm": round(measured_d, 3),
                                    "source": "kernel section at the middle of the flange"})
            checked["flange"] = "ok"
            continue
        if disc is None:
            bad.append({"what": "flange", "brief": fl.get("quote"),
                        "recipe": "no circular sketch + extrude of that size",
                        "why": (f"the brief sizes a Ø{d:g} x {t:g} mm flange; the recipe has no Ø{d:g} disc {t:g} mm "
                                "thick, and no section was measured at its height to show one")})
            checked["flange"] = "mismatch"
            continue
        flange_evidence.append({"brief": f"Ø{d:g} x {t:g}", **{k: v for k, v in disc.items()},
                                "source": "the recipe's circular sketch and its extrude (no section measured)"})
        checked["flange"] = "ok"

    total = len(holes)
    # The bolt circle is counted by its own check above; adding it here as well would count those holes twice.
    if (contract.get("holes") or contract.get("patterns")) and not contract.get("bolt_patterns") \
            and not unstated and expected != total:
        bad.append({"what": "hole count", "brief": f"{expected} hole(s) stated",
                    "recipe": f"{total} hole(s)",
                    "why": f"the brief states {expected} hole(s) in all; the recipe has {total}"})
        checked["hole_count"] = "mismatch"
    elif contract.get("holes") or contract.get("patterns"):
        checked["hole_count"] = "ok"

    if contract.get("pockets"):
        cut = [s for s in steps if str(s.get("type") or s.get("op") or "") == "pocket"
               or (str(s.get("type") or "") == "push"
                   and str((s.get("p") if isinstance(s.get("p"), dict) else s).get("op") or "").lower() == "cut")]
        if not cut:
            bad.append({"what": "pocket", "brief": f"{contract['pockets']} pocket(s) stated",
                        "recipe": "no cut/pocket step",
                        "why": "the brief names a pocket; no feature step removes that material"})
            checked["pocket"] = "mismatch"
        else:
            checked["pocket"] = "ok"

    if contract.get("fillets"):
        edges = [s for s in steps if str(s.get("type") or s.get("op") or "") == "edge"
                 and str((s.get("p") if isinstance(s.get("p"), dict) else s).get("mode") or "fillet").lower()
                 != "chamfer"]
        radii = [_num((s.get("p") if isinstance(s.get("p"), dict) else s).get("r")) for s in edges]
        want = next((f.get("r_mm") for f in contract["fillets"] if f.get("r_mm")), None)
        if not edges:
            bad.append({"what": "fillet", "brief": contract["fillets"][0].get("quote"),
                        "recipe": "no fillet step",
                        "why": "the brief names a fillet; the recipe has no fillet step"})
            checked["fillet"] = "mismatch"
        elif want is not None and not any(r is not None and abs(r - float(want)) <= 0.01 for r in radii):
            bad.append({"what": "fillet", "brief": f"fillet {want:g} mm",
                        "recipe": ", ".join(f"{r:g} mm" for r in radii if r is not None) or "no radius",
                        "why": "the brief states this fillet radius; the recipe uses another (or none)"})
            checked["fillet"] = "mismatch"
        else:
            checked["fillet"] = "ok"

    if not (contract.get("holes") or contract.get("patterns") or contract.get("pockets")
            or contract.get("fillets") or contract.get("bolt_patterns") or contract.get("flanges") or mat):
        return {"status": "not_stated", "mismatches": [], "checked": checked,
                "counts": {"expected": expected, "found": total},
                "note": "the brief names dimensions only; there is no feature to compare"}
    hard = [m for m in bad if not m.get("unverified")]
    status = ("mismatch" if hard else
              ("unverified" if "unverified" in checked.values() else "ok"))
    return {"status": status, "mismatches": bad, "checked": checked,
            "counts": {"expected": expected, "found": total}, "flanges": flange_evidence,
            "note": ("every feature the brief states is in the recipe, with the same numbers" if status == "ok" else
                     "the recipe cannot be checked against every feature the brief states" if status == "unverified"
                     else "the recipe is not the part the brief asked for; it is not validated and not exportable")}
