"""Part 1 and 2 of the 5 Dec 2026 enclosure test: the brief is checked before a recipe is valid.

Evidence (commit `2e7aa0a`): the brief asked for one Ø15 hole at (20, 25) and four mounting holes at the corners.
The recipe had two Ø15 holes at (±20, 0) and no corner hole, and was still reported as valid and exportable, because
nothing compared it with the brief. The material was written "AlMgSi 1 F31" and came back as no material at all.

These tests hold the replacement: `brief_contract` builds the contract from the brief's own words, deterministically,
and `brief_contract.compare` names every feature that does not match. Since Part 1 of 5 Dec 2026 a mismatch is a red
check in the work loop (rules 4 and 11: IDRIS fixes the part itself, it does not ask), so no path here turns a
mismatch into `needs_input`; a recipe that still does not match ends `not_finished`/`unverified`. `materials.py` now knows the AlMgSi designations with the standard that names them
(EN 573-3, EN 515), and a material nobody can name is still kept as written, never replaced by a default.

Rules: 3 (every number labelled), 5 (the part is the features the engineer asked for), 10 (a preview is not a
result) of `specs/aturan-desain-idris.md`.
"""
import brief_contract
import design_flow as flow
import design_ladder
import feature_recipe
import materials

BRIEF = ("Design an enclosure 120 x 80 x 60 mm in AlMgSi 1 F31, one Ø15 hole at (20, 25) and four mounting "
         "holes at the corners.")
NUMBERS = {"parameters": [{"k": "length_mm", "value": 120.0, "unit": "mm", "label": "given"},
                          {"k": "width_mm", "value": 80.0, "unit": "mm", "label": "given"},
                          {"k": "height_mm", "value": 60.0, "unit": "mm", "label": "given"}]}


def _steps(holes):
    return feature_recipe.plate_steps({"length_mm": 120, "width_mm": 80, "thickness_mm": 60}, holes)


BAD = _steps([{"d_mm": 15, "x_mm": 20, "y_mm": 0}, {"d_mm": 15, "x_mm": -20, "y_mm": 0}])
GOOD = _steps([{"d_mm": 15, "x_mm": 20, "y_mm": 25},
               {"d_mm": 5.5, "x_mm": -56, "y_mm": -36}, {"d_mm": 5.5, "x_mm": 56, "y_mm": -36},
               {"d_mm": 5.5, "x_mm": -56, "y_mm": 36}, {"d_mm": 5.5, "x_mm": 56, "y_mm": 36}])


# ------------------------------------------------------------------ Part 2: the material is read as written
def test_almgsi1_f31_is_recognized_as_its_standard_equivalent_with_a_source():
    got = materials.resolve("AlMgSi 1 F31")
    assert got["known"] is True and got["family"] == "aluminium"
    assert "EN AW-6082 T6" in got["grade"]
    assert "EN 573-3" in got["standard"] and got["source"]
    assert materials.resolve("3.2315")["grade"] == got["grade"], "the EN 10027-2 number names the same alloy"


def test_the_enclosure_brief_reads_its_material_with_the_given_label():
    read_out = flow.read(BRIEF, None)
    assert read_out["material"] == "aluminium"
    assert read_out["material_label"] == "given"
    assert "6082" in read_out["material_grade"]
    assert read_out["material_standard"] and read_out["material_source"]
    assert read_out["material_text"] is None


def test_a_preposition_is_not_read_as_a_material():
    """"at 96 mm from the inlet" is a position, not a material: reading "the" as an unknown grade made every nozzle
    recipe a material mismatch, so the work loop could never be green."""
    text = "nozzle, throat diameter 22 mm at 96 mm from the inlet, wall thickness 3 mm, overall length 180 mm"
    assert brief_contract.material_of(text) is None
    assert brief_contract.from_brief(text)["material"] is None


def test_a_material_nobody_can_name_stays_unnamed_and_keeps_the_words():
    read_out = flow.read("housing 120 x 80 x 60 mm from Unobtainium X9", None)
    assert read_out["material"] is None
    assert "Unobtainium" in (read_out["material_text"] or "")
    assert read_out["material_label"] is None


# ------------------------------------------------------------------ Part 1: the brief's contract
def test_the_contract_holds_the_holes_the_brief_states_and_nothing_else():
    contract = brief_contract.from_brief(BRIEF, NUMBERS)
    assert contract["material"]["known"] and contract["material"]["label"] == "given"
    assert contract["holes"] == [{"kind": "hole", "count": 1, "d_mm": 15.0, "quote": "Ø15 hole",
                                  "x_mm": 20.0, "y_mm": 25.0}]
    assert contract["patterns"] == [{"kind": "corner", "count": 4, "d_mm": None,
                                     "quote": "four mounting holes at the corners."}]
    assert [d["k"] for d in contract["dimensions"]] == ["length_mm", "width_mm", "height_mm"]


def test_a_recipe_with_the_wrong_holes_is_a_mismatch():
    import brief_contract
    contract = brief_contract.from_brief(BRIEF, NUMBERS)
    verdict = brief_contract.compare(contract, BAD, material="aluminium")
    assert verdict["status"] == "mismatch"
    whats = {m["what"] for m in verdict["mismatches"]}
    assert {"hole position", "hole pattern", "hole count"} <= whats
    assert verdict["counts"] == {"expected": 5, "found": 2}
    assert all(m["why"] for m in verdict["mismatches"]), "every mismatch says what is wrong"


def test_a_recipe_with_the_stated_holes_and_corners_passes():
    import brief_contract
    contract = brief_contract.from_brief(BRIEF, NUMBERS)
    verdict = brief_contract.compare(contract, GOOD, material="aluminium")
    assert verdict["status"] == "ok", verdict["mismatches"]
    assert verdict["checked"]["pattern"] == "ok" and verdict["checked"]["hole_count"] == "ok"


def test_the_indonesian_words_are_read_the_same_way():
    import brief_contract
    contract = brief_contract.from_brief(
        "Braket 100 x 60 x 5 mm aluminium, satu lubang Ø10 di (10, 10) dan empat lubang pengikat di sudut")
    assert contract["patterns"][0]["count"] == 4
    assert contract["holes"][0]["d_mm"] == 10.0 and contract["holes"][0]["x_mm"] == 10.0


def test_a_material_the_brief_names_but_idris_cannot_name_is_a_mismatch():
    import brief_contract
    contract = brief_contract.from_brief("housing from Unobtainium X9, 120 x 80 x 60 mm", NUMBERS)
    verdict = brief_contract.compare(contract, _steps([]), material=None)
    assert verdict["status"] == "mismatch"
    assert verdict["mismatches"][0]["what"] == "material"


def test_a_pocket_and_a_fillet_the_brief_names_must_be_in_the_recipe():
    import brief_contract
    contract = brief_contract.from_brief("plate 120 x 80 x 6 mm aluminium with a pocket and a 3 mm fillet",
                                         NUMBERS)
    verdict = brief_contract.compare(contract, _steps([]), material="aluminium")
    whats = {m["what"] for m in verdict["mismatches"]}
    assert "pocket" in whats and "fillet" in whats


def test_a_brief_that_states_no_feature_is_not_stated_not_a_pass():
    import brief_contract
    verdict = brief_contract.compare(brief_contract.from_brief("plate 120 x 80 x 6 mm", NUMBERS),
                                     _steps([]), material=None)
    assert verdict["status"] == "not_stated"


# ------------------------------------------------------------------ the ladder: mismatch stops the job
def _spec():
    return {"name": "Enclosure", "material": "AlMgSi1 F31", "process": "cnc",
            "numbers": [{"k": "length_mm", "value": 120, "source": "you"},
                        {"k": "width_mm", "value": 80, "source": "you"},
                        {"k": "height_mm", "value": 60, "source": "you"}],
            "holes": [{"d_mm": 15, "x_mm": 20, "y_mm": 25},
                      {"d_mm": 5.5, "x_mm": 56, "y_mm": 36}, {"d_mm": 5.5, "x_mm": 56, "y_mm": -36}]}


def test_the_ladder_does_not_call_a_mismatched_recipe_valid_or_exportable():
    out = design_ladder.design(BRIEF, {"part_spec": _spec()}, recipe_fn=lambda s, n, c: {"title": "Enclosure",
                                                                                        "steps": BAD})
    assert out["rung"] == "features", "the recipe builds; it is the wrong part, not a build failure"
    assert out["ok"] is False
    assert out["recipe_status"] == "mismatch" and out["recipe_validated"] is False
    assert out["cad"]["recipe_status"] == "mismatch"
    assert out["contract"]["status"] == "mismatch"
    assert any(q["k"] == "recipe_mismatch" for q in out["questions"])
    assert "not validated" in out["answer"]


def test_the_ladder_keeps_a_matching_recipe_valid():
    out = design_ladder.design(BRIEF, {"part_spec": _spec()}, recipe_fn=lambda s, n, c: {"title": "Enclosure",
                                                                                        "steps": GOOD})
    assert out["ok"] is True and out["recipe_validated"] is True
    assert out["cad"]["recipe_status"] == "validated"


def test_a_repair_instruction_is_not_read_as_a_feature_of_the_brief():
    """The repair round appends the visual findings to the message ("a fillet is missing"). Those are instructions
    to the writer, not features the engineer asked for: reading them as features made a correct recipe look wrong."""
    spec = {"name": "Bracket", "material": "aluminium", "process": "cnc",
            "numbers": [{"k": "length_mm", "value": 120, "source": "you"},
                        {"k": "width_mm", "value": 80, "source": "you"},
                        {"k": "thickness_mm", "value": 6, "source": "you"}]}
    rec = feature_recipe.template_for("prismatic", {"length_mm": 120, "width_mm": 80, "thickness_mm": 6})
    msg = ("bracket 120 x 80 x 6 mm aluminium, CNC\n\nVariant 1: plate\n"
           "Fix these concrete defects found in the visual check: fillet missing on the loaded corner")
    out = design_ladder.design(msg, {"part_spec": spec}, recipe_fn=lambda s, n, c: rec)
    assert out["brief_contract"]["fillets"] == [], "the visual finding became a brief feature"
    assert out["ok"] is True and out["recipe_validated"] is True


def test_a_mismatched_recipe_is_never_done_and_never_needs_input():
    """Rules 4 and 11 (Arya, 2 Dec): IDRIS does not ask, it fixes the part itself in the work loop. So a mismatch
    may leave the job unfinished - never at a question the engineer has to answer."""
    out = design_ladder.design(BRIEF, {"part_spec": _spec()}, recipe_fn=lambda s, n, c: {"title": "Enclosure",
                                                                                        "steps": BAD})
    row = {"variant": 1, "built": False, "ok": False, "recipe_validated": False,
           "contract": out["contract"], "preview": {"state": "ok"}, "cad": None, "error": "mismatch"}
    status, reason = flow.job_state({"variants": [row], "questions": out["questions"]})
    assert status != "needs_input", "a mismatch still parks the job at a question"
    assert status == "failed", status
    assert "does not match the brief" in reason and "corner" in reason
    assert out["recipe_validated"] is False and out["ok"] is False
