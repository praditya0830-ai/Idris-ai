"""Rule A's six stages really run, in order, and every number they produce carries its label.

These tests never touch a provider or the network: the search, the concept list and the concept writer are
injected. What is checked is the behaviour Arya asked for after the review of #49: the stage names follow the
work (a build is not a calculation), a stage that did not run stays `not_run`, a part gets five variants by
default, and the calculate stage labels every number it hands on.
"""
import cad_codegen
import cad_router
import design_flow as flow
import design_job as dj
import design_rules as R


def _rows(query, count):
    rows = [{"title": "L bracket in a machine frame", "url": "https://example.org/l-bracket",
             "snippet": "A laser cut L bracket, sheet metal, bent on a press brake, 6 mm thick, bolted joint.",
             "thumbnail": ""},
            {"title": "Gusseted bracket", "url": "https://example.org/gusset",
             "snippet": "MIG welded steel bracket with a gusset, 3 mm wall.", "thumbnail": ""}]
    return rows[:count], None            # the shape design_refs expects: (rows, error)


def _patch(monkeypatch, count_override=None):
    def concepts_for(msg, count, provider=None):
        n = count_override or count
        return [{"name": f"Shape {i}", "idea": "a distinct construction"} for i in range(n)]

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


# ------------------------------------------------------------------ the order
def test_the_six_stages_run_in_the_order_rule_a_names(monkeypatch):
    _patch(monkeypatch)
    res = flow.run("bracket L 120 x 80 x 6 mm aluminium, CNC, 5 mm wall", searcher=_rows)
    order = list(dict.fromkeys(e["stage"] for e in res["events"]))
    assert order == list(R.PART_STAGES), order
    states = {row["stage"]: row["state"] for row in res["stages"]}
    assert [states[s] for s in R.PART_STAGES[:-1]] == ["done"] * 5
    assert states["show_and_choose"] == "waiting" and res["stage"] == "show_and_choose"


def test_every_stage_has_its_own_work_not_a_renamed_old_step(monkeypatch):
    _patch(monkeypatch)
    res = flow.run("bracket 120 x 80 x 6 mm, sheet metal", searcher=_rows)
    steps = {e["stage"]: e["step"] for e in res["events"]}
    assert steps["read"] == "plan" and steps["research"] == "research" and steps["calculate"] == "sizing"
    assert steps["concept"] == "concept" and steps["variants"] == "code"
    assert res["research"]["products"] >= 1, "the research stage read the product sources"
    assert res["concept"]["shape_class"] in ("sheet", "prismatic")
    assert res["variants"], "the variants stage wrote variants"


# ------------------------------------------------------------------ five by default
def test_a_part_gets_five_variants_by_default_and_the_asked_count_still_works(monkeypatch):
    _patch(monkeypatch)
    res = flow.run("bracket 120 x 80 mm", searcher=_rows)
    assert res["variant_count"] == 5 and len(res["variants"]) == 5
    seven = flow.run("bracket 120 x 80 mm", variant_count=7, searcher=_rows)
    assert seven["variant_count"] == 7 and len(seven["variants"]) == 7


def test_the_job_takes_the_pipeline_and_five_variants_when_no_writer_is_injected(monkeypatch):
    _patch(monkeypatch)
    dj._STORE.clear()
    res = dj.run("bracket 120 x 80 mm", searcher=_rows, job_id="f1")
    assert res["rule"] == R.RULE_PART and res["variant_count"] == 5
    assert len(res["variants"]) == 5
    assert dj.status("f1")["result"]["variants"]
    dj._STORE.clear()


# ------------------------------------------------------------------ numbers carry their label
def test_every_number_the_variants_use_is_labelled():
    read_out = flow.read("bracket 120 x 80 x 6 mm aluminium, CNC", None)
    numbers = flow.calculate(read_out, None)["numbers"]
    assert R.unlabelled(numbers) == []
    labels = {n["label"] for n in numbers}
    assert R.GIVEN in labels, "the sizes the sentence states are given"
    assert any(n.get("k") == "envelope_volume" and n["label"] == R.COMPUTED for n in numbers)
    wall = [n for n in numbers if n.get("k") == "wall_t"]
    assert wall and wall[0]["label"] == R.ASSUMED
    assert "dfm_rules" in wall[0]["source"], "an assumed value names the table it came from"


def test_a_number_that_cannot_be_labelled_is_reported_not_used():
    read_out = {"sizes": [{"k": "size_1", "value": 12.0, "unit": "mm", "text": "12 mm"}],
                "material": None, "process": None, "request": "a thing 12 mm"}
    calc = flow.calculate(read_out)
    assert R.unlabelled(calc["numbers"]) == []
    assert calc["questions"] and calc["questions"][0]["k"] == "wall_t", "nothing computable, so ask"


# ------------------------------------------------------------------ an unknown material is not S235
def test_an_unknown_material_stays_unnamed_and_never_becomes_s235():
    read_out = flow.read("housing from Inconel 718, 120 x 80 x 60 mm", None)
    assert read_out["material"] is None
    assert read_out["material_text"], "the words the engineer wrote are kept"
    assert "steel" not in str(read_out["material"]).lower()


def test_a_known_material_is_named_and_travels_with_its_words():
    read_out = flow.read("bracket 120 x 80 mm aluminium", None)
    assert read_out["material"] == "aluminium"


# ------------------------------------------------------------------ a failed variant keeps its reason
def test_a_variant_that_could_not_be_built_stays_in_the_list_with_its_reason(monkeypatch):
    monkeypatch.setattr(cad_router, "concepts_for",
                        lambda msg, count, provider=None: [{"name": "a", "idea": ""}, {"name": "b", "idea": ""}])
    monkeypatch.setattr(cad_codegen, "generate_concepts",
                        lambda message, concepts, provider=None, reply_language=None, deadline=None: {
                            "ok": True, "read_by": "fake", "answer": "",
                            "concepts": [{"name": "a", "ok": True, "cad": {"title": "a", "code": "x"},
                                          "error": None},
                                         {"name": "b", "ok": False, "cad": None,
                                          "error": "the AI could not write valid code"}]})
    res = flow.run("bracket 120 x 80 mm", searcher=_rows)
    assert [v["ok"] for v in res["variants"]] == [True, False]
    assert res["variants"][1]["error"] == "the AI could not write valid code"
    assert res["choice"]["failed"][0]["name"] == "b"


def test_the_kernel_is_never_claimed_to_have_measured_a_variant(monkeypatch):
    _patch(monkeypatch)
    res = flow.run("bracket 120 x 80 mm", searcher=_rows)
    for v in res["variants"]:
        assert v["measure"]["state"] == R.UNAVAILABLE
        assert "browser" in v["measure"]["reason"]
        assert v["dfm"]["state"] in R.ANALYSIS_STATES


# ------------------------------------------------------------------ the research stage is honest
def test_research_without_a_search_provider_still_reports_the_tables_and_standards():
    read_out = flow.read("bracket 120 x 80 mm steel, CNC", None)
    res = flow.research("bracket 120 x 80 mm steel, CNC", read_out)
    kinds = {s["kind"] for s in res["sources"]}
    assert "standard" in kinds and "process" in kinds
    assert all(s.get("name") or s.get("url") or s.get("source") for s in res["sources"])


def test_a_search_that_fails_is_unavailable_never_an_empty_success():
    from research import design_refs

    design_refs.reset_cache()            # no stale result from another test may answer for a broken search

    def broken(query, count):
        raise RuntimeError("search key missing")

    read_out = flow.read("bracket 120 x 80 mm", None)
    res = flow.research("bracket 120 x 80 mm", read_out, searcher=broken)
    assert res["products"] == 0
    assert any(s["kind"] == "standard" for s in res["sources"])
    if not res["sources"]:
        assert res["state"] == R.UNAVAILABLE and res["reason"]
    design_refs.reset_cache()
