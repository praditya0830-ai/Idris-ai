"""IDRIS Layup (#16): CLT checked against Kaw's worked example, theory identities, and a deliberately overloaded case."""
import math

import numpy as np
import pytest

import solvers  # noqa: F401
from ace_core import registry as R
from physics import laminate as L
from solvers import laminate_clt as S

T300 = L.ply_material("T300/5208")


def test_q_matrix_matches_kaw_example_2_6():
    Q = L.q_matrix(T300) / 1000.0          # GPa
    assert Q[0, 0] == pytest.approx(181.8, abs=0.05)
    assert Q[0, 1] == pytest.approx(2.897, abs=0.001)
    assert Q[1, 1] == pytest.approx(10.35, abs=0.01)
    assert Q[2, 2] == pytest.approx(7.17, abs=0.001)


def test_benchmark_qbar_60_deg_matches_kaw_example_2_7():
    r = R.verify("laminate_clt")
    assert r["all_pass"], r["report"]


def test_symmetric_laminate_has_zero_B_and_quasi_isotropic_is_isotropic_in_plane():
    out = R.run("laminate_clt", S.QI)["outputs"]
    assert out["symmetric"] is True
    assert np.allclose(out["B_N"], 0.0, atol=1e-6)
    A = np.array(out["A_N_per_mm"])
    # [0/45/-45/90]s: A11 = A22, A16 = A26 = 0, A66 = (A11 - A12)/2 (in-plane isotropy)
    assert A[0, 0] == pytest.approx(A[1, 1], rel=1e-9)
    assert abs(A[0, 2]) < 1e-6 * A[0, 0] and abs(A[1, 2]) < 1e-6 * A[0, 0]
    assert A[2, 2] == pytest.approx((A[0, 0] - A[0, 1]) / 2, rel=1e-9)


def test_unidirectional_0_deg_ply_has_E1_as_Ex():
    out = R.run("laminate_clt", {"plies": [{"angle_deg": 0, "thickness_mm": 0.5}] * 4})["outputs"]
    assert out["effective"]["Ex_MPa"] == pytest.approx(T300["E1"], rel=1e-9)
    assert out["effective"]["Ey_MPa"] == pytest.approx(T300["E2"], rel=1e-9)
    assert out["effective"]["nuxy"] == pytest.approx(T300["nu12"], rel=1e-9)


def test_failure_criteria_give_exactly_one_at_the_uniaxial_strength():
    # sigma1 = Xt alone: max stress, Tsai-Hill and Tsai-Wu all give R = 1 (Tsai-Wu: F1 Xt + F11 Xt^2 = 1)
    for sig in ((T300["Xt"], 0, 0), (-T300["Xc"], 0, 0), (0, T300["Yt"], 0), (0, -T300["Yc"], 0), (0, 0, T300["S"])):
        r = L.strength_ratios(sig, T300)
        for k in ("max_stress", "tsai_hill", "tsai_wu"):
            assert r[k] == pytest.approx(1.0, rel=1e-9), (sig, k)


def test_strength_ratio_scales_with_load_for_a_single_stress():
    r1 = R.run("laminate_clt", {"plies": [{"angle_deg": 0, "thickness_mm": 1.0}], "Nx": 500.0,
                                "criterion": "max_stress"})["outputs"]["governing_ply"]["strength_ratio"]
    assert r1 == pytest.approx(1500.0 / 500.0, rel=1e-9)     # sigma1 = 500 MPa in a 1 mm ply, Xt = 1500


def test_deliberately_overloaded_laminate_fails():
    # wrong on purpose: 90 deg plies across the load carry it with the matrix (Yt = 40 MPa) -> 200 N/mm on 1 mm fails
    res = R.run("laminate_clt", {"plies": [{"angle_deg": 90, "thickness_mm": 0.5}] * 2, "Nx": 200.0})
    assert res["verdict"] == "FAIL"
    assert res["outputs"]["governing_ply"]["strength_ratio"] < 1.0


def test_quasi_isotropic_under_light_load_passes():
    res = R.run("laminate_clt", dict(S.QI, Nx=20.0))
    assert res["verdict"] == "PASS"


def test_no_load_is_not_judged_and_unknown_material_is_refused():
    res = R.run("laminate_clt", {"plies": [{"angle_deg": 0, "thickness_mm": 1}]})
    assert res["verdict"] != "PASS"
    bad = R.run("laminate_clt", {"plies": [{"angle_deg": 0, "thickness_mm": 1, "material": "unobtainium"}], "Nx": 1})
    assert bad["ok"] is False
    no_strength = R.run("laminate_clt", {"plies": [{"angle_deg": 0, "thickness_mm": 1,
                                                    "material": {"E1": 1e5, "E2": 1e4, "G12": 5e3, "nu12": 0.3}}],
                                         "Nx": 10})
    assert no_strength["verdict"] != "PASS"


def test_unsymmetric_laminate_is_flagged():
    res = R.run("laminate_clt", {"plies": [{"angle_deg": 0, "thickness_mm": 0.5}, {"angle_deg": 90, "thickness_mm": 0.5}],
                                 "Nx": 10})
    assert res["outputs"]["symmetric"] is False
    assert any("not symmetric" in w for w in res["warnings"])
