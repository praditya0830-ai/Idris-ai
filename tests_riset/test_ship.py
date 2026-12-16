"""Tes contoh hitung tangan untuk riset_rumus/ship.py.

Diekstrak dari test_civil_ship.py (tes gabungan lokal) — hanya tes domain
ship; tes struktur ditulis ulang per domain di bawah.
Nilai harapan dari contoh sumber di file riset atau hitung tangan
di komentar, bukan dari menjalankan fungsi itu sendiri.
Jalankan: python -m pytest tests_riset/test_ship.py -q
"""
import math
from collections import Counter

import pytest

from riset_rumus import ship as ship

approx = pytest.approx

def test_ship1_hydrostatics():
    # nabla=0,8*100*20*10=16000 m3; Delta=1,025*16000=16400 t
    d = ship.displacement(1.025, c_b=0.8, length=100, breadth=20, draught=10)
    assert d["nabla_m3"] == approx(16_000) and d["Delta"] == approx(16_400)
    # BM=200000/16000=12,5; KM=5+12,5=17,5; GM=17,5-9=8,5
    gm = ship.metacentric_height(200_000, 16_000, 5.0, 9.0)
    assert gm == {"BM_m": approx(12.5), "KM_m": approx(17.5),
                  "GM_m": approx(8.5)}
    kg = ship.kg_from_weights([100, 300], [2.0, 6.0])
    assert kg["KG_m"] == approx(5.0)
    # Tambah 100 t di h=10 pada Delta=400,KG=5 -> (2000+1000)/500=6
    assert ship.kg_after_weight_change(400, 5.0, 100, 10) == approx(6.0)

def test_ship1_gz_free_surface():
    # Contoh riset: GM=1, phi=10 -> GZ=0,1736
    assert ship.gz_small_angle(1.0, 10)["GZ_m"] == approx(0.1736, abs=1e-4)
    mom = ship.gz_small_angle(1.0, 10, delta=10_000)
    assert mom["righting_moment_kNm"] == approx(10_000 * 9.81 * 0.17365,
                                                rel=1e-3)
    # Contoh riset wall-sided: GM=1,BM=2,905,phi=20 -> 0,4078
    ws = ship.gz_wall_sided(1.0, 2.905, 20)
    assert ws["GZ_m"] == approx(0.4078, abs=1e-3)
    loll = ship.gz_wall_sided(-0.1, 2.0, 0)
    assert loll["angle_of_loll_deg"] == approx(
        math.degrees(math.atan(math.sqrt(0.1))))
    # KN=5, KG=8, phi=30 -> 5-4=1
    assert ship.gz_from_kn(5.0, 8.0, 30) == approx(1.0)
    # Tangki rho=1,l=10,b=6: i=10*216/12=180, FSM=180; Delta=9000 -> 0,02
    fsc = ship.free_surface_correction([(1.0, 10, 6)], 9000)
    assert fsc["FSM_t_m"] == [approx(180)] and fsc["FSC_m"] == approx(0.02)

def test_ship1_imo_criteria():
    # Contoh riset: area 0,118/0,207/0,089, GZ30=0,485, maks ~40, GM0 misal 1
    ok = ship.imo_intact_stability_check(0.118, 0.207, 0.089, 0.485, 40, 1.0)
    assert ok["all_ok"]
    bad = ship.imo_intact_stability_check(0.04, 0.207, 0.089, 0.485, 40, 1.0)
    assert not bad["all_ok"] and not bad["area_0_30>=0.055"]
    # l_w1=504*1000*10/(1000*9,81*10000)=0,0514 m; l_w2=1,5x
    wx = ship.imo_weather_criterion(0.02, 0.03, a_windage=1000, z=10,
                                    delta=10_000, phi0_deg=10,
                                    deck_edge_immersion_deg=20,
                                    k=1.0, x1=1.0, x2=1.0, r=0.73, s=0.1)
    assert wx["l_w1_m"] == approx(504 * 1000 * 10 / (1000 * 9.81 * 10_000))
    assert wx["l_w2_m"] == approx(1.5 * wx["l_w1_m"])
    assert wx["area_b>=area_a"] and wx["phi0_ok"]
    assert wx["phi0_limit_deg"] == approx(16.0)  # min(16, 0,8*20=16)
    assert wx["phi1_deg"] == approx(109 * math.sqrt(0.073))

def test_ship2_longitudinal_strength():
    # Beban neto konstan 10 kN/m di 0..10: Q naik linier 0..100,
    # M(10)=integral Q=500 kNm
    r = ship.still_water_shear_moment([0, 5, 10], [10, 10, 10])
    assert r["Q_kN"] == [approx(0), approx(50), approx(100)]
    assert r["M_kNm"][-1] == approx(500)
    tot = ship.total_design_moment(100_000, 50_000, sigma_perm=175,
                                   z_actual=1.0)
    assert tot["M_total_kNm"] == approx(150_000)
    assert tot["M_sw_perm_kNm"] == approx(125_000)
    # Penampang setengah: dek 0,1 m2 @10 m, lunas 0,1 @0, I_own=0
    # z_NA=5; I=2*[0,1*100-25*0,2]=10 m4; Z_D=Z_B=2 m3
    sec = ship.hull_girder_section([(0.1, 10, 0.0), (0.1, 0, 0.0)], 10,
                                   moment=200_000)
    assert sec["z_NA_m"] == approx(5) and sec["I_NA_m4"] == approx(10)
    assert sec["Z_deck_m3"] == approx(2) and sec["Z_keel_m3"] == approx(2)
    assert sec["sigma_deck_MPa"] == approx(100)
    # tau=10000*0,5/(10*0,02)/1000=25 MPa
    tau = ship.hull_girder_shear_stress(10_000, 0.5, 10, 0.02, tau_limit=110)
    assert tau["tau_MPa"] == approx(25) and tau["ok"]

def test_ship3_resistance_components():
    # Contoh riset: V=12,861, L=205 -> Fn=0,287; Rn=2,22e9
    fr = ship.froude_reynolds(12.861, 205, 1.18831e-6)
    assert fr["Fn"] == approx(0.287, abs=1e-3)
    assert fr["Rn"] == approx(2.22e9, rel=0.01)
    assert ship.total_resistance(100, 1.2, 10, 50, 1, 2, 20) == approx(203)
    # C_F Rn=2,22e9 -> 0,001390 (contoh riset)
    fric = ship.frictional_resistance(1025, 12.861, 7381, 2.22e9)
    assert fric["C_F"] == approx(0.001390, abs=2e-6)
    assert fric["R_F_N"] / 1000 == approx(869.6, rel=0.01)
    s = ship.wetted_surface_approx(205, 10, 32, 0.98, 0.8, 0.9)
    expected = (205 * 52 * math.sqrt(0.98)
                * (0.453 + 0.4425 * 0.8 - 0.2862 * 0.98
                   - 0.003467 * 32 / 10 + 0.3696 * 0.9))
    assert s == approx(expected)
    # Faktor bentuk 1984: hitung ulang rumus tangan
    ff = ship.form_factor_1984(205, 32, 10, 0.82, -0.75, 50_000, 10)
    l_r = 205 * (1 - 0.82 + 0.06 * 0.82 * -0.75 / (4 * 0.82 - 1))
    assert ff["L_R_m"] == approx(l_r)
    assert 1.0 < ff["one_plus_k1"] < 1.4
    # Contoh riset R_APP: S_APP=50,(1+k2)=1,5,25 knot -> 8,8 kN
    r_app = ship.appendage_resistance(1025, 12.861, 50, 1.5, fric["C_F"])
    assert r_app / 1000 == approx(8.8, rel=0.02)

def test_ship3_bulb_correlation_powering():
    # P_B=0,56*sqrt(10)/(10-1,5*4)=0,56*3,162/4=0,4427
    bt = ship.bulb_transom_resistance(1025, 9.81, a_bt=10, t_f=10, h_b=4,
                                      fn_i=1.0, v=10, a_t=20, fn_t=2.0)
    assert bt["P_B"] == approx(0.56 * math.sqrt(10) / 4)
    r_b = (0.11 * math.exp(-3 * bt["P_B"] ** -2) * 10 ** 1.5
           * 1025 * 9.81 / 2)
    assert bt["R_B_N"] == approx(r_b)
    assert bt["c6"] == approx(0.12)  # 0,2*(1-0,4)
    assert bt["R_TR_N"] == approx(0.5 * 1025 * 100 * 20 * 0.12)
    # C_A: L=205,C_B=0,8,c2=0,76,T_F=10 -> c4=0,04 -> suku terakhir 0
    ca = ship.correlation_allowance(1025, 12.861, 7381, 205, 0.8, 0.76, 10)
    assert ca["C_A"] == approx(0.006 * 305 ** -0.16 - 0.00205)
    assert ca["R_A_N"] == approx(0.5 * 1025 * 12.861 ** 2 * 7381 * ca["C_A"])
    # Contoh riset: R_T=1814 kN, V=12,861 -> P_E=23331 kW; eta_D=0,7024;
    # P_D=33215 kW; P_S=33550 kW (eta_S=0,99)
    pw = ship.powering(1_814_000, 12.861, eta_h=1.1055, eta_r=0.9913,
                       eta_o=0.641)
    assert pw["P_E_W"] / 1000 == approx(23_331, rel=0.001)
    assert pw["eta_D"] == approx(0.7024, abs=1e-3)
    assert pw["P_D_W"] / 1000 == approx(33_215, rel=0.002)
    assert pw["P_S_W"] / 1000 == approx(33_550, rel=0.002)

def test_ship3_propulsion_interaction():
    # Contoh riset: V=8, V_A=6 -> w=0,25
    assert ship.wake_fraction(8.0, v_a=6.0)["w"] == approx(0.25)
    assert ship.wake_fraction(12.861, w=0.2749)["V_A_m_s"] == approx(9.326,
                                                                     abs=1e-3)
    # Contoh riset: R_T=1814, t=0,1984 -> T=2263 kN
    td = ship.thrust_deduction(r_t=1814, t=0.1984)
    assert td["T"] == approx(2263, abs=1)
    assert ship.thrust_deduction(r_t=500, thrust=640)["t"] == approx(0.219,
                                                                      abs=1e-3)
    # Contoh riset propeller: rho=1025,n=2,D=5,V_A=6,KT=0,30,KQ=0,045
    prop = ship.propeller_coefficients(1025, 2, 5, v_a=6, k_t=0.30,
                                       k_q=0.045)
    assert prop["J"] == approx(0.60)
    assert prop["T_N"] == approx(768_750)
    assert prop["Q_Nm"] == approx(576_563, abs=1)
    assert prop["eta_0"] == approx(0.637, abs=1e-3)
    # eta_H contoh riset: t=0,1984,w=0,2749 -> 1,105
    eff = ship.hull_propeller_efficiencies(0.1984, 0.2749, a_e_a0=0.77,
                                           c_p=0.82, lcb_percent=-0.75)
    assert eff["eta_H"] == approx(1.105, abs=1e-3)
    assert eff["eta_R"] == approx(
        0.9922 - 0.05908 * 0.77 + 0.07424 * (0.82 + 0.016875))

def test_ship4_corrosion_galvanic():
    # CR=3,27e-3*10*28/7,85 = 0,1166 mm/tahun
    assert ship.corrosion_rate_faraday(10, 28, 7.85) == approx(
        3.27e-3 * 10 * 28 / 7.85)
    assert ship.galvanic_current_density(0.1, 100, 10) == approx(1.0)
    # Kapasitas teoretis contoh riset: Zn 820, Al 2980 Ah/kg
    assert ship.theoretical_anode_capacity(2, 0.06538) == approx(820, abs=2)
    assert ship.theoretical_anode_capacity(3, 0.02698) == approx(2980, abs=5)
    rng = ship.seawater_resistivity_range()
    assert rng["rho_min_ohm_m"] == 0.20 and rng["rho_max_ohm_m"] == 0.30

def test_ship4_cathodic_protection():
    # A=1000, i=0,1/0,08/0,12, a=0,05,b=0,01,t_f=20:
    # f=0,05/0,15/0,25 -> I=5/12/30 A
    dem = ship.cathodic_current_demand(1000, 0.1, 0.08, 0.12, a=0.05,
                                       b=0.01, t_f=20)
    assert dem["I_ci_A"] == approx(5)
    assert dem["I_cm_A"] == approx(12)
    assert dem["I_cf_A"] == approx(30)
    bare = ship.cathodic_current_demand(1000, 0.1, 0.08, 0.12)
    assert bare["I_cm_A"] == approx(80)  # f_c=1 baja telanjang
    # M=12*20*8760/(0,8*2500)=1051,2 kg
    assert ship.anode_mass_required(12, 20, 0.8, 2500) == approx(1051.2)
    cnt = ship.anode_count_and_life(i_cm=12, i_cf=30, i_a_final=2.0, n=15,
                                    m_each=70, utilisation=0.8,
                                    capacity=2500)
    assert cnt["N_required"] == approx(15) and cnt["N_rounded_up"] == 15
    assert cnt["t_life_years"] == approx(15 * 70 * 0.8 * 2500 / (12 * 8760))
    # Dwight stand-off panjang: rho=0,25,L=2,r=0,1
    out = ship.anode_current_output(-0.80, -1.05, rho=0.25, length=2,
                                    radius=0.1)
    r_a = 0.25 / (2 * math.pi * 2) * (math.log(80) - 1)
    assert out["R_a_ohm"] == approx(r_a)
    assert out["I_a_A"] == approx(0.25 / r_a)
    flush = ship.anode_current_output(-0.80, -1.03, rho=0.25,
                                      shape="flush_short", a_exposed=1.0)
    assert flush["R_a_ohm"] == approx(0.315 * 0.25)
    assert ship.protection_potential_check(-0.85)["protected"]
    assert not ship.protection_potential_check(-0.75)["protected"]
    iccp = ship.iccp_current(10_000, 0.02, anode_area=10, cd_limit=500)
    assert iccp["I_A"] == approx(200)
    assert iccp["anode_current_density_A_m2"] == approx(20)
    assert iccp["cd_ok"]


def test_entries_structure_and_counts():
    assert len(ship.ENTRIES) == 41
    # code = kode file riset (boleh berulang per file di mech/math/phys);
    # yang unik adalah name.
    names = [e["name"] for e in ship.ENTRIES]
    assert len(set(names)) == len(names)
    for e in ship.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["impl"] is None:
            assert e["reason"]
        else:
            # impl boleh ada untuk entri belum yakin (civil/ship), tetapi
            # evaluate() memblokirnya jadi not_checked — lihat tes di bawah.
            assert e["reason"] is None
            assert callable(getattr(ship, e["impl"]))
    assert sum(e["confident"] for e in ship.ENTRIES) == 9
    assert sum(bool(e["impl"]) for e in ship.ENTRIES) == 35


def test_confident_false_always_not_checked_belum_terverifikasi():
    for e in ship.ENTRIES:
        if not e["confident"]:
            r = ship.evaluate(e["name"])
            assert r["status"] == "not_checked", e["code"]
            assert "rumus belum terverifikasi" in r["reason"], e["code"]
