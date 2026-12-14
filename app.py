#!/usr/bin/env python3
"""
MyIP — public IP checker web app (dual-stack aware).
Shows BOTH the visitor's public IPv4 and IPv6, with geo/ISP details for each.

Routes:
  GET /                -> web UI
  GET /api             -> JSON with ipv4 + ipv6 blocks (details for each);
                          optional ?ipv4=<addr>&ipv6=<addr> from browser probes
  GET /api?format=json -> ipify-compatible minimal: {"ip":"..."}
  GET /health          -> {"status":"ok"}

IP detection logic:
  - Connection IP comes from the TCP peer (request.client.host). X-Forwarded-For
    is honored only when the peer is private (trusted reverse proxy).
  - One connection only reveals ONE address family. The browser probes
    IPv4-only and IPv6-only endpoints (api4/api6.ipify.org) to learn both, then
    passes them as ?ipv4=..&ipv6=..; the server enriches each with geo data.
  - IPv6 clients behind NAT64 (64:ff9b::/96) get the embedded IPv4 extracted.
  - LAN visitors share the router's WAN IPv4, so that is used instead.

Geo lookup: ip-api.com (free, no key, 45 req/min) with ipapi.co fallback.
Responses cached 10 minutes per IP.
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
NAT64 = ipaddress.ip_network("64:ff9b::/96")

GEO_FIELDS = (
    "status,message,country,countryCode,region,regionName,city,zip,"
    "lat,lon,timezone,offset,currency,isp,org,as,reverse,mobile,proxy,hosting,query"
)

app = FastAPI(title="MyIP", docs_url=None, redoc_url=None)
_cache: dict[str, tuple[float, dict]] = {}


def parse_ip(value):
    if not value:
        return None
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def is_private(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_private
    except ValueError:
        return True


def family(ip: str) -> int:
    return 6 if ":" in ip else 4


def nat64_ipv4(ip: str):
    """Return the IPv4 embedded in a NAT64 (64:ff9b::/96) address, if any."""
    addr = parse_ip(ip)
    if addr is None or addr.version != 6 or addr not in NAT64:
        return None
    return str(ipaddress.ip_address(int(addr) - int(NAT64.network_address)))


def client_ip(request: Request):
    """Return (real client IP, via_trusted_proxy)."""
    peer = request.client.host if request.client else ""
    if is_private(peer):
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            candidate = xff.split(",")[0].strip()
            if candidate and not is_private(candidate):
                return candidate, True
        return peer, False
    return peer, False


def _http_get_json(url: str, timeout: float = 5.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "myip-app/1.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def lookup_geo(ip: str) -> dict:
    """Geo/ISP lookup with 10-min cache. ip='' asks the API for our own egress IP."""
    hit = _cache.get(ip)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return dict(hit[1])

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
    return dict(data)


def usable_probe(value, want: int):
    """A browser probe value counts only if valid, public and of the wanted family."""
    ip = parse_ip(value)
    if ip is None or ip.version != want:
        return None
    if ip.is_private or ip.is_reserved or ip.is_loopback \
            or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return None
    return str(ip)


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api")
@app.get("/json")
def api(request: Request, format: str = None, ipv4: str = None, ipv6: str = None):
    conn, via_proxy = client_ip(request)

    if format in ("json", "text"):
        # ipify-compatible minimal response
        return PlainTextResponse(
            json.dumps({"ip": conn}, separators=(",", ":")),
            media_type="application/json",
        )

    probe4 = usable_probe(ipv4, 4)
    probe6 = usable_probe(ipv6, 6)
    on_lan = is_private(conn)
    conn_family = family(conn)
    embedded = nat64_ipv4(conn)

    # Which IPv4 represents this client?
    if probe4:
        v4_target = probe4
    elif conn_family == 4 and not on_lan:
        v4_target = conn
    elif embedded:
        v4_target = embedded
    elif on_lan:
        v4_target = ""  # LAN: all clients share the router's WAN address
    else:
        v4_target = None

    # Which IPv6 represents this client?
    if probe6:
        v6_target = probe6
    elif conn_family == 6 and not on_lan:
        v6_target = conn
    else:
        v6_target = None

    payload = {
        "connection": {
            "ip": conn,
            "family": conn_family,
            "on_lan": on_lan,
            "via_proxy": via_proxy,
            "nat64_ipv4": embedded,
        },
        "ipv4": lookup_geo(v4_target) if v4_target is not None else None,
        "ipv6": lookup_geo(v6_target) if v6_target is not None else None,
    }

    # Backward compatibility: top-level "ip" + geo fields of the primary address.
    primary = payload["ipv4"] or payload["ipv6"] or {}
    payload.update({k: v for k, v in primary.items() if k != "ip"})
    payload["ip"] = primary.get("ip") or conn
    payload["on_lan"] = on_lan
    return JSONResponse(payload)


@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
