"""Trochoidal root of a hobbed spur gear (ISO 53 profile A rack), 23 Dec 2026. Pure geometry: no kernel needed."""
import math

import pytest

from geometry import gearbox_occt as G


def _psi(m, z, x, r):
    g = G.gear_geometry(m, z, 20.0, x)
    a = g["alpha"]
    return math.pi / (2 * z) + 2 * x * math.tan(a) / z + G._inv(a) - G._inv(math.acos(g["rb"] / r))


@pytest.mark.parametrize("z,x", [(19, 0.0), (54, 0.0), (30, 0.3), (100, 0.0)])
def test_above_the_form_radius_the_flank_is_the_exact_involute(z, x):
    r = G.root_profile(2.5, z, x)
    above = [(rr, t) for rr, t in zip(r["radii"], r["half_angle"]) if rr >= r["form_radius"]]
    assert above and max(abs(t - _psi(2.5, z, x, rr)) for rr, t in above) < 1e-12


def test_form_radius_is_where_the_lowest_flank_point_leaves_the_line_of_action():
    m, z = 2.5, 19
    g = G.gear_geometry(m, z)
    h_f = 1.25 * m - 0.38 * m * (1 - math.sin(g["alpha"]))     # depth of the round/flank tangent point
    expect = math.hypot(g["rb"], g["rp"] * math.sin(g["alpha"]) - h_f / math.sin(g["alpha"]))
    assert abs(G.root_profile(m, z)["form_radius"] - expect) < 1e-9


@pytest.mark.parametrize("z,x,under", [(12, 0.0, True), (14, 0.0, True), (17, 0.0, True), (18, 0.0, False),
                                       (19, 0.0, False), (12, 0.5, False)])
def test_undercut_follows_the_rack_flank_depth(z, x, under):
    # h_F = 1.0 m for profile A, so z_min = 2 h_F / (m sin^2 20) = 17.1; a positive shift removes it
    assert G.root_profile(2.5, z, x)["undercut"] is under


def test_the_root_starts_on_the_root_circle_and_the_fillet_is_below_the_form_radius():
    r = G.root_profile(2.5, 19)
    g = G.gear_geometry(2.5, 19)
    assert r["radii"][0] == g["rf"]
    fil = [(rr, t) for rr, t in zip(r["radii"], r["half_angle"]) if rr < r["form_radius"]]
    assert len(fil) >= 5
    # the fillet keeps the tooth at least as thick as the involute would be extended down to the same radius
    assert all(t >= _psi(2.5, 19, 0.0, rr) - 1e-9 for rr, t in fil if rr >= g["rb"])


def test_a_tooth_that_comes_to_a_point_is_refused():
    with pytest.raises(G.Refused):
        G.root_profile(2.5, 8, 1.2)


@pytest.mark.parametrize("z,x", [(18, 0.0), (19, 0.0), (54, 0.0), (100, 0.0), (12, 0.5), (9, 0.6)])
def test_without_undercut_the_fillet_ends_exactly_on_the_involute_at_the_form_radius(z, x):
    r = G.root_profile(2.5, z, x)
    rr, th = r["fillet"][-1]
    assert abs(rr - r["form_radius"]) < 1e-9
    assert abs(th - (math.pi / z - _psi(2.5, z, x, rr))) < 1e-9


def test_the_root_circle_is_covered_by_the_rack_tip_over_u_c_over_r_p():
    # the flat tip generates the root circle where it touches it (under the pitch point): half angle u_c / r_p
    m, z = 2.5, 19
    g = G.gear_geometry(m, z)
    w = (math.pi / z - math.pi / (2 * z)) * g["rp"]
    v_c = -1.25 * m + 0.38 * m
    u_c = w + v_c * math.tan(g["alpha"]) - 0.38 * m / math.cos(g["alpha"])
    assert abs(G.root_profile(m, z)["fillet"][0][1] - u_c / g["rp"]) < 1e-12
