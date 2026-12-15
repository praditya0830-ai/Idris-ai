"""Tests for the /v1 agent alias layer (Bagian B1)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_agent_ext_imports_and_registers():
    import http_ext
    assert "agent_ext" in http_ext.MODULES
    import agent_ext
    assert "/v1/designs" in agent_ext.POST_ROUTES
    assert agent_ext.AI_POST_ROUTES == ("/v1/designs",)


def test_wrapping_shape():
    import agent_ext
    code, body = agent_ext._wrapped(202, {"success": True, "status": "queued", "job_id": "x"})
    assert code == 202
    assert body["api"] == "v1"
    assert body["status"] == "queued"                       # a job state is a state, not a verdict
    assert body["data"]["job_id"] == "x"


def test_status_judged_unknown_when_missing():
    """P11 (14 Dec 2026): the v1 status words are pass / warning / fail / unknown, not ok / error.

    The old expectation here was `ok` and `error` for a boolean reply, which contradicted the mapping Arya fixed
    for the agent surface (`ok` -> `pass`, a failure -> `fail`). The assertion is changed with the rule, not to make
    a green build: docs/api-v1-agent.md now writes the mapping down.
    """
    import agent_ext
    assert agent_ext._judge_status({}) == "unknown"
    # Review 15 Dec: success / ok say the call ran, not that the design passed; without a verdict that is unknown.
    assert agent_ext._judge_status({"success": True}) == "unknown"
    assert agent_ext._judge_status({"ok": True, "checks": [{"pass": False}]}) == "unknown"
    assert agent_ext._judge_status({"success": False}) == "fail"
    assert agent_ext._judge_status({"ok": True, "verdict": "FAIL"}) == "fail"
    assert agent_ext._judge_status({"ok": True, "verdict": "OK_WITH_WARNINGS"}) == "warning"


def test_v1_capabilities_returns_wrapped():
    import agent_ext
    res = agent_ext.handle_get("/v1/capabilities")
    assert res is not None
    code, body = res
    assert code == 200
    assert body["api"] == "v1"
    assert "data" in body
    assert "function_declarations" in body["data"]


def test_v1_solve_unknown_returns_404():
    import agent_ext
    res = agent_ext.handle_post("/v1/solve/definitely_not_a_solver", {})
    assert res is not None
    code, body = res
    assert code == 404
    assert body["api"] == "v1"


def test_v1_solve_known_runs():
    import agent_ext
    res = agent_ext.handle_post("/v1/solve/shaft_section", {"d_mm": 20, "material": "steel"})
    assert res is not None
    code, body = res
    assert code in (200, 400)
    assert body["api"] == "v1"
    assert isinstance(body["data"], dict)


def test_design_job_reply_keeps_its_plan(monkeypatch):
    """Review 14 Dec: moving /design/job into handle_submit dropped "plan" from the 202 reply (the Studio reads it)."""
    import design_job
    monkeypatch.setattr(design_job, "submit", lambda *a, **k: "job-test")
    code, body = design_job.handle_submit({"message": "a bracket"})
    assert code == 202 and body["job_id"] == "job-test"
    assert body["plan"] == design_job.plan(1, None)


def test_design_job_passes_the_engineers_decision(monkeypatch):
    """Review 14 Dec: main added `decision` (D.2, a conflict answered) to /design/job; the shared handler keeps it."""
    import design_job
    seen = {}
    monkeypatch.setattr(design_job, "submit", lambda *a, **k: seen.update(k) or "job-test")
    dec = {"item": "d2", "choice": "keep the plate"}
    design_job.handle_submit({"message": "a bracket", "decision": dec})
    assert seen["decision"] == dec
