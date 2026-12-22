"""IDRIS Loadbook (#4): several load cases on one part, one table, the governing case, and no false pass."""
import pytest

import solvers  # noqa: F401  (registers every solver)
from ace_core import registry as R
from ace_core.contract import Check
from solvers import load_cases as LC


def _fake(sf, screening=False):
    def run(req, progress):
        o = {"engine": "calculix" if not screening else "voxel", "max_von_mises_MPa": 250.0 / sf,
             "von_mises_p995_MPa": 240.0 / sf, "min_safety_factor": sf, "max_displacement_mm": 0.1,
             "screening": screening, "screening_reason": "the convergence study did not run" if screening else None}
        return {"outputs": o, "checks": [Check("part safety factor \u2014 von Mises", sf, 2.0, "-", "min",
                                               status="not_checked" if screening else "")], "warnings": []}
    return run


def _payload(n=2):
    return {**LC._BOX, "E_MPa": 200000.0, "nu": 0.3, "yield_MPa": 250.0,
            "supports": [{"where": {"plane": "x", "side": "min"}}],
            "load_cases": [{"name": f"case {i + 1}", "loads": [{"force_N": [0, -100, 0],
                                                                 "where": {"plane": "x", "side": "max"}}]}
                           for i in range(n)]}


def test_benchmark_each_case_matches_its_own_hand_result():
    r = R.verify("fea_load_cases")
    assert r["all_pass"], r["report"]


def test_voxel_cases_without_convergence_are_shown_but_never_judged():
    res = R.run("fea_load_cases", LC.TWO_CASES)
    assert res["verdict"] != "PASS"
    assert res["outputs"]["governing_case"] is None
    assert all(c["status"] == "not_checked" for c in res["outputs"]["cases"])
    assert all(c["min_safety_factor"] is not None for c in res["outputs"]["cases"])


def test_governing_case_is_the_lowest_safety_factor_and_a_failing_case_fails_the_table(monkeypatch):
    # wrong on purpose: case 2 is under the design factor, so the whole table must fail
    seq = iter([_fake(3.0), _fake(1.5)])
    monkeypatch.setattr(LC._pf, "_run", lambda req, pr: next(seq)(req, pr))
    res = R.run("fea_load_cases", _payload())
    assert res["outputs"]["governing_case"] == "case 2"
    assert [c["status"] for c in res["outputs"]["cases"]] == ["pass", "fail"]
    assert res["verdict"] == "FAIL"


def test_all_cases_pass_gives_pass(monkeypatch):
    seq = iter([_fake(3.0), _fake(2.5)])
    monkeypatch.setattr(LC._pf, "_run", lambda req, pr: next(seq)(req, pr))
    res = R.run("fea_load_cases", _payload())
    assert res["verdict"] == "PASS"
    assert res["outputs"]["governing_case"] == "case 2"
    assert res["outputs"]["all_cases_judged"] is True


def test_one_screening_case_keeps_the_table_from_passing(monkeypatch):
    seq = iter([_fake(3.0), _fake(5.0, screening=True)])
    monkeypatch.setattr(LC._pf, "_run", lambda req, pr: next(seq)(req, pr))
    res = R.run("fea_load_cases", _payload())
    assert res["verdict"] != "PASS"
    assert res["outputs"]["all_cases_judged"] is False
    assert res["outputs"]["governing_case"] == "case 1"   # only judged cases can govern


def test_a_case_without_loads_is_reported_and_the_others_still_run(monkeypatch):
    monkeypatch.setattr(LC._pf, "_run", _fake(3.0))
    p = _payload()
    p["load_cases"][1] = {"name": "empty"}
    res = R.run("fea_load_cases", p)
    rows = {c["case"]: c["status"] for c in res["outputs"]["cases"]}
    assert rows == {"case 1": "pass", "empty": "error"}
    assert res["verdict"] != "PASS"


def test_duplicate_case_names_are_refused():
    p = _payload()
    p["load_cases"][1]["name"] = "case 1"
    res = R.run("fea_load_cases", p)
    assert res["ok"] is False
