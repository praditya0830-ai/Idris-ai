"""PR R (target-95 briefs 67/68/69): bearing axial load, bolted-joint material /
not-applicable safety factors, bolt shear EN 1993-1-8.

Expected values come from public worked examples / tables, not from the code:
- Bearing: Fr = 4.0 kN, Fa = 1.5 kN, C = 25 kN, C0 = 15 kN -> Fa/C0 = 0.10,
  e ≈ 0.29, Y ≈ 1.49, Fa/Fr = 0.375 > e, P = 0.56·Fr + Y·Fa ≈ 4.5 kN
  (cn-bearing.com combined-load worked example, accessed 2026-12-19).
  Second example: Fr = 2.5 kN, Fa = 0.6 kN, C0 = 18 kN -> Fa/C0 = 0.033,
  e ≈ 0.23, Y ≈ 1.94, P ≈ 2.56 kN (tutorialscenter.com, accessed 2026-12-19).
- Bolt shear: M20 class 8.8 thread in plane As = 245 mm² ->
  Fv,Rd = 0.6·800·245/1.25 = 94.1 kN; M12 8.8 -> 32.4 kN; M8 8.8 -> 14.1 kN
  (EN 1993-1-8 Table 3.4 public worked tables, accessed 2026-12-19).
"""
import math

import pytest

import solvers.bearing_life  # noqa: F401  (registers bearing_life_iso281)
import solvers.bolted  # noqa: F401  (registers bolted_joint / bolt_proof_load)
from ace_core import registry
from physics.bearings import equivalent_load
from physics.bolted_joint import bolt_shear_resistance, joint_check


# ---- 67: bearing axial load -------------------------------------------------

def test_equivalent_load_public_worked_example():
    eq = equivalent_load(4000.0, 1500.0, 15000.0)
    assert eq["Fa_C0"] == pytest.approx(0.10)
    assert eq["e"] == pytest.approx(0.29, abs=0.01)
    assert eq["Y"] == pytest.approx(1.49, abs=0.02)
    assert eq["X"] == 0.56
    assert eq["P"] == pytest.approx(4500.0, rel=0.02)


def test_equivalent_load_second_worked_example():
    eq = equivalent_load(2500.0, 600.0, 18000.0)
    assert eq["e"] == pytest.approx(0.23, abs=0.01)
    assert eq["Y"] == pytest.approx(1.94, abs=0.02)
    assert eq["P"] == pytest.approx(2560.0, rel=0.02)


def test_brief67_6209_axial_below_e_keeps_P_equal_Fr():
    r = registry.run("bearing_life_iso281",
                     {"designation": "6209", "radial_load_n": 5000.0, "axial_load_n": 1000.0,
                      "rpm": 3000.0, "required_life_h": 10000.0})
    assert r["ok"], r
    o = r["outputs"]
    assert o["axial_load_n"] == 1000.0
    assert o["Fa_C0"] == pytest.approx(1000.0 / 21600.0, rel=1e-3)  # registry rounds outputs
    assert o["Fa_Fr"] == pytest.approx(0.2)
    assert o["e"] is not None and o["Fa_Fr"] <= o["e"]  # catalog branch: P = Fr
    assert o["X"] == 1.0 and o["Y"] == 0.0 and o["Y_table"] > 1.0
    assert o["P_n"] == pytest.approx(5000.0)
    assert "catalog" in o["xy_basis"]
    assert o["L_nm_h"] is not None and r["checks"]  # life judged vs 10000 h, not ignored


def test_bearing_axial_above_e_raises_P_and_lowers_life():
    base = {"designation": "6209", "radial_load_n": 5000.0, "rpm": 3000.0}
    radial = registry.run("bearing_life_iso281", base)["outputs"]
    axial = registry.run("bearing_life_iso281", {**base, "axial_load_n": 3000.0})["outputs"]
    assert axial["Fa_Fr"] > axial["e"] and axial["X"] == 0.56 and axial["Y"] > 1.0
    assert axial["P_n"] > radial["P_n"]
    assert axial["L_nm_h"] < radial["L_nm_h"]


# ---- 68: bolted joint material + not-applicable SF --------------------------

def test_brief68_steel_clamp_no_silent_aluminium_no_1e9():
    r = registry.run("bolted_joint",
                     {"size": "M10", "property_class": "8.8", "clamp_material": "steel",
                      "bolt_positions_mm": [[0, 0]], "axial_n": 10000.0})
    assert r["ok"], r
    o = r["outputs"]
    assert o["E_cover_mpa"] == 210000.0 and o["E_body_mpa"] == 210000.0
    assert "given" in o["clamp_material_basis"] and "EN 1993-1-1" in o["clamp_material_basis"]
    assert o["proof_load_n"] > 0 and o["preload_n"] > 0
    for k in ("slip", "dowel", "stripping", "head_pressure"):
        assert o["applicable"][k] is False
        assert o["safety_factors"][k] is None
        assert o["not_checked_reasons"][k]
    assert all(v is None or v < 1e6 for v in o["safety_factors"].values())
    assert o["governing"] in ("yield", "load_factor", "separation")
    by_name = {c["name"]: c for c in r["checks"]}
    assert by_name["slip safety factor"]["status"] == "not_checked"
    assert by_name["yield safety factor"]["status"] in ("pass", "fail")


def test_bolted_joint_unstated_material_is_labelled_assumed_steel():
    r = registry.run("bolted_joint", {"size": "M10", "property_class": "8.8",
                                      "bolt_positions_mm": [[0, 0]], "axial_n": 10000.0})
    o = r["outputs"]
    assert o["clamp_material"] == "steel" and o["E_cover_mpa"] == 210000.0
    assert o["clamp_material_basis"].startswith("assumed")
    assert r["verdict"] != "PASS"  # assumed material + not_checked rows warn


def test_bolted_joint_aluminium_named_uses_catalog_E():
    r = registry.run("bolted_joint", {"size": "M10", "clamp_material": "aluminium",
                                      "bolt_positions_mm": [[0, 0]], "axial_n": 10000.0})
    assert r["outputs"]["E_cover_mpa"] == 70000.0
    assert "EN 1999-1-1" in r["outputs"]["clamp_material_basis"]


def test_joint_check_governing_only_applicable():
    r = joint_check("M10", "8.8", 12.0, 210000.0, 210000.0, [(0, 0)], 0.0, (0, 0), axial=10000.0)
    assert r["safety_factors"]["slip"] is None and r["applicable"]["slip"] is False
    assert r["governing"] in ("yield", "load_factor", "separation")
    assert r["pass"] == all(r["safety_factors"][k] >= r["targets"][k]
                             for k in r["safety_factors"] if r["applicable"][k])


# ---- 69: bolt shear EN 1993-1-8 ---------------------------------------------

def test_en1993_shear_public_worked_values():
    m20 = bolt_shear_resistance(20.0, 2.5, "8.8", "thread")  # As = 245 mm² in the example
    assert m20["shear_area_mm2"] == pytest.approx(245.0, rel=0.01)
    assert m20["Fv_Rd_n"] == pytest.approx(94100.0, rel=0.01)
    assert bolt_shear_resistance(12.0, 1.75, "8.8")["Fv_Rd_n"] == pytest.approx(32400.0, rel=0.01)
    assert bolt_shear_resistance(8.0, 1.25, "8.8")["Fv_Rd_n"] == pytest.approx(14100.0, rel=0.01)
    # 10.9 thread: alpha_v = 0.5, fub = 1000 (Table 3.1 nominal, not ISO 898-1 1040)
    r109 = bolt_shear_resistance(12.0, 1.75, "10.9")
    assert r109["alpha_v"] == 0.5 and r109["fub_mpa"] == 1000.0
    assert r109["Fv_Rd_n"] == pytest.approx(33700.0, rel=0.01)
    # shank in plane: gross area, alpha_v = 0.6
    assert bolt_shear_resistance(12.0, 1.75, "8.8", "shank")["Fv_Rd_n"] == pytest.approx(43400.0, rel=0.01)
    assert bolt_shear_resistance(8.0, 1.25, "12.9") is None  # outside EN 1993-1-8 Table 3.1


def test_brief69_four_m8_shear_total_8kn():
    r = registry.run("bolt_proof_load", {"size": "M8", "shear_total_n": 8000.0, "count": 4})
    assert r["ok"], r
    o = r["outputs"]
    assert o["shear_per_bolt_n"] == pytest.approx(2000.0)  # computed: 8000 / 4
    assert o["Fv_Rd_n"] == pytest.approx(14100.0, rel=0.01)
    assert o["alpha_v"] == 0.6 and o["fub_mpa"] == 800.0 and o["gamma_M2"] == 1.25
    assert "EN 1993-1-8 Table 3.4" in o["shear_resistance_basis"]
    assert o["property_class"] == "8.8" and o["property_class_basis"].startswith("assumed")
    shear = [c for c in r["checks"] if "shear" in c["name"]]
    assert shear and shear[0]["value"] == pytest.approx(2000.0)
    assert shear[0]["limit"] == pytest.approx(14100.0, rel=0.01)
    assert shear[0]["status"] == "pass"
    assert math.isfinite(o["shear_safety_factor"]) and o["shear_safety_factor"] > 1.0
