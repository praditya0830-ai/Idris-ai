"""J2 of 20 Dec 2026 (Tim solver): POST /v1/judge accepts `measured`, the geometry the Studio
kernel measured on the part it built, in the same shape contract_check reads in the chat path
(bounds, volume, solids, planes, cylinders kind/diameter/center/axis/length, bolt_circles...).

Before J2 the executor contract rows were not_checked ("no bounding box measured") and a correct
recipe could never pass; briefs 81/82/94 only avoided a false pass. With `measured` the wrong
variant fails on its measured numbers and the correct one passes. Without it the route behaves
exactly as before. Client measurements are labelled "measured (Studio kernel)", never `given`.
"""
from __future__ import annotations

import copy
import math

import agent_ext
import design_pipeline


def _holes(n, d, pcd, thick, length=None, size=(110, 110)):
    cyls = []
    for i in range(n):
        a = 2 * math.pi * i / n
        cyls.append({"kind": "hole", "diameter": d, "radius": d / 2,
                     "center": [pcd / 2 * math.cos(a), pcd / 2 * math.sin(a), thick / 2],
                     "axis": "z", "length": thick if length is None else length})
    bounds = [[-size[0] / 2, -size[1] / 2, 0], [size[0] / 2, size[1] / 2, thick]]
    volume = size[0] * size[1] * thick - n * math.pi * (d / 2) ** 2 * (thick if length is None else length)
    return {"bounds": bounds, "volume": volume, "area": 2 * size[0] * size[1],
            "solids": [{"volume": volume, "bounds": bounds}],
            "planes": [{"normal": [0, 0, 1], "area": size[0] * size[1], "center": [0, 0, thick]},
                       {"normal": [0, 0, -1], "area": size[0] * size[1], "center": [0, 0, 0]}],
            "cylinders": cyls, "angles": [], "removed": [],
            "bolt_circles": [{"pcd": pcd, "count": n, "diameter": d}] if pcd else [],
            "hole_counts": [{"diameter": d, "count": n}]}


FLANGE = {"brief_text": "flange diameter 110 mm thickness 8 mm, 8 x M6 holes on PCD 95 mm", "items": [
    {"id": "shape", "kind": "shape", "quote": "flange", "value": "flange", "unit": None,
     "target": "part", "note": ""},
    {"id": "outer_diameter", "kind": "dimension", "quote": "diameter 110 mm", "value": 110,
     "unit": "mm", "target": "flange outer diameter", "note": ""},
    {"id": "thickness", "kind": "dimension", "quote": "thickness 8 mm", "value": 8,
     "unit": "mm", "target": "flange thickness", "note": ""},
    {"id": "hole_count", "kind": "count", "quote": "8 x M6 holes", "value": 8, "unit": None,
     "target": "holes", "note": ""},
    {"id": "hole_size", "kind": "dimension", "quote": "M6", "value": "M6", "unit": None,
     "target": "holes", "note": "bolt size"},
    {"id": "pcd", "kind": "position", "quote": "PCD 95 mm", "value": 95, "unit": "mm",
     "target": "pcd", "note": "bolt circle"}]}


def _flange_measured(n, d, pcd):
    m = _holes(n, d, pcd, 8)
    m["cylinders"].append({"kind": "convex", "diameter": 110, "radius": 55,
                           "center": [0, 0, 4], "axis": "z", "length": 8})
    return m


def _flange_recipe(n, d, pcd):
    # The Studio executor's own recipe shape: satisfies names feature ids, not contract items.
    return {"material": "aluminium", "steps": [
        {"id": "b1:s", "type": "sketch", "satisfies": ["b1"], "p": {"shape": "circle", "d": 110, "at": [0, 0]}},
        {"id": "b1:p", "type": "push", "satisfies": ["b1"], "p": {"depth": 8}},
        {"id": "h1+r1", "type": "pattern", "satisfies": ["h1", "r1"],
         "p": {"d": d, "count": n, "kind": "circle", "pcd": pcd, "at": [0, 0], "thru": True, "depth": 8}}]}


PLATE = {"brief_text": "plate 100 mm x 100 mm thickness 10 mm with a through Ø10 hole", "items": [
    {"id": "l", "kind": "dimension", "quote": "100 mm", "value": 100, "unit": "mm",
     "target": "plate length", "note": ""},
    {"id": "w", "kind": "dimension", "quote": "100 mm", "value": 100, "unit": "mm",
     "target": "plate width", "note": ""},
    {"id": "t", "kind": "dimension", "quote": "thickness 10 mm", "value": 10, "unit": "mm",
     "target": "plate thickness", "note": ""},
    {"id": "f1", "kind": "feature", "quote": "through Ø10 hole", "value": "through hole",
     "unit": None, "target": "hole", "note": ""},
    {"id": "d1", "kind": "dimension", "quote": "Ø10", "value": 10, "unit": "mm",
     "target": "hole diameter", "note": ""}]}


def _plate_recipe(depth, thru):
    return {"material": "aluminium", "steps": [
        {"id": "b1:s", "type": "sketch", "satisfies": ["b1"],
         "p": {"shape": "rect", "w": 100, "h": 100, "at": [-50, -50]}},
        {"id": "b1:p", "type": "push", "satisfies": ["b1"], "p": {"depth": 10}},
        {"id": "h1", "type": "hole", "satisfies": ["h1"],
         "p": {"d": 10, "at": [0, 0], "thru": thru, "depth": depth}}]}


def _judge(contract, recipe, measured=None):
    body = {"contract": copy.deepcopy(contract), "recipe": recipe, "rounds": 1}
    if measured is not None:
        body["measured"] = measured
    code, resp = agent_ext.handle_post("/v1/judge", body)
    assert code == 200, resp
    return resp


def _row(resp, row_id):
    return next(r for r in resp["data"]["items"] if r.get("id") == row_id)


# ---- brief 81: 8 x M6 brief, 6 x Ø8 built -> count and Ø fail on the measured numbers

def test_81_wrong_count_and_diameter_fail_from_measured():
    resp = _judge(FLANGE, _flange_recipe(6, 8, 95), _flange_measured(6, 8, 95))
    assert resp["status"] == "fail"
    count = _row(resp, "hole_count")
    assert count["state"] == "fail" and count["limit"] == 8
    assert count["observed"]["holes"] == 6 and count["observed"]["diameters"] == [8.0]
    assert "6 hole(s) of Ø8" in count["reason"]
    size = _row(resp, "hole_size")
    assert size["state"] == "fail" and size["limit"] == 6.6
    assert size["observed"]["hole_diameters"] == [8.0] and "Ø8" in size["reason"]


def test_81_correct_8x_m6_passes_from_measured():
    resp = _judge(FLANGE, _flange_recipe(8, 6.6, 95), _flange_measured(8, 6.6, 95))
    assert resp["status"] == "pass", resp["data"]["items"]
    assert resp["data"]["state"] == "done"
    assert _row(resp, "hole_count")["state"] == "pass"
    assert _row(resp, "hole_size")["state"] == "pass"


# ---- brief 82: through Ø10 in a 10 plate, blind depth 6 built -> through fails; through passes

def test_82_blind_hole_fails_through_from_measured():
    blind = _holes(1, 10, 0, 10, length=6, size=(100, 100))
    blind["cylinders"][0]["center"] = [0, 0, 7]
    resp = _judge(PLATE, _plate_recipe(6, False), blind)
    assert resp["status"] == "fail"
    row = _row(resp, "f1")
    assert row["state"] == "fail" and "blind" in row["reason"] and "6" in row["reason"]


def test_82_through_hole_passes_from_measured():
    resp = _judge(PLATE, _plate_recipe(10, True), _holes(1, 10, 0, 10, size=(100, 100)))
    assert resp["status"] == "pass", resp["data"]["items"]
    assert _row(resp, "f1")["state"] == "pass"


# ---- brief 94: PCD 95 contract; PCD 90 fails, PCD 95 passes, 6 holes fail the count

def test_94_pcd90_fails_and_pcd95_passes_from_measured():
    bad = _judge(FLANGE, _flange_recipe(8, 6.6, 90), _flange_measured(8, 6.6, 90))
    assert bad["status"] == "fail"
    assert _row(bad, "pcd")["state"] == "fail"
    assert _row(bad, "hole_count")["state"] == "pass"
    good = _judge(FLANGE, _flange_recipe(8, 6.6, 95), _flange_measured(8, 6.6, 95))
    assert good["status"] == "pass" and _row(good, "pcd")["state"] == "pass"
    six = _judge(FLANGE, _flange_recipe(6, 6.6, 95), _flange_measured(6, 6.6, 95))
    assert six["status"] == "fail" and _row(six, "hole_count")["state"] == "fail"


# ---- absent measured: the old path, rows not_checked with their reason, never a pass

def test_without_measured_the_old_path_is_unchanged(monkeypatch):
    # A brain recipe (satisfies contract ids) and a server build that measured nothing:
    # exactly the pre-J2 answer, contract rows not_checked, correct recipe cannot pass.
    monkeypatch.setattr(design_pipeline, "default_build",
                        lambda steps, sections=None, render=None, dfm=None: {"state": "failed",
                                                                             "error": "worker unreachable"})
    recipe = {"material": "aluminium", "steps": [
        {"id": "s1", "type": "sketch", "satisfies": ["shape", "outer_diameter"],
         "p": {"shape": "circle", "d": 110, "at": [0, 0]}},
        {"id": "s2", "type": "push", "satisfies": ["thickness"], "p": {"depth": 8}},
        {"id": "s3", "type": "pattern", "satisfies": ["hole_count", "hole_size", "pcd"],
         "p": {"d": 6.6, "count": 8, "kind": "circle", "pcd": 95, "at": [0, 0], "thru": True, "depth": 8}}],
        "derived": [{"value": 6.6, "why": "ISO 273 medium clearance for M6"}]}
    resp = _judge(FLANGE, recipe)
    assert resp["status"] != "pass"
    assert "measured_source" not in resp["data"]
    rows = [r for r in resp["data"]["items"] if r.get("kind") != "sanity"]
    assert rows and not any(r["state"] == "pass" and r.get("kind") in ("count", "position", "shape")
                            for r in rows)
    assert any(r["state"] == "not_checked" and r.get("reason") for r in rows), rows


# ---- labelling: measured numbers are "measured (Studio kernel)", never `given`

def test_client_measured_is_labelled_never_given():
    resp = _judge(FLANGE, _flange_recipe(8, 6.6, 95), _flange_measured(8, 6.6, 95))
    assert resp["data"]["measured_source"] == "measured (Studio kernel)"
    for r in resp["data"]["items"]:
        assert r.get("measured_source") == "measured (Studio kernel)", r
    # The brief's own numbers keep their provenance; the measured Ø6.6 row is the standard's.
    assert _row(resp, "hole_count")["origin"] == "given"
    assert _row(resp, "hole_size")["origin"].startswith("standard:")
    assert resp["data"]["measured"]["source"] == "measured (Studio kernel)"


def test_client_cannot_inject_a_dfm_verdict_or_state():
    measured = _flange_measured(8, 6.6, 95)
    measured["dfm"] = {"checks": [{"id": "cavity", "status": "pass", "value": 0, "limit": 0}]}
    measured["state"] = "failed"
    measured["png"] = {"iso": "x"}
    resp = _judge(FLANGE, _flange_recipe(8, 6.6, 95), measured)
    assert resp["status"] == "pass"
    assert not any(r.get("kind") == "dfm" for r in resp["data"]["items"])
    assert "dfm" not in (resp["data"].get("measured") or {})


def test_malformed_measured_is_refused_by_name():
    for bad in ("not json", [1, 2], {"bounds": [[0, 0], [1, 1]]}, {"cylinders": "six"},
                {"unrelated": 1}):
        code, resp = agent_ext.handle_post("/v1/judge", {
            "contract": copy.deepcopy(FLANGE), "recipe": _flange_recipe(8, 6.6, 95),
            "rounds": 1, "measured": bad})
        assert code == 400 and resp["status"] == "fail", (bad, resp)
        assert "measured" in resp["data"]["error"]


def test_worker_faces_spelling_is_the_same_shape():
    # The nested worker payload (faces: {...}) goes through contract_check.from_worker, one shape.
    flat = _flange_measured(8, 6.6, 95)
    nested = {"bounds": flat["bounds"], "volume": flat["volume"], "solids": flat["solids"],
              "faces": {"planes": flat["planes"], "cylinders": flat["cylinders"],
                        "angles": [], "removed": [], "bolt_circles": flat["bolt_circles"],
                        "hole_counts": flat["hole_counts"]}}
    resp = _judge(FLANGE, _flange_recipe(8, 6.6, 95), nested)
    assert resp["status"] == "pass", resp["data"]["items"]
