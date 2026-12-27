# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.4.0] - 2026-12-27

### Added
- **Alerts follow filters** (optional). Tick the new box in the Filters panel and the overhead alert, the new-flight ping and their notifications skip planes your filters hide. For example, set an altitude range of 2,500 to 4,500 ft to be alerted only to low traffic. It is off by default, and emergency, watchlist and circling alerts always fire. ([#21](https://github.com/dilshanonline/OpenFlightWall/issues/21))

### Fixed
- The emergency and watchlist banner no longer covers the open Filters panel, or the ☰ menu on narrow screens. The panel now draws over the banner until it is closed.

## [1.3.0] - 2026-12-07

### Added
- **Redrawn aircraft.** Every plane in the overhead alert, the flight banner and wall mode is now drawn for its actual type, for about 250 types. That means the right engines (two, three or four, under the wing, on the tail or on the rear fuselage), T-tails, winglets and sharklets, the 747's hump, the A380's double deck and the Beluga's bulge. Turboprops, light aircraft, helicopters, military transports and fighters each get their own shapes. Planes are lit and shaded, with blinking beacons, landing gear down on approach, the nose up when climbing, contrails at cruise height, and windows left off on freighters.
- **Airline colours.** About 70 airlines get their own fin colour and cheatline, with a sharper logo in a badge on the tail. Sub-brands such as BA Shuttle, Lufthansa CityLine and KLM Cityhopper use their parent's colours. Others get a neutral house livery.
- **A sky that follows the sun.** The overhead alert and wall mode change from day to golden hour, twilight and a starry night, based on the sun at your location. It's worked out in your browser. At night the plane is dimmed to match.
- **New map icons.** The map shows a top-down silhouette per aircraft family (airliner, wide-body, jumbo, regional jet, business jet, turboprop, light aircraft, helicopter) instead of one ✈ symbol. Big jets are drawn bigger. Parked aircraft are drawn smaller and fainter so a busy airport doesn't turn into one blob, and ground vehicles show as a small dot.
- **Place search.** The location prompt now has a search box: type a town, city or airport, or paste coordinates like `51.47, -0.45`. It appears straight away, next to the browser's location request, so ignoring that request no longer leaves the page waiting. Search uses Open-Meteo's free service from your browser, and only what you type is sent.
- **A banner when data is old or missing.** If OpenSky stops answering or its limit runs out, a banner at the top of the page says when the flights shown are from and when the app will retry, and the status dot turns amber. After 5 minutes the flights are dimmed, so a wall screen never looks live when it isn't. Errors now show the reason at every screen width, and a first load that fails explains why instead of leaving the page blank.
- **Your choices are remembered.** Sound, browser notifications, overhead alert timing, sort and the current view now survive a reload.
- **Circling alert.** A plane that turns through a full circle within 10 minutes gets a **⟲ Circling** badge on its card, table row and map popup, and one alert (banner, sound, and a notification if they are on), so you can see why that helicopter keeps going round. It is worked out from the positions the page has already seen, with no extra data.
- **Credits shown as time left.** The OpenSky badge in the header now adds how long your credits last at the current refresh rate, measured across every open page, for example "358 free · ≈3 h left". Hover over it for the rate. ⚙ Settings shows the full breakdown, and when you have no account and less than an hour is left, a banner suggests the free OpenSky account.
- **Open it from another device.** Start `python app.py` with `OFW_HOST=0.0.0.0` to use it from a TV, Raspberry Pi or phone on your network. `PORT` now works outside Docker too.

### Changed
- **Wall mode keeps the clock in view.** A plane passing overhead is now featured on the wall itself ("Overhead now") instead of covering it with the full-screen alert, and it stays featured until it has passed. Opening wall mode on a new screen with no location now offers a place search, then returns to the wall.
- **Notifications are off until you turn them on.** The app no longer asks for notification permission as the page loads. After the first flights appear, a one-time **Get alerts** button asks instead.
- **The sound ping is only for planes in the air.** Parked and taxiing aircraft no longer ping; a plane taking off does.
- **Wall mode features planes in the air** before parked ones, ranked like the flight banner.
- **Background tabs pause** to save OpenSky credits, unless wall mode or notifications are on. They catch up as soon as you return.

### Security
- OpenSky credentials can now only be changed or cleared from the machine running OpenFlightWall (opened as `http://localhost:5050`), so other devices on your network can't replace them, even through a reverse proxy, and a malicious website can't reach them through DNS rebinding either. Set `OFW_REMOTE_CONFIG=1` to allow it from anywhere.
- The server now rejects impossible coordinates and limits the radius to 250 km.
- Requests to hexdb.io, adsbdb.com and OpenSky now identify OpenFlightWall in their User-Agent.

### Fixed
- After a change of location, planes from the old area could stay on screen for one refresh and trigger alerts there, and every plane in the new area pinged as new at once. Both are fixed.
- If the server stops answering, the page now gives up on that refresh after 90 seconds and tries again, instead of freezing.
- A large, busy area no longer takes minutes to load from scratch: after 20 seconds the server sends the planes it has, and their routes and types fill in on the next refresh. Changing location or radius also stops waiting for the old area's answer.
- Changing the radius during an OpenSky rate limit no longer empties the screen.
- Some aircraft were drawn as the wrong kind of plane: the A319neo, BAe 146 and Antonov An-124 and An-148 as helicopters, the C-130 Hercules as a light aircraft, and many business jets, turboprops and military types as airliners. Filters that hide a group (such as Helicopters) now treat them correctly too.
- AJet flights (callsigns starting `TKJ`) showed as "Tarkim Havacilik" with no logo, because adsbdb.com's airline list predates AJet. They now show as AJet with its logo. Other out-of-date airline names can be corrected the same way.
- Aircraft near the ground no longer show negative altitudes such as −600 ft. Barometric altitude can read below zero when air pressure is low, so it is now shown as 0.
- The ⚙ Settings panel said OpenSky credentials never leave your machine. It now says they are stored on the machine running the app and only sent to OpenSky.

## [1.2.4] - 2026-11-05

### Added
- **Full aircraft names.** Cards, the table, map popups, the flight banner, the overhead alert and wall mode now show names like Airbus A321neo and Boeing 747-8 instead of `A21N` and `B748`, for about 250 common types. Other types still show their code. Hover over a name on a card, popup or table row to see its code. Search finds both, and watchlist entries like `type:A388` still use the code.

## [1.2.3] - 2026-11-05

### Added
- **Emergency alerts.** A plane in your radius squawking 7500 (hijack), 7600 (radio failure) or 7700 (emergency) now triggers a banner, a distinct two-tone sound and a browser notification, with a red badge on its card and map marker. Each alert fires once per aircraft and stays listed until the plane leaves or you dismiss it.
- **Table view**, next to Cards and Map: every flight in one sortable table. Click a column to sort, or a flight to open it on the map.
- **Search** across callsign, flight number, registration, type, airline, airport and squawk, always available in the header. It narrows the cards, table and map, but never wall mode or alerts.
- **Filters** for aircraft category, altitude and airline, behind a Filters button. They are remembered, and also apply to wall mode and the flight banner. Alerts still fire for planes they hide.
- **Flight phase** labels: climbing, cruising, level, descending, on approach, on ground.
- **Units** in ⚙ Settings: aviation (ft, kts), metric (m, km/h) or mixed (ft, km/h), plus kilometres, miles or nautical miles.
- **Altitude colours on the map:** planes and trails run from pale blue (low) to deep blue (high), with a legend. Red now only ever means an emergency, and planes on the ground are grey.
- **Callsign labels on the map**, switched on with the **Aa** button.
- **Keep centred:** a popup button that keeps the map on one plane while it stays in your radius. Dragging the map, Esc or ✕ stops it.
- **Altitude chart** in map popups, showing how a plane's altitude has changed while you've been watching.
- **Keyboard shortcuts:** `/` search, `V` next view, `L` labels, `C` keep centred. They are listed in ⚙ Settings.
- **Watchlist** in ⚙ Settings: get the same alert for a callsign, registration, aircraft type or airline, for example `type:A388` or `airline:EK`. It is stored only in your browser.

### Fixed
- Squawk codes now appear. The server was dropping them, so they never showed on cards or in the overhead alert.
- Airborne aircraft that send no callsign are no longer hidden. They appear under their registration or ICAO code.
- Aircraft type lookups are now cached, so each refresh makes far fewer calls to hexdb.io and is less affected when it is slow.
- **Docker:** credentials saved in ⚙ Settings now reach every request and are written to `/data`. The image used to run two separate server processes, so a saved or cleared credential could apply to only one of them. Mount a volume at `/data` to keep credentials when the container is replaced. If they can't be saved, ⚙ Settings now says so instead of reporting success.
- Routes that can't be right, such as a plane far off the line between its listed airports, now show **Route unverified**, with no progress bar, ETA or map line.
- Positions OpenSky hasn't updated for over 5 minutes are ignored, and the map's smooth motion allows for how old each position is.
- Long-running servers no longer keep old cached lookups forever.
- Planes still climbing with a long way to go no longer show absurd arrival estimates such as "59h". The estimate appears once the plane is near cruising speed or close to landing, and long estimates no longer crowd the text under the progress bar.
- On phones the header no longer wraps onto a third row; OpenSky credits show in ⚙ Settings there.
- **Docker:** `docker stop` now shuts the server down straight away.

### Changed
- Map trails now build up in every view, and survive switching views or searching, instead of starting again each time.
- The banner above the cards now features the **most overhead** plane rather than simply the closest, favouring planes that are low and heading towards you. Sort has a matching "Most overhead" option.
- **Notify, Overhead alert and Save location moved to ⚙ Settings**, which keeps the header on one line. A ⚠ still appears in the header if notifications are blocked. Search stays visible on every screen size. Below 1470 px the status text hides, leaving the status dot and its tooltip.
- The first load of an area is faster, because aircraft are looked up in parallel (up to 4 at a time). Several open tabs now share one data fetch.
- `python app.py` no longer starts Flask's debugger or auto-reload. Set `FLASK_DEBUG=1` to turn them on for development.
- Aircraft photos now credit airport-data.com, and the page has a favicon and a description.
- The replay demo keeps its recorded aircraft positions but now uses sample callsigns and routes. The real app still shows live routes.

## [1.2.2] - 2026-10-26

### Added
- Wall mode shows the OpenFlightWall name in the bottom-right corner, at the end of the flight ticker.

## [1.2.1] - 2026-10-21

### Removed
- The Render-hosted "Live demo" and the README's **Deploy to Render** section. OpenSky blocks Render's datacenter IPs, so that demo often failed to load flights; the [GitHub Pages replay demo](https://dilshanonline.github.io/OpenFlightWall/demo/) replaces it. The underlying caveat (OpenSky blocks some cloud IPs) is kept as a general **Hosting in the cloud** note.

### Fixed
- Plane icons on the map pointed 90° away from their real direction (for example, westbound planes faced north), because the ✈ symbol faces east before it is rotated. They now point the way each plane is flying.

## [1.2.0] - 2026-10-20

### Added
- **Project website on GitHub Pages** (`https://dilshanonline.github.io/OpenFlightWall/`) with a **replay demo** that runs the real dashboard in the browser on a recorded snapshot of real flights near London, with no server. Planes keep flying along their headings, and the demo banner can trigger the overhead alert or wall mode. It is built by `site/build.py` (Python stdlib only) and deployed by a new GitHub Pages workflow. The dashboard gained a small `window.OFW_DEMO` hook that is inactive in the normal app.
- **Wall mode** — a full-screen display for a TV, Raspberry Pi or spare monitor: a big clock and date, the nearest flights shown in turn (every 12 s) with large aircraft art, route and live stats, and a scrolling ticker of every other flight. It keeps the screen awake where the browser supports it, and the overhead alert still appears on top. Open it with the new 🖥 header button (which also goes full screen) or by loading `/?wall=1`; leave with Esc or ✕.
- **New-version alert.** The app now checks GitHub for a newer release (on load and then daily while the page stays open, so wall-mode screens hear about it too; the server caches GitHub's answer for 6 hours) and shows a small dismissible notice with a "What's new" link and the update command; dismissing it hides it until the next release. `uv run python app.py` also prints a one-line notice at startup, and the ⚙ settings panel shows the running version. Set `OFW_UPDATE_CHECK=0` to never contact GitHub. New `GET /api/version` endpoint.
- **Plane trails and smooth motion on the map.** Each plane leaves a short trail through its recent positions, and between the 30-second updates planes glide along their heading at their ground speed instead of jumping. Turned off when the OS asks for reduced motion.
- **Dark map** by default, matching the rest of the UI, with a layer button to switch back to the standard OpenStreetMap style (the choice is remembered). It recolours the same free OSM tiles in the browser, so no new map service or API key is involved.

### Changed
- Redesigned the full-screen **Overhead now** alert. Instead of a bobbing emoji and a line of grey text, it now shows a vector drawing of an airliner with the airline's logo painted on the tail fin (or the airline's ICAO code if no logo is available), the airline name and registration on the fuselage, and the nose pointing in the plane's direction of travel. Below it are the full route with cities and flags, the progress bar and ETA, and live tiles for altitude (with climb/descent), speed, distance, heading and squawk. Clouds drift in the background; motion is turned off when the OS asks for reduced motion.
- The **Closest flight** banner above the cards now shows the same vector aircraft with the airline logo on its tail, alongside the route, progress bar and ETA, registration, and a climb/descent arrow on the altitude.
- The vector aircraft art now **matches the aircraft type**: four-engine jumbos (with the 747's upper deck), longer wide-bodies, narrow-bodies, rear-engine regional jets, business jets, turboprops with spinning propellers, light aircraft (registration on the fin) and helicopters.
- The full-screen overhead alert now **dismisses itself after 1 minute** by default (it used to stay open until clicked). Choose **Stays open** from the header's "Overhead alert" dropdown to keep the old behaviour.
- **Works on phones.** Below about 1320 px wide, the header controls fold into a ☰ panel instead of overflowing the screen (the page used to be more than twice as wide as a phone screen); on very narrow screens the page margins shrink.
- Map popups **stay open** across the 30-second refresh. Plane markers used to be thrown away and recreated on every poll, which closed any popup you had open.
- Releases are now published as **GitHub Releases** automatically: pushing a `vX.Y.Z` tag builds and pushes the Docker image, then creates the release with that version's changelog notes. The workflow also refuses a tag that does not match the version in `pyproject.toml`.

### Fixed
- Airline names were never shown: the frontend expected an `airline_name` field that the backend never sent, so cards and the hero showed the ICAO code (e.g. "BAW") instead of "British Airways", and sorting by airline sorted by callsign. `/api/flights` now includes the airline name from adsbdb.com.

## [1.1.1] - 2026-09-22

### Fixed
- Plane icons on the map are now bigger and grow as you zoom in, instead of staying a fixed pixel size. Previously the icon stayed pinned at 20×20px at every zoom level, so relative to the map it looked like it was shrinking the more you zoomed in.

## [1.1.0] - 2026-09-22

### Added
- The **Hide ground** toggle is now remembered across reloads, so it no longer resets to off on every visit.
- **Save location** checkbox in the header. A manually entered lat/lon (or a spot picked on the map) was forgotten on every reload, so it had to be typed in again each time. Tick the box and the location is remembered in this browser and reused on the next visit instead of re-running geolocation; untick it and the stored coordinates are deleted. Off by default, so nothing is stored unless asked for. The coordinates stay in `localStorage` and are never sent to the server. Where the browser blocks site data the checkbox is disabled and explains why.

### Fixed
- Location detection over plain `http://` reported "Location permission denied" even though no permission prompt was ever shown. Geolocation is a secure-context-only API, so over plain `http://` the browser rejects the request instantly with `PERMISSION_DENIED` — the app relayed that raw error code and sent users looking for a dialog that could not appear. `requestLocation()` now checks `window.isSecureContext` first (matching the existing notification diagnostics) and names the real blocker.

## [1.0.2] - 2026-08-22

### Fixed
- Browser notifications could silently never fire while the header dropdown still read "Both". `initNotify()` only fell back to `off` on an explicit `denied`, so when Chrome answered with its quiet permission prompt — leaving the permission at `default` — the app stayed in `both` mode and every notification was dropped with no indication.
- `sendNotification()` swallowed every failure (an empty `catch`, plus a bare return when permission was not granted), so nothing surfaced when a notification could not be delivered.

### Added
- Notification delivery diagnostics: a ⚠ marker beside the **Notify** dropdown names whichever layer is blocking — insecure origin, browser permission, or the OS. `sendNotification()` watches `onshow`/`onerror` and, if the OS never acknowledges the first notification within 4s, points at System Settings → Notifications. This catches the case where the browser reports success but macOS silently drops the banner.
- README troubleshooting section for notifications that never appear.

## [1.0.1] - 2026-08-21

### Changed
- Default port moved from `5000` to `5050` (local dev and Docker/`PORT` default alike) — macOS's AirPlay Receiver squats on port 5000, which was intermittently hijacking the app's port after every dev-server reload.

## [1.0.0] - 2026-08-21

### Added
- Docker image (`Dockerfile`, multi-stage, `python:3.12-slim`) running behind gunicorn, with a `server` optional dependency group for the production WSGI server.
- GitHub Actions workflow (`.github/workflows/docker-publish.yml`) that builds and pushes multi-arch (`linux/amd64` + `linux/arm64`) images to Docker Hub on `v*.*.*` tags, with semantic version tags (`1.2.0`/`1.2`/`1`/`latest`) and GitHub Actions layer caching.
- `README.md` **Docker** and **Deploy to Render** sections.
- This changelog.

## [0.1.0] - Initial extraction

### Added
- Project extracted from a `web/` folder inside a fork of [TheFlightWall_OSS](https://github.com/AxisNimble/TheFlightWall_OSS) into this standalone repository, renamed to OpenFlightWall.
