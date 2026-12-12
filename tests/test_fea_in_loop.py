"""Phase 3 of 12 Dec 2026: strength inside the loop, only when the brief states a load.

The brief the phase names is the bracket: "bikin braket L baja 3 mm, dua lubang M8, tinggi 60 lebar 40, menahan
500 N di ujung, dibaut di dua lubang". These tests hold four things:

  * the load is the brief's number, in newtons, and a torque is not silently turned into a force;
  * a load with no stated support or position stops at `needs_input` with one question and no solve (nothing invented);
  * on the bracket brief the worker is asked for the solve with that load, and the row reads
    "max von Mises X MPa <= yield / FS = Y MPa";
  * a worker that is not there is `not_checked` with its reason, and a stress above yield / FS is not done.

The worker and the solver are fakes: `fea3d.static_analysis` is patched, so nothing here needs CalculiX, a network or
a provider.
"""
from __future__ import annotations

import json

import pytest

import ai_budget
import design_fea
import design_pipeline
import fea3d
import read_contract

BRIEF = ("bikin braket L baja 3 mm, dua lubang M8, tinggi 60 lebar 40, menahan 500 N di ujung, dibaut di dua lubang")


def _brief(support=True, end=True) -> str:
    text = "bikin braket L baja 3 mm, dua lubang M8, tinggi 60 lebar 40, menahan 500 N"
    if end:
        text += " di ujung"
    if support:
        text += ", dibaut di dua lubang"
    return text
MEASURED = {
    "state": "ok", "bounds": [[0, 0, 0], [60, 40, 20]], "volume": 42000.0,
    "mesh": {"format": "stl", "b64": "AAAA", "triangles": 12, "bytes": 84},
    "cylinders": [{"kind": "hole", "d": 9.0, "axis": "z", "center": [10.0, 10.0, 10.0], "length": 20.0},
                  {"kind": "hole", "d": 9.0, "axis": "z", "center": [50.0, 10.0, 10.0], "length": 20.0}],
    "planes": [{"center": [0.0, 20.0, 10.0], "normal": [-1.0, 0.0, 0.0], "area": 800.0},
               {"center": [60.0, 20.0, 10.0], "normal": [1.0, 0.0, 0.0], "area": 800.0}],
    "dfm": {"checks": [{"id": "cavity", "check": "closed internal cavity", "status": "pass", "unit": "count",
                        "value": 0, "message": "every void is open to the outside: no closed cavity"}]},
}


def _contract(load=True, support=True, end=True, factor=None) -> dict:
    q = {"CNC": "CNC", "60": "tinggi 60", "40": "lebar 40", "3": "baja 3 mm"}
    items = [
        {"id": "pr1", "kind": "process", "quote": "CNC", "value": "CNC", "label": "given"},
        {"id": "d1", "kind": "dimension", "quote": "tinggi 60", "value": 60, "value_mm": 60, "unit": "mm",
         "target": "height", "label": "given"},
    ]
    if load:
        quote = "menahan 500 N" + (" di ujung" if end else "")
        if support:
            quote = quote + ", dibaut di dua lubang"
        items.append({"id": "l1", "kind": "load", "quote": quote, "value": 500, "unit": "N", "label": "given"})
    if factor:
        items.append({"id": "f1", "kind": "safety_factor", "quote": f"faktor keamanan {factor}", "value": factor,
                      "unit": None, "label": "given"})
    return {"state": "locked", "brief_text": _brief(support, end), "items": items, "ignored": [],
            "conflicts": [], "language": "id"}


def _answer(stress=40.0, disp=0.4, deployed=True, state=None):
    body = {"deployed": deployed, "ok": True, "max_von_mises_mpa": stress, "max_disp_mm": disp,
            "material": {"name": "S235JR", "E_mpa": 210000.0, "nu": 0.3, "yield_mpa": 235.0},
            "safety_factor": {"value": round(235.0 / stress, 3), "required": 2.0, "pass": stress <= 117.5},
            "mesh": {"elements": 1000, "nodes": 2000}}
    if state:
        body = {"deployed": False, "state": state, "reason": fea3d.NOT_CONFIGURED}
    return 200, body


class Build:
    def __init__(self, measured=None):
        self.measured = measured or MEASURED
        self.calls = []

    def __call__(self, steps, sections=None, render=None, dfm=None):
        self.calls.append({"steps": steps, "dfm": dfm})
        return self.measured


def _writer():
    def ask(_payload):
        return {"steps": [{"id": "s1", "type": "sketch", "satisfies": ["d1"], "p": {}}], "process": "CNC"}
    ask.default = False
    return ask


@pytest.fixture(autouse=True)
def _clean_budget():
    ai_budget.reset()
    yield
    ai_budget.reset()


def _run(contract, monkeypatch, answer=None, material="baja"):
    seen = []
    shape = answer or _answer

    def fake(payload):
        seen.append(payload)
        return shape()

    monkeypatch.setattr(fea3d, "static_analysis", fake)
    out = design_pipeline.run(contract["brief_text"], contract=contract, ask_recipe=_writer(), build=Build(),
                              material=material, rounds=1)
    return out, seen


# ------------------------------------------------------------------ the load is the brief's number
def test_the_load_is_converted_from_the_brief_s_own_unit():
    def c(value, unit):
        return {"items": [{"id": "l1", "kind": "load", "quote": f"{value} {unit}", "value": value, "unit": unit}]}

    assert design_fea.loads(c(500, "N"))[0][0]["value_n"] == 500.0
    assert design_fea.loads(c(1.5, "kN"))[0][0]["value_n"] == 1500.0
    assert design_fea.loads(c(50, "kg"))[0][0]["value_n"] == pytest.approx(490.33, abs=0.01)


def test_a_torque_is_not_checked_with_its_reason_and_not_turned_into_a_force():
    contract = {"items": [{"id": "l1", "kind": "load", "quote": "torsi 20 Nm", "value": 20, "unit": "Nm"}]}
    forces, unhandled = design_fea.loads(contract)
    assert forces == [] and len(unhandled) == 1
    assert "torque" in unhandled[0]["reason"] and unhandled[0]["state"] == "not_checked"
    out = design_fea.analyse(contract, MEASURED, "baja")
    assert out["state"] == "not_checked" and out["solved"] is False


def test_a_load_with_no_stated_support_asks_one_question_and_solves_nothing(monkeypatch):
    out, seen = _run(_contract(support=False, end=False), monkeypatch)
    assert out["state"] == "needs_input"
    assert "how the part is held" in out["question"] and "where the load acts" in out["question"]
    assert seen == [], "a solve was sent although the brief does not say how the part is held"
    assert out["result"] is None


def test_a_load_at_the_end_but_no_support_still_asks(monkeypatch):
    out, seen = _run(_contract(support=False), monkeypatch)
    assert out["state"] == "needs_input" and "how the part is held" in out["question"]
    assert seen == []


# ------------------------------------------------------------------ the bracket brief
def test_the_bracket_brief_is_solved_with_the_brief_s_500_n(monkeypatch):
    out, seen = _run(_contract(), monkeypatch)
    assert len(seen) == 1, seen
    payload = seen[0]
    assert payload["loads"][0]["force_n"] == [0.0, 0.0, -500.0]
    assert payload["mesh"]["size_mm"] == pytest.approx(1.5)          # 60 mm / 40
    assert payload["material"]["yield_mpa"] == 235.0                 # S235, from IDRIS's row for baja
    assert len(payload["constraints"]) == 2, "the brief's two bolt holes are not both held"
    assert out["state"] == "done", out.get("error")
    rows = [r for r in out["result"]["items"] if r.get("kind") == "fea"]
    stress = [r for r in rows if r["id"] == "fea:stress"][0]
    assert stress["state"] == "pass"
    assert stress["value"] == 40.0 and stress["limit"] == 117.5      # 235 / the assumed FS 2.0
    assert stress["label"] == "derived"
    assert "yield / FS = 117.5 MPa" in stress["observed_display"]
    assert out["result"]["fea"]["state"] == "pass"


def test_the_brief_s_safety_factor_is_used_instead_of_the_assumed_one(monkeypatch):
    out, seen = _run(_contract(factor=1.5), monkeypatch)
    assert seen and seen[0]["options"]["fos_required"] == 1.5
    stress = [r for r in out["result"]["items"] if r.get("id") == "fea:stress"][0]
    assert stress["limit"] == pytest.approx(156.667, abs=0.001)


def test_a_stated_deflection_limit_is_checked_against_the_solved_deflection(monkeypatch):
    contract = _contract()
    # a limit is not a size of the solid, so it is not a `dimension` the kernel can measure; the reader writes it as
    # its own row and `design_fea` is what reads it
    contract["items"].append({"id": "df1", "kind": "report", "quote": "lendutan maksimal 1 mm",
                              "value": 1, "value_mm": 1, "unit": "mm", "target": "deflection limit"})
    out, _seen = _run(contract, monkeypatch, answer=lambda: _answer(disp=3.0))
    rows = [r for r in out["result"]["items"] if r.get("id") == "fea:deflection"]
    assert rows and rows[0]["state"] == "fail", rows
    assert rows[0]["value"] == 3.0 and rows[0]["limit"] == 1.0
    assert out["state"] != "done"


def test_a_stress_above_yield_over_the_factor_is_not_done(monkeypatch):
    out, _seen = _run(_contract(), monkeypatch, answer=lambda: _answer(stress=200.0))
    assert out["state"] != "done", out["state"]
    assert out["result"]["done"] is False and out["result"]["fea"]["state"] == "fail"
    assert "fea:stress" in [r["id"] for r in out["result"]["failed"]]
    assert "is above yield / FS" in out["error"]


def test_a_worker_that_is_not_there_is_not_checked_never_a_pass(monkeypatch):
    out, _seen = _run(_contract(), monkeypatch, answer=lambda: _answer(state="not_configured"))
    assert out["state"] == "done", out.get("error")
    rows = [r for r in out["result"]["items"] if r.get("kind") == "fea"]
    assert len(rows) == 1 and rows[0]["state"] == "not_checked"
    assert "not configured" in rows[0]["reason"]
    assert out["result"]["fea"]["state"] == "not_checked"


def test_a_brief_with_no_load_writes_no_strength_row(monkeypatch):
    out, seen = _run(_contract(load=False), monkeypatch)
    assert seen == []
    assert [r for r in out["result"]["items"] if r.get("kind") == "fea"] == []
    assert out["result"]["fea"]["state"] == "not_checked"
    assert "states no load" in out["result"]["fea"]["reason"]


def test_the_door_says_needs_input_and_asks_its_one_question(monkeypatch):
    """The job does not become `not_finished`: it asks, and the answer names the missing input."""
    import design_gate
    brief = "bikin braket baja 60 mm, menahan 500 N"

    def ask_read(_system, _user):
        return json.dumps({"items": [
            {"id": "d1", "kind": "dimension", "quote": "60 mm", "value": 60, "unit": "mm", "target": "width"},
            {"id": "l1", "kind": "load", "quote": "500 N", "value": 500, "unit": "N"}], "ignored": []})

    seen = []
    monkeypatch.setattr(fea3d, "static_analysis", lambda payload: seen.append(payload) or _answer())
    out = design_gate.run_job(brief, ask_read=ask_read, ask_recipe=_writer(), build=Build(), rounds=1)
    assert out["state"] == "needs_input", out.get("error")
    assert out["questions"] and "how the part is held" in out["questions"][0]["question"]
    assert "how the part is held" in out["answer"]
    assert seen == [], "a solve ran although the brief does not say how the part is held"


# ------------------------------------------------------------------ the reader's new item kinds
def test_the_answer_for_a_missing_support_is_the_question_itself():
    import design_gate
    text = design_gate._answer({"state": "needs_input", "question": "Where does the load act?"},
                               "bikin braket baja")
    assert "Where does the load act?" in text and "Tidak ada yang dibangun" in text          # the brief's language
    english = design_gate._answer({"state": "needs_input", "question": "Where does the load act?"},
                                  "make a steel bracket")
    assert "Nothing was built" in english
def test_a_load_item_is_validated_with_its_unit_and_kept_in_the_contract():
    items = [{"id": "l1", "kind": "load", "quote": "menahan 500 N", "value": 500, "unit": "N"}]
    contract = read_contract.build("bikin braket baja, menahan 500 N di ujung, dibaut di dua lubang", items)
    assert contract["state"] == "locked", contract.get("errors")
    assert [i["kind"] for i in contract["items"] if i["kind"] == "load"] == ["load"]


def test_a_load_with_a_length_unit_is_refused():
    items = [{"id": "l1", "kind": "load", "quote": "500 mm", "value": 500, "unit": "mm"}]
    contract = read_contract.build("menahan 500 mm", items)
    assert contract["state"] == "rejected"
    assert "a load carries its unit" in str(contract["errors"])
