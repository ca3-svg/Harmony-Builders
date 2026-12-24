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
    def test_optional_domain_filter_accepts_realtor_and_rejects_invalid_patterns(self):
        self.assertEqual(listing_discovery.normalize_domains("homes.example, www.homes.example, realtor.ca"), ["homes.example", "realtor.ca", "www.homes.example"])
        for value in ("https://homes.example", "*.example.com"):
            with self.subTest(value=value), self.assertRaises(listing_discovery.DiscoveryError):
                listing_discovery.normalize_domains(value)

    def test_candidate_url_is_https_allowlisted_and_tracking_stripped(self):
        allowed = ["broker.example"]
        self.assertEqual(listing_discovery.safe_candidate_url("https://www.broker.example/a?utm_source=x&id=4#photo", allowed), ("https://www.broker.example/a?id=4", "www.broker.example"))
        self.assertEqual(listing_discovery.safe_candidate_url("https://www.realtor.ca/a", ["realtor.ca"]), ("https://www.realtor.ca/a", "www.realtor.ca"))
        for value in ("http://broker.example/a", "https://other.example/a", "https://127.0.0.1/a", "https://user@broker.example/a"):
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
                    {"url": "https://www.realtor.ca/listing/2"},
                    {"url": "http://broker.example/listing/3"},
                    {"url": "https://broker.example/listing/1"},
                ]}).encode()
        captured = {}
        def opener(request, timeout):
            captured["payload"] = json.loads(request.data)
            captured["timeout"] = timeout
            return Response()
        found = listing_discovery.search("test-key", [], opener=opener)
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0]["url"], "https://broker.example/listing/1")
        self.assertEqual(found[1]["url"], "https://www.realtor.ca/listing/2")
        self.assertNotIn("includeDomains", captured["payload"])
        self.assertNotIn("excludeDomains", captured["payload"])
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

    def test_discovery_status_contract_uses_reason_without_domain_allowlist(self):
        self.login()
        self.app.config["EXA_API_KEY"] = "test-only"
        response = self.client.get("/api/listing-discovery/status")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["configured"])
        self.assertIn("Exa searches the public web", response.json["reason"])
        self.assertNotIn("allowed_domains", response.json)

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
        exa_page={"source":"Exa Contents","source_url":result[0]["url"],"retrieved_at":"2026-12-06T10:00:00+00:00","title":"Test listing","fields":{"address_line":"123 Harmony Way","city":"Springbank","region":"AB","postal_code":"T3Z 0A1","mls_system":"CREB","mls_number":"A1234567","asking_price":725000,"currency":"CAD","market_status":"listed","bedrooms":4,"bathrooms":3,"floor_area_sqft":2480,"description":"A four-bedroom home."},"photos":[{"url":"https://images.example.test/front.jpg","alt":"Front exterior"}]}
        with patch("app.exa_listing_import.fetch_listing",return_value=exa_page) as fetch:
            imported = self.client.post(f"/api/listing-candidates/{candidate_id}/import", json={}, headers={"X-CSRF-Token": self.csrf})
        self.assertEqual(imported.status_code, 201, imported.data)
        fetch.assert_called_once_with("test-only","https://broker.example/harmony/home-1")
        self.assertEqual(imported.json["exa_import"]["status"],"complete")
        self.assertEqual(imported.json["property"]["address_line"],"123 Harmony Way")
        self.assertEqual(imported.json["property"]["city"],"Springbank")
        self.assertEqual(imported.json["property"]["address_status"],"reported")
        self.assertEqual(imported.json["property"]["listings"][0]["market_status"], "listed")
        self.assertEqual(imported.json["property"]["listings"][0]["asking_price_cents"],72500000)
        replay = self.client.post(f"/api/listing-candidates/{candidate_id}/import", json={}, headers={"X-CSRF-Token": self.csrf})
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json["property"]["id"], imported.json["property"]["id"])
        self.assertEqual(self.client.get("/api/listing-candidates").json["total_count"], 0)
        with self.db() as conn:
            row = conn.execute("SELECT source_url,first_found_at,review_state FROM listing_candidates WHERE id=?", (candidate_id,)).fetchone()
            self.assertEqual(row["review_state"], "imported")
            listing = conn.execute("SELECT market_status,source_kind,source_snapshot_json FROM listing_campaigns WHERE property_id=?", (imported.json["property"]["id"],)).fetchone()
            self.assertEqual((listing["market_status"], listing["source_kind"]), ("listed", "manual"))
            self.assertEqual(json.loads(listing["source_snapshot_json"])["exa_import"]["source"],"Exa Contents")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM listing_candidate_notifications WHERE candidate_id=?", (candidate_id,)).fetchone()[0], 1)

    def test_candidate_import_holds_possible_address_and_mls_duplicates(self):
        self.csrf=self.login();self.app.config["EXA_API_KEY"]="test-only"
        existing=self.client.post("/api/home-properties",json={"address_line":"123 Harmony Way","city":"Springbank","region":"AB","postal_code":"T3Z 0A1"},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(existing.status_code,201,existing.data)
        existing_id=existing.json["property"]["id"]
        mls_existing=self.client.post("/api/home-properties",json={"address_line":"8 Prairie View","city":"Springbank","region":"AB","mls_system":"CREB","mls_number":"A9999999"},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(mls_existing.status_code,201,mls_existing.data)
        mls_existing_id=mls_existing.json["property"]["id"]
        items=[{"url":f"https://broker.example/harmony/duplicate-{n}","domain":"broker.example","url_hash":listing_discovery.url_key(f"https://broker.example/harmony/duplicate-{n}")} for n in (1,2,3)]
        with patch("app.listing_discovery.search",return_value=items):
            self.assertEqual(self.client.post("/api/listing-discovery/run",json={},headers={"X-CSRF-Token":self.csrf}).status_code,200)
        candidates=self.client.get("/api/listing-candidates").json["candidates"]
        by_url={row["source_url"]:row["id"] for row in candidates}
        address_page={"fields":{"address_line":" 123   HARMONY WAY ","unit":"Unit 2","city":"Springbank","region":"AB","postal_code":"T3Z 0A1","mls_system":"CREB","mls_number":"A1111111","currency":"CAD","asking_price":700000}}
        mls_page={"fields":{"address_line":"77 Different Lane","city":"Springbank","region":"AB","mls_system":"CREB","mls_number":"A9999999","currency":"CAD","asking_price":700000}}
        separate_page={"fields":{"address_line":"123 Harmony Way","city":"Springbank","region":"AB","postal_code":"T3Z 0A1","mls_system":"CREB","mls_number":"A3333333","currency":"CAD","asking_price":700000}}
        with patch("app.exa_listing_import.fetch_listing",side_effect=[address_page,mls_page,separate_page]):
            address_result=self.client.post(f"/api/listing-candidates/{by_url[items[0]['url']]}/import",json={},headers={"X-CSRF-Token":self.csrf})
            mls_result=self.client.post(f"/api/listing-candidates/{by_url[items[1]['url']]}/import",json={},headers={"X-CSRF-Token":self.csrf})
            separate_result=self.client.post(f"/api/listing-candidates/{by_url[items[2]['url']]}/import",json={},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(address_result.status_code,409,address_result.data)
        self.assertIn("address match; unit incomplete",address_result.json["duplicate_check"]["matches"][0]["methods"])
        self.assertEqual(address_result.json["duplicate_check"]["matches"][0]["property_id"],existing_id)
        self.assertEqual(mls_result.status_code,409,mls_result.data)
        self.assertIn("MLS number",mls_result.json["duplicate_check"]["matches"][0]["methods"])
        self.assertEqual(self.client.get("/api/listing-candidates").json["total_count"],3)
        with self.db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM home_properties").fetchone()[0],2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM listing_campaigns").fetchone()[0],1)
        with patch("app.exa_listing_import.fetch_listing",return_value=mls_page):
            forced_mls=self.client.post(f"/api/listing-candidates/{by_url[items[1]['url']]}/import",json={"allow_possible_duplicate":True},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(forced_mls.status_code,409)
        with patch("app.exa_listing_import.fetch_listing",side_effect=[address_page,mls_page,separate_page]):
            attached_address=self.client.post(f"/api/listing-candidates/{by_url[items[0]['url']]}/import",json={"attach_to_property_id":existing_id},headers={"X-CSRF-Token":self.csrf})
            attached_mls=self.client.post(f"/api/listing-candidates/{by_url[items[1]['url']]}/import",json={"attach_to_property_id":mls_existing_id},headers={"X-CSRF-Token":self.csrf})
            explicit_separate=self.client.post(f"/api/listing-candidates/{by_url[items[2]['url']]}/import",json={"allow_possible_duplicate":True},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(attached_address.status_code,201,attached_address.data)
        self.assertEqual(attached_address.json["property"]["id"],existing_id)
        self.assertEqual(attached_mls.status_code,201,attached_mls.data)
        self.assertEqual(attached_mls.json["property"]["id"],mls_existing_id)
        self.assertEqual(explicit_separate.status_code,201,explicit_separate.data)
        self.assertNotIn(explicit_separate.json["property"]["id"],[existing_id,mls_existing_id])
        with self.db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM home_properties").fetchone()[0],3)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM listing_campaigns").fetchone()[0],3)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM listing_observations WHERE campaign_id=(SELECT id FROM listing_campaigns WHERE property_id=? LIMIT 1)",(mls_existing_id,)).fetchone()[0],2)

    def test_scheduled_discovery_skips_canonical_listing_url_duplicates(self):
        self.csrf=self.login()
        self.app.config["EXA_API_KEY"]="test-only"
        saved=self.client.post("/api/home-properties",json={"mls_system":"CREB","mls_number":"A7654321"},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(saved.status_code,201,saved.data)
        with self.db() as conn:
            conn.execute("UPDATE listing_campaigns SET listing_url=? WHERE property_id=?",("https://broker.example/harmony/home?source=mail",saved.json["property"]["id"]))
        url="https://BROKER.example/harmony/home?utm_source=weekly&source=mail"
        item={"url":listing_discovery.safe_candidate_url(url,[])[0],"domain":"broker.example","url_hash":listing_discovery.url_key(url)}
        with patch("app.listing_discovery.search",return_value=[item]):
            result=self.client.post("/api/listing-discovery/run",json={},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(result.json["new_count"],0)
        self.assertEqual(result.json["duplicate_count"],1)
        self.assertEqual(self.client.get("/api/listing-candidates").json["total_count"],0)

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

    def test_user_added_listing_is_enriched_by_exa_and_conflicts_are_visible(self):
        self.csrf = self.login()
        created=self.client.post("/api/home-properties",json={"address_line":"Family research home","city":"Harmony","region":"AB"},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(created.status_code,201,created.data)
        property_id=created.json["property"]["id"]
        self.app.config.update({"EXA_API_KEY":"test-only"})
        imported={"source":"Exa Contents","source_url":"https://www.realtor.ca/real-estate/example","retrieved_at":"2026-12-06T10:00:00+00:00","title":"Harmony family home","fields":{"address_line":"123 Example Rise","city":"Calgary","region":"AB","postal_code":"T3Z 0A1","mls_system":"CREB","mls_number":"A1234567","asking_price":725000,"currency":"CAD","market_status":"listed","bedrooms":4,"bathrooms":3,"floor_area_sqft":2480,"description":"A spacious home in Harmony.","features":["Open kitchen"]},"photos":[{"url":"https://images.example.net/front.jpg","alt":"Front exterior"}]}
        with patch("app.exa_listing_import.fetch_listing",return_value=imported) as fetch:
            response=self.client.post(f"/api/home-properties/{property_id}/listings",json={"listing_url":"https://www.realtor.ca/real-estate/example","asking_price":"650000"},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(response.status_code,201,response.data)
        fetch.assert_called_once_with("test-only","https://www.realtor.ca/real-estate/example")
        prop=response.json["property"]
        self.assertEqual(prop["address_line"],"Family research home")
        self.assertEqual(prop["city"],"Harmony")
        self.assertEqual(prop["listings"][0]["mls_number"],"A1234567")
        self.assertEqual(prop["listings"][0]["mls_system"],"CREB")
        self.assertEqual(prop["listings"][0]["asking_price_cents"],65000000)
        self.assertEqual(prop["listings"][0]["market_status"],"listed")
        snapshot=json.loads(prop["listings"][0]["source_snapshot_json"])
        self.assertEqual(snapshot["exa_import"]["fields"]["bedrooms"],4)
        self.assertEqual(snapshot["exa_import"]["photos"][0]["alt"],"Front exterior")
        conflict_fields={item["field"] for item in snapshot["exa_import"]["conflicts"]}
        self.assertIn("address_line",conflict_fields)
        self.assertIn("city",conflict_fields)
        self.assertIn("asking_price",conflict_fields)
        campaign=prop["listings"][0]
        updated=self.client.put(f"/api/listings/{campaign['id']}",json={"market_status":"pending","asking_price":"650000","listing_url":campaign["listing_url"],"note":"Status confirmed from source page"},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(updated.status_code,200,updated.data)
        updated_snapshot=json.loads(updated.json["property"]["listings"][0]["source_snapshot_json"])
        self.assertEqual(updated_snapshot["exa_import"]["fields"]["bedrooms"],4)
        self.assertEqual(updated_snapshot["last_manual_update"]["note"],"Status confirmed from source page")

    def test_exa_import_fails_clearly_when_app_key_is_missing(self):
        self.csrf=self.login()
        created=self.client.post("/api/home-properties",json={"address_line":"Listing awaiting retrieval"},headers={"X-CSRF-Token":self.csrf})
        property_id=created.json["property"]["id"]
        with self.db() as conn:
            conn.execute("INSERT INTO listing_campaigns(id,property_id,listing_url,created_by_name,created_at,updated_by_name,updated_at) VALUES('campaign-test',?,?,'Shaun','2026-12-06','Shaun','2026-12-06')",(property_id,"https://www.realtor.ca/real-estate/example"))
        response=self.client.post(f"/api/home-properties/{property_id}/exa-import",json={},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(response.status_code,502)
        self.assertIn("not configured",response.json["error"])

    def test_manual_listing_url_automatically_imports_exa_fields(self):
        self.csrf=self.login();self.app.config.update({"EXA_API_KEY":"test-only"})
        page={"source":"Exa Contents","source_url":"https://www.realtor.ca/real-estate/manual-fixture","retrieved_at":"2026-12-06T10:00:00+00:00","title":"Manual listing","fields":{"address_line":"45 Sample Bend","city":"Springbank","region":"AB","postal_code":"T3Z 0B1","mls_system":"CREB","mls_number":"C7654321","asking_price":800000,"currency":"CAD","market_status":"listed","bedrooms":5,"bathrooms":4,"description":"Five bedroom family home."},"photos":[]}
        with patch("app.exa_listing_import.fetch_listing",return_value=page) as fetch:
            response=self.client.post("/api/home-properties",json={"listing_url":"https://www.realtor.ca/real-estate/manual-fixture"},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(response.status_code,201,response.data);fetch.assert_called_once()
        self.assertEqual(response.json["exa_import"]["status"],"complete")
        prop=response.json["property"]
        self.assertEqual((prop["address_line"],prop["city"],prop["postal_code"]),("45 Sample Bend","Springbank","T3Z 0B1"))
        self.assertEqual(prop["listings"][0]["mls_number"],"C7654321")
        self.assertEqual(prop["listings"][0]["asking_price_cents"],80000000)

    def test_create_home_property_rejects_listing_status_outside_listing_vocabulary(self):
        self.csrf=self.login();headers={"X-CSRF-Token":self.csrf}
        invalid=self.client.post("/api/home-properties",json={"address_line":"9 Arrowleaf Landing","market_status":"construction"},headers=headers)
        self.assertEqual(invalid.status_code,400,invalid.data)
        self.assertIn("construction is not a listing status",invalid.json["error"].lower())
        for status in ("researching","quoting","design","contract","possession","shortlisted","viewing","offer"):
            with self.subTest(status=status):
                response=self.client.post("/api/home-properties",json={"address_line":"9 Arrowleaf Landing","market_status":status},headers=headers)
                self.assertEqual(response.status_code,400,response.data)
        with self.db() as conn:self.assertEqual(conn.execute("SELECT COUNT(*) FROM home_properties").fetchone()[0],0)

        valid=self.client.post("/api/home-properties",json={"address_line":"9 Arrowleaf Landing","market_status":"listed"},headers=headers)
        self.assertEqual(valid.status_code,201,valid.data)
        self.assertEqual(len(valid.json["property"]["listings"]),1)
        listing=valid.json["property"]["listings"][0]
        self.assertEqual(listing["market_status"],"listed")
        self.assertIsNone(listing["asking_price_cents"])
        self.assertEqual(listing["mls_number"],"")
        self.assertEqual(listing["listing_url"],"")
        with self.db() as conn:self.assertEqual(conn.execute("SELECT COUNT(*) FROM home_properties").fetchone()[0],1)

    def test_create_home_property_rejects_http_listing_before_exa_but_allows_http_citations(self):
        self.csrf=self.login();headers={"X-CSRF-Token":self.csrf};self.app.config["EXA_API_KEY"]="test-only"
        with patch("app.exa_listing_import.fetch_listing") as fetch:
            response=self.client.post("/api/home-properties",json={"listing_url":"http://example.com/listing"},headers=headers)
        self.assertEqual(response.status_code,400,response.data)
        self.assertIn("paste the original https listing page",response.json["error"].lower())
        fetch.assert_not_called()
        with self.db() as conn:self.assertEqual(conn.execute("SELECT COUNT(*) FROM home_properties").fetchone()[0],0)

        created=self.client.post("/api/home-properties",json={"address_line":"Citation Test Way"},headers=headers)
        self.assertEqual(created.status_code,201,created.data)
        property_id=created.json["property"]["id"]
        citation=self.client.put(f"/api/home-properties/{property_id}/checklist/title",json={"status":"in_progress","note":"Checking title source","source_url":"http://example.com/title"},headers=headers)
        self.assertEqual(citation.status_code,200,citation.data)
        self.assertEqual(next(item for item in citation.json["property"]["checklist"] if item["checklist_key"]=="title")["source_url"],"http://example.com/title")

    def test_candidate_exa_failure_does_not_approve_or_create_blank_home(self):
        import exa_listing_import
        self.csrf=self.login();self.app.config["EXA_API_KEY"]="test-only"
        item={"url":"https://broker.example/harmony/unavailable","domain":"broker.example","url_hash":listing_discovery.url_key("https://broker.example/harmony/unavailable")}
        with patch("app.listing_discovery.search",return_value=[item]):
            self.assertEqual(self.client.post("/api/listing-discovery/run",json={},headers={"X-CSRF-Token":self.csrf}).status_code,200)
        candidate_id=self.client.get("/api/listing-candidates").json["candidates"][0]["id"]
        with patch("app.exa_listing_import.fetch_listing",side_effect=exa_listing_import.ExaImportError("Exa could not retrieve the listing page (HTTP 403)")):
            response=self.client.post(f"/api/listing-candidates/{candidate_id}/import",json={},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(response.status_code,502)
        self.assertIn("remains unapproved",response.json["error"])
        self.assertEqual(self.client.get("/api/listing-candidates").json["total_count"],1)
        with self.db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM home_properties").fetchone()[0],0)
            state=conn.execute("SELECT review_state,property_id FROM listing_candidates WHERE id=?",(candidate_id,)).fetchone()
            self.assertEqual((state["review_state"],state["property_id"]),("unverified",None))

    def test_manual_url_failure_does_not_save_blank_home_or_listing(self):
        import exa_listing_import
        self.csrf=self.login();self.app.config["EXA_API_KEY"]="test-only"
        with patch("app.exa_listing_import.fetch_listing",side_effect=exa_listing_import.ExaImportError("Exa could not access this listing page (HTTP 403)")):
            response=self.client.post("/api/home-properties",json={"listing_url":"https://broker.example/harmony/unavailable"},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(response.status_code,502)
        with self.db() as conn:self.assertEqual(conn.execute("SELECT COUNT(*) FROM home_properties").fetchone()[0],0)

        created=self.client.post("/api/home-properties",json={"address_line":"Research home"},headers={"X-CSRF-Token":self.csrf})
        property_id=created.json["property"]["id"]
        with patch("app.exa_listing_import.fetch_listing",side_effect=exa_listing_import.ExaImportError("Exa could not access this listing page (HTTP 403)")):
            listing=self.client.post(f"/api/home-properties/{property_id}/listings",json={"listing_url":"https://broker.example/harmony/unavailable"},headers={"X-CSRF-Token":self.csrf})
        self.assertEqual(listing.status_code,502)
        with self.db() as conn:self.assertEqual(conn.execute("SELECT COUNT(*) FROM listing_campaigns WHERE property_id=?",(property_id,)).fetchone()[0],0)


if __name__ == "__main__":
    unittest.main()
