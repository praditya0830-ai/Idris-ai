"""P9 of 14 Dec 2026: the grades Sesi 1 wrote, and the words that name no grade.

Brief 3 (EN AW-6082 T6), 9 (bronze) and 10 (C45) were answered as unknown material, no density, and a mass of
0.0 g. The table now holds C45 (1.0503, EN 10083-2) and CuSn8 (CW453K, EN 1652) with a density that names where it
comes from, the aliases Sesi 1 used, and two words that name no grade ("bronze", "steel plate"): those use the
nearest grade in the table and are labelled `assumed` with the reason, never `given`.
"""
import brief_contract
import materials as M
import read_contract


def test_c45_is_named_with_its_standard_and_a_sourced_density():
    got = M.resolve("C45")
    assert got["known"] is True
    assert "C45" in got["grade"] and "1.0503" in got["grade"]
    assert "EN ISO 683-1" in got["standard"]
    assert got["density_kg_m3"] == 7850.0
    assert got["density_source"] and "g/cm3" in got["density_source"]


def test_bronze_cusn8_is_named_with_its_standard_and_a_sourced_density():
    got = M.resolve("CW453K")
    assert got["known"] is True and "CuSn8" in got["grade"]
    assert "EN 1652" in got["standard"]
    assert got["density_kg_m3"] == 8790.0
    assert got["density_source"] and "g/cm3" in got["density_source"]
    # a bronze is not the brass row: no brass density or family is borrowed for it
    assert got["family"] != "brass"


def test_the_aliases_sesi_1_wrote_resolve_to_the_same_grade():
    assert "EN AW-6082 T6" in M.resolve("6082-T6")["grade"]
    assert "EN AW-6082 T6" in M.resolve("EN AW-6082 T6")["grade"]
    assert M.resolve("6082-T6")["density_kg_m3"] == 2710.0
    assert "C45" in M.resolve("45 steel")["grade"]


def test_a_word_without_a_grade_is_assumed_and_says_why():
    for word, grade in (("bronze", "CuSn8"), ("steel plate", "S235")):
        got = M.resolve(word)
        assert got["known"] is True and grade in got["grade"], word
        assert got["assumed"] is True, word
        why = got["assumed_why"] or ""
        assert word.split()[0] in why.lower() and "confirm" in why.lower(), (word, why)


def test_the_contract_labels_an_ungraded_word_assumed_not_given():
    bronze = brief_contract.material_of("bronze bearing bush")
    assert bronze["label"] == "assumed"
    assert "CuSn8" in bronze["grade"] and bronze["assumed_why"]
    steel = brief_contract.material_of("braket L dari pelat baja 3 mm")
    assert steel["label"] == "assumed" and "S235" in steel["grade"]
    given = brief_contract.material_of("C45 shaft")
    assert given["label"] == "given" and "C45" in given["grade"]


def test_the_contract_row_carries_the_density_and_its_source():
    row = read_contract._material_row("bronze", M.resolve("bronze"))
    assert row["label"] == "assumed" and row["assumed_why"]
    assert row["density_kg_m3"] == 8790.0 and row["density_source"]
    row = read_contract._material_row("C45", M.resolve("C45"))
    assert row["label"] == "given" and row["density_kg_m3"] == 7850.0


def test_a_grade_with_no_sourced_density_is_left_empty_not_filled():
    got = M.resolve("Inconel 718")
    assert got["known"] is True and got["density_kg_m3"] is None
    assert M.density_kg_m3(got) is None
    assert M.density_kg_m3(M.resolve("unobtainium")) is None
