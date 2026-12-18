"""Tes contoh hitung tangan untuk riset_rumus/math_.py.

Diekstrak dari test_math.py (tes gabungan lokal) — hanya tes domain
math; tes struktur ditulis ulang per domain di bawah.
Nilai harapan dari contoh sumber di file riset atau hitung tangan
di komentar, bukan dari menjalankan fungsi itu sendiri.
Jalankan: python -m pytest tests_riset/test_math.py -q
"""
import math
from collections import Counter

import pytest

from riset_rumus import math_ as m

def test_entries_counts_and_status():
    assert len(m.ENTRIES) == 33
    assert Counter(e["code"] for e in m.ENTRIES) == {
        "MATH-1": 9, "MATH-2": 8, "MATH-3": 8, "MATH-4": 8}
    assert Counter(e["status_raw"] for e in m.ENTRIES) == {
        "yakin": 25, "tidak yakin": 5, "tidak tersedia terbuka": 3}
    assert sum(e["impl"] is not None for e in m.ENTRIES) == 23

def test_entries_schema_and_confident_rule():
    for e in m.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        # confident hanya bila status persis 'yakin'
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["status_raw"] != "yakin":
            assert e["impl"] is None
        if e["impl"] is None:
            assert e["reason"]  # alasan not_checked wajib ada
        else:
            assert e["reason"] is None
            assert callable(getattr(m, e["impl"]))

def test_evaluate_not_checked_and_unknown():
    # entri tidak yakin (MATH-1 baris 9) dan tidak tersedia terbuka (MATH-2)
    r = m.evaluate("9. Alokasi toleransi rantai")
    assert r["status"] == "not_checked" and r["code"] == "MATH-1" and r["reason"]
    r = m.evaluate("Tabel allowable material spesifik")
    assert r["status"] == "not_checked" and r["code"] == "MATH-2"
    # entri yakin tapi definisi/aturan tanpa rumus numerik
    r = m.evaluate("A-basis / B-basis (definisi)")
    assert r["status"] == "not_checked"
    r = m.evaluate("8. Rule #1 vs independency")
    assert r["status"] == "not_checked"
    with pytest.raises(KeyError):
        m.evaluate("rumus yang tidak ada")

def test_evaluate_dispatches_to_impl():
    # true position lewat nama entri persis dari tabel MATH-1
    assert m.evaluate("5. True position Ø", dx=0.08, dy=0.09) == pytest.approx(0.240832, abs=1e-6)

def test_worst_case_stack():
    # Contoh riset: X=A+B−C−D, 20±0,10, 15±0,05, 10±0,10, 5±0,05
    r = m.worst_case_stack([20, 15, 10, 5], [0.10, 0.05, 0.10, 0.05],
                           signs=[1, 1, -1, -1])
    assert r["nominal"] == pytest.approx(20.0)
    assert r["tolerance"] == pytest.approx(0.30)
    assert r["low"] == pytest.approx(19.70)
    assert r["high"] == pytest.approx(20.30)

def test_rss_stack():
    # Rantai yang sama: √(0,10²+0,05²+0,10²+0,05²)=√0,025≈0,158
    r = m.rss_stack([20, 15, 10, 5], [0.10, 0.05, 0.10, 0.05],
                    signs=[1, 1, -1, -1])
    assert r["nominal"] == pytest.approx(20.0)
    assert r["tolerance"] == pytest.approx(0.158114, abs=1e-6)
    # Contoh Skill-Lync: 11±1, 10±2, 6±1, 6±1,5 searah → 33±√8,25≈±2,87
    r = m.rss_stack([11, 10, 6, 6], [1, 2, 1, 1.5])
    assert r["nominal"] == pytest.approx(33.0)
    assert r["tolerance"] == pytest.approx(2.872281, abs=1e-6)

def test_monte_carlo_tolerance_seeded():
    # Contoh riset: (5,00±0,20)+(1,60±0,16)+(1,40±0,10)−(8,00±0,20),
    # batas ±0,5; σ normal analitik 0,1133 mm.
    kw = dict(signs=[1, 1, 1, -1], seed=42, n=20_000)
    r1 = m.monte_carlo_tolerance([5.0, 1.6, 1.4, 8.0], [0.20, 0.16, 0.10, 0.20],
                                 -0.5, 0.5, **kw)
    r2 = m.monte_carlo_tolerance([5.0, 1.6, 1.4, 8.0], [0.20, 0.16, 0.10, 0.20],
                                 -0.5, 0.5, **kw)
    assert r1 == r2  # seed eksplisit → dapat diulang persis
    assert r1["mean"] == pytest.approx(0.0, abs=0.01)
    assert r1["stdev"] == pytest.approx(0.1133, abs=0.01)
    assert r1["yield"] == pytest.approx(1.0 - r1["p_failure"])
    assert r1["se_p_failure"] == pytest.approx(
        math.sqrt(r1["p_failure"] * (1 - r1["p_failure"]) / 20_000))
    # uniform: σ analitik 0,1963, gagal ≈0,54% menurut riset
    ru = m.monte_carlo_tolerance([5.0, 1.6, 1.4, 8.0], [0.20, 0.16, 0.10, 0.20],
                                 -0.5, 0.5, signs=[1, 1, 1, -1], seed=7,
                                 n=50_000, distribution="uniform")
    assert ru["stdev"] == pytest.approx(0.1963, abs=0.01)
    assert ru["p_failure"] == pytest.approx(0.0054, abs=0.002)
    with pytest.raises(ValueError):
        m.monte_carlo_tolerance([1], [0.1], 0, 2, seed=None)

def test_cp_cpk():
    # Shaft 10,00±0,05, σ=0,010 → Cp=0,10/0,060=1,67
    r = m.cp_cpk(usl=10.05, lsl=9.95, mu=10.00, sigma=0.010)
    assert r["cp"] == pytest.approx(1.6667, abs=1e-4)
    assert r["cpk"] == pytest.approx(1.6667, abs=1e-4)
    # Mean bergeser ke 10,01: jarak ke USL 0,04=4σ → Cpk=4/3≈1,33, Cp tetap
    r = m.cp_cpk(usl=10.05, lsl=9.95, mu=10.01, sigma=0.010)
    assert r["cp"] == pytest.approx(1.6667, abs=1e-4)
    assert r["cpk"] == pytest.approx(1.3333, abs=1e-4)

def test_true_position():
    # Δx=0,08, Δy=0,09 → 2√0,0145≈0,241
    assert m.true_position(0.08, 0.09) == pytest.approx(0.240832, abs=1e-6)
    # CheckedCalc: Δx=0,09, Δy=0,06 → 2√0,0117≈0,216
    assert m.true_position(0.09, 0.06) == pytest.approx(0.216333, abs=1e-6)

def test_bonus_mmc():
    # Lubang Ø12,00 +0,10/−0,00, t=Ø0,20Ⓜ, aktual 12,06 → bonus 0,06,
    # t_izin Ø0,26, VC=11,80
    r = m.bonus_mmc("hole", mmc=12.00, actual_mating_size=12.06, t_written=0.20)
    assert r["bonus"] == pytest.approx(0.06)
    assert r["t_allowed"] == pytest.approx(0.26)
    assert r["virtual_condition"] == pytest.approx(11.80)
    # Pin Ø8,00 +0/−0,10, t=Ø0,10Ⓜ → VC=8,10; aktual 7,95 → bonus 0,05
    r = m.bonus_mmc("pin", mmc=8.00, actual_mating_size=7.95, t_written=0.10)
    assert r["bonus"] == pytest.approx(0.05)
    assert r["t_allowed"] == pytest.approx(0.15)
    assert r["virtual_condition"] == pytest.approx(8.10)
    with pytest.raises(ValueError):  # aktual melanggar MMC lubang
        m.bonus_mmc("hole", mmc=12.00, actual_mating_size=11.99, t_written=0.20)

def test_fastener_tolerance():
    # F=10,0, H=10,5: floating T=0,5 tiap part; fixed bagi rata T=0,25
    assert m.fastener_tolerance(10.5, 10.0, "floating")["t_per_part"] == pytest.approx(0.5)
    assert m.fastener_tolerance(10.5, 10.0, "fixed")["t_per_part"] == pytest.approx(0.25)
    with pytest.raises(ValueError):
        m.fastener_tolerance(9.9, 10.0, "floating")

def test_normal_one_sided_tolerance_bound():
    # n=30, mean 480, s=15: B=480−1,777×15=453,3; A=480−3,064×15=434,0
    assert m.normal_one_sided_tolerance_bound(480, 15, 1.777) == pytest.approx(453.345)
    assert m.normal_one_sided_tolerance_bound(480, 15, 3.064) == pytest.approx(434.04)

def test_weibull_2p():
    # η=606,528, β=1,7208: R(1000)=exp[−(1000/606,528)^1,7208]≈0,094
    r = m.weibull_2p(1000, eta=606.528, beta=1.7208)
    assert r["reliability"] == pytest.approx(0.094032, abs=1e-6)
    assert r["cdf"] == pytest.approx(1 - 0.094032, abs=1e-6)
    assert r["hazard"] == pytest.approx(0.004068, abs=1e-6)
    assert r["pdf"] == pytest.approx(r["hazard"] * r["reliability"])
    # F(η)=1−e⁻¹=0,632 untuk semua β
    assert m.weibull_2p(606.528, 606.528, 1.7208)["cdf"] == pytest.approx(1 - math.exp(-1))

def test_weibull_3p_b_life():
    # μ=0, η=606,528, β=1,7208: B10=606,528×[−ln0,9]^(1/1,7208)≈164,0
    r = m.weibull_3p(164.0229, eta=606.528, beta=1.7208, mu=0.0, p=0.10)
    assert r["b_life"] == pytest.approx(164.023, abs=1e-3)
    assert r["reliability"] == pytest.approx(0.90, abs=1e-4)  # di B10, 10% gagal

def test_weibull_mean_median():
    # β=1,7208, η=606,528: median≈490,2; mean=η·Γ(1+1/β)≈540,7
    r = m.weibull_mean_median(eta=606.528, beta=1.7208)
    assert r["median"] == pytest.approx(490.174, abs=1e-3)
    assert r["mean"] == pytest.approx(540.737, abs=1e-3)
    assert r["median"] < 606.528  # median < η+μ selalu

def test_reliability_series_parallel():
    # 10 seri R=0,99 → 0,99^10≈0,904; 2 paralel R=0,90 → 1−0,1²=0,99
    assert m.reliability_series_parallel([0.99] * 10)["series"] == pytest.approx(0.904382, abs=1e-6)
    assert m.reliability_series_parallel([0.90, 0.90])["parallel"] == pytest.approx(0.99)

def test_mesh_size_and_ratio():
    # Volume total sama: 8 sel halus @1 vs 1 sel kasar @8 → h1=1, h2=2, r=2
    r = m.mesh_size_and_ratio([1.0] * 8, [8.0], dim=3)
    assert r["h_fine"] == pytest.approx(1.0)
    assert r["h_coarse"] == pytest.approx(2.0)
    assert r["r"] == pytest.approx(2.0)

def test_observed_order_richardson_gci_asymptotic():
    # Contoh riset: φ1=100, φ2=102, φ3=106, r=2 → p=ln(4/2)/ln2=1
    p = m.observed_order(100, 102, 106, r=2)
    assert p == pytest.approx(1.0)
    # φ_ext=100+(100−102)/(2¹−1)=98
    assert m.richardson_extrapolation(100, 102, r=2, p=p) == pytest.approx(98.0)
    # e_a=0,02; GCI21=1,25×0,02/1=0,025=2,5%
    g21 = m.grid_convergence_index(100, 102, r=2, p=p, fs=1.25)
    assert g21["e_a"] == pytest.approx(0.02)
    assert g21["gci"] == pytest.approx(0.025)
    assert g21["gci_percent"] == pytest.approx(2.5)
    # GCI32=1,25×(4/102)=0,0490; rasio=0,0490/(2×0,025)≈0,98 ∈ [0,9;1,1]
    g32 = m.grid_convergence_index(102, 106, r=2, p=p, fs=1.25)
    chk = m.asymptotic_range_check(g21["gci"], g32["gci"], r=2, p=p)
    assert chk["ratio"] == pytest.approx(0.980392, abs=1e-6)
    assert chk["in_asymptotic_range"] is True
    with pytest.raises(ValueError):  # osilasi: tanda selisih berbalik
        m.observed_order(100, 102, 101, r=2)

def test_pareto_non_dominated():
    # A=(40,120), B=(55,80), C=(60,90): B mendominasi C; A,B non-dominated
    r = m.pareto_non_dominated([(40, 120), (55, 80), (60, 90)])
    assert r["indices"] == [0, 1]

def test_weighted_sum_choice():
    # Front cekung, w=(0,5;0,5): ujung (1,0)/(0,1) skor 0,5;
    # tengah (0,707;0,707) skor 0,707 → tidak pernah terpilih
    r = m.weighted_sum_choice([(1, 0), (0, 1), (0.7071, 0.7071)], [0.5, 0.5])
    assert r["scores"] == pytest.approx([0.5, 0.5, 0.7071])
    assert r["best_index"] == 0
    with pytest.raises(ValueError):
        m.weighted_sum_choice([(1, 0)], [0.5, 0.6])  # Σw ≠ 1

def test_epsilon_constraint_choice():
    # min f1 s.t. f2≤85: feasible B=(55,80), C=(60,90) gugur → B
    r = m.epsilon_constraint_choice([(40, 120), (55, 80), (60, 90)], [85])
    assert r["feasible_indices"] == [1]
    assert r["best_index"] == 1
    with pytest.raises(ValueError):  # ε di luar rentang feasible
        m.epsilon_constraint_choice([(40, 120), (55, 80)], [70])

def test_hypervolume_2d():
    # Contoh riset: A=(40,120), B=(55,80), D=(80,50), r=(100,150) → 4200
    pts = [(40, 120), (55, 80), (80, 50)]
    assert m.hypervolume_2d(pts, (100, 150)) == pytest.approx(4200.0)
    # Menambah titik terdominasi tidak mengubah HV
    assert m.hypervolume_2d(pts + [(60, 90)], (100, 150)) == pytest.approx(4200.0)

def test_local_sensitivity():
    # y=x1+2x2 di (1,1): ∂y/∂x2=2, E2=(1/3)×2≈0,667
    r = m.local_sensitivity(lambda x: x[0] + 2 * x[1], [1.0, 1.0], index=1, h=1e-6)
    assert r["y"] == pytest.approx(3.0)
    assert r["derivative"] == pytest.approx(2.0)
    assert r["elasticity"] == pytest.approx(2 / 3)

def test_sobol_indices_from_variances():
    # Cek analitik riset: Y=X1+2X2, Xi~U(0,1) indep.: V(Y)=5/12,
    # V[E(Y|X1)]=1/12, V[E(Y|X2)]=4/12 → S=(0,2; 0,8), S_T=S (tanpa interaksi)
    r = m.sobol_indices_from_variances(
        var_y=5 / 12,
        var_cond_means=[1 / 12, 4 / 12],
        var_cond_means_complement=[4 / 12, 1 / 12],
    )
    assert r["s_i"] == pytest.approx([0.2, 0.8])
    assert r["s_ti"] == pytest.approx([0.2, 0.8])


def test_entries_structure_and_counts():
    assert len(m.ENTRIES) == 33
    # code = kode file riset (boleh berulang per file di mech/math/phys);
    # yang unik adalah name.
    names = [e["name"] for e in m.ENTRIES]
    assert len(set(names)) == len(names)
    for e in m.ENTRIES:
        assert set(e) == {"code", "name", "source", "range", "status_raw",
                          "confident", "formula_text", "impl", "reason"}
        assert e["confident"] is (e["status_raw"] == "yakin")
        if e["impl"] is None:
            assert e["reason"]
        else:
            # impl boleh ada untuk entri belum yakin (civil/ship), tetapi
            # evaluate() memblokirnya jadi not_checked — lihat tes di bawah.
            assert e["reason"] is None
            assert callable(getattr(m, e["impl"]))
    assert sum(e["confident"] for e in m.ENTRIES) == 25
    assert sum(bool(e["impl"]) for e in m.ENTRIES) == 23


def test_confident_false_always_not_checked_belum_terverifikasi():
    for e in m.ENTRIES:
        if not e["confident"]:
            r = m.evaluate(e["name"])
            assert r["status"] == "not_checked", e["code"]
            assert "rumus belum terverifikasi" in r["reason"], e["code"]
