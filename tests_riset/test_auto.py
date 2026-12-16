"""Tes contoh hitung tangan untuk riset_rumus/auto.py.

Diekstrak dari test_aero_auto.py (tes gabungan lokal) — hanya tes domain
auto; tes struktur ditulis ulang per domain di bawah.
Nilai harapan dari contoh sumber di file riset atau hitung tangan
di komentar, bukan dari menjalankan fungsi itu sendiri.
Jalankan: python -m pytest tests_riset/test_auto.py -q
"""
import math
from collections import Counter

import pytest

from riset_rumus import auto as auto

approx = pytest.approx

def test_gear_ratio():
    r = auto.gear_ratio(40, 20, n_in=3000)  # i=2; n_out=1500
    assert r["ratio"] == approx(2.0)
    assert r["n_out"] == approx(1500.0)

def test_drivetrain_output():
    # T_out=100*10*0,9=900; v=2*pi*0,3*3000/(60*10)=3pi=9,42478
    # F_t=100*10*0,9/0,3=3000
    r = auto.drivetrain_output(100, 10, 0.9, engine_rpm=3000, wheel_radius=0.3,
                               traction_ratio=10, traction_eta=0.9)
    assert r["t_out_nm"] == approx(900.0)
    assert r["vehicle_speed_ms"] == approx(9.424777961)
    assert r["traction_force_n"] == approx(3000.0)

def test_total_efficiency():
    # 0,9*0,95=0,855; P_out=855, rugi=145 dari 1000 W
    r = auto.total_efficiency([0.9, 0.95], p_in=1000)
    assert r["eta_total"] == approx(0.855)
    assert r["p_out_w"] == approx(855.0)
    assert r["p_loss_w"] == approx(145.0)

def test_worm_gear_efficiency():
    # gamma=30°, mu=tan30 -> rho=30°; eta=tan30/tan60=1/3
    r = auto.worm_gear_efficiency(math.radians(30), math.tan(math.radians(30)))
    assert r["eta"] == approx(1.0 / 3.0)

def test_planetary_ratio():
    assert auto.planetary_ratio(72, 24) == approx(4.0)               # 1+72/24
    assert auto.planetary_ratio(72, 24, "carrier_fixed") == approx(-3.0)
    assert auto.planetary_ratio(72, 24, "locked") == approx(1.0)

def test_open_differential():
    r = auto.open_differential(n_left=100, n_right=200, t_carrier=400)
    assert r["n_carrier"] == approx(150.0)   # (100+200)/2
    assert r["t_left"] == approx(200.0)
    assert r["t_right"] == approx(200.0)

def test_friction_clutch_torque():
    # wear: r_e=(0,10+0,06)/2=0,08; T=2*0,3*5000*0,08=240
    r = auto.friction_clutch_torque(2, 0.3, 5000, 0.10, 0.06)
    assert r["r_effective_m"] == approx(0.08)
    assert r["torque_capacity_nm"] == approx(240.0)
    # pressure: r_e=(2/3)(0,10^3-0,06^3)/(0,10^2-0,06^2)=0,0816667
    r = auto.friction_clutch_torque(2, 0.3, 5000, 0.10, 0.06, mode="uniform_pressure")
    assert r["r_effective_m"] == approx(0.08166666667)

def test_braking_energy():
    # 0,5*1000*20^2=200000 J; +turun 10 m: 1000*9,80665*10=98066,5
    assert auto.braking_energy(1000, 20) == approx(200000.0)
    assert auto.braking_energy(1000, 20, delta_h_drop=10) == approx(298066.5)

def test_braking_power():
    # P_avg=200000/4=50000; P_peak=500*20/0,25=40000
    r = auto.braking_power(e_brake=200000, t_stop=4, t_brake=500,
                           v_initial=20, wheel_radius=0.25)
    assert r["p_avg_w"] == approx(50000.0)
    assert r["p_peak_w"] == approx(40000.0)

def test_disc_brake_pad():
    # F_pad=500/(2*0,4*0,12)=5208,33; p=5208,33/0,005=1041666,7 Pa
    r = auto.disc_brake_pad(torque=500, mu_pad=0.4, r_effective=0.12, pad_area=0.005)
    assert r["f_pad_n"] == approx(5208.333333)
    assert r["p_pad_pa"] == approx(1041666.667)
    # r_e wear dari r_o=0,14 r_i=0,10 -> 0,12
    r = auto.disc_brake_pad(torque=500, mu_pad=0.4, r_outer=0.14, r_inner=0.10)
    assert r["r_effective_m"] == approx(0.12)

def test_stopping_distance_mfdd():
    # s=20^2/(2*5)=40 m; MFDD=(80^2-10^2)/(25,92*40)=6300/1036,8=6,07639
    r = auto.stopping_distance_mfdd(v_initial=20, deceleration=5,
                                    v_b_kmh=80, v_e_kmh=10, s_b=10, s_e=50)
    assert r["stopping_distance_m"] == approx(40.0)
    assert r["mfdd_ms2"] == approx(6.076388889)

def test_longitudinal_load_transfer():
    # dFz=1200*5*0,5/2,7=1111,11; depan=1200*9,80665/2+1111,11=6995,10
    # belakang=5883,99-1111,11=4772,88; beta=0,5+(5/9,80665)*(0,5/2,7)=0,594418
    r = auto.longitudinal_load_transfer(1200, 5, 0.5, 2.7, cg_to_rear=1.35)
    assert r["delta_fz_n"] == approx(1111.111111)
    assert r["fz_front_n"] == approx(6995.101111)
    assert r["fz_rear_n"] == approx(4772.878889)
    assert r["beta_front_ideal"] == approx(0.5944181679)

def test_helical_spring_shear_rate():
    # k=79e9*0,005^4/(8*0,04^3*8)=12054,44 N/m; C=8
    # K_W=31/28+0,615/8=1,184018; tau=K_W*8*100*0,04/(pi*0,005^3)=96,48 MPa
    r = auto.helical_spring_shear_rate(79e9, 0.005, 0.04, 8, force=100)
    assert r["spring_rate_n_m"] == approx(12054.44336)
    assert r["spring_index"] == approx(8.0)
    assert r["wahl_factor"] == approx(1.184017857)
    assert r["shear_stress_pa"] == approx(96482454.87)
    assert r["deflection_m"] == approx(0.008295696203)

def test_wheel_rate():
    assert auto.wheel_rate(30000, 0.7) == approx(14700.0)  # 30000*0,49

def test_ride_rate_frequency():
    # K_ride=14700*200000/214700=13693,53; f=sqrt(13693,53/300)/(2pi)=1,07527
    r = auto.ride_rate_frequency(14700, 200000, 300)
    assert r["k_ride_n_m"] == approx(13693.52585)
    assert r["f_ride_hz"] == approx(1.075269054)

def test_wheel_hop_damping():
    # f=sqrt((14700+200000)/40)/(2pi)=11,6602
    # zeta=2000/(2*sqrt(13693,53*300))=2000/4053,67=0,493380
    r = auto.wheel_hop_damping(14700, 200000, 40, damping_at_wheel=2000,
                               k_ride=13693.52585, sprung_mass=300)
    assert r["f_wheel_hop_hz"] == approx(11.66020426)
    assert r["zeta_sprung"] == approx(0.4933802147)

def test_static_deflection_frequency():
    # sumber: f=1,0 Hz <-> delta=248,4 mm; f=1,5 Hz <-> 110,4 mm
    assert auto.static_deflection_frequency(frequency=1.0)["delta_static_m"] == approx(0.2484, abs=1e-4)
    assert auto.static_deflection_frequency(frequency=1.5)["delta_static_m"] == approx(0.1104, abs=1e-4)
    assert auto.static_deflection_frequency(delta_static=0.248406)["frequency_hz"] == approx(1.0, abs=1e-3)

def test_roll_stiffness():
    # pegas: 0,5*20000*1,5^2=22500; J=pi*0,02^4/32=1,5708e-8
    # bar: 79e9*J/1,0*(1,5/0,25)^2=44673,45; total 67173,45
    r = auto.roll_stiffness(20000, 1.5, shear_modulus=79e9, bar_outer_d=0.02,
                            bar_length=1.0, arm_length=0.25)
    assert r["k_roll_springs_nm_rad"] == approx(22500.0)
    assert r["k_roll_bar_nm_rad"] == approx(44673.44753)
    assert r["k_roll_total_nm_rad"] == approx(67173.44753)

def test_load_transfer_distribution():
    # lateral total=1200*8*0,5/1,5=3200; long=1200*5*0,5/2,7=1111,11
    # share depan=30000/50000=0,6 -> 1920/1280
    r = auto.load_transfer_distribution(1200, lateral_accel=8, cg_height=0.5, track=1.5,
                                        k_roll_front=30000, k_roll_rear=20000,
                                        longitudinal_accel=5, wheelbase=2.7)
    assert r["delta_fz_lateral_total_n"] == approx(3200.0)
    assert r["delta_fz_longitudinal_n"] == approx(1111.111111)
    assert r["front_elastic_share"] == approx(0.6)
    assert r["delta_fz_front_elastic_n"] == approx(1920.0)
    assert r["delta_fz_rear_elastic_n"] == approx(1280.0)

def test_basquin_life():
    # N=0,5*(100/1000)^(1/-0,1)=0,5*10^10=5e9; knee: 1e6*(100/200)^5=31250
    r = auto.basquin_life(100, sigma_f_prime=1000, b_exp=-0.1)
    assert r["n_basquin"] == approx(5e9)
    r = auto.basquin_life(200, n_knee=1e6, sigma_knee=100, k_slope=5)
    assert r["n_knee_form"] == approx(31250.0)

def test_endurance_limit():
    # R_m=600: S'_e=300; Marin 0,8*0,9=0,72 -> S_e=216; R_m>1400 -> cap 700
    r = auto.endurance_limit(600, marin_factors=[0.8, 0.9])
    assert r["s_e_prime_mpa"] == approx(300.0)
    assert r["s_e_mpa"] == approx(216.0)
    assert auto.endurance_limit(2000)["s_e_prime_mpa"] == approx(700.0)

def test_mean_stress_correction():
    # contoh sumber: sa=120, sm=150, Se=174, Rm=600
    # Goodman n=1/(120/174+150/600)=1,06422; sigma_ar=120/(1-150/600)=160
    # Gerber n=1,29745 (sumber ~1,30)
    r = auto.mean_stress_correction(120, 150, 174, 600)
    assert r["n_goodman"] == approx(1.064220183)
    assert r["sigma_ar_goodman"] == approx(160.0)
    assert r["n_gerber"] == approx(1.297445146)

def test_miner_damage():
    # D=1000/10000+500/1000=0,6; utilisasi thd 0,5 -> 1,2; H=0,5/0,6=0,8333
    r = auto.miner_damage([(1000, 10000), (500, 1000)], d_allow=0.5)
    assert r["damage"] == approx(0.6)
    assert r["utilisation"] == approx(1.2)
    assert r["spectrum_repeats_to_allow"] == approx(0.8333333333)


def test_entries_structure_and_counts():
    assert len(auto.ENTRIES) == 34
    # code = kode file riset (boleh berulang per file di mech/math/phys);
    # yang unik adalah name.
    names = [e["name"] for e in auto.ENTRIES]
    assert len(set(names)) == len(names)
    for e in auto.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["impl"] is None:
            assert e["reason"]
        else:
            # impl boleh ada untuk entri belum yakin (civil/ship), tetapi
            # evaluate() memblokirnya jadi not_checked — lihat tes di bawah.
            assert e["reason"] is None
            assert callable(getattr(auto, e["impl"]))
    assert sum(e["confident"] for e in auto.ENTRIES) == 24
    assert sum(bool(e["impl"]) for e in auto.ENTRIES) == 23


def test_confident_false_always_not_checked_belum_terverifikasi():
    for e in auto.ENTRIES:
        if not e["confident"]:
            r = auto.evaluate(e["name"])
            assert r["status"] == "not_checked", e["code"]
            assert "rumus belum terverifikasi" in r["reason"], e["code"]
