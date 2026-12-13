"""P2 (13 Dec 2026): the standard tables reach the contract, and the numbers in the items are the tables'.

Every expected number below is the table's own (ISO 261/2306 through `catalog`, ISO 4762, ISO 4032, ISO 7089,
ISO 286, ISO 2768, ISO 15, ISO 3601-1), and every item must name that table as its source. The tap drill is a
`dimension`, so the judge measures the hole; the rest are `standard` rows: quoted, shown, never claimed as met.
"""
from __future__ import annotations

from physics import iso286, standards_rows


def _ids(items):
    return [r["id"] for r in items]


def test_a_tapped_hole_brings_the_iso_261_pitch_and_the_iso_2306_tap_drill_as_a_measured_dimension():
    items = standards_rows.threads("braket dengan lubang tap M6")
    assert _ids(items) == ["std:thread_m6"]
    r = items[0]
    assert r["kind"] == "dimension" and r["value"] == 5.0 and r["unit"] == "mm"
    assert r["label"] == "assumed" and r["pitch_mm"] == 1.0 and r["tap_drill_mm"] == 5.0
    assert "ISO 261" in r["assumed_source"] and "ISO 2306" in r["note"]


def test_a_screw_size_without_a_thread_or_bolt_word_adds_nothing():
    assert standards_rows.threads("pelat aluminium M6") == []
    assert standards_rows.items("pelat aluminium 100 x 60, tebal 5") == []


def test_a_bolt_brings_the_iso_4762_head_the_iso_4032_nut_and_the_iso_7089_washer():
    items = standards_rows.fasteners("sambungan dengan baut M6 dan mur")
    got = {r["id"]: r for r in items}
    assert got["std:bolt_head_m6"]["dk_mm"] == 10.22 and got["std:bolt_head_m6"]["k_mm"] == 6
    assert got["std:nut_m6"]["m_mm"] == 5.2 and got["std:nut_m6"]["s_mm"] == 10
    assert got["std:washer_m6"]["d1_mm"] == 6.4 and got["std:washer_m6"]["h_mm"] == 1.6
    assert all(r["kind"] == "standard" for r in items)
    assert "ISO 4762" in got["std:bolt_head_m6"]["assumed_source"]
    assert "ISO 4032" in got["std:nut_m6"]["assumed_source"]
    assert "ISO 7089" in got["std:washer_m6"]["assumed_source"]


def test_a_fit_becomes_a_range_and_says_a_nominal_model_cannot_be_measured_against_it():
    items = standards_rows.fits("poros Ø20 h6 pada dudukan Ø20 H7")
    h6 = [r for r in items if r["id"] == "std:fit_20_h6"][0]
    H7 = [r for r in items if r["id"] == "std:fit_20_h7"][0]
    assert h6["min_mm"] == 19.987 and h6["max_mm"] == 20.0          # IT6 18..30 = 13 µm, h: 0 / -13
    assert H7["min_mm"] == 20.0 and H7["max_mm"] == 20.021          # IT7 18..30 = 21 µm, H: +21 / 0
    for r in (h6, H7):
        assert r["kind"] == "standard" and "tolerance cannot be measured" in r["note"]
        assert "ISO 286" in r["assumed_source"]
    assert iso286.limits(20, "H7") == (0.021, 0.0)


def test_the_iso_2768_note_lists_the_ranges_the_brief_uses():
    items = standards_rows.general_tolerance("pelat 20 mm, ISO 2768-m")
    assert items and items[0]["kind"] == "standard"
    assert items[0]["note_text"].startswith("ISO 2768-m:") and "±0.2" in items[0]["note_text"]
    assert "ISO 2768-1" in items[0]["assumed_source"]


def test_a_bearing_designation_brings_bore_outside_diameter_and_width():
    items = standards_rows.bearings("dudukan bearing 6204")
    assert _ids(items) == ["std:bearing_6204"]
    r = items[0]
    assert (r["bore_mm"], r["od_mm"], r["width_mm"]) == (20, 47, 14)
    assert r["ratings_known"] is True and "ISO 15" in r["assumed_source"]


def test_an_unknown_bearing_designation_adds_nothing_rather_than_a_guess():
    assert standards_rows.bearings("bearing 9999") == []


def test_an_o_ring_cord_size_comes_from_iso_3601_1_and_says_how_far_it_had_to_move():
    items = standards_rows.o_rings("O-ring 20 x 2,5")
    assert len(items) == 1
    r = items[0]
    assert abs(r["id_mm"] - 20.0) <= 0.6 and abs(r["cord_mm"] - 2.5) <= 0.2
    assert "ISO 3601-1" in r["assumed_source"] and "nearest" in r["note"]


def test_a_brief_with_several_tables_gets_every_item_once():
    brief = ("braket: lubang tap M6, baut M6, poros Ø20 h6, dudukan Ø20 H7, bearing 6204, O-ring 20 x 2,5, "
             "ISO 2768-m")
    items = standards_rows.items(brief)
    ids = _ids(items)
    for want in ("std:thread_m6", "std:bolt_head_m6", "std:nut_m6", "std:washer_m6", "std:fit_20_h6",
                 "std:fit_20_h7", "std:iso2768_m", "std:bearing_6204"):
        assert want in ids, want
    assert len(ids) == len(set(ids))                       # the same M6 in two phrases is one row
    assert all(r["label"] == "assumed" and r["assumed_source"] for r in items)
    assert {r["kind"] for r in items} == {"dimension", "standard"}


def test_the_merge_puts_the_standard_rows_into_the_contract_once():
    import contract_assumed
    contract = {"brief_text": "braket dengan lubang tap M6 dan baut M6", "items": []}
    merged, rejected = contract_assumed.merge(contract, {"assumed": []})
    ids = [i["id"] for i in merged["items"]]
    assert "std:thread_m6" in ids and "std:bolt_head_m6" in ids and ids.count("std:thread_m6") == 1
    assert rejected == []
    std = [i for i in merged["items"] if str(i["id"]).startswith("std:")]
    assert all(i["label"] == "assumed" and i["assumed_source"] for i in std)
