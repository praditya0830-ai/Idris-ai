"""P0-A of 12 Dec 2026: a screening result is never a pass, and never a fail.

The Part Stress panel used to print a voxel safety factor as a pass/fail verdict although the voxel model is too
stiff for a thin plate (-32 % deflection, -41 % von Mises on the measured cantilever plate) and the peak stress is
mesh dependent. A design that is really weak could be declared safe. These tests hold the new rule on both ends:

* the solver (`solvers/part_fea.py`) marks a run without a convergence study, or with a volume error over 5 %, as
  `screening = true` and leaves its safety-factor check `not_checked`;
* `design_job` turns a `/part-check` answer that is screening - or that carries no convergence study at all - into a
  `not_checked` strength row instead of a pass or a fail.
"""
import design_job as dj
from ace_core import analysis, registry
import solvers  # noqa: F401
from solvers.part_fea import BOX_EX


def _run(payload):
    return __import__("solvers.part_fea", fromlist=["_run"])._run(payload, lambda *a, **k: None)


def test_a_run_without_a_convergence_study_is_screening_and_its_sf_is_not_a_decision():
    out = _run(dict(BOX_EX, element_size_mm=2.5))
    o = out["outputs"]
    assert o["screening"] is True
    assert "convergence study did not run" in o["screening_reason"] or "CalculiX worker" in o["screening_reason"]
    sf_check = [c for c in out["checks"] if c.name.startswith("part safety factor")][0]
    assert sf_check.status == "not_checked"
    assert sf_check.passed is False                    # never a green number
    assert sf_check.value is not None and sf_check.limit is not None    # the number is still shown with its limit


def test_the_verdict_of_a_screening_run_is_neither_pass_nor_fail():
    env = registry.run("fea_part_3d", dict(BOX_EX, element_size_mm=2.5))
    assert env["ok"] is True
    assert env["verdict"] == "OK_WITH_WARNINGS", env["verdict"]      # the solver ran; the safety factor could not decide
    sf = [c for c in env["checks"] if c["name"].startswith("part safety factor")][0]
    assert sf["status"] == "not_checked" and sf["pass"] is False


def test_a_volume_error_over_five_percent_makes_even_a_converged_solve_screening():
    from solvers.part_fea import _screening
    assert _screening({"mesh_convergence": {k: {"converged": True} for k in
                                            ("max_displacement_mm", "von_mises_p995_MPa")},
                       "volume": {"error_pct": 6.2}}, True) == ["the voxel volume is 6.2 % off the part"]
    assert _screening({"mesh_convergence": {"max_displacement_mm": {"converged": True},
                                            "von_mises_p995_MPa": {"converged": False}},
                       "volume": {"error_pct": 2.0}}, True)


def test_a_converged_solve_can_still_decide():
    from solvers.part_fea import _screening
    assert _screening({"mesh_convergence": {"max_displacement_mm": {"converged": True},
                                            "von_mises_p995_MPa": {"converged": True}},
                       "volume": {"error_pct": 2.0}}, True) == []


def test_the_part_check_answer_carries_the_screening_flag_where_the_studio_reads_it():
    code, body = analysis.handle_post("/part-check?sync=1", dict(BOX_EX, element_size_mm=2.5))
    assert code == 200 and body["status"] == "done"
    r = body["result"]
    assert r["screening"] is True and r["summary"]["screening"] is True
    assert r["summary"]["screening_reason"]


def test_the_job_calls_a_part_check_without_convergence_screening_not_a_pass():
    # exactly what the Studio posted before P0-A: a safety factor and nothing else
    assert dj._screening_text({"sf": 4.79}) is not None
    assert dj._screening_text({"sf": 4.79, "screening": True, "screening_reason": "not converged"}) \
        == "not converged"
    assert dj._screening_text({"sf": 4.79, "mesh_convergence": {
        "max_displacement_mm": {"converged": True}, "von_mises_p995_MPa": {"converged": True}}}) is None


def test_a_missing_convergence_study_leaves_the_job_strength_row_not_checked(monkeypatch):
    monkeypatch.setenv("IDRIS_DESIGN_ROUNDS", "1")
    from tests.test_design_job_feedback import LOAD, _writer, _wait_state, _run_in_thread
    dj._STORE.clear()
    dj._WAIT.clear()
    result = {}
    t = _run_in_thread(result, cad_fn=_writer(req=LOAD), job_id="jr-s1", feedback=dj.browser_feedback("jr-s1"))
    _wait_state("jr-s1", "browser_build")
    dj.handle_feedback("/design/job/jr-s1/feedback", {"round": 1, "measurements": {"x": 40.0}})
    _wait_state("jr-s1", "fea")
    dj.handle_feedback("/design/job/jr-s1/feedback",
                       {"round": 1, "part_check": {"sf": 4.79, "source": "Part Stress (browser)"}})
    t.join(10)
    row = [c for c in result["checks"] if c["id"] == "fea"][0]
    assert row["status"] == "not_checked", row
    assert "screening" in row["message"] and row["value"] == 4.79
    dj._STORE.clear()
    dj._WAIT.clear()
