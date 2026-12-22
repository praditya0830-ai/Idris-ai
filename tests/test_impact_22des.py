"""IDRIS Impact (#15): closed forms, the deck, the energy reader and the range; no CalculiX here."""
import math

import numpy as np
import pytest

from fea_worker.config import Config
from fea_worker.solvers import drop_test as dt


def test_impact_speed_and_spring_peak():
    assert dt.impact_speed(1000.0) == pytest.approx(math.sqrt(2 * 9810 * 1000))
    m, k, v0 = 7.85e-3, 210000.0, 1000.0
    assert dt.spring_peak(m, k, v0) == pytest.approx(0.193342, rel=1e-5)


def test_energy_reader_takes_the_totals_after_each_header():
    text = """
 internal energy (element, int.pt.) for set EALL and time  0.1000000E-03

        1.234500E+00

 kinetic energy (element) for set EALL and time  0.1000000E-03

        2.690000E+00
"""
    e = dt.energies(text)
    assert e == {1e-4: {"internal": 1.2345, "kinetic": 2.69}}
    chk = dt.energy_check(text, 3.925)
    assert chk["error_pct"] == pytest.approx(abs(1.2345 + 2.69 - 3.925) / 3.925 * 100, abs=1e-3)


def test_no_energy_printed_is_a_failed_check():
    assert dt.energy_check("", 1.0)["pass"] is False


class _M:
    order = 2
    nodes = np.zeros((10, 3))
    tets = np.array([list(range(10))])


def test_deck_dynamic_without_numerical_damping(tmp_path):
    p = tmp_path / "d.inp"
    dt.write_deck(str(p), _M(), [np.array([0])], [{"E_mpa": 1, "nu": 0.3, "density_t_mm3": 7.85e-9}],
                  [{"nodes": [0], "dofs": [3]}], {4: [0, 0, -1000.0]}, 1e-5, 1e-3)
    t = p.read_text()
    assert "*DYNAMIC, ALPHA=0.0, DIRECT\n1e-05, 0.001" in t
    assert "*INITIAL CONDITIONS, TYPE=VELOCITY\n5, 3, -1000" in t
    assert "*DENSITY\n7.85e-09" in t and "ELSE, ELKE" in t


def test_density_is_required():
    with pytest.raises(ValueError, match="density"):
        dt._material({"E_mpa": 1, "nu": 0.3, "yield_mpa": 1})


def test_above_ten_metres_per_second_is_not_checked(monkeypatch):
    monkeypatch.setattr(dt, "_gate", lambda cfg, force=False: {"validated": True})
    out = dt.run({"box_mm": [10, 10, 10], "mesh": {"size_mm": 2}, "drop": {"height_mm": 6000},
                  "material": {"E_mpa": 70000, "nu": 0.33, "yield_mpa": 200, "density_kg_m3": 2700}},
                 Config({}))
    assert out["verdict"] == "not_checked" and "10 m/s" in out["reason"]


def test_run_is_not_checked_until_the_gate_passes(monkeypatch):
    monkeypatch.setattr(dt, "_gate", lambda cfg, force=False: {"validated": False, "reason": "x"})
    out = dt.run({"box_mm": [10, 10, 10], "mesh": {"size_mm": 2}, "drop": {"height_mm": 1000},
                  "material": {"E_mpa": 70000, "nu": 0.33, "yield_mpa": 200, "density_kg_m3": 2700}},
                 Config({}))
    assert out["verdict"] == "not_checked"
