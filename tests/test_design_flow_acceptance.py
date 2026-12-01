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

import cad_codegen
import cad_router
import design_acceptance as acc
import design_flow as flow
import design_job as dj
import design_rules as R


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


def test_uji_02_runs_the_ladder_the_review_asks_for_a_fixture_recipe(monkeypatch):
    """The review's own acceptance line for hole 2, on Uji 02 with a fixture recipe instead of a provider.

    Five variants off the feature rung with an editable tree; a variant that names an internal channel is `hybrid`
    with exactly one AI code step at the end of the tree; the code rung is used only when the fixture recipe fails.
    """
    import design_ladder
    import feature_recipe

    prompt = dict(acc.PROMPTS)["uji-02"]
    read_out = flow.read(prompt, None)
    research_out = flow.research(prompt, read_out, searcher=_rows)
    basis = flow.design_basis(read_out, research_out, flow.calculate(read_out, research_out),
                              flow.concept(read_out))
    # Uji 02's own sizes: 140 mm flange, 20 mm thick, 4 bolt holes on a 110 mm circle
    assert {140, 20, 110} <= {round(n["value"]) for n in basis["numbers"] if n.get("label") == R.GIVEN}

    def plate(spec, numbers, cls, concept):
        """The fixture recipe of the review: a 140 mm flange 20 mm thick, both sizes straight from the basis."""
        flat = numbers["flat"]
        d = float(flat.get("diameter_mm") or flat.get("size_1") or 0)
        t = float(flat.get("thickness_mm") or flat.get("size_2") or 0)
        if not d or not t:
            return None
        return {"title": "flange", "template": "plate", "origin": "fixture", "steps": [
            {"id": "base", "type": "sketch", "p": {"prof": "rect", "W": d, "Hh": d, "plane": "XY"}},
            {"id": "body", "type": "push", "p": {"sketch": "base", "dist": t, "op": "add"}}]}

    def lister(names):
        return lambda message, count, provider=None, basis_text=None: [
            {"name": n[0], "idea": n[1]} for n in names][:count]

    five = flow.variants(prompt, read_out, 5, basis=basis, lister=lister(
        [("Plate", "a flat plate"), ("Gusseted", "a gusset"), ("Ribbed", "two ribs"),
         ("Folded", "a folded edge"), ("Bossed", "a boss")]), recipe_fn=plate)
    assert [v["rung"] for v in five["variants"]] == ["features"] * 5, [v["error"] for v in five["variants"]]
    for v in five["variants"]:
        tree = (v["cad"] or {}).get("feature_tree") or []
        assert tree and all(s.get("type") for s in tree), "a features variant has an editable tree"
        assert not (v["cad"] or {}).get("code"), "a features variant is not a whole part written as code"

    two = flow.variants(prompt, read_out, 2, basis=basis, lister=lister(
        [("Plate", "a flat plate with four holes"), ("Channelled", "an internal teardrop cooling channel")]),
        recipe_fn=plate, step_writer=lambda shape, message, spec: "body = body.cut(c);\nreturn { body };")
    assert [v["rung"] for v in two["variants"]] == ["features", "hybrid"], [v["rung"] for v in two["variants"]]
    step = two["variants"][1]["ai_code_step"]
    assert step and step.get("shape") == "internal teardrop channel", step
    ops = [s.get("op") or s.get("type") for s in two["variants"][1]["cad"]["feature_tree"]]
    assert ops.count("ai_code_step") == 1 and ops[-1] == "ai_code_step", ops

    code = flow.variants(prompt, read_out, 2, basis=basis, lister=lister([("Plate", "flat"), ("Other", "other")]),
                         recipe_fn=lambda spec, numbers, cls, concept: (
                             None if concept["name"] == "Other" else plate(spec, numbers, cls, concept)),
                         code_fn=lambda message, context=None, provider=None, reply_language=None, deadline=None:
                         {"ok": True, "cad": {"title": "by code", "code": "return { body };", "process": "cnc"}})
    assert [v["rung"] for v in code["variants"]] == ["features", "code"]
    assert code["rungs"] == {"features": 1, "hybrid": 0, "code": 1, "failed": 0}


def test_every_variant_reports_its_rung_and_none_is_drawn_as_a_design_without_geometry(monkeypatch):
    """Hole 2: a variant comes off the ladder with its rung, and a refused one is `failed`, never a picture."""
    _patch(monkeypatch)
    for name, prompt in acc.PROMPTS:
        res = _run(prompt)
        assert "design basis" in res["variants_answer"], (name, res["variants_answer"])
        rungs = res["rungs"]
        assert set(rungs) == {"features", "hybrid", "code", "failed"}, (name, rungs)
        assert sum(rungs.values()) == len(res["variants"]), (name, "every variant has exactly one rung")
        for v in res["variants"]:
            assert v["rung"] in ("features", "hybrid", "code", "failed"), (name, v)
            if v["ok"]:
                assert v["rung"] != "failed", (name, "a built variant is never reported as failed")
                assert v["cad"], (name, "a built variant carries its geometry")
                assert v["feature_count"] or v["ai_code_step"], (name, "a built variant says how it was built")
            else:
                assert v["cad"] is None and v["error"], (name, "a refused variant has a reason and no drawing")


# ------------------------------------------------------------------ the job takes the same pipeline
def test_the_design_job_runs_the_same_pipeline_for_uji_01(monkeypatch):
    _patch(monkeypatch)
    dj._STORE.clear()
    prompt = dict(acc.PROMPTS)["uji-01"]
    res = dj.run(prompt, searcher=_rows, job_id="acc-01")
    st = dj.status("acc-01")
    assert res["rule"] == R.RULE_PART and res["variant_count"] == 5
    assert st["result"]["variants"] and len(st["result"]["variants"]) == 5
    assert [e["stage"] for e in st["events"] if e.get("stage")][:1] == ["read"]
    stages = [row["stage"] for row in st["result"]["stages"] if row["state"] != "not_run"]
    assert stages == list(R.PART_STAGES), stages
    assert acc.unlabelled_numbers(st["result"]) == []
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


def test_a_rocket_nozzle_starts_the_job_and_asks_the_size_beside_it(monkeypatch):
    code, d = _post_chat(monkeypatch, "Design a rocket nozzle with a bell contour",
                         brief={"object": "rocket nozzle"})
    assert code == 200 and d["route"] == "design_job", d.get("answer")
    assert d["job_id"] == "job-chat" and d["stages"] == list(R.PART_STAGES)
    qs = d.get("brief_questions") or []
    assert any(q.get("k") == "sizes" and q.get("blocking") is False for q in qs), qs


def test_a_5kn_bell_nozzle_starts_and_keeps_its_load_as_given(monkeypatch):
    code, d = _post_chat(monkeypatch, "bell nozzle for a 5 kN engine", brief={"object": "bell nozzle"})
    assert code == 200 and d["route"] == "design_job", d.get("answer")
    assert "5 kN" in (d["brief"].get("loads") or ""), d["brief"].get("loads")


def test_the_size_the_engineer_answers_is_not_asked_again(monkeypatch):
    _code, first = _post_chat(monkeypatch, "Design a rocket nozzle", brief={"object": "rocket nozzle"})
    assert any(q.get("k") == "sizes" for q in first.get("brief_questions") or []), first.get("brief_questions")
    _code2, second = _post_chat(monkeypatch, "throat 30 mm, exit 90 mm",
                                context={"brief": first["brief"]}, brief={"object": "rocket nozzle"})
    assert second["route"] == "design_job", second.get("answer")
    assert "throat 30 mm" in (second["brief"].get("key_sizes") or ""), second["brief"].get("key_sizes")
    assert not any(q.get("k") == "sizes" for q in second.get("brief_questions") or []), \
        "a question the engineer answered is asked again"


def test_a_ladder_asks_once_with_the_default_it_suggests(monkeypatch):
    code, d = _post_chat(monkeypatch, "design a ladder for 2 people",
                         brief={"object": "ladder", "purpose": "climb to a roof", "key_sizes": "1500 mm",
                                "human_safety": True})
    assert code == 200 and d["route"]["route"] == "brief", d.get("route")
    qs = [q for q in d.get("questions") or [] if q.get("k") == "loads"]
    assert len(qs) == 1, d.get("questions")
    assert qs[0]["suggested"]["assumed"] is True and qs[0]["suggested"]["source"].startswith("handbook:")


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
    for path in ("main.py", "cad_router.py", "design_job.py", "design_rules.py", "feature_recipe.py",
                 "design_ladder.py", "llm.py", "colleague.py"):
        assert path in text, f"a PR touching {path} runs the gate"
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


def test_a_sentence_that_names_a_gearbox_still_goes_to_the_gearbox_flow(monkeypatch):
    import llm

    monkeypatch.setattr(llm, "interpret", lambda *a, **k: {
        "success": True, "intent": "set_params", "answer": "the gearbox reader owns this sentence",
        "params": {}, "actions": [], "rejected": [], "select": None, "compare": None})
    code, d = _post_chat_free(monkeypatch, "Design a gearbox, 15 kW, 1500 rpm, ratio 8", route=GEAR_FIXTURE)
    # a gearbox sentence is answered by the gearbox reader, never turned into a rule A part job
    assert code == 200 and d.get("answer") == "the gearbox reader owns this sentence", d.get("answer")
    assert d.get("route") != "design_job" and d.get("job_id") is None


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
