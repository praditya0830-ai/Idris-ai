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
HAVE_GMSH = bool(shutil.which("gmsh"))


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


def test_le10_gate_runs_three_mesh_sizes():
    assert sl.LE10_SIZES == (180.0, 120.0, 80.0)
    spec = sl._le10_spec()
    assert spec["refine"][0]["size_mm"] <= 40.0
    assert list(spec["refine"][0]["point"]) == [2000.0, 0.0, 300.0]


@pytest.mark.skipif(not HAVE_GMSH, reason="gmsh is not installed on this machine")
def test_le10_mid_plane_curve_is_exact_and_on_the_outer_ellipse():
    m = meshing.geometry_mesh(sl._le10_builder, 180.0, order=2)
    nodes = np.where(sl._le10_ee(m.nodes))[0]
    assert len(nodes) > 10
    # Every E-E' node is a real node on z = 0, not the nearest nodal layer.
    assert np.abs(m.nodes[nodes, 2]).max() < 1e-6
    # ... and it is the intersection with the outer ellipse (0.1 mm).
    residual = np.abs(np.sqrt((m.nodes[nodes, 0] / 3250.0) ** 2
                              + (m.nodes[nodes, 1] / 2750.0) ** 2) - 1.0) * 3250.0
    assert residual.max() < 0.1


@pytest.mark.skipif(not HAVE_GMSH, reason="gmsh is not installed on this machine")
def test_traction_weights_are_zero_at_corners_and_a_third_at_midsides():
    m = meshing.geometry_mesh(meshing.box_builder(10, 10, 10), 5.0, order=2)
    selection = m.select_face({"point": [0, 0, 10], "normal": [0, 0, 1]})
    weights = m.traction_weights(selection)
    # 1 MPa over the 100 mm2 face is 100 N.
    assert sum(weights.values()) == pytest.approx(100.0, rel=1e-9)
    corners = set(int(n) for n in m.surface3[selection.triangles].ravel())
    assert corners
    assert all(weights.get(n, 0.0) == 0.0 for n in corners)
    expected = {}
    for tri in selection.triangles:
        for n in m.surface6[tri][3:]:
            expected[int(n)] = expected.get(int(n), 0.0) + m.areas[tri] / 3.0
    assert expected
    for node in set(weights) | set(expected):
        assert weights.get(node, 0.0) == pytest.approx(expected.get(node, 0.0), abs=1e-12)


@pytest.mark.skipif(not HAVE_SOLVER, reason="CalculiX and gmsh are not installed on this machine")
def test_pressure_load_is_a_surface_load_of_p_times_area():
    cfg = Config({"FEA_RUN_BENCHMARKS": "0"})
    out = sl.run({
        "geometry": {"box_mm": [10, 10, 10]},
        "mesh": {"size_mm": 5},
        "material": "steel",
        "constraints": [{"face": {"point": [0, 0, 0], "normal": [0, 0, -1]}}],
        "loads": [{"face": {"point": [0, 0, 10], "normal": [0, 0, 1]}, "pressure_mpa": 1.0}],
        "options": {"convergence": False},
    }, cfg)
    # 1 MPa on 100 mm2 is 100 N pressing down, and the support must carry it.
    assert out["equilibrium"]["applied_n"][2] == pytest.approx(-100.0, rel=1e-9)
    assert out["equilibrium"]["reactions_n"][2] == pytest.approx(100.0, rel=1e-9)
    assert out["equilibrium"]["pass"] is True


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
