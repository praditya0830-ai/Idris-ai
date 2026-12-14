# S3 — rekaman Sonnet live, 11 Des 2026 (brief 1, 2, 3, 4, 6, 7)

Perintah susulan 11 Des 2026 meminta rekaman live untuk brief 1, 2, 3, 4, 6 dan 7, berikut status, kontrak, putaran
dan biaya per brief. Dokumen ini adalah rekaman itu. Angka di bawah adalah hasil run, bukan target. Rekaman yang
dipakai gerbang sekarang ada di `tests/fixtures/gate_recipes/` (enam berkas diganti, `s1` tidak disentuh).

> **12 Des 2026:** sebab teknis brief 2, 4 dan 7 di bawah sudah diperbaiki (P1-P7), dan rekaman yang sama sekarang
> berakhir `done` untuk keenam brief tanpa satu pun panggilan Claude. Lihat `docs/s3-fix-12des.md`.

## Cara run

```
export IDRIS_CAD_WORKER_URL=http://127.0.0.1:8099 IDRIS_CAD_WORKER_TOKEN=dev   # cad_worker lokal, kernel ready
python3 tools/run_gate_live.py --brief k1 --rounds 12 --out rounds_data/s3-live-11des/k1.json
# begitu juga k2 k4 k6 s2 enclosure
python3 tools/run_gate_live.py --fixture-from-run rounds_data/s3-live-11des/k1.json \
        --rounds 12 --recorded-date 2026-12-11
```

Rute: `/chat` (handler asli di `main.py`) -> `design_route` -> `design_job.run` -> `design_gate.run_job` -> Claude
live -> `cad_worker` lokal + `measure.mjs`. Tidak ada rekaman yang dipakai ulang: `read_calls` 1 dan
`recipes_returned` 1..12 per brief adalah panggilan sungguhan. Setiap brief dijalankan **satu kali**.

`--fixture-from-run` menulis fixture dari berkas run itu sendiri: read dan resepnya disalin apa adanya, dan `expect`
adalah hasil run yang sama bila diputar ulang di worker yang sama (tidak ada angka yang dipilih tangan). Rekaman
berlabel `recorded_live: true`, `recorded_model`, `recorded_models` dan `recorded_date`.

- Model baca dan resep: `claude-sonnet-5-5` (`IDRIS_DESIGN_MODEL`).
- Naik ke `claude-opus-5-5` (`IDRIS_DESIGN_MODEL_HARD`) setelah hakim menolak dua kali.
- Batas putaran: 12 (`design_pipeline.MAX_ROUNDS`, sama dengan job sungguhan).
- Model yang dipakai per brief ada di `recorded_models` pada fixture dan di `rounds_data/s3-live-11des-summary.json`.

## Hasil per brief

| No | Brief | Status | Putaran | Opus | `given` | `assumed` | `derived` | Item tidak lolos | Biaya tercatat | Sesuai harapan |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 `k1` | braket L, pelat baja 3 mm, 2 x M8, 60 x 40 | **`done`** | 1 | tidak | 7 | 1 | 3 | – | $0,0030 | ya |
| 2 `k2` | poros 2 in x 10 in + keyway | `not_finished` | 12 | ya | 4 | 4 (putaran 12) | 2 | keyway ditolak: `[12.7]` dan `[6.35]` tidak cocok baris ANSI B17.1 | $0,0020 | tidak |
| 3 `k4` | pelat 100 x 60 x 5 dengan lubang Ø200 | **`conflict`** | 0 | tidak | 8 | – | – | satu pertanyaan konflik, dua pilihan (`d1` pelat / `d4` lubang) | $0,0038 | ya |
| 4 `k6` | flange Ø110, 8 mm, 8 x M6 PCD 95, stainless, CNC | `not_finished` | 12 | ya | 9 | 0 (putaran 12) | 4 | `process`: kontrak menyebut proses, resep tidak | $0,1783 | tidak |
| 6 `s2` | `bikin braket` | **`done`** | 5 | ya | 1 | 7 (putaran 5) | 0 | – | $0,0914 | ya |
| 7 `enclosure` | enclosure 80 x 50 x 30, R5, Ø15, pocket, 4 lubang | `not_finished` | 12 | ya | 14 | 5 (putaran 12) | 3 | `f1` `not_checked`, `r1` `not_checked`, `a1` `fail` | $0,2503 | tidak |

Jumlah baris kontrak: `given` = item hasil baca (kontrak terkunci), `assumed` dan `derived` = baris pada resep
putaran yang menerima (brief `done`) atau putaran terakhir (brief yang tidak selesai); kolomnya menyebut putaran itu.

Total biaya enam brief, dari penghitung run sendiri: **$0,5288**.

### Biaya dan token

| No | Panggilan | Token masuk | Token keluar | Biaya tercatat ($) | Pada harga Sonnet 3/15 ($) |
|---|---|---|---|---|---|
| 1 `k1` | 2 | 848 | 422 | 0,0030 | 0,0089 |
| 2 `k2` | 13 | 836 | 235 | 0,0020 | 0,0060 |
| 3 `k4` | 1 | 842 | 590 | 0,0038 | 0,0114 |
| 4 `k6` | 13 | 102 130 | 15 240 | 0,1783 | 0,5350 |
| 6 `s2` | 6 | 38 829 | 10 516 | 0,0914 | 0,2742 |
| 7 `enclosure` | 13 | 109 369 | 28 187 | 0,2503 | 0,7509 |
| **Total** | | | | **0,5288** | **1,5864** |

- Kolom "biaya tercatat" adalah `cost_usd` yang dihitung run itu sendiri: token yang dilaporkan API x
  `ai_budget.PRICES["claude"]` = (1,00 ; 5,00) USD per juta token. Baris harga itu adalah harga tingkat (tier), dan
  `ai_budget` menandainya `assumed`: angka penjaga anggaran, bukan tagihan.
- **Token tidak lengkap, dan itu cacat yang ditemukan run ini.** Jalur desain memakai streaming, dan
  `llm.py` mencatat panggilan streaming dengan `ai_budget.record(url, body, {"content": [...]})` — teksnya saja,
  tanpa `usage` dari penyedia. Jadi panggilan yang lewat jalur itu menambah 1 panggilan dan 0 token. Buktinya `k2`:
  13 panggilan, total 836 token masuk, padahal setiap prompt membawa brief, kontrak dan skema. Angka token di atas
  adalah batas bawah. Total sebenarnya lebih tinggi dari $0,5288.
- Kolom harga Sonnet (3,00 ; 15,00 USD per juta token) hanya untuk menunjukkan akibatnya: dengan harga itu `k6`
  ($0,5350) dan `enclosure` ($0,7509) melewati batas $0,30 per brief. Batas itu tidak berhenti di tengah run karena
  penjaga saat run memakai harga tier yang lebih murah di atas; temuan ini dicatat, bukan diperbaiki di PR ini.
- Batas total $2 tidak dilampaui oleh angka yang tercatat ($0,53) maupun oleh hitungan harga Sonnet atas token yang
  tercatat ($1,59). Karena token streaming tidak tercatat, total sebenarnya tidak bisa dipastikan dari rekaman ini.

## Angka yatim (S1)

Semua resep yang dikembalikan enam run diperiksa dengan `recipe_numbers.orphans()` terhadap kontrak brief itu:
**42 resep diperiksa, 0 resep memuat angka yatim, 0 penolakan karena angka yatim.** Tidak ada angka yang perlu
disebut namanya.

Penolakan S1 yang benar-benar terjadi adalah bentuk baris, bukan angka yatim:

- `k2` menolak baris `assumed` keyway karena `contract_assumed.merge` mencocokkan **satu baris** ke tabel
  `keyways.match`. Model menulis lebar 12,7 dan dalam 6,35 di dua baris terpisah, jadi tiap baris tidak lengkap:
  `the keyway [12.7] is not pasak 1/2 x 1/4 in (12.7 x 6.35 mm), the ANSI B17.1 ... row for this shaft`.
  Hanya putaran yang menulis `value: [12.7, 6.35]` dalam satu baris yang akan diterima.

## Yang tidak sesuai harapan, dan sebab teknisnya

Tidak diperbaiki di PR ini.

### Brief 2 (`k2`) — keyway ditulis satu angka per baris

Lihat bagian di atas. Lebar 12,7 dan dalam 6,35 adalah baris ANSI B17.1 yang benar untuk poros 2 in; yang salah adalah
bentuk barisnya. `contract_assumed._keyway_sizes` hanya membaca satu baris, dan prompt tidak pernah meminta lebar dan
dalam di baris yang sama. Job berakhir `not_finished` setelah 12 putaran, tanpa satu build pun.

### Brief 4 (`k6`) — proses kontrak tidak bisa disalin

Kontrak menulis proses sebagai `{"kind": "process", "quote": "CNC", "value": null}`.
`recipe_from_claude.with_contract_words` menyalin `item.get("value")`, yaitu `null`, jadi tidak ada kata proses yang
disalin ke resep. Enam dari dua belas putaran menulis `process: ""` dan ditolak:

```
the contract states a process and the recipe states none: write the contract's process word in `process`
```

Putaran yang menulis `process: "machining"` lolos validasi dan sempat dibangun (satu varian terbangun dan terukur),
tetapi job tetap tidak `done` dalam 12 putaran, dan penolakan terakhir yang dilaporkan adalah penolakan proses itu.
Kontrak butir `process` sendiri tidak pernah diukur pada hasil akhir.

### Brief 7 (`enclosure`) — dua item tanpa pemeriksa, satu bahan tak dikenal

```
not_checked f1  no checker matches this feature item ('editable 3-axis CNC mechanical enclosure')
not_checked r1  no checker matches this feature item ('Report which dimensions were modeled and whether DFM or FEA ran')
fail        a1  the brief names a material IDRIS cannot resolve, so no grade may be assumed
```

`f1` dan `r1` adalah kalimat brief yang dibaca sebagai item fitur; tidak ada pemeriksa yang bisa mengukurnya, jadi job
tidak akan pernah `done` selama item itu ada di kontrak. `a1` adalah bahan `AlMgSi 1 F31` (padanan EN AW-6082 T6)
yang belum ada di tabel bahan. Bagian bendanya sendiri benar: setiap satu dari 12 resep membangun 80 x 50 x 30 dengan
empat sudut R5, satu lubang Ø15 tembus di (20, 25), pocket, dan empat lubang sudut (lihat di bawah).

### Cacat tambahan yang ditemukan rekaman ini (bukan brief yang gagal)

- `rfc.validate` dijalankan **sebelum** `contract_assumed.merge`, jadi resep yang menulis `satisfies: [a1, a2, ...]`
  (id baris `assumed`-nya sendiri) ditolak dengan `satisfies ids that are not in the contract`. Ini terjadi pada
  `s2` putaran 2 dan ikut memaksa putaran tambahan. Model menulis id yang sah menurut prompt, tetapi validator belum
  mengenalnya.
- `run_gate_live._expect` membaca `rounds`, `label` dan `job_status` hanya di tingkat atas job; pada job
  `design_job.status()` nilainya ada di `result`, jadi rekaman lama menyimpan `null`. Sudah diperbaiki di tool, dan
  fixture sekarang menulis `expect` dari putaran ulang run yang sama.

## Yang terukur (dari kernel, bukan dari model)

| Brief | Bounding box mm | Lubang / fitur |
|---|---|---|
| 1 `k1` | 40 x 40 x 60 | 2 x Ø9 |
| 4 `k6` | 110 x 110 x 8 | 8 x Ø6,6 PCD 95 (varian yang terbangun) |
| 6 `s2` | 60 x 40 x 40 | 3 x Ø9 |
| 7 `enclosure` | 80 x 50 x 30 | 4 sudut R5, 1 x Ø15 di (20, 25), pocket, 4 x Ø3,4 |

Brief 2 tidak pernah terbangun: resepnya ditolak sebelum build. Brief 3 berhenti sebagai `conflict` sebelum satu
putaran pun.

## Fixture dan fixture emas

- Enam rekaman di `tests/fixtures/gate_recipes/` (`k1`, `k2`, `k4`, `k6`, `s2`, `enclosure`) diganti dengan rekaman
  live 11 Des 2026. `s1` (brief 5) tidak diminta, jadi tidak dijalankan dan tidak diubah.
- `tests/test_e2e_real_kernel_7.py` sekarang mengharapkan hasil yang sungguh terjadi: `k2`, `k6` dan `enclosure`
  `not_finished` (dengan item yang gagal seperti di atas), batas putaran 1..12, dan uji fitur enclosure memeriksa
  bendanya **dan** tiga item yang membuat job tetap merah.
- `tests/test_golden_fixtures.py` ikut berubah untuk `k6`: `done` -> `not_finished` (varian tetap terbangun).
- Fixture emas ditangkap ulang dengan `tools/capture_golden.py` (putaran mengikuti `rounds_budget` rekaman):
  `k1` `done`, `k4` `conflict`, `k6` **`not_finished`** (dulu `done`), `s2` `done`, `k1-not-finished` `not_finished`,
  `k1-five` 5 varian `done`. Diff: 6 berkas, 9 497 baris ditambah, 11 749 baris dihapus; `SHA256SUMS` ditulis ulang.
  Item tinggi pada `k1-not-finished` sekarang `d3` (id dari bacaan 11 Des), bukan `d2`.
- Studio memakai salinan fixture emasnya sendiri dan `studio-real-stack.spec.mjs` masih mengharapkan `k6` `done`.
  Keduanya perlu PR pasangan di Idris-studio (`studio/s3-live-11des`) supaya `studio-real-stack` yang mengambil
  `main` Idris-ai tidak merah setelah PR ini di-merge.

## Yang belum

- Brief 5 (`s1`, roda gigi + housing) tidak diminta, jadi tidak dijalankan.
- Tiga brief belum `done` karena tiga sebab berbeda di atas; usulan perbaikannya ada di bagian sebab, tidak
  dikerjakan di PR ini.
- Biaya per brief tidak bisa dihitung tepat sampai jalur streaming mencatat `usage` dari penyedia.
- Worker tidak berubah, jadi tidak ada yang perlu di-deploy ulang.

Data mentah: `rounds_data/s3-live-11des/<id>.json` (berkas run penuh, satu per brief) dan
`rounds_data/s3-live-11des-summary.json` (ringkas).
