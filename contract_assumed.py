"""The recipe's own choices become rows of the contract (B.2 and B.3 of 11 Dec 2026).

A brief like `bikin braket` states no size at all, so before this the recipe's 60 x 40 x 5, its plate thickness, its
holes and its material lived only in the recipe. Every one of five different variants then passed against a single
contract row. The recipe now writes what it chose in `assumed`, and this module merges those rows into the locked
contract, labelled `assumed`, with a source, so the judge measures them exactly like the brief's own numbers.

The keyway is the one row with a standard behind it: ANSI B17.1 for an inch shaft, DIN 6885-1 for a metric one
(`keyways.py`). A keyway that does not match the table row for this shaft fails with the row it should have used,
and the row names the key and the keyseat depth the standard cuts there (K1 of 12 Dec 2026).
Nothing is invented: a row without a reason keeps it, flagged, and the panel shows it as a warning.
"""
from __future__ import annotations

import re

import keyways
import materials
from physics import standards_rows
from read_contract import TO_MM, _unit_key


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _to_mm(value, unit) -> float | None:
    v, u = _num(value), _unit_key(unit)
    if v is None:
        m = re.fullmatch(r"\s*[RrØ⌀ø]\s*(\d+(?:[.,]\d+)?)\s*", str(value or ""))
        return float(m.group(1).replace(",", ".")) if m else None
    if u in ("", "none", "null") or u not in TO_MM:
        return v
    return round(v * TO_MM[u], 6)


DIAMETER = ("diameter", "diameter", "\u00d8", "\u2300", "dia")
KEYWAY_WORDS = ("keyway", "key way", "key slot", "keyseat", "key seat", "alur pasak", "pasak")


def _keyway_row(row: dict, name: str) -> bool:
    """Is this `assumed` row part of the keyway? Its own words or its kind say so (P2 of 12 Dec 2026)."""
    words = f"{name} {row.get('kind') or ''}".lower()
    return any(w in words for w in KEYWAY_WORDS)


def _material_word(contract: dict, recipe: dict) -> str | None:
    """The material the contract states, else the word the recipe wrote in `material` (P3 of 12 Dec 2026).

    An `assumed` material row may point at the part's material instead of writing it ("enclosure material" with
    `value: null`). The designation then lives in the contract's own row, or in the recipe's `material` field, and
    that is what the table is asked about; a placeholder name resolves to nothing.
    """
    for item in (contract or {}).get("items") or []:
        if isinstance(item, dict) and item.get("kind") == "material":
            word = str(item.get("value") or item.get("quote") or "").strip()
            if word:
                return word
    return str((recipe or {}).get("material") or "").strip() or None


def shaft_of(contract: dict) -> tuple:
    """-> (shaft_mm, shaft_in) from the contract's own rows: the diameter a keyway sits on.

    A brief that states both a 2 in diameter and a 10 in length writes two rows that name the shaft. The diameter
    row is the one a keyway sits on, so a row that says `diameter` (or Ø) wins over a row that says only `shaft`;
    with no such row the largest shaft size is used, as before. K2 (11 Dec 2026) read the 254 mm length as the
    diameter and rejected the standard 12.7 x 6.35 keyway for a 2 in shaft.
    """
    allrows, diam = [], []
    for item in (contract or {}).get("items") or []:
        words = " ".join(str(item.get(k) or "") for k in ("quote", "target", "note", "value")).lower()
        if not any(w in words for w in ("shaft", "poros", "axle")):
            continue
        v = _num(item.get("value_mm"))
        if v is None:
            continue
        row = (v, str(item.get("unit") or ""))
        allrows.append(row)
        if any(w in words for w in DIAMETER):
            diam.append(row)
    rows = diam or allrows
    if not rows:
        return None, None
    v, unit = max(rows, key=lambda r: r[0])
    inch = v / 25.4 if ("in" in unit.lower() or '"' == unit) else None
    # Only a shaft the brief writes in inches uses the ANSI table; a metric shaft always uses DIN 6885-1.
    return v, inch


def _keyway_sizes(row: dict) -> list:
    out = []
    for key in ("value", "width", "height", "size"):
        v = row.get(key)
        if isinstance(v, (list, tuple)):
            out += [_num(x) for x in v]
        elif _num(v) is not None:
            out.append(_num(v))
    return [v for v in out if v is not None]


def merge(contract: dict, recipe: dict) -> tuple:
    """-> (contract with the assumed rows added, rejected rows).

    A rejected row is not in the contract: the job gets a red row that says why (a keyway off the standard table, a
    row with no value), instead of a measured pass on a number nobody can source.
    """
    base = dict(contract or {})
    items = [dict(i) for i in base.get("items") or [] if isinstance(i, dict)]
    seen = {str(i.get("id")) for i in items}
    rows = (recipe or {}).get("assumed")
    rows = rows if isinstance(rows, list) else []
    shaft_mm, shaft_in = shaft_of(base)
    # P2 of 12 Dec 2026: the keyway rows of one recipe are one keyway. k2 wrote the width on one `assumed` row and
    # the depth on the next; matching each row on its own rejected both, though each number is the table's own.
    keyway_rows = [(n, row) for n, row in enumerate(rows)
                   if isinstance(row, dict) and _keyway_row(
                       row, " ".join(str(row.get(k) or "") for k in ("quote_or_name", "name")))]
    keyway = None
    if keyway_rows:
        sizes = []
        for _n, row in keyway_rows:
            sizes += _keyway_sizes(row)
        keyway = keyways.match(sizes, shaft_mm, shaft_in)
    added, rejected = [], []
    for n, row in enumerate(rows):
        if not isinstance(row, dict):
            rejected.append({"why": f"assumed row {n + 1} is not an object with kind, quote_or_name and value",
                             "row": row})
            continue
        name = " ".join(str(row.get(k) or "") for k in ("quote_or_name", "name")).strip()
        kind = str(row.get("kind") or "").strip().lower()
        if not name or not kind:
            # S1.4 of 11 Dec 2026: an `assumed` row that is not a contract row (no `kind`, no `quote_or_name` - e.g.
            # the old `{field, value, why, source}` shape) rejects the recipe with a message. It used to be skipped
            # in silence, so a writer could put a size in `assumed` and have it ignored.
            rejected.append({"why": (f"assumed row {n + 1} has no kind and quote_or_name"
                                     + (f" (field {row.get('field')!r})" if row.get("field") else "")
                                     + ": write kind and quote_or_name, or put the number in the contract"),
                             "row": row})
            continue
        words = name.lower()
        if not kind:
            kind = ("feature" if any(w in words for w in ("keyway", "pocket", "hole", "alur", "saku", "lubang"))
                    else "shape" if any(w in words for w in ("fillet", "chamfer", "radius"))
                    else "material" if "material" in words else "dimension")
        iid = str(row.get("id") or f"a{n + 1}")
        while iid in seen:
            iid += "*"
        value, unit = row.get("value"), row.get("unit") or "mm"
        value_mm = _to_mm(value, unit) if kind != "material" else None
        why = str(row.get("why") or "").strip()
        raw_source = row.get("source")
        source_obj = raw_source if isinstance(raw_source, dict) else None
        source = (str(source_obj.get("name") or "").strip() if source_obj is not None
                  else str(raw_source or "").strip())
        item = {"id": iid, "kind": kind, "quote": name, "value": value, "unit": unit,
                "value_mm": value_mm, "target": str(row.get("target") or "part"),
                "note": why, "source": "recipe", "label": "assumed",
                "assumed_why": why or "dipilih Claude, sumber tidak disebut (peringatan)",
                "assumed_source": source or None,
                "unlabelled": not (why and (source or source_obj is not None))}
        if source_obj is not None:
            # L2 of 15 Dec 2026: keep the structured source for provenance.py. An unaccountable source
            # (no name, or no quote) stays on the row as assumed; it is never promoted to given.
            item["assumed_source_obj"] = dict(source_obj)
        if kind == "material":
            written = str(value or "").strip()
            got = materials.resolve(written) if written else {"known": False}
            if not got.get("known"):
                # P3 of 12 Dec 2026: the row names a placeholder ("enclosure material") or nothing at all; the
                # designation the brief states (or the recipe's own `material`) is what the table can resolve.
                word = _material_word(base, recipe)
                if word:
                    alt = materials.resolve(word)
                    if alt.get("known"):
                        written, got = word, alt
            item["value"] = written or str(name)
            item["resolved"] = got
            item["known"] = bool(got.get("known"))
        if _keyway_row(row, name):
            match = keyway or {"ok": False, "why": "the recipe states no keyway width and height"}
            if not match.get("ok"):
                rejected.append({"why": match.get("why") or "the keyway is not a standard size", "row": row})
                continue
            item["kind"] = "feature"
            item["value"] = "keyway"
            item["value_mm"] = None
            item["assumed_why"] = match["source"]
            item["assumed_source"] = match["source"]
            item["unlabelled"] = False
            # K1 of 12 Dec 2026: the row carries the key the standard gives for this shaft, with the keyseat depth
            # its own table states (ANSI: half the key's height; DIN: the t1 column), not a mixed column.
            table = match.get("keyway") or {}
            item["keyway"] = {k: table.get(k) for k in ("width_mm", "height_mm", "keyseat_mm", "label")}
        seen.add(iid)
        added.append(item)
    # P2 of 13 Dec 2026: a brief that names a standard size ("lubang tap M6", "baut M6", "Ø20 H7", "bearing
    # 6204", "O-ring 20 x 2,5", "ISO 2768-m") gets the table's own row here, labelled `assumed` with the table as
    # its source. The tap drill is a `dimension`, so the judge measures the hole; the rest are `standard` rows that
    # are shown with their table and never claimed as measured.
    for item in standards_rows.items(str(base.get("brief_text") or "")):
        iid = str(item["id"])
        while iid in seen:                     # a brief may state the same M6 twice: one row, not two
            iid += "*"
        seen.add(iid)
        added.append(item if iid == item["id"] else {**item, "id": iid})
    out = dict(base)
    out["items"] = items + added
    out["assumed_rows"] = added
    out["assumed_rejected"] = rejected
    return out, rejected
