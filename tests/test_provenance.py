"""Rule 1 of 13 Dec 2026 (Arya): where a number came from is an enum decided by code, not words.

Session A's brief 2 (keyway from ANSI B17.1) and brief 6 ("bikin braket", every size chosen) were shown with numbers
labelled `given` that the engineer never wrote. These tests pin the enum on the recorded briefs and on the row shapes
the code builds, so a wrong label turns CI red.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import contract_check
import design_gate
import provenance

FIX = pathlib.Path(__file__).resolve().parent / "fixtures" / "gate_recipes"


def _contract(name):
    doc = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    got = design_gate.run_job(doc["brief"], build=lambda *a, **k: {"state": "failed", "error": "stub worker"})
    return doc["brief"], got["contract"]


@pytest.fixture(autouse=True)
def _replay(monkeypatch):
    monkeypatch.setenv("IDRIS_REPLAY_BRIEFS", str(FIX))


def test_brief_1_the_brief_numbers_are_given_and_the_m8_hole_is_iso_273():
    brief, c = _contract("k1")
    p = {i["id"]: provenance.of(i, brief) for i in c["items"]}
    assert p["d1"] == p["d3"] == p["d4"] == "given"          # 3 mm, 60, 40
    assert p["c1"] == "given"                               # "dua lubang": a count written as a word
    assert p["d2"].startswith("standard:ISO 273")           # M8 -> Ø9 from the ISO 273 table, not from the brief


def test_brief_2_the_shaft_numbers_are_given_the_keyway_is_never_given():
    brief, c = _contract("k2")
    p = {i["id"]: provenance.of(i, brief) for i in c["items"]}
    assert p["d1"] == p["d2"] == "given"                    # 2 inch, 10 inch
    assert p["f1"] != "given"                               # "with a keyway": the brief names it, it sizes nothing
    # the keyway row as contract_assumed builds it after a table match, even if a writer labelled it given
    row = {"id": "a3", "kind": "feature", "value": "keyway", "label": "given", "quote": "keyway width",
           "keyway": {"width_mm": 12.7, "height_mm": 12.7, "keyseat_mm": 6.35, "label": "ANSI B17.1 1/2 in"},
           "assumed_source": "ANSI B17.1, shaft over 1-7/8 to 2-1/4 in"}
    provenance.stamp([row], brief)
    assert row["provenance"].startswith("standard:ANSI") and row["label"] == "assumed" and row["label_was"] == "given"


def test_brief_6_bikin_braket_has_no_given_size():
    brief, c = _contract("s2")
    sized = [i for i in c["items"] if i.get("kind") in ("dimension", "count", "feature", "position", "material")]
    assert all(provenance.of(i, brief) != "given" for i in sized), [(i["id"], i.get("label")) for i in sized]


def test_a_given_label_on_a_number_the_brief_does_not_hold_is_corrected_in_the_judge():
    contract = {"brief_text": "plate 100 x 60 mm", "items": [
        {"id": "d1", "kind": "dimension", "quote": "100", "value": 100, "unit": "mm", "value_mm": 100, "label": "given"},
        {"id": "d9", "kind": "dimension", "quote": "thickness", "value": 5, "unit": "mm", "value_mm": 5, "label": "given"}]}
    out = contract_check.check(contract, {})
    rows = {r["id"]: r for r in out["items"]}
    assert rows["d1"]["provenance"] == "given" and rows["d1"]["label"] == "given"
    assert rows["d9"]["provenance"] == "assumed" and rows["d9"]["label"] == "assumed"
    assert rows["d9"]["label_was"] == "given" and "not written in the brief" in rows["d9"]["label_fixed_why"]


def test_a_table_number_is_never_given_even_when_the_brief_holds_the_same_digits():
    row = {"id": "h1", "kind": "dimension", "value": "M8", "label": "given", "bolt": "M8", "value_mm": 9.0,
           "d_source": "ISO 273:1979 medium clearance hole"}
    provenance.stamp([row], "two M8 holes, 9 mm plate")
    assert row["provenance"] == "standard:ISO 273:1979" and row["label"] == "assumed"


def test_computed_rows_and_the_enum_values():
    calc = {"id": "calc:bearing_life", "kind": "calc", "label": "derived", "solver": "bearing_life_iso281"}
    assert provenance.of(calc) == "computed"
    for row in ({"label": "given", "value": 5, "quote": "5"}, {"label": "assumed"}, calc):
        assert provenance.of(row, "5 mm").split(":")[0] in provenance.KINDS
