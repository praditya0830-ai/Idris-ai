"""Layup on CalculiX: the worker's CLT equals physics/laminate.py, and the shell deck; no CalculiX here."""
import re

import numpy as np
import pytest

from fea_worker.solvers import layup_shell as ls
from physics import laminate


def test_worker_clt_equals_physics_laminate():
    plies = [(0, 0.125), (45, 0.125), (-45, 0.125), (90, 0.125)]
    _, _, A, B, D = ls.clt(plies, ls.T300, np.array([10.0, 0, 0]))
    ref = laminate.abd([{"angle": a, "thickness": t} for a, t in plies], [laminate.MATERIALS["T300/5208"]] * 4) \
        if hasattr(laminate, "MATERIALS") else None
    if ref is None:
        pytest.skip("physics.laminate has no MATERIALS table")
    assert np.allclose(A, ref["A"]) and np.allclose(B, ref["B"]) and np.allclose(D, ref["D"])


def test_unsymmetric_bends_and_reverses():
    e1, k1, *_ = ls.clt([(0, 0.125), (90, 0.125)], ls.T300, np.array([10.0, 0, 0]))
    e2, k2, *_ = ls.clt([(90, 0.125), (0, 0.125)], ls.T300, np.array([10.0, 0, 0]))
    assert k1[0] == pytest.approx(-k2[0]) and abs(k1[0]) > 0 and e1[0] == pytest.approx(e2[0])


def test_plate_mesh_s8r_counts():
    nodes, els, ids = ls.plate_mesh(100.0, 10)
    assert len(els) == 100 and len(nodes) == 21 * 21 - 100
    assert nodes[ids[(10, 10)]] == (0.0, 0.0, 0.0)


def test_deck_composite_and_edge_forces_sum(tmp_path):
    p = tmp_path / "l.inp"
    ls.write_deck(str(p), 100.0, 10, [(0, 0.125), (90, 0.125)], ls.T300, (10.0, 0.0, 0.0))
    t = p.read_text()
    assert "*SHELL SECTION, ELSET=EALL, COMPOSITE\n0.125, , PLY, OR0\n0.125, , PLY, OR1" in t
    assert "*ELASTIC, TYPE=ENGINEERING CONSTANTS" in t and "*ELEMENT, TYPE=S8R" in t
    forces = [float(m.group(1)) for m in re.finditer(r"^\d+, 1, (\S+)$", t, re.M)]
    assert sum(f for f in forces if f > 0) == pytest.approx(1000.0) and sum(forces) == pytest.approx(0.0, abs=1e-9)
