"""Holdout fixes of 22 Dec 2026 (H4, H10, H19), honest by construction: no number is guessed."""
import solvers  # noqa: F401
import sanity_bridge
from ace_core import registry
from physics import catalog


def _row(rows, rid):
    return next(r for r in rows if r["id"] == rid)


def test_h10_bearing_6206_is_in_the_table_with_its_iso_15_dimensions_and_no_ratings():
    d, D, B, C, C0, src, ok = catalog.BEARINGS["6206"]
    assert (d, D, B) == (30, 62, 16) and C is None and C0 is None and "ISO 15" in src and ok


def test_h10_a_52_mm_bore_for_a_6206_is_a_conflict_with_the_catalog_d():
    steps = [{"id": "s", "type": "sketch", "p": {"shape": "circle", "d": 90, "at": [0, 0]}},
             {"id": "p", "type": "push", "p": {"depth": 20}},
             {"id": "h", "type": "hole", "p": {"d": 52, "x": 0, "y": 0, "depth": "thru", "role": "bearing"}}]
    r = _row(sanity_bridge.rows("pre", recipe={"steps": steps}, brief="housing for bearing 6206 with a 52 mm bore"),
             "sanity:bearing_bore")
    assert r["state"] == "conflict" and r["measured"] == 52 and r["limit"] == 62


def test_h4_the_bushing_wall_is_shown():
    r = _row(sanity_bridge.rows("pre", recipe={"steps": []}, brief="bushing OD 40 ID 25 length 30, bronze CuSn8"),
             "sanity:tube_wall")
    assert r["state"] == "pass" and r["measured"] == 7.5


def test_an_id_above_the_od_is_a_conflict():
    r = _row(sanity_bridge.rows("pre", recipe={"steps": []}, brief="sleeve OD 20 ID 24"), "sanity:tube_wall")
    assert r["state"] == "conflict"


def test_h19_shear_stress_without_a_material_is_computed_and_not_judged():
    r = registry.run("shaft_section", {"diameter_mm": 20, "Tm_Nm": 59.2})
    assert r["ok"] and abs(r["outputs"]["tau_torsion_MPa"] - 37.69) < 0.01
    assert r["outputs"]["n_yield"] is None and not r["checks"] and "not judged" in r["warnings"][0]


def test_with_a_material_the_safety_factors_still_run():
    assert registry.verify("shaft_section")["all_pass"]
