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

Brief yang dijalankan: *"Design an aluminium enclosure 100 x 60 x 40 mm in AlMgSi 1 F31, one Ø15 hole at (20, 25),
four M6 mounting holes at the corners, and an internal pocket 40 x 20 mm."*

1. **Kontrak dari tahap Read** (fixture, karena tidak ada kunci provider di host ini):

   - `holes`: 1 lubang Ø15 di (20, 25), quote `one Ø15 hole at (20, 25)`, sumber `read by claude`;
   - `patterns`: 4 lubang sudut Ø6, quote `four M6 mounting holes at the corners`, sumber `read by claude`;
   - `pockets`: 1; `bolt_patterns`/`flanges` kosong; `dropped_features` kosong;
   - material: `AlMgSi1 F31`, EN 573-3 (komposisi) + EN 515 (temper F31 = T6).

2. **Putaran kerja.** Resep Manus (dua lubang Ø15 di ±20, 0, tanpa lubang sudut, tanpa pocket) → putaran 1
   `contract=mismatch`. Yang dikirim ke Claude adalah item kontraknya sendiri, misalnya:
   *"the brief states Ø15 at (20, 25); the recipe has no hole there"* dan *"the brief asks for 4 hole(s) at the
   corners"*. Putaran 2 dengan resep fixture (1 lubang di (20, 25), 4 lubang Ø6 di sudut, pocket internal 40 × 20)
   → `contract=ok`, **2 putaran**.

   Dua jalur dijalankan, dan hasilnya berbeda karena kemampuan kernel, bukan karena kontrak:

   - **tanpa kernel** (kontrak deterministik): status `not_checked`, 2 putaran, kontrak `ok`, ukuran
     `unmeasured` — persis aturan pada perintah Bagian 1 ("ukuran geometri berstatus `not_checked`").
   - **dengan jalur kernel server**: resep yang cocok kontrak **tidak bisa dibangun** server, karena kernel
     server belum punya cut-extrude: `step pocket_b (push): the server kernel cannot extrude with op 'cut'`. Jadi
     job berakhir `not_finished` dengan alasan itu, bukan `done`. Ini batas kernel yang jujur dilaporkan, bukan
     kontrak yang gagal.

3. **`wall_t`.** Brief tidak menyebut tebal dinding dan tidak menyebut proses → `wall_t = 3 mm`, label `assumed`,
   sumber `Machinery's Handbook, 31st ed.` (lihat catatan batas di bawah). Pertanyaan tetap ada di
   `questions` dengan `blocking: false`, dan `calculate` berstatus `done`; `job_state` dengan satu pratinjau =
   `done`, bukan `needs_input`.

4. **Pratinjau rusak sebelum/sesudah Bagian 3.** Empat pratinjau bergaya job `bd1492ae37bd` (koordinat 66/92,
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
- **Sumber tebal dinding enclosure**: `Machinery's Handbook, 31st ed.` disebut tanpa nomor halaman; IDRIS tidak
  memverifikasi halaman itu. Tabel `physics/dfm_rules.py` tetap dipakai lebih dulu saat proses dan material
  disebut.
- **Spec acuan tidak ditemukan** seperti disebut di atas.
