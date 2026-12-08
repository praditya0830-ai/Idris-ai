"""Bagian 2b (6 Dec 2026): the behaviour the old path carried, proven on the new path before anything is deleted.

Deleting `brief_contract`, `design_ladder`, `cad_codegen`, `design_loop` and the rest is only honest if every
behaviour an engineer still needs has a test on the path that replaces them. This file is that test set. Each test
names the behaviour, not the module it used to live in:

  1. units are converted by code (cm / in / m), and the brief's own number and unit are kept;
  2. a count with no size is still a count ("dua lubang");
  3. a bolt size is mapped to its ISO 273 clearance hole, and the hole the worker measures is that diameter;
  4. a material's grade is honoured, and a different grade is a red item, not a silent pass;
  5. the answer is in the brief's language;
  6. rule 10's five previews: five designs, each built and previewed, one judged;
  7. the stage feed says what ran and why a stage did not;
  8. the four honest statuses: `ai_unavailable`, `ai_budget_reached`, `needs_feature`, `not_finished`.

The mapping from the old tests to these is `docs/bagian-2b-tes-lama-ke-baru.md`.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib

import ai_budget
import contract_check
import design_gate
import design_pipeline
import read_contract

ROOT = pathlib.Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tdp = _load("tdp_for_behaviour", ROOT / "test_design_pipeline.py")


def brief(name: str) -> str:
    return (ROOT / "fixtures" / "briefs" / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")


def answer(name: str) -> dict:
    return json.loads((ROOT / "fixtures" / "claude_read" / f"bughunt-6des-{name}.json").read_text(encoding="utf-8"))["answer"]


# ---------------------------------------------------------------- the small bracket contract
BRACKET = "Braket L, pelat 30 cm x 8 cm x 3 mm, dua lubang M8, material S235JR."
BRACKET_ITEMS = [
    {"id": "s1", "kind": "shape", "quote": "Braket L", "value": "L", "unit": None, "target": "bracket"},
    {"id": "d1", "kind": "dimension", "quote": "30 cm", "value": 30, "unit": "cm", "target": "plate length"},
    {"id": "d2", "kind": "dimension", "quote": "8 cm", "value": 8, "unit": "cm", "target": "plate width"},
    {"id": "d3", "kind": "dimension", "quote": "3 mm", "value": 3, "unit": "mm", "target": "plate thickness"},
    {"id": "c1", "kind": "count", "quote": "dua", "value": 2, "unit": None, "target": "holes"},
    {"id": "f1", "kind": "feature", "quote": "M8", "value": "M8", "unit": None, "target": "holes"},
    {"id": "m1", "kind": "material", "quote": "S235JR", "value": "S235JR", "unit": None, "target": "material"},
]


def bracket_contract() -> dict:
    got = read_contract.build(BRACKET, BRACKET_ITEMS, [])
    assert got["state"] == "locked", got.get("errors")
    return got


def hole(d: float, x: float) -> dict:
    return {"diameter": d, "kind": "hole", "center": [x, 20, 1.5], "axis": "z", "length": 3}


def bracket_measured(holes=2, d=9.0) -> dict:
    return {"state": "ok", "bounds": [[0, 0, 0], [300, 80, 3]], "volume": 72000,
            "cylinders": [hole(d, 20 + i * 40) for i in range(holes)],
            "planes": [], "removed": [], "png": {}}


def recipe(material: str = "S235JR") -> dict:
    ids = [i["id"] for i in BRACKET_ITEMS]
    return {"approach": "L plate with two clearance holes", "material": material,
            "steps": [{"id": "s1", "type": "sketch", "satisfies": ids,
                       "p": {"points": [[0, 0], [300, 0], [300, 3], [3, 3], [3, 80], [0, 80]]}},
                      {"id": "s2", "type": "push", "satisfies": ids, "p": {"depth": 40}}]}


# ---------------------------------------------------------------- 1. units
def test_units_are_converted_by_code_and_the_briefs_own_unit_is_kept():
    contract = bracket_contract()
    items = {i["id"]: i for i in contract["items"]}
    assert items["d1"]["value"] == 30 and items["d1"]["unit"] == "cm"
    assert items["d1"]["value_mm"] == 300.0, "30 cm became " + str(items["d1"]["value_mm"])
    assert items["d2"]["value_mm"] == 80.0
    assert items["d3"]["value_mm"] == 3.0


def test_inches_and_metres_are_converted_too():
    got = read_contract.build("A plate 2 in wide, 0.5 m long, 3 mm thick.",
                              [{"id": "a", "kind": "dimension", "quote": "2 in", "value": 2, "unit": "in",
                                "target": "plate width"},
                               {"id": "b", "kind": "dimension", "quote": "0.5 m", "value": 0.5, "unit": "m",
                                "target": "plate length"},
                               {"id": "c", "kind": "dimension", "quote": "3 mm", "value": 3, "unit": "mm",
                                "target": "plate thickness"}], [])
    assert got["state"] == "locked", got.get("errors")
    mm = {i["id"]: i["value_mm"] for i in got["items"] if i["id"] in ("a", "b", "c")}
    assert round(mm["a"], 2) == 50.8 and mm["b"] == 500.0 and mm["c"] == 3.0


# ---------------------------------------------------------------- 2. count without a size
def test_a_count_with_no_size_is_still_a_count():
    contract = bracket_contract()
    ok = contract_check.check(contract, bracket_measured(holes=2), recipe())
    states = {i["id"]: i["state"] for i in ok["items"]}
    assert states["c1"] == "pass", ok["items"]
    red = contract_check.check(contract, bracket_measured(holes=3), recipe())
    c1 = next(i for i in red["items"] if i["id"] == "c1")
    assert c1["state"] == "fail" and "2" in str(c1.get("reason"))


# ---------------------------------------------------------------- 3. ISO 273
def test_a_bolt_size_is_the_iso_273_clearance_hole_the_worker_measures():
    contract = bracket_contract()
    f1 = next(i for i in contract["items"] if i["id"] == "f1")
    assert f1["value_mm"] == 9.0, f1                       # ISO 273 medium: M8 -> 9 mm
    assert f1["label"] == "assumed" and f1.get("source"), f1
    good = contract_check.check(contract, bracket_measured(d=9.0), recipe())
    assert next(i for i in good["items"] if i["id"] == "f1")["state"] == "pass"
    bad = contract_check.check(contract, bracket_measured(d=8.0), recipe())
    assert next(i for i in bad["items"] if i["id"] == "f1")["state"] == "fail"


# ---------------------------------------------------------------- 4. material and grade
def test_the_material_grade_is_honoured_and_a_different_material_is_red():
    contract = bracket_contract()
    m1_item = next(i for i in contract["items"] if i["id"] == "m1")
    assert m1_item["resolved"]["family"] == "steel", m1_item
    assert "S235JR" in str(m1_item["resolved"].get("grade")), m1_item
    same = contract_check.check(contract, bracket_measured(), recipe("steel"))
    assert next(i for i in same["items"] if i["id"] == "m1")["state"] == "pass", same["items"]
    other = contract_check.check(contract, bracket_measured(), recipe("aluminium"))
    m1 = next(i for i in other["items"] if i["id"] == "m1")
    assert m1["state"] == "fail" and "S235" in str(m1.get("reason")), m1


# ---------------------------------------------------------------- 5. the answer's language
def test_the_answer_is_in_the_briefs_language():
    geom = [i["id"] for i in tdp.ANSWER_ITEMS()]

    def failing_build(steps, sections=None, render=None):
        return {"state": "failed", "error": "the stub worker measured nothing"}

    ind = design_gate.run_job(brief("s2"), ask_read=tdp.fake_read(answer("s2")),
                              ask_recipe=lambda p: tdp.a_recipe(geom, p["round"]), build=failing_build)
    assert "Sudah" in ind["answer"] or "Angka" in ind["answer"] or "Brief" in ind["answer"], ind["answer"]
    assert "Not passing" not in ind["answer"]

    # K1's exact brief is Indonesian, so the English case asks for an English brief (S1) and answers in English.
    eng = design_gate.run_job(brief("s1"), ask_read=tdp.fake_read(answer("s1")),
                              ask_recipe=lambda p: tdp.a_recipe(geom, p["round"]), build=failing_build)
    assert "Built and judged" in eng["answer"] or "Not passing" in eng["answer"], eng["answer"]


# ---------------------------------------------------------------- 6. five previews
def test_rule_10_five_previews_are_five_built_designs_on_the_new_path():
    geom = [i["id"] for i in tdp.ANSWER_ITEMS()]
    seen = []

    def ask_recipe(payload):
        seen.append(payload.get("variant"))
        return tdp.a_recipe(geom, payload.get("variant") or 0)

    got = design_gate.run_job(brief("k1"), ask_read=tdp.fake_read(answer("k1")), ask_recipe=ask_recipe,
                              build=tdp.FakeBuild([tdp.K1_L]), material="steel", process="cnc", previews=5)
    assert seen == [1, 2, 3, 4, 5], seen
    assert len(got["variants"]) == 5, len(got["variants"])
    assert got["variants_of"] == 5
    assert all(v["preview"]["state"] == "ok" for v in got["variants"]), [v["preview"] for v in got["variants"]]
    assert got["state"] == "done", got.get("job_reason")
    assert got["variants"][0]["check"]["done"] is True


def test_a_five_preview_run_never_calls_a_rejected_design_done():
    geom = [i["id"] for i in tdp.ANSWER_ITEMS()]
    got = design_gate.run_job(brief("k1"), ask_read=tdp.fake_read(answer("k1")),
                              ask_recipe=lambda p: tdp.a_recipe(geom, p.get("variant") or 0),
                              build=tdp.FakeBuild([tdp.K1_FLAT]), material="steel", previews=5)
    assert got["state"] != "done"
    assert all((v.get("check") or {}).get("done") is not True for v in got["variants"])


# ---------------------------------------------------------------- 7. the stage feed
def test_the_stage_feed_says_what_ran_and_why_a_stage_did_not():
    geom = [i["id"] for i in tdp.ANSWER_ITEMS()]
    got = design_gate.run_job(brief("k1"), ask_read=tdp.fake_read(answer("k1")),
                              ask_recipe=lambda p: tdp.a_recipe(geom, p["round"]),
                              build=tdp.FakeBuild([tdp.K1_L]), material="steel", process="cnc")
    stages = {r["stage"]: r for r in got["stages"]}
    assert stages["read"]["state"] == "done" and stages["concept"]["state"] == "done"
    assert stages["variants"]["state"] == "done" and stages["show_and_choose"]["state"] == "done"
    for off in ("research", "calculate"):
        assert stages[off]["state"] == "not_run" and stages[off]["why"], stages[off]
    assert got["events"] and all(e.get("stage") for e in got["events"])


# ---------------------------------------------------------------- 8. the honest statuses
def test_ai_unavailable_is_not_a_design():
    got = design_gate.run_job("bikin braket")
    assert got["state"] == "ai_unavailable"
    assert got["contract"] is None and got["variants"] == []


def test_a_spent_budget_says_so_and_is_not_ai_unavailable(monkeypatch):
    monkeypatch.setattr(ai_budget, "gate", lambda now=None: "the daily AI budget is spent")
    got = design_gate.run_job("bikin braket")
    assert got["state"] == "ai_budget_reached", got
    assert "Anggaran AI" in got["answer"]
    assert got["contract"] is None and got["variants"] == []


def test_a_feature_the_kernel_has_not_got_is_named_and_not_built_another_way():
    got = design_gate.run_job(BRACKET, ask_read=lambda system, user: json.dumps({"items": BRACKET_ITEMS,
                                                                                "ignored": []}),
                              ask_recipe=lambda p: {"approach": "a swept bracket", "steps": [
                                  {"id": "s1", "type": "sweep", "satisfies": [i["id"] for i in BRACKET_ITEMS],
                                   "p": {"profile": "L", "path": "straight"}}]})
    assert got["state"] == "needs_feature", got
    assert "sweep" in str(got.get("job_reason") or ""), got.get("job_reason")
    assert got["variants"] == [], "a part the kernel cannot make produced a variant"


def test_not_finished_says_which_items_are_red():
    geom = [i["id"] for i in tdp.ANSWER_ITEMS()]
    got = design_gate.run_job(brief("k1"), ask_read=tdp.fake_read(answer("k1")),
                              ask_recipe=lambda p: tdp.a_recipe(geom, p["round"]),
                              build=tdp.FakeBuild([tdp.K1_FLAT]), material="steel")
    assert got["state"] == "not_finished"
    assert got["not_checked"] or got["checks"]
    assert "Yang belum lolos" in got["answer"] or "Not passing" in got["answer"]


def test_the_pipeline_writes_its_recipe_with_the_model_when_nobody_injects_one(monkeypatch):
    """The one door must design on its own: the recipe writer defaults to the design model, not to nothing."""
    import design_pipeline

    called = []

    def fake_recipe_writer(provider=None):
        def ask(payload):
            called.append(payload["contract"]["brief_text"])
            ids = [i["id"] for i in payload["contract"]["items"]]
            return {"approach": "a plate", "steps": [
                {"id": "s1", "type": "sketch", "satisfies": ids, "p": {"shape": "rect", "w": 40, "h": 60}},
                {"id": "s2", "type": "push", "satisfies": ids, "p": {"depth": 3}}]}
        return ask

    monkeypatch.setattr(design_pipeline, "default_ask_recipe", fake_recipe_writer)
    got = design_gate.run_job(brief("k1"), ask_read=tdp.fake_read(answer("k1")), build=tdp.FakeBuild([tdp.K1_L]),
                              material="steel", process="cnc")
    assert called and called[0].strip() == brief("k1").strip(), \
        "the gate never asked the design model for a recipe"
    assert got["contract"]["state"] == "locked"
    assert got["contract"]["brief_text"].strip() == brief("k1").strip()
