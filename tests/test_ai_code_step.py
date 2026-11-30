"""Rule 5: an AI code step is recorded as the feature IDRIS does not have yet.

A part built from features records nothing. A part the feature rung could not make, and that the code rung built,
carries one record: the shape it stands for, why no feature makes it, and the first real lines of the code as the
example the future feature has to accept.
"""
import ai_code_steps
import cad_fallback
import design_ladder


def _code_ok(*a, **k):
    return {"ok": True, "cad": {"title": "x", "code": ("// step: base\nconst body = makeBox([0,0,0],[100,60,8]);\n"
                                                       "// step: channel\nteardrop(body);"),
                                "params": []},
            "answer": "code", "read_by": "test"}


def _bracket(**over):
    spec = {"id": "bracket", "name": "Mounting bracket", "kind": "functional", "material": "steel",
            "shape_class": "prismatic",
            "numbers": [{"k": "length_mm", "value": 100, "unit": "mm", "source": "you"},
                        {"k": "width_mm", "value": 60, "unit": "mm", "source": "you"},
                        {"k": "thickness_mm", "value": 8, "unit": "mm", "source": "you"}],
            "holes": [{"d_mm": 8, "x_mm": -38, "y_mm": -18}, {"d_mm": 8, "x_mm": 38, "y_mm": -18}]}
    spec.update(over)
    return spec


# ------------------------------------------------------------------ the shape a step stands for
def test_the_shape_is_read_from_the_words_or_the_shape_class():
    assert ai_code_steps.shape_of("a manifold with an internal teardrop channel")["shape"] == \
        "internal teardrop channel"
    assert ai_code_steps.shape_of("double curved fairing for the nose")["shape"] == "organic surface"
    assert ai_code_steps.shape_of("spring steel coil")["shape"] == "swept or helical form"
    got = ai_code_steps.shape_of("a plain fixture", "frame")
    assert got["shape"] == "frame" and "feature rung" in got["why"]


def test_a_record_names_the_shape_why_and_an_example_of_the_geometry():
    rec = ai_code_steps.record("moldboard for a plow", {"code": "// step: base\nconst a = curve();\nconst b = sweep(a);",
                                                        "shape_class": "freeform"})
    assert rec["type"] == "ai_code_step" and rec["shape"] == "organic surface"
    assert rec["code_lines"] == 2 and rec["example"] == ["const a = curve();", "const b = sweep(a);"]
    assert rec["note"].startswith("recorded as a feature IDRIS does not have yet")


# ------------------------------------------------------------------ the ladder records it, features do not
def test_a_part_built_from_features_records_no_ai_code_step():
    r = design_ladder.design("mounting bracket 100x60x8 with two M8 holes", {"part_spec": _bracket()},
                             code_fn=_code_ok)
    assert r["rung"] == "features" and "ai_code_step" not in r
    assert "ai_code_step" not in (r["cad"] or {})


def test_a_freeform_part_built_by_code_records_the_step_in_the_same_tree():
    spec = _bracket(shape_class="freeform", name="Moldboard")
    r = design_ladder.design("curved moldboard", {"part_spec": spec}, code_fn=_code_ok)
    assert r["rung"] == "code"
    step = r["ai_code_step"]
    assert step["shape"] == "organic surface" and step["why"]
    assert r["cad"]["ai_code_step"] == step, "the step is in the tree the Studio edits"
    assert all(not line.startswith("//") for line in step["example"])


def test_the_chat_path_records_a_code_part_too():
    out = cad_fallback.design("a jaw with an internal channel", generate_fn=_code_ok)
    assert out["ok"] and out["cad"]["code"]
    assert out["ai_code_step"]["shape"] == "internal teardrop channel"
    assert out["cad"]["ai_code_step"] == out["ai_code_step"]


def test_records_collects_one_per_part():
    a = {"ai_code_step": {"id": "ai_code_step", "shape": "organic surface"}}
    assert ai_code_steps.records([a, {"rung": "features"}, None]) == [a["ai_code_step"]]
