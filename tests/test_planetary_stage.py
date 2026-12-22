"""IDRIS Geartrain (#5): one planetary stage - exact geometry, hand-checked stresses, deliberate wrong cases."""
import math

import pytest

import solvers  # noqa: F401
from ace_core import registry as R
from physics import gears as G
from physics import planetary as P
from physics.toothform import tooth_form
from solvers.planetary_stage import EX


def _check(res, start):
    return [c for c in res["checks"] if c["name"].startswith(start)][0]


def test_benchmark_geometry():
    r = R.verify("planetary_stage")
    assert r["all_pass"], r["report"]


def test_example_passes_what_is_checked_and_names_what_is_not():
    res = R.run("planetary_stage", EX)
    assert res["verdict"] == "OK_WITH_WARNINGS"          # ring bending + scuffing are not_checked, never hidden
    assert _check(res, "scuffing")["status"] == "not_checked"
    assert _check(res, "bending SF ring")["status"] == "not_checked"


def test_contact_stress_matches_the_hand_formula():
    r = P.rate(60.0, 12000.0, 1.5, 24, 36, 3, 30.0, material="AMS6265", q_v=10, k_gamma=1.15)
    t_sun = 9549.0 * 60 / 12000
    ft = 2000 * t_sun / (1.5 * 24 * 3)
    n_rel = 12000 - 12000 / 5
    v = math.pi * 1.5 * 24 * n_rel / 60000
    k = G.K_A * P.kv_agma(v, 10) * G.K_M * 1.15
    eps = G.contact_ratio(1.5, 24, 36)
    u = 36 / 24
    sh = G.ZE * G.ZH * G.contact_ratio_factor(eps) * math.sqrt(k * ft / (30 * 1.5 * 24) * (u + 1) / u)
    assert r["meshes"][0]["sigma_H_MPa"] == pytest.approx(sh, rel=1e-9)
    assert r["mesh_velocity_ms"] == pytest.approx(v, rel=1e-9)


def test_internal_mesh_is_less_stressed_than_external():
    r = P.rate(60.0, 12000.0, 1.5, 24, 36, 3, 30.0, q_v=10)
    assert r["meshes"][1]["sigma_H_MPa"] < r["meshes"][0]["sigma_H_MPa"]


def test_planet_bending_carries_the_reversed_load_factor():
    r = P.rate(60.0, 12000.0, 1.5, 24, 36, 3, 30.0, q_v=10)
    sp = r["meshes"][0]
    lim = G.GEAR_MATERIALS["AMS6265"]["sigma_F_lim"] * G.Y_ST
    assert sp["sf_bending_planet"] == pytest.approx(lim * 0.7 / sp["sigma_F_planet_MPa"], rel=1e-9)


def test_unequal_spacing_fails():
    # wrong on purpose: z_s 25, z_p 36 -> z_r 97, (25 + 97)/3 = 40.67, planets cannot be spaced equally
    res = R.run("planetary_stage", dict(EX, z_sun=25, ratio=None))
    assert _check(res, "equal planet spacing")["status"] == "fail"
    assert res["verdict"] == "FAIL"


def test_too_many_planets_collide():
    # wrong on purpose: 6 planets of 36 teeth around a 24-tooth sun overlap
    res = R.run("planetary_stage", dict(EX, planets=6, ratio=None))
    assert _check(res, "gap between neighbouring planets")["status"] == "fail"


def test_mesh_above_the_kv_limit_is_not_checked():
    res = R.run("planetary_stage", dict(EX, gear_quality_qv=6, sun_rpm=30000.0))
    assert _check(res, "contact SF sun-planet")["status"] == "not_checked"
    assert res["verdict"] != "PASS"


def test_assumed_k_gamma_is_said():
    p = {k: v for k, v in EX.items() if k != "k_gamma"}
    assert any("K_gamma 1.15 is an assumption" in w for w in R.run("planetary_stage", p)["warnings"])
