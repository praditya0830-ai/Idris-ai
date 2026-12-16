"""Tes contoh hitung tangan untuk riset_rumus/elec.py.

Diekstrak dari test_elec_mat.py (tes gabungan lokal) — hanya tes domain
elec; tes struktur ditulis ulang per domain di bawah.
Nilai harapan dari contoh sumber di file riset atau hitung tangan
di komentar, bukan dari menjalankan fungsi itu sendiri.
Jalankan: python -m pytest tests_riset/test_elec.py -q
"""
import math
from collections import Counter

import pytest

from riset_rumus import elec as elec

def test_shaft_torque_power():
    # omega = 2*pi*1500/60 = 157,08 rad/s; T = 7500/157,08 = 47,75 N.m
    r = elec.shaft_torque_power(power_w=7500, speed_rpm=1500)
    assert r["omega_rad_s"] == pytest.approx(157.0796, rel=1e-4)
    assert r["torque_nm"] == pytest.approx(47.7465, rel=1e-4)
    # balik: P = T*omega; contoh sumber 37,3 kW @1750 rpm -> 203,5 N.m
    r = elec.shaft_torque_power(power_w=37300, speed_rpm=1750)
    assert r["torque_nm"] == pytest.approx(203.5, abs=0.2)

def test_three_phase_input_current():
    # contoh riset: 7,5 kW, 400 V, eta 0,88, pf 0,85 -> I_FL ~ 14,5 A
    r = elec.three_phase_input_current(400, 0.85, p_out_w=7500,
                                       efficiency=0.88)
    assert r["i_line_a"] == pytest.approx(14.5, abs=0.05)
    assert r["p_in_w"] == pytest.approx(7500 / 0.88, rel=1e-9)
    # P_in = sqrt(3)*400*10*0,85 = 5889 W
    r = elec.three_phase_input_current(400, 0.85, i_line_a=10)
    assert r["p_in_w"] == pytest.approx(5889.0, abs=1.0)

def test_motor_efficiency_losses():
    # P_out 7,5 kW, eta 0,88 -> P_in 8,52 kW, rugi ~1,02 kW (contoh riset)
    r = elec.motor_efficiency_losses(p_out_w=7500, efficiency=0.88)
    assert r["p_in_w"] == pytest.approx(8522.7, abs=0.1)
    assert r["p_loss_w"] == pytest.approx(1022.7, abs=0.1)
    r = elec.motor_efficiency_losses(p_out_w=880, p_in_w=1000)
    assert r["efficiency"] == pytest.approx(0.88)

def test_induction_speed_slip():
    # 4 kutub 50 Hz -> n_s 1500; n 1470 -> s 0,02; f_r 1 Hz
    r = elec.induction_speed_slip(50, 4, speed_rpm=1470)
    assert r["n_sync_rpm"] == 1500
    assert r["slip"] == pytest.approx(0.02)
    assert r["rotor_freq_hz"] == pytest.approx(1.0)
    # contoh sumber: 60 Hz 4 kutub n_s 1800, rotor 1750 -> s 2,8%
    r = elec.induction_speed_slip(60, 4, speed_rpm=1750)
    assert r["slip"] == pytest.approx(0.0278, abs=1e-4)

def test_air_gap_power_split():
    # contoh riset: P_ag 8 kW, s 0,03 -> rugi rotor 240 W, P_mech 7,76 kW,
    # T_e = 8000/157,08 = 50,9 N.m
    r = elec.air_gap_power_split(8000, 0.03, n_sync_rpm=1500)
    assert r["p_cu_rotor_w"] == pytest.approx(240)
    assert r["p_mech_w"] == pytest.approx(7760)
    assert r["torque_em_nm"] == pytest.approx(50.93, abs=0.01)

def test_winding_temp_resistance():
    # contoh sumber: R_ref 0,500 @20C, R_hot 0,650 -> 96,35 C
    r = elec.winding_temp_resistance(0.650, 0.500, 20)
    assert r["t_hot_c"] == pytest.approx(96.35, abs=1e-9)

def test_thermal_resistance():
    # contoh AN761: theta 53 C/W, P 1,62 W -> delta_T 85,86 C
    r = elec.thermal_resistance(power_w=1.62, theta_c_per_w=53)
    assert r["delta_t_c"] == pytest.approx(85.86)
    r = elec.thermal_resistance(power_w=2, delta_t_c=50)
    assert r["theta_c_per_w"] == pytest.approx(25)

def test_junction_temp_heatsink_series():
    # contoh riset: P 5 W, TA 45, theta 3/1,5/6 -> Tsink 75, Tcase 82,5, Tj 97,5
    r = elec.junction_temp_heatsink_series(5, 45, 3, 1.5, 6)
    assert r["t_sink_c"] == pytest.approx(75)
    assert r["t_case_c"] == pytest.approx(82.5)
    assert r["t_junction_c"] == pytest.approx(97.5)

def test_required_heatsink_theta_sa():
    # contoh AN761: (150-70)/1,62 - (3+1,5) = 44,9 C/W
    r = elec.required_heatsink_theta_sa(1.62, 70, 150, 3.0, 1.5)
    assert r["theta_sa_max_c_per_w"] == pytest.approx(44.88, abs=0.01)
    assert r["passive_heatsink_possible"] is True
    # anggaran habis -> negatif, heatsink pasif tidak mungkin
    r = elec.required_heatsink_theta_sa(100, 70, 150, 3.0, 1.5)
    assert r["theta_sa_max_c_per_w"] < 0
    assert r["passive_heatsink_possible"] is False

def test_junction_temp_from_case():
    # contoh AN-1604: TC 75 C, P 70 W, thetaJC 1,57 -> Tj 184,9 C
    r = elec.junction_temp_from_case(70, 75, 1.57)
    assert r["t_junction_c"] == pytest.approx(184.9)

def test_power_derating_linear():
    # TPS54325: TJ 125, TA 85, thetaJA 44,5 -> PD,maks ~0,9 W (sumber)
    r = elec.power_derating_linear(85, tj_max_c=125, theta_c_per_w=44.5)
    assert r["p_max_w"] == pytest.approx(0.899, abs=0.001)
    assert r["derate_w_per_c"] == pytest.approx(0.02247, abs=1e-5)
    # penguat RF: 89,4 W @85C, derate 0,636 W/C -> @95C 83,04 W (sumber)
    r = elec.power_derating_linear(95, p_rating_w=89.4, t_ref_c=85,
                                   derate_w_per_c=0.636)
    assert r["p_max_w"] == pytest.approx(83.04)
    # di bawah Tref rating penuh
    r = elec.power_derating_linear(50, p_rating_w=89.4, t_ref_c=85,
                                   derate_w_per_c=0.636)
    assert r["p_max_w"] == 89.4


def test_entries_structure_and_counts():
    assert len(elec.ENTRIES) == 41
    # code = kode file riset (boleh berulang per file di mech/math/phys);
    # yang unik adalah name.
    names = [e["name"] for e in elec.ENTRIES]
    assert len(set(names)) == len(names)
    for e in elec.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["impl"] is None:
            assert e["reason"]
        else:
            # impl boleh ada untuk entri belum yakin (civil/ship), tetapi
            # evaluate() memblokirnya jadi not_checked — lihat tes di bawah.
            assert e["reason"] is None
            assert callable(getattr(elec, e["impl"]))
    assert sum(e["confident"] for e in elec.ENTRIES) == 11
    assert sum(bool(e["impl"]) for e in elec.ENTRIES) == 11


def test_confident_false_always_not_checked_belum_terverifikasi():
    for e in elec.ENTRIES:
        if not e["confident"]:
            r = elec.evaluate(e["name"])
            assert r["status"] == "not_checked", e["code"]
            assert "rumus belum terverifikasi" in r["reason"], e["code"]
