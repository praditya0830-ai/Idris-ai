"""ISO 6336-3 bending, composed onto the pitting rating of the same pair.

The benchmark here is deliberately explicit, because this number has no free published table behind it:

  * Y_F and Y_S are checked against the ISO 6336-3 closed-form equations (physics.toothform.iso_closed_form),
    the same published-formula benchmark the tooth-form module already ships with;
  * sigma_F0, sigma_F and S_F are checked by recomputing them in this test from the answer's own factors and
    from the loads the pitting rating already reported, so the composition cannot drift;
  * the pitting results of the existing ISO/TR 6336-30 Example 1 check must not change when bending is asked
    for, and must still match the recorded values when it is not.

What is NOT claimed: that S_F equals the printed S_F of ISO/TR 6336-30 Annex A. That table is not transcribed
in this repository, so it cannot be a test fixture, and the solver says so in its limitations.
"""
import math

from physics.toothform import iso_closed_form
from solvers.gear_pair_iso import EX1_INPUTS, EX1_EXPECTED, rate_pair_full


def _run(**extra):
    p = {**EX1_INPUTS, "sigma_Flim1": 500.0, **extra}
    return p, rate_pair_full(p)


def test_contact_values_are_untouched_by_bending():
    p, out = _run()
    contact = out["outputs"]["contact"]
    assert abs(contact["S_H1"] - EX1_EXPECTED["outputs.contact.S_H1"]) < 0.002 * EX1_EXPECTED["outputs.contact.S_H1"]
    assert abs(contact["S_H2"] - EX1_EXPECTED["outputs.contact.S_H2"]) < 0.002 * EX1_EXPECTED["outputs.contact.S_H2"]


def test_bending_is_absent_unless_the_allowable_is_given():
    out = rate_pair_full({**EX1_INPUTS})
    assert "bending" not in out["outputs"]


def test_y_factors_match_the_iso_closed_form():
    _, out = _run()
    for side in ("pinion", "wheel"):
        row = out["outputs"]["bending"][side]
        ref = iso_closed_form(row["z_used"])
        assert abs(row["Y_F"] - ref["YF"]) <= 0.005 * ref["YF"]
        assert abs(row["Y_S"] - ref["YS"]) <= 0.005 * ref["YS"]
        assert abs(row["Y_F_error_pct"]) < 0.5 and abs(row["Y_S_error_pct"]) < 0.5


def test_nominal_stress_recomputed_from_the_answers_own_factors():
    p, out = _run()
    b = out["outputs"]["bending"]
    ft = out["outputs"]["loads"]["F_t"]
    for side in ("pinion", "wheel"):
        row = b[side]
        s_f0 = ft / (p["b"] * p["mn"]) * row["Y_F"] * row["Y_S"] * b["Y_eps"] * b["Y_beta"]
        assert abs(row["sigma_F0_MPa"] - s_f0) <= 1e-3 * s_f0
        s_f = s_f0 * b["K"]
        assert abs(row["sigma_F_MPa"] - s_f) <= 1e-3 * s_f


def test_load_factor_is_the_product_the_pitting_rating_reported():
    _, out = _run()
    f = out["outputs"]["factors"]
    b = out["outputs"]["bending"]
    k = f["K_A"] * f["K_v"] * f["K_Fbeta"] * f["K_Falpha"]
    assert abs(b["K"] - k) <= 2e-3 * k


def test_safety_factor_is_permissible_over_actual():
    p, out = _run(sigma_Flim1=500.0, sigma_Flim2=460.0, Y_NT1=0.9, S_Fmin=1.0)
    b = out["outputs"]["bending"]
    assert abs(b["pinion"]["sigma_FP_MPa"] - 500.0 * 2.0 * 0.9) <= 1e-3 * b["pinion"]["sigma_FP_MPa"]
    assert abs(b["wheel"]["sigma_FP_MPa"] - 460.0 * 2.0 * 0.9) <= 1e-3 * b["wheel"]["sigma_FP_MPa"]
    for side in ("pinion", "wheel"):
        row = b[side]
        assert abs(row["S_F"] - row["sigma_FP_MPa"] / row["sigma_F_MPa"]) <= 2e-3 * row["S_F"]
    assert b["S_Fmin"] == 1.0 and b["ok"] == (min(b["pinion"]["S_F"], b["wheel"]["S_F"]) >= 1.0)


def test_checks_carry_both_bending_factors():
    _, out = _run()
    names = {c["name"]: c for c in out["checks"]}
    assert "S_F pinion" in names and "S_F wheel" in names
    assert names["S_F pinion"]["limit"] == names["S_F wheel"]["limit"] == 1.0


def test_helical_beta_factor_is_capped_and_floored():
    pair = {"mn": 4.0, "z1": 20, "z2": 60, "b": 40.0, "beta_deg": 30.0, "torque_1_nm": 200.0,
            "n1_rpm": 1000.0, "K_Hbeta": 1.1, "sigma_Hlim1": 1500.0, "sigma_Flim1": 400.0}
    b = rate_pair_full(pair)["outputs"]["bending"]
    assert b["Y_beta"] >= 0.75
    assert b["Y_beta"] <= 1.0
    # 30 deg with eps_beta >= 1: the raw expression is 0.75, so the floor is exactly what the standard says
    assert abs(b["Y_beta_raw"] - (1.0 - 30.0 / 120.0)) < 1e-9
    assert b["Y_beta"] == 0.75


# ---- the chat engineer uses the same composition (ai.engineer._solve_gear), not a second implementation ----
CHAT_PAIR = {"mn": 8.0, "z1": 17, "z2": 103, "b": 100.0, "torque_1_nm": 9000.0, "n1_rpm": 360.0,
             "K_Hbeta": 1.16, "sigma_Hlim1": 1500.0}


def test_chat_engineer_rates_bending_when_the_allowable_is_given():
    from ai.engineer import _solve_gear
    claims, missing, advice = _solve_gear({**CHAT_PAIR, "sigma_Flim1": 500.0})
    assert not missing
    names = {c["id"] for c in claims}
    assert {"gear.S_F_pinion", "gear.S_F_wheel", "gear.sigma_F_pinion", "gear.sigma_F_wheel"} <= names
    assert any(a.startswith("OK: bending safety factor") or a.startswith("FAIL: bending") for a in advice)


def test_chat_engineer_says_how_to_get_bending_without_the_allowable():
    from ai.engineer import _solve_gear
    claims, _, advice = _solve_gear({**CHAT_PAIR})
    assert not any(c["id"].startswith("gear.S_F") for c in claims)
    assert any("give σ_Flim1" in a for a in advice)
