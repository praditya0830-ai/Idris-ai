"""B.4 of 11 Dec 2026 (S1): every size a recipe uses is a number the contract states, or one the recipe says why.

The gap this closes: a recipe can carry a size the brief never gave and the contract never locked. `bikin braket`
was called done with one contract row (19000 mm3) while the recipe's 60 x 40 x 5, its holes and its material were
only in the recipe. The gate merged `assumed` rows when the writer wrote them, but nothing checked that every
number in the steps was one of those rows - so a writer that wrote none still passed.

This module reads the numbers that decide the geometry out of the recipe's steps, and refuses the recipe before a
build when one of them is not in the contract, not in the recipe's `assumed` rows, and not explained in `derived`.

What counts as a size, and what does not:

  * counted: sketch outline (`points`, `w`, `h`, `d`), extrude/cut depth, hole diameter and blind depth, pattern
    count, hole diameter, PCD and spacing (`dx`, `dy`, `inset`), fillet radius, chamfer size, wall thickness;
  * not counted: where a feature sits or turns - `at`, `origin`, `z`, `start_deg`, `near`, `by`, `axis`, `angle`.
    A position may be placed; a size may not be invented. A position that really is a size (a hole inset from the
    edge) is written as a `derived` row, which this module reads.

`derived` is the recipe's own arithmetic, in words and numbers: "posisi lubang = inset 7 dari tepi". A number is
covered by a derived row when the row states the number, or when the row's words name it.
"""
from __future__ import annotations

import re

TOL_MM = 0.01

# The parameters that carry a size, per step type, from `cad_worker/schema.json`. A parameter not listed here is a
# placement (`at`, `origin`, `z`), a direction (`axis`, `angle`, `start_deg`) or a switch (`op`, `thru`).
SIZE_KEYS = {
    "sketch": ("points", "d", "w", "h"),
    "push": ("depth",),
    "extrude": ("depth",),
    "revolve": (),
    "hole": ("d", "depth"),
    "pattern": ("count", "d", "pcd", "dx", "dy", "inset", "depth"),
    "wall": ("t",),
    "fillet": ("r",),
    "chamfer": ("d",),
    "cut": ("depth",),
    "fuse": ("depth",),
    "translate": (),
}


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _walk(node, out: list, where: str, depth: int = 0) -> None:
    """Every positive number inside one parameter, with the words that say where it came from."""
    if depth > 4:
        return
    if isinstance(node, dict):
        for v in node.values():
            _walk(v, out, where, depth + 1)
    elif isinstance(node, (list, tuple)):
        for v in node:
            _walk(v, out, where, depth + 1)
    else:
        v = _num(node)
        if v is not None and v > 0:
            out.append((round(abs(v), 6), where))


def sizes_of(recipe: dict) -> list:
    """-> [(number_mm, where)] for every size the recipe's steps use, e.g. (40.0, "sketch w")."""
    out = []
    for step in (recipe or {}).get("steps") or []:
        if not isinstance(step, dict):
            continue
        kind = str(step.get("type") or "").strip().lower()
        p = step.get("p") if isinstance(step.get("p"), dict) else {}
        for key in SIZE_KEYS.get(kind, ()):
            if key in p:
                _walk(p[key], out, f"{kind} {key}")
    return out


def _iter_numbers(contract: dict):
    for item in (contract or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        for key in ("value_mm", "value"):
            v = _num(item.get(key))
            if v is not None:
                yield abs(v)


def _assumed_numbers(recipe: dict):
    for row in (recipe or {}).get("assumed") or []:
        if not isinstance(row, dict):
            continue
        for key in ("value", "value_mm"):
            v = row.get(key)
            if isinstance(v, (list, tuple)):
                for x in v:
                    n = _num(x)
                    if n is not None:
                        yield abs(n)
                continue
            n = _num(v)
            if n is not None:
                yield abs(n)


def _number_words(v: float) -> set:
    """The ways a number is written in prose: 7, 7.0, 7,00."""
    out = {f"{v:g}", f"{v:.2f}".rstrip("0").rstrip(".")}
    if float(v).is_integer():
        out.add(str(int(v)))
    return {w for w in out if w}


def _derived_rows(recipe: dict) -> list:
    got = (recipe or {}).get("derived")
    if isinstance(got, list):
        return [r for r in got if isinstance(r, (dict, str))]
    if isinstance(got, str) and got.strip():
        return [got]
    return []


def _derived_covers(recipe: dict, number: float) -> str | None:
    for row in _derived_rows(recipe):
        text = row if isinstance(row, str) else " ".join(str(row.get(k) or "") for k in ("why", "source", "note"))
        nums = []
        if isinstance(row, dict):
            for key in ("value", "numbers"):
                v = row.get(key)
                vals = v if isinstance(v, (list, tuple)) else [v]
                for x in vals:
                    n = _num(x)
                    if n is not None:
                        nums.append(abs(n))
            rest = {k: v for k, v in row.items() if k not in ("why", "source", "note")}
            sized = []
            _walk(rest, sized, "derived_value")
            nums += [n for n, _where in sized]
        if any(abs(n - number) <= TOL_MM for n in nums):
            return text.strip() or "derived"
        if any(re.search(r"(?<![\d.])" + re.escape(w) + r"(?![\d])", text) for w in _number_words(number)):
            return text.strip() or "derived"
    return None


def orphans(recipe: dict, contract: dict) -> list:
    """-> [{"number", "where", "why"}] for every size with no contract row, no `assumed` row and no `derived` note.

    The tolerance is the order's 0.01 mm: a recipe that writes 40.0 for the contract's 40 is the same size, and a
    recipe that writes 40.5 for it is not.
    """
    allowed = list(_iter_numbers(contract) or []) + list(_assumed_numbers(recipe) or [])
    out, seen = [], set()
    for number, where in sizes_of(recipe):
        if any(abs(number - a) <= TOL_MM for a in allowed):
            continue
        if _derived_covers(recipe, number):
            continue
        key = (number, where)
        if key in seen:
            continue
        seen.add(key)
        out.append({"number": number, "where": where,
                    "why": f"the number {number:g} ({where}) is not in the contract, in `assumed`, or in `derived`"})
    return out


def feedback(rows: list, limit: int = 8) -> str:
    """The sentence the recipe writer is given, naming every orphan number and where it sits."""
    rows = rows or []
    shown = [f"{r['number']:g} ({r['where']})" for r in rows[:limit]]
    more = "" if len(rows) <= limit else f" and {len(rows) - limit} more"
    return ("the numbers " + ", ".join(shown) + more
            + " are not in the contract or in `assumed`: put each one in an `assumed` row with a reason and a "
              "source (or explain the arithmetic in `derived`, e.g. \"posisi lubang = inset 7 dari tepi\"), "
              "and use the same value in the steps")
