# Uji enclosure 5 Des 2026: kontrak brief sebelum recipe valid

**Commit yang diuji:** `2e7aa0a` (merge #85–#89), `main`, sama dengan yang dilayani live saat uji.
**Cabang kerja:** `solver/brief-contract-enclosure`.
**Aturan yang dipakai:** `specs/aturan-desain-idris.md` — no. 3 (label angka), no. 5 (fitur CAD dan hasil kernel),
no. 10 (pratinjau bukan hasil), no. 11 (putaran kerja tanpa hasil sebagian).

## Bukti sebelum (uji 5 Des, commit `2e7aa0a`)

1. Brief meminta material **AlMgSi 1 F31**. Recipe mencatat material kosong dan `material_unknown: true`:
   `design_flow.py` hanya mengenali kata seperti "aluminium", jadi "AlMgSi 1 F31" tidak cocok dan material jatuh
   ke `None`.
2. Brief meminta **satu lubang Ø15 di (20, 25)** dan **empat lubang pengikat di sudut**. Recipe hanya memuat
   **dua lubang Ø15 di (±20, 0)**, tanpa lubang sudut. Tidak ada langkah yang membandingkan recipe dengan brief;
   validator di `feature_recipe.py` hanya memeriksa struktur dan keterbangunan.
3. Status varian `not_checked` dengan `exportable: false`, tetapi payload juga mencatat `built: true, ok: true`.
   UI sempat menampilkan "failed" sebelum "not checked".
4. Preview varian 1, 2, 4, dan 5 membawa `sketch_error` dengan angka yang tidak ada di design basis.

## Sesudah: apa yang berubah

### Bagian 1 — kontrak brief dibandingkan dengan recipe (`brief_contract.py`)

`brief_contract.from_brief(brief, read_out)` membangun kontrak dari kata-kata brief saja: material (lewat
`materials.py`), dimensi bernama, lubang eksplisit (diameter, posisi, jumlah), pola lubang sudut, pocket, fillet.
Setiap baris menyimpan kutipan brief yang menjadi asalnya.

`brief_contract.compare(contract, steps, material=...)` membandingkan kontrak dengan recipe secara deterministik —
tanpa panggilan AI. Hasilnya salah satu dari:

- `ok` — setiap fitur yang brief sebut ada di recipe dengan angka yang sama;
- `mismatch` — recipe adalah part yang berbeda (posisi/jumlah lubang, material, pocket, fillet);
- `unverified` — pola sudut diminta, tetapi outline recipe bukan persegi sehingga polanya tidak bisa dibuktikan;
- `not_stated` — brief tidak menyebut fitur yang bisa dibandingkan (perilaku lama dipertahankan).

`design_ladder._features_result` menuliskan hasilnya ke `cad.recipe_status`, `recipe_validated`, `contract`, dan
`brief_contract`. Sebuah `mismatch` membuat `ok: false`, menambah pertanyaan `recipe_mismatch`, dan job berakhir
`needs_input` — recipe tetap terlihat (dengan alasan) tetapi tidak pernah disebut valid atau exportable.

Tes: `tests/test_brief_contract.py` (enclosure dengan recipe salah → `mismatch`; recipe yang sesuai → `ok`;
material tak dikenal → `mismatch`; pocket/fillet yang hilang → `mismatch`; repair instruction tidak dibaca sebagai
fitur brief).

### Bagian 2 — material dari frasa brief (`materials.py`, `design_flow.py`)

`materials.py` sekarang mengenali `AlMgSi1`, `AlMgSi 1`, `AlMgSi 1 F31`, `EN AW-6082`, `EN AW-6082 T6`,
`3.2315` (EN 10027-2) — semuanya satu paduan yang sama, dengan sumber EN 573-3 (komposisi) dan EN 515
(temper F31 = T6). `design_flow._material_row` memakai tabel itu lebih dulu, lalu kata-kata biasa sebagai
cadangan, dan membaca hasilnya sebagai `material_label: "given"` beserta `material_grade`,
`material_standard`, `material_source`.

Material yang tetap tidak dikenali tetap `None` dengan `material_text` dipertahankan. Inconel 718 dikenali
sebagai grade (tabel tidak punya baris family/density untuknya), jadi `material` tetap `None` — bukan diganti
S235 atau aluminium.

### Bagian 3 — status dipisah (`variant_status.py`, `design_flow.py`, `design_job.py`)

Setiap varian dan job sekarang membawa enam status, masing-masing dari buktinya sendiri:

| field | artinya |
| --- | --- |
| `preview_ready` | ada pratinjau normal (`preview.state == "ok"`), bukan pratinjau rusak |
| `recipe_validated` | kontrak brief cocok dengan recipe (`true`/`false`/`null` bila belum dibangun) |
| `geometry_built` | **kernel** menghasilkan solid; `built: true` dari recipe saja tidak cukup |
| `geometry_measured` | kernel mengukur angka yang dibandingkan dengan ukuran given |
| `dfm_status` | `pass` / `fail` / `not_checked` / `unavailable` |
| `fea_status` | `pass` / `fail` / `needs_input` / `not_checked` / `unavailable` |

`geometry_built` hanya `true` bila ada bukti kernel: `kernel.state/solid/volume`, atau putaran kerja yang
benar-benar berjalan (`work_loop.status` `done`/`not_finished` dengan hitungan cek). Varian yang dibangun tanpa
kernel tetap `geometry_built: false` dengan alasannya di `status_why`.

Tahap yang hanya berakhir `not_checked` sekarang ditampilkan `not_checked`, bukan `done`
(`design_flow._stage_rows`).

Tes: `tests/test_status_split.py`.

### Bagian 4 — pratinjau rusak (`design_flow.py`, `index.html`)

Pratinjau yang lahir hanya karena sketsa gagal sekarang `state: "broken"`, `broken: true`,
`label: "Preview rusak — bukan hasil"`, dengan `sketch_error` dan `reason` yang ditampilkan. Outline tetap
digambar pada angka design basis supaya engineer melihat sesuatu, tetapi pratinjau itu tidak dihitung sebagai
`preview_ready`, dan job yang hanya punya pratinjau rusak berakhir `failed` dengan alasannya.

Tes: bagian Part 4 di `tests/test_status_split.py`; UI di repo `Idris-studio` (lihat PR terpisah).

### Bagian 5 — bukti

- `python3 -m pytest -q` di pohon ini: **1469 passed, 11 skipped, 0 failed** (567.93 s).
- 11 skip adalah `CalculiX and gmsh are not installed on this machine` (`tests/test_fea_*.py`).
- 22 tes baru: `tests/test_brief_contract.py` dan `tests/test_status_split.py`.

## Keputusan yang diambil tanpa bertanya

Urutan prioritas: kebenaran angka, lalu kejelasan, lalu keluasan fitur.

1. **Kontrak hanya dari brief.** `design_ladder.design` membaca paragraf pertama pesan (brief engineer), bukan
   nama konsep atau temuan cek visual yang ditambahkan mesin. Tanpa ini, "fillet missing" dari cek visual menjadi
   "brief meminta fillet" dan recipe yang benar terlihat salah.
2. **Mismatch tidak jatuh ke rung kode.** Recipe itu bisa dibangun, hanya part yang salah. Menulis ulang lewat
   kode AI akan menyembunyikan masalahnya; recipe disimpan, ditandai `mismatch`, dan job menunggu engineer.
3. **Cakupan kontrak:** material, lubang eksplisit (diameter/posisi/jumlah), pola sudut, pocket, fillet. Dimensi
   hanya dibandingkan bila role yang sama muncul di recipe dengan nilai berbeda; brief tanpa fitur → `not_stated`
   sehingga perilaku lama tidak berubah tanpa alasan.
4. **Pola sudut tanpa outline persegi → `unverified`, bukan lulus.** Tidak bisa dibuktikan bukan berarti benar.
5. **Alias material dari sumber, bukan tebakan.** EN 573-3, EN 515, EN 10027-2 (3.2315). Inconel tetap tanpa
   family karena tabel IDRIS tidak punya barisnya.
6. **`geometry_built` hanya dari kernel.** Recipe yang "built" tidak pernah menjadi solid.
7. **Pratinjau rusak tetap digambar** (agar tidak ada viewport kosong) tetapi berlabel rusak dan tidak dihitung
   sebagai pratinjau siap.
8. **Satu tes lama diubah:** `tests/test_empty_previews_say_why.py` menegaskan semua pratinjau `state == "ok"`,
   termasuk outline yang membawa `sketch_error`. Itu justru bug yang Bagian 4 perbaiki (aturan 10), jadi
   assertion-nya diganti: pratinjau rusak dihitung terpisah dan wajib berlabel `preview rusak` dengan alasannya.
9. **UI di repo `Idris-studio`** karena Studio bukan bagian dari repo solver; API menyediakan keenam field dan
   UI membacanya (PR terpisah, ditautkan di PR ini).

## Yang belum dikerjakan PR ini

- Deploy `cad_worker` ke Cloud Run, `IDRIS_CAD_WORKER_URL`/`IDRIS_CAD_WORKER_TOKEN`, `/health` worker dan smoke
  kubus 50 mm — tugas Arya sesuai `cad_worker/DEPLOY.md`; tidak ada konfigurasi deploy atau Secrets yang diubah.
- Uji dengan Claude sungguhan tidak dijalankan di sesi ini (tidak ada kunci provider). Tes memakai reader
  fallback deterministik dan recipe fixture; tidak ada hasil AI yang diklaim.
- Tampilan Studio tidak dilihat di browser (tidak ada Chromium lokal); yang dijalankan adalah tes node atas
  `index.html` yang dikirim dan CI Playwright.

## Cara mengulang

```bash
python3 -m pytest -q                       # suite penuh
python3 -m pytest -q tests/test_brief_contract.py tests/test_status_split.py
node tests/s33-variant-status.test.mjs     # di repo Idris-studio
```
