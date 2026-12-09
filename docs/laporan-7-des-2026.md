# Laporan 7 Desember 2026 — empat bagian Tim solver

Base: `main` = `61ab336` (setelah #115, #116, #117). Rantai PR: #118 (PR 1) → #119 (PR 2) → PR 3 → PR 4.

## 1. Ringkasan

| Bagian | Diminta | Keadaan |
|---|---|---|
| PR 1 | skema ketat + kosakata baru di builder | **selesai**, PR #118 (`d05dc4a`) |
| PR 2 | prompt resep dari skema server + umpan balik + penilai | **selesai**, PR #119 (`a0dc38c`) |
| PR 3 | jalur kode setelah 2 putaran resep fitur gagal | pipeline di #119, harness CI di PR 3 (`f057d10`) |
| PR 4 | rekam ulang 7 brief + jalankan 23 brief sisa | **sebagian**: 7 brief direkam lewat replay, 23 brief **tidak bisa dijalankan** (kredit Anthropic habis) |

Suite penuh: **1760 passed, 19 skipped, 0 failed** (502 s), `--ignore=tests/test_design_features_e2e.py`.
E2E kernel nyata (worker lokal `replicad 1.2.1 / OpenCascade`): **8 passed**.

## 2. PR 1 — skema ketat dan kosakata yang lebih kaya

Satu `STEP_SCHEMA` di `cad_worker/builder.mjs` (dan salinannya `cad_worker/schema.json`, dijaga tes node supaya tidak basi) dengan:

* parameter tak dikenal ditolak dengan pesan yang menyebut nama yang benar (`unknown parameter "holeDiameter" for step "hole"; did you mean "d"?`) — pesan k6 persis seperti contoh di order;
* `hole`/`pattern` punya `axis` dan `origin`; `pattern` punya `pcd` untuk lingkaran baut;
* `sketch` punya `origin` (offset bidang); `fillet`/`chamfer` punya `edges` + `near` (`top`/`bottom`/`vertical`/`all`);
* `cut` punya `from: "top"`;
* setiap langkah mengembalikan `built` dan server merangkumnya di `built_summary`;
* `/capabilities` menyajikan `schema`.

`npm test` di `cad_worker`: 75 tes, 0 failed (`worker.test.mjs` 34 pass).

## 3. PR 2 — resep diberi skema server, penilai melihat yang diukur kernel

Akar "0 dari 7 done" ada dua, keduanya ditemukan dari run live:

1. **`faces` hilang di jalan.** Worker menjawab `{"faces": {cylinders, planes, angles, bolt_circles, ...}}`, sementara penilai membaca `measured["cylinders"]`. `cad_worker_client._flat()` sekarang mengangkat blok itu; tanpa ini tidak ada satu pun silinder, bidang atau PCD yang sampai ke hakim.
2. **Baris yang tak mungkin lulus.** Baris `flange` tanpa diameter sendiri memformat `None` dengan `:g` → `TypeError` → baris itu `not_checked` selamanya.

Yang berubah:

* prompt resep dibangun dari `/capabilities` + alias per langkah + tiga resep terbukti (`cad_worker/examples/proven_recipes.json`), bukan daftar tulisan tangan;
* umpan balik memuat langkah yang dibangun, error kernel, nilai diminta vs diukur, dan item yang belum dicek;
* resep identik ditolak (`round N is the same recipe as round M`) tanpa build, tetap dihitung satu putaran;
* ukuran yang ikut di parameter langkah menjawab item kontraknya (`depth`, `d`, `pcd`), dan id `satisfies` yang bukan milik kontrak tetap ditolak dengan daftar id-nya;
* penilai membaca PCD bolt circle, mengukur baris `feature` berlubang dari lubang yang ada, memakai sisi kotak terbesar untuk flange tanpa Ø, dan menerima "stainless steel" untuk "stainless";
* `material`/`process` kosong diisi kata kontrak sendiri; "not stated in the contract" diperlakukan kosong;
* `planeShift` XZ dibetulkan (normal XZ = −Y): braket L sebelumnya mendarat di y = −80..−40;
* `tools/run_gate_live.py` (perekam live) dengan mode `--replay-run`: menjalankan ulang bacaan + resep terekam pada pipeline sekarang, tanpa satu pun panggilan model.

Tes baru: `tests/test_recipe_prompt_and_feedback.py`, `tests/test_judge_measurement_sources.py`, `cad_worker/tests/examples.test.mjs`, tes `_flat()`.

## 4. PR 3 — jalur kode setelah dua putaran resep fitur gagal

* Putaran 3 memakai jalur kode **hanya** bila `ask_code` tersedia (runner dikonfigurasi) dan build+writer nyata; replay/injeksi tes tidak masuk jalur kode.
* Jawaban kode wajib punya `satisfies` untuk setiap item kontrak, `params` bernama yang terhubung ke id item, `missing_features`, dan `why`; kode dijalankan di runner terisolasi, lalu **diukur dan dihakimi hakim yang sama**.
* Label UI: `path: "code"`, `label: "part kode"`, `code_reason` berisi alasan eskalasinya.
* Tanpa `IDRIS_CODE_RUNNER_URL`: `needs_feature` dengan alasan, bukan kode di browser.
* Dua jawaban kode yang ditolak berhenti sebagai `needs_feature` dengan pesan penolakannya (sebelum ini 12 putaran habis pada penolakan yang sama).
* Fitur yang kurang dicatat di `docs/fitur-studio-yang-kurang.md` + `.json`.
* CI e2e menjalankan runner lokal (:8090) + stand-in metadata (:8079), dan `tests/test_code_path_after_two_rounds.py` (6 tes) mengunci perilaku di atas.

## 5. PR 4 — tujuh brief di kernel nyata

### Hasil per brief

| brief | harapan order | hasil | putaran | model | biaya |
|---|---|---|---|---|---|
| k1 braket L | `done` | **done** (live, 16.6 s) | 1 | Sonnet | $0.0062 |
| k2 poros keyway | `done` | akses kredit habis di putaran 3 | 3 (2 fitur + 1 kode) | Sonnet → Opus | $0.0362 |
| k4 pelat Ø200 di pelat 100×60 | `conflict` | **conflict** (dijaga, tidak dibuat `done`) | 0 | Sonnet | — |
| k6 flange Ø110 / 8×M6 PCD 95 | `done` | **done** (replay resep live setelah perbaikan penilai: pattern PCD 95, 8 lubang terukur) | 1 | Sonnet | $0.1294 + $0.1347 (dua run 12 putaran sebelum perbaikan) |
| s2 braket | `done` | **done** (replay; bentuk profil 60×40×40, bukan balok penuh) | 1 | Sonnet | — |
| enclosure 80×50×30 R5 | `done` | `not_finished`: 4 putaran build, tetapi tidak ada R5, tidak ada saku, 0 dari 4 lubang sudut | 4 | Sonnet | — |
| s1 gear + housing | `done`/`needs_feature` | `not_finished`: rumah 120×80×60 terukur dan `done`, tetapi kontur gear belum punya pemeriksaan dan cek assembly melaporkan dua bagian bersinggungan | 1 | Sonnet | — |

K6 mempertahankan aturan model: `IDRIS_DESIGN_MODEL` (Sonnet) untuk dua putaran pertama, `IDRIS_DESIGN_MODEL_HARD` (Opus) setelah dua penolakan; Haiku tidak dipakai.

### Cara rekaman dibuat

Rekaman live 7 Des berhasil untuk k1, k2, k6. Setelah itu akun Anthropic menjawab:

```
HTTP 400 invalid_request_error: Your credit balance is too low to access the Anthropic API.
```

Jadi tujuh brief tidak bisa ditanya ulang. Fixture direkam ulang lewat **replay** bacaan + resep live pada pipeline sekarang (`recorded_mode: "replay of a live run"`, `recorded_from: <run json>`), dan `expect` adalah hasil replay itu — bukan harapan yang dilunakkan. `recorded_mode` membuat asal-usulnya terbaca di berkasnya.

### Dua puluh tiga brief sisa

**Tidak dijalankan.** Penyebab: kredit Anthropic habis (`HTTP 400`, di atas) sehingga tidak ada satu pun panggilan desain yang bisa dilakukan. Daftar yang dipakai seharusnya `qa/30-brief-inti-target-23des.md`, tetapi berkas itu **tidak ada** di repo maupun di branch mana pun; satu-satunya daftar brief adalah `qa/briefs-100.md`, jadi "23 brief sisa" = brief 08–30 di berkas itu. Perintahnya sudah siap:

```
IDRIS_CAD_WORKER_URL=… IDRIS_CAD_WORKER_TOKEN=… .venv/bin/python tools/run_gate_live.py \
  --briefs-file qa/briefs-100.md --rows 8-30 --rounds 4 --out rounds_data/live-23.json
```

## 6. Yang tidak tercapai, sebab teknis, dan langkah berikutnya

| Item | Ukuran | Sebab |
|---|---|---|
| 23 brief sisa dijalankan | 0 dari 23 | kredit Anthropic habis (`HTTP 400 invalid_request_error`) |
| 7 brief direkam ulang secara live | 3 dari 7 (k1, k2, k6) | idem; sisanya direkam lewat replay |
| enclosure `done` | 4 putaran, 6 item gagal (d4/c1/f1–f4) | resep terekam membangun kotak 80×50×30 tanpa fillet, tanpa saku, tanpa 4 lubang sudut; butuh putaran baru dengan kredit |
| s1 `done` | rumah `done`, gear `not_checked`, assembly `interference` | kontur gear (jumlah gigi) tidak bisa diukur `measure.mjs`, dan dua bagian bersinggungan menurut cek assembly |
| k2 `done` | berhenti di putaran 3 | kredit habis tepat saat jalur kode |

Langkah berikutnya, berurutan: isi kredit Anthropic → jalankan 23 brief (`--briefs-file qa/briefs-100.md --rows 8-30`) → rekam ulang 7 brief secara live dengan `--write-fixture` (tanpa `recorded_mode: replay`) → perbaiki dua hal yang terbukti dari sini: pemeriksaan kontur gear (atau `needs_feature` yang jujur) dan pemilihan lubang sudut pada enclosure.
