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
def test_the_pipeline_ends_at_show_and_choose(monkeypatch):
    monkeypatch.setattr(cad_router, "concepts_for",
                        lambda msg, count, provider=None: [{"name": f"Shape {i}", "idea": ""} for i in range(count)])
    monkeypatch.setattr(cad_codegen, "generate_concepts",
                        lambda message, concepts, provider=None, reply_language=None, deadline=None: {
                            "ok": True, "cad": {"title": "Shape 0"}, "read_by": "fake",
                            "requested": len(concepts), "written": len(concepts), "answer": "",
                            "concepts": [_concept(c["name"]) for c in concepts]})
    dj._STORE.clear()
    res = dj.run("bracket", concept_count=5, job_id="c1")
    states = {row["stage"]: row["state"] for row in res["stages"]}
    assert states["variants"] == "done" and states["show_and_choose"] == "waiting"
    assert res["choice"]["needed"] is True and res["choice"]["variants"] == 5
    assert res["choice"]["names"][1] == "Shape 1"
    assert res["stage"] == "show_and_choose"
    assert res["variants_per_part"] == 5

    # stage 5 is previews now, so the choice builds the picked variant first: the build is injected here
    def build_it(row, basis, read, request, index):
        # Part 5: a build is only built when the kernel returned a solid and measured it, as the browser does
        return {**row, "built": True, "ok": True, "rung": "features",
                "kernel": {"state": "ok", "volume_mm3": 1000.0},
                "measure": {"measured": {"bbox": [40, 40, 3]}},
                "cad": {"title": row["name"], "fidelity": "features", "numbers": [],
                        "feature_tree": [{"id": "f1", "type": "sketch", "name": "Sketch on XY"}]}}

    code, body = dj.choose("c1", {"variant": 2}, build_fn=build_it)
    assert code == 200 and body["variant"] == 2 and body["concept"]["name"] == "Shape 1"
    assert body["built"] == "built" and body["row"]["rung"] == "features", body
    assert dj.status("c1")["chosen"]["variant"] == 2, "the choice is kept, so a later message can build it"

    assert dj.choose("c1", {"variant": 9})[0] == 400
    assert dj.choose("c1", {"variant": "two"})[0] == 400
    assert dj.choose("nope", {"variant": 1})[0] == 404
    dj._STORE.clear()


def test_a_single_injected_writer_has_nothing_to_choose():
    dj._STORE.clear()
    dj.run("bracket L 40", cad_fn=lambda m, c, p: {"ok": True, "cad": _cad()}, job_id="p1")
    assert dj.choose("p1", {"variant": 1})[0] == 409
    assert "choice" not in (dj.status("p1")["result"] or {})
    dj._STORE.clear()


# ------------------------------------------------------------------ the route is registered
def test_the_choice_route_is_registered_and_dispatches(monkeypatch):
    monkeypatch.setattr(cad_router, "concepts_for", lambda msg, count, provider=None: [{"name": "a", "idea": ""}])
    monkeypatch.setattr(cad_codegen, "generate_concepts",
                        lambda message, concepts, provider=None, reply_language=None, deadline=None: {
                            "ok": True, "cad": {"title": "a"}, "read_by": "fake", "requested": 1, "written": 1,
                            "answer": "", "concepts": [_concept("a")]})
    # the route builds the picked preview before it selects it; the ladder is injected, not a provider
    import design_flow

    def build_variant(row, basis, read_out, request, provider=None, **kw):
        # Part 5: a build is only built when the kernel returned a solid and measured it, as the browser does
        return {**row, "built": True, "ok": True, "rung": "features",
                "kernel": {"state": "ok", "volume_mm3": 1000.0},
                "measure": {"measured": {"bbox": [40, 40, 3]}},
                "cad": {"title": row["name"], "fidelity": "features", "numbers": [],
                        "feature_tree": [{"id": "f1", "type": "sketch", "name": "Sketch on XY"}]}}

    monkeypatch.setattr(design_flow, "build_variant", build_variant)
    dj._STORE.clear()
    dj.run("bracket", concept_count=3, job_id="r1")
    assert http_ext.known_post("/design/job/r1/choose") is True
    code, body = http_ext.handle_post("/design/job/r1/choose", {"variant": 1})
    assert code == 200 and body["success"] is True and body["row"]["rung"] == "features", body
    dj._STORE.clear()
