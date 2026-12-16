"""L3 of 15 Dec 2026: assumed thickness/radius is tried at the ends of its range by rebuilding.

Only a thin pass/fail row (within 20% of the tolerance boundary) makes a row probe; each assumed row is probed at
most twice. A verdict that moves is `needs_input`; a verdict that holds keeps the assumption and records the range.
"""
from __future__ import annotations

import json

import design_pipeline

BRIEF = "bikin pelat baja panjang 10 mm dengan tebal yang dipilih resep"
ANSWER = {"items": [{"id": "d1", "kind": "dimension", "quote": "panjang 10 mm", "value": 10,
                     "unit": "mm", "target": "length", "note": ""}], "ignored": []}


def _recipe(assumed_extra=None):
    assumed = [{"id": "a1", "kind": "dimension", "quote_or_name": "tebal pelat", "value": 3,
                "unit": "mm", "why": "stock plate", "source": "chosen"}]
    if assumed_extra:
        assumed += assumed_extra
    return {"approach": "plate", "steps": [
        {"id": "s1", "type": "sketch", "satisfies": ["d1"],
         "p": {"points": [[0, 0], [10, 0], [10, 3], [0, 3]], "closed": True}},
        {"id": "s2", "type": "push", "satisfies": ["d1"], "p": {"depth": 3}},
    ], "assumed": assumed}


def _run(build):
    return design_pipeline.run(BRIEF, ask_read=lambda system, user: json.dumps(ANSWER),
                               ask_recipe=lambda payload: _recipe(), build=build, rounds=1)


def test_a_thin_pass_row_that_flips_at_a_plate_size_end_asks_needs_input():
    calls = []

    def build(steps, sections=None, render=None):
        calls.append(steps)
        depth = steps[1]["p"]["depth"]
        x = 9.75 if depth == 3 else 9.0      # base passes at 9.75 vs 10 (0.25 mm of 0.3 mm); end fails
        return {"bounds": [[0, 0, 0], [x, 20, depth]], "planes": [], "angles": [],
                "cylinders": [], "removed": [], "png": {}}

    got = _run(build)
    assert got["state"] == "needs_input", got.get("error")
    assert got["result"]["verdict"] == "needs_input"
    row = next(r for r in got["result"]["items"] if r["id"] == "a1")
    assert row["state"] == "needs_input" and row["question"]
    assert "tebal" in row["question"].lower() or "thickness" in row["question"].lower()
    assert "a1" in row["question"] and "2" in row["question"] and "4" in row["question"]
    sens = row["sensitivity"]
    assert sens["parameter"] == "thickness" and sens["range"] == [2.0, 4.0] and sens["flips"] is True
    assert got["recipe"]["sensitivity"][0]["range"] == [2.0, 4.0]
    assert len(calls) <= 3, "one base build and at most two probes per assumed row"


def test_a_thickness_far_from_the_boundary_is_kept_with_its_range_recorded():
    calls = []

    def build(steps, sections=None, render=None):
        calls.append(steps)
        depth = steps[1]["p"]["depth"]
        return {"bounds": [[0, 0, 0], [10, 20, depth]], "planes": [], "angles": [],
                "cylinders": [], "removed": [], "png": {}}

    got = _run(build)
    assert got["state"] == "done", got.get("error")
    row = next(r for r in got["result"]["items"] if r["id"] == "a1")
    sens = row["sensitivity"]
    assert sens["range"] == [2.0, 4.0] and sens["probed"] is False
    assert got["recipe"]["assumed"][0]["sensitivity"]["range"] == [2.0, 4.0]
    assert len(calls) == 1, "a far row is not probed"


def test_radius_range_is_half_and_one_and_a_half_times_the_assumed_value():
    recipe = _recipe([{"id": "a2", "kind": "dimension", "quote_or_name": "radius sudut", "value": 4,
                       "unit": "mm", "why": "chosen fillet", "source": "chosen"}])

    def build(steps, sections=None, render=None):
        return {"bounds": [[0, 0, 0], [10, 20, 3]], "planes": [], "angles": [],
                "cylinders": [{"diameter": 4, "kind": "hole"}], "removed": [], "png": {}}

    got = design_pipeline.run(BRIEF, ask_read=lambda system, user: json.dumps(ANSWER),
                              ask_recipe=lambda payload: recipe, build=build, rounds=1)
    assert got["state"] == "done", got.get("error")
    a2 = next(e for e in got["recipe"]["sensitivity"] if e["row"] == "a2")
    assert a2["parameter"] == "radius" and a2["range"] == [2.0, 6.0]
