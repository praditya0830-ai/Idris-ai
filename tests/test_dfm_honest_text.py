"""Honest DFM text: the reply names the DFM rules that were really checked.

The text is built only from the kind:"dfm" rows of the judged result, so the test feeds design_gate a judged
result with one enclosed-cavity row, exactly the shape design_dfm.attach writes (id "dfm:<rule>", state).
"""

from __future__ import annotations

import design_gate


def _result(state="pass", process="cnc", extra_rows=()):
    rows = [{"id": "dfm:cavity", "kind": "dfm", "name": "closed internal cavity", "label": "derived",
             "state": state, "target": f"process: {process}"}]
    rows.extend(extra_rows)
    return {"items": [{"id": "d1", "kind": "dimension", "state": "pass"}] + rows,
            "dfm": {"state": state, "process": process}}


def _out(state="pass", **kw):
    return {"dfm_status": state, "fea_status": "not_checked", "result": _result(state, **kw)}


def test_the_dfm_text_names_the_one_rule_checked():
    text = design_gate._dfm_fea(_out())
    assert "1 rule checked (enclosed cavity)" in text
    assert "do not exist in IDRIS yet" in text
    assert "DFM: ran (pass)" not in text


def test_the_indonesian_text_names_the_rule_too():
    text = design_gate._dfm_fea(_out(), indonesian=True)
    assert "1 aturan dicek (rongga tertutup)" in text
    assert "belum ada di IDRIS" in text


def test_the_report_never_says_ran_pass_without_the_rule():
    report = design_gate._report(_out(), "enclosure 80 x 50 x 30, CNC. Report which dimensions were modeled")
    assert "1 rule checked (enclosed cavity)" in report
    assert "DFM: ran (pass)." not in report


def test_no_dfm_row_means_no_rule_sentence():
    out = {"dfm_status": "not_checked", "fea_status": "not_checked",
           "result": {"items": [{"id": "d1", "kind": "dimension", "state": "pass"}], "dfm": {"state": "not_checked"}}}
    assert "rule checked" not in design_gate._dfm_fea(out)
    assert design_gate._dfm_checked_text(out) == ""


def test_an_unjudged_rule_is_not_counted_as_checked():
    out = _out(extra_rows=[{"id": "dfm:corner", "kind": "dfm", "name": "internal corner radius",
                            "state": "not_checked", "target": "process: cnc"}])
    assert "1 rule checked (enclosed cavity)" in design_gate._dfm_checked_text(out)
