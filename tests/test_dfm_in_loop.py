"""Phase 2 of 12 Dec 2026: DFM is inside the loop, from the brief's process to a contract row.

The gap these tests close: `design_pipeline` never sent `dfm=` to the worker, so every card of the one door said
"DFM: not checked" even when the brief named a process. The worker had the rules; nothing asked it.

What is checked here, on a fake worker and a fake writer (no kernel, no provider, no network):

  * a brief that names a process sends that process to the worker, in the worker's own spelling;
  * each rule the worker judged becomes a contract row of `kind: "dfm"`, label `derived`, with its own value and
    limit - never a bare pass;
  * a failed rule makes the round red, so the variant is not done;
  * a rule the worker could not judge is `not_checked` with its reason, and it does not decide `done`;
  * a brief that names no process asks for no DFM rule, writes no row, and says so;
  * a build that takes no `dfm` argument (an older test) is still called, without it.
"""
from __future__ import annotations

import pytest

import ai_budget
import design_dfm
import design_pipeline

BRIEF = "bikin braket L pelat baja 3 mm, 60 mm, CNC"
MEASURED = {"state": "ok", "bounds": [[0, 0, 0], [60, 40, 20]], "volume": 1.0}


@pytest.fixture(autouse=True)
def _clean_budget():
    ai_budget.reset()
    yield
    ai_budget.reset()


def _contract(with_process=True, quote="CNC") -> dict:
    items = [{"id": "d1", "kind": "dimension", "quote": "60 mm", "value": 60, "value_mm": 60,
              "unit": "mm", "target": "width", "label": "given"}]
    if with_process:
        items.insert(0, {"id": "pr1", "kind": "process", "quote": quote, "value": quote, "label": "given"})
    return {"state": "locked", "brief_text": BRIEF, "items": items, "ignored": [], "conflicts": [],
            "language": "en"}


def _measured(status="pass", value=0, message="every void is open to the outside: no closed cavity") -> dict:
    got = dict(MEASURED)
    got["dfm"] = {"checks": [{"id": "cavity", "check": "closed internal cavity", "status": status,
                              "unit": "count", "value": value, "message": message,
                              "source": "a workshop rule", "source_status": "guideline, source not verified"}],
                  "asked": True}
    return got


def _writer(payload=None):
    def ask(_payload):
        return {"steps": [{"id": "s1", "type": "sketch", "satisfies": ["d1"], "p": {}}], "process": "CNC"}
    ask.default = False
    return ask


class Build:
    """The worker's door, with the arguments the pipeline passes. It records the DFM request it was given."""

    def __init__(self, measured=None):
        self.measured = measured or _measured()
        self.calls = []

    def __call__(self, steps, sections=None, render=None, dfm=None):
        self.calls.append({"steps": steps, "dfm": dfm})
        return self.measured


def _run(contract=None, build=None, rounds=1):
    build = build or Build()
    out = design_pipeline.run(BRIEF, contract=contract or _contract(), ask_recipe=_writer(), build=build,
                              rounds=rounds)
    return out, build


# ------------------------------------------------------------------ the word the brief names
def test_the_brief_s_process_word_is_the_worker_s_word():
    assert design_dfm.process_word("3-axis CNC milling") == "cnc-3-axis"
    assert design_dfm.process_word("CNC") == "cnc"
    assert design_dfm.process_word("sheet metal") == "sheet-metal"
    assert design_dfm.process_word("lpbf") == "lpbf"
    assert design_dfm.process_word("") is None


def test_a_process_row_whose_value_is_empty_still_names_the_process():
    contract = {"items": [{"id": "pr1", "kind": "process", "quote": "CNC", "value": None}]}
    word, item = design_dfm.process_of(contract)
    assert word == "cnc" and item["id"] == "pr1"


def test_a_brief_with_no_process_asks_the_worker_for_no_dfm_and_writes_no_row():
    out, build = _run(contract=_contract(with_process=False))
    assert build.calls and build.calls[0]["dfm"] is None
    assert out["state"] == "done", out.get("error")
    rows = [r for r in out["result"]["items"] if r.get("kind") == "dfm"]
    assert rows == []
    assert out["result"]["dfm"]["state"] == "not_checked"
    assert "the brief names no process" in out["result"]["dfm"]["reason"]


# ------------------------------------------------------------------ the rule becomes a row
def test_the_brief_s_process_is_sent_and_its_rule_becomes_a_contract_row():
    out, build = _run()
    assert build.calls[0]["dfm"]["process"] == "cnc", build.calls[0]["dfm"]
    assert build.calls[0]["dfm"]["powder_escape_min_mm"] == 0.5
    rows = [r for r in out["result"]["items"] if r.get("kind") == "dfm"]
    assert len(rows) == 1, rows
    row = rows[0]
    assert row["id"] == "dfm:cavity" and row["label"] == "derived"
    assert row["value"] == 0 and row["limit"] == 0
    assert row["state"] == "pass" and row["observed_display"] == "every void is open to the outside: no closed cavity"
    assert out["state"] == "done", out.get("error")
    assert out["result"]["dfm"]["state"] == "pass"
    # the card and the answer read the same row: a DFM that ran and passed is never printed as "not checked"
    import variant_status
    assert variant_status.dfm_status({"dfm": out["result"]["dfm"]}) == "pass"


def test_a_failed_dfm_rule_stops_the_variant_from_being_done():
    out, _build = _run(build=Build(_measured("fail", 2, "closed internal cavity cannot be machined: 2 enclosed voids")))
    assert out["state"] != "done", out["state"]
    assert out["result"]["done"] is False
    assert out["result"]["dfm"]["state"] == "fail"
    failed = [r["id"] for r in out["result"]["failed"]]
    assert "dfm:cavity" in failed, failed
    # the worker's own words are on the row, so the panel and the writer both see why it is red
    assert "closed internal cavity cannot be machined" in out["result"]["dfm"]["failed"][0]["reason"]


def test_a_rule_the_worker_could_not_judge_is_not_checked_and_does_not_block_done():
    out, _build = _run(build=Build(_measured("not_checked", None,
                                            "no closed-cavity rule for process 'fdm'; the cavity was not judged")))
    rows = [r for r in out["result"]["items"] if r.get("kind") == "dfm"]
    assert rows and rows[0]["state"] == "not_checked"
    assert "no closed-cavity rule" in rows[0]["reason"]
    assert out["state"] == "done", out.get("error")
    assert out["result"]["dfm"]["state"] == "not_checked"
    # it is listed with the rule, not with the contract items nobody could measure
    assert [r["id"] for r in out["result"]["dfm_unchecked"]] == ["dfm:cavity"]
    assert "dfm:cavity" not in [r.get("id") for r in out["result"]["unchecked"]]


def test_a_build_that_does_not_return_a_dfm_block_is_not_checked_with_its_reason():
    out, _build = _run(build=Build(dict(MEASURED)))
    rows = [r for r in out["result"]["items"] if r.get("kind") == "dfm"]
    assert rows[0]["state"] == "not_checked" and "did not return a DFM block" in rows[0]["reason"]
    assert out["state"] == "done"


# ------------------------------------------------------------------ the seam itself
def test_a_build_without_the_dfm_argument_is_called_the_old_way():
    calls = []

    def old(steps, sections=None, render=None):
        calls.append(steps)
        return _measured()

    got = design_pipeline._build_with_dfm(old, [{"id": "s1", "type": "sketch", "p": {}}], ("iso",),
                                          {"process": "cnc"})
    assert calls and got["dfm"]["checks"]
    assert design_pipeline._takes_dfm(old) is False
