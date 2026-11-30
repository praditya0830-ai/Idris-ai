"""Review item B: material designations, their equivalents, and the source for each.

The engine used to match a handful of plain words and then quietly use a default for anything else. These tests
hold the replacement: each designation resolves to its grade with a named standard, an unknown material stays
unknown with the engineer's words kept, and no other grade's density or yield is used in its place.
"""
import cad_codegen
import design_ladder
import materials as M
from physics import dfm_rules

GOOD = {"title": "Flange", "kind": "functional", "process": "cnc", "material": "aluminium",
        "params": [{"k": "L", "value": 80, "unit": "mm", "label": "length", "source": "user"}],
        "code": "return { body };", "expect": [], "holes": [], "note": ""}
MSG = "flange 80 mm, aluminium, CNC"


# ------------------------------------------------------------------ the designations Arya named
def test_the_designations_resolve_to_their_standard_equivalent():
    pairs = (("X5CrNi18-10", "1.4301", "EN 10027-2"), ("1.4301", "1.4301", "EN 10027-2"),
             ("42CrMo4", "1.7225", "EN 10083-3"), ("1.7225", "1.7225", "EN 10083-3"),
             ("AlMgSi1 F31", "EN AW-6082 T6", "EN 573-3"),
             ("Inconel 718", "UNS N07718", "ASTM B637"))
    for written, equivalent, standard in pairs:
        got = M.resolve(written)
        assert got["known"] is True, written
        assert equivalent in got["grade"], (written, got["grade"])
        assert standard in got["standard"], (written, got["standard"])
        assert got["source"], written


def test_each_alias_carries_the_source_that_names_it():
    for name in ("S355J0", "S235JRG1", "42CrMo4", "AlMgSi1 F31", "Inconel 718", "X5CrNi18-10"):
        got = M.resolve(name)
        assert got["source"] and len(got["source"]) > 20, name


def test_s355_never_borrows_s235_s_yield():
    s355 = M.resolve("S355J0")
    s235 = M.resolve("S235JRG1")
    assert s235["properties"] == "steel_s235"
    assert s355["properties"] is None, "S355 has no row of its own, so no row is used"
    assert M.properties("S355J0") is None and M.density_kg_m3("S355J0") is None


# ------------------------------------------------------------------ an unknown material stays unknown
def test_an_unknown_material_gets_no_family_and_no_density():
    got = M.resolve("Unobtainium X9")
    assert got["known"] is False and got["family"] is None and got["properties"] is None
    assert M.density_kg_m3("Unobtainium X9") is None
    assert "not in the IDRIS table" in got["why"]


def test_an_unknown_material_is_not_replaced_by_s235_or_pla_in_the_cad():
    raw = {**GOOD, "material": "Unobtainium X9"}
    cad, errs, warns = cad_codegen.validate(raw, "flange 80 mm from Unobtainium X9")
    assert not errs
    assert cad["material"] == "Unobtainium X9"
    assert cad["material"] != "steel" and cad["material"] != "pla"
    assert cad["material_known"] is False
    assert any("Unobtainium X9" in w and "no density" in w for w in warns)


def test_the_inconel_grade_is_kept_even_though_idris_has_no_row_for_it():
    cad, errs, warns = cad_codegen.validate({**GOOD, "material": "steel"},
                                            "housing 120 mm from Inconel 718, CNC")
    assert cad["material_grade"].startswith("Inconel 718")
    assert cad["material_standard"] == "ASTM B637 / UNS N07718"
    assert cad["material"] == "Inconel 718"
    assert any("no density" in w for w in warns)


def test_a_known_grade_keeps_its_designation_and_source():
    cad, _, _ = cad_codegen.validate({**GOOD, "material": "aluminium"}, "flange 80 mm, X5CrNi18-10")
    assert cad["material"] == "stainless"
    assert cad["material_grade"].startswith("X5CrNi18-10")
    assert "EN 10088-1" in cad["material_standard"]


# ------------------------------------------------------------------ the sentence is read
def test_from_text_finds_a_grade_in_a_sentence_and_ignores_plain_words():
    assert M.from_text("bracket 80 mm dari 42CrMo4")["family"] == "steel"
    assert M.from_text("housing EN AW-6082 T6")["family"] == "aluminium"
    assert M.from_text("bracket 80 x 60 mm") is None
    assert M.from_text("stainless steel bracket 40 mm")["family"] == "stainless"


# ------------------------------------------------------------------ downstream never substitutes
def test_the_dfm_wall_rule_uses_no_rule_for_a_material_it_does_not_know():
    out = dfm_rules.check({"process": "cnc", "material": "Inconel 718",
                           "params": [{"k": "t", "value": 0.5, "wall": True, "label": "wall"}]})
    assert not any(c["id"] == "min_wall" and c["status"] in ("pass", "fail") for c in out["checks"])


def test_the_ladder_keeps_the_grade_the_sentence_names():
    numbers = {"flat": {}, "numbers": [], "questions": [], "dropped": []}
    recipe = {"steps": [{"op": "extrude"}], "title": "Bracket", "origin": "template", "template": "plate"}
    out = design_ladder._features_result({"name": "Bracket", "material": "42CrMo4"}, {"shape_class": "prismatic"},
                                         recipe, numbers, "bracket 80 mm dari 42CrMo4")
    cad = out["cad"]
    assert cad["material"] == "steel" and cad["material_grade"].startswith("42CrMo4")
    assert "EN 10083-3" in cad["material_standard"]
