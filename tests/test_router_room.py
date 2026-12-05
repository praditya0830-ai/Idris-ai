"""Bagian 0 (4 Dec 2026): the reader gets the room its answer needs, and a failure is never silent.

The Manus test of 4 Dec 2026 (`a25331db961f`) finished a job in 10 s with 0 previews: `concepts_for` borrowed the
routing call - 450 tokens, the 12 s router timeout, `except Exception: return None`. The five concepts and the
design basis did not fit, `extract_json` failed, and nobody was told. These tests pin the split (one question per
call), the budget each call gets, and the clear error a cut-off answer now raises.
"""
import json

import cad_router as rt
import llm


def _fake(monkeypatch, answer, stop_reason=None):
    seen = {}

    def call(prov, system, user, max_tokens=500, timeout=None, thinking=None):
        seen.update(prov=prov, system=system, user=user, max_tokens=max_tokens, timeout=timeout,
                    thinking=thinking)
        llm._note(prov, "claude-sonnet-5-5", stop_reason)
        if isinstance(answer, BaseException):
            raise answer
        return (answer if isinstance(answer, str) else json.dumps(answer)), "claude-sonnet-5-5"

    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("IDRIS_LLM_ORDER", "claude")
    monkeypatch.setattr(llm, "call_provider", call)
    rt.clear_last_error()
    return seen


NAMES = ("Bell nozzle", "Aerospike", "Conical nozzle", "Venturi throat", "Plug nozzle")


def _five_concepts():
    return {"concepts": [{"name": n, "idea": "a construction of its own"} for n in NAMES]}


def test_a_long_concept_answer_is_read_in_full_and_gives_five(monkeypatch):
    """A real answer is ~3000 tokens with the thinking; the old 450 cut it at the first concept."""
    answer = json.dumps({**_five_concepts(), "note": "reasoning " * 1200})      # ~3000 tokens of text
    seen = _fake(monkeypatch, answer)
    got = rt.concepts_for("Design a rocket nozzle for a 50 N thruster, metal LPBF", 5)
    assert [c["name"] for c in got] == list(NAMES), "all five were read, none was lost to a cut-off"
    assert seen["max_tokens"] >= 16000 and seen["thinking"] == "high" and seen["timeout"] == 0


def test_a_cut_off_answer_says_it_was_cut_off_and_names_the_limit(monkeypatch):
    _fake(monkeypatch, '{"concepts": [{"name": "Bell nozzle", "idea": "smooth bell', stop_reason="max_tokens")
    try:
        rt.concepts_for("Design a rocket nozzle, metal LPBF", 5)
    except rt.ConceptError as e:
        assert "cut off at 16000 tokens" in str(e) and "max_tokens" in str(e)
    else:
        raise AssertionError("a cut-off answer must raise, not return []")
    err = rt.last_error()
    assert err and "cut off" in err["error"] and err["provider"] == "claude"


def test_an_unreadable_answer_is_reported_with_the_provider_and_the_reason(monkeypatch):
    _fake(monkeypatch, "Sure! Here are five ideas: ...")
    try:
        rt.concepts_for("Design a bracket 120 x 80 x 6 mm", 5)
    except rt.ConceptError as e:
        assert "could not be read as JSON" in str(e) and "claude" in str(e)
    else:
        raise AssertionError("an unreadable answer must raise")
    assert "could not be read" in rt.last_error()["error"]


def test_a_retry_may_ask_for_more_room_and_never_for_less(monkeypatch):
    seen = _fake(monkeypatch, json.dumps(_five_concepts()))
    rt.concepts_for("Design a bracket", 5, min_tokens=40000)
    assert seen["max_tokens"] == 40000
    rt.concepts_for("Design a bracket", 5, min_tokens=100)
    assert seen["max_tokens"] == rt.CONCEPTS_MIN_TOKENS, "16000 is the floor, never a smaller number"


def test_the_routing_call_keeps_its_timeout_but_has_room_for_its_json(monkeypatch):
    seen = _fake(monkeypatch, {"route": "free_design", "reason": "custom part"})
    r = rt.route("Design a bracket 120 x 80 x 6 mm")
    assert r["route"] == "free_design"
    assert seen["max_tokens"] == rt.ROUTER_MIN_TOKENS >= 2000
    assert seen["timeout"] == 12.0, "the router's own timeout stays: a chat sentence must not wait forever"
    assert seen["thinking"] is None


def test_a_failed_route_keeps_the_reason_instead_of_only_returning_none(monkeypatch):
    _fake(monkeypatch, llm.LLMError("provider returned HTTP 400: output_config is not permitted", http=400))
    assert rt.route("Design a bracket 120 x 80 x 6 mm") is None
    err = rt.last_error()
    assert err["status"] == 400 and "HTTP 400" in err["error"] and err["at"]
    assert rt.providers_for("claude") == ["claude"]


def test_both_reader_calls_go_through_the_one_json_door():
    """Neither call bypasses `_json_call`, so neither can swallow an error again; the floors are the constants."""
    import os
    src = open(os.path.join(os.path.dirname(__file__), "..", "cad_router.py"), encoding="utf-8").read()
    assert "ROUTER_MIN_TOKENS = 2000" in src and "CONCEPTS_MIN_TOKENS = 16000" in src
    assert "_json_call(\"route\"" in src and "_json_call(\"concepts\"" in src
    assert "call_provider(order[0], _system" not in src, "the router no longer calls the provider by hand"
