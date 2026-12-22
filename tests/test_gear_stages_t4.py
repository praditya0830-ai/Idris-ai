"""T4 (review 16 Dec 2026): every mesh of the gear train is rated, not only the last one.

Sources:
  * K_v speed limit: AGMA 2001-D04, v_t,max = (A + (Q_v - 3))^2 / 200 m/s (metric form).
  * Stage torque/speed: kinematics of a reverted 2-stage train, T_k = T_in (u eta)^(k-1), n_k = n_in / u^(k-1).
"""
import math

import pytest

from physics import gears as G
from physics.gear_report import factor_report
from physics.gears import Requirements, evaluate


def _vtol(**kw):
    return Requirements(power_kw=60, input_rpm=12000, gear_ratio=8, env_w=400, env_h=400, env_d=400, **kw)


def test_kv_speed_limit_matches_agma_formula():
    # Q_v = 7: B = 0.25*5^(2/3) = 0.7310, A = 50 + 56*(1-B) = 65.06, v_max = (65.06 + 4)^2 / 200 = 23.84 m/s
    assert G.kv_velocity_limit_ms(7) == pytest.approx(23.84, abs=0.02)
    # Q_v = 10: B = 0.25*2^(2/3) = 0.3969, A = 83.77, v_max = (83.77 + 7)^2 / 200 = 41.20 m/s
    assert G.kv_velocity_limit_ms(10) == pytest.approx(41.20, abs=0.02)


def test_every_stage_is_rated_with_its_own_torque_and_speed():
    req = _vtol()
    out = evaluate(req, 3.0, 17, 48)
    st = out["stages_detail"]
    assert [s["stage"] for s in st] == [1, 2]
    t_in = 9549.0 * 60 / 12000
    u = out["design"]["gear_teeth"] / 17
    assert st[0]["pinion_torque_nm"] == pytest.approx(t_in, rel=1e-4)
    assert st[1]["pinion_torque_nm"] == pytest.approx(t_in * u * G.ETA_STAGE, rel=1e-4)
    assert st[0]["pinion_rpm"] == pytest.approx(12000)
    assert st[1]["pinion_rpm"] == pytest.approx(12000 / u, rel=1e-4)
    # stage 1 is the fast mesh: pi * m * z * n / 60000
    assert st[0]["pitch_line_velocity_ms"] == pytest.approx(math.pi * 3 * 17 * 12000 / 60000, rel=1e-4)
    assert out["loads"]["max_pitch_line_velocity_ms"] == pytest.approx(st[0]["pitch_line_velocity_ms"], rel=1e-6)


def test_deliberately_too_fast_mesh_is_not_checked_and_not_feasible():
    # wrong on purpose: 32 m/s on stage 1 with Q_v = 7 (limit 23.8 m/s) must never pass
    out = evaluate(_vtol(), 3.0, 17, 48)
    assert out["stages_detail"][0]["status"] == "not_checked"
    assert out["stress"]["status"] == "not_checked"
    assert "speed" in out["violations"]
    assert out["feasible"] is False


def test_higher_gear_accuracy_brings_the_fast_mesh_back_into_range():
    out = evaluate(_vtol(gear_quality_qv=10), 3.0, 17, 48)
    assert all(s["status"] == "checked" for s in out["stages_detail"])
    assert "speed" not in out["violations"]
    assert out["loads"]["gear_quality_qv"] == 10


def test_reported_safety_factors_are_the_lowest_of_all_stages():
    out = evaluate(_vtol(gear_quality_qv=10), 3.0, 17, 48)
    sfb = min(s["sf_bending"] for s in out["stages_detail"])
    sfh = min(s["sf_contact"] for s in out["stages_detail"])
    assert out["stress"]["sf_bending"] == pytest.approx(sfb, abs=1e-3)
    assert out["stress"]["sf_contact"] == pytest.approx(sfh, abs=1e-3)


def test_critical_stage_prefers_lowest_safety_factor_then_later_stage():
    rows = [{"stage": 1, "sf_bending": 1.2, "sf_contact": 2.0}, {"stage": 2, "sf_bending": 1.5, "sf_contact": 1.4}]
    assert G.critical_stage(rows) == 1
    tie = [{"stage": 1, "sf_bending": 1.4, "sf_contact": 2.0}, {"stage": 2, "sf_bending": 1.4, "sf_contact": 2.0}]
    assert G.critical_stage(tie) == 2


def test_gear_quality_outside_agma_range_is_refused():
    with pytest.raises(ValueError):
        _vtol(gear_quality_qv=5)
    with pytest.raises(ValueError):
        _vtol(gear_quality_qv=12)


def test_slow_train_numbers_unchanged_from_before_t4():
    # qa-skenario-demo.json S1 variant (m 2, z 18/51, b 40, AMS6265, 11.19 kW, 6000 rpm): stage 2 governs,
    # so the reported numbers must equal the values recorded before this change
    req = Requirements(11.19, 6000, 8, 200, 200, 150, gear_material="AMS6265")
    out = evaluate(req, 2.0, 18, 40)
    assert out["stress"]["sf_bending"] == pytest.approx(2.127, abs=1e-3)
    assert out["stress"]["sf_contact"] == pytest.approx(1.683, abs=1e-3)
    assert out["loads"]["critical_stage"] == 2
    assert out["stress"]["status"] == "checked"


def test_factor_report_follows_the_governing_stage():
    req = _vtol(gear_quality_qv=10)
    out = evaluate(req, 3.0, 17, 48)
    rep = factor_report(req, out["design"])
    assert rep["stage"] == out["loads"]["critical_stage"]
    assert rep["summary"]["S_H"] == pytest.approx(
        [s for s in out["stages_detail"] if s["stage"] == rep["stage"]][0]["sf_contact"], abs=1e-3)
    one = factor_report(req, out["design"], stage=1)
    assert one["stage"] == 1 and len(one["stages"]) == 2


# --- Arya, 22 Dec 2026 (option b): an aerospace brief starts at ground-gear accuracy -----------------------------

def test_aerospace_brief_defaults_to_qv10_and_industrial_to_qv7():
    import main
    assert main.gear_quality_for({"application": "aerospace"})[0] == 10
    assert main.gear_quality_for({})[0] == 7
    assert main.gear_quality_for({"application": "industrial"})[0] == 7
    # a stated value always wins, even on an aerospace brief
    assert main.gear_quality_for({"application": "aerospace", "gear_quality_qv": 8}) == (8, "stated by the engineer")
    with pytest.raises(ValueError):
        main.gear_quality_for({"gear_quality_qv": 9.5})


def test_requirements_carry_the_default_and_its_basis():
    import main
    p = {"power_kw": 60, "input_rpm": 12000, "gear_ratio": 8, "envelope_width": 400, "envelope_height": 400,
         "envelope_depth": 400, "application": "aerospace"}
    assert main._requirements_from(p).gear_quality_qv == 10
    assert "ground gears" in main.gear_quality_for(p)[1]


def test_aircraft_words_set_application_by_rule_not_by_the_ai():
    import llm
    for s in ("gearbox VTOL 60 kW 12000 rpm rasio 8", "reduction gearbox for a drone, 5 kW", "eVTOL rotor drive",
              "gearbox helikopter 200 kW"):
        assert llm.application_from_text(s) == "aerospace", s
    for s in ("gearbox conveyor 15 kW 1500 rpm", "mixer gearbox 30 kW", "gearbox for a water pump 7.5 kW"):
        assert llm.application_from_text(s) is None, s
    res = llm._add_application({"params": {"power_kw": 60.0}}, "gearbox VTOL 60 kW")
    assert res["params"]["application"] == "aerospace"
    res = llm._add_application({"params": {"power_kw": 60.0, "application": "industrial"}}, "gearbox VTOL 60 kW")
    assert res["params"]["application"] == "industrial"      # what was read stays
    res = llm._add_application({"params": {}}, "VTOL")
    assert res["params"] == {}                                # no requirement, nothing added


def test_llm_sanitize_accepts_application_and_qv():
    import llm
    r = llm.sanitize({"params": {"application": "aerospace", "gear_quality_qv": 10, "power_kw": 60}})
    assert r["params"]["application"] == "aerospace" and r["params"]["gear_quality_qv"] == 10
    r = llm.sanitize({"params": {"application": "space elevator", "gear_quality_qv": 14}})
    assert "application" in r["rejected"] and "gear_quality_qv" in r["rejected"]
