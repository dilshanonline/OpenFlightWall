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
        self.assertEqual(self.delete(remote="127.0.0.1", host="192.168.1.5:5050").status_code, 200)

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
