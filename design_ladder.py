"""The design ladder: features -> code -> an honest failure report (v0.43).

Target, written down because it decides every choice here: NOT "never fails" (impossible, and forcing it bends the
numbers until a part that is wrong looks finished — worse than an honest failure). The target is: the highest
success rate, the smartest route, and a failure that says exactly what went wrong and what would fix it.

  rung 1 "features"  a validated feature recipe (feature_recipe.py), built by the browser kernel, editable step by step
  rung 2 "code"      the AI's CAD code (the existing `full`/`simplified` path)
  rung 3 "failed"    NO geometry as a design: {ok: False, fidelity: "failed", report: {...}}. The old envelope box is
                     carried as `preview` and labelled "failed preview — not a design"; it is never a result.

The shape is read BEFORE the rung is chosen (1b): a prismatic/mechanical part starts with features, a free-form or
double-curved part starts with code, because forcing sketch-extrude on a moldboard only produces a worse failure.

Numbers (1c): every number says where it came from — `you`, `computed` (with `method` and `from`), or
`table:<standard>` (assumed until the engineer confirms). A number with no source, or with source "guess", is not a
number: it becomes a question. Nothing here estimates silently.
"""
from __future__ import annotations

import json
import os

import feature_recipe

SHAPE_CLASSES = ("prismatic", "freeform", "revolve", "sheet", "frame")
FIDELITIES = ("features", "code", "failed")

# 1b: words that name the shape, so a message without an explicit shape_class still routes sensibly.
_WORDS = (
    ("freeform", ("moldboard", "aerodynamic", "airfoil", "fairing", "curved surface", "double curve", "freeform",
                  "free-form", "organic", "sculpted", "bodyshell", "body shell", "spoiler", "propeller", "impeller",
                  "turbine blade", "helmet", "saddle", "nose cone", "shell curve")),
    ("sheet", ("sheet metal", "sheet-metal", "bent plate", "flange plate", "bracket from sheet", "press brake",
               "bending", "flat pattern", "hem", "jog", "emboss", "lance", "louvre", "louver", "forming tool",
               "lipat tepi", "tekuk")),
    ("frame", ("frame", "rangka", "truss", "chassis", "tube frame", "weldment", "weld frame")),
    # Bagian 3 (4 Dec 2026): the nozzle test read "prismatic" - "no shape was named" - because none of these words
    # was here, so a bell on a throat went to the plate templates. #75's fix never reached `shape_class_of`; this is
    # the fallback only (the main class comes from the reader, Bagian 1), and it must know the shape by its names.
    ("revolve", ("shaft", "poros", "bushing", "bos", "pulley", "sleeve", "spacer", "collar", "flange disc",
                 "turned part", "cylinder", "silinder", "tube", "tabung", "nozzle", "nosel", "nozel",
                 "bell nozzle", "bell", "cone", "kerucut", "venturi", "throat", "funnel", "corong",
                 "diffuser", "difuser")),
)
_NOT_CHECKED = ("strength (FEA): this path runs no analysis", "manufacturability (DFM): not run here",
                "the fit of this part in its assembly: checked in the assembly step")


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def shape_class_of(part_spec: dict | None = None, message: str = "") -> dict:
    """-> {shape_class, reason, source}. Explicit plan value wins; then the words; then prismatic (safest rung first)."""
    spec = part_spec if isinstance(part_spec, dict) else {}
    given = str(spec.get("shape_class") or "").strip().lower()
    if given in SHAPE_CLASSES:
        return {"shape_class": given, "source": "plan",
                "reason": str(spec.get("shape_reason") or "the plan names this shape")[:200]}
    text = " ".join(str(x or "") for x in (message, spec.get("intent"), spec.get("name"), spec.get("role"))).lower()
    for cls, words in _WORDS:
        hit = next((w for w in words if w in text), None)
        if hit:
            return {"shape_class": cls, "source": "words", "reason": f"the request says '{hit}'"}
    return {"shape_class": "prismatic", "source": "default",
            "reason": "no shape was named, so the ladder starts with the safest rung and reads the numbers"}


def normalise_numbers(part_spec: dict | None) -> dict:
    """Every number carries a source, or it is not used. -> {numbers, questions, dropped, flat}.

    Accepted sources:
      "you"            the engineer gave it
      "computed"       derived here, with `method` (the law or standard) and `from` (the inputs it used)
      "table:<std>"    a printed table, `assumed` true until the engineer confirms it
    Anything else — including "guess" — is dropped and asked back as a question.
    """
    spec = part_spec if isinstance(part_spec, dict) else {}
    numbers, questions, dropped, flat = [], [], [], {}
    for n in spec.get("numbers") or []:
        if not isinstance(n, dict):
            continue
        k = str(n.get("k") or n.get("key") or "").strip()[:40]
        v = _num(n.get("value", n.get("v")))
        if not k or v is None:
            continue
        src = str(n.get("source") or "").strip()
        row = {"k": k, "value": v, "unit": str(n.get("unit") or "")[:10]}
        if src == "computed":
            if not str(n.get("method") or "").strip() or not (n.get("from") or []):
                dropped.append({"k": k, "why": "computed without a method or without the inputs it used"})
                questions.append({"k": k, "question": f"What value should I use for {k.replace('_', ' ')}? (a "
                                                       f"computed number needs the formula and the inputs)"})
                continue
            row.update(source="computed", method=str(n.get("method"))[:200],
                       from_=[str(x)[:40] for x in (n.get("from") or [])][:8])
        elif src.startswith("table:"):
            row.update(source=src[:120], assumed=bool(n.get("assumed", True)))
        elif src == "you":
            row.update(source="you")
        else:
            dropped.append({"k": k, "why": f"source '{src or 'none'}' is not a source"})
            questions.append({"k": k, "question": f"What value should I use for {k.replace('_', ' ')}? "
                                                   f"(give it with its unit)"})
            continue
        numbers.append(row)
        flat[k] = v
    return {"numbers": numbers, "questions": questions, "dropped": dropped, "flat": flat}


def _source_rows(numbers: list) -> dict:
    return {str(n.get("k")): {"value": n.get("value"), "unit": n.get("unit"), "source": n.get("source"),
                              "method": n.get("method"), "assumed": n.get("assumed")} for n in numbers}


def _hybrid_step(spec: dict, cls: dict, message: str, provider, step_writer=None) -> dict | None:
    """Rule 5: only the shape no feature makes becomes one AI code step, in the same tree.

    -> the step dict, or None when the part names no such shape. A shape the sentence names (an internal teardrop
    channel, an organic surface) is written by one code step; the plate, holes, fillets and pockets around it stay
    CAD features.
    """
    import ai_code_steps
    shapes = ai_code_steps.missing_shapes(message, cls.get("shape_class"))
    if not shapes:
        return None
    return ai_code_steps.write_step(shapes[0], message, spec, provider, writer=step_writer)


def _features_result(spec: dict, cls: dict, recipe: dict, numbers: dict, message: str,
                     hybrid: dict | None = None, contract: dict | None = None,
                     verdict: dict | None = None) -> dict:
    """The features rung, with the brief's contract beside the recipe it was compared with.

    Part 1 of 5 Dec 2026: a recipe that builds is not yet the part the engineer asked for. `verdict` comes from
    `brief_contract.compare`, which is deterministic; a `mismatch` (or an unverifiable corner pattern) means the
    recipe is NOT validated, the model is NOT exportable, and the job waits for the engineer with the reason.
    """
    import materials
    title = str(spec.get("name") or recipe.get("title") or "Part")[:80]
    verdict = verdict if isinstance(verdict, dict) else {"status": "not_stated", "mismatches": [], "checked": {}}
    contract_ok = verdict.get("status") in ("ok", "not_stated")
    mismatches = [m for m in verdict.get("mismatches") or [] if isinstance(m, dict)]
    origin = str(recipe.get("origin") or "template")
    tpl = recipe.get("template")
    how = ("the known-good template" if origin == "template" else "an AI-written recipe")
    # Review item B: the grade decides the family when the sentence or the spec names one; a material nobody
    # named stays unnamed with `material_unknown: true`, never a silent S235/steel (rule 3).
    named = materials.from_text(message) or materials.from_text(str(spec.get("material") or ""))
    stated = materials.resolve(str(spec.get("material") or "")) if spec.get("material") else None
    got_mat = (stated if stated and stated.get("known") else None) or named or materials.resolve("")
    mat = got_mat.get("family") or got_mat.get("name") or ""
    cad = {"title": title, "kind": str(spec.get("kind") or "functional"), "process": spec.get("process"),
           "material": mat, "material_unknown": not mat,
           "material_grade": got_mat.get("grade"),
           "material_standard": got_mat.get("standard"), "material_source": got_mat.get("source"),
           "material_known": bool(got_mat.get("known")), "params": [], "code": None,
           "feature_tree": recipe["steps"], "read_by": "IDRIS feature recipe (validated)",
           "numbers": numbers["numbers"], "sources": _source_rows(numbers["numbers"]), "missing": [],
           "shape_class": cls["shape_class"], "feature_template": tpl, "feature_origin": origin,
           "feature_title": str(recipe.get("title") or title)[:80],
           "recipe": {"title": str(recipe.get("title") or title)[:80], "origin": origin, "template": tpl,
                      "steps": len(recipe["steps"]), "attempts": recipe.get("attempts")},
           "recipe_status": ("validated" if contract_ok else str(verdict.get("status") or "mismatch")),
           "brief_contract": {"status": verdict.get("status"), "mismatches": mismatches,
                              "checked": verdict.get("checked") or {},
                              "counts": verdict.get("counts") or {}}}
    if hybrid:
        # Rule 5: the features keep the part, and the one shape without a feature is a named step in the same tree.
        step = {"op": "ai_code_step", "type": "ai_code_step", "shape": hybrid.get("shape"),
                "state": hybrid.get("state"), "why": hybrid.get("why"), "code": hybrid.get("code"),
                "missing": hybrid.get("missing"), "reason": hybrid.get("reason"),
                "editable": hybrid.get("editable")}
        cad["feature_tree"] = list(recipe["steps"]) + [step]
        cad["feature_count"] = len(recipe["steps"])
        cad["ai_code_step"] = step
    out = {"ok": bool(contract_ok), "rung": "features", "fidelity": "features", "cad": cad,
           "read_by": cad["read_by"],
           "numbers": numbers["numbers"], "questions": list(numbers["questions"]), "report": None,
           "validated": False, "not_checked": list(_NOT_CHECKED),
           "shape_class": cls, "recipe": cad["recipe"],
           "recipe_validated": bool(contract_ok), "recipe_status": cad["recipe_status"],
           # the contract the brief itself produced, and the comparison with the recipe: both travel to the API so
           # the Studio can show the sentence behind a mismatch instead of a bare word
           "brief_contract": contract or {}, "contract": verdict,
           "needs_input": mismatches if not contract_ok else [],
           "answer": (f"{len(recipe['steps'])} feature steps for {title}, from the sizes you gave ({how}). Every "
                      f"step is editable; the feature tree shows where each number came from.")}
    if not contract_ok:
        why = "; ".join(str(m.get("why")) for m in mismatches)[:500] or "the recipe does not match the brief"
        # The recipe is kept so the engineer can see what was drawn, but it is never called valid or exportable.
        out["answer"] = (f"The recipe for {title} does not match the brief, so it is not validated and the model "
                         f"is not exportable: {why}")
        out["questions"].append({"k": "recipe_mismatch",
                                 "question": ("The recipe does not match the brief: " + why
                                              + " Which should I change - the brief or the recipe?")})
    if hybrid:
        out["hybrid"] = hybrid
        out["ai_code_step"] = hybrid
        state = hybrid.get("state")
        out["answer"] = (f"{len(recipe['steps'])} feature steps for {title} ({how}), plus one AI code step for "
                         f"the {hybrid.get('shape')} - the one shape IDRIS Studio's features cannot make "
                         f"({state}). " + ("The step is in the same tree, so it can be seen and edited with the "
                                         "rest." if state == "running" else
                                         "It is not drawn yet: " + "; ".join(hybrid.get("missing") or
                                                                            [hybrid.get("reason") or ""])[:200]))
    return out


def _sourced_values(flat: dict, spec: dict) -> dict:
    """Every number the engineer's own spec already carries: the sizes, the hole pattern, the fillet, the sheet
    features. A template may use those; it may not invent one of its own (rule 3)."""
    out = dict(flat or {})
    for i, h in enumerate((spec or {}).get("holes") or [], 1):
        if isinstance(h, dict):
            for k in ("d_mm", "x_mm", "y_mm", "D", "x", "y"):
                v = h.get(k)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out[f"hole{i}_{k}"] = v
    if isinstance((spec or {}).get("fillet_mm"), (int, float)):
        out["fillet_mm"] = (spec or {})["fillet_mm"]
    for j, ft in enumerate((spec or {}).get("sheet_features") or [], 1):
        for k, v in (((ft or {}) if isinstance(ft, dict) else {}).get("p") or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[f"sheet{j}_{k}"] = v
    return out


def _recipe_ok(rec: dict, flat: dict, spec: dict | None = None) -> tuple:
    """-> (ok, errors). A recipe is refused when a step breaks the build, or when it uses a number that is neither
    one of the basis numbers nor one the spec already carries: rule 3's promise is that no size enters the design
    unlabelled."""
    ok, errs = feature_recipe.validate(rec, flat)
    if not ok:
        return False, errs
    bad = feature_recipe.unsourced_numbers(rec, _sourced_values(flat, spec or {}))
    if bad:
        return False, ["a number is used outside the design basis: " + b for b in bad]
    return True, []


def _recipe_ai_allowed() -> bool:
    """The AI recipe rung runs only when a provider is configured, and can be turned off with IDRIS_RECIPE_AI=0."""
    if os.environ.get("IDRIS_RECIPE_AI", "1").strip() == "0":
        return False
    try:
        import llm
        return bool(llm.provider_order())
    except Exception:
        return False


def _report(spec: dict, cls: dict, message: str, tried: list, numbers: dict, suggestion: str) -> dict:
    return {"part_id": str(spec.get("id") or "")[:60] or None,
            "part_name": str(spec.get("name") or spec.get("id") or "part")[:80],
            "shape_class": cls["shape_class"],
            "requested": {"dims": {str(n.get("k")): n.get("value") for n in numbers["numbers"]},
                          "intent": str(message or "")[:240]},
            "rungs_tried": tried,
            "missing_numbers": numbers["questions"][:6],
            "suggestion": suggestion[:400],
            "not_checked": list(_NOT_CHECKED)}


def design(message: str, context: dict | None = None, provider=None, reply_language=None, deadline=None,
           recipe_fn=None, code_fn=None, step_writer=None) -> dict:
    """The ladder. -> {ok, rung, fidelity, cad|preview, answer, report, numbers, shape_class, ...}.

    `recipe_fn(spec, numbers, cls) -> recipe|None` and `code_fn(message, ctx, provider, reply_language, deadline=)`
    are injectable so the tests never call an AI or a kernel.
    """
    ctx = dict(context or {})
    spec = ctx.get("part_spec") if isinstance(ctx.get("part_spec"), dict) else {}
    cls = shape_class_of(spec, message)
    numbers = normalise_numbers(spec)
    # Part 1 (5 Dec 2026): the brief's own features, compared with every recipe before it is called valid. This is
    # deterministic - no AI decides whether the holes, the pocket or the fillet the brief names are really there.
    import brief_contract
    # Only the engineer's own brief: a variant message carries the concept's name, and the repair round carries the
    # visual check's findings ("a fillet is missing"). Those are instructions to the writer, not features of the
    # brief, and reading them as features would make a correct recipe look like a mismatch.
    brief_text = str(message or "").split("\n\n")[0] or str(message or "")
    # Part 2 of 5 Dec 2026: the contract comes from the reader's own features, checked against the brief; the regex
    # reading of the first paragraph is the fallback when no reading travelled here, and its cross-check either way.
    read_out = ctx.get("read") if isinstance(ctx.get("read"), dict) else None
    contract = (brief_contract.from_read({**read_out, "brief": brief_text})
                if read_out and read_out.get("features") else
                brief_contract.from_brief(brief_text, {"parameters": numbers["numbers"]}))
    material_family = None
    try:
        import materials
        got_mat = materials.from_text(brief_text)
        if not (got_mat or {}).get("family") and spec.get("material"):
            got_mat = materials.from_text(str(spec.get("material")))
        material_family = (got_mat or {}).get("family")
    except Exception:
        material_family = None
    tried = []

    # 1b: freeform starts at rung 2 on purpose; forcing a sketch-extrude on a double curve only fails later and worse.
    if cls["shape_class"] != "freeform":
        rec = None
        if recipe_fn:
            rec = recipe_fn(spec, numbers, cls)
        else:
            rec = feature_recipe.template_for(cls["shape_class"], numbers["flat"], spec.get("holes"),
                                              spec.get("fillet_mm"), hint=spec.get("template"),
                                              sheet=spec.get("sheet_features"))
        if rec:
            ok, errs = _recipe_ok(rec, numbers["flat"], spec)
            if ok:
                return _features_result(spec, cls, rec, numbers, message,
                                        _hybrid_step(spec, cls, message, provider, step_writer),
                                        contract=contract,
                                        verdict=brief_contract.compare(contract, rec.get("steps"),
                                                                       material=material_family))
            tried.append({"rung": "features", "error": "; ".join(errs)[:500]})
        else:
            tried.append({"rung": "features", "error": "no known-good template fits this shape"})
        # 1c (A2): no template, or the one that fits was refused -> the AI writes a recipe in the same vocabulary,
        # checked here before any kernel call. Code stays the next rung, not the default.
        if not recipe_fn and _recipe_ai_allowed():
            got = feature_recipe.ai_recipe(message, numbers["flat"], spec, cls["shape_class"], provider=provider,
                                           deadline=deadline)
            if got.get("steps"):
                ok, errs = _recipe_ok(got, numbers["flat"], spec)
                if ok:
                    return _features_result(spec, cls, got, numbers, message,
                                            _hybrid_step(spec, cls, message, provider, step_writer),
                                            contract=contract,
                                            verdict=brief_contract.compare(contract, got.get("steps"),
                                                                           material=material_family))
                tried.append({"rung": "features", "error": ("the AI recipe was refused: "
                                                             + "; ".join(errs))[:500]})
            else:
                tried.append({"rung": "features", "error": ("the AI recipe was refused: "
                                                             + str(got.get("error") or "no steps"))[:300]})
    else:
        tried.append({"rung": "features", "error": "free-form shape: the ladder starts with code on purpose"})

    # rung 2: code
    code = None
    if code_fn:
        try:
            code = code_fn(message, ctx, provider, reply_language, deadline=deadline)
        except TypeError:                                   # an injected fn without the deadline keyword
            code = code_fn(message, ctx, provider, reply_language)
        except Exception as e:                              # a fault is not a reason to return nothing
            code = {"ok": False, "cad": None, "answer": f"{type(e).__name__}: {e}"}
    else:
        import cad_fallback
        code = cad_fallback.design(message, ctx, provider, reply_language, deadline=deadline)
    cad = (code or {}).get("cad") if isinstance(code, dict) else None
    if isinstance(cad, dict) and cad.get("code"):
        # Rule 5: the part was built by AI code, so that step is recorded as the feature IDRIS does not have yet,
        # named by the shape it stands for, in the same tree as the features.
        import ai_code_steps
        step = ai_code_steps.record(message, cad)
        cad["ai_code_step"] = step
        return {**code, "rung": "code", "fidelity": "code", "cad": cad, "report": None,
                "numbers": numbers["numbers"], "questions": numbers["questions"], "shape_class": cls,
                "features_error": (tried[0]["error"] if tried else None), "ai_code_step": step}
    tried.append({"rung": "code", "error": str((code or {}).get("detail") or (code or {}).get("answer")
                                               or "the code did not build")[:500]})

    # rung 3: an honest report. The envelope (when the old ladder made one) is only a labelled preview.
    preview = None
    if isinstance(cad, dict):
        preview = {"cad": cad, "label": "failed preview — not a design"}
    else:
        try:
            import cad_fallback
            pv = cad_fallback.placeholder_cad(message)
            if pv:
                preview = {"cad": pv, "label": "failed preview — not a design"}
        except Exception:
            preview = None
    missing = numbers["questions"]
    suggestion = ("Give the missing size(s): " + ", ".join(m["k"] for m in missing[:4]) + "."
                  if missing else
                  "Describe the main shape with its key sizes, or ask for a free-form surface if the part is "
                  "double-curved (the feature rung cannot draw that).")
    report = _report(spec, cls, message, tried, numbers, suggestion)
    answer = (f"I could not build this part, and I am not showing a box as if it were the design. "
              f"Tried: {'; '.join(t['rung'] + ' — ' + t['error'] for t in tried)[:600]}. "
              f"What would help: {suggestion}")
    return {"ok": False, "rung": "failed", "fidelity": "failed", "cad": None, "preview": preview,
            "answer": answer, "report": report, "numbers": numbers["numbers"], "questions": missing,
            "shape_class": cls, "validated": False, "not_checked": list(_NOT_CHECKED), "read_by": None}


def report_json(report: dict | None) -> str:
    """A stable string for logs and feedback, never a Python repr."""
    return json.dumps(report or {}, ensure_ascii=False, sort_keys=True)[:4000]
