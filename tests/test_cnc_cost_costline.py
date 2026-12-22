"""IDRIS Costline (#7): CNC time/cost estimate - formulas, honesty (assumed values listed, no verdict, no guessed price)."""
import math

import pytest

import solvers  # noqa: F401
from ace_core import registry as R
from solvers import cnc_cost as C


def test_benchmark_plate_roughing():
    r = R.verify("cnc_cost")
    assert r["all_pass"], r["report"]


def test_sandvik_formulas():
    cd = C.cutting(vc=200.0, fz=0.1, z=4, D=12.0, ap=6.0, ae=3.0)
    n = 200 * 1000 / (math.pi * 12)
    assert cd["rpm"] == pytest.approx(n)
    assert cd["feed_mm_min"] == pytest.approx(0.1 * 4 * n)
    assert cd["mrr_cm3_min"] == pytest.approx(6 * 3 * 0.1 * 4 * n / 1000)


def test_estimate_is_never_a_verdict_and_lists_every_assumption():
    res = R.run("cnc_cost", C.PLATE)
    assert res["verdict"] == "RAN_NOT_JUDGED" and res["checks"] == []
    names = {a["name"] for a in res["outputs"]["assumptions"]}
    assert {"cutting_speed_m_min", "feed_per_tooth_mm", "setup_time_min", "tool_diameter_mm"} <= names
    assert "stock_allowance_mm" not in names                          # given in the example, so not assumed
    assert "cost_per_part" not in res["outputs"]                       # no price given -> no money figure
    assert any("not guessed" in w for w in res["warnings"])


def test_given_values_replace_assumptions_and_change_the_time():
    base = R.run("cnc_cost", C.PLATE)["outputs"]
    fast = R.run("cnc_cost", dict(C.PLATE, cutting_speed_m_min=600.0))["outputs"]
    assert fast["time_min"]["roughing"] == pytest.approx(base["time_min"]["roughing"] / 2, rel=0.01)
    assert "cutting_speed_m_min" in fast["given"]


def test_cost_breakdown_adds_up():
    o = R.run("cnc_cost", dict(C.PLATE, material_price_per_kg=4.0, machine_rate_per_h=60.0))["outputs"]
    c = o["cost_per_part"]
    assert c["material"] == pytest.approx(o["stock_kg"] * 4.0, abs=0.01)
    assert c["machining"] == pytest.approx(o["time_min"]["per_part"] / 60 * 60.0, abs=0.01)
    assert c["total"] == pytest.approx(c["material"] + c["machining"], abs=0.011)


def test_batch_spreads_setup_and_programming():
    one = R.run("cnc_cost", dict(C.PLATE, quantity=1))["outputs"]["time_min"]
    many = R.run("cnc_cost", dict(C.PLATE, quantity=100))["outputs"]["time_min"]
    assert many["cycle_per_part"] == pytest.approx(one["cycle_per_part"])
    assert many["per_part"] < one["per_part"]
    # 2 setups x 30 min + 60 min programming = 120 min over the batch
    assert one["setup_and_programming_per_part"] == pytest.approx(120.0)


def test_harder_material_takes_longer():
    al = R.run("cnc_cost", C.PLATE)["outputs"]["time_min"]["roughing"]
    ti = R.run("cnc_cost", dict(C.PLATE, material="titanium"))["outputs"]["time_min"]["roughing"]
    assert ti > 5 * al


def test_bad_inputs_refused():
    assert R.run("cnc_cost", dict(C.PLATE, material="unobtainium"))["ok"] is False
    assert R.run("cnc_cost", dict(C.PLATE, tool_diameter_mm=0.0))["ok"] is False
