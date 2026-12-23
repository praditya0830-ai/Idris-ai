"""Assembly judges R1-R3 (23 Dec 2026): screw reach, lubrication method, lip seal speed."""
import math

import pytest

from physics import assembly_checks as A


def _by(rows, part):
    return next(r for r in rows if part in r["name"])


def test_r1_wrong_case_m6x20_through_a_22mm_cover_does_not_reach_the_thread():
    rows = A.fastener_engagement("M6", 20, 22, 13, joint="cover-housing")
    r = _by(rows, "reaches the thread")
    assert r["status"] == "fail" and "tidak mencapai ulir" in r["message"] and r["value"] == -2.0
    assert r["fix"]["screw"].startswith("ISO 4762 M6x") and A.summary(rows) == "fail"


def test_r1_bottoming_out():
    rows = A.fastener_engagement("M6", 30, 10, 13)
    assert _by(rows, "bottom out")["status"] == "fail"           # 20 mm engaged in a 13 mm thread


def test_r1_good_screw_reaches_but_the_minimum_is_not_judged():
    rows = A.fastener_engagement("M6", 20, 8, 13)
    assert _by(rows, "reaches")["status"] == "pass" and _by(rows, "bottom out")["status"] == "pass"
    enough = _by(rows, "enough")
    assert enough["status"] == "not_checked" and "VDI 2230" in enough["message"] and enough["limit"] is None


def test_r2_splash_below_3_ms_fails_with_its_source():
    r = A.lubrication_method([{"stage": 1, "pitch_line_velocity_ms": 2.0}])[0]
    assert r["status"] == "fail" and "KHK" in r["source"] and r["limit"] == 3.0


def test_r2_vtol_29_8_ms_splash_upper_limit_is_not_invented():
    rows = A.lubrication_method([{"stage": 1, "pitch_line_velocity_ms": 29.8}])
    up = _by(rows, "upper speed")
    assert up["status"] == "not_checked" and up["limit"] is None


def test_r2_with_a_given_sourced_limit_29_8_splash_fails_and_proposes_jet():
    rows = A.lubrication_method([{"stage": 1, "pitch_line_velocity_ms": 29.8}], splash_limit_ms=15.0,
                                splash_limit_source="engineer's reference (test)")
    up = _by(rows, "upper speed")
    assert up["status"] == "fail" and up["fix"]["method"] == "jet"


def test_r3_wrong_case_nbr_25mm_at_12000rpm():
    rows = A.seal_speed(25, 12000, seal="HMS5 RG (NBR)")
    r = rows[0]
    assert r["value"] == pytest.approx(math.pi * 25 * 12000 / 60000, abs=1e-3)      # 15.708 m/s
    assert r["status"] == "fail" and r["limit"] == 14.0 and "06234" in r["source"]
    assert r["fix"]["seal"] == ["TR/5/ML/PTV (PTFE)"] and "45 HRC" in r["note"]


def test_r3_slow_shaft_passes_and_default_seal_is_labelled():
    r = A.seal_speed(12, 3000)[0]
    assert r["status"] == "pass" and "assumed" in r["message"]


def test_r3_seal_under_oil_warns():
    rows = A.seal_speed(12, 3000, submerged=True, below="the motor")
    assert _by(rows, "below the oil")["status"] == "fail" and "motor" in rows[-1]["message"]


def test_variant_carries_assembly_checks():
    v = {"stages_detail": [{"stage": 1, "pitch_line_velocity_ms": 29.8}],
         "shafts": [{"name": "Input shaft", "rpm": 12000, "journal_diameter_mm": 25},
                    {"name": "Output shaft", "rpm": 1485, "journal_diameter_mm": 40}]}
    out = A.variant_checks(v)
    assert out["verdict"] == "fail" and any("splash" in a for a in out["assumed"])
    assert sum(1 for c in out["checks"] if "lip seal" in c["name"]) == 2
