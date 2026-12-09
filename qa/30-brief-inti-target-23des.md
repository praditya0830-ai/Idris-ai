# 30 brief inti — target 23 Dec 2026

Sumber: perintah Tim solver 8 Dec 2026. Isi kolom "Brief persis" sama dengan 30 brief pertama di
`qa/briefs-100.md` (baris 01–30), dan berkas `tests/fixtures/briefs/inti30-NN.txt` memuat satu brief per berkas,
satu baris, tanpa tambahan apa pun.

Kolom "Hasil yang diharapkan" adalah apa yang harus dibuktikan kernel pada part yang jadi, bukan janji bahwa model
akan menulis resep yang benar. Runner memakai kolom ini untuk menilai: `--briefs inti30`.

Catatan jujur: lampiran perintah (isi persis berkas ini) tidak sampai ke sesi ini. Karena itu 30 baris di bawah
diambil dari daftar yang sudah ada di repo, bukan dari lampiran. Bila lampiran berbeda, ganti kolom kedua dan
`tests/fixtures/briefs/inti30-NN.txt` bersama-sama; `tests/test_briefs_30.py` menjaga keduanya tetap sama.

| No | Brief persis | Hasil yang diharapkan |
|----|--------------|----------------------|
| 01 | A flat bracket 120 x 80 x 6 mm in S235 steel, four Ø9 holes 10 mm from each corner. | Bounding box 120 x 80 x 6 mm (toleransi 0,3 mm). Empat lubang Ø9 tembus, masing-masing 10 mm dari dua sisi terdekat. Bahan S235. |
| 02 | An L bracket, legs 60 and 40 mm, thickness 3 mm, width 40 mm, two M8 holes in the long leg. | Dua muka datar besar pada 90°, kaki 60 dan 40 mm, tebal 3 mm, lebar 40 mm. Dua lubang Ø9 (M8 clearance) di kaki panjang. |
| 03 | A U-channel 150 mm long, 50 mm wide, 20 mm deep, 2 mm wall, EN AW-6082 T6. | Panjang 150, lebar 50, dalam 20, tebal dinding 2 mm. Tiga muka datar: dua dinding dan satu alas, sudut 90°. Bahan EN AW-6082 T6. |
| 04 | A gusset plate, right triangle 100 x 100 mm, 5 mm thick, one Ø12 hole 20 mm from the right-angle corner. | Profil segitiga siku-siku 100 x 100, tebal 5 mm, satu lubang Ø12 tembus pada 20 mm dari sudut siku (x dan y). |
| 05 | A cover plate 90 x 90 x 4 mm, R10 corners, four M5 holes on a 70 mm bolt circle. | Bounding box 90 x 90 x 4. Empat sudut R10 (busur radius 10). Empat lubang Ø5,5 pada PCD 70, jarak sudut 90°, terpusat. |
| 06 | A shim 50 x 50 x 0.5 mm, 1.4301 stainless, no holes. | Bounding box 50 x 50 x 0,5 mm (toleransi 0,1 mm). Tidak ada lubang. Bahan 1.4301. |
| 07 | A mounting plate 200 x 150 x 8 mm, 6 x M6 clearance holes on a 160 x 110 grid. | Bounding box 200 x 150 x 8. Enam lubang Ø6,6 dengan jarak 160 mm pada satu arah dan 110 mm pada arah lain (grid 3 x 2). |
| 08 | A step bracket with a 25 mm step, 4 mm thick, 80 mm wide, two Ø11 holes. | Lebar 80, tebal 4, tinggi anak tangga 25 mm. Dua lubang Ø11 tembus. |
| 09 | A hinge leaf 80 x 40 x 3 mm with three Ø4 holes 12 mm apart. | Bounding box 80 x 40 x 3. Tiga lubang Ø4 tembus pada satu garis, jarak pusat ke pusat 12 mm. |
| 10 | A base plate 250 x 250 x 12 mm with a central Ø60 bore and four Ø14 corner holes 20 mm in. | Bounding box 250 x 250 x 12. Satu lubang Ø60 di tengah. Empat lubang Ø14, masing-masing 20 mm dari dua sisi terdekat. |
| 11 | A stiffener rib, 100 mm long, 30 mm tall, 5 mm thick, one 45° chamfer. | Panjang 100, tinggi 30, tebal 5. Satu chamfer 45° pada satu sisi ujung. |
| 12 | A clamp strap 60 mm wide, 3 mm thick, bent 180° around a Ø40 pipe, two M6 holes 45 mm apart. | Lebar 60, tebal 3, bentuk melengkung 180° dengan radius dalam 20 mm (Ø40). Dua lubang Ø6,6 dengan jarak pusat 45 mm. |
| 13 | A spacer plate 40 x 40 x 10 mm, central Ø10 through hole, 1 mm chamfer both sides. | Bounding box 40 x 40 x 10. Lubang Ø10 tembus di tengah. Chamfer 1 mm pada kedua sisi lubang. |
| 14 | A dial plate 70 mm diameter, 2 mm thick, six Ø3 holes on a Ø55 PCD. | Diameter luar 70, tebal 2. Enam lubang Ø3 pada PCD 55, jarak sudut 60°. |
| 15 | An angle bracket 50 x 50 x 50 mm, 4 mm thick, two Ø8 holes per leg, 10 mm from the edges. | Tiga kaki 50 mm, tebal 4. Dua lubang Ø8 per kaki, 10 mm dari tepi. |
| 16 | A floor plate 300 x 200 x 10 mm with a 10 mm deep, 100 x 60 mm pocket, R5 internal corners. | Bounding box 300 x 200 x 10. Pocket 100 x 60 x 10 mm terbuka dari atas, sudut dalam R5. Tidak ada rongga tertutup. |
| 17 | A retaining plate 60 x 30 x 6 mm with a 20 mm wide slot 40 mm long. | Bounding box 60 x 30 x 6. Satu slot tembus lebar 20 mm, panjang 40 mm, ukuran luar dua arah. |
| 18 | A wall plate 120 x 120 x 5 mm, four Ø10 holes, one 30 mm central cut-out. | Bounding box 120 x 120 x 5. Empat lubang Ø10. Satu potongan tembus 30 mm di tengah. |
| 19 | A shim pack: three plates 80 x 50 x 1 mm, stacked, two Ø8 holes. | Tiga part, masing-masing 80 x 50 x 1 mm, bertumpuk tanpa irisan, dua lubang Ø8 segaris pada ketiga part. |
| 20 | A corner brace 75 x 75 x 75 mm, 3 mm, one Ø6 hole per face. | Tiga kaki 75 mm, tebal 3. Satu lubang Ø6 pada setiap muka. |
| 21 | A shaft Ø20 x 200 mm with a 6 x 6 mm keyway 40 mm long, 45 steel. | Diameter 20, panjang 200. Alur pasak 6 x 6 x 40 mm yang terbuka ke luar pada satu sisi, bukan rongga tertutup. Bahan 45 steel. |
| 22 | A stepped shaft Ø30 to Ø20, 250 mm long, 50 mm step, C45. | Panjang total 250. Dua diameter: 30 mm sepanjang 200 mm dan 20 mm sepanjang 50 mm. Bahan C45. |
| 23 | A flange coupling, Ø120 outer, Ø30 bore, 20 mm thick, 6 x M8 on a Ø95 PCD. | Diameter luar 120, tebal 20, bore Ø30 tembus. Enam lubang Ø9 pada PCD 95, jarak sudut 60°. |
| 24 | A spur gear, module 2, 30 teeth, 20 mm face width, 20° pressure angle, 4140. | Lebar muka 20. Kernel menghitung 30 gigi pada potongan tengah tebal, diameter kepala 64 mm ±1 % (m2, z30). Bahan 4140. |
| 25 | A timing pulley 40 teeth, 10 mm pitch, 20 mm wide, Ø12 bore with a keyway. | Lebar 20, diameter pitch 400/π ≈ 127,3 mm. Bore Ø12 tembus dengan alur pasak yang terbuka ke luar. 40 gigi terukur. |
| 26 | A bushing Ø25 ID, Ø30 OD, 25 mm long, bronze. | Diameter luar 30, bore 25 tembus, panjang 25. Bahan bronze. |
| 27 | A collar Ø40 OD, Ø20 bore, 12 mm long, two M5 clamp screws. | Diameter luar 40, bore 20 tembus, panjang 12. Dua lubang M5 (Ø4,2 atau Ø5) melintang pada satu sisi. |
| 28 | A hub Ø60 OD, Ø25 bore, 30 mm long, six Ø6 holes on a Ø48 PCD. | Diameter luar 60, tebal 30, bore Ø25 tembus. Enam lubang Ø6 pada PCD 48, jarak sudut 60°. |
| 29 | A worm wheel blank Ø100, 25 mm thick, Ø30 bore. | Diameter luar 100, tebal 25, bore Ø30 tembus. Tanpa gigi: blank, dan itu dinyatakan. |
| 30 | A shaft end cap Ø45, 8 mm thick, 4 x M4 on a Ø35 PCD. | Diameter luar 45, tebal 8. Empat lubang Ø4,5 pada PCD 35, jarak sudut 90°. |
