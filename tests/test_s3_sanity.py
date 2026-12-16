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
    assert row["state"] == "conflict" and row["measured"] == 4 and row["material_left"] == -1
    assert row["origin"] == "standard:EN 1993-1-8" and "EN 1993-1-8" in row["source"]
    edge_warn = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "hole", "p": {"d": 10, "at": [11, 30]}}])
    row2 = pre(edge_warn)["sanity:hole_edge"]
    assert row2["state"] == "warning"
    assert row2["measured"] == 11.0 and row2["limit"] == 12.0 and row2["material_left"] == 6.0


def test_pocket_through_and_negative_wall_are_conflict():
    through = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "cut", "p": {"depth": 10}}])
    assert pre(through)["sanity:pocket_through"]["state"] == "not_checked"
    pocket = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "pocket", "p": {"depth": 10}}])
    assert pre(pocket, brief="pelat dengan pocket")["sanity:pocket_through"]["state"] == "conflict"
    p6 = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "pocket", "p": {"depth": 6}}])
    assert pre(p6, brief="pelat dengan pocket")["sanity:pocket_through"]["state"] == "pass"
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
    assert rows["sanity:catalog_bearing"]["state"] == "cited" and "SKF 6209" in rows["sanity:catalog_bearing"]["source"]
    assert rows["sanity:bearing_bore"]["state"] == "conflict"
    assert rows["sanity:bearing_bore"]["measured"] == 47 and rows["sanity:bearing_bore"]["limit"] == 85
    good = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "hole", "p": {"d": 85, "at": [50, 30], "thru": True}}])
    assert pre(good, brief="bearing housing for bearing 6209")["sanity:bearing_bore"]["state"] == "pass"


def test_d5_missing_catalog_is_not_checked_not_warning_or_pass():
    import json, subprocess, shutil
    node = shutil.which("node")
    assert node
    payload = {"phase": "pre", "recipe": recipe(steps=recipe()["steps"] + [{"id": 3, "type": "hole", "p": {"d": 47, "at": [50, 30], "thru": True}}]),
               "brief": "bearing housing for bearing 6209", "contract": {}}
    out = json.loads(subprocess.run([node, str(SANITY)], input=json.dumps(payload), capture_output=True, text=True, check=True).stdout)
    rows = {r["id"]: r for r in out}
    assert rows["sanity:catalog_bearing"]["state"] == "not_checked"
    assert rows["sanity:bearing_bore"]["state"] == "not_checked"


def test_unknown_bearing_is_warning_and_gear_uses_mz_and_mz2():
    rows = pre(recipe(), brief="housing for bearing 6999")
    assert rows["sanity:catalog_bearing"]["state"] == "warning"
    g = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "gear", "p": {"m": 2, "z": 30}}])
    grow = pre(g, brief="spur gear module 2 z 30")["sanity:gear_tip"]
    assert grow["state"] == "not_checked" and grow["measured"] is None
    good = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "gear", "p": {"m": 2, "z": 30, "od": 64}}])
    gg = pre(good, brief="spur gear module 2 z 30")["sanity:gear_tip"]
    assert gg["state"] == "pass" and gg["measured"] == 64 and gg["limit"] == 64
    bad = recipe(steps=recipe()["steps"] + [{"id": 3, "type": "gear", "p": {"m": 2, "z": 30, "od": 70}}])
    assert pre(bad, brief="spur gear module 2 z 30")["sanity:gear_tip"]["state"] == "conflict"


def test_unmeasurable_check_is_not_checked_with_a_reason():
    rows = pre({"steps": []})
    assert rows["sanity:hole_edge"]["state"] == "not_checked" and rows["sanity:hole_edge"]["reason"]


def test_pre_build_sanity_conflict_stops_before_the_build(monkeypatch):
    brief = (ROOT / "tests" / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8") + " 200 mm"
    ans = json.loads((ROOT / "tests" / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]
    ans2 = json.loads(json.dumps(ans))
    ans2["items"].append({"id": "d200", "kind": "dimension", "quote": "200 mm", "value": 200, "unit": "mm", "label": "given"})
    c = read_contract.build(brief, ans2["items"], ans2["ignored"])
    sat = [i["id"] for i in c["items"] if i.get("kind") not in ("name", "standard")]
    rec = {"approach": "x", "material": "steel", "process": "cnc", "steps": [
        {"id": "s1", "type": "sketch", "satisfies": sat, "p": {"shape": "rect", "w": 40, "h": 60}},
        {"id": "s2", "type": "push", "satisfies": sat, "p": {"depth": 3}},
        {"id": "s3", "type": "hole", "satisfies": sat, "p": {"d": 200, "at": [20, 30], "thru": True}}]}
    monkeypatch.setattr(design_pipeline, "default_build", lambda *a, **k: (_ for _ in ()).throw(AssertionError("build called")))
    monkeypatch.setattr("recipe_numbers.orphans", lambda *a, **k: [])

    def boom(*a, **k):
        raise AssertionError("build called")
    # C9: a given Ø200 on a given plate is a first-round conflict (engineer-owned inputs).
    out = design_pipeline.run(brief, ask_read=lambda s, u: json.dumps(ans2), ask_recipe=lambda p: rec,
                              build=boom, rounds=2)
    assert out["state"] == "conflict", out.get("error")
    assert any(r["id"] == "sanity:feature_parent" and r["state"] == "conflict" for r in out["result"]["items"])
    assert all(r["repairable_by"] == "engineer" for r in out["result"]["failed"])


def test_c9_brain_owned_pre_violation_gets_a_second_round_without_kernel(monkeypatch):
    brief = (ROOT / "tests" / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
    ans = json.loads((ROOT / "tests" / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]
    c = read_contract.build(brief, ans["items"], ans["ignored"])
    sat = [i["id"] for i in c["items"] if i.get("kind") not in ("name", "standard")]
    # assured hole d given? use an assumed hole (not in contract) outside the plate
    bad = {"approach": "1", "material": "steel", "process": "cnc", "steps": [
        {"id": "s1", "type": "sketch", "satisfies": sat, "p": {"shape": "rect", "w": 40, "h": 60}},
        {"id": "s2", "type": "push", "satisfies": sat, "p": {"depth": 3}},
        {"id": "s3", "type": "hole", "satisfies": sat, "p": {"d": 10, "at": [99, 30], "thru": True}}]}
    good = {"approach": "2", "material": "steel", "process": "cnc", "steps": [
        {"id": "s1", "type": "sketch", "satisfies": sat, "p": {"shape": "rect", "w": 40, "h": 60}},
        {"id": "s2", "type": "push", "satisfies": sat, "p": {"depth": 3}},
        {"id": "s3", "type": "hole", "satisfies": sat, "p": {"d": 9, "at": [20, 30], "thru": True}}]}
    asked = []

    def ask(payload):
        asked.append(payload)
        return bad if len(asked) == 1 else good
    monkeypatch.setattr("recipe_numbers.orphans", lambda *a, **k: [])
    built = []
    out = design_pipeline.run(brief, ask_read=lambda s, u: json.dumps(ans), ask_recipe=ask,
                              build=lambda *a, **k: built.append(1) or __import__("tests.test_one_door", fromlist=["x"]).K1_L, rounds=2)
    assert len(asked) == 2, out.get("error")
    assert any(f.get("state") == "brain_retry" for f in out["feed"])


def _contract(items):
    return {"brief_text": "brief", "items": items}


def _rec(steps):
    return {"steps": [{"id": 1, "type": "sketch", "p": {"shape": "rect", "w": 100, "h": 60}},
                      {"id": 2, "type": "push", "p": {"depth": 10}}] + steps}


def test_c2_repairable_by_follows_colliding_inputs():
    # Ø200 given + plate 60 given -> engineer
    c = _contract([{"id": "a", "value": 200, "provenance": "given"},
                   {"id": "b", "value": 60, "provenance": "given"},
                   {"id": "c", "value": 100, "provenance": "given"}])
    row = pre(_rec([{"id": 3, "type": "hole", "p": {"d": 200, "at": [50, 30]}}]), brief="plate 100x60", contract=c)["sanity:feature_parent"]
    assert row["repairable_by"] == "engineer" and row["inputs"]
    # assumed hole out of given plate -> brain
    c2 = _contract([{"id": "a", "value": 120, "provenance": "assumed"},
                    {"id": "b", "value": 60, "provenance": "given"}])
    row2 = pre(_rec([{"id": 3, "type": "hole", "p": {"d": 120, "at": [50, 30]}}]), contract=c2)["sanity:feature_parent"]
    assert row2["repairable_by"] == "brain"
    # bore Ø47 given + bearing 6209 named in brief -> engineer
    c3 = _contract([{"id": "a", "value": 47, "provenance": "given"}])
    row3 = pre(_rec([{"id": 3, "type": "hole", "p": {"d": 47, "at": [50, 30], "bearing": "6209"}}]),
               brief="housing bearing 6209", contract=c3)["sanity:bearing_bore"]
    assert row3["repairable_by"] == "engineer"


def test_c3_edge_from_centre_and_bearing_bore_not_standard():
    def edge(d, at):
        r = _rec([{"id": 3, "type": "hole", "p": {"d": d, "at": [at, 30]}}])
        return pre(r)["sanity:hole_edge"]
    r13 = edge(10, 13)
    assert r13["state"] == "pass" and r13["measured"] == 13 and r13["limit"] == 12
    r10 = edge(10, 10)
    assert r10["state"] == "warning" and r10["measured"] == 10
    r4 = edge(10, 4)
    assert r4["state"] == "conflict" and r4["material_left"] == -1
    bore = pre(_rec([{"id": 3, "type": "hole", "p": {"d": 10, "at": [50, 30], "bearing": "6209"}}]),
               brief="bearing housing 6209")["sanity:hole_edge"]
    assert not str(bore["origin"]).startswith("standard:EN 1993-1-8")


def test_c4_cut_window_is_not_a_pocket():
    r = _rec([{"id": 3, "type": "cut", "p": {"depth": 10, "from": "top"}}])
    assert pre(r, brief="pelat dengan jendela tembus")["sanity:pocket_through"]["state"] == "not_checked"


def test_c5_bearing_only_in_bearing_context_and_only_seat_bore():
    assert "sanity:catalog_bearing" not in pre(_rec([]), brief="pelat Al 6061 dengan 4 lubang")
    c = _contract([{"id": "a", "value": 47, "provenance": "given"}])
    r = pre(_rec([{"id": 3, "type": "hole", "p": {"d": 47, "at": [50, 30], "bearing": "6209"}}]),
            brief="bearing housing 6209", contract=c)["sanity:bearing_bore"]
    assert r["state"] == "conflict" and r["measured"] == 47 and r["limit"] == 85
    cover = pre(_rec([{"id": 3, "type": "hole", "p": {"d": 50, "at": [50, 30]}}]),
                brief="tutup bearing 6209 dengan lubang poros Ø50")
    assert cover["sanity:bearing_bore"]["state"] == "not_checked"


def test_c6_wall_positive_has_real_measured_value():
    row = pre(_rec([]))["sanity:wall_positive"]
    assert row["state"] == "pass" and row["measured"] in (10, 60, 100) and row["measured"] != 1
    assert row["inputs"] and all(i["value"] is not None for i in row["inputs"])


def test_c7_catalog_is_sent_from_physics_catalog_not_hard_coded():
    import sanity_bridge, pathlib
    src = (pathlib.Path(sanity_bridge.__file__).parent / "cad_worker" / "sanity.mjs").read_text()
    assert "SKF 6209 catalogue table" not in src
    assert "6209" not in src.split("const ISO_CLEARANCE")[0]


def test_c8_keyway_wider_than_shaft_or_too_deep_is_conflict():
    r = {"steps": [{"id": 1, "type": "cyl", "p": {"d": 20, "h": 50}},
                   {"id": 2, "type": "keyway", "p": {"w": 24, "depth": 2}}]}
    rows = pre(r, brief="poros Ø20 dengan keyway 24")
    assert rows["sanity:keyway_width"]["state"] == "conflict"
    deep = {"steps": [{"id": 1, "type": "cyl", "p": {"d": 20, "h": 50}},
                      {"id": 2, "type": "keyway", "p": {"w": 6, "depth": 10}}]}
    assert pre(deep, brief="poros Ø20 keyway")["sanity:keyway_depth"]["state"] == "conflict"
