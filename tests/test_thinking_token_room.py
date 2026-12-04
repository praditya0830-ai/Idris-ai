"""Bagian 1 (2 Dec 2026): thinking is billed inside `max_tokens`, so a thinking call gets room for both.

The nozzle test of 2 Dec 2026 asked three calls for 900/900/800 tokens with thinking on. Adaptive thinking spends
those tokens on thinking blocks, the answer came back empty, and IDRIS reported "the model returned nothing" - as
if the shape had no answer. Two things are tested here:

  * the request body never sends less than IDRIS_THINKING_MIN_TOKENS (16000 by default) when thinking is on, and
    never more than the model's own maximum (128K, rule 8);
  * a response that carries thinking blocks but no text, or that stops on `max_tokens` with no text, is reported
    as "thinking used the whole token budget" - not as an empty answer, and not retried.
"""
import io
import json

import pytest

import ai_budget
import llm


def _allow(monkeypatch):
    monkeypatch.delenv(ai_budget.CALL_CAP_ENV, raising=False)
    monkeypatch.delenv(ai_budget.BUDGET_ENV, raising=False)
    ai_budget.reset()


def _sse(events):
    """A urlopen response that yields the given events as SSE lines."""
    lines = [("data: " + json.dumps(ev) + "\n").encode() for ev in events] + [b"data: [DONE]\n"]

    class Resp:
        def __enter__(self):
            return iter(lines)

        def __exit__(self, *a):
            return False

    return lambda req, timeout=None: Resp()


# ---------------------------------------------------------------- the room in the body
def test_a_thinking_call_gets_at_least_the_thinking_floor(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    seen = {}

    def fake_stream(url, headers, body, stall, provider, model):
        seen.update(body)
        return "ok"

    monkeypatch.setattr(llm, "_claude_stream", fake_stream)
    llm._call_one("claude", "claude-sonnet-5-5", "s", "u", 900, 0, "high")
    assert seen["max_tokens"] == llm.thinking_min_tokens() == 16000


def test_the_floor_is_a_setting_and_never_past_the_model_maximum(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    monkeypatch.setenv(llm.THINKING_MIN_ENV, "24000")
    _allow(monkeypatch)
    seen = {}

    def fake_stream(url, headers, body, stall, provider, model):
        seen.update(body)
        return "ok"

    monkeypatch.setattr(llm, "_claude_stream", fake_stream)
    llm._call_one("claude", "claude-sonnet-5-5", "s", "u", 900, 0, "low")
    assert seen["max_tokens"] == 24000

    seen.clear()
    llm._call_one("claude", "claude-sonnet-5-5", "s", "u", 200000, 0, "high")
    assert seen["max_tokens"] == llm.CLAUDE_MAX_TOKENS == 128000

    monkeypatch.setenv(llm.THINKING_MIN_ENV, "not a number")
    assert llm.thinking_min_tokens() == llm.DEFAULT_THINKING_MIN_TOKENS


def test_a_call_without_thinking_keeps_the_callers_number(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    seen = {}

    def fake_post(url, headers, body, timeout=25.0):
        seen.update(body)
        return {"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn"}

    monkeypatch.setattr(llm, "_post_t", fake_post)
    llm._call_one("claude", "claude-haiku-5-5", "s", "u", 200)
    assert seen["max_tokens"] == 200 and "thinking" not in seen


def test_a_vision_call_with_thinking_gets_the_same_room(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    seen = {}

    def fake_post(url, headers, body, timeout=25.0):
        seen.update(body)
        return {"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn"}

    monkeypatch.setattr(llm, "_post_t", fake_post)
    llm.call_vision("claude", "s", "u", [{"mime": "image/png", "data": "ZmFrZQ=="}], 800, 90.0,
                    thinking="medium")
    assert seen["max_tokens"] == 16000 and seen["thinking"]["type"] == "adaptive"


# ---------------------------------------------------------------- the clear error
def test_a_stream_that_thinks_the_budget_away_says_so(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    events = [
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "weighing "}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "max_tokens"}},
    ]
    monkeypatch.setattr(llm.urllib.request, "urlopen", _sse(events))
    with pytest.raises(llm.LLMError) as e:
        llm._ask("claude", "claude-sonnet-5-5", "s", "u", 900, 0, "high")
    msg = str(e.value)
    assert "thinking used the whole token budget" in msg
    assert "max_tokens" in msg and "IDRIS_THINKING_MIN_TOKENS" in msg
    assert "model returned nothing" not in msg
    assert e.value.stalled is False               # a budget that ran out is not a stalled connection


def test_max_tokens_without_text_is_the_same_error_even_without_thinking_blocks(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    events = [{"type": "message_delta", "delta": {"stop_reason": "max_tokens"}}]
    monkeypatch.setattr(llm.urllib.request, "urlopen", _sse(events))
    with pytest.raises(llm.LLMError) as e:
        llm._ask("claude", "claude-sonnet-5-5", "s", "u", 900, 0, "low")
    assert "thinking used the whole token budget" in str(e.value)


def test_a_non_streaming_answer_with_only_thinking_is_reported_the_same_way(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)

    def fake_post(url, headers, body, timeout=25.0):
        return {"content": [{"type": "thinking", "thinking": "..."}], "stop_reason": "max_tokens"}

    monkeypatch.setattr(llm, "_post_t", fake_post)
    with pytest.raises(llm.LLMError) as e:
        llm._call_one("claude", "claude-haiku-5-5", "s", "u", 800, None, "medium")
    assert "thinking used the whole token budget" in str(e.value)


def test_an_answer_with_text_is_untouched(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    _allow(monkeypatch)
    events = [
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "return {};"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
    ]
    monkeypatch.setattr(llm.urllib.request, "urlopen", _sse(events))
    assert llm._ask("claude", "claude-sonnet-5-5", "s", "u", 900, 0, "high") == "return {};"
