"""E1 (15 Dec 2026): a computed failure verdicts FAIL, never OK/PASS by omission.

FEA: a safety factor below its design factor is a decided failure even when the
mesh did not converge or the reactions do not balance; only an unconverged pass
stays screening (not_checked, never pass). Gear: the pitting safety factors
S_H are always check rows, and without sigma_Flim the bending rows S_F stay
present as not_checked, so the pair can never verdict a full PASS.
"""
import copy

import pytest

import fea3d
from ace_core import registry
from solvers.part_fea import BOX_EX

# A recorded CalculiX worker answer (Aluminium 6061-T6, yield 276 MPa): the
# safety factor is yield / max von Mises, so _fea scales the stress to the
# safety factor under test and flips convergence / equilibrium as asked.
ANSWER = {
    "ok": True, "analysis": "static", "deployed": True,
    "solver": {"name": "CalculiX", "version": "2.23", "element": "C3D10", "deployed": True},
    "material": {"name": "Aluminium 6061-T6", "E_mpa": 68900.0, "nu": 0.33, "yield_mpa": 276.0},
    "mesh": {"nodes": 900, "elements": 1200, "element_type": "C3D10", "h_mm": 10.0,
             "refine_rounds": 1, "converged": True, "history": []},
    "max_disp_mm": 0.012, "max_von_mises_mpa": 102.7,
    "safety_factor": {"value": 2.69, "design_factor": 2.0, "pass": True},
    "equilibrium": {"pass": True, "error_pct": 0.01},
    "convergence": {"converged": True, "delta_disp_pct": 1.0, "limit_pct": 5.0},
    "surface": {"triangles": 200, "von_mises_mpa": [102.7, 20.0, 10.0]},
    "seconds": 1.0, "not_checked": [],
}


def _fea(monkeypatch, sf, converged, equilibrium_pass=True):
    answer = copy.deepcopy(ANSWER)
    vm = 276.0 / sf
    answer["max_von_mises_mpa"] = vm
    answer["surface"]["von_mises_mpa"] = [vm, 20.0, 10.0]
    answer["safety_factor"] = {"value": sf, "design_factor": 2.0, "pass": sf >= 2.0}
    answer["mesh"]["converged"] = converged
    answer["convergence"]["converged"] = converged
    answer["convergence"]["delta_disp_pct"] = 1.0 if converged else 12.0
    answer["equilibrium"] = {"pass": equilibrium_pass,
                             "error_pct": 0.01 if equilibrium_pass else 2.0}
    monkeypatch.setattr(fea3d, "static_analysis", lambda *a, **k: (200, answer))
    return registry.run("fea_part_3d",
                        {**BOX_EX, "engine": "calculix", "design_factor": 2.0})


def _row(result, name):
    return next(c for c in result["checks"] if c["name"].startswith(name))


GEAR = {"mn": 2, "z1": 20, "z2": 40, "b": 20, "torque_1_nm": 50,
        "n1_rpm": 1500, "K_Hbeta": 1.1, "K_A": 1.0}


def _gear(**extra):
    return registry.run("gear_pair_iso6336", {**GEAR, **extra})


def test_unconverged_sf_0_756_is_fail_not_ok(monkeypatch):
    result = _fea(monkeypatch, 0.756, converged=False)
    row = _row(result, "part safety factor")
    assert result["verdict"] == "FAIL"
    assert row["status"] == "fail" and row["pass"] is False
    assert "gagal tetap gagal" in row["note"]
    assert any(w.startswith("FAIL") for w in result["warnings"])


def test_unconverged_sf_0_048_is_fail_not_ok(monkeypatch):
    result = _fea(monkeypatch, 0.048, converged=False)
    assert result["verdict"] == "FAIL"
    assert _row(result, "part safety factor")["status"] == "fail"


def test_unconverged_sf_above_limit_is_not_checked_never_pass(monkeypatch):
    result = _fea(monkeypatch, 2.5, converged=False)
    assert _row(result, "part safety factor")["status"] == "not_checked"
    assert result["verdict"] not in ("PASS", "OK")


def test_converged_sf_2_69_still_passes(monkeypatch):
    result = _fea(monkeypatch, 2.69, converged=True)
    assert result["verdict"] == "PASS"
    assert _row(result, "part safety factor")["pass"] is True


def test_unbalanced_reactions_never_pass(monkeypatch):
    result = _fea(monkeypatch, 2.69, converged=True, equilibrium_pass=False)
    assert result["verdict"] != "PASS"


def test_gear_brief_65_pitting_failure_is_fail():
    result = _gear(sigma_Hlim1=750)
    row = _row(result, "S_H pinion")
    assert row["value"] == pytest.approx(0.57, abs=0.03)
    assert row["pass"] is False
    assert result["verdict"] == "FAIL"


def test_gear_brief_71_without_sigma_flim_is_not_a_full_pass():
    result = _gear(sigma_Hlim1=1500)
    assert _row(result, "S_H pinion")["pass"] is True
    row = _row(result, "S_F pinion")
    assert row["value"] is None and row["status"] == "not_checked"
    assert "σFlim" in row["note"]
    assert result["verdict"] == "OK_WITH_WARNINGS"
    assert "cek belum dinilai" in result["reason"]
    assert "S_F pinion" in result["reason"]


def test_gear_brief_96_carries_both_s_h_and_s_f_rows():
    result = _gear(sigma_Hlim1=1500, sigma_Flim1=300)
    names = {c["name"] for c in result["checks"]}
    assert {"S_H pinion", "S_H wheel", "S_F pinion", "S_F wheel"} <= names
    assert _row(result, "S_F pinion")["status"] != "not_checked"
