"""Server tests. Stdlib only: python -m unittest discover tests"""
import os
import time
import unittest
from unittest import mock

os.environ["OFW_UPDATE_CHECK"] = "0"

import requests  # noqa: E402

import app as ofw  # noqa: E402


class FlightsEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = ofw.app.test_client()
        ofw._cache.clear()
        ofw._opensky_rate["retry_at"] = 0.0

    def get(self, qs):
        return self.client.get(f"/api/flights?{qs}")

    def test_missing_location(self):
        self.assertEqual(self.get("lat=1").status_code, 400)

    def test_bad_values(self):
        for qs in ("lat=95&lon=0", "lat=0&lon=181", "lat=nan&lon=0",
                   "lat=0&lon=inf", "lat=0&lon=0&radius=nan", "lat=x&lon=0"):
            with self.subTest(qs=qs):
                self.assertEqual(self.get(qs).status_code, 400)

    def test_radius_clamped(self):
        with mock.patch.object(ofw, "fetch_flights", return_value=[]) as ff:
            self.assertEqual(self.get("lat=51.47&lon=-0.45&radius=9999").status_code, 200)
            self.assertEqual(ff.call_args.args[2], ofw.MAX_RADIUS_KM)
            ofw._cache.clear()
            self.get("lat=51.47&lon=-0.45&radius=-5")
            self.assertEqual(ff.call_args.args[2], 1.0)

    def test_fresh_has_age_header(self):
        with mock.patch.object(ofw, "fetch_flights", return_value=[{"icao24": "a"}]):
            r = self.get("lat=51.47&lon=-0.45&radius=10")
        self.assertEqual(r.headers["X-OFW-Data-Age"], "0")
        self.assertNotIn("X-OFW-Stale", r.headers)

    def _prime_old_cache(self, age):
        key = (51.47, -0.45, 10.0)
        ofw._cache[key] = {"data": [{"icao24": "old"}], "ts": time.time() - age}

    def test_stale_on_rate_limit(self):
        self._prime_old_cache(120)
        ofw._opensky_rate["retry_at"] = time.time() + 300
        with mock.patch.object(ofw, "fetch_flights", side_effect=ofw.OpenSkyRateLimit("x")):
            r = self.get("lat=51.47&lon=-0.45&radius=10")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), [{"icao24": "old"}])
        self.assertEqual(r.headers["X-OFW-Stale"], "rate_limit")
        self.assertGreaterEqual(int(r.headers["X-OFW-Data-Age"]), 119)
        self.assertGreater(int(r.headers["X-OFW-Retry-After"]), 250)

    def test_stale_on_error(self):
        self._prime_old_cache(60)
        with mock.patch.object(ofw, "fetch_flights", side_effect=RuntimeError("boom")):
            r = self.get("lat=51.47&lon=-0.45&radius=10")
        self.assertEqual(r.headers["X-OFW-Stale"], "error")

    def test_rate_limit_without_cache(self):
        with mock.patch.object(ofw, "fetch_flights", side_effect=ofw.OpenSkyRateLimit("limit")):
            r = self.get("lat=51.47&lon=-0.45&radius=10")
        self.assertEqual(r.status_code, 429)
        self.assertTrue(r.get_json()["rate_limited"])

    def test_friendly_errors(self):
        cases = [(requests.Timeout(), "didn't answer"),
                 (requests.ConnectionError(), "internet connection"),
                 (RuntimeError("secret detail"), "server log")]
        for exc, text in cases:
            ofw._cache.clear()
            with mock.patch.object(ofw, "fetch_flights", side_effect=exc):
                r = self.get("lat=51.47&lon=-0.45&radius=10")
            self.assertEqual(r.status_code, 500)
            self.assertIn(text, r.get_json()["error"])
            self.assertNotIn("secret detail", r.get_json()["error"])


class ConfigGuardTests(unittest.TestCase):
    def setUp(self):
        self.client = ofw.app.test_client()
        os.environ.pop("OFW_REMOTE_CONFIG", None)

    def delete(self, remote="192.168.1.20", host="localhost:5050", origin=None):
        headers = {"Host": host}
        if origin:
            headers["Origin"] = origin
        with mock.patch.object(ofw, "_clear_creds", return_value=True):
            return self.client.delete("/api/config", headers=headers,
                                      environ_base={"REMOTE_ADDR": remote})

    def test_loopback_allowed(self):
        self.assertEqual(self.delete(remote="127.0.0.1", host="localhost:5050").status_code, 200)

    def test_dns_rebinding_blocked(self):
        # A hostile site resolving its own name to 127.0.0.1: loopback client, foreign Host.
        self.assertEqual(self.delete(remote="127.0.0.1", host="evil.example:5050",
                                     origin="http://evil.example:5050").status_code, 403)

    def test_loopback_with_lan_host_blocked(self):
        self.assertEqual(self.delete(remote="127.0.0.1", host="192.168.1.5:5050").status_code, 403)

    def test_reverse_proxy_for_lan_device_blocked(self):
        # nginx/Caddy on this machine connects from 127.0.0.1 and passes on the visitor's Host.
        self.assertEqual(self.delete(remote="127.0.0.1", host="pi.local").status_code, 403)

    def test_docker_bridge_with_localhost_host_allowed(self):
        self.assertEqual(self.delete(remote="172.17.0.1", origin="http://localhost:5050").status_code, 200)

    def test_lan_host_blocked(self):
        r = self.delete(host="192.168.1.5:5050")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(r.get_json()["ok"])

    def test_foreign_origin_blocked(self):
        self.assertEqual(self.delete(origin="http://evil.example").status_code, 403)

    def test_post_blocked_from_lan(self):
        r = self.client.post("/api/config", json={"client_id": "a", "client_secret": "b"},
                             headers={"Host": "192.168.1.5:5050"},
                             environ_base={"REMOTE_ADDR": "192.168.1.20"})
        self.assertEqual(r.status_code, 403)

    def test_env_opt_out(self):
        os.environ["OFW_REMOTE_CONFIG"] = "1"
        try:
            self.assertEqual(self.delete(host="192.168.1.5:5050").status_code, 200)
        finally:
            os.environ.pop("OFW_REMOTE_CONFIG")

    def test_get_reports_writable(self):
        r = self.client.get("/api/config", headers={"Host": "192.168.1.5:5050"},
                            environ_base={"REMOTE_ADDR": "192.168.1.20"})
        self.assertFalse(r.get_json()["writable"])


class StateVectorTests(unittest.TestCase):
    def test_negative_baro_altitude_clamped(self):
        state = ["abc123", "BAW1    ", "United Kingdom", 0, time.time(), -0.45, 51.47,
                 -30.5, False, 80.0, 270.0, 8.0, None, None, "1234", False, 0]
        resp = mock.Mock(status_code=200, headers={})
        resp.json.return_value = {"time": time.time(), "states": [state]}
        with mock.patch.object(ofw.requests, "get", return_value=resp):
            flights = ofw.fetch_state_vectors(51.47, -0.45, 10)
        self.assertEqual(flights[0]["altitude_m"], 0.0)


class CreditBudgetTests(unittest.TestCase):
    def setUp(self):
        ofw._credit_log.clear()
        self._rate = {k: (dict(v) if isinstance(v, dict) else v) for k, v in ofw._opensky_rate.items()}
        self._creds = dict(ofw._creds)
        ofw._creds.update(client_id="", client_secret="")

    def tearDown(self):
        ofw._credit_log.clear()
        ofw._opensky_rate.clear()
        ofw._opensky_rate.update(self._rate)
        ofw._creds.clear()
        ofw._creds.update(self._creds)

    def set_remaining(self, anon, auth=None):
        ofw._opensky_rate["anonymous"]["remaining"] = anon
        ofw._opensky_rate["authenticated"]["remaining"] = auth

    def test_cost_tiers(self):
        self.assertEqual(ofw.opensky_credit_cost(10, 51.47), 1)
        self.assertEqual(ofw.opensky_credit_cost(250, 51.47), 2)
        self.assertEqual(ofw.opensky_credit_cost(500, 51.47), 3)
        self.assertEqual(ofw.opensky_credit_cost(1000, 51.47), 4)

    def test_empty_log(self):
        self.set_remaining(400)
        b = ofw.credit_budget()
        self.assertIsNone(b["per_hour"])
        self.assertIsNone(b["hours_left"])

    def test_one_call_is_estimated(self):
        self.set_remaining(240)
        ofw._log_credits(1)
        b = ofw.credit_budget()
        self.assertEqual(b["basis"], "estimated")
        self.assertEqual(b["per_hour"], 3600 / ofw.CACHE_TTL)
        self.assertAlmostEqual(b["hours_left"], 240 / (3600 / ofw.CACHE_TTL), places=2)

    def test_measured_rate(self):
        self.set_remaining(300)
        now = time.time()
        ofw._credit_log.extend((now - 1800 + i * 60, 1) for i in range(30))   # 30 credits over 30 min
        with mock.patch.object(ofw.time, "time", return_value=now):
            b = ofw.credit_budget()
        self.assertEqual(b["basis"], "measured")
        self.assertAlmostEqual(b["per_hour"], 60, delta=0.5)
        self.assertAlmostEqual(b["hours_left"], 5, delta=0.1)

    def test_key_bucket_counts_only_with_creds(self):
        self.set_remaining(100, 3900)
        ofw._log_credits(1)
        without = ofw.credit_budget()["hours_left"]
        ofw._creds.update(client_id="id", client_secret="secret")
        with_key = ofw.credit_budget()["hours_left"]
        self.assertAlmostEqual(with_key / without, 40, delta=0.5)   # hours_left is rounded

    def test_unknown_key_balance_is_partial(self):
        ofw._creds.update(client_id="id", client_secret="secret")
        self.set_remaining(240, None)
        ofw._log_credits(1)
        b = ofw.credit_budget()
        self.assertTrue(b["partial"])
        self.assertAlmostEqual(b["hours_left"], 2, places=2)
        self.set_remaining(0, None)
        self.assertNotEqual(ofw.credit_budget()["hours_left"], 0.0)   # the key may still have credits

    def test_out_of_credits(self):
        self.set_remaining(0)
        self.assertEqual(ofw.credit_budget()["hours_left"], 0.0)

    def test_rate_limited_call_is_not_logged(self):
        resp = mock.Mock(status_code=429, ok=False, headers={})
        with mock.patch.object(ofw.requests, "get", return_value=resp):
            with self.assertRaises(ofw.OpenSkyRateLimit):
                ofw.fetch_state_vectors(51.47, -0.45, 10)
        self.assertEqual(len(ofw._credit_log), 0)

    def test_successful_call_is_logged(self):
        resp = mock.Mock(status_code=200, ok=True, headers={})
        resp.json.return_value = {"time": time.time(), "states": []}
        with mock.patch.object(ofw.requests, "get", return_value=resp):
            ofw.fetch_state_vectors(51.47, -0.45, 250)
        self.assertEqual([c for _, c in ofw._credit_log], [2])


class AirlineOverrideTests(unittest.TestCase):
    def setUp(self):
        ofw._route_cache.clear()

    def tearDown(self):
        ofw._route_cache.clear()

    def route_for(self, callsign, airline, callsign_iata):
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"response": {"flightroute": {
            "callsign_iata": callsign_iata, "airline": airline, "origin": None, "destination": None}}}
        with mock.patch.object(ofw.requests, "get", return_value=resp):
            return ofw.get_route(callsign)

    def test_ajet_override(self):
        r = self.route_for("TKJ9BR", {"name": "Tarkim Havacilik", "icao": "TKJ", "iata": None,
                                      "callsign": "Tarkim"}, "9BR")
        self.assertEqual(r["airline_name"], "AJet")
        self.assertEqual(r["airline_iata"], "VF")
        self.assertEqual(r["flight_iata"], "")          # "9BR" isn't a real flight number
        self.assertEqual(r["airline_callsign"], "")

    def test_other_airlines_untouched(self):
        r = self.route_for("BAW117", {"name": "British Airways", "icao": "BAW", "iata": "BA",
                                      "callsign": "SPEEDBIRD"}, "BA117")
        self.assertEqual((r["airline_name"], r["airline_iata"], r["flight_iata"]),
                         ("British Airways", "BA", "BA117"))


class EnrichBudgetTests(unittest.TestCase):
    def test_slow_lookups_return_bare_flights(self):
        def sv(icao, callsign):
            return {"icao24": icao, "callsign": callsign, "lat": 51.47, "lon": -0.45, "on_ground": False,
                    "altitude_m": 1000.0, "velocity_ms": 100.0, "heading_deg": 90.0}
        vectors = [sv("fast01", "BAW1"), sv("slow01", "BAW2"), sv("fast02", "BAW3")]

        def fake_enrich(v):
            if v["icao24"].startswith("slow"):
                time.sleep(1.0)
            return {**ofw._bare_flight(v), "airline_name": "Looked up"}

        with mock.patch.object(ofw, "fetch_state_vectors", return_value=vectors), \
             mock.patch.object(ofw, "_enrich_flight", side_effect=fake_enrich), \
             mock.patch.object(ofw, "ENRICH_BUDGET_S", 0.3):
            start = time.time()
            flights = ofw.fetch_flights(51.47, -0.45, 10)
            took = time.time() - start
        self.assertLess(took, 0.9)                                    # didn't wait for the slow one
        self.assertEqual([f["icao24"] for f in flights], ["fast01", "slow01", "fast02"])
        self.assertEqual([f["airline_name"] for f in flights], ["Looked up", "", "Looked up"])
        self.assertEqual(flights[1]["altitude_ft"], 3281)             # bare flights keep units
        self.assertEqual(set(flights[1]), set(flights[0]))           # same keys either way


class GeoTests(unittest.TestCase):
    def test_haversine(self):
        # Heathrow → JFK is about 5,540 km.
        d = ofw.haversine_km(51.47, -0.4543, 40.6413, -73.7781)
        self.assertAlmostEqual(d, 5540, delta=20)

    def test_bounding_box_contains_centre(self):
        lat_min, lat_max, lon_min, lon_max = ofw.bounding_box(51.47, -0.45, 10)
        self.assertLess(lat_min, 51.47)
        self.assertGreater(lat_max, 51.47)
        self.assertLess(lon_min, -0.45)
        self.assertGreater(lon_max, -0.45)

    def test_progress_plausible_and_not(self):
        lhr = {"lat": 51.47, "lon": -0.4543}
        jfk = {"lat": 40.6413, "lon": -73.7781}
        on_route = ofw.compute_progress(lhr, jfk, 53.0, -20.0, 900)
        self.assertTrue(on_route["route_plausible"])
        self.assertIsNotNone(on_route["progress_pct"])
        off_route = ofw.compute_progress(lhr, jfk, 35.0, 30.0, 900)   # over Cyprus
        self.assertFalse(off_route["route_plausible"])
        self.assertIsNone(off_route["progress_pct"])


if __name__ == "__main__":
    unittest.main()
