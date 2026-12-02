"""Bagian 2 (2 Dec 2026): a fresh part brief is a job, whatever the open context says.

The nozzle test sent its brief once, with a context from an earlier session, and got `_chat_cad` back in 11 s: a
10-step flange recipe, no stage bar, no activity feed, no variants. Cause: `/chat` only read the router when no CAD
context was present (`if not (gear_ctx or cad_ctx)`), so with `current_cad` set the route was never read, the door
was "cad", and the old inside-the-request design path wrote the part.

These tests drive the real `/chat` handler over HTTP (no provider key: the router, the job and the ladder are
injected), which is the door the order names.
"""
import json
import threading
import urllib.request
from http.server import HTTPServer

import pytest

import cad_router
import design_job
import design_ladder
import main

# Uji A: the nozzle brief of the Manus test, with the sizes the solver team listed.
UJI_A = ("Design a rocket nozzle for a LEAP 71 style test: inlet diameter 70 mm, convergent angle 30 degrees, "
         "throat diameter 30 mm, exit diameter 90 mm, wall 1.5 mm, flange 110 mm x 8 mm with 8 x M6 clearance "
         "holes on a 95 mm PCD, an internal helical cooling channel 2 x 2 mm, laser powder bed fusion in Inconel 718.")

FREE = {"route": "free_design", "kind": "part", "library_id": None, "query": {}, "concepts": [],
        "reason": "a part brief", "read_by": "fake router"}


@pytest.fixture
def chat(monkeypatch):
    """A real HTTP server on the real handler, plus the injected job, router and ladder."""
    started, ladder_calls = [], []

    def route(message, has_gearbox=False, provider=None, **kw):
        return dict(FREE)

    def submit(message, context=None, provider=None, **kw):
        started.append({"message": message, "context": context, "concept_count": kw.get("concept_count")})
        return "job-uji-a"

    def design(message, context=None, provider=None, reply_language=None, deadline=None, **kw):
        ladder_calls.append({"message": message, "deadline": deadline})
        return {"answer": "edited the open part", "cad": {"title": "bracket", "code": "return { body };"},
                "read_by": "fake ladder", "rung": "features", "validated": False, "numbers": []}

    monkeypatch.setattr(cad_router, "route", route)
    monkeypatch.setattr(design_job, "submit", submit)
    monkeypatch.setattr(design_ladder, "design", design)
    monkeypatch.setenv("IDRIS_CONCEPTS", "1")
    # these tests speak to the real handler from 127.0.0.1, the same address the rest of the suite uses; the
    # per-minute request limit is not what they are checking, and 8 posts would use it up for every later test.
    monkeypatch.setenv("IDRIS_LLM_PER_MIN", "200")
    monkeypatch.setenv("IDRIS_LLM_DAILY_CAP", "4000")

    srv = HTTPServer(("127.0.0.1", 0), main.Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        yield {"base": base, "started": started, "ladder": ladder_calls, "monkeypatch": monkeypatch}
    finally:
        srv.shutdown()
        srv.server_close()
        # the request counter is per process and per address: leave it as the rest of the suite found it
        import llm
        llm._ip_hits.clear()
        llm._day["n"] = 0


def _post(base, path, body):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, json.loads(r.read())


def _get(base, path):
    with urllib.request.urlopen(base + path, timeout=30) as r:
        return r.status, json.loads(r.read())


# ------------------------------------------------------------------ the brief is a job
def test_the_nozzle_brief_starts_a_job_with_an_empty_context(chat):
    status, out = _post(chat["base"], "/chat", {"message": UJI_A, "context": {}})
    assert status == 200
    assert out["route"] == "design_job" and out["job_id"] == "job-uji-a"
    assert out["poll"] == "/design/job/job-uji-a"
    assert out["stages"] == ["read", "research", "calculate", "concept", "variants", "show_and_choose"]
    assert chat["started"] and chat["started"][-1]["message"] == UJI_A
    assert not chat["ladder"]                      # the one-design door was never used
    assert out.get("trace")                         # "See reasoning" has the route row


def test_the_same_brief_beside_an_open_flange_is_still_a_job(chat):
    ctx = {"current_cad": {"title": "Flange (the known-good template)", "request": "Design a flange 140 mm",
                           "code": "return { body };"}}
    status, out = _post(chat["base"], "/chat", {"message": UJI_A, "context": ctx})
    assert status == 200
    assert out["route"] == "design_job" and out["job_id"] == "job-uji-a"
    assert chat["started"], "a new brief beside an open design must still start rule A"
    assert not chat["ladder"]


def test_a_router_that_fails_falls_back_to_the_rules_and_says_so(chat):
    def boom(*a, **k):
        raise RuntimeError("the reader is down")

    chat["monkeypatch"].setattr(cad_router, "route", boom)
    status, out = _post(chat["base"], "/chat", {"message": UJI_A, "context": {}})
    assert status == 200
    assert out["route"] == "design_job"
    assert "intent from fallback rules" in json.dumps(out.get("routed") or {})
    route_rows = [r for r in out.get("trace") or [] if r.get("step") == "Picked a build route"]
    assert route_rows and "fallback" in json.dumps(route_rows[-1])


def test_a_router_that_reads_the_brief_as_a_conversation_still_starts_a_job(chat):
    chat["monkeypatch"].setattr(cad_router, "route", lambda *a, **k: {"route": "other", "read_by": "fake",
                                                                     "library_id": None, "query": {},
                                                                     "concepts": [], "reason": "misread"})
    status, out = _post(chat["base"], "/chat", {"message": UJI_A, "context": {}})
    assert status == 200 and out["route"] == "design_job"


# ------------------------------------------------------------------ the open part keeps its door
def test_make_the_holes_m10_is_still_an_edit(chat):
    chat["monkeypatch"].setattr(cad_router, "route", lambda *a, **k: {"route": "other", "read_by": "fake router",
                                                                     "library_id": None, "query": {},
                                                                     "concepts": [], "reason": "a change"})
    ctx = {"current_cad": {"title": "bracket", "request": "Design an L bracket"}}
    status, out = _post(chat["base"], "/chat", {"message": "make the holes M10", "context": ctx})
    assert status == 200
    assert out.get("job_id") is None
    assert chat["ladder"] and chat["ladder"][-1]["message"] == "make the holes M10"
    assert out["answer"] == "edited the open part"


def test_an_answer_to_a_missing_size_is_not_re_read_as_a_design(chat):
    def never(*a, **k):
        raise AssertionError("the router must not be asked about the answer \"80 mm\"")

    chat["monkeypatch"].setattr(cad_router, "route", never)
    ctx = {"pending_cad": {"request": "Design a bracket", "missing": [{"k": "length_mm"}]}}
    status, out = _post(chat["base"], "/chat", {"message": "80 mm", "context": ctx})
    assert status == 200 and out.get("job_id") is None
    assert chat["ladder"]


def test_the_edit_door_itself_refuses_a_new_brief(chat):
    ctx = {"current_cad": {"title": "Flange", "request": "Design a flange 140 mm"}}
    out = main.Handler._chat_cad(None, UJI_A, ctx)
    assert out["route"] == "design_job" and out["job_id"] == "job-uji-a"
    assert not chat["ladder"]


# ------------------------------------------------------------------ the deploy check
def test_health_reports_the_commit_that_is_running(chat):
    chat["monkeypatch"].setenv("RENDER_GIT_COMMIT", "a41c50a" + "0" * 33)
    status, out = _get(chat["base"], "/health")
    assert status == 200 and out["commit"] == "a41c50a" + "0" * 33
    assert main.running_commit() == "a41c50a" + "0" * 33
    chat["monkeypatch"].delenv("RENDER_GIT_COMMIT", raising=False)
    chat["monkeypatch"].delenv("IDRIS_GIT_COMMIT", raising=False)
    chat["monkeypatch"].delenv("GIT_COMMIT", raising=False)
    assert main.running_commit() is None
