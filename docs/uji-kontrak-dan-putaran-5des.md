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

## Bagian 3a — rongga tertutup ditolak oleh kernel (5 Des 2026)

Review tim solver atas #95–#98 menemukan hal yang lebih buruk daripada angka yang salah: **angka yang benar pada
benda yang tidak bisa dibuat**. Di `tools/run_brief_enclosure.py`, "internal pocket" dibangun sebagai rongga
tertutup di dalam badan. Untuk proses CNC itu bukan part: pahat tidak punya jalan masuk, dan tidak ada satu pun cek
yang melihatnya, karena semua cek membaca resep dan ukuran, bukan apakah materialnya bisa dijangkau.

Cek barunya ada di sisi kernel, sesudah build, pada **solid yang benar-benar dibangun**:

- `cad_worker/cavity.mjs` — mesh solid disampel pada grid (ukuran sel dilaporkan di setiap jawaban), sel dianggap
  material bila sinar +x memotong permukaan ganjil kali, lalu flood fill dari batas grid memisahkan udara luar dari
  rongga yang terkurung. Sinar yang memotong ganjil pada benda tertutup berarti sinar itu menyerempet facet; baris
  seperti itu dibaca ulang pada sumbu y, bukan ditebak. Rongga setipis satu sel di permukaan dibuang sebagai artefak
  mesh (`discarded_skin_slivers`), jadi yang dilaporkan hanya rongga yang benar-benar terkurung.
- `cad_worker/dfm.mjs` — aturannya per proses. CNC (3-axis, 5-axis, turning), sheet metal, dan casting tanpa core:
  **merah**, "closed internal cavity cannot be machined: no tool access". LPBF/SLM/DMLS: rongga tertutup boleh,
  tapi wajib punya lubang evakuasi bubuk — tanpa itu **merah**, "closed cavity without powder escape hole". Proses
  yang tidak punya aturan (mis. `paper`) dijawab `not_checked`, bukan lulus.
- Sumber aturannya sama dengan yang sudah ada: baris LPBF di `design_flow.LPBF_LIMITS` ("powder evacuation for a
  closed cavity", ISO/ASTM 52911-1:2019 + Ceccanti et al. 2021) dan angka 0,5 mm dari `WALL_SOURCE["lpbf"]`.
  Angkanya dikirim dari `physics/dfm_rules.CAVITY_RULE` lewat `dfm: {process, powder_escape_min_mm}`; tes Python
  membaca `POWDER_ESCAPE_MIN_MM` di `cad_worker/dfm.mjs` dan memastikan kedua sisi memakai 0,5 mm yang sama.
- `/build` dan `/measure` sekarang menerima `dfm: {process}` dan mengembalikan `dfm.checks`; build yang tidak meminta
  DFM tidak menjalankan aturan apa pun (`dfm: null`), dan `/capabilities` mendaftar aturan, proses, dan batasnya.

Ceknya masuk putaran kerja seperti cek lain (`given_checks._dfm_rows`): verdict `fail` menjadi cek merah putaran itu,
`all_green` jadi salah, dan `work_loop` memilih remedy `open_the_cavity` — "cara berbeda", bukan angka baru — yang
memanggil penulisan ulang resep. Verdict `not_checked` dicatat sebagai catatan, tidak pernah sebagai lulus.

Prompt resep (`work_loop_ai.SYSTEM`) menyebut tafsiran default untuk enclosure CNC: "internal pocket = cavity open
from one face (shell or top pocket)", supaya penulisan ulang mengarah ke sana.

**Jalan brief enclosure persis** (`IDRIS_CAD_WORKER_URL=http://127.0.0.1:8082 python3 tools/run_brief_enclosure.py`):

```
dfm process: {"process": "cnc", "label": "assumed", "asked": {"process": "cnc", "assumed": true, "powder_escape_min_mm": 0.5}}
analytic: plate 119356.19 mm3, pocket 11200.00, datum 5301.44, corners 4105.43 -> 98749.32 mm3
status: done | rounds: 2
  round 1 | remedy: first build | contract: ok | red: [closed internal cavity ... 28 x 20 x 20 mm cavity of about 11200 mm3 at (44.6, 13.6, 15.6)]
  round 2 | remedy: re_recipe | contract: ok | red: []
kernel vs analytic: 98749.32 vs 98749.32 mm3 (0.000 % off)
dfm on the final recipe: closed internal cavity → pass ("every void is open to the outside at 1 mm cells")
```

Putaran 1 = rongga tertutup (lantai 6 mm, tutup 4 mm): ukuran dan kontrak hijau, **cek rongga merah**. Putaran 2 =
pocket yang sama dipotong dari muka atas: hijau, `done`. Volume kedua resep sama (98 749,32 mm³) — yang berubah
hanya apakah benda itu bisa dibuat, dan itulah yang sekarang dijaga cek.

Asumsi yang tetap ditulis terbuka: proses tidak disebut brief, jadi dipakai **cnc** dan dilabeli `assumed` dengan
alasannya; pocket 28 × 20 × 20 mm dengan sudut kiri-bawah di (31, 4) (brief tidak menyebut ukuran/posisi); lubang
pengikat M6 6 mm dari tiap sudut (di dalam R5, dan masih di dalam batas "sudut" kontrak).

**Angka & batas 3a:** deteksi memakai grid 1 mm (0,4 mm untuk pemeriksaan LPBF, supaya lubang 1 mm terlihat dan
lubang 0,3 mm di bawah batas 0,5 mm tetap merah); rongga yang lebih kecil dari satu sel bisa terlewat, dan itu
sebabnya `resolution_mm` ikut dilaporkan di setiap verdict. Aturan ini tidak menghitung sudut ondercut, akses pahat
per arah, atau jalur bubuk yang berliku — hanya keterhubungan rongga ke luar.

## Bagian 3b — flange nosel masuk kontrak (5 Des 2026)

Review menemukan hal kedua: pada brief nosel Uji tangga 2 yang persis, `brief_contract.from_brief` mengembalikan
`flanges: []`, padahal brief menulis "Inlet flange Ø110 mm, 8 mm thick". Pola 8 × M6 PCD 95 terbaca, flange-nya
tidak — jadi tidak ada yang membandingkan flange brief dengan resep.

Sekarang kontrak membacanya (`brief_contract._flange_rows`), dari kata-kata yang benar-benar dipakai engineer:

| Brief | Yang dibaca |
| --- | --- |
| `flange 110 mm x 8 mm with 8 x M6 …` (fixture nosel) | Ø110 × 8 |
| `inlet flange Ø110 mm, 8 mm thick` | Ø110 × 8 |
| `inlet flange Ø110 × 8 mm` | Ø110 × 8 |
| `flens Ø110 tebal 8 mm` | Ø110 × 8 |

Setiap baris membawa `quote` verbatim dari brief (`{"d_mm": 110.0, "t_mm": 8.0, "quote": "flange 110 mm x 8 mm"}`).
Flange yang hanya menyebut satu angka **tidak** menjadi baris: ukuran yang tidak disebut tidak dikarang (rule 3).
`from_read` menggabungkan baris reader dan baris aturan: kalau reader lupa flange, baris aturan tetap masuk dengan
label `found by fallback rules`, jadi pembacaan yang bolong tidak bisa mengecilkan part.

Pembanding resep ↔ kontrak juga berubah. Dulu ia hanya mencari angka 110 dan 8 di mana pun dalam resep — diameter
exit nosel bisa kebetulan 110. Sekarang:

1. **Kernel yang jadi hakim** kalau ada section: `design_loop` menambahkan section di tengah tebal flange
   (`brief_contract.flange_sections` → `z = t/2`, jadi `z=4` untuk flange 8 mm), dan `compare(..., measured=...)`
   membandingkan `outer_diameter` section itu dengan Ø brief (toleransi 1 mm). Verdict-nya membawa
   `flanges: [{brief, measured_at_z, measured_d_mm, source}]` sebagai bukti.
2. **Tanpa kernel**: resep harus benar-benar membuat disc-nya — sketch lingkaran Ø110 diikuti push 8 mm
   (`_flange_disc`), bukan sekadar memuat angka 110.

Kalau tidak ada keduanya, itu `mismatch`: "the brief sizes a Ø110 x 8 mm flange; the recipe has no Ø110 disc 8 mm
thick, and no section was measured at its height to show one".

**Kontrak keempat brief fixture setelah perubahan** (`brief_contract.from_brief`, dibaca apa adanya dari
`tests/fixtures/briefs/`):

| Fixture | `holes` | `patterns` | `pockets` | `fillets` | `flanges` | `bolt_patterns` |
| --- | --- | --- | --- | --- | --- | --- |
| `enclosure-manus.txt` | 1 × Ø15 @ (20, 25) | 4 sudut | 1 | R5 | — | — |
| `indonesian.txt` | 1 × Ø15 @ (20, 25) | 4 sudut | 1 | R5 | — | — |
| `nozzle-plain.txt` | — | — | — | — | **110 × 8** | 8 × M6 PCD 95 |
| `nozzle-full.txt` | — | — | — | — | **110 × 8** | 8 × M6 PCD 95 |

**Batas 3b:** yang diperiksa adalah diameter flange di tengah tebalnya dan bahwa resep membuat disc setebal itu.
Posisi flange di sepanjang sumbu nosel tidak diperiksa (brief tidak menyebutnya), dan flange non-lingkaran (kotak)
belum punya pembacaan sendiri — kontrak hanya mengenal flange bulat.

## Bagian 3c — lubang baut = clearance, lubang ulir = tap drill (5 Des 2026)

Temuan ketiga review: tes kernel membangun "M6" sebagai **Ø6**. Itu hanya benar kalau lubangnya sendiri yang diulir,
dan itupun salah angka (tap drill M6 = Ø5,0, bukan Ø6). Lubang tembus untuk baut adalah lubang clearance ISO 273:
M6 → **Ø6,6** (seri medium). Selisihnya 0,6 mm material, dan pada bolt circle itulah yang menentukan baut masuk
atau tidak.

Angkanya tidak diketik baru: `physics/catalog.METRIC` sudah memuat (pitch, tap drill, fine, medium, coarse) beserta
sumbernya (ISO 273:1979, dicek silang IS 1821:1987; ISO 261 + ISO 2306 untuk tap drill). Yang ditambahkan adalah
pembacaan maksud lubangnya (`hole_sizes.py`):

| Brief menulis | Dibaca sebagai | Label |
| --- | --- | --- |
| `8 x M6 bolt holes on a Ø95 mm circle` | 8 × **Ø6,6** di PCD 95 | `assumed` — "ISO 273 medium clearance" |
| `4 x M6 mounting holes at the corners` | 4 × Ø6,6 di sudut | `assumed` |
| `4 x M6 tapped holes` | 4 × **Ø5,0** + catatan ulir | `assumed` — "tap drill" |
| `a Ø6,6 mm hole` | Ø6,6 apa adanya | `given` — tidak dibaca ulang |

Kolom barunya ada di kontrak (`label`, `assumed_why`, `d_source`, `bolt`, `hole_kind`, `thread`) dan di
`cad_steps` (resep yang menulis `d: "M6"` diterjemahkan ke Ø6,6, atau Ø5,0 kalau langkahnya `kind: "tapped"`).
Ukuran yang tidak dikenal katalog (mis. `M99`) ditolak, tidak ditebak.

**Tes kernel dan angka analitik yang berubah** (dihitung ulang dengan diameter baru; `node --test` 25/25,
`node tests/container_check.mjs` 12 resep lulus di kontainer lokal):

| Tes | Rumus | Lama (Ø6) | Baru (Ø6,6) | Kernel |
| --- | --- | --- | --- | --- |
| 4 × M6 sudut, 80 × 50 × 30 | 80·50·30 − 4·π·3,3²·30 | 116 607,08 | **115 894,57** | 115 894,567 |
| Flensa Ø110 × 8, 8 × M6 PCD 95 | π·55²·8 − 8·π·3,3²·8 | 74 216,98 | **73 836,98** | 73 836,978 |

Tes lama yang memakai "M6" sebagai Ø6 sudah diganti (bukan dilonggarkan), dan alasannya tertulis di tesnya:
`a bolt hole is the ISO 273 medium clearance Ø6.6, not the bolt's own Ø6`.

**Brief enclosure persis setelah 3c** (`IDRIS_CAD_WORKER_URL=http://127.0.0.1:8083
python3 tools/run_brief_enclosure.py`): lubang pengikat sekarang Ø6,6, jadi volume akhirnya berubah dari 99 461,84
menjadi **98 749,32 mm³** (analitik 98 749,32; 0,000 %), tetap `done | rounds: 2` dengan putaran 1 merah karena
rongga tertutup dan putaran 2 hijau.

**Batas 3c:** seri clearance yang dipakai adalah **medium**; brief yang menyebut "close fit"/"loose fit" belum
membedakan seri fine/coarse (kolomnya ada di katalog, pembacaannya belum). Ulir halus (M6×0,75) belum dibedakan dari
ulir kasar saat memilih tap drill.
