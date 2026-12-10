"""Part 2 of 10 Dec 2026: one status, from the variants, and never `done` next to "0 of N built".

Evidence (Manus session A, 10 Dec 2026): the Studio showed `done` from the API next to `one_status: not_finished` and
"0 of 5 variants were built and measured". The gate built its `done` from one contract result and wrote the job status
beside a `one_status` that said otherwise.

What this test holds:

  1. `one_status.built` counts only variants whose kernel solid exists AND was measured (the row carries that
     evidence, so the gate and `variant_status` agree);
  2. a contract result that says `done` cannot make the job `done` when no variant was measured: the job is
     `not_finished`, and its reason names how many were built and measured;
  3. a job whose variant really was built and measured, with every item passing, is `done` in both places;
  4. no payload anywhere pairs `state: done` with `built: 0`.
"""
from __future__ import annotations

import json
import pathlib

import design_gate
import design_pipeline
import variant_status

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]

RECIPE = {"approach": "an L bracket", "steps": [
    {"id": "s1", "type": "sketch", "p": {"points": [[0, 0], [40, 0], [40, 3], [3, 3], [3, 60], [0, 60]]}},
    {"id": "s2", "type": "push", "p": {"depth": 40}},
], "material": "steel", "assumed": []}


def _asks():
    return (lambda system, user: json.dumps(ANSWER), lambda payload: dict(RECIPE))


def _fake_run(result_done: bool, measured: dict):
    """The pipeline's own shape, with a contract result that says done and a measurement that may say nothing."""
    def run(brief, **kw):
        return {"state": "done" if result_done else "not_finished", "contract": {"state": "locked", "items": []},
                "rounds": 1, "feed": [], "recipe": dict(RECIPE),
                "result": {"done": result_done, "items": [], "failed": [], "unchecked": [], "verdict": "pass"},
                "measured": measured, "views": None, "code_path": False}
    return run


def test_a_done_contract_with_no_measured_variant_is_not_a_done_job(monkeypatch):
    # the worker answered, but measured no size on the solid: no volume, no bounds
    monkeypatch.setattr(design_pipeline, "run", _fake_run(True, {"state": "ok"}))
    got = design_gate.run_job(BRIEF, ask_read=_asks()[0], ask_recipe=_asks()[1])
    one = got["one_status"]
    assert one["built"] == 0, one
    assert one["state"] == "not_finished", one
    assert "0 of 1 variants were built and measured" in (one.get("reason") or ""), one
    assert got["state"] != "done", got["state"]
    assert got["job_status"] != "done", got["job_status"]
    assert got["built"] == 0


def test_a_variant_that_was_built_and_measured_makes_the_job_done(monkeypatch):
    measured = {"state": "ok", "volume": 1234.5, "bounds": [[0, 0, 0], [40, 3, 60]],
                "png": {"iso": "x"}}
    monkeypatch.setattr(design_pipeline, "run", _fake_run(True, measured))
    got = design_gate.run_job(BRIEF, ask_read=_asks()[0], ask_recipe=_asks()[1])
    one = got["one_status"]
    assert one["built"] == 1 and one["state"] == "done", one
    assert got["state"] == "done" and got["job_status"] == "done", (got["state"], got["job_status"])


def test_the_variant_row_carries_the_kernel_evidence_the_status_reads(monkeypatch):
    measured = {"state": "ok", "volume": 1234.5, "bounds": [[0, 0, 0], [40, 3, 60]],
                "mesh": {"format": "stl", "b64": "AAA=", "triangles": 1}, "png": {"iso": "x"}}
    row = design_gate._variant({"contract": {"state": "locked"}, "recipe": RECIPE, "measured": measured,
                                "result": {"done": True}}, BRIEF)
    st = variant_status.apply(row)
    assert st["geometry_built"] is True and st["geometry_measured"] is True, st
    assert st["built"] is True
    assert row["mesh"]["format"] == "stl" and row["bbox"] == measured["bounds"]


def test_no_job_payload_says_done_with_zero_built(monkeypatch):
    for done, measured in ((True, {"state": "ok"}), (True, {"state": "ok", "volume": 1, "bounds": [[0, 0, 0], [1, 1, 1]]}),
                           (False, {"state": "failed"})):
        monkeypatch.setattr(design_pipeline, "run", _fake_run(done, measured))
        got = design_gate.run_job(BRIEF, ask_read=_asks()[0], ask_recipe=_asks()[1])
        assert not (got["state"] == "done" and (got.get("built") or 0) == 0), got
        assert not (got["job_status"] == "done" and got["one_status"]["built"] == 0), got
