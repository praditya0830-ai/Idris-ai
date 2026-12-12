"""Steady thermal: the deck, the face labels, the .frd temperature, and the client.

The unit tests here run everywhere. The last three solve real 1D walls and are
skipped unless CalculiX and gmsh are installed, which is what makes the
`validated` badge in the Studio mean something: the wall cases exercise the
conductivity, the `*DFLUX` surface flux and the `*FILM` convection paths, so a
wrong element face label shows up as a failed benchmark rather than as a wrong
temperature in a customer's part.
"""
import json
import shutil

import numpy as np
import pytest

import fea3d
from fea_worker import deck, frd
from fea_worker import mesh as meshing
from fea_worker.config import Config
from fea_worker.solvers import thermal_steady as th


def _cube_mesh(size=10.0, n=2):
    step = size / n
    coords = [(i * step, j * step, k * step)
              for k in range(n + 1) for j in range(n + 1) for i in range(n + 1)]
    index = {p: i for i, p in enumerate(coords)}
    tets = []
    for k in range(n):
        for j in range(n):
            for i in range(n):
                corners = [(i, j, k), (i + 1, j, k), (i + 1, j + 1, k), (i, j + 1, k),
                           (i, j, k + 1), (i + 1, j, k + 1), (i + 1, j + 1, k + 1), (i, j + 1, k + 1)]
                c = [index[(a * step, b * step, d * step)] for a, b, d in corners]
                tets += [(c[0], c[1], c[2], c[6]), (c[0], c[2], c[3], c[6]),
                         (c[0], c[3], c[7], c[6]), (c[0], c[7], c[4], c[6]),
                         (c[0], c[4], c[5], c[6]), (c[0], c[5], c[1], c[6])]
    faces = {}
    for tet in tets:
        for a, b, c in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3)):
            tri = (tet[a], tet[b], tet[c])
            faces.setdefault(tuple(sorted(tri)), []).append(tri)
    surface = np.array([tris[0] for tris in faces.values() if len(tris) == 1], dtype=np.int32)
    return meshing.Mesh(np.array(coords, dtype=float), np.array(tets, dtype=np.int32),
                        surface, None, 1)


# -- element faces ----------------------------------------------------------
def test_element_faces_resolves_the_picked_surface_to_tet_faces():
    m = _cube_mesh()
    picked = m.select_face({"point": [0.0, 0.0, 10.0], "normal": [0, 0, 1]}, tol_ratio=0.01)
    pairs = m.element_faces(picked.triangles)
    assert len(pairs) == len(picked.triangles)
    for element, label in pairs:
        assert 1 <= label <= 4
        i, j, k = meshing._TET_FACES[label - 1]
        corners = m.tets[element][[i, j, k]]
        assert np.allclose(m.nodes[corners, 2], 10.0)


def test_element_faces_uses_the_measured_calculix_numbering():
    # A single tet with corners (0,0,0) (10,0,0) (0,10,0) (0,0,10): S1 is 1-2-3,
    # which ccx 2.24 confirmed by putting the flux on those nodes.
    nodes = np.array([[0.0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]])
    tets = np.array([[0, 1, 2, 3]], dtype=np.int32)
    tris = np.array([[0, 1, 2]], dtype=np.int32)          # the z = 0 face, triangle 1-2-3
    m = meshing.Mesh(nodes, tets, tris, None, 1)
    assert m.element_faces(np.array([0])) == [(0, 1)]


# -- deck -------------------------------------------------------------------
def test_thermal_deck_carries_conductivity_boundary_flux_and_film(tmp_path):
    m = _cube_mesh()
    path = deck.write_thermal(
        str(tmp_path / "job.inp"), m, 50.0,
        [{"nodes": np.array([0, 1]), "value_c": 100.0}],
        [(1, [0], 0.01)],
        [(3, [1], 20.0, 1.0)],
        generation=1e-4)
    text = open(path).read()
    assert "*HEAT TRANSFER, STEADY STATE" in text
    assert "*CONDUCTIVITY\n50" in text
    assert "NFIX1, 11, 11, 100" in text
    assert "EFLUX1, S1, 0.01" in text
    assert "EFILM1, F3, 20, 1" in text
    assert "EALL, BF, 0.0001" in text
    assert "*NODE FILE\nNT, RFL" in text
    assert max(len(line) for line in text.splitlines()) < 1320


def test_thermal_deck_wraps_long_element_sets(tmp_path):
    m = _cube_mesh(n=4)
    path = deck.write_thermal(str(tmp_path / "job.inp"), m, 50.0,
                              [{"nodes": np.arange(5), "value_c": 0.0}],
                              [(1, list(range(60)), 0.01)], [])
    block = open(path).read().split("*ELSET, ELSET=EFLUX1")[1].split("*MATERIAL")[0]
    entries = [line for line in block.splitlines() if line.strip()]
    assert all(len(line.split(",")) <= deck.PER_LINE for line in entries)


# -- .frd -------------------------------------------------------------------
THERMAL_FRD = """    1C
    2C                             2
 -1         1 0.00000E+00 0.00000E+00 0.00000E+00
 -1         2 1.00000E+01 0.00000E+00 0.00000E+00
 -3
 -4  NDTEMP      1    1
 -5  T           1    1    0    0
 -1         1 9.95000E+01
 -1         2 1.00000E+01
 -3
 -4  RFL         1    1
 -5  RFL         1    1    0    0
 -1         1 4.50000E+01
 -1         2-4.50000E+01
 -3
"""


def test_frd_reader_returns_the_temperature_and_the_heat_reaction(tmp_path):
    path = tmp_path / "job.frd"
    path.write_text(THERMAL_FRD)
    datasets = frd.parse(str(path))
    assert frd.temperature(datasets) == {1: 99.5, 2: 10.0}
    assert frd.heat_flux_reactions(datasets) == {1: 45.0, 2: -45.0}


def test_frd_reader_says_so_when_there_is_no_result(tmp_path):
    path = tmp_path / "job.frd"
    path.write_text("    1C\n -3\n")
    with pytest.raises(frd.FrdError):
        frd.parse(str(path))
    # A static run has no NDTEMP: the thermal helper must say so, not invent one.
    path.write_text("    1C\n -4  DISP        4    1\n -5  D1          1    2    1    0\n"
                    " -1         1 1.00000E+00\n -3\n")
    assert frd.temperature(frd.parse(str(path))) == {}


# -- request validation -----------------------------------------------------
BASE = {"geometry": {"box_mm": [100, 10, 10]}, "mesh": {"size_mm": 5}, "material": "steel"}


def test_constraint_must_carry_a_temperature():
    with pytest.raises(ValueError) as ex:
        th._spec({**BASE, "constraints": [{"face": {"point": [0, 0, 0]}}],
                  "loads": [{"face": {"point": [100, 0, 0]}, "heat_flux_w_m2": 1000}]})
    assert "temperature_c" in str(ex.value)


def test_one_temperature_and_no_load_is_not_a_thermal_problem():
    with pytest.raises(ValueError) as ex:
        th._spec({**BASE, "constraints": [{"face": {"point": [0, 0, 0]}, "temperature_c": 20}]})
    assert "no heat is defined" in str(ex.value)


def test_two_held_temperatures_need_no_load():
    spec = th._spec({**BASE,
                     "constraints": [{"face": {"point": [0, 0, 0]}, "temperature_c": 100},
                                     {"face": {"point": [100, 0, 0]}, "temperature_c": 0}]})
    assert len(spec["constraints"]) == 2 and spec["loads"] == []


def test_flux_and_film_are_converted_to_mm_tonne_s_units():
    spec = th._spec({**BASE,
                     "constraints": [{"face": {"point": [0, 0, 0]}, "temperature_c": 100}],
                     "loads": [{"face": {"point": [100, 0, 0]}, "heat_flux_w_m2": 10000},
                               {"face": {"point": [0, 0, 10]},
                                "film": {"h_w_m2k": 1000, "sink_c": 20}}]})
    assert spec["loads"][0]["flux_mw"] == pytest.approx(10.0)          # mW/mm2
    assert spec["loads"][1]["film"]["h_mw"] == pytest.approx(1.0)      # mW/mm2K


def test_generation_is_accepted_as_a_load_item():
    spec = th._spec({**BASE,
                     "constraints": [{"face": {"point": [0, 0, 0]}, "temperature_c": 20}],
                     "loads": [{"heat_generation_w_m3": 1e6}]})
    assert spec["generation_mw"] == pytest.approx(1.0)                 # mW/mm3


def test_unknown_material_lists_the_available_ones():
    with pytest.raises(ValueError) as ex:
        th._material("unobtainium")
    assert "steel" in str(ex.value) and "copper" in str(ex.value)


def test_material_object_needs_a_positive_conductivity():
    with pytest.raises(ValueError):
        th._material({"k_w_mk": -3})


def test_probe_without_binaries_is_honest(monkeypatch):
    monkeypatch.setattr(th.shutil, "which", lambda name: None)
    out = th.probe(Config({"FEA_RUN_BENCHMARKS": "0"}))
    assert out["available"] is False and out["validated"] is False
    assert "missing ccx" in out["reason"] or "missing gmsh" in out["reason"]


# -- client -----------------------------------------------------------------
def test_thermal_without_a_worker_is_a_reason_not_a_500(monkeypatch):
    monkeypatch.delenv("FEA_WORKER_URL", raising=False)
    monkeypatch.delenv("FEA_WORKER_TOKEN", raising=False)
    code, body = fea3d.handle_post("/fea3d/thermal", {"a": 1})
    assert code == 200 and body["deployed"] is False and body["ok"] is False
    assert body.get("state") == "not_configured" and "not configured" in body["reason"]


def test_thermal_route_is_registered_through_the_small_module_hook(monkeypatch):
    import http_ext
    assert http_ext.known_post("/fea3d/thermal") is True
    monkeypatch.delenv("FEA_WORKER_URL", raising=False)
    monkeypatch.delenv("FEA_WORKER_TOKEN", raising=False)
    code, body = http_ext.handle_post("/fea3d/thermal", {})
    assert code == 200 and body["deployed"] is False


# -- the real thing ---------------------------------------------------------
needs_solver = pytest.mark.skipif(not (shutil.which("ccx") and shutil.which("gmsh")),
                                  reason="CalculiX and gmsh are not installed on this machine")


@needs_solver
def test_wall_conduction_benchmark():
    cfg = Config({"FEA_RUN_BENCHMARKS": "0", "FEA_MAX_ELEMENTS": "200000"})
    result = th._wall_conduction(cfg)
    assert abs(result["measured"] - result["reference"]) / result["reference"] < 0.02


@needs_solver
def test_wall_film_benchmark_uses_convection_not_a_held_temperature():
    cfg = Config({"FEA_RUN_BENCHMARKS": "0", "FEA_MAX_ELEMENTS": "200000"})
    result = th._wall_film(cfg)
    # 100 degC held, h = 1000 W/m2K, 100 mm of steel: the surface sits at 33.3 degC.
    assert abs(result["measured"] - result["reference"]) / result["reference"] < 0.03


@needs_solver
def test_wall_flux_benchmark_turns_a_flux_into_a_temperature():
    cfg = Config({"FEA_RUN_BENCHMARKS": "0", "FEA_MAX_ELEMENTS": "200000"})
    result = th._wall_flux(cfg)
    assert abs(result["measured"] - result["reference"]) / result["reference"] < 0.03


@needs_solver
def test_thermal_run_answers_with_a_balanced_field():
    cfg = Config({"FEA_RUN_BENCHMARKS": "0", "FEA_MAX_ELEMENTS": "200000"})
    out = th.run({"geometry": {"box_mm": [100, 10, 10]}, "mesh": {"size_mm": 5},
                  "material": "steel",
                  "constraints": [{"face": {"point": [0, 0, 0], "normal": [-1, 0, 0]},
                                   "temperature_c": 100},
                                  {"face": {"point": [100, 0, 0], "normal": [1, 0, 0]},
                                   "temperature_c": 0}]}, cfg)
    assert out["ok"] is True
    assert out["min_temperature_c"] == pytest.approx(0.0, abs=1e-3)
    assert out["max_temperature_c"] == pytest.approx(100.0, abs=1e-3)
    # Two held temperatures exchange heat between themselves: there is nothing to
    # balance against, and the answer says so instead of passing on zero.
    assert out["energy_balance"]["pass"] is None
    assert "nothing to balance" in out["energy_balance"]["reason"]
    assert out["convergence"]["converged"] is True
    assert len(out["surface"]["temperature"]) == len(out["surface"]["positions"]) // 3


@needs_solver
def test_thermal_run_balances_a_flux_against_the_support():
    cfg = Config({"FEA_RUN_BENCHMARKS": "0", "FEA_MAX_ELEMENTS": "200000"})
    out = th.run({"geometry": {"box_mm": [100, 10, 10]}, "mesh": {"size_mm": 5},
                  "material": "steel",
                  "constraints": [{"face": {"point": [0, 0, 0], "normal": [-1, 0, 0]},
                                   "temperature_c": 0}],
                  "loads": [{"face": {"point": [100, 0, 0], "normal": [1, 0, 0]},
                             "heat_flux_w_m2": 10000}]}, cfg)
    assert out["energy_balance"]["pass"] is True, out["energy_balance"]
    # 10 kW/m2 into 100 mm of steel: the far face arrives at q L / k = 20 degC.
    assert out["max_temperature_c"] == pytest.approx(20.0, abs=0.05)


# -- the documented request shape -------------------------------------------
def test_conditions_schema_maps_to_constraints_and_loads():
    spec = th._spec({
        "geometry": {"box_mm": [100, 10, 10]},
        "mesh": {"size_mm": 5},
        "material": "steel",
        "conditions": [
            {"face": {"point": [0, 0, 0], "normal": [-1, 0, 0]}, "type": "temperature", "T_C": 100},
            {"face": {"point": [100, 0, 0], "normal": [1, 0, 0]}, "type": "convection",
             "h_W_m2K": 10, "T_inf_C": 20},
        ],
    })
    assert spec["constraints"][0]["value_c"] == 100
    assert spec["loads"][0]["film"]["h_mw"] == 10 * th.W_M2K_TO_MW_MM2K
    assert spec["loads"][0]["film"]["sink_c"] == 20


def test_a_named_correlation_gives_the_geometric_mean_and_its_source():
    h, source = th._h_from("air_natural", None)
    assert h == pytest.approx((2.0 * 25.0) ** 0.5)
    assert "Incropera" in source and "geometric mean" in source


def test_an_unknown_correlation_lists_the_table():
    with pytest.raises(ValueError) as ex:
        th._h_from("air_magic", None)
    assert "air_natural" in str(ex.value)


def test_the_callers_own_h_wins_over_a_table_row():
    h, source = th._h_from("air_natural", 12.0)
    assert h == 12.0 and source == "given by the caller"


def test_material_source_is_kept_or_named_as_missing():
    out = th._material({"k_w_mk": 45, "source": "shield: datasheet 2019"})
    assert out["source"] == "shield: datasheet 2019"
    out = th._material({"k_w_mk": 45})
    assert "not stated" in out["source"]
    named = th._material("copper")
    assert named["k_w_mk"] == 385.0 and named["source"]


def test_a_condition_type_that_is_not_one_of_the_three_is_refused():
    with pytest.raises(ValueError) as ex:
        th._spec({"geometry": {"box_mm": [10, 10, 10]}, "mesh": {"size_mm": 2},
                       "material": "steel",
                       "conditions": [{"face": {"point": [0, 0, 0]}, "type": "radiation"}]})
    assert "temperature, heat_flux or convection" in str(ex.value)
