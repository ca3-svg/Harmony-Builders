import os,tempfile,unittest,io,json
os.environ["HARMONY_TEST"]="1"
from app import create_app
from seed import catalogue
class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cfg={"TESTING":True,"APP_PASSWORD":"test-long-password","SECRET_KEY":"test-secret","SESSION_COOKIE_SECURE":False,"DATA_DIR":self.tmp.name}
        self.app=create_app(self.cfg);self.client=self.app.test_client()
    def tearDown(self):self.tmp.cleanup()
    def login(self):
        self.assertEqual(self.client.post("/login",data={"password":"test-long-password","display_name":"Shaun"}).status_code,302)
        with self.client.session_transaction() as s:return s["csrf"]
    def test_private(self):
        self.assertEqual(self.client.get("/health").status_code,200)
        self.assertEqual(self.client.get("/api/catalogue").status_code,401)
        self.assertEqual(self.client.get("/export/catalogue").status_code,302)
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
    def test_import_and_history(self):
        token=self.login();d=catalogue();d["schema_version"]="test-full";raw=json.dumps(d).encode()
        res=self.client.post("/api/import",data={"catalogue":(io.BytesIO(raw),"test.json")},headers={"X-CSRF-Token":token})
        self.assertEqual(res.status_code,200,res.data)
        self.assertEqual(len(self.client.get("/api/catalogue").json["versions"]),2)
        self.assertEqual(json.loads(self.client.get("/export/catalogue").data)["schema_version"],"test-full")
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
