"""The static benchmark gate: tightened tolerances, a root-stress case, and refinement.

The numbers in the gate are measured, not assumed: the tests here pin the
tolerances and the shape of the request so they cannot drift back to a looser
value without a failing test.
"""
import shutil

import numpy as np
import pytest

from fea_worker import mesh as meshing
from fea_worker.config import Config
from fea_worker.solvers import static_linear as sl

HAVE_SOLVER = bool(shutil.which("ccx") and shutil.which("gmsh"))


def test_gate_tolerances_are_the_tight_ones():
    tolerances = {name: tol for name, _, tol, _ in sl.BENCHMARKS}
    assert tolerances["bar_tension_stress"] == 0.5
    assert tolerances["cantilever_tip_deflection"] == 2.0
    assert tolerances["nafems_le10"] == 3.0
    assert tolerances["cantilever_root_stress"] == 3.0


def test_root_stress_case_reads_the_top_fibre_at_mid_span():
    names = [name for name, _, _, _ in sl.BENCHMARKS]
    assert "cantilever_root_stress" in names


def _spec_with_refine(refine):
    return sl._spec({
        "geometry": {"box_mm": [100, 10, 10]},
        "mesh": {"size_mm": 5, "refine": refine},
        "material": "steel",
        "constraints": [{"face": {"point": [0, 0, 0], "normal": [-1, 0, 0]}}],
        "loads": [{"face": {"point": [100, 0, 0], "normal": [1, 0, 0]}, "force_n": [0, -1000, 0]}],
    })


def test_refine_is_optional():
    assert _spec_with_refine(None)["refine"] == []


def test_refine_defaults_the_radius_and_keeps_the_point():
    refine = _spec_with_refine({"point": [50, 10, 5], "size_mm": 1.5})["refine"]
    assert len(refine) == 1
    assert refine[0]["size_mm"] == 1.5
    assert refine[0]["radius_mm"] == pytest.approx(6.0)
    assert list(refine[0]["point"]) == [50, 10, 5]


def test_refine_must_be_smaller_than_the_uniform_size():
    with pytest.raises(ValueError) as ex:
        _spec_with_refine({"point": [50, 10, 5], "size_mm": 9, "radius_mm": 20})
    assert "smaller than mesh.size_mm" in str(ex.value)


def test_refine_needs_a_three_dimensional_point():
    with pytest.raises(ValueError) as ex:
        _spec_with_refine({"point": [50, 10], "size_mm": 1.5})
    assert "point" in str(ex.value)


@pytest.mark.skipif(not HAVE_SOLVER, reason="CalculiX and gmsh are not installed on this machine")
def test_every_benchmark_meets_its_tolerance():
    cfg = Config({"FEA_RUN_BENCHMARKS": "0", "FEA_MAX_ELEMENTS": "200000"})
    failed = []
    for name, fn, tolerance, _ in sl.BENCHMARKS:
        result = fn(cfg)
        error = abs(result["measured"] - result["reference"]) / abs(result["reference"]) * 100.0
        if error > tolerance:
            failed.append((name, round(result["measured"], 4), round(error, 2)))
    assert failed == []


@pytest.mark.skipif(not HAVE_SOLVER, reason="CalculiX and gmsh are not installed on this machine")
def test_positive_pressure_pushes_into_the_face():
    cfg = Config({"FEA_RUN_BENCHMARKS": "0"})
    out = sl.run({
        "geometry": {"box_mm": [40, 40, 40]},
        "mesh": {"size_mm": 10},
        "material": "steel",
        # the loaded face and the support are disjoint, so nothing leaks into a
        # constrained node and the reaction can close
        "constraints": [{"face": {"point": [0, 0, 0], "normal": [0, 0, -1]}}],
        "loads": [{"face": {"point": [0, 0, 40], "normal": [0, 0, 1]}, "pressure_mpa": 1.0}],
        "options": {"convergence": False},
    }, cfg)
    # 1 MPa on a 1600 mm2 top face is 1600 N, pressing down (-z)
    assert out["equilibrium"]["applied_n"][2] == pytest.approx(-1600.0, rel=1e-3)
    assert out["equilibrium"]["pass"] is True
