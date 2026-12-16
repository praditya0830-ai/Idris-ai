# Batas laju per IP dan `X-Forwarded-For` (F6, 16 Des 2026)

Sebelumnya `/chat` (dan route AI lain) memakai alamat paling kiri dari header `X-Forwarded-For`. Siapa pun bisa
mengganti header itu pada setiap permintaan dan mendapat kuota baru, jadi batas 12 permintaan per menit per IP
tidak berlaku.

## Aturan sekarang

- Header `X-Forwarded-For` **tidak pernah** dipakai mentah.
- `TRUSTED_PROXY_HOPS` mengatur jumlah proxy tepercaya di depan proses. Nilai default-nya **1 bila berjalan di
  Render** (terdeteksi dari env Render: `RENDER`, `RENDER_SERVICE_ID`, atau `RENDER_EXTERNAL_URL`), dan **0 di
  tempat lain** (server lokal atau koneksi langsung). Nilai `0` berarti header diabaikan dan alamat socket yang
  dipakai.
- Dengan `N` hop tepercaya, IP klien diambil dari entri ke-`N` dari kanan, yaitu alamat yang ditambahkan proxy
  terdekat (Render menambahkan alamat klien sebenarnya di paling kanan). Contoh: `TRUSTED_PROXY_HOPS=1` memakai
  entri paling kanan; `TRUSTED_PROXY_HOPS=2` memakai entri kedua dari kanan.
- Bila header tidak ada, rantainya lebih pendek dari `N`, atau entrinya bukan alamat IP yang sah, alamat socket
  (`client_address`) yang dipakai. Nilai env yang tidak valid juga jatuh ke alamat socket.
- Fungsi yang dipakai: `llm.client_ip(headers, client_address)` di `llm.py`. Semua panggilan `llm.check_rate`
  di `main.py` memakai fungsi ini.

## Pengujian lokal

`tests/test_rate_limit_proxy.py` menjalankan `main.py` di lokal tanpa panggilan live:

- 15 permintaan `/chat` dari satu klien dengan `X-Forwarded-For` acak: 12 pertama 400 (pesan kosong) dan 3
  terakhir 429.
- Di mode Render (`RENDER=true`, default 1 hop), 15 permintaan dengan bagian kiri header diacak tetapi alamat
  kanan sama tetap kena 429; klien kedua dengan alamat kanan berbeda mendapat kuota terpisah.
- Dua klien socket berbeda (`127.0.0.2` dan `127.0.0.3`) dihitung terpisah saat tidak ada proxy tepercaya.
- `client_ip` diuji untuk 1 hop, 2 hop, header rusak, dan header kosong.
