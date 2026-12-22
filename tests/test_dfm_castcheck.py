"""IDRIS Castcheck (#9): casting rows - cores along the pull, sharp inside corners, wall spread reported only."""
import solvers  # noqa: F401
from ace_core.http_routes import handle_post
from physics import dfm_part as dp
from solvers.dfm_part import _box_mesh
from tests.test_dfm_part import _c_bracket, _l_bracket


def _by_id(m):
    return {c["id"]: c for c in m["checks"]}


def test_a_cast_block_has_no_core_and_no_inside_corner():
    m = dp.measure({**_box_mesh(60, 40, 20), "process": "cast", "material": "aluminium"})
    r = _by_id(m)
    assert r["cast_core"]["status"] == "pass"
    assert r["cast_inside_corner"]["status"] == "not_checked" and r["cast_inside_corner"]["applicable"] is False
    assert r["cast_wall_spread"]["status"] == "not_checked" and r["cast_wall_spread"]["applicable"] is False


def test_a_sharp_inside_corner_warns_with_a_third_of_the_thicker_wall():
    # wrong on purpose: the L-bracket's inside corner is a sharp crease (R0)
    m = dp.measure({**_l_bracket(), "process": "cast", "material": "aluminium"})
    c = _by_id(m)["cast_inside_corner"]
    assert c["status"] == "warn" and c["value"] == 0.0
    assert abs(c["limit"] - m["wall"]["p75_mm"] / 3.0) < 1e-3
    assert "eFunda" in c["source"]
    assert m["ok"] is True                                   # a foundry guideline warns, never fails


def test_a_face_no_mold_half_reaches_needs_a_core_and_a_better_pull_removes_it():
    # wrong on purpose: pulled along z, the inner faces of the C (opening toward +x) sit between its arms
    m = dp.measure({**_c_bracket(), "process": "cast", "material": "aluminium", "pull_direction": [0, 0, 1]})
    core = _by_id(m)["cast_core"]
    assert core["status"] == "warn" and "core" in core["message"]
    # pulled along x, the opening faces the mold half and every face releases
    m = dp.measure({**_c_bracket(), "process": "cast", "material": "aluminium", "pull_direction": [1, 0, 0]})
    assert _by_id(m)["cast_core"]["status"] == "pass"


def test_cast_rows_only_for_cast():
    m = dp.measure({**_box_mesh(60, 40, 20), "process": "cnc", "material": "aluminium"})
    assert "cast_core" not in _by_id(m)


def test_route_gives_ok_with_warnings_for_a_sharp_corner():
    code, body = handle_post("/dfm/part", {**_l_bracket(), "process": "cast", "material": "aluminium"})
    assert code == 200 and body["verdict"] in ("OK_WITH_WARNINGS", "OK")
    assert body["verdict"] != "FAIL"
