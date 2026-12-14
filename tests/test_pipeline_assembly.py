"""S1 through the pipeline: an assembly is two judged parts and the worker's assembly check (Bagian 2a).

The exact brief (`tests/fixtures/briefs/bughunt-6des-s1.txt`) asks for a gear wheel **and** a matching housing box
120 × 80 × 60. Before this, an assembly was a separate flow that never went through `contract_check`. Now
`design_pipeline.run` recognises two parts in the locked contract, designs and judges each part on its own items,
checks the sizes the parts share, and asks the worker whether the parts interfere.

The read and the recipes are injected, and the build returns the payload `measure.mjs` returns, as in
`tests/test_design_pipeline.py`; the interference check here is arithmetic on the two parts' bounds, so this test
does not need a kernel. The kernel's own assembly check is exercised in `cad_worker/tests/assembly.test.mjs`, and the
real-kernel end-to-end run is `tests/test_e2e_real_kernel.py`.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib

import design_pipeline

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-s1.txt").read_text(encoding="utf-8")
READ = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-s1.json").read_text(encoding="utf-8"))["answer"]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tdp = _load("tdp_for_assembly", ROOT / "test_design_pipeline.py")

HOUSING = {
    "bounds": [[0, 0, 0], [120, 80, 60]], "volume": 576000,
    "planes": [tdp.plane((0, 0, -1), 9600), tdp.plane((0, 0, 1), 9600)],
    "angles": [{"a": 0, "b": 1, "angle_deg": 180}],
    "cylinders": [], "removed": [], "png": {"iso": "x", "top": "x"},
}
GEAR = {
    "bounds": [[140, 0, 0], [204, 64, 20]], "volume": 19635,
    "planes": [tdp.plane((0, 0, -1), 4096), tdp.plane((0, 0, 1), 4096)],
    "angles": [{"a": 0, "b": 1, "angle_deg": 180}],
    "cylinders": [{"diameter": 64, "kind": "convex", "center": [172, 32, 10], "axis": "z", "length": 20}],
    # Bagian 2 of 9 Dec 2026: the kernel counts the teeth, so the assumed 30-tooth gear is measured, not described
    "gear": {"teeth": 30, "tip_diameter": 64.0, "root_diameter": 55.0},
    "removed": [], "png": {"iso": "x", "top": "x"},
}


def a_recipe(payload):
    """One recipe per part: the housing from its stated box, the gear from its own outline."""
    items = payload["contract"]["items"]
    ids = [str(i["id"]) for i in items]
    words = " ".join(str(i.get("target") or "") for i in items).lower()
    if "housing" in words:
        return {"approach": "a housing box 120 x 80 x 60", "steps": [
            {"id": "s1", "type": "sketch", "satisfies": ids, "p": {"shape": "rect", "w": 120, "h": 80}},
            {"id": "s2", "type": "push", "satisfies": ids, "p": {"depth": 60}}], "assumed": []}
    # S1 of 11 Dec 2026: every size in the steps is a number of this part's contract, so the gear uses the 64 mm tip
    # and the 20 mm face the part's own assumed rows state (not a 50 mm disc the kernel would never measure as 64).
    return {"approach": "a gear wheel Ø64, 20 mm face", "steps": [
        {"id": "s1", "type": "sketch", "satisfies": ids, "p": {"shape": "circle", "d": 64}},
        {"id": "s2", "type": "push", "satisfies": ids, "p": {"depth": 20}}], "assumed": []}


def build(steps, sections=None, render=None):
    """The worker's answer, chosen by the recipe it was given: the housing pushes 60, the gear 10."""
    depth = 0
    for step in steps or []:
        if isinstance(step, dict) and step.get("type") == "push":
            depth = float((step.get("p") or {}).get("depth") or 0)
    return dict(HOUSING if depth >= 60 else GEAR)


def _overlap(a, b):
    """The volume two axis-aligned boxes share. 0 is the answer an assembly needs."""
    (ax0, ay0, az0), (ax1, ay1, az1) = a["bounds"]
    (bx0, by0, bz0), (bx1, by1, bz1) = b["bounds"]
    dx = min(ax1, bx1) - max(ax0, bx0)
    dy = min(ay1, by1) - max(ay0, by0)
    dz = min(az1, bz1) - max(az0, bz0)
    return round(max(0.0, dx) * max(0.0, dy) * max(0.0, dz), 3)


def assembly_check(parts):
    """What `POST /assembly` answers, computed here from the parts' bounds."""
    by_name = {"housing": HOUSING, "gear": GEAR}
    built = [{"name": p["name"], **by_name.get(p["name"], GEAR)} for p in parts]
    clashes = []
    for i in range(len(built)):
        for j in range(i + 1, len(built)):
            vol = _overlap(built[i], built[j])
            if vol > 1e-6:
                clashes.append({"a": built[i]["name"], "b": built[j]["name"], "volume": vol})
    return {"ok": not clashes, "parts": [{k: v for k, v in p.items() if k != "png"} for p in built],
            "failed": [], "clashes": clashes, "gaps": [], "axes": [], "gap_min": {"value": 0.0, "label": "assumed"},
            "reason": None if not clashes else "two parts interfere"}


def test_s1_is_two_parts_and_the_housing_is_measured_at_120x80x60():
    got = design_pipeline.run(BRIEF, ask_read=tdp.fake_read(READ), ask_recipe=a_recipe, build=build,
                              assembly_check=assembly_check, material="steel", process="cnc")
    assert got["assembly"] is True
    assert got["state"] == "done", got.get("error")
    names = [p["name"] for p in got["part_list"]]
    assert names == ["gear", "housing"], names
    housing = got["parts"]["housing"]
    assert housing["measured"]["bounds"] == [[0, 0, 0], [120, 80, 60]]
    dims = {i["id"]: i for i in got["contract"]["items"] if i.get("value_mm") is not None}
    assert sorted(round(i["value_mm"]) for i in dims.values()) == [60, 80, 120]
    # the parts do not interfere, and the check that says so ran on the built parts
    assert got["checks_assembly"]["ok"] is True
    assert got["checks_assembly"]["clashes"] == []
    assert _overlap(HOUSING, GEAR) == 0
    # the exact S1 brief states no shared bore, so no interface is invented
    assert got["interfaces"] == []
    stages = [row.get("stage") for row in got["feed"]]
    assert "part" in stages and "assembly" in stages
    # The housing is measurable end to end: its three sizes are checked as dimensions and its "housing box"
    # item is checked as the bounding box the brief states, so the part is done.
    housing_items = {i["id"]: i for i in got["parts"]["housing"]["result"]["items"]}
    assert housing_items["d1"]["state"] == "pass" and housing_items["d3"]["state"] == "pass"
    assert housing_items["s2"]["state"] == "pass", housing_items["s2"]
    assert got["parts"]["housing"]["state"] == "done"
    # The gear is now measured too: the kernel's tooth count (assumed 30) and the tip circle (assumed O64), so the
    # assembly is `done` on its own items - each part judged only against its own contract.
    gear_items = {i["id"]: i for i in got["parts"]["gear"]["result"]["items"]}
    assert gear_items["s1"]["state"] == "pass", gear_items["s1"]
    assert gear_items["gear-teeth"]["state"] == "pass", gear_items["gear-teeth"]
    assert gear_items["gear-teeth"]["observed"]["teeth"] == 30
    assert got["parts"]["gear"]["state"] == "done"
    assert got["state"] == "done", got.get("error")


def test_a_clashing_assembly_is_reported_and_never_done():
    def always_clash(parts):
        return {"ok": False, "clashes": [{"a": "gear", "b": "housing", "volume": 5000.0}],
                "failed": [], "gaps": [], "axes": [], "reason": "two parts interfere"}

    got = design_pipeline.run(BRIEF, ask_read=tdp.fake_read(READ), ask_recipe=a_recipe, build=build,
                              assembly_check=always_clash, material="steel", process="cnc")
    assert got["state"] != "done"
    assert "interfere" in str(got.get("error")), got.get("error")
    assert "gear" in got["repeated"] and "housing" in got["repeated"]
    repeats = [r for r in got["feed"] if r.get("stage") == "repeat"]
    assert repeats, "a clashing assembly redesigned nothing"
    assert {r["part"] for r in repeats} <= {"gear", "housing"}


def test_an_assembly_whose_check_cannot_run_is_never_done():
    got = design_pipeline.run(BRIEF, ask_read=tdp.fake_read(READ), ask_recipe=a_recipe, build=build,
                              assembly_check=lambda parts: {"ok": False, "clashes": [], "gaps": [], "axes": [],
                                                            "checked": False,
                                                            "reason": "the assembly check could not run (no worker)"})
    assert got["state"] != "done"
    assert "could not run" in str(got.get("error"))


def test_a_single_part_brief_never_takes_the_assembly_path():
    k1 = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
    answer = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text(encoding="utf-8"))["answer"]
    geom = [i["id"] for i in tdp.ANSWER_ITEMS()]
    got = design_pipeline.run(k1, ask_read=tdp.fake_read(answer),
                              ask_recipe=lambda p: tdp.a_recipe(geom, p["round"]),
                              build=tdp.FakeBuild([tdp.K1_L]), material="steel", process="cnc",
                              assembly_check=lambda parts: (_ for _ in ()).throw(AssertionError("assembly ran")))
    assert got["state"] == "done"
    assert got.get("assembly") is None
