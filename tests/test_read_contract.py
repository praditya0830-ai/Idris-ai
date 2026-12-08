"""The locked contract of Part 1 (6 Dec 2026): code, not Claude, checks what Claude read.

The seven briefs are the bug-hunt failures and the enclosure, byte for byte. The answers they are validated
against are fixtures: `tests/fixtures/claude_read/*.json`. Each file says whether it is a `claude-recording` or
`synthetic`; the validator tests run on either, and the table test in `test_read_contract_replay.py` only accepts a
real recording, so a green run here never claims a live Claude read happened.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
BRIEFS = ROOT / "fixtures" / "briefs"
READS = ROOT / "fixtures" / "claude_read"

SEVEN = ("k1", "k2", "k4", "k6", "s1", "s2", "enclosure")


def brief(name: str) -> str:
    return (BRIEFS / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")


def fixture(name: str) -> dict:
    return json.loads((READS / f"bughunt-6des-{name}.json").read_text(encoding="utf-8"))


def contract(name: str) -> dict:
    got = fixture(name)
    ans = got["answer"]
    return read_contract.build(brief(name), ans.get("items") or [], ans.get("ignored") or [],
                               source=got.get("source"), model=got.get("recorded_model"))


def items(c: dict, kind: str | None = None) -> list[dict]:
    return [i for i in c["items"] if kind is None or i.get("kind") == kind]


def values(c: dict) -> list[float]:
    return [round(float(i["value_mm"]), 3) for i in c["items"] if i.get("value_mm") is not None]


@pytest.mark.parametrize("name", SEVEN)
def test_every_brief_locks(name):
    c = contract(name)
    assert c["state"] == "locked", c.get("errors")
    assert read_contract.verify_locked(c)
    assert c["brief_text"] == brief(name)          # the brief is kept, never replaced by a summary


def test_k1_l_bracket_is_a_shape_and_its_bolts_are_clearance_holes():
    c = contract("k1")
    shape = [i for i in items(c) if i["kind"] == "shape"]
    assert shape and "braket L" in shape[0]["quote"]
    assert {3.0, 60.0, 40.0} <= set(values(c))
    bolt = next(i for i in items(c) if i.get("value") == "M8")
    assert bolt["value_mm"] == pytest.approx(9.0)          # ISO 273 medium clearance for M8, not 8
    assert "ISO 273" in bolt["d_source"]
    assert bolt["label"] == "assumed" and bolt["assumed_why"]
    assert c["items"] and any(i.get("kind") == "material" for i in c["items"])


def test_k2_inches_are_converted_by_code():
    c = contract("k2")
    v = values(c)
    assert 50.8 in v and 254.0 in v
    # The recorded answer reads the shaft as the shape and the keyway as its own feature; both are the brief's.
    assert any(i["kind"] == "shape" and "shaft" in i["quote"] for i in items(c))
    assert any("keyway" in str(i.get("quote") or "").lower() for i in items(c))


def test_k4_keeps_both_numbers_and_records_the_conflict():
    c = contract("k4")
    assert {100.0, 60.0, 5.0, 200.0} <= set(values(c))
    assert c["conflicts"], "a Ø200 hole in a 100 x 60 plate is a conflict, not a hidden edit"
    # the conflict quotes the brief's own span, not a rewritten one
    assert "Ø200" in c["conflicts"][0]["why"] and "100x60x5" in c["conflicts"][0]["why"]
    assert c["conflicts"][0]["changed"] is False


def test_k6_flange_bolt_circle():
    c = contract("k6")
    assert {110.0, 8.0, 95.0} <= set(values(c))
    # The recording writes the M6 as the clearance hole's size (a dimension, not a feature): the row is found by
    # its bolt mark, never by its id or kind.
    hole = next(i for i in c["items"] if i.get("bolt"))
    assert hole["value_mm"] == pytest.approx(6.6)
    count = next(i for i in items(c, "count") if i.get("count") is None)
    assert count["value"] == 8
    mat = next(i for i in c["items"] if i["kind"] == "material")
    assert mat["resolved"]["family"] == "stainless"


def test_s1_names_two_parts_and_keeps_the_housing_given():
    c = contract("s1")
    targets = {i.get("target") for i in c["items"]}
    assert any("gear" in str(t) for t in targets)
    assert any("housing" in str(t) for t in targets)
    housing = [i for i in c["items"] if "housing" in str(i.get("target")) and i.get("value_mm")]
    assert {120.0, 80.0, 60.0} <= {round(float(i["value_mm"]), 3) for i in housing}
    # The exact brief states no gear size and no shared bore; the contract may not invent one (the old rewritten
    # fixture carried a module-2 gear and a Ø25 shaft, which the brief never says).
    assert set(values(c)) == {120.0, 80.0, 60.0}, values(c)


def test_s2_answers_in_indonesian_and_invents_no_size():
    c = contract("s2")
    assert c["language"] == "id"
    assert not values(c), "a brief with no number gets no number from the reader"


def test_enclosure_contract_has_every_stated_feature():
    c = contract("enclosure")
    # The exact brief states no wall thickness, no pocket size and no fastener size: those are assumptions for the
    # recipe, so the contract holds only the numbers the brief really writes.
    assert {80.0, 50.0, 30.0, 5.0, 15.0, 20.0, 25.0} <= set(values(c))
    # The recording writes R5 as a dimension (the radius is a length) and keeps the through hole and the corner
    # holes as feature rows; both shapes of answer are the brief's own words, so the tests find them by quote.
    shapes = [i for i in c["items"] if "R5" in str(i.get("quote") or "")]
    assert shapes and shapes[0]["value_mm"] == pytest.approx(5.0)
    pocket = next(i for i in c["items"] if "pocket" in str(i.get("quote") or "").lower())
    assert pocket["value_mm"] is None, "the brief names a pocket but states no pocket size"
    corners = next(i for i in items(c, "count") if "fastener" in i["quote"].lower())
    assert corners["value"] == 4 and not corners.get("bolt")
    mat = next(i for i in c["items"] if i["kind"] == "material")
    assert mat["resolved"]["known"]
    assert "almgsi" in str(mat["resolved"].get("name") or mat["resolved"].get("grade") or "").lower()


# ------------------------------------------------------------------ the rules the code enforces

def test_a_false_quote_is_rejected():
    c = read_contract.build("A plate 100 mm long.", [
        {"id": "d1", "kind": "dimension", "quote": "100 mm wide", "value": 100, "unit": "mm"}])
    assert c["state"] == "rejected"
    assert "not a substring" in c["errors"]["rejected"][0]["why"]


def test_an_uncovered_number_fails_the_read():
    """K4's failure in the old layer: the numbers silently left the contract. Here that fails the read."""
    b = brief("k4")
    ans = fixture("k4")["answer"]
    kept = [i for i in ans["items"] if i["id"] != "d4"]        # the item that holds the Ø200
    c = read_contract.build(b, kept, [])
    assert c["state"] == "rejected"
    assert "200" in c["errors"]["uncovered"]


def test_a_number_can_be_covered_by_an_ignored_row_with_a_reason():
    c = read_contract.build("A 100 mm plate, drawing 4471-A.", [
        {"id": "d1", "kind": "dimension", "quote": "100 mm", "value": 100, "unit": "mm"}],
        [{"text": "4471", "reason": "drawing number, not a size"}])
    assert c["state"] == "locked", c["errors"]


def test_a_count_may_not_carry_a_length_unit():
    c = read_contract.build("2 holes 8 mm.", [
        {"id": "c1", "kind": "count", "quote": "2 holes", "value": 2, "unit": "mm"}])
    assert c["state"] == "rejected"
    assert "count carries no length unit" in c["errors"]["rejected"][0]["why"]


def test_the_items_value_must_appear_in_its_quote():
    c = read_contract.build("A plate 100 mm long.", [
        {"id": "d1", "kind": "dimension", "quote": "100 mm", "value": 60, "unit": "mm"}])
    assert c["state"] == "rejected"
    assert "does not appear" in c["errors"]["rejected"][0]["why"]


def test_feet_and_centimetres_convert_by_code():
    c = read_contract.build("A beam 3 ft long and 15 cm wide.", [
        {"id": "d1", "kind": "dimension", "quote": "3 ft", "value": 3, "unit": "ft"},
        {"id": "d2", "kind": "dimension", "quote": "15 cm", "value": 15, "unit": "cm"}])
    assert c["state"] == "locked", c["errors"]
    assert sorted(values(c)) == [150.0, 914.4]


def test_tapped_m6_is_the_tap_drill_not_the_bolt():
    text = "Four M6 tapped holes in the base."
    c = read_contract.build(text, [
        {"id": "f1", "kind": "feature", "quote": "M6 tapped holes", "value": "M6", "unit": None,
         "note": "tapped", "count": 4}])
    assert c["state"] == "locked", c["errors"]
    hole = items(c, "feature")[0]
    assert hole["value_mm"] == pytest.approx(5.0)
    assert hole["thread"] is True


def test_a_missing_shape_item_fails_even_when_the_numbers_are_there():
    c = read_contract.build("An L-shaped bracket, 3 mm thick.", [
        {"id": "d1", "kind": "dimension", "quote": "3 mm thick", "value": 3, "unit": "mm"}])
    assert c["state"] == "rejected"
    assert c["errors"]["missing"] and c["errors"]["missing"][0]["what"] == "L bracket"


def test_a_locked_contract_cannot_be_edited():
    c = contract("k1")
    assert read_contract.verify_locked(c)
    c["items"][0]["value_mm"] = 999
    assert not read_contract.verify_locked(c)


def test_no_claude_means_ai_unavailable_and_no_regex_design(monkeypatch):
    import llm
    monkeypatch.setattr(llm, "configured", lambda: {})
    got = read_contract.read("A bracket.")
    assert got["state"] == "ai_unavailable"
    assert got["contract"] is None
    assert "no design is made from regexes" in got["error"]


def test_the_read_asks_again_with_every_rejection_and_then_locks():
    calls = []

    def ask(system, user):
        calls.append(user)
        if len(calls) == 1:
            return json.dumps({"items": [
                {"id": "d1", "kind": "dimension", "quote": "not in the brief", "value": 3, "unit": "mm"}]})
        return json.dumps(fixture("k1")["answer"])

    got = read_contract.read(brief("k1"), ask=ask, max_calls=2)
    assert got["state"] == "locked" and got["calls"] == 2
    assert "rejected" in calls[1] and "not a substring" in calls[1]


def test_two_bad_reads_end_as_a_failure_with_the_reasons():
    def ask(system, user):
        return "{\"items\": [{\"id\": \"d1\", \"kind\": \"dimension\", \"quote\": \"nope\", \"value\": 1, \"unit\": \"mm\"}]}"

    got = read_contract.read("A 1 mm plate.", ask=ask, max_calls=2)
    assert got["state"] == "failed"
    assert got["detail"]["rejected"]


def test_numbers_in_finds_the_designations_too():
    assert read_contract.numbers_in("Ø200, 8 × M6, R5, 2 in") == ["200", "8", "6", "5", "2"]
