#!/usr/bin/env python3
"""
MyIP — public IP checker web app.
Detects the visitor's real public IP and shows geo/ISP details.

Routes:
  GET /            -> web UI
  GET /api         -> JSON (full details)
  GET /api?format=json -> same as /api (ipify-compatible style)
  GET /health      -> {"status":"ok"}

IP detection logic:
  - Uses the direct TCP peer address (request.client.host), never a
    spoofable header alone. X-Forwarded-For is only honored when the
    peer is a private/LAN address (i.e. a trusted reverse proxy).
  - If the resulting IP is private (visitor is on the same LAN), the
    server's own egress IP is used, since all LAN clients share the
    same router WAN IP.

Geo lookup: ip-api.com (free, no key, 45 req/min) with ipapi.co fallback.
Responses are cached for 10 minutes per IP.
"""

import ipaddress
import json
import time
import urllib.request
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

BASE_DIR = Path(__file__).resolve().parent
PORT = 8092
CACHE_TTL = 600  # seconds

GEO_FIELDS = (
    "status,message,country,countryCode,region,regionName,city,zip,"
    "lat,lon,timezone,offset,currency,isp,org,as,reverse,mobile,proxy,hosting,query"
)

app = FastAPI(title="MyIP", docs_url=None, redoc_url=None)
_cache: dict[str, tuple[float, dict]] = {}


def is_private(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_private
    except ValueError:
        return True


def client_ip(request: Request) -> str:
    """Real client IP from the socket; honor XFF only for LAN (proxy) peers."""
    peer = request.client.host if request.client else ""
    if is_private(peer):
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            candidate = xff.split(",")[0].strip()
            if candidate and not is_private(candidate):
                return candidate
        return peer
    return peer


def _http_get_json(url: str, timeout: float = 5.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "myip-app/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def lookup_geo(ip: str) -> dict:
    """Geo/ISP lookup with 10-min cache. ip='' asks the API for our own egress IP."""
    hit = _cache.get(ip)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]

    data: dict = {}
    try:
        d = _http_get_json(f"http://ip-api.com/json/{ip}?fields={GEO_FIELDS}")
        if d.get("status") == "success":
            data = {
                "ip": d.get("query", ip),
                "country": d.get("country"),
                "country_code": d.get("countryCode"),
                "region": d.get("regionName"),
                "city": d.get("city"),
                "zip": d.get("zip"),
                "lat": d.get("lat"),
                "lon": d.get("lon"),
                "timezone": d.get("timezone"),
                "utc_offset": f"UTC{d.get('offset', 0) / 3600:+.0f}",
                "currency": d.get("currency"),
                "isp": d.get("isp"),
                "org": d.get("org"),
                "as": d.get("as"),
                "reverse_dns": d.get("reverse"),
                "connection_type": [
                    t for t, on in (("mobile", d.get("mobile")),
                                    ("proxy/vpn", d.get("proxy")),
                                    ("hosting/dc", d.get("hosting"))) if on
                ] or ["residential/isp"],
                "source": "ip-api.com",
            }
    except Exception:
        pass

    if not data:  # fallback
        try:
            d = _http_get_json(f"https://ipapi.co/{ip + '/' if ip else ''}json/")
            if not d.get("error"):
                data = {
                    "ip": d.get("ip", ip),
                    "country": d.get("country_name"),
                    "country_code": d.get("country_code"),
                    "region": d.get("region"),
                    "city": d.get("city"),
                    "zip": d.get("postal"),
                    "lat": d.get("latitude"),
                    "lon": d.get("longitude"),
                    "timezone": d.get("timezone"),
                    "utc_offset": d.get("utc_offset"),
                    "currency": d.get("currency"),
                    "isp": d.get("org"),
                    "org": d.get("org"),
                    "as": d.get("asn"),
                    "reverse_dns": None,
                    "connection_type": ["unknown"],
                    "source": "ipapi.co",
                }
        except Exception:
            pass

    if not data:
        data = {"ip": ip or None, "error": "geo lookup unavailable, try again"}

    _cache[ip] = (time.time(), data)
    return data


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api")
@app.get("/json")
def api(request: Request, format: str | None = None):
    ip = client_ip(request)
    geo = lookup_geo("" if is_private(ip) else ip)
    if format == "json" or format == "text":
        # ipify-compatible minimal response
        return PlainTextResponse(
            json.dumps({"ip": geo.get("ip")}, separators=(",", ":")),
            media_type="application/json",
        )
    payload = {"your_ip": ip, "looked_up_as_public": geo.get("ip"),
               "on_lan": is_private(ip), **geo}
    return JSONResponse(payload)


@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
