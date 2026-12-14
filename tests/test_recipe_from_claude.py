"""Part 2 (and 2b): a recipe is judged against the locked contract before it is built, and code is the fallback.

The contract comes from Part 1's fixtures, so these tests use the same brief numbers the contract tests do: an L
bracket with a 3 mm sheet, 60 x 40 legs, two M8 clearance holes at Ø9, and a 20 mm position.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import feature_gaps
import read_contract
import recipe_from_claude as rfc

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]


@pytest.fixture()
def contract():
    got = read_contract.build(BRIEF, ANSWER["items"], ANSWER["ignored"])
    assert got["state"] == "locked", got.get("errors")
    return got


def ids(contract, kind=None):
    return [i["id"] for i in contract["items"] if kind is None or i["kind"] == kind]


def hole_ids(contract):
    """The contract items that name a bolt. The recorded k1 read writes the M8 as a dimension, not a feature."""
    return [i["id"] for i in contract["items"] if i.get("bolt")]


def a_recipe(contract):
    """A recipe that satisfies every geometric item: an L profile, pushed to 3 mm, with two Ø9 holes."""
    geom = [i["id"] for i in rfc.geometric_items(contract)]
    return {"approach": "L profile extruded 3 mm, two clearance holes",
            "steps": [
                {"id": "s1", "type": "sketch", "satisfies": geom,
                 "p": {"plane": "XY", "points": [[0, 0], [40, 0], [40, 3], [3, 3], [3, 60], [0, 60]], "closed": True}},
                {"id": "s2", "type": "push", "satisfies": geom, "p": {"depth": 40}},
                {"id": "s3", "type": "hole", "satisfies": hole_ids(contract),
                 "p": {"d": 9.0, "at": [20, 45], "thru": True}},
            ],
            "assumed": [{"id": "a1", "kind": "dimension", "quote_or_name": "hole_at_y", "value": 45,
                         "unit": "mm", "why": "the brief places the holes from the top edge",
                         "source": "20 mm from the 60 mm top edge"}]}


def test_a_recipe_that_satisfies_every_item_is_ok(contract):
    got = rfc.validate(a_recipe(contract), contract)
    assert got["state"] == "ok", got
    assert got["unsatisfied"] == []


def test_an_item_no_step_satisfies_rejects_the_recipe(contract):
    recipe = a_recipe(contract)
    for step in recipe["steps"]:
        step["satisfies"] = [i for i in step["satisfies"] if i != "d2"]
    # d2 is M8, which the contract resolves to Ø9; the hole step must not carry that number either, or the size
    # would be answered by the parameter (which is what `by_param` accepts) and nothing would be missing.
    recipe["steps"][2]["p"]["d"] = 8.5
    got = rfc.validate(recipe, contract)
    assert got["state"] == "rejected"
    assert got["unsatisfied"] == ["d2"]
    assert "d2" in got["why"]


def test_a_satisfies_id_that_is_not_in_the_contract_is_rejected(contract):
    recipe = a_recipe(contract)
    recipe["steps"][0]["satisfies"].append("d99")
    got = rfc.validate(recipe, contract)
    assert got["state"] == "rejected"
    assert got["unknown_satisfies"][0]["id"] == "d99"


def test_a_feature_the_worker_lacks_is_named_not_swapped(contract):
    recipe = a_recipe(contract)
    recipe["steps"].append({"id": "s9", "type": "sweep", "satisfies": ["s1"], "p": {}})
    got = rfc.validate(recipe, contract)
    assert got["state"] == "unsupported"
    assert "operation sweep not supported by the server kernel" in got["why"]


def test_an_assumed_value_without_a_reason_is_rejected(contract):
    recipe = a_recipe(contract)
    recipe["assumed"] = [{"field": "hole_at_y", "value": 45, "label": "assumed"}]
    got = rfc.validate(recipe, contract)
    assert got["state"] == "rejected"
    assert "no reason" in got["why"]


def test_a_design_value_taken_from_the_process_minimum_is_rejected(contract):
    recipe = a_recipe(contract)
    recipe["assumed"] = [{"field": "wall_min", "value": 1.5, "why": "the process allows it",
                          "label": "assumed", "source": "process table"}]
    got = rfc.validate(recipe, contract)
    assert got["state"] == "rejected"
    assert "process minimum" in got["why"]


def test_the_code_path_needs_a_missing_feature_or_three_feature_limited_rounds():
    assert rfc.should_use_code({"state": "unsupported", "unsupported": [{"type": "sweep"}],
                                "why": "operation sweep not supported"})[0] is True
    assert rfc.should_use_code({"state": "rejected"}, failed_rounds=2, kinds=["feature_limit"])[0] is False
    yes, why = rfc.should_use_code({"state": "rejected"}, failed_rounds=3, kinds=["feature_limit"])
    assert yes and "3 recipe rounds" in why
    no, why = rfc.should_use_code({"state": "ok"}, failed_rounds=3, kinds=["misread_brief"])
    assert no is False and "fallback" in why


def test_a_code_answer_must_be_parametric_and_linked_to_the_contract(contract):
    answer = {"why": "no involute profile in the feature tree",
              "params": {"hole_d": {"value": 9.0, "item": hole_ids(contract)[0]}},
              "missing_features": [{"name": "involute gear tooth profile", "example": "20 teeth, module 2"}],
              "code": "return R.makeCylinder(params.hole_d / 2, 10);",
              "satisfies": ids(contract)}
    got = rfc.validate_code(answer, contract)
    assert got["state"] == "ok", got["errors"]
    assert got["label"] == "built from code, not a feature tree"
    assert got["params"] == ["hole_d"]


def test_a_code_answer_with_no_parameters_is_rejected(contract):
    got = rfc.validate_code({"code": "return R.makeBox(1, 1, 1);", "satisfies": ids(contract)}, contract)
    assert got["state"] == "rejected"
    assert any("named parameters" in e for e in got["errors"])


def test_a_parameter_the_code_never_uses_is_rejected(contract):
    got = rfc.validate_code({"code": "return R.makeBox(1, 1, 1);", "satisfies": ids(contract),
                             "params": {"hole_d": {"value": 9.0, "item": "f1"}}}, contract)
    assert got["state"] == "rejected"
    assert any("never uses" in e for e in got["errors"])


def test_code_that_reaches_for_the_network_or_a_file_is_rejected_before_the_sandbox(contract):
    for bad in ("const fs = require('fs'); return R.makeBox(1,1,1);",
                "import x from 'fs'; return R.makeBox(1,1,1);",
                "fetch('https://example.com'); return R.makeBox(1,1,1);"):
        got = rfc.validate_code({"code": bad, "satisfies": ids(contract),
                                 "params": {"hole_d": {"value": 9.0, "item": "f1"}}}, contract)
        assert got["state"] == "rejected", bad
        assert any("sandbox does not provide" in e for e in got["errors"])


def test_a_missing_feature_is_counted_in_the_studio_gap_document(tmp_path, monkeypatch):
    doc = tmp_path / "fitur-studio-yang-kurang.md"
    data = tmp_path / "fitur-studio-yang-kurang.json"
    monkeypatch.setattr(feature_gaps, "DOC", doc)
    monkeypatch.setattr(feature_gaps, "DATA", data)
    first = feature_gaps.record_answer({"missing_features": [
        {"name": "involute gear tooth profile", "example": "20 teeth, module 2"}]}, part="S1 gear", today="2026-12-06")
    second = feature_gaps.record("involute gear tooth profile", example="module 3, 40 teeth", part="S2 gear",
                                today="2026-12-06")
    assert first[0]["count"] == 1 and second["count"] == 2
    text = doc.read_text(encoding="utf-8")
    assert "| involute gear tooth profile | 2 |" in text
    assert "20 teeth, module 2" in text
    # a second write does not duplicate the table
    feature_gaps.render()
    assert doc.read_text(encoding="utf-8").count("gap-table:begin") == 1
