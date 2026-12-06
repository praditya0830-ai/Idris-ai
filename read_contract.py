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

KINDS = ("dimension", "count", "feature", "shape", "position", "material", "process", "standard", "language")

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
- `kind` is one of: dimension, count, feature, shape, position, material, process, standard, language.
- A `count` is how many of something (holes, pockets, parts). Its unit is null and it is never a length.
- A bolt size ("M8", "M6") is written as the brief writes it: code maps it to the ISO 273 clearance hole and
  cites the source. The brief named the bolt, not the hole.
- Every shape the brief asks for is its own item with kind "shape" or "feature": an L bracket, a U-channel,
  a 90 degree bend, a keyway, a pocket, a fillet radius ("R5").
- Every position the brief states is a "position" item with the two numbers and their datum in `target`.
- The material and its grade, the process, and any standard are items with the brief's own words.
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


def _unit_key(unit) -> str:
    return str(unit or "").strip().lower().replace("″", '"')


def _convert(value, unit) -> tuple:
    """-> (value_mm or None, error or None). Code converts; an unknown length unit is an error, never a guess."""
    u = _unit_key(unit)
    if u in COUNT_UNITS:
        return None, None
    if u not in TO_MM:
        return None, f"the unit '{unit}' is not a length IDRIS converts"
    v = _num(value)
    if v is None:
        return None, f"'{value}' is not a number"
    return round(v * TO_MM[u], 6), None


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
    if kind in SIZED:
        if it.get("value") in (None, ""):
            return f"{iid}: a {kind} needs its value"
        if not _appears(it.get("value"), quote):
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
            out.append({
                "id": f"conflict:{it.get('id')}",
                "quote": it.get("quote"),
                "why": (f"the brief states a Ø{d:g} hole in a {span} plate: the hole is wider than the "
                        f"plate's {small:g} mm side, so both numbers cannot hold at once"),
                "items": [it.get("id")],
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
        accepted.append(it)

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

    def _ask(system: str, user: str) -> str:
        text, _model = llm.call_provider(provider, system, user, max_tokens=16000, thinking="medium")
        return text
    return _ask


def _complaint(verdict: dict) -> str:
    rows = []
    for r in verdict.get("rejected") or []:
        rows.append(f"- rejected: {r.get('why')}")
    if verdict.get("uncovered"):
        rows.append("- these numbers are in the brief but in no item (or ignored with a reason): "
                    + ", ".join(verdict["uncovered"]))
    for m in verdict.get("missing") or []:
        rows.append(f"- missing: {m.get('what')}")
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


def read(brief_text: str, *, provider=None, ask=None, max_calls: int = 2, model: str | None = None) -> dict:
    """Claude reads the whole brief -> a validated, locked contract, or an honest failure (never invented).

    At most `max_calls` calls (the order's Read budget); a second call names every rejection. Without a provider
    the answer is `ai_unavailable`: there is no regex design path behind this function.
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
    for call in range(1, max(1, int(max_calls)) + 1):
        try:
            answer = ask(SYSTEM, user if call == 1 else user + "\n\n" + str(last))
        except Exception as e:
            return {"state": "ai_unavailable", "contract": None, "calls": call - 1,
                    "error": f"Claude could not be reached ({type(e).__name__}: {str(e)[:200]})"}
        got = parse_answer(answer) if isinstance(answer, str) else (answer if isinstance(answer, dict) else None)
        if not isinstance(got, dict):
            last = "Your answer was not a JSON object. Answer with the JSON object only."
            continue
        contract = build(brief_text, got.get("items") or [], got.get("ignored") or [],
                         source="claude", model=model or got.get("model"), calls=call)
        if contract["state"] == "locked":
            # A conflict Claude declared in its own answer is kept, with the brief's two numbers.
            for c in got.get("conflict") or got.get("conflicts") or []:
                if isinstance(c, dict):
                    contract["conflicts"].append({"id": f"declared:{c.get('items')}", "label": "conflict",
                                                 "why": str(c.get("why") or "")[:300],
                                                 "items": c.get("items") or [], "changed": False})
            return {"state": "locked", "contract": contract, "calls": call, "error": None}
        last = _complaint(contract.get("errors") or {})
    return {"state": "failed", "contract": contract, "calls": max(1, int(max_calls)),
            "error": f"the read did not produce a contract after {max_calls} calls",
            "detail": contract.get("errors")}
