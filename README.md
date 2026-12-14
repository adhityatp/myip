# MyIP

Web app untuk cek IP publik + detail lokasi, ISP, dan info koneksi. Alternatif self-host dari [api.ipify.org](https://api.ipify.org/?format=json).

## Fitur

- Deteksi IP publik (socket-based, tahan spoofing header)
- Detail: negara + bendera, kota/region, ZIP, koordinat + link peta OSM, timezone, ISP/organisasi/AS number, reverse DNS, tipe koneksi (residential/mobile/proxy/hosting)
- Deteksi akses dari LAN (menampilkan IP publik router)
- Dark/light mode, tombol copy IP
- API JSON: lengkap (`/api`) dan minimal ala ipify (`/api?format=json`)
- Cache lookup 10 menit per IP (hemat rate limit)
- Fallback provider geo: ip-api.com → ipapi.co

## API

| Endpoint | Deskripsi |
|---|---|
| `GET /` | Halaman web |
| `GET /api` | JSON lengkap (IP + geo + ISP) |
| `GET /api?format=json` | JSON minimal: `{"ip":"1.2.3.4"}` |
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
- Lookup geo pakai ip-api.com (gratis, HTTP, 45 req/menit); HTTPS butuh lisensi pro — fallback ipapi.co.
