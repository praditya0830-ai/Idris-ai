"""S3-1 of 15 Dec 2026: deterministic sanity judge (cad_worker/sanity.mjs)."""
from __future__ import annotations

import hashlib
import json
import pathlib

import pytest

import design_pipeline
import read_contract
import sanity_bridge
from physics import catalog

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANITY = ROOT / "cad_worker" / "sanity.mjs"
HASH = ROOT / "cad_worker" / "sanity.sha256"


def recipe(**kw):
    base = {"steps": [
        {"id": 1, "type": "sketch", "p": {"shape": "rect", "w": 100, "h": 60}},
        {"id": 2, "type": "push", "p": {"depth": 10}},
    ]}
    base.update(kw)
    return base


def pre(r, **opts):
    return {x["id"]: x for x in sanity_bridge.rows("pre", recipe=r, **opts)}


def test_recorded_hash_is_the_hash_of_the_shipped_sanity_module():
    assert HASH.is_file()
    assert HASH.read_text(encoding="utf-8").strip() == hashlib.sha256(SANITY.read_bytes()).hexdigest()


def test_feature_larger_than_parent_is_conflict_before_the_kernel():
    r = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "hole", "p": {"d": 200, "at": [50, 30], "thru": True}}])
    row = pre(r)["sanity:feature_parent"]
    assert row["state"] == "conflict"
    assert row["measured"] == 200 and row["limit"] == 60
    assert row["kind"] == "sanity" and row["repairable_by"] == "brain"
    assert row["suggestion_hint"] and not any(ch.isdigit() for ch in row["suggestion_hint"])


def test_hole_edge_zero_or_negative_is_conflict_and_below_standard_is_warning():
    edge_bad = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "hole", "p": {"d": 10, "at": [4, 30]}}])
    row = pre(edge_bad)["sanity:hole_edge"]
    assert row["state"] == "conflict" and row["measured"] <= 0
    assert row["origin"] == "standard:EN 1993-1-8" and "EN 1993-1-8" in row["source"]
    edge_warn = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "hole", "p": {"d": 10, "at": [11, 30]}}])
    row2 = pre(edge_warn)["sanity:hole_edge"]
    assert row2["state"] == "warning"
    assert row2["measured"] == 6.0 and row2["limit"] == 12.0


def test_pocket_through_and_negative_wall_are_conflict():
    through = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "cut", "p": {"depth": 10}}])
    assert pre(through)["sanity:pocket_through"]["state"] == "conflict"
    neg = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "wall", "p": {"t": -2}}])
    row = pre(neg)["sanity:wall_positive"]
    assert row["state"] == "conflict" and row["measured"] == -2
    zero = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "wall", "p": {"t": 0}}])
    assert pre(zero)["sanity:wall_positive"]["state"] == "conflict"


def test_body_count_after_build_flags_multiple_bodies():
    mp = sanity_bridge.rows("post", recipe=recipe(), measured={"solids": [{"volume": 1}, {"volume": 2}],
                                                                 "volume": 3, "bounds": [[0, 0, 0], [100, 60, 10]],
                                                                 "cylinders": [], "removed": []})
    rows = {x["id"]: x for x in mp}
    assert rows["sanity:body_count"]["state"] == "conflict"
    assert rows["sanity:body_count"]["measured"] == 2 and rows["sanity:body_count"]["limit"] == 1


def test_catalog_6209_and_housing_bore_cross_check():
    got = catalog.bearings(40, 50)
    b = [x for x in got if x["designation"] == "6209"]
    assert b and (b[0]["d"], b[0]["D"], b[0]["B"]) == (45, 85, 19) and b[0]["source"]
    r = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "hole", "p": {"d": 47, "at": [50, 30], "thru": True}}])
    rows = pre(r, brief="bearing housing for bearing 6209")
    assert rows["sanity:catalog_bearing"]["state"] == "pass" and "SKF 6209" in rows["sanity:catalog_bearing"]["source"]
    assert rows["sanity:bearing_bore"]["state"] == "conflict"
    assert rows["sanity:bearing_bore"]["measured"] == 47 and rows["sanity:bearing_bore"]["limit"] == 85
    good = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "hole", "p": {"d": 85, "at": [50, 30], "thru": True}}])
    assert pre(good, brief="bearing housing for bearing 6209")["sanity:bearing_bore"]["state"] == "pass"


def test_unknown_bearing_is_warning_and_gear_uses_mz_and_mz2():
    rows = pre(recipe(), brief="housing for bearing 6999")
    assert rows["sanity:catalog_bearing"]["state"] == "warning"
    g = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "gear", "p": {"m": 2, "z": 30}}])
    grow = pre(g, brief="spur gear module 2 z 30")["sanity:gear_tip"]
    assert grow["state"] == "pass" and grow["measured"] == 60 and grow["limit"] == 64
    bad = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "gear", "p": {"m": 2, "z": 30, "od": 70}}])
    assert pre(bad, brief="spur gear module 2 z 30")["sanity:gear_tip"]["state"] == "conflict"


def test_unmeasurable_check_is_not_checked_with_a_reason():
    rows = pre({"steps": []})
    assert rows["sanity:hole_edge"]["state"] == "not_checked" and rows["sanity:hole_edge"]["reason"]


def test_pre_build_sanity_conflict_stops_before_the_build(monkeypatch):
    brief = (ROOT / "tests" / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
    ans = json.loads((ROOT / "tests" / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]
    c = read_contract.build(brief, ans["items"], ans["ignored"])
    sat = [i["id"] for i in c["items"] if i.get("kind") not in ("name", "standard")]
    rec = {"approach": "x", "material": "steel", "process": "cnc", "steps": [
        {"id": "s1", "type": "sketch", "satisfies": sat, "p": {"shape": "rect", "w": 100, "h": 60}},
        {"id": "s2", "type": "push", "satisfies": sat, "p": {"depth": 10}},
        {"id": "s3", "type": "hole", "satisfies": sat, "p": {"d": 200, "at": [50, 30], "thru": True}}]}
    monkeypatch.setattr(design_pipeline, "default_build", lambda *a, **k: (_ for _ in ()).throw(AssertionError("build called")))
    monkeypatch.setattr("recipe_numbers.orphans", lambda *a, **k: [])

    def boom(*a, **k):
        raise AssertionError("build called")
    out = design_pipeline.run(brief, ask_read=lambda s, u: json.dumps(ans), ask_recipe=lambda p: rec, build=boom, rounds=1)
    assert out["state"] == "conflict", out.get("error")
    assert any(r["id"] == "sanity:feature_parent" and r["state"] == "conflict" for r in out["result"]["items"])
