"""P1w (13 Dec 2026): welding reaches the AI design loop -- weld rows, weld access, HAZ, PWHT, ISO 2553.

The gap: #140 checked a fillet weld in the joining stage, but a brief that asks for a welded bracket came back
from the design loop with no weld row at all. These tests pin the join, on contracts only (no kernel, no network).
"""
import design_dfm
import design_gate
import design_weld
from physics import dfm_rules


def _contract(text, items=()):
    base = [{"id": "d1", "kind": "dimension", "quote": "60 mm", "value": 60, "value_mm": 60, "unit": "mm",
             "target": "width", "label": "given"}]
    return {"state": "locked", "brief_text": text, "items": base + list(items), "ignored": [], "conflicts": []}


def _thick(t=3.0):
    return {"id": "t1", "kind": "thickness", "quote": f"pelat {t:g} mm", "value": t, "value_mm": t, "unit": "mm",
            "target": "thickness", "label": "given"}


def _rows(contract):
    judged, notes = design_weld.rows(contract)
    return {r["id"]: r for r in judged + notes}


def test_only_a_brief_that_names_welding_gets_weld_rows():
    assert design_weld.needs_weld("braket baja 3 mm dilas TIG") is True
    assert design_weld.needs_weld("welded steel bracket, 3 mm") is True
    assert design_weld.needs_weld("rangka tube 40x40") is True
    assert design_weld.needs_weld("braket CNC 3 mm") is False
    assert design_weld.needs_weld("kelas A, alas 20 mm") is False          # "las" inside other words
    assert design_weld.rows(_contract("braket CNC 3 mm")) == ([], [])


def test_the_minimum_leg_comes_from_table_7_7_and_a_lower_leg_fails():
    got = _rows(_contract("pelat baja 3 mm dilas", [_thick(3.0)]))
    row = got["dfm:weld_size"]
    assert row["state"] == "not_checked" and row["limit"] == 3.0        # 3 mm base metal -> 3 mm leg
    assert "no fillet leg" in row["reason"] and row["rule"] == dfm_rules.WELD_SOURCE
    assert row["iso2553"]["z_mm"] == 3.0 and row["iso2553"]["standard"] == "ISO 2553"
    low = _rows(_contract("pelat baja 3 mm dilas", [_thick(3.0), {"id": "w1", "kind": "weld_leg", "value": 2.0,
                                                                 "value_mm": 2.0, "unit": "mm", "target": "weld leg"}]))
    assert low["dfm:weld_size"]["state"] == "fail" and low["dfm:weld_size"]["value"] == 2.0
    ok = _rows(_contract("pelat baja 3 mm dilas", [_thick(3.0), {"id": "w1", "kind": "weld_leg", "value": 3.0,
                                                              "value_mm": 3.0, "unit": "mm", "target": "weld leg"}]))
    assert ok["dfm:weld_size"]["state"] == "pass" and ok["dfm:weld_size"]["iso2553"]["z_mm"] == 3.0


def test_a_welded_brief_with_no_thickness_is_not_checked():
    got = _rows(_contract("braket baja dilas"))
    assert got["dfm:weld_size"]["state"] == "not_checked" and "thickness" in got["dfm:weld_size"]["reason"]


def test_the_haz_is_never_guessed_and_names_eurocode_9():
    row = _rows(_contract("pelat baja 3 mm dilas", [_thick(3.0)]))["dfm:haz"]
    assert row["state"] == "not_checked" and "EN 1999-1-1" in row["reason"]
    assert row["source_status"] == dfm_rules.UNVERIFIED


def test_a_narrow_weld_opening_is_reported_never_failed():
    narrow = _rows(_contract("pelat dilas", [_thick(3.0), {"id": "a1", "kind": "weld_angle", "value": 30.0,
                                                          "unit": "deg", "target": "weld angle"}]))["dfm:weld_access"]
    assert narrow["state"] == "not_checked" and narrow["value"] == 30.0 and narrow["limit"] == 45.0
    assert "never failed" in narrow["reason"]
    wide = _rows(_contract("pelat dilas", [_thick(3.0), {"id": "a1", "kind": "weld_angle", "value": 60.0,
                                                        "unit": "deg", "target": "weld angle"}]))["dfm:weld_access"]
    assert wide["state"] == "pass"


def test_the_heat_treatment_is_a_contract_item_given_or_assumed():
    assumed = design_weld.item(_contract("pelat baja 3 mm dilas"))
    assert assumed["label"] == "assumed" and assumed["state"] == "pass" and assumed["rule"] == design_weld.PWHT_SOURCE
    given = design_weld.item(_contract("pelat baja 3 mm dilas lalu heat treatment"))
    assert given["label"] == "given" and given["reason"] is None


def test_the_loop_writes_the_weld_rows_even_when_no_machining_process_is_named():
    contract = _contract("braket pelat baja 3 mm dilas", [_thick(3.0)])
    result = design_dfm.attach({"items": []}, {}, contract)
    ids = [r["id"] for r in result["items"] if r.get("kind") == "dfm"]
    assert "dfm:weld_size" in ids and "dfm:haz" in ids and "dfm:weld_access" in ids
    assert result["dfm"]["process"] == "weld" and result["dfm"]["state"] == "not_checked"
    assert any(r["id"] == "pwht" and r["label"] == "assumed" for r in result["items"])
    assert result["done"] is True          # an unjudged weld rule is evidence that is missing, not a failure


def test_a_leg_below_the_table_turns_the_round_red():
    contract = _contract("braket pelat baja 3 mm dilas", [_thick(3.0), {"id": "w1", "kind": "weld_leg", "value": 1.5,
                                                                      "value_mm": 1.5, "unit": "mm",
                                                                      "target": "weld leg"}])
    result = design_dfm.attach({"items": []}, {}, contract)
    assert result["done"] is False and result["verdict"] == "fail"
    assert result["dfm"]["state"] == "fail"


def test_the_reply_names_the_weld_rule_it_checked():
    contract = _contract("braket pelat baja 3 mm dilas", [_thick(3.0), {"id": "w1", "kind": "weld_leg", "value": 3.0,
                                                                      "value_mm": 3.0, "unit": "mm",
                                                                      "target": "weld leg"}])
    out = {"dfm_status": "pass", "fea_status": "not_checked", "result": design_dfm.attach({"items": []}, {}, contract)}
    text = design_gate._dfm_fea(out)
    assert "fillet weld leg (AWS D1.1 Table 7.7)" in text
    assert "weld" in text.lower()
    indo = design_gate._dfm_fea(out, indonesian=True)
    assert "ukuran las" in indo
