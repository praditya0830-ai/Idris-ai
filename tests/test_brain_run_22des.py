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
