"""IDRIS Carve (#17): the top88 reference, the deck, the energy reader and the rebuild; no CalculiX."""
import base64

import numpy as np
import pytest

from fea_worker.config import Config
from fea_worker.solvers import topology as tp


def test_q4_matrix_is_symmetric_with_three_rigid_modes():
    KE = tp.ke_q4()
    assert np.allclose(KE, KE.T)
    w = np.linalg.eigvalsh(KE)
    assert (np.abs(w) < 1e-10).sum() == 3 and (w > -1e-10).all()


def test_edof_order_is_top88():
    p = tp.mbb(2, 1)
    # element 0: lower-left node 1, lower-right node 3, upper-right 2, upper-left 0
    assert p.edof()[0].tolist() == [2, 3, 6, 7, 4, 5, 0, 1]


def test_mbb_supports_and_load():
    p = tp.mbb(60, 20)
    assert len(p.fixed) == 22 and p.loads == {1: -1.0}
    assert 2 * p.node(60, 20) + 1 in p.fixed


def test_top88_keeps_the_volume_and_lowers_compliance():
    x, hist = tp.top88(tp.mbb(30, 10), 0.5, 1.5, 15)
    assert x.mean() == pytest.approx(0.5, abs=2e-3)
    assert hist[-1] < 0.35 * hist[0] and ((x < 0.1) | (x > 0.9)).mean() > 0.25


def test_l_bracket_void_stays_empty():
    p = tp.l_bracket(20, 8)
    x, _ = tp.top88(p, 0.4, 1.5, 8)
    assert np.all(x[p.passive] == 0.0) and len(p.passive) == 12 * 12


def test_energy_reader_last_block():
    text = (" internal energy (element) for set EALL and time  0.1E+01\n\n"
            "      1  2.5E-01\n      2  1.0E-01\n\n")
    assert tp.element_energies(text, 2).tolist() == [0.25, 0.1]
    with pytest.raises(ValueError):
        tp.element_energies(text, 3)


def test_deck_has_cps4_one_material_per_element(tmp_path):
    p = tp.mbb(2, 1)
    path = tmp_path / "c.inp"
    tp.write_deck(str(path), p, np.array([1.0, 0.5]), thickness=5.0)
    t = path.read_text()
    assert "*ELEMENT, TYPE=CPS4, ELSET=EALL\n1, 2, 4, 3, 1" in t
    assert "*MATERIAL, NAME=M2\n*ELASTIC\n0.5, 0.3\n*SOLID SECTION, ELSET=E2, MATERIAL=M2\n5" in t
    assert "1, 2, -1" in t and "ELSE" in t


def test_rebuild_extrudes_kept_squares_only():
    p = tp.mbb(2, 1)
    stl, kept = tp.rebuild_stl(p, np.array([0.9, 0.2]), 5.0)
    assert kept == 1 and stl.count("facet normal") == 12


def test_request_needs_supports_loads_and_volume(monkeypatch):
    base = {"domain": {"width_mm": 120, "height_mm": 40, "thickness_mm": 5, "nelx": 30},
            "supports": [{"edge": "left", "dofs": [1, 2]}],
            "loads": [{"point_mm": [120, 20], "force_n": [0, -1000]}],
            "material": "steel", "volume_fraction": 0.4}
    p, scale, t, loads = tp._problem_from(base)
    assert (p.nelx, p.nely, scale) == (30, 10, 4.0) and sum(loads.values()) == -1000
    with pytest.raises(ValueError, match="supports"):
        tp._problem_from(dict(base, supports=[]))
    monkeypatch.setattr(tp, "_gate", lambda cfg, force=False: {"validated": False, "reason": "x"})
    assert tp.run(base, Config({}))["verdict"] == "not_checked"
