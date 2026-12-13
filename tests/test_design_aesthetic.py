"""P6 (13 Dec 2026): the designer's eye is a report, never a pass.

The one test that matters: a brief that asks for a look gets a row that is `reported` -- shown, labelled, and not
part of `done` -- and a brief that asks for no look gets no row at all. The vision reading is mocked; nothing here
calls a model.
"""
from __future__ import annotations

import contract_check
import design_aesthetic
import design_dfm


def test_a_brief_that_asks_for_a_look_names_the_words_it_came_from():
    items = design_aesthetic.items({"brief_text": "braket aluminium, tolong yang rapi dan proporsional"})
    assert len(items) == 1
    r = items[0]
    assert r["kind"] == "aesthetic" and r["value"] is None
    assert r["words"] == ["rapi", "proporsional"]
    assert "proportion" in r["note"] and "never decides" in r["note"]


def test_a_brief_that_asks_for_no_look_adds_no_row():
    assert design_aesthetic.items({"brief_text": "braket aluminium 60 x 40 x 5, empat lubang Ø6"}) == []


def test_the_row_is_reported_and_never_a_pass_or_a_fail():
    contract = {"brief_text": "enclosure dengan tampilan modern look", "items": []}
    contract["items"] = design_aesthetic.items(contract)
    res = contract_check.check(contract, {}, None)
    row = [r for r in res["items"] if r["id"] == "aesthetic:look"][0]
    assert row["state"] == "reported" and row["counted"] is False
    assert "designer look judges" in row["reason"]
    assert not [r for r in res["items"] if r["state"] in ("pass", "fail") and r["id"] == "aesthetic:look"]


def test_an_aesthetic_row_never_makes_a_job_done_by_itself():
    contract = {"brief_text": "part yang indah", "items": design_aesthetic.items({"brief_text": "part yang indah"})}
    res = contract_check.check(contract, {}, None)
    assert res["done"] is False          # a report is not evidence that the part meets a size


def test_a_vision_reading_is_optional_and_never_a_verdict(monkeypatch):
    assert design_aesthetic.look(None)["status"] == "not_checked"
    assert design_aesthetic.look(b"png", provider=None)["status"] == "not_checked"
    got = design_aesthetic.look(b"png", provider="mocked")
    assert got["status"] == "reported" and "text" in got and got["text"] is None
    assert "never" in got["message"]


def test_attach_adds_the_report_row_once():
    contract = {"brief_text": "braket CNC dengan clean lines", "items": []}
    out = design_dfm.attach({"items": []}, {}, contract)
    ids = [r["id"] for r in out["items"] if isinstance(r, dict)]
    assert ids.count("aesthetic:look") == 1
    again = design_dfm.attach(out, {}, contract)
    ids = [r["id"] for r in again["items"] if isinstance(r, dict)]
    assert ids.count("aesthetic:look") == 1
