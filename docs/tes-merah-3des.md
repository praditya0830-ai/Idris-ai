# Tes merah, 3 Des 2026

Perintah: `perintah-freebuff-perbaiki-17-tes-merah.md` (tim solver + tim UI). Repo `praditya0830-ai/Idris-ai`,
base `main` = `a41c50a`. Tidak ada merge dan tidak ada push ke `main`: semua perbaikan ada di branch PR masing-masing,
dan urutan merge di bawah adalah urutan yang sudah diuji.

## Angka

Dijalankan dengan `pytest -q -p no:cacheprovider`, tanpa jaringan dan tanpa kunci API (seperti CI), 4 vCPU.

| Pohon | failed | passed | skipped | waktu |
|---|---|---|---|---|
| `main` (`a41c50a`) di CI, checkout `Idris-ai/` (angka tim solver; di sini tidak bisa diulang persis karena worktree bernama lain) | 16 | 1288 | 11 | — |
| `main` (`a41c50a`), dijalankan di worktree ini (folder `wt/main`, **bukan** `Idris-ai`) | 17 | 1287 | 11 | 17 m 43 s (mesin dipakai dua run sekaligus) |
| `main` + #73…#82 (berurutan, sebelum perbaikan) | 14 | 1394 | 11 | — (laporan tim solver; 13 di antaranya saya ulang dan cocok) |
| **sesudah perbaikan**: `main` + #83 + #84 + #73…#82 berurutan | **0** | **1407** | **11** | 9 m 42 s |

Selisih 16 vs 17 itu **tes `test_exchange_audit` yang sama** yang membuat tim UI melihat 17: tes itu menuntut folder
checkout-nya bernama `Idris-ai`, jadi di worktree ini ia gagal dan di CI (yang checkout ke `Idris-ai/`) lulus. Itu
sebabnya #84 mengubah tesnya: folder yang tidak dilacak git dilewati, dan paket yang terlacak harus berada di dalam
repo, bukan sekadar bernama mirip. Sesudah #84, keduanya sama: 0 failed di mana pun checkout-nya.

Urutan merge yang diuji (semua bersih, tanpa konflik, di atas `main` `a41c50a`):

`solver/brief-read-failure-asks` (#83) → `solver/red-suite-3dec` (#84) → #73 → #74 → #75 → #76 → #77 → #78 → #79 →
#80 → #81 → #82

17 merah di mesin tim UI = 16 di atas + `test_exchange_audit.py` (lihat tabel 2).

## Tabel 1 — 16 merah lama di `main`

| No | Tes | Penyebab | PR penyebab | Perbaikan (file + baris) | Status |
|---|---|---|---|---|---|
| 1–8 | `tests/test_design_basis.py` (8 tes) | kontrak sebelum aturan A: tes memanggil `flow.variants()` yang membangun semua varian sendiri. Sejak #72 (aturan 10) varian adalah pratinjau dan baru dibangun saat dipilih (`flow.build_variant`) | #72 (sudah di `main`) | #82: tes memanggil builder; klaim lama tidak dilonggarkan, ditambah satu klaim baru (pratinjau bukan varian terbangun) — `tests/test_design_basis.py` | hijau |
| 9 | `test_cad_codegen.py::test_free_form_design_requests_route_to_cad` | **bug nyata**: "design 3 kW 3000 rpm" dibaca sebagai permintaan objek bebas, jadi brief gearbox akan membangun part acak | – (bug di `main`) | #82: `cad_codegen.py:214-218` — daya + rpm tanpa objek = kebutuhan gearbox, bukan part | hijau |
| 10–14 | `tests/test_brief_robust.py` (5 tes) | kontrak 21 Nov "tanya dulu": brief yang **terbaca** pun harus `continue=False`, jadi tidak ada desain yang pernah mulai. Aturan 4 (2 Des) menghapus alur itu ("Bangun dulu, tanya menyusul"; "alur brief yang bertanya dulu sebelum membangun (21 Nov)" ada di daftar Yang DIHAPUS) | #76 (aturan 2 Des) | #83 `solver/brief-read-failure-asks`: tes mengikuti aturan 4 — 4 jawaban tak terbaca (prosa, kosong, timeout, tanpa pertanyaan) tetap **bertanya dan tidak mendesain**, 3 jawaban yang terbaca (objek terpotong yang diperbaiki `llm._close_json`, fence ```` ```json ````, jawaban penuh) **masuk desain** dengan pertanyaan pembaca di samping hasil. Tidak ada kode produksi yang diubah: perilakunya sudah benar, tesnya yang memegang kontrak lama — `tests/test_brief_robust.py:128,142,161` | hijau |
| 15 | `test_cad_router.py::test_main_uses_the_router_before_the_keyword_rules` | tes struktural: membaca `main.py` dan mencari urutan string, bukan perilaku. Berubah merah setiap kali penjaga itu diubah sah (mis. #74 mengubah `if` menjadi `elif` + cek repair) | – (tes lama) | #82: dua **tes perilaku** yang mengirim satu `POST /chat` dengan router dan aturan kata kunci dipalsukan, lalu memeriksa urutannya (`["router"]` saat router menjawab — aturan tidak pernah ditanya; `["router", "rules"]` saat router diam) dan baris `STEP_ROUTE` — `tests/test_cad_router.py:122,139` | hijau |
| 16 | `test_features_rung.py::test_twenty_requests_features_versus_code` | **bug nyata**: `feature_recipe.pocket_steps` menghitung sendiri ukuran pocket (`L-2T` = 104, `W-2T` = 64) dan memotong dengan `-PD`, sehingga penjaga aturan 3 menolak angka resep template sendiri ("a number is used outside the design basis") dan part jatuh ke rung code | – (bug di `main`) | #84: ukuran pocket menjadi angka **`computed`** di part spec (`part_spec.py:290-301`: inset satu tebal dinding tiap sisi, dengan `method` + `from`, bisa diubah engineer), template memakainya (`feature_recipe.py:189-207`), dan `unsourced_numbers` membandingkan **magnitudo** dua sisi (`feature_recipe.py:609`) — potongan `-5` adalah kedalaman `5` yang diberikan. Target 18 **tidak** diturunkan: hasil 18 features / 2 code / 0 failed. Dua yang tersisa ("a bracket for the workshop" tanpa ukuran, "curved aerodynamic fairing") ditulis di `docs/missing-features.md` (aturan 5) | hijau |

## Tabel 2 — merah ke-17 (mesin tim UI)

| Tes | Penyebab | Perbaikan (file + baris) | Status |
|---|---|---|---|
| `test_exchange_audit.py::test_new_packages_are_the_ones_in_this_repo` | tes menghitung setiap paket di `sys.path` dan menuntut folder bernama "Idris-ai". Di mesin tim UI ada salinan `ai/` dari checkout lain yang lebih awal di `sys.path`, dan worktree/rename juga membuat tes gagal | #84: folder yang **tidak dilacak git** dilewati dengan nama + alasannya (bukan bagian repo ini), dan paket yang terlacak harus berada **di dalam** repo (`ROOT`), bukan sekadar bernama mirip — `tests/test_exchange_audit.py:29,57` | hijau (di CI dan di sini); di mesin dengan `ai/` liar tesnya `skip` dengan alasan tertulis |

## Tabel 3 — 7 regresi baru dari #73–#82

| Tes | PR penyebab | Penyebab | Perbaikan (file + baris) | Status |
|---|---|---|---|---|
| `test_chat_trace::test_a_build_turn_adds_the_shape_class_to_the_route_step` | #74 | `_concept_decision` mengembalikan `"job"` untuk **setiap** route `free_design`, termasuk saat ada desain terbuka. Router tidak bisa membedakan edit dari brief (keduanya `free_design`), jadi "make the holes M10" memulai job kedua dan langkah build tak pernah muncul di trace | #74: bila ada desain terbuka dan kalimatnya bukan brief baru, pintu edit yang dipakai (`main.py:361`); `_new_design_message` wajib punya kata kerja desain + ukuran, atau menyebut part yang tidak sama dengan yang terbuka (`main.py:299-326`) | hijau |
| `test_chat_trace::test_a_failed_edit_is_a_failed_step_with_the_ladder_reasons` | #74 | sama | sama | hijau |
| `test_shape_family::test_chat_checks_the_family_before_it_reaches_a_prompt` | #74 | `_open_text` menyambung tiga field kosong menjadi `"  "` yang **truthy**, jadi setiap context dianggap punya desain terbuka dan kalimat yang menyebut objek apa pun dibaca sebagai brief baru | #74: `main.py:273` — hasilnya di-`strip()` | hijau |
| `test_shape_family::test_a_family_that_cannot_be_read_is_dropped_and_the_answer_says_why` | #74 | sama | sama | hijau |
| `test_design_rules_doc::test_the_visual_check_after_a_build_asks_for_no_limit` | #79 | cek visual dipindah ke tiga sudut yang benar-benar dirender worker (`iso/top/front`, `GET /capabilities`), tetapi tes masih mengirim `side`; `normalize()` membuangnya sehingga cek berhenti di "2 of 3 views" sebelum memanggil vision | #79: tes memakai tiga sudut worker (`tests/test_design_rules_doc.py`), dan teks modul (docstring, system prompt, dua label `source`) ikut menjadi `front` — `design_check.py:20` dan sekitarnya | hijau |
| `test_self_check::test_without_three_views_the_check_is_unavailable_and_says_why` | #79 | sama; tes menuntut kata "side" di alasan | #79: fixture `_views()`/`_finding()` memakai `front`, dan alasan yang diperiksa adalah sudut yang benar-benar kurang (`front`) — `tests/test_self_check.py` | hijau |
| `test_work_loop_route::test_a_green_build_is_done_and_says_the_worker_it_used` | #79 (tes baru) + kebocoran di `tests/test_llm_discuss.py` | `tests/test_llm_discuss.py` menulis `GEMINI_API_KEY` dan `IDRIS_LLM_ORDER=gemini` langsung ke `os.environ` (plus `llm.call_provider` palsu) dan tidak pernah mengembalikannya. Semua tes sesudahnya melihat AI "terpasang", jadi route work loop menjalankan cek visual sungguhan → 12 putaran, `not_finished`. Sendirian tesnya lulus, di suite penuh merah | #84: fixture autouse mengembalikan env dan `llm.call_provider`/`llm._call_one` setelah tiap tes — `tests/test_llm_discuss.py:21`. Bukti: `pytest tests/test_llm_discuss.py tests/test_work_loop_route.py` → 15 passed | hijau |

## CI: supaya tidak tersembunyi lagi

- Job baru **`Full suite (PR)`** di `.github/workflows/tests.yml`: `pytest -q` atas **seluruh** suite di setiap pull request (tanpa daftar file). Job `fast` yang lama menyebut file satu per satu, jadi tes yang tidak disebut bisa merah berminggu-minggu — 16 tes melakukannya.
- **Serial, timeout 15 menit** — dengan angka, bukan tebakan:
  - seluruh suite di runner GitHub: **5 m 29 s dan 9 m 6 s** di dua run (`15 failed, 1286 passed, 14 skipped` di branch #84 yang baru membawa sebagian rantai — run `47113985460` dan `47115426912`), jadi batas 15 menit cukup;
  - seluruh suite di mesin 4 vCPU di sini: **9 m 42 s**, 0 failed (1407 passed, 11 skipped);
  - paralel dicoba lebih dulu dan hasilnya **lebih buruk**: `-n auto --maxprocesses 4` lewat 15 menit dan dibatalkan di 93% (run `144247414195`), dan dengan 4 worker di mesin yang sibuk dua tes nyata gagal karena rebutan CPU — `test_dfm_part::test_a_20k_triangle_mesh_is_measured_in_under_five_seconds` dan `test_analyses::test_modal_job` — lalu hijau saat serial (`2 failed, 1405 passed` vs `0 failed, 1407 passed`). Gate yang merah karena runner sibuk lebih buruk daripada gate yang lambat.
  - tidak ada satu tes pun yang dilewati di job ini: `pytest -q` atas seluruh file, tanpa daftar file.
- Menjadikan required (admin repo, sekali, **setelah rantai ini masuk** — sebelum itu PR yang hanya membawa sebagian rantai memang merah karena merahnya ada di `main`): **Settings → Branches → `main` → Require status checks to pass before merging →** tambahkan **`Full suite (PR)`** dan **`Fast solver + API tests`**.

## Yang belum selesai, dan alasannya

- **Dijalankan dengan kunci API.** Tidak ada kunci provider di mesin ini, jadi putaran kedua ("kalau tersedia, dengan kunci") tidak bisa dijalankan. Semua tes AI memakai fungsi palsu, sama seperti CI; yang diuji adalah jalur dan bentuk panggilannya, bukan jawaban model sungguhan.
- **11 skip** (`pytest -q`): CalculiX dan gmsh tidak terpasang — `tests/test_fea_benchmarks.py` (5), `tests/test_fea_static.py:281` (1), `tests/test_fea_thermal.py` (5). Alasan tiap skip datang dari tesnya sendiri, bukan dari perintah ini, dan tidak ada tes yang dihapus.
- **Docker** tidak ada di mesin ini, jadi job container (`cad-worker.yml`, `fea-worker` di `tests.yml`) hanya bisa diverifikasi di CI.
- **Job `Full suite (PR)` merah di PR #82/#83/#84 sendiri.** Bukan karena perbaikannya: merahnya adalah sisa merah `main` yang belum masuk karena urutan merge (mis. #84 tidak membawa perbaikan #82). Sesudah keduabelas PR masuk, `main` hijau dan setiap PR baru bergantung pada job ini dengan benar — itu sebabnya ia baru dijadwalkan *required* setelah rantai ini masuk.
