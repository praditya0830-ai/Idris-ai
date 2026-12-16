"""Modul mandiri rumus CIVIL dari riset IDRIS (CIVIL-1..CIVIL-5).

Sumber: file riset riset-muse-CIVIL-*.md
(tabel ringkasan awal tiap file; satu baris = satu entri ENTRIES).

Prinsip:
- Fungsi murni deterministik, hanya `math`. Tanpa I/O, tanpa state.
- Nilai National Annex (NA) / NDP / tabel berbayar / tidak yakin TIDAK
  dikarang: parameter semacam itu menjadi input fungsi bila rumusnya
  eksplisit, atau entri ber-impl None dengan reason (not_checked).
- `confident` True hanya bila status_raw persis "yakin".
- Satuan mengikuti catatan tiap fungsi; umumnya SI (kN, m, MPa=N/mm2).
- Hasil hitungan hanya "relevan dengan klausul X", bukan pernyataan
  desain memenuhi Eurocode. NA negara lokasi dapat mengubah nilai.
"""

import math

# Satu baris tabel ringkasan riset = satu entri; status_raw persis dari file.
ENTRIES = ({'code': 'CIVIL-1.1',
  'name': 'Verifikasi ULS `E_d ≤ R_d`; EQU `E_d,dst ≤ E_d,stb`; SLS `E_d ≤ C_d`',
  'source': 'Materi workshop JRC EN 1990 §6; ringkasan terbuka',
  'range': 'Semua verifikasi limit state',
  'status_raw': 'Terlihat di sumber terbuka',
  'confident': False,
  'formula_text': 'E_d <= R_d (ULS); E_d,dst <= E_d,stb (EQU); E_d <= C_d (SLS); U = E_d/R_d',
  'impl': 'limit_state_check',
  'reason': None},
 {'code': 'CIVIL-1.2',
  'name': 'Nilai desain aksi `F_d = γ_F·F_k`, material `X_d = X_k/γ_M`',
  'source': 'Ringkasan limit-state terbuka; workshop JRC',
  'range': 'Metode faktor parsial',
  'status_raw': 'Terlihat; γ_M per material tidak dibahas (di luar cakupan)',
  'confident': False,
  'formula_text': 'F_d = gamma_F*F_rep; X_d = eta*X_k/gamma_M',
  'impl': 'design_values',
  'reason': None},
 {'code': 'CIVIL-1.3',
  'name': 'Kombinasi fundamental ULS pers. 6.10',
  'source': 'JointLib; CivilAxis; CivilStrCalc (mengutip EN 1990 §6.4.3.2)',
  'range': 'Situasi persisten/transien, bangunan (Annex A1)',
  'status_raw': 'Terlihat',
  'confident': False,
  'formula_text': 'sum gamma_G*G_k + gamma_P*P + gamma_Q,1*Q_k,1 + sum gamma_Q,i*psi_0,i*Q_k,i '
                  '(6.10)',
  'impl': 'uls_combination_610',
  'reason': None},
 {'code': 'CIVIL-1.4',
  'name': 'Alternatif 6.10a/6.10b dengan ξ',
  'source': 'Sama seperti No. 3',
  'range': 'Hanya bila NA memilih jalur ini',
  'status_raw': 'Terlihat; ξ rekomendasi 0,85, UK NA 0,925',
  'confident': False,
  'formula_text': '6.10a: leading x psi_0,1; 6.10b: permanen x xi; ambil maksimum',
  'impl': 'uls_combination_610ab',
  'reason': None},
 {'code': 'CIVIL-1.5',
  'name': 'Set faktor parsial A (EQU), B (STR), C (GEO) Tabel A1.2',
  'source': 'JointLib; materi kuliah EN 1990',
  'range': 'Bangunan, situasi persisten/transien',
  'status_raw': 'Terlihat',
  'confident': False,
  'formula_text': 'Tabel A1.2(A/B/C) nilai rekomendasi gamma_G,sup/inf, gamma_Q',
  'impl': 'partial_factor_set',
  'reason': None},
 {'code': 'CIVIL-1.6',
  'name': 'Faktor kombinasi ψ0/ψ1/ψ2 Tabel A1.1',
  'source': 'Svenskt Trä *Design of timber structures* Vol. 2 (2022), Tabel 2.2; NA Finlandia '
            'terbuka',
  'range': 'Bangunan',
  'status_raw': 'Terlihat; NA dapat mengubah (mis. UK ψ0 angin 0,5)',
  'confident': False,
  'formula_text': 'nilai representatif psi_0*Q_k, psi_1*Q_k, psi_2*Q_k (Tabel A1.1 rekomendasi)',
  'impl': 'psi_factors',
  'reason': None},
 {'code': 'CIVIL-1.7',
  'name': 'Kombinasi aksidental 6.11b & seismik 6.12b',
  'source': 'JointLib; materi kuliah',
  'range': 'Situasi aksidental/seismik',
  'status_raw': 'Terlihat; nilai A_d/A_Ed tidak tersedia terbuka di sini',
  'confident': False,
  'formula_text': '6.11b: sum G_k+P+A_d+(psi_1/psi_2)Q_k,1+sum psi_2 Q_k,i; 6.12b: sum '
                  'G_k+P+A_Ed+sum psi_2 Q_k,i',
  'impl': 'accidental_seismic_combination',
  'reason': None},
 {'code': 'CIVIL-1.8',
  'name': 'Kombinasi SLS: karakteristik, frekuen, kuasi-permanen (6.14b/6.15b/6.16b)',
  'source': 'CivilAxis; CivilStrCalc; JointLib',
  'range': 'SLS bangunan',
  'status_raw': 'Terlihat; batas C_d per proyek/material tidak tersedia terbuka',
  'confident': False,
  'formula_text': '6.14b karakteristik; 6.15b frekuen; 6.16b kuasi-permanen',
  'impl': 'sls_combinations',
  'reason': None},
 {'code': 'CIVIL-1.9',
  'name': 'Umur kerja desain (design working life) & kelas konsekuensi/reliabilitas',
  'source': 'Presentasi JRC (Gulvanessian 2008, via ringkasan terbuka); artikel IOP terbuka',
  'range': 'Kategori 10–100 tahun',
  'status_raw': 'Terlihat; pilihan final NDP',
  'confident': False,
  'formula_text': None,
  'impl': 'design_working_life',
  'reason': None},
 {'code': 'CIVIL-1.10',
  'name': 'Berat sendiri dari densitas nominal Annex A EN 1991-1-1',
  'source': 'Structville (mengutip EN 1991-1-1:2002); presentasi JRC bridge; ringkasan terbuka',
  'range': 'Material konstruksi umum',
  'status_raw': 'Sebagian terlihat; tabel penuh tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'G_k = gamma_mat*V; g_k = gamma_mat*t (pelat); g_k = gamma_mat*A (balok)',
  'impl': 'self_weight',
  'reason': None},
 {'code': 'CIVIL-1.11',
  'name': 'Beban hidup (imposed) kategori A–H, q_k/Q_k Tabel 6.1/6.2',
  'source': 'Lisa.blue (rentang EN + contoh NA); CivilStrCalc; NA Denmark terbuka',
  'range': 'Lantai/balkon/tangga/atap bangunan',
  'status_raw': 'Rentang rekomendasi terlihat; nilai tunggal = pilihan NA',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': 'Nilai tunggal q_k/Q_k adalah pilihan National Annex di dalam rentang rekomendasi; '
            'tanpa NA lokasi tidak ada angka yang boleh ditanam.'},
 {'code': 'CIVIL-1.12',
  'name': 'Beban salju atap `s = μ_i·C_e·C_t·s_k` pers. 5.1',
  'source': 'JointLib; Structural Basics; ringkasan UK terbuka',
  'range': 'Situasi persisten/transien',
  'status_raw': 'Terlihat; peta s_k = NA, tidak tersedia terbuka untuk lokasi spesifik',
  'confident': False,
  'formula_text': 's = mu_i*C_e*C_t*s_k (pers. 5.1)',
  'impl': 'snow_roof_load',
  'reason': None},
 {'code': 'CIVIL-1.13',
  'name': 'Koefisien bentuk salju μ1 (Tabel 5.2), C_e (Tabel 5.1), kasus drift duopitch',
  'source': 'Sama seperti No. 12',
  'range': 'Atap mono/duopitch sederhana',
  'status_raw': 'Terlihat; bentuk atap kompleks tidak dibahas',
  'confident': False,
  'formula_text': 'mu1 = 0,8 (alpha<=30); 0,8*(60-alpha)/30 (30<alpha<60); 0 (alpha>=60)',
  'impl': 'snow_shape_mu1',
  'reason': None},
 {'code': 'CIVIL-1.14',
  'name': 'Kecepatan angin dasar & rata-rata: v_b, c_r(z), v_m(z), I_v(z)',
  'source': 'CivilAxis; JointLib; CalcBase',
  'range': 'EN 1991-1-4 §4, z_min ≤ z ≤ z_max',
  'status_raw': 'Terlihat; peta v_b,0 = NA',
  'confident': False,
  'formula_text': 'v_b=c_dir*c_season*v_b,0; k_r=0,19*(z0/0,05)^0,07; c_r=k_r*ln(z/z0); '
                  'v_m=c_r*c_o*v_b; I_v=k_I/(c_o*ln(z/z0))',
  'impl': 'wind_mean_velocity',
  'reason': None},
 {'code': 'CIVIL-1.15',
  'name': 'Tekanan kecepatan puncak q_p(z), q_b, c_e(z) pers. 4.8',
  'source': 'Sama seperti No. 14',
  'range': 'Sama seperti No. 14',
  'status_raw': 'Terlihat; UK NA memakai prosedur lain',
  'confident': False,
  'formula_text': 'q_b=0,5*rho*v_b^2; q_p=[1+7*I_v]*0,5*rho*v_m^2=c_e*q_b (pers. 4.8)',
  'impl': 'wind_peak_pressure',
  'reason': None},
 {'code': 'CIVIL-1.16',
  'name': 'Tekanan permukaan w_e, w_i, w_net; gaya F_w; konsep c_pe/c_pi',
  'source': 'CivilAxis; JointLib; ringkasan terbuka',
  'range': 'Bangunan persegi panjang, zona dinding/atap',
  'status_raw': 'Konsep + sebagian nilai zona terlihat; tabel c_pe lengkap tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'w_e=q_p*c_pe; w_i=q_p*c_pi; w_net=q_p*(c_pe-c_pi); F_w=c_s*c_d*c_f*q_p*A_ref',
  'impl': 'wind_surface_pressure',
  'reason': None},
 {'code': 'CIVIL-2.1',
  'name': '1. Klasifikasi penampang: ε = √(235/fy), batas c/t Kelas 1–3, Kelas 4 di luar batas '
          'Kelas 3',
  'source': 'SteelConstruction.info (definisi kelas, Tabel 5.2 dirujuk); CalcTree (klausul 5.5.2, '
            'contoh); ringkasan terbuka batas c/t',
  'range': 'Elemen tekan internal/outstand dan CHS pada tabel ringkas; fy dalam N/mm²; distribusi '
           'tegangan menentukan batas web',
  'status_raw': 'yakin untuk batas ringkas yang tercantum; **tidak tersedia terbuka** untuk Tabel '
                '5.2 lengkap (α, ψ, semua jenis elemen)',
  'confident': False,
  'formula_text': 'epsilon = sqrt(235/f_y); c/t <= k*epsilon (CHS d/t <= k*epsilon^2)',
  'impl': 'steel_section_class',
  'reason': None},
 {'code': 'CIVIL-2.2',
  'name': '2. Tarik: Npl,Rd = A·fy/γM0; Nu,Rd = 0,9·Anet·fu/γM2; Nt,Rd = min keduanya bila ada '
          'lubang',
  'source': 'SteelConstruction.info (konsep min. gross/net); ringkasan kalkulator terbuka (rumus '
            'eksplisit, klausul 6.2.3)',
  'range': 'Penampang tanpa lubang: gross; dengan lubang pengikat: gross dan net; sudut terhubung '
           'satu kaki perlu aturan khusus',
  'status_raw': 'yakin; nilai γM2 bergantung NA (rekomendasi 1,25; UK NA 1,10 untuk fraktur tarik '
                'penampang)',
  'confident': False,
  'formula_text': 'Npl,Rd=A*f_y/gamma_M0; Nu,Rd=0,9*Anet*f_u/gamma_M2; Nt,Rd=min',
  'impl': 'steel_tension_resistance',
  'reason': None},
 {'code': 'CIVIL-2.3',
  'name': '3. Lentur penampang: Mc,Rd = Wpl·fy/γM0 (Kelas 1–2); Wel,min·fy/γM0 (Kelas 3); Weff '
          'untuk Kelas 4',
  'source': 'SteelConstruction.info; panduan terbuka klausul 6.2.5',
  'range': 'Lentur satu sumbu utama; belum termasuk tekuk lateral-torsi, interaksi geser/aksial',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Mc,Rd=Wpl*f_y/gamma_M0 (Kelas 1-2); Wel,min (Kelas 3); Weff (Kelas 4)',
  'impl': 'steel_bending_resistance',
  'reason': None},
 {'code': 'CIVIL-2.4',
  'name': '4. Geser: Vpl,Rd = Av·(fy/√3)/γM0; Av rol I/H = A − 2b·tf + (tw+2r)·tf; ambang tekuk '
          'geser hw/tw ≤ 72ε/η',
  'source': 'SteelConstruction.info; contoh terbuka klausul 6.2.6',
  'range': 'Tanpa torsi; bila hw/tw melampaui ambang, relevan dengan EN 1993-1-5; interaksi lentur '
           'bila VEd > 0,5·Vpl,Rd',
  'status_raw': 'yakin untuk rumus di atas; η dan Av bentuk lain sebagian **tidak tersedia '
                'terbuka** secara lengkap',
  'confident': False,
  'formula_text': 'Vpl,Rd=A_v*(f_y/sqrt(3))/gamma_M0; A_v=A-2*b*t_f+(t_w+2r)*t_f',
  'impl': 'steel_shear_resistance',
  'reason': None},
 {'code': 'CIVIL-2.5',
  'name': '5. Tekuk kolom: Nb,Rd = χ·A·fy/γM1; λ̄ = √(A·fy/Ncr); Φ dan χ dari α kurva a0–d',
  'source': 'CalcTree (klausul 6.3.1, Pers. 6.47–6.50, contoh HEB 200); SteelConstruction.info (α '
            'a–d)',
  'range': 'Kelas 1–3 memakai A; Kelas 4 memakai Aeff (disebut sumber, rumusnya di luar cakupan); '
           'tekuk lentur sumbu yang ditinjau',
  'status_raw': 'yakin; Tabel 6.2 lengkap pemilihan kurva **tidak tersedia terbuka**',
  'confident': False,
  'formula_text': 'Nb,Rd=chi*A*f_y/gamma_M1; lambda_bar=sqrt(A*f_y/Ncr); '
                  'Phi=0,5[1+alpha(lambda_bar-0,2)+lambda_bar^2]; '
                  'chi=1/(Phi+sqrt(Phi^2-lambda_bar^2))<=1',
  'impl': 'steel_column_buckling',
  'reason': None},
 {'code': 'CIVIL-2.6',
  'name': '6. Tekuk lateral-torsi: Mb,Rd = χLT·Wy·fy/γM1; λ̄LT = √(Wy·fy/Mcr); Mcr dari panduan '
          'NCCI SN003',
  'source': 'Panduan terbuka klausul 6.3.2; kalkulator terbuka (Mcr tiga faktor)',
  'range': 'Balok lentur sumbu kuat, sayap tekan tidak terkekang penuh; kasus umum 6.3.2.2 vs '
           'kasus khusus rol 6.3.2.3',
  'status_raw': 'yakin untuk konsep dan kasus khusus yang tercantum; tabel C1/C2 lengkap **tidak '
                'tersedia terbuka**',
  'confident': False,
  'formula_text': 'Mb,Rd=chi_LT*W_y*f_y/gamma_M1; lambda_LT=sqrt(W_y*f_y/Mcr)',
  'impl': 'steel_ltb_resistance',
  'reason': None},
 {'code': 'CIVIL-2.7',
  'name': '7. Baut geser: Fv,Rd = αv·fub·A/γM2 per bidang geser',
  'source': 'Dokumentasi terbuka EN 1993-1-8 Tabel 3.4 (2005) / Tabel 5.9 (2024); kalkulator '
            'terbuka',
  'range': 'αv bergantung kelas baut dan apakah ulir di bidang geser; A = As bila ulir, luas gross '
           'bila batang',
  'status_raw': 'yakin; tabel As lengkap **tidak tersedia terbuka** (hanya contoh ukuran yang '
                'terlihat)',
  'confident': False,
  'formula_text': 'Fv,Rd=alpha_v*f_ub*A/gamma_M2 per bidang geser',
  'impl': 'bolt_shear_resistance',
  'reason': None},
 {'code': 'CIVIL-2.8',
  'name': '8. Baut tarik + kombinasi: Ft,Rd = 0,9·fub·As/γM2; Fv,Ed/Fv,Rd + Ft,Ed/(1,4·Ft,Rd) ≤ 1',
  'source': 'Dokumentasi terbuka EN 1993-1-8 Tabel 3.4; kalkulator terbuka',
  'range': 'Per baut; *punching shear* pelat juga perlu dicek (rumus terlihat, di luar fokus); '
           'prying/T-stub tidak dibahas',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Ft,Rd=k2*f_ub*A_s/gamma_M2; Fv,Ed/Fv,Rd+Ft,Ed/(1,4*Ft,Rd)<=1',
  'impl': 'bolt_tension_interaction',
  'reason': None},
 {'code': 'CIVIL-2.9',
  'name': '9. Las fillet: metode direksional √(σ⊥²+3(τ⊥²+τ∥²)) ≤ fu/(βw·γM2) dan σ⊥ ≤ 0,9fu/γM2; '
          'metode sederhana Fw,Rd = a·l·fu/(√3·βw·γM2)',
  'source': 'Dokumentasi terbuka EN 1993-1-8 4.5.3.2 (2005); ringkasan terbuka 4.5.3.3 dan Tabel '
            '4.1 βw',
  'range': 'fu = baja induk yang lebih lemah; a ≥ 3 mm (2005); panjang efektif dan detailing lain '
           'membatasi',
  'status_raw': 'yakin untuk βw S235–S460 dari beberapa sumber yang sepakat; satu sumber terbuka '
                'berbeda untuk S420 — lihat catatan ketidakyakinan',
  'confident': False,
  'formula_text': 'sqrt(sigma_perp^2+3(tau_perp^2+tau_par^2))<=f_u/(beta_w*gamma_M2); '
                  'Fw,Rd=a*l*f_u/(sqrt(3)*beta_w*gamma_M2)',
  'impl': 'fillet_weld_resistance',
  'reason': None},
 {'code': 'CIVIL-3.1',
  'name': '1. Kuat rencana `f_cd`, `f_yd`, `f_ctm`, `E_cm`',
  'source': 'EN 1992-1-1:2004 §3.1.2–3.1.6, Tabel 3.1, Pers. (3.15) via panduan terbuka',
  'range': 'Kelas C12/15–C90/105 (Tabel 3.1 terlihat sebagian)',
  'status_raw': 'Terlihat; α_cc/γ = NDP',
  'confident': False,
  'formula_text': 'f_cd=alpha_cc*f_ck/gamma_C; f_yd=f_yk/gamma_S; f_ctm=0,30*f_ck^(2/3); '
                  'E_cm=22*(f_cm/10)^0,3',
  'impl': 'concrete_design_strengths',
  'reason': None},
 {'code': 'CIVIL-3.2',
  'name': '2. Blok tegangan persegi λ, η + `M_Rd` lentur tunggal',
  'source': '§3.1.7(3) Pers. (3.19)–(3.22), §6.1 via panduan terbuka',
  'range': 'λ=0,8, η=1,0 untuk f_ck≤50 MPa; rumus koreksi f_ck>50',
  'status_raw': 'Terlihat',
  'confident': False,
  'formula_text': 'lambda/eta blok persegi; x=A_s*f_yd/(eta*f_cd*b*lambda); z=d-lambda*x/2; '
                  'M_Rd=A_s*f_yd*z',
  'impl': 'concrete_bending_m_rd',
  'reason': None},
 {'code': 'CIVIL-3.3',
  'name': '3. Kebutuhan `A_s` metode K + `A_s,min/max`',
  'source': '§6.1, §9.2.1.1 via contoh terbuka',
  'range': "Penampang persegi, tulangan tarik saja (K≤K')",
  'status_raw': "Terlihat; K' bergantung NA/redistribusi — sebagian tidak yakin",
  'confident': False,
  'formula_text': 'K=M_Ed/(b*d^2*f_ck); z=d[0,5+sqrt(0,25-K/1,134)]<=0,95d; A_s,req=M_Ed/(f_yd*z); '
                  'A_s,min/max',
  'impl': 'concrete_reinforcement_required',
  'reason': None},
 {'code': 'CIVIL-3.4',
  'name': '4. Geser tanpa tulangan geser `V_Rd,c`',
  'source': '§6.2.2(1) Pers. (6.2a/b), (6.3N) edisi 2004',
  'range': 'ρ_l≤0,02; σ_cp<0,2f_cd; f_ck dalam MPa',
  'status_raw': 'Terlihat (2004); **diganti di 2023**',
  'confident': False,
  'formula_text': 'V_Rd,c=[C_Rd,c*k*(100*rho_l*f_ck)^(1/3)+k1*sigma_cp]*b_w*d >= '
                  '(v_min+k1*sigma_cp)*b_w*d (2004)',
  'impl': 'concrete_shear_no_links',
  'reason': None},
 {'code': 'CIVIL-3.5',
  'name': '5. Geser dengan sengkang vertikal `V_Rd,s`',
  'source': '§6.2.3 Pers. (6.8), (6.7N)',
  'range': '1≤cot θ≤2,5 (rekomendasi)',
  'status_raw': 'Terlihat; batas cot θ = NDP',
  'confident': False,
  'formula_text': 'V_Rd,s=(A_sw/s)*z*f_ywd*cot(theta) (6.8)',
  'impl': 'concrete_shear_links',
  'reason': None},
 {'code': 'CIVIL-3.6',
  'name': '6. Hancur strut diagonal `V_Rd,max`',
  'source': '§6.2.3 Pers. (6.9), (6.6N)',
  'range': 'α_cw=1 non-prategang (rekomendasi)',
  'status_raw': 'Terlihat; ν_1/α_cw = NDP',
  'confident': False,
  'formula_text': 'V_Rd,max=alpha_cw*b_w*z*nu1*f_cd/(cot(theta)+tan(theta)) (6.9)',
  'impl': 'concrete_shear_strut_max',
  'reason': None},
 {'code': 'CIVIL-3.7',
  'name': '7. Lebar retak `w_k = s_r,max(ε_sm−ε_cm)`',
  'source': '§7.3.4 Pers. (7.8)–(7.11), (7.14)',
  'range': 'Retak lentur/tarik, tulangan terikat (bonded)',
  'status_raw': 'Terlihat',
  'confident': False,
  'formula_text': 'w_k=s_r,max*(eps_sm-eps_cm) (7.8)',
  'impl': 'concrete_crack_width',
  'reason': None},
 {'code': 'CIVIL-3.8',
  'name': '8. Jarak retak `s_r,max` + selisih regangan rata-rata',
  'source': '§7.3.4 Pers. (7.9)–(7.11)',
  'range': 'Spasi batang ≤5(c+φ/2) untuk (7.11)',
  'status_raw': 'Terlihat; k_1..k_4 = NDP/rekomendasi',
  'confident': False,
  'formula_text': 's_r,max=k3*c+k1*k2*k4*phi/rho_p,eff (7.11); eps_sm-eps_cm pers. (7.9)',
  'impl': 'concrete_crack_spacing',
  'reason': None},
 {'code': 'CIVIL-3.9',
  'name': '9. Lendutan: rasio l/d pembatas',
  'source': '§7.4.2 Pers. (7.16a/b), (7.17), Tabel 7.4N',
  'range': 'Balok/pelat tanpa gaya aksial tekan (konsep)',
  'status_raw': 'Terlihat; ada inkonsistensi transkripsi di sumber sekunder — ditandai',
  'confident': False,
  'formula_text': 'l/d pers. (7.16a/b), rho_0=1e-3*sqrt(f_ck)',
  'impl': 'concrete_span_depth_limit',
  'reason': None},
 {'code': 'CIVIL-3.10',
  'name': '10. Lendutan: hitungan kelengkungan (konsep)',
  'source': '§7.4.3 Pers. (7.18) via materi terbuka',
  'range': 'Interpolasi keadaan retak/tidak retak',
  'status_raw': 'Konsep terlihat; detail ζ/β lengkap **tidak tersedia terbuka** dalam riset ini',
  'confident': False,
  'formula_text': 'alpha=zeta*alpha_II+(1-zeta)*alpha_I (7.18)',
  'impl': 'concrete_deflection_interpolation',
  'reason': None},
 {'code': 'CIVIL-3.11',
  'name': '11. Selimut nominal `c_nom = c_min + Δc_dev`',
  'source': '§4.4.1 Pers. (4.1)/(4.2) via panduan terbuka',
  'range': 'Δc_dev rekomendasi 10 mm',
  'status_raw': 'Terlihat; NDP',
  'confident': False,
  'formula_text': 'c_nom=c_min+Delta_c_dev (4.1); c_min pers. (4.2)',
  'impl': 'concrete_nominal_cover',
  'reason': None},
 {'code': 'CIVIL-3.12',
  'name': '12. Durabilitas: `c_min,dur` Tabel 4.4N + kelas paparan',
  'source': '§4.2–4.4, Tabel 4.1/4.3N/4.4N via panduan terbuka',
  'range': 'Kelas struktur S1–S6; paparan X0–XS3 (XF/XA di luar tabel ini)',
  'status_raw': 'Tabel 4.4N terlihat penuh di sumber terbuka; NA dapat mengganti',
  'confident': False,
  'formula_text': None,
  'impl': 'concrete_c_min_dur',
  'reason': None},
 {'code': 'CIVIL-4.1',
  'name': '1. Daya dukung ultimit Terzaghi (strip/persegi/lingkaran) + `Nc,Nq,Nγ`',
  'source': 'Addis Ababa Univ. *Soil Mechanics II* Bab 2, hlm. 22–23, Pers. (2.1)–(2.6); '
            'CalcForge, bagian Terzaghi',
  'range': 'Fondasi dangkal, beban vertikal sentris, keruntuhan geser umum, tanah homogen, `Df ≤ '
           'B` menurut CalcForge',
  'status_raw': 'yakin untuk rumus; tabel lengkap tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'strip qu=c*Nc+q*Nq+0,5*gamma*B*N_gamma; persegi 1,3/0,4; lingkaran 1,3/0,3',
  'impl': 'terzaghi_bearing_capacity',
  'reason': None},
 {'code': 'CIVIL-4.2',
  'name': '2. Koreksi muka air tanah pada suku `q` dan `γ`',
  'source': 'CalcForge, bagian Groundwater; Addis Ababa hlm. 29–30',
  'range': 'MAT di atas/dasar/dalam `B` di bawah dasar fondasi',
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Kasus I/II/III koreksi q dan gamma suku N_gamma terhadap muka air tanah',
  'impl': 'groundwater_correction',
  'reason': None},
 {'code': 'CIVIL-4.3',
  'name': '3. Persamaan umum Meyerhof + faktor bentuk/kedalaman/kemiringan `s,d,i`',
  'source': 'Addis Ababa hlm. 24, Pers. (2.7)–(2.9); CalcForge, bagian Meyerhof',
  'range': 'Fondasi persegi panjang, `Df/B ≤ 1` untuk bentuk faktor kedalaman linear yang ditulis '
           'CalcForge',
  'status_raw': 'yakin untuk bentuk yang ditulis; tahun asal 1951 vs 1963 tidak yakin',
  'confident': False,
  'formula_text': 'qu=c*Nc*sc*dc*ic+q*Nq*sq*dq*iq+0,5*gamma*B*N_gamma*s_gamma*d_gamma*i_gamma',
  'impl': 'meyerhof_bearing_capacity',
  'reason': None},
 {'code': 'CIVIL-4.4',
  'name': '4. Daya dukung izin dan faktor keamanan `qall = qu/FS`',
  'source': 'Addis Ababa hlm. 30, Pers. (2.29)–(2.30); CalcForge',
  'range': 'Metode tegangan izin klasik; bukan format Eurocode 7',
  'status_raw': 'yakin bahwa `FS` lazim 2–3 / biasanya 3; bukan mandat kode menurut CalcForge',
  'confident': False,
  'formula_text': 'qall,g=qu/FS; qall,n=(qu-q)/FS',
  'impl': 'allowable_bearing_pressure',
  'reason': None},
 {'code': 'CIVIL-4.5',
  'name': '5. Penurunan elastis/segera `Si = qB(1−ν²)If/Es`',
  'source': 'Indiacon Civil, *Settlement of footings* (diperiksa 27 Nov 2026)',
  'range': 'Lapisan elastis homogen tebal; dominan di pasir',
  'status_raw': 'yakin untuk rumus; nilai tabel `If` tidak tersedia terbuka dari halaman yang '
                'dibuka',
  'confident': False,
  'formula_text': 'Si=q*B*(1-nu^2)*If/Es',
  'impl': 'elastic_settlement',
  'reason': None},
 {'code': 'CIVIL-4.6',
  'name': '6. Penurunan konsolidasi primer tanah terkonsolidasi normal (NC) + faktor waktu `Tv`',
  'source': 'Indiacon Civil, *Settlement of footings*, derivasi dan Contoh 1',
  'range': "Lempung jenuh, konsolidasi 1-D, `σ'0` = tegangan prakonsolidasi",
  'status_raw': 'yakin',
  'confident': True,
  'formula_text': 'Sc=[Cc*H/(1+e0)]*log10[(sigma0+delta_sigma)/sigma0]; Tv=cv*t/Hdr^2',
  'impl': 'consolidation_settlement_nc',
  'reason': None},
 {'code': 'CIVIL-4.7',
  'name': '7. Konsolidasi tanah overconsolidated (OC) dengan `Cr` lalu `Cc`',
  'source': 'Indiacon hanya menyebut `Cr` menggantikan `Cc` sampai tegangan prakonsolidasi',
  'range': 'Lempung jenuh OC',
  'status_raw': 'tidak yakin untuk bentuk dua-suku utuh (tidak terlihat utuh di halaman yang '
                'dibuka)',
  'confident': False,
  'formula_text': 'Sc OC dua-suku Cr lalu Cc (bentuk utuh tidak terlihat di sumber yang dibuka)',
  'impl': None,
  'reason': 'Status riset tidak yakin untuk bentuk dua-suku utuh; tidak diimplementasi agar tidak '
            'mengarang rumus.'},
 {'code': 'CIVIL-4.8',
  'name': '8. Penurunan sekunder/rangkak + total + distorsi sudut',
  'source': 'Indiacon (konsep, `S=Si+Sc+Ss`, `β=δ/L`, ambang lapangan); rumus `Cα` hanya terlihat '
            'di cuplikan hasil pencarian, halaman penuh tidak berhasil dibuka',
  'range': 'Terutama tanah organik/lempung lunak, setelah konsolidasi primer',
  'status_raw': 'tidak yakin untuk rumus `Cα`; yakin untuk konsep dan `β`',
  'confident': False,
  'formula_text': 'S=Si+Sc+Ss; beta=delta/L; rumus C_alpha sekunder',
  'impl': None,
  'reason': 'Rumus C_alpha tidak yakin (hanya cuplikan pencarian, halaman penuh tidak dibuka); '
            'entri utuh tidak diimplementasi.'},
 {'code': 'CIVIL-4.9',
  'name': '9. Eurocode 7 (EN 1997-1): `Vd ≤ Rd`, klausul 6.5/6.6, `s0+s1+s2`',
  'source': 'GeoStru *Standards > Eurocode 7* (ringkasan terbuka klausul 2.4.7, 6.1–6.6); JRC EUR '
            '26227 hanya teridentifikasi dari hasil pencarian, isi contohnya tidak dibuka',
  'range': 'Fondasi sebar (pad/strip/raft), konteks klausul saja',
  'status_raw': 'yakin untuk nomor klausul/pertidaksamaan yang terlihat; rumus Annex D/F dan '
                'faktor parsial desain tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'Vd<=Rd; s=s0+s1+s2',
  'impl': 'eurocode7_spread_foundation_check',
  'reason': None},
 {'code': 'CIVIL-5.1',
  'name': '1. `ag = γI · agR`',
  'source': 'JRC Fardis (2008); materi Dritsos (Pisa, Mar 2015)',
  'range': '`agR` dari peta NA; `γI` rekomendasi 0,8–1,4',
  'status_raw': 'Terlihat terbuka; nilai NA per negara tidak tersedia terbuka',
  'confident': False,
  'formula_text': 'ag=gamma_I*agR',
  'impl': 'design_ground_acceleration',
  'reason': None},
 {'code': 'CIVIL-5.2',
  'name': '2. Kelas tanah A–E, S1, S2; `vs,30`',
  'source': 'Tabel 3.1 via Geostru/RCSolver; JRC EUR 25204 Bab 1',
  'range': 'Profil tanah terinvestigasi; S1/S2 perlu studi khusus',
  'status_raw': 'Terlihat terbuka',
  'confident': False,
  'formula_text': 'vs,30=30/sum(hi/vs,i)',
  'impl': 'vs30',
  'reason': None},
 {'code': 'CIVIL-5.3',
  'name': '3. Spektrum elastis horizontal `Se(T)` + `η`',
  'source': 'EN 1998-1 kl. 3.2.2.2 via Geostru, Gerges dkk. (2023), Tekla',
  'range': '`0 ≤ T ≤ 4 s`; komponen horizontal',
  'status_raw': 'Terlihat terbuka',
  'confident': False,
  'formula_text': 'Se(T) empat cabang kl. 3.2.2.2; eta=sqrt(10/(5+xi))>=0,55',
  'impl': 'elastic_spectrum',
  'reason': None},
 {'code': 'CIVIL-5.4',
  'name': '4. Parameter `S, TB, TC, TD` Tipe 1 & 2',
  'source': 'Tabel 3.2/3.3 via SCIA, Geostru, MDPI (2025)',
  'range': 'Kelas A–E; pilihan tipe & nilai akhir dari NA',
  'status_raw': 'Terlihat terbuka dengan 2 ketidakkonsistenan (di atas)',
  'confident': False,
  'formula_text': None,
  'impl': None,
  'reason': 'Parameter S/TB/TC/TD pilihan tipe & nilai akhir dari National Annex, dan ada 2 '
            'ketidakkonsistenan sumber terbuka (TC kelas E Tipe 1; TD Tipe 2); nilai tidak ditanam '
            '-- jadi input fungsi spektrum.'},
 {'code': 'CIVIL-5.5',
  'name': '5. Spektrum desain `Sd(T)` + batas bawah `β·ag`',
  'source': 'EN 1998-1 kl. 3.2.2.5 via Tekla, Geostru, Dritsos',
  'range': 'Analisis elastis linier dengan `q`; `0 ≤ T ≤ 4 s`',
  'status_raw': 'Terlihat terbuka',
  'confident': False,
  'formula_text': 'Sd(T) empat cabang kl. 3.2.2.5, batas bawah beta*ag',
  'impl': 'design_spectrum',
  'reason': None},
 {'code': 'CIVIL-5.6',
  'name': '6. Faktor perilaku `q` (konsep; `q = q0·kw ≥ 1,5` konteks beton)',
  'source': 'Dritsos (2015); Geostru kl. 3.2.2.5',
  'range': 'Tergantung material, sistem, kelas daktilitas, regularitas',
  'status_raw': 'Konsep terlihat; tabel `q0` per sistem tidak tersedia terbuka lengkap',
  'confident': False,
  'formula_text': 'q=q0*kw>=1,5 (konteks beton)',
  'impl': 'behaviour_factor',
  'reason': None},
 {'code': 'CIVIL-5.7',
  'name': '7. Periode pendekatan `T1 = Ct·H^(3/4)`',
  'source': 'EN 1998-1 kl. 4.3.3.2.2(3) via Engipedia, RapidStructure',
  'range': 'Bangunan `H ≤ 40 m`',
  'status_raw': 'Terlihat terbuka',
  'confident': False,
  'formula_text': 'T1=Ct*H^(3/4)',
  'impl': 'fundamental_period_approx',
  'reason': None},
 {'code': 'CIVIL-5.8',
  'name': '8. Gaya geser dasar `Fb = Sd(T1)·m·λ` + batas metode lateral',
  'source': 'EN 1998-1 kl. 4.3.3.2.1–4.3.3.2.2 via Bentley, JRC EUR 25204 §2.6',
  'range': '`T1 ≤ min(4TC, 2,0 s)` dan reguler dalam elevasi',
  'status_raw': 'Terlihat terbuka; contoh JRC tersedia',
  'confident': False,
  'formula_text': 'Fb=Sd(T1)*m*lambda',
  'impl': 'base_shear',
  'reason': None},
 {'code': 'CIVIL-5.9',
  'name': '9. Distribusi gaya lantai `Fi = Fb·zi·mi / Σ(zj·mj)`',
  'source': 'EN 1998-1 kl. 4.3.3.2.3 via Autodesk, RapidStructure',
  'range': 'Ragam pertama didekati linier terhadap ketinggian',
  'status_raw': 'Terlihat terbuka',
  'confident': False,
  'formula_text': 'Fi=Fb*zi*mi/sum(zj*mj)',
  'impl': 'storey_force_distribution',
  'reason': None},
 {'code': 'CIVIL-5.10',
  'name': '10. *Damage limitation drift* `dr·ν ≤ α·h`',
  'source': 'EN 1998-1 kl. 4.4.3.2 via JRC EUR 25204 §2.5.6, RapidStructure',
  'range': '`α` = 0,005 / 0,0075 / 0,010 menurut elemen nonstruktural',
  'status_raw': 'Terlihat terbuka; contoh JRC sebagian',
  'confident': False,
  'formula_text': 'dr*nu<=alpha*h',
  'impl': 'damage_limitation_drift',
  'reason': None})



def _not_checked_reason(entry):
    """Reason not_checked; entri belum yakin selalu diawali frasa perintah."""
    reason = entry["reason"] or "rumus belum terverifikasi"
    if not entry["confident"] and "rumus belum terverifikasi" not in reason:
        reason = "rumus belum terverifikasi — " + reason
    return reason

def evaluate(entry_name, **kwargs):
    """Evaluasi entri berdasarkan code (mis. 'CIVIL-1.3') atau name persis.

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


# ---------------------------------------------------------------- CIVIL-1
# Beban struktur: EN 1990 / EN 1991-1-1, -1-3, -1-4

def limit_state_check(e_d, r_d=None, e_d_dst=None, e_d_stb=None, c_d=None):
    """Verifikasi ULS E_d<=R_d, EQU E_d,dst<=E_d,stb, SLS E_d<=C_d.

    Beri pasangan yang relevan. Mengembalikan dict utilisasi & lulus.
    """
    out = {}
    if r_d is not None:
        out["uls_utilisation"] = e_d / r_d
        out["uls_ok"] = e_d <= r_d
    if e_d_dst is not None and e_d_stb is not None:
        out["equ_utilisation"] = e_d_dst / e_d_stb
        out["equ_ok"] = e_d_dst <= e_d_stb
    if c_d is not None:
        out["sls_utilisation"] = e_d / c_d
        out["sls_ok"] = e_d <= c_d
    if not out:
        raise ValueError("beri r_d, pasangan EQU, dan/atau c_d")
    return out


def design_values(f_rep=None, gamma_f=None, x_k=None, gamma_m=None, eta=1.0):
    """Nilai desain aksi F_d=gamma_F*F_rep; material X_d=eta*X_k/gamma_M."""
    out = {}
    if f_rep is not None:
        out["F_d"] = gamma_f * f_rep
    if x_k is not None:
        out["X_d"] = eta * x_k / gamma_m
    if not out:
        raise ValueError("beri f_rep/gamma_f dan/atau x_k/gamma_m")
    return out


def _combo(g_terms, p_term, leading, accompanying, xi=1.0, leading_psi=None):
    total = sum(xi * g * val for g, val in g_terms)
    if p_term is not None:
        total += p_term[0] * p_term[1]
    if leading is not None:
        psi = 1.0 if leading_psi is None else leading_psi
        total += leading[0] * psi * leading[1]
    total += sum(g * psi * val for g, psi, val in accompanying)
    return total


def uls_combination_610(g_terms, leading=None, accompanying=(), p_term=None):
    """Kombinasi fundamental ULS pers. 6.10 EN 1990.

    g_terms: [(gamma_G, G_k)]; leading: (gamma_Q, Q_k,1);
    accompanying: [(gamma_Q, psi_0, Q_k,i)]; p_term: (gamma_P, P) opsional
    (gamma_P dari Eurocode material/NA, jadi input).
    Ulangi untuk tiap pilihan leading; yang menentukan = paling tidak
    menguntungkan.
    """
    return _combo(g_terms, p_term, leading, accompanying)


def uls_combination_610ab(g_terms, xi, leading=None, accompanying=(),
                          leading_psi0=None, p_term=None):
    """Alternatif 6.10a/6.10b (hanya bila NA memilih jalur ini).

    xi = faktor reduksi aksi permanen tak menguntungkan pada 6.10b
    (rekomendasi 0,85; UK NA 0,925 -- input, bukan ditanam).
    leading_psi0 wajib untuk 6.10a. Mengembalikan kedua nilai + maksimum.
    """
    if leading is not None and leading_psi0 is None:
        raise ValueError("leading_psi0 wajib untuk 6.10a")
    a = _combo(g_terms, p_term, leading, accompanying,
               leading_psi=leading_psi0)
    b = _combo(g_terms, p_term, leading, accompanying, xi=xi)
    return {"eq_6_10a": a, "eq_6_10b": b, "governing": max(a, b)}


_PARTIAL_FACTOR_SETS = {
    # Tabel A1.2 rekomendasi EN 1990 (bangunan, persisten/transien).
    # NA dapat mengubah (NDP); nilai ini nilai rekomendasi yang terlihat.
    "A": {"gamma_G_sup": 1.10, "gamma_G_inf": 0.90,
          "gamma_Q_unfav": 1.50, "gamma_Q_fav": 0.0},   # EQU
    "B": {"gamma_G_sup": 1.35, "gamma_G_inf": 1.00,
          "gamma_Q_unfav": 1.50, "gamma_Q_fav": 0.0},   # STR
    "C": {"gamma_G_sup": 1.00, "gamma_G_inf": 1.00,
          "gamma_Q_unfav": 1.30, "gamma_Q_fav": 0.0},   # GEO
}


def partial_factor_set(set_name):
    """Set faktor parsial rekomendasi Tabel A1.2: 'A' EQU, 'B' STR, 'C' GEO.

    Nilai rekomendasi EN; NA dapat mengubahnya -- periksa NA lokasi.
    """
    try:
        return dict(_PARTIAL_FACTOR_SETS[set_name.upper()])
    except KeyError:
        raise ValueError(f"set tidak dikenal: {set_name!r} (A/B/C)") from None


_PSI_TABLE = {
    # Tabel A1.1 rekomendasi EN 1990 (psi0, psi1, psi2). NA dapat mengubah.
    "A": (0.7, 0.5, 0.3), "B": (0.7, 0.5, 0.3),
    "C": (0.7, 0.7, 0.6), "D": (0.7, 0.7, 0.6),
    "E": (1.0, 0.9, 0.8), "F": (0.7, 0.7, 0.6),
    "G": (0.7, 0.5, 0.3), "H": (0.0, 0.0, 0.0),
    "snow_nordic": (0.7, 0.5, 0.2),       # FI/IS/NO/SE
    "snow_high": (0.7, 0.5, 0.2),         # CEN lain, >1000 m
    "snow_low": (0.5, 0.2, 0.0),          # CEN lain, <=1000 m
    "wind": (0.6, 0.2, 0.0),
    "temperature": (0.6, 0.5, 0.0),
}


def psi_factors(action):
    """Faktor kombinasi rekomendasi Tabel A1.1 -> (psi0, psi1, psi2).

    action: kategori beban hidup 'A'..'H', 'snow_nordic', 'snow_high',
    'snow_low', 'wind', 'temperature'. NA dapat mengubah (mis. UK psi0
    angin 0,5) -- nilai ini rekomendasi EN yang terlihat di riset.
    """
    try:
        return _PSI_TABLE[action]
    except KeyError:
        raise ValueError(f"aksi tidak dikenal: {action!r}") from None


def accidental_seismic_combination(g_values, a_d=None, a_ed=None, p=0.0,
                                   leading=None, accompanying=()):
    """Kombinasi aksidental 6.11b / seismik 6.12b (faktor parsial 1,0).

    Aksidental: beri a_d, leading=(psi, Q_k,1) dengan psi = psi1 atau psi2
    sesuai NA, accompanying=[(psi2, Q_k,i)].
    Seismik: beri a_ed, tanpa leading, accompanying=[(psi2, Q_k,i)].
    Nilai A_d/A_Ed sendiri dari EN 1991-1-7/EN 1998 (input).
    """
    if (a_d is None) == (a_ed is None):
        raise ValueError("beri tepat satu dari a_d (aksidental) / a_ed (seismik)")
    total = sum(g_values) + p + (a_d if a_d is not None else a_ed)
    if leading is not None:
        if a_ed is not None:
            raise ValueError("kombinasi seismik tidak punya leading")
        total += leading[0] * leading[1]
    total += sum(psi * val for psi, val in accompanying)
    return total


def sls_combinations(g_values, leading=None, accompanying=(), p=0.0):
    """Kombinasi SLS 6.14b/6.15b/6.16b (faktor parsial 1,0).

    leading: (psi0, psi1, psi2, Q_k,1); accompanying: [(psi0, psi2, Q_k,i)].
    Mengembalikan dict karakteristik/frekuen/kuasi-permanen.
    """
    base = sum(g_values) + p
    if leading is None:
        char = freq = quasi = base
    else:
        psi0, psi1, psi2, q1 = leading
        char = base + q1
        freq = base + psi1 * q1
        quasi = base + psi2 * q1
    for psi0, psi2, qi in accompanying:
        char += psi0 * qi
        freq += psi2 * qi
        quasi += psi2 * qi
    return {"characteristic": char, "frequent": freq, "quasi_permanent": quasi}


_DESIGN_WORKING_LIFE = {
    1: (10, 10), 2: (10, 25), 3: (15, 30), 4: (50, 50), 5: (100, 100),
}
_BETA_TARGET = {  # RC: (beta 1 tahun, beta 50 tahun), rekomendasi Annex B
    "RC3": (5.2, 4.3), "RC2": (4.7, 3.8), "RC1": (4.2, 3.3),
}


def design_working_life(category=None, reliability_class=None):
    """Umur kerja desain indikatif per kategori dan/atau beta target RC.

    Pilihan kategori/CC/RC adalah NDP/keputusan proyek.
    """
    out = {}
    if category is not None:
        lo, hi = _DESIGN_WORKING_LIFE[category]
        out["years_min"], out["years_max"] = lo, hi
    if reliability_class is not None:
        b1, b50 = _BETA_TARGET[reliability_class.upper()]
        out["beta_1yr"], out["beta_50yr"] = b1, b50
    if not out:
        raise ValueError("beri category (1-5) dan/atau reliability_class")
    return out


def self_weight(gamma_mat, volume=None, thickness=None, area=None):
    """Berat sendiri dari densitas nominal gamma_mat [kN/m3] (input).

    volume [m3] -> G_k [kN]; thickness [m] -> g_k [kN/m2] pelat;
    area [m2] -> g_k [kN/m] balok. Densitas per material: tabel Annex A
    EN 1991-1-1 (sebagian terlihat di riset, mis. beton bertulang 25,
    baja 77-78,5 kN/m3) -- jadi input, tidak ditanam per material.
    """
    out = {}
    if volume is not None:
        out["G_k_kN"] = gamma_mat * volume
    if thickness is not None:
        out["g_k_kN_m2"] = gamma_mat * thickness
    if area is not None:
        out["g_k_kN_m"] = gamma_mat * area
    if not out:
        raise ValueError("beri volume, thickness, dan/atau area")
    return out


def snow_roof_load(mu_i, c_e, c_t, s_k):
    """Beban salju atap s = mu_i*C_e*C_t*s_k [kN/m2] (pers. 5.1).

    s_k dari peta NA lokasi (input); mu_i/C_e/C_t lihat entri CIVIL-1.13.
    """
    return mu_i * c_e * c_t * s_k


def snow_shape_mu1(alpha_deg, snow_guard=False):
    """Koefisien bentuk salju mu1 atap mono/duopitch (Tabel 5.2).

    alpha kemiringan atap [derajat]. snow_guard=True (parapet/pagar salju
    di tepi bawah): mu1 tidak boleh < 0,8. mu2 lembah tidak diimplementasi
    (formula lengkap tidak tersedia terbuka di riset).
    """
    if alpha_deg < 0:
        raise ValueError("alpha_deg tidak boleh negatif")
    if alpha_deg <= 30:
        mu1 = 0.8
    elif alpha_deg < 60:
        mu1 = 0.8 * (60 - alpha_deg) / 30
    else:
        mu1 = 0.0
    return max(mu1, 0.8) if snow_guard else mu1


def wind_mean_velocity(v_b0, z, z0, z_min, c_dir=1.0, c_season=1.0,
                       c_o=1.0, k_i=1.0):
    """Angin EN 1991-1-4 §4: v_b, k_r, c_r(z), v_m(z), I_v(z).

    v_b0 dari peta NA (input); z0/z_min parameter terrain kategori lokasi
    (NDP, input); c_dir/c_season rekomendasi 1,0; c_o orografi (1,0 datar);
    k_i faktor turbulensi rekomendasi 1,0. Di bawah z_min profil dibekukan
    pada nilai z_min. z dalam [m], kecepatan [m/s].
    """
    if z <= 0 or z0 <= 0 or z_min <= 0:
        raise ValueError("z, z0, z_min harus positif")
    v_b = c_dir * c_season * v_b0
    k_r = 0.19 * (z0 / 0.05) ** 0.07
    z_eff = max(z, z_min)
    c_r = k_r * math.log(z_eff / z0)
    v_m = c_r * c_o * v_b
    i_v = k_i / (c_o * math.log(z_eff / z0))
    return {"v_b": v_b, "k_r": k_r, "c_r": c_r, "v_m": v_m, "I_v": i_v}


def wind_peak_pressure(v_b, v_m, i_v, rho=1.25):
    """Tekanan kecepatan q_b=0,5*rho*v_b^2; q_p=[1+7*I_v]*0,5*rho*v_m^2.

    rho densitas udara [kg/m3], rekomendasi 1,25 (NDP). Hasil [Pa=N/m2].
    c_e(z)=q_p/q_b. UK NA memakai prosedur lain (pers. 4.8 tidak berlaku).
    """
    q_b = 0.5 * rho * v_b ** 2
    q_p = (1 + 7 * i_v) * 0.5 * rho * v_m ** 2
    return {"q_b_Pa": q_b, "q_p_Pa": q_p, "c_e": q_p / q_b}


def wind_surface_pressure(q_p, c_pe=None, c_pi=None, c_s_c_d=None,
                          c_f=None, a_ref=None):
    """Tekanan permukaan w_e=q_p*c_pe, w_i=q_p*c_pi, w_net=q_p*(c_pe-c_pi);
    gaya F_w=c_s*c_d*c_f*q_p*A_ref.

    Koefisien c_pe/c_pi per zona dari tabel EN 1991-1-4 (tabel lengkap
    tidak tersedia terbuka di riset) -- jadi input. Satuan mengikuti q_p.
    """
    out = {}
    if c_pe is not None:
        out["w_e"] = q_p * c_pe
    if c_pi is not None:
        out["w_i"] = q_p * c_pi
    if c_pe is not None and c_pi is not None:
        out["w_net"] = q_p * (c_pe - c_pi)
    if None not in (c_s_c_d, c_f, a_ref):
        out["F_w"] = c_s_c_d * c_f * q_p * a_ref
    if not out:
        raise ValueError("beri c_pe dan/atau c_pi, atau c_s_c_d/c_f/a_ref")
    return out


# ---------------------------------------------------------------- CIVIL-2
# Baja struktur: EN 1993-1-1 dan sambungan EN 1993-1-8

_CLASS_LIMITS = {
    # Batas c/t ringkas yang terlihat: (Kelas1, Kelas2, Kelas3) x epsilon;
    # CHS memakai epsilon^2. Tabel 5.2 lengkap tidak tersedia terbuka.
    "internal_bending": (72, 83, 124),    # web lentur
    "internal_compression": (33, 38, 42),
    "outstand_compression": (9, 10, 14),
    "chs_compression": (50, 70, 90),
}


def steel_section_class(f_y, c_over_t=None, element="internal_compression",
                        d_over_t=None):
    """Klasifikasi penampang ringkas: epsilon=sqrt(235/f_y), f_y [MPa].

    element: 'internal_bending' | 'internal_compression' |
    'outstand_compression' (pakai c_over_t) | 'chs_compression'
    (pakai d_over_t, batas x epsilon^2). Kelas 4 = di luar batas Kelas 3.
    Distribusi tegangan (alpha/psi) di luar tabel ringkas ini.
    """
    eps = math.sqrt(235 / f_y)
    limits = _CLASS_LIMITS[element]
    if element == "chs_compression":
        ratio = d_over_t
        bounds = [k * eps ** 2 for k in limits]
    else:
        ratio = c_over_t
        bounds = [k * eps for k in limits]
    if ratio is None:
        raise ValueError("beri c_over_t (atau d_over_t untuk CHS)")
    for cls, bound in enumerate(bounds, start=1):
        if ratio <= bound:
            return {"epsilon": eps, "limits": bounds, "class": cls}
    return {"epsilon": eps, "limits": bounds, "class": 4}


def steel_tension_resistance(a, f_y, gamma_m0, a_net=None, f_u=None,
                             gamma_m2=None):
    """Resistansi tarik: Npl,Rd=A*f_y/gamma_M0; Nu,Rd=0,9*Anet*f_u/gamma_M2.

    A/Anet [mm2], f [MPa] -> hasil [N]. Nt,Rd=min keduanya bila ada lubang.
    gamma_M2 bergantung NA (rekomendasi 1,25) -- input.
    """
    n_pl = a * f_y / gamma_m0
    out = {"Npl_Rd_N": n_pl, "Nt_Rd_N": n_pl}
    if a_net is not None:
        n_u = 0.9 * a_net * f_u / gamma_m2
        out["Nu_Rd_N"] = n_u
        out["Nt_Rd_N"] = min(n_pl, n_u)
    return out


def steel_bending_resistance(w, f_y, gamma_m0, section_class):
    """Resistansi lentur penampang Mc,Rd=W*f_y/gamma_M0 [N*mm].

    W [mm3]: Wpl untuk Kelas 1-2, Wel,min Kelas 3, Weff Kelas 4
    (pemilihan W tanggung jawab pemanggil, dinyatakan lewat section_class).
    """
    if section_class not in (1, 2, 3, 4):
        raise ValueError("section_class harus 1-4")
    return {"Mc_Rd_Nmm": w * f_y / gamma_m0,
            "Mc_Rd_kNm": w * f_y / gamma_m0 / 1e6,
            "modulus": {1: "Wpl", 2: "Wpl", 3: "Wel,min", 4: "Weff"}[section_class]}


def steel_shear_resistance(f_y, gamma_m0, a_v=None, a=None, b=None, t_f=None,
                           t_w=None, r=None, eta=None, h_w=None):
    """Resistansi geser plastis Vpl,Rd=A_v*(f_y/sqrt(3))/gamma_M0 [N].

    Beri a_v langsung, atau geometri rol I/H:
    A_v = A - 2*b*t_f + (t_w+2r)*t_f, tidak kurang dari eta*h_w*t_w
    (eta input; default terlihat 1,2, NA dapat berbeda).
    Ambang tekuk geser h_w/t_w <= 72*eps/eta dilaporkan bila data ada.
    """
    if a_v is None:
        a_v = a - 2 * b * t_f + (t_w + 2 * r) * t_f
        if eta is not None and h_w is not None:
            a_v = max(a_v, eta * h_w * t_w)
    out = {"A_v_mm2": a_v, "Vpl_Rd_N": a_v * (f_y / math.sqrt(3)) / gamma_m0}
    if eta is not None and h_w is not None and t_w is not None:
        eps = math.sqrt(235 / f_y)
        out["hw_tw"] = h_w / t_w
        out["shear_buckling_limit"] = 72 * eps / eta
        out["shear_buckling_check_needed"] = h_w / t_w > 72 * eps / eta
    return out


def steel_column_buckling(a, f_y, gamma_m1, alpha, n_cr=None, e=None, i=None,
                          l_cr=None):
    """Tekuk kolom: Nb,Rd=chi*A*f_y/gamma_M1 [N] (Kelas 1-3; Kelas 4 A=Aeff).

    lambda_bar=sqrt(A*f_y/Ncr); Ncr dari input langsung atau pi^2*E*I/Lcr^2.
    alpha faktor imperfection kurva tekuk (input; pemilihan kurva Tabel 6.2
    lengkap tidak tersedia terbuka). chi<=1,0.
    """
    if n_cr is None:
        n_cr = math.pi ** 2 * e * i / l_cr ** 2
    lam = math.sqrt(a * f_y / n_cr)
    phi = 0.5 * (1 + alpha * (lam - 0.2) + lam ** 2)
    chi = min(1.0, 1 / (phi + math.sqrt(phi ** 2 - lam ** 2)))
    return {"Ncr_N": n_cr, "lambda_bar": lam, "Phi": phi, "chi": chi,
            "Nb_Rd_N": chi * a * f_y / gamma_m1}


def steel_ltb_resistance(w_y, f_y, gamma_m1, alpha_lt, m_cr=None,
                         case="rolled", c1=None, e=None, i_z=None, i_w=None,
                         i_t=None, g=None, length=None):
    """Tekuk lateral-torsi Mb,Rd=chi_LT*W_y*f_y/gamma_M1.

    case 'rolled' (6.3.2.3: lambda_LT,0=0,4, beta=0,75) atau 'general'
    (6.3.2.2: 0,2 dan 1,0). Mcr input langsung [satuan sama W_y*f_y], atau
    hitung bentuk sederhana C1*pi^2*E*I_z/L^2*sqrt(I_w/I_z+L^2*G*I_t/(pi^2*E*I_z))
    (C1 dari tabel diagram momen -- input, tabel lengkap tidak terbuka).
    chi_LT<=1,0 dan <=1/lambda_LT^2.
    """
    if m_cr is None:
        m_cr = (c1 * math.pi ** 2 * e * i_z / length ** 2
                * math.sqrt(i_w / i_z
                            + length ** 2 * g * i_t / (math.pi ** 2 * e * i_z)))
    lam0, beta = (0.4, 0.75) if case == "rolled" else (0.2, 1.0)
    lam = math.sqrt(w_y * f_y / m_cr)
    phi = 0.5 * (1 + alpha_lt * (lam - lam0) + beta * lam ** 2)
    chi = min(1.0, 1 / lam ** 2,
              1 / (phi + math.sqrt(phi ** 2 - beta * lam ** 2)))
    return {"Mcr": m_cr, "lambda_LT": lam, "Phi_LT": phi, "chi_LT": chi,
            "Mb_Rd": chi * w_y * f_y / gamma_m1}


def bolt_shear_resistance(alpha_v, f_ub, a, gamma_m2):
    """Resistansi baut geser Fv,Rd=alpha_v*f_ub*A/gamma_M2 per bidang geser [N].

    alpha_v/A bergantung kelas baut & ulir di bidang geser (input);
    gamma_M2 rekomendasi 1,25 (NA dapat berbeda).
    """
    return alpha_v * f_ub * a / gamma_m2


def bolt_tension_interaction(f_ub, a_s, gamma_m2, k2=0.9,
                             f_v_ed=None, f_v_rd=None, f_t_ed=None):
    """Baut tarik Ft,Rd=k2*f_ub*A_s/gamma_M2 [N] + interaksi geser-tarik.

    k2=0,9 (0,63 countersunk). Bila gaya diberi: rasio interaksi
    Fv,Ed/Fv,Rd + Ft,Ed/(1,4*Ft,Rd) <= 1, plus cek masing-masing.
    """
    f_t_rd = k2 * f_ub * a_s / gamma_m2
    out = {"Ft_Rd_N": f_t_rd}
    if None not in (f_v_ed, f_v_rd, f_t_ed):
        ratio = f_v_ed / f_v_rd + f_t_ed / (1.4 * f_t_rd)
        out["interaction_ratio"] = ratio
        out["ok"] = ratio <= 1.0 and f_t_ed <= f_t_rd and f_v_ed <= f_v_rd
    return out


def fillet_weld_resistance(f_u, beta_w, gamma_m2, a=None, length=None,
                           sigma_perp=None, tau_perp=None, tau_par=None):
    """Las fillet metode sederhana & direksional (EN 1993-1-8 4.5.3).

    Sederhana: f_vw,d=f_u/(sqrt(3)*beta_w*gamma_M2) [N/mm2];
    Fw,Rd=f_vw,d*a per mm, total x length bila diberi.
    Direksional: sqrt(sigma_perp^2+3*(tau_perp^2+tau_par^2))
    <= f_u/(beta_w*gamma_M2) dan sigma_perp <= 0,9*f_u/gamma_M2.
    beta_w bergantung mutu baja induk terlemah (input; catatan S420 di riset).
    """
    f_vw_d = f_u / (math.sqrt(3) * beta_w * gamma_m2)
    out = {"f_vw_d_MPa": f_vw_d}
    if a is not None:
        out["Fw_Rd_N_per_mm"] = f_vw_d * a
        if length is not None:
            out["Fw_Rd_total_N"] = f_vw_d * a * length
    if None not in (sigma_perp, tau_perp, tau_par):
        equiv = math.sqrt(sigma_perp ** 2 + 3 * (tau_perp ** 2 + tau_par ** 2))
        out["equivalent_stress_MPa"] = equiv
        out["directional_limit_MPa"] = f_u / (beta_w * gamma_m2)
        out["sigma_perp_limit_MPa"] = 0.9 * f_u / gamma_m2
        out["ok"] = (equiv <= out["directional_limit_MPa"]
                     and sigma_perp <= out["sigma_perp_limit_MPa"])
    return out


# ---------------------------------------------------------------- CIVIL-3
# Beton bertulang: EN 1992-1-1:2004

def concrete_design_strengths(f_ck, alpha_cc, gamma_c, f_yk=None,
                              gamma_s=None):
    """Kuat rencana beton/baja EN 1992-1-1 §3.1.

    f_cd=alpha_cc*f_ck/gamma_C; f_cm=f_ck+8; f_ctm=0,30*f_ck^(2/3)
    (<=C50/60) atau 2,12*ln(1+f_cm/10); E_cm=22*(f_cm/10)^0,3 [GPa];
    f_ctk,0,05=0,7*f_ctm. alpha_cc/gamma NDP -- input.
    f_yd=f_yk/gamma_S bila diberi. MPa kecuali E_cm.
    """
    f_cm = f_ck + 8
    f_ctm = (0.30 * f_ck ** (2 / 3) if f_ck <= 50
             else 2.12 * math.log(1 + f_cm / 10))
    out = {"f_cd_MPa": alpha_cc * f_ck / gamma_c, "f_cm_MPa": f_cm,
           "f_ctm_MPa": f_ctm, "f_ctk_005_MPa": 0.7 * f_ctm,
           "E_cm_GPa": 22 * (f_cm / 10) ** 0.3}
    if f_yk is not None:
        out["f_yd_MPa"] = f_yk / gamma_s
    return out


def concrete_rectangular_block(f_ck):
    """Parameter blok tegangan persegi lambda/eta §3.1.7(3)."""
    if f_ck <= 50:
        return {"lambda": 0.8, "eta": 1.0}
    return {"lambda": 0.8 - (f_ck - 50) / 400,
            "eta": 1.0 - (f_ck - 50) / 200}


def concrete_bending_m_rd(b, d, a_s, f_ck, f_cd, f_yd):
    """M_Rd lentur tunggal penampang persegi, blok persegi, baja leleh.

    x=A_s*f_yd/(eta*f_cd*b*lambda); z=d-lambda*x/2; M_Rd=A_s*f_yd*z.
    b/d [mm], A_s [mm2], f [MPa] -> M_Rd [kN*m]. Asumsi baja tarik leleh
    harus dicek pemanggil (x/d besar = over-reinforced).
    """
    blk = concrete_rectangular_block(f_ck)
    lam, eta = blk["lambda"], blk["eta"]
    x = a_s * f_yd / (eta * f_cd * b * lam)
    z = d - lam * x / 2
    return {"lambda": lam, "eta": eta, "x_mm": x, "z_mm": z,
            "M_Rd_kNm": a_s * f_yd * z / 1e6}


def concrete_reinforcement_required(m_ed, b, d, f_ck, f_yd, f_ctm, f_yk,
                                    b_t=None, a_c=None):
    """Kebutuhan A_s metode K (definisi K=M_Ed/(b*d^2*f_ck), alpha_cc=1,0)
    + A_s,min/max §9.2.1.1.

    m_ed [N*mm], b/d [mm] -> A_s [mm2]. Konstanta 1,134 turunan blok
    persegi untuk alpha_cc=1,0 (tidak yakin untuk alpha_cc lain -- riset
    menyarankan menyelesaikan kesetimbangan langsung, lihat CIVIL-3.2).
    K' batas tulangan tunggal bergantung NA/redistribusi: tidak ditanam.
    """
    k = m_ed / (b * d ** 2 * f_ck)
    z = min(d * (0.5 + math.sqrt(0.25 - k / 1.134)), 0.95 * d)
    out = {"K": k, "z_mm": z, "As_req_mm2": m_ed / (f_yd * z)}
    if b_t is not None:
        out["As_min_mm2"] = max(0.26 * f_ctm / f_yk * b_t * d,
                                0.0013 * b_t * d)
    if a_c is not None:
        out["As_max_mm2"] = 0.04 * a_c
    return out


def concrete_shear_no_links(b_w, d, f_ck, rho_l, c_rd_c, k1=0.15,
                            sigma_cp=0.0):
    """Geser tanpa tulangan geser V_Rd,c pers. (6.2a/b) edisi 2004 [N].

    k=1+sqrt(200/d)<=2,0 (d mm); rho_l<=0,02; v_min=0,035*k^1,5*sqrt(f_ck).
    C_Rd,c NDP (rekomendasi 0,18/gamma_C) -- input. Rumus ini diganti di
    EN 1992-1-1:2023; pilih edisi secara eksplisit.
    """
    k = min(1 + math.sqrt(200 / d), 2.0)
    rho = min(rho_l, 0.02)
    v_min = 0.035 * k ** 1.5 * math.sqrt(f_ck)
    main = (c_rd_c * k * (100 * rho * f_ck) ** (1 / 3)
            + k1 * sigma_cp) * b_w * d
    minimum = (v_min + k1 * sigma_cp) * b_w * d
    return {"k": k, "v_min_MPa": v_min, "V_Rd_c_N": max(main, minimum)}


def concrete_shear_links(a_sw_per_s, z, f_ywd, cot_theta):
    """Geser sengkang vertikal V_Rd,s=(A_sw/s)*z*f_ywd*cot(theta) [N] (6.8).

    Batas rekomendasi 1<=cot_theta<=2,5 (NDP) -- dilaporkan, tidak dipaksa.
    """
    return {"V_Rd_s_N": a_sw_per_s * z * f_ywd * cot_theta,
            "cot_theta_in_recommended_range": 1.0 <= cot_theta <= 2.5}


def concrete_shear_strut_max(b_w, z, f_ck, f_cd, cot_theta, alpha_cw=1.0,
                             nu1=None):
    """Hancur strut diagonal V_Rd,max=alpha_cw*b_w*z*nu1*f_cd/(cot+tan) [N].

    nu1 rekomendasi 0,6*(1-f_ck/250) pers. (6.6N) bila tidak diberi;
    alpha_cw/nu1 NDP. cot_theta sama dengan desain sengkang.
    """
    if nu1 is None:
        nu1 = 0.6 * (1 - f_ck / 250)
    return {"nu1": nu1,
            "V_Rd_max_N": alpha_cw * b_w * z * nu1 * f_cd
            / (cot_theta + 1 / cot_theta)}


def concrete_crack_width(s_r_max, eps_diff):
    """Lebar retak w_k=s_r,max*(eps_sm-eps_cm) (7.8); satuan mengikuti input."""
    return s_r_max * eps_diff


def concrete_crack_spacing(c, phi, rho_p_eff, sigma_s, f_ct_eff, alpha_e,
                           e_s, k1=0.8, k2=0.5, k3=3.4, k4=0.425, k_t=0.4,
                           h=None, x=None):
    """Jarak retak s_r,max (7.11) + selisih regangan rata-rata (7.9).

    k1..k4 rekomendasi/NDP (default nilai rekomendasi terlihat di riset);
    k_t=0,6 jangka pendek / 0,4 jangka panjang. Bila h,x diberi, batas
    spasi lebar 1,3*(h-x) (7.14) ikut dilaporkan.
    """
    s_r_max = k3 * c + k1 * k2 * k4 * phi / rho_p_eff
    eps = ((sigma_s - k_t * (f_ct_eff / rho_p_eff)
            * (1 + alpha_e * rho_p_eff)) / e_s)
    eps = max(eps, 0.6 * sigma_s / e_s)
    out = {"s_r_max_mm": s_r_max, "eps_diff": eps,
           "w_k_mm": s_r_max * eps}
    if h is not None and x is not None:
        out["s_r_max_wide_spacing_mm"] = 1.3 * (h - x)
    return out


def concrete_span_depth_limit(f_ck, rho, k_factor, rho_prime=0.0):
    """Rasio l/d pembatas lendutan pers. (7.16a/b), tanpa koreksi tegangan.

    rho_0=1e-3*sqrt(f_ck); k_factor faktor sistem Tabel 7.4N (NDP, input:
    rekomendasi 1,0 sederhana / 1,3 ujung menerus / 1,5 dalam menerus /
    1,2 flat slab / 0,4 kantilever). Koreksi 310/sigma_s tidak ditanam
    (hubungan persisnya tidak yakin di riset).
    """
    rho0 = 1e-3 * math.sqrt(f_ck)
    if rho <= rho0:
        ratio = k_factor * (11 + 1.5 * math.sqrt(f_ck) * (rho0 / rho)
                            + 3.2 * math.sqrt(f_ck) * (rho0 / rho - 1) ** 1.5)
    else:
        ratio = k_factor * (11 + 1.5 * math.sqrt(f_ck) * rho0
                            / (rho - rho_prime)
                            + (1 / 12) * math.sqrt(f_ck)
                            * math.sqrt(rho_prime / rho0))
    return {"rho_0": rho0, "l_d_limit": ratio}


def concrete_deflection_interpolation(alpha_i, alpha_ii, zeta):
    """Interpolasi keadaan retak/tidak retak alpha=zeta*alpha_II+(1-zeta)*alpha_I
    pers. (7.18). zeta koefisien distribusi (input; detail zeta/beta lengkap
    tidak tersedia terbuka di riset).
    """
    return zeta * alpha_ii + (1 - zeta) * alpha_i


def concrete_nominal_cover(c_min_b, c_min_dur, delta_c_dev,
                           delta_c_dur_gamma=0.0, delta_c_dur_st=0.0,
                           delta_c_dur_add=0.0):
    """Selimut nominal c_nom=c_min+Delta_c_dev (4.1);
    c_min=max{c_min,b; c_min,dur+Delta_gamma-Delta_st-Delta_add; 10mm} (4.2).
    Semua [mm]; Delta rekomendasi/NDP -- input.
    """
    c_min = max(c_min_b,
                c_min_dur + delta_c_dur_gamma - delta_c_dur_st
                - delta_c_dur_add,
                10.0)
    return {"c_min_mm": c_min, "c_nom_mm": c_min + delta_c_dev}


_C_MIN_DUR = {
    # Tabel 4.4N rekomendasi [mm] baja tulangan biasa; NA dapat mengganti.
    # Kolom: X0, XC1, XC2/XC3, XC4, XD1/XS1, XD2/XS2, XD3/XS3
    "S1": (10, 10, 10, 15, 20, 25, 30),
    "S2": (10, 10, 15, 20, 25, 30, 35),
    "S3": (10, 10, 20, 25, 30, 35, 40),
    "S4": (10, 15, 25, 30, 35, 40, 45),
    "S5": (15, 20, 30, 35, 40, 45, 50),
    "S6": (20, 25, 35, 40, 45, 50, 55),
}
_EXPOSURE_COL = {"X0": 0, "XC1": 1, "XC2": 2, "XC3": 2, "XC4": 3,
                 "XD1": 4, "XS1": 4, "XD2": 5, "XS2": 5, "XD3": 6, "XS3": 6}


def concrete_c_min_dur(structural_class, exposure_class):
    """c_min,dur Tabel 4.4N rekomendasi [mm] (baja tulangan biasa).

    XF/XA tidak ada di tabel ini. NA dapat mengganti tabel seluruhnya.
    """
    try:
        return _C_MIN_DUR[structural_class.upper()][
            _EXPOSURE_COL[exposure_class.upper()]]
    except KeyError:
        raise ValueError(
            f"kelas tidak dikenal: {structural_class!r}/{exposure_class!r}"
        ) from None


# ---------------------------------------------------------------- CIVIL-4
# Geoteknik: daya dukung & penurunan fondasi dangkal, Eurocode 7 konteks

def terzaghi_bearing_capacity(c, n_c, q, n_q, gamma, b, n_gamma,
                              shape="strip"):
    """Daya dukung ultimit Terzaghi qu [kPa].

    strip: c*Nc+q*Nq+0,5*gamma*B*N_gamma; square: 1,3c*Nc+q*Nq+0,4...;
    circular: 1,3c*Nc+q*Nq+0,3... Faktor Nc/Nq/N_gamma dari tabel phi
    (tabel lengkap tidak tersedia terbuka di riset) -- input.
    q dan gamma sudah termasuk koreksi muka air (CIVIL-4.2) bila relevan.
    """
    coeff = {"strip": (1.0, 0.5), "square": (1.3, 0.4),
             "circular": (1.3, 0.3)}[shape]
    return coeff[0] * c * n_c + q * n_q + coeff[1] * gamma * b * n_gamma


def groundwater_correction(gamma, gamma_prime, d_f, b, d_w):
    """Koreksi muka air tanah (MAT) pada suku q dan gamma Terzaghi/Meyerhof.

    d_w kedalaman MAT dari permukaan [m], d_f kedalaman dasar, b lebar.
    Kasus I d_w<d_f: q=gamma*d_w+gamma'*(d_f-d_w), gamma suku N_gamma=gamma'.
    Kasus II d_w=d_f: q=gamma*d_f, gamma'=gamma'.
    Kasus III d_f<d_w<=d_f+b: q=gamma*d_f,
      gamma_bar=[gamma*D+gamma'*(B-D)]/B, D=d_w-d_f.
    Di bawah itu: tanpa koreksi. gamma' = gamma_sat-gamma_w (data proyek).
    """
    if d_w < d_f:
        return {"case": "I", "q_kPa": gamma * d_w + gamma_prime * (d_f - d_w),
                "gamma_ngamma": gamma_prime}
    if d_w == d_f:
        return {"case": "II", "q_kPa": gamma * d_f,
                "gamma_ngamma": gamma_prime}
    depth_below = d_w - d_f
    if depth_below <= b:
        gamma_bar = (gamma * depth_below
                     + gamma_prime * (b - depth_below)) / b
        return {"case": "III", "q_kPa": gamma * d_f,
                "gamma_ngamma": gamma_bar}
    return {"case": "none", "q_kPa": gamma * d_f, "gamma_ngamma": gamma}


def meyerhof_bearing_capacity(c, q, gamma, b, length, d_f, phi_deg,
                              alpha_deg=0.0):
    """Persamaan umum Meyerhof qu=c*Nc*sc*dc*ic+q*Nq*sq*dq*iq
    +0,5*gamma*B*N_gamma*s_gamma*d_gamma*i_gamma [kPa].

    Nq=exp(pi*tan(phi))*tan^2(45+phi/2); Nc=(Nq-1)*cot(phi);
    N_gamma=(Nq-1)*tan(1,4*phi). Faktor s/d bentuk CalcForge untuk
    Df/B<=1; i kemiringan resultan alpha [derajat] terhadap vertikal.
    phi=0: Nc=pi+2, Nq=1, N_gamma=0.
    """
    phi = math.radians(phi_deg)
    if phi_deg == 0:
        n_c, n_q, n_g = math.pi + 2, 1.0, 0.0
        kp = 1.0
        s_c = 1 + 0.2 * (b / length)
        s_q = s_g = 1.0
        d_c = 1 + 0.2 * (d_f / b)
        d_q = d_g = 1.0
    else:
        kp = math.tan(math.radians(45 + phi_deg / 2)) ** 2
        n_q = math.exp(math.pi * math.tan(phi)) * kp
        n_c = (n_q - 1) / math.tan(phi)
        n_g = (n_q - 1) * math.tan(math.radians(1.4 * phi_deg))
        s_c = 1 + 0.2 * kp * (b / length)
        s_q = s_g = 1 + 0.1 * kp * (b / length) if phi_deg >= 10 else 1.0
        d_c = 1 + 0.2 * math.sqrt(kp) * (d_f / b)
        d_q = d_g = 1 + 0.1 * math.sqrt(kp) * (d_f / b)
    i_c = i_q = (1 - alpha_deg / 90) ** 2
    i_g = (1 - alpha_deg / phi_deg) ** 2 if phi_deg else 1.0
    qu = (c * n_c * s_c * d_c * i_c + q * n_q * s_q * d_q * i_q
          + 0.5 * gamma * b * n_g * s_g * d_g * i_g)
    return {"Nc": n_c, "Nq": n_q, "Ngamma": n_g, "Kp": kp,
            "sc": s_c, "sq": s_q, "sgamma": s_g,
            "dc": d_c, "dq": d_q, "dgamma": d_g,
            "ic": i_c, "iq": i_q, "igamma": i_g, "qu_kPa": qu}


def allowable_bearing_pressure(qu, fs, q=0.0):
    """Daya dukung izin qall,g=qu/FS; qall,n=(qu-q)/FS [kPa].

    FS lazim 2-3 / biasanya 3 (keputusan engineer, input) -- bukan mandat
    kode, dan bukan format Eurocode 7.
    """
    return {"qall_gross_kPa": qu / fs, "qall_net_kPa": (qu - q) / fs}


def elastic_settlement(q, b, nu, e_s, i_f):
    """Penurunan elastis/segera Si=q*B*(1-nu^2)*If/Es.

    q/Es satuan sama (mis. kPa), B [m] -> Si [m]. If faktor pengaruh
    (tabel tidak tersedia terbuka di riset) -- input.
    """
    return q * b * (1 - nu ** 2) * i_f / e_s


def consolidation_settlement_nc(c_c, h, e0, sigma0, delta_sigma,
                                c_v=None, h_dr=None, t_v=None):
    """Konsolidasi primer tanah NC: Sc=[Cc*H/(1+e0)]*log10[(s0+ds)/s0] [m].

    Bila c_v, h_dr, t_v diberi: waktu t=Tv*Hdr^2/cv (satuan mengikuti cv).
    Tv=0,197 (U=50%) / 0,848 (U=90%) terlihat di riset; tabel penuh tidak.
    """
    out = {"Sc_m": c_c * h / (1 + e0)
           * math.log10((sigma0 + delta_sigma) / sigma0)}
    if None not in (c_v, h_dr, t_v):
        out["t"] = t_v * h_dr ** 2 / c_v
    return out


def eurocode7_spread_foundation_check(v_d, r_d, s0=None, s1=None, s2=None):
    """Konteks EN 1997-1 fondasi sebar: verifikasi Vd<=Rd dan penurunan
    total s=s0+s1+s2. Rumus Annex D/F & faktor parsial desain tidak
    tersedia terbuka di riset -- Rd dan komponen s adalah input.
    """
    out = {"utilisation": v_d / r_d, "ok": v_d <= r_d}
    if None not in (s0, s1, s2):
        out["settlement_total"] = s0 + s1 + s2
    return out


# ---------------------------------------------------------------- CIVIL-5
# Seismik: EN 1998-1

def design_ground_acceleration(gamma_i, a_gr):
    """ag=gamma_I*agR [m/s2]. agR dari peta NA (input);
    gamma_I rekomendasi 0,8/1,0/1,2/1,4 kelas I-IV (input).
    """
    return gamma_i * a_gr


def vs30(layers):
    """vs,30=30/sum(hi/vs,i) [m/s]; layers=[(hi [m], vs,i [m/s])] 30 m teratas."""
    return 30 / sum(h / v for h, v in layers)


def elastic_spectrum(t, a_g, s, t_b, t_c, t_d, xi_percent=5.0):
    """Spektrum elastis horizontal Se(T) EN 1998-1 kl. 3.2.2.2 [m/s2].

    eta=sqrt(10/(5+xi))>=0,55, xi redaman [%]. S/TB/TC/TD dari tabel tanah
    & NA (input; lihat CIVIL-5.4). Berlaku 0<=T<=4 s.
    """
    eta = max(math.sqrt(10 / (5 + xi_percent)), 0.55)
    if t <= t_b:
        se = a_g * s * (1 + (t / t_b) * (eta * 2.5 - 1))
    elif t <= t_c:
        se = a_g * s * eta * 2.5
    elif t <= t_d:
        se = a_g * s * eta * 2.5 * (t_c / t)
    else:
        se = a_g * s * eta * 2.5 * (t_c * t_d / t ** 2)
    return {"eta": eta, "Se_m_s2": se}


def design_spectrum(t, a_g, s, t_b, t_c, t_d, q, beta=0.2):
    """Spektrum desain Sd(T) kl. 3.2.2.5 [m/s2], batas bawah beta*ag.

    beta rekomendasi 0,2 (NA dapat mengubah) -- input. q faktor perilaku
    (CIVIL-5.6). Berlaku 0<=T<=4 s.
    """
    if t <= t_b:
        sd = a_g * s * (2 / 3 + (t / t_b) * (2.5 / q - 2 / 3))
    elif t <= t_c:
        sd = a_g * s * 2.5 / q
    elif t <= t_d:
        sd = max(a_g * s * (2.5 / q) * (t_c / t), beta * a_g)
    else:
        sd = max(a_g * s * (2.5 / q) * (t_c * t_d / t ** 2), beta * a_g)
    return sd


def behaviour_factor(q0, k_w=1.0, irregular_elevation=False):
    """Faktor perilaku beton q=q0*kw>=1,5; tidak reguler elevasi q0 x0,8.

    q0 per sistem/material/kelas daktilitas: tabel tidak tersedia terbuka
    lengkap di riset -- input. kw=(1+alpha0)/3 (0,5..1) dinding, 1,0 rangka.
    """
    q = q0 * (0.8 if irregular_elevation else 1.0) * k_w
    return max(q, 1.5)


def fundamental_period_approx(c_t, h):
    """Periode pendekatan T1=Ct*H^(3/4) [s], H [m] (bangunan H<=40 m).

    Ct input (terlihat: 0,085 rangka momen baja; 0,075 rangka momen beton /
    bresing eksentrik baja; 0,050 struktur lain).
    """
    return c_t * h ** 0.75


def base_shear(s_d_t1, m, lam):
    """Gaya geser dasar Fb=Sd(T1)*m*lambda. lambda 0,85/1,0 (input);
    metode lateral mensyaratkan T1<=min(4TC, 2,0 s) & reguler elevasi.
    """
    return s_d_t1 * m * lam


def storey_force_distribution(f_b, levels):
    """Distribusi gaya lantai Fi=Fb*zi*mi/sum(zj*mj); levels=[(zi, mi)].
    Mengembalikan list Fi (jumlah = Fb).
    """
    denom = sum(z * m for z, m in levels)
    return [f_b * z * m / denom for z, m in levels]


def damage_limitation_drift(d_r, nu, alpha, h):
    """Damage limitation: dr*nu <= alpha*h.

    alpha input (terlihat: 0,005/0,0075/0,010 menurut elemen nonstruktural).
    """
    lhs = d_r * nu
    return {"dr_nu": lhs, "limit": alpha * h, "ok": lhs <= alpha * h}
