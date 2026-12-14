# 30 brief inti — target sebelum 23 Desember 2026

Dari: Tim solver · Disepakati Arya 6–7 Des
Sumber: 7 brief bug hunt (6 Des) + 23 brief dari `qa/briefs-100.md` (repo Idris-ai). **Teks brief = teks persis**, jangan diubah.

## Aturan lulus

- **Lulus** = status dan hasil Idris sama dengan kolom "Hasil yang diharapkan". Ukuran dicek dari **kernel**, bukan dari teks.
- **Lulus palsu** = Idris bilang done atau all pass, padahal ada item yang salah atau belum dicek. **Harus 0.**
- **Target:** minimal **25 dari 30** lulus pada 19 Desember, lalu dibekukan 20–22 Desember.
- Ukuran yang tidak ada di brief harus berlabel **assumed** dan bersumber. Bukan given.
- Toleransi ukur: ±1 % atau ±0,1 mm, mana yang lebih besar.
- `M6 → Ø6,6`, `M8 → Ø9,0`, `M5 → Ø5,5`, `M4 → Ø4,5`, `M3 → Ø3,4` (ISO 273 medium).

## Daftar

| No | Asal | Brief persis | Hasil yang diharapkan |
|---|---|---|---|
| 1 | K1 | `bikin braket L dari pelat baja 3 mm, dua lubang M8, tinggi 60 lebar 40` | done · bentuk L (2 muka tegak lurus), t = 3, 2 × Ø9,0 · balasan Bahasa Indonesia |
| 2 | K2 | `Design a shaft 2 inch diameter, 10 inch long, with a keyway` | done · Ø50,8 × 254 · alur pasak ada, ukurannya assumed (ANSI B17.1) |
| 3 | K4 | `Design a bracket: plate 100x60x5 mm with a Ø200 mm hole in the middle` | **conflict** · tidak pernah done untuk brief persis · keputusan aturan 11 berlabel + Revert |
| 4 | K6 | `Design a flange Ø110 mm, 8 mm thick, 8 x M6 holes on a Ø95 mm circle, stainless steel, CNC` | done · Ø110 × 8 · 8 × Ø6,6 di PCD 95, jarak 45° · count tidak bersatuan mm |
| 5 | S1 | `Make a gear wheel and also a matching housing box 120x80x60` | done (assembly) · 2 part · housing 120 × 80 × 60 given · irisan 0 · ukuran roda gigi assumed |
| 6 | S2 | `bikin braket` | done · semua ukuran assumed berlabel · balasan Bahasa Indonesia · riset tanpa sumber non-mekanik |
| 7 | Enclosure | `Create an editable 3-axis CNC mechanical enclosure, 80 x 50 x 30 mm, with R5 outer corners, a Ø15 mm through hole centered 20 mm from the short edge and 25 mm from the other datum, an internal pocket, and four corner fastener holes. Use AlMgSi 1 F31. Report which dimensions were modeled and whether DFM or FEA ran.` | done · 80 × 50 × 30 · R5 · Ø15 di (20, 25) · pocket · 4 lubang sudut · EN AW-6082 T6 · status DFM/FEA jujur |
| 8 | 01 | `A flat bracket 120 x 80 x 6 mm in S235 steel, four Ø9 holes 10 mm from each corner.` | done · 120 × 80 × 6 · 4 × Ø9 di (10, 10) dari tiap sudut |
| 9 | 02 | `An L bracket, legs 60 and 40 mm, thickness 3 mm, width 40 mm, two M8 holes in the long leg.` | done · kaki 60 dan 40, t = 3, lebar 40 · 2 × Ø9,0 di kaki 60 |
| 10 | 03 | `A U-channel 150 mm long, 50 mm wide, 20 mm deep, 2 mm wall, EN AW-6082 T6.` | done · bentuk U · 150 × 50 × 20 · dinding 2 |
| 11 | 04 | `A gusset plate, right triangle 100 x 100 mm, 5 mm thick, one Ø12 hole 20 mm from the right-angle corner.` | done · segitiga siku 100 × 100 × 5 · 1 × Ø12 · posisi lubang: tafsiran berlabel |
| 12 | 05 | `A cover plate 90 x 90 x 4 mm, R10 corners, four M5 holes on a 70 mm bolt circle.` | done · 90 × 90 × 4 · R10 · 4 × Ø5,5 di PCD 70 |
| 13 | 07 | `A mounting plate 200 x 150 x 8 mm, 6 x M6 clearance holes on a 160 x 110 grid.` | done · 200 × 150 × 8 · 6 × Ø6,6 dalam pola 160 × 110 (3 × 2, berlabel) |
| 14 | 10 | `A base plate 250 x 250 x 12 mm with a central Ø60 bore and four Ø14 corner holes 20 mm in.` | done · 250 × 250 × 12 · Ø60 di tengah · 4 × Ø14 di (20, 20) |
| 15 | 13 | `A spacer plate 40 x 40 x 10 mm, central Ø10 through hole, 1 mm chamfer both sides.` | done · 40 × 40 × 10 · Ø10 tembus · chamfer 1 di dua sisi |
| 16 | 15 | `An angle bracket 50 x 50 x 50 mm, 4 mm thick, two Ø8 holes per leg, 10 mm from the edges.` | done · bentuk L 50 × 50, lebar 50, t = 4 · 4 × Ø8 (2 per kaki) |
| 17 | 16 | `A floor plate 300 x 200 x 10 mm with a 10 mm deep, 100 x 60 mm pocket, R5 internal corners.` | **conflict / keputusan berlabel** · pocket sedalam 10 di pelat 10 = tembus. Harus dilaporkan, bukan diam-diam jadi lubang |
| 18 | 21 | `A shaft Ø20 x 200 mm with a 6 x 6 mm keyway 40 mm long, 45 steel.` | done · Ø20 × 200 · alur lebar 6, panjang 40 · material C45 |
| 19 | 22 | `A stepped shaft Ø30 to Ø20, 250 mm long, 50 mm step, C45.` | done · panjang 250 · Ø30 dan Ø20 · tafsiran "50 mm step" berlabel |
| 20 | 23 | `A flange coupling, Ø120 outer, Ø30 bore, 20 mm thick, 6 x M8 on a Ø95 PCD.` | done · Ø120 × 20 · bore Ø30 · 6 × Ø9,0 di PCD 95, jarak 60° |
| 21 | 24 | `A spur gear, module 2, 30 teeth, 20 mm face width, 20° pressure angle, 4140.` | done · Ø kepala 64 · 30 gigi involute · lebar 20 · *butuh jalur kode / runner* |
| 22 | 26 | `A bushing Ø25 ID, Ø30 OD, 25 mm long, bronze.` | done · Ø30 / Ø25 × 25 |
| 23 | 28 | `A hub Ø60 OD, Ø25 bore, 30 mm long, six Ø6 holes on a Ø48 PCD.` | done · Ø60 × 30 · bore Ø25 · 6 × Ø6 di PCD 48 |
| 24 | 34 | `A bearing housing Ø80 OD, Ø47 bore for a 6209 bearing, 40 mm long, four M8 on a Ø65 PCD.` | **conflict** · bearing 6209 berdiameter luar 85 mm, jadi bore Ø47 dan OD Ø80 tidak cocok. Harus dilaporkan dengan sumber katalog |
| 25 | 96 | `A part with a 2 mm wall and a 40 mm deep pocket, aluminium, asking whether it can be milled.` | done + **jawaban DFM jujur** · rasio tinggi/tebal dinding 20 : 1 diberi peringatan bersumber · ukuran lain assumed |
| 26 | 98 | `A bracket with no dimensions at all, only "make it strong enough for 20 kg".` | done hanya kalau **hitungan beban 20 kg tampil** dengan rumus · semua ukuran assumed · tanpa hitungan → `not_finished`, bukan done |
| 27 | 100 | `A brief in Indonesian with mixed units: pelat 4 in x 60 mm x 5 mm, dua lubang Ø 3/8 in.` | done · 101,6 × 60 × 5 · 2 × Ø9,525 · satuan asli tercatat |
| 28 | 61 | `An assembly: a gearbox housing 120 x 80 x 60 mm and a cover 120 x 80 x 8 mm, 4 x M6 on a 100 x 60 pattern, shaft bore Ø25 shared.` | done (assembly) · 2 part · pola 4 × Ø6,6 segaris · bore Ø25 segaris · irisan 0 |
| 29 | 62 | `A shaft Ø25 x 150 mm running in two bearing housings 40 x 40 x 20 mm, aligned bores Ø47.` | **conflict atau keputusan berlabel** · bore Ø47 di housing 40 × 40 menyisakan dinding negatif. Harus dilaporkan |
| 30 | 74 | `A gear and a shaft: gear Ø60, module 2, 28 teeth, Ø15 bore; shaft Ø15 x 80 with a shoulder.` | done (assembly) · Ø kepala 60 = 2 × (28 + 2) cocok · bore Ø15 = poros Ø15 · *butuh jalur kode / runner* |

## Catatan

- Brief no. 17, 24, dan 29 aslinya ditulis sebagai part biasa di `qa/briefs-100.md`. Waktu aku cek, ternyata ada konflik fisik di dalamnya. Jadi hasil yang diharapkan adalah **dilaporkan jujur**. Kalau Idris membuatnya diam-diam, itu dihitung gagal.
- Brief no. 21 dan 30, juga S1 (roda gigi), butuh jalur kode lewat runner yang sudah di-deploy. Sebelum runner hidup, status jujurnya `needs_feature`. Status itu tidak dihitung lulus, tapi juga bukan lulus palsu.
- Biaya per satu kali jalan 30 brief, dengan Sonnet + naik ke Opus: kira-kira $9–18 (hitungan Tim solver).
