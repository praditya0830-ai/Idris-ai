"""E6 of 16 Dec 2026: a material outside the Studio catalog gets no density in the block the Studio reads.

Brief 77 (unobtainium) got 30.4 g with aluminium's density; briefs 3, 9-12, 74, 76 (EN AW-6082 T6, bronze, C45,
4140) were mapped silently to another material's family. validate() now writes material_resolved with the
engineer's own words; only a catalog grade or an explicit assumed substitute carries a density.
"""
import cad_codegen as cg

GOOD = {"title": "Bracket", "kind": "functional", "process": "cnc", "material": "aluminium",
        "params": [{"k": "L", "value": 80, "unit": "mm", "label": "length", "source": "user"}],
        "code": "return { body };", "expect": [], "holes": [], "note": ""}


def test_unobtainium_is_not_given_aluminium_density():
    cad, errs, warns = cg.validate({**GOOD, "material": "aluminium"}, "bracket 80 mm from unobtainium")
    assert not errs
    assert cad["material"] != "aluminium"
    assert cad["material_known"] is False
    block = cad["material_resolved"]
    assert block["known"] is False
    assert block["density_kg_m3"] is None and block["density_source"] is None
    assert "unobtainium" in (block["text"] or "").lower()
    assert any("unobtainium" in w.lower() and "not shown" in w.lower() for w in warns)


def test_c45_is_a_catalog_row_with_its_own_density():
    # PR M (19 Dec 2026): C45 joined the Studio catalog, so its sourced density travels; it is not S235.
    cad, errs, warns = cg.validate({**GOOD, "material": "aluminium"}, "shaft 80 mm from C45")
    assert not errs
    block = cad["material_resolved"]
    assert block["known"] is True and "C45" in block["grade"]
    assert block["density_kg_m3"] == 7850.0 and "catalog:" in block["density_source"]
    assert block["catalog"] == "c45" and cad["material"] == "c45"
    assert block["provenance"] == "given" and block["substitute"] is False
    assert "C45" in block["text"]


def test_4140_and_en_aw_6082_are_not_the_s235_or_6061_row():
    # PR M: both are their own catalog rows now (density travels, labelled), never the S235/6061 row.
    for brief, grade_part, catalog, rho in (("bracket 80 mm, 4140", "42CrMo4", "42crmo4", 7850.0),
                                            ("housing EN AW-6082 T6", "6082", "en_aw_6082_t6", 2710.0)):
        cad, errs, _ = cg.validate({**GOOD, "material": "steel"}, brief)
        assert not errs
        block = cad["material_resolved"]
        assert grade_part in block["grade"]
        assert block["density_kg_m3"] == rho and "catalog:" in block["density_source"]
        assert block["catalog"] == catalog and cad["material"] == catalog
        assert cad["material"] not in ("steel", "aluminium")


def test_bronze_is_an_assumed_substitute_with_its_original_word():
    cad, errs, _ = cg.validate({**GOOD, "material": "steel"}, "bushing 80 mm from bronze")
    assert not errs
    block = cad["material_resolved"]
    assert "CuSn8" in block["grade"]
    assert block["text"].lower() == "bronze"
    assert block["provenance"] == "assumed" and block["substitute"] is True
    assert block["assumed_why"]
    assert block["density_kg_m3"] == 8790.0


def test_a_catalog_grade_keeps_its_density():
    cad, errs, _ = cg.validate({**GOOD, "material": "steel"}, "bracket 80 mm, S235JR")
    assert not errs
    block = cad["material_resolved"]
    assert "S235JR" in block["grade"]
    assert block["density_kg_m3"] == 7850.0
    assert block["substitute"] is False


def test_unknown_materials_are_read_from_the_brief_without_a_word_list():
    for brief, written in (("bracket 80 mm from unobtainium", "unobtainium"),
                           ("bracket 80 mm dari vibranium", "vibranium"),
                           ("bracket 80 mm, material Hastelloy X", "Hastelloy X"),
                           ("bracket made of PEEK GF30", "PEEK GF30"),
                           ("housing in Hastelloy X", "Hastelloy X")):
        cad, errs, _ = cg.validate({**GOOD, "material": "aluminium"}, brief)
        assert not errs
        block = cad["material_resolved"]
        assert block["known"] is False, brief
        assert block["density_kg_m3"] is None and block["density_source"] is None, brief
        assert written in block["text"], (brief, block["text"])
        assert block["substitute"] is False, brief


def test_s235_and_aluminium_6061_t6_stay_known_with_mass():
    for brief, grade in (("bracket 80 mm from S235", "S235"),
                         ("bracket 80 mm from Aluminium 6061-T6", "Aluminium 6061-T6")):
        cad, errs, _ = cg.validate({**GOOD, "material": "aluminium"}, brief)
        assert not errs
        block = cad["material_resolved"]
        assert block["known"] is True, brief
        assert grade in block["grade"], (brief, block["grade"])
        assert block["density_kg_m3"] is not None and block["density_kg_m3"] > 0, brief
        assert block["substitute"] is False, brief


def test_c45_from_indonesian_brief_carries_catalog_density():
    cad, errs, _ = cg.validate({**GOOD, "material": "aluminium"}, "shaft 80 mm dari C45")
    assert not errs
    block = cad["material_resolved"]
    assert block["known"] is True and "C45" in block["grade"]
    assert block["density_kg_m3"] == 7850.0 and block["catalog"] == "c45"
    assert block["substitute"] is False


def test_g1_ordinary_briefs_name_no_foreign_material():
    import materials

    for brief in ("plate 100x60 with a hole in the middle",
                  "bracket made of S235 with 2 holes in the corners",
                  "shaft in C45, keyway in the end",
                  "mount it in the housing",
                  "bikin braket dari pelat 3 mm"):
        assert materials.unknown_from_text(brief) is None, brief
    assert materials.unknown_from_text("bracket from the drawing, material unobtainium") == "unobtainium"


def test_g1_fixture_briefs_name_no_shape_word_as_material():
    import glob

    import materials

    paths = sorted(glob.glob("tests/fixtures/briefs/*.txt"))
    assert paths
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            unknown = materials.unknown_from_text(fh.read())
        assert unknown is None or not (set(unknown.lower().split()) & materials._SHAPE_STOP), (path, unknown)


def test_h1_stainless_aliases_known_with_mass():
    import materials
    for brief in ("bracket in SS304", "bracket in SUS304", "bracket in SS 304", "bracket in AISI 304"):
        got = materials.from_text(brief)
        assert got is not None and got["known"] is True, brief
        assert got["density_kg_m3"] == 8000.0, brief
        assert materials.unknown_from_text(brief) is None, brief


def test_h1_inconel_718_full_grade_text_no_mass():
    import materials
    brief = "bracket in Inconel 718"
    got = materials.from_text(brief)
    assert got is not None and got["grade"].startswith("Inconel 718")
    assert got["density_kg_m3"] is None          # known grade, no density row: mass stays not_checked
    assert materials.text_of(brief) == "Inconel 718"
    assert materials.unknown_from_text(brief) is None


def test_h1b_plain_304_is_a_size_not_a_material():
    import materials
    for brief in ("plate 304 x 200 x 5 mm", "bracket length 304 mm"):
        assert materials.from_text(brief) is None, brief
        assert materials.text_of(brief) is None, brief
        assert materials.unknown_from_text(brief) is None, brief
    got = materials.resolve("304")
    assert got["known"] is False and got["density_kg_m3"] is None


def test_h1b_304_with_a_material_word_is_x5crni18_10_with_mass():
    import materials
    reference = materials.from_text("bracket in SS304")
    for brief in ("bracket in SS304", "bracket in SUS304", "bracket in AISI 304",
                  "bracket in stainless 304", "bracket in stainless steel 304",
                  "bracket in inox 304", "bracket, grade 304",
                  "bracket, material 304", "bracket, bahan 304"):
        got = materials.from_text(brief)
        assert got is not None and got["known"] is True, brief
        assert got["grade"].startswith("X5CrNi18-10"), (brief, got["grade"])
        assert got["density_kg_m3"] == 8000.0, brief
        # one material, one source: every spelling resolves to the same row as SS304
        assert got == reference, brief
        assert "304" in materials.text_of(brief), brief
        assert materials.unknown_from_text(brief) is None, brief


def test_h1b_inconel_718_unchanged_known_grade_no_mass():
    import materials
    got = materials.from_text("bracket in Inconel 718")
    assert got is not None and got["known"] is True
    assert got["grade"].startswith("Inconel 718")
    assert got["density_kg_m3"] is None          # known grade, no density row: mass stays not_checked
