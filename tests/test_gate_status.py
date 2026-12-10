"""Bagian 1 of 10 Dec 2026: `built` is not `done`, and one good variant makes the job done.

Evidence (audit X35): `design_gate._variant` wrote `"ok": built`, and the Studio turned `built` into `done`, so a
variant with four red contract items printed "All checks pass". Evidence (PR #124): the root needed EVERY variant to
be done, so a job with five designs was `not_finished` while one of them was a finished, measured, passing part.

What this test holds:

1. a variant is `ok` only when the contract result says `done`, whatever `built` says;
2. a variant carries its own `status` and `exportable`, and an unbuilt one is `build_failed`, not "done";
3. five variants, one passing: the job is `done` and the other four keep their own word;
4. five variants, none passing: the job is `not_finished` with the count in the reason.
"""
from __future__ import annotations

import json
import pathlib

import design_gate
import design_pipeline

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]
RECIPE = {"approach": "an L bracket", "steps": [
    {"id": "s1", "type": "sketch", "p": {"points": [[0, 0], [40, 0], [40, 3], [3, 3], [3, 60], [0, 60]]}},
    {"id": "s2", "type": "push", "p": {"depth": 40}},
], "material": "steel", "assumed": []}
MEASURED = {"state": "ok", "volume": 1234.5, "bounds": [[0, 0, 0], [40, 3, 60]], "png": {"iso": "x"}}


def _asks():
    return (lambda system, user: json.dumps(ANSWER), lambda payload: dict(RECIPE))


def _rows(good: int, bad: int) -> list[dict]:
    rows = []
    for i in range(1, good + 1):
        rows.append({"variant": i, "recipe": dict(RECIPE), "state": "done", "measured": dict(MEASURED),
                     "result": {"done": True, "items": [], "failed": [], "unchecked": [], "verdict": "pass"},
                     "preview": {"state": "ok"}})
    for i in range(good + 1, good + bad + 1):
        rows.append({"variant": i, "recipe": None, "state": "build_failed", "measured": None, "result": None,
                     "error": "the kernel refused the recipe: unknown step type 'fillet'",
                     "preview": {"state": "unavailable", "reason": "the kernel refused the recipe"}})
    return rows


def _fake_variants(good: int, bad: int):
    rows = _rows(good, bad)

    def run_variants(brief, **kw):
        return {"state": "done" if good else "not_finished", "contract": {"state": "locked", "items": []},
                "variants": rows, "selected": 1 if good else None, "count": len(rows), "feed": [],
                "error": None if good else "none of the designs passed every contract item"}
    return run_variants


def test_a_built_variant_whose_items_failed_is_not_ok():
    row = design_gate._variant({"contract": {"state": "locked", "items": []}, "recipe": RECIPE,
                                "measured": MEASURED,
                                "result": {"done": False, "items": [{"id": "d1", "state": "fail"}]}}, BRIEF)
    assert row["built"] is True, row
    assert row["ok"] is False, "a built variant with a red item is not ok (X35)"
    assert row["status"] == "not_finished" and row["exportable"] is False, row


def test_a_passing_variant_is_ok_and_exportable():
    row = design_gate._variant({"contract": {"state": "locked", "items": []}, "recipe": RECIPE,
                                "measured": MEASURED, "result": {"done": True, "items": []}}, BRIEF)
    assert row["ok"] is True and row["status"] == "done" and row["exportable"] is True, row


def test_five_variants_with_one_passing_make_the_job_done(monkeypatch):
    monkeypatch.setattr(design_pipeline, "run_variants", _fake_variants(1, 4))
    got = design_gate.run_job(BRIEF, ask_read=_asks()[0], ask_recipe=_asks()[1], previews=5)
    assert got["state"] == "done", got["state"]
    assert got["job_status"] == "done", got["job_status"]
    assert got["one_status"]["done_variants"] == 1, got["one_status"]
    assert got["one_status"]["built"] == 1
    bad = [v for v in got["variants"] if v.get("variant") != 1]
    assert len(bad) == 4 and all(v["status"] == "build_failed" for v in bad), [v["status"] for v in bad]
    assert all(v["exportable"] is False for v in bad), "a failed variant cannot be exported"
    assert all(v.get("status_reason") for v in bad), "a failed variant says why"
    assert got["variants"][0]["status"] == "done" and got["variants"][0]["exportable"] is True


def test_five_variants_with_none_passing_are_not_finished(monkeypatch):
    rows = _rows(0, 0)
    for i in range(1, 6):
        rows.append({"variant": i, "recipe": dict(RECIPE), "state": "not_finished", "measured": dict(MEASURED),
                     "result": {"done": False, "items": [{"id": "d1", "state": "fail"}]},
                     "preview": {"state": "ok"}})

    def run_variants(brief, **kw):
        return {"state": "not_finished", "contract": {"state": "locked", "items": []}, "variants": rows,
                "selected": None, "count": 5, "feed": [], "error": "none of the 5 designs passed"}
    monkeypatch.setattr(design_pipeline, "run_variants", run_variants)
    got = design_gate.run_job(BRIEF, ask_read=_asks()[0], ask_recipe=_asks()[1], previews=5)
    assert got["state"] == "not_finished" and got["job_status"] == "not_finished", got["state"]
    assert got["one_status"]["done_variants"] == 0
    assert "none" in str(got["one_status"]["reason"]), got["one_status"]["reason"]
