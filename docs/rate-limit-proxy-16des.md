# Batas laju per IP dan `X-Forwarded-For` (F6+G2, 16 Des 2026)

Sebelumnya `/chat` (dan route AI lain) memakai alamat paling kiri dari header `X-Forwarded-For`. Siapa pun bisa mengganti header itu pada setiap permintaan dan mendapat kuota baru, jadi batas 12 permintaan per menit per IP tidak berlaku.

## Jalur Render (G2)

Di produksi jalurnya bukan langsung ke aplikasi, melainkan:

```text
klien -> Cloudflare -> proxy Render -> aplikasi
```

Cloudflare menaruh IP klien sebenarnya di header `True-Client-IP` dan `CF-Connecting-IP`. Proxy Render menambahkan (append) ke `X-Forwarded-For`, jadi header itu tiba sebagai `<IP klien>, <IP edge Cloudflare>`. Kalau bucket rate limit diambil 1 hop dari kanan, bucketnya adalah IP edge Cloudflare, yang dipakai bersama banyak klien yang tidak berhubungan: mereka berbagi satu kuota 12 permintaan per menit dan bisa saling menghabiskannya (shared bucket). Karena itu header Cloudflare dipakai lebih dulu, dan fallback `X-Forwarded-For` di Render memakai default 2 hop.

## Aturan sekarang

- Header `X-Forwarded-For` **tidak pernah** dipakai mentah.
- Di Render (terdeteksi dari env `RENDER`, `RENDER_SERVICE_ID`, atau `RENDER_EXTERNAL_URL` yang tidak kosong dan bukan `0`/`false`/`no`), atau bila `CLIENT_IP_HEADER` diatur, header Cloudflare dicoba lebih dulu: header yang dinamai `CLIENT_IP_HEADER`, lalu `True-Client-IP`, lalu `CF-Connecting-IP`. Nilai pertama yang sah sebagai alamat IP (divalidasi dengan `ipaddress.ip_address`) yang dipakai; nilai yang rusak diabaikan dan header berikutnya dicoba.
- Bila tidak ada header Cloudflare yang bisa dipakai, fallback ke `X-Forwarded-For`: `TRUSTED_PROXY_HOPS` mengatur jumlah proxy tepercaya di depan proses, dengan nilai default **2 bila berjalan di Render** dan **0 di tempat lain** (server lokal atau koneksi langsung). Nilai `0` berarti header diabaikan dan alamat socket yang dipakai. Env yang tidak valid juga jatuh ke socket (0 hop), dan nilai yang sah dibatasi ke rentang 0..10.
- Dengan `N` hop tepercaya, IP klien diambil dari entri ke-`N` dari kanan. Contoh default Render (`N=2`): `X-Forwarded-For: 198.51.100.3, 203.0.113.7` memakai `198.51.100.3`, bukan IP edge Cloudflare `203.0.113.7`. Contoh `TRUSTED_PROXY_HOPS=1`: `X-Forwarded-For: 10.9.8.7, 198.51.100.23` memakai `198.51.100.23`, bukan `10.9.8.7` yang bisa dipalsukan klien.
- Bila header tidak ada, rantai lebih pendek dari `N`, atau entri yang dipilih bukan IP yang sah, alamat socket yang dipakai.
- Fungsi `llm.client_ip(headers, client_address)` menerapkan aturan ini untuk semua route AI; tidak ada lagi pembacaan mentah `X-Forwarded-For` di `main.py`.

## Pengujian lokal

`tests/test_rate_limit_proxy.py` menjalankan server sungguhan di port acak:

- 15 permintaan dengan `X-Forwarded-For` palsu yang selalu berganti: 12 pertama `400` (body tidak valid, lolos rate limit), 3 terakhir `429`. Mengganti header tidak lagi memberi kuota baru.
- Bentuk Render+Cloudflare (`RENDER=true`): 15 permintaan dengan `True-Client-IP` yang sama di belakang IP edge Cloudflare yang sama (`203.0.113.7` sebagai entri kanan `X-Forwarded-For`): 12 pertama `400`, 3 terakhir `429`. `True-Client-IP` yang sama dengan `X-Forwarded-For` acak tetap `429`, sedangkan `True-Client-IP` berbeda di belakang IP Cloudflare yang sama mendapat kuota terpisah (`400`).
- Dua klien socket berbeda (127.0.0.1 dan 127.0.0.2) dihitung terpisah.
- Unit `llm.client_ip` di mode Render: `True-Client-IP` menang atas `CF-Connecting-IP` dan `X-Forwarded-For`; tanpa `True-Client-IP` dipakai `CF-Connecting-IP`; tanpa header Cloudflare fallback ke `X-Forwarded-For` dengan default 2 hop; `True-Client-IP` yang rusak diabaikan lalu fallback ke `X-Forwarded-For`.
- Unit `llm.client_ip`: dengan `TRUSTED_PROXY_HOPS=1` entri paling kanan yang dipakai, dan dengan `TRUSTED_PROXY_HOPS=0` header diabaikan dan alamat socket yang dipakai.

## Setelah deploy

Verifikasi dua jaringan (two-network) ke `/chat` — memastikan dua jaringan berbeda mendapat kuota terpisah dan satu jaringan yang melebihi batas kena `429` tanpa memengaruhi jaringan lain — tidak bisa dilakukan sebelum merge dan deploy, karena jalur Cloudflare -> Render yang sebenarnya baru ada di produksi. Hasil verifikasi itu dicatat di PR setelah deploy; hasil tersebut tidak diklaim sebelum benar-benar diuji.
