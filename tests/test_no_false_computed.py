"""Bagian 2 (4 Dec 2026): a computed number is computed from named givens, or it is not shown at all.

The 4 Dec nozzle job reported `envelope_volume = 189 cm3 · computed · V = x*y*z from the given envelope sizes`.
189 cm3 is 30 x 90 x 70: throat x exit x inlet, three numbers that have nothing to do with an envelope. Rule 3 and
the first priority (a number must be true) forbid a value like that. These tests pin the envelope rule, the nozzle
numbers that the givens really support, and the rule that a formula may not rest on `size_n`.
"""
import design_flow as flow
import design_rules as R

BRIEF = ("Design a rocket nozzle for a LEAP 71 style test: inlet diameter 70 mm, convergent angle 30 degrees, "
         "throat diameter 30 mm, exit diameter 90 mm, wall 1.5 mm, area ratio 9, flange 110 mm x 8 mm, "
         "laser powder bed fusion in Inconel 718.")

NOZZLE = {
    "request": BRIEF,
    "sizes": [],
    "parameters": [
        {"k": "inlet_d", "value": 70.0, "unit": "mm", "quote": "inlet diameter 70 mm"},
        {"k": "convergent_half_angle", "value": 30.0, "unit": "deg", "quote": "convergent angle 30 degrees"},
        {"k": "throat_d", "value": 30.0, "unit": "mm", "quote": "throat diameter 30 mm"},
        {"k": "exit_d", "value": 90.0, "unit": "mm", "quote": "exit diameter 90 mm"},
        {"k": "wall_t", "value": 1.5, "unit": "mm", "quote": "wall 1.5 mm"},
        {"k": "area_ratio", "value": 9.0, "unit": "ratio", "quote": "area ratio 9"},
    ],
}


def _numbers(read_out, research=None):
    calc = flow.calculate(read_out, research)
    return {n["k"]: n for n in calc["numbers"] if n.get("k")}, calc


def test_the_nozzle_never_reports_an_envelope_volume():
    got, calc = _numbers(NOZZLE)
    assert "envelope_volume" not in got, "throat x exit x inlet is not an envelope"
    assert R.unlabelled(calc["numbers"]) == []


def test_the_nozzle_numbers_that_the_givens_really_support():
    got, _ = _numbers(NOZZLE)
    assert got["area_ratio_computed"]["value"] == 9.0 and got["area_ratio_computed"]["agrees"] is True
    assert got["bell_length"]["value"] == round(0.8 * (45 - 15) / 0.2679491924311227, 2)   # Rao 80% at 15 deg
    assert got["convergent_length"]["value"] == round((35 - 15) / 0.5773502691896257, 2)
    import math
    assert abs(got["bell_length"]["value"] - 0.8 * (45 - 15) / math.tan(math.radians(15))) < 0.01
    for k in ("area_ratio_computed", "bell_length", "convergent_length"):
        assert got[k]["label"] == R.COMPUTED and got[k]["standard"] and got[k]["from"]


def test_an_area_ratio_that_does_not_match_the_brief_shows_the_difference():
    read_out = {**NOZZLE, "parameters": [p for p in NOZZLE["parameters"] if p["k"] != "area_ratio"]
                + [{"k": "area_ratio", "value": 8.0, "unit": "ratio", "quote": "area ratio 8"}]}
    read_out["request"] = BRIEF.replace("area ratio 9", "area ratio 8")
    got, _ = _numbers(read_out)
    assert got["area_ratio_computed"]["given"] == 8.0
    assert got["area_ratio_computed"]["difference"] == 1.0 and got["area_ratio_computed"]["agrees"] is False


def test_an_envelope_is_computed_only_when_the_brief_states_one_with_named_sides():
    stated = {"request": "Design an enclosure, envelope 200 x 120 x 80 mm, aluminium, sheet metal",
              "sizes": [], "parameters": [
                  {"k": "length_mm", "value": 200.0, "quote": "200 x 120 x 80 mm"},
                  {"k": "width_mm", "value": 120.0, "quote": "200 x 120 x 80 mm"},
                  {"k": "height_mm", "value": 80.0, "quote": "200 x 120 x 80 mm"}]}
    got, _ = _numbers(stated)
    assert got["envelope_volume"]["value"] == 1920.0 and got["envelope_volume"]["from"] == [
        "length_mm", "width_mm", "height_mm"]


def test_three_sizes_without_the_word_envelope_compute_no_volume():
    got, _ = _numbers({"request": "bracket 120 x 80 x 6 mm aluminium, CNC", "sizes": [
        {"k": "size_1", "value": 120.0, "text": "120 mm"}, {"k": "size_2", "value": 80.0, "text": "80 mm"},
        {"k": "size_3", "value": 6.0, "text": "6 mm"}], "parameters": []})
    assert "envelope_volume" not in got


def test_an_envelope_of_unnamed_numbers_is_refused():
    got, _ = _numbers({"request": "bracket, envelope 120 x 80 x 60 mm", "sizes": [
        {"k": "size_1", "value": 120.0, "text": "120 mm"}, {"k": "size_2", "value": 80.0, "text": "80 mm"},
        {"k": "size_3", "value": 60.0, "text": "60 mm"}], "parameters": []})
    assert "envelope_volume" not in got, "an envelope whose sides nobody named cannot be computed"


def test_a_computed_number_whose_inputs_are_size_n_is_unlabelled():
    bad = [{"k": "envelope_volume", "value": 189.0, "label": R.COMPUTED, "unit": "cm3",
            "standard": "V = x*y*z from the given envelope sizes", "from": ["size_1", "size_2", "size_3"]}]
    assert R.unlabelled(bad) and "named parameters" in R.unlabelled(bad)[0]["reason"]
    good = [{"k": "envelope_volume", "value": 189.0, "label": R.COMPUTED, "unit": "cm3",
             "standard": "V = x*y*z", "from": ["length_mm", "width_mm", "height_mm"]}]
    assert R.unlabelled(good) == []


def test_the_design_basis_carries_the_formula_and_the_inputs():
    calc = flow.calculate(NOZZLE, None)
    basis = flow.design_basis({**NOZZLE, "material": None, "process": None}, {}, calc, {})
    rows = {n["k"]: n for n in basis["numbers"]}
    assert rows["bell_length"]["source"].startswith("Rao (1958)")
    assert "area_ratio" not in rows["bell_length"], "a computed number does not borrow the brief's matching value"
