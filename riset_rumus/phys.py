"""Modul rumus domain PHYS dari riset jangka panjang IDRIS.

Sumber: file riset riset-muse-PHYS-*.md
(PHYS-1 statika/kekuatan, PHYS-2 getaran, PHYS-3 termal,
PHYS-4 fluida/pelumasan).

ENTRIES: satu entri per baris tabel ringkasan tiap file riset, dengan
status_raw persis dari tabel; confident True hanya bila status persis
'yakin'. Rumus eksplisit yang yakin diimplementasikan sebagai fungsi
deterministik murni (hanya math); entri 'tidak yakin' / 'tidak
tersedia terbuka' (tabel berbayar) impl-nya None dengan reason —
angka tidak dikarang. Faktor/tabel yang tidak tersedia terbuka
menjadi input wajib pemanggil, bukan nilai bawaan tersembunyi.

evaluate(entry_name, **kwargs): dict status 'not_checked' untuk
impl None, atau status 'ok' dengan result untuk yang terimplementasi.
"""

import math


ENTRIES = (
{'code': 'PHYS-1',
  'name': 'Tegangan aksial/lentur/puntir/geser',
  'source': 'Mekanika bahan umum terbuka',
  'range': 'Elastis linear, penampang prismatik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`σ=P/A`; `σ=My/I` (maks `Mc/I=M/S`); `τ=Tr/J` (poros lingkaran `J=πd⁴/32`); '
                  '`τ=VQ/(Ib)`. P [N], A [m²], M [N·m], y,c [m], I [m⁴], T [N·m], r [m], J [m⁴], V '
                  '[N], Q [m³], b [m], σ/τ [Pa].',
  'impl': 'basic_stresses',
  'reason': None},
 {'code': 'PHYS-1',
  'name': 'Tegangan utama (plane stress)',
  'source': 'Sumber terbuka',
  'range': 'Plane stress',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`σ1,2=(σx+σy)/2 ± √[((σx−σy)/2)²+τxy²]`; `tan2θp=2τxy/(σx−σy)`; '
                  '`τ_in-plane,maks=(σ1−σ2)/2`; τ absolut maks mempertimbangkan σ3=0.',
  'impl': 'principal_stresses_plane',
  'reason': None},
 {'code': 'PHYS-1',
  'name': 'von Mises',
  'source': 'von Mises 1913; ringkasan terbuka',
  'range': 'Logam ulet, isotropik',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`σ_vm=√{[(σ1−σ2)²+(σ2−σ3)²+(σ3−σ1)²]/2}`; plane stress `√(σx²−σxσy+σy²+3τxy²)`; '
                  'lentur+puntir `√(σ_b²+3τ_t²)`. Luluh bila σ_vm=S_y. Geser luluh murni '
                  'S_y/√3≈0,577S_y.',
  'impl': 'von_mises',
  'reason': None},
 {'code': 'PHYS-1',
  'name': 'Tresca',
  'source': 'Tresca 1864; ringkasan terbuka',
  'range': 'Logam ulet',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`τ_maks=½max(|σ1−σ2|,|σ2−σ3|,|σ3−σ1|)`; luluh bila `max|Δσ|=S_y`; geser murni '
                  'luluh τ=S_y/2. Rasio Tresca/von Mises 1 s.d. 2/√3=1,155.',
  'impl': 'tresca_equivalent',
  'reason': None},
 {'code': 'PHYS-1',
  'name': 'Euler buckling',
  'source': 'Euler; ringkasan terbuka',
  'range': 'Kolom langsing elastis',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`P_cr=π²EI/(KL)²`; `σ_cr=π²E/(KL/r)²`, `r=√(I/A)`. E [Pa], I [m⁴] (sumbu tekuk '
                  'terkecil relevan), L [m], K [−]: pin-pin 1, jepit-bebas 2, jepit-jepit 0,5 '
                  '(ideal).',
  'impl': 'euler_buckling',
  'reason': None},
 {'code': 'PHYS-1',
  'name': 'Bejana tekan dinding tipis',
  'source': 'Keseimbangan membran',
  'range': 'r/t besar (≳10 disebut sumber)',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Hoop `σ_h=pr/t`; aksial `σ_a=pr/(2t)`; radial ≈−p s.d. 0 (diabaikan di '
                  'membran). p tekanan gauge [Pa], r jari-jari dalam [m], t tebal [m]. Bola tipis: '
                  '`σ=pr/(2t)` dua arah.',
  'impl': 'thin_wall_pressure_vessel',
  'reason': None},
 {'code': 'PHYS-1',
  'name': 'Lamé dinding tebal',
  'source': 'Lamé; ringkasan terbuka',
  'range': 'Silinder elastis, tekanan dalam/luar',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Tekanan dalam p_i, luar p_o≈0: di radius r, '
                  '`σ_r=[r_i²p_i/(r_o²−r_i²)](1−r_o²/r²)`, `σ_θ=[r_i²p_i/(r_o²−r_i²)](1+r_o²/r²)`. '
                  'Maks hoop di dinding dalam: `σ_θ,maks=p_i(r_o²+r_i²)/(r_o²−r_i²)`, σ_r=−p_i di '
                  'dalam.',
  'impl': 'lame_thick_cylinder',
  'reason': None},
 {'code': 'PHYS-1',
  'name': 'Hertz titik & garis',
  'source': 'Hertz 1882; ringkasan terbuka',
  'range': 'Elastis, halus, kontak kecil',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '`1/E*=(1−ν1²)/E1+(1−ν2²)/E2`; `1/R*=1/R1+1/R2` (cekung negatif). Titik: '
                  '`a=[3FR*/(4E*)]^{1/3}`, `p0=3F/(2πa²)=[6F E*²/(π³R*²)]^{1/3}`. Garis (panjang '
                  'L): `b=[4FR*/(πLE*)]^{1/2}`, `p0=2F/(πbL)=√[F E*/(πR*L)]`. F [N], a/b [m], p0 '
                  '[Pa]. τ_maks bawah permukaan ≈0,31p0 di z≈0,48a (titik, ν≈0,3); garis ≈0,30p0 '
                  'di z≈0,78b.',
  'impl': 'hertz_contact',
  'reason': None},
 {'code': 'PHYS-1',
  'name': 'Faktor konsentrasi tegangan Kt tabel',
  'source': 'Peterson/Shigley',
  'range': 'Geometri spesifik',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Tabel berbayar, jangan diisi'},
 {'code': 'PHYS-2',
  'name': 'Frekuensi alami SDOF ωn=√(k/m)',
  'source': 'Catatan terbuka SDOF (AiCanCode; OpenStax dirujuk)',
  'range': 'Linear, 1 DOF dominan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'm·ẍ + k·x = 0; ωn = √(k/m) [rad/s]; fn = ωn/(2π) [Hz]; Tn = 1/fn [s]; bentuk '
                  'lendutan statis ωn = √(g/δst). Simbol: m massa [kg], k kekakuan [N/m], x '
                  'perpindahan dari kesetimbangan [m], g=9,81 m/s², δst lendutan statis [m].',
  'impl': 'sdof_natural_frequency',
  'reason': None},
 {'code': 'PHYS-2',
  'name': 'Frekuensi teredam & rasio redaman ζ',
  'source': 'Catatan terbuka SDOF',
  'range': 'Redaman viskos, ζ<1 untuk osilasi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'm·ẍ + c·ẋ + k·x = 0; c_c = 2√(k·m) = 2·m·ωn [N·s/m]; ζ = c/c_c [—]; ωd = '
                  'ωn·√(1−ζ²) [rad/s] untuk ζ<1. Simbol: c koefisien redaman viskos [N·s/m], ζ '
                  'rasio redaman [—].',
  'impl': 'damped_sdof',
  'reason': None},
 {'code': 'PHYS-2',
  'name': 'Decrement logaritmik δ',
  'source': 'OpenExamPrep SDOF',
  'range': 'ζ kecil–sedang, puncak berurutan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'δ = ln(x1/x2) = (1/n)·ln(x1/x_{n+1}) = 2πζ/√(1−ζ²) ≈ 2πζ untuk ζ≪1. Simbol: x1, '
                  'x2 amplitudo puncak searah berurutan [m], n jumlah siklus [—], δ [—].',
  'impl': 'logarithmic_decrement',
  'reason': None},
 {'code': 'PHYS-2',
  'name': 'Magnifikasi resonansi M, Q=1/(2ζ)',
  'source': 'CareerCraftLabs; Nodal',
  'range': 'Harmonik tunak, linear',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'r=ω/ωn [—]; M = X/(F0/k) = 1/√[(1−r²)²+(2ζr)²] [—]; di r=1: M=1/(2ζ)=Q; puncak '
                  'di r=√(1−2ζ²) (ζ<1/√2). Simbol: F0 amplitudo gaya harmonik [N], X amplitudo '
                  'perpindahan tunak [m], ω frekuensi eksitasi [rad/s].',
  'impl': 'harmonic_magnification',
  'reason': None},
 {'code': 'PHYS-2',
  'name': 'Transmisibilitas isolasi TR, syarat r>√2',
  'source': 'CareerCraftLabs; JAlcocerTech',
  'range': 'SDOF viskos tunak',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'TR = F_T/F0 = √[1+(2ζr)²] / √[(1−r²)²+(2ζr)²] [—]; TR=1 di r=√2 untuk semua ζ; '
                  'isolasi (TR<1) hanya bila r>√2; tanpa redaman TR=1/(r²−1) untuk r>1. Simbol: '
                  'F_T amplitudo gaya diteruskan ke fondasi [N].',
  'impl': 'transmissibility',
  'reason': None},
 {'code': 'PHYS-2',
  'name': 'Balancing grade G=e_per·Ω (ISO 21940-11)',
  'source': 'Ringkasan terbuka ISO 21940-11 (EquiRotor, Vibromera, MIMAH)',
  'range': 'Rotor kaku (rigid)',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'G = e_per · Ω [mm/s]; Ω = 2πn/60 [rad/s]. Simbol: e_per unbalance spesifik izin '
                  '= eksentrisitas pusat massa izin [mm bila G mm/s dan Ω rad/s; sering dinyatakan '
                  'µm = g·mm/kg], n kecepatan layanan [rpm], G nilai grade [mm/s] (mis. G6,3 '
                  'berarti G=6,3 mm/s).',
  'impl': 'balancing_grade',
  'reason': None},
 {'code': 'PHYS-2',
  'name': 'U_per=G·9550·m/n',
  'source': 'idem',
  'range': 'Rotor kaku, n rpm layanan maks',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'e_per [µm = g·mm/kg] = 9549·G/n; U_per [g·mm] = e_per·m = 9550·G·m/n '
                  '(9550≈60·1000/(2π)=9549,3). Simbol: m massa rotor [kg], n [rpm], G [mm/s]. '
                  'Untuk rotor simetris dua bidang koreksi, ringkasan Fantactics menyebut U_per '
                  'per bidang = U_per/2 — pembagian umum menurut geometri bidang: tidak yakin '
                  'tanpa teks standar; jangan pakai /2 membabi buta untuk rotor tak simetris.',
  'impl': 'permissible_unbalance',
  'reason': None},
 {'code': 'PHYS-2',
  'name': 'Tabel aplikasi grade G lengkap resmi',
  'source': 'ISO 21940-11 (berbayar)',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Hanya contoh grade dari ringkasan terbuka yang '
            'dicantumkan'},
 {'code': 'PHYS-2',
  'name': 'Batas getaran mesin (mis. zona ISO 20816)',
  'source': 'ISO 20816 (berbayar)',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Jangan diisi dari ingatan'},
 {'code': 'PHYS-3',
  'name': 'Konduksi Fourier + resistansi termal',
  'source': 'Catatan terbuka (NCERT diringkas K2Physics dkk.)',
  'range': 'Tunak, 1D, k konstan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'q = k·A·(T1−T2)/L [W]; R_th = L/(k·A) [K/W]; q=ΔT/R_th; seri R=R1+R2, paralel '
                  '1/R=Σ1/Ri. Simbol: k konduktivitas termal [W/(m·K)], A luas penampang tegak '
                  'aliran [m²], L tebal/panjang jalur [m], T [K atau °C untuk selisih].',
  'impl': 'conduction_fourier',
  'reason': None},
 {'code': 'PHYS-3',
  'name': 'Konveksi Newton q=hAΔT',
  'source': 'Catatan terbuka konveksi',
  'range': 'h diketahui/terkorelasi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'q = h·A·(Ts−T∞) [W]. Simbol: h koefisien perpindahan panas konveksi [W/(m²·K)], '
                  'Ts suhu permukaan [K/°C], T∞ suhu fluida jauh [K/°C], A luas permukaan basah '
                  '[m²].',
  'impl': 'convection_newton',
  'reason': None},
 {'code': 'PHYS-3',
  'name': 'Dittus–Boelter Nu=0,023Re^0,8Pr^n',
  'source': 'MechCodex; Ventiflux; AskSIA',
  'range': 'Re≥10000, 0,6≤Pr≤160, L/D≥10',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Nu_D = 0,023·Re_D^0,8·Pr^n; n=0,4 dinding memanaskan fluida, n=0,3 '
                  'mendinginkan; h=Nu_D·k_f/D. Simbol: Nu bilangan Nusselt [—], Re_D=ρVD/μ [—], '
                  'Pr=ν/α=μcp/k_f [—], k_f konduktivitas fluida [W/(m·K)], D diameter dalam [m], '
                  'sifat pada suhu bulk rata-rata.',
  'impl': 'dittus_boelter',
  'reason': None},
 {'code': 'PHYS-3',
  'name': 'Nu laminar tetap 3,66 / 4,36',
  'source': 'MechCodex; HVAC encyclopedia terbuka',
  'range': 'Laminar berkembang penuh, pipa lingkaran',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Nu_D=3,66 (suhu dinding tetap), Nu_D=4,36 (fluks panas dinding tetap); '
                  'h=Nu_D·k_f/D. Simbol seperti subbab 3.',
  'impl': 'laminar_nusselt',
  'reason': None},
 {'code': 'PHYS-3',
  'name': 'Radiasi Stefan–Boltzmann neto',
  'source': 'Catatan terbuka (σ=5,67×10⁻⁸)',
  'range': 'Permukaan abu, T absolut',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'q = ε·σ·A·(Ts⁴−Tsur⁴) [W]; σ=5,67×10⁻⁸ W/(m²·K⁴). Simbol: ε emisivitas [0–1, '
                  '—], Ts suhu permukaan absolut [K], Tsur suhu lingkungan radiasi absolut [K], A '
                  '[m²].',
  'impl': 'radiation_net',
  'reason': None},
 {'code': 'PHYS-3',
  'name': 'Pemuaian linear ΔL=αLΔT',
  'source': 'Tabel terbuka CTE (Calibr, EngineerUnderground)',
  'range': 'ΔT moderat, α rata-rata rentang',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'ΔL = α·L0·ΔT [m]; untuk isotropik β≈2α (luas), γ≈3α (volume). Simbol: α '
                  'koefisien muai linear [1/K], L0 panjang awal [m], ΔT perubahan suhu [K].',
  'impl': 'thermal_expansion',
  'reason': None},
 {'code': 'PHYS-3',
  'name': 'Tegangan termal terkekang σ=EαΔT',
  'source': 'K2Physics (batang terjepit)',
  'range': 'Terkekang penuh, elastis',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'σ = E·α·ΔT [Pa]; F = σ·A. Simbol: E modulus elastis [Pa], A penampang [m²]; '
                  'tanda tekan bila dipanaskan dan dicegah memuai.',
  'impl': 'thermal_stress_constrained',
  'reason': None},
 {'code': 'PHYS-3',
  'name': 'Neraca panas gearbox P_loss=P_in(1−η), Q=KAΔT',
  'source': 'Ringkasan terbuka thermal rating (WGT, HBXM)',
  'range': 'Tunak, η & K diketahui',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'P_loss = P_in·(1−η) [W]; Q_out = K·A·ΔT [W]; tunak: ΔT = P_loss/(K·A); T_oli,eq '
                  '≈ T_amb + ΔT. Simbol: P_in daya masuk [W], η efisiensi total [—], K koefisien '
                  'gabungan konveksi+radiasi housing [W/(m²·K)], A luas luar efektif termasuk '
                  'sirip [m²], ΔT selisih housing/oli terhadap ambien [K].',
  'impl': 'gearbox_heat_balance',
  'reason': None},
 {'code': 'PHYS-3',
  'name': 'Tabel thermal rating resmi per frame',
  'source': 'ISO/TR 14179 / katalog pabrikan',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Jangan diisi'},
 {'code': 'PHYS-3',
  'name': 'Emisivitas & konduktivitas per material rinci',
  'source': 'Tabel handbook berbayar',
  'range': '—',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak yakin': tidak diimplementasikan agar angka tidak dikarang; catatan "
            'riset: Hanya nilai yang muncul di sumber terbuka dicantumkan'},
 {'code': 'PHYS-4',
  'name': 'Reynolds pipa & rezim 2300/4000',
  'source': 'RedBison; IndustrialEngineeringStudio',
  'range': 'Pipa lingkaran',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Re = ρ·v·D/μ = v·D/ν [—]. Simbol: ρ densitas [kg/m³], v kecepatan rata-rata '
                  '[m/s], D diameter dalam [m], μ viskositas dinamis [Pa·s], ν=μ/ρ viskositas '
                  'kinematik [m²/s].',
  'impl': 'reynolds_pipe',
  'reason': None},
 {'code': 'PHYS-4',
  'name': 'Darcy–Weisbach Δp=f(L/D)ρv²/2',
  'source': 'RedBison; EngSolver; Thermo-Props',
  'range': 'Pipa penuh, tunak, tak termampatkan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Δp = f·(L/D)·(ρv²/2) [Pa]; h_f = f·(L/D)·(v²/(2g)) [m]; minor loss Δp_m = '
                  'ΣK·ρv²/2. Simbol: f faktor gesekan Darcy [—], L panjang pipa lurus [m], K '
                  'koefisien rugi fitting [—], g=9,81 m/s².',
  'impl': 'darcy_weisbach',
  'reason': None},
 {'code': 'PHYS-4',
  'name': 'f laminar 64/Re; Colebrook turbulen',
  'source': 'idem',
  'range': 'Laminar / turbulen pipa',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'laminar f=64/Re; turbulen Colebrook: 1/√f = −2·log10[ ε/(3,7D) + 2,51/(Re√f) ]. '
                  'Simbol: ε kekasaran dinding [m], ε/D kekasaran relatif [—], log10 basis 10.',
  'impl': 'friction_factor',
  'reason': None},
 {'code': 'PHYS-4',
  'name': 'Haaland eksplisit',
  'source': 'Haaland 1983 via ringkasan terbuka',
  'range': 'Turbulen, Re≥4000 disebut sumber',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': '1/√f = −1,8·log10[ ((ε/D)/3,7)^1,11 + 6,9/Re ]. Simbol seperti subbab 3.',
  'impl': 'haaland_friction_factor',
  'reason': None},
 {'code': 'PHYS-4',
  'name': 'Walther/ASTM D341 loglog(ν+0,7)=A−B logT',
  'source': 'Ringkasan terbuka ASTM D341 (VesselCore, QueendomTools)',
  'range': 'Produk petroleum cair, ν≥2 mm²/s bentuk polos',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'log10(log10(ν+0,7)) = A − B·log10(T); ν = 10^(10^(A−B·log10 T)) − 0,7. Simbol: '
                  'ν viskositas kinematik [mm²/s = cSt], T suhu absolut [K], A,B konstanta oli [—] '
                  'dari dua titik ukur. B=(Z1−Z2)/(log10T2−log10T1), A=Z1+B·log10T1, '
                  'Z=log10(log10(ν+0,7)).',
  'impl': 'walther_viscosity',
  'reason': None},
 {'code': 'PHYS-4',
  'name': 'Hamrock–Dowson h_min, h_c kontak eliptik',
  'source': 'Hamrock & Dowson 1977 via ringkasan terbuka',
  'range': 'EHL isotermal, fully flooded, k=1–8',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'H_min = h_min/Rx = 3,63·U^0,68·G^0,49·W^−0,073·[1−exp(−0,68k)]; H_c = h_c/Rx = '
                  "2,69·U^0,67·G^0,53·W^−0,067·[1−0,61·exp(−0,73k)]; U=η0·u/(E'·Rx); G=α·E'; "
                  "W=w/(E'·Rx²); k=a/b eliptisitas, aproksimasi k≈1,0339·(Ry/Rx)^0,636 disebut "
                  'QueendomTools. Simbol: h tebal film [m], Rx,Ry jari-jari ekuivalen [m], u '
                  'kecepatan entrainment rata-rata (u1+u2)/2 [m/s], η0 viskositas dinamis tekanan '
                  'ambien pada suhu inlet [Pa·s], α koefisien tekanan-viskositas [1/Pa], w beban '
                  "normal [N], E' modulus tereduksi [Pa].",
  'impl': 'hamrock_dowson',
  'reason': None},
 {'code': 'PHYS-4',
  'name': 'Rasio lambda λ=h_min/σ & rezim',
  'source': 'OilHive; UntetheredAtom',
  'range': 'Kontak EHL',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'λ = h_min/σ; σ=√(Rq1²+Rq2²). Simbol: Rq kekasaran RMS tiap permukaan [m], σ '
                  'kekasaran gabungan [m], λ [—].',
  'impl': 'lambda_ratio',
  'reason': None},
 {'code': 'PHYS-4',
  'name': 'Kekasaran pipa ε per material & K fitting rinci',
  'source': 'Tabel handbook',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Jangan diisi dari ingatan'},
 {'code': 'PHYS-4',
  'name': 'Koefisien tekanan-viskositas α per oli',
  'source': 'Data pabrikan/uji',
  'range': '—',
  'status_raw': 'tidak tersedia terbuka',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': "status 'tidak tersedia terbuka': tabel/data berbayar atau terkunci, tidak "
            'diisi/dikarang; catatan riset: Input wajib dari data oli'},
)


# --- PHYS-1: statika dan kekuatan ---

def basic_stresses(P=None, A=None, M=None, y=None, I=None, S=None,
                   T=None, r=None, J=None, V=None, Q=None, b=None):
    """Tegangan dasar (PHYS-1 §1). Satuan SI: N, m, Pa.

    Hanya komponen yang inputnya lengkap yang dihitung:
    sigma_axial=P/A, sigma_bending=M*y/I, sigma_bending_max=M/S,
    tau_torsion=T*r/J, tau_shear=V*Q/(I*b).
    """
    out = {}
    if P is not None and A is not None:
        out["sigma_axial"] = P / A
    if M is not None and y is not None and I is not None:
        out["sigma_bending"] = M * y / I
    if M is not None and S is not None:
        out["sigma_bending_max"] = M / S
    if T is not None and r is not None and J is not None:
        out["tau_torsion"] = T * r / J
    if V is not None and Q is not None and I is not None and b is not None:
        out["tau_shear"] = V * Q / (I * b)
    if not out:
        raise ValueError("input tidak cukup untuk komponen tegangan apa pun")
    return out


def principal_stresses_plane(sigma_x, sigma_y, tau_xy):
    """Tegangan utama plane stress (PHYS-1 §2), satuan tegangan konsisten."""
    avg = (sigma_x + sigma_y) / 2.0
    radius = math.hypot((sigma_x - sigma_y) / 2.0, tau_xy)
    s1, s2 = avg + radius, avg - radius
    return {
        "sigma1": s1,
        "sigma2": s2,
        "tau_inplane_max": (s1 - s2) / 2.0,
        # sigma3 = 0 ikut dipertimbangkan untuk geser absolut maksimum
        "tau_abs_max": max(abs(s1 - s2), abs(s2), abs(s1)) / 2.0,
        "theta_p_deg": math.degrees(0.5 * math.atan2(2.0 * tau_xy,
                                                     sigma_x - sigma_y)),
    }


def von_mises(sigma1, sigma2, sigma3):
    """Tegangan ekivalen von Mises dari tegangan utama (PHYS-1 §3)."""
    return math.sqrt(((sigma1 - sigma2) ** 2 + (sigma2 - sigma3) ** 2
                      + (sigma3 - sigma1) ** 2) / 2.0)


def tresca_equivalent(sigma1, sigma2, sigma3):
    """Tegangan ekivalen Tresca = selisih utama terbesar (PHYS-1 §4).

    Luluh bila nilai ini mencapai S_y; tau_maks = setengahnya.
    """
    return max(abs(sigma1 - sigma2), abs(sigma2 - sigma3),
               abs(sigma3 - sigma1))


def euler_buckling(E, I, K, L, A=None):
    """Beban kritis Euler P_cr=pi^2*E*I/(K*L)^2 (PHYS-1 §5). SI.

    K faktor panjang efektif tumpuan ideal (pin-pin 1, jepit-bebas 2,
    jepit-jepit 0,5). Bila A diberikan, sigma_cr dan kelangsingan ikut.
    """
    if E <= 0 or I <= 0 or K <= 0 or L <= 0:
        raise ValueError("E, I, K, L harus positif")
    p_cr = math.pi ** 2 * E * I / (K * L) ** 2
    out = {"P_cr": p_cr}
    if A is not None:
        if A <= 0:
            raise ValueError("A harus positif")
        r_gyr = math.sqrt(I / A)
        out.update({"sigma_cr": p_cr / A, "r_gyration": r_gyr,
                    "slenderness_KL_r": K * L / r_gyr})
    return out


def thin_wall_pressure_vessel(p, r, t, shape="cylinder_closed"):
    """Bejana tekan dinding tipis (PHYS-1 §6). p gauge, r jari-jari dalam.

    shape: 'cylinder_closed' (hoop pr/t, aksial pr/2t),
    'cylinder_open' (aksial 0), 'sphere' (pr/2t dua arah).
    """
    if t <= 0 or r <= 0:
        raise ValueError("r dan t harus positif")
    if shape == "cylinder_closed":
        return {"sigma_hoop": p * r / t, "sigma_axial": p * r / (2.0 * t)}
    if shape == "cylinder_open":
        return {"sigma_hoop": p * r / t, "sigma_axial": 0.0}
    if shape == "sphere":
        return {"sigma_membrane": p * r / (2.0 * t)}
    raise ValueError(f"shape tidak dikenal: {shape!r}")


def lame_thick_cylinder(p_i, r_i, r_o, r=None):
    """Lamé silinder dinding tebal, tekanan luar ~0 (PHYS-1 §7).

    Mengembalikan hoop maksimum di dinding dalam dan sigma_r di dalam;
    bila r (r_i<=r<=r_o) diberikan, tegangan di radius itu juga.
    Satuan p dan r konsisten (mis. MPa dan mm).
    """
    if not (0 < r_i < r_o):
        raise ValueError("perlu 0 < r_i < r_o")
    denom = r_o ** 2 - r_i ** 2
    out = {"sigma_theta_max_inner": p_i * (r_o ** 2 + r_i ** 2) / denom,
           "sigma_r_inner": -p_i}
    if r is not None:
        if not (r_i <= r <= r_o):
            raise ValueError("r harus di antara r_i dan r_o")
        base = r_i ** 2 * p_i / denom
        out["sigma_r"] = base * (1.0 - r_o ** 2 / r ** 2)
        out["sigma_theta"] = base * (1.0 + r_o ** 2 / r ** 2)
    return out


def hertz_contact(F, E_star, R_star, L=None):
    """Kontak Hertz titik (L=None) atau garis (PHYS-1 §8). SI.

    E_star dan R_star adalah modulus/jari-jari ekuivalen menurut
    1/E*=(1-nu1^2)/E1+(1-nu2^2)/E2 dan 1/R*=1/R1+1/R2 (cekung negatif);
    keduanya input agar tidak ada definisi yang disembunyikan.
    Titik: a=[3FR*/(4E*)]^(1/3), p0=3F/(2pi a^2).
    Garis: b=[4FR*/(pi L E*)]^(1/2), p0=2F/(pi b L).
    """
    if F < 0 or E_star <= 0 or R_star <= 0:
        raise ValueError("F>=0, E_star>0, R_star>0")
    if L is None:
        a = (3.0 * F * R_star / (4.0 * E_star)) ** (1.0 / 3.0)
        p0 = 3.0 * F / (2.0 * math.pi * a ** 2) if a > 0 else 0.0
        return {"a": a, "p0": p0}
    if L <= 0:
        raise ValueError("L harus positif")
    b = math.sqrt(4.0 * F * R_star / (math.pi * L * E_star))
    p0 = 2.0 * F / (math.pi * b * L) if b > 0 else 0.0
    return {"b": b, "p0": p0}


# --- PHYS-2: getaran ---

def sdof_natural_frequency(k, m):
    """Frekuensi alami SDOF omega_n=sqrt(k/m) (PHYS-2 §1). k N/m, m kg."""
    if k <= 0 or m <= 0:
        raise ValueError("k dan m harus positif")
    omega = math.sqrt(k / m)
    return {"omega_n": omega, "f_n": omega / (2.0 * math.pi),
            "T_n": 2.0 * math.pi / omega}


def damped_sdof(k, m, c):
    """Rasio redaman dan frekuensi teredam (PHYS-2 §2).

    c_c=2*sqrt(k*m), zeta=c/c_c, omega_d=omega_n*sqrt(1-zeta^2)
    (omega_d None bila zeta>=1, tidak berosilasi).
    """
    if k <= 0 or m <= 0 or c < 0:
        raise ValueError("k,m>0 dan c>=0")
    c_c = 2.0 * math.sqrt(k * m)
    zeta = c / c_c
    omega_n = math.sqrt(k / m)
    omega_d = omega_n * math.sqrt(1.0 - zeta ** 2) if zeta < 1.0 else None
    return {"c_critical": c_c, "zeta": zeta, "omega_n": omega_n,
            "omega_d": omega_d}


def logarithmic_decrement(zeta=None, x1=None, x2=None, n=1):
    """Decrement logaritmik delta (PHYS-2 §3).

    Dari zeta: delta=2pi*zeta/sqrt(1-zeta^2); atau dari puncak
    delta=(1/n)*ln(x1/x_{n+1}) dengan x2=x_{n+1}.
    """
    if zeta is not None:
        if not (0.0 <= zeta < 1.0):
            raise ValueError("zeta harus 0<=zeta<1")
        return 2.0 * math.pi * zeta / math.sqrt(1.0 - zeta ** 2)
    if x1 is not None and x2 is not None and n > 0:
        if x1 <= 0 or x2 <= 0:
            raise ValueError("amplitudo puncak harus positif")
        return math.log(x1 / x2) / n
    raise ValueError("berikan zeta, atau x1 dan x2")


def harmonic_magnification(r, zeta):
    """Magnifikasi harmonik M dan Q=1/(2zeta) (PHYS-2 §4). r=omega/omega_n."""
    if r < 0 or zeta < 0:
        raise ValueError("r dan zeta tidak boleh negatif")
    denom = math.sqrt((1.0 - r ** 2) ** 2 + (2.0 * zeta * r) ** 2)
    if denom == 0:
        raise ValueError("resonansi tanpa redaman: M tak hingga")
    return {"M": 1.0 / denom,
            "Q": 1.0 / (2.0 * zeta) if zeta > 0 else None}


def transmissibility(r, zeta):
    """Transmisibilitas gaya TR (PHYS-2 §5). Isolasi (TR<1) bila r>sqrt(2)."""
    if r < 0 or zeta < 0:
        raise ValueError("r dan zeta tidak boleh negatif")
    num = math.sqrt(1.0 + (2.0 * zeta * r) ** 2)
    den = math.sqrt((1.0 - r ** 2) ** 2 + (2.0 * zeta * r) ** 2)
    if den == 0:
        raise ValueError("resonansi tanpa redaman: TR tak hingga")
    return num / den


def balancing_grade(e_per_mm, n_rpm=None, omega=None):
    """Grade balancing G=e_per*Omega [mm/s] (PHYS-2 §6, ISO 21940-11).

    e_per dalam mm; berikan n_rpm atau omega [rad/s].
    """
    if omega is None:
        if n_rpm is None:
            raise ValueError("berikan n_rpm atau omega")
        omega = 2.0 * math.pi * n_rpm / 60.0
    return e_per_mm * omega


def permissible_unbalance(G, m_kg, n_rpm):
    """Unbalance sisa izin total U_per=9550*G*m/n [g*mm] (PHYS-2 §7).

    Konstanta 9550 adalah pembulatan 60*1000/(2pi)=9549,3 seperti
    dicatat riset. Ini total rotor; pembagian per bidang tidak
    dilakukan di sini (bergantung geometri bidang koreksi).
    """
    if n_rpm <= 0:
        raise ValueError("n_rpm harus positif")
    return 9550.0 * G * m_kg / n_rpm


# --- PHYS-3: termal ---

def conduction_fourier(k, A, T1, T2, L):
    """Konduksi Fourier q=k*A*(T1-T2)/L dan R_th=L/(k*A) (PHYS-3 §1). SI."""
    if k <= 0 or A <= 0 or L <= 0:
        raise ValueError("k, A, L harus positif")
    return {"q": k * A * (T1 - T2) / L, "R_th": L / (k * A)}


def convection_newton(h, A, T_surface, T_fluid):
    """Konveksi Newton q=h*A*(Ts-T_inf) [W] (PHYS-3 §2). h input, bukan sifat."""
    return h * A * (T_surface - T_fluid)


def dittus_boelter(Re, Pr, heating=True, k_f=None, D=None):
    """Dittus-Boelter Nu=0,023*Re^0,8*Pr^n (PHYS-3 §3).

    n=0,4 dinding memanaskan fluida, n=0,3 mendinginkan.
    Rentang riset: Re>=10000, 0,6<=Pr<=160 (L/D>=10 tidak dicek di sini).
    Bila k_f dan D diberikan, h=Nu*k_f/D ikut dihitung.
    """
    if Re < 10000:
        raise ValueError("di luar rentang Dittus-Boelter: Re<10000")
    if not (0.6 <= Pr <= 160.0):
        raise ValueError("di luar rentang Dittus-Boelter: Pr di luar 0,6-160")
    n = 0.4 if heating else 0.3
    nu = 0.023 * Re ** 0.8 * Pr ** n
    out = {"Nu": nu}
    if k_f is not None and D is not None:
        out["h"] = nu * k_f / D
    return out


def laminar_nusselt(boundary="constant_T", k_f=None, D=None):
    """Nu laminar berkembang penuh pipa lingkaran (PHYS-3 §4).

    'constant_T' -> 3,66; 'constant_q' -> 4,36. h=Nu*k_f/D bila diberikan.
    """
    values = {"constant_T": 3.66, "constant_q": 4.36}
    if boundary not in values:
        raise ValueError(f"boundary tidak dikenal: {boundary!r}")
    nu = values[boundary]
    out = {"Nu": nu}
    if k_f is not None and D is not None:
        out["h"] = nu * k_f / D
    return out


def radiation_net(epsilon, A, T_surface_K, T_surroundings_K):
    """Radiasi neto Stefan-Boltzmann q=eps*sigma*A*(Ts^4-Tsur^4) (PHYS-3 §5).

    sigma=5,67e-8 W/(m2 K4) seperti dicatat riset; T absolut [K].
    """
    if not (0.0 <= epsilon <= 1.0):
        raise ValueError("epsilon harus 0-1")
    if T_surface_K < 0 or T_surroundings_K < 0:
        raise ValueError("suhu harus absolut (K)")
    sigma = 5.67e-8
    return epsilon * sigma * A * (T_surface_K ** 4
                                  - T_surroundings_K ** 4)


def thermal_expansion(alpha, L0, delta_T):
    """Pemuaian linear delta_L=alpha*L0*delta_T (PHYS-3 §6)."""
    return alpha * L0 * delta_T


def thermal_stress_constrained(E, alpha, delta_T, A=None):
    """Tegangan termal batang terkekang penuh (PHYS-3 §7).

    Besar sigma=E*alpha*delta_T; tanda negatif (tekan) bila dipanaskan
    (delta_T>0) dan dicegah memuai. F=sigma*A bila A diberikan.
    """
    magnitude = E * alpha * delta_T
    out = {"sigma_magnitude": abs(magnitude), "sigma_signed": -magnitude}
    if A is not None:
        out["F_magnitude"] = abs(magnitude) * A
    return out


def gearbox_heat_balance(P_in, eta, K=None, A=None, T_ambient=None):
    """Neraca panas gearbox tunak (PHYS-3 §8).

    P_loss=P_in*(1-eta); bila K dan A diberikan delta_T=P_loss/(K*A)
    dan T_eq=T_ambient+delta_T bila T_ambient diberikan.
    K koefisien gabungan housing adalah input (bukan tabel di sini).
    """
    if not (0.0 <= eta <= 1.0):
        raise ValueError("eta harus 0-1")
    p_loss = P_in * (1.0 - eta)
    out = {"P_loss": p_loss}
    if K is not None and A is not None:
        if K <= 0 or A <= 0:
            raise ValueError("K dan A harus positif")
        out["delta_T"] = p_loss / (K * A)
        if T_ambient is not None:
            out["T_eq"] = T_ambient + out["delta_T"]
    return out


# --- PHYS-4: fluida dan pelumasan ---

def reynolds_pipe(v, D, nu=None, rho=None, mu=None):
    """Bilangan Reynolds pipa dan rezimnya (PHYS-4 §1).

    Re=v*D/nu atau rho*v*D/mu. Ambang konvensi riset: <2300 laminar,
    2300-4000 transisi, >4000 turbulen.
    """
    if nu is not None:
        re = v * D / nu
    elif rho is not None and mu is not None:
        re = rho * v * D / mu
    else:
        raise ValueError("berikan nu, atau rho dan mu")
    regime = ("laminar" if re < 2300 else
              "transisi" if re <= 4000 else "turbulen")
    return {"Re": re, "regime": regime}


def darcy_weisbach(f, L, D, rho, v, g=9.81):
    """Rugi tekanan Darcy-Weisbach (PHYS-4 §2).

    delta_p=f*(L/D)*rho*v^2/2 [Pa]; h_f=f*(L/D)*v^2/(2g) [m].
    f faktor Darcy (bukan Fanning), input dari friction_factor/haaland.
    """
    if D <= 0:
        raise ValueError("D harus positif")
    return {"delta_p": f * (L / D) * rho * v ** 2 / 2.0,
            "h_f": f * (L / D) * v ** 2 / (2.0 * g)}


def friction_factor(Re, epsilon=None, D=None):
    """Faktor gesekan Darcy: laminar 64/Re, turbulen Colebrook (PHYS-4 §3).

    Colebrook implisit diselesaikan iterasi titik tetap deterministik
    (maks 100 iterasi, toleransi 1e-12 pada 1/sqrt(f)).
    Re transisi 2300-4000 ditolak (tak terprediksi menurut riset).
    """
    if Re <= 0:
        raise ValueError("Re harus positif")
    if Re < 2300:
        return 64.0 / Re
    if Re <= 4000:
        raise ValueError("rezim transisi 2300-4000: f tidak terprediksi")
    if epsilon is None or D is None:
        raise ValueError("Colebrook perlu epsilon dan D")
    rel = epsilon / D
    x = 1.0 / math.sqrt(haaland_friction_factor(Re, epsilon, D))
    for _ in range(100):
        x_new = -2.0 * math.log10(rel / 3.7 + 2.51 * x / Re)
        if abs(x_new - x) < 1e-12:
            x = x_new
            break
        x = x_new
    return 1.0 / x ** 2


def haaland_friction_factor(Re, epsilon, D):
    """Aproksimasi eksplisit Haaland (PHYS-4 §4), turbulen Re>=4000."""
    if Re < 4000:
        raise ValueError("Haaland untuk turbulen Re>=4000")
    if D <= 0 or epsilon < 0:
        raise ValueError("D>0 dan epsilon>=0")
    x = -1.8 * math.log10(((epsilon / D) / 3.7) ** 1.11 + 6.9 / Re)
    return 1.0 / x ** 2


def walther_fit(nu1, T1_K, nu2, T2_K):
    """Konstanta Walther/ASTM D341 A,B dari dua titik ukur (PHYS-4 §5).

    nu [mm2/s], T absolut [K]. Mengembalikan (A, B) untuk
    log10(log10(nu+0,7)) = A - B*log10(T).
    """
    def z(nu):
        if nu + 0.7 <= 1.0:
            raise ValueError("bentuk polos Walther perlu nu>=2 mm2/s")
        return math.log10(math.log10(nu + 0.7))
    if T1_K <= 0 or T2_K <= 0 or T1_K == T2_K:
        raise ValueError("T absolut positif dan berbeda")
    z1, z2 = z(nu1), z(nu2)
    B = (z1 - z2) / (math.log10(T2_K) - math.log10(T1_K))
    A = z1 + B * math.log10(T1_K)
    return A, B


def walther_viscosity(T_K, A, B):
    """Viskositas kinematik dari Walther/ASTM D341 (PHYS-4 §5).

    nu = 10^(10^(A-B*log10(T))) - 0,7 [mm2/s], T absolut [K].
    A,B dari walther_fit dua titik ukur oli yang sama.
    """
    if T_K <= 0:
        raise ValueError("T harus absolut (K)")
    return 10.0 ** (10.0 ** (A - B * math.log10(T_K))) - 0.7


def hamrock_dowson(eta0, u, E_prime, Rx, alpha, w, k):
    """Tebal film EHL Hamrock-Dowson kontak eliptik (PHYS-4 §6).

    H_min=3,63*U^0,68*G^0,49*W^-0,073*[1-exp(-0,68k)]
    H_c  =2,69*U^0,67*G^0,53*W^-0,067*[1-0,61*exp(-0,73k)]
    U=eta0*u/(E'*Rx), G=alpha*E', W=w/(E'*Rx^2), h=H*Rx.
    PERINGATAN riset: definisi E' berbeda faktor 2 antar sumber;
    E_prime input harus konsisten dengan definisi rumus ini.
    alpha (koefisien tekanan-viskositas) input dari data oli.
    """
    if min(eta0, u, E_prime, Rx, alpha, w, k) <= 0:
        raise ValueError("semua input Hamrock-Dowson harus positif")
    U = eta0 * u / (E_prime * Rx)
    G = alpha * E_prime
    W = w / (E_prime * Rx ** 2)
    h_min_ratio = (3.63 * U ** 0.68 * G ** 0.49 * W ** -0.073
                   * (1.0 - math.exp(-0.68 * k)))
    h_c_ratio = (2.69 * U ** 0.67 * G ** 0.53 * W ** -0.067
                 * (1.0 - 0.61 * math.exp(-0.73 * k)))
    return {"U": U, "G": G, "W": W,
            "h_min": h_min_ratio * Rx, "h_c": h_c_ratio * Rx}


def lambda_ratio(h_min, Rq1, Rq2):
    """Rasio lambda=h_min/sigma, sigma=sqrt(Rq1^2+Rq2^2) (PHYS-4 §7).

    Rezim menurut ambang riset: lambda<1 batas (boundary),
    1-3 campuran, >3 film penuh.
    """
    sigma = math.hypot(Rq1, Rq2)
    if sigma <= 0:
        raise ValueError("kekasaran gabungan harus positif")
    lam = h_min / sigma
    regime = ("boundary" if lam < 1.0 else
              "mixed" if lam <= 3.0 else "full_film")
    return {"lambda": lam, "sigma": sigma, "regime": regime}



def _not_checked_reason(entry):
    """Reason not_checked; entri belum yakin selalu diawali frasa perintah."""
    reason = entry["reason"] or "rumus belum terverifikasi"
    if not entry["confident"] and "rumus belum terverifikasi" not in reason:
        reason = "rumus belum terverifikasi — " + reason
    return reason

def evaluate(entry_name, **kwargs):
    """Evaluasi satu entri ENTRIES berdasarkan nama persisnya.

    Entri tanpa implementasi (impl None) mengembalikan
    {"status": "not_checked", ...} beserta reason — tidak ada angka
    yang dikarang. Entri terimplementasi memanggil fungsinya dengan
    kwargs dan mengembalikan {"status": "ok", "result": ...}.
    Nama tidak dikenal menaikkan KeyError.
    """
    for entry in ENTRIES:
        if entry["name"] == entry_name:
            break
    else:
        raise KeyError(f"entri tidak dikenal: {entry_name!r}")
    if entry["impl"] is None or not entry["confident"]:
        return {"status": "not_checked", "entry": entry["name"],
                "code": entry["code"], "status_raw": entry["status_raw"],
                "reason": _not_checked_reason(entry)}
    result = globals()[entry["impl"]](**kwargs)
    return {"status": "ok", "entry": entry["name"], "code": entry["code"],
            "impl": entry["impl"], "result": result}
