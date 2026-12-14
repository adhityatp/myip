# MyIP

Web app untuk cek IP publik **IPv4 dan IPv6 sekaligus** + detail lokasi, ISP, dan info koneksi. Alternatif self-host dari [api.ipify.org](https://api.ipify.org/?format=json).

## Fitur

- Deteksi dua versi IP: **IPv4 publik** dan **IPv6 publik**, masing-masing dengan geo/ISP sendiri
- Detail: negara + bendera, kota/region, ZIP, koordinat + link peta OSM, timezone, ISP/organisasi/AS number, reverse DNS, tipe koneksi (residential/mobile/proxy/hosting)
- Badge penanda "koneksi ini lewat IPv4/IPv6"
- Deteksi akses dari LAN (menampilkan IP publik router) dan ekstraksi IPv4 tertanam pada NAT64 (`64:ff9b::/96`)
- Dark/light mode, tombol copy IP per keluarga
- API JSON: lengkap (`/api`) dan minimal ala ipify (`/api?format=json`)
- Cache lookup 10 menit per IP (hemat rate limit)
- Fallback provider geo: ip-api.com → ipapi.co

## Cara kerja deteksi dual-stack

Satu koneksi TCP hanya membawa SATU alamat (IPv4 atau IPv6). Karena itu:

1. Browser mem-probe endpoint khusus v4 dan v6 (`api4.ipify.org` / `api6.ipify.org`) untuk mengetahui alamat publik di masing-masing keluarga.
2. Hasil probe dikirim ke server sebagai `GET /api?ipv4=...&ipv6=...`.
3. Server memvalidasi (harus IP publik valid sesuai keluarga), lalu enrich geo/ISP tiap IP.

Kalau salah satu keluarga tidak tersedia di jaringan klien, kartunya menampilkan alasan ("tidak ada jalur IPv6", dsb.) bukan tebakan.

## API

| Endpoint | Deskripsi |
|---|---|
| `GET /` | Halaman web |
| `GET /api` | JSON: `{connection, ipv4, ipv6}` + geo/ISP tiap keluarga |
| `GET /api?ipv4=1.2.3.4&ipv6=2001:db8::1` | Enrich hasil probe kedua keluarga |
| `GET /api?format=json` | JSON minimal ala ipify: `{"ip":"1.2.3.4"}` |
| `GET /health` | Health check |

## Menjalankan

```bash
pip install -r requirements.txt
python3 app.py            # listen 0.0.0.0:8092
```

Production (systemd):

```bash
cp myip.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now myip
```

## Catatan

- Akses dari LAN akan menampilkan IP publik router (perilaku benar — semua client LAN share 1 WAN IP).
- Di belakang reverse proxy, X-Forwarded-For hanya dipercaya jika peer-nya private IP.
- Agar server sendiri bisa dijangkau via IPv6, host harus punya IPv6 global + firewall dibuka; app sudah siap bind ke alamat apa pun.
- Lookup geo pakai ip-api.com (gratis, HTTP, 45 req/menit); HTTPS butuh lisensi pro — fallback ipapi.co.
- Probe dual-stack memakai layanan pihak ketiga (ipify) karena hanya browser yang bisa menentukan alamat di kedua keluarga.
