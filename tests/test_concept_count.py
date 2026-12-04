"""Rule A is the chat's design door (task of 30 Nov 2026, Bagian 1).

Rules under test: a fresh part brief starts the design job at once - no concept question stands between the
engineer and the six stages - while a follow-up, a repair and a small change to the open part stay on the feature
path; other routes never start a job; IDRIS_CONCEPTS=0 keeps the old one-design path for an operator; the concept
count's default is rule A's five, with 3/5/7/10 still accepted; and a job really writes the variants it was asked
for. `cad_codegen.generate_concepts` is no longer a chat door, and its own behaviour is still covered here.
"""
import threading
import time

import ai_budget
import cad_codegen
import cad_router
import design_job
import design_job as dj
import main

FREE = {"route": "free_design", "library_id": None, "query": {}, "reason": "a bracket", "read_by": "fake",
        "concepts": [{"name": "L-bracket", "idea": "two legs"}, {"name": "U-channel", "idea": "channel"}]}


def _concept(name, ok=True, error=None):
    return {"name": name, "idea": "shape", "ok": ok, "cad": {"title": name, "code": "return { body };"} if ok else None,
            "answer": "ok" if ok else (error or "no"), "error": error, "attempts": []}


# ------------------------------------------------------------------ the decision
def test_a_fresh_free_design_starts_rule_a_at_once(monkeypatch):
    monkeypatch.setenv("IDRIS_CONCEPTS", "1")
    assert main._concept_decision(FREE, None, None) == "job"
    assert main._concept_decision(FREE, {}, None) == "job"


def test_the_concept_count_no_longer_decides_the_door():
    """Whether or not the engineer names a count, a fresh part design is a job (rule A's default is five)."""
    for count in (None, 1, 3, 4, 5, 7, 10):
        assert main._concept_decision(FREE, None, count) == "job", count
    assert main.CONCEPT_OPTIONS == (3, 5, 7, 10)
    assert design_job.plan(1)["variants_per_part"] == 5
    assert design_job.plan(1, 3)["variants_per_part"] == 3


def test_the_old_concept_door_is_gone():
    """`_chat_concepts` (generate_concepts inside the chat request) is not a path any more."""
    assert not hasattr(main.Handler, "_chat_concepts")
    assert not hasattr(main, "_ask_concept_count")


def test_a_follow_up_a_repair_and_an_open_part_are_never_asked():
    for key in ("pending_cad", "cad_error", "current_cad"):
        assert main._concept_decision(FREE, {key: {"x": 1}}, None) == "cad", key


def test_other_routes_are_never_asked():
    """Their own door answers these; a primitive is a part, so it is rule A's job (Bagian 2, 2 Dec 2026)."""
    for route in ("library", "gearbox", "assembly", "other", None):
        routed = None if route is None else {**FREE, "route": route}
        assert main._concept_decision(routed, None, None) == "cad", route
    assert main._concept_decision({**FREE, "route": "primitive"}, None, None) == "job"


def test_concepts_can_be_switched_off_for_everyone(monkeypatch):
    monkeypatch.setenv("IDRIS_CONCEPTS", "0")
    assert main._concept_decision(FREE, None, None) == "cad"
    monkeypatch.setenv("IDRIS_CONCEPTS", "off")
    assert main._concept_decision(FREE, None, None) == "cad"


def test_only_an_integer_from_one_to_ten_is_a_count():
    assert main._concept_count(None) == (None, None)
    assert main._concept_count("5") == (5, None)
    for bad in (0, 11, -3, "many", 3.5, True):
        count, err = main._concept_count(bad)
        assert count is None and "between 1 and 10" in err, bad


# ------------------------------------------------------------------ writing them
def test_at_most_four_concepts_are_written_at_the_same_time(monkeypatch):
    live, peak, lock = {"n": 0}, {"n": 0}, threading.Lock()

    def fake_generate(message, context=None, provider=None, reply_language=None):
        with lock:
            live["n"] += 1
            peak["n"] = max(peak["n"], live["n"])
        time.sleep(0.05)
        with lock:
            live["n"] -= 1
        return {"ok": True, "cad": {"title": "c"}, "answer": "", "attempts": []}

    monkeypatch.setattr(cad_codegen, "generate", fake_generate)
    concepts = [{"name": f"c{i}", "idea": ""} for i in range(10)]
    r = cad_codegen.generate_concepts("bracket", concepts)
    assert r["ok"] and r["written"] == 10 and peak["n"] <= 4


def test_a_concept_the_time_budget_cannot_reach_says_so(monkeypatch):
    calls = {"n": 0}
    monkeypatch.setattr(cad_codegen, "generate",
                        lambda *a, **k: calls.__setitem__("n", calls["n"] + 1) or
                        {"ok": True, "cad": {"title": "c"}, "answer": "", "attempts": []})
    r = cad_codegen.generate_concepts("bracket", [{"name": "a", "idea": ""}, {"name": "b", "idea": ""}],
                                      deadline=time.time() - 1)
    assert calls["n"] == 0
    assert [c["error"] for c in r["concepts"]] == ["time budget used up"] * 2
    assert not r["ok"] and "time budget used up" in r["concepts"][0]["answer"]


def test_a_concept_the_ai_budget_cannot_pay_for_is_reported_not_dropped(monkeypatch):
    monkeypatch.setattr(ai_budget, "gate", lambda *a, **k: "the daily AI budget is spent")
    r = cad_codegen.generate_concepts("bracket", [{"name": "a", "idea": ""}, {"name": "b", "idea": ""}])
    assert r["ok"] is False and len(r["concepts"]) == 2
    assert all(c["ok"] is False and "daily AI budget" in c["error"] for c in r["concepts"])


# ------------------------------------------------------------------ the background job
def test_a_concept_job_runs_rule_a_and_returns_every_concept(monkeypatch):
    monkeypatch.setattr(cad_router, "concepts_for",
                        lambda msg, count, provider=None: [{"name": f"Shape {i}", "idea": ""} for i in range(count)])
    monkeypatch.setattr(cad_codegen, "generate_concepts",
                        lambda message, concepts, provider=None, reply_language=None, deadline=None: {
                            "ok": True, "cad": {"title": "Shape 0"}, "read_by": "fake", "requested": len(concepts),
                            "written": len(concepts), "answer": "5 concepts",
                            "concepts": [_concept(c["name"]) for c in concepts]})
    dj._STORE.clear()
    res = dj.run("bracket L 40", concept_count=5, job_id="cj1")
    assert res["concept_count"] == 5 and len(res["concepts"]) == 5
    assert res["label"] == "Not validated"
    assert any("kernel" in n for n in res["not_checked"]), "no concept was measured here"
    # Review of #49: the old two-event log is now rule A's six stages, each with its own work.
    assert list(dict.fromkeys(e["stage"] for e in res["events"])) == ["read", "research", "calculate",
                                                                      "concept", "variants", "show_and_choose"]
    assert {e["step"] for e in res["events"] if e["stage"] == "variants"} == {"code"}
    dj._STORE.clear()
