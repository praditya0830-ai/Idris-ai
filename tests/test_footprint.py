"""IDRIS Footprint (#19, option a): CO2e from the engineer's factors; IDRIS holds no default factor."""
import pytest

import solvers  # noqa: F401
from ace_core import registry as R
from solvers import footprint as FP


def test_benchmark_arithmetic():
    r = R.verify("footprint")
    assert r["all_pass"], r["report"]


def test_no_factor_no_number():
    p = {k: v for k, v in FP.EX.items() if k != "material_factor_kgco2e_per_kg"}
    res = R.run("footprint", p)
    assert res["ok"] is False


def test_sum_of_parts_and_never_a_verdict():
    res = R.run("footprint", FP.EX)
    o = res["outputs"]
    assert res["verdict"] == "RAN_NOT_JUDGED"
    c = o["co2e_kg_per_part"]
    assert c["material"] == pytest.approx(o["stock_kg"] * 10.0, rel=1e-3)
    assert c["machining"] == pytest.approx(10.0 * o["costline"]["time_min"]["per_part"] / 60 * 0.5, rel=1e-3)
    assert c["total"] == pytest.approx(c["material"] + c["machining"], abs=1e-3)


def test_recycling_credit_is_shown_apart_not_netted():
    o = R.run("footprint", dict(FP.EX, recycling_credit_kgco2e_per_kg=8.0))["outputs"]
    assert o["recycling_credit_kg_per_part"] == pytest.approx(-o["chips_kg"] * 8.0, rel=1e-3)
    base = R.run("footprint", FP.EX)["outputs"]
    assert o["co2e_kg_per_part"]["total"] == base["co2e_kg_per_part"]["total"]


def test_missing_source_is_warned():
    p = {k: v for k, v in FP.EX.items() if k != "grid_factor_source"}
    assert any("grid_factor_source is empty" in w for w in R.run("footprint", p)["warnings"])
