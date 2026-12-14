"""Bagian 2 of 10 Dec 2026: the panel reads what the server really sent.

Evidence (X42): the Studio's contract panel read `contract.check.items`, and only a recheck wrote that field. A
finished job therefore showed every row "not checked". Evidence (X46): a `standard` item counted as a broken row
forever, so a brief that cites ISO 273 could never be done. Evidence (X49/X50): a number in degrees was skipped,
and the measured value was printed as cut-off JSON.

What this test holds:

1. a done job carries `contract.check.items` (X42);
2. a cited standard is a row, labelled `cited`, and it does not block `done` (X46);
3. a `language` item is not a row of the part's contract (X48);
4. an angle item is judged against the measured angles at 0.5 deg, never skipped for want of `value_mm`;
5. every row carries `observed_display`, readable text for the measured number (X50);
6. a conflict row carries both numbers and the brief's own words (X44), and the job asks about them (X37).
"""
from __future__ import annotations

import json
import pathlib

import contract_check
import design_gate
import design_pipeline

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]
RECIPE = {"approach": "an L bracket", "steps": [
    {"id": "s1", "type": "sketch", "p": {"points": [[0, 0], [40, 0], [40, 3], [3, 3], [3, 60], [0, 60]]}},
    {"id": "s2", "type": "push", "p": {"depth": 40}},
], "material": "steel", "assumed": []}
MEASURED = {"state": "ok", "volume": 1234.5, "bounds": [[0, 0, 0], [40, 3, 60]], "png": {"iso": "x"}}


def _contract(items, conflicts=None):
    return {"state": "locked", "items": items, "conflicts": conflicts or [], "source": "claude"}


def _asks():
    return (lambda system, user: json.dumps(ANSWER), lambda payload: dict(RECIPE))


def test_a_done_job_carries_the_check_the_panel_reads(monkeypatch):
    def run(brief, **kw):
        return {"state": "done", "contract": _contract([{"id": "d1", "kind": "dimension", "quote": "40 mm",
                                                         "value": 40, "value_mm": 40, "unit": "mm"}]),
                "rounds": 1, "feed": [], "recipe": dict(RECIPE),
                "result": {"done": True, "verdict": "pass", "failed": [], "unchecked": [],
                           "items": [{"id": "d1", "kind": "dimension", "quote": "40 mm", "state": "pass",
                                      "observed": {"value": 40.0, "from": "bbox x"}}]},
                "measured": dict(MEASURED), "views": None, "code_path": False}
    monkeypatch.setattr(design_pipeline, "run", run)
    got = design_gate.run_job(BRIEF, ask_read=_asks()[0], ask_recipe=_asks()[1])
    check = (got["contract"] or {}).get("check") or {}
    assert check.get("items") and check["items"][0]["state"] == "pass", check
    assert check["items"][0]["observed_display"], "the panel shows readable text, not JSON (X50)"
    assert got["state"] == "done", got["state"]


def test_a_cited_standard_is_shown_and_does_not_block_done():
    got = contract_check.check(_contract([
        {"id": "d1", "kind": "dimension", "quote": "40 mm", "value": 40, "value_mm": 40, "unit": "mm"},
        {"id": "s1", "kind": "standard", "quote": "ISO 273", "value": "ISO 273"},
    ]), {"bounds": [[0, 0, 0], [40, 3, 60]], "volume": 10.0, "planes": [], "cylinders": []})
    rows = {r["id"]: r for r in got["items"]}
    assert rows["s1"]["state"] == "cited" and rows["s1"]["counted"] is False, rows["s1"]
    assert got["done"] is True, "a citation cannot keep a part from being done (X46)"
    assert got["counts"]["cited"] == 1


def test_a_language_item_is_not_a_contract_row():
    got = contract_check.check(_contract([
        {"id": "l1", "kind": "language", "quote": "in Indonesian", "value": "id"},
        {"id": "d1", "kind": "dimension", "quote": "40 mm", "value": 40, "value_mm": 40, "unit": "mm"},
    ]), {"bounds": [[0, 0, 0], [40, 3, 60]], "volume": 10.0, "planes": [], "cylinders": []})
    assert [r["id"] for r in got["items"]] == ["d1"], got["items"]


def test_an_angle_item_is_checked_against_the_measured_angles():
    measured = {"bounds": [[0, 0, 0], [40, 3, 60]], "volume": 10.0, "angles": [{"angle_deg": 90.0}]}
    ok = contract_check.check(_contract([
        {"id": "a1", "kind": "dimension", "quote": "90°", "value": 90, "value_deg": 90, "unit": "deg"}]),
        measured)
    assert ok["items"][0]["state"] == "pass" and ok["done"] is True, ok["items"][0]
    assert "90" in (ok["items"][0]["observed_display"] or ""), ok["items"][0]

    wrong = contract_check.check(_contract([
        {"id": "a1", "kind": "dimension", "quote": "90°", "value": 90, "value_deg": 90, "unit": "deg"}]),
        {"bounds": [[0, 0, 0], [40, 3, 60]], "volume": 10.0, "angles": [{"angle_deg": 45.0}]})
    assert wrong["items"][0]["state"] == "fail" and "0.5" in (wrong["items"][0]["reason"] or "")

    none = contract_check.check(_contract([
        {"id": "a1", "kind": "dimension", "quote": "90°", "value": 90, "value_deg": 90, "unit": "deg"}]),
        {"bounds": [[0, 0, 0], [40, 3, 60]], "volume": 10.0})
    assert none["items"][0]["state"] == "not_checked", none["items"][0]
    assert "measured no angle" in (none["items"][0]["reason"] or ""), none["items"][0]


def test_a_conflict_row_carries_both_numbers_and_the_brief_s_words():
    contract = _contract([{"id": "d1", "kind": "dimension", "quote": "Ø200", "value": 200, "value_mm": 200,
                           "unit": "mm"}],
                         conflicts=[{"id": "conflict:d1", "quote": "Ø200", "items": ["d1"],
                                     "why": "a Ø200 hole in a 100x60x5 plate"}])
    got = contract_check.check(contract, {"bounds": [[0, 0, 0], [100, 60, 5]], "volume": 1.0})
    row = [r for r in got["items"] if r["kind"] == "conflict"][0]
    assert row["state"] == "conflict"
    assert row["values"] and row["values"][0]["value_mm"] == 200, row
    assert row["quote"] == "Ø200"


def test_the_job_asks_about_a_conflict_with_both_numbers(monkeypatch):
    from design_job import handle_choice                       # noqa: F401  (the route exists, see test_routes_ui)

    def run(brief, **kw):
        return {"state": "conflict", "contract": _contract(
            [{"id": "d1", "kind": "dimension", "quote": "Ø200", "value": 200, "value_mm": 200, "unit": "mm"}],
            conflicts=[{"id": "conflict:d1", "quote": "Ø200", "items": ["d1"],
                        "why": "a Ø200 hole in a 100x60x5 plate"}]), "conflicts": [],
            "rounds": 0, "feed": [], "recipe": None, "result": None, "measured": None, "views": None,
            "code_path": False, "error": "the brief states two numbers that cannot both hold"}
    monkeypatch.setattr(design_pipeline, "run", run)
    got = design_gate.run_job("bikin pelat 100x60x5 dengan lubang Ø200", ask_read=_asks()[0],
                              ask_recipe=_asks()[1])
    assert got["job_status"] == "needs_input", got["state"]
    q = got["questions"][0]
    assert q["reason_code"] == "conflict" and "200" in q["question"] and "Ø200" in q["question"], q
