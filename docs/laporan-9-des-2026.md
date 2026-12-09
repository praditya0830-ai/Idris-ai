# Laporan 9 Desember 2026 — daftar 30 brief yang benar, S1 per part, alur pasak K2

Perintah: Tim solver, 9 Des 2026. Semua bagian 1–4 dikerjakan. 30 brief **tidak** dijalankan (perintah: itu
pekerjaan Manus lewat Studio).

## 1. PR, base, urutan merge, CI

Basis: `main` setelah keempat PR lama di-merge — `9b17d55` (merge #121), `9315b7a` (#122), `5e9c5ac` (#119),
`10ec9cd` (#118). Tidak ada PR yang perlu di-rebase.

| # | branch | base | isi |
|---|---|---|---|
| 1 | `solver/30-briefs-s1-k2` | `main` | Bagian 1–4 di bawah, satu PR |

PR: **#123** (https://github.com/praditya0830-ai/Idris-ai/pull/123), base `main`, satu-satunya PR di urutan merge.

CI: workflow "Seven briefs on the real kernel" (`.github/workflows/e2e-real-kernel.yml`) **hijau** —
run `48416071067`, job `148704372001`, commit `92a2063`. Workflow itu menjalankan
`tests/test_e2e_real_kernel_7.py`, `tests/test_code_path_after_two_rounds.py`, dan `tests/test_briefs_30.py`.
Cek lain pada commit yang sama juga hijau: `unit`, `container`, `Design flow acceptance (Uji 01-05)`,
`FEA worker container`, `Fast solver + API tests`.

Suite lokal: **1772 passed, 21 skipped, 0 failed** (499 s; 21 skip karena CalculiX/gmsh tidak terpasang). Worker:
`node --test tests/*.test.mjs` **87 pass, 0 fail**.

## 2. Bukti `qa/30-brief-inti-target-23des.md` = teks perintah

- Berkas: 30 baris tabel, 54 baris total, `sha256 bb3614b20df8dfdd28c91ade3143e81847602c168d8e60eb91d1ff075b7c5a7f`.
- `tests/fixtures/briefs/inti30-01.txt` … `inti30-30.txt`: satu baris per brief, teks kolom "Brief persis" tanpa
  backtick. `tests/test_briefs_30.py` membandingkan ketiganya karakter per karakter (tabel, berkas, keluaran
  `tools/run_gate_live.py --briefs inti30`).
- Kolom "Hasil yang diharapkan" dibaca runner sebagai ekspektasi. No. 3, 17, 24, 29 diuji: berisi `conflict` atau
  `keputusan berlabel`, dan **tidak boleh** diharapkan `done`.
- Tabel kini punya empat kolom (No, Asal, Brief persis, Hasil yang diharapkan), dan runner menolak baris yang bukan
  empat kolom.

## 3. Tujuh brief (kernel nyata)

| brief | status | putaran | jalur | ukuran terukur | model | sumber resep |
|---|---|---|---|---|---|---|
| k1 braket L | `done` | 1 | fitur | 40 × 40 × 60 mm, t = 3, 2 × Ø9,0 | claude-sonnet-5-5 | **live 9 Des** (rekaman baru) |
| k2 poros 2 in + keyway | `done` | 1 | fitur | Ø50,8 × 254; alur 12,7 × 6,35 × 50,8 | claude-sonnet-5-5 | **live 9 Des** (rekaman baru) |
| k4 Ø200 di pelat 100×60 | `conflict` | 0 | — | — | — | rekaman 7 Des (dijaga, tidak `done`) |
| k6 flange Ø110 / 8×M6 PCD 95 | `done` | 1 | fitur | Ø110 × 8; 8 × Ø6,6 PCD 95; stainless; CNC | claude-sonnet-5-5 | **live 9 Des** |
| s1 gear + housing | `done` | 1 | fitur (assembly) | gear 30 gigi, Ø64 × 20; housing 120 × 80 × 60; irisan 0; celah ≥ 3 mm | — | **tulisan tangan berlabel** (bukan hasil Sonnet) |
| s2 `bikin braket` | `done` | 1 | fitur | L 60 × 40 × 40, volume 11 258,3 mm³, balasan `id` | claude-sonnet-5-5 | **live 9 Des** |
| enclosure 80×50×30 R5 | `done` | 1 | fitur | 80 × 50 × 30, 4×R5, Ø15 di (20, 25), saku, 4 × Ø3,4 | — | **tulisan tangan berlabel** (live gagal, §5) |

Tujuh brief: 6 `done` + 1 `conflict`; 0 lulus palsu. k4 tetap `conflict`; s1 dan enclosure memakai resep tulisan
tangan yang labelnya tertulis di berkas fixture (`recorded_mode`, `note`), jadi tidak dihitung sebagai bukti Sonnet.

### Bagian 2 — S1 per part

- `assembly_contract.parts_of` sekarang memakai `brief_text`: satu brief yang tidak menyebut dua part dengan
  konjungsi adalah **satu part**, walau read memberi dua kata bentuk. `inti30-04` (gusset) diuji: satu part, 7 item.
- `design_pipeline.part_contract` memberi tiap part hanya item miliknya, ditambah asumsi berlabel untuk gear yang
  tidak punya ukuran: 30 gigi, Ø kepala 64, lebar muka 20, sumber ISO 54, dipilih supaya muat di housing
  120 × 80 × 60 dengan celah > 3 mm. Item part lain tidak lagi menolak resep (tes
  `test_a_part_is_judged_only_on_its_own_items`).
- Gear diukur: `contract_check` membaca `measured["gear"]` (30 gigi, Ø kepala 64) dan `shape gear` lulus hanya bila
  outline tengah punya gigi terpisah. Hasil kernel: 30 gigi, Ø kepala 64,0, Ø kaki 55,0.
- `design_gate` menaikkan item tiap part ke `checks` dan `built` = jumlah part yang selesai, jadi assembly tidak
  lagi tampil "0 of 0".

### Bagian 3 — alur pasak K2

- `measure.mjs`: bila luar part adalah silinder (poros), material terbuang = **stok bulat − part**, bukan komplemen
  bbox. Empat slab sudut bbox yang dulu menelan alur pasak tidak dilaporkan lagi.
- `meshSolids` menghitung bbox tiap solid sisa dari vertex mesh (boundingBox boolean bisa bergeser setengah kotak).
- Tes worker: poros Ø50,8 × 254 dengan alur 12,7 × 6,35 × 76,2 → **12,7 / 6,35 / 76,2 mm**, toleransi ±1 %.
- `contract_check._keyway`: "sempit" dinilai terhadap panjang blok, bukan batas tetap 8,5 mm, jadi key 1/2 in
  (12,7 mm) pada poros 2 in dikenali.
- K2 persis: `done`; alur terukur 12,7 × 6,35 × 50,8 (sesuai asumsi 2 in di resep live).

## 4. Biaya

Dari `usage` sebelum/sesudah tiap brief (`tools/run_gate_live.py`, kolom `cost_usd`):

| brief live 9 Des | status | putaran | biaya USD |
|---|---|---|---|
| enclosure | `not_finished` | 12 | 0,2104 |
| k1 | `done` | 1 | 0,0060 |
| k2 | `done` | 1 | 0,0041 |
| k6 | `done` | 1 | 0,0072 |
| s2 | `done` | 1 | 0,0027 |
| s1 | dihentikan | — | tidak tercatat |
| **total** | | | **0,2304** |

`ai_budget.usage()` hari ini: `calls_today 0`, `estimated_cost_usd_today 0` — ledger `ai_budget` tidak mencatat
panggilan yang dibuat `run_gate_live` di proses ini, jadi angka di atas diambil dari selisih usage per brief, bukan
dari ledger. Run 30 brief 8 Des mencatat 0,2154 USD (8 brief sempat berjalan).

## 5. Yang belum selesai, dan sebab teknisnya

1. **S1 live tidak menghasilkan resep.** Satu panggilan model terbuka lebih dari 10 menit (koneksi TCP ke
   `api.anthropic.com` aktif, CPU 0), lalu dihentikan pada menit 10:30. Tidak ada jawaban yang bisa direkam. Fixture
   S1 karena itu memakai resep tulisan tangan berlabel, dan tes kernel membuktikan 2 part, 30 gigi, irisan 0,
   celah ≥ 3 mm.
2. **Enclosure live gagal.** Sonnet + eskalasi Opus menulis 12 putaran; yang terbangun 1 solid tanpa saku, tanpa
   lubang, tanpa R5 (`not_finished`, 0,2104 USD). Fixture enclosure tetap resep contoh tulisan tangan berlabel; itu
   bukan bukti Sonnet bisa.
3. **30 brief tidak dijalankan.** Perintah melarangnya (Manus lewat Studio). Daftar, fixture, dan ekspektasinya
   sudah benar dan teruji; `python tools/run_gate_live.py --briefs inti30` siap dipakai.
4. **`ai_budget` tidak melihat biaya run ini.** Penyebab: `run_gate_live` memanggil `llm` langsung, dan ledger
   `ai_budget` hanya diperbarui jalur aplikasi. Biaya per brief tetap dilaporkan dari usage; menyambungkan ledger
   ke jalur ini belum dikerjakan.
