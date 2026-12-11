# S3 — rekaman Sonnet live, 11 Des 2026 (brief 1, 2, 3, 4, 6, 7)

Perintah susulan 11 Des 2026 meminta rekaman live untuk brief 1, 2, 3, 4, 6 dan 7, berikut status, kontrak, putaran
dan biaya per brief. Dokumen ini adalah rekaman itu. Angka di bawah adalah hasil run, bukan target.

## Cara run

```
export IDRIS_CAD_WORKER_URL=http://127.0.0.1:8099 IDRIS_CAD_WORKER_TOKEN=dev   # cad_worker lokal, kernel ready
python3 tools/run_gate_live.py --brief k1 --out rounds_data/s3/k1.json        # begitu juga k2 k4 k6 s2 enclosure
```

Rute: `/chat` (handler asli di `main.py`) -> `design_route` -> `design_job.run` -> `design_gate.run_job` -> Claude
live -> `cad_worker` lokal + `measure.mjs`. Tidak ada rekaman yang dipakai ulang: `read_calls` 1 dan
`recipes_returned` 1..12 per brief adalah panggilan sungguhan.

- Model baca dan resep: `claude-sonnet-5-5` (`IDRIS_DESIGN_MODEL`).
- Naik ke `claude-opus-5-5` (`IDRIS_DESIGN_MODEL_HARD`) setelah hakim menolak dua kali.
- Batas putaran: 12 (`tools/run_gate_live.py`, sama dengan job sungguhan).

## Hasil per brief

| Brief | Isi | Status | Item kontrak | Putaran | Terbangun | Biaya | Waktu | Model |
|---|---|---|---|---|---|---|---|---|
| 1 `k1` | braket L, pelat baja 3 mm, 2 x M8 | **`done`** | 7 | 1 | 1 | $0,0030 | 17,7 s | Sonnet |
| 2 `k2` | poros 2 in x 10 in + keyway | `not_finished` | 4 | 12 | 0 | $0,0020 | 347,0 s | Sonnet, lalu Opus |
| 3 `k4` | pelat 100 x 60 x 5 dengan lubang Ø200 | **`conflict`** | 8 | 0 | 0 | $0,0038 | 4,9 s | Sonnet |
| 4 `k6` | flange Ø110, 8 mm, 8 x M6 PCD 95, 316L | `not_finished` | 9 | 12 | 1 | $0,1783 | 152,9 s | Sonnet, lalu Opus |
| 6 `s2` | `bikin braket` | **`done`** | 1 + 7 baris `assumed` | 5 | 1 | $0,0914 | 112,9 s | Sonnet, lalu Opus |
| 7 `enclosure` | enclosure 80 x 50 x 30, R5, pocket, 4 lubang | `not_finished` | 14 | 12 | 1 | $0,2503 | 290,5 s | Sonnet, lalu Opus |

Total biaya enam brief: **$0,5288**.

### Yang terukur (dari kernel, bukan dari model)

| Brief | Volume mm³ | Bounding box mm | Lubang |
|---|---|---|---|
| 1 `k1` | 11 258,30 | 40 x 40 x 60 | 2 x Ø9 |
| 4 `k6` | 73 836,98 | 110 x 110 x 8 | 8 x Ø6,6 PCD 95, jarak 45° |
| 6 `s2` | 11 067,44 | 60 x 40 x 40 | 3 x Ø9 |
| 7 `enclosure` | 105 189,25 | 80 x 50 x 30 | sesuai kontrak |

Brief 1, 4 dan 6 benar-benar dibangun dan diukur. Brief 2 tidak pernah terbangun: resepnya ditolak sebelum build.
Brief 3 berhenti sebagai `conflict` sebelum satu putaran pun: brief menulis pelat 100 x 60 dengan lubang Ø200, dan
gerbang menolak kontrak itu, bukan membangunnya.

## Yang tidak lulus, dan sebabnya

### Brief 2 (`k2`) — keyway ditulis satu angka per baris

Model menulis keyway sebagai dua atau tiga baris `assumed` terpisah: `a1` = 12,7 (lebar), `a2` = 6,35 (dalam),
kadang `a3` = 50,8 (panjang). `contract_assumed.merge` mencocokkan **satu baris** ke tabel `keyways.match`, jadi
baris yang hanya memuat 12,7 tidak punya 6,35 dan ditolak:

```
the keyway [12.7] is not pasak 1/2 x 1/4 in (12.7 x 6.35 mm), the ANSI B17.1 ... row for this shaft
```

Hanya putaran 10 yang menulis `value: [12.7, 6.35]` dalam satu baris, dan bentuk itulah yang diterima. Bentuk
"lebar dan dalam di satu baris" tidak pernah diminta oleh prompt, jadi model tidak punya cara tahu. Ini cacat gate,
bukan cacat brief: lebar 12,7 dan dalam 6,35 memang baris ANSI yang benar untuk poros 2 in.

### Brief 4 (`k6`) — proses kontrak tidak bisa disalin

Kontrak menulis proses sebagai `{"kind": "process", "quote": "CNC", "value": null}`.
`recipe_from_claude.with_contract_words` menyalin `item.get("value")`, yaitu `null`, jadi tidak ada kata yang
disalin. Enam dari dua belas putaran menulis `process: ""` dan ditolak dengan:

```
the contract states a process and the recipe states none: write the contract's process word in `process`
```

Putaran yang menulis `process: "machining"` lolos validasi dan sempat dibangun (putaran 3, 5, 7), tetapi job tetap
tidak `done` dalam 12 putaran. Penolakan terakhir yang dilaporkan job adalah penolakan proses itu.

### Brief 7 (`enclosure`) — dua item tanpa pemeriksa, satu bahan tak dikenal

```
not_checked f1  no checker matches this feature item ('editable 3-axis CNC mechanical enclosure')
not_checked r1  no checker matches this feature item ('Report which dimensions were modeled and whether DFM or FEA ran')
fail        a1  the brief names a material IDRIS cannot resolve, so no grade may be assumed
```

`f1` dan `r1` adalah kalimat brief yang dibaca sebagai item fitur; tidak ada pemeriksa yang bisa mengukurnya, jadi
job tidak akan pernah `done` selama item itu ada di kontrak. `a1` adalah bahan `AlMgSi 1 F31` yang belum ada di
tabel bahan.

## Arti hasil ini

- S1 bekerja pada brief 6: `bikin braket` sekarang `done` di putaran 5 dengan 7 baris `assumed` yang diukur
  (`a1`..`a7` lulus semua). Ini kasus LULUS PALSU yang dulu lolos tanpa angka.
- Brief 1 tetap `done` di satu putaran, dan brief 3 tetap `conflict` seperti seharusnya.
- Tiga brief belum `done` karena tiga sebab yang berbeda dan semuanya bisa disebut letaknya. Tidak ada yang
  disembunyikan dengan melonggarkan pemeriksaan.

## Yang belum

- Rekaman ini **tidak** menulis `tests/fixtures/gate_recipes/*.json`. Fixture hanya ditulis dengan
  `--write-fixture`, dan tidak dipakai di run ini supaya rekaman yang sudah di-review tidak berubah.
- Brief 5 (`s1`, roda gigi + housing) tidak diminta, jadi tidak dijalankan.
- Worker tidak berubah, jadi tidak ada yang perlu di-deploy ulang.

Data mentah per brief: `rounds_data/s3-live-11des-summary.json` (ringkas) dan `rounds_data/s3/<id>.json` (penuh,
lokal, tidak di-commit).
