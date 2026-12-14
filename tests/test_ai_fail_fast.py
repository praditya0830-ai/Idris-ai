"""P5 (14 Dec 2026, Tim solver): the AI brain fails fast and honestly - no live call, no real key.

Muse's 14 Dec test: the Anthropic key was expired, and a job sat on a card that said "designing" while every model of
every provider was tried, each with its own retry. The solver team's decision: no automatic fallback for now (Gemini
has not passed the Session A replay and the 10-brief A/B), and a refused key or an unreachable provider stops the job
at once with `ai_unavailable`.

These tests answer with a local mock, so nothing here touches a provider:

  1. a Claude mock that answers HTTP 401 -> the Read ends `ai_unavailable` in under 5 s, with ONE call;
  2. a second provider is configured on purpose and is never called;
  3. `/health` (and `/ai/usage`) says ONE provider with status `auth_failed`, and no key text appears anywhere;
  4. the default order no longer calls NVIDIA or DeepSeek, Gemini is manual only, and the two Gemini models that
     always timed out are not a default.
"""
import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import ai_status
import llm
import read_contract

CLAUDE_KEY = "sk-ant-p5-test-key-that-must-never-be-printed"
OPENAI_KEY = "sk-openai-p5-second-provider-key"


class Refusing(BaseHTTPRequestHandler):
    """A provider that refuses the key, and records every call it got."""

    calls: list = []
    code = 401

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        Refusing.calls.append((self.path, self.rfile.read(n)))
        body = json.dumps({"type": "error", "error": {"type": "authentication_error",
                                                      "message": "invalid x-api-key"}}).encode()
        self.send_response(Refusing.code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Counting(Refusing):
    """The second provider: it answers fine, and the test checks it was never asked."""

    code = 200
    calls: list = []


def _serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


@pytest.fixture
def ai(monkeypatch):
    llm.clear_ai_down()
    ai_status.clear()
    Refusing.calls.clear()
    Counting.calls.clear()
    Refusing.code = 401
    srv1, base1 = _serve(Refusing)
    srv2, base2 = _serve(Counting)
    monkeypatch.setenv("ANTHROPIC_API_KEY", CLAUDE_KEY)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", base1)
    monkeypatch.setenv("OPENAI_API_KEY", OPENAI_KEY)          # a second provider, on purpose
    monkeypatch.setenv("OPENAI_BASE_URL", base2)
    monkeypatch.delenv("IDRIS_LLM_ORDER", raising=False)
    monkeypatch.setenv("IDRIS_AI_DOWN_TTL_S", "60")
    try:
        yield base1, base2
    finally:
        srv1.shutdown()
        srv2.shutdown()
        llm.clear_ai_down()


def test_a_refused_key_ends_the_read_in_under_five_seconds_with_one_call(ai):
    t0 = time.time()
    out = read_contract.read("bracket 120 x 80 x 6 mm aluminium, CNC, wall 3 mm")
    took = time.time() - t0
    assert out["state"] == "ai_unavailable", out
    assert took < 5.0, f"the read took {took:.1f} s; a refused key must not be retried"
    assert len(Refusing.calls) == 1, f"the refused provider was called {len(Refusing.calls)} times"
    assert Counting.calls == [], "a second provider was called while the key was refused"


def test_the_reason_is_human_and_carries_no_key(ai):
    out = read_contract.read("a flange 60 mm")
    reason = str(out.get("error") or "")
    assert reason, "the read sent no reason"
    assert CLAUDE_KEY not in reason
    assert "x-api-key" not in reason.lower() or "401" in reason  # the provider's words, never the key itself
    assert CLAUDE_KEY not in json.dumps(out)


def test_health_says_one_provider_with_auth_failed(ai):
    read_contract.read("a flange 60 mm")
    h = ai_status.health()
    assert h["provider"] == "claude"
    assert h["status"] == "auth_failed", h
    assert h["key_present"] is True
    text = json.dumps(h)
    assert CLAUDE_KEY not in text and OPENAI_KEY not in text
    assert "providers" in h and h["providers"][0] == "claude"


def test_the_second_provider_stays_unnamed_and_uncalled_while_the_key_is_refused(ai):
    read_contract.read("a flange 60 mm")
    before = len(Refusing.calls)
    with pytest.raises(llm.LLMError):
        llm.parse_part("cube 50 mm aluminium")
    assert len(Refusing.calls) == before, "the refused provider was asked again"
    assert Counting.calls == [], "the chat fell back to another provider after a refused key"


def test_usage_endpoint_carries_the_same_one_provider_block(ai, monkeypatch):
    read_contract.read("a flange 60 mm")
    import main

    srv = ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_port}/ai/usage"
        with urllib.request.urlopen(url, timeout=20) as r:
            raw = r.read().decode()
    finally:
        srv.shutdown()
    d = json.loads(raw)
    assert d.get("success") is True
    assert d["ai"]["provider"] == "claude" and d["ai"]["status"] == "auth_failed", d.get("ai")
    assert CLAUDE_KEY not in raw and OPENAI_KEY not in raw


def test_the_default_order_no_longer_calls_the_dead_providers(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k-claude")
    for name, key in (("NVIDIA", "k-nv"), ("DEEPSEEK", "k-ds"), ("GEMINI", "k-gm"), ("QWEN", "k-qw")):
        monkeypatch.setenv(name + "_API_KEY" if name != "QWEN" else "DASHSCOPE_API_KEY", key)
    monkeypatch.delenv("IDRIS_LLM_ORDER", raising=False)
    order = llm.provider_order()
    assert "nvidia" not in order, "NVIDIA answers HTTP 410 (end of life) and is still in the automatic order"
    assert "deepseek" not in order, "DeepSeek answers HTTP 402 and is still in the automatic order"
    assert "gemini" not in order, "Gemini is manual only until it passes the A/B; it is in the automatic order"
    assert order and order[0] == "claude"
    assert "gemini" in llm.PROVIDERS, "Gemini must stay available as an explicit provider=gemini option"
    assert llm.models_for("gemini")[0] not in ("gemini-3.8-flash", "gemini-3.7-flash")


def test_an_unreachable_provider_is_unreachable_not_a_long_wait(monkeypatch):
    llm.clear_ai_down()
    monkeypatch.setenv("ANTHROPIC_API_KEY", CLAUDE_KEY)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")   # nothing listens here
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("IDRIS_LLM_ORDER", raising=False)
    t0 = time.time()
    out = read_contract.read("a flange 60 mm")
    took = time.time() - t0
    assert out["state"] == "ai_unavailable", out
    assert took < 10.0, f"an unreachable provider took {took:.1f} s"
    assert ai_status.health()["status"] in ("unreachable", "auth_failed"), ai_status.health()
    llm.clear_ai_down()
