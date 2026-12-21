"""Item F/H: the five fixed briefs (design_acceptance.PROMPTS) pass the design flow end to end.

Arya's review of 29 Nov 2026 says the CI gate is the most important item, so this file is the gate's content. It
never calls a provider or the network: the search, the concept list and the concept writer are injected, and what is
checked is what the flow does around them - the reader says `design`, the six stages run in order from real events,
a part gets five variants, every number is labelled, no material is replaced by S235 on its own, and no design brief
is refused or asked for a closed mesh.

The live equivalent (real model, real research, time and tokens per stage) is `tools/run_live.py`; it is not run in
CI because it spends the account's AI budget.
"""
import json

import pytest

import cad_codegen
import cad_router
import design_acceptance as acc
import design_flow as flow
import design_job as dj
import design_rules as R
import read_contract


def _rows(query, count):
    return ([{"title": "L bracket in a machine frame", "url": "https://example.org/l-bracket",
              "snippet": "A laser cut L bracket, sheet metal, bent on a press brake, 6 mm thick, bolted joint.",
              "thumbnail": ""},
             {"title": "Gusseted bracket", "url": "https://example.org/gusset",
              "snippet": "MIG welded steel bracket with a gusset, 3 mm wall.", "thumbnail": ""}][:count], None)


def _patch(monkeypatch):
    def concepts_for(msg, count, provider=None):
        return [{"name": f"Shape {i}", "idea": "a distinct construction"} for i in range(count)]

    def generate_concepts(message, concepts, provider=None, reply_language=None, deadline=None):
        return {"ok": True, "read_by": "fake", "answer": "", "requested": len(concepts),
                "written": len(concepts),
                "concepts": [{"name": c["name"], "idea": c["idea"], "ok": True,
                              "cad": {"title": c["name"], "code": "return { body };", "process": "cnc",
                                      "material": "aluminium",
                                      "params": [{"k": "t", "value": 3.0, "wall": True, "label": "wall"}]},
                              "answer": "", "error": None} for c in concepts]}

    monkeypatch.setattr(cad_router, "concepts_for", concepts_for)
    monkeypatch.setattr(cad_codegen, "generate_concepts", generate_concepts)


def _run(prompt, **kw):
    return flow.run(prompt, searcher=_rows, **kw)


# ------------------------------------------------------------------ the five briefs, one by one
def test_uji_01_to_05_are_read_as_design_and_run_the_six_stages_in_order(monkeypatch):
    _patch(monkeypatch)
    for name, prompt in acc.PROMPTS:
        res = _run(prompt)
        s = acc.summary(res)
        assert s["intent"] == "design", (name, s["intent"])
        assert s["stage_order"] == s["planned_stages"], (name, s["stage_order"])
        assert [s["stages"][x] for x in s["planned_stages"][:-1]] == ["done"] * 5, (name, s["stages"])
        assert s["stages"]["show_and_choose"] == "waiting", (name, s["stages"])


def test_every_brief_gets_five_variants(monkeypatch):
    _patch(monkeypatch)
    for name, prompt in acc.PROMPTS:
        res = _run(prompt)
        assert res["variant_count"] == R.variants_for(R.RULE_PART) == 5, name
        assert len(res["variants"]) == 5, name


def test_every_number_carries_its_label(monkeypatch):
    _patch(monkeypatch)
    for name, prompt in acc.PROMPTS:
        res = _run(prompt)
        assert res["numbers"], (name, "a brief with sizes must produce numbers")
        assert acc.unlabelled_numbers(res) == [], (name, acc.unlabelled_numbers(res))
        for n in acc.all_numbers(res):
            assert n.get("label") in (R.GIVEN, R.COMPUTED, R.ASSUMED), (name, n)
            assert n.get("source") or n.get("standard"), (name, "a labelled number also says where it came from", n)


def test_no_brief_is_refused_and_none_asks_for_a_closed_mesh(monkeypatch):
    _patch(monkeypatch)
    for name, prompt in acc.PROMPTS:
        res = _run(prompt)
        assert acc.refusals(res) == [], (name, acc.refusals(res))
        assert res["variants"], (name, "the brief produced no variant")


def test_no_material_is_replaced_by_s235_on_its_own(monkeypatch):
    _patch(monkeypatch)
    for name, prompt in acc.PROMPTS:
        res = _run(prompt)
        assert not acc.silent_material(res, prompt), (name, "S235 appeared although the engineer did not write it")
        read = res["read"]
        assert read.get("material") is not None or read.get("material_text") is not None or "PA12" in prompt, \
            (name, "an unknown material is kept as written, never swapped for a default")


def test_a_sourced_grade_is_kept_but_an_s235_in_an_aluminium_brief_is_still_a_swap():
    """The material rule, both ways: a grade the table gives to the family the sentence names is named, not swapped;
    the same grade in a brief that names aluminium is still a silent substitution."""
    steel = {"variants": [{"cad": {"material": "steel", "material_grade": "Structural steel S235 (EN 10025-2)",
                                     "material_standard": "EN 10025-2",
                                     "material_source": "the engine's steel row is S235JR"}}]}
    assert not acc.silent_material(steel, "welded steel tube frame 1200 x 600 x 850 mm")
    assert acc.silent_material(steel, "bracket 80 x 50 x 6 mm, aluminium, CNC")
    unsourced = {"variants": [{"cad": {"material": "steel", "material_grade": "S235"}}]}
    assert acc.silent_material(unsourced, "welded steel tube frame")
    assert acc.silent_material({"answer": "we will use S235 here"}, "bracket, aluminium")


def test_a_brief_with_feasibility_words_still_runs_every_stage(monkeypatch):
    """Uji 04 carries FEA, stress and torque: the old keyword veto would have sent it to the bench."""
    _patch(monkeypatch)
    prompt = dict(acc.PROMPTS)["uji-04"]
    res = _run(prompt)
    assert res["read"]["intent"] == "design"
    assert acc.stage_order(res) == list(R.PART_STAGES)
    assert not acc.refusals(res)


# ------------------------------------------------------------------ the two holes of the review, on the five briefs
def test_every_brief_leaves_one_labelled_basis_and_gives_it_to_the_concept_writer(monkeypatch):
    """Hole 1: the numbers are labelled once, and that same text is what the concept writer is asked with."""
    seen = []

    def concepts_for(msg, count, provider=None, basis_text=None):
        seen.append(basis_text)
        return [{"name": f"Shape {i}", "idea": "a distinct construction"} for i in range(count)]

    monkeypatch.setattr(cad_router, "concepts_for", concepts_for)
    for name, prompt in acc.PROMPTS:
        seen.clear()
        res = _run(prompt)
        basis = res["basis"]
        assert basis and basis.get("prompt"), name
        assert basis["numbers"], (name, "a brief with sizes leaves numbers in the basis")
        for n in basis["numbers"]:
            assert n.get("label") in (R.GIVEN, R.COMPUTED, R.ASSUMED), (name, n)
            assert n.get("source") or n.get("standard"), (name, "a labelled number says where it came from", n)
        assert isinstance(basis.get("references"), list) and isinstance(basis.get("limits"), list), name
        # the writer is asked with the basis, and a variant's spec carries it on to the recipe and code writers
        assert seen and seen[-1] == basis["prompt"], (name, "the concept writer got a different text")
        spec = flow.variant_spec(basis, res["read"], {"name": "Shape 0", "idea": "idea"}, 0)
        assert spec["basis_text"] == basis["prompt"], name


# ------------------------------------------------------------------ stage 5 is previews, the ladder runs on build
# Arya's review of 1 Dec 2026 (problem 1): the Variants stage draws previews and nothing else,
# so the two tests below follow the new contract instead of being loosened. Every old check - five variants off the
# `features` rung with an editable tree, `hybrid` for a named internal channel, `code` when the recipe cannot make
# the shape, nothing without geometry drawn as a design - still runs, after `POST /design/job/<id>/build` for that
# variant, which is the only moment a design may exist.

def _plate(spec, numbers, cls, concept):
    """The fixture recipe of the review: a 140 mm flange 20 mm thick, both sizes straight from the basis."""
    flat = numbers["flat"]
    d = float(flat.get("diameter_mm") or flat.get("size_1") or 0)
    t = float(flat.get("thickness_mm") or flat.get("size_2") or 0)
    if not d or not t:
        return None
    return {"title": "flange", "template": "plate", "origin": "fixture", "steps": [
        {"id": "base", "type": "sketch", "p": {"prof": "rect", "W": d, "Hh": d, "plane": "XY"}},
        {"id": "body", "type": "push", "p": {"sketch": "base", "dist": t, "op": "add"}}]}


def _lister(names):
    return lambda message, count, provider=None, basis_text=None: [
        {"name": n[0], "idea": n[1]} for n in names][:count]


def _preview_row(concept, basis, read_out, index):
    """A preview row exactly as `flow.preview_for` writes it: a drawing and a score, never a built part."""
    return {"variant": index + 1, "name": str(concept["name"]), "idea": str(concept.get("idea") or ""),
            "concept": concept, "spec": flow.variant_spec(basis, read_out, concept, index),
            "label": flow.PREVIEW_LABEL, "built": False, "ok": False, "rung": None, "cad": None,
            "build": None,
            "preview": {"state": "ok", "kind": "sketch", "label": flow.PREVIEW_LABEL,
                        "svg": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 140 140'></svg>",
                        "source": "fixture"},
            "score": {"label": flow.ESTIMATE_LABEL, "values": []},
            "checks": {"state": "not_built",
                       "reason": "nothing is measured or checked before it is built"}}


def _job_with(previews, basis, read_out, job_id="acc-build"):
    """A job whose Variants stage is done: the same store `POST /design/job/<id>/build` reads."""
    import time
    dj._STORE[job_id] = {"events": [], "created": time.time(),
                         "result": {"variants": previews, "basis": basis, "read": read_out, "built": 0}}
    return job_id


def test_uji_02_runs_the_ladder_the_review_asks_for_a_fixture_recipe(monkeypatch):
    """The review's own acceptance line for hole 2, on Uji 02 with a fixture recipe instead of a provider.

    First the Variants stage: five previews labelled `Preview — not built`, with no rung, no geometry, no mass, no
    DFM and no measured size, and the design ladder is not called once. Then one build per variant through the
    job's own build route: five variants off the feature rung with an editable tree, a variant that names an
    internal channel is `hybrid` with exactly one AI code step at the end of the tree, and the code rung is used
    only when the fixture recipe fails.
    """
    import design_ladder

    prompt = dict(acc.PROMPTS)["uji-02"]
    read_out = flow.read(prompt, None)
    research_out = flow.research(prompt, read_out, searcher=_rows)
    basis = flow.design_basis(read_out, research_out, flow.calculate(read_out, research_out),
                              flow.concept(read_out))
    # Uji 02's own sizes: 140 mm flange, 20 mm thick, 4 bolt holes on a 110 mm circle
    assert {140, 20, 110} <= {round(n["value"]) for n in basis["numbers"] if n.get("label") == R.GIVEN}

    real, ladder_calls = design_ladder.design, []

    def spy(*a, **k):
        ladder_calls.append(str(a[0])[:60] if a else "")
        return real(*a, **k)

    monkeypatch.setattr(design_ladder, "design", spy)

    five = flow.variants(prompt, read_out, 5, basis=basis, lister=_lister(
        [("Plate", "a flat plate"), ("Gusseted", "a gusset"), ("Ribbed", "two ribs"),
         ("Folded", "a folded edge"), ("Bossed", "a boss")]),
        preview_fn=lambda c, b, i: _preview_row(c, b, read_out, i))
    assert five["built"] == 0 and five["previews"] == 5, five
    assert ladder_calls == [], "the Variants stage built a design; it may only draw previews"
    assert len(five["variants"]) == 5
    for v in five["variants"]:
        assert v["label"] == flow.PREVIEW_LABEL and v["built"] is False, v
        assert v["rung"] is None and v["cad"] is None, v
        assert v["checks"]["state"] == "not_built", v
        assert v["score"]["label"] == flow.ESTIMATE_LABEL, v
        for key in ("dfm", "measure", "strength", "mass"):
            assert key not in v, (key, "a preview carries no measured or checked number")

    job_id = _job_with(five["variants"], basis, read_out)

    def build_row(row, b, read, request, index):
        # the browser kernel supplies its measurement with the build (Part 5: a solid without one is not built)
        return flow.build_variant(row, b, read, request, recipe_fn=_plate, measurements={"bbox": [140, 140, 20]})

    built = []
    for n in range(1, 6):
        status, body = dj.build(job_id, {"variant": n}, build_fn=build_row, wait=True)
        assert status == 200 and body["status"] == "built", body
        built.append(body["row"])
    assert [v["rung"] for v in built] == ["features"] * 5, [v.get("error") for v in built]
    for v in built:
        tree = (v["cad"] or {}).get("feature_tree") or []
        assert tree and all(s.get("type") for s in tree), "a features variant has an editable tree"
        assert not (v["cad"] or {}).get("code"), "a features variant is not a whole part written as code"
        assert v["preview"]["label"] == flow.PREVIEW_LABEL, "the picture stays next to the built part"
        given = {round(float(n["value"])) for n in v["spec"]["numbers"] if n.get("source") == "you"}
        assert {140, 20, 110} <= given, given
    assert ladder_calls, "the build must have run the ladder"
    dj._STORE.clear()

    a = flow.build_variant(_preview_row({"name": "Plate", "idea": "a flat plate with four holes"},
                                        basis, read_out, 0), basis, read_out, prompt, recipe_fn=_plate)
    b = flow.build_variant(_preview_row({"name": "Channelled", "idea": "an internal teardrop cooling channel"},
                                        basis, read_out, 1), basis, read_out, prompt, recipe_fn=_plate,
                           step_writer=lambda shape, message, spec: "body = body.cut(c);\nreturn { body };")
    assert [a["rung"], b["rung"]] == ["features", "hybrid"], [a.get("error"), b.get("error")]
    step = b["ai_code_step"]
    assert step and step.get("shape") == "internal teardrop channel", step
    ops = [s.get("op") or s.get("type") for s in b["cad"]["feature_tree"]]
    assert ops.count("ai_code_step") == 1 and ops[-1] == "ai_code_step", ops

    c = flow.build_variant(_preview_row({"name": "Other", "idea": "other"}, basis, read_out, 0), basis,
                           read_out, prompt,
                           recipe_fn=lambda spec, numbers, cls, concept: None,
                           code_fn=lambda message, context=None, provider=None, reply_language=None,
                           deadline=None: {"ok": True,
                                           "cad": {"title": "by code", "code": "return { body };",
                                                   "process": "cnc"}})
    assert c["rung"] == "code", c.get("error")


def test_every_variant_is_a_preview_until_it_is_built_and_none_is_a_design_without_geometry(monkeypatch):
    """Hole 2, the new contract: five previews per brief, and a rung only once that variant is built.

    For all five briefs the Variants stage draws previews: no rung, no geometry, no mass, no DFM, and every card is
    labelled `Preview — not built`. Uji 02's previews are then built through the job's build route, and each built
    variant reports the `features` rung and the engineer's own sizes. A variant the ladder cannot make is `failed`
    with its reason and no geometry, before and after the build; it is never drawn as a design.
    """
    _patch(monkeypatch)
    for name, prompt in acc.PROMPTS:
        res = _run(prompt)
        assert "design basis" in res["variants_answer"], (name, res["variants_answer"])
        assert res["rungs"] == {}, (name, res["rungs"], "a preview is not a rung")
        rows = res["variants"]
        assert len(rows) == 5, (name, len(rows))
        for v in rows:
            assert v["label"] == flow.PREVIEW_LABEL and v["built"] is False, (name, v)
            assert v["rung"] is None and v["cad"] is None, (name, "a preview carries no geometry")
            assert v["checks"]["state"] == "not_built", (name, v)
            for key in ("dfm", "measure", "strength", "mass"):
                assert key not in v, (name, key)

    prompt = dict(acc.PROMPTS)["uji-02"]
    res = _run(prompt)
    basis, read_out = res["basis"], res["read"]
    job_id = _job_with(res["variants"], basis, read_out, "acc-preview-build")

    def build_row(row, b, read, request, index):
        # the browser kernel supplies its measurement with the build (Part 5: a solid without one is not built)
        return flow.build_variant(row, b, read, request, recipe_fn=_plate, measurements={"bbox": [140, 140, 20]})

    status, first = dj.build(job_id, {"variant": 1}, build_fn=build_row, wait=True)
    assert status == 200 and first["status"] == "built", first
    built = first["row"]
    assert built["rung"] == "features" and built["cad"]["feature_tree"]
    given = {round(float(n["value"])) for n in built["spec"]["numbers"] if n.get("source") == "you"}
    assert {140, 20, 110} <= given, given
    # a second click opens the built variant; it never builds it again
    again_status, again = dj.build(job_id, {"variant": 1}, build_fn=build_row, wait=True)
    assert again_status == 200 and again.get("reused") is True, again
    dj._STORE.clear()

    # a variant the recipe cannot make stays failed: its reason, no geometry, and its preview is still there
    refused = _preview_row({"name": "Unmakeable", "idea": "a shape the fixture refuses"}, basis, read_out, 0)
    row = flow.build_variant(refused, basis, read_out, prompt, recipe_fn=lambda *a: None,
                             code_fn=lambda **k: {"ok": False, "cad": None,
                                                  "answer": "the code writer refused this shape"})
    assert row["built"] is False and row["ok"] is False
    assert row["cad"] is None and row["rung"] == "failed", row
    assert row["error"], "a refused variant says why"
    assert row["preview"]["state"] == "ok", "the preview survives the failed build"


# ------------------------------------------------------------------ the job takes the same pipeline
def test_the_design_job_runs_the_gate_for_uji_01():
    """`design_job.run` with no injected writer runs `design_gate`, and the Studio polls the gate's own result."""
    dj._STORE.clear()
    prompt = dict(acc.PROMPTS)["uji-01"]
    answer = json.dumps({"items": _read_items(prompt), "ignored": []})

    def runner(request, context, provider, **kw):
        return design_gate.run_job(request, ask_read=lambda system, user: answer,
                                   ask_recipe=_recipe, build=_build, previews=5)

    got = dj.run(prompt, job_id="acc-01", runner=runner)
    st = dj.status("acc-01")
    assert got["path"] == "design_gate"
    assert st["result"]["variants"] and len(st["result"]["variants"]) == 5
    assert st["result"]["contract"]["brief_text"] == prompt
    stages = [row["stage"] for row in st["result"]["stages"]]
    assert stages == list(R.PART_STAGES), stages
    assert [row["state"] for row in st["result"]["stages"] if row["stage"] in ("research", "calculate")] == \
        ["not_run", "not_run"]
    dj._STORE.clear()


# ------------------------------------------------------------------ rule 4 (1 Dec 2026): the brief starts the job
# Arya's live test: "rocket nozzle" asked for a size, the answer was given, and IDRIS asked again. A missing size
# no longer holds the design back - the job starts and its research/calculate stages fill the size as assumed - and
# only a human-safety load is asked before building, decided by the reader (Claude), never by a word list.
CHAT_ROUTE = {"route": "brief", "kind": "part", "library_id": None, "query": {}, "concepts": [],
              "reason": "the reader read a part brief", "read_by": "fixture reader"}


def _post_chat(monkeypatch, message, context=None, brief=None, route=None):
    """POST /chat in process: the router is a fixture, design_job.submit does not start a real job, nothing is paid."""
    import io
    import main

    monkeypatch.setattr(cad_router, "route", lambda *a, **k: dict(route or CHAT_ROUTE, brief=brief or {}))
    monkeypatch.setattr(dj, "submit", lambda *a, **k: "job-chat")
    h = object.__new__(main.Handler)
    raw = json.dumps({"message": message, "context": context or {}}).encode()
    h.path = "/chat"
    h.headers = {"Content-Length": str(len(raw))}
    h.rfile = io.BytesIO(raw)
    h.client_address = ("127.0.0.1", 1)
    got = {}
    h._send_json = lambda code, payload: got.update(code=code, d=payload)
    h.do_POST()
    assert "d" in got, "the chat handler sent no answer"
    return got["code"], got["d"]


def test_a_brief_starts_the_job_at_once_and_asks_no_size(monkeypatch):
    """Rule 11 (7 Dec 2026): a size the brief does not state is assumed by the design, never asked back.

    This replaces the four tests of the old brief layer (`test_a_rocket_nozzle_starts_the_job_and_asks_the_size...`,
    `test_a_5kn_bell_nozzle...`, `test_the_size_the_engineer_answers_is_not_asked_again`,
    `test_a_ladder_asks_once_with_the_default_it_suggests`): they drove the question-and-answer layer that the one
    door no longer has, so they are deleted with the route they tested rather than kept green against it.
    """
    code, d = _post_chat(monkeypatch, "Design a rocket nozzle with a bell contour")
    assert code == 200 and d["route"] == "design_job", d.get("answer")
    assert d["job_id"] == "job-chat" and d["stages"] == list(R.PART_STAGES)
    assert not (d.get("brief_questions") or []), "the one door asks nothing before it designs"
    assert (d.get("routed") or {}).get("read_by") == "design_gate.classify"


def test_calculate_fills_an_assumed_size_with_its_source_and_stops_only_when_all_three_tiers_are_empty():
    read = flow.read("Design a rocket nozzle", None)
    empty = flow.calculate(read, None)
    assert empty["state"] == "needs_input" and empty["numbers"] == []
    assert empty["questions"] and empty["questions"][0]["suggested"]["assumed"] is True
    research = {"sources": [{"url": "https://example.org/nozzle-spec",
                             "numbers_found": [{"value": 90.0, "unit": "mm"}]}]}
    got = flow.calculate(read, research)
    assert got["state"] == "done"
    n = got["numbers"][0]
    assert n["label"] == R.ASSUMED and "example.org/nozzle-spec" in n["source"]


# ------------------------------------------------------------------ the gate itself
def test_the_gate_job_is_named_and_runs_the_acceptance_tests():
    """Item H: the CI job exists, is called design-flow-acceptance, and runs the five briefs."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    gate = root / ".github" / "workflows" / "design-flow-acceptance.yml"
    ready = root / "ci" / "design-flow-acceptance.yml"
    # the job lives in ci/ until a token with the `workflow` scope can move it; both places are the same file
    wf = gate if gate.exists() else ready
    assert wf.exists(), "the design-flow-acceptance job is part of the repository"
    text = wf.read_text(encoding="utf-8")
    assert "design-flow-acceptance" in text
    assert "tests/test_design_flow_acceptance.py" in text and "tests/test_design_keywords.py" in text
    # Part 7 (6 Dec 2026): the gate runs on every pull request, so it cannot be skipped by a paths filter and sit at
    # "Expected" on a PR that changed something the old filter did not name.
    assert "paths:" not in text.split("jobs:")[0], "the gate is filtered by paths again"
    assert "pull_request:" in text
    assert "Design flow acceptance (Uji 01-05)" in text
    rules_md = (pathlib.Path(__file__).resolve().parent.parent / "docs" / "DESIGN-RULES.md")
    assert "design-flow-acceptance" in rules_md.read_text(encoding="utf-8"), \
        "the docs say the gate must be green before merge"


def test_the_live_runner_records_time_and_tokens_per_stage_without_estimating():
    from tools import run_live

    box = {"stage": None, "in": 0, "out": 0, "calls": 0, "reported": 0}
    stages = run_live._Stages(box)
    stages({"stage": "read", "step": "plan", "status": "running", "t": 0.0})
    box.update({"in": 120, "out": 30, "calls": 1})          # the AI call inside `read`
    stages({"stage": "read", "step": "plan", "status": "pass", "t": 0.4})
    stages({"stage": "research", "step": "research", "status": "running", "t": 0.4})
    box.update({"in": 220, "out": 60, "calls": 2})          # the AI call inside `research`
    stages({"stage": "research", "step": "research", "status": "pass", "t": 1.9})
    rows = {r["stage"]: r for r in stages.report(list(R.PART_STAGES))}
    assert rows["read"]["seconds"] == 0.4 and rows["read"]["tokens_in"] == 120
    assert rows["research"]["seconds"] == 1.5
    assert rows["research"]["tokens_in"] == 100 and rows["research"]["tokens_out"] == 30
    assert rows["research"]["ai_calls"] == 1
    assert rows["variants"]["state"] == "not_run" and rows["variants"]["seconds"] is None, \
        "a stage that did not run is not_run with no number, never a zero that looks measured"


def test_the_prompts_and_the_answers_are_plain_data():
    assert len(acc.PROMPTS) == 5 and [n for n, _ in acc.PROMPTS] == ["uji-01", "uji-02", "uji-03", "uji-04", "uji-05"]
    for name, prompt in acc.PROMPTS:
        assert "mm" in prompt, name
    assert acc.summary({})["stage_order"] == [] and acc.summary({})["variant_count"] is None
    assert json.dumps(acc.summary({}))  # the report is serialisable


# ------------------------------------------------------------------ rule 1: no keyword veto in the design door
# Arya, 1 Dec 2026: the design door must not be closed or bent by a keyword. These sentences name a method, a
# standard, or a number ("rpm", "ratio", "torque") the gearbox parser used to catch - every one of them is a
# design brief, and every one of them reaches rule A. The last one names a gearbox and must stay in that flow.
# (a) is Arya's Uji A brief with the quoted phrase held verbatim; specs/perintah-manus-uji-3-alur-desain.md is not in
# this repository, so the sentence is repeated here and can be replaced with the file's own line when it lands.
FREE_FIXTURE = {"route": "free_design", "kind": "part", "library_id": None, "query": {}, "concepts": [],
                "reason": "the router read a part brief", "read_by": "fixture router"}
GEAR_FIXTURE = {"route": "gearbox", "kind": "part", "library_id": None, "query": {}, "concepts": [],
                "reason": "the router read a gearbox", "read_by": "fixture router"}

DESIGN_BRIEFS = (
    ("uji-a", "Design a rocket nozzle for a 5 kN thrust engine, bell contour, in the style of LEAP 71's "
              "computational rocket engines"),
    ("topology", "Design a topology-optimised bracket for 3 kN, aluminium, LPBF"),
    ("generative", "Generative design of a lattice drone arm, 250 mm"),
    ("organic", "Organic, bionic bike stem in the style of LEAP 71"),
    ("standard", "Design a flange per AGMA 2001 bolt pattern"),
    ("impeller", "Design a pump impeller, 3000 rpm, ratio of outlet to inlet diameter 2"),
)


def _post_chat_free(monkeypatch, message, route=None):
    """POST /chat in process: the router is a fixture and the design job is not started for real (nothing is paid)."""
    import io
    import main

    monkeypatch.setattr(cad_router, "route", lambda *a, **k: dict(route or FREE_FIXTURE))
    monkeypatch.setattr(dj, "submit", lambda *a, **k: "job-free")
    h = object.__new__(main.Handler)
    raw = json.dumps({"message": message}).encode()
    h.path = "/chat"
    h.headers = {"Content-Length": str(len(raw))}
    h.rfile = io.BytesIO(raw)
    h.client_address = ("127.0.0.1", 1)
    got = {}
    h._send_json = lambda code, payload: got.update(code=code, d=payload)
    h.do_POST()
    assert "d" in got, "the chat handler sent no answer"
    return got["code"], got["d"]


def test_no_design_brief_is_diverted_by_a_method_a_standard_or_a_gear_number(monkeypatch):
    for name, prompt in DESIGN_BRIEFS:
        code, d = _post_chat_free(monkeypatch, prompt)
        assert code == 200, (name, code)
        assert d.get("route") == "design_job", (name, d.get("route"), str(d.get("answer"))[:200])
        assert d.get("stages") == list(R.PART_STAGES), (name, d.get("stages"))
        assert d.get("job_id") == "job-free", name


def test_a_gearbox_with_its_numbers_goes_to_the_gearbox_solver_not_the_gate(monkeypatch):
    """7 Dec 2026 sent a gearbox brief to the gate; Arya, 21 Dec 2026: a gearbox with its power and a speed or ratio
    is the one exception and is read for the gearbox solver, so no AI recipe job starts. The gate itself still
    classifies the sentence as a brief, and its Calculate stage still says `not_run` on the gate path."""
    import design_gate
    import llm

    monkeypatch.setattr(llm, "interpret", lambda *a, **k: {
        "success": True, "intent": "design", "answer": "Gearbox requirements read.", "actions": [], "rejected": [],
        "select": None, "compare": None, "params": {"power_kw": 15, "input_rpm": 1500, "gear_ratio": 8}})
    code, d = _post_chat_free(monkeypatch, "Design a gearbox, 15 kW, 1500 rpm, ratio 8", route=GEAR_FIXTURE)
    assert code == 200 and d.get("route") != "design_job" and not d.get("job_id"), d.get("answer")
    assert (d.get("params") or {}).get("gear_ratio") == 8
    assert design_gate.classify("Design a gearbox, 15 kW, 1500 rpm, ratio 8")["kind"] == "brief"
    assert any(row["stage"] == "calculate" and row["state"] == "not_run"
               for row in design_gate._stages({"contract": {"state": "locked"}})), \
        "Calculate is not run on the new path, and the bar says so"


def test_the_solver_word_lists_no_longer_read_a_weak_gear_word_as_a_gearbox():
    """`ratio`, `rpm`, `kw` and `torque` are numbers a design brief may carry; only a named gearbox is a gearbox."""
    import cad_codegen
    from physics import simple_part

    for word in ("ratio", "rpm", "kw", "torque", "torsi"):
        assert word not in cad_codegen.GEAR_WORDS, word
        assert word not in simple_part.GEAR_WORDS, word
    assert "gearbox" in cad_codegen.GEAR_WORDS and "gearbox" in simple_part.GEAR_WORDS
    assert cad_codegen.looks_like_object_request("Design a pump impeller, 3000 rpm, ratio 2")
    assert cad_codegen.looks_like_object_request("Design a topology-optimised bracket for 3 kN")
    assert not cad_codegen.looks_like_object_request("Design a gearbox, 15 kW, 1500 rpm, ratio 8")


# ------------------------------------------------------------------ Uji 01-05 through the one door
# Bagian 3 (6 Dec 2026) and the 7 Dec order: the acceptance briefs no longer run `design_flow` through the job.
# Every one of them is a brief for `design_gate`, and what the gate does around the model is what these tests hold:
# one locked contract, five built variants each with its own preview and measurement, the six stages drawn from
# what really ran (research and calculate say `not_run`), and every number labelled. The model's read and recipe are
# injected, so nothing here spends the AI budget.
import design_gate

GEOMETRIC = ("dimension", "count", "feature", "shape", "position")


def _read_items(prompt: str) -> list[dict]:
    """A read that says exactly what the brief writes: every number, quoting itself, plus the shape it names."""
    items = [{"id": f"n{n}", "kind": "dimension", "quote": text, "value": float(text.replace(",", ".")),
              "unit": None, "target": "size"} for n, text in enumerate(read_contract.numbers_in(prompt))]
    for shape in ("L bracket", "enclosure", "frame", "flange", "bracket"):
        if shape.lower() in prompt.lower():
            items.append({"id": "s1", "kind": "shape", "quote": shape, "value": shape, "unit": None,
                          "target": "part"})
            break
    return items


def _recipe(payload: dict) -> dict:
    """One plate per design, a different width for each, so five variants are five recipes and not one repeated."""
    ids = [str(i["id"]) for i in payload["contract"]["items"] if i.get("kind") in GEOMETRIC]
    width = 90.0 + float(payload.get("variant") or 0)
    # S1 of 11 Dec 2026: the plate's three sizes are chosen by the writer, so they are `assumed` rows with a reason
    # and a source; a number in the steps with neither is refused before a build.
    assumed = [{"id": f"a{n}", "kind": "dimension", "quote_or_name": name, "value": value, "unit": "mm",
                "why": "the plate has no stated size for this design", "source": "chosen per design so the five "
                "designs differ"} for n, (name, value) in enumerate((("lebar pelat", width), ("tinggi pelat", 100),
                                                                   ("tebal pelat", 10)), start=1)]
    return {"approach": f"a plate {width:g} x 100 mm", "assumed": assumed,
            "steps": [{"id": "s1", "type": "sketch", "satisfies": ids, "p": {"shape": "rect", "w": width, "h": 100}},
                      {"id": "s2", "type": "push", "satisfies": ids, "p": {"depth": 10}}]}


def _build(steps, sections=None, render=None) -> dict:
    """What the worker answers for that plate: a measured box, no holes, and the views the Studio shows."""
    width = 90.0
    for step in steps or []:
        if isinstance(step, dict) and (step.get("p") or {}).get("w"):
            width = float(step["p"]["w"])
    return {"state": "ok", "bounds": [[0, 0, 0], [width, 100, 10]], "volume": width * 1000,
            "planes": [{"normal": [0, 0, -1], "area": width * 100, "center": [width / 2, 50, 0]},
                       {"normal": [0, 0, 1], "area": width * 100, "center": [width / 2, 50, 10]}],
            "angles": [], "cylinders": [], "removed": [], "bolt_circles": [],
            "png": {"iso": "x", "top": "x", "front": "x"}}


def _gate(prompt: str) -> dict:
    answer = json.dumps({"items": _read_items(prompt), "ignored": []})
    return design_gate.run_job(prompt, ask_read=lambda system, user: answer, ask_recipe=_recipe, build=_build,
                               previews=5)


@pytest.mark.parametrize("name", [n for n, _ in acc.PROMPTS])
def test_every_acceptance_brief_is_one_locked_contract_with_five_built_variants(name):
    prompt = dict(acc.PROMPTS)[name]
    got = _gate(prompt)
    assert got["contract"]["state"] == "locked", got["contract"].get("errors")
    assert got["contract"]["brief_text"] == prompt, "the contract keeps the brief, character for character"
    assert got["path"] == "design_gate"
    assert len(got["variants"]) == 5, [v.get("state") for v in got["variants"]]
    for v in got["variants"]:
        assert v["built"] is True, v.get("error")
        assert (v["cad"].get("measured") or {}).get("bounds"), v.get("name")
        assert v["preview"]["state"] == "ok", v["preview"]
    # nothing here is called done: a plain plate does not carry the brief's own sizes
    assert got["state"] == "not_finished" and got["label"] == "Not validated"


@pytest.mark.parametrize("name", [n for n, _ in acc.PROMPTS])
def test_every_acceptance_brief_draws_only_the_stages_it_really_ran(name):
    got = _gate(dict(acc.PROMPTS)[name])
    stages = {row["stage"]: row for row in got["stages"]}
    assert [row["stage"] for row in got["stages"]] == list(R.PART_STAGES)
    assert stages["read"]["state"] == "done" and stages["concept"]["state"] == "done"
    assert stages["variants"]["state"] == "done" and stages["show_and_choose"]["state"] == "done"
    for stage in ("research", "calculate"):
        assert stages[stage]["state"] == "not_run", stages[stage]
        assert stages[stage]["why"], "a stage that did not run says why"


@pytest.mark.parametrize("name", [n for n, _ in acc.PROMPTS])
def test_every_number_in_an_acceptance_brief_is_labelled_and_accounted_for(name):
    got = _gate(dict(acc.PROMPTS)[name])
    items = [i for i in got["contract"]["items"] if i.get("value_mm") is not None]
    assert items, name
    for item in items:
        assert item["label"] in (R.GIVEN, R.COMPUTED, R.ASSUMED), item
    # every row of the judgement is one of the five states the order names, and a row that is not a pass says why
    for row in got["checks"]:
        # A.4 of 11 Dec 2026: a part name is a row of its own (`named`), shown and never measured.
        assert row["state"] in ("pass", "fail", "not_checked", "missing", "conflict", "named"), row
        if row["state"] != "pass":
            assert row.get("reason") or row.get("observed") is not None, row


def test_an_acceptance_brief_that_names_its_material_keeps_it_in_the_contract():
    for name, word, family in (("uji-01", "aluminium", "aluminium"), ("uji-02", "aluminium", "aluminium"),
                               ("uji-03", "steel", "steel"), ("uji-04", "steel", "steel"),
                               ("uji-05", "PA12", "PA12")):
        prompt = dict(acc.PROMPTS)[name]
        assert word.lower() in prompt.lower(), name
        got = _gate(prompt)
        mats = [i for i in got["contract"]["items"] if i.get("kind") == "material"]
        assert mats and word.lower() in str(mats[0].get("value") or "").lower(), (name, mats)
