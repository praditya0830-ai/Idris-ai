"""P0-C of 12 Dec 2026: the cantilever-plate gate, on the same path `/part-check` uses.

Plate 100 x 40 x 3 mm, S235 (E 210 000 MPa, nu 0.3), fully clamped at x = 0, 50 N in -Z spread over the face at
x = 100. The numbers below are not this code's own: each has its source, and the band says which hand calculation
it brackets.

    tip deflection      0.803 - 0.900 mm   beam 0.882 mm (PL^3/3EI) + 2 %; plate strip with E/(1-nu^2) 0.803 mm
    sigma_xx at x = 50  41.7 MPa +- 10 %   6F(L-x)/(b t^2) = 6 * 50 * 50 / (40 * 9)
    max von Mises       reported, not judged: the clamp edge is singular, so it rises with the mesh
    equilibrium         < 1 %              the reactions must sum to the applied 50 N
    convergence         < 5 %              the worker's own two-mesh study

The test runs only where CalculiX and gmsh are installed (the worker, locally or in CI). Where they are not, it
SKIPS with that reason and says so; it never passes on a mock, because a mocked solve proves nothing about the gate.
The same result is written up in `docs/fea-loop-first-solve.md`.

What this gate does NOT check: sigma_xx at x = 50 mm. The worker returns the surface von Mises field, not a stress
tensor at a chosen point, so that column is `not_checked` in the document instead of being claimed here.
"""
import math
import os
import shutil

import pytest

import fea3d
from physics import part_fea as pf

PLATE = (100.0, 40.0, 3.0)          # length, width, thickness (mm)
LOAD_N = 50.0
E_MPA, NU, SY_MPA = 210000.0, 0.3, 235.0

TIP_MIN, TIP_MAX = 0.803, 0.900     # plate strip .. beam + 2 %
SIGMA_X50_MPA = 41.7                # 6F(L-x)/(b t^2) at x = 50


def _plate_payload():
    from assembly3d import build_box
    v, f = build_box(0.0, PLATE[0], 0.0, PLATE[1], 0.0, PLATE[2])
    return {"positions": [float(x) for x in v.reshape(-1)], "indices": [int(i) for i in f.reshape(-1)],
            "material": "steel", "E_MPa": E_MPA, "nu": NU, "yield_MPa": SY_MPA,
            "supports": [{"where": {"plane": "x", "side": "min"}}],
            "loads": [{"force_N": [0.0, 0.0, -LOAD_N], "where": {"plane": "x", "side": "max"}}],
            "element_size_mm": 4.0, "design_factor": 2.0, "engine": "calculix"}


def _worker_ready():
    url = (os.environ.get("FEA_WORKER_URL") or "").strip()
    token = (os.environ.get("FEA_WORKER_TOKEN") or "").strip()
    if not url or not token:
        return False, "FEA_WORKER_URL and FEA_WORKER_TOKEN are not set, so no CalculiX worker answered"
    return True, ""


def test_the_hand_calculation_behind_the_band():
    """The band itself, in one place: no solver, just the two hand numbers the gate brackets."""
    L, b, t, F = PLATE[0], PLATE[1], PLATE[2], LOAD_N
    beam = F * L ** 3 / (3 * E_MPA * (b * t ** 3 / 12.0))
    strip = F * L ** 3 * (1 - NU ** 2) / (3 * E_MPA * (b * t ** 3 / 12.0))
    assert math.isclose(beam, 0.8819, rel_tol=2e-3), beam
    assert math.isclose(strip, 0.8025, rel_tol=2e-3), strip
    assert math.isclose(6 * F * (L / 2.0) / (b * t ** 2), SIGMA_X50_MPA, rel_tol=1e-3)
    assert TIP_MIN - 1e-3 <= strip <= TIP_MAX and TIP_MIN <= beam * 1.02 <= TIP_MAX


def test_the_plate_gate_on_calculix():
    ready, why = _worker_ready()
    if not ready:
        pytest.skip(why)
    from solvers import part_fea as spart
    got, note = spart._calculix(_plate_payload(), lambda *a, **k: None)
    if got is None:
        pytest.skip(f"the CalculiX worker did not answer: {note}")
    o = got["outputs"]
    assert o["engine"] == "calculix" and o["element_type"] == "C3D10"
    # 1) tip deflection inside the band the two hand calculations bracket
    assert TIP_MIN <= o["max_displacement_mm"] <= TIP_MAX, o["max_displacement_mm"]
    # 2) the reactions balance the 50 N load
    assert abs(o["equilibrium_error"]) < 0.01, o["equilibrium"]
    # 3) two mesh sizes agree within 5 %
    assert o["convergence"]["converged"] is True, o["convergence"]
    # 4) the peak von Mises is reported and NOT judged (the clamp edge is singular)
    assert o["max_von_mises_MPa"] > 0
    assert o["screening"] is False
    # 5) sigma_xx at x = 50 mm is not something this path returns: say so instead of claiming it
    assert "sigma_xx" not in {k.lower() for k in o}
