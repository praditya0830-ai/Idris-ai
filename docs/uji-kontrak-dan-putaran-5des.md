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

- **Shell, fillet tepi terpilih, dan revolve** — ditutup Bagian 2b (5 Des 2026); lihat bagian 2b di bawah.
- ~~**Kernel server belum bisa cut-extrude**~~ — **ditutup Bagian 2a (5 Des 2026)**: `push`/`extrude` dengan
  `op: "cut"`, langkah `cut` sendiri, `hole` buta, dan `pattern` (circle/linear/corner) sekarang ada di
  `cad_worker/builder.mjs`; lihat bagian 2a di bawah. Shell (`wall`) masih ditolak dengan namanya.
- **Tidak ada kunci provider AI di host ini**, jadi seluruh pembacaan memakai fixture Claude; panggilan model
  sungguhan tidak dijalankan di sini.
- **Tidak ada Chromium lokal**, jadi spec Playwright Studio Bagian 5 ditulis dan dicek sintaksnya
  (`node --check`), tetapi tidak dijalankan di host ini; ia berjalan di CI "Studio browser specs (Playwright)".
- **Sumber tebal dinding enclosure** (dulu): `Machinery's Handbook, 31st ed.` disebut tanpa nomor halaman, jadi
  angkanya tidak bisa ditelusuri. Bagian 3 (5 Des 2026) menggantinya dengan `idris.enclosure.wall_default` di
  `physics/dfm_rules.py`; setiap baris `wall_t` assumed sekarang membawa `idris_table` dengan id yang juga muncul di
  `source`, dan tes `tests/test_wall_source.py` menolak rujukan handbook tanpa halaman di jalur ini.
- **Spec acuan tidak ditemukan** seperti disebut di atas.

## Bagian 2a — kernel cut dan lubang (5 Des 2026)

**Yang ditambahkan ke kernel server** (`cad_worker/builder.mjs`, `server.mjs`, `cad_steps.py`):

- `push`/`extrude` dengan `op: "cut"` memotong, bukan menambah. `z: "top"` memulai potongan dari muka atas, jadi
  pocket masuk dari atas seperti pocket Studio (`dist: -PD, op: "cut"` di `feature_recipe.pocket_steps`).
- `cut` sebagai langkah sendiri memakai sketsa sebelumnya; `hole` bisa tembus atau buta (`thru: false` + `depth`).
- `pattern` mengulang lubang: `circle` (`count`, `d`, `pcd`, `center`/`at`, `start_deg`), `linear` (`count`, `d`,
  `at`, `dx`, `dy`), `corner` (`count`, `d`, `inset` dari bounding box benda).
- `/capabilities` mendaftar `cut`, `hole`, `pattern` beserta bentuk polanya.
- Operasi di luar daftar dijawab dengan namanya: `operation 'X' not supported by the server kernel`. Tidak ada
  langkah yang dilewati diam-diam, jadi resep yang tidak bisa dibangun tidak pernah datang setengah jadi.
- `fillet`/`chamfer` sekarang memilih tepi lewat `which: "vertical"` (empat tepi tegak prisma — R5 sudut luar)
  atau `"all"`. (`replicad`'s `parallelTo` menyaring menurut *bidang*, bukan arah; meminta "Z" diam-diam
  mengembalikan dua belas tepi dan ikut membulatkan muka atas/bawah — 116733,77 mm³, bukan 119356,19.)

**Angka kernel vs analitik** (resep yang sama dibangun di `cad_worker`, diukur dari mesh, bukan dari resep):

| Benda | Analitik (mm³) | Kernel (mm³) | Selisih |
| --- | --- | --- | --- |
| pelat 80 × 50 × 30 dengan pocket tertutup 74 × 44 × 24 | 41 856,00 | 41 856,00 | 0,000 % |
| pelat yang sama dengan lubang Ø15 tembus | 114 698,56 | 114 698,56 | 0,000 % |
| empat lubang M6 di sudut (inset 4) | 116 607,08 | 116 607,08 | 0,000 % |
| flensa Ø110 × 8, 8 × M6 pada PCD 95 | 74 216,98 | 74 216,98 | 0,000 % |
| pelat 80 × 50 × 30, R5 sudut luar (empat tepi tegak) | 119 356,19 | 119 356,19 | 0,000 % |

**Brief enclosure persis, dijalankan lewat worker sungguhan** (`tools/run_brief_enclosure.py`, worker lokal
`http://127.0.0.1:8080`, 5 Des 2026):

```
brief: Design a 80 x 50 x 30 mm aluminium enclosure with R5 outer corners, a Ø15 mm through hole centered 20 mm
from the short edge and 25 mm from the other datum, an internal pocket, and four corner fastener holes.
Use AlMgSi 1 F31.
analytic: plate 119356.19 mm3, pocket 12000.00, datum 5301.44, corners 3392.92 -> 98661.84 mm3
status: done | rounds: 1
check diameter:a@0: pass, observed 14.986 mm (inner loop at [20.007, 25.000])
kernel: state ok, volume 98661.84 mm3, bounds [0, 0, 0]..[80, 50, 30], 5 hole(s), 82 ms
kernel vs analytic: 98661.84 vs 98661.84 mm3 (0.000 % off)
```

Bacaan fixture (bukan model) dipakai supaya yang diuji kernel, kontrak, dan loop — bukan provider. Asumsi yang
tidak disebut brief ditulis terbuka di skrip: pocket adalah rongga tertutup 30 × 20 mm sedalam 20 mm yang tidak
menabrak lubang datum dan fastener; "corner fastener hole" tanpa ukuran = M6, 6 mm dari tiap sudut supaya R5 tidak
memotong lubangnya.

**Yang ditemukan dan diperbaiki di jalur pengukuran** (supaya angka di atas jujur):

- `given_checks` membaca "Ø15 mm through hole" sebagai diameter **luar** part; sekarang Ø yang diikuti kata
  hole/through/lubang diukur sebagai `inner_diameter`.
- Section kernel hanya melaporkan satu `inner_diameter` (loop pertama). Sekarang setiap loop dalam dilaporkan
  (`holes: [{d, at}]`), dan pemeriksaan Ø lubang memilih loop yang cocok, bukan yang pertama — dulu 15 dibandingkan
  dengan 6 (lubang M6).
- Pemeriksaan default untuk lubang meminta section di z = 0, yaitu muka bawah; kernel menjawab "kosong" dengan
  benar. `design_loop._section_at_mid_height` mengukur ulang di tengah tinggi part dan menyimpan `asked_at` serta
  `measured_at_mid_height`, jadi tidak ada angka yang diklaim diukur di ketinggian yang tidak diukur.
- `brief_contract._outline` sekarang juga membawa titik asal sketsa; lubang sudut dikenali baik untuk pelat yang
  digambar dari (0, 0) maupun yang digambar terpusat (dulu pelat dari origin selalu dianggap "0 corner hole").

**Batas bagian ini:** shell/`wall` belum ada di 2a (langkah `wall` ditolak dengan namanya, tidak dilewati), dan
nosel revolve belum diuji di sini — keduanya dikerjakan di Bagian 2b.

## Bagian 2b — kernel fillet, revolve, dan shell (5 Des 2026)

**Yang ditambahkan** (`cad_worker/builder.mjs`, `server.mjs`, `cad_steps.py`):

- `wall` = shell: `body.shell(t, finder.inPlane("XY", at))` dengan `open: "top"` (enclosure) atau `"bottom"`
  (nampan). Shell tertutup tanpa muka terbuka ditolak dengan alasannya, bukan dibuat diam-diam.
- fillet/chamfer memilih tepi: `which: "vertical"` untuk empat tepi tegak (R5 sudut luar) atau `"all"`.
- `revolve` dari profil tertutup dipakai untuk nosel; `/capabilities` sekarang juga mendaftar `wall` dan
  `revolve` beserta artinya.
- `cad_steps` memetakan langkah `wall` Studio ke langkah `wall` worker, dan operasi sheet-metal yang belum ada
  (`smbase`, `smedge`, `smmiter`, `hem`, `jog`, `form`, `weldtrim`, `surfbound`, `repeat`) tetap ditolak dengan
  `operation 'X' not supported by the server kernel`.

**Angka kernel vs analitik** (diukur dari mesh di `cad_worker`; `node --test`, `node tests/container_check.mjs`):

| Tes | Rumus / asumsi | Analitik (mm³) | Kernel (mm³) | Selisih |
| --- | --- | --- | --- | --- |
| Fillet R5, empat tepi tegak, 80 × 50 × 30 | 80·50·30 − 4 · (1 − π/4) · 5² · 30 | 119 356,19 | 119 356,19 | 0,000 % (toleransi 0,1 %) |
| Shell 3 mm, muka atas terbuka | 80·50·30 − 74·44·27 (rongga 3 mm di dinding dan lantai) | 32 088,00 | 32 088,00 | 0,000 % |
| Pocket internal tertutup (asumsi 2a) | pelat 80·50·30 − pocket 74·44·24 | 41 856,00 | 41 856,00 | 0,000 % |
| Nosel kerucut, throat Ø20 → exit Ø44 pada 20 mm | volume π·h/3 (R² + R·r + r²) | 16 839,29 | 16 838,94 | 0,002 % (toleransi 1 %) |
| Ø throat pada z = 0,5 | Ø = 20 + 24·z/20 | 20,60 | 20,62 | 0,1 % |
| Ø exit pada z = 19,5 | Ø = 20 + 24·z/20 | 43,40 | 43,40 | 0,0 % |
| Operasi di luar daftar (`sweep`, `loft`) | — | — | HTTP 400, `operation 'X' not supported by the server kernel` | — |

Catatan jujur: `wall` pada section persegi **tidak** dibaca lewat `wall` section (itu selisih radius rata-rata: 5,8
untuk dinding 3 mm yang benar), jadi resep shell di `recipes.json` memeriksa volumenya; angka `wall` section tetap
dilaporkan apa adanya dan tidak dipakai untuk lulus.

**Brief enclosure persis pada kepala Bagian 2b** (`IDRIS_CAD_WORKER_URL=http://127.0.0.1:8081 python3
tools/run_brief_enclosure.py`):

```
status: done | rounds: 1
round 1: contract ok (material, pattern, hole_count, pocket, fillet semua "ok")
kernel: state ok, volume 98661.84 mm3, bounds [0,0,0]..[80,50,30], 5 hole(s)
kernel vs analytic: 98661.84 vs 98661.84 mm3 (0.000 % off)
```

Tidak ada cek merah di putaran mana pun: `contract: ok` dan satu cek ukuran (Ø15) lulus pada putaran 1, jadi
putaran 2 dan seterusnya tidak dipakai.

**Batas 2b:** shell hanya untuk muka terbuka top/bottom (bukan sembarang muka), dan nosel diuji sebagai kerucut
polos — nosel bell dengan profil lengkung belum punya angka pembanding di tes container.
