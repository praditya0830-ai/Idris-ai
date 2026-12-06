"""The seven briefs are the order's exact text, not a rewrite (Bagian 2, 6 Dec 2026).

The previous fixtures were longer, rewritten briefs; the order is explicit that a test brief is the brief. These
tests compare the file to the order's sentence character for character, keep the rewritten versions under
`*-lengkap.txt` as extra material, and make sure a fixture is never presented as a Claude recording when it is not.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
BRIEFS = ROOT / "fixtures" / "briefs"
READS = ROOT / "fixtures" / "claude_read"

EXACT = {
    "k1": "bikin braket L dari pelat baja 3 mm, dua lubang M8, tinggi 60 lebar 40",
    "k2": "Design a shaft 2 inch diameter, 10 inch long, with a keyway",
    "k4": "Design a bracket: plate 100x60x5 mm with a Ø200 mm hole in the middle",
    "k6": "Design a flange Ø110 mm, 8 mm thick, 8 x M6 holes on a Ø95 mm circle, stainless steel, CNC",
    "s1": "Make a gear wheel and also a matching housing box 120x80x60",
    "s2": "bikin braket",
    "enclosure": "Create an editable 3-axis CNC mechanical enclosure, 80 x 50 x 30 mm, with R5 outer corners, "
                 "a Ø15 mm through hole centered 20 mm from the short edge and 25 mm from the other datum, an "
                 "internal pocket, and four corner fastener holes. Use AlMgSi 1 F31. Report which dimensions "
                 "were modeled and whether DFM or FEA ran.",
}


@pytest.mark.parametrize("name", sorted(EXACT))
def test_the_brief_is_the_order_sentence_exactly(name):
    got = (BRIEFS / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")
    assert got.rstrip("\n") == EXACT[name], repr(got)
    # one line, nothing added: the order says "satu baris per file, tanpa tambahan apa pun"
    assert got.count("\n") == 1 and got.endswith("\n")


@pytest.mark.parametrize("name", sorted(EXACT))
def test_the_rewritten_brief_is_kept_as_extra_material(name):
    lengkap = BRIEFS / f"bughunt-6des-{name}-lengkap.txt"
    assert lengkap.exists(), f"{lengkap.name} was dropped instead of kept"
    assert lengkap.read_text(encoding="utf-8").strip() != EXACT[name]


@pytest.mark.parametrize("name", sorted(EXACT))
def test_the_fixture_is_labelled_synthetic_until_it_is_recorded(name):
    doc = json.loads((READS / f"bughunt-6des-{name}.json").read_text(encoding="utf-8"))
    if doc.get("source") == "claude-recording":
        # a recording says when and with which model, or it is not one
        assert doc.get("recorded_at") and doc.get("recorded_model"), name
        return
    assert doc.get("source") == "synthetic", doc.get("source")
    assert doc.get("recorded_at") is None and doc.get("recorded_model") is None
    assert "NOT a recording" in str(doc.get("note") or "")


def test_a_quote_from_the_rewritten_brief_does_not_belong_to_the_exact_one():
    """The point of the exact text: an answer recorded for the long brief must not validate against the short one."""
    long_brief = (BRIEFS / "bughunt-6des-k1-lengkap.txt").read_text(encoding="utf-8")
    exact = (BRIEFS / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
    answer = {"items": [{"id": "d1", "kind": "dimension", "quote": "3 mm steel sheet", "value": 3, "unit": "mm"}],
              "ignored": []}
    assert "3 mm steel sheet" in long_brief
    short = read_contract.build(exact, answer["items"], [])
    assert short["state"] == "rejected"
    assert "not a substring" in short["errors"]["rejected"][0]["why"]


def test_s2_is_indonesian_so_the_reply_is_indonesian():
    exact = (BRIEFS / "bughunt-6des-s2.txt").read_text(encoding="utf-8")
    doc = json.loads((READS / "bughunt-6des-s2.json").read_text(encoding="utf-8"))
    contract = read_contract.build(exact, doc["answer"]["items"], doc["answer"]["ignored"])
    assert contract["state"] == "locked", contract.get("errors")
    assert contract["language"] == "id"
