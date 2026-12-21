"""Implementasi riset rumus domain ELEC (ELEC-1..ELEC-4).

Sumber: file riset riset-muse-ELEC-*.md
Setiap baris tabel ringkasan tiap file = satu entri di ENTRIES.
`confident` hanya True bila status riset persis 'yakin'.
Fungsi impl hanya untuk rumus eksplisit sederhana yang yakin;
entri lain impl=None + reason, dan evaluate() mengembalikan not_checked.
Fungsi murni deterministik, hanya modul math. Satuan SI kecuali disebut lain.
"""
import math

ENTRIES = (
    {'code': 'ELEC-1.1', 'name': '$P=T\\omega$; $T=9549\\,P_{kW}/n_{rpm}$', 'source': 'EngiCalcHub, Motor Torque Calculation Guide', 'range': 'Poros berputar, keadaan tunak/kuasi-tunak', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'P=T\\omega; T=9549\\,P_{kW}/n_{rpm}', 'impl': 'shaft_torque_power', 'reason': None},
    {'code': 'ELEC-1.2', 'name': '$P_{in,3\\phi}=\\sqrt3 V_L I_L \\cos\\varphi$; $I_{FL}=P_{out}/(\\sqrt3 V_L\\eta\\cos\\varphi)$', 'source': "Engineering Devotion; Mod's Engineering Math", 'range': 'AC tiga fasa seimbang, sinusoidal', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'P_{in,3\\phi}=\\sqrt3 V_L I_L \\cos\\varphi; I_{FL}=P_{out}/(\\sqrt3 V_L\\eta\\cos\\varphi)', 'impl': 'three_phase_input_current', 'reason': None},
    {'code': 'ELEC-1.3', 'name': '$\\eta=P_{out}/P_{in}$; $P_{loss}=P_{in}-P_{out}$; rincian rugi', 'source': 'Engineering Devotion; EngiCalcHub', 'range': 'Semua motor, titik operasi tertentu', 'status_raw': 'yakin', 'confident': True, 'formula_text': '\\eta=P_{out}/P_{in}; P_{loss}=P_{in}-P_{out}', 'impl': 'motor_efficiency_losses', 'reason': None},
    {'code': 'ELEC-1.4', 'name': '$n_s=120f/p$; $s=(n_s-n)/n_s$; $f_r=sf$', 'source': "Engineering Devotion; Mod's Engineering Math", 'range': 'Motor induksi (dan mesin sinkron untuk $n_s$)', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'n_s=120f/p; s=(n_s-n)/n_s; f_r=sf', 'impl': 'induction_speed_slip', 'reason': None},
    {'code': 'ELEC-1.5', 'name': '$P_{ag}:P_{cu,r}:P_{mech}=1:s:(1-s)$; $T_e=P_{ag}/\\omega_s$', 'source': "Engineering Devotion; Mod's Engineering Math", 'range': 'Motor induksi, model rangkaian ekivalen', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'P_{ag}:P_{cu,r}:P_{mech}=1:s:(1-s); T_e=P_{ag}/\\omega_s', 'impl': 'air_gap_power_split', 'reason': None},
    {'code': 'ELEC-1.6', 'name': 'Kurva torsi–slip (Kloss) dan $T\\propto V^2$ (konsep)', 'source': "Enthalpy Calculator Hub; Mod's Engineering Math", 'range': 'Induksi, pendekatan; parameter harus dari data motor', 'status_raw': 'tidak yakin (parameter)', 'confident': False, 'formula_text': 'T\\propto V^2', 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi'},
    {'code': 'ELEC-1.7', 'name': '$V=E_b+I_aR_a$; $E_b=K_e\\omega$; $T=K_t I$; $K_t=K_e$ (SI, konvensi konsisten)', 'source': 'Globe Scott Motors; Boyang Motor; Greensky Power', 'range': 'PMDC/BLDC, fluks tetap, di bawah saturasi', 'status_raw': 'yakin dengan syarat konvensi', 'confident': False, 'formula_text': 'V=E_b+I_aR_a; E_b=K_e\\omega; T=K_t I; K_t=K_e', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-1.8', 'name': 'Arus start/stall: DC $I_{start}\\approx V/R_a$; induksi locked-rotor ≈5–8×$I_n$', 'source': "Globe Scott; CNTech; Mod's; AMNI-Calc; ABB test report terbuka", 'range': 'Konsep/estimasi awal, bukan pengganti data nameplate', 'status_raw': 'yakin sebagai rentang, tidak yakin sebagai nilai pasti', 'confident': False, 'formula_text': 'I_{start}\\approx V/R_a; I_n', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-1.9', 'name': '$\\Delta T=P_{loss}R_{th}$; transien orde-1 $\\tau=R_{th}C_{th}$', 'source': 'Firgelli Auto; Dynamic Motion (DMS); SDT Drive Technology', 'range': 'Model termal lumped 1-node, pendekatan', 'status_raw': 'yakin sebagai model, tidak yakin tanpa $R_{th}$ terukur', 'confident': False, 'formula_text': '\\Delta T=P_{loss}R_{th}; \\tau=R_{th}C_{th}', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-1.10', 'name': 'Suhu lilitan metode resistansi: $T_{hot}=(R_{hot}/R_{ref})(T_{ref}+234{,}5)-234{,}5$ (tembaga)', 'source': 'Industrial Monitor Direct; Gian Transmission; Vibromera', 'range': 'Lilitan tembaga, pengukuran DC sebanding', 'status_raw': 'yakin', 'confident': True, 'formula_text': 'T_{hot}=(R_{hot}/R_{ref})(T_{ref}+234{,}5)-234{,}5', 'impl': 'winding_temp_resistance', 'reason': None},
    {'code': 'ELEC-1.11', 'name': 'Anggaran termal kelas insulasi: $T_{kelas}=T_{amb}+\\Delta T_{izin}+\\Delta T_{hotspot}$', 'source': 'Electrical Ledger (mengutip ABB); VFD Distributor; MechCodex', 'range': 'Ambien acuan 40 °C, rise metode resistansi, SF 1,0', 'status_raw': 'yakin untuk nilai terlihat; edisi standar tidak tersedia terbuka', 'confident': False, 'formula_text': 'T_{kelas}=T_{amb}+\\Delta T_{izin}+\\Delta T_{hotspot}', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-1.12', 'name': 'Service factor & duty S1/S2; torsi RMS siklus', 'source': 'ECalPro; CNT Echo; SDT Drive Technology', 'range': 'SF: konvensi NEMA; duty: IEC 60034-1 (ringkasan terbuka)', 'status_raw': 'yakin konsep; tabel duty lengkap tidak tersedia terbuka', 'confident': False, 'formula_text': None, 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-2.1', 'name': "1. Resistansi DC dari resistivitas `R = ρ·L/S` dan `R'₂₀ = ρ₂₀/S`", 'source': 'myCableEngineering, “Conductor Resistance” (diperbarui 19 Okt 2026); nilai ρ₂₀ juga ditampilkan Engineering Bible / Engineversity', 'range': 'Konduktor seragam, DC, suhu acuan dinyatakan; bukan nilai maksimum IEC 60228 untuk kabel jadi', 'status_raw': 'Terbuka; terverifikasi silang untuk bentuk rumus', 'confident': False, 'formula_text': "R = ρ·L/S; R'₂₀ = ρ₂₀/S", 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-2.2', 'name': '2. Koreksi suhu `R_t = R₂₀[1+α₂₀(t−20)]`; estimasi suhu operasi dari `(I_b/I_z)²`', 'source': 'myCableEngineering mengutip BS EN IEC 60228:2024 Tabel 3–6, Annex A–B dan IEC 60287-1-1:2023; TheCableDex', 'range': 'Cu anil α₂₀=0,00393 K⁻¹; Al α₂₀=0,00403 K⁻¹; suhu konduktor, bukan suhu ambient', 'status_raw': 'Terbuka; contoh sumber tersedia', 'confident': False, 'formula_text': 'R_t = R₂₀[1+α₂₀(t−20)]; (I_b/I_z)²', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-2.3', 'name': '3. Resistansi AC `R_ac = R_t(1+y_s+y_p)` (skin + proximity)', 'source': 'myCableEngineering mengutip IEC 60287-1-1:2023; TheCableDex menyebut klausul 5.1.3–5.1.5', 'range': 'AC; bentuk sederhana untuk `X_s, X_p ≤ 2,8`, konduktor bundar; konstruksi khusus perlu ketentuan lain', 'status_raw': 'Terbuka sebagai ringkasan; koefisien konstruksi khusus tidak tersedia terbuka lengkap', 'confident': False, 'formula_text': 'R_ac = R_t(1+y_s+y_p)', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-2.4', 'name': '4. Ampacity terkoreksi `I_z = I_tab·C_a·C_g·…` dan urutan `I_b ≤ I_n ≤ I_z` sebagai konteks', 'source': 'NRTechStudio (mengutip IEC 60364-5-52 Tabel B.52.14/B.52.17 dan Schneider Fig. G12); ringkasan VoltCal/ArcTechno', 'range': 'Hanya bila `I_tab` berasal dari tabel/metode instalasi yang tepat; metode A–F, isolasi, jumlah konduktor berbeban menentukan tabel', 'status_raw': 'Konsep terbuka; **tabel ampacity lengkap IEC 60364-5-52 tidak tersedia terbuka** dalam sumber yang diperiksa', 'confident': False, 'formula_text': 'I_z = I_tab·C_a·C_g·…; I_b ≤ I_n ≤ I_z', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-2.5', 'name': '5. Faktor suhu ambient `C_a ≈ √[(θ_m−θ_a)/(θ_m−θ_r)]` dan faktor grouping', 'source': 'NRTechStudio untuk tabel B.52.14/B.52.17; VoltCal untuk bentuk akar', 'range': 'Udara acuan 30 °C untuk tabel B.52.14; tanah acuan berbeda; grouping bunched/enclosed untuk nilai yang dikutip', 'status_raw': 'Nilai terpilih terbuka; tabel untuk semua susunan/metode tidak tersedia terbuka lengkap', 'confident': False, 'formula_text': 'C_a ≈ √[(θ_m−θ_a)/(θ_m−θ_r)]', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-2.6', 'name': '6. Penurunan tegangan DC / 1 fasa / 3 fasa dan persennya', 'source': 'ONX Control mengutip IEC 60364-5-52 Annex G; Clic Tools untuk bentuk Annex G `ΔU=b(ρL/S·cosφ+λL·sinφ)I`; Schneider EIG 2016 Fig. G25/G27 via kutipan terbuka', 'range': 'Beban tunak, seimbang untuk 3 fasa; `L` satu arah; R pada suhu operasi; X penting terutama konduktor besar / cos φ rendah', 'status_raw': 'Terbuka; batas persen Annex G terlihat, tetapi statusnya rekomendasi informatif menurut sumber ringkasan', 'confident': False, 'formula_text': None, 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-2.7', 'name': '7. Pemanasan Joule `P=I²R`, `Q=I²Rt`, rugi loop/3 fasa, kenaikan suhu adiabatik sederhana', 'source': "GOBA “Joule's Law”; Atlas of Engineering; Omnikalc", 'range': 'R pada suhu aktual; kenaikan suhu tanpa pelepasan panas hanya batas adiabatik jangka pendek', 'status_raw': 'Terbuka; contoh sumber tersedia, sebagian contoh sendiri berlabel', 'confident': False, 'formula_text': 'P=I²R; Q=I²Rt', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-2.8', 'name': '8. Pemanasan hubung singkat adiabatik `I²t ≤ k²S²`', 'source': 'Ahmedonics mengutip IEC 60364-4-43:2008 klausul 434.5.2 Tabel 43A; Engineering Bible', 'range': 'Durasi sampai sekitar 5 s menurut ringkasan sumber; k bergantung material, isolasi, suhu awal/akhir', 'status_raw': 'Terbuka sebagai ringkasan; bukan pengganti data let-through perangkat proteksi', 'confident': False, 'formula_text': 'I²t ≤ k²S²', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-2.9', 'name': '9. Derating konektor: `Δt=k·R·I²`, `T_hot=T_amb+ΔT`, penskalaan akar, kurva IEC 60512-5-2 Test 5b', 'source': 'Mill-Max (IEC 60512-5-2 Test 5b); Würth Elektronik ANE006 via DigiKey; Connector Supplier/Lumberg', 'range': 'Per kontak/konektor spesifik, ukuran kabel uji, jumlah kontak berbeban, lingkungan termal uji; kurva pabrikan yang menentukan', 'status_raw': 'Konsep dan contoh terbuka; rating konektor generik tidak ada — datasheet spesifik wajib', 'confident': False, 'formula_text': 'Δt=k·R·I²; T_hot=T_amb+ΔT', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-3.1', 'name': '1. Definisi θ = ΔT/P; ΔT = P·θ', 'source': 'Analog AN-1604; Microchip AN761 hlm. 2; Nolato hlm. 4–5', 'range': 'Tunak (*steady-state*), jalur panas satu dimensi/terdefinisi', 'status_raw': 'yakin', 'confident': True, 'formula_text': '1. Definisi θ = ΔT/P; ΔT = P·θ', 'impl': 'thermal_resistance', 'reason': None},
    {'code': 'ELEC-3.2', 'name': '2. Tj = TA + P·RθJA dan PD,maks = (TJ,maks − TA)/RθJA', 'source': 'TI SPRA953C hlm. 2, 5; TI SLVA462 hlm. 1', 'range': 'RθJA datasheet hanya untuk perbandingan paket di papan uji JEDEC; RθJA efektif sistem boleh untuk estimasi Tj sistem itu', 'status_raw': 'yakin (dengan peringatan penyalahgunaan)', 'confident': False, 'formula_text': '2. Tj = TA + P·RθJA dan PD,maks = (TJ,maks − TA)/RθJA', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-3.3', 'name': '3. Jaringan seri Tj = TA + P·(θJC + θCS + θSA)', 'source': 'TI SLVA462 hlm. 2; Microchip AN761 hlm. 2; Nolato hlm. 5', 'range': 'Heatsink terpasang, hampir semua panas lewat jalur case→heatsink; θJC kecil dibanding RθJA', 'status_raw': 'yakin', 'confident': True, 'formula_text': '3. Jaringan seri Tj = TA + P·(θJC + θCS + θSA)', 'impl': 'junction_temp_heatsink_series', 'reason': None},
    {'code': 'ELEC-3.4', 'name': '4. Ukuran heatsink θSA ≤ (TJ,maks − TA)/P − θJC − θCS', 'source': 'TI SLVA462 hlm. 2–3; Microchip AN761 hlm. 3', 'range': 'Sama seperti no. 3; θSA pada kondisi aliran udara aplikasi', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'required_heatsink_theta_sa', 'reason': None},
    {'code': 'ELEC-3.5', 'name': '5. Tj dari suhu case: Tj = TC + P·θJC (hanya dengan heatsink efisien)', 'source': 'TI SPRA953C hlm. 6–7; Analog AN-1604', 'range': 'Case ter-heatsink kuat (cold plate/heatsink efisien); TIDAK untuk paket plastik telanjang di PCB', 'status_raw': 'yakin', 'confident': True, 'formula_text': '5. Tj dari suhu case: Tj = TC + P·θJC (hanya dengan heatsink efisien)', 'impl': 'junction_temp_from_case', 'reason': None},
    {'code': 'ELEC-3.6', 'name': '6. Estimasi Tj dari permukaan/board: Tj = TC,atas + P·ΨJT; Tj = TB + P·ΨJB', 'source': 'TI SPRA953C hlm. 8–9 (ΨJT); ΨJB hanya disebut di daftar isi hlm. 1', 'range': 'Kondisi mirip aplikasi nyata, tanpa heatsink di atas paket; Ψ bukan resistansi sejati', 'status_raw': 'yakin untuk ΨJT; tidak yakin untuk detail ΨJB', 'confident': False, 'formula_text': '6. Estimasi Tj dari permukaan/board: Tj = TC,atas + P·ΨJT; Tj = TB + P·ΨJB', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-3.7', 'name': '7. Jalur paralel papan + heatsink (aproksimasi SPRA953 Pers. 6)', 'source': 'TI SPRA953C hlm. 7', 'range': 'RθJA sistem diketahui; transkripsi rumus dari PDF yang terbaca sebagian', 'status_raw': 'tidak yakin (bentuk persis)', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi'},
    {'code': 'ELEC-3.8', 'name': '8. TIM: Rθ,TIM = Rkontak,1 + t/(k·A) + Rkontak,2; R″ = R·A', 'source': 'Nolato hlm. 5–6; TI SPRA953C hlm. 7 Pers. 7; Analog AN-1604', 'range': 'Lapisan seragam, permukaan isotermal (aproksimasi); kontak nyata sulit diprediksi', 'status_raw': 'yakin (bulk); kontak tidak yakin', 'confident': False, 'formula_text': '8. TIM: Rθ,TIM = Rkontak,1 + t/(k·A) + Rkontak,2; R″ = R·A', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-3.9', 'name': '9. Derating daya linear vs suhu: PD,maks(T) dan faktor derating mW/°C', 'source': 'TI SLVA462 hlm. 1; Analog AN-1604 Tabel 1', 'range': 'Antara suhu referensi rating dan TJ,maks; linear', 'status_raw': 'yakin', 'confident': True, 'formula_text': None, 'impl': 'power_derating_linear', 'reason': None},
    {'code': 'ELEC-3.10', 'name': '10. Derating resistor chip & umur kapasitor elektrolit vs suhu', 'source': 'Cuplikan pencarian Vishay D/CRCW; Nichicon Technical Notes', 'range': '—', 'status_raw': 'tidak yakin (primer belum dibuka)', 'confident': False, 'formula_text': None, 'impl': None, 'reason': 'status riset tidak yakin — tidak diimplementasikan sampai terverifikasi'},
    {'code': 'ELEC-3.11', 'name': '11. Heatsink: resistansi volumetrik, aliran alami vs paksa, orientasi sirip, ketinggian (altitude)', 'source': 'TI SLVA462 hlm. 3; Microchip AN761 hlm. 3; TI SPRA953C hlm. 5 Tabel 2', 'range': 'Estimasi awal ukuran; bukan pengganti datasheet heatsink', 'status_raw': 'yakin (kualitatif + tabel SLVA462); korelasi *h* tidak tersedia terbuka', 'confident': False, 'formula_text': None, 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-4.1', 'name': 'Kapasitas muatan `Q = ∫ I dt`; arus tetap `Q = I·t` (Ah)', 'source': 'Battery University BU-105; BU-402', 'range': 'Semua kimia, asal arus, suhu, dan tegangan akhir dinyatakan', 'status_raw': 'Terverifikasi definisi; nilai sel harus dari datasheet', 'confident': False, 'formula_text': 'Q = ∫ I dt; Q = I·t', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-4.2', 'name': 'Energi `E = ∫ V·I dt`; pendekatan nominal `E ≈ V_nom·Q` (Wh)', 'source': 'BU-105 (daya W vs energi Wh); contoh sel terbuka DNK/Panasonic NCR18650B', 'range': 'Pendekatan nominal hanya bila `V_nom` mewakili tegangan rata-rata pelepasan', 'status_raw': 'Terverifikasi konsep; integral lebih tepat', 'confident': False, 'formula_text': 'E = ∫ V·I dt; E ≈ V_nom·Q', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-4.3', 'name': 'Laju C: `C-rate = I / Q_rated`; `t ≈ 1/C-rate` jam', 'source': 'BU-402 Tabel 1; BU-105', 'range': 'Relatif terhadap kapasitas terukur pada kondisi rating', 'status_raw': 'Terverifikasi; waktu nyata lebih pendek pada laju tinggi', 'confident': False, 'formula_text': 'C-rate = I / Q_rated; t ≈ 1/C-rate', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-4.4', 'name': 'Energi spesifik `e_m = E/m` (Wh/kg); densitas energi `e_V = E/Vol` (Wh/L)', 'source': 'BU-105', 'range': 'Perbandingan hanya setara level: sel vs sel, paket vs paket', 'status_raw': 'Terverifikasi definisi; nilai kimia spesifik hanya dari datasheet terbuka', 'confident': False, 'formula_text': 'e_m = E/m; e_V = E/Vol', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-4.5', 'name': 'SoC dan DoD: `SoC = Q_sisa/Q_ref`; `DoD = ΔQ/Q_ref`; bila mulai penuh `DoD = 1 − SoC`', 'source': 'BU-105 (SoC); ringkasan terbuka SoC/DoD', 'range': '`Q_ref` harus didefinisikan: nominal, aktual, atau jendela pakai', 'status_raw': 'Terverifikasi definisi; SoC adalah estimasi, bukan besaran terukur langsung', 'confident': False, 'formula_text': 'SoC = Q_sisa/Q_ref; DoD = ΔQ/Q_ref; DoD = 1 − SoC', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-4.6', 'name': 'Umur siklus dan siklus penuh ekuivalen (EFC)', 'source': 'BU-808 Tabel 2 (melalui salinan terbuka); BU-105 SoH', 'range': 'Sangat tergantung kimia, DoD, suhu, tegangan cas, laju C', 'status_raw': 'Konsep terverifikasi; angka tabel bersifat tren umum, bukan janji sel tertentu', 'confident': False, 'formula_text': None, 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-4.7', 'name': 'Resistansi internal: `V_term = V_oc − I·R_int` (lepas); `ΔV = I·R_int`; `P_rugi = I²·R_int`', 'source': 'BU-105 (tegangan turun karena resistansi internal dan SoC); hukum Ohm', 'range': 'Model linier sesaat pada SoC/suhu/umur tertentu; R berubah terhadap ketiganya', 'status_raw': 'Terverifikasi model; bedakan resistansi AC 1 kHz vs DC', 'confident': False, 'formula_text': 'V_term = V_oc − I·R_int; ΔV = I·R_int; P_rugi = I²·R_int', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-4.8', 'name': 'Thermal runaway: neraca panas `m·c_p·dT/dt = Q_gen − Q_diss`; runaway bila pembangkitan panas eksotermik melampaui pembuangan dan mempercepat dirinya', 'source': 'Review terbuka *Processes* 2025, 13, 2499; NREL/OSTI busa pencegah propagasi', 'range': 'Konsep untuk sel litium-ion; ambang suhu spesifik kimia tidak diambil dari tebakan', 'status_raw': 'Konsep terverifikasi; ambang numerik per kimia **tidak tersedia terbuka dalam riset ini**', 'confident': False, 'formula_text': 'm·c_p·dT/dt = Q_gen − Q_diss', 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
    {'code': 'ELEC-4.9', 'name': 'Relevansi IEC 62133-2 dan UN 38.3', 'source': 'IEC Webstore IEC 62133-2:2017+AMD1:2021 (abstrak terbuka); ringkasan sekunder UN 38.3', 'range': 'IEC: sel/baterai litium sekunder portabel tertutup; UN 38.3: kualifikasi transport', 'status_raw': 'Konteks klausul saja; teks penuh IEC berbayar, teks resmi UN tidak dibuka di riset ini', 'confident': False, 'formula_text': None, 'impl': None, 'reason': "status riset bukan persis 'yakin' — di luar cakupan impl yakin, tidak diimplementasikan"},
)

__all__ = ["ENTRIES", "evaluate"] + sorted({e["impl"] for e in ENTRIES if e["impl"]})


def _pos(name, value):
    if value is None or value <= 0:
        raise ValueError(f"{name} harus > 0, dapat {value!r}")
    return value


# --- ELEC-1.1: P = T*omega; T = 9549*P_kW/n_rpm ---------------------------
def shaft_torque_power(power_w=None, torque_nm=None, speed_rpm=None,
                       omega_rad_s=None):
    """Hubungan torsi-daya-kecepatan poros. Beri kecepatan (rpm atau rad/s)
    plus salah satu dari power_w/torque_nm; kembalikan ketiganya."""
    if omega_rad_s is None:
        _pos("speed_rpm", speed_rpm)
        omega_rad_s = 2.0 * math.pi * speed_rpm / 60.0
    else:
        _pos("omega_rad_s", omega_rad_s)
        speed_rpm = omega_rad_s * 60.0 / (2.0 * math.pi)
    if power_w is not None and torque_nm is None:
        torque_nm = power_w / omega_rad_s
    elif torque_nm is not None and power_w is None:
        power_w = torque_nm * omega_rad_s
    elif power_w is not None and torque_nm is not None:
        pass  # keduanya diberikan: kembalikan apa adanya untuk dicek pemanggil
    else:
        raise ValueError("beri power_w atau torque_nm")
    return {"power_w": power_w, "torque_nm": torque_nm,
            "speed_rpm": speed_rpm, "omega_rad_s": omega_rad_s}


# --- ELEC-1.2: P_in 3 fasa dan arus beban penuh -----------------------------
def three_phase_input_current(v_line_v, power_factor, p_out_w=None,
                              efficiency=None, i_line_a=None):
    """P_in = sqrt(3)*V_L*I_L*cos(phi); I_FL = P_out/(sqrt(3)*V_L*eta*cos(phi)).
    Beri p_out_w+efficiency, atau i_line_a."""
    _pos("v_line_v", v_line_v)
    if not (0.0 < power_factor <= 1.0):
        raise ValueError("power_factor harus dalam (0, 1]")
    if i_line_a is not None:
        p_in_w = math.sqrt(3.0) * v_line_v * i_line_a * power_factor
        return {"p_in_w": p_in_w, "i_line_a": i_line_a}
    _pos("p_out_w", p_out_w)
    if efficiency is None or not (0.0 < efficiency <= 1.0):
        raise ValueError("efficiency harus dalam (0, 1]")
    p_in_w = p_out_w / efficiency
    i_fl_a = p_out_w / (math.sqrt(3.0) * v_line_v * efficiency * power_factor)
    return {"p_in_w": p_in_w, "i_line_a": i_fl_a}


# --- ELEC-1.3: efisiensi dan rugi -------------------------------------------
def motor_efficiency_losses(p_out_w=None, p_in_w=None, efficiency=None):
    """eta = P_out/P_in; P_loss = P_in - P_out. Beri dua dari tiga masukan."""
    given = [x is not None for x in (p_out_w, p_in_w, efficiency)]
    if sum(given) < 2:
        raise ValueError("beri minimal dua dari p_out_w, p_in_w, efficiency")
    if efficiency is not None and not (0.0 < efficiency <= 1.0):
        raise ValueError("efficiency harus dalam (0, 1]")
    if p_in_w is None:
        p_in_w = p_out_w / efficiency
    if p_out_w is None:
        p_out_w = p_in_w * efficiency
    if efficiency is None:
        _pos("p_in_w", p_in_w)
        efficiency = p_out_w / p_in_w
    return {"efficiency": efficiency, "p_in_w": p_in_w, "p_out_w": p_out_w,
            "p_loss_w": p_in_w - p_out_w}


# --- ELEC-1.4: kecepatan sinkron, slip, frekuensi rotor ---------------------
def induction_speed_slip(freq_hz, poles, speed_rpm=None, slip=None):
    """n_s = 120f/p; s = (n_s-n)/n_s; f_r = s*f. Beri speed_rpm atau slip."""
    _pos("freq_hz", freq_hz)
    _pos("poles", poles)
    n_sync_rpm = 120.0 * freq_hz / poles
    if slip is None:
        if speed_rpm is None:
            raise ValueError("beri speed_rpm atau slip")
        slip = (n_sync_rpm - speed_rpm) / n_sync_rpm
    else:
        speed_rpm = n_sync_rpm * (1.0 - slip)
    return {"n_sync_rpm": n_sync_rpm, "speed_rpm": speed_rpm, "slip": slip,
            "rotor_freq_hz": slip * freq_hz}


# --- ELEC-1.5: aliran daya celah udara --------------------------------------
def air_gap_power_split(p_ag_w, slip, n_sync_rpm=None, omega_sync_rad_s=None):
    """P_cu,r = s*P_ag; P_mech = (1-s)*P_ag; T_e = P_ag/omega_s."""
    if omega_sync_rad_s is None:
        _pos("n_sync_rpm", n_sync_rpm)
        omega_sync_rad_s = 2.0 * math.pi * n_sync_rpm / 60.0
    else:
        _pos("omega_sync_rad_s", omega_sync_rad_s)
    return {"p_ag_w": p_ag_w, "p_cu_rotor_w": slip * p_ag_w,
            "p_mech_w": (1.0 - slip) * p_ag_w,
            "torque_em_nm": p_ag_w / omega_sync_rad_s}


# --- ELEC-1.10: suhu lilitan metode resistansi (tembaga) --------------------
def winding_temp_resistance(r_hot_ohm, r_ref_ohm, t_ref_c, k_const=234.5):
    """T_hot = (R_hot/R_ref)*(T_ref+234,5)-234,5 [degC], lilitan tembaga.
    k_const=225,0 untuk aluminium menurut riset; jangan dicampur."""
    _pos("r_ref_ohm", r_ref_ohm)
    _pos("r_hot_ohm", r_hot_ohm)
    return {"t_hot_c": (r_hot_ohm / r_ref_ohm) * (t_ref_c + k_const) - k_const}


# --- ELEC-3.1: definisi resistansi termal -----------------------------------
def thermal_resistance(power_w=None, delta_t_c=None, theta_c_per_w=None):
    """theta = delta_T/P; delta_T = P*theta. Beri dua dari tiga masukan."""
    given = [x is not None for x in (power_w, delta_t_c, theta_c_per_w)]
    if sum(given) < 2:
        raise ValueError("beri minimal dua dari power_w, delta_t_c, theta_c_per_w")
    if theta_c_per_w is None:
        _pos("power_w", power_w)
        theta_c_per_w = delta_t_c / power_w
    if delta_t_c is None:
        delta_t_c = power_w * theta_c_per_w
    if power_w is None:
        _pos("theta_c_per_w", theta_c_per_w)
        power_w = delta_t_c / theta_c_per_w
    return {"power_w": power_w, "delta_t_c": delta_t_c,
            "theta_c_per_w": theta_c_per_w}


# --- ELEC-3.3: jaringan termal seri heatsink --------------------------------
def junction_temp_heatsink_series(power_w, t_ambient_c, theta_jc, theta_cs,
                                  theta_sa):
    """Tj = TA + P*(thetaJC+thetaCS+thetaSA), plus suhu simpul antara."""
    t_sink_c = t_ambient_c + power_w * theta_sa
    t_case_c = t_sink_c + power_w * theta_cs
    t_junction_c = t_case_c + power_w * theta_jc
    return {"t_junction_c": t_junction_c, "t_case_c": t_case_c,
            "t_sink_c": t_sink_c,
            "theta_total_c_per_w": theta_jc + theta_cs + theta_sa}


# --- ELEC-3.4: heatsink yang dibutuhkan -------------------------------------
def required_heatsink_theta_sa(power_w, t_ambient_c, tj_max_c, theta_jc,
                               theta_cs):
    """thetaSA,maks = (TJ,maks-TA)/P - thetaJC - thetaCS.
    Hasil <= 0 berarti tidak ada heatsink pasif yang cukup."""
    _pos("power_w", power_w)
    theta_sa_max = (tj_max_c - t_ambient_c) / power_w - theta_jc - theta_cs
    return {"theta_sa_max_c_per_w": theta_sa_max,
            "passive_heatsink_possible": theta_sa_max > 0.0}


# --- ELEC-3.5: Tj dari suhu case (heatsink efisien saja) --------------------
def junction_temp_from_case(power_w, t_case_c, theta_jc):
    """Tj = TC + P*thetaJC. Hanya sah bila hampir semua panas lewat case."""
    return {"t_junction_c": t_case_c + power_w * theta_jc}


# --- ELEC-3.9: derating daya linear vs suhu ---------------------------------
def power_derating_linear(t_c, tj_max_c=None, theta_c_per_w=None,
                          p_rating_w=None, t_ref_c=None,
                          derate_w_per_c=None):
    """PD,maks(T) = (TJ,maks-T)/theta, atau PD,rating - derate*(T-Tref)
    (di bawah Tref rating penuh). Faktor derating = 1/theta."""
    out = {}
    if tj_max_c is not None and theta_c_per_w is not None:
        _pos("theta_c_per_w", theta_c_per_w)
        out["p_max_w"] = (tj_max_c - t_c) / theta_c_per_w
        out["derate_w_per_c"] = 1.0 / theta_c_per_w
    elif p_rating_w is not None and t_ref_c is not None \
            and derate_w_per_c is not None:
        out["p_max_w"] = p_rating_w if t_c <= t_ref_c else \
            p_rating_w - derate_w_per_c * (t_c - t_ref_c)
        out["derate_w_per_c"] = derate_w_per_c
    else:
        raise ValueError("beri (tj_max_c, theta_c_per_w) atau "
                         "(p_rating_w, t_ref_c, derate_w_per_c)")
    return out



def _not_checked_reason(entry):
    """Reason not_checked; entri belum yakin selalu diawali frasa perintah."""
    reason = entry["reason"] or "rumus belum terverifikasi"
    if not entry["confident"] and "rumus belum terverifikasi" not in reason:
        reason = "rumus belum terverifikasi — " + reason
    return reason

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
        return {"status": "not_checked", "code": entry["code"],
                "reason": _not_checked_reason(entry)}
    return {"status": "ok", "code": entry["code"],
            "value": globals()[entry["impl"]](**kwargs)}
