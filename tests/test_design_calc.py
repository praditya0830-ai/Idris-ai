"""P3 (13 Dec 2026): a physics quantity in the contract is answered by its solver, with a number that can be checked.

Two kinds of proof are used here:
* the solver's **own benchmark** (`ace_core.registry.verify`), which is the case the solver was written against;
* a **hand calculation** done in the test, for the thermal wall (series resistances) and the pipe (Darcy-Weisbach),
  so the row's number is compared with arithmetic, not with itself.

A missing load, speed or size becomes a `needs_input` row that asks for it; a missing life, K_Hbeta, gear material
or fluid is assumed -- conservative, sourced and listed on the row -- so the engineer can correct it.
"""
from __future__ import annotations

import importlib
import math

import pytest

import design_calc
import design_dfm


def _calc(contract):
    return {i["id"]: i for i in design_calc.items(contract)}


def _bearing_brief(load=500, life=10000):
    return {"brief_text": f"dudukan bearing 6205, beban radial {load} N, 1500 rpm, umur {life} jam", "items": []}


def test_a_bearing_brief_runs_the_bearing_solver_and_carries_its_own_check():
    item = _calc(_bearing_brief())["calc:bearing_life"]
    assert item["solver"] == "bearing_life_iso281"
    assert item["state"] in ("pass", "fail") and item["value"] and item["limit"] == 10000.0
    assert item["unit"] == "h" and "bearing_life_iso281" in item["note"]
    assert item["method"]


def test_a_bearing_that_cannot_reach_its_life_fails():
    item = _calc(_bearing_brief(load=40000))["calc:bearing_life"]
    assert item["state"] == "fail" and item["value"] < item["limit"]


def test_the_thermal_row_matches_the_hand_calculation_and_fails_the_briefs_own_limit():
    brief = ("pelat aluminium: suhu panas 80 C, suhu dingin 25 C, tebal 5 mm, k 200 W/mK, luas 0.05 m2, "
             "h_hot 20, h_cold 10, maks 60 C")
    item = _calc({"brief_text": brief, "items": []})["calc:thermal"]
    # hand: R = 1/(h_hot A) + L/(k A) + 1/(h_cold A) = 1 + 0.0005 + 2 = 3.0005 K/W; q = 55 / R = 18.330 W
    q = 55.0 / (1.0 + 0.0005 + 2.0)
    assert item["state"] == "fail"                  # hot surface 61.67 C is above the brief's 60 C
    assert item["value"] == pytest.approx(80.0 - q / 1.0, abs=0.05)


def test_a_pipe_brief_matches_the_hand_calculation():
    brief = "aliran air 1 m3/jam dalam pipa diameter 20 mm panjang 2000 mm"
    item = _calc({"brief_text": brief, "items": []})["calc:pipe_flow"]
    assert item["solver"] == "pipe_flow_darcy" and item["state"] == "reported"
    # hand: A = 3.1416e-4 m2, v = (1/3600)/A = 0.8842 m/s, Re = 998.2*v*0.02/1.002e-3 = 17 616,
    # Swamee-Jain f = 0.0276 for smooth pipe, dP = f (L/D) rho v^2 / 2 = 1102 Pa
    area = math.pi * 0.02 ** 2 / 4
    v = (1.0 / 3600.0) / area
    re = 998.2 * v * 0.02 / 1.002e-3
    f = 0.25 / (math.log10(5.74 / re ** 0.9)) ** 2
    dp = f * (2.0 / 0.02) * 998.2 * v * v / 2
    assert re == pytest.approx(17616, rel=0.01)
    assert item["value"] == pytest.approx(dp, rel=0.05)
    assert "no limit" in item["note"]


def test_a_gear_brief_uses_the_gear_solver_and_asks_for_the_numbers_it_lacks():
    item = _calc({"brief_text": "desain roda gigi reduksi dua tingkat", "items": []})["calc:gear_strength"]
    assert item["solver"] == "gear_pair_iso6336"
    assert item["state"] == "needs_input"
    for want in ("mn", "z1", "z2", "b", "torque_1_nm", "n1_rpm"):
        assert want in item["question"]


def test_every_solver_this_module_uses_passes_its_own_benchmark():
    from ace_core.registry import verify
    for name, module in (("bearing_life_iso281", "solvers.bearing_life"),
                         ("thermal_lumped", "solvers.thermal_lumped"),
                         ("pipe_flow_darcy", "solvers.pipe_flow"),
                         ("gear_pair_iso6336", "solvers.gear_pair_iso")):
        importlib.import_module(module)
        got = verify(name)
        assert got.get("all_pass") is True, (name, got)


def test_a_brief_with_no_physics_adds_no_calc_row():
    assert design_calc.items({"brief_text": "braket aluminium 60 x 40 x 5", "items": []}) == []


def test_attach_puts_the_calc_row_in_the_job_once():
    contract = _bearing_brief()
    out = design_dfm.attach({"items": []}, {}, contract)
    ids = [r["id"] for r in out["items"] if isinstance(r, dict)]
    assert ids.count("calc:bearing_life") == 1
    again = design_dfm.attach(out, {}, contract)
    ids = [r["id"] for r in again["items"] if isinstance(r, dict)]
    assert ids.count("calc:bearing_life") == 1


# Arya, 13 Dec 2026: what decides a verdict but is missing is assumed -- logical, conservative, with its source --
# and shown, so the engineer can correct it. A load, a speed or a size is never assumed.
def _assumed(item):
    return {a["input"]: a for a in item["assumed_inputs"]}


def test_a_gear_brief_without_material_or_khbeta_runs_on_listed_conservative_assumptions():
    brief = "roda gigi lurus mn 2, z1 20, z2 40, lebar 20 mm, torsi 50 Nm, 1500 rpm"
    item = _calc({"brief_text": brief, "items": []})["calc:gear_strength"]
    assert item["state"] in ("pass", "fail")
    got = _assumed(item)
    assert got["sigma_Hlim1"]["value"] == 750.0 and "ISO 6336-5" in got["sigma_Hlim1"]["why"]
    assert got["K_Hbeta"]["value"] == 1.3
    assert "750" in item["assumed_source"] and "1,3" in item["assumed_source"]


def test_a_stated_number_replaces_the_assumption():
    brief = "roda gigi lurus mn 2, z1 20, z2 40, lebar 20 mm, torsi 50 Nm, 1500 rpm, K_Hbeta 1.1"
    item = _calc({"brief_text": brief, "items": []})["calc:gear_strength"]
    assert "K_Hbeta" not in _assumed(item) and "sigma_Hlim1" in _assumed(item)


def test_a_lone_tooth_count_is_not_copied_into_a_1_to_1_pair():
    brief = "roda gigi mn 2, z2 40, lebar 20 mm, torsi 50 Nm, 1500 rpm"
    item = _calc({"brief_text": brief, "items": []})["calc:gear_strength"]
    assert item["state"] == "needs_input" and "z1" in item["question"]


def test_a_bearing_brief_without_a_life_assumes_20000_hours_and_says_so():
    brief = "dudukan bearing 6205, beban radial 500 N, 1500 rpm"
    item = _calc({"brief_text": brief, "items": []})["calc:bearing_life"]
    assert item["state"] in ("pass", "fail")
    assert _assumed(item)["required_life_h"]["value"] == 20000.0
    assert item["limit"] == 20000.0


def test_an_english_air_is_air_and_no_fluid_word_assumes_water():
    eng = _calc({"brief_text": "air flow in a pipe of diameter 20 mm, length 2000 mm, 1 m3/h", "items": []})
    assert "fluid" not in _assumed(eng["calc:pipe_flow"])
    none = _calc({"brief_text": "pipe flow, diameter 20 mm, length 2000 mm, 1 m3/h", "items": []})
    assert _assumed(none["calc:pipe_flow"])["fluid"]["value"] == "water_20c"


def test_the_answer_lists_a_physics_assumption_even_when_everything_passed():
    import design_gate
    items = [{"id": "calc:bearing_life", "kind": "calc", "state": "pass", "label": "derived",
              "assumed_inputs": [{"input": "required_life_h", "value": 20000.0, "why": "SKF"}]}]
    line = design_gate._assumed_line(items)
    assert "required_life_h = 20000.0 (bearing_life)" in line and "Sebutkan angkanya" in line
    assert design_gate._assumed_line([{"id": "d1", "state": "pass"}]) == ""


@pytest.mark.parametrize("word,limit,kind", [("17CrNiMo6", 1500.0, "case_hardened"),
                                             ("42CrMo4", 750.0, "through_hardened")])
def test_a_named_gear_material_is_read_not_assumed(word, limit, kind, monkeypatch):
    seen = {}
    real = design_calc._run
    monkeypatch.setattr(design_calc, "_run", lambda fam, pay: seen.update(pay) or real(fam, pay))
    brief = f"roda gigi lurus mn 2, z1 20, z2 40, lebar 20 mm, torsi 50 Nm, 1500 rpm, material {word}"
    item = _calc({"brief_text": brief, "items": []})["calc:gear_strength"]
    assert "sigma_Hlim1" not in _assumed(item)
    assert seen["sigma_Hlim1"] == limit and seen["material_type"] == kind


def test_a_nitrided_gear_is_not_guessed_from_a_table():
    brief = "roda gigi mn 2, z1 20, z2 40, lebar 20 mm, torsi 50 Nm, 1500 rpm, 42CrMo4 nitrided"
    item = _calc({"brief_text": brief, "items": []})["calc:gear_strength"]
    assert _assumed(item)["sigma_Hlim1"]["value"] == 750.0 and "supplier" in _assumed(item)["sigma_Hlim1"]["why"]


# Rule 2 of 13 Dec 2026 (Arya): an assumption that decides the result is asked, not kept.
def test_an_assumption_far_from_the_limit_is_kept_with_its_range_recorded():
    item = _calc({"brief_text": "dudukan bearing 6205, beban radial 500 N, 1500 rpm", "items": []})["calc:bearing_life"]
    assert item["state"] == "pass"
    s = {x["input"]: x for x in item["sensitivity"]}
    assert s["required_life_h"]["range"] == [10000.0, 40000.0] and not s["required_life_h"]["flips"]


def test_an_assumed_life_that_decides_the_result_turns_the_row_into_a_question():
    # 1700 N: about 19 800 h, so the 20 000 h assumption fails it, 10 000 h would pass it
    item = _calc({"brief_text": "dudukan bearing 6205, beban radial 1700 N, 1500 rpm", "items": []})["calc:bearing_life"]
    assert item["state"] == "needs_input"
    assert "required_life_h decides the result" in item["question"] and "10000.0 it passes" in item["question"]


def test_a_stated_life_is_not_swept():
    brief = "dudukan bearing 6205, beban radial 1700 N, 1500 rpm, umur 20000 jam"
    item = _calc({"brief_text": brief, "items": []})["calc:bearing_life"]
    assert item["state"] == "fail" and item["sensitivity"] == []


def test_a_gear_on_the_edge_asks_for_the_material_and_k_hbeta():
    brief = "roda gigi lurus mn 3, z1 20, z2 40, lebar 30 mm, torsi 40 Nm, 1500 rpm"
    item = _calc({"brief_text": brief, "items": []})["calc:gear_strength"]
    assert item["state"] == "needs_input"
    flips = {x["input"] for x in item["sensitivity"] if x["flips"]}
    assert flips == {"K_Hbeta", "sigma_Hlim1"}
