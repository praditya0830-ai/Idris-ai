"""IDRIS Yield (#13): hand calculations, the exact elastica and the deck; no CalculiX here."""
import math

import numpy as np
import pytest

from fea_worker.config import Config
from fea_worker.solvers import nonlinear_static as nl


def test_hardening_slope_from_tangent_modulus():
    assert nl.hardening_slope(210000, 2100) == pytest.approx(210000 * 2100 / 207900)
    assert nl.hardening_slope(210000, 0) == 0
    with pytest.raises(ValueError):
        nl.hardening_slope(210000, 210000)


def test_bilinear_stress_hand_calculation():
    E, sy, Et = 210000.0, 250.0, 2100.0
    assert nl.bilinear_stress(E, sy, Et, 0.001) == pytest.approx(210.0)
    # past yield the total-strain line has slope E_t: sigma = sy + Et (eps - sy/E)
    eps = 0.005
    assert nl.bilinear_stress(E, sy, Et, eps) == pytest.approx(sy + Et * (eps - sy / E))


def test_elastica_small_load_is_linear_theory():
    _, x, y = nl.elastica(0.01)
    assert y == pytest.approx(0.01 / 3, rel=1e-3) and x == pytest.approx(1.0, abs=1e-4)


def test_elastica_matches_bisshopp_table():
    # Bisshopp, Q. Appl. Math. 30 (1973), Table I, exact column x/l: B 1.90 -> 0.85, B 3.13 -> 0.73
    assert nl.elastica(1.90)[1] == pytest.approx(0.85, abs=0.005)
    assert nl.elastica(3.13)[1] == pytest.approx(0.73, abs=0.006)
    assert nl.elastica(1.0)[2] == pytest.approx(0.3017, abs=2e-4)


class _M:
    order = 2
    nodes = np.zeros((10, 3))
    tets = np.array([list(range(10))])


def test_deck_writes_plastic_points_and_nlgeom(tmp_path):
    p = tmp_path / "j.inp"
    nl.write_deck(str(p), _M(), {"E_mpa": 210000, "nu": 0.3, "yield_mpa": 250, "tangent_mpa": 2100},
                  [{"nodes": [0], "dofs": [1, 2, 3]}], {3: [0, 0, -5.0]}, nlgeom=True)
    t = p.read_text()
    H = 210000 * 2100 / 207900
    assert "*PLASTIC\n250, 0.0\n%s, 1.0" % ("%.9g" % (250 + H)) in t
    assert "*STEP, NLGEOM, INC=100" in t and "S, PEEQ" in t and "4, 3, -5" in t


def test_perfectly_plastic_has_one_point():
    p_text = []

    class P:
        pass
    import tempfile, os
    path = os.path.join(tempfile.mkdtemp(), "j.inp")
    nl.write_deck(path, _M(), {"E_mpa": 210000, "nu": 0.3, "yield_mpa": 250, "tangent_mpa": 0},
                  [{"nodes": [0], "dofs": [1]}], {}, nlgeom=False)
    t = open(path).read()
    assert "*PLASTIC\n250, 0.0\n*SOLID" in t and "NLGEOM" not in t


def test_material_needs_a_tangent_modulus():
    with pytest.raises(ValueError, match="tangent_mpa"):
        nl._material({"E_mpa": 210000, "nu": 0.3, "yield_mpa": 250})


def test_classify_collapse_words():
    assert nl.classify("*ERROR: increment size smaller than minimum", 0) == "not_converged"
    assert nl.classify("ok\n Job finished", 0) is None
    assert nl.classify("no convergence; cutback\n Job finished", 0) is None


def test_run_is_not_checked_until_the_gate_passes(monkeypatch):
    monkeypatch.setattr(nl, "_gate", lambda cfg, force=False: {"validated": False, "reason": "x"})
    out = nl.run({"box_mm": [100, 5, 5], "mesh": {"size_mm": 2.5},
                  "material": {"E_mpa": 210000, "nu": 0.3, "yield_mpa": 250, "tangent_mpa": 0},
                  "constraints": [{"face": {"point": [0, 2, 2], "normal": [-1, 0, 0]}}],
                  "loads": [{"face": {"point": [100, 2, 2], "normal": [1, 0, 0]}, "force_n": [0, 0, -100]}]},
                 Config({}))
    assert out["verdict"] == "not_checked"
