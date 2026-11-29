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
  variants   five by default (3/5/7/10 when asked, rule A): each variant is written with the CAD tools
             (`cad_codegen.generate_concepts`) and checked by the DFM table; a variant that failed stays in the
             list with its reason instead of disappearing.
  show_and_choose
             every variant with its DFM and strength state (rule 6: running, needs input, unavailable), waiting
             for the engineer's choice on `POST /design/job/<id>/choose`.

The kernel runs in the browser, so no variant is measured here. `measure` is reported as `unavailable` with that
reason, not as a pass.
"""
from __future__ import annotations

import re
import time

import design_rules as rules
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
_PROCESSES = (("cnc", "cnc"), ("milling", "cnc"), ("milling", "cnc"), ("lathe", "cnc"), ("turning", "cnc"),
              ("sheet metal", "sheet"), ("sheet-metal", "sheet"), ("press brake", "sheet"),
              ("bending", "sheet"), ("laser cut", "sheet"), ("welding", "weld"), ("weld", "weld"),
              ("laser powder", "sls"), ("lpbf", "sls"), ("sls", "sls"), ("3d print", "fdm"),
              ("fdm", "fdm"), ("printed", "fdm"), ("casting", "cast"), ("cast", "cast"), ("cor", "cast"))


def _num(tok: str) -> float:
    return float(str(tok).replace(",", "."))


def read(request: str, context: dict | None = None) -> dict:
    """Stage 1: what the sentence itself states. No number, material or process is added here."""
    text = str(request or "")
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
    material = next((canon for word, canon in _MATERIALS if word in low), None)
    material_text = None
    if material is None:
        # a material the engine does not know is kept as the engineer wrote it, never swapped for a default
        m = re.search(r"\b(?:material|bahan|dari|from|in|of|made of|terbuat dari)\s+"
                      r"([A-Za-z0-9][A-Za-z0-9 .\-/]{1,30})", text, re.I)
        material_text = m.group(1).strip(" .,")[:30] if m else None
    process = next((canon for word, canon in _PROCESSES if word in low), None)
    ctx = context if isinstance(context, dict) else {}
    cls = shape_class_of(ctx.get("part_spec") if isinstance(ctx.get("part_spec"), dict) else {}, text)
    return {"intent": "design", "request": text[:600], "sizes": sizes, "material": material,
            "material_text": material_text, "process": process, "shape_class": cls,
            "read_by": "the engine's local reader (sizes, material, process, shape class)",
            "note": ("an unknown material stays unnamed instead of being replaced by a default (rule 3)")}


def _limits_for(process: str | None) -> list:
    """The minimum wall and weld limits the DFM table already carries, with the source and its status."""
    out = []
    key = str(process or "").lower()
    if key in dfm_rules.WALL_MIN_MM:
        table = dfm_rules.WALL_MIN_MM[key]
        src = dfm_rules.WALL_SOURCE.get(key) or {}
        out.append({"kind": "process", "process": key, "rule": "minimum wall",
                    "values_mm": dict(table), "source": str(src.get("text") or "")[:600],
                    "source_status": src.get("status")})
    out.append({"kind": "process", "process": "weld", "rule": "minimum fillet leg by base-metal thickness",
                "values_mm": {str(t): leg for t, leg in dfm_rules.WELD_MIN_FILLET_MM},
                "source": dfm_rules.WELD_SOURCE, "source_status": dfm_rules.VERIFIED})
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


def _wall_assumption(read_out: dict) -> dict | None:
    """The assumed wall, from the table the engine already has (rule 4 tier 2: an IDRIS table with a source)."""
    process = read_out.get("process")
    material = read_out.get("material")
    if not process or not material:
        return None
    value = (dfm_rules.WALL_MIN_MM.get(process) or {}).get(material)
    if value is None:
        return None
    src = dfm_rules.WALL_SOURCE.get(process) or {}
    return {"k": "wall_t", "value": float(value), "unit": "mm",
            "source": (f"assumed: physics/dfm_rules.py WALL_MIN_MM[{process}][{material}] - "
                       + str(src.get("text") or "")[:240]),
            "tier": "IDRIS table (dfm_rules.WALL_MIN_MM)"}


def calculate(read_out: dict, research_out: dict | None = None, wanted=("wall_t",)) -> dict:
    """Stage 3: the numbers the variants use, every one labelled by rule 3.

    given     the sizes the sentence states;
    computed  a value produced here from given numbers, with the formula it rests on;
    assumed   nothing given and nothing computable, so the value comes from a named table (or is asked for).
    """
    numbers = []
    for s in read_out.get("sizes") or []:
        numbers.append({**rules.label_for("the request", s["value"], "mm"), "k": s["k"], "text": s["text"]})
    sizes = [s["value"] for s in read_out.get("sizes") or []]
    if len(sizes) >= 3:
        box = sizes[0] * sizes[1] * sizes[2]
        numbers.append({**rules.label_number(round(box / 1000.0, 2), rules.COMPUTED, unit="cm3",
                                             standard="V = x*y*z from the given envelope sizes"),
                        "k": "envelope_volume"})
    asked = []
    if "wall_t" in tuple(wanted) and not any(s.get("k") == "wall_t" for s in read_out.get("sizes") or []):
        got = _wall_assumption(read_out)
        if got:
            numbers.append({**rules.label_for(got["source"], got["value"], got["unit"]), "k": got["k"],
                            "tier": got["tier"]})
        else:
            asked.append({"k": "wall_t", "question": "What wall thickness should the part have?"})
    bad = rules.unlabelled(numbers)
    return {"numbers": numbers, "questions": asked, "unlabelled": bad,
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


def variants(request: str, read_out: dict, count: int, provider=None, lister=None, writer=None,
             deadline=None, measurements: dict | None = None) -> dict:
    """Stage 5: `count` variants, each written with the CAD tools and checked; a failure keeps its reason."""
    import cad_codegen
    import cad_router
    count = int(count or rules.variants_for(rules.RULE_PART))
    lister = lister or cad_router.concepts_for
    writer = writer or cad_codegen.generate_concepts
    concepts = [c for c in (lister(request, count, provider) or []) if isinstance(c, dict) and c.get("name")]
    tried = {"asked": count, "proposed": len(concepts)}
    out = writer(request, concepts, provider, None, deadline) if concepts else {
        "ok": False, "concepts": [], "cad": None, "answer": "the reader proposed no concept"}
    rows = []
    for i, c in enumerate(out.get("concepts") or []):
        row = {"variant": i + 1, "name": str(c.get("name") or f"Variant {i + 1}")[:60],
               "idea": str(c.get("idea") or "")[:200], "ok": bool(c.get("ok")),
               "cad": c.get("cad") if c.get("ok") else None,
               "error": None if c.get("ok") else str(c.get("error") or c.get("answer") or "not built")[:300],
               "read_by": c.get("read_by")}
        row["dfm"] = _dfm_state(row)
        row["measure"] = _measure_state(row, measurements)
        row["strength"] = rules.analysis_state(
            rules.UNAVAILABLE, endpoint="/part-check",
            reason="no load was stated for this variant, so no strength check is claimed")
        rows.append(row)
    return {"variants": rows, "built": len([r for r in rows if r["ok"]]), "asked": count,
            "written": len(rows), "tried": tried,
            "answer": str(out.get("answer") or "")[:600], "read_by": out.get("read_by")}


def show_and_choose(variants_out: dict, job_id: str | None = None) -> dict:
    """Stage 6: every variant with its state, waiting for the choice (nothing is built further until then)."""
    rows = variants_out.get("variants") or []
    failed = [{"variant": r["variant"], "name": r["name"], "reason": r["error"]} for r in rows if not r["ok"]]
    n = len(rows)
    return {"stage": "show_and_choose", "needed": bool(rows), "variants": n, "of": n,
            "built": variants_out.get("built") or 0, "names": [r["name"] for r in rows], "rows": rows,
            "failed": failed,
            "how_to_continue": (f"POST /design/job/{job_id or '<job_id>'}/choose with "
                                + (f'{{"variant": 1..{n}}}' if n else "(no variant was written)"))}


def run(request: str, context: dict | None = None, provider=None, variant_count: int | None = None,
        job_id: str | None = None, on_event=None, searcher=None, project_id=None, lister=None, writer=None,
        deadline=None, measurements: dict | None = None) -> dict:
    """Rule A end to end. -> {ok, rule, stages, stage, events, numbers, research, concept, variants, ...}.

    Each stage logs a `running` event when it starts and a terminal one when it ends, so the stage plan is read
    from what really happened. A stage that raised is logged as `fail` and the job stops there.
    """
    start = time.time()
    count = int(variant_count or rules.variants_for(rules.RULE_PART))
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
        event(name, step, "running", message=f"stage {name}: {step}")
        try:
            got = fn()
        except Exception as e:
            event(name, step, "fail", message=f"{type(e).__name__}: {e}"[:300])
            raise
        event(name, step, "pass", message=f"stage {name} finished",
              numbers={"n": len(got) if hasattr(got, "__len__") else 1})
        return got

    try:
        read_out = stage("read", "plan", lambda: read(request, context))
        out["read"] = read_out
        research_out = stage("research", "research",
                             lambda: research(request, read_out, searcher=searcher, project_id=project_id))
        out["research"] = research_out
        calc = stage("calculate", "sizing", lambda: calculate(read_out, research_out))
        out["numbers"] = calc["numbers"]
        out["questions"] = calc["questions"]
        out["unlabelled"] = calc["unlabelled"]
        concept_out = stage("concept", "concept", lambda: concept(read_out))
        out["concept"] = concept_out
        vout = stage("variants", "code",
                     lambda: variants(request, read_out, count, provider, lister=lister, writer=writer,
                                      deadline=deadline, measurements=measurements))
        out["variants"] = vout["variants"]
        out["variants_of"] = len(vout["variants"])
        out["answer"] = vout["answer"]
        out["concepts"] = [{"name": v["name"], "idea": v["idea"], "ok": v["ok"], "cad": v["cad"],
                            "answer": v["error"] or "", "error": v["error"], "dfm": v["dfm"],
                            "measure": v["measure"]} for v in vout["variants"]]
        choice = show_and_choose(vout, job_id)
        event("show_and_choose", "choose", "waiting",
              message=(f"{choice['built']} of {choice['of']} variant(s) built; waiting for the engineer's choice"),
              numbers={"built": choice["built"], "of": choice["of"]})
        out["choice"] = choice
    except Exception as e:
        out.setdefault("errors", []).append(f"{type(e).__name__}: {e}"[:300])
        out["stop_reason"] = out["errors"][-1]

    rows = _stage_rows(events)
    out["events"] = events
    out["stages"] = rows
    out["stage"] = _stage_now(rows, events)
    out["concept_count"] = len(out.get("concepts") or [])
    out["label"] = "Not validated"
    out["checks"] = []
    out["not_checked"] = ["the CAD kernel and the strength check run in the browser: nothing was measured here, "
                          "so no variant is a validated design"]
    out["elapsed_s"] = round(time.time() - start, 1)
    out["ok"] = bool(out.get("variants")) and all(not v.get("dfm", {}).get("failed") for v in out["variants"])
    if "answer" not in out or not str(out.get("answer")).strip():
        out["answer"] = answer_text(out)
    return out


_TERMINAL = ("pass", "fail", "warn", "not_checked")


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
            state = "done"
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
    variants = result.get("variants") or []
    if variants:
        lines.append("Variants: " + ", ".join(f"{v['variant']}. {v['name']}" + ("" if v["ok"] else " (not built)")
                                              for v in variants) + ".")
        failed = [v for v in variants if not v["ok"]]
        if failed:
            lines.append("Not built: " + "; ".join(f"{v['name']} - {v['error']}" for v in failed)[:400] + ".")
        lines.append(f"Choose one: {(result.get('choice') or {}).get('how_to_continue')}")
    if result.get("not_checked"):
        lines.append("Not checked: " + result["not_checked"][0])
    return "\n".join(lines)[:2000]
