"""Uji-100 briefs 38, 92, 99 and 23, run with Tim solver as the brain (22 Dec 2026, no Muse).

The brain wrote the read and the recipe; the local CAD worker built them; /v1/judge judged them. Four things were
wrong in IDRIS, not in the designs:
- 23 "bearing 6310" and 92 "cable clip for 6 mm cable, screw mount" never reached the gate: one number and no verb
  read as a question (tests/test_classify_one_size_22des.py);
- 38: the worker called the OUTSIDE of a Ø40 hub a hole when its two bores meet at the middle of the axis, and the
  edge check then said "no material left" (fixed in cad_worker/measure.mjs; parity test in cad_worker/tests);
- 99: "300 mm" between two seats and "bearing seats at both ends" had no checker - a centre distance is a size the
  part has, and a seat is a hole the kernel measures.
These tests feed contract_check the measurement the worker returned for the brain's recipe (shape of the answer only).
"""
import contract_check

SEATS = {"bounds": [[-180, -35, 0], [180, 35, 20]], "volume": 419051.3,
         "cylinders": [{"kind": "hole", "diameter": 52, "center": [-150, 0, 10], "axis": "z", "length": 20},
                       {"kind": "hole", "diameter": 52, "center": [150, 0, 10], "axis": "z", "length": 20}]}


def _contract(*items):
    return {"state": "locked", "items": [dict(it, source="claude", label="given") for it in items]}


def _row(result, i):
    return [r for r in result["items"] if r["id"] == i][0]


def test_a_centre_to_centre_size_is_the_distance_between_the_two_seats():
    c = _contract({"id": "d1", "kind": "dimension", "quote": "300 mm", "value": 300, "unit": "mm", "value_mm": 300.0,
                   "target": "link length (centre to centre of the seats)"})
    assert _row(contract_check.check(c, SEATS), "d1")["state"] == "pass"


def test_a_seat_moved_five_mm_fails_the_centre_distance():
    moved = {**SEATS, "cylinders": [dict(SEATS["cylinders"][0], center=[-145, 0, 10]), SEATS["cylinders"][1]]}
    c = _contract({"id": "d1", "kind": "dimension", "quote": "300 mm", "value": 300, "unit": "mm", "value_mm": 300.0,
                   "target": "link length (centre to centre of the seats)"})
    assert _row(contract_check.check(c, moved), "d1")["state"] == "fail"


def test_a_length_without_distance_words_is_never_matched_to_a_hole_pitch():
    c = _contract({"id": "d1", "kind": "dimension", "quote": "300 mm", "value": 300, "unit": "mm", "value_mm": 300.0,
                   "target": "link length"})
    assert _row(contract_check.check(c, SEATS), "d1")["state"] == "fail"     # the box is 360 long, not 300


def test_two_bearing_seats_are_counted_as_the_two_holes():
    c = _contract({"id": "c1", "kind": "count", "quote": "at both ends", "value": 2, "target": "bearing seats"})
    assert _row(contract_check.check(c, SEATS), "c1")["state"] == "pass"
    one = {**SEATS, "cylinders": SEATS["cylinders"][:1]}
    assert _row(contract_check.check(c, one), "c1")["state"] == "fail"


# Brief 92 judged by Tim solver: "6 mm cable" had passed on a removed block's side that was 6 mm by chance.
CLIP = {"bounds": [[-12, -7, 0], [12, 7, 10]], "volume": 2472.8, "removed": [{"size": [24, 6, 6.5]}],
        "cylinders": [{"kind": "hole", "diameter": 6.5, "center": [0, -3, 6], "axis": "x", "length": 24},
                      {"kind": "hole", "diameter": 3.4, "center": [7, 3, 5], "axis": "z", "length": 10}]}
CABLE = {"id": "d1", "kind": "dimension", "quote": "6 mm cable", "value": 6, "unit": "mm", "value_mm": 6.0,
         "target": "cable diameter (the channel must take it)"}


def test_a_cable_size_is_never_answered_by_a_box_side():
    no_round = {**CLIP, "cylinders": [CLIP["cylinders"][1]]}       # the 6 mm removed block is still there
    assert _row(contract_check.check(_contract(CABLE), no_round), "d1")["state"] == "fail"


def test_a_channel_a_little_larger_takes_the_cable_and_says_the_rule_is_assumed():
    row = _row(contract_check.check(_contract(CABLE), CLIP), "d1")
    assert row["state"] == "pass" and row["origin"] == "assumed" and "clearance" in row["source"], row


def test_a_channel_much_larger_than_the_cable_does_not_pass():
    loose = {**CLIP, "cylinders": [dict(CLIP["cylinders"][0], diameter=8.0), CLIP["cylinders"][1]]}
    assert _row(contract_check.check(_contract(CABLE), loose), "d1")["state"] == "fail"


def test_a_length_is_not_read_as_a_diameter_because_its_note_names_a_shaft():
    hub = {"bounds": [[-20, -20, 0], [20, 20, 50]], "volume": 56156.0,
           "cylinders": [{"kind": "convex", "diameter": 40, "center": [0, 0, 25], "axis": "z", "length": 50}]}
    it = {"id": "a2", "kind": "dimension", "quote": "hub length", "value": 50, "unit": "mm", "value_mm": 50.0,
          "target": "part", "note": "25 mm engagement per shaft"}
    assert _row(contract_check.check(_contract(it), hub), "a2")["state"] == "pass"


# Brief 23 judged by Tim solver: "bearing 6310" modelled as the bearing itself. The catalog item the reader adds
# ("6310: bore 50 mm ...") made the bearing's own Ø50 bore a housing seat, compared with D = 110: a false conflict.
def test_the_bearings_own_bore_is_not_a_housing_seat():
    from tests.test_s3_sanity import pre, recipe
    r = recipe(steps=[{"id": 1, "type": "sketch", "p": {"plane": "XY", "shape": "circle", "d": 110, "at": [0, 0]}},
                      {"id": 2, "type": "push", "p": {"depth": 27}},
                      {"id": 3, "type": "hole", "p": {"d": 50, "at": [0, 0], "axis": "z", "thru": True}}])
    std = {"items": [{"id": "std:bearing_6310", "kind": "standard", "quote": "6310: bore 50 mm, outside diameter 110 mm, width 27 mm",
                      "value": 50, "provenance": "catalog"}]}
    rows = pre(r, brief="bearing 6310", contract=std)
    assert rows["sanity:bearing_bore"]["state"] == "not_checked", rows["sanity:bearing_bore"]


def test_a_housing_seat_is_still_judged_against_D():
    from tests.test_s3_sanity import pre, recipe
    r = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "hole", "p": {"d": 47, "at": [50, 30], "thru": True}}])
    assert pre(r, brief="bearing housing for bearing 6209")["sanity:bearing_bore"]["state"] == "conflict"
