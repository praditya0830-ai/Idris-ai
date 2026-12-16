"""Tes contoh hitung tangan untuk riset_rumus/civil.py.

Diekstrak dari test_civil_ship.py (tes gabungan lokal) — hanya tes domain
civil; tes struktur ditulis ulang per domain di bawah.
Nilai harapan dari contoh sumber di file riset atau hitung tangan
di komentar, bukan dari menjalankan fungsi itu sendiri.
Jalankan: python -m pytest tests_riset/test_civil.py -q
"""
import math
from collections import Counter

import pytest

from riset_rumus import civil as civil

approx = pytest.approx

def test_evaluate_by_name_and_unknown():
    name = civil.ENTRIES[11]["name"]  # CIVIL-1.12 salju
    # CIVIL-1.12 status risetnya teks bebas (bukan 'yakin' persis), jadi
    # evaluate() memblokirnya: not_checked "rumus belum terverifikasi",
    # meski fungsi impl-nya ada. Fungsi langsung tetap teruji di bawah.
    out = civil.evaluate(name, mu_i=0.8, c_e=1.0, c_t=1.0, s_k=1.2)
    assert out["status"] == "not_checked"
    assert "rumus belum terverifikasi" in out["reason"]
    with pytest.raises(KeyError):
        civil.evaluate("CIVIL-99.1")

def test_civil1_limit_state_and_design_values():
    r = civil.limit_state_check(90, r_d=100, e_d_dst=120, e_d_stb=90, c_d=95)
    assert r["uls_utilisation"] == approx(0.9) and r["uls_ok"]
    assert r["equ_ok"] is False  # contoh EQU riset: 120 > 90 gagal
    assert r["sls_ok"]
    # Contoh riset: F_k=50, gamma_Q=1,50 -> F_d=75
    d = civil.design_values(f_rep=50, gamma_f=1.5, x_k=30, gamma_m=1.5)
    assert d["F_d"] == approx(75) and d["X_d"] == approx(20)

def test_civil1_uls_combinations():
    # Contoh riset: G=100, Q1=50 (psi0 0,7), Q2=40 (psi0 0,5), set B
    lead_q1 = civil.uls_combination_610([(1.35, 100)], leading=(1.5, 50),
                                         accompanying=[(1.5, 0.5, 40)])
    lead_q2 = civil.uls_combination_610([(1.35, 100)], leading=(1.5, 40),
                                         accompanying=[(1.5, 0.7, 50)])
    assert lead_q1 == approx(240)      # 135+75+30
    assert lead_q2 == approx(247.5)    # 135+60+52,5 -> menentukan
    ab = civil.uls_combination_610ab([(1.35, 100)], xi=0.85,
                                     leading=(1.5, 50), leading_psi0=0.7,
                                     accompanying=[(1.5, 0.5, 40)])
    assert ab["eq_6_10a"] == approx(217.5)
    assert ab["eq_6_10b"] == approx(219.75)
    assert ab["governing"] == approx(219.75)

def test_civil1_factor_tables():
    assert civil.partial_factor_set("B")["gamma_G_sup"] == 1.35
    assert civil.partial_factor_set("A")["gamma_G_inf"] == 0.90
    assert civil.partial_factor_set("C")["gamma_Q_unfav"] == 1.30
    assert civil.psi_factors("A") == (0.7, 0.5, 0.3)
    assert civil.psi_factors("E") == (1.0, 0.9, 0.8)
    assert civil.psi_factors("wind") == (0.6, 0.2, 0.0)
    life = civil.design_working_life(category=4, reliability_class="RC2")
    assert life["years_min"] == 50 and life["beta_50yr"] == 3.8

def test_civil1_accidental_sls():
    # Contoh riset: G=100, A_d=60, leading psi1=0,5 Q=50, angin psi2=0
    assert civil.accidental_seismic_combination(
        [100], a_d=60, leading=(0.5, 50),
        accompanying=[(0.0, 40)]) == approx(185)
    assert civil.accidental_seismic_combination(
        [100], a_ed=60, accompanying=[(0.3, 50)]) == approx(175)
    # Contoh riset SLS: karakteristik 170, frekuen 125, kuasi-permanen 115
    sls = civil.sls_combinations([100], leading=(0.7, 0.5, 0.3, 50),
                                 accompanying=[(0.5, 0.0, 40)])
    assert sls == {"characteristic": approx(170), "frequent": approx(125),
                   "quasi_permanent": approx(115)}

def test_civil1_self_weight_snow_wind():
    w = civil.self_weight(25.0, volume=2.0, thickness=0.2, area=0.18)
    assert w["G_k_kN"] == approx(50)
    assert w["g_k_kN_m2"] == approx(5.0)
    assert w["g_k_kN_m"] == approx(4.5)
    assert civil.snow_roof_load(0.8, 1.0, 1.0, 1.2) == approx(0.96)
    assert civil.snow_shape_mu1(20) == approx(0.8)
    assert civil.snow_shape_mu1(40) == approx(0.8 * 20 / 30)  # contoh 0,53
    assert civil.snow_shape_mu1(35) == approx(0.667, abs=1e-3)
    assert civil.snow_shape_mu1(70) == 0.0
    assert civil.snow_shape_mu1(70, snow_guard=True) == approx(0.8)
    # Angin: v_b0=25, z=10, terrain z0=0,05, z_min=2
    wind = civil.wind_mean_velocity(25, z=10, z0=0.05, z_min=2)
    k_r = 0.19  # (0,05/0,05)^0,07 = 1
    assert wind["k_r"] == approx(k_r)
    assert wind["c_r"] == approx(0.19 * math.log(200))
    assert wind["v_m"] == approx(0.19 * math.log(200) * 25)
    assert wind["I_v"] == approx(1 / math.log(200))
    qp = civil.wind_peak_pressure(v_b=25, v_m=wind["v_m"], i_v=wind["I_v"])
    assert qp["q_b_Pa"] == approx(0.5 * 1.25 * 625)
    assert qp["q_p_Pa"] == approx((1 + 7 / math.log(200)) * 0.5 * 1.25
                                  * wind["v_m"] ** 2)
    assert qp["c_e"] == approx(qp["q_p_Pa"] / qp["q_b_Pa"])
    surf = civil.wind_surface_pressure(1.0, c_pe=0.8, c_pi=-0.3,
                                       c_s_c_d=1.0, c_f=1.3, a_ref=100)
    assert surf["w_e"] == approx(0.8) and surf["w_net"] == approx(1.1)
    assert surf["F_w"] == approx(130)

def test_civil2_class_tension_bending():
    # Contoh riset: S355 eps=0,814, batas Kelas 3 internal tekan 42*eps=34,2;
    # c/t=35 -> Kelas 4
    r = civil.steel_section_class(355, c_over_t=35)
    assert r["epsilon"] == approx(math.sqrt(235 / 355))
    assert r["limits"][2] == approx(34.2, abs=0.05)
    assert r["class"] == 4
    assert civil.steel_section_class(235, c_over_t=30)["class"] == 1
    chs = civil.steel_section_class(235, element="chs_compression",
                                    d_over_t=60)
    assert chs["class"] == 2  # batas 50/70/90 x eps^2, eps=1
    # Contoh riset: A=5000, fy=355 -> 1775 kN; Anet=4200, fu=490, gm2=1,25
    t = civil.steel_tension_resistance(5000, 355, 1.0, a_net=4200, f_u=490,
                                       gamma_m2=1.25)
    assert t["Npl_Rd_N"] == approx(1_775_000)
    assert t["Nu_Rd_N"] == approx(1_481_760)
    assert t["Nt_Rd_N"] == approx(1_481_760)
    # Wpl=1e6 mm3, fy=355 -> 355 kN*m
    b = civil.steel_bending_resistance(1e6, 355, 1.0, section_class=1)
    assert b["Mc_Rd_kNm"] == approx(355) and b["modulus"] == "Wpl"

def test_civil2_shear_column_ltb():
    # A_v langsung: 3000*(355/sqrt3) N
    s = civil.steel_shear_resistance(355, 1.0, a_v=3000)
    assert s["Vpl_Rd_N"] == approx(3000 * 355 / math.sqrt(3))
    # Geometri: A=10000,b=200,tf=15,tw=10,r=15 -> 10000-6000+40*15=4600
    s2 = civil.steel_shear_resistance(355, 1.0, a=10000, b=200, t_f=15,
                                      t_w=10, r=15, eta=1.2, h_w=270)
    assert s2["A_v_mm2"] == approx(max(4600, 1.2 * 270 * 10))
    assert s2["shear_buckling_check_needed"] is False  # 27 <= 72*eps/1,2
    # Contoh riset HEB200 sumbu kuat: lambda=0,613, Phi=0,758, chi=0,831,
    # Nb,Rd=2302 kN (A=7808, fy=355, alpha kurva b=0,34, Ncr=7379 kN)
    col = civil.steel_column_buckling(7808, 355, 1.0, alpha=0.34,
                                      n_cr=7_379_000)
    assert col["lambda_bar"] == approx(0.613, abs=2e-3)
    assert col["chi"] == approx(0.831, abs=2e-3)
    assert col["Nb_Rd_N"] / 1000 == approx(2302, abs=5)
    # LTB: Wy*fy = Mcr -> lambda=1; alpha_lt=0,34, rolled
    ltb = civil.steel_ltb_resistance(1e6, 355, 1.0, alpha_lt=0.34,
                                     m_cr=355e6)
    phi = 0.5 * (1 + 0.34 * 0.6 + 0.75)
    chi = 1 / (phi + math.sqrt(phi ** 2 - 0.75))
    assert ltb["lambda_LT"] == approx(1.0)
    assert ltb["chi_LT"] == approx(chi)
    assert ltb["Mb_Rd"] == approx(chi * 355e6)

def test_civil2_bolts_weld():
    # Contoh riset M20 8.8: Fv,Rd=94,1 kN; Ft,Rd=141,1 kN
    fv = civil.bolt_shear_resistance(0.6, 800, 245, 1.25)
    assert fv == approx(94_080)
    bt = civil.bolt_tension_interaction(800, 245, 1.25, f_v_ed=50_000,
                                        f_v_rd=fv, f_t_ed=70_000)
    assert bt["Ft_Rd_N"] == approx(141_120)
    assert bt["interaction_ratio"] == approx(0.886, abs=2e-3)
    assert bt["ok"]
    # Las S355 beta_w=0,9 (input): f_vw,d=490/(sqrt3*0,9*1,25)=251,5 MPa;
    # a=5 -> 1,26 kN/mm (tanda kewajaran riset)
    weld = civil.fillet_weld_resistance(490, 0.9, 1.25, a=5, length=100,
                                        sigma_perp=100, tau_perp=50,
                                        tau_par=50)
    assert weld["f_vw_d_MPa"] == approx(490 / (math.sqrt(3) * 0.9 * 1.25))
    assert weld["Fw_Rd_N_per_mm"] / 1000 == approx(1.26, abs=0.01)
    assert weld["equivalent_stress_MPa"] == approx(math.sqrt(100**2 + 3 * 5000))
    assert weld["ok"]

def test_civil3_strengths_bending():
    # C30/37, alpha_cc=1,0, gamma_C=1,5 -> f_cd=20; B500 gamma_S=1,15
    s = civil.concrete_design_strengths(30, 1.0, 1.5, f_yk=500, gamma_s=1.15)
    assert s["f_cd_MPa"] == approx(20)
    assert s["f_cm_MPa"] == approx(38)
    assert s["f_ctm_MPa"] == approx(0.30 * 30 ** (2 / 3))
    assert s["E_cm_GPa"] == approx(22 * 3.8 ** 0.3)
    assert s["f_yd_MPa"] == approx(434.8, abs=0.1)
    assert civil.concrete_rectangular_block(30) == {"lambda": 0.8, "eta": 1.0}
    blk = civil.concrete_rectangular_block(70)
    assert blk["lambda"] == approx(0.75) and blk["eta"] == approx(0.9)
    # Contoh riset: b=300,d=450,As=1257 -> x=113,9; z=404,5; M_Rd=221,1 kNm
    m = civil.concrete_bending_m_rd(300, 450, 1257, 30, 20, 500 / 1.15)
    assert m["x_mm"] == approx(113.9, abs=0.2)
    assert m["M_Rd_kNm"] == approx(221.1, abs=0.3)

def test_civil3_reinforcement_shear():
    # Contoh riset: M_Ed=189 kNm, b=300, d=450, C30 -> K=0,104, As=1075,
    # As,min=203, As,max=6000
    s = civil.concrete_design_strengths(30, 1.0, 1.5)
    r = civil.concrete_reinforcement_required(
        189e6, 300, 450, 30, 500 / 1.15, s["f_ctm_MPa"], 500,
        b_t=300, a_c=150_000)
    assert r["K"] == approx(0.104, abs=1e-3)
    assert r["As_req_mm2"] == approx(1075, abs=3)
    assert r["As_min_mm2"] == approx(203, abs=2)
    assert r["As_max_mm2"] == approx(6000)
    # V_Rd,c: b_w=300,d=450,rho=0,008,C_Rd,c=0,12,k=1+sqrt(200/450)=1,667
    v = civil.concrete_shear_no_links(300, 450, 30, 0.008, 0.12)
    k = 1 + math.sqrt(200 / 450)
    expected = max(0.12 * k * (100 * 0.008 * 30) ** (1 / 3),
                   0.035 * k ** 1.5 * math.sqrt(30)) * 300 * 450
    assert v["V_Rd_c_N"] == approx(expected)
    # Sengkang: A_sw/s=0,5, z=405, f_ywd=435, cot=2,5 -> 220,2 kN
    vs = civil.concrete_shear_links(0.5, 405, 435, 2.5)
    assert vs["V_Rd_s_N"] == approx(0.5 * 405 * 435 * 2.5)
    assert vs["cot_theta_in_recommended_range"]
    # Contoh riset V_Rd,max: 300x405, nu1=0,528, f_cd=20, cot=2,5 -> 442 kN
    vm = civil.concrete_shear_strut_max(300, 405, 30, 20, 2.5)
    assert vm["nu1"] == approx(0.528)
    assert vm["V_Rd_max_N"] / 1000 == approx(442, abs=1)

def test_civil3_crack_deflection_cover():
    assert civil.concrete_crack_width(200, 0.001) == approx(0.2)
    # s_r,max=3,4*30+0,8*0,5*0,425*20/0,01=102+340=442 mm
    cr = civil.concrete_crack_spacing(
        c=30, phi=20, rho_p_eff=0.01, sigma_s=300, f_ct_eff=2.9,
        alpha_e=200 / 33, e_s=200_000, h=500, x=100)
    assert cr["s_r_max_mm"] == approx(442)
    eps = max((300 - 0.4 * 290 * (1 + (200 / 33) * 0.01)) / 200_000,
              0.6 * 300 / 200_000)
    assert cr["eps_diff"] == approx(eps)
    assert cr["s_r_max_wide_spacing_mm"] == approx(520)
    # Contoh riset l/d: rho=0,008>rho0=0,00548, K=1,0, rho'=0 -> 16,7
    ld = civil.concrete_span_depth_limit(30, 0.008, 1.0)
    assert ld["rho_0"] == approx(0.00548, abs=1e-5)
    assert ld["l_d_limit"] == approx(16.7, abs=0.1)
    assert civil.concrete_deflection_interpolation(2.0, 10.0, 0.5) == approx(6.0)
    # Contoh riset: XC4 S4 c_min,dur=30, sengkang 8 -> c_min=30, c_nom=40
    assert civil.concrete_c_min_dur("S4", "XC4") == 30
    assert civil.concrete_c_min_dur("S4", "XC1") == 15
    cov = civil.concrete_nominal_cover(8, 30, 10)
    assert cov == {"c_min_mm": 30, "c_nom_mm": 40}

def test_civil4_bearing():
    # Contoh riset Terzaghi persegi phi=30: 1,3*10*37,16+18*22,46
    # +0,4*18*2*19,13 = 1162,8 kPa
    qu = civil.terzaghi_bearing_capacity(10, 37.16, 18, 22.46, 18, 2.0,
                                         19.13, shape="square")
    assert qu == approx(1162.8, abs=0.1)
    # Strip phi_u=0: qu=5,7*cu+q
    assert civil.terzaghi_bearing_capacity(
        50, 5.7, 18, 1.0, 18, 2.0, 0.0) == approx(303)
    # MAT: gamma=18, gamma'=10, Df=1, B=2
    g1 = civil.groundwater_correction(18, 10, d_f=1.0, b=2.0, d_w=0.5)
    assert g1["case"] == "I" and g1["q_kPa"] == approx(14)
    assert g1["gamma_ngamma"] == approx(10)
    g3 = civil.groundwater_correction(18, 10, d_f=1.0, b=2.0, d_w=2.0)
    assert g3["case"] == "III" and g3["gamma_ngamma"] == approx(14)
    # Meyerhof phi=30: Nq=exp(pi*tan30)*tan^2(60)=18,40; Nc=30,14
    mey = civil.meyerhof_bearing_capacity(10, 18, 18, 2.0, 2.0, 1.0, 30)
    assert mey["Nq"] == approx(18.40, abs=0.02)
    assert mey["Nc"] == approx(30.14, abs=0.02)
    assert mey["qu_kPa"] > qu  # faktor bentuk/kedalaman menaikkan
    mey0 = civil.meyerhof_bearing_capacity(50, 18, 18, 2.0, 2.0, 1.0, 0)
    assert mey0["Nc"] == approx(math.pi + 2)
    # Contoh riset: qu=1162,8 FS=3 -> qall,g=387,6; qall,n=381,6 (q=18)
    allow = civil.allowable_bearing_pressure(1162.8, 3, q=18)
    assert allow["qall_gross_kPa"] == approx(387.6)
    assert allow["qall_net_kPa"] == approx(381.6)

def test_civil4_settlement_ec7():
    # Contoh riset: q=150,B=2,nu=0,3,Es=30000,If=1 -> 9,1 mm
    si = civil.elastic_settlement(150, 2.0, 0.30, 30_000, 1.0)
    assert si * 1000 == approx(9.1)
    # Contoh riset konsolidasi NC: Sc=57 mm; t50=0,39 tahun
    sc = civil.consolidation_settlement_nc(0.30, 4.0, 0.90, 72.4, 16.7,
                                           c_v=2.0, h_dr=2.0, t_v=0.197)
    assert sc["Sc_m"] * 1000 == approx(57, abs=1)
    assert sc["t"] == approx(0.394, abs=0.005)
    ec7 = civil.eurocode7_spread_foundation_check(800, 1000, 5, 20, 2)
    assert ec7["ok"] and ec7["settlement_total"] == 27

def test_civil5_seismic():
    assert civil.design_ground_acceleration(1.2, 0.25) == approx(0.3)
    # vs30: 10 m @200 + 20 m @400 -> 30/(0,05+0,05)=300
    assert civil.vs30([(10, 200), (20, 400)]) == approx(300)
    # Se plateau: ag=0,3,S=1,2,eta=1 (xi=5) -> 0,3*1,2*2,5=0,9
    se = civil.elastic_spectrum(0.3, 0.3, 1.2, 0.15, 0.5, 2.0)
    assert se["eta"] == approx(1.0) and se["Se_m_s2"] == approx(0.9)
    se0 = civil.elastic_spectrum(0.0, 0.3, 1.2, 0.15, 0.5, 2.0)
    assert se0["Se_m_s2"] == approx(0.36)
    se_long = civil.elastic_spectrum(4.0, 0.3, 1.2, 0.15, 0.5, 2.0)
    assert se_long["Se_m_s2"] == approx(0.9 * 0.5 * 2.0 / 16)
    # Sd plateau q=3: 0,3*1,2*2,5/3=0,3; cabang panjang kena lantai beta*ag
    assert civil.design_spectrum(0.3, 0.3, 1.2, 0.15, 0.5, 2.0, 3) == approx(0.3)
    assert civil.design_spectrum(4.0, 0.3, 1.2, 0.15, 0.5, 2.0, 3) == approx(0.06)
    # Contoh riset q: q0=3,2 kw=1 tidak reguler -> 2,56
    assert civil.behaviour_factor(3.2, 1.0, irregular_elevation=True) == approx(2.56)
    assert civil.behaviour_factor(1.0) == approx(1.5)  # lantai
    assert civil.fundamental_period_approx(0.075, 16) == approx(0.075 * 8)
    assert civil.base_shear(0.3, 1000, 0.85) == approx(255)
    # Fi: z*m = 3*100, 6*100, 9*50 -> total 1350; Fb=135
    fi = civil.storey_force_distribution(135, [(3, 100), (6, 100), (9, 50)])
    assert fi == [approx(30), approx(60), approx(45)]
    drift = civil.damage_limitation_drift(0.02, 0.5, 0.005, 3.0)
    assert drift["ok"] and drift["limit"] == approx(0.015)


def test_entries_structure_and_counts():
    assert len(civil.ENTRIES) == 56
    # code = kode file riset (boleh berulang per file di mech/math/phys);
    # yang unik adalah name.
    names = [e["name"] for e in civil.ENTRIES]
    assert len(set(names)) == len(names)
    for e in civil.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["impl"] is None:
            assert e["reason"]
        else:
            # impl boleh ada untuk entri belum yakin (civil/ship), tetapi
            # evaluate() memblokirnya jadi not_checked — lihat tes di bawah.
            assert e["reason"] is None
            assert callable(getattr(civil, e["impl"]))
    assert sum(e["confident"] for e in civil.ENTRIES) == 4
    assert sum(bool(e["impl"]) for e in civil.ENTRIES) == 52


def test_confident_false_always_not_checked_belum_terverifikasi():
    for e in civil.ENTRIES:
        if not e["confident"]:
            r = civil.evaluate(e["name"])
            assert r["status"] == "not_checked", e["code"]
            assert "rumus belum terverifikasi" in r["reason"], e["code"]
