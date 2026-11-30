"""Bagian 2: every custom part of an assembly runs rule A (30 Nov 2026).

Before this, `assembly_ext.design_parts` asked one AI design per part (cad_fallback -> cad_codegen): no research, no
labelled numbers, no variants, and a whole part written as code (which rule 5 forbids). Now:

  * the assembly's research runs once and is shared with every part (`assembly_research`);
  * the sizes the plan locked are read as `given` and every variant keeps them;
  * each part gets `rules.variants_for(rule)` variants (3 for rule B and rule C) through `design_ladder`;
  * rule B stops at `awaiting_part_choice`, the engineer chooses one per part (`POST /assembly/job/<id>/choose`),
    and the recommended ones can be taken in one call;
  * rule C pre-chooses the highest-scoring variant and keeps the other two as alternatives that can be swapped in at
    the review, without redesigning the part.

No provider and no kernel: `design_flow.run` is a test double that returns the three variants of a part, and
`cad_fallback.design` is made to fail if anything still reaches it.
"""
import json
import time
from pathlib import Path

import pytest

import assembly_ext as ax
import cad_fallback
import design_flow
import design_rules as R

FIXTURES = Path(__file__).parent / "fixtures" / "assembly"


def _plan(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    ax._JOBS.clear()
    ax._RUNNING["n"] = 0
    # the search is never reached in a test: the assembly's research is a fixed, empty result here
    monkeypatch.setattr(ax, "assembly_research",
                        lambda plan, searcher=None: {"state": R.UNAVAILABLE, "sources": [],
                                                     "error": "no search in this test"})
    yield
    ax._JOBS.clear()
    ax._RUNNING["n"] = 0


def _fake_run(prompt, context=None, provider=None, variant_count=None, shared_research=None, on_event=None, **kw):
    """Three real-shaped variants of one part: the given sizes are the part's own, rung 1 is `features`."""
    spec = (context or {}).get("part_spec") or {}
    numbers = [n for n in (spec.get("numbers") or []) if n.get("k") and n.get("value") is not None]
    rows = []
    for i in range(int(variant_count or 3)):
        rung = "features" if i == 0 else ("hybrid" if i == 1 else "code")
        rows.append({"variant": i + 1, "name": f"{spec.get('name') or 'part'} {i + 1}", "idea": "a shape",
                     "ok": True, "rung": rung,
                     "cad": {"title": spec.get("name"), "feature_tree": [{"type": "sketch"}] if rung == "features" else [],
                             "code": "" if rung == "features" else "return {};",
                             "numbers": numbers, "variant": i + 1},
                     "features": ["sketch", "extrude"], "error": None,
                     "dfm": {"state": "running", "failed": 0, "warned": 0},
                     "measure": {"state": "unavailable"}, "strength": {"state": "unavailable"}})
    return {"variants": rows, "rungs": {"features": 1, "hybrid": 1, "code": 1, "failed": 0},
            "basis": {"numbers": [{"k": n["k"], "value": n["value"], "label": R.GIVEN,
                                   "source": "the request"} for n in numbers]},
            "stages": [{"stage": s, "state": "done"} for s in R.PART_STAGES]}


def _job(plan: dict, review_gate: bool = True, paused: bool = False) -> dict:
    job = {"id": f"asm-{time.time_ns()}", "request": plan.get("request"), "plan": plan, "parts": [], "events": [],
           "status": "queued", "started": time.time(), "finished": None, "error": None, "assembly": None,
           "stopped": None, "provider": None, "designer": None, "review": None, "skipped": [], "redesigns": [],
           "review_gate": review_gate, "review_since": None, "paused": paused, "stored": 0}
    ax._JOBS[job["id"]] = job
    return job


def _custom(job):
    return [p for p in job["parts"] if p["status"] != "standard"]


# ------------------------------------------------------------------ rule A for a part
def test_a_part_of_an_assembly_is_built_by_rule_a_with_its_three_variants(monkeypatch):
    calls = []

    def run(prompt, context=None, provider=None, **kw):
        calls.append({"prompt": prompt, "context": context, "shared": kw.get("shared_research"),
                      "count": kw.get("variant_count")})
        return _fake_run(prompt, context, variant_count=kw.get("variant_count"))

    monkeypatch.setattr(design_flow, "run", run)
    monkeypatch.setattr(cad_fallback, "design", lambda *a, **k: (_ for _ in ()).throw(AssertionError("cad_fallback")))
    job = _job(_plan("mini-enclosure.json"))
    ax.run_job(job)

    assert len(calls) == 2, "one rule A run per custom part, none for the bought bolts"
    for c in calls:
        assert c["count"] == 3 and c["shared"], "rule B gives 3 variants and the assembly's shared research"
    assert calls[0]["shared"] is calls[1]["shared"], "research is run once for the assembly and shared"
    assert all("Shared interface sizes fixed by the assembly plan" in c["prompt"] for c in calls)


def test_every_variant_keeps_the_locked_interface_sizes(monkeypatch):
    monkeypatch.setattr(design_flow, "run", _fake_run)
    job = _job(_plan("mini-enclosure.json"))
    ax.run_job(job)
    for part in _custom(job):
        sizes = [[n for n in (v["cad"] or {}).get("numbers", [])] for v in part["variants"]]
        assert sizes[0] and all(s == sizes[0] for s in sizes), f"{part['id']}: variants changed a given size"
        given = {n["k"] for n in sizes[0]}
        assert {"length_mm", "width_mm"} <= given or "dims" in part


# ------------------------------------------------------------------ rule B: choose per part
def test_rule_b_stops_at_part_design_waiting_for_one_choice_per_part(monkeypatch):
    monkeypatch.setattr(design_flow, "run", _fake_run)
    job = _job(_plan("mini-enclosure.json"))
    ax.run_job(job)

    assert ax._rule_of(job["plan"]) == R.RULE_MINI                              # enclosure + lid + 4 M5 = 3 parts
    assert job["status"] == ax.AWAIT_PART_CHOICE
    assert sorted(job["choice_needed"]) == ["enclosure", "lid"]
    assert [p for p in job["parts"] if p["id"] == "bolt_m5"][0]["status"] == "standard"
    for part in _custom(job):
        assert len(part["variants"]) == 3 and part["chosen"] is None
        assert {v["rung"] for v in part["variants"]} == {"features", "hybrid", "code"}
    stages = {r["stage"]: r["state"] for r in ax.stage_table(job)}
    assert stages["part_design"] == "waiting" and stages["references"] == "done"
    assert stages["assembly_review"] == "not_run"


def test_the_engineers_choice_is_taken_per_part_and_then_the_gate_opens(monkeypatch):
    monkeypatch.setattr(design_flow, "run", _fake_run)
    job = _job(_plan("mini-enclosure.json"))
    ax.run_job(job)

    code, body = ax.choose_variants(job["id"], {"part_id": "enclosure", "variant": 2})
    assert code == 200 and body["chosen"] == [{"part_id": "enclosure", "variant": 2}]
    assert job["status"] == ax.AWAIT_PART_CHOICE and job["choice_needed"] == ["lid"]
    assert next(p for p in job["parts"] if p["id"] == "enclosure")["chosen"] == 1

    code, body = ax.choose_variants(job["id"], {"part_id": "lid", "variant": 1})
    assert code == 200 and job["status"] == ax.REVIEW_STATUS
    assert body["choice_needed"] == []
    review = job["review"]
    row = next(r for r in review["parts"] if r["id"] == "enclosure")
    assert row["chosen"] == 1 and [v["chosen"] for v in row["variants"]] == [False, True, False]

    code, body = ax.review_job(job["id"], {"action": "approve"})
    assert code == 200 and job["status"] == "done" and job["assembly"]


def test_the_recommended_ones_are_the_best_scoring_variant_of_each_part(monkeypatch):
    monkeypatch.setattr(design_flow, "run", _fake_run)
    job = _job(_plan("mini-enclosure.json"))
    ax.run_job(job)

    code, body = ax.choose_variants(job["id"], {"action": "recommended"})
    assert code == 200 and job["status"] == ax.REVIEW_STATUS
    for part in _custom(job):
        assert part["chosen"] == 0                       # variant 1 is the `features` rung: the highest score
        assert part["variants"][part["chosen"]]["rung"] == "features"
    assert len(body["chosen"]) == 2


def test_a_variant_that_did_not_build_cannot_be_chosen(monkeypatch):
    def run(prompt, context=None, provider=None, **kw):
        out = _fake_run(prompt, context, variant_count=kw.get("variant_count"))
        out["variants"][2].update(ok=False, rung="failed", cad=None, error="no feature fits and the code did not build")
        return out

    monkeypatch.setattr(design_flow, "run", run)
    job = _job(_plan("mini-enclosure.json"))
    ax.run_job(job)
    code, body = ax.choose_variants(job["id"], {"part_id": "enclosure", "variant": 3})
    assert code == 400 and "did not build" in body["error"]
    assert next(p for p in job["parts"] if p["id"] == "enclosure")["chosen"] is None


# ------------------------------------------------------------------ rule C: recommendation + alternatives
def test_rule_c_takes_the_recommendation_and_keeps_two_alternatives(monkeypatch):
    monkeypatch.setattr(design_flow, "run", _fake_run)
    job = _job(_plan("big-workbench.json"))
    ax.run_job(job)

    assert ax._rule_of(job["plan"]) == R.RULE_BIG                       # seven parts
    assert job["status"] == ax.REVIEW_STATUS
    custom = _custom(job)
    assert len(custom) == 6 and all(len(p["variants"]) == 3 for p in custom)
    for part in custom:
        assert part["chosen"] == 0 and part["cad"] and part["status"] == "done"
        assert [v["chosen"] for v in part["variants"]] == [True, False, False]
    assert job["subassemblies"], "rule C checks each sub-assembly as its parts finish"
    assert any(r["stage"] == "subassembly_review" for r in ax.stage_table(job))


def test_a_part_can_be_swapped_for_an_alternative_without_redesigning_it(monkeypatch):
    calls = []
    monkeypatch.setattr(design_flow, "run", lambda *a, **k: (calls.append(1), _fake_run(*a, **k))[1])
    job = _job(_plan("big-workbench.json"))
    ax.run_job(job)
    before = len(calls)

    code, body = ax.choose_variants(job["id"], {"part_id": "gusset", "variant": 3})
    part = next(p for p in job["parts"] if p["id"] == "gusset")
    assert code == 200 and part["chosen"] == 2
    assert part["variants"][2]["chosen"] and not part["variants"][0]["chosen"]
    assert (part["cad"] or {}).get("variant") == 3
    assert job["status"] == ax.REVIEW_STATUS and len(calls) == before, "a swap does not redesign the part"


def test_a_paused_job_stops_between_parts(monkeypatch):
    """Rule C's pause is a boundary between parts: nothing is designed until it is resumed."""
    import threading
    monkeypatch.setattr(design_flow, "run", _fake_run)
    job = _job(_plan("big-workbench.json"), paused=True)
    worker = threading.Thread(target=ax.run_job, args=(job,), daemon=True)
    worker.start()
    time.sleep(0.3)
    assert job["status"] == "paused" and not job["parts"]
    job["paused"] = False
    worker.join(20)
    assert job["parts"] and job["status"] != "paused"
