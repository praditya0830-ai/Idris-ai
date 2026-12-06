"""Part 4: S1's two parts, the Ø25 interface they share, and a retry that touches only the part that is wrong."""
from __future__ import annotations

import json
import pathlib

import assembly_contract
import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-s1.txt").read_text(encoding="utf-8")
ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-s1.json").read_text(encoding="utf-8"))["answer"]


def contract() -> dict:
    got = read_contract.build(BRIEF, ANSWER["items"], ANSWER["ignored"])
    assert got["state"] == "locked", got.get("errors")
    return got


# The exact S1 brief says no shared bore, so the interface rule is exercised on a brief that states one.
IFACE_BRIEF = "A gear and a housing share a shaft and bore 25 mm."


def iface_contract() -> dict:
    got = read_contract.build(IFACE_BRIEF, [
        {"id": "g1", "kind": "shape", "quote": "gear", "value": "gear", "unit": None, "target": "gear"},
        {"id": "g2", "kind": "count", "quote": "gear", "value": 1, "unit": None, "target": "gear"},
        {"id": "h1", "kind": "shape", "quote": "housing", "value": "housing", "unit": None, "target": "housing"},
        {"id": "h2", "kind": "dimension", "quote": "25 mm", "value": 25, "unit": "mm", "target": "housing depth"},
        {"id": "i1", "kind": "dimension", "quote": "25 mm", "value": 25, "unit": "mm", "target": "shaft and bore"},
    ])
    assert got["state"] == "locked", got.get("errors")
    return got


def measured(d: float, ok: bool = True) -> dict:
    return {"state": "ok" if ok else "failed",
            "cylinders": [{"diameter": d, "kind": "hole", "center": [0, 0, 0], "axis": "z", "length": 20}]}


def test_s1_reads_as_two_parts_and_no_shared_size_is_invented():
    c = contract()
    parts, loose = assembly_contract.parts_of(c)
    names = {p["name"] for p in parts}
    assert names == {"gear", "housing"}, names
    housing = next(p for p in parts if p["name"] == "housing")
    assert {120.0, 80.0, 60.0} <= {float(v) for v in housing["sizes"]}
    # the exact brief states no shaft and no bore, so no interface may come out of thin air
    assert assembly_contract.interfaces_of(c, parts, loose) == []


def test_a_stated_shaft_and_bore_is_the_interface():
    c = iface_contract()
    parts, loose = assembly_contract.parts_of(c)
    iface = assembly_contract.interfaces_of(c, parts, loose)
    assert any(abs(r["value_mm"] - 25.0) <= 0.05 for r in iface), iface


def test_a_matching_assembly_is_done():
    calls = []

    def run_part(part, feedback=None, attempt=1):
        calls.append(part["name"])
        return {"state": "done", "measured": measured(25.0), "steps": [{"id": 1, "type": "sketch", "p": {}}]}

    got = assembly_contract.run(iface_contract(), run_part=run_part,
                               assembly_check=lambda parts: {"ok": True, "clashes": [], "axes": [],
                                                             "reason": None})
    assert got["state"] == "done", got["reason"]
    assert sorted(set(calls)) == ["gear", "housing"]


def test_a_part_with_the_wrong_bore_is_the_only_one_designed_again():
    attempts = {"gear": 0, "housing": 0}

    def run_part(part, feedback=None, attempt=1):
        attempts[part["name"]] += 1
        d = 20.0 if part["name"] == "gear" and attempts["gear"] == 1 else 25.0
        return {"state": "done", "measured": measured(d), "steps": [{"id": 1, "type": "sketch", "p": {}}]}

    got = assembly_contract.run(iface_contract(), run_part=run_part,
                               assembly_check=lambda parts: {"ok": True, "clashes": [], "axes": [],
                                                             "reason": None})
    assert got["state"] == "done", got["reason"]
    assert got["repeated"] == ["gear"]
    assert attempts["housing"] == 1


def test_an_interference_names_the_two_parts_and_repeats_only_them():
    seen = {"n": 0}

    def assembly(parts):
        seen["n"] += 1
        if seen["n"] == 1:
            return {"ok": False, "clashes": [{"a": "gear", "b": "housing", "volume": 12.5}],
                    "axes": [], "reason": "two parts interfere"}
        return {"ok": True, "clashes": [], "axes": [], "reason": None}

    def run_part(part, feedback=None, attempt=1):
        assert feedback is None or "interfere" in feedback or "assembly" in feedback
        return {"state": "done", "measured": measured(25.0), "steps": [{"id": 1, "type": "sketch", "p": {}}]}

    got = assembly_contract.run(contract(), run_part=run_part, assembly_check=assembly)
    assert got["state"] == "done"
    assert set(got["repeated"]) == {"gear", "housing"}
    assert got["attempts"] == {"gear": 2, "housing": 2}


def test_an_assembly_that_stays_broken_is_not_finished_with_a_real_reason():
    def run_part(part, feedback=None, attempt=1):
        return {"state": "done", "measured": measured(25.0), "steps": [{"id": 1, "type": "sketch", "p": {}}]}

    got = assembly_contract.run(contract(), run_part=run_part,
                               assembly_check=lambda parts: {"ok": False, "clashes": [
                                   {"a": "gear", "b": "housing", "volume": 3}],
                                   "axes": [], "reason": "two parts interfere"})
    assert got["state"] == "not_finished"
    assert "two parts interfere" in got["reason"]
    assert "gear" in got["reason"] or "assembly" in got["reason"]
    assert "None of this part's variants could be built" not in got["reason"]


def test_a_contract_with_one_part_is_not_an_assembly():
    c = read_contract.build("A bracket 40 x 60 x 3 mm in steel.", [
        {"id": "d1", "kind": "dimension", "quote": "40 x 60 x 3 mm", "value": 40, "unit": "mm"},
        {"id": "d2", "kind": "dimension", "quote": "40 x 60 x 3 mm", "value": 60, "unit": "mm"},
        {"id": "d3", "kind": "dimension", "quote": "40 x 60 x 3 mm", "value": 3, "unit": "mm"}])
    assert c["state"] == "locked", c.get("errors")
    got = assembly_contract.run(c, run_part=lambda p, **k: {"state": "done"})
    assert got["state"] == "not_an_assembly"
    assert "fewer than two parts" in got["reason"]
