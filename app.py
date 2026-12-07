"""
OpenFlightWall — Local Web UI
Flask server that fetches nearby flight data from free APIs and serves a web
dashboard at http://localhost:5050.

Data pipeline (zero-cost):
  1. OpenSky Network             — real-time ADS-B state vectors
  2. hexdb.io                    — aircraft type from ICAO24 hex code
  3. adsbdb.com                  — flight route (origin / destination airports)

The running version comes from pyproject.toml; /api/version compares it with
the latest GitHub release (opt out with OFW_UPDATE_CHECK=0).

Location and search radius are chosen entirely in the browser (geolocation
with a manual fallback) and passed to /api/flights as query parameters.

OpenSky access:
  • Works anonymously with no setup (but the anonymous rate limit is very low).
  • Set OPENSKY_CLIENT_ID and OPENSKY_CLIENT_SECRET (env vars, or a .env file)
    to authenticate with a free OpenSky account for a much higher rate limit.
"""

import json
import math
import os
import re
import threading
from collections import deque
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import requests
from flask import Flask, jsonify, render_template, request

# Optionally load a local .env (only if python-dotenv is installed).
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

app = Flask(__name__)

# Default search radius (km) offered by the UI; the user can change it live.
DEFAULT_RADIUS_KM = 10.0
# Largest radius the server will query. Bigger boxes cost more OpenSky credits
# and mean enriching hundreds of aircraft through community-run APIs.
MAX_RADIUS_KM = 250.0

OPENSKY_BASE = "https://opensky-network.org"
OPENSKY_TOKEN_URL = (
    "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/"
    "openid-connect/token"
)
HEXDB_BASE = "https://hexdb.io"
ADSBDB_BASE = "https://api.adsbdb.com"

# ── Version + update check ──
# pyproject.toml is the single source of truth for the running version (the
# Docker image copies it in too). New versions are discovered from GitHub
# Releases, falling back to the highest vX.Y.Z tag while the repo has none.
# Set OFW_UPDATE_CHECK=0 to never contact GitHub.
GITHUB_REPO = "dilshanonline/OpenFlightWall"
GITHUB_API = f"https://api.github.com/repos/{GITHUB_REPO}"
VERSION_CACHE_TTL = 6 * 3600       # successful lookup
VERSION_FAIL_TTL = 30 * 60         # failed lookup — retry sooner
_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def _read_app_version() -> str:
    try:
        with open(Path(__file__).with_name("pyproject.toml"), "rb") as fh:
            return tomllib.load(fh)["project"]["version"]
    except Exception:
        return "unknown"


APP_VERSION = _read_app_version()

# Sent with every upstream request, so the community-run APIs can tell who is
# calling and how to reach the project.
HTTP_HEADERS = {
    "User-Agent": f"OpenFlightWall/{APP_VERSION} (+https://github.com/{GITHUB_REPO})",
}
_version_cache = {"latest": None, "url": None, "ts": 0.0, "ttl": 0}

# OpenSky OAuth credentials (client_credentials flow). Keyless by default; can be
# set via env vars, a .env file, or live from the UI (persisted to a local file).
# Load precedence: local file (UI-saved) overrides env vars.
# OFW_DATA_DIR moves the file somewhere writable (the Docker image uses a volume).
DATA_DIR = Path(os.getenv("OFW_DATA_DIR") or Path(__file__).parent)
CREDS_FILE = DATA_DIR / "opensky_creds.json"
_creds = {"client_id": "", "client_secret": "", "source": "none"}
_opensky_token = {"access_token": "", "expiry": 0.0}

# Last-seen OpenSky rate-limit state, tracked per bucket (free anonymous vs the
# authenticated account key). Each request only touches one bucket, so we keep
# the last-known value for each independently.
_opensky_rate = {
    "anonymous": {"remaining": None, "ts": 0.0},
    "authenticated": {"remaining": None, "ts": 0.0},
    "last_mode": "anonymous",
    "retry_after": None,
    "retry_at": 0.0,   # epoch seconds when OpenSky said to retry (0 = unknown)
}


def _record_rate(bucket: str, resp) -> None:
    """Record remaining credits for a bucket from an OpenSky response's headers."""
    now = time.time()
    rem = resp.headers.get("X-Rate-Limit-Remaining")
    if resp.status_code == 429:
        _opensky_rate[bucket].update(remaining=0, ts=now)
    elif rem is not None and rem.lstrip("-").isdigit():
        _opensky_rate[bucket].update(remaining=int(rem), ts=now)
    ra = resp.headers.get("X-Rate-Limit-Retry-After-Seconds")
    if ra is not None and ra.lstrip("-").isdigit():
        _opensky_rate["retry_after"] = int(ra)
        _opensky_rate["retry_at"] = now + int(ra)


# ── Credit budget ──
# OpenSky charges /states/all by the area of the box asked for. Burn is counted
# from our own calls (not from the remaining-credits header), so the daily reset
# can't distort it; remaining credits still come from the headers above.
CREDIT_WINDOW_S = 3600        # measure the burn rate over the last hour
CREDIT_MEASURE_MIN_S = 300    # below this much history, estimate instead
_credit_log = deque()         # (ts, credits) per OpenSky call that was charged
_credit_lock = threading.Lock()


def opensky_credit_cost(radius_km: float, lat: float) -> int:
    """Credits one /states/all call costs for this radius (OpenSky's area tiers)."""
    lat_min, lat_max, lon_min, lon_max = bounding_box(lat, 0.0, radius_km)
    area = (lat_max - lat_min) * (lon_max - lon_min)   # square degrees
    if area <= 25:
        return 1
    if area <= 100:
        return 2
    if area <= 400:
        return 3
    return 4


def _log_credits(cost: int) -> None:
    with _credit_lock:
        _credit_log.append((time.time(), cost))


def credit_budget() -> dict:
    """How fast credits are going and how long the usable ones will last.

    per_hour: credits per hour, measured over the last hour once there is at
    least CREDIT_MEASURE_MIN_S of history, else estimated from the last call's
    cost at one call per cache period. hours_left: anonymous credits, plus the
    account's when one is configured (it is used once anonymous runs out),
    divided by per_hour. None wherever it can't be known yet; partial=True when
    hours_left leaves out a bucket whose balance isn't known.
    """
    now = time.time()
    with _credit_lock:
        while _credit_log and now - _credit_log[0][0] > CREDIT_WINDOW_S:
            _credit_log.popleft()
        entries = list(_credit_log)

    per_hour, basis, cost = None, None, None
    if entries:
        cost = entries[-1][1]
        span = now - entries[0][0]
        if span >= CREDIT_MEASURE_MIN_S:
            per_hour = sum(c for _, c in entries) * 3600 / span
            basis = "measured"
        else:
            per_hour = cost * 3600 / CACHE_TTL
            basis = "estimated"

    buckets = [_opensky_rate["anonymous"]["remaining"]]
    if _creds["client_id"] and _creds["client_secret"]:
        buckets.append(_opensky_rate["authenticated"]["remaining"])
    known = [max(b, 0) for b in buckets if b is not None]

    # partial: a usable bucket's balance is unknown (typically an account not
    # used yet today), so hours_left only counts the known ones: a lower bound.
    partial = len(known) < len(buckets)
    hours_left = None
    if known and not partial and sum(known) == 0:
        hours_left = 0.0
    elif known and per_hour and sum(known) > 0:
        hours_left = sum(known) / per_hour

    return {
        "per_hour": round(per_hour, 1) if per_hour is not None else None,
        "hours_left": round(hours_left, 2) if hours_left is not None else None,
        "partial": partial,
        "basis": basis,
        "cost_per_call": cost,
    }


def _load_creds() -> None:
    """(Re)load OpenSky creds: env vars first, then a UI-saved file (which wins)."""
    _creds.update(client_id="", client_secret="", source="none")
    cid, csec = os.getenv("OPENSKY_CLIENT_ID", ""), os.getenv("OPENSKY_CLIENT_SECRET", "")
    if cid and csec:
        _creds.update(client_id=cid, client_secret=csec, source="env")
    try:
        if CREDS_FILE.exists():
            data = json.loads(CREDS_FILE.read_text())
            if data.get("client_id") and data.get("client_secret"):
                _creds.update(
                    client_id=data["client_id"],
                    client_secret=data["client_secret"],
                    source="ui",
                )
    except Exception:
        pass


_load_creds()

# OpenSky anonymous API allows ~1 request per 10 seconds.
# Cache responses for 30 seconds to stay well within the limit.
# Cache is keyed by rounded location so different clients don't collide.
CACHE_TTL = 30
_cache: dict = {}

# Flight routes and aircraft types rarely change, so cache them for much longer
# (keyed by callsign / icao24) to avoid hammering the upstream free APIs.
ROUTE_CACHE_TTL = 3600  # 1 hour
TYPE_FAIL_TTL = 300     # failed type lookup: retry after 5 minutes
_route_cache: dict = {}
_aircraft_cache: dict = {}
_type_cache: dict = {}

# Nothing else removes old entries, so sweep them out on long-running servers.
CACHE_PRUNE_INTERVAL = 3600
_last_prune = 0.0

# Concurrent requests for the same area wait for one upstream fetch.
_fetch_locks: dict = {}
_fetch_locks_guard = threading.Lock()

# Ignore positions OpenSky hasn't updated recently; they no longer show the plane.
MAX_POSITION_AGE_S = 300

# A route is implausible if going via the plane's position adds this much distance.
ROUTE_MAX_DETOUR_RATIO = 1.25
ROUTE_MIN_DETOUR_KM = 100

# With more than this far to go, a speed below this says nothing about arrival time.
ETA_FAR_KM = 300
ETA_MIN_CRUISE_KMH = 400

# Shared across requests, so upstream free APIs never see more than this many
# aircraft being looked up at once.
ENRICH_WORKERS = 4
# Lookups (type, route, details) for one /api/flights answer get this long.
# Planes still waiting are returned without them; the lookups keep running and
# fill the caches, so the next refresh has them. Bounds a cold load of a big,
# busy area (hundreds of aircraft) to OpenSky's time plus this.
ENRICH_BUDGET_S = 20
_enrich_pool = ThreadPoolExecutor(max_workers=ENRICH_WORKERS, thread_name_prefix="enrich")


class OpenSkyRateLimit(Exception):
    """Raised when OpenSky returns HTTP 429 (too many requests)."""


def _opensky_fetch_token(client_id: str, client_secret: str) -> tuple[str, float]:
    """Request a fresh OAuth token. Returns (access_token, expires_in) or ('', 0)."""
    try:
        resp = requests.post(
            OPENSKY_TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            },
            headers=HTTP_HEADERS,
            timeout=10,
        )
        if resp.status_code == 200:
            j = resp.json()
            return (j.get("access_token", "") or "", float(j.get("expires_in", 1800)))
    except Exception:
        pass
    return "", 0.0


def _opensky_token_get() -> str:
    """
    Return a valid OpenSky OAuth access token, or '' for anonymous access.
    Caches the token until ~60 s before expiry. Any failure falls back to anonymous.
    """
    cid, csec = _creds["client_id"], _creds["client_secret"]
    if not (cid and csec):
        return ""
    now = time.time()
    if _opensky_token["access_token"] and now < _opensky_token["expiry"] - 60:
        return _opensky_token["access_token"]
    token, expires_in = _opensky_fetch_token(cid, csec)
    if token:
        _opensky_token["access_token"] = token
        _opensky_token["expiry"] = now + expires_in
    return token


def _save_creds(client_id: str, client_secret: str) -> bool:
    """
    Use UI-supplied creds now and persist them to a local (git-ignored) file.
    Returns False if the file couldn't be written, so they won't survive a restart.
    """
    _creds.update(client_id=client_id, client_secret=client_secret, source="ui")
    _opensky_token.update(access_token="", expiry=0.0)
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        # Create it private from the start; the secret is never world-readable.
        fd = os.open(CREDS_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(json.dumps({"client_id": client_id, "client_secret": client_secret}))
        os.chmod(CREDS_FILE, 0o600)
        return True
    except OSError:
        return False


def _clear_creds() -> bool:
    """
    Delete UI-saved creds and revert to env vars (or anonymous).
    Returns False if the file couldn't be deleted, in which case the saved creds
    are still in effect.
    """
    _opensky_token.update(access_token="", expiry=0.0)
    removed = True
    try:
        CREDS_FILE.unlink(missing_ok=True)
    except OSError:
        removed = False
    _load_creds()
    return removed


def _masked_id() -> str:
    cid = _creds["client_id"]
    if not cid:
        return ""
    return (cid[:4] + "…") if len(cid) > 4 else "…"


# ---------------------------------------------------------------------------
# Geo utilities — ported from firmware/utils/GeoUtils.h
# ---------------------------------------------------------------------------

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlon / 2) ** 2
    )
    return R * 2 * math.asin(math.sqrt(a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlon = math.radians(lon2 - lon1)
    lat1r = math.radians(lat1)
    lat2r = math.radians(lat2)
    x = math.sin(dlon) * math.cos(lat2r)
    y = math.cos(lat1r) * math.sin(lat2r) - math.sin(lat1r) * math.cos(lat2r) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def bounding_box(lat: float, lon: float, radius_km: float) -> tuple:
    """Return (lat_min, lat_max, lon_min, lon_max) for the given centre and radius."""
    lat_delta = radius_km / 111.0
    lon_delta = radius_km / (111.0 * math.cos(math.radians(lat)))
    return lat - lat_delta, lat + lat_delta, lon - lon_delta, lon + lon_delta


# ---------------------------------------------------------------------------
# Stage 1 — OpenSky state vectors
# ---------------------------------------------------------------------------

def fetch_state_vectors(center_lat: float, center_lon: float, radius_km: float) -> list[dict]:
    """
    Fetch ADS-B state vectors from OpenSky Network (anonymous, no auth).
    Filters results to within radius_km of the centre point.

    OpenSky states array field indices:
      0  icao24          4  last_contact    8  on_ground      12  sensors
      1  callsign        5  longitude       9  velocity       13  geo_altitude
      2  origin_country  6  latitude       10  true_track     14  squawk
      3  time_position   7  baro_altitude  11  vertical_rate  15  spi
                                                              16  position_source
    """
    lat_min, lat_max, lon_min, lon_max = bounding_box(center_lat, center_lon, radius_km)
    url = (
        f"{OPENSKY_BASE}/api/states/all"
        f"?lamin={lat_min:.6f}&lamax={lat_max:.6f}"
        f"&lomin={lon_min:.6f}&lomax={lon_max:.6f}"
    )

    have_creds = bool(_creds["client_id"] and _creds["client_secret"])

    # Use the free anonymous bucket first to conserve account credits; only fall
    # back to the authenticated (keyed) bucket if anonymous is rate-limited (429).
    resp = requests.get(url, headers=HTTP_HEADERS, timeout=15)
    _record_rate("anonymous", resp)
    mode = "anonymous"
    if resp.status_code == 429 and have_creds:
        token = _opensky_token_get()
        if token:
            resp = requests.get(url, headers={**HTTP_HEADERS, "Authorization": f"Bearer {token}"},
                                timeout=15)
            _record_rate("authenticated", resp)
            mode = "authenticated"
    _opensky_rate["last_mode"] = mode
    if resp.ok:
        _log_credits(opensky_credit_cost(radius_km, center_lat))

    if resp.status_code == 429:
        raise OpenSkyRateLimit(
            "OpenSky rate limit reached (429) on both anonymous and authenticated "
            "buckets. Please wait ~1 minute (or add credentials for a higher limit)."
            if have_creds else
            "OpenSky anonymous rate limit reached (429). Add a free OpenSky account "
            "in Settings for a higher limit, or wait ~1 minute."
        )
    resp.raise_for_status()
    payload = resp.json()
    states = payload.get("states") or []
    data_time = payload.get("time") or time.time()

    result = []
    for s in states:
        if len(s) < 17:
            continue
        lat = s[6]
        lon = s[5]
        if lat is None or lon is None:
            continue
        position_age = max(0, round(data_time - s[3])) if s[3] else None
        if position_age is not None and position_age > MAX_POSITION_AGE_S:
            continue
        dist = haversine_km(center_lat, center_lon, lat, lon)
        if dist > radius_km:
            continue
        result.append({
            "icao24": s[0] or "",
            "callsign": (s[1] or "").strip(),
            "origin_country": s[2] or "",
            "lat": lat,
            "lon": lon,
            # Barometric altitude reads below zero near the ground when air
            # pressure is low; a plane can't be below the runway, so show 0.
            "altitude_m": max(s[7], 0.0) if s[7] is not None else None,
            "on_ground": bool(s[8]),
            "velocity_ms": s[9],
            "heading_deg": s[10],
            "vertical_rate": s[11],
            "squawk": s[14] or "",
            "position_age_s": position_age,
            "distance_km": round(dist, 1),
            "bearing_deg": round(bearing_deg(center_lat, center_lon, lat, lon), 1),
        })
    return result


# ---------------------------------------------------------------------------
# Stage 2 — hexdb.io aircraft type lookup
# ---------------------------------------------------------------------------

def get_aircraft_type(icao24: str) -> str:
    """
    Return ICAO type code (e.g. 'B738') for the given ICAO24 hex, or ''.
    Answers (including "not found") are cached for ROUTE_CACHE_TTL. Failures are
    cached only for TYPE_FAIL_TTL, so an outage doesn't blank types for an hour.
    """
    if not icao24:
        return ""

    now = time.time()
    cached = _type_cache.get(icao24)
    if cached is not None and (now - cached["ts"]) < cached["ttl"]:
        return cached["data"]

    code = ""
    ttl = TYPE_FAIL_TTL
    try:
        resp = requests.get(f"{HEXDB_BASE}/api/v1/aircraft/{icao24}",
                            headers=HTTP_HEADERS, timeout=5)
        if resp.status_code == 200:
            code = resp.json().get("ICAOTypeCode", "") or ""
            ttl = ROUTE_CACHE_TTL
        elif resp.status_code == 404:
            ttl = ROUTE_CACHE_TTL
    except Exception:
        pass

    _type_cache[icao24] = {"data": code, "ts": now, "ttl": ttl}
    return code


def extract_airline_icao(callsign: str) -> str:
    """
    Extract 3-letter ICAO airline prefix from callsign.
    e.g. 'UAL123' -> 'UAL', 'BAW456' -> 'BAW'
    Returns '' if the callsign has fewer than 3 leading alpha characters.
    """
    prefix = ""
    for ch in callsign:
        if ch.isalpha():
            prefix += ch
        else:
            break
    return prefix[:3].upper() if len(prefix) >= 3 else ""


# ---------------------------------------------------------------------------
# Stage 4 — adsbdb.com flight route (origin / destination)
# ---------------------------------------------------------------------------

def _airport_summary(ap: dict) -> dict:
    """Reduce an adsbdb airport object to the fields the UI needs."""
    return {
        "iata": ap.get("iata_code", "") or "",
        "icao": ap.get("icao_code", "") or "",
        "name": ap.get("name", "") or "",
        "city": ap.get("municipality", "") or "",
        "country": ap.get("country_name", "") or "",
        "country_iso": ap.get("country_iso_name", "") or "",
        "lat": ap.get("latitude"),
        "lon": ap.get("longitude"),
    }


# adsbdb's airline table is community data and sometimes out of date, e.g. it
# still names ICAO code TKJ "Tarkim Havacilik" with no IATA code, though AJet
# has flown under TKJ since 2024. Hand-written corrections (our own data, not
# copied from adsbdb), keyed by ICAO airline code. Report errors upstream too,
# and remove an entry once adsbdb is fixed.
AIRLINE_OVERRIDES = {
    "TKJ": {"name": "AJet", "iata": "VF"},
}
_no_iata_reported = set()


def _apply_airline_override(icao: str, result: dict) -> dict:
    fix = AIRLINE_OVERRIDES.get(icao)
    if not fix:
        return result
    out = dict(result)
    if not result["airline_iata"]:
        # adsbdb's flight number lacks the airline prefix when it has no IATA
        # code ("9BR" for TKJ9BR); the real one can't be derived, so drop it.
        out["flight_iata"] = ""
    out.update(airline_name=fix["name"], airline_iata=fix["iata"], airline_callsign="")
    return out


def _note_missing_iata(icao: str, name: str) -> None:
    """FLASK_DEBUG=1 only: list airlines adsbdb gives no IATA code for, once each.
    Many are real (cargo, charter, military), but a stale name often shows up here."""
    if os.environ.get("FLASK_DEBUG") != "1" or not icao or icao in _no_iata_reported:
        return
    _no_iata_reported.add(icao)
    print(f"[airlines] {icao} '{name}' has no IATA code in adsbdb. If the name is "
          "out of date, add it to AIRLINE_OVERRIDES in app.py.", flush=True)


def get_route(callsign: str) -> dict:
    """
    Look up a flight's route + IATA flight number from adsbdb.com (free, keyless).
    Returns {"origin", "destination", "flight_iata", "airline_name", "airline_callsign", "airline_iata"}.
    Cached per callsign for ROUTE_CACHE_TTL to limit upstream calls.
    """
    empty = {"origin": None, "destination": None, "flight_iata": "", "airline_name": "", "airline_callsign": "", "airline_iata": ""}
    if not callsign:
        return empty

    now = time.time()
    cached = _route_cache.get(callsign)
    if cached is not None and (now - cached["ts"]) < ROUTE_CACHE_TTL:
        return cached["data"]

    result = dict(empty)
    try:
        resp = requests.get(f"{ADSBDB_BASE}/v0/callsign/{callsign}",
                            headers=HTTP_HEADERS, timeout=5)
        if resp.status_code == 200:
            route = resp.json().get("response", {}).get("flightroute", {})
            origin = route.get("origin")
            destination = route.get("destination")
            airline = route.get("airline") or {}
            result = {
                "origin": _airport_summary(origin) if origin else None,
                "destination": _airport_summary(destination) if destination else None,
                "flight_iata": route.get("callsign_iata", "") or "",
                "airline_name": airline.get("name", "") or "",
                "airline_callsign": airline.get("callsign", "") or "",
                "airline_iata": airline.get("iata", "") or "",
            }
            icao = airline.get("icao") or extract_airline_icao(callsign)
            if result["airline_name"] and not result["airline_iata"] and icao not in AIRLINE_OVERRIDES:
                _note_missing_iata(icao, result["airline_name"])
            result = _apply_airline_override(icao, result)
    except Exception:
        pass

    _route_cache[callsign] = {"data": result, "ts": now}
    return result


# ---------------------------------------------------------------------------
# Stage 5 — adsbdb.com aircraft details (registration / owner / photo)
# ---------------------------------------------------------------------------

def get_aircraft_details(icao24: str) -> dict:
    """
    Look up aircraft metadata from adsbdb.com by ICAO24 (Mode-S) hex.
    Returns registration, manufacturer, type code, owner, owner country, photo.
    Cached per icao24 for ROUTE_CACHE_TTL (registrations rarely change).
    """
    empty = {
        "registration": "", "manufacturer": "", "type_code": "",
        "owner": "", "owner_country": "", "photo": "", "photo_thumb": "",
    }
    if not icao24:
        return empty

    now = time.time()
    cached = _aircraft_cache.get(icao24)
    if cached is not None and (now - cached["ts"]) < ROUTE_CACHE_TTL:
        return cached["data"]

    result = dict(empty)
    try:
        resp = requests.get(f"{ADSBDB_BASE}/v0/aircraft/{icao24}",
                            headers=HTTP_HEADERS, timeout=5)
        if resp.status_code == 200:
            ac = resp.json().get("response", {}).get("aircraft", {}) or {}
            result = {
                "registration": ac.get("registration", "") or "",
                "manufacturer": ac.get("manufacturer", "") or "",
                "type_code": ac.get("icao_type", "") or "",
                "owner": ac.get("registered_owner", "") or "",
                "owner_country": ac.get("registered_owner_country_name", "") or "",
                "photo": ac.get("url_photo", "") or "",
                "photo_thumb": ac.get("url_photo_thumbnail", "") or "",
            }
    except Exception:
        pass

    _aircraft_cache[icao24] = {"data": result, "ts": now}
    return result


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def compute_progress(origin, destination, lat, lon, speed_kmh) -> dict:
    """
    Derive flight progress from route endpoints, current position and speed.
    All values are approximate (great-circle, constant speed). Returns keys:
    route_total_km, travelled_km, remaining_km, progress_pct, eta_min, route_plausible.
    Any value that can't be computed is None.

    Callsign-based routes are sometimes simply wrong (a callsign reused for another
    flight). If the plane is far off the line between the two airports, the route
    is marked implausible and no progress or ETA is reported from it.
    """
    out = {
        "route_total_km": None, "travelled_km": None,
        "remaining_km": None, "progress_pct": None, "eta_min": None,
        "route_plausible": True,
    }
    has_o = origin and origin.get("lat") is not None
    has_d = destination and destination.get("lat") is not None
    if has_o:
        out["travelled_km"] = round(haversine_km(origin["lat"], origin["lon"], lat, lon), 1)
    if has_d:
        out["remaining_km"] = round(haversine_km(lat, lon, destination["lat"], destination["lon"]), 1)
    if has_o and has_d:
        out["route_total_km"] = round(haversine_km(
            origin["lat"], origin["lon"], destination["lat"], destination["lon"]), 1)
        denom = out["travelled_km"] + out["remaining_km"]
        detour = denom - out["route_total_km"]
        if denom > out["route_total_km"] * ROUTE_MAX_DETOUR_RATIO and detour > ROUTE_MIN_DETOUR_KM:
            out.update(route_plausible=False, travelled_km=None, remaining_km=None)
            return out
        if denom > 0:
            out["progress_pct"] = max(0, min(100, round(out["travelled_km"] / denom * 100)))
    # Speed only predicts arrival once a plane is near cruise or close to landing.
    # A climbing airliner with a long way to go would otherwise show a silly ETA.
    if out["remaining_km"] is not None and speed_kmh and speed_kmh > 50:
        too_slow_to_judge = out["remaining_km"] > ETA_FAR_KM and speed_kmh < ETA_MIN_CRUISE_KMH
        if not too_slow_to_judge:
            out["eta_min"] = round(out["remaining_km"] / speed_kmh * 60)
    return out


# What a flight carries before its lookups finish (same keys as get_route() and
# get_aircraft_details() return when they find nothing).
_NO_ROUTE = {"origin": None, "destination": None, "flight_iata": "", "airline_name": "",
             "airline_callsign": "", "airline_iata": ""}
_NO_DETAILS = {"registration": "", "manufacturer": "", "type_code": "", "owner": "",
               "owner_country": "", "photo": "", "photo_thumb": ""}


def _enrich_flight(sv: dict) -> dict:
    """Add type, route, aircraft details, display units and progress to one state vector."""
    aircraft_code = get_aircraft_type(sv["icao24"])
    route = get_route(sv["callsign"])
    details = get_aircraft_details(sv["icao24"])
    # Fall back to adsbdb's type code if hexdb has none.
    return _assemble_flight(sv, aircraft_code or details["type_code"], route, details)


def _bare_flight(sv: dict) -> dict:
    """A flight whose lookups haven't finished: position, units and callsign only."""
    return _assemble_flight(sv, "", _NO_ROUTE, _NO_DETAILS)


def _assemble_flight(sv: dict, aircraft_code: str, route: dict, details: dict) -> dict:
    airline_icao = extract_airline_icao(sv["callsign"])
    alt_m = sv["altitude_m"]
    vel_ms = sv["velocity_ms"]
    speed_kmh = round(vel_ms * 3.6) if vel_ms is not None else None

    progress = compute_progress(
        route["origin"], route["destination"], sv["lat"], sv["lon"], speed_kmh)

    return {
        **sv,
        "airline_icao": airline_icao,
        "airline_name": route["airline_name"],
        "airline_callsign": route["airline_callsign"],
        "airline_iata": route["airline_iata"],
        "aircraft_code": aircraft_code,
        "flight_iata": route["flight_iata"],
        "origin": route["origin"],
        "destination": route["destination"],
        # Aircraft metadata (adsbdb)
        "registration": details["registration"],
        "manufacturer": details["manufacturer"],
        "owner": details["owner"],
        "owner_country": details["owner_country"],
        "photo": details["photo"],
        "photo_thumb": details["photo_thumb"],
        # Unit conversions for the UI
        "altitude_ft": round(alt_m * 3.28084) if alt_m is not None else None,
        "speed_kts": round(vel_ms * 1.94384, 1) if vel_ms is not None else None,
        "speed_kmh": speed_kmh,
        # Computed flight progress
        **progress,
    }


def fetch_flights(center_lat: float, center_lon: float, radius_km: float) -> list[dict]:
    """Run the full pipeline: state vectors → aircraft type → display names → progress."""
    vectors = fetch_state_vectors(center_lat, center_lon, radius_km)
    # No callsign on the ground is often a vehicle; in the air it's still a plane.
    wanted = [sv for sv in vectors if sv["callsign"] or not sv["on_ground"]]
    futures = [_enrich_pool.submit(_enrich_flight, sv) for sv in wanted]
    done, _ = wait(futures, timeout=ENRICH_BUDGET_S)
    # Order kept; anything not done in time goes out bare and fills in next refresh.
    return [fut.result() if fut in done else _bare_flight(sv) for fut, sv in zip(futures, wanted)]


def _fetch_lock_for(key: tuple) -> threading.Lock:
    """Return the lock that makes concurrent requests for one area share a fetch."""
    with _fetch_locks_guard:
        return _fetch_locks.setdefault(key, threading.Lock())


def _prune_caches(now: float) -> None:
    """Drop expired entries, at most once per CACHE_PRUNE_INTERVAL."""
    global _last_prune
    if now - _last_prune < CACHE_PRUNE_INTERVAL:
        return
    _last_prune = now
    # _cache keeps stale data for rate-limit fallback, but not beyond this.
    for cache in (_cache, _route_cache, _aircraft_cache):
        for key, entry in list(cache.items()):
            if now - entry["ts"] >= ROUTE_CACHE_TTL:
                cache.pop(key, None)
    for key, entry in list(_type_cache.items()):
        if now - entry["ts"] >= entry["ttl"]:
            _type_cache.pop(key, None)
    with _fetch_locks_guard:
        for key, lock in list(_fetch_locks.items()):
            if not lock.locked():
                del _fetch_locks[key]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _semver(v):
    """'v1.2.3' / '1.2.3' → (1, 2, 3); None for anything else (pre-releases, junk)."""
    m = _SEMVER_RE.match(v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def update_check_enabled() -> bool:
    return os.environ.get("OFW_UPDATE_CHECK", "1").strip().lower() not in ("0", "false", "no", "off")


def get_latest_version():
    """Return (latest_version, url) from GitHub, or (None, None). Cached."""
    now = time.time()
    if now - _version_cache["ts"] < _version_cache["ttl"]:
        return _version_cache["latest"], _version_cache["url"]

    latest, url = None, None
    headers = {**HTTP_HEADERS, "Accept": "application/vnd.github+json"}
    try:
        resp = requests.get(f"{GITHUB_API}/releases/latest", headers=headers, timeout=5)
        if resp.status_code == 200:
            rel = resp.json()
            if _semver(rel.get("tag_name")):
                latest, url = rel["tag_name"].lstrip("v"), rel.get("html_url")
        elif resp.status_code == 404:
            # No releases published yet — use the highest semver tag instead.
            resp = requests.get(f"{GITHUB_API}/tags", params={"per_page": 100},
                                headers=headers, timeout=5)
            resp.raise_for_status()
            tags = [t["name"] for t in resp.json() if _semver(t.get("name"))]
            if tags:
                best = max(tags, key=_semver)
                latest = best.lstrip("v")
                url = f"https://github.com/{GITHUB_REPO}/blob/{best}/CHANGELOG.md"
    except Exception:
        pass

    _version_cache.update(latest=latest, url=url, ts=now,
                          ttl=VERSION_CACHE_TTL if latest else VERSION_FAIL_TTL)
    return latest, url


def version_info() -> dict:
    """Current version, latest published version, and whether to nag."""
    latest, url = get_latest_version() if update_check_enabled() else (None, None)
    cur, new = _semver(APP_VERSION), _semver(latest)
    return {
        "current": APP_VERSION,
        "latest": latest,
        "update_available": bool(cur and new and new > cur),
        "url": url,
    }


def _json_with_headers(data, status=200, headers=None):
    resp = jsonify(data)
    resp.status_code = status
    for k, v in (headers or {}).items():
        resp.headers[k] = v
    return resp


def _stale_response(cached, reason: str, now: float):
    """Serve cached flights after a failed refresh, saying how old they are.

    The body stays a plain JSON array (the demo and API users rely on that);
    the staleness signal travels in X-OFW-* headers instead.
    """
    headers = {
        "X-OFW-Stale": reason,
        "X-OFW-Data-Age": str(int(now - cached["ts"])),
    }
    retry_at = _opensky_rate.get("retry_at") or 0
    if retry_at > now:
        headers["X-OFW-Retry-After"] = str(int(retry_at - now))
    return _json_with_headers(cached["data"], headers=headers)


def _friendly_error(exc: Exception) -> str:
    """Turn an upstream exception into a message worth showing to a person."""
    if isinstance(exc, requests.Timeout):
        return ("OpenSky didn't answer. It blocks some cloud/datacenter networks, "
                "or it may be down.")
    if isinstance(exc, requests.ConnectionError):
        return "Can't reach OpenSky. Check this machine's internet connection."
    return "Unexpected error fetching flights (see the server log)."


@app.route("/api/flights")
def api_flights():
    # Location + radius come from query params (browser geolocation / UI).
    # There is no server-side default — the client must supply them.
    lat_arg = request.args.get("lat")
    lon_arg = request.args.get("lon")
    if lat_arg is None or lon_arg is None:
        return jsonify({"error": "Location required (lat & lon query params)"}), 400
    try:
        lat = float(lat_arg)
        lon = float(lon_arg)
        radius = float(request.args.get("radius", DEFAULT_RADIUS_KM))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid lat/lon/radius"}), 400
    if not all(math.isfinite(v) for v in (lat, lon, radius)):
        return jsonify({"error": "Invalid lat/lon/radius"}), 400
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify({"error": "Latitude must be -90..90 and longitude -180..180"}), 400
    radius = min(max(radius, 1.0), MAX_RADIUS_KM)

    # Cache keyed by rounded location so distinct clients don't collide.
    key = (round(lat, 3), round(lon, 3), round(radius, 1))
    now = time.time()
    _prune_caches(now)
    cached = _cache.get(key)
    if cached is not None and (now - cached["ts"]) < CACHE_TTL:
        return _json_with_headers(cached["data"],
                                  headers={"X-OFW-Data-Age": str(int(now - cached["ts"]))})

    with _fetch_lock_for(key):
        # Another request may have filled the cache while this one waited.
        now = time.time()
        cached = _cache.get(key)
        if cached is not None and (now - cached["ts"]) < CACHE_TTL:
            return _json_with_headers(cached["data"],
                                      headers={"X-OFW-Data-Age": str(int(now - cached["ts"]))})
        try:
            data = fetch_flights(lat, lon, radius)
            _cache[key] = {"data": data, "ts": now}
            return _json_with_headers(data, headers={"X-OFW-Data-Age": "0"})
        except OpenSkyRateLimit as exc:
            # Serve stale data if we have any (labelled as such); otherwise report the limit.
            if cached is not None:
                return _stale_response(cached, "rate_limit", now)
            headers = {}
            retry_at = _opensky_rate.get("retry_at") or 0
            if retry_at > now:
                headers["X-OFW-Retry-After"] = str(int(retry_at - now))
            return _json_with_headers({"error": str(exc), "rate_limited": True}, 429, headers)
        except Exception as exc:
            print(f"Error fetching flights: {exc!r}", flush=True)
            if cached is not None:
                return _stale_response(cached, "error", now)
            return jsonify({"error": _friendly_error(exc)}), 500


@app.route("/")
def index():
    return render_template("index.html", default_radius=DEFAULT_RADIUS_KM)


@app.route("/api/version")
def api_version():
    """Running version + latest GitHub release, for the in-app update banner."""
    return jsonify(version_info())


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}


def _hostname(value: str) -> str:
    """Hostname from a Host header or an Origin URL ('http://a:5050' → 'a')."""
    v = (value or "").strip().lower()
    if "://" in v:
        v = v.split("://", 1)[1]
    v = v.split("/", 1)[0]
    if v.startswith("["):                     # IPv6 literal, keep the brackets
        return v.split("]", 1)[0] + "]"
    return v.rsplit(":", 1)[0] if ":" in v else v


def remote_config_enabled() -> bool:
    return os.environ.get("OFW_REMOTE_CONFIG", "").strip().lower() in ("1", "true", "yes", "on")


def _config_write_allowed() -> bool:
    """Only the machine running the app may change credentials (unless opted out).

    The request must be addressed to localhost/127.0.0.1/[::1] (Host), and come
    from a localhost page when the browser says (Origin), whatever address it
    arrives from. The client address isn't used: Docker port-publishing hides
    loopback behind the bridge address, and a reverse proxy on this machine
    connects from 127.0.0.1 on behalf of other devices. A website using DNS
    rebinding sends its own domain as Host, so it is refused too. On this
    machine, open the app as http://localhost:5050 to change credentials, or set
    OFW_REMOTE_CONFIG=1. Not a defence against someone on the LAN forging headers.
    """
    if remote_config_enabled():
        return True
    if _hostname(request.host) not in _LOCAL_HOSTS:
        return False
    origin = request.headers.get("Origin")
    return origin is None or _hostname(origin) in _LOCAL_HOSTS


CONFIG_LOCKED_MSG = ("Credentials can only be changed from the machine running "
                     "OpenFlightWall (or set OFW_REMOTE_CONFIG=1).")


@app.route("/api/config", methods=["GET"])
def get_config():
    """Report OpenSky auth status + last-seen rate limit (never returns the secret)."""
    return jsonify({
        "configured": bool(_creds["client_id"] and _creds["client_secret"]),
        "client_id_masked": _masked_id(),
        "source": _creds["source"],
        "writable": _config_write_allowed(),
        "rate": {
            "anonymous": _opensky_rate["anonymous"]["remaining"],
            "authenticated": _opensky_rate["authenticated"]["remaining"],
            "last_mode": _opensky_rate["last_mode"],
            "retry_after": _opensky_rate["retry_after"],
            "budget": credit_budget(),
        },
    })


@app.route("/api/config", methods=["POST"])
def set_config():
    """Validate and store OpenSky credentials supplied from the UI."""
    if not _config_write_allowed():
        return jsonify({"ok": False, "error": CONFIG_LOCKED_MSG}), 403
    body = request.get_json(silent=True) or {}
    cid = (body.get("client_id") or "").strip()
    csec = (body.get("client_secret") or "").strip()
    if not cid or not csec:
        return jsonify({"ok": False, "error": "Both client_id and client_secret are required."}), 400
    token, _ = _opensky_fetch_token(cid, csec)
    if not token:
        return jsonify({"ok": False, "error": "OpenSky rejected these credentials."}), 400
    persisted = _save_creds(cid, csec)
    return jsonify({
        "ok": True, "configured": True, "client_id_masked": _masked_id(), "source": "ui",
        "persisted": persisted,
    })


@app.route("/api/config", methods=["DELETE"])
def delete_config():
    """Clear UI-saved credentials (revert to env vars or anonymous)."""
    if not _config_write_allowed():
        return jsonify({"ok": False, "error": CONFIG_LOCKED_MSG}), 403
    removed = _clear_creds()
    return jsonify({
        "ok": removed,
        "error": None if removed else "Could not delete the saved credentials file.",
        "configured": bool(_creds["client_id"] and _creds["client_secret"]),
        "client_id_masked": _masked_id(),
        "source": _creds["source"],
    })


if __name__ == "__main__":
    mode = "authenticated (OAuth)" if (_creds["client_id"] and _creds["client_secret"]) else "anonymous"
    print(f"OpenSky access: {mode}")

    # Announce a newer release in the console without delaying startup. With the
    # debug reloader, only in its child process so the line is not printed twice.
    def _announce_update():
        info = version_info()
        if info["update_available"]:
            print(f"\n  ✨ New version v{info['latest']} available "
                  f"(running v{info['current']}) — {info['url']}\n", flush=True)

    # Flask's debugger can run code from the browser, so it is opt-in (FLASK_DEBUG=1).
    debug = os.environ.get("FLASK_DEBUG") == "1"
    if (not debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true") and update_check_enabled():
        threading.Thread(target=_announce_update, daemon=True).start()
    # Loopback only by default; OFW_HOST=0.0.0.0 lets a TV, Pi or phone on the LAN in.
    host = os.environ.get("OFW_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(os.environ.get("PORT", "5050"))
    if host in ("0.0.0.0", "::"):
        print(f"Listening on all interfaces: open http://<this machine's LAN IP>:{port} "
              "on other devices.")
    app.run(debug=debug, host=host, port=port)
