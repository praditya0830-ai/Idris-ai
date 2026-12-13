"""P4 (13 Dec 2026): a standard IDRIS does not hold is a candidate reference, never a result.

The test that matters is the last one: the row is `cited`, so it is shown and it never decides `done`. A candidate
carries a title and a URL, and no value is copied from it into a check.
"""
from __future__ import annotations

import contract_check
import design_dfm
import design_refs


def test_the_standards_a_brief_names_are_read_with_their_numbers():
    got = design_refs.standards_in("braket sesuai ASME B31.3 dan ISO 2768-1, DIN 332, rumus sambungan")
    assert got == ["ASME B31.3", "ISO 2768-1", "DIN 332"]


def test_the_standards_idris_holds_are_recognised_and_the_others_are_not():
    assert design_refs.is_held("ISO 2768-1") and design_refs.is_held("ISO 6336-2")
    assert design_refs.is_held("EN 1999-1-1") and design_refs.is_held("AWS D1.1")
    assert not design_refs.is_held("ASME B31.3") and not design_refs.is_held("DIN 332")


def test_a_standard_idris_does_not_hold_becomes_a_candidate_row_with_its_title_and_url(monkeypatch):
    from research import reference_db
    monkeypatch.setattr(reference_db, "find",
                        lambda topic: [{"title": "ASME B31.3 process piping (guide)", "url": "https://example.org/b313",
                                        "kind": "standard"}])
    items = design_refs.items({"brief_text": "pipa sesuai ASME B31.3, tekanan 10 bar"})
    assert len(items) == 1
    r = items[0]
    assert r["kind"] == "standard" and r["value"] is None
    assert "not in IDRIS's verified tables" in r["note"]
    assert "kandidat referensi: ASME B31.3 process piping (guide) (https://example.org/b313)" in r["note"]


def test_a_standard_with_nothing_stored_still_gets_a_row_and_says_so(monkeypatch):
    from research import reference_db
    monkeypatch.setattr(reference_db, "find", lambda topic: [])
    r = design_refs.items({"brief_text": "poros dengan pasak DIN 332"})[0]
    assert "no reference was stored" in r["note"] and r["value"] is None


def test_a_brief_that_only_names_standards_idris_holds_gets_no_candidate_row():
    assert design_refs.items({"brief_text": "lubang tap M6 sesuai ISO 261, toleransi ISO 2768-m"}) == []


def test_the_row_is_cited_so_it_never_decides_done(monkeypatch):
    from research import reference_db
    monkeypatch.setattr(reference_db, "find",
                        lambda topic: [{"title": "EN 1090-1 guide", "url": "https://example.org/en1090"}])
    contract = {"brief_text": "rangka sesuai EN 1090-1", "items": design_refs.items(
        {"brief_text": "rangka sesuai EN 1090-1"})}
    res = contract_check.check(contract, {}, None)
    row = [r for r in res["items"] if r["id"] == "ref:en_1090_1"][0]
    assert row["state"] == "cited" and row["counted"] is False
    assert "not in IDRIS's verified tables" in row["reason"]
    assert res["done"] is False or "ref:en_1090_1" not in [r["id"] for r in res["items"] if r["state"] == "fail"]


def test_attach_adds_the_candidate_row_once(monkeypatch):
    from research import reference_db
    monkeypatch.setattr(reference_db, "find", lambda topic: [])
    contract = {"brief_text": "braket CNC aluminium sesuai ASME B31.3", "items": []}
    out = design_dfm.attach({"items": []}, {}, contract)
    ids = [r["id"] for r in out["items"] if isinstance(r, dict)]
    assert ids.count("ref:asme_b31_3") == 1
