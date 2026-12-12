"""The locked contract: Claude reads the whole brief, code validates every item, nothing silent gets through.

Part 1 of the 6 Dec 2026 order ("Claude mendesain, Idris jadi mata dan hakim"). The old reader
(`design_flow.read`) and the old contract (`brief_contract.from_brief`) were regexes over the first paragraph:
inches were not converted, "8 x M6" became 8 mm, a summary replaced the brief, and a whole number could vanish
without anything noticing. This module keeps the brief's own text (`brief_text`, never rewritten) and turns
Claude's answer into a list of items:

    {id, kind, quote, value, unit, value_mm, target, note}

Code, not Claude, enforces the rules the order names:

  * `quote` is an exact substring of `brief_text` (a false quote is rejected and Claude is asked again);
  * the item's own number appears in its quote;
  * units are converted by code (in/inch/" x25.4, ft x304.8, cm x10, m x1000) and the original value and unit are
    kept next to `value_mm`;
  * `count` never carries a length unit and is never mapped onto a length;
  * a fastener size is mapped by `hole_sizes` (M8 -> the ISO 273 medium clearance hole, with its source);
  * every number in the brief is covered by an item's quote, or written in `ignored` with a reason; an uncovered
    number fails the read (this is the K4 case: all numbers dropped from the contract);
  * the shapes the brief asks for (L bracket, U-channel, 90 degree bend, keyway, a fillet radius) must be items
    of their own, because they are checked later against the geometry;
  * an obvious physical conflict is recorded as a `conflict`, never as a reason to delete the brief;
  * a material is resolved through `materials.py`; a missing grade is labelled `assumed` with the reason;
  * the reply language follows the brief.

A validated contract is locked: `contract["hash"]` is the hash of the brief and its items, and
`verify_locked()` refuses a contract whose items changed after the lock. The design may not edit the contract.
"""
from __future__ import annotations

import hashlib
import json
import re

import brief as brief_mod
import hole_sizes
import materials


TO_MM = {
    "mm": 1.0, "millimeter": 1.0, "millimetre": 1.0, "millimeters": 1.0,
    "cm": 10.0, "centimeter": 10.0, "centimetre": 10.0, "centimeters": 10.0,
    "m": 1000.0, "meter": 1000.0, "metre": 1000.0, "meters": 1000.0,
    "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4, "\u2033": 25.4, "''": 25.4,
    "ft": 304.8, "foot": 304.8, "feet": 304.8, "'": 304.8,
}
LENGTH_UNITS = tuple(TO_MM)
COUNT_UNITS = ("", "pcs", "pc", "piece", "pieces", "x", "off", "places", "titik")

KINDS = ("dimension", "count", "feature", "shape", "position", "material", "process", "standard", "language",
         "name", "report", "output", "load", "safety_factor")

# Phase 3 of 12 Dec 2026: a load is a force the brief states, in the brief's own unit. A torque (Nm) is read as a
# load too - the static solver takes a force on a face, so `design_fea` reports a torque `not_checked` with that
# reason instead of turning it into a force nobody stated.
LOAD_UNITS = ("n", "newton", "newtons", "kn", "kilo newton", "kg", "kgf", "nm", "n m", "n.m")

# P3 of 12 Dec 2026: two sentences a brief may hold are not sizes of the part. "Report which dimensions were
# modeled and whether DFM or FEA ran" is an instruction to answer (kind `report`: shown, and it never decides
# `done`; the answer carries the three lists, A.7). "Create an editable 3-axis CNC mechanical enclosure" asks for a
# property of the output - a feature tree the engineer can edit - so it is kind `output`, and it passes when the
# variant carries that tree. Both used to be `feature` rows with no size, so no checker could measure them.
REPORT_ASK = re.compile(r"\b(?:report|laporkan|laporan|sebutkan)\b", re.I)
OUTPUT_ASK = re.compile(r"\beditable\b|\bedit(?:ed|able)?\b\s+feature|\bfeature\s+tree\b", re.I)

# A.4 of 11 Dec 2026: a word that names the part ("mechanical enclosure", "bracket", "braket", "shaft") is not a
# shape the geometry can be measured against. The reader may send it as a shape or a feature; code turns it into
# `kind: "name"`, which the panel shows as "nama part, tidak diukur" and which never decides `done`. A shape that can
# be measured ("L", "U channel", "tube", a flange with a diameter) stays a shape.
# Only a word no checker can measure: a bracket, a plate and a shaft have their own measured branch, and a flange or
# a pocket is a shape with a size, so those stay shapes.
PART_NAMES = {"mechanical enclosure", "enclosure", "behuizing", "part", "bagian", "komponen"}
MEASURABLE_WORDS = ("bracket", "braket", "plate", "pelat", "shaft", "poros", "flange", "flens", "pocket",
                    "keyway", "fillet", "gear", "box", "housing", "kotak")

# Every item kind that is a size: these are the ones `value_mm` is computed for. `count` is deliberately absent.
SIZED = ("dimension", "position", "feature", "shape")

# A shape the brief asks for has to be an item of its own: the geometry check in Part 3 has nothing to test
# otherwise, and "L bracket" read as a flat plate was exactly the K1 false pass.
SHAPE_PATTERNS = (
    ("L bracket", re.compile(r"\b(?:l[\s-]?(?:shaped|shape|bracket|braket)|braket\s+l|siku)\b", re.I)),
    ("U channel", re.compile(r"\bu[\s-]?channel\b|\bchannel\s+u\b|\bkanal\s+u\b", re.I)),
    ("90 deg bend", re.compile(r"\b(?:bend|tekuk|bent)\b[^.\n]{0,20}\b90\s*(?:°|deg|degrees?)\b"
                               r"|\b90\s*(?:°|deg|degrees?)\b[^.\n]{0,20}\b(?:bend|tekuk)\b", re.I)),
    ("keyway", re.compile(r"\bkeyways?\b|\bkey\s+slot\b|\balur\s+pasak\b|\bpasak\b", re.I)),
    ("pocket", re.compile(r"\bpockets?\b|\bsaku\b|\brecess(?:es)?\b", re.I)),
    ("fillet", re.compile(r"\bR\s*\d+(?:[.,]\d+)?\b|\bfillets?\b|\bfilets?\b|\bradius\b", re.I)),
    ("flange", re.compile(r"\bflanges?\b|\bflens\b", re.I)),
)

# K4 of 6 Dec 2026: a shape the brief names in its own words ("braket L") may be written in the item's `value`
# with the canonical term ("L bracket"). The quote still has to be the brief's exact substring, so this only lets
# the value speak the vocabulary the geometry check uses; it never invents a shape the brief does not state.
SHAPE_ALIASES = {
    "l bracket": "L bracket", "l": "L bracket", "l shaped": "L bracket", "l shape": "L bracket",
    "l shaped bracket": "L bracket", "bracket l": "L bracket", "angle bracket": "L bracket",
    "u channel": "U channel", "u": "U channel", "channel u": "U channel", "u shaped": "U channel",
    "u shape": "U channel", "u profile": "U channel",
    "90 deg bend": "90 deg bend", "bend 90": "90 deg bend", "right angle bend": "90 deg bend",
    "keyway": "keyway", "key slot": "keyway", "slot": "keyway",
    "pocket": "pocket", "recess": "pocket", "saku": "pocket",
    "fillet": "fillet", "radius": "fillet",
    "flange": "flange", "flens": "flange",
}


def _norm_words(text) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _part_name(it: dict) -> bool:
    """Is this item only the name of the part, with no size and no measurable shape word?"""
    if str(it.get("kind")) not in ("dimension", "feature", "shape"):
        return False
    value = _norm_words(it.get("value"))
    quote = _norm_words(it.get("quote"))
    if not value or re.search(r"\d", str(it.get("value") or "")):
        return False
    if canonical_shape(value) or any(w in value or w in quote for w in MEASURABLE_WORDS):
        return False
    return value in PART_NAMES or (quote in PART_NAMES and not re.search(r"\d", str(it.get("quote") or "")))


def canonical_shape(value) -> str | None:
    """The canonical name of a shape term the reader may use in `value`, or None when it is not one."""
    return SHAPE_ALIASES.get(_norm_words(value))


def _canonical_shape_ok(value, quote: str) -> bool:
    """Is `value` the canonical name of a shape whose own words are in the (exact) quote?"""
    name = canonical_shape(value)
    if not name:
        return False
    for known, pat in SHAPE_PATTERNS:
        if known == name and pat.search(str(quote or "")):
            return True
    return False


def _value_ok(kind: str, value, quote: str) -> bool:
    """K4: is this `value` allowed next to this exact quote?

    `quote` is the brief's own words and never changes. `value` is the solver's vocabulary:

      * a value that carries numbers (a size, a bolt size, a count, two coordinates "20, 25") is accepted only
        when every one of its numbers is written in the quote;
      * a `shape` or `feature` value with no number is the name of a feature ("L bracket", "keyway",
        "bolt hole circle pattern"): it may be the canonical term even when the brief says it another way
        ("braket L"), because the quote already proves the brief states it;
      * a `position` with no number is a datum word ("center"); the quote is what places it.

    A false quote is still rejected before this runs.
    """
    q = str(quote or "")
    nums = numbers_in(str(value))
    if nums:
        return all(_appears(n, q) for n in nums)
    if kind in ("shape", "feature", "position"):
        return bool(str(value or "").strip())
    return _appears(value, q)


_NUM = re.compile(r"(?<![\w.])[-−]?\d+(?:[.,]\d+)?")
_DESIGNATION = re.compile(r"\b(?:[MR]|Ø|⌀|ø)\s*\d+(?:[.,]\d+)?", re.I)
_ENVELOPE = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)", re.I)
_THREAD_WORDS = re.compile(r"\b(?:tapped|threaded|thread|ulir|berulir)\b", re.I)

SYSTEM = """You are IDRIS's reader. You read ONE engineering brief and turn it into a contract: a list of items
that say what the brief asks for. You never design, never choose sizes, and never rewrite the brief.

Answer with ONE JSON object, no prose and no markdown fence:
{"language": "en|id|...",
 "items": [{"id": "d1", "kind": "dimension", "quote": "3 mm thick", "value": 3, "unit": "mm",
            "target": "plate", "note": ""}],
 "ignored": [{"text": "2026", "reason": "a date, not a size"}]}

Rules, all checked by code after you answer:
- `quote` MUST be an exact substring of the brief, copied character for character. A quote that is not in the
  brief is rejected and you are asked again.
- The item's own number MUST appear in its quote.
- Write the number as the brief writes it, with the brief's own unit; do not convert (code converts). "2 in" is
  value 2, unit "in". "M8" is value "M8" with unit null.
- `kind` is one of: dimension, count, feature, shape, position, material, process, standard, language, report,
  output.
- A sentence that asks for a report ("report which dimensions were modeled and whether DFM or FEA ran") is one
  `kind: "report"` item, not a feature: it is an instruction, not a size of the part.
- A property of the output ("editable", "editable feature tree") is one `kind: "output"` item: it describes what
  the design hands back, not a shape the kernel measures.
- A `count` is how many of something (holes, pockets, parts). Its unit is null and it is never a length.
- A bolt size ("M8", "M6") is written as the brief writes it: code maps it to the ISO 273 clearance hole and
  cites the source. The brief named the bolt, not the hole.
- Every shape the brief asks for is its own item with kind "shape" or "feature": an L bracket, a U-channel,
  a 90 degree bend, a keyway, a pocket, a fillet radius ("R5").
- Every position the brief states is a "position" item with the two numbers and their datum in `target`.
- The material and its grade, the process, and any standard are items with the brief's own words.
- A load the brief states ("menahan 500 N", "beban 50 kg", "torsi 20 Nm") is ONE item with `kind: "load"`: the
  number in `value`, the brief's own unit in `unit`, and a quote that says where it acts. A safety factor the brief
  states is `kind: "safety_factor"`, its number in `value` and no unit. Do not invent a load, a direction, a
  support or a safety factor the brief does not state.
- Every number in the brief must be inside the quote of some item, or listed in `ignored` with a real reason.
  Do not drop a number to make the brief simpler.
- If two stated numbers physically conflict (a Ø200 hole in a 100 x 60 plate), write a normal item for each and
  add "conflict": {"items": ["d1", "d2"], "why": "..."} to the object. Never delete a stated number.
- Do not invent a size, a material, a process or a grade the brief does not state."""


def _num(text) -> float | None:
    if isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        return float(text)
    try:
        return float(str(text).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def _fmt(v: float) -> list[str]:
    """The ways a number can be written in a brief: 110, 110.0, 6.6, .5, 0,5."""
    out = {f"{v:g}", f"{v:.10g}"}
    if float(v).is_integer():
        out.add(str(int(v)))
    try:
        out.add(str(v))
    except Exception:
        pass
    return [s for s in out if s]


def _appears(value, quote: str) -> bool:
    """Is the item's own value written in its quote?"""
    q = str(quote or "")
    if hole_sizes.is_designation(value):
        return bool(re.search(r"\bM\s*" + re.escape(re.sub(r"[^0-9.,]", "", str(value))), q, re.I))
    v = _num(value)
    if v is None:
        return str(value or "") in q
    # A digit may sit after a designation letter or a diameter mark ("R5", "Ø110", "T6"), never inside a longer
    # number ("6" must not match the 6 of 316 or 1.6).
    for form in _fmt(v):
        if re.search(r"(?<![0-9.])" + re.escape(form) + r"(?![0-9])", q):
            return True
    # 0.5 written as ".5", 5 written as "5,0" in an Indonesian brief
    return bool(re.search(r"(?<![0-9.])" + re.escape(f"{v:g}".replace(".", ",")) + r"(?![0-9])", q))


def numbers_in(text: str) -> list[str]:
    """Every number the text writes, in the order it writes them: plain numbers and the digits of M6 / R5 / Ø200."""
    t = str(text or "")
    rows = []
    for m in _NUM.finditer(t):
        tok = m.group(0).replace("−", "-").replace(",", ".")
        try:
            rows.append((m.start(), f"{float(tok):g}"))
        except ValueError:
            continue
    for m in _DESIGNATION.finditer(t):
        tok = re.sub(r"[^0-9.,]", "", m.group(0)).replace(",", ".")
        try:
            rows.append((m.start(), f"{float(tok):g}"))
        except ValueError:
            continue
    rows.sort(key=lambda r: r[0])
    return [r[1] for r in rows]


def _brief_length_unit(text: str) -> str | None:
    """The length unit the brief itself writes most often (mm, in, ...), or None when it writes none.

    Used only for a number the brief leaves without a unit in a brief that is otherwise in one unit ("tinggi 60"
    beside "pelat baja 3 mm"): the unit is then labelled `assumed` with the reason, never passed off as given.
    """
    counts: dict = {}
    for m in re.finditer(r"(?<![\w.])\d+(?:[.,]\d+)?\s*(mm|cm|m|in|inch|inches|ft|feet|\"|'')\b",
                         str(text or ""), re.I):
        u = _unit_key(m.group(1))
        if u in TO_MM:
            counts[u] = counts.get(u, 0) + 1
    if not counts:
        # IDRIS works in millimetres and every brief it is asked in is metric unless it says otherwise: a brief
        # that writes "120x80x60" with no unit at all is read as mm, labelled `assumed` (`_unit_reason`).
        return "mm"
    return max(counts, key=lambda k: counts[k])


def _brief_writes_a_unit(text: str) -> bool:
    return bool(re.search(r"(?<![\w.])\d+(?:[.,]\d+)?\s*(mm|cm|m|in|inch|inches|ft|feet|\"|'')\b",
                          str(text or ""), re.I))


def _unit_key(unit) -> str:
    return str(unit or "").strip().lower().replace("″", '"')


def _convert(value, unit) -> tuple:
    """-> (value_mm or None, error or None). Code converts; an unknown length unit is an error, never a guess."""
    u = _unit_key(unit)
    if u in COUNT_UNITS:
        # "R5" is a radius and "Ø110" a diameter: the brief states the size with a mark, code reads the number.
        m = re.fullmatch(r"\s*[RrØ⌀ø]\s*(\d+(?:[.,]\d+)?)\s*", str(value or ""))
        if m:
            return round(float(m.group(1).replace(",", ".")), 6), None
        return None, None
    if u not in TO_MM:
        return None, f"the unit '{unit}' is not a length IDRIS converts"
    v = _num(value)
    if v is None:
        return None, f"'{value}' is not a number"
    return round(v * TO_MM[u], 6), None


def _has_checker(it: dict) -> bool:
    """Does `contract_check` have a branch that measures this item from its own words? (A.1 of 11 Dec 2026.)

    The branches there are named by these words: a pocket, a keyway, a through hole, corner fastener holes, a
    chamfer, a fillet, a flange, an enclosure, a plate or bracket, a box, a shaft, a gear. The list here is only a
    door: the measurement itself is still made by `contract_check`.
    """
    words = " ".join(str(it.get(k) or "") for k in ("quote", "note", "target", "value")).lower()
    if str(it.get("kind")) == "shape":
        return any(w in words for w in (
            "pocket", "saku", "keyway", "alur", "l bracket", "l-shaped", "u channel", "u-channel", "kanal u",
            "bend", "tekuk", "fillet", "radius", " r", "flange", "flens", "shaft", "poros", "gear", "gigi",
            "enclosure", "behuizing", "bracket", "braket", "plate", "pelat", "box", "kotak", "housing"))
    return any(w in words for w in (
        "pocket", "saku", "keyway", "alur", "through", "tembus", "corner", "sudut", "chamfer", "fillet",
        "radius", "flange", "flens", "hole", "lubang", "bolt", "fastener", "baut"))


def _settle_labels(items: list[dict], brief_text: str) -> list[dict]:
    """B.1 and G1 of 11 Dec 2026: code decides `given`, not Claude, and it decides both ways.

    An item is `given` only when the number it states is written in the brief. A number that does not appear is
    `assumed`, with a reason and a `source`; an item that states no number at all ("keyway", "bracket") is a choice,
    so it is `assumed` too and the panel marks it as a number with no source. This closes the keyway labelled `given`
    (brief 2) and the brief's own 60 / 40 labelled `assumed` (brief 1).

    K3 of 12 Dec 2026: the one exception is a feature the brief names **and** sizes in another of its own rows. "a
    Ø15 mm through hole" is read as a Ø15 row and a "through hole" row; the Ø15 is the brief's own number, and it is
    the size that feature has, so the second row is `given` too, not a choice. A feature with no sized row behind it
    (brief 2's "keyway") is still the recipe's choice, so it stays `assumed`.
    """
    brief_nums = set(numbers_in(brief_text))
    sized: list[dict] = []
    for it in items:
        if str(it.get("kind")) not in SIZED or it.get("bolt"):
            continue                    # a bolt size is mapped to its ISO 273 hole below, and stays `assumed`
        nums = numbers_in(str(it.get("value") or ""))
        sized.append(it)
        if nums and all(n in brief_nums for n in nums):
            it["label"] = "given"
            it.pop("unlabelled", None)
            continue
        it["label"] = "assumed"
        if not str(it.get("assumed_why") or "").strip():
            it["assumed_why"] = "Chosen by Claude; no source was stated" if nums else (
                "A name with no number: the size is chosen by Claude and no source is stated")
            it["unlabelled"] = True
    given_quotes = [str(it.get("quote") or "").strip().lower() for it in sized
                    if it.get("label") == "given" and numbers_in(str(it.get("value") or ""))]
    for it in sized:
        quote = str(it.get("quote") or "").strip().lower()
        if it.get("label") != "assumed" or numbers_in(str(it.get("value") or "")) or not quote:
            continue
        if any(quote != q and quote in q for q in given_quotes):
            it["label"] = "given"
            it.pop("unlabelled", None)
            it.pop("assumed_why", None)
    return items


def _item_error(it: dict, brief_text: str, seen: set) -> str | None:
    if not isinstance(it, dict):
        return "an item is not an object"
    iid = str(it.get("id") or "").strip()
    if not iid:
        return "an item has no id"
    if iid in seen:
        return f"the id '{iid}' is used twice"
    kind = str(it.get("kind") or "").strip().lower()
    if kind not in KINDS:
        return f"the kind '{kind}' is not one of {', '.join(KINDS)}"
    quote = it.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        return f"{iid}: no quote"
    if quote not in brief_text:
        return f"{iid}: the quote is not a substring of the brief (quote: {quote[:120]})"
    if kind == "count":
        if str(it.get("unit") or "").strip().lower() not in COUNT_UNITS:
            return (f"{iid}: a count carries no length unit (unit: {it.get('unit')}); a count is never a size")
        if _num(it.get("value")) is None:
            return f"{iid}: a count needs a number"
        return None
    if kind == "name":
        return None                     # a part name carries no size and is never measured
    if kind == "load":
        # Phase 3 of 12 Dec 2026: the load is the brief's number and the brief's unit, never a converted guess.
        if _num(it.get("value")) is None:
            return f"{iid}: a load needs a number"
        if not _appears(it.get("value"), quote):
            return f"{iid}: the load {it.get('value')!r} does not appear in its quote"
        u = _unit_key(it.get("unit"))
        if u not in LOAD_UNITS:
            return (f"{iid}: a load carries its unit (N, kN, kg, kgf or Nm), not {it.get('unit')!r}; "
                    "a load with no unit cannot be applied")
        if _num(it.get("value")) <= 0:
            return f"{iid}: a load of {it.get('value')} is not a load"
        return None
    if kind == "safety_factor":
        if _num(it.get("value")) is None or _num(it.get("value")) <= 0:
            return f"{iid}: a safety factor needs a positive number"
        if not _appears(it.get("value"), quote):
            return f"{iid}: the safety factor {it.get('value')!r} does not appear in its quote"
        return None
    if kind in SIZED:
        if it.get("value") in (None, ""):
            if kind in ("shape", "feature", "position"):
                return None             # A.1: a feature with no value is still checked from its quote
            return f"{iid}: a {kind} needs its value"
        if not _value_ok(kind, it.get("value"), quote) and not (
                kind in ("shape", "feature") and _canonical_shape_ok(it.get("value"), quote)):
            return f"{iid}: the value {it.get('value')!r} does not appear in its quote"
        unit = it.get("unit")
        u = _unit_key(unit)
        if hole_sizes.is_designation(it.get("value")):
            return None                     # a bolt size is mapped to its hole below, not treated as a length
        if u in ("", "none", "null") or u in COUNT_UNITS:
            return None                     # a unitless number (a count of parts, an angle) is kept as written
        if u in ("deg", "°", "degree", "degrees", "rad"):
            return None
        mm, err = _convert(it.get("value"), unit)
        if err:
            return f"{iid}: {err}"
        if mm is not None and mm <= 0:
            return f"{iid}: a size of {mm:g} mm is not a size"
    return None


def _fastener(it: dict, brief_text: str) -> dict | None:
    """A bolt size -> the hole it needs (hole_sizes), with the label, the reason and the source."""
    size = it.get("value")
    if not hole_sizes.is_designation(size):
        for key in ("bolt", "size", "thread"):
            if hole_sizes.is_designation(it.get(key)):
                size = it[key]
                break
    if not hole_sizes.is_designation(size):
        return None
    quote = str(it.get("quote") or "")
    words = " ".join(str(x) for x in (it.get("note"), it.get("target"), quote) if x)
    got = hole_sizes.resolve(size, words, kind=("tapped" if _THREAD_WORDS.search(words) else None))
    if not got:
        return {"error": f"the fastener {size} is not in the IDRIS fastener table"}
    return got


def conflicts_of(items: list[dict], brief_text: str) -> list[dict]:
    """The obvious physical conflicts the order names: a hole bigger than the plate it is cut in.

    Only a stated hole diameter against a stated plate envelope. This is not a design critique; it is the case
    where both numbers cannot be true at once, and the brief still keeps both (the conflict is recorded, never
    repaired by deleting a number).
    """
    out = []
    env = _ENVELOPE.search(brief_text or "")
    if not env:
        return out
    a, b = _num(env.group(1)), _num(env.group(2))
    if not a or not b:
        return out
    small = min(a, b)
    # The conflict quotes the brief's own span ("100x60x5"), never a rewritten "100 x 60": the reader may not edit
    # the brief, and the report has to point at what the brief actually says.
    span = env.group(0)
    for it in items:
        if str(it.get("kind")) not in ("feature", "dimension"):
            continue
        d = _num(it.get("value_mm"))
        if d is None or d <= 0:
            continue
        looks_like_hole = bool(re.search(r"hole|lubang|bore|bor\b|Ø|⌀", " ".join(
            str(x) for x in (it.get("note"), it.get("target"), it.get("quote"))), re.I))
        if looks_like_hole and d >= small:
            # Both sides of the conflict are named: the hole and the plate it is cut in. D.1 of 11 Dec 2026 needs
            # both, so the question can offer a button for each side.
            plate_ids = [p.get("id") for p in items
                         if isinstance(p, dict) and p.get("id") != it.get("id")
                         and span and span in str(p.get("quote") or "")]
            out.append({
                "id": f"conflict:{it.get('id')}",
                "quote": it.get("quote"),
                "why": (f"the brief states a Ø{d:g} hole in a {span} plate: the hole is wider than the "
                        f"plate's {small:g} mm side, so both numbers cannot hold at once"),
                "items": [it.get("id")] + plate_ids,
                "label": "conflict",
                "changed": False,
            })
    return out


_MAT_STOP = {"a", "an", "the", "in", "of", "from", "with", "made", "using", "use", "and", "material",
             "bahan", "dari", "pakai", "menggunakan", "dengan", "terbuat", "for", "on", "at", "holds"}


def _material_item(brief_text: str) -> dict | None:
    """The material span the brief writes, found by the longest run of words the table knows.

    The quote is the brief's own words ("3 mm steel sheet", "EN AW-6082 T6"), never the table's spelling, so the
    contract's numbers are all covered by a real substring and a grade the brief states is never dropped.
    """
    text = str(brief_text or "")
    words = list(re.finditer(r"[A-Za-z0-9][A-Za-z0-9.\-/]*", text))
    found = []
    for n in (1, 2, 3, 4):
        for i in range(0, max(0, len(words) - n + 1)):
            chunk = words[i:i + n]
            first, last = chunk[0].group(0).lower(), chunk[-1].group(0).lower()
            if first in _MAT_STOP or last in _MAT_STOP:
                continue
            span = text[chunk[0].start():chunk[-1].end()]
            if len(span) > 48:
                continue
            got = materials.from_text(span)
            if got and got.get("known"):
                found.append((span, got, n, i))
    if not found:
        return None

    def rank(row):
        span, got, n, i = row
        grade_nums = set(numbers_in(str(got.get("grade") or "") + " " + str(got.get("name") or "")))
        has_grade_digit = bool(grade_nums & set(numbers_in(span)))
        return (0 if has_grade_digit else 1, n, i)

    span, got, _n, _i = sorted(found, key=rank)[0]
    return _material_row(span, got)


def _material_row(quote: str, got: dict) -> dict:
    return {"id": "material-code", "kind": "material", "quote": quote, "value": quote, "unit": None,
            "target": "part", "source": "code", "note": "", "resolved": got,
            "label": "given" if got.get("grade") else "assumed",
            "assumed_why": None if got.get("grade") else (
                f"the brief names {got.get('family') or got.get('name')} but not its grade; "
                f"{got.get('grade') or 'the grade'} is taken from the IDRIS material table"),
            "source_note": got.get("source")}


def _not_a_size(it: dict) -> str | None:
    """`report` or `output` when this row is not a size of the part, else None (P3 of 12 Dec 2026).

    Only a row with no value can be one: "R5 outer corners" carries 5 and stays a feature (and "3-axis" in the
    editable sentence is not a size, which is why the quote's own digits are not the test). A report instruction
    ("Report which dimensions were modeled ...") is never a row that decides `done`.
    """
    if str(it.get("kind")) not in ("feature", "shape", "dimension", "position"):
        return None
    if it.get("value") not in (None, "") or it.get("value_mm") is not None:
        return None
    quote = str(it.get("quote") or "")
    if REPORT_ASK.search(quote):
        return "report"
    if OUTPUT_ASK.search(quote):
        return "output"
    return None


def _resolved_material(written: str) -> dict:
    """Resolve a material the way the brief writes it: the whole span first, then the table's own aliases."""
    got = materials.from_text(written)
    if got and got.get("known"):
        return got
    return materials.resolve(written)


def validate(items: list, brief_text: str, ignored: list | None = None) -> dict:
    """Validate Claude's items against the brief. -> {ok, items, rejected, uncovered, missing, conflicts, material}.

    Pure and deterministic: no AI call, so a test can replay a recording and get the same verdict every time.
    """
    brief_text = str(brief_text or "")
    accepted, rejected, seen = [], [], set()
    for raw in items if isinstance(items, list) else []:
        err = _item_error(raw, brief_text, seen)
        if err:
            rejected.append({"item": raw if isinstance(raw, dict) else str(raw)[:120], "why": err})
            continue
        it = {k: raw.get(k) for k in ("id", "kind", "quote", "value", "unit", "target", "note")}
        for extra in ("count", "pcd", "pattern", "name", "at", "datum", "part", "grade"):
            if extra in raw:
                it[extra] = raw[extra]
        it["id"] = str(it["id"]).strip()
        it["kind"] = str(it["kind"]).strip().lower()
        seen.add(it["id"])
        it.setdefault("source", raw.get("source") or "claude")
        it["label"] = raw.get("label") or "given"
        if _part_name(it):
            # A.4: the name of the part is not a shape to measure.
            it["kind"] = "name"
            it["state"] = "named"
            it["label"] = "given"
            it["reason"] = "the name of the part, not a shape that can be measured"
        elif _not_a_size(it):
            # P3 of 12 Dec 2026: an instruction to report, or a property of the output, is not a feature row.
            it["kind"] = _not_a_size(it)
            it["reason"] = ("an instruction to report, not a property of the part" if it["kind"] == "report"
                            else "a property of the output, not a size the kernel measures")
            if it["kind"] == "report":
                it["state"] = "reported"
                it["label"] = "given"
        elif it["kind"] in ("shape", "feature", "position") and it.get("value") in (None, ""):
            # K4 + A.1 of 11 Dec 2026: Read does not fail over one shape without a value, and the item is not dropped
            # from the check either. `read` asks again (twice at most); a shape still without a value is kept, and the
            # judge checks it from its quote and note. Only an item no checker can read is `not_checked`.
            if _has_checker(it):
                it["checked_from_quote"] = True
            else:
                it["state"] = "not_checked"
                it["reason"] = (f"no checker matches this {it['kind']} item ({it.get('quote')!r}): "
                                "its words name nothing the kernel can measure")
        if raw.get("assumed_why"):
            it["assumed_why"] = raw["assumed_why"]
        if it["kind"] == "material":
            written = str(it.get("value") or it.get("quote") or "")
            got = _resolved_material(written)
            it["resolved"] = got
            it["known"] = bool(got.get("known"))
            if got.get("known") and not got.get("grade"):
                it["label"] = "assumed"
                it["assumed_why"] = (f"the brief names {written}, but not its grade; the IDRIS table's "
                                     f"{got.get('name')} is used and says so")
        if it["kind"] in SIZED:
            fast = _fastener(it, brief_text)
            if fast and fast.get("error"):
                rejected.append({"item": raw, "why": fast["error"]})
                continue
            if fast:
                it["value_mm"] = fast["d_mm"]
                it["bolt"] = fast["size"]
                it["hole_kind"] = fast["kind"]
                it["thread"] = bool(fast.get("thread"))
                it["label"] = "assumed"
                it["assumed_why"] = fast.get("assumed_why")
                it["d_source"] = fast.get("source")
            else:
                mm, _err = _convert(it.get("value"), it.get("unit"))
                it["value_mm"] = mm
                if (mm is None and it["kind"] in ("dimension", "position")
                        and _num(it.get("value")) is not None):
                    # The brief leaves this number without a unit ("tinggi 60" beside "pelat baja 3 mm"). The
                    # brief's own unit is used, labelled `assumed` with the reason, so the number is measurable
                    # and the contract still says where it came from.
                    unit = _brief_length_unit(brief_text)
                    if unit:
                        it["value_mm"] = round(_num(it["value"]) * TO_MM[unit], 6)
                        it["unit"] = unit
                        it["label"] = "assumed"
                        it["assumed_why"] = (f"the brief writes {it.get('value')} without a unit; "
                                              + (f"its other sizes are in {unit}, so {unit} is assumed"
                                                 if _brief_writes_a_unit(brief_text) else
                                                 f"IDRIS reads a unitless size as {unit}, and says so"))
        accepted.append(it)

    accepted = _settle_labels(accepted, brief_text)

    # The material the brief names must be in the contract even when Claude forgot it.
    mat = _material_item(brief_text)
    if mat and not any(i.get("kind") == "material" for i in accepted):
        accepted.append(mat)

    # The language is a fact about the brief, not a reading: code writes it when it is absent.
    lang = brief_mod.language(brief_text)
    if not any(i.get("kind") == "language" for i in accepted):
        first = (brief_text.strip().split(".")[0] or brief_text.strip())[:80]
        accepted.append({"id": "language-code", "kind": "language", "quote": first, "value": lang,
                         "unit": None, "target": "reply", "source": "code", "label": "given", "note": ""})

    # Coverage: every number in the brief inside an accepted quote, or `ignored` with a reason.
    covered = set()
    for it in accepted:
        if it.get("kind") == "language":
            continue                    # the language item's quote is a slice of the brief, not a reading
        covered.update(numbers_in(it.get("quote") or ""))
    ignored = [g for g in (ignored or []) if isinstance(g, dict)]
    ignored_nums = set()
    for g in ignored:
        if not str(g.get("reason") or "").strip():
            continue
        ignored_nums.update(numbers_in(g.get("text") or ""))
    uncovered = [n for n in numbers_in(brief_text) if n not in covered and n not in ignored_nums]

    # The shapes the brief asks for have to be items of their own.
    missing = []
    for name, pat in SHAPE_PATTERNS:
        if not pat.search(brief_text):
            continue
        has = any(it.get("kind") in ("shape", "feature") and pat.search(str(it.get("quote") or ""))
                  for it in accepted)
        if not has:
            missing.append({"what": name, "why": f"the brief asks for {name} and no item states it"})

    conflicts = conflicts_of(accepted, brief_text)
    declared = [it for it in accepted if it.get("source") == "conflict"]
    ok = not rejected and not uncovered and not missing
    return {"ok": ok, "items": accepted, "rejected": rejected, "uncovered": uncovered,
            "missing": missing, "conflicts": conflicts, "material": mat,
            "unread_shapes": [],
            "checked_from_quote": [i["id"] for i in accepted if i.get("checked_from_quote")],
            "declared_conflicts": declared,
            "counts": {"items": len(accepted), "rejected": len(rejected),
                       "numbers in brief": len(numbers_in(brief_text)), "uncovered": len(uncovered)}}


def digest(brief_text: str, items: list, ignored: list | None = None) -> str:
    """The contract's lock: a hash of the brief's exact text and the validated items, stable across runs."""
    body = json.dumps({"brief": str(brief_text or ""), "items": items, "ignored": ignored or []},
                      sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:32]


def build(brief_text: str, items: list, ignored: list | None = None, *, source: str = "claude",
          model: str | None = None, calls: int = 1) -> dict:
    """Validate, then lock. A contract that does not validate is returned with `state: "rejected"`."""
    verdict = validate(items, brief_text, ignored)
    lang = next((i["value"] for i in verdict["items"] if i.get("kind") == "language"), "en")
    contract = {
        "state": "locked" if verdict["ok"] else "rejected",
        "brief_text": str(brief_text or ""),
        "items": verdict["items"],
        "ignored": [g for g in (ignored or []) if isinstance(g, dict)],
        "conflicts": verdict["conflicts"] + verdict["declared_conflicts"],
        "language": lang,
        "source": source,
        "model": model,
        "read_calls": calls,
        "errors": ({"rejected": verdict["rejected"], "uncovered": verdict["uncovered"],
                    "missing": verdict["missing"]} if not verdict["ok"] else None),
        "counts": verdict["counts"],
        "unread_shapes": verdict.get("unread_shapes") or [],
    }
    contract["hash"] = digest(contract["brief_text"], contract["items"], contract["ignored"])
    return contract


def verify_locked(contract: dict) -> bool:
    """A locked contract whose items changed is not the contract any more (the design may not edit it)."""
    if not isinstance(contract, dict) or contract.get("state") != "locked" or not contract.get("hash"):
        return False
    return digest(contract.get("brief_text") or "", contract.get("items") or [],
                  contract.get("ignored") or []) == contract["hash"]


def safe_ask(provider=None, ask=None):
    """The one call a Read may make: Claude reads the whole brief, effort medium, room for the whole JSON."""
    if ask:
        return ask
    import llm

    prov = provider or (llm.provider_order() or ["claude"])[0]

    def _ask(system: str, user: str) -> str:
        # K6: the Read is design work, so it asks the design model (IDRIS_DESIGN_MODEL, default claude-sonnet-5-5),
        # with rule 8's adaptive thinking and output_config.effort=medium.
        text, _model = llm.call_provider(prov, system, user, max_tokens=16000, thinking="medium",
                                        model=llm.design_model(prov))
        return text
    return _ask


def _complaint(verdict: dict, unread: list | None = None) -> str:
    rows = []
    for r in verdict.get("rejected") or []:
        rows.append(f"- rejected: {r.get('why')}")
    if verdict.get("uncovered"):
        rows.append("- these numbers are in the brief but in no item (or ignored with a reason): "
                    + ", ".join(verdict["uncovered"]))
    for m in verdict.get("missing") or []:
        rows.append(f"- missing: {m.get('what')}")
    for iid in unread if unread is not None else verdict.get("unread_shapes") or []:
        rows.append(f"- no value: the shape item {iid} has no `value`. Give it the value in words (for example "
                    f"\"L bracket\" or \"U channel\"), keeping its quote an exact substring of the brief")
    return ("Your answer was rejected by the code that checks it. Fix exactly these and answer again, with the "
            "whole JSON object:\n" + "\n".join(rows))


def parse_answer(text: str) -> dict | None:
    import llm
    try:
        got = llm.extract_json(text)
        return got if isinstance(got, dict) else None
    except Exception:
        pass
    try:
        got = json.loads(text)
        return got if isinstance(got, dict) else None
    except Exception:
        return None


def read(brief_text: str, *, provider=None, ask=None, max_calls: int = 3, model: str | None = None) -> dict:
    """Claude reads the whole brief -> a validated, locked contract, or an honest failure (never invented).

    At most `max_calls` calls: the first answer and up to two corrections, which is K4 of 6 Dec 2026 (a shape with
    no value is asked again, twice at most). Every correction names all the rejections and every shape still
    without a value. Without a provider the answer is `ai_unavailable`: there is no regex design path here.
    """
    brief_text = str(brief_text or "").strip()
    if not brief_text:
        return {"state": "failed", "error": "the brief is empty", "contract": None, "calls": 0}
    if not ask and not provider:
        import llm
        if not llm.configured().get("claude"):
            return {"state": "ai_unavailable", "contract": None, "calls": 0,
                    "error": "Claude is not configured on the server (ANTHROPIC_API_KEY); no design is made from "
                             "regexes. The brief is kept and can be read again when Claude is available."}
    ask = safe_ask(provider, ask)
    user = "BRIEF (exact text; quote from it, do not rewrite it):\n<<<\n" + brief_text + "\n>>>"
    last = None
    # every answer that was not even a JSON object leaves no contract behind; the failure below still has to
    # report one field, so it starts as None rather than raising UnboundLocalError on the last iteration.
    contract = None
    for call in range(1, max(1, int(max_calls)) + 1):
        try:
            answer = ask(SYSTEM, user if call == 1 else user + "\n\n" + str(last))
        except Exception as e:
            import llm
            if isinstance(e, llm.LLMTimeout):
                # Part 3 of 10 Dec 2026: a call that passed its total limit is `ai_timeout`, with the stage, not
                # the same word as "no key". The Studio shows it and stops spinning.
                return {"state": "ai_timeout", "contract": None, "calls": call - 1, "stage": "read",
                        "error": f"Claude did not answer within {llm.ai_call_timeout_s():g} s at the read: "
                                 f"{str(e)[:200]}"}
            return {"state": "ai_unavailable", "contract": None, "calls": call - 1,
                    "error": f"Claude could not be reached ({type(e).__name__}: {str(e)[:200]})"}
        got = parse_answer(answer) if isinstance(answer, str) else (answer if isinstance(answer, dict) else None)
        if not isinstance(got, dict):
            last = "Your answer was not a JSON object. Answer with the JSON object only."
            continue
        import llm                        # the model that really answered (K6), when the call went through llm
        used = model or (llm.last_meta() or {}).get("model") or got.get("model")
        contract = build(brief_text, got.get("items") or [], got.get("ignored") or [],
                         source="claude", model=used, calls=call)
        if contract["state"] == "locked":
            # A conflict Claude declared in its own answer is kept, with the brief's two numbers.
            for c in got.get("conflict") or got.get("conflicts") or []:
                if isinstance(c, dict):
                    contract["conflicts"].append({"id": f"declared:{c.get('items')}", "label": "conflict",
                                                 "why": str(c.get("why") or "")[:300],
                                                 "items": c.get("items") or [], "changed": False})
            unread = contract.get("unread_shapes") or []
            if unread and call < max(1, int(max_calls)):
                # K4: a shape with `value: null` is asked again with the error, twice at most; the contract stays
                # open so the next answer can fill it. Only after the last call does the item become `not_checked`
                # (never a failed Read, never a silent drop).
                last = _complaint({}, unread)
                continue
            return {"state": "locked", "contract": contract, "calls": call, "error": None,
                    "unread_shapes": unread}
        last = _complaint(contract.get("errors") or {}, contract.get("unread_shapes"))
    return {"state": "failed", "contract": contract,
            "calls": max(1, int(max_calls)),
            "error": f"the read did not produce a contract after {max_calls} calls",
            "detail": (contract or {}).get("errors")}
