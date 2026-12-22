"""IDRIS Joint (#1): the deck, the stop classifier and the request checks; no CalculiX here.

Tie against one block, Hertz line contact, the bolted joint against C and the
unsupported case run on the real CalculiX in CI (python3 -m fea_worker.bench joint).
"""
import numpy as np
import pytest

from fea_worker.config import Config
from fea_worker.solvers import joint


def test_classifier_reads_calculix_words():
    assert joint.classify("*ERROR in spooles: zero pivot", 1) == "singular"
    assert joint.classify("*ERROR: increment size smaller than minimum", 0) == "not_converged"
    assert joint.classify("no convergence; cutback\n Job finished", 0) is None
    assert joint.classify("*ERROR reading *TIE", 0) == "failed"
    assert joint.classify("Job finished", 0) is None
    assert joint.classify("something", 0) == "failed"


class _M:
    order = 2

    def __init__(self):
        self.nodes = np.zeros((20, 3))
        self.tets = np.array([list(range(10)), list(range(10, 20))])
        self.body_of_element = np.array([0, 1])

    def element_faces(self, tris):
        return [(int(t), 1) for t in tris]


def test_deck_has_two_bodies_tie_contact_and_two_steps(tmp_path):
    path = tmp_path / "j.inp"
    joint.write_deck(str(path), _M(), [{"E_mpa": 1, "nu": 0.3, "alpha_per_k": 1e-5}, {"E_mpa": 2, "nu": 0.3}],
                     [{"boundary": [{"nodes": [0], "dofs": [1, 2, 3]}], "temperatures": {0: -10.0},
                       "reference_c": 0.0},
                      {"boundary": [{"nodes": [0], "dofs": [1, 2, 3]}], "cloads": {5: [0, 0, 7.0]},
                       "temperatures": {0: -10.0}}],
                     ties=[{"slave": [1], "master": [0], "tol": 0.1}],
                     contacts=[{"slave": [1], "master": [0], "friction": 0.2, "slope": 1e6}])
    t = path.read_text()
    assert "*ELEMENT, TYPE=C3D10, ELSET=EB1" in t and "ELSET=EB2" in t
    assert "*TIE, NAME=T1, POSITION TOLERANCE=0.1\nTS1, TM1" in t
    assert "*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR\n1000000" in t
    assert "*FRICTION\n0.2, 100000" in t
    assert "*CONTACT PAIR, INTERACTION=SI1, TYPE=SURFACE TO SURFACE\nCS1, CM1" in t
    assert t.count("*STEP") == 2 and "*EXPANSION" in t and t.count("*EXPANSION") == 1
    assert "*INITIAL CONDITIONS, TYPE=TEMPERATURE\nNALL, 0" in t
    assert "*CLOAD, OP=NEW\n6, 3, 7" in t and "*CONTACT FILE\nCSTR" in t


def test_run_needs_two_bodies_and_joins():
    with pytest.raises(ValueError, match="at least two"):
        joint.run({"bodies": [{"box_mm": [1, 1, 1], "size_mm": 1, "material": "steel"}]}, Config({}))
    with pytest.raises(ValueError, match="joins"):
        joint.run({"bodies": [{"box_mm": [1, 1, 1], "size_mm": 1, "material": "steel"}] * 2}, Config({}))


def test_run_is_not_checked_until_the_gate_passes(monkeypatch):
    monkeypatch.setattr(joint, "_gate", lambda cfg, force=False: {"validated": False, "reason": "x"})
    out = joint.run({"bodies": [{"box_mm": [1, 1, 1], "size_mm": 1, "material": "steel"}] * 2,
                     "joins": [{"bodies": [0, 1], "type": "tie"}]}, Config({}))
    assert out["verdict"] == "not_checked" and out["ok"] is False


def test_bolt_reference_is_shigley_spring_picture():
    E, L = 210000.0, 20.0
    kb, km = E * 4 / L, E * 27 / L
    C = kb / (kb + km)
    assert C == pytest.approx(4 / 31)
