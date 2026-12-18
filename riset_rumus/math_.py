"""Implementasi riset rumus domain MATH (MATH-1 s.d. MATH-4).

Sumber: file riset riset-muse-MATH-*.md
Setiap baris tabel ringkasan tiap file riset = satu entri ``ENTRIES``.
``status_raw`` disalin persis dari tabel; ``confident`` True hanya bila
``status_raw == "yakin"`` persis.

Kebijakan implementasi:
- Hanya rumus eksplisit sederhana berstatus "yakin" yang diimplementasikan
  sebagai fungsi deterministik murni (hanya ``math``/``statistics``/``random``
  dari pustaka standar; Monte Carlo mewajibkan ``seed`` eksplisit).
- Entri "tidak yakin" / "tidak tersedia terbuka", serta entri "yakin" yang
  berupa definisi/aturan interpretasi tanpa rumus numerik eksplisit, memiliki
  ``impl=None`` dan ``reason``; ``evaluate`` untuknya mengembalikan
  ``{"status": "not_checked", ...}`` — tidak ada angka yang ditebak.
- Nilai tabel standar berbayar (MMPDS/CMH-17, ASME Y14.5, ISO GPS, dst.)
  tidak diisi; yang dihitung hanya aritmetika rumus terbuka.
"""

from __future__ import annotations

import math
import random
import statistics
from typing import Callable, Iterable, Sequence

__all__ = [
    "ENTRIES",
    "evaluate",
    "worst_case_stack",
    "rss_stack",
    "monte_carlo_tolerance",
    "cp_cpk",
    "true_position",
    "bonus_mmc",
    "fastener_tolerance",
    "normal_one_sided_tolerance_bound",
    "weibull_2p",
    "weibull_3p",
    "weibull_mean_median",
    "reliability_series_parallel",
    "mesh_size_and_ratio",
    "observed_order",
    "richardson_extrapolation",
    "grid_convergence_index",
    "asymptotic_range_check",
    "pareto_non_dominated",
    "weighted_sum_choice",
    "epsilon_constraint_choice",
    "hypervolume_2d",
    "local_sensitivity",
    "sobol_indices_from_variances",
]

# Diisi dari tabel ringkasan file riset (lihat akhir modul untuk skema).
# Kunci tiap entri: code, name, source, range, status_raw, confident,
# formula_text (None bila tidak ada rumus), impl (nama fungsi atau None),
# reason (alasan not_checked; None bila ada impl).
ENTRIES: tuple[dict, ...] = ({'code': 'MATH-1',
  'name': '1. Worst case (aritmetik)',
  'source': 'SP-I tolerance tool; Metrologic DCS',
  'range': 'Rantai 1D/linear; non-linear via min–max',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'T_WC=Σ|s_i|·T_i; Y∈[Y0−T_WC, Y0+T_WC], Y0=Σ s_i·X_i,nom',
  'impl': 'worst_case_stack',
  'reason': None},
 {'code': 'MATH-1',
  'name': '2. RSS (root-sum-square)',
  'source': 'Skill-Lync; SP-I',
  'range': 'Independen, terpusat, ±3σ',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'T_RSS=√(Σ(s_i·T_i)²); Y≈Y0±T_RSS (T_i=±3σ_i normal independen terpusat)',
  'impl': 'rss_stack',
  'reason': None},
 {'code': 'MATH-1',
  'name': '3. Monte Carlo + galat sampling',
  'source': 'IMECA3D; Algorithm MC tolerance',
  'range': 'Distribusi input diketahui',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'p̂=k/N; SE(p̂)=√(p̂(1−p̂)/N); yield=1−p̂; X_i normal σ=T_i/3 atau uniform '
                  '[nom−T_i, nom+T_i]',
  'impl': 'monte_carlo_tolerance',
  'reason': None},
 {'code': 'MATH-1',
  'name': '4. Cp/Cpk prasyarat statistik',
  'source': 'OpenSTEM; contoh shaft terbuka',
  'range': 'Proses stabil, ~normal',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Cp=(USL−LSL)/(6σ); Cpk=min[(USL−μ)/(3σ), (μ−LSL)/(3σ)]',
  'impl': 'cp_cpk',
  'reason': None},
 {'code': 'MATH-1',
  'name': '5. True position Ø',
  'source': 'Toolrick/CheckedCalc (ASME konsep)',
  'range': 'Zona silinder posisi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'P_aktual=2√(Δx²+Δy²)',
  'impl': 'true_position',
  'reason': None},
 {'code': 'MATH-1',
  'name': '6. Bonus MMC & virtual condition',
  'source': 'Toolrick contoh; CheckedCalc',
  'range': 'Modifier Ⓜ pada fitur ukuran',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'lubang: bonus=aktual−MMC, VC=MMC−t; pin: bonus=MMC−aktual, VC=MMC+t; '
                  't_izin=t+bonus',
  'impl': 'bonus_mmc',
  'reason': None},
 {'code': 'MATH-1',
  'name': '7. Floating/fixed fastener',
  'source': 'Ringkasan ASME Y14.5 App. B terbuka',
  'range': 'Clearance hole + fastener, MMC',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'floating: T=H−F tiap part; fixed bagi rata: T=(H−F)/2',
  'impl': 'fastener_tolerance',
  'reason': None},
 {'code': 'MATH-1',
  'name': '8. Rule #1 vs independency',
  'source': 'Perbandingan ASME vs ISO GPS terbuka',
  'range': 'Default gambar ASME vs ISO',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': None,
  'impl': None,
  'reason': 'Aturan interpretasi gambar (ASME Rule #1/envelope vs ISO GPS independency), bukan '
            'rumus numerik eksplisit; teks standar berbayar, klausul rinci tidak tersedia '
            'terbuka.'},
 {'code': 'MATH-1',
  'name': '9. Alokasi toleransi rantai',
  'source': 'Turunan dari 1–2',
  'range': 'Target stack diketahui',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'Ti=T_target/n (worst case); Ti=T_target/√n (RSS); berbobot wi: '
                  'Ti=T_target·wi/Σwj atau T_target·wi/√(Σwj²)',
  'impl': None,
  'reason': "Status riset 'tidak yakin': metode alokasi berbobot biaya/kemampuan proses tidak "
            'terverifikasi terbuka sebagai praktik baku.'},
 {'code': 'MATH-2',
  'name': 'A-basis / B-basis (definisi)',
  'source': 'MMPDS overview 2015; CMH-17 disebut di sumber terbuka',
  'range': 'Populasi material homogen, arah/bentuk produk/suhu tertentu',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': None,
  'impl': None,
  'reason': 'Definisi basis (A=T99, B=T90 pada kepercayaan 95%), bukan rumus hitung tersendiri; '
            "perhitungan batasnya ada di entri 'Batas toleransi normal satu sisi x̄−k·s'. Nilai "
            'tabel MMPDS/CMH-17 berbayar/terkunci.'},
 {'code': 'MATH-2',
  'name': 'Batas toleransi normal satu sisi x̄−k·s',
  'source': 'Sumber terbuka allowables; faktor k noncentral-t',
  'range': 'Data mendekati normal, satu populasi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': "x_basis=x̄−k·s; k=t'_{0,95}(n−1, z_p·√n)/√n (k diberikan pemanggil dari sumber "
                  'terverifikasi)',
  'impl': 'normal_one_sided_tolerance_bound',
  'reason': None},
 {'code': 'MATH-2',
  'name': 'Weibull 2-parameter CDF/R/hazard',
  'source': 'NIST/SEMATECH e-Handbook 8.1.6.2',
  'range': 'Umur/kekuatan ≥0, satu mode gagal dominan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'F(t)=1−exp[−(t/η)^β]; R(t)=exp[−(t/η)^β]; h(t)=(β/η)(t/η)^(β−1); f=h·R',
  'impl': 'weibull_2p',
  'reason': None},
 {'code': 'MATH-2',
  'name': 'Weibull 3-parameter / B-life',
  'source': 'NIST 8.1.6.2',
  'range': 'Ada umur bebas-gagal μ',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'R=exp[−((t−μ)/η)^β] (t>μ); B_p=μ+η[−ln(1−p)]^(1/β)',
  'impl': 'weibull_3p',
  'reason': None},
 {'code': 'MATH-2',
  'name': 'Rata-rata/median Weibull',
  'source': 'NIST 8.1.6.2',
  'range': 'Sama di atas',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'mean=μ+η·Γ(1+1/β); median=μ+η(ln2)^(1/β)',
  'impl': 'weibull_mean_median',
  'reason': None},
 {'code': 'MATH-2',
  'name': 'Keandalan seri/paralel',
  'source': 'Teori keandalan umum, NIST Ch.8 (relevan)',
  'range': 'Komponen independen',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'seri R_s=ΠR_i; paralel aktif R_p=1−Π(1−R_i)',
  'impl': 'reliability_series_parallel',
  'reason': None},
 {'code': 'MATH-2',
  'name': 'Faktor keamanan statistik / margin',
  'source': 'Praktik allowables',
  'range': 'Beban & kekuatan terpisah',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'MS=allowable/(FS·beban terapan)−1 ≥ 0',
  'impl': None,
  'reason': "Status riset 'tidak yakin': tidak ada satu faktor keamanan universal terbuka; FS "
            'spesifik per industri tidak tersedia terbuka di riset ini.'},
 {'code': 'MATH-2',
  'name': 'Tabel allowable material spesifik',
  'source': 'MMPDS / CMH-17',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': 'Tidak tersedia terbuka: tabel allowable MMPDS/CMH-17 berbayar/terkunci, tidak diisi.'},
 {'code': 'MATH-3',
  'name': 'Ukuran sel representatif h, rasio r',
  'source': 'Celik et al. 2008 / ASME V&V 20 (diringkas terbuka)',
  'range': 'Refinement sistematis',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'h=[(1/N)ΣΔV_i]^(1/3) (3D) atau [(1/N)ΣΔA_i]^(1/2) (2D); r21=h2/h1',
  'impl': 'mesh_size_and_ratio',
  'reason': None},
 {'code': 'MATH-3',
  'name': 'Orde teramati p',
  'source': 'Richardson / Celik et al.',
  'range': '3 mesh, daerah asimtotik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'ε21=φ2−φ1, ε32=φ3−φ2; r konstan: p=ln|ε32/ε21|/ln r',
  'impl': 'observed_order',
  'reason': None},
 {'code': 'MATH-3',
  'name': 'Ekstrapolasi Richardson φ_ext',
  'source': 'Richardson; Celik et al.',
  'range': 'Sama',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'φ_ext=(r21^p·φ1−φ2)/(r21^p−1)=φ1+(φ1−φ2)/(r21^p−1)',
  'impl': 'richardson_extrapolation',
  'reason': None},
 {'code': 'MATH-3',
  'name': 'GCI',
  'source': 'Roache 1994/1998; ASME V&V 20 relevan',
  'range': 'Fs=1,25 (3 grid) / 3 (2 grid)',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'e_a21=|(φ1−φ2)/φ1|; GCI21=Fs·e_a21/(r21^p−1); Fs=1,25 (3 grid) / 3 (2 grid)',
  'impl': 'grid_convergence_index',
  'reason': None},
 {'code': 'MATH-3',
  'name': 'Cek asimtotik GCI32/(r^p GCI21)≈1',
  'source': 'Celik et al. ringkasan terbuka',
  'range': 'Sama',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'GCI32/(r^p·GCI21)≈1 (0,9–1,1 menurut sumber terbuka)',
  'impl': 'asymptotic_range_check',
  'reason': None},
 {'code': 'MATH-3',
  'name': 'Aspect ratio',
  'source': 'Panduan mesh terbuka',
  'range': 'Elemen struktur/CFD beda',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'AR=sisi terpanjang/sisi terpendek (definisi sederhana)',
  'impl': None,
  'reason': "Status riset 'tidak yakin': ambang dan definisi aspect ratio berbeda antar "
            'solver/jenis elemen.'},
 {'code': 'MATH-3',
  'name': 'Jacobian / warpage / skewness',
  'source': 'Panduan mesh terbuka',
  'range': 'Definisi beda antar solver',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "Status riset 'tidak yakin': definisi Jacobian/warpage/skewness berbeda antar solver, "
            'jangan dicampur; ambang persis per solver tidak tersedia terbuka di riset ini.'},
 {'code': 'MATH-3',
  'name': 'Error energi / estimator a posteriori',
  'source': 'Literatur FEA umum',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': 'Tidak tersedia terbuka: detail estimator error per solver tidak diteliti terbuka.'},
 {'code': 'MATH-4',
  'name': 'Dominasi Pareto',
  'source': 'Literatur MOO terbuka',
  'range': 'Minimisasi (balik tanda untuk maks)',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'minimisasi: x mendominasi y bila f_i(x)≤f_i(y) ∀i dan < untuk ≥1 i; '
                  'Pareto-optimal = tidak didominasi',
  'impl': 'pareto_non_dominated',
  'reason': None},
 {'code': 'MATH-4',
  'name': 'Weighted sum',
  'source': 'Literatur MOO terbuka',
  'range': 'Front cembung / titik supported',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'min Σ w_i·f_i(x), w_i≥0, Σw_i=1 (normalisasi f_i dulu bila skala beda)',
  'impl': 'weighted_sum_choice',
  'reason': None},
 {'code': 'MATH-4',
  'name': 'ε-constraint',
  'source': 'Literatur MOO terbuka',
  'range': '2 objektif terutama',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'min f1(x) s.t. f_i(x)≤ε_i (i=2..m), x∈X; sapu ε menelusuri front (di sini: '
                  'seleksi atas kandidat diskret)',
  'impl': 'epsilon_constraint_choice',
  'reason': None},
 {'code': 'MATH-4',
  'name': 'Crowding distance NSGA-II',
  'source': 'Deb et al. 2002 diringkas terbuka',
  'range': '2–3 objektif',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'd_i=Σ_m (f_m(i+1)−f_m(i−1))/(f_m^max−f_m^min); titik ujung d=∞',
  'impl': None,
  'reason': "Status riset 'tidak yakin': rumus persis crowding distance dari ringkasan terbuka, "
            'detail normalisasi tidak terverifikasi.'},
 {'code': 'MATH-4',
  'name': 'Hypervolume',
  'source': 'Literatur MOO terbuka',
  'range': 'Perlu titik referensi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'HV(S)=measure(∪_{s∈S}[s,r]) untuk minimisasi, r titik referensi (di sini 2D)',
  'impl': 'hypervolume_2d',
  'reason': None},
 {'code': 'MATH-4',
  'name': 'Sensitivitas lokal (turunan/elasticity)',
  'source': 'Praktik umum',
  'range': 'Dekat titik nominal, mulus',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'S_i=∂y/∂x_i≈[y(x+h·e_i)−y(x−h·e_i)]/(2h); elasticity E_i=(x_i/y)·∂y/∂x_i',
  'impl': 'local_sensitivity',
  'reason': None},
 {'code': 'MATH-4',
  'name': 'Sobol S_i, S_Ti',
  'source': 'SciPy docs; Sobol/Saltelli',
  'range': 'Input independen',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'S_i=V[E(Y|x_i)]/V(Y); S_Ti=1−V[E(Y|x_~i)]/V(Y) (varians bersyarat diestimasi '
                  'pemanggil)',
  'impl': 'sobol_indices_from_variances',
  'reason': None},
 {'code': 'MATH-4',
  'name': 'Morris screening',
  'source': 'Literatur sensitivitas',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': 'Tidak tersedia terbuka: Morris screening tidak diteliti cukup di riset ini.'})


# --------------------------------------------------------------------------
# Util validasi
# --------------------------------------------------------------------------

def _finite(name: str, value: float) -> float:
    v = float(value)
    if not math.isfinite(v):
        raise ValueError(f"{name} harus berhingga, dapat {value!r}")
    return v


def _positive(name: str, value: float) -> float:
    v = _finite(name, value)
    if v <= 0:
        raise ValueError(f"{name} harus > 0, dapat {value!r}")
    return v


def _seq(name: str, values: Iterable[float]) -> list[float]:
    out = [_finite(f"{name}[{i}]", v) for i, v in enumerate(values)]
    if not out:
        raise ValueError(f"{name} tidak boleh kosong")
    return out


def _chain(nominals, tolerances, signs):
    nom = _seq("nominals", nominals)
    tol = _seq("tolerances", tolerances)
    if len(nom) != len(tol):
        raise ValueError("nominals dan tolerances harus sama panjang")
    if any(t < 0 for t in tol):
        raise ValueError("tolerances adalah setengah lebar (±), harus >= 0")
    if signs is None:
        sgn = [1.0] * len(nom)
    else:
        sgn = _seq("signs", signs)
        if len(sgn) != len(nom):
            raise ValueError("signs harus sama panjang dengan nominals")
        if any(s == 0 for s in sgn):
            raise ValueError("signs (sensitivitas) tidak boleh 0")
    nominal = sum(s * x for s, x in zip(sgn, nom))
    return nom, tol, sgn, nominal


# --------------------------------------------------------------------------
# MATH-1 — Rantai toleransi & GD&T
# --------------------------------------------------------------------------

def worst_case_stack(nominals, tolerances, signs=None) -> dict:
    """Worst case (aritmetik): T_WC = Σ |s_i|·T_i, Y ∈ [Y0−T_WC, Y0+T_WC].

    ``tolerances`` adalah setengah lebar ±T_i (bila gambar memberi lebar
    total, bagi dua dulu). ``signs`` adalah sensitivitas s_i (default +1).
    """
    _, tol, sgn, nominal = _chain(nominals, tolerances, signs)
    t_wc = sum(abs(s) * t for s, t in zip(sgn, tol))
    return {"nominal": nominal, "tolerance": t_wc,
            "low": nominal - t_wc, "high": nominal + t_wc}


def rss_stack(nominals, tolerances, signs=None) -> dict:
    """RSS: T_RSS = √(Σ (s_i·T_i)²), Y ≈ Y0 ± T_RSS.

    Mengasumsikan tiap T_i = ±3σ_i normal independen terpusat; asumsi proses
    itu wajib dibuktikan terpisah (mis. Cp/Cpk), bukan oleh fungsi ini.
    """
    _, tol, sgn, nominal = _chain(nominals, tolerances, signs)
    t_rss = math.sqrt(sum((s * t) ** 2 for s, t in zip(sgn, tol)))
    return {"nominal": nominal, "tolerance": t_rss,
            "low": nominal - t_rss, "high": nominal + t_rss}


def monte_carlo_tolerance(nominals, tolerances, low, high, *, seed,
                          signs=None, distribution="normal", n=100_000) -> dict:
    """Monte Carlo rantai linear Y = Σ s_i·X_i dengan seed eksplisit (wajib).

    distribution="normal": X_i ~ N(nominal_i, (T_i/3)²);
    distribution="uniform": X_i ~ U(nominal_i−T_i, nominal_i+T_i).
    Mengembalikan estimasi peluang gagal p̂=k/N di luar [low, high],
    galat baku SE(p̂)=√(p̂(1−p̂)/N), yield=1−p̂, mean dan stdev sampel Y.
    Hasil hanya sebaik distribusi input yang diasumsikan.
    """
    if seed is None:
        raise ValueError("seed wajib diberikan eksplisit agar dapat diulang")
    nom, tol, sgn, _ = _chain(nominals, tolerances, signs)
    low = _finite("low", low)
    high = _finite("high", high)
    if not low < high:
        raise ValueError("low harus < high")
    if distribution not in ("normal", "uniform"):
        raise ValueError("distribution harus 'normal' atau 'uniform'")
    if not isinstance(n, int) or n <= 0:
        raise ValueError("n harus bilangan bulat positif")
    rng = random.Random(seed)
    ys = []
    failures = 0
    for _ in range(n):
        y = 0.0
        for x0, t, s in zip(nom, tol, sgn):
            if distribution == "normal":
                x = rng.gauss(x0, t / 3.0) if t > 0 else x0
            else:
                x = rng.uniform(x0 - t, x0 + t)
            y += s * x
        ys.append(y)
        if y < low or y > high:
            failures += 1
    p_hat = failures / n
    return {
        "n": n,
        "seed": seed,
        "distribution": distribution,
        "mean": statistics.fmean(ys),
        "stdev": statistics.pstdev(ys),
        "failures": failures,
        "p_failure": p_hat,
        "se_p_failure": math.sqrt(p_hat * (1.0 - p_hat) / n),
        "yield": 1.0 - p_hat,
    }


def cp_cpk(usl, lsl, mu, sigma) -> dict:
    """Cp=(USL−LSL)/(6σ); Cpk=min[(USL−μ)/(3σ), (μ−LSL)/(3σ)].

    σ adalah simpangan baku within-subgroup proses yang stabil.
    Ambang 1,33/1,67 adalah praktik proyek, bukan hukum.
    """
    usl = _finite("usl", usl)
    lsl = _finite("lsl", lsl)
    mu = _finite("mu", mu)
    sigma = _positive("sigma", sigma)
    if not usl > lsl:
        raise ValueError("usl harus > lsl")
    cp = (usl - lsl) / (6.0 * sigma)
    cpu = (usl - mu) / (3.0 * sigma)
    cpl = (mu - lsl) / (3.0 * sigma)
    return {"cp": cp, "cpu": cpu, "cpl": cpl, "cpk": min(cpu, cpl)}


def true_position(dx, dy) -> float:
    """Posisi sebenarnya diametral P = 2√(Δx²+Δy²) [satuan panjang sama]."""
    return 2.0 * math.hypot(_finite("dx", dx), _finite("dy", dy))


def bonus_mmc(feature_type, mmc, actual_mating_size, t_written) -> dict:
    """Bonus MMC dan virtual condition.

    feature_type="hole" (internal): bonus = aktual − MMC, VC = MMC − t.
    feature_type="pin" (eksternal): bonus = MMC − aktual, VC = MMC + t.
    t_izin = t_tertulis + bonus. Hanya berlaku bila ada modifier Ⓜ;
    tanpa Ⓜ berlaku RFS (bonus 0) — pemanggil yang memastikan modifier.
    Bonus negatif berarti ukuran aktual melanggar MMC: ditolak.
    """
    mmc = _positive("mmc", mmc)
    actual = _positive("actual_mating_size", actual_mating_size)
    t = _finite("t_written", t_written)
    if t < 0:
        raise ValueError("t_written harus >= 0")
    if feature_type == "hole":
        bonus = actual - mmc
        vc = mmc - t
    elif feature_type == "pin":
        bonus = mmc - actual
        vc = mmc + t
    else:
        raise ValueError("feature_type harus 'hole' atau 'pin'")
    if bonus < 0:
        raise ValueError("bonus negatif: ukuran aktual melanggar batas MMC")
    return {"bonus": bonus, "t_allowed": t + bonus, "virtual_condition": vc}


def fastener_tolerance(hole_mmc, fastener_mmc, kind="floating") -> dict:
    """Formula fastener pada MMC. H=lubang clearance terkecil, F=fastener terbesar.

    floating (clearance di kedua part): T = H−F untuk tiap part.
    fixed (satu part ulir/press, projected zone, bagi rata): T = (H−F)/2.
    """
    h = _positive("hole_mmc", hole_mmc)
    f = _positive("fastener_mmc", fastener_mmc)
    if h < f:
        raise ValueError("hole_mmc < fastener_mmc: lubang lebih kecil dari baut")
    clearance = h - f
    if kind == "floating":
        t_each = clearance
    elif kind == "fixed":
        t_each = clearance / 2.0
    else:
        raise ValueError("kind harus 'floating' atau 'fixed'")
    return {"clearance": clearance, "t_per_part": t_each}


# --------------------------------------------------------------------------
# MATH-2 — Statistik desain: allowables, Weibull, keandalan
# --------------------------------------------------------------------------

def normal_one_sided_tolerance_bound(mean, s, k) -> float:
    """Batas toleransi normal satu sisi: x_basis = x̄ − k·s.

    ``k`` faktor toleransi (noncentral-t) harus diberikan pemanggil dari
    sumber terverifikasi (riset: n=10 → kB 2,355/kA 3,981; n=30 → kB
    1,777/kA 3,064); fungsi ini tidak mengarang k untuk n lain.
    """
    mean = _finite("mean", mean)
    s = _positive("s", s)
    k = _positive("k", k)
    return mean - k * s


def weibull_2p(t, eta, beta) -> dict:
    """Weibull 2-parameter: F=1−exp[−(t/η)^β], R=exp[−(t/η)^β],
    h=(β/η)(t/η)^(β−1), f=h·R. t>=0, η>0, β>0."""
    t = _finite("t", t)
    eta = _positive("eta", eta)
    beta = _positive("beta", beta)
    if t < 0:
        raise ValueError("t harus >= 0")
    if t == 0:
        hazard = math.inf if beta < 1 else (1.0 / eta if beta == 1 else 0.0)
        return {"cdf": 0.0, "reliability": 1.0, "hazard": hazard, "pdf": hazard}
    z = (t / eta) ** beta
    r = math.exp(-z)
    hazard = (beta / eta) * (t / eta) ** (beta - 1.0)
    return {"cdf": 1.0 - r, "reliability": r, "hazard": hazard, "pdf": hazard * r}


def weibull_3p(t, eta, beta, mu=0.0, p=0.10) -> dict:
    """Weibull 3-parameter (t>μ): R=exp[−((t−μ)/η)^β] dan B-life
    B_p = μ + η[−ln(1−p)]^(1/β) (p fraksi gagal, B10 → p=0,10).

    μ hasil fit dari data sedikit tidak stabil — fungsi ini hanya
    mengevaluasi rumus untuk μ yang diberikan pemanggil.
    """
    t = _finite("t", t)
    eta = _positive("eta", eta)
    beta = _positive("beta", beta)
    mu = _finite("mu", mu)
    p = _finite("p", p)
    if mu < 0:
        raise ValueError("mu harus >= 0")
    if t <= mu:
        raise ValueError("t harus > mu")
    if not 0.0 < p < 1.0:
        raise ValueError("p harus di (0, 1)")
    r = math.exp(-(((t - mu) / eta) ** beta))
    b_life = mu + eta * (-math.log(1.0 - p)) ** (1.0 / beta)
    return {"reliability": r, "b_life": b_life, "p": p}


def weibull_mean_median(eta, beta, mu=0.0) -> dict:
    """mean = μ + η·Γ(1+1/β); median = μ + η(ln2)^(1/β)."""
    eta = _positive("eta", eta)
    beta = _positive("beta", beta)
    mu = _finite("mu", mu)
    if mu < 0:
        raise ValueError("mu harus >= 0")
    return {
        "mean": mu + eta * math.gamma(1.0 + 1.0 / beta),
        "median": mu + eta * math.log(2.0) ** (1.0 / beta),
    }


def reliability_series_parallel(reliabilities) -> dict:
    """Seri R_s=ΠR_i; paralel aktif R_p=1−Π(1−R_i). Komponen independen,
    R_i pada t yang sama, masing-masing di [0, 1]."""
    rs = _seq("reliabilities", reliabilities)
    if any(not 0.0 <= r <= 1.0 for r in rs):
        raise ValueError("tiap reliabilitas harus di [0, 1]")
    series = math.prod(rs)
    parallel = 1.0 - math.prod(1.0 - r for r in rs)
    return {"series": series, "parallel": parallel}


# --------------------------------------------------------------------------
# MATH-3 — Numerik FEA: konvergensi mesh / GCI
# --------------------------------------------------------------------------

def mesh_size_and_ratio(cell_volumes_fine, cell_volumes_coarse, dim=3) -> dict:
    """Ukuran sel representatif h=[(1/N)ΣΔV_i]^(1/dim) dan rasio r=h2/h1.

    dim=3: ΔV volume sel; dim=2: ΔA luas sel. Level 1 = terhalus,
    level 2 = lebih kasar; r>=1,3 direkomendasikan sumber riset.
    """
    if dim not in (2, 3):
        raise ValueError("dim harus 2 atau 3")
    fine = _seq("cell_volumes_fine", cell_volumes_fine)
    coarse = _seq("cell_volumes_coarse", cell_volumes_coarse)
    if any(v <= 0 for v in fine + coarse):
        raise ValueError("volume/luas sel harus > 0")
    h1 = (sum(fine) / len(fine)) ** (1.0 / dim)
    h2 = (sum(coarse) / len(coarse)) ** (1.0 / dim)
    return {"h_fine": h1, "h_coarse": h2, "r": h2 / h1}


def observed_order(phi1, phi2, phi3, r) -> float:
    """Orde teramati p=ln|ε32/ε21|/ln r untuk rasio refinement konstan r.

    φ1 terhalus, φ2, φ3 makin kasar. Hanya untuk konvergensi monoton
    (ε21 dan ε32 se-tanda) di daerah asimtotik; osilasi ditolak.
    """
    phi1, phi2, phi3 = (_finite(n, v) for n, v in
                        (("phi1", phi1), ("phi2", phi2), ("phi3", phi3)))
    r = _finite("r", r)
    if r <= 1.0:
        raise ValueError("r harus > 1 (h kasar / h halus)")
    eps21 = phi2 - phi1
    eps32 = phi3 - phi2
    if eps21 == 0 or eps32 == 0:
        raise ValueError("selisih antar-mesh nol: p tidak terdefinisi")
    if (eps21 > 0) != (eps32 > 0):
        raise ValueError("konvergensi osilasi (tanda selisih berbalik): "
                         "rumus p monoton tidak berlaku")
    return math.log(abs(eps32 / eps21)) / math.log(r)


def richardson_extrapolation(phi1, phi2, r, p) -> float:
    """φ_ext = φ1 + (φ1−φ2)/(r^p−1). Estimasi h→0, bukan nilai eksak."""
    phi1 = _finite("phi1", phi1)
    phi2 = _finite("phi2", phi2)
    r = _finite("r", r)
    p = _finite("p", p)
    if r <= 1.0:
        raise ValueError("r harus > 1")
    if p == 0:
        raise ValueError("p tidak boleh 0")
    return phi1 + (phi1 - phi2) / (r ** p - 1.0)


def grid_convergence_index(phi_fine, phi_coarse, r, p, fs=1.25) -> dict:
    """GCI = Fs·e_a/(r^p−1), e_a=|(φ_halus−φ_kasar)/φ_halus|.

    Fs=1,25 untuk 3 grid dengan p teramati, Fs=3 untuk 2 grid (pemanggil
    yang memilih sesuai jumlah grid). φ_halus tidak boleh 0.
    """
    phi_fine = _finite("phi_fine", phi_fine)
    phi_coarse = _finite("phi_coarse", phi_coarse)
    r = _finite("r", r)
    p = _finite("p", p)
    fs = _positive("fs", fs)
    if phi_fine == 0:
        raise ValueError("phi_fine = 0: pakai skala referensi, bukan e_a relatif")
    if r <= 1.0:
        raise ValueError("r harus > 1")
    if p == 0:
        raise ValueError("p tidak boleh 0")
    e_a = abs((phi_fine - phi_coarse) / phi_fine)
    gci = fs * e_a / (r ** p - 1.0)
    return {"e_a": e_a, "gci": gci, "gci_percent": 100.0 * gci}


def asymptotic_range_check(gci21, gci32, r, p) -> dict:
    """Cek daerah asimtotik: rasio GCI32/(r^p·GCI21) ≈ 1 (0,9–1,1 menurut
    sumber terbuka riset)."""
    gci21 = _positive("gci21", gci21)
    gci32 = _positive("gci32", gci32)
    r = _finite("r", r)
    p = _finite("p", p)
    if r <= 1.0:
        raise ValueError("r harus > 1")
    ratio = gci32 / (r ** p * gci21)
    return {"ratio": ratio, "in_asymptotic_range": 0.9 <= ratio <= 1.1}


# --------------------------------------------------------------------------
# MATH-4 — Optimasi multi-objektif & sensitivitas
# --------------------------------------------------------------------------

def _points(name: str, points) -> list[list[float]]:
    pts = [_seq(f"{name}[{i}]", p) for i, p in enumerate(points)]
    if not pts:
        raise ValueError(f"{name} tidak boleh kosong")
    if len({len(p) for p in pts}) != 1:
        raise ValueError(f"semua titik {name} harus berdimensi sama")
    return pts


def _dominates(a: Sequence[float], b: Sequence[float]) -> bool:
    """Minimisasi: a mendominasi b bila a_i<=b_i semua i dan < untuk >=1 i."""
    return all(x <= y for x, y in zip(a, b)) and any(x < y for x, y in zip(a, b))


def pareto_non_dominated(points) -> dict:
    """Indeks & titik non-dominated (minimisasi) dari himpunan kandidat.

    Untuk maksimisasi, balik tanda objektif sebelum memanggil.
    """
    pts = _points("points", points)
    idx = [i for i, p in enumerate(pts)
           if not any(_dominates(q, p) for j, q in enumerate(pts) if j != i)]
    return {"indices": idx, "points": [pts[i] for i in idx]}


def weighted_sum_choice(candidates, weights) -> dict:
    """Skor Σ w_i·f_i untuk tiap kandidat (minimisasi); w_i>=0, Σw_i=1.

    Normalisasi objektif berskala beda adalah tanggung jawab pemanggil.
    Hanya mencapai titik supported (front cembung). Seri → indeks terkecil.
    """
    pts = _points("candidates", candidates)
    w = _seq("weights", weights)
    if len(w) != len(pts[0]):
        raise ValueError("weights harus sepanjang dimensi objektif")
    if any(x < 0 for x in w):
        raise ValueError("weights harus >= 0 untuk minimisasi")
    if not math.isclose(sum(w), 1.0, rel_tol=0.0, abs_tol=1e-9):
        raise ValueError("Σ weights harus = 1")
    scores = [sum(wi * fi for wi, fi in zip(w, p)) for p in pts]
    best = min(range(len(scores)), key=lambda i: scores[i])
    return {"scores": scores, "best_index": best, "best_point": pts[best]}


def epsilon_constraint_choice(candidates, epsilons) -> dict:
    """ε-constraint atas himpunan kandidat diskret: min f1 s.t. f_i<=ε_i
    (i=2..m). ``epsilons`` sepanjang m−1. Ini seleksi diskret, bukan
    solver optimasi kontinu. Tidak ada kandidat feasible → ValueError.
    """
    pts = _points("candidates", candidates)
    eps = _seq("epsilons", epsilons)
    if len(eps) != len(pts[0]) - 1:
        raise ValueError("epsilons harus sepanjang (dimensi objektif − 1)")
    feasible = [i for i, p in enumerate(pts)
                if all(p[i2 + 1] <= eps[i2] for i2 in range(len(eps)))]
    if not feasible:
        raise ValueError("tidak ada kandidat yang memenuhi batas epsilon")
    best = min(feasible, key=lambda i: pts[i][0])
    return {"feasible_indices": feasible, "best_index": best,
            "best_point": pts[best]}


def hypervolume_2d(points, reference) -> float:
    """Hypervolume 2D (minimisasi): luas daerah yang didominasi set titik
    dan dibatasi titik referensi r (harus lebih buruk dari semua titik
    non-dominated). HV hanya sebanding untuk r & normalisasi yang sama.
    """
    pts = _points("points", points)
    if len(pts[0]) != 2:
        raise ValueError("hypervolume_2d hanya untuk 2 objektif")
    ref = _seq("reference", reference)
    if len(ref) != 2:
        raise ValueError("reference harus 2 dimensi")
    front = sorted(pareto_non_dominated(pts)["points"], key=lambda p: p[0])
    hv = 0.0
    prev_y = ref[1]
    for x, y in front:
        if x >= ref[0] or y >= ref[1]:
            raise ValueError("reference harus lebih buruk (lebih besar) "
                             "dari semua titik non-dominated")
        hv += (ref[0] - x) * (prev_y - y)
        prev_y = y
    return hv


def local_sensitivity(func: Callable[[list[float]], float], x, index, h) -> dict:
    """Sensitivitas lokal beda pusat: S_i≈[y(x+h·e_i)−y(x−h·e_i)]/(2h)
    dan elasticity E_i=(x_i/y)·S_i. ``func`` menerima list float.
    h harus cukup kecil (linear) tapi di atas noise numerik fungsi.
    """
    xs = _seq("x", x)
    h = _positive("h", h)
    if not isinstance(index, int) or not 0 <= index < len(xs):
        raise ValueError("index di luar rentang x")
    x_plus = list(xs)
    x_minus = list(xs)
    x_plus[index] += h
    x_minus[index] -= h
    y0 = _finite("func(x)", func(list(xs)))
    derivative = (_finite("func(x+h)", func(x_plus))
                  - _finite("func(x-h)", func(x_minus))) / (2.0 * h)
    elasticity = None if y0 == 0 else (xs[index] / y0) * derivative
    return {"y": y0, "derivative": derivative, "elasticity": elasticity}


def sobol_indices_from_variances(var_y, var_cond_means,
                                 var_cond_means_complement) -> dict:
    """Indeks Sobol dari varians bersyarat yang sudah diestimasi:
    S_i=V[E(Y|x_i)]/V(Y); S_Ti=1−V[E(Y|x_~i)]/V(Y).

    Fungsi ini hanya mengevaluasi definisi; estimasi varians bersyarat
    (sampling Saltelli dsb.) dan distribusi input adalah tanggung jawab
    pemanggil. Input harus independen.
    """
    var_y = _positive("var_y", var_y)
    v_i = _seq("var_cond_means", var_cond_means)
    v_c = _seq("var_cond_means_complement", var_cond_means_complement)
    if len(v_i) != len(v_c):
        raise ValueError("kedua daftar varians bersyarat harus sama panjang")
    if any(v < 0 for v in v_i + v_c):
        raise ValueError("varians tidak boleh negatif")
    return {
        "s_i": [v / var_y for v in v_i],
        "s_ti": [1.0 - v / var_y for v in v_c],
    }


# --------------------------------------------------------------------------
# Dispatcher
# --------------------------------------------------------------------------


def _not_checked_reason(entry):
    """Reason not_checked; entri belum yakin selalu diawali frasa perintah."""
    reason = entry["reason"] or "rumus belum terverifikasi"
    if not entry["confident"] and "rumus belum terverifikasi" not in reason:
        reason = "rumus belum terverifikasi — " + reason
    return reason

def evaluate(entry_name: str, **kwargs):
    """Evaluasi entri ENTRIES berdasarkan ``name`` persis (atau ``code``).

    Entri tanpa implementasi (``impl=None``) mengembalikan
    ``{"status": "not_checked", "code": ..., "name": ..., "reason": ...}``
    tanpa mengarang angka. Entri ber-impl meneruskan ``kwargs`` ke
    fungsinya dan mengembalikan hasilnya langsung.
    Nama tidak dikenal → KeyError.
    """
    entry = None
    for e in ENTRIES:
        if e["name"] == entry_name:
            entry = e
            break
    if entry is None:
        matches = [e for e in ENTRIES if e["code"] == entry_name]
        if len(matches) == 1:
            entry = matches[0]
    if entry is None:
        raise KeyError(f"entri tidak dikenal: {entry_name!r}")
    if entry["impl"] is None or not entry["confident"]:
        return {"status": "not_checked", "code": entry["code"],
                "name": entry["name"], "reason": _not_checked_reason(entry)}
    return globals()[entry["impl"]](**kwargs)
