"""P0-C of 12 Dec 2026: the cantilever-plate gate, on the same path `/part-check` uses.

Plate 100 x 40 x 3 mm, S235 (E 210 000 MPa, nu 0.3), fully clamped at x = 0, 50 N in -Z spread over the face at
x = 100. The numbers below are not this code's own: each has its source, and the band says which hand calculation
it brackets.

    tip deflection      0.803 - 0.900 mm   beam 0.882 mm (PL^3/3EI) + 2 %; plate strip with E/(1-nu^2) 0.803 mm
    von Mises at        41.7 MPa +- 10 %  6F(L-x)/(b t^2) = 6 * 50 * 50 / (40 * 9), read at the top-surface node
      (50, 20, 3)                          nearest (50, 20, 3)
    max von Mises       reported, not judged: the clamp edge is singular, so it rises with the mesh
    equilibrium         < 1 %              the reactions must sum to the applied 50 N
    convergence         < 5 %              the worker's own two-mesh study

The 1.5 mm element size is the review's (13 Dec 2026): two elements through the 3 mm thickness, where 4 mm gave
less than one.

The test runs only where CalculiX and gmsh are installed (the worker, locally or in CI). Where they are not, it
SKIPS with that reason and says so; it never passes on a mock, because a mocked solve proves nothing about the
gate. In the CI job it is run with `IDRIS_FEA_GATE_STRICT=1`, where a skip is a FAILURE: a gate that cannot run is
not a gate that passed. The same result is written up in `docs/fea-loop-first-solve.md`.
"""
import math
import os

import numpy as np
import pytest

PLATE = (100.0, 40.0, 3.0)          # length, width, thickness (mm)
LOAD_N = 50.0
E_MPA, NU, SY_MPA = 210000.0, 0.3, 235.0
ELEMENT_MM = 1.5                    # two elements through the 3 mm thickness

TIP_MIN, TIP_MAX = 0.803, 0.900     # plate strip .. beam + 2 %
SIGMA_X50_MPA = 41.7                # 6F(L-x)/(b t^2) at x = 50
SIGMA_X50_TOL = 0.10
READ_AT = (50.0, 20.0, 3.0)         # mid-span, mid-width, top surface


def _plate_payload():
    from assembly3d import build_box
    v, f = build_box(0.0, PLATE[0], 0.0, PLATE[1], 0.0, PLATE[2])
    return {"positions": [float(x) for x in v.reshape(-1)], "indices": [int(i) for i in f.reshape(-1)],
            "material": "steel", "E_MPa": E_MPA, "nu": NU, "yield_MPa": SY_MPA,
            "supports": [{"where": {"plane": "x", "side": "min"}}],
            "loads": [{"force_N": [0.0, 0.0, -LOAD_N], "where": {"plane": "x", "side": "max"}}],
            "element_size_mm": ELEMENT_MM, "design_factor": 2.0, "engine": "calculix"}


def _strict():
    """The CI job sets this: there, a gate that cannot run is a gate that failed."""
    return (os.environ.get("IDRIS_FEA_GATE_STRICT") or "").strip() == "1"


def _worker_ready():
    url = (os.environ.get("FEA_WORKER_URL") or "").strip()
    token = (os.environ.get("FEA_WORKER_TOKEN") or "").strip()
    if not url or not token:
        return False, "FEA_WORKER_URL and FEA_WORKER_TOKEN are not set, so no CalculiX worker answered"
    return True, ""


def _no_worker(why):
    if _strict():
        pytest.fail(why)            # strict: a skip here counts as a failure
    pytest.skip(why)


def _von_mises_at(surface, point):
    """The surface von Mises at the node nearest `point`, with that node's coordinates and its distance."""
    pos = np.asarray(surface["positions"], float).reshape(-1, 3)
    von = np.asarray(surface["von_mises"], float)
    target = np.asarray(point, float)
    distance = np.linalg.norm(pos - target, axis=1)
    i = int(np.argmin(distance))
    return float(von[i]), [float(v) for v in pos[i]], float(distance[i])


def test_the_hand_calculation_behind_the_band():
    """The band itself, in one place: no solver, just the two hand numbers the gate brackets."""
    L, b, t, F = PLATE[0], PLATE[1], PLATE[2], LOAD_N
    beam = F * L ** 3 / (3 * E_MPA * (b * t ** 3 / 12.0))
    strip = F * L ** 3 * (1 - NU ** 2) / (3 * E_MPA * (b * t ** 3 / 12.0))
    assert math.isclose(beam, 0.8819, rel_tol=2e-3), beam
    assert math.isclose(strip, 0.8025, rel_tol=2e-3), strip
    assert math.isclose(6 * F * (L / 2.0) / (b * t ** 2), SIGMA_X50_MPA, rel_tol=1e-3)
    assert TIP_MIN - 1e-3 <= strip <= TIP_MAX and TIP_MIN <= beam * 1.02 <= TIP_MAX


def test_the_reading_point_is_on_the_top_surface_at_mid_span():
    """(50, 20, 3) is mid-span, mid-width, on the loaded side: where sigma_xx has a hand value and no singularity."""
    assert READ_AT == (PLATE[0] / 2.0, PLATE[1] / 2.0, PLATE[2])


def test_the_plate_gate_on_calculix():
    ready, why = _worker_ready()
    if not ready:
        _no_worker(why)
    from solvers import part_fea as spart
    got, note = spart._calculix(_plate_payload(), lambda *a, **k: None)
    if got is None:
        _no_worker(f"the CalculiX worker did not answer: {note}")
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
    # 5) at mid-span the stress is read and compared. The state there is very nearly uniaxial bending about y, so
    #    von Mises ~ |sigma_xx|; a 10 % band covers what little sigma_yy and tau leave. This is the number the
    #    deflection band cannot see: a mesh that is too stiff under-reads both, and this one is anchored to 6F(L-x)/(b t^2).
    vm, at, distance = _von_mises_at(o["surface"], READ_AT)
    assert distance <= ELEMENT_MM, f"the nearest surface node is {distance:.2f} mm from {READ_AT}"
    assert SIGMA_X50_MPA * (1 - SIGMA_X50_TOL) <= vm <= SIGMA_X50_MPA * (1 + SIGMA_X50_TOL), \
        f"von Mises {vm:.2f} MPa at {at} mm, band {SIGMA_X50_MPA} +- {SIGMA_X50_TOL * 100:.0f} %"
