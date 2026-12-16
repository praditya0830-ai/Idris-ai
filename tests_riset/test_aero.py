"""Tes contoh hitung tangan untuk riset_rumus/aero.py.

Diekstrak dari test_aero_auto.py (tes gabungan lokal) — hanya tes domain
aero; tes struktur ditulis ulang per domain di bawah.
Nilai harapan dari contoh sumber di file riset atau hitung tangan
di komentar, bukan dari menjalankan fungsi itu sendiri.
Jalankan: python -m pytest tests_riset/test_aero.py -q
"""
import math
from collections import Counter

import pytest

from riset_rumus import aero as aero

approx = pytest.approx

def test_shaft_power_torque():
    # P=100*10=1000 W; T_out=0,9*4*50=180; T_bersama=2000/10=200
    r = aero.shaft_power_torque(torque=100, omega=10, t_in=50, ratio=4,
                                eta=0.9, p_oei_total=2000)
    assert r["power_w"] == approx(1000.0)
    assert r["t_out_nm"] == approx(180.0)
    assert r["t_shared_nm"] == approx(200.0)

def test_freewheel_torque():
    assert aero.freewheel_torque(10, 9, 50) == 50.0   # menggerakkan
    assert aero.freewheel_torque(8, 9, 50) == 0.0     # overrunning/autorotasi

def test_load_factor():
    # L/W=2000/1000=2; 1/cos60=2; pull-up 1+20^2/(10*40)=2
    r = aero.load_factor(lift=2000, weight=1000, bank_angle_rad=math.radians(60),
                         velocity=20, radius=40, g=10)
    assert r["n_lift_weight"] == approx(2.0)
    assert r["n_banked_turn"] == approx(2.0)
    assert r["n_pull_up"] == approx(2.0)

def test_stall_boundary():
    # (40/20)^2=4; V_A=20*sqrt(4)=40; V_S=sqrt(2*612,5/(1,225*1))=sqrt(1000)
    r = aero.stall_boundary(velocity=40, v_stall=20, n_limit=4)
    assert r["n_stall"] == approx(4.0)
    assert r["v_manoeuvre_ms"] == approx(40.0)
    r = aero.stall_boundary(rho=1.225, wing_loading=612.5, cl_max=1.0)
    assert r["v_stall_ms"] == approx(31.6227766017)

def test_limit_load_factor_25_337():
    # W=14000 lb: 2,1+24000/24000=3,1; W besar -> jepit 2,5; W kecil -> jepit 3,8
    assert aero.limit_load_factor_25_337(14000)["n_positive_limit"] == approx(3.1)
    assert aero.limit_load_factor_25_337(1_000_000)["n_positive_limit"] == approx(2.5)
    assert aero.limit_load_factor_25_337(1000)["n_positive_limit"] == approx(3.8)
    assert aero.limit_load_factor_25_337(14000)["n_negative_limit"] == approx(-1.0)

def test_gust_load_factor():
    # mu=10: K_g=8,8/15,3=0,575163; dn=K_g*1,225*10*50*5/(2*3000)=0,293573
    r = aero.gust_load_factor(u_e=10, v_e=50, lift_slope_a=5, wing_loading=3000, mu=10)
    assert r["k_g"] == approx(0.5751633987)
    assert r["delta_n"] == approx(0.2935729847)
    assert r["n_gust_plus"] == approx(1.2935729847)

def test_ultimate_load():
    assert aero.ultimate_load(1000) == approx(1500.0)  # 1,5*1000

def test_fitting_design_load():
    assert aero.fitting_design_load(1000) == approx(1725.0)  # 1,5*1,15*1000
    with pytest.raises(ValueError):
        aero.fitting_design_load(1000, k_fit=1.10)

def test_casting_design_load():
    assert aero.casting_design_load(1000, k_cast=1.25) == approx(1875.0)

def test_plate_buckling_stress():
    # 4*pi^2*70000/(12*(1-0,09))*(2/100)^2 = 101,227 MPa
    assert aero.plate_buckling_stress(70000, 2, 100) == approx(101.2267118)

def test_plate_shear_buckling_stress():
    # a=2b: k_s=5,34+4*(1/2)^2=6,34; tau=101,2267*6,34/4=160,444 MPa
    r = aero.plate_shear_buckling_stress(70000, 2, 100, length=200)
    assert r["k_s"] == approx(6.34)
    assert r["tau_cr"] == approx(160.4443382)

def test_postbuckling_correction():
    # Faulkner beta=2: 2/2-1/4=0,75; beta<1 -> 1
    # Johnson-Ostenfeld sy=300, sE=400: 300*(1-300/1600)=243,75; sE=100<=150 -> 100
    r = aero.postbuckling_correction(beta=2, sigma_elastic=400, sigma_yield=300)
    assert r["b_eff_ratio_faulkner"] == approx(0.75)
    assert r["sigma_cr_johnson_ostenfeld"] == approx(243.75)
    assert aero.postbuckling_correction(beta=0.5)["b_eff_ratio_faulkner"] == approx(1.0)
    r = aero.postbuckling_correction(sigma_elastic=100, sigma_yield=300)
    assert r["sigma_cr_johnson_ostenfeld"] == approx(100.0)

def test_shell_axial_buckling():
    # sigma_cl=70000/(500*sqrt(3*0,91))=84,732; phi=sqrt(500)/16=1,39754
    # gamma_a=1-0,901*(1-e^-phi)=0,321731; sigma_cr=27,2608; P_cr=sigma_cr*2*pi*500
    r = aero.shell_axial_buckling(70000, 1, 500)
    assert r["sigma_cl"] == approx(84.73185457)
    assert r["gamma_axial"] == approx(0.32173055596)
    assert r["sigma_cr"] == approx(27.26082668)
    assert r["p_cr"] == approx(85642.41283)

def test_shell_combined():
    # 0,3+0,4+0,2=0,9<=1 lulus; sigma_b=3141,59/(pi*100^2*1)=0,1; p=0,56*10=5,6
    r = aero.shell_combined(r_axial=0.3, r_bending=0.4, r_pressure=0.2,
                            moment=3141.592653589793, radius=100, thickness=1, p_cl=10)
    assert r["interaction_sum"] == approx(0.9)
    assert r["passes_screening"] is True
    assert r["sigma_bending"] == approx(0.1)
    assert r["p_allow"] == approx(5.6)

def test_rivet_joint_strength():
    # P_s=4*(pi*25/4)*200=15707,96; P_b=4*5*2*400=16000; P_t=35*2*300=21000
    # P_joint=15707,96; eta=15707,96/(40*2*300)=0,654498
    r = aero.rivet_joint_strength(4, 1, 5, 2, 40, tau_allow=200,
                                  sigma_bearing_allow=400, sigma_tensile_allow=300)
    assert r["p_shear"] == approx(15707.9632679)
    assert r["p_bearing"] == approx(16000.0)
    assert r["p_tearing"] == approx(21000.0)
    assert r["p_joint"] == approx(15707.9632679)
    assert r["efficiency"] == approx(0.6544984695)

def test_stress_intensity_factor():
    # 1*100*sqrt(pi*0,01)=100*0,177245=17,7245 MPa√m
    assert aero.stress_intensity_factor(1.0, 100, 0.01) == approx(17.72453851)

def test_paris_crack_growth_rate():
    # 1e-11*10^3=1e-8 m/siklus
    assert aero.paris_crack_growth_rate(1e-11, 10, 3) == approx(1e-8)

def test_crack_growth_life():
    # m=3: (0,01^-0,5-0,001^-0,5)/[1e-11*(100√pi)^3*(-0,5)] = 776634 siklus
    assert aero.crack_growth_life(1e-11, 1.0, 100, 0.001, 0.01, 3) == approx(776634.4445)
    # m=2: ln(10)/[1e-11*(100√pi)^2] = 7329356 siklus
    assert aero.crack_growth_life(1e-11, 1.0, 100, 0.001, 0.01, 2) == approx(7329355.9888)

def test_critical_crack_size():
    # a_c=(30/100)^2/pi=0,0286479 m
    r = aero.critical_crack_size(30, 1.0, 100)
    assert r["a_critical"] == approx(0.02864788976)

def test_hover_induced_velocity():
    # sqrt(2450/(2*1,225*10))=sqrt(100)=10 m/s
    assert aero.hover_induced_velocity(2450, 1.225, 10) == approx(10.0)

def test_ideal_hover_power():
    assert aero.ideal_hover_power(2450, 1.225, 10) == approx(24500.0)  # T*v_h

def test_disk_loading():
    # DL=2450/10=245; P_i/W=sqrt(245/(2*1,225))=sqrt(100)=10
    r = aero.disk_loading(2450, 10, rho=1.225, weight=2450)
    assert r["disk_loading_n_m2"] == approx(245.0)
    assert r["ideal_power_per_weight"] == approx(10.0)

def test_figure_of_merit():
    assert aero.figure_of_merit(24500, 35000)["figure_of_merit"] == approx(0.7)
    # model: P=1,1*20000+3000=25000; FM=20000/25000=0,8
    r = aero.figure_of_merit(k_induced=1.1, p_induced=20000, p_profile=3000)
    assert r["p_actual_model_w"] == approx(25000.0)
    assert r["figure_of_merit"] == approx(0.8)

def test_profile_power():
    # C_P0=0,08*0,01/8=0,0001; P0=0,0001*1,225*10*100^3=1225 W
    r = aero.profile_power(0.08, 0.01, 1.225, 10, 100)
    assert r["c_p0"] == approx(0.0001)
    assert r["p_profile_w"] == approx(1225.0)

def test_thrust_power_coefficients():
    # C_T=2450/(1,225*10*100^2)=0,02; C_P,ideal=0,02^1,5/√2=0,002
    # C_P=24500/(1,225*10*100^3)=0,002
    r = aero.thrust_power_coefficients(2450, 1.225, 10, 100, power=24500)
    assert r["c_t"] == approx(0.02)
    assert r["c_p_ideal"] == approx(0.002)
    assert r["c_p"] == approx(0.002)

def test_campbell_critical_speed():
    # n_kritis=60*30/2=900 rpm; f_eks=2*600/60=20 Hz
    r = aero.campbell_critical_speed(f_natural=30, order=2, rpm=600)
    assert r["n_critical_rpm"] == approx(900.0)
    assert r["f_excitation_hz"] == approx(20.0)

def test_n_per_rev_frequency():
    # contoh sumber: 5 bilah, 393 rpm -> 5*393/60=32,75 Hz
    assert aero.n_per_rev_frequency(5, 393) == approx(32.75)

def test_gear_mesh_frequency():
    # f_shaft=3000/60=50; f_m=20*50=1000; harmonik2=2000; sideband 950/1050
    r = aero.gear_mesh_frequency(20, 3000, harmonic=2, sideband_order=1)
    assert r["f_mesh_hz"] == approx(1000.0)
    assert r["f_harmonic_hz"] == approx(2000.0)
    assert r["sideband_low_hz"] == approx(950.0)
    assert r["sideband_high_hz"] == approx(1050.0)


def test_entries_structure_and_counts():
    assert len(aero.ENTRIES) == 39
    # code = kode file riset (boleh berulang per file di mech/math/phys);
    # yang unik adalah name.
    names = [e["name"] for e in aero.ENTRIES]
    assert len(set(names)) == len(names)
    for e in aero.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["impl"] is None:
            assert e["reason"]
        else:
            # impl boleh ada untuk entri belum yakin (civil/ship), tetapi
            # evaluate() memblokirnya jadi not_checked — lihat tes di bawah.
            assert e["reason"] is None
            assert callable(getattr(aero, e["impl"]))
    assert sum(e["confident"] for e in aero.ENTRIES) == 33
    assert sum(bool(e["impl"]) for e in aero.ENTRIES) == 28


def test_confident_false_always_not_checked_belum_terverifikasi():
    for e in aero.ENTRIES:
        if not e["confident"]:
            r = aero.evaluate(e["name"])
            assert r["status"] == "not_checked", e["code"]
            assert "rumus belum terverifikasi" in r["reason"], e["code"]
