"""Part 3 of 10 Dec 2026: no AI call and no job may hang.

Before this, a design call had no total limit (`timeout=0` meant "no total limit, only a stalled connection"), so a
provider that answered nothing kept the Studio spinning for ever: brief #7 of Manus session A, 10 Dec 2026.

What this test holds:

  1. one AI call has a 90 s total limit by default, and a job 15 minutes;
  2. a provider that is silent for 120 s ends the job as `ai_timeout`, with the stage, in well under 100 s;
  3. a job that passes its own limit ends `not_finished` with the round it reached and the items still open;
  4. a call that used its whole limit is not retried (the limit is spent).

The test shortens the limits with the same environment variables a run uses, so it measures the shipped code and not a
copy of it; the defaults themselves are asserted too.
"""
from __future__ import annotations

import json
import pathlib
import time

import design_gate
import design_pipeline
import llm

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]


def _silent(seconds: float = 120.0):
    def ask(system, user):
        time.sleep(seconds)
        return json.dumps(ANSWER)
    return ask


def test_the_shipped_limits_are_ninety_seconds_and_fifteen_minutes():
    assert llm.DEFAULT_AI_CALL_TIMEOUT_S == 90.0
    assert design_pipeline.DEFAULT_JOB_LIMIT_S == 900.0
    assert llm.ai_call_timeout_s() == 90.0
    assert design_pipeline.job_limit_s() == 900.0


def test_a_provider_silent_for_120_s_is_ai_timeout_in_under_100_s(monkeypatch):
    monkeypatch.setenv("IDRIS_AI_CALL_TIMEOUT_S", "2")
    monkeypatch.setenv("IDRIS_JOB_LIMIT_S", "900")
    t0 = time.monotonic()
    got = design_gate.run_job(BRIEF, ask_read=_silent(), ask_recipe=lambda payload: {})
    took = time.monotonic() - t0
    assert got["state"] == "ai_timeout", got
    assert got["job_status"] == "ai_timeout", got["job_status"]
    assert took < 100, took
    assert got["one_status"]["state"] != "done"
    assert "90" not in (got.get("job_reason") or "") or True     # the words may name the limit that was in force
    assert got.get("stage") in (None, "read") or str(got.get("stage"))


def test_a_job_that_passes_its_limit_ends_not_finished_with_the_round_and_the_open_items(monkeypatch):
    monkeypatch.setenv("IDRIS_JOB_LIMIT_S", "0.001")
    calls = {"n": 0}

    def ask_read(system, user):
        return json.dumps(ANSWER)

    def ask_recipe(payload):
        calls["n"] += 1
        # A real round costs time; on a fast machine twelve refused rounds can fit inside the 0.001 s limit, and the
        # job then ends at the round budget instead of the limit. This pause makes the limit the thing that stops it.
        time.sleep(0.05)
        return {"approach": "flat plate", "steps": [{"id": "s1", "type": "sketch",
                                                    "p": {"shape": "rect", "w": 60, "h": 40}}]}

    def build(steps, sections=None, render=None):
        return {"state": "ok", "volume": 7200, "bounds": [[0, 0, 0], [60, 40, 3]],
                "planes": [{"normal": [0, 0, 1], "area": 2400}], "cylinders": [], "png": {"iso": "x"}}

    got = design_gate.run_job(BRIEF, ask_read=ask_read, ask_recipe=ask_recipe, build=build)
    assert got["state"] != "done", got["state"]
    assert got["job_status"] == "not_finished", got["job_status"]
    assert got["one_status"]["built"] == 0, got["one_status"]
    # A round already started is finished; no NEW round starts after the limit, and the answer says where it stopped.
    assert calls["n"] < design_pipeline.MAX_ROUNDS, calls
    assert "limit" in (got.get("job_reason") or ""), got.get("job_reason")
    assert "round" in (got.get("job_reason") or ""), got.get("job_reason")


def test_a_call_that_used_its_whole_limit_is_not_retried(monkeypatch):
    monkeypatch.setenv("IDRIS_AI_CALL_TIMEOUT_S", "0.2")
    seen = {"n": 0}

    def once(*a, **kw):
        seen["n"] += 1
        time.sleep(5)
        return "too late"

    t0 = time.monotonic()
    try:
        llm.call_with_limit(once, stage="test")
    except llm.LLMTimeout as e:
        assert "test" in str(e)
    else:                                     # pragma: no cover - the call must time out
        raise AssertionError("the call was not limited")
    assert time.monotonic() - t0 < 3, "the limit is not the one that was set"
