"""PR M (19 Dec 2026): sourced catalog rows for the briefs that failed on material naming.

Briefs 3/12/74 EN AW-6082 T6 (AlMgSi 1 F31), 9 bronze, 10/11/62 C45 / 45 steel, 64/76 4140,
77 unobtainium. Every number below is labelled standard:<name> (minimums) or catalog:<source>
(typical) with the datasheet accessed 2026-12-19; no number comes from model memory.
"""
import cad_codegen as cg
import materials as M

GOOD = {"title": "Part", "kind": "functional", "process": "cnc", "material": "aluminium",
        "params": [{"k": "L", "value": 80, "unit": "mm", "label": "length", "source": "user"}],
        "code": "return { body };", "expect": [], "holes": [], "note": ""}


def test_en_aw_6082_t6_row_is_sourced_and_not_6061():
    for name in ("EN AW-6082 T6", "AlMgSi 1 F31", "6082"):
        got = M.resolve(name)
        assert got["known"] and got["catalog"] == "en_aw_6082_t6", name
        assert got["density_kg_m3"] == 2710.0 and got["e_mpa"] == 70000.0
        assert got["density_source"].startswith("catalog:Hydro")
        assert "standard:EN 755-2" in got["strength_source"]
        assert "Rp0.2>=250" in got["strength_source"] and "Rp0.2>=260" in got["strength_source"]


def test_c45_and_45_steel_row():
    for name in ("C45", "45 steel", "1.0503"):
        got = M.resolve(name)
        assert got["known"] and got["catalog"] == "c45", name
        assert got["density_kg_m3"] == 7850.0 and got["e_mpa"] == 210000.0
        assert got["density_source"].startswith("catalog:Siderticino")
        assert "standard:EN ISO 683-1" in got["strength_source"]
        assert "+N" in got["condition"] and "+QT" in got["condition"]


def test_4140_42crmo4_row_has_density_and_assumed_qt():
    for name in ("4140", "42CrMo4", "1.7225"):
        got = M.resolve(name)
        assert got["known"] and got["catalog"] == "42crmo4", name
        assert got["density_kg_m3"] == 7850.0 and got["e_mpa"] == 210000.0
        assert got["density_source"].startswith("catalog:Saf Steel")
        assert "assumed +QT" in got["condition"]
        assert "not certificate-identical" in got["source"]
        assert "standard:EN ISO 683-2" in got["strength_source"]


def test_bronze_is_assumed_cusn8_with_sourced_density():
    got = M.resolve("bronze")
    assert got["known"] and got["catalog"] == "bronze_cusn8" and got["assumed"] is True
    assert got["density_kg_m3"] == 8790.0 and got["e_mpa"] == 109000.0
    assert got["density_source"].startswith("catalog:Alumeco")
    assert "standard:EN 12163 R450" in got["strength_source"]
    assert "confirm" in got["assumed_why"]
    named = M.resolve("CuSn8")
    assert named["assumed"] is False and named["density_kg_m3"] == 8790.0


def test_unobtainium_stays_unknown_without_density():
    got = M.from_text("bracket 60x40x3, material unobtainium")
    assert got is None
    assert M.unknown_from_text("bracket 60x40x3, material unobtainium") == "unobtainium"
    cad, errs, warns = cg.validate(GOOD, "bracket 60x40x3, material unobtainium")
    assert not errs
    block = cad["material_resolved"]
    assert block["known"] is False and block["density_kg_m3"] is None
    assert "unobtainium" in block["text"].lower()


def test_validate_carries_catalog_density_for_the_failed_briefs():
    cases = [
        ("U-channel 150x50x20 wall 2, EN AW-6082 T6", "en_aw_6082_t6", 2710.0, "given"),
        ("enclosure 80x50x30, AlMgSi 1 F31", "en_aw_6082_t6", 2710.0, "given"),
        ("bushing ID25 OD30x25, bronze", "bronze_cusn8", 8790.0, "assumed"),
        ("shaft D20x200 keyway, 45 steel", "c45", 7850.0, "given"),
        ("stepped shaft D30 to D20, C45", "c45", 7850.0, "given"),
        ("shaft 4140 D25x150", "42crmo4", 7850.0, "given"),
    ]
    for brief, catalog, rho, prov in cases:
        cad, errs, _ = cg.validate(GOOD, brief)
        assert not errs, brief
        block = cad["material_resolved"]
        assert block["catalog"] == catalog and cad["material"] == catalog, brief
        assert block["density_kg_m3"] == rho and block["density_source"], brief
        assert block["provenance"] == prov, brief
        assert block["e_mpa"] and block["strength_source"], brief


def test_known_grade_outside_catalog_still_gets_no_density():
    cad, errs, _ = cg.validate(GOOD, "bracket 80 mm, S355J0")
    assert not errs
    block = cad["material_resolved"]
    assert block["known"] is True and block["density_kg_m3"] is None


def test_gear_tooth_form_accepts_material_and_rating_not_checked():
    from solvers.gear_iso import _run
    out = _run({"teeth": 30, "module_mm": 2, "face_width_mm": 20, "material": "4140"})
    o = out["outputs"]
    assert o["pitch_diameter_mm"] == 60 and o["tip_diameter_mm"] == 64
    assert o["material_known"] is True and o["material_catalog"] == "42crmo4"
    assert o["material_density_kg_m3"] == 7850.0
    assert any("rating ISO 6336 belum dicek" in w for w in o["verdict_warnings"])
    rating = [c for c in out["checks"] if c.name == "gear rating ISO 6336"]
    assert rating and rating[0].status == "not_checked"
