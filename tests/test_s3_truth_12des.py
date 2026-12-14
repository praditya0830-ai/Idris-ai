"""K1-K3 of 12 Dec 2026: the keyway table, the process words, and a through hole that proves it goes through.

No model and no worker: every test drives the code the order names with a payload of the shape `measure.mjs`
returns. The six recorded live briefs are replayed by `tests/test_e2e_real_kernel_7.py`.
"""
from __future__ import annotations

import contract_assumed
import contract_check
import keyways
import read_contract


# ------------------------------------------------------------------ the payload helpers `measure.mjs` answers with
def cyl(d, kind, center=(0, 0, 0), axis="z", length=20):
    return {"diameter": d, "kind": kind, "center": list(center), "axis": axis, "length": length, "radius": d / 2}


def box(bounds, holes=()):
    ext = [bounds[1][i] - bounds[0][i] for i in range(3)]
    return {"bounds": bounds, "cylinders": list(holes), "removed": [], "planes": [], "angles": [],
            "volume": ext[0] * ext[1] * ext[2]}


def _rows(contract, measured, recipe=None):
    out = contract_check.check(contract, measured, recipe)
    return out, {r["id"]: r for r in out["items"]}


# ------------------------------------------------------------------ K1: the ANSI B17.1 columns
def test_a_2_in_shaft_takes_the_half_inch_square_key_and_a_quarter_inch_keyseat():
    """ANSI B17.1 Tabel 1: shaft 1-3/4 to 2-1/4 in -> W 1/2 in, square H 1/2 in, keyseat H/2 = 1/4 in."""
    got = keyways.match([12.7, 6.35], 50.8, 2.0)
    assert got["ok"], got
    assert got["label"] == "pasak persegi 1/2 x 1/2 in", got
    assert "keyseat 1/4 in" in got["source"], got["source"]


def test_a_3_175_mm_keyseat_on_a_2_in_shaft_is_refused():
    """The old table read 1/2 x 1/4 in for this shaft, so half of 6.35 (3.175) passed; the standard cuts 6.35."""
    got = keyways.match([12.7, 3.175], 50.8, 2.0)
    assert got["ok"] is False, got
    assert "ANSI B17.1" in got["why"] and "6.35" in got["why"], got["why"]


def test_the_rectangular_key_of_a_2_in_shaft_has_a_3_16_in_keyseat():
    """ANSI gives 1/2 x 3/8 in for the rectangular key there: keyseat 3/16 in = 4.7625 mm, and its height 9.525."""
    got = keyways.match([12.7, 4.7625], 50.8, 2.0)
    assert got["ok"] and got["label"] == "pasak persegi panjang 1/2 x 3/8 in", got
    assert keyways.match([12.7, 9.525], 50.8, 2.0)["ok"] is True


def test_a_2_5_in_shaft_takes_a_5_8_in_wide_key():
    got = keyways.for_shaft_inch(2.5)
    assert got is not None and round(got["width_mm"], 3) == 15.875, got
    assert got["label"] == "pasak persegi 5/8 x 5/8 in", got


def test_the_row_keeps_both_heights_of_the_standard():
    """The 1-3/4 to 2-1/4 in row: 1/2 in square, 3/8 in rectangular, and 1/4 in keyseat for the square key."""
    row = keyways.for_shaft_inch(2.0)
    assert round(row["width_mm"], 3) == 12.7 and round(row["height_mm"], 3) == 12.7, row
    assert round(row["height_rect_in"], 4) == 0.375, row
    assert round(row["keyseat_mm"], 3) == 6.35, row


def test_a_25_mm_shaft_takes_an_8x7_key_and_the_din_t1_depth_of_4_mm():
    """DIN 6885-1 Tabel 1: 22-30 mm -> 8 x 7, and the shaft depth is its own column t1 = 4.0, not 7/2."""
    got = keyways.match([8.0, 7.0], 25.0, None)
    assert got["ok"] and got["keyway"]["keyseat_mm"] == 4.0, got
    assert keyways.match([8.0, 4.0], 25.0, None)["ok"] is True
    assert keyways.match([8.0, 3.5], 25.0, None)["ok"] is False


def test_the_assumed_row_names_the_key_and_the_keyseat():
    contract = {"items": [{"id": "d1", "kind": "dimension", "quote": "2 inch diameter", "target": "shaft",
                           "value": 2, "unit": "in", "value_mm": 50.8}]}
    merged, rejected = contract_assumed.merge(contract, {"assumed": [
        {"id": "a1", "kind": "dimension", "quote_or_name": "keyway width", "value": 12.7, "unit": "mm",
         "why": "the brief states no keyway size", "source": "ANSI B17.1"},
        {"id": "a2", "kind": "dimension", "quote_or_name": "keyway depth", "value": 6.35, "unit": "mm",
         "why": "the brief states no keyway size", "source": "ANSI B17.1"}]})
    assert rejected == [], rejected
    why = merged["assumed_rows"][0]["assumed_why"]
    assert "pasak persegi 1/2 x 1/2 in" in why and "keyseat 1/4 in" in why, why


# ------------------------------------------------------------------ K2: process words, not substrings
def _process_contract():
    return {"items": [{"id": "p1", "kind": "process", "quote": "3-axis CNC", "value": 3, "unit": None,
                       "note": "3-axis CNC machining"}]}


def test_a_three_axis_cnc_brief_is_answered_by_a_three_axis_cnc_recipe():
    _, rows = _rows(_process_contract(), {}, {"process": "3-axis CNC machining"})
    assert rows["p1"]["state"] == "pass", rows["p1"]
    assert rows["p1"]["observed_display"] == "3-axis CNC machining", rows["p1"]


def test_a_five_axis_recipe_does_not_answer_a_three_axis_brief():
    _, rows = _rows(_process_contract(), {}, {"process": "5-axis CNC"})
    assert rows["p1"]["state"] == "fail", rows["p1"]
    assert "3-axis" in rows["p1"]["reason"], rows["p1"]


def test_the_number_3_alone_is_not_a_process():
    """`p1` passed the enclosure with {recipe: "3"}: the brief's value was the 3 in "3-axis", not a process."""
    _, rows = _rows(_process_contract(), {}, {"process": "3"})
    assert rows["p1"]["state"] == "fail", rows["p1"]


# ------------------------------------------------------------------ K3: a through hole is proved through
BRIEF = "An enclosure with a \u00d815 mm through hole."


def _holes_contract():
    c = read_contract.build(BRIEF, [
        {"id": "d4", "kind": "dimension", "quote": "\u00d815 mm through hole", "value": 15, "unit": "mm",
         "target": "through hole diameter"},
        {"id": "f2", "kind": "feature", "quote": "through hole", "value": None, "target": "enclosure"}])
    assert c["state"] == "locked", c.get("errors")
    return c


def test_the_through_hole_row_shows_the_span_and_the_thickness_it_crossed():
    measured = box([[0, 0, 0], [80, 50, 30]], [cyl(15, "hole", (20, 25, 15), "z", 30)])
    _, rows = _rows(_holes_contract(), measured)
    row = rows["f2"]
    assert row["state"] == "pass", row
    assert row["observed"]["through"] is True, row
    assert row["observed"]["span"] == 30 and row["observed"]["thickness"] == 30, row
    assert "through: yes" in str(row["observed_display"]), row


def test_a_blind_hole_10_mm_deep_in_a_30_mm_part_is_refused():
    measured = box([[0, 0, 0], [80, 50, 30]], [cyl(15, "hole", (20, 25, 20), "z", 10)])
    out, rows = _rows(_holes_contract(), measured)
    row = rows["f2"]
    assert row["state"] == "fail", row
    assert "blind" in row["reason"] and "10" in row["reason"] and "30" in row["reason"], row
    assert out["done"] is False


def test_the_through_hole_word_is_the_brief_s_own_so_the_row_is_given():
    items = {i["id"]: i for i in _holes_contract()["items"]}
    assert items["f2"]["label"] == "given", items["f2"]
