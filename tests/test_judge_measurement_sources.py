"""The judge's measured sizes, from the live run of 7 Dec 2026 (the round that ended `not_finished`).

Three things the kernel measured but the judge could not read:

  * the worker answers `faces: {cylinders, bolt_circles, ...}` while `contract_check` reads the flat keys - the
    adapter (`cad_worker_client._flat`) now lifts them, and this file pins the judge's own side of it;
  * a flange's shape row states no diameter of its own (the Ø is a dimension item), and formatting that `None`
    raised TypeError, which left the row `not_checked` for ever;
  * "Ø95 circle" is the holes' bolt circle, and "8 x M6 holes" is a feature whose size sits in another item.

Nothing here bends an expectation: each test is the number a real measurement carries.
"""
from __future__ import annotations

import contract_check
import recipe_from_claude as rfc


def cylinder(d, kind="hole", center=(0, 0, 4), axis="z", length=8):
    return {"diameter": d, "kind": kind, "center": list(center), "axis": axis, "length": length}


def measured(**kw):
    out = {"bounds": [[-55, -55, 0], [55, 55, 8]], "volume": 73836.98, "area": 22550.85,
           "planes": [{"normal": [0, 0, 1], "area": 9500.0}, {"normal": [0, 0, -1], "area": 9500.0}],
           "cylinders": [cylinder(110, "convex", (0, 0, 4), "z", 8)],
           "bolt_circles": [], "removed": [], "sections": {}, "holes": [], "angles": []}
    out.update(kw)
    return out


def items(*rows):
    return {"state": "locked", "items": [dict(r) for r in rows]}


def test_a_bolt_circle_pcd_is_a_size_the_part_really_has():
    m = measured(bolt_circles=[{"count": 8, "diameter": 6.6, "pcd": 95, "center": [0, 0], "spacing_deg": 45}])
    contract = items({"id": "d1", "kind": "dimension", "quote": "Ø95 circle", "value": 95, "value_mm": 95,
                      "target": "bolt circle"})
    got = contract_check.check(contract, m, {})["items"][0]
    assert got["state"] == "pass", got
    assert "PCD" in got["how"] and got["observed"]["value"] == 95
    # and it is not a pass for a PCD the holes do not sit on
    contract["items"][0]["value_mm"] = 105
    got = contract_check.check(contract, m, {})["items"][0]
    assert got["state"] == "fail", got


def test_a_feature_that_names_holes_with_no_size_of_its_own_is_measured_by_them():
    m = measured(cylinders=[cylinder(110, "convex"), cylinder(6.6), cylinder(6.6)])
    contract = items({"id": "f1", "kind": "feature", "quote": "8 x M6 clearance holes", "target": "holes"})
    got = contract_check.check(contract, m, {})["items"][0]
    assert got["state"] == "pass", got
    assert got["observed"]["count"] == 2 and got["observed"]["diameters"] == [6.6]
    # a part with no hole at all does not pass that row
    empty = measured()
    got = contract_check.check(contract, empty, {})["items"][0]
    assert got["state"] == "not_checked", got


def test_a_flange_shape_with_no_diameter_of_its_own_uses_the_part_s_own_box():
    m = measured(cylinders=[cylinder(110, "convex"), cylinder(6.6)])
    contract = items({"id": "s1", "kind": "shape", "quote": "flange", "target": "flange"})
    got = contract_check.check(contract, m, {})["items"][0]
    assert got["state"] == "pass", got
    assert got["observed"]["diameter"] == 110 and got["observed"]["from"] == "largest bbox side"
    # a part whose box is 110 mm but which has no round face that wide is not a flange
    square = measured(cylinders=[cylinder(6.6)])
    got = contract_check.check(contract, square, {})["items"][0]
    assert got["state"] == "fail", got
    assert "110" in got["reason"]


def test_a_stated_flange_diameter_still_has_to_be_measured():
    m = measured(cylinders=[cylinder(110, "convex")])
    contract = items({"id": "s1", "kind": "shape", "quote": "flange disc", "value": "Ø105", "value_mm": 105,
                      "target": "flange"})
    got = contract_check.check(contract, m, {})["items"][0]
    assert got["state"] == "fail" and "Ø105" in got["reason"], got


def test_the_contract_s_own_material_and_process_words_fill_an_empty_recipe():
    contract = {"items": [
        {"id": "m1", "kind": "material", "quote": "stainless steel", "value": "stainless steel",
         "resolved": {"family": "stainless steel"}},
        {"id": "p1", "kind": "process", "quote": "CNC", "value": "CNC"},
    ]}
    recipe = rfc.with_contract_words({"steps": []}, contract)
    assert recipe["material"] == "stainless steel" and recipe["process"] == "CNC"
    # a recipe that states its own words keeps them
    own = rfc.with_contract_words({"material": "1.4301", "process": "cnc milling"}, contract)
    assert own["material"] == "1.4301" and own["process"] == "cnc milling"


def test_the_code_answer_has_to_name_the_contract_items_it_satisfies():
    contract = {"items": [{"id": "d1", "kind": "dimension", "quote": "80 mm", "value": 80, "value_mm": 80}]}
    answer = {"satisfies": [], "params": {"w": {"value": 80, "item": "d1"}},
              "code": "return R.makeBaseBox(params.w, 50, 3);", "why": "a datum the tree has not got"}
    got = rfc.validate_code(answer, contract)
    assert got["state"] == "rejected" and "d1" in got["unsatisfied"], got
    answer["satisfies"] = ["d1"]
    assert rfc.validate_code(answer, contract)["state"] == "ok"
