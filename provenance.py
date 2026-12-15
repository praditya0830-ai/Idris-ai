"""Where a number came from, as an enum decided by code (Arya, 13 Dec 2026, rule 1).

Every row of a design contract carries `provenance`, one of:

    given                 the engineer wrote it in the brief
    standard:<name>       read from a standard's table IDRIS holds (ISO 273, ANSI B17.1, DIN 6885, AWS D1.1, ...)
    catalog:<source>      read from a catalogue or a materials table (bearing catalogue, the IDRIS materials table)
    assumed               chosen without a table behind it; the row says why
    computed              worked out by a solver, the kernel or a rule from other numbers

An outside brain may send an assumed row with a structured source:
`source: {kind: "standard"|"catalog", name, table|url, quote}`. A source is accountable only when it names
the source and carries its quote; then the row is `standard:<name>` or `catalog:<name>` (never `given`).
A missing name or an empty quote leaves the row `assumed`.

The enum is decided from the row's structured fields, never from the words a model wrote, so a label cannot be
pasted on. Two rules hold whatever the row says about itself:

  * a number that came from a table (`bolt` + `d_source`, `keyway`, a resolved material) is never `given`, even when
    the row's own `label` says so: the brief named the thing, the table gave the number;
  * `given` needs the brief: every number the row states is written in the brief, or, for a row with no number
    (a material, a process), its quote is in the brief. Otherwise the row is not `given`, whatever its label.

`stamp()` writes `provenance` on every row and corrects a `label` of `given` that the enum contradicts, keeping the
old label in `label_was` so the change is visible.
"""
from __future__ import annotations

import re

KINDS = ("given", "standard", "catalog", "assumed", "computed")

# standards whose name may appear in a source the code itself wrote (a table's own `source` field)
_STD = re.compile(r"\b(ISO\s?\d+(?:[-:]\d+)*|DIN\s?\d+|ANSI\s?[A-Z]?\d+(?:\.\d+)?|ASME\s?[A-Z]?\d+(?:\.\d+)?|"
                  r"AWS\s?D\d+\.\d+|EN\s?\d+(?:-\d+)*|ASTM\s?[A-Z]\d+|JIS\s?[A-Z]?\s?\d+)", re.I)
_NUM = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?")


# a count the brief writes as a word ("dua lubang", "two holes") is the brief's own number
_WORDS = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7, "delapan": 8,
          "sembilan": 9, "sepuluh": 10, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
          "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "single": 1, "pair": 2}


def _norm(n: str) -> str:
    n = n.replace(",", ".")
    return (n.rstrip("0").rstrip(".") or "0") if "." in n else n


def _nums(text, words: bool = False) -> list[str]:
    t = str(text or "")
    out = [_norm(n) for n in _NUM.findall(t)]
    if words:
        out += [str(v) for w, v in _WORDS.items() if re.search(rf"\b{w}\b", t, re.I)]
    return out


def _std_name(*texts) -> str | None:
    for t in texts:
        m = _STD.search(str(t or ""))
        if m:
            return re.sub(r"\s+", " ", m.group(1)).upper().replace("ISO ", "ISO ").strip()
    return None


def _in_brief(row: dict, brief: str) -> bool:
    """`given` needs the brief: its numbers are all written there, or (no number) its quote is."""
    if not brief:
        return False
    nums = _nums(row.get("value"))
    if nums:
        have = set(_nums(brief, words=True))
        return all(n in have for n in nums)
    quote = str(row.get("quote") or "").strip().lower()
    return bool(quote) and quote in brief.lower()


def _structured_source(row: dict):
    """-> (source dict, present). The source an outside brain wrote, if it wrote one as an object."""
    for key in ("assumed_source_obj", "source_obj", "source"):
        got = row.get(key)
        if isinstance(got, dict):
            return got, True
    return None, False


def _accountable(src: dict) -> tuple[str, str] | None:
    """-> (kind, name) only when the source names itself and quotes the value; otherwise None."""
    kind = str((src or {}).get("kind") or "").strip().lower()
    name = str((src or {}).get("name") or "").strip()
    quote = str((src or {}).get("quote") or "").strip()
    if kind in ("standard", "catalog") and name and quote:
        return kind, name
    return None


def of(row: dict, brief: str = "") -> str:
    """-> the provenance of one contract row (see the module doc)."""
    label = str(row.get("label") or "").lower()
    # 1. a number a table gave is the table's, never the brief's
    if row.get("bolt") and row.get("d_source"):
        return "standard:" + (_std_name(row.get("d_source")) or "fastener table")
    if isinstance(row.get("keyway"), dict) or ("keyway" in str(row.get("value") or "").lower()
                                               and row.get("assumed_source") and label != "given"):
        return "standard:" + (_std_name(row.get("assumed_source"), (row.get("keyway") or {}).get("label")) or "keyway table")
    res = row.get("resolved")
    if isinstance(res, dict) and res.get("known") and str(row.get("kind")) == "material":
        if _in_brief(row, brief) and label == "given":
            return "given"                   # the engineer named the grade; the table only adds its properties
        return "catalog:" + str(res.get("standard") or "IDRIS materials table")
    # 2. computed by a solver, the kernel or a rule
    if label in ("derived", "computed") or row.get("solver") or row.get("method"):
        return "computed"
    # 2b. a structured source from an outside brain: accountable only with a name and a quote, and never
    # `given` - a table or catalogue number is the source's, whatever label the row carries.
    src_obj, has_src = _structured_source(row)
    # A1 of 15 Dec 2026: a given/conflict number that is written in the brief stays the engineer's,
    # whatever source object is attached to it. Only a number that is not in the brief is downgraded.
    if has_src and label in ("given", "conflict") and _in_brief(row, brief):
        return "given"
    if has_src:
        got = _accountable(src_obj)
        return f"{got[0]}:{got[1]}" if got else "assumed"
    # 3. the brief's own number
    if label == "given" and _in_brief(row, brief):
        return "given"
    if label in ("given", "conflict") and str(row.get("kind")) in ("name", "report"):
        return "given"
    if label == "conflict":
        return "given" if _in_brief(row, brief) else "assumed"
    # 4. an assumed row whose source the code wrote from a table
    if label in ("assumed", "cited", "given"):
        src = row.get("assumed_source") or row.get("d_source")
        std = _std_name(src) if src and not row.get("unlabelled") else None
        if std:
            return "standard:" + std
        return "assumed"
    return "assumed"


def stamp(rows: list, brief: str = "") -> list:
    """Write `provenance` on every row; a `given` label the enum contradicts becomes `assumed`, with `label_was`."""
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        p = of(r, brief)
        r["provenance"] = p
        if str(r.get("label") or "") == "given" and p != "given":
            r["label_was"] = "given"
            r["label"] = "assumed"
            r["label_fixed_why"] = (f"labelled given, but the number came from {p}" if p != "assumed"
                                    else "labelled given, but the number is not written in the brief")
    return rows
