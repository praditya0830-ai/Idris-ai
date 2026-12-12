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

BRIEF = "bracket 80x50x8 mm, CNC"
MEASURED = {"state": "ok", "bounds": [80.0, 50.0, 8.0], "solids": 1,
            "shells": 1, "inner_shells": 0, "watertight": True,
            "volume": 32000.0}


@pytest.fixture(autouse=True)
def _no_budget_file(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_BUDGET_FILE", str(tmp_path / "budget.json"))
    ai_budget.reset()
    yield
    ai_budget.reset()


def _contract(with_process=True, with_dfm_row=True):
    items = [{"id": "d1", "kind": "dimension", "name": "length",
              "target": "80 mm", "quote": "80x50x8 mm", "required": True}]
    if with_dfm_row:
        items.append({"id": "dfm:cavity", "kind": "dfm",
                      "name": "closed internal cavity",
                      "target": "process: cnc", "quote": None,
                      "required": True})
    if with_process:
        items.append({"id": "pr1", "kind": "process", "quote": "CNC",
                      "value": "CNC"})
    return {"state": "locked", "brief_text": BRIEF, "items": items,
            "ignored": [], "conflicts": [], "language": "en"}


def _writer(fea=None):
    def ask(_messages, **_kw):
        return {"state": "ok", "recipe": {
            "script": "box", "fea": fea, "params": {},
            "variants": [{"name": "A", "file": "a.step",
                          "summary": "bracket", "params": {},
                          "measured": MEASURED}]}}
    return ask


class Build:
    def __init__(self, measured=None):
        self.measured = measured or _measured()
        self.calls = []

    def __call__(self, recipe, job, brief):
        self.calls.append((recipe, job, brief))
        return self.measured


def _measured(inner_shells=0, solids=1):
    measured = dict(MEASURED, inner_shells=inner_shells, solids=solids)
    got = {"ok": True, "files": ["a.step"], "measured": measured}
    status = "pass" if inner_shells == 0 else "fail"
    value = inner_shells
    message = ("no closed internal cavity" if status == "pass" else
               f"{inner_shells} closed internal cavity: a tool cannot reach it")
    got["dfm"] = {"checks": [{"id": "cavity", "check": "closed internal cavity",
                               "status": status, "unit": "count",
                               "value": value, "message": message,
                               "source": "a workshop rule",
                               "source_status": "guideline, source not verified"}],
                  "asked": True}
    return got


def _run(measured=None, contract=None, fea=None, rounds=1):
    contract = contract or _contract()
    build = Build(measured)
    out = design_pipeline.run(BRIEF, contract=contract,
                              ask_recipe=_writer(fea), build=build,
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
