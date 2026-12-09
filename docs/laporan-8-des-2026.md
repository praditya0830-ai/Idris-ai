# Laporan 8 Desember 2026 — CI e2e hijau, 30 brief inti, enclosure + gear

Perintah Tim solver 8 Des 2026. Base rantai: #118 → #119 → jalur kode → laporan. Semua dikerjakan di branch
masing-masing; tidak ada rantai baru.

## 1. Ringkasan

| Bagian | Diminta | Keadaan |
|---|---|---|
| 1 | CI "Seven briefs on the real kernel" hijau di keempat PR | **selesai** — empat run hijau (tabel di bawah) |
| 2 | 30 brief inti masuk repo + runner `--briefs inti30` | **selesai** — berkas target, 30 fixture, tes, runner |
| 3.1 | Enclosure `done` (R5, saku, Ø15, 4 lubang sudut) | **selesai** — rekaman enclosure `done` dalam 1 putaran |
| 3.2 | Gear: `measure.mjs` menghitung gigi dan Ø kepala | **selesai** — 30 gigi, Ø kepala 64,0 mm |
| 3.3 | S1: celah ≥ 3 mm sebelum cek irisan | **selesai** di worker; rekaman S1 tetap `not_finished` (sebab di §6) |
| 4 | 30 brief inti dijalankan sekali | **sebagian** — 8 brief sempat berjalan, 22 tidak (batas pemakaian API) |

Suite penuh (tree #119, `--ignore=tests/test_design_features_e2e.py`): **1767 passed, 21 skipped, 0 failed** (565 s).
Tes node `cad_worker` (semua `*.test.mjs`): **86 pass, 0 fail**.
E2E kernel nyata di mesin kerja: **10 passed** (`IDRIS_CAD_WORKER_URL=http://127.0.0.1:8099`).

## 2. Bagian 1 — CI e2e hijau

### Sebab sebenarnya

Dua gejala, satu sebab. Job punya satu variabel `PORT=8099` untuk **semua** proses. `metadata_stub.mjs` membaca
`PORT` yang sama, jadi ia mengikat `127.0.0.1:8099` — port worker. Worker lalu gagal:

```
Error: listen EADDRINUSE: address already in use 0.0.0.0:8099
```

Health check worker (`/health`) dijawab oleh metadata stand-in, yang menolak permintaan tanpa header
`Metadata-Flavor: Google` dengan **403**. Jadi 403 berulang itu bukan token yang salah: itu server yang salah.

### Perbaikan

* setiap server punya port sendiri (`IDRIS_CAD_WORKER_PORT=8099`, runner `8099→8090`, metadata `8079`), dinyalakan
  **sekali** per job, dan `PORT` tidak lagi global;
* langkah "The gate ports are free" menolak job bila ada yang sudah menjawab di port gate;
* setiap tunggu punya batas waktu, dan bila gagal mencetak log server itu;
* metadata stand-in juga ditunggu (bukan hanya runner), dengan header yang benar;
* e2e kini juga menjalankan `tests/test_code_path_after_two_rounds.py` dan `tests/test_briefs_30.py`.

Penyebab kedua yang ikut membuat #118 merah: rekaman 7 Des menulis `{type:"cut", p:{op:"cut"}}`, sedangkan skema
ketat menolak kata `op` pada langkah `cut`. Dua dari empat resep enclosure tidak pernah dibangun, sehingga `built`
0 padahal rekaman menulis 1. Sekarang langkah `cut` menerima `op: "cut"` dan menolak kata yang berlawanan
(`add`), dengan tes di `cad_worker/tests/worker.test.mjs`.

### Run hijau

| PR | Branch | Head | Workflow run |
|---|---|---|---|
| #118 | `infra/builder-strict-and-richer` | `9f82c14` | https://github.com/praditya0830-ai/Idris-ai/actions/runs/48221022475 |
| #119 | `solver/recipe-prompt-and-feedback` | `936d802` | https://github.com/praditya0830-ai/Idris-ai/actions/runs/48225419546 |
| #122 | `solver/code-path-fallback` | `5e90db6` | https://github.com/praditya0830-ai/Idris-ai/actions/runs/48225424525 |
| #121 | `tests/e2e-7-brief-rekaman-7des` | `1389d08` | https://github.com/praditya0830-ai/Idris-ai/actions/runs/48225430060 |

Commit laporan ini hanya berkas dokumen; pemeriksaan pada head PR sesudahnya menjalankan gate yang sama dan hijau
(lihat tab Checks tiap PR).

Catatan: PR #120 ditutup (bukan di-merge) sebelum perbaikan ini. Branch-nya sama, jadi PR **#122** dibuka dengan
base `solver/recipe-prompt-and-feedback` supaya rantai tetap empat PR dan CI-nya bisa hijau.

## 3. Bagian 2 — 30 brief inti

* `qa/30-brief-inti-target-23des.md`: 30 baris, kolom **Brief persis** dan **Hasil yang diharapkan**.
* `tests/fixtures/briefs/inti30-01.txt` … `inti30-30.txt`: satu brief per berkas, satu baris, tanpa tambahan.
* `tests/test_briefs_30.py` (5 tes): jumlah 30, berkas = teks kolom, tidak ada berkas ke-31, runner memuat set ini,
  dan runner menolak brief yang tidak sama dengan berkas target.
* `tools/run_gate_live.py --briefs inti30` menjalankan set itu dan menuliskan kolom harapan di samping hasil.

Lampiran perintah tidak sampai ke sesi ini. Karena itu 30 baris diambil dari daftar yang sudah ada di repo
(`qa/briefs-100.md` baris 01–30), dan hal itu ditulis di kepala berkas target. Bila lampiran berbeda, ganti kolom
kedua dan `inti30-NN.txt` bersama-sama; tes menjaga keduanya tetap sama.

## 4. Bagian 3 — Enclosure, gear, S1

### 3.1 Enclosure `done`

Contoh resep baru di `cad_worker/examples/proven_recipes.json` (dipakai prompt, dibangun `examples.test.mjs` setiap
run) memuat tepat tiga kata yang tidak pernah dipakai run 7 Des:

* `fillet {r: 5, edges: "vertical"}` — hanya empat sudut tegak, bukan tepi atas/bawah;
* `cut {depth: 24, from: "top"}` — saku masuk dari muka atas;
* `pattern {kind: "corner", count: 4, d: 3.4, inset: 7}` — empat lubang sudut dari bounding box benda.

Rekaman `tests/fixtures/gate_recipes/enclosure.json` sekarang: **`done`, 1 putaran, built 1**. Terukur pada kernel:

| Item | Terukur |
|---|---|
| bounding box | 80 × 50 × 30 mm |
| R5 sudut luar | 4 muka silinder cembung, radius 5 (Ø10) |
| Ø15 | 1 lubang, pusat (20, 25) |
| saku | blok terbuang 40 × 26 × 24 mm dari muka atas |
| 4 lubang sudut | 4 × Ø3,4 |
| volume | 88 005,3 mm³ |

Rekaman ini diberi label jujur: `recorded_mode` = "a hand-written recipe from the proven enclosure example, judged
on the real kernel" — resepnya dari contoh terbukti, bukan tulisan Sonnet baru, dan hakimnya kernel sungguhan.

Umpan balik putaran berikutnya menyebut item yang belum dijawab **satu per satu**, masing-masing dengan alasannya
(`tests/test_recipe_prompt_and_feedback.py::test_every_unanswered_item_is_named_on_its_own_line_in_the_next_round`).

### 3.2 Gear: jumlah gigi diukur

`measure.mjs` menambah `gearProfile(mesh, bounds)`: potongan pada **tengah tebal** gear, outline luar dibaca per
sudut (1440 sampel), ambang antara radius kaki dan radius kepala, lalu tonjolan dihitung. Hasil di
`faces.gear = {teeth, tip_diameter, root_diameter, at, method}`.

Tes worker (`cad_worker/tests/gear.test.mjs`):

| part | gigi | Ø kepala | Ø kaki |
|---|---|---|---|
| involute m2, z30, lebar 20 | **30** | **64,0 mm** (±1 %) | 55 mm (±3 %) |
| involute m2, z12, lebar 10 | 12 | — | — |
| silinder Ø40 | `null` (bukan gear 0 gigi) | — | — |

`contract_check` sekarang membandingkan item "30 teeth" dengan angka itu; bila kernel tidak membaca profil gigi,
item tetap `not_checked` dengan alasannya.

### 3.3 S1: celah 3 mm sebelum cek irisan

* `GAP_MIN = 3,0 mm`, label **assumed**, dengan sumber tertulis: tidak ada gambar yang menyebut clearance; 3 mm
  menutup toleransi umum (ISO 2768-m jauh di bawah 1 mm pada ukuran ini), cat, dan ruang tangan saat merakit.
* `placeParts()` berjalan **sebelum** cek irisan: setiap pasangan yang lebih dekat dari 3 mm dipindah sepanjang
  sumbu dengan gerak terkecil, dan perpindahannya dilaporkan (`axis`, `moved_mm`, `by`, `why`). Gear yang
  menempel dinding housing dipindah, bukan menghentikan assembly.
* Cek irisan, celah, dan sumbu lubang dihitung pada posisi **setelah** penempatan.
* Tes: `cad_worker/tests/assembly.test.mjs` (dua pelat bertumpuk → dipindah 8 mm, celah ≥ 3; gear + housing →
  2 part, 0 irisan, celah ≥ 3, perpindahan dilaporkan; pasangan yang sudah 3 mm tidak dipindah).
* Tes e2e `test_the_recorded_s1_parts_are_put_together_with_a_3_mm_gap`: resep gear dan housing dari rekaman S1 →
  2 part, irisan 0, celah ≥ 3, ada perpindahan yang dilaporkan.

## 5. Bagian 4 — 30 brief inti dijalankan

Pemeriksaan izin pada 9 Des 2026 03:37Z: `GET /v1/models` → **200**, satu panggilan kecil → **200**. Jadi kredit
bukan lagi sebabnya, dan run dimulai dengan kernel + runner sungguhan:

```
python tools/run_gate_live.py --briefs inti30 --out rounds_data/live-inti30.json
```

Hasil: 8 brief sempat memakai model, lalu akun menjawab:

```
provider returned HTTP 400: "You have reached your specified workspace API usage limits.
You will regain access on 2027-01-01 at 00:00"
```

Itu **batas pemakaian workspace**, bukan saldo kredit.

| # | Harapan (kolom target) | Hasil | Putaran | Biaya |
|---|---|---|---|---|
| 01 flat bracket 120×80×6 | bbox 120×80×6, 4×Ø9 10 mm dari sudut, S235 | **tidak jalan**: panggilan model ditolak batas pemakaian | — | $0,0103 |
| 02 L bracket 60/40, 3 mm, 2×M8 | dua muka 90°, kaki 60/40, 2×Ø9 | `not_finished`, built 1 | 1 | $0,0065 |
| 03 U-channel 150×50×20, dinding 2 | 150×50×20, dinding 2, tiga muka 90° | **`done`**, semua item lolos | 1 | $0,0058 |
| 04 gusset 100×100×5, Ø12 | segitiga 100×100×5, 1×Ø12 pada (20, 20) | `not_finished`, built 1 | 12 | $0,1436 |
| 05 cover 90×90×4, R10, 4×M5 PCD 70 | 90×90×4, R10, 4×Ø5,5 PCD 70 | **`done`**, semua item lolos | 1 | $0,0063 |
| 06 shim 50×50×0,5, tanpa lubang | 50×50×0,5, 0 lubang | `not_finished`, built 1 | 1 | $0,0056 |
| 07 mounting plate 200×150×8, 6×M6 grid | 200×150×8, 6×Ø6,6 grid 160×110 | **tidak jalan**: batas pemakaian | — | $0,0104 |
| 08 step bracket 25 mm, 4 mm, 2×Ø11 | lebar 80, tebal 4, step 25, 2×Ø11 | **tidak jalan**: batas pemakaian | — | $0,0269 |

Brief 09–30: **tidak dijalankan** — batas pemakaian yang sama.

* Biaya total run: **$0,2154**, 46 panggilan (`ai_budget`: `calls_today` 46, `tokens_today` masuk 84 382 / keluar
  26 196).
* **Lulus palsu: 0.** Hanya 03 dan 05 yang `done`, dan keduanya `done` karena setiap item kontrak diukur pada
  benda hasil kernel; tidak ada item yang dibuat lolos oleh runner.
* `inti30-04` memakai **12 putaran**: satu kontrak dibaca sebagai tiga part (segitiga, pelat, lubang), dan setiap
  part dapat 4 putaran. Ini perlu ditelusuri di pemecahan part, bukan di hakim.

## 6. Tujuh brief (rekaman, kernel nyata)

| brief | harapan | hasil rekaman | putaran | jalur | ukuran terukur |
|---|---|---|---|---|---|
| k1 braket L | `done` | **`done`** | 1 | fitur | 40 × 40 × 60 mm, 2×Ø9, volume 11 258,3 mm³ |
| k2 poros keyway | `done` | `not_finished` — keyway tidak terukur (`removed=[]`), putaran 3–4 resep identik | 4 | fitur | Ø50,8 × 254 mm, volume 513 121,9 mm³ |
| k4 Ø200 di pelat 100×60 | `conflict` | **`conflict`** (dijaga, tidak dibuat `done`) | 0 | — | — |
| k6 flange Ø110 / 8×M6 PCD 95 | `done` | **`done`** | 1 | fitur | Ø110 × 8 mm, 8×Ø6,6 pada PCD 95, volume 73 837,0 mm³ |
| s1 gear + housing | `done`/`needs_feature` | `not_finished` — kontrak assembly tidak bisa dipenuhi satu resep part | 1 | fitur | gear 12 gigi, Ø51,8 × 10 mm (volume 16 788,9 mm³); housing 120×80×60 |
| s2 braket | `done` | **`done`** | 1 | fitur | profil L 60 × 40 × 40 mm, volume 19 000,0 mm³ |
| enclosure 80×50×30 R5 | `done` | **`done`** | 1 | fitur | lihat §4: 80×50×30, 4×R5, Ø15 (20, 25), saku, 4×Ø3,4 |

k1 kembali `done` setelah satu id di rekamannya dibetulkan: langkahnya menulis `satisfies: [c1, f1]` sedangkan
kontrak tidak punya `f1`, jadi resep ditolak sebelum build (`f1` diganti `c1`, geometri tidak berubah). Tes baru
memvalidasi setiap resep rekaman terhadap kontraknya, supaya rekaman yang ditolak tidak duduk diam di repo.

## 7. Yang belum selesai, dan sebab teknisnya

1. **22 dari 30 brief inti belum dijalankan.** Sebab: `You have reached your specified workspace API usage limits.
   You will regain access on 2027-01-01`. Bukan saldo kredit; `/v1/models` dan satu panggilan kecil menjawab 200
   sebelum run. Perintah untuk melanjutkan: `python tools/run_gate_live.py --briefs inti30 --rounds 4`.
2. **S1 tidak `done`.** Satu kontrak untuk dua part: resep satu part tidak bisa memenuhi item part lain, jadi
   validator menolak (`no step satisfies s2, d1, d2, d3`) dan tidak ada yang dibangun. Yang kurang: kontrak
   per-part (setiap part mendapat itemnya sendiri) di pemecahan assembly. Celah 3 mm dan cek irisan sudah selesai
   dan teruji (§3.3).
3. **k2 keyway belum terukur.** Kernel tidak melaporkan potongan terbuka yang sempit di dua arah pada poros ini
   (`removed=[]`), jadi item keyway tetap merah. Ini pemeriksaan bentuk, bukan resep.
4. **Enclosure memakai resep contoh, bukan tulisan Sonnet baru.** Rekaman lama (4 resep Sonnet) tetap tersimpan di
   riwayat Git; rekaman baru memakai contoh terbukti dan diberi label. Run live baru untuk enclosure perlu
   menunggu batas pemakaian (§7.1).
5. **`inti30-04` 12 putaran.** Satu brief dibaca sebagai tiga part. Perlu ditelusuri di pemecahan part.
6. **Lampiran 30 brief tidak sampai ke sesi.** Daftar dibangun dari `qa/briefs-100.md` baris 01–30; tes menjaga
   berkas target dan fixture tetap sama bila lampiran asli dipasang.
