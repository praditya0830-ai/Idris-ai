# Fitur CAD yang belum ada di IDRIS (aturan 5)

`specs/aturan-desain-idris.md` aturan 5: part dibangun dengan fitur CAD di IDRIS Studio; bentuk yang tidak bisa
dibuat dengan fitur yang ada **hanya bagian itu** yang ditulis sebagai satu langkah "AI code step" di feature tree
yang sama, dan setiap langkah itu dicatat di sini supaya nanti jadi fitur CAD sungguhan.

Daftar ini adalah sumber yang sama dengan `ai_code_steps.SHAPE_HINTS` (nama bentuk + kata yang dikenali). Kalau
sebuah permintaan menyebut bentuk di bawah, langkah fitur tetap ada dan hanya bentuk itu yang jadi kode. Kalau
ladder tidak menemukan template sama sekali, seluruh part jatuh ke rung code — itu bukan "fitur yang belum ada",
itu template yang belum ada, dan tetap dihitung sebagai `code` di `tests/test_features_rung.py`.

| Bentuk yang belum ada | Contoh permintaan | Kata yang dikenali | Yang dibutuhkan supaya jadi fitur |
|---|---|---|---|
| Internal teardrop channel | "nozzle with an internal helical cooling channel 2 × 2 mm" | teardrop, internal channel, cooling channel, saluran pendingin | fitur *sweep along a helix + cut* dengan profil teardrop dan parameter pitch/tinggi/dinding |
| Organic surface | "curved aerodynamic fairing for the nose 400 mm", "gyroid lattice", "topology result" | organic, lattice, gyroid, sculpted, aerodynamic, airfoil, fairing, double curve, freeform, impeller, blade, helmet, nose cone, bodyshell, saddle, spoiler | fitur *loft/surface from curves* dan *subdivision surface*; sekarang hanya bisa dari kode |
| Threaded or knurled solid | "M20 × 2.5 threaded shaft", "knurled knob" | thread, knurl, ulir | fitur *thread* dan *knurl* parametrik (pitch, major diameter, panjang) |
| Swept or helical form | "helical spring", "worm screw", "auger 200 mm" | helix, helical, sweep, spring, worm, auger, screw conveyor | fitur *sweep* dengan path 3D dan opsi twist |

Bentuk yang **bukan** fitur yang belum ada, tapi tetap tidak bisa dibangun dari fitur hari ini:

- Permintaan tanpa satu pun ukuran dan tanpa bentuk yang bisa dibaca ("a bracket for the workshop"): tidak ada
  spec, jadi tidak ada template. Ini urusan aturan 4 (bertanya), bukan fitur.
- Bentuk yang template-nya belum ada seluruhnya.   Daftar template yang ada: `plate`, `plate_pocket`, `bracket_l`,
  `channel`, `gusset`, `flange`, `shaft_step`, `tube`, `housing`, sheet metal (`smbase` + fold/punch).
  (#75 menambahkan template nozzle di branch `solver/revolved-parts-not-sheet`; dokumen ini menyusul di PR itu.)
  Bentuk di luar daftar itu jatuh ke rung code dan dilaporkan sebagai template yang belum ada, bukan sebagai fitur
  yang belum ada.

Hitungan 3 Des 2026 (`tests/test_features_rung.py`, 20 permintaan): **18 features, 2 code, 0 failed**. Dua yang
`code` adalah "a bracket for the workshop" (tanpa ukuran) dan "curved aerodynamic fairing" (organic surface, baris
kedua tabel di atas).
