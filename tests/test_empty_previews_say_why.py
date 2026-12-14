"""Bagian 4 (4 Dec 2026): a job never ends with 0 previews and no explanation, and never calls that finished.

The Manus test of 4 Dec (`a25331db961f`) ended in 10 s with "0 preview(s) ready" and an empty viewport: no line said
that Claude was never reached, the Studio drew a green tick, and the only way to find out was the Render log. These
tests drive the stage directly: the reader fails or answers nothing, the feed says why (provider, HTTP status,
message, AI budget), the call is retried once with more room, the shape templates answer with a label, and the job's
own status is `needs_input` or `failed` - never `done` without a preview.
"""
import json
import threading
import time
import urllib.request
from http.server import HTTPServer

import pytest

import ace_core.jobs as jobs
import ai_status
import cad_router
import design_feed
import design_flow as flow
import design_job as dj
import llm
import main

BRIEF = ("bracket 120 x 80 x 6 mm aluminium, CNC, wall 3 mm")


def _rows(query, count):
    return ([{"title": "L bracket", "url": "https://example.org/l", "snippet": "sheet metal bracket",
              "thumbnail": ""}][:count], None)


def _read(brief=BRIEF):
    read_out = flow.read(brief, None)
    calc = flow.calculate(read_out, None)
    return read_out, flow.design_basis(read_out, {}, calc, flow.concept(read_out))


def _run(lister, preview_fn=None, brief=BRIEF, count=3, **kw):
    read_out, basis = _read(brief)
    feed = design_feed.Feed()
    out = flow.previews(brief, read_out, count, lister=lister, basis=basis, feed=feed,
                        preview_fn=preview_fn, workers=2, **kw)
    return out, feed


def _no_preview(concept, basis, index):
    return {"variant": index + 1, "name": concept["name"], "idea": concept.get("idea") or "", "concept": concept,
            "spec": {"name": concept["name"]}, "label": flow.PREVIEW_LABEL, "built": False, "ok": False,
            "rung": None, "cad": None, "score": {"label": flow.ESTIMATE_LABEL, "values": []},
            "preview": {"state": "unavailable", "kind": "none", "reason": "no svg from the fixture"},
            "checks": {"state": "not_built", "reason": "not built yet"}}


def test_a_reader_failure_is_written_in_the_feed_with_its_status_and_the_reason():
    calls = []

    def broken(message, count, provider=None, **kw):
        calls.append(kw)
        raise llm.LLMError("concepts: provider returned HTTP 400: output_config is not permitted", 400)

    out, feed = _run(broken)
    errors = [r for r in feed.after(0) if r["kind"] == "error"]
    assert len(errors) >= 2, "the first failure and the retry are both rows"
    detail = " ".join(r["detail"] for r in errors)
    assert "HTTP 400" in detail and "provider" in detail
    assert "the concept reader returned no concept" in out["concept_error"] or "HTTP 400" in out["concept_error"]
    assert len(calls) == 2, "exactly one retry"
    assert calls[1].get("min_tokens") == flow.CONCEPTS_RETRY_TOKENS, "the retry asks for more room"


def test_an_empty_answer_falls_back_to_the_shape_templates_with_a_label_and_a_preview(monkeypatch):
    # P5 (14 Dec 2026): Gemini is a manual option now, so this test names it explicitly; the assertions are unchanged.
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("IDRIS_LLM_ORDER", "gemini")
    # Review 14 Dec: with a Gemini key named, the flow reached Google for real (a fake key, live network). No live
    # call in a test: every provider call answers "unavailable" here, which is the case this test is about.
    def _no_network(*a, **k):
        raise llm.LLMError("stub: no provider in tests", 503)
    monkeypatch.setattr(llm, "call_provider", _no_network)
    out, feed = _run(lambda message, count, provider=None, **kw: [])
    assert out["concept_templates"] is True
    assert out["concept_source"].startswith("concepts from templates (AI unavailable: ")
    assert len(out["variants"]) >= 3, "at least three concepts, so there is something to compare"
    # Part 4 of 5 Dec 2026 (rule 10 of specs/aturan-desain-idris.md): a concept with no feature template and no
    # sketch still gets an outline so the engineer sees something, but it is a BROKEN preview - `state: broken`,
    # label `preview rusak` and its reason - and never counts as a normal preview. The old assertion that every
    # variant has `state == "ok"` is what let a sketch_error preview look like a result; it pinned the bug.
    assert out["previews"] >= 1, "at least one concept is a normal preview, so not every picture is broken"
    assert out["previews"] + out["broken"] >= 3, "every concept gets a picture, only a real one is a preview"
    assert all(v["preview"]["state"] in ("ok", "broken") for v in out["variants"])
    assert out["broken"] >= 1, "a sketch-less concept is labelled `preview rusak`, not shown as a preview"
    for v in out["variants"]:
        p = v["preview"]
        if p.get("sketch_error"):
            assert p["state"] == "broken" and p["label"] == flow.PREVIEW_BROKEN and p["reason"]
    assert any(r["kind"] == "error" for r in feed.after(0)), "the reason is in the feed"


def test_the_ai_budget_reason_travels_with_the_failure(monkeypatch):
    monkeypatch.setattr("ai_budget.gate", lambda *a, **k: "the daily AI budget is spent (300 of 300 AI calls)")

    def blocked(message, count, provider=None, **kw):
        raise llm.LLMError("concepts: the daily AI budget is spent", 429)

    _out, feed = _run(blocked)
    detail = " ".join(r["detail"] for r in feed.after(0) if r["kind"] == "error")
    assert "AI budget" in detail and "daily AI budget" in detail


def test_a_job_with_no_preview_is_never_done():
    state, reason = flow.job_state({"variants": [], "concept_error": "provider HTTP 400"})
    assert state == "failed" and "HTTP 400" in reason
    state, reason = flow.job_state({"variants": [], "questions": [{"k": "wall_t",
                                                                  "question": "What wall thickness?"}]})
    assert state == "needs_input" and "wall" in reason.lower()
    state, _ = flow.job_state({"variants": [{"preview": {"state": "ok"}}]})
    assert state == "done"
    state, reason = flow.job_state({"variants": [], "errors": ["TypeError: boom"]})
    assert state == "failed" and "boom" in reason


def test_a_full_run_that_could_not_draw_a_preview_ends_failed_with_the_reason(monkeypatch):
    monkeypatch.setenv("IDRIS_FEED_HEARTBEAT_S", "0")
    res = flow.run(BRIEF, searcher=_rows, lister=lambda msg, n, provider=None, **kw:
                   [{"name": "Flat plate", "idea": "a plate"}, {"name": "L-bracket", "idea": "two legs"},
                    {"name": "U-channel", "idea": "a channel"}], preview_fn=_no_preview, heartbeat=False)
    assert res["job_status"] == "failed" and res["job_reason"]
    assert res["ok"] is True, "the rows are still there for the engineer to read"


def test_a_run_that_needs_a_size_says_needs_input(monkeypatch):
    monkeypatch.setenv("IDRIS_FEED_HEARTBEAT_S", "0")
    res = flow.run("design a bracket", searcher=_rows, lister=lambda msg, n, provider=None, **kw:
                   [{"name": "Flat plate", "idea": "a plate"}], preview_fn=_no_preview, heartbeat=False)
    assert res["job_status"] == "needs_input"
    assert "wall" in (res["job_reason"] or "").lower()


# ------------------------------------------------------------------ the job's own status, and the Studio's
def test_the_shared_worker_keeps_needs_input_as_the_job_status():
    job_id = jobs.submit("/design/job", lambda progress: ({"job_status": "needs_input",
                                                            "job_reason": "What wall thickness should the part have?",
                                                            "questions": [{"k": "wall_t"}]}, None))
    for _ in range(100):
        got = jobs.status(job_id) or {}
        if got.get("status") in ("done", "failed", "needs_input"):
            break
        time.sleep(0.05)
    got = jobs.status(job_id)
    assert got["status"] == "needs_input" and "wall thickness" in got["error"]


def test_the_status_route_reports_a_needs_input_job_honestly():
    dj._STORE.clear()
    dj._STORE["ni-job"] = {"events": [], "created": time.time(),
                           "result": {"job_status": "needs_input", "job_reason": "What wall thickness?",
                                      "questions": [{"k": "wall_t", "question": "What wall thickness?"}],
                                      "variants": []}}
    out = dj.status("ni-job")
    assert out["status"] == "needs_input" and out["needs_input"] is True and out["finished"] is False
    assert out["error"] == "What wall thickness?" and out["questions"][0]["k"] == "wall_t"
    assert out["result"]["job_status"] == "needs_input"
    dj._STORE.clear()


# ------------------------------------------------------------------ /health, without a key
@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("IDRIS_LLM_PER_MIN", "200")
    monkeypatch.setenv("IDRIS_LLM_DAILY_CAP", "4000")
    srv = HTTPServer(("127.0.0.1", 0), main.Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()


def test_health_shows_the_ai_state_and_never_a_key(server):
    monkeypatch_key = "sk-ant-SECRET-value-123456789"
    import os
    os.environ["ANTHROPIC_API_KEY"] = monkeypatch_key
    ai_status.clear()
    ai_status.note("claude", 400, "output_config is not permitted")
    try:
        with urllib.request.urlopen(server + "/health", timeout=20) as r:
            body = r.read().decode()
    finally:
        os.environ.pop("ANTHROPIC_API_KEY", None)
    out = json.loads(body)
    ai = out["ai"]
    assert ai["provider"] == "claude" and ai["key_present"] is True
    assert ai["last_error"]["status"] == 400 and ai["last_error"]["at"]
    assert "SECRET" not in body and monkeypatch_key not in body
    assert "last_error" in ai and "key" not in json.dumps(ai["last_error"])


def test_health_without_any_key_says_so_instead_of_failing(server):
    import os
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY",
                 "DASHSCOPE_API_KEY", "MOONSHOT_API_KEY", "NVIDIA_API_KEY"):
        os.environ.pop(name, None)
    with urllib.request.urlopen(server + "/health", timeout=20) as r:
        out = json.loads(r.read().decode())
    assert out["ai"]["key_present"] is False and out["ai"]["provider"] is None
    assert "key" not in json.dumps(out["ai"]) or "key_present" in out["ai"]
