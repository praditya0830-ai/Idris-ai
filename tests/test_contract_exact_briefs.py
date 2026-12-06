"""The exact briefs the solver tests with: every feature the brief states is in the contract, twice.

Two independent routes build the contract for each fixture brief: the rules in `brief_contract` (the fallback when
no AI is available) and a Claude fixture (`design_flow.read`'s own `features` shape, each with its quote). Both must
hold every feature the brief states, with the brief's numbers, and every quote must be a substring of the brief -
the reader's rule, and the reason the material quote for "AlMgSi 1 F31" was refused before: IDRIS's table writes
"AlMgSi1 F31", which the brief does not.

Part 1 of `specs/perintah-freebuff-brief-persis-kontrak.md` (5 Dec 2026). The briefs live in
`tests/fixtures/briefs/`: the enclosure is the Manus brief word for word, the full nozzle is the one in
`specs/perintah-manus-uji-nosel-roket.md`, and the plain nozzle and the Indonesian one are written from the feature
list that instruction names (their own text is not in this repo).
"""
from __future__ import annotations

import pathlib

import pytest

import brief_contract

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "briefs"


def _brief(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8").strip()


def _quotes(contract: dict) -> list:
    out = [str((contract.get("material") or {}).get("quote") or "")]
    for key in ("holes", "patterns", "bolt_patterns", "fillets"):
        out += [str((row or {}).get("quote") or "") for row in contract.get(key) or []]
    out += [str((d or {}).get("quote") or "") for d in contract.get("dimensions") or []]
    return [q for q in out if q]


ENCLOSURE = _brief("enclosure-manus.txt")
NOZZLE_PLAIN = _brief("nozzle-plain.txt")
NOZZLE_FULL = _brief("nozzle-full.txt")
INDONESIAN = _brief("indonesian.txt")

# What stage 1 (Claude) says about each brief. Written here as a fixture, exactly as the reader's JSON is shaped:
# a feature with no quote, or with a quote the brief does not contain, is dropped by from_read and never reaches
# the contract.
READ_ENCLOSURE = {"brief": ENCLOSURE, "features": [
    {"type": "hole", "count": 1, "d": 15, "at": [20, 25],
     "quote": "a Ø15 mm through hole centered 20 mm from the short edge and 25 mm from the other datum"},
    {"type": "pattern", "count": 4, "pattern": "corner", "quote": "four corner fastener holes"},
    {"type": "pocket", "count": 1, "quote": "an internal pocket"},
    {"type": "fillet", "r": 5, "quote": "R5 outer corners"},
]}
READ_INDONESIAN = {"brief": INDONESIAN, "features": [
    {"type": "hole", "count": 1, "d": 15, "at": [20, 25],
     "quote": "satu lubang Ø15 mm tembus di tengah 20 mm dari sisi pendek dan 25 mm dari datum lainnya"},
    {"type": "pattern", "count": 4, "pattern": "corner", "quote": "empat lubang pengikat di sudut"},
    {"type": "pocket", "count": 1, "quote": "pocket internal"},
    {"type": "fillet", "r": 5, "quote": "sudut luar R5"},
]}
READ_NOZZLE = {"brief": NOZZLE_PLAIN, "features": [
    {"type": "flange", "d": 110, "t": 8, "quote": "flange 110 mm x 8 mm"},
    {"type": "bolt_pattern", "count": 8, "d": "M6", "pcd": 95,
     "quote": "8 x M6 clearance holes on a 95 mm PCD"},
]}
READ_NOZZLE_FULL = {"brief": NOZZLE_FULL, "features": [
    {"type": "flange", "d": 110, "t": 8, "quote": "flange 110 mm x 8 mm"},
    {"type": "bolt_pattern", "count": 8, "d": "M6", "pcd": 95,
     "quote": "8 x M6 clearance holes on a 95 mm PCD"},
]}


def test_the_enclosure_brief_gives_every_feature_it_states():
    contract = brief_contract.from_brief(ENCLOSURE, {})
    dims = {d["k"]: d["value"] for d in contract["dimensions"]}
    assert (dims["length_mm"], dims["width_mm"], dims["height_mm"]) == (80, 50, 30)
    hole = contract["holes"][0]
    assert (hole["count"], hole["d_mm"], hole["x_mm"], hole["y_mm"]) == (1, 15, 20, 25)
    assert hole["label"] == "assumed" and "short edge" in hole["assumed_why"]
    corner = contract["patterns"][0]
    assert (corner["kind"], corner["count"]) == ("corner", 4)
    assert contract["pockets"] == 1
    assert contract["fillets"][0]["r_mm"] == 5
    assert contract["material"]["known"] is True
    assert contract["material"]["quote"] == "AlMgSi 1 F31"
    for quote in _quotes(contract):
        assert quote in ENCLOSURE, quote


def test_the_plain_nozzle_brief_gives_its_flange_and_bolt_circle():
    contract = brief_contract.from_brief(NOZZLE_PLAIN, {})
    assert not contract["holes"], contract["holes"]
    # Part 3b: the flange the brief writes is a row of the contract, with its own quote.
    assert len(contract["flanges"]) == 1
    assert (contract["flanges"][0]["d_mm"], contract["flanges"][0]["t_mm"]) == (110, 8)
    bolt = contract["bolt_patterns"][0]
    assert (bolt["count"], bolt["d_mm"], bolt["pcd_mm"]) == (8, 6.6, 95)
    assert contract["material"]["known"] is True
    assert contract["material"]["quote"] == "Inconel 718"
    for quote in _quotes(contract):
        assert quote in NOZZLE_PLAIN, quote


def test_the_full_nozzle_brief_gives_its_flange_and_bolt_circle():
    contract = brief_contract.from_brief(NOZZLE_FULL, {})
    assert (contract["flanges"][0]["d_mm"], contract["flanges"][0]["t_mm"]) == (110, 8)
    bolt = contract["bolt_patterns"][0]
    assert (bolt["count"], bolt["d_mm"], bolt["pcd_mm"]) == (8, 6.6, 95)
    assert contract["material"]["text"].startswith("Inconel 718")
    for quote in _quotes(contract):
        assert quote in NOZZLE_FULL, quote


def test_an_indonesian_brief_gives_the_same_part_as_the_english_one():
    contract = brief_contract.from_brief(INDONESIAN, {})
    hole = contract["holes"][0]
    assert (hole["d_mm"], hole["x_mm"], hole["y_mm"]) == (15, 20, 25)
    assert contract["patterns"][0]["count"] == 4
    assert contract["pockets"] == 1 and contract["fillets"][0]["r_mm"] == 5
    dims = {d["k"]: d["value"] for d in contract["dimensions"]}
    assert dims["length_mm"] == 80 and dims["height_mm"] == 30
    for quote in _quotes(contract):
        assert quote in INDONESIAN, quote


@pytest.mark.parametrize("read_out", [READ_ENCLOSURE, READ_INDONESIAN, READ_NOZZLE, READ_NOZZLE_FULL],
                         ids=["enclosure", "indonesian", "nozzle-plain", "nozzle-full"])
def test_the_reader_route_holds_the_same_features_as_the_rules(read_out):
    contract = brief_contract.from_read(read_out)
    assert contract["dropped_features"] == [], contract["dropped_features"]
    brief = read_out["brief"]
    for quote in _quotes(contract):
        assert quote in brief, quote
    if "nozzle" in read_out["brief"].lower():
        assert (contract["bolt_patterns"][0]["count"], contract["bolt_patterns"][0]["pcd_mm"]) == (8, 95)
    else:
        hole = contract["holes"][0]
        assert (hole["d_mm"], hole["x_mm"], hole["y_mm"]) == (15, 20, 25)
        assert contract["patterns"][0]["count"] == 4
        assert contract["fillets"][0]["r_mm"] == 5


def test_a_reader_feature_the_rules_missed_is_added_and_labelled():
    """The cross-check runs both ways: a corner hole group the model did not name is still in the contract."""
    read_out = {"brief": ENCLOSURE, "features": [
        {"type": "hole", "count": 1, "d": 15, "at": [20, 25],
         "quote": "a Ø15 mm through hole centered 20 mm from the short edge and 25 mm from the other datum"},
    ]}
    contract = brief_contract.from_read(read_out)
    corner = next(p for p in contract["patterns"] if p["kind"] == "corner")
    assert corner["count"] == 4
    assert corner["source"] == "found by fallback rules"


def _enclosure_recipe() -> list:
    holes = [{"id": f"c{i}", "type": "hole", "p": {"D": 6, "x": x, "y": y, "depthMode": "thru"}}
             for i, (x, y) in enumerate([(-35, -20), (35, -20), (-35, 20), (35, 20)], start=1)]
    return [
        {"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 80, "Hh": 50}},
        {"id": "body", "type": "push", "p": {"dist": 30, "op": "add"}},
        {"id": "pocket", "type": "sketch", "p": {"prof": "rect", "W": 40, "Hh": 20}},
        {"id": "pocket_b", "type": "push", "p": {"dist": -4, "op": "cut"}},
        {"id": "fillet", "type": "edge", "p": {"mode": "fillet", "r": 5}},
        {"id": "h1", "type": "hole", "p": {"D": 15, "x": 20, "y": 25, "depthMode": "thru"}},
        *holes,
    ]


def test_the_recipe_the_brief_describes_matches_the_enclosure_brief():
    contract = brief_contract.from_brief(ENCLOSURE, {})
    verdict = brief_contract.compare(contract, _enclosure_recipe(), material="aluminium")
    assert verdict["status"] == "ok", verdict["mismatches"]


def test_the_manus_recipe_is_still_a_mismatch_on_the_exact_brief():
    """Two Ø15 holes at (±20, 0), no corner hole, no pocket, no fillet: not the part the brief asked for."""
    manuscript = [
        {"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 80, "Hh": 50}},
        {"id": "body", "type": "push", "p": {"dist": 30, "op": "add"}},
        {"id": "h1", "type": "hole", "p": {"D": 15, "x": 20, "y": 0, "depthMode": "thru"}},
        {"id": "h2", "type": "hole", "p": {"D": 15, "x": -20, "y": 0, "depthMode": "thru"}},
    ]
    contract = brief_contract.from_brief(ENCLOSURE, {})
    verdict = brief_contract.compare(contract, manuscript, material="aluminium")
    assert verdict["status"] == "mismatch"
    what = {m["what"] for m in verdict["mismatches"]}
    assert {"hole position", "hole pattern", "pocket", "fillet"} <= what, what
