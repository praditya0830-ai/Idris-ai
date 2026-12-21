"""Manual test of 21 Dec 2026 (clicking Studio as an engineer would): the DFM drill rule.

- a Ø6.6 ISO 273 clearance hole for M6 "failed" as having no standard drill: DIN 338 makes drills in 0.1 mm steps
  from 2.5 to 10 mm, so 6.6 is a standard drill;
- a Ø30 bore "failed" against a table that ends at 20 mm: above 13 mm, a size the table does not hold is warned;
- holes in sheet metal are laser cut or punched, so the twist-drill series is not their rule."""
from physics import dfm_rules as r
from physics import dfm_part as dp
from assembly3d import build_box
import numpy as np


def drill(holes, process="cnc"):
    return next(c for c in r.check({"process": process, "material": "steel", "params": [], "holes": holes})["checks"]
                if c["id"] == "drill_size")


def test_iso_273_clearance_sizes_take_a_standard_drill():
    for d in (3.4, 4.5, 5.5, 6.6, 9.0, 11.0):
        assert drill([{"d": d}])["status"] == "pass", d


def test_a_size_between_the_steps_still_fails_by_name():
    c = drill([{"d": 6.63}])
    assert c["status"] == "fail" and c["value"] == [6.63]


def test_a_bore_above_the_table_warns_and_never_fails():
    c = drill([{"d": 30}, {"d": 9}])
    assert c["status"] == "warn" and c["value"] == [30.0] and "above 13 mm" in c["message"]
    assert drill([{"d": 13.5}])["status"] == "warn"


def test_sheet_holes_are_not_judged_against_the_drill_series():
    v, f = build_box(0, 100, 0, 60, 0, 2)
    t = np.asarray(v, float)[np.asarray(f)]
    m = dp.measure({"positions": t.reshape(-1).tolist(), "indices": list(range(len(t) * 3)),
                    "process": "sheet", "material": "steel", "holes": [{"d": 6.6, "center_to_bend_mm": 30}],
                    "sheet": {"thickness_mm": 2, "bend_radius_mm": 2}, "bends": [{"radius_mm": 2}]})
    rows = {c["id"]: c for c in m["checks"]}
    assert rows["drill_size"]["status"] == "not_checked" and "laser" in rows["drill_size"]["message"]
    assert rows["sheet_bend"]["status"] == "pass" and rows["sheet_hole_bend"]["status"] == "pass"
