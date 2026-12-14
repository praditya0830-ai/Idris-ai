"""P7 of 14 Dec 2026: the material the solver resolved travels to the Studio, with its density and its sources.

Muse's chat test wrote "bikin braket L dari pelat baja 3 mm, dua lubang M8, tinggi 60 lebar 40" and the Studio showed
material "unknown" and mass 0.0 g. The solver's own table names S235JR for "baja"; the Studio never saw it, because it
matched the brief's words against its own catalogue. These tests hold the one block that replaces that matching.
"""
import material_props
import materials


def _cad(**kw):
    return {"material": "steel", "material_grade": "S235JR / S235JRG1 (EN 10025-2)", "material_known": True, **kw}


def _contract(text="baja (steel plate)", **resolved_kw):
    got = materials.resolve("baja")
    got.update(resolved_kw)
    return {"items": [{"id": "m1", "kind": "material", "value": text, "quote": text, "label": "given",
                       "provenance": "given", "resolved": got}]}


def test_a_steel_brief_gives_the_grade_its_density_and_the_sources():
    block = material_props.payload(_cad(), _contract())
    assert block["known"] is True
    assert "S235" in block["grade"]
    assert block["density_kg_m3"] == 7850.0
    assert "EN 10025-2" in (block["density_source"] or "") or "EN 10025-2" in (block["source"] or "")
    assert block["provenance"] == "given"


def test_the_density_is_never_taken_from_another_grade():
    """CuSn8 is a bronze: the brass row's 8.47 g/cm3 is not used for it, so its density stays unknown here."""
    got = materials.resolve("Inconel 718")
    block = material_props.payload({"material": None}, {"items": [{"id": "m", "kind": "material",
                                                                  "value": "Inconel 718", "resolved": got}]})
    assert block["known"] is True and "Inconel" in block["grade"]
    assert block["density_kg_m3"] is None
    assert block["density_source"] is None


def test_a_material_the_table_cannot_name_has_no_density():
    got = materials.resolve("unobtainium 42")
    block = material_props.payload({"material": "unobtainium 42"},
                                   {"items": [{"id": "m", "kind": "material", "value": "unobtainium 42",
                                               "resolved": got}]})
    assert block["known"] is False
    assert block["density_kg_m3"] is None and block["grade"]
    assert block["text"] == "unobtainium 42"


def test_an_assumed_row_is_labelled_assumed_with_its_reason():
    got = materials.resolve("bronze")
    got["assumed"] = True
    got["assumed_why"] = "the brief says 'bronze' without a grade"
    block = material_props.payload({"material": None}, {"items": [{"id": "m", "kind": "material",
                                                                  "value": "bronze", "resolved": got}]})
    assert block["provenance"] == "assumed"
    assert "grade" in block["assumed_why"].lower() or "bronze" in block["assumed_why"].lower()


def test_attach_writes_the_block_on_every_variant_and_keeps_the_result():
    result = {"contract": _contract(), "variants": [{"cad": _cad()}, {"cad": None}, {"no_cad": True}]}
    same = material_props.attach(result)
    assert same is result
    assert "S235" in same["variants"][0]["cad"]["material_resolved"]["grade"]
    assert same["variants"][1]["cad"] is None
    assert "material_resolved" not in same["variants"][2]
