# Cara men-deploy FEA worker (dari tablet)

Semua langkah bisa dikerjakan di console web Cloud Run, tanpa terminal. Saya tidak men-deploy apa pun dan tidak membuat kredensial Google apa pun. Angka waktu di bawah diukur di container pengembangan (CalculiX 2.24, gmsh 4.15.2).

## 1. Buat service dari repository

1. Cloud Run > Create service > **Continuously deploy from a repository** > Set up with Cloud Build > Connect repository.
2. Pilih GitHub > `praditya0830-ai/Idris-ai` > Next.
3. Branch: `^main$`. Build type: **Dockerfile**. Dockerfile path: `fea_worker/Dockerfile`.
4. **Build context: root repo**, bukan `fea_worker/`. Dockerfile menyalin `./fea_worker`, jadi context yang salah gagal dengan `COPY failed: file not found`.

## 2. Nama, region, akses

Service name `idris-fea`, region `europe-west1`, Authentication **Allow public access**. Endpoint tetap dijaga token di dalam container; tanpa header `Authorization: Bearer <token>` dijawab 401. `/health` sengaja terbuka untuk health check Cloud Run.

## 3. Container dan biaya

| Isian | Nilai |
|---|---|
| Memory | 4 GiB |
| CPU | 2 |
| Request timeout | 300 s |
| Max concurrent requests per instance | 1 |
| Billing | request-based (CPU hanya saat ada permintaan) |
| Minimum instances | **0** (wajib) |
| Maximum instances | 1 |
| Startup CPU boost | on |

## 4. Variables & Secrets

Isi satu variabel: `FEA_WORKER_TOKEN` = string acak minimal 32 karakter buatan sendiri (password manager). Jangan kirim ke chat, jangan tulis di PR.

Variabel lain di `fea_worker/config.py`, semua punya default aman:

| Nama | Default | Arti |
|---|---|---|
| `FEA_WORKER_TOKEN` | kosong, semua permintaan 401 | token bersama |
| `FEA_MAX_BODY` | 20971520 (20 MB) | batas body |
| `FEA_MAX_ELEMENTS` | 200000 | batas elemen |
| `FEA_TIMEOUT_S` | 240 | batas waktu solver |
| `FEA_RUN_BENCHMARKS` | 1 | gate saat start; ini yang membuat `validated: true` |
| `PORT` | diisi Cloud Run | port listen |

Klik Create/Deploy, tunggu build di Cloud Build > History.

## 5. Setelah deploy

1. Buka `<URL>/health` di tablet: harus `{"ok": true}`.
2. Buka `<URL>/capabilities` tanpa token: harus 401. Itu bukti token bekerja.
3. Di Render, service `idris-ai` > Environment: `FEA_WORKER_URL=<URL>` (tanpa garis miring di akhir) dan `FEA_WORKER_TOKEN=<token yang sama>`. Lalu Manual Deploy.
4. Cek `https://idris-ai-rwd6.onrender.com/fea3d/capabilities`: harus `deployed: true` dengan `validated` dan daftar `benchmarks` per analisis.
5. Buka IDRIS Design Studio, tab **3D FEA**. Kalau `deployed: true`, tombol solve aktif; kalau belum, tombolnya tetap abu-abu dengan alasannya.

## 6. Kalau gagal

| Gejala | Sebab | Solusi |
|---|---|---|
| `COPY failed: file not found` | build context salah | context root repo, Dockerfile `fea_worker/Dockerfile` |
| Health gagal / container restart | tidak listen di `$PORT` | Cloud Run > Logs, harus ada `[fea] idris-fea ... listening on :8080` |
| Semua 401 | token worker beda dengan token Render | samakan dua variabel itu, deploy ulang keduanya |
| Permintaan pertama lama, berikutnya normal | cold start + gate | lihat bagian 7 |

Token tidak pernah ditulis ke log: `fea_worker/app.py` hanya mencatat method, path, dan status.

## 7. Biaya dan cold start

- `min-instances 0`: tidak ada biaya saat diam.
- Gate statis di container pengembangan memakan sekitar **5,3 detik CPU** (0,25 + 0,16 + 1,39 + 3,5 s) dan gate termal sekitar **1 detik**, karena `FEA_RUN_BENCHMARKS=1` menjalankannya saat start. Cold start di Cloud Run yang wajar: **20-30 detik**. Solve setelah hangat: 0,1-3 detik.
- Ingin selalu hangat: `min-instances 1`, dengan biaya bulanan tetap.

**Sejak 30 Des 2026 (uji ulang Muse 4169199):** port worker terbuka seketika saat start. Gate benchmark semua analisis jalan di belakang, statis dulu. `/capabilities` sejak detik pertama memuat `gate.state` (`running`/`done`); analisis yang gatenya belum selesai tampil `available: true, validated: false, pending: true` dengan alasannya. Permintaan statis hanya menunggu gate statis (bukan gate modal, termal, joint, dll.), dan gate lain berhenti sebentar selama permintaan itu dikerjakan. Dulu semua gate (9 analisis) jalan berurutan sebelum port dibuka, sehingga permintaan pertama dari cold start melewati batas 120 s solver dan jatuh ke voxel screening.

**Sejak 2 Jan 2027 (uji Muse worker v0.5.0, revisi idris-fea-00004-xjs): v0.6.0.** Di Cloud Run dengan billing per permintaan, CPU hanya diberikan saat ada permintaan, jadi gate di belakang hampir tidak jalan (berhenti di 3 dari 10), dan tiap instance baru mengulang gate dari nol. Sekarang:
- Gate dijalankan **saat image dibangun** (langkah `RUN python3 -m fea_worker.gate_store bake` di Dockerfile, batas waktu `FEA_GATE_BAKE_BUDGET_S`, bawaan 180 s). Hasilnya disimpan di image bersama sidik jari kode worker + versi ccx/gmsh/numpy; container memakainya hanya bila sidik jarinya sama. Gate yang tidak selesai dalam 180 s (biasanya joint, ±250 s CPU) jalan di container seperti dulu. Build jadi ±3 menit lebih lama; kalau Cloud Build berhenti karena timeout, naikkan timeout build (Cloud Build → trigger → Advanced) atau turunkan `FEA_GATE_BAKE_BUDGET_S`.
- Gate yang jalan di container berada di process group sendiri dan **dihentikan (SIGSTOP) selama permintaan solve**, lalu dilanjutkan.
- Solver menunggu satu run 180 s (dulu 120), worker mendapat 165 s untuk mesh kedua (cek konvergensi), dan mesh kedua dihentikan di batas itu tanpa membuang jawaban mesh pertama.
- `/capabilities` → `gate.from_image_build` menyebut gate yang berasal dari build.

Tidak wajib, tapi membantu gate sisa (joint dst.) selesai lebih cepat: Cloud Run → `idris-fea` → Edit & deploy new revision → **CPU is always allocated** (billing per instance), dan/atau **Minimum number of instances = 1** (tidak ada cold start, biaya tetap). Untuk keputusan Static pada kasus Muse keduanya **tidak** diperlukan lagi.

## 8. Kalau worker dihapus

Hapus service di Cloud Run, lalu hapus `FEA_WORKER_URL` dan `FEA_WORKER_TOKEN` di Render. Studio kembali menampilkan `deployed: false` dengan tombol abu-abu, bukan error merah.
