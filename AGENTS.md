# AGENTS.md — OpenFlightWall

Guidance for AI coding assistants (and human contributors) working on this repo: a local Python/Flask dashboard that shows nearby flights using only free APIs — keyless by default, with an optional free OpenSky account for a higher rate limit. Two views: a flight-card grid and a Leaflet/OpenStreetMap map.

## Hard Constraints

- **NEVER** suggest paid APIs or services (no FlightAware AeroAPI, no aviation data subscriptions).
- **NEVER** add API keys or credentials to the codebase.
- **All data sources must be free** (keyless preferred): OpenSky (optional free OAuth), hexdb.io, adsbdb.com, airport-data.com photos (linked from adsbdb), Kiwi.com logos, OpenStreetMap tiles, Leaflet from unpkg, GitHub API (update check only), Open-Meteo geocoding (browser-side place search only; free for non-commercial use, CC BY 4.0, GeoNames data).
- There is no config file for location/radius — those live in the browser. The only optional server config is OpenSky OAuth via `OPENSKY_CLIENT_ID`/`OPENSKY_CLIENT_SECRET`, the update-check opt-out `OFW_UPDATE_CHECK=0`, the credentials folder `OFW_DATA_DIR`, the listen address `OFW_HOST` (default `127.0.0.1`, `python app.py` only) and `PORT`, `OFW_REMOTE_CONFIG=1` to allow credential changes from other devices, and `FLASK_DEBUG=1` for development (env or `.env`).
- **Don't commit or bundle adsbdb route data.** Showing routes live is how the app works, but keep recorded routes out of the repo and the website. `site/snapshot.json` uses hand-written samples.
- Before adding a new data source, confirm it is free and requires no key. (Hosted dark map styles such as CARTO and Stadia now require a key, which is why the dark map recolours OSM tiles with CSS instead.)

## Project Layout

```
OpenFlightWall/
├── app.py              # Flask server + data pipeline (edit for backend changes)
├── pyproject.toml      # uv project config (deps: flask, requests, python-dotenv)
├── uv.lock             # Reproducible dependency lockfile
├── tests/              # Stdlib unittest: python -m unittest discover tests
├── site/               # GitHub Pages: landing page + replay demo (see "GitHub Pages" below)
├── .env.example        # Committed template for optional OpenSky OAuth creds
├── .env                # Local secrets — git-ignored, never committed (optional)
└── templates/
    ├── index.html      # Single-file frontend (vanilla HTML/CSS/JS + Leaflet CDN)
    ├── aircraft_names.js  # Type code → name table, included into index.html's script
    ├── aircraft_types.js  # Type code → [drawing family, length m, flags] for the art
    └── airline_colors.js  # Airline ICAO → [fin, accent] colours + CARGO_OPERATORS
```

Location and radius are chosen in the browser and passed to `/api/flights` as query params. `.env` (git-ignored) optionally holds OpenSky OAuth credentials; `.env.example` is the committed template.

## Data Pipeline

```
OpenSky anonymous  →  state vectors  (lat/lon/callsign/icao24/alt/speed/heading/vertical_rate/squawk)
hexdb.io           →  aircraft type code from ICAO24 (fallback: adsbdb icao_type)
adsbdb.com route   →  origin/destination airports, IATA flight number, airline name + telephony + IATA
adsbdb.com aircraft→  registration, manufacturer, owner, photo
Kiwi.com CDN       →  airline logo by IATA code (client-side image URL)
computed           →  distance travelled/remaining, progress %, rough ETA
GitHub API         →  latest release / tags (update check only, cached 6 h, OFW_UPDATE_CHECK=0 disables)
```

## Key Functions in app.py

| Function | Purpose |
|---|---|
| `haversine_km(...)` | Great-circle distance (originally ported from TheFlightWall firmware's `GeoUtils.h`) |
| `bearing_deg(...)` | Compass bearing (originally ported from TheFlightWall firmware's `GeoUtils.h`) |
| `bounding_box(lat, lon, radius_km)` | lat/lon bounds for OpenSky query |
| `fetch_state_vectors(center_lat, center_lon, radius_km)` | GET OpenSky, parse states (incl. squawk), filter by radius |
| `extract_airline_icao(callsign)` | `"UAL123"` → `"UAL"` |
| `get_aircraft_type(icao24)` | hexdb.io lookup → ICAO type code |
| `get_route(callsign)` | adsbdb.com → `{origin, destination, flight_iata, airline_name, airline_callsign, airline_iata}` (1 h cached), then `_apply_airline_override()` |
| `AIRLINE_OVERRIDES` / `_apply_airline_override(icao, result)` | Hand-written corrections for adsbdb's out-of-date airline table, keyed by ICAO airline code (`TKJ` → AJet, `VF`). Sets name and IATA; drops `flight_iata` when adsbdb had no IATA code (its "9BR" can't be turned into a real flight number). Our own data, so fine to commit. Remove an entry once adsbdb is fixed |
| `_note_missing_iata(icao, name)` | With `FLASK_DEBUG=1`, prints each airline adsbdb has no IATA code for, once per run: the usual place stale names show up |
| `get_aircraft_details(icao24)` | adsbdb.com → `{registration, manufacturer, type_code, owner, owner_country, photo, photo_thumb}` (1 h cached) |
| `compute_progress(origin, dest, lat, lon, speed_kmh)` | → `{route_total_km, travelled_km, remaining_km, progress_pct, eta_min}` |
| `_airport_summary(ap)` | Reduce adsbdb airport to iata/icao/name/city/country/country_iso/lat/lon |
| `fetch_flights(center_lat, center_lon, radius_km)` | Orchestrates full pipeline. Lookups run on `_enrich_pool` and get `ENRICH_BUDGET_S` (20 s); planes not done by then go out as `_bare_flight()` (same keys, no route/type/details) while their lookups keep filling the caches. `_enrich_flight()` and `_bare_flight()` both build through `_assemble_flight()` |
| `APP_VERSION` / `_read_app_version()` | Running version, read from `pyproject.toml` (the single source of truth; the Docker image copies it in) |
| `get_latest_version()` | GitHub `/releases/latest`, falling back to the highest `vX.Y.Z` tag while the repo has no releases → `(version, url)`; cached 6 h (30 min on failure) in `_version_cache` |
| `_stale_response(cached, reason, now)` | Cached flights after a failed refresh, with `X-OFW-Stale` / `X-OFW-Data-Age` / `X-OFW-Retry-After` headers (body stays a plain array) |
| `_friendly_error(exc)` | Timeout / connection / other → a message fit for the UI; the raw exception only goes to the server log |
| `_config_write_allowed()` | Guard for POST/DELETE `/api/config`: Host must name localhost/127.0.0.1/[::1] and Origin, if sent, must be local, whatever the client address; `OFW_REMOTE_CONFIG=1` bypasses. The client address is deliberately not trusted: Docker port-publishing hides loopback, and a reverse proxy on the same machine connects from 127.0.0.1 for LAN devices. Rebinding sends the attacker's domain as Host, so it is refused. Don't widen this to IP or `.local` Hosts: that let proxied LAN devices through. Not a defence against forged headers on the LAN |
| `opensky_credit_cost(radius_km, lat)` | Credits per `/states/all` call from the box area: ≤25 sq° → 1, ≤100 → 2, ≤400 → 3, else 4 |
| `_credit_log` / `_log_credits(cost)` | Deque of `(ts, credits)` for each charged OpenSky call (not 429s); burn is counted from our own calls, so the daily reset can't distort it |
| `credit_budget()` | `{per_hour, hours_left, partial, basis, cost_per_call}`. `per_hour` is measured over the last hour once there are 5 min of calls (`basis: "measured"`), else last cost × 3600 / `CACHE_TTL` (`"estimated"`). `hours_left` = anonymous remaining (+ account remaining when configured) / `per_hour`; 0 when all usable buckets are empty; `partial: true` when a usable bucket's balance is unknown (an account not used yet today), making `hours_left` a lower bound (badge shows `≈3 h+ left`). Exposed as `rate.budget` in `GET /api/config` |
| `HTTP_HEADERS` | Descriptive User-Agent sent to OpenSky, hexdb, adsbdb and GitHub |
| `version_info()` | `{current, latest, update_available, url}`; skips GitHub entirely when `update_check_enabled()` is false (`OFW_UPDATE_CHECK=0`) |

## Caching

- `_cache` — full flight list, keyed by rounded (lat, lon, radius), `CACHE_TTL = 30` s. Protects the OpenSky rate limit (~1 req/10s).
- `_route_cache` / `_aircraft_cache` — per-callsign / per-icao24, `ROUTE_CACHE_TTL = 3600` s.
- `_type_cache` — hexdb.io type per icao24. Answers (including 404) use `ROUTE_CACHE_TTL`; failures use `TYPE_FAIL_TTL = 300` s.
- `_prune_caches()` removes expired entries at most hourly (`CACHE_PRUNE_INTERVAL`), including stale `_cache` data older than `ROUTE_CACHE_TTL`.
- `_fetch_lock_for(key)` makes concurrent `/api/flights` requests for one area share a single fetch. `_enrich_pool` caps enrichment at `ENRICH_WORKERS = 4` aircraft at a time across all requests.
- All of this state, plus credentials and rate counters, lives in process memory, so the Docker image must stay at `--workers 1` (use threads to scale).

## Route and position checks

- `compute_progress()` sets `route_plausible: false` when going via the plane adds over 25% and over 100 km to the route. Progress fields are then `None`, and the UI shows "Route unverified" and draws no route line. Only `=== false` counts, since the demo and older data may omit it.
- `compute_progress()` gives no ETA when more than `ETA_FAR_KM` (300) remains at under `ETA_MIN_CRUISE_KMH` (400), since speed then says nothing about arrival.
- `fetch_state_vectors()` drops fixes older than `MAX_POSITION_AGE_S = 300` and exposes `position_age_s`; `renderMap()` uses it so the glide starts from when the position was measured.

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Serves `templates/index.html`; injects `DEFAULT_RADIUS_KM` via a `data-default-radius` body attribute |
| `GET` | `/api/flights?lat&lon&radius` | Enriched JSON array. `lat`/`lon` **required** (400 if missing, non-finite or out of range); `radius` defaults to `DEFAULT_RADIUS_KM` and is clamped to 1…`MAX_RADIUS_KM` (250). Always sends `X-OFW-Data-Age` (s); a cached fallback after a 429 or error adds `X-OFW-Stale: rate_limit\|error` and, when known, `X-OFW-Retry-After` (s). 429/500 bodies are `{error}` with a friendly message |
| `GET` | `/api/version` | `version_info()` — powers the in-app update toast and the version line in ⚙ Settings |
| `GET` | `/api/config` | OpenSky auth status `{configured, client_id_masked, source, writable, rate:{anonymous, authenticated, last_mode, retry_after, budget}}` (never returns the secret) |
| `POST` | `/api/config` | Body `{client_id, client_secret}` — validates via a token request, then persists to `opensky_creds.json`. 403 unless `_config_write_allowed()` |
| `DELETE` | `/api/config` | Clears UI-saved creds (reverts to env/anonymous). 403 unless `_config_write_allowed()` |

Other backend facts:
- **OpenSky states array** field indices: `0=icao24, 1=callsign, 5=lon, 6=lat, 7=baro_alt, 8=on_ground, 9=velocity, 10=heading, 11=vertical_rate, 14=squawk`.
- **Unit conversions server-side**: altitude m → ft (`* 3.28084`), speed m/s → kts (`* 1.94384`) and km/h (`* 3.6`, field `speed_kmh`).
- **Airline ICAO extraction**: first 3 alpha chars of callsign, e.g. `"UAL123"` → `"UAL"`.
- **Flight number**: `flight_iata` (adsbdb `callsign_iata`) shown next to the callsign in cards/hero/popup.
- **OpenSky auth**: keyless by default; optional free OAuth via ⚙ Settings modal (`/api/config` GET/POST/DELETE, validated live, persisted to git-ignored `opensky_creds.json`), or `OPENSKY_CLIENT_ID`/`OPENSKY_CLIENT_SECRET` env/`.env`. Load precedence: UI-saved file > env. `fetch_state_vectors` uses the **anonymous bucket first** and only falls back to the keyed bucket on 429 (conserves account credits). `OpenSkyRateLimit` (429) is served stale-cache or a friendly 429. `_record_rate()` tracks remaining credits **per bucket** (`_opensky_rate.anonymous`/`.authenticated`), exposed via `/api/config` as `rate:{anonymous, authenticated, last_mode, retry_after}` and shown as a header badge (both buckets).

## Frontend Features (templates/index.html)

- **Freshness and errors**: `loadFlights()` reads the `X-OFW-*` headers and `data.error` (never discarded). `lastFreshAt` is when the shown data was measured; `checkStaleness()` (every poll and every 30 s) adds `body.stale` past `STALE_DIM_MS` (5 min), which dims cards, table, hero, map markers and the wall. A stale fallback only replaces `latestFlights` when there is none or it belongs to another area (`latestKey` vs the request's `queryKey()`). `loadFlights()` runs one request at a time (`loadInFlight`, re-run when the key changed); the fetch aborts after `FETCH_TIMEOUT_MS` (90 s, above the server's worst case of OpenSky's ~40 s plus `ENRICH_BUDGET_S`; an abort mid-body also reports as a timeout), and an answer or error whose key no longer matches is dropped. A new location or radius aborts the running request (`inFlightCtrl`) and queues the new one. An error clears flights only when the location (`spotOf()`, lat/lon without radius) changed. `setLocation()` resets `knownAirborne`/`newFlightsPrimed`. `#notice` (`showNotice(kind, html)` / `clearNotice(...kinds)`, kinds `stale`/`error`/`info`, callers escape) is visible at every width, unlike `#status-text`. `.dot.stale` is amber. `emptyListHtml()` also covers "Looking for flights…" (before `firstLoadDone`) and a failed first load (`lastLoadError`).
- **Preferences**: `prefGet(key, def)` / `prefSet(key, value, def)` over `lsGet`/`lsSet` (a default value removes the key). `initPrefs()` restores `ofw:sound`, `ofw:sort`, `ofw:autoDismiss`; `initNotify()` restores `ofw:notify` only when permission is already granted; `restoreSavedView()` applies `ofw:view` from `setLocation()` on the first location (not in wall mode).
- **Hidden tabs**: `loadFlights()` returns early while `document.hidden` unless `pollWhileHidden()` (wall mode, or notifications on and granted). The `visibilitychange` listener catches up when `lastPollAt` is older than `POLL_MS`.

- **Views**: `setView('cards'|'table'|'map', thenDo, remember = true)` (stores `ofw:view`; `focusPlane()` passes `false`); map uses Leaflet + OpenStreetMap tiles. `thenDo` runs once the map has been resized.
- **Position history**: `recordHistory()` runs on every poll in both `loadFlights` branches, into `flightHistory` (icao24 → `{points: [{lat, lon, alt, hdg, t}], seen, turnDeg, turnPoints, turnSpanMs}`, capped at `HISTORY_POINTS`, forgotten after `HISTORY_FORGET_MS`). Trails (`m.path`) and `altitudeChartHtml()` read it via `historyPoints()`, so they survive view switches and filtering. A radar view should reuse it.
- **Aircraft names**: `AIRCRAFT_NAMES` in `templates/aircraft_names.js` is a hand-written table of ICAO type code → display name. `index.html` pulls it in with a Jinja `{% include %}`, so it is still one page with no extra request, and `site/build.py` inlines it the same way. `aircraftName(f)` falls back to the code, and `aircraftHtml(f, missing)` adds the code on hover. Display and search use the name; `aircraftClass()`, filters and `type:` watchlist entries keep using `aircraft_code`. Don't use the lookups' `Type` text, which is inconsistent (`A320 251NSL`).
- **Altitude colours**: `altitudeColor(f)` uses `ALTITUDE_BANDS`, a one-hue ordinal ramp validated against the dark map. Don't add red (reserved for `isEmergency`) or unrelated hues: bands that differ only by hue fail colour-blindness checks. `legendHtml()` follows the units.
- **Map labels**: `updatePlaneLabel(m)` / `toggleMapLabels()`, the Aa control, stored in `ofw:mapLabels`, off by default. Tooltip text goes through `esc()`.
- **Keep centred**: `centredIcao`, `toggleCentred()`, `stopCentred()`. `glideFrame()` pans to the plane (`renderMap()` does in reduced motion). Stops on drag, Esc, ✕, `applyUserLocation()` or when the plane leaves the list. **Any button that rebuilds itself on click must call `event.stopPropagation()`**: once its element is detached, Leaflet treats the click as a map click, and that sets the user's location.
- **Keyboard shortcuts**: a second `keydown` listener handles `/`, `V`, `L`, `C`, ignored while typing, with modifier keys, in wall mode, or with a dialog or the overhead alert open. `C` acts on `selectedIcao`, set by a marker or table-row click.
- **Table view**: `renderTable()` builds from `TABLE_COLS` (`value` sorts, `html` shows; every cell escapes). `onTableSort()` toggles direction, nulls always sort last, and the choice is stored in `ofw:tableSort`. The flight button calls `focusPlane(icao)`, which switches to the map and opens that popup. Reg, Heading and Squawk hide below 600 px.
- **Units**: all display goes through `fmtAlt`, `fmtSpeed`/`fmtSpeedAlt`, `fmtVRate`, `fmtDist` (or `altNum`/`speedNum`/`distNum` with `altUnit()`/`speedUnit()`/`distUnit()` for separate labels). Never print `altitude_ft` or `distance_km` directly. Set in ⚙ (`onUnitsChange()`), stored in `ofw:units`. The header radius input stays in km.
- **Search**: `#search` sits outside `.controls` so it stays visible. `matchesSearch()` + `getListedFlights()` drive cards, table and map only. Search is not saved and does not affect wall mode, the hero or alerts.
- **Filters**: `filters` (`hidden` groups from `FILTER_GROUPS`, `altMinFt`, `altMaxFt`, `airline`) are applied by `passesFilters()` inside `getVisibleFlights()`, so they also affect the hero and wall mode. Altitudes stay in feet and `syncFilterInputs()` converts for display. Stored in `ofw:filters`. `checkSpecialAlerts` reads `latestFlights`, so it can never be filtered away. `checkOverhead` and `checkNewFlights` read `alertFlights()`: `latestFlights`, or only those passing `passesFilters()` when the opt-in **Alerts follow filters** box in the Filters panel is ticked (`alertsFollowFilters`, `onAlertsFollowFilters()`, stored in `ofw:alertsFollowFilters`, off by default). Filter changes call `resyncKnownAirborne()` so planes that newly pass don't ping as new.
- **Phase and score**: `flightPhase(f)` (`vertical_rate` is m/s; shown by `phaseChip(f)` on cards, hero, popups, overhead and wall detail, and the table) and `overheadScore(f)` (lower is better; ground planes last).
- **Map**: base layers `Dark` (OSM tiles with the `.dark-tiles` CSS filter, default) and `Standard`, switched via `L.control.layers`, persisted to `ofw:mapStyle`. Plane markers persist in `mapMarkers` (icao24 → `{f, marker, trail, path, shown, from, t0, fixT}`); `renderMap()` updates/adds/removes instead of clearing, so popups survive polls (`planeIcon()` draws `topViewSvg(fam)`, a north-up silhouette per family built from `TOP_VIEWS` (cached, our own shapes, dark outline instead of a CSS filter), sized by family, shrunk to 62% and faded on the ground; codes in `GROUND_VEHICLE_CODES` (`SERV`…) draw as a small dot; `updatePlaneIcon()` only swaps the icon when heading/colour/size/type change; `planePopupHtml()`). `glideFrame()` (rAF, ~10 fps, only in map view with the tab visible) dead-reckons airborne planes with `destinationPoint()` for up to `GLIDE_MAX_S` and eases onto each new fix over `GLIDE_BLEND_MS`; `placePlane()` also extends the trail (`TRAIL_POINTS` recent fixes). `prefers-reduced-motion` disables gliding.
- **Header on narrow screens**: below 1330 px `.controls` becomes a drop-down panel toggled by the ☰ `#controls-btn` (`toggleControls()`; outside click / Esc closes). A `ResizeObserver` keeps `--header-h` in sync so `#map` fills `100dvh - header`. `setStatus()` mirrors the status text into the dot's `title` (the text is hidden there).
- **Location** (no config file): `requestLocation()` shows `#loc-prompt` straight away (`showLocPrompt(msg, false)`; the geolocation timeout doesn't count time on the permission prompt) and starts geolocation. The prompt offers place search (`searchPlace()` → Open-Meteo geocoding from the browser, results via `pickPlace(i)`; `lat, lon` text goes to `manualLocation()`) and lat/lon entry under **Enter coordinates**. Map click also calls `setLocation()`. `applyUserLocation()` centres the map. Polling starts only once a location is set (`beginPolling()`).
- **Saved location** (opt-in): **Save location** checkbox in ⚙ → `onSaveLocation()`. `initSavedLocation()` runs from `start()` in place of a bare `requestLocation()`: it restores `ofw:location` when `ofw:saveLocation` is set (skipping geolocation and pre-filling the manual inputs), else falls back to `requestLocation()`. `setLocation()` re-writes the store on every location change while the box is ticked; unticking deletes it. Every `localStorage` call is wrapped — it *throws* where site data is blocked — and `storageAvailable()` disables the checkbox in that case. The saved copy stays in the browser, but the current location still goes to `/api/flights` on each poll, and `fetch_state_vectors()` sends OpenSky an area box around it. Keep README → Privacy accurate if this changes.
- **Radius**: `radiusKm` seeded from `document.body.dataset.defaultRadius`; header input calls `onRadiusChange()` (re-fetches + resizes map circle).
- **Vector aircraft**: `planeSvg(f, id)` draws a side profile from `aircraftProfile(f)`, which reads `AIRCRAFT_TYPES` (`templates/aircraft_types.js`, every code in `AIRCRAFT_NAMES`): `[family, length m, flags]`. Families: `narrow`, `regional`, `widetwin`, `tri`, `quad`, `rearjet`, `bizjet`, `tprop`, `light`, `lighttwin`, `glider`, `milprop`, `miljet`, `fighter`, `heli`, `heli2`. Flags such as `T`, `hi`/`lo`, `sharklet`/`blended`/`raked`/`split`/`fence`, `hump`, `double`, `beluga`, `dorsal`, `tri3`, `tailjet`, `owe`, `e4`/`e6`, `fixed` and `tp` change the drawing.
  - **Classes:** `aircraftClass()` maps the family to the 8 filter classes (`FAMILY_CLASS`; keep those names, `FILTER_GROUPS` and saved filters depend on them; `tp` makes a light single a turboprop). It falls back to prefix regexes for unlisted codes. Those regexes once drew the A319neo as a helicopter, so check new patterns against the table.
  - **Geometry:** `jetBody()` builds everything from `FAMILIES` (per-family proportions) and the type length: fuselage, fin and tailplane, window `<pattern>` (none for `CARGO_OPERATORS`), cockpit, doors, wing, winglets, engines via `nacelle()`/`propeller()`, gear (`gearDown()`: on the ground, below 1,000 ft, or below 1,800 ft descending), lights (`.beacon`/`.strobe`, opacity-only animation), `planePitch()` from `vertical_rate`, and contrails from the engine exhausts above 26,000 ft. Helicopters use `heliBody()`/`chinookBody()`, fighters `fighterBody()`.
  - **Livery:** `livery(f)` reads `AIRLINE_COLORS` (fin and accent), then `AIRLINE_COLOR_ALIASES` for sub-brands (`SHT` → `BAW`); unknown airlines get `HOUSE_LIVERY`. `finMark()` puts the 128 px Kiwi logo in a white badge (`{id}-tail-badge`, shown by `loadTailLogo()`) or the ICAO code. `fitName()` cuts the airline name at a word.
  - **Rules:** `isWestbound()` mirrors the drawing and `unflip()` keeps text readable. `id` must be unique per copy on the page (`oh`, `hero`, `wall`). All paths are our own: never copy shapes from tar1090, AircraftShapesSVG or other GPL/BY-SA sets. Airline colours are hand-checked facts; leave an airline out rather than guess.
- **Sky**: `sunElevation(lat, lon)` (our own low-precision solar position) → `skyPhase()` → `body[data-sky]` = `day`/`golden`/`twilight`/`night`, set by `updateSky()` on every location change and once a minute. CSS gives `.overhead` and `.wall` a matching gradient (night adds static stars, dims `.contrail`, and dims the plane with the same `filter` that carries its drop-shadow; twilight dims it less). It is computed in the browser, nothing is sent.
- **Hero banner**: `renderHero()` spotlights `mostOverheadFlight()`, which uses `overheadScore()`. Wall mode ranks by `overheadScore()` too (see Wall mode). It reuses `planeSvg(f, 'hero')` + `loadTailLogo(f, 'hero')` (the `id` argument prefixes every SVG element id so the hero and overhead copies don't collide) plus `renderRoute()`/`renderProgress()`; the plane is only rebuilt when the closest aircraft or its direction changes (`hero.dataset.key`).
- **Overhead alert**: `checkOverhead()` / `dismissOverhead()`, fires within `OVERHEAD_KM` (3 km). The overlay draws a side-view SVG airliner via `planeSvg(f, 'oh')` (mirrored for westbound headings, lettering counter-flipped), paints the airline logo onto the tail fin with `loadTailLogo(f, 'oh')` (probes the Kiwi.com URL with `new Image()`, falls back to the ICAO code), and `renderOverheadInfo(f)` fills `#oh-detail` with the shared `flightDetailHtml(f)` (title, route, progress, stat tiles; also used by wall mode) on every poll; the SVG is only rebuilt when the overhead aircraft changes. Optional **auto-dismiss**: dropdown in ⚙ labelled "Overhead alert" (options: Stays open / Dismiss in 30s/1/2/5 min) — `onAutoDismissChange()` sets `autoDismissMs` (**default 60 s / "Dismiss in 1 min"**; 0 = stays open); `startOverheadCountdown()`/`clearOverheadCountdown()` show a live "Dismiss in M:SS" next to the button and close it at 0.
- **Circling**: `recordHistory()` calls `turnInWindow(points, now)` once per poll: the signed turn summed over `CIRCLE_WINDOW_MS` (10 min), from each fix's heading (`hdg`) or else the track through three fixes (`bearingBetween()`), stopping at a gap over `CIRCLE_MAX_GAP_MS`. `isCircling(f)` = airborne, at least `CIRCLE_MIN_POINTS` (6) fixes and `turnDeg >= 360`. It adds a `.badge-circle` (amber, never red) through `alertBadgesHtml()`, which cards, table rows, popups, the hero and `flightDetailHtml()` (overhead alert, wall) all include, and a `circling` reason in `alertReasons()`, so the alert fires once per plane through the normal special-alert path. Holding patterns count too. The demo moves planes in straight lines, so it never shows circling.
- **Credits badge**: `renderConfigStatus()` reads `rate.budget`: the badge shows credits then time, `358 free · 3986 key · ≈36 h left` (`key —` until the account is first used today; time via `fmtHoursLeft()`; `low` under 1 h, `empty` at 0), the burn rate in the title, an "At this rate" line in ⚙. Falls back to the raw credits before any budget exists. `maybeSuggestAccount(cfg)` shows a one-time amber `warn` `#notice` (id `low-credits`) per page load when keyless with under 1 h left; it may replace the `alerts-offer` notice but never a stale or error one. `showNotice(kind, html, id)`: `stale`/`error` clear on the next fresh load, `info`/`warn` stay until dismissed.
- **Special alerts**: `checkSpecialAlerts()` runs after `checkNewFlights()` in both `loadFlights` branches and reads `latestFlights`, so display filters can never hide an alert. `alertReasons(f)` combines `ALERT_SQUAWKS` (7500/7600/7700), the watchlist and circling (`ALERT_ICONS` maps each kind to its toast icon). Each key (icao24 + reason) fires once: `alertLastSeen` re-arms it only after `ALERT_REARM_MS` (30 min) away, and `dismissedAlerts` keeps a closed one hidden. Output is `#alert-toast` (`renderAlertToast()`), `alertTone()`, `sendNotification()` (so Notify "Off" silences notifications but not the banner) and `alertBadgesHtml(f)` on cards and popups; `isEmergency(f)` adds a red halo to the map marker. **Watchlist**: textarea in ⚙, `parseWatchlist()` / `matchesWatchEntry()`, stored in `ofw:watchlist` by `onWatchlistChange()`, restored by `initWatchlist()`; callsign entries match as prefixes. `site/snapshot.json` has one sample `7700` flight to show this in the demo; ⚙ is hidden there, so the demo has no watchlist.
- **Sound**: `beep()` / `alertTone()` (both via `playTone()`) / `toggleSound()` / `checkNewFlights()` — WebAudio ping when an icao24 is newly **airborne** (`knownAirborne`; parked planes never ping, a take-off does; **on by default**, stored in `ofw:sound`; first ping needs a user gesture).
- **Browser notifications**: `notifyMode` ('off'|'new'|'overhead'|'both', **default 'off'**, stored in `ofw:notify`). `initNotify()` never prompts on load; it restores the saved mode only when permission is already *granted*. `maybeOfferAlerts()` shows a one-time **Get alerts** `#notice` after the first fresh load (permission `default`, secure context, `ofw:alertsAsked` unset); `answerAlertsOffer()` calls `onNotifyChange('both')` from that click. `onNotifyChange()` requests permission, `sendNotification()` fires; hooked into `checkNewFlights` (mode 'new'/'both') and `checkOverhead` (mode 'overhead'/'both'). Delivery can fail at three layers — insecure origin, browser permission, or the OS silently dropping a notification the browser accepted — so `notifyBlockReason()` names the blocking layer and `setNotifyWarn()` surfaces it as a ⚠ in the header, with the full text beside the dropdown in ⚙. `sendNotification()` also watches `onshow`/`onerror`: if the OS never acknowledges the first notification within 4s, the ⚠ points at System Settings → Notifications.
- **Wall mode** features flights ranked by `overheadScore()` (ground last), not raw distance. `toggleWall(on, fromButton)` adds `body.wall-mode` (not `wall` — that would match the `.wall` panel's own `display:none` rule) to show `#wall`; the 🖥 button also requests fullscreen, `?wall=1` (read in `start()`) only switches the layout. `renderWall(advance)` (called from `refreshUI()` while active, and every `WALL_CYCLE_MS` with `advance`) features one of the `WALL_FEATURED` best-ranked flights with `planeSvg(f, 'wall')` + `flightDetailHtml()`, crossfading only when the aircraft changes; `renderWallTicker()` rebuilds the seamless marquee only when the set changes; `tickWallClock()` runs the clock; `requestWakeLock()` keeps the screen on (re-acquired on `visibilitychange`). Esc exits. In wall mode `checkOverhead()` never opens the overlay or touches its state, and ignores `overheadDismissed` (that is overlay-only): it tracks `wallOverheadIcao` (reset by `toggleWall()`; leaving wall mode marks that plane `overheadDismissed` so the overlay doesn't pop up for it), sets `wallIcao` to the overhead plane and calls `renderWall()`, which labels it "Overhead now" and holds it (no cycling) while it is within `OVERHEAD_KM`. With no location the empty state's **Search for a place** calls `wallFindLocation()`, which leaves wall mode, shows the location prompt and sets `wallAfterLocation` so `setLocation()` returns to the wall (it reads the flag first and skips `restoreSavedView()`); `setView()` and `toggleWall()` clear it. `notifyOverhead(f)` sends one notification per overhead plane (`notifiedOverheadIcao`) whether the wall or the overlay shows it.
- **Update notice**: `checkForUpdate()` (from `start()`, then every `UPDATE_RECHECK_MS` = 24 h so long-running/wall-mode pages still see new releases) reads `/api/version`, fills `#app-version` in the ⚙ modal and shows `#update-toast` unless that version is stored in `ofw:dismissedVersion` (`dismissUpdate()`).
- **OpenSky settings**: ⚙ modal (`openSettings`/`saveConfig`/`clearConfig`/`loadConfig`/`renderConfigStatus`) talks to `/api/config` to set/clear credentials live. The header badge shows both buckets (e.g. `387 free · 3986 key`), updated each poll.
- **Filter/sort**: `getVisibleFlights()`, `onSortChange()`, `onHideGround()`. Hide ground persists to `ofw:hideGround` via `lsSet()` and is restored by `initHideGround()` from `start()`; no opt-in, since it is a display preference rather than personal data.
- **Flags**: `flagEmoji(iso2)` from `country_iso`.
- **Airline logo**: `logoUrl(iata)` → `images.kiwi.com/airlines/64/{IATA}.png` (from `airline_iata`), shown on cards/hero/popup with `onerror` hide.
- **Climb/descent + squawk**: `vrateHtml()` (▲/▼ from `vertical_rate`); `squawk` shown when present.
- **Great-circle arcs**: `greatCircle(a, b)` used by `drawRoute()` on the map.
- **Progress/ETA**: `renderProgress()` bar (travelled/remaining/`progress_pct`), `fmtDuration()`/`etaClock()` for `eta_min`.

## Known Limitations

- **OpenSky rate limit** — anonymous is very low; the 30 s `_cache` and debounced radius help. `429` raises `OpenSkyRateLimit`; the API serves stale cache if available, else returns a friendly 429. Add OpenSky OAuth creds for a higher limit.
- **hexdb.io / adsbdb.com** are community-run — may be slow or return nothing; UI falls back to ICAO code / "Route unavailable".
- **On-ground aircraft** are included (Hide-ground toggle filters them client-side), except those with no callsign, which are often ground vehicles. Airborne aircraft with no callsign are kept and named by `displayId(f)` (callsign → registration → ICAO hex).

## Approach for Changes

1. Read the relevant file(s) before editing.
2. Preserve the zero-cost constraint in all suggestions.
3. Keep the cache mechanisms intact when modifying `fetch_flights()` or `get_route()`.
4. For frontend changes, keep everything in `index.html` — no build step, no npm (Leaflet is loaded from CDN). The exception is large data tables such as `templates/aircraft_names.js`, `aircraft_types.js` and `airline_colors.js`, which are included into the page. A new included table must also be added to `INCLUDES` in `site/build.py`.
5. Test by running `uv run python app.py` and hitting `/api/flights?lat=..&lon=..&radius=..`.
6. **Update `CHANGELOG.md`** for any user-facing change — add an entry under `## [Unreleased]` (create the section if it's missing), using the [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) categories (Added/Changed/Fixed/Removed/Security). When releasing, `[Unreleased]` gets renamed to the new version + date (see [Release Process](#release-process); the release workflow copies that section into the GitHub Release notes).

## Docker

- `Dockerfile` — multi-stage build (`python:3.12-slim`): a `builder` stage uses `uv sync --extra server` to install deps (incl. gunicorn) into `.venv`, then a `runtime` stage copies just `.venv` + `app.py` + `pyproject.toml` (for `APP_VERSION`) + `templates/` and runs as a non-root user.
- The container's `CMD` runs **gunicorn** (`gunicorn --bind 0.0.0.0:${PORT} ... app:app`), importing the Flask `app` object directly — it never executes the `if __name__ == "__main__":` block, so local dev (`uv run python app.py`, Flask's own dev server) is completely separate and unaffected by Docker changes.
- `PORT` env var controls the bind port (default `5050`) — for hosts that inject their own port.
- `.github/workflows/docker-publish.yml` builds and pushes multi-arch (`linux/amd64`+`linux/arm64`) images to Docker Hub (`dilshanonline/openflightwall`) on `v*.*.*` git tags only — pushing to `main` does **not** trigger a build. Its first step fails the run if the tag differs from `pyproject.toml`'s version; a second `release` job (after the image is pushed, `contents: write` scoped to that job) creates the GitHub Release with that version's `CHANGELOG.md` section as notes (`--prerelease` for tags containing `-`).
- **Releasing**: see [Release Process](#release-process).
- `OFW_DATA_DIR=/data` in the image: `/data` is owned by the `app` user and declared as a volume, because `/app` is not writable at runtime. `_save_creds()` returns whether the write worked, and `POST /api/config` reports it as `persisted`.
- Local test build: `docker buildx build --load -t openflightwall:test .` then `docker run -p 5050:5050 openflightwall:test`.
- If you add a new Python dependency needed at runtime, add it to `dependencies` (or the `server` extra in `[project.optional-dependencies]` if Docker-only) in `pyproject.toml`, then run `uv lock` to update `uv.lock` — the Docker build uses `uv sync --frozen`, so a stale lockfile will fail the build.
- **Cloud hosting caveat**: OpenSky blocks connections from some cloud/datacenter IP ranges (a timeout, not a `429`; credentials don't help), which surfaces as a `500` from `/api/flights` — an upstream restriction, already caught and reported cleanly by the `except Exception` handler around `fetch_flights()` in `app.py`. Don't "fix" this by suppressing the error; a real fix would need a fallback data source. The public demo is the GitHub Pages replay demo (see below), not a hosted server.

## Release Process

Releases follow [Semantic Versioning](https://semver.org/): **patch** (`1.2.1`) for fixes, **minor** (`1.3.0`) for new features, **major** (`2.0.0`) for breaking changes. `pyproject.toml`'s `version` is the single source of truth: the in-app update alert compares against it, and the workflow refuses a tag that doesn't match it.

**One-time setup:**
- Docker Hub secrets `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN` in the repo's Actions secrets (in place; earlier releases were published with them).
- Settings → Pages → Source: **GitHub Actions**, needed before the website workflow can deploy (added in 1.2.0, so do this once before the first release that includes it).

**Steps** (on a feature branch, e.g. `rewamp-v1.2`):
1. **Finish the work.** Every user-facing change has an entry under `## [Unreleased]` in `CHANGELOG.md`; README/AGENTS.md are up to date; screenshots retaken if the UI changed.
2. **Check it runs.** `uv run python app.py` → load the dashboard and `curl 'localhost:5050/api/flights?lat=51.47&lon=-0.45&radius=10'`; `python3 site/build.py` succeeds; optionally `docker buildx build --load -t openflightwall:test .`.
3. **Bump the version.** Set `version = "X.Y.Z"` in `pyproject.toml`, then run `uv lock` so `uv.lock` records the same version (the Docker build installs with `uv sync --frozen`).
4. **Date the changelog.** Rename `## [Unreleased]` to `## [X.Y.Z] - YYYY-MM-DD` and add a fresh empty `## [Unreleased]` above it. The release workflow copies the `[X.Y.Z]` section into the GitHub Release notes, so write it for users.
5. **Commit and open a PR.** e.g. `git commit -am "Release X.Y.Z"`, push the branch, open a PR to `main`, merge it.
6. **Tag the merged commit on `main`** (not the feature branch):
   ```bash
   git checkout main && git pull
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```
   Pushing to `main` alone builds nothing; the tag is what releases.
7. **Watch the workflows** (Actions tab):
   - *Docker Publish* → version check → multi-arch image to Docker Hub (`X.Y.Z`, `X.Y`, `X`, `latest`) → **`release` job creates the GitHub Release** (tags containing `-`, e.g. `v2.0.0-beta.1`, become pre-releases).
   - *GitHub Pages* redeploys the website/demo if `site/`, `templates/` or `docs/screenshots/` changed in the merge.
8. **Verify.** The release appears at github.com/dilshanonline/OpenFlightWall/releases with the right notes; `docker pull dilshanonline/openflightwall:X.Y.Z` works; the website's version badge shows `vX.Y.Z`.

**If something goes wrong:**
- *Tag/version mismatch*: the workflow fails before building. Delete the tag (`git tag -d vX.Y.Z && git push origin :refs/tags/vX.Y.Z`), fix `pyproject.toml` on `main`, and tag again.
- *Docker build fails*: no release is created (the `release` job only runs after a successful push), so users are never told about a version without an image. Fix on `main`, delete and re-push the tag.
- Never re-use a version number that has already been published to Docker Hub or announced as a release; bump to the next patch instead.

Running apps notice the new release within about a day (server cache 6 h, browser re-check daily); see README → Update notifications.

## GitHub Pages (website + replay demo)

- Live at `https://dilshanonline.github.io/OpenFlightWall/` (landing page) and `/demo/` (replay demo). Pages can't run Flask, and OpenSky only sends CORS headers for its own origin, so the demo **replays a recorded snapshot** instead of fetching live data.
- `site/index.html` — hand-written landing page (no framework). `site/demo.js` — replay engine + demo banner; sets `window.OFW_DEMO = {center, pollMs, flights(loc, radiusKm)}`, advancing airborne planes along their heading (6-minute loop) and recomputing distance/bearing. `site/snapshot.json` — the recording.
- `site/build.py` (stdlib) writes `_site/` (git-ignored): copies the landing page and `docs/screenshots/`, and renders `templates/index.html` into `_site/demo/index.html` by replacing `{{ default_radius }}`, inlining every `{% include "x.js" %}` listed in `INCLUDES` (`aircraft_names.js`, `aircraft_types.js`, `airline_colors.js`) and injecting the snapshot JSON + `demo.js` before the main `<script>`. It **fails loudly** if those anchors change. Preview with `python3 site/build.py --serve` (http://localhost:8000/); opening `site/index.html` directly shows no images and no demo, because those only exist in `_site/`.
- **Demo hooks in `templates/index.html`** — `const DEMO = window.OFW_DEMO || null`; `POLL_MS` uses `DEMO.pollMs`; `start()` calls `startDemo()` (adds `body.demo`, sound/notifications off, no config/update/saved-location calls, `setLocation(DEMO.center…)`); `loadFlights()` takes `DEMO.flights(...)` instead of `/api/flights`. `body.demo` hides ⚙ (so Notify, Overhead alert, Save location, units and the watchlist too) and the credits badge. When editing `start()`/`loadFlights()`, keep these branches working and rebuild the site to check the demo.
- **Screenshots** in `docs/screenshots/` are taken from the demo page so they only show sample routes. `notification.png` (a real macOS notification) and the article covers predate this.
- Refresh the recording: run the dev server, then `python3 site/capture_snapshot.py [--lat --lon --radius --label]` (keeps airborne flights only and strips routes and flight numbers). Add hand-written sample callsigns and routes afterwards, with airport details not taken from adsbdb, and keep the demo banner's "samples" wording. See Hard Constraints.
- `.github/workflows/pages.yml` builds and deploys on pushes to `main` touching `site/**`, `templates/**` or `docs/screenshots/**` (plus manual dispatch). Requires Settings → Pages → Source: **GitHub Actions** (one-time).

## Running / Testing

```bash
uv sync
uv run python app.py                                        # starts on port 5050
curl 'localhost:5050/api/flights?lat=51.47&lon=-0.45&radius=6'   # verify JSON array
uv run python -m unittest discover tests                    # server tests (stdlib, no extra deps)
```

## External API URLs

| Service | URL Pattern |
|---|---|
| OpenSky states | `https://opensky-network.org/api/states/all?lamin=…&lamax=…&lomin=…&lomax=…` |
| hexdb.io aircraft | `https://hexdb.io/api/v1/aircraft/{icao24}` |
| adsbdb.com route | `https://api.adsbdb.com/v0/callsign/{callsign}` |
| GitHub latest release | `https://api.github.com/repos/dilshanonline/OpenFlightWall/releases/latest` (fallback `/tags`) |
