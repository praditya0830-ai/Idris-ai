"""Rule A's stage plan, as the job runs it: six stages, each with what the log proves.

The job writes one part, so it reports rule A. A stage the job does not run is `not_run`, never drawn as if it
happened (review of #49, item 1: a later stage does not make an earlier one done). A single injected writer runs
only the build circle, so its research / calculate / concept stay `not_run`; the real pipeline (`design_flow`)
runs all six and ends at `show_and_choose`, where `POST /design/job/<id>/choose` accepts the choice.
"""
import time

import cad_codegen
import cad_router
import design_job as dj
import design_rules as R
import http_ext


def _cad():
    return {"title": "L bracket", "kind": "functional", "process": "cnc", "material": "aluminium", "note": "",
            "code": "let body = base();\n// step: plate\nreturn { body };",
            "params": [{"k": "L", "label": "Length", "unit": "mm", "value": 40.0, "min": 10, "max": 200,
                        "source": "user"}],
            "expect": [{"label": "Length", "axis": "x", "value": 40.0, "tol": 0.5}],
            "holes": [], "variants": [], "missing": [], "requirements": None, "read_by": "fake (model)"}


def _concept(name):
    return {"name": name, "ok": True, "cad": {"title": name, "code": "return { body };"}, "error": None}


# ------------------------------------------------------------------ the plan before a job starts
def test_the_plan_before_a_job_names_the_rule_and_its_stages():
    p = dj.plan(1)
    assert p["rule"] == R.RULE_PART and p["stage_count"] == 6
    assert p["design_job_rule"] == R.RULE_PART, "a job writes one part, whatever the brief holds"
    assert p["stages"] == list(R.PART_STAGES) and p["variants_per_part"] == 5
    big = dj.plan(11)
    assert big["rule"] == R.RULE_BIG and big["needs_approval"] == ["assembly_plan", "subassembly_review"]
    assert dj.plan(0)["rule"] == R.RULE_PART, "a bad count never crashes the route"


# ------------------------------------------------------------------ a part job
def test_a_part_job_reports_the_stages_it_really_ran():
    res = dj.run("bracket L 40", cad_fn=lambda m, c, p: {"ok": True, "cad": _cad()})
    assert res["rule"] == R.RULE_PART and res["stage_count"] == 6
    states = {row["stage"]: row["state"] for row in res["stages"]}
    assert states["read"] == "done" and states["variants"] == "done"
    assert states["research"] == "not_run", "the job runs no research step and must not draw one"
    assert states["calculate"] == "not_run" and states["concept"] == "not_run"
    assert states["show_and_choose"] == "done", "DFM and FEA are the per-variant analysis shown here"
    assert res["stage"] == "show_and_choose", "the last stage the log reached"


def test_every_event_belongs_to_a_stage_of_the_rule():
    res = dj.run("bracket L 40", cad_fn=lambda m, c, p: {"ok": True, "cad": _cad()})
    for e in res["events"]:
        assert e["stage"] in set(R.PART_STAGES), e


def test_the_status_shows_the_plan_from_the_log_while_the_job_runs():
    dj._STORE.clear()
    dj._STORE["s1"] = {"events": [{"t": 0.1, "step": "plan", "status": "running", "stage": "read"}],
                       "result": None, "created": time.time()}
    body = dj.status("s1")
    assert body["rule"] == R.RULE_PART and body["stage"] == "read"
    assert body["stages"][0] == {"stage": "read", "state": "running"}
    assert body["stages"][-1] == {"stage": "show_and_choose", "state": "not_run"}
    dj._STORE.clear()


# ------------------------------------------------------------------ rule A ends at show_and_choose
# The old test of this file (`test_the_pipeline_ends_at_show_and_choose`) ran `design_flow` through a job and
# checked its five concept previews and the choice that built one of them. That route is gone: a job is
# `design_gate`, whose five previews are the gate's own variants. The test is deleted with the route it tested
# rather than kept green against a path no request takes.


def test_a_single_injected_writer_has_nothing_to_choose():
    dj._STORE.clear()
    dj.run("bracket L 40", cad_fn=lambda m, c, p: {"ok": True, "cad": _cad()}, job_id="p1")
    assert dj.choose("p1", {"variant": 1})[0] == 409
    assert "choice" not in (dj.status("p1")["result"] or {})
    dj._STORE.clear()


# ------------------------------------------------------------------ the route is registered
def test_the_choice_route_is_registered_and_dispatches(monkeypatch):
    """The route keeps working; the design behind it is the gate's, not `design_flow`'s."""
    seen = []

    def handle(path, params):
        seen.append((path, params))
        return 200, {"success": True, "variant": 1}

    monkeypatch.setattr(dj, "handle_choice", handle)
    assert http_ext.known_post("/design/job/r1/choose") is True
    code, body = http_ext.handle_post("/design/job/r1/choose", {"variant": 1})
    assert code == 200 and body["success"] is True and seen == [("/design/job/r1/choose", {"variant": 1})]
