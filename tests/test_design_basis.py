"""Review of PR #53-#59 against `specs/aturan-desain-idris.md`, holes 1 and 2.

Hole 1: research and the labelled numbers never reached the AI that wrote the variants, so stages 2-4 changed the
report and not the design. Hole 2: variants were written as whole AI code, so they had no editable feature tree and
rule 5 was skipped.

These tests hold the fix: one design basis (numbers with label and source, references, process limits, shape class)
is built from read + research + calculate + concept, it is sent to the concept list and to every variant writer, a
recipe that uses a number outside the basis is refused, and every variant is built by the same ladder as a single
part (features -> one AI code step -> code -> failed), with its rung reported.
"""
import design_flow as flow
import design_ladder
import design_rules as R
import feature_recipe

# Uji 02's size set, from the review: 80 / 50 / 30 / 15 mm.
UJI02 = "bracket 80 x 50 x 30 mm, 15 mm wall, aluminium, CNC"


def _search(query, count):
    rows = [{"title": "Aluminium CNC bracket", "url": "https://example.org/cnc-bracket",
             "snippet": "A CNC machined 6061 aluminium bracket for a machine frame, bolted joint, 6 mm wall.",
             "thumbnail": ""}]
    return rows[:count], None


def _basis(request=UJI02):
    read_out = flow.read(request, None)
    research_out = flow.research(request, read_out, searcher=_search)
    calc = flow.calculate(read_out, research_out)
    concept_out = flow.concept(read_out)
    return flow.design_basis(read_out, research_out, calc, concept_out), read_out


def _plate(spec, numbers, cls, concept):
    return feature_recipe.template_for("prismatic", numbers["flat"])


def _concepts(names=("Plate", "Gusseted", "Channelled", "Ribbed", "Folded")):
    return [{"name": n, "idea": "a distinct construction"} for n in names]


def _lister(names=("Plate", "Gusseted", "Channelled", "Ribbed", "Folded")):
    def lister(message, count, provider=None, basis_text=None):
        return [{"name": n, "idea": "a distinct construction"} for n in names][:count]
    return lister


def _code(message, context=None, provider=None, reply_language=None, deadline=None):
    return {"ok": True, "cad": {"title": "by code", "code": "return { body };", "process": "cnc"}}


# ------------------------------------------------------------------ hole 1: the basis itself
def test_the_basis_carries_the_given_numbers_their_source_the_references_and_the_cnc_limit():
    basis, _ = _basis()
    given = {round(n["value"]) for n in basis["numbers"] if n["label"] == R.GIVEN}
    assert {80, 50, 30, 15} <= given, given
    assert all(n.get("source") for n in basis["numbers"]), "every number says where it came from"
    assert basis["references"] and basis["references"][0]["title"], "at least one reference reached the basis"
    assert any(l["process"] == "cnc" for l in basis["limits"]), "the CNC process limit reached the basis"
    assert basis["shape_class"], "the shape class of the concept stage is part of the basis"


def test_the_prompt_states_the_three_rules_verbatim():
    basis, _ = _basis()
    text = basis["prompt"]
    assert "use exactly these numbers; given numbers are fixed across variants" in text
    assert "vary the shape, not the given sizes" in text
    assert "every new number you introduce must be labelled with its source; otherwise leave it out" in text
    assert "80" in text and "50" in text and "cnc" in text.lower()


def test_the_concept_list_is_asked_from_the_basis_not_the_raw_sentence_alone():
    seen = {}

    def lister(message, count, provider=None, basis_text=None):
        seen["basis"] = basis_text or ""
        return [{"name": f"S{i}", "idea": "x"} for i in range(count)]

    basis, read_out = _basis()
    flow.variants(UJI02, read_out, 5, lister=lister, basis=basis, recipe_fn=_plate)
    assert "DESIGN BASIS" in seen["basis"] and "80" in seen["basis"]
    assert "use exactly these numbers" in seen["basis"]


def test_the_recipe_writer_reads_the_basis_inside_its_own_prompt():
    basis, read_out = _basis()
    spec = flow.variant_spec(basis, read_out, {"name": "Plate", "idea": "flat"}, 0)
    seen = {}

    def call(prompt):
        seen["prompt"] = prompt
        return "{\"title\": \"plate\", \"steps\": []}"

    feature_recipe.ai_recipe("plate", {"length_mm": 80.0, "width_mm": 50.0, "thickness_mm": 6.0}, spec,
                             "prismatic", call=call, repairs=0)
    assert "DESIGN BASIS" in seen["prompt"]
    assert "vary the shape, not the given sizes" in seen["prompt"]


def test_a_number_the_sentence_names_no_role_for_is_read_by_order_and_says_so():
    basis, read_out = _basis()
    spec = flow.variant_spec(basis, read_out, {"name": "Plate"}, 0)
    roles = {n["k"]: n for n in spec["numbers"] if n.get("role_of")}
    assert roles["length_mm"]["value"] == 80 and roles["width_mm"]["value"] == 50
    assert "order of the sizes" in roles["length_mm"]["role_read"]
    # "15 mm wall" states its role in words, so the wall keeps the number the engineer gave
    assert any(n["k"] == "wall_t" and n["label"] == R.ASSUMED for n in basis["numbers"])


# ------------------------------------------------------------------ hole 1: a recipe outside the basis is refused
def _recipe_with_an_unlabelled_number(spec, numbers, cls, concept):
    rec = feature_recipe.template_for("prismatic", numbers["flat"])
    rec["steps"].append({"id": "wall", "type": "wall", "p": {"t": 7.5}})
    return rec


def test_a_recipe_that_uses_a_number_outside_the_basis_is_refused():
    basis, read_out = _basis()
    spec = flow.variant_spec(basis, read_out, {"name": "Plate"}, 0)
    flat = design_ladder.normalise_numbers(spec)["flat"]
    ok, errs = design_ladder._recipe_ok(_recipe_with_an_unlabelled_number(spec, {"flat": flat}, {}, {}), flat)
    assert ok is False
    assert any("outside the design basis" in e and "7.5" in e for e in errs), errs


def test_a_variant_whose_recipe_is_refused_never_reports_the_feature_rung():
    basis, read_out = _basis()
    out = flow.variants(UJI02, read_out, 1, lister=_lister(("Plate",)), basis=basis,
                        recipe_fn=_recipe_with_an_unlabelled_number, code_fn=_code)
    assert out["variants"][0]["rung"] == "code", out["variants"][0]["rung"]


# ------------------------------------------------------------------ hole 2: the ladder, not whole-part code
def test_five_variants_are_built_by_the_feature_rung_with_an_editable_tree():
    basis, read_out = _basis()
    out = flow.variants(UJI02, read_out, 5, lister=_lister(), basis=basis, recipe_fn=_plate)
    assert out["built"] == 5, [v["error"] for v in out["variants"]]
    assert [v["rung"] for v in out["variants"]] == ["features"] * 5
    for v in out["variants"]:
        tree = (v["cad"] or {}).get("feature_tree") or []
        assert tree and all(s.get("type") for s in tree), "every variant has an editable feature tree"
        assert not (v["cad"] or {}).get("code"), "no variant is a whole part written as AI code"
    assert out["rungs"] == {"features": 5, "hybrid": 0, "code": 0, "failed": 0}


def test_a_concept_that_names_a_shape_gets_that_feature_template_when_its_sizes_are_there():
    assert flow.template_hint({"name": "U-channel", "idea": "two legs and a base"}) == "channel"
    assert flow.template_hint({"name": "Plate", "idea": "a flat plate"}) is None
    # sizes a channel really fits: 80 long, 60 wide, 25 high, 4 mm thick
    request = "channel bracket 80 x 60 x 25 mm, 4 mm thick, aluminium, CNC"
    read_out = flow.read(request, None)
    research_out = flow.research(request, read_out, searcher=_search)
    basis = flow.design_basis(read_out, research_out, flow.calculate(read_out, research_out),
                              flow.concept(read_out))
    one = lambda m, c, p=None, basis_text=None: [{"name": "U-channel", "idea": "two legs and a base"}]  # noqa: E731
    out = flow.variants(request, read_out, 1, basis=basis, lister=one)
    cad = out["variants"][0]["cad"] or {}
    assert out["variants"][0]["rung"] == "features", out["variants"][0]["error"]
    assert cad.get("feature_template") == "channel", cad.get("feature_template")
    # the review's Uji 02 sizes do NOT make a channel (30 mm thick in a 50 mm width): the safe base is used
    basis02, read02 = _basis()
    out02 = flow.variants(UJI02, read02, 1, basis=basis02, lister=one)
    assert (out02["variants"][0]["cad"] or {}).get("feature_template") == "plate"


def test_a_variant_that_names_an_internal_channel_is_hybrid_with_exactly_one_code_step():
    # the second concept's idea carries the shape no feature makes; the fixture recipe still builds the rest
    basis, read_out = _basis()
    out = flow.variants(UJI02, read_out, 2, basis=basis,
                         lister=lambda m, c, p=None, basis_text=None: [
                             {"name": "Plate", "idea": "a flat plate with four holes"},
                             {"name": "Channelled", "idea": "an internal teardrop cooling channel"}][:c],
                         recipe_fn=_plate,
                         step_writer=lambda shape, message, spec: "body = body.cut(c);\nreturn { body };")
    rows = out["variants"]
    assert [r["rung"] for r in rows] == ["features", "hybrid"], [r["rung"] for r in rows]
    step = rows[1]["ai_code_step"]
    assert step and step.get("shape") == "internal teardrop channel" and step.get("state") == "running"
    ops = [s.get("op") or s.get("type") for s in rows[1]["cad"]["feature_tree"]]
    assert ops.count("ai_code_step") == 1 and ops[-1] == "ai_code_step"
    assert out["rungs"] == {"features": 1, "hybrid": 1, "code": 0, "failed": 0}


def test_the_code_rung_is_used_only_when_the_feature_recipe_fails():
    basis, read_out = _basis()
    out = flow.variants(UJI02, read_out, 2, basis=basis, lister=_lister(("Plate", "Other")),
                        recipe_fn=lambda spec, numbers, cls, concept:
                        None if concept["name"] == "Other" else _plate(spec, numbers, cls, concept),
                        code_fn=_code)
    assert [r["rung"] for r in out["variants"]] == ["features", "code"]
    assert out["rungs"] == {"features": 1, "hybrid": 0, "code": 1, "failed": 0}


def test_a_variant_with_no_route_left_stays_with_its_reason():
    basis, read_out = _basis()
    out = flow.variants(UJI02, read_out, 1, basis=basis, lister=_lister(("Plate",)),
                        recipe_fn=lambda *a: None)
    row = out["variants"][0]
    assert row["ok"] is False and row["rung"] == "failed" and row["error"]


def test_a_variant_of_a_sentence_with_no_material_is_not_given_steel():
    request = "bracket 80 x 50 x 6 mm, CNC"
    read_out = flow.read(request, None)
    research_out = flow.research(request, read_out, searcher=_search)
    calc = flow.calculate(read_out, research_out)
    basis = flow.design_basis(read_out, research_out, calc, flow.concept(read_out))
    out = flow.variants(request, read_out, 1, lister=_lister(("Plate",)), basis=basis, recipe_fn=_plate)
    cad = out["variants"][0]["cad"] or {}
    assert cad.get("material") == "" and cad.get("material_unknown") is True
    assert "steel" not in str(cad.get("material") or "").lower()


# ------------------------------------------------------------------ end to end
def test_run_sends_the_basis_and_reports_each_variants_rung(monkeypatch):
    import cad_router

    monkeypatch.setattr(cad_router, "concepts_for",
                        lambda message, count, provider=None, basis_text=None: _concepts()[:count])
    res = flow.run(UJI02, searcher=_search, recipe_fn=_plate)
    assert res["basis"]["numbers"] and res["basis"]["prompt"]
    assert res["stages"][-1]["state"] == "waiting"
    assert res["rungs"]["features"] == 5
    assert all(c["rung"] == "features" for c in res["concepts"])
    assert "Design basis:" in res["answer"] and "(features)" in res["answer"]
