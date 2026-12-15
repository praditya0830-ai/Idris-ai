"""S3-3 of 15 Dec 2026: the brain loop feeds on sanity rows and never edits a given number."""
from __future__ import annotations

import copy
import json
import pathlib

import design_pipeline
import read_contract

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "gate_recipes" / "k1.json"
K1 = json.loads(FIX.read_text(encoding="utf-8"))


def _plane(n, area, c=(0, 0, 0)):
    return {"normal": list(n), "area": area, "center": list(c)}


K1_L = {
    "bounds": [[0, 0, 0], [40, 60, 40]],
    "planes": [_plane((0, 0, -1), 291, (20, 30, 0)), _plane((0, 0, 1), 291, (20, 30, 40)),
               _plane((0, -1, 0), 1600, (20, 0, 20)), _plane((0, 1, 0), 120, (20, 3, 20)),
               _plane((-1, 0, 0), 2400, (0, 30, 20)), _plane((1, 0, 0), 120, (40, 1.5, 20)),
               _plane((0, 1, 0), 2280, (1.5, 60, 20))],
    "angles": [{"a": 2, "b": 4, "angle_deg": 90}, {"a": 0, "b": 2, "angle_deg": 90}],
    "cylinders": [{"diameter": 9, "kind": "hole", "center": [20, 40, 20], "axis": "z", "length": 40},
                  {"diameter": 9, "kind": "hole", "center": [20, 45, 20], "axis": "z", "length": 40}],
    "removed": [], "volume": 1000, "area": 500,
}
K1_FLAT = {**K1_L, "bounds": [[0, 0, 0], [60, 40, 3]], "cylinders": [], "removed": []}


def _doc():
    read = json.loads(K1["read_answer"]) if isinstance(K1["read_answer"], str) else K1["read_answer"]
    contract = read_contract.build(K1["brief"], read.get("items") or [], read.get("ignored") or [])
    assert contract["state"] == "locked", contract.get("errors")
    return read, contract, copy.deepcopy(K1["recipes"][0])


def _recipe2(recipe):
    r = copy.deepcopy(recipe)
    r["steps"][2], r["steps"][3] = r["steps"][3], r["steps"][2]
    r["approach"] = "the two holes in the other order"
    return r


def test_violation_then_repair_passes_and_sanity_is_feedback(monkeypatch):
    read, contract, r1 = _doc()
    r2 = _recipe2(r1)
    recipes = iter([r1, r2])
    calls = []

    def build(steps, sections=None, render=None):
        calls.append(1)
        m = copy.deepcopy(K1_L)
        m["solids"] = [{"volume": 1}, {"volume": 2}] if len(calls) == 1 else [{"volume": 1000}]
        return m

    payloads = []
    def ask_recipe(payload):
        payloads.append(payload)
        return next(recipes)

    out = design_pipeline.run(K1["brief"], ask_read=lambda s, u: json.dumps(read),
                              ask_recipe=ask_recipe, build=build, rounds=3)
    assert out["state"] == "done", out.get("error")
    assert len(calls) == 2
    # the second call got the sanity row as feedback, with who may repair it and the direction only
    fb = str(payloads[1].get("feedback") or "")
    assert "sanity:body_count" in fb and "repair by brain" in fb
    assert not any(ch.isdigit() for ch in str(next(r for r in out["result"]["items"] if r["id"] == "sanity:body_count")["suggestion_hint"]))


def test_same_violation_twice_stops_honestly(monkeypatch):
    read, contract, r1 = _doc()
    r2 = _recipe2(r1)
    recipes = iter([r1, r2, _recipe2(r2)])

    def build(steps, sections=None, render=None):
        m = copy.deepcopy(K1_L)
        m["solids"] = [{"volume": 1}, {"volume": 2}]
        return m

    out = design_pipeline.run(K1["brief"], ask_read=lambda s, u: json.dumps(read),
                              ask_recipe=lambda p: next(recipes), build=build, rounds=5)
    assert out["state"] != "done"
    assert out.get("stopped") == "same_violation_twice"
    assert out["rounds"] == 2
    assert any(r["id"] == "sanity:body_count" and r["state"] == "conflict" for r in out["result"]["items"])
    assert any(f.get("state") == "repeated" for f in out["feed"])


def test_engineer_owned_row_becomes_conflict_at_once_without_another_round(monkeypatch):
    read, contract, r1 = _doc()
    asked = []

    def build(steps, sections=None, render=None):
        m = copy.deepcopy(K1_FLAT)
        m["solids"] = [{"volume": 100}]
        return m

    def ask_recipe(payload):
        asked.append(payload)
        return copy.deepcopy(r1)

    out = design_pipeline.run(K1["brief"], ask_read=lambda s, u: json.dumps(read),
                              ask_recipe=ask_recipe, build=build, rounds=3)
    assert out["state"] == "conflict", out.get("error")
    assert len(asked) == 1, "the brain must not be asked again for a given row"
    assert any(r.get("repairable_by") == "engineer" for r in out["result"]["items"])


def test_brief_200_on_100x60_is_conflict_and_given_numbers_are_unchanged(monkeypatch):
    read, contract, _ = _doc()
    before = copy.deepcopy(contract["items"])
    bad = {"approach": "wrong", "material": "steel", "process": "cnc",
           "steps": [{"id": "s1", "type": "sketch", "satisfies": [i["id"] for i in contract["items"]], "p": {"shape": "rect", "w": 100, "h": 60}},
                     {"id": "s2", "type": "push", "satisfies": [i["id"] for i in contract["items"]], "p": {"depth": 10}},
                     {"id": "s3", "type": "hole", "satisfies": [i["id"] for i in contract["items"]], "p": {"d": 200, "at": [50, 30], "thru": True}}],
           "derived": [{"value": 200, "why": "oversized hole"}, {"value": 100, "why": "plate"}, {"value": 60, "why": "plate"},
                       {"value": 10, "why": "plate"}, {"value": 50, "why": "centre"}, {"value": 30, "why": "centre"}]}

    def build(*a, **k):
        raise AssertionError("the kernel must not be called")

    out = design_pipeline.run(K1["brief"], ask_read=lambda s, u: json.dumps(read),
                              ask_recipe=lambda p: bad, build=build, rounds=2)
    assert out["state"] == "conflict", out.get("error")
    assert any(r["id"] == "sanity:feature_parent" and r["state"] == "conflict" for r in out["result"]["items"])
    # every given number of the contract is still the same: the judge never edits a recipe or contract number
    after = {i["id"]: i.get("value") for i in out["contract"]["items"]}
    assert after == {i["id"]: i.get("value") for i in before}
