"""AI-first routing (v0.34). The AI is faked: these tests pin what IDRIS does with its answer, and that keyword
rules still decide when the AI is away."""
import io
import json

import cad_router as rt
import chat_trace
import design_job
import llm
import main
from physics import parts_library as plib

TABLE = ("Design a welded steel table frame 1200 × 600 mm, height 750 mm, from 40 × 40 × 2 mm square tube, with a lower "
         "shelf frame 150 mm above the floor and levelling feet M10")
PLATE = ("Design a modular fixture plate 250 × 250 × 20 mm, M6 threaded holes on a 25 mm grid, two 8 mm dowel holes in "
         "opposite corners, aluminium 6061")
JAW = ("Design a 3-jaw style soft jaw set for a 100 mm lathe chuck, each jaw 50 × 20 × 25 mm with a stepped grip for a "
       "40 mm part, aluminium")


def _ai(monkeypatch, answer):
    seen = {}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("IDRIS_LLM_ORDER", "claude")
    monkeypatch.delenv("IDRIS_AI_ROUTER", raising=False)

    def fake(prov, system, user, max_tokens=500, timeout=None, thinking=None):
        seen.update(prov=prov, system=system, user=user, max_tokens=max_tokens, timeout=timeout,
                    thinking=thinking)
        if isinstance(answer, Exception):
            raise answer
        return (answer if isinstance(answer, str) else json.dumps(answer)), "claude-haiku-5-5"
    monkeypatch.setattr(llm, "call_provider", fake)
    return seen


def test_the_three_sentences_that_failed_on_14_nov_go_to_the_designer(monkeypatch):
    for s in (TABLE, PLATE, JAW):
        seen = _ai(monkeypatch, {"route": "free_design", "library_id": None, "query": {}, "reason": "custom part"})
        r = rt.route(s)
        assert r["route"] == "free_design" and r["read_by"] == "claude (claude-haiku-5-5)"
        # 450 tokens cut the routing answer off on 4 Dec 2026, and the reader answered None without a word. The
        # route now has room for its whole JSON (>= 2000), and its own timeout may stay because a chat sentence
        # must not wait forever. Reason: rule 2 (the AI reads) and the 4 Dec test; the old 450 pinned the bug.
        assert s[:40] in seen["user"] and seen["max_tokens"] >= rt.ROUTER_MIN_TOKENS and seen["timeout"] <= 15
        assert "spur_gear" in seen["system"] and "W = Working width" in seen["system"]


def test_library_values_must_be_in_the_sentence(monkeypatch):
    _ai(monkeypatch, {"route": "library", "library_id": "spur_gear",
                      "query": {"m": 2, "z": 32, "b": 15, "bore": 12, "alpha": 20, "hub_d": 99, "keyway": True}})
    r = rt.route("spur gear module 2, 32 teeth, face width 15 mm, bore 12 mm with keyway")
    assert r["route"] == "library" and r["library_id"] == "spur_gear"
    assert r["query"]["m"] == "2" and r["query"]["z"] == "32" and r["query"]["keyway"] == "true"
    assert "hub_d" not in r["query"] and "alpha" not in r["query"]            # 99 and 20 were never said: dropped, not guessed


def test_text_values_and_unknown_parts(monkeypatch):
    _ai(monkeypatch, {"route": "library", "library_id": "socket_head_cap_screw", "query": {"size": "M6", "length": 20}})
    r = rt.route("I need an M6 x 20 socket head cap screw")
    assert r["query"].get("size", "").upper() == "M6" and r["query"]["length"] == "20"
    _ai(monkeypatch, {"route": "library", "library_id": "circlip", "query": {"d": 20}})
    assert rt.route("circlip for a 20 mm shaft")["route"] == "free_design"     # not in the library: IDRIS designs it


def test_ai_away_or_confused_means_the_rules_decide(monkeypatch):
    _ai(monkeypatch, llm.LLMError("could not reach the AI provider (TimeoutError)"))
    assert rt.route(TABLE) is None
    _ai(monkeypatch, "Sure! I think this is a table.")
    assert rt.route(TABLE) is None
    _ai(monkeypatch, {"route": "teleport"})
    assert rt.route(TABLE) is None
    _ai(monkeypatch, {"route": "free_design"})
    monkeypatch.setenv("IDRIS_AI_ROUTER", "0")
    assert rt.route(TABLE) is None
    monkeypatch.delenv("IDRIS_AI_ROUTER")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert rt.route(TABLE) is None                                            # no key configured


class _Fake(main.Handler):
    """One POST /chat on a handler, without a socket: `sent` holds exactly what the browser would have received."""

    def __init__(self, body):
        raw = json.dumps(body).encode("utf-8")
        self.path = "/chat"
        self.client_address = ("127.0.0.1", 50000)
        self.headers = {"Content-Length": str(len(raw)), "X-Forwarded-For": "127.0.0.1"}
        self.rfile = io.BytesIO(raw)
        self.sent = []

    def _send_json(self, status, payload):
        self.sent.append((status, payload))


def _one_turn(monkeypatch, message, router_answer):
    """One /chat turn with every door faked, and the order the reader and the keyword rules were asked in.

    No provider, no kernel and no job runs: `rt.route` and `plib.match_sentence` only record their turn.
    """
    order = []

    def route(*a, **k):
        order.append("router")
        return router_answer

    def rules(msg):
        order.append("rules")
        return None

    monkeypatch.setattr(rt, "route", route)
    monkeypatch.setattr(plib, "match_sentence", rules)
    monkeypatch.setattr(llm, "check_rate", lambda *a, **k: None)
    monkeypatch.setattr(llm, "discuss", lambda *a, **k: {"success": True, "answer": "ok"})
    monkeypatch.setattr(llm, "interpret", lambda *a, **k: {"success": True, "answer": "ok"})
    monkeypatch.setattr(design_job, "submit", lambda *a, **k: "job-1")
    monkeypatch.setattr(main.Handler, "_chat_cad", lambda self, *a, **k: {"success": True, "answer": "designed"})
    from research import reference_flow
    monkeypatch.setattr(reference_flow, "for_chat", lambda *a, **k: None)
    h = _Fake({"message": message, "concept_count": 1})
    main.Handler.do_POST(h)
    assert h.sent, "the handler sent no answer"
    return order, h.sent[-1][1]


def test_the_reader_is_asked_before_the_keyword_rules(monkeypatch):
    """Rule 2 (Arya, 29 Nov 2026): Claude reads the sentence; the keyword rules only answer when it gave nothing.

    This is a behaviour test, as the 3 Dec instruction asks: the old one searched main.py for the text
    `cad_router.route(` in front of `plib.match_sentence(msg)`, so it broke every time that guard was legitimately
    reworded (PR #74 turned the `if` into an `elif` with a repair check) and it could pass for reasons that had
    nothing to do with what /chat does. Here the two doors are faked and the order they were asked in is asserted.
    """
    order, out = _one_turn(monkeypatch, "spur gear module 2, 32 teeth, face width 15 mm",
                           {"route": "free_design", "kind": "part", "library_id": None, "query": {},
                            "concepts": [], "reason": "a part brief", "read_by": "fake router"})
    assert order == ["router"], "the keyword rules must not be asked when the reader answered"
    assert out.get("route") == "design_job", out.get("answer")
    row = next(r for r in out["trace"] if r["step"] == chat_trace.STEP_ROUTE)
    assert 'route "free_design"' in row["detail"] and row["source"] == "fake router"


def test_when_the_reader_is_away_the_keyword_rules_answer_after_it(monkeypatch):
    """No reader, and the rules are consulted -- after it, and only because it gave nothing usable."""
    order, out = _one_turn(monkeypatch, "design a bottle opener", None)
    assert order == ["router", "rules"]
    row = next(r for r in out["trace"] if r["step"] == chat_trace.STEP_ROUTE)
    # the row is the fallback's, not the reader's: a reader that answered would be labelled with its own read_by
    # ("fake router" below), and this one gave nothing, so the row can only come from the rules or the product route
    assert row["source"] != "fake router", row["source"]
    # with no reading the turn is either a conversation or the fallback's own route -- never the reader's
    assert "no design route" in row["detail"] or "fallback" in row["detail"], row["detail"]


def test_concepts_come_from_their_own_call_without_numbers(monkeypatch):
    """The concepts are a separate call now (Bagian 0, 4 Dec 2026): the routing answer no longer carries them.

    Reason: the shared 450-token answer was cut off before the concepts existed. Sharing one prompt is what broke
    it, so this test pins the split rather than the old answer.
    """
    seen = _ai(monkeypatch, {"concepts": [
        {"name": "L-bracket with gusset", "idea": "bent plate with a 45 deg gusset"},
        {"name": "U-channel", "idea": "channel section, 3 mm walls"},
        {"name": "Ribbed plate 2", "idea": "flat plate with ribs"}, {"name": "u-channel", "idea": "dup"}, "junk"]})
    got = rt.concepts_for("Design a shelf bracket 150 x 100 mm, 3 mm steel, two M6 holes", 3)
    assert [c["name"] for c in got] == ["L-bracket with gusset", "U-channel", "Ribbed plate"]
    assert not any(ch.isdigit() for c in got for ch in c["idea"])      # no size travels from the AI's idea
    assert seen["max_tokens"] >= rt.CONCEPTS_MIN_TOKENS and seen["thinking"] == "high"
    assert seen["timeout"] == 0, "a concept call has no total time limit (rule 8)"
    routing = _ai(monkeypatch, {"route": "free_design"})
    assert rt.route("Design a shelf bracket 150 x 100 mm")["concepts"] == []
    assert "design concepts" not in routing["system"], "the routing prompt asks the route only"
