"""L1 of 15 Dec 2026: POST /v1/judge runs the one design gate with an outside brain.

The recordings in tests/fixtures/gate_recipes/ are replayed through the route and through the gate directly;
both must give the same result. The route calls no model: with IDRIS_AI_CALLS_DAILY_CAP=0 it still answers and
the AI call counter does not move. An unknown step type is `fail`, with the step name in the answer.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import agent_ext
import design_gate
import design_pipeline
import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
FIX = ROOT / "fixtures" / "gate_recipes"
K1 = json.loads((FIX / "k1.json").read_text(encoding="utf-8"))


def _plane(n, area, c=(0, 0, 0)):
    return {"normal": list(n), "area": area, "center": list(c)}


# The measured L bracket the k1 recording was made with (same geometry as test_design_pipeline.K1_L).
K1_L = {
    "bounds": [[0, 0, 0], [40, 60, 40]],
    "planes": [_plane((0, 0, -1), 291, (20, 30, 0)), _plane((0, 0, 1), 291, (20, 30, 40)),
               _plane((0, -1, 0), 1600, (20, 0, 20)), _plane((0, 1, 0), 120, (20, 3, 20)),
               _plane((-1, 0, 0), 2400, (0, 30, 20)), _plane((1, 0, 0), 120, (40, 1.5, 20)),
               _plane((0, 1, 0), 2280, (1.5, 60, 20))],
    "angles": [{"a": 2, "b": 4, "angle_deg": 90}, {"a": 0, "b": 2, "angle_deg": 90}],
    "cylinders": [{"diameter": 9, "kind": "hole", "center": [20, 40, 20], "axis": "z", "length": 40},
                  {"diameter": 9, "kind": "hole", "center": [20, 45, 20], "axis": "z", "length": 40}],
    "removed": [], "png": {"iso": "x", "top": "x", "front": "x", "right": "x"},
}


def _doc():
    read = json.loads(K1["read_answer"]) if isinstance(K1["read_answer"], str) else K1["read_answer"]
    contract = read_contract.build(K1["brief"], read.get("items") or [], read.get("ignored") or [])
    assert contract["state"] == "locked", contract.get("errors")
    return read, contract, K1["recipes"][0]


def _fake_build(steps, sections=None, render=None):
    return K1_L


def test_the_route_uses_the_one_gate_and_matches_the_recording_replay(monkeypatch):
    read, contract, recipe = _doc()
    monkeypatch.setattr(design_pipeline, "default_build", _fake_build)
    direct = design_gate.run_job(
        K1["brief"], ask_read=lambda system, user: json.dumps(read),
        ask_recipe=lambda payload: recipe, build=_fake_build, rounds=1)
    assert direct["state"] == "done", direct.get("job_reason")

    code, body = agent_ext.handle_post("/v1/judge", {"contract": contract, "recipe": recipe, "rounds": 1})
    assert code == 200 and body["api"] == "v1", body
    assert body["brain"] == "external" and body["data"]["brain"] == "external"
    assert body["status"] == "pass"
    assert body["data"]["state"] == direct["state"]
    assert body["data"]["result"]["verdict"] == direct["result"]["verdict"]
    assert [r["state"] for r in body["data"]["result"]["items"]] == \
        [r["state"] for r in direct["result"]["items"]]


def test_the_route_is_not_an_ai_route_and_works_when_the_ai_cap_is_zero(monkeypatch):
    import ai_budget
    import http_ext
    read, contract, recipe = _doc()
    monkeypatch.setattr(design_pipeline, "default_build", _fake_build)
    monkeypatch.setenv("IDRIS_AI_CALLS_DAILY_CAP", "0")
    before = ai_budget.usage()["calls_today"]
    code, body = agent_ext.handle_post("/v1/judge", {"contract": contract, "recipe": recipe, "rounds": 1})
    after = ai_budget.usage()["calls_today"]
    assert code == 200 and body["status"] == "pass", body
    assert after == before, "the external brain route must not spend AI calls"
    assert "/v1/judge" in agent_ext.POST_ROUTES
    assert agent_ext.AI_POST_ROUTES == ("/v1/designs",)
    assert http_ext.calls_ai("/v1/judge") is False


def test_an_unknown_step_type_is_fail_with_the_step_name(monkeypatch):
    read, contract, recipe = _doc()
    bad = dict(recipe)
    bad["steps"] = list(recipe["steps"]) + [{
        "id": "s99", "type": "definitely_not_a_feature", "satisfies": ["s1"], "p": {}}]

    def no_build(*a, **k):
        raise AssertionError("an unknown step must fail before a build")
    monkeypatch.setattr(design_pipeline, "default_build", no_build)
    code, body = agent_ext.handle_post("/v1/judge", {"contract": contract, "recipe": bad, "rounds": 1})
    assert code == 200 and body["status"] == "fail", body
    assert "s99" in body["data"]["error"] and "definitely_not_a_feature" in body["data"]["error"]


def test_body_and_step_limits_are_enforced():
    read, contract, recipe = _doc()
    too_big = {"contract": contract, "recipe": recipe, "padding": "x" * (200 * 1024)}
    code, body = agent_ext.handle_post("/v1/judge", too_big)
    assert code == 413 and body["status"] == "fail"
    many = dict(recipe)
    many["steps"] = [{"id": f"s{i}", "type": "sketch", "satisfies": ["s1"], "p": {}} for i in range(401)]
    code, body = agent_ext.handle_post("/v1/judge", {"contract": contract, "recipe": many, "rounds": 1})
    assert code == 400 and body["status"] == "fail" and "400" in body["data"]["error"]


def test_without_a_verdict_the_status_is_unknown_with_a_reason(monkeypatch):
    read, contract, recipe = _doc()
    monkeypatch.setattr(design_gate, "run_job", lambda *a, **k: {"ok": True, "state": "not_finished"})
    code, body = agent_ext.handle_post("/v1/judge", {"contract": contract, "recipe": recipe, "rounds": 1})
    assert code == 200 and body["status"] == "unknown"
    assert body["reason"], body
    assert body["brain"] == "external"


# ---- L1b of 15 Dec 2026: /v1/judge returns the S3-2 rows plus sanity, without a kernel on a pre-build conflict.

def test_judge_returns_s3_2_rows_and_sanity_and_refuses_oversized_feature_without_the_kernel(monkeypatch):
    import copy
    read, contract, recipe = _doc()
    contract = copy.deepcopy(contract)
    # C9: an oversized hole stated as given in the brief is engineer-owned, so it stops in round 1.
    brief = K1["brief"] + " 200 mm"
    contract["brief_text"] = brief
    contract["items"].append({"id": "d200", "kind": "dimension", "quote": "200 mm", "value": 200,
                              "value_mm": 200, "unit": "mm", "label": "given", "provenance": "given"})
    bad = copy.deepcopy(recipe)
    bad["steps"][2]["p"]["d"] = 200
    bad.setdefault("derived", []).append({"value": 200, "why": "oversized hole"})

    def no_kernel(*a, **k):
        raise AssertionError("the kernel must not be called for a feature larger than its parent")
    monkeypatch.setattr(design_pipeline, "default_build", no_kernel)
    code, body = agent_ext.handle_post("/v1/judge", {"contract": contract, "recipe": bad, "rounds": 1, "brief_text": brief})
    assert code == 200, body
    assert body["status"] == "conflict", body
    rows = body["data"]["items"]
    assert any(r.get("kind") == "sanity" for r in rows)
    assert any(r.get("kind") == "sanity" for r in body["data"]["result"]["items"])
    for row in rows:
        for field in ("measured", "limit", "origin", "comparison", "repairable_by", "reason", "suggestion_hint"):
            assert field in row, (field, row)
        if row.get("suggestion_hint"):
            assert not any(ch.isdigit() for ch in row["suggestion_hint"])
    san = [r for r in rows if r.get("kind") == "sanity"]
    assert any(r["id"] == "sanity:feature_parent" and r["state"] == "conflict" for r in san)
    assert body["data"]["state"] == "conflict"


def test_judge_passes_s3_2_rows_and_sanity_on_the_recorded_k1(monkeypatch):
    read, contract, recipe = _doc()
    monkeypatch.setattr(design_pipeline, "default_build", _fake_build)
    code, body = agent_ext.handle_post("/v1/judge", {"contract": contract, "recipe": recipe, "rounds": 1})
    assert code == 200 and body["status"] == "pass", body
    rows = body["data"]["items"]
    assert any(r.get("kind") == "sanity" for r in rows)
    assert all("repairable_by" in r and "origin" in r for r in rows)
    assert any(r.get("kind") == "sanity" for r in body["data"]["result"].get("sanity") or [])
    assert body["data"]["result"]["items"]
