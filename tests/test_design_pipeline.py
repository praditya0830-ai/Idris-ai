"""Part 3's loop, end to end: a flat plate for the L brief is red, the next recipe is an L, and only then done.

The read and the recipes are injected, so this is deterministic; the build is a function that returns the same
payload `measure.mjs` returns (the instrument is tested on real geometry in `cad_worker/tests/faces.test.mjs`).
"""
from __future__ import annotations

import json
import pathlib

import design_pipeline
import recipe_from_claude as rfc

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]
ENCLOSURE_BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-enclosure.txt").read_text(encoding="utf-8")
ENCLOSURE_ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-enclosure.json").read_text())["answer"]


def fake_read(answer):
    def ask(system, user):
        return json.dumps(answer)
    return ask


def plane(n, area, c=(0, 0, 0)):
    return {"normal": list(n), "area": area, "center": list(c)}


K1_L = {
    "bounds": [[0, 0, 0], [40, 60, 40]],
    "planes": [plane((0, 0, -1), 291, (20, 30, 0)), plane((0, 0, 1), 291, (20, 30, 40)),
               plane((0, -1, 0), 1600, (20, 0, 20)), plane((0, 1, 0), 120, (20, 3, 20)),
               plane((-1, 0, 0), 2400, (0, 30, 20)), plane((1, 0, 0), 120, (40, 1.5, 20)),
               plane((0, 1, 0), 2280, (1.5, 60, 20))],
    "angles": [{"a": 2, "b": 4, "angle_deg": 90}, {"a": 0, "b": 2, "angle_deg": 90}],
    "cylinders": [{"diameter": 9, "kind": "hole", "center": [20, 40, 20], "axis": "z", "length": 40},
                  {"diameter": 9, "kind": "hole", "center": [20, 45, 20], "axis": "z", "length": 40}],
    "removed": [], "png": {"iso": "x", "top": "x", "front": "x", "right": "x"},
}
K1_FLAT = {
    "bounds": [[0, 0, 0], [60, 40, 3]],
    "planes": [plane((0, 0, 1), 2400), plane((0, 0, -1), 2400)],
    "angles": [{"a": 0, "b": 1, "angle_deg": 180}],
    "cylinders": [{"diameter": 9, "kind": "hole", "center": [20, 20, 1.5], "axis": "z", "length": 3}],
    "removed": [], "png": {"iso": "x", "top": "x", "front": "x"},
}


def fastener_ids(ids):
    """The contract item(s) that name a bolt. The recipe puts its clearance holes on those items.

    The recorded k1 read names the M8 as a `dimension` (`d2`), not a `feature`, so the recipe reads the bolt items
    from the contract instead of a hard-coded id: the fixture is the read's answer, and a test may not assume an id
    the answer did not write.
    """
    return [i["id"] for i in ANSWER_ITEMS() if i.get("bolt") and (not ids or i["id"] in ids)]


def a_recipe(ids, round_no=0):
    """A recipe that satisfies the contract; round_no moves one hole so round n is a genuinely different recipe."""
    holes = fastener_ids(ids)
    return {"approach": f"L profile, pushed 40 mm, two clearance holes (round {round_no})",
            "steps": [
                {"id": "s1", "type": "sketch", "satisfies": ids,
                 "p": {"points": [[0, 0], [40, 0], [40, 3], [3, 3], [3, 60], [0, 60]], "closed": True}},
                {"id": "s2", "type": "push", "satisfies": ids, "p": {"depth": 40}},
            ] + ([
                {"id": "s3", "type": "hole", "satisfies": holes,
                 "p": {"d": 9, "at": [20, round(45 + round_no * 0.25, 3)], "thru": True}},
                {"id": "s4", "type": "hole", "satisfies": holes, "p": {"d": 9, "at": [20, 40], "thru": True}},
            ] if holes else []),
            "assumed": []}


class FakeBuild:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def __call__(self, steps, sections=None, render=None):
        self.calls.append(steps)
        if len(self.payloads) > 1:
            return self.payloads.pop(0)
        return self.payloads[0]                 # the last build repeats, so a 12-round test is not a crash test


def test_flat_plate_first_is_red_then_the_l_bracket_is_done():
    geom = [i["id"] for i in ANSWER_ITEMS()]
    build = FakeBuild([K1_FLAT, K1_L])
    seen = []

    def ask_recipe(payload):
        seen.append(payload)
        return a_recipe(geom, payload["round"])

    got = design_pipeline.run(BRIEF, ask_read=fake_read(ANSWER), ask_recipe=ask_recipe, build=build,
                              material="steel", process="cnc", feed=[])
    assert got["state"] == "done", got.get("error")
    assert got["rounds"] == 2
    assert seen[1]["feedback"] and "Round 1 failed" in seen[1]["feedback"]
    assert "contract:" not in seen[1]["feedback"] or "s1" in seen[1]["feedback"]
    assert got["result"]["counts"]["pass"] == got["result"]["counts"]["items"]
    assert got["views"]["state"] == "ok"


def ANSWER_ITEMS():
    import read_contract
    c = read_contract.build(BRIEF, ANSWER["items"], ANSWER["ignored"])
    return rfc.geometric_items(c) if c["state"] == "locked" else []


def test_never_done_when_twelve_rounds_stay_red():
    geom = [i["id"] for i in ANSWER_ITEMS()]
    build = FakeBuild([K1_FLAT] * 13)

    def ask_recipe(payload):
        # a different recipe each round, as rule 11 demands, but the build stays the flat plate
        return a_recipe(geom, payload["round"])

    got = design_pipeline.run(BRIEF, ask_read=fake_read(ANSWER), ask_recipe=ask_recipe, build=build,
                              material="steel", process="cnc", rounds=12)
    assert got["state"] == "not_finished"
    assert got["rounds"] == 12
    assert "s1" in got["remaining"] or "c1" in got["remaining"] or "f1" in got["remaining"]


def test_a_physical_conflict_ends_with_the_conflict_kept_and_no_build():
    build = FakeBuild([K1_L])
    got = design_pipeline.run((ROOT / "fixtures" / "briefs" / "bughunt-6des-k4.txt").read_text(),
                              ask_read=fake_read(json.loads((ROOT / "fixtures" / "claude_read" /
                                                             "bughunt-6des-k4.json").read_text())["answer"]),
                              ask_recipe=lambda p: a_recipe(["d1"]), build=build)
    assert got["state"] == "conflict"
    assert got["conflicts"] and got["rounds"] == 0
    assert build.calls == []
    assert "cannot both hold" in got["error"]


def test_without_claude_there_is_no_design():
    got = design_pipeline.run("A bracket.", ask_read=None, provider=None, build=FakeBuild([]))
    assert got["state"] == "ai_unavailable"
    assert got["contract"] is None


def test_a_missing_feature_takes_the_code_path_and_the_code_is_still_judged():
    geom = [i["id"] for i in ANSWER_ITEMS()]

    def ask_recipe(payload):
        r = a_recipe(geom)
        r["steps"].append({"id": "s9", "type": "sweep", "satisfies": ["s1"], "p": {}})
        return r

    code_answer = {"why": "no sweep in the feature tree",
                   "params": {"leg_h": {"value": 60, "item": "d2"}, "leg_w": {"value": 40, "item": "d3"},
                              "t": {"value": 3, "item": "d1"}},
                   "missing_features": [{"name": "swept profile", "example": "an L with a swept rib"}],
                   "code": "return R.makeBaseBox(params.leg_w, params.leg_h, params.t);",
                   "satisfies": geom}
    build = FakeBuild([K1_L])
    got = design_pipeline.run(BRIEF, ask_read=fake_read(ANSWER), ask_recipe=ask_recipe,
                              ask_code=lambda p: code_answer, build=build, material="steel", process="cnc")
    assert got["state"] == "done", got.get("error")
    assert got["code_path"] is True and "sweep" in (got.get("code_reason") or "")
    assert build.calls and isinstance(build.calls[0], dict) and "code" in build.calls[0]


S1_MEASURED = {
    "bounds": [[0, 0, 0], [120, 80, 60]],
    "planes": [plane((0, 0, 1), 9600, (60, 40, 60)), plane((0, 0, -1), 9600, (60, 40, 0)),
               plane((0, -1, 0), 4800, (60, 0, 30)), plane((0, 1, 0), 4800, (60, 20, 30)),
               plane((-1, 0, 0), 4800, (0, 40, 30)), plane((1, 0, 0), 4800, (120, 40, 30))],
    "angles": [], "cylinders": [{"diameter": 25, "kind": "hole", "center": [60, 20, 30], "axis": "z",
                                 "length": 60}],
    "removed": [],
}


def test_an_item_no_check_can_measure_stops_the_loop_instead_of_burning_rounds():
    # A tooth count has no kernel measurement; the job says so rather than calling the gear done. The exact S1
    # brief names no tooth count, so the case is written on its own brief.
    gear_brief = "A gear with 20 teeth and a bore 25 mm"
    gear_ans = {"items": [
        {"id": "c1", "kind": "count", "quote": "20 teeth", "value": 20, "unit": None, "target": "gear teeth"},
        {"id": "f1", "kind": "feature", "quote": "bore 25 mm", "value": 25, "unit": "mm", "target": "bore"},
    ], "ignored": []}
    ans = __import__("read_contract").build(gear_brief, gear_ans["items"], gear_ans["ignored"])
    assert ans["state"] == "locked", ans.get("errors")
    # S1 of 11 Dec 2026: every size in the steps is a contract number, so this recipe uses the gear's own 25 and
    # 20 rather than the L bracket's 40, 3 and 60.
    gear_recipe = {"approach": "a disc 20 mm tall with a 25 mm bore",
                   "steps": [{"id": "s1", "type": "sketch", "satisfies": ["f1"],
                              "p": {"shape": "circle", "d": 25}},
                             {"id": "s2", "type": "extrude", "satisfies": ["c1"], "p": {"depth": 20}}],
                   "assumed": []}
    got = design_pipeline.run(gear_brief, ask_read=fake_read(gear_ans),
                              ask_recipe=lambda p: gear_recipe,
                              build=FakeBuild([S1_MEASURED]),
                              material="aluminium", process="cnc")
    assert got["state"] == "not_finished"
    assert got["rounds"] == 1
    assert any(str(x).startswith("c1") for x in got["remaining"]) or "no check" in got["error"]
