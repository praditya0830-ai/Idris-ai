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

BRIEF = "bracket aluminium 100 x 60 x 8 mm, CNC milling"
MEASURED = {"volume": 48000.0, "bbox": [100.0, 60.0, 8.0],
            "bbox_size": [100.0, 60.0, 8.0], "solids": 1, "shells": 1,
            "inner_shells": 0, "watertight": True}


@pytest.fixture(autouse=True)
def _no_budget_file(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_BUDGET_FILE", str(tmp_path / "budget.json"))
    ai_budget._reload()
    yield
    ai_budget._reload()


def _contract():
    return {
        "items": [
            {"id": "bbox:x", "kind": "dimension", "name": "length 100",
             "target": "100 mm", "quote": "100", "required": True},
            {"id": "dfm:cavity", "kind": "dfm", "name": "closed internal cavity",
             "target": "process: cnc", "quote": None, "required": True},
            {"id": "process", "kind": "process", "name": "cnc",
             "target": "cnc", "quote": "CNC milling", "required": True},
        ],
        "features": [],
        "notes": [],
    }


def _measured(value, units="mm"):
    return {"value": value, "units": units, "available": True}


def _writer(brief, variants, engine, **kw):
    return {"ok": True, "variants": [{
        "name": "a", "label": "A", "file": "a.step", "summary": "bracket",
        "params": {}, "measured": MEASURED,
    }]}


class Build:
    def __init__(self):
        self.steps = []

    def __call__(self, script):
        self.steps.append(script)
        return {"ok": True, "files": [], "report": "", "stdout": "",
                "returncode": 0, "measured": MEASURED}


def _run():
    contract = _contract()
    build = Build()
    out = design_pipeline.run(
        BRIEF,
        call_model=lambda _p: "x",
        generate_cad=build,
        extract=lambda _b, **_k: contract,
        measure=lambda _f: {"length_mm": _measured(100.0),
                            "width_mm": _measured(60.0),
                            "height_mm": _measured(8.0)},
        write_variants=_writer,
        fea_run=lambda **_k: {"ok": False, "error": "not run"},
        max_rounds=1,
    )
    return out, build


def test_dfm_text_names_the_one_rule_checked():
    out, _build = _run()
    rows = [r for r in out["result"]["items"] if r["kind"] == "dfm"]
    assert [r["id"] for r in rows] == ["dfm:cavity"]
    assert rows[0]["state"] == "pass"
    gate_out = {"dfm_status": "pass", "fea_status": "pass",
                "result": out["result"]}
    text = design_gate._dfm_fea(gate_out)
    assert "1" in text
    assert "enclosed cavity" in text
    assert "do not exist in IDRIS yet" in text
    assert "DFM: ran (pass)" not in text
    indonesian = design_gate._dfm_fea(gate_out, indonesian=True)
    assert "1 aturan dicek (rongga tertutup)" in indonesian
    assert "belum ada di IDRIS" in indonesian
    report = design_gate._report({**gate_out, "rows": [], "summary": {}}, BRIEF + " -- report")
    assert "DFM: ran (pass) \u2014 1 rule checked (enclosed cavity)" in report
