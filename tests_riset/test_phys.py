"""Tes contoh hitung tangan untuk riset_rumus/phys.py.

Diekstrak dari test_phys_mech.py (tes gabungan lokal) — hanya tes domain
phys; tes struktur ditulis ulang per domain di bawah.
Nilai harapan dari contoh sumber di file riset atau hitung tangan
di komentar, bukan dari menjalankan fungsi itu sendiri.
Jalankan: python -m pytest tests_riset/test_phys.py -q
"""
import math
from collections import Counter

import pytest

from riset_rumus import phys as phys

def test_basic_stresses():
    # Contoh riset: P=10 kN, A=100 mm2=1e-4 m2 -> 100 MPa
    # M=100 N*m, S=1000 mm3=1e-6 m3 -> 100 MPa
    out = phys.basic_stresses(P=10000, A=1e-4, M=100, S=1e-6)
    assert out["sigma_axial"] == pytest.approx(100e6)
    assert out["sigma_bending_max"] == pytest.approx(100e6)
    # tau puntir: T=100, r=0,01, J=pi*0,02^4/32=1,5708e-8
    # tau=100*0,01/1,5708e-8=63,66 MPa
    out = phys.basic_stresses(T=100, r=0.01, J=math.pi * 0.02 ** 4 / 32)
    assert out["tau_torsion"] == pytest.approx(63.662e6, rel=1e-3)
    # tau geser: V*Q/(I*b)=1000*1e-6/(1e-8*0,01)=10 MPa
    out = phys.basic_stresses(V=1000, Q=1e-6, I=1e-8, b=0.01)
    assert out["tau_shear"] == pytest.approx(10e6)

def test_principal_stresses_plane():
    # Contoh riset: sx=100, sy=0, txy=0 -> s1=100, s2=0, tau_abs=50
    out = phys.principal_stresses_plane(100, 0, 0)
    assert out["sigma1"] == pytest.approx(100)
    assert out["sigma2"] == pytest.approx(0)
    assert out["tau_abs_max"] == pytest.approx(50)
    # Geser murni txy=50: s1=50, s2=-50
    out = phys.principal_stresses_plane(0, 0, 50)
    assert out["sigma1"] == pytest.approx(50)
    assert out["sigma2"] == pytest.approx(-50)

def test_von_mises():
    # sqrt((50^2+50^2+100^2)/2)=sqrt(7500)=86,60 (contoh riset)
    assert phys.von_mises(100, 50, 0) == pytest.approx(86.6025, rel=1e-4)
    # Hidrostatik murni -> 0
    assert phys.von_mises(80, 80, 80) == pytest.approx(0)

def test_tresca_equivalent():
    # Contoh riset: max|dsigma|=100 vs von Mises 86,6
    assert phys.tresca_equivalent(100, 50, 0) == pytest.approx(100)
    assert phys.tresca_equivalent(50, -50, 0) == pytest.approx(100)

def test_euler_buckling():
    # Contoh riset: E=200 GPa, I=1,04e6 mm4=1,0417e-6 m4, K=1, L=3 m
    # P_cr=pi^2*200e9*1,0417e-6/9=228,5 kN
    out = phys.euler_buckling(200e9, 100 * 50 ** 3 / 12 * 1e-12, 1, 3,
                              A=50 * 100 * 1e-6)
    assert out["P_cr"] == pytest.approx(228500, rel=2e-3)
    assert out["sigma_cr"] == pytest.approx(45.7e6, rel=2e-3)

def test_thin_wall_pressure_vessel():
    # Contoh riset: p=2 MPa, r=100 mm, t=5 mm -> hoop 40, aksial 20 MPa
    out = phys.thin_wall_pressure_vessel(2e6, 0.1, 0.005)
    assert out["sigma_hoop"] == pytest.approx(40e6)
    assert out["sigma_axial"] == pytest.approx(20e6)
    out = phys.thin_wall_pressure_vessel(2e6, 0.1, 0.005, shape="sphere")
    assert out["sigma_membrane"] == pytest.approx(20e6)

def test_lame_thick_cylinder():
    # Contoh riset: p=10 MPa, ri=100, ro=110 mm
    # hoop maks=10*(12100+10000)/2100=105,24 MPa
    out = phys.lame_thick_cylinder(10, 100, 110, r=100)
    assert out["sigma_theta_max_inner"] == pytest.approx(105.238, rel=1e-4)
    assert out["sigma_r_inner"] == pytest.approx(-10)
    assert out["sigma_r"] == pytest.approx(-10)  # di dinding dalam
    # Di dinding luar sigma_r=0
    out = phys.lame_thick_cylinder(10, 100, 110, r=110)
    assert out["sigma_r"] == pytest.approx(0, abs=1e-9)

def test_hertz_contact():
    # Contoh riset: bola R=10 mm, F=100 N, E*=110 GPa
    # a=0,190 mm, p0=1327,9 MPa
    out = phys.hertz_contact(100, 110e9, 0.01)
    assert out["a"] == pytest.approx(0.190e-3, rel=2e-3)
    assert out["p0"] == pytest.approx(1327.9e6, rel=2e-3)
    # Garis: p0=sqrt(F*E*/(pi*R*L))=sqrt(1000*1e11/(pi*0,01*0,01))
    # =sqrt(3,183e17)=564,2 MPa
    out = phys.hertz_contact(1000, 1e11, 0.01, L=0.01)
    assert out["p0"] == pytest.approx(564.2e6, rel=1e-3)

def test_sdof_natural_frequency():
    # omega=sqrt(10000/100)=10 rad/s; f=10/(2pi)=1,5915 Hz; T=0,6283 s
    out = phys.sdof_natural_frequency(10000, 100)
    assert out["omega_n"] == pytest.approx(10)
    assert out["f_n"] == pytest.approx(1.5915, rel=1e-4)
    assert out["T_n"] == pytest.approx(0.6283, rel=1e-4)

def test_damped_sdof():
    # c_c=2*sqrt(10000*100)=2000; zeta=20/2000=0,01
    # omega_d=10*sqrt(1-0,0001)=9,9995
    out = phys.damped_sdof(10000, 100, 20)
    assert out["c_critical"] == pytest.approx(2000)
    assert out["zeta"] == pytest.approx(0.01)
    assert out["omega_d"] == pytest.approx(9.9995, rel=1e-4)

def test_logarithmic_decrement():
    # delta=2pi*0,01/sqrt(1-0,0001)=0,06284
    assert phys.logarithmic_decrement(zeta=0.01) == pytest.approx(
        0.06284, rel=1e-3)
    # ln(e/1)=1
    assert phys.logarithmic_decrement(x1=math.e, x2=1.0) == pytest.approx(1)

def test_harmonic_magnification():
    # Di r=1: M=1/(2*zeta)=1/0,1=10=Q
    out = phys.harmonic_magnification(1.0, 0.05)
    assert out["M"] == pytest.approx(10)
    assert out["Q"] == pytest.approx(10)
    # r=0 (statik): M=1
    assert phys.harmonic_magnification(0.0, 0.05)["M"] == pytest.approx(1)

def test_transmissibility():
    # r=sqrt(2): TR=1 untuk semua zeta
    assert phys.transmissibility(math.sqrt(2), 0.1) == pytest.approx(1)
    # Tanpa redaman r=2: TR=1/(r^2-1)=1/3
    assert phys.transmissibility(2.0, 0.0) == pytest.approx(1 / 3)

def test_balancing_grade():
    # Omega=2pi*3000/60=314,16 rad/s; G=0,02 mm*314,16=6,283 mm/s
    assert phys.balancing_grade(0.02, n_rpm=3000) == pytest.approx(
        6.283, rel=1e-3)

def test_permissible_unbalance():
    # U_per=9550*6,3*10/3000=200,55 g*mm
    assert phys.permissible_unbalance(6.3, 10, 3000) == pytest.approx(200.55)

def test_conduction_fourier():
    # q=50*0,01*100/0,1=500 W; R=0,1/(50*0,01)=0,2 K/W
    out = phys.conduction_fourier(50, 0.01, 200, 100, 0.1)
    assert out["q"] == pytest.approx(500)
    assert out["R_th"] == pytest.approx(0.2)

def test_convection_newton():
    # q=10*2*30=600 W
    assert phys.convection_newton(10, 2, 80, 50) == pytest.approx(600)

def test_dittus_boelter():
    # Nu=0,023*10000^0,8*1^0,4=0,023*1584,9=36,45
    out = phys.dittus_boelter(10000, 1.0, heating=True)
    assert out["Nu"] == pytest.approx(36.45, rel=1e-3)
    with pytest.raises(ValueError):
        phys.dittus_boelter(5000, 1.0)  # di luar rentang

def test_laminar_nusselt():
    assert phys.laminar_nusselt("constant_T")["Nu"] == pytest.approx(3.66)
    # h=4,36*0,6/0,02=130,8 W/(m2 K)
    out = phys.laminar_nusselt("constant_q", k_f=0.6, D=0.02)
    assert out["h"] == pytest.approx(130.8)

def test_radiation_net():
    # q=5,67e-8*1*(400^4-300^4)=5,67e-8*1,75e10=992,25 W
    assert phys.radiation_net(1.0, 1.0, 400, 300) == pytest.approx(992.25)

def test_thermal_expansion():
    # dL=12e-6*1*100=1,2 mm
    assert phys.thermal_expansion(12e-6, 1.0, 100) == pytest.approx(1.2e-3)

def test_thermal_stress_constrained():
    # sigma=200e9*12e-6*100=240 MPa (tekan bila dipanaskan)
    out = phys.thermal_stress_constrained(200e9, 12e-6, 100, A=1e-4)
    assert out["sigma_magnitude"] == pytest.approx(240e6)
    assert out["sigma_signed"] == pytest.approx(-240e6)
    assert out["F_magnitude"] == pytest.approx(24000)

def test_gearbox_heat_balance():
    # P_loss=10000*(1-0,95)=500 W; dT=500/(10*2)=25 K; T_eq=30+25=55
    out = phys.gearbox_heat_balance(10000, 0.95, K=10, A=2, T_ambient=30)
    assert out["P_loss"] == pytest.approx(500)
    assert out["delta_T"] == pytest.approx(25)
    assert out["T_eq"] == pytest.approx(55)

def test_reynolds_pipe():
    # Re=1*0,1/1e-6=100000 turbulen; Re=0,01*0,1/1e-6=1000 laminar
    out = phys.reynolds_pipe(1.0, 0.1, nu=1e-6)
    assert out["Re"] == pytest.approx(100000)
    assert out["regime"] == "turbulen"
    assert phys.reynolds_pipe(0.01, 0.1, nu=1e-6)["regime"] == "laminar"

def test_darcy_weisbach():
    # dp=0,02*(10/0,1)*1000*2^2/2=0,02*100*2000=4000 Pa
    out = phys.darcy_weisbach(0.02, 10, 0.1, 1000, 2)
    assert out["delta_p"] == pytest.approx(4000)
    # h_f=0,02*100*4/(2*9,81)=0,4077 m
    assert out["h_f"] == pytest.approx(0.4077, rel=1e-3)

def test_friction_factor():
    # Laminar: 64/1000=0,064
    assert phys.friction_factor(1000) == pytest.approx(0.064)
    # Colebrook pipa licin Re=1e5: f~0,0180 (iterasi tangan
    # 1/sqrt(f)=-2*log10(2,51/(1e5*sqrt(f))) -> f=0,01799)
    assert phys.friction_factor(1e5, epsilon=0.0, D=0.1) == pytest.approx(
        0.01799, rel=2e-3)
    with pytest.raises(ValueError):
        phys.friction_factor(3000, epsilon=0.0, D=0.1)  # transisi

def test_haaland_friction_factor():
    # Re=1e5, eps/D=0,001: 1/sqrt(f)=-1,8*log10((0,001/3,7)^1,11+6,9e-5)
    # =-1,8*log10(1,08e-4+0,69e-4)=6,747 -> f=0,02197
    assert phys.haaland_friction_factor(1e5, 0.0001, 0.1) == pytest.approx(
        0.02197, rel=2e-3)

def test_walther_viscosity_and_fit():
    # Fit dari dua titik ukur harus mengembalikan kedua titik itu
    A, B = phys.walther_fit(100.0, 313.15, 10.0, 373.15)
    assert phys.walther_viscosity(313.15, A, B) == pytest.approx(100, rel=1e-6)
    assert phys.walther_viscosity(373.15, A, B) == pytest.approx(10, rel=1e-6)
    # Di suhu tengah viskositas di antara keduanya
    assert 10 < phys.walther_viscosity(343.15, A, B) < 100

def test_hamrock_dowson():
    # U=0,05*1/(2,26e11*0,01)=2,21e-11; G=2e-8*2,26e11=4520;
    # W=100/(2,26e11*0,01^2)=4,42e-6
    # H_min=3,63*U^0,68*G^0,49*W^-0,073*(1-e^-0,68)=1,547e-5
    # h_min=H_min*Rx=1,547e-7 m; h_c=2,726e-7 m
    out = phys.hamrock_dowson(0.05, 1.0, 2.26e11, 0.01, 2e-8, 100.0, 1.0)
    assert out["U"] == pytest.approx(2.212e-11, rel=1e-3)
    assert out["G"] == pytest.approx(4520)
    assert out["h_min"] == pytest.approx(1.547e-7, rel=2e-3)
    assert out["h_c"] == pytest.approx(2.726e-7, rel=2e-3)

def test_lambda_ratio():
    # sigma=sqrt(0,5^2+0,5^2)=0,707 um; lambda=3/0,707=4,243 film penuh
    out = phys.lambda_ratio(3e-6, 0.5e-6, 0.5e-6)
    assert out["lambda"] == pytest.approx(4.243, rel=1e-3)
    assert out["regime"] == "full_film"
    assert phys.lambda_ratio(0.5e-6, 0.5e-6, 0.5e-6)["regime"] == "boundary"


def test_entries_structure_and_counts():
    assert len(phys.ENTRIES) == 37
    # code = kode file riset (boleh berulang per file di mech/math/phys);
    # yang unik adalah name.
    names = [e["name"] for e in phys.ENTRIES]
    assert len(set(names)) == len(names)
    for e in phys.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["impl"] is None:
            assert e["reason"]
        else:
            # impl boleh ada untuk entri belum yakin (civil/ship), tetapi
            # evaluate() memblokirnya jadi not_checked — lihat tes di bawah.
            assert e["reason"] is None
            assert callable(getattr(phys, e["impl"]))
    assert sum(e["confident"] for e in phys.ENTRIES) == 30
    assert sum(bool(e["impl"]) for e in phys.ENTRIES) == 30


def test_confident_false_always_not_checked_belum_terverifikasi():
    for e in phys.ENTRIES:
        if not e["confident"]:
            r = phys.evaluate(e["name"])
            assert r["status"] == "not_checked", e["code"]
            assert "rumus belum terverifikasi" in r["reason"], e["code"]
