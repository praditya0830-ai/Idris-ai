"""Rule 8 of Arya's 29 Nov 2026 rules: a design has no time limit, only a stalled connection is reported."""
import pytest

import cad_codegen
import design_job
import llm


# ---------------------------------------------------------------- the thinking request
def test_adaptive_thinking_with_effort_and_never_a_token_budget():
    th = llm._claude_thinking("high")
    assert th == {"type": "adaptive", "display": "summarized"}
    assert llm._claude_output_config("high") == {"effort": "high"}     # effort lives at the top level, not in thinking
    assert llm._claude_thinking(None) is None and llm._claude_output_config(None) is None
    assert "budget_tokens" not in th and "effort" not in th


def test_a_design_call_streams_with_thinking_and_the_model_maximum(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    seen = {}

    def fake_stream(url, headers, body, stall, provider, model):
        seen.update(body)
        seen["stall"] = stall
        return "the code"

    monkeypatch.setattr(llm, "_claude_stream", fake_stream)
    out = llm._call_one("claude", "claude-sonnet-5-5", "system", "user", 200000, 0, "high")
    assert out == "the code"
    assert seen["stream"] is True
    assert seen["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert seen["output_config"] == {"effort": "high"}
    assert "effort" not in seen["thinking"]
    assert "temperature" not in seen                     # any temperature next to thinking is a 400
    assert seen["max_tokens"] == llm.CLAUDE_MAX_TOKENS == 128000      # capped at the model's maximum
    assert seen["stall"] == llm.stall_s()                             # silence, not a total limit


def test_the_stall_watchdog_is_five_minutes_unless_set(monkeypatch):
    monkeypatch.delenv(llm.STALL_ENV, raising=False)
    assert llm.stall_s() == 300.0
    monkeypatch.setenv(llm.STALL_ENV, "42")
    assert llm.stall_s() == 42.0
    monkeypatch.setenv(llm.STALL_ENV, "not a number")
    assert llm.stall_s() == 300.0


def test_a_stalled_design_call_is_retried_once_and_then_reported(monkeypatch):
    calls = []

    def stalled_then_ok(provider, model, system, user, max_tokens, timeout=None, thinking=None):
        calls.append(timeout)
        if len(calls) == 1:
            raise llm.LLMError("no data for 300 s", stalled=True)
        return "answer"

    monkeypatch.setattr(llm, "_call_one", stalled_then_ok)
    assert llm._ask("claude", "m", "s", "u", 100, 0, "high") == "answer"
    assert calls == [0, 0]                       # one retry, and no total limit either time

    def always_stalled(provider, model, system, user, max_tokens, timeout=None, thinking=None):
        calls.append(timeout)
        raise llm.LLMError("no data for 300 s: the connection stalled", stalled=True)

    calls.clear()
    monkeypatch.setattr(llm, "_call_one", always_stalled)
    with pytest.raises(llm.LLMError) as e:
        llm._ask("claude", "m", "s", "u", 100, 0, "high")
    assert e.value.stalled is True and len(calls) == 2


def test_the_stream_parser_counts_text_and_stops_on_an_error_event():
    assert llm._sse_text({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "ab"}}) == ["ab"]
    assert llm._sse_text({"type": "message_start"}) == []
    assert llm._sse_text({"type": "ping"}) == []
    with pytest.raises(llm.LLMError):
        llm._sse_text({"type": "error", "error": {"message": "overloaded"}})


# ---------------------------------------------------------------- the design budget
def test_a_design_has_no_budget_unless_an_operator_sets_one(monkeypatch):
    monkeypatch.delenv("IDRIS_CAD_BUDGET_S", raising=False)
    monkeypatch.delenv("IDRIS_CAD_CALL_S", raising=False)
    assert cad_codegen.budget() == (None, None)
    assert cad_codegen._call_cap(None, None, True) is None       # no limit, even with models still waiting
    monkeypatch.setenv("IDRIS_CAD_BUDGET_S", "0")
    monkeypatch.setenv("IDRIS_CAD_CALL_S", "0")
    assert cad_codegen.budget() == (None, None)                  # 0 means "off", not "zero seconds"
    monkeypatch.setenv("IDRIS_CAD_BUDGET_S", "900")
    monkeypatch.setenv("IDRIS_CAD_CALL_S", "120")
    assert cad_codegen.budget() == (900.0, 120.0)
    assert cad_codegen._call_cap(500, 120, False) == 120.0       # the operator's ceiling is honoured


def test_the_job_defaults_keep_no_time_limit():
    assert design_job.DEFAULTS["IDRIS_PART_BUDGET_S"] == 0.0
    assert design_job.DEFAULTS["IDRIS_CAD_CALL_S"] == 0.0
    assert "_call_budget" not in open("design_job.py").read()


# ---------------------------------------------------------------- the estimate
def test_the_estimate_is_a_class_and_a_range_not_a_limit():
    design_job._DURATIONS.clear()                # other tests record designs; this one asks before any exist
    simple = design_job.estimate_s(1)
    assert simple["class"] == "simple" and (simple["minutes_low"], simple["minutes_high"]) == (1.0, 3.0)
    assert simple["limit"] is None
    assert "simple" in simple["message"] and "minutes" in simple["message"]

    mini = design_job.estimate_s(3)
    assert mini["class"] == "moderately complex" and (mini["minutes_low"], mini["minutes_high"]) == (5.0, 15.0)

    big = design_job.estimate_s(11)
    assert big["class"] == "very complex" and (big["minutes_low"], big["minutes_high"]) == (20.0, 60.0)
    assert big["basis"].startswith("initial range")


def test_a_measured_design_replaces_the_initial_range():
    design_job._DURATIONS.append(120.0)          # one finished design took two minutes
    try:
        est = design_job.estimate_s(1)
        assert est["basis"] == "measured designs"
        assert est["minutes_low"] == est["minutes_high"] == 2.0
        assert est["limit"] is None
    finally:
        design_job._DURATIONS.pop()
