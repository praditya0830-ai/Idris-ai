"""S3-2 of 15 Dec 2026: every judge door returns the same decision row format."""
from __future__ import annotations

import json
import pathlib
import re

import contract_check
import decision_format
import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
BRIEFS = ROOT / "fixtures" / "briefs"
READS = ROOT / "fixtures" / "claude_read"


def contract(name: str) -> dict:
    brief = (BRIEFS / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")
    ans = json.loads((READS / f"bughunt-6des-{name}.json").read_text(encoding="utf-8"))["answer"]
    got = read_contract.build(brief, ans["items"], ans["ignored"])
    assert got["state"] == "locked", got.get("errors")
    return got


def test_repairable_by_is_derived_from_provenance() -> None:
    assert decision_format.repairable_by("given") == "engineer"
    assert decision_format.repairable_by("assumed") == "brain"
    assert decision_format.repairable_by("computed") == "brain"
    assert decision_format.repairable_by("standard:EN 1993-1-8", "hole edge EN 1993-1-8") == "engineer"
    assert decision_format.repairable_by("standard:EN 1993-1-8", "a bracket") == "brain"
    assert decision_format.repairable_by("catalog:bearing 6209", "bearing 6209 housing") == "engineer"
    assert decision_format.repairable_by("catalog:bearing 6209", "a housing") == "brain"


def test_every_contract_row_carries_the_shared_fields() -> None:
    c = contract("k1")
    got = contract_check.check(c, {"bounds": [[0, 0, 0], [40, 60, 40]], "planes": [], "angles": [],
                                   "cylinders": [], "removed": []}, {"material": "steel", "process": "cnc"})
    assert got["items"]
    for row in got["items"]:
        for field in ("measured", "limit", "origin", "comparison", "repairable_by", "reason", "suggestion_hint"):
            assert field in row, (field, row)
        assert row["origin"] == row["provenance"]
        assert row["repairable_by"] == decision_format.repairable_by(row["origin"], c.get("brief_text", ""))
        if row.get("suggestion_hint"):
            assert not re.search(r"\d", row["suggestion_hint"]), row["suggestion_hint"]
        if isinstance(row.get("value"), (int, float)) and not isinstance(row.get("value"), bool):
            assert row.get("measured") is not None and row.get("limit") is not None, row


def test_rows_with_given_and_assumed_are_routed_to_the_right_repairer() -> None:
    rows = decision_format.decorate([
        {"id": "g1", "kind": "dimension", "quote": "40 mm", "value": 40, "state": "fail", "provenance": "given",
         "observed": {"value": 30}, "reason": "measured 30 against 40"},
        {"id": "a1", "kind": "dimension", "quote": "wall", "value": 5, "state": "fail", "provenance": "assumed",
         "observed": {"value": 2}, "reason": "measured 2 against 5"},
    ], brief="a bracket 40 mm wide")
    assert rows[0]["repairable_by"] == "engineer"
    assert rows[0]["measured"] == 30 and rows[0]["limit"] == 40 and rows[0]["origin"] == "given"
    assert rows[1]["repairable_by"] == "brain"
    assert rows[1]["origin"] == "assumed"
    assert rows[0]["comparison"] and rows[0]["reason"] and rows[0]["suggestion_hint"]
    assert not re.search(r"\d", rows[0]["suggestion_hint"])
    assert not re.search(r"\d", rows[1]["suggestion_hint"])


def test_c1_repairable_by_is_never_read_from_the_row():
    rows = [{"id": "d1", "kind": "dimension", "state": "conflict", "origin": "given",
             "repairable_by": "brain", "reason": "tampered"}]
    got = decision_format.decorate(rows, "pelat 100 mm")
    assert got[0]["repairable_by"] == "engineer"
    rows2 = [{"id": "sanity:x", "kind": "sanity", "state": "conflict", "origin": "computed",
              "repairable_by": "engineer", "reason": "given inputs"}]
    assert decision_format.decorate(rows2, "")[0]["repairable_by"] == "engineer"
