"""IDRIS Shopfloor (#8): one shop's own limits replace the general guideline and are judged for that shop."""
import pytest

import solvers  # noqa: F401
from ace_core.http_routes import handle_post
from physics import dfm_part as dp, shop_profile as SP
from solvers.dfm_part import PLATE, _box_mesh
from tests.test_dfm_part import _l_bracket


def _by_id(m):
    return {c["id"]: c for c in m["checks"]}


def test_without_a_profile_nothing_changes():
    m = dp.measure({**_l_bracket(), "process": "cnc", "material": "aluminium"})
    assert m["shop_profile"] is None
    assert _by_id(m)["tool_reach"]["status"] == "warn"         # the general 4x guideline still only warns


def test_the_shops_reach_limit_fails_the_part_for_that_shop():
    # wrong on purpose for this shop: 55 mm deep with a 6 mm cutter is 9.2 x D, the shop says 6 x D at most
    sp = {"name": "Bengkel A", "min_tool_diameter_mm": 6.0, "max_reach_ratio": 6.0}
    m = dp.measure({**_l_bracket(), "process": "cnc", "material": "aluminium", "shop_profile": sp})
    r = _by_id(m)["tool_reach"]
    assert r["status"] == "fail" and r["limit"] == 6.0 and "Bengkel A" in r["message"]
    assert r["source_status"] == "shop"
    assert m["ok"] is False


def test_a_shop_with_long_reach_tools_passes_the_same_part():
    sp = {"name": "Bengkel B", "min_tool_diameter_mm": 6.0, "max_reach_ratio": 10.0}
    m = dp.measure({**_l_bracket(), "process": "cnc", "material": "aluminium", "shop_profile": sp})
    assert _by_id(m)["tool_reach"]["status"] == "pass"


def test_the_shops_minimum_wall_is_judged_not_warned():
    thin = {**_box_mesh(40, 40, 0.8), "process": "cnc", "material": "aluminium"}
    m = dp.measure(dict(thin, shop_profile={"name": "S", "min_wall_mm": 1.5}))
    w = _by_id(m)["min_wall"]
    assert w["status"] == "fail" and w["limit"] == 1.5 and "shop profile 'S'" in w["source"]
    ok = dp.measure(dict(thin, shop_profile={"name": "S", "min_wall_mm": 0.5}))
    assert _by_id(ok)["min_wall"]["status"] == "pass"


def test_holes_are_checked_against_the_shops_drills():
    p = dict(PLATE, holes=[{"d": 6.0}, {"d": 6.6}],
             shop_profile={"name": "S", "drill_sizes_mm": [3.3, 5.0, 6.0, 6.8, 8.5]})
    d = _by_id(dp.measure(p))["drill_size"]
    assert d["status"] == "fail" and d["diameters_mm"] == [6.6]
    p["holes"] = [{"d": 6.0}, {"d": 6.8}]
    assert _by_id(dp.measure(p))["drill_size"]["status"] == "pass"


def test_machine_travel_allows_turning_the_part():
    long_bar = {**_box_mesh(300, 40, 20), "process": "cnc", "material": "aluminium"}
    fits = dp.measure(dict(long_bar, shop_profile={"name": "S", "machine_travel_mm": [50, 400, 30]}))
    assert _by_id(fits)["machine_travel"]["status"] == "pass"          # 300 along y, 40 along x, 20 along z
    # wrong on purpose: no orientation puts 300 mm into a 250 mm travel
    small = dp.measure(dict(long_bar, shop_profile={"name": "S", "machine_travel_mm": [250, 250, 250]}))
    t = _by_id(small)["machine_travel"]
    assert t["status"] == "fail" and t["value"] == pytest.approx(300 / 250, rel=1e-4)


def test_declared_tolerances_tighter_than_the_shop_fail():
    sp = {"name": "S", "achievable_tolerance_mm": 0.02}
    m = dp.measure(dict(PLATE, shop_profile=sp, tolerances=[{"feature": "bore Ø47", "plus_minus_mm": 0.0125},
                                                             {"feature": "length", "plus_minus_mm": 0.1}]))
    t = _by_id(m)["shop_tolerance"]
    assert t["status"] == "fail" and t["too_tight"][0]["feature"] == "bore Ø47"
    none = _by_id(dp.measure(dict(PLATE, shop_profile=sp)))["shop_tolerance"]
    assert none["status"] == "not_checked" and none["applicable"] is False


def test_the_route_returns_fail_for_the_shop_and_names_it():
    sp = {"name": "Bengkel A", "min_tool_diameter_mm": 6.0, "max_reach_ratio": 6.0}
    code, body = handle_post("/dfm/part", {**_l_bracket(), "process": "cnc", "material": "aluminium",
                                           "shop_profile": sp})
    assert code == 200 and body["verdict"] == "FAIL"
    assert body["outputs"]["shop_profile"]["name"] == "Bengkel A"


def test_bad_profiles_are_refused():
    for bad in ({"min_wall_mm": -1}, {"machine_travel_mm": [100, 100]}, {"axes": 4}, {"drill_sizes_mm": []},
                {"spindle": 12000}, "shop"):
        with pytest.raises(ValueError):
            SP.parse(bad)
    code, body = handle_post("/dfm/part", dict(PLATE, shop_profile={"min_wall_mm": "thin"}))
    assert body.get("ok") is False
