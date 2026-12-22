"""IDRIS Endure (#2): stress-life fatigue from an FEA hot-spot stress; identities, wrong cases, voxel never judged."""
import math

import pytest

import solvers  # noqa: F401
from ace_core import registry as R
from solvers import fatigue_part as F

BASE = dict(F.HAND)


def test_benchmark_hand_goodman():
    r = R.verify("fatigue_part")
    assert r["all_pass"], r["report"]


def test_sn_line_passes_through_its_two_anchor_points():
    sut, se = 630.0, 250.0
    f = F.f_fraction(sut)
    assert F.life_cycles(f * sut, sut, se) == pytest.approx(1e3, rel=1e-9)
    assert F.life_cycles(se * 1.0000001, sut, se) == pytest.approx(1e6, rel=1e-5)
    assert F.life_cycles(se * 0.99, sut, se) == math.inf
    assert F.life_cycles(f * sut * 1.01, sut, se) is None          # low-cycle: off the line


def test_f_fraction_fit():
    assert F.f_fraction(400.0) == 0.9                                # below 70 kpsi
    s = 120.0                                                        # kpsi
    assert F.f_fraction(s * 6.894757) == pytest.approx(1.06 - 2.8e-3 * s + 6.9e-6 * s * s, rel=1e-9)


def test_goodman_equivalent_stress():
    assert F.s_rev_from(100.0, 0.0, 600.0) == 100.0
    assert F.s_rev_from(100.0, 300.0, 600.0) == pytest.approx(200.0)
    assert F.s_rev_from(100.0, -200.0, 600.0) == 100.0              # compressive mean not credited


def test_light_stress_passes_and_heavy_stress_fails():
    assert R.run("fatigue_part", dict(BASE, sigma_a_MPa=60.0, sigma_m_MPa=60.0))["verdict"] == "PASS"
    # wrong on purpose: alternating stress above the endurance limit with a high mean -> fatigue SF < 1.5
    bad = R.run("fatigue_part", dict(BASE, sigma_a_MPa=250.0, sigma_m_MPa=200.0))
    assert bad["verdict"] == "FAIL"
    assert bad["outputs"]["fatigue_safety_factor"] < 1.5


def test_voxel_stress_is_computed_but_never_judged():
    res = R.run("fatigue_part", dict(BASE, sigma_a_MPa=60.0, sigma_m_MPa=60.0, stress_source="voxel"))
    assert res["verdict"] != "PASS"
    assert res["outputs"]["fatigue_safety_factor"] > 1.5             # the number is still shown
    assert all(c["status"] == "not_checked" for c in res["checks"])


def test_max_min_input_equals_amplitude_mean_input():
    a = R.run("fatigue_part", dict(BASE))["outputs"]["fatigue_safety_factor"]
    p = {k: v for k, v in BASE.items() if k not in ("sigma_a_MPa", "sigma_m_MPa")}
    b = R.run("fatigue_part", dict(p, sigma_max_MPa=250.0, sigma_min_MPa=50.0))["outputs"]["fatigue_safety_factor"]
    assert a == pytest.approx(b, rel=1e-9)


def test_miner_damage_sum_and_low_cycle_block_not_judged():
    se = R.run("fatigue_part", BASE)["outputs"]["Se_MPa"]
    sut = 630.0
    s1 = 1.3 * se
    N1 = F.life_cycles(s1, sut, se)
    p = dict(BASE, spectrum=[{"sigma_a_MPa": s1, "cycles": N1 / 4}, {"sigma_a_MPa": 0.5 * se, "cycles": 1e9}])
    out = R.run("fatigue_part", p)
    assert out["outputs"]["miner_damage"] == pytest.approx(0.25, rel=1e-3)
    miner = [c for c in out["checks"] if c["name"] == "Miner damage sum"][0]
    assert miner["status"] == "pass"
    low = R.run("fatigue_part", dict(BASE, spectrum=[{"sigma_a_MPa": 0.95 * sut, "cycles": 10}]))
    miner = [c for c in low["checks"] if c["name"] == "Miner damage sum"][0]
    assert miner["status"] == "not_checked"


def test_axial_loading_has_no_size_factor_and_kc_085():
    m = R.run("fatigue_part", dict(BASE, loading="axial"))["outputs"]["marin"]
    assert m["kb"] == 1.0 and m["kc"] == 0.85


def test_bad_inputs_refused():
    assert R.run("fatigue_part", {"size_mm": 10, "sigma_a_MPa": 50})["ok"] is False          # no material
    assert R.run("fatigue_part", dict(BASE, material="unobtainium"))["ok"] is False
    p = {k: v for k, v in BASE.items() if k not in ("sigma_a_MPa", "sigma_m_MPa")}
    assert R.run("fatigue_part", dict(p, sigma_max_MPa=10.0, sigma_min_MPa=50.0))["ok"] is False
