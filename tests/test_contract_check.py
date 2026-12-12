"""Part 3: every contract item maps to a measured check, and a job is done only when every item passed.

The measured payloads here are the shape `measure.mjs` returns (the node tests in
`cad_worker/tests/faces.test.mjs` prove the instrument on known geometry); these tests prove the judge: which
measurement satisfies which item, and that a red or unmeasured item can never be called done.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import contract_check
import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
BRIEFS = ROOT / "fixtures" / "briefs"
READS = ROOT / "fixtures" / "claude_read"


def contract(name: str) -> dict:
    brief = (BRIEFS / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")
    ans = json.loads((READS / f"bughunt-6des-{name}.json").read_text(encoding="utf-8"))["answer"]
    got = read_contract.build(brief, ans["items"], ans["ignored"])
    assert got["state"] == "locked", got.get("errors")
    return got


def plane(n, area, c=(0, 0, 0)):
    return {"normal": list(n), "area": area, "center": list(c)}


def cyl(d, kind, center=(0, 0, 0), axis="z", length=3, r=None):
    return {"diameter": d, "kind": kind, "center": list(center), "axis": axis, "length": length,
            "radius": (d / 2 if r is None else r)}


def near(*pairs):
    """The `angles` list for a set of plane indices: (a, b, deg)."""
    return [{"a": a, "b": b, "angle_deg": d, "area_a": 0, "area_b": 0} for a, b, d in pairs]


K1_L = {
    "bounds": [[0, 0, 0], [40, 60, 40]],
    "planes": [plane((0, 0, -1), 291, (20, 30, 0)), plane((0, 0, 1), 291, (20, 30, 40)),
               plane((0, -1, 0), 1600, (20, 0, 20)), plane((0, 1, 0), 120, (20, 3, 20)),
               plane((-1, 0, 0), 2400, (0, 30, 20)), plane((1, 0, 0), 120, (40, 1.5, 20)),
               plane((0, 1, 0), 2280, (1.5, 60, 20))],
    "angles": near((2, 4, 90), (2, 6, 90), (4, 6, 90), (0, 2, 90)),
    "cylinders": [cyl(9, "hole", (20, 40, 20)), cyl(9, "hole", (20, 45, 20))],
    "removed": [],
}
K1_FLAT = {
    "bounds": [[0, 0, 0], [60, 40, 3]],
    "planes": [plane((0, 0, 1), 2400, (30, 20, 3)), plane((0, 0, -1), 2400, (30, 20, 0))],
    "angles": near((0, 1, 180)),
    "cylinders": [cyl(9, "hole", (20, 20, 1.5))],
    "removed": [],
}


def test_an_l_bracket_that_is_really_an_l_passes_but_the_recipe_must_say_so():
    c = contract("k1")
    got = contract_check.check(c, K1_L, {"material": "steel", "process": "cnc"})
    assert got["done"] is True, [r for r in got["items"] if r["state"] != "pass"]
    assert got["counts"]["pass"] == got["counts"]["items"]


def test_a_flat_plate_for_the_l_brief_is_a_mismatch_on_the_shape_and_the_holes():
    c = contract("k1")
    got = contract_check.check(c, K1_FLAT, {"material": "steel", "process": "cnc"})
    assert got["done"] is False
    bad = {r["id"]: r for r in got["items"] if r["state"] != "pass"}
    assert "s1" in bad and bad["s1"]["state"] == "fail"       # the L shape
    assert "c1" in bad or "f1" in bad                          # two holes, the plate has one


def test_no_measurement_is_not_checked_and_never_done():
    c = contract("k1")
    got = contract_check.check(c, {}, {"material": "steel", "process": "cnc"})
    assert got["done"] is False
    assert got["verdict"] == "not_checked"
    assert got["counts"]["not_checked"] >= 1
    assert not any(r["state"] == "pass" for r in got["items"] if r["kind"] in ("dimension", "shape"))


ENCLOSURE = {
    "bounds": [[0, 0, 0], [80, 50, 30]],
    "planes": [plane((0, 0, 1), 80 * 50 - 20 * 15, (40, 25, 30)), plane((0, 0, -1), 80 * 50, (40, 25, 0)),
               plane((0, -1, 0), 80 * 30, (40, 0, 15)), plane((0, 1, 0), 80 * 30, (40, 50, 15)),
               plane((-1, 0, 0), 50 * 30, (0, 25, 15)), plane((1, 0, 0), 50 * 30, (80, 25, 15)),
               plane((0, 0, 1), 40 * 25, (40, 25, 10)), plane((0, 0, 1), 80 * 50, (40, 25, 3)),
               plane((-1, 0, 0), 50 * 30, (3, 25, 15)), plane((0, -1, 0), 30 * 80, (40, 3, 15))],
    "angles": near((0, 2, 90), (0, 3, 90), (2, 3, 90), (0, 4, 90)),
    # The cable hole and the four corner holes are through holes in a 30 mm tall box: their cylinder length is the
    # box's own height, which is what `measure.mjs` reports for a hole that goes through.
    "cylinders": [cyl(15, "hole", (20, 25, 15), length=30),
                  cyl(4.5, "hole", (4, 4, 15), length=30), cyl(4.5, "hole", (76, 4, 15), length=30),
                  cyl(4.5, "hole", (4, 46, 15), length=30), cyl(4.5, "hole", (76, 46, 15), length=30),
                  cyl(10, "convex", (0, 0, 15), r=5), cyl(10, "convex", (80, 0, 15), r=5),
                  cyl(10, "convex", (0, 50, 15), r=5), cyl(10, "convex", (80, 50, 15), r=5)],
    "removed": [{"bbox": [[20, 12.5, 3], [60, 37.5, 13]], "size": [40, 25, 10], "volume": 10000,
                 "open": False, "enclosed": True}],
}


def test_the_enclosure_passes_every_item_when_it_is_really_the_enclosure():
    c = contract("enclosure")
    got = contract_check.check(c, ENCLOSURE, {"material": "aluminium", "process": "3-axis CNC machining"})
    assert got["done"] is True, [r for r in got["items"] if r["state"] != "pass"]


def test_a_missing_pocket_and_a_wrong_corner_radius_are_red():
    c = contract("enclosure")
    bad = json.loads(json.dumps(ENCLOSURE))
    bad["removed"] = []
    bad["cylinders"] = [x for x in bad["cylinders"] if not (x["kind"] == "convex")]
    got = contract_check.check(c, bad, {"material": "aluminium", "process": "3-axis CNC machining"})
    assert got["done"] is False
    states = {r["id"]: r["state"] for r in got["items"]}
    # The recording states the pocket as a feature (f3) and R5 as a dimension (d4); both are red without them.
    assert states["f3"] == "fail"                              # the pocket
    assert states["d4"] == "fail"                              # R5


def test_k4_is_never_done_because_the_brief_itself_conflicts():
    c = contract("k4")
    assert c["conflicts"]
    measured = {"bounds": [[0, 0, 0], [100, 60, 5]],
                "planes": [plane((0, 0, 1), 6000 - 31415, (50, 30, 5)), plane((0, 0, -1), 6000, (50, 30, 0))],
                "cylinders": [cyl(200, "hole", (50, 30, 2.5))], "removed": []}
    got = contract_check.check(c, measured, {"material": "aluminium", "process": "3-axis CNC machining"})
    assert got["done"] is False
    assert any(r["kind"] == "conflict" and r["state"] == "conflict" for r in got["items"])
    assert got["verdict"] == "conflict"


def test_a_material_the_brief_names_and_the_recipe_ignored_is_red():
    c = contract("k1")
    got = contract_check.check(c, K1_L, {"material": "aluminium", "process": "3-axis CNC machining"})
    assert got["done"] is False
    mat = next(r for r in got["items"] if r["kind"] == "material")
    assert mat["state"] == "fail" and "steel" in mat["reason"]


def test_a_standard_is_cited_not_measured():
    c = read_contract.build("A shaft 20 mm to ISO 286. Steel.", [
        {"id": "d1", "kind": "dimension", "quote": "20 mm", "value": 20, "unit": "mm"},
        {"id": "std", "kind": "standard", "quote": "ISO 286", "value": "ISO 286", "unit": None},
    ])
    assert c["state"] == "locked", c.get("errors")
    got = contract_check.check(c, {"bounds": [[0, 0, 0], [20, 20, 100]], "planes": []}, {"material": "steel"})
    std = next(r for r in got["items"] if r["kind"] == "standard")
    # Bagian 2 of 10 Dec 2026 (X46): a citation is its own row state, it is labelled, and it does not block `done`.
    assert std["state"] == "cited" and "cited" in std["reason"] and std["counted"] is False
    # A citation is not a broken row: the part can be done while the standard is quoted (X46).
    assert got["done"] is True and got["counts"]["cited"] == 1


def test_the_result_turns_into_the_work_loops_own_red_checks():
    c = contract("k1")
    got = contract_check.check(c, K1_FLAT, {"material": "steel", "process": "cnc"})
    rows = contract_check.as_checks(got)
    assert rows and all(r["state"] in ("fail", "unmeasured") for r in rows)
    assert any(r["kind"] == "contract" and r["contract_id"] == "s1" for r in rows)


# --------------------------------------------------- the word features, each against its own measurement

def one(*items, brief="A part."):
    """A contract built by the reader's own code, so the check under test is the only thing added here."""
    c = read_contract.build(brief, [dict(i, id=i.get("id") or f"i{n}") for n, i in enumerate(items)])
    assert c["state"] == "locked", c.get("errors")
    return c


def state_of(got, id_):
    return next(r for r in got["items"] if r["id"] == id_)


def test_a_through_hole_is_a_hole_whose_length_is_the_parts_own_extent():
    c = one({"kind": "feature", "quote": "through hole", "value": "through hole"}, brief="A plate with a through hole.")
    through = {"bounds": [[0, 0, 0], [80, 50, 10]], "planes": [], "cylinders": [cyl(15, "hole", (20, 25, 5), length=10)]}
    assert state_of(contract_check.check(c, through), "i0")["state"] == "pass"
    blind = {"bounds": [[0, 0, 0], [80, 50, 10]], "planes": [], "cylinders": [cyl(15, "hole", (20, 25, 5), length=4)]}
    row = state_of(contract_check.check(c, blind), "i0")
    assert row["state"] == "fail" and "through" in row["reason"]


def test_corner_fastener_holes_are_counted_only_near_a_corner():
    c = one({"kind": "count", "quote": "four corner fastener holes", "value": 4, "target": "corner fastener holes"},
            {"kind": "feature", "quote": "corner fastener holes", "value": "corner fastener holes",
             "target": "corners"},
            brief="A box with four corner fastener holes.")
    four = {"bounds": [[0, 0, 0], [80, 50, 30]], "planes": [],
            "cylinders": [cyl(4.5, "hole", (4, 4, 15), length=30), cyl(4.5, "hole", (76, 4, 15), length=30),
                          cyl(4.5, "hole", (4, 46, 15), length=30), cyl(4.5, "hole", (76, 46, 15), length=30)]}
    assert contract_check.check(c, four)["done"] is True
    # A hole in the middle is not a corner hole, however many holes there are.
    moved = json.loads(json.dumps(four))
    moved["cylinders"][0]["center"] = [40, 25, 15]
    row = state_of(contract_check.check(c, moved), "i1")
    assert row["state"] == "fail" and row["observed"]["count"] == 3


def test_a_pocket_needs_a_cavity_and_a_part_below_its_solid_envelope():
    c = one({"kind": "feature", "quote": "internal pocket", "value": "internal pocket"},
            brief="A box with an internal pocket.")
    pocket = {"bounds": [[0, 0, 0], [80, 50, 30]], "volume": 100000, "planes": [],
              "removed": [{"size": [40, 25, 10], "volume": 10000, "open": False, "enclosed": True}]}
    assert state_of(contract_check.check(c, pocket), "i0")["state"] == "pass"
    solid = {"bounds": [[0, 0, 0], [80, 50, 30]], "volume": 120000, "planes": [], "removed": []}
    row = state_of(contract_check.check(c, solid), "i0")
    assert row["state"] == "fail" and "no cut" in row["reason"]
    # A cut reported without the volume is not enough on its own to claim the part is below its envelope.
    full = {"bounds": [[0, 0, 0], [80, 50, 30]], "volume": 120000, "planes": [],
            "removed": [{"size": [40, 25, 10], "volume": 10000, "open": True, "enclosed": False}]}
    assert state_of(contract_check.check(c, full), "i0")["state"] == "fail"


def test_a_u_channel_is_a_base_with_two_parallel_walls_nothing_less():
    c = one({"kind": "shape", "quote": "U-channel", "value": "U-channel"}, brief="A U-channel.")
    u = {"bounds": [[0, 0, 0], [150, 50, 20]], "planes": [
        plane((0, 0, -1), 3000, (75, 25, 0)), plane((-1, 0, 0), 2600, (0, 25, 10)),
        plane((1, 0, 0), 2600, (150, 25, 10))], "angles": near((0, 1, 90), (0, 2, 90), (1, 2, 180))}
    assert state_of(contract_check.check(c, u), "i0")["state"] == "pass"
    angle = {"bounds": [[0, 0, 0], [150, 50, 20]], "planes": [
        plane((0, 0, -1), 3000, (75, 25, 0)), plane((-1, 0, 0), 2600, (0, 25, 10))],
        "angles": near((0, 1, 90))}
    row = state_of(contract_check.check(c, angle), "i0")
    assert row["state"] == "fail" and "base" in row["reason"]


def test_a_chamfer_is_a_flat_face_that_is_not_square_to_the_axes():
    c = one({"kind": "feature", "quote": "chamfer", "value": "chamfer"}, brief="A plate with a chamfer.")
    n = 0.7071067811865476
    chamfered = {"bounds": [[0, 0, 0], [100, 60, 5]], "planes": [
        plane((0, 0, 1), 6000, (50, 30, 5)), plane((n, n, 0), 70, (1.5, 1.5, 2.5))], "cylinders": []}
    assert state_of(contract_check.check(c, chamfered), "i0")["state"] == "pass"
    square = {"bounds": [[0, 0, 0], [100, 60, 5]], "planes": [plane((0, 0, 1), 6000, (50, 30, 5))]}
    assert state_of(contract_check.check(c, square), "i0")["state"] == "fail"


def test_a_keyway_is_an_open_cut_narrow_across_and_long_along_the_shaft():
    c = one({"kind": "feature", "quote": "keyway", "value": "keyway"}, brief="A shaft with a keyway.")
    keyed = {"bounds": [[0, 0, 0], [20, 20, 100]], "planes": [],
             "removed": [{"size": [6, 3, 40], "volume": 720, "open": True, "enclosed": False}]}
    assert state_of(contract_check.check(c, keyed), "i0")["state"] == "pass"
    slot = {"bounds": [[0, 0, 0], [20, 20, 100]], "planes": [],
            "removed": [{"size": [12, 10, 12], "volume": 1440, "open": True, "enclosed": False}]}
    assert state_of(contract_check.check(c, slot), "i0")["state"] == "fail"


def test_a_box_is_measured_by_the_bounding_box_the_brief_states():
    c = one({"kind": "shape", "quote": "housing box", "value": "housing box", "target": "housing"},
            {"kind": "dimension", "quote": "120x80x60", "value": 120, "unit": "mm", "target": "housing length"},
            {"kind": "dimension", "quote": "120x80x60", "value": 80, "unit": "mm", "target": "housing width"},
            {"kind": "dimension", "quote": "120x80x60", "value": 60, "unit": "mm", "target": "housing height"},
            brief="A housing box 120x80x60 mm.")
    box = {"bounds": [[0, 0, 0], [120, 80, 60]], "planes": []}
    assert contract_check.check(c, box)["done"] is True
    wrong = {"bounds": [[0, 0, 0], [120, 80, 40]], "planes": []}
    row = state_of(contract_check.check(c, wrong), "i0")
    assert row["state"] == "fail" and "60.0" in row["reason"]


def test_zero_of_three_views_while_the_worker_lives_is_a_bug_not_a_result():
    assert contract_check.views({"png": {}}, worker_alive=True)["state"] == "bug"
    assert contract_check.views({"png": {}}, worker_alive=False)["state"] == "unavailable"
    ok = contract_check.views({"png": {"iso": "x", "top": "x", "front": "x"}})
    assert ok["state"] == "ok" and ok["missing"] == []


def test_every_item_state_is_one_of_the_five_the_order_names():
    c = contract("k1")
    got = contract_check.check(c, K1_FLAT, {"material": "steel", "process": "cnc"})
    assert {r["state"] for r in got["items"]} <= {"pass", "fail", "not_checked", "missing", "conflict"}
