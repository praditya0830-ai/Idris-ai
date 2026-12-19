"""Implementasi riset rumus domain MAT (MAT-1..MAT-6).

Sumber: file riset riset-muse-MAT-*.md (15 Des 2026)
Setiap baris tabel ringkasan tiap file = satu entri di ENTRIES.
`confident` hanya True bila status riset persis 'yakin'.
Fungsi impl hanya untuk rumus eksplisit sederhana yang yakin; tabel
material/allowable dan entri tidak yakin/tidak tersedia terbuka:
impl=None + reason, evaluate() mengembalikan not_checked.
Tidak ada angka material yang dikarang: semua sifat material adalah
masukan pemanggil. Fungsi murni deterministik, hanya modul math.
"""
import math

ENTRIES = (
    {'code': 'MAT-1.1', 'name': 'Definisi typical/S/A/B-basis', 'source': 'MMPDS/EASA ringkasan terbuka', 'range': 'Desain struktur logam', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'tabel sifat material dari datasheet — nilai harus dari datasheet/spec bentuk terkait, tidak dikarang; catatan riset: Nilai A/B per material tidak tersedia terbuka'},
    {'code': 'MAT-1.2', 'name': 'Al 2024-T3/T351', 'source': 'Kaiser datasheet', 'range': 'Sheet/bar/tube, suhu ruang', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'tabel sifat material dari datasheet — nilai harus dari datasheet/spec bentuk terkait, tidak dikarang; catatan riset: Tipikal; minimum per spec/bentuk'},
    {'code': 'MAT-1.3', 'name': 'Al 7075-T6/T73', 'source': 'Kaiser datasheet', 'range': 'Rod/bar, suhu ruang', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'tabel sifat material dari datasheet — nilai harus dari datasheet/spec bentuk terkait, tidak dikarang; catatan riset: T73 SCC vs kekuatan'},
    {'code': 'MAT-1.4', 'name': 'Ti-6Al-4V annealed/STA', 'source': 'RMI/ATI ringkasan, AMS min', 'range': 's/d ~400°C', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'tabel sifat material dari datasheet — nilai harus dari datasheet/spec bentuk terkait, tidak dikarang; catatan riset: STA elongasi turun'},
    {'code': 'MAT-1.5', 'name': 'Baja 300M', 'source': 'Carpenter/Latrobe via ringkasan, AMS 6417/6419 min', 'range': 'Q&T temper ~300°C', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Datasheet produsen langsung sebagian via sekunder'},
    {'code': 'MAT-1.6', 'name': 'Baja 4340', 'source': 'Carpenter via ringkasan, AMS 6414', 'range': 'Q&T, temper menentukan', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Rentang sangat lebar'},
    {'code': 'MAT-1.7', 'name': 'Baja 9310 carburized', 'source': 'Carpenter/Latrobe datasheet', 'range': 'Case 60–62 HRC, core pseudo-carb', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'tabel sifat material dari datasheet — nilai harus dari datasheet/spec bentuk terkait, tidak dikarang; catatan riset: Core ≠ case'},
    {'code': 'MAT-1.8', 'name': '17-4PH H900–H1150', 'source': 'ARMCO/Cleveland-Cliffs bulletin via ringkasan', 'range': 'Bar, aging menentukan', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'tabel sifat material dari datasheet — nilai harus dari datasheet/spec bentuk terkait, tidak dikarang; catatan riset: Tipikal > minimum'},
    {'code': 'MAT-1.9', 'name': 'Inconel 718 aged', 'source': 'Special Metals SMC-045 via ringkasan, AMS 5662 min', 'range': 's/d ~650°C', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'tabel sifat material dari datasheet — nilai harus dari datasheet/spec bentuk terkait, tidak dikarang; catatan riset: Annealed jauh lebih lunak'},
    {'code': 'MAT-1.10', 'name': 'Efek suhu & specific strength', 'source': 'Datasheet di atas', 'range': 'Per alloy', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Kurva suhu Al/baja rinci tidak tersedia terbuka'},
    {'code': 'MAT-1.11', 'name': 'Nilai A/B-basis MMPDS, kurva S-N, KIC per bentuk', 'source': 'MMPDS berbayar', 'range': '—', 'status_raw': 'tidak tersedia terbuka', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'tidak tersedia terbuka/berbayar dalam riset — tidak diimplementasikan, jangan karang nilai; catatan riset: Jangan diisi'},
    {'code': 'MAT-2.1', 'name': 'Profil karbon Fick + D Arrhenius', 'source': 'Callister & Rethwisch via sumber terbuka; Bloor Engineering', 'range': 'Austenit, ~870–950 °C, semi-tak-hingga', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'fick_carbon_profile', 'reason': None},
    {'code': 'MAT-2.2', 'name': 'Harris d=K√t (karburasi)', 'source': 'Harris 1943 via FireCAD/Bloor', 'range': 'Baja karbon rendah/legura rendah, CP jenuh', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'Harris d=K√t (karburasi)', 'impl': 'harris_case_depth', 'reason': None},
    {'code': 'MAT-2.3', 'name': 'Nitriding d=k√t, k Arrhenius', 'source': 'FireCAD; literatur terbuka', 'range': '~480–580 °C, baja nitriding', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': 'Nitriding d=k√t, k Arrhenius', 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: k sangat tergantung baja/proses; nilai default ilustratif'},
    {'code': 'MAT-2.4', 'name': 'Skin depth induksi δ=√(ρ/(πfμ0μr))', 'source': 'Teori EM; MetallurgyZone/Bloor', 'range': 'Konduktor, gelombang bidang', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'Skin depth induksi δ=√(ρ/(πfμ0μr))', 'impl': 'induction_skin_depth', 'reason': None},
    {'code': 'MAT-2.5', 'name': 'Estimasi case induksi d≈kδ / 500/√f', 'source': 'MetallurgyZone; Metalurgika', 'range': 'Baja C menengah, di atas Curie', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Empiris, k tidak tunggal'},
    {'code': 'MAT-2.6', 'name': 'Intensitas Almen + aturan saturasi 10%', 'source': 'SAE J442/J443 via ringkasan terbuka; AMS 2430/2432', 'range': 'Shot peening terkendali', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'almen_saturation_check', 'reason': None},
    {'code': 'MAT-2.7', 'name': 'Coverage Avrami C=100[1−exp(−π r²Rt)]', 'source': 'Kirk & Abyaneh, Shot Peener', 'range': 'Dampak acak seragam', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'Coverage Avrami C=100[1−exp(−π r²Rt)]', 'impl': 'shot_peening_coverage', 'reason': None},
    {'code': 'MAT-3.1', 'name': 'Deret galvanik air laut (potensial vs SCE)', 'source': 'ASTM G82 Fig.1 via sumber terbuka', 'range': 'Air laut mengalir, 5–30 °C', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'tabel deret galvanik/potensial per material — nilai harus dari tabel lingkungan terkait, tidak dikarang; catatan riset: Berubah di lingkungan lain; pasif/aktif ganda'},
    {'code': 'MAT-3.2', 'name': 'MIL-STD-889D rating 0–6 + ambang 0,009 mil/thn', 'source': 'MIL-STD-889D §5.1–5.5 via ringkasan terbuka', 'range': 'Air laut buatan, rasio area 1:1', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'tabel rating MIL-STD-889D per pasangan material — tidak direproduksi/dikarang; catatan riset: Tabel I–III lengkap tidak disalin'},
    {'code': 'MAT-3.3', 'name': 'Rasio area anoda/katoda A/C = CR/0,009', 'source': 'MIL-STD-889D §5.5 via ringkasan', 'range': 'Sama seperti di atas', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': 'Rasio area anoda/katoda A/C = CR/0,009', 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Bentuk persis dari ringkasan sekunder'},
    {'code': 'MAT-3.4', 'name': 'Anodic index + batas ΔV 0,15/0,25/0,50 V', 'source': 'Tabel gaya MIL-STD-889 lama via sumber terbuka', 'range': 'Penyaringan awal pasangan logam', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Bukan metode 889D rating; sering dicampur'},
    {'code': 'MAT-3.5', 'name': 'Faraday CR = 3,27×10⁻³·i·EW/ρ', 'source': 'Hukum Faraday; ASTM G102 (konsep)', 'range': 'Korosi seragam, efisiensi arus 100%', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'Faraday CR = 3,27×10⁻³·i·EW/ρ', 'impl': 'faraday_corrosion_rate', 'reason': None},
    {'code': 'MAT-3.6', 'name': 'PREN = %Cr+3,3%Mo+16%N', 'source': 'Literatur terbuka produsen', 'range': 'Stainless, klorida, pitting/celah', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'PREN = %Cr+3,3%Mo+16%N', 'impl': 'pren', 'reason': None},
    {'code': 'MAT-3.7', 'name': 'Ambang SCC klorida (suhu/Cl⁻/tegangan) + KI vs KISCC', 'source': 'Literatur terbuka; HSE RR902 via ringkasan', 'range': 'Austenitik 304/316 terutama', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Bukan batas aman absolut; evaporasi mengalahkan 60 °C'},
    {'code': 'MAT-4.1', 'name': 'Ambang kerentanan ~1000 MPa / 320 HV / 32–39 HRC', 'source': 'ISO 24251-1:2025 ruang lingkup; ISO 4042/B850 via ringkasan', 'range': 'Baja kekuatan tinggi + H + tegangan tarik', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'aturan ambang pemicu yang berbeda antar standar, bukan rumus eksplisit tunggal; catatan riset: Standar berbeda memakai pemicu berbeda'},
    {'code': 'MAT-4.2', 'name': 'Baking 190–220/230 °C, 8–24 jam, mulai ≤1–4 jam', 'source': 'ASTM B850 / ISO 9588 via ringkasan terbuka', 'range': 'Setelah plating/pickling, sebelum beban', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'aturan baking bergantung spesifikasi/tabel standar berbayar — tidak dikarang; catatan riset: Tabel persis per kekuatan dari ringkasan sekunder'},
    {'code': 'MAT-4.3', 'name': 'Tabel bake B850 per pita kekuatan', 'source': 'Ringkasan terbuka B850', 'range': '1001–1800 MPa', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Perlu verifikasi dokumen resmi'},
    {'code': 'MAT-4.4', 'name': 'Difusi keluar slab C̄/C0 deret eksponensial', 'source': 'Crank, Mathematics of Diffusion bab 4 via FireCAD', 'range': 'Pelat, D konstan, permukaan C=0', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'hydrogen_slab_desorption', 'reason': None},
    {'code': 'MAT-4.5', 'name': 'ASTM F519 SLT 200 jam @75% NFS', 'source': 'ASTM F519 via ringkasan + pratinjau resmi', 'range': 'Spesimen 4340 51–53 HRC, proses plating', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': None, 'reason': 'spesifikasi uji ASTM F519 (teks lengkap berbayar), bukan rumus hitung; catatan riset: Teks lengkap berbayar/terkunci'},
    {'code': 'MAT-4.6', 'name': 'ISO 24251-1:2025 kerangka pencegahan', 'source': 'ISO (pratinjau terbuka)', 'range': 'Rm >1000 MPa, bukan H2 bertekanan', 'status_raw': 'tidak tersedia terbuka', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'tidak tersedia terbuka/berbayar dalam riset — tidak diimplementasikan, jangan karang nilai; catatan riset: Isi klausul 5–6 berbayar'},
    {'code': 'MAT-4.7', 'name': 'ASTM B1031', 'source': 'ASTM B1031-26 (guide, berbayar)', 'range': '—', 'status_raw': 'tidak tersedia terbuka', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'ASTM B1031-26 Standard Guide for Pre- and Post-Coating Heat Treatments of Steel (Stress Relief and Baking) for Reducing the Risk of Internal Hydrogen Embrittlement — guide berbayar tanpa persyaratan wajib; tidak tersedia terbuka, tidak ada angka diisi'},
    {'code': 'MAT-5.1', 'name': '1. Jendela suhu elastomer (screening keluarga)', 'source': 'Pascalor; FITCO; Kastaş via Hidroteknik', 'range': 'Compound standar, udara kering/fluida khas', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Antar-sumber berbeda; wajib datasheet compound'},
    {'code': 'MAT-5.2', 'name': '2. Tg / HDT / CUT-RTI polimer termoplastik', 'source': 'Panduan suhu plastik terbuka', 'range': 'Grade tak terisi/terisi, beban rendah', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Tg ≠ suhu layanan untuk semi-kristalin'},
    {'code': 'MAT-5.3', 'name': '3. Kecocokan oli/bahan bakar (matriks keluarga)', 'source': 'Parker ORD 5700 §VII (judul); panduan terbuka', 'range': 'Screening awal', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Konsentrasi+suhu+aditif menentukan'},
    {'code': 'MAT-5.4', 'name': '4. Volume swell ΔV/V', 'source': 'Parker ORD 5700 §2.4.10, hlm. 2-13', 'range': 'Immersion elastomer', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'volume_swell_pct', 'reason': None},
    {'code': 'MAT-5.5', 'name': '5. Compression set', 'source': 'Parker ORD 5700 §2.4.11, Fig. 2-9', 'range': 'Squeeze ±25%, waktu/suhu uji tertentu', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'compression_set_pct', 'reason': None},
    {'code': 'MAT-5.6', 'name': '6. Creep Findley', 'source': 'MDPI 2016, Pers. (2)', 'range': 'Tegangan/suhu tetap, primary creep', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'findley_creep_strain', 'reason': None},
    {'code': 'MAT-5.7', 'name': '7. Compliance/modulus creep & Prony', 'source': 'REF·DB Viscoelasticity', 'range': 'Linear viscoelastic', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'prony_relaxation_modulus', 'reason': None},
    {'code': 'MAT-5.8', 'name': '8. TTS: WLF & Arrhenius shift', 'source': 'MDPI 2016; panduan creep terbuka', 'range': 'Dekat Tg (WLF) / jauh dari Tg (Arrhenius)', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: C1,C2,Ea spesifik material'},
    {'code': 'MAT-5.9', 'name': '9. Umur aging Arrhenius', 'source': 'Pascalor; Med. Eng. Phys. 30 (2008) 1270–1274', 'range': 'Satu mekanisme degradasi', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Aturan “dobel/10 °C” hanya aproksimasi'},
    {'code': 'MAT-6.1', 'name': '1. Rule of mixtures + Halpin–Tsai', 'source': 'Modul komposit terbuka; Halpin–Tsai', 'range': 'UD kontinu, bonding sempurna', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: E2 sensitif ξ & E_f transversal'},
    {'code': 'MAT-6.2', 'name': '2. Kekakuan tereduksi Q ply', 'source': 'University2u SPA302; contoh T300/5208 terbuka', 'range': 'Plane stress, ortotropik linear', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'ply_reduced_stiffness_q', 'reason': None},
    {'code': 'MAT-6.3', 'name': '3. Transformasi Q̄(θ)', 'source': 'MIT OCW 3.11 plate code; ringkasan CLT', 'range': 'Sudut ply terhadap sumbu laminat', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'transformed_qbar', 'reason': None},
    {'code': 'MAT-6.4', 'name': '4. Matriks ABD & tegangan ply', 'source': 'MIT OCW; University2u', 'range': 'Laminat tipis, Kirchhoff, bonding sempurna', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'laminate_abd', 'reason': None},
    {'code': 'MAT-6.5', 'name': '5. Tsai–Wu', 'source': 'ABD Composites (contoh T300/5208)', 'range': 'Ply plane stress, first-ply failure', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'tsai_wu_index', 'reason': None},
    {'code': 'MAT-6.6', 'name': '6. Hashin (plane stress)', 'source': 'Hashin 1980 via Springer 2019 Pers. (1)–(4)', 'range': 'UD, mode serat/matriks', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'hashin_indices', 'reason': None},
    {'code': 'MAT-6.7', 'name': '7. Knockdown hot/wet & gabungan', 'source': 'NASA TM Nettles 2009 Table 1; University2u SPA401', 'range': 'Carbon/epoxy QI (data contoh)', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: Faktor per material system dari uji'},
    {'code': 'MAT-6.8', 'name': '8. A-basis/B-basis allowable', 'source': 'University2u SPA401 (definisi)', 'range': 'Populasi material terkualifikasi', 'status_raw': 'tidak tersedia terbuka', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'tidak tersedia terbuka/berbayar dalam riset — tidak diimplementasikan, jangan karang nilai; catatan riset: Metode/tabel CMH-17 berbayar'},
    {'code': 'MAT-6.9', 'name': '9. Modulus efektif & strength ratio FPF', 'source': 'Contoh laminat terbuka [0/±45/90]s', 'range': 'Simetris, beban membran', 'status_raw': 'tidak yakin', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi; catatan riset: FPF ≠ kekuatan ultimit laminat'},
)

__all__ = ["ENTRIES", "evaluate"] + sorted({e["impl"] for e in ENTRIES if e["impl"]})

_R_GAS = 8.314  # J/(mol*K), sebagaimana dinyatakan riset MAT-2/MAT-4
_MU0 = 4.0 * math.pi * 1e-7  # H/m, MAT-2 §4


def _pos(name, value):
    if value is None or value <= 0:
        raise ValueError(f"{name} harus > 0, dapat {value!r}")
    return value


# --- MAT-2.1: profil karbon Fick + D Arrhenius -------------------------------
def fick_carbon_profile(x_m, t_s, c_surface, c_initial, diffusivity_m2_s=None,
                        d0_m2_s=None, activation_energy_j_mol=None,
                        temp_k=None):
    """(Cx-C0)/(Cs-C0) = 1-erf[x/(2*sqrt(D*t))]; D = D0*exp(-Q/(R*T)).
    Beri diffusivity_m2_s langsung, atau d0+Q+T (nilai D0/Q dari pemanggil;
    riset mencatat perbedaan antar sumber, jadi tidak ditanam di sini)."""
    if diffusivity_m2_s is None:
        _pos("d0_m2_s", d0_m2_s)
        _pos("temp_k", temp_k)
        if activation_energy_j_mol is None:
            raise ValueError("beri activation_energy_j_mol")
        diffusivity_m2_s = d0_m2_s * math.exp(
            -activation_energy_j_mol / (_R_GAS * temp_k))
    _pos("diffusivity_m2_s", diffusivity_m2_s)
    _pos("t_s", t_s)
    if x_m < 0:
        raise ValueError("x_m tidak boleh negatif")
    ratio = 1.0 - math.erf(x_m / (2.0 * math.sqrt(diffusivity_m2_s * t_s)))
    return {"c_x": c_initial + ratio * (c_surface - c_initial),
            "ratio": ratio, "diffusivity_m2_s": diffusivity_m2_s}


# --- MAT-2.2: Harris d = K*sqrt(t) -------------------------------------------
def harris_case_depth(t_hours, k_mm_per_sqrt_h=None, temp_k=None):
    """Kedalaman case karburasi d = K*sqrt(t) [mm, t jam].
    Tanpa K, pakai bentuk suhu Harris total case:
    d = 803*sqrt(t)/10^(3722/T), T dalam K (jangan campur K ECD)."""
    _pos("t_hours", t_hours)
    if k_mm_per_sqrt_h is None:
        _pos("temp_k", temp_k)
        k_mm_per_sqrt_h = 803.0 / 10.0 ** (3722.0 / temp_k)
    return {"case_depth_mm": k_mm_per_sqrt_h * math.sqrt(t_hours),
            "k_mm_per_sqrt_h": k_mm_per_sqrt_h}


# --- MAT-2.4: skin depth induksi ---------------------------------------------
def induction_skin_depth(resistivity_ohm_m, freq_hz, mu_r=1.0):
    """delta = sqrt(rho/(pi*f*mu0*mu_r)) [m]. Bentuk SI riset MAT-2 §4;
    bentuk praktis 503 yang salah satuan di sebagian sumber tidak dipakai."""
    _pos("resistivity_ohm_m", resistivity_ohm_m)
    _pos("freq_hz", freq_hz)
    _pos("mu_r", mu_r)
    delta_m = math.sqrt(resistivity_ohm_m / (math.pi * freq_hz * _MU0 * mu_r))
    return {"delta_m": delta_m, "delta_mm": delta_m * 1000.0}


# --- MAT-2.6: intensitas Almen, aturan saturasi 10% --------------------------
def almen_saturation_check(arc_height_at_t, arc_height_at_2t):
    """Saturasi bila menggandakan waktu paparan menaikkan arc height <=10%.
    Intensitas = arc height pada titik saturasi (strip dinyatakan pemanggil)."""
    _pos("arc_height_at_t", arc_height_at_t)
    increase_pct = 100.0 * (arc_height_at_2t - arc_height_at_t) \
        / arc_height_at_t
    return {"increase_pct": increase_pct, "saturated": increase_pct <= 10.0,
            "intensity_arc_height": arc_height_at_t
            if increase_pct <= 10.0 else None}


# --- MAT-2.7: coverage shot peening Avrami -----------------------------------
def shot_peening_coverage(dent_radius, dent_rate_per_area_time, t):
    """C(%) = 100[1-exp(-pi*r^2*R*t)]; satuan r/R/t konsisten dari pemanggil.
    Full coverage konvensional = 98% terukur."""
    _pos("dent_radius", dent_radius)
    _pos("dent_rate_per_area_time", dent_rate_per_area_time)
    if t < 0:
        raise ValueError("t tidak boleh negatif")
    exponent = math.pi * dent_radius ** 2 * dent_rate_per_area_time * t
    return {"coverage_pct": 100.0 * (1.0 - math.exp(-exponent))}


# --- MAT-3.5: laju korosi Faraday --------------------------------------------
def faraday_corrosion_rate(i_corr_ua_cm2, equivalent_weight, density_g_cm3):
    """CR [mm/tahun] = 3,27e-3 * i_corr [uA/cm2] * EW/rho [g/cm3].
    Korosi seragam, efisiensi arus 100%; bukan untuk pitting/celah."""
    _pos("density_g_cm3", density_g_cm3)
    _pos("equivalent_weight", equivalent_weight)
    return {"corrosion_rate_mm_per_year":
            3.27e-3 * i_corr_ua_cm2 * equivalent_weight / density_g_cm3}


# --- MAT-3.6: PREN -------------------------------------------------------------
def pren(cr_pct, mo_pct, n_pct, n_coeff=16.0, w_pct=0.0):
    """PREN = %Cr + 3,3*(%Mo+0,5*%W) + n_coeff*%N (persen massa).
    n_coeff=16 umum, 30 varian duplex menurut riset."""
    return {"pren": cr_pct + 3.3 * (mo_pct + 0.5 * w_pct) + n_coeff * n_pct}


# --- MAT-4.4: difusi hidrogen keluar, model slab ------------------------------
def hydrogen_slab_desorption(thickness_m, t_s, diffusivity_m2_s=None,
                             d0_m2_s=None, activation_energy_j_mol=None,
                             temp_k=None, terms=1000):
    """C_rata/C0 = sum_m 8/((2m+1)^2*pi^2) * exp(-(2m+1)^2*pi^2*D*t/L^2),
    pelat desorpsi dua sisi, permukaan C=0, D konstan dari pemanggil."""
    if diffusivity_m2_s is None:
        _pos("d0_m2_s", d0_m2_s)
        _pos("temp_k", temp_k)
        if activation_energy_j_mol is None:
            raise ValueError("beri activation_energy_j_mol")
        diffusivity_m2_s = d0_m2_s * math.exp(
            -activation_energy_j_mol / (_R_GAS * temp_k))
    _pos("thickness_m", thickness_m)
    _pos("diffusivity_m2_s", diffusivity_m2_s)
    if t_s < 0:
        raise ValueError("t_s tidak boleh negatif")
    fourier = diffusivity_m2_s * t_s / thickness_m ** 2
    ratio = 0.0
    for m in range(terms):
        k = 2 * m + 1
        ratio += 8.0 / (k * k * math.pi ** 2) \
            * math.exp(-k * k * math.pi ** 2 * fourier)
    return {"c_mean_ratio": ratio, "diffusivity_m2_s": diffusivity_m2_s,
            "fourier_number": fourier}


# --- MAT-5.4: volume swell -----------------------------------------------------
def volume_swell_pct(v_initial, v_after):
    """DeltaV/V0 * 100% = (V1-V0)/V0 * 100%."""
    _pos("v_initial", v_initial)
    return {"volume_change_pct": 100.0 * (v_after - v_initial) / v_initial}


# --- MAT-5.5: compression set --------------------------------------------------
def compression_set_pct(t_initial, t_spacer, t_recovered):
    """C = (t0-tr)/(t0-ts) * 100%; 0% pulih penuh, 100% tanpa gaya seal."""
    if t_initial == t_spacer:
        raise ValueError("t_initial harus != t_spacer")
    return {"compression_set_pct":
            100.0 * (t_initial - t_recovered) / (t_initial - t_spacer)}


# --- MAT-5.6: creep Findley ----------------------------------------------------
def findley_creep_strain(eps_initial, eps_coeff, exponent_n, t_ratio):
    """eps(t) = eps0 + eps_t*(t/t0)^n, tegangan/suhu tetap.
    Parameter wajib fit dari uji grade bersangkutan (dari pemanggil)."""
    _pos("t_ratio", t_ratio)
    return {"strain": eps_initial + eps_coeff * t_ratio ** exponent_n}


# --- MAT-5.7: compliance/modulus creep & Prony ---------------------------------
def prony_relaxation_modulus(t, e_inf, prony_terms, stress=None, strain=None):
    """E(t) = E_inf + sum Ei*exp(-t/tau_i); prony_terms = [(Ei, tau_i), ...].
    Opsional: J(t)=eps/sigma dan Ec=sigma/eps bila stress+strain diberi.
    J(t) dan E(t) bukan resiprokal eksak (catatan riset)."""
    if t < 0:
        raise ValueError("t tidak boleh negatif")
    e_t = e_inf
    for e_i, tau_i in prony_terms:
        _pos("tau_i", tau_i)
        e_t += e_i * math.exp(-t / tau_i)
    out = {"e_t": e_t, "e_0": e_inf + sum(e_i for e_i, _ in prony_terms)}
    if stress is not None and strain is not None:
        _pos("stress", stress)
        _pos("strain", strain)
        out["creep_compliance_j"] = strain / stress
        out["creep_modulus_ec"] = stress / strain
    return out


# --- MAT-6.2: kekakuan tereduksi Q ply -----------------------------------------
def ply_reduced_stiffness_q(e1, e2, g12, nu12):
    """Plane stress ortotropik: nu21=nu12*E2/E1;
    Q11=E1/(1-nu12*nu21), Q22=E2/(...), Q12=nu12*E2/(...), Q66=G12.
    Input modulus dari uji/pemanggil. Matriks 3x3 tuple-of-tuples."""
    _pos("e1", e1)
    _pos("e2", e2)
    nu21 = nu12 * e2 / e1
    denom = 1.0 - nu12 * nu21
    if denom == 0:
        raise ValueError("1-nu12*nu21 = 0")
    q11, q22 = e1 / denom, e2 / denom
    q12 = nu12 * e2 / denom
    return {"nu21": nu21,
            "Q": ((q11, q12, 0.0), (q12, q22, 0.0), (0.0, 0.0, g12))}


# --- MAT-6.3: transformasi Qbar(theta) -----------------------------------------
def transformed_qbar(q, theta_deg):
    """Qbar(theta) bentuk polinomial riset MAT-6 §3; theta dari sumbu x
    laminat ke arah serat. q = matriks Q 3x3 dari ply_reduced_stiffness_q."""
    (q11, q12, _), (_, q22, _), (_, _, q66) = q
    m = math.cos(math.radians(theta_deg))
    n = math.sin(math.radians(theta_deg))
    m2, n2, m4, n4 = m * m, n * n, m ** 4, n ** 4
    qb11 = q11 * m4 + 2.0 * (q12 + 2.0 * q66) * m2 * n2 + q22 * n4
    qb22 = q11 * n4 + 2.0 * (q12 + 2.0 * q66) * m2 * n2 + q22 * m4
    qb12 = (q11 + q22 - 4.0 * q66) * m2 * n2 + q12 * (m4 + n4)
    qb66 = (q11 + q22 - 2.0 * q12 - 2.0 * q66) * m2 * n2 + q66 * (m4 + n4)
    qb16 = (q11 - q12 - 2.0 * q66) * m ** 3 * n \
        - (q22 - q12 - 2.0 * q66) * m * n ** 3
    qb26 = (q11 - q12 - 2.0 * q66) * m * n ** 3 \
        - (q22 - q12 - 2.0 * q66) * m ** 3 * n
    return {"Qbar": ((qb11, qb12, qb16), (qb12, qb22, qb26),
                     (qb16, qb26, qb66))}


# --- MAT-6.4: matriks ABD laminat klasik ---------------------------------------
def laminate_abd(plies):
    """Aij=sum Qbar(z_k-z_{k-1}); Bij=1/2 sum Qbar(z_k^2-z_{k-1}^2);
    Dij=1/3 sum Qbar(z_k^3-z_{k-1}^3). plies = [(Qbar3x3, z_bawah, z_atas)]
    dengan z dari bidang tengah, satuan konsisten dari pemanggil."""
    if not plies:
        raise ValueError("plies kosong")
    a = [[0.0] * 3 for _ in range(3)]
    b = [[0.0] * 3 for _ in range(3)]
    d = [[0.0] * 3 for _ in range(3)]
    for qbar, z_bot, z_top in plies:
        if z_top <= z_bot:
            raise ValueError("z_atas harus > z_bawah tiap ply")
        fa = z_top - z_bot
        fb = 0.5 * (z_top ** 2 - z_bot ** 2)
        fd = (z_top ** 3 - z_bot ** 3) / 3.0
        for i in range(3):
            for j in range(3):
                a[i][j] += qbar[i][j] * fa
                b[i][j] += qbar[i][j] * fb
                d[i][j] += qbar[i][j] * fd
    tup = lambda mtx: tuple(tuple(row) for row in mtx)
    return {"A": tup(a), "B": tup(b), "D": tup(d)}


# --- MAT-6.5: Tsai-Wu ------------------------------------------------------------
def tsai_wu_index(sigma1, sigma2, tau12, xt, xc, yt, yc, s,
                  f12=None):
    """FI = F1*s1+F2*s2+F11*s1^2+F22*s2^2+F66*t12^2+2F12*s1*s2;
    F12 default estimasi -1/2*sqrt(F11*F22) riset. R dari Q R^2+L R-1=0.
    Kekuatan positif dari pemanggil, satuan tegangan konsisten."""
    for nm, v in (("xt", xt), ("xc", xc), ("yt", yt), ("yc", yc), ("s", s)):
        _pos(nm, v)
    f1 = 1.0 / xt - 1.0 / xc
    f2 = 1.0 / yt - 1.0 / yc
    f11 = 1.0 / (xt * xc)
    f22 = 1.0 / (yt * yc)
    f66 = 1.0 / s ** 2
    if f12 is None:
        f12 = -0.5 * math.sqrt(f11 * f22)
    linear = f1 * sigma1 + f2 * sigma2
    quad = f11 * sigma1 ** 2 + f22 * sigma2 ** 2 + f66 * tau12 ** 2 \
        + 2.0 * f12 * sigma1 * sigma2
    fi = linear + quad
    if quad > 0:
        ratio = (-linear + math.sqrt(linear ** 2 + 4.0 * quad)) / (2.0 * quad)
    else:
        ratio = None
    return {"failure_index": fi, "strength_ratio": ratio,
            "failed": fi >= 1.0}


# --- MAT-6.6: Hashin plane stress ------------------------------------------------
def hashin_indices(sigma1, sigma2, tau12, xt, xc, yt, yc, s12, s23):
    """Indeks Hashin 1980 (riset MAT-6 §6): serat tarik/tekan (serat tekan
    kuadrat (sigma1/Xc)^2, pilihan K2 (a) 17 Des), matriks tarik/tekan.
    Gagal bila indeks mode aktif >= 1.
    S23 wajib dari pemanggil; tidak diganti S12 diam-diam."""
    for nm, v in (("xt", xt), ("xc", xc), ("yt", yt), ("yc", yc),
                  ("s12", s12), ("s23", s23)):
        _pos(nm, v)
    if sigma1 >= 0:
        fiber = (sigma1 / xt) ** 2 + (tau12 / s12) ** 2
        fiber_mode = "fiber_tension"
    else:
        fiber = (sigma1 / xc) ** 2   # K2 pilihan (a): bentuk kuadrat Hashin 1980
        fiber_mode = "fiber_compression"
    if sigma2 >= 0:
        matrix = (sigma2 / yt) ** 2 + (tau12 / s12) ** 2
        matrix_mode = "matrix_tension"
    else:
        matrix = (sigma2 / (2.0 * s23)) ** 2 \
            + ((yc / (2.0 * s23)) ** 2 - 1.0) * (sigma2 / yc) \
            + (tau12 / s12) ** 2
        matrix_mode = "matrix_compression"
    return {"fiber_index": fiber, "fiber_mode": fiber_mode,
            "matrix_index": matrix, "matrix_mode": matrix_mode,
            "max_index": max(fiber, matrix),
            "failed": max(fiber, matrix) >= 1.0}


def evaluate(entry_name, **kwargs):
    """Evaluasi entri ENTRIES berdasarkan code, name, atau nama impl.

    impl=None -> {"status": "not_checked", ...} (tidak dikarang).
    impl ada  -> {"status": "ok", "value": <hasil fungsi>}.
    """
    entry = next((e for e in ENTRIES
                  if entry_name in (e["code"], e["name"], e["impl"])), None)
    if entry is None:
        raise KeyError(f"entri tidak ditemukan: {entry_name!r}")
    if entry["impl"] is None or not entry["confident"]:
        reason = entry["reason"] or "rumus belum terverifikasi"
        if not entry["confident"] and "rumus belum terverifikasi" not in reason:
            reason = "rumus belum terverifikasi — " + reason
        return {"status": "not_checked", "code": entry["code"],
                "reason": reason}
    return {"status": "ok", "code": entry["code"],
            "value": globals()[entry["impl"]](**kwargs)}
