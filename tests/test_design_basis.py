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


# ------------------------------------------------------------------ the contract since rule A (PR #72)
# These tests were written when `flow.variants()` built every variant itself. Since rule A, `variants()` draws
# previews and nothing else ("nothing is built until you pick one"), and `POST /design/job/<id>/build` builds the
# picked variant through `flow.build_variant`, which runs the same ladder. The claims are unchanged - a refused
# recipe never reports the feature rung, a concept's shape gets its template when the sizes fit, a named internal
# channel is hybrid with exactly one code step - only the call moved to the builder, where a variant is made now.


def _build(row, basis, read_out, request=UJI02, **kw):
    """Build one preview into a variant, the way the job does when the engineer picks it (rule 10)."""
    return flow.build_variant(row, basis, read_out, request, **kw)


def test_a_variant_whose_recipe_is_refused_never_reports_the_feature_rung():
    basis, read_out = _basis()
    rows = flow.variants(UJI02, read_out, 1, lister=_lister(("Plate",)), basis=basis)["variants"]
    built = _build(rows[0], basis, read_out, recipe_fn=_recipe_with_an_unlabelled_number, code_fn=_code)
    assert built["rung"] == "code", built["rung"]


# ------------------------------------------------------------------ hole 2: the ladder, not whole-part code
def test_five_variants_are_built_by_the_feature_rung_with_an_editable_tree():
    basis, read_out = _basis()
    rows = flow.variants(UJI02, read_out, 5, lister=_lister(), basis=basis)["variants"]
    built = [_build(r, basis, read_out, recipe_fn=_plate) for r in rows]
    assert all(b["ok"] for b in built), [b["error"] for b in built]
    assert [b["rung"] for b in built] == ["features"] * 5
    for b in built:
        tree = (b["cad"] or {}).get("feature_tree") or []
        assert tree and all(s.get("type") for s in tree), "every variant has an editable feature tree"
        assert not (b["cad"] or {}).get("code"), "no variant is a whole part written as AI code"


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
    rows = flow.variants(request, read_out, 1, basis=basis, lister=one)["variants"]
    built = _build(rows[0], basis, read_out, request=request)
    cad = built["cad"] or {}
    assert built["rung"] == "features", built["error"]
    assert cad.get("feature_template") == "channel", cad.get("feature_template")
    # the review's Uji 02 sizes do NOT make a channel (30 mm thick in a 50 mm width): the safe base is used
    basis02, read02 = _basis()
    rows02 = flow.variants(UJI02, read02, 1, basis=basis02, lister=one)["variants"]
    built02 = _build(rows02[0], basis02, read02)
    assert (built02["cad"] or {}).get("feature_template") == "plate"


def test_a_variant_that_names_an_internal_channel_is_hybrid_with_exactly_one_code_step():
    # the second concept's idea carries the shape no feature makes; the fixture recipe still builds the rest
    basis, read_out = _basis()
    out = flow.variants(UJI02, read_out, 2, basis=basis,
                        lister=lambda m, c, p=None, basis_text=None: [
                            {"name": "Plate", "idea": "a flat plate with four holes"},
                            {"name": "Channelled", "idea": "an internal teardrop cooling channel"}][:c])
    rows = [_build(r, basis, read_out, recipe_fn=_plate,
                   step_writer=lambda shape, message, spec: "body = body.cut(c);\nreturn { body };")
            for r in out["variants"]]
    assert [r["rung"] for r in rows] == ["features", "hybrid"], [r["rung"] for r in rows]
    step = rows[1]["ai_code_step"]
    assert step and step.get("shape") == "internal teardrop channel" and step.get("state") == "running"
    ops = [s.get("op") or s.get("type") for s in rows[1]["cad"]["feature_tree"]]
    assert ops.count("ai_code_step") == 1 and ops[-1] == "ai_code_step"


def test_the_code_rung_is_used_only_when_the_feature_recipe_fails():
    basis, read_out = _basis()
    out = flow.variants(UJI02, read_out, 2, basis=basis, lister=_lister(("Plate", "Other")))
    built = [_build(r, basis, read_out,
                    recipe_fn=lambda spec, numbers, cls, concept:
                    None if concept["name"] == "Other" else _plate(spec, numbers, cls, concept),
                    code_fn=_code) for r in out["variants"]]
    assert [r["rung"] for r in built] == ["features", "code"]


def test_a_variant_with_no_route_left_stays_with_its_reason():
    basis, read_out = _basis()
    rows = flow.variants(UJI02, read_out, 1, basis=basis, lister=_lister(("Plate",)))["variants"]
    built = _build(rows[0], basis, read_out, recipe_fn=lambda *a: None)
    assert built["ok"] is False and built["rung"] == "failed" and built["error"]


def test_a_variant_of_a_sentence_with_no_material_is_not_given_steel():
    request = "bracket 80 x 50 x 6 mm, CNC"
    read_out = flow.read(request, None)
    research_out = flow.research(request, read_out, searcher=_search)
    calc = flow.calculate(read_out, research_out)
    basis = flow.design_basis(read_out, research_out, calc, flow.concept(read_out))
    rows = flow.variants(request, read_out, 1, lister=_lister(("Plate",)), basis=basis)["variants"]
    built = _build(rows[0], basis, read_out, request=request, recipe_fn=_plate)
    cad = built["cad"] or {}
    assert cad.get("material") == "" and cad.get("material_unknown") is True
    assert "steel" not in str(cad.get("material") or "").lower()

# ------------------------------------------------------------------ end to end
def test_run_draws_previews_from_the_basis_and_builds_nothing(monkeypatch):
    import cad_router

    monkeypatch.setattr(cad_router, "concepts_for",
                        lambda message, count, provider=None, basis_text=None: _concepts()[:count])
    res = flow.run(UJI02, searcher=_search, recipe_fn=_plate)
    assert res["basis"]["numbers"] and res["basis"]["prompt"]
    assert res["stages"][-1]["state"] == "waiting"
    assert res["built"] == 0                                 # rule 10: a preview is not a built variant
    assert len(res["concepts"]) == 5 and all(c.get("preview") is not None for c in res["concepts"])
    assert (res.get("rungs") or {}) == {}                    # no rung is claimed before a variant is built
    assert res["previews"] >= 1
    assert "nothing is built until you pick one" in str(res.get("variants_answer")).lower()
    built = [flow.build_variant(c, res["basis"], res["read"], UJI02, recipe_fn=_plate)
             for c in res["concepts"]]
    assert all(b["rung"] == "features" for b in built)       # picking one builds the whole tree
