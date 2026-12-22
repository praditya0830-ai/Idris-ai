"""IDRIS Heatstress (#3): request checks, the deck, and the fit change; no CalculiX here.

The benchmarks themselves (free bar, clamped bar, NAFEMS LE11) need ccx and gmsh and
run in CI inside the worker image (`python3 -m fea_worker.bench thermal_stress`).
"""
import math

import pytest

from fea_worker import deck
from fea_worker.config import Config
from fea_worker.solvers import thermal_stress as hs


BASE = {"box_mm": [100, 10, 10], "mesh": {"size_mm": 5},
        "constraints": [{"face": {"point": [0, 5, 5], "normal": [-1, 0, 0]}}],
        "temperature": {"reference_C": 20, "uniform_C": 120}}


def test_named_material_carries_alpha_and_its_clause():
    m = hs._material("steel")
    assert m["alpha_per_k"] == 12e-6 and "EN 1993-1-1" in m["alpha_source"]
    assert hs._material("aluminium")["alpha_per_k"] == 23e-6


def test_wrong_case_clamped_bar_without_alpha_is_refused_not_zero():
    payload = dict(BASE, material={"E_mpa": 210000, "nu": 0.3, "yield_mpa": 355})
    with pytest.raises(ValueError, match="alpha_per_k is required"):
        hs._spec(payload)


def test_unknown_alpha_for_a_named_material_is_refused():
    with pytest.raises(ValueError, match="no expansion coefficient"):
        hs._material("titanium")


def test_alpha_in_per_degree_percent_is_refused():
    with pytest.raises(ValueError, match="per kelvin"):
        hs._material({"E_mpa": 1, "nu": 0.3, "alpha_per_k": 12})


def test_temperature_is_required():
    payload = dict(BASE, material="steel")
    payload.pop("temperature")
    with pytest.raises(ValueError, match="temperature is required"):
        hs._spec(payload)


def test_spec_without_mechanical_loads_is_a_pure_thermal_load():
    spec = hs._spec(dict(BASE, material="steel"))
    assert spec["loads"] == [] and spec["material"]["alpha_per_k"] == 12e-6
    assert spec["temperature"] == {"kind": "uniform", "reference_c": 20.0, "uniform_c": 120.0}


def test_fit_at_temperature_aluminium_housing_steel_shaft():
    # d 40, +15 um at 20 C, both parts at 100 C: change = 40*(12e-6 - 23e-6)*80 mm = -35.2 um.
    temp = {"reference_c": 20.0}
    fit = hs._fit({"diameter_mm": 40, "interference_um": 15, "shaft_material": "steel",
                   "housing_material": "aluminium", "shaft_C": 100, "housing_C": 100}, temp)
    assert fit["change_um"] == pytest.approx(-35.2, abs=1e-9)
    assert fit["interference_at_operating_um"] == pytest.approx(-20.2, abs=1e-9)
    assert fit["loose"] is True and fit["origin"] == "computed"


def test_deck_carries_expansion_initial_condition_and_field(tmp_path):
    class M:
        order = 2
        nodes = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)] + [(0.5, 0, 0)] * 6
        tets = [list(range(10))]
    path = tmp_path / "j.inp"
    deck.write_static(str(path), M(), {"E_mpa": 210000, "nu": 0.3},
                      [{"nodes": [0], "dofs": [1, 2, 3]}], {},
                      thermal={"alpha": 1.2e-5, "reference_c": 20.0,
                               "temperatures": {0: 120.0, 3: 80.0}})
    text = path.read_text()
    assert "*EXPANSION\n1.2e-05" in text
    assert "*INITIAL CONDITIONS, TYPE=TEMPERATURE\nNALL, 20" in text
    assert text.index("*INITIAL CONDITIONS") < text.index("*STEP")
    assert "*TEMPERATURE\n1, 120\n4, 80" in text and text.index("*TEMPERATURE\n") > text.index("*STEP")


def test_plain_static_deck_has_no_thermal_lines(tmp_path):
    class M:
        order = 2
        nodes = [(0, 0, 0)] * 10
        tets = [list(range(10))]
    path = tmp_path / "s.inp"
    deck.write_static(str(path), M(), {"E_mpa": 1, "nu": 0.3}, [{"nodes": [0], "dofs": [1]}], {})
    assert "EXPANSION" not in path.read_text() and "TEMPERATURE" not in path.read_text()


def test_run_is_not_checked_until_the_gate_passes(monkeypatch):
    monkeypatch.setattr(hs, "_gate", lambda cfg, force=False: {"validated": False, "reason": "x",
                                                                "benchmarks": []})
    out = hs.run(dict(BASE, material="steel"), Config({}))
    assert out["ok"] is False and out["verdict"] == "not_checked"


def test_le11_temperature_field_is_r_plus_z_in_metres():
    temperature, hook = hs._le11_hook()
    hook.alpha = 2.3e-4

    class M:
        import numpy as np
        nodes = np.array([[1000.0, 0.0, 0.0], [0.0, 1400.0, 1790.0]])
    out = hook(M(), None, 10)
    assert out["temperatures"][0] == pytest.approx(1.0)
    assert out["temperatures"][1] == pytest.approx(3.19)
