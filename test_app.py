import os,tempfile,unittest,io,json,sqlite3
from unittest.mock import patch
from pathlib import Path
os.environ["HARMONY_TEST"]="1"
from app import create_app
from seed import catalogue
from listing_identity import address_from_housesigma_url, normalize_lot_address
class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cfg={"TESTING":True,"APP_PASSWORD":"test-long-password","SECRET_KEY":"test-secret","SESSION_COOKIE_SECURE":False,"DATA_DIR":self.tmp.name}
        self.app=create_app(self.cfg);self.client=self.app.test_client()
    def tearDown(self):self.tmp.cleanup()
    def login(self):
        self.assertEqual(self.client.post("/login",data={"password":"test-long-password","display_name":"Shaun"}).status_code,302)
        with self.client.session_transaction() as s:return s["csrf"]
    def test_lot_address_normalization_handles_map_abbreviations_without_changing_listing_identity(self):
        self.assertEqual(normalize_lot_address("4 Junegrass TC"),normalize_lot_address("4 Junegrass Terrace"))
        self.assertEqual(normalize_lot_address("11 Prairie Smoke RI"),normalize_lot_address("11 Prairie Smoke Rise"))
        self.assertEqual(normalize_lot_address("34 Arrowleaf LD"),normalize_lot_address("34 Arrow Leaf Landing"))
        self.assertEqual(normalize_lot_address("12 Harmony Pass"),normalize_lot_address("12 Harmony Passage"))
        self.assertEqual(address_from_housesigma_url("https://housesigma.com/ab/rural-rocky-view-county-real-estate/629-sailfin-drive/home/Vwod7vrOzMp75mGN/"),"629 sailfin drive")
        self.assertEqual(address_from_housesigma_url("https://example.com/629-sailfin-drive/home/id"),"")
    def test_county_gis_exact_address_fallback_saves_parcel_point(self):
        token=self.login();self.app.config["TESTING"]=False
        ring=[[-114.400,51.115],[-114.399,51.115],[-114.399,51.116],[-114.400,51.116],[-114.400,51.115]]
        response_payload={"type":"FeatureCollection","features":[{"type":"Feature","id":17242,"geometry":{"type":"Polygon","coordinates":[ring]},"properties":{"ID":17242,"MunicipalAddress":"107 SWEET CLOVER LINK","LotBlockPlan":"Lot:UNIT 2 Plan:2011220","Neighbor":"HARMONY"}}]}
        class FakeResponse:
            def __enter__(self):return self
            def __exit__(self,*_):return False
            def read(self):return json.dumps(response_payload).encode()
        with patch.dict(os.environ,{"HARMONY_TEST":"0"}),patch("app.urllib.request.urlopen",return_value=FakeResponse()) as fetch:
            created=self.client.post("/api/home-properties",json={"address_line":"107 Sweet Clover Link","city":"Rural Rocky View County","region":"AB","country":"Canada"},headers={"X-CSRF-Token":token})
        self.assertEqual(created.status_code,201,created.data)
        prop=self.client.get(f"/api/home-properties/{created.json['property']['id']}").json["property"]
        location=prop["map_location"]
        self.assertEqual(location["method"],"county_parcel_address")
        self.assertEqual(location["county_parcel_id"],"17242")
        self.assertEqual(location["parcel_description"],"Lot:UNIT 2 Plan:2011220")
        self.assertEqual(location["source"],"Rocky View County Parcel GIS")
        self.assertAlmostEqual(location["latitude"],51.1155,places=4)
        self.assertAlmostEqual(location["longitude"],-114.3995,places=4)
        self.assertEqual(fetch.call_count,1)
    def test_lot_outdoor_context_is_shared_auditable_and_source_safe(self):
        token=self.login()
        geo=json.loads(Path(__file__).parent.joinpath("static","harmony-lots.geojson").read_text(encoding="utf-8"))
        feature=next(item for item in geo["features"] if item.get("id"))
        lot_id=str(feature["id"])
        before=self.client.get("/api/lot-context")
        self.assertEqual(before.status_code,200)
        self.assertNotIn(lot_id,before.json["context"])
        payload={
            "permanent_greenspace":{"status":"adjacent","note":"Shown as protected open space in the adopted plan."},
            "development_edge":{"status":"current_field_edge","note":"Open fields visible beyond the current plan boundary."},
            "west_mountain_view":{"status":"candidate","scenario":"loft","note":"Potential only; verify from the lot."},
            "lake_view":{"status":"unknown","scenario":"","note":""},
            "surrounding_homes":{"status":"some_sides","note":"Homes are shown on the north and east sides in the plan."},
            "west_facing":{"status":"candidate","note":"Plan orientation suggests a possible west-facing rear yard."},
            "family_rating":5,"family_note":"Good open outlook for the household."
        }
        rejected=self.client.put(f"/api/lots/{lot_id}/context",json=payload)
        self.assertEqual(rejected.status_code,403)
        saved=self.client.put(f"/api/lots/{lot_id}/context",json=payload,headers={"X-CSRF-Token":token})
        self.assertEqual(saved.status_code,200,saved.data)
        self.assertEqual(saved.json["context"]["assessments"]["lake_view"]["status"],"unknown")
        shared=self.client.get("/api/lot-context").json["context"][lot_id]
        self.assertEqual(shared["assessments"]["permanent_greenspace"]["status"],"adjacent")
        self.assertEqual(shared["assessments"]["surrounding_homes"]["status"],"some_sides")
        self.assertEqual(shared["assessments"]["west_facing"]["status"],"candidate")
        self.assertEqual(shared["updated_by_name"],"Shaun")
        # A narrow edit made from another surface keeps every other lot value.
        partial={"expected_updated_at":shared["updated_at"],"west_facing":{"status":"yes","note":"Rear yard orientation confirmed from the lot plan."}}
        updated=self.client.put(f"/api/lots/{lot_id}/context",json=partial,headers={"X-CSRF-Token":token})
        self.assertEqual(updated.status_code,200,updated.data)
        saved_assessments=updated.json["context"]["assessments"]
        self.assertEqual(saved_assessments["west_facing"]["status"],"yes")
        self.assertEqual(saved_assessments["surrounding_homes"]["status"],"some_sides")
        self.assertEqual(saved_assessments["permanent_greenspace"]["status"],"adjacent")
        self.assertEqual(saved_assessments["family_rating"],5)
        stale=dict(payload);stale["expected_updated_at"]=""
        conflict=self.client.put(f"/api/lots/{lot_id}/context",json=stale,headers={"X-CSRF-Token":token})
        self.assertEqual(conflict.status_code,409)
        unsafe=dict(payload);unsafe["lake_view"]={"status":"verified","scenario":"loft","note":""}
        invalid=self.client.put(f"/api/lots/{lot_id}/context",json=unsafe,headers={"X-CSRF-Token":token})
        self.assertEqual(invalid.status_code,400)
        unsafe=dict(payload);unsafe["west_mountain_view"]={"status":"confirmed","scenario":"loft","note":"test"}
        invalid=self.client.put(f"/api/lots/{lot_id}/context",json=unsafe,headers={"X-CSRF-Token":token})
        self.assertEqual(invalid.status_code,400)
    def test_property_payload_exposes_only_assessed_context_for_confirmed_parcel(self):
        token=self.login();geo=json.loads(Path(__file__).parent.joinpath("static","harmony-lots.geojson").read_text(encoding="utf-8"));feature=next(item for item in geo["features"] if item.get("id"));lot_id=str(feature["id"]);stamp="2026-12-12T00:00:00+00:00"
        with sqlite3.connect(os.path.join(self.tmp.name,"harmony.sqlite")) as conn:
            conn.execute("INSERT INTO home_properties(id,address_line,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?)",("ctx-property","Lot context test address","Shaun",stamp,"Shaun",stamp))
            conn.execute("INSERT INTO home_property_locations(property_id,state,method,lot_feature_id,precision,source,confidence,updated_at) VALUES(?,?,?,?,?,?,?,?)",("ctx-property","confirmed","family_confirmed",lot_id,"parcel","UAT","family_confirmed",stamp))
            conn.execute("INSERT INTO lot_context_assessments(lot_feature_id,assessment_json,updated_by_name,updated_at) VALUES(?,?,?,?)",(lot_id,json.dumps({"lake_view":{"status":"candidate","scenario":"loft","note":"Observed from nearby model home","source_url":""},"surrounding_homes":{"status":"open","note":"Open to the west","source_url":""},"west_facing":{"status":"yes","note":"Rear orientation confirmed","source_url":""}}),"Amy",stamp))
        result=self.client.get("/api/home-properties/ctx-property")
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(result.json["property"]["lot_context"]["assessments"]["lake_view"]["status"],"candidate")
        self.assertEqual(result.json["property"]["lot_context"]["assessments"]["surrounding_homes"]["status"],"open")
        self.assertEqual(result.json["property"]["lot_context"]["assessments"]["west_facing"]["status"],"yes")
    def test_private(self):
        self.assertEqual(self.client.get("/health").status_code,200)
        self.assertEqual(self.client.get("/api/catalogue").status_code,401)
        self.assertEqual(self.client.get("/export/catalogue").status_code,302)
        self.assertEqual(self.client.get("/api/notifications").status_code,401)
        self.assertEqual(self.client.get("/api/dashboard/summary").status_code,401)
    def test_notifications_show_shared_comment_and_read_per_user(self):
        amy=self.app.test_client();self.assertEqual(amy.post("/login",data={"password":"test-long-password","display_name":"Amy"}).status_code,302)
        with amy.session_transaction() as s:amy_csrf=s["csrf"]
        created=amy.post("/api/comments",data={"entity_type":"model","entity_id":"st-capone","body":"Amy added a photo note."},headers={"X-CSRF-Token":amy_csrf})
        self.assertEqual(created.status_code,201,created.data)
        shared_id="uat-shared-note"
        with sqlite3.connect(os.path.join(self.tmp.name,"harmony.sqlite")) as conn:
            conn.execute("INSERT INTO comments(id,entity_type,entity_id,author_id,author_name,body,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",(shared_id,"model","st-capone","sabrina","Sabrina","A shared research note.","2026-12-09T00:00:00+00:00","2026-12-09T00:00:00+00:00"))
        shaun=self.app.test_client();self.assertEqual(shaun.post("/login",data={"password":"test-long-password","display_name":"Shaun"}).status_code,302)
        with shaun.session_transaction() as s:shaun_csrf=s["csrf"]
        inbox=shaun.get("/api/notifications").json
        self.assertIn(created.json["comment"]["id"],[n["id"] for n in inbox["notifications"]])
        note=next(n for n in inbox["notifications"] if n["type"]=="comment" and n["id"]==shared_id)
        self.assertFalse(note["read"]);self.assertEqual(note["title"],"New comment or attachment");self.assertIn("/models/st-capone#comments-model-st-capone",note["href"])
        marked=shaun.put(f"/api/notifications/comment/{note['id']}",headers={"X-CSRF-Token":shaun_csrf})
        self.assertEqual(marked.status_code,200)
        reread=shaun.get("/api/notifications").json
        self.assertTrue(next(n for n in reread["notifications"] if n["id"]==note["id"])["read"])
        amy_inbox=amy.get("/api/notifications").json
        self.assertFalse(next(n for n in amy_inbox["notifications"] if n["id"]==note["id"])["read"])
    def test_dashboard_summary_separates_current_listings_from_history(self):
        self.login();db_path=os.path.join(self.tmp.name,"harmony.sqlite")
        with sqlite3.connect(db_path) as conn:
            for pid,address in (("dash-listed","10 Current Lane"),("dash-sold","20 History Lane"),("dash-unlisted","30 Research Lane")):
                conn.execute("INSERT INTO home_properties(id,address_line,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?)",(pid,address,"Shaun","2026-12-01","Shaun","2026-12-01"))
                conn.execute("INSERT INTO property_reviews(id,property_id,stage,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?)",("review-"+pid,pid,"inbox","Shaun","2026-12-01","Shaun","2026-12-01"))
            for cid,pid,status in (("campaign-listed","dash-listed","listed"),("campaign-sold","dash-sold","sold")):
                conn.execute("INSERT INTO listing_campaigns(id,property_id,market_status,asking_price_cents,source_snapshot_json,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",(cid,pid,status,50000000,"{}","Shaun","2026-12-01","Shaun","2026-12-01"))
            conn.execute("INSERT INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at,payload_json) VALUES(?,?,?,?,?,?)",("event-listed","campaign-listed","dashboard-test-event","listing_changed","2026-12-09T10:00:00+00:00",json.dumps({"previous_status":"pending","market_status":"listed","changed_by_name":"Amy"})))
        response=self.client.get("/api/dashboard/summary")
        self.assertEqual(response.status_code,200,response.data)
        result=response.json;props=result["properties"]
        self.assertEqual(props["total"],3);self.assertEqual(props["listed"],1);self.assertEqual(props["historical"],1)
        self.assertEqual(props["status_counts"]["unknown"],1)
        self.assertEqual(props["inbox_actionable"],2);self.assertEqual(props["historical_inbox"],1)
        self.assertEqual(props["pipeline"]["inbox"],2)
        self.assertEqual(result["activity"][0]["title"],"Listing price or status changed")
        self.assertEqual(result["activity"][0]["actor"],"Amy")
    def test_data_and_compare_inputs(self):
        self.login();d=self.client.get("/api/catalogue").json
        self.assertEqual(d["counts"]["builders"],9)
        self.assertEqual(d["counts"]["models"],64)
        self.assertEqual(d["counts"]["purchase_options"],24)
        self.assertEqual(d["counts"]["web_inventory_observations"],86)
        r=next(r for r in d["rows"] if r["id"]=="quote:st-capone-level")
        self.assertEqual(r["price"],833000)
        self.assertEqual(r["area"],2323)
        conflicts=[r for r in d["rows"] if r["address"]=="215 Harmony Circle"]
        self.assertEqual({r["price"] for r in conflicts},{839900,852900,869900,889900})
        self.assertTrue(all(r["conflict"] for r in conflicts))
    def test_notes_persist(self):
        token=self.login(); x={"record_id":"model:st-capone","reviewer":"Amy","favourite":True,"notes":"Example","extras":50000}
        self.assertEqual(self.client.post("/api/notes",json=x).status_code,403)
        self.assertEqual(self.client.post("/api/notes",json=x,headers={"X-CSRF-Token":token}).status_code,200)
        with create_app(self.cfg).test_client() as c:
            c.post("/login",data={"password":"test-long-password","display_name":"Shaun"})
            self.assertEqual(c.get("/api/catalogue").json["notes"][0]["notes"],"Example")
    def test_model_preferences_rank_and_persist(self):
        token=self.login(); x={"model_id":"st-capone","reviewer":"Amy","favourite":True,"priority":5,"comment":"Best fit for our layout"}
        self.assertEqual(self.client.post("/api/model-preferences",json=x).status_code,403)
        self.assertEqual(self.client.post("/api/model-preferences",json=x,headers={"X-CSRF-Token":token}).status_code,200)
        d=self.client.get("/api/catalogue").json
        self.assertEqual(d["model_preferences"][0]["model_id"],"st-capone")
        self.assertEqual(d["model_preferences"][0]["priority"],5)
        self.assertEqual(d["model_preferences"][0]["comment"],"Best fit for our layout")
    def test_contacts_link_to_models_properties_and_comments(self):
        token=self.login();data=self.client.get("/api/catalogue").json
        model_id="st-capone";property_id=next(r["property_id"] for r in data["rows"] if r.get("property_id"))
        payload={"name":"Taylor Example","organization":"Sterling Homes","role":"Sales consultant","phone":"403-555-0123","email":"taylor@example.test","notes":"Prefers email","entities":[{"entity_type":"model","entity_id":model_id},{"entity_type":"property","entity_id":property_id}]}
        self.assertEqual(self.client.post("/api/contacts",json=payload).status_code,403)
        created=self.client.post("/api/contacts",json=payload,headers={"X-CSRF-Token":token})
        self.assertEqual(created.status_code,201,created.data);contact=created.json["contact"]
        self.assertEqual(contact["created_by_name"],"Shaun");self.assertEqual(len(contact["entities"]),2)
        found=self.client.get("/api/contacts?entity_type=model&entity_id="+model_id).json["contacts"]
        self.assertEqual([x["id"] for x in found],[contact["id"]])
        self.assertEqual(self.client.post("/api/contacts",json={**payload,"email":"bad-address"},headers={"X-CSRF-Token":token}).status_code,400)
        comment=self.client.post("/api/comments",data={"entity_type":"model","entity_id":model_id,"body":"Discussed the floor plan with Taylor.","contact_id":contact["id"]},headers={"X-CSRF-Token":token})
        self.assertEqual(comment.status_code,201,comment.data);comment_id=comment.json["comment"]["id"]
        contact_after_link=self.client.get("/api/contacts").json["contacts"][0]
        self.assertEqual(contact_after_link["comment_count"],1)
        comments=self.client.get("/api/comments?entity_type=model&entity_id="+model_id).json["comments"]
        self.assertEqual(comments[0]["contacts"][0]["id"],contact["id"])
        edit=self.client.put("/api/comments/"+comment_id,json={"body":"Updated the floor plan notes.","contact_id":""},headers={"X-CSRF-Token":token})
        self.assertEqual(edit.status_code,200,edit.data);self.assertEqual(edit.json["comment"]["contacts"],[])
        payload["notes"]="Call back next week";payload["entities"]=[{"entity_type":"model","entity_id":model_id}]
        updated=self.client.put("/api/contacts/"+contact["id"],json=payload,headers={"X-CSRF-Token":token})
        self.assertEqual(updated.status_code,200,updated.data);self.assertEqual(updated.json["contact"]["notes"],"Call back next week")
        self.assertEqual(len(updated.json["contact"]["entities"]),1)
        self.assertEqual(self.client.delete("/api/contacts/"+contact["id"],headers={"X-CSRF-Token":token}).status_code,200)
        self.assertEqual(self.client.get("/api/contacts").json["contacts"],[])
        remaining=self.client.get("/api/comments?entity_type=model&entity_id="+model_id).json["comments"]
        self.assertEqual(len(remaining),1);self.assertEqual(remaining[0]["contacts"],[])

    def test_deleting_contact_keeps_attachment_referenced_by_model_comment(self):
        token=self.login()
        contact=self.client.post("/api/contacts",json={"name":"Attachment reference"},headers={"X-CSRF-Token":token}).json["contact"]
        shared=b"%PDF-1.4\nshared document bytes\n"
        contact_comment=self.client.post("/api/comments",data={"entity_type":"contact","entity_id":contact["id"],"body":"Contact note","files":(io.BytesIO(shared),"shared.pdf")},headers={"X-CSRF-Token":token}).json["comment"]
        model_comment=self.client.post("/api/comments",data={"entity_type":"model","entity_id":"st-capone","body":"Model note","files":(io.BytesIO(shared),"shared-again.pdf")},headers={"X-CSRF-Token":token}).json["comment"]
        asset_sha=contact_comment["attachments"][0]["url"].rsplit("/",1)[-1]
        self.assertEqual(model_comment["attachments"][0]["url"],"/media/"+asset_sha)
        self.assertEqual(self.client.delete("/api/contacts/"+contact["id"],headers={"X-CSRF-Token":token}).status_code,200)
        self.assertEqual(self.client.get("/media/"+asset_sha).status_code,200)

    def test_purchase_photo_survives_missing_sqlite_metadata(self):
        import hashlib
        import media_storage
        photo=b"\x89PNG\r\n\x1a\nrecovered bucket photo"
        sha=hashlib.sha256(photo).hexdigest()
        media_dir=os.path.join(self.tmp.name,"media")
        media_storage.put(sha,photo,"image/png",{"MEDIA_STORAGE_DIR":media_dir})
        self.app.config["MEDIA_STORAGE_DIR"]=media_dir
        self.login()
        response=self.client.get("/purchase-media/"+sha)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.mimetype,"image/png")
        self.assertEqual(response.data,photo)

    def test_cleanup_keeps_photo_referenced_by_listing_snapshot(self):
        import hashlib
        token=self.login()
        contact=self.client.post("/api/contacts",json={"name":"Cleanup trigger"},headers={"X-CSRF-Token":token}).json["contact"]
        photo=b"\x89PNG\r\n\x1a\nlisting snapshot photo"
        sha=hashlib.sha256(photo).hexdigest()
        db_path=os.path.join(self.tmp.name,"harmony.sqlite")
        with sqlite3.connect(db_path) as conn:
            conn.execute("INSERT INTO home_properties(id,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?)",("photo-property","Shaun","now","Shaun","now"))
            snapshot=json.dumps({"exa_import":{"photos":[{"url":"/purchase-media/"+sha,"asset_sha":sha}]}})
            conn.execute("INSERT INTO listing_campaigns(id,property_id,source_snapshot_json,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?)",("photo-listing","photo-property",snapshot,"Shaun","now","Shaun","now"))
            conn.execute("INSERT INTO assets(sha,name,data) VALUES(?,?,?)",(sha,"listing-photo.png",photo))
        deleted=self.client.delete("/api/contacts/"+contact["id"],headers={"X-CSRF-Token":token})
        self.assertEqual(deleted.status_code,200,deleted.data)
        with sqlite3.connect(db_path) as conn:
            self.assertIsNotNone(conn.execute("SELECT 1 FROM assets WHERE sha=?",(sha,)).fetchone())
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM assets WHERE sha=?",(sha,))
    def test_catalogue_rejects_missing_builder_name_without_activating(self):
        token=self.login();old=self.client.get("/api/catalogue").json["meta"]["sha"]
        d=catalogue();d["builders"][0].pop("builder")
        response=self.client.post("/api/import",data={"catalogue":(io.BytesIO(json.dumps(d).encode()),"missing-builder.json")},headers={"X-CSRF-Token":token})
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.get("/api/catalogue").json["meta"]["sha"],old)

    def test_comment_edit_rejects_stale_version_without_losing_draft(self):
        token=self.login();model_id="st-capone"
        created=self.client.post("/api/comments",data={"entity_type":"model","entity_id":model_id,"body":"Original"},headers={"X-CSRF-Token":token}).json["comment"]
        first=self.client.put("/api/comments/"+created["id"],json={"body":"Concurrent edit","expected_updated_at":created["updated_at"]},headers={"X-CSRF-Token":token})
        self.assertEqual(first.status_code,200)
        stale=self.client.put("/api/comments/"+created["id"],json={"body":"Keep my draft","expected_updated_at":created["updated_at"]},headers={"X-CSRF-Token":token})
        self.assertEqual(stale.status_code,409)
        latest=self.client.get("/api/comments",query_string={"entity_type":"model","entity_id":model_id}).json["comments"][0]
        self.assertEqual(latest["body"],"Concurrent edit")

    def test_import_and_history(self):
        token=self.login();d=catalogue();d["schema_version"]="test-full";raw=json.dumps(d).encode()
        res=self.client.post("/api/import",data={"catalogue":(io.BytesIO(raw),"test.json")},headers={"X-CSRF-Token":token})
        self.assertEqual(res.status_code,200,res.data)
        self.assertEqual(len(self.client.get("/api/catalogue").json["versions"]),2)
        self.assertEqual(json.loads(self.client.get("/export/catalogue").data)["schema_version"],"test-full")
    def test_model_media_survives_catalogue_version_change(self):
        token=self.login()
        saved=self.client.post("/api/model-media",json={"model_id":"st-capone","title":"User exterior","url":"https://sterlingcalgary.com/images/user-exterior.jpg","source_url":"https://sterlingcalgary.com/models/capone"},headers={"X-CSRF-Token":token})
        self.assertEqual(saved.status_code,200,saved.data)
        d=catalogue();d["schema_version"]="media-persistence-test"
        imported=self.client.post("/api/import",data={"catalogue":(io.BytesIO(json.dumps(d).encode()),"media-test.json")},headers={"X-CSRF-Token":token})
        self.assertEqual(imported.status_code,200,imported.data)
        imported_again=self.client.post("/api/import",data={"catalogue":(io.BytesIO(json.dumps(d).encode()),"media-test-repeat.json")},headers={"X-CSRF-Token":token})
        self.assertEqual(imported_again.status_code,200,imported_again.data)
        documents=self.client.get("/api/catalogue").json["documents"]
        matching=[x for x in documents if x["title"]=="User exterior" and x["scope_id"]=="st-capone"]
        self.assertEqual(len(matching),1)

    def test_bad_import(self):
        token=self.login()
        res=self.client.post("/api/import",data={"catalogue":(io.BytesIO(b"{}"),"bad.json")},headers={"X-CSRF-Token":token})
        self.assertEqual(res.status_code,400)
        self.assertEqual(self.client.get("/api/catalogue").json["counts"]["models"],64)

    def test_relational_fields_and_edit(self):
        token=self.login();d=self.client.get("/api/catalogue").json
        self.assertGreater(len(d["fields"]),70)
        self.assertEqual(len({r["id"] for r in d["rows"]}),len(d["rows"]))
        r=next(x for x in d["rows"] if x["id"]=="model:st-capone")
        self.assertEqual(r["field_values"]["garage_type"],"front_attached")
        self.assertEqual(r["field_meta"]["spice_kitchen"]["status"],"optional")
        quote=next(x for x in d["rows"] if x["id"]=="quote:st-capone-level")
        self.assertIsNone(quote["field_values"]["spice_kitchen"])
        self.assertEqual(quote["field_meta"]["spice_kitchen"]["status"],"model_reference_only")
        x=dict(record_id=quote["id"],field="garage_spaces",value=3,status="user_note",cost=25000,note="Illustrative preference, not quote")
        self.assertEqual(self.client.post("/api/fields",json=x).status_code,403)
        a=self.client.post("/api/fields",json=x,headers={"X-CSRF-Token":token})
        self.assertEqual(a.status_code,200,a.data)
        self.assertEqual(a.json["row"]["garage_spaces"],3)
        self.assertEqual(a.json["row"]["field_meta"]["garage_spaces"]["cost"],25000)
        x["action"]="reset"
        a=self.client.post("/api/fields",json=x,headers={"X-CSRF-Token":token})
        self.assertIsNone(a.json["row"]["garage_spaces"])
        self.assertGreater(len(d["community"]),25)
        self.assertGreater(d["relations"]["facts"],500)
        self.assertTrue(any(x["topic"]=="Capital plan 2027–2030" for x in d["community"]))
    def test_custom_field(self):
        token=self.login()
        a=self.client.post("/api/field-definitions",json={"key":"custom_workbench","label":"Workbench","type":"bool","group":"Custom"},headers={"X-CSRF-Token":token})
        self.assertEqual(a.status_code,200)
        self.assertTrue(any(x["key"]=="custom_workbench" for x in self.client.get("/api/catalogue").json["fields"]))
    def test_media_privacy(self):
        self.assertEqual(self.client.get("/media/"+"a"*64).status_code,302)
