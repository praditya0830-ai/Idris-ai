"""Bagian 2: the activity feed a design job writes, the thinking it captures, and the polling route.

No provider and no network: the concept list and the recipe are injected. The one streamed thinking block is a
captured SSE fixture fed through the real `llm._claude_stream`, so the row is proven to come from the provider's
own `thinking_delta` and not from anything written here.
"""
import io
import json
import time

import design_feed
import design_flow as flow
import design_job as dj
import llm


def _rows(query, count):
    return ([{"title": "L bracket in a machine frame", "url": "https://example.org/l-bracket",
              "snippet": "A laser cut L bracket, sheet metal, bent on a press brake, 6 mm thick.",
              "thumbnail": ""}][:count], None)


def _concepts(n=5):
    return lambda msg, count, provider=None, basis_text=None: [
        {"name": f"Shape {i}", "idea": "a distinct construction"} for i in range(n)]


def _preview_row(concept, index):
    return {"variant": index + 1, "name": concept["name"], "idea": concept.get("idea") or "",
            "label": flow.PREVIEW_LABEL, "built": False, "ok": False, "score": {"label": flow.ESTIMATE_LABEL},
            "preview": {"state": "ok", "kind": "template", "label": flow.PREVIEW_LABEL,
                        "svg": "<svg xmlns='http://www.w3.org/2000/svg'></svg>", "source": "fixture"}}


def _run(monkeypatch, preview_fn=None, **kw):
    monkeypatch.setenv("IDRIS_FEED_HEARTBEAT_S", "0.05")
    return flow.run("bracket 120 x 80 x 6 mm aluminium, CNC", searcher=_rows, lister=_concepts(5),
                    preview_fn=preview_fn or (lambda c, b, i: _preview_row(c, i)), **kw)


# ------------------------------------------------------------------ the rows
def test_the_feed_has_one_row_per_step_of_all_six_stages_in_order(monkeypatch):
    res = _run(monkeypatch)
    rows = res["activity"]
    assert rows and res["next_after"] == rows[-1]["n"]
    stages = [r["stage"] for r in rows if r["kind"] != "heartbeat"]
    order = list(dict.fromkeys(stages))
    assert order == ["read", "research", "calculate", "concept", "variants", "choose"], order
    assert [r["n"] for r in rows] == list(range(1, len(rows) + 1))
    assert all(isinstance(r["t"], (int, float)) for r in rows)
    kinds = {r["kind"] for r in rows}
    assert {"read_doc", "solver", "preview"} <= kinds
    # the rows carry what the stages really produced, not a plan written ahead of them
    assert any("wall_t" in r["title"] for r in rows if r["kind"] == "solver")
    assert any(r["variant"] == 3 for r in rows if r["kind"] == "preview")


def test_a_streamed_thinking_block_becomes_one_thinking_row(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    # Stage 1 also reads with Claude when a key is present (Bagian 1): this fixture pins the thinking row of the
    # preview call, so the reading stays on the rules here. Nothing about what the test checks is relaxed.
    monkeypatch.setenv("IDRIS_READ_AI", "0")
    monkeypatch.delenv("IDRIS_RECIPE_AI", raising=False)
    seen = {"calls": 0}
    lines = [{"type": "content_block_start", "content_block": {"type": "thinking"}},
             {"type": "content_block_delta", "delta": {"type": "thinking_delta",
                                                       "thinking": "Check the wall first. Then the ribs."}},
             {"type": "content_block_stop"},
             {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "{}"}}]

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def __iter__(self):
            return iter([("data: " + json.dumps(x) + "\n").encode() for x in lines])

    def urlopen(req, timeout):
        seen["calls"] += 1
        return Resp()

    monkeypatch.setattr(llm.urllib.request, "urlopen", urlopen)

    def preview(concept, basis, index):
        if concept["name"] == "Shape 0":
            llm._claude_stream("https://api.anthropic.com/v1/messages", {}, {}, 300, "claude", "m")
        return _preview_row(concept, index)

    res = _run(monkeypatch, preview_fn=preview)
    assert seen["calls"] == 1
    thoughts = [r for r in res["activity"] if r["kind"] == "thinking"]
    assert len(thoughts) == 1
    assert thoughts[0]["stage"] in ("variants", "concept")
    assert thoughts[0]["title"] == "Check the wall first."
    assert "Then the ribs." in thoughts[0]["detail"]


def test_a_heartbeat_appears_while_a_call_is_slow(monkeypatch):
    def slow(concept, basis, index):
        time.sleep(0.25)
        return _preview_row(concept, index)

    res = _run(monkeypatch, preview_fn=slow)
    beats = [r for r in res["activity"] if r["kind"] == "heartbeat"]
    assert len(beats) >= 2
    assert all(r["detail"] == "" and r["title"].startswith("Working: ") for r in beats)
    assert all(r["elapsed_s"] >= 0 for r in beats)
    assert any(r["stage"] == "variants" for r in beats)


def test_after_n_returns_only_the_rows_the_studio_has_not_seen(monkeypatch):
    feed = design_feed.Feed()
    for i in range(4):
        feed.add("read", "note", f"row {i}")
    assert [r["n"] for r in feed.after(0)] == [1, 2, 3, 4]
    assert [r["n"] for r in feed.after(2)] == [3, 4]
    assert feed.after(4) == [] and feed.after("junk") == feed.after(0)
    assert feed.next_after() == 4 and feed.last()["title"] == "row 3"


def test_a_missing_thinking_sink_writes_nothing():
    got = []
    llm.set_thinking_sink(got.append)
    llm.clear_thinking_sink()
    llm._emit_thinking("this must not reach anyone")
    assert got == []


# ------------------------------------------------------------------ the route
def test_the_events_route_serves_only_new_rows_and_a_404_for_an_unknown_job():
    dj._STORE.clear()
    feed = dj.feed_for("job-feed")
    feed.add("read", "note", "Reading brief…")
    feed.add("research", "search", "Searching references: bracket")
    status, body = dj.events_after("job-feed", "1")
    assert status == 200 and body["success"] is True
    assert [e["n"] for e in body["events"]] == [2]
    assert body["next_after"] == 2 and body["last"]["n"] == 2
    more, empty = dj.events_after("job-feed", 2)
    assert more == 200 and empty["events"] == []
    missing, payload = dj.events_after("nope", 0)
    assert missing == 404 and payload["success"] is False


def test_the_status_body_carries_the_same_rows():
    dj._STORE.clear()
    feed = dj.feed_for("job-status")
    feed.add("read", "note", "Reading brief…")
    body = dj.status("job-status")
    assert body["activity"][0]["title"] == "Reading brief…"
    assert body["next_after"] == 1
