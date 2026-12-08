"""Part 3 of 7 Dec 2026: after two feature rounds fail on the same part, the next round is replicad code.

The order: `Kalau resep fitur gagal 2 putaran pada part yang sama, putaran berikutnya memakai jalur kode`. The code is
written with named parameters that come from contract items, it runs in the isolated runner, and the worker measures
the STEP it returns - so the same judge decides, and the UI says "part kode" with the reason. Without a runner the
honest answer stays `needs_feature`, never a part the feature tree did not build.
"""
from __future__ import annotations

import json

import design_pipeline
import recipe_from_claude as rfc

BRIEF = "plate 80 mm x 50 mm"
ANSWER = {"items": [
    {"id": "d1", "kind": "dimension", "quote": "80 mm", "value": 80, "unit": "mm", "target": "plate width"},
    {"id": "d2", "kind": "dimension", "quote": "50 mm", "value": 50, "unit": "mm", "target": "plate height"},
], "ignored": []}
GOOD = {"state": "ok", "volume": 12000.0, "bounds": [[0, 0, 0], [80, 50, 3]], "built_summary": "a plate",
        "faces": {"planes": [], "cylinders": [], "hole_counts": [], "bolt_circles": []}, "png": {}}
BAD = {"state": "ok", "volume": 7200.0, "bounds": [[0, 0, 0], [60, 40, 3]], "built_summary": "a smaller plate",
       "faces": {"planes": [], "cylinders": [], "hole_counts": [], "bolt_circles": []}, "png": {}}


def locked(*a, **k):
    return json.dumps(ANSWER)


def a_recipe(round_no):
    return {"approach": f"a plate, round {round_no}", "assumed": [], "steps": [
        {"id": "s1", "type": "sketch", "satisfies": ["d1", "d2"], "p": {"shape": "rect", "w": 80, "h": 50}},
        {"id": "s2", "type": "push", "satisfies": ["d1", "d2"], "p": {"depth": 3 + round_no * 0.1}},
    ]}


CODE_ANSWER = {"why": "the feature tree cannot put this plate on a datum",
               "params": {"w": {"value": 80, "item": "d1"}, "h": {"value": 50, "item": "d2"}},
               "missing_features": [{"name": "a datum", "example": "the plate's own reference"}],
               "satisfies": ["d1", "d2"],
               "code": "return R.makeBaseBox(params.w, params.h, 3);"}


def test_two_failed_feature_rounds_make_the_third_round_a_code_part(monkeypatch):
    asked = []
    code_asks = []

    def ask_recipe(payload):
        asked.append(payload.get("round"))
        return a_recipe(payload.get("round") or 0)

    def ask_code(payload):
        code_asks.append(payload.get("round"))
        return CODE_ANSWER

    built = []

    def build(payload, sections=None, render=None):
        built.append(payload)
        if isinstance(payload, dict) and payload.get("code"):
            return dict(GOOD)
        return dict(BAD)

    monkeypatch.delenv("IDRIS_CODE_RUNNER_URL", raising=False)
    out = design_pipeline.run(BRIEF, ask_read=locked, ask_recipe=ask_recipe, ask_code=ask_code, build=build,
                              rounds=4)
    assert out["state"] == "done", out.get("error")
    assert out["rounds"] == 3, out["rounds"]
    assert asked == [1, 2], asked                       # the feature tree had its two rounds
    assert code_asks == [3], code_asks                   # then the code path, once
    assert out["code_path"] is True and "code" in (out.get("code_reason") or "")
    assert built[-1].get("code") and built[-1]["params"] == {"w": 80, "h": 50}   # named, from the contract items
    escalated = [e for e in out["feed"] if e.get("state") == "escalated"]
    assert escalated and escalated[0].get("path") == "code" and int(escalated[0]["round"]) == 3


def test_the_code_path_measures_with_the_same_worker_and_the_same_judge(monkeypatch):
    def ask_code(payload):
        return dict(CODE_ANSWER)

    seen = []

    def build(payload, sections=None, render=None):
        seen.append(payload)
        return dict(GOOD if isinstance(payload, dict) else BAD)

    monkeypatch.delenv("IDRIS_CODE_RUNNER_URL", raising=False)
    out = design_pipeline.run(BRIEF, ask_read=locked, ask_recipe=lambda p: a_recipe(p["round"]),
                              ask_code=ask_code, build=build, rounds=3)
    assert out["state"] == "done"
    # the same measurement shape a feature build returns, and the same check on it
    assert out["result"]["counts"]["items"] == out["result"]["counts"]["pass"]
    assert (out["measured"] or {}).get("built_summary") == "a plate"


def test_a_code_part_that_cannot_run_is_needs_feature_not_a_design(monkeypatch):
    def ask_code(payload):
        return dict(CODE_ANSWER)

    def build(payload, sections=None, render=None):
        if isinstance(payload, dict) and payload.get("code"):
            return {"state": "failed", "error": "the isolated code runner is not configured (IDRIS_CODE_RUNNER_URL)"}
        return dict(BAD)

    monkeypatch.delenv("IDRIS_CODE_RUNNER_URL", raising=False)
    out = design_pipeline.run(BRIEF, ask_read=locked, ask_recipe=lambda p: a_recipe(p["round"]),
                              ask_code=ask_code, build=build, rounds=4)
    assert out["state"] == "needs_feature", out
    assert "IDRIS_CODE_RUNNER_URL" in (out.get("error") or "")
    assert out["code_path"] is True


def test_without_a_runner_nothing_pretends_to_be_a_code_part(monkeypatch):
    """No `IDRIS_CODE_RUNNER_URL`: the pipeline owns no code writer, so a real run keeps to the feature tree."""
    monkeypatch.setenv("IDRIS_CODE_RUNNER_URL", "")
    assert design_pipeline.code_runner_configured() is False
    monkeypatch.setenv("IDRIS_CODE_RUNNER_URL", "http://127.0.0.1:9")
    assert design_pipeline.code_runner_configured() is True


def test_a_code_answer_without_named_parameters_is_refused():
    contract = {"items": ANSWER["items"]}
    bad = {"code": "return R.makeBaseBox(80, 50, 3);", "params": {}, "satisfies": ["d1", "d2"]}
    verdict = rfc.validate_code(bad, contract)
    assert verdict["state"] == "rejected"
    assert any("named parameters" in e for e in verdict["errors"])


def test_a_named_parameter_must_name_a_contract_item():
    contract = {"items": ANSWER["items"]}
    bad = {"code": "return R.makeBaseBox(params.w, 50, 3);",
           "params": {"w": {"value": 80, "item": "nope"}}, "satisfies": ["d1", "d2"]}
    verdict = rfc.validate_code(bad, contract)
    assert verdict["state"] == "rejected"
    assert any("is not in the contract" in e for e in verdict["errors"])
