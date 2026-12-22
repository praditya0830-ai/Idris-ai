"""IDRIS Datum (#12): ISO 1101 tolerances on the gearbox drawings, each value traced to its source."""
import math
import xml.etree.ElementTree as ET

import pytest

from assembly3d import build_assembly
from physics import gdt
from physics.drawing import make_drawings
from physics.variant_shafts import shaft_plan
from physics.variants import generate_variants
from tests.test_manufacturable import S1


@pytest.fixture(scope="module")
def s1():
    v = generate_variants(S1, compare_basis=False)["variants"][0]
    asm = build_assembly(v["design"], v["kinematics"], v["shaft"], v["housing_params"], v.get("materials"))
    return v, asm, shaft_plan(v)


def test_skf_seat_values_from_iso_286():
    # SKF example: IT5 for 18-30 mm is 9 um -> seat runout 4.5 um, abutment 9 um
    t = gdt.shaft_seat(25.0)
    assert t["it5_um"] == 9 and t["seat_total_runout_mm"] == 0.0045 and t["abutment_axial_runout_mm"] == 0.009
    assert gdt.shaft_seat(150.0)["status"] == "not_checked"            # outside the held table: not guessed


def test_f_beta_formula_iso_1328():
    d, b, q = 100.0, 30.0, 6
    expect = 2 ** 0.5 * (0.1 * math.sqrt(d) + 0.63 * math.sqrt(b) + 4.2)
    assert gdt.f_beta_um(d, b, q) == pytest.approx(expect)
    # one grade coarser multiplies by sqrt(2)
    assert gdt.f_beta_um(d, b, 7) / gdt.f_beta_um(d, b, 6) == pytest.approx(math.sqrt(2))


def test_axis_parallelism_iso_tr_10064_3():
    a = gdt.axis_parallelism(100.0, 30.0, 120.0, 6)
    fb = gdt.f_beta_um(100.0, 30.0, 6)
    assert a["f_sigma_beta_mm"] == pytest.approx(0.5 * 120 / 30 * fb / 1000, abs=1e-4)
    assert a["f_sigma_delta_mm"] == pytest.approx(2 * 0.5 * 120 / 30 * fb / 1000, abs=1e-4)


def test_gearbox_table_and_assumed_grade(s1):
    v, asm, plan = s1
    t = gdt.gearbox_tolerances(plan, v["design"])
    assert len(t["shafts"]) == 3 and all(seat["status"] == "given" for s in t["shafts"] for seat in s["seats"])
    assert t["axis_parallelism"]["iso_grade"] == 6 and t["assumptions"]
    t7 = gdt.gearbox_tolerances(plan, v["design"], 7)
    assert not t7["assumptions"] and t7["axis_parallelism"]["f_sigma_beta_mm"] > t["axis_parallelism"]["f_sigma_beta_mm"]


def test_no_design_means_no_axis_parallelism(s1):
    v, asm, plan = s1
    t = gdt.gearbox_tolerances(plan, None)
    assert t["axis_parallelism"]["status"] == "not_checked"


def test_drawings_carry_frames_and_datums_and_stay_valid_svg(s1):
    v, asm, plan = s1
    d = make_drawings(asm, plan, v.get("materials"), design=v["design"])
    assert set(d) == {"housing", "covers", "shafts"}
    for name, svg in d.items():
        ET.fromstring(svg.split("?>", 1)[1])
    assert "GEOMETRICAL TOLERANCES (ISO 1101)" in d["housing"] and "ISO/TR 10064-3" in d["housing"]
    assert "A-B" in d["shafts"] and "SKF" in d["shafts"]
    assert gdt.SYM["parallelism"] in d["housing"] and gdt.SYM["total_runout"] in d["shafts"]
