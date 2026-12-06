"""Acceptance checks for permission-gated Harmony listing discovery."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["HARMONY_TEST"] = "1"
import listing_discovery
from app import create_app


BASE_CONFIG = {
    "TESTING": True, "APP_PASSWORD": "test-long-password", "SECRET_KEY": "test-secret",
    "SESSION_COOKIE_SECURE": False,
}


class ListingDiscoveryValidationTests(unittest.TestCase):
    def test_allowlist_rejects_realtor_and_invalid_patterns(self):
        self.assertEqual(listing_discovery.normalize_domains("homes.example, www.homes.example"), ["homes.example", "www.homes.example"])
        for value in ("realtor.ca", "sub.realtor.ca", "https://homes.example", "*.example.com"):
            with self.subTest(value=value), self.assertRaises(listing_discovery.DiscoveryError):
                listing_discovery.normalize_domains(value)

    def test_candidate_url_is_https_allowlisted_and_tracking_stripped(self):
        allowed = ["broker.example"]
        self.assertEqual(listing_discovery.safe_candidate_url("https://www.broker.example/a?utm_source=x&id=4#photo", allowed), ("https://www.broker.example/a?id=4", "www.broker.example"))
        for value in ("http://broker.example/a", "https://realtor.ca/a", "https://other.example/a", "https://127.0.0.1/a", "https://user@broker.example/a"):
            with self.subTest(value=value):
                self.assertIsNone(listing_discovery.safe_candidate_url(value, allowed))

    def test_search_requests_urls_only_and_filters_results(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, _size):
                return json.dumps({"results": [
                    {"url": "https://broker.example/listing/1?utm_campaign=x", "title": "must not persist"},
                    {"url": "https://realtor.ca/listing/2"},
                    {"url": "http://broker.example/listing/3"},
                    {"url": "https://broker.example/listing/1"},
                ]}).encode()
        captured = {}
        def opener(request, timeout):
            captured["payload"] = json.loads(request.data)
            captured["timeout"] = timeout
            return Response()
        found = listing_discovery.search("test-key", ["broker.example"], opener=opener)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["url"], "https://broker.example/listing/1")
        self.assertEqual(captured["payload"]["includeDomains"], ["broker.example"])
        self.assertEqual(captured["payload"]["excludeDomains"], ["realtor.ca"])
        self.assertNotIn("contents", captured["payload"])
        self.assertEqual(captured["timeout"], 20)

    def test_provider_failure_is_redacted(self):
        import urllib.error
        def opener(_request, timeout):
            raise urllib.error.HTTPError("https://api.exa.ai/search", 429, "provider detail", {}, None)
        with self.assertRaisesRegex(listing_discovery.DiscoveryError, "rate limit"):
            listing_discovery.search("secret-do-not-echo", ["broker.example"], opener=opener)


class ListingDiscoveryApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = {**BASE_CONFIG, "DATA_DIR": self.tmp.name}
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def login(self):
        self.assertEqual(self.client.post("/login", data={"password": BASE_CONFIG["APP_PASSWORD"], "display_name": "Shaun"}).status_code, 302)
        with self.client.session_transaction() as session:
            return session["csrf"]

    def db(self):
        import sqlite3
        conn = sqlite3.connect(Path(self.tmp.name) / "harmony.sqlite")
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def test_auth_and_unconfigured_run_are_blocked(self):
        self.assertEqual(self.client.get("/api/listing-discovery/status").status_code, 401)
        self.assertEqual(self.client.post("/internal/listing-discovery/run", json={}).status_code, 401)
        self.csrf = self.login()
        self.assertFalse(self.client.get("/api/listing-discovery/status").json["configured"])
        response = self.client.post("/api/listing-discovery/run", json={}, headers={"X-CSRF-Token": self.csrf})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["status"], "blocked")

    def test_run_dedup_notification_and_user_confirmed_import(self):
        self.csrf = self.login()
        self.app.config.update({"EXA_API_KEY": "test-only", "LISTING_DISCOVERY_ALLOWED_DOMAINS": "broker.example", "LISTING_DISCOVERY_AUTHORIZATION_REF": "permission-record-1"})
        result = [{"url": "https://broker.example/harmony/home-1", "domain": "broker.example", "url_hash": listing_discovery.url_key("https://broker.example/harmony/home-1")}]
        with patch("app.listing_discovery.search", return_value=result) as search:
            first = self.client.post("/api/listing-discovery/run", json={}, headers={"X-CSRF-Token": self.csrf})
            second = self.client.post("/api/listing-discovery/run", json={}, headers={"X-CSRF-Token": self.csrf})
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.json["new_count"], 1)
        self.assertEqual(second.json["new_count"], 0)
        self.assertEqual(search.call_count, 2)
        candidate_response = self.client.get("/api/listing-candidates").json
        candidates = candidate_response["candidates"]
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidate_response["total_count"], 1)
        candidate_id = candidates[0]["id"]
        imported = self.client.post(f"/api/listing-candidates/{candidate_id}/import", json={}, headers={"X-CSRF-Token": self.csrf})
        self.assertEqual(imported.status_code, 201, imported.data)
        self.assertEqual(imported.json["property"]["listings"][0]["market_status"], "unknown")
        replay = self.client.post(f"/api/listing-candidates/{candidate_id}/import", json={}, headers={"X-CSRF-Token": self.csrf})
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json["property"]["id"], imported.json["property"]["id"])
        self.assertEqual(self.client.get("/api/listing-candidates").json["total_count"], 0)
        with self.db() as conn:
            row = conn.execute("SELECT source_url,first_found_at,review_state FROM listing_candidates WHERE id=?", (candidate_id,)).fetchone()
            self.assertEqual(row["review_state"], "imported")
            listing = conn.execute("SELECT market_status,source_kind,source_snapshot_json FROM listing_campaigns WHERE property_id=?", (imported.json["property"]["id"],)).fetchone()
            self.assertEqual((listing["market_status"], listing["source_kind"]), ("unknown", "manual"))
            self.assertNotIn("title", listing["source_snapshot_json"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM listing_candidate_notifications WHERE candidate_id=?", (candidate_id,)).fetchone()[0], 1)

    def test_failed_run_keeps_prior_candidates_and_exposes_error(self):
        self.csrf = self.login()
        self.app.config.update({"EXA_API_KEY": "test-only", "LISTING_DISCOVERY_ALLOWED_DOMAINS": "broker.example", "LISTING_DISCOVERY_AUTHORIZATION_REF": "permission-record-1"})
        item = {"url": "https://broker.example/harmony/home-2", "domain": "broker.example", "url_hash": listing_discovery.url_key("https://broker.example/harmony/home-2")}
        with patch("app.listing_discovery.search", return_value=[item]):
            self.assertEqual(self.client.post("/api/listing-discovery/run", json={}, headers={"X-CSRF-Token": self.csrf}).status_code, 200)
        with patch("app.listing_discovery.search", side_effect=listing_discovery.DiscoveryError("Exa rate limit reached; retry later")):
            failed = self.client.post("/api/listing-discovery/run", json={}, headers={"X-CSRF-Token": self.csrf})
        self.assertEqual(failed.status_code, 502)
        candidates = self.client.get("/api/listing-candidates").json
        self.assertEqual(len(candidates["candidates"]), 1)
        self.assertEqual(candidates["total_count"], 1)
        status = self.client.get("/api/listing-discovery/status").json
        self.assertTrue(status["last_success_at"])
        self.assertIn("rate limit", status["last_error"])


if __name__ == "__main__":
    unittest.main()
