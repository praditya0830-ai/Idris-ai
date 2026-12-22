"""Endure <- CalculiX (S7): hot-spot principal stresses from the worker reach fatigue_part per Loadbook case."""
import math

import numpy as np
import pytest

import solvers  # noqa: F401
from ace_core import registry
from fea_worker.solvers import static_linear as sl


class _R:
    def __init__(self, stress):
        self.stress = stress
        self.vm = {n: __import__("fea_worker.frd", fromlist=["von_mises"]).von_mises(v) for n, v in stress.items()}
        self.max_vm_node = max(self.vm, key=self.vm.get)
        self.mesh = type("M", (), {"nodes": np.zeros((max(stress) + 1, 3))})()


def test_uniaxial_tension_hot_spot_is_positive():
    r = _R({0: [100, 0, 0, 0, 0, 0], 1: [10, 0, 0, 0, 0, 0]})
    h = sl.hot_spot(r)
    assert h["max_principal_mpa"] == pytest.approx(100) and h["hot_spot"]["signed_von_mises_mpa"] == pytest.approx(100)


def test_compressive_hot_spot_is_negative():
    r = _R({0: [-120, 0, 0, 0, 0, 0], 1: [5, 0, 0, 0, 0, 0]})
    h = sl.hot_spot(r)
    assert h["hot_spot"]["signed_von_mises_mpa"] == pytest.approx(-120) and h["min_principal_mpa"] == pytest.approx(-120)


def test_pure_shear_principals():
    r = _R({0: [0, 0, 0, 50, 0, 0]})
    p1, p2, p3 = sl.hot_spot(r)["hot_spot"]["principal_mpa"]
    assert (p1, p2, p3) == (pytest.approx(50), pytest.approx(0, abs=1e-9), pytest.approx(-50))


def _fatigue(extra):
    base = {"material": "steel_4140", "size_mm": 20.0}
    spec = registry.get("fatigue_part")
    ex = dict(spec.example)
    ex.pop("sigma_a_MPa", None); ex.pop("sigma_m_MPa", None); ex.pop("stress_source", None)
    ex.update(extra)
    return spec.run(ex, lambda *a, **k: None) if spec.progress else spec.run(ex)


def test_fatigue_takes_two_calculix_cases():
    hi = {"engine": "calculix", "screening": False, "hot_spot_signed_von_mises_MPa": 250.0}
    lo = {"engine": "calculix", "screening": False, "hot_spot_signed_von_mises_MPa": 50.0}
    out = _fatigue({"from_cases": {"max": hi, "min": lo}})
    o = out["outputs"]
    assert o["sigma_a_MPa"] == pytest.approx(100.0) and o["sigma_m_MPa"] == pytest.approx(150.0)
    assert o["stress_source"] == "calculix"
    assert all(getattr(c, "status", "") != "not_checked" for c in out["checks"])


def test_a_voxel_case_is_computed_but_not_judged():
    hi = {"engine": "voxel", "screening": True, "hot_spot_signed_von_mises_MPa": 250.0}
    lo = {"engine": "calculix", "screening": False, "hot_spot_signed_von_mises_MPa": 50.0}
    out = _fatigue({"from_cases": {"max": hi, "min": lo}})
    assert out["outputs"]["stress_source"] == "voxel"
    assert all(c.status == "not_checked" for c in out["checks"])


def test_a_case_without_hot_spot_is_refused():
    out = _fatigue({"from_cases": {"max": {"engine": "voxel"}, "min": {"engine": "voxel"}}})
    assert out.get("ok") is False and "CalculiX" in out["errors"][0]


def test_calculix_outputs_carry_the_principals():
    import fea_calculix
    src = open(fea_calculix.__file__).read()
    assert 'answer.get("max_principal_mpa")' in src and '"hot_spot": answer.get("hot_spot")' in src
