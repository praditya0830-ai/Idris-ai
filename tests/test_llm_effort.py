"""Bagian 1: effort is `output_config.effort`, thinking never carries it, no sampling, and a 400 is final.

Source of the shape: platform.claude.com/docs/en/build-with-claude/effort and /thinking. `thinking.adaptive.effort`
is rejected with HTTP 400 ("Extra inputs are not permitted"), and a non-default temperature is rejected on Claude 5
and later — so IDRIS sends neither.
"""
import io
import json
import urllib.error

import pytest

import ai_budget
import llm


def _allow(monkeypatch):
    monkeypatch.delenv(ai_budget.CALL_CAP_ENV, raising=False)
    monkeypatch.delenv(ai_budget.BUDGET_ENV, raising=False)
    ai_budget.reset()


def test_the_body_carries_effort_at_the_top_level_and_no_temperature(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    seen = {}

    def fake_stream(url, headers, body, stall, provider, model):
        seen.update(body)
        return "ok"

    monkeypatch.setattr(llm, "_claude_stream", fake_stream)
    llm._call_one("claude", "claude-haiku-5-5", "s", "u", 4096, 0, "high")
    assert seen["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert seen["output_config"] == {"effort": "high"}
    assert "effort" not in seen["thinking"]
    assert "temperature" not in seen
    assert "temperature" not in json.dumps(seen)


def test_a_short_interpretation_call_has_no_sampling_and_no_output_config(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    seen = {}

    def fake_post(url, headers, body, timeout=25.0):
        seen.update(body)
        return {"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn"}

    monkeypatch.setattr(llm, "_post_t", fake_post)
    assert llm._call_one("claude", "claude-haiku-5-5", "s", "u", 200) == "{}"
    assert "temperature" not in seen and "output_config" not in seen and "thinking" not in seen


def test_a_400_is_reported_at_once_and_never_retried_as_a_stall(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    calls = []

    def boom(req, timeout):
        calls.append(timeout)
        raise urllib.error.HTTPError(
            req.full_url, 400, "Bad Request", {},
            io.BytesIO(b'{"error":{"type":"invalid_request_error",'
                       b'"message":"thinking.adaptive.effort: Extra inputs are not permitted"}}'))

    monkeypatch.setattr(llm.urllib.request, "urlopen", boom)
    with pytest.raises(llm.LLMError) as e:
        llm._ask("claude", "claude-haiku-5-5", "s", "u", 4096, 0, "high")
    assert len(calls) == 1                       # no second attempt
    assert e.value.stalled is False and e.value.http == 400
    assert "HTTP 400" in str(e.value) and "Extra inputs are not permitted" in str(e.value)


def test_a_vision_call_can_ask_for_effort_too(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    seen = {}

    def fake_post(url, headers, body, timeout=25.0):
        seen.update(body)
        return {"content": [{"type": "text", "text": "{}"}]}

    monkeypatch.setattr(llm, "_post_t", fake_post)
    text, model = llm.call_vision("claude", "s", "u", [{"mime": "image/png", "data": "ZmFrZQ=="}],
                                  thinking="medium")
    assert text == "{}"
    assert seen["output_config"] == {"effort": "medium"}
    assert seen["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert "temperature" not in seen
