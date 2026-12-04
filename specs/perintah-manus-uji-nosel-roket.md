# Uji A: nosel roket (brief dari laporan Manus, 2 Des 2026)

Brief ini dikirim **satu kali** ke `POST /chat` pada uji 2 Des 2026. Balasannya 11 detik, bertanda
"via IDRIS AI (IDRIS feature recipe (validated))", berisi 10 langkah fitur untuk **Flange** dengan ukuran sheet
metal (`bend_radius_mm`, `k_factor`), satu langkah kode AI yang kosong, dan kotak merah "The feature tree was not
opened. Step 11 uses a feature this build cannot make: 'ai_code_step'". Tidak ada bar 6 tahap, umpan aktivitas,
atau 5 pratinjau.

Teks brief (kata-kata engineer, bukan angka yang ditambahkan IDRIS):

> Design a rocket nozzle for a LEAP 71 style test: inlet diameter 70 mm, convergent angle 30 degrees, throat
> diameter 30 mm, exit diameter 90 mm, wall 1.5 mm, flange 110 mm x 8 mm with 8 x M6 clearance holes on a 95 mm
> PCD, an internal helical cooling channel 2 x 2 mm, laser powder bed fusion in Inconel 718.

Angka yang harus muncul di desain, dengan labelnya:

| Ukuran | Nilai | Label |
| --- | --- | --- |
| Inlet Ø | 70 mm | given |
| Sudut convergent | 30° | given |
| Throat Ø | 30 mm | given |
| Exit Ø | 90 mm | given |
| Tebal dinding | 1,5 mm | given |
| Flange | Ø110 × 8 mm | given |
| Lubang flange | 8 × M6, clearance ISO 273 (6,6 mm) | given + table |
| PCD | 95 mm | given |
| Saluran pendingin | helix 2 × 2 mm | given (satu AI code step bernama) |
| Panjang bell | 0,8 × (R_exit − R_throat) / tan 15° | computed (Rao 80 %) |
| Panjang convergent | (R_inlet − R_throat) / tan 30° | computed |

Proses: laser powder bed fusion (LPBF), material Inconel 718. Tidak ada ukuran sheet metal di part ini.
