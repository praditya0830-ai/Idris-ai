"""Modul mandiri rumus SHIP dari riset IDRIS (SHIP-1..SHIP-4).

Sumber: file riset riset-muse-SHIP-*.md
(tabel ringkasan awal tiap file; satu baris = satu entri ENTRIES).

Prinsip:
- Fungsi murni deterministik, hanya `math`. Tanpa I/O, tanpa state.
- Nilai tabel aturan kelas/IMO yang tidak tersedia terbuka, koefisien
  yang tidak yakin, dan data kapal nyata TIDAK dikarang: parameter
  semacam itu menjadi input fungsi bila rumusnya eksplisit, atau entri
  ber-impl None dengan reason (not_checked).
- `confident` True hanya bila status_raw persis "yakin".
- Satuan SI; displacement massa dalam ton bila rho [t/m3] (dinyatakan
  per fungsi). Sudut oleng phi dalam derajat pada fungsi stabilitas.
"""

import math

ENTRIES = ({'code': 'SHIP-1.1',
  'name': 'Displacement Δ = ρ∇; ∇ = C_B·L·B·T',
  'source': 'CareerCraftLabs, *Ship Hydrostatics and Stability in Numbers* (web, tanpa nomor '
            'halaman); NavArch Handbook §4.3 (hasil pencarian)',
  'range': 'Kapal terapung statis, satu kondisi muat/sarat tertentu',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Delta=rho*nabla; nabla=C_B*L*B*T',
  'impl': 'displacement',
  'reason': None},
 {'code': 'SHIP-1.2',
  'name': 'BM = I_T/∇; KM = KB + BM; GM = KM − KG',
  'source': 'CareerCraftLabs (web, tanpa nomor halaman)',
  'range': 'Sudut oleng kecil, metacentre ≈ tetap',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'BM=I_T/nabla; KM=KB+BM; GM=KM-KG',
  'impl': 'metacentric_height',
  'reason': None},
 {'code': 'SHIP-1.3',
  'name': 'KG dari momen berat; pergeseran/penambahan berat',
  'source': 'CareerCraftLabs; Engineering Bible (hasil pencarian)',
  'range': 'Statis, berat diketahui posisinya',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': "KG=sum(w_i*kg_i)/sum(w_i); KG'=(Delta*KG+w*h)/(Delta+w)",
  'impl': 'kg_from_weights',
  'reason': None},
 {'code': 'SHIP-1.4',
  'name': 'GZ ≈ GM·sin φ; momen penegak = Δ·g·GZ',
  'source': 'CareerCraftLabs; ShipCalculators (hasil pencarian)',
  'range': 'φ kecil, kira-kira ≤ 10–15°',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'GZ=GM*sin(phi); momen penegak=Delta*g*GZ',
  'impl': 'gz_small_angle',
  'reason': None},
 {'code': 'SHIP-1.5',
  'name': 'GZ wall-sided = sin φ·(GM + ½·BM·tan²φ); sudut loll',
  'source': 'CareerCraftLabs; ShipCalculators (hasil pencarian)',
  'range': 'Sisi vertikal di daerah waterline, sebelum tepi dek terendam / bilga muncul',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'GZ=sin(phi)*(GM+0,5*BM*tan^2(phi)); tan^2(phi_L)=-2*GM/BM',
  'impl': 'gz_wall_sided',
  'reason': None},
 {'code': 'SHIP-1.6',
  'name': 'GZ(φ) = KN(φ) − KG·sin φ (cross curves)',
  'source': 'NavArch Handbook §5.4 (hasil pencarian); ScienceDirect Topics (hasil pencarian)',
  'range': 'Sudut besar, KN pada displacement & trim yang sama',
  'status_raw': 'yakin untuk rumus; tabel KN kapal nyata: tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'GZ(phi)=KN(phi)-KG_fluid*sin(phi)',
  'impl': 'gz_from_kn',
  'reason': None},
 {'code': 'SHIP-1.7',
  'name': 'Koreksi permukaan bebas FSC = ΣFSM/Δ; FSM = ρ_l·i; i = l·b³/12',
  'source': 'CareerCraftLabs; Nautical Solver / ShipCalculators (hasil pencarian)',
  'range': 'Tangki slack, sudut kecil, permukaan bebas ≈ persegi panjang untuk i',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'FSC=sum(FSM)/Delta; FSM=rho_l*i; i=l*b^3/12',
  'impl': 'free_surface_correction',
  'reason': None},
 {'code': 'SHIP-1.8',
  'name': 'Kriteria umum IMO IS Code Part A §2.2 (area GZ, GZ ≥ 0,20 m, φ_GZmax ≥ 25°, GM₀ ≥ 0,15 '
          'm)',
  'source': 'IMO, *International Code on Intact Stability, 2008*, 2020 Edition, Part A hal. 19–21 '
            '(PDF terbuka yang dibuka); MCA MSIS43 Rev 05.23 (PDF terbuka yang dibuka, bagian '
            'awal)',
  'range': 'Relevan dengan kapal kargo & penumpang ≥ 24 m (Part A §1.1.1), semua kondisi muat, '
           'koreksi permukaan bebas diperhitungkan',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'area GZ 0-30>=0,055; 0-40>=0,09; 30-40>=0,03 m*rad; GZ>=0,20 m; phi_GZmax>=25; '
                  'GM0>=0,15 m',
  'impl': 'imo_intact_stability_check',
  'reason': None},
 {'code': 'SHIP-1.9',
  'name': 'Weather criterion IMO IS Code Part A §2.3 (l_w1, l_w2 = 1,5·l_w1, φ₀, φ₁, area b ≥ area '
          'a)',
  'source': 'IMO IS Code 2020 Edition, Part A hal. 21–24 (PDF terbuka yang dibuka)',
  'range': 'Relevan dengan §2.3; pengecualian/alternatif untuk tipe tertentu di §1.1.1',
  'status_raw': 'yakin untuk rumus & batas φ₀; tabel X₂, k, s lengkap: tidak tersedia terbuka dari '
                'halaman primer yang sempat dibuka (lihat §9 butir 6)',
  'confident': False,
  'formula_text': 'l_w1=P*A*Z/(1000*g*Delta); l_w2=1,5*l_w1; phi1=109*k*X1*X2*sqrt(r*s); area '
                  'b>=area a',
  'impl': 'imo_weather_criterion',
  'reason': None},
 {'code': 'SHIP-2.1',
  'name': '1. SWBM & gaya geser air tenang dari integrasi kurva beban',
  'source': 'NavArch Handbook §7.2, Formula 01',
  'range': 'Semua kapal sebagai balok; kondisi pemuatan tertentu',
  'status_raw': 'yakin (fisika balok)',
  'confident': False,
  'formula_text': 'Q_sw(x)=integral[b-w]dx; M_sw(x)=integral Q_sw dx',
  'impl': 'still_water_shear_moment',
  'reason': None},
 {'code': 'SHIP-2.2',
  'name': '2. VWBM hogging/sagging bentuk IACS UR S11 + koefisien gelombang Cw',
  'source': 'ClassNK Tech. Journal No.10 2024(II) hlm. 51–52, Pers. (1), mengutip UR S11 Rev.10 '
            '(2020); NavArch §7.2 Formula 02–03',
  'range': 'L ≥ 90 m (NavArch); Cw: 90 ≤ L ≤ 350 m',
  'status_raw': 'tidak yakin (koefisien belum diverifikasi ke teks resmi UR S11)',
  'confident': False,
  'formula_text': 'M_wv,hog/sag bentuk IACS UR S11 + Cw',
  'impl': None,
  'reason': 'Status riset tidak yakin: koefisien belum diverifikasi ke teks resmi UR S11; tidak '
            'diimplementasi.'},
 {'code': 'SHIP-2.3',
  'name': '3. Gaya geser gelombang vertikal bentuk UR S11',
  'source': 'NavArch §7.2 Formula 04',
  'range': 'L ≥ 90 m, faktor distribusi dari gambar aturan',
  'status_raw': 'tidak yakin; faktor distribusi rinci tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'Q_wv bentuk UR S11',
  'impl': None,
  'reason': 'Status riset tidak yakin dan faktor distribusi rinci tidak tersedia terbuka; tidak '
            'diimplementasi.'},
 {'code': 'SHIP-2.4',
  'name': '4. Momen desain total & SWBM yang diizinkan (*permissible*)',
  'source': 'NavArch §7.2 Formula 05–06',
  'range': 'Penampang & tanda yang sama',
  'status_raw': 'yakin sebagai konsep; nilai batasnya mengikuti butir 5',
  'confident': False,
  'formula_text': 'M=M_sw+M_wv; M_sw,perm=sigma_perm*Z_actual*1e3-M_wv',
  'impl': 'total_design_moment',
  'reason': None},
 {'code': 'SHIP-2.5',
  'name': '5. Modulus penampang perlu Z_req & tegangan izin 175/k MPa',
  'source': 'NavArch §7.3 Formula 01 + tabel tegangan izin',
  'range': '0,4L tengah kapal; baja lambung',
  'status_raw': 'tidak yakin (nilai 175/k belum diverifikasi ke teks resmi)',
  'confident': False,
  'formula_text': 'Z_req=|M_sw+M_wv|/sigma_perm*1e-3; sigma_perm=175/k MPa',
  'impl': None,
  'reason': 'Nilai 175/k tidak yakin (belum diverifikasi ke teks resmi); tidak diimplementasi agar '
            'tidak menanam batas aturan kelas yang belum terverifikasi.'},
 {'code': 'SHIP-2.6',
  'name': '6. Modulus minimum Z_min & inersia minimum I_min bentuk UR S11',
  'source': 'NavArch §7.3 Formula 02–03',
  'range': 'L ≥ 90 m',
  'status_raw': 'tidak yakin',
  'confident': False,
  'formula_text': 'Z_min & I_min bentuk UR S11',
  'impl': None,
  'reason': 'Status riset tidak yakin; tidak diimplementasi.'},
 {'code': 'SHIP-2.7',
  'name': '7. Sumbu netral, momen inersia, Z_dek/Z_lunas, σ = M/Z',
  'source': 'NavArch §7.3 Formula 04–05 + langkah 1–8',
  'range': 'Penampang tengah kapal, material longitudinal kontinu',
  'status_raw': 'yakin (mekanika penampang)',
  'confident': False,
  'formula_text': 'z_NA=sum(A_i*z_i)/sum(A_i); I_NA; Z_D/Z_B; sigma=M/Z',
  'impl': 'hull_girder_section',
  'reason': None},
 {'code': 'SHIP-2.8',
  'name': '8. Tegangan geser hull girder τ = Q·S/(I·t) ≤ 110/k MPa',
  'source': 'NavArch §7.3 Formula 06',
  'range': 'Kulit sisi & sekat longitudinal',
  'status_raw': 'rumus yakin; batas 110/k tidak yakin',
  'confident': False,
  'formula_text': 'tau=Q*S/(I_NA*t) (batas 110/k tidak yakin -- input opsional)',
  'impl': 'hull_girder_shear_stress',
  'reason': None},
 {'code': 'SHIP-2.9',
  'name': '9. Konsep aturan DNV (Pt.3 Ch.4/Ch.5) & ABS (SM = M_t/f_p)',
  'source': 'NavArch §7.2–7.3, §3.2 (rujukan struktur aturan); cuplikan hasil pencarian ABS Steel '
            'Vessels <90 m 2011/2012',
  'range': 'DNV: kapal baja; ABS cuplikan: L < 90 m, edisi lama',
  'status_raw': 'tidak tersedia terbuka untuk edisi berlaku; konsep saja',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': 'Aturan DNV/ABS edisi berlaku tidak tersedia terbuka; konsep saja, tidak ada rumus '
            'eksplisit yang boleh ditanam.'},
 {'code': 'SHIP-3.1',
  'name': '1. Bilangan Froude Fn dan Reynolds Rn',
  'source': '[3] bagian Froude/Reynolds; [1] hlm. 253–254',
  'range': 'Definisi umum; konteks HM: Fn ≲ 0,45 (1982) / 0,8 (1984)',
  'status_raw': 'Terbuka',
  'confident': False,
  'formula_text': 'Fn=V/sqrt(g*L); Rn=V*L/nu',
  'impl': 'froude_reynolds',
  'reason': None},
 {'code': 'SHIP-3.2',
  'name': '2. Hambatan total R_T = R_F(1+k1)+R_APP+R_W+R_B+R_TR+R_A',
  'source': '[3][4]; komponen [1] hlm. 253',
  'range': 'Kapal displacement konvensional, air tenang dalam; C_P 0,55–0,85, B/T 2,1–4,0',
  'status_raw': 'Terbuka',
  'confident': False,
  'formula_text': 'R_T=R_F(1+k1)+R_APP+R_W+R_B+R_TR+R_A',
  'impl': 'total_resistance',
  'reason': None},
 {'code': 'SHIP-3.3',
  'name': '3. Gesekan ITTC-1957 C_F, R_F, dan luas basah S pendekatan',
  'source': '[1] hlm. 253–254; [3][4]',
  'range': 'Rn kapal (log10 Rn > 2); S pendekatan bila lines plan tidak ada',
  'status_raw': 'Terbuka',
  'confident': False,
  'formula_text': 'C_F=0,075/(log10(Rn)-2)^2; R_F=0,5*rho*V^2*S*C_F',
  'impl': 'frictional_resistance',
  'reason': None},
 {'code': 'SHIP-3.4',
  'name': '4. Faktor bentuk (1+k1) dan panjang run L_R',
  'source': '[4] rumus 1982 & 1984; [1] hlm. 253',
  'range': 'C_P < 0,95 (penyebut); lambung konvensional',
  'status_raw': 'Terbuka (1982/1984 dari ringkasan sekunder)',
  'confident': False,
  'formula_text': '1+k1 varian 1984; L_R=L*(1-C_P+0,06*C_P*lcb/(4*C_P-1))',
  'impl': 'form_factor_1984',
  'reason': None},
 {'code': 'SHIP-3.5',
  'name': '5. Hambatan appendage R_APP',
  'source': '[1] hlm. 253 Tabel 1; [3][4]',
  'range': 'Appendage konvensional',
  'status_raw': 'Terbuka',
  'confident': False,
  'formula_text': 'R_APP=0,5*rho*V^2*S_APP*(1+k2)*C_F (+ bow-thruster)',
  'impl': 'appendage_resistance',
  'reason': None},
 {'code': 'SHIP-3.6',
  'name': '6. Hambatan gelombang R_W',
  'source': '[1] hlm. 254; [4]',
  'range': 'Fn ≤ 0,40 rumus rendah; 1984: Fn ≥ 0,55 rumus tinggi, interpolasi 0,40–0,55',
  'status_raw': 'Struktur terbuka; sebagian koefisien pembantu (c3, c7, c15, c16) tidak tersedia '
                'terbuka utuh',
  'confident': False,
  'formula_text': 'R_W Holtrop-Mennen (struktur)',
  'impl': None,
  'reason': 'Koefisien pembantu c3/c7/c15/c16 dan rumus R_W-B lengkap tidak tersedia terbuka utuh; '
            'jangan implementasi dari salinan ini tanpa paper asli.'},
 {'code': 'SHIP-3.7',
  'name': '7. Hambatan bulb R_B dan transom R_TR',
  'source': '[1] hlm. 254; [4]',
  'range': 'Bulb dekat permukaan; c6 untuk Fn_T < 5',
  'status_raw': 'Terbuka sebagian (definisi Fn_i, Fn_T tidak utuh di sumber terbuka)',
  'confident': False,
  'formula_text': 'R_B=0,11*exp(-3*P_B^-2)*Fn_i^3*A_BT^1,5*rho*g/(1+Fn_i^2); '
                  'R_TR=0,5*rho*V^2*A_T*c6',
  'impl': 'bulb_transom_resistance',
  'reason': None},
 {'code': 'SHIP-3.8',
  'name': '8. Correlation allowance R_A / C_A',
  'source': '[1] hlm. 254–255; [4]',
  'range': 'Kekasaran lambung 150 µm acuan',
  'status_raw': 'Terbuka',
  'confident': False,
  'formula_text': 'R_A=0,5*rho*V^2*S*C_A; C_A korelasi Holtrop-Mennen',
  'impl': 'correlation_allowance',
  'reason': None},
 {'code': 'SHIP-3.9',
  'name': '9. Daya efektif P_E, delivered P_D, shaft P_S, η_D',
  'source': '[3][4]; [2] hlm. 8–9 (§2.4.3)',
  'range': 'Air tenang, kondisi trial ideal',
  'status_raw': 'Terbuka',
  'confident': False,
  'formula_text': 'P_E=R_T*V; eta_D=eta_H*eta_R*eta_O; P_D=P_E/eta_D; P_S=P_D/eta_S',
  'impl': 'powering',
  'reason': None},
 {'code': 'SHIP-3.10',
  'name': '10. Wake fraction w dan kecepatan advance V_A',
  'source': '[5] rumus 01; [2] hlm. 4 (§2.3); [1] hlm. 255',
  'range': 'Konvensi Taylor; regresi HM lambung konvensional',
  'status_raw': 'Definisi terbuka; regresi w single-screw HM tidak tersedia terbuka utuh',
  'confident': False,
  'formula_text': 'w=(V-V_A)/V; V_A=V*(1-w) (konvensi Taylor)',
  'impl': 'wake_fraction',
  'reason': None},
 {'code': 'SHIP-3.11',
  'name': '11. Thrust deduction t dan thrust perlu T',
  'source': '[5] rumus 02; [1] hlm. 255; [2] hlm. 4–5',
  'range': 'Konvensi t = (T−R)/T',
  'status_raw': 'Terbuka; dua varian regresi berbeda antar-sumber (lihat subbab)',
  'confident': False,
  'formula_text': 't=(T-R_T)/T; T=R_T/(1-t)',
  'impl': 'thrust_deduction',
  'reason': None},
 {'code': 'SHIP-3.12',
  'name': '12. Propeller: J, K_T, K_Q, η_0, thrust, torque',
  'source': '[6] hlm. 2 (§2.1–2.2); [2] hlm. 4, 8',
  'range': 'Open water; n dalam putaran/detik',
  'status_raw': 'Terbuka',
  'confident': False,
  'formula_text': 'J=V_A/(nD); K_T=T/(rho*n^2*D^4); K_Q=Q/(rho*n^2*D^5); eta_0=J*K_T/(2pi*K_Q)',
  'impl': 'propeller_coefficients',
  'reason': None},
 {'code': 'SHIP-3.13',
  'name': '13. Efisiensi lambung η_H dan relative-rotative η_R',
  'source': '[5] rumus 03–04; [3][4]; [1] hlm. 255',
  'range': 'η_H dapat > 1 (single screw); η_R regresi HM single/twin screw',
  'status_raw': 'Terbuka',
  'confident': False,
  'formula_text': 'eta_H=(1-t)/(1-w); eta_R regresi Holtrop-Mennen',
  'impl': 'hull_propeller_efficiencies',
  'reason': None},
 {'code': 'SHIP-4.1',
  'name': '1. Laju penetrasi Faraday CR = 3,27×10⁻³·i_corr·EW/ρ',
  'source': 'ASTM G102-23 §4.7 Pers. (5) via pratinjau terbuka [S2]; Engineer Underground [S3]; '
            'ASPER [S4]',
  'range': 'Korosi seragam, i_corr terukur/diasumsikan',
  'status_raw': 'yakin (rumus); i_corr lapangan tidak yakin',
  'confident': False,
  'formula_text': 'CR=3,27e-3*i_corr*EW/rho [mm/tahun]',
  'impl': 'corrosion_rate_faraday',
  'reason': None},
 {'code': 'SHIP-4.2',
  'name': '2. Deret galvanik + rasio luas i_gal = i_lim·(A_c/A_a)',
  'source': 'ASPER, tabel potensial vs SCE [S4]; Engineer Underground [S3]',
  'range': 'Air laut tenang teraerasi, pasangan logam basah',
  'status_raw': 'yakin kualitatif; angka i_lim tidak yakin (batas atas)',
  'confident': False,
  'formula_text': 'i_gal=i_lim*(A_c/A_a)',
  'impl': 'galvanic_current_density',
  'reason': None},
 {'code': 'SHIP-4.3',
  'name': '3. Kebutuhan arus I_c = A·i_c·f_c (awal/rata-rata/akhir) + f_c = a + b·t',
  'source': 'Ringkasan DNV-RP-B401 (2021) di Engineering Bible [S5], Zenta [S6]',
  'range': 'Baja terendam air laut terbuka, aliran rata-rata',
  'status_raw': 'rumus yakin; tabel i_c lengkap tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'I_c=A*i_c*f_c; f_c=a+b*t (dibatasi <=1)',
  'impl': 'cathodic_current_demand',
  'reason': None},
 {'code': 'SHIP-4.4',
  'name': '4. Massa anoda M = I_cm·t_f·8760/(u·ε)',
  'source': '[S5][S6][S7]',
  'range': 'Anoda Al-Zn-In / Zn di air laut ≤ ±30 °C (nilai desain)',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'M=I_cm*t_f*8760/(u*epsilon)',
  'impl': 'anode_mass_required',
  'reason': None},
 {'code': 'SHIP-4.5',
  'name': '5. Jumlah & umur anoda N, t_life = N·m·u·ε/(I_cm·8760)',
  'source': '[S5][S6]',
  'range': 'Sama dengan no. 4',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'N=I_cf/I_af; t_life=N*m*u*epsilon/(I_cm*8760)',
  'impl': 'anode_count_and_life',
  'reason': None},
 {'code': 'SHIP-4.6',
  'name': '6. Keluaran anoda I_a = (E_c−E_a)/R_a + resistansi Dwight dkk.',
  'source': '[S5][S6] (dirujuk ke Tabel 8-7 RP-B401)',
  'range': 'Anoda stand-off/flush/bracelet di air laut',
  'status_raw': 'yakin rumus; cek akhir umur indikatif',
  'confident': False,
  'formula_text': 'I_a=(E_c-E_a)/R_a; R_a Dwight dkk.',
  'impl': 'anode_current_output',
  'reason': None},
 {'code': 'SHIP-4.7',
  'name': '7. Kriteria potensial −0,80 V vs Ag/AgCl; batas overproteksi ≈ −1,10 V',
  'source': '[S5][S6]; ringkasan sekunder lain [S8]',
  'range': 'Baja karbon di air laut teraerasi',
  'status_raw': '−0,80 yakin; −0,90 anaerob & −1,10 tidak yakin (sekunder)',
  'confident': False,
  'formula_text': 'E<=-0,80 V vs Ag/AgCl',
  'impl': 'protection_potential_check',
  'reason': None},
 {'code': 'SHIP-4.8',
  'name': '8. Kapasitas teoretis ε = n·F/(M·3600)',
  'source': 'Turunan Faraday; nilai teoretis Zn 820, Al 2.980 Ah/kg di [S7]',
  'range': 'Logam murni, efisiensi 100%',
  'status_raw': 'yakin sebagai batas atas',
  'confident': False,
  'formula_text': 'epsilon=n*F/(M*3600) [Ah/kg]',
  'impl': 'theoretical_anode_capacity',
  'reason': None},
 {'code': 'SHIP-4.9',
  'name': '9. Resistivitas air laut ρ ≈ 0,20–0,30 Ω·m',
  'source': '[S5]; tabel salinitas–suhu [S9]',
  'range': 'Salinitas ±30–35 ‰, suhu tropis–temperate',
  'status_raw': 'yakin orde; nilai proyek harus diukur',
  'confident': False,
  'formula_text': None,
  'impl': 'seawater_resistivity_range',
  'reason': None},
 {'code': 'SHIP-4.10',
  'name': '10. ICCP: arus sama dengan no. 3, anoda MMO-Ti, batas CD & umur ∝ 1/I',
  'source': 'AMPP Materials Performance [S10]; blog pabrikan [S11]',
  'range': 'Struktur besar/lambung, ada daya DC',
  'status_raw': 'prinsip yakin; densitas lambung tidak yakin',
  'confident': False,
  'formula_text': 'I=A*i_c*f_c (sama bentuk no. 3)',
  'impl': 'iccp_current',
  'reason': None})



def _not_checked_reason(entry):
    """Reason not_checked; entri belum yakin selalu diawali frasa perintah."""
    reason = entry["reason"] or "rumus belum terverifikasi"
    if not entry["confident"] and "rumus belum terverifikasi" not in reason:
        reason = "rumus belum terverifikasi — " + reason
    return reason

def evaluate(entry_name, **kwargs):
    """Evaluasi entri berdasarkan code (mis. 'SHIP-1.1') atau name persis.

    Entri tanpa implementasi -> {"status": "not_checked", ...}.
    Entri terimplementasi -> {"status": "ok", "value": hasil fungsi}.
    """
    for entry in ENTRIES:
        if entry_name in (entry["code"], entry["name"]):
            if entry["impl"] is None or not entry["confident"]:
                return {
                    "status": "not_checked",
                    "code": entry["code"],
                    "name": entry["name"],
                    "reason": _not_checked_reason(entry),
                }
            return {
                "status": "ok",
                "code": entry["code"],
                "name": entry["name"],
                "value": globals()[entry["impl"]](**kwargs),
            }
    raise KeyError(f"entri tidak dikenal: {entry_name!r}")


# ----------------------------------------------------------------- SHIP-1
# Hidrostatika & stabilitas utuh

def displacement(rho, c_b=None, length=None, breadth=None, draught=None,
                 volume=None):
    """Displacement Delta=rho*nabla; nabla=C_B*L*B*T bila volume tak diberi.

    rho [t/m3] -> Delta [t]; rho [kg/m3] -> [kg]. L/B/T [m].
    """
    if volume is None:
        volume = c_b * length * breadth * draught
    return {"nabla_m3": volume, "Delta": rho * volume}


def metacentric_height(i_t, volume, k_b, k_g):
    """BM=I_T/nabla; KM=KB+BM; GM=KM-KG [m]. Sudut oleng kecil."""
    bm = i_t / volume
    km = k_b + bm
    return {"BM_m": bm, "KM_m": km, "GM_m": km - k_g}


def kg_from_weights(weights, heights):
    """KG=sum(w_i*kg_i)/sum(w_i) [m]; weights/heights daftar sejajar."""
    total = sum(weights)
    return {"Delta": total,
            "KG_m": sum(w * h for w, h in zip(weights, heights)) / total}


def kg_after_weight_change(delta, k_g, w, h):
    """KG'=(Delta*KG+w*h)/(Delta+w) penambahan berat w di ketinggian h.
    Pengurangan: w negatif. Satuan massa konsisten.
    """
    return (delta * k_g + w * h) / (delta + w)


def gz_small_angle(g_m, phi_deg, delta=None, g=9.81):
    """GZ=GM*sin(phi) [m], phi kecil (kira-kira <=10-15 derajat).
    Bila delta [t] diberi: momen penegak=Delta*g*GZ [kN*m].
    """
    gz = g_m * math.sin(math.radians(phi_deg))
    out = {"GZ_m": gz}
    if delta is not None:
        out["righting_moment_kNm"] = delta * g * gz
    return out


def gz_wall_sided(g_m, b_m, phi_deg):
    """GZ wall-sided=sin(phi)*(GM+0,5*BM*tan^2(phi)) [m]; sudut loll bila
    GM<0: phi_L=arctan(sqrt(-2*GM/BM)) [derajat], bila ada.
    """
    phi = math.radians(phi_deg)
    out = {"GZ_m": math.sin(phi) * (g_m + 0.5 * b_m * math.tan(phi) ** 2)}
    if g_m < 0 and b_m > 0:
        out["angle_of_loll_deg"] = math.degrees(
            math.atan(math.sqrt(-2 * g_m / b_m)))
    return out


def gz_from_kn(k_n, k_g_fluid, phi_deg):
    """GZ(phi)=KN(phi)-KG_fluid*sin(phi) [m] (cross curves).

    KN dari hidrostatika kapal pada displacement & trim yang sama
    (tabel KN kapal nyata tidak tersedia terbuka) -- input.
    """
    return k_n - k_g_fluid * math.sin(math.radians(phi_deg))


def free_surface_correction(tanks, delta):
    """Koreksi permukaan bebas FSC=sum(FSM)/Delta [m].

    tanks: [(rho_l [t/m3], l [m], b [m])] tangki slack permukaan persegi
    panjang: i=l*b^3/12, FSM=rho_l*i [t*m]. delta [t].
    GM_fluid=GM_solid-FSC; KG_fluid=KG_solid+FSC.
    """
    fsm = [rho_l * (l * b ** 3 / 12) for rho_l, l, b in tanks]
    return {"FSM_t_m": fsm, "FSC_m": sum(fsm) / delta}


def imo_intact_stability_check(area_0_30, area_0_40, area_30_40, gz_at_30plus,
                               phi_gz_max_deg, gm0):
    """Kriteria umum IMO IS Code Part A §2.2 (ambang terlihat di riset).

    Area GZ [m*rad] (integral terhadap radian), GZ [m], sudut [derajat],
    GM0 [m] -- semua terkoreksi permukaan bebas, per kondisi muat.
    Area 0-40 / 30-40 sampai sudut downflooding bila <40 derajat
    (pemanggil yang memotong integrasinya).
    """
    checks = {
        "area_0_30>=0.055": area_0_30 >= 0.055,
        "area_0_40>=0.09": area_0_40 >= 0.09,
        "area_30_40>=0.03": area_30_40 >= 0.03,
        "GZ>=0.20_at_>=30deg": gz_at_30plus >= 0.20,
        "phi_GZmax>=25deg": phi_gz_max_deg >= 25,
        "GM0>=0.15": gm0 >= 0.15,
    }
    checks["all_ok"] = all(checks.values())
    return checks


def imo_weather_criterion(area_a, area_b, a_windage=None, z=None,
                          delta=None, p=504.0, g=9.81, l_w1=None,
                          phi0_deg=None, deck_edge_immersion_deg=None,
                          k=None, x1=None, x2=None, r=None, s=None):
    """Weather criterion IMO IS Code Part A §2.3: area b>=area a.

    l_w1=P*A*Z/(1000*g*Delta) [m] (P=504 Pa nilai Code, A [m2], Z [m],
    Delta [t]) atau beri l_w1 langsung; l_w2=1,5*l_w1.
    phi1=109*k*X1*X2*sqrt(r*s) [derajat] bila parameter diberi --
    tabel X2/k/s lengkap tidak tersedia terbuka di riset, jadi input.
    Batas phi0<=min(16 derajat, 80% sudut terendam tepi dek).
    """
    if l_w1 is None:
        l_w1 = p * a_windage * z / (1000 * g * delta)
    out = {"l_w1_m": l_w1, "l_w2_m": 1.5 * l_w1,
           "area_b>=area_a": area_b >= area_a}
    if None not in (k, x1, x2, r, s):
        out["phi1_deg"] = 109 * k * x1 * x2 * math.sqrt(r * s)
    if phi0_deg is not None:
        limit = 16.0
        if deck_edge_immersion_deg is not None:
            limit = min(limit, 0.8 * deck_edge_immersion_deg)
        out["phi0_limit_deg"] = limit
        out["phi0_ok"] = phi0_deg <= limit
    return out


# ----------------------------------------------------------------- SHIP-2
# Kekuatan memanjang hull girder

def still_water_shear_moment(x, net_load):
    """SWBM & gaya geser air tenang dari integrasi kurva beban (trapesium).

    x: posisi [m] menaik; net_load: b(x)-w(x) gaya apung-berat per satuan
    panjang [kN/m]. Q(x)=integral net_load; M(x)=integral Q.
    Mengembalikan dict daftar Q [kN], M [kN*m] di tiap x.
    """
    if len(x) != len(net_load) or len(x) < 2:
        raise ValueError("x dan net_load harus sejajar, minimal 2 titik")
    q = [0.0]
    for i in range(1, len(x)):
        q.append(q[-1] + 0.5 * (net_load[i - 1] + net_load[i])
                 * (x[i] - x[i - 1]))
    m = [0.0]
    for i in range(1, len(x)):
        m.append(m[-1] + 0.5 * (q[i - 1] + q[i]) * (x[i] - x[i - 1]))
    return {"Q_kN": q, "M_kNm": m}


def total_design_moment(m_sw, m_wv, sigma_perm=None, z_actual=None):
    """Momen desain total M=M_sw+M_wv; SWBM diizinkan
    M_sw,perm=sigma_perm*Z_actual*1e3-M_wv [kN*m] bila data diberi
    (sigma_perm [MPa], Z [m3]; nilai batas sigma mengikuti aturan kelas
    -- input, tidak ditanam karena belum terverifikasi di riset).
    Tanda hog/sag konsisten di penampang yang sama.
    """
    out = {"M_total_kNm": m_sw + m_wv}
    if sigma_perm is not None and z_actual is not None:
        out["M_sw_perm_kNm"] = sigma_perm * z_actual * 1e3 - m_wv
    return out


def hull_girder_section(elements, z_deck, moment=None):
    """Sumbu netral & modulus penampang tengah kapal (mekanika penampang).

    elements: [(A_i [m2], z_i [m] dari lunas, I_own_i [m4])] material
    longitudinal kontinu, setengah penampang (faktor 2 di rumus riset).
    z_NA=sum(A_i z_i)/sum(A_i); I_NA=2*[sum(A_i z_i^2+I_own)-z_NA^2 sum(A_i)];
    Z_D=I_NA/(z_D-z_NA); Z_B=I_NA/z_NA. Bila moment [kN*m] diberi:
    sigma=M/Z*1e-3 [MPa].
    """
    a_tot = sum(a for a, _, _ in elements)
    z_na = sum(a * z for a, z, _ in elements) / a_tot
    i_na = 2 * (sum(a * z ** 2 + i_own for a, z, i_own in elements)
                - z_na ** 2 * a_tot)
    out = {"z_NA_m": z_na, "I_NA_m4": i_na,
           "Z_deck_m3": i_na / (z_deck - z_na), "Z_keel_m3": i_na / z_na}
    if moment is not None:
        out["sigma_deck_MPa"] = moment / out["Z_deck_m3"] * 1e-3
        out["sigma_keel_MPa"] = moment / out["Z_keel_m3"] * 1e-3
    return out


def hull_girder_shear_stress(q, s_first_moment, i_na, t, tau_limit=None):
    """Tegangan geser hull girder tau=Q*S/(I_NA*t).

    Q [kN], S [m3], I [m4], t [m] -> tau [MPa] (kN/m2 dibagi 1000).
    Batas izin (mis. 110/k menurut sumber sekunder, tidak yakin di riset)
    hanya dicek bila tau_limit diberi sebagai input.
    """
    tau = q * s_first_moment / (i_na * t) / 1000
    out = {"tau_MPa": tau}
    if tau_limit is not None:
        out["ok"] = tau <= tau_limit
    return out


# ----------------------------------------------------------------- SHIP-3
# Hambatan & propulsi (Holtrop-Mennen / ITTC)

def froude_reynolds(v, length, nu, g=9.807):
    """Fn=V/sqrt(g*L); Rn=V*L/nu. V [m/s], L panjang garis air [m],
    nu viskositas kinematik [m2/s] (input; contoh riset 1,18831e-6
    air laut 15 C).
    """
    return {"Fn": v / math.sqrt(g * length), "Rn": v * length / nu}


def total_resistance(r_f, one_plus_k1, r_app, r_w, r_b, r_tr, r_a):
    """R_T=R_F(1+k1)+R_APP+R_W+R_B+R_TR+R_A (komponen input, satuan sama)."""
    return r_f * one_plus_k1 + r_app + r_w + r_b + r_tr + r_a


def frictional_resistance(rho, v, s_wetted, rn):
    """Gesekan ITTC-1957: C_F=0,075/(log10(Rn)-2)^2; R_F=0,5*rho*V^2*S*C_F.
    rho [kg/m3], V [m/s], S [m2] -> R_F [N].
    """
    c_f = 0.075 / (math.log10(rn) - 2) ** 2
    return {"C_F": c_f, "R_F_N": 0.5 * rho * v ** 2 * s_wetted * c_f}


def wetted_surface_approx(length, draught, breadth, c_m, c_b, c_wp, a_bt=0.0):
    """Luas basah pendekatan Holtrop-Mennen bila lines plan tidak ada [m2]:
    S=L(2T+B)*sqrt(C_M)*(0,453+0,4425C_B-0,2862C_M-0,003467B/T+0,3696C_WP)
    +2,38*A_BT/C_B.
    """
    return (length * (2 * draught + breadth) * math.sqrt(c_m)
            * (0.453 + 0.4425 * c_b - 0.2862 * c_m
               - 0.003467 * breadth / draught + 0.3696 * c_wp)
            + 2.38 * a_bt / c_b)


def form_factor_1984(length, breadth, draught, c_p, lcb_percent, volume,
                     c_stern):
    """Faktor bentuk (1+k1) varian Holtrop 1984 + panjang run L_R.

    L_R=L*(1-C_P+0,06*C_P*lcb/(4*C_P-1)), lcb dalam % L_WL dari tengah
    kapal (positif ke depan). c14=1+0,011*C_stern (C_stern input; tabel
    bentuk buritan tidak tersedia terbuka utuh).
    Varian 1982 tidak diimplementasi: definisi c12 tidak tampil utuh.
    """
    l_r = length * (1 - c_p + 0.06 * c_p * lcb_percent / (4 * c_p - 1))
    c14 = 1 + 0.011 * c_stern
    one_plus_k1 = (0.93 + 0.487118 * c14 * (breadth / length) ** 1.06806
                   * (draught / length) ** 0.46106
                   * (length / l_r) ** 0.121563
                   * (length ** 3 / volume) ** 0.36486
                   * (1 - c_p) ** -0.604247)
    return {"L_R_m": l_r, "c14": c14, "one_plus_k1": one_plus_k1}


def appendage_resistance(rho, v, s_app, one_plus_k2, c_f,
                         bow_thruster_d=None, c_bto=None):
    """R_APP=0,5*rho*V^2*S_APP*(1+k2)*C_F [N]; suku bow-thruster
    +rho*V^2*pi*d^2*C_BTO bila diberi ((1+k2)/C_BTO input dari tabel).
    """
    r_app = 0.5 * rho * v ** 2 * s_app * one_plus_k2 * c_f
    if bow_thruster_d is not None and c_bto is not None:
        r_app += rho * v ** 2 * math.pi * bow_thruster_d ** 2 * c_bto
    return r_app


def bulb_transom_resistance(rho, g, a_bt, t_f, h_b, fn_i,
                            v=None, a_t=None, fn_t=None):
    """Hambatan bulb R_B dan transom R_TR Holtrop-Mennen [N].

    P_B=0,56*sqrt(A_BT)/(T_F-1,5*h_B);
    R_B=0,11*exp(-3*P_B^-2)*Fn_i^3*A_BT^1,5*rho*g/(1+Fn_i^2).
    R_TR=0,5*rho*V^2*A_T*c6, c6=0,2*(1-0,2*Fn_T) untuk Fn_T<5, else 0.
    Definisi persis Fn_i/Fn_T tidak tampil utuh di sumber terbuka riset
    -- keduanya input, jangan dihitung dari tebakan.
    """
    if a_bt > 0:
        p_b = 0.56 * math.sqrt(a_bt) / (t_f - 1.5 * h_b)
        r_b = (0.11 * math.exp(-3 * p_b ** -2) * fn_i ** 3
               * a_bt ** 1.5 * rho * g / (1 + fn_i ** 2))
    else:
        p_b, r_b = None, 0.0
    out = {"P_B": p_b, "R_B_N": r_b}
    if None not in (v, a_t, fn_t):
        c6 = 0.2 * (1 - 0.2 * fn_t) if fn_t < 5 else 0.0
        out["c6"] = c6
        out["R_TR_N"] = 0.5 * rho * v ** 2 * a_t * c6
    return out


def correlation_allowance(rho, v, s_wetted, length, c_b, c2, t_f):
    """Correlation allowance R_A=0,5*rho*V^2*S*C_A [N];
    C_A=0,006*(L+100)^-0,16-0,00205+0,003*sqrt(L/7,5)*C_B^4*c2*(0,04-c4),
    c4=min(T_F/L, 0,04). L [m]. c2 koefisien gelombang (input; definisi
    c3 pembentuknya tidak tersedia terbuka utuh di riset).
    Suku kekasaran tambahan tidak diimplementasi (satuan k_s tidak yakin).
    """
    c4 = min(t_f / length, 0.04)
    c_a = (0.006 * (length + 100) ** -0.16 - 0.00205
           + 0.003 * math.sqrt(length / 7.5) * c_b ** 4 * c2 * (0.04 - c4))
    return {"C_A": c_a, "R_A_N": 0.5 * rho * v ** 2 * s_wetted * c_a}


def powering(r_t, v, eta_h=None, eta_r=None, eta_o=None, eta_d=None,
             eta_s=0.99):
    """Daya: P_E=R_T*V; eta_D=eta_H*eta_R*eta_O; P_D=P_E/eta_D; P_S=P_D/eta_S.

    R_T [N], V [m/s] -> daya [W]. eta_S default 0,99 dari contoh riset
    (input). Margin laut/mesin di luar fungsi ini.
    """
    p_e = r_t * v
    if eta_d is None:
        eta_d = eta_h * eta_r * eta_o
    p_d = p_e / eta_d
    return {"P_E_W": p_e, "eta_D": eta_d, "P_D_W": p_d,
            "P_S_W": p_d / eta_s}


def wake_fraction(v, v_a=None, w=None):
    """Wake fraction konvensi Taylor w=(V-V_A)/V; V_A=V*(1-w) [m/s].
    Beri v_a atau w. Regresi HM w single-screw tidak tersedia terbuka
    utuh di riset -- tidak diimplementasi.
    """
    if w is None:
        w = (v - v_a) / v
    return {"w": w, "V_A_m_s": v * (1 - w)}


def thrust_deduction(r_t=None, thrust=None, t=None):
    """Thrust deduction t=(T-R_T)/T=1-R_T/T; thrust perlu T=R_T/(1-t).
    Beri dua dari (r_t, thrust, t). Satuan gaya konsisten.
    Regresi HM t tidak diimplementasi (C_P1/c10 tidak tampil utuh).
    """
    if t is None:
        t = 1 - r_t / thrust
    if thrust is None:
        thrust = r_t / (1 - t)
    if r_t is None:
        r_t = thrust * (1 - t)
    return {"t": t, "T": thrust, "R_T": r_t}


def propeller_coefficients(rho, n_rps, diameter, v_a=None, k_t=None,
                           k_q=None, thrust=None, torque=None):
    """Propeller open water: J=V_A/(nD); T=K_T*rho*n^2*D^4 [N];
    Q=K_Q*rho*n^2*D^5 [N*m]; eta_0=J*K_T/(2pi*K_Q); P_D=2pi*n*Q [W].
    n dalam putaran/detik. K_T/K_Q dari kurva seri propeller (input;
    tabel/polinomial tidak tersedia terbuka di riset), atau turunkan
    dari thrust/torque terukur.
    """
    out = {}
    if k_t is None and thrust is not None:
        k_t = thrust / (rho * n_rps ** 2 * diameter ** 4)
    if k_q is None and torque is not None:
        k_q = torque / (rho * n_rps ** 2 * diameter ** 5)
    if v_a is not None:
        out["J"] = v_a / (n_rps * diameter)
    if k_t is not None:
        out["K_T"] = k_t
        out["T_N"] = k_t * rho * n_rps ** 2 * diameter ** 4
    if k_q is not None:
        out["K_Q"] = k_q
        out["Q_Nm"] = k_q * rho * n_rps ** 2 * diameter ** 5
        out["P_D_W"] = 2 * math.pi * n_rps * out["Q_Nm"]
    if "J" in out and k_t is not None and k_q is not None:
        out["eta_0"] = out["J"] * k_t / (2 * math.pi * k_q)
    return out


def hull_propeller_efficiencies(t, w, a_e_a0=None, c_p=None,
                                lcb_percent=None, p_d_ratio=None,
                                twin_screw=False):
    """eta_H=(1-t)/(1-w); eta_R regresi Holtrop-Mennen:
    single: 0,9922-0,05908*A_E/A_0+0,07424*(C_P-0,0225*lcb);
    twin (tentatif): 0,9737+0,111*(C_P-0,0225*lcb)-0,06325*P/D.
    lcb dalam persen. eta_R hanya bila parameter regresinya diberi.
    """
    out = {"eta_H": (1 - t) / (1 - w)}
    if twin_screw:
        if None not in (c_p, lcb_percent, p_d_ratio):
            out["eta_R"] = (0.9737 + 0.111 * (c_p - 0.0225 * lcb_percent)
                            - 0.06325 * p_d_ratio)
    elif None not in (a_e_a0, c_p, lcb_percent):
        out["eta_R"] = (0.9922 - 0.05908 * a_e_a0
                        + 0.07424 * (c_p - 0.0225 * lcb_percent))
    return out


# ----------------------------------------------------------------- SHIP-4
# Korosi & proteksi katodik

def corrosion_rate_faraday(i_corr, equivalent_weight, density):
    """Laju penetrasi CR=3,27e-3*i_corr*EW/rho [mm/tahun] (ASTM G102).
    i_corr [uA/cm2], EW [g/ekivalen], rho [g/cm3]. Korosi seragam;
    i_corr lapangan harus terukur/diasumsikan eksplisit (input).
    """
    return 3.27e-3 * i_corr * equivalent_weight / density


def galvanic_current_density(i_lim, a_cathode, a_anode):
    """Rasio luas galvanik i_gal=i_lim*(A_c/A_a) [satuan mengikuti i_lim].
    i_lim angka lapangan tidak yakin di riset (batas atas) -- input.
    """
    return i_lim * (a_cathode / a_anode)


def cathodic_current_demand(area, i_ci, i_cm, i_cf, a=None, b=None,
                            t_f=None):
    """Kebutuhan arus proteksi katodik I_c=A*i_c*f_c [A] awal/rata-rata/akhir.

    f_ci=a; f_cm=a+b*t_f/2; f_cf=a+b*t_f (dibatasi <=1). Beri a/b/t_f,
    atau f=1 (baja telanjang) bila ketiganya None.
    Densitas arus i_c dari tabel DNV-RP-B401 (tidak tersedia terbuka
    lengkap di riset) -- input [A/m2], area [m2].
    """
    if a is None:
        f_ci = f_cm = f_cf = 1.0
    else:
        f_ci = min(a, 1.0)
        f_cm = min(a + b * t_f / 2, 1.0)
        f_cf = min(a + b * t_f, 1.0)
    return {"f_ci": f_ci, "f_cm": f_cm, "f_cf": f_cf,
            "I_ci_A": area * i_ci * f_ci,
            "I_cm_A": area * i_cm * f_cm,
            "I_cf_A": area * i_cf * f_cf}


def anode_mass_required(i_cm, t_f, utilisation, capacity):
    """Massa anoda perlu M=I_cm*t_f*8760/(u*epsilon) [kg].
    I_cm [A], t_f [tahun], epsilon kapasitas praktis [Ah/kg] (input
    desain anoda), u faktor utilisasi.
    """
    return i_cm * t_f * 8760 / (utilisation * capacity)


def anode_count_and_life(i_cm=None, i_cf=None, i_a_final=None, n=None,
                         m_each=None, utilisation=None, capacity=None):
    """Jumlah & umur anoda: N=I_cf/I_af (akhir umur menentukan);
    t_life=N*m*u*epsilon/(I_cm*8760) [tahun]. Beri subset yang relevan.
    """
    out = {}
    if i_cf is not None and i_a_final is not None:
        out["N_required"] = i_cf / i_a_final
        out["N_rounded_up"] = math.ceil(out["N_required"])
    if None not in (n, m_each, utilisation, capacity, i_cm):
        out["t_life_years"] = (n * m_each * utilisation * capacity
                               / (i_cm * 8760))
    if not out:
        raise ValueError("beri i_cf/i_a_final dan/atau n/m_each/u/epsilon/i_cm")
    return out


def anode_current_output(e_c, e_a, r_a=None, rho=None, length=None,
                         radius=None, shape="stand_off_long",
                         s_flush=None, a_exposed=None):
    """Keluaran anoda I_a=(E_c-E_a)/R_a [A] + resistansi Dwight dkk. [ohm].

    shape: 'stand_off_long' (L>=4r): R=rho/(2piL)[ln(4L/r)-1];
    'stand_off_short': bentuk Dwight pendek;
    'flush_long': R=rho/(2S), S=(panjang+lebar)/2;
    'flush_short': R=0,315*rho/sqrt(A_terekspos).
    rho resistivitas air laut [ohm*m] (input terukur proyek).
    """
    if r_a is None:
        if shape == "stand_off_long":
            r_a = rho / (2 * math.pi * length) * (math.log(4 * length / radius) - 1)
        elif shape == "stand_off_short":
            x = radius / (2 * length)
            r_a = (rho / (2 * math.pi * length)
                   * (math.log((2 * length / radius) * (1 + math.sqrt(1 + x ** 2)))
                      + x - math.sqrt(1 + x ** 2)))
        elif shape == "flush_long":
            r_a = rho / (2 * s_flush)
        elif shape == "flush_short":
            r_a = 0.315 * rho / math.sqrt(a_exposed)
        else:
            raise ValueError(f"shape tidak dikenal: {shape!r}")
    return {"R_a_ohm": r_a, "I_a_A": (e_c - e_a) / r_a}


def protection_potential_check(e_measured, e_criterion=-0.80,
                               e_overprotection=None):
    """Kriteria potensial proteksi baja karbon air laut teraerasi:
    E<=-0,80 V vs Ag/AgCl (yakin di riset). Batas overproteksi sekitar
    -1,10 V statusnya tidak yakin (sekunder) -- hanya dicek bila
    e_overprotection diberi eksplisit sebagai input.
    """
    out = {"protected": e_measured <= e_criterion}
    if e_overprotection is not None:
        out["overprotected"] = e_measured < e_overprotection
    return out


def theoretical_anode_capacity(n_electrons, molar_mass_kg_mol,
                               faraday=96485.0):
    """Kapasitas teoretis epsilon=n*F/(M*3600) [Ah/kg], efisiensi 100%
    (batas atas; kapasitas desain praktis lebih rendah, input terpisah).
    """
    return n_electrons * faraday / (molar_mass_kg_mol * 3600)


def seawater_resistivity_range():
    """Rentang orde resistivitas air laut dari riset: 0,20-0,30 ohm*m
    (salinitas +-30-35 permil). Nilai proyek harus diukur -- rentang ini
    bukan pengganti pengukuran.
    """
    return {"rho_min_ohm_m": 0.20, "rho_max_ohm_m": 0.30,
            "note": "orde saja; nilai proyek harus diukur"}


def iccp_current(area, i_c, f_c=1.0, anode_area=None, cd_limit=None):
    """ICCP: arus kebutuhan sama bentuknya I=A*i_c*f_c [A].

    Densitas arus lambung ICCP tidak yakin di riset -- i_c input.
    Bila anode_area & cd_limit diberi: cek densitas arus anoda
    I/A_anoda<=cd_limit (batas MMO-Ti dari data pabrikan/proyek, input).
    Umur anoda ICCP sebanding 1/I pada massa/kapasitas tetap.
    """
    current = area * i_c * f_c
    out = {"I_A": current}
    if anode_area is not None:
        out["anode_current_density_A_m2"] = current / anode_area
        if cd_limit is not None:
            out["cd_ok"] = out["anode_current_density_A_m2"] <= cd_limit
    return out
