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
        self.assertEqual(self.client.post("/login",data={"password":"test-long-password"}).status_code,302)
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
        self.assertEqual(d["counts"]["web_inventory_observations"],83)
        r=next(r for r in d["rows"] if r["id"]=="st-capone-level")
        self.assertEqual(r["price"],833000)
        self.assertEqual(r["area"],2323)
        conflicts=[r for r in d["rows"] if r["address"]=="215 Harmony Circle"]
        self.assertEqual({r["price"] for r in conflicts},{839900,852900,889900})
        self.assertTrue(all(r["conflict"] for r in conflicts))
    def test_notes_persist(self):
        token=self.login(); x={"record_id":"st-capone","reviewer":"Amy","favourite":True,"notes":"Example","extras":50000}
        self.assertEqual(self.client.post("/api/notes",json=x).status_code,403)
        self.assertEqual(self.client.post("/api/notes",json=x,headers={"X-CSRF-Token":token}).status_code,200)
        with create_app(self.cfg).test_client() as c:
            c.post("/login",data={"password":"test-long-password"})
            self.assertEqual(c.get("/api/catalogue").json["notes"][0]["notes"],"Example")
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
