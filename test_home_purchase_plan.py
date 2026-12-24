"""Schema and cross-entity checks for the first home-purchase-plan increment."""
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["HARMONY_TEST"] = "1"
from app import create_app  # noqa: E402
from seed import catalogue  # noqa: E402


CONFIG = {"TESTING": True, "APP_PASSWORD": "test-long-password", "SECRET_KEY": "test-secret", "SESSION_COOKIE_SECURE": False}
NEW_TABLES = [
    "listing_notifications", "listing_events", "listing_observations", "listing_candidate_notifications",
    "listing_candidates", "listing_discovery_runs", "purchase_contact_links",
    "home_purchase_evidence", "purchase_cost_items", "purchase_offers", "build_project_configurations",
    "property_review_checklist", "property_review_votes", "property_review_stage_history", "purchase_offer_history", "property_reviews", "listing_watch_rules", "listing_source_health",
    "home_property_model_links", "listing_campaigns", "build_projects", "home_property_locations", "home_properties", "app_schema_migrations",
]


class HomePurchaseSchemaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = {**CONFIG, "DATA_DIR": self.tmp.name}
        self.app = create_app(self.cfg)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def login(self):
        self.assertEqual(self.client.post("/login", data={"password": CONFIG["APP_PASSWORD"], "display_name": "Shaun"}).status_code, 302)
        with self.client.session_transaction() as session:
            return session["csrf"]

    def connect(self):
        conn = sqlite3.connect(Path(self.tmp.name) / "harmony.sqlite")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def test_additive_upgrade_preserves_existing_contact_comment_and_config(self):
        with self.connect() as conn:
            sha = conn.execute("SELECT value FROM settings WHERE key='active'").fetchone()[0]
            conn.execute("INSERT INTO contacts(id,name,created_by_name,created_at,updated_by_name,updated_at) VALUES('c1','Existing Contact','Shaun','t0','Shaun','t0')")
            conn.execute("INSERT INTO comments VALUES('m1','model','st-capone','shaun','Shaun','Keep this note','t0','t0',NULL,NULL)")
            conn.execute("INSERT INTO c_config(id,catalogue_sha,record_id,name,snapshot,gst,created_at,updated_at) VALUES('cfg1',?,'model:st-capone','Keep this configuration','{}','unknown','t0','t0')", (sha,))

        # Recreate the pre-feature state while leaving all older application data intact.
        conn = self.connect()
        conn.execute("PRAGMA foreign_keys=OFF")
        for table in NEW_TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.commit()
        conn.close()
        upgraded = create_app(self.cfg)
        self.assertIsNotNone(upgraded)
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT name FROM contacts WHERE id='c1'").fetchone()[0], "Existing Contact")
            self.assertEqual(conn.execute("SELECT body FROM comments WHERE id='m1'").fetchone()[0], "Keep this note")
            self.assertEqual(conn.execute("SELECT name FROM c_config WHERE id='cfg1'").fetchone()[0], "Keep this configuration")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM app_schema_migrations WHERE version=1").fetchone()[0], 1)

    def test_home_property_comments_contact_links_and_import_persistence(self):
        token = self.login()
        now = "2026-12-05T00:00:00Z"
        with self.connect() as conn:
            conn.execute("INSERT INTO home_properties(id,address_line,city,region,address_status,created_by_name,created_at,updated_by_name,updated_at) VALUES('hp1','1 Example Way','Calgary','AB','reported','Shaun',?,'Shaun',?)", (now, now))
            conn.execute("INSERT INTO property_reviews(id,property_id,created_by_name,created_at,updated_by_name,updated_at) VALUES('pr1','hp1','Shaun',?,'Shaun',?)", (now, now))
            conn.execute("INSERT INTO listing_campaigns(id,property_id,mls_system,mls_number,mls_number_normalized,listing_url,market_status,asking_price_cents,first_seen_at,last_seen_at,created_by_name,created_at,updated_by_name,updated_at) VALUES('lc1','hp1','CREB','001-234','001234','https://example.org/listing/1','listed',50000000,?,?, 'Shaun',?,'Shaun',?)", (now, now, now, now))
            conn.execute("INSERT INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash) VALUES('lo1','lc1',?,'https://example.org/listing/1','listed',50000000,'{}','hash1')", (now,))
            conn.execute("INSERT INTO build_projects(id,name,model_id,builder_id,created_by_name,created_at,updated_by_name,updated_at) VALUES('bp1','My Capone build','st-capone','st','Shaun',?,'Shaun',?)", (now, now))

        contact = self.client.post("/api/contacts", json={
            "name": "Listing Agent", "entities": [{"entity_type": "home_property", "entity_id": "hp1"}]
        }, headers={"X-CSRF-Token": token})
        self.assertEqual(contact.status_code, 201, contact.data)
        comment = self.client.post("/api/comments", data={
            "entity_type": "home_property", "entity_id": "hp1", "body": "Check the roof age.", "contact_id": contact.json["contact"]["id"]
        }, headers={"X-CSRF-Token": token})
        self.assertEqual(comment.status_code, 201, comment.data)
        self.assertEqual(self.client.get("/api/comments?entity_type=home_property&entity_id=hp1").json["comments"][0]["contacts"][0]["name"], "Listing Agent")
        self.assertEqual(self.client.get("/api/contacts?entity_type=home_property&entity_id=hp1").json["contacts"][0]["id"], contact.json["contact"]["id"])

        for version in ("product-plan-import-persistence-1", "product-plan-import-persistence-2"):
            revised = catalogue()
            revised["schema_version"] = version
            uploaded = self.client.post("/api/import", data={"catalogue": (io.BytesIO(json.dumps(revised).encode()), "catalogue.json")}, headers={"X-CSRF-Token": token}, content_type="multipart/form-data")
            self.assertEqual(uploaded.status_code, 200, uploaded.data)
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT address_line FROM home_properties WHERE id='hp1'").fetchone()[0], "1 Example Way")
            self.assertEqual(conn.execute("SELECT mls_number FROM listing_campaigns WHERE id='lc1'").fetchone()[0], "001-234")
            self.assertEqual(conn.execute("SELECT stage FROM property_reviews WHERE id='pr1'").fetchone()[0], "inbox")
            self.assertEqual(conn.execute("SELECT model_id FROM build_projects WHERE id='bp1'").fetchone()[0], "st-capone")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_listing_campaign_scoped_identity_and_idempotency_constraints(self):
        now = "2026-12-05T00:00:00Z"
        with self.connect() as conn:
            for prop in ("hp1", "hp2", "hp3"):
                conn.execute("INSERT INTO home_properties(id,address_line,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,'Shaun',?,'Shaun',?)", (prop, "1 Example Way" if prop != "hp3" else "1A Example Way", now, now))
            campaign_values = "(?,?,?,?,?,'https://example.org/listing','listed',NULL,'CAD',?,?,'manual','{}','Shaun',?,'Shaun',?)"
            conn.execute("INSERT INTO listing_campaigns VALUES" + campaign_values, ("lc1", "hp1", "CREB", "001-234", "001234", now, now, now, now))
            # MLS number scope includes the listing system; the same number at another
            # board is a distinct campaign, not a global collision.
            conn.execute("INSERT INTO listing_campaigns VALUES" + campaign_values, ("lc2", "hp2", "OTHER", "001-234", "001234", now, now, now, now))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO listing_campaigns VALUES" + campaign_values, ("lc3", "hp3", "CREB", "001 234", "001234", now, now, now, now))
            conn.execute("INSERT INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at) VALUES('ev1','lc1','rule-1:price:500000','price_changed',?)", (now,))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at) VALUES('ev2','lc1','rule-1:price:500000','price_changed',?)", (now,))
            conn.execute("INSERT INTO listing_observations(id,campaign_id,observed_at,market_status,content_hash) VALUES('ob1','lc1',?,'listed','same')", (now,))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO listing_observations(id,campaign_id,observed_at,market_status,content_hash) VALUES('ob2','lc1',?,'listed','same')", (now,))
            # Address similarity is deliberately not a database identity constraint.
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM home_properties").fetchone()[0], 3)

    def test_property_detail_price_duplicate_and_manual_edit_layer(self):
        token=self.login();stamp="2026-12-06T00:00:00Z"
        snapshot={"exa_import":{"source":"Exa Contents","fields":{"floor_area_sqft":2480,"bedrooms":4,"description":"Original listing description."},"photos":[{"url":"https://images.example/front.jpg","alt":"Front exterior"}]}}
        with self.connect() as conn:
            for pid,address,unit in (("hp1","100 Example Way",""),("hp2","100 example way","")):
                conn.execute("INSERT INTO home_properties(id,address_line,city,region,postal_code,unit,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?, 'Calgary','AB','T3Z 0A1',?,'Shaun',?,'Shaun',?)",(pid,address,unit,stamp,stamp))
                conn.execute("INSERT INTO property_reviews(id,property_id,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?, 'Shaun',?,'Shaun',?)",("review-"+pid,pid,stamp,stamp))
            conn.execute("INSERT INTO listing_campaigns(id,property_id,mls_system,mls_number,mls_number_normalized,listing_url,market_status,asking_price_cents,first_seen_at,last_seen_at,source_snapshot_json,created_by_name,created_at,updated_by_name,updated_at) VALUES('lc1','hp1','CREB','001-234','001234','https://example.org/listing/1?utm_source=mail','listed',65000000,?,?,?,'Shaun',?,'Shaun',?)",(stamp,stamp,json.dumps(snapshot),stamp,stamp))
        detail=self.client.get("/api/home-properties/hp1").json["property"]
        self.assertEqual(detail["price_per_sqft_cad"],262.1)
        summary=next(x for x in self.client.get("/api/home-properties").json["properties"] if x["id"]=="hp1")
        self.assertEqual(summary["photo_url"],"https://images.example/front.jpg")
        self.assertEqual(summary["photo_alt"],"Front exterior")
        self.assertEqual(summary["floor_area_sqft"],2480)
        self.assertEqual(summary["price_per_sqft_cad"],262.1)
        self.assertNotIn("source_snapshot_json",summary["listings"][0])
        self.assertEqual(detail["duplicate_check"]["status"],"possible_match")
        self.assertEqual(detail["duplicate_check"]["matches"][0]["property_id"],"hp2")
        self.assertIn("normalized address",detail["duplicate_check"]["matches"][0]["methods"])
        edited=self.client.put("/api/home-properties/hp1",json={"city":"Calgary","manual_overrides":{"floor_area_sqft":2000,"bedrooms":5,"description":"Family-edited description."}},headers={"X-CSRF-Token":token})
        self.assertEqual(edited.status_code,200,edited.data)
        payload=edited.json["property"]
        self.assertEqual(payload["price_per_sqft_cad"],325)
        self.assertEqual(payload["listings"][0]["display_fields"]["floor_area_sqft"],2000)
        self.assertEqual(payload["listings"][0]["exa_import"]["fields"]["floor_area_sqft"],2480)
        with self.connect() as conn:
            saved=json.loads(conn.execute("SELECT source_snapshot_json FROM listing_campaigns WHERE id='lc1'").fetchone()[0])
        self.assertEqual(saved["exa_import"]["fields"]["floor_area_sqft"],2480)
        self.assertEqual(saved["manual_overrides"]["floor_area_sqft"],2000)
        self.assertEqual(saved["manual_override_history"][-1]["updated_by_name"],"Shaun")
        self.assertEqual(self.client.put("/api/home-properties/hp1",json={"manual_overrides":{"stories":-1}},headers={"X-CSRF-Token":token}).status_code,400)

    def test_manual_listing_workflow_validation_and_stage_history(self):
        token=self.login()
        bad=self.client.post("/api/home-properties",json={"address_line":"Must roll back","mls_system":"CREB","mls_number":"---"},headers={"X-CSRF-Token":token})
        self.assertEqual(bad.status_code,400)
        private_url=self.client.post("/api/home-properties",json={"listing_url":"http://127.0.0.1/admin"},headers={"X-CSRF-Token":token})
        self.assertEqual(private_url.status_code,400)
        payload={"address_line":"100 Example Way","city":"Calgary","region":"AB","mls_system":"CREB","mls_number":"000-123","listing_url":"https://www.realtor.ca/real-estate/example","asking_price":"650000.00","notes":"Synthetic test listing"}
        self.app.config["EXA_API_KEY"]="test-only"
        with patch("app.exa_listing_import.fetch_listing",return_value={"source":"Exa Contents","source_url":payload["listing_url"],"retrieved_at":"2026-12-06T00:00:00+00:00","title":"Fixture listing","fields":{},"photos":[]}):
            created=self.client.post("/api/home-properties",json=payload,headers={"X-CSRF-Token":token})
        self.assertEqual(created.status_code,201,created.data)
        prop=created.json["property"]
        self.assertEqual(prop["listings"][0]["mls_number_normalized"],"000123")
        self.assertEqual(prop["listings"][0]["asking_price_cents"],65000000)
        self.assertEqual(prop["listings"][0]["source_kind"],"manual")
        self.assertEqual(prop["listings"][0]["market_status"],"unknown")
        evidence=self.client.post("/api/home-purchase-evidence",json={"entity_type":"home_property","entity_id":prop["id"],"title":"Listing description","source_label":"Realtor listing","source_url":"https://www.realtor.ca/real-estate/example","evidence_status":"reported","observed_at":"2026-12-05","note":"Fixture evidence"},headers={"X-CSRF-Token":token})
        self.assertEqual(evidence.status_code,400)  # Unsupported confidence labels are rejected.
        evidence=self.client.post("/api/home-purchase-evidence",json={"entity_type":"home_property","entity_id":prop["id"],"title":"Listing description","source_label":"Realtor listing","source_url":"https://www.realtor.ca/real-estate/example","evidence_status":"confirmed","observed_at":"2026-12-05","note":"Fixture evidence"},headers={"X-CSRF-Token":token})
        self.assertEqual(evidence.status_code,201,evidence.data)
        self.assertEqual(self.client.get(f"/api/home-properties/{prop['id']}").json["property"]["evidence"][0]["observed_at"],"2026-12-05")
        self.assertTrue(any(x["type"]=="Evidence" for x in self.client.get("/api/search?q=Listing+description").json["results"]))
        duplicate=self.client.post("/api/home-properties",json={**payload,"address_line":"Second sample"},headers={"X-CSRF-Token":token})
        self.assertEqual(duplicate.status_code,409)
        self.assertEqual(self.client.get("/api/home-properties").json["count"],1)
        stage=self.client.put(f"/api/home-properties/{prop['id']}/stage",json={"stage":"due_diligence"},headers={"X-CSRF-Token":token})
        self.assertEqual(stage.status_code,200,stage.data)
        self.assertEqual(stage.json["property"]["review"]["stage"],"due_diligence")
        campaign=stage.json["property"]["listings"][0]
        expired=self.client.put(f"/api/listings/{campaign['id']}",json={"market_status":"expired","asking_price":"650000","listing_url":campaign["listing_url"]},headers={"X-CSRF-Token":token})
        self.assertEqual(expired.status_code,200,expired.data)
        self.assertEqual(expired.json["property"]["review"]["stage"],"due_diligence")
        archived=self.client.put(f"/api/home-properties/{prop['id']}/stage",json={"stage":"archived"},headers={"X-CSRF-Token":token})
        self.assertEqual(archived.json["property"]["review"]["stage"],"archived")
        self.assertGreaterEqual(len(archived.json["property"]["stage_history"]),2)
        self.assertEqual(self.client.put(f"/api/home-properties/{prop['id']}/stage",json={"stage":"sold"},headers={"X-CSRF-Token":token}).status_code,400)
        self.assertEqual(self.client.get("/homes-for-sale").status_code,200)
        self.assertEqual(self.client.get("/homes/"+prop["id"]).status_code,200)

    def test_home_property_favorite_toggle_and_filtered_favorites(self):
        token=self.login();headers={"X-CSRF-Token":token}
        created=self.client.post("/api/home-properties",json={"address_line":"18 Favorite Lane","city":"Calgary","region":"AB"},headers=headers)
        self.assertEqual(created.status_code,201,created.data)
        prop_id=created.json["property"]["id"]
        self.assertFalse(created.json["property"]["is_favorite"])
        self.assertEqual(self.client.put(f"/api/home-properties/{prop_id}/favorite",json={"favorite":"yes"},headers=headers).status_code,400)
        saved=self.client.put(f"/api/home-properties/{prop_id}/favorite",json={"favorite":True},headers=headers)
        self.assertEqual(saved.status_code,200,saved.data)
        self.assertTrue(self.client.get(f"/api/home-properties/{prop_id}").json["property"]["is_favorite"])
        self.assertEqual(self.client.get("/api/home-properties?favorites=1").json["count"],1)
        removed=self.client.put(f"/api/home-properties/{prop_id}/favorite",json={"favorite":False},headers=headers)
        self.assertEqual(removed.status_code,200,removed.data)
        self.assertEqual(self.client.get("/api/home-properties?favorites=1").json["count"],0)

    def test_property_locations_store_exact_lot_provenance_and_keep_unmatched_unresolved(self):
        token=self.login();headers={"X-CSRF-Token":token}
        geo=json.loads((Path(__file__).parent/"static"/"harmony-lots.geojson").read_text(encoding="utf-8"))
        feature=next(item for item in geo["features"] if (item.get("properties") or {}).get("address") and item.get("id"))
        address=feature["properties"]["address"]
        created=self.client.post("/api/home-properties",json={"address_line":address,"city":"Rural Rocky View County","region":"AB"},headers=headers)
        self.assertEqual(created.status_code,201,created.data)
        location=created.json["property"]["map_location"]
        self.assertEqual(location["state"],"located")
        self.assertEqual(location["method"],"exact_address")
        self.assertEqual(location["lot_feature_id"],str(feature["id"]))
        self.assertEqual(location["precision"],"parcel")
        self.assertEqual(location["source"],"Harmony LotWorks public lot map")
        self.assertIsNone(location["latitude"])
        self.assertIsNone(location["longitude"])
        listed=self.client.get("/api/home-properties").json["properties"]
        self.assertEqual(next(item for item in listed if item["id"]==created.json["property"]["id"])["location_state"],"located")
        unresolved=self.client.post("/api/home-properties",json={"address_line":"No such Harmony Road","city":"Rural Rocky View County","region":"AB"},headers=headers)
        self.assertEqual(unresolved.status_code,201,unresolved.data)
        self.assertEqual(unresolved.json["property"]["map_location"]["state"],"unresolved")

    def test_confirmed_parcel_location_persists_with_parcel_precision(self):
        token=self.login();headers={"X-CSRF-Token":token}
        created=self.client.post("/api/home-properties",json={"address_line":"Unconfirmed Harmony home"},headers=headers)
        self.assertEqual(created.status_code,201,created.data)
        property_id=created.json["property"]["id"]
        geo=json.loads((Path(__file__).parent/"static"/"harmony-lots.geojson").read_text(encoding="utf-8"))
        feature=next(item for item in geo["features"] if item.get("id"))
        invalid=self.client.put(f"/api/home-properties/{property_id}/map-location",json={"confirm":True,"lot_feature_id":"not-a-lot"},headers=headers)
        self.assertEqual(invalid.status_code,400)
        saved=self.client.put(f"/api/home-properties/{property_id}/map-location",json={"confirm":True,"lot_feature_id":str(feature["id"])},headers=headers)
        self.assertEqual(saved.status_code,200,saved.data)
        location=saved.json["property"]["map_location"]
        self.assertEqual(location["state"],"confirmed")
        self.assertEqual(location["method"],"family_confirmed")
        self.assertEqual(location["lot_feature_id"],str(feature["id"]))
        self.assertEqual(location["precision"],"parcel")
        self.assertEqual(location["confirmed_by"],"Shaun")
        self.assertIsNone(location["latitude"])
        persisted=self.client.get(f"/api/home-properties/{property_id}").json["property"]["map_location"]
        self.assertEqual(persisted["state"],"confirmed")

    def test_existing_home_property_schema_adds_favorite_flag_safely(self):
        with self.connect() as conn:
            conn.execute("INSERT INTO home_properties(id,address_line,created_by_name,created_at,updated_by_name,updated_at) VALUES('hp-legacy','Legacy home','Shaun','t0','Shaun','t0')")
            conn.execute("ALTER TABLE home_properties DROP COLUMN is_favorite")
        create_app(self.cfg)
        with self.connect() as conn:
            self.assertIn("is_favorite",{row[1] for row in conn.execute("PRAGMA table_info(home_properties)")})
            self.assertEqual(conn.execute("SELECT is_favorite FROM home_properties WHERE id='hp-legacy'").fetchone()[0],0)

    def test_build_project_is_pinned_to_catalogue_model(self):
        token=self.login()
        bad=self.client.post("/api/build-projects",json={"model_id":"not-a-model"},headers={"X-CSRF-Token":token})
        self.assertEqual(bad.status_code,404)
        created=self.client.post("/api/build-projects",json={"model_id":"st-capone"},headers={"X-CSRF-Token":token})
        self.assertEqual(created.status_code,201,created.data)
        project=created.json["project"]
        self.assertEqual(project["model_id"],"st-capone")
        self.assertEqual(project["builder_id"],"sterling")
        self.assertEqual(self.client.get("/api/build-projects").json["projects"][0]["id"],project["id"])
        self.assertEqual(self.client.get("/build-new").status_code,200)
        changed=self.client.put(f"/api/build-projects/{project['id']}",json={"stage":"quoting","stage_note":"Requesting price"},headers={"X-CSRF-Token":token})
        self.assertEqual(changed.status_code,200,changed.data)
        for stage in ("shortlisted","viewing","offer","purchased"):
            with self.subTest(resale_stage=stage):
                resale_stage=self.client.put(f"/api/build-projects/{project['id']}",json={"stage":stage},headers={"X-CSRF-Token":token})
                self.assertEqual(resale_stage.status_code,400,resale_stage.data)
        cost=self.client.post(f"/api/build-projects/{project['id']}/costs",json={"category":"Builder quote","label":"Lot premium","amount":"12000","basis":"quoted","status":"known","source_url":"https://example.org/quote"},headers={"X-CSRF-Token":token})
        self.assertEqual(cost.status_code,201,cost.data)
        self.assertEqual(cost.json["project"]["known_subtotal_cents"],1200000)
        config=self.client.post("/api/configurations",json={"record_id":"model:st-capone","project_id":project["id"],"name":"Family option set"},headers={"X-CSRF-Token":token})
        self.assertEqual(config.status_code,201,config.data)
        other_model=next(m["model_id"] for m in self.client.get("/api/catalogue").json["models"] if m["model_id"]!="st-capone")
        mismatch=self.client.post("/api/configurations",json={"record_id":"model:"+other_model,"project_id":project["id"],"name":"Wrong model config"},headers={"X-CSRF-Token":token})
        self.assertEqual(mismatch.status_code,400)

    def test_property_review_checklist_votes_model_match_campaign_and_offer_history(self):
        token=self.login()
        headers={"X-CSRF-Token":token}
        self.app.config["EXA_API_KEY"]="test-only"
        listing_url="https://www.realtor.ca/real-estate/fixture"
        exa_page={"source":"Exa Contents","source_url":listing_url,"retrieved_at":"2026-12-06T00:00:00+00:00","title":"Fixture listing","fields":{},"photos":[]}
        with patch("app.exa_listing_import.fetch_listing",return_value=exa_page):
            created=self.client.post("/api/home-properties",json={"address_line":"77 Test Lane","mls_system":"CREB","mls_number":"T-100","listing_url":listing_url},headers=headers)
        self.assertEqual(created.status_code,201,created.data)
        prop=created.json["property"];pid=prop["id"]
        self.assertGreaterEqual(len(prop["checklist"]),5)
        checklist=prop["checklist"][0]
        updated=self.client.put(f"/api/home-properties/{pid}/checklist/{checklist['checklist_key']}",json={"status":"complete","note":"Reviewed","source_url":"https://www.realtor.ca/real-estate/fixture"},headers=headers)
        self.assertEqual(updated.status_code,200,updated.data)
        self.assertEqual(next(x for x in updated.json["property"]["checklist"] if x["id"]==checklist["id"])["status"],"complete")
        self.assertEqual(next(x for x in updated.json["property"]["checklist"] if x["id"]==checklist["id"])["note"],"Reviewed")
        vote=self.client.put(f"/api/home-properties/{pid}/vote",json={"score":4,"rationale":"Worth a viewing"},headers=headers)
        self.assertEqual(vote.status_code,200,vote.data)
        self.assertEqual(vote.json["property"]["vote_average"],4)
        self.assertEqual(vote.json["property"]["review"]["priority"],4)
        self.assertEqual(vote.json["property"]["core_coverage"]["complete"],3)
        self.assertIn("does not alter",vote.json["property"]["core_coverage"]["explanation"])
        unresolved=self.client.post(f"/api/home-properties/{pid}/costs",json={"category":"Due diligence","label":"Inspection repairs","status":"unknown","basis":"estimated"},headers=headers)
        self.assertEqual(unresolved.status_code,201,unresolved.data)
        self.assertEqual(unresolved.json["property"]["known_subtotal_cents"],0)
        self.assertEqual(unresolved.json["property"]["unresolved_cost_count"],1)
        link=self.client.post(f"/api/home-properties/{pid}/model-links",json={"model_id":"st-capone","status":"suggested","note":"Possible match"},headers=headers)
        self.assertEqual(link.status_code,201,link.data)
        self.assertEqual(link.json["property"]["model_links"][0]["status"],"suggested")
        self.assertEqual(self.client.post(f"/api/home-properties/{pid}/model-links",json={"model_id":"st-capone","status":"confirmed"},headers=headers).status_code,400)
        confirmed=self.client.post(f"/api/home-properties/{pid}/model-links",json={"model_id":"st-capone","status":"confirmed","source_url":"https://www.realtor.ca/real-estate/model-proof"},headers=headers)
        self.assertEqual(confirmed.status_code,201,confirmed.data)
        exa_second={**exa_page,"source_url":"https://www.realtor.ca/real-estate/fixture-2"}
        with patch("app.exa_listing_import.fetch_listing",return_value=exa_second):
            second=self.client.post(f"/api/home-properties/{pid}/listings",json={"mls_system":"CREB","mls_number":"T-101","listing_url":"https://www.realtor.ca/real-estate/fixture-2","market_status":"listed","asking_price":"700000"},headers=headers)
        self.assertEqual(second.status_code,201,second.data)
        self.assertEqual(len(second.json["property"]["listings"]),2)
        campaign=second.json["property"]["listings"][0]
        changed=self.client.put(f"/api/listings/{campaign['id']}",json={"market_status":"pending","asking_price":"680000","listing_url":campaign["listing_url"],"note":"Checked the live listing"},headers=headers)
        self.assertEqual(changed.status_code,200,changed.data)
        self.assertGreaterEqual(len(changed.json["property"]["listings"][0]["observations"]),2)
        offer=self.client.post(f"/api/home-properties/{pid}/offers",json={"status":"submitted","amount":"690000","campaign_id":campaign["id"],"response_due_at":"2027-01-03","conditions":["Financing","Inspection"]},headers=headers)
        self.assertEqual(offer.status_code,201,offer.data)
        self.assertEqual(len(self.client.get(f"/api/home-properties/{pid}/offers").json["offers"]),1)
        revised=self.client.put(f"/api/offers/{offer.json['offer']['id']}",json={"status":"submitted","amount":"688000","response_due_at":"2027-01-04","conditions":["Financing"],"notes":"Revised after discussion"},headers=headers)
        self.assertEqual(revised.status_code,200,revised.data)
        self.assertEqual(revised.json["offer"]["conditions_json"], '["Financing"]')
        self.assertEqual(revised.json["offer"]["response_due_at"],"2027-01-04")
        market_change=self.client.put(f"/api/listings/{campaign['id']}",json={"market_status":"sold","asking_price":"680000","listing_url":campaign["listing_url"]},headers=headers)
        self.assertEqual(market_change.json["property"]["offers"][0]["status"],"submitted")
        self.assertEqual(self.client.put(f"/api/offers/{offer.json['offer']['id']}",json={"status":"closed"},headers=headers).status_code,409)
        accepted=self.client.put(f"/api/offers/{offer.json['offer']['id']}",json={"status":"accepted"},headers=headers)
        self.assertEqual(accepted.status_code,200,accepted.data)
        closed=self.client.put(f"/api/offers/{offer.json['offer']['id']}",json={"status":"closed"},headers=headers)
        self.assertEqual(closed.status_code,200,closed.data)
        self.assertEqual(len(self.client.get(f"/api/home-properties/{pid}").json["property"]["offers"][0]["history"]),3)

    def test_manual_watch_rule_notifications_are_idempotent_and_actionable(self):
        token=self.login();headers={"X-CSRF-Token":token}
        rule=self.client.post("/api/listing-watch-rules",json={"name":"Calgary homes","city":"Calgary"},headers=headers)
        self.assertEqual(rule.status_code,201,rule.data)
        paused=self.client.put(f"/api/listing-watch-rules/{rule.json['rule']['id']}",json={"active":False},headers=headers)
        self.assertFalse(paused.json["rule"]["active"])
        resumed=self.client.put(f"/api/listing-watch-rules/{rule.json['rule']['id']}",json={"active":True,"filters":{"city":"Calgary","keyword":"Alert"}},headers=headers)
        self.assertTrue(resumed.json["rule"]["active"])
        prop=self.client.post("/api/home-properties",json={"address_line":"15 Alert Street","city":"Calgary","mls_system":"CREB","mls_number":"A-15"},headers=headers)
        self.assertEqual(prop.status_code,201,prop.data)
        notifications=self.client.get("/api/listing-notifications").json["notifications"]
        self.assertEqual(len(notifications),1)
        self.assertEqual(notifications[0]["property_id"],prop.json["property"]["id"])
        campaign=prop.json["property"]["listings"][0]
        replay=self.client.put(f"/api/listings/{campaign['id']}",json={"market_status":"unknown","asking_price":None,"listing_url":campaign["listing_url"],"note":"No material change"},headers=headers)
        self.assertEqual(replay.status_code,200,replay.data)
        self.assertEqual(len(self.client.get("/api/listing-notifications").json["notifications"]),1)
        self.assertEqual(len(self.client.get(f"/api/home-properties/{campaign['property_id']}").json["property"]["listings"][0]["observations"]),1)
        nid=notifications[0]["id"]
        self.assertEqual(self.client.put(f"/api/listing-notifications/{nid}",json={"action":"read"},headers=headers).status_code,200)
        self.assertIsNotNone(self.client.get("/api/listing-notifications").json["notifications"][0]["read_at"])
        self.assertEqual(self.client.put(f"/api/listing-notifications/{nid}",json={"action":"dismiss"},headers=headers).status_code,200)
        self.assertEqual(self.client.get("/api/listing-notifications").json["notifications"],[])

    def test_global_search_finds_models_properties_contacts_and_comments(self):
        token=self.login()
        prop=self.client.post("/api/home-properties",json={"address_line":"88 Search Road","mls_system":"CREB","mls_number":"Q-44008"},headers={"X-CSRF-Token":token}).json["property"]
        contact=self.client.post("/api/contacts",json={"name":"Morgan Search","role":"Listing agent","entities":[{"entity_type":"home_property","entity_id":prop["id"]}]},headers={"X-CSRF-Token":token})
        self.assertEqual(contact.status_code,201,contact.data)
        self.assertEqual(self.client.post("/api/comments",data={"entity_type":"home_property","entity_id":prop["id"],"body":"Verify the furnace service date."},headers={"X-CSRF-Token":token}).status_code,201)
        self.assertTrue(any(x["type"]=="Property" for x in self.client.get("/api/search?q=Q-44008").json["results"]))
        self.assertTrue(any(x["type"]=="Contact" for x in self.client.get("/api/search?q=Morgan+Search").json["results"]))
        self.assertTrue(any(x["type"]=="Comment" for x in self.client.get("/api/search?q=furnace+service").json["results"]))
        self.assertTrue(any(x["type"]=="Model" for x in self.client.get("/api/search?q=Capone").json["results"]))

    def test_deleting_listing_preserves_property_sibling_and_offer(self):
        token=self.login();headers={"X-CSRF-Token":token}
        prop=self.client.post("/api/home-properties",json={"address_line":"12 Listing Lane","mls_system":"CREB","mls_number":"A-101"},headers=headers).json["property"]
        first=prop["listings"][0]
        second_response=self.client.post(f"/api/home-properties/{prop['id']}/listings",json={"mls_system":"CREB","mls_number":"A-102"},headers=headers)
        self.assertEqual(second_response.status_code,201,second_response.data)
        second=next(listing for listing in second_response.json["property"]["listings"] if listing["id"]!=first["id"])
        offer=self.client.post(f"/api/home-properties/{prop['id']}/offers",json={"status":"draft","amount":500000,"campaign_id":first["id"]},headers=headers)
        self.assertEqual(offer.status_code,201,offer.data)
        self.assertEqual(self.client.post("/api/comments",data={"entity_type":"listing","entity_id":first["id"],"body":"Listing specific note"},headers=headers).status_code,201)
        self.assertEqual(self.client.delete(f"/api/listings/{first['id']}",headers=headers).status_code,200)
        saved=self.client.get(f"/api/home-properties/{prop['id']}").json["property"]
        self.assertEqual([listing["id"] for listing in saved["listings"]],[second["id"]])
        self.assertEqual(saved["offers"][0]["campaign_id"],None)
        self.assertEqual(self.client.get("/api/comments?entity_type=listing&entity_id="+first["id"]).status_code,404)
        self.assertEqual(self.client.delete(f"/api/listings/{first['id']}",headers=headers).status_code,404)

    def test_deleting_property_cleans_review_data_but_keeps_contact_and_candidate(self):
        token=self.login();headers={"X-CSRF-Token":token}
        prop=self.client.post("/api/home-properties",json={"address_line":"99 Review Road","mls_system":"CREB","mls_number":"A-909"},headers=headers).json["property"]
        campaign=prop["listings"][0]
        contact=self.client.post("/api/contacts",json={"name":"Persistent Agent","entities":[{"entity_type":"home_property","entity_id":prop["id"]}]},headers=headers)
        self.assertEqual(contact.status_code,201,contact.data)
        comment=self.client.post("/api/comments",data={"entity_type":"home_property","entity_id":prop["id"],"body":"Property-specific note"},headers=headers)
        self.assertEqual(comment.status_code,201)
        self.assertEqual(self.client.post("/api/home-purchase-evidence",json={"entity_type":"home_property","entity_id":prop["id"],"title":"Property evidence"},headers=headers).status_code,201)
        with self.connect() as conn:
            orphan_sha="b"*64;cached_sha="c"*64
            conn.execute("INSERT INTO assets(sha,name,data) VALUES(?,?,?)",(orphan_sha,"property-note.png",b"attachment"))
            conn.execute("INSERT INTO comment_attachments(comment_id,asset_sha,name,mime,size,created_at) VALUES(?,?,?,?,?,?)",(comment.json["comment"]["id"],orphan_sha,"property-note.png","image/png",10,"t0"))
            conn.execute("INSERT INTO assets(sha,name,data) VALUES(?,?,?)",(cached_sha,"shared-model-photo.jpg",b"cached"))
            conn.execute("INSERT INTO r_media_cache(url,sha,status,updated_at) VALUES(?,?,?,?)",("https://images.example.test/shared-model-photo.jpg",cached_sha,"stored","t0"))
            conn.execute("INSERT INTO listing_discovery_runs(run_id,status,started_at) VALUES('run-delete','succeeded','t0')")
            conn.execute("INSERT INTO listing_candidates(id,url_hash,source_url,source_domain,first_found_at,last_found_at,first_run_id,last_run_id,review_state,property_id,created_at,updated_at) VALUES('candidate-delete','hash-delete','https://example.com/listing','example.com','t0','t0','run-delete','run-delete','imported',?,'t0','t0')",(prop["id"],))
        response=self.client.delete(f"/api/home-properties/{prop['id']}",headers=headers)
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(self.client.get(f"/api/home-properties/{prop['id']}").status_code,404)
        self.assertFalse(any(item["id"]==campaign["id"] for item in self.client.get("/api/home-properties").json["properties"]))
        self.assertEqual(self.client.get("/api/contacts").status_code,200)
        with self.connect() as conn:
            self.assertIsNotNone(conn.execute("SELECT 1 FROM contacts WHERE id=?",(contact.json["contact"]["id"],)).fetchone())
            self.assertEqual(conn.execute("SELECT property_id FROM listing_candidates WHERE id='candidate-delete'").fetchone()[0],None)
            self.assertIsNone(conn.execute("SELECT 1 FROM assets WHERE sha=?",(orphan_sha,)).fetchone())
            self.assertIsNotNone(conn.execute("SELECT 1 FROM assets WHERE sha=?",(cached_sha,)).fetchone())
            for table in ("property_reviews","listing_campaigns","listing_observations","listing_events","purchase_contact_links","home_purchase_evidence"):
                self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {table} WHERE "+("entity_id=?" if table in ("purchase_contact_links","home_purchase_evidence") else "1=1"),(prop["id"],) if table in ("purchase_contact_links","home_purchase_evidence") else ()).fetchone()[0],0,table)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM comments WHERE entity_type='home_property' AND entity_id=?",(prop["id"],)).fetchone()[0],0)
        self.assertEqual(self.client.delete(f"/api/home-properties/{prop['id']}",headers=headers).status_code,404)


if __name__ == "__main__":
    unittest.main()
