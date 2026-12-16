"""Tes contoh hitung tangan untuk riset_rumus/mech.py.

Diekstrak dari test_phys_mech.py (tes gabungan lokal) — hanya tes domain
mech; tes struktur ditulis ulang per domain di bawah.
Nilai harapan dari contoh sumber di file riset atau hitung tangan
di komentar, bukan dari menjalankan fungsi itu sendiri.
Jalankan: python -m pytest tests_riset/test_mech.py -q
"""
import math
from collections import Counter

import pytest

from riset_rumus import mech as mech

def test_gear_geometry_and_forces():
    # m=2, z1=20, z2=40: d1=40, d2=80, a=60, u=2
    # Ft=2000*100/40=5000 N; Fr=5000*tan20=1819,9 N; Fa=0 (spur)
    out = mech.gear_geometry_and_forces(100, m_mm=2, z1=20, z2=40,
                                        alpha_t_deg=20)
    assert out["d1_mm"] == pytest.approx(40)
    assert out["d2_mm"] == pytest.approx(80)
    assert out["center_distance_mm"] == pytest.approx(60)
    assert out["ratio_u"] == pytest.approx(2)
    assert out["Ft_N"] == pytest.approx(5000)
    assert out["Fr_N"] == pytest.approx(1819.9, rel=1e-3)
    assert out["Fa_N"] == pytest.approx(0)

def test_iso6336_contact_stress():
    # Ft/(d1*b)=2000/(100*20)=1; (u+1)/u=1,5; sqrt=1,2247
    # sigmaH=2*100*1*1*1,2247*1=244,9 MPa (faktor contoh input)
    out = mech.iso6336_contact_stress(2000, 100, 20, 2, 1, 1, 1, 1,
                                      ZH=2, ZE=100, Zeps=1, Zbeta=1)
    assert out == pytest.approx(244.95, rel=1e-3)

def test_iso6336_root_stress():
    # Ft/(b*mn)=2000/(20*2)=50; *YF2*YS1,5=150 MPa
    out = mech.iso6336_root_stress(2000, 20, 2, YF=2, YS=1.5, Ybeta=1,
                                   Yeps=1, KA=1, Kv=1, KFbeta=1, KFalpha=1)
    assert out == pytest.approx(150)

def test_agma_pitting_stress_and_I():
    # I=(cos20*sin20/2)*2/3=(0,9397*0,3420/2)*0,6667=0,1071
    assert mech.agma_geometry_factor_I(20, 2) == pytest.approx(
        0.1071, rel=1e-3)
    # sigma_c=100*sqrt(2000/(100*20*0,1))=100*sqrt(10)=316,2 MPa
    out = mech.agma_pitting_stress(2000, 1, 1, 1, 1, 1, dp_mm=100, b_mm=20,
                                   I=0.1, Cp=100)
    assert out == pytest.approx(316.23, rel=1e-3)

def test_bearing_L10():
    # Bola: (50/5)^3=1000 juta rev; rol: 10^(10/3)=2154,4
    assert mech.bearing_L10(50, 5, "ball") == pytest.approx(1000)
    assert mech.bearing_L10(50, 5, "roller") == pytest.approx(2154.4, rel=1e-3)

def test_bearing_L10h():
    # 1e6*100/(60*1000)=1666,7 jam
    assert mech.bearing_L10h(100, 1000) == pytest.approx(1666.7, rel=1e-3)

def test_bearing_modified_life():
    # Lnm=0,5*2*100=100; aISO>50 dibatasi 50
    assert mech.bearing_modified_life(100, 0.5, 2)["Lnm"] == pytest.approx(100)
    out = mech.bearing_modified_life(100, 1, 80)
    assert out["aISO_used"] == 50 and out["Lnm"] == pytest.approx(5000)

def test_bearing_a1():
    # S=90%: a1=0,95*1+0,05=1,0
    assert mech.bearing_a1(90) == pytest.approx(1.0)
    # S=99%: ln(100/99)/ln(100/90)=0,0954; ^(2/3)=0,2086;
    # a1=0,95*0,2086+0,05=0,248
    assert mech.bearing_a1(99) == pytest.approx(0.248, rel=2e-3)

def test_kappa_viscosity():
    # n=1000, Dpw=100: nu1=4500/sqrt(1000)/sqrt(100)=4500/316,2=14,23
    # nu=28,46 -> kappa=2,0
    out = mech.kappa_viscosity(28.46, 1000, 100)
    assert out["nu1"] == pytest.approx(14.23, rel=1e-3)
    assert out["kappa"] == pytest.approx(2.0, rel=1e-3)

def test_bearing_static_C0_definition():
    # Deformasi 0,0001*10=0,001 mm; tegangan bola 4200 MPa
    out = mech.bearing_static_C0_definition(10, "ball")
    assert out["permanent_deformation_mm"] == pytest.approx(0.001)
    assert out["contact_stress_MPa"] == 4200
    assert mech.bearing_static_C0_definition(
        10, "roller")["contact_stress_MPa"] == 4000

def test_bearing_static_equivalent():
    # Deep groove: max(10, 0,6*10+0,5*20)=max(10,16)=16; s0=32/16=2
    out = mech.bearing_static_equivalent(10, 20, C0=32, deep_groove=True)
    assert out["P0"] == pytest.approx(16)
    assert out["s0"] == pytest.approx(2)
    # Umum tidak kurang dari Fr: 0,6*10+0,5*5=8,5 -> P0=10
    out = mech.bearing_static_equivalent(10, 5, X0=0.6, Y0=0.5)
    assert out["P0"] == pytest.approx(10)

def test_tightening_factor():
    assert mech.tightening_factor(16000, 10000) == pytest.approx(1.6)

def test_required_clamp_force():
    # max(5000, 3000+4000)=7000
    assert mech.required_clamp_force(5000, 3000, 4000) == 7000

def test_bolt_load_factor():
    # Phi=1/(3+1)=0,25; Phi_n=0,5*0,25=0,125
    # FSA=0,125*8000=1000; FPA=0,875*8000=7000
    out = mech.bolt_load_factor(3e-6, 1e-6, 0.5, FA=8000)
    assert out["Phi"] == pytest.approx(0.25)
    assert out["Phi_n"] == pytest.approx(0.125)
    assert out["FSA"] == pytest.approx(1000)
    assert out["FPA"] == pytest.approx(7000)

def test_embedding_loss():
    # FZ=0,01/(6e-6+4e-6)=0,01/1e-5=1000 N
    assert mech.embedding_loss(0.01, 6e-6, 4e-6) == pytest.approx(1000)

def test_assembly_preload():
    # FMmin=7000+0,875*8000+1000+0=15000; FMmax=1,6*15000=24000
    out = mech.assembly_preload(7000, 0.125, 8000, 1000, 0, 1.6)
    assert out["FMmin"] == pytest.approx(15000)
    assert out["FMmax"] == pytest.approx(24000)

def test_permissible_preload_FMzul():
    # Pembilang 50*0,9*900=40500; suku=1,5*(9/8)*(1,5/(9pi)+1,155*0,12)
    # =1,6875*(0,05305+0,1386)=0,3234; penyebut sqrt(1+3*0,3234^2)
    # =sqrt(1,3138)=1,1462; FMzul=40500/1,1462=35334 N
    out = mech.permissible_preload_FMzul(50, 900, 9, 8, 1.5, 0.12)
    assert out == pytest.approx(35334, rel=1e-3)

def test_tightening_torque_MA():
    # Kurung: 0,16*1,5+0,58*9*0,12+7*0,12=0,24+0,6264+0,84=1,7064 mm
    # MA=20000*1,7064=34128 N*mm=34,128 N*m
    out = mech.tightening_torque_MA(20000, 1.5, 9, 0.12, 14, 0.12)
    assert out["MA_Nmm"] == pytest.approx(34128)
    assert out["MA_Nm"] == pytest.approx(34.128)

def test_din743_nominal_stress():
    # d=20 pejal: A=pi*400/4=314,16; Wb=pi*8000/32=785,40;
    # Wt=1570,80 mm3. Mb=78540 N*mm -> sigma_b~100 MPa
    out = mech.din743_nominal_stress(20, Mb_Nmm=78540, Mt_Nmm=157080,
                                     Fzd_N=31416)
    assert out["A_mm2"] == pytest.approx(314.16, rel=1e-3)
    assert out["Wb_mm3"] == pytest.approx(785.40, rel=1e-3)
    assert out["sigma_b_MPa"] == pytest.approx(100, rel=1e-3)
    assert out["tau_t_MPa"] == pytest.approx(100, rel=1e-3)
    assert out["sigma_zd_MPa"] == pytest.approx(100, rel=1e-3)

def test_din743_component_fatigue():
    # Lentur sigmaW=0,5*1000=500; sigmaWK=500*1/2=250
    # psi=250/(2000-250)=0,14286; kasus1=250-0,14286*100=235,71
    # kasus2=250/(1+0,14286*100/200)=250/1,07143=233,33
    out = mech.din743_component_fatigue(1000, 1.0, 2.0, 100,
                                        sigma_a_MPa=200, kind="bending")
    assert out["sigmaWK_MPa"] == pytest.approx(250)
    assert out["psi"] == pytest.approx(0.14286, rel=1e-3)
    assert out["sigmaADK_case1_MPa"] == pytest.approx(235.71, rel=1e-3)
    assert out["sigmaADK_case2_MPa"] == pytest.approx(233.33, rel=1e-3)

def test_din743_fatigue_safety():
    # Hanya lentur 100/200=0,5 -> SD=2
    assert mech.din743_fatigue_safety(
        sigma_b_a=100, sigma_b_ADK=200) == pytest.approx(2)
    # Normal 0,3 + geser 0,4: SD=1/0,5=2 (segitiga 3-4-5)
    assert mech.din743_fatigue_safety(
        sigma_b_a=60, sigma_b_ADK=200,
        tau_t_a=40, tau_t_ADK=100) == pytest.approx(2)

def test_shaft_deflection_point_load():
    # Beban tengah: delta=W*L^3/(48EI)=1000/(48*200e9*1e-6)
    # =1000/9,6e6=1,0417e-4 m
    out = mech.shaft_deflection_point_load(1000, 1.0, 0.5, 0.5, 200e9, 1e-6)
    assert out["delta_at_load_m"] == pytest.approx(1.0417e-4, rel=1e-3)
    assert out["delta_at_x_m"] == pytest.approx(1.0417e-4, rel=1e-3)
    # Di tumpuan defleksi nol
    out = mech.shaft_deflection_point_load(1000, 1.0, 0.5, 0.0, 200e9, 1e-6)
    assert out["delta_at_x_m"] == pytest.approx(0, abs=1e-12)

def test_shaft_deflection_standard_cases():
    # Tengah: delta sama seperti di atas; theta=1000/(16*2e5)=3,125e-4
    out = mech.shaft_deflection_standard_cases(
        "simply_supported_center", 1000, 1.0, 200e9, 1e-6)
    assert out["delta_max_m"] == pytest.approx(1.0417e-4, rel=1e-3)
    assert out["theta_end_rad"] == pytest.approx(3.125e-4, rel=1e-3)
    # Kantilever ujung: delta=1000/(3*2e5)=1,6667e-3
    out = mech.shaft_deflection_standard_cases(
        "cantilever_end", 1000, 1.0, 200e9, 1e-6)
    assert out["delta_max_m"] == pytest.approx(1.6667e-3, rel=1e-3)

def test_shaft_torsion():
    # d=20 mm: J=pi*0,02^4/32=1,5708e-8; tau=100*0,01/J=63,66 MPa
    # phi=100*1/(80e9*J)=100/1256,6=0,07958 rad
    out = mech.shaft_torsion(100, 1.0, 80e9, 0.02)
    assert out["tau_max_Pa"] == pytest.approx(63.662e6, rel=1e-3)
    assert out["phi_rad"] == pytest.approx(0.07958, rel=1e-3)

def test_critical_speed_single_mass():
    # omega=sqrt(48*200e9*1e-6/(10*1))=sqrt(960000)=979,80 rad/s
    # n=979,80*60/(2pi)=9355 rpm
    out = mech.critical_speed_single_mass(10, 1.0, 200e9, 1e-6)
    assert out["omega_c"] == pytest.approx(979.80, rel=1e-3)
    assert out["n_c_rpm"] == pytest.approx(9355, rel=1e-3)

def test_rayleigh_critical_speed():
    # Satu massa: omega=sqrt(g/y)=sqrt(9,81/0,001)=99,05 rad/s
    out = mech.rayleigh_critical_speed([98.1], [0.001])
    assert out["omega_R"] == pytest.approx(99.05, rel=1e-3)

def test_dunkerley_critical_speed():
    # 1/omega^2=2/100^2 -> omega=100/sqrt(2)=70,71
    out = mech.dunkerley_critical_speed([100.0, 100.0])
    assert out["omega"] == pytest.approx(70.71, rel=1e-3)

def test_spline_geometry():
    # m=2, z=20, alpha=30: D=40, Db=40*cos30=34,64, s=pi
    # mayor eksternal=2*21=42; minor flat=2*18,5=37
    out = mech.spline_geometry(2, 20, 30.0)
    assert out["D_mm"] == pytest.approx(40)
    assert out["Db_mm"] == pytest.approx(34.641, rel=1e-3)
    assert out["tooth_thickness_s_mm"] == pytest.approx(math.pi)
    assert out["major_external_mm"] == pytest.approx(42)
    assert out["minor_external_flat_mm"] == pytest.approx(37)

def test_parallel_key_check():
    # F=2*100000/40=5000 N; tau=5000/(12*40)=10,42 MPa
    # p_hub=5000/(3*40)=41,67; p_shaft=5000/(5*40)=25 MPa
    out = mech.parallel_key_check(100000, 40, 12, 40, 8, 5)
    assert out["F_N"] == pytest.approx(5000)
    assert out["tau_MPa"] == pytest.approx(10.417, rel=1e-3)
    assert out["p_hub_MPa"] == pytest.approx(41.667, rel=1e-3)
    assert out["p_shaft_MPa"] == pytest.approx(25)

def test_iso286_tolerance_unit():
    # D=64: i=0,45*4+0,064=1,864 um; IT7=16i=29,82 um (belum dibulatkan)
    out = mech.iso286_tolerance_unit(64, grade=7)
    assert out["i_um"] == pytest.approx(1.864)
    assert out["IT_um_unrounded"] == pytest.approx(29.824)

def test_press_fit_pressure():
    # Sama material pejal: p=E*delta*(Do^2-d^2)/(2*d*Do^2)
    # =200000*0,02*7500/(2*50*10000)=30 MPa
    out = mech.press_fit_pressure(0.02, 50, 100, 200000, 200000, 0.3, 0.3)
    assert out == pytest.approx(30, rel=1e-9)

def test_press_fit_stresses():
    # sigma_t=30*12500/7500=50; sigma_v=sqrt(2500+1500+900)=70 MPa
    out = mech.press_fit_stresses(30, 50, 100)
    assert out["hub_sigma_t_MPa"] == pytest.approx(50)
    assert out["hub_sigma_v_MPa"] == pytest.approx(70)
    assert out["shaft_sigma_v_MPa"] == pytest.approx(30)

def test_basquin():
    # sigma_a=1000*(2*500000)^-0,1=1000*10^-0,6=251,19 MPa
    out = mech.basquin(1000, -0.1, Nf=500000)
    assert out["sigma_a_MPa"] == pytest.approx(251.19, rel=1e-3)
    # Inversnya kembali ke 500000 siklus
    out = mech.basquin(1000, -0.1, sigma_a_MPa=251.1886)
    assert out["Nf"] == pytest.approx(500000, rel=1e-3)

def test_goodman():
    # 100/200+100/400=0,75 -> n=1,333; sigma_ar=100/(1-0,25)=133,33
    out = mech.goodman(100, 100, 200, 400)
    assert out["n"] == pytest.approx(1.3333, rel=1e-3)
    assert out["sigma_ar"] == pytest.approx(133.33, rel=1e-3)

def test_gerber():
    # sigma_ar=100/(1-(200/400)^2)=100/0,75=133,33
    # n: 0,5n+0,25n^2=1 -> n^2+2n-4=0 -> n=1,2361
    out = mech.gerber(100, 200, 200, 400)
    assert out["sigma_ar"] == pytest.approx(133.33, rel=1e-3)
    assert out["n"] == pytest.approx(1.2361, rel=1e-3)

def test_miner_damage():
    # D=1000/10000+500/1000=0,1+0,5=0,6
    assert mech.miner_damage([1000, 500], [10000, 1000]) == pytest.approx(0.6)

def test_miner_variant_damage():
    # Lutut sigma_D=200, N_D=1e6, k=5; blok di bawah lutut 100 MPa
    blocks = [(1000, 100.0)]
    # Original: tanpa kerusakan di bawah lutut
    assert mech.miner_variant_damage(blocks, 200, 1e6, 5,
                                     "original") == pytest.approx(0)
    # Elementary: N=1e6*2^5=32e6 -> D=1000/32e6=3,125e-5
    assert mech.miner_variant_damage(blocks, 200, 1e6, 5,
                                     "elementary") == pytest.approx(3.125e-5)
    # Haibach tanpa eksponen input harus menolak (tidak dikarang)
    with pytest.raises(ValueError):
        mech.miner_variant_damage(blocks, 200, 1e6, 5, "haibach")
    # Di atas lutut semua varian sama: N=1e6*(200/400)^5=31250
    assert mech.miner_variant_damage([(3125, 400.0)], 200, 1e6, 5,
                                     "original") == pytest.approx(0.1)

def test_fillet_weld_throat():
    # Contoh riset: z=7 -> a=7/1,414=4,95 mm; Aw=4,95*100=494,97 mm2
    out = mech.fillet_weld_throat(7, L_eff_mm=100, F_N=10000)
    assert out["a_mm"] == pytest.approx(4.9497, rel=1e-3)
    assert out["Aw_mm2"] == pytest.approx(494.97, rel=1e-3)
    assert out["q_N_per_mm"] == pytest.approx(100)

def test_en_directional_weld():
    # lhs=sqrt(100^2+3*100^2)=200; batas1=360/(0,9*1,25)=320
    # batas2=0,9*360/1,25=259,2; utilisasi=max(0,625;0,386)=0,625
    out = mech.en_directional_weld(100, 100, 0, 360, 0.9, 1.25)
    assert out["lhs_MPa"] == pytest.approx(200)
    assert out["limit1_MPa"] == pytest.approx(320)
    assert out["limit2_MPa"] == pytest.approx(259.2)
    assert out["utilization"] == pytest.approx(0.625)

def test_en_simplified_weld():
    # f_vw_d=360/(1,732*0,9*1,25)=360/1,9486=184,75 MPa
    # Fw_Rd=184,75*5=923,8 N/mm
    out = mech.en_simplified_weld(360, 0.9, 1.25, 5)
    assert out["f_vw_d_MPa"] == pytest.approx(184.75, rel=1e-3)
    assert out["Fw_Rd_N_per_mm"] == pytest.approx(923.8, rel=1e-3)

def test_aws_fillet_capacity():
    # ASD 0,30*490=147 MPa; LRFD 0,45*490=220,5 MPa
    # q_ASD=(7/sqrt2)*147=4,9497*147=727,6 N/mm
    out = mech.aws_fillet_capacity(490, 7)
    assert out["ASD_allowable_MPa"] == pytest.approx(147)
    assert out["LRFD_design_MPa"] == pytest.approx(220.5)
    assert out["q_ASD_N_per_mm"] == pytest.approx(727.6, rel=1e-3)

def test_iiw_fat_life():
    # Di FAT: N=2e6; setengah rentang: N=2e6*2^3=16e6
    assert mech.iiw_fat_life(90, 90) == pytest.approx(2e6)
    assert mech.iiw_fat_life(90, 45) == pytest.approx(16e6)

def test_weld_miner_damage():
    # D=100/1000+200/1000=0,3
    assert mech.weld_miner_damage([100, 200], [1000, 1000]) == pytest.approx(0.3)

def test_spring_rate():
    # R=80000*2^4/(8*20^3*10)=1280000/640000=2 N/mm; C=10
    out = mech.spring_rate(80000, 2, 20, 10)
    assert out["R_N_per_mm"] == pytest.approx(2)
    assert out["index_C"] == pytest.approx(10)

def test_spring_shear_stress():
    # tau=8*100*20/(pi*8)=636,62 MPa; kf=(10,5)/(9,25)=1,1351
    # KW=39/36+0,0615=1,1448; tau_Wahl=636,62*1,1448=728,8 MPa
    out = mech.spring_shear_stress(100, 20, 2)
    assert out["tau_MPa"] == pytest.approx(636.62, rel=1e-3)
    assert out["kf"] == pytest.approx(1.1351, rel=1e-3)
    assert out["KW"] == pytest.approx(1.1448, rel=1e-3)
    assert out["tau_wahl_MPa"] == pytest.approx(728.8, rel=1e-3)

def test_spring_solid_length():
    # squared_ground: Nt=10+2=12, Ls=2*12=24 mm
    out = mech.spring_solid_length(2, 10, "squared_ground")
    assert out["Nt"] == 12 and out["Ls_mm"] == pytest.approx(24)
    # plain: Nt=10, Ls=2*11=22 mm
    out = mech.spring_solid_length(2, 10, "plain")
    assert out["Ls_mm"] == pytest.approx(22)

def test_spring_buckling_limit():
    # Batas=(pi*20/0,5)*sqrt(2*120000/360000)=125,66*0,8165=102,60 mm
    out = mech.spring_buckling_limit(20, 0.5, 200000, 80000, L0_mm=50)
    assert out["L0_abs_stable_limit_mm"] == pytest.approx(102.60, rel=1e-3)
    assert out["absolutely_stable"] is True

def test_spring_surge_frequency():
    # fn=(0,002/(2pi*0,02^2*10))*sqrt(80e9/(2*7850))
    # =0,07958*2257,3=179,6 Hz
    out = mech.spring_surge_frequency(0.002, 0.02, 10, 80e9, 7850)
    assert out == pytest.approx(179.6, rel=1e-3)

def test_extension_spring():
    # F=10+2*5=20 N
    assert mech.extension_spring(10, 2, 5)["F_N"] == pytest.approx(20)
    # Hook: C1=2*3/2=3, KA=(36-3-1)/(12*2)=1,333
    # sigma_A=20*(1,333*320/(8pi)+4/(4pi))=20*(16,977+0,318)=345,9 MPa
    # C2=2, KB'=(8-1)/(8-4)=1,75; tau_B=1,75*8*20*20/(8pi)=222,8 MPa
    out = mech.extension_spring(10, 2, 5, D_mm=20, d_mm=2,
                                r1_mm=3, r2_mm=2)
    assert out["sigma_A_MPa"] == pytest.approx(345.9, rel=1e-3)
    assert out["tau_B_MPa"] == pytest.approx(222.8, rel=1e-3)

def test_torsion_spring_rate():
    # R_alpha=200000*16/(3667*20*10)=3,2e6/733400=4,3636 N*mm/derajat
    # M(90 derajat)=392,7; sigma=32*392,7/(pi*8)=500,0 MPa
    # q=(10,07)/(9,25)=1,0886; sigma_q=544,3 MPa
    out = mech.torsion_spring_rate(200000, 2, 20, 10, angle_deg=90)
    assert out["R_alpha_Nmm_per_deg"] == pytest.approx(4.3636, rel=1e-3)
    assert out["sigma_MPa"] == pytest.approx(500.0, rel=1e-3)
    assert out["sigma_q_MPa"] == pytest.approx(544.3, rel=1e-3)

def test_oring_squeeze_fill():
    # Contoh riset: d2=3,53, h=2,85, b=4,80 -> squeeze 19,3%, fill 71,5%
    out = mech.oring_squeeze_fill(3.53, 2.85, b_mm=4.80)
    assert out["squeeze"] == pytest.approx(0.193, rel=2e-3)
    assert out["fill"] == pytest.approx(0.715, rel=2e-3)
    # Stretch contoh riset: d1=40, groove 41,2 -> s=3,0%, d2'~3,48
    out = mech.oring_squeeze_fill(3.53, 2.85, d1_mm=40, d_groove_mm=41.2)
    assert out["stretch"] == pytest.approx(0.03)
    assert out["d2_eff_mm"] == pytest.approx(3.477, rel=1e-3)


def test_entries_structure_and_counts():
    assert len(mech.ENTRIES) == 95
    # code = kode file riset (boleh berulang per file di mech/math/phys);
    # yang unik adalah name.
    names = [e["name"] for e in mech.ENTRIES]
    assert len(set(names)) == len(names)
    for e in mech.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["impl"] is None:
            assert e["reason"]
        else:
            # impl boleh ada untuk entri belum yakin (civil/ship), tetapi
            # evaluate() memblokirnya jadi not_checked — lihat tes di bawah.
            assert e["reason"] is None
            assert callable(getattr(mech, e["impl"]))
    assert sum(e["confident"] for e in mech.ENTRIES) == 51
    assert sum(bool(e["impl"]) for e in mech.ENTRIES) == 51


def test_confident_false_always_not_checked_belum_terverifikasi():
    for e in mech.ENTRIES:
        if not e["confident"]:
            r = mech.evaluate(e["name"])
            assert r["status"] == "not_checked", e["code"]
            assert "rumus belum terverifikasi" in r["reason"], e["code"]
