# Aturan desain IDRIS yang berlaku

Ditetapkan oleh Arya, 29 Nov 2026. Diperbarui 1 Des 2026: varian berupa pratinjau, dan baru dibangun saat diklik. Diperbarui 2 Des 2026: putaran kerja sampai semua cek lolos (no. 11).
Dokumen ini menggantikan semua aturan alur desain sebelumnya. Satu-satunya pengecualian adalah arsip Oktober di bagian akhir: arsip itu disimpan, tapi tidak dipakai.
Kalau ada kode, spesifikasi, atau perintah lain yang bertentangan dengan dokumen ini, dokumen ini yang benar.

Hanya ada tiga aturan alur:
- Desain part
- Mini assembly (2–5 part)
- Big assembly (lebih dari 5 part)

Ketiganya memakai dasar bersama di bawah ini.

## Dasar bersama (berlaku di ketiga aturan)

1. **Chat IDRIS hanya wadah untuk ngobrol.** Perintah desain tidak boleh ditolak dan tidak boleh dibelokkan oleh aturan kata kunci.
2. **Claude yang membaca dan memutuskan maksud perintah:** part, mini assembly, big assembly, pertanyaan tentang part yang terbuka, hitungan, atau ngobrol. Aturan kata kunci hanya cadangan saat Claude tidak tersedia, dan hasilnya diberi label.
3. **Aturan angka.** Setiap angka punya satu label:
   - **given:** dari engineer;
   - **computed:** dihitung solver atau rumus bersumber dari angka yang ada. Angka yang kurang tapi bisa dihitung, dihitung, tidak ditanyakan;
   - **assumed:** tidak ada sama sekali, jadi diambil nilai realistis dari riset (referensi, standar, produk sejenis). Sumbernya ditulis dan engineer bisa mengubahnya.

   Angka tanpa label tidak boleh ada. AI tidak boleh mengarang angka tanpa sumber.
4. **Bangun dulu, tanya menyusul.** Pertanyaan muncul di samping hasil, bukan sebagai pengganti hasil. IDRIS bertanya duluan hanya kalau produknya sendiri tidak jelas, atau ada beban yang menyangkut keselamatan manusia yang tidak disebut. Pertanyaan itu pun disertai asumsi default.
5. **Membangun part: WAJIB memakai fitur CAD di IDRIS Studio** (feature tree: sketch, extrude, revolve, hole, fillet, pocket, sheet metal, dan lainnya), supaya engineer bisa melihat dan mengedit tiap langkah.
   - Kalau ada bentuk yang tidak bisa dibuat dengan fitur CAD yang ada (misalnya saluran internal teardrop atau permukaan organik), HANYA bagian itu yang dibuat dengan kode AI. Bagian itu menjadi satu langkah "AI code step" di feature tree yang sama, dengan nama dan penjelasan. Langkah lain tetap memakai fitur CAD.
   - Seluruh part dibuat dengan kode AI hanya kalau jalur fitur gagal total. Kalau kode AI juga gagal → laporan gagal yang tersimpan.
   - Setiap AI code step dicatat sebagai "fitur yang belum ada di IDRIS" (nama bentuk + contoh), supaya nanti bisa dijadikan fitur CAD sungguhan.
   - Hasil kernel dicek terhadap ukuran "given".
   - Hasil yang tidak cocok ditandai, tidak pernah ditampilkan sebagai sukses.
6. **Analisis yang diminta** (FEA, DFM, thermal, flat pattern, topology, dan lainnya) selalu dilaporkan dengan salah satu status: **jalan** (angka + sumber), **butuh input** (sebut yang kurang), atau **belum tersedia** (alasan dari solver).
7. **Bahasa:** balas dalam bahasa penanya, dengan English sebagai bahasa utama.
8. **Tidak ada batas waktu desain** (keputusan Arya, 29 Nov).
   - Part sederhana boleh cepat. Part kompleks boleh makan waktu berapa lama pun yang dibutuhkan supaya hasilnya akurat dan sesuai brief.
   - Batas 90 detik per panggilan AI (`llm.call_provider timeout=90`) dan batas waktu per part DIHAPUS untuk pekerjaan desain.
   - Claude boleh berpikir panjang. Untuk claude-sonnet-5-5:
     - pakai adaptive thinking: `thinking: {"type": "adaptive"}`, dan effort diletakkan di `output_config: {"effort": ...}`, **bukan** di dalam `thinking` (sumber: platform.claude.com, adaptive thinking / effort). JANGAN pakai `budget_tokens`, karena di model 4.7 ke atas parameter itu ditolak dengan error 400;
     - effort `high` untuk konsep dan resep CAD; `low`/`medium` untuk langkah kecil (format, ringkasan, sketsa pratinjau);
     - `max_tokens` besar, sampai 128K (batas maksimum model);
     - pakai streaming, karena permintaan panjang wajib streaming.
     - Jangan memotong pikiran Claude supaya cepat.
   - Yang tetap ada hanya pengaman koneksi macet: kalau tidak ada data sama sekali dari provider selama 5 menit, panggilan diulang sekali, lalu dilaporkan. Ini bukan batas waktu desain.
   - Sebelum mulai, IDRIS memberi tahu engineer lewat status yang jelas, misalnya: "This design is complex. Estimated about 20 minutes, so the result is accurate. You can keep working; I'll show each step."
     - Kelasnya: simpel / agak kompleks / sangat kompleks.
     - Perkiraan menitnya diambil dari waktu nyata desain sebelumnya (dicatat per tahap).
     - Kalau belum ada data, pakai kisaran awal: simpel 1–3 menit, agak kompleks 5–15 menit, sangat kompleks 20–60 menit.
   - Pekerjaan panjang berjalan sebagai job di latar belakang. Engineer bisa terus bekerja atau menjeda.
   - Perkiraan waktu yang ditampilkan hanya informasi, bukan batas. Kalau waktunya lewat dari perkiraan, job tetap jalan dan perkiraannya diperbarui.
   - Job yang sedang berjalan atau menunggu review tidak boleh dihapus karena umurnya.
9. **Transparan seperti engineer bekerja** (keputusan Arya, 1 Des, referensi Zoo Zookeeper).
   - Setiap langkah tampil langsung di chat, terikat ke tahapnya: pencarian, sumber, hitungan solver, langkah fitur CAD, hasil build, pengecekan, dan blok Thinking (isi dari model, tidak dikarang).
   - Ada timer kerja dan tanda hidup. Kalau lama tidak ada aktivitas, Studio menulisnya dengan jujur, bukan progres palsu.
   - Engineer bisa mengantre pesan dan menekan Stop selama job berjalan.
10. **Varian berupa pratinjau, dibangun saat dipilih** (keputusan Arya, 1 Des).
    - Tahap Varian menghasilkan konsep + gambar pratinjau berlabel **"Preview — not built"**.
    - Pratinjau dibuat dari template fitur dengan ukuran konsep, atau dari sketsa 2D Claude bila tidak ada template. Pratinjau tidak boleh memuat angka di luar design basis.
    - Sebelum dibangun, tidak boleh ada klaim massa kernel, DFM, ukuran terukur, atau kekuatan. Skornya hanya "estimated from concept".
    - Klik varian → varian itu dibangun penuh dengan aturan 5, lalu diukur, dicek DFM, dicek visual, dan dihitung solver bila bebannya ada.
    - Varian yang sudah dibangun tersimpan; varian lain tetap pratinjau dan bisa dibangun kapan saja.

11. **Putaran kerja: ulangi sampai semua cek lolos, tanpa hasil sebagian** (keputusan Arya, 2 Des).
    - Varian yang dibangun dicek otomatis: setiap angka given (dan computed yang geometris) diukur kernel di server, ditambah cek DFM dan cek visual 3 sudut. **Angka adalah hakimnya.**
    - Selama ada cek merah, varian tidak pernah tampil sebagai jadi. IDRIS mengulang dengan cara yang **berbeda** di setiap putaran.
    - Kalau buntu karena konflik fisik (contoh: saluran 2 mm tidak muat di dinding 1,5 mm), IDRIS **memutuskan sendiri tanpa bertanya**: ubah angka given seminimal mungkin (dinding → 3 mm).
      - Perubahan itu wajib berlabel "changed from given: lama → baru", disertai alasan dan sumbernya, dan bisa di-Revert oleh engineer.
      - Tidak boleh diam-diam, dan tidak boleh hanya demi mudah dibangun.
    - Batas pengaman biaya: maksimal 12 putaran per varian. Kalau batas tercapai, statusnya "not finished" dengan daftar cek merah dan tombol "Continue working", bukan "done".

## MVP gearbox: disimpan, tapi terpisah (keputusan Arya, 1 Des)

- MVP gearbox VTOL tetap ada dan tetap jalan. Isinya: generator parametrik gearbox, /generate-variants, form daya / putaran / rasio, pilihan "Design shape" (parametric / topology / computational), dan edit-variant gearbox.
- MVP gearbox HANYA dimasuki kalau Claude (router) memutuskan perintahnya memang gearbox / reducer / roda gigi, atau engineer membuka MVP gearbox secara eksplisit.
- Desain lain (part, mini assembly, big assembly) TIDAK PERNAH boleh masuk ke kode MVP gearbox. Ini mencakup:
  - parser parameter gearbox (parseText);
  - pertanyaan daya / putaran / rasio;
  - catatan "metode belum tersedia" yang menahan pesan;
  - chip "Continue with parametric design";
  - jalur /generate-variants.
- Kata seperti ratio, rpm, torque, kW, LEAP 71, topology, generative, organic, atau nama standar di brief non-gearbox tidak boleh membelokkan brief ke MVP gearbox, dan tidak boleh menahan pesan di Studio.
- Kalau engineer meminta metode yang belum ada (misalnya computational engineering gaya LEAP 71), desain tetap dibuat dengan alur fitur CAD biasa. Catatan jujur bahwa metode itu belum ada boleh tampil di samping hasil.

## A. Aturan desain part (1 part) — 6 tahap

1. **Baca:** Claude membaca perintah dan menentukan produk, proses, material, dan analisis yang diminta.
2. **Riset:**
   - referensi desain produk sejenis;
   - teori fisika dan standar (ISO, EN, Shigley, Roark, Incropera, VDI 2230, dan lainnya);
   - alat dan proses pembuatan beserta batasannya (CNC, LPBF, tekuk pelat, bubut, las, cetak 3D).
3. **Hitung:** semua angka mengikuti aturan angka.
4. **Konsep:** pilih bentuk yang sesuai perintah dan riset, lalu tulis alasannya.
5. **Varian (pratinjau):**
   - default 5. Job langsung jalan dengan 5; engineer bisa mengganti ke 3/7/10 lewat chip kecil, tanpa tombol Start yang menahan;
   - variasinya pada **bentuk** (rib, fillet, pocket, tebal, topologi), sedangkan ukuran "given" sama di semua varian;
   - tiap varian berupa konsep + gambar pratinjau + skor "estimated from concept" (dasar bersama no. 10). Varian belum dibangun.
6. **Tampilkan, pilih, bangun:**
   - pratinjau tiap varian ada di design tree, muncul satu per satu;
   - klik satu → varian itu **dibangun** dengan CAD tools, diukur kernel, diberi skor yang dipisah antara fisika/material dan desain, lalu terbuka di viewport dan bisa diedit;
   - varian lain tetap tersimpan sebagai pratinjau;
   - status simulasi dan DFM varian yang dibangun ditampilkan.

## B. Aturan mini design assembly (2–5 part) — 9 tahap

1. **Brief:** Claude membaca dan menentukan daftar fungsi, lingkungan, proses, dan material.
2. **References:** riset seperti tahap 2 aturan part, ditambah cara rakitan sejenis disambung (baut, las, pasak, press-fit).
3. **Concept & layout:**
   - daftar part (custom dan standar);
   - posisi tiap part;
   - ukuran di titik sambungan antar-part ("interface"), yang dikunci supaya semua part saling cocok;
   - perkiraan waktu.
4. **Part design:**
   - tiap part custom memakai aturan A, dengan 3 varian pratinjau per part;
   - part standar (baut, bearing, dan sejenisnya) diambil dari katalog bersumber, tanpa varian;
   - engineer memilih varian per part lewat design tree. Varian yang dipilih langsung dibangun.
5. **Joining & manufacturing:** tentukan cara sambung dan cara buat tiap part, misalnya lubang clearance, ulir, panjang ulir, dan las.
6. **Assembly check + review:**
   - tiap baut punya lubang di kedua part;
   - interferensi 0;
   - tidak ada part yang melayang;
   - **engineer menyetujui** sebelum dirakit.
7. **Simulation:** analisis yang diminta, dengan status jujur.
8. **DFM:** per part, sesuai prosesnya.
9. **Outputs:** STEP rakitan, gambar kerja, BOM, dan laporan berisi angka, label, dan sumber.

## C. Aturan big design assembly (lebih dari 5 part) — 9 tahap, dengan perbedaan berikut

- **Tahap 3: rencana rakitan dulu.**
  - Isinya pohon sub-assembly, daftar part, ukuran sambungan yang dikunci, dan perkiraan waktu. Perkiraan dibuat per part sesuai kompleksitasnya, hanya sebagai informasi, dan bukan batas.
  - Engineer menekan **Start**. Ini satu-satunya titik tunggu sebelum desain berjalan.
- **Tahap 4: part didesain satu per satu di latar belakang.**
  - Tiap part memakai aturan A: 1 varian rekomendasi yang **langsung dibangun** (supaya rakitan bisa jalan tanpa menunggu), plus 2 alternatif sebagai pratinjau. Alternatif dibangun hanya kalau engineer memilihnya.
  - Waktu per part tidak dibatasi.
  - Proses pembangunannya terlihat langsung, ada progres "part 3/11", dan bisa dijeda.
  - Tiap part tersimpan begitu selesai.
- **Tahap 6:** sub-assembly dirakit dan dicek begitu part-partnya selesai. Review engineer dilakukan sebelum rakitan akhir.
- **Tahap 7:** simulasi untuk part kritis, plus cek di tingkat rakitan (massa, titik berat, interferensi).
- Tahap lain sama dengan aturan B.

## Yang DIHAPUS dari kode dan spesifikasi

- "Bench menang untuk semua pertanyaan yang bisa dihitung". Ini veto kata kunci di `_cad_door_wins` yang menutup pintu CAD kalau ada kata FEA / torque / stress, termasuk pengecualian kata sheet-metal.
- "Kalau kurang, tanya dulu, jangan menebak" (rencana Mark 1, 9 Nov) dan alur brief yang bertanya dulu sebelum membangun (21 Nov).
- Membangun semua varian sebelum engineer memilih (diganti oleh dasar bersama no. 10, 1 Des).
- Semua aturan alur desain lain yang bertentangan dengan dokumen ini.

## ARSIP Oktober 2026 (disimpan, TIDAK dipakai sebagai aturan)

- ACE: CAD AI membuat desain dan CAE AI memeriksa dalam satu putaran tertutup.
- LLM menafsirkan, solver menghitung.
- Skor varian dipisah antara fisika/material dan desain.
- Alur 6 langkah awal: input → opsi dengan skor cepat → pilih → detail → 3D → panel simulasi.
- Arsip ini hanya rujukan sejarah. Yang berlaku adalah aturan A, B, dan C di atas.
