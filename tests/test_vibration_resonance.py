"""IDRIS Resonance (#14): closed-form vibration response, cross-checked by numeric integration, plus wrong cases."""
import math

import numpy as np
import pytest

import solvers  # noqa: F401
from ace_core import registry as R
from solvers import vibration_response as V


def test_benchmarks_rao_and_miles():
    r = R.verify("vibration_response")
    assert r["all_pass"], r["report"]


def test_transmissibility_limits():
    assert V.transmissibility(0.0, 0.05) == pytest.approx(1.0)                 # rigid at low frequency
    assert V.transmissibility(math.sqrt(2), 0.05) == pytest.approx(1.0)        # crossover at r = sqrt 2, any damping
    assert V.transmissibility(math.sqrt(2), 0.2) == pytest.approx(1.0)
    assert V.transmissibility(5.0, 0.05) < 0.1                                  # isolation well above resonance


def test_miles_agrees_with_numeric_integration_of_the_sdof_response():
    # independent check: integrate |T|^2 * PSD over a wide flat band; Miles is the light-damping closed form of it
    fn, zeta, g = 100.0, 0.05, 0.04
    f = np.linspace(1.0, 5000.0, 400000)
    r = f / fn
    T2 = (1 + (2 * zeta * r) ** 2) / ((1 - r ** 2) ** 2 + (2 * zeta * r) ** 2)
    trap = getattr(np, "trapezoid", None) or np.trapz
    numeric = math.sqrt(trap(T2 * g, f))
    # Miles neglects the (2 zeta r)^2 numerator term and the off-resonance band; within 5 % at zeta = 0.05
    assert V.miles_grms(fn, zeta, g) == pytest.approx(numeric, rel=0.05)


def test_psd_log_log_interpolation():
    t = [(20.0, 0.01), (80.0, 0.04)]                 # +6 dB/oct style ramp: PSD proportional to f
    assert V.psd_at(t, 40.0) == pytest.approx(0.02, rel=1e-9)
    assert V.psd_at(t, 10.0) is None and V.psd_at(t, 100.0) is None


def test_excitation_on_a_natural_frequency_fails_the_separation_margin():
    # wrong on purpose: a gear mesh at 103 Hz beside a 100 Hz mode (3 % margin < 15 %)
    res = R.run("vibration_response", {"modes": [{"f_hz": 100.0}, {"f_hz": 340.0}], "excitation_hz": [103.0]})
    assert res["verdict"] == "FAIL"
    assert res["outputs"]["harmonic"][0]["nearest_mode"] == 1


def test_well_separated_excitation_passes():
    res = R.run("vibration_response", {"modes": [{"f_hz": 100.0}, {"f_hz": 340.0}], "excitation_hz": [200.0]})
    assert res["verdict"] == "PASS"


def test_mode_outside_the_psd_table_is_not_checked():
    res = R.run("vibration_response", {"modes": [{"f_hz": 100.0}, {"f_hz": 3000.0}],
                                       "psd": [{"f_hz": 20, "g2_per_hz": 0.04}, {"f_hz": 2000, "g2_per_hz": 0.04}]})
    rows = res["outputs"]["random"]
    assert rows[0]["status"] == "computed" and rows[1]["status"] == "not_checked"
    assert res["verdict"] != "PASS"


def test_mass_weighted_combination_uses_the_direction():
    modes = [{"f_hz": 100.0, "effective_mass_fraction_xyz": [0.0, 0.6, 0.0]},
             {"f_hz": 400.0, "effective_mass_fraction_xyz": [0.0, 0.2, 0.0]}]
    psd = [{"f_hz": 20, "g2_per_hz": 0.04}, {"f_hz": 2000, "g2_per_hz": 0.04}]
    out = R.run("vibration_response", {"modes": modes, "psd": psd, "direction": "y"})["outputs"]
    g1, g2 = V.miles_grms(100, 0.05, 0.04), V.miles_grms(400, 0.05, 0.04)
    assert out["combined_grms_mass_weighted"] == pytest.approx(math.sqrt(0.6 * g1 ** 2 + 0.2 * g2 ** 2), rel=1e-4)


def test_bad_inputs_are_refused():
    assert R.run("vibration_response", {"excitation_hz": [50.0]})["ok"] is False
    assert R.run("vibration_response", {"modes": [{"f_hz": 100}], "psd": [{"f_hz": 20, "g2_per_hz": 0.04}]})["ok"] is False
    assert R.run("vibration_response", {"modes": [{"f_hz": -5}]})["ok"] is False
