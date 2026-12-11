"""S1 and S2 of 11 Dec 2026: a recipe's numbers need a source, and DFM/strength are read from the job.

S1 (B.4): every size in the steps must be a contract number, an `assumed` row, or arithmetic the recipe writes in
`derived`; a recipe with an orphan number is refused before a build. An `assumed` row that is not a contract row is
refused with a message, never skipped.

S2: the answer's DFM and strength sentence comes from the job's own status, not from a constant.

No AI and no worker: the read is a locked contract, the writer is a function, and the build is the payload
`measure.mjs` returns.
"""
from __future__ import annotations

import design_gate
import design_pipeline
import read_contract
import recipe_numbers


def cyl(d, kind, center=(0, 0, 0), axis="z", length=20):
    return {"diameter": d, "kind": kind, "center": list(center), "axis": axis, "length": length,
            "radius": d / 2}


def box(bounds, holes=()):
    ext = [bounds[1][i] - bounds[0][i] for i in range(3)]
    return {"bounds": bounds, "cylinders": list(holes), "removed": [], "planes": [], "angles": [],
            "volume": ext[0] * ext[1] * ext[2]}


def braket_contract():
    got = read_contract.build("bikin braket", [{"id": "s1", "kind": "shape", "quote": "braket",
                                                "value": "bracket"}])
    assert got["state"] == "locked", got.get("errors")
    return got


def plate_recipe(assumed=None, derived=None, h=40):
    return {"approach": "a plate with four bolt holes", "material": "steel",
            "steps": [
                {"id": "s1", "type": "sketch", "satisfies": ["s1"], "p": {"shape": "rect", "w": 60, "h": h}},
                {"id": "s2", "type": "extrude", "satisfies": ["s1"], "p": {"depth": 5}},
                {"id": "s3", "type": "hole", "satisfies": ["s1"], "p": {"d": 6, "at": [10, 10]}},
                {"id": "s4", "type": "hole", "satisfies": ["s1"], "p": {"d": 6, "at": [50, 10]}},
            ],
            "assumed": assumed if assumed is not None else [], "derived": derived or []}


ASSUMED = [
    {"id": "a1", "kind": "dimension", "quote_or_name": "panjang", "value": 60, "unit": "mm",
     "why": "chosen", "source": "proportion of a bracket"},
    {"id": "a2", "kind": "dimension", "quote_or_name": "lebar", "value": 40, "unit": "mm",
     "why": "chosen", "source": "proportion of a bracket"},
    {"id": "a3", "kind": "dimension", "quote_or_name": "tebal", "value": 5, "unit": "mm",
     "why": "chosen", "source": "plate thickness for a bracket"},
    {"id": "a4", "kind": "feature", "quote_or_name": "lubang baut", "value": 6, "unit": "mm",
     "why": "M6 clearance", "source": "ISO 273"},
]


def run(brief, recipe, measured, rounds=2):
    """One brief through the real pipeline, with a locked contract, a written recipe and a stub measurement."""
    calls = {"build": 0}

    def build(steps, sections, render):
        calls["build"] += 1
        return measured

    out = design_pipeline.run(brief, contract=braket_contract(), ask_recipe=lambda payload: recipe,
                              build=build, capabilities=["sketch", "extrude", "hole"], rounds=rounds)
    return out, calls


MEASURED = box([[0, 0, 0], [60, 40, 5]], [cyl(6, "hole", (10, 10, 2.5), "z", 5),
                                           cyl(6, "hole", (50, 10, 2.5), "z", 5)])


# ---------------------------------------------------------------- S1
def test_s1_a_recipe_with_no_assumed_rows_is_refused_before_a_build():
    out, calls = run("bikin braket", plate_recipe(), MEASURED)
    assert out["state"] == "not_finished"
    assert calls["build"] == 0, "a recipe with a number nobody can source must not be built"
    why = out["result"]["items"][0]["quote"]
    assert "60" in why and "sketch w" in why


def test_s1_a_recipe_with_complete_assumed_rows_is_done_and_measured():
    out, calls = run("bikin braket", plate_recipe(ASSUMED), MEASURED, rounds=1)
    assert calls["build"] == 1
    assert out["state"] == "done", [r for r in out["result"]["items"] if r["state"] != "pass"]
    assumed = [r for r in out["result"]["items"] if r.get("label") == "assumed"]
    assert len(assumed) >= 4
    assert all(r["state"] == "pass" for r in assumed), assumed
    assert all(r.get("observed_display") for r in assumed)


def test_s1_one_orphan_number_is_named_and_refuses_the_recipe():
    out, calls = run("bikin braket", plate_recipe(ASSUMED, h=41), MEASURED)
    assert calls["build"] == 0
    why = out["result"]["items"][0]["quote"]
    assert "41" in why and "sketch h" in why


def test_s1_an_assumed_row_of_the_old_shape_is_refused_not_skipped():
    old = [{"field": "panjang", "value": 60, "why": "chosen", "source": "proportion"}]
    out, calls = run("bikin braket", plate_recipe(old), MEASURED)
    assert calls["build"] == 0
    why = out["result"]["items"][0]["quote"]
    assert "kind" in why and "quote_or_name" in why


def test_s1_a_number_explained_in_derived_is_accepted():
    recipe = {"steps": [{"id": "s1", "type": "pattern", "satisfies": ["s1"],
                         "p": {"kind": "bolt_circle", "count": 4, "d": 6, "inset": 7}}],
              "assumed": [dict(ASSUMED[3], value=6)],
              "derived": [{"value": 7, "why": "posisi lubang = inset 7 dari tepi"}]}
    orphans = recipe_numbers.orphans(recipe, braket_contract())
    assert [o["number"] for o in orphans] == [4], orphans
    recipe["assumed"].append({"id": "a9", "kind": "count", "quote_or_name": "jumlah lubang", "value": 4,
                              "unit": "pcs", "why": "four bolt holes", "source": "bracket corner pattern"})
    assert recipe_numbers.orphans(recipe, braket_contract()) == []


def test_s1_a_contract_number_covers_the_step_that_uses_it():
    got = read_contract.build("A plate 60 x 40 x 5 mm, four M6 holes.", [
        {"id": "d1", "kind": "dimension", "quote": "60 x 40 x 5 mm", "value": 60, "unit": "mm"},
        {"id": "d2", "kind": "dimension", "quote": "60 x 40 x 5 mm", "value": 40, "unit": "mm"},
        {"id": "d3", "kind": "dimension", "quote": "60 x 40 x 5 mm", "value": 5, "unit": "mm"},
        {"id": "f1", "kind": "feature", "quote": "four M6 holes", "value": 6, "unit": "mm"}])
    assert got["state"] == "locked", got.get("errors")
    recipe = {"steps": [{"id": "s1", "type": "sketch", "p": {"shape": "rect", "w": 60, "h": 40}},
                        {"id": "s2", "type": "extrude", "p": {"depth": 5}}]}
    assert recipe_numbers.orphans(recipe, got) == []


# ---------------------------------------------------------------- S2
def _done_out(dfm="pass", fea="not_checked", why=None):
    return {"state": "done", "rounds": 1, "dfm_status": dfm, "fea_status": fea,
            "result": {"status_why": why or {}, "items": [
                {"id": "d1", "kind": "dimension", "quote": "60 mm", "label": "given", "state": "pass",
                 "observed_display": "60 mm"}]}}


def test_s2_a_dfm_that_ran_is_not_printed_as_not_checked():
    text = design_gate._answer(_done_out(dfm="pass", fea="pass"), "Design a plate 60 mm.")
    assert "All contract items pass" in text
    assert "DFM: ran, pass" in text and "Strength: ran, pass" in text
    assert "DFM: not checked" not in text


def test_s2_a_check_that_did_not_run_says_so_with_its_reason():
    text = design_gate._answer(_done_out(dfm="not_checked", fea="needs_input",
                                         why={"fea_status": "no load case was given"}),
                               "Design a plate 60 mm.")
    assert "DFM: not checked" in text
    assert "Strength: not run: needs input (no load case was given)" in text


def test_s2_the_indonesian_answer_reads_the_same_status():
    text = design_gate._answer(_done_out(dfm="pass"), "bikin plat 60 mm")
    assert "Semua item kontrak lolos" in text
    assert "DFM: jalan, lolos" in text and "Kekuatan: belum dicek" in text
