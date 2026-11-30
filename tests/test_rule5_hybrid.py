"""Rule 5, in full (review item D): a part is built from CAD features, and only a shape no feature can make becomes
one named AI code step in the same feature tree.

PR #52 recorded a whole part that went to code. These tests hold the rest of the rule: the plate, holes and fillets
stay features, exactly one step is code, that step is editable with the rest, and when the code for it cannot be
written the tree says so instead of pretending the shape exists.
"""
import ai_code_steps
import cad_codegen
import design_ladder
import feature_recipe

NUMS = {"length_mm": 120, "width_mm": 80, "thickness_mm": 6, "flange_mm": 40}


def _spec():
    return {"name": "Bracket", "kind": "functional", "material": "aluminium",
            "numbers": [{"k": "length_mm", "value": 120, "unit": "mm", "source": "you"},
                        {"k": "width_mm", "value": 80, "unit": "mm", "source": "you"},
                        {"k": "thickness_mm", "value": 6, "unit": "mm", "source": "you"},
                        {"k": "flange_mm", "value": 40, "unit": "mm", "source": "you"}]}


def _recipe():
    rec = feature_recipe.template_for("prismatic", NUMS)
    assert rec and feature_recipe.validate(rec, NUMS)[0]
    return rec


def _write(shape, message, spec):
    return "body = body.cut(teardropChannel(body));\nreturn { body };"


# ------------------------------------------------------------------ the shape list
def test_only_the_named_shape_that_has_no_feature_is_listed():
    assert ai_code_steps.missing_shapes("bracket with an internal teardrop cooling channel") == \
        ["internal teardrop channel"]
    assert ai_code_steps.missing_shapes("organic saddle surface") == ["organic surface"]
    assert ai_code_steps.missing_shapes("bracket 120 x 80 x 6 mm, four M8 holes") == []


# ------------------------------------------------------------------ the hybrid tree
def test_the_base_stays_features_and_one_step_is_code():
    out = design_ladder.design("bracket 120 x 80 x 6 mm with an internal teardrop cooling channel",
                               {"part_spec": _spec()}, recipe_fn=lambda s, n, c: _recipe(),
                               step_writer=_write)
    tree = out["cad"]["feature_tree"]
    ops = [s.get("op") or s.get("type") for s in tree]
    assert ops.count("ai_code_step") == 1, ops
    assert ops[-1] == "ai_code_step", "the code step sits in the same tree, after the features"
    assert out["cad"]["feature_count"] == len(tree) - 1
    assert all(o in ("sketch", "push", "hole", "fillet") for o in ops[:-1]), ops
    assert out["ai_code_step"]["shape"] == "internal teardrop channel"
    assert out["ai_code_step"]["state"] == "running"


def test_the_code_step_is_editable_with_the_rest_and_keeps_its_why():
    out = design_ladder.design("bracket 120 x 80 x 6 mm with an internal teardrop cooling channel",
                               {"part_spec": _spec()}, recipe_fn=lambda s, n, c: _recipe(),
                               step_writer=_write)
    step = out["ai_code_step"]
    assert "same feature tree" in step["editable"]
    assert "no CAD feature" in step["why"]
    assert out["cad"]["ai_code_step"]["code"] == _write(None, None, None)


def test_a_part_with_no_shapeless_feature_gets_no_code_step():
    out = design_ladder.design("bracket 120 x 80 x 6 mm, four M8 holes",
                               {"part_spec": _spec()}, recipe_fn=lambda s, n, c: _recipe(),
                               step_writer=_write)
    assert "ai_code_step" not in out and "hybrid" not in out
    assert all((s.get("op") or s.get("type")) != "ai_code_step" for s in out["cad"]["feature_tree"])


def test_without_code_for_the_shape_the_tree_says_what_is_missing():
    out = design_ladder.design("bracket 120 x 80 x 6 mm with an internal teardrop cooling channel",
                               {"part_spec": _spec()}, recipe_fn=lambda s, n, c: _recipe(),
                               step_writer=lambda shape, msg, spec: None)
    step = out["ai_code_step"]
    assert step["state"] == "needs_input" and step["missing"]
    assert "not drawn yet" in out["answer"]
    assert out["cad"]["feature_tree"][-1]["state"] == "needs_input"


def test_code_refused_by_the_static_check_is_unavailable_not_in_the_tree():
    out = design_ladder.design("bracket 120 x 80 x 6 mm with an internal teardrop cooling channel",
                               {"part_spec": _spec()}, recipe_fn=lambda s, n, c: _recipe(),
                               step_writer=lambda shape, msg, spec: "import fs from 'fs';")
    step = out["ai_code_step"]
    assert step["state"] == "unavailable" and step["reason"]


def test_a_whole_part_that_needs_code_is_still_recorded_once():
    """The #52 path stays: when the feature rung fails completely, the part is one code step, not two."""
    def code_fn(msg, ctx, prov, deadline=None):
        return {"ok": True, "cad": {"title": "saddle", "code": "return { body };", "shape_class": "freeform"}}

    out = design_ladder.design("organic saddle surface", {"part_spec": _spec()}, code_fn=code_fn)
    assert out["rung"] == "code" and out["ai_code_step"]["type"] == "ai_code_step"
    assert ai_code_steps.records([out]) and ai_code_steps.in_tree(out["cad"]) == []


# ------------------------------------------------------------------ the static check is the real one
def test_the_refused_code_is_refused_by_the_engine_s_own_checker():
    assert cad_codegen.check_code("import fs from 'fs';")
    assert not cad_codegen.check_code("body = body.cut(teardropChannel(body));\nreturn { body };")
