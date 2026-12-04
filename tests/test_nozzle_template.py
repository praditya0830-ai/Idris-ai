"""Bagian 3 (2 Dec 2026): a nozzle is a body of revolution, built from features, without AI.

The Manus test read a rocket nozzle as "Flange (the known-good template)" with sheet-metal sizes (bend radius,
k-factor). Two causes: `part_spec` had no revolved class of its own, and `feature_recipe.template_for` offered no
revolved body, so the flange/plate template filled it.

What is checked here:

  * the reading: a nozzle brief gets `shape_class: "revolve"` and `template: "nozzle"`, never sheet metal;
  * the template builds from features with no provider at all (no key is configured in this test);
  * the given sizes are the ones in the brief, measured on the profile the recipe hands the kernel : inlet 70,
    throat 30, exit 90, wall 1.5 mm, flange 110 x 8, 8 holes on a 95 mm PCD, each within 1 % (wall within 0.05 mm);
  * the bell length is computed from the Rao rule, labelled `computed`, with its formula and source;
  * the one shape the features cannot make (the helical cooling channel) is the named AI code step, and nothing
    else in the tree is code.
"""
import math

import ai_code_steps
import feature_recipe
import nozzle
import part_spec

UJI_A = ("Design a rocket nozzle for a LEAP 71 style test: inlet diameter 70 mm, convergent angle 30 degrees, "
         "throat diameter 30 mm, exit diameter 90 mm, wall 1.5 mm, flange 110 mm x 8 mm with 8 x M6 clearance "
         "holes on a 95 mm PCD, an internal helical cooling channel 2 x 2 mm, laser powder bed fusion in Inconel 718.")


def _spec():
    spec = part_spec.from_message(UJI_A)
    assert spec, "the nozzle brief was not read at all"
    return spec


# ------------------------------------------------------------------ the reading
def test_a_nozzle_is_a_body_of_revolution_not_sheet_metal():
    spec = _spec()
    assert spec["shape_class"] == "revolve" and spec["template"] == "nozzle"
    assert spec["sheet_features"] is None
    for sheet_key in ("bend_radius_mm", "k_factor"):
        assert sheet_key not in spec["dims"], f"a nozzle must carry no sheet-metal size ({sheet_key})"


def test_each_given_size_carries_its_label():
    labels = {n["k"]: n for n in _spec()["numbers"]}
    for k in ("inlet_d_mm", "throat_d_mm", "exit_d_mm", "wall_mm", "flange_d_mm", "flange_t_mm", "pcd_mm"):
        assert labels[k]["label"] == "given" and labels[k]["source"] == "you", k
    assert labels["bell_length_mm"]["label"] == "computed"
    assert "Rao" in labels["bell_length_mm"]["source"] and "0.8" in labels["bell_length_mm"]["source"]
    assert labels["convergent_length_mm"]["label"] == "computed"


def test_a_missing_wall_or_angle_is_assumed_with_its_source():
    text = ("Design a rocket nozzle: inlet diameter 70 mm, throat diameter 30 mm, exit diameter 90 mm, "
            "flange 110 mm x 8 mm, 8 x M6 holes on a 95 mm PCD.")
    spec = part_spec.from_message(text)
    labels = {n["k"]: n for n in spec["numbers"]}
    assert labels["wall_mm"]["label"] == "assumed" and "practice" in labels["wall_mm"]["source"]
    assert labels["convergent_angle_deg"]["label"] == "assumed"
    assert spec["assumed"] == ["wall_mm", "convergent_angle_deg"]


# ------------------------------------------------------------------ the template, without AI
def test_the_template_builds_the_recipe_with_no_provider_at_all(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    spec = _spec()
    rec = feature_recipe.template_for(spec["shape_class"], spec["dims"], spec["holes"], hint=spec["template"])
    assert rec and rec["template"] == "nozzle" and rec["origin"] == "template"
    ok, errs = feature_recipe.validate(rec, spec["dims"])
    assert ok, errs
    # the ladder's own rule: every number is a basis number or one the spec already carries (the hole pattern)
    import design_ladder
    ok, errs = design_ladder._recipe_ok(rec, spec["dims"], spec)
    assert ok, errs
    kinds = [s["type"] for s in rec["steps"]]
    assert kinds[:2] == ["sketch", "revolve"] and "push" in kinds
    assert kinds.count("hole") == 8
    assert not any(k in kinds for k in ("smbase", "smedge", "jog", "hem"))


# ------------------------------------------------------------------ the given sizes, within 1 %
def test_the_profile_measures_the_given_sizes_within_one_percent():
    spec = _spec()
    got = nozzle.check(spec["dims"], spec["holes"])
    assert got["ok"]

    def near(name, target, value, tol=0.01):
        assert value is not None, name
        assert abs(value - target) <= tol * target, f"{name}: {value} vs {target}"

    near("inlet", 70, got["inlet_d_mm"])
    near("throat", 30, got["throat_d_mm"])
    near("exit", 90, got["exit_d_mm"])
    near("wall", 1.5, got["wall_mm"], tol=0.05 / 1.5)       # +-0.05 mm
    assert got["max_wall_error_mm"] <= 0.05
    near("flange", 110, got["flange_d_mm"])
    near("flange thickness", 8, got["flange_t_mm"])
    near("PCD", 95, got["pcd_mm"])
    near("hole diameter", 6.6, got["hole_d_mm"], tol=0.01)  # ISO 273 medium for M6
    assert got["holes"] == 8
    assert got["steps"][2:4] == ["sketch", "push"] and got["steps"][4] == "hole"


def test_the_holes_sit_on_the_bolt_circle():
    spec = _spec()
    radii = {(h["x_mm"] ** 2 + h["y_mm"] ** 2) ** 0.5 for h in spec["holes"]}
    assert len(spec["holes"]) == 8
    assert all(abs(r - 47.5) < 1e-9 for r in radii), radii
    angles = sorted(round(math.degrees(math.atan2(h["y_mm"], h["x_mm"])) % 360, 6) for h in spec["holes"])
    assert angles == sorted(round(45.0 * i, 6) for i in range(8))


def test_the_bell_length_is_computed_from_the_rao_rule_and_sourced():
    spec = _spec()
    dims = spec["dims"]
    expected = 0.8 * (90 / 2 - 30 / 2) / math.tan(math.radians(15))
    assert abs(dims["bell_length_mm"] - expected) < 1e-9
    row = next(n for n in spec["numbers"] if n["k"] == "bell_length_mm")
    assert "Rao" in row["source"] and row["label"] == "computed"
    assert abs(dims["total_length_mm"] - (dims["convergent_length_mm"] + dims["bell_length_mm"])) < 1e-9
    assert 0 < dims["divergent_exit_angle_deg"] < 30      # computed from the parabola, not chosen


# ------------------------------------------------------------------ the one code step
def test_the_cooling_channel_is_the_one_named_ai_code_step():
    assert ai_code_steps.shape_of(UJI_A)["shape"] == "internal helical cooling channel"
    assert ai_code_steps.missing_shapes(UJI_A) == ["internal helical cooling channel"]
