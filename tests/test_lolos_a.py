"""The 11 Dec 2026 order (`lolos-sesi-a`): A.1-A.7, B.1-B.4, D, G2-G4, one test per rule.

No AI and no worker: each test drives the code the order names with the payload shape `measure.mjs` returns and the
contract a recorded read produces, so it runs in the same second on CI.
"""
from __future__ import annotations

import json
import pathlib

import contract_assumed
import contract_check
import contract_decision
import design_gate
import keyways
import materials
import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
BRIEFS = ROOT / "fixtures" / "briefs"
READS = ROOT / "fixtures" / "claude_read"


def contract(name: str) -> dict:
    brief = (BRIEFS / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")
    ans = json.loads((READS / f"bughunt-6des-{name}.json").read_text(encoding="utf-8"))["answer"]
    got = read_contract.build(brief, ans["items"], ans["ignored"])
    assert got["state"] == "locked", got.get("errors")
    return got


def cyl(d, kind, center=(0, 0, 0), axis="z", length=20):
    return {"diameter": d, "kind": kind, "center": list(center), "axis": axis, "length": length,
            "radius": d / 2}


def box(bounds, holes=(), removed=()):
    ext = [bounds[1][i] - bounds[0][i] for i in range(3)]
    return {"bounds": bounds, "cylinders": list(holes), "removed": list(removed),
            "planes": [], "angles": [], "volume": ext[0] * ext[1] * ext[2]}


def one(items, brief, measured, recipe=None):
    c = read_contract.build(brief, items)
    assert c["state"] == "locked", c.get("errors")
    return contract_check.check(c, measured, recipe)


# ---------------------------------------------------------------- A.1 / G2
BOX = [{"id": "d1", "kind": "dimension", "quote": "80 x 50 x 30 mm", "value": 80, "unit": "mm"},
       {"id": "d2", "kind": "dimension", "quote": "80 x 50 x 30 mm", "value": 50, "unit": "mm"},
       {"id": "d3", "kind": "dimension", "quote": "80 x 50 x 30 mm", "value": 30, "unit": "mm"}]


def test_a_through_hole_with_no_value_is_still_measured():
    items = BOX + [{"id": "f1", "kind": "feature", "quote": "a Ø15 mm through hole", "value": None,
                    "unit": "mm"}]
    brief = "An enclosure 80 x 50 x 30 mm with a Ø15 mm through hole."
    r = one(items, brief, box([[0, 0, 0], [80, 50, 30]], [cyl(15, "hole", (20, 25, 15), "z", 30)]))
    f1 = [x for x in r["items"] if x["id"] == "f1"][0]
    assert f1["state"] == "pass", f1
    assert f1["check"] == "feature through hole"
    assert r["done"] is True


def test_g2_the_result_does_not_depend_on_claude_filling_the_value():
    brief = "An enclosure 80 x 50 x 30 mm with a Ø15 mm through hole."
    measured = box([[0, 0, 0], [80, 50, 30]], [cyl(15, "hole", (20, 25, 15), "z", 30)])
    def by_id(rows):
        return [x for x in rows if x["id"] == "f1"][0]
    empty = by_id(one(BOX + [{"id": "f1", "kind": "feature", "quote": "a Ø15 mm through hole",
                              "value": None}], brief, measured)["items"])
    filled = by_id(one(BOX + [{"id": "f1", "kind": "feature", "quote": "a Ø15 mm through hole",
                               "value": 15, "unit": "mm"}], brief, measured)["items"])
    assert (empty["state"], empty["check"]) == (filled["state"], filled["check"]) == ("pass", "feature through hole")


def test_a_item_no_checker_can_read_says_so():
    items = [{"id": "f1", "kind": "feature", "quote": "a groove", "value": None}]
    c = read_contract.build("Make a part with a groove.", items)
    assert c["state"] == "locked", c.get("errors")
    assert c["items"][0]["state"] == "not_checked"
    assert "no checker" in c["items"][0]["reason"]
    r = contract_check.check(c, box([[0, 0, 0], [10, 10, 10]]))
    assert r["items"][0]["state"] == "not_checked" and r["done"] is False


# ---------------------------------------------------------------- A.4
def test_a4_a_part_name_is_not_measured_and_does_not_block_done():
    brief = "Design a mechanical enclosure 80 x 50 x 30 mm in steel."
    items = [{"id": "s1", "kind": "shape", "quote": "mechanical enclosure", "value": "mechanical enclosure"},
             {"id": "d1", "kind": "dimension", "quote": "80 x 50 x 30 mm", "value": 80, "unit": "mm"},
             {"id": "d2", "kind": "dimension", "quote": "80 x 50 x 30 mm", "value": 50, "unit": "mm"},
             {"id": "d3", "kind": "dimension", "quote": "80 x 50 x 30 mm", "value": 30, "unit": "mm"}]
    c = read_contract.build(brief, items)
    assert c["items"][0]["kind"] == "name"
    r = contract_check.check(c, box([[0, 0, 0], [80, 50, 30]]), {"material": "steel"})
    named = [x for x in r["items"] if x["kind"] == "name"][0]
    assert named["state"] == "named" and named["counted"] is False
    assert named["display_label"] == "nama part, tidak diukur"
    assert r["done"] is True


# ---------------------------------------------------------------- A.5 / A.6 / A.7
def _recipe(steps, **kw):
    return {"approach": "a plate", "steps": steps, **kw}


def test_a5_a_contract_process_needs_a_recipe_process():
    brief = "Design a plate 60 x 40 x 5 mm, CNC machined, in steel."
    c = read_contract.build(brief, [{"id": "d1", "kind": "dimension", "quote": "60 x 40 x 5 mm", "value": 60,
                                     "unit": "mm"},
                                    {"id": "p1", "kind": "process", "quote": "CNC machined", "value": "CNC"}])
    assert c["state"] == "locked", c.get("errors")
    v = __import__("recipe_from_claude").validate(
        _recipe([{"id": "s1", "type": "sketch", "satisfies": ["d1"], "p": {}}]), c)
    assert v["state"] == "rejected"
    assert "states a process and the recipe states none" in v["why"]


def test_a6_the_material_row_shows_the_mapped_grade():
    brief = "An enclosure in AlMgSi 1 F31, 80 x 50 x 30 mm."
    c = read_contract.build(brief, BOX + [{"id": "m1", "kind": "material", "quote": "AlMgSi 1 F31",
                                           "value": "AlMgSi 1 F31"}])
    assert c["state"] == "locked", c.get("errors")
    r = contract_check.check(c, box([[0, 0, 0], [80, 50, 30]]), {"material": "aluminium"})
    row = [x for x in r["items"] if x["id"] == "m1"][0]
    assert row["state"] == "pass"
    assert "EN AW-6082 T6" in row["observed_display"]
    assert "(resep: aluminium)" in row["observed_display"]
    assert "{" not in row["observed_display"]


def test_a7_a_brief_that_asks_for_a_report_gets_three_lists():
    rows = [
        {"id": "d1", "kind": "dimension", "quote": "80 mm", "label": "given", "state": "pass",
         "observed_display": "80 mm"},
        {"id": "a1", "kind": "dimension", "quote": "wall", "label": "assumed", "state": "pass",
         "observed_display": "2 mm", "assumed_why": "DIN 6885-1: poros 20 mm -> pasak 6 x 6 mm"},
    ]
    out = {"state": "done", "result": {"items": rows}, "rounds": 1, "dfm_status": "not_run",
           "fea_status": "not_run"}
    answer = design_gate._answer(out, "Design a box 80 mm. Report which dimensions were modeled and whether "
                                       "DFM or FEA ran.")
    assert "Dimensions measured on the part" in answer
    assert "Dimensions assumed, with their source" in answer
    assert "DFM:" in answer and "not checked" in answer


# ---------------------------------------------------------------- B.1 / B.3
def test_b1_a_number_in_the_brief_is_given_and_one_that_is_not_is_assumed():
    k1 = contract("k1")
    by_value = {}
    for it in k1["items"]:
        if it.get("value_mm") is not None and it["kind"] in ("dimension", "feature", "shape"):
            by_value.setdefault(round(it["value_mm"], 1), []).append(it)
    # G1: the brief's own 60 and 40 are given, not assumed
    assert all(i["label"] == "given" for v in (60.0, 40.0) for i in by_value.get(v, []))
    # B.1: what the table chose (M8 -> Ø9 clearance) is assumed, with its source
    assumed = [i for i in k1["items"] if i["label"] == "assumed"]
    assert assumed and all(i.get("assumed_why") for i in assumed)


def test_b1_a_keyway_with_no_number_in_the_brief_is_assumed():
    k2 = contract("k2")
    keyway = [i for i in k2["items"] if i.get("kind") != "language"
              and "keyway" in str(i.get("quote") or "").lower()]
    assert keyway and all(i["label"] == "assumed" for i in keyway)


def test_b3_the_keyway_size_comes_from_the_table_for_that_shaft():
    assert keyways.match([12.7, 6.35], 50.8, 2.0)["ok"] is True
    bad = keyways.match([5.0, 5.0], 50.8, 2.0)
    assert bad["ok"] is False and "ANSI B17.1" in bad["why"]
    assert keyways.match([8.0, 7.0], 25.0, None)["ok"] is True


# ---------------------------------------------------------------- B.2 / B.4
def test_b2_the_recipe_choices_become_measured_contract_rows():
    brief = "bikin braket"
    c = read_contract.build(brief, [{"id": "s1", "kind": "shape", "quote": "braket", "value": "bracket"}])
    assert c["state"] == "locked", c.get("errors")
    recipe = _recipe([{"id": "s1", "type": "sketch", "satisfies": ["s1"], "p": {}}], material="steel",
                     assumed=[
                         {"id": "a1", "kind": "dimension", "quote_or_name": "panjang", "value": 60, "unit": "mm",
                          "why": "chosen", "source": "proportion of a bracket"},
                         {"id": "a2", "kind": "dimension", "quote_or_name": "lebar", "value": 40, "unit": "mm",
                          "why": "chosen", "source": "proportion of a bracket"},
                         {"id": "a3", "kind": "dimension", "quote_or_name": "tebal", "value": 5, "unit": "mm",
                          "why": "chosen", "source": "plate thickness for a bracket"},
                         {"id": "a4", "kind": "feature", "quote_or_name": "lubang baut", "value": 6, "unit": "mm",
                          "why": "M6 clearance", "source": "ISO 273"},
                     ])
    merged, rejected = contract_assumed.merge(c, recipe)
    assert not rejected
    added = merged["assumed_rows"]
    assert [i["id"] for i in added] == ["a1", "a2", "a3", "a4"]
    assert all(i.get("assumed_why") for i in added)
    measured = box([[0, 0, 0], [60, 40, 5]],
                   [cyl(6, "hole", (10, 10, 2.5), "z", 5), cyl(6, "hole", (50, 10, 2.5), "z", 5),
                    cyl(6, "hole", (10, 30, 2.5), "z", 5), cyl(6, "hole", (50, 30, 2.5), "z", 5)])
    r = contract_check.check(merged, measured, recipe)
    assert r["done"] is True, [x for x in r["items"] if x["state"] != "pass"]
    assert r["counts"]["pass"] >= 4


# ---------------------------------------------------------------- D.1 / D.2 / D.3
def _conflict_contract():
    brief = "Design a bracket: plate 100x60x5 mm with a Ø200 mm hole in the middle"
    c = read_contract.build(brief, [
        {"id": "d1", "kind": "dimension", "quote": "100x60x5 mm", "value": 100, "unit": "mm"},
        {"id": "d2", "kind": "dimension", "quote": "100x60x5 mm", "value": 60, "unit": "mm"},
        {"id": "f1", "kind": "feature", "quote": "Ø200 mm hole", "value": 200, "unit": "mm"},
    ])
    assert c["state"] == "locked", c.get("errors")
    assert c["conflicts"], "the plate/hole conflict has to be found"
    return c


def test_d1_the_question_carries_both_sides():
    q = design_gate._questions(_conflict_contract())
    assert len(q) == 1
    assert len(q[0]["options"]) == 2
    labels = " ".join(o["label"] for o in q[0]["options"])
    assert "Ø200" in labels and "100x60x5" in labels
    assert {o["side"] for o in q[0]["options"]} == {"hole", "plate"}
    assert q[0]["values"] and all(v.get("quote") for v in q[0]["values"])


def test_d3_a_decision_is_labelled_and_revert_brings_the_conflict_back():
    c = _conflict_contract()
    decided = contract_decision.apply(c, {"side": "plate", "item": "f1", "value": 40, "unit": "mm",
                                          "by": "pilihan engineer"})
    assert decided["conflicts"] == []
    hole = [i for i in decided["items"] if i["id"] == "f1"][0]
    assert hole["changed_from_given"]["from"] == 200
    assert hole["changed_from_given"]["to"] == 40
    assert hole["changed_from_given"]["by"] == "pilihan engineer"
    back = contract_decision.revert(decided)
    assert back["conflicts"], "revert has to put the conflict back"
    hole_back = [i for i in back["items"] if i["id"] == "f1"][0]
    assert hole_back["value"] == 200 and "changed_from_given" not in hole_back


# ---------------------------------------------------------------- G.3 / G.4
def test_g3_the_conflict_answer_names_both_numbers_and_quotes():
    out = {"state": "conflict", "contract": _conflict_contract()}
    text = design_gate._answer(out, "Design a bracket: plate 100x60x5 mm with a Ø200 mm hole in the middle")
    assert "200" in text and "60" in text
    assert "100x60x5" in text and "Ø200 mm hole" in text
    assert not text.rstrip().endswith("cannot both hold:")


def test_g4_all_contract_items_pass_is_said_only_with_what_ran():
    out = {"state": "done", "rounds": 1, "dfm_status": "not_run", "fea_status": "not_run",
           "result": {"items": [{"id": "d1", "kind": "dimension", "quote": "60 mm", "label": "given",
                                 "state": "pass", "observed_display": "60 mm"}]}}
    text = design_gate._answer(out, "Design a plate 60 mm.")
    assert "All contract items pass" in text
    assert "DFM: not checked" in text and "Strength: not checked" in text


def test_a_material_row_without_a_recipe_material_is_not_checked():
    got = materials.resolve("AlMgSi 1 F31")
    row = read_contract._material_row("AlMgSi 1 F31", got)
    r = contract_check.check({"items": [row]}, box([[0, 0, 0], [10, 10, 10]]), None)
    assert r["items"][0]["state"] == "not_checked"
    assert "EN AW-6082" in r["items"][0]["observed_display"]


def test_d2_the_studio_decision_reaches_the_gate(monkeypatch):
    """The Studio sends `decision` with POST /design/job; `run` hands it to the door, which writes it in."""
    import design_job
    seen = {}

    def fake_run_job(brief, **kw):
        seen.update(kw); seen["brief"] = brief
        return {"events": [], "elapsed_s": 0.0}

    monkeypatch.setattr(design_gate, "run_job", fake_run_job)
    decision = {"side": "plate", "item": "f1", "value": 40, "unit": "mm", "by": "pilihan engineer"}
    design_job.run("Design a bracket: plate 100x60x5 mm with a Ø200 mm hole in the middle",
                   job_id="t-d2", decision=decision)
    assert seen["decision"] == decision


def test_d2_the_http_job_reads_the_decision_from_the_body():
    import pathlib
    # 14 Dec 2026: /design/job and /v1/designs share design_job.handle_submit (B1), so the body is read there;
    # test_agent_ext.test_design_job_passes_the_engineers_decision checks the behaviour itself.
    assert "design_job.handle_submit(params)" in pathlib.Path("main.py").read_text()
    src = pathlib.Path("design_job.py").read_text()
    i = src.index('params.get("decision")')
    assert "submit(" in src[i:i + 900] and "decision=dec" in src[i:i + 900]
