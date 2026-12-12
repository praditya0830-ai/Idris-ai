"""Honest DFM text: the reply names the rules actually checked.

Imitates tests/test_dfm_in_loop.py: same in-process pipeline, same
contract, same single enclosed-cavity DFM rule. The produced text must
state the number and name of the checked rule(s) and that other rules
for the process do not exist in IDRIS yet -- never a bare
"DFM: ran (pass)" that sounds like every CNC rule passed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import design_gate  # noqa: E402
from contract_pipeline import run_pipeline  # noqa: E402
from engine import MockEngine  # noqa: E402

BRIEF = "bracket 80 x 50 x 10 mm, empat lubang M6, cnc milling"
SCRIPT = json.dumps({
    "variants": [{"name": "V1", "description": "plate",
                  "features": [{"op": "box", "dx": 80, "dy": 50, "dz": 10}],
                  "assumptions": [], "warnings": []}],
    "assumptions": [], "warnings": [],
})


def _run():
    return run_pipeline(BRIEF, engine=MockEngine(script=SCRIPT), max_repairs=0)


def test_dfm_text_names_the_one_rule_checked():
    out, _audit = _run()
    rows = [r for r in out["result"]["items"] if r["kind"] == "dfm"]
    assert [r["id"] for r in rows] == ["dfm:cavity"]
    assert rows[0]["verdict"] == "pass"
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
    report = design_gate._report({**gate_out, "rows": [], "summary": {}}, BRIEF)
    assert "1 rule checked (enclosed cavity)" in report
    assert "DFM: ran (pass) \u2014 1 rule checked (enclosed cavity)" in report
