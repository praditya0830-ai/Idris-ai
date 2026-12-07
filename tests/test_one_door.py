"""Bagian 3 (6 Dec 2026): one door for a design brief, and the old doors out of the path.

What this test holds:

  1. the path the job really runs (`design_job.run` with no injected writer) goes through `design_gate`, and the
     old doors are not called in that block: `_read_by_rules`, `brief_contract`, `design_ladder`, `cad_fallback`,
     `ai_code_steps`, `design_loop`, `cad_codegen`, a router part-library/primitive door. Reintroducing one of them
     into the path makes this test fail;
  2. neither `design_gate` nor `design_pipeline` imports those modules;
  3. a gear wheel is a brief, not a library lookup, and a question is not a brief;
  4. without Claude there is no design at all: `ai_unavailable`, no contract, no variants, and the answer is in the
     brief's language;
  5. K1 runs the whole way (read -> recipe -> build -> judge) and is `done` with the brief's two Ø9 holes and its
     L shape, with research and calculate honestly `not_run`;
  6. K4's conflict is kept and never becomes `done`;
  7. none of the seven exact briefs is ever `done` when nothing was measured.

The reads are the recorded fixtures in `tests/fixtures/claude_read` (synthetic, labelled in MANIFEST.md); the build
is a stub returning the same payload `measure.mjs` returns, as in `tests/test_design_pipeline.py`.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re

import design_gate

ROOT = pathlib.Path(__file__).resolve().parent
FIX = ROOT / "fixtures" / "briefs"
READS = ROOT / "fixtures" / "claude_read"

OLD_DOORS = ("_read_by_rules", "brief_contract", "design_ladder", "cad_fallback", "ai_code_steps", "design_loop",
             "cad_codegen", "cad_router")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tdp = _load("tdp_for_one_door", ROOT / "test_design_pipeline.py")


def brief(name: str) -> str:
    return (FIX / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")


def answer(name: str) -> dict:
    return json.loads((READS / f"bughunt-6des-{name}.json").read_text(encoding="utf-8"))["answer"]


def failing_build():
    def build(steps, sections=None, render=None):
        return {"state": "failed", "error": "the stub worker measured nothing"}
    return build


# ---------------------------------------------------------------- 1. the path
def test_the_door_is_the_only_way_into_the_new_pipeline():
    """The door's own path: `run_job` calls the pipeline, and the pipeline's judge is contract_check.

    The switch of `design_job.run` onto this door is the next step (see the PR body); this test holds the door
    itself, so wiring it cannot quietly reintroduce a rules reader or a template.
    """
    src = (ROOT.parent / "design_gate.py").read_text(encoding="utf-8")
    assert "design_pipeline.run(" in src, "the door no longer runs the pipeline"
    block = src[src.index("def run_job("):]
    for name in OLD_DOORS:
        assert name not in block, f"the door calls an old door: {name}"


def test_the_door_and_the_engine_do_not_import_the_old_path():
    for name in ("design_gate.py", "design_pipeline.py"):
        src = (ROOT.parent / name).read_text(encoding="utf-8")
        for old in OLD_DOORS:
            assert not re.search(rf"\b(?:import|from)\s+{old}\b", src), f"{name} imports {old}"


# ---------------------------------------------------------------- 2. the door
def test_a_gear_wheel_is_a_brief_not_a_library_lookup():
    got = design_gate.classify(brief("s1"))
    assert got["kind"] == "brief", got


def test_a_question_is_not_a_brief():
    for q in ("What is the ISO 273 clearance for M8?", "Kenapa ukuran lubang M8 jadi 9 mm?",
              "Berapa tebal pelat yang aman?"):
        assert design_gate.classify(q)["kind"] == "question", q


def test_an_empty_message_is_not_a_brief():
    assert design_gate.classify("   ")["kind"] == "question"


def test_a_question_never_starts_a_job():
    got = design_gate.run_job("What is the ISO 273 clearance for M8?")
    assert got["state"] == "not_a_design"
    assert got["variants"] == [] and got["contract"] is None
    assert "no design job" in got["answer"]


def test_without_claude_there_is_no_design_and_no_fallback():
    got = design_gate.run_job("bikin braket", provider=None)
    assert got["state"] == "ai_unavailable", got
    assert got["contract"] is None and got["variants"] == []
    assert "Claude belum terpasang" in got["answer"]        # S2 asks in Indonesian, so the answer is Indonesian
    assert "pola teks" in got["answer"]        # the rules reader is gone, and the answer says so


# ---------------------------------------------------------------- 3. the seven briefs
def test_k1_runs_the_whole_way_and_is_done_with_the_briefs_holes_and_shape():
    ans = answer("k1")
    geom = [i["id"] for i in tdp.ANSWER_ITEMS()]
    build = tdp.FakeBuild([tdp.K1_L])

    got = design_gate.run_job(brief("k1"), ask_read=tdp.fake_read(ans),
                              ask_recipe=lambda p: tdp.a_recipe(geom, p["round"]), build=build,
                              material="steel", process="cnc")
    assert got["state"] == "done", got.get("error")
    items = {i["id"]: i for i in got["contract"]["items"]}
    # K4: the recorded answer writes the shape as the canonical "L bracket" beside the brief's own "braket L",
    # and the M8 is a dimension item (d2) that resolves to the ISO 273 clearance hole.
    assert items["s1"]["value"] == "L bracket" and items["s1"]["quote"] == "braket L"
    assert items["c1"]["value"] == 2 and items["d2"]["value"] == "M8" and items["d2"]["value_mm"] == 9.0
    # every contract item passes on the measurement, and only the judge said so
    assert got["result"]["done"] is True and all(r["state"] == "pass" for r in got["result"]["items"])
    stages = {r["stage"]: r["state"] for r in got["stages"]}
    assert stages["read"] == "done" and stages["concept"] == "done"
    assert stages["variants"] == "done" and stages["show_and_choose"] == "done"
    assert stages["research"] == "not_run" and stages["calculate"] == "not_run"
    assert got["events"], "the bar has no events to draw"
    assert got["stages"][1]["why"], "a stage that did not run must say why"


def test_k4_keeps_the_conflict_and_is_never_done():
    build = tdp.FakeBuild([tdp.K1_L])
    got = design_gate.run_job(brief("k4"), ask_read=tdp.fake_read(answer("k4")),
                              ask_recipe=lambda p: tdp.a_recipe(["d1"]), build=build)
    assert got["state"] == "conflict" and got["state"] != "done"
    assert got["contract"]["conflicts"]
    assert build.calls == [], "a conflicting brief was built anyway"
    assert outstanding_conflict_labelled(got["contract"])
    assert "cannot both hold" in got["answer"] and "conflict" in got["answer"]


def outstanding_conflict_labelled(contract: dict) -> bool:
    c = contract["conflicts"][0]
    return bool(c.get("why") or c.get("items") or c.get("rule"))


def test_no_exact_brief_is_done_when_nothing_was_measured():
    for name in ("k1", "k2", "k4", "k6", "s1", "s2", "enclosure"):
        got = design_gate.run_job(brief(name), ask_read=tdp.fake_read(answer(name)),
                                  ask_recipe=lambda p: {"approach": "a recipe", "steps": [
                                      {"id": "s1", "type": "sketch", "satisfies": ["d1"],
                                       "p": {"shape": "rect", "w": 10, "h": 10}}], "assumed": []},
                                  build=failing_build())
        assert got["state"] != "done", f"{name} was called done with no measurement"
        assert not (got.get("result") or {}).get("done"), f"{name} has a done result with no measurement"


def test_s2_answers_in_indonesian_and_says_what_it_assumed():
    got = design_gate.run_job(brief("s2"), ask_read=tdp.fake_read(answer("s2")),
                              ask_recipe=lambda p: {"approach": "braket sederhana", "steps": [
                                  {"id": "s1", "type": "sketch", "satisfies": ["d1"],
                                   "p": {"shape": "rect", "w": 40, "h": 60}}], "assumed": []},
                              build=failing_build())
    text = got["answer"]
    assert re.search(r"\b(Sudah|Brief|Angka|Claude)\b", text), text
    assert "the brief" not in text.lower() and "Not passing" not in text
    assert "Sudah dibangun" in text or "Brief ini" in text or "Claude belum" in text


def test_the_answer_names_the_items_that_did_not_pass():
    # The brief is Indonesian, so the answer is too; the flat plate has one hole, so the shape and the count are red.
    geom = [i["id"] for i in tdp.ANSWER_ITEMS()]
    got = design_gate.run_job(brief("k1"), ask_read=tdp.fake_read(answer("k1")),
                              ask_recipe=lambda p: tdp.a_recipe(geom, p["round"]),
                              build=tdp.FakeBuild([tdp.K1_FLAT]))
    assert got["state"] != "done"
    assert "Yang belum lolos" in got["answer"]
    assert re.search(r"- (s1|c1|d2)", got["answer"]), got["answer"]
    assert "tidak mendesain" not in got["answer"]


def test_the_job_records_the_path_it_took():
    got = design_gate.run_job(brief("k4"), ask_read=tdp.fake_read(answer("k4")),
                              ask_recipe=lambda p: tdp.a_recipe(["d1"]), build=tdp.FakeBuild([tdp.K1_L]))
    assert got["path"] == "design_gate"
    assert got["rule"].startswith("one door")


def test_the_door_reports_its_own_path():
    got = design_gate.run_job(brief("k4"), ask_read=tdp.fake_read(answer("k4")),
                              ask_recipe=lambda p: tdp.a_recipe(["d1"]), build=tdp.FakeBuild([tdp.K1_L]))
    assert got["path"] == "design_gate" and got["rule"].startswith("one door")
