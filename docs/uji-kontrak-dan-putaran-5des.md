# Uji 5 Des 2026 — kontrak masuk putaran kerja, kontrak dari Read, label sketsa, tebal dinding

Dokumen ini mencatat apa yang dijalankan untuk perintah susulan PR #90/#91, apa hasilnya, dan apa yang **belum**
selesai. Angka di sini hanya dari keluaran yang benar-benar dijalankan; tidak ada yang ditulis sebagai "lulus"
tanpa jejaknya.

Acuan yang diminta: `specs/perintah-freebuff-uji-tangga-1-enclosure-5des.md` (versi gabungan solver+UI). **Berkas
itu tidak ada di repo** (`specs/` berisi `aturan-desain-idris.md` dan `perintah-manus-uji-nosel-roket.md`), jadi
yang dipakai: `specs/aturan-desain-idris.md` no. 4 dan 11, ditambah teks perintah itu sendiri.

## Isi per bagian

| Bagian | Cabang | Inti |
|---|---|---|
| 1 | `solver/contract-into-work-loop` | `mismatch` menjadi cek merah di putaran kerja; Claude menulis ulang resep; tidak pernah `needs_input` |
| 2 | `solver/contract-from-claude-read` | kontrak diisi dari `features` tahap Read (dengan `quote`), regex tetap cadangan + pemeriksa silang |
| 3 | `solver/sketch-labels-only` | `sketch_numbers_ok` hanya memeriksa label ukuran (`<text>` / `data-dim`) |
| 4 | `solver/assume-wall-not-ask` | `wall_t` diasumsikan dari sumber bernama; pertanyaan tampil di samping hasil |
| 5 | `studio/ai-today-from-api` | "AI today: n / 300" dari `calls_today`; timer dari `elapsed_s` |

Urutan merge: #90 → Bagian 1 → 2 → 3 → 4 (solver), lalu #91 → Bagian 5 (Studio). Tiap cabang berbasis `main`
dan ditumpuk pada bagian sebelumnya, jadi diff-nya menyusut sendiri setelah induknya di-merge.

## Jalan brief enclosure (fixture Claude)

Brief yang dijalankan: *"Design a 80 x 50 x 30 mm aluminium enclosure with R5 outer corners, a Ø15 mm through hole
centered 20 mm from the short edge and 25 mm from the other datum, an internal pocket, and four corner fastener
holes. Use AlMgSi 1 F31."* — kata per kata dari brief Manus.

**Brief disederhanakan.** Versi pertama dokumen ini menjalankan brief lain (100 x 60 x 40 mm, pocket 40 x 20, lubang
M6 di sudut): teks Manus persis tidak tersedia di host itu, jadi yang dipakai brief yang lebih mudah dibaca mesin —
dan itu bukan brief yang diuji tim solver. Bagian ini sekarang memakai brief Manus persis; brief yang disederhanakan
tetap disebut di sini supaya bedanya tidak hilang.

1. **Kontrak dari tahap Read** (fixture Claude):

   - `dimensions`: 80 × 50 × 30 mm, ketiganya `given` dengan satu quote `80 x 50 x 30 mm`;
   - `holes`: 1 lubang Ø15 di x 20, y 25, label `assumed`: "20 mm dari sisi pendek dan 25 mm dari datum lain" adalah
     datum yang ditafsirkan kode, dan alasan tafsirnya ikut ditulis di baris itu;
   - `patterns`: 4 lubang sudut, quote `four corner fastener holes`;
   - `pockets`: 1; `fillets`: R5, quote `R5 outer corners`;
   - `material`: AlMgSi1 F31, quote `AlMgSi 1 F31` — verbatim. Versi pertama menulis quote `AlMgSi1 F31`, yang tidak
     ada di brief.

2. **Kontrak dari aturan cadangan** (tanpa AI) memberi baris yang sama dengan quote verbatim. Tes
   `tests/test_contract_exact_briefs.py` memeriksa kedua jalur untuk keempat brief fixture: enclosure Manus, nosel
   polos, nosel lengkap, dan satu brief Bahasa Indonesia.

3. **Putaran kerja.** Resep Manus (dua Ø15 di ±20, 0) → putaran 1 `mismatch` dengan lima item: `hole position`
   ("the brief states Ø15 at (20, 25); the recipe has no hole there"), `hole pattern` (4 sudut, resep 0),
   `hole count` (5 vs 2), `pocket`, dan `fillet`. Resep yang ditulis ulang (1 lubang di (20, 25), 4 lubang Ø6 di
   sudut, pocket internal, fillet R5) → `contract=ok` pada putaran 2.

   - Tanpa kernel: status `not_checked`, 2 putaran, ukuran `unmeasured`.
   - Dengan jalur kernel server: resep itu belum bisa dibangun (`cut` dan fillet belum ada di kernel), jadi job
     berhenti `not_finished` **dengan alasan kernel**, bukan karena kontrak. PR `infra/cad-worker-cut-and-hole` dan
     `infra/cad-worker-fillet-revolve` menutup bagian itu, dan laporan di sana memuat jalannya brief persis sampai
     `done`.

4. **`wall_t`.** Brief tidak menyebut tebal dinding dan tidak menyebut proses → `wall_t = 3 mm`, label `assumed`,
   sumber `idris.enclosure.wall_default` (tabel IDRIS dengan id, basis, dan status guideline; bukan halaman handbook
   yang tidak pernah diverifikasi). Pertanyaan tetap ada di
   `questions` dengan `blocking: false`, dan `calculate` berstatus `done`; `job_state` dengan satu pratinjau =
   `done`, bukan `needs_input`.

5. **Pratinjau rusak sebelum/sesudah Bagian 3.** Empat pratinjau bergaya job `bd1492ae37bd` (koordinat 66/92,
   viewBox 320×200, stroke 1,5, label di angka basis):

   - sebelum (pemeriksa lama, semua angka SVG): **4 dari 4 "rusak"**;
   - sesudah (hanya label ukuran): **0 dari 4 rusak**, label `100 mm`/`60 mm` diterima.

   Catatan: data job `bd1492ae37bd` tidak ada di host ini (`rounds_data/` tidak memuat job itu), jadi empat frame
   itu direkonstruksi dari catatan kegagalan di `docs/uji-enclosure-kontrak-5des.md` baris 18. Angka sebelum/sesudah
   dihitung dari frame yang sama.

## Yang belum selesai / batas

- **Kernel server belum bisa cut-extrude**, jadi pocket internal tidak bisa dibangun di jalur server; jalur
  Studio (kernel browser) yang bisa. Job dengan pocket akan berhenti `not_finished` dengan alasan itu sampai
  fitur kernel ditambahkan.
- **Tidak ada kunci provider AI di host ini**, jadi seluruh pembacaan memakai fixture Claude; panggilan model
  sungguhan tidak dijalankan di sini.
- **Tidak ada Chromium lokal**, jadi spec Playwright Studio Bagian 5 ditulis dan dicek sintaksnya
  (`node --check`), tetapi tidak dijalankan di host ini; ia berjalan di CI "Studio browser specs (Playwright)".
- **Sumber tebal dinding enclosure** (dulu): `Machinery's Handbook, 31st ed.` disebut tanpa nomor halaman, jadi
  angkanya tidak bisa ditelusuri. Bagian 3 (5 Des 2026) menggantinya dengan `idris.enclosure.wall_default` di
  `physics/dfm_rules.py`; setiap baris `wall_t` assumed sekarang membawa `idris_table` dengan id yang juga muncul di
  `source`, dan tes `tests/test_wall_source.py` menolak rujukan handbook tanpa halaman di jalur ini.
- **Spec acuan tidak ditemukan** seperti disebut di atas.
