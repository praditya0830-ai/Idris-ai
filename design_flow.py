"""Rule A: one part, six stages that really run (Arya's rules of 29 Nov 2026).

    read -> research -> calculate -> concept -> variants -> show_and_choose

Why this module exists: the stage plan in `design_job` first only gave the old steps (plan, code, build, DFM)
new names. Naming is not running. Here every stage does its own work and logs it:

  read       what the sentence states: the sizes (with their unit), the material and the process, and the shape
             class the ladder reads. Nothing is added to it.
  research   comparable products from the search provider `/references/design` already uses, the standards the
             engine's own tables rest on, and the process limits `physics/dfm_rules.py` carries with a source.
             A source that could not be reached is reported as `unavailable`, never as an empty success.
  calculate  the numbers the variants are built from, each labelled given / computed / assumed by rule 3, using
             `design_rules.label_for`. A value nobody gave and nothing can compute comes from the assumption
             chain, and its source says which table it came from.
  concept    the base shape (prismatic, revolve, sheet, frame, freeform), read by `design_ladder.shape_class_of`,
             and the feature template that follows from it.
  variants   five by default (3/5/7/10 when asked, rule A): every variant is built by the same ladder as a single
             part (`design_ladder`: feature recipe -> one AI code step for the shape no feature makes -> code ->
             an honest failure), from ONE design basis (the labelled numbers, the references, the process limits
             and the shape class of stages 1-4), and checked by the DFM table. A variant that failed stays in the
             list with its reason and the rung it stopped on.
  show_and_choose
             every variant with its DFM and strength state (rule 6: running, needs input, unavailable), waiting
             for the engineer's choice on `POST /design/job/<id>/choose`.

The kernel runs in the browser, so no variant is measured here. `measure` is reported as `unavailable` with that
reason, not as a pass.
"""
from __future__ import annotations

import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import design_feed
import design_rules as rules
import llm
from design_ladder import shape_class_of
from physics import dfm_rules

# A size the sentence states. Converted to mm; the text is kept so the report can quote the engineer. A dimension
# chain ("120 x 80 x 6 mm") is one size per number: the unit at the end applies to all of them.
_SIZE = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*(mm|cm|m|inch(?:es)?|in|\")\b", re.I)
_CHAIN = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?(?:\s*[x×]\s*\d+(?:[.,]\d+)?)+)\s*"
                    r"(mm|cm|m|inch(?:es)?|in|\")\b", re.I)
_TO_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "inch": 25.4, "inches": 25.4, "in": 25.4, '"': 25.4}

# The words this engine can name. An unknown material is left unnamed (`material: None`, `material_text` kept),
# never replaced by a default: a silent S235 is exactly what rule 3 forbids.
_MATERIALS = (("stainless", "stainless"), ("stainless steel", "stainless"), ("aluminium", "aluminium"),
              ("aluminum", "aluminium"), ("alumunium", "aluminium"), ("titanium", "titanium"),
              ("brass", "brass"), ("nylon", "nylon"), ("pla", "pla"), ("abs", "abs"),
              ("steel", "steel"), ("baja", "steel"), ("besi", "steel"))
_PROCESSES = (("injection mold", "mold"), ("injection-mold", "mold"), ("injection mould", "mold"),
              ("plastic molding", "mold"), ("cetak injeksi", "mold"), ("cnc", "cnc"), ("milling", "cnc"), ("milling", "cnc"), ("lathe", "cnc"), ("turning", "cnc"),
              ("sheet metal", "sheet"), ("sheet-metal", "sheet"), ("press brake", "sheet"),
              ("bending", "sheet"), ("laser cut", "sheet"), ("welding", "weld"), ("weld", "weld"),
              # Bagian 3 (4 Dec 2026): metal powder-bed fusion is its own process with its own limits. It used to be
              # read as `sls`, so a LPBF nozzle was shown the SLS nylon wall, the weld fillet and the CNC corner
              # radius - three limits that do not apply to it. The synonyms come before the generic "3d print" and
              # "sls" rows on purpose: "laser powder bed fusion" contains neither, but "metal 3d print" does.
              ("laser powder bed fusion", "lpbf"), ("powder bed fusion", "lpbf"), ("laser powder", "lpbf"),
              ("lpbf", "lpbf"), ("slm", "lpbf"), ("dmls", "lpbf"), ("metal 3d print", "lpbf"),
              ("metal am", "lpbf"), ("metal additive", "lpbf"), ("direct metal laser", "lpbf"),
              ("sls", "sls"), ("selective laser sintering", "sls"), ("3d print", "fdm"),
              ("fdm", "fdm"), ("printed", "fdm"), ("casting", "cast"), ("cast", "cast"), ("cor", "cast"))

# The limits a metal powder-bed fusion (LPBF / PBF-LB/M) part has, with where each one comes from (rule 4: research,
# then an IDRIS table, then a named handbook - never a number typed from memory).
#   overhang   iso.org/standard/72951.html (ISO/ASTM 52911-1:2019, design recommendations for PBF-LB/M); 45 deg is
#              the usual self-supporting limit (Thomas' empirical guideline for 316L; NRC ML20351A217: "45 deg is
#              commonly viewed as the maximum achievable overhang angle")
#   powder     the same standard: a closed cavity needs powder removal holes, and a non-through channel's minimum
#              section is set by depowdering (Ceccanti et al., IOP Conf. Ser. 1038 (2021) 012065)
#   wall       physics/dfm_rules.py WALL_MIN_MM["lpbf"], whose own source is a vendor design guide, marked as one
LPBF_LIMITS = (
    {"process": "lpbf", "rule": "unsupported overhang needs support",
     "values_mm": {"self_supporting_angle_deg": 45},
     "source": ("ISO/ASTM 52911-1:2019, Additive manufacturing - Design - Part 1: Laser-based powder bed fusion of "
                "metals (design recommendations, support structures). 45 deg is the usual self-supporting limit; "
                "a down-facing surface below it needs support or a changed orientation."),
     "source_status": dfm_rules.UNVERIFIED},
    {"process": "lpbf", "rule": "powder evacuation for a closed cavity",
     "values_mm": {},
     "source": ("ISO/ASTM 52911-1:2019 (design recommendations, powder removal) and Ceccanti et al., IOP Conf. "
                "Ser. Mater. Sci. Eng. 1038 (2021) 012065: every closed cavity needs powder exit holes, and a "
                "non-through channel's smallest section is set by what can be depowdered."),
     "source_status": dfm_rules.UNVERIFIED},
)


def _num(tok: str) -> float:
    return float(str(tok).replace(",", "."))


# --------------------------------------------------------------------------- stage 1: Claude reads the brief
# Rule 2 of `specs/aturan-desain-idris.md`: Claude reads the brief; the keyword rules are only the fallback. Stage 1
# used to be local regexes only (`_SIZE`/`_CHAIN`): numbers were taken without a name, capped at 12, and dropped when
# a value repeated, so the 4 Dec 2026 nozzle brief came back as size_1..size_6 and `wall_t` was asked although the
# brief says "wall 1.5 mm". The reading is one call with room for the whole JSON (>= 16000 tokens), effort medium,
# and no total time limit (rule 8; only the 5-minute stall watchdog).
READ_MIN_TOKENS = 16000
READ_EFFORT = "medium"
READ_ENV = "IDRIS_READ_AI"
READ_SYSTEM = (
    "You are IDRIS's reader. Read ONE engineering brief and say what it states. Output ONE JSON object only, "
    "no prose:\n"
    '{"object": "short name", "process": "cnc|sheet|weld|fdm|sls|lpbf|cast|null", "material": "as written",\n'
    ' "shape_class": "prismatic|revolve|sheet|frame|freeform", "shape_reason": "max 12 words",\n'
    ' "parameters": [{"k": "throat_d", "value": 30, "unit": "mm", "quote": "throat diameter 30 mm"}],\n'
    ' "features": [{"type": "hole", "count": 1, "d": 15, "at": [20, 25], "quote": "one Ø15 hole at (20, 25)"}],\n'
    ' "requested_analyses": ["dfm"]}\n'
    "\n"
    "features: the part's OWN features, each with the exact words of the brief in quote (Part 2 of 5 Dec 2026).\n"
    "type is one of: hole (count, d, at [x, y]), pattern (a group of holes: count, pattern corner|row|circle,\n"
    "d), pocket (count), fillet (r), bolt_pattern (holes on a bolt circle: count, d, pcd), flange (d, t).\n"
    "- Never write a feature the brief does not state, and never write one without the words that state it.\n"
    "- \"8 x M6 bolt holes on a Ø95 mm circle\" is bolt_pattern count 8, d 6, pcd 95 - not eight separate holes.\n"
    "- A brief in any language is read the same way: \"empat lubang M8 di sudut\" is pattern count 4, d 8,\n"
    "  pattern corner.\n"
    "- A hole placed from a datum: \"centered 20 mm from the short edge and 25 mm from the other datum\" is\n"
    "  hole at [20, 25]; \"20 mm from the left edge\" is x 20; \"20 mm dari sisi pendek\" is the same.\n"
    "- \"R5 outer corners\", \"corner radius 5\", \"radius 5 on the vertical edges\" is fillet r 5.\n"
    "- The envelope \"80 x 50 x 30 mm\" is three parameters sharing one quote: length_mm 80, width_mm 50,\n"
    "  height_mm 30.\n"
    "- \"four corner fastener holes\" / \"4 x M6 at the corners\" is pattern count 4, pattern corner, d 6 when\n"
    "  the brief writes the size.\n"
    "- \"8 x M6 clearance holes on a 95 mm PCD\" is bolt_pattern count 8, d 6, pcd 95.\n"
    "- quote is copied character for character: never fix the spacing, spelling or capitals inside it.\n"
    "\n"
    "parameter names (use these when the brief means them): object, inlet_d, exit_d, throat_d, throat_area,\n"
    "convergent_half_angle, divergent_half_angle, bell_fraction, area_ratio, wall_t, channel_w, channel_h,\n"
    "channel_turns, flange_d, flange_t, bolt_count, bolt_size, bolt_pcd, bolt_hole_d, length_mm, width_mm,\n"
    "height_mm, thickness_mm, diameter_mm, depth_mm, fillet_mm, radius_mm.\n"
    "\n"
    "Rules, and they are checked afterwards:\n"
    "- every number in the brief must appear as its own named parameter: a length, an angle in degrees, a count\n"
    "  (\"8 x M6\" is bolt_count 8 and bolt_size \"M6\"), a thread size, a dimension chain (each number its own).\n"
    "- two numbers that happen to be equal stay two parameters (\"flange 110 mm x 8 mm ... 8 x M6 holes\" is\n"
    "  flange_t 8 and bolt_count 8, never one number used twice).\n"
    "- quote is the exact words of the brief that carry the number, copied, so IDRIS can check it. Never paraphrase\n"
    "  the number into the quote.\n"
    "- NEVER add a number, a size or a value the brief does not state. A missing size stays missing; IDRIS asks\n"
    "  for it or takes it from a named table in a later stage, never from you.\n"
    "- a material or a process you do not recognise is returned as the brief writes it, never replaced by a \n"
    "  default.\
"
    "- requested_analyses: only the checks the brief asks for (dfm, fea, thermal, modal). An empty list is fine."
)
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")
# The numbers of a brief that carry a size, an angle, a count or a thread: "70 mm", "30 degrees", "8 x M6",
# "2 x 2 mm", "M6". A number inside a name is not a measurement: "LEAP 71 style" and "Inconel 718" are names, and
# a design must not grow a parameter called 718. `_uncovered` uses this, so nothing that IS a size is lost.
_NUMBER_IN_USE = re.compile(
    r"(?<![A-Za-z0-9.])(\d+(?:[.,]\d+)?)\s*(mm|cm|inch(?:es)?|in|\"|deg|degrees?|°|x|×|holes?|lubang|off|pcs|"
    r"turns?|passes?|slots?|teeth)\b"
    r"|(?<![A-Za-z])M(\d+(?:[.,]\d+)?)\b", re.I)


def _flat(text: str) -> str:
    """The brief with one space everywhere, so a quote copied across a line break still matches."""
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _value_of(raw) -> float | None:
    """A number written as 1.5, \"1,5\" or \"1.5 mm\"; None when it is not a number."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    m = re.fullmatch(r"\s*(-?\d+(?:[.,]\d+)?)\s*(?:mm|cm|m|deg|°)?\s*", str(raw), re.I)
    return _num(m.group(1)) if m else None


def _quote_holds(quote: str, value, brief: str) -> str | None:
    """Why a parameter's own quote does not carry its number (None when it does). Never a guess."""
    q = _flat(quote).lower()
    if not q:
        return "no quote: a number is kept only with the words the brief writes it in"
    if q not in _flat(brief).lower():
        return "the quote is not in the brief"
    num = _value_of(value)
    if num is None:
        return (None if str(value).lower() in q else "the quote does not contain this text")
    got = [_num(m) for m in _NUM_RE.findall(q)]
    return None if any(abs(g - num) < 1e-9 for g in got) else "the quote does not contain this number"


def _feature_value(raw) -> float | None:
    """A feature number written as 6, \"6 mm\", \"M6\" or 1.5."""
    if isinstance(raw, str) and re.fullmatch(r"\s*M\s*\d+(?:[.,]\d+)?\s*", raw, re.I):
        return _num(re.sub(r"[^\d.,]", "", raw))
    return _value_of(raw)


# A count written as a word ("empat lubang") is still the brief's own number; "satu" is the default count.
_COUNT_WORDS = {"satu": 1, "one": 1, "dua": 2, "two": 2, "tiga": 3, "three": 3, "empat": 4, "four": 4,
                "lima": 5, "five": 5, "enam": 6, "six": 6, "tujuh": 7, "seven": 7, "delapan": 8, "eight": 8}


def _feature_numbers(f: dict) -> list:
    """Every number a feature states, so its quote can be asked to hold all of them (never a guessed feature)."""
    out = []
    for key in ("d", "d_mm", "diameter", "pcd", "pcd_mm", "t", "t_mm", "r", "r_mm"):
        v = _feature_value(f.get(key))
        if v is not None:
            out.append(abs(v))
    at = f.get("at", f.get("position"))
    if isinstance(at, (list, tuple)):
        for x in at[:2]:
            v = _feature_value(x)
            if v is not None:
                out.append(abs(v))
    elif isinstance(at, dict):
        for key in ("x", "y"):
            v = _feature_value(at.get(key))
            if v is not None:
                out.append(abs(v))
    return out


def _features_of(raw, brief: str) -> tuple:
    """-> (features, dropped). A feature is kept only with a quote that is in the brief and holds its numbers.

    This is the second half of rule 3's promise for features: a hole the brief never states cannot enter the
    contract, and a model that invents one (or writes a feature with no quote) has that row dropped, with the
    reason kept so the engineer can see it was refused rather than silently believed.
    """
    feats, dropped = [], []
    for f in (raw if isinstance(raw, list) else [])[:40]:
        if not isinstance(f, dict):
            dropped.append({"raw": str(f)[:80], "why": "not a feature object"})
            continue
        kind = re.sub(r"[^a-z0-9_]+", "_", str(f.get("type") or f.get("kind") or "").strip().lower()).strip("_")
        if not kind:
            dropped.append({"raw": "?", "why": "no feature type"})
            continue
        quote = _flat(f.get("quote") or f.get("text") or "")
        if not quote:
            dropped.append({"raw": kind, "why": "no quote: a feature is kept only with the brief's own words"})
            continue
        if quote.lower() not in _flat(brief).lower():
            dropped.append({"raw": kind, "why": f"the quote is not in the brief (quote: {quote[:80]})"})
            continue
        have = [_num(t) for t in _NUM_RE.findall(quote)]
        bad = next((v for v in _feature_numbers(f) if not any(abs(g - v) < 1e-9 for g in have)), None)
        if bad is not None:
            dropped.append({"raw": kind, "why": f"the quote does not contain {bad:g} (quote: {quote[:80]})"})
            continue
        count = _feature_value(f.get("count"))
        if count is not None and int(count) != 1:
            # The same count is written "four" or "empat"; both are the brief's own word, so either satisfies it.
            words = [w for w, n in _COUNT_WORDS.items() if n == int(count)]
            if not any(abs(g - count) < 1e-9 for g in have) and not any(w in quote.lower() for w in words):
                dropped.append({"raw": kind, "why": f"the quote does not contain {count:g} "
                                                     f"(quote: {quote[:80]})"})
                continue
        feats.append({**f, "type": kind, "quote": quote[:200]})
    return feats, dropped


def _read_parameters(raw, brief: str) -> tuple:
    """-> (parameters, dropped, uncovered). Every parameter is checked against the brief, never trusted.

    A parameter is kept only when its quote really appears in the brief and holds its number. Two numbers of the
    same value stay two parameters because each is checked on its own quote. A number of the brief that no
    parameter names is listed in `uncovered` and kept as `brief_number_n`, so no number is silently lost.
    """
    params, dropped, seen = [], [], set()
    for p in (raw if isinstance(raw, list) else [])[:80]:
        if not isinstance(p, dict):
            dropped.append({"raw": str(p)[:80], "why": "not a parameter object"})
            continue
        k = re.sub(r"[^a-z0-9_]+", "_", str(p.get("k") or p.get("name") or "").strip().lower()).strip("_")
        k = k[:40]
        value = p.get("value", p.get("v"))
        quote = _flat(p.get("quote") or p.get("text") or "")
        if not k or value in (None, ""):
            dropped.append({"raw": f"{k or '?'} = {value!r}", "why": "no name or no value"})
            continue
        if k in seen:
            dropped.append({"raw": f"{k} = {value!r}", "why": "the same parameter name was read twice"})
            continue
        num = _value_of(value)
        why = _quote_holds(quote, num if num is not None else str(value), brief)
        if why:
            dropped.append({"raw": f"{k} = {value!r}", "why": why + (f" (quote: {quote[:80]})" if quote else "")})
            continue
        seen.add(k)
        unit = str(p.get("unit") or ("mm" if num is not None else ""))[:10]
        if num is not None and "" == str(p.get("unit") or ""):
            low = quote.lower()
            unit = ("deg" if re.search(r"deg|°", low) else "mm")
        params.append({"k": k, "value": num if num is not None else str(value)[:20],
                       "unit": unit, "quote": quote[:200], "label": rules.GIVEN, "source": "the brief"})
    uncovered = _uncovered(brief, params)
    params.extend(uncovered)
    return params, dropped, uncovered


def _uncovered(brief: str, params: list) -> list:
    """The numbers in the brief that no parameter names, each kept as its own `brief_number_n`.

    Rule 2: every number of the brief appears as a named parameter. A reading that missed one is corrected here,
    openly (the name says no role was read), instead of the number disappearing from the design.
    """
    left: dict = {}
    for p in params:
        for m in _NUM_RE.findall(str(p.get("value"))):
            left[round(_num(m), 6)] = left.get(round(_num(m), 6), 0) + 1
    text = _flat(brief)
    out = []
    for m in _NUMBER_IN_USE.finditer(text):
        token = m.group(1) or m.group(3)
        if not token:
            continue
        v = round(_num(token), 6)
        if left.get(v):
            left[v] -= 1
            continue
        window = text[max(0, m.start() - 45):m.end() + 45]
        out.append({"k": f"brief_number_{len(out) + 1}", "value": v, "unit": "mm", "quote": window,
                    "label": rules.GIVEN, "source": "the brief (no role was read for this number)"})
    return out


def _read_by_claude(text: str, provider=None, reader=None) -> tuple:
    """One Claude call that reads the brief -> (raw JSON, read_by). Raises LLMError with the reason."""
    if reader is not None:
        return reader(text), "claude (fixture)"
    order = [provider] if provider and provider != "auto" else llm.provider_order()
    order = [p for p in order if p in llm.KEY_ENV and os.environ.get(llm.KEY_ENV[p])]
    if not order:
        raise llm.LLMError("read: no AI provider is configured on the server", 503)
    try:
        answer, used = llm.call_provider(order[0], READ_SYSTEM, f"Brief:\n{text}", READ_MIN_TOKENS,
                                         timeout=0, thinking=READ_EFFORT)
    except llm.LLMError as e:
        raise llm.LLMError(f"read: {e}"[:400], getattr(e, "http", None))
    except Exception as e:
        raise llm.LLMError(f"read: {type(e).__name__}: {e}"[:400], 502)
    try:
        raw = llm.extract_json(answer)
    except llm.LLMError as e:
        meta = llm.last_meta()
        cut = str(meta.get("stop_reason") or "") == "max_tokens"
        raise llm.LLMError((f"read: the answer was cut off at {READ_MIN_TOKENS} tokens (stop_reason=max_tokens)"
                            if cut else f"read: the answer from {order[0]} could not be read as JSON ({e})")[:400], 502)
    return raw, f"{order[0]} ({used})"


def _read_by_rules(text: str, context: dict | None = None, why: str | None = None) -> dict:
    """The local fallback (rule 2): regex sizes without a role, labelled as the fallback and with its reason."""
    low = text.lower()
    sizes, seen = [], set()
    stated = []
    for chain, unit in _CHAIN.findall(text)[:4]:
        for tok in re.split(r"\s*[x×]\s*", chain):
            stated.append((tok, unit))
    stated.extend(_SIZE.findall(text))
    for tok, unit in stated[:12]:
        value = round(_num(tok) * _TO_MM.get(unit.lower(), 1.0), 3)
        if value in seen:
            continue
        seen.add(value)
        sizes.append({"k": f"size_{len(sizes) + 1}", "value": value, "unit": "mm",
                      "text": f"{tok} {unit}", "label": rules.GIVEN, "source": "the request"})
    mat = _material_row("", text)
    process = _process_of(text)
    ctx = context if isinstance(context, dict) else {}
    cls = shape_class_of(ctx.get("part_spec") if isinstance(ctx.get("part_spec"), dict) else {}, text)
    return {"intent": "design", "request": text[:600], "brief": text[:4000], "sizes": sizes,
            "features": [], "dropped_features": [], "parameters": [
                {"k": s["k"], "value": s["value"], "unit": s["unit"], "quote": s["text"],
                 "label": rules.GIVEN, "source": "the request"} for s in sizes],
            "material": mat["material"], "material_text": mat["material_text"], "process": process,
            "material_known": mat["material_known"], "material_grade": mat["material_grade"],
            "material_standard": mat["material_standard"], "material_source": mat["material_source"],
            "material_label": mat["material_label"], "shape_class": cls,
            "read_by": ("read by fallback rules (AI unavailable" + (f": {why}" if why else "") + ")"),
            "read_error": why, "dropped": [], "uncovered": [],
            "note": ("an unknown material stays unnamed instead of being replaced by a default (rule 3)")}


def _process_of(words: str) -> str | None:
    """The engine's process word for a process Claude or the brief named, or None.

    Matched on word boundaries, never as a substring: the short synonyms are real words ("cor") and used to fire
    inside ordinary words - the enclosure brief's "four mounting holes at the corners" was read as casting, and the
    casting wall (2.5 mm) was assumed for a part nobody said was cast.
    """
    low = str(words or "").lower()
    for word, canon in _PROCESSES:
        if re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", low):
            return canon
    return None


def _material_of(words: str) -> str | None:
    """The engine's material family for a name the brief or the reader wrote.

    `materials.py` is the table with the designations and their sources (EN 573-3, EN 515, EN 10025-2); the plain
    word list below is only the fallback for a name the table does not carry. Part 2 of 5 Dec 2026: "AlMgSi 1
    F31" used to fall through both because the table knew `almgsi1 f31` and the reader kept the space.
    """
    low = str(words or "").lower()
    if not low.strip():
        return None
    try:
        import materials
        got = materials.from_text(low)
    except Exception:
        got = None
    if got and got.get("known"):
        return got.get("family") or got.get("name")
    return next((canon for word, canon in _MATERIALS if word in low), None)


def _material_row(words: str, text: str = "") -> dict:
    """The material fields a reading carries: the family, the words, the grade, its source and the label.

    A designation `materials.py` can name comes back known, labelled `given` (it is in the brief), with the
    standard and the source that name it. A material nobody can name stays `None` with the engineer's words kept:
    rule 3 forbids replacing it with a default, and no grade or density is invented for it.
    """
    import materials
    for source in (words, text):
        if not str(source or "").strip():
            continue
        try:
            got = materials.from_text(source)
        except Exception:
            got = None
        if got and got.get("known"):
            # A designation the table names but has no density class for (Inconel 718) stays unnamed as a family:
            # the grade is kept in `material_text`, and no family row is borrowed for it (rule 3).
            fam = got.get("family")
            return {"material": fam, "material_text": None if fam else str(got.get("name") or source)[:30],
                    "material_known": True, "material_grade": got.get("grade"),
                    "material_standard": got.get("standard"), "material_source": got.get("source"),
                    "material_label": rules.GIVEN}
    written = str(words or "").strip()[:30]
    if not written:
        m = re.search(r"\b(?:material|bahan|dari|from|in|of|made of|terbuat dari)\s+"
                      r"([A-Za-z0-9][A-Za-z0-9 .\-/]{1,30})", str(text or ""), re.I)
        written = m.group(1).strip(" .,")[:30] if m else ""
    return {"material": None, "material_text": written or None, "material_known": False,
            "material_grade": None, "material_standard": None, "material_source": None,
            "material_label": None}


def read(request: str, context: dict | None = None, provider=None, reader=None) -> dict:
    """Stage 1: Claude reads the brief; the keyword rules only when it cannot (rule 2).

    -> {sizes, parameters, material, material_text, process, shape_class, read_by, dropped, uncovered}.
    `parameters` are named ({k, value, unit, quote}) and every one is checked against the brief: a quote that is
    not in the brief, or that does not hold its number, is dropped and recorded - a number the brief never states
    can never enter the design (rule 3). When no provider is configured, or Claude cannot be read, the local
    regexes answer and `read_by` says `read by fallback rules (AI unavailable: <reason>)`; that label is never
    left off, so a fallback reading is never mistaken for the AI's.
    """
    text = str(request or "")
    ctx = context if isinstance(context, dict) else {}
    raw, dropped, uncovered, read_by, why = None, [], [], None, None
    if os.environ.get(READ_ENV, "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            raw, read_by = _read_by_claude(text, provider, reader)
        except llm.LLMError as e:
            why = str(e)[:200]
    if raw is None:
        return _read_by_rules(text, ctx, why)
    params, dropped, uncovered = _read_parameters(raw.get("parameters"), text)
    sizes = []
    for p in params:
        if not isinstance(p.get("value"), (int, float)):
            continue
        token = next((m.group(0) for m in _NUM_RE.finditer(p["quote"])
                      if abs(_num(m.group()) - p["value"]) < 1e-9), None) or f"{p['value']:g}"
        unit = p.get("unit") or "mm"
        sizes.append({"k": p["k"], "value": float(p["value"]), "unit": unit, "text": f"{token} {unit}",
                      "label": rules.GIVEN, "source": "the brief", "quote": p["quote"]})
    # the shape class: Claude's reading wins when it names one of the engine's classes, else the words decide
    shape_raw = raw.get("shape_class")
    shape_name = (shape_raw.get("shape_class") or shape_raw.get("class")) if isinstance(shape_raw, dict) else shape_raw
    reason = shape_raw.get("reason") if isinstance(shape_raw, dict) else raw.get("shape_reason")
    spec = ctx.get("part_spec") if isinstance(ctx.get("part_spec"), dict) else {}
    if str(shape_name or "").strip().lower() in ("prismatic", "revolve", "sheet", "frame", "freeform"):
        cls = {"shape_class": str(shape_name).strip().lower(), "source": "read",
               "reason": str(reason or "the reader named this shape")[:200]}
    else:
        cls = shape_class_of({**spec, "shape_class": ""}, text)
    material_words = str(raw.get("material") or "").strip()
    mat = _material_row(material_words, text)
    process = _process_of(str(raw.get("process") or "")) or _process_of(text)
    # Part 2 of 5 Dec 2026: the reader's own features, each checked against the brief before it reaches the
    # contract. The rules still read the same brief as a fallback and a cross-check (`brief_contract.from_read`).
    features, dropped_features = _features_of(raw.get("features"), text)
    return {"intent": "design", "request": text[:600], "brief": text[:4000],
            "sizes": sizes, "parameters": params, "features": features,
            "dropped_features": dropped_features,
            "material": mat["material"], "material_text": mat["material_text"],
            "material_known": mat["material_known"], "material_grade": mat["material_grade"],
            "material_standard": mat["material_standard"], "material_source": mat["material_source"],
            "material_label": mat["material_label"], "process": process,
            "shape_class": cls, "shape_object": str(raw.get("object") or "")[:80] or None,
            "requested_analyses": [str(a)[:20] for a in (raw.get("requested_analyses") or [])][:6],
            "read_by": read_by, "dropped": dropped, "uncovered": uncovered,
            "note": ("every parameter and every feature was checked against the brief: its quote is in the brief "
                     "and holds its numbers; a number or a feature the brief never states is dropped, never added")}


def _limits_for(process: str | None) -> list:
    """The limits of the process the brief names, with the source and its status. Never another process's limits.

    Before Bagian 3 (4 Dec 2026) this always added the weld fillet and the CNC corner radius, whatever the part was
    made by: the LPBF nozzle was told about a weld leg and a 3 mm cutter, and its own process was read as SLS. A
    limit that does not apply to the process is not research, it is noise in a design stage.
    """
    out = []
    key = str(process or "").lower()
    if key in dfm_rules.WALL_MIN_MM:
        table = dfm_rules.WALL_MIN_MM[key]
        src = dfm_rules.WALL_SOURCE.get(key) or {}
        out.append({"kind": "process", "process": key, "rule": "minimum wall",
                    "values_mm": dict(table), "source": str(src.get("text") or "")[:600],
                    "source_status": src.get("status")})
    if key == "lpbf":
        out.extend({"kind": "process", **row} for row in LPBF_LIMITS)
    if key == "weld":
        out.append({"kind": "process", "process": "weld", "rule": "minimum fillet leg by base-metal thickness",
                    "values_mm": {str(t): leg for t, leg in dfm_rules.WELD_MIN_FILLET_MM},
                    "source": dfm_rules.WELD_SOURCE, "source_status": dfm_rules.VERIFIED})
    if key == "cnc":
        out.append({"kind": "process", "process": "cnc", "rule": "smallest inside corner radius",
                    "values_mm": {"radius": dfm_rules.INSIDE_CORNER_MIN_MM},
                    "source": dfm_rules.INSIDE_CORNER_SOURCE, "source_status": dfm_rules.UNVERIFIED})
    return out


# The standards the engine's own tables rest on. Each entry is a table in this repository, not advice typed here.
_STANDARDS = (
    ("EN 10025-2", "structural steel grades; the minimum yield the material table quotes is taken from it",
     "physics/part_fea.py MATERIALS['steel'].source"),
    ("DIN 338 / ISO 235", "twist-drill diameter series; a hole diameter outside the series fails the DFM check",
     "physics/dfm_rules.py DRILL_SOURCE"),
    ("AWS D1.1/D1.1M:2025 Clause 7.13, Table 7.7", "minimum fillet weld leg by base-metal thickness",
     "physics/dfm_rules.py WELD_SOURCE"),
    ("ISO 273", "clearance holes for bolts (the fastener table the joint planner reads)",
     "physics/bolted_joint.py / catalog"),
)


def research(request: str, read_out: dict, searcher=None, project_id=None) -> dict:
    """Stage 2: comparable products, the standards behind the tables, and the process limits.

    `searcher(query, count) -> rows` is injectable, so a test never touches the network. A search that could
    not run is `unavailable` with its reason; it is never an empty success.
    """
    from research import design_refs
    brief = {"object": _object_of(read_out), "material": read_out.get("material") or "",
             "process": read_out.get("process") or "",
             "key_sizes": ", ".join(f"{s['value']:g} mm" for s in read_out.get("sizes") or [])}
    refs = {}
    try:
        refs = design_refs.run(brief, project_id, searcher=searcher)
    except Exception as e:                          # a search outage must not stop the design
        refs = {"ok": False, "cards": [], "patterns": [], "error": f"{type(e).__name__}: {e}"[:200]}
    sources = []
    for card in refs.get("cards") or []:
        sources.append({"kind": "product", "title": str(card.get("title") or "")[:120],
                        "url": card.get("source_url"), "what_it_is": str(card.get("what_it_is") or "")[:220],
                        "key_features": list(card.get("key_features") or [])[:6],
                        "numbers_found": list(card.get("numbers_found") or [])[:6]})
    for name, applies, where in _STANDARDS:
        sources.append({"kind": "standard", "name": name, "applies": applies, "table": where})
    sources.extend(_limits_for(read_out.get("process")))
    products = [s for s in sources if s["kind"] == "product"]
    return {"state": rules.RUNNING if sources else rules.UNAVAILABLE,
            "sources": sources, "products": len(products), "patterns": list(refs.get("patterns") or [])[:4],
            "queries": list(refs.get("queries") or []),
            "error": None if sources else str(refs.get("error") or "no reference could be reached")[:200],
            "reason": (None if sources else str(refs.get("error") or "no reference could be reached")[:200]),
            "note": ("numbers taken from a web source stay candidates labelled \"web - not verified\" until the "
                     "engineer confirms them; they never enter a calculation on their own")}


def _object_of(read_out: dict) -> str:
    """A short name for what is being designed, from the words of the request (first clause)."""
    text = str(read_out.get("request") or "").strip()
    head = re.split(r"[,.;\n]", text)[0]
    return re.sub(r"\s+", " ", head)[:80]


# Part 4 of 5 Dec 2026: a part whose wall thickness nobody stated is not a question that stops the design (rule 4:
# build first, ask beside the result). An enclosure, housing or box gets a wall from a named source, labelled
# `assumed`, and the question stays beside the result so the engineer can change it.
_ENCLOSURE_WORDS = re.compile(r"\b(?:enclosures?|housings?|box|casing|case|rumah|kotak|selubung)\b", re.I)
_ENCLOSURE_WALL_MM = dfm_rules.ENCLOSURE_DEFAULT_WALL["mm"]
_ENCLOSURE_WALL_ID = dfm_rules.ENCLOSURE_DEFAULT_WALL["id"]
_ENCLOSURE_WALL_SOURCE = ("assumed: " + _ENCLOSURE_WALL_ID + " - " + dfm_rules.ENCLOSURE_DEFAULT_WALL["basis"]
                          + " The brief states no wall thickness and names no process.")


def _wall_assumption(read_out: dict) -> dict | None:
    """The assumed wall, from a named source (rule 4 tier 2: an IDRIS table with a source).

    Order: the IDRIS table for the process AND material the brief names; the handbook wall for an enclosure whose
    process nobody named; the machining table when only the material is known; the widest minimum of the named
    process when only the process is known. Every branch names where the number comes from, and none of them invents
    a material or a process the brief does not state.
    """
    process = read_out.get("process")
    material = read_out.get("material")
    if process and material:
        value = (dfm_rules.WALL_MIN_MM.get(process) or {}).get(material)
        if value is not None:
            src = dfm_rules.WALL_SOURCE.get(process) or {}
            return {"k": "wall_t", "value": float(value), "unit": "mm",
                    "idris_table": f"{dfm_rules.WALL_TABLE_ID}[{process}][{material}]",
                    "source": (f"assumed: {dfm_rules.WALL_TABLE_ID}[{process}][{material}] - "
                               + str(src.get("text") or "")[:240]),
                    "tier": "IDRIS table (dfm_rules.WALL_MIN_MM)"}
    if not process and _ENCLOSURE_WORDS.search(str(read_out.get("request") or "")):
        return {"k": "wall_t", "value": _ENCLOSURE_WALL_MM, "unit": "mm",
                "idris_table": _ENCLOSURE_WALL_ID,
                "source": _ENCLOSURE_WALL_SOURCE, "tier": f"IDRIS table ({_ENCLOSURE_WALL_ID})"}
    if not process and material and (dfm_rules.WALL_MIN_MM.get("cnc") or {}).get(material) is not None:
        value = dfm_rules.WALL_MIN_MM["cnc"][material]
        src = dfm_rules.WALL_SOURCE.get("cnc") or {}
        return {"k": "wall_t", "value": float(value), "unit": "mm",
                "idris_table": f"{dfm_rules.WALL_TABLE_ID}[cnc][{material}]",
                "source": (f"assumed: {dfm_rules.WALL_TABLE_ID}[cnc][{material}] - "
                           + str(src.get("text") or "")[:200]
                           + "; the brief names no process, so the machining guideline is used"),
                "tier": "IDRIS table (dfm_rules.WALL_MIN_MM, machining)"}
    if process and not material:
        row = {k: v for k, v in (dfm_rules.WALL_MIN_MM.get(process) or {}).items()
               if isinstance(v, (int, float))}
        if row:
            value = max(row.values())
            src = dfm_rules.WALL_SOURCE.get(process) or {}
            return {"k": "wall_t", "value": float(value), "unit": "mm",
                    "idris_table": f"{dfm_rules.WALL_TABLE_ID}[{process}][*]",
                    "source": (f"assumed: {dfm_rules.WALL_TABLE_ID}[{process}][*] - the largest minimum in "
                               "that row, because the brief names no material; " + str(src.get("text") or "")[:200]),
                    "tier": "IDRIS table (dfm_rules.WALL_MIN_MM)"}
    return None


def _research_size(research_out: dict | None) -> dict | None:
    """Rule 4 tier 1: a size this design's own research gives, with the URL that gave it. A product card's number
    stays a candidate labelled assumed, never a given size."""
    for src in (research_out or {}).get("sources") or []:
        url = str((src or {}).get("url") or "")
        for n in (src or {}).get("numbers_found") or []:
            try:
                value = float((n or {}).get("value"))
            except (TypeError, ValueError):
                continue
            if url and str((n or {}).get("unit") or "").lower() == "mm" and value > 0:
                return {"k": "size_1", "value": value, "unit": "mm", "tier": "research",
                        "source": f"assumed: {url} (a comparable product; web - not verified, change it if wrong)"}
    return None


# A name the reader made up to hold a number it could not name (`size_3`, `brief_number_2`) is not a parameter:
# it says nothing about which side of the part it is, so no formula may rest on it (rule 3).
UNNAMED = re.compile(r"^(?:size|brief_number)_\d+$")
# The brief must SAY envelope: a chain of three numbers on its own is a size list, not a box. On 4 Dec 2026 the
# nozzle's throat x exit x inlet became "envelope_volume = 189 cm3 ... V = x*y*z from the given envelope sizes",
# three numbers that are not an envelope at all, shown as a computed value. That is the number the priority one
# (a number must be true) forbids.
_ENVELOPE_WORD = re.compile(r"\b(?:envelope|enclosing box|bounding box|selubung|kotak pembungkus)\b", re.I)
_CHAIN3 = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)"
                     r"(?:\s*(?:mm|cm|m))?", re.I)
_RAO_NOTE = "Rao (1958): 80% bell length L = 0.8 * (R_exit - R_throat) / tan(15 deg)"


def named_numbers(read_out: dict) -> dict:
    """The read numbers that carry a role name -> {k: value}. `size_n` and `brief_number_n` are left out."""
    out = {}
    for p in read_out.get("parameters") or []:
        k, v = str(p.get("k") or ""), p.get("value")
        if k and not UNNAMED.match(k) and isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = float(v)
    if not out:                                  # a read written before `parameters` existed
        for s in read_out.get("sizes") or []:
            k, v = str(s.get("k") or ""), s.get("value")
            if k and not UNNAMED.match(k) and isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = float(v)
    return out


def envelope_of(read_out: dict) -> dict | None:
    """The envelope the brief states, or None. Three numbers are a box only when the brief says so, and each one
    has to be a named parameter: a chain of `size_1 x size_2 x size_3` is never an envelope."""
    text = str(read_out.get("request") or "")
    if not _ENVELOPE_WORD.search(text):
        return None
    m = _CHAIN3.search(text)
    if not m:
        return None
    vals = [round(_num(tok), 6) for tok in m.groups()]
    named = named_numbers(read_out)
    keys, used = [], set()
    for v in vals:
        k = next((k for k, x in named.items() if abs(x - v) < 1e-9 and k not in used), None)
        if not k:
            return None                          # an envelope size nobody named: nothing is computed from it
        keys.append(k)
        used.add(k)
    return {"values": vals, "keys": keys, "quote": m.group(0)}


def nozzle_numbers(named: dict) -> list:
    """The numbers a nozzle's own givens really produce, each with its formula and its named inputs.

    area ratio      A_e/A_t = (exit_d / throat_d)^2, compared with the brief's own "area ratio" when it states one
    bell length     Rao (1958), 80% bell: 0.8 * (R_exit - R_throat) / tan(15 deg)
    convergent      (R_inlet - R_throat) / tan(half angle), the angle the brief states (30 deg when it names none)
    """
    if not all(k in named for k in ("exit_d", "throat_d")) or not named["throat_d"]:
        return []
    out = []
    r_t, r_e = named["throat_d"] / 2.0, named["exit_d"] / 2.0
    ratio = (named["exit_d"] / named["throat_d"]) ** 2
    row = {**rules.label_number(round(ratio, 3), rules.COMPUTED, unit="ratio",
                                standard="A_e/A_t = (exit_d / throat_d)^2"),
           "k": "area_ratio_computed", "from": ["exit_d", "throat_d"]}
    if "area_ratio" in named:
        row["given"] = named["area_ratio"]
        row["difference"] = round(ratio - named["area_ratio"], 3)
        row["agrees"] = abs(row["difference"]) <= 0.05
    out.append(row)
    bell = 0.8 * (r_e - r_t) / math.tan(math.radians(15.0))
    out.append({**rules.label_number(round(abs(bell), 2), rules.COMPUTED, unit="mm", standard=_RAO_NOTE),
                "k": "bell_length", "from": ["exit_d", "throat_d"]})
    half = named.get("convergent_half_angle")
    if "inlet_d" in named and (half is None or half > 0):
        angle = math.radians(float(half) if half is not None else 30.0)
        length = (named["inlet_d"] / 2.0 - r_t) / math.tan(angle)
        if length > 0:
            out.append({**rules.label_number(
                round(length, 2), rules.COMPUTED, unit="mm",
                standard=(f"L = (R_inlet - R_throat) / tan({float(half) if half is not None else 30.0:g} deg)"
                          + ("" if half is not None else " (the brief names no angle, so the usual 30 deg is used)"))),
                "k": "convergent_length", "from": ["inlet_d", "throat_d"]
                + (["convergent_half_angle"] if half is not None else [])})
    return out


def calculate(read_out: dict, research_out: dict | None = None, wanted=("wall_t",)) -> dict:
    """Stage 3: the numbers the variants use, every one labelled by rule 3.

    given     the sizes the sentence states;
    computed  a value produced here from named given numbers, with the formula it rests on and the inputs it used;
    assumed   nothing given and nothing computable, so the value comes from a named table (or is asked for).

    Arya's rule 4 (1 Dec 2026): a brief with no size is not held back in the chat. This stage fills the size from
    the three tiers in order - this design's research, an IDRIS table, a named handbook - and only when all three
    are empty does it stop with `state: "needs_input"`, one question and a suggested default.

    A computed number is never made from "the first three numbers": the 4 Dec 2026 nozzle brief produced
    `envelope_volume = 189 cm3` out of throat x exit x inlet, which is not an envelope. `envelope_of` refuses that,
    and `nozzle_numbers` computes only what the givens really support, each with its formula and its named inputs.
    """
    numbers = []
    for s in read_out.get("sizes") or []:
        numbers.append({**rules.label_for("the request", s["value"], "mm"), "k": s["k"], "text": s["text"]})
    sizes = [s["value"] for s in read_out.get("sizes") or []]
    if not sizes:
        got = _research_size(research_out)
        if got:
            numbers.append({**rules.label_for(got["source"], got["value"], got["unit"]), "k": got["k"],
                            "tier": got["tier"]})
            sizes = [got["value"]]
    env = envelope_of(read_out)
    if env:
        x, y, z = env["values"]
        numbers.append({**rules.label_number(round(x * y * z / 1000.0, 2), rules.COMPUTED, unit="cm3",
                                             standard="V = x*y*z from the envelope the brief states"),
                        "k": "envelope_volume", "from": env["keys"], "quote": env["quote"]})
    named = named_numbers(read_out)
    numbers.extend(nozzle_numbers(named))
    asked = []
    if "wall_t" in tuple(wanted) and not any(s.get("k") == "wall_t" for s in read_out.get("sizes") or []):
        got = _wall_assumption(read_out)
        if got:
            row = {**rules.label_for(got["source"], got["value"], got["unit"]), "k": got["k"],
                   "tier": got["tier"]}
            if got.get("idris_table"):
                # Part 3 (5 Dec 2026): the number carries its table's id, so a report prints a source a reader
                # can look up instead of a handbook page nobody verified.
                row["idris_table"] = got["idris_table"]
            numbers.append(row)
            # Rule 4: the question is still shown, beside the result - it just does not hold the design back.
            asked.append({"k": "wall_t", "assumed": True, "blocking": False,
                          "value": got["value"], "unit": got["unit"], "source": got["source"],
                          "question": (f"Wall thickness assumed {got['value']:g} mm from "
                                       f"{got['tier']}; change it if this part needs another.")})
        else:
            asked.append({"k": "wall_t", "question": "What wall thickness should the part have?",
                          "suggested": {"value": "3 mm", "assumed": True,
                                        "source": (f"IDRIS default: 3 mm for a machined wall "
                                                   f"({dfm_rules.ENCLOSURE_DEFAULT_WALL['id']}); a design default, "
                                                   "not a clause in a standard")}})
    bad = rules.unlabelled(numbers)
    return {"numbers": numbers, "questions": asked, "unlabelled": bad,
            "state": ("needs_input" if (asked and not numbers) else "done"),
            "flat": {n.get("k"): n.get("value") for n in numbers if n.get("k")},
            "note": ("every number carries given / computed / assumed; a number that cannot be labelled is "
                     "listed in `unlabelled` and is never used")}


def concept(read_out: dict) -> dict:
    """Stage 4: the base shape and the feature template that follows from it (not the final shape yet)."""
    cls = read_out.get("shape_class") or {}
    shape = str(cls.get("shape_class") or "prismatic")
    return {"shape_class": shape, "reason": cls.get("reason"), "source": cls.get("source"),
            "built_with": ("IDRIS Studio's CAD features (sketch, extrude, revolve, hole, fillet, pocket, sheet "
                           "metal); only a shape the features cannot make becomes one AI code step"),
            "note": "the variants below vary the shape inside this class; the given sizes stay identical"}


# ------------------------------------------------------------------ the design basis (review of #53-#59, hole 1)
# Research, the labelled numbers and the shape were logged but never reached the AI that wrote the variants, so
# stages 2-4 changed the report and not the design. `design_basis` is the one object that travels from
# read/research/calculate/concept to the concept list, to every variant writer, and to the Studio's variant panel.
BASIS_RULES = ("use exactly these numbers; given numbers are fixed across variants",
               "vary the shape, not the given sizes",
               "every new number you introduce must be labelled with its source; otherwise leave it out")


def design_basis(read_out: dict, research_out: dict | None, calc: dict | None, concept_out: dict | None) -> dict:
    """What stages 1-4 established: the labelled numbers, the references, the process limits, the shape class.

    -> {numbers, references, limits, standards, shape_class, shape_reason, given, rules, flat, prompt}. `prompt` is
    the same basis as text, so the writer gets it inside its own prompt and the Studio can show it unchanged.
    """
    numbers = []
    for n in (calc or {}).get("numbers") or []:
        if not n.get("k"):
            continue
        numbers.append({"k": str(n["k"]), "value": n.get("value"), "unit": n.get("unit"),
                        "label": n.get("label"), "source": n.get("source") or n.get("standard"),
                        "tier": n.get("tier"), "text": n.get("text")})
    src = list((research_out or {}).get("sources") or [])
    references = [{"title": s.get("title"), "url": s.get("url"),
                   "key_features": list(s.get("key_features") or [])[:6]}
                  for s in src if s.get("kind") == "product"]
    limits = [{"process": s.get("process"), "rule": s.get("rule"), "values_mm": dict(s.get("values_mm") or {}),
               "source": s.get("source"), "source_status": s.get("source_status")}
              for s in src if s.get("kind") == "process"]
    standards = [{"name": s.get("name"), "applies": s.get("applies"), "table": s.get("table")}
                 for s in src if s.get("kind") == "standard"]
    basis = {"numbers": numbers, "references": references, "limits": limits, "standards": standards,
             "shape_class": (concept_out or {}).get("shape_class"),
             "shape_reason": (concept_out or {}).get("reason"),
             "given": [n["k"] for n in numbers if n.get("label") == rules.GIVEN],
             "rules": list(BASIS_RULES),
             "flat": {n["k"]: n["value"] for n in numbers if isinstance(n.get("value"), (int, float))}}
    basis["prompt"] = basis_prompt(basis)
    return basis


def basis_prompt(basis: dict) -> str:
    """The design basis as the writer reads it: every number with its label and source, the references, the limits."""
    lines = ["DESIGN BASIS (fixed for every variant; nothing here may be changed)"]
    lines.append("Numbers, each with the label and the source it came from:")
    for n in basis.get("numbers") or []:
        unit = f" {n['unit']}" if n.get("unit") else ""
        lines.append(f"- {n['k']} = {n.get('value')}{unit} [{n.get('label')}] "
                     f"{str(n.get('source') or '')[:200]}"[:300])
    if not basis.get("numbers"):
        lines.append("- (no number was established; ask instead of inventing one)")
    lines.append(f"Shape class: {basis.get('shape_class') or 'prismatic'}"
                 + (f" ({basis.get('shape_reason')})" if basis.get("shape_reason") else ""))
    refs = basis.get("references") or []
    if refs:
        lines.append("References:")
        for r in refs[:4]:
            feats = "; ".join(str(x) for x in (r.get("key_features") or [])[:4])
            lines.append(f"- {r.get('title') or 'reference'} {r.get('url') or ''}"
                         + (f" - {feats}" if feats else "")[:260])
    lims = basis.get("limits") or []
    if lims:
        lines.append("Process limits (the engine's own tables, with their source):")
        for l in lims[:4]:
            vals = ", ".join(f"{k} = {v} mm" for k, v in (l.get("values_mm") or {}).items())
            lines.append(f"- {l.get('process')}: {l.get('rule')} ({vals}) [{l.get('source_status') or 'unverified'}]"
                         f" {str(l.get('source') or '')[:180]}")
    lines.append("Rules:")
    lines += [f"- {r}" for r in basis.get("rules") or []]
    return "\n".join(lines)[:4000]


# A feature template names its sizes (length, width, thickness); the reader keeps the sentence's own order
# (size_1..size_n) because it must not invent a role. These words, when the sentence writes them next to a number,
# name the role; otherwise the shape class's usual order is used and the spec says the role was read that way.
_ROLE_WORDS = (("length_mm", r"long|length|panjang"), ("width_mm", r"wide|width|lebar"),
               ("height_mm", r"height|high|tinggi"), ("thickness_mm", r"thick(?:ness)?|tebal"),
               ("depth_mm", r"deep|depth|kedalaman"), ("diameter_mm", r"diameter|dia\b|diameter"),
               ("wall_t", r"wall|dinding"))
_ROLE_ORDER = {"revolve": ("diameter_mm", "length_mm", "thickness_mm"),
               "prismatic": ("length_mm", "width_mm", "thickness_mm"),
               "sheet": ("length_mm", "width_mm", "thickness_mm"),
               "frame": ("length_mm", "width_mm", "thickness_mm")}
# a size left after the main order gets the next side of the envelope, so a four-size sentence can feed a channel
_ROLE_EXTRA = ("height_mm", "depth_mm")
# the shape a concept names picks the feature template when that template's own sizes are there (rule A: the
# variants differ in shape); when they are not, the shape class's template is used instead, never a wrong guess
_HINT_WORDS = (("bracket_l", ("l bracket", "l-bracket", "l shaped", "angle bracket")),
               ("channel", ("u-channel", "u channel", "channel", "c-channel")),
               ("gusset", ("gusset", "triangle")), ("plate_pocket", ("pocket", "lightened", "ribbed")),
               ("flange", ("flange", "bolt flange")), ("housing", ("housing", "enclosure")),
               ("tube", ("tube", "sleeve")), ("shaft_step", ("stepped shaft", "shaft")))


def role_sizes(read_out: dict, basis: dict) -> list:
    """The basis numbers under the names a feature template reads -> [{k, value, role_of, role_read}].

    The number is the engineer's (label `given`, source `you`); what this adds is which side of the part it is. A
    role the sentence states ("6 mm thick", "panjang 80") is read from those words; a role nobody stated comes from
    the shape class's usual order and is marked `role_read: "the order of the sizes"`, never hidden.
    """
    request = str(read_out.get("request") or "")
    have = {n.get("k") for n in basis.get("numbers") or []}
    given = [n for n in basis.get("numbers") or [] if n.get("label") == rules.GIVEN
             and isinstance(n.get("value"), (int, float))]
    out, used = [], set()
    for n in given:
        text = str(n.get("text") or f"{n['value']:g}").strip()
        for key, words in _ROLE_WORDS:
            if re.search(rf"{re.escape(text)}\s*(?:{words})\b", request, re.I) or \
                    re.search(rf"\b(?:{words})\s*[:=]?\s*{re.escape(text)}", request, re.I):
                if key not in have and key not in used:
                    out.append({"k": key, "value": n["value"], "role_of": n["k"],
                                "role_read": f"the words next to {text}"})
                    used.add(key)
                break
    order = _ROLE_ORDER.get(str(basis.get("shape_class") or "prismatic"), ()) + _ROLE_EXTRA
    free = [n for n in given if n["k"] not in {x["role_of"] for x in out}]
    for key, n in zip([k for k in order if k not in have and k not in used], free):
        out.append({"k": key, "value": n["value"], "role_of": n["k"],
                    "role_read": "the order of the sizes (nobody named this side)"})
        used.add(key)
    return out


def template_hint(concept: dict) -> str | None:
    """The feature template a concept's own words name ("U-channel" -> channel), or None."""
    text = f"{concept.get('name') or ''} {concept.get('idea') or ''}".lower()
    for tpl, words in _HINT_WORDS:
        for w in words:                      # whole words: "U-channel bracket" must not match "l bracket"
            if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text):
                return tpl
    return None


def variant_spec(basis: dict, read_out: dict, concept: dict, index: int) -> dict:
    """One variant as a part spec for the ladder: the basis numbers keep their source, the material stays unnamed
    when the sentence named none (never a silent steel), and `basis_text` travels into the recipe writer's prompt."""
    given = [n["k"] for n in basis.get("numbers") or [] if n.get("label") == rules.GIVEN]
    numbers = []
    for n in basis.get("numbers") or []:
        v = n.get("value")
        if not n.get("k") or not isinstance(v, (int, float)):
            continue
        label = n.get("label")
        if label == rules.GIVEN:
            numbers.append({"k": n["k"], "value": v, "unit": n.get("unit") or "mm", "source": "you"})
        elif label == rules.ASSUMED:
            numbers.append({"k": n["k"], "value": v, "unit": n.get("unit") or "mm",
                            "source": "table:" + str(n.get("source") or "IDRIS table"), "assumed": True})
        else:
            numbers.append({"k": n["k"], "value": v, "unit": n.get("unit") or "", "source": "computed",
                            "method": str(n.get("source") or "computed in the calculate stage")[:200],
                            "from": given})
    spec = {"name": str(concept.get("name") or f"Variant {index + 1}")[:60], "kind": "functional",
            "material": read_out.get("material"), "process": read_out.get("process"),
            "shape_class": basis.get("shape_class") or "prismatic",
            "shape_reason": basis.get("shape_reason"), "numbers": numbers,
            "basis_text": basis.get("prompt") or "",
            "concept": {"name": concept.get("name"), "idea": concept.get("idea")}}
    for r in role_sizes(read_out, basis):
        numbers.append({"k": r["k"], "value": r["value"], "unit": "mm", "source": "you",
                        "role_of": r["role_of"], "role_read": r["role_read"]})
    spec["numbers"] = numbers
    return spec


def _basis_recipe(provider, basis: dict, concept: dict, deadline=None):
    """Rung 1 for one variant: a feature recipe written from the design basis, with the shape template as the safe
    fallback when no AI is configured or the recipe is refused."""
    import design_ladder
    import feature_recipe
    ask_ai = design_ladder._recipe_ai_allowed()

    def fn(spec, numbers, cls):
        if ask_ai:
            message = (f"{concept.get('name') or 'variant'}"
                       + (f": {concept.get('idea')}" if concept.get("idea") else ""))
            rec = feature_recipe.ai_recipe(message, numbers["flat"],
                                           {**spec, "basis_text": basis.get("prompt") or ""},
                                           cls["shape_class"], provider=provider, deadline=deadline)
            if rec.get("steps"):
                return rec
        base = feature_recipe.template_for(cls["shape_class"], numbers["flat"], spec.get("holes"),
                                           spec.get("fillet_mm"), hint=spec.get("template"),
                                           sheet=spec.get("sheet_features"))
        hint = template_hint(concept)
        if hint:
            # the concept names a shape: use that template when its own sizes are there, else keep the safe base
            named = feature_recipe.template_for(cls["shape_class"], numbers["flat"], spec.get("holes"),
                                                spec.get("fillet_mm"), hint=hint,
                                                sheet=spec.get("sheet_features"))
            if named:
                return named
        return base
    return fn


def _variant_row(res: dict, concept: dict, index: int) -> dict:
    """One variant row: its rung, its feature tree or code, and the reason it stopped when it did not build.

    A local envelope (`fidelity: placeholder`) is not a rung: it stays in `preview` and the variant is `failed`,
    because a box drawn as a stand-in is never a variant the engineer may choose.
    """
    cad = res.get("cad") if isinstance(res.get("cad"), dict) else {}
    placeholder = str(cad.get("fidelity") or "") == "placeholder"
    ok = bool(res.get("ok") and cad) and not placeholder
    rung = "hybrid" if res.get("hybrid") else str(res.get("rung") or ("features" if ok else "failed"))
    if placeholder:
        rung = "failed"
    tree = cad.get("feature_tree") or []
    why = None
    if not ok:
        tried = (res.get("report") or {}).get("rungs_tried") or []
        why = str(("only a labelled placeholder could be drawn, not a design" if placeholder else "")
                  or ((tried[-1] if tried else {}) or {}).get("error") or res.get("answer") or "not built")[:300]
    return {"variant": index + 1, "name": str((concept or {}).get("name") or f"Variant {index + 1}")[:60],
            "idea": str((concept or {}).get("idea") or "")[:200], "ok": ok, "rung": rung,
            "cad": cad if ok else None, "preview": cad if placeholder else None,
            "features": [str(s.get("name") or s.get("type") or s.get("id") or "")[:60]
                         for s in tree if isinstance(s, dict)][:24],
            "feature_count": len(tree), "ai_code_step": res.get("ai_code_step"),
            "error": None if ok else why, "read_by": res.get("read_by") or res.get("shape_class")}


# ------------------------------------------------------------------ the activity feed (rule 9)
def _say(feed, stage: str, kind: str, title: str, detail: str = "", variant=None, **extra) -> None:
    """One row of what the job really did. A missing feed (a unit test) simply writes nothing."""
    if feed is None:
        return
    feed.stage = stage
    feed.add(stage, kind, title, detail, variant, **extra)


def _thinking_row(feed):
    """The sink llm streams thinking blocks into: one row per block, its first sentence as the title.

    Nothing is made up here: when the model sends no thinking text the sink is never called (rule 9).
    """
    def sink(text: str) -> None:
        body = str(text or "").strip()
        if not body:
            return
        first = re.split(r"(?<=[.!?])\s+", body, 1)[0]
        title = (first[:117] + "…") if len(first) > 120 else first
        _say(feed, feed.stage, "thinking", title, body[:4000])
    return sink


def _dfm_state(variant: dict) -> dict:
    """Rule 6 for one variant's DFM: running with its numbers, or unavailable with the solver's own reason."""
    cad = variant.get("cad") if isinstance(variant.get("cad"), dict) else None
    if not cad:
        return rules.analysis_state(rules.UNAVAILABLE, endpoint="/dfm/part",
                                    reason=str(variant.get("error") or "this variant has no geometry to check"))
    try:
        out = dfm_rules.check(cad)
    except Exception as e:
        return rules.analysis_state(rules.UNAVAILABLE, endpoint="/dfm/part", reason=f"{type(e).__name__}: {e}")
    nums, bad = [], []
    for c in out.get("checks") or []:
        if c.get("status") not in ("pass", "fail") or not isinstance(c.get("value"), (int, float)):
            continue
        try:
            nums.append({**rules.label_number(c["value"], rules.COMPUTED, unit=c.get("unit"),
                                              standard=str(c.get("source") or "physics/dfm_rules.py")[:300]),
                         "k": str(c.get("id") or "dfm"), "status": c.get("status")})
        except rules.UnlabelledNumber as e:
            bad.append({"k": c.get("id"), "reason": str(e)})
    if not nums:
        return rules.analysis_state(rules.UNAVAILABLE, endpoint="/dfm/part",
                                    reason="this variant's geometry has no DFM number to report")
    return {**rules.analysis_state(rules.RUNNING, numbers=nums, endpoint="/dfm/part"),
            "failed": len(out.get("failed") or []), "warned": len(out.get("warned") or []),
            "unlabelled": bad}


def _measure_state(variant: dict, measurements: dict | None = None) -> dict:
    """The kernel runs in the browser: without its measurement the size check is unavailable, never a pass."""
    if isinstance(measurements, dict) and measurements:
        return {"state": rules.RUNNING, "numbers": [], "measured": True,
                "note": "kernel measurements were supplied with the request"}
    return rules.analysis_state(rules.UNAVAILABLE, endpoint="the CAD kernel in the browser",
                                reason="the kernel that measures the built solid runs in IDRIS Studio's browser, "
                                       "so no variant was measured on the server")


PREVIEW_LABEL = "Preview — not built"          # rule 10: on every card, until it is built
# Part 4 (5 Dec 2026): an outline drawn only because the sketch failed is not a preview of this part. Four nozzle
# previews carried `sketch_error` and looked exactly like a normal preview, so a reader took invented geometry for
# a result. They are labelled as broken, with the reason, and they never count as `preview_ready`.
PREVIEW_BROKEN = "Preview rusak — bukan hasil"
ESTIMATE_LABEL = "estimated from concept"      # the only kind of score a preview may carry
WORKERS_ENV = "IDRIS_VARIANT_WORKERS"


def preview_workers(count: int) -> int:
    """IDRIS_VARIANT_WORKERS, capped at the number of previews and at 5 by default (rule 10)."""
    try:
        want = int(os.environ.get(WORKERS_ENV, "") or 5)
    except ValueError:
        want = 5
    return max(1, min(int(count or 1), want if want > 0 else 1))


_SVG_NUM = re.compile(r"-?\d+(?:[.,]\d+)?")
# coordinates, viewBox sizes, stroke widths and the common path constants a drawing needs. They are drawing
# numbers, not part numbers; a number that is neither one nor in the design basis refuses the sketch.
_SVG_BOILER = {0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 24, 28, 30, 32, 36, 40, 44, 45, 48, 50, 56, 60,
               64, 70, 72, 75, 80, 90, 96, 100, 110, 120, 128, 140, 150, 160, 180, 200, 210, 220, 240, 250,
               260, 280, 300, 320, 330, 340, 350, 360, 400, 420, 480, 500, 560, 600, 640, 700, 800, 900, 1000}


def _numbers_in(text: str) -> set:
    out = set()
    for tok in _SVG_NUM.findall(str(text or "")):
        try:
            out.add(abs(float(tok.replace(",", "."))))
        except ValueError:
            continue
    return out


# Part 3 of 5 Dec 2026: only a DIMENSION LABEL is a number about the part. The drawing's own numbers - x/y
# coordinates, viewBox extents, stroke-width, transform scale - are how the picture is drawn, not what it says. The
# old check compared every number in the SVG with the design basis, so almost every honest preview was refused and
# labelled "Preview rusak": the checker was wrong, not the picture.
_SVG_TEXT = re.compile(r"<text\b[^>]*>(.*?)</text>", re.S | re.I)
_DATA_DIM = re.compile(r"data-dim\s*=\s*([\"'])(.*?)\1", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
# A label may state an angle the drawing needs (a chamfer's 45 deg, a square corner's 90 deg) without a basis size:
# an angle is not a size of the part.
_LABEL_BOILER = {0.0, 45.0, 90.0, 180.0, 360.0}


def _label_numbers(svg: str) -> set:
    """The numbers written as dimension labels: in a <text> element, or in a `data-dim` attribute (Part 3)."""
    out = set()
    for m in _SVG_TEXT.finditer(str(svg or "")):
        out |= _numbers_in(_TAG.sub(" ", m.group(1)))
    for m in _DATA_DIM.finditer(str(svg or "")):
        out |= _numbers_in(m.group(2))
    return out


def sketch_numbers_ok(svg: str, basis: dict) -> tuple:
    """-> (ok, the label numbers that are not in the design basis).

    Only dimension labels are judged (Part 3 of 5 Dec 2026). A sketch may not label the part with a size nobody
    established; it may draw itself with any coordinate, viewBox or stroke width it needs.
    """
    allowed = {abs(float(n["value"])) for n in (basis or {}).get("numbers") or []
               if isinstance(n.get("value"), (int, float))}
    extra = sorted(_label_numbers(svg) - allowed - _LABEL_BOILER)
    return (not extra), extra


def _template_svg(basis: dict, spec: dict, template: dict) -> str:
    """A front and a side outline of the template, drawn at the concept's own sizes (no kernel, no AI)."""
    flat = {n.get("k"): n.get("value") for n in spec.get("numbers") or []
            if isinstance(n.get("value"), (int, float))}
    vals = [v for v in flat.values() if isinstance(v, (int, float))]
    L = flat.get("length_mm") or flat.get("diameter_mm") or (vals[0] if vals else 100)
    W = flat.get("width_mm") or flat.get("diameter_mm") or (vals[1] if len(vals) > 1 else L)
    T = flat.get("thickness_mm") or (vals[2] if len(vals) > 2 else max(1.0, L / 20))
    name = str(template.get("title") or spec.get("name") or "part")[:40]
    # A generic outline (Bagian 4's last resort when no feature template and no sketch exists) knows no roles: it
    # may not call the second number a thickness or the first one a length. It says which basis numbers it drew.
    generic = bool(template.get("generic"))
    sw = max(L, W)
    sc = 200.0 / sw if sw else 1.0
    l, w, t = L * sc, W * sc, max(4.0, T * sc)
    head = (("outline of the basis numbers: " + ", ".join(f"{v:g}" for v in vals[:4]) + " mm")
            if generic else f"front {L:g} × {W:g} mm")
    side = ("second view, schematic" if generic else f"side, {T:g} mm thick")

    def esc(s):
        return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="320" height="200" '
            f'role="img" aria-label="{esc(name)} - preview">'
            f'<rect x="24" y="24" width="{l:.1f}" height="{w:.1f}" fill="#e8eef8" stroke="#44536b" stroke-width="1.5"/>'
            f'<rect x="24" y="148" width="{l:.1f}" height="{t:.1f}" fill="#e8eef8" stroke="#44536b" stroke-width="1.5"/>'
            f'<text x="24" y="16" font-family="system-ui" font-size="11" fill="#44536b">{esc(head)}</text>'
            f'<text x="24" y="140" font-family="system-ui" font-size="11" fill="#44536b">{esc(side)}</text>'
            f'<text x="24" y="186" font-family="system-ui" font-size="10" fill="#7a8698">template outline, not built</text>'
            f'</svg>')


SKETCH_SYSTEM = ("You draw a 2D preview sketch of an engineering concept as one SVG. "
                 "Front view on the left, side view on the right, thin dark lines on a light background, no colour "
                 "gradients. Label each view with its size. Put every dimension label in a <text> element and give "
                 "that element data-dim=\"<parameter name>\" (for example data-dim=\"length_mm\"), so the label is "
                 "tied to the design basis. Use ONLY the numbers given in the design basis inside labels: never "
                 "invent, round to a new number, or add a size. Coordinates, viewBox and stroke widths are free - "
                 "they draw the picture, they are not sizes of the part. Answer with the SVG element only, no "
                 "prose, no markdown fence.")


def sketch_svg(concept: dict, basis: dict, provider=None) -> dict:
    """Claude draws the concept as a 2D SVG at effort low. -> {svg} or {error}.

    The drawing is refused when it contains a number the design basis does not have (rule 10): an invented
    dimension in a picture is still an invented number.
    """
    try:
        prompt = (f"Concept: {concept.get('name') or 'variant'}"
                  + (f" - {concept.get('idea')}" if concept.get("idea") else "")
                  + f"\n\n{basis.get('prompt') or ''}\n\nDraw the front and side views as one SVG 320x200.")
        text, _model = llm.call_provider(provider or (llm.provider_order() or [None])[0], SKETCH_SYSTEM,
                                         prompt, 900, thinking="low")
    except Exception as e:
        return {"error": f"no preview: the sketch could not be drawn ({type(e).__name__}: {str(e)[:160]})"}
    m = re.search(r"<svg\b.*?</svg>", str(text or ""), re.S | re.I)
    if not m:
        return {"error": "no preview: the answer carried no SVG"}
    ok, extra = sketch_numbers_ok(m.group(0), basis)
    if not ok:
        return {"error": "no preview: a dimension label in the sketch is not in the design basis ("
                         + ", ".join(f"{x:g}" for x in extra[:4]) + ")"}
    return {"svg": m.group(0)}


def score_for(basis: dict, read_out: dict, concept: dict) -> dict:
    """What can honestly be scored before anything is built: how well the concept matches the brief.

    No mass, no measured size, no DFM and no strength: those need the kernel and would be claims about a part
    nobody built. Every value is labelled `estimated from concept`.
    """
    words = {w for w in re.findall(r"[a-z]{4,}", str(read_out.get("request") or "").lower())
             if w not in ("with", "from", "that", "this", "make", "made", "into", "design")}
    text = f"{concept.get('name') or ''} {concept.get('idea') or ''}".lower()
    hit = len([w for w in words if w in text])
    fit = round(hit / len(words), 2) if words else 0.0
    values = [{"k": "brief_fit", "value": fit, "unit": "ratio", "label": ESTIMATE_LABEL,
               "source": f"{hit} of {len(words)} content words of the brief appear in the concept's name and idea"}]
    wall = next((n for n in basis.get("numbers") or [] if n.get("k") == "wall_t"
                 and isinstance(n.get("value"), (int, float))), None)
    limit = None
    for row in basis.get("limits") or []:
        if row.get("rule") == "minimum wall":
            limit = (row.get("values_mm") or {}).get(read_out.get("material") or "") or None
    if wall and limit:
        values.append({"k": "min_wall", "value": wall["value"], "unit": "mm", "label": ESTIMATE_LABEL,
                       "limit": limit, "pass": float(wall["value"]) >= float(limit),
                       "source": "the basis wall against the DFM table's minimum for this process and material"})
    return {"label": ESTIMATE_LABEL, "values": values,
            "basis": "the concept text and the design basis only; nothing was built or measured"}


def preview_for(basis: dict, read_out: dict, concept: dict, index: int, provider=None, svg_fn=None) -> dict:
    """One preview: a template outline (cheap, no AI) or a 2D sketch from Claude. Never a built part."""
    import feature_recipe
    spec = variant_spec(basis, read_out, concept, index)
    flat = {n.get("k"): n.get("value") for n in spec.get("numbers") or []
            if isinstance(n.get("value"), (int, float))}
    hint = template_hint(concept)
    template = feature_recipe.template_for(str(basis.get("shape_class") or "prismatic"), flat, hint=hint)
    row = {"variant": index + 1, "name": str(concept.get("name") or f"Variant {index + 1}")[:60],
           "idea": str(concept.get("idea") or "")[:200], "concept": concept, "spec": spec,
           "label": PREVIEW_LABEL, "score": score_for(basis, read_out, concept),
           "built": False, "ok": False, "rung": None, "cad": None, "build": None,
           "checks": {"state": "not_built", "reason": "nothing is measured or checked before it is built"}}
    if template and template.get("steps"):
        row["preview"] = {"state": "ok", "kind": "template", "label": PREVIEW_LABEL,
                          "svg": _template_svg(basis, spec, template),
                          "source": f"feature template '{template.get('template') or 'shape class'}', "
                                    f"drawn as an outline (not built)"}
        return row
    if svg_fn is not None:
        got = svg_fn(concept, basis) or {}
    elif provider or llm.provider_order():
        got = sketch_svg(concept, basis, provider) or {}
    else:
        got = {"error": "no preview: no AI provider is configured, so no sketch was drawn"}
    if got.get("svg"):
        row["preview"] = {"state": "ok", "kind": "sketch", "label": PREVIEW_LABEL, "svg": got["svg"],
                          "source": "a 2D sketch from the concept (not built)"}
    else:
        reason = str(got.get("error") or "no preview could be drawn")[:300]
        numbers = [n for n in spec.get("numbers") or [] if isinstance(n.get("value"), (int, float))]
        if len(numbers) >= 2:
            # Bagian 4 (4 Dec 2026, kept) : no feature template and no sketch, but the basis has numbers - draw the
            # labelled outline at exactly those numbers, so the job still has something to show. Bagian 4 of 5 Dec
            # 2026: it is a BROKEN preview, not a normal one. It keeps its reason, and it never counts as ready.
            row["preview"] = {
                "state": "broken", "kind": "outline", "label": PREVIEW_BROKEN, "broken": True,
                "sketch_error": reason, "reason": f"preview rusak: {reason}",
                "dimensions": [n.get("value") for n in numbers
                               if isinstance(n.get("value"), (int, float))],
                "svg": _template_svg(basis, spec, {"title": row["name"], "generic": True}),
                "source": (f"preview rusak: an outline at the basis numbers only (not built); "
                           f"the sketch failed: {reason}")}
        else:
            row["preview"] = {"state": "unavailable", "kind": "none", "label": PREVIEW_LABEL,
                              "reason": reason}
    return row


# ------------------------------------------------------------------ the concepts, and why there are none
# Bagian 4 (4 Dec 2026): the nozzle job closed in 10 s with 0 previews and not one line saying why. A job may still
# fail - a provider that is down cannot be willed back - but it may never fail silently. The reader is asked once,
# once more with more room when the first answer could not be read, and then the shape class's own templates keep
# the design moving, labelled with the reason the AI could not help. `job_state` at the end of `run` decides whether
# such a job is `done`, `needs_input` or `failed`; it is never `done` without at least one preview.
CONCEPTS_RETRY_TOKENS = 32000
TEMPLATE_CONCEPTS = {
    "revolve": (("Bell profile", "a smooth bell around a throat"),
                ("Conical profile", "straight cone sections meeting at the throat"),
                ("Stepped shell", "cylindrical steps instead of a curve")),
    "prismatic": (("Flat plate", "a plate with the given outline"),
                  ("L-bracket", "two legs at a right angle with a gusset"),
                  ("U-channel", "a channel section with the same wall")),
    "sheet": (("Bent sheet bracket", "one thickness bent on a press brake"),
              ("Folded channel", "a folded channel with the same flat pattern"),
              ("Gusseted plate", "a flat plate with a welded or folded gusset")),
    "frame": (("Rectangular frame", "four members in one plane"),
              ("Truss frame", "diagonal members between the same rails"),
              ("Space frame", "two planes tied with diagonals")),
    "freeform": (("Sculpted shell", "a curved skin over the same envelope"),
                 ("Ruled surface", "straight rulings between the same edges"),
                 ("Thickened curve", "a curved wall with the given thickness")),
}


def template_concepts(shape_class: str | None, count: int) -> list:
    """The shape class's own constructions, at least three, so a design still has something to compare.

    They are named by their shape, never by a size, and the caller labels them "concepts from templates (AI
    unavailable: ...)": a template concept is a fallback an engineer can see through, not an AI answer.
    """
    rows = TEMPLATE_CONCEPTS.get(str(shape_class or "prismatic"), TEMPLATE_CONCEPTS["prismatic"])
    n = max(3, min(int(count or 3), 10))
    out = []
    for i in range(n):
        name, idea = rows[i % len(rows)]
        if i >= len(rows):
            name = f"{name} variant {i // len(rows) + 1}"
        out.append({"name": name, "idea": idea, "template": True})
    return out


def _lister_kwargs(lister, prompt: str, min_tokens: int | None) -> dict:
    """The keywords a concept reader accepts: the basis and the token floor only where its signature has them.

    A reader written before the basis existed (a test's two-argument lambda, an older caller) still works, and a
    TypeError from inside the reader is not hidden by a retry that pretends it was a signature problem.
    """
    import inspect
    try:
        params = inspect.signature(lister).parameters
    except (TypeError, ValueError):
        return {}
    wide = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
    kw = {}
    if wide or "basis_text" in params:
        kw["basis_text"] = prompt
    if min_tokens is not None and (wide or "min_tokens" in params):
        kw["min_tokens"] = min_tokens
    return kw


def _error_row(err) -> dict:
    """What the feed may say about a failed reader: provider, HTTP status, a short message, why AI is blocked.

    No key, no prompt and none of the engineer's words: `ai_budget` says when the daily/monthly guard stopped the
    call, and the provider's own status code says the rest.
    """
    import ai_budget
    row = {"provider": getattr(err, "provider", None) or "(none)", "status": getattr(err, "http", None),
           "message": str(err)[:300]}
    try:
        blocked = ai_budget.gate() or (ai_budget.usage() or {}).get("blocked_reason")
    except Exception:
        blocked = None
    if blocked:
        row["ai_budget"] = str(blocked)[:200]
    return row


def _describe_error(row: dict) -> str:
    bits = [f"provider {row.get('provider')}"]
    if row.get("status"):
        bits.append(f"HTTP {row['status']}")
    bits.append(str(row.get("message") or "no answer"))
    if row.get("ai_budget"):
        bits.append(f"AI budget: {row['ai_budget']}")
    return " · ".join(bits)[:500]


def previews(request: str, read_out: dict, count: int, provider=None, lister=None, basis=None,
             feed=None, preview_fn=None, workers: int | None = None) -> dict:
    """Stage 5 as rule 10 defines it: concepts plus a preview each, drawn in parallel, nothing built.

    `concepts_for` runs once (never once per variant), the previews are drawn by several threads, and each one
    is written to the feed as it finishes while `variants` keeps the variant order.

    When the reader fails or names nothing, the feed says why (provider, HTTP status, message, AI budget), the call
    is retried once with more room, and the shape class's templates answer with at least three concepts labelled
    `concepts from templates (AI unavailable: <reason>)`. A stage that ends with no preview at all carries that
    reason in `concept_error`, so `run` can never close a job silently.
    """
    import ai_status
    import cad_router
    count = int(count or rules.variants_for(rules.RULE_PART))
    basis = basis or design_basis(read_out, {}, {}, {})
    lister = lister or cad_router.concepts_for
    concepts, concept_error, concept_source = [], None, None
    if feed is not None:
        feed.stage = "variants"
        feed.step(f"asking for {count} concept(s)")
    for attempt, tokens in ((1, None), (2, CONCEPTS_RETRY_TOKENS)):
        try:
            proposed = lister(request, count, provider, **_lister_kwargs(lister, basis.get("prompt"), tokens))
            got = [c for c in (proposed or []) if isinstance(c, dict) and c.get("name")]
            if got:
                concepts, concept_source = got, "the concept reader"
                break
            err = None
            concept_error = f"the concept reader returned no concept (asked for {count})"
            row = {"provider": "(reader)", "status": None, "message": concept_error}
        except Exception as e:                       # a reader fault is a reason, not a crash
            err = e
            row = _error_row(e)
            concept_error = _describe_error(row)
        _say(feed, "variants", "error",
             ("No concept from the reader" if attempt == 1 else "No concept from the reader, after a retry"),
             _describe_error(row) + (" · retrying with more room" if attempt == 1 else ""))
        ai_status.note(row.get("provider"), row.get("status"), _describe_error(row))
        if feed is not None:
            feed.step("retrying the concept reader" if attempt == 1 else "falling back to the shape template")
    if not concepts:
        concepts = template_concepts((basis or {}).get("shape_class"), count)
        concept_source = f"concepts from templates (AI unavailable: {concept_error or 'no reason was given'})"
        _say(feed, "variants", "note", "Concepts from the shape class, because the reader could not answer",
             concept_source[:500])
    rows: list = [None] * len(concepts)
    made, failed, broken = 0, 0, 0
    if feed is not None:
        feed.stage = "variants"
        feed.step(f"drawing {len(concepts)} preview(s)")
    if concepts:
        fn = preview_fn or (lambda c, b, i: preview_for(b, read_out, c, i, provider))
        pool = ThreadPoolExecutor(max_workers=preview_workers(len(concepts)) if workers is None
                                  else max(1, int(workers)))
        sink = llm.current_thinking_sink()

        def carry_sink(c, b, i):
            """A worker thread has its own slot: carry the job's thinking sink into it, then clear it."""
            if sink:
                llm.set_thinking_sink(sink)
            try:
                return fn(c, b, i)
            finally:
                llm.clear_thinking_sink()

        try:
            futures = {pool.submit(carry_sink, c, basis, i): i for i, c in enumerate(concepts)}
            for fut in as_completed(futures):
                # Stop is checked after at least one preview is stored, so a stop never throws away work
                if feed is not None and feed.stopped and any(rows):
                    for f in futures:
                        f.cancel()
                    break
                i = futures[fut]
                c = concepts[i]
                try:
                    row = fut.result()
                except Exception as e:   # one preview's fault is its own reason
                    row = preview_for(basis, read_out, c, i, provider=provider,
                                      svg_fn=lambda *_: {"error": f"{type(e).__name__}: {e}"[:200]})
                rows[i] = row
                state = (row.get("preview") or {}).get("state")
                if state == "ok":
                    made += 1
                    _say(feed, "variants", "preview", f"Preview {row['variant']}: {row['name']}",
                         str(row["preview"].get("source") or ""), variant=row["variant"])
                elif state == "broken":
                    # Part 4: shown, with its reason, but never as a preview of this part.
                    broken += 1
                    _say(feed, "variants", "error",
                         f"Preview rusak for variant {row['variant']}",
                         str((row.get("preview") or {}).get("reason") or "")[:300], variant=row["variant"])
                else:
                    failed += 1
                    _say(feed, "variants", "error", f"No preview for variant {row['variant']}",
                         str((row.get("preview") or {}).get("reason") or ""), variant=row["variant"])
        finally:
            pool.shutdown(wait=True)
    rows = [r for r in rows if r]
    return {"variants": rows, "built": 0, "previews": made, "no_preview": failed, "broken": broken,
            "stopped": bool(feed is not None and feed.stopped),
            "asked": count, "written": len(rows), "tried": {"asked": count, "proposed": len(concepts)},
            "concept_source": concept_source, "concept_error": concept_error,
            "concept_templates": bool(concepts and all(c.get("template") for c in concepts)),
            "basis": basis, "label": PREVIEW_LABEL, "score_label": ESTIMATE_LABEL,
            "answer": (f"{len(rows)} concept(s), {made} with a preview, {broken} rusak and {failed} without; "
                       f"nothing is built until you pick one, all from the same design basis: "
                       f"{len(basis.get('numbers') or [])} labelled number(s), "
                       f"{len(basis.get('references') or [])} reference(s), "
                       f"{len(basis.get('limits') or [])} process limit(s)."),
            "read_by": "concepts once, previews in parallel (template outline or 2D sketch), nothing built"}


def build_variant(row: dict, basis: dict, read_out: dict, request: str, provider=None, recipe_fn=None,
                  code_fn=None, step_writer=None, measurements: dict | None = None, deadline=None,
                  feed=None, check_fn=None, renders=None, vision_fn=None) -> dict:
    """Build ONE preview into a real variant: the full ladder, then DFM, measurement and the visual check.

    The preview stays on the row whatever happens, so a failed build is a reason next to the picture rather
    than a lost variant.
    """
    import design_ladder
    index = max(0, int(row.get("variant") or 1) - 1)
    concept = row.get("concept") or {"name": row.get("name"), "idea": row.get("idea")}
    spec = row.get("spec") or variant_spec(basis, read_out, concept, index)
    message = (f"{request}\n\nVariant {index + 1}: {concept.get('name') or 'variant'}"
               + (f" - {concept['idea']}" if concept.get("idea") else ""))
    if recipe_fn is not None:
        fn = lambda s, n, cl: recipe_fn(s, n, cl, concept)
    else:
        fn = _basis_recipe(provider, basis, concept, deadline)
    _say(feed, "variants", "build", f"Building variant {index + 1}: {row.get('name')}", "full ladder",
         variant=index + 1)
    started = time.time()
    try:
        res = design_ladder.design(message, {"part_spec": spec, "design_basis": basis, "concept": concept,
                                             "read": read_out}, provider, deadline=deadline, recipe_fn=fn,
                                   code_fn=code_fn, step_writer=step_writer)
    except Exception as e:
        res = {"ok": False, "rung": "failed", "cad": None, "answer": f"{type(e).__name__}: {e}"[:300]}
    built = _variant_row(res, concept, index)
    out = {**row, "ok": built["ok"], "rung": built["rung"], "cad": built["cad"],
           "features": built["features"], "feature_count": built["feature_count"],
           "ai_code_step": built.get("ai_code_step"), "error": built.get("error"),
           "read_by": built.get("read_by"),
           "built": bool(built["ok"]), "preview": row.get("preview"),
           "build": {"rung": built["rung"], "ok": bool(built["ok"]), "seconds": round(time.time() - started, 1)}}
    # One row per feature step, carrying the tree node's own id: the Studio opens the built tree and highlights
    # the node the engineer clicked (review of 1 Dec 2026, problem 5). A step without an id still gets its row.
    tree = ((out.get("cad") or {}).get("feature_tree") or []) if isinstance(out.get("cad"), dict) else []
    for step in tree:
        if not isinstance(step, dict):
            continue
        fid = str(step.get("id") or "")
        _say(feed, "variants", "recipe_step", str(step.get("name") or step.get("type") or fid or "step"),
             f"variant {index + 1}", variant=index + 1, feature_id=fid or None)
    for step in out.get("features") or []:
        if not tree:
            _say(feed, "variants", "recipe_step", str(step), f"variant {index + 1}", variant=index + 1)
    if out["ok"]:
        out["dfm"] = _dfm_state(out)
        out["measure"] = _measure_state(out, measurements)
        out["strength"] = rules.analysis_state(
            rules.UNAVAILABLE, endpoint="/part-check",
            reason="no load was stated for this variant, so no strength check is claimed")
        out["checks"] = out["dfm"]
        _say(feed, "variants", "build", f"Variant {index + 1} built ({out['rung']})",
             f"{out['feature_count']} feature step(s)", variant=index + 1)
    else:
        # the preview survives; the reason is next to it
        out["checks"] = {"state": "not_built", "reason": out.get("error") or "not built"}
        _say(feed, "variants", "error", f"Variant {index + 1} not built", str(out.get("error") or ""),
             variant=index + 1)
    if check_fn is not None and out["ok"]:
        out = check_fn(out, basis, read_out, index, feed) or out
    if out["ok"]:
        # Bagian 4: three views from the browser, one vision check, at most one repair round
        import design_check

        def rebuild(c2):
            msg2 = f"{request}\n\nVariant {index + 1}: {c2.get('name') or ''}\n{c2.get('idea') or ''}"
            fn2 = ((lambda s, n, cl, _c=c2: recipe_fn(s, n, cl, _c)) if recipe_fn is not None
                   else _basis_recipe(provider, basis, c2, deadline))
            res2 = design_ladder.design(
                msg2, {"part_spec": variant_spec(basis, read_out, c2, index), "design_basis": basis,
                       "concept": c2, "read": read_out}, provider, deadline=deadline, code_fn=code_fn,
                recipe_fn=fn2, step_writer=step_writer)
            return _variant_row(res2, c2, index)

        checked = design_check.check_and_repair(out.get("cad"), request, concept, renders, provider,
                                                vision_fn=vision_fn, build_fn=rebuild)
        out["visual_check"] = checked.get("visual_check") or {"state": "unavailable"}
        out["visual_note"] = checked.get("note")
        vc = out["visual_check"]
        if vc.get("state") == "running":
            _say(feed, "variants", "check",
                 f"Visual check variant {index + 1}: " + ("no concrete defect" if vc.get("ok")
                                                          else f"{len(vc.get('defects') or [])} defect(s)"),
                 "; ".join(vc.get("defects") or [])[:600], variant=index + 1)
        else:
            _say(feed, "variants", "check", f"Visual check variant {index + 1} did not run",
                 str(vc.get("reason") or "")[:300], variant=index + 1)
        if checked.get("repaired") and isinstance(checked.get("cad"), dict):
            out["cad"] = checked["cad"]
            again = _variant_row({"ok": True, "rung": out.get("rung") or "features", "cad": out["cad"],
                                  "read_by": out.get("read_by")}, concept, index)
            out.update({"features": again["features"], "feature_count": again["feature_count"],
                        "dfm": _dfm_state(out)})
            _say(feed, "variants", "check", f"Fixed after visual check: variant {index + 1}",
                 str(checked.get("note") or "")[:300], variant=index + 1)
    # Part 3 (5 Dec 2026): the six statuses, from evidence. A recipe that builds is not a kernel-built solid, and
    # a recipe that does not match the brief is never validated or exportable.
    import variant_status
    st = variant_status.statuses(out)
    for k in ("preview_ready", "recipe_validated", "geometry_built", "geometry_measured",
              "dfm_status", "fea_status"):
        out[k] = st[k]
    out["status_why"] = st["why"]
    out["status_not_checked"] = st["not_checked"]
    if out.get("recipe_validated") is False:
        # Part 1 (5 Dec 2026): a mismatch is not a question for the engineer (rules 4 and 11). The work loop that
        # runs after this build retries the recipe with the contract's own list; the row keeps the honest status
        # (`recipe_validated: false`) and is never called done, but nothing here waits for the engineer.
        why = st["why"].get("recipe_validated") or "the recipe does not match the brief"
        out["recipe_mismatch"] = why
        _say(feed, "variants", "check", f"Variant {index + 1}: recipe does not match the brief yet",
             str(why)[:300] + " - the work loop retries it with a different recipe", variant=index + 1)
    return out


def variants(request: str, read_out: dict, count: int, provider=None, lister=None, basis=None,
             deadline=None, measurements: dict | None = None, recipe_fn=None, code_fn=None,
             step_writer=None, feed=None, preview_fn=None) -> dict:
    """Stage 5 as rule 10 defines it: concepts and their previews. Nothing is built here.

    The name is kept because stage 5 is still called Variants; the building happens in `build_variant`, when
    the engineer picks one. `recipe_fn`/`code_fn` are accepted for callers of the old signature and are used by
    `build_variant`, not here.
    """
    return previews(request, read_out, count, provider=provider, lister=lister, basis=basis, feed=feed,
                    preview_fn=preview_fn)


def show_and_choose(variants_out: dict, job_id: str | None = None) -> dict:
    """Stage 6: every preview with its state, waiting for the engineer to pick one and build it."""
    rows = variants_out.get("variants") or []
    built = [r for r in rows if r.get("built")]
    failed = [{"variant": r["variant"], "name": r["name"], "reason": r.get("error")} for r in built
              if not r.get("ok")]
    no_preview = [{"variant": r["variant"], "name": r["name"],
                   "reason": (r.get("preview") or {}).get("reason")} for r in rows
                  if (r.get("preview") or {}).get("state") != "ok"]
    n = len(rows)
    return {"stage": "show_and_choose", "needed": bool(rows), "variants": n, "of": n,
            "previews": int(variants_out.get("previews") or 0), "built": len([r for r in built if r.get("ok")]),
            "names": [r["name"] for r in rows], "rows": rows, "label": PREVIEW_LABEL,
            "rungs": dict(variants_out.get("rungs") or {}), "failed": failed, "no_preview": no_preview,
            "how_to_continue": (f"POST /design/job/{job_id or '<job_id>'}/build with "
                                + (f'{{"variant": 1..{n}}}' if n else "(no concept was written)")
                                + " builds the one you pick; /choose builds it and selects it")}


def run(request: str, context: dict | None = None, provider=None, variant_count: int | None = None,
        job_id: str | None = None, on_event=None, searcher=None, project_id=None, lister=None,
        recipe_fn=None, code_fn=None, step_writer=None, deadline=None,
        measurements: dict | None = None, shared_research: dict | None = None,
        feed=None, heartbeat: bool = True, preview_fn=None, count_fn=None) -> dict:
    """Rule A end to end. -> {ok, rule, stages, stage, events, numbers, research, concept, variants, ...}.

    Each stage logs a `running` event when it starts and a terminal one when it ends, so the stage plan is read
    from what really happened. A stage that raised is logged as `fail` and the job stops there.

    `shared_research` is the research a caller already ran once (an assembly runs it for the whole product and
    hands the same sources to every part): the `research` stage then logs the shared result instead of searching
    again, so N parts do not pay for N searches.
    """
    start = time.time()
    count = int(variant_count or rules.variants_for(rules.RULE_PART))
    feed = feed if feed is not None else design_feed.Feed(start)
    feed.step("reading the brief")
    beat = design_feed.start_heartbeat(feed) if heartbeat else None
    events: list = []
    out: dict = {"rule": rules.RULE_PART, "variant_count": count,
                 "variants_per_part": rules.variants_for(rules.RULE_PART)}

    def event(stage: str, step: str, status: str, **kw) -> None:
        e = {"t": round(time.time() - start, 2), "step": step, "stage": stage, "status": status, "round": 0}
        e.update(kw)
        events.append(e)
        if on_event:
            try:
                on_event(e)
            except Exception:
                pass

    def stage(name: str, step: str, fn):
        if feed.stopped:
            raise design_feed.Stopped("stopped by the engineer")
        event(name, step, "running", message=f"stage {name}: {step}")
        try:
            got = fn()
        except Exception as e:
            event(name, step, "fail", message=f"{type(e).__name__}: {e}"[:300])
            raise
        event(name, step, "pass", message=f"stage {name} finished",
              numbers={"n": len(got) if hasattr(got, "__len__") else 1})
        return got

    llm.set_thinking_sink(_thinking_row(feed))
    try:
        _say(feed, "read", "note", "Reading brief…", str(request or "")[:400])
        read_out = stage("read", "plan", lambda: read(request, context, provider))
        out["read"] = read_out
        _say(feed, "read", "note",
             f"Read: {len(read_out.get('sizes') or [])} size(s)"
             + (f", {read_out['material']}" if read_out.get("material") else "")
             + (f", {read_out['process']}" if read_out.get("process") else ""),
             ", ".join(f"{s['value']:g} mm" for s in read_out.get("sizes") or []) or
             (f"material written as '{read_out.get('material_text')}'" if read_out.get("material_text") else
              "no size was stated; it comes from research or a table"))
        feed.step("searching references")
        research_out = stage("research", "research",
                             lambda: (shared_research if shared_research else
                                      research(request, read_out, searcher=searcher, project_id=project_id)))
        out["research"] = research_out
        for q in (research_out.get("queries") or [])[:6]:
            _say(feed, "research", "search", f"Searching references: {q}", "")
        for src in (research_out.get("sources") or []):
            if src.get("kind") == "product":
                _say(feed, "research", "read_doc", str(src.get("title") or "reference"),
                     str(src.get("url") or ""))
            elif src.get("kind") == "process":
                vals = ", ".join(f"{k} {v} mm" for k, v in (src.get("values_mm") or {}).items())
                _say(feed, "research", "note", f"Process limit: {src.get('process')} {src.get('rule')}",
                     f"{vals} [{src.get('source_status') or 'unverified'}]")
        if research_out.get("error"):
            _say(feed, "research", "error", "Research unavailable", str(research_out["error"]))
        feed.step("labelling the numbers")
        calc = stage("calculate", "sizing", lambda: calculate(read_out, research_out))
        out["calc_state"] = calc.get("state")          # rule 4: needs_input only when all three tiers are empty
        out["numbers"] = calc["numbers"]
        out["questions"] = calc["questions"]
        # rule 4: the assumed values, with their source, shown beside the result and never as a stop
        out["assumptions"] = [q for q in calc["questions"] if isinstance(q, dict) and q.get("blocking") is False]
        out["unlabelled"] = calc["unlabelled"]
        for n in (calc.get("numbers") or []):
            _say(feed, "calculate", "solver",
                 f"{n.get('k')} = {n.get('value')}{(' ' + n['unit']) if n.get('unit') else ''} "
                 f"({n.get('label')})", str(n.get("source") or "")[:300])
        for q in (calc.get("questions") or []):
            # Rule 4 (Part 4 of 5 Dec 2026): an assumed value is shown beside the result, not as a stop. Only a
            # question with nothing assumed behind it is a real "needs input".
            if q.get("blocking") is False:
                _say(feed, "calculate", "note", f"Assumed {q.get('k')} = {q.get('value')} {q.get('unit') or ''}".strip(),
                     str(q.get("source") or q.get("question") or "")[:300])
            else:
                _say(feed, "calculate", "note", f"Needs input: {q.get('k')}", str(q.get("question") or ""))
        concept_out = stage("concept", "concept", lambda: concept(read_out))
        _say(feed, "concept", "note", f"Concept: {concept_out.get('shape_class')} base shape",
             str(concept_out.get("reason") or ""))
        # review of #53-#59, hole 1: one design basis leaves these four stages and reaches the writer and the Studio
        basis = design_basis(read_out, research_out, calc, concept_out)
        out["basis"] = basis
        out["concept"] = {**concept_out, "basis": {"numbers": len(basis["numbers"]),
                                                   "references": len(basis["references"]),
                                                   "limits": len(basis["limits"])}}
        # the engineer may still change the count while the job runs, up to this stage (problem 3): the job reads it
        # here, once, so a later request never rewrites a stage that already started
        if count_fn is not None:
            try:
                count = int(count_fn() or count)
            except (TypeError, ValueError):
                pass
            out["variant_count"] = count
        feed.step(f"writing {count} variant(s)")
        vout = stage("variants", "code",
                     lambda: variants(request, read_out, count, provider, lister=lister, basis=basis,
                                      deadline=deadline, measurements=measurements, recipe_fn=recipe_fn,
                                      code_fn=code_fn, step_writer=step_writer, feed=feed,
                                      preview_fn=preview_fn))
        out["variants"] = vout["variants"]
        out["variants_of"] = len(vout["variants"])
        out["previews"] = int(vout.get("previews") or 0)
        out["rungs"] = dict(vout.get("rungs") or {})
        out["variants_answer"] = vout["answer"]
        out["concepts_source"] = vout.get("concept_source")     # Bagian 4: "the concept reader" or the templates
        out["concept_error"] = vout.get("concept_error")        # the reason when the reader could not answer
        out["concepts"] = [{"name": v["name"], "idea": v["idea"], "ok": bool(v.get("built")),
                            "built": bool(v.get("built")), "checks": v.get("checks"),
                            "cad": v.get("cad"), "rung": v.get("rung"), "features": v.get("features") or [],
                            "feature_count": v.get("feature_count") or 0, "ai_code_step": v.get("ai_code_step"),
                            "answer": v.get("error") or "", "error": v.get("error"),
                            "dfm": v.get("dfm"), "measure": v.get("measure"),
                            "preview": v.get("preview"), "label": v.get("label") or PREVIEW_LABEL,
                            "score": v.get("score")} for v in vout["variants"]]
        if vout.get("stopped"):
            raise design_feed.Stopped("stopped by the engineer")
        choice = show_and_choose(vout, job_id)
        event("show_and_choose", "choose", "waiting",
              message=(f"{choice['previews']} preview(s) ready, {choice['built']} built; waiting for the "
                       f"engineer to pick one"),
              numbers={"previews": choice["previews"], "built": choice["built"], "of": choice["of"]})
        _say(feed, "choose", "note",
             f"{choice['previews']} preview(s) ready, nothing built yet; pick one to build", "")
        out["choice"] = choice
    except design_feed.Stopped:
        # rule 9: Stop keeps what is already made and says so; it never pretends the design finished
        out["stopped"] = True
        out["stop_reason"] = "stopped by the engineer; the variants already made are kept"
        _say(feed, "variants", "note", "Stopped by the engineer",
             "the work already done is kept; nothing else was started")
    except Exception as e:
        out.setdefault("errors", []).append(f"{type(e).__name__}: {e}"[:300])
        out["stop_reason"] = out["errors"][-1]
        _say(feed, "variants", "error", "The design stopped", out["stop_reason"])

    if beat is not None:
        beat.stop()
    llm.clear_thinking_sink()
    rows = _stage_rows(events)
    out["events"] = events
    out["activity"] = feed.after(0)
    out["next_after"] = feed.next_after()
    out["stages"] = rows
    out["stage"] = _stage_now(rows, events)
    out["concept_count"] = len(out.get("concepts") or [])
    out["label"] = "Not validated"
    out["checks"] = []
    out["not_checked"] = ["the CAD kernel and the strength check run in the browser: nothing was measured here, "
                          "so no variant is a validated design"]
    out["elapsed_s"] = round(time.time() - start, 1)
    out["built"] = len([v for v in out.get("variants") or [] if v.get("built")])
    out["ok"] = bool(out.get("variants"))
    # Part 3 (5 Dec 2026): the six statuses travel with the job and with every variant, each from its own evidence;
    # `built: true` from a recipe is never shown as a kernel-built solid.
    import variant_status
    for v in out.get("variants") or []:
        if not isinstance(v, dict):
            continue
        st = variant_status.statuses(v)
        for k in ("preview_ready", "recipe_validated", "geometry_built", "geometry_measured",
                  "dfm_status", "fea_status"):
            v[k] = st[k]
        v["status_why"] = st["why"]
        v["status_not_checked"] = st["not_checked"]
    # Part 5 (6 Dec 2026): the root's own status comes from the same module the events read, so the two can never
    # disagree about whether anything was built or measured.
    root_st = variant_status.root(out.get("variants") or [], questions=out.get("questions"))
    out["one_status"] = root_st
    out["built"] = root_st["built"]
    job_st = variant_status.job_statuses(out.get("variants") or [], questions=out.get("questions"))
    for k in ("preview_ready", "recipe_validated", "geometry_built", "geometry_measured",
              "dfm_status", "fea_status"):
        out[k] = job_st[k]
    out["status_why"] = job_st["why"]
    out["status_not_checked"] = job_st["not_checked"]
    out["job_status"], out["job_reason"] = job_state(out)
    # The engineer reads one answer that carries the reading, the basis, the research and every variant's rung;
    # the variants stage's own one-line summary stays in `variants_answer`.
    out["answer"] = answer_text(out)
    return out


_TERMINAL = ("pass", "fail", "warn", "not_checked")


def job_state(result: dict) -> tuple:
    """-> (status, reason): `done` only with at least one preview, `needs_input` at an open question, else `failed`.

    The 4 Dec nozzle job ended `done` in 10 s with 0 previews and an empty viewport; the Studio drew a green tick
    over nothing. A job that produced no preview did not finish, and a job waiting for a size is not finished
    either. Every branch that is not `done` carries the reason (or the question) in the same row, so the Studio can
    show it in yellow or red instead of a tick.
    """
    rows = [v for v in result.get("variants") or [] if isinstance(v, dict)]
    previews = len([v for v in rows if (v.get("preview") or {}).get("state") == "ok"])
    broken = [v for v in rows if (v.get("preview") or {}).get("state") == "broken"]
    # An advisory question (an assumed wall, rule 4) is shown beside the result and never holds the job back.
    questions = [q for q in result.get("questions") or []
                 if isinstance(q, dict) and q.get("blocking") is not False]
    if result.get("stopped"):
        return "failed", str(result.get("stop_reason") or "stopped by the engineer")[:300]
    # Part 1 of 5 Dec 2026: a recipe that is not the brief's part is never `done` - a picture is not permission to
    # claim the model is right - but it is not `needs_input` either. Rules 4 and 11: IDRIS does not ask, it fixes
    # the part itself in the work loop, and a recipe that still does not match ends `not_finished`/`unverified`.
    mismatch = [v for v in rows if v.get("recipe_validated") is False]
    if mismatch:
        why = ""
        for v in mismatch:
            contract = v.get("contract") if isinstance(v.get("contract"), dict) else {}
            bits = [str(m.get("why")) for m in contract.get("mismatches") or [] if isinstance(m, dict)]
            why = why or "; ".join(bits[:3])
        reason = str(result.get("job_reason") or why
                     or "the recipe does not match the features the brief states")[:400]
        return "failed", ("Not finished: the recipe does not match the brief, and the work loop has not matched it "
                          "yet: " + reason)[:500]
    if previews >= 1:
        return "done", None
    if broken:
        reasons = "; ".join(str((v.get("preview") or {}).get("sketch_error")
                               or (v.get("preview") or {}).get("reason"))[:120] for v in broken[:2])
        return "failed", (f"{len(broken)} preview rusak (not a result): {reasons}")[:400]
    if questions or result.get("calc_state") == rules.NEEDS_INPUT:
        ask = "; ".join(str(q.get("question") or q.get("k")) for q in questions[:3]) or "the brief needs a number"
        return "needs_input", ask[:300]
    if result.get("errors"):
        return "failed", str(result["errors"][-1])[:300]
    why = str(result.get("concept_error") or result.get("variants_answer") or "").strip()
    return "failed", (why or "the job ended with 0 preview(s) and gave no reason")[:300]


def _stage_rows(events: list) -> list:
    """The six stages, each with what the log proves: done, waiting, running, or not_run in this job."""
    seen: dict = {}
    for e in events or []:
        if e.get("stage"):
            seen.setdefault(e["stage"], []).append(str(e.get("status") or ""))
    rows = []
    for name in rules.PART_STAGES:
        got = seen.get(name) or []
        if not got:
            state = "not_run"
        elif "waiting" in got:
            state = "waiting"
        elif any(s in _TERMINAL for s in got):
            # Part 3 (5 Dec 2026): a stage that only ever ended `not_checked` is shown as not checked, not as a
            # finished stage. `done` is for a step that really finished.
            state = "not_checked" if all(s in ("not_checked", "running", "") for s in got) else "done"
        else:
            state = "running"
        rows.append({"stage": name, "state": state})
    return rows


def _stage_now(rows: list, events: list) -> str | None:
    for row in rows:
        if row["state"] in ("waiting", "running"):
            return row["stage"]
    for e in reversed(events or []):
        if e.get("stage"):
            return e["stage"]
    return None


def answer_text(result: dict) -> str:
    """What the engineer reads after the stages: the reading, the sources, the numbered numbers, the variants."""
    read_out = result.get("read") or {}
    lines = [f"Rule A: {read_out.get('request') or 'your part'}."]
    sizes = [f"{n['value']:g} {n.get('unit') or ''} ({n['label']})".strip()
             for n in (result.get("numbers") or []) if str(n.get("label")) == rules.GIVEN]
    if sizes:
        lines.append("Given: " + ", ".join(sizes) + ".")
    assumed = [(n.get("k"), n) for n in (result.get("numbers") or []) if n.get("label") == rules.ASSUMED]
    if assumed:
        lines.append("Assumed (you can change it): "
                     + "; ".join(f"{k} = {n['value']:g}" for k, n in assumed) + ".")
    res = result.get("research") or {}
    if res.get("sources"):
        lines.append(f"Research: {res.get('products', 0)} product source(s), "
                     f"{len([s for s in res['sources'] if s['kind'] == 'standard'])} standard(s), "
                     f"{len([s for s in res['sources'] if s['kind'] == 'process'])} process limit(s).")
    basis = result.get("basis") or {}
    if basis.get("numbers"):
        by = {lab: len([n for n in basis["numbers"] if n.get("label") == lab])
              for lab in (rules.GIVEN, rules.COMPUTED, rules.ASSUMED)}
        lines.append(f"Design basis: {by[rules.GIVEN]} given, {by[rules.COMPUTED]} computed, "
                     f"{by[rules.ASSUMED]} assumed; {len(basis.get('references') or [])} reference(s); "
                     f"{len(basis.get('limits') or [])} process limit(s) - sent to every variant writer.")
    variants = result.get("variants") or []
    if variants:
        built = [v for v in variants if v.get("built")]
        if built:
            lines.append("Variants: " + ", ".join(f"{v['variant']}. {v['name']} ({v.get('rung') or '?'})"
                                                  + ("" if v["ok"] else " (not built)")
                                                  for v in variants) + ".")
        else:
            lines.append("Previews (nothing built yet): " + ", ".join(
                f"{v['variant']}. {v['name']} ({PREVIEW_LABEL})" for v in variants) + ".")
        failed = [v for v in built if not v.get("ok")]
        if failed:
            lines.append("Not built: " + "; ".join(f"{v['name']} - {v['error']}" for v in failed)[:400] + ".")
        broken = [v for v in variants if (v.get("preview") or {}).get("state") == "broken"]
        if broken:
            lines.append(f"Preview rusak ({len(broken)}, not a result): " + "; ".join(
                f"{v['variant']}. {v['name']} - "
                f"{(v.get('preview') or {}).get('sketch_error') or 'no reason was given'}"
                for v in broken)[:400] + ".")
        lines.append(f"Choose one: {(result.get('choice') or {}).get('how_to_continue')}")
    if result.get("not_checked"):
        lines.append("Not checked: " + result["not_checked"][0])
    return "\n".join(lines)[:2000]
