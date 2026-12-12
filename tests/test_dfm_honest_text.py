"""Honest DFM text: the reply names the rules actually checked.

Imitates tests/test_dfm_in_loop.py: same in-process pipeline, same
contract, same single enclosed-cavity DFM rule. The produced text must
state the number and name of the checked rule(s) and that other rules
for the process do not exist in IDRIS yet -- never a bare
"DFM: ran (pass)" without a rule name, which sounds like every CNC
rule passed.
"""

from __future__ import annotations

import pytest

import ai_budget
import design_gate
import design_pipeline

BRIEF = "bracket aluminium 80 x 60 x 10 mm, empat lubang diameter 8 mm, CNC"
MEASURED = {"volume": 42000.0, "bounds": [[0, 0, 0], [80, 60, 10]],
            "solid_count": 1}


@pytest.fixture(autouse=True)
def _clean_budget():
    ai_budget.reset()
    yield
    ai_budget.reset()


def _contract(with_process=True, quote="CNC"):
    items = [
        {"id": "d1", "kind": "dimension", "name": "length",
         "target": "80 mm", "quote": "80 x 60 x 10 mm", "required": True},
        {"id": "dfm:cavity", "kind": "dfm", "name": "closed internal cavity",
         "target": "process: cnc", "quote": None, "required": True},
    ]
    if with_process:
        items.append({"id": "p1", "kind": "process", "name": "process",
                      "target": "CNC", "quote": quote, "required": True})
    return {"items": items, "features": []}


def _measured(status="pass"):
    check = {"id": "cavity", "check": "closed internal cavity",
             "status": status, "value": 0 if status == "pass" else 1,
             "unit": "count", "message": "no closed internal cavity",
             "source": "design_dfm", "source_status": "checked"}
    return {"ok": True, "files": [], "measured": MEASURED,
            "dfm": {"checks": [check]}}


def _writer(payload=None):
    def ask(_messages, **_kw):
        return payload or {"script": "box", "fea": None,
                           "params": {}, "variants": []}
    return ask


class Build:
    def __init__(self, measured=None):
        self.measured = measured or _measured()
        self.calls = []

    def __call__(self, recipe, job, brief):
        self.calls.append((recipe, job, brief))
        return self.measured


def _run(contract=None, build=None, rounds=1):
    contract = contract or _contract()
    build = build or Build()
    out = design_pipeline.run(BRIEF, contract=contract,
                              ask_recipe=_writer(), build=build,
                              rounds=rounds)
    return out, build


def test_dfm_text_names_the_one_rule_checked():
    out, _build = _run()
    result = out["result"]
    rows = [r for r in result["items"] if r["kind"] == "dfm"]
    assert [r["id"] for r in rows] == ["dfm:cavity"]
    assert rows[0]["state"] == "pass"
    gate_out = {"dfm_status": "pass", "fea_status": "pass",
                "result": result}
    text = design_gate._dfm_fea(gate_out)
    assert "1" in text
    assert "enclosed cavity" in text
    assert "do not exist in IDRIS yet" in text
    assert "DFM: ran (pass)" not in text
    indonesian = design_gate._dfm_fea(gate_out, indonesian=True)
    assert "1 aturan dicek (rongga tertutup)" in indonesian
    assert "belum ada di IDRIS" in indonesian
    report = design_gate._report(
        {**gate_out, "rows": [], "summary": {}}, BRIEF + " -- report")
    assert "DFM: ran (pass) \u2014 1 rule checked (enclosed cavity)" in report
