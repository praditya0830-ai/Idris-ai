"""Bagian 4: three views, one vision check, at most one repair round — and never a claim without the pictures."""
import design_check
import design_feed
import design_flow as flow


# The three views the worker actually renders (`GET /capabilities` on cad_worker/): iso, top, front. The fixtures used
# `side` until PR #79 asked for the worker's own views; a `side` render could never satisfy the check (rule 11).
def _views(n=3):
    out = []
    for i, view in enumerate(("iso", "top", "front")[:n]):
        out.append({"view": view, "mime": "image/png", "data": f"ZmFrZQ{i}"})
    return out


def _finding(*defects):
    return {"state": "running", "ok": not defects, "defects": list(defects), "views": ["iso", "top", "front"],
            "source": "vision check (fixture)"}


def _cad(title="bracket"):
    return {"title": title, "code": "return 1", "feature_tree": [{"name": "Sketch on XY"}], "fidelity": "features"}


# ------------------------------------------------------------------ the views are required
def test_without_three_views_the_check_is_unavailable_and_says_why():
    got = design_check.review(_cad(), "bracket 100 mm", {"name": "A"}, _views(2))
    assert got["state"] == "unavailable" and got["ok"] is None
    assert "front" in got["reason"] and "browser" in got["reason"]      # the view the worker renders and this lacks
    assert got["defects"] == []


def test_the_answer_is_read_into_ok_and_concrete_defects():
    assert design_check.verdict('{"matches_brief": true, "defects": []}')["ok"] is True
    got = design_check.verdict('{"matches_brief": true, "defects": [{"defect": "rib does not meet the wall", '
                               '"where": "iso"}]}')
    assert got["ok"] is False and got["defects"] == ["rib does not meet the wall (iso)"]
    unreadable = design_check.verdict("no json here")
    assert unreadable["ok"] is False and unreadable["state"] == "unreadable"


# ------------------------------------------------------------------ one repair round, never two
def test_a_concrete_defect_triggers_exactly_one_repair_and_rebuild():
    calls = []

    def build(concept):
        calls.append(concept["idea"])
        return {"ok": True, "cad": _cad("repaired"), "rung": "features"}

    got = design_check.check_and_repair(_cad("first"), "bracket 100 mm", {"name": "A", "idea": "plain plate"},
                                       _views(), vision_fn=lambda *a: _finding("hole outside the material"),
                                       build_fn=build)
    assert len(calls) == 1
    assert "hole outside the material" in calls[0]
    assert got["repaired"] is True and got["cad"]["title"] == "repaired"
    assert got["note"].startswith("fixed after visual check:")


def test_a_repair_that_does_not_build_keeps_the_first_variant_and_the_findings():
    got = design_check.check_and_repair(_cad("first"), "bracket", {"name": "A", "idea": ""}, _views(),
                                       vision_fn=lambda *a: _finding("wall is open"),
                                       build_fn=lambda c: {"ok": False, "cad": None})
    assert got["repaired"] is False and got["cad"]["title"] == "first"
    assert "kept" in got["note"] and got["visual_check"]["defects"] == ["wall is open"]


def test_a_clean_part_is_not_rebuilt():
    calls = []
    got = design_check.check_and_repair(_cad(), "bracket", {"name": "A"}, _views(),
                                       vision_fn=lambda *a: _finding(),
                                       build_fn=lambda c: calls.append(c) or {"ok": True, "cad": _cad()})
    assert calls == [] and got["repaired"] is False
    assert "no concrete defect" in got["note"]


def test_a_reviewer_that_only_complains_without_a_defect_changes_nothing():
    calls = []
    vague = {"state": "running", "ok": False, "defects": [], "views": ["iso", "top", "front"]}
    got = design_check.check_and_repair(_cad(), "bracket", {"name": "A"}, _views(), vision_fn=lambda *a: vague,
                                       build_fn=lambda c: calls.append(c))
    assert calls == [] and "nothing was changed" in got["note"]


# ------------------------------------------------------------------ wired into a real build
def test_a_build_records_the_visual_check_and_the_repair_in_the_feed(monkeypatch):
    import feature_recipe

    def plate(spec, numbers, cls, concept):
        return feature_recipe.template_for("prismatic", numbers["flat"])

    read_out = flow.read("bracket 120 x 80 x 6 mm aluminium, CNC", None)
    calc = flow.calculate(read_out)
    basis = flow.design_basis(read_out, {}, calc, flow.concept(read_out))
    feed = design_feed.Feed()
    row = {"variant": 1, "name": "Shape 0", "idea": "plain plate", "concept": {"name": "Shape 0", "idea": ""},
           "spec": flow.variant_spec(basis, read_out, {"name": "Shape 0"}, 0),
           "preview": {"state": "ok", "kind": "template", "svg": "<svg/>", "label": flow.PREVIEW_LABEL},
           "label": flow.PREVIEW_LABEL, "built": False}
    out = flow.build_variant(row, basis, read_out, "bracket 120 x 80 x 6 mm aluminium, CNC",
                             recipe_fn=plate, feed=feed, renders=_views(),
                             vision_fn=lambda *a: _finding("fillet missing on the loaded corner"))
    assert out["built"] is True
    assert out["visual_check"]["state"] == "running"
    assert out["visual_note"].startswith("fixed after visual check:")
    kinds = [r["title"] for r in feed.after(0) if r["kind"] == "check"]
    assert any("Visual check variant 1" in t for t in kinds)
    assert any(t.startswith("Fixed after visual check") for t in kinds)
    assert out["preview"]["state"] == "ok", "the preview is still there"
