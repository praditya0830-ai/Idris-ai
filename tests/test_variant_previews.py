"""Bagian 3: variants are previews, and only the one the engineer picks is built.

The timing test uses a real 1 s delay per preview; five previews must finish well under 5 s together, which only
happens when they run in parallel. Nothing here calls a provider: the concept list and the preview are injected.
"""
import time

import design_flow as flow
import design_job as dj
import design_ladder as ladder


def _rows(query, count):
    return ([{"title": "L bracket", "url": "https://example.org/l", "snippet": "laser cut bracket, sheet metal",
              "thumbnail": ""}][:count], None)


def _concepts(n=5):
    return lambda msg, count, provider=None, basis_text=None: [
        {"name": f"Shape {i}", "idea": f"construction {i}"} for i in range(n)]


def _preview(concept, basis, index):
    return {"variant": index + 1, "name": concept["name"], "idea": concept.get("idea") or "",
            "concept": concept, "spec": {"name": concept["name"]},
            "label": flow.PREVIEW_LABEL, "built": False, "ok": False, "rung": None, "cad": None,
            "preview": {"state": "ok", "kind": "template", "label": flow.PREVIEW_LABEL,
                        "svg": "<svg xmlns='http://www.w3.org/2000/svg'></svg>", "source": "fixture"},
            "score": {"label": flow.ESTIMATE_LABEL, "values": []},
            "checks": {"state": "not_built", "reason": "not built yet"}}


def _run(monkeypatch, preview_fn=None, **kw):
    monkeypatch.setenv("IDRIS_FEED_HEARTBEAT_S", "0")
    read_out = flow.read("bracket 120 x 80 x 6 mm aluminium, CNC", None)
    basis = flow.design_basis(read_out, {}, {}, {})
    return flow.previews("bracket 120 x 80 x 6 mm aluminium, CNC", read_out, 5, lister=_concepts(5),
                         basis=basis, preview_fn=preview_fn or (lambda c, b, i: _preview(c, b, i)), **kw)


def test_five_previews_finish_together_not_one_after_another(monkeypatch):
    def slow(concept, basis, index):
        time.sleep(1.0)
        return _preview(concept, basis, index)

    t0 = time.time()
    out = _run(monkeypatch, slow)
    took = time.time() - t0
    assert out["previews"] == 5 and out["built"] == 0
    assert took < 2.5, f"previews took {took:.2f} s; they did not run in parallel"


def test_the_variant_order_is_the_concept_order_not_the_finish_order(monkeypatch):
    def backwards(concept, basis, index):
        time.sleep(0.05 * (5 - index))          # the last concept finishes first
        return _preview(concept, basis, index)

    out = _run(monkeypatch, backwards)
    assert [v["name"] for v in out["variants"]] == [f"Shape {i}" for i in range(5)]
    assert [v["variant"] for v in out["variants"]] == [1, 2, 3, 4, 5]


def test_the_variants_stage_never_calls_the_design_ladder(monkeypatch):
    def must_not_run(*a, **k):
        raise AssertionError("the ladder ran in the preview stage")

    monkeypatch.setattr(ladder, "design", must_not_run)
    out = _run(monkeypatch)
    assert len(out["variants"]) == 5


def test_a_preview_card_carries_no_mass_dfm_or_measured_size(monkeypatch):
    out = _run(monkeypatch)
    for v in out["variants"]:
        assert v["built"] is False and v["cad"] is None
        assert "dfm" not in v and "measure" not in v and "strength" not in v
        assert v["label"] == flow.PREVIEW_LABEL
        assert v["score"]["label"] == flow.ESTIMATE_LABEL
        assert v["checks"]["state"] == "not_built"
        assert v["preview"]["label"] == flow.PREVIEW_LABEL


def test_a_build_runs_only_the_variant_that_was_picked(monkeypatch):
    called = []

    def fake_design(message, ctx, provider=None, **kw):
        called.append(ctx["part_spec"]["name"])
        return {"ok": True, "rung": "features", "cad": {"code": "return 1", "feature_tree": [
            {"name": "Sketch on XY"}, {"name": "Extrude 10 mm"}], "fidelity": "features"},
            "read_by": "fixture"}

    monkeypatch.setattr(ladder, "design", fake_design)
    read_out = flow.read("bracket 120 x 80 x 6 mm aluminium, CNC", None)
    basis = flow.design_basis(read_out, {}, {}, {})
    row = _preview({"name": "Shape 2", "idea": "x"}, basis, 2)
    built = flow.build_variant(row, basis, read_out, "bracket 120 x 80 x 6 mm", recipe_fn=lambda *a: None)
    assert called == ["Shape 2"]
    assert built["built"] is True and built["rung"] == "features"
    assert built["preview"] is not None, "the preview stays next to the built variant"
    assert [s for s in built["features"]] == ["Sketch on XY", "Extrude 10 mm"]
    assert built["dfm"]["state"] in ("running", "unavailable")


def test_a_failed_build_keeps_its_preview_and_the_reason(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("kernel refused the tree")

    monkeypatch.setattr(ladder, "design", broken)
    read_out = flow.read("bracket 120 x 80 x 6 mm", None)
    basis = flow.design_basis(read_out, {}, {}, {})
    row = _preview({"name": "Shape 1", "idea": ""}, basis, 0)
    out = flow.build_variant(row, basis, read_out, "bracket 120 x 80 x 6 mm", recipe_fn=lambda *a: None)
    assert out["built"] is False and "kernel refused" in out["error"]
    assert out["preview"]["state"] == "ok"


# ------------------------------------------------------------------ the job's build route
def _job(i=1):
    rows = [_preview({"name": f"Shape {n}", "idea": ""}, {}, n - 1) for n in range(1, 4)]
    dj._STORE["build-job"] = {"events": [], "created": time.time(),
                              "result": {"variants": rows, "read": {"request": "bracket 120 x 80 x 6 mm"},
                                         "basis": {"numbers": [], "prompt": ""},
                                         # a real job also has `concepts`, the list the Studio draws
                                         "concepts": [{"name": r["name"], "idea": r["idea"], "built": False,
                                                       "preview": r["preview"]} for r in rows]}}
    return rows


def test_clicking_a_built_variant_never_builds_it_again():
    _job()
    calls = []

    def fn(row, basis, read_out, request, index):
        calls.append(index)
        return {**row, "built": True, "ok": True, "rung": "features",
                "kernel": {"state": "ok", "volume_mm3": 1000.0},
                "measure": {"measured": {"bbox": [120, 80, 6]}},
                "cad": {"feature_tree": [{"id": "f1", "type": "sketch"}]}}

    status, first = dj.build("build-job", {"variant": 3}, build_fn=fn, wait=True)
    assert status == 200 and first["success"] is True and calls == [3]
    status, again = dj.build("build-job", {"variant": 3}, build_fn=fn, wait=True)
    assert status == 200 and again["reused"] is True and calls == [3], "a second click must not rebuild"
    dj._STORE.clear()


def test_a_build_that_fails_keeps_the_preview_in_the_job():
    _job()
    status, body = dj.build("build-job", {"variant": 2}, wait=True,
                            build_fn=lambda row, *a: {**row, "built": False, "ok": False, "error": "no"})
    assert status == 200 and body["status"] == "failed"
    stored = dj._STORE["build-job"]["result"]["variants"][1]
    assert stored["preview"]["state"] == "ok" and stored["built"] is False
    dj._STORE.clear()


def test_a_build_shows_up_in_the_job_concepts_the_studio_reads():
    """The Studio draws `result.concepts`; a built variant must not still look like a preview there."""
    _job()
    status, _body = dj.build("build-job", {"variant": 1}, wait=True,
                             build_fn=lambda row, *a: {**row, "built": True, "ok": True, "rung": "features",
                                                       "kernel": {"state": "ok", "volume_mm3": 1000.0},
                                                       "measure": {"measured": {"bbox": [40, 40, 3]}},
                                                       "cad": {"feature_tree": [{"id": "f1", "type": "sketch"}]}})
    assert status == 200
    result = dj.status("build-job")["result"]
    assert result["concepts"][0]["built"] is True
    assert result["concepts"][0]["cad"]["feature_tree"]
    assert result["concepts"][1]["built"] is False, "the other variants are still previews"
    dj._STORE.clear()


def test_a_build_with_zero_feature_steps_is_not_a_built_part(monkeypatch):
    """Part 5: "built (code), 0 feature steps" is not built, even when the recipe says `built: true`."""
    import design_loop
    monkeypatch.setattr(design_loop, "kernel_status", lambda: {"state": "ok"})
    _job()
    status, body = dj.build("build-job", {"variant": 1}, wait=True,
                            build_fn=lambda row, *a: {**row, "built": True, "ok": True, "rung": "code",
                                                      "kernel": {"state": "ok", "volume_mm3": 1000.0},
                                                      "cad": {"feature_tree": []}})
    assert status == 200
    stored = dj._STORE["build-job"]["result"]["variants"][0]
    assert stored["kernel_built"] is True
    assert stored["built"] is False
    assert stored["geometry_measured"] is False
    assert body["status"] == "failed" or body.get("status") in ("not_checked", "not_finished")
    dj._STORE.clear()


# ------------------------------------------------------------------ the count, before the stage starts
def test_the_variant_count_can_be_changed_before_the_stage_starts():
    import http_ext

    dj._STORE.clear()
    dj.feed_for("count-job")
    status, body = dj.set_variant_count("count-job", {"concept_count": 7})
    assert status == 200 and body["applied"] is True and body["concept_count"] == 7
    assert dj._STORE["count-job"]["variant_count"] == 7
    assert dj.set_variant_count("count-job", {"concept_count": 4})[0] == 400
    assert dj.set_variant_count("count-job", {"concept_count": "many"})[0] == 400
    assert dj.set_variant_count("nope", {"concept_count": 5})[0] == 404
    assert http_ext.known_post("/design/job/count-job/variants") is True
    dj._STORE.clear()


def test_the_count_is_refused_once_the_variants_stage_started():
    dj._STORE.clear()
    feed = dj.feed_for("late-job")
    feed.stage = "variants"
    status, body = dj.set_variant_count("late-job", {"concept_count": 7})
    assert status == 409 and body["applied"] is False
    assert "next design" in body["error"]
    dj._STORE.clear()


def test_the_count_the_engineer_set_is_the_one_the_stage_uses(monkeypatch):
    monkeypatch.setenv("IDRIS_FEED_HEARTBEAT_S", "0")
    seen = {}

    def lister(msg, count, provider=None, basis_text=None):
        seen["asked"] = count
        return [{"name": f"Shape {i}", "idea": ""} for i in range(count)]

    res = flow.run("bracket 120 x 80 x 6 mm aluminium, CNC", searcher=_rows, lister=lister,
                   preview_fn=_preview, heartbeat=False, count_fn=lambda: 7)
    assert seen["asked"] == 7 and len(res["variants"]) == 7 and res["variant_count"] == 7


def test_a_variant_number_outside_the_list_is_refused():
    rows = _job()
    status, body = dj.build("build-job", {"variant": 9}, wait=True, build_fn=lambda *a: rows[0])
    assert status == 400 and body["variants"] == 3
    status, body = dj.build("nope", {"variant": 1}, wait=True)
    assert status == 404
    dj._STORE.clear()


# ------------------------------------------------------------------ problem 5: a recipe step names its feature
def test_a_recipe_step_carries_the_feature_id_of_the_tree_node(monkeypatch):
    """A `recipe_step` row has the same id as its node in the built feature tree, so the Studio can highlight it."""
    import design_feed
    import design_ladder

    def fake_design(message, ctx, provider=None, **kw):
        return {"ok": True, "rung": "features", "read_by": "fixture", "cad": {
            "code": "", "fidelity": "features", "feature_tree": [
                {"id": "f1", "type": "sketch", "name": "Sketch on XY"},
                {"id": "f2", "type": "push", "name": "Extrude 10 mm"}]}}

    monkeypatch.setattr(design_ladder, "design", fake_design)
    read_out = flow.read("bracket 120 x 80 x 6 mm aluminium, CNC", None)
    basis = flow.design_basis(read_out, {}, {}, {})
    feed = design_feed.Feed()
    row = _preview({"name": "Shape 1", "idea": ""}, basis, 0)
    built = flow.build_variant(row, basis, read_out, "bracket 120 x 80 x 6 mm", recipe_fn=lambda *a: None,
                               feed=feed)
    assert built["built"] is True
    steps = [r for r in feed.after(0) if r["kind"] == "recipe_step"]
    assert [r["title"] for r in steps] == ["Sketch on XY", "Extrude 10 mm"]
    assert [r.get("feature_id") for r in steps] == ["f1", "f2"]


# ------------------------------------------------------------------ Stop keeps what is made
def test_stop_keeps_the_previews_already_made(monkeypatch):
    import design_feed
    monkeypatch.setenv("IDRIS_FEED_HEARTBEAT_S", "0")
    read_out = flow.read("bracket 120 x 80 x 6 mm aluminium, CNC", None)
    basis = flow.design_basis(read_out, {}, {}, {})
    feed = design_feed.Feed()
    made = []

    def one_at_a_time(concept, b, index):
        made.append(index)
        feed.stop()                    # the engineer presses Stop after the first preview
        return _preview(concept, b, index)

    res = flow.run("bracket 120 x 80 x 6 mm aluminium, CNC", searcher=_rows, lister=_concepts(5),
                   preview_fn=one_at_a_time, feed=feed, heartbeat=False)
    assert res.get("stopped") is True
    assert 0 < len(res["variants"]) <= 5
    assert any(r["title"] == "Stopped by the engineer" for r in res["activity"])


def test_the_stop_route_sets_the_flag_and_the_status_says_so():
    dj._STORE.clear()
    dj.feed_for("stop-job")
    status, body = dj.stop("stop-job")
    assert status == 200 and body["stopped"] is True
    assert dj.status("stop-job")["stopped"] is True
    assert dj.events_after("stop-job", 0)[1]["events"][-1]["title"] == "Stop requested"
    assert dj.stop("nope")[0] == 404
    dj._STORE.clear()
