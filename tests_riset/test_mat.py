"""Tes contoh hitung tangan untuk riset_rumus/mat.py.

Nilai harapan dari contoh sumber di file riset atau hitung tangan
yang ditunjukkan di komentar, bukan dari menjalankan fungsi itu sendiri.
Jalankan: python -m pytest tests_riset/test_mat.py -q
"""
import math

import pytest

from riset_rumus import mat


def test_entries_structure_and_counts():
    assert len(mat.ENTRIES) == 50    # MAT-1..6: 11+7+7+7+9+9
    codes = [e["code"] for e in mat.ENTRIES]
    assert len(set(codes)) == len(codes)
    for e in mat.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["impl"] is None:
            assert e["reason"]
        else:
            assert e["confident"] and e["reason"] is None
            assert callable(getattr(mat, e["impl"]))
    assert sum(e["confident"] for e in mat.ENTRIES) == 29
    assert sum(bool(e["impl"]) for e in mat.ENTRIES) == 17
    assert {e["status_raw"] for e in mat.ENTRIES} == {
        "yakin", "tidak yakin", "tidak tersedia terbuka"}


def test_evaluate_not_checked_and_ok():
    r = mat.evaluate("MAT-1.2")   # tabel material yakin: tidak dikarang
    assert r["status"] == "not_checked" and "datasheet" in r["reason"]
    assert mat.evaluate("MAT-6.8")["status"] == "not_checked"
    with pytest.raises(KeyError):
        mat.evaluate("MAT-99.1")


def test_confident_false_always_not_checked_belum_terverifikasi():
    for e in mat.ENTRIES:
        if not e["confident"]:
            r = mat.evaluate(e["code"])
            assert r["status"] == "not_checked", e["code"]
            assert "rumus belum terverifikasi" in r["reason"], e["code"]


# --- MAT ----------------------------------------------------------------------
def test_fick_carbon_profile():
    # x=0 -> Cx = Cs; x = 2*sqrt(Dt) -> ratio = 1-erf(1) = 0,15730
    d, t = 1e-11, 10000.0
    r = mat.fick_carbon_profile(0.0, t, 0.85, 0.20, diffusivity_m2_s=d)
    assert r["c_x"] == pytest.approx(0.85)
    x = 2 * math.sqrt(d * t)
    r = mat.fick_carbon_profile(x, t, 0.85, 0.20, diffusivity_m2_s=d)
    assert r["ratio"] == pytest.approx(0.15730, abs=1e-5)
    # Cx = 0,20 + 0,65*0,15730 = 0,30224
    assert r["c_x"] == pytest.approx(0.30224, abs=1e-5)
    # Arrhenius: D naik dengan T (D0/Q dari pemanggil, contoh Callister riset)
    kw = dict(d0_m2_s=2.3e-5, activation_energy_j_mol=148000)
    d_hot = mat.fick_carbon_profile(0, t, 0.85, 0.20, temp_k=1198.15,
                                    **kw)["diffusivity_m2_s"]
    d_cold = mat.fick_carbon_profile(0, t, 0.85, 0.20, temp_k=1000,
                                     **kw)["diffusivity_m2_s"]
    assert d_hot > d_cold > 0


def test_harris_case_depth():
    # K ECD 0,440 mm/sqrt(jam) @920C (riset), t 4 jam -> d 0,88 mm
    r = mat.harris_case_depth(4, k_mm_per_sqrt_h=0.440)
    assert r["case_depth_mm"] == pytest.approx(0.88)
    # bentuk suhu Harris: 925C (1198,15 K) K=0,628; t 2,53 jam -> ~1,0 mm
    r = mat.harris_case_depth(2.53, temp_k=1198.15)
    assert r["k_mm_per_sqrt_h"] == pytest.approx(0.628, abs=0.001)
    assert r["case_depth_mm"] == pytest.approx(1.0, abs=0.01)


def test_induction_skin_depth():
    # di atas Curie (riset): rho 1,0e-6, mu_r 1, 10 kHz -> delta 5,03 mm
    r = mat.induction_skin_depth(1.0e-6, 10000, mu_r=1)
    assert r["delta_mm"] == pytest.approx(5.03, abs=0.01)
    # baja dingin: rho 0,20e-6, mu_r 200, 10 kHz -> 0,16 mm (hitung SI riset)
    r = mat.induction_skin_depth(0.20e-6, 10000, mu_r=200)
    assert r["delta_mm"] == pytest.approx(0.159, abs=0.001)


def test_almen_saturation_check():
    # ilustrasi riset: 0,0080 -> 0,0086 in = +7,5% <= 10% -> saturasi
    r = mat.almen_saturation_check(0.0080, 0.0086)
    assert r["increase_pct"] == pytest.approx(7.5)
    assert r["saturated"] is True
    assert r["intensity_arc_height"] == 0.0080
    # 0,0095 in = +18,75% -> belum saturasi
    r = mat.almen_saturation_check(0.0080, 0.0095)
    assert r["saturated"] is False
    assert r["intensity_arc_height"] is None


def test_shot_peening_coverage():
    # contoh riset: r 0,5 mm, R 0,2 /mm2/s; t 10 s -> 79,2%; t 20 s -> 95,7%
    assert mat.shot_peening_coverage(0.5, 0.2, 10)["coverage_pct"] \
        == pytest.approx(79.2, abs=0.1)
    assert mat.shot_peening_coverage(0.5, 0.2, 20)["coverage_pct"] \
        == pytest.approx(95.7, abs=0.1)


def test_faraday_corrosion_rate():
    # contoh riset: besi i 30 uA/cm2, EW 27,9, rho 7,87 -> 0,348 mm/tahun
    r = mat.faraday_corrosion_rate(30, 27.9, 7.87)
    assert r["corrosion_rate_mm_per_year"] == pytest.approx(0.348, abs=0.001)


def test_pren():
    # 316L contoh riset: 17,0 + 3,3*2,1 + 16*0,05 = 24,73
    assert mat.pren(17.0, 2.1, 0.05)["pren"] == pytest.approx(24.73)
    # 2205 koefisien 16: 22,5+10,56+2,72 = 35,78
    assert mat.pren(22.5, 3.2, 0.17)["pren"] == pytest.approx(35.78)


def test_hydrogen_slab_desorption():
    # contoh riset: pelat 25 mm, D 0,00103 mm2/s = 1,03e-9 m2/s,
    # buang 90% H dalam 35,73 jam -> rasio sisa ~0,10
    r = mat.hydrogen_slab_desorption(0.025, 35.73 * 3600,
                                     diffusivity_m2_s=1.03e-9)
    assert r["c_mean_ratio"] == pytest.approx(0.10, abs=0.005)
    # t=0 -> rasio ~1; waktu lebih lama -> rasio turun
    r0 = mat.hydrogen_slab_desorption(0.025, 0, diffusivity_m2_s=1.03e-9)
    assert r0["c_mean_ratio"] == pytest.approx(1.0, abs=0.001)


def test_volume_swell_and_compression_set():
    # definisi riset: 10,0 -> 10,8 cm3 = +8,0%
    assert mat.volume_swell_pct(10.0, 10.8)["volume_change_pct"] \
        == pytest.approx(8.0)
    # contoh Parker: t0 0,200, ts 0,150, tr 0,190 in -> C 20%
    assert mat.compression_set_pct(0.200, 0.150, 0.190)[
        "compression_set_pct"] == pytest.approx(20.0)


def test_findley_creep_strain():
    # contoh riset: eps0 0,010, eps_t 0,002, n 0,20, t/t0 1000 -> 0,01796
    r = mat.findley_creep_strain(0.010, 0.002, 0.20, 1000)
    assert r["strain"] == pytest.approx(0.01796, abs=1e-5)


def test_prony_relaxation_modulus():
    # E_inf 500, (1000,10s),(500,100s); t=10: 500+1000/e+500*exp(-0,1)
    # = 500+367,88+452,42 = 1320,30
    r = mat.prony_relaxation_modulus(10, 500, [(1000, 10), (500, 100)])
    assert r["e_t"] == pytest.approx(1320.30, abs=0.01)
    assert r["e_0"] == 2000
    # definisi riset: sigma 10 MPa, eps 0,020 -> J 0,002 /MPa, Ec 500 MPa
    r = mat.prony_relaxation_modulus(0, 500, [], stress=10, strain=0.020)
    assert r["creep_compliance_j"] == pytest.approx(0.002)
    assert r["creep_modulus_ec"] == pytest.approx(500)


def test_ply_reduced_stiffness_q():
    # T300/5208 contoh riset (GPa): E1 181, E2 10,3, G12 7,17, nu12 0,28
    # -> Q11 181,81; Q22 10,35; Q12 2,897; Q66 7,17
    q = mat.ply_reduced_stiffness_q(181, 10.3, 7.17, 0.28)["Q"]
    assert q[0][0] == pytest.approx(181.81, abs=0.01)
    assert q[1][1] == pytest.approx(10.35, abs=0.01)
    assert q[0][1] == pytest.approx(2.897, abs=0.001)
    assert q[2][2] == 7.17
    assert q[0][2] == q[1][2] == 0.0


def test_transformed_qbar():
    # theta=45 dari Q di atas (hitung ulang riset): Qbar11 56,66;
    # Qbar12 42,32; Qbar66 46,59; Qbar16=Qbar26 42,86
    q = mat.ply_reduced_stiffness_q(181, 10.3, 7.17, 0.28)["Q"]
    qb = mat.transformed_qbar(q, 45)["Qbar"]
    assert qb[0][0] == pytest.approx(56.66, abs=0.01)
    assert qb[0][1] == pytest.approx(42.32, abs=0.01)
    assert qb[2][2] == pytest.approx(46.59, abs=0.01)
    assert qb[0][2] == pytest.approx(42.86, abs=0.01)
    assert qb[1][2] == pytest.approx(qb[0][2])
    # theta=0 -> Qbar = Q
    qb0 = mat.transformed_qbar(q, 0)["Qbar"]
    assert qb0[0][0] == pytest.approx(q[0][0])
    assert qb0[0][2] == pytest.approx(0.0, abs=1e-9)


def test_laminate_abd():
    # satu ply 0 deg h 0,125 mm, Q11 181,81 GPa (contoh riset):
    # A11 = Q11*h = 22,726 GPa.mm; B11 = 0; D11 = Q11*h^3/12 = 0,02959
    q = mat.ply_reduced_stiffness_q(181, 10.3, 7.17, 0.28)["Q"]
    r = mat.laminate_abd([(q, -0.0625, 0.0625)])
    assert r["A"][0][0] == pytest.approx(22.726, abs=0.001)
    assert r["B"][0][0] == pytest.approx(0.0, abs=1e-12)
    assert r["D"][0][0] == pytest.approx(0.02959, abs=0.0001)
    # dua ply simetris [0/0] tebal total 0,25 -> A11 dobel, B tetap 0
    r2 = mat.laminate_abd([(q, -0.125, 0.0), (q, 0.0, 0.125)])
    assert r2["A"][0][0] == pytest.approx(2 * r["A"][0][0])
    assert r2["B"][0][0] == pytest.approx(0.0, abs=1e-12)


def test_tsai_wu_index():
    # contoh riset T300/5208 (MPa): Xt=Xc 1500, Yt 40, Yc 246, S 68;
    # sigma -93,31/-6,69/-40,01 -> FI 0,2104, R 1,901
    r = mat.tsai_wu_index(-93.31, -6.69, -40.01, 1500, 1500, 40, 246, 68)
    assert r["failure_index"] == pytest.approx(0.2104, abs=0.0005)
    assert r["strength_ratio"] == pytest.approx(1.901, abs=0.001)
    assert r["failed"] is False


def test_hashin_indices():
    # contoh riset (MPa): Xt 2000, Xc 1200, Yt 50, Yc 200, S12=S23=80;
    # sigma 1100/-30/45 -> serat tarik 0,619; matriks tekan 0,267
    r = mat.hashin_indices(1100, -30, 45, 2000, 1200, 50, 200, 80, 80)
    assert r["fiber_mode"] == "fiber_tension"
    assert r["matrix_mode"] == "matrix_compression"
    assert r["fiber_index"] == pytest.approx(0.619, abs=0.001)
    assert r["matrix_index"] == pytest.approx(0.267, abs=0.001)
    assert r["failed"] is False


def test_k1_mat47_astm_b1031_guide_tidak_tersedia_terbuka():
    e = next(x for x in mat.ENTRIES if x["code"] == "MAT-4.7")
    assert e["source"] == "ASTM B1031-26 (guide, berbayar)"
    assert e["status_raw"] == "tidak tersedia terbuka"
    assert e["confident"] is False and e["impl"] is None
    r = mat.evaluate("MAT-4.7")
    assert r["status"] == "not_checked" and "rumus belum terverifikasi" in r["reason"]


def test_k2_hashin_fiber_compression_quadratic():
    # pilihan (a): (sigma1/Xc)^2 — sigma1=-Xc -> 1, sigma1=-Xc/2 -> 0.25
    kw = dict(sigma2=0, tau12=0, xt=2000, xc=1200, yt=50, yc=200, s12=80, s23=80)
    assert mat.hashin_indices(sigma1=-1200, **kw)["fiber_index"] == 1.0
    assert mat.hashin_indices(sigma1=-600, **kw)["fiber_index"] == 0.25
